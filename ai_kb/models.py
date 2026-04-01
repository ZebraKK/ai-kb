"""Shared data models."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Message:
    role: str        # "user" | "assistant"
    text: str
    timestamp: str   # ISO 8601


@dataclass
class Session:
    """Unified conversation session, source-agnostic."""
    id: str
    source: str                  # "claude-code" | "chatgpt" | "gemini" | "manual"
    project: str                 # project / group name
    first_prompt: str
    summary: str | None          # None for non-Claude-Code sources (generated later)
    message_count: int
    created: str                 # ISO 8601
    modified: str                # ISO 8601
    messages: list[Message] = field(default_factory=list)
    jsonl_path: str | None = None  # source file path (Claude Code only)
    file_mtime: int = 0            # for incremental sync
