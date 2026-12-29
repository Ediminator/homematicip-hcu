# custom_components/hcu_integration/button.py
"""Button platform for the Homematic IP HCU integration."""

import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.button import ButtonEntity
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import HcuApiClient, HcuApiError
from .const import (
    AUTH_TYPE_APP,
    AUTH_TYPE_DUAL,
    CONF_APP_CLIENT_ID,
    CONF_AUTH_TYPE,
    CONF_PLUGIN_CLIENT_ID,
    DOMAIN,
    LOCK_STATE_OPEN,
)
from .entity import HcuAccessMixin, HcuBaseEntity, HcuHomeBaseEntity
from .util import (
    async_format_hcu_error,
    command_failed,
    handle_lock_api_error,
    lock_error_to_exception,
)

if TYPE_CHECKING:
    from .coordinator import HcuConfigEntry, HcuCoordinator

_LOGGER = logging.getLogger(__name__)


# State is pushed by the HCU, so there is no polling to limit, and actions may
# run in parallel.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: "HcuConfigEntry",
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the button platform from a config entry."""
    coordinator = config_entry.runtime_data
    coordinator.async_register_platform(Platform.BUTTON, async_add_entities)
    if entities := coordinator.entities.get(Platform.BUTTON):
        async_add_entities(entities)


class HcuResetEnergyButton(HcuBaseEntity, ButtonEntity):
    """Representation of a button to reset the energy counter."""

    PLATFORM = Platform.BUTTON
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: "HcuCoordinator",
        client: HcuApiClient,
        device_data: dict,
        channel_index: str,
    ):
        """Initialize the reset button."""
        super().__init__(coordinator, client, device_data, channel_index)

        # REFACTOR: Correctly call the centralized naming helper for feature entities.
        self._set_entity_name(
            channel_label=self._channel.get("label"),
            feature_name="Reset Energy Counter",
            translation_key="reset_energy_counter",
        )
        self._attr_unique_id = (
            f"{self._device_id}_{self._channel_index}_reset_energy_counter"
        )

    async def async_press(self) -> None:
        """Handle the button press action."""
        _LOGGER.info("Resetting energy counter for %s", self.entity_id)
        try:
            await self._client.async_reset_energy_counter(
                self._device_id, self._channel_index
            )
        except (HcuApiError, ConnectionError) as err:
            _LOGGER.error(
                "Error resetting energy counter for %s: %s", self.entity_id, err
            )
            raise command_failed(self.entity_id, err) from err


class HcuResetWaterVolume(HcuBaseEntity, ButtonEntity):
    """Representation of a button to reset the water volume."""

    PLATFORM = Platform.BUTTON
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: "HcuCoordinator",
        client: HcuApiClient,
        device_data: dict,
        channel_index: str,
    ):
        """Initialize the reset button."""
        super().__init__(coordinator, client, device_data, channel_index)

        # REFACTOR: Correctly call the centralized naming helper for feature entities.
        self._set_entity_name(
            channel_label=self._channel.get("label"),
            feature_name="Reset Water Volume",
            translation_key="reset_water_volume",
        )
        self._attr_unique_id = (
            f"{self._device_id}_{self._channel_index}_reset_water_volume"
        )

    async def async_press(self) -> None:
        """Handle the button press action."""
        _LOGGER.info("Resetting water volume for %s", self.entity_id)
        try:
            await self._client.async_reset_water_volume(
                self._device_id, self._channel_index
            )
        except (HcuApiError, ConnectionError) as err:
            _LOGGER.error(
                "Error resetting water volume for %s: %s", self.entity_id, err
            )
            raise command_failed(self.entity_id, err) from err


class HcuDoorPullLatchButton(HcuAccessMixin, HcuBaseEntity, ButtonEntity):
    """Representation of a button to trigger a door opener (e.g., HmIP-FDC)."""

    PLATFORM = Platform.BUTTON
    _attr_translation_key = "hcu_pull_latch"

    def __init__(
        self,
        coordinator: "HcuCoordinator",
        client: HcuApiClient,
        device_data: dict,
        channel_index: str,
    ):
        """Initialize the door opener button."""
        super().__init__(coordinator, client, device_data, channel_index)
        self._config_entry = self.coordinator.config_entry
        self._set_entity_name(
            channel_label=self._channel.get("label"),
            feature_name="Pull Latch",
            translation_key="hcu_pull_latch",
        )
        self._attr_unique_id = f"{self._device_id}_{self._channel_index}_pull_latch"

        self._authorization_channel_index: int | None = None
        self._authorization_profile_label: str | None = None

    async def async_added_to_hass(self) -> None:
        """Run when entity is added to HA – now self.hass is available."""
        await super().async_added_to_hass()
        result = self._find_authorization_channel()
        if result is not None:
            self._authorization_channel_index, self._authorization_profile_label = (
                result
            )

    async def async_press(self) -> None:
        """Pull the door latch."""
        pin = self._get_pin()

        auth_type = self._config_entry.data.get(CONF_AUTH_TYPE, "")
        client_id_key = (
            CONF_APP_CLIENT_ID
            if auth_type in (AUTH_TYPE_APP, AUTH_TYPE_DUAL)
            else CONF_PLUGIN_CLIENT_ID
        )
        if not self._config_entry.data.get(client_id_key):
            _LOGGER.error(
                "No clientId found for this integration. "
                "Please go to Settings → Integrations → Homematic IP HCU → Configure "
                "and re-authorize the integration.",
            )
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="latch_client_id_missing",
                translation_placeholders={"entity": str(self.entity_id)},
            )

        if self._authorization_channel_index is None:
            result = self._find_authorization_channel()
            if result is not None:
                (
                    self._authorization_channel_index,
                    self._authorization_profile_label,
                ) = result

        if self._authorization_channel_index is None:
            _LOGGER.error(
                "The Home Assistant Integration is not authorized to control device '%s' channel %s. "
                "Please open the Homematic IP app, go to → More → Access authorisations, "
                "add the 'Home Assistant Integration' user to an active authorisation profile for this device, "
                "then reload the integration in Home Assistant.",
                self._device_id,
                self._channel_index,
            )
            ir.async_create_issue(
                hass=self.hass,
                domain=DOMAIN,
                issue_id=f"access_authorization_{self._device_id}_{self._channel_index}",
                is_fixable=True,
                severity=ir.IssueSeverity.ERROR,
                translation_key="access_authorization",
                translation_placeholders={
                    "device_name": self._device.get("label", self._device_id),
                    "channel_index": str(self._channel_index),
                },
                data={
                    "device_name": self._device.get("label", self._device_id),
                    "channel_index": self._channel_index,
                },
            )
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="latch_not_authorized",
                translation_placeholders={"entity": str(self.entity_id)},
            )

        ir.async_delete_issue(
            hass=self.hass,
            domain=DOMAIN,
            issue_id=f"access_authorization_{self._device_id}_{self._channel_index}",
        )

        _LOGGER.debug(
            "Triggering pull latch for %s with ACCESS_AUTHORIZATION_PROFILE %s",
            self.entity_id,
            self._authorization_profile_label,
        )
        try:
            await self._client.async_pull_latch(
                self._device_id, self._authorization_channel_index, pin=pin
            )
        except HcuApiError as err:
            device_name = self.name or self._device_id
            err_type = handle_lock_api_error(err, device_name, pin)
            if err_type == "invalid_pin" and pin:
                ir.async_create_issue(
                    hass=self.hass,
                    domain=DOMAIN,
                    issue_id=f"pin_failed_{self._device_id}",
                    is_fixable=True,
                    severity=ir.IssueSeverity.ERROR,
                    translation_key="pin_failed",
                    data={
                        "entry_id": self._config_entry.entry_id,
                        "device_name": device_name,
                    },
                    translation_placeholders={"device_name": device_name},
                )

            if not err_type:
                _LOGGER.error("Error triggering pull latch for %s: %s", self.name, err)
            raise lock_error_to_exception(err_type, self.entity_id, err) from err
        except ConnectionError as err:
            _LOGGER.error(
                "Connection failed while triggering pull latch for %s: %s",
                self.name,
                err,
            )
            raise command_failed(self.entity_id, err) from err


class HcuDoorImpulseButton(HcuBaseEntity, ButtonEntity):
    """Representation of a button to trigger a door impulse (e.g., HmIP-WGC)."""

    PLATFORM = Platform.BUTTON

    def __init__(
        self,
        coordinator: "HcuCoordinator",
        client: HcuApiClient,
        device_data: dict,
        channel_index: str,
    ):
        """Initialize the door impulse button."""
        super().__init__(coordinator, client, device_data, channel_index)

        # Set entity name using the centralized naming helper
        self._set_entity_name(
            channel_label=self._channel.get("label"),
            feature_name="Impulse",
            translation_key="impulse",
        )

        self._attr_unique_id = f"{self._device_id}_{self._channel_index}_impulse"

    async def async_press(self) -> None:
        """Trigger the door impulse (sends x s pulse to open garage door)."""
        _LOGGER.info("Triggering door impulse for %s", self.entity_id)
        try:
            await self._client.async_send_door_impulse(
                self._device_id, self._channel_index
            )
        except HcuApiError as err:
            _LOGGER.error(
                "Error triggering door impulse for %s: %s", self.entity_id, err
            )
            raise command_failed(self.entity_id, err) from err
        except ConnectionError as err:
            _LOGGER.error(
                "Connection failed while triggering door impulse for %s: %s",
                self.entity_id,
                err,
            )
            raise command_failed(self.entity_id, err) from err


class HcuDeviceIdentifyButton(HcuBaseEntity, ButtonEntity):
    """Representation of a button to trigger device identify (blink/beep)."""

    PLATFORM = Platform.BUTTON
    _attr_translation_key = "hcu_device_identify"

    def __init__(
        self,
        coordinator: "HcuCoordinator",
        client: HcuApiClient,
        device_data: dict,
        channel_index: str,
    ):
        """Initialize the identify button."""
        super().__init__(coordinator, client, device_data, channel_index)

        self._attr_device_class = None
        self._attr_unique_id = f"{self._device_id}_{self._channel_index}_identify"

    async def async_press(self) -> None:
        """Trigger identify for the device/channel (e.g., blink/beep)."""
        _LOGGER.info("Triggering identify for %s", self.entity_id)
        try:
            await self._client.async_send_identify(self._device_id, self._channel_index)
        except HcuApiError as err:
            _LOGGER.error("Error triggering identify for %s: %s", self.entity_id, err)
            raise command_failed(self.entity_id, err) from err
        except ConnectionError as err:
            _LOGGER.error(
                "Connection failed while triggering identify for %s: %s",
                self.entity_id,
                err,
            )
            raise command_failed(self.entity_id, err) from err


class HcuDoorUnlatchButton(HcuAccessMixin, HcuBaseEntity, ButtonEntity):
    """Representation of a button to unlatch a door lock (e.g., HmIP-DLD)."""

    PLATFORM = Platform.BUTTON

    def __init__(
        self,
        coordinator: "HcuCoordinator",
        client: HcuApiClient,
        device_data: dict,
        channel_index: str,
        **kwargs: Any,
    ):
        """Initialize the door unlatch button."""
        super().__init__(coordinator, client, device_data, channel_index, **kwargs)
        self._config_entry = coordinator.config_entry
        self._set_entity_name(
            channel_label=self._channel.get("label"),
            feature_name="Unlatch",
            translation_key="unlatch",
        )
        self._attr_unique_id = f"{self._device_id}_{self._channel_index}_unlatch"

        self._authorization_channel_index: int | None = None
        self._authorization_profile_label: str | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        result = self._find_authorization_channel()
        if result is not None:
            self._authorization_channel_index, self._authorization_profile_label = (
                result
            )

    async def async_press(self) -> None:
        """Pull the door latch to open the door."""
        pin = self._get_pin()

        auth_type = self._config_entry.data.get(CONF_AUTH_TYPE, "")
        client_id_key = (
            CONF_APP_CLIENT_ID
            if auth_type in (AUTH_TYPE_APP, AUTH_TYPE_DUAL)
            else CONF_PLUGIN_CLIENT_ID
        )
        if not self._config_entry.data.get(client_id_key):
            _LOGGER.error(
                "No clientId found for this integration. "
                "Please go to Settings → Integrations → Homematic IP HCU → Configure "
                "and re-authorize the integration.",
            )
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="latch_client_id_missing",
                translation_placeholders={"entity": str(self.entity_id)},
            )

        if self._authorization_channel_index is None:
            result = self._find_authorization_channel()
            if result is not None:
                (
                    self._authorization_channel_index,
                    self._authorization_profile_label,
                ) = result

        if self._authorization_channel_index is None:
            _LOGGER.error(
                "The Home Assistant Integration is not authorized to control device '%s' channel %s. "
                "Please open the Homematic IP app, go to → More → Access authorisations, "
                "add the 'Home Assistant Integration' user to an active authorisation profile for this device, "
                "then reload the integration in Home Assistant.",
                self._device_id,
                self._channel_index,
            )
            ir.async_create_issue(
                hass=self.hass,
                domain=DOMAIN,
                issue_id=f"access_authorization_{self._device_id}_{self._channel_index}",
                is_fixable=True,
                severity=ir.IssueSeverity.ERROR,
                translation_key="access_authorization",
                translation_placeholders={
                    "device_name": self._device.get("label", self._device_id),
                    "channel_index": str(self._channel_index),
                },
                data={
                    "device_name": self._device.get("label", self._device_id),
                    "channel_index": self._channel_index,
                },
            )
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="latch_not_authorized",
                translation_placeholders={"entity": str(self.entity_id)},
            )

        ir.async_delete_issue(
            hass=self.hass,
            domain=DOMAIN,
            issue_id=f"access_authorization_{self._device_id}_{self._channel_index}",
        )

        _LOGGER.debug(
            "Triggering unlatch for %s with ACCESS_AUTHORIZATION_PROFILE %s",
            self.entity_id,
            self._authorization_profile_label,
        )
        try:
            await self._client.async_set_lock_state(
                self._device_id, self._channel_index, state=LOCK_STATE_OPEN, pin=pin
            )
        except HcuApiError as err:
            device_name = self.name or self._device_id
            err_type = handle_lock_api_error(err, device_name, pin)
            if err_type == "invalid_pin" and pin:
                ir.async_create_issue(
                    hass=self.hass,
                    domain=DOMAIN,
                    issue_id=f"pin_failed_{self._device_id}",
                    is_fixable=True,
                    severity=ir.IssueSeverity.ERROR,
                    translation_key="pin_failed",
                    data={
                        "entry_id": self._config_entry.entry_id,
                        "device_name": device_name,
                    },
                    translation_placeholders={"device_name": device_name},
                )
            if not err_type:
                _LOGGER.error("Error triggering unlatch for %s: %s", self.name, err)
            raise lock_error_to_exception(err_type, self.entity_id, err) from err
        except ConnectionError as err:
            _LOGGER.error(
                "Connection failed while triggering unlatch for %s: %s", self.name, err
            )
            raise command_failed(self.entity_id, err) from err


class HcuAcknowledgeSafetyAlarmButton(HcuHomeBaseEntity, ButtonEntity):
    """Acknowledge an active safety alarm (water, smoke) without disarming."""

    PLATFORM = Platform.BUTTON
    _attr_translation_key = "hcu_acknowledge_safety_alarm"

    def __init__(self, coordinator: "HcuCoordinator", client: HcuApiClient) -> None:
        """Initialize the button."""
        super().__init__(coordinator, client)
        self._attr_unique_id = f"{self._hcu_device_id}_acknowledge_safety_alarm"

    async def async_press(self) -> None:
        """Send the acknowledgement to the HCU."""
        try:
            await self._client.async_acknowledge_safety_alarm()
        except (HcuApiError, ConnectionError) as err:
            error_msg = await async_format_hcu_error(self.hass, err)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="acknowledge_safety_alarm_failed",
                translation_placeholders={"error": error_msg},
            ) from err
