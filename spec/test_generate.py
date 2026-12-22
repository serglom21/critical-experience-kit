#!/usr/bin/env python3
"""§5/§6 of the generated spec must match the customer's SDK.

The first version was JS-only. A Python customer got `setAttribute` and
`startSpan` — APIs that do not exist on sentry-sdk — which is the thing this
file guards against.
"""

from __future__ import annotations

import unittest
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from generate import detect_sdks, render_spec, render_why  # noqa: E402
import generate as gen  # noqa: E402


def _rj() -> dict:
    return {
        "id": "checkout", "name": "Checkout",
        "roles": {
            "correlation_key": {"attribute": "checkout.id"},
            "steps": [
                {"id": "started", "span_name": "checkout", "surface": "node"},
                {"id": "submitted", "span_name": "checkout.submitted", "surface": "node"},
            ],
            "outcome": {"attribute": "checkout.outcome", "values": ["completed", "failed"],
                        "success_values": ["completed"]},
            "failure_reason": {"attribute": "checkout.failure_reason"},
            "magnitude": [{"attribute": "checkout.value", "type": "double"}],
            "actor_segment": [],
        },
        "needs_clarification": [],
    }


def _gj() -> dict:
    return {
        "id": "checkout", "name": "Checkout",
        "steps_instrumented": 0, "steps_total": 2,
        "score": 0, "grade": "F", "coverage_state": "absent",
        "caps": [], "dark_segments": [], "notes": [],
        "findings": [{
            "rule": "CE-003", "passed": False, "entity": "checkout",
            "detail": "`checkout` is missing",
            "description": "missing span", "rationale": "x",
        }],
    }


class TestDetectSdks(unittest.TestCase):
    def test_explicit_python_wins(self):
        self.assertEqual(detect_sdks(None, ["python"]), ["python"])

    def test_auto_without_observed_stays_javascript(self):
        """Previous hardcoded output. Fixtures that don't pass --observed must
        not suddenly become Python."""
        self.assertEqual(detect_sdks(None, ["auto"]), ["javascript"])

    def test_auto_uses_installed_sdk_family(self):
        obs = {"sdk": {
            "javascript": {"imported": False, "initialised": False},
            "python": {"imported": True, "initialised": True},
        }}
        self.assertEqual(detect_sdks(obs, ["auto"]), ["python"])

    def test_state_b_uses_source_languages(self):
        """No SDK in the tree — pick the language of the source, not JS by habit."""
        obs = {"sdk": {
            "javascript": {"imported": False, "initialised": False},
            "python": {"imported": False, "initialised": False},
            "any_sdk_present": False,
        }, "source_languages": ["python"]}
        self.assertEqual(detect_sdks(obs, ["auto"]), ["python"])


class TestApiSection(unittest.TestCase):
    def test_python_spec_does_not_tell_them_to_call_setAttribute(self):
        text = render_spec(_rj(), _gj(), {"org": "t", "stats_period": "x"}, ["python"])
        body = text.split("## 6.")[0]
        self.assertIn("start_transaction", body)
        self.assertIn("set_data", body)
        self.assertNotIn("span.setAttribute", body)
        self.assertNotIn("Sentry.startSpan", body)

    def test_javascript_spec_still_uses_startSpan(self):
        text = render_spec(_rj(), _gj(), {"org": "t", "stats_period": "x"}, ["javascript"])
        body = text.split("## 6.")[0]
        self.assertIn("Sentry.startSpan", body)
        self.assertNotIn("start_transaction", body)

    def test_python_do_not_use_table_names_the_orphan_span_trap(self):
        text = render_spec(_rj(), _gj(), {"org": "t", "stats_period": "x"}, ["python"])
        self.assertIn("dropped silently", text)

    def test_no_companion_section_5_stays_span_only(self):
        """A span-only gap used to still list logger/metrics in §5 because the
        generator dumped the whole SDK surface. Companions are opt-in: here no
        run can fail and every run is sampled, so spans are enough."""
        rj = _rj()
        rj["roles"]["outcome"]["values"] = ["completed", "rejected"]
        text = render_spec(rj, _gj(), _doc(1.0), ["javascript"])
        body = text.split("## 6.")[0]
        self.assertNotIn("Sentry.logger", body)
        self.assertNotIn("Sentry.metrics.count", body)
        self.assertNotIn("captureException", body)


