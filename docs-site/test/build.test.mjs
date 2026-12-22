import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { build, parse, slugify, SETS } from "../build.mjs";
import { CLI_PAGES, expected } from "../sync-cli.mjs";

const OUT = join(dirname(fileURLToPath(import.meta.url)), "..", "dist");
const pages = build();
const skillPages = pages.filter((p) => !p.slug.startsWith("cli/"));
const cliPages = pages.filter((p) => p.slug.startsWith("cli/"));

test("every page is built as HTML and as Markdown", () => {
  assert.equal(skillPages.length, 5);
  assert.equal(cliPages.length, CLI_PAGES.length);
  for (const p of pages) {
    assert.ok(existsSync(join(OUT, `${p.slug}.html`)), p.slug);
    assert.ok(existsSync(join(OUT, `${p.slug}.md`)), p.slug);
  }
});

test("llms.txt lists every page; llms-full.txt contains every page", () => {
  const idx = readFileSync(join(OUT, "llms.txt"), "utf8");
  const full = readFileSync(join(OUT, "llms-full.txt"), "utf8");
  assert.match(idx, /^# /);
  assert.match(idx, /^> /m);
  for (const p of pages) {
    assert.ok(idx.includes(`.md): ${p.meta.description}`), p.slug);
    assert.ok(full.includes(p.body.trim().split("\n")[0]), p.slug);
  }
});

test("the proxy URL placeholder never reaches the output", () => {
  for (const f of readdirSync(OUT)) {
    if (/\.(html|md|txt)$/.test(f)) assert.ok(!readFileSync(join(OUT, f), "utf8").includes("{{PROXY_URL}}"), f);
  }
});

test("each HTML page links its Markdown twin for agents", () => {
  for (const p of pages) {
    const html = readFileSync(join(OUT, `${p.slug}.html`), "utf8");
    assert.ok(html.includes('rel="alternate" type="text/markdown"'), p.slug);
  }
});

test("no secret-looking strings in the published docs", () => {
  const files = [...readdirSync(OUT), ...readdirSync(join(OUT, "cli")).map((f) => join("cli", f))];
  const all = files.filter((f) => /\.(html|md|txt)$/.test(f))
    .map((f) => readFileSync(join(OUT, f), "utf8")).join("\n");
  assert.ok(!/sk-or-v1-[A-Za-z0-9]{20,}/.test(all));
  assert.ok(!/cep_[A-Za-z0-9_-]{20,}/.test(all));
});

test("the skill docs describe the skill, not the CLI", () => {
  for (const p of skillPages) {
    assert.ok(!/\bce (discover|review|report|snapshot)\b/.test(p.body), p.slug);
    assert.ok(!p.body.includes("pip install"), p.slug);
    assert.ok(!p.body.includes("CE_PROXY_TOKEN"), p.slug);
  }
});

test("internal links point at pages that exist", () => {
  const slugs = new Set(pages.map((p) => (p.slug === "index" ? "" : p.slug)));
  for (const p of pages) {
    for (const [, target] of p.body.matchAll(/\]\(\/([a-z/-]*)(?:#[a-z0-9-]+)?\)/g)) {
      assert.ok(slugs.has(target), `${p.slug} links /${target}`);
    }
  }
});

test("front matter and slugs", () => {
  const { meta, body } = parse("---\ntitle: A: B\norder: 2\n---\n# Hi\n");
  assert.equal(meta.title, "A: B");
  assert.equal(body, "# Hi\n");
  assert.equal(slugify("How the <code>LLM</code> explorer works"), "how-the-llm-explorer-works");
});

test("the Run page embeds the walkthrough video and the build ships its files", () => {
  const html = readFileSync(join(OUT, "run.html"), "utf8");
  assert.match(html, /<video[^>]+src="\/media\/run-walkthrough\.mp4"/);
  assert.ok(existsSync(join(OUT, "media", "run-walkthrough.mp4")));
  assert.ok(existsSync(join(OUT, "media", "run-walkthrough-poster.jpg")));
});

test("every page has the doc-set dropdown, with Skill / plugin first and selected on the skill pages", () => {
  assert.equal(SETS[0].id, "skill");
  assert.equal(SETS[0].home, "/");
  for (const p of pages) {
    const html = readFileSync(join(OUT, `${p.slug}.html`), "utf8");
    const opts = [...html.matchAll(/<option value="([^"]+)"( selected)?>([^<]+)<\/option>/g)];
    assert.deepEqual(opts.map((o) => o[1]), SETS.map((x) => x.home), p.slug);
    assert.equal(opts[0][3], "Skill / plugin", p.slug);
    const selected = opts.filter((o) => o[2]).map((o) => o[1]);
    assert.deepEqual(selected, [p.slug.startsWith("cli/") ? "/cli/overview" : "/"], p.slug);
  }
});

test("the default page (the site root) is the skill docs", () => {
  const html = readFileSync(join(OUT, "index.html"), "utf8");
  assert.match(html, /<option value="\/" selected>Skill \/ plugin<\/option>/);
  assert.ok(html.includes('href="/install"'));
});

test("each set's sidebar lists only its own pages", () => {
  const nav = (slug) => /<nav class="side"[^>]*>([\s\S]*?)<\/nav>/.exec(readFileSync(join(OUT, `${slug}.html`), "utf8"))[1];
  assert.ok(!nav("install").includes("/cli/"));
  assert.ok(nav("cli/manual").includes('href="/cli/overview"'));
  assert.ok(!nav("cli/manual").includes('href="/install"'));
  assert.equal([...nav("cli/manual").matchAll(/class="page"/g)].length, CLI_PAGES.length);
});

test("the CLI pages exist as HTML and Markdown, and the agent index lists both sets", () => {
  for (const c of CLI_PAGES) {
    assert.ok(existsSync(join(OUT, "cli", `${c.slug}.html`)), c.slug);
    assert.ok(existsSync(join(OUT, "cli", `${c.slug}.md`)), c.slug);
  }
  const idx = readFileSync(join(OUT, "llms.txt"), "utf8");
  assert.ok(idx.indexOf("skill / plugin (default)") < idx.indexOf("CLI (sentry-cex)"));
  assert.ok(idx.includes("/cli/manual.md"));
});

test("the CLI pages are in step with the repo docs", { skip: !existsSync(join(OUT, "..", "..", "README.md")) }, () => {
  for (const { page, text } of expected()) {
    assert.equal(readFileSync(join(OUT, "..", "content", "cli", `${page.slug}.md`), "utf8"), text,
      `content/cli/${page.slug}.md is out of date: run npm run sync-cli`);
  }
});

test("CLI docs links to other CLI docs stay on the site, and others go to GitHub", () => {
  const manual = cliPages.find((p) => p.slug === "cli/manual").body;
  assert.ok(!/\]\((?:\.\/)?[A-Z]+\.md/.test(manual), "a relative .md link is left");
  const overview = cliPages.find((p) => p.slug === "cli/overview").body;
  assert.match(overview, /\]\(\/cli\/manual/);
  assert.match(overview, /\]\(https:\/\/github\.com\/serglom21\/critical-experience-kit\/blob\/main\/GRAMMAR\.md/);
});

test("the CLI docs do not carry unreleased or internal product names", () => {
  for (const p of cliPages) {
    assert.ok(!/\bSeer\b/.test(p.body), p.slug);
    assert.ok(!/sign in with claude/i.test(p.body), p.slug);
  }
});
