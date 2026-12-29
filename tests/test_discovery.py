"""Tests for device and group discovery."""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

from homeassistant.components.light import ColorMode, LightEntityFeature
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hcu_integration.binary_sensor import HcuSecurityAlarmBinarySensor
from custom_components.hcu_integration.button import (
    HcuAcknowledgeSafetyAlarmButton,
    HcuDoorPullLatchButton,
)
from custom_components.hcu_integration.const import (
    AUTH_TYPE_DUAL,
    CONF_DISABLE_UNCONFIGURED_CHANNELS,
    DOMAIN,
    SYSTEM_RULE_GROUPS,
    VENTILATION_STATE_ON,
)
from custom_components.hcu_integration.discovery import (
    _is_channel_light,
    async_discover_entities,
)
from custom_components.hcu_integration.fan import HcuFan
from custom_components.hcu_integration.light import HcuLight, HcuLightGroup
from custom_components.hcu_integration.number import HcuConfigRampTime
from custom_components.hcu_integration.select import HcuPowerUpSwitchState
from custom_components.hcu_integration.sensor import HcuGroupOnTimeSensor
from custom_components.hcu_integration.switch import (
    HcuConfigUseInternalOnTime,
    HcuSwitch,
    HcuSwitchGroup,
)
from custom_components.hcu_integration.text import HcuDevicePin


def test_heat_demand_rules_in_system_rule_groups():
    """Test that heat demand rule group types are recognized as system rule groups."""
    assert "HEAT_DEMAND_RULE" in SYSTEM_RULE_GROUPS
    assert "HEAT_DEMAND_RULE_WITH_LEAD_ROOM" in SYSTEM_RULE_GROUPS


@pytest.mark.parametrize(
    "group_type,group_label",
    [
        ("HEAT_DEMAND_RULE", "Heat Demand Rule"),
        ("HEAT_DEMAND_RULE_WITH_LEAD_ROOM", "Heat Demand Lead Room Rule"),
    ],
)
async def test_heat_demand_rule_group_skipped_without_warning(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
    caplog: pytest.LogCaptureFixture,
    group_type: str,
    group_label: str,
):
    """Test that heat demand rule groups are skipped without logging a warning."""
    mock_hcu_client.state = {
        "devices": {},
        "groups": {
            "heat-demand-rule-id": {
                "id": "heat-demand-rule-id",
                "type": group_type,
                "label": group_label,
                "channels": ["some_channel"],
            }
        },
    }

    with caplog.at_level(logging.DEBUG):
        entities = await async_discover_entities(
            hass, mock_hcu_client, mock_config_entry, mock_coordinator
        )

    # No entities created for any platform from heat demand rules
    for platform_entities in entities.values():
        assert len(platform_entities) == 0

    # Ensure no warning was logged for unknown group type
    assert not any(
        record.levelno >= logging.WARNING and "Unknown group type" in record.message
        for record in caplog.records
    )

    # Ensure debug message confirms skipping system rule group
    assert any(
        f"Skipping system rule group '{group_label}'" in record.message
        for record in caplog.records
    )


async def test_extended_linked_switching_group_with_switch_visualization_light(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
):
    """Test that EXTENDED_LINKED_SWITCHING group with switchVisualization=LIGHT becomes HcuLightGroup."""
    mock_hcu_client.state = {
        "devices": {
            "dev-switch-1": {
                "id": "dev-switch-1",
                "label": "Light Switch",
                "type": "BRAND_SWITCH_MEASURING",
                "functionalChannels": {
                    "0": {"functionalChannelType": "DEVICE_BASE"},
                    "1": {
                        "functionalChannelType": "SWITCH_MEASURING_CHANNEL",
                        "switchVisualization": "LIGHT",
                        "groups": ["group-light-1"],
                    },
                },
            }
        },
        "groups": {
            "group-light-1": {
                "id": "group-light-1",
                "type": "EXTENDED_LINKED_SWITCHING",
                "label": "Garden Lights Group",
                "on": False,
                "onTime": 120.0,
                "channels": [
                    {"deviceId": "dev-switch-1", "channelIndex": 1},
                ],
            }
        },
    }
    mock_hcu_client.get_group_by_id.side_effect = lambda gid: mock_hcu_client.state[
        "groups"
    ].get(gid)

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    # Main group entity should be in Platform.LIGHT
    light_groups = [e for e in entities[Platform.LIGHT] if isinstance(e, HcuLightGroup)]
    assert len(light_groups) == 1
    assert light_groups[0].unique_id == "group-light-1"

    # No switch group entity should be in Platform.SWITCH
    switch_groups = [
        e for e in entities[Platform.SWITCH] if isinstance(e, HcuSwitchGroup)
    ]
    assert len(switch_groups) == 0

    # Diagnostic on-time sensor should still be in Platform.SENSOR
    on_time_sensors = [
        e for e in entities[Platform.SENSOR] if isinstance(e, HcuGroupOnTimeSensor)
    ]
    assert len(on_time_sensors) == 1
    assert on_time_sensors[0].unique_id == "group-light-1_on_time"


async def test_extended_linked_switching_group_with_dimmer(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
):
    """Test that switching group containing a DIMMER_CHANNEL becomes HcuLightGroup."""
    mock_hcu_client.state = {
        "devices": {
            "dev-dimmer-1": {
                "id": "dev-dimmer-1",
                "label": "Living Room Dimmer",
                "type": "DIMMER",
                "functionalChannels": {
                    "0": {"functionalChannelType": "DEVICE_BASE"},
                    "1": {
                        "functionalChannelType": "DIMMER_CHANNEL",
                        "groups": ["group-dimmer-1"],
                    },
                },
            }
        },
        "groups": {
            "group-dimmer-1": {
                "id": "group-dimmer-1",
                "type": "EXTENDED_LINKED_SWITCHING",
                "label": "Living Room Group",
                "on": True,
                "channels": [
                    {"deviceId": "dev-dimmer-1", "channelIndex": 1},
                ],
            }
        },
    }
    mock_hcu_client.get_group_by_id.side_effect = lambda gid: mock_hcu_client.state[
        "groups"
    ].get(gid)

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    light_groups = [e for e in entities[Platform.LIGHT] if isinstance(e, HcuLightGroup)]
    assert len(light_groups) == 1
    assert light_groups[0].unique_id == "group-dimmer-1"

    switch_groups = [
        e for e in entities[Platform.SWITCH] if isinstance(e, HcuSwitchGroup)
    ]
    assert len(switch_groups) == 0


