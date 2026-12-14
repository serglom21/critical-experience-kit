---
title: Data handling
description: What ce reads, what it writes, and what leaves the machine for each command and discovery mode.
order: 9
---

# Data handling

## By command

| Command | Reads | Writes | Network |
|---|---|---|---|
| `ce discover --explorer heuristic` | Your source (dependency, build and secret files skipped) | `ce-work/` | None, unless `--sentry` |
| `ce discover --explorer task` | Your source | `ce-work/discovery-task.md` | None from `ce`. Your own agent reads the code with whatever model it already uses. |
| `ce discover --explorer openrouter` | Your source | `ce-work/` | **Source excerpts go to the model provider**, through the hosted proxy or your own OpenRouter key |
| `ce discover --explorer ingest` | Your source and `discovery.json` | `ce-work/` | None |
| `ce review` | `ce-work/journeys.yaml` | That file and `.reviewed` | localhost only |
| `ce report` | `ce-work/` | `ce-work/` and `.agents/journeys/` (committed) | None |
| `ce snapshot`, `--sentry` | The Sentry API | `ce-work/` | Sentry, with `SENTRY_AUTH_TOKEN` |
| `ce local` | Telemetry from your own command | `ce-work/` | localhost collector only |

## The LLM explorer

- The model reads only through three read-only tools (`list_dir`, `read_file`, `grep`), confined to the repo. Files that look like secrets (`.env`, keys, credentials) and dependency or build folders are hidden from it.
- It sees the parts of the code it chooses to read: usually tens of files, not the whole repo.
- Through the hosted proxy, requests pass through a Vercel function to OpenRouter and on to the model provider. The proxy does not store or log prompts or responses; it logs only who made a request, the model, token counts and latency.
- If any of this is not acceptable, use **task mode**: the customer's own approved agent reads the code, and `ce` only validates what it wrote.

## What ce never does

- Modify application source.
- Upload source anywhere outside the explorer modes above.
- Write a Sentry token or model key to disk.
- Ship a model key inside the package.
