---
title: Quickstart
description: Install ce, discover journeys in a service, and produce a spec for a coding agent.
order: 2
---

# Quickstart

From a service repo to a spec your coding agent can implement.

## 1. Install

Python 3.9 or later. From the wheel your SE sent, or from a clone of the kit:

```bash
pip install critical_experience_kit-0.1.0-py3-none-any.whl   # or: pip install -e /path/to/kit
cd /path/to/your-service
ce doctor          # what is installed, what is missing
```

If `ce` is not found, Python's scripts directory is not on `PATH`. Open a new shell, or run `python3 /path/to/kit/cli.py` in place of `ce`.

## 2. Discover journeys

Run from the service root. Working files go to `ce-work/` (add it to `.gitignore`).

```bash
# Any language, with an LLM through the hosted proxy (recommended)
export CE_PROXY_URL={{PROXY_URL}}
export CE_PROXY_TOKEN=cep_...            # ask your SE for one
ce discover --explorer openrouter --no-sentry

# Or: hand the discovery task to your own coding agent (nothing leaves your machine)
ce explore --repo . --mode task --out ce-work      # writes ce-work/discovery-task.md
#   ...your agent follows it and writes ce-work/discovery.json, then:
ce discover --explorer ingest --discovery ce-work/discovery.json --no-sentry
```

A run takes 2–15 minutes. Model usage is typically under $1 per repo and around $6 on very large ones (400+ e2e tests). See [Discovery](/discovery) for the options and what each costs.

`--no-sentry` skips fetching live telemetry. To compare against what your Sentry org already sends, see [CLI reference → Telemetry and analysis](/cli#telemetry-and-analysis).

## 3. Review

```bash
ce review
```

This opens a local page (127.0.0.1 only). **Keep 2–3 journeys** and set each one's impact:

- `critical`: we would page someone if it broke
- `important`: fix the same day
- `normal`: visible, but not a pager

The tool will not set impact for you, and `ce report` will not run until this step is done. If you edited `ce-work/journeys.yaml` by hand, run `ce review --stamp` instead.

## 4. Report

```bash
ce report
```

This writes one spec per kept journey to `.agents/journeys/<id>-SPEC.md`. Commit those. It also scaffolds, if missing, a pointer in `AGENTS.md`, a Cursor rule, the Warden skill, and `warden.toml`. Everything else stays in `ce-work/`.

## 5. Hand one spec to your agent

In a new branch, one journey per session. In Cursor, open a new chat in the repo and paste:

```
Implement the Sentry instrumentation spec in @.agents/journeys/<id>-SPEC.md
against this repository.

Rules:
- Read the whole spec first. Implement only the numbered requirements in §4.
- Do not touch spans or attributes the spec marks as present.
- Use exactly the span names and attribute keys in the spec. Do not invent names.
- Use only the Sentry APIs in §5. Never the APIs in §6.
- Do not read or implement from *-WHY.md or ce-work/.
- If a required span has no clear location in this repo, stop and ask. Do not guess.
- When done, list each §4 requirement with file:line where you implemented it.
```

More on this, including Claude Code and Warden, in [Spec and agents](/spec).
