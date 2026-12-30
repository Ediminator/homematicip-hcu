"""Tests for setup and options form field help texts."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_TEMPERATURE, CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
import voluptuous as vol

from custom_components.hcu_integration.config_flow import HcuConfigFlow
from custom_components.hcu_integration.const import (
    ATTR_END_TIME,
    AUTH_TYPE_APP,
    AUTH_TYPE_DUAL,
    AUTH_TYPE_PLUGIN,
    CONF_ALARM_CODE_HASH,
    CONF_APP_TOKEN,
    CONF_AUTH_TYPE,
    CONF_COMFORT_TEMPERATURE,
    CONF_PLUGIN_TOKEN,
    DOMAIN,
    HA_DEVICE_TYPE_FEATURES,
    HA_MAINTENANCE_FEATURE_KEYS,
    SUBENTRY_TYPE_BRIDGE_DEVICE,
)
from custom_components.hcu_integration.ha_entity_bridge import (
    _ALLOWED_CLIMATE_OPERATION_MODES,
    _ALLOWED_PRESENCE_MODES,
    _ALLOWED_SHUTTER_DIRECTIONS,
)

pytestmark = pytest.mark.usefixtures("mock_async_zeroconf")

INTEGRATION_DIR = (
    Path(__file__).resolve().parent.parent / "custom_components" / "hcu_integration"
)

TRANSLATION_FILES = (
    INTEGRATION_DIR / "strings.json",
    INTEGRATION_DIR / "translations" / "en.json",
    INTEGRATION_DIR / "translations" / "de.json",
)

# Existing non-bridge German help texts that use informal address; exempt from
# the German address rule so every other help text is still checked strictly.
LEGACY_GERMAN_ADDRESS_EXEMPTIONS: frozenset[tuple[str, str, str]] = frozenset(
    {
        ("config", "app_auth_init", "sgtin"),
        ("config", "reconfigure_app_auth_init", "sgtin"),
        ("options", "global_settings", "auto_reload_on_device_change"),
        ("options", "global_settings", "disabled_groups"),
        ("options", "developer_settings", "advanced_debugging"),
    }
)

# Keys stored under step.data that are read as display snippets by config_flow.py
# for description placeholders rather than rendered as form fields.
LABEL_ONLY: dict[str, set[str]] = {
    "reconfigure_auth_type_selection": {
        "status_connected",
        "status_not_connected",
        "status_not_configured",
    },
    "connection_status": {
        "status_connected",
        "status_not_connected",
        "status_not_configured",
        "mode_app",
        "mode_plugin",
        "mode_dual",
    },
}

STYLE_FORBIDDEN_RE = re.compile(r"—| - | – |[{}]|\*\*|`")
GERMAN_ADDRESS_RE = re.compile(r"\b(du|dir|dich|dein\w*|Sie|Ihnen|Ihr\w*)\b")


def _load_json(path: Path) -> dict[str, Any]:
    """Load and parse a JSON translation file."""
    return json.loads(path.read_text(encoding="utf-8"))


def _expected_help_fields(step_id: str, step_data: dict[str, Any]) -> set[str]:
    """Return the form field keys expected to have help texts for a step."""
    data_keys = set(step_data.get("data", {}))
    expected = data_keys - LABEL_ONLY.get(step_id, set())
    return {k for k in expected if not k.startswith("device_type_option_")}


def _bridge_strings(path: Path) -> dict[str, Any]:
    """Return the translations of the virtual HCU device subentry."""
    return _load_json(path)["config_subentries"][SUBENTRY_TYPE_BRIDGE_DEVICE]


def _iter_forms(data: dict[str, Any]) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """Yield (section, step, texts) of all forms, including collapsible sections."""
    for section in ("config", "options"):
        for step_id, step_data in data[section]["step"].items():
            yield section, step_id, step_data
    for subentry_type, subentry_data in data["config_subentries"].items():
        for step_id, step_data in subentry_data["step"].items():
            yield subentry_type, step_id, step_data
            for name, section_data in step_data.get("sections", {}).items():
                yield subentry_type, f"{step_id}.{name}", section_data


def _bridge_entry(
    hass: HomeAssistant, device_type: str | None = None
) -> MockConfigEntry:
    """Add an entry, optionally with one virtual HCU device."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_HOST: "192.0.2.10", CONF_AUTH_TYPE: AUTH_TYPE_PLUGIN},
        unique_id="hcu-bridge-1",
        subentries_data=[
            {
                "data": {"type": device_type, "features": {}},
                "subentry_type": SUBENTRY_TYPE_BRIDGE_DEVICE,
                "title": f"Device {device_type}",
                "unique_id": "dev-1",
            }
        ]
        if device_type
        else [],
    )
    entry.add_to_hass(hass)
    return entry