def _finding(rule: str, entity: str = "", detail: str = "missing") -> dict:
    return {
        "rule": rule, "passed": False, "entity": entity,
        "detail": detail, "description": "x", "rationale": "x",
    }


def _gap(*findings: dict) -> dict:
    g = _gj()
    g["findings"] = list(findings)
    return g


def _doc(rate=None) -> dict:
    d: dict = {"org": "t", "stats_period": "x"}
    if rate is not None:
        d["traces_sample_rate"] = rate
    return d


class TestCompanionSignals(unittest.TestCase):
    def test_ce008_declined_asks_captureException_and_still_the_attribute(self):
        """Wrong output was a span-only CE-008 ask, so Issues never saw the
        coded reason."""
        rj = _rj()
        rj["roles"]["outcome"]["values"] = ["authorized", "declined"]
        gj = _gap(_finding("CE-008", "checkout.failure_reason"))
        text = render_spec(rj, gj, _doc(), ["javascript"])
        self.assertIn("MUST carry `checkout.failure_reason`", text)
        self.assertIn("captureException", text)
        self.assertIn("capture_exception", text)
        self.assertIn("Fingerprint", text)
        why = render_why(rj, gj)
        self.assertIn("Issues group by coded reason.", why)

    def test_abandoned_only_does_not_ask_captureException(self):
        """Wrong output treated abandoned as a triageable failure and asked
        for captureException on a journey that never throws."""
        rj = _rj()
        rj["roles"]["outcome"]["values"] = ["completed", "abandoned"]
        gj = _gap(_finding("CE-008", "checkout.failure_reason"))
        text = render_spec(rj, gj, _doc(), ["javascript"])
        self.assertIn("MUST carry `checkout.failure_reason`", text)
        self.assertNotIn("captureException", text)
        self.assertNotIn("capture_exception", text)

    def test_ce009_low_sample_rate_asks_application_metrics_not_increment(self):
        """Wrong output was the v9 'metrics namespace is dead' line, so the
        spec forbade the API that would keep magnitude under 1% sampling."""
        gj = _gap(_finding("CE-009", "checkout.value"))
        text = render_spec(_rj(), gj, _doc(0.01), ["javascript"])
        body = text.split("## 6.")[0]
        self.assertIn("Sentry.metrics.count", body)
        self.assertIn("**double**", body)
        self.assertNotIn("increment", body)
        why = render_why(_rj(), gj, {"traces_sample_rate": 0.01})
        self.assertIn("A metric keeps the exact value when spans are sampled.", why)

    def test_ce009_full_sample_or_unset_stays_span_attribute(self):
        """Wrong output always recommended metrics whenever CE-009 failed."""
        gj = _gap(_finding("CE-009", "checkout.value"))
        for rate in (1.0, None):
            text = render_spec(_rj(), gj, _doc(rate), ["javascript"])
            body = text.split("## 6.")[0]
            self.assertNotIn("Sentry.metrics.count", body, f"rate={rate}")
            self.assertIn("checkout.value", body)

    def test_unknown_sample_rate_does_not_invent_a_metric(self):
        """Wrong output assumed traces were sampled and asked for a metric with no
        rate on the snapshot. A failed run still gets its log: that no longer
        depends on the rate."""
        gj = _gap(_finding("CE-004", "checkout.id"))
        text = render_spec(_rj(), gj, _doc(), ["javascript"])
        body = text.split("## 6.")[0]
        self.assertNotIn("Sentry.metrics", body)
        self.assertIn("checkout.id", body)

    def test_ce004_low_sample_rate_asks_structured_log(self):
        """Wrong output left correlation-key gaps span-only, so a 1% sample
        rate dropped the instance that logs would have kept."""
        gj = _gap(_finding("CE-004", "checkout.id"))
        text = render_spec(_rj(), gj, _doc(0.01), ["javascript"])
        body = text.split("## 6.")[0]
        self.assertIn("Sentry.logger", body)
        self.assertIn("enableLogs", body)
        why = render_why(_rj(), gj, {"traces_sample_rate": 0.01})
        self.assertIn("A log holds the detail a span attribute cannot.", why)

    def test_python_error_companion_uses_capture_exception_not_setAttribute(self):
        rj = _rj()
        rj["roles"]["outcome"]["values"] = ["authorized", "declined"]
        gj = _gap(_finding("CE-008", "checkout.failure_reason"))
        text = render_spec(rj, gj, _doc(), ["python"])
        body = text.split("## 6.")[0]
        self.assertIn("capture_exception", body)
        self.assertNotIn("span.setAttribute", body)
        self.assertNotIn("Sentry.startSpan", body)


