---
title: Install
description: Requirements, and how to add the skill and the Sentry MCP server to Claude Code, OpenCode and other coding agents.
order: 2
---

# Install

The skill is part of Sentry's agent plugin source, `getsentry/sentry-for-ai`. It is not in
the released plugin yet, so for now you build it from the development branch.

## Requirements

- **A coding agent that loads skills**, such as Claude Code, OpenCode, Cursor, Codex or
  GitHub Copilot.
- **The application's code**, opened in that agent.
- **The Sentry MCP server**, connected and signed in. It is how the agent reads what
  Sentry already receives. Read access is enough, except for the optional dashboard
  step, which needs write access to dashboards; grant it only when you ask for the
  dashboard. Without it the skill still works from the code alone, with no
  baseline.
- To build the skill: `git`, `bash` and `rsync`.

## 1. Build the skill

```bash
git clone -b add-instrument-journeys https://github.com/serglom21/sentry-for-ai
cd sentry-for-ai
src/plugins/claude/build.sh ../sentry-plugin
```

`../sentry-plugin` now holds the Claude Code plugin, with every Sentry skill and its
reference files under `skills/`. Other agents have their own build script in
`src/plugins/<agent>/build.sh`: `agent-plugin`, `antigravity`, `codex`, `copilot`,
`cursor` and `grok`.

## 2. Add it to your agent

### Claude Code

Start Claude Code in the application's folder with the plugin loaded for that session:

```bash
cd ~/path/to/your-app
claude --plugin-dir ~/path/to/sentry-plugin
```

The plugin includes the Sentry MCP server. Run `/mcp` and sign in to Sentry.

### OpenCode

Copy the skills into the project, so they stay out of your other work:

```bash
cd ~/path/to/your-app
mkdir -p .opencode/skills
cp -r ~/path/to/sentry-plugin/skills/* .opencode/skills/
```

To use them in every project instead, copy them to `~/.config/opencode/skills/`.

Add the Sentry MCP server in `opencode.json` at the project root:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "sentry": {
        "type": "remote",
        "url": "https://mcp.sentry.dev/mcp"
      }
    }
  }
}
```

Sign in with `opencode mcp auth sentry`, or with `/mcps` inside OpenCode. Restart
OpenCode after adding or updating skills.

### Other agents

Build the plugin for your agent with its script in `src/plugins/`, then install it the way
that agent installs local plugins. Connect the Sentry MCP server at
`https://mcp.sentry.dev/mcp`; Sentry's
[MCP setup guide](https://docs.sentry.io/product/sentry-mcp/) covers Cursor, VS Code,
Codex and others.

## 3. Check it loaded

Ask the agent:

```text
Which user flows in this app should we track in Sentry?
```

It should start by detecting your platform and asking about your goals. If it answers from
general knowledge instead, the skill did not load; see [Troubleshooting](/faq).

## Updating

Pull the branch, run the build script again, and replace the skills in your agent. Start a
new session so the agent reads the new version.

## Removing

Delete the copied skills (for OpenCode, `.opencode/skills/` and the `sentry` entry in
`opencode.json`), or start Claude Code without `--plugin-dir`. Files the skill wrote to
`.agents/journeys/` are yours to keep or delete.
