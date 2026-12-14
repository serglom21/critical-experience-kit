"""Live Sentry snapshot: merge, MCP parsing, auth hints, region lookup. All offline."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sentry_source as ss  # noqa: E402

SCAN = {
    "span_names": [{"name": "checkout.submit", "count": 1}],
    "attributes": [{"key": "checkout.id", "attributeType": "string",
                    "attributeSource": {"source_type": "user"}}],
    "sdk": {"present": True, "packages": ["@sentry/node"]},
    "source_languages": ["javascript"],
    "_provenance": {"source": "static code scan of /repo (gap/code_scan.py)"},
}

# The shape the Sentry MCP `search_traces` tool returns (copied from a real call):
# each row is wrapped in {"values": …, "links": …}.
NAMES = {"resultType": "aggregates", "results": [
    {"values": {"span.description": "POST /api/checkout", "count()": 420}, "links": {"traceUrl": None}},
    {"values": {"span.description": None, "count()": 188947}, "links": {"traceUrl": None}},
    {"values": {"span.description": "checkout.submit", "count()": 400}, "links": {"traceUrl": None}}]}
# search_attributes, also copied from a real call.
ATTRS_LIST = {"dataset": "spans", "resultType": "list", "best": None, "attributes": [
    {"key": "environment", "name": "environment", "type": "string", "source": "sentry"},
    {"key": "db.system", "name": "db.system", "type": "string", "source": "user"}],
    "totalAttributes": 613}
ATTRS_QUERY = {"dataset": "spans", "query": "checkout", "resultType": "matches", "best": None,
               "attributes": [
    {"key": "tags[checkout_submit.order_total,number]", "name": "checkout_submit.order_total",
     "type": "number", "source": "user"},
    {"key": "environment", "name": "environment", "type": "string", "source": "sentry"}]}
OPS = {"resultType": "aggregates", "results": [
    {"values": {"span.op": "http.server", "count()": 900}, "links": {"traceUrl": None}},
    {"values": {"span.op": "db", "count()": 300}, "links": {"traceUrl": None}}]}


class TestMerge(unittest.TestCase):
    def test_attributes_only_snapshot_keeps_the_scans_span_names(self):
        """A token without MCP span names gave span_names: [], and the merge used to
        replace the scan's names with it, so every step read "not observed"."""
        live = ss.build("acme", [{"key": "http.method", "attributeSource": {"source_type": "sentry"}}], [])
        out = ss.merge_scan_into_live(SCAN, live)
        self.assertEqual(out["span_names"], SCAN["span_names"])
        self.assertEqual(out["attributes"][0]["key"], "http.method")
        self.assertIn("static code scan", out["_provenance"]["span_names"])
        self.assertIn("span names", out["_provenance"]["merged"].split(") + live")[0])

    def test_live_span_names_win_when_present(self):
        live = ss.build("acme", [], [{"name": "POST /api/checkout", "count": 420}])
        out = ss.merge_scan_into_live(SCAN, live)
        self.assertEqual([s["name"] for s in out["span_names"]], ["POST /api/checkout"])
        self.assertEqual(out["attributes"], SCAN["attributes"])   # no token: scan's attributes stay
        self.assertEqual(out["sdk"], SCAN["sdk"])
        self.assertTrue(out["_provenance"]["merged"].endswith("live Sentry (span names)"))


class TestMcpParsing(unittest.TestCase):
    def _write(self, doc) -> Path:
        p = Path(tempfile.mkdtemp()) / "mcp.json"
        p.write_text(json.dumps(doc))
        return p

    def test_array_of_two_search_traces_results(self):
        """The task file says to save [names result, ops result]. A list of result
        objects used to be read as rows, which parsed to nothing and exited."""
        names, ops = ss.from_mcp_search_events(self._write([NAMES, OPS]))
        self.assertEqual(names[0], {"name": "POST /api/checkout", "count": 420})
        self.assertEqual([o["op"] for o in ops], ["http.server", "db"])

    def test_single_result_and_bare_rows(self):
        """Rows come wrapped in "values"; a null description is skipped."""
        self.assertEqual(len(ss.from_mcp_search_events(self._write(NAMES))[0]), 2)
        bare = [r["values"] for r in NAMES["results"]]
        self.assertEqual(len(ss.from_mcp_search_events(self._write(bare))[0]), 2)


