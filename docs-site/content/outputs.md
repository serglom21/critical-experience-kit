---
title: What it produces
description: The files the skill writes, the journey model behind them, the checks it runs, the naming rules, and what it creates in Sentry.
order: 4
---

# What it produces

## Files

All in `.agents/journeys/` in your repository.

| File | Contents | Read by |
| --- | --- | --- |
| `CONTEXT.md` | Goals, questions, signals decision, naming conventions, owners, and the status of each journey | The next run, and your team |
| `<journey>-BRIEF.md` | Today's baseline, each question with where to look and its query, what is not covered | The people who asked the questions |
| `<journey>-SPEC.md` | The instrumentation requirements and the exact APIs to use | The agent that implements it |

`CONTEXT.md` records decisions, never secrets: no tokens, keys, customer data or revenue
figures. To keep it out of git, the agent writes `CONTEXT.local.md` instead and asks you
to ignore it.

## The spec

| Section | Contents |
| --- | --- |
| Header | Journey, impact, where the current state came from, platform and SDK, span delivery (Sentry SDK or OpenTelemetry over OTLP), signals, owner |
| 0. Instructions | Rules for the implementing agent: only the numbered requirements, exact names, listed APIs only |
| 1. Why this journey | The consequence if it breaks, and the questions it answers, in your order |
| 2. Spans | Each span, its step and whether it is present or missing |
| 3. Attributes | Each attribute, its type, role and allowed values |
| 3b. Logs and metrics | Only for the signals you chose |
| 4. Requirements | One per missing item, each naming the questions it answers |
| 5. SDK reference | The exact calls for your platform, taken from Sentry's current docs or the OpenTelemetry APIs already in your code |
| 6. Do not use | Deprecated APIs and what replaces them |
| 7. Acceptance criteria | One query per question |
| 8. Out of scope | What the change must not touch |
| 9. Open questions | Everything you did not settle, never guessed |

## The journey model

| Part | What it records | Rules |
| --- | --- | --- |
| Start | Where a run begins | One span per run when the run is one request or one page |
| Steps | Where time goes and where runs stop | One span per step, named `<journey>.<step>` |
| Outcome | Whether it succeeded | A string such as `completed`, `failed`, `rejected`, never a true or false |
| Failure reason | Why it failed | A coded value, such as your service's own error codes, never an error message |
| Value | What it was worth | A number, with its unit |
| Segment | For whom | A few known values, such as plan or platform, never a user ID |
| Run ID | Which spans belong to the same run | Ties requests and pages together; never derived from a secret |

Journeys that span several requests or pages get extra requirements:

- **Several requests to a server** (sign up, then confirm from an email link): each request
  has its own step span carrying the run ID, and the last step's span carries the outcome.
- **Several pages in a browser:** the traces are linked
  (`linkPreviousTrace: "session-storage"`), sampled together
  (`consistentTraceSampling: true`), and carry a flow ID.
- **Abandonment** (the user never clicked the link) cannot be recorded, because no request
  arrives. It is measured instead: runs that started and never reached the last step.

## Checks

The agent checks each journey against these before writing the spec. Only failed checks
become requirements.

| ID | Check |
| --- | --- |
| J1, J2 | The start and the last step are recorded |
| J3, J4 | Every step is recorded, with no gap between recorded steps |
| J5 | No span name differs from a step name only in spelling |
| J6, J7 | The outcome is recorded, as a string |
| J8 | Failures carry a coded reason |
| J9, J10 | The value is recorded, as a number |
| J11 | A segment is recorded |
| J12, J13 | The run ID is recorded, and set by your code |
| J14 | Multi-page journeys link their traces and sample them together |
| J15 | Rejections before the handler (rate limits, captcha, invalid state) are recorded |
| J16 | No name or value is one Sentry's data scrubbing would remove |
| J17 | Failures reach Issues, grouped by coded reason |
| J18, J19 | Failure logs and journey metrics, when you chose them |

## Naming rules

- Attributes are prefixed by the journey's business name: `signin.outcome`,
  `checkout.failure_reason`.
- Sentry's default data scrubbing replaces values with `[Filtered]` when the attribute name
  or the value contains `password`, `secret`, `passwd`, `api_key`, `apikey`, `auth`,
  `credentials`, `mysql_pwd`, `privatekey`, `private_key`, `token` or `bearer`. The skill
  avoids them: `signin.outcome`, not `password_signin.outcome`.
- Span names stay generic. IDs, URLs and messages go in attributes.

## In Sentry

Only with your approval, after you have seen the plan:

| Object | Contents |
| --- | --- |
| Dashboard | One widget per question in your order, plus route health and open issues from your existing data |
| Saved queries | One Explore query per question |
| Monitors | Created through `sentry-create-alert`, with starting thresholds from your baseline and routing to the owner |

## Data handling

- The skill runs inside your coding agent. Your code is read by that agent's model, under
  your agreement with its provider.
- Sentry data is read through the Sentry MCP server, with your own Sentry sign-in.
- Nothing is sent anywhere else by the skill.
