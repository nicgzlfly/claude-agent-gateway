"""
Claude Agent Gateway — Configuration

Loads settings from .env file and provides defaults.
"""

import os
import shutil
from pathlib import Path

from dotenv import load_dotenv

# Load .env from bot/ directory
load_dotenv(Path(__file__).parent / ".env")


class Config:
    """Gateway configuration loaded from environment variables."""

    # Telegram
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")
    ALLOWED_TELEGRAM_IDS: list[str] = [
        uid.strip()
        for uid in os.getenv("ALLOWED_TELEGRAM_IDS", "").split(",")
        if uid.strip()
    ]

    # Workspace
    WORKSPACE_DIR: str = os.getenv("WORKSPACE_DIR", "")

    # Claude Code CLI
    CLAUDE_TIMEOUT: int = int(os.getenv("CLAUDE_TIMEOUT", "180"))
    CLAUDE_SCHEDULER_TIMEOUT: int = int(os.getenv("CLAUDE_SCHEDULER_TIMEOUT", "300"))

    @classmethod
    def validate(cls) -> list[str]:
        """Check required config. Returns list of error messages (empty = OK)."""
        errors = []

        # Telegram
        if not cls.TELEGRAM_BOT_TOKEN:
            errors.append("TELEGRAM_BOT_TOKEN is not set")
        if not cls.ALLOWED_TELEGRAM_IDS:
            errors.append("ALLOWED_TELEGRAM_IDS is not set (no users can interact)")

        # Workspace
        if not cls.WORKSPACE_DIR:
            errors.append("WORKSPACE_DIR is not set")
        else:
            ws = Path(cls.WORKSPACE_DIR)
            if not ws.is_dir():
                errors.append(f"WORKSPACE_DIR does not exist: {cls.WORKSPACE_DIR}")
            elif not os.access(cls.WORKSPACE_DIR, os.R_OK | os.W_OK):
                errors.append(f"WORKSPACE_DIR is not readable/writable: {cls.WORKSPACE_DIR}")
            if not (ws / ".git").is_dir():
                errors.append(f"WORKSPACE_DIR is not a git repo (no .git/): {cls.WORKSPACE_DIR}")

        # Claude CLI
        if not shutil.which("claude"):
            errors.append("claude CLI not found in PATH")

        return errors
