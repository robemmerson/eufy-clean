"""Unit tests for the DockNumberEntity number entity."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.robovac_mqtt.const import DOMAIN, DPS_MAP
from custom_components.robovac_mqtt.coordinator import EufyCleanCoordinator
from custom_components.robovac_mqtt.models import VacuumState
from custom_components.robovac_mqtt.number import (
    DockNumberEntity,
    _get_wash_freq_value,
    _set_wash_freq_value,
    async_setup_entry,
)

# pylint: disable=redefined-outer-name


@pytest.fixture
def mock_coordinator() -> MagicMock:
    """Mock the coordinator."""
    coordinator = MagicMock(spec=EufyCleanCoordinator)
    coordinator.device_id = "TEST123"
    coordinator.device_name = "Test Vacuum"
    coordinator.api_type = "novel"
    coordinator.data = VacuumState()
    coordinator.async_send_command = AsyncMock()
    coordinator.build_device_command = MagicMock(return_value={DPS_MAP["GO_HOME"]: "cmd"})
    coordinator.device_info = {}
    coordinator.last_update_success = True
    return coordinator


def _make_entity(mock_coordinator) -> DockNumberEntity:
    """Create a DockNumberEntity for wash frequency value."""
    entity = DockNumberEntity(
        mock_coordinator,
        "wash_frequency_value",
        "Wash Frequency Value (Time)",
        15,
        25,
        1,
        _get_wash_freq_value,
        _set_wash_freq_value,
        icon="mdi:clock-time-four-outline",
    )
    return entity


async def test_dock_number_native_value(hass: HomeAssistant, mock_coordinator):
    """native_value reads from dock_auto_cfg via getter."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)

    mock_coordinator.data.dock_auto_cfg = {
        "wash": {"wash_freq": {"time_or_area": {"value": 20}}}
    }

    entity = _make_entity(mock_coordinator)
    entity.hass = hass

    assert entity.native_value == 20


async def test_dock_number_native_value_empty_cfg(
    hass: HomeAssistant, mock_coordinator
):
    """native_value returns None when dock_auto_cfg is empty."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)

    mock_coordinator.data.dock_auto_cfg = {}

    entity = _make_entity(mock_coordinator)
    entity.hass = hass

    assert entity.native_value is None


async def test_dock_number_unavailable_no_cfg(hass: HomeAssistant, mock_coordinator):
    """Entity is unavailable when dock_auto_cfg is empty."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)

    mock_coordinator.data.dock_auto_cfg = {}

    entity = _make_entity(mock_coordinator)
    entity.hass = hass
    entity.platform = AsyncMock()
    entity.platform.platform = Platform.NUMBER

    assert entity.available is False


async def test_dock_number_available_with_cfg(hass: HomeAssistant, mock_coordinator):
    """Entity is available when dock_auto_cfg has data."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)

    mock_coordinator.data.dock_auto_cfg = {
        "wash": {"wash_freq": {"time_or_area": {"value": 20}}}
    }

    entity = _make_entity(mock_coordinator)
    entity.hass = hass
    entity.platform = AsyncMock()
    entity.platform.platform = Platform.NUMBER

    assert entity.available is True


@pytest.mark.asyncio
async def test_dock_number_set_value_deepcopy(hass: HomeAssistant, mock_coordinator):
    """async_set_native_value does not mutate coordinator.data.dock_auto_cfg."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)

    mock_coordinator.data.dock_auto_cfg = {
        "wash": {"wash_freq": {"time_or_area": {"value": 20}}}
    }

    entity = _make_entity(mock_coordinator)
    entity.hass = hass

    await entity.async_set_native_value(22)

    # Original cfg must be unchanged
    original_value = mock_coordinator.data.dock_auto_cfg["wash"]["wash_freq"][
        "time_or_area"
    ]["value"]
    assert original_value == 20


