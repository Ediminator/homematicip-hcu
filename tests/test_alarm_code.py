"""Tests for the optional alarm code: hashing, the server-side check, options."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.components.alarm_control_panel import (
    DOMAIN as ALARM_DOMAIN,
    AlarmControlPanelState,
    CodeFormat,
)
from homeassistant.components.alarm_control_panel.const import DATA_COMPONENT
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST
from homeassistant.core import Context, Event, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError, Unauthorized, UnknownUser
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hcu_integration import (
    alarm_code,
    async_reload_entry,
    async_remove_entry,
)
from custom_components.hcu_integration.alarm_code import (
    code_fingerprint,
    hash_alarm_code,
    is_valid_alarm_code,
    verify_alarm_code,
)
from custom_components.hcu_integration.const import (
    ALARM_CODE_ATTEMPTS_RESET_SECONDS,
    ALARM_CODE_LOCKOUT_RESET_SECONDS,
    ALARM_CODE_LOCKOUT_SECONDS,
    ALARM_CODE_LOCKOUT_STEPS,
    ALARM_CODE_MAX_ATTEMPTS,
    ATTR_BODY,
    ATTR_PATH,
    AUTH_TYPE_PLUGIN,
    CONF_ALARM_CODE,
    CONF_ALARM_CODE_ARM_REQUIRED,
    CONF_ALARM_CODE_CONFIRM,
    CONF_ALARM_CODE_HASH,
    CONF_ALARM_CODE_REMOVE,
    CONF_AUTH_TYPE,
    CONF_DEV,
    CONF_DEVICE_PINS,
    DOMAIN,
    EVENT_ALARM_CODE_INVALID,
    SERVICE_SEND_API_COMMAND,
)
from custom_components.hcu_integration.services import async_register_services

from .test_alarm_control_panel_coverage import _create_panel

pytestmark = pytest.mark.usefixtures("mock_async_zeroconf")

CODE = "4711"
CLOCK = "custom_components.hcu_integration.alarm_control_panel.time.time"


@pytest.fixture(autouse=True)
def fast_hashing():
    """Use few PBKDF2 rounds so the tests stay fast (the format is the same)."""
    with patch.object(alarm_code, "_ITERATIONS", 1_000):
        yield


@pytest.fixture
def code_hash() -> str:
    return hash_alarm_code(CODE)


def _panel_with_code(
    hass: HomeAssistant, code_hash: str | None, *, arm_required: bool = False
) -> tuple[Any, MagicMock]:
    panel, coordinator, client = _create_panel(hass)
    panel.async_write_ha_state = MagicMock()
    panel.entity_id = "alarm_control_panel.hcu"
    options: dict[str, Any] = {CONF_ALARM_CODE_ARM_REQUIRED: arm_required}
    if code_hash:
        options[CONF_ALARM_CODE_HASH] = code_hash
    coordinator.config_entry.options = options
    return panel, client


# ---------------------------------------------------------------------------
# Hashing
# ---------------------------------------------------------------------------


def _assert_hash_format(stored: str) -> None:
    """Only algorithm, rounds, salt and digest: no field can hold the code."""
    algorithm, rounds, salt_hex, digest_hex = stored.split("$")
    assert algorithm == "pbkdf2_sha256"
    assert int(rounds) > 0
    assert len(bytes.fromhex(salt_hex)) == 16
    assert len(bytes.fromhex(digest_hex)) == 32


def test_hash_has_only_salt_and_digest_and_uses_a_fresh_salt() -> None:
    first = hash_alarm_code(CODE)
    second = hash_alarm_code(CODE)
    _assert_hash_format(first)
    assert first != second
    assert verify_alarm_code(CODE, first)
    assert verify_alarm_code(CODE, second)


@pytest.mark.parametrize("code", [None, "", "4712", "47110", " 4711"])
def test_verify_rejects_wrong_or_missing_code(code: str | None, code_hash) -> None:
    assert not verify_alarm_code(code, code_hash)


@pytest.mark.parametrize(
    "stored",
    [
        "",
        "plain",
        "md5$1$00$00",
        "pbkdf2_sha256$x$00$00",
        "pbkdf2_sha256$0$00$00",
        "pbkdf2_sha256$1$zz$00",
        "pbkdf2_sha256$1$$",
        None,
    ],
)
def test_verify_fails_closed_on_a_broken_hash(stored: Any) -> None:
    assert not verify_alarm_code(CODE, stored)


@pytest.mark.parametrize(
    ("code", "valid"),
    [
        ("1234", True),
        ("123456789012", True),
        ("123", False),
        ("1234567890123", False),
        ("12a4", False),
        ("１２３４", False),
        ("", False),
    ],
)
def test_code_format(code: str, valid: bool) -> None:
    assert is_valid_alarm_code(code) is valid


# ---------------------------------------------------------------------------
# Entity
# ---------------------------------------------------------------------------


async def test_without_code_nothing_is_asked(hass: HomeAssistant) -> None:
    panel, client = _panel_with_code(hass, None, arm_required=True)
    assert panel.code_format is None
    assert panel.code_arm_required is False
    await panel.async_alarm_disarm()
    client.async_set_zones_activation.assert_awaited_once()


async def test_disarm_needs_the_right_code(hass: HomeAssistant, code_hash) -> None:
    panel, client = _panel_with_code(hass, code_hash)
    assert panel.code_format is CodeFormat.NUMBER
    events: list[Event] = []
    hass.bus.async_listen(EVENT_ALARM_CODE_INVALID, events.append)

    for wrong in ("0000", "1234"):
        with pytest.raises(ServiceValidationError) as err:
            await panel.async_alarm_disarm(wrong)
        assert err.value.translation_key == "alarm_code_invalid"
    client.async_set_zones_activation.assert_not_awaited()
    await hass.async_block_till_done()
    assert len(events) == 2
    assert events[0].data["entity_id"] == "alarm_control_panel.hcu"
    assert events[0].data["action"] == "disarm"
    assert events[0].data["locked"] is False

    await panel.async_alarm_disarm(CODE)
    client.async_set_zones_activation.assert_awaited_once()
    assert panel.alarm_state == AlarmControlPanelState.DISARMED


async def test_arming_needs_the_code_only_when_set(
    hass: HomeAssistant, code_hash
) -> None:
    panel, client = _panel_with_code(hass, code_hash, arm_required=False)
    assert panel.code_arm_required is False
    await panel.async_alarm_arm_away()
    client.async_set_zones_activation.assert_awaited_once()
    panel, client = _panel_with_code(hass, code_hash, arm_required=False)
    await panel.async_alarm_arm_home()
    client.async_set_zones_activation.assert_awaited_once()

    panel, client = _panel_with_code(hass, code_hash, arm_required=True)
    assert panel.code_arm_required is True
    with pytest.raises(ServiceValidationError):
        await panel.async_alarm_arm_away()
    with pytest.raises(ServiceValidationError):
        await panel.async_alarm_arm_home("9999")
    client.async_set_zones_activation.assert_not_awaited()
    await panel.async_alarm_arm_home(CODE)
    client.async_set_zones_activation.assert_awaited_once()


async def test_lockout_after_too_many_wrong_codes(
    hass: HomeAssistant, code_hash
) -> None:
    panel, client = _panel_with_code(hass, code_hash)
    events: list[Event] = []
    hass.bus.async_listen(EVENT_ALARM_CODE_INVALID, events.append)
    now = 1_000.0
    mono = CLOCK

    with patch(mono, return_value=now):
        for _ in range(ALARM_CODE_MAX_ATTEMPTS):
            with pytest.raises(ServiceValidationError):
                await panel.async_alarm_disarm("0000")
        await hass.async_block_till_done()
        assert events[-1].data["locked"] is True

        # Locked: even the right code is refused, and nothing reaches the HCU.
        with pytest.raises(ServiceValidationError) as err:
            await panel.async_alarm_disarm(CODE)
        assert err.value.translation_key == "alarm_code_locked"

    with (
        patch(mono, return_value=now + ALARM_CODE_LOCKOUT_SECONDS - 1),
        pytest.raises(ServiceValidationError),
    ):
        await panel.async_alarm_disarm(CODE)
    client.async_set_zones_activation.assert_not_awaited()

    with patch(mono, return_value=now + ALARM_CODE_LOCKOUT_SECONDS + 1):
        await panel.async_alarm_disarm(CODE)
    client.async_set_zones_activation.assert_awaited_once()


async def test_right_code_resets_the_counter(hass: HomeAssistant, code_hash) -> None:
    panel, client = _panel_with_code(hass, code_hash)
    for _ in range(ALARM_CODE_MAX_ATTEMPTS - 1):
        with pytest.raises(ServiceValidationError):
            await panel.async_alarm_disarm("0000")
    await panel.async_alarm_disarm(CODE)
    for _ in range(ALARM_CODE_MAX_ATTEMPTS - 1):
        with pytest.raises(ServiceValidationError):
            await panel.async_alarm_disarm("0000")
    await panel.async_alarm_disarm(CODE)
    assert client.async_set_zones_activation.await_count == 2


async def test_service_call_cannot_skip_the_code(
    hass: HomeAssistant, code_hash
) -> None:
    """A plain alarm_disarm action, as any logged-in user can send, is refused."""
    assert await async_setup_component(hass, ALARM_DOMAIN, {})
    panel, client = _panel_with_code(hass, code_hash)
    del panel.async_write_ha_state  # use the real one on a registered entity
    panel.hass = None
    panel.entity_id = None
    panel._attr_unique_id = "hcu-1_security"
    with patch.object(type(panel), "device_info", None):
        await hass.data[DATA_COMPONENT].async_add_entities([panel])
        entity_id = panel.entity_id
        assert hass.states.get(entity_id).attributes["code_format"] == "number"

        for data in ({}, {"code": "0000"}):
            with pytest.raises(ServiceValidationError):
                await hass.services.async_call(
                    ALARM_DOMAIN,
                    "alarm_disarm",
                    {"entity_id": entity_id, **data},
                    blocking=True,
                )
        client.async_set_zones_activation.assert_not_awaited()

        await hass.services.async_call(
            ALARM_DOMAIN,
            "alarm_disarm",
            {"entity_id": entity_id, "code": CODE},
            blocking=True,
        )
        client.async_set_zones_activation.assert_awaited_once()


async def _lock_out(panel: Any) -> None:
    for _ in range(ALARM_CODE_MAX_ATTEMPTS):
        with pytest.raises(ServiceValidationError):
            await panel.async_alarm_disarm("0000")


async def test_unrelated_option_change_keeps_the_lockout(
    hass: HomeAssistant, code_hash
) -> None:
    """Writing other options (a door lock PIN) must not clear the lockout."""
    panel, client = _panel_with_code(hass, code_hash)
    panel._counted_code_hash = code_hash  # as after async_added_to_hass
    entry = panel.coordinator.config_entry
    await _lock_out(panel)

    entry.options = {**entry.options, CONF_DEVICE_PINS: {"lock-1": "1234"}}
    await panel._async_options_updated(hass, entry)
    with pytest.raises(ServiceValidationError) as err:
        await panel.async_alarm_disarm(CODE)
    assert err.value.translation_key == "alarm_code_locked"

    # A new code starts with a clean counter.
    new_code = "8642"
    entry.options = {**entry.options, CONF_ALARM_CODE_HASH: hash_alarm_code(new_code)}
    await panel._async_options_updated(hass, entry)
    await panel.async_alarm_disarm(new_code)
    client.async_set_zones_activation.assert_awaited_once()


async def test_queued_call_is_checked_against_a_new_code(
    hass: HomeAssistant, code_hash
) -> None:
    """A call waiting for the lock while the code changes uses the new code."""
    panel, client = _panel_with_code(hass, code_hash)
    entry = panel.coordinator.config_entry
    await panel._code_check_lock.acquire()
    task = hass.async_create_task(panel.async_alarm_disarm(CODE))
    await asyncio.sleep(0)
    entry.options = {**entry.options, CONF_ALARM_CODE_HASH: hash_alarm_code("8642")}
    panel._code_check_lock.release()
    with pytest.raises(ServiceValidationError) as err:
        await task
    assert err.value.translation_key == "alarm_code_invalid"
    client.async_set_zones_activation.assert_not_awaited()


async def test_code_changed_while_hashing_is_checked_again(
    hass: HomeAssistant, code_hash
) -> None:
    """The old code no longer counts once a new one is saved during the check."""
    panel, client = _panel_with_code(hass, code_hash)
    entry = panel.coordinator.config_entry
    new_hash = hash_alarm_code("8642")
    real_verify = verify_alarm_code

    def verify_and_change_code(code: str | None, stored: str) -> bool:
        result = real_verify(code, stored)
        entry.options = {**entry.options, CONF_ALARM_CODE_HASH: new_hash}
        return result

    with patch(
        "custom_components.hcu_integration.alarm_control_panel.verify_alarm_code",
        side_effect=verify_and_change_code,
    ):
        with pytest.raises(ServiceValidationError):
            await panel.async_alarm_disarm(CODE)
        client.async_set_zones_activation.assert_not_awaited()
        await panel.async_alarm_disarm("8642")
    client.async_set_zones_activation.assert_awaited_once()


async def test_wrong_code_event_names_the_caller_of_a_queued_call(
    hass: HomeAssistant, code_hash
) -> None:
    """A parallel call replaces _context; the event keeps the right user."""
    panel, _client = _panel_with_code(hass, code_hash)
    events: list[Event] = []
    hass.bus.async_listen(EVENT_ALARM_CODE_INVALID, events.append)
    await panel._code_check_lock.acquire()
    panel.async_set_context(Context(user_id="first"))
    task = hass.async_create_task(panel.async_alarm_disarm("0000"))
    await asyncio.sleep(0)
    panel.async_set_context(Context(user_id="second"))
    panel._code_check_lock.release()
    with pytest.raises(ServiceValidationError):
        await task
    await hass.async_block_till_done()
    assert events[0].data["user_id"] == "first"


# ---------------------------------------------------------------------------
# Raw commands
# ---------------------------------------------------------------------------


@pytest.fixture
async def raw_command_client(hass: HomeAssistant) -> MagicMock:
    entry = _entry(hass, {})
    client = MagicMock()
    client.async_send_api_command = AsyncMock()
    entry.runtime_data = SimpleNamespace(entities={}, client=client, _ha_bridge=None)
    entry.mock_state(hass, ConfigEntryState.LOADED)
    async_register_services(hass)
    client.entry = entry
    return client


async def _raw_disarm(hass: HomeAssistant, user_id: str | None) -> None:
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SEND_API_COMMAND,
        {
            ATTR_PATH: "/hmip/home/security/setExtendedZonesActivation",
            ATTR_BODY: {"zonesActivation": {"ABSENCE": False, "PRESENCE": False}},
        },
        blocking=True,
        context=Context(user_id=user_id),
    )


async def test_raw_command_needs_an_admin_while_a_code_is_set(
    hass: HomeAssistant,
    hass_admin_user,
    hass_read_only_user,
    raw_command_client: MagicMock,
    code_hash,
) -> None:
    """send_api_command could switch the zones and skip the code check."""
    client = raw_command_client
    entry = client.entry

    # Without a code nothing changes for anybody.
    await _raw_disarm(hass, hass_read_only_user.id)
    assert client.async_send_api_command.await_count == 1

    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_ALARM_CODE_HASH: code_hash}
    )
    with pytest.raises(Unauthorized):
        await _raw_disarm(hass, hass_read_only_user.id)
    with pytest.raises(UnknownUser):
        await _raw_disarm(hass, "no-such-user")
    assert client.async_send_api_command.await_count == 1

    # Admins and calls without a user (automations) still work.
    await _raw_disarm(hass, hass_admin_user.id)
    await _raw_disarm(hass, None)
    assert client.async_send_api_command.await_count == 3


# ---------------------------------------------------------------------------
# Options flow
# ---------------------------------------------------------------------------


def _entry(hass: HomeAssistant, options: dict[str, Any]) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_HOST: "192.0.2.10", CONF_AUTH_TYPE: AUTH_TYPE_PLUGIN},
        options={CONF_DEV: False, **options},
        unique_id="hcu-1",
    )
    entry.add_to_hass(hass)
    return entry


async def _open_step(hass: HomeAssistant, entry: MockConfigEntry) -> dict:
    res = await hass.config_entries.options.async_init(entry.entry_id)
    return await hass.config_entries.options.async_configure(
        res["flow_id"], user_input={"next_step_id": "alarm_code"}
    )


@pytest.fixture
def mock_setup_entry():
    with patch(
        "custom_components.hcu_integration.async_setup_entry", return_value=True
    ):
        yield


@pytest.mark.usefixtures("mock_setup_entry")
async def test_options_set_code_stores_only_a_hash(hass: HomeAssistant) -> None:
    entry = _entry(hass, {})
    form = await _open_step(hass, entry)
    assert form["type"] is FlowResultType.FORM
    assert CONF_ALARM_CODE_REMOVE not in form["data_schema"].schema

    res = await hass.config_entries.options.async_configure(
        form["flow_id"],
        user_input={
            CONF_ALARM_CODE: CODE,
            CONF_ALARM_CODE_CONFIRM: CODE,
            CONF_ALARM_CODE_ARM_REQUIRED: True,
        },
    )
    assert res["type"] is FlowResultType.CREATE_ENTRY
    assert CONF_ALARM_CODE not in res["data"]
    assert CONF_ALARM_CODE_CONFIRM not in res["data"]
    assert set(entry.options) == {
        CONF_DEV,
        CONF_ALARM_CODE_HASH,
        CONF_ALARM_CODE_ARM_REQUIRED,
    }
    _assert_hash_format(entry.options[CONF_ALARM_CODE_HASH])
    assert verify_alarm_code(CODE, entry.options[CONF_ALARM_CODE_HASH])
    assert entry.options[CONF_ALARM_CODE_ARM_REQUIRED] is True


@pytest.mark.usefixtures("mock_setup_entry")
async def test_options_keep_a_pin_changed_while_hashing(hass: HomeAssistant) -> None:
    """A door lock PIN written during hashing must not be overwritten."""
    entry = _entry(hass, {CONF_DEVICE_PINS: {"lock-1": "1111"}})
    form = await _open_step(hass, entry)
    real_hash = hash_alarm_code

    def hash_while_pin_changes(code: str) -> str:
        # The test harness runs executor jobs inline on the event loop thread,
        # so the entry can be updated here, in the middle of the hashing step.
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_DEVICE_PINS: {"lock-1": "2222"}}
        )
        return real_hash(code)

    with patch(
        "custom_components.hcu_integration.config_flow.hash_alarm_code",
        side_effect=hash_while_pin_changes,
    ):
        res = await hass.config_entries.options.async_configure(
            form["flow_id"],
            user_input={
                CONF_ALARM_CODE: CODE,
                CONF_ALARM_CODE_CONFIRM: CODE,
                CONF_ALARM_CODE_ARM_REQUIRED: False,
            },
        )
    assert res["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_DEVICE_PINS] == {"lock-1": "2222"}
    assert verify_alarm_code(CODE, entry.options[CONF_ALARM_CODE_HASH])


@pytest.mark.usefixtures("mock_setup_entry")
@pytest.mark.parametrize(
    ("user_input", "field", "error"),
    [
        (
            {CONF_ALARM_CODE: "12", CONF_ALARM_CODE_CONFIRM: "12"},
            CONF_ALARM_CODE,
            "alarm_code_invalid_format",
        ),
        (
            {CONF_ALARM_CODE: "12ab", CONF_ALARM_CODE_CONFIRM: "12ab"},
            CONF_ALARM_CODE,
            "alarm_code_invalid_format",
        ),
        (
            {CONF_ALARM_CODE: "1234", CONF_ALARM_CODE_CONFIRM: "1243"},
            CONF_ALARM_CODE_CONFIRM,
            "alarm_code_mismatch",
        ),
        ({CONF_ALARM_CODE: "1234"}, CONF_ALARM_CODE_CONFIRM, "alarm_code_mismatch"),
        ({}, CONF_ALARM_CODE, "alarm_code_required"),
    ],
)
async def test_options_rejects_bad_input(
    hass: HomeAssistant, user_input: dict, field: str, error: str
) -> None:
    entry = _entry(hass, {})
    form = await _open_step(hass, entry)
    res = await hass.config_entries.options.async_configure(
        form["flow_id"],
        user_input={CONF_ALARM_CODE_ARM_REQUIRED: False, **user_input},
    )
    assert res["type"] is FlowResultType.FORM
    assert res["errors"] == {field: error}
    assert CONF_ALARM_CODE_HASH not in entry.options


@pytest.mark.usefixtures("mock_setup_entry")
async def test_options_empty_code_keeps_it_and_remove_drops_it(
    hass: HomeAssistant, code_hash
) -> None:
    entry = _entry(hass, {CONF_ALARM_CODE_HASH: code_hash})
    form = await _open_step(hass, entry)
    assert CONF_ALARM_CODE_REMOVE in form["data_schema"].schema
    res = await hass.config_entries.options.async_configure(
        form["flow_id"],
        user_input={CONF_ALARM_CODE_ARM_REQUIRED: True, CONF_ALARM_CODE_REMOVE: False},
    )
    assert res["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_ALARM_CODE_HASH] == code_hash
    assert entry.options[CONF_ALARM_CODE_ARM_REQUIRED] is True

    form = await _open_step(hass, entry)
    res = await hass.config_entries.options.async_configure(
        form["flow_id"],
        user_input={CONF_ALARM_CODE_ARM_REQUIRED: True, CONF_ALARM_CODE_REMOVE: True},
    )
    assert res["type"] is FlowResultType.CREATE_ENTRY
    assert CONF_ALARM_CODE_HASH not in entry.options
    assert CONF_ALARM_CODE_ARM_REQUIRED not in entry.options


# ---------------------------------------------------------------------------
# Reload
# ---------------------------------------------------------------------------


async def test_code_change_needs_no_reload(hass: HomeAssistant, code_hash) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_HOST: "192.0.2.10"},
        options={CONF_ALARM_CODE_HASH: code_hash, CONF_ALARM_CODE_ARM_REQUIRED: True},
    )
    entry.add_to_hass(hass)
    entry.mock_state(hass, ConfigEntryState.LOADED)
    coordinator = MagicMock()
    coordinator.client.disconnect = AsyncMock()
    coordinator._previous_data = {CONF_HOST: "192.0.2.10"}
    coordinator._previous_options = {}
    entry.runtime_data = coordinator

    with patch.object(hass.config_entries, "async_reload", AsyncMock()) as reload:
        await async_reload_entry(hass, entry)
    reload.assert_not_called()


# ---------------------------------------------------------------------------
# Lowering the protection, calls without a code, lockout steps and storage
# ---------------------------------------------------------------------------


def _set_reported_state(panel: Any, state: AlarmControlPanelState) -> None:
    """Make the HCU data report ``state`` (PRESENCE/ABSENCE zone naming)."""
    home = panel._client.state["home"]["functionalHomes"]["SECURITY_AND_ALARM"]
    groups = panel._client.state["groups"]
    home["intrusionAlarmActive"] = state is AlarmControlPanelState.TRIGGERED
    home["activationInProgress"] = state is AlarmControlPanelState.ARMING
    groups["grp-abs"]["active"] = state is AlarmControlPanelState.ARMED_AWAY
    groups["grp-pres"]["active"] = state is AlarmControlPanelState.ARMED_HOME
    assert panel.alarm_state is state


@pytest.mark.parametrize(
    "state",
    [
        AlarmControlPanelState.ARMED_AWAY,
        AlarmControlPanelState.ARMING,
        AlarmControlPanelState.TRIGGERED,
    ],
)
async def test_arm_home_needs_the_code_when_it_lowers_the_protection(
    hass: HomeAssistant, code_hash, state: AlarmControlPanelState
) -> None:
    """Armed away -> armed home turns the interior zone off: like a disarm."""
    panel, client = _panel_with_code(hass, code_hash, arm_required=False)
    _set_reported_state(panel, state)
    events: list[Event] = []
    hass.bus.async_listen(EVENT_ALARM_CODE_INVALID, events.append)

    with pytest.raises(ServiceValidationError) as err:
        await panel.async_alarm_arm_home()
    assert err.value.translation_key == "alarm_code_missing"
    with pytest.raises(ServiceValidationError) as err:
        await panel.async_alarm_arm_home("0000")
    assert err.value.translation_key == "alarm_code_invalid"
    client.async_set_zones_activation.assert_not_awaited()
    await hass.async_block_till_done()
    assert [event.data["action"] for event in events] == ["arm"]

    await panel.async_alarm_arm_home(CODE)
    client.async_set_zones_activation.assert_awaited_once()


@pytest.mark.parametrize(
    "state",
    [AlarmControlPanelState.DISARMED, AlarmControlPanelState.ARMED_HOME],
)
async def test_arm_home_stays_free_when_nothing_is_lowered(
    hass: HomeAssistant, code_hash, state: AlarmControlPanelState
) -> None:
    panel, client = _panel_with_code(hass, code_hash, arm_required=False)
    _set_reported_state(panel, state)
    await panel.async_alarm_arm_home()
    client.async_set_zones_activation.assert_awaited_once()


async def test_arm_home_right_after_arm_away_needs_the_code(
    hass: HomeAssistant, code_hash
) -> None:
    """The pending (optimistic) state counts before the HCU confirms it."""
    panel, client = _panel_with_code(hass, code_hash, arm_required=False)
    await panel.async_alarm_arm_away()
    with pytest.raises(ServiceValidationError):
        await panel.async_alarm_arm_home()
    client.async_set_zones_activation.assert_awaited_once()


async def test_arm_away_stays_free(hass: HomeAssistant, code_hash) -> None:
    panel, client = _panel_with_code(hass, code_hash, arm_required=False)
    _set_reported_state(panel, AlarmControlPanelState.ARMED_HOME)
    await panel.async_alarm_arm_away()
    client.async_set_zones_activation.assert_awaited_once()


async def test_call_without_a_code_is_refused_but_not_counted(
    hass: HomeAssistant, code_hash
) -> None:
    """A card or automation that sends no code cannot lock everybody out."""
    panel, client = _panel_with_code(hass, code_hash)
    events: list[Event] = []
    hass.bus.async_listen(EVENT_ALARM_CODE_INVALID, events.append)

    for missing in (None, "") * ALARM_CODE_MAX_ATTEMPTS:
        with pytest.raises(ServiceValidationError) as err:
            await panel.async_alarm_disarm(missing)
        assert err.value.translation_key == "alarm_code_missing"
    await hass.async_block_till_done()
    assert events == []
    client.async_set_zones_activation.assert_not_awaited()

    await panel.async_alarm_disarm(CODE)
    client.async_set_zones_activation.assert_awaited_once()


async def _wrong_codes(panel: Any, count: int = ALARM_CODE_MAX_ATTEMPTS) -> None:
    for _ in range(count):
        with pytest.raises(ServiceValidationError) as err:
            await panel.async_alarm_disarm("0000")
        assert err.value.translation_key == "alarm_code_invalid"


async def test_each_further_lockout_lasts_longer(
    hass: HomeAssistant, code_hash
) -> None:
    panel, client = _panel_with_code(hass, code_hash)
    now = 1_000_000.0
    # One round more than there are steps: the last step repeats.
    for seconds in (*ALARM_CODE_LOCKOUT_STEPS, ALARM_CODE_LOCKOUT_STEPS[-1]):
        with patch(CLOCK, return_value=now):
            await _wrong_codes(panel)
        with (
            patch(CLOCK, return_value=now + seconds - 1),
            pytest.raises(ServiceValidationError) as err,
        ):
            await panel.async_alarm_disarm(CODE)
        assert err.value.translation_key == "alarm_code_locked"
        now += seconds + 1
    client.async_set_zones_activation.assert_not_awaited()

    # The right code ends the escalation: the next lockout is the first step.
    with patch(CLOCK, return_value=now):
        await panel.async_alarm_disarm(CODE)
        await _wrong_codes(panel)
    with patch(CLOCK, return_value=now + ALARM_CODE_LOCKOUT_STEPS[0] + 1):
        await panel.async_alarm_disarm(CODE)
    assert client.async_set_zones_activation.await_count == 2


async def test_old_wrong_codes_are_forgotten(hass: HomeAssistant, code_hash) -> None:
    panel, _ = _panel_with_code(hass, code_hash)
    now = 1_000_000.0
    with patch(CLOCK, return_value=now):
        await _wrong_codes(panel, ALARM_CODE_MAX_ATTEMPTS - 1)
    now += ALARM_CODE_ATTEMPTS_RESET_SECONDS + 1
    with patch(CLOCK, return_value=now):
        # Not the fifth wrong code in a row, so no lockout.
        await _wrong_codes(panel, ALARM_CODE_MAX_ATTEMPTS - 1)
        assert panel._lockout_remaining() == 0
        await _wrong_codes(panel, 1)
        assert panel._lockout_remaining() == ALARM_CODE_LOCKOUT_STEPS[0]

    # A day without a wrong code: the lockout length starts over.
    now += ALARM_CODE_LOCKOUT_RESET_SECONDS + 1
    with patch(CLOCK, return_value=now):
        await _wrong_codes(panel)
        assert panel._lockout_remaining() == ALARM_CODE_LOCKOUT_STEPS[0]


async def test_clock_set_back_cannot_stretch_a_lockout(
    hass: HomeAssistant, code_hash
) -> None:
    panel, _ = _panel_with_code(hass, code_hash)
    now = 1_000_000.0
    with patch(CLOCK, return_value=now):
        await _wrong_codes(panel)
    with patch(CLOCK, return_value=now - 10 * ALARM_CODE_LOCKOUT_STEPS[-1]):
        assert panel._lockout_remaining() == ALARM_CODE_LOCKOUT_STEPS[-1]


async def _added_panel(hass: HomeAssistant, code_hash: str) -> tuple[Any, MagicMock]:
    """A panel that went through async_added_to_hass, so it uses the store."""
    panel, client = _panel_with_code(hass, code_hash)
    entry = panel.coordinator.config_entry
    entry.entry_id = "entry-1"
    entry.add_update_listener = MagicMock(return_value=lambda: None)
    await panel.async_added_to_hass()
    return panel, client


async def test_lockout_survives_a_reload(
    hass: HomeAssistant, code_hash, hass_storage: dict[str, Any]
) -> None:
    """A new entity (reload or restart) continues with the stored counters."""
    now = 1_000_000.0
    panel, _ = await _added_panel(hass, code_hash)
    with patch(CLOCK, return_value=now):
        await _wrong_codes(panel)
    stored = hass_storage["hcu_integration.alarm_code.entry-1"]["data"]
    assert stored["code_id"] == code_fingerprint(code_hash)
    assert code_hash not in str(stored)
    assert CODE not in str({k: v for k, v in stored.items() if k != "code_id"})

    panel, client = await _added_panel(hass, code_hash)
    with (
        patch(CLOCK, return_value=now + ALARM_CODE_LOCKOUT_STEPS[0] - 1),
        pytest.raises(ServiceValidationError) as err,
    ):
        await panel.async_alarm_disarm(CODE)
    assert err.value.translation_key == "alarm_code_locked"

    # The second lockout after the reload is the second step.
    now += ALARM_CODE_LOCKOUT_STEPS[0] + 1
    with patch(CLOCK, return_value=now):
        await _wrong_codes(panel)
        assert panel._lockout_remaining() == ALARM_CODE_LOCKOUT_STEPS[1]
    client.async_set_zones_activation.assert_not_awaited()


async def test_stored_counters_of_another_code_are_ignored(
    hass: HomeAssistant, code_hash, hass_storage: dict[str, Any]
) -> None:
    now = 1_000_000.0
    panel, _ = await _added_panel(hass, code_hash)
    with patch(CLOCK, return_value=now):
        await _wrong_codes(panel)

    new_code = "8642"
    panel, client = await _added_panel(hass, hash_alarm_code(new_code))
    with patch(CLOCK, return_value=now + 1):
        await panel.async_alarm_disarm(new_code)
    client.async_set_zones_activation.assert_awaited_once()


@pytest.mark.parametrize(
    "data",
    [None, [], {"code_id": "x"}, {"failed": "many", "level": 0}],
)
async def test_broken_stored_counters_are_ignored(
    hass: HomeAssistant, code_hash, hass_storage: dict[str, Any], data: Any
) -> None:
    if isinstance(data, dict):
        data = {"code_id": code_fingerprint(code_hash), **data}
    hass_storage["hcu_integration.alarm_code.entry-1"] = {
        "version": 1,
        "minor_version": 1,
        "key": "hcu_integration.alarm_code.entry-1",
        "data": data,
    }
    panel, client = await _added_panel(hass, code_hash)
    await panel.async_alarm_disarm(CODE)
    client.async_set_zones_activation.assert_awaited_once()


async def test_removing_the_entry_deletes_the_stored_counters(
    hass: HomeAssistant, code_hash, hass_storage: dict[str, Any]
) -> None:
    panel, _ = await _added_panel(hass, code_hash)
    await _wrong_codes(panel, 1)
    assert "hcu_integration.alarm_code.entry-1" in hass_storage
    await async_remove_entry(hass, panel.coordinator.config_entry)
    assert "hcu_integration.alarm_code.entry-1" not in hass_storage
