#!/usr/bin/env python3
"""
Claude Code Hook — UserPromptSubmit

When the user sends a message, this script searches the ai-kb knowledge base
for related historical conversations and injects a notice into Claude's context.

Protocol (Claude Code hooks):
  stdin:  JSON  {"user_prompt": "the user's message", ...}
  stdout: JSON  {"systemMessage": "text Claude sees before responding"}
  exit 0: proceed normally
  exit 2: block the action (not used here)

Usage (configured in ~/.claude/settings.json):
  {
    "hooks": {
      "UserPromptSubmit": [{
        "hooks": [{"type": "command", "command": "python3 /path/to/hooks/context_hook.py", "timeout": 15}]
      }]
    }
  }
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path


# ── helpers ──────────────────────────────────────────────────────────────────

def strip_ansi(text: str) -> str:
    """Remove ANSI escape codes from rich/terminal output."""
    return re.sub(r'\x1b\[[0-9;]*[mGKHF]', '', text)


def find_ai_kb() -> list[str]:
    """Locate the ai-kb executable. Returns a command prefix list."""
    # 1. Installed command in common macOS user-install location
    for user_bin in [
        Path.home() / "Library" / "Python" / "3.9" / "bin" / "ai-kb",
        Path.home() / "Library" / "Python" / "3.10" / "bin" / "ai-kb",
        Path.home() / "Library" / "Python" / "3.11" / "bin" / "ai-kb",
        Path.home() / "Library" / "Python" / "3.12" / "bin" / "ai-kb",
    ]:
        if user_bin.exists():
            return [str(user_bin)]

    # 2. Installed command on PATH
    for path_dir in os.environ.get("PATH", "").split(":"):
        exe = Path(path_dir) / "ai-kb"
        if exe.exists():
            return [str(exe)]

    # 3. Fall back: run cli.py directly with current interpreter
    script_dir = Path(__file__).parent.parent
    candidate = script_dir / "ai_kb" / "cli.py"
    if candidate.exists():
        return [sys.executable, str(candidate)]

    # 4. Last resort: hope it's on PATH
    return ["ai-kb"]


def output(system_message: str) -> None:
    """Write the hook response JSON to stdout."""
    print(json.dumps({"systemMessage": system_message}, ensure_ascii=False))


# ── main ─────────────────────────────────────────────────────────────────────

def main() -> None:
    # Read hook payload from stdin
    try:
        payload = json.loads(sys.stdin.read())
    except (json.JSONDecodeError, OSError):
        output("")
        return

    user_prompt = payload.get("user_prompt", "").strip()

    # Skip if the prompt is too short to be meaningful
    if len(user_prompt) < 5:
        output("")
        return

    # Locate the config file relative to this hook script
    config_path = Path(__file__).parent.parent / "config.yaml"

    ai_kb_prefix = find_ai_kb()
    cmd = ai_kb_prefix + ["context", "--auto", "--query", user_prompt]
    if config_path.exists():
        cmd += ["--config", str(config_path)]

    env = {**os.environ, "NO_COLOR": "1"}

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=12,
            env=env,
        )
        raw = strip_ansi(result.stdout).strip()
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        output("")
        return

    # Only inject if there's actual content (auto mode is silent when empty)
    if raw:
        output(raw)
    else:
        output("")


if __name__ == "__main__":
    main()
