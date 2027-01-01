# custom_components/hcu_integration/__init__.py
"""The Homematic IP Local (HCU) integration."""

from __future__ import annotations

import logging
from types import MappingProxyType
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    issue_registry as ir,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store

from . import event
from .alarm_code import lockout_store_key
from .api import HcuApiClient
from .const import (
    AUTH_TYPE_PLUGIN,
    CONF_ADVANCED_DEBUGGING,
    CONF_ALARM_CODE_ARM_REQUIRED,
    CONF_ALARM_CODE_HASH,
    CONF_APP_CLIENT_ID,
    CONF_APP_TOKEN,
    CONF_AUTH_PORT,
    CONF_AUTH_TYPE,
    CONF_BRIDGE_DEVICE_TYPE,
    CONF_BRIDGE_FEATURES,
    CONF_DEV,
    CONF_DEVICE_PINS,
    CONF_DISABLE_UNCONFIGURED_CHANNELS,
    CONF_ENTITY_PREFIX,
    CONF_HA_DEVICES,
    CONF_HCU_SGTIN,
    CONF_PLUGIN_CLIENT_ID,
    CONF_PLUGIN_TOKEN,
    CONF_UNIQUE_PLUGIN_ID,
    CONF_WEBSOCKET_PORT,
    CONF_ZEROCONF_NAME,
    CONF_ZEROCONF_TYPE,
    DEFAULT_ADVANCED_DEBUGGING,
    DEFAULT_DEV,
    DEFAULT_DISABLE_UNCONFIGURED_CHANNELS,
    DOMAIN,
    PLATFORMS,
    PLUGIN_ID,
    SUBENTRY_TYPE_BRIDGE_DEVICE,
)
from .coordinator import HcuConfigEntry, HcuCoordinator
from .discovery import async_discover_entities
from .ha_entity_bridge import HaEntityBridge
from .services import async_register_services
from .util import get_entry_coordinator

_LOGGER = logging.getLogger(__name__)


CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the HCU component.

    Services are entry-independent: they are registered once here, before
    any config entry is set up, and never unregistered. This avoids a race
    where entities from a config entry become available (and start firing
    state changes that automations react to) before the services they call
    exist — or stop existing while entities are still around during a
    reload. `_get_client_for_service()` raises a clear error if a service
    is called without a loaded config entry.
    """
    async_register_services(hass)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate config entry to latest version."""
    _LOGGER.info("Migrating HCU config entry from version %d", entry.version)

    if entry.version > 8:
        _LOGGER.warning(
            "Config entry is from a newer version (%d) — downgrading to v8. "
            "Some settings from the newer version may be lost.",
            entry.version,
        )
        hass.config_entries.async_update_entry(entry, version=8)
        return True

    new_data = dict(entry.data)

    # v1 → v2: remove legacy configurable ports, rename fields
    _remove = {CONF_AUTH_PORT, CONF_WEBSOCKET_PORT, "system_pin"}
    _rename = {
        "token": CONF_PLUGIN_TOKEN,
        "client_id": CONF_PLUGIN_CLIENT_ID,
        "access_point_id": CONF_HCU_SGTIN,
    }
    new_data = {_rename.get(k, k): v for k, v in new_data.items() if k not in _remove}

    # Ensure all v2 fields exist with safe defaults
    new_data.setdefault(CONF_AUTH_TYPE, AUTH_TYPE_PLUGIN)
    new_data.setdefault(CONF_APP_TOKEN, "")
    new_data.setdefault(CONF_APP_CLIENT_ID, "")
    new_data.setdefault(CONF_HCU_SGTIN, "")

    # v2 → v3: remove global PIN (lock PIN configuration removed from UI)
    new_data.pop("pin", None)

    # v3 → v4: enable disable_unconfigured_channels for all existing entries
    new_options = dict(entry.options)
    new_options.setdefault(
        CONF_DISABLE_UNCONFIGURED_CHANNELS, DEFAULT_DISABLE_UNCONFIGURED_CHANNELS
    )

    # v4 → v5: add dev flag (developer mode disabled by default)
    new_options.setdefault(CONF_DEV, DEFAULT_DEV)

    # v6 → v7: the entity name prefix is gone; entities use Home Assistant's
    # naming (device name + entity name). Tell users who had one why names
    # changed and how to group devices instead.
    if prefix := new_data.pop(CONF_ENTITY_PREFIX, ""):
        ir.async_create_issue(
            hass,
            DOMAIN,
            f"entity_prefix_removed_{entry.entry_id}",
            is_fixable=False,
            is_persistent=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key="entity_prefix_removed",
            translation_placeholders={"prefix": str(prefix)},
        )

    # v7 → v8: every virtual HCU device (HA Entity Bridge) is its own subentry
    _migrate_bridge_devices(hass, entry, new_options.pop(CONF_HA_DEVICES, []))

    hass.config_entries.async_update_entry(
        entry, data=new_data, options=new_options, version=8
    )
    _LOGGER.info("Migrated HCU config entry to v8")
    return True


