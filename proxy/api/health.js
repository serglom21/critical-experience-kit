// GET /api/health: configuration check without spending anything or revealing secrets.
import { config } from "../lib/proxy.js";

export default function handler(_request, response) {
  const cfg = config(process.env);
  response.status(200).json({
    ok: Boolean(cfg.key) && cfg.tokens !== null && Object.keys(cfg.tokens || {}).length > 0,
    openrouter_key_set: Boolean(cfg.key),
    tokens_configured: cfg.tokens === null ? "invalid JSON" : Object.keys(cfg.tokens).length,
    models: cfg.models,
    daily_budget: Boolean(process.env.UPSTASH_REDIS_REST_URL || process.env.KV_REST_API_URL),
  });
}
