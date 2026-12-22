"""The files that sit next to a spec: BRIEF, DASHBOARD.json, HANDOFF, CONTEXT.

Same formats as the skill (`sentry-instrument-journeys`), so a team can start with
either tool and the files mean the same thing. Pure functions over a small context dict;
nothing here reads the repo or calls Sentry. The CLI writes the dashboard *plan*; it
cannot create the dashboard (that needs the Sentry MCP or the API), and the file says so
through `status: "planned"`.

`ctx` (built by generate.journey_ctx):
  jid, name, first, terminal, spans[list], outcome, reason, corr, value, segs[list],
  sample_rate, owner, impact
"""
from __future__ import annotations

import json
from datetime import date

SANDBOX_PLACEHOLDER = "NO SANDBOX NAMED"
BUILT_WITH = "Built with sentry-cex."


def _num(attr: str) -> str:
    """Numeric custom attributes are written tags[name,number] in aggregates and filters."""
    return f"tags[{attr},number]"


def queries(ctx: dict, qs: list[dict]) -> list[dict]:
    """One query per ranked question, in the person's order. Same names as the spec."""
    j, term, first = ctx["jid"], ctx["terminal"], ctx["first"]
    oc, rs = ctx.get("outcome"), ctx.get("reason")
    out: list[dict] = []
    for q in qs:
        qid = q["id"]
        row = {"id": qid, "question": q["text"], "where": "Explore → Traces",
               "query": None, "group": None, "agg": "count()", "answerable": True, "note": ""}
        if qid == "Q1":
            row.update(query=f"span.name:{term}", group=[oc] if oc else [],
                       answerable=bool(oc), note="" if oc else "needs an outcome attribute")
        elif qid == "Q2":
            row.update(query=f"span.name:{term}" + (f" !{oc}:completed" if oc else ""),
                       group=[rs] if rs else [], answerable=bool(rs and oc),
                       note="" if (rs and oc) else "needs an outcome attribute and a coded failure reason")
        elif qid == "Q3":
            row.update(query=f"span.name:{j}*", group=["span.name"])
        elif qid == "Q4":
            row.update(query=f"span.name:{j}*", group=["span.name"], agg="p95(span.duration)")
        elif qid == "Q5":
            seg = (q.get("dimension") or (ctx["segs"][0] if ctx.get("segs") else None))
            row.update(query=f"span.name:{term}", group=([oc] if oc else []) + ([seg] if seg else []),
                       answerable=bool(seg), note="" if seg else "needs a segment attribute")
        elif qid == "Q6":
            v = ctx.get("value")
            row.update(query=f"span.name:{term}" + (f" !{oc}:completed" if oc else ""),
                       agg=f"sum({_num(v)})" if v else "sum(<value attribute>)",
                       answerable=bool(v), note="" if v else "needs a numeric value attribute")
        elif qid == "Q7":
            row.update(query=f"span.name:{first}", group=[],
                       note="compare with the count on the terminal span; exact only if runs are sampled together")
        elif qid == "Q8":
            row.update(query=f"span.name:{term} {oc}:failed" if oc else f"span.name:{term}",
                       group=["release"])
        else:
            row.update(query=f"span.name:{j}*", group=[], answerable=False,
                       note="custom question: the team names the attribute it needs")
        out.append(row)
    return out


def _qline(r: dict) -> str:
    g = f", grouped by {', '.join(f'`{x}`' for x in r['group'])}" if r["group"] else ""
    return f"`{r['agg']}` where `{r['query']}`{g}"


def acceptance(ctx: dict, qs: list[dict]) -> list[dict]:
    """§7 lines: one checkable query per ranked question."""
    out = []
    for r in queries(ctx, qs):
        if not r["answerable"]:
            text = f"{r['id']} ({r['question']}) cannot be checked yet: {r['note']}."
        else:
            text = f"{r['id']}. {r['question']} Run {_qline(r)} in Explore → Traces and expect rows."
        out.append({"id": f"AC-{r['id']}", "text": text})
    return out


