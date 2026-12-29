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


class ContentEncoding(str, Enum):
    """Response Content-Encoding as a closed set; any other value is OTHER, never the raw header."""

    IDENTITY = "identity"
    GZIP = "gzip"
    BR = "br"
    DEFLATE = "deflate"
    OTHER = "other"

    @classmethod
    def from_header(cls, value: str | None) -> "ContentEncoding":
        """No header or `identity` is IDENTITY; a single known coding its member; anything else OTHER."""
        token = (value or "").strip().lower()
        if token in ("", "identity"):
            return cls.IDENTITY
        try:
            return cls(token)
        except ValueError:
            return cls.OTHER


class TrafficKind(str, Enum):
    """What a response carried, so bytes can be split by kind. Derived by code from route and response, never stored raw."""

    STATIC = "static"
    API = "api"
    SSE = "sse"
    MEDIA = "media"
    PAGE = "page"


MAX_TEMPLATE_LENGTH = 200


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

    Route detail (all optional, None = unknown or not applicable, never a guess): `template` is the matched route's
    declared path with placeholders (never the request path), `encoding` the response Content-Encoding,
    `body_bytes_pre` the response body size before RECALL's own encoding, `kind` the traffic kind.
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
    template: str | None = None
    encoding: ContentEncoding | None = None
    body_bytes_pre: int | None = None
    kind: TrafficKind | None = None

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
        _check_bytes("body_bytes_pre", self.body_bytes_pre)
        if self.template is not None and (
            not isinstance(self.template, str) or not self.template.startswith("/")
            or len(self.template) > MAX_TEMPLATE_LENGTH
        ):
            raise ValueError("template must be None or a route template path of bounded length")
        if self.encoding is not None and not isinstance(self.encoding, ContentEncoding):
            raise ValueError("encoding must be None or a ContentEncoding")
        if self.kind is not None and not isinstance(self.kind, TrafficKind):
            raise ValueError("kind must be None or a TrafficKind")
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


class CacheClass(str, Enum):
    """Why a chat call does or does not count for prompt-cache retention. Closed set, never free text."""

    COMPARABLE = "comparable"  # the previous call of this conversation is a valid denominator
    INITIAL = "initial"  # first call seen for this conversation in this process
    MODEL_CHANGED = "model_changed"
    PROVIDER_CHANGED = "provider_changed"
    MODEL_UNKNOWN = "model_unknown"  # the model id is not a plain id, so it cannot be told apart from another
    TOOLS_UNKNOWN = "tools_unknown"  # the tool definitions could not be fingerprinted
    TOOLS_CHANGED = "tools_changed"  # the tool definitions sent differ from the previous call
    AFTER_COMPACTION = "after_compaction"
    AFTER_CONTEXT_RESET = "after_context_reset"  # the history was cut or restarted since the previous call
    AFTER_INCOMPLETE = "after_incomplete"  # the previous call failed, was cancelled or abandoned, or had no usage
    CALL_INCOMPLETE = "call_incomplete"  # this call failed, was cancelled or abandoned
    USAGE_UNKNOWN = "usage_unknown"  # this call succeeded but reported no input tokens
    UNSUPPORTED_PROVIDER = "unsupported_provider"  # the provider reports no cache figures to compare
    PRIOR_UNREPORTED = "prior_unreported"  # the previous call lacks the figures its provider's denominator needs
    CURRENT_UNREPORTED = "current_unreported"  # this call reported no cache read figure
    PRIOR_EMPTY = "prior_empty"  # the denominator would be 0


class CacheStep(str, Enum):
    NEW_TURN = "new_turn"  # the first model call after a user message
    TOOL_FOLLOWUP = "tool_followup"  # a later call of the same reply, after tool results


class CacheBasis(str, Enum):
    READ_WRITE = "read_write"  # previous cache read + cache write (both reported)
    INPUT_PROXY = "input_proxy"  # previous total input, only a proxy: used when the provider reports no cache write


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
    # Prompt-cache retention, only for chat model calls (None everywhere otherwise). `cached_tokens` over
    # `cache_prior_tokens` is the raw retention (it can exceed 1; cap only when aggregating). `cache_prior_tokens` and
    # `cache_basis` are set only when `cache_class` is COMPARABLE. `cache_gap_s` is the seconds since the previous
    # call of the same conversation ended (a number only; None for the first call).
    cache_write_tokens: int | None = None
    cache_prior_tokens: int | None = None
    cache_basis: CacheBasis | None = None
    cache_class: CacheClass | None = None
    cache_step: CacheStep | None = None
    cache_gap_s: float | None = None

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
        for name in ("input_tokens", "output_tokens", "cached_tokens", "reasoning_tokens", "ttft_ms",
                     "cache_write_tokens", "cache_prior_tokens"):
            _check_count(name, getattr(self, name))
        for name, kind in (("cache_basis", CacheBasis), ("cache_class", CacheClass), ("cache_step", CacheStep)):
            if getattr(self, name) is not None and not isinstance(getattr(self, name), kind):
                raise ValueError(f"{name} must be None or a {kind.__name__}")
        if self.cache_gap_s is not None and (
            isinstance(self.cache_gap_s, bool) or not isinstance(self.cache_gap_s, (int, float))
            or not math.isfinite(self.cache_gap_s) or self.cache_gap_s < 0
        ):
            raise ValueError("cache_gap_s must be None or a finite number >= 0")
        if self.cache_class is None and any(
            getattr(self, n) is not None for n in ("cache_prior_tokens", "cache_basis", "cache_step", "cache_gap_s")
        ):
            raise ValueError("cache figures need a cache_class")
        if (self.cache_class is CacheClass.COMPARABLE) != (self.cache_prior_tokens is not None):
            raise ValueError("cache_prior_tokens is set exactly when the call is comparable")
        if (self.cache_prior_tokens is None) != (self.cache_basis is None):
            raise ValueError("cache_basis goes with cache_prior_tokens")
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


