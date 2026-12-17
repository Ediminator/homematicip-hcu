# custom_components/hcu_integration/fan.py
"""Fan platform for the Homematic IP HCU integration."""

from __future__ import annotations

from collections.abc import Coroutine
import logging
import math
from typing import TYPE_CHECKING, Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import HcuApiClient, HcuApiError
from .const import VENTILATION_STATE_OFF, VENTILATION_STATE_ON
from .entity import HcuBaseEntity
from .util import command_failed

if TYPE_CHECKING:
    from .coordinator import HcuConfigEntry, HcuCoordinator

_LOGGER = logging.getLogger(__name__)

# State is pushed by the HCU, so there is no polling to limit, and actions may
# run in parallel.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: HcuConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the fan platform from a config entry."""
    coordinator = config_entry.runtime_data
    coordinator.async_register_platform(Platform.FAN, async_add_entities)
    if entities := coordinator.entities.get(Platform.FAN):
        async_add_entities(entities)


class HcuFan(HcuBaseEntity, FanEntity):
    """Fan entity for a Homematic IP HCU ventilation actuator channel."""

    PLATFORM = Platform.FAN
    _attr_speed_count = 100
    _attr_supported_features = (
        FanEntityFeature.SET_SPEED
        | FanEntityFeature.TURN_ON
        | FanEntityFeature.TURN_OFF
    )

    def __init__(
        self,
        coordinator: HcuCoordinator,
        client: HcuApiClient,
        device_data: dict[str, Any],
        channel_index: str,
    ) -> None:
        """Initialize the fan entity."""
        super().__init__(coordinator, client, device_data, channel_index)
        channel_label = self._channel.get("label")
        self._set_entity_name(channel_label=channel_label, fallback_name="Fan")
        if not channel_label and self._get_same_type_channel_count() > 1:
            self._set_channel_index_name("hcu_fan", self._channel_index)
        self._attr_unique_id = f"{self._device_id}_{self._channel_index}_fan"

    def _read_ventilation_level(self) -> float | None:
        """Return ventilationLevel as a finite float, or None if missing/invalid."""
        level = self._channel.get("ventilationLevel")
        if (
            isinstance(level, (int, float))
            and not isinstance(level, bool)
            and math.isfinite(level)
        ):
            return float(level)
        return None

    @property
    def is_on(self) -> bool | None:
        """Return True if the fan is running."""
        state = self._channel.get("ventilationState")
        if state == VENTILATION_STATE_ON:
            return True
        if state == VENTILATION_STATE_OFF:
            return False
        level = self._read_ventilation_level()
        return level > 0.0 if level is not None else None

    @property
    def percentage(self) -> int | None:
        """Return the current speed as a percentage."""
        if self._channel.get("ventilationState") == VENTILATION_STATE_OFF:
            return 0
        level = self._read_ventilation_level()
        if level is None:
            return None
        return round(max(0.0, min(1.0, level)) * 100)

    async def _async_run_command(
        self, coro: Coroutine[Any, Any, None], action_desc: str
    ) -> None:
        """Await a fan API call and clear assumed state on failure."""
        try:
            await coro
        except (HcuApiError, ConnectionError) as err:
            _LOGGER.error("Failed to %s %s: %s", action_desc, self.entity_id, err)
            self._attr_assumed_state = False
            self.async_write_ha_state()
            raise command_failed(self.entity_id, err) from err

    async def async_set_percentage(self, percentage: int) -> None:
        """Set the speed of the fan, as a percentage."""
        if percentage <= 0:
            await self.async_turn_off()
            return
        level = min(100, percentage) / 100.0
        await self._async_run_command(
            self._client.async_set_ventilation_level(
                self._device_id, self._channel_index, level
            ),
            "set ventilation level",
        )

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        """Turn on the fan."""
        if percentage is not None:
            await self.async_set_percentage(percentage)
            return
        await self._async_run_command(
            self._client.async_set_ventilation_state(
                self._device_id, self._channel_index, VENTILATION_STATE_ON
            ),
            "turn on",
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off the fan."""
        await self._async_run_command(
            self._client.async_set_ventilation_state(
                self._device_id, self._channel_index, VENTILATION_STATE_OFF
            ),
            "turn off",
        )
