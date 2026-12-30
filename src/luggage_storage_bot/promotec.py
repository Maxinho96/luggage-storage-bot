import re

import httpx
from bs4 import BeautifulSoup

from luggage_storage_bot.base_scraper import (
    AuthenticatedScraper,
    SessionExpired,
    get_required_env,
)

URL = "https://client.somee.com/"
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36"


class PromotecScraper(AuthenticatedScraper[dict[str, str], dict[int, bool]]):
    def __init__(self) -> None:
        super().__init__("Promotec", headers={"user-agent": USER_AGENT}, timeout=60)

    async def _authenticate(self, client: httpx.AsyncClient) -> dict[str, str]:
        username = get_required_env("USER_PROMOTEC")
        password = get_required_env("PASSWORD_PROMOTEC")

        response = await client.post(URL)
        response.raise_for_status()

        user_payload = {
            **self._get_tokens(response.text),
            "txtUserName": username,
            "btnSelecUser": "Select",
        }
        user_response = await client.post(URL, data=user_payload)
        user_response.raise_for_status()

        password_payload = {
            **self._get_tokens(user_response.text),
            "txtSysPsw": password,
            "btnSelectSystem_2": "Roma Prati cloud",
        }
        password_response = await client.post(URL, data=password_payload)
        password_response.raise_for_status()

        return self._get_tokens(password_response.text)

    @staticmethod
    def _get_tokens(html_content: str) -> dict[str, str]:
        soup = BeautifulSoup(html_content, "html.parser")
        viewstate_element = soup.find("input", {"id": "__VIEWSTATE"})
        eventvalidation_element = soup.find("input", {"id": "__EVENTVALIDATION"})
        viewstate = viewstate_element.get("value") if viewstate_element else None
        eventvalidation = (
            eventvalidation_element.get("value") if eventvalidation_element else None
        )
        if not viewstate or not eventvalidation:
            raise RuntimeError("Promotec response is missing ASP.NET form tokens")

        return {
            "__VIEWSTATE": viewstate,
            "__EVENTVALIDATION": eventvalidation,
        }

    def _is_login_response(self, response: httpx.Response) -> bool:
        soup = BeautifulSoup(response.text, "html.parser")
        return bool(
            soup.find("input", {"name": "txtUserName"})
            or soup.find("input", {"id": "txtUserName"})
            or soup.find("input", {"name": "txtSysPsw"})
            or soup.find("input", {"id": "txtSysPsw"})
        )

    async def _fetch(
        self, client: httpx.AsyncClient, tokens: dict[str, str]
    ) -> tuple[dict[int, bool], dict[str, str]]:
        payload = {"__EVENTTARGET": "__Page", "__EVENTARGUMENT": "PBArg", **tokens}
        response = await client.post(URL, data=payload)
        self._check_response(response)

        try:
            next_tokens = self._get_tokens(response.text)
        except RuntimeError as error:
            raise SessionExpired from error

        soup = BeautifulSoup(response.text, "html.parser")
        locker_buttons = soup.find_all("input", class_="BtnSpecificLocker")
        lockers = {}
        for button in locker_buttons:
            locker_number = button.get("value")
            style = button.get("style", "")
            color_match = re.search(r"background-color:\s*([^;]+)", style)
            color = color_match.group(1) if color_match else "Unknown"
            lockers[locker_number] = color == "Green"

        return lockers, next_tokens

    async def get_lockers_state(self) -> dict[int, bool]:
        return await self.scrape()


promotec_scraper = PromotecScraper()
