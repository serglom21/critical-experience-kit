---
title: CLI reference
description: Every ce command with its main flags and environment variables.
order: 7
---

# CLI reference

Run `ce <command> --help` for every flag. Commands that write files default to `ce-work/` in the current directory.

## Customer path

### ce discover

Finds journeys and prepares the work folder. Runs explore or propose, then scan and intake.

```bash
ce discover [--explorer heuristic|task|openrouter|ingest] [--discovery FILE]
            [--model ID] [--no-sentry | --sentry --org ORG [--project P]]
            [--repo .] [--out ce-work]
```

- `--explorer`: how journeys are found. See [Discovery](/discovery#choosing-an-explorer). Default `heuristic`.
- `--discovery`: with `--explorer ingest`, the `discovery.json` an agent wrote.
- `--no-sentry`: do not fetch live telemetry, and do not ask. Use it in scripts.
- `--sentry --org`: fetch live telemetry with `SENTRY_AUTH_TOKEN`.

### ce review

```bash
ce review [--stamp] [--no-browser] [--port N]
```

Opens a local page to keep journeys and set `business_impact`. `--stamp` marks a hand-edited `journeys.yaml` as reviewed.

### ce report

```bash
ce report [--include-absent]
```

Runs gap, profile and spec, then copies the `*-SPEC.md` files to `.agents/journeys/` and scaffolds the agent and Warden files. Refuses to run before `ce review`.

### ce doctor

Lists what is installed, what is missing, and what each gap blocks.

## Discovery

### ce explore

```bash
ce explore --repo . --out ce-work --mode task|openrouter
ce explore --repo . --out ce-work --ingest ce-work/discovery.json
           [--model ID] [--max-journeys 30] [--turns 0] [--max-input-tokens 3000000]
```

- `--mode task`: write `discovery-task.md` for your own agent, then stop.
- `--mode openrouter`: run the exploration with an LLM.
- `--ingest`: validate an existing `discovery.json`.
- `--turns 0` means automatic: 45 plus 1 per 8 e2e test names, at most 120.

### ce signals

```bash
ce signals --repo . --out ce-work/signals.json --brief ce-work/signals.md
```

Builds the evidence brief alone, without a model.

### ce propose

Name-based journey guesses, JS/TS and Python only. Same as `--explorer heuristic`.

## Telemetry and analysis

| Command | Purpose |
|---|---|
| `ce intake --discovered journeys.yaml [--declared FILE] --out-json resolved.json` | Merge discovered and declared journeys |
| `ce scan --repo . --out observed.json` | Infer existing instrumentation from source |
| `ce local --resolved resolved.json --drive '<cmd>'` | Run your command against a local Sentry collector and grade the telemetry. Any language: the DSN is the only contract. |
| `ce snapshot --org ORG [--project P] --out observed.json` | Read existing telemetry from Sentry. Needs `SENTRY_AUTH_TOKEN`, or `--from-mcp` with saved Sentry MCP output. |
| `ce gap --resolved resolved.json --observed observed.json` | Check journeys against the 13 rules |
| `ce profile --observed observed.json` | Split automatic from custom instrumentation |
| `ce spec --resolved resolved.json --gap gap.json --out-dir specs [--rubric] [--sdk auto\|javascript\|python]` | Write specs |
| `ce diff --baseline before.json --current after.json` | Before and after comparison; regressions first |
| `ce grade --rubric <id>-RUBRIC.json --repo .` | Static check of an implementation (JS/TS) |
| `ce registry --resolved resolved.json --out-dir registry` | OpenTelemetry semantic-convention registry |
| `ce init --journey-id ID --journey-name NAME` | Scaffold a hand-authored journey |

## Environment variables

| Variable | Used by | Meaning |
|---|---|---|
| `CE_PROXY_URL` | explore | Hosted proxy base URL. When set, explore uses the proxy and never sends `OPENROUTER_API_KEY`. |
| `CE_PROXY_TOKEN` | explore | Your personal proxy token |
| `OPENROUTER_API_KEY` | explore | Direct OpenRouter access, when no proxy is set |
| `CE_EXPLORER_MODEL` | explore | Model id. Default `anthropic/claude-sonnet-5.5`. |
| `SENTRY_AUTH_TOKEN` | discover, snapshot | Read live telemetry. Never written to disk. |
