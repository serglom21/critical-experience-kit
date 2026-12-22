#!/usr/bin/env python3
"""
Interactive review of proposed journeys.

`sentry-cex discover` cannot set `business_impact` or decide which candidates matter —
those are human-owned. Editing YAML to express that was the friction: people
skipped it, then `sentry-cex report` spec'd junk like a `web` directory.

This stage writes the same `journeys.yaml` a hand-edit would, via a local HTML
page (stdlib http.server, bind 127.0.0.1 only) or `--apply` JSON for tests and
non-browser environments. The page asks an engineer to pick 2–3 customer
flows and set how painful an outage is. Evidence sits above a Today/After
sketch that shows why an error on a lone request is hard to debug, and what
the spec adds (one root, a correlation key, ordered steps). Illustrated
errors are labelled as such — never a fabricated incident, duration, or
frequency. It never infers impact and never emits application code.

Usage:
    sentry-cex review                      # open localhost, POST writes yaml + .reviewed
    sentry-cex review --apply decisions.json
    sentry-cex review --stamp              # yaml already edited by hand; just gate report
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

# propose.py refuses these as domains, but a catch-all like `web` still slips
# through when `src/web/` has routes. Default-drop in the UI, never silently.
_GAP = Path(__file__).resolve().parent.parent / "gap"
if str(_GAP) not in sys.path:
    sys.path.insert(0, str(_GAP))
try:
    from propose import NOT_A_DOMAIN as _NOT_A_DOMAIN
except ImportError:
    _NOT_A_DOMAIN = set()

LIKELY_FALSE_POSITIVE = set(_NOT_A_DOMAIN) | {
    "web", "www", "frontend", "backend",
}

IMPACT = ("critical", "important", "normal")
REVIEWED_NAME = ".reviewed"


def _load_yaml(path: Path) -> dict:
    try:
        import yaml  # type: ignore
    except ImportError:
        sys.exit("error: PyYAML is required to review journeys.yaml")
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except Exception as exc:  # noqa: BLE001
        sys.exit(f"error: cannot parse {path}: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("journeys"), list):
        sys.exit(f"error: {path} must be an object with a 'journeys' list")
    return data


def suggest_drop(journey: dict) -> bool:
    jid = (journey.get("id") or "").lower()
    return jid in LIKELY_FALSE_POSITIVE


def dump_journeys(doc: dict) -> str:
    """Write journeys.yaml. Comments explain the human-owned fields; values
    themselves come only from review / hand-edit, never from volume."""
    def q(s: Any) -> str:
        return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'

    L = [
        "# Reviewed. `business_impact` and keep/drop are human-assigned.",
        "# `sentry-cex report` will not run until `sentry-cex review` (or `sentry-cex review --stamp`).",
        "",
        "version: 1",
        "",
        "journeys:",
    ]
    for j in doc.get("journeys") or []:
        L.append(f"  - id: {j['id']}")
        L.append(f"    name: {q(j.get('name') or j['id'])}")
        L.append(f"    source: {j.get('source') or 'discovered:code'}")
        if j.get("confidence"):
            L.append(f"    confidence: {j['confidence']}")
        if j.get("excluded"):
            L.append("    excluded: true")
            if j.get("excluded_reason"):
                L.append(f"    excluded_reason: {q(j['excluded_reason'])}")
        if j.get("business_impact"):
            L.append(f"    business_impact: {j['business_impact']}")
        if j.get("notes"):
            L.append(f"    notes: {q(j['notes'])}")
        if j.get("owner"):
            L.append(f"    owner: {q(j['owner'])}")
        if j.get("sandbox"):
            L.append(f"    sandbox: {q(j['sandbox'])}")
        if j.get("questions"):
            L.append("    questions:  # ranked, most important first")
            for qq in j["questions"]:
                if isinstance(qq, dict):
                    bits = ", ".join(f"{k}: {q(v)}" for k, v in qq.items() if k != "tags" and v)
                    L.append(f"      - {{{bits}}}")
                else:
                    L.append(f"      - {q(qq)}")
        sg = j.get("signals") or {}
        if sg:
            L.append("    signals:")
            if sg.get("declined"):
                L.append("      declined: [" + ", ".join(str(x) for x in sg["declined"]) + "]")
            if sg.get("log_rejected"):
                L.append("      log_rejected: true")
        ex = j.get("existing_signals") or {}
        if ex:
            L.append("    existing_signals:")
            for k in ("loggers", "metrics"):
                if ex.get(k):
                    L.append(f"      {k}: [" + ", ".join(q(x) for x in ex[k]) + "]")
        ck = j.get("correlation_key") or {}
        if ck.get("attribute"):
            L.append("    correlation_key:")
            L.append(f"      attribute: {ck['attribute']}")
            if ck.get("persists_across"):
                L.append("      persists_across: ["
                         + ", ".join(ck["persists_across"]) + "]")
        steps = j.get("steps") or []
        if steps:
            L.append("    steps:")
            for s in steps:
                L.append(f"      - id: {s['id']}")
                if s.get("span_name"):
                    L.append(f"        span_name: {s['span_name']}")
                if s.get("surface"):
                    L.append(f"        surface: {s['surface']}")
                if s.get("impact"):
                    L.append(f"        impact: {s['impact']}")
                if s.get("evidence"):
                    L.append(f"        evidence: {q(s['evidence'])}")
        oc = j.get("outcome")
        if isinstance(oc, dict) and oc.get("attribute") and oc.get("values"):
            L.append("    outcome:")
            L.append(f"      attribute: {oc['attribute']}")
            L.append("      values: [" + ", ".join(str(v) for v in oc["values"]) + "]")
            if oc.get("success_values"):
                L.append("      success_values: ["
                         + ", ".join(str(v) for v in oc["success_values"]) + "]")
            if oc.get("default_value"):
                L.append(f"      default_value: {oc['default_value']}")
        if j.get("magnitude"):
            L.append("    magnitude:")
            for m in j["magnitude"]:
                L.append(f"      - attribute: {m['attribute']}")
                L.append(f"        type: {m['type']}")
                if m.get("unit"):
                    L.append(f"        unit: {m['unit']}")
                if m.get("step"):
                    L.append(f"        step: {m['step']}")
        if j.get("actor_segment"):
            L.append("    actor_segment:")
            for s in j["actor_segment"]:
                L.append(f"      - attribute: {s['attribute']}")
                if s.get("already_available"):
                    L.append("        already_available: true")
        if j.get("needs_clarification"):
            L.append("    needs_clarification:")
            for q_ in j["needs_clarification"]:
                L.append(f"      - {q(q_)}")
        L.append("")
    return "\n".join(L) + "\n"


def _as_list(v) -> list:
    if isinstance(v, str):
        return [s.strip() for s in v.split(",") if s.strip()]
    return list(v) if isinstance(v, list) else []


def _apply_signal_choices(j: dict, item: dict) -> None:
    """Record what the person said about questions and signals. Nothing is inferred:
    a field absent from the payload leaves the journey as it was."""
    if item.get("questions") is not None:
        qs = [x for x in _as_list(item["questions"]) if x]
        if qs:
            j["questions"] = qs
        else:
            j.pop("questions", None)
    declined = item.get("declined_signals")
    log_rej = item.get("log_rejected")
    if declined is not None or log_rej is not None:
        sg = dict(j.get("signals") or {})
        if declined is not None:
            d = [x for x in _as_list(declined) if x]
            sg["declined"] = d
            if not d:
                sg.pop("declined")
        if log_rej is not None:
            sg["log_rejected"] = bool(log_rej)
        j["signals"] = sg
    if item.get("owner"):
        j["owner"] = str(item["owner"])
    if item.get("sandbox"):
        j["sandbox"] = str(item["sandbox"])


def apply_decisions(doc: dict, decisions: dict) -> dict:
    """Mutate journeys from a review payload. Does not invent impact."""
    by_id = {j["id"]: j for j in doc.get("journeys") or [] if j.get("id")}
    payload = decisions.get("journeys")
    if not isinstance(payload, list) or not payload:
        sys.exit("error: review payload needs a non-empty 'journeys' list")
    seen = set()
    for item in payload:
        jid = item.get("id")
        if jid not in by_id:
            sys.exit(f"error: unknown journey id '{jid}'")
        seen.add(jid)
        j = by_id[jid]
        if item.get("keep"):
            impact = item.get("business_impact")
            if impact not in IMPACT:
                sys.exit(
                    f"error: kept journey '{jid}' needs business_impact "
                    f"(critical|important|normal). Nothing in source can set this."
                )
            j["excluded"] = False
            j.pop("excluded_reason", None)
            j["business_impact"] = impact
            _apply_signal_choices(j, item)
            # A human keeping a candidate is a declaration.
            if str(j.get("source") or "").startswith("discovered:"):
                j["source"] = "declared"
            drop_steps = item.get("drop_steps") or []
            if isinstance(drop_steps, str):
                drop_steps = [s.strip() for s in drop_steps.split(",") if s.strip()]
            if drop_steps:
                drop_set = set(drop_steps)
                j["steps"] = [s for s in (j.get("steps") or [])
                              if s.get("id") not in drop_set]
            vals = item.get("outcome_values")
            if isinstance(vals, str):
                vals = [v.strip() for v in vals.split(",") if v.strip()]
            if isinstance(vals, list) and len(vals) >= 2:
                oc = dict(j.get("outcome") or {})
                oc.setdefault("attribute", f"{jid}.outcome")
                oc["values"] = vals
                succ = item.get("success_values")
                if isinstance(succ, str):
                    succ = [v.strip() for v in succ.split(",") if v.strip()]
                if isinstance(succ, list) and succ:
                    oc["success_values"] = succ
                j["outcome"] = oc
        else:
            j["excluded"] = True
            j["excluded_reason"] = item.get("excluded_reason") or "dropped in sentry-cex review"
            j.pop("business_impact", None)
    for jid, j in by_id.items():
        if jid not in seen:
            # Unmentioned candidates stay as they were; report still needs a stamp
            # covering keepers. Treat omission as drop so junk cannot sneak through.
            j["excluded"] = True
            j.setdefault("excluded_reason", "not reviewed — dropped")
            j.pop("business_impact", None)
    return doc


def kept_with_impact(doc: dict) -> list[dict]:
    out = []
    for j in doc.get("journeys") or []:
        if j.get("excluded"):
            continue
        if j.get("business_impact") in IMPACT:
            out.append(j)
    return out


def write_stamp(work: Path, doc: dict, via: str | None = None) -> None:
    kept = kept_with_impact(doc)
    payload = {
        "kept": [j["id"] for j in kept],
        "excluded": [j["id"] for j in doc.get("journeys") or [] if j.get("excluded")],
    }
    if via:
        # Provenance: who asked the person (the page, an agent conversation, a script).
        # The impact itself always came from the person; this records how it was asked.
        payload["reviewed_via"] = str(via)[:80]
    (work / REVIEWED_NAME).write_text(json.dumps(payload, indent=2) + "\n")


def write_review_md(work: Path, doc: dict) -> None:
    L = [
        "# Review before `sentry-cex report`\n",
        "Do not edit this file to set impact — run `sentry-cex review` (browser) or "
        "edit `journeys.yaml` and `sentry-cex review --stamp`.\n",
        "Nothing in source or telemetry can assign `business_impact`. "
        "Health checks dominate traffic; refunds are rare and expensive.\n",
        "## Candidates\n",
    ]
    for j in doc.get("journeys") or []:
        hint = " — likely a directory, not a flow" if suggest_drop(j) else ""
        L.append(f"- `{j.get('id')}` ({j.get('name')}){hint}")
    L.append("\nThen:\n\n```bash\nsentry-cex review\nsentry-cex report\n```\n")
    (work / "REVIEW.md").write_text("\n".join(L))


def expected_name(journey_id: str, step: dict, is_first: bool) -> str:
    """Must match spec/generate.py::expected_name. Copied so intake does not
    import spec — stages stay standalone."""
    if step.get("span_name"):
        return str(step["span_name"])
    sid = str(step.get("id") or "step")
    return journey_id if is_first else f"{journey_id}.{sid}"


def load_traces(work: Path) -> list[dict] | None:
    """Optional recorded trace from Sentry MCP. Not fetched via undocumented
    APIs — the customer (or Cursor) drops JSON next to observed.json."""
    for name in ("mcp-trace.json", "trace.json"):
        path = work / name
        if not path.is_file():
            continue
        try:
            raw = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        spans = _normalize_trace(raw)
        if spans:
            return spans
    return None


def _normalize_trace(raw: Any) -> list[dict]:
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, dict):
        items = raw.get("spans") or (raw.get("data") or {}).get("spans") or []
    else:
        items = []
    out: list[dict] = []
    for s in items:
        if not isinstance(s, dict):
            continue
        sid = str(s.get("span_id") or s.get("id") or s.get("spanId") or "")
        name = str(s.get("description") or s.get("name") or s.get("span.description") or "")
        if not name:
            continue
        parent = s.get("parent_span_id") or s.get("parentSpanId") or s.get("parent")
        data = s.get("data") or s.get("attributes") or {}
        if not isinstance(data, dict):
            data = {}
        out.append({
            "span_id": sid or f"anon-{len(out)}",
            "parent_span_id": str(parent) if parent else "",
            "name": name,
            "op": str(s.get("op") or s.get("span.op") or ""),
            "data": data,
        })
    return out


def load_observed(work: Path) -> dict | None:
    path = work / "observed.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def evidence_kind(evidence: str, source: str) -> str:
    ev = (evidence or "").strip().lower()
    src = (source or "")
    if ev.startswith("span:") or src.startswith("discovered:telemetry"):
        return "sentry"
    return "source"


def _e(s: Any) -> str:
    return html.escape(str(s if s is not None else ""))


def _chip(label: str, kind: str = "") -> str:
    return f'<span class="chip {kind}">{_e(label)}</span>'


def _observed_span_names(observed: dict | None) -> set[str]:
    names: set[str] = set()
    if not observed:
        return names
    for item in observed.get("span_names") or []:
        if isinstance(item, dict) and item.get("name"):
            names.add(str(item["name"]))
        elif isinstance(item, str):
            names.add(item)
    return names


def _span_seen(expected: str, names: set[str], journey_id: str) -> bool:
    if expected in names:
        return True
    # Prefix match on `{id}.` after an exact miss — `checkout.session` covers
    # `checkout.session.authorize` if the scan used a longer name. The root
    # span `checkout` is exact-only so every `checkout.*` does not light it up.
    prefix = expected + "."
    if expected != journey_id:
        return any(n.startswith(prefix) for n in names)
    return False


def _related_attributes(journey: dict, observed: dict | None) -> list[tuple[str, str]]:
    if not observed:
        return []
    jid = str(journey.get("id") or "")
    want: set[str] = set()
    ck = (journey.get("correlation_key") or {}).get("attribute")
    if ck:
        want.add(str(ck))
    oc = (journey.get("outcome") or {}).get("attribute")
    if oc:
        want.add(str(oc))
    for m in journey.get("magnitude") or []:
        if m.get("attribute"):
            want.add(str(m["attribute"]))
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for a in observed.get("attributes") or []:
        if not isinstance(a, dict):
            continue
        key = str(a.get("key") or a.get("name") or "")
        if not key or key in seen:
            continue
        if key in want or (jid and (key == jid or key.startswith(jid + "."))):
            src = str((a.get("attributeSource") or {}).get("source_type") or "unknown")
            seen.add(key)
            out.append((key, src))
    return out


def _sdk_present(observed: dict | None) -> bool | None:
    if not observed:
        return None
    sdk = observed.get("sdk") or {}
    if "any_sdk_present" in sdk:
        return bool(sdk["any_sdk_present"])
    return None


def _is_live(observed: dict | None) -> bool:
    if not observed:
        return False
    prov = observed.get("_provenance") or {}
    blob = json.dumps(prov).lower()
    return "trace-items/attributes" in blob or "merged" in blob or "mcp" in blob


def provenance_banner(observed: dict | None) -> str:
    sdk = _sdk_present(observed)
    if observed is None:
        inner = (
            "<aside class='banner'>"
            "<strong>This pass used</strong> the journey file only — no "
            "<code>observed.json</code>. Recommendations are whatever "
            "<code>sentry-cex discover</code> wrote from source."
            "</aside>"
        )
    elif sdk is False:
        inner = (
            "<aside class='banner warn'>"
            "<strong>This pass used a source scan.</strong> No Sentry SDK in "
            "the tree. Recommendations come from routes and handlers, not from "
            "live traces. Nothing emits these spans yet."
            "</aside>"
        )
    elif _is_live(observed):
        # Say which half came from Sentry: an MCP-only or attributes-only run used
        # to be described as both.
        merged = str((observed.get("_provenance") or {}).get("merged") or "")
        parts = merged.split("live Sentry (", 1)[1].rstrip(")") if "live Sentry (" in merged \
            else "span names and attributes"
        inner = (
            "<aside class='banner live'>"
            "<strong>This pass used source plus live Sentry.</strong> "
            f"From Sentry: {html.escape(parts)}. The rest comes from the code scan. "
            "Heuristics are labelled wherever they appear."
            "</aside>"
        )
    else:
        inner = (
            "<aside class='banner'>"
            "<strong>This pass used a static scan of this repo.</strong> "
            "Span names and attributes are what was written in source, not how "
            "often they run. Counts are not frequencies — we will not show a "
            "percentage."
            "</aside>"
        )
    return (
        "<details class='prov'><summary>Where these candidates came from"
        "</summary>" + inner + "</details>"
    )


def _why_lede(journey: dict) -> str:
    notes = (journey.get("notes") or "").strip()
    if notes:
        return notes
    n = len(journey.get("steps") or [])
    src = journey.get("source") or "discovered:code"
    if src.startswith("discovered:telemetry"):
        return (f"Proposed from Sentry telemetry: {n} step(s) whose span names "
                "look like a flow. Confirm this is a business journey, not noise.")
    if src == "declared":
        return "You (or a previous review) already named this journey."
    return (f"Proposed from source: {n} step(s) from routes or exported "
            "handlers. Confirm this is a business flow, not a directory.")


def _contract_block(journey: dict, observed: dict | None) -> str:
    jid = str(journey.get("id") or "")
    steps = journey.get("steps") or []
    names = _observed_span_names(observed)
    sdk = _sdk_present(observed)
    synthetic = bool(observed and observed.get("_synthetic_counts"))
    now_rows = []
    after_rows = []
    if sdk is False:
        now_rows.append(
            "<p class='empty'>Nothing emits these spans yet — no Sentry SDK "
            "in this repo.</p>"
        )
    elif observed is None:
        now_rows.append(
            "<p class='empty'>No observed.json, so we cannot show what is "
            "already instrumented.</p>"
        )
    for i, step in enumerate(steps):
        exp = expected_name(jid, step, i == 0)
        seen = _span_seen(exp, names, jid)
        sid = _e(step.get("id"))
        exp_e = _e(exp)
        if sdk is not False and observed is not None:
            if seen:
                now_rows.append(
                    f"<li><code>{exp_e}</code> — present"
                    f"{' (from source, not a frequency)' if synthetic else ''}"
                    f"</li>"
                )
            else:
                now_rows.append(
                    f"<li class='missing'><code>{exp_e}</code> — not observed "
                    f"(step <code>{sid}</code>)</li>"
                )
        after_rows.append(
            f"<li>Span <code>{exp_e}</code> on step <code>{sid}</code></li>"
        )
    ck = (journey.get("correlation_key") or {}).get("attribute")
    if ck:
        after_rows.append(
            f"<li>Correlation key <code>{_e(ck)}</code> "
            f"{_chip('Heuristic — confirm', 'heuristic')}</li>"
        )
    oc = journey.get("outcome") or {}
    if isinstance(oc, dict) and oc.get("attribute"):
        vals = oc.get("values") or []
        extra = f" values [{', '.join(_e(v) for v in vals)}]" if vals else ""
        after_rows.append(
            f"<li>Outcome <code>{_e(oc['attribute'])}</code>{extra}</li>"
        )
    for m in journey.get("magnitude") or []:
        after_rows.append(
            f"<li>Magnitude <code>{_e(m.get('attribute'))}</code> "
            f"{_chip('Heuristic — confirm', 'heuristic')} "
            f"(from a field name, not from traffic)</li>"
        )
    rel = _related_attributes(journey, observed)
    attr_now = ""
    if rel:
        bits = []
        for key, src in rel:
            bits.append(
                f"<li><code>{_e(key)}</code> "
                f"{_chip('sentry' if src == 'sentry' else 'user', 'attr')} "
                f"source_type={_e(src)}</li>"
            )
        attr_now = (
            "<p class='sub'>Related attributes already seen</p><ul>"
            + "".join(bits) + "</ul>"
        )
    now_html = "".join(now_rows) if now_rows else "<p class='empty'>None yet.</p>"
    if now_rows and now_rows[0].startswith("<p"):
        now_inner = now_html
    else:
        now_inner = f"<ul>{now_html}</ul>" if now_rows else now_html
    return f"""
