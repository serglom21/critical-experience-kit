#!/usr/bin/env python3
"""
Builds an `observed.json` for the gap analyzer from a customer's Sentry org, through the
Sentry MCP. There are no direct REST calls: sign in once with `sentry-cex login`.

Reads, in this order (the same four calls SENTRY-MCP.md gives a coding agent):

    search_traces      fields span.description + count()   -> span names
    search_traces      fields span.op + count()            -> span ops
    search_attributes  dataset spans, no query              -> attribute listing
    search_attributes  dataset spans, query = <journey term> -> attributes for each journey

`attributeSource` (sentry vs user) separates what the SDK gives them from what they
instrumented themselves, which is the whole gap analysis.

Offline fixtures exist so the analyzer is fully testable with no login, and `--from-mcp`
still reads results your own agent saved.

Usage:
    sentry-cex login
    sentry-cex snapshot --org acme --out observed.json
    sentry-cex snapshot --org acme --project web --term checkout --merge-into observed.json
    sentry-cex snapshot --org acme --from-mcp mcp-spans.json --out observed.json   # no login
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

def _unwrap(rows: list) -> list[dict]:
    """search_traces wraps each row: {"values": {"span.description": …, "count()": …},
    "links": {…}}. Reading the wrapper as the row parsed to nothing."""
    out = []
    for r in rows:
        if isinstance(r, dict) and isinstance(r.get("values"), dict):
            r = r["values"]
        if isinstance(r, dict):
            out.append(r)
    return out


def _rows_to_span_names(rows: list[dict]) -> list[dict]:
    out: list[dict] = []
    for r in _unwrap(rows):
        name = r.get("span.description") or r.get("span.name") or r.get("description")
        if not name:
            continue
        out.append({"name": name, "count": int(r.get("count()") or r.get("count") or 0)})
    return out


def _rows_to_span_ops(rows: list[dict]) -> list[dict]:
    out: list[dict] = []
    for r in _unwrap(rows):
        if "span.op" not in r:
            continue
        out.append({"op": r.get("span.op") or "",
                    "count": int(r.get("count()") or r.get("count") or 0)})
    return out


def from_mcp_search_events(path: Path) -> tuple[list[dict], list[dict]]:
    """(span_names, span_ops) from a saved MCP file. See `from_mcp`."""
    names, ops, _ = from_mcp(path)
    return names, ops


def _mcp_attribute(a: dict) -> dict | None:
    """One `search_attributes` entry → the API's attribute shape. `source` is the
    same sentry/user discriminator as the API's attributeSource.source_type."""
    key = a.get("key")
    if not key:
        return None
    return {"key": key, "name": a.get("name") or key,
            "attributeType": a.get("type") or a.get("attributeType"),
            "attributeSource": {"source_type": a.get("source")
                                or (a.get("attributeSource") or {}).get("source_type")}}


def from_mcp(path: Path) -> tuple[list[dict], list[dict], list[dict]]:
    """Convert saved Sentry MCP results into (span_names, span_ops, attributes).

    Accepts a bare array of rows, one tool result ({"results": [...]}, or `data`),
    or a JSON array of several tool results, in any order. `search_attributes`
    results ({"attributes": [...]}) give attributes, deduplicated by key, so the
    API token is optional. The task file asks for:

        # names — what the journey steps are matched against
        search_traces(organizationSlug='acme', fields=['span.description','count()'],
                      sort='-count()', period='30d', limit=100)

        # ops — what the automatic-vs-custom classification is built on
        search_traces(organizationSlug='acme', fields=['span.op','count()'],
                      sort='-count()', period='30d', limit=50)

        # attributes — one listing (capped at 100), plus a search per journey term
        search_attributes(organizationSlug='acme', dataset='spans', period='30d', limit=100)
        search_attributes(organizationSlug='acme', dataset='spans', query='checkout')
    """
    return from_results(json.loads(path.read_text()), source=str(path))


def from_results(doc, *, source: str = "the MCP results"):
    """`from_mcp` on already-loaded results: a list of tool results, one result, or rows."""
    rows: list[dict] = []
    attrs: dict[str, dict] = {}
    for part in (doc if isinstance(doc, list) else [doc]):
        if not isinstance(part, dict):
            continue
        if isinstance(part.get("attributes"), list) or isinstance(part.get("best"), dict):
            for a in list(part.get("attributes") or []) + (
                    [part["best"]] if isinstance(part.get("best"), dict) else []):
                conv = _mcp_attribute(a) if isinstance(a, dict) else None
                if conv:
                    attrs.setdefault(conv["key"], conv)
            continue
        if "data" in part or "results" in part or any(
                k in part for k in ("span_names", "span_ops", "names", "ops")):
            # One tool result (search_traces returns {"results": [...]}), or a wrapper.
            rows += list(part.get("data") or part.get("results") or [])
            for key in ("span_names", "span_ops", "names", "ops"):
                extra = part.get(key)
                if isinstance(extra, list):
                    rows += extra
        else:
            rows.append(part)              # a bare row
    names, ops = _rows_to_span_names(rows), _rows_to_span_ops(rows)
    if not names and not ops and not attrs:
        sys.exit(f"error: nothing parsed from {source}. Expected search_traces rows with "
                 "'span.description' or 'span.op' plus 'count()', or search_attributes "
                 "results.")
    return names, ops, list(attrs.values())


