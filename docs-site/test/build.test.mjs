import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { build, parse, slugify } from "../build.mjs";

const OUT = join(dirname(fileURLToPath(import.meta.url)), "..", "dist");
const pages = build();

test("every page is built as HTML and as Markdown", () => {
  assert.equal(pages.length, 4);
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

test("front matter and slugs", () => {
  const { meta, body } = parse("---\ntitle: A: B\norder: 2\n---\n# Hi\n");
  assert.equal(meta.title, "A: B");
  assert.equal(body, "# Hi\n");
  assert.equal(slugify("How the <code>LLM</code> explorer works"), "how-the-llm-explorer-works");
});
