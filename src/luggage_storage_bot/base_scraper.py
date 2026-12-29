import asyncio
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx


class SessionExpired(Exception):
    pass


@dataclass
class _AuthenticatedSession[AuthState]:
    client: httpx.AsyncClient
    state: AuthState


def get_required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"{name} must be set")
    return value


class AuthenticatedScraper[AuthState, Result](ABC):
    def __init__(
        self,
        name: str,
        *,
        headers: dict[str, str] | None = None,
        timeout: float = 10,
    ) -> None:
        self._name = name
        self._headers = headers
        self._timeout = timeout
        self._session: _AuthenticatedSession[AuthState] | None = None
        self._lock = asyncio.Lock()

    @abstractmethod
    async def _authenticate(self, client: httpx.AsyncClient) -> AuthState:
        raise NotImplementedError

    @abstractmethod
    async def _fetch(
        self, client: httpx.AsyncClient, state: AuthState
    ) -> tuple[Result, AuthState]:
        raise NotImplementedError

    def _is_login_response(self, response: httpx.Response) -> bool:
        return False

    def _check_response(self, response: httpx.Response) -> None:
        if response.status_code == 401 or self._is_login_response(response):
            raise SessionExpired
        response.raise_for_status()

    async def _get_session(self) -> _AuthenticatedSession[AuthState]:
        if self._session is None:
            client = httpx.AsyncClient(
                timeout=self._timeout,
                follow_redirects=True,
                headers=self._headers,
            )
            try:
                state = await self._authenticate(client)
            except asyncio.CancelledError:
                await client.aclose()
                raise
            except httpx.HTTPError, RuntimeError, ValueError:
                await client.aclose()
                raise
            self._session = _AuthenticatedSession(client, state)
        return self._session

    async def _discard_session(self, session: _AuthenticatedSession[AuthState]) -> None:
        if self._session is session:
            self._session = None
        await session.client.aclose()

    async def _scrape_with(self, session: _AuthenticatedSession[AuthState]) -> Result:
        result, state = await self._fetch(session.client, session.state)
        self._session = _AuthenticatedSession(session.client, state)
        return result

    async def scrape(self) -> Result:
        async with self._lock:
            session = await self._get_session()
            try:
                return await self._scrape_with(session)
            except SessionExpired:
                await self._discard_session(session)

            session = await self._get_session()
            try:
                return await self._scrape_with(session)
            except SessionExpired as error:
                await self._discard_session(session)
                raise RuntimeError(
                    f"{self._name} session expired after reauthentication"
                ) from error

    async def close(self) -> None:
        async with self._lock:
            if self._session is not None:
                session = self._session
                self._session = None
                await session.client.aclose()
