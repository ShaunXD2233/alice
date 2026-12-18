"""Zero-dependency fetchers for GitHub bounties, HN Freelance, RemoteOK, V2EX, Eleduck, and Reddit."""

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

_MIRRORED_REPO_ISSUE_RE = re.compile(r"[a-z0-9_-]+/[a-z0-9_.-]+#\d+", re.IGNORECASE)

_REMOTEOK_DEV_TITLE_RE = re.compile(
    r"\b(?:engineer|developer|dev|full[\s-]?stack|fullstack|frontend|backend|"
    r"python|typescript|javascript|node(?:\.js)?|react|ai|ml|llm|data|"
    r"automation|devops|sre|architect|software|contract|freelance|bot|"
    r"scraper|web3|rust|go|golang|mobile|ios|android|qa|sde)\b",
    re.IGNORECASE,
)

_REMOTEOK_EXCLUDE_TITLE_RE = re.compile(
    r"(?:\bdeal\s+desk\b|\baccount\s+executive\b|\bsales\b|\brecruiter\b|"
    r"\btalent\b|\bhr\b|\bmarketing\b|\blegal\b|\bcounsel\b|\bfinance\b|"
    r"\baccounting\b|\bcustomer\s+success\b|\(us\)|\bus\s+only\b|\busa\s+only\b)",
    re.IGNORECASE,
)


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


def _is_blocked_or_aggregator(
    repo_name: str,
    title: str,
    url: str,
    config: dict[str, Any],
) -> bool:
    """Filter out known spam aggregator repos, honeypots, and mirrored bounty spam."""
    blocked = [str(b).lower() for b in config.get("blocked_repos", []) if b]
    target_hay = f"{repo_name} {url}".lower()
    if any(b in target_hay for b in blocked):
        return True

    title_lower = title.lower()
    if title_lower.count("bounty") >= 2 and _MIRRORED_REPO_ISSUE_RE.search(title):
        return True
    return False


def fetch_github_bounties(
    token: str | None = None,
    config: dict[str, Any] | None = None,
    timeout: int = 15,
) -> list[Opportunity]:
    """Fetch open unassigned GitHub issues with Algora/escrow & bounty signals."""
    cfg = config or {}
    neg_kws = cfg.get("negative_keywords", [])
    verified_signals = [
        str(s).lower()
        for s in cfg.get(
            "verified_bounty_signals",
            ["algora.io", "/bounty", "💎 bounty", "opire.dev", "issuehunt.io", "polar.sh"],
        )
    ]
    queries = [
        '"algora.io" is:issue is:open no:assignee',
        'label:"💎 Bounty" is:issue is:open no:assignee',
        "label:bounty is:issue is:open no:assignee",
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

            title = str(item.get("title", "")).strip()
            repo_url = str(item.get("repository_url", ""))
            repo_name = "/".join(repo_url.split("/")[-2:]) if "/" in repo_url else ""
            if _is_blocked_or_aggregator(repo_name, title, html_url, cfg):
                continue

            body = str(item.get("body", "") or "")
            combined = f"{title}\n{body}"
            if _contains_negative(combined, neg_kws):
                continue

            seen_urls.add(html_url)
            labels = [str(lb.get("name", "")) for lb in item.get("labels", []) if lb.get("name")]
            signal_hay = f"{title} {' '.join(labels)} {body[:1200]}".lower()
            is_verified_escrow = any(sig in signal_hay for sig in verified_signals)

            budget_text, budget_usd, currency = extract_budget(
                f"{title} {' '.join(labels)} {body[:600]}"
            )
            tags = ["github", "bounty"]
            if is_verified_escrow:
                tags.append("verified-escrow")
            tags.extend(lb for lb in labels[:4])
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
                    raw_meta={
                        "repo": repo_name,
                        "number": item.get("number"),
                        "verified_escrow": is_verified_escrow,
                    },
                )
            )
    return results


