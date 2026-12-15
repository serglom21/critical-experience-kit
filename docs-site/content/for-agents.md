---
title: For agents
description: Instructions for AI coding agents that run ce, perform task-mode discovery, or implement a ce spec. Machine-readable versions of every page are linked here.
order: 4
---

# For AI agents

Instructions for AI coding agents working with `ce`.

## Reading these docs

- [`/llms.txt`](/llms.txt): an index of every page with a one-line description.
- [`/llms-full.txt`](/llms-full.txt): every page in one plain-text file. Fetch this once instead of crawling.
- Any page as Markdown: add `.md` to its path, for example [`/discovery.md`](/discovery.md).

## Roles

Identify which of these applies before acting.

### 1. Running ce for a user

```bash
ce doctor
ce discover                  # picks the LLM if a proxy token or key is set; prints its choice
ce review                    # the user selects journeys
ce report
```

- Do not set `business_impact`, and do not run `ce review --stamp` unless the user says they reviewed the journeys. `ce report` requires the review.
- To run the review in chat, use `ce review --agent` and follow `ce-work/REVIEW-TASK.md`: list the candidates, ask which to instrument and at what level, confirm the list, and save the user's answers with `ce review --apply`.
- Do not edit application code while running `ce`. Outputs are `ce-work/` (not committed) and `.agents/journeys/` (committed).
- If the user has no proxy token or model key, run `ce discover --explorer task` and act as the explorer (role 2): you read the code yourself. Then run `ce discover --explorer ingest --discovery ce-work/discovery.json`.
- Install with `pip install git+https://github.com/serglom21/critical-experience-kit`, in a virtual environment.
- Report `ce-work/discovery-report.md` to the user, including any test names left unaccounted for.
- Sentry is used when `SENTRY_ORG` is set. If you have the Sentry MCP, ask the user for the org slug if it is not set, and run `ce discover` with `SENTRY_ORG`. Do not ask for an auth token in chat.
- If `ce-work/SENTRY-MCP.md` exists and you have the Sentry MCP, follow it before `ce review`: run the `search_traces` and `search_attributes` calls it lists, write the results unchanged to `ce-work/mcp-spans.json`, and run the `ce snapshot … --merge-into ce-work/observed.json` command it gives. If you do not have the Sentry MCP, tell the user how to connect it (the file says how).

### 2. Task-mode discovery: you are the explorer

The user ran `ce discover --explorer task` (or `ce explore --mode task`), or asks you to find the journeys.

1. Read `ce-work/discovery-task.md`. If it differs from this page, follow the file. It ends with the evidence brief for this repo.
2. Find the journeys by reading code. A journey is a goal completed across two or more steps or components, with a business effect: payments, identity changes, provisioning or deletion, data changes, message delivery. Pages, components, utilities and settings toggles are not journeys.
3. Start from the brief's e2e test names, analytics events and docs headings, then look for flows with a business effect that have no tests: billing, sign-in, invites, provisioning, deletion, payments.
4. Trace each journey from entry point to effect. For each step, cite a `file` that exists, a `line`, and a `symbol` in that file near that line. Cite only what you read. Citations are checked; unverifiable steps are discarded, and journeys with fewer than two grounded steps are dropped.
5. Account for each e2e test name (stem) listed in the brief's numbered seeds, in `seed_coverage`: either under the journey that covers it, or rejected with a category. "I did not trace it" is not a valid reason. A journey may cover at most 15 stems.
6. Write the result to `ce-work/discovery.json`, then run:

```bash
ce discover --explorer ingest --discovery ce-work/discovery.json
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
| `correlation_key.attribute` | Identifies instances of this journey only (`checkout.id`), not a shared entity id (`organization.slug`). Omit it if none exists. |
| `outcome.values` | A proposal for the user to confirm. Strings, not booleans. |
| Ordering | By consequence (money, identity, data loss), not by how often it runs |
| `business_impact` | Leave unset. |
| Rejection `category` | One of `tooling`, `test_helper`, `docs_site`, `marketing_site`, `example_app`, `telemetry`, `not_consequence_bearing`. The last needs an `evidence` citation related to each stem it rejects. |

### 3. Implementing a spec

The user gives you `.agents/journeys/<id>-SPEC.md`.

- Read the whole spec first. Implement only the numbered requirements in §4.
- Use the span names and attribute keys exactly as written. A typo produces no error and no data.
- Use only the Sentry APIs in §5, not those in §6.
- Do not change spans or attributes the spec marks as present.
- Take requirements only from the spec, not from `*-WHY.md` or `ce-work/`.
- If a required span has no clear location, stop and ask.
- One journey per session. When done, list each §4 requirement with the `file:line` that implements it.
- If §5 has a Setup section, the SDK is not installed: do that first, as written.
- If the repo's language is not covered by §5 (it covers JS/TS, Python and Go), map the spec's spans and attributes to that language's Sentry SDK and say which calls you used.

## Do not

- Change application code, except when implementing a spec (role 3).
- Set or guess `business_impact`, success values or traffic-based rankings.
- Cite a file, line or symbol you did not read.
- Send source code anywhere the user has not approved. In task mode, `ce` sends nothing.
