import re
from urllib.parse import quote, unquote, urlparse

import httpx
from bs4 import BeautifulSoup

from luggage_storage_bot.base_scraper import AuthenticatedScraper, get_required_env

URL = "https://www.baggylockers.com"
LOGIN_URL = f"{URL}/accedi/"
DASHBOARD_URL = f"{URL}/area-riservata/"
RESERVATIONS_URL = f"{URL}/api/affiliates/depositi"
DEPOSIT_PATH = re.compile(r"(?:^|/)area-riservata/depositi/([^/]+)/?$")


class BaggyScraper(AuthenticatedScraper[None, float]):
    def __init__(self) -> None:
        super().__init__("Baggy")

    async def _authenticate(self, client: httpx.AsyncClient) -> None:
        username = get_required_env("USER_BAGGY")
        password = get_required_env("PASSWORD_BAGGY")

        response = await client.get(LOGIN_URL)
        response.raise_for_status()
        response = await client.post(
            f"{URL}/api/affiliates/login",
            json={"username": username, "password": password},
            headers={"Origin": URL, "Referer": LOGIN_URL},
        )
        response.raise_for_status()

        login_result = response.json()
        if (
            not isinstance(login_result, dict)
            or login_result.get("success") is not True
        ):
            raise RuntimeError("Baggy authentication failed")

    def _is_login_response(self, response: httpx.Response) -> bool:
        return response.url.path.rstrip("/").split("/")[-1] == "accedi"

    @staticmethod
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

    @staticmethod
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

    async def _fetch(
        self, client: httpx.AsyncClient, _state: None
    ) -> tuple[float, None]:
        dashboard_response = await client.get(DASHBOARD_URL)
        self._check_response(dashboard_response)
        deposit_ids = self._get_assigned_deposit_ids(dashboard_response.text)

        total_cents = 0
        for deposit_id in deposit_ids:
            response = await client.get(
                f"{RESERVATIONS_URL}/{quote(deposit_id, safe='')}/reservations",
                params={"from": "", "to": ""},
            )
            self._check_response(response)

            report_response = response.json()
            if not isinstance(report_response, dict) or not isinstance(
                report_response.get("report"), dict
            ):
                raise TypeError("Baggy returned an invalid reservation report")
            total_cents += self._get_report_amount_cents(report_response["report"])

        return total_cents / 100, None

    async def get_lockers_amount(self) -> float:
        return await self.scrape()


baggy_scraper = BaggyScraper()
