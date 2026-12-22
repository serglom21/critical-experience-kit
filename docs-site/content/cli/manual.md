---
title: Manual
description: Workflow, questions, signals, files, journeys.yaml, Sentry login and dashboards, re-running, troubleshooting, command reference.
order: 2
---

# sentry-cex manual

How to use `sentry-cex` to get a service's important journeys instrumented, from first run to
the pull request.

Contents: [1. What it does](#1-what-it-does) · [2. Before you start](#2-before-you-start) ·
[3. The workflow](#3-the-workflow) · [4. Questions](#4-questions) · [5. Signals](#5-signals) ·
[6. The files](#6-the-files) · [7. journeys.yaml reference](#7-journeysyaml-reference) ·
[8. Using Sentry data](#8-using-sentry-data) · [9. Re-running safely](#9-re-running-safely) ·
[10. Working as an SE](#10-working-as-an-se) · [11. Troubleshooting](#11-troubleshooting) ·
[12. Command reference](#12-command-reference)

## 1. What it does

A **journey** is a sequence of steps a person or system goes through to get something done:
checking out, signing up, importing a file, approving a refund. Sentry's automatic
instrumentation sees requests and errors, not journeys, so questions like "where do sign-ups stop?"
or "what did failed checkouts cost?" cannot be answered from it.

`sentry-cex` reads your code, proposes the journeys, asks you what you want to be able to answer,
and writes a **spec**: the exact spans, attributes and (when justified) errors, logs and metrics
that will answer those questions. Your coding agent implements the spec. You review the pull
request.

It does not write application code, change Sentry settings, create alerts, or rank
journeys by traffic. Traffic is misleading: health checks dominate volume while refunds are rare
and expensive.

## 2. Before you start

- Python 3.9+ and `pip install git+https://github.com/serglom21/critical-experience-kit`.
- Run `sentry-cex doctor`. Warnings name the command each missing piece affects. The default path
  (`discover`, `review`, `report`) needs only Python and PyYAML.
- A checkout of the service. The tool reads source files and skips `node_modules`, build output,
  `.env`-style secret files and test files.
- Someone who can say which journeys matter and what the team wants to know. That is not
  something code can tell.

Nothing leaves your machine on the default path. A hosted explorer (section 3.1) and a Sentry
snapshot (section 8) are opt-in.

## 3. The workflow

Run everything from the **root of the service**. Working files go to `ce-work/` (gitignored).

### 3.1 Discover

```bash
sentry-cex discover
```

Finds candidate journeys and scans for existing Sentry instrumentation. How journeys are found:

| `--explorer` | What happens | Leaves the machine? |
| --- | --- | --- |
| `auto` (default) | `openrouter` if a token is set, otherwise `heuristic` for JS, TS and Python, otherwise `task` | Only if it picks `openrouter` |
| `heuristic` | Name-based rules over directories and functions (JS, TS, Python) | No |
| `task` | Writes a task file for **your own** agent or model to read the repo, any language | No |
| `ingest` | Validates the `discovery.json` your agent wrote (`--discovery PATH`) | No |
| `openrouter` | An LLM explores, through the hosted proxy (`CE_PROXY_TOKEN`) or OpenRouter (`OPENROUTER_API_KEY`) | Yes, repo excerpts |

Whatever finds the journeys, a validator checks every claim: cited files must exist, symbols must
be in them, and a journey with fewer than two grounded steps is dropped. Confidence is computed,
never copied from a model.

The scan records, as hints: the Sentry SDKs present, span names and attributes already in code,
the trace sample rate if source states one literal value, and the loggers, metric names and
`captureException` calls that already exist (so the spec reuses them instead of adding a second).

Output: `ce-work/journeys.yaml`, `ce-work/observed.json`, `ce-work/resolved.json`.

### 3.2 Review

```bash
sentry-cex review            # opens a local page
sentry-cex review --agent    # or: writes a task for your own agent, which asks you in chat
```

This is where you decide. For each candidate:

1. **Keep or drop.** Keep up to three. Drop what is noise.
2. **Set impact**: `critical` (needs an immediate response), `important` (fix within a day) or
   `normal`. The tool will not suggest one.
3. **Edit the outcome values** if the proposed ones are wrong, and say which count as success.
4. **Rank your questions** (section 4). One per line, most important first. Starter ids (`Q1` to
   `Q8`) or your own words.
5. **Leave out signals** you do not want: `errors`, `logs` or `metrics`.

Scripted or reviewed by hand:

```bash
sentry-cex review --apply decisions.json   # no browser; for scripts and tests
sentry-cex review --stamp                  # after editing ce-work/journeys.yaml by hand
```

`decisions.json`:

```json
{
  "reviewed_via": "script",
  "journeys": [
    {"id": "checkout", "keep": true, "business_impact": "critical",
     "questions": ["Q1", "Q2", "Q6", "Which warehouse is slowest?"],
     "declined_signals": ["metrics"],
     "owner": "payments", "sandbox": "the staging Stripe test account"},
    {"id": "settings", "keep": false}
  ]
}
```

A kept journey without `business_impact` is refused. Fields you leave out stay unset; nothing is
filled in for you.

### 3.3 Report

```bash
sentry-cex report
```

Runs the gap analysis, the instrumentation profile and the spec generator, then publishes the
files an agent needs to `.agents/journeys/` (tracked). It also scaffolds, if absent, a pointer in
`AGENTS.md`, a Cursor rule, `warden.toml` (advisory) and the Warden skill. Add
`--include-absent` to write specs for journeys with no instrumentation at all (on by default when
the scan finds no SDK).

Read `ce-work/gap.md` for the score and the findings, and `ce-work/specs/<journey>-WHY.md` for the
one-page rationale to show a team. **WHY.md is never published**: an agent must not implement
from it.

### 3.4 Hand off to your agent

Give the agent `.agents/journeys/<journey>-HANDOFF.md`. It tells the agent to read the spec, follow
the repository's own guidance where that conflicts with how to do the work, confirm that every cited
file and line still exists, stop and ask on anything marked `NEEDS CLARIFICATION`, verify only in
the sandbox you named (`NO SANDBOX NAMED` makes it stop), and finish with a branch and a pull
request, never a merge.

The agent's repository guidance (`AGENTS.md`, `CLAUDE.md`) outranks the spec's defaults on how to
write the code. What the spec requires stays the spec's call; a conflict there is reported, not
settled by the agent.

### 3.5 After the pull request

- Do the checks in spec section 7 once the change is deployed: one query per question.
- Create the dashboard from `<journey>-DASHBOARD.json` if you want one (section 6).
- Re-run `sentry-cex discover` and `report` on the merged code. Re-grading the same journey shows
  what landed and surfaces regressions first:

```bash
sentry-cex diff --baseline before-gap.json --current after-gap.json
sentry-cex grade --rubric ce-work/specs/<journey>-RUBRIC.json --repo .
```

- Keep Warden installed so later pull requests stay instrumented (`npm install -g @sentry/warden`;
  CI needs a model provider key, no Sentry token).

## 4. Questions

A journey is instrumented so that someone can answer questions about it. The spec only asks for
what a question needs: **no question, no requirement**. The exceptions are the start and end
spans, the outcome, the safety rules and the provenance attribute.

| Id | Question | What it needs |
| --- | --- | --- |
| Q1 | How many runs completed, failed or were rejected, per day? | Outcome on the terminal span |
| Q2 | Why did they fail? | A coded failure reason; errors for failed runs |
| Q3 | Where do runs stop? | A span per step and the run id across requests |
| Q4 | Which step is slow? | Step spans (timing comes with them) |
| Q5 | Is it worse for some users? | A segment attribute (plan, platform, region, method) |
| Q6 | What did failures cost? | A numeric value attribute |
| Q7 | How many never finish? | The run id on first and last steps; runs sampled together |
| Q8 | Did a release make it worse? | The release set on every event |

Your own questions are numbered from Q9. Because a custom question has no declared needs, it is
credited with every step and attribute requirement rather than risk dropping one it needs; say
what it needs in the spec's open questions.

If you record no questions, the spec assumes Q1 to Q4 (plus Q5 and Q6 when a segment or value
attribute exists), says so in its header, and adds a `NEEDS CLARIFICATION` to confirm them.

A question the chosen signals cannot answer is said plainly in the brief ("Not covered"): for
example Q1 with no outcome attribute, or exact counts at a low sample rate with metrics declined.

## 5. Signals

Spans carry steps and timing; they are the default. Beyond spans, one signal per fact, each tied
to a question:

| Signal | When it is proposed | Never |
| --- | --- | --- |
| Error (`captureException`) | A failed run, so Issues groups it by coded reason (Q2) | For a rejected run: that is the product working |
| Log | Failed runs always; rejected runs only if you set `log_rejected` | Every happy-path run |
| Metric | A fact spans cannot answer: exact counts when spans are sampled or the journey crosses surfaces, a value distribution for failure cost when sampled or `critical`, duration only for a single-surface sampled journey. At most three, named `<journey>.runs`, `.value`, `.duration` | An id as an attribute; a second counter for an outcome the code already counts |

Rules that apply throughout:

- **Spans are enough** is said, with the reason, only when it is true: one process, a known 100%
  sample rate, and the outcome and failure reason on the span. If the sample rate is unknown the
  spec says "spans only for now" and to revisit.
- **Declined signals** are respected and recorded in the spec header.
- **Existing loggers and counters are reused by name**, found by the scan.
- **Logs and metrics spend quota and touch privacy**, so `CONTEXT.md` records them as proposals
  "not decided; needs a name and a date". A person confirms them there.
- Outcome is a string enum, never a boolean (Sentry shows booleans as the strings `'true'` and
  `'false'`). Numbers are numbers, never strings.

[`SIGNAL.md`](/cli/signals) has the full policy.

## 6. The files

In `.agents/journeys/` (tracked, for your agent and your team):

**`<journey>-SPEC.md`**: sections 0 to 10.

| Section | Holds |
| --- | --- |
| Header | Journey, coverage score, SDK, Impact, Questions, Signals, Sampling, Owner |
| 0 | Rules for the implementing agent |
| 1 | Why this journey, including where it goes dark |
| 2 | Span contract: each span and whether it is present |
| 3 / 3b | Attribute contract; the errors, logs and metrics chosen and the question each serves |
| 4 | Numbered requirements, each tagged `(answers Qn)` |
| 5 / 6 | SDK reference for the languages found; APIs not to use |
| 7 | Acceptance: one query per question, then structural checks |
| 8 | Out of scope, including requirements left out because no question needs them |
| 9 | Open questions, and the checks to make in the code |
| 10 | Dashboard, saved queries and monitor proposal |

**`<journey>-BRIEF.md`**: for the people who asked the questions: the questions, where to look and
which query, and what is not covered. The "Today" section says this tool does not measure a
baseline; record numbers by hand or use the skill.

**`<journey>-DASHBOARD.json`**: a plan in the format the Sentry MCP `create_dashboard` accepts,
one widget per question you asked. `status` is `planned`; `projectSlugs` and `environments` are
empty and listed under `unresolved`, never guessed. To create it, pass the `dashboard` object to
`create_dashboard` (or the dashboards API) with your organization slug, then set `status` to
`created` and fill in `dashboard_url`. Re-running `report` will not overwrite a file whose status
is not `planned`.

**`<journey>-HANDOFF.md`**: the prompt for your coding agent (section 3.4).

**`CONTEXT.md`**: goals, signal decisions, conventions, owners and the journey table. Written once; if it exists it is left alone, because what a person wrote outranks what a tool
inferred.

In `ce-work/` (gitignored): `journeys.yaml` (your decisions), `observed.json` (the scan),
`resolved.json`, `gap.json` and `gap.md`, `profile.md`, `specs/` (including `*-WHY.md` and
`*-RUBRIC.json`), `EXPLORE.md` (copy-paste Trace Explorer queries).

## 7. journeys.yaml reference

`ce-work/journeys.yaml` is the record of your decisions. Edit it by hand if you prefer, then run
`sentry-cex review --stamp`.

| Field | Meaning |
| --- | --- |
| `id`, `name` | Journey identifier (lowercase letters, digits and underscores) and display name |
| `business_impact` | `critical`, `important` or `normal`. Human-assigned only |
| `excluded`, `excluded_reason` | Dropped, and why |
| `steps` | Ordered steps: `id`, optional `span_name`, `surface`, `impact`, `evidence` |
| `correlation_key` | `attribute` and `persists_across` (surfaces that carry the run id) |
| `outcome` | `attribute`, `values`, `success_values`, `default_value` |
| `magnitude` | The value at stake: `attribute`, `type`, `unit` |
| `actor_segment` | Attributes that slice users: `attribute` |
| `questions` | Ranked list: starter ids or your own text; `{id, dimension}` to name the segment for Q5 |
| `signals` | `declined: [errors, logs, metrics]`, `log_rejected: true` |
| `existing_signals` | Loggers and metrics already in the code (the scan fills this in; you may too) |
| `owner` | Team that owns the code, for monitor routing |
| `sandbox` | Where an agent may verify without real effects. Unset: the handoff says `NO SANDBOX NAMED` and the agent stops |
| `needs_clarification` | Open questions carried into spec section 9 |

## 8. Using Sentry data

Optional. Without it the spec is built from source alone, and the gap analysis cannot tell
"missing" from "sampled out".

```bash
sentry-cex login                           # once: sign in to the Sentry MCP in your browser
sentry-cex whoami                          # which Sentry user you are signed in as
sentry-cex snapshot --org acme --project web --merge-into ce-work/observed.json
sentry-cex dashboards push --org acme --project web --env production    # create the planned dashboards
sentry-cex local --resolved ce-work/resolved.json --drive 'npm run e2e'   # real telemetry, no account
```

- `login` uses the Sentry MCP's own sign-in (OAuth with PKCE) and saves the login in your user
  config directory with mode 0600 (`~/.config/sentry-cex/auth.json`, or `SENTRY_CEX_CONFIG_DIR`).
  It is never written into a repo or `ce-work/`. `logout` removes it. For CI, set
  `SENTRY_CEX_MCP_TOKEN` to an access token your Sentry MCP accepts; it is used for the run and not saved.
- `snapshot` reads span names, span ops and attributes through the MCP (`search_traces`,
  `search_attributes`), one search per journey term. `discover` does the same when you are signed in.
  Everything is read-only. With `--from-mcp`, it reads results your own agent saved and needs no
  login. Set `--traces-sample-rate` to record the rate; below 5% every finding is marked low confidence.
- `dashboards push` creates each `.agents/journeys/<id>-DASHBOARD.json` with the MCP's
  `create_dashboard`. It shows what it will create and asks first (`--yes` to skip, `--dry-run` to
  only show). It needs the scope you name (`--project`, and `--env` or `--all-environments`), and
  never guesses it. A dashboard with the same title is left alone, so a retry cannot make a
  second one. On success the file records `status: created` and the URL, and CONTEXT.md gets the link.
  Creating needs write access to dashboards. It does not update or delete existing dashboards.
- `local` starts a local envelope collector, exports a DSN to your command, and grades what
  arrives. It needs no Sentry account. `--drive` must really exercise the journey: a path never
  driven looks the same as a path never instrumented.

## 9. Re-running safely

| Command | Overwrites |
| --- | --- |
| `discover` | `ce-work/` candidates and scan |
| `review` | Your decisions in `ce-work/journeys.yaml` |
| `report` | `ce-work/` outputs; in `.agents/journeys/`: `SPEC`, `BRIEF`, `HANDOFF` and a `planned` `DASHBOARD.json` |
| `report` never overwrites | `CONTEXT.md` if it exists; a `DASHBOARD.json` whose status is `created` or `drifted`; your `AGENTS.md` beyond one marked block added once; an existing Cursor rule |

Specs for journeys you dropped stay in `.agents/journeys/` until you delete them; `report` warns
and names them, because agents and Warden still read them.

## 10. Working as an SE

No clone needed on your side: the customer runs `discover`, `review` and `report` and sends you
`ce-work/gap.md` plus the files in `.agents/journeys/` (see `CUSTOMER.md` for exactly what is read
and written). With a clone, point stages anywhere:

```bash
sentry-cex scan --repo ~/code/their-service --out observed.json
sentry-cex gap --resolved resolved.json --observed observed.json --include-unready --out-md gap.md
sentry-cex spec --resolved resolved.json --gap gap.json --observed observed.json --out-dir specs --rubric
```

Keep customer names, volumes and org identifiers out of anything shared beyond the engagement.
Never promise a result: the only measure is the before and after comparison on the customer's own
data.

## 11. Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `report` refuses to run | No kept journey with an impact. Run `sentry-cex review` |
| `nothing to generate` | Every kept journey is uninstrumented; add `--include-absent` |
| `skip <id>: no actionable gap` | Every rule already passes; there is nothing to ask for |
| Spec says "starter set assumed" | No questions recorded. Run `review` and answer them |
| Header says "spans only for now" | The sample rate is not known. Run `snapshot` or `local`, or set `traces_sample_rate` in `observed.json` |
| `local` captured no spans | Tracing off, or `--drive` did not exercise the journey. On the Python 2.x SDK, a bare `start_span` with no active transaction is dropped silently: start the root with `start_transaction` |
| Requirement missing that you expected | Left out because none of your questions needs it. The spec's section 8 lists it; add the question and re-run |
| The brief's query does not match the data | Check the span and attribute names in spec sections 2 and 3: they are a contract, and a misspelling returns no rows and no error |

## 12. Command reference

Everyday: `doctor`, `discover`, `review`, `report`. Each stage also runs on its own;
`sentry-cex <stage> --help` lists its options.

| Command | Does |
| --- | --- |
| `doctor` | Reports what is installed and what each gap blocks (`--json` for scripts) |
| `init` | Scaffolds `ce-work/` for hand-authored journeys |
| `discover` | Proposes journeys and scans the source |
| `review` | Keep or drop, impact, questions, signals (page, `--agent`, `--apply`, `--stamp`) |
| `report` | Gap, profile, spec, companion files, publish |
| `propose`, `explore`, `signals` | Discovery stages on their own |
| `intake` | Merges candidates into a ranked worklist (`resolved.json`) |
| `scan`, `local`, `snapshot` | Produce `observed.json` from source, a local run or a Sentry org (via the MCP) |
| `login`, `logout`, `whoami` | Sign in to, out of, and check the Sentry MCP login |
| `dashboards push` | Create the planned dashboards in Sentry through the MCP |
| `gap`, `profile`, `spec`, `diff` | Analysis, classification, spec generation, before and after |
| `publish` | Copies the contract to `.agents/journeys/` |
| `registry`, `validate-registry` | OpenTelemetry semantic-convention registry output |
| `grade`, `eval`, `runtime` | Verify that a spec produces the right instrumentation |

Environment variables: `SENTRY_ORG`, `SENTRY_PROJECT`, `SENTRY_MCP_URL` (default
`https://mcp.sentry.dev/mcp`; set it for a self-hosted server), `SENTRY_CEX_MCP_TOKEN` (CI),
`SENTRY_CEX_CONFIG_DIR`, `CE_PROXY_TOKEN`, `CE_PROXY_URL`, `OPENROUTER_API_KEY`, `CE_EXPLORER_MODEL`
(discovery). The `CE_` prefix and the `ce-work/` directory keep their names so existing installs
and the skill keep working.
