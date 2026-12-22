#!/usr/bin/env python3
"""
Tests for `sentry-cex review`.

The wrong path was: discover proposed `web`, nobody edited YAML, report spec'd
a frontend directory. Default-drop + POST apply + the `.reviewed` stamp are
what close that.
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from review import (  # noqa: E402
    MAX_PICKS,
    _page,
    main as review_main,
    write_agent_task,
    apply_decisions,
    dump_journeys,
    expected_name,
    serve,
    suggest_drop,
)


SAMPLE = {
    "version": 1,
    "journeys": [
        {
            "id": "checkout",
            "name": "Checkout",
            "source": "discovered:code",
            "steps": [
                {"id": "session", "surface": "node",
                 "evidence": "POST /api/checkout/session (src/checkout/routes.ts)"},
                {"id": "confirm", "surface": "node",
                 "evidence": "POST /api/checkout (src/checkout/routes.ts)"},
            ],
        },
        {
            "id": "web",
            "name": "Web",
            "source": "discovered:code",
            "steps": [
                {"id": "index", "surface": "browser",
                 "evidence": "GET / (src/web/index.ts)"},
                {"id": "page", "surface": "browser",
                 "evidence": "GET /app (src/web/app.ts)"},
            ],
        },
    ],
}


class TestDefaultDrop(unittest.TestCase):
    def test_web_defaults_to_drop(self):
        """`web` used to ship as a kept journey because propose saw src/web/
        routes. The review page must default it to drop."""
        self.assertTrue(suggest_drop({"id": "web", "name": "Web"}))
        self.assertFalse(suggest_drop({"id": "checkout", "name": "Checkout"}))
        html = _page(SAMPLE).decode()
        # Nothing is pre-selected: every journey starts on Skip, including real ones.
        self.assertIn('name="impact-web" value="" checked', html)
        self.assertIn('name="impact-checkout" value="" checked', html)
        self.assertNotIn('value="critical" checked', html)
        # success_values must never be pre-filled — that is inferring
        # which outcomes count as success.
        self.assertIn('name="success-checkout" value=""', html)
        self.assertIn("Likely not journeys", html)
        self.assertGreater(html.find('class="unlikely"'), html.find("impact-checkout"))
        self.assertGreater(html.find("impact-web"), html.find('class="unlikely"'))

    def test_open_questions_are_not_on_the_page(self):
        doc = json.loads(json.dumps(SAMPLE))
        doc["journeys"][0]["needs_clarification"] = ["Step order was proposed — confirm."]
        self.assertNotIn("Step order was proposed", _page(doc).decode())

    def test_review_is_pick_a_few_not_drop_the_rest(self):
        """The old page kept all 14 Supabase candidates by default, so choosing 3 meant
        clicking Drop on 11, plus a separate impact radio (starting at 'unset') per row."""
        html = _page(SAMPLE).decode()
        self.assertNotIn('value="keep"', html)
        self.assertNotIn('value="drop"', html)
        self.assertIn(f"const MAX_PICKS = {MAX_PICKS};", html)
        for level in ("Skip", "Normal", "Important", "Critical"):
            self.assertIn(f"<span>{level}</span>", html)


class TestGuidedPage(unittest.TestCase):
    def test_page_explains_evidence_and_contract(self):
        """The first review HTML dumped radios with no briefing, so engineers
        did not know why a journey was proposed or what keeping it meant."""
        html = _page(SAMPLE).decode()
        self.assertIn("Choose journeys to instrument", html)
        self.assertIn("<h4>Steps</h4>", html)
        self.assertIn("Spec will require", html)
        self.assertIn("Now (current)", html)
        self.assertIn("If you keep this", html)
        self.assertIn("does not modify code", html)
        self.assertIn("sentry-cex does not patch your app", html)
        self.assertIn("POST /api/checkout/session", html)
        self.assertIn("data-tab=\"now\"", html)
        self.assertIn("data-tab=\"after\"", html)
        self.assertIn("immediate response", html)
        self.assertIn("Proposed from source", html)
        self.assertIn("sentry-cex review --agent", html)

    def test_expected_span_names_follow_the_spec_convention(self):
        self.assertEqual(
            expected_name("checkout", {"id": "session"}, True), "checkout")
        self.assertEqual(
            expected_name("checkout", {"id": "confirm"}, False),
            "checkout.confirm")
        html = _page(SAMPLE).decode()
        self.assertIn("checkout.confirm", html)

    def test_state_b_copy_when_no_sdk(self):
        """A scan with no SDK used to look like missing spans rather than
        'nothing emits yet', which made people think the tool was broken."""
        observed = {
            "sdk": {"any_sdk_present": False},
            "_synthetic_counts": True,
            "span_names": [{"name": "http.server", "count": 1}],
            "attributes": [],
            "_provenance": {"source": "static code scan of /app"},
        }
        html = _page(SAMPLE, observed).decode()
        body = html.split("</style>", 1)[-1]
        self.assertIn("No Sentry SDK", body)
        self.assertIn("Nothing emits these spans yet", body)
        # Synthetic count 1 must not be presented as a frequency or percentage.
        self.assertNotIn("100%", body)
        self.assertNotIn("count: 1", body)

    def test_live_sentry_banner_and_user_attributes(self):
        observed = {
            "sdk": {"any_sdk_present": True,
                    "javascript": {"imported": True, "initialised": True}},
            "_synthetic_counts": False,
            "span_names": [{"name": "checkout"}],
            "attributes": [{
                "key": "checkout.id",
                "attributeSource": {"source_type": "user"},
            }],
            "_provenance": {
                "attributes": "GET /api/0/organizations/{org}/trace-items/attributes/",
                "merged": "scan (sdk) + live Sentry",
            },
        }
        doc = json.loads(json.dumps(SAMPLE))
        doc["journeys"][0]["correlation_key"] = {"attribute": "checkout.id"}
        html = _page(doc, observed).decode()
        body = html.split("</style>", 1)[-1]
        self.assertIn("live Sentry", body)
        self.assertIn("source_type=user", body)
        self.assertIn("checkout.id", body)
        self.assertIn("present", body)
        self.assertNotIn("100%", body)

    def test_span_evidence_is_labelled_from_sentry(self):
        """A telemetry-derived step used to look identical to a route match,
        so reviewers could not tell code from Sentry."""
        doc = {
            "version": 1,
            "journeys": [{
                "id": "checkout",
                "name": "Checkout",
                "source": "discovered:telemetry",
                "steps": [
                    {"id": "pay", "surface": "node",
                     "evidence": "span: checkout.payment.authorize"},
                    {"id": "done", "surface": "node",
                     "evidence": "span: checkout.order.create"},
                ],
            }],
        }
        html = _page(doc).decode()
        self.assertIn("Seen in Sentry", html)
        self.assertIn("span: checkout.payment.authorize", html)

    def test_waterfall_sketches_separate_requests_not_latency(self):
        """A nested 'current' tree made from routes would pretend one trace
        already exists. Today they are separate HTTP requests with no
        correlation key — that is the point of the mockup."""
        html = _page(SAMPLE).decode()
        body = html.split("</style>", 1)[-1]
        self.assertIn(">Today</button>", body)
        self.assertIn("After this spec", body)
        self.assertIn("POST /api/checkout/session", body)
        self.assertIn("separate request", body.lower())
        self.assertIn("checkout.confirm", body)
        self.assertIn('data-depth="1"', body)
        self.assertIn('class="wf-opname">function</span>', body)
        self.assertIn("One root, one key", body)
        self.assertIn("illustrated", body.lower())
        self.assertIn("failure_reason", body)
        self.assertIn("wf-row error", body)
        self.assertIn("who called this URL", body)
        self.assertNotRegex(body, r"\d+ms")
        self.assertNotIn("100%", body)

    def test_illustrated_error_is_not_a_recorded_incident(self):
        """Painting a 500 on the last step used to look like we observed it.
        The sketch must say illustrated, and must not invent a duration."""
        html = _page(SAMPLE).decode()
        body = html.split("</style>", 1)[-1]
        self.assertIn("not a recorded incident", body.lower())
        self.assertIn("coded reason", body)
        self.assertIn("failure_reason", body)
        self.assertNotIn("token_expired", body)
        self.assertNotRegex(body, r"\d+ms")

    def test_waterfall_uses_recorded_trace_nesting(self):
        traces = [
            {"span_id": "a", "parent_span_id": "",
             "name": "POST /api/checkout/session", "op": "http.server",
             "data": {"http.method": "POST"}},
            {"span_id": "b", "parent_span_id": "a",
             "name": "db", "op": "db", "data": {"db.system": "postgres"}},
        ]
        html = _page(SAMPLE, traces=traces).decode()
        body = html.split("</style>", 1)[-1]
        self.assertIn("Recorded Sentry trace", body)
        self.assertIn("db.system", body)
        self.assertIn("postgres", body)
        self.assertIn('data-span=', body)
        self.assertNotRegex(body, r"\d+ms")


class TestApply(unittest.TestCase):
    def test_apply_keeps_impact_and_drops_web(self):
        """A keep without impact used to write the stamp anyway, and report
        then ranked by whatever was left — including volume-shaped junk."""
        doc = json.loads(json.dumps(SAMPLE))
        apply_decisions(doc, {"journeys": [
            {"id": "checkout", "keep": True, "business_impact": "critical"},
            {"id": "web", "keep": False},
        ]})
        by_id = {j["id"]: j for j in doc["journeys"]}
        self.assertEqual(by_id["checkout"]["business_impact"], "critical")
        self.assertFalse(by_id["checkout"].get("excluded"))
        self.assertTrue(by_id["web"]["excluded"])
        self.assertNotIn("business_impact", by_id["web"])

    def test_apply_refuses_to_invent_impact(self):
        doc = json.loads(json.dumps(SAMPLE))
        with self.assertRaises(SystemExit):
            apply_decisions(doc, {"journeys": [
                {"id": "checkout", "keep": True, "business_impact": ""},
            ]})

    def test_drop_steps_are_removed(self):
        doc = json.loads(json.dumps(SAMPLE))
        apply_decisions(doc, {"journeys": [
            {"id": "checkout", "keep": True, "business_impact": "important",
             "drop_steps": ["confirm"]},
            {"id": "web", "keep": False},
        ]})
        steps = [s["id"] for s in doc["journeys"][0]["steps"]]
        self.assertEqual(steps, ["session"])


class TestQuestionsAndSignals(unittest.TestCase):
    def _kept(self, **extra):
        doc = json.loads(json.dumps(SAMPLE))
        apply_decisions(doc, {"journeys": [
            {"id": "checkout", "keep": True, "business_impact": "critical", **extra},
            {"id": "web", "keep": False},
        ]})
        return doc["journeys"][0]

    def test_questions_and_declined_signals_are_recorded_as_given(self):
        j = self._kept(questions="Q1, Q2", declined_signals="metrics", sandbox="staging")
        self.assertEqual(j["questions"], ["Q1", "Q2"])
        self.assertEqual(j["signals"]["declined"], ["metrics"])
        self.assertEqual(j["sandbox"], "staging")

    def test_absent_fields_leave_the_journey_alone(self):
        """Nothing is inferred: no questions given means none recorded, so the spec says
        the starter set was assumed instead of pretending someone chose it."""
        j = self._kept()
        self.assertNotIn("questions", j)
        self.assertNotIn("signals", j)

    def test_round_trip_through_journeys_yaml(self):
        import yaml
        j = self._kept(questions=["Q1", "Which warehouse is slowest?"],
                       declined_signals=["logs"], log_rejected=True)
        doc = {"version": 1, "journeys": [j]}
        back = yaml.safe_load(dump_journeys(doc))["journeys"][0]
        self.assertEqual(back["questions"], ["Q1", "Which warehouse is slowest?"])
        self.assertEqual(back["signals"], {"declined": ["logs"], "log_rejected": True})

    def test_review_page_asks_for_questions(self):
        page = _page(json.loads(json.dumps(SAMPLE))).decode()
        self.assertIn("What do you want to be able to answer?", page)
        self.assertIn('name="questions-checkout"', page)


class TestPostApply(unittest.TestCase):
    def test_post_writes_yaml_and_stamp(self):
        """The browser path is POST /apply. A GET-only server looked like it
        worked (the page loaded) and left journeys.yaml untouched."""
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            yaml_path = work / "journeys.yaml"
            yaml_path.write_text(dump_journeys(SAMPLE))
            t = threading.Thread(
                target=lambda: serve(work, yaml_path, port=0, open_browser=False),
                daemon=True,
            )
            t.start()
            url = None
            for _ in range(50):
                marker = work / "review.url"
                if marker.is_file() and marker.read_text().strip():
                    url = marker.read_text().strip()
                    break
                time.sleep(0.05)
            self.assertIsNotNone(url, "server never wrote review.url")
            payload = json.dumps({"journeys": [
                {"id": "checkout", "keep": True, "business_impact": "critical"},
                {"id": "web", "keep": False},
            ]}).encode()
            req = urllib.request.Request(
                url + "apply", data=payload, method="POST",
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
            t.join(timeout=5)
            self.assertTrue((work / ".reviewed").is_file())
            stamp = json.loads((work / ".reviewed").read_text())
            self.assertIn("checkout", stamp["kept"])
            self.assertIn("web", stamp["excluded"])
            text = yaml_path.read_text()
            self.assertIn("business_impact: critical", text)
            self.assertIn("excluded: true", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestAgentReview(unittest.TestCase):
    """`sentry-cex review --agent`: the same decision, asked in the person's coding-agent chat."""

    def _work(self):
        d = Path(tempfile.mkdtemp())
        (d / "journeys.yaml").write_text(dump_journeys(SAMPLE))
        return d

    def test_task_lists_candidates_and_forbids_choosing_impact(self):
        d = self._work()
        out = write_agent_task(d, json.loads(json.dumps(SAMPLE)))
        text = out.read_text()
        self.assertIn("`checkout`", text)
        self.assertIn("POST /api/checkout/session", text)
        self.assertIn("Do not choose, suggest\nor default a level", text)
        self.assertIn("sentry-cex review --apply", text)
        self.assertIn(f"up to {MAX_PICKS}", text.lower())
        # folders stay out of the main list
        self.assertIn("Likely not journeys: `web`", text)

    def test_agent_flag_writes_the_task_and_nothing_else(self):
        d = self._work()
        before = (d / "journeys.yaml").read_text()
        self.assertEqual(review_main(["--work", str(d), "--agent"]), 0)
        self.assertTrue((d / "REVIEW-TASK.md").is_file())
        self.assertEqual((d / "journeys.yaml").read_text(), before)
        self.assertFalse((d / ".reviewed").exists())

    def test_how_the_person_was_asked_is_recorded(self):
        d = self._work()
        payload = d / "decisions.json"
        payload.write_text(json.dumps({"reviewed_via": "agent conversation", "journeys": [
            {"id": "checkout", "keep": True, "business_impact": "critical"},
            {"id": "web", "keep": False}]}))
        self.assertEqual(review_main(["--work", str(d), "--apply", str(payload)]), 0)
        stamp = json.loads((d / ".reviewed").read_text())
        self.assertEqual(stamp["reviewed_via"], "agent conversation")
        self.assertEqual(stamp["kept"], ["checkout"])

