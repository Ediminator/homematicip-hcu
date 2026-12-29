# custom_components/hcu_integration/switch.py
"""Switch platform for the Homematic IP HCU integration."""

import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.const import STATE_ON, EntityCategory, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .api import HcuApiClient, HcuApiError
from .const import API_PATHS, HMIP_DEVICE_TYPE_TO_DEVICE_CLASS, HMIP_ON_TIME_INFINITE
from .entity import HcuBaseEntity, HcuSwitchingGroupBase, SwitchStateMixin
from .util import app_user_rights_hint, command_failed

_LOGGER = logging.getLogger(__name__)

if TYPE_CHECKING:
    from .coordinator import HcuConfigEntry, HcuCoordinator


# State is pushed by the HCU, so there is no polling to limit, and actions may
# run in parallel.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: "HcuConfigEntry",
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the switch platform from a config entry."""
    coordinator = config_entry.runtime_data
    coordinator.async_register_platform(Platform.SWITCH, async_add_entities)
    if entities := coordinator.entities.get(Platform.SWITCH):
        async_add_entities(entities)


class HcuSwitch(SwitchStateMixin, HcuBaseEntity, SwitchEntity):
    """Representation of a standard Homematic IP HCU switch."""

    PLATFORM = Platform.SWITCH

    def __init__(
        self,
        coordinator: "HcuCoordinator",
        client: HcuApiClient,
        device_data: dict,
        channel_index: str,
    ):
        super().__init__(coordinator, client, device_data, channel_index)

        channel_label = self._channel.get("label")
        self._set_entity_name(channel_label=channel_label, fallback_name="Switch")
        if not channel_label and self._get_same_type_channel_count() > 1:
            self._set_channel_index_name("hcu_switch", self._channel_index)

        self._attr_unique_id = f"{self._device_id}_{self._channel_index}_on"

        device_type = str(self._device.get("type") or "")
        switch_visualization = self._channel.get("switchVisualization")
        if switch_visualization == "OUTLET":
            self._attr_device_class = SwitchDeviceClass.OUTLET
        elif switch_visualization in ("SWITCH", "DOOR_OPENER"):
            self._attr_device_class = SwitchDeviceClass.SWITCH
        else:
            device_class = HMIP_DEVICE_TYPE_TO_DEVICE_CLASS.get(device_type)
            self._attr_device_class = (
                device_class if isinstance(device_class, SwitchDeviceClass) else None
            )
        self._init_switch_state()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._sync_switch_state_from_coordinator()
        super()._handle_coordinator_update()

    async def _call_switch_api(self, turn_on: bool) -> None:
        """Call the API to set the switch state."""
        await self._client.async_set_switch_state(
            self._device_id, self._channel_index, turn_on
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the switch on."""
        if on_time := self._get_internal_on_time():
            await self.async_turn_on_with_time(on_time)
            return
        await self._async_set_optimistic_state(True, "switch")

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the switch off."""
        await self._async_set_optimistic_state(False, "switch")

    async def async_play_sound(
        self, sound_file: str, volume: float, duration: float
    ) -> None:
        """Service call to play a sound on this device."""
        await self._client.async_set_sound_file(
            device_id=self._device_id,
            channel_index=self._channel_index,
            sound_file=sound_file,
            volume=volume,
            duration=duration,
        )

    async def async_turn_on_with_time(self, on_time: float) -> None:
        """Turn the switch on for a specific duration."""
        previous_is_on = self._attr_is_on

        self._attr_is_on = True
        self.async_write_ha_state()

        try:
            await self._client.async_set_switch_state(
                self._device_id, self._channel_index, True, on_time=on_time
            )
        except (HcuApiError, ConnectionError) as err:
            _LOGGER.error("Failed to turn on %s with time: %s", self.name, err)
            self._attr_is_on = previous_is_on
            self.async_write_ha_state()
            raise command_failed(self.entity_id, err) from err


class HcuConfigUseInternalOnTime(RestoreEntity, HcuBaseEntity, SwitchEntity):
    """HA-local config switch per channel: whether to use internal on-time when switching.

    State is stored in HA only (not in HCU). Default: off.
    """

    PLATFORM = Platform.SWITCH
    _attr_entity_category = EntityCategory.CONFIG
    _attr_entity_registry_enabled_default = False

    def __init__(
        self,
        coordinator: "HcuCoordinator",
        client: HcuApiClient,
        device_data: dict,
        channel_index: str,
    ):
        super().__init__(coordinator, client, device_data, channel_index)
        self._apply_translation_key("hcu_use_internal_on_time")
        self._attr_unique_id = (
            f"{self._device_id}_{self._channel_index}_use_internal_on_time"
        )
        self._attr_is_on = False

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last_state := await self.async_get_last_state()) is not None:
            self._attr_is_on = last_state.state == STATE_ON

        if self._attr_is_on:
            on_time = self._resolved_on_time()
            if on_time == 0 or on_time == HMIP_ON_TIME_INFINITE:
                _LOGGER.debug(
                    "Disabling 'Use Internal On Time' for %s on startup: onTime is not configured (value: %s)",
                    self.name,
                    on_time,
                )
                self._attr_is_on = False

    def _resolved_on_time(self) -> float:
        """Return the effective on-time for this channel (onTime or wateringOnTime)."""
        internal_link = self._channel.get("internalLinkConfiguration") or {}
        return (
            self._channel.get("onTime")
            or self._channel.get("wateringOnTime")
            or internal_link.get("onTime")
            or 0
        )

    @property
    def is_on(self) -> bool | None:
        return self._attr_is_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        on_time = self._resolved_on_time()
        if on_time == 0 or on_time == HMIP_ON_TIME_INFINITE:
            _LOGGER.debug(
                "Cannot enable 'Use Internal On Time' for %s: onTime is not configured (value: %s)",
                self.name,
                on_time,
            )
            return
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._attr_is_on = False
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        """Return True: the setting is stored in Home Assistant, not on the HCU.

        Other entities read it from the state machine, so it must keep its
        value while the HCU connection is down.
        """
        return True

    def _handle_coordinator_update(self) -> None:
        pass


class HcuSwitchGroup(HcuSwitchingGroupBase, SwitchEntity):
    """Representation of a Homematic IP HCU switching group."""

    PLATFORM = Platform.SWITCH


class HcuWateringGroup(HcuSwitchingGroupBase, SwitchEntity):
    """Representation of a Homematic IP HCU watering switching group."""

    PLATFORM = Platform.SWITCH

    def __init__(
        self,
        coordinator: "HcuCoordinator",
        client: HcuApiClient,
        group_data: dict[str, Any],
    ) -> None:
        """Initialize the HCU Cover group."""
        super().__init__(coordinator, client, group_data)

    @property
    def is_on(self) -> bool | None:
        """Return if the water group is activ."""
        return self._group.get("wateringActive")

    async def _async_set_watering_state(self, active: bool) -> None:
        """Send watering state command and handle failures."""
        try:
            await self._client.async_group_control(
                API_PATHS["SET_GROUP_WATERING_SWITCH_STATE"],
                self._group_id,
                {"wateringActive": active},
            )
        except (HcuApiError, ConnectionError) as err:
            action = "on" if active else "off"
            _LOGGER.error("Failed to turn %s %s: %s", action, self.entity_id, err)
            self._attr_assumed_state = False
            self.async_write_ha_state()
            raise command_failed(self.entity_id, err) from err

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the watering on."""
        await self._async_set_watering_state(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the watering off."""
        await self._async_set_watering_state(False)

    async def async_turn_on_with_time(self, on_time: float) -> None:
        """Turn the switch on for a specific duration."""
        previous_is_on = self._attr_is_on

        self._attr_is_on = True
        self.async_write_ha_state()

        try:
            await self._client.async_group_control(
                API_PATHS["SET_GROUP_WATERING_SWITCH_STATE_WITH_TIME"],
                self._group_id,
                {"wateringActive": True, "wateringTime": on_time},
            )

        except (HcuApiError, ConnectionError) as err:
            _LOGGER.error("Failed to turn on %s with time: %s", self.name, err)
            self._attr_is_on = previous_is_on
            self.async_write_ha_state()
            raise command_failed(self.entity_id, err) from err


class HcuOperationLock(HcuBaseEntity, SwitchEntity):
    """Lock the buttons on the device itself (child lock)."""

    PLATFORM = Platform.SWITCH
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: "HcuCoordinator",
        client: HcuApiClient,
        device_data: dict[str, Any],
        channel_index: str,
        feature: str,
        mapping: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, client, device_data, channel_index)
        self._feature = feature
        self._set_entity_name(
            channel_label=self._channel.get("label"),
            feature_name=mapping["name"],
            translation_key=mapping["translation_key"],
        )
        self._attr_unique_id = f"{self._device_id}_{self._channel_index}_{feature}"

    @property
    def is_on(self) -> bool | None:
        return self._channel.get(self._feature)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_set_operation_lock(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set_operation_lock(False)

    async def _async_set_operation_lock(self, locked: bool) -> None:
        try:
            await self._client.async_set_operation_lock(
                self._device_id, self._channel_index, locked
            )
        except (HcuApiError, ConnectionError) as err:
            _LOGGER.error(
                "Failed to set operationLock for %s channel %s: %s%s",
                self._device_id,
                self._channel_index,
                err,
                app_user_rights_hint(err),
            )
            raise command_failed(self.entity_id, err) from err
