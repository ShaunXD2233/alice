"""Unit & integration tests for Cashflow Radar pipeline."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from src.llm_router import _parse_triage_json, triage_opportunity
from src.main import run_pipeline
from src.models import Opportunity
from src.notifier import send_notifications
from src.publisher import load_json_file, merge_and_save_archive
from src.scorer import score_opportunity
from src.sources import extract_budget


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
