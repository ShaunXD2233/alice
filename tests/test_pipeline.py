"""Unit & integration tests for Cashflow Radar pipeline."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from src.llm_router import _parse_triage_json, build_rule_fallback_triage, triage_opportunity
from src.main import run_pipeline
from src.models import Opportunity
from src.notifier import send_notifications
from src.publisher import load_json_file, merge_and_save_archive
from src.scorer import score_opportunity
from src.sources import (
    _is_blocked_or_aggregator,
    extract_budget,
    parse_hn_freelance_hits,
    parse_remoteok_payload,
)


class TestBudgetExtraction(unittest.TestCase):
    def test_usd_formats(self) -> None:
        text, usd, cur = extract_budget("Reward: $150 USD for PR")
        self.assertEqual((text, usd, cur), ("$150", 150.0, "USD"))

        text2, usd2, cur2 = extract_budget("Fixed budget $1,200")
        self.assertEqual((text2, usd2, cur2), ("$1,200", 1200.0, "USD"))

    def test_rmb_formats(self) -> None:
        text, usd, cur = extract_budget("预算 ¥3,000 元，可微信结算")
        self.assertEqual(text, "¥3,000")
        self.assertEqual(cur, "CNY")
        self.assertGreater(usd, 300.0)

        text2, usd2, cur2 = extract_budget("外包费用 5k RMB")
        self.assertEqual(text2, "¥5,000")
        self.assertEqual(cur2, "CNY")
        self.assertGreater(usd2, 500.0)

    def test_missing_budget(self) -> None:
        text, usd, cur = extract_budget("Looking for a Python developer, DM for details.")
        self.assertEqual((text, usd, cur), ("Negotiable", 0.0, "USD"))


class TestLayer0Scorer(unittest.TestCase):
    def setUp(self) -> None:
        self.config = {
            "preferred_keywords": ["python", "ai", "cloudflare", "automation", "外包"],
            "negative_keywords": ["驻场", "onsite only", "unpaid"],
        }

    def test_high_value_fresh_low_competition(self) -> None:
        now = datetime.now(timezone.utc)
        opp = Opportunity(
            id="good-1",
            source="github_bounty",
            title="$300 Bounty: Build Cloudflare Python AI automation adapter",
            url="https://github.com/org/repo/issues/1",
            summary="Need a clean Python automation adapter for Cloudflare Workers AI.",
            budget_text="$300",
            budget_usd_est=300.0,
            comments_count=0,
            created_at=(now - timedelta(hours=2)).isoformat(),
        )
        scored = score_opportunity(opp, self.config, now=now)
        self.assertGreaterEqual(scored.score, 80)

    def test_stale_crowded_onsite_penalized(self) -> None:
        now = datetime.now(timezone.utc)
        opp = Opportunity(
            id="bad-1",
            source="v2ex",
            title="全职驻场开发",
            url="https://www.v2ex.com/t/1",
            summary="必须驻场",
            budget_text="Negotiable",
            budget_usd_est=0.0,
            comments_count=15,
            created_at=(now - timedelta(days=20)).isoformat(),
        )
        scored = score_opportunity(opp, self.config, now=now)
        self.assertLessEqual(scored.score, 20)

    def test_verified_escrow_beats_unverified_bounty(self) -> None:
        now = datetime.now(timezone.utc)
        verified = Opportunity(
            id="v-1",
            source="github_bounty",
            title="$200 Algora Bounty: Python AI SDK fix",
            url="https://github.com/real-org/sdk/issues/10",
            summary="Fix retry bug via algora.io.",
            budget_text="$200",
            budget_usd_est=200.0,
            tags=["github", "bounty", "verified-escrow"],
            comments_count=0,
            created_at=(now - timedelta(hours=3)).isoformat(),
        )
        unverified = Opportunity(
            id="u-1",
            source="github_bounty",
            title="$200 Bounty: Python AI SDK fix",
            url="https://github.com/random-org/repo/issues/10",
            summary="Fix retry bug.",
            budget_text="$200",
            budget_usd_est=200.0,
            tags=["github", "bounty"],
            comments_count=0,
            created_at=(now - timedelta(hours=3)).isoformat(),
        )
        s_ver = score_opportunity(verified, self.config, now=now)
        s_unver = score_opportunity(unverified, self.config, now=now)
        self.assertGreater(s_ver.score, s_unver.score)
        triage_unver = build_rule_fallback_triage(s_unver)
        self.assertIn("未检测到 Algora", triage_unver["red_flags"])


class TestV11SourceFilters(unittest.TestCase):
    def test_blocked_aggregator_repo_filtered(self) -> None:
        cfg = {"blocked_repos": ["bounty-plaza", "honeypot"]}
        self.assertTrue(
            _is_blocked_or_aggregator(
                "zhangjiayang6835-cyber/bounty-plaza",
                "[Bounty] [BOUNTY $5000] org/repo#1",
                "https://github.com/zhangjiayang6835-cyber/bounty-plaza/issues/4518",
                cfg,
            )
        )
        self.assertTrue(
            _is_blocked_or_aggregator(
                "someone/mirror",
                "[Bounty] [BOUNTY $300] org/repo#42 — mirror",
                "https://github.com/someone/mirror/issues/1",
                cfg,
            )
        )
        self.assertFalse(
            _is_blocked_or_aggregator(
                "cool-ai/agent-sdk",
                "Add streaming support ($250 bounty)",
                "https://github.com/cool-ai/agent-sdk/issues/88",
                cfg,
            )
        )

    def test_parse_remoteok_and_hn_freelance(self) -> None:
        cfg = {"preferred_keywords": ["python", "ai"], "negative_keywords": ["onsite only"]}
        rok_payload = [
            {"legal": "RemoteOK API notice"},
            {
                "position": "Senior Deal Desk Manager",
                "company": "ClickHouse",
                "location": "(US)",
                "url": "https://remoteok.com/remote-jobs/99999",
                "description": "<p>Deal desk revenue ops role.</p>",
                "salary_min": 150000,
                "salary_max": 200000,
                "tags": ["sales", "ops"],
            },
            {
                "position": "Senior Python AI Automation Engineer",
                "company": "AcmeAI",
                "url": "https://remoteok.com/remote-jobs/12345",
                "description": "<p>Build LLM agents in Python.</p>",
                "salary_min": 96000,
                "salary_max": 120000,
                "tags": ["python", "ai"],
                "date": "2026-12-18T00:00:00+00:00",
            },
        ]
        rok_items = parse_remoteok_payload(rok_payload, cfg)
        self.assertEqual(len(rok_items), 1)
        self.assertEqual(rok_items[0].source, "remoteok")
        self.assertEqual(rok_items[0].budget_text, "$96,000-$120,000/yr")
        self.assertEqual(rok_items[0].budget_usd_est, 0.0)

        hn_hits = [
            {
                "objectID": "999001",
                "author": "founder1",
                "comment_text": "SEEKING FREELANCER | Remote | Need Python scraping + MCP tool ($1,500 budget).",
                "created_at": "2026-12-18T01:00:00Z",
            },
            {
                "objectID": "999002",
                "author": "dev1",
                "comment_text": "SEEKING WORK | Full-stack React & Python dev available.",
                "created_at": "2026-12-18T01:05:00Z",
            },
        ]
        hn_items = parse_hn_freelance_hits(hn_hits, cfg)
        self.assertEqual(len(hn_items), 1)
        self.assertEqual(hn_items[0].source, "hn_freelance")
        self.assertEqual(hn_items[0].budget_text, "$1,500")


class TestLLMRouter(unittest.TestCase):
    def _sample_opp(self) -> Opportunity:
        return Opportunity(
            id="llm-1",
            source="github_bounty",
            title="$200 Bounty: MCP Server tool",
            url="https://github.com/org/repo/issues/2",
            summary="Implement MCP Server tool in Python with tests.",
            budget_text="$200",
            budget_usd_est=200.0,
            score=82,
        )

    def test_parse_json_with_markdown_fences(self) -> None:
        raw = """```json
        {
          "summary_zh": "需要用 Python 实现一个 MCP Server 工具并附带测试。",
          "difficulty": "Medium",
          "estimated_hours": "3-4h",
          "fit_reason": "匹配 Python 与 MCP 栈",
          "action_plan": "1. 读接口 2. 写实现 3. 跑测试",
          "pitch_draft": "Hi, I can deliver this in 24h.",
          "red_flags": "低风险"
        }
        ```"""
        parsed = _parse_triage_json(raw, "mock-provider")
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["provider"], "mock-provider")
        self.assertEqual(parsed["difficulty"], "Medium")

    def test_provider_cascade_and_fallback(self) -> None:
        opp = self._sample_opp()

        def failing_provider(_prompt: str, _env: dict[str, str]) -> str | None:
            raise TimeoutError("simulated timeout")

        def working_provider(_prompt: str, _env: dict[str, str]) -> str | None:
            return json.dumps(
                {
                    "summary_zh": "测试摘要",
                    "difficulty": "Easy",
                    "estimated_hours": "2h",
                    "fit_reason": "高匹配",
                    "action_plan": "1. 测试",
                    "pitch_draft": "Hello",
                    "red_flags": "低风险",
                }
            )

        res = triage_opportunity(
            opp,
            env={},
            use_llm=True,
            providers=[("fail-first", failing_provider), ("backup-ok", working_provider)],
        )
        self.assertEqual(res["provider"], "backup-ok")
        self.assertEqual(res["summary_zh"], "测试摘要")

        fallback = triage_opportunity(
            opp,
            env={},
            use_llm=True,
            providers=[("fail-only", failing_provider)],
        )
        self.assertEqual(fallback["provider"], "rule-fallback")
        self.assertIn("Hi!", fallback["pitch_draft"])


class TestDedupAndEndToEndPipeline(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="cashflow_radar_test_"))
        self.project_root = Path(__file__).resolve().parent.parent
        shutil.copytree(self.project_root / "config", self.tmp_dir / "config")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_notifier_dry_run(self) -> None:
        opp = Opportunity(
            id="n-1",
            source="github_bounty",
            title="$150 Test Bounty",
            url="https://github.com/org/repo/issues/9",
            summary="Test summary",
            budget_text="$150",
            score=85,
        )
        res = send_notifications([opp], env={}, dry_run=True)
        self.assertEqual(res["sent_channels"], ["dry-run"])
        self.assertIn("$150 Test Bounty", res["preview"])

    def test_preserve_existing_triage_on_archive_merge(self) -> None:
        data_dir = self.tmp_dir / "data"
        seen: dict[str, str] = {}
        first = Opportunity(
            id="dup-1",
            source="v2ex",
            title="Python script",
            url="https://www.v2ex.com/t/1",
            summary="Need script",
            score=75,
            ai_triage={"summary_zh": "保留的AI分析", "provider": "gemini-free-tier"},
        )
        merge_and_save_archive(data_dir, [first], seen)

        second_run_same = Opportunity(
            id="dup-1",
            source="v2ex",
            title="Python script",
            url="https://www.v2ex.com/t/1",
            summary="Need script",
            score=75,
            ai_triage=None,
        )
        merged = merge_and_save_archive(data_dir, [second_run_same], seen)
        self.assertEqual(len(merged), 1)
        self.assertIsNotNone(merged[0].ai_triage)
        assert merged[0].ai_triage is not None
        self.assertEqual(merged[0].ai_triage["summary_zh"], "保留的AI分析")

    def test_demo_pipeline_end_to_end_and_dedup(self) -> None:
        cfg_path = self.tmp_dir / "config" / "radar_config.json"
        run1 = run_pipeline(
            root_dir=self.tmp_dir,
            config_path=cfg_path,
            demo=True,
            dry_run=True,
        )
        self.assertEqual(run1["fetched"], 4)
        self.assertEqual(run1["new"], 4)
        self.assertGreaterEqual(run1["notified"], 1)

        feed_path = self.tmp_dir / "site" / "data" / "public_feed.json"
        digest_path = self.tmp_dir / "reports" / "latest_digest.md"
        seen_path = self.tmp_dir / "data" / "seen.json"
        self.assertTrue(feed_path.exists())
        self.assertTrue(digest_path.exists())
        self.assertTrue(seen_path.exists())

        feed = load_json_file(feed_path, {})
        self.assertEqual(len(feed.get("items", [])), 4)
        self.assertIn("stats", feed)
        self.assertIn("monetization", feed)

        # Second run with same demo items should detect 0 new items
        run2 = run_pipeline(
            root_dir=self.tmp_dir,
            config_path=cfg_path,
            demo=True,
            dry_run=True,
        )
        self.assertEqual(run2["new"], 0)
        self.assertEqual(run2["notified"], 0)


if __name__ == "__main__":
    unittest.main()
