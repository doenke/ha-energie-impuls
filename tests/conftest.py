"""Fixtures for Energie Impuls tests."""

from __future__ import annotations

from collections.abc import Generator
from copy import deepcopy
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from custom_components.energie_impuls.const import DOMAIN

USERNAME = "User@Example.com"
ACCOUNT_ID = "user@example.com"
PASSWORD = "secret"
WALLBOX_ID = "42"

FLOW = {
    "flow": {"pv": 3.2, "to_grid": 0.5, "to_battery": None, "household": 1.1},
    "state": {"battery_soc": 87},
}
TOTALS = {"production": 12.3, "battery_charge": 4.5, "battery_discharge": 2.1}
WALLBOX = {
    "id": 42,
    "name": "Wallbox Pulsar",
    "_state": {"mode": 3, "mode_str": "Fahrzeug lädt", "consumption": "7.4"},
    "_set_point": {
        "locked": False,
        "surplus_charging": True,
        "hybrid_charging_current": None,
    },
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable custom integrations."""


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return a config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=USERNAME,
        unique_id=ACCOUNT_ID,
        version=2,
        data={CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD},
    )


@pytest.fixture
def mock_client() -> Generator[MagicMock]:
    """Mock the API client."""
    with (
        patch(
            "custom_components.energie_impuls.EnergieImpulsApiClient", autospec=True
        ) as client_class,
        patch(
            "custom_components.energie_impuls.config_flow.EnergieImpulsApiClient",
            new=client_class,
        ),
    ):
        client = client_class.return_value
        client.async_login = AsyncMock(return_value=None)
        client.async_get_flow = AsyncMock(return_value=deepcopy(FLOW))
        client.async_get_daily_totals = AsyncMock(return_value=deepcopy(TOTALS))
        client.async_get_wallboxes = AsyncMock(return_value=[deepcopy(WALLBOX)])

        async def _set_setpoint(wallbox_id: str, payload: dict[str, Any]) -> dict[str, Any]:
            return dict(payload)

        client.async_set_wallbox_setpoint = AsyncMock(side_effect=_set_setpoint)
        yield client


@pytest.fixture
async def init_integration(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_client: MagicMock
) -> MockConfigEntry:
    """Set up the integration."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    return mock_config_entry
