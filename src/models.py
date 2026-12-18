"""Core data models and helpers for Cashflow Radar."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
from typing import Any


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def stable_opportunity_id(source: str, url: str, title: str) -> str:
    """Generate a deterministic short SHA-256 identifier for deduplication."""
    raw = f"{source.strip().lower()}|{url.strip()}|{title.strip()}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


@dataclass
class Opportunity:
    """Normalized bounty, remote gig, or freelance opportunity."""

    id: str
    source: str
    title: str
    url: str
    summary: str
    budget_text: str = "Negotiable"
    budget_usd_est: float = 0.0
    currency: str = "USD"
    tags: list[str] = field(default_factory=list)
    repo_stars: int = 0
    comments_count: int = 0
    created_at: str = ""
    fetched_at: str = field(default_factory=utc_now_iso)
    score: int = 0
    score_reasons: list[str] = field(default_factory=list)
    ai_triage: dict[str, Any] | None = None
    raw_meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Opportunity":
        """Reconstruct an Opportunity from a dictionary."""
        return cls(
            id=str(data.get("id", "")),
            source=str(data.get("source", "")),
            title=str(data.get("title", "")),
            url=str(data.get("url", "")),
            summary=str(data.get("summary", "")),
            budget_text=str(data.get("budget_text", "Negotiable")),
            budget_usd_est=float(data.get("budget_usd_est", 0.0) or 0.0),
            currency=str(data.get("currency", "USD")),
            tags=list(data.get("tags", []) or []),
            repo_stars=int(data.get("repo_stars", 0) or 0),
            comments_count=int(data.get("comments_count", 0) or 0),
            created_at=str(data.get("created_at", "")),
            fetched_at=str(data.get("fetched_at", utc_now_iso())),
            score=int(data.get("score", 0) or 0),
            score_reasons=list(data.get("score_reasons", []) or []),
            ai_triage=data.get("ai_triage"),
            raw_meta=dict(data.get("raw_meta", {}) or {}),
        )
