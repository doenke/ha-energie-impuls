"""Numbers of the Energie Impuls integration."""

from __future__ import annotations

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import UnitOfElectricCurrent
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, HYBRID_MAX_CURRENT, HYBRID_MIN_CURRENT
from .entity import EnergieImpulsAutomationEntity, async_setup_wallbox_entities
from .models import EnergieImpulsConfigEntry

# Commands are sent to the cloud one at a time.
PARALLEL_UPDATES = 1

HYBRID_CURRENT_NUMBER = NumberEntityDescription(
    key="hybrid_charging_current",
    translation_key="hybrid_charging_current",
    native_min_value=0,
    native_max_value=HYBRID_MAX_CURRENT,
    native_step=1,
    native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
    device_class=NumberDeviceClass.CURRENT,
    mode=NumberMode.SLIDER,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EnergieImpulsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the numbers."""
    data = entry.runtime_data
    async_setup_wallbox_entities(
        entry,
        async_add_entities,
        lambda wallbox_id: [
            HybridChargingCurrentNumber(
                data.wallbox,
                wallbox_id,
                HYBRID_CURRENT_NUMBER,
                data.async_get_automation(hass, entry, wallbox_id),
            )
        ],
    )


class HybridChargingCurrentNumber(EnergieImpulsAutomationEntity, NumberEntity):
    """Minimum current taken from grid or battery while charging in hybrid mode."""

    @property
    def native_value(self) -> float:
        """Return the hybrid charging current (0 = hybrid charging off)."""
        return float(self.setpoint.get("hybrid_charging_current") or 0)

    async def async_set_native_value(self, value: float) -> None:
        """Change the hybrid charging current."""
        current = int(value)
        if 0 < current < HYBRID_MIN_CURRENT:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_hybrid_current",
                translation_placeholders={"min": str(HYBRID_MIN_CURRENT)},
            )
        self.automation.async_disable()
        await self.coordinator.async_set_setpoint(
            self.wallbox_id, {"hybrid_charging_current": current or None}
        )
