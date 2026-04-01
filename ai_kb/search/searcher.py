"""Search the knowledge base."""
from __future__ import annotations

import json
from pathlib import Path

from ai_kb.storage.index import Index


def _fts_terms(query: str) -> str:
    """
    Build an FTS5 query that ORs individual meaningful tokens.
    Splits on whitespace and punctuation, drops tokens shorter than 2 chars.
    e.g. "jenkins mcp问题" → '"jenkins" OR "mcp" OR "mcp问题"'
    """
    import re
    # Split on whitespace / common punctuation, keep original multi-word as one candidate too
    tokens = re.split(r'[\s,，。？！、:：]+', query.strip())
    tokens = [t for t in tokens if len(t) >= 2]
    if not tokens:
        return query
    # Always include the full query as a phrase candidate
    candidates = list(dict.fromkeys(tokens))  # deduplicate, preserve order
    escaped = [f'"{t.replace(chr(34), "")}"' for t in candidates]
    return " OR ".join(escaped)


def keyword_search(index: Index, query: str, limit: int = 20) -> list[dict]:
    """Search using SQLite FTS5 with multi-strategy fallback."""
    # Strategy 1: exact phrase match (best for short, precise queries)
    safe_query = query.replace('"', '""')
    try:
        results = index.search(f'"{safe_query}"', limit=limit)
        if results:
            return results
    except Exception:
        pass

    # Strategy 2: OR across individual tokens (handles mixed Chinese/English)
    try:
        results = index.search(_fts_terms(query), limit=limit)
        if results:
            return results
    except Exception:
        pass

    # Strategy 3: bare unquoted (FTS5 default tokenizer)
    try:
        return index.search(safe_query, limit=limit)
    except Exception:
        return []


def relevance_search(index: Index, query: str, limit: int = 10) -> list[dict]:
    """
    Simple relevance scoring: keyword match + value weight.
    Returns top results sorted by estimated relevance.
    """
    results = keyword_search(index, query, limit=limit * 3)
    if not results:
        return []

    query_words = set(query.lower().split())

    def score(row: dict) -> float:
        text = " ".join([
            row.get("project", ""),
            row.get("first_prompt", ""),
            row.get("summary", ""),
            row.get("tags", ""),
        ]).lower()
        # Count query word hits
        hits = sum(1 for w in query_words if w in text)
        # Weight by value score
        value = row.get("value", 2)
        return hits * 10 + value

    results.sort(key=score, reverse=True)
    return results[:limit]


def format_result(row: dict, idx: int) -> str:
    """Format a single search result for terminal display."""
    value = row.get("value", 2)
    stars = "⭐" * value
    date = (row.get("created") or "")[:10]
    project = row.get("project", "")
    first_prompt = (row.get("first_prompt") or "")[:80]
    summary = (row.get("summary") or "")[:120]
    vault_path = row.get("vault_path", "")

    tags_raw = row.get("tags", "[]")
    try:
        tags = json.loads(tags_raw)
        tags_str = " ".join(f"#{t}" for t in tags)
    except Exception:
        tags_str = tags_raw

    lines = [
        f"[{idx}] {stars}  {date}  [{project}]",
        f"    问: {first_prompt}",
        f"    摘: {summary}",
        f"    {tags_str}",
        f"    📄 {vault_path}",
    ]
    return "\n".join(lines)


def format_context_snippet(rows: list[dict]) -> str:
    """Generate a context snippet for pasting into a new AI conversation."""
    if not rows:
        return ""

    lines = ["【历史相关对话参考 — 可直接粘贴到新对话开头】", ""]
    for row in rows:
        date = (row.get("created") or "")[:10]
        project = row.get("project", "")
        summary = (row.get("summary") or "")[:200]
        vault_path = row.get("vault_path", "")

        lines.append(f"📅 {date}  项目: {project}")
        lines.append(f"摘要: {summary}")
        lines.append(f"完整对话: {vault_path}")
        lines.append("")

    lines.append("如需参考以上历史内容，请告知。")
    return "\n".join(lines)
