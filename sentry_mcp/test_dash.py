"""dashboards push and snapshot, end to end through the CLI against the fake MCP."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT))
import cli  # noqa: E402
from sentry_mcp import McpClient, dash, oauth  # noqa: E402
from sentry_mcp.fake_server import Fake  # noqa: E402
from sentry_mcp.test_mcp import fake_browser  # noqa: E402

PLAN = {"journey": "checkout", "status": "planned", "dashboard_url": None,
        "unresolved": ["organizationSlug", "projectSlugs", "environments"],
        "dashboard": {"title": "Checkout journey", "intent": "permanent", "period": "14d",
                      "environments": [], "projectSlugs": [],
                      "widgets": [{"title": "Failed runs", "displayType": "big_number",
                                   "widgetType": "spans", "aggregates": ["count()"],
                                   "query": "span.name:checkout.submit", "layout": {"x": 0, "y": 0, "w": 3, "h": 2}}]}}
CONTEXT = ("# Journey context\n\n## Journeys\n| Journey | Impact | Spec | Dashboard | Status |\n"
           "| --- | --- | --- | --- | --- |\n| checkout | critical | .agents/journeys/checkout-SPEC.md | none | specced |\n")


class T(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.repo = Path(tempfile.mkdtemp())
        j = self.repo / ".agents" / "journeys"
        j.mkdir(parents=True)
        (j / "checkout-DASHBOARD.json").write_text(json.dumps(PLAN))
        (j / "CONTEXT.md").write_text(CONTEXT)
        self.srv = Fake()
        self.env = mock.patch.dict(os.environ, {"SENTRY_CEX_CONFIG_DIR": self.cfg, "SENTRY_MCP_URL": self.srv.url,
                                                "SENTRY_CEX_MCP_TOKEN": ""})
        self.env.start()
        with mock.patch.object(oauth.webbrowser, "open", fake_browser):
            oauth.login(self.srv.url, say=lambda *_: None, timeout=20)
        self.out = []

    def tearDown(self):
        self.srv.close()
        self.env.stop()

    def push(self, **kw):
        base = dict(projects=["web"], envs=["production"], all_envs=False, confirm=lambda q: True,
                    say=self.out.append)
        base.update(kw)
        return dash.push(self.repo, McpClient(self.srv.url), "acme", **base)

    def plan(self):
        return json.loads((self.repo / ".agents/journeys/checkout-DASHBOARD.json").read_text())

    def test_creates_records_the_url_and_is_idempotent(self):
        self.assertEqual(self.push(), 0)
        doc = self.plan()
        self.assertEqual(doc["status"], "created")
        self.assertTrue(doc["dashboard_url"].startswith("https://acme.sentry.io/dashboard/"))
        self.assertEqual(doc["unresolved"], [])
        self.assertEqual(doc["dashboard"]["projectSlugs"], ["web"])
        self.assertIn(doc["dashboard_url"], (self.repo / ".agents/journeys/CONTEXT.md").read_text())
        n = len(self.srv.dashboards)
        self.assertEqual(self.push(), 0)               # second run: already created
        self.assertEqual(len(self.srv.dashboards), n)

    def test_only_allowed_fields_are_sent(self):
        d = self.plan()
        d["dashboard"]["notes"] = "internal"
        (self.repo / ".agents/journeys/checkout-DASHBOARD.json").write_text(json.dumps(d))
        self.push()
        sent = [a for t, a in self.srv.calls if t == "create_dashboard"][0]
        self.assertNotIn("notes", sent)
        self.assertEqual(sent["organizationSlug"], "acme")
        self.assertEqual(sent["projectSlugs"], ["web"])

    def test_scope_is_never_guessed(self):
        self.assertEqual(self.push(projects=[]), 1)
        self.assertEqual(self.push(envs=[], all_envs=False), 1)
        self.assertEqual(self.srv.dashboards, [])
        self.assertEqual(self.push(envs=[], all_envs=True), 0)

    def test_existing_title_is_left_alone(self):
        self.srv.dashboards.append({"title": "Checkout journey", "url": "https://acme.sentry.io/dashboard/9/"})
        self.assertEqual(self.push(), 0)
        self.assertEqual(len(self.srv.dashboards), 1)
        self.assertEqual(self.plan()["status"], "planned")      # not claimed as ours

    def test_declining_creates_nothing(self):
        self.assertEqual(self.push(confirm=lambda q: False), 1)
        self.assertEqual(self.srv.dashboards, [])

    def test_dry_run_calls_nothing(self):
        before = len(self.srv.calls)
        self.assertEqual(self.push(dry_run=True), 0)
        self.assertEqual(len(self.srv.calls), before)

    def test_a_write_failure_is_reported_and_leaves_the_plan(self):
        self.srv.fail_tool = "create_dashboard"
        self.assertEqual(self.push(), 1)
        self.assertEqual(self.plan()["status"], "planned")
        self.assertTrue(any("write access" in m for m in self.out))

    def test_cli_requires_yes_without_a_terminal(self):
        err = io.StringIO()
        with mock.patch.object(sys.stdin, "isatty", return_value=False), redirect_stderr(err):
            rc = cli.main(["dashboards", "push", "--repo", str(self.repo), "--org", "acme",
                           "--project", "web", "--all-environments"])
        self.assertEqual(rc, 1)
        self.assertEqual(self.srv.dashboards, [])
        with redirect_stderr(err):
            rc = cli.main(["dashboards", "push", "--repo", str(self.repo), "--org", "acme",
                           "--project", "web", "--all-environments", "--yes"])
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.srv.dashboards), 1)

    def test_snapshot_reads_through_the_mcp_into_observed(self):
        out = Path(tempfile.mkdtemp()) / "observed.json"
        err = io.StringIO()
        with redirect_stderr(err):
            rc = cli.main(["snapshot", "--org", "acme", "--project", "web", "--term", "checkout",
                           "--out", str(out)])
        self.assertEqual(rc, 0, err.getvalue())
        doc = json.loads(out.read_text())
        self.assertEqual([n["name"] for n in doc["span_names"]], ["POST /api/checkout"])
        self.assertEqual(doc["_provenance"]["read_from"], "the Sentry MCP")

    def test_snapshot_without_login_says_so(self):
        from sentry_mcp import store
        store.clear()
        err = io.StringIO()
        with redirect_stderr(err):
            rc = cli.main(["snapshot", "--org", "acme", "--out", str(Path(self.cfg) / "o.json")])
        self.assertEqual(rc, 1)
        self.assertIn("sentry-cex login", err.getvalue())


if __name__ == "__main__":
    unittest.main()
