"""Read-only discovery of one Git project on a terminal backend (logic behind `/api/files/git/project`).

Three audited backend runs, each only after the previous answer was checked here (see `git_project_scripts.py`):
1. the canonical project root and its Git directory, resolved without starting Git, must lie inside the backend's working
   folder and not be protected;
2. the common directory (linked worktrees) gets the same checks, plus the link back from the worktree;
3. only then Git runs, pinned to those directories, for the HEAD and `refs/heads`; worktrees are read from the common
   directory's own records, and any worktree outside the working folder, missing or protected is only counted.
Anything ambiguous (symlinked `.git`, odd gitfile, alternates, control characters, partial records, cut output) is refused.
Nothing is written; user and system Git configuration, hooks, pager, prompts and lazy fetch are off.
"""
from __future__ import annotations

import hashlib
import json
import posixpath
import re

from src.config.settings import FILE_PANEL
from src.service.files import FileError, clean_path
from src.service.git_compare import CompareHeader, CompareTooLarge, GitCompareError, decode_compare, parse_compare
from src.service.git_commit import CommitRequestError, GitCommitError, commit_request, decode_commit
from src.service.git_history import (GitHistoryError, HistoryRequestError, HistoryTooDeep, decode_history,
                                     history_request, parse_history)
from src.service.git_diff import MAX_PATCH_BYTES
from src.service.git_file_diff import FileDiffTooLarge, GitFileDiffError, decode_file_diff, decode_staged_compare
from src.service.git_project_scripts import (BRANCH_FILE_DIFF, COMMIT_DIFF, COMMIT_FILE_DIFF, COMMON, COMPARE_DIFF, HISTORY, NET_FILE_DIFF,
                                             READ, ROOT, STAGED_COMPARE, STAGED_FILE_DIFF, STATUS, STATUS_FILE, UNSTAGED_FILE_DIFF, VERIFY, assign)
from src.service.git_status import GitStatusError, StatusTooLarge, decode_envelope, parse_status

STATUS_MAX_ENTRIES = 5000  # records of one status answer
STATUS_RAW_LIMIT = 192 * 1024  # bytes of raw `git status`; the wire form is base64, 4/3 of it plus a short envelope
_HEADS = "refs/heads/"
_SHA = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_ERRORS = {
    3: (404, "not found", "not_found"),
    5: (403, "outside the authorized folder", "outside_authorized_folder"),
    6: (400, "not a git repository", "not_git_repository"),
    7: (400, "select the project root folder", "not_project_root"),
    8: (403, "outside the authorized folder", "outside_authorized_folder"),
    9: (400, "unsupported repository layout", "unsupported_layout"),
    10: (404, "git is not available on this backend", "git_unavailable"),
}


def _unsupported() -> FileError:
    return FileError(400, "unsupported repository layout", code="unsupported_layout")


def _inside(path: str, base: str) -> bool:
    return base == "/" or path == base or path.startswith(base + "/")


def _stage(panel, session, tool: str, display: str, script: str) -> str:
    result = panel._run(session, tool, display, script)
    if result.exit_code != 0:
        status, message, code = _ERRORS.get(result.exit_code, (400, "cannot read the project", "git_failed"))
        raise FileError(status, message, code=code)
    if getattr(result, "truncated", False):
        raise _unsupported()
    return result.stdout


def _fields(out: str, names: tuple[str, ...]) -> dict[str, str]:
    """`@NAME value` lines, exactly the expected names once each."""
    found: dict[str, str] = {}
    for line in out.split("\n"):
        if not line:
            continue
        key, _, value = line.partition(" ")
        if not key.startswith("@") or key[1:] not in names or key[1:] in found:
            raise _unsupported()
        found[key[1:]] = value
    if set(found) != set(names):
        raise _unsupported()
    return found


def _guard(session, base: str, *paths: str) -> None:
    """Refuse an absolute path outside the working folder or a protected one, naming nothing."""
    protected = session.protected()
    for path in paths:
        if not path.startswith("/") or not _inside(path, base):
            raise FileError(403, "outside the authorized folder", code="outside_authorized_folder")
        rel = "." if path == base else posixpath.relpath(path, base)
        if protected is not None and any(protected.reason(c, session.local_cwd()) is not None for c in (rel, path)):
            raise FileError(403, "protected path", code="protected_path")


def _head(line: str) -> tuple[str, str | None]:
    """('ref', branch) or ('sha', commit) for the first line of a HEAD file."""
    if line.startswith("ref: " + _HEADS) and len(line) > len("ref: " + _HEADS):
        return "ref", line[len("ref: " + _HEADS):]
    if _SHA.match(line):
        return "sha", line
    raise _unsupported()


def _state(line: str, branches: dict[str, str], more: bool) -> tuple[str, str | None, str | None]:
    """(state, branch, commit) of a worktree from its HEAD file and the branch -> commit map."""
    kind, value = _head(line)
    if kind == "sha":
        return "detached", None, value
    if value in branches:
        return "branch", value, branches[value]
    return ("branch", value, None) if more else ("unborn", value, None)


def _scope(panel, root: str, path: str) -> tuple[str, object, str, str, str, str, str, str]:
    """Authorize and resolve a project folder: (path, session, base, project, gitdir, common, linked, scope).

    The grant, the protected folder and the two audited backend stages (`ROOT`, `COMMON`) with their checks, in that order;
    `scope` is the assignment text every later script starts with. Shared by discovery and status.
    """
    path = clean_path(path)
    session = panel.backend_session(root)
    panel._protected(session, path)
    first = _fields(_stage(panel, session, "file_panel_git_root", f"git project {path or '.'}",
                           assign(f=("./" + path) if path.startswith("-") else (path or ".")) + ROOT), ("BASE", "ROOT", "GITDIR"))
    base, project, gitdir = first["BASE"], first["ROOT"], first["GITDIR"]
    _guard(session, base, project, gitdir)
    scope = assign(base=base, root=project, gitdir=gitdir)
    second = _fields(_stage(panel, session, "file_panel_git_common", "git project common", scope + COMMON), ("COMMON", "LINKED"))
    common, linked = second["COMMON"], second["LINKED"]
    if linked not in ("0", "1"):
        raise _unsupported()
    _guard(session, base, common)
    return path, session, base, project, gitdir, common, linked, scope


