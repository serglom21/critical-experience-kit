---
title: Hosted proxy
description: Run LLM discovery without your own model key. Using the ce proxy, issuing tokens, deploying it, and its limits.
order: 5
---

# Hosted proxy

`ce` never ships with a model key: anyone who installs a package can read a key inside it. Instead, a small hosted proxy holds the OpenRouter key, and each person gets their own revocable token.

## Using it

```bash
export CE_PROXY_URL={{PROXY_URL}}
export CE_PROXY_TOKEN=cep_...
ce discover --explorer openrouter --no-sentry
```

The first line of output ends with `via the ce proxy`. With `CE_PROXY_URL` set, `ce` never sends `OPENROUTER_API_KEY` anywhere, even if that is also set.

| Error | Meaning |
|---|---|
| `The ce proxy rejected the token` | `CE_PROXY_TOKEN` is wrong or was revoked. Ask for a new one. |
| `model … is not allowed through this proxy` | `CE_EXPLORER_MODEL` or `--model` is set to another model. Unset it. |
| `daily token budget … is spent` | Your daily budget ran out. It resets at 00:00 UTC. |

## What it enforces

On every request to `POST /api/v1/chat/completions`:

- **Token check.** Tokens are stored only as SHA-256 hashes.
- **Model allowlist.** `anthropic/claude-sonnet-5.5` by default.
- **Field allowlist.** Only the fields `ce explore` sends are forwarded. Provider routing, plugins and anything else are dropped. Streaming is refused.
- **Caps.** 32,000 output tokens per request and a 3.5 MB request body.
- **Daily budget per token** (optional, 20M tokens a day by default) when Upstash Redis is connected.
- **Logging.** One line per request: user, model, status, token counts, latency. Never the prompt, the response, a token or the key.

## Issuing and revoking tokens

From a clone of the kit, with Node 18 or later:

```bash
cd proxy && npm run mint -- <name>
```

This prints a token (send it to that person privately; it is stored nowhere) and a line such as `"name": "36c1…"`. Add that line to the `CE_PROXY_TOKENS` JSON object in the Vercel project's environment variables, then redeploy. To revoke, delete the entry and redeploy.

## Deploying your own

The proxy is in `proxy/` in the kit's repo: a Vercel project with no dependencies.

1. In Vercel, import the repo with **Root Directory** `proxy` and **Framework Preset** *Other*.
2. Set `OPENROUTER_API_KEY` and `CE_PROXY_TOKENS`. Optional: `CE_PROXY_MODELS`, `CE_PROXY_DAILY_TOKENS`, `CE_PROXY_MAX_OUTPUT_TOKENS`.
3. Deploy, then check `GET /api/health`. It should return `"ok": true` and reveals no secrets.
4. If your Vercel team protects all deployments by default, set this project's **Deployment Protection** to *Standard Protection*, so the production domain is reachable. The proxy's own tokens protect it.
5. Set a credit limit on the OpenRouter key itself, as the hard backstop.

## Limits

- The daily budget counts tokens, not dollars, and is checked before each request, so requests already in flight can overshoot it slightly.
- Requests carry the customer's source code, because that is what the explorer reads. The proxy does not store or log it, but it passes through the Vercel project to OpenRouter. If that is not acceptable, use [task mode](/discovery#task-mode-step-by-step).
