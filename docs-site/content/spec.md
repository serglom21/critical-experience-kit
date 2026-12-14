---
title: Spec and agents
description: What a ce spec contains, how to hand it to a coding agent, and how Warden checks the resulting pull request.
order: 6
---

# Spec and agents

`ce report` writes one spec per kept journey to `.agents/journeys/<id>-SPEC.md`. The spec is a contract: the exact spans, attribute keys and Sentry APIs the customer's agent must use, and nothing else.

## What is in a spec

| Section | Contents |
|---|---|
| §0 | Instructions for AI coding agents |
| §1 | Why this journey matters |
| §2 | Span contract: what exists today and what must be added |
| §3 | Attribute contract: identity, magnitude, outcome and failure reason, per span |
| §4 | Requirements: numbered, one per failed gap rule |
| §5 | Sentry SDK API reference to use |
| §6 | APIs not to use: removed or deprecated |
| §7 | Acceptance criteria, including the Trace Explorer queries that verify the result |
| §8 | Out of scope |
| §9 | Open questions, when there are any |

Alongside each spec, `ce-work/` holds `<id>-WHY.md` (the reasoning, for humans) and `<id>-RUBRIC.json` (for grading). **Agents must not implement from `*-WHY.md` or anything in `ce-work/`.**

## Handing it to an agent

One journey per session, in a new branch.

**Cursor:** open the service folder, start a new chat, and paste:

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

**Claude Code and other CLI agents:**

```bash
claude -p "Implement .agents/journeys/<id>-SPEC.md against this repo. Only §4. Exact names. APIs from §5 only. Stop and ask if a span has no clear location."
```

**Do not** ask an agent to "add Sentry tracing" in general, point it at `ce-work/`, or implement several journeys in one session.

Span names and attribute keys must match the spec literally. A typo produces no compiler error and no data.

## Warden on the pull request

`ce report` scaffolds `warden.toml` and the `sentry-critical-experience` skill under `.agents/skills/`. In CI:

```bash
npm install -g @sentry/warden
```

Warden needs a model provider key (`WARDEN_ANTHROPIC_API_KEY` or `WARDEN_OPENAI_API_KEY`), and no Sentry token. It does nothing unless `.agents/journeys/` exists. With `failOn = "off"` its findings are PR comments, not a failing check. Switch it to `"high"` after the first clean PR if you want it to gate merges.

## After it lands

- Paste the queries from spec §7 (also in `ce-work/EXPLORE.md`) into Trace Explorer. `ce` does not create dashboards.
- JS/TS: `ce grade --rubric ce-work/specs/<id>-RUBRIC.json --repo .`
- Any language: `ce local --resolved ce-work/resolved.json --drive '<command that exercises the journey>'` captures real telemetry from a local run and grades it.
- Later, run `ce snapshot` and `ce gap` again and `ce diff` against the baseline. Regressions lead that report.

## Language support

Discovery works in any language. The spec's SDK section (§5) currently covers JavaScript/TypeScript and Python. For other languages the spans and attributes are still correct, but the agent must map them to that language's Sentry SDK itself.
