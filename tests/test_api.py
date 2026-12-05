"""Tests for the API client."""

from __future__ import annotations

from datetime import date
from http import HTTPStatus

from aiohttp import ClientError
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.energie_impuls.api import (
    EnergieImpulsApiClient,
    EnergieImpulsAuthError,
    EnergieImpulsConnectionError,
)
from custom_components.energie_impuls.const import (
    FLOW_URL,
    HOURLY_FLOW_URL,
    LOGIN_URL,
    WALLBOX_SETPOINT_URL,
    WALLBOX_URL,
)


@pytest.fixture
async def client(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> EnergieImpulsApiClient:
    """Return an API client."""
    return EnergieImpulsApiClient(async_get_clientsession(hass), "user", "pass")


async def test_requests(
    client: EnergieImpulsApiClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """Test all endpoints."""
    aioclient_mock.post(LOGIN_URL, json={"access": "token"})
    aioclient_mock.get(FLOW_URL, json={"flow": {"pv": 1}})
    aioclient_mock.get(
        f"{HOURLY_FLOW_URL}?date=2026-12-05&sync=true", json={"totals": {"production": 3}}
    )
    aioclient_mock.get(WALLBOX_URL, json=[{"id": 1}, {"no": "id"}, "garbage"])
    aioclient_mock.put(f"{WALLBOX_SETPOINT_URL}1", json={"locked": True})

    assert await client.async_get_flow() == {"flow": {"pv": 1}}
    assert await client.async_get_daily_totals(date(2026, 12, 5)) == {"production": 3}
    assert await client.async_get_wallboxes() == [{"id": 1}]
    assert await client.async_set_wallbox_setpoint("1", {"locked": True}) == {"locked": True}

    login_calls = [call for call in aioclient_mock.mock_calls if call[1].path.endswith("login")]
    assert len(login_calls) == 1
    assert aioclient_mock.mock_calls[1][3] == {"Authorization": "Bearer token"}


async def test_token_refresh(
    client: EnergieImpulsApiClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """Test an expired token is renewed once."""
    aioclient_mock.post(LOGIN_URL, json={"access": "token"})
    aioclient_mock.get(FLOW_URL, status=HTTPStatus.UNAUTHORIZED)
    with pytest.raises(EnergieImpulsAuthError):
        await client.async_get_flow()
    # login, request, login, retried request
    assert aioclient_mock.call_count == 4


async def test_no_content(
    client: EnergieImpulsApiClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """Test an empty answer of a setpoint change."""
    aioclient_mock.post(LOGIN_URL, json={"access": "token"})
    aioclient_mock.put(f"{WALLBOX_SETPOINT_URL}1", status=HTTPStatus.NO_CONTENT)
    assert await client.async_set_wallbox_setpoint("1", {}) == {}


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        ({"status": HTTPStatus.UNAUTHORIZED}, EnergieImpulsAuthError),
        ({"status": HTTPStatus.BAD_REQUEST}, EnergieImpulsAuthError),
        ({"status": HTTPStatus.INTERNAL_SERVER_ERROR}, EnergieImpulsConnectionError),
        ({"json": {"no": "token"}}, EnergieImpulsAuthError),
        ({"exc": ClientError()}, EnergieImpulsConnectionError),
        ({"exc": TimeoutError()}, EnergieImpulsConnectionError),
    ],
)
async def test_login_errors(
    client: EnergieImpulsApiClient,
    aioclient_mock: AiohttpClientMocker,
    kwargs: dict[str, object],
    error: type[Exception],
) -> None:
    """Test login errors."""
    aioclient_mock.post(LOGIN_URL, **kwargs)
    with pytest.raises(error):
        await client.async_login()


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        ({"status": HTTPStatus.FORBIDDEN}, EnergieImpulsAuthError),
        ({"status": HTTPStatus.BAD_GATEWAY}, EnergieImpulsConnectionError),
        ({"exc": ClientError()}, EnergieImpulsConnectionError),
        ({"json": ["not", "a", "dict"]}, EnergieImpulsConnectionError),
    ],
)
async def test_request_errors(
    client: EnergieImpulsApiClient,
    aioclient_mock: AiohttpClientMocker,
    kwargs: dict[str, object],
    error: type[Exception],
) -> None:
    """Test request errors."""
    aioclient_mock.post(LOGIN_URL, json={"access": "token"})
    aioclient_mock.get(FLOW_URL, **kwargs)
    with pytest.raises(error):
        await client.async_get_flow()


async def test_invalid_payloads(
    client: EnergieImpulsApiClient, aioclient_mock: AiohttpClientMocker
) -> None:
    """Test unexpected payload types."""
    aioclient_mock.post(LOGIN_URL, json={"access": "token"})
    aioclient_mock.get(f"{HOURLY_FLOW_URL}?date=2026-12-05&sync=true", json=["x"])
    aioclient_mock.get(WALLBOX_URL, json={"not": "a list"})
    with pytest.raises(EnergieImpulsConnectionError):
        await client.async_get_daily_totals(date(2026, 12, 5))
    with pytest.raises(EnergieImpulsConnectionError):
        await client.async_get_wallboxes()

    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{HOURLY_FLOW_URL}?date=2026-12-05&sync=true", json={"totals": None})
    assert await client.async_get_daily_totals(date(2026, 12, 5)) == {}
