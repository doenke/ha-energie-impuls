"""Constants for the Energie Impuls integration."""

from __future__ import annotations

from datetime import timedelta
from enum import StrEnum
import logging
from typing import Any, Final

DOMAIN: Final = "energie_impuls"
LOGGER = logging.getLogger(__package__)

MANUFACTURER: Final = "Planville"
CONFIGURATION_URL: Final = "https://energie-impuls.site"

BASE_URL: Final = "https://energie-impuls.site/api"
LOGIN_URL: Final = f"{BASE_URL}/auth/login"
FLOW_URL: Final = f"{BASE_URL}/c/devices/flow/"
HOURLY_FLOW_URL: Final = f"{BASE_URL}/c/devices/hourlyflow/"
WALLBOX_URL: Final = f"{BASE_URL}/c/devices/wallbox/?nested=true"
WALLBOX_SETPOINT_URL: Final = f"{BASE_URL}/c/devices/wallbox/setpoint/"

REQUEST_TIMEOUT: Final = 15

CONF_AUTO_MIN_PV: Final = "auto_min_pv"
CONF_AUTO_MINUTES: Final = "auto_minutes"
DEFAULT_AUTO_MIN_PV: Final = 1.5
DEFAULT_AUTO_MINUTES: Final = 10

FLOW_UPDATE_INTERVAL: Final = timedelta(seconds=15)
WALLBOX_UPDATE_INTERVAL: Final = timedelta(seconds=15)
TODAY_UPDATE_INTERVAL: Final = timedelta(minutes=5)
YESTERDAY_UPDATE_INTERVAL: Final = timedelta(hours=3)
AUTOMATION_INTERVAL: Final = timedelta(minutes=1)

# Wallbox state code reported while no vehicle is connected.
WALLBOX_MODE_NOT_CONNECTED: Final = "2"

# Minimum charging current (in ampere) the wallbox accepts in hybrid mode.
HYBRID_MIN_CURRENT: Final = 6
HYBRID_MAX_CURRENT: Final = 16
DEFAULT_HYBRID_CURRENT: Final = 6


class ChargeMode(StrEnum):
    """Charge modes of the wallbox."""

    IMMEDIATE = "immediate"
    SURPLUS = "surplus"
    HYBRID = "hybrid"
    LOCKED = "locked"


CHARGE_MODE_PAYLOADS: Final[dict[ChargeMode, dict[str, Any]]] = {
    ChargeMode.IMMEDIATE: {"locked": False, "surplus_charging": False},
    ChargeMode.SURPLUS: {
        "locked": False,
        "surplus_charging": True,
        "hybrid_charging_current": None,
    },
    ChargeMode.HYBRID: {
        "locked": False,
        "surplus_charging": True,
        "hybrid_charging_current": DEFAULT_HYBRID_CURRENT,
    },
    ChargeMode.LOCKED: {"locked": True},
}


class AutomaticMode(StrEnum):
    """Charging automations provided by the integration."""

    IMMEDIATE = "immediate"
    SURPLUS = "surplus"
    HYBRID_AUTOMATIC = "hybrid_automatic"
    SURPLUS_OVERNIGHT = "surplus_overnight"
    HYBRID_OVERNIGHT = "hybrid_overnight"
    MANUAL = "manual"


# Option labels used up to version 1.2 (state values were German strings).
LEGACY_AUTOMATIC_MODES: Final[dict[str, AutomaticMode]] = {
    "Sofortladen": AutomaticMode.IMMEDIATE,
    "reines Überschussladen": AutomaticMode.SURPLUS,
    "Hybridautomatik": AutomaticMode.HYBRID_AUTOMATIC,
    "Überschuss, über Nacht voll": AutomaticMode.SURPLUS_OVERNIGHT,
    "Hybrid, über Nacht voll": AutomaticMode.HYBRID_OVERNIGHT,
    "Manuell": AutomaticMode.MANUAL,
}
