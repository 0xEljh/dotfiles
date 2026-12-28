from __future__ import annotations

import asyncio
import logging
import subprocess

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from .config import Config
from .db import StateDB
from .dev3000_auth import format_credentials, read_credentials, rotate_credentials
from .formatters import format_health_summary
from .providers.aw_hours import check_aw_freshness
from .providers.health import run_all

logger = logging.getLogger(__name__)

HELP_TEXT = """<b>Commands</b>
/status — service health and last digests
/dev3000 [rotate] — sharing credentials (owner private chat)
/t3 [sleeper-service|contents-may-differ] — pairing link (owner private chat)
/help — commands"""


def is_authorized(user_id: int | None, allowed: frozenset[int]) -> bool:
    return user_id is not None and user_id in allowed


def is_private_owner_chat(
    user_id: int | None,
    chat_id: int | None,
    chat_type: str | None,
    default_chat_id: int,
    allowed: frozenset[int],
) -> bool:
    return (
        is_authorized(user_id, allowed)
        and chat_type == "private"
        and chat_id == default_chat_id
        and chat_id == user_id
    )


def _guard(handler):
    async def wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE):
        cfg: Config = context.bot_data["config"]
        user = update.effective_user
        if not is_authorized(user.id if user else None, cfg.allowed_user_ids):
            logger.warning("Ignoring message from unauthorized user: %s", user)
            return
        await handler(update, context)

    return wrapped


@_guard
async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(HELP_TEXT, parse_mode="HTML")


@_guard
async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cfg: Config = context.bot_data["config"]
    results = await asyncio.to_thread(
        run_all,
        cfg.health_units,
        cfg.health_urls,
        cfg.health_disk_paths,
        cfg.health_disk_warning_percent,
        cfg.health_disk_critical_percent,
    )
    results.append(check_aw_freshness(cfg.aw_data_dir, cfg.aw_max_age_hours))
    lines = [format_health_summary(results)]

    db = StateDB(cfg.db_path)
    for kind in ("morning", "health-alert"):
        row = db.last_sent(kind)
        if row:
            lines.append(f"Last {kind}: {row['sent_at']}")
    await update.message.reply_text("\n\n".join(lines))


@_guard
async def cmd_dev3000(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cfg: Config = context.bot_data["config"]
    user = update.effective_user
    chat = update.effective_chat
    if not is_private_owner_chat(
        user.id if user else None,
        chat.id if chat else None,
        chat.type if chat else None,
        cfg.default_chat_id,
        cfg.allowed_user_ids,
    ):
        logger.warning("Ignoring dev3000 credential request outside owner private chat")
        return

    args = [arg.lower() for arg in context.args]
    if args not in ([], ["rotate"]):
        await update.message.reply_text("Usage: /dev3000 [rotate]")
        return

    try:
        if args == ["rotate"]:
            credentials = await asyncio.to_thread(
                rotate_credentials,
                cfg.dev3000_auth_dir,
                cfg.dev3000_username,
                cfg.dev3000_htpasswd_command,
            )
        else:
            credentials = await asyncio.to_thread(
                read_credentials,
                cfg.dev3000_auth_dir,
                cfg.dev3000_username,
            )
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        logger.error("dev3000 credential operation failed: %s", type(exc).__name__)
        await update.message.reply_text("dev-3000 credentials are unavailable.")
        return

    await update.message.reply_text(format_credentials(cfg.dev3000_url, credentials))


async def cmd_t3(update: Update, context: ContextTypes.DEFAULT_TYPE):
    from .t3_pairing import LINK_HOSTS, format_link_message, run_pair_helper

    cfg: Config = context.bot_data["config"]
    user = update.effective_user
    chat = update.effective_chat
    if not is_private_owner_chat(
        user.id if user else None,
        chat.id if chat else None,
        chat.type if chat else None,
        cfg.default_chat_id,
        cfg.allowed_user_ids,
    ):
        logger.warning("Ignoring T3 link request outside owner private chat")
        return

    if len(context.args) > 1 or (context.args and context.args[0] not in LINK_HOSTS):
        await update.message.reply_text("Usage: /t3 [sleeper-service|contents-may-differ]")
        return
    host = context.args[0] if context.args else "sleeper-service"
    try:
        link = await asyncio.to_thread(run_pair_helper, host, "create", cfg.t3_pair_helper)
        await update.message.reply_text(
            format_link_message(host, link), parse_mode="HTML", disable_web_page_preview=True,
        )
    except Exception:
        # Helper and Telegram exceptions can contain the credential-bearing URL.
        logger.error("T3 link request or delivery failed for %s", host)
        try:
            await update.message.reply_text("T3 pairing link unavailable. Try again later.")
        except Exception:
            logger.error("T3 failure reply could not be delivered")


def build_application(cfg: Config) -> Application:
    app = Application.builder().token(cfg.telegram_token).build()
    app.bot_data["config"] = cfg
    app.add_handler(CommandHandler(["start", "help"], cmd_help))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("dev3000", cmd_dev3000))
    app.add_handler(CommandHandler("t3", cmd_t3))
    return app


def run(cfg: Config) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    # httpx logs Telegram Bot API URLs, which contain the bot token in the path.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    app = build_application(cfg)
    logger.info("Starting long-polling daemon")
    app.run_polling(allowed_updates=["message", "callback_query"])
