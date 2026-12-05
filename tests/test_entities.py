"""Tests for the entities."""

from __future__ import annotations

from unittest.mock import MagicMock

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from homeassistant.components.number import ATTR_VALUE, SERVICE_SET_VALUE
from homeassistant.components.select import ATTR_OPTION, SERVICE_SELECT_OPTION
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er

from custom_components.energie_impuls.api import (
    EnergieImpulsAuthError,
    EnergieImpulsConnectionError,
)

from .conftest import WALLBOX, WALLBOX_ID

CHARGE_MODE = "select.energie_impuls_wallbox_charge_mode"
AUTOMATIC_MODE = "select.energie_impuls_wallbox_automatic_mode"
AUTOMATION = "switch.energie_impuls_wallbox_automation_active"
LOCK = "switch.energie_impuls_wallbox_lock"
SURPLUS = "switch.energie_impuls_wallbox_surplus_charging"
HYBRID_CURRENT = "number.energie_impuls_wallbox_hybrid_charging_current"


@pytest.mark.usefixtures("init_integration")
async def test_sensors(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """Test the sensor values."""
    expected = {
        "sensor.energie_impuls_pv_power": "3.2",
        "sensor.energie_impuls_grid_export": "0.5",
        "sensor.energie_impuls_battery_charging": "0.0",
        "sensor.energie_impuls_household": "1.1",
        "sensor.energie_impuls_battery_state_of_charge": "87.0",
        "sensor.energie_impuls_solar_production_today": "12.3",
        "sensor.energie_impuls_battery_charge_today": "4.5",
        "sensor.energie_impuls_battery_discharge_today": "2.1",
        "sensor.energie_impuls_solar_production_yesterday": "12.3",
        "sensor.energie_impuls_wallbox_status": "Fahrzeug lädt",
        "sensor.energie_impuls_wallbox_charging_power": "7.4",
    }
    for entity_id, state in expected.items():
        assert hass.states.get(entity_id).state == state, entity_id

    for entity_id in (
        "sensor.energie_impuls_wallbox_status_short",
        "sensor.energie_impuls_wallbox_status_code",
    ):
        entry = entity_registry.async_get(entity_id)
        assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION


async def test_disabled_sensors(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test the sensors that are disabled by default."""
    for key in ("status_short", "status_code"):
        entity_registry.async_get_or_create(
            "sensor",
            "energie_impuls",
            f"wallbox_{WALLBOX_ID}_{key}",
            suggested_object_id=f"energie_impuls_wallbox_{key}",
            disabled_by=None,
        )
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.energie_impuls_wallbox_status_short").state == "lädt"
    assert hass.states.get("sensor.energie_impuls_wallbox_status_code").state == "3"


async def test_missing_values(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_client: MagicMock
) -> None:
    """Test missing or broken values."""
    mock_client.async_get_flow.return_value = {"flow": {"pv": "n/a"}, "state": None}
    mock_client.async_get_wallboxes.return_value = [
        {"id": 42, "_state": {}, "_set_point": None}
    ]
    mock_client.async_get_daily_totals.return_value = {}
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.energie_impuls_pv_power").state == "0.0"
    assert hass.states.get("sensor.energie_impuls_battery_state_of_charge").state == STATE_UNKNOWN
    assert hass.states.get("sensor.energie_impuls_wallbox_status").state == STATE_UNKNOWN
    assert hass.states.get("sensor.energie_impuls_solar_production_today").state == "0.0"
    assert hass.states.get(CHARGE_MODE).state == STATE_UNKNOWN
    assert hass.states.get(HYBRID_CURRENT).state == "0.0"


@pytest.mark.usefixtures("init_integration")
async def test_unavailable(
    hass: HomeAssistant, mock_client: MagicMock, freezer: FrozenDateTimeFactory
) -> None:
    """Test entities become unavailable when the cloud fails."""
    mock_client.async_get_flow.side_effect = EnergieImpulsConnectionError("down")
    mock_client.async_get_wallboxes.side_effect = EnergieImpulsConnectionError("down")
    freezer.tick(60)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.energie_impuls_pv_power").state == STATE_UNAVAILABLE
    assert hass.states.get(CHARGE_MODE).state == STATE_UNAVAILABLE


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    ("setpoint", "option"),
    [
        ({"locked": True, "surplus_charging": True}, "locked"),
        ({"locked": False, "surplus_charging": False}, "immediate"),
        ({"locked": False, "surplus_charging": True, "hybrid_charging_current": 8}, "hybrid"),
        ({"locked": False, "surplus_charging": True, "hybrid_charging_current": 0}, "surplus"),
    ],
)
async def test_charge_mode_state(
    hass: HomeAssistant,
    mock_client: MagicMock,
    freezer: FrozenDateTimeFactory,
    setpoint: dict[str, object],
    option: str,
) -> None:
    """Test the charge mode is derived from the setpoint."""
    mock_client.async_get_wallboxes.return_value = [{**WALLBOX, "_set_point": setpoint}]
    freezer.tick(60)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(CHARGE_MODE).state == option


@pytest.mark.usefixtures("init_integration")
async def test_manual_controls_disable_automation(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    """Test manual changes are sent and disable the automation."""
    await hass.services.async_call(
        "select",
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: AUTOMATIC_MODE, ATTR_OPTION: "surplus"},
        blocking=True,
    )
    assert hass.states.get(AUTOMATION).state == STATE_ON
    assert hass.states.get(AUTOMATIC_MODE).state == "surplus"

    calls = [
        ("select", SERVICE_SELECT_OPTION, CHARGE_MODE, {ATTR_OPTION: "locked"}, {"locked": True}),
        ("switch", SERVICE_TURN_ON, LOCK, {}, {"locked": True}),
        ("switch", SERVICE_TURN_OFF, LOCK, {}, {"locked": False}),
        ("switch", SERVICE_TURN_OFF, SURPLUS, {}, {"surplus_charging": False}),
        ("number", SERVICE_SET_VALUE, HYBRID_CURRENT, {ATTR_VALUE: 10}, {"hybrid_charging_current": 10}),
        ("number", SERVICE_SET_VALUE, HYBRID_CURRENT, {ATTR_VALUE: 0}, {"hybrid_charging_current": None}),
    ]
    for domain, service, entity_id, data, payload in calls:
        await hass.services.async_call(
            domain, service, {ATTR_ENTITY_ID: entity_id, **data}, blocking=True
        )
        mock_client.async_set_wallbox_setpoint.assert_called_with(WALLBOX_ID, payload)
        assert hass.states.get(AUTOMATION).state == STATE_OFF

    assert hass.states.get(LOCK).state == STATE_OFF
    assert hass.states.get(SURPLUS).state == STATE_OFF
    assert hass.states.get(HYBRID_CURRENT).state == "0.0"


@pytest.mark.usefixtures("init_integration")
async def test_invalid_hybrid_current(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """Test currents between 1 and 5 A are refused."""
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            "number",
            SERVICE_SET_VALUE,
            {ATTR_ENTITY_ID: HYBRID_CURRENT, ATTR_VALUE: 3},
            blocking=True,
        )
    assert err.value.translation_key == "invalid_hybrid_current"
    mock_client.async_set_wallbox_setpoint.assert_not_called()


@pytest.mark.usefixtures("init_integration")
async def test_action_errors(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """Test errors of actions are raised as translated exceptions."""
    mock_client.async_set_wallbox_setpoint.side_effect = EnergieImpulsConnectionError("down")
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            "switch", SERVICE_TURN_ON, {ATTR_ENTITY_ID: LOCK}, blocking=True
        )
    assert err.value.translation_key == "communication_error"

    mock_client.async_set_wallbox_setpoint.side_effect = EnergieImpulsAuthError("denied")
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            "switch", SERVICE_TURN_ON, {ATTR_ENTITY_ID: LOCK}, blocking=True
        )
    assert err.value.translation_key == "auth_failed"
    await hass.async_block_till_done()
    assert any(
        flow["context"]["source"] == "reauth"
        for flow in hass.config_entries.flow.async_progress()
    )
