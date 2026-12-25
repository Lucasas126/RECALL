"""Fixed shell scripts of the Git project discovery (see `git_projects.py`).

Three scripts, each run after the previous answer was checked in Python (authorized folder, protected paths):
`ROOT` resolves the project root and its Git directory without starting Git, `COMMON` resolves the common directory of a
linked worktree, `READ` lists branches and worktrees. They are static text: the caller prepends shell assignments built
with `assign()` and nothing is substituted into the text. Exit codes: 2 no working folder, 3 no such folder, 5 folder
outside the working folder, 6 not a repository, 7 not the project root, 8 Git or common directory outside the working
folder, 9 unsupported or ambiguous layout, 10 no git, 11 git failed.
"""
from __future__ import annotations

import shlex


def assign(**values: str | int) -> str:
    """Shell assignments for the script variables, every value quoted."""
    return "".join(f"{name}={shlex.quote(str(value))}\n" for name, value in values.items())


_HELPERS = r"""
command -v git >/dev/null 2>&1 || exit 10
bad() { case "$1" in *[[:cntrl:]]*) return 0;; esac; return 1; }
inside() { case "$1" in "$2"|"$2"/*) return 0;; esac; [ "$2" = / ]; }
realdir() { (cd -P -- "$1" 2>/dev/null && pwd -P); }
one() {
  [ "$(wc -c < "$1" 2>/dev/null | tr -d ' ')" -le 4096 ] || return 1
  [ "$(wc -l < "$1" | tr -d ' ')" -le 1 ] || return 1
  head -n 1 -- "$1"
}
"""

# needs: f (project path)
ROOT = _HELPERS + r"""
base=$(pwd -P) || exit 2
root=$(realdir "$f") || exit 3
bad "$base" && exit 9
bad "$root" && exit 9
inside "$root" "$base" || exit 5
cd -P -- "$root" || exit 3
if [ -L .git ]; then exit 9
elif [ -d .git ]; then gitdir=$(realdir .git) || exit 9
elif [ -f .git ]; then
  line=$(one .git) || exit 9
  case "$line" in "gitdir: "?*) target=${line#gitdir: };; *) exit 9;; esac
  case "$target" in /*) ;; *) target=$root/$target;; esac
  gitdir=$(realdir "$target") || exit 9
else
  d=$root
  while [ "$d" != "$base" ]; do
    d=${d%/*}
    [ -e "$d/.git" ] && exit 7
  done
  exit 6
fi
bad "$gitdir" && exit 9
printf '@BASE %s\n@ROOT %s\n@GITDIR %s\n' "$base" "$root" "$gitdir"
"""

# needs: base, root, gitdir (already checked)
COMMON = _HELPERS + r"""
if [ -e "$gitdir/commondir" ]; then
  line=$(one "$gitdir/commondir") || exit 9
  case "$line" in /*) target=$line;; *) target=$gitdir/$line;; esac
  common=$(realdir "$target") || exit 9
  inside "$common" "$base" || exit 8
  [ "${gitdir%/*}" = "$common/worktrees" ] || exit 9
  back=$(one "$gitdir/gitdir") || exit 9
  case "$back" in /*/.git) ;; *) exit 9;; esac
  [ "$(realdir "${back%/*}")" = "$root" ] || exit 9
  linked=1
else
  common=$gitdir
  linked=0
fi
bad "$common" && exit 9
[ -e "$common/objects/info/alternates" ] && exit 9
printf '@COMMON %s\n@LINKED %s\n' "$common" "$linked"
"""

# needs: base, root, gitdir, common, linked, limit (all checked)
READ = _HELPERS + r"""
unset GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_NAMESPACE GIT_CONFIG \
  GIT_CONFIG_PARAMETERS GIT_CONFIG_COUNT GIT_EXEC_PATH GIT_EXTERNAL_DIFF GIT_SSH GIT_SSH_COMMAND GIT_ASKPASS
export GIT_DIR=$gitdir GIT_COMMON_DIR=$common GIT_WORK_TREE=$root GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
  GIT_OPTIONAL_LOCKS=0 GIT_TERMINAL_PROMPT=0 GIT_NO_LAZY_FETCH=1 GIT_NO_REPLACE_OBJECTS=1 GIT_PAGER=cat PAGER=cat \
  GIT_ALLOW_PROTOCOL=none HOME=/nonexistent XDG_CONFIG_HOME=/nonexistent
git() {
  command git -c core.fsmonitor=false -c core.hooksPath=/dev/null -c core.pager=cat -c core.untrackedCache=false \
    --no-pager --no-optional-locks "$@"
}
[ -f "$gitdir/HEAD" ] && [ -f "$common/HEAD" ] || exit 9
printf '@REF %s\n' "$(git symbolic-ref -q HEAD 2>/dev/null)"
printf '@HEAD %s\n' "$(git rev-parse -q --verify 'HEAD^{commit}' 2>/dev/null)"
printf '@BRANCHES\n'
git for-each-ref --count="$((limit + 1))" '--format=%(refname)%09%(objectname)' refs/heads || exit 11
printf '@WORKTREES\n'
if [ "${common##*/}" = .git ]; then main=$(realdir "${common%/*}") || main=-
elif [ "$linked" = 0 ]; then main=$root
else exit 9; fi
head=$(one "$common/HEAD") || exit 9
bad "$head" && exit 9
printf 'M\t%s\t%s\n' "$main" "$head"
n=0
for d in "$common"/worktrees/*/; do
  d=${d%/}
  [ -e "$d" ] || continue
  [ -L "$d" ] && exit 9
  n=$((n + 1))
  if [ "$n" -gt "$limit" ]; then printf '@MORE\n'; break; fi
  head=$(one "$d/HEAD") || exit 9
  back=$(one "$d/gitdir") || exit 9
  bad "$head" && exit 9
  bad "$back" && exit 9
  case "$back" in /*/.git) ;; *) exit 9;; esac
  real=$(realdir "${back%/*}") || real=-
  lock=0
  [ -e "$d/locked" ] && lock=1
  printf 'W\t%s\t%s\t%s\n' "$real" "$lock" "$head"
done
"""
