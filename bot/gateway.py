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
import shutil
from datetime import datetime
from pathlib import Path

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
)

from config import Config
from claude_cli import (
    invoke_claude,
    git_sync_async,
    get_session_prompt,
    save_to_session,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("gateway")

# Concurrency lock — only one Claude invocation at a time
_claude_lock = asyncio.Lock()


def is_authorized(update: Update) -> bool:
    """Check if the user is in the allowed list."""
    user_id = str(update.effective_user.id)
    if not Config.ALLOWED_TELEGRAM_IDS:
        log.warning("ALLOWED_TELEGRAM_IDS is empty — rejecting all messages")
        return False
    return user_id in Config.ALLOWED_TELEGRAM_IDS


async def send_response(update: Update, text: str):
    """Send reply, splitting at Telegram's 4096 char limit. Git sync in background."""
    git_sync_async(commit_prefix="auto: telegram sync")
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
        "Send me any message and I'll relay it to Claude Code.\n"
        "Use /status to check system health."
    )


async def cmd_status(update: Update, context):
    """Handle /status — health check."""
    if not is_authorized(update):
        return

    lines = ["📊 *Gateway Status*\n"]

    # Claude CLI
    claude_path = shutil.which("claude")
    lines.append(f"• Claude CLI: {'✅ ' + claude_path if claude_path else '❌ not found'}")

    # Workspace
    ws = Path(Config.WORKSPACE_DIR)
    if ws.is_dir():
        lines.append(f"• Workspace: ✅ {Config.WORKSPACE_DIR}")
    else:
        lines.append(f"• Workspace: ❌ {Config.WORKSPACE_DIR}")

    # Git
    git_dir = ws / ".git"
    lines.append(f"• Git repo: {'✅' if git_dir.is_dir() else '❌ no .git/'}")

    # Scheduler last run
    scheduler_log = Path(__file__).parent / "logs" / "scheduler.log"
    if scheduler_log.exists():
        import os
        mtime = datetime.fromtimestamp(os.path.getmtime(scheduler_log))
        lines.append(f"• Scheduler log: last modified {mtime.strftime('%Y-%m-%d %H:%M')}")
    else:
        lines.append("• Scheduler log: not found")

    # Lock status
    lines.append(f"• Claude lock: {'🔒 busy' if _claude_lock.locked() else '🟢 free'}")

    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def handle_text(update: Update, context):
    """Text message -> Claude Code -> reply."""
    if not is_authorized(update):
        return

    user_id = str(update.effective_user.id)
    user_msg = update.message.text
    log.info(f"Text from {user_id}: {user_msg[:80]}...")

    if _claude_lock.locked():
        await update.message.reply_text("⏳ Claude is processing another request, please wait...")

    async with _claude_lock:
        # Build prompt with session context
        session_ctx = get_session_prompt(user_id)
        prompt = f"{session_ctx}用户通过 Telegram 发来消息:\n{user_msg}"

        result = await asyncio.get_event_loop().run_in_executor(None, invoke_claude, prompt)

        # Save to session
        save_to_session(user_id, "user", user_msg)
        save_to_session(user_id, "assistant", result[:2000])

        await send_response(update, result)


async def handle_photo(update: Update, context):
    """Photo message -> save to assets/inbox/ -> Claude Code analyze -> reply."""
    if not is_authorized(update):
        return

    inbox = Path(Config.WORKSPACE_DIR) / "assets" / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)

    photo = update.message.photo[-1]
    file = await photo.get_file()
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    filename = f"{timestamp}-{photo.file_id[:8]}.jpg"
    filepath = inbox / filename
    await file.download_to_drive(str(filepath))

    caption = update.message.caption or "请分析这张图片"
    user_id = str(update.effective_user.id)
    log.info(f"Photo from {user_id}: {filename}")

    async with _claude_lock:
        result = await asyncio.get_event_loop().run_in_executor(
            None, invoke_claude,
            f"用户发送了图片，已保存到 {filepath}，用户说: {caption}\n请读取这张图片并分析。",
        )
        save_to_session(user_id, "user", f"[图片] {caption}")
        save_to_session(user_id, "assistant", result[:2000])
        await send_response(update, result)


async def handle_document(update: Update, context):
    """Document (PDF, etc.) -> save -> Claude Code process -> reply."""
    if not is_authorized(update):
        return

    inbox = Path(Config.WORKSPACE_DIR) / "assets" / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)

    doc = update.message.document
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_name = doc.file_name.replace(" ", "-") if doc.file_name else "document"
    filename = f"{timestamp}-{safe_name}"
    filepath = inbox / filename

    file = await doc.get_file()
    await file.download_to_drive(str(filepath))

    caption = update.message.caption or "请处理这个文件"
    user_id = str(update.effective_user.id)
    log.info(f"Document from {user_id}: {filename}")

    async with _claude_lock:
        result = await asyncio.get_event_loop().run_in_executor(
            None, invoke_claude,
            f"用户发送了文件 {filepath}，文件名: {safe_name}，用户说: {caption}\n请读取并处理这个文件。",
        )
        save_to_session(user_id, "user", f"[文件: {safe_name}] {caption}")
        save_to_session(user_id, "assistant", result[:2000])
        await send_response(update, result)


def main():
    errors = Config.validate()
    if errors:
        for e in errors:
            log.error(f"Config error: {e}")
        log.error("Fix the above errors in bot/.env and retry.")
        return

    log.info("Starting Claude Agent Gateway")
    log.info(f"Workspace: {Config.WORKSPACE_DIR}")
    log.info(f"Allowed users: {Config.ALLOWED_TELEGRAM_IDS}")

    app = Application.builder().token(Config.TELEGRAM_BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))

    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
