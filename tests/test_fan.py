"""Tests for HCU fan platform and ventilation API client methods."""

from __future__ import annotations

import math
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.components.fan import FanEntityFeature
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest

from custom_components.hcu_integration.api import HcuApiClient, HcuApiError
from custom_components.hcu_integration.const import (
    API_PATHS,
    VENTILATION_STATE_OFF,
    VENTILATION_STATE_ON,
)
from custom_components.hcu_integration.fan import HcuFan, async_setup_entry


def _create_fan(
    hass: HomeAssistant,
    *,
    device_id: str = "fan-dev-1",
    channel_index: str = "1",
    channel_data: dict | None = None,
    device_channels: dict | None = None,
) -> tuple[HcuFan, MagicMock, MagicMock]:
    """Create an HcuFan test entity with mocks."""
    ch_data: dict = {
        "functionalChannelType": "UNIVERSAL_ACTUATOR_CHANNEL",
        "channelRole": "VENTILATION_ACTUATOR",
        "label": "",
        "ventilationState": VENTILATION_STATE_OFF,
        "ventilationLevel": 0.0,
    }
    if channel_data:
        ch_data.update(channel_data)

    func_channels: dict = {
        "0": {"functionalChannelType": "DEVICE_BASE"},
        channel_index: ch_data,
    }
    if device_channels:
        func_channels.update(device_channels)

    device = {
        "id": device_id,
        "label": "Dryer Fan",
        "type": "WALL_MOUNTED_UNIVERSAL_ACTUATOR",
        "modelType": "HmIP-WUA",
        "functionalChannels": func_channels,
    }

    client = MagicMock()
    client.is_connected = True
    client.state = {"devices": {device_id: device}}
    client.get_device_by_address = MagicMock(return_value=device)
    client.async_set_ventilation_level = AsyncMock()
    client.async_set_ventilation_state = AsyncMock()

    coordinator = MagicMock()
    coordinator.hass = hass
    coordinator.data = {device_id: device}
    coordinator.client = client
    coordinator.config_entry = MagicMock()
    coordinator.config_entry.data = {}
    coordinator.config_entry.options = {}

    fan = HcuFan(coordinator, client, device, channel_index)
    fan.hass = hass
    fan.entity_id = "fan.dryer_fan"
    fan.async_write_ha_state = MagicMock()
    return fan, coordinator, client


async def test_async_setup_entry(hass: HomeAssistant) -> None:
    """Test platform setup with and without fan entities."""
    entry = MagicMock()
    coordinator = MagicMock()
    entry.runtime_data = coordinator
    async_add_entities = MagicMock()

    coordinator.entities = {}
    await async_setup_entry(hass, entry, async_add_entities)
    coordinator.async_register_platform.assert_called_once_with(
        Platform.FAN, async_add_entities
    )
    async_add_entities.assert_not_called()

    fan_entity = MagicMock()
    coordinator.entities = {Platform.FAN: [fan_entity]}
    await async_setup_entry(hass, entry, async_add_entities)
    async_add_entities.assert_called_once_with([fan_entity])


def test_fan_initialization_and_naming(hass: HomeAssistant) -> None:
    """Test unique_id, features, and single/labeled/multi-channel naming."""
    single_fan, _, _ = _create_fan(hass)
    assert single_fan.unique_id == "fan-dev-1_1_fan"
    assert single_fan.speed_count == 100
    assert single_fan.supported_features == (
        FanEntityFeature.SET_SPEED
        | FanEntityFeature.TURN_ON
        | FanEntityFeature.TURN_OFF
    )
    assert single_fan.has_entity_name is True
    assert single_fan._attr_name is None

    labeled_fan, _, _ = _create_fan(hass, channel_data={"label": "Exhaust"})
    assert labeled_fan._attr_name == "Exhaust"

    multi_channels = {
        "1": {"functionalChannelType": "UNIVERSAL_ACTUATOR_CHANNEL", "label": ""},
        "2": {"functionalChannelType": "UNIVERSAL_ACTUATOR_CHANNEL", "label": None},
    }
    multi_fan, _, _ = _create_fan(
        hass,
        channel_index="2",
        channel_data={"label": None},
        device_channels=multi_channels,
    )
    assert multi_fan.translation_key == "hcu_fan"
    assert multi_fan.translation_placeholders == {"channel_index": " 2"}
    assert not hasattr(multi_fan, "_attr_name")


@pytest.mark.parametrize(
    ("channel_data", "expected"),
    [
        ({"ventilationState": VENTILATION_STATE_ON, "ventilationLevel": 0.0}, True),
        ({"ventilationState": VENTILATION_STATE_OFF, "ventilationLevel": 0.5}, False),
        ({"ventilationState": None, "ventilationLevel": 0.5}, True),
        ({"ventilationState": "UNKNOWN", "ventilationLevel": 0.0}, False),
        ({"ventilationState": None, "ventilationLevel": None}, None),
        ({"ventilationState": None, "ventilationLevel": math.nan}, None),
        ({"ventilationState": None, "ventilationLevel": math.inf}, None),
        ({"ventilationState": None, "ventilationLevel": -math.inf}, None),
        ({"ventilationState": None, "ventilationLevel": True}, None),
        ({"ventilationState": None, "ventilationLevel": False}, None),
        ({"ventilationState": None, "ventilationLevel": "0.5"}, None),
    ],
)
def test_fan_is_on(
    hass: HomeAssistant, channel_data: dict, expected: bool | None
) -> None:
    """Test is_on across state strings, numeric levels, and invalid inputs."""
    fan, _, _ = _create_fan(hass, channel_data=channel_data)
    assert fan.is_on is expected


