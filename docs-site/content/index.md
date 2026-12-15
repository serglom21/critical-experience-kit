---
title: Get started
description: What ce does and the steps from installing it to a reviewed instrumentation pull request.
order: 1
---

# Critical Experience kit (`ce`)

`ce` helps instrument a service's business journeys in Sentry, such as checkout, sign-up or creating a project. It finds the journeys in the code, checks what Sentry is missing for each one, and writes a spec that a coding agent implements.

`ce` produces documents, not application code. The coding agent writes the code, and a Warden check compares the pull request against the spec.

| Step | Command | Result |
|---|---|---|
| 1. Install | `pip install git+…` | `ce` on your path |
| 2. Find journeys | `ce discover` | Candidate journeys |
| 3. Choose journeys | `ce review` | Up to 3 journeys, each with an impact level |
| 4. Write specs | `ce report` | `.agents/journeys/<id>-SPEC.md` |
| 5. Implement | Coding agent | An instrumentation pull request |
| 6. Check | Warden, in CI | PR comments where code differs from the spec |

## 1. Install

Python 3.9 or later, in a virtual environment:

```bash
python3 -m venv ~/.venvs/ce && source ~/.venvs/ce/bin/activate
pip install git+https://github.com/serglom21/critical-experience-kit
cd /path/to/your-service
ce doctor          # lists what is installed and what is missing
```

To update, run the same `pip install` with `--upgrade`. If `ce` is not found, activate the virtual environment again in the new shell.

## 2. Find journeys

Run from the service root. Working files go to `ce-work/`; add it to `.gitignore`.

```bash
export CE_PROXY_TOKEN=cep_...            # from your SE
export SENTRY_ORG=your-org               # optional: compare with what Sentry received
ce discover
```

With a proxy token set, an LLM reads the code through the hosted proxy, and each file and line it cites is checked. This works in any language, takes 2–15 minutes, and usually costs under $1 in model usage. The first line of output shows which method `ce` used.

If the service already sends data to Sentry, set `SENTRY_ORG`. `ce discover` then writes `ce-work/SENTRY-MCP.md`, a short task for your coding agent: with the Sentry MCP connected, the agent reads what Sentry received and adds it to `ce-work/`. A Sentry auth token works too, without the agent step. See [Connect Sentry](/discovery#connect-sentry). Without `SENTRY_ORG`, `ce discover` asks on a terminal; answer `n`, or pass `--no-sentry`, for a service with no Sentry data yet.

If only the customer's own model may read the code, run `ce discover --explorer task`. It writes instructions for their coding agent, and `ce` checks the result. Nothing is sent by `ce` in this mode. See [Discovery](/discovery) for details.

## 3. Choose journeys

```bash
ce review
```

This opens a local page listing the candidates. Set an impact level on up to 3; the rest are skipped.

| Level | Meaning |
|---|---|
| Critical | Needs an immediate response |
| Important | Fix within a day |
| Normal | Fix in the normal course of work |

Select a journey to see its steps and what the spec will require. Untick a step to leave it out. With a row focused, `s`, `n`, `i` and `c` set the level.

To review in a coding agent instead, run `ce review --agent`. It writes `ce-work/REVIEW-TASK.md`; give it to the agent (for example `@ce-work/REVIEW-TASK.md` in Cursor). The agent lists the candidates, asks for your selection, and saves it.

`ce` does not set impact levels itself, and `ce report` requires this step. If you edited `ce-work/journeys.yaml` by hand, run `ce review --stamp`.

## 4. Write specs

```bash
ce report
```

This writes one spec per selected journey to `.agents/journeys/<id>-SPEC.md`; commit those. It also adds, if missing, a pointer in `AGENTS.md`, a Cursor rule, the Warden skill and `warden.toml`. Everything else stays in `ce-work/`, which is not committed.

Journeys with no instrumentation are skipped by default. To write specs for them, run `ce report --include-absent`.

Each spec lists the spans and attributes to add, the Sentry APIs to use, and how to verify the result. See [Reference](/reference#the-spec) for its sections.

## 5. Implement with a coding agent

Implement one journey per session, in a new branch. In Cursor, open a chat in the repo and paste:

```
Implement the Sentry instrumentation spec in @.agents/journeys/<id>-SPEC.md
against this repository.

Rules:
- Read the whole spec first. Implement only the numbered requirements in §4.
- Do not touch spans or attributes the spec marks as present.
- Use exactly the span names and attribute keys in the spec. Do not invent names.
- Use only the Sentry APIs in §5. Never the APIs in §6.
- Take requirements only from the spec, not from *-WHY.md or ce-work/.
- If a required span has no clear location in this repo, stop and ask. Do not guess.
- When done, list each §4 requirement with file:line where you implemented it.
```

With Claude Code or another CLI agent:

```bash
claude -p "Implement .agents/journeys/<id>-SPEC.md against this repo. Only §4. Exact names. APIs from §5 only. Stop and ask if a span has no clear location."
```

Span names and attribute keys must match the spec exactly; a typo produces no error and no data.

§5 covers JavaScript/TypeScript, Python and Go, and includes SDK setup when no Sentry SDK is installed. For other languages, the agent maps the spans and attributes to that language's Sentry SDK.

## 6. Check the pull request

In CI:

```bash
npm install -g @sentry/warden
```

Warden needs a model provider key (`WARDEN_ANTHROPIC_API_KEY` or `WARDEN_OPENAI_API_KEY`) and reads the spec from `.agents/journeys/`. It starts with `failOn = "off"`, so findings are PR comments. Set it to `"high"` to block merges.

After release, run the queries from spec §7 in Trace Explorer to confirm the data. To check a local run first: `ce local --resolved ce-work/resolved.json --drive '<command that exercises the journey>'`.

## Design principles

1. `ce` writes specs, not application code.
2. A spec only asks for what is missing; what already works is checked for regressions.
3. Journeys are not ranked by traffic volume.
4. Impact levels come from a person, not from the code.
5. Every citation an LLM makes is checked against the repo; unverifiable ones are dropped.