def _assert_bridge_form(result: dict[str, Any], step_id: str, device_type: str) -> None:
    """The form shows the fields of the type, each with label and help text."""
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == step_id
    schema = result["data_schema"].schema
    spec = HA_DEVICE_TYPE_FEATURES[device_type]
    fields = {str(key) for key in schema}
    assert fields == {"name", *spec["required"], *spec["optional"], "maintenance"}
    section_fields = {str(key) for key in schema["maintenance"].schema.schema}
    assert section_fields == set(HA_MAINTENANCE_FEATURE_KEYS)

    texts = _bridge_strings(INTEGRATION_DIR / "strings.json")["step"][step_id]
    for shown, step in (
        (fields - {"maintenance"}, texts),
        (section_fields, texts["sections"]["maintenance"]),
    ):
        assert shown <= set(step["data"])
        assert shown <= set(step["data_description"])


async def _reach_step(
    hass: HomeAssistant, step_id: str, host: str = "192.0.2.20"
) -> dict[str, Any]:
    """Drive the real config or options flow to the requested form step."""
    if step_id == "user":
        return await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )

    if step_id == "auth_type_selection":
        res = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        return await hass.config_entries.flow.async_configure(
            res["flow_id"], user_input={CONF_HOST: host}
        )

    if step_id == "auth":
        res = await _reach_step(hass, "auth_type_selection", host=host)
        return await hass.config_entries.flow.async_configure(
            res["flow_id"],
            user_input={"use_app_user": False, "use_plugin_user": True},
        )

    if step_id == "select_oems":
        res = await _reach_step(hass, "auth", host=host)
        mock_client = MagicMock()
        mock_client.is_connected = False
        mock_client.connect = AsyncMock()
        mock_client.disconnect = AsyncMock()
        mock_client.listen = AsyncMock()
        mock_client.get_system_state = AsyncMock()
        mock_client.hcu_device_id = "test-unique-hcu"
        mock_client.state = {"devices": {"d1": {"oem": "Philips Hue"}}}
        with (
            patch.object(
                HcuConfigFlow, "_async_get_auth_token", return_value="token123"
            ),
            patch.object(
                HcuConfigFlow, "_async_confirm_auth_token", return_value="client123"
            ),
            patch(
                "custom_components.hcu_integration.config_flow.HcuApiClient",
                return_value=mock_client,
            ),
        ):
            return await hass.config_entries.flow.async_configure(
                res["flow_id"], user_input={"activation_key": "valid-key"}
            )

    if step_id in (
        "reconfigure",
        "reconfigure_auth_type_selection",
        "reconfigure_token_options",
        "reconfigure_auth",
    ):
        entry = MockConfigEntry(
            domain=DOMAIN,
            data={
                CONF_HOST: "192.0.2.10",
                CONF_AUTH_TYPE: AUTH_TYPE_DUAL,
                CONF_APP_TOKEN: "app-tok",
                CONF_PLUGIN_TOKEN: "plug-tok",
            },
            unique_id="hcu-1",
        )
        entry.add_to_hass(hass)
        res = await entry.start_reconfigure_flow(hass)
        if step_id == "reconfigure":
            return res
        res = await hass.config_entries.flow.async_configure(
            res["flow_id"], user_input={CONF_HOST: "192.0.2.10"}
        )
        if step_id == "reconfigure_auth_type_selection":
            return res
        if step_id == "reconfigure_token_options":
            return await hass.config_entries.flow.async_configure(
                res["flow_id"],
                user_input={"auth_type": AUTH_TYPE_DUAL, "keep_tokens": True},
            )
        return await hass.config_entries.flow.async_configure(
            res["flow_id"],
            user_input={"auth_type": AUTH_TYPE_PLUGIN, "keep_tokens": False},
        )

    if step_id in ("vacation", "connection_status", "alarm_code"):
        options: dict[str, Any] = {CONF_COMFORT_TEMPERATURE: 19.5}
        if step_id == "alarm_code":
            # With a code set the form shows every field, the remove switch too.
            options[CONF_ALARM_CODE_HASH] = "pbkdf2_sha256$1$00$00"
        entry = MockConfigEntry(
            domain=DOMAIN,
            data={CONF_HOST: "192.0.2.10", CONF_AUTH_TYPE: AUTH_TYPE_PLUGIN},
            options=options,
            unique_id="hcu-1",
        )
        entry.add_to_hass(hass)
        entry.mock_state(hass, ConfigEntryState.LOADED)
        mock_client = MagicMock()
        mock_client.disconnect = AsyncMock()
        mock_coord = MagicMock()
        mock_coord.client = mock_client
        entry.runtime_data = mock_coord
        res = await hass.config_entries.options.async_init(entry.entry_id)
        return await hass.config_entries.options.async_configure(
            res["flow_id"], user_input={"next_step_id": step_id}
        )

    raise ValueError(f"Unsupported step_id: {step_id}")