def _migrate_bridge_devices(
    hass: HomeAssistant, entry: ConfigEntry, devices: list[Any]
) -> None:
    """Create a subentry for each bridge device stored in the options.

    The device ID becomes the subentry unique_id. The HCU knows the device by
    this ID, so devices already included there keep working without re-pairing.
    """
    known_ids = {subentry.unique_id for subentry in entry.subentries.values()}
    for device in devices:
        if not isinstance(device, dict) or not device.get("id"):
            _LOGGER.warning("Skipping invalid HA Entity Bridge device: %s", device)
            continue
        device_id = str(device["id"])
        if device_id in known_ids:
            continue
        known_ids.add(device_id)
        data = {CONF_BRIDGE_FEATURES: dict(device.get("features") or {})}
        if device_type := device.get("type"):
            data[CONF_BRIDGE_DEVICE_TYPE] = device_type
        hass.config_entries.async_add_subentry(
            entry,
            ConfigSubentry(
                data=MappingProxyType(data),
                subentry_type=SUBENTRY_TYPE_BRIDGE_DEVICE,
                title=device.get("name") or device_id,
                unique_id=device_id,
            ),
        )


def _bridge_devices(entry: ConfigEntry) -> list[dict[str, Any]]:
    """Return the virtual HCU devices of an entry in the format of the bridge."""
    return [
        {**subentry.data, "id": subentry.unique_id, "name": subentry.title}
        for subentry in entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_TYPE_BRIDGE_DEVICE
    ]


async def async_setup_entry(hass: HomeAssistant, entry: HcuConfigEntry) -> bool:
    """Set up Homematic IP Local (HCU) from a config entry."""
    # CONF_UNIQUE_PLUGIN_ID is set when re-pairing with developer mode enabled,
    # and on entries paired or re-paired on 2.2.0-beta2 to 2.2.0 regardless of
    # developer mode; all other entries fall back to PLUGIN_ID.
    plugin_id = entry.data.get(CONF_UNIQUE_PLUGIN_ID) or PLUGIN_ID

    client = HcuApiClient(
        hass,
        entry.data[CONF_HOST],
        entry.data.get(CONF_PLUGIN_TOKEN, ""),
        async_get_clientsession(hass),
        client_id=entry.data.get(CONF_PLUGIN_CLIENT_ID, ""),
        auth_type=entry.data.get(CONF_AUTH_TYPE, ""),
        access_point_id=entry.data.get(CONF_HCU_SGTIN, ""),
        app_token=entry.data.get(CONF_APP_TOKEN, ""),
        advanced_debugging=entry.options.get(
            CONF_ADVANCED_DEBUGGING, DEFAULT_ADVANCED_DEBUGGING
        ),
        plugin_id=plugin_id,
    )

    bridge = HaEntityBridge(
        hass, _bridge_devices(entry), client._send_message, client.plugin_id
    )
    client.set_ha_entity_bridge(bridge)

    coordinator = HcuCoordinator(hass, client, entry)
    coordinator._ha_bridge = bridge

    try:
        setup_ok = await coordinator.async_setup()
    except ConfigEntryAuthFailed:
        await client.disconnect()
        await client.disconnect_plugin()
        raise
    if not setup_ok:
        await client.disconnect()
        await client.disconnect_plugin()
        raise ConfigEntryNotReady(
            f"Failed to connect to Homematic IP HCU at {entry.data[CONF_HOST]}"
        )

    entry.runtime_data = coordinator
    bridge.start_listening()

    initial_entities = await async_discover_entities(hass, client, entry, coordinator)
    # Merge any entities that may have been dynamically discovered during setup
    for plat, ents in initial_entities.items():
        existing_list = coordinator.entities.setdefault(plat, [])
        existing_uids = {
            e.unique_id
            for e in existing_list
            if getattr(e, "unique_id", None) is not None
        }
        for e in ents:
            uid = getattr(e, "unique_id", None)
            if uid is not None and uid in existing_uids:
                continue
            existing_list.append(e)

    coordinator._event_entities = {}
    for e in coordinator.entities.get(Platform.EVENT, []):
        if not isinstance(e, event.TriggerableEvent):
            continue
        lookup_key = coordinator._get_visible_channel_idx(
            e._device_id, e._channel_index_str
        )
        coordinator._event_entities[(e._device_id, lookup_key)] = e

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(async_reload_entry))

    if entry.data.get(CONF_AUTH_TYPE, AUTH_TYPE_PLUGIN) == AUTH_TYPE_PLUGIN:
        _LOGGER.info(
            "This entry uses Plugin User only. "
            "Reconfigure to 'DualBridge' to also enable App User features (e.g. getCurrentState via REST)."
        )

    return True


