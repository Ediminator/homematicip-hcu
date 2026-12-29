# custom_components/hcu_integration/light.py
"""Support for Homematic IP light entities."""

from __future__ import annotations

from collections.abc import Coroutine
import contextlib
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_HS_COLOR,
    ATTR_TRANSITION,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.const import STATE_OFF, STATE_ON, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .api import HcuApiClient, HcuApiError
from .const import (
    API_PATHS,
    HMIP_COLOR_BLACK,
    HMIP_COLOR_BLUE,
    HMIP_COLOR_GREEN,
    HMIP_COLOR_PURPLE,
    HMIP_COLOR_RED,
    HMIP_COLOR_TURQUOISE,
    HMIP_COLOR_WHITE,
    HMIP_COLOR_YELLOW,
    HMIP_OPTICAL_SIGNAL_BEHAVIOURS,
    HMIP_RGB_COLOR_MAP,
)
from .entity import HcuBaseEntity, HcuSwitchingGroupBase
from .switch import HcuSwitch
from .util import command_failed

if TYPE_CHECKING:
    from .coordinator import HcuConfigEntry, HcuCoordinator

_LOGGER = logging.getLogger(__name__)

# Saturation threshold below which colors are considered white (low saturation = desaturated)
_LOW_SATURATION_THRESHOLD = 20


async def _async_light_command(
    entity: HcuBaseEntity,
    coro: Coroutine[Any, Any, None],
    action_desc: str,
) -> None:
    """Await a light API call and roll back assumed state on failure."""
    try:
        await coro
    except (HcuApiError, ConnectionError) as err:
        _LOGGER.error("Failed to %s %s: %s", action_desc, entity.entity_id, err)
        entity._attr_assumed_state = False
        entity.async_write_ha_state()
        raise command_failed(entity.entity_id, err) from err


def _convert_hs_to_simple_rgb(hs_color: tuple[float, float]) -> str:
    """Convert HA HS color (0-360, 0-100) to the closest Homematic IP simple RGB color name.

    Maps to the 8 colors officially supported by the HCU API:
    BLACK, BLUE, GREEN, TURQUOISE, RED, PURPLE, YELLOW, WHITE

    Note: ORANGE is NOT supported by the HCU API despite appearing in some device specs.
    The orange hue range (15-45°) is split between RED and YELLOW based on proximity.

    Hue ranges are divided to approximate standard color wheel positions while accounting
    for the absence of ORANGE support.

    Args:
        hs_color: Tuple of (hue, saturation) where hue is 0-360 degrees and saturation is 0-100%.

    Returns:
        One of the HMIP_COLOR_* constants representing the closest supported color.
    """
    hue, sat = hs_color

    # If saturation is very low, it's white
    if sat < _LOW_SATURATION_THRESHOLD:
        return HMIP_COLOR_WHITE

    # Hue ranges (0-360 degrees) mapped to 7 supported colors
    # Note: ORANGE removed - hues 0-30 map to RED, 30-90 map to YELLOW
    if hue < 30 or hue >= 345:  # 0 degrees (Red)
        return HMIP_COLOR_RED
    if 30 <= hue < 90:  # ~60 degrees (Yellow, expanded to include orange range)
        return HMIP_COLOR_YELLOW
    if 90 <= hue < 150:  # ~120 degrees (Green)
        return HMIP_COLOR_GREEN
    if 150 <= hue < 210:  # ~180 degrees (Turquoise/Cyan)
        return HMIP_COLOR_TURQUOISE
    if 210 <= hue < 270:  # ~240 degrees (Blue)
        return HMIP_COLOR_BLUE
    # 270 <= hue < 345: ~300 degrees (Purple/Magenta)
    return HMIP_COLOR_PURPLE


# State is pushed by the HCU, so there is no polling to limit, and actions may
# run in parallel.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: HcuConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the light platform from a config entry."""
    coordinator = config_entry.runtime_data
    coordinator.async_register_platform(Platform.LIGHT, async_add_entities)
    if entities := coordinator.entities.get(Platform.LIGHT):
        async_add_entities(entities)


