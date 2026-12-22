from __future__ import annotations

"""A small Sentry MCP client for sentry-cex: OAuth login, tool calls, token storage.

Standard library only, so it runs wherever the rest of the kit runs (Python 3.9+, no
extra installs). It speaks the MCP streamable HTTP transport and the OAuth 2.1
authorization-code flow with PKCE that remote MCP servers use.
"""
from .client import McpClient, McpError, McpAuthRequired, DEFAULT_MCP_URL  # noqa: F401
