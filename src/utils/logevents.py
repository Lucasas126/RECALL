"""Closed allowlists for the JSON log boundary: fixed event names, component names and provider ids.

To log a new fixed event, add its exact text to the matching tuple below; the log formatter writes any other
message as a generic `log.<level>` event. Names must be constants: never an f-string, a user value or an error text.
"""
from __future__ import annotations

PROVIDER_EVENTS = (
    "account reminder diagnostics failed",
    "account reminder leaked",
    "account reminder removed",
    "claude process survived kill",
    "llm context lookup failed",
    "llm embeddings response",
    "llm fallback request failed",
    "llm reasoning options lookup failed",
    "llm request",
    "llm request failed",
    "llm response",
    "llm response format unexpected",
    "llm retry without keyterms",
    "llm retry without thinking",
    "llm stream failed after partial output",
    "llm stream failed, retrying without streaming",
    "llm usage received",
    "upstream request",
)

MCP_EVENTS = (
    "mcp.auth.completed",
    "mcp.auth.failed",
    "mcp.server.refresh_skipped",
    "mcp.server.refreshed",
    "mcp.server.start_failed",
    "mcp.server.started",
    "mcp.server.stop_timeout",
    "mcp.server.stopped",
)

# add further groups here and include them in EVENTS
EVENTS = frozenset(PROVIDER_EVENTS + MCP_EVENTS)

# `recall.<component>` loggers; `get_logger("x")` needs "x" here
COMPONENTS = frozenset({
    "agent", "associative", "automations", "config", "dream", "files_send", "mcp", "media", "notify", "pdf",
    "processes", "provider-chatgpt-subscription", "provider-claude-subscription", "provider-decisions",
    "provider-ollama", "provider-openrouter", "provider-tavily", "service", "sources", "tasks", "telegram",
    "terminal", "vector-index", "web",
})

# top-level names of third-party loggers worth telling apart; any other third-party logger is "external"
EXTERNAL_COMPONENTS = frozenset({
    "anyio", "apscheduler", "asyncio", "chromadb", "fastapi", "hpack", "httpcore", "httpx", "mcp", "starlette",
    "telegram", "urllib3", "uvicorn",
})

PROVIDERS = frozenset({"chatgpt_subscription", "claude_subscription", "ollama", "openrouter", "tavily"})