<div class="diff">
  <div>
    <h3>Now (current)</h3>
    <p class="sub">What we can already see. Not a source-code diff. We do not
    invent how often this runs.</p>
    {now_inner}
    {attr_now}
  </div>
  <div>
    <h3>If you keep this</h3>
    <p class="sub">The spec will require this telemetry contract. Your coding
    agent implements it from <code>.agents/journeys/</code> after
    <code>sentry-cex report</code>. <strong>sentry-cex does not patch your app.</strong></p>
    <ul>{''.join(after_rows) or '<li>Named spans for each kept step.</li>'}</ul>
  </div>
</div>
"""


_ROUTE_EV = re.compile(
    r"\b(GET|POST|PUT|PATCH|DELETE)\s+(\S+)", re.I)


def _route_from_evidence(evidence: str) -> tuple[str, str] | None:
    m = _ROUTE_EV.search(evidence or "")
    if not m:
        return None
    return m.group(1).upper(), m.group(2)


def _op_for_step(step: dict) -> str:
    ev = str(step.get("evidence") or "")
    if _route_from_evidence(ev):
        return "http.client" if step.get("surface") == "browser" else "http.server"
    return {
        "browser": "ui.action",
        "node": "function",
        "worker": "queue.process",
    }.get(str(step.get("surface") or ""), "function")


def _journey_op(step: dict) -> str:
    """Custom journey spans are not HTTP. http.server is a child of the step."""
    return "ui.action" if step.get("surface") == "browser" else "function"


def _wf_node(name: str, op: str, *, kind: str, note: str = "",
             attrs: list[tuple[str, str, str]] | None = None,
             children: list[dict] | None = None, error: bool = False,
             debug: str = "", hint: str = "") -> dict:
    return {
        "name": name, "op": op, "kind": kind, "note": note,
        "attrs": attrs or [], "children": children or [],
        "error": error, "debug": debug, "hint": hint,
    }


def _span_is_failed(span: dict) -> bool:
    """True only when the payload itself says the span failed. Never inferred."""
    st = str(span.get("status") or span.get("span_status") or "").lower()
    if "error" in st or st in ("failed", "internal", "internal_error"):
        return True
    data = span.get("data") or {}
    if not isinstance(data, dict):
        return False
    raw = data.get("http.status_code") or data.get("http.response.status_code")
    try:
        return int(raw) >= 500
    except (TypeError, ValueError):
        return False


def _last_node(nodes: list[dict]) -> dict | None:
    if not nodes:
        return None
    node = nodes[-1]
    kids = node.get("children") or []
    return _last_node(kids) if kids else node


def _mark_illustrated_error(nodes: list[dict], *, debug: str, hint: str) -> None:
    """Paint a teaching error on the last row. Not a recorded incident."""
    node = _last_node(nodes)
    if not node:
        return
    node["error"] = True
    node["debug"] = debug
    node["hint"] = hint


_DEBUG_NOW = (
    "Error on this request (illustrated — not a recorded incident). Missing: "
    "which flow, which instance, whether earlier steps ran. The next search "
    "is who called this URL."
)
_DEBUG_AFTER = (
    "Same class of failure, now on this step of one journey instance. "
    "Prior steps are siblings. A correlation key is on every span. "
    "outcome=failed plus a coded failure_reason are what make this groupable. "
    "Illustrated — not a recorded incident."
)


def _tree_from_recorded(spans: list[dict], journey_id: str,
                        expected: list[str]) -> list[dict]:
    want = {n.lower() for n in expected}
    prefix = journey_id.lower() + "."
    matched_ids: set[str] = set()
    by_id = {s["span_id"]: s for s in spans}

    def relevant(s: dict) -> bool:
        n = s["name"].lower()
        return n in want or n == journey_id.lower() or n.startswith(prefix)

    for s in spans:
        if relevant(s):
            cur: dict | None = s
            while cur:
                matched_ids.add(cur["span_id"])
                parent = cur.get("parent_span_id") or ""
                cur = by_id.get(parent)
    use = [s for s in spans if s["span_id"] in matched_ids] or spans
    kids: dict[str, list[dict]] = {}
    roots_src: list[dict] = []
    for s in use:
        parent = s.get("parent_span_id") or ""
        if parent and parent in {x["span_id"] for x in use}:
            kids.setdefault(parent, []).append(s)
        else:
            roots_src.append(s)

    def lift(s: dict) -> dict:
        data = s.get("data") or {}
        attrs = []
        if isinstance(data, dict):
            for k, v in list(data.items())[:8]:
                if str(k).startswith("_"):
                    continue
                attrs.append((str(k), str(v), "sentry"))
        err = _span_is_failed(s)
        return _wf_node(
            s["name"], s.get("op") or "",
            kind="recorded",
            attrs=attrs,
            error=err,
            hint="error" if err else "",
            debug=(
                "Failed span from the recorded trace. Nesting is from the "
                "payload. No duration is shown."
                if err else ""
            ),
            children=[lift(c) for c in kids.get(s["span_id"], [])],
        )
    return [lift(s) for s in roots_src]


def waterfall_now(journey: dict, observed: dict | None,
                  traces: list[dict] | None) -> tuple[str, list[dict]]:
    """Current-state sketch. Never invents durations or frequencies."""
    jid = str(journey.get("id") or "")
    steps = journey.get("steps") or []
    expected = [expected_name(jid, s, i == 0) for i, s in enumerate(steps)]
    if traces:
        tree = _tree_from_recorded(traces, jid, expected)
        return (
            "Recorded Sentry trace. Nesting from the payload.",
            tree,
        )
    names = _observed_span_names(observed)
    sdk = _sdk_present(observed)
    live = _is_live(observed)
    if live and names:
        roots: list[dict] = []
        seen_any = False
        for i, (step, exp) in enumerate(zip(steps, expected)):
            hit = _span_seen(exp, names, jid)
            if hit:
                seen_any = True
            roots.append(_wf_node(
                exp if hit else ( _route_label(step) or exp),
                _op_for_step(step),
                kind="recorded" if hit else "missing",
                hint="own request",
                note=("Observed span name from Sentry. Parent/child is a sketch "
                      "— save mcp-trace.json for a real tree." if hit else
                      "Not in the Sentry span names we have."),
            ))
        if seen_any:
            _mark_illustrated_error(
                roots, debug=_DEBUG_NOW, hint="error · no parent")
            return (
                "Separate requests, no journey id.",
                roots,
            )
    # Code / SDK-absent: each route is its own request, not one nested trace.
    roots = []
    auto = "SDK automatic HTTP" if sdk else "uninstrumented HTTP request"
    for step in steps:
        label = _route_label(step) or str(step.get("id") or "step")
        roots.append(_wf_node(
            label, _op_for_step(step),
            kind="request",
            hint="own request",
            note=f"Separate {auto}. No journey span, no correlation key.",
        ))
    _mark_illustrated_error(roots, debug=_DEBUG_NOW, hint="error · no parent")
    return (
        "Separate requests, no journey id.",
        roots,
    )


def _route_label(step: dict) -> str | None:
    parsed = _route_from_evidence(str(step.get("evidence") or ""))
    if not parsed:
        return None
    method, route = parsed
    return f"{method} {route}"


def waterfall_after(journey: dict) -> tuple[str, list[dict]]:
    jid = str(journey.get("id") or "")
    steps = journey.get("steps") or []
    ck = (journey.get("correlation_key") or {}).get("attribute")
    oc = journey.get("outcome") if isinstance(journey.get("outcome"), dict) else {}
    mag = journey.get("magnitude") or []
    if not steps:
        return ("No steps to mock.", [])
    ck_attr = str(ck) if ck else f"{jid}.id"
    ck_src = "proposed" if ck else "heuristic"
    oc_attr = str(oc.get("attribute") or "outcome")

    def step_node(i: int, step: dict) -> dict:
        exp = expected_name(jid, step, i == 0)
        attrs: list[tuple[str, str, str]] = [
            (ck_attr, "<this instance>", ck_src),
        ]
        route = _route_label(step)
        if route:
            attrs.append(("http", route, "source"))
        if i == 0 and oc.get("attribute"):
            vals = oc.get("values") or []
            shown = " | ".join(str(v) for v in vals) if vals else "<string enum>"
            attrs.append((str(oc["attribute"]), shown, "proposed"))
        if i == len(steps) - 1:
            for m in mag:
                if m.get("attribute"):
                    attrs.append((str(m["attribute"]), "<number>", "heuristic"))
        return _wf_node(
            exp, _journey_op(step),
            kind="proposed",
            note=("Journey root — open when the flow starts, end on a "
                  "terminal event." if i == 0 else
                  f"Journey step `{step.get('id')}`."),
            attrs=attrs,
        )

    root = step_node(0, steps[0])
    for i, step in enumerate(steps[1:], start=1):
        root["children"].append(step_node(i, step))
    err_node = _last_node([root])
    if err_node is not None:
        err_node["error"] = True
        err_node["hint"] = "error"
        err_node["debug"] = _DEBUG_AFTER
        err_node["attrs"] = list(err_node.get("attrs") or []) + [
            (oc_attr, "failed", "illustrated"),
            ("failure_reason", "<coded reason>", "proposed"),
        ]
    n = len(steps)
    return (
        f"One root, one key, {n} step(s).",
        [root],
    )


def _layout_list(nodes: list[dict], start: float, width: float) -> None:
    if not nodes:
        return
    n = len(nodes)
    w = width / n
    for i, node in enumerate(nodes):
        node["_start"] = start + i * w
        node["_width"] = w
        _layout_list(node.get("children") or [], node["_start"], node["_width"])


def _layout_separate_roots(roots: list[dict]) -> None:
    """Each root is its own trace: full-width bar, children nested inside."""
    for node in roots:
        node["_start"] = 0.0
        node["_width"] = 1.0
        _layout_list(node.get("children") or [], 0.0, 1.0)


def _flatten_wf(nodes: list[dict], depth: int = 0, path: str = "") -> list[dict]:
    rows: list[dict] = []
    for i, node in enumerate(nodes):
        p = f"{path}/{i}" if path else str(i)
        kids = node.get("children") or []
        row = dict(node)
        row["_depth"] = depth
        row["_path"] = p
        row["_nkids"] = len(kids)
        rows.append(row)
        rows.extend(_flatten_wf(kids, depth + 1, p))
    return rows


def _op_slug(op: str) -> str:
    o = (op or "function").lower()
    if o.startswith("http"):
        return "http"
    if o.startswith("db"):
        return "db"
    if o.startswith("ui"):
        return "ui"
    return "fn"


def _render_wf_rows(roots: list[dict], *, separate: bool) -> str:
    if separate:
        _layout_separate_roots(roots)
    else:
        _layout_list(roots, 0.0, 1.0)
    rows = _flatten_wf(roots)
    out: list[str] = []
    for row in rows:
        depth = int(row.get("_depth") or 0)
        path = _e(row.get("_path"))
        nkid = int(row.get("_nkids") or 0)
        slug = _op_slug(str(row.get("op") or ""))
        chev = (
            f'<button type="button" class="wf-chev" aria-label="toggle children">'
            f"{'▾' if nkid else ''}</button>"
            if nkid else '<span class="wf-chev empty"></span>'
        )
        hint = str(row.get("hint") or ("error" if row.get("error") else ""))
        hint_h = f'<span class="wf-hint">{_e(hint)}</span>' if hint else ""
        err_cls = " error" if row.get("error") else ""
        payload = html.escape(json.dumps({
            "name": row.get("name"),
            "op": row.get("op"),
            "note": row.get("note") or "",
            "attrs": row.get("attrs") or [],
            "error": bool(row.get("error")),
            "debug": row.get("debug") or "",
        }), quote=True)
        out.append(
            f'<div class="wf-row{err_cls}" data-path="{path}" '
            f'data-depth="{depth}" data-span="{payload}">'
            f'<div class="wf-tree" style="--d:{depth}">{chev}'
            f'<span class="wf-dot op-{slug}"></span>'
            f'<span class="wf-opname">{_e(row.get("op") or "")}</span>'
            f'<code>{_e(row.get("name"))}</code>{hint_h}</div>'
            f"</div>"
        )
    return "".join(out) or "<p class='empty'>None</p>"


def _waterfall_block(journey: dict, observed: dict | None,
                     traces: list[dict] | None) -> str:
    cap_now, now_tree = waterfall_now(journey, observed, traces)
    cap_after, after_tree = waterfall_after(journey)
    now_rows = _render_wf_rows(now_tree, separate=not bool(traces))
    after_rows = _render_wf_rows(after_tree, separate=False)
    return f"""