async def _dock_numbers(dock_auto_cfg: dict) -> dict:
    """Set up the number platform for one novel dock; numbers by id suffix."""
    coordinator = MagicMock(spec=EufyCleanCoordinator)
    coordinator.device_id = "dev"
    coordinator.device_name = "Vac"
    coordinator.api_type = "novel"
    coordinator.data = VacuumState(dock_auto_cfg=dock_auto_cfg)
    coordinator.build_device_command = MagicMock(return_value={"cmd": "val"})
    coordinator.async_send_command = AsyncMock()
    coordinator.device_info = {}
    coordinator.last_update_success = True

    hass = MagicMock()
    config_entry = MagicMock()
    config_entry.entry_id = "entry"
    hass.data = {DOMAIN: {"entry": {"coordinators": [coordinator]}}}

    added_entities: list = []
    await async_setup_entry(hass, config_entry, added_entities.extend)
    return {e.unique_id.removeprefix("dev_"): e for e in added_entities}


def _sent_cfg(entity) -> dict:
    """The auto config the entity's last change sent."""
    return entity.coordinator.build_device_command.call_args.kwargs["cfg"]


async def test_area_based_dock_numbers():
    """#208: an S1 Pro dock washes and empties by area (m²), so the area numbers
    are offered and the minutes number is not."""
    numbers = await _dock_numbers(
        {
            "wash": {"wash_freq": {"mode": "ByArea", "time_or_area": {"value": 35}}},
            "collectdust": {"cfg": "ONCE", "mode": "BY_AREA", "area": 35},
        }
    )
    wash_area = numbers["wash_frequency_area"]
    auto_empty_area = numbers["auto_empty_area"]
    assert not numbers["wash_frequency_value"].available

    for entity in (wash_area, auto_empty_area):
        assert entity.available
        assert entity.native_value == 35
        assert (entity.native_min_value, entity.native_max_value) == (15, 85)
        assert entity.native_step == 10
        assert entity.native_unit_of_measurement == "m²"

    await wash_area.async_set_native_value(45)
    assert _sent_cfg(wash_area)["wash"]["wash_freq"]["time_or_area"] == {"value": 45}

    await auto_empty_area.async_set_native_value(55)
    assert _sent_cfg(auto_empty_area)["collectdust"]["area"] == 55


async def test_time_based_dock_numbers():
    """A dock that washes by time keeps only the minutes number."""
    numbers = await _dock_numbers(
        {
            "wash": {"wash_freq": {"mode": "ByTime", "time_or_area": {"value": 20}}},
            "collectdust_v2": {"sw": {"value": True}},
        }
    )
    assert numbers["wash_frequency_value"].available
    assert numbers["wash_frequency_value"].native_value == 20
    assert not numbers["wash_frequency_area"].available
    assert not numbers["auto_empty_area"].available


async def test_dock_number_change_shows_once_sent():
    """A dock number change shows as soon as it is sent; a failed send keeps
    what the dock reported."""
    numbers = await _dock_numbers({"collectdust": {"cfg": "ONCE", "area": 35}})
    auto_empty_area = numbers["auto_empty_area"]
    coordinator = auto_empty_area.coordinator

    await auto_empty_area.async_set_native_value(55)
    coordinator.set_dock_auto_cfg.assert_called_once_with(_sent_cfg(auto_empty_area))

    coordinator.async_send_command.side_effect = HomeAssistantError("offline")
    with pytest.raises(HomeAssistantError):
        await auto_empty_area.async_set_native_value(65)
    coordinator.set_dock_auto_cfg.assert_called_once()


@pytest.mark.asyncio
async def test_dock_number_set_value_sends_command(
    hass: HomeAssistant, mock_coordinator
):
    """async_set_native_value sends the right command via coordinator."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)

    mock_coordinator.data.dock_auto_cfg = {
        "wash": {"wash_freq": {"time_or_area": {"value": 20}}}
    }

    entity = _make_entity(mock_coordinator)
    entity.hass = hass

    await entity.async_set_native_value(18)

    mock_coordinator.build_device_command.assert_called_once()
    mock_coordinator.async_send_command.assert_called_once()
    call_args = mock_coordinator.async_send_command.call_args[0][0]
    assert DPS_MAP["GO_HOME"] in call_args
