"""Tests for setup, unload and migration."""

from __future__ import annotations

from unittest.mock import MagicMock

from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component

from custom_components.energie_impuls.api import (
    EnergieImpulsAuthError,
    EnergieImpulsConnectionError,
)
from custom_components.energie_impuls.const import DOMAIN

from .conftest import ACCOUNT_ID, PASSWORD, USERNAME, WALLBOX, WALLBOX_ID


async def test_setup_and_unload(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Test setting up and unloading the entry."""
    assert init_integration.state is ConfigEntryState.LOADED
    assert hass.states.get("sensor.energie_impuls_pv_power") is not None

    assert await hass.config_entries.async_unload(init_integration.entry_id)
    await hass.async_block_till_done()
    assert init_integration.state is ConfigEntryState.NOT_LOADED


async def test_setup_not_ready(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_client: MagicMock
) -> None:
    """Test the entry is retried when the cloud is unreachable."""
    mock_client.async_get_flow.side_effect = EnergieImpulsConnectionError("down")
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_auth_failed(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_client: MagicMock
) -> None:
    """Test a rejected password starts a reauth flow."""
    mock_client.async_get_flow.side_effect = EnergieImpulsAuthError("denied")
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert len(flows) == 1
    assert flows[0]["context"]["source"] == SOURCE_REAUTH


async def test_devices(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Test the system and the wallbox device."""
    system = device_registry.async_get_device(identifiers={(DOMAIN, ACCOUNT_ID)})
    assert system is not None
    wallbox = device_registry.async_get_device(
        identifiers={(DOMAIN, f"wallbox_{WALLBOX_ID}")}
    )
    assert wallbox is not None
    assert wallbox.via_device_id == system.id
    assert wallbox.model == "Wallbox Pulsar"
    assert wallbox.serial_number == WALLBOX_ID


async def test_dynamic_and_stale_wallboxes(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_client: MagicMock,
    device_registry: dr.DeviceRegistry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test wallboxes are added and removed while running."""
    new_wallbox = {**WALLBOX, "id": 43, "name": "Second"}
    mock_client.async_get_wallboxes.return_value = [new_wallbox]
    freezer.tick(60)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert device_registry.async_get_device(identifiers={(DOMAIN, "wallbox_43")})
    assert not device_registry.async_get_device(
        identifiers={(DOMAIN, f"wallbox_{WALLBOX_ID}")}
    )
    entity_registry = er.async_get(hass)
    assert entity_registry.async_get_entity_id("select", DOMAIN, "wallbox_43_charge_mode")
    assert not entity_registry.async_get_entity_id(
        "select", DOMAIN, f"wallbox_{WALLBOX_ID}_charge_mode"
    )


async def test_remove_device(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Test only vanished wallboxes can be removed manually."""
    assert await async_setup_component(hass, "config", {})
    system = device_registry.async_get_device(identifiers={(DOMAIN, ACCOUNT_ID)})
    wallbox = device_registry.async_get_device(
        identifiers={(DOMAIN, f"wallbox_{WALLBOX_ID}")}
    )
    stale = device_registry.async_get_or_create(
        config_entry_id=init_integration.entry_id,
        identifiers={(DOMAIN, "wallbox_99")},
    )
    from custom_components.energie_impuls import async_remove_config_entry_device

    assert not await async_remove_config_entry_device(hass, init_integration, system)
    assert not await async_remove_config_entry_device(hass, init_integration, wallbox)
    assert await async_remove_config_entry_device(hass, init_integration, stale)


async def test_migrate_v1(
    hass: HomeAssistant,
    mock_client: MagicMock,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test migration of a version 1 entry keeps entity ids."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Energie Impuls",
        version=1,
        data={CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD},
    )
    entry.add_to_hass(hass)
    old_system = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "Myid")}
    )
    device_registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, f"wallbox_{WALLBOX_ID}")}
    )
    legacy = {
        ("sensor", "energie_impuls_pv"): "sensor.energie_impuls_pv_erzeugung",
        ("sensor", "energie_impuls_wallbox_mode"): "sensor.energie_impuls_wallbox_moduscode",
        ("select", "energie_impuls_wallbox_mode"): "select.wallbox_lademodus",
        ("select", "energie_impuls_automatic_mode"): "select.wallbox_automatikmodus",
        ("switch", "energie_impuls_automatic_status"): "switch.automatik_aktiv",
        ("number", "energie_impuls_hybrid_current"): "number.hybridladestrom",
        ("sensor", "energie_impuls_unknown"): "sensor.unknown_legacy",
        ("sensor", "other_unique_id"): "sensor.other",
    }
    for (domain, unique_id), entity_id in legacy.items():
        entity_registry.async_get_or_create(
            domain,
            DOMAIN,
            unique_id,
            config_entry=entry,
            suggested_object_id=entity_id.split(".", 1)[1],
        )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.version == 2
    assert entry.unique_id == ACCOUNT_ID
    assert device_registry.async_get(old_system.id).identifiers == {(DOMAIN, ACCOUNT_ID)}
    expected = {
        "sensor.energie_impuls_pv_erzeugung": f"{ACCOUNT_ID}_pv_power",
        "sensor.energie_impuls_wallbox_moduscode": f"wallbox_{WALLBOX_ID}_status_code",
        "select.wallbox_lademodus": f"wallbox_{WALLBOX_ID}_charge_mode",
        "select.wallbox_automatikmodus": f"wallbox_{WALLBOX_ID}_automatic_mode",
        "switch.automatik_aktiv": f"wallbox_{WALLBOX_ID}_automation_enabled",
        "number.hybridladestrom": f"wallbox_{WALLBOX_ID}_hybrid_charging_current",
        "sensor.unknown_legacy": "energie_impuls_unknown",
        "sensor.other": "other_unique_id",
    }
    for entity_id, unique_id in expected.items():
        assert entity_registry.async_get(entity_id).unique_id == unique_id
    assert hass.states.get("select.wallbox_lademodus").state == "surplus"


async def test_migrate_future_version(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """Test a downgrade is refused."""
    entry = MockConfigEntry(domain=DOMAIN, version=3, data={})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.MIGRATION_ERROR
