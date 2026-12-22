---
title: Run it on your service
description: What each sentry-cex command reads, writes and sends, and the steps to run it on a service.
order: 3
---

# Run `sentry-cex` on your service

This kit reads your source, finds the business journeys in it, and writes a Sentry
instrumentation spec for **your** coding agent. It does **not** modify application code.

Whether an LLM reads your code depends on how you run discovery, and you choose:

- **Task mode** (`sentry-cex discover --explorer task`): your own coding agent, with the model
  your company already approved, reads the code. `sentry-cex` sends nothing anywhere.
- **Hosted proxy** (`CE_PROXY_TOKEN`): an LLM reads the code. The
  excerpts it chooses to read (usually tens of files) go through Sentry's proxy to
  OpenRouter and the model provider. The proxy does not store or log them.
- **Name-based** (`--explorer heuristic`): no model at all. JS/TS and Python only, and
  much less accurate.

Full docs, including what each mode sends: https://ce-docs.sentry.dev

## What leaves the machine

| Command | Reads | Writes | Network |
| --- | --- | --- | --- |
| `sentry-cex discover --explorer task` | your source (dependencies, build output, secrets skipped) | `ce-work/` only | none |
| `sentry-cex discover` with a proxy token | your source | `ce-work/` only | **code excerpts the model reads** go to the model provider via the proxy |
| `sentry-cex discover --explorer heuristic` | your source | `ce-work/` only | none |
| `sentry-cex discover --sentry`, `sentry-cex snapshot` | Sentry, through the Sentry MCP (read-only) | `ce-work/` | Sentry MCP (needs `sentry-cex login`) |
| `sentry-cex dashboards push` | your `.agents/journeys/*-DASHBOARD.json` | those files, and a dashboard in Sentry once you say yes | Sentry MCP (write access to dashboards) |
| `sentry-cex review` | `ce-work/journeys.yaml` | that YAML + `.reviewed` | localhost only |
| `sentry-cex report` | `ce-work/` | `ce-work/` plus tracked `.agents/journeys/` | none |
| `sentry-cex local` | drives *your* command | `ce-work/` | localhost collector only |

## Install

Python **3.9+**. In a virtual environment:

```bash
python3 -m venv ~/.venvs/ce && source ~/.venvs/ce/bin/activate
pip install git+https://github.com/serglom21/critical-experience-kit
cd /path/to/your-service
sentry-cex doctor
```

If `sentry-cex` is not found, the virtual environment is not active in this shell: run the
`source` line again.

## 1. Discover

```bash
# Your own agent reads the code (nothing leaves the machine):
sentry-cex discover --explorer task
#   give ce-work/discovery-task.md to your coding agent; it writes ce-work/discovery.json
sentry-cex discover --explorer ingest --discovery ce-work/discovery.json

# Or, with a proxy token from your SE:
export CE_PROXY_TOKEN=cep_...
sentry-cex discover
```

This writes `ce-work/` (gitignored). Read `ce-work/discovery-report.md` first: it says
which journeys were kept, which were dropped and why. Plain `sentry-cex discover` prints which
method it picked: the proxy when a token is set, otherwise name-based rules for JS/TS and
Python, otherwise task mode.

### Connect Sentry (optional)

If the service already sends data to Sentry, connect it so `sentry-cex` compares the journeys
with what Sentry received in the last 30 days, not only with the code.

With the Sentry MCP in your coding agent (no token needed). Connect it first:
Cursor > Settings > MCP, or `claude mcp add --transport http sentry https://mcp.sentry.dev/mcp`.

```bash
export SENTRY_ORG=your-org
export SENTRY_PROJECT=backend         # optional
sentry-cex discover                           # writes ce-work/SENTRY-MCP.md
```

Sign in once: `sentry-cex login` opens your browser and keeps the login in your user config
directory (never in the repo). Then `sentry-cex discover` reads span names and attributes through
the Sentry MCP. No token to create or paste.

No login, or your policy keeps the CLI off Sentry? Give `ce-work/SENTRY-MCP.md` to your coding
agent. It reads the same data through its own MCP connection, saves it to `ce-work/mcp-spans.json`,
and runs the `sentry-cex snapshot ... --merge-into` command that adds it here.

With `SENTRY_ORG` set, `sentry-cex discover` uses Sentry without asking (`--no-sentry` skips it).
Reads are read-only. `sentry-cex logout` forgets the login. Full steps:
https://ce-docs.sentry.dev/discovery#connect-sentry

## 2. Review journeys

```bash
sentry-cex review            # local page (127.0.0.1)
sentry-cex review --agent    # or: review in your coding agent
```

The page lists the candidates. Set an impact level on up to 3; the rest are skipped:

| Level | Meaning |
| --- | --- |
| critical | needs an immediate response |
| important | fix within a day |
| normal | fix in the normal course of work |

