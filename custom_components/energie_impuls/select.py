"""Selects of the Energie Impuls integration."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import CHARGE_MODE_PAYLOADS, LEGACY_AUTOMATIC_MODES, AutomaticMode, ChargeMode
from .entity import EnergieImpulsAutomationEntity, async_setup_wallbox_entities
from .models import EnergieImpulsConfigEntry

# Commands are sent to the cloud one at a time.
PARALLEL_UPDATES = 1

CHARGE_MODE_SELECT = SelectEntityDescription(
    key="charge_mode",
    translation_key="charge_mode",
    options=[mode.value for mode in ChargeMode],
)
AUTOMATIC_MODE_SELECT = SelectEntityDescription(
    key="automatic_mode",
    translation_key="automatic_mode",
    options=[mode.value for mode in AutomaticMode],
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EnergieImpulsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the selects."""
    data = entry.runtime_data

    def _entities(wallbox_id: str) -> list[SelectEntity]:
        automation = data.async_get_automation(hass, entry, wallbox_id)
        return [
            ChargeModeSelect(data.wallbox, wallbox_id, CHARGE_MODE_SELECT, automation),
            AutomaticModeSelect(data.wallbox, wallbox_id, AUTOMATIC_MODE_SELECT, automation),
        ]

    async_setup_wallbox_entities(entry, async_add_entities, _entities)


class ChargeModeSelect(EnergieImpulsAutomationEntity, SelectEntity):
    """Charge mode of the wallbox, derived from its setpoint."""

    @property
    def current_option(self) -> str | None:
        """Return the current charge mode."""
        setpoint = self.setpoint
        if "locked" not in setpoint or "surplus_charging" not in setpoint:
            return None
        if setpoint["locked"]:
            return ChargeMode.LOCKED
        if not setpoint["surplus_charging"]:
            return ChargeMode.IMMEDIATE
        if setpoint.get("hybrid_charging_current"):
            return ChargeMode.HYBRID
        return ChargeMode.SURPLUS

    async def async_select_option(self, option: str) -> None:
        """Change the charge mode manually."""
        self.automation.async_disable()
        await self.coordinator.async_set_setpoint(
            self.wallbox_id, CHARGE_MODE_PAYLOADS[ChargeMode(option)]
        )


class AutomaticModeSelect(EnergieImpulsAutomationEntity, SelectEntity, RestoreEntity):
    """Mode of the charging automation."""

    @property
    def current_option(self) -> str:
        """Return the selected automatic mode."""
        return self.automation.mode

    async def async_added_to_hass(self) -> None:
        """Restore the selected mode and follow the automation."""
        await super().async_added_to_hass()
        if (last_state := await self.async_get_last_state()) is not None:
            state = last_state.state
            mode = LEGACY_AUTOMATIC_MODES.get(state)
            if mode is None and state in AutomaticMode.__members__.values():
                mode = AutomaticMode(state)
            self.automation.async_restore(mode=mode)
        self.async_on_remove(self.automation.async_add_listener(self.async_write_ha_state))

    async def async_select_option(self, option: str) -> None:
        """Select an automatic mode and enable the automation."""
        await self.automation.async_select_mode(AutomaticMode(option))
