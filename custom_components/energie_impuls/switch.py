"""Switches of the Energie Impuls integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .entity import EnergieImpulsAutomationEntity, async_setup_wallbox_entities
from .models import EnergieImpulsConfigEntry

# Commands are sent to the cloud one at a time.
PARALLEL_UPDATES = 1

SETPOINT_SWITCHES: tuple[SwitchEntityDescription, ...] = (
    SwitchEntityDescription(key="locked", translation_key="locked"),
    SwitchEntityDescription(key="surplus_charging", translation_key="surplus_charging"),
)
AUTOMATION_SWITCH = SwitchEntityDescription(
    key="automation_enabled", translation_key="automation_enabled"
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EnergieImpulsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switches."""
    data = entry.runtime_data

    def _entities(wallbox_id: str) -> list[SwitchEntity]:
        automation = data.async_get_automation(hass, entry, wallbox_id)
        entities: list[SwitchEntity] = [
            SetpointSwitch(data.wallbox, wallbox_id, description, automation)
            for description in SETPOINT_SWITCHES
        ]
        entities.append(
            AutomationSwitch(data.wallbox, wallbox_id, AUTOMATION_SWITCH, automation)
        )
        return entities

    async_setup_wallbox_entities(entry, async_add_entities, _entities)


class SetpointSwitch(EnergieImpulsAutomationEntity, SwitchEntity):
    """Switch for a flag of the wallbox setpoint."""

    @property
    def is_on(self) -> bool:
        """Return if the flag is set."""
        return bool(self.setpoint.get(self.entity_description.key, False))

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Set the flag."""
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Clear the flag."""
        await self._async_set(False)

    async def _async_set(self, value: bool) -> None:
        self.automation.async_disable()
        await self.coordinator.async_set_setpoint(
            self.wallbox_id, {self.entity_description.key: value}
        )


class AutomationSwitch(EnergieImpulsAutomationEntity, SwitchEntity, RestoreEntity):
    """Switch that enables the charging automation."""

    @property
    def is_on(self) -> bool:
        """Return if the automation is enabled."""
        return self.automation.enabled

    async def async_added_to_hass(self) -> None:
        """Restore the state and follow the automation."""
        await super().async_added_to_hass()
        if (last_state := await self.async_get_last_state()) is not None:
            self.automation.async_restore(enabled=last_state.state == STATE_ON)
        self.async_on_remove(self.automation.async_add_listener(self.async_write_ha_state))

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the automation."""
        await self.automation.async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the automation."""
        await self.automation.async_set_enabled(False)
