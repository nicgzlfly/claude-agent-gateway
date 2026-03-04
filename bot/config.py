"""
Claude Agent Gateway — Configuration

Loads settings from .env file and provides defaults.
"""

import os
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
        """Check required config. Returns list of error messages."""
        errors = []
        if not cls.TELEGRAM_BOT_TOKEN:
            errors.append("TELEGRAM_BOT_TOKEN is not set")
        if not cls.WORKSPACE_DIR:
            errors.append("WORKSPACE_DIR is not set")
        if not Path(cls.WORKSPACE_DIR).is_dir():
            errors.append(f"WORKSPACE_DIR does not exist: {cls.WORKSPACE_DIR}")
        if not cls.ALLOWED_TELEGRAM_IDS:
            errors.append("ALLOWED_TELEGRAM_IDS is not set (no users can interact)")
        return errors
