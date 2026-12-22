#!/usr/bin/env python3
"""
Static code scan → `observed.json`. The path for services with no live telemetry.

Three starting states have to work equally well, and only one of them has spans
to read:

  A. Sentry installed, no journey coverage    → telemetry works; use `sentry-cex local`
  B. **Sentry not installed at all**          → no telemetry exists. This.
  C. Some custom instrumentation, improvable  → either; this shows intent even
                                                where a path never got exercised

For B and C, the source is the only evidence available. This produces the same
`observed.json` shape the rest of the pipeline consumes, so `sentry-cex gap`,
`sentry-cex profile`, and `sentry-cex spec` all work unchanged — with provenance stamped so
nobody mistakes intent for behaviour.

**What this can and cannot tell you.** It sees instrumentation that was *written*.
It cannot see whether it *runs*, how often, or what a value's runtime type is —
`cart.value: cart.total` could be either. Counts are synthetic, so
`_synthetic_counts` is set and the gap analyzer suppresses extent rather than
printing a fabricated percentage.

Languages: JS/TS (`@sentry/*`) and Python (`sentry_sdk`). Both SDK families are
detected separately, so "no SDK anywhere" is reported as a finding rather than as
zero coverage — those need different conversations.

Usage:
    sentry-cex scan --repo /path/to/service --out observed.json
    sentry-cex scan --repo . --out observed.json --org acme --journey-prefix checkout
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "eval"))

JS_SUFFIX = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}
PY_SUFFIX = {".py"}
GO_SUFFIX = {".go"}
SKIP_DIRS = {"node_modules", ".git", "dist", "build", ".next", "coverage", "venv",
             ".venv", "__pycache__", "site-packages", ".tox", "target", "vendor",
             ".aws", ".ssh", ".gnupg", ".secrets", ".env"}
SKIP_NAME = re.compile(r"\.(test|spec|stories|d)\.[tj]sx?$|^(test_|conftest\.py$)")
SECRET_FILES = {".env", "credentials.json", "credentials.yml", "credentials.yaml",
                "id_rsa", "id_ed25519", "service-account.json"}
SECRET_SUFFIX = {".pem", ".p12", ".pfx", ".key"}

# --- SDK presence -----------------------------------------------------------
JS_SDK = re.compile(r"""["']@sentry/(node|browser|react|nextjs|vue|angular|svelte|"""
                    r"""remix|sveltekit|astro|bun|deno|aws-serverless|google-cloud"""
                    r"""-serverless|nestjs|solid|solidstart|ember|gatsby|electron|"""
                    r"""react-native|capacitor|cloudflare|core)["']""")
# Any mention of the module counts. Matching only `import sentry_sdk` missed
# `import os, sentry_sdk` — a comma-separated import — and reported a fully
# instrumented service as having no SDK at all.
PY_SDK = re.compile(r"\bsentry_sdk\b")
JS_INIT = re.compile(r"Sentry\.init\s*\(")
PY_INIT = re.compile(r"sentry_sdk\.init\s*\(")

# --- Python instrumentation -------------------------------------------------
PY_SPAN_START = re.compile(r"sentry_sdk\.start_(transaction|span)\s*\(")
PY_NAME_KW = re.compile(r"""\b(?:name|description)\s*=\s*['"]([^'"]+)['"]""")
PY_OP_KW = re.compile(r"""\bop\s*=\s*['"]([^'"]+)['"]""")
PY_SET_ATTR = re.compile(r"""\.set_(?:attribute|data|tag)\s*\(\s*['"]([^'"]+)['"]""")


def _is_secret_path(p: Path) -> bool:
    if p.name in SECRET_FILES or p.name.startswith(".env."):
        return True
    return p.suffix.lower() in SECRET_SUFFIX


def _iter_files(root: Path, suffixes: set[str]):
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix not in suffixes:
            continue
        if any(part in SKIP_DIRS for part in p.parts) or SKIP_NAME.search(p.name):
            continue
        if _is_secret_path(p):
            continue
        yield p