class HcuLight(RestoreEntity, HcuBaseEntity, LightEntity):
    """Representation of a Homematic IP light."""

    PLATFORM = Platform.LIGHT
    _attr_translation_key = "hcu_light"

    def __init__(
        self,
        coordinator: HcuCoordinator,
        client: HcuApiClient,
        device_data: dict,
        channel_index: str,
        **kwargs,
    ):
        """Initialize the light entity."""
        super().__init__(coordinator, client, device_data, channel_index)

        channel_label = self._channel.get("label")
        if channel_label:
            self._set_entity_name(channel_label=channel_label)
        else:
            self._set_entity_name(channel_label=None, fallback_name="Light")
            if self._get_same_type_channel_count() > 1:
                self._set_channel_index_name("hcu_light", self._channel_index)
            else:
                self._attr_translation_placeholders = {"channel_index": ""}
        self._attr_unique_id = f"{self._device_id}_{self._channel_index}_light"

        # Determine supported color modes based on channel capabilities
        supported_modes = set()

        # Check for RGB color support (BSL backlight uses simpleRGBColorState)
        self._has_simple_rgb = "simpleRGBColorState" in self._channel
        has_dim_level = "dimLevel" in self._channel

        # Check for color modes first (HS color takes precedence over simple brightness)
        if self._channel.get("hue") is not None or self._has_simple_rgb:
            # HS color mode implicitly includes brightness control
            supported_modes.add(ColorMode.HS)
        elif "colorTemperature" in self._channel:
            # Color temperature mode implicitly includes brightness control
            supported_modes.add(ColorMode.COLOR_TEMP)
            self._attr_min_color_temp_kelvin = self._channel.get(
                "minimalColorTemperature", 2000
            )
            self._attr_max_color_temp_kelvin = self._channel.get(
                "maximumColorTemperature", 6500
            )
        elif has_dim_level:
            # Only use BRIGHTNESS mode if no color mode is supported
            supported_modes.add(ColorMode.BRIGHTNESS)
        else:
            # Simple on/off light with no dimming or color
            supported_modes.add(ColorMode.ONOFF)

        self._attr_supported_color_modes = supported_modes
        # The color mode follows from the supported modes, which are fixed here.
        if ColorMode.HS in supported_modes:
            self._attr_color_mode = ColorMode.HS
        elif ColorMode.COLOR_TEMP in supported_modes:
            self._attr_color_mode = ColorMode.COLOR_TEMP
        elif ColorMode.BRIGHTNESS in supported_modes:
            self._attr_color_mode = ColorMode.BRIGHTNESS
        else:
            self._attr_color_mode = ColorMode.ONOFF

        # Add transition support for all dimmable modes (HS, COLOR_TEMP, BRIGHTNESS)
        if has_dim_level:
            self._attr_supported_features |= LightEntityFeature.TRANSITION

        # Check for optical signal behavior support (HmIP-BSL and similar devices)
        optional_features = self._channel.get("supportedOptionalFeatures", {})
        self._supports_optical_signal = optional_features.get(
            "IFeatureOpticalSignalBehaviourState", False
        )
        if self._supports_optical_signal:
            self._attr_supported_features |= LightEntityFeature.EFFECT
            self._attr_effect_list = list(HMIP_OPTICAL_SIGNAL_BEHAVIOURS)

        # Last known non-null state, preserved across null HCU reports (e.g.
        # HmIP-DRG-DALI after restarts or reconnects) until a real value arrives.
        self._last_known_is_on: bool | None = None
        self._last_known_brightness: int | None = None
        self._last_known_color_temp_kelvin: int | None = None
        self._last_known_hs_color: tuple[float, float] | None = None
        self._update_last_known_state()

    def _live_is_on(self) -> bool | None:
        """Return the live on/off state from the HCU channel, or None if unreported."""
        # For BSL-like devices, opticalSignalBehaviour being OFF means the light is off,
        # regardless of dimLevel.
        if self._supports_optical_signal:
            if self._channel.get("opticalSignalBehaviour") == "OFF":
                return False

        dim_level = self._channel.get("dimLevel")
        if dim_level is not None:
            return dim_level > 0.0
        on_state = self._channel.get("on")
        if on_state is not None:
            return bool(on_state)
        return None

    def _live_brightness(self) -> int | None:
        """Return the live brightness (0-255) from the HCU channel."""
        dim_level = self._channel.get("dimLevel")
        return int(dim_level * 255) if dim_level is not None else None

    def _live_color_temp_kelvin(self) -> int | None:
        """Return the live color temperature in Kelvin from the HCU channel."""
        return self._channel.get("colorTemperature")

    def _live_hs_color(self) -> tuple[float, float] | None:
        """Return the live hue and saturation from the HCU channel."""
        # For devices with simpleRGBColorState (e.g., BSL backlight)
        if self._has_simple_rgb:
            rgb_state = self._channel.get("simpleRGBColorState")
            if rgb_state and rgb_state in HMIP_RGB_COLOR_MAP:
                return HMIP_RGB_COLOR_MAP[rgb_state]
            return None

        # For devices with hue/saturation (e.g., RGBW lights)
        hue = self._channel.get("hue")
        saturation = self._channel.get("saturationLevel")
        if hue is None or saturation is None:
            return None
        return (float(hue), float(saturation) * 100)

    def _update_last_known_state(self) -> None:
        """Cache live HCU values so later null or partial reports keep them."""
        live_is_on = self._live_is_on()
        if live_is_on is False:
            self._last_known_is_on = False
            self._last_known_brightness = None
            self._last_known_color_temp_kelvin = None
            self._last_known_hs_color = None
            return
        if live_is_on is True:
            self._last_known_is_on = True
        if (brightness := self._live_brightness()) is not None:
            # A full active dimLevel report is authoritative for brightness and color.
            self._last_known_brightness = brightness
            self._last_known_color_temp_kelvin = self._live_color_temp_kelvin()
            self._last_known_hs_color = self._live_hs_color()
            return
        if (color_temp := self._live_color_temp_kelvin()) is not None:
            self._last_known_color_temp_kelvin = color_temp
        if (hs_color := self._live_hs_color()) is not None:
            self._last_known_hs_color = hs_color

    def _record_command_state_if_null(
        self,
        *,
        is_on: bool,
        brightness: int | None = None,
        color_temp_kelvin: int | None = None,
        hs_color: tuple[float, float] | None = None,
    ) -> None:
        """Update cached state after a successful command when HCU reports null."""
        if self._live_is_on() is not None:
            return
        self._last_known_is_on = is_on
        if is_on:
            if brightness is not None:
                self._last_known_brightness = max(0, min(255, int(brightness)))
            if color_temp_kelvin is not None:
                self._last_known_color_temp_kelvin = int(color_temp_kelvin)
            if hs_color is not None:
                self._last_known_hs_color = hs_color
        else:
            self._last_known_brightness = None
            self._last_known_color_temp_kelvin = None
            self._last_known_hs_color = None
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        """Restore last known light state when the HCU reports null on startup."""
        await super().async_added_to_hass()
        if self._live_is_on() is not None:
            return
        last_state = await self.async_get_last_state()
        if last_state is None or last_state.state not in (STATE_ON, STATE_OFF):
            return
        self._last_known_is_on = last_state.state == STATE_ON
        if not self._last_known_is_on:
            return
        attrs = last_state.attributes
        supported_modes = self.supported_color_modes or set()
        if (
            ColorMode.ONOFF not in supported_modes
            and self._last_known_brightness is None
        ):
            brightness = attrs.get(ATTR_BRIGHTNESS)
            if isinstance(brightness, (int, float)) and not isinstance(
                brightness, bool
            ):
                self._last_known_brightness = max(0, min(255, int(brightness)))
        if (
            ColorMode.COLOR_TEMP in supported_modes
            and self._last_known_color_temp_kelvin is None
        ):
            color_temp = attrs.get(ATTR_COLOR_TEMP_KELVIN)
            if (
                isinstance(color_temp, (int, float))
                and not isinstance(color_temp, bool)
                and int(color_temp) > 0
            ):
                self._last_known_color_temp_kelvin = int(color_temp)
        if ColorMode.HS in supported_modes and self._last_known_hs_color is None:
            hs_color = attrs.get(ATTR_HS_COLOR)
            if (
                isinstance(hs_color, (list, tuple))
                and len(hs_color) == 2
                and all(
                    isinstance(v, (int, float)) and not isinstance(v, bool)
                    for v in hs_color
                )
            ):
                self._last_known_hs_color = (float(hs_color[0]), float(hs_color[1]))

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if self._device_id in self.coordinator.data:
            self._update_last_known_state()
        super()._handle_coordinator_update()

    @property
    def is_on(self) -> bool:
        """Return True if the light is on."""
        live_is_on = self._live_is_on()
        if live_is_on is not None:
            return live_is_on
        return bool(self._last_known_is_on)

    def _use_cached_attributes(self) -> bool:
        """Return True when cached attributes should fill in missing HCU fields."""
        return self._channel.get("dimLevel") is None and self.is_on

    @property
    def brightness(self) -> int | None:
        """Return the brightness (0-255)."""
        if (live_brightness := self._live_brightness()) is not None:
            return live_brightness
        return self._last_known_brightness if self._use_cached_attributes() else None

    @property
    def color_temp_kelvin(self) -> int | None:
        """Return the color temperature in Kelvin."""
        if (live_ct := self._live_color_temp_kelvin()) is not None:
            return live_ct
        return (
            self._last_known_color_temp_kelvin
            if self._use_cached_attributes()
            else None
        )

    @property
    def hs_color(self) -> tuple[float, float] | None:
        """Return the hue and saturation."""
        if (live_hs := self._live_hs_color()) is not None:
            return live_hs
        return self._last_known_hs_color if self._use_cached_attributes() else None

    @property
    def effect(self) -> str | None:
        """Return the current optical signal behavior effect."""
        if self._supports_optical_signal:
            effect = self._channel.get("opticalSignalBehaviour")
            if isinstance(effect, str):
                return effect.lower()
        return None

    def _hs_to_simple_rgb(self, hs_color: tuple[float, float]) -> str:
        """Convert HA HS color to the closest Homematic IP simple RGB color name.

        Delegates to the module-level _convert_hs_to_simple_rgb() helper function.
        """
        return _convert_hs_to_simple_rgb(hs_color)

    async def async_turn_on_with_time(self, on_time: float) -> None:
        """Turn the light on for a specific duration using the configured internal on-time."""
        self._attr_assumed_state = True
        self.async_write_ha_state()
        try:
            current_brightness = self.brightness if self.is_on else None
            target_brightness = current_brightness or 255
            dim_level = target_brightness / 255.0
            await self._client.async_set_dim_level(
                self._device_id, self._channel_index, dim_level, on_time=on_time
            )
        except (HcuApiError, ConnectionError) as err:
            _LOGGER.error("Failed to turn on %s with time: %s", self.name, err)
            self._attr_assumed_state = False
            self.async_write_ha_state()
            raise command_failed(self.entity_id, err) from err
        supported_modes = self.supported_color_modes or set()
        self._record_command_state_if_null(
            is_on=dim_level > 0.0,
            brightness=(
                target_brightness if ColorMode.ONOFF not in supported_modes else None
            ),
        )

    async def async_turn_on(self, **kwargs) -> None:
        """Turn the light on with optional color, temperature, brightness, or effect adjustments."""
        if not kwargs and (on_time := self._get_internal_on_time()):
            await self.async_turn_on_with_time(on_time)
            return

        # Default to current brightness if the light is on, otherwise 100%.
        current_brightness = self.brightness if self.is_on else None
        target_brightness = kwargs.get(ATTR_BRIGHTNESS, current_brightness or 255)
        dim_level = target_brightness / 255.0

        ramp_time = kwargs.get(ATTR_TRANSITION)
        if ramp_time is None:
            ramp_time = self._get_ramp_time()

        # Handle Simple RGB devices (e.g., HmIP-BSL)
        if self._has_simple_rgb and self._supports_optical_signal:
            # 1. Determine Color
            rgb_color = self._channel.get("simpleRGBColorState")
            if ATTR_HS_COLOR in kwargs:
                rgb_color = self._hs_to_simple_rgb(kwargs[ATTR_HS_COLOR])

            # Fallback for color if missing or black (default to white)
            if not rgb_color or rgb_color == HMIP_COLOR_BLACK:
                rgb_color = HMIP_COLOR_WHITE

            # 2. Determine Optical Signal Behaviour (The "ON" switch for BSL LEDs/Effects)
            optical_signal = None
            if ATTR_EFFECT in kwargs:
                # If an effect is specified in the service call, use it directly.
                optical_signal = kwargs[ATTR_EFFECT].upper()
            else:
                # If no effect is specified, turn the light on if it's off, or preserve its current non-OFF state.
                current_signal = self._channel.get("opticalSignalBehaviour")
                if current_signal == "OFF" or current_signal is None:
                    optical_signal = "ON"
                else:
                    # Preserve existing non-OFF behavior (e.g., if blinking, keep blinking)
                    optical_signal = current_signal

            # 3. Build Payload for consolidated call
            payload = {"simpleRGBColorState": rgb_color, "dimLevel": dim_level}

            if optical_signal:
                payload["opticalSignalBehaviour"] = optical_signal
                base_path_key = "SET_OPTICAL_SIGNAL_BEHAVIOUR"
                time_path_key = "SET_OPTICAL_SIGNAL_BEHAVIOUR_WITH_TIME"
            else:
                base_path_key = "SET_SIMPLE_RGB_COLOR_STATE"
                time_path_key = "SET_SIMPLE_RGB_COLOR_STATE_WITH_TIME"
            # 4. Determine Path (With or Without Time)
            if ramp_time is not None:
                path = API_PATHS[time_path_key]
                payload["rampTime"] = ramp_time
            else:
                path = API_PATHS[base_path_key]

            # Set optimistic state for immediate feedback
            self._attr_assumed_state = True
            self.async_write_ha_state()

            await _async_light_command(
                self,
                self._client.async_device_control(
                    path, self._device_id, self._channel_index, payload
                ),
                "turn on",
            )
            self._record_command_state_if_null(
                is_on=dim_level > 0.0 and optical_signal != "OFF",
                brightness=target_brightness,
                hs_color=HMIP_RGB_COLOR_MAP.get(rgb_color),
            )
            return

        # Handle Standard RGB/Dimmer Devices
        supported_modes = self.supported_color_modes or set()
        recorded_brightness = (
            target_brightness if ColorMode.ONOFF not in supported_modes else None
        )
        if ATTR_HS_COLOR in kwargs and ColorMode.HS in supported_modes:
            hue = int(kwargs[ATTR_HS_COLOR][0]) % 360
            saturation = kwargs[ATTR_HS_COLOR][1] / 100.0
            await _async_light_command(
                self,
                self._client.async_set_hue_saturation(
                    self._device_id,
                    self._channel_index,
                    hue,
                    saturation,
                    dim_level,
                    ramp_time,
                ),
                "turn on",
            )
            self._record_command_state_if_null(
                is_on=dim_level > 0.0,
                brightness=recorded_brightness,
                hs_color=(float(hue), float(kwargs[ATTR_HS_COLOR][1])),
            )
        elif (
            ATTR_COLOR_TEMP_KELVIN in kwargs and ColorMode.COLOR_TEMP in supported_modes
        ):
            color_temp = kwargs[ATTR_COLOR_TEMP_KELVIN]
            await _async_light_command(
                self,
                self._client.async_set_color_temperature(
                    self._device_id,
                    self._channel_index,
                    color_temp,
                    dim_level,
                    ramp_time,
                ),
                "turn on",
            )
            self._record_command_state_if_null(
                is_on=dim_level > 0.0,
                brightness=recorded_brightness,
                color_temp_kelvin=color_temp,
            )
        else:
            # Simple Dimmer or Switch
            await _async_light_command(
                self,
                self._client.async_set_dim_level(
                    self._device_id, self._channel_index, dim_level, ramp_time
                ),
                "turn on",
            )
            self._record_command_state_if_null(
                is_on=dim_level > 0.0,
                brightness=recorded_brightness,
            )

    async def async_turn_off(self, **kwargs) -> None:
        """Turn the light off."""
        ramp_time = kwargs.get(ATTR_TRANSITION)
        if ramp_time is None:
            ramp_time = self._get_ramp_time()

        if self._has_simple_rgb and self._supports_optical_signal:
            payload = {
                # Preserve color state, set dim to 0, and set signal to OFF
                "simpleRGBColorState": self._channel.get(
                    "simpleRGBColorState", HMIP_COLOR_BLACK
                ),
                "dimLevel": 0.0,
                "opticalSignalBehaviour": "OFF",
            }

            if ramp_time is not None:
                path = API_PATHS["SET_OPTICAL_SIGNAL_BEHAVIOUR_WITH_TIME"]
                payload["rampTime"] = ramp_time
            else:
                path = API_PATHS["SET_OPTICAL_SIGNAL_BEHAVIOUR"]

            # Set optimistic state for immediate feedback
            self._attr_assumed_state = True
            self.async_write_ha_state()

            await _async_light_command(
                self,
                self._client.async_device_control(
                    path, self._device_id, self._channel_index, payload
                ),
                "turn off",
            )
        else:
            await _async_light_command(
                self,
                self._client.async_set_dim_level(
                    self._device_id, self._channel_index, 0.0, ramp_time
                ),
                "turn off",
            )
        self._record_command_state_if_null(is_on=False)


