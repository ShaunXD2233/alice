"""Multi-channel human-in-the-loop notification sender."""

from __future__ import annotations

import json
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from src.models import Opportunity


def format_digest_message(opportunities: list[Opportunity]) -> str:
    """Format high-score opportunities into concise Markdown notification text."""
    lines = [f"Alice Radar 发现 {len(opportunities)} 条高价值机会："]
    for idx, opp in enumerate(opportunities, start=1):
        triage = opp.ai_triage or {}
        summary_zh = triage.get("summary_zh") or opp.summary[:120]
        hours = triage.get("estimated_hours", "2-6h")
        provider = triage.get("provider", "layer0")
        lines.append(
            f"\n{idx}. [{opp.score}分 | {opp.budget_text}] {opp.title}\n"
            f"   来源: {opp.source} | 评论: {opp.comments_count} | 预估工时: {hours} ({provider})\n"
            f"   摘要: {summary_zh}\n"
            f"   链接: {opp.url}"
        )
    return "\n".join(lines)


def _http_post_json(url: str, payload: dict[str, Any], timeout: int = 15) -> bool:
    data = json.dumps(payload).encode("utf-8")
    req = Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "AliceRadar/1.0"},
        method="POST",
    )
    with urlopen(req, timeout=timeout) as resp:
        return 200 <= resp.status < 300


def _http_post_form(url: str, fields: dict[str, str], timeout: int = 15) -> bool:
    data = urlencode(fields).encode("utf-8")
    req = Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "AliceRadar/1.0",
        },
        method="POST",
    )
    with urlopen(req, timeout=timeout) as resp:
        return 200 <= resp.status < 300


def send_notifications(
    opportunities: list[Opportunity],
    env: dict[str, str] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Send alerts to all configured notification channels."""
    if not opportunities:
        return {"sent_channels": [], "skipped_reason": "no_high_score_items", "preview": ""}

    runtime_env = dict(os.environ) if env is None else env
    text = format_digest_message(opportunities)
    title = f"Alice Radar: {len(opportunities)} 条高价值接单/赏金机会"

    if dry_run:
        return {"sent_channels": ["dry-run"], "skipped_reason": None, "preview": text}

    sent: list[str] = []
    errors: list[str] = []

    wecom_url = runtime_env.get("WECOM_WEBHOOK_URL", "").strip()
    if wecom_url:
        try:
            _http_post_json(wecom_url, {"msgtype": "markdown", "markdown": {"content": text[:3800]}})
            sent.append("wecom")
        except (HTTPError, URLError, TimeoutError) as exc:
            errors.append(f"wecom:{exc}")

    feishu_url = runtime_env.get("FEISHU_WEBHOOK_URL", "").strip()
    if feishu_url:
        try:
            _http_post_json(feishu_url, {"msg_type": "text", "content": {"text": text[:4000]}})
            sent.append("feishu")
        except (HTTPError, URLError, TimeoutError) as exc:
            errors.append(f"feishu:{exc}")

    serverchan_key = runtime_env.get("SERVERCHAN_KEY", "").strip()
    if serverchan_key:
        try:
            _http_post_form(
                f"https://sctapi.ftqq.com/{serverchan_key}.send",
                {"title": title, "desp": text},
            )
            sent.append("serverchan")
        except (HTTPError, URLError, TimeoutError) as exc:
            errors.append(f"serverchan:{exc}")

    pushplus_token = runtime_env.get("PUSHPLUS_TOKEN", "").strip()
    if pushplus_token:
        try:
            _http_post_json(
                "https://www.pushplus.plus/send",
                {"token": pushplus_token, "title": title, "content": text, "template": "markdown"},
            )
            sent.append("pushplus")
        except (HTTPError, URLError, TimeoutError) as exc:
            errors.append(f"pushplus:{exc}")

    tg_token = runtime_env.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = runtime_env.get("TELEGRAM_CHAT_ID", "").strip()
    if tg_token and tg_chat:
        try:
            _http_post_json(
                f"https://api.telegram.org/bot{tg_token}/sendMessage",
                {"chat_id": tg_chat, "text": text[:4000], "disable_web_page_preview": True},
            )
            sent.append("telegram")
        except (HTTPError, URLError, TimeoutError) as exc:
            errors.append(f"telegram:{exc}")

    discord_url = runtime_env.get("DISCORD_WEBHOOK_URL", "").strip()
    if discord_url:
        try:
            _http_post_json(discord_url, {"content": text[:1900]})
            sent.append("discord")
        except (HTTPError, URLError, TimeoutError) as exc:
            errors.append(f"discord:{exc}")

    return {"sent_channels": sent, "errors": errors, "preview": text}
