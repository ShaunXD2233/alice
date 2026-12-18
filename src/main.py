"""CLI entrypoint for the Cashflow Radar automated pipeline."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

from src.llm_router import triage_opportunity
from src.notifier import send_notifications
from src.publisher import (
    build_public_feed,
    load_json_file,
    load_seen_registry,
    merge_and_save_archive,
    save_json_file,
    write_digest_markdown,
)
from src.scorer import score_and_sort
from src.sources import collect_all_sources

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_dotenv_file(dotenv_path: Path) -> None:
    """Load simple KEY=VALUE lines from .env without overriding existing env vars."""
    if not dotenv_path.exists():
        return
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def run_pipeline(
    root_dir: Path,
    config_path: Path,
    demo: bool = False,
    dry_run: bool = False,
    no_llm: bool = False,
    limit_override: int | None = None,
) -> dict[str, Any]:
    """Execute the 3-layer funnel pipeline and write outputs."""
    load_dotenv_file(root_dir / ".env")
    config = load_json_file(config_path, {})

    data_dir = root_dir / "data"
    site_data_dir = root_dir / "site" / "data"
    reports_dir = root_dir / "reports"

    github_token = os.environ.get("GITHUB_TOKEN", "").strip() or None
    fetched = collect_all_sources(config, github_token=github_token, demo=demo)
    scored = score_and_sort(fetched, config)

    seen_registry = load_seen_registry(data_dir)
    new_items = [opp for opp in scored if opp.id not in seen_registry]

    min_llm_score = int(config.get("min_score_for_llm", 55))
    max_llm_items = (
        limit_override
        if limit_override is not None
        else int(config.get("max_llm_items_per_run", 8))
    )
    min_notify_score = int(config.get("min_score_for_notify", 60))
    archive_limit = int(config.get("archive_limit", 200))

    # Layer 1: Only spend free/cheap LLM tokens on brand-new items passing Layer 0 threshold
    candidates_for_triage = [o for o in new_items if o.score >= min_llm_score][:max_llm_items]
    use_llm = (not dry_run) and (not no_llm)

    triaged_count = 0
    for opp in candidates_for_triage:
        opp.ai_triage = triage_opportunity(opp, env=dict(os.environ), use_llm=use_llm)
        triaged_count += 1

    # Ensure remaining top new items at least have zero-cost rule triage if desired for UI completeness
    for opp in new_items:
        if opp.ai_triage is None and opp.score >= min_llm_score:
            opp.ai_triage = triage_opportunity(opp, env=dict(os.environ), use_llm=False)

    archive = merge_and_save_archive(
        data_dir=data_dir,
        new_items=scored,
        seen_registry=seen_registry,
        archive_limit=archive_limit,
    )

    notify_targets = [o for o in new_items if o.score >= min_notify_score][:8]
    notify_result = send_notifications(notify_targets, env=dict(os.environ), dry_run=dry_run)

    feed_payload = build_public_feed(
        archive,
        config,
        stats_override={
            "last_run_fetched": len(fetched),
            "last_run_new": len(new_items),
            "last_run_triaged": triaged_count,
        },
    )
    save_json_file(site_data_dir / "public_feed.json", feed_payload)
    site_url = str(config.get("monetization", {}).get("site_url", "") or "").strip()
    write_digest_markdown(
        reports_dir / "latest_digest.md",
        archive,
        feed_payload["stats"],
        site_url=site_url,
    )

    summary = {
        "fetched": len(fetched),
        "scored": len(scored),
        "new": len(new_items),
        "layer0_high_score": len([o for o in new_items if o.score >= min_llm_score]),
        "layer1_triaged": triaged_count,
        "notified": len(notify_targets),
        "notify_channels": notify_result.get("sent_channels", []),
        "notify_errors": notify_result.get("errors", []),
    }
    print(
        "[cashflow-radar] Funnel: "
        f"Fetched={summary['fetched']} -> New={summary['new']} -> "
        f"HighScore={summary['layer0_high_score']} -> Triaged={summary['layer1_triaged']} -> "
        f"Notified={summary['notified']} ({','.join(summary['notify_channels']) or 'none'})"
    )
    if dry_run and notify_result.get("preview"):
        print("\n--- DRY-RUN NOTIFICATION PREVIEW ---")
        print(notify_result["preview"])
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Cashflow Radar multi-AI bounty & freelance pipeline")
    parser.add_argument("--demo", action="store_true", help="Use built-in realistic demo fixtures")
    parser.add_argument("--dry-run", action="store_true", help="Skip external webhooks and LLM calls")
    parser.add_argument("--no-llm", action="store_true", help="Force rule-based triage without LLM APIs")
    parser.add_argument("--limit", type=int, default=None, help="Override max_llm_items_per_run")
    parser.add_argument(
        "--config",
        type=Path,
        default=PROJECT_ROOT / "config" / "radar_config.json",
        help="Path to radar_config.json",
    )
    args = parser.parse_args()

    run_pipeline(
        root_dir=PROJECT_ROOT,
        config_path=args.config,
        demo=args.demo,
        dry_run=args.dry_run,
        no_llm=args.no_llm,
        limit_override=args.limit,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
