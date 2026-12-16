"""Tests for the optional alarm code: hashing, the server-side check, options."""

from __future__ import annotations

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
from homeassistant.core import Event, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hcu_integration import alarm_code, async_reload_entry
from custom_components.hcu_integration.alarm_code import (
    hash_alarm_code,
    is_valid_alarm_code,
    verify_alarm_code,
)
from custom_components.hcu_integration.const import (
    ALARM_CODE_LOCKOUT_SECONDS,
    ALARM_CODE_MAX_ATTEMPTS,
    AUTH_TYPE_PLUGIN,
    CONF_ALARM_CODE,
    CONF_ALARM_CODE_ARM_REQUIRED,
    CONF_ALARM_CODE_CONFIRM,
    CONF_ALARM_CODE_HASH,
    CONF_ALARM_CODE_REMOVE,
    CONF_AUTH_TYPE,
    CONF_DEV,
    DOMAIN,
    EVENT_ALARM_CODE_INVALID,
)

from .test_alarm_control_panel_coverage import _create_panel

pytestmark = pytest.mark.usefixtures("mock_async_zeroconf")

CODE = "4711"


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


def test_hash_never_contains_the_code_and_uses_a_fresh_salt() -> None:
    first = hash_alarm_code(CODE)
    second = hash_alarm_code(CODE)
    assert CODE not in first.split("$", 2)[2]
    assert first.startswith("pbkdf2_sha256$")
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

    for wrong in (None, "0000"):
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
    await panel.async_alarm_arm_home()
    assert client.async_set_zones_activation.await_count == 2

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
    mono = "custom_components.hcu_integration.alarm_control_panel.time.monotonic"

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
    assert CODE not in str(entry.options)
    assert verify_alarm_code(CODE, entry.options[CONF_ALARM_CODE_HASH])
    assert entry.options[CONF_ALARM_CODE_ARM_REQUIRED] is True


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