class StepKind(str, Enum):
    """Which agent step a record times. Closed set; `associative_use` says whether a found hint reached the turn."""

    ASSOCIATIVE = "associative"  # one whole lookup job: query proposal, search and selection
    ASSOCIATIVE_SEARCH = "associative_search"  # the index search alone
    ASSOCIATIVE_USE = "associative_use"  # what became of a found hint: used in the turn, or late
    TOOL = "tool"
    APPROVAL = "approval"


class StepOutcome(str, Enum):
    """How a step ended. Which values a step accepts is fixed by `STEP_OUTCOMES`."""

    OK = "ok"
    ERROR = "error"
    CANCELLED = "cancelled"
    # associative
    DECLINED = "declined"  # the query model answered NONE: no lookup needed
    DISCARDED = "discarded"  # the query model output was not a usable query
    NO_MATCH = "no_match"  # a search ran and selected no fragment
    FOUND = "found"  # a search ran and selected fragments
    # associative_use
    USED = "used"
    LATE = "late"  # the hint was found after the reply no longer accepted it, or the turn ended first
    # approval
    USER_APPROVED = "user_approved"
    DENIED = "denied"
    TIMED_OUT = "timed_out"
    SHUTDOWN = "shutdown"
    APPROVED = "approved"  # the smart reviewer allowed it
    ESCALATED = "escalated"  # the smart reviewer sent it to the user


class AssociativeMode(str, Enum):
    PARALLEL = "parallel"  # the model starts without waiting for the search
    SEQUENTIAL = "sequential"  # the model starts once the search has finished


class ApprovalKind(str, Enum):
    """Kind of the approval: the backend kind of a terminal card, `internal` for other cards, `reviewer` for the smart reviewer."""

    LOCAL = "local"
    SANDBOX = "sandbox"
    MACHINE = "machine"
    INTERNAL = "internal"
    REVIEWER = "reviewer"


TOOL_KIND_MCP = "mcp"  # every MCP tool, whatever its server or name

_ASSOCIATIVE_OUTCOMES = frozenset(StepOutcome(v) for v in (
    "declined", "discarded", "no_match", "found", "error", "cancelled",
))
STEP_OUTCOMES: dict[StepKind, frozenset[StepOutcome]] = {
    StepKind.ASSOCIATIVE: _ASSOCIATIVE_OUTCOMES,
    StepKind.ASSOCIATIVE_SEARCH: frozenset({StepOutcome.OK, StepOutcome.ERROR, StepOutcome.CANCELLED}),
    StepKind.ASSOCIATIVE_USE: frozenset({StepOutcome.USED, StepOutcome.LATE}),
    StepKind.TOOL: frozenset({StepOutcome.OK, StepOutcome.ERROR, StepOutcome.CANCELLED}),
    StepKind.APPROVAL: frozenset(StepOutcome(v) for v in (
        "user_approved", "denied", "timed_out", "cancelled", "shutdown", "approved", "escalated", "error",
    )),
}


def tool_kinds() -> frozenset[str]:
    """The tool kinds a record may carry: the built-in tool names plus `mcp`. Read lazily (the agent package imports this one)."""
    from src.agent.tools import TOOL_ORDER

    return frozenset(TOOL_ORDER) | {TOOL_KIND_MCP}


def _allowed_kinds(step: StepKind) -> frozenset[str]:
    if step is StepKind.TOOL:
        return tool_kinds()
    if step is StepKind.APPROVAL:
        return frozenset(k.value for k in ApprovalKind)
    return frozenset(m.value for m in AssociativeMode)