@pytest.mark.parametrize("path", TRANSLATION_FILES, ids=lambda p: p.name)
def test_every_form_field_has_help_text(path: Path) -> None:
    """Every setup and options form field has a non-empty help text."""
    mismatches: list[str] = []
    for section, step_id, step_data in _iter_forms(_load_json(path)):
        expected_fields = _expected_help_fields(step_id, step_data)
        descriptions = step_data.get("data_description", {})
        if set(descriptions) != expected_fields:
            mismatches.append(
                f"{section}.step.{step_id}: "
                f"missing={sorted(expected_fields - set(descriptions))}, "
                f"extra={sorted(set(descriptions) - expected_fields)}"
            )
        for key, text in descriptions.items():
            if not isinstance(text, str) or not text.strip():
                mismatches.append(
                    f"{section}.step.{step_id}.data_description.{key}: empty"
                )
    assert not mismatches, f"{path.name} mismatches:\n" + "\n".join(mismatches)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("section", "step_id"),
    [
        ("config", "user"),
        ("config", "auth_type_selection"),
        ("config", "auth"),
        ("config", "select_oems"),
        ("config", "reconfigure"),
        ("config", "reconfigure_auth_type_selection"),
        ("config", "reconfigure_token_options"),
        ("config", "reconfigure_auth"),
        ("options", "vacation"),
        ("options", "connection_status"),
        ("options", "alarm_code"),
    ],
)
async def test_shown_fields_have_label_and_help_text(
    hass: HomeAssistant, section: str, step_id: str
) -> None:
    """Every field rendered by a real flow step has both data and data_description."""
    result = await _reach_step(hass, step_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == step_id

    fields = {str(key) for key in result["data_schema"].schema}
    step_data = _load_json(INTEGRATION_DIR / "strings.json")[section]["step"][step_id]

    assert fields <= set(step_data.get("data", {}))
    if step_id == "connection_status":
        assert fields == set()
        assert "data_description" not in step_data
    else:
        assert fields == set(step_data.get("data_description", {}))


@pytest.mark.asyncio
async def test_help_texts_match_form_defaults(hass: HomeAssistant) -> None:
    """Help texts accurately reflect schema defaults, ranges, and presets."""
    en_data = _load_json(INTEGRATION_DIR / "translations" / "en.json")
    de_data = _load_json(INTEGRATION_DIR / "translations" / "de.json")

    # 1. Vacation: comfort temperature preset, 5..30 range, 7 days ahead preset
    vacation_res = await _reach_step(hass, "vacation")
    vacation_schema = vacation_res["data_schema"].schema
    temp_key = next(k for k in vacation_schema if str(k) == ATTR_TEMPERATURE)
    end_key = next(k for k in vacation_schema if str(k) == ATTR_END_TIME)

    assert temp_key.default() == 19.5
    range_validators = [
        v
        for v in getattr(vacation_schema[temp_key], "validators", ())
        if isinstance(v, vol.Range)
    ]
    assert len(range_validators) == 1
    assert range_validators[0].min == 5.0
    assert range_validators[0].max == 30.0

    parsed_end = datetime.strptime(end_key.default(), "%Y-%m-%d %H:%M")
    expected_end = datetime.now() + timedelta(days=7)
    assert abs(parsed_end - expected_end) <= timedelta(minutes=2)

    for data, seven_word in ((en_data, "seven"), (de_data, "sieben")):
        vac_desc = data["options"]["step"]["vacation"].get("data_description", {})
        assert ATTR_TEMPERATURE in vac_desc
        assert ATTR_END_TIME in vac_desc
        assert re.search(r"\b5\b", vac_desc[ATTR_TEMPERATURE])
        assert re.search(r"\b30\b", vac_desc[ATTR_TEMPERATURE])
        assert seven_word in vac_desc[ATTR_END_TIME].lower()

    # 2. Auth type selection: both defaults are True
    auth_sel_res = await _reach_step(hass, "auth_type_selection")
    auth_sel_schema = auth_sel_res["data_schema"].schema
    for field in ("use_app_user", "use_plugin_user"):
        key = next(k for k in auth_sel_schema if str(k) == field)
        assert key.default() is True

    # 3. Reconfigure auth type selection: keep_tokens default False, auth_type preselected
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_HOST: "192.0.2.10", CONF_AUTH_TYPE: AUTH_TYPE_APP},
        unique_id="hcu-app-1",
    )
    entry.add_to_hass(hass)
    reconf_res = await entry.start_reconfigure_flow(hass)
    reconf_sel_res = await hass.config_entries.flow.async_configure(
        reconf_res["flow_id"], user_input={CONF_HOST: "192.0.2.10"}
    )
    reconf_sel_schema = reconf_sel_res["data_schema"].schema
    keep_key = next(k for k in reconf_sel_schema if str(k) == "keep_tokens")
    mode_key = next(k for k in reconf_sel_schema if str(k) == "auth_type")
    assert keep_key.default() is False
    assert mode_key.default() == AUTH_TYPE_APP

    # 4. Select OEMs: default is []
    oems_res = await _reach_step(hass, "select_oems", host="192.0.2.21")
    oems_schema = oems_res["data_schema"].schema
    oems_key = next(k for k in oems_schema if str(k) == "disabled_oems")
    assert oems_key.default() == []


