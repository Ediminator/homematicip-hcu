# custom_components/hcu_integration/alarm_control_panel.py
"""Alarm control panel platform for the Homematic IP HCU integration."""

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Any

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    AlarmControlPanelState,
    CodeFormat,
)
from homeassistant.const import ATTR_ENTITY_ID, Platform
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.storage import Store

from .alarm_code import code_fingerprint, lockout_store_key, verify_alarm_code
from .api import HcuApiClient, HcuApiError
from .const import (
    ALARM_CODE_ATTEMPTS_RESET_SECONDS,
    ALARM_CODE_LOCKOUT_RESET_SECONDS,
    ALARM_CODE_LOCKOUT_STEPS,
    ALARM_CODE_MAX_ATTEMPTS,
    CONF_ALARM_CODE_ARM_REQUIRED,
    CONF_ALARM_CODE_HASH,
    DEFAULT_ALARM_CODE_ARM_REQUIRED,
    DOMAIN,
    EVENT_ALARM_CODE_INVALID,
)
from .entity import HcuHomeBaseEntity
from .util import command_failed, get_security_home

if TYPE_CHECKING:
    from .coordinator import HcuConfigEntry, HcuCoordinator

_LOGGER = logging.getLogger(__name__)


# State is pushed by the HCU, so there is no polling to limit, and actions may
# run in parallel.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: "HcuConfigEntry",
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the alarm control panel platform from a config entry."""
    coordinator = config_entry.runtime_data
    coordinator.async_register_platform(
        Platform.ALARM_CONTROL_PANEL, async_add_entities
    )
    if entities := coordinator.entities.get(Platform.ALARM_CONTROL_PANEL):
        async_add_entities(entities)


# HmIP renamed the security zone groups with the 1.79 HCU firmware (new alarm
# system): the interior zone "INTERNAL" became "ABSENCE" and the perimeter
# zone "EXTERNAL" became "PRESENCE". Support both so the integration keeps
# working regardless of which firmware generation the HCU is running.
_ZONE_INTERIOR_KEYS = ("INTERNAL", "ABSENCE")
_ZONE_PERIMETER_KEYS = ("EXTERNAL", "PRESENCE")

# What a call does, for the code check.
_DISARM = "disarm"
_ARM_HOME = "arm_home"
_ARM_AWAY = "arm_away"
# From these states "arm home" changes nothing or only adds protection. From
# any other (armed away, arming, triggered, unknown) it takes the interior
# zone out of the alarm, so it needs the code like disarming does.
_ARM_HOME_FREE_STATES = (
    AlarmControlPanelState.DISARMED,
    AlarmControlPanelState.ARMED_HOME,
)
_LOCKOUT_STORE_VERSION = 1


class HcuAlarmControlPanel(HcuHomeBaseEntity, AlarmControlPanelEntity):
    """Representation of the HCU Security System."""

    PLATFORM = Platform.ALARM_CONTROL_PANEL
    _attr_supported_features = (
        AlarmControlPanelEntityFeature.ARM_HOME
        | AlarmControlPanelEntityFeature.ARM_AWAY
    )
    _enable_turn_on_off_backwards_compatibility = False
    _attr_translation_key = "hcu_alarm"

    def __init__(self, coordinator: "HcuCoordinator", client: HcuApiClient):
        super().__init__(coordinator, client)
        self._attr_unique_id = f"{self._hcu_device_id}_security"
        self._attr_alarm_state: AlarmControlPanelState | None = None
        # Wrong-code counters. Times are wall-clock seconds, because the
        # counters are stored and must survive a restart or reload.
        self._failed_code_attempts = 0
        self._last_code_failure = 0.0
        self._code_locked_until = 0.0
        # Index into ALARM_CODE_LOCKOUT_STEPS for the next lockout.
        self._code_lockout_level = 0
        self._lockout_store: Store[dict[str, Any]] | None = None
        # One check at a time, so parallel calls cannot try many codes before
        # the lockout counts them.
        self._code_check_lock = asyncio.Lock()
        # Hash the counters belong to: only a new code resets them, not other
        # option writes (a door lock PIN text entity also writes the options).
        self._counted_code_hash: str | None = None

    async def async_added_to_hass(self) -> None:
        """Refresh the code settings when the options change (no reload)."""
        await super().async_added_to_hass()
        self._counted_code_hash = self._code_hash
        await self._async_load_lockout()
        self.async_on_remove(
            self.coordinator.config_entry.add_update_listener(
                self._async_options_updated
            )
        )

    async def _async_options_updated(self, hass: HomeAssistant, entry: Any) -> None:
        code_hash = self._code_hash
        if code_hash != self._counted_code_hash:
            self._counted_code_hash = code_hash
            self._reset_lockout()
            await self._async_save_lockout()
        self.async_write_ha_state()

    def _reset_lockout(self) -> None:
        self._failed_code_attempts = 0
        self._last_code_failure = 0.0
        self._code_locked_until = 0.0
        self._code_lockout_level = 0

    async def _async_load_lockout(self) -> None:
        """Restore the counters, unless they belong to another code."""
        self._lockout_store = Store(
            self.hass,
            _LOCKOUT_STORE_VERSION,
            lockout_store_key(self.coordinator.config_entry.entry_id),
        )
        data = await self._lockout_store.async_load()
        code_hash = self._code_hash
        if (
            not isinstance(data, dict)
            or code_hash is None
            or data.get("code_id") != code_fingerprint(code_hash)
        ):
            return
        try:
            failed = int(data["failed"])
            level = int(data["level"])
            last_failure = float(data["last_failure"])
            locked_until = float(data["locked_until"])
        except (KeyError, TypeError, ValueError):
            return
        self._failed_code_attempts = max(0, min(failed, ALARM_CODE_MAX_ATTEMPTS - 1))
        self._code_lockout_level = max(0, min(level, len(ALARM_CODE_LOCKOUT_STEPS) - 1))
        self._last_code_failure = last_failure
        self._code_locked_until = locked_until

    async def _async_save_lockout(self) -> None:
        """Write the counters now; a wrong code is rare, so nothing is delayed."""
        if self._lockout_store is None:
            return
        code_hash = self._code_hash
        if code_hash is None:
            await self._lockout_store.async_remove()
            return
        await self._lockout_store.async_save(
            {
                "code_id": code_fingerprint(code_hash),
                "failed": self._failed_code_attempts,
                "level": self._code_lockout_level,
                "last_failure": self._last_code_failure,
                "locked_until": self._code_locked_until,
            }
        )

    @property
    def _code_hash(self) -> str | None:
        code_hash = self.coordinator.config_entry.options.get(CONF_ALARM_CODE_HASH)
        return code_hash if isinstance(code_hash, str) and code_hash else None

    @property
    def code_format(self) -> CodeFormat | None:
        """Ask for a numeric code once one is configured."""
        return CodeFormat.NUMBER if self._code_hash else None

    @property
    def code_arm_required(self) -> bool:
        """Return whether arming needs the code too.

        Disarming always needs it, and so does "arm home" when it would lower
        the protection (see ``_ARM_HOME_FREE_STATES``).
        """
        if not self._code_hash:
            return False
        return bool(
            self.coordinator.config_entry.options.get(
                CONF_ALARM_CODE_ARM_REQUIRED, DEFAULT_ALARM_CODE_ARM_REQUIRED
            )
        )

    async def _async_check_code(self, code: str | None, action: str) -> None:
        """Raise unless ``code`` is right; nothing is sent to the HCU otherwise.

        The check runs here on the server, so a direct service or API call
        cannot skip it the way it could skip a code in a dashboard card.
        """
        # Taken now: a parallel call on this entity replaces ``_context``
        # while this one waits for the lock.
        context = self._context
        if self._code_needed(action) is None:
            return
        async with self._code_check_lock:
            # Read the settings inside the lock, so a call queued before a
            # code change is checked against the new code.
            code_hash = self._code_needed(action)
            if code_hash is None:
                return
            await self._async_verify_code(code, code_hash, action, context=context)

    def _code_needed(self, action: str) -> str | None:
        """Return the hash to check against, or None if no code is needed."""
        code_hash = self._code_hash
        if code_hash is None:
            return None
        if action == _DISARM or self.code_arm_required:
            return code_hash
        if action == _ARM_HOME and self.alarm_state not in _ARM_HOME_FREE_STATES:
            return code_hash
        return None

    def _lockout_remaining(self) -> float:
        """Return the seconds the code check is still locked, 0 if it is not."""
        remaining = self._code_locked_until - time.time()
        # A clock that was set back must not turn a lockout into a long one.
        longest = ALARM_CODE_LOCKOUT_STEPS[-1]
        if remaining > longest:
            self._code_locked_until = time.time() + longest
            remaining = longest
        return max(0.0, remaining)

    async def _async_verify_code(
        self,
        code: str | None,
        code_hash: str,
        action: str,
        *,
        context: Context | None,
    ) -> None:
        remaining = self._lockout_remaining()
        if remaining > 0:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="alarm_code_locked",
                translation_placeholders={
                    "entity": str(self.entity_id),
                    "minutes": str(max(1, round(remaining / 60))),
                },
            )
        if not code:
            # No guess was made, so this does not count as a wrong code: a
            # card or automation that calls without a code cannot lock
            # everybody out.
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="alarm_code_missing",
                translation_placeholders={"entity": str(self.entity_id)},
            )

        while True:
            matches = await self.hass.async_add_executor_job(
                verify_alarm_code, code, code_hash
            )
            current = self._code_needed(action)
            if current is None:
                # The code was removed while hashing: nothing to check anymore.
                return
            if current == code_hash:
                break
            # The code changed while hashing: check against the new one.
            code_hash = current
        if matches:
            if self._failed_code_attempts or self._code_lockout_level:
                self._reset_lockout()
                await self._async_save_lockout()
            return

        now = time.time()
        since_last = now - self._last_code_failure
        if since_last > ALARM_CODE_ATTEMPTS_RESET_SECONDS:
            self._failed_code_attempts = 0
        if since_last > ALARM_CODE_LOCKOUT_RESET_SECONDS:
            self._code_lockout_level = 0
        self._failed_code_attempts += 1
        self._last_code_failure = now
        locked_for = 0
        if self._failed_code_attempts >= ALARM_CODE_MAX_ATTEMPTS:
            locked_for = ALARM_CODE_LOCKOUT_STEPS[self._code_lockout_level]
            self._code_locked_until = now + locked_for
            self._code_lockout_level = min(
                self._code_lockout_level + 1, len(ALARM_CODE_LOCKOUT_STEPS) - 1
            )
            self._failed_code_attempts = 0
        await self._async_save_lockout()
        _LOGGER.warning(
            "Wrong alarm code for %s (user %s)%s",
            self.entity_id,
            context.user_id if context else None,
            f"; locked for {locked_for} s" if locked_for else "",
        )
        self.hass.bus.async_fire(
            EVENT_ALARM_CODE_INVALID,
            {
                ATTR_ENTITY_ID: self.entity_id,
                "user_id": context.user_id if context else None,
                "action": "disarm" if action == _DISARM else "arm",
                "locked": bool(locked_for),
            },
            context=context,
        )
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="alarm_code_invalid",
            translation_placeholders={"entity": str(self.entity_id)},
        )

    @property
    def _security_home(self) -> dict:
        return get_security_home(self._home)

    @staticmethod
    def _zone_keys(zones: dict) -> tuple[str, str]:
        """Return the (interior, perimeter) zone key names currently used by the HCU."""
        interior_key = next(
            (key for key in _ZONE_INTERIOR_KEYS if key in zones),
            _ZONE_INTERIOR_KEYS[-1],
        )
        perimeter_key = next(
            (key for key in _ZONE_PERIMETER_KEYS if key in zones),
            _ZONE_PERIMETER_KEYS[-1],
        )
        return interior_key, perimeter_key

    @staticmethod
    def _is_legacy_zone_naming(interior_key: str) -> bool:
        """Pre-1.79 firmware allows INTERNAL+EXTERNAL to be active together (arm away).

        The 1.79+ PRESENCE/ABSENCE naming instead treats the two zones as
        mutually exclusive modes, so only one is ever active at a time.
        """
        return interior_key == _ZONE_INTERIOR_KEYS[0]

    def _zones_activation_payload(
        self, zones: dict, *, armed_home: bool, armed_away: bool
    ) -> dict[str, bool]:
        """Build the zonesActivation payload for the given target arm state."""
        interior_key, perimeter_key = self._zone_keys(zones)
        if self._is_legacy_zone_naming(interior_key):
            return {interior_key: armed_away, perimeter_key: armed_home or armed_away}
        return {interior_key: armed_away, perimeter_key: armed_home}

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if self._home_uuid in self.coordinator.data:
            # Clear the optimistic state. The base class ends the assumed state
            # and writes the confirmed state once, so no "unknown" state is
            # written in between.
            self._attr_alarm_state = None

        super()._handle_coordinator_update()

    @property
    def alarm_state(self) -> AlarmControlPanelState | None:
        if self._attr_assumed_state:
            return self._attr_alarm_state

        sec_home = self._security_home
        if not sec_home:
            return None

        if sec_home.get("intrusionAlarmActive") or sec_home.get("safetyAlarmActive"):
            return AlarmControlPanelState.TRIGGERED

        if sec_home.get("activationInProgress"):
            return AlarmControlPanelState.ARMING

        zones = sec_home.get("securityZones", {})

        if not isinstance(zones, dict):
            _LOGGER.warning(
                "Security zones data is not in the expected format: %s", zones
            )
            return AlarmControlPanelState.DISARMED

        interior_key, perimeter_key = self._zone_keys(zones)
        internal_group_id = zones.get(interior_key)
        external_group_id = zones.get(perimeter_key)

        # A zone can point to a group that is not (or no longer) in the cached
        # state, e.g. while the HCU is still sending groups; treat it as inactive.
        internal_group = (
            self._client.get_group_by_id(internal_group_id)
            if internal_group_id
            else None
        ) or {}
        external_group = (
            self._client.get_group_by_id(external_group_id)
            if external_group_id
            else None
        ) or {}

        internal_active = internal_group.get("active", False)
        external_active = external_group.get("active", False)

        if self._is_legacy_zone_naming(interior_key):
            if internal_active and external_active:
                return AlarmControlPanelState.ARMED_AWAY
            if external_active:
                return AlarmControlPanelState.ARMED_HOME
            return AlarmControlPanelState.DISARMED

        # PRESENCE/ABSENCE are mutually exclusive modes: only one zone is
        # ever active at a time.
        if internal_active:
            return AlarmControlPanelState.ARMED_AWAY
        if external_active:
            return AlarmControlPanelState.ARMED_HOME
        return AlarmControlPanelState.DISARMED

    async def _async_set_alarm_state(
        self, new_state: AlarmControlPanelState, payload: dict
    ) -> None:
        if new_state in (
            AlarmControlPanelState.ARMED_HOME,
            AlarmControlPanelState.ARMED_AWAY,
        ):
            self._attr_alarm_state = AlarmControlPanelState.ARMING
        else:
            self._attr_alarm_state = new_state

        self._attr_assumed_state = True
        self.async_write_ha_state()

        try:
            await self._client.async_set_zones_activation(payload=payload)
        except (HcuApiError, ConnectionError) as err:
            _LOGGER.error("Failed to set alarm state for %s: %s", self.name, err)
            self._attr_alarm_state = None
            self._attr_assumed_state = False
            self.async_write_ha_state()
            raise command_failed(self.entity_id, err) from err

    async def async_alarm_disarm(self, code: str | None = None) -> None:
        """Send disarm command."""
        await self._async_check_code(code, _DISARM)
        zones = self._security_home.get("securityZones", {})
        payload = self._zones_activation_payload(
            zones, armed_home=False, armed_away=False
        )
        await self._async_set_alarm_state(
            AlarmControlPanelState.DISARMED, {"zonesActivation": payload}
        )

    async def async_alarm_arm_home(self, code: str | None = None) -> None:
        """Send arm home command."""
        await self._async_check_code(code, _ARM_HOME)
        zones = self._security_home.get("securityZones", {})
        payload = self._zones_activation_payload(
            zones, armed_home=True, armed_away=False
        )
        await self._async_set_alarm_state(
            AlarmControlPanelState.ARMED_HOME, {"zonesActivation": payload}
        )

    async def async_alarm_arm_away(self, code: str | None = None) -> None:
        """Send arm away command."""
        await self._async_check_code(code, _ARM_AWAY)
        zones = self._security_home.get("securityZones", {})
        payload = self._zones_activation_payload(
            zones, armed_home=False, armed_away=True
        )
        await self._async_set_alarm_state(
            AlarmControlPanelState.ARMED_AWAY, {"zonesActivation": payload}
        )
