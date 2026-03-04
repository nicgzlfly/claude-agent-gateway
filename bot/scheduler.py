"""
Claude Agent Gateway — Scheduled Task Executor

Triggered by launchd/cron every minute. Reads schedules.yaml,
checks if any task should run at the current time, and if so:
  1. Invokes Claude Code CLI with the task's prompt
  2. Sends the result to Telegram

This script is stateless — it determines what to run purely from
the current time and the schedule configuration.
"""

import logging
import os
import subprocess
from datetime import datetime
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv

# Load config
load_dotenv(Path(__file__).parent / ".env")

WORKSPACE = os.getenv("WORKSPACE_DIR", "")
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("scheduler")


def load_schedules() -> dict:
    """Load task schedules from YAML config."""
    schedules_path = Path(__file__).parent / "schedules.yaml"
    if not schedules_path.exists():
        log.warning(f"schedules.yaml not found at {schedules_path}")
        return {"tasks": []}
    with open(schedules_path) as f:
        data = yaml.safe_load(f) or {}
    return data


def should_run(schedule: dict, now: datetime) -> bool:
    """
    Check if the current time matches the schedule.

    Supported fields:
      - hour (int): must match current hour
      - minute (int): must match current minute
      - weekday (int): must match current weekday (0=Mon, 6=Sun)
      - weekday_range (list[int]): current weekday must be in list
      - monthday (int): must match current day of month
    """
    if "hour" in schedule and now.hour != schedule["hour"]:
        return False
    if "minute" in schedule and now.minute != schedule["minute"]:
        return False
    if "weekday" in schedule and now.weekday() != schedule["weekday"]:
        return False
    if "weekday_range" in schedule and now.weekday() not in schedule["weekday_range"]:
        return False
    if "monthday" in schedule and now.day != schedule["monthday"]:
        return False
    return True


def invoke_claude(prompt: str, timeout: int = 300) -> str:
    """Call Claude Code CLI in non-interactive mode."""
    try:
        result = subprocess.run(
            ["claude", "-p", prompt, "--cwd", WORKSPACE],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        output = result.stdout.strip()
        return output if output else "(Claude returned empty output)"
    except subprocess.TimeoutExpired:
        return f"⚠️ Claude Code timed out (exceeded {timeout}s)."
    except FileNotFoundError:
        return "❌ Claude Code CLI not found."
    except Exception as e:
        return f"❌ Error: {e}"


def send_telegram(text: str):
    """Send a message to the configured Telegram chat."""
    if not BOT_TOKEN or not CHAT_ID:
        log.error("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not configured")
        return

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    max_len = 4000
    for i in range(0, len(text), max_len):
        try:
            resp = requests.post(
                url,
                json={
                    "chat_id": CHAT_ID,
                    "text": text[i : i + max_len],
                    "parse_mode": "Markdown",
                },
                timeout=30,
            )
            if not resp.ok:
                # Retry without Markdown if it fails (in case of formatting issues)
                requests.post(
                    url,
                    json={"chat_id": CHAT_ID, "text": text[i : i + max_len]},
                    timeout=30,
                )
        except Exception as e:
            log.error(f"Failed to send Telegram message: {e}")


def git_sync():
    """Auto-commit and push workspace changes. Fails silently."""
    try:
        subprocess.run(["git", "add", "-A"], cwd=WORKSPACE, capture_output=True, timeout=30)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        subprocess.run(
            ["git", "commit", "-m", f"auto: scheduled task {timestamp}"],
            cwd=WORKSPACE,
            capture_output=True,
            timeout=30,
        )
        subprocess.run(["git", "push"], cwd=WORKSPACE, capture_output=True, timeout=60)
    except Exception as e:
        log.warning(f"git sync failed: {e}")


def main():
    now = datetime.now()
    schedules = load_schedules()
    tasks = schedules.get("tasks", [])

    if not tasks:
        return  # No tasks configured, exit silently

    for task in tasks:
        schedule = task.get("schedule", {})
        if should_run(schedule, now):
            name = task.get("name", "unnamed")
            prompt = task.get("prompt", "")

            if not prompt:
                log.warning(f"Task '{name}' has no prompt, skipping")
                continue

            log.info(f"Running scheduled task: {name}")
            result = invoke_claude(prompt)
            send_telegram(f"⏰ *[{name}]*\n\n{result}")
            git_sync()
            log.info(f"Task '{name}' completed")


if __name__ == "__main__":
    main()