class TestMcpAttributes(unittest.TestCase):
    def test_search_attributes_results_become_api_shaped_attributes(self):
        """Attributes needed an API token; the MCP returns the same sentry/user source."""
        p = Path(tempfile.mkdtemp()) / "mcp.json"
        p.write_text(json.dumps([NAMES, OPS, ATTRS_LIST, ATTRS_QUERY]))
        names, ops, attrs = ss.from_mcp(p)
        self.assertEqual(len(names), 2)
        by_key = {a["key"]: a for a in attrs}
        self.assertEqual(len(attrs), 3)                       # environment deduplicated
        self.assertEqual(by_key["tags[checkout_submit.order_total,number]"],
                         {"key": "tags[checkout_submit.order_total,number]",
                          "name": "checkout_submit.order_total", "attributeType": "number",
                          "attributeSource": {"source_type": "user"}})

    def test_attributes_alone_are_enough(self):
        p = Path(tempfile.mkdtemp()) / "mcp.json"
        p.write_text(json.dumps([ATTRS_QUERY]))
        self.assertEqual(len(ss.from_mcp(p)[2]), 2)


class TestAuth(unittest.TestCase):
    def test_org_token_gets_a_specific_hint(self):
        """Organization tokens only carry org:ci; a bare 403 did not say so."""
        self.assertIn("organization token", ss._auth_hint(403, "sntrys_abc"))
        self.assertIn("org:read", ss._auth_hint(401, "sntryu_abc"))
        self.assertEqual(ss._auth_hint(500, "x"), "")


class TestRegion(unittest.TestCase):
    def test_region_from_org_details(self):
        body = json.dumps({"slug": "acme", "links": {"regionUrl": "https://de.sentry.io"}}).encode()

        class R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        with mock.patch.object(ss.urllib.request, "urlopen", lambda req, timeout=0: R(body)):
            self.assertEqual(ss.region_url("acme", "t"), "https://de.sentry.io")

    def test_falls_back_to_the_given_host(self):
        def boom(req, timeout=0):
            raise urllib.error.URLError("offline")
        with mock.patch.object(ss.urllib.request, "urlopen", boom):
            self.assertEqual(ss.region_url("acme", "t", "https://sentry.example.com"),
                             "https://sentry.example.com")


class TestSnapshotWithoutToken(unittest.TestCase):
    def test_mcp_only_merges_into_the_scan(self):
        """People with the Sentry MCP but no API token had no way to use it: snapshot
        refused to run without a token."""
        d = Path(tempfile.mkdtemp())
        (d / "mcp.json").write_text(json.dumps([NAMES, OPS, ATTRS_QUERY]))
        (d / "observed.json").write_text(json.dumps(SCAN))
        with mock.patch.dict(os.environ, {"SENTRY_AUTH_TOKEN": ""}):
            rc = ss.main(["--org", "acme", "--from-mcp", str(d / "mcp.json"),
                          "--merge-into", str(d / "observed.json")])
        self.assertEqual(rc, 0)
        out = json.loads((d / "observed.json").read_text())
        self.assertIn("POST /api/checkout", [s["name"] for s in out["span_names"]])
        self.assertIn("tags[checkout_submit.order_total,number]",
                      [a["key"] for a in out["attributes"]])
        self.assertIn("search_attributes", out["_provenance"]["attributes"])
        self.assertTrue(out["_provenance"]["merged"].endswith("live Sentry (span names, attributes)"))
        self.assertEqual(out["sdk"], SCAN["sdk"])


if __name__ == "__main__":
    unittest.main()