GO_IMPORT = re.compile(r'"github\.com/getsentry/sentry-go(?:/[\w./-]+)?"')
GO_INIT = re.compile(r"\bsentry\.Init\s*\(")
GO_TX = re.compile(r'\bsentry\.StartTransaction\s*\([^,]+,\s*"([^"]+)"')
GO_DESC = re.compile(r'\.Description\s*=\s*"([^"]+)"')
GO_DATA = re.compile(r'\.SetData\(\s*"([^"]+)"\s*,\s*([^)\n]+)\)')


def scan_go(root: Path) -> tuple[dict[str, str], dict[str, list[str]], bool, bool]:
    """sentry-go, by regex. supabase/auth (Go) was scanned as 'no SDK, no source
    languages', so its spec documented the JavaScript SDK. Span names in sentry-go are the
    transaction name for a root and `Description` for a child; attributes are `SetData`.
    Test files are skipped: their spans are not the product's."""
    names: dict[str, str] = {}
    attrs: dict[str, list[str]] = {}
    imported = initialised = False
    for p in _iter_files(root, GO_SUFFIX):
        if p.name.endswith("_test.go"):
            continue
        try:
            text = p.read_text(errors="ignore")
        except OSError:
            continue
        if "sentry" not in text:
            continue
        imported = imported or bool(GO_IMPORT.search(text))
        initialised = initialised or bool(GO_INIT.search(text))
        for m in GO_TX.finditer(text):
            names.setdefault(m.group(1), "")
        for m in GO_DESC.finditer(text):
            names.setdefault(m.group(1), "")
        for m in GO_DATA.finditer(text):
            attrs.setdefault(m.group(1), []).append(m.group(2).strip())
    return names, attrs, imported, initialised


def scan_python(root: Path) -> tuple[dict[str, str], dict[str, list[str]], bool, bool]:
    """Returns (name→op, attribute→[value exprs], sdk_imported, sdk_initialised)."""
    from grade import _balanced, _split_top_level, strip_comments  # reuse the JS helpers

    names: dict[str, str] = {}
    attrs: dict[str, list[str]] = {}
    imported = initialised = False

    for path in _iter_files(root, PY_SUFFIX):
        raw = path.read_text(errors="replace")
        # Python comments are `#`; strip_comments handles // and /* */. Do a cheap
        # line-level pass instead, preserving string literals well enough.
        text = "\n".join(re.sub(r"(?<!['\"])#.*$", "", ln) for ln in raw.splitlines())
        if PY_SDK.search(raw):
            imported = True
        if PY_INIT.search(raw):
            initialised = True

        for m in PY_SPAN_START.finditer(text):
            paren = text.find("(", m.end() - 1)
            body, _ = _balanced(text, paren, "(", ")")
            nm = PY_NAME_KW.search(body)
            if nm:
                op = PY_OP_KW.search(body)
                names[nm.group(1)] = op.group(1) if op else ""

        for m in PY_SET_ATTR.finditer(text):
            paren = text.rfind("(", 0, m.end())
            body, _ = _balanced(text, paren, "(", ")")
            parts = _split_top_level(body)
            if len(parts) >= 2:
                attrs.setdefault(m.group(1), []).append(parts[1].strip())
    return names, attrs, imported, initialised


def scan_js(root: Path) -> tuple[dict[str, str], dict[str, list[str]], bool, bool]:
    from grade import NAME_KEY, SPAN_START, _balanced, scan_repo, strip_comments

    s = scan_repo(root)                       # reuses the tested grader scanner
    names: dict[str, str] = {n: "" for n in s.span_names}

    # scan_repo does not retain the op, and the profile needs it.
    op_key = re.compile(r"""\bop\s*:\s*['"`]([^'"`]+)['"`]""")
    imported = initialised = False
    for path in _iter_files(root, JS_SUFFIX):
        raw = path.read_text(errors="replace")
        if JS_SDK.search(raw):
            imported = True
        if JS_INIT.search(raw):
            initialised = True
        text = strip_comments(raw)
        for m in SPAN_START.finditer(text):
            paren = text.find("(", m.end() - 1)
            body, _ = _balanced(text, paren, "(", ")")
            head = body[:400]
            nm, op = NAME_KEY.search(head), op_key.search(head)
            if nm and op:
                names[nm.group(1)] = op.group(1)
    return names, dict(s.attributes), imported, initialised


