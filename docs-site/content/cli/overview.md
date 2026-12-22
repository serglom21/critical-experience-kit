---
title: Overview
description: What sentry-cex does, install, the three commands, and how it relates to the skill.
order: 1
---

# sentry-cex

`sentry-cex` turns a service's source code into a **spec for better Sentry telemetry**: which
business journeys to instrument, which questions each one must answer, and exactly which spans,
attributes, logs and metrics will answer them. Your own coding agent then implements the spec.

It writes documents. It never writes application code, and it never changes your Sentry
configuration.

It is the command-line twin of the `sentry-instrument-journeys` skill in the Sentry plugin for
AI coding assistants. Both produce the same files in the same formats, so a team can start with
either. See [CLI or skill?](#cli-or-skill) below.

## What you get

Run from the root of a service, three commands produce these files in `.agents/journeys/`:

| File | For | What it is |
| --- | --- | --- |
| `<journey>-SPEC.md` | The coding agent | The numbered requirements, exact names, SDK reference, acceptance queries |
| `<journey>-BRIEF.md` | The people who asked | One page: the questions the journey will answer and where to look |
| `<journey>-DASHBOARD.json` | The team | A dashboard plan, one widget per question (created only by `sentry-cex dashboards push`, when you ask) |
| `<journey>-HANDOFF.md` | The coding agent | The prompt to paste: repo guidance wins, verify citations, stop and ask |
| `CONTEXT.md` | Everyone | Goals, signal decisions and owners. Yours once it exists; never overwritten |

Working files (candidates, gap analysis, the "why this matters" page) stay in `ce-work/`, which is
gitignored.

## Install

Python 3.9 or newer. The only required dependency is PyYAML.

```bash
pip install git+https://github.com/serglom21/critical-experience-kit
sentry-cex doctor        # shows what is installed and what each missing piece blocks
```

From a clone, for development: `pip install -e .`

## Five-minute path

From the root of the service:

```bash
sentry-cex discover      # find candidate journeys and scan existing instrumentation
sentry-cex review        # a local page: keep 1 to 3, set impact, say what you want to answer
sentry-cex report        # write the spec and its companion files to .agents/journeys/
```

Then give your agent `.agents/journeys/<journey>-HANDOFF.md`. It opens a branch and a pull
request; you review it like any other change.

`discover` and `report` read files and write files, nothing more. Nothing leaves the machine
unless you choose a hosted explorer or ask for a Sentry snapshot (see the manual).

## The three decisions only a person can make

The tool will not guess these. It asks, and it says "not set" until you answer:

1. **Which journeys matter, and how much** (`business_impact`: critical, important, normal).
   Traffic volume is never used as a proxy.
2. **What you want to be able to answer**, ranked. Starter questions: how many completed, failed
   or were rejected; why they fail; where runs stop; which step is slow; is it worse for some
   users; what failures cost; how many never finish; did a release make it worse. Every
   requirement in the spec says which question it answers, and anything nobody asked for is left
   out.
3. **Which signals you accept** beyond spans: errors, logs, metrics. Spans are the default.
   Errors and logs are proposed for failed runs; metrics only for a fact spans cannot answer.

## Documentation

- [`MANUAL.md`](/cli/manual): how to use it, step by step, with every file and field explained
- [`CUSTOMER.md`](/cli/customer): what is read, what is written and what leaves the machine
- [`ARCHITECTURE.md`](/cli/architecture): how it is built, for people changing it
- [`SIGNAL.md`](/cli/signals): how logs, metrics and errors are chosen
- [`gap/rules.md`](/cli/rules): the rule catalog the gap analysis applies
- [`GRAMMAR.md`](https://github.com/serglom21/critical-experience-kit/blob/main/GRAMMAR.md): the seven roles every journey has

## CLI or skill?

| | `sentry-cex` (this CLI) | `sentry-instrument-journeys` (skill) |
| --- | --- | --- |
| Runs where | A terminal, in CI, on a clone | Inside an AI coding assistant, with the repo and the Sentry MCP |
| Deterministic | Yes: same input, same spec | No: an agent reads and decides |
| Reads Sentry for a baseline | Yes, through the Sentry MCP after `sentry-cex login` (or a snapshot you provide) | Yes, through the MCP |
| Discovers journeys | Heuristics, or an LLM you choose | The agent reads the code |
| Questions, signals, brief, dashboard plan, handoff | Yes | Yes |
| Creates the dashboard | Yes, with `sentry-cex dashboards push`, after you confirm and with write access | Yes, when you ask and have write access |
| Checks that need reading the code (outcome on every exit path, linked pages, SDK defaults) | Lists them as checks to make | Makes them |
| Testable | Unit tests, runs offline | Needs an agent run |

They are meant to agree. If the two ever produce different specs for the same journey and
answers, that is a bug in one of them: please open an issue.

## Limits worth knowing

- The CLI reads names and structure. It cannot tell whether a path runs, how often, or whether an
  outcome is set on every exit path. The spec's section 9 lists what an agent must confirm in the
  code.
- A sample rate found in source is a hint (an environment variable or sampler can override it).
  When the rate is unknown the spec says "spans only for now" instead of claiming spans are
  enough.
- `<journey>-DASHBOARD.json` is a plan with `status: "planned"`. `sentry-cex dashboards push`
  creates it through the Sentry MCP (write access to dashboards needed) and records the URL. It
  creates only, never updates or deletes, and leaves a same-titled dashboard alone.
- Python SDK 3.x removed `start_transaction`; the Python guidance in the spec and one end-to-end
  test (`test_cli.TestLocal.test_end_to_end_against_a_python_service`) still assume the 2.x API.

## Development

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -e .
for d in intake gap registry_gen eval eval/runtime spec; do
  (cd $d && python3 -m unittest discover -s . -p 'test_*.py'); done
python3 -m unittest test_pipeline test_cli test_py39_compat
```

Read [`AGENTS.md`](https://github.com/serglom21/critical-experience-kit/blob/main/AGENTS.md) before changing anything: it lists the invariants that look
arbitrary from inside one file.
