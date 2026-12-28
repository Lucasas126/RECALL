"""Files a chat's turns carry (voice notes, videos, PDFs, files an agent hands over), kept beside the transcript.

A turn's `media` entry used to hold the file itself as a base64 `data_url`, so every full read of the chat parsed all
of it. Now the bytes live in `<agent data dir>/.chat_media/<chat_id>/<sha256 prefix>.<ext>` and the entry is a
reference `{name, modality, mime_type, size, ref}`. The folder lives as long as the chat (unlike the user's
`.uploads`, which expire) and is outside every source the file tools can read. Readers accept both shapes forever:
an old entry keeps its `data_url`, a new one has a `ref`.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import logging
import mimetypes
import re
import shutil
import threading
from pathlib import Path
from typing import Callable

from src.utils.files import atomic_replace_bytes, atomic_write_text

from src.utils.logjson import log_event

logger = logging.getLogger(__name__)

MEDIA_DIR = ".chat_media"
MIGRATED_MARKER = ".migrated"
BACKUP_SUFFIX = ".bak-media"
REF_PATTERN = r"[0-9a-f]{32}\.[a-z0-9]{1,8}"
_REF_RE = re.compile(rf"^{REF_PATTERN}$")
_CHAT_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# the only types served as themselves: anything else is stored as `.bin` and served as a download (no scripts from a chat)
_TYPES = {
    "audio/webm": "weba", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/mpeg": "mp3", "audio/wav": "wav",
    "audio/x-wav": "wav", "audio/aac": "aac", "audio/flac": "flac", "audio/opus": "opus",
    "video/mp4": "mp4", "video/webm": "webm", "video/quicktime": "mov", "video/ogg": "ogv",
    "image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp",
    "application/pdf": "pdf",
}
_SERVED = {ext: mime for mime, ext in reversed(list(_TYPES.items()))}


def extension_for(mime: str) -> str:
    return _TYPES.get((mime or "").split(";", 1)[0].strip().lower(), "bin")


def mime_for(ref: str) -> str:
    return _SERVED.get(ref.rpartition(".")[2], "application/octet-stream")


def _decode(data_url: str) -> tuple[str, bytes] | None:
    """`(mime type, bytes)` of a base64 data URL, or None when it is not one that can be decoded."""
    header, _, payload = str(data_url).partition(",")
    if not header.startswith("data:") or not header.endswith(";base64"):
        return None
    try:
        return header[5:-7].split(";", 1)[0], base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        return None


class ChatMediaStore:
    """The media folder of one agent (`<agent data dir>/.chat_media`): one subfolder per chat, content-addressed files."""

    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)

    def delete_chat(self, chat_id: str) -> None:
        if _CHAT_RE.match(chat_id):
            shutil.rmtree(self.folder / chat_id, ignore_errors=True)

    def save(self, chat_id: str, data: bytes, mime: str) -> str:
        """Store the bytes (once: the name is their hash) and return the reference."""
        if not _CHAT_RE.match(chat_id):
            raise ValueError(f"invalid chat id: {chat_id!r}")
        ref = f"{hashlib.sha256(data).hexdigest()[:32]}.{extension_for(mime)}"
        target = self.folder / chat_id / ref
        if not (target.is_file() and target.stat().st_size == len(data)):
            target.parent.mkdir(parents=True, exist_ok=True)
            atomic_replace_bytes(target, data)
        return ref

    def path(self, chat_id: str, ref: str) -> Path:
        """The file of a reference of that chat; FileNotFoundError for anything else (a name outside the folder, a missing file)."""
        if not _CHAT_RE.match(chat_id) or not isinstance(ref, str) or not _REF_RE.match(ref):
            raise FileNotFoundError(ref)
        path = self.folder / chat_id / ref
        if path.is_symlink() or not path.is_file():
            raise FileNotFoundError(ref)
        return path

    def read(self, chat_id: str, ref: str) -> bytes:
        return self.path(chat_id, ref).read_bytes()

    def data_url(self, chat_id: str, entry: dict) -> str:
        """The file of a `media` entry as a data URL, whichever shape it has (inline `data_url` or a `ref`)."""
        if entry.get("data_url"):
            return entry["data_url"]
        data = self.read(chat_id, entry.get("ref", ""))
        mime = entry.get("mime_type") or mime_for(entry["ref"])
        return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"

    def externalize(self, chat_id: str, media: list) -> tuple[list, int]:
        """`(media with every inline file stored and replaced by a reference, bytes moved)`; the input is not changed.

        An entry whose data URL cannot be decoded stays as it is: nothing is ever lost to make a transcript smaller.
        """
        moved, result = 0, []
        for entry in media:
            decoded = _decode(entry["data_url"]) if isinstance(entry, dict) and entry.get("data_url") else None
            if decoded is None:
                result.append(entry)
                continue
            mime, data = decoded
            mime = entry.get("mime_type") or mime
            ref = self.save(chat_id, data, mime)
            result.append({**{k: v for k, v in entry.items() if k != "data_url"}, "mime_type": mime, "size": len(data), "ref": ref})
            moved += len(data)
        return result, moved


def _externalize_turn(store: ChatMediaStore, chat_id: str, turn: dict) -> int:
    media = turn.get("media")
    if not isinstance(media, list) or not any(isinstance(m, dict) and m.get("data_url") for m in media):
        return 0
    turn["media"], moved = store.externalize(chat_id, media)
    return moved


def migrate_chat(conversations, chat_id: str) -> int:
    """Move the inline files of one chat's transcript (and its removed-turns sidecar) to the media folder; bytes moved.

    Idempotent: a chat with nothing inline is not touched. The first rewrite of a file keeps the original beside it as
    `<file>.bak-media`. The transcript is rewritten line by line under the chat's lock into a temporary file that
    replaces it, so a crash leaves the old file; appends wait for the lock.
    """
    import json
    from tempfile import NamedTemporaryFile

    store: ChatMediaStore = conversations.media
    path = conversations._path(chat_id)
    moved = 0
    with conversations._queue_lock(chat_id):
        if not path.is_file():
            return 0
        temporary: Path | None = None
        try:
            with path.open(encoding="utf-8") as source, NamedTemporaryFile(
                "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}-", suffix=".tmp", delete=False,
            ) as out:
                temporary = Path(out.name)
                for line in source:
                    if '"data_url"' in line and '"media"' in line:
                        try:
                            turn = json.loads(line)
                        except ValueError:
                            turn = None
                        if isinstance(turn, dict):
                            got = _externalize_turn(store, chat_id, turn)
                            if got:
                                moved += got
                                line = json.dumps(turn, ensure_ascii=False) + "\n"
                    out.write(line)
            if moved:
                backup = path.with_name(path.name + BACKUP_SUFFIX)
                if not backup.exists():
                    shutil.copy2(path, backup)
                temporary.replace(path)
                temporary = None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        moved += _migrate_sidecar(conversations, chat_id)
    return moved


def _migrate_sidecar(conversations, chat_id: str) -> int:
    import json

    sidecar = conversations._removed_path(chat_id)
    try:
        text = sidecar.read_text(encoding="utf-8")
    except FileNotFoundError:
        return 0
    if '"data_url"' not in text:
        return 0
    try:
        history = json.loads(text)
    except ValueError:
        return 0
    moved = 0
    for group in history if isinstance(history, list) else []:
        for turn in group.get("turns", []) if isinstance(group, dict) else []:
            if isinstance(turn, dict):
                moved += _externalize_turn(conversations.media, chat_id, turn)
    if moved:
        backup = sidecar.with_name(sidecar.name + BACKUP_SUFFIX)
        if not backup.exists():
            shutil.copy2(sidecar, backup)
        atomic_write_text(sidecar, json.dumps(history, ensure_ascii=False) + "\n")
    return moved


def migrate_data_dir(
    data_dir: Path, *, user: str | None = None, agent: str | None = None, force: bool = False,
    skip: Callable[[str, str, str], bool] | None = None, stop: threading.Event | None = None,
) -> dict:
    """Run `migrate_chat` over every agent's chats under the data folder; `{agents, chats, files, bytes, skipped}`.

    An agent with the marker file `.chat_media/.migrated` is passed over unless `force`; the marker is written when
    every chat of the agent was handled (a chat `skip(user, agent, chat_id)` refuses, such as one with a reply running,
    keeps the marker away so the next start tries again). A chat that fails is logged and left as it was.
    """
    from src.core.sources.conversations import ConversationsSource

    totals = {"agents": 0, "chats": 0, "files": 0, "bytes": 0, "skipped": 0}
    data_dir = Path(data_dir)
    if not data_dir.is_dir():
        return totals
    for user_dir in sorted(p for p in data_dir.iterdir() if p.is_dir() and not p.name.startswith(".")):
        if user and user_dir.name != user:
            continue
        for agent_dir in sorted(p for p in user_dir.iterdir() if p.is_dir() and not p.name.startswith(".")):
            if (agent and agent_dir.name != agent) or not (agent_dir / "conversations").is_dir():
                continue
            marker = agent_dir / MEDIA_DIR / MIGRATED_MARKER
            if marker.exists() and not force:
                continue
            conversations = ConversationsSource(agent_dir / "conversations")
            complete = True
            totals["agents"] += 1
            for chat_id in conversations.chats(include_internal=True):
                if stop is not None and stop.is_set():
                    return totals
                if skip is not None and skip(user_dir.name, agent_dir.name, chat_id):
                    totals["skipped"] += 1
                    complete = False
                    continue
                try:
                    before = len(list((agent_dir / MEDIA_DIR / chat_id).glob("*"))) if (agent_dir / MEDIA_DIR / chat_id).is_dir() else 0
                    moved = migrate_chat(conversations, chat_id)
                except Exception:
                    log_event(logger, logging.WARNING, "media.chat_migration_failed", exc_info=True)
                    complete = False
                    continue
                totals["chats"] += 1
                if moved:
                    after = len(list((agent_dir / MEDIA_DIR / chat_id).glob("*")))
                    totals["files"] += max(after - before, 0)
                    totals["bytes"] += moved
            if complete:
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text("1\n", encoding="utf-8")
    return totals