class TestSignalSelection(unittest.TestCase):
    """The skill's rule: choose the signal for each fact, one signal per fact, each tied
    to a ranked question. Sampling is an input, not the gate."""

    def _rj_failed(self):
        rj = _rj()
        rj["roles"]["outcome"]["values"] = ["completed", "failed"]
        return rj

    def test_failed_run_gets_error_and_log_even_at_full_sampling(self):
        """Wrong output (old policy) gave a failed run no log at 100% sampling, so
        the failure detail a span attribute cannot hold was never captured."""
        from signals_policy import companions
        import generate
        kinds = {c["kind"] for c in generate.companion_signals(self._rj_failed(), _gj(), {"traces_sample_rate": 1.0})}
        self.assertEqual(kinds, {"error", "log"})

    def test_rejected_run_gets_no_error_and_no_log_by_default(self):
        import generate
        rj = _rj()
        rj["roles"]["outcome"]["values"] = ["completed", "rejected"]
        self.assertEqual(generate.companion_signals(rj, _gj(), {"traces_sample_rate": 1.0}), [])

    def test_rejected_log_only_when_the_person_asked(self):
        import generate
        rj = _rj()
        rj["roles"]["outcome"]["values"] = ["completed", "rejected"]
        rj["signals"] = {"log_rejected": True}
        kinds = [c["kind"] for c in generate.companion_signals(rj, _gj(), {"traces_sample_rate": 1.0})]
        self.assertEqual(kinds, ["log"])

    def test_declined_signal_is_not_emitted(self):
        import generate
        rj = self._rj_failed()
        rj["signals"] = {"declined": ["log"]}
        kinds = {c["kind"] for c in generate.companion_signals(rj, _gj(), {"traces_sample_rate": 1.0})}
        self.assertEqual(kinds, {"error"})

    def test_at_most_three_metrics(self):
        import generate
        rj = self._rj_failed()
        rj["business_impact"] = "critical"
        p = generate.signal_plan(rj, _gj(), {"traces_sample_rate": 0.01})
        self.assertLessEqual(len(p["metrics"]), 3)

    def test_existing_logger_is_reused_not_duplicated(self):
        import generate
        rj = self._rj_failed()
        rj["existing_signals"] = {"loggers": ["logger.error"]}
        text = " ".join(c["text"] for c in generate.companion_signals(rj, _gj(), {"traces_sample_rate": 1.0}))
        self.assertIn("already logs through `logger.error`", text)

    def test_spans_enough_is_stated_with_a_reason(self):
        import generate
        rj = _rj()
        rj["roles"]["outcome"]["values"] = ["completed", "rejected"]
        p = generate.signal_plan(rj, _gj(), {"traces_sample_rate": 1.0})
        self.assertTrue(p["spans_enough"])
        self.assertIn("every run is sampled", p["spans_enough"])

    def test_unknown_sample_rate_is_spans_only_not_spans_enough(self):
        """Wrong output claimed spans were enough with no sample rate on record."""
        import generate
        rj = _rj()
        rj["roles"]["outcome"]["values"] = ["completed", "rejected"]
        p = generate.signal_plan(rj, _gj(), None)
        self.assertIsNone(p["spans_enough"])
        self.assertIn("not known", p["spans_only_note"])

    def test_critical_metric_only_when_a_person_set_critical(self):
        import generate
        rj = self._rj_failed()
        self.assertFalse(generate.signal_plan(rj, _gj(), {"traces_sample_rate": 1.0})["metrics"])
        rj["business_impact"] = "critical"
        names = [m["name"] for m in generate.signal_plan(rj, _gj(), {"traces_sample_rate": 1.0})["metrics"]]
        self.assertIn("<journey>.value", names)


