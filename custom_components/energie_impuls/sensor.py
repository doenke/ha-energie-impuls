"""Sensors of the Energie Impuls integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .coordinator import DailyTotalsCoordinator, FlowCoordinator
from .entity import (
    EnergieImpulsSystemEntity,
    EnergieImpulsWallboxEntity,
    async_setup_wallbox_entities,
)
from .models import EnergieImpulsConfigEntry

# Coordinator based entities do not poll and can update in parallel.
PARALLEL_UPDATES = 0


def _to_float(value: Any, default: float | None = None) -> float | None:
    """Convert an API value to float."""
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True, kw_only=True)
class FlowSensorEntityDescription(SensorEntityDescription):
    """Sensor of the live energy flow."""

    api_key: str
    # The API omits values that are zero, so a missing power value means 0 kW.
    missing_value: float | None = 0.0


@dataclass(frozen=True, kw_only=True)
class TotalsSensorEntityDescription(SensorEntityDescription):
    """Sensor of the daily energy totals."""

    api_key: str
    yesterday: bool = False


@dataclass(frozen=True, kw_only=True)
class WallboxSensorEntityDescription(SensorEntityDescription):
    """Sensor of a wallbox."""

    value_fn: Callable[[dict[str, Any]], StateType]


def _power(key: str, api_key: str) -> FlowSensorEntityDescription:
    return FlowSensorEntityDescription(
        key=key,
        translation_key=key,
        api_key=api_key,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    )


FLOW_SENSORS: tuple[FlowSensorEntityDescription, ...] = (
    _power("pv_power", "pv"),
    _power("grid_export_power", "to_grid"),
    _power("battery_charge_power", "to_battery"),
    _power("household_power", "household"),
    FlowSensorEntityDescription(
        key="battery_soc",
        translation_key="battery_soc",
        api_key="battery_soc",
        missing_value=None,
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
    ),
)


def _energy(key: str, api_key: str, *, yesterday: bool = False) -> TotalsSensorEntityDescription:
    return TotalsSensorEntityDescription(
        key=key,
        translation_key=key,
        api_key=api_key,
        yesterday=yesterday,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        # Values of today restart at midnight; yesterday is a plain snapshot.
        state_class=None if yesterday else SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
    )


TOTALS_SENSORS: tuple[TotalsSensorEntityDescription, ...] = (
    _energy("solar_production_today", "production"),
    _energy("battery_charge_today", "battery_charge"),
    _energy("battery_discharge_today", "battery_discharge"),
    _energy("solar_production_yesterday", "production", yesterday=True),
)


def _status(wallbox: dict[str, Any]) -> str | None:
    value = wallbox.get("_state", {}).get("mode_str")
    return None if value is None else str(value)


def _status_short(wallbox: dict[str, Any]) -> str | None:
    value = _status(wallbox)
    return None if value is None else value.replace("Fahrzeug", "").strip()


def _status_code(wallbox: dict[str, Any]) -> str | None:
    value = wallbox.get("_state", {}).get("mode")
    return None if value is None else str(value)


WALLBOX_SENSORS: tuple[WallboxSensorEntityDescription, ...] = (
    WallboxSensorEntityDescription(
        key="status",
        translation_key="status",
        value_fn=_status,
    ),
    WallboxSensorEntityDescription(
        key="status_short",
        translation_key="status_short",
        value_fn=_status_short,
        entity_registry_enabled_default=False,
    ),
    WallboxSensorEntityDescription(
        key="status_code",
        translation_key="status_code",
        value_fn=_status_code,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    WallboxSensorEntityDescription(
        key="power",
        translation_key="power",
        value_fn=lambda wallbox: _to_float(wallbox.get("_state", {}).get("consumption"), 0.0),
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EnergieImpulsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    data = entry.runtime_data
    entities: list[SensorEntity] = [
        FlowSensor(data.flow, description) for description in FLOW_SENSORS
    ]
    entities.extend(
        TotalsSensor(data.yesterday if description.yesterday else data.today, description)
        for description in TOTALS_SENSORS
    )
    async_add_entities(entities)

    async_setup_wallbox_entities(
        entry,
        async_add_entities,
        lambda wallbox_id: (
            WallboxSensor(data.wallbox, wallbox_id, description)
            for description in WALLBOX_SENSORS
        ),
    )


class FlowSensor(EnergieImpulsSystemEntity[FlowCoordinator], SensorEntity):
    """Sensor of the live energy flow."""

    entity_description: FlowSensorEntityDescription

    @property
    def native_value(self) -> float | None:
        """Return the current value."""
        description = self.entity_description
        return _to_float(self.coordinator.get_value(description.api_key), description.missing_value)


class TotalsSensor(EnergieImpulsSystemEntity[DailyTotalsCoordinator], SensorEntity):
    """Sensor of the energy totals of a day."""

    entity_description: TotalsSensorEntityDescription

    @property
    def native_value(self) -> float | None:
        """Return the energy of the day."""
        return _to_float((self.coordinator.data or {}).get(self.entity_description.api_key), 0.0)


class WallboxSensor(EnergieImpulsWallboxEntity, SensorEntity):
    """Sensor of a wallbox."""

    entity_description: WallboxSensorEntityDescription

    @property
    def native_value(self) -> StateType:
        """Return the current value."""
        return self.entity_description.value_fn(self.wallbox)
