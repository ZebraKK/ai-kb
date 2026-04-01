"""Call Claude API to generate tags and value score for a session."""
from __future__ import annotations

import json

import anthropic

from ai_kb.config import Config
from ai_kb.models import Message, Session


def _build_client(cfg: Config) -> anthropic.Anthropic:
    api_key = cfg.get_api_key()
    base_url = cfg.get_base_url()

    kwargs: dict = {"api_key": api_key}
    if base_url:
        kwargs["base_url"] = base_url
        # Some enterprise gateways expect Authorization: Bearer <token>
        # The anthropic SDK sends x-api-key by default; override with auth_token
        # so the SDK uses "Authorization: Bearer" instead.
        kwargs["auth_token"] = api_key
        kwargs["api_key"] = "placeholder"  # required by SDK but overridden by auth_token

    return anthropic.Anthropic(**kwargs)


def generate_summary(session: Session, cfg: Config) -> str:
    """Generate a summary for sessions that don't have one (non-Claude-Code sources)."""
    if session.summary:
        return session.summary

    # Use the first 6 messages as sample
    sample = session.messages[:6]
    if not sample:
        return session.first_prompt or ""

    formatted = "\n\n".join(
        f"{'用户' if m.role == 'user' else 'AI'}: {m.text[:500]}"
        for m in sample
    )

    client = _build_client(cfg)
    resp = client.messages.create(
        model=cfg.claude_model,
        max_tokens=300,
        messages=[{
            "role": "user",
            "content": (
                "请用2-3句话（中文）概括以下AI对话的主要内容和结论：\n\n"
                f"{formatted}"
            ),
        }],
    )
    return resp.content[0].text.strip()


def analyze_session(session: Session, cfg: Config) -> dict:
    """
    Generate tags and value score for a session.

    Returns:
        {
            "tags": ["标签1", "标签2", ...],
            "value": 3,
            "value_reason": "..."
        }
    """
    summary = session.summary or session.first_prompt or ""
    first_prompt = session.first_prompt or ""

    prompt = f"""根据以下AI对话的信息，提取标签并评估价值。

项目名：{session.project}
第一个问题：{first_prompt[:200]}
对话摘要：{summary[:500]}

请返回 JSON（只返回JSON，不要其他文字）：
{{
  "tags": ["标签1", "标签2", "标签3"],
  "value": 3,
  "value_reason": "一句话说明价值评分原因"
}}

标签要求：
- {cfg.tag_count} 个左右，中文
- 包含技术领域词汇（如"Go语言"、"数据库"、"性能优化"）
- 包含话题类型词汇（如"调试"、"架构设计"、"学习笔记"）
- 不要过于宽泛（避免"编程"、"AI"这类词）

价值评分标准（1-5）：
- 5：深度技术讨论，有重要决策或关键知识点
- 4：有实质性内容，未来可能参考
- 3：一般性讨论，有一定参考价值
- 2：简单问答，参考价值不高
- 1：琐碎内容，几乎无参考价值"""

    client = _build_client(cfg)
    resp = client.messages.create(
        model=cfg.claude_model,
        max_tokens=300,
        messages=[{"role": "user", "content": prompt}],
    )

    raw = resp.content[0].text.strip()
    # Strip markdown code fences if present
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        # Fallback: extract what we can
        result = {
            "tags": [session.project] if session.project else ["未分类"],
            "value": 2,
            "value_reason": "自动分析失败，使用默认值",
        }

    # Validate and normalize
    tags = result.get("tags", [])
    if not isinstance(tags, list):
        tags = [str(tags)]
    tags = [str(t).strip() for t in tags if t][:6]

    value = result.get("value", 2)
    try:
        value = max(1, min(5, int(value)))
    except (TypeError, ValueError):
        value = 2

    return {
        "tags": tags,
        "value": value,
        "value_reason": str(result.get("value_reason", "")),
    }
