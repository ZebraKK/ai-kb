# ai-kb — AI Conversation Knowledge Base

Automatically archive your daily AI conversations into a searchable, reviewable local knowledge base.

---

## Table of Contents

- [Why This Exists](#why-this-exists)
- [Key Features](#key-features)
- [Quick Start](#quick-start)
- [Architecture](#architecture)
- [Directory Structure](#directory-structure)
- [How It Works](#how-it-works)
- [CLI Reference](#cli-reference)
- [Configuration](#configuration)
- [Vault File Format](#vault-file-format)
- [Adding New AI Platforms](#adding-new-ai-platforms)
- [Claude Code Hook Integration](#claude-code-hook-integration)
- [Using with Obsidian](#using-with-obsidian)
- [FAQ](#faq)

---

## Why This Exists

Every day we discuss problems with AI — debugging code, learning new concepts, working through architecture decisions. These conversations contain real value: explanations you finally understood, solutions you derived together, mistakes you won't make again.

The problem: **the value disappears when the conversation ends**.

- Next time you hit a similar problem, you can't remember discussing it before
- Conversations across different AI platforms are scattered and unsearchable
- Valuable deep discussions get buried alongside throwaway one-liners

ai-kb solves this by:

- **Auto-capturing** all Claude Code conversation history — no manual work
- **AI-tagging** each conversation with topics and a value score
- **Unified local storage** as plain Markdown files, readable by any tool
- **Smart retrieval** that surfaces relevant past discussions before you start a new conversation

---

## Key Features

| Feature | Command | Description |
|---------|---------|-------------|
| Sync history | `ai-kb sync` | Scan all Claude Code sessions and write to vault |
| Search | `ai-kb search "keyword"` | Full-text search across the knowledge base |
| Context assist | `ai-kb context "my question"` | Find related history before starting a new chat |
| Import | `ai-kb import --source chatgpt -f file` | Import ChatGPT / Gemini exports |
| Manual paste | `ai-kb paste` | Paste any AI conversation interactively |
| Tag | `ai-kb tag --session ID --add "tag"` | Add or modify tags manually |
| Stats | `ai-kb stats` | Overview of the knowledge base |

---

## Quick Start

### Install

```bash
cd /path/to/ai-kb
pip3 install -e .
```

### Add to PATH (one-time setup)

```bash
echo 'export PATH="$PATH:$HOME/Library/Python/3.9/bin"' >> ~/.zshrc
source ~/.zshrc
```

### First sync

```bash
# Test with a small batch first
ai-kb sync --limit 5

# Sync all history
ai-kb sync
```

### Verify

```bash
ai-kb stats                   # Overview
ai-kb search "keyword"        # Search
```

Open the `vault/` directory in Obsidian to browse visually.

---

## Architecture

### Layer Diagram

```mermaid
graph LR
    subgraph Sources["Data Sources"]
        CC[Claude Code<br/>~/.claude/projects/]
        GPT[ChatGPT Export<br/>conversations.json]
        GEM[Gemini Takeout]
        MAN[Manual Paste]
    end

    subgraph Capture["capture/ — Collection Layer"]
        CCP[claude_code.py]
        IMP[importer.py]
    end

    subgraph Process["process/ — Processing Layer"]
        ANA[analyzer.py<br/>Claude API]
    end

    subgraph Storage["storage/ — Storage Layer"]
        VLT[vault.py<br/>Markdown files]
        IDX[index.py<br/>SQLite FTS5]
    end

    subgraph Use["search/ — Usage Layer"]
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

### Relationship with Claude Code

ai-kb is a **standalone CLI tool** — not a plugin. It only reads files that Claude Code writes:

```
Claude Code  ──writes──▶  ~/.claude/projects/
                           ├── sessions-index.json  (metadata)
                           └── *.jsonl              (conversations)
                                    │
                                    │  read-only
                                    ▼
                               ai-kb sync
                                    │
                           ┌────────┴────────┐
                           ▼                 ▼
                      vault/*.md         ai_kb.db
                   (Obsidian vault)    (SQLite index)
```

Claude Code does not need to be running for ai-kb to work.

### Data Flow

```mermaid
sequenceDiagram
    participant User
    participant CLI as ai-kb CLI
    participant Capture
    participant Analyzer as Claude API
    participant Storage

    User->>CLI: ai-kb sync
    CLI->>Capture: scan_projects()
    Capture-->>CLI: list[Session]

    loop For each new/changed session
        CLI->>Analyzer: analyze_session(session)
        Note over Analyzer: Reuse existing summary<br/>Generate tags + value score
        Analyzer-->>CLI: {tags, value}
        CLI->>Storage: write_session() + upsert()
        Storage-->>CLI: vault_path
    end

    CLI-->>User: Done: added N, skipped M
```

---

## Directory Structure

```
ai-kb/
│
├── ai_kb/                        # Python package (core logic)
│   ├── models.py                 # Core data models: Session, Message
│   ├── config.py                 # Config loading and API auth
│   ├── cli.py                    # CLI entry point — all commands defined here
│   │
│   ├── capture/                  # Collection layer
│   │   ├── claude_code.py        # Reads Claude Code history
│   │   └── importer.py           # ChatGPT / Gemini / manual paste
│   │
│   ├── process/                  # Processing layer
│   │   └── analyzer.py           # Claude API: tags + value scoring
│   │
│   ├── storage/                  # Storage layer
│   │   ├── vault.py              # Renders Markdown, writes to vault
│   │   └── index.py              # SQLite index, incremental sync state
│   │
│   └── search/                   # Usage layer
│       └── searcher.py           # FTS search, relevance ranking, context snippets
│
├── vault/                        # The knowledge base (open this in Obsidian)
│   └── conversations/
│       └── YYYY/MM/DD/
│           └── *.md              # One file per conversation session
│
├── ai_kb.db                      # SQLite index (auto-generated)
├── config.yaml                   # User configuration
├── pyproject.toml                # Package definition and dependencies
├── SETUP.md                      # Setup guide
├── README.md                     # This file (Chinese)
└── README.en.md                  # This file (English)
```

---

## How It Works

### The `Session` Object — The Central Contract

Every data source is converted into a `Session` object before any further processing:

```python
@dataclass
class Session:
    id: str
    source: str          # "claude-code" | "chatgpt" | "gemini" | "manual"
    project: str         # project name or conversation group
    first_prompt: str    # the first thing the user asked
    summary: str | None  # None = needs to be generated by API
    message_count: int
    created: str         # ISO 8601
    modified: str
    messages: list[Message]
```

This is the boundary between capture and processing. Once you have a `Session`, the tagging, storage, and search logic is 100% reused regardless of source.

### Claude Code Data Format

Claude Code stores sessions in `~/.claude/projects/`:

```
~/.claude/projects/
└── -Users-alice-myproject/        ← directory name = encoded project path
    ├── sessions-index.json        ← lightweight metadata index
    └── abc123.jsonl               ← full conversation content
```

`sessions-index.json` already contains a `summary` field generated by Claude Code itself. **ai-kb reuses this summary directly** without an extra API call — which is why sync is fast even without API access.

```json
{
  "version": 1,
  "entries": [{
    "sessionId": "abc123-uuid",
    "firstPrompt": "Why is my program using so much memory?",
    "summary": "Debugged a goroutine leak using pprof...",
    "messageCount": 24,
    "created": "2026-03-10T09:00:00Z",
    "fileMtime": 1741600000
  }]
}
```

### Incremental Sync

Every processed session is recorded in SQLite with its `fileMtime`. On the next `sync`, ai-kb compares the current `fileMtime` — if unchanged, the session is skipped. If the conversation was extended (you continued a session), `fileMtime` increases and the session is reprocessed.

### Tag Preservation

Manual tags are never overwritten. The merge logic:

```
auto-generated tags  ∪  (existing tags − auto-generated tags)
                              ↑
                      = user-added tags that auto-tagging didn't produce
```

### API Degradation

If Claude API is unavailable (network issue, auth failure, quota):
- Summary generation → falls back to `firstPrompt`
- Tag generation → falls back to `[project_name]`
- Value score → defaults to `2`
- **Writing to vault and index continues normally**

Run `ai-kb sync --force` after the API is restored to regenerate tags.

---

## CLI Reference

### `sync`

```bash
ai-kb sync                    # Incremental sync (skip unchanged)
ai-kb sync --limit 10         # Process only 10 sessions (for testing)
ai-kb sync --force            # Reprocess all (regenerate tags)
ai-kb sync --dry-run          # Scan without writing files
```

### `search`

```bash
ai-kb search "goroutine leak"
ai-kb search "redis cache" --limit 20
```

Sample output:
```
[1] ⭐⭐⭐⭐  2026-03-10  [xwill]
    Q: Why is my program using so much memory?
    S: Debugged goroutine leak using pprof, fixed with context cancellation
    #Go #performance #pprof
    📄 conversations/2026/03/10/xxx.md
```

### `context`

```bash
# Interactive: show related history, optionally generate a context snippet
ai-kb context "I want to discuss Redis cache stampede"

# Output a snippet directly (for pasting into a new chat)
ai-kb context "Redis cache" --snippet

# Auto mode (called by Claude Code hook)
ai-kb context "first message of new session" --auto
```

### `import`

```bash
# ChatGPT: Settings → Data Controls → Export → unzip → conversations.json
ai-kb import --source chatgpt --file ~/Downloads/conversations.json

# Gemini: Google Takeout → select Gemini → download
ai-kb import --source gemini --file ~/Downloads/Takeout/Gemini/myactivity.json
```

### `paste`

```bash
ai-kb paste --source kimi --project "AI Learning"
```

Supported role prefixes:
```
User:  / Human:  / Q:
AI:    / Assistant:  / A:  / Claude:  / Kimi:  / GPT:
```

### `tag`

```bash
# Add tags and update value score (first 8 chars of session ID is enough)
ai-kb tag --session abc123 --add "key-decision,architecture" --value 5

# Add tags only
ai-kb tag --session abc123 --add "worth-revisiting"
```

### `stats`

```bash
ai-kb stats
```

---

## Configuration

`config.yaml` (project root) — all fields have defaults:

```yaml
claude_dir: ~/.claude/projects     # Claude Code data directory
vault_path: ~/xwill/ai-kb/vault   # Where Markdown files are written
db_path: ~/xwill/ai-kb/ai_kb.db  # SQLite index location

claude_api:
  api_key_helper: ""               # Leave empty: auto-reads from ~/.claude/settings.json
  model: claude-haiku-4-5-20251001 # Model for tagging (haiku = fast + cheap)
  base_url: ""                     # Leave empty: auto-reads ANTHROPIC_BASE_URL

sync:
  include_full_conversation: true  # Write full conversation text to Markdown
  max_messages: 200                # Cap per session (avoids huge files)

context:
  max_results: 5
  min_relevance: 0.3
  auto_silent_on_empty: true       # No output in auto mode when no results

tags:
  count: 4
  language: zh                     # zh or en
```

**API key resolution order:**
1. `ANTHROPIC_API_KEY` environment variable
2. `api_key_helper` in `config.yaml`
3. Run `apiKeyHelper` command from `~/.claude/settings.json` (Claude Code's own mechanism)

---

## Vault File Format

Each session becomes one `.md` file:

```
vault/conversations/YYYY/MM/DD/{date}-{source}-{id[:8]}-{slug}.md
```

File content:

```markdown
---
id: "abc123-full-uuid"
date: 2026-03-10
source: claude-code
project: "myproject"
tags: ["Go", "performance", "pprof", "memory-leak"]
value: 4
message_count: 24
first_prompt: "Why is my program using so much memory?"
created: "2026-03-10T09:00:00Z"
modified: "2026-03-10T10:30:00Z"
---

## Summary

Investigated memory growth in a Go service. Identified goroutine leak
using pprof heap profiling. Fixed by adding context cancellation to
background workers.

## Conversation

**User:** Why is my program using so much memory?

---

**AI:** Memory growth usually comes from a few sources...
```

**Editable fields** (changes are preserved on next sync):
- `tags` — add/remove tags directly in the file or via `ai-kb tag`
- `value` — adjust the score directly in the file or via `ai-kb tag`

---

## Adding New AI Platforms

Add a parser function in `ai_kb/capture/importer.py`:

```python
def parse_kimi(file_path: Path) -> list[Session]:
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
            project=conv.get("title", "Kimi Chat"),
            first_prompt=messages[0].text if messages else "",
            summary=None,       # None triggers API summary generation
            message_count=len(messages),
            created=conv["created_at"],
            modified=conv["updated_at"],
            messages=messages,
        ))
    return sessions
```

Then in `cli.py`, add `elif source == "kimi": sessions = parse_kimi(file)` to the `import_cmd`.

The only contract: return `list[Session]`. Set `summary=None` if the platform doesn't provide one — the analyzer will generate it.

---

## Claude Code Hook Integration

### How It Works

Claude Code can trigger external scripts when you submit a message (the `UserPromptSubmit` hook). ai-kb uses this to automatically search the knowledge base at the start of every conversation. When relevant history is found, it's injected as a system message so Claude can proactively say:

> "I see you've discussed Jenkins MCP configuration before — want me to factor that in?"

When there's no relevant history, the hook is completely silent.

### Hook Protocol

Claude Code communicates with hook scripts using a simple stdin/stdout protocol:

```
stdin  →  JSON: {"user_prompt": "the message the user sent", ...}
stdout ←  JSON: {"systemMessage": "text Claude sees before responding"}
exit 0 →  proceed normally
exit 2 →  block the action (ai-kb never does this)
```

### The Hook Script

`hooks/context_hook.py` is the hook entry point:

```
Claude Code fires UserPromptSubmit
         │
         ▼
  Read stdin JSON, extract user_prompt
         │
         ▼
  Run: ai-kb context --auto --query "<user_prompt>"
       (with NO_COLOR=1 to strip terminal formatting)
         │
    ┌────┴────┐
  Found       Not found
    │              │
    ▼              ▼
Output JSON     Output empty JSON
{"systemMessage": "---        {"systemMessage": ""}
[AI-KB] Found N sessions..."}
```

### Setup Steps

**Step 1: Confirm the hook script path**

```bash
realpath /path/to/ai-kb/hooks/context_hook.py
# e.g. /path/to/ai-kb/hooks/context_hook.py
```

**Step 2: Test the script manually**

```bash
printf '{"user_prompt": "a topic you have discussed before"}' \
  | python3 /path/to/ai-kb/hooks/context_hook.py
```

When relevant history exists:
```json
{"systemMessage": "---\n[AI-KB] Found 2 related conversations:\n  • 2026-03-10 [xwill] ...\n---"}
```

When no relevant history:
```json
{"systemMessage": ""}
```

**Step 3: Edit `~/.claude/settings.json`**

> ⚠️ **Warning**: Editing this file directly requires care — don't break existing fields like `apiKeyHelper` or `env`. Back it up first:
> ```bash
> cp ~/.claude/settings.json ~/.claude/settings.json.bak
> ```

Add a `hooks` key at the top level (alongside `apiKeyHelper`, `env`, etc.):

```json
{
  "apiKeyHelper": "...",
  "env": { "...": "..." },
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

> Replace `python3` with the full path if needed (`which python3`).

**Step 4: Verify the hook is working**

Restart Claude Code and send a message related to something you've discussed before. Claude will see a block like this before responding:

```
---
[AI-KB] Found 2 related conversations:
  • 2026-02-11 [xwill] Claude restarted — Jenkins MCP not showing as expected
  • 2026-02-18 [xwill] Fix Jenkins MCP Not Showing After Claude CLI Restart
Reply "yes, include history #1 #2" to factor them into this conversation.
---
```

Claude reads this system message and will naturally mention the related history in its response.

### Disabling the Hook

**Option 1: Replace with a no-op command**

```json
"command": "python3 -c \"import json,sys; sys.stdin.read(); print(json.dumps({'systemMessage':''}))\"",
```

**Option 2: Remove the `hooks` field** from `settings.json` and restart Claude Code.

**Option 3: Raise the relevance threshold** in `config.yaml` to reduce noise:

```yaml
context:
  min_relevance: 0.8   # only trigger for highly relevant matches
```

### Per-Project Hook (Selective Activation)

To enable the hook only for specific projects, put the config in the project-level settings file instead of the global one:

```
/your/project/.claude/settings.json   ← applies only to this project
```

The format is identical to `~/.claude/settings.json`.

---

## Using with Obsidian

### Open the Vault

Obsidian → Open folder as vault → select `ai-kb/vault/`

### Recommended Plugins

| Plugin | Purpose |
|--------|---------|
| **Dataview** | Query conversations with SQL-like syntax |
| **Tag Wrangler** | Bulk rename / merge tags |
| **Calendar** | Browse by date |

### Dataview Examples

List high-value conversations:
````markdown
```dataview
TABLE date, tags, value, first_prompt AS "Question"
FROM "conversations"
WHERE value >= 4
SORT date DESC
LIMIT 20
```
````

Sessions by project:
````markdown
```dataview
TABLE date, value, summary
FROM "conversations"
WHERE project = "myproject"
SORT date DESC
```
````

---

## FAQ

**Q: sync says "tag generation skipped (API unavailable)"**

Sync doesn't abort — it writes the file with the project name as a default tag. Once the API is accessible, run `ai-kb sync --force` to regenerate. Manual tags are preserved.

**Enterprise gateway users:** Set the correct model name in `config.yaml`:
```yaml
claude_api:
  model: hubgpt-chat-completions-claude-sonnet-4-5
```

**Q: Will sync overwrite my manually added tags?**

No. Sync uses a merge strategy: `auto_tags ∪ user_added_tags`. Tags you added that aren't in the auto-generated set are always kept.

**Q: How do I sync new conversations?**

Just run `ai-kb sync`. It compares `fileMtime` and skips unchanged sessions automatically.

**Q: Can I use this on multiple machines?**

Yes — sync `vault/` with iCloud, Dropbox, or git. The `ai_kb.db` file doesn't need to be synced; it's rebuilt automatically by `ai-kb sync`.

**Q: Chinese search sometimes misses results I know exist**

SQLite FTS5's default tokenizer doesn't segment Chinese text. Workaround:

```bash
# ❌ Continuous Chinese characters with no spaces — may not match
ai-kb search "mcp服务器配置"

# ✅ Add spaces between keywords, or use English terms
ai-kb search "mcp 服务器"
ai-kb search "mcp config"
```

In practice the hook works well because natural language prompts have word boundaries. Full Chinese tokenization via [jieba](https://github.com/fxsjy/jieba) is planned for a future release.

**Q: How long does the first sync take?**

- Without API (vault write only): ~10–20 seconds for 100 sessions
- With API (tag generation): add ~1–2 seconds per session for API calls
