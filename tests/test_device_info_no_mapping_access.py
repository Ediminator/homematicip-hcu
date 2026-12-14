"""device_info must be built without dict-style access to DeviceInfo.

Since Home Assistant 2026.11 DeviceInfo is a dataclass. Item access,
item assignment, keys() and ** unpacking are deprecated, and each of them
walks the call stack to report the calling integration. With ~2000
entities that blocked the event loop for over three minutes on every
reload of the integration.
"""

from __future__ import annotations

from collections.abc import Generator
from unittest.mock import MagicMock, patch

from homeassistant.helpers import device_registry as dr
import pytest

from custom_components.hcu_integration.entity import (
    HcuBaseEntity,
    HcuGroupBaseEntity,
)

from .test_siren import _make_siren, _siren_group


@pytest.fixture
def mapping_report() -> Generator[MagicMock]:
    """Patch Home Assistant's report for deprecated DeviceInfo mapping use."""
    if not hasattr(dr, "_report_deprecated_mapping_use"):
        pytest.skip("DeviceInfo is a TypedDict in this Home Assistant release")
    with patch.object(dr, "_report_deprecated_mapping_use") as report:
        yield report


def test_device_entity_device_info(
    mapping_report: MagicMock,
    mock_coordinator: MagicMock,
    mock_hcu_client: MagicMock,
    mock_device_data: dict,
) -> None:
    """A device with serial number, meta group area and via device."""
    mock_coordinator.hcu_device_entry_id = "parent_hcu_reg_id"
    mock_hcu_client.hcu_device_id = "hcu_dev_1"
    channels = mock_device_data.get("functionalChannels") or {}
    device = {
        **mock_device_data,
        "modelType": "HmIP-PSM",
        "functionalChannels": {
            **channels,
            "0": {**channels.get("0", {}), "groups": ["meta-1"]},
        },
    }
    # The entity reads its device from the client's state cache.
    mock_hcu_client.get_device_by_address = MagicMock(return_value=device)
    mock_hcu_client.get_group_by_id = MagicMock(
        side_effect=lambda gid: (
            {"id": "meta-1", "type": "META", "label": "Küche"}
            if gid == "meta-1"
            else None
        )
    )
    entity = HcuBaseEntity(
        coordinator=mock_coordinator,
        client=mock_hcu_client,
        device_data=device,
        channel_index="1",
    )

    info = entity.device_info

    assert info.via_device_id == "parent_hcu_reg_id"
    assert info.serial_number == device["id"]
    assert info.suggested_area == "Küche"
    mapping_report.assert_not_called()


def test_group_entity_device_info(
    mapping_report: MagicMock,
    mock_coordinator: MagicMock,
    mock_hcu_client: MagicMock,
    mock_group_data: dict,
) -> None:
    """A group device with meta group area and via device."""
    mock_coordinator.hcu_device_entry_id = "parent_hcu_reg_id"
    mock_hcu_client.hcu_device_id = "hcu_dev_1"
    group = {**mock_group_data, "metaGroupId": "meta-1"}
    meta = {"id": "meta-1", "type": "META", "label": "Küche"}
    mock_hcu_client.get_group_by_id = MagicMock(
        side_effect=lambda gid: meta if gid == "meta-1" else group
    )
    entity = HcuGroupBaseEntity(mock_coordinator, mock_hcu_client, group)

    info = entity.device_info

    assert info.via_device_id == "parent_hcu_reg_id"
    assert info.suggested_area == "Küche"
    mapping_report.assert_not_called()


def test_alarm_switching_group_device_info(mapping_report: MagicMock) -> None:
    """The indoor siren group keeps its readable device name."""
    siren, _ = _make_siren(_siren_group())

    info = siren.device_info

    assert info.name == "Indoor Sirene"
    mapping_report.assert_not_called()
