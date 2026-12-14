// Core of the ce explorer proxy. Pure logic: every side effect (network, clock, storage,
// logging) is passed in, so test/proxy.test.mjs can exercise it without Vercel or OpenRouter.
//
// Why this exists: the packaged `ce explore --mode openrouter` must not carry the OpenRouter
// key. Anyone who installs a package can read a key inside it and spend on the account.
// Instead the key lives only in this function's environment; each SE or customer gets a
// personal token that can be revoked, is limited to the explorer's model, and has a daily
// token budget.

import { createHash, timingSafeEqual } from "node:crypto";

export const OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions";
const DEFAULTS = {
  models: ["anthropic/claude-sonnet-5.5"],
  maxOutputTokens: 32000,       // a MetaMask submit (400 test-name mappings) fits well inside
  maxBodyChars: 3_500_000,      // Vercel rejects request bodies over 4.5 MB before we see them
  dailyTokens: 20_000_000,      // ~3 large-repo runs a day per token at run-6 rates
  upstreamTimeoutMs: 280_000,   // under the Hobby plan's 300 s function limit
};
// Only what `gap/explore.py` sends. Anything else (provider routing, plugins, transforms)
// could change cost or data handling, so it is dropped rather than forwarded.
const FORWARD_FIELDS = ["model", "messages", "tools", "tool_choice", "temperature", "max_tokens", "top_p", "stop"];

export function sha256hex(s) {
  return createHash("sha256").update(s, "utf8").digest("hex");
}

export function config(env) {
  const list = (v, d) => (v ? v.split(",").map((s) => s.trim()).filter(Boolean) : d);
  const int = (v, d) => (v && /^\d+$/.test(v) ? parseInt(v, 10) : d);
  let tokens = {};
  try {
    tokens = JSON.parse(env.CE_PROXY_TOKENS || "{}");
  } catch {
    tokens = null; // misconfigured: refuse everyone rather than guess
  }
  return {
    key: env.OPENROUTER_API_KEY || "",
    tokens,
    models: list(env.CE_PROXY_MODELS, DEFAULTS.models),
    maxOutputTokens: int(env.CE_PROXY_MAX_OUTPUT_TOKENS, DEFAULTS.maxOutputTokens),
    maxBodyChars: int(env.CE_PROXY_MAX_BODY_CHARS, DEFAULTS.maxBodyChars),
    dailyTokens: int(env.CE_PROXY_DAILY_TOKENS, DEFAULTS.dailyTokens),
    upstreamTimeoutMs: int(env.CE_PROXY_UPSTREAM_TIMEOUT_MS, DEFAULTS.upstreamTimeoutMs),
  };
}

// -> user name, or null. Tokens are stored as SHA-256 hashes, so the env var (and anyone who
// can read it in the Vercel dashboard) never holds a usable token. Compared in constant time.
export function authenticate(authHeader, tokens) {
  const m = /^Bearer\s+(\S+)$/.exec(authHeader || "");
  if (!m || !tokens) return null;
  const got = Buffer.from(sha256hex(m[1]), "hex");
  let found = null;
  for (const [name, hash] of Object.entries(tokens)) {
    if (typeof hash !== "string" || !/^[0-9a-f]{64}$/.test(hash)) continue;
    if (timingSafeEqual(got, Buffer.from(hash, "hex")) && found === null) found = name;
  }
  return found;
}

const json = (status, obj, extra = {}) => ({
  status,
  headers: { "content-type": "application/json", ...extra },
  body: JSON.stringify(obj),
});
// OpenRouter-shaped errors, so the explorer's existing error hints read them.
const err = (status, message, extra) => json(status, { error: { code: status, message } }, extra);

export function dayKey(user, now) {
  return `ce:tokens:${user}:${new Date(now).toISOString().slice(0, 10)}`;
}

/**
 * @param req   {method, headers: {authorization}, body: object|string}
 * @param deps  {env, fetch, store?, now?, log?}
 *   store: {get(key) -> number, add(key, n)}; null disables the daily budget.
 */
