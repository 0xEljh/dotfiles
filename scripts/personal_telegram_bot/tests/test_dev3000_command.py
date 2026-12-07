import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from personal_telegram_bot import bot
from personal_telegram_bot.dev3000_auth import Dev3000Credentials


def _config():
    return SimpleNamespace(
        allowed_user_ids=frozenset({123, 456}),
        default_chat_id=123,
        dev3000_url="https://dev-3000.0xeljh.com",
        dev3000_username="dev",
        dev3000_auth_dir=Path("/run/dev-3000-auth"),
        dev3000_htpasswd_command="/bin/htpasswd",
    )


def _update(*, user_id=123, chat_id=123, chat_type="private"):
    message = SimpleNamespace(reply_text=AsyncMock())
    return SimpleNamespace(
        effective_user=SimpleNamespace(id=user_id),
        effective_chat=SimpleNamespace(id=chat_id, type=chat_type),
        message=message,
    )


def test_dev3000_returns_credentials_only_in_owner_private_chat(monkeypatch):
    update = _update()
    context = SimpleNamespace(bot_data={"config": _config()}, args=[])
    monkeypatch.setattr(
        bot,
        "read_credentials",
        lambda *_args: Dev3000Credentials("dev", "secret-password"),
    )

    asyncio.run(bot.cmd_dev3000(update, context))

    reply = update.message.reply_text.await_args.args[0]
    assert "https://dev-3000.0xeljh.com" in reply
    assert "Username: dev" in reply
    assert "Password: secret-password" in reply


@pytest.mark.parametrize("requester", [
    {"chat_id": -456, "chat_type": "group"},
    {"user_id": 456, "chat_id": 456},
])
@pytest.mark.parametrize("args", [[], ["rotate"]])
def test_dev3000_ignores_requests_outside_owner_chat(monkeypatch, requester, args):
    update = _update(**requester)
    context = SimpleNamespace(bot_data={"config": _config()}, args=args)
    read = Mock()
    rotate = Mock()
    monkeypatch.setattr(bot, "read_credentials", read)
    monkeypatch.setattr(bot, "rotate_credentials", rotate)

    asyncio.run(bot.cmd_dev3000(update, context))

    read.assert_not_called()
    rotate.assert_not_called()
    update.message.reply_text.assert_not_awaited()


def test_dev3000_rotate_uses_runtime_rotator(monkeypatch):
    update = _update()
    context = SimpleNamespace(bot_data={"config": _config()}, args=["rotate"])
    rotate_calls = []

    def rotate(*args):
        rotate_calls.append(args)
        return Dev3000Credentials("dev", "rotated-password")

    monkeypatch.setattr(bot, "rotate_credentials", rotate)

    asyncio.run(bot.cmd_dev3000(update, context))

    assert rotate_calls == [
        (Path("/run/dev-3000-auth"), "dev", "/bin/htpasswd")
    ]
    assert "Password: rotated-password" in update.message.reply_text.await_args.args[0]
