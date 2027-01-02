"""Pure validator, decoder and parser of the Git commit history wire format (see `HISTORY` in `git_project_scripts.py`).

`history_request` checks the caller's page arguments (count, skip, continuation tip) before any backend is contacted.
`decode_history` checks the nine-line envelope (header ids, skip, detached flag, size, one base64 line) and returns the header
and the raw bytes; `parse_history` turns them into one page of commit metadata: full ids, full parent ids, author display name
(never the email), author time in seconds and the subject line only (no body, patch or file name). Both are strict: any
deviation raises `GitHistoryError`, whose message is fixed text and never contains input. Text is kept exactly as Git printed it
(strict UTF-8, no replacement, no control characters other than tab in the subject, none in the name); a page with a bad
commit is an error, never silently altered.

Pages walk `--topo-order` from a fixed tip: the first page uses HEAD and reports it as `tip`; later pages send that same `tip`
back with `skip`, so commits made after the first page never shift them. The script only accepts a `tip` that is a commit
HEAD still reaches. `more` says whether commits exist beyond the page.
"""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass

from src.service.git_status import _B64, _COUNT, _OID, GitStatusError

MAX_COUNT = 200
MAX_SKIP = 9_999_999
DEFAULT_COUNT = 50


class GitHistoryError(GitStatusError):
    """The history data is malformed, truncated or over a limit."""


class HistoryTooDeep(GitHistoryError):
    """The page would start beyond `MAX_SKIP` commits: a limit, not malformed data."""


class HistoryRequestError(ValueError):
    """Invalid page arguments (a caller error, not bad Git data)."""


@dataclass(frozen=True)
class HistoryHeader:
    head_oid: str | None
    tip_oid: str  # the anchor of every page of one listing
    skip: int
    detached: bool


@dataclass(frozen=True)
class HistoryCommit:
    oid: str
    parents: tuple[str, ...]
    author: str  # display name only
    time: int  # author time, seconds since the epoch
    subject: str  # first paragraph joined on one line, no body


@dataclass(frozen=True)
class HistoryPage:
    header: HistoryHeader
    commits: tuple[HistoryCommit, ...]
    more: bool
    next_skip: int | None


_LINES = 10  # nine lines, the last one empty after the final LF
_FIELDS = 5


def _fail(what: str) -> GitHistoryError:
    return GitHistoryError(f"invalid git history data: {what}")


def history_request(count: int | None = None, skip: int | None = None, tip: str | None = None) -> tuple[int, int, str]:
    """Validated (count, skip, tip); `tip` is empty for the first page. Raises `HistoryRequestError`."""
    count = DEFAULT_COUNT if count is None else count
    skip = 0 if skip is None else skip
    tip = tip or ""
    if type(count) is not int or not 1 <= count <= MAX_COUNT:
        raise HistoryRequestError("invalid count")
    if type(skip) is not int or not 0 <= skip <= MAX_SKIP:
        raise HistoryRequestError("invalid skip")
    if not isinstance(tip, str) or (tip and not _OID.fullmatch(tip)):
        raise HistoryRequestError("invalid tip")
    if skip and not tip:
        raise HistoryRequestError("skip needs the tip of the first page")
    return count, skip, tip


def unpack_history_scope(text: str, branch: str, tip: str) -> tuple[str, str]:
    """Verify the scoped wire prefix and return the pinned tip and endpoint frame."""
    if not branch:
        return "", text
    if not isinstance(text, str):
        raise _fail("scope")
    ref_line, _, tail = text.partition("\n")
    tip_line, _, frame = tail.partition("\n")
    actual = tip_line.removeprefix("@HISTORYTIP ")
    if (ref_line != f"@HISTORYBRANCH {branch}" or not tip_line.startswith("@HISTORYTIP ")
            or not _OID.fullmatch(actual) or not actual.strip("0") or (tip and tip != actual)):
        raise _fail("scope")
    return actual, frame


def history_head_valid(head: str, detached: str, anchor: str, *, scoped: bool) -> bool:
    """A scoped read can have an unborn (but never detached and unborn) HEAD."""
    return detached in ("0", "1") and (
        (not head and scoped and detached == "0")
        or bool(_OID.fullmatch(head) and len(head) == len(anchor) and (not scoped or head.strip("0")))
    )


