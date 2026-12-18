"""Zero-dependency fetchers for GitHub bounties, V2EX, Eleduck, and Reddit."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import html
import json
import re
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

from src.models import Opportunity, stable_opportunity_id, utc_now_iso

DEFAULT_USER_AGENT = (
    "AliceRadar/1.0 (+https://github.com/ShaunXD2233/alice; Python-stdlib)"
)

RMB_TO_USD = 0.138  # Conservative estimate for cross-source ranking

_USD_PATTERNS = [
    re.compile(r"\$\s*(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*([kK])?", re.IGNORECASE),
    re.compile(r"(?:USD|US\$)\s*(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*([kK])?", re.IGNORECASE),
    re.compile(r"(\d+(?:\.\d+)?)\s*([kK])?\s*(?:USD|dollars|美金|美元)", re.IGNORECASE),
]

_RMB_PATTERNS = [
    re.compile(r"[¥￥]\s*(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*([kKwW万])?", re.IGNORECASE),
    re.compile(r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*([kKwW万])?\s*(?:RMB|CNY|元|块)", re.IGNORECASE),
]


def _clean_text(text: str, max_len: int = 1200) -> str:
    """Strip HTML tags and normalize whitespace."""
    if not text:
        return ""
    unescaped = html.unescape(text)
    stripped = re.sub(r"<[^>]+>", " ", unescaped)
    normalized = re.sub(r"\s+", " ", stripped).strip()
    if len(normalized) > max_len:
        return normalized[: max_len - 3].rstrip() + "..."
    return normalized


def _parse_amount(num_str: str, suffix: str | None) -> float:
    base = float(num_str.replace(",", ""))
    if suffix:
        s = suffix.lower()
        if s == "k":
            base *= 1000.0
        elif s in ("w", "万"):
            base *= 10000.0
    return base


def extract_budget(text: str) -> tuple[str, float, str]:
    """Extract normalized budget text, estimated USD value, and currency."""
    if not text:
        return "Negotiable", 0.0, "USD"

    usd_values: list[tuple[float, str]] = []
    for pat in _USD_PATTERNS:
        for match in pat.finditer(text):
            val = _parse_amount(match.group(1), match.group(2))
            if 5.0 <= val <= 500000.0:
                usd_values.append((val, match.group(0).strip()))

    if usd_values:
        # Prefer the highest explicit bounty/budget mentioned in a realistic range
        best_val, best_raw = max(usd_values, key=lambda x: x[0])
        display = f"${int(best_val):,}" if best_val.is_integer() else f"${best_val:,.2f}"
        if best_raw.startswith("$"):
            display = f"${int(best_val):,}" if best_val.is_integer() else f"${best_val:,.2f}"
        return display, round(best_val, 2), "USD"

    rmb_values: list[tuple[float, str]] = []
    for pat in _RMB_PATTERNS:
        for match in pat.finditer(text):
            val = _parse_amount(match.group(1), match.group(2))
            if 50.0 <= val <= 2000000.0:
                rmb_values.append((val, match.group(0).strip()))

    if rmb_values:
        best_val, _ = max(rmb_values, key=lambda x: x[0])
        display = f"¥{int(best_val):,}" if best_val.is_integer() else f"¥{best_val:,.0f}"
        return display, round(best_val * RMB_TO_USD, 2), "CNY"

    return "Negotiable", 0.0, "USD"


def _http_get_text(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: int = 15,
) -> str:
    req_headers = {"User-Agent": DEFAULT_USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = Request(url, headers=req_headers, method="GET")
    with urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        charset = resp.headers.get_content_charset() or "utf-8"
        return raw.decode(charset, errors="replace")


def _http_get_json(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: int = 15,
) -> Any:
    text = _http_get_text(url, headers=headers, timeout=timeout)
    return json.loads(text)


def _contains_negative(text: str, negative_keywords: list[str]) -> bool:
    lowered = text.lower()
    return any(kw.lower() in lowered for kw in negative_keywords)


def fetch_github_bounties(
    token: str | None = None,
    config: dict[str, Any] | None = None,
    timeout: int = 15,
) -> list[Opportunity]:
    """Fetch open unassigned GitHub issues with Algora/bounty labels."""
    cfg = config or {}
    neg_kws = cfg.get("negative_keywords", [])
    queries = [
        'label:"💎 Bounty" is:issue is:open no:assignee',
        'label:bounty is:issue is:open no:assignee',
    ]
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    results: list[Opportunity] = []
    seen_urls: set[str] = set()

    for query in queries:
        encoded_q = quote(query, safe="")
        url = (
            f"https://api.github.com/search/issues?q={encoded_q}"
            "&sort=created&order=desc&per_page=15"
        )
        try:
            payload = _http_get_json(url, headers=headers, timeout=timeout)
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
            print(f"[sources] GitHub bounty query skipped ({exc})")
            continue

        for item in payload.get("items", []):
            html_url = str(item.get("html_url", ""))
            if not html_url or html_url in seen_urls:
                continue
            seen_urls.add(html_url)

            title = str(item.get("title", "")).strip()
            body = str(item.get("body", "") or "")
            combined = f"{title}\n{body}"
            if _contains_negative(combined, neg_kws):
                continue

            labels = [str(lb.get("name", "")) for lb in item.get("labels", []) if lb.get("name")]
            repo_url = str(item.get("repository_url", ""))
            repo_name = "/".join(repo_url.split("/")[-2:]) if "/" in repo_url else ""
            budget_text, budget_usd, currency = extract_budget(
                f"{title} {' '.join(labels)} {body[:600]}"
            )
            tags = ["github", "bounty"] + [lb for lb in labels[:4]]
            if repo_name:
                tags.append(repo_name)

            results.append(
                Opportunity(
                    id=stable_opportunity_id("github_bounty", html_url, title),
                    source="github_bounty",
                    title=title,
                    url=html_url,
                    summary=_clean_text(body, max_len=900) or title,
                    budget_text=budget_text,
                    budget_usd_est=budget_usd,
                    currency=currency,
                    tags=tags,
                    comments_count=int(item.get("comments", 0) or 0),
                    created_at=str(item.get("created_at", "")),
                    raw_meta={"repo": repo_name, "number": item.get("number")},
                )
            )
    return results


def fetch_v2ex_jobs(
    config: dict[str, Any] | None = None,
    timeout: int = 15,
) -> list[Opportunity]:
    """Fetch remote/outsource/AI opportunities from V2EX public topic JSON API."""
    cfg = config or {}
    neg_kws = cfg.get("negative_keywords", [])
    remote_signals = [
        "远程",
        "外包",
        "兼职",
        "接单",
        "freelance",
        "remote",
        "ai",
        "agent",
        "爬虫",
        "脚本",
        "小程序",
        "自动化",
        "兼",
    ]
    endpoints = [
        "https://www.v2ex.com/api/topics/show.json?node_name=jobs",
        "https://www.v2ex.com/api/topics/show.json?node_name=remote",
    ]
    results: list[Opportunity] = []
    seen_urls: set[str] = set()

    for url in endpoints:
        try:
            items = _http_get_json(url, timeout=timeout)
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
            print(f"[sources] V2EX fetch skipped ({exc})")
            continue

        if not isinstance(items, list):
            continue

        for item in items:
            topic_url = str(item.get("url", ""))
            title = str(item.get("title", "")).strip()
            content = str(item.get("content", "") or "")
            if not topic_url or topic_url in seen_urls:
                continue
            combined = f"{title}\n{content}"
            if _contains_negative(combined, neg_kws):
                continue
            lowered = combined.lower()
            if "node_name=jobs" in url and not any(sig in lowered for sig in remote_signals):
                continue
            seen_urls.add(topic_url)

            budget_text, budget_usd, currency = extract_budget(combined[:800])
            created_ts = item.get("created")
            created_iso = (
                datetime.fromtimestamp(int(created_ts), tz=timezone.utc).isoformat()
                if created_ts
                else ""
            )

            results.append(
                Opportunity(
                    id=stable_opportunity_id("v2ex", topic_url, title),
                    source="v2ex",
                    title=title,
                    url=topic_url,
                    summary=_clean_text(content, max_len=900) or title,
                    budget_text=budget_text,
                    budget_usd_est=budget_usd,
                    currency=currency,
                    tags=["v2ex", "remote/outsource"],
                    comments_count=int(item.get("replies", 0) or 0),
                    created_at=created_iso,
                    raw_meta={"node": item.get("node", {}).get("name", "")},
                )
            )
    return results


def fetch_eleduck_posts(
    config: dict[str, Any] | None = None,
    timeout: int = 15,
) -> list[Opportunity]:
    """Fetch remote/outsource gigs from Eleduck public API."""
    cfg = config or {}
    neg_kws = cfg.get("negative_keywords", [])
    url = "https://svc.eleduck.com/api/v1/posts?category=5&page=1"
    headers = {"Accept": "application/json"}
    try:
        payload = _http_get_json(url, headers=headers, timeout=timeout)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[sources] Eleduck fetch skipped ({exc})")
        return []

    posts = payload.get("posts", []) if isinstance(payload, dict) else []
    results: list[Opportunity] = []
    for post in posts[:20]:
        post_id = post.get("id")
        title = str(post.get("title", "")).strip()
        summary_raw = str(post.get("summary", "") or post.get("raw_content", "") or "")
        post_url = f"https://eleduck.com/posts/{post_id}" if post_id else ""
        if not post_url or not title:
            continue
        combined = f"{title}\n{summary_raw}"
        if _contains_negative(combined, neg_kws):
            continue

        budget_text, budget_usd, currency = extract_budget(combined[:800])
        tags = ["eleduck", "remote"]
        for t in post.get("tags", [])[:4]:
            if isinstance(t, dict) and t.get("name"):
                tags.append(str(t["name"]))
            elif isinstance(t, str):
                tags.append(t)

        results.append(
            Opportunity(
                id=stable_opportunity_id("eleduck", post_url, title),
                source="eleduck",
                title=title,
                url=post_url,
                summary=_clean_text(summary_raw, max_len=900) or title,
                budget_text=budget_text,
                budget_usd_est=budget_usd,
                currency=currency,
                tags=tags,
                comments_count=int(post.get("comments_count", 0) or 0),
                created_at=str(post.get("published_at", post.get("created_at", ""))),
                raw_meta={"category": post.get("category", "")},
            )
        )
    return results


def fetch_reddit_forhire(
    config: dict[str, Any] | None = None,
    timeout: int = 15,
) -> list[Opportunity]:
    """Fetch [Hiring] posts from r/forhire Atom/RSS feed."""
    cfg = config or {}
    neg_kws = cfg.get("negative_keywords", [])
    url = "https://www.reddit.com/r/forhire/new.rss"
    try:
        xml_text = _http_get_text(url, timeout=timeout)
        root = ET.fromstring(xml_text)
    except (HTTPError, URLError, TimeoutError, ET.ParseError) as exc:
        print(f"[sources] Reddit r/forhire fetch skipped ({exc})")
        return []

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    entries = root.findall("atom:entry", ns)
    if not entries:
        entries = root.findall(".//item")

    results: list[Opportunity] = []
    for entry in entries[:25]:
        title_el = entry.find("atom:title", ns) or entry.find("title")
        link_el = entry.find("atom:link", ns) or entry.find("link")
        content_el = (
            entry.find("atom:content", ns)
            or entry.find("description")
            or entry.find("atom:summary", ns)
        )
        updated_el = entry.find("atom:updated", ns) or entry.find("pubDate")

        title = (title_el.text or "").strip() if title_el is not None else ""
        if "[hiring]" not in title.lower():
            continue

        link = ""
        if link_el is not None:
            link = link_el.attrib.get("href", "") or (link_el.text or "").strip()
        body = (content_el.text or "") if content_el is not None else ""
        combined = f"{title}\n{body}"
        if _contains_negative(combined, neg_kws):
            continue

        budget_text, budget_usd, currency = extract_budget(_clean_text(combined, 1000))
        updated = (updated_el.text or "").strip() if updated_el is not None else ""

        results.append(
            Opportunity(
                id=stable_opportunity_id("reddit_forhire", link, title),
                source="reddit_forhire",
                title=title,
                url=link,
                summary=_clean_text(body, max_len=900) or title,
                budget_text=budget_text,
                budget_usd_est=budget_usd,
                currency=currency,
                tags=["reddit", "forhire", "hiring"],
                comments_count=0,
                created_at=updated,
            )
        )
    return results


def load_demo_opportunities() -> list[Opportunity]:
    """Return realistic sample opportunities across all 4 sources for demo/testing."""
    now = datetime.now(timezone.utc)
    t1 = (now - timedelta(hours=3)).replace(microsecond=0).isoformat()
    t2 = (now - timedelta(hours=8)).replace(microsecond=0).isoformat()
    t3 = (now - timedelta(hours=16)).replace(microsecond=0).isoformat()
    t4 = (now - timedelta(hours=28)).replace(microsecond=0).isoformat()

    samples = [
        Opportunity(
            id="demo-gh-bounty-01",
            source="github_bounty",
            title="[DEMO] $250 Bounty: Add Cloudflare Workers AI adapter & retry tests",
            url="https://github.com/example-org/agent-toolkit/issues/142",
            summary=(
                "We need a clean TypeScript/Python adapter for Cloudflare Workers AI REST API "
                "with exponential backoff, streaming support, and unit tests. Reward: $250 via Algora."
            ),
            budget_text="$250",
            budget_usd_est=250.0,
            currency="USD",
            tags=["github", "bounty", "💎 Bounty", "typescript", "cloudflare", "ai"],
            comments_count=0,
            created_at=t1,
            fetched_at=utc_now_iso(),
            raw_meta={"demo": True, "repo": "example-org/agent-toolkit"},
        ),
        Opportunity(
            id="demo-v2ex-02",
            source="v2ex",
            title="[DEMO] [远程兼职] 需 Python + 飞书机器人自动化数据采集脚本，预算 ¥3,500",
            url="https://www.v2ex.com/t/1099999",
            summary=(
                "需要一个每天定时抓取行业招标公告并用 LLM 提取关键字段后推送到飞书群的自动化脚本，"
                "希望部署在 GitHub Actions 或轻量云函数，周期 5 天，可微信/支付宝分段结算。"
            ),
            budget_text="¥3,500",
            budget_usd_est=round(3500 * RMB_TO_USD, 2),
            currency="CNY",
            tags=["v2ex", "python", "automation", "外包", "远程"],
            comments_count=1,
            created_at=t2,
            fetched_at=utc_now_iso(),
            raw_meta={"demo": True},
        ),
        Opportunity(
            id="demo-reddit-03",
            source="reddit_forhire",
            title="[DEMO] [Hiring] Build lightweight Next.js + Vercel lead scraper dashboard ($400)",
            url="https://www.reddit.com/r/forhire/comments/demo123/hiring_nextjs_scraper/",
            summary=(
                "Looking for a freelance developer to build a fast dashboard that pulls RSS/API feeds, "
                "filters leads by keyword, and sends Discord alerts. Fixed budget $400 USD."
            ),
            budget_text="$400",
            budget_usd_est=400.0,
            currency="USD",
            tags=["reddit", "forhire", "hiring", "next.js", "vercel", "api"],
            comments_count=2,
            created_at=t3,
            fetched_at=utc_now_iso(),
            raw_meta={"demo": True},
        ),
        Opportunity(
            id="demo-eleduck-04",
            source="eleduck",
            title="[DEMO] 寻找远程全栈开发：MCP Server + Notion 自动同步小工具（¥2,000）",
            url="https://eleduck.com/posts/demo888",
            summary=(
                "已有 Notion 数据库结构，需开发一个基于 Python 或 Node 的自动化同步脚本及简易 Web 后台，"
                "支持定时同步和异常微信提醒，预算 2000 元，要求有类似 AI Agent 经验。"
            ),
            budget_text="¥2,000",
            budget_usd_est=round(2000 * RMB_TO_USD, 2),
            currency="CNY",
            tags=["eleduck", "remote", "mcp", "python", "自动化"],
            comments_count=1,
            created_at=t4,
            fetched_at=utc_now_iso(),
            raw_meta={"demo": True},
        ),
    ]
    return samples


def collect_all_sources(
    config: dict[str, Any],
    github_token: str | None = None,
    demo: bool = False,
) -> list[Opportunity]:
    """Collect opportunities from enabled sources (or demo fixtures)."""
    if demo:
        return load_demo_opportunities()

    src_cfg = config.get("sources", {})
    all_items: list[Opportunity] = []

    if src_cfg.get("github_bounties", True):
        all_items.extend(fetch_github_bounties(token=github_token, config=config))
    if src_cfg.get("v2ex_jobs", True):
        all_items.extend(fetch_v2ex_jobs(config=config))
    if src_cfg.get("eleduck_posts", True):
        all_items.extend(fetch_eleduck_posts(config=config))
    if src_cfg.get("reddit_forhire", True):
        all_items.extend(fetch_reddit_forhire(config=config))

    # Deduplicate within the same run by ID
    unique: dict[str, Opportunity] = {}
    for opp in all_items:
        if opp.id not in unique:
            unique[opp.id] = opp
    return list(unique.values())
