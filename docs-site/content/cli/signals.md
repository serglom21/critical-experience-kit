---
title: Choosing signals
description: Which of spans, errors, logs and metrics a generated spec asks for, and why.
order: 4
---

# Choosing the signal for each fact

Which of spans, errors, logs and metrics a generated spec asks for. Mirrors the "Choosing the
signal for each fact" section of the `sentry-instrument-journeys` skill, and is implemented in
`spec/signals_policy.py`. Deterministic; no LLM. `sentry-cex` still emits no application code.

The seven-role grammar is unchanged. These products are *implementations* of a role, not new
roles. The default is always the **span plus attribute** the spec already asks for. Anything
beyond that must be tied to a ranked question (`spec/questions.py`): one signal per fact, each
saying which question it serves.

This replaces an earlier policy that added logs and metrics only when the sample rate was below
5%. Sampling is now one input, not the gate.

## Errors: `Sentry.captureException` / `sentry_sdk.capture_exception`

Implements *failure reason* as something Issues can triage.

**When** all of: the journey has a failed outcome (a non-success that is not only
`abandoned`, `cancelled` or `rejected`); Q2 (why do they fail) is among the questions; the person
did not decline errors.

Fingerprint and tag with the coded failure reason, attach the correlation key on the scope. The
exception message is not the grouper. Never as a substitute for the span attribute.

## Logs: `Sentry.logger.*` / `sentry_sdk.logger.*`

Implements failure detail a span attribute cannot hold.

**When:** failed runs always. Rejected runs only when the person set `signals.log_rejected`, or
when the log adds a reason the span lacks. Not declined.

Body parameterized and low-cardinality; attributes are the correlation key, step id and coded
reason. No PII, no raw provider payload. JS needs `enableLogs: true`; Python logs are on by
default. Never every happy-path run. If the scan found an existing logger, the spec says to add
the fields there instead of a second one.

## Metrics: `Sentry.metrics.count` / `distribution`

Implements a fact spans cannot answer on their own. **At most three** per journey, named
`<journey>.runs`, `<journey>.value`, `<journey>.duration`. JS SDK 10.25 or newer; Python
`sentry-sdk` 2.44 or newer. Never an id as an attribute, never a stringified number, never the
removed v9 `Sentry.metrics.increment`.

| Metric | When |
| --- | --- |
| `<journey>.runs` (count) | Q1 or Q7 is asked, and spans cannot count exactly: the sample rate is known and below 1, or the journey crosses surfaces |
| `<journey>.value` (distribution) | A magnitude attribute exists, Q6 is asked or the person set the journey `critical`, and the sample rate is below 1 or the journey is `critical` |
| `<journey>.duration` (distribution) | Q4 is asked, the journey is single-surface and the sample rate is known and below 1 |

If the code already counts an outcome (found by the scan), the spec says so and forbids a second
counter for it.

## Spans are enough

Said, with the reason, only when true: one process, a **known** sample rate of 1, and the outcome
and failure reason on the span. If the sample rate is unknown the spec says "spans only for now"
and names what to revisit once it is known. It never claims more than it can see.

## Who decides

- **Critical** counts only when a person set it. It is never inferred.
- **Declined** signals (`signals.declined` in `journeys.yaml`) are respected and recorded in the
  spec header.
- Logs and metrics spend quota and touch privacy, so `CONTEXT.md` records them as proposals that
  need a name and a date. A tool cannot supply either.
