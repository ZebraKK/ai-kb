"""Read Claude Code conversations from ~/.claude/projects/."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ai_kb.models import Message, Session


def _decode_project_name(dir_name: str) -> str:
    """Convert encoded directory name back to a readable project name."""
    # Strip leading dash, then take the last path component as the project name
    # e.g. "-Users-alice-myproject-lazycache" → "lazycache"
    # "-Users-alice-myproject" → "myproject"
    parts = dir_name.lstrip("-").split("-")
    # The meaningful project part is after 'Users-<username>'
    # Find 'Users' index and skip username
    try:
        users_idx = parts.index("Users")
        meaningful = parts[users_idx + 2:]  # skip 'Users' and username
        return "-".join(meaningful) if meaningful else parts[-1]
    except (ValueError, IndexError):
        return dir_name.lstrip("-")


def _extract_text_from_content(content) -> str:
    """Extract plain text from Claude message content (string or content block list)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text":
                    parts.append(block.get("text", ""))
                elif block.get("type") == "tool_use":
                    # Show tool calls in a readable way
                    tool_name = block.get("name", "tool")
                    inp = block.get("input", {})
                    parts.append(f"[调用工具: {tool_name}]")
                elif block.get("type") == "tool_result":
                    pass  # skip tool results from user messages
            elif isinstance(block, str):
                parts.append(block)
        return "\n".join(p for p in parts if p).strip()
    return str(content)


def parse_jsonl(jsonl_path: Path, max_messages: int = 200) -> list[Message]:
    """Parse a Claude Code JSONL file into a list of Messages."""
    messages: list[Message] = []
    try:
        with open(jsonl_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue

                entry_type = entry.get("type")
                msg = entry.get("message", {})
                role = msg.get("role")

                if entry_type == "user" and role == "user":
                    content = msg.get("content", "")
                    # Filter out tool result arrays (internal plumbing)
                    if isinstance(content, list):
                        filtered = [
                            b for b in content
                            if isinstance(b, dict) and b.get("type") == "text"
                        ]
                        content = filtered if filtered else content
                    text = _extract_text_from_content(content).strip()
                    if text:
                        messages.append(Message(
                            role="user",
                            text=text,
                            timestamp=entry.get("timestamp", ""),
                        ))

                elif entry_type == "assistant" and role == "assistant":
                    content = msg.get("content", [])
                    text = _extract_text_from_content(content).strip()
                    if text:
                        messages.append(Message(
                            role="assistant",
                            text=text,
                            timestamp=entry.get("timestamp", ""),
                        ))

                if len(messages) >= max_messages:
                    break
    except OSError:
        pass
    return messages


def scan_projects(claude_dir: Path, max_messages: int = 200, load_messages: bool = True) -> list[Session]:
    """Scan all Claude Code project directories and return Session objects."""
    sessions: list[Session] = []

    if not claude_dir.exists():
        return sessions

    for project_dir in sorted(claude_dir.iterdir()):
        if not project_dir.is_dir():
            continue

        index_path = project_dir / "sessions-index.json"
        if not index_path.exists():
            continue

        try:
            index_data = json.loads(index_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue

        project_name = _decode_project_name(project_dir.name)

        # Format: {"version": 1, "entries": [...], "originalPath": "..."}
        # OR legacy: {sessionId: {...}, ...}
        if isinstance(index_data, dict) and "entries" in index_data:
            entries = index_data["entries"]
        elif isinstance(index_data, dict):
            entries = list(index_data.values())
        else:
            entries = index_data  # list

        for meta in entries:
            if not isinstance(meta, dict):
                continue
            session_id = meta.get("sessionId", "")
            if not session_id:
                continue

            summary = meta.get("summary") or ""
            first_prompt = meta.get("firstPrompt") or ""
            jsonl_path_str = meta.get("fullPath", "")
            jsonl_path = Path(jsonl_path_str) if jsonl_path_str else None

            # Load full conversation only when requested and file exists
            messages: list[Message] = []
            if load_messages and jsonl_path and jsonl_path.exists():
                messages = parse_jsonl(jsonl_path, max_messages=max_messages)

            sessions.append(Session(
                id=session_id,
                source="claude-code",
                project=project_name,
                first_prompt=first_prompt,
                summary=summary,
                message_count=meta.get("messageCount", 0),
                created=meta.get("created", ""),
                modified=meta.get("modified", ""),
                messages=messages,
                jsonl_path=jsonl_path_str,
                file_mtime=meta.get("fileMtime", 0),
            ))

    return sessions
