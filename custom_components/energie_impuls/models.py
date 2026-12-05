"""Runtime data of the Energie Impuls integration."""

from __future__ import annotations

from dataclasses import dataclass, field

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .api import EnergieImpulsApiClient
from .automation import WallboxAutomation
from .coordinator import DailyTotalsCoordinator, FlowCoordinator, WallboxCoordinator

type EnergieImpulsConfigEntry = ConfigEntry[EnergieImpulsData]


@dataclass
class EnergieImpulsData:
    """Objects shared by all platforms of a config entry."""

    client: EnergieImpulsApiClient
    flow: FlowCoordinator
    wallbox: WallboxCoordinator
    today: DailyTotalsCoordinator
    yesterday: DailyTotalsCoordinator
    automations: dict[str, WallboxAutomation] = field(default_factory=dict)

    @callback
    def async_get_automation(
        self, hass: HomeAssistant, entry: EnergieImpulsConfigEntry, wallbox_id: str
    ) -> WallboxAutomation:
        """Return the automation of a wallbox, creating it on first use."""
        if (automation := self.automations.get(wallbox_id)) is None:
            automation = WallboxAutomation(
                hass, entry, wallbox_id, self.wallbox, self.flow
            )
            self.automations[wallbox_id] = automation
            entry.async_on_unload(automation.async_setup())
        return automation
