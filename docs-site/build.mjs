// Builds the journeys skill docs into dist/: one HTML page per content/*.md, plus agent-readable copies.
//
//   dist/<slug>.html        the page (served at /<slug> with cleanUrls)
//   dist/<slug>.md          the same page as Markdown, for agents
//   dist/llms.txt           index of pages (llmstxt.org format)
//   dist/llms-full.txt      every page in one file, so an agent fetches the docs once
//   dist/sitemap.xml        when the site URL is known
//
// Env: CE_DOCS_BASE_URL (else Vercel's production URL), CE_DOCS_PROXY_URL (shown in examples).

import { readFileSync, writeFileSync, mkdirSync, readdirSync, rmSync, copyFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { Marked } from "marked";

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, "content");
const OUT = join(HERE, "dist");
const BASE = (process.env.CE_DOCS_BASE_URL
  || (process.env.VERCEL_PROJECT_PRODUCTION_URL ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}` : "")
).replace(/\/$/, "");
const PROXY_URL = process.env.CE_DOCS_PROXY_URL || "https://ce-proxy.sentry.dev";
const SITE = "Sentry journeys skill";
// Two doc sets share the site. The skill / plugin docs are the default and live at the root;
// the CLI docs live under /cli/. The header dropdown switches between them.
export const SETS = [
  { id: "skill", label: "Skill / plugin", home: "/" },
  { id: "cli", label: "CLI (sentry-cex)", home: "/cli/overview" },
];
const setOf = (slug) => (slug.startsWith("cli/") ? "cli" : "skill");
const SUMMARY = "sentry-instrument-journeys is a skill for AI coding agents that finds an application's key " +
  "business journeys and instruments them in Sentry end to end: a brief, a spec, the change on request, " +
  "verification, and an optional dashboard, through a conversation in which the user makes every business decision.";

export const slugify = (s) => s.toLowerCase().replace(/<[^>]+>/g, "").replace(/&[a-z]+;/g, "")
  .replace(/[`*_]/g, "").replace(/[^a-z0-9\s-]/g, "").trim().replace(/\s+/g, "-");
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const url = (slug, ext = "") => (slug === "index" ? (ext ? `/index${ext}` : "/") : `/${slug}${ext}`);
const abs = (p) => (BASE ? BASE + p : p);

export function parse(raw) {
  const m = /^---\n([\s\S]*?)\n---\n/.exec(raw);
  const meta = {};
  if (m) for (const line of m[1].split("\n")) {
    const i = line.indexOf(":");
    if (i > 0) meta[line.slice(0, i).trim()] = line.slice(i + 1).trim();
  }
  const body = (m ? raw.slice(m[0].length) : raw).replaceAll("{{PROXY_URL}}", PROXY_URL);
  return { meta, body };
}

function renderer(toc, ids = new Set()) {
  const md = new Marked({ gfm: true });
  md.use({
    renderer: {
      heading({ tokens, depth }) {
        const text = this.parser.parseInline(tokens);
        const id = slugify(text);
        ids.add(id);
        if (depth === 2) toc.push({ id, text });
        if (depth === 1) return `<h1 id="${id}">${text}</h1>\n`;
        return `<h${depth} id="${id}"><a class="anchor" href="#${id}" aria-label="Link to this section">#</a>${text}</h${depth}>\n`;
      },
      code({ text, lang }) {
        return `<div class="code"><button class="copy" type="button" aria-label="Copy code">Copy</button>` +
          `<pre><code${lang ? ` class="language-${esc(lang)}"` : ""}>${esc(text)}</code></pre></div>\n`;
      },
      table(token) {
        // wrap so wide tables scroll instead of breaking the layout on small screens
        return `<div class="table">${this.constructor.prototype.table.call(this, token)}</div>\n`;
      },
    },
  });
  return md;
}

function page(p, allPages) {
  const here_set = setOf(p.slug);
  const pages = allPages.filter((q) => setOf(q.slug) === here_set);
  // One list: every page of this doc set, with the current page's sections nested under it.
  const nav = pages.map((q) => {
    const here = q.slug === p.slug;
    const link = `<a class="page" href="${url(q.slug)}"${here ? ' aria-current="page"' : ""}>${esc(q.meta.title)}</a>`;
    const subs = here && q.toc.length > 1
      ? `<div class="sections">${q.toc.map((t) => `<a href="#${t.id}">${t.text}</a>`).join("")}</div>` : "";
    return `<div class="group${here ? " open" : ""}">${link}${subs}</div>`;
  }).join("\n");
  const i = pages.indexOf(p);
  const prev = pages[i - 1], next = pages[i + 1];
  const title = p.slug === "index" ? SITE
    : `${p.meta.title} · ${here_set === "cli" ? "sentry-cex CLI" : SITE}`;
  const picker = `<label class="docset"><span class="sr">Documentation</span>` +
    `<select id="docset" aria-label="Documentation set">` +
    SETS.map((x) => `<option value="${x.home}"${x.id === here_set ? " selected" : ""}>${esc(x.label)}</option>`).join("") +
    `</select></label>` +
    `<noscript><span class="docset-links">${SETS.map((x) => `<a href="${x.home}">${esc(x.label)}</a>`).join(" · ")}</span></noscript>`;
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(title)}</title>
<meta name="description" content="${esc(p.meta.description || SUMMARY)}">
<link rel="alternate" type="text/markdown" href="${url(p.slug, ".md")}" title="This page as Markdown">
<link rel="alternate" type="text/plain" href="/llms-full.txt" title="All docs for LLMs">
${BASE ? `<link rel="canonical" href="${abs(url(p.slug))}">` : ""}
<link rel="stylesheet" href="/style.css">
</head>
<body>
<header class="top">
  <button class="menu" type="button" aria-label="Menu" aria-expanded="false">☰</button>
  <a class="brand" href="/"><span class="mark">CE</span> Sentry journeys</a>
  ${picker}
  <span class="agent-links"><a href="/llms.txt">llms.txt</a><a href="/llms-full.txt">llms-full.txt</a></span>
