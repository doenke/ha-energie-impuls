"""Charging automations for Energie Impuls wallboxes."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .const import (
    CHARGE_MODE_PAYLOADS,
    CONF_AUTO_MIN_PV,
    CONF_AUTO_MINUTES,
    DEFAULT_AUTO_MIN_PV,
    DEFAULT_AUTO_MINUTES,
    LOGGER,
    WALLBOX_MODE_NOT_CONNECTED,
    AutomaticMode,
    ChargeMode,
)

if TYPE_CHECKING:
    from .coordinator import FlowCoordinator, WallboxCoordinator
    from .models import EnergieImpulsConfigEntry

# Charge modes applied (above, below) the PV threshold.
THRESHOLD_MODES: dict[AutomaticMode, tuple[ChargeMode, ChargeMode]] = {
    AutomaticMode.HYBRID_AUTOMATIC: (ChargeMode.HYBRID, ChargeMode.SURPLUS),
    AutomaticMode.HYBRID_OVERNIGHT: (ChargeMode.HYBRID, ChargeMode.IMMEDIATE),
    AutomaticMode.SURPLUS_OVERNIGHT: (ChargeMode.SURPLUS, ChargeMode.IMMEDIATE),
}
# Charge modes applied once when the automation starts.
FIXED_MODES: dict[AutomaticMode, ChargeMode] = {
    AutomaticMode.IMMEDIATE: ChargeMode.IMMEDIATE,
    AutomaticMode.SURPLUS: ChargeMode.SURPLUS,
}


class WallboxAutomation:
    """Automatic control of the charge mode of one wallbox.

    The automation is enabled whenever a mode is chosen, disabled by any manual
    change of the wallbox and enabled again when the vehicle is unplugged.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: EnergieImpulsConfigEntry,
        wallbox_id: str,
        wallbox_coordinator: WallboxCoordinator,
        flow_coordinator: FlowCoordinator,
    ) -> None:
        """Initialize the automation."""
        self.hass = hass
        self.entry = entry
        self.wallbox_id = wallbox_id
        self._wallbox_coordinator = wallbox_coordinator
        self._flow_coordinator = flow_coordinator
        self.mode = AutomaticMode.MANUAL
        self.enabled = False
        self._listeners: list[CALLBACK_TYPE] = []
        self._last_status_code: str | None = None
        self._above: bool | None = None
        self._above_since: datetime | None = None
        self._applied_above: bool | None = None

    @property
    def _min_pv(self) -> float:
        return float(self.entry.options.get(CONF_AUTO_MIN_PV, DEFAULT_AUTO_MIN_PV))

    @property
    def _delay(self) -> timedelta:
        return timedelta(
            minutes=self.entry.options.get(CONF_AUTO_MINUTES, DEFAULT_AUTO_MINUTES)
        )

    @callback
    def async_add_listener(self, update_callback: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Register a callback that is called when the state changes."""
        self._listeners.append(update_callback)

        @callback
        def remove_listener() -> None:
            self._listeners.remove(update_callback)

        return remove_listener

    @callback
    def _async_notify(self) -> None:
        for update_callback in list(self._listeners):
            update_callback()

    @callback
    def async_restore(
        self, *, mode: AutomaticMode | None = None, enabled: bool | None = None
    ) -> None:
        """Restore the state after a restart without touching the wallbox."""
        if mode is not None:
            self.mode = mode
        if enabled is not None:
            self.enabled = enabled
        self._reset()
        self._async_notify()

    async def async_select_mode(self, mode: AutomaticMode) -> None:
        """Select a new automatic mode and enable the automation."""
        self.mode = mode
        self.enabled = True
        self._async_notify()
        await self.async_start()

    async def async_set_enabled(self, enabled: bool) -> None:
        """Enable or disable the automation."""
        self.enabled = enabled
        self._async_notify()
        if enabled:
            await self.async_start()

    @callback
    def async_disable(self) -> None:
        """Disable the automation because the wallbox was changed manually."""
        if self.enabled:
            LOGGER.debug("Manual change of wallbox %s, disabling automation", self.wallbox_id)
            self.enabled = False
            self._async_notify()

    def _reset(self) -> None:
        self._above = None
        self._above_since = None
        self._applied_above = None

    async def async_start(self) -> None:
        """Apply the selected mode right away."""
        self._reset()
        if not self.enabled:
            return
        if (charge_mode := FIXED_MODES.get(self.mode)) is not None:
            await self._async_apply(charge_mode)
        elif self.mode in THRESHOLD_MODES:
            await self.async_run()

    async def async_run(self, now: datetime | None = None) -> None:
        """Evaluate the PV threshold of the selected mode (called every minute)."""
        if not self.enabled or self.mode not in THRESHOLD_MODES:
            return
        if (pv_power := self._flow_coordinator.pv_power) is None:
            return
        now = dt_util.utcnow()
        above = pv_power >= self._min_pv
        if above != self._above or self._above_since is None:
            self._above = above
            self._above_since = now
        if above == self._applied_above:
            return
        if self._applied_above is not None and now - self._above_since < self._delay:
            return
        above_mode, below_mode = THRESHOLD_MODES[self.mode]
        if await self._async_apply(above_mode if above else below_mode):
            self._applied_above = above

    async def _async_apply(self, charge_mode: ChargeMode) -> bool:
        """Send a charge mode to the wallbox."""
        LOGGER.debug("Automation sets wallbox %s to %s", self.wallbox_id, charge_mode)
        try:
            await self._wallbox_coordinator.async_set_setpoint(
                self.wallbox_id, CHARGE_MODE_PAYLOADS[charge_mode]
            )
        except HomeAssistantError as err:
            LOGGER.warning(
                "Automation could not set wallbox %s to %s: %s",
                self.wallbox_id,
                charge_mode,
                err,
            )
            return False
        return True

    @callback
    def async_setup(self) -> CALLBACK_TYPE:
        """Subscribe to wallbox updates and return the unsubscribe callback."""
        self.async_handle_wallbox_update()
        return self._wallbox_coordinator.async_add_listener(
            self.async_handle_wallbox_update
        )

    @callback
    def async_handle_wallbox_update(self) -> None:
        """Enable the automation again when the vehicle has been unplugged."""
        wallbox = (self._wallbox_coordinator.data or {}).get(self.wallbox_id)
        if wallbox is None:
            return
        status_code = wallbox.get("_state", {}).get("mode")
        status_code = None if status_code is None else str(status_code)
        previous, self._last_status_code = self._last_status_code, status_code
        if (
            previous is not None
            and previous != WALLBOX_MODE_NOT_CONNECTED
            and status_code == WALLBOX_MODE_NOT_CONNECTED
            and not self.enabled
            and self.mode != AutomaticMode.MANUAL
        ):
            LOGGER.debug("Vehicle unplugged from wallbox %s, enabling automation", self.wallbox_id)
            self.entry.async_create_background_task(
                self.hass,
                self.async_set_enabled(True),
                f"energie_impuls_automation_{self.wallbox_id}",
            )

