"""Typed, immutable HTTP measurement records: bounded vocabularies and numbers only, never payloads or URLs."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from enum import Enum

from src.providers.provider import safe_model

_RUN_ID_RE = re.compile(r"^[0-9a-f]{32}$")
MAX_COUNT_BYTES = 2**62


class RouteGroup(str, Enum):
    """Fixed route groups. Callers map a request to one of these; no path or dynamic segment is ever stored."""

    PAGE = "page"
    STATIC = "static"
    DASHBOARD = "dashboard"  # admin dashboard API, excluded from overviews by default
    ADMIN = "admin"
    AUTH = "auth"
    AGENTS = "agents"
    ACCOUNT = "account"
    PROVIDERS = "providers"
    TASKS = "tasks"
    DREAMS = "dreams"
    CHATS = "chats"
    FILES = "files"
    MODELS = "models"
    AUTOMATIONS = "automations"
    MCP = "mcp"
    VERSION = "version"
    OTHER = "other"


class HttpMethod(str, Enum):
    GET = "GET"
    HEAD = "HEAD"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"
    OPTIONS = "OPTIONS"
    OTHER = "OTHER"

    @classmethod
    def normalize(cls, method: str) -> "HttpMethod":
        """The matching member, or OTHER for anything outside the fixed set."""
        try:
            return cls(method.upper())
        except ValueError:
            return cls.OTHER


def _check_bytes(name: str, value: int | None) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_COUNT_BYTES:
        raise ValueError(f"{name} must be None (unknown) or an integer byte count >= 0")


@dataclass(frozen=True, slots=True)
class HttpMeasurement:
    """One finished HTTP exchange. A byte count of None means unknown; 0 means observed as zero.

    `at` is the UTC epoch second of completion, `duration_s` a monotonic duration. `incomplete` marks an exchange
    that ended early (disconnect, abort), so its byte counts are partial; `stream` marks a long-lived stream.
    """

    run_id: str
    at: float
    route: RouteGroup
    method: HttpMethod
    status: int | None
    request_bytes: int | None
    response_bytes: int | None
    duration_s: float
    incomplete: bool = False
    stream: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.run_id, str) or not _RUN_ID_RE.fullmatch(self.run_id):
            raise ValueError("run_id must be a 32-character lowercase hex run id")
        if not isinstance(self.route, RouteGroup):
            raise ValueError("route must be a RouteGroup")
        if not isinstance(self.method, HttpMethod):
            raise ValueError("method must be an HttpMethod")
        for name in ("at", "duration_s"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be a finite number >= 0")
        if self.status is not None and (
            isinstance(self.status, bool) or not isinstance(self.status, int) or not 100 <= self.status <= 599
        ):
            raise ValueError("status must be None (no response sent) or an HTTP status 100-599")
        _check_bytes("request_bytes", self.request_bytes)
        _check_bytes("response_bytes", self.response_bytes)
        if not isinstance(self.incomplete, bool) or not isinstance(self.stream, bool):
            raise ValueError("incomplete and stream must be booleans")


class CallFunction(str, Enum):
    """What a model call was for. Closed set: callers pick one, free text is never stored."""

    CHAT_TURN = "chat_turn"
    ASSOCIATIVE = "associative"
    COMPACTION = "compaction"
    TITLE = "title"
    REVIEWER = "reviewer"
    EXPLAIN = "explain"
    DREAM = "dream"
    TASK_WORKER = "task_worker"
    EMBEDDINGS = "embeddings"
    TRANSCRIPTION = "transcription"
    OTHER = "other"


class ModelProvider(str, Enum):
    """Provider classes RECALL ships; anything else is OTHER."""

    OPENROUTER = "openrouter"
    CLAUDE_SUBSCRIPTION = "claude_subscription"
    CHATGPT_SUBSCRIPTION = "chatgpt_subscription"
    OLLAMA = "ollama"
    OTHER = "other"

    @classmethod
    def normalize(cls, name: object) -> "ModelProvider":
        """The matching member, or OTHER for an unknown name."""
        try:
            return cls(name)
        except ValueError:
            return cls.OTHER


class CallOutcome(str, Enum):
    OK = "ok"
    ERROR = "error"
    CANCELLED = "cancelled"  # the caller cancelled (GenerationCancelled / task cancellation)
    ABANDONED = "abandoned"  # the consumer stopped reading a stream before its final result


_USER_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_ERROR_TYPE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")


def _check_count(name: str, value: int | None) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_COUNT_BYTES:
        raise ValueError(f"{name} must be None (unknown) or an integer >= 0")


@dataclass(frozen=True, slots=True)
class ModelCallRecord:
    """One finished provider call: who (internal user id), what for, which model and what it cost.

    Token counts and cost are None when the provider did not report them (unknown, never 0). `cached_tokens` is the
    prompt-cache read share of the input. `cost_usd` is only a cost the provider reported as a charge, not an estimate.
    `ttft_ms` is the time to the first streamed item, None when the call did not stream or produced nothing.
    `model` is a vetted short id or None. No agent, chat or content is ever stored.
    """

    run_id: str
    at: float
    user_id: str
    function: CallFunction
    provider: ModelProvider
    model: str | None
    outcome: CallOutcome
    duration_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_tokens: int | None = None
    reasoning_tokens: int | None = None
    cost_usd: float | None = None
    ttft_ms: int | None = None
    error_type: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.run_id, str) or not _RUN_ID_RE.fullmatch(self.run_id):
            raise ValueError("run_id must be a 32-character lowercase hex run id")
        if isinstance(self.at, bool) or not isinstance(self.at, (int, float)) or not math.isfinite(self.at) or self.at < 0:
            raise ValueError("at must be a finite UTC epoch >= 0")
        if not isinstance(self.user_id, str) or not _USER_ID_RE.fullmatch(self.user_id):
            raise ValueError("user_id must be an opaque id of letters, digits, '_' or '-' (1-64)")
        for name, kind in (
            ("function", CallFunction), ("provider", ModelProvider), ("outcome", CallOutcome),
        ):
            if not isinstance(getattr(self, name), kind):
                raise ValueError(f"{name} must be a {kind.__name__}")
        if self.model is not None and safe_model(self.model) is None:
            raise ValueError("model must be None or a short plain model id")
        _check_count("duration_ms", self.duration_ms)
        if self.duration_ms is None:
            raise ValueError("duration_ms is required")
        for name in ("input_tokens", "output_tokens", "cached_tokens", "reasoning_tokens", "ttft_ms"):
            _check_count(name, getattr(self, name))
        if self.cost_usd is not None and (
            isinstance(self.cost_usd, bool) or not isinstance(self.cost_usd, (int, float))
            or not math.isfinite(self.cost_usd) or self.cost_usd < 0
        ):
            raise ValueError("cost_usd must be None (not reported) or a finite number >= 0")
        if self.outcome is CallOutcome.ERROR:
            if self.error_type is None or not _ERROR_TYPE_RE.fullmatch(self.error_type):
                raise ValueError("an error outcome needs a short error_type token (class name)")
        elif self.error_type is not None:
            raise ValueError("error_type is only for the error outcome")


@dataclass(frozen=True, slots=True)
class ProcessSample:
    """Health of this process at one moment, read from the process itself (never the host, a cgroup or a container).

    `cpu_percent` is the CPU time used since the previous sample of the run divided by the elapsed time, so 100 is one
    full core and a multi-threaded process can exceed it; None for the first sample. Any field the platform or the
    permissions do not give is None (unknown, never 0). `open_files` is the file descriptor count (handle count on Windows).
    """

    run_id: str
    at: float
    rss_bytes: int | None = None
    cpu_percent: float | None = None
    threads: int | None = None
    open_files: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.run_id, str) or not _RUN_ID_RE.fullmatch(self.run_id):
            raise ValueError("run_id must be a 32-character lowercase hex run id")
        if isinstance(self.at, bool) or not isinstance(self.at, (int, float)) or not math.isfinite(self.at) or self.at < 0:
            raise ValueError("at must be a finite UTC epoch >= 0")
        for name in ("rss_bytes", "threads", "open_files"):
            _check_count(name, getattr(self, name))
        if self.cpu_percent is not None and (
            isinstance(self.cpu_percent, bool) or not isinstance(self.cpu_percent, (int, float))
            or not math.isfinite(self.cpu_percent) or self.cpu_percent < 0
        ):
            raise ValueError("cpu_percent must be None (unknown) or a finite number >= 0")
