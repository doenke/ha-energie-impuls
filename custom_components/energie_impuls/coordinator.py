"""Data update coordinators for the Energie Impuls integration."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    EnergieImpulsApiClient,
    EnergieImpulsAuthError,
    EnergieImpulsError,
)
from .const import (
    DOMAIN,
    FLOW_UPDATE_INTERVAL,
    LOGGER,
    WALLBOX_UPDATE_INTERVAL,
)

if TYPE_CHECKING:
    from .models import EnergieImpulsConfigEntry

type WallboxData = dict[str, dict[str, Any]]


async def _async_call_api[_T](call: Callable[[], Awaitable[_T]]) -> _T:
    """Call the API and translate errors for the coordinator."""
    try:
        return await call()
    except EnergieImpulsAuthError as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="auth_failed"
        ) from err
    except EnergieImpulsError as err:
        raise UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="update_failed",
            translation_placeholders={"error": str(err)},
        ) from err


class EnergieImpulsCoordinator[_DataT](DataUpdateCoordinator[_DataT]):
    """Base coordinator of the integration."""

    config_entry: EnergieImpulsConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: EnergieImpulsConfigEntry,
        client: EnergieImpulsApiClient,
        name: str,
        update_interval: timedelta,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=name,
            update_interval=update_interval,
        )
        self.client = client


class FlowCoordinator(EnergieImpulsCoordinator[dict[str, Any]]):
    """Coordinator for the live energy flow."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: EnergieImpulsConfigEntry,
        client: EnergieImpulsApiClient,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(hass, entry, client, f"{DOMAIN}_flow", FLOW_UPDATE_INTERVAL)

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch the energy flow."""
        return await _async_call_api(self.client.async_get_flow)

    def get_value(self, key: str) -> Any:
        """Return a value of the flow, falling back to the state section."""
        data = self.data or {}
        for section in ("flow", "state"):
            values = data.get(section)
            if isinstance(values, dict) and values.get(key) is not None:
                return values[key]
        return None

    @property
    def pv_power(self) -> float | None:
        """Return the current PV power in kW, if known."""
        if not self.last_update_success:
            return None
        try:
            return float(self.get_value("pv") or 0)
        except (TypeError, ValueError):
            return None


class DailyTotalsCoordinator(EnergieImpulsCoordinator[dict[str, Any]]):
    """Coordinator for the energy totals of one day."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: EnergieImpulsConfigEntry,
        client: EnergieImpulsApiClient,
        name: str,
        update_interval: timedelta,
        date_provider: Callable[[datetime], date],
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(hass, entry, client, name, update_interval)
        self._date_provider = date_provider

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch the totals."""
        target_date = self._date_provider(dt_util.now())
        return await _async_call_api(
            lambda: self.client.async_get_daily_totals(target_date)
        )


class WallboxCoordinator(EnergieImpulsCoordinator[WallboxData]):
    """Coordinator for all wallboxes of the account."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: EnergieImpulsConfigEntry,
        client: EnergieImpulsApiClient,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass, entry, client, f"{DOMAIN}_wallbox", WALLBOX_UPDATE_INTERVAL
        )

    async def _async_update_data(self) -> WallboxData:
        """Fetch all wallboxes."""
        wallboxes = await _async_call_api(self.client.async_get_wallboxes)
        return {str(wallbox["id"]): wallbox for wallbox in wallboxes}

    async def async_set_setpoint(self, wallbox_id: str, payload: dict[str, Any]) -> None:
        """Change the setpoint of a wallbox."""
        try:
            setpoint = await self.client.async_set_wallbox_setpoint(wallbox_id, payload)
        except EnergieImpulsAuthError as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        except EnergieImpulsError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="communication_error",
                translation_placeholders={"error": str(err)},
            ) from err

        data = dict(self.data or {})
        if wallbox_id in data:
            wallbox = dict(data[wallbox_id])
            wallbox["_set_point"] = {**wallbox.get("_set_point", {}), **payload, **setpoint}
            data[wallbox_id] = wallbox
            self.async_set_updated_data(data)
