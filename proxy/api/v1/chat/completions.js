// POST /api/v1/chat/completions: OpenAI/OpenRouter-compatible endpoint for `ce explore`.
// All logic is in lib/proxy.js; this file only adapts Vercel's Node request/response.
import { handle, upstashStore } from "../../../lib/proxy.js";

export const config = { maxDuration: 300 }; // Hobby plan maximum; one explorer request is far shorter

export default async function handler(request, response) {
  const env = process.env;
  const out = await handle(
    { method: request.method, headers: request.headers, body: request.body },
    {
      env,
      fetch,
      store: upstashStore(env, fetch),
      // One JSON line per request in Vercel's logs: who, which model, tokens, latency.
      // Never the prompt, the response or any key.
      log: (rec) => console.log(JSON.stringify({ ce_proxy: rec })),
    },
  );
  for (const [k, v] of Object.entries(out.headers)) response.setHeader(k, v);
  response.status(out.status).send(out.body);
}
