"""ai-kb CLI — AI conversation knowledge base."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from ai_kb.config import load_config
from ai_kb.models import Session

app = typer.Typer(
    name="ai-kb",
    help="AI 对话知识库 — 记录、整理、搜索你与 AI 的每日对话",
    no_args_is_help=True,
)
console = Console()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# sync
# ---------------------------------------------------------------------------

@app.command()
def sync(
    config_path: Optional[Path] = typer.Option(None, "--config", "-c", help="配置文件路径"),
    force: bool = typer.Option(False, "--force", "-f", help="强制重新处理所有会话（忽略增量缓存）"),
    dry_run: bool = typer.Option(False, "--dry-run", help="仅扫描，不写文件"),
    limit: Optional[int] = typer.Option(None, "--limit", "-n", help="最多处理 N 个会话（用于测试）"),
):
    """同步 Claude Code 历史对话到知识库。"""
    cfg = load_config(config_path)

    from ai_kb.capture.claude_code import scan_projects
    from ai_kb.process.analyzer import analyze_session, generate_summary
    from ai_kb.storage.index import Index
    from ai_kb.storage.vault import get_vault_relative_path, read_existing_tags, write_session

    index = Index(cfg.db_path)

    console.print(f"[bold]扫描 Claude Code 数据目录：[/bold] {cfg.claude_dir}")

    with Progress(SpinnerColumn(), TextColumn("{task.description}"), console=console) as progress:
        task = progress.add_task("读取 sessions-index...", total=None)
        sessions = scan_projects(
            cfg.claude_dir,
            max_messages=cfg.max_messages,
            load_messages=cfg.include_full_conversation,
        )
        progress.update(task, description=f"找到 {len(sessions)} 个会话")

    console.print(f"找到 [bold]{len(sessions)}[/bold] 个会话")

    if limit:
        sessions = sessions[:limit]

    new_count = 0
    skip_count = 0
    error_count = 0

    for i, session in enumerate(sessions, 1):
        # Skip already-processed sessions (unless force)
        if not force and index.is_processed(session.id, session.file_mtime):
            skip_count += 1
            continue

        console.print(
            f"[{i}/{len(sessions)}] 处理: [{session.project}] {session.first_prompt[:60]}...",
            highlight=False,
        )

        if dry_run:
            new_count += 1
            continue

        try:
            # Generate summary if missing (also optional — falls back to firstPrompt)
            try:
                summary = generate_summary(session, cfg)
                session.summary = summary
            except Exception as e:
                console.print(f"  [yellow]摘要生成跳过（API 不可用）:[/yellow] {e}")
                summary = session.summary or session.first_prompt or ""

            # Check if user has manually edited tags in vault (preserve them)
            existing_tags = index.get_user_tags(session.id)

            # Call Claude API for tags and value (optional — skip on failure)
            tags: list[str] = []
            value = 2
            try:
                analysis = analyze_session(session, cfg)
                tags = analysis["tags"]
                value = analysis["value"]
            except Exception as e:
                console.print(f"  [yellow]标签生成跳过（API 不可用）:[/yellow] {e}")
                tags = [session.project] if session.project else ["未分类"]
                value = 2

            # Merge: keep manual tags not in auto-generated set
            if existing_tags:
                auto_set = set(tags)
                extra = [t for t in existing_tags if t not in auto_set]
                tags = tags + extra

            # Write to vault
            file_path = write_session(session, tags, value, summary, cfg.vault_path)
            rel_path = get_vault_relative_path(file_path, cfg.vault_path)

            # Update index
            index.upsert(
                session_id=session.id,
                source=session.source,
                project=session.project,
                first_prompt=session.first_prompt,
                summary=summary,
                tags=tags,
                value=value,
                message_count=session.message_count,
                created=session.created,
                modified=session.modified,
                vault_path=rel_path,
                file_mtime=session.file_mtime,
                processed_at=_now_iso(),
            )
            new_count += 1

        except Exception as e:
            console.print(f"  [red]错误:[/red] {e}")
            error_count += 1

    index.close()

    suffix = " [dim](dry-run)[/dim]" if dry_run else ""
    console.print(
        f"\n[bold green]完成{suffix}:[/bold green] "
        f"新增 {new_count}，跳过 {skip_count}，错误 {error_count}"
    )


# ---------------------------------------------------------------------------
# import
# ---------------------------------------------------------------------------

@app.command("import")
def import_cmd(
    source: str = typer.Option(..., "--source", "-s", help="来源平台: chatgpt | gemini"),
    file: Path = typer.Option(..., "--file", "-f", help="导出文件路径"),
    config_path: Optional[Path] = typer.Option(None, "--config", "-c"),
):
    """导入其他 AI 平台的对话导出文件（ChatGPT / Gemini）。"""
    cfg = load_config(config_path)

    from ai_kb.capture.importer import parse_chatgpt, parse_gemini
    from ai_kb.process.analyzer import analyze_session, generate_summary
    from ai_kb.storage.index import Index
    from ai_kb.storage.vault import get_vault_relative_path, write_session

    if source == "chatgpt":
        sessions = parse_chatgpt(file)
    elif source == "gemini":
        sessions = parse_gemini(file)
    else:
        console.print(f"[red]不支持的来源：{source}[/red]（支持：chatgpt, gemini）")
        raise typer.Exit(1)

    console.print(f"解析到 [bold]{len(sessions)}[/bold] 个对话")

    index = Index(cfg.db_path)
    new_count = 0

    for i, session in enumerate(sessions, 1):
        console.print(f"[{i}/{len(sessions)}] 处理: {session.first_prompt[:60]}")
        try:
            summary = generate_summary(session, cfg)
            session.summary = summary
            analysis = analyze_session(session, cfg)
            file_path = write_session(session, analysis["tags"], analysis["value"], summary, cfg.vault_path)
            rel_path = get_vault_relative_path(file_path, cfg.vault_path)
            index.upsert(
                session_id=session.id,
                source=session.source,
                project=session.project,
                first_prompt=session.first_prompt,
                summary=summary,
                tags=analysis["tags"],
                value=analysis["value"],
                message_count=session.message_count,
                created=session.created,
                modified=session.modified,
                vault_path=rel_path,
                file_mtime=0,
                processed_at=_now_iso(),
            )
            new_count += 1
        except Exception as e:
            console.print(f"  [red]错误:[/red] {e}")

    index.close()
    console.print(f"\n[bold green]完成：[/bold green] 导入 {new_count} 个对话")


# ---------------------------------------------------------------------------
# paste
# ---------------------------------------------------------------------------

@app.command()
def paste(
    source: str = typer.Option("manual", "--source", "-s", help="来源名称，如 kimi、deepseek"),
    project: str = typer.Option("手动导入", "--project", "-p", help="对话分组名"),
    config_path: Optional[Path] = typer.Option(None, "--config", "-c"),
):
    """交互式粘贴对话内容（适用于无导出功能的 AI 平台）。"""
    cfg = load_config(config_path)

    from ai_kb.capture.importer import interactive_paste
    from ai_kb.process.analyzer import analyze_session, generate_summary
    from ai_kb.storage.index import Index
    from ai_kb.storage.vault import get_vault_relative_path, write_session

    session = interactive_paste(source=source, project=project)
    if session is None:
        return

    console.print(f"\n解析到 {session.message_count} 条消息，正在分析...")

    try:
        summary = generate_summary(session, cfg)
        session.summary = summary
        analysis = analyze_session(session, cfg)

        index = Index(cfg.db_path)
        file_path = write_session(session, analysis["tags"], analysis["value"], summary, cfg.vault_path)
        rel_path = get_vault_relative_path(file_path, cfg.vault_path)
        index.upsert(
            session_id=session.id,
            source=session.source,
            project=session.project,
            first_prompt=session.first_prompt,
            summary=summary,
            tags=analysis["tags"],
            value=analysis["value"],
            message_count=session.message_count,
            created=session.created,
            modified=session.modified,
            vault_path=rel_path,
            file_mtime=0,
            processed_at=_now_iso(),
        )
        index.close()

        console.print(f"[bold green]已保存：[/bold green] {rel_path}")
        console.print(f"标签: {' '.join('#' + t for t in analysis['tags'])}")
        console.print(f"价值: {'⭐' * analysis['value']}")
    except Exception as e:
        console.print(f"[red]错误：{e}[/red]")


# ---------------------------------------------------------------------------
# search
# ---------------------------------------------------------------------------

@app.command()
def search(
    query: str = typer.Argument(..., help="搜索关键词"),
    limit: int = typer.Option(10, "--limit", "-n", help="最多返回 N 条结果"),
    config_path: Optional[Path] = typer.Option(None, "--config", "-c"),
):
    """在知识库中搜索对话。"""
    cfg = load_config(config_path)

    from ai_kb.search.searcher import format_result, relevance_search
    from ai_kb.storage.index import Index

    index = Index(cfg.db_path)
    results = relevance_search(index, query, limit=limit)
    index.close()

    if not results:
        console.print(f"[yellow]未找到与「{query}」相关的对话[/yellow]")
        return

    console.print(f"\n找到 [bold]{len(results)}[/bold] 条相关对话：\n")
    for i, row in enumerate(results, 1):
        console.print(format_result(row, i))
        console.print()


# ---------------------------------------------------------------------------
# context
# ---------------------------------------------------------------------------

@app.command()
def context(
    query: Optional[str] = typer.Argument(None, help="你打算讨论的话题或问题"),
    query_opt: Optional[str] = typer.Option(None, "--query", "-q", help="话题（与 positional 参数等价，hook 脚本使用此选项）"),
    auto: bool = typer.Option(False, "--auto", help="自动模式（由 hook 调用，无结果时静默）"),
    limit: int = typer.Option(0, "--limit", "-n", help="最多显示 N 条（0 = 使用配置默认值）"),
    snippet: bool = typer.Option(False, "--snippet", help="输出可粘贴的上下文片段"),
    config_path: Optional[Path] = typer.Option(None, "--config", "-c"),
):
    """新对话前，搜索相关历史对话，辅助构建上下文。"""
    # Accept query via positional arg or --query option (hook script uses --query)
    resolved_query = query_opt or query
    if not resolved_query:
        console.print("[red]请提供搜索话题（positional 参数或 --query 选项）[/red]")
        raise typer.Exit(1)
    query = resolved_query

    cfg = load_config(config_path)
    max_results = limit or cfg.context_max_results

    from ai_kb.search.searcher import format_context_snippet, format_result, relevance_search
    from ai_kb.storage.index import Index

    index = Index(cfg.db_path)
    results = relevance_search(index, query, limit=max_results)
    index.close()

    # Filter by minimum relevance (simple heuristic: value >= 2)
    results = [r for r in results if r.get("value", 1) >= 2]

    if not results:
        if not (auto and cfg.context_auto_silent):
            console.print(f"[dim]未找到与「{query}」相关的历史对话[/dim]")
        return

    if auto:
        # Auto mode: output a compact notice for Claude Code hook to inject
        console.print("\n---")
        console.print(f"[AI-KB] 发现 {len(results)} 段相关历史对话：")
        for r in results:
            date = (r.get("created") or "")[:10]
            project = r.get("project", "")
            first_prompt = (r.get("first_prompt") or "")[:60]
            console.print(f"  • {date} [{project}] {first_prompt}")
        console.print("是否要把相关历史加入此次对话的上下文？可以回复「是，加入历史 #1 #2」")
        console.print("---\n")
        return

    # Interactive mode
    console.print(f"\n[bold]找到 {len(results)} 段相关历史对话：[/bold]\n")
    for i, row in enumerate(results, 1):
        console.print(format_result(row, i))
        console.print()

    if snippet:
        console.print("\n" + "=" * 60)
        console.print("[bold]可粘贴的上下文片段：[/bold]\n")
        console.print(format_context_snippet(results))
    else:
        generate = typer.confirm("\n是否生成可粘贴的上下文片段？", default=False)
        if generate:
            console.print("\n" + "=" * 60)
            console.print(format_context_snippet(results))


# ---------------------------------------------------------------------------
# tag
# ---------------------------------------------------------------------------

@app.command()
def tag(
    session_id: str = typer.Option(..., "--session", "-s", help="会话 ID（前8位即可）"),
    add: Optional[str] = typer.Option(None, "--add", "-a", help="追加标签（逗号分隔）"),
    value: Optional[int] = typer.Option(None, "--value", "-v", help="更新价值评分（1-5）"),
    config_path: Optional[Path] = typer.Option(None, "--config", "-c"),
):
    """手动追加标签或修改价值评分。"""
    cfg = load_config(config_path)

    from ai_kb.storage.index import Index

    index = Index(cfg.db_path)

    # Find session by partial ID
    rows = index.conn.execute(
        "SELECT * FROM sessions WHERE session_id LIKE ?", (f"{session_id}%",)
    ).fetchall()

    if not rows:
        console.print(f"[red]未找到 session：{session_id}[/red]")
        index.close()
        raise typer.Exit(1)

    if len(rows) > 1:
        console.print(f"[yellow]找到多个匹配，请提供更长的 ID 前缀[/yellow]")
        for r in rows:
            console.print(f"  {r['session_id'][:12]}... [{r['project']}]")
        index.close()
        raise typer.Exit(1)

    row = dict(rows[0])
    existing_tags = json.loads(row.get("tags", "[]"))
    new_value = value or row.get("value", 2)

    if add:
        new_tags_raw = [t.strip() for t in add.split(",") if t.strip()]
        for t in new_tags_raw:
            if t not in existing_tags:
                existing_tags.append(t)

    index.upsert(
        session_id=row["session_id"],
        source=row["source"],
        project=row["project"],
        first_prompt=row["first_prompt"],
        summary=row["summary"],
        tags=existing_tags,
        value=new_value,
        message_count=row["message_count"],
        created=row["created"],
        modified=row["modified"],
        vault_path=row["vault_path"],
        file_mtime=row["file_mtime"],
        processed_at=_now_iso(),
    )

    # Also update the vault file
    if row.get("vault_path"):
        vault_file = cfg.vault_path / row["vault_path"]
        if vault_file.exists():
            content = vault_file.read_text(encoding="utf-8")
            tags_str = ", ".join(f'"{t}"' for t in existing_tags)
            import re
            content = re.sub(
                r'^tags:\s*\[.*?\]',
                f'tags: [{tags_str}]',
                content,
                flags=re.MULTILINE,
            )
            content = re.sub(
                r'^value:\s*\d+',
                f'value: {new_value}',
                content,
                flags=re.MULTILINE,
            )
            vault_file.write_text(content, encoding="utf-8")

    index.close()
    console.print(f"[bold green]已更新：[/bold green]")
    console.print(f"  标签: {' '.join('#' + t for t in existing_tags)}")
    console.print(f"  价值: {'⭐' * new_value}")


# ---------------------------------------------------------------------------
# stats
# ---------------------------------------------------------------------------

@app.command()
def stats(
    config_path: Optional[Path] = typer.Option(None, "--config", "-c"),
):
    """显示知识库统计信息。"""
    cfg = load_config(config_path)

    from ai_kb.storage.index import Index

    index = Index(cfg.db_path)
    rows = index.conn.execute("""
        SELECT
            COUNT(*) as total,
            SUM(message_count) as total_messages,
            COUNT(DISTINCT source) as sources,
            COUNT(DISTINCT project) as projects,
            MIN(created) as earliest,
            MAX(created) as latest
        FROM sessions
    """).fetchone()

    if not rows or rows["total"] == 0:
        console.print("[yellow]知识库为空，请先运行 ai-kb sync[/yellow]")
        index.close()
        return

    table = Table(title="知识库统计")
    table.add_column("指标", style="bold")
    table.add_column("数值")

    table.add_row("总会话数", str(rows["total"]))
    table.add_row("总消息数", str(rows["total_messages"] or 0))
    table.add_row("涉及平台数", str(rows["sources"]))
    table.add_row("涉及项目数", str(rows["projects"]))
    table.add_row("最早记录", (rows["earliest"] or "")[:10])
    table.add_row("最新记录", (rows["latest"] or "")[:10])

    console.print(table)

    # Top tags
    tag_rows = index.conn.execute("SELECT tags FROM sessions").fetchall()
    from collections import Counter
    tag_counter: Counter = Counter()
    for r in tag_rows:
        try:
            for t in json.loads(r["tags"]):
                tag_counter[t] += 1
        except Exception:
            pass

    if tag_counter:
        console.print("\n[bold]热门标签 Top 10：[/bold]")
        for tag_name, count in tag_counter.most_common(10):
            console.print(f"  #{tag_name}  ({count}次)")

    index.close()


if __name__ == "__main__":
    app()