export async function handle(req, { env, fetch, store = null, now = Date.now, log = () => {} }) {
  if (req.method !== "POST") return err(405, "POST only", { allow: "POST" });
  const cfg = config(env);
  if (!cfg.key) return err(500, "proxy misconfigured: OPENROUTER_API_KEY is not set");
  if (cfg.tokens === null) return err(500, "proxy misconfigured: CE_PROXY_TOKENS is not valid JSON");

  const user = authenticate(req.headers.authorization, cfg.tokens);
  if (!user) return err(401, "ce proxy rejected the token. Check CE_PROXY_TOKEN, or ask for a new one.");

  let body = req.body;
  const raw = typeof body === "string" ? body : JSON.stringify(body ?? null);
  if (raw.length > cfg.maxBodyChars) return err(413, `request too large (${raw.length} chars)`);
  if (typeof body === "string") {
    try {
      body = JSON.parse(body);
    } catch {
      return err(400, "body is not JSON");
    }
  }
  if (!body || typeof body !== "object" || Array.isArray(body)) return err(400, "body must be a JSON object");
  if (!cfg.models.includes(body.model)) {
    return err(400, `model ${JSON.stringify(body.model)} is not allowed through this proxy; allowed: ${cfg.models.join(", ")}`);
  }
  if (body.stream) return err(400, "streaming is not supported through this proxy");
  if (!Array.isArray(body.messages) || body.messages.length === 0) return err(400, "messages must be a non-empty array");

  const key = dayKey(user, now());
  if (store) {
    const used = Number(await store.get(key)) || 0;
    if (used >= cfg.dailyTokens) {
      // 402, not 429: the explorer retries 429 with backoff, and waiting will not help today.
      return err(402, `daily token budget for '${user}' is spent (${used} of ${cfg.dailyTokens}); resets at 00:00 UTC`);
    }
  }

  const fwd = {};
  for (const f of FORWARD_FIELDS) if (body[f] !== undefined) fwd[f] = body[f];
  fwd.max_tokens = Math.min(Number(fwd.max_tokens) || cfg.maxOutputTokens, cfg.maxOutputTokens);

  const started = now();
  let upstream;
  try {
    upstream = await fetch(OPENROUTER_URL, {
      method: "POST",
      headers: {
        authorization: `Bearer ${cfg.key}`,
        "content-type": "application/json",
        "x-title": "ce explore (proxy)",
      },
      body: JSON.stringify(fwd),
      signal: AbortSignal.timeout(cfg.upstreamTimeoutMs),
    });
  } catch (e) {
    log({ user, model: fwd.model, status: 502, error: String(e && e.name ? e.name : e) });
    return err(502, "could not reach OpenRouter");
  }
  const text = await upstream.text();
  let usage = null;
  try {
    usage = JSON.parse(text).usage || null;
  } catch {
    /* pass the body through untouched */
  }
  const spent = usage ? (Number(usage.prompt_tokens) || 0) + (Number(usage.completion_tokens) || 0) : 0;
  if (store && spent) await store.add(key, spent);
  log({
    user,
    model: fwd.model,
    status: upstream.status,
    prompt_tokens: usage?.prompt_tokens ?? null,
    completion_tokens: usage?.completion_tokens ?? null,
    cached_tokens: usage?.prompt_tokens_details?.cached_tokens ?? null,
    ms: now() - started,
  });
  return {
    status: upstream.status,
    headers: { "content-type": upstream.headers.get("content-type") || "application/json" },
    body: text,
  };
}

// Upstash Redis over its REST API (no SDK, no dependency). Returns null when not configured,
// which turns the daily budget off; the proxy still authenticates, filters and logs.
export function upstashStore(env, fetch) {
  const url = env.UPSTASH_REDIS_REST_URL || env.KV_REST_API_URL;
  const token = env.UPSTASH_REDIS_REST_TOKEN || env.KV_REST_API_TOKEN;
  if (!url || !token) return null;
  const call = async (cmds) => {
    const r = await fetch(`${url.replace(/\/$/, "")}/pipeline`, {
      method: "POST",
      headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
      body: JSON.stringify(cmds),
    });
    if (!r.ok) throw new Error(`upstash ${r.status}`);
    return r.json();
  };
  return {
    async get(key) {
      try {
        const [res] = await call([["GET", key]]);
        return Number(res && res.result) || 0;
      } catch {
        return 0; // budget store down: fail open on reads, the key's own OpenRouter limit still applies
      }
    },
    async add(key, n) {
      try {
        await call([["INCRBY", key, String(n)], ["EXPIRE", key, "172800"]]);
      } catch {
        /* never fail a paid-for response because the counter could not be written */
      }
    },
  };
}
