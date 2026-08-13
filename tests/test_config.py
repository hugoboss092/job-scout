import pytest

from kwork_scout.config import Settings


def test_loads_settings_from_env_file(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        """IMAP_HOST=imap.example.com
IMAP_USERNAME=user@example.com
IMAP_PASSWORD=mail-secret
TELEGRAM_BOT_TOKEN=bot-secret
TELEGRAM_CHAT_ID=12345
OPENAI_API_KEY=openai-secret
OPENAI_MODEL=gpt-5.6-luna
HH_MAX_PAGES=4
HH_BROWSER_CHANNEL=chrome
KWORK_MAX_PAGES=5
KWORK_BROWSER_CHANNEL=chrome
""",
        encoding="utf-8",
    )

    settings = Settings.load(env_file, environ={})

    assert settings.imap_host == "imap.example.com"
    assert settings.telegram_chat_id == "12345"
    assert settings.openai_model == "gpt-5.6-luna"
    assert settings.hh_search_text == "Python разработчик"
    assert settings.hh_area == "113"
    assert settings.hh_schedule == "remote"
    assert settings.hh_user_agent == "HHScout/0.1 (user@example.com)"
    assert settings.hh_max_pages == 4
    assert settings.hh_browser_channel == "chrome"
    assert settings.kwork_user_agent == "KworkScout/0.1"
    assert settings.kwork_max_pages == 5
    assert settings.kwork_browser_channel == "chrome"


def test_reports_all_missing_required_settings() -> None:
    with pytest.raises(ValueError) as error:
        Settings.load(None, environ={})

    assert "IMAP_HOST" in str(error.value)
    assert "TELEGRAM_BOT_TOKEN" in str(error.value)


def test_rules_mode_does_not_require_openai_key() -> None:
    settings = Settings.load(
        None,
        environ={
            "IMAP_HOST": "imap.example.com",
            "IMAP_USERNAME": "user@example.com",
            "IMAP_PASSWORD": "mail-secret",
            "TELEGRAM_BOT_TOKEN": "bot-secret",
            "TELEGRAM_CHAT_ID": "12345",
        },
    )

    assert settings.analyzer_mode == "rules"
    assert settings.openai_api_key is None