Select a journey to see its steps and what the spec will require; untick a step to leave
it out. For each journey you keep, say what you want to be able to answer (ranked, one per line,
starter ids Q1 to Q8 or your own words) and which signals you do not want. See `MANUAL.md` §4.
The page does not modify code.

`sentry-cex review --agent` writes `ce-work/REVIEW-TASK.md`. Give it to your coding agent
(`@ce-work/REVIEW-TASK.md` in Cursor). The agent lists the candidates, asks for your
selection and levels, confirms them with you, and saves them.

`sentry-cex` does not set impact levels, and `sentry-cex report` requires this step (`.reviewed`). If you
edited `ce-work/journeys.yaml` by hand:

```bash
sentry-cex review --stamp
```

## 3. Generate the spec

```bash
sentry-cex report
```

Writes working files under `ce-work/` (gap, profile, `*-SPEC.md`, `*-WHY.md`,
`EXPLORE.md`) and copies the contract to **`.agents/journeys/`** (tracked):
`*-SPEC.md`, `*-BRIEF.md`, `*-HANDOFF.md`, `*-DASHBOARD.json` (a plan; nothing is created in
Sentry) and, if absent, `CONTEXT.md`. `*-WHY.md` is never copied. Also scaffolds, if missing:

- a short pointer in `AGENTS.md`
- `.cursor/rules/sentry-journeys.mdc`
- `.agents/skills/sentry-critical-experience/` (Warden skill)
- `warden.toml` with `failOn = "off"` (comments on the PR, does not block merge)

If a kept journey has no instrumentation at all yet, `sentry-cex report` skips it by default (those
start with a conversation, not a gap list). To write its spec from scratch anyway:
`sentry-cex report --include-absent`.

Do not implement from `*-WHY.md`. Do not commit `ce-work/`.

## 4. Point your coding agent at the spec

Do this **in this service repo**, in a new branch. One journey per session.

**Cursor**

1. `File → Open Folder` on this service.
2. New chat. `@.agents/journeys/checkout-SPEC.md` (use the real filename).
3. Prompt:

```
Implement the Sentry instrumentation spec in @.agents/journeys/checkout-SPEC.md
against this repository.

Rules:
- Read the whole spec first. Implement only the numbered requirements in §4.
- Do not touch spans or attributes the spec marks as present.
- Use exactly the span names and attribute keys in the spec. Do not invent names.
- Use only the Sentry APIs in §5. Never the APIs in §6. A requirement may also ask for a Sentry issue, structured log, or Application Metric, each tied to a question you asked. They do not replace the span attribute.
- Do not read or implement from *-WHY.md or ce-work/.
- If a required span has no clear location in this repo, stop and ask. Do not guess.
- When done, list each §4 requirement with file:line where you implemented it.
```

Or paste `.agents/journeys/checkout-HANDOFF.md` instead: it carries these rules, tells the
agent to follow the repository's own guidance where it conflicts with how to do the work, to
verify each cited file and line, and to stop on anything marked `NEEDS CLARIFICATION`.

**Claude Code / Codex / other CLI agents**

```bash
claude -p "Implement .agents/journeys/checkout-SPEC.md against this repo. Only §4. Exact names. APIs from §5 only. Stop and ask if a span has no clear location."
```

**What not to do**

- Do not point the agent at `ce-work/` or `*-WHY.md`.
- Do not ask it to “add Sentry tracing” in general — that ignores the contract.
- Do not implement more than one journey in the same session.
- The change you merge is the **instrumentation**, opened as a PR the way you
  already ship code. The spec in `.agents/journeys/` is the sidecar Warden reads.

## 5. Warden on the implementation PR

Once, in this repo:

```bash
npm install -g @sentry/warden
# warden.toml is already scaffolded; the skill is vendored under .agents/skills/
```

CI needs a model provider key (`WARDEN_ANTHROPIC_API_KEY` or
`WARDEN_OPENAI_API_KEY`). No Sentry token. `failOn = "off"` means findings are
comments, not a red X. Flip to `"high"` after the first green PR if you want it
to gate.

The check no-ops unless `.agents/journeys/` exists — that is why `sentry-cex report`
copies the spec there.

## 6. After it lands

- Paste the queries in `ce-work/EXPLORE.md` (same as spec §7) into Trace Explorer.
  `sentry-cex` does not create dashboards.
- JS/TS: `sentry-cex grade --rubric ce-work/specs/<id>-RUBRIC.json --repo .`
- Any language: `sentry-cex local --resolved ce-work/resolved.json --drive '<cmd that exercises the journey>'`
- Re-run `sentry-cex snapshot` / `sentry-cex gap` later and `sentry-cex diff` against the baseline
  `ce-work/gap.json`. Regressions lead that report.

Span names and keys must match the spec literally — a typo produces no compiler
error and no data.
