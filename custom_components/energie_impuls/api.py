"""Client for the Energie Impuls cloud API."""

from __future__ import annotations

import asyncio
from datetime import date
from http import HTTPStatus
from typing import Any, cast

from aiohttp import ClientError, ClientResponse, ClientSession

from .const import (
    FLOW_URL,
    HOURLY_FLOW_URL,
    LOGGER,
    LOGIN_URL,
    REQUEST_TIMEOUT,
    WALLBOX_SETPOINT_URL,
    WALLBOX_URL,
)

_AUTH_FAILED_STATUS = (HTTPStatus.BAD_REQUEST, HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN)


class EnergieImpulsError(Exception):
    """Base error of the Energie Impuls API."""


class EnergieImpulsConnectionError(EnergieImpulsError):
    """The API could not be reached or answered unexpectedly."""


class EnergieImpulsAuthError(EnergieImpulsError):
    """The credentials were rejected."""


class EnergieImpulsApiClient:
    """Small async client for the Energie Impuls cloud API."""

    def __init__(self, session: ClientSession, username: str, password: str) -> None:
        """Initialize the client."""
        self._session = session
        self._username = username
        self._password = password
        self._token: str | None = None
        self._login_lock = asyncio.Lock()

    async def async_login(self) -> None:
        """Log in and store a fresh access token."""
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                response = await self._session.post(
                    LOGIN_URL,
                    json={"username": self._username, "password": self._password},
                )
                async with response:
                    if response.status in _AUTH_FAILED_STATUS:
                        raise EnergieImpulsAuthError(
                            f"Login rejected with status {response.status}"
                        )
                    if response.status >= HTTPStatus.MULTIPLE_CHOICES:
                        raise EnergieImpulsConnectionError(
                            f"Login failed with status {response.status}"
                        )
                    data = await response.json()
        except (TimeoutError, ClientError, ValueError) as err:
            raise EnergieImpulsConnectionError(f"Login request failed: {err}") from err

        token = data.get("access") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token:
            raise EnergieImpulsAuthError("Login response did not contain a token")
        self._token = token
        LOGGER.debug("Received new access token")

    async def _async_ensure_token(self) -> str:
        """Return a valid token, logging in if required."""
        async with self._login_lock:
            if self._token is None:
                await self.async_login()
            return cast(str, self._token)

    async def _async_refresh_token(self, used_token: str) -> str:
        """Log in again unless another request already refreshed the token."""
        async with self._login_lock:
            if self._token in (None, used_token):
                await self.async_login()
            return cast(str, self._token)

    async def _async_request(
        self, method: str, url: str, json: dict[str, Any] | None = None
    ) -> Any:
        """Send an authorized request and return the decoded JSON body."""
        token = await self._async_ensure_token()
        for attempt in range(2):
            try:
                async with asyncio.timeout(REQUEST_TIMEOUT):
                    response = await self._session.request(
                        method,
                        url,
                        json=json,
                        headers={"Authorization": f"Bearer {token}"},
                    )
                    async with response:
                        if response.status == HTTPStatus.UNAUTHORIZED and attempt == 0:
                            LOGGER.debug("Access token expired, logging in again")
                        else:
                            return await self._async_handle_response(response)
            except (TimeoutError, ClientError, ValueError) as err:
                raise EnergieImpulsConnectionError(
                    f"Request to {url} failed: {err}"
                ) from err
            token = await self._async_refresh_token(token)
        raise EnergieImpulsAuthError(f"Request to {url} was not authorized")  # pragma: no cover

    @staticmethod
    async def _async_handle_response(response: ClientResponse) -> Any:
        """Validate the status of a response and decode it."""
        if response.status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
            raise EnergieImpulsAuthError(f"Request rejected with status {response.status}")
        if response.status >= HTTPStatus.MULTIPLE_CHOICES:
            raise EnergieImpulsConnectionError(
                f"Unexpected status {response.status} from {response.url}"
            )
        if response.status == HTTPStatus.NO_CONTENT:
            return None
        return await response.json()

    async def async_get_flow(self) -> dict[str, Any]:
        """Return the current energy flow (PV, household, battery, ...)."""
        data = await self._async_request("GET", FLOW_URL)
        if not isinstance(data, dict):
            raise EnergieImpulsConnectionError("Invalid energy flow response")
        return data

    async def async_get_daily_totals(self, target_date: date) -> dict[str, Any]:
        """Return the energy totals of a single day."""
        data = await self._async_request(
            "GET", f"{HOURLY_FLOW_URL}?date={target_date.isoformat()}&sync=true"
        )
        if not isinstance(data, dict):
            raise EnergieImpulsConnectionError("Invalid hourly flow response")
        totals = data.get("totals")
        return totals if isinstance(totals, dict) else {}

    async def async_get_wallboxes(self) -> list[dict[str, Any]]:
        """Return all wallboxes of the account."""
        data = await self._async_request("GET", WALLBOX_URL)
        if not isinstance(data, list):
            raise EnergieImpulsConnectionError("Invalid wallbox response")
        return [item for item in data if isinstance(item, dict) and "id" in item]

    async def async_set_wallbox_setpoint(
        self, wallbox_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """Change the setpoint of a wallbox and return the new setpoint."""
        data = await self._async_request(
            "PUT", f"{WALLBOX_SETPOINT_URL}{wallbox_id}", json=payload
        )
        return data if isinstance(data, dict) else {}