<div class="wf-panel">
  <div class="wf-tabs" role="tablist">
    <button type="button" class="wf-tab on" data-tab="now">Today</button>
    <button type="button" class="wf-tab" data-tab="after">After this spec</button>
  </div>
  <div class="wf-view on" data-tab="now">
    <p class="sub">{_e(cap_now)}</p>
    <div class="wf-grid">{now_rows}</div>
  </div>
  <div class="wf-view" data-tab="after" hidden>
    <p class="sub">{_e(cap_after)}</p>
    <div class="wf-grid">{after_rows}</div>
  </div>
  <aside class="wf-detail" hidden>
    <div class="wf-detail-body"></div>
  </aside>
</div>
"""


_IMPACT_HELP = (
    ("critical", "Critical", "immediate response"),
    ("important", "Important", "fix within a day"),
    ("normal", "Normal", "fix in normal course"),
)
MAX_PICKS = 3


def _split_evidence(ev: str) -> tuple[str, str]:
    """'What happens — file:line symbol; …' → (what, where). Heuristic journeys only have
    the 'where' half ('POST /x (file)'), which then becomes the 'what'."""
    ev = str(ev or "")
    if " — " in ev:
        what, where = ev.split(" — ", 1)
        return what.strip(), where.strip()
    return ev.strip(), ""


def _why_short(journey: dict) -> str:
    """First sentence(s) of the explorer's note, without the bookkeeping that follows."""
    notes = str(journey.get("notes") or "").strip()
    if not notes:
        return _why_lede(journey)
    notes = re.sub(r"^Explored from [^.]+\.\s*", "", notes)
    notes = re.split(r"\s*(Corroborated by:|Grounded steps:)", notes)[0].strip()
    return notes or _why_lede(journey)


