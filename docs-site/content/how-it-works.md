---
title: How it works
description: The pipeline stages, the seven-role journey grammar, and the gap rules that decide what a spec asks for.
order: 3
---

# How it works

## Pipeline

```
discover:  propose | explore  →  intake  →  scan | local | snapshot
report:    gap  →  profile  →  spec
```

| Stage | What it does |
|---|---|
| **propose** | Guesses journeys from directory and function names. JS/TS and Python only. Kept as the no-LLM fallback. |
| **explore** | Finds journeys in any language: builds an evidence brief, an LLM reads the code, a validator checks every citation. See [Discovery](/discovery). |
| **intake** | Merges discovered and declared journeys into one resolved model. A journey the customer named always outranks one a scan proposed. |
| **scan / local / snapshot** | Works out what telemetry exists today, from source code (`scan`), from a locally running service (`local`), or from the customer's Sentry org (`snapshot`). |
| **gap** | Checks each journey against 13 rules and scores it. |
| **profile** | Splits what exists into automatic versus custom instrumentation. |
| **spec** | Writes the customer deliverable from the rules that failed. |

## The journey grammar

Every journey is described with the same seven roles. This is the only hand-maintained content in the kit.

| # | Role | Invariant | Example |
|---|---|---|---|
| 1 | **Journey** | A defined start, ordered milestones, and a defined end | Checkout |
| 2 | **Correlation key** | Present on every span of one journey instance | `checkout.id` |
| 3 | **Step marker** | Steps are enumerable and ordered | `cart → address → payment → confirm` |
| 4 | **Outcome** | Every instance ends in exactly one terminal state | `completed`, `failed`, `abandoned` |
| 5 | **Failure reason** | Bounded and coded, never free text | `card_declined` |
| 6 | **Magnitude** | Numeric, attached at the step that carries the value | `order.value` |
| 7 | **Actor segment** | Categorical slicing axes | `plan_tier` |

A correlation key must identify **one** journey. Shared entity ids such as `organization.slug` merge unrelated journeys during intake.

## Gap rules

A spec only asks for what fails. Things that already pass become guards that Warden checks for regressions.

| Rule | Checks |
|---|---|
| CE-001 | The journey root span is present |
| CE-002 | A terminal, outcome-bearing span is present |
| CE-003 | Every declared step is instrumented |
| CE-004 | The correlation key attribute is present |
| CE-005 | The correlation key is customer-defined, not Sentry-provided |
| CE-006 | The outcome attribute is present |
| CE-007 | The outcome is a string enum, not a boolean |
| CE-008 | A failure reason is present when the outcome admits failure |
| CE-009 | The magnitude is present |
| CE-010 | The magnitude is numeric |
| CE-011 | An actor segment is present |
| CE-012 | No dark segment between instrumented steps |
| CE-013 | No span name drift |

## Rules the tool holds to

- **Never rank by traffic.** `observed_volume` stays inert until a human sets `business_impact`.
- **Never infer `business_impact` or outcome values.** They are left unset and flagged in `needs_clarification`.
- **Never fabricate a statistic.** A static scan has no frequency data, so reports do not print percentages derived from it.
- **Regressions lead every report**, above the score.
- **Provenance on every artifact.** Each output states whether it came from source, from telemetry, or from a heuristic.