class TestScrubSafeNames(unittest.TestCase):
    def test_ce014_failure_becomes_a_rename_requirement(self):
        """Wrong output: no rule looked at names, so `checkout.order_8f3a9c1d22` passed
        and every query on it later returned nothing."""
        import generate
        gj = _gap(_finding("CE-014", "checkout.order_8f3a9c1d22",
                           "names that embed variable data: `checkout.order_8f3a9c1d22`"))
        reqs = generate.build_requirements(_rj(), gj, _doc())
        r = [x for x in reqs if x["rule"] == "CE-014"]
        self.assertEqual(len(r), 1)
        self.assertIn("variable data", r[0]["text"])


class TestQuestions(unittest.TestCase):
    def test_every_requirement_traces_to_a_question_or_is_exempt(self):
        import generate
        gj = _gap(_finding("CE-008", "checkout.failure_reason"), _finding("CE-004", "checkout.id"))
        reqs = generate.build_requirements(_rj(), gj, _doc())
        for r in reqs:
            self.assertTrue(r.get("serves") or r["rule"] in {"-", "PROV", "CE-001", "CE-002",
                            "CE-006", "CE-007", "CE-012", "CE-013"}, r["rule"])

    def test_recorded_questions_defer_requirements_nobody_asked_for(self):
        """'No question, no requirement': a segment ask is dropped when the person's
        questions never ask about segments."""
        import generate
        rj = _rj()
        rj["questions"] = ["Q1", "Q2"]
        rj["roles"]["actor_segment"] = [{"attribute": "plan"}]
        gj = _gap(_finding("CE-011", "plan"))
        reqs, deferred = generate.build_requirements_ex(rj, gj, _doc())
        self.assertFalse([r for r in reqs if r["rule"] == "CE-011"])
        self.assertEqual([r["rule"] for r in deferred], ["CE-011"])

    def test_unrecorded_questions_assume_the_starter_set_and_drop_nothing(self):
        import generate
        gj = _gap(_finding("CE-011", "plan"))
        rj = _rj()
        rj["roles"]["actor_segment"] = [{"attribute": "plan"}]
        reqs, deferred = generate.build_requirements_ex(rj, gj, _doc())
        self.assertFalse(deferred)

    def test_a_custom_question_keeps_the_step_requirements(self):
        """Wrong output dropped CE-003/CE-004 when only Q1, Q2, Q6 and a custom 'why do
        orders stall' question were asked: the custom question needs the steps."""
        import generate
        rj = _rj()
        rj["questions"] = ["Q1", "Why do orders stall?"]
        gj = _gap(_finding("CE-003", "checkout"))
        reqs, deferred = generate.build_requirements_ex(rj, gj, _doc())
        self.assertTrue([r for r in reqs if r["rule"] == "CE-003"])
        self.assertFalse(deferred)

    def test_custom_questions_are_numbered_from_q9(self):
        import questions as Q
        qs = Q.normalise(["Q1", "Which warehouse is slowest?"])
        self.assertEqual([q["id"] for q in qs], ["Q1", "Q9"])


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestAbsentJourneys(unittest.TestCase):
    """First run on Supabase: both kept journeys had zero spans. `sentry-cex report` printed
    'error: nothing to generate.' and stopped, with no hint that --include-absent exists."""

    def _run(self, *extra):
        import contextlib
        import io
        import json as _json
        import tempfile
        d = Path(tempfile.mkdtemp())
        (d / "resolved.json").write_text(_json.dumps({"journeys": [_rj()]}))
        (d / "gap.json").write_text(_json.dumps({"org": "demo", "stats_period": "static scan", "journeys": [_gj()]}))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = gen.main(["--resolved", str(d / "resolved.json"), "--gap", str(d / "gap.json"),
                           "--out-dir", str(d / "specs"), *extra])
        return rc, err.getvalue(), d

    def test_error_names_the_way_forward(self):
        rc, err, _ = self._run()
        self.assertEqual(rc, 2)
        self.assertIn("no instrumentation yet (checkout)", err)
        self.assertIn("sentry-cex report --include-absent", err)

    def test_include_absent_writes_the_spec(self):
        rc, _, d = self._run("--include-absent")
        self.assertEqual(rc, 0)
        self.assertTrue((d / "specs" / "checkout-SPEC.md").exists())


