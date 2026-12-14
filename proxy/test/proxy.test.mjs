// node --test test/   (no dependencies)
import { test } from "node:test";
import assert from "node:assert/strict";
import { handle, authenticate, sha256hex, upstashStore, dayKey, OPENROUTER_URL } from "../lib/proxy.js";

const TOKEN = "cep_test-token-alice";
const ENV = {
  OPENROUTER_API_KEY: "sk-or-real-key",
  CE_PROXY_TOKENS: JSON.stringify({ alice: sha256hex(TOKEN), bob: sha256hex("cep_bob") }),
};
const BODY = { model: "anthropic/claude-sonnet-5.5", messages: [{ role: "user", content: "hi" }], tools: [], temperature: 0.2 };
const req = (over = {}) => ({ method: "POST", headers: { authorization: `Bearer ${TOKEN}` }, body: BODY, ...over });

function fakeFetch(status = 200, payload = { choices: [], usage: { prompt_tokens: 1000, completion_tokens: 50 } }) {
  const calls = [];
  const f = async (url, init) => {
    calls.push({ url, init, body: JSON.parse(init.body) });
    return { status, headers: { get: () => "application/json" }, text: async () => JSON.stringify(payload) };
  };
  f.calls = calls;
  return f;
}
function memStore() {
  const m = new Map();
  return { m, get: async (k) => m.get(k) || 0, add: async (k, n) => m.set(k, (m.get(k) || 0) + n) };
}

test("forwards with the server key, never the caller's token", async () => {
  const f = fakeFetch();
  const out = await handle(req(), { env: ENV, fetch: f });
  assert.equal(out.status, 200);
  assert.equal(f.calls[0].url, OPENROUTER_URL);
  assert.equal(f.calls[0].init.headers.authorization, "Bearer sk-or-real-key");
  assert.ok(!JSON.stringify(f.calls[0]).includes(TOKEN));
});

test("missing, wrong or malformed tokens are rejected before any upstream call", async () => {
  for (const h of [undefined, "", "Bearer", "Bearer nope", `Basic ${TOKEN}`, `bearer${TOKEN}`]) {
    const f = fakeFetch();
    const out = await handle(req({ headers: { authorization: h } }), { env: ENV, fetch: f });
    assert.equal(out.status, 401, String(h));
    assert.equal(f.calls.length, 0);
  }
});

test("each token maps to its own user", () => {
  const tokens = JSON.parse(ENV.CE_PROXY_TOKENS);
  assert.equal(authenticate(`Bearer ${TOKEN}`, tokens), "alice");
  assert.equal(authenticate("Bearer cep_bob", tokens), "bob");
  assert.equal(authenticate("Bearer cep_bob", { bad: "not-a-hash" }), null);
});

test("invalid CE_PROXY_TOKENS refuses everyone instead of guessing", async () => {
  const out = await handle(req(), { env: { ...ENV, CE_PROXY_TOKENS: "{oops" }, fetch: fakeFetch() });
  assert.equal(out.status, 500);
});

test("missing OpenRouter key is a 500, not a forwarded request", async () => {
  const f = fakeFetch();
  const out = await handle(req(), { env: { CE_PROXY_TOKENS: ENV.CE_PROXY_TOKENS }, fetch: f });
  assert.equal(out.status, 500);
  assert.equal(f.calls.length, 0);
});

test("only the explorer's model is allowed", async () => {
  const f = fakeFetch();
  const out = await handle(req({ body: { ...BODY, model: "openai/gpt-x-expensive" } }), { env: ENV, fetch: f });
  assert.equal(out.status, 400);
  assert.match(JSON.parse(out.body).error.message, /not allowed/);
  assert.equal(f.calls.length, 0);
  const ok = await handle(req({ body: { ...BODY, model: "x/y" } }), { env: { ...ENV, CE_PROXY_MODELS: "x/y" }, fetch: fakeFetch() });
  assert.equal(ok.status, 200);
});

test("unknown fields (provider routing, plugins) are dropped; max_tokens is capped", async () => {
  const f = fakeFetch();
  await handle(req({ body: { ...BODY, provider: { order: ["x"] }, plugins: [{}], max_tokens: 999999 } }), { env: ENV, fetch: f });
  const sent = f.calls[0].body;
  assert.equal(sent.provider, undefined);
  assert.equal(sent.plugins, undefined);
  assert.equal(sent.max_tokens, 32000);
  assert.deepEqual(sent.messages, BODY.messages);
  assert.equal(sent.temperature, 0.2);
});