async def test_universal_dimming_channel_discovers_light_ramp_time_and_light_group(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
):
    """UNIVERSAL_DIMMING_CHANNEL (e.g. HmIP-UDI-PB2) creates HcuLight, ramp time, and light group."""
    mock_hcu_client.state = {
        "devices": {
            "dev-udi-1": {
                "id": "dev-udi-1",
                "label": "Bedroom Dimmer",
                "modelType": "HmIP-UDI-PB2",
                "modelId": 620,
                "type": "UNIVERSAL_DIMMING_PUSH_BUTTON",
                "functionalChannels": {
                    "0": {"functionalChannelType": "DEVICE_BASE"},
                    "1": {
                        "functionalChannelType": "UNIVERSAL_DIMMING_CHANNEL",
                        "channelRole": "DIMMING_ACTUATOR",
                        "switchVisualization": "LIGHT",
                        "on": True,
                        "dimLevel": 1.0,
                        "rampTime": 0.0,
                        "powerUpSwitchState": "PERMANENT_OFF",
                        "internalLinkConfiguration": {
                            "internalLinkConfigurationType": "TRIPLE_INPUT_DIMMER",
                            "onTime": 111600.0,
                        },
                        "groups": ["group-udi-1"],
                    },
                },
            }
        },
        "groups": {
            "group-udi-1": {
                "id": "group-udi-1",
                "type": "SWITCHING",
                "label": "Bedroom Lights",
                "on": True,
                "channels": [
                    {"deviceId": "dev-udi-1", "channelIndex": 1},
                ],
            }
        },
    }
    mock_hcu_client.get_device_by_address.side_effect = lambda dev_id: (
        mock_hcu_client.state["devices"].get(dev_id)
    )
    mock_hcu_client.get_group_by_id.side_effect = lambda gid: mock_hcu_client.state[
        "groups"
    ].get(gid)

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    lights = [e for e in entities[Platform.LIGHT] if isinstance(e, HcuLight)]
    assert len(lights) == 1
    light = lights[0]
    assert light.unique_id == "dev-udi-1_1_light"
    assert light.color_mode == ColorMode.BRIGHTNESS
    assert light.supported_color_modes == {ColorMode.BRIGHTNESS}
    assert light.supported_features & LightEntityFeature.TRANSITION
    assert light.is_on is True
    assert light.brightness == 255

    ramp_times = [
        e for e in entities[Platform.NUMBER] if isinstance(e, HcuConfigRampTime)
    ]
    assert len(ramp_times) == 1

    on_time_switches = [
        e
        for e in entities[Platform.SWITCH]
        if isinstance(e, HcuConfigUseInternalOnTime)
    ]
    assert len(on_time_switches) == 1

    light_groups = [e for e in entities[Platform.LIGHT] if isinstance(e, HcuLightGroup)]
    assert len(light_groups) == 1
    assert light_groups[0].unique_id == "group-udi-1"

    switch_groups = [
        e for e in entities[Platform.SWITCH] if isinstance(e, HcuSwitchGroup)
    ]
    assert len(switch_groups) == 0

    light.hass = hass
    light.async_write_ha_state = MagicMock()
    await light.async_turn_on(brightness=128)
    mock_hcu_client.async_set_dim_level.assert_awaited_once_with(
        "dev-udi-1", 1, pytest.approx(128 / 255.0), None
    )


async def test_switching_group_with_button_and_light(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
):
    """Test that a direct connection linking a button (input) and a light switch becomes HcuLightGroup."""
    mock_hcu_client.state = {
        "devices": {
            "dev-button-1": {
                "id": "dev-button-1",
                "label": "Wall Switch Button",
                "type": "PUSH_BUTTON",
                "functionalChannels": {
                    "0": {"functionalChannelType": "DEVICE_BASE"},
                    "1": {
                        "functionalChannelType": "SINGLE_KEY_CHANNEL",
                        "groups": ["group-direct-link-1"],
                    },
                },
            },
            "dev-light-1": {
                "id": "dev-light-1",
                "label": "Ceiling Light",
                "type": "BRAND_SWITCH_NOTIFICATION_LIGHT",
                "functionalChannels": {
                    "0": {"functionalChannelType": "DEVICE_BASE"},
                    "1": {
                        "functionalChannelType": "SWITCH_CHANNEL",
                        "switchVisualization": "LIGHT",
                        "groups": ["group-direct-link-1"],
                    },
                },
            },
        },
        "groups": {
            "group-direct-link-1": {
                "id": "group-direct-link-1",
                "type": "LINKED_SWITCHING",
                "label": "Direct Link Ceiling Light",
                "on": False,
                "channels": [
                    {"deviceId": "dev-button-1", "channelIndex": 1},
                    {"deviceId": "dev-light-1", "channelIndex": 1},
                ],
            }
        },
    }
    mock_hcu_client.get_group_by_id.side_effect = lambda gid: mock_hcu_client.state[
        "groups"
    ].get(gid)

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    # Input channel is ignored; actuator is a light -> group is a LightGroup
    light_groups = [e for e in entities[Platform.LIGHT] if isinstance(e, HcuLightGroup)]
    assert len(light_groups) == 1
    assert light_groups[0].unique_id == "group-direct-link-1"

    switch_groups = [
        e for e in entities[Platform.SWITCH] if isinstance(e, HcuSwitchGroup)
    ]
    assert len(switch_groups) == 0


