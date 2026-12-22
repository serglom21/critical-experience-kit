# Journeys docs site

Static docs for the `sentry-instrument-journeys` skill and the `sentry-cex` CLI, built from
`content/` into `dist/`. A dropdown in the header switches between the two sets; **Skill / plugin**
is the default and lives at the root, the CLI docs live under `/cli/`.
Every page is also published as Markdown (`/<page>.md`), with `/llms.txt` (index) and
`/llms-full.txt` (everything in one file) for AI agents.

```bash
npm install
npm run sync-cli   # copy the CLI docs from the repo root into content/cli/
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

Skill pages: one file per page in `content/`, with front matter `title`, `description` (used in `llms.txt`)
and `order`. Keep the pages true to the CLI: when a flag, default or behaviour changes in the
kit, change the page in the same PR.

CLI pages are not edited here. They are generated from the repo docs (`README.md`, `MANUAL.md`,
`CUSTOMER.md`, `SIGNAL.md`, `gap/rules.md`, `ARCHITECTURE.md`; the list is in `sync-cli.mjs`). Edit the
source, run `npm run sync-cli`, and commit both. `npm test` fails if `content/cli/` is out of date.
Links between CLI docs become site links; links to other files become GitHub links.
