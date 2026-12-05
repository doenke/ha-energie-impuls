"""Diagnostics support for the Energie Impuls integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .models import EnergieImpulsConfigEntry

TO_REDACT = {
    CONF_PASSWORD,
    CONF_USERNAME,
    "unique_id",
    "title",
    "email",
    "serial",
    "serial_number",
    "address",
    "location",
    "latitude",
    "longitude",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EnergieImpulsConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    data = entry.runtime_data
    return async_redact_data(
        {
            "entry": entry.as_dict(),
            "flow": data.flow.data,
            "today": data.today.data,
            "yesterday": data.yesterday.data,
            "wallboxes": data.wallbox.data,
            "automations": {
                wallbox_id: {"mode": automation.mode, "enabled": automation.enabled}
                for wallbox_id, automation in data.automations.items()
            },
        },
        TO_REDACT,
    )
