"""Pure decoder of the single-file Git diff wire frames (see the `*_FILE_DIFF` scripts in `git_project_scripts.py`).

One strict function, `decode_file_diff(text, kind, ...)`, for the five internal frames: `staged` (`@STAGEDDIFF`, with the pinned `@HEADOID`), `unstaged`
(`@UNSTAGEDDIFF`), `net` (`@NETDIFF`), `branch` (`@BRANCHDIFF`) and `commit` (`@COMMITFILEDIFF`). It checks the envelope
(exact lines in the exact order), every field against the request the caller made (branch name, commit id, parent index, pinned
HEAD), the object ids (one width, never all zeros), the modes (regular files only: 100644 or 100755), the declared and the real
size, the canonical base64 payload and the patch itself (`parse_file_diff`). It never uses a path from the answer, and the result
keeps the parsed hunks but not the raw patch. `@CHANGED 0` must have an empty payload and equal sides, `@CHANGED 1` a real
change; a root commit takes no parent selector, has an empty old side and is compared with the empty tree; an addition is not
valid anywhere else, except when the caller names it (`change`, `staged`, `branch` and non-root `commit` only): `"A"` or `"D"` is a plain
addition (empty old side) or deletion (empty new side) of a regular file, always changed, with a patch that carries exactly the
matching `new file mode`/`deleted file mode` line and only added/deleted lines. Any deviation raises `GitFileDiffError` (over a size limit: `FileDiffTooLarge`), whose message is fixed text
and never contains input. A request that is itself invalid raises `ValueError` (`CommitRequestError` for the commit arguments).
"""
from __future__ import annotations

import base64
import binascii
import dataclasses
import re
from dataclasses import dataclass

from src.service.git_commit import EMPTY_TREES, MAX_PARENT, commit_request
from src.service.git_diff import MAX_PATCH_BYTES, DiffTooLarge, FileDiff, GitDiffError, parse_file_diff
from src.service.git_history import GitHistoryError, history_head_valid, unpack_history_scope
from src.service.git_status import _B64, _COUNT, _MODE, _OID, GitStatusError

_ZERO = re.compile(r"0+")
_REGULAR = ("100644", "100755")
_HEADS = "refs/heads/"
# kind -> (first line, the fields before @CHANGED in order)
_FRAMES = {
    "staged": ("@STAGEDDIFF 1", ("HEADOID", "OLDMODE", "NEWMODE", "OLDOID", "NEWOID", "OLDPATH")),
    "unstaged": ("@UNSTAGEDDIFF 1", ("HEADOID", "INDEXMODE", "INDEXOID", "OLDPATH")),
    "net": ("@NETDIFF 1", ("HEADOID", "OLDMODE", "OLDOID", "INDEXMODE", "INDEXOID", "OLDPATH")),
    "branch": ("@BRANCHDIFF 1", ("REF", "REFOID", "HEADOID", "BASEOID", "OLDMODE", "NEWMODE", "OLDOID", "NEWOID", "OLDPATH")),
    "commit": ("@COMMITFILEDIFF 1", ("HEADOID", "COMMITOID", "PARENTS", "PARENT", "BASEOID", "OLDMODE", "NEWMODE", "OLDOID", "NEWOID", "OLDPATH")),
}
_TEXT_MARGIN = 4096 + 130 * MAX_PARENT  # fixed lines, a reference and up to MAX_PARENT parent ids


class GitFileDiffError(GitStatusError):
    """The file diff data is malformed or inconsistent with the request."""


class FileDiffTooLarge(GitFileDiffError):
    """The answer is bigger than allowed: a size limit, not malformed data."""


@dataclass(frozen=True)
class GitFileDiff:
    kind: str
    changed: bool
    diff: FileDiff | None  # parsed hunks, never the raw patch; None when nothing changed
    old_mode: str | None = None  # None where the frame has no such side (and for an addition)
    new_mode: str | None = None  # None for `unstaged` and `net`: the working tree is not hashed, its id and mode are unknown
    old_oid: str | None = None  # `unstaged`: the index blob; `net`: the HEAD blob
    new_oid: str | None = None
    head_oid: str | None = None
    ref: str | None = None  # branch name without `refs/heads/`
    ref_oid: str | None = None
    base_oid: str | None = None  # `branch`: the merge base; `commit`: the selected parent, or the empty tree
    commit_oid: str | None = None
    parent: int | None = None  # 1-based index of the parent compared against, None for a root commit
    change: str | None = None  # "A", "D" or "R" when the caller classified the file as an addition, deletion or rename, else None
    old_path: str | None = None  # the rename origin the frame and the patch confirmed (`change` "R"), else None
    detached: bool | None = None  # reported only for branch-scoped commit diffs