class HcuSwitchLight(HcuSwitch, LightEntity):
    """Switch channel registered as a Light entity in Home Assistant."""

    PLATFORM = Platform.LIGHT

    def __init__(self, coordinator, client, device_data, channel_index):
        super().__init__(coordinator, client, device_data, channel_index)
        channel_label = self._channel.get("label")
        if not channel_label:
            self._set_entity_name(channel_label=None, fallback_name="Light")
            if self._get_same_type_channel_count() > 1:
                self._set_channel_index_name("hcu_light", self._channel_index)
        # Clear any switch-specific device class set by HcuSwitch.__init__
        self._attr_device_class = None
        # Only on/off supported – no dimming or color
        self._attr_color_mode = ColorMode.ONOFF
        self._attr_supported_color_modes = {ColorMode.ONOFF}


class HcuGarageDoorLight(HcuSwitchLight):
    """Drive light on the door channel of a garage door module (HmIP-MOD-HO).

    The HCU reports the light on the same channel as the door (channel role
    GARAGE_DOOR_WITH_LIGHT, field "on") and switches it with setSwitchState.
    The cover on that channel already carries the channel label or the device
    name, so the light is always called "Light".
    """

    def __init__(self, coordinator, client, device_data, channel_index):
        super().__init__(coordinator, client, device_data, channel_index)
        self._attr_translation_key = "hcu_light"
        self._attr_translation_placeholders = {"channel_index": ""}
        with contextlib.suppress(AttributeError):
            del self._attr_name