SDK_PREFIXES = ("sentry.", "http.", "db.", "server.", "client.", "url.", "otel.",
                "user_agent.", "network.", "messaging.", "gen_ai.", "browser.",
                "device.", "os.", "process.", "thread.", "code.", "span.", "trace.",
                "resource.", "faas.", "cloud.", "k8s.", "telemetry.", "service.")

STRINGY = ("String(", ".toString(", ".toFixed(", "JSON.stringify(", "str(", "f\"", "f'")


def guess_type(values: list[str]) -> str:
    """Source can rarely prove a type. Only claim one when the literal says so."""
    for v in values:
        v = v.strip()
        if re.fullmatch(r"""['"`].*['"`]""", v, re.S) or any(t in v for t in STRINGY):
            return "string"
        if v in ("True", "False", "true", "false"):
            return "boolean"
    for v in values:
        v = v.strip()
        if re.fullmatch(r"-?\d+(\.\d+)?", v) or re.search(
                r"\b(Number|parseFloat|parseInt|float|int)\s*\(", v):
            return "number"
    return "string"      # unprovable → the conservative choice, flagged below


# --------------------------------------------------------------------------
# Existing signals: loggers and metrics the code already has, so the spec reuses them by
# name instead of adding a second one (skill rule: "no second counter for an outcome the
# code already counts"). Static, best-effort, capped; never a frequency.
# --------------------------------------------------------------------------

LOGGER_USE = re.compile(r"\b(logger|log|logging|structlog|loguru)\.(debug|info|warn|warning|error|exception|critical|fatal)\s*\(")
LOGGER_LIB = re.compile(r"""["'](pino|winston|bunyan|log4js)["']|\b(?:import|from)\s+(structlog|loguru)\b|\blogging\.getLogger\b""")
METRIC_NAME = re.compile(
    r"""(?:\.(?:increment|incr|decrement|gauge|timing|histogram|distribution|count)\s*\(\s*|"""
    r"""new\s+(?:\w+\.)?(?:Counter|Gauge|Histogram|Summary)\s*\(\s*\{[^}]*?name\s*:\s*|"""
    r"""\b(?:Counter|Gauge|Histogram|Summary)\s*\(\s*|"""
    r"""\.create(?:Counter|Histogram|UpDownCounter|ObservableGauge)\s*\(\s*)["']([\w.:/-]+)["']""")
SENTRY_LOGGER = re.compile(r"\b(?:Sentry|sentry_sdk)\.logger\b")
SENTRY_METRICS = re.compile(r"\b(?:Sentry|sentry_sdk)\.metrics\.(?:count|gauge|distribution)\b")
CAPTURE_CALL = re.compile(r"\b(?:Sentry\.captureException|sentry_sdk\.capture_exception|sentry\.CaptureException)\s*\(")
ENABLE_LOGS = re.compile(r"\benableLogs\s*:\s*true|\b_experiments\s*=\s*\{[^}]*enable_logs|\benable_logs\s*=\s*True")
SAMPLER = re.compile(r"\b(?:tracesSampler|traces_sampler)\b")
SCRUB_HOOK = re.compile(r"\b(?:beforeSend|before_send|beforeSendSpan|before_send_transaction|ignoreSpans)\b")
PROPAGATION = re.compile(r"\b(?:tracePropagationTargets|trace_propagation_targets)\b")


SAMPLE_RATE_LITERAL = re.compile(r"\btraces_?[sS]ample_?[rR]ate\s*[:=]\s*(0?\.\d+|[01](?:\.0+)?)\s*[,)}\n]")