@dataclass(frozen=True, slots=True)
class StepRecord:
    """One finished agent step: who (internal user id), which step, a closed kind and outcome, and how long.

    `kind` is `parallel|sequential` for the associative steps, a built-in tool name or `mcp` for a tool, an
    `ApprovalKind` value for an approval. `count` is only for the associative steps: fragments selected (`found` is at
    least 1, `no_match` is 0) and, for a search, the raw candidates returned. None is not applicable, never 0.
    No text, query, fragment, command, path, URL, argument or server/tool name of MCP is ever stored.
    """

    run_id: str
    at: float
    user_id: str
    step: StepKind
    kind: str
    outcome: StepOutcome
    duration_ms: int
    count: int | None = None
    error_type: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.run_id, str) or not _RUN_ID_RE.fullmatch(self.run_id):
            raise ValueError("run_id must be a 32-character lowercase hex run id")
        if isinstance(self.at, bool) or not isinstance(self.at, (int, float)) or not math.isfinite(self.at) or self.at < 0:
            raise ValueError("at must be a finite UTC epoch >= 0")
        if not isinstance(self.user_id, str) or not _USER_ID_RE.fullmatch(self.user_id):
            raise ValueError("user_id must be an opaque id of letters, digits, '_' or '-' (1-64)")
        if not isinstance(self.step, StepKind):
            raise ValueError("step must be a StepKind")
        if not isinstance(self.outcome, StepOutcome) or self.outcome not in STEP_OUTCOMES[self.step]:
            raise ValueError(f"outcome is not valid for the {self.step.value} step")
        if not isinstance(self.kind, str) or self.kind not in _allowed_kinds(self.step):
            raise ValueError(f"kind is not valid for the {self.step.value} step")
        if self.duration_ms is None:
            raise ValueError("duration_ms is required")
        _check_count("duration_ms", self.duration_ms)
        _check_count("count", self.count)
        if self.step is StepKind.ASSOCIATIVE:
            expected = {StepOutcome.NO_MATCH: 0}.get(self.outcome)
            if self.outcome is StepOutcome.FOUND:
                if self.count is None or self.count < 1:
                    raise ValueError("a found lookup needs a count of at least 1")
            elif self.count != expected:
                raise ValueError(f"count is not valid for a {self.outcome.value} lookup")
        elif self.step is StepKind.ASSOCIATIVE_SEARCH:
            if (self.count is not None) != (self.outcome is StepOutcome.OK):
                raise ValueError("only an ok search carries a count")
        elif self.count is not None:
            raise ValueError(f"the {self.step.value} step has no count")
        if self.outcome is StepOutcome.ERROR:
            if self.error_type is None or not _ERROR_TYPE_RE.fullmatch(self.error_type):
                raise ValueError("an error outcome needs a short error_type token (class name)")
        elif self.error_type is not None:
            raise ValueError("error_type is only for the error outcome")


class TurnChannel(str, Enum):
    """Where a finished turn came from. Closed set; `other` covers system turns with no better label."""

    WEB = "web"
    TELEGRAM = "telegram"
    TASK = "task"
    AUTOMATION = "automation"
    DREAM = "dream"
    OTHER = "other"


class TurnOutcome(str, Enum):
    OK = "ok"
    ERROR = "error"
    CANCELLED = "cancelled"  # the person pressed stop
    INTERRUPTED = "interrupted"  # replaced by a newer message, timed out or otherwise cut short


@dataclass(frozen=True, slots=True)
class TurnRecord:
    """One finished user or agent turn: who (internal user id), which channel, how it ended and how long it took."""

    run_id: str
    at: float
    user_id: str
    channel: TurnChannel
    outcome: TurnOutcome
    duration_ms: int

    def __post_init__(self) -> None:
        if not isinstance(self.run_id, str) or not _RUN_ID_RE.fullmatch(self.run_id):
            raise ValueError("run_id must be a 32-character lowercase hex run id")
        if isinstance(self.at, bool) or not isinstance(self.at, (int, float)) or not math.isfinite(self.at) or self.at < 0:
            raise ValueError("at must be a finite UTC epoch >= 0")
        if not isinstance(self.user_id, str) or not _USER_ID_RE.fullmatch(self.user_id):
            raise ValueError("user_id must be an opaque id of letters, digits, '_' or '-' (1-64)")
        if not isinstance(self.channel, TurnChannel) or not isinstance(self.outcome, TurnOutcome):
            raise ValueError("channel must be a TurnChannel and outcome a TurnOutcome")
        if self.duration_ms is None:
            raise ValueError("duration_ms is required")
        _check_count("duration_ms", self.duration_ms)


@dataclass(frozen=True, slots=True)
class ReplyRecord:
    """Reads after one web reply: GETs of chat read routes by the same session within `window_s` after the send stream ended."""

    run_id: str
    at: float
    reads_after: int
    window_s: int

    def __post_init__(self) -> None:
        if not isinstance(self.run_id, str) or not _RUN_ID_RE.fullmatch(self.run_id):
            raise ValueError("run_id must be a 32-character lowercase hex run id")
        if isinstance(self.at, bool) or not isinstance(self.at, (int, float)) or not math.isfinite(self.at) or self.at < 0:
            raise ValueError("at must be a finite UTC epoch >= 0")
        _check_count("reads_after", self.reads_after)
        _check_count("window_s", self.window_s)
        if self.reads_after is None or not self.window_s:
            raise ValueError("reads_after and a positive window_s are required")