async def test_switching_group_with_outlet_stays_switch(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
):
    """Test that a switching group with switchVisualization=OUTLET remains HcuSwitchGroup."""
    mock_hcu_client.state = {
        "devices": {
            "dev-socket-1": {
                "id": "dev-socket-1",
                "label": "Coffee Socket",
                "type": "PLUGABLE_SWITCH_MEASURING",
                "functionalChannels": {
                    "0": {"functionalChannelType": "DEVICE_BASE"},
                    "1": {
                        "functionalChannelType": "SWITCH_MEASURING_CHANNEL",
                        "switchVisualization": "OUTLET",
                        "groups": ["group-socket-1"],
                    },
                },
            }
        },
        "groups": {
            "group-socket-1": {
                "id": "group-socket-1",
                "type": "EXTENDED_LINKED_SWITCHING",
                "label": "Coffee Machine Group",
                "on": False,
                "channels": [
                    {"deviceId": "dev-socket-1", "channelIndex": 1},
                ],
            }
        },
    }
    mock_hcu_client.get_group_by_id.side_effect = lambda gid: mock_hcu_client.state[
        "groups"
    ].get(gid)

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    # Group must remain HcuSwitchGroup
    switch_groups = [
        e for e in entities[Platform.SWITCH] if isinstance(e, HcuSwitchGroup)
    ]
    assert len(switch_groups) == 1
    assert switch_groups[0].unique_id == "group-socket-1"

    # No light group
    light_groups = [e for e in entities[Platform.LIGHT] if isinstance(e, HcuLightGroup)]
    assert len(light_groups) == 0


async def test_switching_group_with_mixed_light_and_outlet_stays_switch(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
):
    """Test that a mixed switching group (light + outlet) remains HcuSwitchGroup."""
    mock_hcu_client.state = {
        "devices": {
            "dev-light-1": {
                "id": "dev-light-1",
                "label": "Desk Light",
                "type": "BRAND_SWITCH",
                "functionalChannels": {
                    "1": {
                        "functionalChannelType": "SWITCH_CHANNEL",
                        "switchVisualization": "LIGHT",
                        "groups": ["group-mixed-1"],
                    },
                },
            },
            "dev-socket-1": {
                "id": "dev-socket-1",
                "label": "Desk Socket",
                "type": "PLUGABLE_SWITCH",
                "functionalChannels": {
                    "1": {
                        "functionalChannelType": "SWITCH_CHANNEL",
                        "switchVisualization": "OUTLET",
                        "groups": ["group-mixed-1"],
                    },
                },
            },
        },
        "groups": {
            "group-mixed-1": {
                "id": "group-mixed-1",
                "type": "SWITCHING",
                "label": "Mixed Desk Group",
                "on": True,
                "channels": [
                    {"deviceId": "dev-light-1", "channelIndex": 1},
                    {"deviceId": "dev-socket-1", "channelIndex": 1},
                ],
            }
        },
    }
    mock_hcu_client.get_group_by_id.side_effect = lambda gid: mock_hcu_client.state[
        "groups"
    ].get(gid)

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    switch_groups = [
        e for e in entities[Platform.SWITCH] if isinstance(e, HcuSwitchGroup)
    ]
    assert len(switch_groups) == 1
    assert switch_groups[0].unique_id == "group-mixed-1"

    light_groups = [e for e in entities[Platform.LIGHT] if isinstance(e, HcuLightGroup)]
    assert len(light_groups) == 0


async def test_switching_group_with_switch_having_key_role_stays_switch(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
):
    """Test that an outlet actuator whose channel has channelRole=KEY_OR_SWITCH_FOR_GROUP keeps the group as switch."""
    mock_hcu_client.state = {
        "devices": {
            "dev-light-1": {
                "id": "dev-light-1",
                "label": "Ceiling Light",
                "type": "BRAND_SWITCH",
                "functionalChannels": {
                    "1": {
                        "functionalChannelType": "SWITCH_CHANNEL",
                        "switchVisualization": "LIGHT",
                        "groups": ["group-role-test"],
                    },
                },
            },
            "dev-socket-1": {
                "id": "dev-socket-1",
                "label": "Wall Plug Outlet",
                "type": "PLUGABLE_SWITCH",
                "functionalChannels": {
                    "1": {
                        "functionalChannelType": "SWITCH_CHANNEL",
                        "channelRole": "KEY_OR_SWITCH_FOR_GROUP",
                        "switchVisualization": "OUTLET",
                        "groups": ["group-role-test"],
                    },
                },
            },
        },
        "groups": {
            "group-role-test": {
                "id": "group-role-test",
                "type": "SWITCHING",
                "label": "Role Test Group",
                "on": True,
                "channels": [
                    {"deviceId": "dev-light-1", "channelIndex": 1},
                    {"deviceId": "dev-socket-1", "channelIndex": 1},
                ],
            }
        },
    }
    mock_hcu_client.get_group_by_id.side_effect = lambda gid: mock_hcu_client.state[
        "groups"
    ].get(gid)

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    switch_groups = [
        e for e in entities[Platform.SWITCH] if isinstance(e, HcuSwitchGroup)
    ]
    assert len(switch_groups) == 1
    assert switch_groups[0].unique_id == "group-role-test"

    light_groups = [e for e in entities[Platform.LIGHT] if isinstance(e, HcuLightGroup)]
    assert len(light_groups) == 0


def test_is_channel_light_actuator_precedence():
    """Test that switch actuator types take precedence over channelRole in _is_channel_light."""
    from custom_components.hcu_integration.discovery import _is_channel_light

    # Switch channel with channelRole=KEY_OR_SWITCH_FOR_GROUP and OUTLET -> False (non-light actuator)
    outlet_channel = {
        "functionalChannelType": "SWITCH_CHANNEL",
        "channelRole": "KEY_OR_SWITCH_FOR_GROUP",
        "switchVisualization": "OUTLET",
    }
    assert _is_channel_light(outlet_channel, 1) is False

    # Switch channel with channelRole=KEY_OR_SWITCH_FOR_GROUP and LIGHT -> True (light actuator)
    light_switch_channel = {
        "functionalChannelType": "SWITCH_CHANNEL",
        "channelRole": "KEY_OR_SWITCH_FOR_GROUP",
        "switchVisualization": "LIGHT",
    }
    assert _is_channel_light(light_switch_channel, 1) is True

    # Pure button channel with channelRole=KEY_OR_SWITCH_FOR_GROUP -> None (ignored non-actuator)
    button_channel = {
        "functionalChannelType": "SINGLE_KEY_CHANNEL",
        "channelRole": "KEY_OR_SWITCH_FOR_GROUP",
    }
    assert _is_channel_light(button_channel, 1) is None