def test_english_translation_equals_strings() -> None:
    """Config and options sections in en.json match strings.json."""
    strings_data = _load_json(INTEGRATION_DIR / "strings.json")
    en_data = _load_json(INTEGRATION_DIR / "translations" / "en.json")
    assert en_data["config"] == strings_data["config"]
    assert en_data["options"] == strings_data["options"]
    assert en_data["config_subentries"] == strings_data["config_subentries"]


@pytest.mark.parametrize("path", TRANSLATION_FILES, ids=lambda p: p.name)
def test_device_type_labels_match_device_types(path: Path) -> None:
    """Device type option labels exist only in the type step and match all types."""
    found = {
        (section, step_id): option_keys
        for section, step_id, step_data in _iter_forms(_load_json(path))
        if (
            option_keys := {
                key
                for key in step_data.get("data", {})
                if key.startswith("device_type_option_")
            }
        )
    }
    assert found == {
        (SUBENTRY_TYPE_BRIDGE_DEVICE, "user"): {
            f"device_type_option_{device_type}"
            for device_type in HA_DEVICE_TYPE_FEATURES
        }
    }


@pytest.mark.parametrize("path", TRANSLATION_FILES, ids=lambda p: p.name)
def test_bridge_help_texts_match_device_types(path: Path) -> None:
    """The add and edit forms describe every device type field in the same way."""
    steps = _bridge_strings(path)["step"]
    device, edit = steps["device"], steps["reconfigure"]
    for key in ("data", "data_description", "sections"):
        assert device[key] == edit[key]

    expected = {"name"}
    for spec in HA_DEVICE_TYPE_FEATURES.values():
        expected.update(spec["required"], spec["optional"])
    assert set(device["data_description"]) == expected
    assert set(device["sections"]["maintenance"]["data_description"]) == set(
        HA_MAINTENANCE_FEATURE_KEYS
    )

    threshold = "1,01" if path.name == "de.json" else "1.01"
    assert threshold in device["data_description"]["shutter_level"]


