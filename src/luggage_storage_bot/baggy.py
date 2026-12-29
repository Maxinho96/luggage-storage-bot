import asyncio
import os
import re
from urllib.parse import quote, unquote, urlparse

import httpx
from bs4 import BeautifulSoup

URL = "https://www.baggylockers.com"
LOGIN_URL = f"{URL}/accedi/"
DASHBOARD_URL = f"{URL}/area-riservata/"
RESERVATIONS_URL = f"{URL}/api/affiliates/depositi"
DEPOSIT_PATH = re.compile(r"(?:^|/)area-riservata/depositi/([^/]+)/?$")
_SESSION: httpx.AsyncClient | None = None
_SESSION_LOCK = asyncio.Lock()


class _SessionExpired(Exception):
    pass


async def authenticate(session: httpx.AsyncClient) -> None:
    username = os.getenv("USER_BAGGY")
    password = os.getenv("PASSWORD_BAGGY")
    if not username or not password:
        raise RuntimeError("USER_BAGGY and PASSWORD_BAGGY must be set")

    response = await session.get(LOGIN_URL)
    response.raise_for_status()
    response = await session.post(
        f"{URL}/api/affiliates/login",
        json={"username": username, "password": password},
        headers={"Origin": URL, "Referer": LOGIN_URL},
    )
    response.raise_for_status()

    login_result = response.json()
    if not isinstance(login_result, dict) or login_result.get("success") is not True:
        raise RuntimeError("Baggy authentication failed")


def _get_assigned_deposit_ids(html_content: str) -> set[str]:
    soup = BeautifulSoup(html_content, "html.parser")
    deposit_ids = set()

    for link in soup.find_all("a", href=True):
        match = DEPOSIT_PATH.search(urlparse(link["href"]).path)
        if match:
            deposit_ids.add(unquote(match.group(1)))

    if not deposit_ids:
        raise RuntimeError("No Baggy deposits are assigned to this account")

    return deposit_ids


def _get_report_amount_cents(report: dict) -> int:
    if report.get("complete") is not True:
        raise RuntimeError("Baggy reported incomplete reservation totals")

    summary = report.get("summary")
    if not isinstance(summary, dict) or not isinstance(summary.get("totals"), list):
        raise TypeError("Baggy reservation report has no totals")

    total_cents = 0
    for total in summary["totals"]:
        if not isinstance(total, dict) or total.get("currency") != "EUR":
            raise RuntimeError(
                "Baggy reservation report contains an unsupported currency"
            )
        cents = total.get("totalCents")
        if type(cents) is not int:
            raise RuntimeError("Baggy reservation report has an invalid total")
        total_cents += cents

    return total_cents


async def _create_authenticated_session() -> httpx.AsyncClient:
    session = httpx.AsyncClient(timeout=10, follow_redirects=True)
    try:
        await authenticate(session)
    except httpx.HTTPError, RuntimeError, ValueError:
        await session.aclose()
        raise
    return session


async def _get_authenticated_session() -> httpx.AsyncClient:
    global _SESSION
    if _SESSION is None:
        _SESSION = await _create_authenticated_session()
    return _SESSION


def _check_response(response: httpx.Response) -> None:
    final_path = response.url.path.rstrip("/")
    if response.status_code == 401 or final_path.split("/")[-1] == "accedi":
        raise _SessionExpired
    response.raise_for_status()


async def _fetch_lockers_amount(session: httpx.AsyncClient) -> float:
    dashboard_response = await session.get(DASHBOARD_URL)
    _check_response(dashboard_response)
    deposit_ids = _get_assigned_deposit_ids(dashboard_response.text)

    total_cents = 0
    for deposit_id in deposit_ids:
        response = await session.get(
            f"{RESERVATIONS_URL}/{quote(deposit_id, safe='')}/reservations",
            params={"from": "", "to": ""},
        )
        _check_response(response)

        report_response = response.json()
        if not isinstance(report_response, dict) or not isinstance(
            report_response.get("report"), dict
        ):
            raise TypeError("Baggy returned an invalid reservation report")
        total_cents += _get_report_amount_cents(report_response["report"])

    return total_cents / 100


async def get_lockers_amount() -> float:
    global _SESSION
    async with _SESSION_LOCK:
        session = await _get_authenticated_session()
        try:
            return await _fetch_lockers_amount(session)
        except _SessionExpired:
            await session.aclose()
            _SESSION = None

        session = await _get_authenticated_session()
        try:
            return await _fetch_lockers_amount(session)
        except _SessionExpired as error:
            await session.aclose()
            _SESSION = None
            raise RuntimeError(
                "Baggy session expired after reauthentication"
            ) from error


async def close_session() -> None:
    global _SESSION
    async with _SESSION_LOCK:
        if _SESSION is not None:
            session = _SESSION
            _SESSION = None
            await session.aclose()
