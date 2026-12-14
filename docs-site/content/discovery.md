---
title: Discovery
description: How ce finds journeys in a codebase in any language — discovery options, the hosted proxy, task mode, connecting Sentry, what is sent where, and measured results.
order: 2
---

# Discovery

Discovery lists the flows in a codebase that have a business effect when they fail: payments, sign-in, provisioning, data changes, message delivery. Pages, components and settings toggles are not journeys.

## Options

| Option | Reads the code | Data sent | Use when |
|---|---|---|---|
| Hosted proxy (`--explorer openrouter`) | An LLM | Code excerpts, to the model provider | Default for SEs |
| Task mode (`task`, then `ingest`) | The customer's coding agent | None by `ce` | Only the customer's model may read the code |
| Name-based (`heuristic`) | Rules over file and folder names | None | No model may be used. JS/TS and Python only; less accurate. |

Without `--explorer`, `ce discover` chooses and prints its choice:

1. a proxy token or `OPENROUTER_API_KEY` is set: the LLM;
2. otherwise, JS/TS or Python: name-based;
3. otherwise: task mode.

## Hosted proxy

The proxy holds the model key; each person has their own token. `ce` uses the proxy at {{PROXY_URL}} when a token is set.

```bash
export CE_PROXY_TOKEN=cep_...
ce discover
```

The first line of output ends with `via the ce proxy`. When a proxy token is set, `OPENROUTER_API_KEY` is not sent. To use a different proxy, set `CE_PROXY_URL`.

| Error | Fix |
|---|---|
| `The ce proxy rejected the token` | The token is wrong or revoked; request a new one. |
| `model … is not allowed through this proxy` | Unset `CE_EXPLORER_MODEL` or `--model`. |
| `daily token budget … is spent` | The budget resets at 00:00 UTC. |

