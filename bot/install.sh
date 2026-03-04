#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== Claude Agent Gateway — Install ==="
echo ""

# 1. Find Python 3.10+ (prefer highest version available)
BASE_PYTHON=""
for py in python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v "$py" &> /dev/null; then
        PY_MAJOR=$("$py" -c "import sys; print(sys.version_info[1])" 2>/dev/null)
        if [ "$PY_MAJOR" -ge 10 ] 2>/dev/null; then
            BASE_PYTHON="$(which "$py")"
            break
        fi
    fi
done
if [ -z "$BASE_PYTHON" ]; then
    echo "❌ Python 3.10+ not found. Please install Python 3.10 or newer."
    exit 1
fi
echo "✅ Python found: $BASE_PYTHON ($($BASE_PYTHON --version))"

# 2. Check Claude Code CLI
if ! command -v claude &> /dev/null; then
    echo "❌ Claude Code CLI not found."
    echo "   Install: https://docs.anthropic.com/en/docs/claude-code"
    echo "   Then log in with your Max subscription."
    exit 1
fi
echo "✅ Claude Code CLI found"

# 3. Set up venv and install Python dependencies
VENV_DIR="${SCRIPT_DIR}/.venv"
if [ ! -d "$VENV_DIR" ]; then
    echo "Creating virtual environment..."
    "$BASE_PYTHON" -m venv "$VENV_DIR"
fi
PYTHON="${VENV_DIR}/bin/python3"
echo "Installing Python dependencies..."
"$PYTHON" -m pip install -r requirements.txt --quiet
echo "✅ Dependencies installed (venv: $VENV_DIR)"

# 4. Check .env
if [ ! -f .env ]; then
    cp .env.example .env
    echo ""
    echo "⚠️  Created bot/.env from template."
    echo "   Please edit bot/.env and fill in:"
    echo "   - TELEGRAM_BOT_TOKEN"
    echo "   - TELEGRAM_CHAT_ID"
    echo "   - ALLOWED_TELEGRAM_IDS"
    echo "   - WORKSPACE_DIR"
    echo ""
    echo "   Then run this script again."
    exit 0
fi

# Source .env to get WORKSPACE_DIR
source .env

if [ -z "$TELEGRAM_BOT_TOKEN" ]; then
    echo "❌ TELEGRAM_BOT_TOKEN is empty in .env"
    exit 1
fi

if [ -z "$WORKSPACE_DIR" ]; then
    echo "❌ WORKSPACE_DIR is empty in .env"
    exit 1
fi

echo "✅ .env configured"
echo "   Workspace: $WORKSPACE_DIR"

# 5. Set up launchd (macOS only)
if [[ "$OSTYPE" == "darwin"* ]]; then
    echo ""
    echo "Setting up macOS launchd services..."

    # Update plist files with actual paths
    GATEWAY_PLIST="$HOME/Library/LaunchAgents/com.claude-agent.gateway.plist"
    SCHEDULER_PLIST="$HOME/Library/LaunchAgents/com.claude-agent.scheduler.plist"

    # Detect PATH and OAUTH token for launchd environment
    CURRENT_PATH="$(echo $PATH)"
    OAUTH_TOKEN="${CLAUDE_CODE_OAUTH_TOKEN:-}"

    # Generate gateway plist
    cat > "$GATEWAY_PLIST" << PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.claude-agent.gateway</string>
    <key>ProgramArguments</key>
    <array>
        <string>${PYTHON}</string>
        <string>${SCRIPT_DIR}/gateway.py</string>
    </array>
    <key>WorkingDirectory</key>
    <string>${SCRIPT_DIR}</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>${CURRENT_PATH}</string>
        <key>HOME</key>
        <string>${HOME}</string>
        <key>CLAUDE_CODE_OAUTH_TOKEN</key>
        <string>${OAUTH_TOKEN}</string>
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>${SCRIPT_DIR}/logs/gateway.log</string>
    <key>StandardErrorPath</key>
    <string>${SCRIPT_DIR}/logs/gateway.error.log</string>
</dict>
</plist>
PLIST

    # Generate scheduler plist
    cat > "$SCHEDULER_PLIST" << PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.claude-agent.scheduler</string>
    <key>ProgramArguments</key>
    <array>
        <string>${PYTHON}</string>
        <string>${SCRIPT_DIR}/scheduler.py</string>
    </array>
    <key>WorkingDirectory</key>
    <string>${SCRIPT_DIR}</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>${CURRENT_PATH}</string>
        <key>HOME</key>
        <string>${HOME}</string>
        <key>CLAUDE_CODE_OAUTH_TOKEN</key>
        <string>${OAUTH_TOKEN}</string>
    </dict>
    <key>StartInterval</key>
    <integer>60</integer>
    <key>StandardOutPath</key>
    <string>${SCRIPT_DIR}/logs/scheduler.log</string>
    <key>StandardErrorPath</key>
    <string>${SCRIPT_DIR}/logs/scheduler.error.log</string>
</dict>
</plist>
PLIST

    # Create logs directory
    mkdir -p "${SCRIPT_DIR}/logs"

    # Load services
    launchctl unload "$GATEWAY_PLIST" 2>/dev/null || true
    launchctl unload "$SCHEDULER_PLIST" 2>/dev/null || true
    launchctl load "$GATEWAY_PLIST"
    launchctl load "$SCHEDULER_PLIST"

    echo "✅ launchd services loaded"
    echo "   Gateway: com.claude-agent.gateway (always running)"
    echo "   Scheduler: com.claude-agent.scheduler (every 60s)"
else
    echo ""
    echo "ℹ️  Non-macOS detected. Please set up manually:"
    echo "   Gateway (keep running): python3 ${SCRIPT_DIR}/gateway.py"
    echo "   Scheduler (every minute): add to crontab:"
    echo "   * * * * * cd ${SCRIPT_DIR} && python3 scheduler.py"
fi

echo ""
echo "=== Installation complete! ==="
echo ""
echo "To check status:"
echo "  launchctl list | grep claude-agent"
echo ""
echo "To stop:"
echo "  launchctl unload ~/Library/LaunchAgents/com.claude-agent.gateway.plist"
echo "  launchctl unload ~/Library/LaunchAgents/com.claude-agent.scheduler.plist"
echo ""
echo "Logs:"
echo "  tail -f ${SCRIPT_DIR}/logs/gateway.log"
echo "  tail -f ${SCRIPT_DIR}/logs/scheduler.log"
