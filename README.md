# Claude Agent Gateway

Telegram <-> Claude Code CLI 通用网关框架。

将 Telegram 消息桥接到 Claude Code CLI，支持定时任务、会话管理、自动 Git 同步。

## 架构

```
用户 (Telegram / Claude Code)
        │
        ▼
┌─────────────────────────────┐
│  Claude Agent Gateway       │  ← 本地运行
│  (Telegram Bot + Scheduler) │
└───────────┬─────────────────┘
            │ claude -p "..."
            ▼
┌─────────────────────────────┐
│  Claude Code CLI (Max 订阅)  │  ← AI 大脑
│  读写仓库文件 + 分析         │
└───────────┬─────────────────┘
            │ git push
            ▼
┌─────────────────────────────┐
│  GitHub Private Repo         │  ← 持久化
└─────────────────────────────┘
```

## 特性

- **纯消息桥接** — Bot 无业务逻辑，所有智能来自 Claude Code
- **定时任务** — YAML 配置驱动，支持小时/分钟/周几/月日匹配
- **会话管理** — 每用户独立会话历史，支持多轮对话上下文
- **并发控制** — asyncio.Lock 确保一次只运行一个 Claude 调用
- **锁文件去重** — scheduler 防止上次任务没跑完又触发
- **异步 Git** — 后台线程 git sync，不阻塞消息回复
- **健康检查** — `/status` 命令查看系统状态

## 项目结构

```
├── CLAUDE.md              # AI 助手工作空间指令（自定义）
├── bot/
│   ├── gateway.py         # Telegram ↔ Claude Code 桥接
│   ├── scheduler.py       # 定时任务执行器
│   ├── claude_cli.py      # 公共模块（CLI 调用、git sync、Telegram API、会话管理）
│   ├── config.py          # 配置管理 + 验证
│   ├── install.sh         # macOS 安装脚本（launchd）
│   ├── schedules.yaml     # 定时任务配置
│   ├── requirements.txt   # Python 依赖
│   └── .env.example       # 环境变量模板
└── .claude-sessions/      # 会话历史（自动生成）
```

## 部署

### 前置条件
- macOS 10.15+ (或任何 Unix 系统)
- Python 3.10+
- [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code) 已安装并登录 Max 订阅
- Telegram Bot Token（通过 [@BotFather](https://t.me/BotFather) 创建）

### 安装

```bash
cd bot
./install.sh
# 编辑 .env 填入配置
vim .env
# 再次运行加载 launchd 服务
./install.sh
```

### 获取 Telegram 配置
1. 向 [@BotFather](https://t.me/BotFather) 发 `/newbot` → 获取 **Bot Token**
2. 向 [@userinfobot](https://t.me/userinfobot) 发消息 → 获取 **Chat ID** 和 **User ID**

### 环境变量

| 变量 | 必填 | 说明 |
|------|------|------|
| `TELEGRAM_BOT_TOKEN` | ✅ | Telegram Bot Token |
| `TELEGRAM_CHAT_ID` | ✅ | 定时任务推送目标 Chat ID |
| `ALLOWED_TELEGRAM_IDS` | ✅ | 逗号分隔的授权用户 ID |
| `WORKSPACE_DIR` | ✅ | 工作空间绝对路径（Git 仓库） |
| `CLAUDE_TIMEOUT` | | 普通命令超时秒数（默认 180） |
| `CLAUDE_SCHEDULER_TIMEOUT` | | 定时任务超时秒数（默认 300） |

### 服务管理

```bash
# 查看状态
launchctl list | grep claude-agent

# 查看日志
tail -f bot/logs/gateway.log
tail -f bot/logs/scheduler.log

# 停止
launchctl unload ~/Library/LaunchAgents/com.claude-agent.gateway.plist
launchctl unload ~/Library/LaunchAgents/com.claude-agent.scheduler.plist
```

## 使用

在 Telegram 中直接发送消息，Gateway 会转发给 Claude Code 处理。

### 命令
- `/start` — 检查 Bot 是否在线
- `/status` — 查看系统健康状态

### 定时任务
编辑 `bot/schedules.yaml` 配置定时任务，参考文件中的注释示例。

## 自定义

1. 编辑 `CLAUDE.md` — 定义 AI 助手的角色和行为
2. 编辑 `bot/schedules.yaml` — 配置定时任务
3. 在工作空间中添加文件 — Claude Code 可以读写所有文件