def discover(panel, root: str, path: str) -> dict:
    """HEAD, local branches and linked worktrees of the project folder `path` of backend root `root`."""
    limit = int(FILE_PANEL.max_entries)
    path, session, base, project, _, common, linked, scope = _scope(panel, root, path)

    script = scope + assign(common=common, linked=linked, limit=limit) + READ
    out = _stage(panel, session, "file_panel_git_read", "git project read", script)
    return _assemble(panel, session, root, path, (base, project, common, scope), out, limit)


def _permitted(session, protected, path: str, base: str) -> bool:
    """True for a normalized absolute folder inside the working folder that is not protected (nothing was opened yet)."""
    if not path.startswith("/") or posixpath.normpath(path) != path or not _inside(path, base):
        return False
    if any(ord(c) < 32 or ord(c) == 127 for c in path):
        return False
    rel = "." if path == base else posixpath.relpath(path, base)
    return protected is None or all(protected.reason(c, session.local_cwd()) is None for c in (rel, path))


def _verify(panel, session, scope: str, common: str, cands: list) -> set[str]:
    """The candidate folders whose own real path and back link check out, decided on the backend over validated folders only."""
    if not cands:
        return set()
    pairs = "\n".join(f"{rec}\t{real}" for real, rec, _, _ in cands)
    out = _stage(panel, session, "file_panel_git_verify", "git project verify", scope + assign(common=common, pairs=pairs) + VERIFY)
    ok = set()
    for line in out.split("\n"):
        if line:
            tag, _, folder = line.partition("\t")
            if tag != "ok" or folder not in {c[0] for c in cands}:
                raise _unsupported()
            ok.add(folder)
    return ok


def _sections(out: str) -> tuple[dict[str, str], list[str], list[str], bool]:
    meta: dict[str, str] = {}
    branches: list[str] = []
    trees: list[str] = []
    more = False
    target: list[str] | None = None
    for line in out.split("\n"):
        if not line:
            continue
        if line == "@BRANCHES":
            target = branches
        elif line == "@WORKTREES":
            target = trees
        elif line == "@MORE" and target is trees:
            more = True
        elif line.startswith(("@REF", "@HEAD")) and target is None:
            key, _, value = line.partition(" ")
            if key[1:] in meta:
                raise _unsupported()
            meta[key[1:]] = value
        elif target is not None:
            target.append(line)
        else:
            raise _unsupported()
    if target is not trees or set(meta) != {"REF", "HEAD"}:
        raise _unsupported()
    return meta, branches, trees, more


def _assemble(panel, session, root: str, path: str, where: tuple, out: str, limit: int) -> dict:
    base, project, common, scope = where
    meta, lines, trees, more = _sections(out)
    truncated = more
    branch_list: list[tuple[str, str]] = []
    for line in lines:
        name, tab, sha = line.partition("\t")
        if not tab or not name.startswith(_HEADS) or not _SHA.match(sha):
            raise _unsupported()
        branch_list.append((name[len(_HEADS):], sha))
    if len(branch_list) > limit:
        branch_list, truncated = branch_list[:limit], True
    commits = dict(branch_list)
    branches_cut = len(lines) > limit

    ref, commit = meta["REF"], meta["HEAD"]
    if commit and not _SHA.match(commit):
        raise _unsupported()
    if ref and not ref.startswith(_HEADS):
        raise _unsupported()
    current = ref[len(_HEADS):] if ref else None
    head_state = "detached" if not ref else ("branch" if commit else "unborn")

    protected = session.protected()
    cands: list[tuple[str, str, bool, str]] = []  # (folder, record, locked, HEAD line)
    hidden = 0
    for line in trees:
        parts = line.split("\t")
        if parts[0] == "M" and len(parts) == 4:
            real, rec, locked, headline = parts[1], "-", False, parts[2]
        elif parts[0] == "W" and len(parts) == 5 and parts[2] in ("0", "1") and parts[4].startswith("/"):
            real, rec, locked, headline = parts[1], parts[4], parts[2] == "1", parts[3]
        else:
            raise _unsupported()
        _state(headline, commits, branches_cut)  # a malformed HEAD line refuses the whole answer
        if not _permitted(session, protected, real, base):
            hidden += 1
            continue
        cands.append((real, rec, locked, headline))
    verified = _verify(panel, session, scope, common, cands)
    worktrees: list[dict] = []
    for real, rec, locked, headline in cands:
        if real not in verified:
            hidden += 1
            continue
        state, branch, sha = _state(headline, commits, branches_cut)
        rel = "." if real == base else posixpath.relpath(real, base)
        worktrees.append({"path": "" if rel == "." else rel, "head": sha, "branch": branch, "state": state,
                          "current": real == project, "locked": locked})
    if len(worktrees) > limit:
        worktrees, truncated = worktrees[:limit], True
    holders = {w["branch"]: w["path"] for w in reversed(worktrees) if w["branch"]}
    branches = [{"name": n, "commit": s, "current": n == current, "worktree": holders.get(n)} for n, s in branch_list]
    return {
        "root": root, "path": path, "head": {"state": head_state, "branch": current, "commit": commit or None},
        "branches": branches, "worktrees": worktrees, "hidden_worktrees": hidden, "truncated": truncated,
    }


_STATUS_ERRORS = {
    12: (413, "the status is too large", "status_too_large"),
    13: (400, "partial clones are not supported", "partial_clone_unsupported"),
}