def build(
    org: str,
    attributes: list[dict],
    span_names: list[dict],
    *,
    span_ops: list[dict] | None = None,
    projects: list[str] | None = None,
    stats_period: str = "30d",
    traces_sample_rate: float | None = None,
    example_traces: dict[str, str] | None = None,
) -> dict:
    return {
        "org": org,
        "projects": projects or [],
        "dataset": "spans",
        "stats_period": stats_period,
        "traces_sample_rate": traces_sample_rate,
        "span_names": span_names,
        "span_ops": span_ops or [],
        "attributes": attributes,
        "example_traces": example_traces or {},
        "_provenance": {
            "attributes": "Sentry MCP search_attributes (source: sentry vs user)",
            "span_names": "Sentry MCP search_traces fields=['span.description','count()']",
            "span_ops": "Sentry MCP search_traces fields=['span.op','count()']",
        },
    }


def merge_scan_into_live(scan: dict, live: dict) -> dict:
    """Live snapshot has attributes and span names; the scan has SDK presence
    and source_languages. Spec generation needs both. Overlay, do not replace
    provenance — a merged file must still say which half is telemetry."""
    out = dict(live)
    if scan.get("sdk"):
        out["sdk"] = scan["sdk"]
    if scan.get("source_languages"):
        out["source_languages"] = scan["source_languages"]
    prov = dict(live.get("_provenance") or {})
    scan_prov = scan.get("_provenance") or {}
    scan_src = scan_prov.get("source") or "static code scan"
    # A token without MCP span names gives an attributes-only snapshot. Replacing the
    # scan's span names with that empty list made every step read "not observed".
    kept = []
    for key in ("span_names", "attributes"):
        if not live.get(key) and scan.get(key):
            out[key] = scan[key]
            prov[key] = scan_src
            kept.append(key.replace("_", " "))
    if scan_prov:
        prov["sdk"] = scan_src
        prov["source_languages"] = scan_prov.get("source_languages")
    from_live = [k.replace("_", " ") for k in ("span_names", "attributes") if live.get(k)]
    prov["merged"] = ("scan (sdk + languages" + "".join(f" + {k}" for k in kept)
                      + ") + live Sentry (" + (", ".join(from_live) or "nothing") + ")")
    out["_provenance"] = prov
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Snapshot a Sentry org into observed.json, via the Sentry MCP.")
    p.add_argument("--org", help="Organization slug. Required except with --from-mcp.")
    p.add_argument("--mcp-url", default=None,
                   help="Sentry MCP URL. Default: SENTRY_MCP_URL or https://mcp.sentry.dev/mcp.")
    p.add_argument("--stats-period", default="30d",
                   help="Plan-gated: Developer 7d, Team 14d, Business 30d.")
    p.add_argument("--traces-sample-rate", type=float,
                   help="Record it. Below 5%% every finding degrades to low confidence.")
    p.add_argument("--term", action="append", default=[], metavar="WORD",
                   help="Search attributes for this word (repeatable), one per journey term.")
    p.add_argument("--from-mcp", type=Path,
                   help="Results your own agent saved from the Sentry MCP. No login needed.")
    p.add_argument("--project", action="append", default=[], metavar="SLUG",
                   help="Scope to a project slug (one is used for the MCP reads).")
    p.add_argument("--list-projects", action="store_true",
                   help="Print the org's projects and exit. Use this to choose a scope.")
    p.add_argument("--out", type=Path, help="Write the snapshot here.")
    p.add_argument("--merge-into", type=Path, metavar="OBSERVED_JSON",
                   help="Merge the snapshot into this scan output (ce-work/observed.json) "
                        "in place, keeping the scan's data where Sentry has none.")
    args = p.parse_args(argv)

    from sentry_mcp import McpClient, McpError, McpAuthRequired
    from sentry_mcp import data

    live = None
    if not args.from_mcp or args.list_projects:
        if not args.org:
            print("error: --org is required", file=sys.stderr)
            return 1
        live = McpClient(args.mcp_url)

    try:
        if args.list_projects:
            for pr in data.list_projects(live, args.org):
                print(f"{pr['id']}\t{pr['slug']}\t{pr.get('platform') or ''}")
            return 0
        if not args.out and not args.merge_into:
            print("error: pass --out or --merge-into", file=sys.stderr)
            return 1

        if args.from_mcp:
            span_names, span_ops, attrs = from_mcp(args.from_mcp)
            how = f"saved MCP results ({args.from_mcp})"
        else:
            if len(args.project) > 1:
                print("note: the MCP reads take one project; using "
                      f"'{args.project[0]}'.", file=sys.stderr)
            results = data.snapshot_results(
                live, args.org, project=(args.project or [None])[0],
                terms=args.term, period=args.stats_period)
            span_names, span_ops, attrs = from_results(results, source="the Sentry MCP")
            how = "the Sentry MCP"
    except McpAuthRequired as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except McpError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if not span_ops:
        print("note: no span ops present, so the automatic-vs-custom profile will fall "
              "back to name-based classification.", file=sys.stderr)

    doc = build(
        args.org or "", attrs, span_names,
        span_ops=span_ops, projects=args.project,
        stats_period=args.stats_period,
        traces_sample_rate=args.traces_sample_rate,
    )
    doc["_provenance"]["read_from"] = how
    user = sum(1 for a in attrs
               if (a.get("attributeSource") or {}).get("source_type") == "user")
    summary = (f"{len(attrs)} attributes ({user} customer-defined), "
               f"{len(span_names)} span names")
    if args.out:
        args.out.write_text(json.dumps(doc, indent=2) + "\n")
        print(f"wrote {args.out}: {summary}", file=sys.stderr)
    if args.merge_into:
        try:
            scan = json.loads(args.merge_into.read_text())
        except (OSError, ValueError) as exc:
            print(f"error: cannot read {args.merge_into}: {exc}", file=sys.stderr)
            return 1
        args.merge_into.write_text(json.dumps(merge_scan_into_live(scan, doc), indent=2) + "\n")
        print(f"merged into {args.merge_into}: {summary}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
