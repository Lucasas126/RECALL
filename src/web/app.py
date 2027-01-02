from __future__ import annotations

import logging
import hashlib
import json
import re
import os
import time
from queue import Empty
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator, Callable, Iterator, Literal, Optional
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES
from starlette.middleware.sessions import SessionMiddleware

from src.utils.charts_render import close_render_worker
from src.config.agents import AgentConflict, MaxLevelConflict, UnknownApprovalRule
from src.config.levels import LevelField
from src.config.favorites import FavoriteModelId, FavoritesError
from src.config.git_pins import GitPinsError
from src.config.model_profiles import ActiveModelProfile, ModelProfiles, ModelProfilesError
from src.config.models import AgentConfig, ApprovalMode, DreamConfig, ReasoningEffort
from src.core.sources.agent_files import MemoryTarget
from src.config.preferences import PreferencesError, UserPreferences
from src.core.sources.conversations import ChatMetadataError
from src.providers.catalog import CatalogUnavailable
from src.providers.mcp import McpBusy, McpError, McpNotConnected, UnknownMcpServer
from src.service.chat import (
    AgentBusy,
    ReplyRetryUnavailable,
    RetryableReplyError,
    ChatAttachment,
    UnknownVoiceTranscription,
    ChatService,
    ServiceError,
    UnknownAgent,
    UnknownInvitation,
    StaleWatch,
    UnknownChat,
    UnknownQueueItem,
    UnknownTask,
    UnknownAutomation,
    UnknownDreamSession,
    UnknownManagedUser,
    UnknownUser,
    NotAdministrator,
    NoAvatar,
)
from src.utils.avatars import (
    MAX_UPLOAD_BYTES, AvatarStorageError, ImageTooLarge, InvalidImage, UnsupportedImageType, check_content_type,
)
from src.utils.memory import start_reporter as start_memory_reporter
from src.utils.logger import get_logger
from src.utils.logjson import log_event
from src.terminal.approvals import ApprovalForbidden, ApprovalNotFound
from src.utils.uploads import UploadTooLarge
from src.utils.i18n import InputError, error_code, error_message, message, messages
from src.utils.version import app_build, app_version, version_info
from src.web.assets import static_stamp, version_css, version_html
from src.web.static_cache import (
    GZIP_LEVEL, GZIP_MIN_BYTES, CachedStaticFiles, PrecompressedAwareGZipMiddleware, StaticCache, make_entry, respond,
)
from src.config.settings import WEB_SESSION_SECRET_ENV
from src.observability.http_counters import HttpCounterMiddleware
from src.observability.network import StoreSource
from src.observability.runtime import ObservabilityRuntime
from src.observability.source import NullSource
from src.service.files import FileGrants
from src.service.live import MAX_CHAT_SLOTS
from src.web.files_api import SID_KEY as FILES_SID_KEY, build_router as build_files_router

logger = get_logger("web")

_STATIC = Path(__file__).parent / "static"
_SESSION_KEY = "user_id"
_GZIP_MIN_BYTES = GZIP_MIN_BYTES
_GZIP_LEVEL = GZIP_LEVEL
# Starlette's defaults already skip text/event-stream, audio, video, zip and common images; add what it lacks.
_NO_GZIP_CONTENT_TYPES = (*DEFAULT_EXCLUDED_CONTENT_TYPES, "application/pdf", "application/x-ndjson", "font/*")
_SESSION_RENEWED_KEY = "renewed_at"
VOICE_TRANSCRIPTION_MAX_BYTES = 10 * 1024 * 1024  # the web UI's own limit for one recording
SESSION_MAX_AGE = 60 * 60 * 24 * 30  # a session lasts 30 days from the last renewal
SESSION_RENEW_AFTER = 60 * 60 * 24  # an active session is re-signed at most once a day


