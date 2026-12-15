# Run `ce` on your service

This kit reads your source, finds the business journeys in it, and writes a Sentry
instrumentation spec for **your** coding agent. It does **not** modify application code.

Whether an LLM reads your code depends on how you run discovery, and you choose:

- **Task mode** (`ce discover --explorer task`): your own coding agent, with the model
  your company already approved, reads the code. `ce` sends nothing anywhere.
- **Hosted proxy** (`CE_PROXY_TOKEN`): an LLM reads the code. The
  excerpts it chooses to read (usually tens of files) go through Sentry's proxy to
  OpenRouter and the model provider. The proxy does not store or log them.
- **Name-based** (`--explorer heuristic`): no model at all. JS/TS and Python only, and
  much less accurate.

Full docs, including what each mode sends: https://ce-docs.sentry.dev

## What leaves the machine

| Command | Reads | Writes | Network |
| --- | --- | --- | --- |
| `ce discover --explorer task` | your source (dependencies, build output, secrets skipped) | `ce-work/` only | none |
| `ce discover` with a proxy token | your source | `ce-work/` only | **code excerpts the model reads** go to the model provider via the proxy |
| `ce discover --explorer heuristic` | your source | `ce-work/` only | none |
| `ce discover --sentry`, `ce snapshot` | Sentry API | `ce-work/` | Sentry (needs `SENTRY_AUTH_TOKEN`) |
| `ce review` | `ce-work/journeys.yaml` | that YAML + `.reviewed` | localhost only |
| `ce report` | `ce-work/` | `ce-work/` plus tracked `.agents/journeys/` | none |
| `ce local` | drives *your* command | `ce-work/` | localhost collector only |

## Install

Python **3.9+**. In a virtual environment:

```bash
python3 -m venv ~/.venvs/ce && source ~/.venvs/ce/bin/activate
pip install git+https://github.com/serglom21/critical-experience-kit
cd /path/to/your-service
ce doctor
```

If `ce` is not found, the virtual environment is not active in this shell: run the
`source` line again.

## 1. Discover

```bash
# Your own agent reads the code (nothing leaves the machine):
ce discover --explorer task
#   give ce-work/discovery-task.md to your coding agent; it writes ce-work/discovery.json
ce discover --explorer ingest --discovery ce-work/discovery.json

# Or, with a proxy token from your SE:
export CE_PROXY_TOKEN=cep_...
ce discover
```

This writes `ce-work/` (gitignored). Read `ce-work/discovery-report.md` first: it says
which journeys were kept, which were dropped and why. Plain `ce discover` prints which
method it picked: the proxy when a token is set, otherwise name-based rules for JS/TS and
Python, otherwise task mode.

### Connect Sentry (optional)

If the service already sends data to Sentry, connect it so `ce` compares the journeys
with what Sentry received in the last 30 days, not only with the code.

With the Sentry MCP in your coding agent (no token needed). Connect it first:
Cursor > Settings > MCP, or `claude mcp add --transport http sentry https://mcp.sentry.dev/mcp`.

```bash
export SENTRY_ORG=your-org
export SENTRY_PROJECT=backend         # optional
ce discover                           # writes ce-work/SENTRY-MCP.md
```

Give `ce-work/SENTRY-MCP.md` to your agent. It reads span names and attributes through
the MCP, saves them to `ce-work/mcp-spans.json`, and runs the `ce snapshot … --merge-into`
command that adds them to `ce-work/`.

Or with an auth token, which needs no agent step but reads attributes only:
`export SENTRY_AUTH_TOKEN=sntryu_...` (User Settings > Personal Tokens, scope `org:read`)
before `ce discover`. Organization tokens (`sntrys_...`) only have `org:ci` and do not work.

With `SENTRY_ORG` set, `ce discover` uses Sentry without asking (`--no-sentry` skips it).
Requests to Sentry are read-only and the token is never written to disk. Full steps:
https://ce-docs.sentry.dev/discovery#connect-sentry

## 2. Review journeys

```bash
ce review            # local page (127.0.0.1)
ce review --agent    # or: review in your coding agent
```

The page lists the candidates. Set an impact level on up to 3; the rest are skipped:

| Level | Meaning |
| --- | --- |
| critical | needs an immediate response |
| important | fix within a day |
| normal | fix in the normal course of work |

Select a journey to see its steps and what the spec will require; untick a step to leave
it out. The page does not modify code.

`ce review --agent` writes `ce-work/REVIEW-TASK.md`. Give it to your coding agent
(`@ce-work/REVIEW-TASK.md` in Cursor). The agent lists the candidates, asks for your
selection and levels, confirms them with you, and saves them.

`ce` does not set impact levels, and `ce report` requires this step (`.reviewed`). If you
edited `ce-work/journeys.yaml` by hand:

```bash
ce review --stamp
```

## 3. Generate the spec

```bash
ce report
```

Writes working files under `ce-work/` (gap, profile, `*-SPEC.md`, `*-WHY.md`,
`EXPLORE.md`) and copies **only** `*-SPEC.md` to **`.agents/journeys/`**
(tracked). Also scaffolds, if missing:

- a short pointer in `AGENTS.md`
- `.cursor/rules/sentry-journeys.mdc`
- `.agents/skills/sentry-critical-experience/` (Warden skill)
- `warden.toml` with `failOn = "off"` (comments on the PR, does not block merge)

If a kept journey has no instrumentation at all yet, `ce report` skips it by default (those
start with a conversation, not a gap list). To write its spec from scratch anyway:
`ce report --include-absent`.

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
- Use only the Sentry APIs in §5. Never the APIs in §6. A requirement may also ask for a Sentry issue, structured log, or Application Metric — those are companions to a missing span attribute, not a replacement.
- Take requirements only from the spec, not from *-WHY.md or ce-work/.
- If a required span has no clear location in this repo, stop and ask. Do not guess.
- When done, list each §4 requirement with file:line where you implemented it.
```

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

The check no-ops unless `.agents/journeys/` exists — that is why `ce report`
copies the spec there.

## 6. After it lands

- Paste the queries in `ce-work/EXPLORE.md` (same as spec §7) into Trace Explorer.
  `ce` does not create dashboards.
- JS/TS: `ce grade --rubric ce-work/specs/<id>-RUBRIC.json --repo .`
- Any language: `ce local --resolved ce-work/resolved.json --drive '<cmd that exercises the journey>'`
- Re-run `ce snapshot` / `ce gap` later and `ce diff` against the baseline
  `ce-work/gap.json`. Regressions lead that report.

Span names and keys must match the spec literally — a typo produces no compiler
error and no data.
