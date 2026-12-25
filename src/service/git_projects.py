"""Read-only discovery of one Git project on a terminal backend (logic behind `/api/files/git/project`).

One fixed script per request, run through the file panel's audited backend path. It never writes, fetches, checks out or
runs a hook, pager or helper: the user's and the system's Git configuration are ignored, repository-level settings that
could start a program are overridden, and only `rev-parse`, `symbolic-ref`, `for-each-ref` and `worktree list` are used.
The selected folder must be the project root; its Git directory and common directory, and every worktree path that is
reported, must lie inside the backend's working folder (the panel root), so nothing outside it is ever disclosed.
"""
from __future__ import annotations

import posixpath

from src.config.settings import FILE_PANEL
from src.service.files import FileError, clean_path

_ZERO = "0" * 40
_HEADS = "refs/heads/"

# Fixed script; `__PATH__` is the shell-quoted project path, `__LIMIT__` the branch cap. Exit codes: 3 no such folder,
# 5 folder outside the working folder, 6 not a repository, 7 not the project root, 8 Git directory outside, 10 no git.
_SCRIPT = r"""
command -v git >/dev/null 2>&1 || exit 10
unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES \
  GIT_NAMESPACE GIT_CONFIG GIT_CONFIG_PARAMETERS GIT_CONFIG_COUNT GIT_EXEC_PATH GIT_EXTERNAL_DIFF GIT_SSH \
  GIT_SSH_COMMAND GIT_ASKPASS GIT_CEILING_DIRECTORIES
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_OPTIONAL_LOCKS=0 GIT_TERMINAL_PROMPT=0 \
  GIT_NO_LAZY_FETCH=1 GIT_NO_REPLACE_OBJECTS=1 GIT_PAGER=cat PAGER=cat GIT_ALLOW_PROTOCOL=none \
  HOME=/nonexistent XDG_CONFIG_HOME=/nonexistent
git() {
  command git -c core.fsmonitor=false -c core.hooksPath=/dev/null -c core.pager=cat -c core.untrackedCache=false \
    --no-pager --no-optional-locks "$@"
}
inside() { case "$1" in "$2"|"$2"/*) return 0;; esac; [ "$2" = / ]; }
f=__PATH__
base=$(pwd -P) || exit 2
root=$(cd -P -- "$f" 2>/dev/null && pwd -P) || exit 3
inside "$root" "$base" || exit 5
cd -P -- "$root" || exit 3
parent=${base%/*}
export GIT_CEILING_DIRECTORIES="${parent:-/}"
if [ ! -e .git ]; then
  if git rev-parse --git-dir >/dev/null 2>&1; then exit 7; fi
  exit 6
fi
top=$(git rev-parse --show-toplevel 2>/dev/null) || exit 11
top=$(cd -P -- "$top" 2>/dev/null && pwd -P) || exit 11
[ "$top" = "$root" ] || exit 7
gitdir=$(cd -P -- "$(git rev-parse --git-dir)" 2>/dev/null && pwd -P) || exit 11
common=$(cd -P -- "$(git rev-parse --git-common-dir)" 2>/dev/null && pwd -P) || exit 11
inside "$gitdir" "$base" && inside "$common" "$base" || exit 8
branches=$(git for-each-ref --count=__LIMIT__ '--format=%(refname)%09%(objectname)' refs/heads) || exit 11
trees=$(git worktree list --porcelain) || exit 11
printf '@BASE %s\n@ROOT %s\n' "$base" "$root"
printf '@REF %s\n' "$(git symbolic-ref -q HEAD 2>/dev/null)"
printf '@HEAD %s\n' "$(git rev-parse -q --verify 'HEAD^{commit}' 2>/dev/null)"
printf '@BRANCHES\n%s\n@WORKTREES\n' "$branches"
while IFS= read -r line; do
  printf '%s\n' "$line"
  case "$line" in
    "worktree "*) p=${line#worktree }; r=$(cd -P -- "$p" 2>/dev/null && pwd -P); printf 'real %s\n' "$r";;
  esac
done <<EOF_TREES
$trees
EOF_TREES
"""

_ERRORS = {
    3: (404, "not found", "not_found"),
    5: (403, "outside the authorized folder", "outside_authorized_folder"),
    6: (400, "not a git repository", "not_git_repository"),
    7: (400, "select the project root folder", "not_project_root"),
    8: (403, "outside the authorized folder", "outside_authorized_folder"),
    10: (404, "git is not available on this backend", "git_unavailable"),
}