class TestGoAndStateB(unittest.TestCase):
    """supabase/auth: a Go service with no Sentry SDK got a spec documenting @sentry/* v10,
    forbidding span.setData (Go's attribute API), telling the agent not to modify an
    init() that did not exist, and forbidding the dependency it needed."""

    NO_SDK_GO = {"sdk": {"any_sdk_present": False, "javascript": {}, "python": {}, "go": {}},
                 "source_languages": ["go", "javascript"],
                 "source_language_files": {"go": 413, "javascript": 3}}

    def spec(self, observed):
        sdks = gen.detect_sdks(observed, ["auto"])
        return sdks, render_spec(_rj(), _gj(), {"org": "t", "stats_period": "x"}, sdks, observed)

    def test_dominant_language_wins_when_no_sdk(self):
        self.assertEqual(gen.detect_sdks(self.NO_SDK_GO, ["auto"]), ["go"])

    def test_installed_go_sdk_is_detected(self):
        obs = {"sdk": {"any_sdk_present": True, "go": {"imported": True}}}
        self.assertEqual(gen.detect_sdks(obs, ["auto"]), ["go"])

    def test_go_spec_uses_go_apis_only(self):
        _, text = self.spec(self.NO_SDK_GO)
        self.assertIn("`sentry-go`", text)
        self.assertIn("span.SetData(", text)
        self.assertIn("root.Description", text)
        self.assertNotIn("Sentry.startSpan", text)
        self.assertNotIn("| `span.setData(...)` |", text)   # the JS row that forbade Go's API

    def test_state_b_asks_for_setup_not_to_preserve_init(self):
        _, text = self.spec(self.NO_SDK_GO)
        self.assertIn("MUST be installed and initialised", text)
        self.assertIn("### Setup", text)
        self.assertIn("go get github.com/getsentry/sentry-go", text)
        self.assertNotIn("Existing `Sentry.init()` options", text)
        self.assertNotIn("refactor unrelated code; add dependencies", text)
        self.assertIn("Not installed", text)

    def test_with_an_sdk_the_init_guard_stays(self):
        obs = {"sdk": {"any_sdk_present": True, "javascript": {"imported": True}}}
        _, text = self.spec(obs)
        self.assertIn("Existing `Sentry.init()` options", text)
        self.assertNotIn("### Setup", text)

    def test_telemetry_observed_is_never_state_b(self):
        self.assertFalse(gen.sdk_absent({"span_names": []}))