def scan_sample_rate(root: Path) -> float | None:
    """The trace sample rate if source states ONE literal value; otherwise unknown.

    A literal in `Sentry.init` can still be overridden by an environment variable or a
    sampler function, so this is a hint the spec labels as such; two different literals
    mean unknown, never a guess.
    """
    seen: set[float] = set()
    for p in _iter_files(root, JS_SUFFIX | PY_SUFFIX):
        try:
            text = p.read_text(errors="ignore")
        except OSError:
            continue
        for m in SAMPLE_RATE_LITERAL.finditer(text):
            try:
                seen.add(float(m.group(1)))
            except ValueError:
                pass
    return seen.pop() if len(seen) == 1 else None


def scan_signals(root: Path) -> dict:
    loggers: dict[str, int] = {}
    metrics: dict[str, int] = {}
    found = {"sentry_logger": False, "sentry_metrics": False, "enable_logs": False,
             "traces_sampler": False, "scrub_hook": False, "propagation_targets": False}
    captures = 0
    libs: set[str] = set()
    for p in _iter_files(root, JS_SUFFIX | PY_SUFFIX | GO_SUFFIX):
        try:
            text = p.read_text(errors="ignore")
        except OSError:
            continue
        for m in LOGGER_USE.finditer(text):
            loggers[f"{m.group(1)}.{m.group(2)}"] = loggers.get(f"{m.group(1)}.{m.group(2)}", 0) + 1
        for m in LOGGER_LIB.finditer(text):
            libs.add(next((g for g in m.groups() if g), "logging"))
        for m in METRIC_NAME.finditer(text):
            metrics[m.group(1)] = metrics.get(m.group(1), 0) + 1
        found["sentry_logger"] |= bool(SENTRY_LOGGER.search(text))
        found["sentry_metrics"] |= bool(SENTRY_METRICS.search(text))
        found["enable_logs"] |= bool(ENABLE_LOGS.search(text))
        found["traces_sampler"] |= bool(SAMPLER.search(text))
        found["scrub_hook"] |= bool(SCRUB_HOOK.search(text))
        found["propagation_targets"] |= bool(PROPAGATION.search(text))
        captures += len(CAPTURE_CALL.findall(text))
    top = lambda d, n: [k for k, _ in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]  # noqa: E731
    return {"loggers": top(loggers, 3), "logger_libraries": sorted(libs),
            "metrics": top(metrics, 5), "capture_calls": captures, **found}


