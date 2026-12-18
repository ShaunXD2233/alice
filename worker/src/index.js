/**
 * Alice Radar — Zero-Dependency Cloudflare Worker
 *
 * Provides:
 * - GET /api/health
 * - GET /api/feed  (edge-cached proxy for public_feed.json)
 * - POST /api/triage (authenticated AI triage via Cloudflare Workers AI free tier)
 */

function jsonResponse(payload, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(payload, null, 2), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type, Authorization",
      ...extraHeaders,
    },
  });
}

export default {
  async fetch(request, env, ctx) {
    if (request.method === "OPTIONS") {
      return new Response(null, {
        status: 204,
        headers: {
          "Access-Control-Allow-Origin": "*",
          "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
          "Access-Control-Allow-Headers": "Content-Type, Authorization",
        },
      });
    }

    const url = new URL(request.url);

    if (url.pathname === "/api/health") {
      return jsonResponse({
        ok: true,
        service: "alice-radar-worker",
        has_ai_binding: Boolean(env.AI),
        has_feed_url: Boolean(env.FEED_URL),
        timestamp: new Date().toISOString(),
      });
    }

    if (url.pathname === "/api/feed" && request.method === "GET") {
      const feedUrl = env.FEED_URL;
      if (!feedUrl) {
        return jsonResponse(
          { error: "FEED_URL is not configured in wrangler.toml [vars]." },
          503
        );
      }
      const cache = caches.default;
      const cacheKey = new Request(url.toString(), request);
      let cached = await cache.match(cacheKey);
      if (cached) {
        return cached;
      }

      const upstream = await fetch(feedUrl, {
        headers: { "User-Agent": "AliceRadarWorker/1.0" },
      });
      if (!upstream.ok) {
        return jsonResponse(
          { error: "Failed to fetch upstream public_feed.json", status: upstream.status },
          502
        );
      }
      const bodyText = await upstream.text();
      const resp = new Response(bodyText, {
        status: 200,
        headers: {
          "Content-Type": "application/json; charset=utf-8",
          "Cache-Control": "public, max-age=300",
          "Access-Control-Allow-Origin": "*",
        },
      });
      ctx.waitUntil(cache.put(cacheKey, resp.clone()));
      return resp;
    }

    if (url.pathname === "/api/triage" && request.method === "POST") {
      if (!env.TRIAGE_SECRET) {
        return jsonResponse({ error: "TRIAGE_SECRET is not configured." }, 503);
      }
      const auth = request.headers.get("Authorization") || "";
      if (auth !== `Bearer ${env.TRIAGE_SECRET}`) {
        return jsonResponse({ error: "Unauthorized" }, 401);
      }
      if (!env.AI) {
        return jsonResponse({ error: "Workers AI binding [ai] is not enabled." }, 503);
      }

      let body;
      try {
        body = await request.json();
      } catch {
        return jsonResponse({ error: "Invalid JSON body" }, 400);
      }

      const title = String(body.title || "").slice(0, 200);
      const summary = String(body.summary || "").slice(0, 1200);
      const budget = String(body.budget_text || "Negotiable");

      if (!title) {
        return jsonResponse({ error: "Missing title" }, 400);
      }

      const model = env.CF_AI_MODEL || "@cf/meta/llama-3.1-8b-instruct";
      const aiResult = await env.AI.run(model, {
        messages: [
          {
            role: "system",
            content:
              "Respond ONLY with valid JSON: {summary_zh, difficulty, estimated_hours, fit_reason, action_plan, pitch_draft, red_flags}.",
          },
          {
            role: "user",
            content: `Title: ${title}\nBudget: ${budget}\nBody: ${summary}`,
          },
        ],
        max_tokens: 500,
        temperature: 0.2,
      });

      return jsonResponse({ ok: true, model, result: aiResult });
    }

    return jsonResponse(
      {
        name: "Alice Radar Edge API",
        routes: ["GET /api/health", "GET /api/feed", "POST /api/triage"],
      },
      200
    );
  },
};
