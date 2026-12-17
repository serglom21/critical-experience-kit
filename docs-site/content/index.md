---
title: Overview
description: What the sentry-instrument-journeys skill does, what you get from it, and the steps it walks through.
order: 1
---

# Instrument business journeys with Sentry

`sentry-instrument-journeys` is a skill for AI coding agents. It finds the flows your
business depends on — sign-up, checkout, provisioning, payments — and instruments them in
Sentry so you can follow every run from start to finish: how it ended, why it failed, and
what it was worth.

Automatic instrumentation records requests and queries. It does not know where a checkout
starts, which steps it has, or whether it succeeded. This skill adds that layer, in your
own coding agent, through a conversation with you.

## What you get

For each journey you choose:

| Output | What it is |
| --- | --- |
| A brief | One page for the people who asked: what Sentry shows about the journey today, the questions you will be able to answer, and the query for each. No code. |
| A spec | The instrumentation requirements, each traced to one of your questions, written for the agent that implements it. |
| The change | On request, the agent implements the spec in your code and checks that the data arrives in Sentry. |
| A dashboard | Optional: one widget per question, plus saved queries and monitors, created in your Sentry organization after you approve the plan. |

The files live in `.agents/journeys/` in your repository, next to a context file that
records your goals and decisions for the next run.

## How it works

The skill walks through eight steps. You make every business decision; the agent does the
reading, checking and writing.

1. **Scope and context.** The agent detects your platform, Sentry SDK and any
   OpenTelemetry tracer, reads `.agents/journeys/CONTEXT.md` if it exists, and asks about
   your goals.
2. **Candidates.** It reads your tests, analytics events, docs and code, and proposes
   journeys with a cited file, line and function for each step, plus what Sentry shows
   about each one today.
3. **Your choices.** You choose up to three journeys, set an impact level for each, pick
   the questions you want answered, and decide which signals to use.
4. **Baseline.** It reports what your existing Sentry data says about each journey —
   volume, failure rate, latency, open issues — and what it cannot tell you.
5. **Brief and spec.** It writes both, with only what is missing.
6. **Implementation.** On request, one journey at a time.
7. **Verification.** It runs the journey, including a failing path, and confirms the data
   in Sentry.
8. **Dashboards.** Optional: a dashboard, saved queries and monitors.

Impact levels mean:

| Level | Meaning |
| --- | --- |
| Critical | Needs an immediate response |
| Important | Fix within a day |
| Normal | Fix in the normal course of work |

## Signals

| Signal | Used for | When |
| --- | --- | --- |
| Spans | Each run's steps, timing and outcome | Always |
| Errors | Failures that need a code fix, grouped by cause | For `failed` outcomes |
| Logs | The detail of one failure | Only if you opt in and your plan has room |
| Metrics | Exact counts and values for every run | Only if you opt in and your plan has room |

The agent never adds logs or metrics by default. It shows what it found in your Sentry
organization (whether they are in use, whether any data is dropped for quota) and asks.

## Principles

- **Your decisions stay yours.** The agent proposes journeys; you choose them, set their
  impact and decide what counts as success.
- **Ranked by consequence, not traffic.** A rare refund can matter more than a frequent
  health check.
- **Cited, not guessed.** Every proposed step names the code the agent read.
- **Only what is missing.** What Sentry already receives is left alone.
- **Your code stays with your agent.** The skill runs in your coding agent, under your
  agreement with its model provider. Sentry data comes from the Sentry MCP server.

## Next

[Install the skill](/install), then [run it](/run).
