"""Config flow for the Energie Impuls integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import EnergieImpulsApiClient, EnergieImpulsAuthError, EnergieImpulsError
from .const import (
    CONF_AUTO_MIN_PV,
    CONF_AUTO_MINUTES,
    DEFAULT_AUTO_MIN_PV,
    DEFAULT_AUTO_MINUTES,
    DOMAIN,
    LOGGER,
)

_USERNAME_SELECTOR = TextSelector(
    TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
)
_PASSWORD_SELECTOR = TextSelector(
    TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")
)


def _account_id(username: str) -> str:
    """Return the normalized account id used as unique id."""
    return username.strip().lower()


class EnergieImpulsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Energie Impuls."""

    VERSION = 2
    MINOR_VERSION = 1

    async def _async_validate(self, username: str, password: str) -> dict[str, str]:
        """Try to log in and return errors for the form."""
        client = EnergieImpulsApiClient(
            async_get_clientsession(self.hass), username, password
        )
        try:
            await client.async_login()
        except EnergieImpulsAuthError:
            return {"base": "invalid_auth"}
        except EnergieImpulsError:
            return {"base": "cannot_connect"}
        except Exception:
            LOGGER.exception("Unexpected error during login")
            return {"base": "unknown"}
        return {}

    def _credentials_schema(self, username: str = "") -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_USERNAME, default=username): _USERNAME_SELECTOR,
                vol.Required(CONF_PASSWORD): _PASSWORD_SELECTOR,
            }
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the credentials of the account."""
        errors: dict[str, str] = {}
        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            await self.async_set_unique_id(_account_id(username))
            self._abort_if_unique_id_configured()
            errors = await self._async_validate(username, user_input[CONF_PASSWORD])
            if not errors:
                return self.async_create_entry(
                    title=username,
                    data={CONF_USERNAME: username, CONF_PASSWORD: user_input[CONF_PASSWORD]},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self._credentials_schema(
                user_input[CONF_USERNAME] if user_input else ""
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start a reauthentication after the password was rejected."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the new password."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._async_validate(
                entry.data[CONF_USERNAME], user_input[CONF_PASSWORD]
            )
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): _PASSWORD_SELECTOR}),
            description_placeholders={CONF_USERNAME: entry.data[CONF_USERNAME]},
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the credentials of the account."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            await self.async_set_unique_id(_account_id(username))
            self._abort_if_unique_id_mismatch(reason="wrong_account")
            errors = await self._async_validate(username, user_input[CONF_PASSWORD])
            if not errors:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_USERNAME: username,
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    },
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self._credentials_schema(entry.data[CONF_USERNAME]),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> EnergieImpulsOptionsFlow:
        """Return the options flow."""
        return EnergieImpulsOptionsFlow()


class EnergieImpulsOptionsFlow(OptionsFlowWithReload):
    """Options of the charging automation."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_AUTO_MIN_PV: float(user_input[CONF_AUTO_MIN_PV]),
                    CONF_AUTO_MINUTES: int(user_input[CONF_AUTO_MINUTES]),
                }
            )

        options = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_AUTO_MIN_PV,
                        default=options.get(CONF_AUTO_MIN_PV, DEFAULT_AUTO_MIN_PV),
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=0,
                            max=30,
                            step=0.1,
                            unit_of_measurement="kW",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Required(
                        CONF_AUTO_MINUTES,
                        default=options.get(CONF_AUTO_MINUTES, DEFAULT_AUTO_MINUTES),
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=1,
                            max=120,
                            step=1,
                            unit_of_measurement="min",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                }
            ),
        )
