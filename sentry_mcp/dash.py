"""Create the planned dashboards (`.agents/journeys/<id>-DASHBOARD.json`) through the MCP.

Rules, from the skill's dashboards reference:
- show exactly what will be created and get a yes first;
- projectSlugs and environments are never guessed;
- an existing dashboard with the same title is left alone (find before create, so a
  retry after a timeout cannot make a second one);
- the file records the result (`status: created`, `dashboard_url`).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import data
from .client import McpClient, McpError

ALLOWED = ("title", "intent", "period", "environments", "projectSlugs", "widgets")


def plan_files(repo: Path, only: list[str] | None = None) -> list[Path]:
    files = sorted((repo / ".agents" / "journeys").glob("*-DASHBOARD.json"))
    if only:
        want = set(only)
        files = [f for f in files if f.name[: -len("-DASHBOARD.json")] in want]
    return files


def describe(doc: dict, org: str) -> str:
    d = doc["dashboard"]
    scope = ", ".join(d.get("projectSlugs") or []) or "no projects"
    env = ", ".join(d.get("environments") or []) or "all environments"
    lines = [f"  {d['title']}  (org {org}; projects: {scope}; environments: {env}; period {d.get('period')})"]
    for w in d.get("widgets", []):
        lines.append(f"    - {w.get('displayType')}: {w.get('title')}")
    return "\n".join(lines)


def _record_context(repo: Path, jid: str, url: str) -> None:
    ctx = repo / ".agents" / "journeys" / "CONTEXT.md"
    try:
        text = ctx.read_text()
    except OSError:
        return
    out, done = [], False
    for line in text.splitlines():
        if not done and line.startswith(f"| {jid} |") and " | none | " in line:
            line, done = line.replace(" | none | ", f" | {url} | ", 1), True
        out.append(line)
    if done:
        ctx.write_text("\n".join(out) + "\n")


def push(repo: Path, c: McpClient, org: str, *, projects: list[str], envs: list[str],
         all_envs: bool, confirm, say=print, only: list[str] | None = None,
         dry_run: bool = False) -> int:
    """0 if every plan is created or already exists, 1 if any was refused or failed."""
    files = plan_files(repo, only)
    if not files:
        say("No .agents/journeys/*-DASHBOARD.json found. Run `sentry-cex report` first.")
        return 1
    if not projects:
        say("error: pass --project (one or more project slugs). The scope is never guessed.")
        return 1
    if not envs and not all_envs:
        say("error: pass --env NAME (repeatable), or --all-environments. The scope is never guessed.")
        return 1

    region = None if dry_run else data.region_url(c, org)
    rc = 0
    for f in files:
        jid = f.name[: -len("-DASHBOARD.json")]
        try:
            doc = json.loads(f.read_text())
            dash = {k: v for k, v in doc["dashboard"].items() if k in ALLOWED}
        except (OSError, ValueError, KeyError):
            say(f"{jid}: cannot read {f.name} as a dashboard plan; skipped.")
            rc = 1
            continue
        if doc.get("status") == "created" and doc.get("dashboard_url"):
            say(f"{jid}: already created at {doc['dashboard_url']}; nothing to do.")
            continue
        dash["projectSlugs"], dash["environments"] = list(projects), list(envs)
        doc["dashboard"] = {**doc["dashboard"], **dash}
        say(f"{jid}: will create\n" + describe(doc, org))
        if dry_run:
            continue
        try:
            existing = data.find_dashboard(c, org, dash["title"])
            if existing:
                url = data.dashboard_url(existing)
                say(f"{jid}: a dashboard titled '{dash['title']}' already exists"
                    f"{' at ' + url if url else ''}. Left alone (sentry-cex never overwrites one).")
                continue
            if not confirm(f"Create '{dash['title']}' in {org}?"):
                say(f"{jid}: not created.")
                rc = 1
                continue
            res = data.create_dashboard(c, org, dash, region=region)
        except McpError as exc:
            say(f"{jid}: failed: {exc}\n  Check whether it was created before retrying "
                "(re-running looks for the title first). Creating needs write access to dashboards.")
            rc = 1
            continue
        url = data.dashboard_url(res)
        doc["status"] = "created"
        doc["dashboard_url"] = url
        doc["unresolved"] = [u for u in doc.get("unresolved", [])
                             if u not in ("organizationSlug", "projectSlugs", "environments")]
        f.write_text(json.dumps(doc, indent=2) + "\n")
        if url:
            _record_context(repo, jid, url)
        say(f"{jid}: created{' at ' + url if url else ' (the server gave no URL; find it by title)'}.")
    return rc