To use an OpenRouter key directly, set `OPENROUTER_API_KEY` and leave `CE_PROXY_TOKEN` and `CE_PROXY_URL` unset. To run the proxy, see [Reference](/reference#running-the-proxy).

## Task mode

```bash
ce discover --explorer task
```

This writes `ce-work/discovery-task.md`, with instructions and an evidence brief for the repo. Give it to the coding agent (for example `@ce-work/discovery-task.md` in Cursor). The agent writes `ce-work/discovery.json`. Then:

```bash
ce discover --explorer ingest --discovery ce-work/discovery.json
```

The result is checked the same way as the hosted model's. Unlike the hosted run, the agent's work can't be returned for another pass, so gaps are listed in the report. The file format is in [For agents](/for-agents).

## Connect Sentry

Connecting Sentry is optional. It does not change which journeys are found. It changes what `ce review` shows under "today" and what `ce report` treats as already in place: with Sentry connected, both use what Sentry received in the last 30 days; without it, they use a scan of the code. The scan shows what the code calls, not what arrives, so connect Sentry when the service already sends data. Skip it for a service with no Sentry data yet.

There are two ways to connect. Either is enough.

| | Sentry MCP | Auth token |
|---|---|---|
| Setup | Connect the Sentry MCP in your coding agent | Create a personal token with `org:read` |
| Reads | Span names, span operations, attributes | Attributes |
| Runs | Your coding agent runs a short task, then one `ce` command | Automatically in `ce discover` |

Use the MCP when the customer already uses a coding agent: there is no token to create or store, and it is the only way to get span names, since the Sentry API has no documented endpoint for them. Add the token for attributes without the agent step. With both, attributes come from the API and span names from the MCP. Whatever is missing comes from the code scan, and the review page says where its data came from.

### Sentry MCP

1. Connect the Sentry MCP in your coding agent and sign in when asked:
   - Cursor: **Settings > Cursor Settings > MCP**, add `https://mcp.sentry.dev/mcp`.
   - Claude Code: `claude mcp add --transport http sentry https://mcp.sentry.dev/mcp`
   - Other clients: [Sentry MCP setup](https://docs.sentry.io/product/sentry-mcp/).
2. Set the organization, and optionally the project, then run discovery:

```bash
export SENTRY_ORG=acme
export SENTRY_PROJECT=backend          # optional: one project
ce discover
```

3. `ce discover` writes `ce-work/SENTRY-MCP.md` and prints `sentry: give ce-work/SENTRY-MCP.md to your coding agent`. Give it to the agent (`@ce-work/SENTRY-MCP.md` in Cursor). The agent runs `search_traces` for span names and operations, and `search_attributes` for attributes, including one search per journey term, since a listing returns at most 100 attributes. It saves the results to `ce-work/mcp-spans.json` and runs:

```bash
ce snapshot --org acme --project backend --from-mcp ce-work/mcp-spans.json --merge-into ce-work/observed.json
```

This adds the Sentry data to `ce-work/` without re-running discovery. Then run `ce review`. Later `ce discover` runs pick up `ce-work/mcp-spans.json` on their own.

### Auth token

1. In Sentry, open **User Settings > Personal Tokens** ([sentry.io/settings/account/api/auth-tokens](https://sentry.io/settings/account/api/auth-tokens/)) and create a token with the `org:read` scope. A service account token with `org:read` also works.
2. Set it alongside the organization, then run discovery:

```bash
export SENTRY_AUTH_TOKEN=sntryu_...
export SENTRY_ORG=acme
ce discover
```

The output includes `sentry: reading acme via SENTRY_AUTH_TOKEN`. Span names still come from the code scan unless you also follow the MCP steps.

Organization tokens (`sntrys_...`, from Organization Settings) do not work: they only have the `org:ci` scope. The org's region (US or EU) is found automatically. For self-hosted Sentry, set `SENTRY_URL` to its address.

### When it runs

With `SENTRY_ORG` set, `ce discover` uses Sentry without asking; `--no-sentry` skips it. Without it, `ce discover` asks on a terminal and skips in scripts and agents.

### Errors

| Message | Fix |
|---|---|
| `HTTP 403` … `This is an organization token` | Create a personal token with `org:read`, or use the MCP. |
| `HTTP 401` or `403` … `needs org:read` | The token is wrong, expired, or lacks `org:read` for this org. |
| `sentry: no org` | Set `SENTRY_ORG` or pass `--org`. |
| `no project '…' in acme` | Check `SENTRY_PROJECT`; the message lists the org's projects. |
| `nothing parsed from ce-work/mcp-spans.json` | The file must hold the MCP tool results unchanged, as one JSON array. |

If reading Sentry fails, discovery continues with the code scan.

All requests to Sentry are read-only. With the token, `ce` calls Sentry directly and the data stays on this machine. With the MCP, the span names and attribute keys pass through your coding agent and its model, as any MCP result does. Neither route sends Sentry data to the `ce` proxy.

## How it works

1. **Evidence brief.** E2E test names, analytics events, docs headings, entry points, and folders with side effects such as payments, email, queues and database writes.
2. **Reading.** The model uses three read-only tools (list, read, search), limited to the repo, with secret files and dependency folders hidden. It traces each journey and cites a file, line and function for every step.
3. **Checking.** Each citation must point to an existing file, a function in it and a line in range. Failed steps are removed; a journey with fewer than two verified steps is dropped. Confidence is computed from the evidence.
4. **Coverage.** Each e2e test name must map to a verified journey with related naming, or be excluded with a stated reason. An incomplete answer is returned to the model up to twice. A journey may cover at most 15 test names.

Outcome values and correlation keys are proposals. Impact levels are set in `ce review`.

E2E folders: `e2e`, `e2e-tests`, `end-to-end`, `playwright`, `cypress`, `integration-tests`, `acceptance`, `journeys`, `scenarios`, and test files under `integration/`. Helpers, page objects, fixtures and mocks are ignored. Up to 40 test names per folder are used.

## Data sent

| Command | Network |
|---|---|
| `ce discover --explorer openrouter` | Code excerpts the model reads (usually tens of files), through the proxy to OpenRouter and the model provider. The proxy logs user, model, token counts and timing, not content. |
| `ce discover --explorer task` / `ingest` | None by `ce` |
| `ce discover --explorer heuristic` | None |
| `ce discover` with Sentry connected, `ce snapshot` | Read-only requests to the Sentry API with `SENTRY_AUTH_TOKEN` (not written to disk). The MCP route runs in your coding agent, not in `ce`. |
| `ce review` | localhost only |
| `ce report`, `ce local` | None (`ce local` uses a localhost collector) |

`ce` does not modify application code or store tokens and keys.

## Outputs

| File in `ce-work/` | Contents |
|---|---|
| `discovery-report.md` | Kept and dropped journeys with reasons, and e2e coverage |
| `journeys.yaml` | Journeys for `ce review` |
| `discovery.json`, `discovery.validated.json` | The model's answer, before and after checking |
| `signals.md` | The evidence brief |
| `discovery.partial.json` | Latest submission, kept in case a run fails; the error message shows how to use it |

## Limits

| Setting | Default | Flag |
|---|---|---|
| Turns | 45, plus 1 per 8 e2e test names, up to 120 | `--turns` |
| Input tokens | 3M per run | `--max-input-tokens` |
| Journeys | up to 30 | `--max-journeys` |
| Model | `anthropic/claude-sonnet-5.5` | `--model`, `CE_EXPLORER_MODEL` |

## Measured results

| Repos | Result |
|---|---|
| Supabase, MetaMask (used for tuning) | Recall 0.93 and 1.00, precision 0.87 and 0.91. The name-based method: recall 0.36 and 0.69. |
| Six repos not used for tuning (Go, Python, Ruby, Java) | 59 journeys, $0.56–$0.96 per repo, all judged relevant in an informal review |
| Gitea (Go) | 27 journeys, $3.27. Git push was not found. |

Recall: share of known journeys found. Precision: share of proposals that are journeys. Method and data are in `bench/`.

Known limits:

- Runs on the same repo can split or merge journeys differently.
- Flows without e2e tests or descriptive folder names can be missed.
- The order of journeys is a suggestion.