def parse_remoteok_payload(
    items: list[dict[str, Any]],
    config: dict[str, Any] | None = None,
) -> list[Opportunity]:
    """Parse RemoteOK JSON API payload into tech/dev/AI Opportunity objects."""
    cfg = config or {}
    neg_kws = cfg.get("negative_keywords", [])
    results: list[Opportunity] = []

    for item in items:
        if not isinstance(item, dict):
            continue
        position = str(item.get("position", "") or "").strip()
        job_url = str(item.get("url", "") or "").strip()
        if not position or not job_url:
            continue

        company = str(item.get("company", "") or "").strip()
        desc = str(item.get("description", "") or "")
        tags_raw = [str(t) for t in (item.get("tags", []) or []) if t]
        location = str(item.get("location", "") or "").strip()
        title_and_loc = f"{position} {location}"

        if _REMOTEOK_EXCLUDE_TITLE_RE.search(title_and_loc):
            continue
        if not _REMOTEOK_DEV_TITLE_RE.search(position):
            continue

        combined = f"{position} {company} {' '.join(tags_raw)} {desc}"
        if _contains_negative(combined, neg_kws):
            continue

        salary_min = float(item.get("salary_min") or 0)
        salary_max = float(item.get("salary_max") or 0)
        if salary_max > 0 or salary_min > 0:
            low = int(salary_min or salary_max)
            high = int(salary_max or salary_min)
            budget_text = f"${low:,}-${high:,}/yr" if high > low else f"${high:,}/yr"
            # Do not inflate cash bounty/project pool with annual full-time salaries
            budget_usd = 0.0
        else:
            budget_text, budget_usd, _ = extract_budget(desc[:800])

        title = f"{position} @ {company}" if company else position
        epoch = item.get("epoch")
        created_iso = str(item.get("date", "") or "")
        if not created_iso and epoch:
            created_iso = datetime.fromtimestamp(int(epoch), tz=timezone.utc).isoformat()

        results.append(
            Opportunity(
                id=stable_opportunity_id("remoteok", job_url, title),
                source="remoteok",
                title=title,
                url=job_url,
                summary=_clean_text(desc, max_len=900) or title,
                budget_text=budget_text,
                budget_usd_est=budget_usd,
                currency="USD",
                tags=["remoteok", "remote"] + tags_raw[:4],
                comments_count=0,
                created_at=created_iso,
                raw_meta={"company": company},
            )
        )
        if len(results) >= 15:
            break
    return results


def fetch_remoteok_jobs(
    config: dict[str, Any] | None = None,
    timeout: int = 15,
) -> list[Opportunity]:
    """Fetch remote engineering/AI roles from RemoteOK public API."""
    url = "https://remoteok.com/api"
    try:
        payload = _http_get_json(url, headers={"Accept": "application/json"}, timeout=timeout)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[sources] RemoteOK fetch skipped ({exc})")
        return []
    if not isinstance(payload, list):
        return []
    return parse_remoteok_payload(payload, config=config)


def parse_hn_freelance_hits(
    hits: list[dict[str, Any]],
    config: dict[str, Any] | None = None,
) -> list[Opportunity]:
    """Parse Algolia HN comment hits from 'Seeking freelancer?' thread."""
    cfg = config or {}
    neg_kws = cfg.get("negative_keywords", [])
    results: list[Opportunity] = []

    for hit in hits:
        if not isinstance(hit, dict):
            continue
        raw_text = str(hit.get("comment_text", "") or "")
        cleaned = _clean_text(raw_text, max_len=900)
        lowered = cleaned.lower()
        if "seeking freelancer" not in lowered:
            continue
        if _contains_negative(cleaned, neg_kws):
            continue

        obj_id = str(hit.get("objectID", "") or "").strip()
        if not obj_id:
            continue
        item_url = f"https://news.ycombinator.com/item?id={obj_id}"
        author = str(hit.get("author", "hn-user") or "hn-user")
        first_line = cleaned.split(".")[0][:110].strip()
        title = f"[HN] {first_line}" if first_line else f"[HN] Seeking Freelancer ({author})"
        budget_text, budget_usd, currency = extract_budget(cleaned[:800])

        results.append(
            Opportunity(
                id=stable_opportunity_id("hn_freelance", item_url, title),
                source="hn_freelance",
                title=title,
                url=item_url,
                summary=cleaned,
                budget_text=budget_text,
                budget_usd_est=budget_usd,
                currency=currency,
                tags=["hn", "seeking-freelancer", "remote"],
                comments_count=0,
                created_at=str(hit.get("created_at", "") or ""),
                raw_meta={"author": author, "objectID": obj_id},
            )
        )
    return results