</header>
<div class="layout">
<nav class="side" aria-label="Docs">${nav}</nav>
<main>
<article>
${p.html}
</article>
<footer class="pager">
  ${prev ? `<a class="prev" href="${url(prev.slug)}"><span>Previous</span>${esc(prev.meta.title)}</a>` : "<span></span>"}
  ${next ? `<a class="next" href="${url(next.slug)}"><span>Next</span>${esc(next.meta.title)}</a>` : "<span></span>"}
</footer>
<p class="raw">For agents: <a href="${url(p.slug, ".md")}">this page as Markdown</a> · <a href="/llms-full.txt">all docs in one file</a></p>
</main>
</div>
<script src="/site.js" defer></script>
</body>
</html>
`;
}

export function build() {
  rmSync(OUT, { recursive: true, force: true });
  mkdirSync(OUT, { recursive: true });
  const load = (dir, prefix) => existsSync(dir) ? readdirSync(dir).filter((f) => f.endsWith(".md")).map((f) => {
    const { meta, body } = parse(readFileSync(join(dir, f), "utf8"));
    for (const k of ["title", "description", "order"]) {
      if (!meta[k]) throw new Error(`${prefix}${f}: front matter is missing '${k}'`);
    }
    return { slug: prefix + f.replace(/\.md$/, ""), meta, body, toc: [], ids: new Set() };
  }).sort((a, b) => Number(a.meta.order) - Number(b.meta.order)) : [];
  // Skill pages first (the default set), then the CLI pages.
  const pages = [...load(SRC, ""), ...load(join(SRC, "cli"), "cli/")];

  const slugs = new Set(pages.map((p) => p.slug));
  for (const p of pages) p.html = renderer(p.toc, p.ids).parse(p.body);
  // Every internal link must point at a real page and, with a #fragment, a real heading.
  const bySlug = Object.fromEntries(pages.map((p) => [p.slug, p]));
  for (const p of pages) {
    for (const [, target, frag] of p.body.matchAll(/\]\((\/[a-z0-9./-]*?)(?:\.md)?(?:#([^)]*))?\)/g)) {
      if (["/llms.txt", "/llms-full.txt"].includes(target)) continue;
      const s = target === "/" ? "index" : target.slice(1);
      if (!slugs.has(s)) throw new Error(`${p.slug}.md links to ${target}, which is not a page`);
      if (frag && !bySlug[s].ids.has(frag)) throw new Error(`${p.slug}.md links to ${target}#${frag}, which is not a heading`);
    }
  }
  for (const p of pages) {
    mkdirSync(dirname(join(OUT, `${p.slug}.html`)), { recursive: true });
    writeFileSync(join(OUT, `${p.slug}.html`), page(p, pages));
    writeFileSync(join(OUT, `${p.slug}.md`), p.body.trimEnd() + "\n");
  }

  const llms = [
    `# ${SITE}`, "", `> ${SUMMARY}`, "",
    "Every page is also available as Markdown at the same path with `.md`. " +
      "`/llms-full.txt` holds all pages in one file. AI coding agents should start with the Install and Run it pages.", "",
    "## Docs: skill / plugin (default)", "",
    ...pages.filter((p) => setOf(p.slug) === "skill")
      .map((p) => `- [${p.meta.title}](${abs(url(p.slug, ".md"))}): ${p.meta.description}`), "",
    "## Docs: CLI (sentry-cex)", "",
    ...pages.filter((p) => setOf(p.slug) === "cli")
      .map((p) => `- [${p.meta.title}](${abs(url(p.slug, ".md"))}): ${p.meta.description}`), "",
  ].join("\n");
  writeFileSync(join(OUT, "llms.txt"), llms);

  const full = [`# ${SITE}`, "", `> ${SUMMARY}`, "",
    ...pages.flatMap((p) => [`<!-- page: ${abs(url(p.slug))} -->`, "", p.body.trim(), "", "---", ""])].join("\n");
  writeFileSync(join(OUT, "llms-full.txt"), full);

  if (BASE) {
    writeFileSync(join(OUT, "sitemap.xml"),
      `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n` +
      pages.map((p) => `  <url><loc>${abs(url(p.slug))}</loc></url>`).join("\n") + "\n</urlset>\n");
  }
  for (const f of ["style.css", "site.js"]) copyFileSync(join(HERE, "assets", f), join(OUT, f));
  // media (videos, posters) served from /media/
  const MEDIA = join(HERE, "assets", "media");
  if (existsSync(MEDIA)) {
    mkdirSync(join(OUT, "media"), { recursive: true });
    for (const f of readdirSync(MEDIA)) copyFileSync(join(MEDIA, f), join(OUT, "media", f));
  }
  return pages;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const pages = build();
  console.log(`built ${pages.length} pages → dist/ (base URL: ${BASE || "relative"})`);
}