def _signal_chips(journey: dict) -> list[str]:
    notes = str(journey.get("notes") or "")
    m = re.search(r"Corroborated by:\s*([^.]+)\.", notes)
    out = []
    if m:
        for s in [x.strip() for x in m.group(1).split(",") if x.strip()]:
            label = {"e2e": "Tested end to end", "analytics": "Tracked in analytics",
                     "docs": "In the docs"}.get(s, s)
            out.append(_chip(label, "sig"))
    src = str(journey.get("source") or "")
    if src.startswith("discovered:telemetry"):
        out.append(_chip("Seen in Sentry", "sig"))
    elif src == "declared":
        out.append(_chip("Named by you", "sig"))
    if not out and journey.get("confidence"):
        out.append(_chip("Found in code", "muted"))
    conf = journey.get("confidence")
    if conf:
        out.append(_chip(f"{conf} confidence", f"conf-{_e(conf)}"))
    return out


def _row(journey: dict, observed: dict | None, traces: list[dict] | None,
         idx: int) -> str:
    jid_raw = str(journey.get("id") or "")
    jid = _e(jid_raw)
    name = _e(journey.get("name") or jid_raw)
    drop = suggest_drop(journey)
    seg = ['<div class="seg" role="radiogroup" aria-label="Impact for ' + name + '">']
    seg.append(f'<label class="opt skip"><input type="radio" name="impact-{jid}" value="" checked>'
               f'<span>Skip</span></label>')
    for val, label, _help in reversed(_IMPACT_HELP):
        seg.append(f'<label class="opt {val}"><input type="radio" name="impact-{jid}" '
                   f'value="{val}"><span>{label}</span></label>')
    seg.append("</div>")

    steps_html = []
    for i, s in enumerate(journey.get("steps") or []):
        what, where = _split_evidence(str(s.get("evidence") or ""))
        sid = _e(s.get("id"))
        steps_html.append(
            f'<li><label class="step-keep" title="Untick to leave this step out of the spec">'
            f'<input type="checkbox" class="step" data-step="{sid}" checked></label>'
            f'<div><div class="step-what"><span class="step-n">{i + 1}</span>{_e(what or sid)}</div>'
            f'<div class="step-where"><code>{sid}</code>'
            + (f' · {_e(where)}' if where else "") + "</div></div></li>")

    ck = (journey.get("correlation_key") or {}).get("attribute")
    oc = journey.get("outcome") or {}
    vals = [str(v) for v in (oc.get("values") or [])]
    first = (journey.get("steps") or [{}])[0]
    root = expected_name(jid_raw, first, True) if first else jid_raw
    spec_bits = [f"<li>Root span <code>{_e(root)}</code>, steps as children</li>"]
    if ck:
        spec_bits.append(f"<li>Correlation key <code>{_e(ck)}</code> "
                         "<span class='tag'>proposed</span></li>")
    if oc.get("attribute"):
        spec_bits.append(f"<li>Outcome <code>{_e(oc['attribute'])}</code>"
                         + (f" = {' | '.join(_e(v) for v in vals)}" if vals else "")
                         + " <span class='tag'>proposed</span></li>")
    hint = ("<p class='hint'>Looks like a folder name rather than a flow.</p>"
            if drop else "")

    return f"""
<article class="row{' likely-skip' if drop else ''}" data-id="{jid}" tabindex="0" style="--i:{idx}">
  <div class="row-main">
    <button type="button" class="row-toggle" aria-expanded="false" aria-controls="d-{jid}">
      <span class="chev" aria-hidden="true"></span>
      <span class="row-text">
        <span class="row-title">{name}</span>
        <span class="row-why">{_e(_why_short(journey))}</span>
        <span class="chips">{''.join(_signal_chips(journey))}</span>
      </span>
    </button>
    {''.join(seg)}
  </div>
  <div class="row-detail" id="d-{jid}" hidden>
    {hint}
    <div class="detail-grid">
      <section>
        <h4>Steps</h4>
        <ol class="steps">{''.join(steps_html) or '<li>No steps</li>'}</ol>
      </section>
      <section>
        <h4>Spec will require</h4>
        <ul class="spec-bits">{''.join(spec_bits)}</ul>
        <details class="adjust">
          <summary>Edit outcome values</summary>
          <label>Outcome values (comma-separated)
            <input type="text" name="outcome-{jid}" value="{_e(', '.join(vals))}"></label>
          <label>Which of those count as success
            <input type="text" name="success-{jid}" value=""></label>
        </details>
        <details class="adjust" open>
          <summary>What do you want to be able to answer?</summary>
          <label>Questions, most important first (starter ids Q1 to Q8 or your own words, one per line)
            <textarea name="questions-{jid}" rows="4" placeholder="Q1&#10;Q2&#10;Which warehouse is slowest?">{_e(chr(10).join(str(x.get('id') or x.get('text') or '') if isinstance(x, dict) else str(x) for x in (journey.get('questions') or [])))}</textarea></label>
          <p class="hint">Q1 how many completed, failed or rejected per day · Q2 why they fail · Q3 where runs stop · Q4 which step is slow · Q5 worse for some users · Q6 what failures cost · Q7 how many never finish · Q8 did a release make it worse</p>
          <label>Signals you do not want (comma-separated: errors, logs, metrics)
            <input type="text" name="declined-{jid}" value="{_e(', '.join((journey.get('signals') or dict()).get('declined') or []))}"></label>
        </details>
      </section>
    </div>
    <details class="sentry-view">
      <summary>Sentry view: today and after</summary>
      {_waterfall_block(journey, observed, traces)}
      {_contract_block(journey, observed)}
    </details>
  </div>
</article>
"""


