"""Virtual HCU devices (HA Entity Bridge) as config subentries (#584)."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hcu_integration import async_migrate_entry
from custom_components.hcu_integration.const import (
    AUTH_TYPE_APP,
    AUTH_TYPE_PLUGIN,
    CONF_AUTH_TYPE,
    CONF_COMFORT_TEMPERATURE,
    CONF_HA_DEVICES,
    DOMAIN,
    SUBENTRY_TYPE_BRIDGE_DEVICE,
)
from custom_components.hcu_integration.coordinator import HcuCoordinator
from custom_components.hcu_integration.diagnostics import (
    async_get_config_entry_diagnostics,
)

pytestmark = pytest.mark.usefixtures("mock_async_zeroconf")

LAMP = {
    "id": "id-lamp",
    "name": "Lamp",
    "type": "LIGHT",
    "features": {"on_off": "light.lamp", "low_bat": "binary_sensor.lamp_battery"},
}
# Saved before the explicit type existed, with a legacy feature key.
DOOR = {"id": "id-door", "name": "Door", "features": {"door": "binary_sensor.door"}}


def _entry(devices: list[Any] | None = None, **kwargs: Any) -> MockConfigEntry:
    options = {CONF_COMFORT_TEMPERATURE: 20.0}
    if devices is not None:
        options[CONF_HA_DEVICES] = devices
    kwargs.setdefault(
        "data", {CONF_HOST: "192.0.2.10", CONF_AUTH_TYPE: AUTH_TYPE_PLUGIN}
    )
    return MockConfigEntry(
        domain=DOMAIN, version=7, options=options, unique_id="hcu-1", **kwargs
    )


async def _migrated(hass: HomeAssistant, devices: list[Any]) -> MockConfigEntry:
    entry = _entry(devices)
    entry.add_to_hass(hass)
    assert await async_migrate_entry(hass, entry)
    return entry


async def test_migration_keeps_ids_names_types_and_features(
    hass: HomeAssistant,
) -> None:
    entry = await _migrated(hass, [LAMP, DOOR])

    assert entry.version == 8
    assert CONF_HA_DEVICES not in entry.options
    assert entry.options[CONF_COMFORT_TEMPERATURE] == 20.0
    assert [
        (s.subentry_type, s.unique_id, s.title, dict(s.data))
        for s in entry.subentries.values()
    ] == [
        (
            SUBENTRY_TYPE_BRIDGE_DEVICE,
            "id-lamp",
            "Lamp",
            {"type": "LIGHT", "features": LAMP["features"]},
        ),
        (
            SUBENTRY_TYPE_BRIDGE_DEVICE,
            "id-door",
            "Door",
            {"features": DOOR["features"]},
        ),
    ]


async def test_migration_skips_invalid_and_known_devices(hass: HomeAssistant) -> None:
    """Running it again (after a downgrade) does not create duplicates."""
    entry = await _migrated(hass, [LAMP, LAMP, "light.old", {"name": "No ID"}])
    assert [s.unique_id for s in entry.subentries.values()] == ["id-lamp"]

    hass.config_entries.async_update_entry(
        entry, options={CONF_HA_DEVICES: [LAMP, DOOR]}, version=7
    )
    assert await async_migrate_entry(hass, entry)
    assert [s.unique_id for s in entry.subentries.values()] == ["id-lamp", "id-door"]


async def test_setup_passes_devices_to_bridge_and_reloads_on_change(
    hass: HomeAssistant,
) -> None:
    """The bridge gets the same devices as before, and every change reloads it."""
    entry = _entry([LAMP, DOOR])
    entry.add_to_hass(hass)
    client = MagicMock(plugin_id="plugin", state={"devices": {}, "groups": {}})
    client.disconnect = AsyncMock()
    with (
        patch("custom_components.hcu_integration.HcuApiClient", return_value=client),
        patch("custom_components.hcu_integration.HaEntityBridge") as bridge_cls,
        patch.object(HcuCoordinator, "async_setup", AsyncMock(return_value=True)),
        patch(
            "custom_components.hcu_integration.async_discover_entities",
            AsyncMock(return_value={}),
        ),
        patch("custom_components.hcu_integration.PLATFORMS", []),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert bridge_cls.call_count == 1
        assert bridge_cls.call_args.args[1] == [LAMP, DOOR]

        lamp, door = entry.subentries.values()
        hass.config_entries.async_update_subentry(entry, lamp, title="Desk lamp")
        await hass.async_block_till_done()
        assert bridge_cls.call_count == 2
        assert bridge_cls.call_args.args[1] == [{**LAMP, "name": "Desk lamp"}, DOOR]

        hass.config_entries.async_remove_subentry(entry, door.subentry_id)
        await hass.async_block_till_done()
        assert bridge_cls.call_count == 3
        assert bridge_cls.call_args.args[1] == [{**LAMP, "name": "Desk lamp"}]

        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_diagnostics_list_devices(hass: HomeAssistant) -> None:
    entry = await _migrated(hass, [LAMP])
    client = MagicMock(state={"devices": {}, "groups": {}, "home": {}})
    entry.runtime_data = MagicMock(client=client)
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["config_entry"]["subentries"] == [
        {
            "type": SUBENTRY_TYPE_BRIDGE_DEVICE,
            "title": "Lamp",
            "unique_id": "id-lamp",
            "data": {"type": "LIGHT", "features": LAMP["features"]},
        }
    ]


async def test_add_device(hass: HomeAssistant) -> None:
    entry = _entry()
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_BRIDGE_DEVICE), context={"source": "user"}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input={"device_type": "SWITCH"}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={
            "name": "Socket",
            "on_off": "switch.socket",
            "maintenance": {"unreach": "binary_sensor.socket_offline"},
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    (subentry,) = entry.subentries.values()
    assert subentry.title == "Socket"
    assert subentry.unique_id
    assert subentry.data == {
        "type": "SWITCH",
        "features": {
            "on_off": "switch.socket",
            "unreach": "binary_sensor.socket_offline",
        },
    }


async def test_edit_device_prefills_and_clears_fields(hass: HomeAssistant) -> None:
    entry = await _migrated(hass, [LAMP])
    subentry_id = next(iter(entry.subentries))
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    schema = result["data_schema"].schema
    defaults = {str(key): key for key in schema}
    assert defaults["name"].default() == "Lamp"
    assert defaults["on_off"].default() == "light.lamp"
    # A set maintenance entity keeps its section open.
    assert schema["maintenance"].options == {"collapsed": False}
    maintenance = {str(k): k.description for k in schema["maintenance"].schema.schema}
    assert maintenance["low_bat"] == {"suggested_value": "binary_sensor.lamp_battery"}

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={"name": "New lamp", "on_off": "light.new", "maintenance": {}},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    subentry = entry.subentries[subentry_id]
    assert (subentry.unique_id, subentry.title) == ("id-lamp", "New lamp")
    assert subentry.data == {"type": "LIGHT", "features": {"on_off": "light.new"}}


async def test_edit_legacy_device(hass: HomeAssistant) -> None:
    """Missing type and legacy feature key are resolved and saved in the new form."""
    entry = await _migrated(hass, [DOOR])
    result = await entry.start_subentry_reconfigure_flow(
        hass, next(iter(entry.subentries))
    )
    marker = next(k for k in result["data_schema"].schema if k == "contact_sensor")
    assert marker.default() == "binary_sensor.door"
    await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={"name": "Door", "contact_sensor": "binary_sensor.door"},
    )
    (subentry,) = entry.subentries.values()
    assert subentry.data == {
        "type": "CONTACT_SENSOR",
        "features": {"contact_sensor": "binary_sensor.door"},
    }


async def test_app_user_cannot_add_devices(hass: HomeAssistant) -> None:
    entry = _entry(data={CONF_HOST: "192.0.2.10", CONF_AUTH_TYPE: AUTH_TYPE_APP})
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_BRIDGE_DEVICE), context={"source": "user"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "plugin_user_required"


async def test_own_entities_are_not_offered(hass: HomeAssistant) -> None:
    entry = await _migrated(hass, [LAMP])
    registry = er.async_get(hass)
    own = registry.async_get_or_create("light", DOMAIN, "own", config_entry=entry)
    registry.async_get_or_create("light", "other", "foreign")
    result = await entry.start_subentry_reconfigure_flow(
        hass, next(iter(entry.subentries))
    )
    on_off = result["data_schema"].schema["on_off"]
    assert on_off.config["exclude_entities"] == [own.entity_id]
