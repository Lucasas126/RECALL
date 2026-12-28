"""Per-user ChatGPT credential file: path guard, locking and atomic 0600 writes.

Each user's tokens live in `<CONFIG_DIR>/<user_id>/chatgpt/credentials.json`. There is no shared login: a user id
that is not a safe single path segment, or a folder that resolves outside the user's own config folder, is refused.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterator

from src.config import settings
from src.providers.provider import ProviderUnavailable
from src.utils.files import exclusive_file_lock

_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
FOLDER = "chatgpt"
FILE = "credentials.json"
LOCK_FILE = "credentials.lock"


_USER_TEMPLATES = {
    "chatgpt_not_signed_in": "Your ChatGPT sign-in is missing or has expired. Sign in again in Settings > Providers.",
    "chatgpt_quota": "The ChatGPT plan's usage limit is reached. Wait for it to reset, or choose another model.",
    "chatgpt_unreachable": "ChatGPT could not be reached. Try again in a moment.",
}


class ChatGPTUnavailable(ProviderUnavailable):
    """The ChatGPT subscription cannot be used: not signed in, expired, or not allowed. `code` is stable."""

    code = "chatgpt_unavailable"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message, code=code or None, user_template=_USER_TEMPLATES.get(code or self.code))


@dataclass(frozen=True)
class ChatGPTCredentials:
    """What the provider needs for one request. `expires_at` is a unix time (0 when unknown)."""

    access_token: str
    account_id: str
    refresh_token: str = ""
    plan: str = ""
    expires_at: float = 0.0
    last_refresh: float = 0.0

    def __repr__(self) -> str:  # never leak tokens through logs or tracebacks
        return f"ChatGPTCredentials(account_id={self.account_id!r}, plan={self.plan!r}, expires_at={self.expires_at})"


def login_dir(user_id: str | None) -> Path:
    """The user's own ChatGPT folder; raises ChatGPTUnavailable for an unsafe id or a path that escapes it."""
    if not user_id or not _SAFE_ID.match(user_id):
        raise _refused()
    base = (settings.CONFIG_DIR / user_id).resolve()
    target = (base / FOLDER).resolve()
    if target == base or not target.is_relative_to(base):
        raise _refused()
    return target


def _refused() -> ChatGPTUnavailable:
    return ChatGPTUnavailable("ChatGPT sign-in is not available for this user.", code="chatgpt_no_own_login")


def credentials_path(user_id: str | None) -> Path:
    return login_dir(user_id) / FILE


_thread_locks: dict[str, threading.Lock] = {}
_registry = threading.Lock()


@contextmanager
def user_lock(user_id: str | None) -> Iterator[None]:
    """Serialize read-modify-write of one user's credentials across threads and processes."""
    folder = login_dir(user_id)
    with _registry:
        thread_lock = _thread_locks.setdefault(str(folder), threading.Lock())
    with thread_lock:
        folder.mkdir(parents=True, exist_ok=True)
        with exclusive_file_lock(folder / LOCK_FILE):
            yield


def load(user_id: str | None) -> ChatGPTCredentials | None:
    """The stored credentials, or None when the user never signed in (or signed out)."""
    path = credentials_path(user_id)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise ChatGPTUnavailable(
            "The saved ChatGPT sign-in is unreadable. Sign in again.", code="chatgpt_not_signed_in") from exc
    if not isinstance(data, dict) or not isinstance(data.get("access_token"), str) or not data["access_token"]:
        raise ChatGPTUnavailable("The saved ChatGPT sign-in is invalid. Sign in again.", code="chatgpt_not_signed_in")
    fields = ChatGPTCredentials.__dataclass_fields__
    return ChatGPTCredentials(**{k: v for k, v in data.items() if k in fields})


def save(user_id: str | None, credentials: ChatGPTCredentials) -> None:
    """Atomically write the credentials (tmp file + rename) with mode 0600."""
    folder = login_dir(user_id)
    folder.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".credentials-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o600)
            json.dump(asdict(credentials), handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, folder / FILE)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def remove(user_id: str | None) -> None:
    with user_lock(user_id):
        (login_dir(user_id) / FILE).unlink(missing_ok=True)