test("max_tokens is set when the client sends none (explore.py does not)", async () => {
  const f = fakeFetch();
  await handle(req(), { env: { ...ENV, CE_PROXY_MAX_OUTPUT_TOKENS: "8000" }, fetch: f });
  assert.equal(f.calls[0].body.max_tokens, 8000);
});

test("streaming, empty messages, non-JSON and oversized bodies are refused", async () => {
  const cases = [
    [{ body: { ...BODY, stream: true } }, 400],
    [{ body: { ...BODY, messages: [] } }, 400],
    [{ body: "not json" }, 400],
    [{ body: [1, 2] }, 400],
    [{ body: { ...BODY, messages: [{ role: "user", content: "x".repeat(200) }] } }, 413],
  ];
  for (const [over, code] of cases) {
    const out = await handle(req(over), { env: { ...ENV, CE_PROXY_MAX_BODY_CHARS: "150" }, fetch: fakeFetch() });
    assert.equal(out.status, code, JSON.stringify(over).slice(0, 60));
  }
});

test("a string body is parsed", async () => {
  const out = await handle(req({ body: JSON.stringify(BODY) }), { env: ENV, fetch: fakeFetch() });
  assert.equal(out.status, 200);
});

test("GET is refused", async () => {
  assert.equal((await handle(req({ method: "GET" }), { env: ENV, fetch: fakeFetch() })).status, 405);
});

test("upstream status and body pass through, so explore.py's retries and hints still work", async () => {
  const f = fakeFetch(429, { error: { code: 429, message: "rate limited" } });
  const out = await handle(req(), { env: ENV, fetch: f });
  assert.equal(out.status, 429);
  assert.match(out.body, /rate limited/);
});

test("network failure to OpenRouter is a 502", async () => {
  const out = await handle(req(), { env: ENV, fetch: async () => { throw new TypeError("fetch failed"); } });
  assert.equal(out.status, 502);
});

test("daily budget: usage is counted per user and day, and a spent budget is a 402", async () => {
  const store = memStore();
  const now = () => Date.parse("2026-12-14T10:00:00Z");
  const env = { ...ENV, CE_PROXY_DAILY_TOKENS: "2000" };
  assert.equal((await handle(req(), { env, fetch: fakeFetch(), store, now })).status, 200);
  assert.equal(store.m.get(dayKey("alice", now())), 1050);
  assert.equal((await handle(req(), { env, fetch: fakeFetch(), store, now })).status, 200);
  const f = fakeFetch();
  const out = await handle(req(), { env, fetch: f, store, now });
  assert.equal(out.status, 402); // not 429: the explorer would retry a 429 pointlessly
  assert.equal(f.calls.length, 0);
  // bob has his own budget
  const bob = await handle(req({ headers: { authorization: "Bearer cep_bob" } }), { env, fetch: fakeFetch(), store, now });
  assert.equal(bob.status, 200);
  // and a new UTC day resets
  const tomorrow = () => Date.parse("2026-12-15T00:00:01Z");
  assert.equal((await handle(req(), { env, fetch: fakeFetch(), store, now: tomorrow })).status, 200);
});

test("log line has who/model/tokens and never the prompt or keys", async () => {
  const lines = [];
  await handle(req({ body: { ...BODY, messages: [{ role: "user", content: "SECRET PROMPT" }] } }),
    { env: ENV, fetch: fakeFetch(), log: (r) => lines.push(JSON.stringify(r)) });
  assert.equal(lines.length, 1);
  assert.match(lines[0], /"user":"alice"/);
  assert.match(lines[0], /"prompt_tokens":1000/);
  for (const bad of ["SECRET PROMPT", TOKEN, "sk-or-real-key"]) assert.ok(!lines[0].includes(bad), bad);
});

test("upstash store is off without config and fails open when Redis is down", async () => {
  assert.equal(upstashStore({}, fetch), null);
  const down = upstashStore({ UPSTASH_REDIS_REST_URL: "https://x", UPSTASH_REDIS_REST_TOKEN: "t" },
    async () => ({ ok: false, status: 503 }));
  assert.equal(await down.get("k"), 0);
  await down.add("k", 5); // must not throw
  const calls = [];
  const up = upstashStore({ KV_REST_API_URL: "https://r/", KV_REST_API_TOKEN: "t" },
    async (url, init) => { calls.push([url, JSON.parse(init.body)]); return { ok: true, json: async () => [{ result: "42" }] }; });
  assert.equal(await up.get("k"), 42);
  await up.add("k", 7);
  assert.equal(calls[0][0], "https://r/pipeline");
  assert.deepEqual(calls[1][1], [["INCRBY", "k", "7"], ["EXPIRE", "k", "172800"]]);
});
