---
title: For agents
description: Instructions for AI coding agents that run ce, perform task-mode discovery, or implement a ce spec. Machine-readable versions of every page are linked here.
order: 4
---

# For AI agents

This page is written for AI coding agents. If you are a person, it also works as a precise summary.

## Reading these docs

- [`/llms.txt`](/llms.txt): an index of every page with a one-line description.
- [`/llms-full.txt`](/llms-full.txt): every page in one plain-text file. Fetch this once instead of crawling.
- Any page as Markdown: add `.md` to its path, for example [`/discovery.md`](/discovery.md).

## Your role decides your rules

Work out which of these three you are doing before acting.

### 1. Running ce for a user

```bash
ce doctor
ce discover --no-sentry      # picks the LLM if a proxy token or key is set; prints its choice
ce review                                         # a HUMAN must do this step
ce report
```

- **Never set `business_impact` yourself**, and never run `ce review --stamp` on the user's behalf unless they tell you they reviewed the journeys. The impact rating is a business decision. `ce report` refuses to run without it by design.
- **You may run the review as a conversation:** `ce review --agent` writes `ce-work/REVIEW-TASK.md`. Follow it: show the candidates, ask the person which they'd page someone for and at what level, read the list back, and save only their explicit answers with `ce review --apply`. If they say "you decide", explain that the tool needs their call.
- **Never edit application source** while running `ce`. Its outputs are `ce-work/` (gitignored) and `.agents/journeys/` (committed).
- If the user has no proxy token or model key, run `ce discover --explorer task` and act as the explorer (role 2): you read the code yourself. Then run `ce discover --explorer ingest --discovery ce-work/discovery.json`.
- Install with `pip install git+https://github.com/serglom21/critical-experience-kit`, in a virtual environment.
- Report `ce-work/discovery-report.md` to the user, including any test names left unaccounted for.

### 2. Task-mode discovery: you are the explorer

The user ran `ce discover --explorer task` (or `ce explore --mode task`), or asks you to find the journeys.

1. Read `ce-work/discovery-task.md`. **It is authoritative**: if anything below differs, follow that file. It ends with the evidence brief for this repo.
2. Find the journeys by reading code. A journey is a goal completed across two or more steps or components, with a business consequence: money moves, identity is established or changed, a resource is provisioned or destroyed, data is created or lost, a message is delivered. Pages, components, utilities and settings toggles are not journeys.
3. Start from the brief's e2e test names, analytics events and docs headings, then look for consequence-bearing flows without tests: billing, sign-in, invites, provisioning, deletion, payments.
4. Trace each journey from entry point to effect. For **every step** cite a `file` that exists, a `line`, and a `symbol` that is in that file near that line. **Only cite what you read.** Every citation is checked; unverifiable steps are discarded, and journeys with fewer than two grounded steps are dropped.
5. Account for **every e2e test name** (stem) listed in the brief's numbered seeds, in `seed_coverage`: either under the journey that covers it, or rejected with a category. "I did not trace it" is not a valid reason. A journey may cover at most 15 stems.
6. Write the result to `ce-work/discovery.json`, then run:

```bash
ce discover --explorer ingest --discovery ce-work/discovery.json --no-sentry
```

7. Do not modify any source files.

#### discovery.json

```json
{
  "journeys": [
    {
      "id": "snake_case_id",
      "name": "Business name",
      "why_it_matters": "one sentence: the consequence if this breaks",
      "signals": ["e2e:<spec or dir>", "analytics:<event>", "docs:<heading>", "code-only"],
      "steps": [
        {"id": "step_id", "description": "what happens",
         "surface": "browser|node|worker|mobile|backend",
         "evidence": [{"file": "path/in/repo.ext", "line": 42, "symbol": "functionName"}]}
      ],
      "correlation_key": {"attribute": "checkout.id", "evidence": "where this id is created or passed"},
      "outcome": {"attribute": "checkout.outcome", "values": ["completed", "failed", "abandoned"],
                  "evidence": "where the terminal state is decided"},
      "magnitude": [{"attribute": "order.value", "type": "double", "unit": "USD"}],
      "actor_segment": [{"attribute": "plan_tier"}],
      "open_questions": ["anything you could not verify"]
    }
  ],
  "seed_coverage": [
    {"seed": "S1",
     "covers": {"snake_case_id": ["stem-a", "stem-b"]},
     "rejected": [
       {"stems": ["stem-c"], "category": "test_helper", "reason": "shared page helpers"},
       {"stems": ["stem-d"], "category": "not_consequence_bearing",
        "reason": "UI preference toggle, no data effect",
        "evidence": {"file": "path/in/repo.ext", "line": 10, "symbol": "toggleTheme"}}
     ]}
  ]
}
```

| Field | Rule |
|---|---|
| `id`, `name` | Name journeys the way the business would ("Checkout"), not by route or file |
| `steps` | In execution order. At least two must have verifiable evidence. |
| `correlation_key.attribute` | Identifies instances of **this** journey only (`checkout.id`), never a shared entity id (`organization.slug`). Omit it if none exists. |
| `outcome.values` | A proposal a human confirms. Never booleans. |
| Ordering | By consequence (money, identity, data loss), not by how often it runs |
| `business_impact` | **Never set it.** |
| Rejection `category` | One of `tooling`, `test_helper`, `docs_site`, `marketing_site`, `example_app`, `telemetry`, `not_consequence_bearing`. The last needs an `evidence` citation related to each stem it rejects. |

### 3. Implementing a spec

The user gives you `.agents/journeys/<id>-SPEC.md`.

- Read the whole spec first. Implement **only** the numbered requirements in §4.
- Use **exactly** the span names and attribute keys in the spec. A typo produces no error and no data.
- Use only the Sentry APIs in §5. Never those in §6.
- Do not change spans or attributes the spec marks as present.
- Do not read or implement from `*-WHY.md` or anything in `ce-work/`.
- If a required span has no clear location, **stop and ask**. Do not guess.
- One journey per session. When done, list each §4 requirement with the `file:line` that implements it.
- If §5 has a *Setup* section, the SDK is not installed yet: do that first, exactly as written.
- If the repo's language is not covered by §5 (it covers JS/TS, Python and Go), map the spec's spans and attributes to that language's Sentry SDK and say which calls you used.

## Never

- Write or change application code, except when implementing a spec (role 3).
- Set or guess `business_impact`, success values or traffic-based rankings.
- Cite a file, line or symbol you did not read.
- Send source code anywhere the user has not approved. In task mode, nothing leaves the machine through `ce`.
