"""
Claude Agent Gateway — Telegram <-> Claude Code CLI Bridge

A lightweight, secure gateway that bridges Telegram messages to Claude Code CLI.
No business logic — pure message relay. All intelligence comes from Claude Code
reading the workspace's CLAUDE.md and files.

Requirements:
  - Claude Code CLI installed and logged in (Max subscription)
  - Telegram Bot token (@BotFather)
  - Python 3.10+
"""

import asyncio
import logging
import os
import subprocess
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
)

# Load config
load_dotenv(Path(__file__).parent / ".env")

WORKSPACE = os.getenv("WORKSPACE_DIR", "")
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
ALLOWED_USERS = [
    uid.strip() for uid in os.getenv("ALLOWED_TELEGRAM_IDS", "").split(",") if uid.strip()
]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("gateway")


def is_authorized(update: Update) -> bool:
    """Check if the user is in the allowed list."""
    user_id = str(update.effective_user.id)
    if not ALLOWED_USERS:
        log.warning("ALLOWED_TELEGRAM_IDS is empty — rejecting all messages")
        return False
    return user_id in ALLOWED_USERS


def invoke_claude(prompt: str, timeout: int = 180) -> str:
    """Call Claude Code CLI in non-interactive mode."""
    try:
        result = subprocess.run(
            ["claude", "-p", prompt, "--cwd", WORKSPACE],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        output = result.stdout.strip()
        if not output:
            stderr_preview = result.stderr[:300] if result.stderr else "no stderr"
            output = f"⚠️ Claude returned empty output.\nstderr: {stderr_preview}"
        return output
    except subprocess.TimeoutExpired:
        return "⚠️ Claude Code timed out (exceeded {timeout}s)."
    except FileNotFoundError:
        return "❌ Claude Code CLI not found. Is it installed and in PATH?"
    except Exception as e:
        return f"❌ Error invoking Claude: {e}"


def git_sync():
    """Auto-commit and push workspace changes. Fails silently."""
    try:
        subprocess.run(
            ["git", "add", "-A"],
            cwd=WORKSPACE,
            capture_output=True,
            timeout=30,
        )
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        subprocess.run(
            ["git", "commit", "-m", f"auto: telegram sync {timestamp}"],
            cwd=WORKSPACE,
            capture_output=True,
            timeout=30,
        )
        subprocess.run(
            ["git", "push"],
            cwd=WORKSPACE,
            capture_output=True,
            timeout=60,
        )
    except Exception as e:
        log.warning(f"git sync failed: {e}")


async def send_response(update: Update, text: str):
    """Send reply, splitting at Telegram's 4096 char limit."""
    git_sync()
    max_len = 4000
    for i in range(0, len(text), max_len):
        await update.message.reply_text(text[i : i + max_len])


# --- Handlers ---


async def cmd_start(update: Update, context):
    """Handle /start command."""
    if not is_authorized(update):
        return
    await update.message.reply_text(
        "🤖 Claude Agent Gateway is running.\n"
        "Send me any message and I'll relay it to Claude Code."
    )


async def handle_text(update: Update, context):
    """Text message -> Claude Code -> reply."""
    if not is_authorized(update):
        return

    user_msg = update.message.text
    log.info(f"Text from {update.effective_user.id}: {user_msg[:80]}...")

    result = invoke_claude(f"用户通过 Telegram 发来消息:\n{user_msg}")
    await send_response(update, result)


async def handle_photo(update: Update, context):
    """Photo message -> save to assets/inbox/ -> Claude Code analyze -> reply."""
    if not is_authorized(update):
        return

    # Ensure inbox directory exists
    inbox = Path(WORKSPACE) / "assets" / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)

    # Download largest photo
    photo = update.message.photo[-1]
    file = await photo.get_file()
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    filename = f"{timestamp}-{photo.file_id[:8]}.jpg"
    filepath = inbox / filename
    await file.download_to_drive(str(filepath))

    caption = update.message.caption or "请分析这张图片"
    log.info(f"Photo from {update.effective_user.id}: {filename}")

    result = invoke_claude(
        f"用户发送了图片，已保存到 {filepath}，用户说: {caption}\n"
        f"请读取这张图片并分析。"
    )
    await send_response(update, result)


async def handle_document(update: Update, context):
    """Document (PDF, etc.) -> save -> Claude Code process -> reply."""
    if not is_authorized(update):
        return

    inbox = Path(WORKSPACE) / "assets" / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)

    doc = update.message.document
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_name = doc.file_name.replace(" ", "-") if doc.file_name else "document"
    filename = f"{timestamp}-{safe_name}"
    filepath = inbox / filename

    file = await doc.get_file()
    await file.download_to_drive(str(filepath))

    caption = update.message.caption or "请处理这个文件"
    log.info(f"Document from {update.effective_user.id}: {filename}")

    result = invoke_claude(
        f"用户发送了文件 {filepath}，文件名: {safe_name}，用户说: {caption}\n"
        f"请读取并处理这个文件。"
    )
    await send_response(update, result)


def main():
    if not BOT_TOKEN:
        log.error("TELEGRAM_BOT_TOKEN not set. Please configure bot/.env")
        return
    if not WORKSPACE:
        log.error("WORKSPACE_DIR not set. Please configure bot/.env")
        return
    if not Path(WORKSPACE).is_dir():
        log.error(f"WORKSPACE_DIR does not exist: {WORKSPACE}")
        return

    log.info(f"Starting Claude Agent Gateway")
    log.info(f"Workspace: {WORKSPACE}")
    log.info(f"Allowed users: {ALLOWED_USERS}")

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))

    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