async def async_unload_entry(hass: HomeAssistant, entry: HcuConfigEntry) -> bool:
    """Unload a config entry."""
    coordinator = entry.runtime_data

    if hasattr(coordinator, "_ha_bridge") and coordinator._ha_bridge:
        coordinator._ha_bridge.stop_listening()

    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        await coordinator.client.disconnect()

    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: HcuConfigEntry) -> None:
    """Delete the stored wrong-code counters of a removed config entry."""
    store: Store[dict] = Store(hass, 1, lockout_store_key(entry.entry_id))
    await store.async_remove()


# Data keys that only describe how to find the HCU again; changing them needs
# no reload (they are learned from zeroconf while the entry is running).
_DATA_KEYS_WITHOUT_RELOAD = (CONF_ZEROCONF_NAME, CONF_ZEROCONF_TYPE)
# Options read live by the entities: changing them needs no reload.
_OPTION_KEYS_WITHOUT_RELOAD = (
    CONF_DEVICE_PINS,
    CONF_ALARM_CODE_HASH,
    CONF_ALARM_CODE_ARM_REQUIRED,
)


async def async_reload_entry(hass: HomeAssistant, entry: HcuConfigEntry) -> None:
    """Reload config entry when options are updated (excluding runtime PIN updates)."""
    coordinator = get_entry_coordinator(entry)
    if coordinator is not None:
        prev_data_all = coordinator._previous_data
        prev_data = {
            k: v for k, v in prev_data_all.items() if k not in _DATA_KEYS_WITHOUT_RELOAD
        }
        curr_data = {
            k: v for k, v in entry.data.items() if k not in _DATA_KEYS_WITHOUT_RELOAD
        }
        zeroconf_changed = any(
            prev_data_all.get(k) != entry.data.get(k) for k in _DATA_KEYS_WITHOUT_RELOAD
        )
        prev_opts = {
            k: v
            for k, v in coordinator._previous_options.items()
            if k not in _OPTION_KEYS_WITHOUT_RELOAD
        }
        curr_opts = {
            k: v
            for k, v in entry.options.items()
            if k not in _OPTION_KEYS_WITHOUT_RELOAD
        }
        pins_changed = any(
            coordinator._previous_options.get(k) != entry.options.get(k)
            for k in _OPTION_KEYS_WITHOUT_RELOAD
        )
        coordinator._previous_data = dict(entry.data)
        coordinator._previous_options = dict(entry.options)
        if (
            prev_data == curr_data
            and prev_opts == curr_opts
            and (pins_changed or zeroconf_changed)
        ):
            _LOGGER.debug(
                "Skipping integration reload for entry %s (only device PINs, "
                "the alarm code or zeroconf details changed)",
                entry.entry_id,
            )
            return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_remove_config_entry_device(
    hass: HomeAssistant, config_entry: HcuConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Allow deleting a device in Home Assistant once the HCU no longer has it.

    Devices and groups that still exist on the HCU (and the HCU itself) would
    come back on the next start, so they must be removed in the Homematic IP
    app instead.
    """
    coordinator = get_entry_coordinator(config_entry)
    if coordinator is None:
        # Not connected: the integration cannot check, so the user decides.
        return True
    state = coordinator.client.state
    known_ids = set(state.get("devices", {})) | set(state.get("groups", {}))
    return not any(
        domain == DOMAIN and identifier in known_ids
        for domain, identifier in device_entry.identifiers
    )