def fetch_hn_freelance(
    config: dict[str, Any] | None = None,
    timeout: int = 15,
) -> list[Opportunity]:
    """Fetch 'SEEKING FREELANCER' leads from the latest Hacker News freelance thread."""
    story_search_url = (
        "https://hn.algolia.com/api/v1/search_by_date"
        "?query=Seeking+freelancer&tags=story&hitsPerPage=5"
    )
    try:
        story_payload = _http_get_json(story_search_url, timeout=timeout)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[sources] HN freelance story lookup skipped ({exc})")
        return []

    story_id = None
    for hit in story_payload.get("hits", []):
        title = str(hit.get("title", "") or "").lower()
        if "freelancer" in title:
            story_id = hit.get("objectID")
            break
    if not story_id:
        return []

    comments_url = (
        f"https://hn.algolia.com/api/v1/search_by_date"
        f"?tags=comment,story_{story_id}&hitsPerPage=25"
    )
    try:
        comments_payload = _http_get_json(comments_url, timeout=timeout)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[sources] HN freelance comments skipped ({exc})")
        return []

    return parse_hn_freelance_hits(comments_payload.get("hits", []), config=config)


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
    """Fetch [Hiring] posts from r/forhire via JSON search with RSS fallback."""
    cfg = config or {}
    neg_kws = cfg.get("negative_keywords", [])

    # 1. Try JSON flair search first
    search_json_url = (
        "https://www.reddit.com/r/forhire/search.json"
        "?q=flair%3AHiring&restrict_sr=1&sort=new&limit=20"
    )
    try:
        payload = _http_get_json(search_json_url, timeout=timeout)
        children = payload.get("data", {}).get("children", [])
        results: list[Opportunity] = []
        for child in children:
            post = child.get("data", {})
            title = str(post.get("title", "")).strip()
            if "[for hire]" in title.lower():
                continue
            permalink = str(post.get("permalink", "")).strip()
            link = f"https://www.reddit.com{permalink}" if permalink else str(post.get("url", ""))
            body = str(post.get("selftext", "") or "")
            combined = f"{title}\n{body}"
            if not link or _contains_negative(combined, neg_kws):
                continue

            budget_text, budget_usd, currency = extract_budget(_clean_text(combined, 1000))
            created_utc = post.get("created_utc")
            created_iso = (
                datetime.fromtimestamp(float(created_utc), tz=timezone.utc).isoformat()
                if created_utc
                else ""
            )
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
                    comments_count=int(post.get("num_comments", 0) or 0),
                    created_at=created_iso,
                )
            )
        if results:
            return results
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[sources] Reddit r/forhire JSON skipped ({exc}), trying RSS...")

    # 2. Fallback to old.reddit.com RSS
    rss_url = "https://old.reddit.com/r/forhire/new/.rss"
    try:
        xml_text = _http_get_text(rss_url, timeout=timeout)
        root = ET.fromstring(xml_text)
    except (HTTPError, URLError, TimeoutError, ET.ParseError) as exc:
        print(f"[sources] Reddit r/forhire RSS skipped ({exc})")
        return []

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    entries = root.findall("atom:entry", ns) or root.findall(".//item")

    rss_results: list[Opportunity] = []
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

        rss_results.append(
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
    return rss_results


def load_demo_opportunities() -> list[Opportunity]:
    """Return realistic sample opportunities for offline demo/testing."""
    now = datetime.now(timezone.utc)
    t1 = (now - timedelta(hours=3)).replace(microsecond=0).isoformat()
    t2 = (now - timedelta(hours=8)).replace(microsecond=0).isoformat()
    t3 = (now - timedelta(hours=16)).replace(microsecond=0).isoformat()
    t4 = (now - timedelta(hours=28)).replace(microsecond=0).isoformat()

    return [
        Opportunity(
            id="demo-gh-bounty-01",
            source="github_bounty",
            title="[DEMO] $250 Bounty: Add Cloudflare Workers AI adapter & retry tests",
            url="https://github.com/example-org/agent-toolkit/issues/142",
            summary=(
                "We need a clean TypeScript/Python adapter for Cloudflare Workers AI REST API "
                "with exponential backoff, streaming support, and unit tests. Reward: $250 via algora.io."
            ),
            budget_text="$250",
            budget_usd_est=250.0,
            currency="USD",
            tags=["github", "bounty", "verified-escrow", "💎 Bounty", "typescript", "cloudflare", "ai"],
            comments_count=0,
            created_at=t1,
            fetched_at=utc_now_iso(),
            raw_meta={"demo": True, "repo": "example-org/agent-toolkit", "verified_escrow": True},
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
    if src_cfg.get("hn_freelance", True):
        all_items.extend(fetch_hn_freelance(config=config))
    if src_cfg.get("remoteok_jobs", True):
        all_items.extend(fetch_remoteok_jobs(config=config))
    if src_cfg.get("v2ex_jobs", True):
        all_items.extend(fetch_v2ex_jobs(config=config))
    if src_cfg.get("eleduck_posts", True):
        all_items.extend(fetch_eleduck_posts(config=config))
    if src_cfg.get("reddit_forhire", True):
        all_items.extend(fetch_reddit_forhire(config=config))

    unique: dict[str, Opportunity] = {}
    for opp in all_items:
        if opp.id not in unique:
            unique[opp.id] = opp
    return list(unique.values())
