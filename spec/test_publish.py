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

from publish import (AGENTS_SECTION, _append_agents_md, _copy_specs, _glob_from_step,  # noqa: E402
                     _warden_paths, _warden_toml, _write_cursor_rule)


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


OLD_BLOCK = """<!-- ce:sentry-journeys -->
## Sentry journey specs

Implement only the files in `.agents/journeys/`. Those specs are the contract:
exact span names, attribute keys, and the only Sentry APIs allowed.

- Implement the numbered requirements in §4. Do not invent names.
- Do not read or implement from `ce-work/` or `*-WHY.md`.
- One journey per session.
"""


class TestAgentsMd(unittest.TestCase):
    def test_old_block_is_replaced_and_rest_kept(self):
        """The old block said "do not read ce-work/", with no scope. A discovery agent
        then refused to run ce's own workflow. Repos that already had the block kept it
        forever, because an existing block was never rewritten."""
        d = Path(tempfile.mkdtemp())
        (d / "AGENTS.md").write_text("# Repo rules\n\nKeep this.\n\n" + OLD_BLOCK + "\n## After\n")
        _append_agents_md(d)
        text = (d / "AGENTS.md").read_text()
        self.assertNotIn("Do not read or implement from", text)
        self.assertIn("When implementing Sentry instrumentation", text)
        self.assertIn("Keep this.", text)
        self.assertIn("## After", text)
        self.assertEqual(text.count("ce:sentry-journeys -->"), 2)   # start and end markers

    def test_rewrite_is_idempotent(self):
        d = Path(tempfile.mkdtemp())
        _append_agents_md(d)
        first = (d / "AGENTS.md").read_text()
        _append_agents_md(d)
        self.assertEqual((d / "AGENTS.md").read_text(), first)
        self.assertIn(AGENTS_SECTION, first)

    def test_hand_edited_block_is_left_alone(self):
        d = Path(tempfile.mkdtemp())
        edited = "<!-- ce:sentry-journeys -->\nOur own wording.\n"
        (d / "AGENTS.md").write_text(edited)
        _append_agents_md(d)
        self.assertEqual((d / "AGENTS.md").read_text(), edited)

    def test_old_cursor_rule_line_is_updated(self):
        d = Path(tempfile.mkdtemp())
        rule = d / ".cursor" / "rules" / "sentry-journeys.mdc"
        rule.parent.mkdir(parents=True)
        rule.write_text("x\n- Do not read or implement from `ce-work/` or `*-WHY.md`.\ny\n")
        _write_cursor_rule(d)
        self.assertNotIn("Do not read", rule.read_text())
        self.assertIn("Take requirements only from the spec", rule.read_text())


if __name__ == "__main__":
    unittest.main()
