from __future__ import annotations

import json
import os
import shutil
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4
from typing import Collection, ContextManager, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.config.levels import LevelField
from src.config.model_refs import SUBSCRIPTION_PROVIDERS, prefix_of, provider_of
from src.config.models import ApprovalMode, ReasoningEffort
from src.core.sources.base import Source
from src.utils.files import atomic_write_text, exclusive_file_lock
from src.utils.chat_media import BACKUP_SUFFIX, MEDIA_DIR, ChatMediaStore
from src.utils.i18n import InputError, UserMessageError

ERROR_ROLE = "error"  # a failed reply: shown to the person, never sent to the model, compacted, titled, indexed or copied
ERROR_DISMISS_ROLE = "error_dismiss"  # append-only marker: the errors (by id) the person no longer needs to see
_CHAT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_TITLE_CHARS = 60
DEFAULT_DISPOSABLE_RETENTION_DAYS = 30
_DISPOSABLE_SUFFIX = ".disposable.json"
_ORIGIN_SUFFIX = ".origin.json"
_TASK_SUFFIX = ".task.json"
_QUEUE_SUFFIX = ".queue.json"
_QUEUE_LOCK_SUFFIX = ".queue.lock"
_UNREAD_SUFFIX = ".unread.json"
_HIDDEN_SUFFIX = ".hidden.json"  # a chat left out of the chat lists unless they ask for hidden ones
_MENTION_SUFFIX = ".mention.json"  # a chat answering @mentions from another agent's chat
AUTOMATION_ORIGIN = "automation"  # the hidden chat that reports an automation run
DEFAULT_ORIGIN = "web"  # chats without an origin marker predate it and count as web chats
_ORIGIN_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")


class ChatModel(BaseModel):
    """A persistent chat-specific model reference; `provider` records who served it when it was chosen.

    A bare id belongs to the user's main provider at the time it is used, so `provider` is informational
    for bare ids; a `<provider>:` reference must name the same provider.
    """

    model_config = ConfigDict(extra="forbid")

    provider: Literal["openrouter", "ollama", "claude_subscription", "chatgpt_subscription"] = "openrouter"
    id: str = Field(strict=True, min_length=1, max_length=256)
    zdr: bool | None = Field(default=None, strict=True)  # None follows the user's require_zdr

    @model_validator(mode="after")
    def _provider_matches_id(self) -> "ChatModel":
        named = prefix_of(self.id)
        if (named is not None and self.provider != named) or (named is None and self.provider in SUBSCRIPTION_PROVIDERS):
            raise ValueError("the chat model's provider does not match its model reference")
        if self.provider in SUBSCRIPTION_PROVIDERS and self.zdr:
            raise ValueError("subscription models cannot be used with zero data retention")
        return self


class ChatReasoningEffort(BaseModel):
    """A chat-owned reasoning effort that replaces the agent default for that chat."""

    model_config = ConfigDict(extra="forbid")

    effort: ReasoningEffort


class ChatApprovalMode(BaseModel):
    """A chat-owned approval mode that replaces the user's default for that chat."""

    model_config = ConfigDict(extra="forbid")

    mode: ApprovalMode


class ChatCompactionAuto(BaseModel):
    """A chat-owned switch for automatic compaction; the file exists only while the chat has it turned off."""

    model_config = ConfigDict(extra="forbid")

    auto: Literal[False]


# A chat that is only whitespace is a few bytes long; `prune_empty` reads only the files this small
_BLANK_MAX_BYTES = 4096


@dataclass
class ChatListing:
    """One pass over the conversations folder: every transcript's (mtime, size) and which chats carry which marker.

    Listing the chats used to cost several scans plus one path check per chat and marker; with this, the chats the
    caller will not show cost one directory entry each."""

    files: dict[str, tuple[float, int]] = field(default_factory=dict)
    task: set[str] = field(default_factory=set)
    hidden: set[str] = field(default_factory=set)
    unread: set[str] = field(default_factory=set)

    def visible(self, *, include_hidden: bool = False) -> list[str]:
        """Chat ids a list shows (never task chats), newest transcript first."""
        ids = (c for c in self.files if c not in self.task and (include_hidden or c not in self.hidden))
        return sorted(ids, key=lambda c: (self.files[c][0], c), reverse=True)


# `ConversationsSource._transcript_facts`: per transcript path, its (mtime_ns, size) and what `summary` read from it
_FACTS: dict[str, tuple[tuple[int, int, int], tuple[str, int, str | None, float]]] = {}
_FACTS_MAX = 2000

# A transcript is only ever appended to, its last line replaced (a checkpoint) or the whole file replaced (new inode), so
# what a read learns about its lines stays true until then. The index keeps, per transcript, where each line starts and
# ends and its role: a window of a long chat is read by seeking to its lines instead of parsing the whole file.
_INDEXES: dict[str, "_TranscriptIndex"] = {}
_INDEXES_MAX = 400
_INDEX_LOCK = threading.Lock()
_ROLE_PREFIXES = tuple((f'{{"role": "{role}"'.encode(), role) for role in ("user", "assistant", "tool", "system", "compaction", ERROR_ROLE, ERROR_DISMISS_ROLE))
_SHOWN_ROLES = frozenset(("user", "assistant", "compaction", ERROR_ROLE))


class _TranscriptIndex:
    """Where the lines of one transcript are (byte offsets of the non-blank ones, in order) and the role of each."""

    __slots__ = ("inode", "size", "mtime_ns", "starts", "ends", "roles", "first_user")

    def __init__(self, inode: int, mtime_ns: int) -> None:
        self.inode, self.size, self.mtime_ns = inode, 0, mtime_ns
        self.starts: list[int] = []
        self.ends: list[int] = []
        self.roles: list[str | None] = []
        self.first_user: str | list | None = None  # the first user turn's content, read once


def error_cards(turns: list[dict]) -> list[dict]:
    """The stored error turns with `dismissed` computed from the markers; repeats of one code are NOT merged here."""
    hidden = {i for t in turns if t.get("role") == ERROR_DISMISS_ROLE for i in t.get("dismisses") or []}
    return [{**t, "dismissed": t.get("error_id") in hidden} for t in turns if t.get("role") == ERROR_ROLE]


def group_errors(cards: list[dict]) -> list[dict]:
    """One card per distinct code among `cards` (the visible errors since the last message), with a `count`."""
    groups: dict[object, dict] = {}
    for card in cards:
        error = card.get("error") or {}
        key = error.get("code") or ("message", error.get("message"))
        if key in groups:
            groups[key]["count"] += 1
        else:
            groups[key] = {"error": error, "ts": card.get("ts"), "count": 1, "ids": []}
        groups[key]["ids"].append(card.get("error_id"))
    return list(groups.values())


def _line_role(line: bytes) -> str | None:
    """A stored line's role; turns are written with the role first, so the usual line costs no JSON parsing."""
    for prefix, role in _ROLE_PREFIXES:
        if line.startswith(prefix):
            return role
    turn = json.loads(line)  # ValueError for a damaged line, as `load` raised
    role = turn.get("role") if isinstance(turn, dict) else None
    return role if isinstance(role, str) else None