class HcuNotificationLight(HcuBaseEntity, LightEntity):
    """Representation of a Homematic IP notification light (e.g., HmIP-MP3P)."""

    PLATFORM = Platform.LIGHT
    _attr_translation_key = "hcu_light"
    _attr_supported_color_modes = {ColorMode.HS}
    _attr_color_mode = ColorMode.HS

    def __init__(
        self,
        coordinator: HcuCoordinator,
        client: HcuApiClient,
        device_data: dict,
        channel_index: str,
        **kwargs,
    ):
        """Initialize the notification light entity."""
        super().__init__(coordinator, client, device_data, channel_index)
        channel_label = self._channel.get("label")
        if channel_label:
            self._set_entity_name(channel_label=channel_label)
        else:
            self._set_entity_name(channel_label=None, fallback_name="Light")
            if self._get_same_type_channel_count() > 1:
                self._set_channel_index_name("hcu_light", self._channel_index)
            else:
                self._attr_translation_placeholders = {"channel_index": ""}
        self._attr_unique_id = f"{self._device_id}_{self._channel_index}_light"

    @property
    def is_on(self) -> bool:
        """Return True if the light is on."""
        dim_level = self._channel.get("dimLevel")
        if dim_level is not None:
            return dim_level > 0.0
        return bool(self._channel.get("on"))

    @property
    def brightness(self) -> int | None:
        """Return the brightness (0-255)."""
        dim_level = self._channel.get("dimLevel")
        return int(dim_level * 255) if dim_level is not None else None

    @property
    def hs_color(self) -> tuple[float, float] | None:
        """Return the hue and saturation based on the current RGB color state."""
        rgb_state = self._channel.get("simpleRGBColorState")
        if rgb_state and rgb_state in HMIP_RGB_COLOR_MAP:
            return HMIP_RGB_COLOR_MAP[rgb_state]
        return None

    def _hs_to_simple_rgb(self, hs_color: tuple[float, float]) -> str:
        """Convert HS color to the closest Homematic IP simple RGB color.

        Delegates to the module-level _convert_hs_to_simple_rgb() helper function.
        """
        return _convert_hs_to_simple_rgb(hs_color)

    async def async_turn_on(self, **kwargs) -> None:
        """Turn the notification light on."""

        # Default to current brightness if the light is on, otherwise 100%.
        current_brightness = self.brightness if self.is_on else None

        if ATTR_BRIGHTNESS in kwargs:
            target_brightness = kwargs[ATTR_BRIGHTNESS]
        elif current_brightness is not None:
            target_brightness = current_brightness
        else:
            target_brightness = 255  # 100%

        # Clamp + compute dim level
        target_brightness = max(0, min(255, int(target_brightness)))
        dim_level = target_brightness / 255.0

        ramp_time = kwargs.get(ATTR_TRANSITION)
        if ramp_time is None:
            ramp_time = self._get_ramp_time()

        # 1. Determine Color
        rgb_color = self._channel.get("simpleRGBColorState")
        if ATTR_HS_COLOR in kwargs:
            rgb_color = self._hs_to_simple_rgb(kwargs[ATTR_HS_COLOR])

        # Fallback for color if missing or black (default to white)
        if not rgb_color or rgb_color == HMIP_COLOR_BLACK:
            rgb_color = HMIP_COLOR_WHITE

        payload: dict = {
            "simpleRGBColorState": rgb_color,
            "dimLevel": dim_level,
        }
        if ramp_time is not None:
            path = API_PATHS["SET_SIMPLE_RGB_COLOR_STATE_WITH_TIME"]
            payload["rampTime"] = ramp_time
        else:
            path = API_PATHS["SET_SIMPLE_RGB_COLOR_STATE"]
        await _async_light_command(
            self,
            self._client.async_device_control(
                path,
                self._device_id,
                self._channel_index,
                payload,
            ),
            "turn on",
        )

    async def async_turn_off(self, **kwargs) -> None:
        """Turn the notification light off."""
        ramp_time = kwargs.get(ATTR_TRANSITION)
        if ramp_time is None:
            ramp_time = self._get_ramp_time()

        payload: dict = {
            "simpleRGBColorState": HMIP_COLOR_BLACK,
            "dimLevel": 0.0,
        }
        if ramp_time is not None:
            path = API_PATHS["SET_SIMPLE_RGB_COLOR_STATE_WITH_TIME"]
            payload["rampTime"] = ramp_time
        else:
            path = API_PATHS["SET_SIMPLE_RGB_COLOR_STATE"]
        await _async_light_command(
            self,
            self._client.async_device_control(
                path,
                self._device_id,
                self._channel_index,
                payload,
            ),
            "turn off",
        )

    async def async_play_sound(
        self, sound_file: str, volume: float, duration: float
    ) -> None:
        """Play a sound on this notification device (service call handler)."""
        await self._client.async_set_sound_file(
            device_id=self._device_id,
            channel_index=self._channel_index,
            sound_file=sound_file,
            volume=volume,
            duration=duration,
        )


class HcuLightGroup(HcuSwitchingGroupBase, LightEntity):
    """Representation of a Homematic IP HCU light group."""

    PLATFORM = Platform.LIGHT

    def __init__(
        self,
        coordinator: HcuCoordinator,
        client: HcuApiClient,
        group_data: dict[str, Any],
    ) -> None:
        """Initialize the HCU light group."""
        super().__init__(coordinator, client, group_data)

        # Light groups typically only support on/off for the group
        # (even if they contain dimmers, the group control is usually simple)
        self._attr_supported_color_modes = {ColorMode.ONOFF}
        self._attr_color_mode = ColorMode.ONOFF
