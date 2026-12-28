"""Typed, immutable HTTP measurement records: bounded vocabularies and numbers only, never payloads or URLs."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from enum import Enum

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
