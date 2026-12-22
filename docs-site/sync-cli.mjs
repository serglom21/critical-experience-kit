// Copies the CLI's own docs (repo root) into content/cli/ as site pages, so there is one source
// of truth and the page set stays in the repo (Vercel builds from docs-site/ alone).
//
//   npm run sync-cli          rewrite content/cli/*.md from the repo docs
//   node sync-cli.mjs --check exit 1 if content/cli/ is out of date (the test runs this)
//
// Links to other CLI docs become site links; links to anything else become GitHub links.

import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const OUT = join(HERE, "content", "cli");
const GITHUB = "https://github.com/serglom21/critical-experience-kit/blob/main/";

// source file -> page. Order is the order in the sidebar.
export const CLI_PAGES = [
  { src: "README.md", slug: "overview", title: "Overview",
    description: "What sentry-cex does, install, the three commands, and how it relates to the skill." },
  { src: "MANUAL.md", slug: "manual", title: "Manual",
    description: "Workflow, questions, signals, files, journeys.yaml, Sentry login and dashboards, re-running, troubleshooting, command reference." },
  { src: "CUSTOMER.md", slug: "customer", title: "Run it on your service",
    description: "What each sentry-cex command reads, writes and sends, and the steps to run it on a service." },
  { src: "SIGNAL.md", slug: "signals", title: "Choosing signals",
    description: "Which of spans, errors, logs and metrics a generated spec asks for, and why." },
  { src: "gap/rules.md", slug: "rules", title: "Gap rules",
    description: "The rule catalog the gap analysis checks, with the rationale for each." },
  { src: "ARCHITECTURE.md", slug: "architecture", title: "Architecture",
    description: "How sentry-cex is built, layer by layer, and how to run each stage on its own." },
];

const SITE_LINK = new Map(CLI_PAGES.map((p) => [p.src, `/cli/${p.slug}`]));

export function convert(page, raw) {
  const body = raw.replace(/\]\(([^)\s#]+)(#[^)\s]*)?\)/g, (m, target, frag = "") => {
    if (/^(https?:|mailto:|\/)/.test(target)) return m;
    // resolve relative to the source file's directory
    const dir = dirname(page.src);
    const path = join(dir === "." ? "" : dir, target).replace(/\\/g, "/");
    if (SITE_LINK.has(path)) return `](${SITE_LINK.get(path)}${frag})`;
    return `](${GITHUB}${path}${frag})`;
  });
  const order = CLI_PAGES.indexOf(page) + 1;
  return `---\ntitle: ${page.title}\ndescription: ${page.description}\norder: ${order}\n---\n\n${body.trimEnd()}\n`;
}

export function expected() {
  return CLI_PAGES.map((p) => ({ page: p, text: convert(p, readFileSync(join(ROOT, p.src), "utf8")) }));
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  if (!existsSync(join(ROOT, "README.md"))) {
    console.error("the repo root docs are not next to docs-site/; nothing to sync");
    process.exit(1);
  }
  const check = process.argv.includes("--check");
  let stale = 0;
  if (!check) mkdirSync(OUT, { recursive: true });
  for (const { page, text } of expected()) {
    const file = join(OUT, `${page.slug}.md`);
    const have = existsSync(file) ? readFileSync(file, "utf8") : null;
    if (have === text) continue;
    stale++;
    if (check) console.error(`out of date: content/cli/${page.slug}.md (run: npm run sync-cli)`);
    else writeFileSync(file, text);
  }
  if (check && stale) process.exit(1);
  console.log(check ? "content/cli/ is up to date" : `synced ${CLI_PAGES.length} CLI pages (${stale} changed)`);
}
