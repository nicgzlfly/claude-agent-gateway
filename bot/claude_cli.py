"""
Claude Agent Gateway — Common Utilities

Shared functions for gateway.py and scheduler.py:
  - invoke_claude(): Call Claude Code CLI
  - git_sync_async(): Non-blocking git add/commit/push
  - send_telegram(): Send message via Telegram API
"""

import json
import logging
import os
import subprocess
import threading
from datetime import datetime
from pathlib import Path
from typing import Generator

import requests

from config import Config

log = logging.getLogger("claude_cli")


def invoke_claude(prompt: str, timeout: int | None = None) -> str:
    """Call Claude Code CLI in non-interactive mode."""
    if timeout is None:
        timeout = Config.CLAUDE_TIMEOUT
    workspace = Config.WORKSPACE_DIR
    try:
        result = subprocess.run(
            ["claude", "-p", prompt],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=workspace,
        )
        output = result.stdout.strip()
        if not output:
            stderr_preview = result.stderr[:300] if result.stderr else "no stderr"
            output = f"⚠️ Claude returned empty output.\nstderr: {stderr_preview}"
        return output
    except subprocess.TimeoutExpired:
        return f"⚠️ Claude Code timed out (exceeded {timeout}s)."
    except FileNotFoundError:
        return "❌ Claude Code CLI not found. Is it installed and in PATH?"
    except Exception as e:
        return f"❌ Error invoking Claude: {e}"


def invoke_claude_stream(prompt: str, timeout: int | None = None) -> Generator[str, None, None]:
    """Call Claude Code CLI with streaming. Yields accumulated text as each token arrives."""
    if timeout is None:
        timeout = Config.CLAUDE_TIMEOUT
    workspace = Config.WORKSPACE_DIR
    env = os.environ.copy()
    env.pop("CLAUDECODE", None)

    try:
        proc = subprocess.Popen(
            [
                "claude", "-p", prompt,
                "--output-format", "stream-json",
                "--verbose",
                "--include-partial-messages",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=workspace,
            env=env,
        )

        accumulated = ""
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue

            event_type = event.get("type")

            # Token-level incremental streaming via --include-partial-messages
            if event_type == "stream_event":
                inner = event.get("event", {})
                if inner.get("type") == "content_block_delta":
                    delta = inner.get("delta", {})
                    if delta.get("type") == "text_delta":
                        accumulated += delta.get("text", "")
                        yield accumulated

            # Final result as fallback
            elif event_type == "result":
                result_text = event.get("result", "")
                if result_text and result_text != accumulated:
                    yield result_text
                    accumulated = result_text

        proc.wait(timeout=10)

        if not accumulated:
            stderr = proc.stderr.read()[:300] if proc.stderr else ""
            yield f"⚠️ Claude returned empty output.\nstderr: {stderr}"

    except subprocess.TimeoutExpired:
        proc.kill()
        yield f"⚠️ Claude Code timed out (exceeded {timeout}s)."
    except FileNotFoundError:
        yield "❌ Claude Code CLI not found. Is it installed and in PATH?"
    except Exception as e:
        yield f"❌ Error invoking Claude: {e}"


def _git_sync(commit_prefix: str = "auto: sync"):
    """Internal: git add/commit/push. Fails silently."""
    workspace = Config.WORKSPACE_DIR
    try:
        subprocess.run(
            ["git", "add", "-A"],
            cwd=workspace, capture_output=True, timeout=30,
        )
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        subprocess.run(
            ["git", "commit", "-m", f"{commit_prefix} {timestamp}"],
            cwd=workspace, capture_output=True, timeout=30,
        )
        subprocess.run(
            ["git", "push"],
            cwd=workspace, capture_output=True, timeout=60,
        )
    except Exception as e:
        log.warning(f"git sync failed: {e}")


def git_sync_async(commit_prefix: str = "auto: sync"):
    """Run git sync in a background thread (non-blocking)."""
    t = threading.Thread(target=_git_sync, args=(commit_prefix,), daemon=True)
    t.start()


def send_telegram(text: str):
    """Send a message to the configured Telegram chat."""
    token = Config.TELEGRAM_BOT_TOKEN
    chat_id = Config.TELEGRAM_CHAT_ID
    if not token or not chat_id:
        log.error("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not configured")
        return

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    max_len = 4000
    for i in range(0, len(text), max_len):
        chunk = text[i : i + max_len]
        try:
            resp = requests.post(
                url,
                json={"chat_id": chat_id, "text": chunk, "parse_mode": "Markdown"},
                timeout=30,
            )
            if not resp.ok:
                # Retry without Markdown if formatting fails
                requests.post(
                    url,
                    json={"chat_id": chat_id, "text": chunk},
                    timeout=30,
                )
        except Exception as e:
            log.error(f"Failed to send Telegram message: {e}")


# --- Session Management ---

SESSIONS_DIR = Path(Config.WORKSPACE_DIR) / ".claude-sessions" if Config.WORKSPACE_DIR else Path(".claude-sessions")


def get_session_prompt(user_id: str, max_turns: int = 10) -> str:
    """Load recent conversation history for a user, formatted as context."""
    session_file = SESSIONS_DIR / f"{user_id}.jsonl"
    if not session_file.exists():
        return ""

    lines = session_file.read_text().strip().split("\n")
    recent = lines[-max_turns * 2 :]  # each turn = user + assistant

    history = []
    for line in recent:
        try:
            entry = json.loads(line)
            role = entry.get("role", "")
            content = entry.get("content", "")
            if role == "user":
                history.append(f"[用户] {content}")
            elif role == "assistant":
                history.append(f"[助手] {content}")
        except json.JSONDecodeError:
            continue

    if not history:
        return ""
    return "以下是最近的对话历史（仅供参考上下文）:\n" + "\n".join(history) + "\n\n"


def save_to_session(user_id: str, role: str, content: str):
    """Append a conversation entry to the user's session file."""
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    session_file = SESSIONS_DIR / f"{user_id}.jsonl"
    entry = json.dumps(
        {"role": role, "content": content, "ts": datetime.now().isoformat()},
        ensure_ascii=False,
    )
    with open(session_file, "a") as f:
        f.write(entry + "\n")