def build(root: Path, org: str) -> dict:
    js_names, js_attrs, js_imp, js_init = scan_js(root)
    py_names, py_attrs, py_imp, py_init = scan_python(root)
    go_names, go_attrs, go_imp, go_init = scan_go(root)

    names = {**js_names, **py_names, **go_names}
    attrs: dict[str, list[str]] = {}
    for d in (js_attrs, py_attrs, go_attrs):
        for k, v in d.items():
            attrs.setdefault(k, []).extend(v)

    unprovable = []
    attributes = []
    for key in sorted(attrs):
        t = guess_type(attrs[key])
        literal = any(
            re.fullmatch(r"""['"`].*['"`]|-?\d+(\.\d+)?""", v.strip(), re.S)
            or v.strip() in ("True", "False", "true", "false")
            for v in attrs[key])
        if not literal:
            unprovable.append(key)
        attributes.append({
            "key": key, "name": key, "attributeType": t,
            "attributeSource": {"source_type": "sentry" if key.startswith(SDK_PREFIXES)
                                else "user"},
            "type_from_source": "literal" if literal else "unprovable",
            "source_expressions": attrs[key][:3],
        })

    langs: set[str] = set()
    lang_files: dict[str, int] = {}
    for p in _iter_files(root, JS_SUFFIX | PY_SUFFIX | GO_SUFFIX):
        lang = ("javascript" if p.suffix in JS_SUFFIX else
                "python" if p.suffix in PY_SUFFIX else "go")
        langs.add(lang)
        lang_files[lang] = lang_files.get(lang, 0) + 1

    return {
        "org": org,
        "dataset": "spans",
        "stats_period": "static-code-scan",
        "traces_sample_rate": scan_sample_rate(root),
        # Counts are synthetic — every span "seen" once, because source has no
        # frequency. `_synthetic_counts` tells the analyzer to suppress extent
        # instead of printing a fabricated percentage.
        "span_names": [{"name": n, "count": 1} for n in sorted(names)],
        "span_ops": [{"op": o, "count": 1} for o in sorted({v for v in names.values() if v})],
        "span_pairs": [{"name": n, "op": o, "count": 1} for n, o in sorted(names.items())],
        "attributes": attributes,
        "example_traces": {},
        "_synthetic_counts": True,
        "sdk": {
            "javascript": {"imported": js_imp, "initialised": js_init},
            "python": {"imported": py_imp, "initialised": py_init},
            "go": {"imported": go_imp, "initialised": go_init},
            # `init(...)` counts as presence on its own: an import can be missed by
            # a regex (aliased, re-exported, comma-separated), but an init call is
            # unambiguous proof the SDK is in the tree.
            "any_sdk_present": js_imp or py_imp or js_init or py_init or go_imp or go_init,
            "any_sdk_initialised": js_init or py_init or go_init,
        },
        "source_languages": sorted(langs),
        # A Go service with a few helper .js files must get the Go spec, not both.
        "source_language_files": lang_files,
        "_provenance": {
            "source": f"static code scan of {root} (gap/code_scan.py)",
            "means": "instrumentation that was WRITTEN. It does not show whether the "
                     "code runs, how often, or what a value's runtime type is.",
            "counts": "SYNTHETIC (1 per span). Extent is suppressed downstream.",
            "attributeType": "inferred from literals where possible; otherwise "
                             "defaulted to string and listed in unprovable_types",
            "attributeSource": "HEURISTIC (namespace prefix)",
            "source_languages": "file suffixes walked, excluding SKIP_DIRS — used by "
                                "spec generation when no SDK is installed (State B)",
            "traces_sample_rate": "a single literal found in source, else null. Source can be "
                                  "overridden by env or a sampler, so treat it as a hint.",
            "signals": "HEURISTIC regex over source: existing loggers, metric names and "
                       "Sentry capture/log/metric calls, so specs reuse them by name. "
                       "Never a frequency.",
            "next": "run `sentry-cex local` once the service emits, to confirm these spans "
                    "actually execute and to resolve value types",
        },
        "unprovable_types": unprovable,
        "signals": scan_signals(root),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Derive an observed.json from source, for services with no telemetry.")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--org", default="static-scan")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.repo)
    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 1

    doc = build(root, args.org)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2) + "\n")

    sdk = doc["sdk"]
    n_spans, n_user = len(doc["span_names"]), sum(
        1 for a in doc["attributes"] if a["attributeSource"]["source_type"] == "user")
    if not args.quiet:
        if not sdk["any_sdk_present"]:
            print("No Sentry SDK found in this repo.\n"
                  "  This is state B: nothing to validate against telemetry. The journey "
                  "spec will need to include SDK install and init.\n"
                  "  `sentry-cex spec --include-absent` generates it anyway.", file=sys.stderr)
        elif not sdk["any_sdk_initialised"]:
            print("Sentry SDK is imported but no `init(...)` call was found — "
                  "check whether initialisation lives in config or a framework hook.",
                  file=sys.stderr)
        langs = [k for k in ("javascript", "python", "go")
                 if sdk[k]["imported"] or sdk[k]["initialised"]]
        print(f"scanned {root} · SDK: {', '.join(langs) or 'none'} · "
              f"{n_spans} span name(s) · {n_user} customer-defined attribute(s) → {args.out}",
              file=sys.stderr)
        if doc["unprovable_types"]:
            print(f"note: {len(doc['unprovable_types'])} attribute type(s) not provable "
                  "from source — confirm with `sentry-cex local`: "
                  + ", ".join(doc["unprovable_types"][:5]), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
