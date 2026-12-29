# Luggage Storage Bot — Agent Instructions

Telegram bot that monitors a cloud-based locker management system and sends real-time status updates to designated managers.

## Architecture

| File | Responsibility |
|------|---------------|
| [`src/luggage_storage_bot/bot.py`](src/luggage_storage_bot/bot.py) | Telegram bot setup, job queue, message formatting and delivery |
| [`src/luggage_storage_bot/base_scraper.py`](src/luggage_storage_bot/base_scraper.py) | Shared async HTTP session, authentication lifecycle, and retry handling |
| [`src/luggage_storage_bot/promotec.py`](src/luggage_storage_bot/promotec.py) | Promotec locker-state authentication and HTML scraping |
| [`src/luggage_storage_bot/baggy.py`](src/luggage_storage_bot/baggy.py) | Baggy authentication and monthly revenue retrieval |

**Data flow**: `promotec.py` scrapes locker state and `baggy.py` retrieves monthly revenue → `bot.py` compares against previous values → sends Telegram messages only when values change.

Global state in `bot.py` tracks previous locker state and revenue to detect changes:
```python
last_lockers_state: dict[int, bool] = {}
last_lockers_amount = None
```

## Commands

```bash
make install        # uv sync — install dependencies
make deploy          # deploy to DietPi.local over SSH
make run            # run the bot
make check          # ruff format --check + ruff check (run before committing)
make format         # ruff format — auto-format code
make lint           # ruff check — lint only
make lock           # uv lock — lock dependencies
make update         # uv lock --upgrade — upgrade dependencies
```

The project uses `uv` for package management. Always use `uv` (not pip) to manage packages.

## Deployment

Run `make deploy` to deploy to `DietPi.local` over SSH as the `dietpi` user. The deployment script aligns the checkout to the remote's default branch, installs or updates `uv`, runs `make install`, copies the local `.env` into the remote checkout, installs `dietpi-autostart.sh` in DietPi's autostart location, and reboots the Raspberry Pi.

`dietpi-autostart.sh` is installed as `/var/lib/dietpi/dietpi-autostart/custom.sh` and starts the bot when DietPi boots.

## Environment Variables

All required at runtime — no defaults:

| Variable | Purpose |
|----------|---------|
| `TOKEN` | Telegram bot token |
| `MAX_ID` | Telegram chat ID for Max |
| `ANNA_ID` | Telegram chat ID for Anna |
| `USER_PROMOTEC` | Username for `client.somee.com` |
| `PASSWORD_PROMOTEC` | Password for `client.somee.com` |
| `USER_BAGGY` | Username for `www.baggylockers.com` |
| `PASSWORD_BAGGY` | Password for `www.baggylockers.com` |

## Key Constraints

- **Python `>=3.15`** — Python 3.15 is the current minimum supported version.
- `python-telegram-bot` uses the async `Application` and `JobQueue` APIs.
- `promotec.py` handles a 3-step ASP.NET form auth flow (VIEWSTATE + EVENTVALIDATION tokens); changing the flow order will break authentication.
- Messages are in Italian (e.g., `"Stato locker aggiornato"`, `"Incassi aggiornati"`).
- Job interval is 5 minutes (`interval=60 * 5`).