def _hider(session, project: str, base: str):
    """`hide(rel)` for paths relative to the project root: True when the path is protected (checked as shown and absolute)."""
    protected = session.protected()

    def hide(rel: str) -> bool:
        full = posixpath.normpath(posixpath.join(project, rel))
        shown = "." if full == base else posixpath.relpath(full, base)
        return protected is not None and any(protected.reason(c, session.local_cwd()) is not None for c in (shown, full))

    return hide


FILE_STATE_KINDS = ("staged", "unstaged", "net")
FILE_STATE_VERSION = "fs1"
_FILE_STATE_LINE = re.compile(r"@FILESTATE 1 ([0-9a-f]{64})\n")


def file_state_request(file: str, kind: str) -> tuple[str, str] | None:
    """(file, kind) of an active-file check, or None when neither is given; both are validated before any backend is contacted."""
    if not file and not kind:
        return None
    if not file or kind not in FILE_STATE_KINDS:
        raise _invalid_diff()
    return file_diff_path(file), kind


def _file_state(digest: str, file: str, kind: str) -> str:
    """The opaque validator of one active file: the script's digest bound to the file and the mode, nothing readable from it."""
    material = f"{FILE_STATE_VERSION}\0{kind}\0{file}\0{digest}".encode()
    return f"{FILE_STATE_VERSION}-{hashlib.sha256(material).hexdigest()[:32]}"


def _split_file_state(stdout: str, file: str, kind: str) -> tuple[str, str]:
    """(validator, the rest of the output) of a script answer that starts with the file state line."""
    match = _FILE_STATE_LINE.match(stdout or "")
    if match is None:
        raise FileError(502, "cannot read the status", code="status_unreadable")
    return _file_state(match.group(1), file, kind), stdout[match.end():]


def _checked(result) -> None:
    if result.exit_code != 0:
        if result.exit_code == 22:
            raise _invalid_diff("invalid_path", "invalid path")
        status_code, message, code = _STATUS_ERRORS.get(result.exit_code) or _ERRORS.get(
            result.exit_code, (400, "cannot read the project", "git_failed"))
        raise FileError(status_code, message, code=code)
    if getattr(result, "truncated", False):
        raise _unsupported()


def status(panel, root: str, path: str, file: str = "", kind: str = "") -> tuple[dict, str | None]:
    """(answer, file state) of the working tree status of the project folder `path`; the state only when `file` and `kind` ask.

    The same validated scope as `discover`, one fixed bounded Git run. Protected paths (either side of a rename) are left out and
    `partial` says so; submodules are never traversed and are declared in `exclusions`. There is no "clean" answer: an empty
    `entries` with `partial` false and the declared exclusions is all the caller may conclude. With a `file` and a `kind`
    (`staged`, `unstaged` or `net`) the same run also returns the active file state (see `_FILE_STATE`): a metadata digest, never the
    diff, and a protected file is refused.
    """
    asked = file_state_request(file, kind)
    path, session, base, project, _, common, _, scope = _scope(panel, root, path)
    values = dict(common=common, limit=STATUS_RAW_LIMIT)
    script = STATUS
    if asked:
        if _hider(session, project, base)(asked[0]):
            raise FileError(403, "protected path", code="protected_path")
        values.update(path=asked[0], statekind=asked[1])
        script = STATUS_FILE
    result = panel._run(session, "file_panel_git_status", "git project status", scope + assign(**values) + script)
    _checked(result)
    state = None
    out = result.stdout
    if asked:
        state, out = _split_file_state(out, *asked)
    hide = _hider(session, project, base)

    try:
        parsed = parse_status(decode_envelope(out, STATUS_RAW_LIMIT), hide, STATUS_MAX_ENTRIES)
    except StatusTooLarge:
        raise FileError(*_STATUS_ERRORS[12][:2], code=_STATUS_ERRORS[12][2]) from None
    except GitStatusError:
        raise FileError(502, "cannot read the status", code="status_unreadable") from None
    head_state = "detached" if parsed.detached else ("unborn" if parsed.unborn else "branch")
    return {
        "root": root, "path": path, "head": {"state": head_state, "branch": parsed.head, "commit": parsed.oid},
        "upstream": parsed.upstream, "ahead": parsed.ahead, "behind": parsed.behind,
        "entries": [{"path": e.path, "kind": e.kind, "staged": e.staged, "unstaged": e.unstaged, "orig_path": e.orig_path,
                     "is_dir": e.is_dir, "conflict": e.conflict} for e in parsed.entries],
        "partial": parsed.partial, "exclusions": ["submodules"],
    }, state


STATUS_VALIDATOR_VERSION = "gs1"


def status_validator(answer: dict) -> str:
    """Opaque validator of one status answer: a digest of its canonical public form, so it changes exactly when the answer does.

    Only the filtered answer is hashed (never raw Git output or anything protected). It says nothing about file contents: the
    same entries can hide new edits.
    """
    return _validator(STATUS_VALIDATOR_VERSION, answer)


