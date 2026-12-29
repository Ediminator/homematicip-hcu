"""Tests for HCU fan platform and ventilation API client methods."""

from __future__ import annotations

import asyncio
import math
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.components.fan import FanEntityFeature
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant_custom_component.common import (
    mock_restore_cache_with_extra_data,
)

from custom_components.hcu_integration.api import HcuApiClient, HcuApiError
from custom_components.hcu_integration.const import (
    API_PATHS,
    VENTILATION_STATE_OFF,
    VENTILATION_STATE_ON,
)
from custom_components.hcu_integration.fan import (
    HcuFan,
    HcuFanStoredData,
    async_setup_entry,
)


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


async def test_fan_resumes_last_percentage_after_turn_off(hass: HomeAssistant) -> None:
    """Bare turn_on resumes the last non-zero speed after turn_off and when already on."""
    fan, _, client = _create_fan(
        hass,
        channel_data={
            "ventilationState": VENTILATION_STATE_ON,
            "ventilationLevel": 0.75,
        },
    )
    assert fan.extra_restore_state_data == HcuFanStoredData(75)
    assert fan.extra_restore_state_data.as_dict() == {"last_percentage": 75}

    # Bare turn_on while already running keeps the live speed instead of jumping to 100%.
    await fan.async_turn_on()
    client.async_set_ventilation_level.assert_awaited_once_with("fan-dev-1", 1, 0.75)
    client.async_set_ventilation_state.assert_not_awaited()

    # Turning off keeps the remembered speed; bare turn_on resumes 75%.
    client.async_set_ventilation_level.reset_mock()
    await fan.async_turn_off()
    client.async_set_ventilation_state.assert_awaited_once_with(
        "fan-dev-1", 1, VENTILATION_STATE_OFF
    )
    fan._channel["ventilationState"] = VENTILATION_STATE_OFF
    fan._channel["ventilationLevel"] = 0.0
    fan._handle_coordinator_update()
    assert fan.extra_restore_state_data == HcuFanStoredData(75)

    client.async_set_ventilation_state.reset_mock()
    await fan.async_turn_on()
    client.async_set_ventilation_level.assert_awaited_once_with("fan-dev-1", 1, 0.75)
    client.async_set_ventilation_state.assert_not_awaited()


async def test_fan_updates_remembered_speed_from_coordinator_and_commands(
    hass: HomeAssistant,
) -> None:
    """Coordinator updates and accepted set_percentage calls update the remembered speed."""
    fan, coordinator, client = _create_fan(hass)
    assert fan.extra_restore_state_data is None

    # Unrelated device update leaves remembered speed untouched.
    coordinator.data = {"other-dev": {}}
    fan._handle_coordinator_update()
    assert fan.extra_restore_state_data is None

    # App-originated speed change is captured on coordinator update.
    coordinator.data = {"fan-dev-1": fan._device}
    fan._channel["ventilationState"] = VENTILATION_STATE_ON
    fan._channel["ventilationLevel"] = 0.4
    fan._handle_coordinator_update()
    assert fan.extra_restore_state_data == HcuFanStoredData(40)

    # Failed set_percentage does not overwrite the remembered speed.
    client.async_set_ventilation_level.side_effect = HcuApiError("busy")
    with pytest.raises(HomeAssistantError):
        await fan.async_set_percentage(90)
    assert fan.extra_restore_state_data == HcuFanStoredData(40)

    # Successful set_percentage updates the remembered speed immediately (clamped to 100).
    client.async_set_ventilation_level.side_effect = None
    await fan.async_set_percentage(120)
    assert fan.extra_restore_state_data == HcuFanStoredData(100)


async def test_fan_restores_last_percentage_across_restart(
    hass: HomeAssistant,
) -> None:
    """RestoreEntity recovers the last non-zero speed when the fan starts off."""
    mock_restore_cache_with_extra_data(
        hass, ((State("fan.dryer_fan", "off"), {"last_percentage": 65}),)
    )
    fan, _, client = _create_fan(hass)
    assert fan.extra_restore_state_data is None

    await fan.async_added_to_hass()
    assert fan.extra_restore_state_data == HcuFanStoredData(65)

    await fan.async_turn_on()
    client.async_set_ventilation_level.assert_awaited_once_with("fan-dev-1", 1, 0.65)
    client.async_set_ventilation_state.assert_not_awaited()


async def test_fan_live_speed_takes_precedence_over_restored_data(
    hass: HomeAssistant,
) -> None:
    """When the fan is already running at startup, live HCU speed wins over cached speed."""
    mock_restore_cache_with_extra_data(
        hass, ((State("fan.dryer_fan", "off"), {"last_percentage": 75}),)
    )
    fan, _, _ = _create_fan(
        hass,
        channel_data={
            "ventilationState": VENTILATION_STATE_ON,
            "ventilationLevel": 0.4,
        },
    )

    await fan.async_added_to_hass()
    assert fan.extra_restore_state_data == HcuFanStoredData(40)


