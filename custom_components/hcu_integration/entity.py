# custom_components/hcu_integration/entity.py
"""Base entity for the Homematic IP HCU integration."""

from __future__ import annotations

import contextlib
import logging
from typing import TYPE_CHECKING, Any, cast

from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import callback
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.helpers.entity import DeviceInfo, Entity
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import HcuApiClient, HcuApiError
from .const import (
    AUTH_TYPE_APP,
    AUTH_TYPE_DUAL,
    CHANNEL_TYPE_ACCESS_AUTHORIZATION,
    CONF_ADVANCED_ATTRIBUTES,
    CONF_APP_CLIENT_ID,
    CONF_AUTH_TYPE,
    CONF_DEVICE_PINS,
    CONF_PLUGIN_CLIENT_ID,
    DOMAIN,
    FEATURE_ACCESS_AUTHORIZATION_ACTUATOR,
    GROUP_TYPE_ACCESS_AUTHORIZATION_PROFILE,
    HMIP_ON_TIME_INFINITE,
    HOMEMATIC_MODEL_PREFIXES,
)
from .util import command_failed, get_device_manufacturer

if TYPE_CHECKING:
    from .coordinator import HcuCoordinator

_LOGGER = logging.getLogger(__name__)


def _resolve_via_device_info(
    coordinator: Any, hcu_device_id: str | None
) -> dict[str, Any]:
    """Return the DeviceInfo keyword arguments that link a device to the HCU.

    Uses via_device_id to avoid the HA 2026.9+ deprecation warning, falling
    back to via_device. The result is a plain dict meant for
    ``DeviceInfo(**kwargs)``: since Home Assistant 2026.11 DeviceInfo is a
    dataclass, and unpacking or item access on it walks the call stack for
    a deprecation report on every access, which blocked the event loop for
    minutes on setups with many entities.
    """
    if hcu_device_id is None:
        return {}
    via_device_id = getattr(coordinator, "hcu_device_entry_id", None)
    if (
        not via_device_id
        and hasattr(coordinator, "hass")
        and coordinator.hass is not None
    ):
        try:
            dev_reg = dr.async_get(coordinator.hass)
            if hasattr(dev_reg, "async_get_device_id_by_identifier"):
                via_device_id = dev_reg.async_get_device_id_by_identifier(
                    (DOMAIN, hcu_device_id)
                )
            elif hasattr(dev_reg, "async_get_device"):
                if parent_dev := dev_reg.async_get_device(
                    identifiers={(DOMAIN, hcu_device_id)}
                ):
                    via_device_id = parent_dev.id
        except Exception:  # noqa: BLE001 - device_info must not fail; use via_device
            via_device_id = None

    if via_device_id:
        return {"via_device_id": via_device_id}
    # Home Assistant still accepts the deprecated via_device key (until 2027.8),
    # but DeviceInfo no longer declares it.
    return {"via_device": (DOMAIN, hcu_device_id)}


class HcuConnectionMixin:
    """Mixin for the connection part of an entity's availability."""

    coordinator: HcuCoordinator
    _client: HcuApiClient

    @property
    def _hcu_connected(self) -> bool:
        """Return True while connected to the HCU with an up-to-date state.

        After the WebSocket connection drops, this stays False until the
        state has been loaded again, so entities never show outdated values.
        """
        return self._client.is_connected and self.coordinator.connection_ready


