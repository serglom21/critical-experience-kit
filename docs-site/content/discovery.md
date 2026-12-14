---
title: Discovery
description: How ce finds a codebase's critical journeys in any language — the explorer options, the hosted proxy, task mode, what leaves the machine, and how well it works.
order: 2
---

# Discovery

Discovery answers one question: which flows in this codebase have a **business consequence** if they break? Money moves, identity is established or changed, a resource is provisioned or destroyed, data is created or lost, a message is delivered. A page, a component or a settings toggle is not a journey.

## Pick an option

| Option | Who reads the code | What leaves the machine | Use when |
|---|---|---|---|
| **Hosted proxy** (`--explorer openrouter`) | An LLM | Code excerpts go to the model provider | The usual choice for an SE |
| **Task mode** (`task`, then `ingest`) | The customer's own coding agent | Nothing, through `ce` | The customer allows only their approved model |
| **Name-based** (`heuristic`) | Nobody; rules over file and folder names | Nothing | No model is allowed at all. JS/TS and Python only, and much less accurate. |

Plain `ce discover` picks for you and prints which method it chose and why:

1. a proxy token (`CE_PROXY_URL` + `CE_PROXY_TOKEN`) or `OPENROUTER_API_KEY` is set → the LLM;
2. otherwise, in JS/TS or Python → name-based, with a warning that it is much less accurate;
3. otherwise → task mode, so another language still gets an answer.

Pass `--explorer` to choose yourself.

## Using the hosted proxy

`ce` ships without a model key. A hosted proxy holds the key, and each person gets their own token.

```bash
export CE_PROXY_URL={{PROXY_URL}}
export CE_PROXY_TOKEN=cep_...
ce discover --no-sentry
```

The first line of output ends with `via the ce proxy`. With `CE_PROXY_URL` set, `ce` never sends an `OPENROUTER_API_KEY`, even if one is set.

| Error | What to do |
|---|---|
| `The ce proxy rejected the token` | Your token is wrong or was revoked. Ask for a new one. |
| `model … is not allowed through this proxy` | Unset `CE_EXPLORER_MODEL` or `--model`. |
| `daily token budget … is spent` | Wait for the reset at 00:00 UTC. |

You can also use your own OpenRouter key instead of the proxy: set `OPENROUTER_API_KEY` and leave `CE_PROXY_URL` unset. Running the proxy yourself is covered in the [Reference](/reference#running-the-proxy).

## Using task mode

```bash
ce discover --explorer task
```

This writes `ce-work/discovery-task.md`: the instructions plus an evidence brief for this repo. Give it to the coding agent, for example `@ce-work/discovery-task.md` in Cursor. The agent reads the code and writes `ce-work/discovery.json`. Then:

```bash
ce discover --explorer ingest --discovery ce-work/discovery.json --no-sentry
```

`ce` checks the agent's answer the same way it checks the hosted model's, so mistakes are dropped rather than trusted. One difference: it can't send the work back for another try, so anything left unaccounted for is listed in the report instead. Agents should read [For agents](/for-agents) for the exact format.

## How it works

1. **Evidence brief.** `ce` collects what humans already wrote down about the product: e2e test names, analytics events and docs headings. It adds entry points and folders dense with side effects such as payments, email, queues and database writes. E2E test names are the strongest signal.
2. **Reading.** The model gets three read-only tools: list a folder, read a file, search. They can't leave the repo, and secret files and dependency folders are hidden. The model traces each journey from entry point to effect, and cites a file, line and function for every step.
3. **Checking.** Every citation is verified. The file must exist, the function must be in it, and the line must be in range. Steps that fail are discarded, and a journey left with fewer than two verified steps is dropped. Confidence is computed from the evidence, never taken from the model.
4. **Coverage.** Every e2e test name must be accounted for. Each is either mapped to a journey that survived checking and shares its vocabulary, or rejected for a stated reason. If the model's answer leaves gaps, it gets sent back, up to twice. It is also sent back for reasons like "I did not trace it", or when one journey absorbs more than 15 tests.

The model only **proposes**. A person confirms outcome values and IDs, and sets business impact in `ce review`.

Folders counted as e2e tests: `e2e`, `e2e-tests`, `end-to-end`, `playwright`, `cypress`, `integration-tests`, `acceptance`, `journeys`, `scenarios`, plus test files under a lowercase `integration/` folder. Helpers, page objects, fixtures and mocks inside them are ignored. Up to 40 test names per folder reach the model.

## What leaves the machine

| Command | Network |
|---|---|
| `ce discover --explorer openrouter` | **Code excerpts the model chose to read** (usually tens of files) go through the proxy to OpenRouter and the model provider. The proxy logs who, which model, token counts and timing; never prompts or responses. |
| `ce discover --explorer task` / `ingest` | None. The customer's agent uses whatever model it already uses. |
| `ce discover --explorer heuristic` | None |
| `ce discover --sentry`, `ce snapshot` | The Sentry API, with `SENTRY_AUTH_TOKEN`. The token is never written to disk. |
| `ce review` | localhost only |
| `ce report`, `ce local` | None (`ce local` uses a localhost collector) |

`ce` never modifies application source, and never stores a Sentry token or model key.

## Outputs

| File in `ce-work/` | What it is |
|---|---|
| `discovery-report.md` | **Read this first.** What was kept or dropped, and why. Also how many e2e tests were accounted for. |
| `journeys.yaml` | The journeys, used by `ce review` |
| `discovery.json`, `discovery.validated.json` | The model's answer, before and after checking |
| `signals.md` | The evidence brief the model started from |
| `discovery.partial.json` | Every submission is saved here, so a crash loses nothing. The error message prints the command to recover it. |

## Cost and limits

| | Default | Change with |
|---|---|---|
| Turns | 45, plus 1 per 8 e2e test names, up to 120 | `--turns` |
| Input tokens | 3M per run | `--max-input-tokens` |
| Journeys | up to 30 | `--max-journeys` |
| Model | `anthropic/claude-sonnet-5.5` | `--model` or `CE_EXPLORER_MODEL` |

Old tool results are trimmed from the conversation, the fixed part of the prompt is cached, and dropped connections are retried.

## How well it works

| Measured on | Result |
|---|---|
| Supabase and MetaMask, the repos the explorer was tuned on | Recall 0.93 and 1.00, precision 0.87 and 0.91. The old name-based method reached recall 0.36 and 0.69 with its top 30 guesses. |
| Six repos it never saw (Go ×2, Python ×2, Ruby, Java) | 59 journeys proposed for $0.56–$0.96 per repo. A reviewer judged all of them relevant. That review was informal, so it gives no precision number. |
| Gitea (Go), outside every benchmark | 27 journeys for $3.27. Pushing over Git, the core flow, was missed. |

Recall is the share of known journeys found. Precision is the share of proposals that are real journeys. Method and data are in `bench/` in the kit's repo.

**Known limits:**
- Two runs on the same repo can return different numbers of journeys, because one run may merge flows another splits.
- Flows with no e2e test and no telltale folder name can be missed.
- Journeys are ordered by consequence as the model judges it, so treat the order as a suggestion.
