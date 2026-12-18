"""State persistence, Route 3 public feed builder, and Markdown digest generator."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any

from src.models import Opportunity, utc_now_iso


def load_json_file(path: Path, default: Any) -> Any:
    """Safely load JSON with UTF-8 encoding."""
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def save_json_file(path: Path, data: Any) -> None:
    """Write formatted JSON with explicit UTF-8 encoding."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_seen_registry(data_dir: Path) -> dict[str, str]:
    """Load map of seen opportunity_id -> first_seen_iso."""
    raw = load_json_file(data_dir / "seen.json", {})
    return raw if isinstance(raw, dict) else {}


def load_archive(data_dir: Path) -> list[Opportunity]:
    """Load historical archived opportunities."""
    raw = load_json_file(data_dir / "opportunities.json", [])
    if not isinstance(raw, list):
        return []
    return [Opportunity.from_dict(item) for item in raw if isinstance(item, dict)]


def merge_and_save_archive(
    data_dir: Path,
    new_items: list[Opportunity],
    seen_registry: dict[str, str],
    archive_limit: int = 200,
) -> list[Opportunity]:
    """Merge new opportunities into historical archive, update seen.json, and save."""
    existing = load_archive(data_dir)
    merged: dict[str, Opportunity] = {item.id: item for item in existing}

    now_iso = utc_now_iso()
    for item in new_items:
        prev = merged.get(item.id)
        if prev is not None and item.ai_triage is None and prev.ai_triage is not None:
            item.ai_triage = prev.ai_triage
        merged[item.id] = item
        if item.id not in seen_registry:
            seen_registry[item.id] = now_iso

    ordered = sorted(
        merged.values(),
        key=lambda o: (o.fetched_at, o.score, o.budget_usd_est),
        reverse=True,
    )[:archive_limit]

    save_json_file(data_dir / "seen.json", seen_registry)
    save_json_file(data_dir / "opportunities.json", [item.to_dict() for item in ordered])
    return ordered


def build_public_feed(
    opportunities: list[Opportunity],
    config: dict[str, Any],
    stats_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build sanitized JSON payload consumed by Route 3 static web app & Cloudflare Worker."""
    limit = int(config.get("public_feed_limit", 30))
    top_items = sorted(
        opportunities,
        key=lambda o: (o.score, o.budget_usd_est),
        reverse=True,
    )[:limit]

    source_counts = Counter(item.source for item in top_items)
    high_score_count = sum(1 for item in top_items if item.score >= 60)
    bounty_pool_usd = round(sum(item.budget_usd_est for item in top_items), 2)

    now_utc = datetime.now(timezone.utc)
    cst_tz = timezone(timedelta(hours=8))
    updated_cst = now_utc.astimezone(cst_tz).strftime("%Y-%m-%d %H:%M CST")

    feed_items = []
    for item in top_items:
        triage = item.ai_triage or {}
        feed_items.append(
            {
                "id": item.id,
                "source": item.source,
                "title": item.title,
                "url": item.url,
                "summary": item.summary[:320],
                "budget_text": item.budget_text,
                "budget_usd_est": item.budget_usd_est,
                "currency": item.currency,
                "tags": item.tags[:6],
                "comments_count": item.comments_count,
                "created_at": item.created_at,
                "fetched_at": item.fetched_at,
                "score": item.score,
                "score_reasons": item.score_reasons,
                "ai_triage": {
                    "summary_zh": triage.get("summary_zh", ""),
                    "difficulty": triage.get("difficulty", ""),
                    "estimated_hours": triage.get("estimated_hours", ""),
                    "fit_reason": triage.get("fit_reason", ""),
                    "action_plan": triage.get("action_plan", ""),
                    "pitch_draft": triage.get("pitch_draft", ""),
                    "red_flags": triage.get("red_flags", ""),
                    "provider": triage.get("provider", ""),
                }
                if triage
                else None,
            }
        )

    stats = {
        "total_items": len(feed_items),
        "high_score_count": high_score_count,
        "estimated_pool_usd": bounty_pool_usd,
        "source_breakdown": dict(source_counts),
        "updated_utc": now_utc.replace(microsecond=0).isoformat(),
        "updated_cst": updated_cst,
    }
    if stats_override:
        stats.update(stats_override)

    return {
        "meta": {
            "version": "1.0",
            "generated_at": now_utc.replace(microsecond=0).isoformat(),
        },
        "monetization": config.get("monetization", {}),
        "stats": stats,
        "items": feed_items,
    }


def write_digest_markdown(
    report_path: Path,
    opportunities: list[Opportunity],
    stats: dict[str, Any],
    site_url: str = "",
) -> None:
    """Write a clean Markdown digest report for human action or newsletter distribution."""
    report_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Alice Radar — 最新高价值接单与开源赏金精选",
        "",
        f"- 更新时间: `{stats.get('updated_cst', '')}` (`{stats.get('updated_utc', '')}`)",
        f"- 精选条数: **{stats.get('total_items', 0)}** | 高胜率机会(>=60分): **{stats.get('high_score_count', 0)}** | 估值资金池: **${stats.get('estimated_pool_usd', 0):,.2f}**",
    ]
    if site_url:
        lines.append(f"- 在线实时看板: {site_url}")
    lines.extend(["", "---", ""])

    top = sorted(opportunities, key=lambda o: (o.score, o.budget_usd_est), reverse=True)[:15]
    for idx, opp in enumerate(top, start=1):
        triage = opp.ai_triage or {}
        lines.extend(
            [
                f"## {idx}. [{opp.score}分 · {opp.budget_text}] {opp.title}",
                f"- **来源**: `{opp.source}` | **评论竞争度**: {opp.comments_count} | **直达链接**: {opp.url}",
                f"- **AI 摘要**: {triage.get('summary_zh') or opp.summary[:180]}",
                f"- **难度/工时**: {triage.get('difficulty', 'N/A')} · {triage.get('estimated_hours', 'N/A')} (`{triage.get('provider', 'layer0')}`)",
                f"- **风险提示**: {triage.get('red_flags', '无')}",
            ]
        )
        if triage.get("action_plan"):
            lines.append(f"- **执行步骤**:\n```text\n{triage['action_plan']}\n```")
        if triage.get("pitch_draft"):
            lines.append(f"- **自荐/认领话术**:\n```text\n{triage['pitch_draft']}\n```")
        lines.append("")

    report_path.write_text("\n".join(lines), encoding="utf-8")