def _state(ref: str, commit: str) -> tuple[str, str | None]:
    """('branch'|'unborn'|'detached', branch name) for a symbolic HEAD and the commit it resolves to."""
    if ref.startswith(_HEADS):
        return ("branch" if commit else "unborn"), ref[len(_HEADS):]
    return "detached", None


def _inside(path: str, base: str) -> bool:
    return base == "/" or path == base or path.startswith(base + "/")


def _blocks(lines: list[str]) -> list[dict[str, str]]:
    """The `worktree list --porcelain` blocks (plus our `real` line) as key -> value dicts."""
    blocks: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for line in lines:
        if not line:
            if current:
                blocks.append(current)
            current = {}
            continue
        key, _, value = line.partition(" ")
        if key == "worktree" and current:
            blocks.append(current)
            current = {}
        if key in ("worktree", "real", "HEAD", "branch", "detached", "bare", "locked", "prunable"):
            current[key] = value
    if current:
        blocks.append(current)
    return blocks


def discover(panel, root: str, path: str) -> dict:
    """HEAD, local branches and linked worktrees of the project folder `path` of backend root `root`."""
    path = clean_path(path)
    session = panel.backend_session(root)
    panel._protected(session, path)
    limit = FILE_PANEL.max_entries
    script = _SCRIPT.replace("__PATH__", panel._word(path)).replace("__LIMIT__", str(int(limit) + 1))
    result = panel._run(session, "file_panel_git_project", f"git project {path or '.'}", script)
    if result.exit_code != 0:
        status, message, code = _ERRORS.get(result.exit_code, (400, "cannot read the project", "git_failed"))
        raise FileError(status, message, code=code)
    return _parse(panel, session, root, path, result.stdout, limit, bool(getattr(result, "truncated", False)))


def _parse(panel, session, root: str, path: str, out: str, limit: int, cut: bool) -> dict:
    sections: dict[str, list[str]] = {"": []}
    meta: dict[str, str] = {}
    key = ""
    for line in out.split("\n"):
        if line in ("@BRANCHES", "@WORKTREES"):
            key = line[1:]
            sections[key] = []
        elif line.startswith(("@BASE ", "@ROOT ", "@REF ", "@HEAD ")):
            name, _, value = line.partition(" ")
            meta[name[1:]] = value
        else:
            sections.setdefault(key, []).append(line)
    for needed in ("BASE", "ROOT", "REF", "HEAD"):
        if needed not in meta and needed not in ("REF", "HEAD"):
            raise FileError(400, "cannot read the project", code="git_failed")
    base, project = meta["BASE"], meta["ROOT"]
    ref, commit = meta.get("REF", ""), meta.get("HEAD", "")
    state, branch = _state(ref, commit)

    protected = session.protected()
    worktrees: list[dict] = []
    hidden = 0
    truncated = cut
    for block in _blocks(sections.get("WORKTREES", [])):
        original = block.get("worktree", "")
        real = block.get("real") or posixpath.normpath(original)
        rel = "" if real == base else posixpath.relpath(real, base) if _inside(real, base) else None
        if rel is None or (protected is not None and any(
                protected.reason(candidate, session.local_cwd()) is not None for candidate in {rel, real, original})):
            hidden += 1
            continue
        if len(worktrees) >= limit:
            truncated = True
            continue
        head = block.get("HEAD", "")
        wt_branch = block.get("branch", "")
        if "bare" in block:
            wt_state, wt_name = "bare", None
        elif "detached" in block:
            wt_state, wt_name = "detached", None
        else:
            wt_state, wt_name = _state(wt_branch, "" if not head or head == _ZERO else head)
        worktrees.append({
            "path": rel, "head": None if not head or head == _ZERO else head, "branch": wt_name, "state": wt_state,
            "current": real == project, "locked": "locked" in block, "prunable": "prunable" in block,
        })
    holders = {w["branch"]: w["path"] for w in reversed(worktrees) if w["branch"]}

    branches: list[dict] = []
    for line in sections.get("BRANCHES", []):
        name, _, sha = line.partition("\t")
        if not name.startswith(_HEADS) or not sha:
            continue
        if len(branches) >= limit:
            truncated = True
            break
        short = name[len(_HEADS):]
        branches.append({"name": short, "commit": sha, "current": short == branch, "worktree": holders.get(short)})
    return {
        "root": root, "path": path, "head": {"state": state, "branch": branch, "commit": commit or None},
        "branches": branches, "worktrees": worktrees, "hidden_worktrees": hidden, "truncated": truncated,
    }
