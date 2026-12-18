"""Layer 1: Multi-provider free/low-cost LLM triage router with rule fallback."""

from __future__ import annotations

import json
import os
import re
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from src.models import Opportunity

TRIAGE_FIELDS = (
    "summary_zh",
    "difficulty",
    "estimated_hours",
    "fit_reason",
    "action_plan",
    "pitch_draft",
    "red_flags",
)


def _strip_json_fences(raw_text: str) -> str:
    """Extract JSON payload even if wrapped in markdown code fences."""
    text = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


def _parse_triage_json(raw_text: str, provider_name: str) -> dict[str, Any] | None:
    cleaned = _strip_json_fences(raw_text)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None

    return {
        "summary_zh": str(data.get("summary_zh", "")).strip() or "待人工确认需求细节",
        "difficulty": str(data.get("difficulty", "Medium")).strip(),
        "estimated_hours": str(data.get("estimated_hours", "2-6h")).strip(),
        "fit_reason": str(data.get("fit_reason", "")).strip(),
        "action_plan": str(data.get("action_plan", "")).strip(),
        "pitch_draft": str(data.get("pitch_draft", "")).strip(),
        "red_flags": str(data.get("red_flags", "无明显风险")).strip(),
        "provider": provider_name,
    }


def _build_compact_prompt(opp: Opportunity) -> str:
    """Build a token-minimal prompt (<450 input tokens) for triage."""
    body_excerpt = opp.summary[:1200]
    tags_str = ", ".join(opp.tags[:6])
    return (
        "You are a senior freelance & open-source bounty analyst. "
        "Respond ONLY with a valid JSON object containing these exact keys: "
        "summary_zh (1-2 Chinese sentences), "
        "difficulty (Easy|Medium|Hard), "
        "estimated_hours (e.g. '2-4h'), "
        "fit_reason (short Chinese reason why it's profitable), "
        "action_plan (3 short numbered steps in Chinese to deliver with AI coding), "
        "pitch_draft (a ready-to-send concise outreach or PR claim message matching the post language), "
        "red_flags (short risk note in Chinese or '低风险').\n\n"
        f"Source: {opp.source}\n"
        f"Title: {opp.title}\n"
        f"Budget: {opp.budget_text}\n"
        f"Comments: {opp.comments_count}\n"
        f"Tags: {tags_str}\n"
        f"Body: {body_excerpt}"
    )


def _post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout: int = 25,
) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req_headers = {"Content-Type": "application/json", "User-Agent": "AliceRadar/1.0"}
    req_headers.update(headers)
    req = Request(url, data=body, headers=req_headers, method="POST")
    with urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw)


def _call_cloudflare_ai(prompt: str, env: dict[str, str]) -> str | None:
    account_id = env.get("CF_ACCOUNT_ID", "").strip()
    token = env.get("CF_API_TOKEN", "").strip()
    if not account_id or not token:
        return None
    model = env.get("CF_AI_MODEL", "").strip() or "@cf/meta/llama-3.1-8b-instruct"
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"
    data = _post_json(
        url,
        {
            "messages": [
                {"role": "system", "content": "Output strict JSON only."},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": 550,
            "temperature": 0.2,
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    result = data.get("result", {})
    if isinstance(result, dict):
        return str(result.get("response", "") or "")
    return None


def _call_gemini(prompt: str, env: dict[str, str]) -> str | None:
    api_key = env.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    model = env.get("GEMINI_MODEL", "").strip() or "gemini-2.5-flash"
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}"
        f":generateContent?key={api_key}"
    )
    data = _post_json(
        url,
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": 600,
                "responseMimeType": "application/json",
            },
        },
        headers={},
    )
    candidates = data.get("candidates", [])
    if candidates:
        parts = candidates[0].get("content", {}).get("parts", [])
        if parts:
            return str(parts[0].get("text", "") or "")
    return None


