# custom_components/hcu_integration/fan.py
"""Fan platform for the Homematic IP HCU integration."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from dataclasses import dataclass
import logging
import math
from typing import TYPE_CHECKING, Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import ExtraStoredData, RestoreEntity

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


@dataclass
class HcuFanStoredData(ExtraStoredData):
    """Last non-zero fan speed kept across restarts and reloads."""

    last_percentage: int

    def as_dict(self) -> dict[str, Any]:
        """Return the stored percentage as a dict."""
        return {"last_percentage": self.last_percentage}


class HcuFan(RestoreEntity, HcuBaseEntity, FanEntity):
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
        self._last_percentage: int | None = None
        self._last_observed_percentage: int | None = None
        # Serializes commands on this fan (other fans still run in parallel) so
        # speed writes, turn_on, and turn_off stay in FIFO call order and queued
        # speed writes allocate their sequence number only when sent.
        self._command_lock = asyncio.Lock()
        self._speed_command_seq = 0
        self._applied_speed_seq = 0
        self._remember_current_percentage()

    def _remember_current_percentage(self) -> None:
        """Record a changed non-zero speed reported by the HCU."""
        pct = self.percentage
        if pct == self._last_observed_percentage:
            return
        self._last_observed_percentage = pct
        if pct is not None and pct > 0 and pct != self._last_percentage:
            self._speed_command_seq += 1
            self._applied_speed_seq = self._speed_command_seq
            self._last_percentage = pct

    async def async_added_to_hass(self) -> None:
        """Restore the last non-zero speed when the fan starts off."""
        await super().async_added_to_hass()
        if self._last_percentage is not None:
            return
        if (last := await self.async_get_last_extra_data()) is None:
            return
        raw = last.as_dict().get("last_percentage")
        if isinstance(raw, int) and not isinstance(raw, bool) and 1 <= raw <= 100:
            self._last_percentage = raw

    @property
    def extra_restore_state_data(self) -> HcuFanStoredData | None:
        """Return the last non-zero speed for Home Assistant state restoration."""
        if self._last_percentage is None:
            return None
        return HcuFanStoredData(self._last_percentage)

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if self._device_id in self.coordinator.data:
            self._remember_current_percentage()
        super()._handle_coordinator_update()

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

    async def _async_set_percentage_locked(self, percentage: int) -> None:
        """Send a non-zero ventilation level while holding _command_lock."""
        clamped = min(100, percentage)
        level = clamped / 100.0
        self._speed_command_seq += 1
        cmd_seq = self._speed_command_seq
        await self._async_run_command(
            self._client.async_set_ventilation_level(
                self._device_id, self._channel_index, level
            ),
            "set ventilation level",
        )
        if cmd_seq > self._applied_speed_seq:
            self._applied_speed_seq = cmd_seq
            self._last_percentage = clamped

    async def _async_turn_off_locked(self) -> None:
        """Send NO_VENTILATION while holding _command_lock."""
        await self._async_run_command(
            self._client.async_set_ventilation_state(
                self._device_id, self._channel_index, VENTILATION_STATE_OFF
            ),
            "turn off",
        )

    async def async_set_percentage(self, percentage: int) -> None:
        """Set the speed of the fan, as a percentage."""
        async with self._command_lock:
            if percentage <= 0:
                await self._async_turn_off_locked()
                return
            await self._async_set_percentage_locked(percentage)

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        """Turn on the fan."""
        async with self._command_lock:
            if percentage is not None:
                if percentage <= 0:
                    await self._async_turn_off_locked()
                    return
                await self._async_set_percentage_locked(percentage)
                return
            if self._last_percentage is not None:
                await self._async_set_percentage_locked(self._last_percentage)
                return
            await self._async_run_command(
                self._client.async_set_ventilation_state(
                    self._device_id, self._channel_index, VENTILATION_STATE_ON
                ),
                "turn on",
            )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off the fan."""
        async with self._command_lock:
            await self._async_turn_off_locked()