class SwitchStateMixin:
    """Mixin to provide common switch-like state handling with optimistic updates."""

    _state_channel_key: str = "on"  # Default channel key, subclasses can override
    _attr_is_on: bool | None
    _attr_assumed_state: bool
    _channel: dict[str, Any]
    name: str | None  # From Entity base class

    def _init_switch_state(self) -> None:
        """Initialize the switch state from channel data."""
        self._attr_is_on = self._channel.get(self._state_channel_key) or False

    @property
    def is_on(self) -> bool | None:
        """Return True if the switch is on."""
        return self._attr_is_on

    def _sync_switch_state_from_coordinator(self) -> None:
        """Sync switch state from coordinator data."""
        self._attr_is_on = self._channel.get(self._state_channel_key) or False

    async def _call_switch_api(self, turn_on: bool) -> None:
        """Call the API to set the switch state. Must be implemented by subclasses."""
        raise NotImplementedError("Subclasses must implement _call_switch_api")

    async def _async_set_optimistic_state(
        self, turn_on: bool, entity_type: str
    ) -> None:
        """Set the state with optimistic updates and error handling."""
        self._attr_is_on = turn_on
        self.async_write_ha_state()  # type: ignore[attr-defined]
        try:
            await self._call_switch_api(turn_on)
        except (HcuApiError, ConnectionError) as err:
            action = "on" if turn_on else "off"
            _LOGGER.error(
                "Failed to turn %s %s %s: %s", action, entity_type, self.name, err
            )
            self._attr_is_on = not turn_on  # Revert to previous state
            self.async_write_ha_state()  # type: ignore[attr-defined]
            raise command_failed(self.entity_id, err) from err  # type: ignore[attr-defined]


class HcuAccessMixin:
    """Mixin for entities that need PIN lookup and ACCESS_AUTHORIZATION_CHANNEL resolution."""

    coordinator: HcuCoordinator
    _attr_unique_id: str | None
    _device_id: str
    _channel_index: int
    _device: dict
    _channel: dict
    _client: HcuApiClient
    name: str | None
    hass: Any

    def _get_pin(self) -> str | None:
        """Return the PIN: device-specific first, then global config PIN as fallback."""
        config_entry = self.coordinator.config_entry
        pins = config_entry.options.get(CONF_DEVICE_PINS, {})
        if device_pin := pins.get(self._device.get("id")):
            _LOGGER.debug("Device '%s': using specified device pin", self.name)
            return device_pin
        _LOGGER.debug("Device '%s': no PIN available", self.name)
        return None

    def _find_authorization_channel(self) -> tuple[int, str] | None:
        """Find the ACCESS_AUTHORIZATION_CHANNEL index belonging to this channel."""
        config_entry = self.coordinator.config_entry
        auth_type = config_entry.data.get(CONF_AUTH_TYPE, "")
        if auth_type in (AUTH_TYPE_APP, AUTH_TYPE_DUAL):
            client_id = config_entry.data.get(CONF_APP_CLIENT_ID)
        else:
            client_id = config_entry.data.get(CONF_PLUGIN_CLIENT_ID)
        if not client_id:
            _LOGGER.error(
                "No clientId found for this integration. Triggering reconfiguration flow."
            )
            config_entry.async_start_reauth(self.hass)
            return None

        channels = self._device.get("functionalChannels", {})
        switch_group_index = self._channel.get("groupIndex")

        candidates: list[tuple[int, list[str]]] = []
        for ch_idx, ch_data in channels.items():
            if (
                ch_data.get("functionalChannelType")
                == CHANNEL_TYPE_ACCESS_AUTHORIZATION
                and ch_data.get("groupIndex") == switch_group_index
            ):
                candidates.append((int(ch_idx), list(ch_data.get("groups") or [])))

        if not candidates:
            channel_groups = list(self._channel.get("groups") or [])
            optional_features = self._channel.get("supportedOptionalFeatures")
            has_direct_auth_feature = (
                isinstance(optional_features, dict)
                and optional_features.get(FEATURE_ACCESS_AUTHORIZATION_ACTUATOR) is True
            )
            has_direct_auth_profile = any(
                (self._client.get_group_by_id(str(gid)) or {}).get("type")
                == GROUP_TYPE_ACCESS_AUTHORIZATION_PROFILE
                for gid in channel_groups
            )
            if has_direct_auth_feature or has_direct_auth_profile:
                candidates.append((int(self._channel_index), channel_groups))

        if not candidates:
            return None

        profiled: list[tuple[int, str]] = []
        client_authorized = False
        for ch_idx, group_ids in candidates:
            for group_id in group_ids:
                group = self._client.get_group_by_id(str(group_id)) or {}
                if (
                    group.get("type") == GROUP_TYPE_ACCESS_AUTHORIZATION_PROFILE
                    and client_id in (group.get("clientIds") or ())
                    and group.get("authorized") is not False
                    and group.get("active") is not False
                ):
                    client_authorized = True
                    profiled.append((ch_idx, group.get("label", "")))

        if not client_authorized:
            _LOGGER.error(
                "The Home Assistant Integration is not authorized to control device '%s' channel %s. "
                "Please open the Homematic IP app, go to → More → Access authorisations, "
                "add the 'Home Assistant Integration' user to an active authorisation profile for this device, "
                "then reload the integration in Home Assistant.",
                self._device_id,
                self._channel_index,
            )
            return None

        ir.async_delete_issue(
            hass=self.hass,
            domain=DOMAIN,
            issue_id=f"access_authorization_{self._device_id}_{self._channel_index}",
        )

        if len(profiled) > 1:
            _LOGGER.warning(
                "Multiple ACCESS_AUTHORIZATION_PROFILEs found for %s channel %s. Using first match.",
                self._device_id,
                self._channel_index,
            )

        return profiled[0]


