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

AGENT_EVENTS = (
    "agent.checkpoint.failed",
    "agent.compaction.completed",
    "agent.compaction.failed",
    "agent.compaction.retry",
    "agent.context.cut",
    "agent.graph.responded",
    "agent.initialized",
    "agent.loaded",
    "agent.memory.found_nothing",
    "agent.memory.queried",
    "agent.memory.ready",
    "agent.memory.unfinished",
    "agent.memory.unused",
    "agent.reply.paused_for_memory",
    "agent.steer.failed",
    "agent.tool.completed",
    "agent.tool.failed",
    "agent.turn.started",
    "agent.usage.approximated",
    "agent.usage.recorded",
    "associative.lookup.skipped",
    "associative.query.discarded",
    "associative.recall.cancelled",
    "associative.recall.failed",
    "associative.search.finished",
    "associative.search.hits",
    "associative.search.no_hits",
)

TERMINAL_EVENTS = (
    "terminal.approval.deliver_failed",
    "terminal.approval.explain_failed",
    "terminal.approval.explanation_deliver_failed",
    "terminal.approval.remember_failed",
    "terminal.approval.resolution_deliver_failed",
    "terminal.approval.rules_apply_failed",
    "terminal.approval.timeout_unreadable",
    "terminal.approval.wait_callback_failed",
    "terminal.audit.refused_run",
    "terminal.audit.unwritable",
    "terminal.audit.write_failed",
    "terminal.backend.disabled",
    "terminal.command.cancelled",
    "terminal.command.failed",
    "terminal.command.not_run",
    "terminal.command.refused",
    "terminal.command.succeeded",
    "terminal.command.timed_out",
    "terminal.protected.config_unparsed",
    "terminal.protected.config_unreadable",
    "terminal.review.approve",
    "terminal.review.broken",
    "terminal.review.call_failed",
    "terminal.review.crashed",
    "terminal.review.escalate",
    "terminal.review.rewrite_failed",
    "terminal.review.unknown",
    "processes.finish_hook_failed",
    "processes.remote_stop_failed",
    "processes.seen_hook_failed",
)

OBSERVABILITY_EVENTS = (
    "observability.stop_failed",
    "observability.unavailable",
)

# add further groups here and include them in EVENTS
EVENTS = frozenset(PROVIDER_EVENTS + MCP_EVENTS + AGENT_EVENTS + TERMINAL_EVENTS + OBSERVABILITY_EVENTS)

# `recall.<component>` loggers; `get_logger("x")` needs "x" here
COMPONENTS = frozenset({
    "agent", "associative", "automations", "config", "dream", "files_send", "graph", "mcp", "media", "notify", "observability", "pdf",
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
