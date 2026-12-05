"""Tests for diagnostics."""

from __future__ import annotations

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant

from custom_components.energie_impuls.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import PASSWORD, USERNAME


async def test_diagnostics(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test credentials are redacted."""
    result = await async_get_config_entry_diagnostics(hass, init_integration)
    assert result["entry"]["data"] == {"username": "**REDACTED**", "password": "**REDACTED**"}
    assert result["entry"]["title"] == "**REDACTED**"
    assert result["flow"]["flow"]["pv"] == 3.2
    assert result["wallboxes"]["42"]["name"] == "Wallbox Pulsar"
    assert result["automations"] == {"42": {"mode": "manual", "enabled": False}}
    assert USERNAME not in str(result)
    assert PASSWORD not in str(result)
