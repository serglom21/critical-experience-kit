---
title: Discovery
description: How ce finds a codebase's critical journeys in any language — explorer modes, the citation validator, the coverage gate, budgets and outputs.
order: 4
---

# Discovery

Discovery answers one question: which flows in this codebase have a **business consequence** if they break? Money moves, identity is established or changed, a resource is provisioned or destroyed, data is created or lost, a message is delivered. A page, a component or a settings toggle is not a journey.

## Choosing an explorer

```bash
ce discover --explorer <mode>
```

| Mode | Who reads the code | Network | Languages | Use when |
|---|---|---|---|---|
| `openrouter` | An LLM, through the [hosted proxy](/proxy) or your own OpenRouter key | Model provider | Any | The default choice for an SE |
| `task` | **The customer's own coding agent** | None from `ce` | Any | The customer's policy allows only their approved model |
| `ingest` | Nobody: validates a `discovery.json` someone already wrote | None | Any | The second half of `task` mode |
| `heuristic` | Nobody: name-based rules | None | JS/TS, Python | No model is allowed at all |

`heuristic` is the default for backwards compatibility. It scored 0 of 14 journeys in its top 5 on Supabase, so prefer `openrouter` or `task`.

## How the LLM explorer works

1. **Signals.** `ce signals` builds a language-agnostic evidence brief: e2e test names, analytics events, docs headings, entry points, and folders dense with side effects (payments, email, queues, database writes). E2E test names are the strongest signal, because humans already wrote those flows down.
2. **Reading.** The model gets read-only tools (`list_dir`, `read_file`, `grep`), confined to the repo. Secret files and dependency folders are hidden. It traces each candidate from entry point to effect and cites `file`, `line` and `symbol` for every step.
3. **Validation.** Every citation is checked: the file must exist, the symbol must be in it, and the line must be in range. Unverifiable evidence is discarded, and a journey with fewer than two grounded steps is dropped. Confidence is computed from the evidence, never copied from the model.
4. **Coverage gate.** Every e2e test name in the brief must be accounted for, either mapped to a journey that survived validation and shares its vocabulary, or rejected with a fixed category (`tooling`, `test_helper`, `docs_site`, `marketing_site`, `example_app`, `telemetry`, `not_consequence_bearing`). The model's submission is sent back, at most twice, if test names are missing, mapped to an unrelated journey, rejected without a real reason ("I did not trace it" does not count), or if one journey swallows more than 15 of them.

The model only **proposes**. Outcome values and correlation keys are proposals for a human to confirm, and the model never sets `business_impact`.

### Which folders count as e2e tests

Folders named `e2e`, `e2e-tests`, `end-to-end`, `playwright`, `cypress`, `integration-tests`, `acceptance`, `journeys` or `scenarios`. Also test-named files (`*.spec.ts`, `*_test.go`, `TestFoo.java`, …) under a lowercase `integration/` folder. Support code inside them (page objects, helpers, fixtures, mocks) is excluded. Up to 40 test names per folder reach the model.

## Budgets and reliability

| Control | Default | Flag |
|---|---|---|
| Turn budget | 45 + 1 per 8 e2e test names, max 120. Each gate bounce adds 10. | `--turns` |
| Input-token ceiling | 3M. At 80%, the model is told to submit within 5 turns. | `--max-input-tokens` |
| Journeys returned | up to 30 | `--max-journeys` |
| Model | `anthropic/claude-sonnet-5.5` | `--model`, `CE_EXPLORER_MODEL` |

Older tool results are trimmed from the conversation, and the static part of the prompt is cached for Anthropic models. Dropped connections are retried. Every submission is saved to `ce-work/discovery.partial.json`, so a crash does not lose the work: the error message prints the command to validate it.

## Outputs

| File | What it is |
|---|---|
| `ce-work/signals.json`, `signals.md` | The evidence brief |
| `ce-work/discovery.json` | The model's raw submission |
| `ce-work/discovery.validated.json` | Journeys after validation, with each citation's status |
| `ce-work/journeys.yaml` | Input to `ce intake` and `ce review` |
| `ce-work/discovery-report.md` | What was kept, dropped and why, plus e2e coverage ("N of M test names accounted for") |

## Task mode, step by step

For customers whose policy allows only their own model:

```bash
ce explore --repo . --mode task --out ce-work
```

This writes `ce-work/discovery-task.md`: the full instructions plus the evidence brief. Give it to the coding agent (for example `@ce-work/discovery-task.md` in Cursor). The agent reads the repo and writes `ce-work/discovery.json`. Then:

```bash
ce discover --explorer ingest --discovery ce-work/discovery.json --no-sentry
```

The same validator runs, so a weaker agent's mistakes are caught rather than trusted. The coverage gate cannot send the work back in this mode: unaccounted test names are listed in the report instead. The task format is documented in [For agents](/for-agents).

## Known limits

- **Run-to-run variance.** Two runs on the same repo can return a different number of journeys: one run may merge flows that another splits.
- **Flows without tests.** A flow with no e2e test and no telltale folder name can be missed. On Gitea, pushing over Git was not proposed.
- **Ranking.** Journeys are ordered by consequence, not by any measured importance, so treat the order as a suggestion.