_MEDIA_KEY = b'"media"'
_MEDIA_KEEP = ("name", "modality", "mime_type", "format", "size", "ref")


def _light_turn(raw: bytes) -> dict:
    """A stored turn without the bytes of its attachments: each `media` entry keeps only its description."""
    turn = json.loads(raw)
    media = turn.get("media")
    if isinstance(media, list):
        turn["media"] = [
            {k: item[k] for k in _MEDIA_KEEP if k in item} if isinstance(item, dict) else item for item in media
        ]
    return turn


def _scan_lines(data: bytes, base: int, index: _TranscriptIndex) -> None:
    pos, size = 0, len(data)
    while pos < size:
        newline = data.find(b"\n", pos)
        end = size if newline < 0 else newline
        line = data[pos:end].strip()
        if line:
            index.starts.append(base + pos)
            index.ends.append(base + end)
            index.roles.append(_line_role(line))
        pos = end + 1


def _is_blank(path: Path) -> bool:
    """Whether a file holds only whitespace. A chat starts with a turn, so the first block settles it: no whole-file read."""
    with open(path, "rb") as handle:
        while block := handle.read(65536):
            if block.strip():
                return False
    return True


# a label the naming model sometimes writes before the title ("Title: ...", "Suggested title: ...", "Título sugerido: ...")
_TITLE_LABEL = re.compile(
    r"^\W*(?:(?:suggested|proposed|chat|conversation)\s+)?(?:title|name)(?:\s+(?:suggestion|suggested))?\s*:\s*"
    r"|^\W*t[ií]tulo(?:\s+(?:sugerido|propuesto|del\s+chat))?\s*:\s*",
    re.IGNORECASE,
)


def _strip_title_label(text: str) -> str:
    """Drop a leading "Title:"-style label from a generated title, unless nothing else would remain."""
    stripped = _TITLE_LABEL.sub("", text.strip(), count=1)
    return stripped if stripped.strip(" \"'`*") else text


def _normalize_title(text: str) -> str:
    """Collapse whitespace, drop wrapping quotes and cap the length for display."""
    title = " ".join(text.split()).strip(" \"'`*")
    if len(title) > _TITLE_CHARS:
        title = title[: _TITLE_CHARS - 1] + "…"
    return title