def _page(doc: dict, observed: dict | None = None,
          traces: list[dict] | None = None) -> bytes:
    likely, unlikely = [], []
    for j in doc.get("journeys") or []:
        (unlikely if suggest_drop(j) else likely).append(j)
    rows = "".join(_row(j, observed, traces, i) for i, j in enumerate(likely))
    if not likely:
        rows = ("<p class='empty-state'>No journey candidates. Write one by hand with "
                "<code>sentry-cex init</code>.</p>")
    skipped = ""
    if unlikely:
        skipped = (f'<details class="unlikely"><summary>Likely not journeys '
                   f'({len(unlikely)})</summary>'
                   + "".join(_row(j, observed, traces, i) for i, j in enumerate(unlikely))
                   + "</details>")
    legend = "".join(
        f'<div class="legend-item {v}"><span class="dot"></span><b>{label}</b>'
        f'<span>{help_}</span></div>' for v, label, help_ in _IMPACT_HELP)
    n = len(likely)
    body = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>sentry-cex review</title>
<style>{_CSS}</style>
</head>
<body>
<main class="wrap">
  <header class="hero">
    <p class="kicker">sentry-cex review</p>
    <h1>Choose journeys to instrument</h1>
    <p class="lead">{n} candidate{'s' if n != 1 else ''} found. Set an impact level on up to
    {MAX_PICKS}; the rest are skipped.</p>
    <div class="legend">{legend}</div>
    {provenance_banner(observed)}
  </header>
  <form id="f" novalidate>
    <div class="list">{rows}</div>
    {skipped}
    <div class="bar" role="region" aria-label="Your picks">
      <div class="bar-left">
        <span class="count"><b id="n">0</b> of {MAX_PICKS} selected</span>
        <span class="picked" id="picked">None selected</span>
      </div>
      <p id="err" role="alert"></p>
      <button type="submit" id="save" class="primary">Save review</button>
    </div>
  </form>
  <p class="foot">Runs locally and does not modify code. To review in your coding agent
  instead, run <code>sentry-cex review --agent</code>.</p>
