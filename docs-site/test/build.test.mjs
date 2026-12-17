import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { build, parse, slugify } from "../build.mjs";

const OUT = join(dirname(fileURLToPath(import.meta.url)), "..", "dist");
const pages = build();

test("every page is built as HTML and as Markdown", () => {
  assert.equal(pages.length, 5);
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
  const all = readdirSync(OUT).filter((f) => /\.(html|md|txt)$/.test(f))
    .map((f) => readFileSync(join(OUT, f), "utf8")).join("\n");
  assert.ok(!/sk-or-v1-[A-Za-z0-9]{20,}/.test(all));
  assert.ok(!/cep_[A-Za-z0-9_-]{20,}/.test(all));
});

test("the docs describe the skill, not the retired ce CLI", () => {
  for (const p of pages) {
    assert.ok(!/\bce (discover|review|report|snapshot)\b/.test(p.body), p.slug);
    assert.ok(!p.body.includes("pip install"), p.slug);
    assert.ok(!p.body.includes("CE_PROXY_TOKEN"), p.slug);
  }
});

test("internal links point at pages that exist", () => {
  const slugs = new Set(pages.map((p) => (p.slug === "index" ? "" : p.slug)));
  for (const p of pages) {
    for (const [, target] of p.body.matchAll(/\]\(\/([a-z-]*)(?:#[a-z0-9-]+)?\)/g)) {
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
