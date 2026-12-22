"""MCP over streamable HTTP, enough to list tools and call them."""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request

from . import oauth, store

DEFAULT_MCP_URL = "https://mcp.sentry.dev/mcp"
PROTOCOL_VERSION = "2025-06-18"
TOKEN_ENV = "SENTRY_CEX_MCP_TOKEN"


class McpError(Exception):
    pass


class McpAuthRequired(McpError):
    """Not signed in, or the saved login no longer works."""


def mcp_url(explicit: str | None = None) -> str:
    return (explicit or os.environ.get("SENTRY_MCP_URL") or DEFAULT_MCP_URL).rstrip("/")


def _parse_body(raw: str, content_type: str, rid) -> dict:
    """A JSON-RPC response from either a JSON body or a server-sent-event stream."""
    if "text/event-stream" in content_type:
        for block in re.split(r"\r?\n\r?\n", raw):
            data = "\n".join(line[5:].lstrip() for line in block.splitlines()
                             if line.startswith("data:"))
            if not data:
                continue
            try:
                msg = json.loads(data)
            except ValueError:
                continue
            if isinstance(msg, dict) and msg.get("id") == rid and ("result" in msg or "error" in msg):
                return msg
        raise McpError("the server's event stream ended without a response")
    try:
        msg = json.loads(raw)
    except ValueError:
        raise McpError("the server returned a response that is not JSON") from None
    if isinstance(msg, list):
        msg = next((m for m in msg if isinstance(m, dict) and m.get("id") == rid), {})
    return msg


def unpack(result: dict):
    """A tool result as data: structuredContent, else JSON in the text, else the text."""
    if result.get("isError"):
        text = " ".join(c.get("text", "") for c in result.get("content", []) if isinstance(c, dict))
        raise McpError(text.strip()[:500] or "the tool reported an error")
    if isinstance(result.get("structuredContent"), (dict, list)):
        return result["structuredContent"]
    text = "\n".join(c.get("text", "") for c in result.get("content", [])
                     if isinstance(c, dict) and c.get("type") == "text")
    try:
        return json.loads(text)
    except ValueError:
        return {"text": text}


class McpClient:
    def __init__(self, url: str | None = None, *, timeout: int = 90):
        self.url = mcp_url(url)
        self.timeout = timeout
        self._session: str | None = None
        self._version = PROTOCOL_VERSION
        self._id = 0
        self._tools: dict[str, dict] | None = None
        self._login: dict | None = None

    # -- auth ------------------------------------------------------------
    def _token(self) -> str | None:
        env = os.environ.get(TOKEN_ENV)
        if env:
            return env.strip()
        self._login = self._login or store.load(self.url)
        if not self._login:
            return None
        if store.expired(self._login):
            self._login = self._refresh()
        return self._login["access_token"]

    def _refresh(self) -> dict:
        try:
            return oauth.refresh(self._login)
        except oauth.OAuthError as exc:
            raise McpAuthRequired(f"your Sentry login expired ({exc}). Run: sentry-cex login") from None

    # -- transport -------------------------------------------------------
    def _post(self, payload: dict, *, retry_auth: bool = True) -> dict | None:
        token = self._token()
        if not token:
            raise McpAuthRequired("not signed in to the Sentry MCP. Run: sentry-cex login")
        oauth._check_url(self.url)
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream",
                   "Authorization": f"Bearer {token}",
                   "MCP-Protocol-Version": self._version}
        if self._session:
            headers["Mcp-Session-Id"] = self._session
        req = urllib.request.Request(self.url, data=json.dumps(payload).encode(), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                sid = resp.headers.get("Mcp-Session-Id")
                if sid:
                    self._session = sid
                raw = resp.read().decode(errors="replace")
                if resp.status == 202 or not raw.strip():
                    return None
                return _parse_body(raw, resp.headers.get("Content-Type", ""), payload.get("id"))
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                if retry_auth and self._login and not os.environ.get(TOKEN_ENV):
                    self._login = self._refresh()
                    return self._post(payload, retry_auth=False)
                raise McpAuthRequired("the Sentry MCP rejected the login. Run: sentry-cex login") from None
            detail = exc.read().decode(errors="replace")[:300]
            raise McpError(f"HTTP {exc.code} from the Sentry MCP: {detail}") from None
        except (urllib.error.URLError, OSError) as exc:
            raise McpError(f"cannot reach the Sentry MCP at {self.url}: {getattr(exc, 'reason', exc)}") from None

    def _rpc(self, method: str, params: dict | None = None):
        self._id += 1
        msg = self._post({"jsonrpc": "2.0", "id": self._id, "method": method,
                          "params": params or {}})
        if msg is None:
            raise McpError(f"no response to {method}")
        if "error" in msg:
            err = msg["error"] or {}
            raise McpError(f"{method}: {err.get('message', err)}")
        return msg.get("result") or {}

    # -- protocol --------------------------------------------------------
    def connect(self) -> "McpClient":
        if self._session is not None or self._tools is not None:
            return self
        res = self._rpc("initialize", {
            "protocolVersion": PROTOCOL_VERSION, "capabilities": {},
            "clientInfo": {"name": "sentry-cex", "version": "0.1"}})
        self._version = res.get("protocolVersion") or PROTOCOL_VERSION
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return self

    def tools(self) -> dict[str, dict]:
        if self._tools is None:
            self.connect()
            found: dict[str, dict] = {}
            cursor = None
            for _ in range(20):
                res = self._rpc("tools/list", {"cursor": cursor} if cursor else {})
                for t in res.get("tools", []):
                    found[t["name"]] = t
                cursor = res.get("nextCursor")
                if not cursor:
                    break
            self._tools = found
        return self._tools

    def call(self, name: str, arguments: dict | None = None):
        """Call a tool and return its data. Reaches catalog tools through
        `execute_sentry_tool` when `name` is not a top-level tool."""
        tools = self.tools()
        if name in tools:
            return unpack(self._rpc("tools/call", {"name": name, "arguments": arguments or {}}))
        if "execute_sentry_tool" in tools:
            props = (tools["execute_sentry_tool"].get("inputSchema") or {}).get("properties", {})
            name_key = "name" if "name" in props or "tool" not in props else "tool"
            args_key = "arguments" if "arguments" in props or "params" not in props else "params"
            return unpack(self._rpc("tools/call", {
                "name": "execute_sentry_tool",
                "arguments": {name_key: name, args_key: arguments or {}}}))
        raise McpError(f"the Sentry MCP has no tool '{name}'")

    def has(self, name: str) -> bool:
        """True if the tool is top-level or the catalog can run it."""
        return name in self.tools() or "execute_sentry_tool" in self.tools()
