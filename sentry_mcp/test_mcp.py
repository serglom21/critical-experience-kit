"""The MCP client against a local fake server: login, refresh, transports, catalog tools."""
from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sentry_mcp import McpClient, McpAuthRequired, McpError, data, oauth, store  # noqa: E402
from sentry_mcp.fake_server import Fake  # noqa: E402


def fake_browser(url):
    """Stands in for the user: opens the authorize URL, which redirects to the loopback."""
    threading.Thread(target=lambda: urllib.request.urlopen(url, timeout=10).read(), daemon=True).start()
    return True


class Base(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.env = mock.patch.dict(os.environ, {"SENTRY_CEX_CONFIG_DIR": self.cfg, "SENTRY_CEX_MCP_TOKEN": ""})
        self.env.start()
        self.srv = Fake()

    def tearDown(self):
        self.srv.close()
        self.env.stop()

    def login(self):
        with mock.patch.object(oauth.webbrowser, "open", fake_browser):
            return oauth.login(self.srv.url, say=lambda *_: None, timeout=20)


class TestLogin(Base):
    def test_login_saves_a_private_token_file(self):
        doc = self.login()
        p = store.path()
        self.assertTrue(p.is_file())
        self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)
        self.assertEqual(store.load(self.srv.url)["access_token"], doc["access_token"])
        self.assertIsNone(store.load("http://127.0.0.1:1/other"))

    def test_pkce_is_verified_by_the_server(self):
        """The fake checks the verifier against the challenge, so a wrong one fails login."""
        with mock.patch.object(oauth, "_pkce", lambda: ("v" * 50, "wrong-challenge")):
            with mock.patch.object(oauth.webbrowser, "open", fake_browser):
                with self.assertRaises(oauth.OAuthError):
                    oauth.login(self.srv.url, say=lambda *_: None, timeout=20)

    def test_state_mismatch_is_rejected(self):
        def evil(url):
            q = dict(x.split("=", 1) for x in url.split("?", 1)[1].split("&"))
            redirect = urllib.request.unquote(q["redirect_uri"])
            threading.Thread(target=lambda: urllib.request.urlopen(
                redirect + "?code=x&state=forged", timeout=10).read(), daemon=True).start()
        with mock.patch.object(oauth.webbrowser, "open", evil):
            with self.assertRaises(oauth.OAuthError) as cm:
                oauth.login(self.srv.url, say=lambda *_: None, timeout=20)
        self.assertIn("state", str(cm.exception))

    def test_refuses_plain_http_off_loopback(self):
        with self.assertRaises(oauth.OAuthError):
            oauth._check_url("http://example.com/mcp")

    def test_logout_removes_the_file(self):
        self.login()
        self.assertTrue(store.clear())
        self.assertFalse(store.clear())


class TestClient(Base):
    def test_not_signed_in_says_to_log_in(self):
        with self.assertRaises(McpAuthRequired) as cm:
            McpClient(self.srv.url).tools()
        self.assertIn("sentry-cex login", str(cm.exception))

    def test_calls_a_tool_and_unpacks_json(self):
        self.login()
        res = McpClient(self.srv.url).call("find_projects", {"organizationSlug": "acme"})
        self.assertEqual(res["projects"][0]["slug"], "web")

    def test_event_stream_replies_are_read(self):
        self.srv.close()
        self.srv = Fake(sse=True)
        self.login()
        self.assertIn("find_projects", McpClient(self.srv.url).tools())

    def test_catalog_tools_go_through_execute_sentry_tool(self):
        self.srv.close()
        self.srv = Fake(catalog=True)
        self.login()
        c = McpClient(self.srv.url)
        res = c.call("find_dashboards", {"organizationSlug": "acme"})
        self.assertEqual(res["dashboards"], [])
        self.assertEqual(self.srv.calls[-1][0], "find_dashboards")

    def test_expired_token_is_refreshed_without_a_new_login(self):
        self.srv.close()
        self.srv = Fake(first_expires=1)      # the first token is already inside the 60 s skew
        self.login()
        before = store.load(self.srv.url)["access_token"]
        McpClient(self.srv.url).tools()
        self.assertEqual(self.srv.refreshed, 1)
        self.assertNotEqual(store.load(self.srv.url)["access_token"], before)

    def test_rejected_token_after_refresh_failure_asks_for_login(self):
        self.login()
        doc = store.load(self.srv.url)
        doc["access_token"], doc["refresh_token"] = "revoked", "revoked"
        store.save(doc)
        with self.assertRaises(McpAuthRequired):
            McpClient(self.srv.url).tools()

    def test_env_token_is_used_and_never_saved(self):
        with mock.patch.dict(os.environ, {"SENTRY_CEX_MCP_TOKEN": "env-token"}):
            self.assertIn("find_projects", McpClient(self.srv.url).tools())
        self.assertFalse(store.path().exists())

    def test_tool_errors_become_mcp_errors(self):
        self.login()
        self.srv.fail_tool = "create_dashboard"
        with self.assertRaises(McpError) as cm:
            McpClient(self.srv.url).call("create_dashboard", {"title": "x"})
        self.assertIn("no write access", str(cm.exception))


class TestData(Base):
    def test_snapshot_results_parse_into_the_observed_shape(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "gap"))
        import sentry_source as ss
        self.login()
        c = McpClient(self.srv.url)
        res = data.snapshot_results(c, "acme", project="web", terms=["checkout"])
        names, ops, attrs = ss.from_results(res)
        self.assertEqual([n["name"] for n in names], ["POST /api/checkout"])
        self.assertEqual(ops[0]["op"], "http.server")
        self.assertEqual(attrs[0]["attributeSource"]["source_type"], "user")
        searches = [a for t, a in self.srv.calls if t == "search_attributes"]
        self.assertEqual(searches[-1]["query"], "checkout")
        self.assertTrue(all(a["projectSlug"] == "web" for _, a in self.srv.calls if "projectSlug" in a))

    def test_dashboard_found_by_title_and_region_looked_up(self):
        self.login()
        c = McpClient(self.srv.url)
        self.assertIsNone(data.find_dashboard(c, "acme", "Checkout journey"))
        data.create_dashboard(c, "acme", {"title": "Checkout journey"}, region=data.region_url(c, "acme"))
        self.assertEqual(data.find_dashboard(c, "acme", "Checkout journey")["title"], "Checkout journey")
        create = [a for t, a in self.srv.calls if t == "create_dashboard"][0]
        self.assertEqual(create["regionUrl"], "https://us.sentry.io")
        self.assertEqual(create["organizationSlug"], "acme")


if __name__ == "__main__":
    unittest.main()