@pytest.mark.parametrize(
    "cached_extra",
    [
        None,
        {},
        {"last_percentage": 0},
        {"last_percentage": 101},
        {"last_percentage": -10},
        {"last_percentage": True},
        {"last_percentage": False},
        {"last_percentage": "75"},
    ],
)
async def test_fan_ignores_missing_or_invalid_restored_data(
    hass: HomeAssistant,
    cached_extra: dict | None,
) -> None:
    """Missing or corrupt restored extra data falls back cleanly to setVentilationState."""
    if cached_extra is not None:
        mock_restore_cache_with_extra_data(
            hass, ((State("fan.dryer_fan", "off"), cached_extra),)
        )
    fan, _, client = _create_fan(hass)

    await fan.async_added_to_hass()
    assert fan.extra_restore_state_data is None

    await fan.async_turn_on()
    client.async_set_ventilation_state.assert_awaited_once_with(
        "fan-dev-1", 1, VENTILATION_STATE_ON
    )
    client.async_set_ventilation_level.assert_not_awaited()


async def test_fan_serializes_queued_speeds_with_intermediate_hcu_echo(
    hass: HomeAssistant,
) -> None:
    """A queued speed command still records even when HCU echoes the earlier speed."""
    fan, _, client = _create_fan(hass)
    release_first = asyncio.Event()
    first_started = asyncio.Event()
    second_started = asyncio.Event()
    release_second = asyncio.Event()

    async def set_level(_device_id: str, _channel_index: int, level: float) -> None:
        if level == 0.3:
            first_started.set()
            await release_first.wait()
        elif level == 0.8:
            second_started.set()
            await release_second.wait()

    client.async_set_ventilation_level.side_effect = set_level

    first_task = asyncio.create_task(fan.async_set_percentage(30))
    await first_started.wait()

    # Queue 80% behind 30% while 30% is still running.
    second_task = asyncio.create_task(fan.async_set_percentage(80))
    await asyncio.sleep(0)
    assert not second_started.is_set()

    # HCU reports 30% while 80% is queued behind _command_lock.
    fan._channel["ventilationState"] = VENTILATION_STATE_ON
    fan._channel["ventilationLevel"] = 0.3
    fan._handle_coordinator_update()
    assert fan.extra_restore_state_data == HcuFanStoredData(30)

    # First completes, then second starts and finishes -> remembered speed becomes 80%.
    release_first.set()
    await first_task
    await second_started.wait()
    release_second.set()
    await second_task
    assert fan.extra_restore_state_data == HcuFanStoredData(80)

    # Fan turns off before an 80% update arrives; bare turn_on restores 80%.
    fan._channel["ventilationState"] = VENTILATION_STATE_OFF
    fan._channel["ventilationLevel"] = 0.0
    fan._handle_coordinator_update()

    client.async_set_ventilation_level.side_effect = None
    client.async_set_ventilation_level.reset_mock()
    await fan.async_turn_on()
    client.async_set_ventilation_level.assert_awaited_once_with("fan-dev-1", 1, 0.8)


async def test_fan_delayed_echo_of_prior_command_does_not_block_next_speed(
    hass: HomeAssistant,
) -> None:
    """A delayed 30% echo arriving while 80% is in flight does not block 80%."""
    fan, _, client = _create_fan(hass)
    await fan.async_set_percentage(30)
    assert fan.extra_restore_state_data == HcuFanStoredData(30)

    second_started = asyncio.Event()
    release_second = asyncio.Event()

    async def wait_second(_device_id: str, _channel_index: int, _level: float) -> None:
        second_started.set()
        await release_second.wait()

    client.async_set_ventilation_level.side_effect = wait_second
    second_task = asyncio.create_task(fan.async_set_percentage(80))
    await second_started.wait()

    # Echo of the completed 30% command arrives while 80% is awaiting its reply.
    fan._channel["ventilationState"] = VENTILATION_STATE_ON
    fan._channel["ventilationLevel"] = 0.3
    fan._handle_coordinator_update()

    release_second.set()
    await second_task
    assert fan.extra_restore_state_data == HcuFanStoredData(80)


async def test_fan_records_earlier_speed_if_newer_queued_command_fails(
    hass: HomeAssistant,
) -> None:
    """If a newer queued speed command fails, the earlier accepted speed stays recorded."""
    fan, _, client = _create_fan(hass)
    release_first = asyncio.Event()
    first_started = asyncio.Event()

    async def set_level(_device_id: str, _channel_index: int, level: float) -> None:
        if level == 0.3:
            first_started.set()
            await release_first.wait()
            return
        raise HcuApiError("busy")

    client.async_set_ventilation_level.side_effect = set_level

    first_task = asyncio.create_task(fan.async_set_percentage(30))
    await first_started.wait()

    second_task = asyncio.create_task(fan.async_set_percentage(80))
    await asyncio.sleep(0)

    release_first.set()
    await first_task
    with pytest.raises(HomeAssistantError):
        await second_task
    assert fan.extra_restore_state_data == HcuFanStoredData(30)


