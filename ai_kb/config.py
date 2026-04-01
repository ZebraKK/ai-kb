"""Configuration loading."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import yaml


def _expand(path: str) -> Path:
    return Path(os.path.expanduser(path))


class Config:
    def __init__(self, cfg: dict):
        self._cfg = cfg

    @property
    def claude_dir(self) -> Path:
        return _expand(self._cfg.get("claude_dir", "~/.claude/projects"))

    @property
    def vault_path(self) -> Path:
        return _expand(self._cfg.get("vault_path", "~/xwill/ai-kb/vault"))

    @property
    def db_path(self) -> Path:
        return _expand(self._cfg.get("db_path", "~/xwill/ai-kb/ai_kb.db"))

    @property
    def claude_model(self) -> str:
        return self._cfg.get("claude_api", {}).get("model", "claude-haiku-4-5-20251001")

    @property
    def claude_base_url(self) -> str | None:
        url = self._cfg.get("claude_api", {}).get("base_url", "")
        return url or None

    @property
    def max_messages(self) -> int:
        return self._cfg.get("sync", {}).get("max_messages", 200)

    @property
    def include_full_conversation(self) -> bool:
        return self._cfg.get("sync", {}).get("include_full_conversation", True)

    @property
    def context_max_results(self) -> int:
        return self._cfg.get("context", {}).get("max_results", 5)

    @property
    def context_min_relevance(self) -> float:
        return self._cfg.get("context", {}).get("min_relevance", 0.3)

    @property
    def context_auto_silent(self) -> bool:
        return self._cfg.get("context", {}).get("auto_silent_on_empty", True)

    @property
    def tag_count(self) -> int:
        return self._cfg.get("tags", {}).get("count", 4)

    def get_api_key(self) -> str:
        """Resolve API key: env var → apiKeyHelper → settings.json helper command."""
        # 1. Environment variable (set by Claude Code itself)
        if key := os.environ.get("ANTHROPIC_API_KEY"):
            return key

        # 2. Explicit key in config
        if key := self._cfg.get("claude_api", {}).get("api_key_helper", ""):
            return key

        # 3. Run the apiKeyHelper command from ~/.claude/settings.json
        settings_path = Path.home() / ".claude" / "settings.json"
        if settings_path.exists():
            settings = json.loads(settings_path.read_text())
            helper_cmd = settings.get("apiKeyHelper", "")
            if helper_cmd:
                try:
                    result = subprocess.run(
                        helper_cmd, shell=True, capture_output=True, text=True, timeout=30
                    )
                    if result.returncode == 0:
                        return result.stdout.strip()
                except subprocess.TimeoutExpired:
                    pass

        raise RuntimeError(
            "Cannot resolve Claude API key. "
            "Set ANTHROPIC_API_KEY environment variable or configure apiKeyHelper in ~/.claude/settings.json"
        )

    def get_base_url(self) -> str | None:
        """Get base URL: config → settings.json ANTHROPIC_BASE_URL."""
        if self.claude_base_url:
            return self.claude_base_url

        settings_path = Path.home() / ".claude" / "settings.json"
        if settings_path.exists():
            settings = json.loads(settings_path.read_text())
            env = settings.get("env", {})
            return env.get("ANTHROPIC_BASE_URL") or None

        return None


def load_config(path: str | Path | None = None) -> Config:
    if path is None:
        # Default: look next to this package or in current dir
        candidates = [
            Path(__file__).parent.parent / "config.yaml",
            Path.cwd() / "config.yaml",
        ]
        for c in candidates:
            if c.exists():
                path = c
                break

    if path and Path(path).exists():
        raw = yaml.safe_load(Path(path).read_text()) or {}
    else:
        raw = {}

    return Config(raw)
