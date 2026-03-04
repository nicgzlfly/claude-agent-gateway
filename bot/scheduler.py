"""
Claude Agent Gateway — Scheduled Task Executor

Triggered by launchd/cron every minute. Reads schedules.yaml,
checks if any task should run at the current time, and if so:
  1. Acquires a file lock (prevents overlapping runs)
  2. Invokes Claude Code CLI with the task's prompt
  3. Sends the result to Telegram

This script is stateless — it determines what to run purely from
the current time and the schedule configuration.
"""

import fcntl
import logging
import sys
from datetime import datetime
from pathlib import Path

import yaml

from config import Config
from claude_cli import invoke_claude, git_sync_async, send_telegram

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("scheduler")

LOCK_FILE = Path(__file__).parent / "logs" / ".scheduler.lock"


def acquire_lock():
    """Acquire exclusive file lock. Returns file handle or None if already locked."""
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    fh = open(LOCK_FILE, "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fh
    except OSError:
        fh.close()
        return None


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
    """Check if the current time matches the schedule."""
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


def main():
    # Validate config
    errors = Config.validate()
    if errors:
        for e in errors:
            log.error(f"Config error: {e}")
        sys.exit(1)

    # File lock to prevent overlapping runs
    lock_fh = acquire_lock()
    if lock_fh is None:
        log.info("Another scheduler instance is running, skipping")
        return

    try:
        now = datetime.now()
        schedules = load_schedules()
        tasks = schedules.get("tasks", [])

        if not tasks:
            return

        for task in tasks:
            schedule = task.get("schedule", {})
            if should_run(schedule, now):
                name = task.get("name", "unnamed")
                prompt = task.get("prompt", "")

                if not prompt:
                    log.warning(f"Task '{name}' has no prompt, skipping")
                    continue

                log.info(f"Running scheduled task: {name}")
                result = invoke_claude(prompt, timeout=Config.CLAUDE_SCHEDULER_TIMEOUT)
                send_telegram(f"⏰ *[{name}]*\n\n{result}")
                git_sync_async(commit_prefix=f"auto: scheduled [{name}]")
                log.info(f"Task '{name}' completed")
    finally:
        fcntl.flock(lock_fh, fcntl.LOCK_UN)
        lock_fh.close()


if __name__ == "__main__":
    main()
