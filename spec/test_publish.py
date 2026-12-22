#!/usr/bin/env python3
"""Warden path scaffolding. A checkout-hardcoded glob was the wrong default."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from publish import _copy_specs, _glob_from_step, _warden_paths, _warden_toml  # noqa: E402


class TestWardenPaths(unittest.TestCase):
    def test_globs_follow_evidence_not_checkout(self):
        """The kit's own warden.toml listed src/checkout/**. Copying that into
        a refunds service reviewed the wrong tree and then got ignored."""
        g = _glob_from_step({
            "id": "settle",
            "evidence": "POST /api/refunds/settle (src/refunds/service.ts)",
        })
        self.assertEqual(g, "src/refunds/**/*.{ts,tsx,js,jsx}")
        self.assertNotIn("checkout", g)

    def test_toml_is_advisory(self):
        text = _warden_toml(["src/refunds/**/*.ts"])
        self.assertIn('failOn = "off"', text)
        self.assertIn('name = "./.agents/skills/sentry-critical-experience"', text)
        self.assertNotIn("src/checkout", text)

    def test_resolved_steps_drive_paths(self):
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            (work / "resolved.json").write_text(json.dumps({
                "journeys": [{
                    "id": "refunds",
                    "roles": {
                        "steps": [{
                            "id": "settle",
                            "evidence": "function settleRefund() (app/refunds/settle.py)",
                        }],
                    },
                }],
            }))
            paths = _warden_paths(work, ["refunds"])
            self.assertEqual(paths, ["app/refunds/**/*.py"])


class TestCompanionFiles(unittest.TestCase):
    def _work(self):
        d = Path(tempfile.mkdtemp())
        s = d / "work" / "specs"
        s.mkdir(parents=True)
        (s / "a-SPEC.md").write_text("spec")
        (s / "a-WHY.md").write_text("why")
        (s / "a-BRIEF.md").write_text("brief")
        (s / "a-HANDOFF.md").write_text("handoff")
        (s / "a-DASHBOARD.json").write_text('{"status": "planned", "v": 2}')
        (s / "CONTEXT.md").write_text("generated context")
        return d

    def test_brief_handoff_dashboard_and_context_are_published_why_is_not(self):
        import contextlib, io
        d = self._work()
        with contextlib.redirect_stderr(io.StringIO()):
            _copy_specs(d / "work", d)
        out = {p.name for p in (d / ".agents" / "journeys").iterdir()}
        self.assertEqual(out, {"a-SPEC.md", "a-BRIEF.md", "a-HANDOFF.md", "a-DASHBOARD.json", "CONTEXT.md"})

    def test_a_created_dashboard_and_an_existing_context_are_never_overwritten(self):
        """Wrong output: a re-run replaced the dashboard URL the team had recorded and a
        hand-written CONTEXT.md with the generated defaults."""
        import contextlib, io
        d = self._work()
        dest = d / ".agents" / "journeys"
        dest.mkdir(parents=True)
        (dest / "a-DASHBOARD.json").write_text('{"status": "created", "dashboard_url": "https://x"}')
        (dest / "CONTEXT.md").write_text("written by the team")
        with contextlib.redirect_stderr(io.StringIO()):
            _copy_specs(d / "work", d)
        self.assertIn("created", (dest / "a-DASHBOARD.json").read_text())
        self.assertEqual((dest / "CONTEXT.md").read_text(), "written by the team")


class TestStaleSpecs(unittest.TestCase):
    """supabase/auth: 3 journeys kept, 11 specs in .agents/journeys/."""

    def test_leftover_published_specs_are_named_not_deleted(self):
        import contextlib
        import io
        d = Path(tempfile.mkdtemp())
        (d / "work" / "specs").mkdir(parents=True)
        (d / "work" / "specs" / "sign_up-SPEC.md").write_text("x")
        (d / "repo" / ".agents" / "journeys").mkdir(parents=True)
        old = d / "repo" / ".agents" / "journeys" / "invite_user-SPEC.md"
        old.write_text("old")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            ids = _copy_specs(d / "work", d / "repo")
        self.assertEqual(ids, ["sign_up"])
        self.assertTrue(old.exists())
        self.assertIn("invite_user-SPEC.md", err.getvalue())