@pytest.mark.parametrize(
    "group_type",
    [
        "EXTENDED_LINKED_SWITCHING",
        "LINKED_SWITCHING",
        "SWITCHING",
        "SWITCHING_PROFILE",
    ],
)
async def test_all_switching_group_types_support_light_conversion(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
    group_type: str,
):
    """Test that all supported switching group types become HcuLightGroup when containing lights."""
    mock_hcu_client.state = {
        "devices": {
            "dev-light-1": {
                "id": "dev-light-1",
                "label": "Test Light",
                "type": "BRAND_SWITCH",
                "functionalChannels": {
                    "1": {
                        "functionalChannelType": "SWITCH_CHANNEL",
                        "switchVisualization": "LIGHT",
                        "groups": ["test-group-id"],
                    },
                },
            }
        },
        "groups": {
            "test-group-id": {
                "id": "test-group-id",
                "type": group_type,
                "label": f"Test {group_type}",
                "on": False,
                "channels": [
                    {"deviceId": "dev-light-1", "channelIndex": 1},
                ],
            }
        },
    }
    mock_hcu_client.get_group_by_id.side_effect = lambda gid: mock_hcu_client.state[
        "groups"
    ].get(gid)

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    light_groups = [e for e in entities[Platform.LIGHT] if isinstance(e, HcuLightGroup)]
    assert len(light_groups) == 1
    assert light_groups[0].unique_id == "test-group-id"

    switch_groups = [
        e for e in entities[Platform.SWITCH] if isinstance(e, HcuSwitchGroup)
    ]
    assert len(switch_groups) == 0


async def test_switching_group_fallback_on_missing_device(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
):
    """Test that a switching group with unresolvable device safely falls back to HcuSwitchGroup."""
    mock_hcu_client.state = {
        "devices": {},  # device not in state
        "groups": {
            "group-missing-dev": {
                "id": "group-missing-dev",
                "type": "EXTENDED_LINKED_SWITCHING",
                "label": "Missing Device Group",
                "channels": [
                    {"deviceId": "unknown-device-id", "channelIndex": 1},
                ],
            }
        },
    }
    mock_hcu_client.get_group_by_id.side_effect = lambda gid: mock_hcu_client.state[
        "groups"
    ].get(gid)

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    switch_groups = [
        e for e in entities[Platform.SWITCH] if isinstance(e, HcuSwitchGroup)
    ]
    assert len(switch_groups) == 1
    assert switch_groups[0].unique_id == "group-missing-dev"


async def test_switching_group_only_buttons_stays_switch(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
):
    """Test that a group with only button/sensor channels (no actuators) remains a switch group."""
    mock_hcu_client.state = {
        "devices": {
            "dev-btn-1": {
                "id": "dev-btn-1",
                "label": "Wall Button",
                "type": "PUSH_BUTTON",
                "functionalChannels": {
                    "1": {
                        "functionalChannelType": "SINGLE_KEY_CHANNEL",
                        "groups": ["group-buttons-only"],
                    },
                },
            }
        },
        "groups": {
            "group-buttons-only": {
                "id": "group-buttons-only",
                "type": "LINKED_SWITCHING",
                "label": "Buttons Only Group",
                "channels": [
                    {"deviceId": "dev-btn-1", "channelIndex": 1},
                ],
            }
        },
    }
    mock_hcu_client.get_group_by_id.side_effect = lambda gid: mock_hcu_client.state[
        "groups"
    ].get(gid)

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    switch_groups = [
        e for e in entities[Platform.SWITCH] if isinstance(e, HcuSwitchGroup)
    ]
    assert len(switch_groups) == 1
    assert switch_groups[0].unique_id == "group-buttons-only"


async def test_switching_group_platform_migration_removes_old_registry_entry(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
):
    """Test that when a switching group changes to light, the old switch entity is removed from registry."""
    from homeassistant.helpers import entity_registry as er

    from custom_components.hcu_integration.const import DOMAIN

    # Mock an existing switch entity in the registry for this group
    old_switch_entry = MagicMock()
    old_switch_entry.platform = DOMAIN
    old_switch_entry.domain = "switch"
    old_switch_entry.unique_id = "migrating-group-id"
    old_switch_entry.entity_id = "switch.living_room_lights"
    old_switch_entry.name = "Living Room Lights"

    mock_ent_reg = MagicMock()
    mock_ent_reg.async_remove = MagicMock()

    monkeypatch.setattr(er, "async_get", lambda _hass: mock_ent_reg)
    monkeypatch.setattr(
        er,
        "async_entries_for_config_entry",
        lambda _reg, _entry_id: [old_switch_entry],
    )

    mock_hcu_client.state = {
        "devices": {
            "dev-light-1": {
                "id": "dev-light-1",
                "label": "Living Room Light",
                "type": "BRAND_SWITCH",
                "functionalChannels": {
                    "1": {
                        "functionalChannelType": "SWITCH_CHANNEL",
                        "switchVisualization": "LIGHT",
                        "groups": ["migrating-group-id"],
                    },
                },
            }
        },
        "groups": {
            "migrating-group-id": {
                "id": "migrating-group-id",
                "type": "EXTENDED_LINKED_SWITCHING",
                "label": "Living Room Lights",
                "on": False,
                "channels": [
                    {"deviceId": "dev-light-1", "channelIndex": 1},
                ],
            }
        },
    }
    mock_hcu_client.get_group_by_id.side_effect = lambda gid: mock_hcu_client.state[
        "groups"
    ].get(gid)

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    # Verifies old switch entity was removed from registry
    mock_ent_reg.async_remove.assert_called_once_with("switch.living_room_lights")

    # Verifies new light group entity was created
    light_groups = [e for e in entities[Platform.LIGHT] if isinstance(e, HcuLightGroup)]
    assert len(light_groups) == 1
    assert light_groups[0].unique_id == "migrating-group-id"