class HcuBaseEntity(HcuConnectionMixin, CoordinatorEntity["HcuCoordinator"], Entity):
    """Base class for entities tied to a specific Homematic IP device channel."""

    _attr_should_poll = False
    _attr_has_entity_name = True

    def _apply_translation_key(self, translation_key: str) -> None:
        """Set translation key. Call _resolve_translation_prefix() from discovery after sibling counting."""
        self._base_translation_key = translation_key
        self._attr_translation_key = translation_key

    def _resolve_translation_prefix(self, has_siblings: bool) -> None:
        """Set {channel} placeholder — CH{n} when siblings exist, empty otherwise."""
        if not self._attr_has_entity_name:
            return
        if "channel_index" in getattr(self, "_attr_translation_placeholders", {}):
            return
        if has_siblings and self._channel.get("label"):
            self._attr_translation_placeholders = {
                "channel": f"CH{self._channel_index} "
            }
        else:
            self._attr_translation_placeholders = {"channel": ""}

    def __init__(
        self,
        coordinator: HcuCoordinator,
        client: HcuApiClient,
        device_data: dict[str, Any],
        channel_index: str,
        **kwargs: Any,
    ) -> None:
        """Initialize the base entity."""
        super().__init__(coordinator)
        self._client = client
        self._device_id = device_data["id"]
        self._channel_index_str = str(channel_index)
        self._channel_index = int(channel_index)
        self._attr_assumed_state = False

    def _set_entity_name(
        self,
        channel_label: str | None = None,
        feature_name: str | None = None,
        fallback_name: str | None = None,
        translation_key: str | None = None,
    ) -> None:
        """Set the entity name; Home Assistant prefixes it with the device name.

        - Feature entities (sensor, binary_sensor, button): "<channel label>
          <feature>", or just the feature (with a channel index when several
          unlabeled channels of the same type exist).
        - Main entities (switch, light, cover, ...): the channel label, or no
          name (None) so the entity shows the device name. Platforms may add a
          translated name with a channel index for multi-channel devices.
        """
        del fallback_name  # kept for the platform call sites
        self._attr_has_entity_name = True
        if translation_key:
            self._apply_translation_key(translation_key)
            if channel_label:
                self._attr_translation_placeholders = {
                    "channel": f"{channel_label} ",
                    "channel_index": "",
                }
            elif self._channel_index > 1 and self._get_same_type_channel_count() > 1:
                self._attr_translation_placeholders = {
                    "channel": "",
                    "channel_index": f" {self._channel_index}",
                }
            else:
                self._attr_translation_placeholders = {
                    "channel": "",
                    "channel_index": "",
                }
            with contextlib.suppress(AttributeError):
                del self._attr_name
            return

        if feature_name:
            if channel_label:
                self._attr_name = f"{channel_label} {feature_name}"
            elif self._channel_index > 1 and self._get_same_type_channel_count() > 1:
                # Only append the channel index on channels > 1 when the device
                # has several channels of this type, avoiding suffixes on lone
                # features on channels > 1.
                self._attr_name = f"{feature_name} {self._channel_index}"
            else:
                self._attr_name = feature_name
        elif channel_label:
            self._attr_name = channel_label
        else:
            self._attr_name = None

    def _set_channel_index_name(
        self, translation_key: str, channel_index: int | str
    ) -> None:
        """Name an unlabeled channel of a multi-channel device "<type> <index>".

        Home Assistant uses `_attr_name` whenever it is set, even to None, and
        then ignores the translation key, so `_attr_name` is removed here.
        """
        self._attr_translation_key = translation_key
        self._attr_translation_placeholders = {"channel_index": f" {channel_index}"}
        with contextlib.suppress(AttributeError):
            del self._attr_name

    def _get_same_type_channel_count(self) -> int:
        """Count functional channels of the same functionalChannelType in this device.

        Used to decide whether to append a channel index for disambiguation
        when multiple channels of the same type exist without user labels.
        """
        my_type = self._channel.get("functionalChannelType")
        if not my_type:
            return 1
        return sum(
            1
            for k, ch in (self._device.get("functionalChannels") or {}).items()
            if str(k) != "0" and ch.get("functionalChannelType") == my_type
        )

    def _get_functional_channel_count(self) -> int:
        """Count non-maintenance functional channels of the same type in this device."""
        return self._get_same_type_channel_count()

    @property
    def _device(self) -> dict[str, Any]:
        """Return the latest parent device data from the client's state cache."""
        return self._client.get_device_by_address(self._device_id) or {}

    @property
    def _channel(self) -> dict[str, Any]:
        """Return the latest channel data from the parent device's data structure."""
        return self._device.get("functionalChannels", {}).get(
            self._channel_index_str, {}
        )

    def _get_meta_group_label_from_channel_data(
        self, channel_data: dict[str, Any]
    ) -> str | None:
        """Finds the meta group label from a given channel's group list."""
        for gid in channel_data.get("groups") or []:
            if g := self._client.get_group_by_id(str(gid)):
                if (g.get("type") or "").upper() == "META":
                    return g.get("label")
        return None

    @property
    def _meta_group_label(self) -> str | None:
        """Return the meta group label from channel 0 or fall back to the current channel."""
        ch0 = (self._device.get("functionalChannels") or {}).get("0") or {}
        label = self._get_meta_group_label_from_channel_data(ch0)
        return (
            label
            if label is not None
            else self._get_meta_group_label_from_channel_data(self._channel)
        )

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information for the Home Assistant device registry."""
        hcu_device_id = self._client.hcu_device_id

        # If the entity belongs to the HCU itself, link it to the main HCU device
        if hcu_device_id and self._device_id in self._client.hcu_part_device_ids:
            return DeviceInfo(
                identifiers={(DOMAIN, hcu_device_id)},
            )

        model_type = self._device.get("modelType")
        meta = self._meta_group_label

        resolve_via = (
            _resolve_via_device_info(self.coordinator, hcu_device_id)
            if hcu_device_id and hcu_device_id != self._device_id
            else {}
        )
        # All fields go into the constructor: setting items afterwards is
        # deprecated since Home Assistant 2026.11 and slow (see
        # _resolve_via_device_info).
        extra: dict[str, Any] = dict(resolve_via)
        if model_type and model_type.lower().startswith(
            tuple(p.lower() for p in HOMEMATIC_MODEL_PREFIXES)
        ):
            extra["serial_number"] = self._device_id
        if meta is not None:
            extra["suggested_area"] = meta

        return DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
            name=self._device.get("label", "Unknown Device"),
            manufacturer=get_device_manufacturer(self._device),
            model=model_type,
            sw_version=self._device.get("firmwareVersion"),
            # A plain dict, so unpacking it is free (unlike a DeviceInfo).
            **cast(DeviceInfo, extra),
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = {
            **(super().extra_state_attributes or {}),
            "device_id": self._device_id,
            "channel_index": self._channel_index,
            "functional_channel_type": self._channel.get("functionalChannelType"),
            "is_group": False,
        }

        if self.coordinator.config_entry.options.get(CONF_ADVANCED_ATTRIBUTES, False):
            meta = self._meta_group_label
            if meta is not None:
                attrs["meta"] = meta
            if hasattr(self, "_attr_name"):
                attrs["attr_name"] = self._attr_name
            if hasattr(self, "_attr_has_entity_name"):
                attrs["attr_has_entity_name"] = self._attr_has_entity_name
            if hasattr(self, "_attr_translation_key"):
                attrs["attr_translation_key"] = self._attr_translation_key
            if hasattr(self, "object_id_base"):
                attrs["object_id_base"] = self.object_id_base
            if hasattr(self, "suggested_object_id"):
                attrs["suggested_object_id"] = self.suggested_object_id
            switchVisualization = self._channel.get("switchVisualization")
            if switchVisualization is not None:
                attrs["switch_visualization"] = switchVisualization
            channelRole = self._channel.get("channelRole")
            if channelRole is not None:
                attrs["channel_role"] = channelRole

        return attrs

    @property
    def available(self) -> bool:
        """Return True if the entity is available.

        Note: We intentionally do NOT check 'not self._channel' here because:
        - self._channel returns an empty dict {} when channel data is missing
        - Empty dicts are falsy in Python, causing false unavailability
        - Many channels may have sparse data or be temporarily omitted from HCU updates
        - This is normal behavior for devices like weather sensors (HmIP-SWO-PR) and sirens
        - Device reachability checks (permanentlyReachable and maintenance channel) are sufficient
        """
        if not self._hcu_connected or not self._device:
            return False

        # Devices that are permanently reachable (e.g., wired/powered devices)
        # are always available when connected
        if self._device.get("permanentlyReachable", False):
            return True

        # For non-permanently-reachable devices (e.g., battery-powered),
        # check the maintenance channel's reachability status
        maintenance_channel = self._device.get("functionalChannels", {}).get("0", {})
        return not maintenance_channel.get("unreach", False)

    def _get_internal_on_time(self) -> float | None:
        """Return onTime if the companion 'Use Internal On Time' config switch is ON, else None."""
        companion_uid = f"{self._device_id}_{self._channel_index}_use_internal_on_time"
        registry = er.async_get(self.hass)
        entity_id = registry.async_get_entity_id("switch", DOMAIN, companion_uid)
        if entity_id is None:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state != STATE_ON:
            return None
        internal_link = self._channel.get("internalLinkConfiguration") or {}
        on_time = self._channel.get("onTime") or internal_link.get("onTime") or 0
        if on_time == 0 or on_time == HMIP_ON_TIME_INFINITE:
            return None
        return float(on_time)

    def _get_ramp_time(self) -> float | None:
        """Return ramp time if the companion 'Ramp Time' number entity is > 0, else None."""
        companion_uid = f"{self._device_id}_{self._channel_index}_ramp_time"
        registry = er.async_get(self.hass)
        entity_id = registry.async_get_entity_id("number", DOMAIN, companion_uid)
        if entity_id is None:
            return None
        state = self.hass.states.get(entity_id)
        if state is None:
            return None
        try:
            value = float(state.state)
        except (ValueError, TypeError):
            return None
        return value if value > 0 else None

    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if self._device_id in self.coordinator.data:
            self._attr_assumed_state = False
            self.async_write_ha_state()


class HcuGroupBaseEntity(
    HcuConnectionMixin, CoordinatorEntity["HcuCoordinator"], Entity
):
    """Base class for entities that represent a Homematic IP group."""

    _attr_should_poll = False
    _attr_has_entity_name = True
    # Name of the group device when the HCU reports no label.
    _fallback_group_name: str | None = None

    def __init__(
        self,
        coordinator: HcuCoordinator,
        client: HcuApiClient,
        group_data: dict[str, Any],
    ) -> None:
        """Initialize the group base entity."""
        super().__init__(coordinator)
        self._client = client
        self._group_id = group_data["id"]
        self._attr_assumed_state = False

        # The group is its own device; the main entity shows the device name.
        self._attr_name = None
        self._attr_unique_id = self._group_id

    @property
    def _group_name(self) -> str:
        """Return the display name of the group device."""
        if label := self._group.get("label"):
            return self._format_label(label)
        return self._fallback_group_name or self._group_id

    @staticmethod
    def _format_label(label: str) -> str:
        """Format ALL_CAPS_UNDERSCORED labels to Title Case."""
        if label and label.isupper() and "_" in label:
            return label.replace("_", " ").strip().title()
        return label

    @property
    def _group(self) -> dict[str, Any]:
        """Return the latest group data from the client's state cache."""
        return self._client.get_group_by_id(self._group_id) or {}

    @property
    def _meta_group_label(self) -> str | None:
        if metaGroupId := self._group.get("metaGroupId"):
            if metaGroup := self._client.get_group_by_id(str(metaGroupId)):
                return metaGroup.get("label")
        return None

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information for this virtual group entity."""
        hcu_device_id = self._client.hcu_device_id
        group_type = self._group.get("type", "Group").replace("_", " ").title()
        model_name = f"{group_type} Group"
        meta = self._meta_group_label

        extra = _resolve_via_device_info(self.coordinator, hcu_device_id)
        if meta is not None:
            extra["suggested_area"] = meta

        return DeviceInfo(
            identifiers={(DOMAIN, self._group_id)},
            entry_type=dr.DeviceEntryType.SERVICE,
            name=self._device_name,
            manufacturer="Homematic IP",
            model=model_name,
            # A plain dict, so unpacking it is free (unlike a DeviceInfo).
            **cast(DeviceInfo, extra),
        )

    @property
    def _device_name(self) -> str:
        """Return the name of the group device."""
        return self._group_name

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = {
            **(super().extra_state_attributes or {}),
            "type": self._group.get("type"),
            "is_group": True,
        }
        meta = self._meta_group_label
        if meta is not None:
            attrs["meta"] = meta

        return attrs

    @property
    def available(self) -> bool:
        """Return True if the entity is available."""
        return self._hcu_connected and bool(self._group)

    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if self._group_id in self.coordinator.data:
            self._attr_assumed_state = False
            self.async_write_ha_state()


# Display names for ALARM_SWITCHING groups whose HCU label is a technical role.
ALARM_SWITCHING_DISPLAY_NAMES: dict[str, str] = {
    "SIREN": "Indoor Sirene",
}


class HcuAlarmSwitchingGroupEntity(HcuGroupBaseEntity):
    """Base for entities of an ALARM_SWITCHING group (siren and signal tests)."""

    @property
    def _device_name(self) -> str:
        """Return the group device name, readable for role labels."""
        raw_label = self._group.get("label") or ""
        return ALARM_SWITCHING_DISPLAY_NAMES.get(raw_label) or self._group_name


class SwitchingGroupMixin:
    """Mixin for group entities that support on/off switching (switch and light groups).

    This mixin provides common state management logic for groups that use the
    /hmip/group/switching/setState API endpoint.
    """

    _attr_is_on: bool | None
    _attr_assumed_state: bool
    _group_id: str
    _client: HcuApiClient

    @staticmethod
    def _extract_switching_group_state(group_data: dict[str, Any]) -> bool | None:
        """Return the live on/off state from group data, or None if unreported."""
        on_state = group_data.get("on")
        if on_state is not None:
            return bool(on_state)
        dim_level = group_data.get("dimLevel")
        if dim_level is not None:
            return dim_level > 0.0
        return None

    def _init_switching_group_state(self, group_data: dict[str, Any]) -> None:
        """Initialize switching group state from group data."""
        self._attr_is_on = self._extract_switching_group_state(group_data)

    @callback
    def _sync_switching_group_state(self) -> None:
        """Sync state from coordinator data, preserving last known state on null."""
        # Access _group through the group entity interface
        live_state = self._extract_switching_group_state(self._group)  # type: ignore[attr-defined]
        if live_state is not None:
            self._attr_is_on = live_state

    async def _async_set_switching_group_state(self, turn_on: bool) -> None:
        """Set switching group state with optimistic update and error handling."""
        previous_state = self._attr_is_on

        self._attr_is_on = turn_on
        self.async_write_ha_state()  # type: ignore[attr-defined]

        try:
            await self._client.async_set_switching_group_state(self._group_id, turn_on)
        except (HcuApiError, ConnectionError) as err:
            self._attr_is_on = previous_state
            self.async_write_ha_state()  # type: ignore[attr-defined]
            _LOGGER.error(
                "Failed to set switching group %s state to %s: %s",
                self._group_id,
                turn_on,
                err,
            )
            raise command_failed(self.entity_id, err) from err  # type: ignore[attr-defined]


class HcuSwitchingGroupBase(RestoreEntity, SwitchingGroupMixin, HcuGroupBaseEntity):
    """Base class for switching group entities (switch and light groups).

    This class consolidates the shared implementation for both HcuSwitchGroup
    and HcuLightGroup, eliminating code duplication while allowing subclasses
    to customize platform-specific attributes.
    """

    def __init__(
        self,
        coordinator: HcuCoordinator,
        client: HcuApiClient,
        group_data: dict[str, Any],
    ) -> None:
        """Initialize the switching group base."""
        super().__init__(coordinator, client, group_data)
        self._init_switching_group_state(group_data)

    async def async_added_to_hass(self) -> None:
        """Restore last known state when the HCU reports null on startup."""
        await super().async_added_to_hass()
        if self._attr_is_on is None:
            last_state = await self.async_get_last_state()
            if last_state is not None and last_state.state in (STATE_ON, STATE_OFF):
                self._attr_is_on = last_state.state == STATE_ON

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._sync_switching_group_state()
        super()._handle_coordinator_update()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the group on."""
        await self._async_set_switching_group_state(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the group off."""
        await self._async_set_switching_group_state(False)


class HcuHomeBaseEntity(
    HcuConnectionMixin, CoordinatorEntity["HcuCoordinator"], Entity
):
    """Base class for entities tied to the global 'home' object."""

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: HcuCoordinator,
        client: HcuApiClient,
    ) -> None:
        """Initialize the home base entity."""
        super().__init__(coordinator)
        self._client = client
        self._hcu_device_id = self._client.hcu_device_id
        self._home_uuid = (self._client.state.get("home") or {}).get("id")
        self._attr_assumed_state = False

    @property
    def _home(self) -> dict[str, Any]:
        """Return the latest home data from the client's state cache."""
        return self._client.state.get("home") or {}

    @property
    def device_info(self) -> DeviceInfo | None:
        """Link this entity to the main HCU device."""
        if self._hcu_device_id is None:
            return None
        return DeviceInfo(
            identifiers={(DOMAIN, self._hcu_device_id)},
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {**(super().extra_state_attributes or {}), "is_group": False}

    @property
    def available(self) -> bool:
        """Return True if the entity is available."""
        return self._hcu_connected and bool(self._home)

    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if self._home_uuid in self.coordinator.data:
            self._attr_assumed_state = False
            self.async_write_ha_state()
