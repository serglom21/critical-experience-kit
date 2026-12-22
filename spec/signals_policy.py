"""Choose the signal for each fact: spans, errors, logs or metrics.

Mirrors the skill's `signals.md` ("Choosing the signal for each fact"). One signal per
fact, each tied to the ranked question it serves. This replaces the older policy that
added logs and metrics only when sampling was low; sampling is now one input, not the gate.

Pure and deterministic: no LLM, no I/O. `generate.py` supplies the facts so this module
never imports it (no cycle).

Inputs read from the resolved journey (`rj`), all optional:
  signals.declined      list of kinds the person turned down: error | log | metric
  signals.log_rejected  true when the person wants a log line for rejected runs too
  existing_signals      {"loggers": [...], "metrics": [...]} found by the code scan, reused
                        by name instead of adding a second one
"""
from __future__ import annotations

KINDS = ("error", "log", "metric")
MAX_METRICS = 3


def _declined(rj: dict) -> set[str]:
    sig = rj.get("signals") or {}
    out = set()
    for k in sig.get("declined") or []:
        k = str(k).strip().lower().rstrip("s")
        if k in KINDS:
            out.add(k)
    return out


def _existing(rj: dict) -> dict:
    ex = rj.get("existing_signals") or {}
    return {"loggers": list(ex.get("loggers") or []), "metrics": list(ex.get("metrics") or [])}


def plan(rj: dict, *, fails: set[str], rate: float | None, triageable_failure: bool,
         cross_surface: bool, question_tags: set[str], question_ids: set[str]) -> dict:
    """Return the signal plan for one journey.

    Keys: errors (bool), logs (dict|None), metrics (list[dict]), spans_enough (str|None),
    declined (sorted list), reuse (dict). `metrics` items: name, kind (count|distribution),
    serves (question ids), attribute (for a distribution).
    """
    roles = rj.get("roles") or {}
    outcome = roles.get("outcome") or {}
    failure_reason = (roles.get("failure_reason") or {}).get("attribute")
    mags = [m["attribute"] for m in (roles.get("magnitude") or []) if m.get("attribute")]
    impact = (rj.get("business_impact") or "").strip().lower()
    declined = _declined(rj)
    existing = _existing(rj)
    sig = rj.get("signals") or {}

    # Errors: the coded failure goes to Issues so it groups and alerts. Only for outcomes
    # that mean "failed"; a rejected run is the product working.
    errors = bool(triageable_failure) and "error" not in declined and "Q2" in question_ids

    # Logs: failed always (detail the span cannot hold); rejected only when asked for.
    logs = None
    if "log" not in declined and (triageable_failure or sig.get("log_rejected")):
        logs = {
            "failed": bool(triageable_failure),
            "rejected": bool(sig.get("log_rejected")),
            "reuse": existing["loggers"][:3],
            "serves": ["Q2"] if "Q2" in question_ids else [],
        }

    # Metrics: only for facts a span cannot answer on its own. At most three.
    metrics: list[dict] = []
    if "metric" not in declined:
        if question_tags & {"count"} or "Q1" in question_ids:
            # a counter exists only when exact counts matter beyond what sampled spans give
            if (rate is not None and rate < 1) or cross_surface:
                metrics.append({"name": "<journey>.runs", "kind": "count",
                                "serves": sorted(question_ids & {"Q1", "Q7"})})
        if mags and ("Q6" in question_ids or impact == "critical"):
            if (rate is not None and rate < 1) or impact == "critical":
                metrics.append({"name": "<journey>.value", "kind": "distribution",
                                "attribute": mags[0], "serves": ["Q6"] if "Q6" in question_ids else []})
        if "duration" in question_tags and not cross_surface and "Q4" in question_ids \
                and rate is not None and rate < 1:
            metrics.append({"name": "<journey>.duration", "kind": "distribution",
                            "serves": ["Q4"]})
        metrics = metrics[:MAX_METRICS]

    # Spans are enough: one process, every run sampled, the outcome and the failure
    # reason are on the span, and no ranked question needs exact counts or per-run detail.
    spans_enough = None
    spans_only_note = None
    needs_extra = bool(errors or logs or metrics)
    if not needs_extra:
        if rate is not None and rate >= 1 and not cross_surface and outcome.get("attribute") \
                and failure_reason:
            spans_enough = ("one process, every run is sampled, and the outcome and failure "
                            "reason are on the span")
        else:
            why = []
            if rate is None:
                why.append("the sample rate is not known yet")
            elif rate < 1:
                why.append(f"the sample rate is {rate:g}")
            if cross_surface:
                why.append("the journey crosses several surfaces")
            spans_only_note = ("Spans only for now" + (": " + ", ".join(why) if why else "")
                               + ". Revisit logs and metrics once that is settled.")

    return {
        "errors": errors,
        "logs": logs,
        "metrics": metrics,
        "spans_enough": spans_enough,
        "spans_only_note": spans_only_note,
        "declined": sorted(declined),
        "reuse": existing,
        "critical_set_by_person": impact == "critical",
    }