async def test_firmware_update_supported_features_is_intflag(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
):
    """Test that HcuFirmwareUpdate uses UpdateEntityFeature(0) IntFlag instead of set()."""
    from homeassistant.components.update import UpdateEntityFeature

    from custom_components.hcu_integration.update import HcuFirmwareUpdate

    device_data = {
        "id": "dev-update-1",
        "label": "Thermostat",
        "type": "HEATING_THERMOSTAT",
        "firmwareVersion": "1.0.0",
        "availableFirmwareVersion": "1.2.0",
        "updateState": "UPDATE_AVAILABLE",
        "functionalChannels": {"0": {"functionalChannelType": "DEVICE_BASE"}},
    }
    mock_hcu_client.get_device_by_address.return_value = device_data

    entity = HcuFirmwareUpdate(mock_coordinator, mock_hcu_client, device_data, "0")
    assert isinstance(entity.supported_features, UpdateEntityFeature)
    assert entity.supported_features == UpdateEntityFeature(0)
    # Home Assistant core performs bitwise & checks on supported_features
    assert (entity.supported_features & UpdateEntityFeature.INSTALL) == 0


async def test_device_pin_update_skips_full_integration_reload(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
):
    """Test that updating a device PIN via HcuDevicePin updates options without reloading the entry."""
    from unittest.mock import AsyncMock

    from homeassistant.config_entries import ConfigEntryState

    from custom_components.hcu_integration import HcuCoordinator, async_reload_entry
    from custom_components.hcu_integration.const import (
        CONF_COMFORT_TEMPERATURE,
        CONF_DEVICE_PINS,
    )
    from custom_components.hcu_integration.text import HcuDevicePin

    # Use the real config entry registry so options go through async_update_entry.
    mock_config_entry.add_to_hass(hass)
    coordinator = HcuCoordinator(hass, mock_hcu_client, mock_config_entry)
    mock_config_entry.mock_state(hass, ConfigEntryState.LOADED)
    mock_config_entry.runtime_data = coordinator
    hass.config_entries.async_reload = AsyncMock()

    device_data = {
        "id": "dev-lock-1",
        "label": "Front Door Lock",
        "type": "DOOR_LOCK_DRIVE",
        "functionalChannels": {
            "0": {"functionalChannelType": "DEVICE_BASE"},
            "1": {"functionalChannelType": "DOOR_LOCK_CHANNEL", "groups": ["g1"]},
        },
    }
    mock_hcu_client.get_device_by_address.return_value = device_data

    pin_entity = HcuDevicePin(coordinator, mock_hcu_client, device_data, "1")
    pin_entity.hass = hass
    pin_entity.async_write_ha_state = MagicMock()

    await pin_entity.async_set_value("4321")
    assert mock_config_entry.options[CONF_DEVICE_PINS]["dev-lock-1"] == "4321"
    assert pin_entity.native_value == "****"

    # Simulate Home Assistant firing the update listener after async_update_entry
    await async_reload_entry(hass, mock_config_entry)
    hass.config_entries.async_reload.assert_not_awaited()

    # Updating a non-PIN option must still trigger a full integration reload
    hass.config_entries.async_update_entry(
        mock_config_entry,
        options={**mock_config_entry.options, CONF_COMFORT_TEMPERATURE: 22.5},
    )
    await async_reload_entry(hass, mock_config_entry)
    hass.config_entries.async_reload.assert_awaited_once_with(
        mock_config_entry.entry_id
    )


@pytest.mark.parametrize("has_security", [True, False])
async def test_security_alarm_entities_created_with_security_system(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
    has_security: bool,
) -> None:
    """Alarm sensors and the acknowledge button exist only with a security system."""
    functional_homes = (
        {"SECURITY_AND_ALARM": {"solution": "SECURITY_AND_ALARM"}}
        if has_security
        else {}
    )
    mock_hcu_client.state = {
        "home": {"id": "home-1", "functionalHomes": functional_homes},
        "devices": {},
        "groups": {},
    }

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    alarm_sensors = [
        e
        for e in entities[Platform.BINARY_SENSOR]
        if isinstance(e, HcuSecurityAlarmBinarySensor)
    ]
    ack_buttons = [
        e
        for e in entities[Platform.BUTTON]
        if isinstance(e, HcuAcknowledgeSafetyAlarmButton)
    ]
    assert len(alarm_sensors) == (2 if has_security else 0)
    assert len(ack_buttons) == (1 if has_security else 0)


async def test_group_with_null_label_does_not_break_discovery(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
) -> None:
    """A group whose label is null does not stop discovery of the other groups."""
    channels = [{"deviceId": "dev-1", "channelIndex": 1}]
    groups = {
        "alarm-group": {
            "id": "alarm-group",
            "type": "ALARM_SWITCHING",
            "label": None,
            "channels": channels,
        },
        "garden-group": {
            "id": "garden-group",
            "type": "SWITCHING",
            "label": "Garden",
            "channels": channels,
        },
    }
    mock_hcu_client.state = {"devices": {}, "groups": groups}
    mock_hcu_client.get_group_by_id = MagicMock(side_effect=groups.get)

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    switch_groups = [
        e for e in entities[Platform.SWITCH] if isinstance(e, HcuSwitchGroup)
    ]
    assert [e._group_id for e in switch_groups] == ["garden-group"]


