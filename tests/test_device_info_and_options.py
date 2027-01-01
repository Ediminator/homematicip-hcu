"""Device info links when data is missing."""

from __future__ import annotations

from unittest.mock import MagicMock

from custom_components.hcu_integration.binary_sensor import HcuSecurityAlarmBinarySensor
from custom_components.hcu_integration.const import DOMAIN
from custom_components.hcu_integration.entity import _resolve_via_device_info


def test_home_entity_device_info_links_to_hcu(
    mock_coordinator: MagicMock, mock_hcu_client: MagicMock
) -> None:
    sensor = HcuSecurityAlarmBinarySensor(
        mock_coordinator, mock_hcu_client, "safetyAlarmActive", "safety_alarm"
    )

    assert sensor.device_info == {"identifiers": {(DOMAIN, "test-hcu-device-id")}}


def test_home_entity_device_info_without_hcu_id(
    mock_coordinator: MagicMock, mock_hcu_client: MagicMock
) -> None:
    """No device link instead of an identifier containing None."""
    mock_hcu_client.hcu_device_id = None
    sensor = HcuSecurityAlarmBinarySensor(
        mock_coordinator, mock_hcu_client, "safetyAlarmActive", "safety_alarm"
    )

    assert sensor.device_info is None


def test_via_device_info_without_hcu_id(mock_coordinator: MagicMock) -> None:
    mock_coordinator.hcu_device_entry_id = None
    mock_coordinator.hass = None

    assert _resolve_via_device_info(mock_coordinator, None) == {}
