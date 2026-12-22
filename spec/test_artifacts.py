"""BRIEF, DASHBOARD.json, HANDOFF and CONTEXT: same formats as the skill."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import artifacts as ART  # noqa: E402
import questions as Q  # noqa: E402

CTX = {"jid": "checkout", "name": "Checkout", "first": "checkout",
       "terminal": "checkout.confirmed", "spans": ["checkout", "checkout.confirmed"],
       "outcome": "checkout.outcome", "reason": "checkout.failure_reason",
       "corr": "checkout.id", "value": "checkout.value", "segs": ["user.plan"],
       "sample_rate": 1.0, "owner": "payments", "impact": "critical"}
PLAN = {"errors": True, "logs": {"failed": True, "rejected": False, "reuse": [], "serves": ["Q2"]},
        "metrics": [], "spans_enough": None, "declined": [], "reuse": {"loggers": [], "metrics": []}}


class TestDashboard(unittest.TestCase):
    def test_one_widget_per_asked_question_in_order(self):
        qs = Q.normalise(["Q2", "Q1"])
        d = ART.dashboard_json(CTX, qs, PLAN)["dashboard"]["widgets"]
        qids = [w["description"].split(".")[0] for w in d if w["widgetType"] == "spans"]
        self.assertEqual(qids[0], "Q2")
        self.assertIn("Q1", qids)
        self.assertNotIn("Q4", qids)  # nobody asked

    def test_numeric_attribute_is_written_with_the_number_suffix(self):
        """Wrong output would be sum(checkout.value): Sentry then looks for a string
        attribute and the widget fails with 'unknown attribute'."""
        w = ART.dashboard_json(CTX, Q.normalise(["Q6"]), PLAN)["dashboard"]["widgets"]
        self.assertEqual(w[0]["aggregates"], ["sum(tags[checkout.value,number])"])

    def test_plan_is_valid_json_with_the_skill_envelope(self):
        doc = json.loads(ART.dashboard_text(CTX, Q.normalise(["Q1"]), PLAN))
        self.assertEqual(doc["status"], "planned")
        self.assertIsNone(doc["dashboard_url"])
        self.assertEqual(doc["dashboard"]["projectSlugs"], [])  # never guessed
        allowed = {"title", "displayType", "widgetType", "description", "aggregates",
                   "query", "groupBy", "sort", "limit", "layout"}
        for w in doc["dashboard"]["widgets"]:
            self.assertLessEqual(set(w), allowed)

    def test_at_most_thirty_widgets(self):
        qs = Q.normalise(["Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7", "Q8"])
        self.assertLessEqual(len(ART.widgets(CTX, qs, PLAN)), 30)


class TestQueries(unittest.TestCase):
    def test_a_question_the_attributes_cannot_answer_says_so(self):
        ctx = {**CTX, "value": None}
        r = ART.queries(ctx, Q.normalise(["Q6"]))[0]
        self.assertFalse(r["answerable"])
        self.assertIn("numeric value attribute", r["note"])


    def test_no_outcome_means_q1_is_not_claimed_answerable(self):
        """Wrong output gave Q1 and Q2 the same ungrouped query on a journey with no outcome
        attribute, and told the reader to expect rows."""
        ctx = {**CTX, "outcome": None, "reason": None}
        rows = ART.queries(ctx, Q.normalise(["Q1", "Q2"]))
        self.assertFalse(rows[0]["answerable"])
        self.assertFalse(rows[1]["answerable"])
        self.assertIn("cannot be checked yet", ART.acceptance(ctx, Q.normalise(["Q1"]))[0]["text"])


class TestBrief(unittest.TestCase):
    def test_unrecorded_questions_are_stated_not_hidden(self):
        qs = Q.normalise(["Q1"])
        text = ART.brief_md(CTX, qs, False, PLAN, [])
        self.assertIn("starter set above is assumed", text)

    def test_today_section_does_not_invent_a_baseline(self):
        text = ART.brief_md(CTX, Q.normalise(["Q1"]), True, PLAN, [])
        self.assertIn("does not query Sentry for a baseline", text)


class TestHandoff(unittest.TestCase):
    def test_no_sandbox_leaves_the_stop_placeholder(self):
        self.assertIn("NO SANDBOX NAMED", ART.handoff_md("checkout", None))
        self.assertIn("staging", ART.handoff_md("checkout", "staging"))

    def test_repo_guidance_wins_clause_is_present(self):
        self.assertIn("the repository's guidance wins", ART.handoff_md("checkout", None))


class TestContext(unittest.TestCase):
    def test_logs_and_metrics_are_proposals_not_decisions(self):
        """The skill's rule: a quota or privacy decision needs a name and a date, and a
        tool can supply neither."""
        text = ART.context_md([{"id": "checkout", "owner": "payments", "impact": "critical"}])
        self.assertIn("needs a name and a date", text)
        self.assertNotIn("confirmed by", text)


if __name__ == "__main__":
    unittest.main()