class ChatTitle(BaseModel):
    """A chat title, generated by the small naming model or chosen by the user."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=_TITLE_CHARS)
    generated: bool = False  # written by the naming model (dropped when its source message is rewound)


class ChatDisposable(BaseModel):
    """Marks a disposable chat: not learned from, removed after a period of inactivity."""

    model_config = ConfigDict(extra="forbid")

    created_at: str


class ChatOrigin(BaseModel):
    """Where a chat was created / belongs to (`web`, `telegram`, ...); stored in `<chat_id>.origin.json`."""

    model_config = ConfigDict(extra="forbid")

    origin: str


class ChatTask(BaseModel):
    """Marks the hidden chat of a subagent task (`<chat_id>.task.json`): its parentage, grant and worker prompt.

    A task chat is also disposable (not learned from) and is left out of chat lists, the latest chat and pruning.
    The agent reads its restrictions from this stored mark, so they survive a rebuild and the model cannot drop them.
    """

    model_config = ConfigDict(extra="forbid")

    task_id: str
    parent_agent_id: str
    parent_chat_id: str
    depth: int = 1
    groups: list[str] = Field(default_factory=list)  # the tool groups the worker was granted
    instructions: str = ""  # the worker's system prompt, written by the parent
    backends: list[str] = Field(default_factory=list)  # terminal backends granted (always manual); "terminal" is then in groups
    inherit: bool = False  # ephemeral worker started with `inherit`: the parent's approval mode on its backends (never `off`)
    title: str = ""  # the task's title, for attributing its approvals in the parent chat
    unattended: bool = False  # nobody watches: manual and dangerous actions are denied (phase 7 launches these)
    automation: bool = False  # started by an automation: it may also message its owner (`notify`, `files_send`)
    kind: str = Field(default="ephemeral", pattern=r"^(ephemeral|agent)$")  # `agent`: an existing agent of the user runs it, with its own SOUL
    remember: bool = False  # agent kind only: an ordinary hidden chat (reviewable) whose agent may write its own memory
    # the level cap of the worker: the lower of the launching agent's level and the target's own; None = its own level
    level: Optional[LevelField] = None
    created_at: str = ""


class ChatMetadataError(UserMessageError, RuntimeError):
    """Chat model metadata could not be read or saved."""


class ConversationsSource(Source):
    """Chats with the user: one JSONL file per chat (one turn per line), named `<chat_id>.jsonl`."""

    def __init__(self, root: Path):
        # not writable to the agent's tools; chats are managed via the methods below
        super().__init__("conversations", root, readable=True, writable=False, indexed=True)
        self.reviewable_only = False  # a dream's tools: disposable and task chats are neither listed, searched nor read
        # the files of the chats' turns, in the agent's data folder beside (never inside) this source: no tool can read them
        self.media = ChatMediaStore(self.root.parent / MEDIA_DIR)

    def _private_names(self) -> set[str]:
        return self.disposable_chats() | self.task_chats() if self.reviewable_only else set()

    def _is_private_file(self, rel_path: str, private: set[str]) -> bool:
        return bool(private) and rel_path.split("/")[-1].split(".")[0] in private

    def walk(self, exts: set[str] | None = None) -> list[str]:
        private = self._private_names()
        return [rel for rel in super().walk(exts) if not self._is_queue_file(rel) and not self._is_private_file(rel, private)]

    def list(self, subpath: str = "") -> list[str]:
        private = self._private_names()
        return [rel for rel in super().list(subpath) if not self._is_queue_file(rel) and not self._is_private_file(rel.rstrip("/"), private)]

    def read(self, rel_path: str) -> str:
        if self._is_queue_file(rel_path):
            raise PermissionError("queued messages are not part of the readable conversation")
        if self._is_private_file(rel_path, self._private_names()):
            raise PermissionError(f"{rel_path} belongs to a disposable or task chat, which a dream never reads")
        return super().read(rel_path)

    @staticmethod
    def _is_queue_file(rel_path: str) -> bool:
        name = Path(rel_path).name
        return name.endswith((_QUEUE_SUFFIX, _QUEUE_LOCK_SUFFIX, BACKUP_SUFFIX)) or (
            name.startswith(".") and (".queue.json-" in name or ".jsonl-queue-" in name)
        )

    def read_bytes(self, rel_path: str) -> bytes:
        if self._is_queue_file(rel_path):
            raise PermissionError("queued messages are not part of the readable conversation")
        return super().read_bytes(rel_path)

    def index_scan(self, exts: set[str] | None = None) -> dict[str, tuple[int, int]]:
        return {rel: stat for rel, stat in super().index_scan(exts).items() if not self._is_queue_file(rel)}

    def _path(self, chat_id: str) -> Path:
        if not _CHAT_ID_RE.fullmatch(chat_id):
            raise InputError("invalid {kind} id: {value!r}", kind="chat", value=chat_id)
        return self.resolve(f"{chat_id}.jsonl")

    def exists_chat(self, chat_id: str) -> bool:
        return self._path(chat_id).is_file()

    def _model_path(self, chat_id: str) -> Path:
        if not self.exists_chat(chat_id):
            raise FileNotFoundError(f"chat not found: {chat_id}")
        return self.resolve(f"{chat_id}.model.json")

    def model_selection(self, chat_id: str) -> ChatModel | None:
        """Read a chat's model override; older chats have no override."""
        path = self._model_path(chat_id)
        try:
            return ChatModel.model_validate_json(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, UnicodeError, ValidationError) as exc:
            raise ChatMetadataError("Could not read model selection for chat {chat_id}.", chat_id=chat_id) from exc

    def set_model(self, chat_id: str, model_id: str, *, zdr: bool | None = None, main: str = "openrouter") -> ChatModel:
        """Persist an override after the caller validates model availability; bare ids belong to `main`.

        `zdr` is the chat's own flag; None stores none, so the chat follows the user's setting.
        """
        path = self._model_path(chat_id)
        selection = ChatModel(provider=provider_of(model_id, main), id=model_id, zdr=zdr)
        try:
            atomic_write_text(path, selection.model_dump_json(exclude_none=True) + "\n")
        except OSError as exc:
            raise ChatMetadataError("Could not save model selection for chat {chat_id}.", chat_id=chat_id) from exc
        return selection

    def clear_model(self, chat_id: str) -> None:
        """Remove the LLM override so the chat inherits the current user default."""
        try:
            self._model_path(chat_id).unlink(missing_ok=True)
        except OSError as exc:
            raise ChatMetadataError("Could not save model selection for chat {chat_id}.", chat_id=chat_id) from exc

    def reasoning_effort_selection(self, chat_id: str) -> ChatReasoningEffort | None:
        """Read a chat's reasoning effort override; None means the agent default applies."""
        self._model_path(chat_id)
        path = self.resolve(f"{chat_id}.effort.json")
        try:
            return ChatReasoningEffort.model_validate_json(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, UnicodeError, ValidationError) as exc:
            raise ChatMetadataError("Could not read reasoning effort for chat {chat_id}.", chat_id=chat_id) from exc

    def set_reasoning_effort(self, chat_id: str, effort: ReasoningEffort | None) -> None:
        """Persist or clear a chat's reasoning effort after the caller validates the model supports it."""
        self._model_path(chat_id)
        path = self.resolve(f"{chat_id}.effort.json")
        try:
            if effort is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write_text(path, ChatReasoningEffort(effort=effort).model_dump_json() + "\n")
        except OSError as exc:
            raise ChatMetadataError("Could not save reasoning effort for chat {chat_id}.", chat_id=chat_id) from exc

    def approval_mode_selection(self, chat_id: str) -> ApprovalMode | None:
        """Read a chat's approval mode override; None means the user's default applies."""
        self._model_path(chat_id)
        path = self.resolve(f"{chat_id}.approval.json")
        try:
            return ChatApprovalMode.model_validate_json(path.read_text(encoding="utf-8")).mode
        except FileNotFoundError:
            return None
        except (OSError, UnicodeError, ValidationError) as exc:
            raise ChatMetadataError("Could not read approval mode for chat {chat_id}.", chat_id=chat_id) from exc

    def set_approval_mode(self, chat_id: str, mode: ApprovalMode | None) -> None:
        """Persist a chat's approval mode, or clear it (None) so the chat follows the user's default."""
        self._model_path(chat_id)
        path = self.resolve(f"{chat_id}.approval.json")
        try:
            if mode is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write_text(path, ChatApprovalMode(mode=mode).model_dump_json() + "\n")
        except OSError as exc:
            raise ChatMetadataError("Could not save approval mode for chat {chat_id}.", chat_id=chat_id) from exc

    def compaction_auto(self, chat_id: str) -> bool:
        """Whether automatic compaction is on for a chat (the default); False only when the chat turned it off."""
        self._model_path(chat_id)
        path = self.resolve(f"{chat_id}.compaction.json")
        try:
            ChatCompactionAuto.model_validate_json(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return True
        except (OSError, UnicodeError, ValidationError) as exc:
            raise ChatMetadataError("Could not read automatic compaction for chat {chat_id}.", chat_id=chat_id) from exc
        return False

    def set_compaction_auto(self, chat_id: str, auto: bool) -> None:
        """Turn automatic compaction on or off for one chat; manual compaction is never affected."""
        self._model_path(chat_id)
        path = self.resolve(f"{chat_id}.compaction.json")
        try:
            if auto:
                path.unlink(missing_ok=True)
            else:
                atomic_write_text(path, ChatCompactionAuto(auto=False).model_dump_json() + "\n")
        except OSError as exc:
            raise ChatMetadataError("Could not save automatic compaction for chat {chat_id}.", chat_id=chat_id) from exc

    def generated_title(self, chat_id: str) -> str | None:
        """Read a chat's stored title; None means the first user message is used."""
        self._model_path(chat_id)
        path = self.resolve(f"{chat_id}.title.json")
        try:
            return ChatTitle.model_validate_json(path.read_text(encoding="utf-8")).title
        except FileNotFoundError:
            return None
        except (OSError, UnicodeError, ValidationError) as exc:
            raise ChatMetadataError("Could not read title for chat {chat_id}.", chat_id=chat_id) from exc

    def set_generated_title(self, chat_id: str, title: str) -> str:
        """Persist a generated title unless the chat already has one; returns the stored title."""
        existing = self.generated_title(chat_id)
        if existing is not None:
            return existing
        stored = _normalize_title(_strip_title_label(title))
        if not stored:
            raise ValueError("chat title is empty")
        return self._write_title(chat_id, stored, generated=True)

    def rename(self, chat_id: str, title: str) -> str:
        """Persist a user-chosen title, replacing any generated one; returns the stored title."""
        self._model_path(chat_id)
        stored = " ".join(title.split())
        if not stored:
            raise InputError("chat title cannot be empty")
        if len(stored) > _TITLE_CHARS:
            raise InputError("chat title cannot exceed {limit} characters", limit=_TITLE_CHARS)
        return self._write_title(chat_id, stored)

    def _write_title(self, chat_id: str, title: str, *, generated: bool = False) -> str:
        path = self.resolve(f"{chat_id}.title.json")
        try:
            atomic_write_text(path, ChatTitle(title=title, generated=generated).model_dump_json() + "\n")
        except OSError as exc:
            raise ChatMetadataError("Could not save title for chat {chat_id}.", chat_id=chat_id) from exc
        return title

    def _disposable_path(self, chat_id: str) -> Path:
        return self.resolve(f"{chat_id}{_DISPOSABLE_SUFFIX}")

    def is_disposable(self, chat_id: str) -> bool:
        """Whether the chat is disposable (excluded from Dream and the index, removed after inactivity)."""
        self._path(chat_id)  # validates the id
        return self._disposable_path(chat_id).is_file()

    def disposable_chats(self) -> set[str]:
        """The ids of every disposable chat that still has its transcript."""
        marked = {p.name[: -len(_DISPOSABLE_SUFFIX)] for p in self.root.iterdir() if p.name.endswith(_DISPOSABLE_SUFFIX)}
        return {chat_id for chat_id in marked if _CHAT_ID_RE.match(chat_id) and self.resolve(f"{chat_id}.jsonl").is_file()}

    def set_disposable(self, chat_id: str, disposable: bool) -> None:
        """Mark or unmark a chat as disposable; marking an already disposable chat keeps its original stamp."""
        if not self.exists_chat(chat_id):
            raise FileNotFoundError(f"chat not found: {chat_id}")
        path = self._disposable_path(chat_id)
        try:
            if not disposable:
                path.unlink(missing_ok=True)
            elif not path.is_file():
                stamp = datetime.now().astimezone().isoformat(timespec="seconds")
                atomic_write_text(path, ChatDisposable(created_at=stamp).model_dump_json() + "\n")
        except OSError as exc:
            raise ChatMetadataError("Could not save the disposable flag for chat {chat_id}.", chat_id=chat_id) from exc

    def _hidden_path(self, chat_id: str) -> Path:
        return self.resolve(f"{chat_id}{_HIDDEN_SUFFIX}")

    def is_hidden(self, chat_id: str) -> bool:
        """Whether the chat is hidden from the chat lists (still indexed, searchable and reachable by id)."""
        self._path(chat_id)  # validates the id
        return self._hidden_path(chat_id).is_file()

    def hidden_chats(self) -> set[str]:
        """The ids of every hidden chat that still has its transcript."""
        marked = {p.name[: -len(_HIDDEN_SUFFIX)] for p in self.root.iterdir() if p.name.endswith(_HIDDEN_SUFFIX)}
        return {chat_id for chat_id in marked if _CHAT_ID_RE.match(chat_id) and self.resolve(f"{chat_id}.jsonl").is_file()}

    def set_hidden(self, chat_id: str, hidden: bool) -> None:
        """Hide or show a chat in the chat lists; hiding an already hidden chat keeps its original stamp."""
        if not self.exists_chat(chat_id):
            raise FileNotFoundError(f"chat not found: {chat_id}")
        path = self._hidden_path(chat_id)
        try:
            if not hidden:
                path.unlink(missing_ok=True)
            elif not path.is_file():
                atomic_write_text(path, json.dumps({"since": datetime.now().astimezone().isoformat(timespec="seconds")}) + "\n")
        except OSError as exc:
            raise ChatMetadataError("Could not save the hidden flag for chat {chat_id}.", chat_id=chat_id) from exc

    def _unread_path(self, chat_id: str) -> Path:
        return self.resolve(f"{chat_id}{_UNREAD_SUFFIX}")

    def has_unread(self, chat_id: str) -> bool:
        """Whether a reply finished in this chat that nobody has opened yet (state kept on the server)."""
        self._path(chat_id)  # validates the id
        return self._unread_path(chat_id).is_file()

    def set_unread(self, chat_id: str, unread: bool) -> None:
        """Mark or clear the chat's unread reply; a vanished chat is ignored (it was deleted meanwhile)."""
        if not self.exists_chat(chat_id):
            return
        path = self._unread_path(chat_id)
        try:
            if not unread:
                path.unlink(missing_ok=True)
            else:
                atomic_write_text(path, json.dumps({"since": datetime.now().astimezone().isoformat(timespec="seconds")}) + "\n")
        except OSError as exc:
            raise ChatMetadataError("Could not save the unread mark of chat {chat_id}.", chat_id=chat_id) from exc

    def _queue_path(self, chat_id: str) -> Path:
        self._path(chat_id)  # validates the id
        return self.resolve(f"{chat_id}{_QUEUE_SUFFIX}")

    def _queue_lock(self, chat_id: str) -> ContextManager[None]:
        self._path(chat_id)  # validates the id
        return exclusive_file_lock(self.resolve(f"{chat_id}{_QUEUE_LOCK_SUFFIX}"))

    def has_queue(self, chat_id: str) -> bool:
        return self._queue_path(chat_id).is_file()

    def queued_chats(self) -> list[str]:
        """List chats with a queue sidecar, including hidden chats."""
        return sorted(p.name.removesuffix(_QUEUE_SUFFIX) for p in self.root.glob(f"*{_QUEUE_SUFFIX}"))

    def queue_items(self, chat_id: str) -> list[dict]:
        """Read a snapshot of the queue, including the original attachments."""
        path = self._queue_path(chat_id)
        try:
            return json.loads(path.read_text(encoding="utf-8"))["items"]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, KeyError) as exc:
            raise ChatMetadataError("Could not read the message queue of chat {chat_id}.", chat_id=chat_id) from exc

    def _write_queue(self, chat_id: str, items: list[dict]) -> None:
        path = self._queue_path(chat_id)
        try:
            if items:
                atomic_write_text(path, json.dumps({"items": items}, ensure_ascii=False) + "\n")
            else:
                path.unlink(missing_ok=True)
        except OSError as exc:
            raise ChatMetadataError("Could not save the message queue of chat {chat_id}.", chat_id=chat_id) from exc

    def queue_add(
        self, chat_id: str, text: str, attachments: list[dict], author: str | None = None, *,
        max_attachment_chars: int = 40 * 1024 * 1024, max_items: int = 20,
    ) -> tuple[dict, list[dict]]:
        """Append one item and return it and the resulting queue, enforcing limits under the write lock."""
        with self._queue_lock(chat_id):
            if not self.exists_chat(chat_id):
                raise FileNotFoundError(f"chat not found: {chat_id}")
            items = self.queue_items(chat_id)
            if len(items) >= max_items:
                raise InputError("the message queue is full")
            size = sum(len(a["data_url"]) for item in items for a in item["attachments"])
            if size + sum(len(a["data_url"]) for a in attachments) > max_attachment_chars:
                raise InputError("the message queue attachments are too large")
            item = {"id": uuid4().hex, "text": text, "attachments": attachments,
                    "ts": datetime.now().astimezone().isoformat(), **({"author": author} if author else {})}
            items.append(item)
            self._write_queue(chat_id, items)
            return item, items

    def queue_remove(self, chat_id: str, item_id: str) -> list[dict]:
        """Remove an item, raising KeyError if it does not exist."""
        with self._queue_lock(chat_id):
            items = self.queue_items(chat_id)
            remaining = [item for item in items if item["id"] != item_id]
            if len(remaining) == len(items):
                raise KeyError(item_id)
            self._write_queue(chat_id, remaining)
            return remaining

    def queue_update(self, chat_id: str, item_id: str, text: str) -> list[dict]:
        """Replace the text of an unsent item (its attachments stay), raising KeyError if it does not exist."""
        with self._queue_lock(chat_id):
            items = self.queue_items(chat_id)
            target = next((item for item in items if item["id"] == item_id), None)
            if target is None:
                raise KeyError(item_id)
            if not text.strip() and not target["attachments"]:
                raise InputError("message is empty")
            target["text"] = text
            self._write_queue(chat_id, items)
            return items

    def queue_note_transcript(self, chat_id: str, data_url: str, text: str) -> bool:
        """Keep what speech-to-text heard on the queued recording with these bytes, so the queue can show it.

        Display only: the turn still transcribes (or reuses the early result) when it is sent. False when no queued
        recording matches (sent or discarded meanwhile) or it already has a text."""
        with self._queue_lock(chat_id):
            items = self.queue_items(chat_id)
            changed = False
            for item in items:
                for attachment in item["attachments"]:
                    if attachment.get("modality") == "audio" and attachment.get("data_url") == data_url \
                            and not (attachment.get("transcript") or "").strip():
                        attachment["transcript"] = text
                        changed = True
            if changed:
                self._write_queue(chat_id, items)
            return changed

    def queue_clear(self, chat_id: str) -> None:
        """Remove the chat's persisted queue."""
        with self._queue_lock(chat_id):
            self._write_queue(chat_id, [])

    def queue_recover(self, chat_id: str) -> list[dict]:
        """Discard items whose user turn was committed before a crash could clear the sidecar."""
        with self._queue_lock(chat_id):
            items = self.queue_items(chat_id)
            if not items:
                return []
            committed = set()
            with self._path(chat_id).open("rb") as transcript:
                for line in transcript:
                    if b'"_queue_ids":' in line:
                        committed.update(json.loads(line).get("_queue_ids", ()))
            remaining = [item for item in items if item["id"] not in committed]
            if remaining != items:
                self._write_queue(chat_id, remaining)
            return remaining

    def _append_queued(self, path: Path, turn: dict) -> None:
        chat_id = path.stem
        items = self.queue_items(chat_id)
        ids = set(turn["_queue_ids"])
        if not ids <= {item["id"] for item in items}:
            raise InputError("the message queue changed before it could be sent")
        # Commit the whole user turn before removing its items. The IDs make the second step replay-safe.
        temporary_path = None
        try:
            with NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}-queue-", delete=False) as temporary:
                temporary_path = Path(temporary.name)
                with path.open("rb") as transcript:
                    shutil.copyfileobj(transcript, temporary)
                temporary.write((json.dumps(turn, ensure_ascii=False) + "\n").encode("utf-8"))
            temporary_path.replace(path)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
        try:
            self._write_queue(chat_id, [item for item in items if item["id"] not in ids])
        except ChatMetadataError:
            # Keep the committed turn; recovery can retry removing its IDs from the sidecar.
            pass

    def _origin_path(self, chat_id: str) -> Path:
        return self.resolve(f"{chat_id}{_ORIGIN_SUFFIX}")

    def origin(self, chat_id: str) -> str:
        """The chat's origin (`web`, `telegram`, ...); `web` when it has no (readable) marker."""
        self._path(chat_id)  # validates the id
        try:
            return ChatOrigin.model_validate_json(self._origin_path(chat_id).read_text(encoding="utf-8")).origin
        except (OSError, UnicodeError, ValidationError):
            return DEFAULT_ORIGIN

    def set_origin(self, chat_id: str, origin: str) -> None:
        """Record the chat's origin (e.g. a future hand-over from web to Telegram just sets `telegram`)."""
        if not isinstance(origin, str) or not _ORIGIN_RE.match(origin):
            raise InputError("Invalid chat origin: {origin}.", origin=str(origin))
        if not self.exists_chat(chat_id):
            raise FileNotFoundError(f"chat not found: {chat_id}")
        try:
            atomic_write_text(self._origin_path(chat_id), ChatOrigin(origin=origin).model_dump_json() + "\n")
        except OSError as exc:
            raise ChatMetadataError("Could not save the origin of chat {chat_id}.", chat_id=chat_id) from exc

    def set_mention_source(self, chat_id: str, agent_id: str, source_chat_id: str) -> None:
        """Mark the chat as the one answering @mentions from `source_chat_id` of agent `agent_id`."""
        if not self.exists_chat(chat_id):
            raise FileNotFoundError(f"chat not found: {chat_id}")
        payload = json.dumps({"agent_id": agent_id, "chat_id": source_chat_id})
        try:
            atomic_write_text(self.resolve(f"{chat_id}{_MENTION_SUFFIX}"), payload + "\n")
        except OSError as exc:
            raise ChatMetadataError("Could not save the mention mark of chat {chat_id}.", chat_id=chat_id) from exc

    def mention_source(self, chat_id: str) -> dict | None:
        """`{agent_id, chat_id}` of the chat this one answers @mentions from, or None when it is not a mention chat."""
        self._path(chat_id)  # validates the id
        try:
            mark = json.loads(self.resolve(f"{chat_id}{_MENTION_SUFFIX}").read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError):
            return None
        if isinstance(mark, dict) and isinstance(mark.get("agent_id"), str) and isinstance(mark.get("chat_id"), str):
            return {"agent_id": mark["agent_id"], "chat_id": mark["chat_id"]}
        return None

    def find_by_mention(self, agent_id: str, source_chat_id: str) -> str | None:
        """The chat that answers @mentions from that chat of that agent, if it still exists."""
        for path in sorted(self.root.glob(f"*{_MENTION_SUFFIX}")):
            try:
                mark = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, ValueError):
                continue
            if isinstance(mark, dict) and mark.get("agent_id") == agent_id and mark.get("chat_id") == source_chat_id:
                chat_id = path.name[: -len(_MENTION_SUFFIX)]
                try:
                    if self.exists_chat(chat_id):
                        return chat_id
                except ValueError:
                    continue
        return None

    def _task_path(self, chat_id: str) -> Path:
        return self.resolve(f"{chat_id}{_TASK_SUFFIX}")

    def is_task_chat(self, chat_id: str) -> bool:
        """Whether the chat is the hidden chat of a subagent task."""
        self._path(chat_id)  # validates the id
        return self._task_path(chat_id).is_file()

    def task_chats(self) -> set[str]:
        """The ids of every task chat that still has its transcript."""
        marked = {p.name[: -len(_TASK_SUFFIX)] for p in self.root.iterdir() if p.name.endswith(_TASK_SUFFIX)}
        return {chat_id for chat_id in marked if _CHAT_ID_RE.match(chat_id) and self.resolve(f"{chat_id}.jsonl").is_file()}

    def clear_task_mark(self, chat_id: str) -> bool:
        """Turn a task chat into an ordinary chat by removing its task mark (what an automation's run chat does when it
        ends); True when a mark was removed. The caller sets whatever else the chat keeps (origin, hidden, disposable)."""
        if not self.exists_chat(chat_id):
            raise FileNotFoundError(f"chat not found: {chat_id}")
        path = self._task_path(chat_id)
        existed = path.is_file()
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            raise ChatMetadataError("Could not remove the task mark of chat {chat_id}.", chat_id=chat_id) from exc
        return existed

    def task_mark(self, chat_id: str) -> ChatTask | None:
        """The task mark of a chat, None for an ordinary one. An unreadable mark raises: it never reads as ordinary."""
        self._path(chat_id)  # validates the id
        try:
            return ChatTask.model_validate_json(self._task_path(chat_id).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, UnicodeError, ValidationError) as exc:
            raise ChatMetadataError("Could not read the task mark of chat {chat_id}.", chat_id=chat_id) from exc

    def last_activity(self, chat_id: str) -> datetime:
        """When the chat last changed: the modification time of its transcript."""
        return datetime.fromtimestamp(self._path(chat_id).stat().st_mtime).astimezone()

    def expires_at(self, chat_id: str, retention_days: int = DEFAULT_DISPOSABLE_RETENTION_DAYS) -> datetime:
        """When a disposable chat is removed: its last activity plus the retention period."""
        return self.last_activity(chat_id) + timedelta(days=retention_days)

    def expired_disposable(
        self, retention_days: int = DEFAULT_DISPOSABLE_RETENTION_DAYS, now: datetime | None = None,
    ) -> list[str]:
        """Disposable chats whose last activity is older than the retention period; normal chats never qualify."""
        moment = (now or datetime.now()).astimezone()
        expired = []
        for chat_id in sorted(self.disposable_chats()):
            try:
                if self.expires_at(chat_id, retention_days) <= moment:
                    expired.append(chat_id)
            except FileNotFoundError:
                continue
        return expired

    def create(
        self, *, disposable: bool = False, origin: str = DEFAULT_ORIGIN, task: ChatTask | None = None, hidden: bool = False,
    ) -> str:
        """Create an empty chat and return its id; a `task` makes it the internal, disposable chat of that task and
        `hidden` leaves it out of the chat lists (unless they include hidden chats)."""
        chat_id = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
        path = self._path(chat_id)
        if task is not None:
            disposable = not task.remember  # a `remember` task chat is hidden but ordinary: Dream and the index may use it
            try:  # the mark goes first, so an empty-chat prune can never see the chat unmarked
                atomic_write_text(self._task_path(chat_id), task.model_dump_json() + "\n")
            except OSError as exc:
                raise ChatMetadataError("Could not save the task mark of chat {chat_id}.", chat_id=chat_id) from exc
        path.touch(exist_ok=False)
        if disposable:
            self.set_disposable(chat_id, True)
        self.set_origin(chat_id, origin)
        if hidden:
            self.set_hidden(chat_id, True)
        return chat_id

    def delete_chat(self, chat_id: str) -> None:
        path = self._path(chat_id)
        if not path.is_file():
            raise FileNotFoundError(f"chat not found: {chat_id}")
        metadata = self._model_path(chat_id)
        effort = self.resolve(f"{chat_id}.effort.json")
        approval = self.resolve(f"{chat_id}.approval.json")
        compaction = self.resolve(f"{chat_id}.compaction.json")
        title = self.resolve(f"{chat_id}.title.json")
        disposable = self._disposable_path(chat_id)
        origin = self._origin_path(chat_id)
        task = self._task_path(chat_id)
        unread = self._unread_path(chat_id)
        hidden = self._hidden_path(chat_id)
        removed = self._removed_path(chat_id)
        with self._queue_lock(chat_id):
            path.unlink()
            self.queue_clear(chat_id)
        self.resolve(f"{chat_id}{_QUEUE_LOCK_SUFFIX}").unlink(missing_ok=True)
        removed.unlink(missing_ok=True)
        metadata.unlink(missing_ok=True)
        effort.unlink(missing_ok=True)
        approval.unlink(missing_ok=True)
        compaction.unlink(missing_ok=True)
        title.unlink(missing_ok=True)
        disposable.unlink(missing_ok=True)
        origin.unlink(missing_ok=True)
        task.unlink(missing_ok=True)
        unread.unlink(missing_ok=True)
        hidden.unlink(missing_ok=True)
        self.resolve(f"{chat_id}{_MENTION_SUFFIX}").unlink(missing_ok=True)
        self.resolve(f"{chat_id}.jsonl{BACKUP_SUFFIX}").unlink(missing_ok=True)
        self.resolve(f"{chat_id}.removed.json{BACKUP_SUFFIX}").unlink(missing_ok=True)
        self.media.delete_chat(chat_id)

    def _removed_path(self, chat_id: str) -> Path:
        return self.resolve(f"{chat_id}.removed.json")

    def truncate_from(self, chat_id: str, index: int) -> list[dict]:
        """Rewind a chat: keep the turns before `index` and drop that user turn and everything after it.

        `index` is the position of the turn in the stored file, counting every stored turn (tool turns
        included). Only a user turn can be the target. The dropped turns are appended to the
        `<chat_id>.removed.json` sidecar so nothing is irrecoverably lost; a generated title is dropped
        when the first message goes. Returns the dropped turns. The caller must ensure no reply is running.
        """
        self.queue_recover(chat_id)  # reconcile committed IDs before a rewind can remove their turn
        turns = self.load(chat_id)
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(turns):
            raise InputError("that message does not exist in this chat", code="invalid_edit_target")
        if turns[index].get("role") != "user":
            raise InputError("only your own messages can be edited", code="invalid_edit_target")
        dropped = turns[index:]
        sidecar = self._removed_path(chat_id)
        try:
            try:
                history = json.loads(sidecar.read_text(encoding="utf-8"))
                if not isinstance(history, list):
                    history = []
            except (FileNotFoundError, ValueError):
                history = []
            history.append({"removed_at": datetime.now().astimezone().isoformat(timespec="seconds"), "turns": dropped})
            atomic_write_text(sidecar, json.dumps(history, ensure_ascii=False) + "\n")
            atomic_write_text(
                self._path(chat_id), "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in turns[:index]),
            )
            if index == 0:
                title = self.resolve(f"{chat_id}.title.json")
                try:
                    if ChatTitle.model_validate_json(title.read_text(encoding="utf-8")).generated:
                        title.unlink(missing_ok=True)
                except (OSError, UnicodeError, ValidationError):
                    pass
        except OSError as exc:
            raise ChatMetadataError("Could not rewind chat {chat_id}.", chat_id=chat_id) from exc
        return dropped

    def append(self, chat_id: str, role: str, content: str, *, drop_checkpoint: bool = False, **extra) -> dict:
        """Append a turn to an existing chat as one JSONL line.

        `drop_checkpoint` first removes the chat's last line when it is a checkpoint (see `checkpoint`): the final
        turn replaces the partial one written while the reply was still running.
        """
        path = self._path(chat_id)
        turn = {
            "role": role,
            "content": content,
            "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
            **extra,
        }
        with self._queue_lock(chat_id):
            if not path.is_file():
                raise FileNotFoundError(f"chat not found: {chat_id}")
            if drop_checkpoint:
                self._drop_checkpoint(path)
            if isinstance(turn.get("media"), list):  # the files go to the media folder: the transcript keeps references
                turn["media"], _ = self.media.externalize(chat_id, turn["media"])
            if "_queue_ids" in turn:
                self._append_queued(path, turn)
            else:
                with path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(turn, ensure_ascii=False) + "\n")
        return turn

    def append_error(self, chat_id: str, code: str | None, message: str, *, background: bool = False) -> dict:
        """Store a failed reply: `error: {code, message}` (short and localized, never a payload or a traceback).

        `background` marks a run nobody was watching (queue, mention, automation, task, wake): its card stays until the
        chat has been viewed (see `dismiss_errors`)."""
        extra = {"error": {"code": code, "message": message}, "error_id": secrets.token_hex(8)}
        if background:
            extra["background"] = True
        return self.append(chat_id, ERROR_ROLE, "", **extra)

    def dismiss_errors(self, chat_id: str, ids: list[str]) -> None:
        """Hide errors by id, by appending a marker; the error lines themselves stay for diagnosis."""
        if ids:
            self.append(chat_id, ERROR_DISMISS_ROLE, "", dismisses=list(ids))

    def undismissed_errors(self, chat_id: str) -> list[dict]:
        """The error turns of the chat not hidden yet."""
        return [t for t in error_cards(self.load(chat_id, light=True)) if not t["dismissed"]]

    def checkpoint(self, chat_id: str, content: str, *, replace: bool, **extra) -> dict:
        """Save the assistant turn still being written, so a restart in the middle does not lose what was done.

        The turn is stored as `interrupted` with `checkpoint: true`. With `replace`, the previous checkpoint of the
        same reply (the chat's last line) is overwritten instead of adding another turn.
        """
        return self.append(
            chat_id, "assistant", content, drop_checkpoint=replace, **extra, interrupted=True, checkpoint=True,
        )

    @staticmethod
    def _drop_checkpoint(path: Path) -> None:
        """Remove the file's last line when it is a checkpoint turn; any other last line stays."""
        with open(path, "rb+") as fh:
            data = fh.read().rstrip(b"\n")
            start = data.rfind(b"\n") + 1
            try:
                last = json.loads(data[start:])
            except ValueError:
                return
            if isinstance(last, dict) and last.get("checkpoint") is True:
                fh.truncate(start)

    def load(self, chat_id: str, *, light: bool = False) -> list[dict]:
        """Read all turns of a chat.

        `light` leaves out what only a person replays: the stored attachments of a turn (`media`, which may hold whole
        recordings and pictures as data URLs) become their names and types. Building a model context, a summary or a
        title never needs those bytes, and parsing them is most of the memory a long chat with voice notes costs."""
        path = self._path(chat_id)
        if not path.is_file():
            raise FileNotFoundError(f"chat not found: {chat_id}")
        turns = []
        with open(path, "rb") as handle:
            for raw in handle:  # one line at a time: never the whole file as one string (U+2028 is not a line end in bytes)
                raw = raw.strip()
                if not raw:
                    continue
                if light and _MEDIA_KEY in raw:
                    turns.append(_light_turn(raw))
                else:
                    turns.append(json.loads(raw))
        return turns

    def turn(self, chat_id: str, position: int) -> dict | None:
        """The whole stored turn at `position` (attachments included), read through the line index; None when there is none."""
        if isinstance(position, bool) or not isinstance(position, int) or position < 0:
            return None
        try:
            index = self._index(chat_id)
            if position >= len(index.roles):
                return None
            return self._read_turn(chat_id, index, position)
        except (ValueError, OSError, IndexError):
            turns = self.load(chat_id)
            return turns[position] if position < len(turns) else None

    def last_assistant(self, chat_id: str, since: int = 0) -> list[dict]:
        """The assistant turns stored at position `since` or later, read through the line index (no other line is parsed)."""
        try:
            index = self._index(chat_id)
            positions = [p for p in range(since, len(index.roles)) if index.roles[p] == "assistant"]
            if not positions:
                return []
            with open(self._path(chat_id), "rb") as handle:
                return [self._turn_at(handle, index, p) for p in positions]
        except (ValueError, OSError, IndexError):
            return [t for t in self.load(chat_id, light=True)[since:] if t.get("role") == "assistant"]

    def chats(self, *, include_internal: bool = False) -> list[str]:
        """List chat ids, oldest first; subagent task chats are internal and only listed with `include_internal`."""
        hidden = set() if include_internal else self.task_chats()
        return sorted(p.stem for p in self.root.iterdir() if p.suffix == ".jsonl" and p.stem not in hidden)

    def listing(self) -> ChatListing:
        """Scan the folder once (see `ChatListing`). A file that vanishes during the scan is left out."""
        out = ChatListing()
        markers = {_TASK_SUFFIX: out.task, _HIDDEN_SUFFIX: out.hidden, _UNREAD_SUFFIX: out.unread}
        with os.scandir(self.root) as entries:
            for entry in entries:
                name = entry.name
                if name.endswith(".jsonl"):
                    chat_id = name[: -len(".jsonl")]
                    if not _CHAT_ID_RE.match(chat_id):
                        continue
                    try:
                        info = entry.stat()
                    except FileNotFoundError:
                        continue
                    out.files[chat_id] = (info.st_mtime, info.st_size)
                    continue
                for suffix, ids in markers.items():
                    if name.endswith(suffix):
                        chat_id = name[: -len(suffix)]
                        if _CHAT_ID_RE.match(chat_id):
                            ids.add(chat_id)
                        break
        # a marker without its transcript is a leftover, not a chat
        out.task &= out.files.keys()
        out.hidden &= out.files.keys()
        out.unread &= out.files.keys()
        return out

    def prune_empty(
        self, keep: str | Collection[str] | None = None, *, grace: float = 0, scan: ChatListing | None = None,
    ) -> list[str]:
        """Delete unused chats except the given chat id(s) and task chats (which start empty); return the removed ids.

        An empty chat younger than `grace` seconds is spared: a page that has just created it may not have named it
        as `keep` yet (a listing in flight, another tab), and the person has not had time to write.
        """
        removed = []
        now = time.time()
        kept = {keep} if isinstance(keep, str) else set(keep or ())
        scan = scan or self.listing()
        for chat_id, (mtime, size) in scan.files.items():
            # only a tiny file can be blank: the rest is never opened (a long list used to read the head of every chat)
            if chat_id in kept or chat_id in scan.task or size > _BLANK_MAX_BYTES or (grace and now - mtime < grace):
                continue
            path = self._path(chat_id)
            try:
                empty = _is_blank(path)
            except FileNotFoundError:
                continue  # deleted meanwhile
            if empty:
                with self._queue_lock(chat_id):
                    # live task check: `create(task=...)` writes the mark before the transcript, so a scan taken in
                    # between lists the file without the mark
                    if (
                        path.is_file() and not self._queue_path(chat_id).is_file()
                        and not self._task_path(chat_id).is_file() and _is_blank(path)
                    ):
                        self.delete_chat(chat_id)
                        removed.append(chat_id)
        return removed

    def latest(self) -> str | None:
        """The id of the most recently modified chat, if any (task chats are not candidates)."""
        hidden = self.task_chats()
        files = [p for p in self.root.iterdir() if p.suffix == ".jsonl" and p.stem not in hidden]
        return max(files, key=lambda p: p.stat().st_mtime).stem if files else None

    def _index(self, chat_id: str) -> _TranscriptIndex:
        """The transcript's line index, brought up to date by reading only what was added since it was last built."""
        path = self._path(chat_id)
        info = path.stat()  # FileNotFoundError for a missing chat
        where = str(path)
        with _INDEX_LOCK:
            cached = _INDEXES.get(where)
            if cached is not None and (cached.inode, cached.size, cached.mtime_ns) == (info.st_ino, info.st_size, info.st_mtime_ns):
                return cached
            index = _TranscriptIndex(info.st_ino, info.st_mtime_ns)
            base = 0
            if cached is not None and cached.inode == info.st_ino and cached.starts and info.st_size > cached.starts[-1]:
                # same file, grown (or its last line replaced): every line before the last one is as it was
                index.starts, index.ends, index.roles = cached.starts[:-1], cached.ends[:-1], cached.roles[:-1]
                index.first_user = cached.first_user if cached.roles[:-1].count("user") else None
                base = cached.starts[-1]
            with open(path, "rb") as handle:
                handle.seek(base)
                data = handle.read()
            _scan_lines(data, base, index)
            index.size = base + len(data)
            if len(_INDEXES) >= _INDEXES_MAX and where not in _INDEXES:
                _INDEXES.clear()  # bounded: the next read rebuilds what it needs
            _INDEXES[where] = index
            return index

    def _read_turn(self, chat_id: str, index: _TranscriptIndex, position: int) -> dict:
        with open(self._path(chat_id), "rb") as handle:
            return self._turn_at(handle, index, position)

    @staticmethod
    def _turn_at(handle, index: _TranscriptIndex, position: int) -> dict:
        handle.seek(index.starts[position])
        return json.loads(handle.read(index.ends[position] - index.starts[position]).strip())

    def _facts_from_index(self, chat_id: str) -> tuple[str | list, int, str | None]:
        index = self._index(chat_id)
        if index.first_user is None and "user" in index.roles:
            index.first_user = self._read_turn(chat_id, index, index.roles.index("user")).get("content", "")
        last_ts = self._read_turn(chat_id, index, len(index.roles) - 1).get("ts") if index.roles else None
        return (index.first_user if index.first_user is not None else ""), len(index.roles), last_ts

    def window(
        self, chat_id: str, *, limit: int | None = None, before: int | None = None, drop_checkpoint: bool = False,
    ) -> tuple[list[tuple[int, dict]], dict]:
        """The turns of a chat a client shows, as (stored position, turn), and what the answer leaves out.

        Only the user, assistant and compaction turns are shown. Without `limit` all of them; with it the last `limit`
        (or, with `before`, the `limit` ending right before that stored position; `before` alone: everything before it).
        `window` is `{total, hidden, first_index}`: `total` and `hidden` count user and assistant turns, `first_index` is
        the stored position of the first turn returned (null when none). `drop_checkpoint` leaves out a last turn that is
        a checkpoint (a reply still running). Reads the lines of the window only, not the whole transcript.
        """
        try:
            return self._window_indexed(chat_id, limit, before, drop_checkpoint)
        except (ValueError, OSError, IndexError):
            if not self._path(chat_id).is_file():
                raise FileNotFoundError(f"chat not found: {chat_id}") from None
            _INDEXES.pop(str(self._path(chat_id)), None)
        turns = self.load(chat_id)  # a line the index could not place: the plain read decides (and raises) as before
        if drop_checkpoint and turns and turns[-1].get("checkpoint") is True:
            turns = turns[:-1]
        roles = [t.get("role") for t in turns]
        return self._cut_window(roles, limit, before, lambda chosen: [(p, turns[p]) for p in chosen])

    def _window_indexed(self, chat_id: str, limit, before, drop_checkpoint: bool):
        index = self._index(chat_id)
        count = len(index.roles)
        if drop_checkpoint and count and self._read_turn(chat_id, index, count - 1).get("checkpoint") is True:
            count -= 1

        def read(chosen: list[int]) -> list[tuple[int, dict]]:
            if not chosen:
                return []
            with open(self._path(chat_id), "rb") as handle:
                return [(p, self._turn_at(handle, index, p)) for p in chosen]

        return self._cut_window(index.roles[:count], limit, before, read)

    @staticmethod
    def _cut_window(roles: list, limit, before, read) -> tuple[list[tuple[int, dict]], dict]:
        everything = [p for p, role in enumerate(roles) if role in _SHOWN_ROLES]
        shown = everything if before is None else [p for p in everything if p < before]
        chosen = shown if limit is None else shown[max(0, len(shown) - limit):]
        spoken = lambda positions: sum(1 for p in positions if roles[p] not in ("compaction", ERROR_ROLE))
        window = {
            "total": spoken(everything), "hidden": spoken(shown[: len(shown) - len(chosen)]),
            "first_index": chosen[0] if chosen else None,
        }
        return read(chosen), window

    def transcript_revision(self, chat_id: str) -> tuple[int, int, int]:
        """Identity of the current transcript contents, including edits and cross-process appends."""
        info = self._path(chat_id).stat()
        return info.st_mtime_ns, info.st_size, info.st_ino

    def _transcript_facts(self, chat_id: str) -> tuple[str, int, str | None, float]:
        """What `summary` needs from the transcript: the first user message's text, the number of turns, the last turn's
        timestamp and the file's mtime. Reading and parsing a whole transcript for that is the cost of listing the chats,
        so the result is kept until the file changes (mtime, size and inode)."""
        path = self._path(chat_id)
        info = path.stat()  # FileNotFoundError for a missing chat, as `load` raised
        key = (info.st_mtime_ns, info.st_size, info.st_ino)  # the inode: a replaced file differs even within one clock tick
        where = str(path)  # sources are built per request, so the cache lives at module level, by absolute path
        cached = _FACTS.get(where)
        if cached is not None and cached[0] == key:
            return cached[1]
        try:
            first_user, count, last_ts = self._facts_from_index(chat_id)
        except (ValueError, OSError):  # a damaged or vanished line: the full read raises what it always raised
            turns = self.load(chat_id)
            first_user = next((t["content"] for t in turns if t.get("role") == "user"), "")
            count, last_ts = len(turns), (turns[-1].get("ts") if turns else None)
        if isinstance(first_user, list):
            first_user = next((part.get("text", "") for part in first_user if part.get("type") == "text"), "[attachment]")
        facts = (first_user, count, last_ts, info.st_mtime)
        if len(_FACTS) >= _FACTS_MAX:
            _FACTS.clear()  # bounded: the next listing refills it from the files
        _FACTS[where] = (key, facts)
        return facts

    def turn_count(self, chat_id: str) -> int:
        """The number of stored turns of a chat, from the same cache as `summary` (FileNotFoundError when missing)."""
        return self._transcript_facts(chat_id)[1]

    def summary(self, chat_id: str, retention_days: int = DEFAULT_DISPOSABLE_RETENTION_DAYS) -> dict:
        """Chat metadata: title (user-chosen or generated, else first user message), turn count, last activity
        its `origin` (`web` when unmarked), whether it is `hidden` and, for a disposable chat, `disposable` and the ISO time it will be removed (`expires_at`)."""
        first_user, count, last_ts, mtime = self._transcript_facts(chat_id)
        title = self.generated_title(chat_id)
        if title is None:
            title = _normalize_title(first_user)
        updated = last_ts
        if not updated:
            updated = datetime.fromtimestamp(mtime).astimezone().isoformat(timespec="seconds")
        disposable = self.is_disposable(chat_id)
        expires = self.expires_at(chat_id, retention_days).isoformat(timespec="seconds") if disposable else None
        return {
            "id": chat_id, "title": title, "turns": count, "updated": updated,
            "disposable": disposable, "expires_at": expires, "origin": self.origin(chat_id),
            "hidden": self.is_hidden(chat_id),
        }
