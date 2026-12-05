"""The Energie Impuls integration."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval

from .api import EnergieImpulsApiClient
from .const import (
    AUTOMATION_INTERVAL,
    DOMAIN,
    LOGGER,
    TODAY_UPDATE_INTERVAL,
    YESTERDAY_UPDATE_INTERVAL,
)
from .coordinator import DailyTotalsCoordinator, FlowCoordinator, WallboxCoordinator
from .entity import system_device_info, wallbox_identifier
from .models import EnergieImpulsConfigEntry, EnergieImpulsData

PLATFORMS: list[Platform] = [
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

# unique_id suffixes used up to config entry version 1 → new entity description keys
_LEGACY_SYSTEM_KEYS = {
    "pv": "pv_power",
    "to_grid": "grid_export_power",
    "to_battery": "battery_charge_power",
    "household": "household_power",
    "battery_soc": "battery_soc",
    "production_today": "solar_production_today",
    "battery_charge": "battery_charge_today",
    "battery_discharge": "battery_discharge_today",
    "production_yesterday": "solar_production_yesterday",
}
_LEGACY_WALLBOX_KEYS: dict[tuple[str, str], str] = {
    (Platform.SENSOR, "wallbox_mode_str"): "status",
    (Platform.SENSOR, "wallbox_mode"): "status_code",
    (Platform.SENSOR, "wallbox_consumption"): "power",
    (Platform.SENSOR, "wallbox_mode_knx"): "status_short",
    (Platform.SWITCH, "switch_locked"): "locked",
    (Platform.SWITCH, "switch_surplus_charging"): "surplus_charging",
    (Platform.SWITCH, "automatic_status"): "automation_enabled",
    (Platform.SELECT, "wallbox_mode"): "charge_mode",
    (Platform.SELECT, "automatic_mode"): "automatic_mode",
    (Platform.NUMBER, "hybrid_current"): "hybrid_charging_current",
}
_LEGACY_PREFIX = "energie_impuls_"
_LEGACY_SYSTEM_DEVICE = (DOMAIN, "Myid")


async def async_setup_entry(hass: HomeAssistant, entry: EnergieImpulsConfigEntry) -> bool:
    """Set up Energie Impuls from a config entry."""
    client = EnergieImpulsApiClient(
        async_get_clientsession(hass), entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD]
    )
    flow = FlowCoordinator(hass, entry, client)
    wallbox = WallboxCoordinator(hass, entry, client)
    today = DailyTotalsCoordinator(
        hass,
        entry,
        client,
        f"{DOMAIN}_today",
        TODAY_UPDATE_INTERVAL,
        lambda now: now.date(),
    )
    yesterday = DailyTotalsCoordinator(
        hass,
        entry,
        client,
        f"{DOMAIN}_yesterday",
        YESTERDAY_UPDATE_INTERVAL,
        lambda now: (now - timedelta(days=1)).date(),
    )

    # The first refresh logs in: a wrong password raises ConfigEntryAuthFailed,
    # an unreachable cloud ConfigEntryNotReady.
    await flow.async_config_entry_first_refresh()
    await wallbox.async_config_entry_first_refresh()
    await today.async_config_entry_first_refresh()
    await yesterday.async_config_entry_first_refresh()

    entry.runtime_data = EnergieImpulsData(client, flow, wallbox, today, yesterday)

    assert entry.unique_id is not None
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, **system_device_info(entry.unique_id)
    )

    @callback
    def _async_sync_wallboxes() -> None:
        """Create automations for new wallboxes and remove vanished ones."""
        for wallbox_id in wallbox.data:
            entry.runtime_data.async_get_automation(hass, entry, wallbox_id)
        _async_remove_stale_wallboxes(hass, entry, set(wallbox.data))

    _async_sync_wallboxes()
    entry.async_on_unload(wallbox.async_add_listener(_async_sync_wallboxes))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def _async_run_automations(now: object) -> None:
        for automation in list(entry.runtime_data.automations.values()):
            await automation.async_run()

    entry.async_on_unload(
        async_track_time_interval(
            hass,
            _async_run_automations,
            AUTOMATION_INTERVAL,
            name="Energie Impuls charging automation",
        )
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EnergieImpulsConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: EnergieImpulsConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Allow removing wallboxes that no longer exist in the cloud."""
    current = {wallbox_identifier(wallbox_id) for wallbox_id in entry.runtime_data.wallbox.data}
    return not device_entry.identifiers & (current | {(DOMAIN, str(entry.unique_id))})


@callback
def _async_remove_stale_wallboxes(
    hass: HomeAssistant, entry: EnergieImpulsConfigEntry, wallbox_ids: set[str]
) -> None:
    """Remove devices of wallboxes that are no longer part of the account."""
    device_registry = dr.async_get(hass)
    current = {wallbox_identifier(wallbox_id) for wallbox_id in wallbox_ids}
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        wallbox_ids_of_device = {
            identifier
            for identifier in device.identifiers
            if identifier[0] == DOMAIN and identifier[1].startswith("wallbox_")
        }
        if wallbox_ids_of_device and not wallbox_ids_of_device & current:
            LOGGER.debug("Removing stale wallbox device %s", device.name)
            device_registry.async_update_device(
                device.id, remove_config_entry_id=entry.entry_id
            )


async def async_migrate_entry(hass: HomeAssistant, entry: EnergieImpulsConfigEntry) -> bool:
    """Migrate old config entries."""
    if entry.version > 2:
        # Downgrade from a future version is not supported
        return False

    if entry.version == 1:
        account_id = entry.unique_id or str(entry.data[CONF_USERNAME]).strip().lower()
        device_registry = dr.async_get(hass)

        wallbox_id: str | None = None
        for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
            if _LEGACY_SYSTEM_DEVICE in device.identifiers:
                device_registry.async_update_device(
                    device.id, new_identifiers={(DOMAIN, account_id)}
                )
            for domain, identifier in device.identifiers:
                if domain == DOMAIN and identifier.startswith("wallbox_"):
                    wallbox_id = identifier.removeprefix("wallbox_")

        @callback
        def _migrate_unique_id(entity_entry: er.RegistryEntry) -> dict[str, str] | None:
            if not entity_entry.unique_id.startswith(_LEGACY_PREFIX):
                return None
            suffix = entity_entry.unique_id.removeprefix(_LEGACY_PREFIX)
            if entity_entry.domain == Platform.SENSOR and suffix in _LEGACY_SYSTEM_KEYS:
                return {"new_unique_id": f"{account_id}_{_LEGACY_SYSTEM_KEYS[suffix]}"}
            key = _LEGACY_WALLBOX_KEYS.get((entity_entry.domain, suffix))
            if key is not None and wallbox_id is not None:
                return {"new_unique_id": f"wallbox_{wallbox_id}_{key}"}
            return None

        await er.async_migrate_entries(hass, entry.entry_id, _migrate_unique_id)
        hass.config_entries.async_update_entry(
            entry, unique_id=account_id, version=2, minor_version=1
        )
        LOGGER.info("Migrated Energie Impuls config entry to version 2")

    return True
