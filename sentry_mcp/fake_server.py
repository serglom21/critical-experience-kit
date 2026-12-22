"""A local stand-in for the Sentry MCP, for tests. Implements just enough of the OAuth
flow (discovery, registration, PKCE authorize + token, refresh) and of the MCP transport
(initialize, tools/list, tools/call, JSON or event-stream replies) to exercise the client.
Not shipped behavior: nothing imports this outside tests."""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import secrets
import threading
import urllib.parse


class Fake:
    def __init__(self, *, sse: bool = False, catalog: bool = False, expires_in: int = 3600,
                 first_expires: int | None = None):
        self.sse, self.catalog, self.expires_in = sse, catalog, expires_in
        self.first_expires = first_expires
        self.codes: dict = {}
        self.tokens: dict = {}      # access -> True
        self.refresh: dict = {}     # refresh -> client_id
        self.clients: set = set()
        self.calls: list = []       # (tool, args)
        self.dashboards: list = []
        self.fail_tool: str | None = None
        self.sessions: set = set()
        self.refreshed = 0
        self.refresh_seen = False
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, code, obj, headers=None):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def _form(self):
                n = int(self.headers.get("Content-Length") or 0)
                return {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(n).decode()).items()}

            def do_GET(self):  # noqa: N802
                u = urllib.parse.urlparse(self.path)
                base = outer.base
                if u.path.startswith("/.well-known/oauth-protected-resource"):
                    return self._json(200, {"resource": base + "/mcp", "authorization_servers": [base]})
                if u.path.startswith("/.well-known/oauth-authorization-server"):
                    return self._json(200, {
                        "issuer": base, "authorization_endpoint": base + "/authorize",
                        "token_endpoint": base + "/token", "registration_endpoint": base + "/register",
                        "code_challenge_methods_supported": ["S256"]})
                if u.path == "/authorize":
                    q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
                    code = secrets.token_urlsafe(8)
                    outer.codes[code] = q
                    loc = q["redirect_uri"] + "?" + urllib.parse.urlencode({"code": code, "state": q["state"]})
                    self.send_response(302)
                    self.send_header("Location", loc)
                    self.end_headers()
                    return
                self._json(404, {})

            def do_POST(self):  # noqa: N802
                u = urllib.parse.urlparse(self.path)
                if u.path == "/register":
                    n = int(self.headers.get("Content-Length") or 0)
                    cid = "client-" + secrets.token_hex(4)
                    outer.clients.add(cid)
                    json.loads(self.rfile.read(n))
                    return self._json(201, {"client_id": cid})
                if u.path == "/token":
                    f = self._form()
                    if f.get("grant_type") == "authorization_code":
                        q = outer.codes.pop(f.get("code"), None)
                        if not q:
                            return self._json(400, {"error": "invalid_grant"})
                        want = base64.urlsafe_b64encode(
                            hashlib.sha256(f["code_verifier"].encode()).digest()).rstrip(b"=").decode()
                        if want != q["code_challenge"]:
                            return self._json(400, {"error": "invalid_grant", "error_description": "pkce"})
                    elif f.get("grant_type") == "refresh_token":
                        if f.get("refresh_token") not in outer.refresh:
                            return self._json(400, {"error": "invalid_grant"})
                        outer.refreshed += 1
                    else:
                        return self._json(400, {"error": "unsupported_grant_type"})
                    outer.refresh_seen = bool(outer.tokens)
                    access, ref = "at-" + secrets.token_hex(6), "rt-" + secrets.token_hex(6)
                    outer.tokens[access] = True
                    outer.refresh[ref] = f["client_id"]
                    return self._json(200, {"access_token": access, "refresh_token": ref,
                                            "expires_in": (outer.first_expires if outer.first_expires is not None
                                                   and not outer.refresh_seen else outer.expires_in),
                                            "token_type": "Bearer"})
                if u.path == "/mcp":
                    return self._mcp()
                self._json(404, {})

            def _mcp(self):
                auth = (self.headers.get("Authorization") or "")[7:]
                if auth not in outer.tokens and auth != "env-token":
                    return self._json(401, {"error": "unauthorized"},
                                      {"WWW-Authenticate": 'Bearer resource_metadata="x"'})
                n = int(self.headers.get("Content-Length") or 0)
                msg = json.loads(self.rfile.read(n))
                m, rid = msg.get("method"), msg.get("id")
                if m == "notifications/initialized":
                    self.send_response(202)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                hdr = {}
                if m == "initialize":
                    sid = secrets.token_hex(4)
                    outer.sessions.add(sid)
                    hdr["Mcp-Session-Id"] = sid
                    res = {"protocolVersion": "2025-06-18", "capabilities": {},
                           "serverInfo": {"name": "fake"}}
                elif self.headers.get("Mcp-Session-Id") not in outer.sessions:
                    return self._json(404, {"error": "no session"})
                elif m == "tools/list":
                    names = ["find_organizations", "find_projects", "search_traces",
                             "search_attributes", "find_dashboards", "create_dashboard"]
                    tools = [{"name": "execute_sentry_tool", "inputSchema": {"properties": {
                        "name": {}, "arguments": {}}}}] if outer.catalog else []
                    if not outer.catalog:
                        tools = [{"name": x, "inputSchema": {}} for x in names]
                    res = {"tools": tools}
                elif m == "tools/call":
                    p = msg["params"]
                    name, args = p["name"], p.get("arguments") or {}
                    if name == "execute_sentry_tool":
                        name, args = args["name"], args["arguments"]
                    outer.calls.append((name, args))
                    if name == outer.fail_tool:
                        res = {"isError": True, "content": [{"type": "text", "text": "no write access"}]}
                    else:
                        res = {"content": [{"type": "text", "text": json.dumps(outer.tool(name, args))}]}
                else:
                    return self._json(200, {"jsonrpc": "2.0", "id": rid,
                                            "error": {"code": -32601, "message": "nope"}})
                body = {"jsonrpc": "2.0", "id": rid, "result": res}
                if outer.sse:
                    raw = ("event: message\ndata: " + json.dumps({"jsonrpc": "2.0", "method": "ping"})
                           + "\n\nevent: message\ndata: " + json.dumps(body) + "\n\n").encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Content-Length", str(len(raw)))
                    for k, v in hdr.items():
                        self.send_header(k, v)
                    self.end_headers()
                    self.wfile.write(raw)
                else:
                    self._json(200, body, hdr)

        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.url = self.base + "/mcp"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tool(self, name: str, a: dict):
        if name == "find_organizations":
            return {"organizations": [{"slug": "acme", "regionUrl": "https://us.sentry.io"}]}
        if name == "find_projects":
            return {"projects": [{"id": "7", "slug": "web", "platform": "node"}]}
        if name == "search_traces":
            f = a.get("fields") or []
            if "span.description" in f:
                return {"results": [{"values": {"span.description": "POST /api/checkout", "count()": 40}}]}
            return {"results": [{"values": {"span.op": "http.server", "count()": 40}}]}
        if name == "search_attributes":
            return {"attributes": [{"key": "checkout.outcome", "name": "checkout.outcome",
                                    "type": "string", "source": "user"}]}
        if name == "find_dashboards":
            return {"dashboards": list(self.dashboards)}
        if name == "create_dashboard":
            d = {"title": a["title"], "url": f"https://acme.sentry.io/dashboard/{len(self.dashboards) + 1}/"}
            self.dashboards.append(d)
            return d
        return {}

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
