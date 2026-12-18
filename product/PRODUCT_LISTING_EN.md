# Global Digital Product Listing (Gumroad / X / Indie Hackers)

> Designed for instant USD revenue settled to a Hong Kong bank account via Gumroad.
> - Live demo URL: `https://alice.crshaon01.workers.dev/`
> - Published Gumroad checkout: `https://crshaon.gumroad.com/l/alice-radar`
> - Repo / fulfillment link: `https://github.com/ShaunXD2233/alice`

---

## Product Title
**Alice Radar: Zero-Cost Autonomous Bounty & Freelance Intelligence Stack (Python + GitHub Actions + Free AI Router)**

## Short Tagline
Stop burning expensive AI tokens scraping job boards. Deploy a $0/mo multi-AI radar that catches fresh GitHub USD bounties & remote gigs every 2 hours and pushes ready-to-send pitches to your phone.

---

## Product Description

Most "autonomous AI agents" burn API credits in infinite loops and return $0.
**Alice Radar** flips the architecture into a lean, deterministic **3-stage funnel** with **zero server bills** and **near-zero token spend**:

1. **Zero-Dependency Python 3.12 Collector Across 6 Live Channels (`src/sources.py`)**
   - Polls open unassigned GitHub cash bounties (prioritizing verified `Algora` / `Polar` / `Opire` escrow and filtering out aggregator/honeypot spam), **Hacker News `Seeking Freelancer`**, **RemoteOK**, **Reddit `r/forhire`**, **V2EX**, and **Eleduck**.
2. **Layer 0 Deterministic Scorer (0 LLM Tokens)**
   - Scores every lead 0–100 by explicit budget size, freshness (<24h), competition (0–2 comments), and negative/spam filtering before calling any LLM.
3. **Layer 1 Multi-Provider Free AI Router (`src/llm_router.py`)**
   - Automatically cascades through **Cloudflare Workers AI (free tier)** → **Gemini Flash (free tier)** → **OpenRouter `:free` models** → **DeepSeek** → deterministic fallback.
   - Generates structured risk checks, estimated build hours, 3-step AI coding plans, and tailored outreach/PR claim drafts.
4. **Built-in Micro-SaaS Frontend + Cloudflare Worker (`site/` & `worker/`)**
   - Ready to deploy on **Cloudflare Pages / Vercel** in 2 minutes, complete with search, filters, 1-click pitch copy, and VIP subscription CTA blocks.
5. **100% Automated via GitHub Actions Cron**
   - Runs every 2 hours and pushes instant alerts to Telegram, Discord, Feishu, WeCom, or WeChat.

---

## Pricing Tiers

- **$19 — Starter Source Kit**: Full zero-dependency repo + GitHub Actions workflow + Buyer Quickstart Guide.
- **$39 — Pro Monetization Bundle**: Starter Kit + Cloudflare Worker AI Edge Proxy + Multi-channel alert configs + Outreach templates.
- **$149 — Done-For-You Setup**: 1-on-1 deployment + custom niche RSS/API source added for your market.

---

## Launch Post Template for X (Twitter) / Indie Hackers

> Built a $0/month "Alice Radar" using pure Python stdlib + GitHub Actions + Cloudflare Workers AI free tier.
>
> Instead of letting an LLM burn tokens looping 24/7, it uses deterministic rules to filter out 90% of noise first, and only uses free-tier AI on high-value GitHub bounties & `[Hiring]` leads before pinging my phone with a ready-to-send pitch.
>
> Zero VPS. Zero npm dependencies. Live dashboard on Cloudflare Pages.
> Grab the template on Gumroad: https://crshaon.gumroad.com/l/alice-radar | Live radar demo: https://alice.crshaon01.workers.dev/ (Repo: `https://github.com/ShaunXD2233/alice`)