</main>
<script>const MAX_PICKS = {MAX_PICKS};
{_JS}</script>
</body></html>
"""
    return body.encode("utf-8")


_CSS = r"""
:root {
  --bg: #f7f6f3; --panel: #ffffff; --ink: #1c1a20; --muted: #6b6672; --line: #e7e3dd;
  --soft: #f1eee9; --accent: #5b3fc4; --accent-soft: #eeeafc;
  --crit: #c4321c; --crit-soft: #fbe9e5; --imp: #b46a00; --imp-soft: #fdf1dc;
  --norm: #2f6db3; --norm-soft: #e7f0fb; --ok: #2f7d4f; --on-pick: #ffffff;
  --mono: ui-monospace, "SF Mono", "JetBrains Mono", Menlo, Consolas, monospace;
  --sans: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  color-scheme: light dark;
}
@media (prefers-color-scheme: dark) {
  :root { --bg: #141217; --panel: #1c1a21; --ink: #ece9f1; --muted: #9c96a5; --line: #2c2833;
    --soft: #24212a; --accent: #ab97ff; --accent-soft: #2b2442;
    --crit: #ff8a73; --crit-soft: #3a1f1a; --imp: #f0b35b; --imp-soft: #33281a;
    --norm: #7fb2ef; --norm-soft: #1c2a3b; --ok: #6fcf97; --on-pick: #141217; }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 15px/1.55 var(--sans);
  -webkit-font-smoothing: antialiased; }
code { font: .86em var(--mono); background: var(--soft); padding: .1em .35em; border-radius: 4px; }
.wrap { max-width: 980px; margin: 0 auto; padding: 48px 24px 140px; }
.kicker { margin: 0 0 8px; font: 12px var(--mono); color: var(--muted); letter-spacing: .02em; }
h1 { margin: 0 0 10px; font-size: 30px; line-height: 1.2; letter-spacing: -.02em; }
.lead { margin: 0 0 20px; max-width: 70ch; color: var(--muted); }
.lead b { color: var(--ink); }
.legend { display: flex; flex-wrap: wrap; gap: 10px; margin: 0 0 16px; }
.legend-item { display: flex; align-items: center; gap: 8px; padding: 6px 12px 6px 10px;
  background: var(--panel); border: 1px solid var(--line); border-radius: 999px; font-size: 13px; }
.legend-item span:last-child { color: var(--muted); }
.legend-item .dot { width: 8px; height: 8px; border-radius: 50%; }
.legend-item.critical .dot { background: var(--crit); }
.legend-item.important .dot { background: var(--imp); }
.legend-item.normal .dot { background: var(--norm); }
.prov { margin: 0 0 28px; font-size: 13px; color: var(--muted); }
.prov summary { cursor: pointer; }
.banner { margin-top: 8px; padding: 10px 14px; border-radius: 10px; background: var(--panel);
  border: 1px solid var(--line); }
.banner.warn { border-color: var(--imp); }
.banner.live { border-color: var(--ok); }
.list { display: flex; flex-direction: column; gap: 10px; }
.row { background: var(--panel); border: 1px solid var(--line); border-radius: 14px;
  transition: border-color .15s, box-shadow .15s; animation: rise .35s ease both;
  animation-delay: calc(var(--i) * 30ms); outline: none; }
@keyframes rise { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }
@media (prefers-reduced-motion: reduce) { .row { animation: none; } }
.row:focus-visible { box-shadow: 0 0 0 3px var(--accent-soft); border-color: var(--accent); }
.row.picked-critical { border-color: var(--crit); box-shadow: inset 4px 0 0 var(--crit); }
.row.picked-important { border-color: var(--imp); box-shadow: inset 4px 0 0 var(--imp); }
.row.picked-normal { border-color: var(--norm); box-shadow: inset 4px 0 0 var(--norm); }
.row-main { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 16px; align-items: center;
  padding: 14px 16px 14px 8px; }
.row-toggle { all: unset; display: flex; gap: 8px; cursor: pointer; min-width: 0; padding: 2px 6px;
  border-radius: 8px; }
.row-toggle:focus-visible { outline: 2px solid var(--accent); }
.chev { flex: 0 0 18px; height: 18px; margin-top: 3px; position: relative; }
.chev::before { content: ""; position: absolute; left: 5px; top: 4px; width: 6px; height: 6px;
  border-right: 2px solid var(--muted); border-bottom: 2px solid var(--muted); transform: rotate(-45deg);
  transition: transform .15s; }
.row.open .chev::before { transform: rotate(45deg); top: 2px; }
.row-text { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.row-title { font-weight: 620; font-size: 16px; letter-spacing: -.005em; }
.row-why { color: var(--muted); font-size: 14px; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; }
.chip { font-size: 12px; line-height: 1; padding: 5px 8px; border-radius: 999px; background: var(--soft);
  color: var(--muted); white-space: nowrap; }
.chip.sig { background: var(--accent-soft); color: var(--accent); }
.chip.conf-high { color: var(--ok); }
.chip.conf-low { color: var(--imp); }
.chip.sentry, .chip.live { background: var(--accent-soft); color: var(--accent); }
.chip.heuristic, .chip.warn, .chip.illustrated { background: var(--imp-soft); color: var(--imp); }
.seg { display: inline-flex; background: var(--soft); border-radius: 10px; padding: 3px; gap: 2px; }
.opt { position: relative; }
.opt input { position: absolute; opacity: 0; inset: 0; margin: 0; cursor: pointer; }
.opt span { display: block; padding: 7px 12px; border-radius: 8px; font-size: 13px; font-weight: 550;
  color: var(--muted); transition: background .12s, color .12s; user-select: none; }
.opt:hover span { color: var(--ink); }
.opt input:focus-visible + span { outline: 2px solid var(--accent); outline-offset: 1px; }
.opt input:checked + span { background: var(--panel); color: var(--ink); box-shadow: 0 1px 2px rgba(0,0,0,.08); }
.opt.critical input:checked + span { background: var(--crit); color: var(--on-pick); }
.opt.important input:checked + span { background: var(--imp); color: var(--on-pick); }
.opt.normal input:checked + span { background: var(--norm); color: var(--on-pick); }
.row-detail { border-top: 1px solid var(--line); padding: 16px 20px 18px 40px; }
.hint { margin: 0 0 12px; color: var(--imp); font-size: 14px; }
.detail-grid { display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); gap: 28px; }
h4 { margin: 0 0 10px; font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); }
.steps { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.steps li { display: flex; gap: 10px; align-items: flex-start; }
.step-keep input { margin: 4px 0 0; accent-color: var(--accent); }
.step-what { font-size: 14px; }
.step-n { display: inline-grid; place-items: center; width: 18px; height: 18px; margin-right: 8px;
  border-radius: 50%; background: var(--soft); font: 11px var(--mono); color: var(--muted); }
.step-where { margin-top: 2px; font-size: 12px; color: var(--muted); word-break: break-word; }
.steps li:has(input:not(:checked)) .step-what { text-decoration: line-through; color: var(--muted); }
.spec-bits { margin: 0 0 14px; padding-left: 18px; font-size: 14px; }
.spec-bits li { margin: 4px 0; }
.tag { font-size: 11px; color: var(--imp); }
.adjust { margin-top: 6px; font-size: 13px; }
.adjust summary, .sentry-view summary { cursor: pointer; color: var(--accent); font-size: 13px; }
.adjust label { display: block; margin-top: 8px; color: var(--muted); }
.adjust input[type=text] { display: block; width: 100%; margin-top: 4px; padding: 7px 9px; font: 13px var(--mono);
  color: var(--ink); background: var(--bg); border: 1px solid var(--line); border-radius: 8px; }
.sub { color: var(--muted); font-size: 13px; margin: 4px 0; }
.sentry-view { margin-top: 18px; padding-top: 14px; border-top: 1px dashed var(--line); }
.sentry-view[open] summary { margin-bottom: 12px; }
.unlikely { margin-top: 22px; }
.unlikely > summary { cursor: pointer; color: var(--muted); font-size: 14px; margin-bottom: 10px; }
.unlikely .row { opacity: .8; }
.empty-state, .empty { color: var(--muted); }
.wf-panel { border: 1px solid var(--line); border-radius: 10px; padding: 12px; background: var(--bg); }
.wf-view[hidden], .wf-detail[hidden] { display: none; }
.wf-tabs { display: flex; gap: 6px; margin-bottom: 8px; }
.wf-tab { font: 13px var(--sans); padding: 5px 12px; border-radius: 8px; border: 1px solid var(--line);
  background: var(--panel); color: var(--muted); cursor: pointer; }
.wf-tab.on { background: var(--accent); border-color: var(--accent); color: #fff; }
.wf-grid { display: flex; flex-direction: column; }
.wf-row { padding: 5px 8px; border-radius: 6px; cursor: pointer; font-size: 13px; }
.wf-row:hover { background: var(--soft); }
.wf-row.on { box-shadow: inset 0 0 0 1px var(--accent); }
.wf-row.hide { display: none; }
.wf-tree { display: flex; align-items: center; gap: 8px; padding-left: calc(var(--d) * 18px); min-width: 0; }
.wf-tree code { background: none; padding: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.wf-chev { all: unset; width: 14px; color: var(--muted); cursor: pointer; }
.wf-chev.empty { visibility: hidden; }
.wf-dot { flex: 0 0 8px; height: 8px; border-radius: 50%; background: var(--muted); }
.wf-dot.op-http { background: #d6477a; } .wf-dot.op-fn { background: var(--ok); }
.wf-dot.op-ui { background: var(--accent); } .wf-dot.op-db { background: var(--imp); }
.wf-row.error .wf-dot { background: var(--crit); } .wf-row.error .wf-hint { color: var(--crit); }
.wf-opname, .wf-hint { color: var(--muted); font-size: 12px; flex: 0 0 auto; }
.wf-detail { margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--line); font-size: 13px; }
.wf-detail h4 { text-transform: none; letter-spacing: 0; color: var(--ink); font-size: 14px; }
.wf-detail ul { padding-left: 18px; }
.diff { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-top: 14px; font-size: 14px; }
.diff h3 { margin: 0 0 4px; font-size: 14px; }
.diff ul { padding-left: 18px; margin: 6px 0; }
.diff li.missing { color: var(--muted); }
.bar { position: fixed; left: 50%; bottom: 20px; transform: translateX(-50%); width: min(940px, calc(100% - 32px));
  display: flex; align-items: center; gap: 16px; padding: 12px 12px 12px 20px; background: var(--ink); color: var(--bg);
  border-radius: 16px; box-shadow: 0 12px 32px rgba(0,0,0,.22); z-index: 5; }
.bar-left { display: flex; flex-direction: column; min-width: 0; flex: 1; }
.count { font-size: 14px; }
.picked { font-size: 13px; opacity: .7; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
#err { margin: 0; font-size: 13px; color: #ffb3a6; max-width: 40%; }
#err:empty { display: none; }
button.primary { font: 600 14px var(--sans); padding: 11px 18px; border: 0; border-radius: 10px; cursor: pointer;
  background: var(--accent); color: #fff; transition: filter .12s, opacity .12s; white-space: nowrap; }
button.primary:hover { filter: brightness(1.08); }
button.primary[aria-disabled="true"] { opacity: .45; cursor: not-allowed; }
.foot { margin-top: 28px; font-size: 13px; color: var(--muted); text-align: center; }
.done { max-width: 620px; margin: 14vh auto; padding: 0 24px; text-align: center; }
.done .check { width: 56px; height: 56px; margin: 0 auto 18px; border-radius: 50%; display: grid; place-items: center;
  background: var(--accent-soft); color: var(--accent); font-size: 28px; }
.done h1 { font-size: 26px; }
.done ul { text-align: left; display: inline-block; margin: 8px auto 18px; padding-left: 18px; }
.cmd { display: inline-flex; align-items: center; gap: 10px; padding: 10px 10px 10px 16px; border-radius: 12px;
  background: var(--panel); border: 1px solid var(--line); font: 15px var(--mono); }
.cmd button { font: 12px var(--sans); padding: 6px 10px; border-radius: 8px; border: 1px solid var(--line);
  background: var(--soft); color: var(--ink); cursor: pointer; }
@media (max-width: 760px) {
  .row-main { grid-template-columns: 1fr; }
  .seg { justify-self: start; margin-left: 28px; }
  .detail-grid, .diff { grid-template-columns: 1fr; }
  .row-detail { padding-left: 20px; }
  .bar { flex-wrap: wrap; }
  #err { max-width: none; }
}
"""


_JS = r"""
const LABEL = {critical: "Critical", important: "Important", normal: "Normal"};
const rows = () => [...document.querySelectorAll(".row")];
const impactOf = (row) => (row.querySelector('input[name^="impact-"]:checked') || {}).value || "";
function esc(s) {
  return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
function tally(changed) {
  const picks = rows().filter((r) => impactOf(r));
  const err = document.getElementById("err");
  if (picks.length > MAX_PICKS && changed) {
    // Undo the pick that went over the limit, and say why.
    changed.closest(".seg").querySelector('input[value=""]').checked = true;
    err.textContent = "Up to " + MAX_PICKS + ". Skip one to choose another.";
    return tally();
  }
  if (changed) err.textContent = "";
  rows().forEach((r) => {
    r.classList.remove("picked-critical", "picked-important", "picked-normal");
    const v = impactOf(r);
    if (v) r.classList.add("picked-" + v);
  });
  const now = rows().filter((r) => impactOf(r));
  document.getElementById("n").textContent = now.length;
  document.getElementById("picked").textContent = now.length
    ? now.map((r) => r.querySelector(".row-title").textContent + " · " + LABEL[impactOf(r)]).join(",  ")
    : "None selected";
  document.getElementById("save").setAttribute("aria-disabled", now.length ? "false" : "true");
}
document.querySelectorAll('input[name^="impact-"]').forEach((el) =>
  el.addEventListener("change", () => tally(el)));
document.querySelectorAll(".row-toggle").forEach((btn) => btn.addEventListener("click", () => {
  const row = btn.closest(".row");
  const open = row.classList.toggle("open");
  btn.setAttribute("aria-expanded", String(open));
  row.querySelector(".row-detail").hidden = !open;
}));
// Keyboard: focus a row, then s / n / i / c (or 0-3).
const KEYS = {s: "", "0": "", n: "normal", "1": "normal", i: "important", "2": "important", c: "critical", "3": "critical"};
document.addEventListener("keydown", (e) => {
  const row = e.target.closest && e.target.closest(".row");
  if (!row || e.metaKey || e.ctrlKey || e.altKey || /INPUT|TEXTAREA/.test(e.target.tagName) && e.target.type === "text") return;
  const k = e.key.toLowerCase();
  if (!(k in KEYS)) return;
  const input = row.querySelector('input[name^="impact-"][value="' + KEYS[k] + '"]');
  if (input) { input.checked = true; tally(input); e.preventDefault(); }
});

// The Sentry view inside each row: Today / After tabs and the span tree.
function syncTree(grid) {
  const collapsed = [...grid.querySelectorAll(".wf-row.collapsed")].map((r) => r.dataset.path);
  grid.querySelectorAll(".wf-row").forEach((r) => {
    const p = r.dataset.path || "";
    r.classList.toggle("hide", collapsed.some((c) => p.startsWith(c + "/")));
  });
}
function showSpan(panel, row) {
  panel.querySelectorAll(".wf-row").forEach((r) => r.classList.remove("on"));
  row.classList.add("on");
  const aside = panel.querySelector(".wf-detail");
  const body = panel.querySelector(".wf-detail-body");
  let span = {};
  try { span = JSON.parse(row.dataset.span || "{}"); } catch (e) { span = {}; }
  aside.hidden = false;
  const attrs = (span.attrs || []).map((a) => {
    const k = Array.isArray(a) ? a[0] : a.key, v = Array.isArray(a) ? a[1] : a.value;
    return "<li><code>" + esc(k) + "</code> " + esc(v) + "</li>";
  }).join("");
  body.innerHTML = "<h4><code>" + esc(span.op || "") + "</code> " + esc(span.name || "") + "</h4>" +
    (span.error ? "<span class='chip warn'>error</span>" : "") +
    (span.debug ? "<p class='hint'>" + esc(span.debug) + "</p>" : "") +
    (span.note ? "<p class='sub'>" + esc(span.note) + "</p>" : "") +
    (attrs ? "<ul>" + attrs + "</ul>" : "<p class='empty'>No attributes on this span.</p>");
}
document.querySelectorAll(".wf-panel").forEach((panel) => {
  panel.querySelectorAll(".wf-tab").forEach((tab) => tab.addEventListener("click", () => {
    panel.querySelectorAll(".wf-tab").forEach((t) => t.classList.toggle("on", t === tab));
    let shown = null;
    panel.querySelectorAll(".wf-view").forEach((v) => {
      v.hidden = v.dataset.tab !== tab.dataset.tab;
      if (!v.hidden) shown = v;
    });
    const row = shown && (shown.querySelector(".wf-row.error") || shown.querySelector(".wf-row"));
    if (row) showSpan(panel, row);
  }));
  panel.querySelectorAll(".wf-chev:not(.empty)").forEach((btn) => btn.addEventListener("click", (e) => {
    e.stopPropagation();
    const row = btn.closest(".wf-row");
    btn.textContent = row.classList.toggle("collapsed") ? "▸" : "▾";
    syncTree(row.parentElement);
  }));
  panel.querySelectorAll(".wf-row").forEach((row) => row.addEventListener("click", () => showSpan(panel, row)));
  const first = panel.querySelector(".wf-view:not([hidden]) .wf-row.error") || panel.querySelector(".wf-row");
  if (first) showSpan(panel, first);
});
tally();

document.getElementById("f").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = document.getElementById("err");
  const picks = rows().filter((r) => impactOf(r));
  if (!picks.length) { err.textContent = "Select at least one journey."; return; }
  const journeys = rows().map((row) => {
    const id = row.dataset.id, impact = impactOf(row);
    return {
      id, keep: !!impact, business_impact: impact,
      drop_steps: [...row.querySelectorAll("input.step")].filter((el) => !el.checked).map((el) => el.dataset.step),
      outcome_values: row.querySelector('input[name="outcome-' + id + '"]').value,
      success_values: row.querySelector('input[name="success-' + id + '"]').value,
      questions: row.querySelector('textarea[name="questions-' + id + '"]').value
        .split("\\n").map((s) => s.trim()).filter(Boolean),
      declined_signals: row.querySelector('input[name="declined-' + id + '"]').value,
    };
  });
  const btn = document.getElementById("save");
  btn.textContent = "Saving…";
  const res = await fetch("/apply", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({journeys, reviewed_via: "sentry-cex review page"}),
  });
  const text = await res.text();
  if (!res.ok) { err.textContent = text; btn.textContent = "Save review"; return; }
  const list = picks.map((r) => "<li><b>" + esc(r.querySelector(".row-title").textContent) + "</b> · " +
    LABEL[impactOf(r)] + "</li>").join("");
  document.body.innerHTML =
    '<main class="done"><div class="check">✓</div><h1>Saved</h1>' +
    '<p class="lead">Specs will be written for:</p><ul>' + list + '</ul>' +
    '<p class="lead">Next:</p>' +
    '<div class="cmd"><span>sentry-cex report</span><button type="button" id="cp">Copy</button></div>' +
    '<p class="foot">You can close this tab.</p></main>';
  document.getElementById("cp").addEventListener("click", (ev) => {
    navigator.clipboard.writeText("sentry-cex report").then(() => { ev.target.textContent = "Copied"; });
  });
});
"""


AGENT_TASK = """\
# Review the proposed journeys with the user

Help the user choose which journeys get a Sentry instrumentation spec. The user decides;
you present the candidates and record their answers. Do not change any source code.

## Rule
Record `business_impact` only as the user states it, per journey. Do not choose, suggest
or default a level. If the user asks you to decide, explain that the level must come from
them.

## Steps
1. Briefly explain the task: {n} candidates were found; up to {max_picks} can be selected,
   each with an impact level.
2. List the candidates by name with their one-line description, in the order below.
   Share steps and evidence only if asked.
3. Ask which journeys to instrument and, for each, the impact level:
   - **critical**: needs an immediate response
   - **important**: fix within a day
   - **normal**: fix in the normal course of work
4. For each journey they keep, ask what they want to be able to answer about it, most
   important first. Offer the starter questions: Q1 how many completed, failed or rejected
   per day; Q2 why they fail; Q3 where runs stop; Q4 which step is slow; Q5 is it worse for
   some users; Q6 what failures cost; Q7 how many never finish; Q8 did a release make it
   worse. They may reorder, drop or add their own. Also ask whether they want logs or
   metrics left out. Record only what they say.
5. Accept at most {max_picks}. If the user wants more, they can run the review again later.
6. Read back the final selection, questions included, and ask the user to confirm before saving.

If you have access to the user's Sentry org (for example the Sentry MCP), you may note which
candidates already have alerts or dashboards. Present it as context only.

## Saving
Write `{work}/review-decisions.json`, listing every candidate id below. Kept journeys
carry the level the user gave; all others have `"keep": false`:

```json
{{"reviewed_via": "agent conversation",
  "journeys": [
    {{"id": "checkout", "keep": true, "business_impact": "critical",
     "questions": ["Q1", "Q2", "Which warehouse is slowest?"], "declined_signals": ["metrics"]}},
    {{"id": "settings", "keep": false}}
  ]}}
```

Then run:

```bash
sentry-cex review --apply {work}/review-decisions.json --work {work}
```

Then tell the user the next step is `sentry-cex report`.

## Candidates

{table}
"""


def write_agent_task(work: Path, doc: dict) -> Path:
    """`sentry-cex review --agent`: the same decision, asked in the person's coding-agent chat.
    It writes nothing to journeys.yaml itself; the agent saves through --apply."""
    likely = [j for j in doc.get("journeys") or [] if not suggest_drop(j)]
    unlikely = [j for j in doc.get("journeys") or [] if suggest_drop(j)]
    lines = ["| # | id | Journey | Description | Confidence |", "| --- | --- | --- | --- | --- |"]
    for i, j in enumerate(likely, 1):
        why = _why_short(j).replace("|", "/")
        lines.append(f"| {i} | `{j.get('id')}` | {j.get('name') or j.get('id')} | {why} | "
                     f"{j.get('confidence') or '—'} |")
    for j in likely:
        lines.append("")
        lines.append(f"### `{j.get('id')}` — steps")
        for k, s in enumerate(j.get("steps") or [], 1):
            what, where = _split_evidence(str(s.get("evidence") or ""))
            lines.append(f"{k}. {what or s.get('id')}" + (f" ({where})" if where else ""))
    if unlikely:
        lines.append("")
        lines.append("Likely not journeys: "
                     + ", ".join(f"`{j.get('id')}`" for j in unlikely)
                     + ". Mention only if asked.")
    task = AGENT_TASK.format(n=len(likely), max_picks=MAX_PICKS, work=work,
                             table="\n".join(lines))
    out = work / "REVIEW-TASK.md"
    out.write_text(task)
    return out


def serve(work: Path, yaml_path: Path, *, port: int, open_browser: bool) -> int:
    doc = _load_yaml(yaml_path)
    page = _page(doc, load_observed(work), load_traces(work))
    done = threading.Event()
    result: dict[str, int] = {"code": 1}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:  # noqa: N802
            if urlparse(self.path).path not in ("/", "/index.html", "/review.html"):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def do_POST(self) -> None:  # noqa: N802
            if urlparse(self.path).path != "/apply":
                self.send_error(404)
                return
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n)
            try:
                decisions = json.loads(raw.decode("utf-8"))
                current = _load_yaml(yaml_path)
                apply_decisions(current, decisions)
                if not kept_with_impact(current):
                    raise ValueError(
                        "Keep at least one journey and set business_impact. "
                        "The tool will not infer it."
                    )
                yaml_path.write_text(dump_journeys(current))
                write_stamp(work, current, decisions.get("reviewed_via") or "sentry-cex review page")
                write_review_md(work, current)
            except SystemExit as exc:
                msg = str(exc)
                body = msg.encode()
                self.send_response(400)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            except (ValueError, json.JSONDecodeError) as exc:
                body = str(exc).encode()
                self.send_response(400)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            msg = "Wrote journeys.yaml. Next: sentry-cex report"
            body = msg.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            result["code"] = 0
            done.set()

    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    host, bound = httpd.server_address
    url = f"http://{host}:{bound}/"
    (work / "review.html").write_bytes(page)
    print(f"review at {url}  (Ctrl-C to abort without saving)", file=sys.stderr)
    if open_browser:
        webbrowser.open(url)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    # After the server is accepting — tests poll this file for the bound port.
    (work / "review.url").write_text(url)
    try:
        while not done.wait(timeout=0.4):
            pass
    except KeyboardInterrupt:
        print("\naborted — journeys.yaml unchanged", file=sys.stderr)
        httpd.shutdown()
        httpd.server_close()
        return 1
    httpd.shutdown()
    httpd.server_close()
    return result["code"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="sentry-cex review",
        description="Keep/drop proposed journeys and assign business_impact.")
    ap.add_argument("--work", default="ce-work")
    ap.add_argument("--apply", type=Path,
                    help="JSON decisions {journeys:[{id,keep,business_impact,...}]}. "
                         "No browser. For tests and scripts.")
    ap.add_argument("--stamp", action="store_true",
                    help="YAML already edited by hand. Verify at least one keeper "
                         "has business_impact and allow `sentry-cex report`.")
    ap.add_argument("--port", type=int, default=0,
                    help="0 picks a free localhost port.")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--agent", action="store_true",
                    help="Write REVIEW-TASK.md for your coding agent, which asks you in chat "
                         "and saves your answers with --apply. No browser.")
    args = ap.parse_args(argv)

    work = Path(args.work)
    yaml_path = work / "journeys.yaml"
    if not yaml_path.is_file():
        print(f"error: {yaml_path} not found. Run `sentry-cex discover` first.", file=sys.stderr)
        return 1

    if args.agent:
        out = write_agent_task(work, _load_yaml(yaml_path))
        print(f"wrote {out}\n"
              f"Ask your coding agent to follow it, e.g. in Cursor: @{out}\n"
              "It lists the candidates, asks for your selection and saves your answers.",
              file=sys.stderr)
        return 0

    if args.apply:
        doc = _load_yaml(yaml_path)
        try:
            decisions = json.loads(args.apply.read_text())
        except Exception as exc:  # noqa: BLE001
            print(f"error: cannot read {args.apply}: {exc}", file=sys.stderr)
            return 1
        apply_decisions(doc, decisions)
        if not kept_with_impact(doc):
            print("error: keep at least one journey and set business_impact.",
                  file=sys.stderr)
            return 1
        yaml_path.write_text(dump_journeys(doc))
        write_stamp(work, doc, decisions.get("reviewed_via") or "sentry-cex review --apply")
        write_review_md(work, doc)
        print(f"reviewed → {yaml_path}. Next: sentry-cex report", file=sys.stderr)
        return 0

    if args.stamp:
        doc = _load_yaml(yaml_path)
        if not kept_with_impact(doc):
            print("error: no journey has business_impact set. Uncomment it on "
                  "keepers in journeys.yaml, or run `sentry-cex review`. The tool will "
                  "not infer impact from traffic or source.", file=sys.stderr)
            return 1
        write_stamp(work, doc)
        write_review_md(work, doc)
        print(f"stamped {work / REVIEWED_NAME}. Next: sentry-cex report", file=sys.stderr)
        return 0

    return serve(work, yaml_path, port=args.port, open_browser=not args.no_browser)


if __name__ == "__main__":
    sys.exit(main())
