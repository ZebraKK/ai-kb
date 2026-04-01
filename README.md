# ai-kb — AI 对话知识库

把你每天与 AI 的对话，自动整理成可搜索、可回顾的本地知识库。

---

## 目录

- [为什么需要它](#为什么需要它)
- [核心功能](#核心功能)
- [快速开始](#快速开始)
- [架构设计](#架构设计)
- [目录结构](#目录结构)
- [工作流程详解](#工作流程详解)
- [CLI 命令参考](#cli-命令参考)
- [配置文件说明](#配置文件说明)
- [知识库格式](#知识库格式)
- [扩展：接入新 AI 平台](#扩展接入新-ai-平台)
- [Claude Code Hook 集成](#claude-code-hook-集成自动上下文辅助)
- [与 Obsidian 配合使用](#与-obsidian-配合使用)
- [常见问题](#常见问题)

---

## 为什么需要它

每天我们都在和 AI 讨论问题——调试代码、学习新技术、理清思路。这些对话里有大量有价值的内容：AI 解释过的概念、你们一起推导出的方案、踩过的坑。

但问题是：**对话结束就消失了**。

- 下次遇到类似问题，你想不起来之前讨论过
- 不同 AI 平台的对话分散在各处，无法统一查找
- 有价值的对话和随手一问的对话混在一起，难以回顾

ai-kb 解决这个问题：

- **自动采集** Claude Code 的全部历史对话，无需手动操作
- **AI 分析** 自动提取标签、评估价值，帮你分类归档
- **统一存储** 所有 AI 平台的对话存为本地 Markdown，永久可查
- **智能检索** 开始新对话前，主动告诉你"这个话题之前讨论过"

---

## 核心功能

| 功能 | 命令 | 说明 |
|------|------|------|
| 同步历史 | `ai-kb sync` | 扫描 Claude Code 所有历史，写入知识库 |
| 搜索 | `ai-kb search "关键词"` | 全文搜索知识库 |
| 上下文辅助 | `ai-kb context "我的问题"` | 新对话前找相关历史 |
| 导入其他 AI | `ai-kb import --source chatgpt -f 文件` | 导入 ChatGPT / Gemini 导出 |
| 手动粘贴 | `ai-kb paste` | 粘贴任意 AI 对话 |
| 手动标签 | `ai-kb tag --session ID --add "标签"` | 追加或修改标签 |
| 统计 | `ai-kb stats` | 查看知识库整体情况 |

---

## 快速开始

### 安装

```bash
cd /path/to/ai-kb
pip3 install -e .
```

### 加入 PATH（只需做一次）

```bash
echo 'export PATH="$PATH:$HOME/Library/Python/3.9/bin"' >> ~/.zshrc
source ~/.zshrc
```

### 第一次同步

```bash
# 先用 --limit 测试少量数据
ai-kb sync --limit 5

# 确认正常后，同步全部历史
ai-kb sync
```

### 查看效果

```bash
ai-kb stats          # 看统计
ai-kb search "关键词"  # 搜索
```

用 Obsidian 打开 `vault/` 目录，即可图形化浏览所有对话。

---

## 架构设计

ai-kb 分为四层，数据从左到右单向流动：

```
┌─────────────────────────────────────────────────────────────────┐
│                         ai-kb 系统                              │
│                                                                 │
│  ┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐  │
│  │  采集层  │───▶│  处理层  │───▶│  存储层  │───▶│  使用层  │  │
│  │ capture  │    │ process  │    │ storage  │    │ search   │  │
│  └──────────┘    └──────────┘    └──────────┘    └──────────┘  │
│       │               │               │               │        │
│  Claude Code      Claude API      Obsidian        CLI 命令      │
│  ChatGPT 导出     自动打标签       Vault (md)      ai-kb search  │
│  手动粘贴         评估价值         SQLite 索引     ai-kb context  │
└─────────────────────────────────────────────────────────────────┘
```

### 层次图（Mermaid）

```mermaid
graph LR
    subgraph 数据来源
        CC[Claude Code<br/>~/.claude/projects/]
        GPT[ChatGPT 导出]
        GEM[Gemini Takeout]
        MAN[手动粘贴]
    end

    subgraph capture["capture/ 采集层"]
        CCP[claude_code.py]
        IMP[importer.py]
    end

    subgraph process["process/ 处理层"]
        ANA[analyzer.py<br/>Claude API]
    end

    subgraph storage["storage/ 存储层"]
        VLT[vault.py<br/>Markdown]
        IDX[index.py<br/>SQLite]
    end

    subgraph use["search/ 使用层"]
        SRC[searcher.py]
        CLI[cli.py]
    end

    CC --> CCP
    GPT --> IMP
    GEM --> IMP
    MAN --> IMP
    CCP --> ANA
    IMP --> ANA
    ANA --> VLT
    ANA --> IDX
    IDX --> SRC
    SRC --> CLI
```

### 层间关系

**采集层**负责从各 AI 平台"拿到"对话，统一转换为内部的 `Session` 对象。**处理层**负责用 Claude API 分析内容，给每个 Session 加上标签和价值评分。**存储层**负责把 Session 写成 Markdown 文件（供 Obsidian 阅读）并建立 SQLite 索引（供快速搜索）。**使用层**提供 CLI 搜索和上下文辅助功能。

各层之间只通过 `Session` 和 `Message` 数据对象传递，互相独立，便于扩展。

### sync 流程图（Mermaid）

```mermaid
sequenceDiagram
    participant 用户
    participant CLI as ai-kb CLI
    participant 采集层
    participant Claude API
    participant 存储层

    用户->>CLI: ai-kb sync
    CLI->>采集层: scan_projects()
    采集层-->>CLI: list[Session]

    loop 对每个新增/变更的 session
        CLI->>Claude API: analyze_session(session)
        Note over Claude API: 复用已有 summary<br/>生成 tags + value
        Claude API-->>CLI: {tags, value}
        CLI->>存储层: write_session() + upsert()
        存储层-->>CLI: vault_path
    end

    CLI-->>用户: 完成：新增 N，跳过 M
```

### 与 Claude Code 的关系

ai-kb 是一个**独立的命令行工具**，不是 Claude Code 的插件。它们只通过文件系统间接交互：

```
Claude Code ──写入──▶ ~/.claude/projects/*.jsonl
                      sessions-index.json
                             │
                             │ 读取（只读）
                             ▼
                          ai-kb sync
                             │
                             ▼
                      vault/ (Markdown)
                      ai_kb.db (SQLite)
```

Claude Code 运行与否，不影响 ai-kb 的工作。

---

## 目录结构

```
ai-kb/
│
├── ai_kb/                        # Python 包（核心逻辑）
│   ├── __init__.py
│   ├── models.py                 # 数据模型（Session、Message）
│   ├── config.py                 # 配置加载与 API 认证
│   ├── cli.py                    # CLI 入口，定义所有命令
│   │
│   ├── capture/                  # 采集层：从各平台获取对话
│   │   ├── claude_code.py        # 读取 Claude Code 历史数据
│   │   └── importer.py           # 导入 ChatGPT / Gemini / 手动粘贴
│   │
│   ├── process/                  # 处理层：AI 分析
│   │   └── analyzer.py           # 调用 Claude API 生成标签和价值评分
│   │
│   ├── storage/                  # 存储层：持久化
│   │   ├── vault.py              # 生成 Markdown，写入 Obsidian vault
│   │   └── index.py              # 维护 SQLite 索引，支持增量同步
│   │
│   └── search/                   # 使用层：检索
│       └── searcher.py           # 关键词搜索、相关度排序、上下文片段生成
│
├── vault/                        # Obsidian Vault（知识库本体）
│   └── conversations/
│       └── YYYY/MM/DD/           # 按日期组织的对话文件
│           └── *.md
│
├── ai_kb.db                      # SQLite 索引数据库
├── config.yaml                   # 用户配置文件
├── pyproject.toml                # Python 包定义和依赖
├── SETUP.md                      # 安装配置说明
└── README.md                     # 本文件
```

### 核心文件说明

#### `ai_kb/models.py` — 数据模型

定义两个核心数据结构，贯穿整个系统：

```python
Message:  role(user/assistant) + text + timestamp
Session:  id + source + project + summary + messages + tags + ...
```

`Session` 是采集层和处理层之间的"契约"。不管数据来自 Claude Code、ChatGPT 还是手动粘贴，最终都转换为同一个 `Session` 对象，后续处理完全复用。

#### `ai_kb/config.py` — 配置与认证

- 读取 `config.yaml` 中的用户配置
- **自动推断 API Key**：优先环境变量 `ANTHROPIC_API_KEY`，其次运行 `~/.claude/settings.json` 中的 `apiKeyHelper` 命令（Claude Code 的 token 获取机制）
- **自动推断 Base URL**：读取 `settings.json` 中的 `ANTHROPIC_BASE_URL`，支持企业内部网关

#### `ai_kb/capture/claude_code.py` — Claude Code 采集

Claude Code 将每次会话存储为：
- `~/.claude/projects/<项目路径>/sessions-index.json` — 元数据索引（摘要、时间戳等）
- `~/.claude/projects/<项目路径>/<session-id>.jsonl` — 完整对话内容

此模块读取 `sessions-index.json` 获取元数据（无需读取 JSONL，速度快），再按需读取 JSONL 获取完整对话内容。

`sessions-index.json` 格式：
```json
{
  "version": 1,
  "entries": [
    {
      "sessionId": "uuid",
      "firstPrompt": "你的第一个问题",
      "summary": "Claude 自动生成的摘要",
      "messageCount": 24,
      "created": "2026-04-01T09:00:00Z",
      "modified": "2026-04-01T10:30:00Z",
      "fullPath": "/path/to/session.jsonl"
    }
  ]
}
```

注意：Claude Code 已经自动为每个 session 生成了 `summary`，ai-kb 直接复用，无需重复调用 API。

#### `ai_kb/capture/importer.py` — 其他平台导入

支持三种方式：

| 方式 | 特点 |
|------|------|
| ChatGPT JSON | 消息是树形结构，需重建顺序 |
| Gemini JSON | turns 已有序，最简单 |
| 手动粘贴 | 自动识别 `User:/AI:/Claude:` 等前缀 |

所有方式最终输出 `Session` 对象，后续流程完全一致。

#### `ai_kb/process/analyzer.py` — AI 分析

接收 `Session`，调用 Claude API 返回：

```json
{
  "tags": ["Go语言", "性能优化", "pprof"],
  "value": 4,
  "value_reason": "有具体的排查步骤和工具使用，未来参考价值高"
}
```

**价值评分标准：**

| 分数 | 含义 |
|------|------|
| 5 ⭐⭐⭐⭐⭐ | 重要决策、深度讨论、关键知识点 |
| 4 ⭐⭐⭐⭐ | 有实质内容，可能再次参考 |
| 3 ⭐⭐⭐ | 一般讨论，有一定参考价值 |
| 2 ⭐⭐ | 简单问答，参考价值不高 |
| 1 ⭐ | 琐碎内容 |

**降级策略**：若 API 不可用（网络问题、认证失败），跳过标签生成，用项目名作默认标签，仍然写入 Vault。后续 API 恢复后可用 `--force` 重新处理。

#### `ai_kb/storage/vault.py` — Markdown 生成

每个 Session 生成一个 `.md` 文件，路径格式：

```
vault/conversations/YYYY/MM/DD/
  {日期}-{来源}-{session-id前8位}-{问题片段}.md
```

#### `ai_kb/storage/index.py` — SQLite 索引

维护两张表：

- `sessions` — 所有会话的元数据（用于搜索、统计、增量同步判断）
- `sessions_fts` — FTS5 全文搜索虚拟表（搜索 project / firstPrompt / summary / tags）

增量同步依据 `fileMtime` 字段：JSONL 文件修改时间未变则跳过，避免重复处理。

#### `ai_kb/search/searcher.py` — 检索

- `keyword_search`：FTS5 精确全文搜索
- `relevance_search`：在 FTS5 结果基础上，结合关键词命中数和价值评分排序
- `format_context_snippet`：生成可直接粘贴到 AI 对话的上下文片段

---

## 工作流程详解

### sync 完整流程

```
ai-kb sync
    │
    ├─▶ 1. 扫描 ~/.claude/projects/ 下所有项目目录
    │
    ├─▶ 2. 读取每个 sessions-index.json，获取所有 Session 元数据
    │        （轻量操作，无需读 JSONL）
    │
    ├─▶ 3. 对每个 Session：
    │        ├─ 检查 SQLite：fileMtime 未变 → 跳过（增量）
    │        ├─ 读取 JSONL：解析完整对话内容（user/assistant 消息）
    │        ├─ 生成摘要：Claude Code 已有 → 复用；否则调 API 生成
    │        ├─ 调 Claude API：生成 tags + value 评分
    │        │    └─ API 失败 → 降级：用项目名作标签，value=2
    │        ├─ 写 Markdown → vault/conversations/YYYY/MM/DD/xxx.md
    │        └─ 更新 SQLite 索引
    │
    └─▶ 4. 输出统计：新增 N，跳过 M，错误 K
```

### context 使用流程

```
用户输入问题 "我想讨论 Redis 缓存击穿"
    │
    ├─▶ 关键词提取："Redis" "缓存" "击穿"
    │
    ├─▶ SQLite FTS5 搜索 → 候选结果
    │
    ├─▶ 相关度评分（关键词命中数 × value 权重）→ Top 5
    │
    ├─▶ 展示结果：
    │     [⭐⭐⭐] 2026-03-10 · xwill · "Redis 雪崩和击穿的区别"
    │     [⭐⭐]  2026-02-20 · lazycache · "本地缓存实现讨论"
    │
    └─▶ 可选：生成上下文片段 → 粘贴到新对话开头
```

### 手动标签追加逻辑

用户追加的标签会被保留，不会被下次 `sync` 覆盖：

```
sync 时发现 session 已存在
    │
    ├─▶ 从 SQLite 读出现有标签（含用户追加部分）
    ├─▶ AI 重新生成自动标签
    ├─▶ 合并：自动标签 + 用户追加的独有标签
    └─▶ 写回（用户标签不丢失）
```

---

## CLI 命令参考

### `ai-kb sync` — 同步

```bash
ai-kb sync                    # 同步全部历史（增量）
ai-kb sync --limit 10         # 只处理最新 10 个（测试用）
ai-kb sync --force            # 强制重新处理所有（重新生成标签）
ai-kb sync --dry-run          # 扫描但不写文件（预览）
```

### `ai-kb search` — 搜索

```bash
ai-kb search "goroutine 泄漏"
ai-kb search "缓存" --limit 20
```

输出示例：
```
[1] ⭐⭐⭐⭐  2026-03-10  [xwill]
    问: 为什么我的程序内存一直在涨
    摘: 讨论了 Go goroutine 泄漏的排查，使用 pprof 定位问题
    #Go语言 #性能优化 #pprof
    📄 conversations/2026/03/10/xxx.md
```

### `ai-kb context` — 上下文辅助

```bash
# 交互模式：展示相关历史，可选生成上下文片段
ai-kb context "我想讨论 Redis 缓存设计"

# 直接输出可粘贴的上下文片段
ai-kb context "Redis 缓存" --snippet

# 自动模式（由 Claude Code Hook 调用）
ai-kb context "用户的第一条消息" --auto
```

### `ai-kb import` — 导入其他 AI

```bash
# 导入 ChatGPT（设置 → 导出数据 → 解压后得到 conversations.json）
ai-kb import --source chatgpt --file ~/Downloads/conversations.json

# 导入 Gemini（Google Takeout 下载的 JSON）
ai-kb import --source gemini --file ~/Downloads/Takeout/Gemini/myactivity.json
```

### `ai-kb paste` — 手动粘贴

```bash
ai-kb paste --source kimi --project "AI学习笔记"
```

进入交互模式后，粘贴对话内容，支持以下角色前缀：

```
User:  / Human:  / Q:  / 问:
AI:    / Assistant:  / A:  / 答:  / Claude:  / Kimi:  / GPT:
```

### `ai-kb tag` — 手动标签

```bash
# 追加标签，调整价值评分（session ID 写前 8 位即可）
ai-kb tag --session abc123 --add "重要决策,架构设计" --value 5

# 只追加标签
ai-kb tag --session abc123 --add "值得回顾"
```

### `ai-kb stats` — 统计

```bash
ai-kb stats
```

输出：
```
        知识库统计
┌──────────┬────────┐
│ 总会话数  │ 158    │
│ 总消息数  │ 2,341  │
│ 涉及平台  │ 3      │
│ 涉及项目  │ 12     │
│ 最早记录  │ 2026-01-01 │
│ 最新记录  │ 2026-04-01 │
└──────────┴────────┘

热门标签 Top 10：
  #Go语言  (42次)
  #性能优化  (28次)
  ...
```

---

## 配置文件说明

`config.yaml` 位于项目根目录，所有配置项均有默认值，按需修改：

```yaml
# Claude Code 数据目录（通常不需要改）
claude_dir: ~/.claude/projects

# 知识库存储路径（Obsidian vault 根目录）
vault_path: ~/xwill/ai-kb/vault

# SQLite 索引位置
db_path: ~/xwill/ai-kb/ai_kb.db

claude_api:
  # 留空时自动从 ~/.claude/settings.json 读取认证信息
  api_key_helper: ""
  # 分析用的模型（轻量任务用 haiku 节省成本）
  model: claude-haiku-4-5-20251001
  # 留空时自动读取 settings.json 中的 ANTHROPIC_BASE_URL
  base_url: ""

sync:
  include_full_conversation: true   # 是否写入完整对话内容
  max_messages: 200                 # 每个会话最多保留消息数

context:
  max_results: 5         # 最多展示几条相关历史
  min_relevance: 0.3     # 相关度阈值（低于此值不展示）
  auto_silent_on_empty: true  # 自动模式下无结果时静默

tags:
  count: 4        # 自动生成的标签数量
  language: zh    # 标签语言
```

---

## 知识库格式

每个对话文件的格式（YAML frontmatter + Markdown 正文）：

```markdown
---
id: "edee82c8-d8ae-4be4-bdb8-24d0e5fffe45"
date: 2026-03-10
source: claude-code
project: "xwill"
tags: ["Go语言", "性能优化", "pprof", "内存泄漏"]
value: 4
message_count: 24
first_prompt: "为什么我的程序内存一直在涨"
created: "2026-03-10T09:00:00Z"
modified: "2026-03-10T10:30:00Z"
---

## 摘要

讨论了 Go 程序内存持续增长的问题，排查思路从 goroutine 数量监控入手，
使用 pprof 定位到具体的泄漏位置，最终通过 context 取消机制解决。

## 对话内容

**用户:** 为什么我的程序内存一直在涨

---

**AI:** 内存持续增长通常有几个原因...

---

**用户:** 我用 pprof 看了，goroutine 数量一直在增加

...
```

**Frontmatter 字段说明：**

| 字段 | 说明 | 可手动修改 |
|------|------|-----------|
| `id` | Session 唯一标识 | 否 |
| `source` | 来源平台 | 否 |
| `project` | 所属项目/分组 | 是 |
| `tags` | 标签列表 | **是**（修改后 sync 会保留） |
| `value` | 价值评分 1-5 | **是**（修改后 sync 会保留） |
| `message_count` | 消息总数 | 否 |
| `first_prompt` | 第一个问题（用于显示） | 否 |

---

## 扩展：接入新 AI 平台

要接入一个新平台（如 Kimi、DeepSeek），只需在 `ai_kb/capture/importer.py` 中添加一个解析函数：

```python
def parse_kimi(file_path: Path) -> list[Session]:
    """解析 Kimi 导出文件。"""
    raw = json.loads(file_path.read_text())
    sessions = []
    for conv in raw:
        messages = [
            Message(
                role="user" if turn["role"] == "user" else "assistant",
                text=turn["content"],
                timestamp=turn.get("time", _now_iso()),
            )
            for turn in conv["messages"]
        ]
        sessions.append(Session(
            id=conv["id"],
            source="kimi",
            project=conv.get("title", "Kimi 对话"),
            first_prompt=messages[0].text if messages else "",
            summary=None,     # 无 summary → analyzer 会自动生成
            message_count=len(messages),
            created=conv["created_at"],
            modified=conv["updated_at"],
            messages=messages,
        ))
    return sessions
```

然后在 `cli.py` 的 `import_cmd` 里加上对应的 `elif source == "kimi"` 分支即可。

核心约定只有一个：函数返回 `list[Session]`，其中 `summary=None` 表示需要 AI 生成摘要。

---

## Claude Code Hook 集成（自动上下文辅助）

### 原理

Claude Code 支持在用户发送消息时自动触发外部脚本（Hook）。ai-kb 利用这个机制，在你开始每次新对话时自动搜索知识库，找到相关历史后以"系统提示"的形式注入给 Claude，让 Claude 能主动说：

> "我发现你之前讨论过 Jenkins MCP 的配置问题，是否需要把相关背景加入此次考虑？"

整个过程对用户无感：没有相关历史时静默不打扰，有相关历史时才提示。

### Hook 协议说明

Claude Code 通过以下协议与 hook 脚本通信：

```
stdin  →  JSON: {"user_prompt": "用户发送的消息", ...}
stdout ←  JSON: {"systemMessage": "Claude 在回答前能看到的内容"}
exit 0 →  正常继续
exit 2 →  阻断本次操作（ai-kb 不使用此模式）
```

### 文件说明

| 文件 | 作用 |
|------|------|
| `hooks/context_hook.py` | hook 入口脚本，读取 stdin → 调用 ai-kb → 输出 JSON |

`hooks/context_hook.py` 的工作流程：

```
Claude Code 触发 UserPromptSubmit
         │
         ▼
  读取 stdin JSON，提取 user_prompt
         │
         ▼
  调用 ai-kb context --auto --query "<user_prompt>"
  （NO_COLOR=1，避免 ANSI 转义码干扰）
         │
    ┌────┴────┐
  有结果      无结果
    │           │
    ▼           ▼
输出 JSON     输出空 JSON
{"systemMessage": "---     {"systemMessage": ""}
[AI-KB] 发现 N 段..."}
```

### 配置步骤

**第一步：确认 hook 脚本路径**

```bash
# 查看脚本绝对路径
realpath /path/to/ai-kb/hooks/context_hook.py
# 输出类似：/path/to/ai-kb/hooks/context_hook.py
```

**第二步：手动测试脚本**

```bash
printf '{"user_prompt": "你最近讨论过的一个话题"}' \
  | python3 /path/to/ai-kb/hooks/context_hook.py
```

有相关历史时输出：
```json
{"systemMessage": "---\n[AI-KB] 发现 2 段相关历史对话：\n  • 2026-03-10 [xwill] ...\n---"}
```

无相关历史时输出：
```json
{"systemMessage": ""}
```

**第三步：编辑 `~/.claude/settings.json`**

> ⚠️ **注意**：直接编辑 JSON 时小心不要破坏已有配置（如 `apiKeyHelper`、`env` 等字段）。建议先备份：
> ```bash
> cp ~/.claude/settings.json ~/.claude/settings.json.bak
> ```

在 `settings.json` 中添加 `hooks` 字段（与 `apiKeyHelper`、`env` 并列）：

```json
{
  "apiKeyHelper": "...",
  "env": { "..." : "..." },
  "hooks": {
    "UserPromptSubmit": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 /path/to/ai-kb/hooks/context_hook.py",
            "timeout": 15
          }
        ]
      }
    ]
  }
}
```

> 将 `python3` 替换为你系统上 Python 3 的实际路径（可用 `which python3` 查看）。

**第四步：验证 Hook 生效**

重启 Claude Code 后，发送一条与你历史对话相关的消息。若 Hook 工作正常，Claude 会在回答前看到类似内容：

```
---
[AI-KB] 发现 2 段相关历史对话：
  • 2026-02-11 [xwill] 重启了claude，/mcp 没有预期的 jenkins mcp
  • 2026-02-18 [xwill] Fix Jenkins MCP Not Showing After Claude CLI Re...
是否要把相关历史加入此次对话的上下文？可以回复「是，加入历史 #1 #2」
---
```

Claude 读到这段内容后，会主动在回答中提及相关历史，并询问是否需要考虑进去。

### 临时关闭 Hook

**方法一：注释掉命令**（改为输出空 JSON 的 true 命令）

```json
"command": "python3 -c \"import json,sys; sys.stdin.read(); print(json.dumps({'systemMessage':''}))\"",
```

**方法二：删除 `hooks` 字段**，重启 Claude Code 即可。

**方法三：配置 `config.yaml` 降低检索灵敏度**

```yaml
context:
  min_relevance: 0.8       # 提高阈值，只有高度相关才触发
  auto_silent_on_empty: true
```

### 仅在特定项目启用

如果只想在某些项目里启用（不想全局触发），把 hook 配置放到**项目级**的 settings 文件：

```
/your/project/.claude/settings.json   ← 只对此项目生效
```

配置内容与全局 `~/.claude/settings.json` 格式相同。

---

## 与 Obsidian 配合使用

### 打开 Vault

Obsidian → 打开文件夹作为 Vault → 选择 `ai-kb/vault/`

### 推荐插件

| 插件 | 作用 |
|------|------|
| **Dataview** | 用类 SQL 语法查询对话，例如按 value 排序 |
| **Tag Wrangler** | 批量管理、重命名标签 |
| **Calendar** | 日历视图，按日期浏览对话 |

### Dataview 查询示例

在任意 Obsidian 笔记中，插入以下代码块可生成动态列表：

````markdown
```dataview
TABLE date, tags, value, first_prompt AS "第一个问题"
FROM "conversations"
WHERE value >= 4
SORT date DESC
LIMIT 20
```
````

效果：列出所有价值评分 ≥ 4 的对话，按时间倒序。

---

## 常见问题

### Q: sync 提示"标签生成跳过（API 不可用）"

API 认证失败时，sync 不会中断，会用项目名作为默认标签正常写入 Vault。

等 API 可用后，运行 `ai-kb sync --force` 即可重新生成标签（已有的手动标签会保留）。

**企业内部网关用户**：需在 `config.yaml` 中配置网关支持的模型名和地址，例如：
```yaml
claude_api:
  model: hubgpt-chat-completions-claude-sonnet-4-5
```

### Q: sync 会不会覆盖我手动加的标签？

不会。sync 采用**合并策略**：自动生成的标签 + 用户手动追加的独有标签，两者取并集写回。只有你用 `ai-kb tag` 追加的标签才会被识别为"手动标签"并保留。

### Q: 如何同步新增的对话？

直接运行 `ai-kb sync`（无需加参数）。系统通过比较文件修改时间（`fileMtime`）做增量处理，只处理新增或有变化的 session。

### Q: 可以在多台电脑上用吗？

可以，把 `vault/` 目录用任意同步工具（iCloud、坚果云、git）同步即可。`ai_kb.db` 可以不同步（每台机器重新 sync 会自动重建索引）。

### Q: 中文搜索有时找不到，但我确定有相关内容

这是 SQLite FTS5 默认分词器不支持中文分词的限制。搜索时建议：

```bash
# ❌ 连续中文无空格，可能不命中
ai-kb search "mcp服务器配置"

# ✅ 关键词之间加空格，或用英文关键词
ai-kb search "mcp 服务器"
ai-kb search "mcp config"
```

Hook 触发时，Claude Code 发送的 `user_prompt` 通常包含空格（正常说话习惯），所以实际体验影响不大。后续版本计划引入 [jieba](https://github.com/fxsjy/jieba) 进行中文分词以彻底解决此问题。

### Q: 第一次 sync 会处理多久？

取决于你的历史对话数量和是否开启 API 分析：
- 无 API（只写 Vault）：100 个 session 大约 10-20 秒
- 有 API（标签生成）：每个 session 额外 1-2 秒 API 调用时间
