"""Write sessions to Obsidian vault as Markdown files."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

from ai_kb.models import Message, Session


def _safe_filename(text: str, max_len: int = 40) -> str:
    """Convert text to a safe filename fragment."""
    # Remove characters that are problematic in filenames
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", text)
    safe = re.sub(r"\s+", "-", safe.strip())
    return safe[:max_len]


def _format_message(msg: Message) -> str:
    role_label = "**用户:**" if msg.role == "user" else "**AI:**"
    # Indent continuation lines for readability
    text = msg.text.replace("\n", "\n\n  ")
    return f"{role_label} {text}"


def session_to_markdown(
    session: Session,
    tags: list[str],
    value: int,
    summary: str,
) -> str:
    """Render a session as Markdown with YAML frontmatter."""
    tags_yaml = ", ".join(f'"{t}"' for t in tags)
    date_str = session.created[:10] if session.created else "unknown"
    first_prompt_safe = session.first_prompt.replace('"', "'")[:120]

    frontmatter = f"""---
id: "{session.id}"
date: {date_str}
source: {session.source}
project: "{session.project}"
tags: [{tags_yaml}]
value: {value}
message_count: {session.message_count}
first_prompt: "{first_prompt_safe}"
created: "{session.created}"
modified: "{session.modified}"
---"""

    conversation_section = ""
    if session.messages:
        conversation_section = "\n## 对话内容\n\n" + "\n\n---\n\n".join(
            _format_message(m) for m in session.messages
        )

    return f"""{frontmatter}

## 摘要

{summary}
{conversation_section}
"""


def write_session(
    session: Session,
    tags: list[str],
    value: int,
    summary: str,
    vault_path: Path,
) -> Path:
    """Write session to vault. Returns the path of the written file."""
    date_str = session.created[:10] if session.created else "1970-01-01"
    year, month, day = date_str[:4], date_str[5:7], date_str[8:10]

    out_dir = vault_path / "conversations" / year / month / day
    out_dir.mkdir(parents=True, exist_ok=True)

    slug = _safe_filename(session.first_prompt or session.project)
    filename = f"{date_str}-{session.source}-{session.id[:8]}-{slug}.md"
    file_path = out_dir / filename

    content = session_to_markdown(session, tags, value, summary)
    file_path.write_text(content, encoding="utf-8")
    return file_path


def get_vault_relative_path(file_path: Path, vault_path: Path) -> str:
    """Return path relative to vault root."""
    try:
        return str(file_path.relative_to(vault_path))
    except ValueError:
        return str(file_path)


def read_existing_tags(file_path: Path) -> list[str] | None:
    """Read tags from an existing vault file's frontmatter (preserves manual edits)."""
    if not file_path.exists():
        return None
    content = file_path.read_text(encoding="utf-8")
    match = re.search(r'^tags:\s*\[([^\]]*)\]', content, re.MULTILINE)
    if not match:
        return None
    raw = match.group(1)
    tags = [t.strip().strip('"').strip("'") for t in raw.split(",")]
    return [t for t in tags if t]