class PreferencesPatchIn(UserPreferences):
    """The preferences PATCH body, tolerant of browsers that still run the previous web UI.

    Remove one release after the first release that ships the state migrations (see docs/project/backlog.md): an old page may still send the single `background_color` /
    `background_mode` (ignored) and the `gold` accent (now `orange`). Stored files are migrated (0001), not shimmed.
    """

    @model_validator(mode="before")
    @classmethod
    def _old_browser_keys(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        data = {key: value for key, value in data.items() if key not in ("background_color", "background_mode")}
        if data.get("accent") == "gold":
            data["accent"] = "orange"
        return data


class PlatformModelsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    overrides: dict[str, Optional[str]] = Field(default_factory=dict)


class InviteIn(BaseModel):
    user_id: str


class LoginIn(BaseModel):
    user_id: str
    password: str = Field(min_length=1, max_length=1024)


class DroppedAttachmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    modality: Literal["image", "video", "document", "data"]
    index: int = Field(ge=0)


class MessageIn(BaseModel):
    content: str = ""
    attachments: list[ChatAttachment] = Field(default_factory=list)
    # rewind the chat to this stored turn (a user message) and answer `content` in its place
    edit_index: int | None = Field(default=None, strict=True, ge=0)
    # edits only: what to do with the recordings of the edited message, in order (new transcript, or null to remove)
    recordings: list[str | None] | None = Field(default=None, max_length=20)
    # edits only: the heard text was edited inside `content`, so recordings stay as players without a transcript
    transcripts_in_text: bool = False
    # edits only: attachments of the edited message to remove (the new `attachments` are added to the rest)
    drop_attachments: list[DroppedAttachmentIn] = Field(default_factory=list, max_length=50)


class QueueIn(BaseModel):
    content: str = ""
    attachments: list[ChatAttachment] = Field(default_factory=list)


class QueueEditIn(BaseModel):
    content: str


class QueueHoldIn(BaseModel):
    hold: bool


class AutomationTriggerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["at", "every", "cron", "process_end"]
    at: str = Field(default="", max_length=40)
    minutes: int = Field(default=0, ge=0)
    cron: str = Field(default="", max_length=120)
    process: str = Field(default="", max_length=20)

    def stored(self) -> dict:
        return {"kind": self.kind, "at": self.at, "minutes": self.minutes, "cron": self.cron, "process": self.process}


class AutomationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str = Field(min_length=1, max_length=64)
    instruction: str = Field(max_length=4000)
    title: str = Field(default="", max_length=80)
    trigger: AutomationTriggerIn
    remember: bool = Field(default=True, strict=True)  # may the run write the agent's own memory


class AutomationEditIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: Optional[str] = Field(default=None, max_length=4000)
    title: Optional[str] = Field(default=None, max_length=80)
    trigger: Optional[AutomationTriggerIn] = None
    remember: Optional[bool] = Field(default=None, strict=True)


class McpTokenIn(BaseModel):
    """An access token the user pastes to connect an http MCP server."""

    token: str = Field(min_length=1, max_length=4096)


class OpenRouterKeyIn(BaseModel):
    key: str = Field(max_length=600)


class ClaudeLoginCode(BaseModel):
    code: str = Field(max_length=600)


class ModelIn(BaseModel):
    model_id: FavoriteModelId
    zdr: bool | None = Field(default=None, strict=True)  # None follows the user's policy


class ChatModelIn(BaseModel):
    model_id: FavoriteModelId | None
    zdr: bool | None = Field(default=None, strict=True)


class ChatReasoningEffortIn(BaseModel):
    effort: ReasoningEffort | None


class ChatApprovalModeIn(BaseModel):
    mode: ApprovalMode | None  # null: follow the user's default


class ChatCompactionIn(BaseModel):
    auto: bool = Field(strict=True)


class ChatCreateIn(BaseModel):
    disposable: bool = Field(default=False, strict=True)
    page: Optional[str] = Field(default=None, min_length=1, max_length=64)  # lease the new chat to this page id (see the chat list's `page`)


class ChatDisposableIn(BaseModel):
    disposable: bool = Field(strict=True)


class ChatHiddenIn(BaseModel):
    hidden: bool = Field(strict=True)


class ChatTitleIn(BaseModel):
    title: str = Field(max_length=1000)


class DreamSettingsIn(BaseModel):
    dream: DreamConfig


class ReindexIn(BaseModel):
    full: bool = Field(default=False, strict=True)  # drop the index and rebuild it from scratch


class TextIn(BaseModel):
    content: str = Field(max_length=50_000)


class ApprovalIn(BaseModel):
    decision: Literal["approve", "deny"]
    scope: Literal["once", "session", "agent"] = "once"  # what an approval is remembered for; ignored for a deny


class ChatWatchSlotIn(BaseModel):
    slot: int = Field(ge=0, lt=MAX_CHAT_SLOTS)
    agent_id: str = Field(min_length=1, max_length=64)
    chat_id: str = Field(min_length=1, max_length=64)


class ChatWatchIn(BaseModel):
    """Which chats an open `/api/events?chats=1` stream follows; replaces the previous set (a higher generation wins)."""
    handle: str = Field(min_length=1, max_length=64)
    generation: int = Field(ge=1)
    slots: list[ChatWatchSlotIn] = Field(max_length=MAX_CHAT_SLOTS)


class MaxLevelIn(BaseModel):
    max_level: LevelField


class UserDeleteIn(BaseModel):
    confirm: str = Field(max_length=64)  # the user id again


class UserCreateIn(BaseModel):
    id: str = Field(max_length=64)
    name: str = Field(default="", max_length=200)
    language: str = Field(default="en", max_length=10)
    max_level: LevelField | None = None  # default: collaborator
    password: str = Field(default="", max_length=400)  # empty: one is generated and returned once


class UserAgentIn(BaseModel):
    id: str = Field(max_length=64)
    template: str = Field(default="default", max_length=64)
    name: str = Field(default="", max_length=200)
    model: str = Field(default="", max_length=300)


class UserKeyIn(BaseModel):
    key: str = Field(max_length=600)


class TaskSteerIn(BaseModel):
    text: str


async def _read_upload(request: Request) -> bytes:
    """The raw request body, refused as soon as it is over the avatar size limit (never fully buffered)."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_UPLOAD_BYTES:
        raise ImageTooLarge("The image is larger than {limit} MiB.", limit=MAX_UPLOAD_BYTES // (1024 * 1024))
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_UPLOAD_BYTES:
            raise ImageTooLarge("The image is larger than {limit} MiB.", limit=MAX_UPLOAD_BYTES // (1024 * 1024))
        chunks.append(chunk)
    return b"".join(chunks)


def _avatar_response(request: Request, avatar, content: bytes) -> Response:
    """The stored picture (PNG or animated WEBP) with a revalidating cache: the browser asks every time and gets a 304 while it is unchanged."""
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=0, must-revalidate",
        "ETag": avatar.etag,
    }
    if avatar.etag in (tag.strip() for tag in request.headers.get("if-none-match", "").split(",")):
        return Response(status_code=304, headers=headers)
    return Response(content, media_type=avatar.media_type, headers=headers)


def _dreams_revision(items: list) -> str:
    """A short digest of the footer's dream overview: the page refetches the overview only when it changes."""
    return hashlib.sha1(json.dumps(items, sort_keys=True).encode()).hexdigest()[:12]


def _sse(event: str, data, generation_id: str = "") -> str:
    event_id = f"id: {generation_id}\n" if generation_id else ""
    return f"{event_id}event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


REPLY_OUTCOME_LIMIT = 25  # shown turns the end of a reply reports (the web page's first window of a chat)
CHANGES_HEARTBEAT_SECONDS = 20.0  # a comment line this often keeps proxies from closing an idle stream
_CHANGES_POLL_SECONDS = 2.0  # how often the stream looks again, so a closed connection is noticed and unsubscribed


def _changes_stream(queue, unsubscribe, heartbeat: float = CHANGES_HEARTBEAT_SECONDS) -> Iterator[str]:
    """A chat's change notices as SSE (`event: change`, data `{kind}`) with periodic heartbeats; ends when the client leaves."""
    idle = 0.0
    try:
        yield ": open\n\n"
        while True:
            try:
                kind = queue.get(timeout=min(_CHANGES_POLL_SECONDS, heartbeat))
            except Empty:
                idle += min(_CHANGES_POLL_SECONDS, heartbeat)
                if idle >= heartbeat:
                    idle = 0.0
                    yield ": keepalive\n\n"
                continue
            idle = 0.0
            yield _sse("change", {"kind": kind})
    finally:
        unsubscribe()


async def _user_events_stream(stream, unsubscribe, request: Request, heartbeat: float = CHANGES_HEARTBEAT_SECONDS):
    """A person's change notices as SSE with keepalives; no thread is held while idle.

    `event: change` carries `{kinds}` (lists, preferences...) and, when a chat's dots changed, `{rows}`: one
    `{agent_id, chat_id, unread?, pending_approvals?, active?}` per chat for the page to apply before its list refetch. A stream opened to watch chats first says `event: ready`
    with its opaque `{handle}`, then sends `event: chat` with `{notices}` (slot, generation, kinds or gone), never ids."""
    try:
        yield ": open\n\n"
        if stream.handle:
            yield _sse("ready", {"handle": stream.handle})
        while True:
            kinds, closed = await stream.next(heartbeat)
            if closed:
                return
            notices = stream.drain_chats()
            rows = stream.drain_rows()
            if kinds or rows:
                yield _sse("change", {"kinds": kinds, "rows": rows} if rows else {"kinds": kinds})
            if notices:
                yield _sse("chat", {"notices": notices})
            if kinds or rows or notices:
                continue
            if await request.is_disconnected():
                return
            yield ": keepalive\n\n"
    finally:
        unsubscribe()


def _compaction_stream(events, language: str) -> Iterator[str]:
    """`/compact` as SSE: a `working` event now, then the outcome as text; the answer is not stored in the chat."""
    generation_id = uuid4().hex
    yield _sse("working", message(language, "Compacting the chat…"), generation_id)
    try:
        yield _sse("text", "".join(event.text or "" for event in events if event.kind == "text"), generation_id)
    except Exception as exc:
        log_event(logger, logging.WARNING, "web.compaction.stream_failed", error_type=type(exc).__name__)
        yield _sse("error", _error_payload(language, exc), generation_id)
    yield _sse("done", "", generation_id)


_GENERATED_CHAT_ID = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")  # the ids `ConversationsSource.create` makes


def _chat_replaced_stream(chat: dict, stream: Iterator[str]) -> Iterator[str]:
    """Tell the page its chat was replaced (`chat_replaced`: the new chat's summary), then the reply."""
    yield _sse("chat_replaced", chat)
    yield from stream


def _event_stream(
    events, language: str, user_id: str, agent_id: str, chat_id: str, outcome: Optional[Callable[[], dict]] = None,
    *, requester: str | None = None,
) -> Iterator[str]:
    """Format a reply's events as SSE; failures are reported in-band and `done` always closes the stream.

    `outcome` (the stored state of the chat once the reply ended) rides on `done`, so the page does not read the chat
    again to learn it; when it cannot be computed `done` carries nothing and the page reads the chat as before."""
    generation_id = ""
    turn_metadata = None
    try:
        for event in events:
            generation_id = event.generation_id
            if event.kind in ("reasoning", "text", "interrupted") and event.data and event.data.get("provider"):
                metadata = {key: event.data.get(key) for key in ("provider", "model")}
                if metadata != turn_metadata:
                    yield _sse("turn_metadata", metadata, generation_id)
                    turn_metadata = metadata
            if event.kind == "interrupted":
                data = {"content": event.text, **(event.data or {})}
            else:
                data = (
                    event.data if event.kind in ("tool_start", "tool", "memory", "approval", "approval_resolved", "approval_explanation", "speaker", "task_started", "transcript", "uploads", "delivered", "queue_injected")
                    else event.text
                )
            yield _sse(event.kind, data, generation_id)
            if event.kind == "usage" and event.data:  # the numbers of the report, for the context ring
                yield _sse("usage_data", event.data, generation_id)
    except Exception as e:  # the response has started: report the failure in-band
        log_event(logger, logging.ERROR, "web.reply.failed", user_id=user_id, exc_info=True)
        if isinstance(e, RetryableReplyError):
            generation_id = e.generation_id
            payload = _error_payload(language, e.cause)
            if requester == (e.author or user_id):
                payload = payload if isinstance(payload, dict) else {"message": payload}
                payload.update(error_id=e.error_id, retryable=True)
        else:
            payload = _error_payload(language, e)
        yield _sse("error", payload, generation_id)
    stored = ""
    if outcome is not None:
        try:
            stored = {"stored": outcome()}
        except Exception:
            log_event(logger, logging.WARNING, "web.reply.stored_state_unreadable", user_id=user_id, exc_info=True)
    yield _sse("done", stored, generation_id)


def create_app(
    service: Optional[ChatService] = None, *, dream_scheduler: Optional[bool] = None,
    observability: Optional[ObservabilityRuntime] = None,
) -> FastAPI:
    """Web channel: an HTTP/SSE adapter over `ChatService`.

    The user comes from a signed session cookie set after password authentication. The dream
    scheduler runs while the app is up; by default only when the app builds its own service.
    With an `observability` runtime the app records its run and passive HTTP counters; without one it records nothing.
    """
    if dream_scheduler is None:
        dream_scheduler = service is None
    service = service or ChatService(origins={"web"})
    if observability is not None and type(service.metrics_source) is NullSource:
        service.metrics_source = StoreSource(observability.store, process_sample_s=observability.process_sample_s)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if dream_scheduler:
            service.start_dream_scheduler()
        start_memory_reporter()
        if observability is not None:
            observability.start()
        yield
        if observability is not None:
            observability.stop()
        close_render_worker()
        service.close()

    app = FastAPI(title="RECALL", lifespan=lifespan)
    session_secret = os.environ.get(WEB_SESSION_SECRET_ENV)
    if not session_secret:
        raise RuntimeError(
            f"Set the {WEB_SESSION_SECRET_ENV} environment variable before starting the web UI"
        )
    app.add_middleware(
        SessionMiddleware,
        secret_key=session_secret,
        session_cookie="recall_session",
        same_site="lax",  # "strict" would drop the cookie when arriving from an outside link
        https_only=False,
        max_age=SESSION_MAX_AGE,
    )

    # Outermost, so it also covers static files and JSON. Event streams (text/event-stream, every live stream of
    # the API) and already-compressed media are skipped; Range (206) answers are never touched. Frontend files served
    # from the in-memory cache (src/web/static_cache.py) carry their own gzip copy and pass through.
    app.add_middleware(
        PrecompressedAwareGZipMiddleware,
        minimum_size=_GZIP_MIN_BYTES,
        compresslevel=_GZIP_LEVEL,
        exclude_content_types=_NO_GZIP_CONTENT_TYPES,
    )

    def current_user(request: Request) -> str:
        user_id = request.session.get(_SESSION_KEY)
        if not user_id:
            raise HTTPException(401, message(request.headers.get("Accept-Language", "en"), "not logged in"))
        try:
            service.login(user_id)
        except UnknownUser:
            request.session.clear()
            raise HTTPException(401, message(request.headers.get("Accept-Language", "en"), "not logged in")) from None
        # SessionMiddleware only re-signs a modified session, so touch it once a day: the cookie expiry slides while in use.
        now = int(time.time())
        if now - int(request.session.get(_SESSION_RENEWED_KEY, 0)) >= SESSION_RENEW_AFTER:
            request.session[_SESSION_RENEWED_KEY] = now
        return user_id

    def agent_owner(agent_id: str, user_id: str = Depends(current_user)) -> str:
        """The owner holding the path's agent for the logged-in person: themself or a space they belong to.

        Routes pass this to the service as the data-plane user. Not a member (or no such agent): the person's own id,
        so the service answers with the same 404 as for another user's agent.
        """
        return service.agent_owner(user_id, agent_id)

    def notification_language(request: Request) -> str:
        language = request.headers.get("Accept-Language", "en").split(",", 1)[0]
        user_id = request.session.get(_SESSION_KEY)
        if user_id:
            try:
                return service.language(user_id)
            except (PreferencesError, ServiceError, ValueError, OSError) as exc:
                log_event(logger, logging.WARNING, "web.language.resolve_failed", error_type=type(exc).__name__)
        return language

    def localized_error(request: Request, status: int, exc: Exception) -> JSONResponse:
        language = (
            request.headers.get("Accept-Language", "en").split(",", 1)[0]
            if isinstance(exc, UnknownUser) else notification_language(request)
        )
        return _error(status, exc, language)

    @app.exception_handler(UnknownUser)
    def _unknown_user(request: Request, exc: UnknownUser):
        return localized_error(request, 401, exc)

    @app.exception_handler(UnknownAgent)
    @app.exception_handler(UnknownInvitation)
    @app.exception_handler(UnknownChat)
    @app.exception_handler(UnknownQueueItem)
    @app.exception_handler(UnknownVoiceTranscription)
    @app.exception_handler(UnknownTask)
    @app.exception_handler(UnknownAutomation)
    @app.exception_handler(ApprovalNotFound)
    @app.exception_handler(UnknownApprovalRule)
    @app.exception_handler(UnknownDreamSession)
    @app.exception_handler(UnknownManagedUser)
    @app.exception_handler(NoAvatar)
    def _not_found(request: Request, exc: ServiceError):
        return localized_error(request, 404, exc)

    @app.exception_handler(StaleWatch)
    def _stale_watch(request: Request, exc: StaleWatch):
        return localized_error(request, 409, exc)

    @app.exception_handler(ApprovalForbidden)
    @app.exception_handler(NotAdministrator)
    def _approval_forbidden(request: Request, exc: ApprovalForbidden | NotAdministrator):
        return localized_error(request, 403, exc)

    @app.exception_handler(UploadTooLarge)
    def _upload_too_large(request: Request, exc: UploadTooLarge):
        return localized_error(request, 413, exc)

    @app.exception_handler(ImageTooLarge)
    def _image_too_large(request: Request, exc: ImageTooLarge):
        return localized_error(request, 413, exc)

    @app.exception_handler(UnsupportedImageType)
    def _unsupported_image(request: Request, exc: UnsupportedImageType):
        return localized_error(request, 415, exc)

    @app.exception_handler(InvalidImage)
    def _invalid_image(request: Request, exc: InvalidImage):
        return localized_error(request, 400, exc)

    @app.exception_handler(AvatarStorageError)
    def _avatar_storage(request: Request, exc: AvatarStorageError):
        log_event(logger, logging.ERROR, "web.profile_picture.failed", error_type=type(exc).__name__)
        return localized_error(request, 500, exc)

    @app.exception_handler(ValueError)
    def _bad_request(request: Request, exc: ValueError):
        return localized_error(request, 400, exc)

    @app.exception_handler(CatalogUnavailable)
    def _catalog_unavailable(request: Request, exc: CatalogUnavailable):
        log_event(logger, logging.WARNING, "web.models.catalog_unavailable", error_type=type(exc).__name__)
        return localized_error(request, 502, exc)

    @app.exception_handler(ModelProfilesError)
    @app.exception_handler(FavoritesError)
    @app.exception_handler(GitPinsError)
    @app.exception_handler(PreferencesError)
    @app.exception_handler(ChatMetadataError)
    def _preferences_error(
        request: Request, exc: FavoritesError | GitPinsError | ModelProfilesError | PreferencesError | ChatMetadataError,
    ):
        log_event(logger, logging.ERROR, "web.preferences.failed", error_type=type(exc).__name__)
        return localized_error(request, 500, exc)

    @app.exception_handler(ReplyRetryUnavailable)
    @app.exception_handler(AgentBusy)
    @app.exception_handler(AgentConflict)
    @app.exception_handler(McpNotConnected)
    @app.exception_handler(McpBusy)
    def _agent_conflict(request: Request, exc: AgentBusy | AgentConflict | McpNotConnected | McpBusy | ReplyRetryUnavailable):
        return localized_error(request, 409, exc)

    @app.exception_handler(MaxLevelConflict)
    def _max_level_conflict(request: Request, exc: MaxLevelConflict):
        response = localized_error(request, 409, exc)
        body = json.loads(response.body)
        body["agents"] = exc.agents  # the agents in the way: id, name, level
        return JSONResponse(body, status_code=409)

    @app.exception_handler(UnknownMcpServer)
    def _unknown_mcp_server(request: Request, exc: UnknownMcpServer):
        return localized_error(request, 404, exc)

    @app.exception_handler(McpError)
    def _mcp_error(request: Request, exc: McpError):
        log_event(logger, logging.WARNING, "web.mcp.failed", error_type=type(exc).__name__)
        return localized_error(request, 502, exc)

    @app.middleware("http")
    async def no_cache(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/static/") and request.query_params.get("v") == static_stamp(_STATIC):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"  # URL carries the current stamp
        elif not path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache"  # always revalidate the frontend
        return response

    file_grants = FileGrants()
    app.include_router(build_files_router(service, current_user, file_grants))

    # ------------------------------------------------------------------ session

    @app.post("/api/login")
    def login(body: LoginIn, request: Request):
        try:
            profile = service.authenticate(body.user_id.strip(), body.password)
        except UnknownUser as e:
            return localized_error(request, 401, e)
        request.session.clear()
        request.session[_SESSION_KEY] = profile["id"]
        request.session[_SESSION_RENEWED_KEY] = int(time.time())
        return profile

    @app.post("/api/logout")
    def logout(request: Request):
        file_grants.drop_session(request.session.get(FILES_SID_KEY, ""))
        request.session.clear()
        return {"ok": True}

    @app.get("/api/me")
    def me(user_id: str = Depends(current_user)):
        return service.login(user_id)

    @app.put("/api/me/avatar")
    async def put_user_avatar(request: Request, user_id: str = Depends(current_user)):
        check_content_type(request.headers.get("content-type"))
        data = await _read_upload(request)
        return await run_in_threadpool(service.set_user_avatar, user_id, data)

    @app.get("/api/me/avatar")
    def get_user_avatar(request: Request, user_id: str = Depends(current_user)):
        avatar, content = service.get_user_avatar(user_id)
        return _avatar_response(request, avatar, content)

    @app.delete("/api/me/avatar", status_code=204)
    def delete_user_avatar(user_id: str = Depends(current_user)):
        service.delete_user_avatar(user_id)

    @app.get("/api/version")
    def version():
        return version_info()  # public: version and build id only

    @app.get("/api/localization")
    def localization(language: Literal["en", "es"] = "en"):
        return messages(language)

    @app.get("/api/preferences")
    def get_preferences(user_id: str = Depends(current_user)):
        return service.get_preferences(user_id)

    @app.patch("/api/preferences")
    def update_preferences(body: PreferencesPatchIn, user_id: str = Depends(current_user)):
        return service.update_preferences(user_id, body)

    @app.get("/api/models")
    def list_models(q: str = "", zdr: bool | None = None, user_id: str = Depends(current_user)):
        return service.list_models(user_id, q, zdr=zdr)

    @app.get("/api/models/catalog")
    def model_catalog(
        q: str = "", zdr: bool | None = None, capability: Literal["chat", "stt", "router"] = "chat", provider: str | None = None,
        user_id: str = Depends(current_user),
    ):
        return service.model_catalog(user_id, q, zdr=zdr, capability=capability, provider=provider)

    @app.get("/api/providers/status")
    def provider_status(capability: Literal["chat", "stt", "router"] = "chat", user_id: str = Depends(current_user)):
        return service.provider_status(user_id, capability)

    @app.get("/api/speech-to-text/models")
    def list_speech_to_text_models(
        q: str = "", zdr: bool | None = None, user_id: str = Depends(current_user),
    ):
        return service.list_transcription_models(user_id, q, zdr=zdr)

    @app.get("/api/model-profiles")
    def get_model_profiles(user_id: str = Depends(current_user)):
        return service.get_model_profiles(user_id)

    @app.put("/api/model-profiles")
    def put_model_profiles(body: ModelProfiles, user_id: str = Depends(current_user)):
        return service.save_model_profiles(user_id, body)

    @app.patch("/api/model-profiles/active")
    def patch_model_profile(body: ActiveModelProfile, user_id: str = Depends(current_user)):
        return service.activate_model_profile(user_id, body.active)

    @app.get("/api/models/favorites")
    def list_favorites(user_id: str = Depends(current_user)):
        return service.list_favorite_models(user_id)

    @app.post("/api/models/favorites")
    def add_favorite(body: ModelIn, user_id: str = Depends(current_user)):
        return service.add_favorite_model(user_id, body.model_id, zdr=body.zdr)

    @app.delete("/api/models/favorites/{model_id:path}")
    def remove_favorite(model_id: str, user_id: str = Depends(current_user)):
        return service.remove_favorite_model(user_id, model_id)

    # ------------------------------------------------------------------ chats

    @app.get("/api/agents")
    def list_agent_configs(user_id: str = Depends(current_user)):
        return service.list_agent_configs(user_id)

    @app.get("/api/task-complexity-models")
    def task_complexity_models(agent_id: str = "", user_id: str = Depends(current_user)):
        owner = service.agent_owner(user_id, agent_id) if agent_id else user_id
        return service.task_complexity_models(owner, agent_id)

    @app.get("/api/agents/defaults")
    def get_agent_defaults(user_id: str = Depends(current_user)):
        return service.agent_defaults(user_id)

    @app.get("/api/levels")
    def get_levels(user_id: str = Depends(current_user)):
        return service.levels(user_id)

    @app.get("/api/tool-groups")
    def list_tool_groups(user_id: str = Depends(current_user)):
        return service.list_tool_groups(user_id)

    @app.get("/api/mcp")
    def list_mcp_servers(user_id: str = Depends(current_user)):
        return service.list_mcp_servers(user_id)

    @app.get("/api/mcp/{server_id}/tools")
    def list_mcp_tools(server_id: str, user_id: str = Depends(current_user)):
        return service.list_mcp_tools(user_id, server_id)

    @app.post("/api/mcp/{server_id}/connect")
    def connect_mcp(server_id: str, user_id: str = Depends(current_user)):
        return service.connect_mcp(user_id, server_id)

    @app.post("/api/mcp/{server_id}/refresh")
    def refresh_mcp(server_id: str, user_id: str = Depends(current_user)):
        return service.refresh_mcp(user_id, server_id)

    @app.put("/api/mcp/{server_id}/token")
    def set_mcp_token(server_id: str, body: McpTokenIn, user_id: str = Depends(current_user)):
        return service.set_mcp_token(user_id, server_id, body.token)

    @app.delete("/api/mcp/{server_id}/connection")
    def disconnect_mcp(server_id: str, user_id: str = Depends(current_user)):
        return service.disconnect_mcp(user_id, server_id)

    @app.post("/api/agents", status_code=201)
    def create_agent(body: AgentConfig, user_id: str = Depends(current_user)):
        return service.create_agent(user_id, body)

    @app.post("/api/agents/{agent_id}/invitations", status_code=201)
    def invite_to_agent(agent_id: str, body: InviteIn, user_id: str = Depends(current_user)):
        record = service.invite(user_id, agent_id, body.user_id)
        return {"id": record["id"], "agent_id": agent_id, "invitee": record["invitee"], "status": record["status"],
                "created": record["created"]}

    @app.get("/api/invitations")
    def list_invitations(user_id: str = Depends(current_user)):
        return service.list_invitations(user_id)

    @app.post("/api/invitations/{invitation_id}/accept")
    def accept_invitation(invitation_id: str, user_id: str = Depends(current_user)):
        return service.accept(user_id, invitation_id)

    @app.post("/api/invitations/{invitation_id}/decline", status_code=204)
    def decline_invitation(invitation_id: str, user_id: str = Depends(current_user)):
        service.decline(user_id, invitation_id)

    @app.post("/api/invitations/{invitation_id}/revoke", status_code=204)
    def revoke_invitation(invitation_id: str, user_id: str = Depends(current_user)):
        service.revoke(user_id, invitation_id)

    @app.post("/api/agents/{agent_id}/leave")
    def leave_agent(agent_id: str, user_id: str = Depends(current_user)):
        return {"space_id": service.leave_shared(user_id, agent_id)}

    @app.post("/api/agents/{agent_id}/unshare")
    def unshare_agent(agent_id: str, user_id: str = Depends(current_user), owner: str = Depends(agent_owner)):
        return {"agents": service.unshare_agent(user_id, owner, agent_id)}

    @app.get("/api/agents/{agent_id}")
    def get_agent(agent_id: str, owner: str = Depends(agent_owner)):
        return service.get_agent(owner, agent_id)

    @app.put("/api/agents/{agent_id}")
    def update_agent(agent_id: str, body: AgentConfig, owner: str = Depends(agent_owner)):
        return service.update_agent(owner, agent_id, body)

    @app.delete("/api/agents/{agent_id}", status_code=204)
    def delete_agent(agent_id: str, owner: str = Depends(agent_owner)):
        service.delete_agent(owner, agent_id)

    @app.put("/api/agents/{agent_id}/avatar")
    async def put_agent_avatar(agent_id: str, request: Request, user_id: str = Depends(current_user), owner: str = Depends(agent_owner)):
        service.check_agent_owned(owner, agent_id)  # another user's agent is a 404 before anything is read
        check_content_type(request.headers.get("content-type"))
        data = await _read_upload(request)
        return await run_in_threadpool(service.set_agent_avatar, owner, agent_id, data)

    @app.get("/api/agents/{agent_id}/avatar")
    def get_agent_avatar(agent_id: str, request: Request, owner: str = Depends(agent_owner)):
        avatar, content = service.get_agent_avatar(owner, agent_id)
        return _avatar_response(request, avatar, content)

    @app.delete("/api/agents/{agent_id}/avatar", status_code=204)
    def delete_agent_avatar(agent_id: str, owner: str = Depends(agent_owner)):
        service.delete_agent_avatar(owner, agent_id)

    @app.get("/api/chats")
    def list_all_chats(
        response: Response, keep: Optional[str] = None, include_hidden: bool = False,
        limit: Optional[int] = Query(None, ge=1), page: Optional[str] = Query(None, max_length=64),
        user_id: str = Depends(current_user),
    ):
        # Always a plain list. With `limit` it holds the newest chats plus those needing attention; the header has the total.
        chats, total = service.list_all_chats_page(user_id, keep, include_hidden, limit, page)
        response.headers["X-Total-Chats"] = str(total)
        # the footer's dream indicator rides on this poll as a short digest; the page fetches /api/dreams only when it changes
        # (a header with a row per agent could pass a proxy's header limit)
        response.headers["X-Dreams-Rev"] = _dreams_revision(service.running_dreams(user_id, count_pending=False))
        return chats

    @app.get("/api/dreams")
    def dreams_overview(user_id: str = Depends(current_user)):
        """Running dream sessions and what is left until the next automatic one, per agent (the footer indicator)."""
        return service.running_dreams(user_id)

    @app.get("/api/agents/{agent_id}/chats")
    def list_chats(
        agent_id: str, keep: Optional[str] = None, include_hidden: bool = False, page: Optional[str] = Query(None, max_length=64),
        owner: str = Depends(agent_owner),
    ):
        return service.list_chats(owner, agent_id, keep, include_hidden, page)

    @app.post("/api/agents/{agent_id}/chats", status_code=201)
    def create_chat(
        agent_id: str, body: Optional[ChatCreateIn] = None, disposable: Optional[bool] = None,
        owner: str = Depends(agent_owner),
    ):
        # optional JSON body or query flag; no body keeps creating a normal chat
        wanted = disposable if disposable is not None else (body.disposable if body is not None else False)
        page = body.page if body is not None else None
        return service.create_chat(owner, agent_id, disposable=wanted, page=page)

    @app.post("/api/agents/{agent_id}/chats/{chat_id}/disposable")
    def set_chat_disposable(
        agent_id: str, chat_id: str, body: ChatDisposableIn, owner: str = Depends(agent_owner),
    ):
        return service.set_chat_disposable(owner, agent_id, chat_id, body.disposable)

    @app.post("/api/agents/{agent_id}/chats/{chat_id}/hidden")
    def set_chat_hidden(
        agent_id: str, chat_id: str, body: ChatHiddenIn, owner: str = Depends(agent_owner),
    ):
        return service.set_chat_hidden(owner, agent_id, chat_id, body.hidden)

    @app.get("/api/agents/{agent_id}/chats/{chat_id}")
    def get_chat(
        response: Response, agent_id: str, chat_id: str, limit: Optional[int] = Query(None, ge=1),
        before: Optional[int] = Query(None, ge=0), owner: str = Depends(agent_owner), user_id: str = Depends(current_user),
    ):
        started = time.perf_counter()
        chat = service.get_chat(owner, agent_id, chat_id, limit=limit, before=before, requester=user_id)
        # the time spent in the chat service, for the browser's switch timings
        response.headers["Server-Timing"] = f"chat;dur={(time.perf_counter() - started) * 1000:.1f}"
        return chat

    @app.get("/api/agents/{agent_id}/chats/{chat_id}/media/{ref}")
    def get_chat_media(agent_id: str, chat_id: str, ref: str, owner: str = Depends(agent_owner)):
        """One file a turn of the chat carries (`media` entry with a `ref`); only names of this chat's own folder."""
        path, content_type = service.chat_media(owner, agent_id, chat_id, ref)
        return FileResponse(path, media_type=content_type, headers={
            "Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff",
            **({"Content-Disposition": "attachment"} if content_type == "application/octet-stream" else {}),
        })

    @app.get("/api/agents/{agent_id}/chats/{chat_id}/models")
    def get_chat_models(agent_id: str, chat_id: str, owner: str = Depends(agent_owner)):
        return service.get_chat_models(owner, agent_id, chat_id)

    @app.put("/api/agents/{agent_id}/chats/{chat_id}/model")
    def set_chat_model(
        agent_id: str, chat_id: str, body: ChatModelIn, owner: str = Depends(agent_owner),
    ):
        return service.set_chat_model(owner, agent_id, chat_id, body.model_id, zdr=body.zdr)

    @app.put("/api/agents/{agent_id}/chats/{chat_id}/reasoning-effort")
    def set_chat_reasoning_effort(
        agent_id: str, chat_id: str, body: ChatReasoningEffortIn, owner: str = Depends(agent_owner),
    ):
        return service.set_chat_reasoning_effort(owner, agent_id, chat_id, body.effort)

    @app.put("/api/agents/{agent_id}/chats/{chat_id}/approval-mode")
    def set_chat_approval_mode(
        agent_id: str, chat_id: str, body: ChatApprovalModeIn, owner: str = Depends(agent_owner),
    ):
        return service.set_chat_approval_mode(owner, agent_id, chat_id, body.mode)

    @app.put("/api/agents/{agent_id}/chats/{chat_id}/compaction")
    def set_chat_compaction(
        agent_id: str, chat_id: str, body: ChatCompactionIn, owner: str = Depends(agent_owner),
    ):
        return service.set_chat_compaction_auto(owner, agent_id, chat_id, body.auto)

    @app.put("/api/agents/{agent_id}/chats/{chat_id}/title")
    def rename_chat(
        agent_id: str, chat_id: str, body: ChatTitleIn, owner: str = Depends(agent_owner),
    ):
        return service.rename_chat(owner, agent_id, chat_id, body.title)

    @app.delete("/api/agents/{agent_id}/chats/{chat_id}", status_code=204)
    def delete_chat(agent_id: str, chat_id: str, owner: str = Depends(agent_owner)):
        service.delete_chat(owner, agent_id, chat_id)

    # ------------------------------------------------------------------ dream mode and own files

    @app.get("/api/agents/{agent_id}/dream/settings")
    def get_dream_settings(agent_id: str, owner: str = Depends(agent_owner)):
        return service.get_dream_settings(owner, agent_id)

    @app.put("/api/agents/{agent_id}/dream/settings")
    def update_dream_settings(agent_id: str, body: DreamSettingsIn, owner: str = Depends(agent_owner)):
        return service.update_dream_settings(owner, agent_id, body.dream)

    # ------------------------------------------------------------------ vector index

    @app.get("/api/agents/{agent_id}/index")
    def index_status(agent_id: str, owner: str = Depends(agent_owner)):
        return service.index_status(owner, agent_id)

    @app.post("/api/agents/{agent_id}/index/reindex", status_code=202)
    def reindex(agent_id: str, body: Optional[ReindexIn] = None, owner: str = Depends(agent_owner)):
        return service.reindex(owner, agent_id, full=bool(body and body.full))

    @app.get("/api/agents/{agent_id}/dream/status")
    def dream_status(agent_id: str, owner: str = Depends(agent_owner)):
        return service.dream_status(owner, agent_id)

    @app.post("/api/agents/{agent_id}/dream/schedule-preview")
    def preview_dream_schedule(agent_id: str, body: DreamSettingsIn, owner: str = Depends(agent_owner)):
        return service.preview_dream_schedule(owner, agent_id, body.dream)

    @app.post("/api/agents/{agent_id}/dream/start", status_code=202)
    def start_dream(agent_id: str, owner: str = Depends(agent_owner)):
        return service.start_dream(owner, agent_id)

    @app.post("/api/agents/{agent_id}/dream/cancel", status_code=202)
    def cancel_dream(agent_id: str, owner: str = Depends(agent_owner)):
        return service.cancel_dream(owner, agent_id)

    @app.get("/api/agents/{agent_id}/dream/sessions")
    def list_dream_sessions(agent_id: str, owner: str = Depends(agent_owner)):
        return service.list_dream_sessions(owner, agent_id)

    @app.get("/api/agents/{agent_id}/dream/sessions/{session_id}")
    def get_dream_session(agent_id: str, session_id: str, owner: str = Depends(agent_owner)):
        return service.get_dream_session(owner, agent_id, session_id)

    @app.get("/api/agents/{agent_id}/soul")
    def get_soul(agent_id: str, owner: str = Depends(agent_owner)):
        return service.get_soul(owner, agent_id)

    @app.put("/api/agents/{agent_id}/soul")
    def update_soul(agent_id: str, body: TextIn, owner: str = Depends(agent_owner)):
        return service.update_soul(owner, agent_id, body.content)

    @app.get("/api/agents/{agent_id}/soul/history")
    def soul_history(agent_id: str, owner: str = Depends(agent_owner)):
        return service.soul_history(owner, agent_id)

    @app.get("/api/agents/{agent_id}/soul/history/{version}")
    def get_soul_version(agent_id: str, version: str, owner: str = Depends(agent_owner)):
        return service.get_soul_version(owner, agent_id, version)

    @app.post("/api/agents/{agent_id}/soul/history/{version}/restore")
    def restore_soul(agent_id: str, version: str, owner: str = Depends(agent_owner)):
        return service.restore_soul(owner, agent_id, version)

    @app.get("/api/agents/{agent_id}/memories/{target}")
    def get_memory(agent_id: str, target: MemoryTarget, owner: str = Depends(agent_owner)):
        return service.get_memory(owner, agent_id, target)

    @app.put("/api/agents/{agent_id}/memories/{target}")
    def update_memory(agent_id: str, target: MemoryTarget, body: TextIn, owner: str = Depends(agent_owner)):
        return service.update_memory(owner, agent_id, target, body.content)

    @app.post("/api/agents/{agent_id}/chats/{chat_id}/messages")
    def send_message(
        agent_id: str, chat_id: str, body: MessageIn, user_id: str = Depends(current_user), owner: str = Depends(agent_owner),
    ):
        language = service.language(user_id)
        command_reply = (
            None if body.attachments or body.edit_index is not None
            else service.dream_command(owner, agent_id, body.content)
        )
        if command_reply is None and not body.attachments and body.edit_index is None:
            compaction = service.compact_start(owner, agent_id, chat_id, body.content)
            if compaction is not None:
                return StreamingResponse(
                    _compaction_stream(compaction, language),
                    media_type="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
                )
        if command_reply is None and not body.attachments and body.edit_index is None:
            command_reply = service.usage_command(user_id, body.content)
        if command_reply is not None:
            # commands are answered by RECALL itself: not sent to the model, not stored in the chat
            generation_id = uuid4().hex
            return StreamingResponse(
                iter([_sse("text", command_reply, generation_id), _sse("done", "", generation_id)]),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )
        attachments = [attachment.model_dump() for attachment in body.attachments]
        author = {"author": user_id} if owner != user_id else {}  # a shared agent: who is speaking
        replaced = None
        try:
            events = service.send(
                owner, agent_id, chat_id, body.content, stream=True,
                attachments=attachments, rewind_to=body.edit_index, channel="web",
                recordings=body.recordings if body.edit_index is not None else None,
                transcripts_in_text=body.transcripts_in_text and body.edit_index is not None,
                drop_attachments=[d.model_dump() for d in body.drop_attachments] if body.edit_index is not None else None,
                retry_errors=True, **author,
            )
        except UnknownChat:
            if body.edit_index is not None or not _GENERATED_CHAT_ID.match(chat_id):
                raise  # an edit needs its chat; an id RECALL never generates is a plain 404, not a chat to replace
            # an empty chat can be pruned before its first message (another tab, the phone, a listing):
            # answer in a fresh one and tell the page which chat it is now
            log_event(logger, logging.WARNING, "web.chat.missing_new_chat", user_id=owner)
            replaced, events = service.send_in_new_chat(
                owner, agent_id, body.content, stream=True, attachments=attachments, channel="web", retry_errors=True, **author,
            )
            chat_id = replaced["id"]

        stream = _event_stream(
            events, language, owner, agent_id, chat_id,
            lambda: service.reply_outcome(owner, agent_id, chat_id, limit=REPLY_OUTCOME_LIMIT), requester=user_id,
        )
        if replaced is not None:
            stream = _chat_replaced_stream(replaced, stream)
        return StreamingResponse(
            stream, media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/agents/{agent_id}/chats/{chat_id}/uploads", status_code=201)
    async def upload_data_file(
        agent_id: str, chat_id: str, request: Request, name: str = Query(min_length=1, max_length=255),
        owner: str = Depends(agent_owner),
    ):
        """Store a data file streamed in the body; the reply is the reference a message then carries."""
        if (request.headers.get("content-type") or "").split(";", 1)[0].strip().lower() != "application/octet-stream":
            raise InputError("Send the file as application/octet-stream.", code="upload_content_type")
        writer = await run_in_threadpool(service.open_data_upload, owner, agent_id, chat_id, name)
        try:
            limit = writer.limit
            declared = request.headers.get("content-length", "")
            if declared.isdigit() and limit is not None and int(declared) > limit:
                raise UploadTooLarge("The file is larger than {limit} MiB.", limit=limit // (1024 * 1024))
            async for chunk in request.stream():
                await run_in_threadpool(writer.write, chunk)
            path = await run_in_threadpool(writer.commit)
        finally:
            writer.close()
        return {"upload": f"{chat_id}/{path.name}", "name": name, "size": writer.size}

    @app.post("/api/agents/{agent_id}/voice/transcriptions", status_code=202)
    async def voice_transcription_start(
        agent_id: str, request: Request, format: str = Query(min_length=1, max_length=16, pattern=r"^[a-z0-9]+$"),
        user_id: str = Depends(current_user), owner: str = Depends(agent_owner),
    ):
        """Start speech-to-text of a recording sent as the raw body; the reply is `{id, status, text}` at once."""
        if (request.headers.get("content-type") or "").split(";", 1)[0].strip().lower() != "application/octet-stream":
            raise InputError("Send the file as application/octet-stream.", code="upload_content_type")
        limit = VOICE_TRANSCRIPTION_MAX_BYTES
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            raise UploadTooLarge("The file is larger than {limit} MiB.", limit=limit // (1024 * 1024))
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > limit:
                raise UploadTooLarge("The file is larger than {limit} MiB.", limit=limit // (1024 * 1024))
        return await run_in_threadpool(service.voice_transcription_start, owner, user_id, agent_id, bytes(data), format)

    @app.get("/api/agents/{agent_id}/voice/transcriptions/{transcription_id}")
    def voice_transcription_status(
        agent_id: str, transcription_id: str, user_id: str = Depends(current_user), owner: str = Depends(agent_owner),
    ):
        return service.voice_transcription_status(owner, user_id, agent_id, transcription_id)

    @app.delete("/api/agents/{agent_id}/voice/transcriptions/{transcription_id}", status_code=204)
    def voice_transcription_discard(
        agent_id: str, transcription_id: str, user_id: str = Depends(current_user), owner: str = Depends(agent_owner),
    ):
        service.voice_transcription_discard(owner, user_id, agent_id, transcription_id)

    @app.post("/api/agents/{agent_id}/chats/{chat_id}/stop", status_code=202)
    def stop_chat(agent_id: str, chat_id: str, owner: str = Depends(agent_owner)):
        return service.stop_chat(owner, agent_id, chat_id)

    @app.post("/api/agents/{agent_id}/chats/{chat_id}/queue", status_code=202)
    def queue_add(
        agent_id: str, chat_id: str, body: QueueIn, user_id: str = Depends(current_user), owner: str = Depends(agent_owner),
    ):
        return service.queue_add(
            owner, agent_id, chat_id, body.content, [attachment.model_dump() for attachment in body.attachments],
            author=user_id if owner != user_id else None,
        )

    @app.get("/api/agents/{agent_id}/chats/{chat_id}/queue")
    def queue_list(agent_id: str, chat_id: str, owner: str = Depends(agent_owner)):
        return service.queue_list(owner, agent_id, chat_id)

    @app.delete("/api/agents/{agent_id}/chats/{chat_id}/queue/{item_id}")
    def queue_remove(agent_id: str, chat_id: str, item_id: str, owner: str = Depends(agent_owner)):
        return service.queue_remove(owner, agent_id, chat_id, item_id)

    @app.put("/api/agents/{agent_id}/chats/{chat_id}/queue/{item_id}")
    def queue_update(agent_id: str, chat_id: str, item_id: str, body: QueueEditIn, owner: str = Depends(agent_owner)):
        return service.queue_update(owner, agent_id, chat_id, item_id, body.content)

    @app.post("/api/agents/{agent_id}/chats/{chat_id}/queue/hold")
    def queue_hold(agent_id: str, chat_id: str, body: QueueHoldIn, owner: str = Depends(agent_owner)):
        return service.queue_hold(owner, agent_id, chat_id, body.hold)

    @app.post("/api/agents/{agent_id}/chats/{chat_id}/queue/send")
    def queue_send_now(
        agent_id: str, chat_id: str, user_id: str = Depends(current_user), owner: str = Depends(agent_owner),
    ):
        language = service.language(user_id)
        events = service.queue_send_now(owner, agent_id, chat_id)
        return StreamingResponse(
            _event_stream(events, language, owner, agent_id, chat_id), media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/agents/{agent_id}/chats/{chat_id}/errors/dismiss")
    def dismiss_chat_errors(agent_id: str, chat_id: str, body: dict, owner: str = Depends(agent_owner)):
        ids = body.get("ids")
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise HTTPException(400, "ids must be a list of error ids")
        return service.dismiss_chat_errors(owner, agent_id, chat_id, ids)

    @app.post("/api/agents/{agent_id}/chats/{chat_id}/read")
    def mark_chat_read(agent_id: str, chat_id: str, owner: str = Depends(agent_owner)):
        return service.mark_chat_read(owner, agent_id, chat_id)

    @app.get("/api/openrouter/key")
    def openrouter_key_status(user_id: str = Depends(current_user)):
        return service.openrouter_key_status(user_id)

    @app.put("/api/openrouter/key")
    def openrouter_key_save(body: OpenRouterKeyIn, user_id: str = Depends(current_user)):
        return service.openrouter_key_save(user_id, body.key)

    @app.delete("/api/openrouter/key")
    def openrouter_key_remove(user_id: str = Depends(current_user)):
        return service.openrouter_key_remove(user_id)

    @app.get("/api/claude/login")
    def claude_login_status(user_id: str = Depends(current_user)):
        return service.claude_login_status(user_id)

    @app.post("/api/claude/login/start")
    def claude_login_start(user_id: str = Depends(current_user)):
        return service.claude_login_start(user_id)

    @app.post("/api/claude/login/code")
    def claude_login_code(body: ClaudeLoginCode, user_id: str = Depends(current_user)):
        return service.claude_login_code(user_id, body.code)

    @app.delete("/api/claude/login/start")
    def claude_login_cancel(user_id: str = Depends(current_user)):
        return service.claude_login_cancel(user_id)

    @app.get("/api/chatgpt/login")
    def chatgpt_login_status(user_id: str = Depends(current_user)):
        return service.chatgpt_login_status(user_id)

    @app.post("/api/chatgpt/login/start")
    def chatgpt_login_start(user_id: str = Depends(current_user)):
        return service.chatgpt_login_start(user_id)

    @app.post("/api/chatgpt/login/poll")
    def chatgpt_login_poll(user_id: str = Depends(current_user)):
        return service.chatgpt_login_poll(user_id)

    @app.delete("/api/chatgpt/login/start")
    def chatgpt_login_cancel(user_id: str = Depends(current_user)):
        return service.chatgpt_login_cancel(user_id)

    @app.delete("/api/chatgpt/login")
    def chatgpt_sign_out(user_id: str = Depends(current_user)):
        return service.chatgpt_sign_out(user_id)

    @app.get("/api/claude/usage")
    def claude_usage(user_id: str = Depends(current_user)):
        return service.claude_usage(user_id)

    @app.get("/api/openrouter/usage")
    def openrouter_usage(user_id: str = Depends(current_user)):
        return service.openrouter_usage(user_id)

    @app.get("/api/chatgpt/usage")
    def chatgpt_usage(user_id: str = Depends(current_user)):
        return service.chatgpt_usage(user_id)

    @app.post("/api/agents/{agent_id}/chats/{chat_id}/errors/{error_id}/retry")
    def retry_reply(
        agent_id: str, chat_id: str, error_id: str, user_id: str = Depends(current_user), owner: str = Depends(agent_owner),
    ):
        events = service.retry_reply(owner, agent_id, chat_id, error_id, requester=user_id, retry_errors=True)
        return StreamingResponse(
            _event_stream(
                events, service.language(user_id), owner, agent_id, chat_id,
                lambda: service.reply_outcome(owner, agent_id, chat_id, limit=REPLY_OUTCOME_LIMIT), requester=user_id,
            ),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/agents/{agent_id}/chats/{chat_id}/stream")
    def follow_reply(agent_id: str, chat_id: str, user_id: str = Depends(current_user), owner: str = Depends(agent_owner)):
        language = service.language(user_id)
        events = service.follow(owner, agent_id, chat_id, retry_errors=True)
        if events is None:
            return Response(status_code=204)  # no reply is running: the saved chat is complete
        return StreamingResponse(
            _event_stream(events, language, owner, agent_id, chat_id, requester=user_id), media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/agents/{agent_id}/chats/{chat_id}/events")
    def chat_changes(agent_id: str, chat_id: str, owner: str = Depends(agent_owner)):
        queue, unsubscribe = service.watch(owner, agent_id, chat_id)
        return StreamingResponse(
            _changes_stream(queue, unsubscribe), media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/events")
    async def user_events(request: Request, chats: bool = False, user_id: str = Depends(current_user)):
        stream = service.user_changes.subscribe(user_id, watch_chats=chats)
        return StreamingResponse(
            _user_events_stream(stream, lambda: service.user_changes.unsubscribe(user_id, stream), request),
            media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/events/chats", status_code=204)
    def watch_chats(body: ChatWatchIn, user_id: str = Depends(current_user)):
        slots = {item.slot: (item.agent_id, item.chat_id) for item in body.slots}
        if len(slots) != len(body.slots):
            raise ValueError("duplicate chat slot")
        service.watch_chats(user_id, body.handle, body.generation, slots)
        return Response(status_code=204)

    @app.get("/api/agents/{agent_id}/chats/{chat_id}/processes")
    def list_processes(agent_id: str, chat_id: str, owner: str = Depends(agent_owner)):
        return {"processes": service.list_processes(owner, agent_id, chat_id)}

    @app.post("/api/agents/{agent_id}/chats/{chat_id}/processes/{process_id}/stop", status_code=202)
    def stop_process(agent_id: str, chat_id: str, process_id: str, owner: str = Depends(agent_owner)):
        service.stop_process(owner, agent_id, chat_id, process_id)
        return {"stopped": process_id}

    @app.get("/api/agents/{agent_id}/chats/{chat_id}/approvals")
    def list_approvals(agent_id: str, chat_id: str, owner: str = Depends(agent_owner)):
        return service.list_approvals(owner, agent_id, chat_id)

    @app.post("/api/agents/{agent_id}/chats/{chat_id}/approvals/{approval_id}")
    def resolve_approval(
        agent_id: str, chat_id: str, approval_id: str, body: ApprovalIn,
        user_id: str = Depends(current_user), owner: str = Depends(agent_owner),
    ):
        return service.resolve_approval(owner, agent_id, chat_id, approval_id, body.decision, body.scope, person_id=user_id)

    @app.get("/api/agents/{agent_id}/approval-rules")
    def list_approval_rules(agent_id: str, owner: str = Depends(agent_owner)):
        return service.list_approval_rules(owner, agent_id)

    @app.get("/api/agents/{agent_id}/approval-rules/effective")
    def effective_approval_rules(agent_id: str, owner: str = Depends(agent_owner)):
        return service.effective_approval_rules(owner, agent_id)

    @app.delete("/api/agents/{agent_id}/approval-rules")
    def clear_approval_rules(agent_id: str, owner: str = Depends(agent_owner)):
        return service.clear_approval_rules(owner, agent_id)

    @app.post("/api/agents/{agent_id}/approval-rules/reset")
    def reset_approval_rules(agent_id: str, owner: str = Depends(agent_owner)):
        return service.clear_approval_rules(owner, agent_id)

    @app.delete("/api/agents/{agent_id}/approval-rules/{index}")
    def remove_approval_rule(agent_id: str, index: int, owner: str = Depends(agent_owner)):
        return service.remove_approval_rule(owner, agent_id, index)

    # ------------------------------------------------------------------ administration (max_level admin only)

    @app.get("/api/admin/users")
    def admin_list_users(user_id: str = Depends(current_user)):
        return service.list_users(user_id)

    @app.get("/api/admin/dashboard/network/compare")
    def admin_network_compare(a_start: str, a_end: str, b_start: str, b_end: str, request: Request, user_id: str = Depends(current_user)):
        return _etag_response(request, service.admin_network_compare(user_id, a_start, a_end, b_start, b_end))

    @app.get("/api/admin/dashboard/{section}")
    def admin_dashboard(
        section: str, request: Request, user: str = "", range: str = "30d", theme: str = "", start: str = "", end: str = "",
        a_start: str = "", a_end: str = "", b_start: str = "", b_end: str = "", overlay: bool = False, variant: str = "provider",
        user_id: str = Depends(current_user),
    ):
        body = service.admin_dashboard(user_id, section, user=user or None, range_key=range, theme=theme, start=start, end=end,
                                       a_start=a_start, a_end=a_end, b_start=b_start, b_end=b_end, overlay=overlay, variant=variant)
        # the filters carry the request instant; the data is cut to the minute, so the tag ignores them
        return _etag_response(request, body, ignore=("filters",))

    @app.get("/api/admin/platform-models")
    def admin_platform_models(user_id: str = Depends(current_user)):
        return service.platform_models(user_id)

    @app.put("/api/admin/platform-models")
    def admin_set_platform_models(body: PlatformModelsIn, user_id: str = Depends(current_user)):
        return service.set_platform_models(user_id, body.overrides)

    @app.put("/api/admin/users/{target_id}/max-level")
    def admin_set_max_level(target_id: str, body: MaxLevelIn, user_id: str = Depends(current_user)):
        return service.set_user_max_level(user_id, target_id, body.max_level)

    @app.post("/api/admin/users", status_code=201)
    def admin_create_user(body: UserCreateIn, user_id: str = Depends(current_user)):
        level = body.max_level.label if body.max_level is not None else None
        return service.create_user(
            user_id, body.id, name=body.name, language=body.language, max_level=level, password=body.password,
        )

    @app.delete("/api/admin/users/{target_id}")
    def admin_delete_user(target_id: str, body: UserDeleteIn, user_id: str = Depends(current_user)):
        return service.delete_user(user_id, target_id, confirm=body.confirm)

    @app.put("/api/admin/users/{target_id}/provider-key")
    def admin_set_user_key(target_id: str, body: UserKeyIn, user_id: str = Depends(current_user)):
        return service.admin_set_user_key(user_id, target_id, body.key)

    @app.get("/api/admin/users/{target_id}/models")
    def admin_user_models(target_id: str, q: str = "", user_id: str = Depends(current_user)):
        return service.admin_list_models(user_id, target_id, q)

    @app.get("/api/admin/agent-templates")
    def admin_agent_templates(user_id: str = Depends(current_user)):
        return service.admin_agent_templates(user_id)

    @app.post("/api/admin/users/{target_id}/agents", status_code=201)
    def admin_create_user_agent(target_id: str, body: UserAgentIn, user_id: str = Depends(current_user)):
        return service.admin_create_agent(user_id, target_id, body.id, template=body.template, name=body.name, model=body.model)

    @app.post("/api/admin/users/{target_id}/claude/login/start")
    def admin_claude_login_start(target_id: str, user_id: str = Depends(current_user)):
        return service.admin_claude_login_start(user_id, target_id)

    @app.post("/api/admin/users/{target_id}/claude/login/code")
    def admin_claude_login_code(target_id: str, body: ClaudeLoginCode, user_id: str = Depends(current_user)):
        return service.admin_claude_login_code(user_id, target_id, body.code)

    @app.delete("/api/admin/users/{target_id}/claude/login/start")
    def admin_claude_login_cancel(target_id: str, user_id: str = Depends(current_user)):
        return service.admin_claude_login_cancel(user_id, target_id)

    # ------------------------------------------------------------------ subagent tasks

    @app.get("/api/automations")
    def list_automations(user_id: str = Depends(current_user)):
        return service.list_automations(user_id)

    @app.get("/api/automations/events")
    def automation_events(since: str = "", user_id: str = Depends(current_user)):
        return service.automation_events(user_id, since)

    @app.post("/api/automations", status_code=201)
    def create_automation(body: AutomationIn, user_id: str = Depends(current_user)):
        return service.create_automation(user_id, body.agent_id, body.instruction, body.trigger.stored(), body.title, body.remember)

    @app.patch("/api/automations/{automation_id}")
    def edit_automation(automation_id: str, body: AutomationEditIn, user_id: str = Depends(current_user)):
        trigger = body.trigger.stored() if body.trigger is not None else None
        return service.edit_automation(user_id, automation_id, instruction=body.instruction, title=body.title, trigger=trigger, remember=body.remember)

    @app.post("/api/automations/{automation_id}/pause")
    def pause_automation(automation_id: str, user_id: str = Depends(current_user)):
        return service.set_automation_enabled(user_id, automation_id, False)

    @app.post("/api/automations/{automation_id}/resume")
    def resume_automation(automation_id: str, user_id: str = Depends(current_user)):
        return service.set_automation_enabled(user_id, automation_id, True)

    @app.delete("/api/automations/{automation_id}", status_code=204)
    def delete_automation(automation_id: str, user_id: str = Depends(current_user)):
        service.delete_automation(user_id, automation_id)

    @app.get("/api/tasks")
    def list_tasks(
        agent: Optional[str] = None, chat: Optional[str] = None, status: str = "",
        limit: int = Query(0, ge=0), user_id: str = Depends(current_user),
    ):
        return service.list_tasks(user_id, agent, chat, status, limit)

    @app.get("/api/tasks/{task_id}")
    def get_task(task_id: str, user_id: str = Depends(current_user)):
        return service.get_task(user_id, task_id)

    @app.get("/api/tasks/{task_id}/git")
    def get_task_git(task_id: str, request: Request, refresh: bool = False, user_id: str = Depends(current_user)):
        """The task with the Git projects of its observed folders resolved now (the list and detail only carry a hint that folders were observed, no cached metadata)."""
        from src.web.files_api import load_panel, session_id

        def panel_for(agent: str, owner: str):
            return load_panel(service, agent, owner, file_grants, session_id(request))

        from src.service.files import FileError

        try:
            return service.resolve_task_git(user_id, task_id, panel_for, refresh=refresh)
        except FileError as exc:  # a failed or timed-out read: nothing was cached, the card offers a retry
            return JSONResponse(exc.body, status_code=exc.status)

    @app.post("/api/tasks/{task_id}/steer")
    def steer_task(task_id: str, body: TaskSteerIn, user_id: str = Depends(current_user)):
        return service.steer_task(user_id, task_id, body.text)

    @app.post("/api/tasks/{task_id}/stop")
    def stop_task(task_id: str, user_id: str = Depends(current_user)):
        return service.stop_task(user_id, task_id)

    @app.get("/api/tasks/{task_id}/chat")
    def get_task_chat(task_id: str, user_id: str = Depends(current_user)):
        return service.get_task_chat(user_id, task_id)

    @app.get("/api/tasks/{task_id}/stream")
    def follow_task_reply(task_id: str, user_id: str = Depends(current_user)):
        """Read-only live view of a running task's worker reply: the chat stream's frames, ended when the reply ends.

        Nothing running: only `done`. A task executed by another process: an `unavailable` frame, then `done`.
        """
        language = service.language(user_id)
        events, reason = service.follow_task(user_id, task_id)
        headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
        if events is None:
            frames = [_sse("unavailable", "live view only in the process running the task")] if reason else []
            return StreamingResponse(iter([*frames, _sse("done", "", "")]), media_type="text/event-stream", headers=headers)
        owner = service.task_owner(user_id, task_id)
        agent_id, chat_id = service.tasks.child_of(owner, task_id)
        return StreamingResponse(
            _event_stream(events, language, owner, agent_id, chat_id), media_type="text/event-stream", headers=headers,
        )

    # ------------------------------------------------------------------ frontend

    static_cache = StaticCache()

    def _cached(request: Request, key: str, path: Path, media_type: str, rewrite):
        """The file at `path` after `rewrite(text, stamp)`, built and gzipped once per stamp and file state."""
        stamp = static_stamp(_STATIC)
        info = path.stat()

        def build():
            text = path.read_text(encoding="utf-8")
            return make_entry(rewrite(text, stamp).encode("utf-8"), stamp, mtime_ns=info.st_mtime_ns, size=info.st_size)

        entry = static_cache.get(key, stamp, build, mtime_ns=info.st_mtime_ns, size=info.st_size)
        return respond(request, entry, media_type)

    @app.get("/health", response_class=PlainTextResponse)
    def health() -> str:
        return "OK"

    @app.get("/")
    def index(request: Request):
        return _versioned_page(request)

    @app.get("/static/index.html", include_in_schema=False)
    def index_file(request: Request):
        return _versioned_page(request)

    @app.get("/static/style.css", include_in_schema=False)
    def stylesheet(request: Request):
        """The stylesheet with its font and art URLs versioned like the page's, so those stay cached as well."""
        return _cached(request, "style.css", _STATIC / "style.css", "text/css; charset=utf-8", version_css)

    def _versioned_page(request: Request) -> Response:
        return _cached(request, "index.html", _STATIC / "index.html", "text/html; charset=utf-8", version_html)

    @app.get("/sw.js", include_in_schema=False)
    def service_worker(request: Request):
        """The service worker, from the root so its scope is the whole app; the cache name carries the version."""
        return _cached(
            request, "sw.js", _STATIC.parent / "sw.js", "application/javascript; charset=utf-8",
            lambda text, stamp: text.replace("__RECALL_VERSION__", stamp),
        )

    # Browsers ask for these two at the site root even when the page does not link them.
    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return FileResponse(_STATIC / "icons" / "favicon.ico")

    @app.get("/apple-touch-icon.png", include_in_schema=False)
    def apple_touch_icon():
        return FileResponse(_STATIC / "icons" / "apple-touch-icon-180.png")

    app.mount(
        "/static", CachedStaticFiles(directory=_STATIC, cache=static_cache, stamp=lambda: static_stamp(_STATIC)), name="static",
    )
    if observability is not None:
        # added after every other middleware, so it is the outermost layer and sees every exchange
        app.add_middleware(HttpCounterMiddleware, recorder=observability, run_id=observability.run_id, replies=observability.replies)
    return app


def _etag_response(request: Request, body: dict, ignore: tuple[str, ...] = ()) -> Response:
    """The body as JSON with a content ETag; 304 when the client already holds it."""
    payload = json.dumps({k: v for k, v in body.items() if k not in ignore}, sort_keys=True, separators=(",", ":")).encode()
    etag = '"' + hashlib.sha256(payload).hexdigest()[:32] + '"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if etag in [tag.strip() for tag in request.headers.get("if-none-match", "").split(",")]:
        return Response(status_code=304, headers=headers)
    return Response(json.dumps(body, sort_keys=True, separators=(",", ":")).encode(), media_type="application/json", headers=headers)


def _error_payload(language: str, exc: Exception):
    """SSE `error` data: the message string, or `{message, code}` when the error has a stable code."""
    text = error_message(language, exc)
    code = error_code(exc)
    return {"message": text, "code": code} if code else text


def _error(status: int, exc: Exception, language: str = "en") -> JSONResponse:
    body = {"detail": error_message(language, exc)}
    if code := error_code(exc):
        body["code"] = code
    return JSONResponse(body, status_code=status)
