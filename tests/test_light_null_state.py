"""Tests for HCU light and switching group state handling when HCU values are null."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
)
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State

from custom_components.hcu_integration.light import (
    HcuLight,
    HcuLightGroup,
    HcuNotificationLight,
)
from custom_components.hcu_integration.switch import HcuSwitchGroup


def _dali_device(
    *,
    on: bool | None = None,
    dim_level: float | None = None,
    color_temp: int | None = None,
    hue: int | None = None,
    saturation: float | None = None,
) -> dict:
    """Build a HmIP-DRG-DALI UNIVERSAL_LIGHT_CHANNEL device payload."""
    channel: dict = {
        "functionalChannelType": "UNIVERSAL_LIGHT_CHANNEL",
        "channelActive": True,
        "label": "Büro",
        "on": on,
        "dimLevel": dim_level,
        "colorTemperature": color_temp,
        "minimalColorTemperature": 2700,
        "maximumColorTemperature": 6000,
    }
    if hue is not None or saturation is not None:
        channel["hue"] = hue
        channel["saturationLevel"] = saturation
    return {
        "id": "dali-dev-1",
        "modelType": "HmIP-DRG-DALI",
        "permanentlyReachable": True,
        "functionalChannels": {"1": channel},
    }


def test_hcu_notification_light_is_on_when_null(mock_coordinator, mock_hcu_client):
    """Test that HcuNotificationLight.is_on returns False instead of None when on and dimLevel are null."""
    device_data = {
        "id": "test-hcu-id",
        "modelType": "HmIP-HCU1-A",
        "functionalChannels": {
            "1": {
                "functionalChannelType": "NOTIFICATION_LIGHT_CHANNEL",
                "dimLevel": None,
                "on": None,
                "userDesiredProfileMode": "AUTOMATIC",
            }
        },
    }
    mock_hcu_client.get_device_by_address = MagicMock(return_value=device_data)

    entity = HcuNotificationLight(
        coordinator=mock_coordinator,
        client=mock_hcu_client,
        device_data=device_data,
        channel_index="1",
    )

    assert entity.is_on is False


def test_hcu_light_is_on_when_null(mock_coordinator, mock_hcu_client):
    """Test that HcuLight.is_on returns False when never restored and on/dimLevel are null."""
    device_data = {
        "id": "test-dimmer-id",
        "modelType": "HmIP-BDT",
        "functionalChannels": {
            "1": {
                "functionalChannelType": "DIMMER_CHANNEL",
                "dimLevel": None,
                "on": None,
            }
        },
    }
    mock_hcu_client.get_device_by_address = MagicMock(return_value=device_data)

    entity = HcuLight(
        coordinator=mock_coordinator,
        client=mock_hcu_client,
        device_data=device_data,
        channel_index="1",
    )

    assert entity.is_on is False


async def test_hcu_light_restores_on_state_and_attributes_when_hcu_returns_null(
    hass: HomeAssistant, mock_coordinator, mock_hcu_client
):
    """DALI light keeps restored on/brightness/color_temp while HCU reports null (#578)."""
    device_data = _dali_device(on=None, dim_level=None, color_temp=None)
    mock_hcu_client.get_device_by_address = MagicMock(return_value=device_data)
    mock_coordinator.data = {"dali-dev-1"}

    entity = HcuLight(mock_coordinator, mock_hcu_client, device_data, "1")
    entity.hass = hass
    entity.entity_id = "light.dali_buro"
    entity.async_write_ha_state = MagicMock()

    last_state = State(
        "light.dali_buro",
        STATE_ON,
        {ATTR_BRIGHTNESS: 204, ATTR_COLOR_TEMP_KELVIN: 3250},
    )
    with patch.object(
        entity, "async_get_last_state", AsyncMock(return_value=last_state)
    ):
        await entity.async_added_to_hass()

    assert entity.is_on is True
    assert entity.brightness == 204
    assert entity.color_temp_kelvin == 3250

    # A reconnect or coordinator refresh that still has null does not wipe the restored state.
    entity._handle_coordinator_update()
    assert entity.is_on is True
    assert entity.brightness == 204
    assert entity.color_temp_kelvin == 3250

    # A partial update with colorTemperature while on/dimLevel are null updates the cached color temp.
    device_data["functionalChannels"]["1"]["colorTemperature"] = 4000
    entity._handle_coordinator_update()
    device_data["functionalChannels"]["1"]["colorTemperature"] = None
    entity._handle_coordinator_update()
    assert entity.color_temp_kelvin == 4000

    # A partial update with on=True while dimLevel/colorTemperature are null preserves cached attributes
    # and keeps async_turn_on() from resetting brightness to 255.
    mock_hcu_client.async_set_dim_level = AsyncMock()
    device_data["functionalChannels"]["1"]["on"] = True
    entity._handle_coordinator_update()
    assert entity.is_on is True
    assert entity.brightness == 204
    assert entity.color_temp_kelvin == 4000
    await entity.async_turn_on()
    mock_hcu_client.async_set_dim_level.assert_awaited_once_with(
        "dali-dev-1", 1, 204 / 255.0, None
    )

    # Once a live non-null event arrives (e.g., light turned off), it overrides restored state.
    device_data["functionalChannels"]["1"]["on"] = False
    device_data["functionalChannels"]["1"]["dimLevel"] = 0.0
    device_data["functionalChannels"]["1"]["colorTemperature"] = None
    entity._handle_coordinator_update()
    assert entity.is_on is False
    assert entity.brightness == 0
    assert entity.color_temp_kelvin is None

    # A subsequent null report (e.g., reconnect) remembers the last live False state, not stale True.
    device_data["functionalChannels"]["1"]["on"] = None
    device_data["functionalChannels"]["1"]["dimLevel"] = None
    entity._handle_coordinator_update()
    assert entity.is_on is False
    assert entity.brightness is None
    assert entity.color_temp_kelvin is None


async def test_hcu_light_restores_off_and_ignores_unknown_last_state(
    hass: HomeAssistant, mock_coordinator, mock_hcu_client
):
    """Restoring off keeps False; unknown/missing last state falls back to False."""
    device_data = _dali_device(on=None, dim_level=None, color_temp=None)
    mock_hcu_client.get_device_by_address = MagicMock(return_value=device_data)

    entity = HcuLight(mock_coordinator, mock_hcu_client, device_data, "1")
    entity.hass = hass
    entity.entity_id = "light.dali_wc"
    with patch.object(
        entity,
        "async_get_last_state",
        AsyncMock(return_value=State("light.dali_wc", STATE_OFF)),
    ):
        await entity.async_added_to_hass()
    assert entity.is_on is False
    assert entity.brightness is None

    entity2 = HcuLight(mock_coordinator, mock_hcu_client, device_data, "1")
    entity2.hass = hass
    entity2.entity_id = "light.dali_new"
    with patch.object(
        entity2,
        "async_get_last_state",
        AsyncMock(return_value=State("light.dali_new", STATE_UNKNOWN)),
    ):
        await entity2.async_added_to_hass()
    assert entity2.is_on is False


async def test_hcu_light_live_state_wins_over_restored_state_on_startup(
    hass: HomeAssistant, mock_coordinator, mock_hcu_client
):
    """Live non-null HCU state at startup takes precedence over stored HA state."""
    device_data = _dali_device(on=False, dim_level=0.0, color_temp=None)
    mock_hcu_client.get_device_by_address = MagicMock(return_value=device_data)

    entity = HcuLight(mock_coordinator, mock_hcu_client, device_data, "1")
    entity.hass = hass
    entity.entity_id = "light.dali_kuche"

    get_last = AsyncMock(
        return_value=State(
            "light.dali_kuche",
            STATE_ON,
            {ATTR_BRIGHTNESS: 255, ATTR_COLOR_TEMP_KELVIN: 4000},
        )
    )
    with patch.object(entity, "async_get_last_state", get_last):
        await entity.async_added_to_hass()

    get_last.assert_not_awaited()
    assert entity.is_on is False

    # Live colorTemperature at startup is kept even when on/dimLevel are null and restored.
    partial_device = _dali_device(on=None, dim_level=None, color_temp=3250)
    mock_hcu_client.get_device_by_address = MagicMock(return_value=partial_device)
    partial_entity = HcuLight(mock_coordinator, mock_hcu_client, partial_device, "1")
    partial_entity.hass = hass
    partial_entity.entity_id = "light.dali_partial"
    with patch.object(
        partial_entity,
        "async_get_last_state",
        AsyncMock(
            return_value=State(
                "light.dali_partial",
                STATE_ON,
                {ATTR_BRIGHTNESS: 190, ATTR_COLOR_TEMP_KELVIN: 2700},
            )
        ),
    ):
        await partial_entity.async_added_to_hass()
    partial_device["functionalChannels"]["1"]["colorTemperature"] = None
    assert partial_entity.is_on is True
    assert partial_entity.brightness == 190
    assert partial_entity.color_temp_kelvin == 3250


async def test_hcu_light_preserves_live_state_across_reconnect_null_payload(
    hass: HomeAssistant, mock_coordinator, mock_hcu_client
):
    """Live non-null state survives a reconnect getCurrentState that drops fields to null."""
    device_data = _dali_device(on=True, dim_level=0.5, color_temp=3250)
    mock_hcu_client.get_device_by_address = MagicMock(return_value=device_data)
    mock_coordinator.data = {"dali-dev-1"}

    entity = HcuLight(mock_coordinator, mock_hcu_client, device_data, "1")
    entity.hass = hass
    entity.entity_id = "light.dali_esszimmer"
    entity.async_write_ha_state = MagicMock()

    assert entity.is_on is True
    assert entity.brightness == 127
    assert entity.color_temp_kelvin == 3250

    # Simulate WebSocket reconnect returning null fields for the DALI channel.
    device_data["functionalChannels"]["1"]["on"] = None
    device_data["functionalChannels"]["1"]["dimLevel"] = None
    device_data["functionalChannels"]["1"]["colorTemperature"] = None
    entity._handle_coordinator_update()

    assert entity.is_on is True
    assert entity.brightness == 127
    assert entity.color_temp_kelvin == 3250


async def test_hcu_light_restores_hs_color_and_ignores_invalid_restored_attrs(
    hass: HomeAssistant, mock_coordinator, mock_hcu_client
):
    """HS-capable light restores valid hs_color and ignores malformed/bool attributes."""
    device_data = {
        "id": "rgb-dev-1",
        "modelType": "HmIP-RGBW",
        "functionalChannels": {
            "1": {
                "functionalChannelType": "UNIVERSAL_LIGHT_CHANNEL",
                "on": None,
                "dimLevel": None,
                "hue": 0,
                "saturationLevel": None,
            }
        },
    }
    # Start with hue present so ColorMode.HS is selected, then flip hue to None.
    mock_hcu_client.get_device_by_address = MagicMock(return_value=device_data)
    entity = HcuLight(mock_coordinator, mock_hcu_client, device_data, "1")
    device_data["functionalChannels"]["1"]["hue"] = None
    entity.hass = hass
    entity.entity_id = "light.rgbw"

    last_state = State(
        "light.rgbw",
        STATE_ON,
        {ATTR_BRIGHTNESS: 180, ATTR_HS_COLOR: [120.0, 80.0]},
    )
    with patch.object(
        entity, "async_get_last_state", AsyncMock(return_value=last_state)
    ):
        await entity.async_added_to_hass()

    assert entity.is_on is True
    assert entity.brightness == 180
    assert entity.hs_color == (120.0, 80.0)

    # A partial update with hue/saturation while on/dimLevel are null updates cached hs_color.
    mock_coordinator.data = {"rgb-dev-1"}
    entity.async_write_ha_state = MagicMock()
    device_data["functionalChannels"]["1"]["hue"] = 200
    device_data["functionalChannels"]["1"]["saturationLevel"] = 0.5
    entity._handle_coordinator_update()
    device_data["functionalChannels"]["1"]["hue"] = None
    device_data["functionalChannels"]["1"]["saturationLevel"] = None
    entity._handle_coordinator_update()
    assert entity.hs_color == (200.0, 50.0)

    # Malformed hs_color attribute is ignored.
    bad_hs_entity = HcuLight(mock_coordinator, mock_hcu_client, device_data, "1")
    bad_hs_entity._attr_supported_color_modes = entity.supported_color_modes
    bad_hs_entity.hass = hass
    bad_hs_entity.entity_id = "light.rgbw_bad"
    with patch.object(
        bad_hs_entity,
        "async_get_last_state",
        AsyncMock(
            return_value=State("light.rgbw_bad", STATE_ON, {ATTR_HS_COLOR: "invalid"})
        ),
    ):
        await bad_hs_entity.async_added_to_hass()
    assert bad_hs_entity.is_on is True
    assert bad_hs_entity.hs_color is None

    # Malformed attributes (bool brightness, non-positive ct) are ignored.
    bad_ct_device = _dali_device(on=None, dim_level=None, color_temp=None)
    mock_hcu_client.get_device_by_address = MagicMock(return_value=bad_ct_device)
    bad_entity = HcuLight(mock_coordinator, mock_hcu_client, bad_ct_device, "1")
    bad_entity.hass = hass
    bad_entity.entity_id = "light.dali_bad"
    bad_state = State(
        "light.dali_bad",
        STATE_ON,
        {ATTR_BRIGHTNESS: True, ATTR_COLOR_TEMP_KELVIN: 0},
    )
    with patch.object(
        bad_entity, "async_get_last_state", AsyncMock(return_value=bad_state)
    ):
        await bad_entity.async_added_to_hass()
    assert bad_entity.is_on is True
    assert bad_entity.brightness is None
    assert bad_entity.color_temp_kelvin is None


async def test_hcu_light_updates_cache_after_commands_when_hcu_is_null(
    hass: HomeAssistant, mock_coordinator, mock_hcu_client
):
    """Commands on a null-reporting light update cached state immediately on success."""
    device_data = _dali_device(on=None, dim_level=None, color_temp=None)
    mock_hcu_client.get_device_by_address = MagicMock(return_value=device_data)
    mock_hcu_client.async_set_color_temperature = AsyncMock()
    mock_hcu_client.async_set_dim_level = AsyncMock()

    entity = HcuLight(mock_coordinator, mock_hcu_client, device_data, "1")
    entity.hass = hass
    entity.entity_id = "light.dali_cmd"
    entity.async_write_ha_state = MagicMock()

    await entity.async_turn_on(brightness=150, color_temp_kelvin=3500)
    assert entity.is_on is True
    assert entity.brightness == 150
    assert entity.color_temp_kelvin == 3500

    # Turning on with brightness=0 clears the cached state to off.
    await entity.async_turn_on(brightness=0)
    assert entity.is_on is False
    assert entity.brightness is None

    # Timed turn-on also updates cached state when HCU reports null.
    await entity.async_turn_on_with_time(30.0)
    assert entity.is_on is True
    assert entity.brightness == 255

    await entity.async_turn_off()
    assert entity.is_on is False
    assert entity.brightness is None
    assert entity.color_temp_kelvin is None

    # HS-mode light updates cached hs_color when turning on while HCU reports null.
    rgb_device = {
        "id": "rgb-cmd-1",
        "modelType": "HmIP-RGBW",
        "functionalChannels": {
            "1": {
                "functionalChannelType": "UNIVERSAL_LIGHT_CHANNEL",
                "on": None,
                "dimLevel": None,
                "hue": 0,
                "saturationLevel": None,
            }
        },
    }
    mock_hcu_client.get_device_by_address = MagicMock(return_value=rgb_device)
    mock_hcu_client.async_set_hue_saturation = AsyncMock()
    rgb_entity = HcuLight(mock_coordinator, mock_hcu_client, rgb_device, "1")
    rgb_device["functionalChannels"]["1"]["hue"] = None
    rgb_entity.hass = hass
    rgb_entity.entity_id = "light.rgb_cmd"
    rgb_entity.async_write_ha_state = MagicMock()

    await rgb_entity.async_turn_on(brightness=120, hs_color=(240.0, 90.0))
    assert rgb_entity.is_on is True
    assert rgb_entity.brightness == 120
    assert rgb_entity.hs_color == (240.0, 90.0)

    # ONOFF light (no dimLevel) restores on state without brightness and tracks live on=True.
    onoff_device = {
        "id": "onoff-1",
        "modelType": "HmIP-DRG-DALI",
        "functionalChannels": {
            "1": {
                "functionalChannelType": "UNIVERSAL_LIGHT_CHANNEL",
                "on": None,
            }
        },
    }
    mock_hcu_client.get_device_by_address = MagicMock(return_value=onoff_device)
    mock_coordinator.data = {"other-dev"}
    onoff_entity = HcuLight(mock_coordinator, mock_hcu_client, onoff_device, "1")
    onoff_entity.hass = hass
    onoff_entity.entity_id = "light.onoff_null"
    onoff_entity.async_write_ha_state = MagicMock()

    with patch.object(
        onoff_entity,
        "async_get_last_state",
        AsyncMock(
            return_value=State("light.onoff_null", STATE_ON, {ATTR_BRIGHTNESS: 200})
        ),
    ):
        await onoff_entity.async_added_to_hass()
    assert onoff_entity.is_on is True
    assert onoff_entity.brightness is None

    # Coordinator update for another device does not touch this entity.
    onoff_entity._handle_coordinator_update()
    onoff_entity.async_write_ha_state.assert_not_called()

    # Live non-null on=True (without dimLevel) works and updates cache.
    onoff_device["functionalChannels"]["1"]["on"] = True
    mock_coordinator.data = {"onoff-1"}
    onoff_entity._handle_coordinator_update()
    assert onoff_entity.is_on is True
    assert onoff_entity.brightness is None

    # Turning on an ONOFF light with null state records is_on=True with brightness=None.
    onoff_device["functionalChannels"]["1"]["on"] = None
    await onoff_entity.async_turn_on()
    assert onoff_entity.is_on is True
    assert onoff_entity.brightness is None


async def test_hcu_light_group_restores_state_and_ignores_null_updates(
    hass: HomeAssistant, mock_coordinator, mock_hcu_client
):
    """HcuLightGroup restores state on startup and ignores null on updates (#578)."""
    group_data = {
        "id": "grp-dali-1",
        "type": "EXTENDED_LINKED_SWITCHING",
        "label": "Licht Flur",
        "on": None,
        "dimLevel": None,
    }
    mock_hcu_client.get_group_by_id = MagicMock(return_value=group_data)
    mock_coordinator.data = {"grp-dali-1"}

    group = HcuLightGroup(mock_coordinator, mock_hcu_client, group_data)
    group.hass = hass
    group.entity_id = "light.licht_flur"
    group.async_write_ha_state = MagicMock()

    assert group.is_on is None

    with patch.object(
        group,
        "async_get_last_state",
        AsyncMock(return_value=State("light.licht_flur", STATE_ON)),
    ):
        await group.async_added_to_hass()

    assert group.is_on is True

    # Null update from HCU must not clobber restored state back to unknown.
    group._handle_coordinator_update()
    assert group.is_on is True

    # Real False from HCU overrides restored state.
    group_data["on"] = False
    group._handle_coordinator_update()
    assert group.is_on is False

    # Later null update preserves False rather than reverting to unknown.
    group_data["on"] = None
    group._handle_coordinator_update()
    assert group.is_on is False


async def test_hcu_switch_group_stays_unknown_without_prior_state_and_uses_dim_level(
    hass: HomeAssistant, mock_coordinator, mock_hcu_client
):
    """Groups without prior known state stay unknown; non-null dimLevel resolves state."""
    group_data = {
        "id": "grp-switch-1",
        "type": "SWITCHING",
        "label": "Terrasse",
        "on": None,
        "dimLevel": None,
    }
    mock_hcu_client.get_group_by_id = MagicMock(return_value=group_data)
    mock_coordinator.data = {"grp-switch-1"}

    group = HcuSwitchGroup(mock_coordinator, mock_hcu_client, group_data)
    group.hass = hass
    group.entity_id = "switch.terrasse"
    group.async_write_ha_state = MagicMock()

    with patch.object(
        group,
        "async_get_last_state",
        AsyncMock(return_value=State("switch.terrasse", STATE_UNKNOWN)),
    ):
        await group.async_added_to_hass()
    assert group.is_on is None

    # Non-null dimLevel resolves to True even if on is None.
    group_data["dimLevel"] = 0.75
    group._handle_coordinator_update()
    assert group.is_on is True

    # Live non-null state at startup skips restore lookup.
    live_group_data = {"id": "grp-switch-2", "type": "SWITCHING", "on": False}
    mock_hcu_client.get_group_by_id = MagicMock(return_value=live_group_data)
    live_group = HcuSwitchGroup(mock_coordinator, mock_hcu_client, live_group_data)
    live_group.hass = hass
    live_group.entity_id = "switch.keller"
    get_last = AsyncMock(return_value=State("switch.keller", STATE_ON))
    with patch.object(live_group, "async_get_last_state", get_last):
        await live_group.async_added_to_hass()
    get_last.assert_not_awaited()
    assert live_group.is_on is False