def _validator(version: str, answer: dict) -> str:
    canonical = json.dumps(answer, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return f"{version}-{hashlib.sha256(canonical.encode('ascii')).hexdigest()[:32]}"


COMMIT_VALIDATOR_VERSION = "gc1"


COMMIT_DIFF_VALIDATOR_VERSION = "gd1"


def commit_diff_validator(answer: dict) -> str:
    """Opaque validator of one commit file diff answer: a digest of the whole filtered public answer (file, commit, parent, base,
    the HEAD it was read at, the modes and ids, the hunks), never of the commit id alone; the shared digest of `_validator`."""
    return _validator(COMMIT_DIFF_VALIDATOR_VERSION, answer)


def commit_validator(answer: dict) -> str:
    """Opaque validator of one commit detail answer: a digest of the whole filtered public answer (the HEAD it was read at, the
    parent chosen, the files left after protected paths were dropped, the totals), never of the commit id alone. It changes
    exactly when the answer does; the same route runs the full authorized pipeline before it is compared."""
    return _validator(COMMIT_VALIDATOR_VERSION, answer)


COMPARE_DEFAULT_REF = "main"
COMPARE_MAX_FILES = 5000
COMPARE_RAW_LIMIT = 192 * 1024
_COMPARE_ERRORS = {
    12: (413, "the comparison is too large", "compare_too_large"),
    13: (400, "partial clones are not supported", "partial_clone_unsupported"),
    14: (400, "invalid reference", "invalid_reference"),
    15: (404, "no such local branch", "reference_not_found"),
    16: (409, "the repository has no commits yet", "unborn_head"),
    17: (400, "shallow repositories are not supported", "shallow_unsupported"),
    18: (409, "no common history with the reference", "no_common_history"),
    19: (409, "the merge base is ambiguous", "ambiguous_merge_base"),
}


def compare_ref(ref: str) -> str:
    """The reference name to compare against (default `main`), checked before any backend is contacted.

    A plain local branch name only: strict UTF-8, no control characters or leading dash, at most 255 bytes. Git applies its own
    rules inside the script; the name is never a revision expression there.
    """
    ref = ref or COMPARE_DEFAULT_REF
    try:
        size = len(ref.encode("utf-8"))
    except UnicodeEncodeError:
        size = 0
    if not 0 < size <= 255 or ref.startswith(("-", "/")) or any(ord(c) < 32 or ord(c) == 127 for c in ref):
        raise FileError(400, "invalid reference", code="invalid_reference")
    return ref


def compare(panel, root: str, path: str, ref: str = "") -> dict:
    """Committed changes of the current HEAD since its unique merge base with the local branch `ref` (default `main`).

    Reads Git history (paths, modes and line counts of commits, never file content) under the same backend access as the rest
    of the file panel. Same scope checks, protected paths (either side of a rename, before the totals), audit and bounds as
    `status`.
    Working tree, index and untracked files are never part of it; the ids come from the repository, never from the caller.
    """
    ref = compare_ref(ref)
    path, session, base, project, _, common, _, scope = _scope(panel, root, path)
    result = panel._run(session, "file_panel_git_compare", "git branch comparison",
                        scope + assign(common=common, ref=ref, limit=COMPARE_RAW_LIMIT) + COMPARE_DIFF)
    if result.exit_code != 0:
        status_code, message, code = _COMPARE_ERRORS.get(result.exit_code) or _ERRORS.get(
            result.exit_code, (400, "cannot read the project", "git_failed"))
        raise FileError(status_code, message, code=code)
    if getattr(result, "truncated", False):
        raise _unsupported()
    try:
        header, raw = decode_compare(result.stdout, COMPARE_RAW_LIMIT, ref)
        parsed = parse_compare(raw, header, _hider(session, project, base), COMPARE_MAX_FILES)
    except CompareTooLarge:
        raise FileError(*_COMPARE_ERRORS[12][:2], code=_COMPARE_ERRORS[12][2]) from None
    except GitCompareError:
        raise FileError(502, "cannot read the comparison", code="compare_unreadable") from None
    t = parsed.totals
    return {
        "root": root, "path": path, "reference": {"name": header.ref, "commit": header.ref_oid},
        "head": {"commit": header.head_oid, "detached": header.detached}, "merge_base": header.base_oid,
        "files": [{"path": f.path, "status": f.status, "old_path": f.old_path, "old_mode": f.old_mode, "new_mode": f.new_mode,
                   "additions": f.additions, "deletions": f.deletions, "binary": f.binary, "submodule": f.submodule,
                   "mode_only": f.mode_only} for f in parsed.files],
        "totals": {"files": t.files, "additions": t.additions, "deletions": t.deletions, "binary": t.binary},
        "partial": parsed.partial, "exclusions": ["submodule_contents", "working_tree"],
    }


HISTORY_RAW_LIMIT = 192 * 1024
_HISTORY_ERRORS = {
    12: (413, "the history page is too large", "history_too_large"),
    13: (400, "partial clones are not supported", "partial_clone_unsupported"),
    16: (409, "the repository has no commits yet", "unborn_head"),
    17: (400, "shallow repositories are not supported", "shallow_unsupported"),
    20: (400, "invalid history position", "invalid_tip"),
    21: (409, "the history position is no longer part of HEAD", "stale_history"),
}
_COMMIT_ERRORS = {
    **_HISTORY_ERRORS,
    12: (413, "the commit is too large", "commit_too_large"),
    20: (400, "invalid commit", "invalid_commit"),
    21: (404, "no such commit in the current history", "commit_not_found"),
    22: (400, "invalid parent", "invalid_parent"),
}


def _number(value: str, name: str) -> int | None:
    """An optional decimal query value (digits only, at most 9); anything else is `invalid_<name>`."""
    if value in ("", None):
        return None
    if not isinstance(value, str) or not value.isascii() or not value.isdigit() or len(value) > 9:
        raise FileError(400, f"invalid {name}", code=f"invalid_{name}")
    return int(value)


_SCOPED_HISTORY_ERRORS = {
    14: _COMPARE_ERRORS[14],
    15: _COMPARE_ERRORS[15],
    26: (400, "invalid history tip", "invalid_history_tip"),
    27: (409, "the history position is no longer part of the local branch", "stale_history"),
}


def _history_branch(branch: str | None) -> str:
    if branch is None:
        return ""
    # Reject revision syntax and noncanonical ref names before reaching the backend; Git checks again at lookup.
    if (not isinstance(branch, str) or not branch or branch == "@" or branch.startswith(("-", "refs/")) or branch.endswith(".")
            or ".." in branch or "@{" in branch or any(c in branch for c in " ~^:?*[\\")
            or any(not part or part.startswith(".") or part.endswith(".lock") for part in branch.split("/"))):
        raise FileError(400, "invalid reference", code="invalid_reference")
    return compare_ref(branch)


def _commit_history_scope(branch: str | None, tip: str | None) -> tuple[str, str]:
    name = _history_branch(branch)
    if (name and (not isinstance(tip, str) or not _SHA.fullmatch(tip))) or (not name and tip is not None):
        raise FileError(400, "invalid history tip", code="invalid_history_tip")
    return name, tip or ""


def history(panel, root: str, path: str, count: str = "", skip: str = "", tip: str = "", *,
            history_branch: str | None = None) -> dict:
    """One page of the commits reachable from HEAD, newest first in topological order (id, parents, author name, time, subject).

    Reads Git history under the same backend access, scope checks, protected paths and audit as `status`. The first page has no
    `tip` and anchors the listing at HEAD; the next pages send back that `tip` with `skip`, so commits made meanwhile do not
    shift them. A `tip` HEAD no longer reaches is `stale_history`. No patches, bodies or emails.
    """
    branch = _history_branch(history_branch)
    try:
        n, offset, tip = history_request(_number(count, "count"), _number(skip, "skip"), tip or "")
    except HistoryRequestError as exc:
        name = str(exc).split()[1] if str(exc).startswith("invalid") else "skip"
        raise FileError(400, str(exc), code=f"invalid_{name}") from None
    path, session, base, project, _, common, _, scope = _scope(panel, root, path)
    result = panel._run(session, "file_panel_git_history", "git commit history",
                        scope + assign(common=common, count=n, skip=offset, tip=tip, history_branch=branch,
                                       limit=HISTORY_RAW_LIMIT) + HISTORY)
    if result.exit_code != 0:
        scoped_error = _SCOPED_HISTORY_ERRORS.get(result.exit_code) if branch else None
        status_code, message, code = scoped_error or _HISTORY_ERRORS.get(result.exit_code) or _ERRORS.get(
            result.exit_code, (400, "cannot read the project", "git_failed"))
        raise FileError(status_code, message, code=code)
    if getattr(result, "truncated", False):
        raise _unsupported()
    try:
        header, raw = decode_history(result.stdout, HISTORY_RAW_LIMIT, offset, tip, history_branch=branch)
        page = parse_history(raw, header, n)
    except HistoryTooDeep:
        raise FileError(413, "the history is too deep to page further", code="history_too_deep") from None
    except GitHistoryError:
        raise FileError(502, "cannot read the history", code="history_unreadable") from None
    return {
        "root": root, "path": path, "head": {"commit": header.head_oid, "detached": header.detached}, "tip": header.tip_oid,
        **({"history_branch": branch, "history_tip": header.tip_oid} if branch else {}),
        "skip": header.skip, "count": n,
        "commits": [{"commit": c.oid, "parents": list(c.parents), "author": c.author, "time": c.time, "subject": c.subject}
                    for c in page.commits],
        "more": page.more, "next_skip": page.next_skip,
    }


def commit_detail(panel, root: str, path: str, commit: str, parent: str = "", *,
                  history_branch: str | None = None, history_tip: str | None = None) -> dict:
    """One commit reachable from HEAD and its changed files against a parent (1-based index, default the first).

    Same access, scope, protected paths (either rename side, before the totals) and audit as `compare`. A root commit is
    compared with the empty tree and takes no parent. The parent is chosen by index in the commit's own parent list, never by id.
    """
    branch, tip = _commit_history_scope(history_branch, history_tip)
    try:
        commit, index = commit_request(commit, _number(parent, "parent") if parent not in ("", None) else None)
    except CommitRequestError as exc:
        name = "commit" if "commit" in str(exc) else "parent"
        raise FileError(400, f"invalid {name}", code=f"invalid_{name}") from None
    path, session, base, project, _, common, _, scope = _scope(panel, root, path)
    result = panel._run(session, "file_panel_git_commit", "git commit detail",
                        scope + assign(common=common, commit=commit, parent="" if index is None else index,
                                       history_branch=branch, history_tip=tip, limit=COMPARE_RAW_LIMIT) + COMMIT_DIFF)
    if result.exit_code != 0:
        status_code, message, code = _SCOPED_HISTORY_ERRORS.get(result.exit_code) or _COMMIT_ERRORS.get(result.exit_code) or _ERRORS.get(
            result.exit_code, (400, "cannot read the project", "git_failed"))
        raise FileError(status_code, message, code=code)
    if getattr(result, "truncated", False):
        raise _unsupported()
    try:
        detail = decode_commit(result.stdout, COMPARE_RAW_LIMIT, commit, index, _hider(session, project, base),
                               COMPARE_MAX_FILES, history_branch=branch, history_tip=tip)
    except CompareTooLarge:
        raise FileError(*_COMPARE_ERRORS[12][:2], code=_COMPARE_ERRORS[12][2]) from None
    except GitCommitError:
        raise FileError(502, "cannot read the commit", code="commit_unreadable") from None
    c, cmp_, t = detail.commit, detail.comparison, detail.comparison.totals
    return {
        "root": root, "path": path, "head": {"commit": detail.head_oid, "detached": detail.detached},
        **({"history_branch": branch, "history_tip": tip} if branch else {}),
        "commit": {"commit": c.oid, "parents": list(c.parents), "author": c.author, "time": c.time, "subject": c.subject},
        "parent": detail.parent, "base": detail.base_oid,
        "files": [{"path": f.path, "status": f.status, "old_path": f.old_path, "old_mode": f.old_mode, "new_mode": f.new_mode,
                   "additions": f.additions, "deletions": f.deletions, "binary": f.binary, "submodule": f.submodule,
                   "mode_only": f.mode_only} for f in cmp_.files],
        "totals": {"files": t.files, "additions": t.additions, "deletions": t.deletions, "binary": t.binary},
        "partial": cmp_.partial, "exclusions": ["submodule_contents", "patches"],
    }


FILE_DIFF_RAW_LIMIT = MAX_PATCH_BYTES  # raw bytes of one patch; the wire form is base64, 4/3 of it plus a short envelope
FILE_DIFF_KINDS = {"staged": STAGED_FILE_DIFF, "unstaged": UNSTAGED_FILE_DIFF, "net": NET_FILE_DIFF, "branch": BRANCH_FILE_DIFF,
                   "commit": COMMIT_FILE_DIFF}
_FILE_DIFF_ERRORS = {
    12: (413, "the file diff is too large", "file_diff_too_large"),
    13: (400, "partial clones are not supported", "partial_clone_unsupported"),
    16: (409, "the repository has no commits yet", "unborn_head"),
    17: (400, "shallow repositories are not supported", "shallow_unsupported"),
    23: (400, "this file cannot be shown as a diff", "file_diff_unsupported"),
    24: (404, "no such tracked file", "file_diff_not_found"),
    25: (409, "the comparison changed while it was read", "file_diff_stale"),
}
# Exit 22 is both "bad path" and "bad parent selector" in the scripts. Both are validated here first, so a 22 can only be the
# selector of a commit (beyond the commit's own parent list) or, for the other kinds, an inconsistency.
_FILE_DIFF_KIND_ERRORS = {
    "branch": {k: v for k, v in _COMPARE_ERRORS.items() if k not in (12, 16, 17)},
    "commit": {k: v for k, v in _COMMIT_ERRORS.items() if k not in (12, 16, 17)},
}


def _invalid_diff(code: str = "invalid_file_diff_request", message: str = "invalid file diff request") -> FileError:
    return FileError(400, message, code=code)


def file_diff_path(file) -> str:
    """The literal project-relative path of one file (no normalization): checked before any backend is contacted.

    Strict UTF-8, no control characters, not empty, absolute, `.`/`..` or empty component, trailing slash or `.git` component,
    at most 4096 bytes. It is never a glob, pathspec or revision: the scripts take it only as a literal path after `--`.
    """
    try:
        size = len(file.encode("utf-8")) if isinstance(file, str) else 0
    except UnicodeEncodeError:
        size = 0
    parts = file.split("/") if size else []
    if not 0 < size <= 4096 or any(ord(c) < 32 or ord(c) == 127 for c in file) or any(p in ("", ".", "..") for p in parts) \
            or any(p.lower() == ".git" for p in parts):
        raise _invalid_diff("invalid_path", "invalid path")
    return file


def file_diff_request(file, kind, ref, commit, parent, history_branch=None, history_tip=None) -> tuple[str, str, str, str, int | None]:
    """(file, kind, ref, commit, parent index) validated independently of each other and of the backend, or FileError 400."""
    file = file_diff_path(file)
    if not isinstance(kind, str) or kind not in FILE_DIFF_KINDS:
        raise _invalid_diff()
    ref, commit, parent = (None if v in ("", None) else v for v in (ref, commit, parent))
    if kind != "branch" and ref is not None or kind != "commit" and (commit is not None or parent is not None):
        raise _invalid_diff()
    if kind != "commit" and (history_branch is not None or history_tip is not None):
        raise _invalid_diff()
    _commit_history_scope(history_branch, history_tip)
    index = None
    if kind == "branch":
        ref = compare_ref(ref or "")
    elif kind == "commit":
        try:
            commit, index = commit_request(commit or "", _number(parent, "parent") if parent is not None else None)
        except CommitRequestError as exc:
            name = "commit" if "commit" in str(exc) else "parent"
            raise FileError(400, f"invalid {name}", code=f"invalid_{name}") from None
    return file, kind, ref or "", commit or "", index


def _diff_dto(diff) -> dict | None:
    if diff is None:
        return None
    return {"hunks": [{"old_start": h.old_start, "old_count": h.old_count, "new_start": h.new_start, "new_count": h.new_count,
                       "section": h.section,
                       "lines": [{"kind": ln.kind, "text": ln.text, "old_no": ln.old_no, "new_no": ln.new_no, "ending": ln.ending}
                                 for ln in h.lines]} for h in diff.hunks],
            "additions": diff.additions, "deletions": diff.deletions, "binary": diff.binary, "submodule": diff.submodule}


_REGULAR_MODES = ("100644", "100755")
_RENAME_LIMIT = 1000  # `diff.renameLimit` of COMPARE_DIFF and COMMIT_DIFF


def _classify(panel, session, scope: str, common: str, project: str, base: str, kind: str, ref: str, commit: str,
              index: int | None, file: str, only: str | None = None, rename: bool = False, *,
              history_branch: str = "", history_tip: str = "") -> tuple[str, dict]:
    """("A", "D" or "R", the pinned ids) when `file` is a genuine regular-file addition, deletion or (`rename`) rename of a
    committed comparison. For "R" the pins also hold `oldpath`, the origin Git paired with `file` in this very comparison
    (never a client value).

    Reads the metadata of the same comparison (`COMPARE_DIFF` or `COMMIT_DIFF`, rename detection on, protected paths dropped
    before use): the file must be exactly one entry, status added or deleted, no rename or copy origin, regular modes, no
    submodule; a rename is exactly one record whose destination is `file`, regular on both sides, with an origin that no other
    record uses and that is not protected. Anything else, or a comparison that is partial, too large, unreadable or beyond Git's rename limit, is
    `file_diff_unsupported`. The ids the
    metadata was read at are returned so the patch script refuses to run on a different pair.
    """
    hide = _hider(session, project, base)
    if kind == "staged":
        result = panel._run(session, "file_panel_git_staged_compare", "git staged comparison",
                            scope + assign(common=common, limit=COMPARE_RAW_LIMIT) + STAGED_COMPARE)
    elif kind == "branch":
        result = panel._run(session, "file_panel_git_compare", "git branch comparison",
                            scope + assign(common=common, ref=ref, limit=COMPARE_RAW_LIMIT) + COMPARE_DIFF)
    else:
        result = panel._run(session, "file_panel_git_commit", "git commit detail",
                            scope + assign(common=common, commit=commit, parent="" if index is None else index,
                                           history_branch=history_branch, history_tip=history_tip, limit=COMPARE_RAW_LIMIT) + COMMIT_DIFF)
    if history_branch and result.exit_code in _SCOPED_HISTORY_ERRORS:
        status_code, message, code = _SCOPED_HISTORY_ERRORS[result.exit_code]
        raise FileError(status_code, message, code=code)
    if result.exit_code != 0 or getattr(result, "truncated", False):
        raise _unsupported_diff()
    try:
        if kind == "staged":
            head, fp, raw = decode_staged_compare(result.stdout, COMPARE_RAW_LIMIT)
            parsed = parse_compare(raw, CompareHeader("staged", head, head, head, False), hide, COMPARE_MAX_FILES)
            files, partial = parsed.files, parsed.partial
            pins = dict(xhead=head, xindex=fp)
        elif kind == "branch":
            header, raw = decode_compare(result.stdout, COMPARE_RAW_LIMIT, ref)
            parsed = parse_compare(raw, header, hide, COMPARE_MAX_FILES)
            files, partial = parsed.files, parsed.partial
            pins = dict(xhead=header.head_oid, xref=header.ref_oid, xbase=header.base_oid)
        else:
            detail = decode_commit(result.stdout, COMPARE_RAW_LIMIT, commit, index, hide, COMPARE_MAX_FILES,
                                   history_branch=history_branch, history_tip=history_tip)
            files, partial = detail.comparison.files, detail.comparison.partial
            pins = dict(xhead=detail.head_oid or "", xbase=detail.base_oid)
            if history_branch:
                pins["xdetached"] = int(detail.detached)
    except (GitCompareError, GitCommitError):
        raise _unsupported_diff() from None
    # a hidden entry could be the other side of a rename Git did not pair, and past the rename limit Git stops pairing at all
    created = sum(f.status == "added" for f in files)
    removed = sum(f.status == "deleted" for f in files)
    if partial or created * removed > _RENAME_LIMIT**2:
        raise _unsupported_diff()
    found = [f for f in files if f.path == file]
    if len(found) != 1:
        raise _unsupported_diff()
    f = found[0]
    if f.status == "renamed" and rename and only in (None, "R", "A,R", "A,R,D"):
        used = [g for g in files if g is not f and file_diff_names(g) & {f.old_path, f.path}]
        if (f.old_path is None or f.submodule or used or f.old_mode not in _REGULAR_MODES or f.new_mode not in _REGULAR_MODES
                or hide(f.old_path) or hide(f.path) or f.old_path == f.path):
            raise _unsupported_diff()
        return "R", dict(pins, oldpath=f.old_path)
    if f.old_path is not None or f.submodule:
        raise _unsupported_diff()
    if f.status == "added" and f.old_mode is None and f.new_mode in _REGULAR_MODES and only not in ("D", "R"):
        return "A", pins
    if f.status == "deleted" and f.new_mode is None and f.old_mode in _REGULAR_MODES and only not in ("A", "R", "A,R"):
        return "D", pins
    raise _unsupported_diff()


def file_diff_names(entry) -> set:
    """Every path a comparison record uses (destination and rename or copy origin)."""
    return {entry.path, entry.old_path} - {None}


def _recheck_rename(session, project: str, base: str, file: str, change: str, pins: dict) -> None:
    """Both sides of a classified rename are checked against the protected paths again immediately before the patch exists in
    any command; a failure says nothing about which side."""
    if change == "R":
        hide = _hider(session, project, base)
        if hide(pins["oldpath"]) or hide(file):
            raise _unsupported_diff()


def _unsupported_diff() -> FileError:
    return FileError(400, "this file cannot be shown as a diff", code="file_diff_unsupported")


def file_diff(panel, root: str, path: str, file: str, kind: str, ref: str = "", commit: str = "", parent: str = "",
              baseline: bool = False, *, history_branch: str | None = None,
              history_tip: str | None = None) -> dict | tuple[dict, str | None]:
    """The diff of ONE regular tracked file of the project folder `path`, of one `kind` (behind `GET /api/files/git/diff`).

    `staged` (HEAD to index), `unstaged` (index to working tree), `net` (HEAD to working tree), `branch` (unique merge base with
    the local branch `ref`, default `main`, to HEAD) and `commit` (against a 1-based parent of a commit HEAD reaches, default the
    first; a root commit is an addition). Same grant, scope, protected paths and audit as `compare`. The file, kind, reference,
    commit and parent are validated separately before any backend is contacted, then the protected check runs on the file path
    before the diff script exists in any command: a protected file is `protected_path`, whatever its state. Added, deleted,
    renamed, copied, symlinked, submodule and type-changed files are `file_diff_unsupported` and never name a rename origin, so
    a visible file cannot disclose a protected path. A regular-file addition or deletion is shown for `staged`, `branch` and non-root
    `commit`: after the script refuses the plain diff, the metadata of the same comparison (`_classify`; for `staged` HEAD to
    index, never the working tree or untracked files) must call it exactly one added or deleted regular file, and the patch
    script is run again on the same pinned ids (for `staged` also the index fingerprint), never on a classification from the
    caller. For `unstaged` a deletion in the working tree (tracked regular file, path genuinely absent, no symlink or type change) is shown by the script itself against the index; a file new in the index (staged addition) is classified by the staged comparison and shown against the index, and `net` shows a deletion the same way (against HEAD, whatever the index holds); one staged away is classified by the staged comparison and run on its pins. All ids come from the repository. Every frame names the HEAD id
    the script pinned and rechecked (`head`).

    With `baseline` (only `staged`, `unstaged` and `net` have one) the answer is `(diff, file state)`: the diff script itself takes the
    file state (see `_FILE_STATE`) after every guard and before it reads the diff, in the SAME backend run, so a local diff costs no
    extra run. An edit after that point shows as a change at the next poll, never as a miss; a refused request has no state.
    """
    file, kind, ref, commit, index = file_diff_request(file, kind, ref, commit, parent, history_branch, history_tip)
    branch, tip = history_branch or "", history_tip or ""
    path, session, base, project, _, common, _, scope = _scope(panel, root, path)
    if _hider(session, project, base)(file):
        raise FileError(403, "protected path", code="protected_path")
    values = dict(common=common, path=file, limit=FILE_DIFF_RAW_LIMIT)
    if kind == "branch":
        values["ref"] = ref
    if kind == "commit":
        values.update(commit=commit, parent="" if index is None else index, history_branch=branch, history_tip=tip)
    base_kind = kind if baseline and kind in FILE_STATE_KINDS else None
    if base_kind:
        values["statekind"] = base_kind
    result = panel._run(session, "file_panel_git_file_diff", "git file diff", scope + assign(**values) + FILE_DIFF_KINDS[kind])
    change = None
    pins: dict = {}
    if result.exit_code == 23 and kind == "unstaged":
        # the script itself decides a deletion: tracked regular in HEAD and index, the path truly absent below real directories,
        # checked before and after the patch (no client classification, no metadata needed). Otherwise the staged comparison
        # must call it a genuine addition (new in the index) and the script runs on its pins against the index
        change = "D"
        result = panel._run(session, "file_panel_git_file_diff", "git file diff",
                            scope + assign(**values, want=change) + FILE_DIFF_KINDS[kind])
        if result.exit_code == 23:
            change, pins = _classify(panel, session, scope, common, project, base, "staged", ref, commit, index, file, only="A,R", rename=True)
            _recheck_rename(session, project, base, file, change, pins)
            result = panel._run(session, "file_panel_git_file_diff", "git file diff",
                                scope + assign(**values, want=change, **pins) + FILE_DIFF_KINDS[kind])
    elif result.exit_code == 23 and kind == "net":
        # a path absent on disk, first the script alone (the index entry is still there); otherwise the staged comparison must
        # call it a genuine regular-file deletion (staged `git rm`) or addition (new in the index, shown against the working
        # tree) and the script runs on its pins. An addition is only ever the answer of that classification, never of the script
        change = "D"
        result = panel._run(session, "file_panel_git_file_diff", "git file diff",
                            scope + assign(**values, want=change) + FILE_DIFF_KINDS[kind])
        if result.exit_code == 23:
            change, pins = _classify(panel, session, scope, common, project, base, "staged", ref, commit, index, file,
                                     only="A,R,D", rename=True)
            _recheck_rename(session, project, base, file, change, pins)
            result = panel._run(session, "file_panel_git_file_diff", "git file diff",
                                scope + assign(**values, want=change, **pins) + FILE_DIFF_KINDS[kind])
    elif result.exit_code == 23 and kind in ("staged", "branch", "commit"):
        change, pins = _classify(panel, session, scope, common, project, base, kind, ref, commit, index, file,
                                 rename=True, history_branch=branch, history_tip=tip)
        _recheck_rename(session, project, base, file, change, pins)
        result = panel._run(session, "file_panel_git_file_diff", "git file diff",
                            scope + assign(**values, want=change, **pins) + FILE_DIFF_KINDS[kind])
    if result.exit_code != 0:
        if result.exit_code == 22:
            raise _invalid_diff("invalid_parent", "invalid parent") if kind == "commit" else _invalid_diff("invalid_path", "invalid path")
        scoped_error = _SCOPED_HISTORY_ERRORS.get(result.exit_code) if branch else None
        status_code, message, code = scoped_error or _FILE_DIFF_ERRORS.get(result.exit_code) or _FILE_DIFF_KIND_ERRORS.get(kind, {}).get(
            result.exit_code) or _ERRORS.get(result.exit_code, (400, "cannot read the project", "git_failed"))
        if kind == "commit" and result.exit_code == 12:
            status_code, message, code = _FILE_DIFF_ERRORS[12]
        raise FileError(status_code, message, code=code)
    if getattr(result, "truncated", False):
        raise _unsupported()
    state = None
    stdout = result.stdout
    if base_kind:
        state, stdout = _split_file_state(stdout, file, base_kind)
    try:
        got = decode_file_diff(stdout, kind, ref=ref or None, commit=commit or None, parent=index, max_bytes=FILE_DIFF_RAW_LIMIT,
                               head_oid=pins.get("xhead") or None, change=change, history_branch=branch, history_tip=tip,
                               pinned_detached=bool(pins["xdetached"]) if "xdetached" in pins else None,
                               old_path=pins.get("oldpath"), path=file if change == "R" else None)
    except FileDiffTooLarge:
        raise FileError(*_FILE_DIFF_ERRORS[12][:2], code=_FILE_DIFF_ERRORS[12][2]) from None
    except GitFileDiffError:
        raise FileError(502, "cannot read the file diff", code="file_diff_unreadable") from None
    answer = {
        "root": root, "path": path, "file": file, "kind": kind, "changed": got.changed, "diff": _diff_dto(got.diff),
        "old_mode": got.old_mode, "new_mode": got.new_mode, "old_oid": got.old_oid, "new_oid": got.new_oid,
        "head": got.head_oid, "reference": {"name": got.ref, "commit": got.ref_oid} if kind == "branch" else None,
        "merge_base": got.base_oid if kind == "branch" else None, "commit": got.commit_oid,
        "parent": got.parent, "base": got.base_oid if kind == "commit" else None, "change": got.change,
        "old_path": got.old_path,
    }
    if branch:
        answer.update(history_branch=branch, history_tip=tip, head={"commit": got.head_oid, "detached": got.detached})
    return (answer, state) if baseline else answer
