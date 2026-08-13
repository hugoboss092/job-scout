import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


_REQUIRED = (
    "IMAP_HOST",
    "IMAP_USERNAME",
    "IMAP_PASSWORD",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
)


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


@dataclass(frozen=True)
class Settings:
    imap_host: str
    imap_username: str
    imap_password: str
    telegram_bot_token: str
    telegram_chat_id: str
    openai_api_key: str | None = None
    analyzer_mode: str = "rules"
    imap_port: int = 993
    imap_folder: str = "INBOX"
    openai_model: str = "gpt-5.6-terra"
    database_path: Path = Path("data/kwork-scout.db")
    poll_interval_seconds: int = 180
    hh_search_text: str = "Python разработчик"
    hh_area: str | None = "113"
    hh_schedule: str | None = "remote"
    hh_salary: int | None = None
    hh_per_page: int = 20
    hh_user_agent: str = "HHScout/0.1"
    hh_access_token: str | None = None
    hh_poll_interval_seconds: int = 300
    hh_max_pages: int = 3
    hh_browser_channel: str = "chrome"
    kwork_user_agent: str = "KworkScout/0.1"
    kwork_max_pages: int = 3
    kwork_browser_channel: str = "chrome"

    @classmethod
    def load(
        cls,
        env_file: str | Path | None = ".env",
        environ: Mapping[str, str] | None = None,
    ) -> "Settings":
        values = _read_env_file(Path(env_file)) if env_file is not None else {}
        values.update(dict(os.environ if environ is None else environ))
        missing = [key for key in _REQUIRED if not values.get(key)]
        if missing:
            raise ValueError(
                "Не заданы обязательные настройки: " + ", ".join(missing)
            )
        analyzer_mode = values.get("ANALYZER_MODE", "rules").casefold()
        if analyzer_mode not in {"rules", "openai"}:
            raise ValueError("ANALYZER_MODE должен быть rules или openai")
        if analyzer_mode == "openai" and not values.get("OPENAI_API_KEY"):
            raise ValueError("Для ANALYZER_MODE=openai требуется OPENAI_API_KEY")
        return cls(
            imap_host=values["IMAP_HOST"],
            imap_username=values["IMAP_USERNAME"],
            imap_password=values["IMAP_PASSWORD"],
            telegram_bot_token=values["TELEGRAM_BOT_TOKEN"],
            telegram_chat_id=values["TELEGRAM_CHAT_ID"],
            openai_api_key=values.get("OPENAI_API_KEY") or None,
            analyzer_mode=analyzer_mode,
            imap_port=int(values.get("IMAP_PORT", "993")),
            imap_folder=values.get("IMAP_FOLDER", "INBOX"),
            openai_model=values.get("OPENAI_MODEL", "gpt-5.6-terra"),
            database_path=Path(values.get("SCOUT_DB_PATH", "data/kwork-scout.db")),
            poll_interval_seconds=int(values.get("POLL_INTERVAL_SECONDS", "180")),
            hh_search_text=values.get("HH_SEARCH_TEXT", "Python разработчик"),
            hh_area=values.get("HH_AREA", "113") or None,
            hh_schedule=values.get("HH_SCHEDULE", "remote") or None,
            hh_salary=(int(values["HH_SALARY"]) if values.get("HH_SALARY") else None),
            hh_per_page=int(values.get("HH_PER_PAGE", "20")),
            hh_user_agent=values.get(
                "HH_USER_AGENT", f"HHScout/0.1 ({values['IMAP_USERNAME']})"
            ),
            hh_access_token=values.get("HH_ACCESS_TOKEN") or None,
            hh_poll_interval_seconds=int(values.get("HH_POLL_INTERVAL_SECONDS", "300")),
            hh_max_pages=int(values.get("HH_MAX_PAGES", "3")),
            hh_browser_channel=values.get("HH_BROWSER_CHANNEL", "chrome"),
            kwork_user_agent=values.get("KWORK_USER_AGENT", "KworkScout/0.1"),
            kwork_max_pages=int(values.get("KWORK_MAX_PAGES", "3")),
            kwork_browser_channel=values.get("KWORK_BROWSER_CHANNEL", "chrome"),
        )
