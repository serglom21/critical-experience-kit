---
title: Troubleshooting
description: Fixes for common problems — the skill not loading, the Sentry MCP not connected, filtered values, OpenTelemetry metrics — and answers to common questions.
order: 5
---

# Troubleshooting

## The agent doesn't use the skill

- Check the skill is where your agent looks: for OpenCode, `.opencode/skills/` in the
  project or `~/.config/opencode/skills/`; for Claude Code, the folder passed to
  `--plugin-dir`.
- Start a new session after installing or updating it.
- Ask for it by name: `Use the sentry-instrument-journeys skill to find journeys in this
  app.` In OpenCode you can also write `@sentry-instrument-journeys`.

## The Sentry MCP isn't connected

The skill still works from the code, but without a baseline.
Connect it and sign in: `/mcp` in Claude Code, `opencode mcp auth sentry` in OpenCode, or
see Sentry's [MCP setup guide](https://docs.sentry.io/product/sentry-mcp/) for other
agents.

## Values show as `[Filtered]` in Sentry

Sentry's default data scrubbing removed them, because the attribute name or value contains
a word such as `password`, `auth` or `token`. Rename the attribute (the skill's check J16
should prevent this in new specs), or map the value to a code without those words. The
full list is on [What it produces](/outputs#naming-rules).

## Metrics with OpenTelemetry

Sentry accepts OpenTelemetry traces and logs over OTLP, but not metrics. If your
application sends traces over OTLP and you want metrics, add the Sentry SDK alongside for
metrics, or leave them out. The agent asks which.

## A journey spans several requests or pages

That's expected. Each request gets its own step span carrying the run ID, and the last
step records the outcome. In the browser, traces are linked across pages. See
[the journey model](/outputs#the-journey-model).

## The agent suggested logs or metrics

It only suggests them when they help that journey (a sample rate below 100%, a Critical
journey, failures that need detail), and only adds them if you say yes. Both use quota on
your plan.

## Questions

**Does the agent decide which journeys matter?** No. It proposes and shows evidence; you
choose the journeys and set their impact.

**Does it change my code?** No. The skill only writes files in `.agents/journeys/`. Your
engineers implement the spec.

**Does it create anything in my Sentry organization?** Only the journey dashboard, and
only if you ask, after it shows the dashboard file it will create it from. Everything else it reads. The
spec also plans saved queries and monitors, which your team creates.

**Will it implement the spec if I ask?** No. The skill ends at the spec by design. Point
your own coding agent at the spec file, for example "Implement
`.agents/journeys/<journey>-SPEC.md` and verify it, sandbox only", or hand it to your
engineers. The change goes through your normal review.

**Where does my code go?** To your coding agent's model, as with any other task you give
it. The skill sends nothing anywhere else.

**Can I run it again later?** Yes. It reads `.agents/journeys/CONTEXT.md` and continues
from your earlier decisions.