def companions(p: dict, *, outcome_attr: str | None, failure_attr: str | None,
               corr: str | None, segs: list[str]) -> list[dict]:
    """Flatten a plan into the {kind, rule, why, text} items `_append_api` renders.

    `rule` is "SIG" so these are not hung on a failed CE rule; generate.py emits them as
    their own requirements.
    """
    out: list[dict] = []
    fp = f"`{failure_attr}`" if failure_attr else "the coded failure reason"
    key = f"`{corr}`" if corr else "the correlation key"
    if p["errors"]:
        out.append({
            "kind": "error", "rule": "SIG", "serves": ["Q2"],
            "why": "Issues group by coded reason.",
            "text": (f"When the run fails, also call `Sentry.captureException` / "
                     f"`sentry_sdk.capture_exception`. Fingerprint and tag with the coded {fp}; "
                     f"the exception message is not the grouper. Attach {key} on the scope. "
                     "This does not replace the span attribute."),
        })
    lg = p["logs"]
    if lg:
        when = "failed runs" + (" and rejected runs" if lg["rejected"] else "")
        reuse = ""
        if lg["reuse"]:
            reuse = (" The code already logs through " + ", ".join(f"`{n}`" for n in lg["reuse"])
                     + "; add the fields there instead of a new logger.")
        out.append({
            "kind": "log", "rule": "SIG", "serves": lg["serves"],
            "why": "A log holds the detail a span attribute cannot.",
            "text": (f"For {when}, emit one structured log (`Sentry.logger.*` / "
                     "`sentry_sdk.logger.*`; JS needs `enableLogs: true`) with a parameterized, "
                     f"low-cardinality body. Attributes: {key}, the step id, {fp}. No PII and no "
                     f"raw provider payload. Do not log happy-path runs.{reuse}"),
        })
    for m in p["metrics"]:
        reuse = ""
        if p["reuse"]["metrics"]:
            reuse = (" The code already counts with " + ", ".join(f"`{n}`" for n in p["reuse"]["metrics"][:3])
                     + "; do not add a second counter for an outcome it already counts.")
        if m["kind"] == "count":
            text = (f"Emit `{m['name']}` with `Sentry.metrics.count` / `sentry_sdk.metrics.count` "
                    "once per run, with the outcome as its only attribute"
                    + (f" (`{outcome_attr}`)" if outcome_attr else "")
                    + f". No run id on the metric: it is an instance id and explodes cardinality.{reuse}")
        else:
            attr = m.get("attribute")
            text = (f"Emit `{m['name']}` with `Sentry.metrics.distribution` / "
                    f"`sentry_sdk.metrics.distribution`"
                    + (f" from `{attr}`" if attr else "")
                    + ". Keep the number numeric, never a string. Attributes: the outcome and "
                      f"low-cardinality segments only.{reuse}")
        out.append({"kind": "metric", "rule": "SIG", "serves": m["serves"],
                    "why": ("A metric keeps the exact run count when spans are sampled."
                            if m["kind"] == "count" and "value" not in m["name"] and "duration" not in m["name"]
                            else "A metric keeps the exact value when spans are sampled."
                            if "value" in m["name"] else
                            "A metric keeps the step duration when spans are sampled."),
                    "text": text})
    return out
