# sentry-cex explorer proxy

A small Vercel function that holds the OpenRouter key for `sentry-cex explore --mode openrouter`, so the
packaged CLI never ships it. Anyone who installs a package can read a key inside it; here the key
lives only in this function's environment, and each SE or customer gets a personal token.

What it does on every request to `POST /api/v1/chat/completions`:

- **Checks the caller's token.** Tokens are stored as SHA-256 hashes, so the env var never holds a
  usable token. Wrong or missing → `401`.
- **Allows only the explorer's model** (`anthropic/claude-sonnet-5.5` by default) and only the
  fields `sentry-cex explore` sends. Provider routing, plugins and anything else are dropped. Streaming is refused.
- **Caps output** at 32,000 tokens per request and the request body at 3.5 MB.
- **Optional daily budget per token** (20M tokens/day by default) when Upstash Redis is connected.
  A spent budget returns `402`, which `sentry-cex explore` reports without retrying.
- **Logs one line per request**: who, model, status, token counts, latency. It never logs the prompt, the
  response, a token or the key.

Requests carry the customer's source code (that is what the explorer reads). The proxy does not
store or log it, but it does pass through your Vercel project and on to OpenRouter. Say so in any
customer security review.

## Deploy (about 10 minutes)

1. **Create the project.** In Vercel: Add New → Project → import `serglom21/critical-experience-kit`.
   Set **Root Directory** to `proxy` and **Framework Preset** to *Other*. No build command.
2. **Mint your first token** locally (Node 22+):
   ```bash
   cd proxy && npm run mint -- sergio
   ```
   It prints a token (keep it; it is not stored anywhere) and a line like `"sergio": "36c1…"`.
3. **Set environment variables** (Project → Settings → Environment Variables, Production):

   | Name | Value |
   |---|---|
   | `OPENROUTER_API_KEY` | your OpenRouter key |
   | `CE_PROXY_TOKENS` | `{"sergio": "36c1…"}`. A JSON object of name → hash; add one entry per person |
   | `CE_PROXY_MODELS` | optional, comma-separated; default `anthropic/claude-sonnet-5.5` |
   | `CE_PROXY_DAILY_TOKENS` | optional; default `20000000` (only enforced with Redis, step 4) |
   | `CE_PROXY_MAX_OUTPUT_TOKENS` | optional; default `32000` |

4. **Optional: per-token daily budget.** Add Upstash Redis from the Vercel Marketplace (Storage →
   Upstash → Redis) and connect it to this project. It sets `KV_REST_API_URL` / `KV_REST_API_TOKEN`
   (or `UPSTASH_REDIS_REST_URL` / `_TOKEN`), which the proxy reads. Without it, everything else
   still works. If Redis is down, the proxy allows requests rather than blocking runs.
5. **Deploy**, then check the configuration (spends nothing, reveals no secrets):
   ```bash
   curl https://<your-project>.vercel.app/api/health
   # {"ok":true,"openrouter_key_set":true,"tokens_configured":1,"models":[...],"daily_budget":false}
   ```
6. **Set a credit limit on the OpenRouter key itself** (openrouter.ai → Keys). That is the hard
   backstop if every other limit fails.

Env var changes take effect on the next deployment: redeploy after adding or removing a token.

## Use it

```bash
export CE_PROXY_TOKEN=cep_…            # your personal token
sentry-cex explore --repo . --mode openrouter --out ce-work
```

`sentry-cex` uses `https://ce-proxy.sentry.dev` by default (`DEFAULT_PROXY_URL` in `gap/explore.py`).
For another deployment, also set `CE_PROXY_URL=https://<your-project>.vercel.app`.

`sentry-cex explore` prints `… via the sentry-cex proxy` when it is using it. With a proxy token or
`CE_PROXY_URL` set, it never sends `OPENROUTER_API_KEY` anywhere, even if that is also set.

## Manage tokens

- **Add a person:** `npm run mint -- <name>`, add the hash to `CE_PROXY_TOKENS`, redeploy, and send
  them the token privately.
- **Revoke:** delete their entry from `CE_PROXY_TOKENS` and redeploy.
- **See usage:** Vercel → Logs, filter on `ce_proxy`. Each line has the user and token counts.

## Limits worth knowing

- The daily budget counts tokens, not dollars, and is checked before each request, so requests
  already in flight can overshoot it slightly.
- Function timeout is 300 s, the Hobby maximum. One explorer request takes well under a minute;
  a whole run is many requests, so the run length itself is not limited by this.
- Vercel rejects request bodies over 4.5 MB before the function runs. The explorer's trimmed
  conversation stays far below that.

## Test

```bash
cd proxy && npm test      # node:test, no dependencies
```
