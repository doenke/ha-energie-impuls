"""Base entities of the Energie Impuls integration."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity, EntityDescription
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONFIGURATION_URL, DOMAIN, MANUFACTURER
from .coordinator import EnergieImpulsCoordinator, WallboxCoordinator

if TYPE_CHECKING:
    from .automation import WallboxAutomation
    from .models import EnergieImpulsConfigEntry


def system_device_info(account_id: str) -> DeviceInfo:
    """Return the device info of the energy system of an account."""
    return DeviceInfo(
        identifiers={(DOMAIN, account_id)},
        name="Energie Impuls",
        manufacturer=MANUFACTURER,
        model="Energie Impuls",
        configuration_url=CONFIGURATION_URL,
    )


def wallbox_identifier(wallbox_id: str) -> tuple[str, str]:
    """Return the device registry identifier of a wallbox."""
    return (DOMAIN, f"wallbox_{wallbox_id}")


class EnergieImpulsSystemEntity[_CoordinatorT: EnergieImpulsCoordinator[Any]](
    CoordinatorEntity[_CoordinatorT]
):
    """Entity belonging to the energy system of the account."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: _CoordinatorT, description: EntityDescription) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        account_id = coordinator.config_entry.unique_id
        assert account_id is not None
        self._attr_unique_id = f"{account_id}_{description.key}"
        self._attr_device_info = system_device_info(account_id)


class EnergieImpulsWallboxEntity(CoordinatorEntity[WallboxCoordinator]):
    """Entity belonging to a wallbox."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: WallboxCoordinator,
        wallbox_id: str,
        description: EntityDescription,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        self.wallbox_id = wallbox_id
        account_id = coordinator.config_entry.unique_id
        assert account_id is not None
        self._attr_unique_id = f"wallbox_{wallbox_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={wallbox_identifier(wallbox_id)},
            name="Energie Impuls Wallbox",
            manufacturer=MANUFACTURER,
            model=self.wallbox.get("name") or "Wallbox",
            serial_number=wallbox_id,
            configuration_url=CONFIGURATION_URL,
            via_device=(DOMAIN, account_id),
        )

    @property
    def wallbox(self) -> dict[str, Any]:
        """Return the data of the wallbox."""
        return (self.coordinator.data or {}).get(self.wallbox_id, {})

    @property
    def setpoint(self) -> dict[str, Any]:
        """Return the current setpoint of the wallbox."""
        setpoint = self.wallbox.get("_set_point")
        return setpoint if isinstance(setpoint, dict) else {}

    @property
    def available(self) -> bool:
        """Return if the wallbox is known to the cloud."""
        return super().available and self.wallbox_id in (self.coordinator.data or {})



class EnergieImpulsAutomationEntity(EnergieImpulsWallboxEntity):
    """Wallbox entity that knows the automation of its wallbox."""

    def __init__(
        self,
        coordinator: WallboxCoordinator,
        wallbox_id: str,
        description: EntityDescription,
        automation: WallboxAutomation,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator, wallbox_id, description)
        self.automation = automation

@callback
def async_setup_wallbox_entities(
    entry: EnergieImpulsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    entity_factory: Callable[[str], Iterable[Entity]],
) -> None:
    """Add entities for every wallbox, including wallboxes added later."""
    coordinator = entry.runtime_data.wallbox
    known: set[str] = set()

    @callback
    def _async_add_new_wallboxes() -> None:
        new_ids = set(coordinator.data or {}) - known
        if not new_ids:
            return
        known.update(new_ids)
        async_add_entities(
            entity for wallbox_id in sorted(new_ids) for entity in entity_factory(wallbox_id)
        )

    _async_add_new_wallboxes()
    entry.async_on_unload(coordinator.async_add_listener(_async_add_new_wallboxes))
