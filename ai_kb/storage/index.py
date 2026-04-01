"""SQLite index for fast search and incremental sync tracking."""
from __future__ import annotations

import sqlite3
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id   TEXT PRIMARY KEY,
    source       TEXT NOT NULL,
    project      TEXT NOT NULL,
    first_prompt TEXT NOT NULL DEFAULT '',
    summary      TEXT NOT NULL DEFAULT '',
    tags         TEXT NOT NULL DEFAULT '',   -- JSON array string
    value        INTEGER NOT NULL DEFAULT 2,
    message_count INTEGER NOT NULL DEFAULT 0,
    created      TEXT NOT NULL DEFAULT '',
    modified     TEXT NOT NULL DEFAULT '',
    vault_path   TEXT NOT NULL DEFAULT '',   -- relative path in vault
    file_mtime   INTEGER NOT NULL DEFAULT 0,
    processed_at TEXT NOT NULL DEFAULT ''
);

CREATE VIRTUAL TABLE IF NOT EXISTS sessions_fts USING fts5(
    session_id UNINDEXED,
    project,
    first_prompt,
    summary,
    tags,
    content='sessions',
    content_rowid='rowid'
);

CREATE TRIGGER IF NOT EXISTS sessions_ai AFTER INSERT ON sessions BEGIN
    INSERT INTO sessions_fts(rowid, session_id, project, first_prompt, summary, tags)
    VALUES (new.rowid, new.session_id, new.project, new.first_prompt, new.summary, new.tags);
END;

CREATE TRIGGER IF NOT EXISTS sessions_ad AFTER DELETE ON sessions BEGIN
    INSERT INTO sessions_fts(sessions_fts, rowid, session_id, project, first_prompt, summary, tags)
    VALUES ('delete', old.rowid, old.session_id, old.project, old.first_prompt, old.summary, old.tags);
END;

CREATE TRIGGER IF NOT EXISTS sessions_au AFTER UPDATE ON sessions BEGIN
    INSERT INTO sessions_fts(sessions_fts, rowid, session_id, project, first_prompt, summary, tags)
    VALUES ('delete', old.rowid, old.session_id, old.project, old.first_prompt, old.summary, old.tags);
    INSERT INTO sessions_fts(rowid, session_id, project, first_prompt, summary, tags)
    VALUES (new.rowid, new.session_id, new.project, new.first_prompt, new.summary, new.tags);
END;
"""


class Index:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db_path))
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def is_processed(self, session_id: str, file_mtime: int) -> bool:
        """Return True if session was already processed and source file hasn't changed."""
        row = self.conn.execute(
            "SELECT file_mtime FROM sessions WHERE session_id = ?", (session_id,)
        ).fetchone()
        if row is None:
            return False
        return row["file_mtime"] >= file_mtime

    def upsert(
        self,
        session_id: str,
        source: str,
        project: str,
        first_prompt: str,
        summary: str,
        tags: list[str],
        value: int,
        message_count: int,
        created: str,
        modified: str,
        vault_path: str,
        file_mtime: int,
        processed_at: str,
    ):
        import json as _json
        tags_str = _json.dumps(tags, ensure_ascii=False)
        self.conn.execute(
            """
            INSERT INTO sessions
                (session_id, source, project, first_prompt, summary, tags, value,
                 message_count, created, modified, vault_path, file_mtime, processed_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(session_id) DO UPDATE SET
                source=excluded.source,
                project=excluded.project,
                first_prompt=excluded.first_prompt,
                summary=excluded.summary,
                tags=excluded.tags,
                value=excluded.value,
                message_count=excluded.message_count,
                created=excluded.created,
                modified=excluded.modified,
                vault_path=excluded.vault_path,
                file_mtime=excluded.file_mtime,
                processed_at=excluded.processed_at
            """,
            (session_id, source, project, first_prompt, summary, tags_str, value,
             message_count, created, modified, vault_path, file_mtime, processed_at),
        )
        self.conn.commit()

    def get_user_tags(self, session_id: str) -> list[str] | None:
        """Return existing tags for a session (to preserve manual edits)."""
        import json as _json
        row = self.conn.execute(
            "SELECT tags FROM sessions WHERE session_id = ?", (session_id,)
        ).fetchone()
        if row is None:
            return None
        try:
            return _json.loads(row["tags"])
        except Exception:
            return None

    def search(self, query: str, limit: int = 20) -> list[dict]:
        """Full-text search using FTS5."""
        rows = self.conn.execute(
            """
            SELECT s.session_id, s.source, s.project, s.first_prompt,
                   s.summary, s.tags, s.value, s.created, s.vault_path,
                   rank
            FROM sessions_fts
            JOIN sessions s ON sessions_fts.session_id = s.session_id
            WHERE sessions_fts MATCH ?
            ORDER BY rank, s.value DESC
            LIMIT ?
            """,
            (query, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_all(self, limit: int = 1000, offset: int = 0) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM sessions ORDER BY created DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        return [dict(r) for r in rows]

    def close(self):
        self.conn.close()
