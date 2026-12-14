---
title: Get started
description: What ce does and every step from installing it to a reviewed instrumentation pull request.
order: 1
---

# Critical Experience kit (`ce`)

`ce` gets a service's **business journeys** instrumented in Sentry: checkout, sign-up, send funds, provision a project. It finds the journeys in the code, works out what Sentry is missing for each one, and writes a **spec** that your own AI coding agent implements.

`ce` never writes application code. It produces documents. Your agent writes the code, and a Warden check compares the pull request against the spec.

| Step | Command | Who | Result |
|---|---|---|---|
| 1. Install | `pip install git+…` | Once per machine | `ce` on your path |
| 2. Find journeys | `ce discover` | SE or customer, in the service repo | Candidate journeys |
| 3. Choose them | `ce review` | **A person who knows the business** | 2–3 journeys, each with an impact rating |
| 4. Write specs | `ce report` | Same | `.agents/journeys/<id>-SPEC.md` |
| 5. Implement | Your coding agent | The customer | An instrumentation pull request |
| 6. Check | Warden, in CI | Automatic | PR comments where code drifts from the spec |

## 1. Install

Python 3.9 or later. A virtual environment keeps it separate from the service's own packages:

```bash
python3 -m venv ~/.venvs/ce && source ~/.venvs/ce/bin/activate
pip install git+https://github.com/serglom21/critical-experience-kit
cd /path/to/your-service
ce doctor          # shows what is installed and what is missing
```

To update later, run the same `pip install` with `--upgrade`. If `ce` is not found, the virtual environment isn't active: run the `source` line again in each new shell.

## 2. Find journeys

Run from the service root. Working files go to `ce-work/`; add it to `.gitignore`.

```bash
export CE_PROXY_URL={{PROXY_URL}}
export CE_PROXY_TOKEN=cep_...            # ask your SE for one
ce discover --no-sentry
```

With a proxy token set, an LLM reads the code through the hosted proxy, and every file and line it cites is checked. This works in any language and takes 2–15 minutes. Model usage is usually under $1 per repo. The first line of output says which method `ce` picked and why.

If the customer's policy allows only their own model, run `ce discover --explorer task` instead. It writes instructions for their coding agent, which reads the code; `ce` then checks the answer. Nothing leaves the machine through `ce`. See [Discovery](/discovery) for both options and exactly what is sent where.

## 3. Choose journeys

```bash
ce review
```

This opens a local page (127.0.0.1 only) listing every candidate, each starting on **Skip**. Rate **up to 3**:

- **Critical**: we'd page someone if it broke
- **Important**: fix it the same day
- **Normal**: visible, but not worth a page

Click a journey to see its steps, what the spec will ask for, and how it looks in Sentry today. You can untick a step to leave it out. With a row focused, the keys `s`, `n`, `i` and `c` set the rating.

**Prefer to talk it through?** Run `ce review --agent`. It writes `ce-work/REVIEW-TASK.md`; give that to your coding agent (`@ce-work/REVIEW-TASK.md` in Cursor). The agent walks you through the candidates in chat, asks which ones matter, and saves only your answers.

Nothing in the code says which flows earn money, so `ce` never sets the rating itself, and `ce report` will not run until this step is done. If you edited `ce-work/journeys.yaml` by hand, run `ce review --stamp` instead.

## 4. Write specs

```bash
ce report
```

This writes one spec per kept journey to `.agents/journeys/<id>-SPEC.md`. **Commit those.** It also adds, if missing, a pointer in `AGENTS.md`, a Cursor rule, the Warden skill and `warden.toml`. Everything else stays in `ce-work/`. Don't commit that folder.

If a kept journey has **no instrumentation at all** yet, `ce report` skips it and says so: by default those start with a conversation, not a gap list. To write a spec from scratch anyway, run `ce report --include-absent`.

A spec lists exactly which spans and attributes to add, which Sentry APIs to use, and how to verify the result. Its sections are described in the [Reference](/reference#the-spec).

## 5. Implement with your agent

One journey per session, in a new branch. In Cursor, open a new chat in the repo and paste:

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

With Claude Code or another CLI agent:

```bash
claude -p "Implement .agents/journeys/<id>-SPEC.md against this repo. Only §4. Exact names. APIs from §5 only. Stop and ask if a span has no clear location."
```

Span names and attribute keys must match the spec exactly. A typo causes no error, just missing data. Don't ask an agent to "add Sentry tracing" in general, and don't implement several journeys in one session.

The spec's API section (§5) covers JavaScript/TypeScript, Python and Go. If the service has no Sentry SDK yet, the spec starts with a setup step for it. In other languages (Ruby, Java, …) the spans and attributes are still right, but the agent maps them to that language's Sentry SDK itself.

## 6. Check the pull request

In CI:

```bash
npm install -g @sentry/warden
```

Warden needs a model provider key (`WARDEN_ANTHROPIC_API_KEY` or `WARDEN_OPENAI_API_KEY`), not a Sentry token. It reads the spec from `.agents/journeys/`. It starts with `failOn = "off"`, so its findings are PR comments. Switch to `"high"` after the first clean pull request if you want it to block merges.

After the change ships, paste the queries from spec §7 into Sentry's Trace Explorer to confirm the data arrives. To check a local run before shipping, run `ce local --resolved ce-work/resolved.json --drive '<command that exercises the journey>'`, which works in any language.

## Principles

1. **Never write application code.** The deliverable is a spec. The customer's approved model writes the code.
2. **Only ask for what is missing.** Every requirement comes from a check that failed. What already works is guarded, not asked for again.
3. **Never rank by traffic.** Health checks dominate volume; refunds are rare and expensive.
4. **Never guess business impact.** A person sets it in `ce review`.
5. **The model proposes, the validator disposes.** Every citation an LLM makes is checked against the repo, and anything unverifiable is dropped.