def _call_openai_compat(
    base_url: str,
    api_key: str,
    model: str,
    prompt: str,
    extra_headers: dict[str, str] | None = None,
) -> str | None:
    endpoint = base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}"}
    if extra_headers:
        headers.update(extra_headers)
    data = _post_json(
        endpoint,
        {
            "model": model,
            "messages": [
                {"role": "system", "content": "Output strict JSON only."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
            "max_tokens": 550,
        },
        headers=headers,
    )
    choices = data.get("choices", [])
    if choices:
        return str(choices[0].get("message", {}).get("content", "") or "")
    return None


def _call_openrouter(prompt: str, env: dict[str, str]) -> str | None:
    api_key = env.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        return None
    model = env.get("OPENROUTER_MODEL", "").strip() or "meta-llama/llama-3.3-70b-instruct:free"
    return _call_openai_compat(
        "https://openrouter.ai/api/v1",
        api_key,
        model,
        prompt,
        extra_headers={"HTTP-Referer": "https://github.com/ShaunXD2233/alice", "X-Title": "AliceRadar"},
    )


def _call_deepseek(prompt: str, env: dict[str, str]) -> str | None:
    api_key = env.get("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        return None
    model = env.get("DEEPSEEK_MODEL", "").strip() or "deepseek-chat"
    return _call_openai_compat("https://api.deepseek.com/v1", api_key, model, prompt)


def _call_custom_openai(prompt: str, env: dict[str, str]) -> str | None:
    base_url = env.get("OPENAI_COMPAT_BASE_URL", "").strip()
    api_key = env.get("OPENAI_COMPAT_API_KEY", "").strip()
    if not base_url or not api_key:
        return None
    model = env.get("OPENAI_COMPAT_MODEL", "").strip() or "Qwen/Qwen2.5-7B-Instruct"
    return _call_openai_compat(base_url, api_key, model, prompt)


def build_rule_fallback_triage(opp: Opportunity) -> dict[str, Any]:
    """Generate a structured Chinese action plan & pitch without calling any LLM."""
    is_bounty = opp.source == "github_bounty"
    if is_bounty:
        difficulty = "Medium" if opp.budget_usd_est >= 200 else "Easy"
        hours = "2-6h" if opp.budget_usd_est >= 200 else "1-3h"
        action_plan = (
            "1. Fork 仓库并在本地跑通现有单测，确认可复现 Issue；\n"
            "2. 在 Issue 下留言确认无人认领且维护者接受方案后，用高阶 AI 辅助编写最小修复补丁；\n"
            "3. 补齐单元测试与变更说明，人工审查 Diff 后提交 PR 并绑定 Algora 结算。"
        )
        pitch_draft = (
            f"Hi! I've reviewed `{opp.title}` and reproduced the scope locally. "
            "If this bounty is still open for claims, I'd love to take it on and submit a tested PR within 24 hours."
        )
    elif opp.source in ("reddit_forhire", "hn_freelance", "remoteok"):
        difficulty = "Medium"
        hours = "3-8h"
        action_plan = (
            "1. 拆解帖子核心交付物，用静态原型/Demo 模板先搭出 60% 骨架截图；\n"
            "2. 私信/评论发送过往类似自动化案例 + 明确工期与里程碑报价；\n"
            "3. 确认 30%-50% 定金（Stripe Link / PayPal HK / Wise）后开始交付。"
        )
        pitch_draft = (
            f"Hi! Regarding '{opp.title}' — I'm a remote Python/TypeScript engineer focused on "
            "AI agents, automation workflows, and fast serverless MVPs (Cloudflare/Vercel). "
            "I can build a working prototype in 24-48h with clean tests and fixed milestone pricing. Happy to share relevant repos!"
        )
    else:
        difficulty = "Easy-Medium"
        hours = "2-6h"
        action_plan = (
            "1. 核对帖子预算、结算方式（优先微信/支付宝分段或平台担保）与交付边界；\n"
            "2. 复用现有脚本/自动化模板，快速给出需求拆解与交付排期；\n"
            "3. 先收 30%-50% 定金再交付完整源码与部署文档。"
        )
        pitch_draft = (
            f"你好，看到你发布的「{opp.title}」。我长期做 Python/TypeScript 自动化脚本、"
            "AI Agent 与无服务器轻量化工具开发，这类需求有现成成熟模板，可快速出原型并按节点交付，方便加微信详聊需求细节与报价。"
        )

    red_flags = "低风险"
    if opp.source == "github_bounty" and "verified-escrow" not in opp.tags:
        red_flags = "未检测到 Algora/Polar 等第三方托管标识，动手前请先确认仓库信誉与结算方式"
    elif opp.comments_count >= 5:
        red_flags = "评论数较多，注意先确认是否已被其他人认领/接单"
    elif opp.budget_usd_est == 0:
        red_flags = "未明确标注预算，沟通时需先确认报价区间避免白忙"

    return {
        "summary_zh": f"来自 {opp.source}，预算 {opp.budget_text}，当前评论 {opp.comments_count} 条，初筛评分 {opp.score}/100。",
        "difficulty": difficulty,
        "estimated_hours": hours,
        "fit_reason": "匹配自动化/AI/全栈技术栈，可用 AI 辅助高杠杆交付。",
        "action_plan": action_plan,
        "pitch_draft": pitch_draft,
        "red_flags": red_flags,
        "provider": "rule-fallback",
    }


DEFAULT_PROVIDERS: list[tuple[str, Callable[[str, dict[str, str]], str | None]]] = [
    ("cloudflare-workers-ai", _call_cloudflare_ai),
    ("gemini-free-tier", _call_gemini),
    ("openrouter-free", _call_openrouter),
    ("deepseek-api", _call_deepseek),
    ("openai-compatible", _call_custom_openai),
]


def triage_opportunity(
    opp: Opportunity,
    env: dict[str, str] | None = None,
    use_llm: bool = True,
    providers: list[tuple[str, Callable[[str, dict[str, str]], str | None]]] | None = None,
) -> dict[str, Any]:
    """Run Layer 1 triage through configured free/cheap LLM providers with safe fallback."""
    if not use_llm:
        return build_rule_fallback_triage(opp)

    runtime_env = dict(os.environ) if env is None else env
    prompt = _build_compact_prompt(opp)
    chain = providers if providers is not None else DEFAULT_PROVIDERS

    for provider_name, fn in chain:
        try:
            raw_text = fn(prompt, runtime_env)
        except (HTTPError, URLError, TimeoutError, ValueError, KeyError, json.JSONDecodeError) as exc:
            print(f"[llm_router] Provider {provider_name} failed ({exc}), falling back...")
            continue

        if not raw_text:
            continue
        parsed = _parse_triage_json(raw_text, provider_name)
        if parsed is not None:
            return parsed
        print(f"[llm_router] Provider {provider_name} returned non-JSON output, falling back...")

    return build_rule_fallback_triage(opp)