@pytest.mark.parametrize(
    ("channel_data", "expected"),
    [
        ({"ventilationState": VENTILATION_STATE_OFF, "ventilationLevel": 0.5}, 0),
        ({"ventilationState": VENTILATION_STATE_ON, "ventilationLevel": 0.01}, 1),
        ({"ventilationState": VENTILATION_STATE_ON, "ventilationLevel": 0.5}, 50),
        ({"ventilationState": VENTILATION_STATE_ON, "ventilationLevel": 1.0}, 100),
        ({"ventilationState": VENTILATION_STATE_ON, "ventilationLevel": 0.0}, 0),
        ({"ventilationState": VENTILATION_STATE_ON, "ventilationLevel": -0.5}, 0),
        ({"ventilationState": VENTILATION_STATE_ON, "ventilationLevel": 1.5}, 100),
        ({"ventilationState": VENTILATION_STATE_ON, "ventilationLevel": None}, None),
        (
            {"ventilationState": VENTILATION_STATE_ON, "ventilationLevel": math.nan},
            None,
        ),
        (
            {"ventilationState": VENTILATION_STATE_ON, "ventilationLevel": math.inf},
            None,
        ),
        ({"ventilationState": VENTILATION_STATE_ON, "ventilationLevel": True}, None),
        ({"ventilationState": VENTILATION_STATE_ON, "ventilationLevel": False}, None),
        ({"ventilationState": VENTILATION_STATE_ON, "ventilationLevel": "bad"}, None),
        ({"ventilationState": None, "ventilationLevel": 0.42}, 42),
    ],
)
def test_fan_percentage(
    hass: HomeAssistant, channel_data: dict, expected: int | None
) -> None:
    """Test percentage conversion, off override, clamping, and invalid inputs."""
    fan, _, _ = _create_fan(hass, channel_data=channel_data)
    assert fan.percentage == expected


async def test_fan_commands(hass: HomeAssistant) -> None:
    """Test turn_on, turn_off, and set_percentage commands."""
    fan, _, client = _create_fan(hass)

    await fan.async_turn_on()
    client.async_set_ventilation_state.assert_awaited_once_with(
        "fan-dev-1", 1, VENTILATION_STATE_ON
    )
    assert fan.assumed_state is False

    client.async_set_ventilation_state.reset_mock()
    await fan.async_turn_on(percentage=45)
    client.async_set_ventilation_level.assert_awaited_once_with("fan-dev-1", 1, 0.45)
    client.async_set_ventilation_state.assert_not_awaited()

    client.async_set_ventilation_level.reset_mock()
    await fan.async_turn_on(percentage=0)
    client.async_set_ventilation_state.assert_awaited_once_with(
        "fan-dev-1", 1, VENTILATION_STATE_OFF
    )
    client.async_set_ventilation_level.assert_not_awaited()

    client.async_set_ventilation_state.reset_mock()
    await fan.async_turn_off()
    client.async_set_ventilation_state.assert_awaited_once_with(
        "fan-dev-1", 1, VENTILATION_STATE_OFF
    )

    await fan.async_set_percentage(50)
    client.async_set_ventilation_level.assert_awaited_once_with("fan-dev-1", 1, 0.5)

    client.async_set_ventilation_level.reset_mock()
    await fan.async_set_percentage(150)
    client.async_set_ventilation_level.assert_awaited_once_with("fan-dev-1", 1, 1.0)

    client.async_set_ventilation_state.reset_mock()
    await fan.async_set_percentage(0)
    client.async_set_ventilation_state.assert_awaited_once_with(
        "fan-dev-1", 1, VENTILATION_STATE_OFF
    )

    client.async_set_ventilation_state.reset_mock()
    await fan.async_set_percentage(-5)
    client.async_set_ventilation_state.assert_awaited_once_with(
        "fan-dev-1", 1, VENTILATION_STATE_OFF
    )


@pytest.mark.parametrize("exc_cls", [HcuApiError, ConnectionError])
@pytest.mark.parametrize(
    ("action", "client_method"),
    [
        (lambda fan: fan.async_turn_on(), "async_set_ventilation_state"),
        (lambda fan: fan.async_turn_on(percentage=50), "async_set_ventilation_level"),
        (lambda fan: fan.async_turn_off(), "async_set_ventilation_state"),
        (lambda fan: fan.async_set_percentage(50), "async_set_ventilation_level"),
    ],
)
async def test_fan_command_errors(
    hass: HomeAssistant,
    exc_cls: type[Exception],
    action,
    client_method: str,
) -> None:
    """Test API and connection errors raise HomeAssistantError and clear assumed_state."""
    fan, _, client = _create_fan(hass)
    fan._attr_assumed_state = True
    getattr(client, client_method).side_effect = exc_cls("Command failed")

    with pytest.raises(HomeAssistantError) as exc_info:
        await action(fan)

    assert exc_info.value.translation_key == "command_failed"
    assert fan.assumed_state is False
    fan.async_write_ha_state.assert_called_once()


async def test_api_client_ventilation_commands(api_client: HcuApiClient) -> None:
    """Test HcuApiClient ventilation control methods send expected payloads."""
    with patch.object(
        api_client, "async_device_control", new_callable=AsyncMock
    ) as mock_control:
        await api_client.async_set_ventilation_level("dev-wua-1", 1, 0.5)
        mock_control.assert_awaited_once_with(
            API_PATHS["SET_VENTILATION_LEVEL"],
            "dev-wua-1",
            1,
            {"ventilationLevel": 0.5},
        )

        mock_control.reset_mock()
        await api_client.async_set_ventilation_state(
            "dev-wua-1", 1, VENTILATION_STATE_ON
        )
        mock_control.assert_awaited_once_with(
            API_PATHS["SET_VENTILATION_STATE"],
            "dev-wua-1",
            1,
            {"ventilationState": VENTILATION_STATE_ON},
        )