def _fail(what: str) -> GitFileDiffError:
    return GitFileDiffError(f"invalid git file diff: {what}")


def _oids(*values: str, width: int | None = None) -> None:
    if not all(_OID.fullmatch(v) and not _ZERO.fullmatch(v) for v in values) or len({len(v) for v in values}) != 1:
        raise _fail("object id")
    if width is not None and len(values[0]) != width:
        raise _fail("object id")


def _mode(value: str) -> str:
    if not _MODE.fullmatch(value) or value not in _REGULAR:
        raise _fail("mode")
    return value


def _payload(data: str, count: int) -> bytes:
    if len(data) != ((count + 2) // 3) * 4 or not _B64.fullmatch(data):
        raise _fail("data")
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise _fail("data") from None
    if len(raw) != count or base64.b64encode(raw).decode() != data:
        raise _fail("data")
    return raw


def decode_file_diff(text: str, kind: str, *, ref: str | None = None, commit: str | None = None, parent: int | None = None,
                     head_oid: str | None = None, max_bytes: int = MAX_PATCH_BYTES, change: str | None = None,
                     old_path: str | None = None, path: str | None = None, history_branch: str = "",
                     history_tip: str = "", pinned_detached: bool | None = None) -> GitFileDiff:
    """The decoded frame of `kind`. `ref` (branch) and `commit` (commit) are required for their kind and rejected for the
    others; `parent` is the 1-based selector of a commit (None: the default); `head_oid` is the pinned HEAD when the caller
    knows it (`net`, `branch`, `commit`); `max_bytes` bounds the raw patch (at most `MAX_PATCH_BYTES`); `change` (`"A"`, `"D"` or
    None) is the addition, deletion or (`"R"`, `staged`, `branch` and non-root `commit` only, with the `old_path` and the new `path` the caller
    requested) rename the caller already classified."""
    if kind not in _FRAMES:
        raise _fail("kind")
    if type(max_bytes) is not int or not 0 <= max_bytes <= MAX_PATCH_BYTES:
        raise _fail("limit")
    if (ref is not None) != (kind == "branch") or (commit is not None) != (kind == "commit") or (parent is not None and kind != "commit"):
        raise _fail("request")
    if change not in (None, "A", "D", "R") or (change is not None and kind not in ("staged", "unstaged", "net", "branch", "commit")):
        raise _fail("request")
    if change == "R":
        if kind not in ("staged", "unstaged", "net", "branch", "commit") or not all(isinstance(v, str) and v for v in (old_path, path)) or old_path == path:
            raise _fail("request")
    elif old_path is not None or path is not None:
        raise _fail("request")
    if head_oid is not None and (not isinstance(head_oid, str) or not _OID.fullmatch(head_oid)):
        raise _fail("request")
    if kind == "branch":
        if not isinstance(ref, str) or not ref or ref.startswith("-") or any(ord(c) < 32 or ord(c) == 127 for c in ref):
            raise _fail("request")
    if kind == "commit":
        commit, parent = commit_request(commit, parent)
    if not isinstance(text, str):
        raise _fail("envelope")
    if len(text) > ((max_bytes + 2) // 3) * 4 + _TEXT_MARGIN:
        raise FileDiffTooLarge("git file diff is too large")
    try:
        scoped_tip, text = unpack_history_scope(text, history_branch, history_tip)
    except GitHistoryError:
        raise _fail("scope") from None
    if history_branch and (kind != "commit" or not history_tip or len(scoped_tip) != len(commit)):
        raise _fail("scope")
    first, keys = _FRAMES[kind]
    if history_branch:
        keys = ("DETACHED", *keys)
    lines = text.split("\n")
    if len(lines) != len(keys) + 7 or lines[-1] != "" or lines[0] != first or lines[-2] != "@END" or lines[-4] != "@DATA":
        raise _fail("envelope")
    values: dict[str, str] = {}
    for line, key in zip(lines[1:], (*keys, "CHANGED", "BYTES")):
        prefix = f"@{key} "
        if not line.startswith(prefix):
            raise _fail("envelope")
        values[key] = line[len(prefix):]
    if values["CHANGED"] not in ("0", "1"):
        raise _fail("changed")
    changed = values["CHANGED"] == "1"
    if not _COUNT.fullmatch(values["BYTES"]):
        raise _fail("length")
    count = int(values["BYTES"])
    if count > max_bytes:
        raise FileDiffTooLarge("git file diff is too large")
    # a staged addition or rename destination seen from the index: a modification, or a deletion
    added = kind == "unstaged" and change in ("A", "R")
    origin = old_path if change == "R" else None
    if (values["OLDPATH"] if "OLDPATH" in values else "") != (origin or ""):
        raise _fail("old path")
    if added:
        change = None
    detached = None
    if history_branch:
        if not history_head_valid(values["HEADOID"], values["DETACHED"], commit, scoped=True):
            raise _fail("head")
        detached = values["DETACHED"] == "1"
        if pinned_detached is not None and (detached != pinned_detached or (values["HEADOID"] or None) != head_oid):
            raise _fail("head")
    result = dataclasses.replace(_fields(kind, values, ref, commit, parent, head_oid, change),
                                 change=change, old_path=origin, detached=detached)
    raw = _payload(lines[-3], count)
    two_sided = kind in ("staged", "branch", "commit")
    if change is not None and not changed and not (kind == "net" and change == "A"):  # an addition removed from disk is empty
        raise _fail("unchanged")
    if not changed:
        if count or lines[-3] or (two_sided and (result.old_mode, result.old_oid) != (result.new_mode, result.new_oid)):
            raise _fail("unchanged")
        if two_sided and result.old_oid is None:
            raise _fail("unchanged")
        return result
    renamed = change == "R"  # never for unstaged: its patch is against the index, so it holds no rename
    if not count or (two_sided and not renamed and result.old_oid is not None and (result.old_mode, result.old_oid) == (result.new_mode, result.new_oid)):
        raise _fail("changed")
    try:
        diff = parse_file_diff(raw)
    except DiffTooLarge:
        raise FileDiffTooLarge("git file diff is too large") from None
    except GitDiffError:
        raise _fail("patch") from None
    if diff.submodule:
        raise _fail("patch")
    if added:  # gone from the working tree after it was staged: the index entry is deleted; otherwise a plain change
        head = raw.split(b"\n", 3)
        line = head[1] if len(head) > 1 else b""
        if line.startswith(b"deleted file mode "):
            change = "D"
            result = dataclasses.replace(result, change="D")
        elif line.startswith((b"new file mode ", b"similarity ", b"rename ", b"copy ")):
            raise _fail("patch")
    if renamed:
        _renamed(raw, diff, result, old_path, path)
    elif change is not None:
        _one_sided(raw, diff, change, result)
    elif two_sided and result.old_oid is not None:
        if result.old_oid == result.new_oid:  # mode only: no content in the patch
            if diff.hunks or diff.binary:
                raise _fail("patch")
        elif not diff.hunks and not diff.binary:  # the content differs, so the patch must say how
            raise _fail("patch")
    return dataclasses.replace(result, diff=dataclasses.replace(diff, patch=None))


def _quoted(name: str) -> str:
    """The way Git writes a path in a header line: bare, or in double quotes when it holds a quote or a backslash."""
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"' if '"' in name or "\\" in name else name


_SIMILARITY = re.compile(rb"similarity index ([0-9]{1,3})%\Z")


def _renamed(raw: bytes, diff: FileDiff, result: GitFileDiff, old_path: str, path: str) -> None:
    """A rename patch: exactly the requested origin and destination in its header, a similarity that matches the ids (100 only
    for identical content, which has no hunks), no copy and no creation or deletion."""
    rows = raw.split(b"\n")
    end = next((i for i, r in enumerate(rows) if r.startswith((b"--- ", b"@@", b"Binary files "))), len(rows))
    head = rows[:end]
    names = [rows[i] for i in range(len(head)) if rows[i].startswith((b"rename from ", b"rename to "))]
    sims = [_SIMILARITY.match(r) for r in head if r.startswith(b"similarity index ")]
    if (not head or not head[0].startswith(b"diff --git ") or len(sims) != 1 or sims[0] is None
            or names != [f"rename from {_quoted(old_path)}".encode(), f"rename to {_quoted(path)}".encode()]
            or any(r.startswith((b"copy ", b"new file mode ", b"deleted file mode ")) for r in head)):
        raise _fail("patch")
    # `net` does not know the working tree id: there the similarity alone says whether the content is identical
    identical = int(sims[0][1]) == 100 if result.new_oid is None else result.old_oid == result.new_oid
    if (int(sims[0][1]) == 100) != identical or int(sims[0][1]) > 100 or (identical and (diff.hunks or diff.binary)):
        raise _fail("patch")
    if not identical and not diff.hunks and not diff.binary:
        raise _fail("patch")


def _one_sided(raw: bytes, diff: FileDiff, change: str, result: GitFileDiff) -> None:
    """An addition (`A`) or deletion (`D`) patch: the matching mode line and no line of the other side."""
    mode = result.new_mode if change == "A" else result.old_mode
    header = ("new file mode " if change == "A" else "deleted file mode ") + (mode or "")
    head = raw.split(b"\n", 3)
    line = head[1].decode("utf-8", "replace") if len(head) > 1 else ""
    if result.kind == "net" and change == "A":  # the mode is the working tree's, which the frame does not carry: regular only
        ok = line in ("new file mode 100644", "new file mode 100755")
    else:
        ok = line == header
    if len(head) < 3 or not head[0].startswith(b"diff --git ") or not ok:
        raise _fail("patch")
    if result.kind == "net" and change == "D":  # the patch must be of the HEAD blob the frame names
        match = re.fullmatch(rb"index ([0-9a-f]+)\.\.0+", head[2])
        if not match or not (result.old_oid or "").startswith(match.group(1).decode()):
            raise _fail("patch")
    own = "added" if change == "A" else "deleted"
    for hunk in diff.hunks:
        if (hunk.old_count if change == "A" else hunk.new_count) or any(line.kind != own for line in hunk.lines):
            raise _fail("patch")


def _sides(v: dict[str, str], change: str | None) -> tuple[str | None, str | None, str | None, str | None]:
    """(old mode, new mode, old oid, new oid) of a two-sided frame; an addition has no old side, a deletion no new side."""
    gone = ("OLDMODE", "OLDOID") if change == "A" else ("NEWMODE", "NEWOID") if change == "D" else ()
    if any(v[k] != "" for k in gone):
        raise _fail("sides")
    return (None if change == "A" else _mode(v["OLDMODE"]), None if change == "D" else _mode(v["NEWMODE"]),
            None if change == "A" else v["OLDOID"], None if change == "D" else v["NEWOID"])


def _fields(kind: str, v: dict[str, str], ref: str | None, commit: str | None, parent: int | None,
            head_oid: str | None, change: str | None = None) -> GitFileDiff:
    """The request-bound fields of the frame as a result without a diff."""
    if kind == "staged":
        old_mode, new_mode, old_oid, new_oid = _sides(v, change)
        _oids(v["HEADOID"], *(o for o in (old_oid, new_oid) if o is not None))
        if head_oid is not None and v["HEADOID"] != head_oid:
            raise _fail("head")
        return GitFileDiff(kind, v["CHANGED"] == "1", None, old_mode, new_mode, old_oid, new_oid, v["HEADOID"])
    if kind == "unstaged":
        _oids(v["HEADOID"], v["INDEXOID"])
        if head_oid is not None and v["HEADOID"] != head_oid:
            raise _fail("head")
        # the old side is the index entry; the working tree is never hashed, so its id and mode are not known
        return GitFileDiff(kind, v["CHANGED"] == "1", None, _mode(v["INDEXMODE"]), None, v["INDEXOID"], None, v["HEADOID"])
    if kind == "net":
        if change == "A":  # a staged addition: nothing in HEAD, the index entry exists (validated, never exposed)
            if v["OLDMODE"] != "" or v["OLDOID"] != "" or v["INDEXMODE"] == "" or v["INDEXOID"] == "":
                raise _fail("sides")
            old_mode = old_oid = None
            _oids(v["HEADOID"], v["INDEXOID"])
            _mode(v["INDEXMODE"])
        else:
            old_mode, old_oid = _mode(v["OLDMODE"]), v["OLDOID"]  # the blob of HEAD, not the index entry
            if change == "D" and v["INDEXMODE"] == "" and v["INDEXOID"] == "":  # staged away: no index entry
                _oids(v["HEADOID"], old_oid)
            else:
                _oids(v["HEADOID"], old_oid, v["INDEXOID"])
                _mode(v["INDEXMODE"])
        if head_oid is not None and v["HEADOID"] != head_oid:
            raise _fail("head")
        # the old side is the HEAD blob; the index entry is only validated, and the working tree is never hashed
        return GitFileDiff(kind, v["CHANGED"] == "1", None, old_mode, None, old_oid, None, v["HEADOID"])
    if kind == "branch":
        full = v["REF"]
        if not full.startswith(_HEADS) or full[len(_HEADS):] != ref:
            raise _fail("reference")
        old_mode, new_mode, old_oid, new_oid = _sides(v, change)
        _oids(v["REFOID"], v["HEADOID"], v["BASEOID"], *(o for o in (old_oid, new_oid) if o is not None))
        if head_oid is not None and v["HEADOID"] != head_oid:
            raise _fail("head")
        return GitFileDiff(kind, v["CHANGED"] == "1", None, old_mode, new_mode, old_oid, new_oid,
                           v["HEADOID"], ref, v["REFOID"], v["BASEOID"])
    # commit
    width = len(commit)
    if v["HEADOID"] or "DETACHED" not in v:
        _oids(v["HEADOID"], width=width)
    _oids(v["COMMITOID"], width=width)
    if v["COMMITOID"] != commit:
        raise _fail("commit")
    if head_oid is not None and v["HEADOID"] != head_oid:
        raise _fail("head")
    parents = v["PARENTS"].split(" ") if v["PARENTS"] else []
    if len(parents) > MAX_PARENT or len(set(parents)) != len(parents):
        raise _fail("parents")
    if parents:
        _oids(*parents, width=width)
    root = not parents
    if root:
        if change is not None or parent is not None or v["PARENT"] != "" or v["BASEOID"] != EMPTY_TREES.get(width):
            raise _fail("parent")
        if v["OLDMODE"] != "" or v["OLDOID"] != "":
            raise _fail("parent")
        chosen = old_mode = old_oid = None
        if v["CHANGED"] != "1":
            raise _fail("unchanged")  # an addition always changes
        new_mode, new_oid = _mode(v["NEWMODE"]), v["NEWOID"]
    else:
        if not _COUNT.fullmatch(v["PARENT"]) or v["PARENT"].startswith("0"):
            raise _fail("parent")
        chosen = int(v["PARENT"])
        if chosen != (1 if parent is None else parent) or chosen > len(parents) or v["BASEOID"] != parents[chosen - 1]:
            raise _fail("parent")
        old_mode, new_mode, old_oid, new_oid = _sides(v, change)
        if old_oid is not None:
            _oids(old_oid, width=width)
    if new_oid is not None:
        _oids(new_oid, width=width)
    return GitFileDiff(kind, v["CHANGED"] == "1", None, old_mode, new_mode, old_oid, new_oid, v["HEADOID"] or None,
                       None, None, v["BASEOID"], commit, chosen)


def decode_staged_compare(text: str, max_bytes: int) -> tuple[str, str, bytes]:
    """(HEAD id, index fingerprint, raw bytes) of a `@STAGEDCOMPARE 1` envelope (see `STAGED_COMPARE`)."""
    if not isinstance(text, str) or len(text) > ((max_bytes + 2) // 3) * 4 + 1024:
        raise _fail("envelope")
    lines = text.split("\n")
    if len(lines) != 8 or lines[-1] != "" or lines[0] != "@STAGEDCOMPARE 1" or lines[4] != "@DATA" or lines[6] != "@END":
        raise _fail("envelope")
    values = []
    for line, key in zip(lines[1:4], ("HEADOID", "INDEXFP", "BYTES")):
        if not line.startswith(f"@{key} "):
            raise _fail("envelope")
        values.append(line[len(key) + 2:])
    head, fingerprint, size = values
    _oids(head, fingerprint)
    if not _COUNT.fullmatch(size) or int(size) > max_bytes:
        raise _fail("length")
    return head, fingerprint, _payload(lines[5], int(size))
