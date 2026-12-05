"""Tests for the charging automation."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache,
)

from homeassistant.components.select import ATTR_OPTION, SERVICE_SELECT_OPTION
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
)
from homeassistant.core import HomeAssistant, State

from custom_components.energie_impuls.api import EnergieImpulsConnectionError
from custom_components.energie_impuls.const import (
    CHARGE_MODE_PAYLOADS,
    CONF_AUTO_MIN_PV,
    CONF_AUTO_MINUTES,
    ChargeMode,
)

from .conftest import FLOW, WALLBOX, WALLBOX_ID

AUTOMATIC_MODE = "select.energie_impuls_wallbox_automatic_mode"
AUTOMATION = "switch.energie_impuls_wallbox_automation_active"
LOCK = "switch.energie_impuls_wallbox_lock"


def _flow(pv: float) -> dict[str, object]:
    return {**FLOW, "flow": {**FLOW["flow"], "pv": pv}}


async def _tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory, minutes: int = 1) -> None:
    for _ in range(minutes):
        freezer.tick(timedelta(minutes=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()


async def _select(hass: HomeAssistant, option: str) -> None:
    await hass.services.async_call(
        "select",
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: AUTOMATIC_MODE, ATTR_OPTION: option},
        blocking=True,
    )


def _last_mode(mock_client: MagicMock) -> ChargeMode | None:
    if not mock_client.async_set_wallbox_setpoint.call_args_list:
        return None
    payload = mock_client.async_set_wallbox_setpoint.call_args.args[1]
    return next(mode for mode, value in CHARGE_MODE_PAYLOADS.items() if value == payload)


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    ("option", "mode"), [("immediate", ChargeMode.IMMEDIATE), ("surplus", ChargeMode.SURPLUS)]
)
async def test_fixed_modes(
    hass: HomeAssistant, mock_client: MagicMock, option: str, mode: ChargeMode
) -> None:
    """Test fixed modes are applied once."""
    await _select(hass, option)
    assert _last_mode(mock_client) is mode
    assert hass.states.get(AUTOMATION).state == STATE_ON


@pytest.mark.usefixtures("init_integration")
async def test_manual_mode(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """Test the manual mode does nothing."""
    await _select(hass, "manual")
    mock_client.async_set_wallbox_setpoint.assert_not_called()


@pytest.mark.parametrize(
    ("option", "above", "below"),
    [
        ("hybrid_automatic", ChargeMode.HYBRID, ChargeMode.SURPLUS),
        ("hybrid_overnight", ChargeMode.HYBRID, ChargeMode.IMMEDIATE),
        ("surplus_overnight", ChargeMode.SURPLUS, ChargeMode.IMMEDIATE),
    ],
)
async def test_threshold_modes(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
    freezer: FrozenDateTimeFactory,
    option: str,
    above: ChargeMode,
    below: ChargeMode,
) -> None:
    """Test the PV threshold with hysteresis in both directions."""
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry, options={CONF_AUTO_MIN_PV: 2.0, CONF_AUTO_MINUTES: 5}
    )
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    # PV of 3.2 kW is above the threshold: applied immediately
    await _select(hass, option)
    assert _last_mode(mock_client) is above
    mock_client.async_set_wallbox_setpoint.reset_mock()

    # A short dip does not switch
    mock_client.async_get_flow.return_value = _flow(1.0)
    await _tick(hass, freezer, 3)
    mock_client.async_get_flow.return_value = _flow(3.0)
    await _tick(hass, freezer, 3)
    mock_client.async_set_wallbox_setpoint.assert_not_called()

    # Staying below for the configured time switches
    mock_client.async_get_flow.return_value = _flow(1.0)
    await _tick(hass, freezer, 4)
    mock_client.async_set_wallbox_setpoint.assert_not_called()
    await _tick(hass, freezer, 3)
    assert _last_mode(mock_client) is below
    assert mock_client.async_set_wallbox_setpoint.call_count == 1

    # ... and back once PV is above again for long enough
    mock_client.async_get_flow.return_value = _flow(5.0)
    await _tick(hass, freezer, 7)
    assert _last_mode(mock_client) is above
    assert mock_client.async_set_wallbox_setpoint.call_count == 2


@pytest.mark.usefixtures("init_integration")
async def test_threshold_retries_after_error(
    hass: HomeAssistant, mock_client: MagicMock, freezer: FrozenDateTimeFactory
) -> None:
    """Test a failed command is retried on the next run."""
    mock_client.async_set_wallbox_setpoint.side_effect = EnergieImpulsConnectionError("down")
    await _select(hass, "hybrid_automatic")
    assert mock_client.async_set_wallbox_setpoint.call_count == 1

    mock_client.async_set_wallbox_setpoint.side_effect = lambda wallbox_id, payload: payload
    await _tick(hass, freezer)
    assert mock_client.async_set_wallbox_setpoint.call_count == 2
    assert _last_mode(mock_client) is ChargeMode.HYBRID


@pytest.mark.usefixtures("init_integration")
async def test_threshold_without_pv_data(
    hass: HomeAssistant, mock_client: MagicMock, freezer: FrozenDateTimeFactory
) -> None:
    """Test nothing is switched while the PV power is unknown."""
    mock_client.async_get_flow.side_effect = EnergieImpulsConnectionError("down")
    await _tick(hass, freezer)
    await _select(hass, "hybrid_automatic")
    mock_client.async_set_wallbox_setpoint.assert_not_called()


@pytest.mark.usefixtures("init_integration")
async def test_disabled_automation_does_nothing(
    hass: HomeAssistant, mock_client: MagicMock, freezer: FrozenDateTimeFactory
) -> None:
    """Test a disabled automation keeps manual settings."""
    await _select(hass, "hybrid_automatic")
    await hass.services.async_call(
        "switch", SERVICE_TURN_OFF, {ATTR_ENTITY_ID: AUTOMATION}, blocking=True
    )
    mock_client.async_set_wallbox_setpoint.reset_mock()
    mock_client.async_get_flow.return_value = _flow(0.0)
    await _tick(hass, freezer, 20)
    mock_client.async_set_wallbox_setpoint.assert_not_called()

    # Enabling it again applies the mode right away
    await hass.services.async_call(
        "switch", SERVICE_TURN_ON, {ATTR_ENTITY_ID: AUTOMATION}, blocking=True
    )
    assert _last_mode(mock_client) is ChargeMode.SURPLUS


@pytest.mark.usefixtures("init_integration")
async def test_unplugging_enables_automation(
    hass: HomeAssistant, mock_client: MagicMock, freezer: FrozenDateTimeFactory
) -> None:
    """Test unplugging the vehicle enables the automation again."""
    await _select(hass, "surplus")
    await hass.services.async_call(
        "switch", SERVICE_TURN_ON, {ATTR_ENTITY_ID: LOCK}, blocking=True
    )
    assert hass.states.get(AUTOMATION).state == STATE_OFF
    mock_client.async_set_wallbox_setpoint.reset_mock()

    mock_client.async_get_wallboxes.return_value = [
        {**WALLBOX, "_state": {**WALLBOX["_state"], "mode": 2}}
    ]
    await _tick(hass, freezer)
    assert hass.states.get(AUTOMATION).state == STATE_ON
    assert _last_mode(mock_client) is ChargeMode.SURPLUS

    # Staying unplugged does not trigger again
    mock_client.async_set_wallbox_setpoint.reset_mock()
    await _tick(hass, freezer)
    mock_client.async_set_wallbox_setpoint.assert_not_called()


@pytest.mark.usefixtures("init_integration")
async def test_unplugging_in_manual_mode(
    hass: HomeAssistant, mock_client: MagicMock, freezer: FrozenDateTimeFactory
) -> None:
    """Test unplugging does nothing in manual mode or with a vanished wallbox."""
    mock_client.async_get_wallboxes.return_value = [
        {**WALLBOX, "_state": {"mode": None}}
    ]
    await _tick(hass, freezer)
    mock_client.async_get_wallboxes.return_value = [
        {**WALLBOX, "_state": {**WALLBOX["_state"], "mode": 2}}
    ]
    await _tick(hass, freezer)
    assert hass.states.get(AUTOMATION).state == STATE_OFF
    mock_client.async_get_wallboxes.return_value = []
    await _tick(hass, freezer)
    mock_client.async_set_wallbox_setpoint.assert_not_called()


@pytest.mark.parametrize(
    ("restored_mode", "expected"),
    [
        ("Hybridautomatik", "hybrid_automatic"),
        ("surplus_overnight", "surplus_overnight"),
        ("garbage", "manual"),
    ],
)
async def test_restore_state(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
    restored_mode: str,
    expected: str,
) -> None:
    """Test mode and switch are restored, including legacy German states."""
    mock_restore_cache(
        hass,
        [State(AUTOMATIC_MODE, restored_mode), State(AUTOMATION, STATE_ON)],
    )
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(AUTOMATIC_MODE).state == expected
    assert hass.states.get(AUTOMATION).state == STATE_ON
    mock_client.async_set_wallbox_setpoint.assert_not_called()
