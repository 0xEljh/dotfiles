from dataclasses import replace

import personal_telegram_bot.digests as digests
from personal_telegram_bot.config import Config


def make_config(tmp_path, **overrides):
    """Config on temporary paths, with no service or URL checks."""
    cfg = Config.from_env({
        "TELEGRAM_BOT_TOKEN": "tok",
        "TELEGRAM_DEFAULT_CHAT_ID": "1",
        "BOT_STATE_DB": str(tmp_path / "state.sqlite3"),
        "LIFE_DB": str(tmp_path / "life.sqlite3"),
        "AW_DATA_DIR": str(tmp_path),
        "HEALTH_SYSTEMD_UNITS": "",
        "HEALTH_HTTP_URLS": "",
    })
    return replace(cfg, **overrides)


def capture_sends(monkeypatch):
    sent = []
    monkeypatch.setattr(
        digests,
        "send_message",
        lambda token, chat, text, parse_mode=None: sent.append(text) or 99,
    )
    return sent
