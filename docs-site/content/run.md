---
title: Run it
description: What to ask, what the agent asks you at each step, and how to answer — from first prompt to a finished spec.
order: 3
---

# Run it

The skill is a conversation. You start it with a request; the agent does the reading and
asks you for the decisions only you can make.

<video class="walkthrough" controls preload="metadata" poster="/media/run-walkthrough-poster.jpg" src="/media/run-walkthrough.mp4" aria-label="Walkthrough of a Run it session, from the first prompt to a dashboard"></video>

*Walkthrough (about two and a half minutes, no sound): installing the skill, then the steps below on an illustrative app. The repository, file names and numbers are made up. The install commands are the ones on the [Install](/install) page. The last scenes show the customer's own coding agent implementing the spec the skill wrote, then the pull request and the dashboard: the skill itself stops at the spec.*

## Start

Open your agent in the application's folder and ask one of these:

| You want | Ask |
| --- | --- |
| Help choosing what to track | `Which user flows in this app should we track in Sentry?` |
| One journey you already know | `Instrument our checkout so we can see where it fails` |
| To continue earlier work | `Refine the sign-up journey spec` |

## What the agent asks, and how to answer

### 1. Goals and constraints

The agent detects your platform, SDK and tracer, then asks one question about what you
want from this and any constraints (data that must never be sent, regions, naming rules).
Answer in your own words: "know within minutes when sign-up breaks" is a good answer.

If your application already uses OpenTelemetry, it also asks how spans should reach
Sentry: keep OpenTelemetry and send its traces over OTLP, or add the Sentry SDK. Keeping
OpenTelemetry avoids running two tracers.

### 2. Which journeys

You get a table of candidates: what breaks if each one fails, its steps with the code
they come from, and what Sentry shows today (failure rate, open issues). Choose up to
three and give each an impact level: Critical, Important or Normal.

Three keeps each change focused. Ask for more if you want more.

### 3. Which questions

For each journey, pick and rank the questions you want answered. The starter set:

| # | Question |
| --- | --- |
| Q1 | How many runs completed, failed or were rejected, per day? |
| Q2 | Why did they fail? |
| Q3 | Where do runs stop? |
| Q4 | Which step is slow? |
| Q5 | Is it worse for some users? (name the dimension: plan, platform, region…) |
| Q6 | What did failures cost? |
| Q7 | How many never finish? |
| Q8 | Did a release make it worse? |

Add your own. The questions decide what gets instrumented: an attribute nobody asked for
stays out.

### 4. Steps, outcomes and run IDs

Confirm the steps and their order, the outcome values (for example `completed`, `failed`,
`rejected`), which of them count as success, and the ID that ties one run together across
requests or pages. If you don't know an answer, say so; it is listed as an open question
instead of guessed.

### 5. Signals

Spans are always used, and errors are added for failures that need a code fix. For logs
and metrics, the agent shows what it found (whether they are in use, whether data is being
dropped for quota) and asks separately for each. Say yes only if your plan has room for
them.

### 6. Review the baseline, brief and spec

The agent shows what your existing data says about each journey, then writes the brief and
the spec to `.agents/journeys/`. Read the brief first: it is the short version. Check the
open questions at the end of the spec.

### 7. The dashboard (optional)

The skill has already saved the dashboard as `.agents/journeys/<journey>-DASHBOARD.json`
next to the spec. It offers once to create the journey dashboard from that file. It looks
for an existing one first, shows the file as exactly what it will create, and creates it
only after your yes. Later changes go into the file first, then to Sentry.
This step needs write access to dashboards. It is the only thing the skill creates in
Sentry; the widgets fill in once the code ships.

### 8. Hand over the spec

The skill stops here. Nothing has been implemented or run. Point your own coding agent at
the spec, for example "Implement `.agents/journeys/<journey>-SPEC.md` and verify it,
sandbox only", or give it to your engineers. They implement the numbered requirements and
check them with the spec's "How to verify", which uses a sandbox only. Saved queries and
monitors are planned in section 10 for your team to create (monitors through the
`sentry-create-alert` skill).

## Tips

- **Answer once, reuse.** Your answers go to `.agents/journeys/CONTEXT.md`. The next run
  reads it and does not ask again.
- **Someone can prepare the context file.** A teammate, or a Sentry Solutions Engineer
  working with you, can write goals, questions and the signals decision there before you
  run the skill.
- **Existing specs are re-checked.** Specs already in `.agents/journeys/` are treated as
  earlier work to verify against the current code, not as instructions.
- **The spec is the code-side output.** The skill never touches your code. Whoever
  implements the spec, your engineers or your own agent, opens a pull request you review
  like any other change.