@pytest.mark.asyncio
async def test_door_opener_switch_channels_discover_pull_latch_and_pin(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
) -> None:
    """Door-opener SWITCH_CHANNELs create HcuDoorPullLatchButton + HcuDevicePin, not HcuSwitch."""
    devices = {
        "dev-pcbs": {
            "id": "dev-pcbs",
            "type": "PLUGABLE_SWITCH",
            "modelType": "HmIP-PCBS",
            "label": "Door Opener PCBS",
            "functionalChannels": {
                "0": {"functionalChannelType": "DEVICE_BASE"},
                "1": {
                    "functionalChannelType": "SWITCH_CHANNEL",
                    "channelRole": "DOOR_OPENER_ACTUATOR",
                    "switchVisualization": "DOOR_OPENER",
                    "supportedOptionalFeatures": {
                        "IFeatureAccessAuthorizationActuatorChannel": True
                    },
                    "groups": ["auth-1"],
                    "on": False,
                },
            },
        },
        "dev-pcbs-bat": {
            "id": "dev-pcbs-bat",
            "type": "PRINTED_CIRCUIT_BOARD_SWITCH_BATTERY",
            "modelType": "HmIP-PCBS-BAT",
            "label": "Door Opener BAT",
            "functionalChannels": {
                "0": {"functionalChannelType": "DEVICE_BASE"},
                "1": {
                    "functionalChannelType": "SWITCH_CHANNEL",
                    "supportedOptionalFeatures": {
                        "IFeatureAccessAuthorizationActuatorChannel": True
                    },
                    "groups": ["auth-2"],
                    "on": False,
                },
            },
        },
    }
    mock_hcu_client.state = {"devices": devices, "groups": {}}
    mock_hcu_client.get_device_by_address = MagicMock(side_effect=devices.get)
    mock_coordinator.config_entry = mock_config_entry

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    pull_latches = [
        e for e in entities[Platform.BUTTON] if isinstance(e, HcuDoorPullLatchButton)
    ]
    assert {e.unique_id for e in pull_latches} == {
        "dev-pcbs_1_pull_latch",
        "dev-pcbs-bat_1_pull_latch",
    }

    pin_entities = [e for e in entities[Platform.TEXT] if isinstance(e, HcuDevicePin)]
    assert {e.unique_id for e in pin_entities} == {
        "dev-pcbs_device_pin",
        "dev-pcbs-bat_device_pin",
    }

    switches = [e for e in entities[Platform.SWITCH] if isinstance(e, HcuSwitch)]
    assert switches == []


@pytest.mark.asyncio
async def test_door_opener_multichannel_switch_deduplicates_device_pin(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
) -> None:
    """Multi-channel door-opener switch emits one HcuDevicePin for the device."""
    devices = {
        "dev-pcbs2": {
            "id": "dev-pcbs2",
            "type": "PRINTED_CIRCUIT_BOARD_SWITCH_2",
            "modelType": "HmIP-PCBS2",
            "label": "Dual Door Opener",
            "functionalChannels": {
                "0": {"functionalChannelType": "DEVICE_BASE"},
                "1": {
                    "functionalChannelType": "SWITCH_CHANNEL",
                    "channelRole": "DOOR_OPENER_ACTUATOR",
                    "switchVisualization": "DOOR_OPENER",
                    "groups": ["auth-1"],
                },
                "2": {
                    "functionalChannelType": "SWITCH_CHANNEL",
                    "channelRole": "DOOR_OPENER_ACTUATOR",
                    "switchVisualization": "DOOR_OPENER",
                    "groups": ["auth-2"],
                },
            },
        }
    }
    mock_hcu_client.state = {"devices": devices, "groups": {}}
    mock_hcu_client.get_device_by_address = MagicMock(side_effect=devices.get)
    mock_coordinator.config_entry = mock_config_entry

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    pull_latches = [
        e for e in entities[Platform.BUTTON] if isinstance(e, HcuDoorPullLatchButton)
    ]
    assert [e.unique_id for e in pull_latches] == [
        "dev-pcbs2_1_pull_latch",
        "dev-pcbs2_2_pull_latch",
    ]
    pin_entities = [e for e in entities[Platform.TEXT] if isinstance(e, HcuDevicePin)]
    assert [e.unique_id for e in pin_entities] == ["dev-pcbs2_device_pin"]