@pytest.mark.parametrize(
    ("lang", "path"),
    [
        ("en", INTEGRATION_DIR / "translations" / "en.json"),
        ("de", INTEGRATION_DIR / "translations" / "de.json"),
    ],
)
def test_all_help_texts_follow_style(lang: str, path: Path) -> None:
    """Every help text follows plain text, punctuation, and German address rules."""
    data = _load_json(path)
    violations: list[str] = []
    checked_keys: set[tuple[str, str, str]] = set()

    for section, step_id, step_data in _iter_forms(data):
        for field, text in step_data.get("data_description", {}).items():
            key = (section, step_id, field)
            checked_keys.add(key)
            if (
                not isinstance(text, str)
                or text != text.strip()
                or not text.endswith(".")
            ):
                violations.append(
                    f"{lang} {section}.{step_id}.{field}: invalid end/whitespace {text!r}"
                )
            if isinstance(text, str) and STYLE_FORBIDDEN_RE.search(text):
                violations.append(
                    f"{lang} {section}.{step_id}.{field}: forbidden token {text!r}"
                )
            if (
                lang == "de"
                and isinstance(text, str)
                and key not in LEGACY_GERMAN_ADDRESS_EXEMPTIONS
                and GERMAN_ADDRESS_RE.search(text)
            ):
                violations.append(
                    f"{lang} {section}.{step_id}.{field}: German address {text!r}"
                )

    assert not violations, "\n".join(violations)
    for required_key in (
        ("config", "user", "host"),
        (SUBENTRY_TYPE_BRIDGE_DEVICE, "user", "device_type"),
        (SUBENTRY_TYPE_BRIDGE_DEVICE, "device", "shutter_level"),
        (SUBENTRY_TYPE_BRIDGE_DEVICE, "reconfigure.maintenance", "unreach"),
    ):
        assert required_key in checked_keys


def test_legacy_german_address_exemptions_are_still_needed() -> None:
    """Each exempted non-bridge German help text still matches the address rule."""
    de_data = _load_json(INTEGRATION_DIR / "translations" / "de.json")
    for section, step_id, field in LEGACY_GERMAN_ADDRESS_EXEMPTIONS:
        text = de_data[section]["step"][step_id]["data_description"][field]
        assert GERMAN_ADDRESS_RE.search(text), (
            f"Exemption no longer needed for {section}.{step_id}.{field}"
        )


@pytest.mark.parametrize("path", TRANSLATION_FILES, ids=lambda p: p.name)
@pytest.mark.parametrize("step_id", ["device", "reconfigure"])
@pytest.mark.parametrize(
    ("field", "allowed_values"),
    [
        ("climate_operation_mode", _ALLOWED_CLIMATE_OPERATION_MODES),
        ("presence_mode", _ALLOWED_PRESENCE_MODES),
        ("shutter_direction", _ALLOWED_SHUTTER_DIRECTIONS),
    ],
)
def test_bridge_enum_help_texts_name_the_allowed_values(
    path: Path, step_id: str, field: str, allowed_values: frozenset[str]
) -> None:
    """Bridge enum help texts list the exact uppercase values accepted by the bridge."""
    descriptions = _bridge_strings(path)["step"][step_id]["data_description"]
    assert field in descriptions
    mentioned = set(re.findall(r"\b[A-Z]{4,}\b", descriptions[field]))
    assert mentioned == allowed_values


@pytest.mark.parametrize("device_type", list(HA_DEVICE_TYPE_FEATURES))
async def test_bridge_add_forms_have_labels_and_help_texts(
    hass: HomeAssistant, device_type: str
) -> None:
    """The type selection is translated and leads to the form of the type."""
    entry = _bridge_entry(hass)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_BRIDGE_DEVICE), context={"source": "user"}
    )
    assert result["step_id"] == "user"
    schema = result["data_schema"].schema
    assert {str(key) for key in schema} == {"device_type"}
    labels = _bridge_strings(INTEGRATION_DIR / "strings.json")["step"]["user"]["data"]
    assert [
        (opt["value"], opt["label"]) for opt in schema["device_type"].config["options"]
    ] == [(t, labels[f"device_type_option_{t}"]) for t in HA_DEVICE_TYPE_FEATURES]

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input={"device_type": device_type}
    )
    _assert_bridge_form(result, "device", device_type)


@pytest.mark.parametrize("device_type", list(HA_DEVICE_TYPE_FEATURES))
async def test_bridge_edit_form_has_labels_and_help_texts(
    hass: HomeAssistant, device_type: str
) -> None:
    """Editing opens the form of the device directly."""
    entry = _bridge_entry(hass, device_type)
    result = await entry.start_subentry_reconfigure_flow(
        hass, next(iter(entry.subentries))
    )
    _assert_bridge_form(result, "reconfigure", device_type)
