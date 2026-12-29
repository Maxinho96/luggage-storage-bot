import os
import re
import threading

import requests
from bs4 import BeautifulSoup

URL = "https://client.somee.com/"
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36"
_SESSION: requests.Session | None = None
_TOKENS: dict[str, str] | None = None
_SESSION_LOCK = threading.Lock()


class _SessionExpired(Exception):
    pass


def authenticate(session: requests.Session) -> dict[str, str]:
    username = os.getenv("USER_PROMOTEC")
    password = os.getenv("PASSWORD_PROMOTEC")
    if not username or not password:
        raise RuntimeError("USER_PROMOTEC and PASSWORD_PROMOTEC must be set")

    response = session.post(URL, timeout=10)
    response.raise_for_status()

    user_payload = {
        **get_tokens(response.text),
        "txtUserName": username,
        "btnSelecUser": "Select",
    }
    user_response = session.post(URL, data=user_payload, timeout=10)
    user_response.raise_for_status()

    password_payload = {
        **get_tokens(user_response.text),
        "txtSysPsw": password,
        "btnSelectSystem_2": "Roma Prati cloud",
    }
    password_response = session.post(URL, data=password_payload, timeout=10)
    password_response.raise_for_status()

    return get_tokens(password_response.text)


def get_tokens(html_content: str) -> dict[str, str]:
    soup = BeautifulSoup(html_content, "html.parser")

    viewstate_element = soup.find("input", {"id": "__VIEWSTATE"})
    viewstate_value = viewstate_element["value"] if viewstate_element else None

    eventvalidation_element = soup.find("input", {"id": "__EVENTVALIDATION"})
    eventvalidation_value = (
        eventvalidation_element["value"] if eventvalidation_element else None
    )
    if not viewstate_value or not eventvalidation_value:
        raise RuntimeError("Promotec response is missing ASP.NET form tokens")

    return {
        "__VIEWSTATE": viewstate_value,
        "__EVENTVALIDATION": eventvalidation_value,
    }


def _is_login_page(html_content: str) -> bool:
    soup = BeautifulSoup(html_content, "html.parser")
    return bool(
        soup.find("input", {"name": "txtUserName"})
        or soup.find("input", {"id": "txtUserName"})
        or soup.find("input", {"name": "txtSysPsw"})
        or soup.find("input", {"id": "txtSysPsw"})
    )


def _get_authenticated_session() -> tuple[requests.Session, dict[str, str]]:
    global _SESSION, _TOKENS
    session = _SESSION
    tokens = _TOKENS
    if session is None or tokens is None:
        session = requests.Session()
        tokens = authenticate(session)
        _SESSION = session
        _TOKENS = tokens
    return session, tokens


def _fetch_lockers_state(
    session: requests.Session, tokens: dict[str, str]
) -> tuple[dict[int, bool], dict[str, str]]:
    payload = {"__EVENTTARGET": "__Page", "__EVENTARGUMENT": "PBArg", **tokens}
    headers = {
        "user-agent": USER_AGENT,
    }

    response = session.post(URL, headers=headers, data=payload, timeout=10)
    if response.status_code == 401 or _is_login_page(response.text):
        raise _SessionExpired
    response.raise_for_status()

    try:
        next_tokens = get_tokens(response.text)
    except RuntimeError as error:
        raise _SessionExpired from error

    html_content = response.text

    soup = BeautifulSoup(html_content, "html.parser")

    locker_buttons = soup.find_all("input", class_="BtnSpecificLocker")

    lockers = {}

    for btn in locker_buttons:
        locker_number = btn.get("value")
        style_attr = btn.get("style", "")

        color_match = re.search(r"background-color:\s*([^;]+)", style_attr)
        color = color_match.group(1) if color_match else "Unknown"

        lockers[locker_number] = color == "Green"

    return lockers, next_tokens


def _clear_session(session: requests.Session) -> None:
    global _SESSION, _TOKENS
    session.close()
    _SESSION = None
    _TOKENS = None


def get_lockers_state() -> dict[int, bool]:
    global _TOKENS
    with _SESSION_LOCK:
        session, tokens = _get_authenticated_session()
        try:
            lockers, next_tokens = _fetch_lockers_state(session, tokens)
        except _SessionExpired:
            _clear_session(session)
            session, tokens = _get_authenticated_session()
            try:
                lockers, next_tokens = _fetch_lockers_state(session, tokens)
            except _SessionExpired as error:
                _clear_session(session)
                raise RuntimeError(
                    "Promotec session expired after reauthentication"
                ) from error

        _TOKENS = next_tokens
        return lockers