def widgets(ctx: dict, qs: list[dict], plan: dict) -> list[dict]:
    """One widget per asked question, in order; plus log/metric widgets when planned."""
    j, term, first = ctx["jid"], ctx["terminal"], ctx["first"]
    oc, rs, v = ctx.get("outcome"), ctx.get("reason"), ctx.get("value")
    ws: list[dict] = []

    def add(title, display, wtype, qid, text, aggs, query, group=None, sort=None):
        w = {"title": title, "displayType": display, "widgetType": wtype,
             "description": f"{qid}. {text}" if qid else text,
             "aggregates": aggs, "query": query, "groupBy": group or []}
        if sort:
            w["sort"] = sort
        ws.append(w)

    for q in qs:
        qid, text = q["id"], q["text"]
        if qid == "Q1" and oc:
            add("Runs by outcome", "area", "spans", qid, text, ["count()"], f"span.name:{term}", [oc])
            add("Failed runs", "big_number", "spans", qid, text, ["count()"], f"span.name:{term} {oc}:failed")
        elif qid == "Q2" and rs:
            add("Failure reasons", "categorical_bar", "spans", qid, text, ["count()"],
                f"span.name:{term}" + (f" !{oc}:completed" if oc else ""), [rs])
        elif qid == "Q3":
            add("Runs per step", "categorical_bar", "spans", qid, text, ["count()"], f"span.name:{j}*", ["span.name"])
        elif qid == "Q4":
            add("Slowest steps", "table", "spans", qid, text, ["p95(span.duration)", "count()"],
                f"span.name:{j}*", ["span.name"], "-p95(span.duration)")
        elif qid == "Q5":
            seg = q.get("dimension") or (ctx["segs"][0] if ctx.get("segs") else None)
            if seg and oc:
                add("Outcome by segment", "line", "spans", qid, text, ["count()"], f"span.name:{term}", [oc, seg])
        elif qid == "Q6" and v:
            add("Value lost", "big_number", "spans", qid, text, [f"sum({_num(v)})"],
                f"span.name:{term}" + (f" !{oc}:completed" if oc else ""))
        elif qid == "Q7":
            add("Runs started", "big_number", "spans", qid, text, ["count()"], f"span.name:{first}")
            add("Runs finished", "big_number", "spans", qid, text, ["count()"], f"span.name:{term}")
        elif qid == "Q8" and oc:
            add("Runs by release", "line", "spans", qid, text, ["count()"], f"span.name:{term} {oc}:failed", ["release"])
    lg = plan.get("logs")
    if lg and rs:
        add("Failure logs", "table", "logs", "Q2" if "Q2" in lg.get("serves", []) else "",
            "Failure detail from logs.", ["count()"], f"severity:[warn,error] has:{rs}", [rs])
    for m in plan.get("metrics", []):
        name = m["name"].replace("<journey>", j)
        if m["kind"] == "count":
            add("Exact runs by outcome", "area", "tracemetrics", (m["serves"] or [""])[0],
                "Every run counted, not sampled.", [f"sum(value,{name},counter,none)"], "", [oc] if oc else [])
        elif "value" in name:
            add("Value by outcome", "line", "tracemetrics", (m["serves"] or [""])[0],
                "Exact value, not sampled.", [f"sum(value,{name},distribution,none)"], "", [oc] if oc else [])
        else:
            add("Time to complete", "line", "tracemetrics", (m["serves"] or [""])[0],
                "Run duration.", [f"p95(value,{name},distribution,millisecond)"], "")
    # layout: two per row, six columns wide, three high
    for i, w in enumerate(ws[:30]):
        w["layout"] = {"x": (i % 2) * 3, "y": (i // 2) * 3, "w": 3, "h": 3}
    return ws[:30]


def dashboard_json(ctx: dict, qs: list[dict], plan: dict) -> dict:
    return {
        "journey": ctx["jid"],
        "spec": f"{ctx['jid']}-SPEC.md",
        "status": "planned",
        "dashboard_url": None,
        "unresolved": ["organizationSlug", "projectSlugs", "environments"],
        "dashboard": {
            "title": f"{ctx['name']} journey",
            "intent": "permanent",
            "period": "14d",
            "environments": [],
            "projectSlugs": [],
            "widgets": widgets(ctx, qs, plan),
        },
    }


def dashboard_text(ctx: dict, qs: list[dict], plan: dict) -> str:
    return json.dumps(dashboard_json(ctx, qs, plan), indent=2) + "\n"


def monitors_plan(ctx: dict, plan: dict) -> list[str]:
    """Plain lines for spec §10: what to watch, never a threshold invented without data."""
    term, oc = ctx["terminal"], ctx.get("outcome")
    owner = ctx.get("owner") or "owner not set"
    watch = (f"failed runs: `count()` of `span.name:{term} {oc}:failed`" if oc
             else f"runs of `{term}`")
    for m in plan.get("metrics", []):
        if m["kind"] == "count":
            watch = f"`{m['name'].replace('<journey>', ctx['jid'])}` with outcome `failed`"
    return [f"Watch {watch}.",
            "Starting threshold: a proposal to set from the last 30 days of data, for example "
            "failed runs above twice the daily average. No data exists yet, so none is given here.",
            f"Route to: {owner}.",
            "The team creates the monitor with `sentry-create-alert`; this spec does not."]


def brief_md(ctx: dict, qs: list[dict], recorded: bool, plan: dict, deferred_notes: list[str],
             status_date: str | None = None) -> str:
    sig = ["spans"] + (["errors"] if plan.get("errors") else []) + (["logs"] if plan.get("logs") else []) \
        + (["metrics"] if plan.get("metrics") else [])
    rows = queries(ctx, qs)
    L = [f"# {ctx['name']}: what you can answer\n",
         f"Impact: {ctx.get('impact') or 'not set'} · Owner: {ctx.get('owner') or 'not set'} · "
         f"Signals: {', '.join(sig)}",
         f"Dashboard: planned in {ctx['jid']}-DASHBOARD.json (spec §10)\n",
         "## Today",
         "Not measured by this tool. `sentry-cex` reads the code and, when given, a Sentry "
         "snapshot; it does not query Sentry for a baseline. Run the baseline step of the "
         "skill, or record numbers here by hand.\n",
         "## After this ships",
         "| # | Question | Where to look | Query |", "| --- | --- | --- | --- |"]
    for r in rows:
        q = _qline(r).replace("|", "\\|") if r["answerable"] else f"not yet: {r['note']}"
        L.append(f"| {r['id']} | {r['question']} | {r['where']} | {q} |")
    L += ["", "## Not covered"]
    notes = list(deferred_notes)
    if not recorded:
        notes.append("No ranked questions were recorded, so the starter set above is assumed. "
                     "Run `sentry-cex review` to set the questions that matter.")
    for r in rows:
        if not r["answerable"]:
            notes.append(f"{r['id']}: {r['note']}.")
    if plan.get("spans_enough"):
        notes.append("Logs and metrics were not proposed: spans are enough (" + plan["spans_enough"] + ").")
    elif plan.get("spans_only_note"):
        notes.append("Logs and metrics were not proposed. " + plan["spans_only_note"])
    L += [f"- {n}" for n in notes] or ["Nothing left out."]
    L += ["", "## Status", f"specced on {status_date or date.today().isoformat()} by sentry-cex; "
          "the team updates this when they ship.", ""]
    return "\n".join(L)


HANDOFF_BODY = """Implement the journey spec at `.agents/journeys/{jid}-SPEC.md`, and only that.
Read the whole spec first, including section 0 (instructions for the implementer),
section 7 (acceptance criteria) and section 9 (open questions).

Before you change anything:

1. Read this repository's own guidance (AGENTS.md, CLAUDE.md, CONTRIBUTING, lint and
   test configuration) and follow it.
   Where it conflicts with the spec, or with this prompt, the repository's guidance wins
   on how to do the work.
   If the conflict is about what the spec requires, stop and report it; do not pick a
   side.
2. Check that the spec still matches the code.
   For each file and line the spec cites, open it and confirm the code is still there.
   If a cited location has moved or changed, find the new one and say so.
   If you cannot find it, stop and ask.
3. Run the existing tests once, so you know what was already failing.

While you work:

- Implement only the numbered requirements in section 4, one at a time.
  Leave everything the spec marks as already present untouched.
- Use span names and attribute keys exactly as written.
  A misspelled key produces no error and no data.
- Use only the APIs in section 5 and avoid those in section 6.
- If the spec names a correlation key, check where each span gets its value: read where
  the variable is assigned and confirm every span uses the same identifier (a request ID
  and a record ID are different identifiers, whatever they are called).
  If they differ, stop and report it.
- If a span the spec asks you to add already exists under another name, do not add a
  second one; stop and report it.
- Never put an ID, URL, email or free text in a span name or operation.
- Instrumentation must not change behavior.
  Keep control flow, return values and thrown errors as they are, rethrow anything you
  catch, and make sure a failure in a Sentry call cannot break the journey.
- If a requirement has no clear place in the code, or it depends on an item in section 9
  marked NEEDS CLARIFICATION, stop and ask.
  Do not guess a name, a location or a value.
- If the repository holds more than one service or package, change only the one the spec
  names.
- If a requirement changes what the SDK does by default (a dropped status code, a sample
  rate, a filter), do not assume the option you would set is the one that applies.
  Follow the spec's check for it, and report what you observed.

Verification:

- Verify only against the sandbox the spec names: {sandbox}.
  Never trigger a real effect (a payment, an email, a deploy), and never use production
  credentials or a production DSN.
- Do the checks in section 7 that can run locally.
  Say plainly which ones you could not run, and leave those for the team to check after
  deploy.
- If the spec asks for an automated test, add it, and show that it fails without your
  change.

Finish:

- Work on a branch and leave a pull request for the code owners to review.
  Do not push to the main branch, merge, or deploy.
  Have the owners named in the spec review any change to code that moves money or
  identity.
- Do not set `business_impact` or any attribute the spec does not list.
- Report each requirement with the file and line that implements it, which checks you
  ran and their result, what you could not run, and anything you stopped on.
"""


def handoff_md(jid: str, sandbox: str | None) -> str:
    return HANDOFF_BODY.format(jid=jid, sandbox=sandbox or SANDBOX_PLACEHOLDER)


def context_md(entries: list[dict], today: str | None = None) -> str:
    """A fresh CONTEXT.md. Decisions that spend quota or touch privacy (logs, metrics)
    are recorded as proposals: the file format wants a name and a date for those, and a
    tool cannot supply either."""
    today = today or date.today().isoformat()
    L = ["# Journey context\n", "## Sentry",
         "- Organization: not set", "- Project per surface: not set",
         "- Production environment: not set", "- Trace sample rate seen: not recorded\n",
         "## Goals", "- Not recorded. Add what the team wants to see, in their words.\n",
         "## Signals",
         "- Spans: yes",
         "- Errors: proposed by sentry-cex for failed runs; not confirmed",
         "- Logs: not decided: proposed by sentry-cex; needs a name and a date",
         "- Metrics: not decided: proposed by sentry-cex; needs a name and a date\n",
         "## Conventions", "- Not recorded.\n", "## Owners"]
    for e in entries:
        L.append(f"- {e['id']}: {e.get('owner') or 'not set'}")
    L += ["", "## Journeys", "| Journey | Impact (set by) | Spec | Dashboard | Status |",
          "| --- | --- | --- | --- | --- |"]
    for e in entries:
        imp = e.get("impact")
        by = f"{imp}, set by a person" if imp else "not set"
        L.append(f"| {e['id']} | {by} | .agents/journeys/{e['id']}-SPEC.md | none | "
                 f"specced on {today}; the team updates it when they ship |")
    return "\n".join(L) + "\n"
