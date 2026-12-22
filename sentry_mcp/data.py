"""The Sentry questions sentry-cex asks, as MCP tool calls.

Tool names and arguments are the ones the Sentry MCP documents and that
SENTRY-MCP.md already asks the customer's agent to run, so the CLI and the agent path
produce the same file.
"""
from __future__ import annotations

from .client import McpClient, McpError


def _rows(res) -> list:
    if isinstance(res, list):
        return res
    if isinstance(res, dict):
        for k in ("results", "data", "organizations", "projects", "dashboards", "items"):
            if isinstance(res.get(k), list):
                return res[k]
    return []


def list_projects(c: McpClient, org: str) -> list[dict]:
    out = []
    for p in _rows(c.call("find_projects", {"organizationSlug": org})):
        if isinstance(p, dict) and p.get("slug"):
            out.append({"id": str(p.get("id") or ""), "slug": p["slug"], "platform": p.get("platform")})
    return out


def region_url(c: McpClient, org: str) -> str | None:
    """The org's region URL, which create_dashboard wants. None if the server does not say."""
    try:
        for o in _rows(c.call("find_organizations", {})):
            if isinstance(o, dict) and o.get("slug") == org:
                return o.get("regionUrl") or (o.get("links") or {}).get("regionUrl")
    except McpError:
        pass
    return None


def snapshot_results(c: McpClient, org: str, *, project: str | None = None,
                     terms: list[str] | None = None, period: str = "30d") -> list:
    """Run the four reads SENTRY-MCP.md describes and return the raw tool results, in the
    shape `sentry_source.from_results` accepts."""
    scope = {"organizationSlug": org, "period": period}
    if project:
        scope["projectSlug"] = project
    results = [
        c.call("search_traces", {**scope, "fields": ["span.description", "count()"],
                                 "sort": "-count()", "limit": 100}),
        c.call("search_traces", {**scope, "fields": ["span.op", "count()"],
                                 "sort": "-count()", "limit": 50}),
        c.call("search_attributes", {**scope, "dataset": "spans", "limit": 100}),
    ]
    for t in terms or []:
        results.append(c.call("search_attributes", {**scope, "dataset": "spans", "query": t}))
    return results


def find_dashboard(c: McpClient, org: str, title: str) -> dict | None:
    """An existing dashboard with exactly this title, or None."""
    for d in _rows(c.call("find_dashboards", {"organizationSlug": org})):
        if isinstance(d, dict) and (d.get("title") or d.get("name")) == title:
            return d
    return None


def dashboard_url(res) -> str | None:
    if isinstance(res, dict):
        for k in ("url", "dashboardUrl", "link"):
            if isinstance(res.get(k), str):
                return res[k]
        d = res.get("dashboard")
        if isinstance(d, dict):
            return dashboard_url(d)
        text = res.get("text")
        if isinstance(text, str):
            import re
            m = re.search(r"https?://\S+/dashboard\S*", text)
            if m:
                return m.group(0).rstrip(").,")
    return None


def create_dashboard(c: McpClient, org: str, dashboard: dict, *, region: str | None) -> dict:
    args = {**dashboard, "organizationSlug": org}
    if region:
        args["regionUrl"] = region
    return c.call("create_dashboard", args)
