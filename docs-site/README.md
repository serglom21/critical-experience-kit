# Journeys skill docs site

Static docs for the `sentry-instrument-journeys` skill, built from `content/*.md` into `dist/`.
Every page is also published as Markdown (`/<page>.md`), with `/llms.txt` (index) and
`/llms-full.txt` (everything in one file) for AI agents.

```bash
npm install
npm run build      # → dist/ ; fails on a broken internal link or #anchor
npm test
npm run dev        # build and serve locally
```

## Deploy on Vercel

New Project → import this repo → **Root Directory** `docs-site` → **Framework Preset** *Other* →
Deploy. Build settings come from `vercel.json`. If your team protects all deployments by default
and the docs should be reachable without a Vercel login, set **Deployment Protection** to
*Standard Protection*.

Optional environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `CE_DOCS_BASE_URL` | the project's production URL | Absolute links in `llms.txt` and `sitemap.xml` |
| `CE_DOCS_PROXY_URL` | `https://ce-proxy.sentry.dev` | Proxy URL shown in examples |

## Editing

One file per page in `content/`, with front matter `title`, `description` (used in `llms.txt`)
and `order`. Keep the pages true to the CLI: when a flag, default or behaviour changes in the
kit, change the page in the same PR.
