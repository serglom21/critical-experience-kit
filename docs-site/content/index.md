---
title: Overview
description: What ce does, who runs which part, and where to start.
order: 1
---

# Critical Experience kit (`ce`)

`ce` helps a Sentry Solutions Engineer get a customer's **business journeys** instrumented: checkout, sign-up, send funds, provision a project. It finds the journeys in the customer's code, works out what their Sentry telemetry is missing for each one, and writes a **spec** that the customer's own AI coding agent implements.

`ce` never writes application code. Its output is documents: Markdown, JSON and YAML. The customer's agent, approved by their security team, writes the code. The pull request is then checked against the spec by a Warden check.

## The loop

```
 discover  →  review  →  report  →  agent implements  →  Warden checks the PR
 (find the    (a human    (gap +      (the customer's     (spans and keys match
  journeys)    keeps 2–3,  spec per    agent, from the     the spec)
               sets impact) journey)   spec only)
```

| Step | Command | Who | Output |
|---|---|---|---|
| Find journeys | `ce discover` | SE or customer, in the service repo | `ce-work/journeys.yaml` |
| Choose and rate them | `ce review` | A human who knows the business | `business_impact` on each kept journey |
| Write the specs | `ce report` | Same | `.agents/journeys/<id>-SPEC.md` |
| Implement | the customer's agent | The customer | an instrumentation PR |
| Check | Warden | CI | PR comments when the code drifts from the spec |

## Start here

- **New to `ce`?** Follow the [Quickstart](/quickstart).
- **How discovery finds journeys, in any language:** see [Discovery](/discovery).
- **Running discovery without your own model key:** see [Hosted proxy](/proxy).
- **Handing the spec to an agent:** see [Spec and agents](/spec).
- **You are an AI agent:** read [For agents](/for-agents), or fetch [`/llms-full.txt`](/llms-full.txt) for every page in one file.

## Principles

These look arbitrary from inside one command and are expensive to rediscover:

1. **Never generate application code.** The deliverable is a spec. The customer's approved model writes the code.
2. **Only ask for what is missing.** Every requirement in a spec comes from a failed gap rule. Things that already work become guards, not repeated asks.
3. **Never rank by traffic.** Health checks dominate volume; refunds are rare and expensive.
4. **Never infer business impact.** No code or telemetry says which flow earns money. A human sets it in `ce review`.
5. **The model proposes, the validator disposes.** When an LLM helps find journeys, every file and line it cites is checked against the repo, and anything unverifiable is dropped.