async def test_fan_unchanged_device_update_during_wait_does_not_block_new_speed(
    hass: HomeAssistant,
) -> None:
    """An unchanged speed update arriving while set_percentage waits keeps the new speed."""
    fan, _, client = _create_fan(
        hass,
        channel_data={
            "ventilationState": VENTILATION_STATE_ON,
            "ventilationLevel": 0.3,
        },
    )
    release_cmd = asyncio.Event()
    cmd_started = asyncio.Event()

    async def wait_set_level(
        _device_id: str, _channel_index: int, _level: float
    ) -> None:
        cmd_started.set()
        await release_cmd.wait()

    client.async_set_ventilation_level.side_effect = wait_set_level

    task = asyncio.create_task(fan.async_set_percentage(80))
    await cmd_started.wait()

    # Unrelated device update still reporting 30% arrives while 80% is in flight.
    fan._handle_coordinator_update()
    assert fan.extra_restore_state_data == HcuFanStoredData(30)

    # Command completes and records 80%.
    release_cmd.set()
    await task
    assert fan.extra_restore_state_data == HcuFanStoredData(80)

    # Another unchanged 30% update before HCU pushes 80% still does not revert 80%.
    fan._handle_coordinator_update()
    assert fan.extra_restore_state_data == HcuFanStoredData(80)

    # Fan turns off before an on-state push reports 80%; bare turn_on resumes 80%.
    fan._channel["ventilationState"] = VENTILATION_STATE_OFF
    fan._channel["ventilationLevel"] = 0.0
    fan._handle_coordinator_update()

    client.async_set_ventilation_level.side_effect = None
    client.async_set_ventilation_level.reset_mock()
    await fan.async_turn_on()
    client.async_set_ventilation_level.assert_awaited_once_with("fan-dev-1", 1, 0.8)


async def test_fan_changed_app_speed_during_wait_wins_over_delayed_reply(
    hass: HomeAssistant,
) -> None:
    """A changed live speed from the HCU supersedes a delayed set_percentage reply."""
    fan, _, client = _create_fan(
        hass,
        channel_data={
            "ventilationState": VENTILATION_STATE_ON,
            "ventilationLevel": 0.3,
        },
    )
    release_cmd = asyncio.Event()
    cmd_started = asyncio.Event()

    async def wait_set_level(
        _device_id: str, _channel_index: int, _level: float
    ) -> None:
        cmd_started.set()
        await release_cmd.wait()

    client.async_set_ventilation_level.side_effect = wait_set_level

    task = asyncio.create_task(fan.async_set_percentage(80))
    await cmd_started.wait()

    # The app changes speed to 40% and turns the fan off before the 80% reply arrives.
    fan._channel["ventilationState"] = VENTILATION_STATE_ON
    fan._channel["ventilationLevel"] = 0.4
    fan._handle_coordinator_update()
    assert fan.extra_restore_state_data == HcuFanStoredData(40)

    fan._channel["ventilationState"] = VENTILATION_STATE_OFF
    fan._channel["ventilationLevel"] = 0.0
    fan._handle_coordinator_update()

    # Delayed 80% reply must not overwrite the newer 40% observation.
    release_cmd.set()
    await task
    assert fan.extra_restore_state_data == HcuFanStoredData(40)

    client.async_set_ventilation_level.side_effect = None
    client.async_set_ventilation_level.reset_mock()
    await fan.async_turn_on()
    client.async_set_ventilation_level.assert_awaited_once_with("fan-dev-1", 1, 0.4)


async def test_fan_turn_off_stays_after_queued_speed_commands(
    hass: HomeAssistant,
) -> None:
    """Turn-off is serialized behind queued speeds so a queued speed cannot restart the fan."""
    fan, _, client = _create_fan(hass)
    release_first = asyncio.Event()
    first_started = asyncio.Event()
    call_order: list[tuple[str, object]] = []

    async def set_level(_device_id: str, _channel_index: int, level: float) -> None:
        call_order.append(("level", level))
        if level == 0.3:
            first_started.set()
            await release_first.wait()

    async def set_state(_device_id: str, _channel_index: int, state: str) -> None:
        call_order.append(("state", state))

    client.async_set_ventilation_level.side_effect = set_level
    client.async_set_ventilation_state.side_effect = set_state

    first_task = asyncio.create_task(fan.async_set_percentage(30))
    await first_started.wait()

    second_task = asyncio.create_task(fan.async_set_percentage(80))
    await asyncio.sleep(0)
    off_task = asyncio.create_task(fan.async_turn_off())
    await asyncio.sleep(0)

    # Neither the queued 80% nor turn_off has bypassed the active 30% command.
    assert call_order == [("level", 0.3)]

    release_first.set()
    await asyncio.gather(first_task, second_task, off_task)

    assert call_order == [
        ("level", 0.3),
        ("level", 0.8),
        ("state", VENTILATION_STATE_OFF),
    ]
    assert fan.extra_restore_state_data == HcuFanStoredData(80)
