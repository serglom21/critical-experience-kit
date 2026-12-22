"""OAuth 2.1 login for a remote MCP server: discovery, dynamic client registration,
authorization code + PKCE through a loopback redirect, refresh.

Follows the MCP authorization spec: the protected-resource metadata (RFC 9728) names the
authorization server, whose metadata (RFC 8414) gives the endpoints; the client registers
itself (RFC 7591) as a public client; the `resource` parameter (RFC 8707) binds the token
to the MCP server.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

from . import store

CLIENT_NAME = "sentry-cex"
LOGIN_TIMEOUT = 300


class OAuthError(Exception):
    pass


def _check_url(url: str) -> None:
    """HTTPS only, except loopback for tests and local servers."""
    u = urllib.parse.urlparse(url)
    if u.scheme == "https" or (u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost")):
        return
    raise OAuthError(f"refusing a non-HTTPS URL: {url}")


def _request(url: str, *, data: dict | None = None, as_json: bool = False,
             headers: dict | None = None) -> dict:
    _check_url(url)
    body = None
    hdrs = {"Accept": "application/json"}
    if data is not None:
        if as_json:
            body = json.dumps(data).encode()
            hdrs["Content-Type"] = "application/json"
        else:
            body = urllib.parse.urlencode(data).encode()
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=body, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:300]
        raise OAuthError(f"HTTP {exc.code} from {url}: {detail}") from None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise OAuthError(f"cannot reach {url}: {getattr(exc, 'reason', exc)}") from None


def discover(mcp_url: str, resource_metadata_url: str | None = None) -> dict:
    """The authorization server's metadata, plus `resource` and `issuer`."""
    u = urllib.parse.urlparse(mcp_url)
    origin = f"{u.scheme}://{u.netloc}"
    candidates = [resource_metadata_url] if resource_metadata_url else []
    candidates += [f"{origin}/.well-known/oauth-protected-resource{u.path.rstrip('/')}",
                   f"{origin}/.well-known/oauth-protected-resource"]
    prm: dict = {}
    for c in candidates:
        try:
            prm = _request(c)
            break
        except OAuthError:
            continue
    servers = prm.get("authorization_servers") or []
    issuer = servers[0] if servers else origin
    iu = urllib.parse.urlparse(issuer)
    base = f"{iu.scheme}://{iu.netloc}"
    meta: dict = {}
    for c in (f"{base}/.well-known/oauth-authorization-server{iu.path.rstrip('/')}",
              f"{base}/.well-known/oauth-authorization-server",
              f"{base}/.well-known/openid-configuration"):
        try:
            meta = _request(c)
            break
        except OAuthError:
            continue
    for need in ("authorization_endpoint", "token_endpoint"):
        if not meta.get(need):
            raise OAuthError(f"the server's OAuth metadata has no {need}")
        _check_url(meta[need])
    methods = meta.get("code_challenge_methods_supported")
    if methods is not None and "S256" not in methods:
        raise OAuthError("the server does not support PKCE S256")
    meta["resource"] = prm.get("resource") or mcp_url
    return meta


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


class _Callback(http.server.BaseHTTPRequestHandler):
    result: dict = {}

    def do_GET(self):  # noqa: N802
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if urllib.parse.urlparse(self.path).path != "/callback":
            self.send_response(404)
            self.end_headers()
            return
        type(self).result = {k: v[0] for k, v in q.items()}
        ok = "code" in q and "error" not in q
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(
            (b"<h3>sentry-cex is signed in. You can close this tab.</h3>" if ok else
             b"<h3>Sign-in did not complete. Go back to the terminal.</h3>"))

    def log_message(self, *a):  # keep the code and state out of the terminal
        pass


def login(mcp_url: str, *, open_browser: bool = True, say=print,
          resource_metadata_url: str | None = None, timeout: int = LOGIN_TIMEOUT) -> dict:
    """Run the browser flow and save the login. Returns the saved record (no secrets
    are printed)."""
    meta = discover(mcp_url, resource_metadata_url)

    handler = type("H", (_Callback,), {"result": {}})
    server = http.server.HTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    redirect = f"http://127.0.0.1:{port}/callback"

    client_id = None
    if meta.get("registration_endpoint"):
        _check_url(meta["registration_endpoint"])
        reg = _request(meta["registration_endpoint"], as_json=True, data={
            "client_name": CLIENT_NAME,
            "redirect_uris": [redirect],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        })
        client_id = reg.get("client_id")
    if not client_id:
        server.server_close()
        raise OAuthError("the server does not allow dynamic client registration")

    verifier, challenge = _pkce()
    state = secrets.token_urlsafe(24)
    params = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect,
              "code_challenge": challenge, "code_challenge_method": "S256",
              "state": state, "resource": meta["resource"]}
    scopes = meta.get("scopes_supported")
    if scopes:
        params["scope"] = " ".join(scopes)
    url = meta["authorization_endpoint"] + ("&" if "?" in meta["authorization_endpoint"] else "?") \
        + urllib.parse.urlencode(params)

    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    say("Opening your browser to sign in to Sentry. If it does not open, visit:\n  " + url)
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    deadline = time.time() + timeout
    while time.time() < deadline and not handler.result:
        time.sleep(0.2)
    server.shutdown()
    server.server_close()
    got = handler.result
    if not got:
        raise OAuthError("timed out waiting for the browser sign-in")
    if got.get("error"):
        raise OAuthError(f"sign-in failed: {got.get('error_description') or got['error']}")
    if got.get("state") != state:
        raise OAuthError("sign-in response did not match this login (state mismatch)")
    if not got.get("code"):
        raise OAuthError("sign-in returned no code")

    tok = _request(meta["token_endpoint"], data={
        "grant_type": "authorization_code", "code": got["code"], "redirect_uri": redirect,
        "client_id": client_id, "code_verifier": verifier, "resource": meta["resource"]})
    return _save_token(mcp_url, meta, client_id, tok)


def _save_token(mcp_url: str, meta: dict, client_id: str, tok: dict, old: dict | None = None) -> dict:
    if not tok.get("access_token"):
        raise OAuthError("the token response had no access_token")
    doc = {
        "mcp_url": mcp_url,
        "client_id": client_id,
        "token_endpoint": meta["token_endpoint"],
        "resource": meta.get("resource") or mcp_url,
        "access_token": tok["access_token"],
        # Servers may rotate the refresh token, or omit it on refresh; keep the old one then.
        "refresh_token": tok.get("refresh_token") or (old or {}).get("refresh_token"),
        "expires_at": (time.time() + float(tok["expires_in"])) if tok.get("expires_in") else None,
        "saved_at": int(time.time()),
    }
    store.save(doc)
    return doc


def refresh(doc: dict) -> dict:
    """New access token from the saved refresh token. Raises OAuthError if it cannot."""
    if not doc.get("refresh_token"):
        raise OAuthError("no refresh token saved; run `sentry-cex login`")
    tok = _request(doc["token_endpoint"], data={
        "grant_type": "refresh_token", "refresh_token": doc["refresh_token"],
        "client_id": doc["client_id"], "resource": doc.get("resource") or doc["mcp_url"]})
    return _save_token(doc["mcp_url"], {"token_endpoint": doc["token_endpoint"],
                                        "resource": doc.get("resource")}, doc["client_id"], tok, doc)
