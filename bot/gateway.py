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
from telegram.constants import ChatAction

from claude_cli import (
    invoke_claude,
    invoke_claude_stream,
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


async def _stream_claude_to_telegram(update: Update, prompt: str) -> str:
    """Run Claude with streaming, push drafts to Telegram in real-time via sendMessageDraft."""
    import random
    import time

    chat_id = update.effective_chat.id
    draft_id = random.randint(1, 2**31 - 1)
    loop = asyncio.get_event_loop()
    queue: asyncio.Queue[str | None] = asyncio.Queue()

    def _run_stream():
        """Producer: run Claude CLI stream, put chunks into queue."""
        for text in invoke_claude_stream(prompt):
            queue.put_nowait(text)
        queue.put_nowait(None)  # sentinel

    # Start streaming in background thread
    loop.run_in_executor(None, _run_stream)

    result_text = ""
    last_draft_time = 0.0
    draft_interval = 0.5
    draft_count = 0
    use_draft = True
    bot = update.get_bot()
    pending_draft: asyncio.Task | None = None

    async def _send_draft(text: str):
        try:
            await bot.send_message_draft(chat_id=chat_id, draft_id=draft_id, text=text)
        except Exception as e:
            log.warning(f"sendMessageDraft failed: {e}")

    while True:
        try:
            chunk = await asyncio.wait_for(queue.get(), timeout=Config.CLAUDE_TIMEOUT)
        except asyncio.TimeoutError:
            result_text = result_text or f"⚠️ Claude Code timed out (exceeded {Config.CLAUDE_TIMEOUT}s)."
            break

        if chunk is None:
            break

        result_text = chunk
        now = time.time()

        # Fire-and-forget draft: don't block queue consumption
        if use_draft and now - last_draft_time >= draft_interval:
            # Wait for previous draft to finish before sending new one
            if pending_draft and not pending_draft.done():
                continue  # skip this draft, previous still in flight
            pending_draft = asyncio.create_task(_send_draft(result_text[:4000]))
            last_draft_time = now
            draft_count += 1

    # Wait for last in-flight draft, then send final state
    if pending_draft:
        await pending_draft
    if use_draft and result_text:
        await _send_draft(result_text[:4000])
        draft_count += 1

    log.info(f"Stream done: {len(result_text)} chars, {draft_count} drafts sent")

    # Finalize: send the actual message (replaces draft bubble)
    if not result_text:
        result_text = "⚠️ Claude returned empty output."

    max_len = 4000
    await update.message.reply_text(result_text[:max_len])
    for i in range(max_len, len(result_text), max_len):
        await update.message.reply_text(result_text[i : i + max_len])

    return result_text


async def handle_text(update: Update, context):
    """Text message -> Claude Code -> reply (streaming)."""
    if not is_authorized(update):
        return

    user_id = str(update.effective_user.id)
    user_msg = update.message.text
    log.info(f"Text from {user_id}: {user_msg[:80]}...")

    if _claude_lock.locked():
        await update.message.reply_text("⏳ Claude is processing another request, please wait...")

    async with _claude_lock:
        session_ctx = get_session_prompt(user_id)
        prompt = f"{session_ctx}用户通过 Telegram 发来消息:\n{user_msg}"

        result = await _stream_claude_to_telegram(update, prompt)

        save_to_session(user_id, "user", user_msg)
        save_to_session(user_id, "assistant", result[:2000])

        git_sync_async(commit_prefix="auto: telegram sync")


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
        prompt = f"用户发送了图片，已保存到 {filepath}，用户说: {caption}\n请读取这张图片并分析。"
        result = await _stream_claude_to_telegram(update, prompt)
        save_to_session(user_id, "user", f"[图片] {caption}")
        save_to_session(user_id, "assistant", result[:2000])
        git_sync_async(commit_prefix="auto: telegram sync")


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
        prompt = f"用户发送了文件 {filepath}，文件名: {safe_name}，用户说: {caption}\n请读取并处理这个文件。"
        result = await _stream_claude_to_telegram(update, prompt)
        save_to_session(user_id, "user", f"[文件: {safe_name}] {caption}")
        save_to_session(user_id, "assistant", result[:2000])
        git_sync_async(commit_prefix="auto: telegram sync")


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