@pytest.mark.asyncio
async def test_door_opener_unconfigured_switch_channel_skipped_when_disabled(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
) -> None:
    """Unconfigured door-opener SWITCH_CHANNEL skips both button and HcuDevicePin."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry, options={CONF_DISABLE_UNCONFIGURED_CHANNELS: True}
    )
    devices = {
        "dev-pcbs-unconf": {
            "id": "dev-pcbs-unconf",
            "type": "PLUGABLE_SWITCH",
            "label": "Unconfigured PCBS",
            "functionalChannels": {
                "0": {"functionalChannelType": "DEVICE_BASE"},
                "1": {
                    "functionalChannelType": "SWITCH_CHANNEL",
                    "channelRole": "DOOR_OPENER_ACTUATOR",
                    "supportedOptionalFeatures": {
                        "IFeatureAccessAuthorizationActuatorChannel": True
                    },
                    "groups": [],
                },
            },
        }
    }
    mock_hcu_client.state = {"devices": devices, "groups": {}}
    mock_hcu_client.get_device_by_address = MagicMock(side_effect=devices.get)
    mock_coordinator.config_entry = mock_config_entry

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    assert [
        e for e in entities[Platform.BUTTON] if isinstance(e, HcuDoorPullLatchButton)
    ] == []
    assert [e for e in entities[Platform.TEXT] if isinstance(e, HcuDevicePin)] == []


@pytest.mark.asyncio
async def test_hmip_fdc_with_access_auth_channel_creates_single_pull_latch(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
) -> None:
    """HmIP-FDC with DOOR_SWITCH_CHANNEL and ACCESS_AUTHORIZATION_CHANNEL creates one button."""
    devices = {
        "dev-fdc": {
            "id": "dev-fdc",
            "type": "DOOR_LOCK_SENSOR",
            "modelType": "HmIP-FDC",
            "label": "Gate Controller",
            "functionalChannels": {
                "0": {"functionalChannelType": "DEVICE_BASE"},
                "1": {
                    "functionalChannelType": "DOOR_SWITCH_CHANNEL",
                    "groupIndex": 10,
                    "groups": ["g1"],
                },
                "4": {
                    "functionalChannelType": "ACCESS_AUTHORIZATION_CHANNEL",
                    "channelRole": "DOOR_OPENER_ACTUATOR",
                    "groupIndex": 10,
                    "groups": ["auth-1"],
                },
            },
        }
    }
    mock_hcu_client.state = {"devices": devices, "groups": {}}
    mock_hcu_client.get_device_by_address = MagicMock(side_effect=devices.get)
    mock_coordinator.config_entry = mock_config_entry

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    pull_latches = [
        e for e in entities[Platform.BUTTON] if isinstance(e, HcuDoorPullLatchButton)
    ]
    assert [e.unique_id for e in pull_latches] == ["dev-fdc_1_pull_latch"]


@pytest.mark.asyncio
async def test_door_opener_switch_migration_removes_stale_switch_registry_entry(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
) -> None:
    """Migrating a door-opener SWITCH_CHANNEL removes the stale switch registry entry."""
    mock_config_entry.add_to_hass(hass)
    reg = er.async_get(hass)
    reg.async_get_or_create(
        Platform.SWITCH,
        DOMAIN,
        "dev-pcbs-mig_1_on",
        config_entry=mock_config_entry,
    )
    assert reg.async_get_entity_id(Platform.SWITCH, DOMAIN, "dev-pcbs-mig_1_on")

    devices = {
        "dev-pcbs-mig": {
            "id": "dev-pcbs-mig",
            "type": "PLUGABLE_SWITCH",
            "modelType": "HmIP-PCBS",
            "label": "Door Opener",
            "functionalChannels": {
                "0": {"functionalChannelType": "DEVICE_BASE"},
                "1": {
                    "functionalChannelType": "SWITCH_CHANNEL",
                    "channelRole": "DOOR_OPENER_ACTUATOR",
                    "switchVisualization": "DOOR_OPENER",
                    "supportedOptionalFeatures": {
                        "IFeatureAccessAuthorizationActuatorChannel": True
                    },
                    "groups": ["auth-1"],
                },
            },
        }
    }
    mock_hcu_client.state = {"devices": devices, "groups": {}}
    mock_hcu_client.get_device_by_address = MagicMock(side_effect=devices.get)
    mock_coordinator.config_entry = mock_config_entry

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    assert [
        e.unique_id
        for e in entities[Platform.BUTTON]
        if isinstance(e, HcuDoorPullLatchButton)
    ] == ["dev-pcbs-mig_1_pull_latch"]
    assert reg.async_get_entity_id(Platform.SWITCH, DOMAIN, "dev-pcbs-mig_1_on") is None


@pytest.mark.parametrize(
    "group_type",
    [
        "ACCESS_AUTHORIZATION_PROFILE",
        "AUTO_RELOCK_PROFILE",
        "LOCK_PROFILE",
        "OPEN_DOOR_NOTIFICATION_RULE_GROUP",
        "SHUTTER_PROFILE",
        "SHUTTER_WIND_PROTECTION_RULE",
        "SMOKE_ALARM_DETECTION_RULE",
    ],
)
@pytest.mark.asyncio
async def test_new_system_rule_and_profile_groups_skipped_without_warning(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
    caplog: pytest.LogCaptureFixture,
    group_type: str,
) -> None:
    """System rule and profile groups with channels are skipped without warning."""
    assert group_type in SYSTEM_RULE_GROUPS
    groups = {
        "rule-or-profile-1": {
            "id": "rule-or-profile-1",
            "type": group_type,
            "label": f"Test {group_type}",
            "channels": [{"deviceId": "dev-1", "channelIndex": 1}],
        }
    }
    mock_hcu_client.state = {"devices": {}, "groups": groups}
    mock_hcu_client.get_group_by_id = MagicMock(side_effect=groups.get)

    with caplog.at_level(logging.DEBUG):
        entities = await async_discover_entities(
            hass, mock_hcu_client, mock_config_entry, mock_coordinator
        )

    assert all(len(platform_entities) == 0 for platform_entities in entities.values())
    assert not any(
        record.levelno >= logging.WARNING and "Unknown group type" in record.message
        for record in caplog.records
    )
    assert any(
        "Skipping system rule group" in record.message for record in caplog.records
    )


async def test_universal_actuator_channel_dimming_role_discovers_light(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
):
    """UNIVERSAL_ACTUATOR_CHANNEL with DIMMING_ACTUATOR discovers light, ramp time, and light group."""
    channel_data = {
        "functionalChannelType": "UNIVERSAL_ACTUATOR_CHANNEL",
        "channelRole": "DIMMING_ACTUATOR",
        "switchVisualization": "SWITCH",
        "on": False,
        "dimLevel": 0.0,
        "ventilationState": "NO_VENTILATION",
        "ventilationLevel": 0.0,
        "powerUpSwitchState": "PERMANENT_OFF",
        "groups": ["6ee85949-3e48-442b-a7b8-27704a9f7b9c"],
    }
    assert _is_channel_light(channel_data, 1) is True

    mock_hcu_client.state = {
        "devices": {
            "device_001": {
                "id": "device_001",
                "label": "Fancontroller Droogkamer",
                "modelType": "HmIP-WUA",
                "modelId": 442,
                "type": "WALL_MOUNTED_UNIVERSAL_ACTUATOR",
                "functionalChannels": {
                    "0": {"functionalChannelType": "DEVICE_BASE"},
                    "1": channel_data,
                },
            }
        },
        "groups": {
            "6ee85949-3e48-442b-a7b8-27704a9f7b9c": {
                "id": "6ee85949-3e48-442b-a7b8-27704a9f7b9c",
                "type": "SWITCHING",
                "label": "Droogkamer",
                "on": False,
                "dimLevel": 0.0,
                "channels": [
                    {"deviceId": "device_001", "channelIndex": 1},
                ],
            }
        },
    }
    mock_hcu_client.get_device_by_address.side_effect = lambda dev_id: (
        mock_hcu_client.state["devices"].get(dev_id)
    )
    mock_hcu_client.get_group_by_id.side_effect = lambda gid: mock_hcu_client.state[
        "groups"
    ].get(gid)

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    lights = [e for e in entities[Platform.LIGHT] if isinstance(e, HcuLight)]
    assert len(lights) == 1
    light = lights[0]
    assert light.unique_id == "device_001_1_light"
    assert light.color_mode == ColorMode.BRIGHTNESS
    assert light.supported_color_modes == {ColorMode.BRIGHTNESS}
    assert light.supported_features & LightEntityFeature.TRANSITION

    ramp_times = [
        e for e in entities[Platform.NUMBER] if isinstance(e, HcuConfigRampTime)
    ]
    assert len(ramp_times) == 1

    fans = [e for e in entities[Platform.FAN] if isinstance(e, HcuFan)]
    assert len(fans) == 0

    light_groups = [e for e in entities[Platform.LIGHT] if isinstance(e, HcuLightGroup)]
    assert len(light_groups) == 1
    assert light_groups[0].unique_id == "6ee85949-3e48-442b-a7b8-27704a9f7b9c"

    switch_groups = [
        e for e in entities[Platform.SWITCH] if isinstance(e, HcuSwitchGroup)
    ]
    assert len(switch_groups) == 0

    light.hass = hass
    light.async_write_ha_state = MagicMock()
    await light.async_turn_on(brightness=128)
    mock_hcu_client.async_set_dim_level.assert_awaited_once_with(
        "device_001", 1, pytest.approx(128 / 255.0), None
    )


async def test_universal_actuator_channel_ventilation_role_discovers_fan(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
):
    """UNIVERSAL_ACTUATOR_CHANNEL with VENTILATION_ACTUATOR discovers HcuFan and keeps switching group."""
    channel_data = {
        "functionalChannelType": "UNIVERSAL_ACTUATOR_CHANNEL",
        "channelRole": "VENTILATION_ACTUATOR",
        "ventilationState": VENTILATION_STATE_ON,
        "ventilationLevel": 0.6,
        "powerUpSwitchState": "PERMANENT_OFF",
        "groups": ["group-vent-1"],
    }
    assert _is_channel_light(channel_data, 1) is False

    mock_hcu_client.state = {
        "devices": {
            "dev-wua-vent": {
                "id": "dev-wua-vent",
                "label": "Bathroom Fan",
                "modelType": "HmIP-WUA",
                "modelId": 442,
                "type": "WALL_MOUNTED_UNIVERSAL_ACTUATOR",
                "functionalChannels": {
                    "0": {"functionalChannelType": "DEVICE_BASE"},
                    "1": channel_data,
                },
            }
        },
        "groups": {
            "group-vent-1": {
                "id": "group-vent-1",
                "type": "SWITCHING",
                "label": "Bathroom Ventilation",
                "on": False,
                "channels": [
                    {"deviceId": "dev-wua-vent", "channelIndex": 1},
                ],
            }
        },
    }
    mock_hcu_client.get_device_by_address.side_effect = lambda dev_id: (
        mock_hcu_client.state["devices"].get(dev_id)
    )
    mock_hcu_client.get_group_by_id.side_effect = lambda gid: mock_hcu_client.state[
        "groups"
    ].get(gid)

    entities = await async_discover_entities(
        hass, mock_hcu_client, mock_config_entry, mock_coordinator
    )

    fans = [e for e in entities[Platform.FAN] if isinstance(e, HcuFan)]
    assert len(fans) == 1
    assert fans[0].unique_id == "dev-wua-vent_1_fan"
    assert fans[0].is_on is True
    assert fans[0].percentage == 60

    lights = [e for e in entities[Platform.LIGHT] if isinstance(e, HcuLight)]
    assert len(lights) == 0

    ramp_times = [
        e for e in entities[Platform.NUMBER] if isinstance(e, HcuConfigRampTime)
    ]
    assert len(ramp_times) == 0

    switch_groups = [
        e for e in entities[Platform.SWITCH] if isinstance(e, HcuSwitchGroup)
    ]
    assert len(switch_groups) == 1
    assert switch_groups[0].unique_id == "group-vent-1"

    light_groups = [e for e in entities[Platform.LIGHT] if isinstance(e, HcuLightGroup)]
    assert len(light_groups) == 0


@pytest.mark.parametrize("channel_role", ["UNKNOWN_ROLE", None])
async def test_universal_actuator_channel_unsupported_role_skips_control_entity(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_hcu_client: MagicMock,
    mock_coordinator: MagicMock,
    caplog: pytest.LogCaptureFixture,
    channel_role: str | None,
):
    """Unsupported or missing channelRole skips primary entity but preserves generic features."""
    channel_data = {
        "functionalChannelType": "UNIVERSAL_ACTUATOR_CHANNEL",
        "channelRole": channel_role,
        "powerUpSwitchState": "PERMANENT_OFF",
        "groups": ["group-wua-other"],
    }
    assert _is_channel_light(channel_data, 1) is False

    mock_hcu_client._auth_type = AUTH_TYPE_DUAL
    mock_hcu_client.state = {
        "devices": {
            "dev-wua-other": {
                "id": "dev-wua-other",
                "label": "WUA Other",
                "modelType": "HmIP-WUA",
                "modelId": 442,
                "type": "WALL_MOUNTED_UNIVERSAL_ACTUATOR",
                "functionalChannels": {
                    "0": {"functionalChannelType": "DEVICE_BASE"},
                    "1": channel_data,
                },
            }
        },
        "groups": {},
    }
    mock_hcu_client.get_device_by_address.side_effect = lambda dev_id: (
        mock_hcu_client.state["devices"].get(dev_id)
    )

    with caplog.at_level(logging.DEBUG):
        entities = await async_discover_entities(
            hass, mock_hcu_client, mock_config_entry, mock_coordinator
        )

    assert len([e for e in entities[Platform.LIGHT] if isinstance(e, HcuLight)]) == 0
    assert len([e for e in entities[Platform.FAN] if isinstance(e, HcuFan)]) == 0
    assert (
        len([e for e in entities[Platform.NUMBER] if isinstance(e, HcuConfigRampTime)])
        == 0
    )

    power_up = [
        e for e in entities[Platform.SELECT] if isinstance(e, HcuPowerUpSwitchState)
    ]
    assert len(power_up) == 1
    assert power_up[0].unique_id == "dev-wua-other_1_powerUpSwitchState"

    assert any(
        f"Skipping UNIVERSAL_ACTUATOR_CHANNEL with unsupported channelRole={channel_role}"
        in record.message
        for record in caplog.records
    )
