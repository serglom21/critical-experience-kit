---
title: Reference
description: Every ce command and environment variable, the spec layout, the journey grammar, the gap rules, and how to run the hosted proxy.
order: 3
---

# Reference

## Commands

Run `ce <command> --help` for every flag. Commands write to `ce-work/` in the current folder unless told otherwise.

### The main three

| Command | What it does | Main flags |
|---|---|---|
| `ce discover` | Finds journeys, reads existing instrumentation, prepares `ce-work/` | `--explorer auto\|openrouter\|task\|ingest\|heuristic` (default `auto`: see [Discovery](/discovery#options)), `--discovery FILE`, `--model ID`, `--sentry`/`--no-sentry`, `--org`, `--project`, `--host` (see [Connect Sentry](/discovery#connect-sentry)) |
| `ce review` | Local page to pick up to 3 journeys and rate their impact | `--agent` (your coding agent asks you in chat instead), `--apply FILE` (save decisions from JSON), `--stamp` (mark a hand-edited file as reviewed), `--no-browser`, `--port N` |
| `ce report` | Gap check, profile and specs. Copies specs to `.agents/journeys/` | `--include-absent` |

### Everything else

| Command | What it does |
|---|---|
| `ce doctor` | Shows what is installed, what is missing and what each gap blocks |
| `ce explore --mode task\|openrouter` | Discovery on its own: writes the task for an agent, or runs the LLM |
| `ce explore --ingest discovery.json` | Checks an agent's `discovery.json` and writes `journeys.yaml` |
| `ce signals` | Builds the evidence brief only, with no model |
| `ce propose` | Name-based journey guesses (JS/TS, Python). Same as `--explorer heuristic`. |
| `ce intake --discovered journeys.yaml [--declared FILE]` | Merges discovered and customer-named journeys. Named ones win. |
| `ce scan --repo . --out observed.json` | Infers existing instrumentation from source |
| `ce local --resolved resolved.json --drive '<cmd>'` | Runs your command against a local Sentry collector and grades what arrives. Any language. |
| `ce snapshot --org ORG [--project P]` | Reads existing telemetry from Sentry. Needs `--from-mcp` with saved Sentry MCP results, `SENTRY_AUTH_TOKEN`, or both. `--merge-into ce-work/observed.json` adds it to an existing scan. `--list-projects` lists the org's projects. |
| `ce gap --resolved … --observed …` | Checks journeys against the [gap rules](#gap-rules) |
| `ce profile --observed …` | Splits automatic from custom instrumentation |
| `ce spec --resolved … --gap … --out-dir specs [--sdk auto\|javascript\|python\|go]` | Writes specs |
| `ce diff --baseline before.json --current after.json` | Before and after comparison. Regressions are listed first. |
| `ce grade --rubric <id>-RUBRIC.json --repo .` | Static check of an implementation (JS/TS) |
| `ce registry --resolved … --out-dir registry` | OpenTelemetry semantic-convention registry |
| `ce init --journey-id ID --journey-name NAME` | Starts a hand-written journey |

### Environment variables

| Variable | Meaning |
|---|---|
| `CE_PROXY_TOKEN` | Your personal proxy token. When set, discovery uses the hosted proxy and never sends `OPENROUTER_API_KEY`. |
| `CE_PROXY_URL` | Proxy address. Default `{{PROXY_URL}}`. |
| `OPENROUTER_API_KEY` | Direct OpenRouter access, used only when no proxy token or URL is set |
| `CE_EXPLORER_MODEL` | Model for discovery. Default `anthropic/claude-sonnet-5.5`. |
| `SENTRY_ORG` | Organization slug. When set, `ce discover` uses Sentry without asking: it reads with the token if set and writes the Sentry MCP task for your agent. |
| `SENTRY_PROJECT` | Optional. Limits Sentry data to one project. |
| `SENTRY_URL` | Self-hosted Sentry only. sentry.io regions are found automatically. |
| `SENTRY_AUTH_TOKEN` | Optional. Personal or service account token with `org:read`, to read attributes without the MCP. Never written to disk. |

## The spec

`ce report` writes `.agents/journeys/<id>-SPEC.md`, one per kept journey.

| Section | Contents |
|---|---|
| §0 | Instructions for AI coding agents |
| §1 | Why this journey matters |
| §2 | Span contract: what exists today and what to add |
| §3 | Attribute contract: identity, value, outcome and failure reason, per span |
| §4 | Requirements: numbered, one per failed check; the part to implement |
| §5 | Sentry SDK APIs to use (JavaScript/TypeScript, Python, Go), plus SDK setup when none is installed |
| §6 | APIs not to use: removed or deprecated |
| §7 | Acceptance criteria, with Trace Explorer queries to verify the result |
| §8 | Out of scope |
| §9 | Open questions, when there are any |

`ce-work/` also holds `<id>-WHY.md` (the reasoning, for people) and `<id>-RUBRIC.json` (for grading). Agents must not implement from either.

## Pipeline

```
discover:  propose | explore  →  intake  →  scan | local | snapshot
report:    gap  →  profile  →  spec
```

Discovery finds journeys. Intake merges them with any the customer named. Scan, local or snapshot work out what telemetry exists today. Gap checks each journey against the rules below, and spec writes the deliverable from the checks that failed.

## Journey grammar

Every journey is described with the same seven roles.

| Role | Rule | Example |
|---|---|---|
| **Journey** | A defined start, ordered steps and a defined end | Checkout |
| **Correlation key** | On every span of one journey run, and unique to this journey | `checkout.id`, not a shared `organization.slug` |
| **Step marker** | Steps can be listed in order | `cart → address → payment → confirm` |
| **Outcome** | Every run ends in exactly one final state, a string | `completed`, `failed`, `abandoned` |
| **Failure reason** | A short fixed code, never free text | `card_declined` |
| **Magnitude** | A number, on the step that carries the value | `order.value` |
| **Actor segment** | Categories to slice by | `plan_tier` |

## Gap rules

A spec only asks for checks that fail. Checks that already pass become guards that Warden watches for regressions.

| Rule | Checks that |
|---|---|
| CE-001 | The journey's root span exists |
| CE-002 | A final span that records the outcome exists |
| CE-003 | Every step is instrumented |
| CE-004 | The correlation key is present |
| CE-005 | The correlation key is the customer's own, not one Sentry adds |
| CE-006 | The outcome is present |
| CE-007 | The outcome is a string, not true/false |
| CE-008 | A failure reason is present when the outcome can be a failure |
| CE-009 | The magnitude is present |
| CE-010 | The magnitude is a number |
| CE-011 | An actor segment is present |
| CE-012 | No uninstrumented gap between instrumented steps |
| CE-013 | Span names don't drift from the spec |

## Running the proxy

The proxy is the `proxy/` folder in the kit's repo: a Vercel project with no dependencies. It holds the OpenRouter key so the CLI doesn't need one.

### Deploy

1. In Vercel, import the repo with **Root Directory** `proxy` and **Framework Preset** *Other*.
2. Set `OPENROUTER_API_KEY` and `CE_PROXY_TOKENS`. Optionally set `CE_PROXY_MODELS`, `CE_PROXY_DAILY_TOKENS` and `CE_PROXY_MAX_OUTPUT_TOKENS`.
3. Deploy, then open `/api/health`. It should show `"ok": true` and reveals no secrets.
4. If your Vercel team protects all deployments by default, set this project's **Deployment Protection** to *Standard Protection*. Production is then reachable, and the proxy's tokens protect it.
5. Set a credit limit on the OpenRouter key itself, as the hard backstop.

### Tokens

```bash
cd proxy && npm run mint -- <name>
```

This prints a token, which you send to that person privately; it's stored nowhere. It also prints a line like `"name": "36c1…"`. Add that line to the `CE_PROXY_TOKENS` JSON object in Vercel and redeploy. To revoke, delete the line and redeploy.

### What it enforces

- **Tokens.** Stored only as hashes.
- **One model.** `anthropic/claude-sonnet-5.5` by default.
- **Only the fields `ce` sends.** No streaming.
- **Caps.** 32,000 output tokens per request and a 3.5 MB request body.
- **Daily budget per token.** Optional, 20M tokens a day by default, when Upstash Redis is connected.
- **Logging.** One line per request: who, which model, status, token counts, timing. No prompts, responses, tokens or keys.

The daily budget counts tokens, not dollars, and in-flight requests can overshoot it slightly.