def decode_history(text: str, max_bytes: int, want_skip: int | None = None,
                   want_tip: str | None = None, *, history_branch: str = "") -> tuple[HistoryHeader, bytes]:
    """The header and raw bytes (at most `max_bytes`) of a `@HISTORY 1` envelope.

    With `want_skip` and `want_tip` (the validated request; tip empty for a first page) the answer must echo them: same skip and, for
    a continuation, the same tip; for a first page the tip is HEAD.
    """
    if not isinstance(text, str):
        raise _fail("envelope")
    if len(text) > ((max_bytes + 2) // 3) * 4 + 1024:
        raise _fail("too large")
    scoped_tip, text = unpack_history_scope(text, history_branch, want_tip or "")
    lines = text.split("\n")
    if len(lines) != _LINES or lines[-1] != "" or lines[0] != "@HISTORY 1" or lines[6] != "@DATA" or lines[8] != "@END":
        raise _fail("envelope")
    values = []
    for index, key in ((1, "HEADOID"), (2, "TIPOID"), (3, "SKIP"), (4, "DETACHED"), (5, "BYTES")):
        prefix = f"@{key} "
        if not lines[index].startswith(prefix):
            raise _fail("envelope")
        values.append(lines[index][len(prefix):])
    head_oid, tip_oid, skip, detached, size = values
    if (not _OID.fullmatch(tip_oid) or (history_branch and tip_oid != scoped_tip)
            or not history_head_valid(head_oid, detached, tip_oid, scoped=bool(history_branch))):
        raise _fail("object id")
    if not _COUNT.fullmatch(skip) or int(skip) > MAX_SKIP:
        raise _fail("skip")
    if not _COUNT.fullmatch(size):
        raise _fail("length")
    count = int(size)
    if count > max_bytes:
        raise _fail("too large")
    data = lines[7]
    if len(data) != ((count + 2) // 3) * 4 or not _B64.fullmatch(data):
        raise _fail("data")
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise _fail("data") from None
    if len(raw) != count or base64.b64encode(raw).decode() != data:
        raise _fail("data")
    if want_skip is not None and (int(skip) != want_skip or (want_tip and tip_oid != want_tip)):
        raise _fail("request")
    if want_skip is not None and not history_branch and not want_tip and tip_oid != head_oid:
        raise _fail("request")
    return HistoryHeader(head_oid or None, tip_oid, int(skip), detached == "1"), raw


def _text(raw: bytes, *, allow_tab: bool) -> str:
    try:
        value = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise _fail("text") from None
    for c in value:
        if (ord(c) < 32 and not (allow_tab and c == "\t")) or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF:
            raise _fail("text")
    return value


def parse_history(raw: bytes, header: HistoryHeader, count: int) -> HistoryPage:
    """One page from the raw bytes of `decode_history`; `count` is the page size that was asked for."""
    if not isinstance(raw, bytes) or type(count) is not int or not 1 <= count <= MAX_COUNT:
        raise _fail("data")
    tokens = raw.split(b"\0")
    if tokens.pop() != b"" or len(tokens) % _FIELDS or len(tokens) // _FIELDS > count + 1:
        raise _fail("record")
    width = len(header.tip_oid)
    commits = []
    for i in range(0, len(tokens), _FIELDS):
        oid_raw, parents_raw, name_raw, time_raw, subject_raw = tokens[i:i + _FIELDS]
        try:
            oid, parents_text, time_text = (t.decode("ascii") for t in (oid_raw, parents_raw, time_raw))
        except UnicodeDecodeError:
            raise _fail("record") from None
        parents = tuple(parents_text.split(" ")) if parents_text else ()
        if not _OID.fullmatch(oid) or len(oid) != width or any(len(p) != width or not _OID.fullmatch(p) for p in parents):
            raise _fail("object id")
        if len(set(parents)) != len(parents) or not _COUNT.fullmatch(time_text):
            raise _fail("record")
        commits.append(HistoryCommit(oid, parents, _text(name_raw, allow_tab=False), int(time_text),
                                     _text(subject_raw, allow_tab=True)))
    if len({c.oid for c in commits}) != len(commits):
        raise _fail("record")
    more = len(commits) > count
    page = tuple(commits[:count])
    if header.skip == 0 and page and page[0].oid != header.tip_oid:
        raise _fail("record")
    next_skip = header.skip + count if more else None
    if next_skip is not None and next_skip > MAX_SKIP:
        raise HistoryTooDeep("git history is too deep to page further")
    return HistoryPage(header, page, more, next_skip)
