---
title: Benchmarks
description: How well discovery finds journeys, on repos it was tuned on and on repos it never saw, with the limits of each measurement.
order: 10
---

# Benchmarks

## Tuned repos

Ground truth written by the developer, who also tuned the coverage gate against these two repos. These numbers show the mechanism works; they do not show it generalises.

| Repo | Old name-based `propose` (top 30) | LLM explorer | Cost per run |
|---|---|---|---|
| Supabase (TypeScript) | recall 0.36, precision 0.25 | recall 0.93, precision 0.87 | $0.96 |
| MetaMask (TypeScript) | recall 0.69, precision 0.43 | recall 1.00, precision 0.91 | $6.14 |

Recall is the share of the ground-truth journeys found; precision is the share of proposed journeys that match one.

## Repos the explorer never saw

Six repos in four languages, with the kit frozen during the runs and defaults only.

| Repo | Language | Journeys | Wall time | Cost |
|---|---|---|---|---|
| supabase/auth | Go | 18 | 87 s | $0.62 |
| mozilla/fx-private-relay | Python | 5 | 141 s | $0.96 |
| indico/indico | Python | 10 | 113 s | $0.85 |
| chatwoot/chatwoot | Ruby | 9 | 124 s | $0.66 |
| killbill/killbill | Java | 9 | 112 s | $0.56 |
| cli/cli | Go | 8 | 101 s | $0.95 |

A reviewer read all 59 proposed journeys and judged them all relevant. That review was informal: there are no per-journey verdicts, so it gives no precision or recall number, and it did not check for missed journeys or step quality.

Two of these runs (fx-private-relay and Kill Bill) were affected by a test-folder naming gap, since fixed. A later run on go-gitea/gitea, outside every benchmark, confirmed the fix and proposed 27 journeys for $3.27. Pushing over Git was not among them.

## Limits

- Two runs on the same repo can return a different number of journeys.
- Flows with no e2e test and no telltale folder name can be missed.
- Recall on unseen repos has not been measured.

The full method, ground truth and run history are in `bench/` in the kit's repo.
