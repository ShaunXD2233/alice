"""Layer 0: Zero-token deterministic scoring & spam filtering."""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from src.models import Opportunity


def _parse_iso_or_rfc_date(value: str) -> datetime | None:
    if not value:
        return None
    raw = value.strip()
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def score_opportunity(
    opp: Opportunity,
    config: dict[str, Any],
    now: datetime | None = None,
) -> Opportunity:
    """Compute a 0-100 deterministic priority score with zero LLM tokens."""
    current_time = now or datetime.now(timezone.utc)
    preferred = [k.lower() for k in config.get("preferred_keywords", [])]
    negative = [k.lower() for k in config.get("negative_keywords", [])]

    haystack = f"{opp.title}\n{opp.summary}\n{' '.join(opp.tags)}".lower()
    score = 0
    reasons: list[str] = []

    # 1. Budget clarity & size (up to +35)
    if opp.budget_usd_est >= 300:
        score += 35
        reasons.append(f"+35 high explicit budget ({opp.budget_text})")
    elif opp.budget_usd_est >= 100:
        score += 28
        reasons.append(f"+28 solid budget ({opp.budget_text})")
    elif opp.budget_usd_est >= 30:
        score += 18
        reasons.append(f"+18 verified micro-budget ({opp.budget_text})")
    elif "/yr" in opp.budget_text:
        score += 18
        reasons.append(f"+18 explicit remote salary ({opp.budget_text})")
    else:
        score += 5
        reasons.append("+5 budget negotiable/unspecified")

    # 2. Freshness (up to +20)
    created_dt = _parse_iso_or_rfc_date(opp.created_at)
    if created_dt is not None:
        age_hours = max(0.0, (current_time - created_dt).total_seconds() / 3600.0)
        if age_hours <= 24:
            score += 20
            reasons.append("+20 posted <24h ago")
        elif age_hours <= 72:
            score += 12
            reasons.append("+12 posted <72h ago")
        elif age_hours <= 168:
            score += 5
            reasons.append("+5 posted <7d ago")
        else:
            score -= 8
            reasons.append("-8 stale (>7d)")

    # 3. Competition level (up to +20)
    if opp.comments_count == 0:
        score += 20
        reasons.append("+20 zero comments (early mover)")
    elif opp.comments_count <= 2:
        score += 12
        reasons.append(f"+12 low competition ({opp.comments_count} comments)")
    elif opp.comments_count <= 5:
        score += 5
        reasons.append(f"+5 moderate competition ({opp.comments_count} comments)")
    else:
        score -= 10
        reasons.append(f"-10 crowded ({opp.comments_count} comments)")

    # 4. Skill & automation fit (up to +25)
    matched = [kw for kw in preferred if kw in haystack]
    if matched:
        pts = min(25, len(matched) * 5)
        score += pts
        reasons.append(f"+{pts} skill match ({', '.join(matched[:4])})")

    # 5. Escrow / source trust & negative / honeypot penalties
    if "verified-escrow" in opp.tags:
        score += 15
        reasons.append("+15 verified escrow (Algora/Polar/Opire)")
    elif opp.source == "github_bounty":
        score -= 15
        reasons.append("-15 unverified bounty repo")

    if opp.source == "hn_freelance":
        score += 10
        reasons.append("+10 direct HN founder seeking freelancer")

    neg_hits = [kw for kw in negative if kw in haystack]
    if neg_hits:
        score -= 40
        reasons.append(f"-40 negative match ({', '.join(neg_hits[:3])})")

    if len(opp.summary.strip()) < 25:
        score -= 10
        reasons.append("-10 thin description")

    if "attempt" in haystack and "bounty" in haystack and opp.comments_count >= 5:
        score -= 15
        reasons.append("-15 likely crowded bounty attempt")

    opp.score = max(0, min(100, int(score)))
    opp.score_reasons = reasons
    return opp


def score_and_sort(
    opportunities: list[Opportunity],
    config: dict[str, Any],
) -> list[Opportunity]:
    """Score all opportunities and sort descending by score then budget."""
    scored = [score_opportunity(opp, config) for opp in opportunities]
    scored.sort(key=lambda o: (o.score, o.budget_usd_est), reverse=True)
    return scored
