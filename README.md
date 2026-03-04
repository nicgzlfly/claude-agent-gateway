# Investload

个人投资体系 + AI 投资助理平台

基于 **Claude Code (Max 订阅)** + **Telegram Bot** + **GitHub 私人仓库** 构建的个人投资管理系统。

## 架构

```
用户 (Telegram / Claude Code / Claude.ai)
        │
        ▼
┌─────────────────────────────┐
│  Claude Agent Gateway       │  ← Mac 本地运行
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
│  GitHub Private Repo         │  ← 知识库 + 持久化
│  (本仓库)                    │
└─────────────────────────────┘
```

**三层交互模式：**
- **Telegram** — 日常/移动端（快速记录、接收推送、论点提醒）
- **Claude Code** — 深度分析（策略开发、回测、复杂推演）
- **Claude.ai Projects** — 长篇研究（年度框架、宏观思考）

## 项目结构

```
Investload/
├── CLAUDE.md              # AI 助手系统指令
├── bot/                   # Part 1: Claude Agent Gateway (通用框架)
│   ├── gateway.py         #   Telegram ↔ Claude Code 桥接
│   ├── scheduler.py       #   定时任务执行器
│   └── schedules.yaml     #   定时任务配置
├── journal/               # 交易日志（情绪 + 纪律）
├── trades/                # 交易记录（YAML）
├── thesis/                # 宏观论点追踪
│   ├── active/            #   活跃论点（AI 定时检查）
│   └── frameworks/        #   年度大框架
├── watchlist/             # 观察列表
├── insights/              # 知识库
│   ├── tweets/            #   推文归档
│   ├── news/              #   新闻
│   └── ideas/             #   交易想法
├── strategies/            # 策略
│   └── my-system.md       #   我的交易体系
├── assets/                # 图片/PDF
├── performance/           # 绩效追踪
├── reference/             # 参考资料
└── templates/             # 文件模板
```

## 部署指南 (Mac)

### 前置条件
- macOS 10.15+
- Python 3.10+
- [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code) 已安装并登录 Max 订阅
- Telegram Bot Token（通过 [@BotFather](https://t.me/BotFather) 创建）

### 安装步骤

```bash
# 1. 克隆仓库
git clone <your-repo-url> ~/Investload
cd ~/Investload

# 2. 运行安装脚本
cd bot
./install.sh

# 3. 编辑配置
vim .env
# 填入: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, ALLOWED_TELEGRAM_IDS, WORKSPACE_DIR

# 4. 再次运行安装（加载 launchd 服务）
./install.sh
```

### 获取 Telegram 配置
1. 向 [@BotFather](https://t.me/BotFather) 发送 `/newbot` → 获取 **Bot Token**
2. 向 [@userinfobot](https://t.me/userinfobot) 发送任意消息 → 获取你的 **Chat ID** 和 **User ID**

### 服务管理
```bash
# 查看状态
launchctl list | grep claude-agent

# 查看日志
tail -f bot/logs/gateway.log
tail -f bot/logs/scheduler.log

# 停止服务
launchctl unload ~/Library/LaunchAgents/com.claude-agent.gateway.plist
launchctl unload ~/Library/LaunchAgents/com.claude-agent.scheduler.plist
```

## 使用方式

### Telegram 命令
```
记录交易 做空NVDA put 920 止损930    → 创建交易记录
保存推文 [粘贴内容/URL]              → 归档推文并提取机会信号
新论点 黄金历史性见顶                → 创建论点追踪文件
论点检查                             → 查看所有活跃论点状态
今日复盘                             → 生成每日总结
机会扫描                             → 汇总近期交易机会
大框架                               → 回顾年度思考
```

### 定时推送
| 推送 | 时间 | 内容 |
|------|------|------|
| 美股收盘汇总 | 每日 05:30 (UTC+8) | NASDAQ/SPX/VIX + 关注标的 |
| 推特早报 | 每日 08:00 | 近期推文摘要 |
| 论点提醒 | 每日 09:00 | 活跃论点状态检查 |
| 周度总结 | 每周六 10:00 | 本周交易+纪律汇总 |
| 月度回顾 | 每月 1 号 | 大框架回顾 |

## 初始配置

部署完成后，请填写以下文件来个性化你的系统：

1. **`strategies/my-system.md`** — 描述你的交易体系
2. **`reference/risk-rules.md`** — 你的风控规则
3. **`reference/twitter-lists.yaml`** — 推特关注列表
4. **`watchlist/`** — 各市场关注标的

## 设计理念

- **文件即知识库** — 所有数据以 Markdown/YAML 存储在 Git 仓库，版本控制 + AI 可搜索
- **Claude Code 即大脑** — 不依赖第三方 AI 框架，直接用 Claude Code CLI
- **Telegram 即界面** — 轻量 Bot 做消息中转，无业务逻辑
- **论点驱动** — 用"论点"替代复杂的交易计划，更贴合实际思维方式
- **情绪优先** — 短线交易记录聚焦情绪和纪律，而非交易参数
