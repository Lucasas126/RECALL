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
  [ -f "$1" ] && [ ! -L "$1" ] || return 1
  size=$(wc -c < "$1" | tr -d ' ')
  [ "$size" -gt 0 ] && [ "$size" -le 4096 ] || return 1
  [ "$(tr -cd '\n' < "$1" | wc -c | tr -d ' ')" = 1 ] || return 1
  [ "$(tail -c 1 "$1" | od -An -c | tr -d ' ')" = '\n' ] || return 1
  [ "$(tr -d '\000' < "$1" | wc -c | tr -d ' ')" = "$size" ] || return 1
  IFS= read -r one_line < "$1" || return 1
  printf '%s\n' "$one_line"
}
noinclude() {
  [ -e "$1" ] || return 0
  [ -f "$1" ] && [ ! -L "$1" ] || return 1
  grep -q -i -E '\[[[:space:]]*include' "$1" 2>/dev/null
  [ "$?" = 1 ]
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
  while [ -n "$d" ] && [ "$d" != / ] && [ "$d" != "$base" ]; do
    d=${d%/*}
    [ -n "$d" ] && [ -e "$d/.git" ] && exit 7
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
[ -L "$common/worktrees" ] && exit 9
[ -f "$common/config" ] && noinclude "$common/config" && noinclude "$gitdir/config.worktree" || exit 9
printf '@COMMON %s\n@LINKED %s\n' "$common" "$linked"
"""

# Pinned Git environment and wrapper shared by the scripts that run Git. needs: gitdir, common, root.
_PINNED = r"""
unset GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_NAMESPACE GIT_CONFIG \
  GIT_CONFIG_PARAMETERS GIT_CONFIG_COUNT GIT_EXEC_PATH GIT_EXTERNAL_DIFF GIT_SSH GIT_SSH_COMMAND GIT_ASKPASS
export GIT_DIR=$gitdir GIT_COMMON_DIR=$common GIT_WORK_TREE=$root GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
  GIT_OPTIONAL_LOCKS=0 GIT_TERMINAL_PROMPT=0 GIT_NO_LAZY_FETCH=1 GIT_NO_REPLACE_OBJECTS=1 GIT_PAGER=cat PAGER=cat \
  GIT_ALLOW_PROTOCOL=none HOME=/nonexistent XDG_CONFIG_HOME=/nonexistent
git() {
  command git -c core.fsmonitor=false -c core.hooksPath=/dev/null -c core.pager=cat -c core.untrackedCache=false \
    --no-pager --no-optional-locks "$@"
}
"""

# needs: base, root, gitdir, common, linked, limit (all checked)
READ = _HELPERS + _PINNED + r"""
one "$gitdir/HEAD" >/dev/null && one "$common/HEAD" >/dev/null || exit 9
printf '@REF %s\n' "$(git symbolic-ref -q HEAD 2>/dev/null)"
printf '@HEAD %s\n' "$(git rev-parse -q --verify 'HEAD^{commit}' 2>/dev/null)"
printf '@BRANCHES\n'
git for-each-ref --count="$((limit + 1))" '--format=%(refname)%09%(objectname)' refs/heads || exit 11
printf '@WORKTREES\n'
head=$(one "$common/HEAD") || exit 9
bad "$head" && exit 9
if [ "${common##*/}" = .git ]; then main=${common%/*}; else main=-; fi
printf 'M\t%s\t%s\t-\n' "$main" "$head"
n=0
[ -L "$common/worktrees" ] && exit 9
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
  bad "$d" && exit 9
  case "$back" in /*/.git) ;; *) exit 9;; esac
  lock=0
  [ -e "$d/locked" ] && lock=1
  printf 'W\t%s\t%s\t%s\t%s\n' "${back%/.git}" "$lock" "$head" "$d"
done
"""

# needs: pairs, lines `record<TAB>folder` (`-` as the record for the main worktree) whose folders Python already
# validated: absolute, normalized, inside the working folder, not protected. Prints `ok<TAB>folder` for a folder that is
# its own real path and, for a linked one, whose `.git` file names exactly that record. Nothing else is opened.
VERIFY = _HELPERS + r"""
tab=$(printf '\t')
printf '%s\n' "$pairs" | while IFS=$tab read -r rec dir; do
  [ -n "$dir" ] || continue
  [ "$(realdir "$dir")" = "$dir" ] || continue
  if [ "$rec" != - ]; then
    link=$(one "$dir/.git") || continue
    case "$link" in "gitdir: /"?*) link=${link#gitdir: };; *) continue;; esac
    [ "$link" = "$rec" ] || continue
  fi
  printf 'ok\t%s\n' "$dir"
done
"""

# needs: common, gitdir (already checked). Validates every local config file Git would read for a status call: the common
# `config`, the common `config.worktree` and, for a linked worktree, its own `config.worktree`. Each must be a plain
# file (no symlink), at most 64 KiB, without NUL bytes, parse with `git config --file ... --no-includes` and set no
# include, filter or command-running key. Global and system config are off and nothing else is loaded. Prints nothing;
# exit 0 safe, 9 unsafe or unreadable (fail closed), 10 no git.
STATUS_PREFLIGHT_BODY = r"""
unset GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_NAMESPACE GIT_CONFIG \
  GIT_CONFIG_PARAMETERS GIT_CONFIG_COUNT GIT_CONFIG_KEY_0 GIT_CONFIG_VALUE_0 GIT_DIR GIT_COMMON_DIR GIT_EXEC_PATH
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_TERMINAL_PROMPT=0 HOME=/nonexistent XDG_CONFIG_HOME=/nonexistent
cfgok() {
  [ -f "$1" ] && [ ! -L "$1" ] || return 1
  size=$(wc -c < "$1" | tr -d ' ')
  [ "$size" -le 65536 ] || return 1
  [ "$(tr -d '\000' < "$1" | wc -c | tr -d ' ')" = "$size" ] || return 1
  keys=$(command git config --file "$1" --no-includes --name-only --list 2>/dev/null) || return 1
  printf '%s\n' "$keys" | grep -q -i -E \
    '^(include|includeif)\.|^filter\.|^core\.(fsmonitor|hookspath|sshcommand|pager|editor|askpass|gitproxy)$|^diff\.external$|^diff\..*\.(textconv|command)$'
  [ "$?" = 1 ]
}
cfgopt() { [ ! -e "$1" ] && [ ! -L "$1" ] && return 0; cfgok "$1"; }
bad "$common" && exit 9
bad "$gitdir" && exit 9
cfgok "$common/config" || exit 9
cfgopt "$common/config.worktree" || exit 9
[ "$gitdir" = "$common" ] || cfgopt "$gitdir/config.worktree" || exit 9
exit 0
"""
STATUS_PREFLIGHT = _HELPERS + STATUS_PREFLIGHT_BODY

# Exits 13 when any local config file or pack marks a partial clone (Git could fetch lazily). needs: common, gitdir.
_NO_PARTIAL = r"""
for cf in "$common/config" "$common/config.worktree" "$gitdir/config.worktree"; do
  [ -e "$cf" ] || continue
  keys=$(command git config --file "$cf" --no-includes --name-only --list 2>/dev/null) || exit 9
  printf '%s\n' "$keys" | grep -q -i -E '^extensions\.partialclone$|^core\.partialclonefilter$|^remote\..*\.(promisor|partialclonefilter)$'
  [ "$?" = 1 ] || exit 13
done
for p in "$common"/objects/pack/*.promisor; do [ -e "$p" ] && exit 13; done
"""

# Shared by the scripts that capture one bounded Git output: expects `$tmp/out` (at most limit+1 bytes) and `$tmp/rc` (the
# Git exit status). Fails closed (12 over the limit, 11 anything inconsistent) and leaves `size` and `enc` (base64, one
# line, verified by decoding it back) for the caller's `printf`.
_FRAME_CHECK = r"""
size=$(wc -c < "$tmp/out" | tr -d ' ')
case "$size" in ''|*[!0-9]*) exit 11;; esac
[ "$size" -gt "$limit" ] && exit 12
[ "$(cat "$tmp/rc" 2>/dev/null)" = 0 ] || exit 11
base64 < "$tmp/out" > "$tmp/enc" || exit 11
enc=$(tr -d '\n' < "$tmp/enc") || exit 11
[ "${#enc}" = "$(( (size + 2) / 3 * 4 ))" ] || exit 11
printf '%s' "$enc" | base64 -d | cmp -s - "$tmp/out" || exit 11
"""

# needs: base, root, gitdir, common, limit (digits: maximum bytes of raw `git status` output), all already validated.
# Runs the preflight in a subshell that must end with 0, then, in the same invocation, one `git status --porcelain=v2 -z`
# (renames, untracked files, no submodule traversal, no optional locks so the index is never rewritten). Wire contract on
# success (exit 0), every line ends with LF:
#   @STATUS 1 / @BYTES <n raw bytes> / @DATA / <one base64 line, no wrapping, empty when n is 0> / @END
# Failure prints nothing on stdout: 9 unsafe config or layout, 10 no git, 11 git failed, 12 output over `limit`,
# 13 partial clone (Git could fetch lazily).
_STATUS_TEMPLATE = _HELPERS + r"""
case "$limit" in ''|*[!0-9]*) exit 9;; esac
( """ + STATUS_PREFLIGHT_BODY + r""" )
[ "$?" = 0 ] || exit 9
""" + _PINNED + r"""
cd -P -- "$root" 2>/dev/null || exit 9
""" + _NO_PARTIAL + r"""
tmp=$(mktemp -d "${TMPDIR:-/tmp}/recall-status.XXXXXX") || exit 11
trap 'rm -rf "$tmp"' EXIT
@FILESTATE@{
  git -c status.renames=true -c status.showUntrackedFiles=normal -c status.submoduleSummary=false \
    -c diff.ignoreSubmodules=all -c core.quotePath=false status --porcelain=v2 -z --branch --untracked-files=normal \
    --ignore-submodules=all 2>/dev/null
  echo $? > "$tmp/rc"
} | head -c "$((limit + 1))" > "$tmp/out"
[ "$?" = 0 ] || exit 11
""" + _FRAME_CHECK + r"""
printf '@STATUS 1\n@BYTES %s\n@DATA\n%s\n@END\n' "$size" "$enc"
"""

# Shared start of the scripts that read Git history: preflight, pinned Git, partial clone refusal and the `oid` check.
_GIT_READY = r"""
( """ + STATUS_PREFLIGHT_BODY + r""" )
[ "$?" = 0 ] || exit 9
""" + _PINNED + r"""
cd -P -- "$root" 2>/dev/null || exit 9
""" + _NO_PARTIAL + r"""
oid() { case "$1" in ''|*[!0-9a-f]*) return 1;; esac; [ "${#1}" = 40 ] || [ "${#1}" = 64 ]; }
"""

# Resolves `ref` (a local branch name), HEAD and their unique merge base without revision expressions, network or writes.
# Same preflight, pinned Git and partial clone refusal as STATUS. needs: base, root, gitdir, common, ref (all validated by
# the caller except `ref`). Sets refoid, headoid, baseoid, detached. Exit codes: 9 unsafe config or layout, 10 no git,
# 11 git failed, 13 partial clone, 14 invalid reference name, 15 no such local branch, 16 HEAD is unborn, 17 shallow
# repository, 18 no common history, 19 several merge bases (ambiguous).
# The name may be any valid UTF-8 Git allows in a branch (for example `mejora/a\u00f1adir`): control characters and non UTF-8
# bytes are refused here, `git check-ref-format` decides the rest, and it is only ever used as the quoted, fully qualified
# `refs/heads/<ref>`; it is never expanded, evaluated or parsed as a revision.
_COMPARE_RESOLVE = _HELPERS + _GIT_READY + r"""
utf8() {
  b1=$(printf '[\200-\277]')
  pat=$(printf '([\001-\177]|[\302-\337]%s|\340[\240-\277]%s|[\341-\354]%s%s|\355[\200-\237]%s|[\356\357]%s%s|\360[\220-\277]%s%s|[\361-\363]%s%s%s|\364[\200-\217]%s%s)*' \
    "$b1" "$b1" "$b1" "$b1" "$b1" "$b1" "$b1" "$b1" "$b1" "$b1" "$b1" "$b1" "$b1" "$b1")
  [ "$(printf '%s' "$1" | LC_ALL=C grep -c -x -E "$pat")" = 1 ]
}
case "$ref" in ''|-*) exit 14;; esac
bad "$ref" && exit 14
utf8 "$ref" || exit 14
git check-ref-format "refs/heads/$ref" >/dev/null 2>&1 || exit 14
if git symbolic-ref -q HEAD >/dev/null 2>&1; then detached=0; else detached=1; fi
headoid=$(git rev-parse -q --verify 'HEAD^{commit}' 2>/dev/null)
if ! oid "$headoid"; then
  [ "$detached" = 0 ] && exit 16
  exit 11
fi
git show-ref --verify -q "refs/heads/$ref" >/dev/null 2>&1 || exit 15
[ -e "$common/shallow" ] && exit 17
refoid=$(git rev-parse -q --verify "refs/heads/$ref^{commit}" 2>/dev/null) && oid "$refoid" || exit 11
baseoid=$(git merge-base --all "$refoid" "$headoid" 2>/dev/null)
rc=$?
if [ "$rc" = 1 ] && [ -z "$baseoid" ]; then exit 18; fi
[ "$rc" = 0 ] || exit 11
[ "$(printf '%s\n' "$baseoid" | wc -l | tr -d ' ')" = 1 ] || exit 19
oid "$baseoid" || exit 11
"""

# needs: as `_COMPARE_RESOLVE`. Exit 0 prints, each line ending with LF:
#   @COMPARE 1 / @REF refs/heads/<ref> / @REFOID <oid> / @HEADOID <oid> / @BASEOID <oid> / @DETACHED <0|1> / @END
# Failure prints nothing on stdout (codes of `_COMPARE_RESOLVE`).
COMPARE_BASE = _COMPARE_RESOLVE + r"""
printf '@COMPARE 1\n@REF refs/heads/%s\n@REFOID %s\n@HEADOID %s\n@BASEOID %s\n@DETACHED %s\n@END\n' \
  "$ref" "$refoid" "$headoid" "$baseoid" "$detached"
"""

# needs: as `_COMPARE_RESOLVE` plus limit (digits: maximum raw bytes of the Git output). Computes the ids itself, never
# takes one from the caller, then runs one `git diff-tree -r -z --raw --numstat -M` from the merge base to HEAD. Git may read
# blobs to count lines, but no file content is returned; no external diff or text conversion, no submodule traversal, no pager, no write. Raw output is NUL delimited
# (`:<old mode> <new mode> <old oid> <new oid> <status><NUL><path>[<NUL><new path>]<NUL>` per entry, then one numstat
# record per entry: `<added>\t<deleted>\t<path><NUL>`, or `<added>\t<deleted>\t<NUL><old><NUL><new><NUL>` for a rename or
# copy; `-` counts mean binary). The header is the `@COMPARE` one with `@BYTES <n raw bytes>`, `@DATA`, one base64 line
# (empty when n is 0, identical trees) and `@END`. Exit codes of `_COMPARE_RESOLVE` plus 12 output over `limit`.
COMPARE_DIFF = _COMPARE_RESOLVE + r"""
case "$limit" in ''|*[!0-9]*) exit 9;; esac
tmp=$(mktemp -d "${TMPDIR:-/tmp}/recall-compare.XXXXXX") || exit 11
trap 'rm -rf "$tmp"' EXIT
{
  git -c diff.renames=true -c diff.renameLimit=1000 -c diff.ignoreSubmodules=all -c core.quotePath=false -c diff.external= \
    diff-tree -r -z --raw --numstat -M --no-ext-diff --no-textconv --no-color --no-abbrev "$baseoid" "$headoid" -- 2>/dev/null
  echo $? > "$tmp/rc"
} | head -c "$((limit + 1))" > "$tmp/out"
[ "$?" = 0 ] || exit 11
""" + _FRAME_CHECK + r"""
printf '@COMPARE 1\n@REF refs/heads/%s\n@REFOID %s\n@HEADOID %s\n@BASEOID %s\n@DETACHED %s\n@BYTES %s\n@DATA\n%s\n@END\n' \
  "$ref" "$refoid" "$headoid" "$baseoid" "$detached" "$size" "$enc"
"""

# Resolve the exact local ref once; use immutable commit ids for the rest of this read.
_HISTORY_HEAD = r"""
history_branch=${history_branch:-}
if headref=$(git symbolic-ref -q HEAD 2>/dev/null); then detached=0; else detached=1; fi
headoid=$(git rev-parse -q --verify 'HEAD^{commit}' 2>/dev/null)
if ! oid "$headoid"; then
  [ "$detached" = 0 ] || exit 11
  [ -n "$history_branch" ] || exit 16
  if git show-ref --verify -q "$headref" 2>/dev/null; then exit 11; fi
  headoid=
fi
anchor=$headoid
if [ -n "$history_branch" ]; then
  case "$history_branch" in -*|refs/*) exit 14;; esac
  bad "$history_branch" && exit 14
  [ "$(printf '%s' "$history_branch" | wc -c | tr -d ' ')" -le 255 ] || exit 14
  branchref="refs/heads/$history_branch"
  git check-ref-format "$branchref" >/dev/null 2>&1 || exit 14
  anchor=$(git show-ref --verify --hash "$branchref" 2>/dev/null) || exit 15
  oid "$anchor" && [ "$(git cat-file -t "$anchor" 2>/dev/null)" = commit ] || exit 11
fi
[ -e "$common/shallow" ] && exit 17
pin_tip() {
  oid "$1" && [ "${#1}" = "${#anchor}" ] || exit 20
  [ "$(git rev-parse -q --verify "$1^{commit}" 2>/dev/null)" = "$1" ] || exit "$2"
  git merge-base --is-ancestor "$1" "$anchor" >/dev/null 2>&1
  case "$?" in 0) ;; 1) exit "$2";; *) exit 11;; esac
}
"""

# needs: base, root, gitdir, common, count (digits, 1 to 200 commits per page), skip (digits, at most 7), tip (empty for the
# first page, else a full object id returned by an earlier page), limit (digits: maximum raw bytes), all validated by the
# caller except as checked here. Same preflight, pinned Git and partial clone refusal as STATUS. Lists the commits reachable
# from `tip` (HEAD when empty; the id is resolved here and a continuation `tip` must be a commit that HEAD still reaches), in
# `--topo-order`, skipping `skip` and returning at most `count + 1` (the extra one only tells the caller more exist). Only the
# id, parent ids, author display name, author time (seconds) and subject are read: no email, body, patch, note, signature
# or mailmap. Raw output is five NUL terminated fields per commit. Exit codes of `_COMPARE_RESOLVE` that apply (9, 10, 11, 12,
# 13, 16, 17) plus 20 `tip` is not an object id of the repository's width, 21 `tip` is not a commit reachable from HEAD.
# Scoped reads resolve `history_branch` in refs/heads and pin against it instead. The extra frame prefix is
# @HISTORYBRANCH and @HISTORYTIP; HEAD remains real and may be empty when unborn. Codes 14/15: invalid/missing branch; 27: stale tip.
# Wire contract on success, every line ending with LF:
#   @HISTORY 1 / @HEADOID <oid> / @TIPOID <oid> / @SKIP <n> / @DETACHED <0|1> / @BYTES <n> / @DATA / <one base64 line> / @END
HISTORY = _HELPERS + _GIT_READY + r"""
case "$limit" in ''|*[!0-9]*) exit 9;; esac
case "$count" in ''|*[!0-9]*) exit 9;; esac
case "$skip" in ''|*[!0-9]*) exit 9;; esac
[ "${#count}" -le 3 ] && [ "$count" -ge 1 ] && [ "$count" -le 200 ] || exit 9
[ "${#skip}" -le 7 ] || exit 9
""" + _HISTORY_HEAD + r"""
if [ -z "$tip" ]; then
  tip=$anchor
elif [ -n "$history_branch" ]; then
  pin_tip "$tip" 27
else
  pin_tip "$tip" 21
fi
tmp=$(mktemp -d "${TMPDIR:-/tmp}/recall-history.XXXXXX") || exit 11
trap 'rm -rf "$tmp"' EXIT
{
  git -c i18n.logOutputEncoding=UTF-8 -c log.showSignature=false -c core.quotePath=false log --topo-order -z --no-mailmap \
    --no-notes --no-color --no-decorate --no-show-signature --no-abbrev --max-count="$((count + 1))" --skip="$skip" \
    --format='%H%x00%P%x00%an%x00%at%x00%s' "$tip" -- 2>/dev/null
  echo $? > "$tmp/rc"
} | head -c "$((limit + 1))" > "$tmp/out"
[ "$?" = 0 ] || exit 11
""" + _FRAME_CHECK + r"""
if [ -n "$history_branch" ]; then printf '@HISTORYBRANCH %s\n@HISTORYTIP %s\n' "$history_branch" "$tip"; fi
printf '@HISTORY 1\n@HEADOID %s\n@TIPOID %s\n@SKIP %s\n@DETACHED %s\n@BYTES %s\n@DATA\n%s\n@END\n' \
  "$headoid" "$tip" "$skip" "$detached" "$size" "$enc"
"""

# needs: as `HISTORY` but with commit (a full object id of the repository's width), parent (empty for the default, else
# digits: the 1-based index into the commit's own parent list) and limit (digits: maximum raw bytes of the diff) instead of
# count, skip and tip. The commit must be a commit that HEAD reaches (HEAD itself counts); it is never an expression and the
# parent is never an id from the caller: the parent list is read from the commit itself. The diff is the one of
# `COMPARE_DIFF` (`diff-tree -r -z --raw --numstat -M`) from the selected parent to the commit; a root commit is compared with
# the empty tree (computed without writing) and takes no selector. No patch, body, email or file content is returned.
# Exit codes of `HISTORY` plus 22 invalid parent selector (not digits, zero, beyond the parent list, or any selector on a
# root commit) and 12 for output over `limit`, or metadata over 16 KiB. Exit 0 prints, each line ending with LF:
#   @COMMIT 1 / @HEADOID <oid> / @COMMITOID <oid> / @PARENTS <oids separated by space, empty for a root> /
#   @PARENT <index, empty for a root> / @BASEOID <oid of the parent, or of the empty tree> / @DETACHED <0|1> /
#   @META <one base64 line: the five NUL terminated fields of one `HISTORY` record> / @BYTES <n> / @DATA / <base64> / @END
# Shared by `COMMIT_DIFF` and `COMMIT_FILE_DIFF`: validates `limit` and `parent`, resolves HEAD and checks that `commit` is a full
# commit id reachable from HEAD, or from the required `history_tip` of a scoped read. Exit 26 is an invalid scoped tip. Reads its record (`$tmp/meta`, bounded, verified) and selects the parent. Sets headoid, detached,
# meta, parents, count, index and baseoid (the selected parent, or the empty tree for a root commit); needs `tmp` unset.
_COMMIT_RESOLVE = r"""
case "$limit" in ''|*[!0-9]*) exit 9;; esac
case "$parent" in *[!0-9]*) exit 22;; esac
[ "${#parent}" -le 3 ] || exit 22
""" + _HISTORY_HEAD + r"""
if [ -n "$history_branch" ]; then
  [ -n "$history_tip" ] || exit 26
  oid "$history_tip" && [ "${#history_tip}" = "${#anchor}" ] || exit 26
  pin_tip "$history_tip" 27
  anchor=$history_tip
fi
pin_tip "$commit" 21
tmp=$(mktemp -d "${TMPDIR:-/tmp}/recall-commit.XXXXXX") || exit 11
trap 'rm -rf "$tmp"' EXIT
{
  git -c i18n.logOutputEncoding=UTF-8 -c log.showSignature=false -c core.quotePath=false log -1 --no-walk -z --no-mailmap \
    --no-notes --no-color --no-decorate --no-show-signature --no-abbrev --format='%H%x00%P%x00%an%x00%at%x00%s' "$commit" -- \
    2>/dev/null
  echo $? > "$tmp/mrc"
} | head -c 16385 > "$tmp/meta"
[ "$?" = 0 ] || exit 11
msize=$(wc -c < "$tmp/meta" | tr -d ' ')
case "$msize" in ''|*[!0-9]*) exit 11;; esac
[ "$msize" -gt 16384 ] && exit 12
[ "$msize" -gt 0 ] && [ "$(cat "$tmp/mrc" 2>/dev/null)" = 0 ] || exit 11
base64 < "$tmp/meta" > "$tmp/menc" || exit 11
meta=$(tr -d '\n' < "$tmp/menc") || exit 11
[ "${#meta}" = "$(( (msize + 2) / 3 * 4 ))" ] || exit 11
printf '%s' "$meta" | base64 -d | cmp -s - "$tmp/meta" || exit 11
# the parent list comes from the bounded record above (second NUL terminated field), checked here once more
[ "$(tr -cd '\000' < "$tmp/meta" | wc -c | tr -d ' ')" = 5 ] || exit 11
parents=$(tr '\000' '\n' < "$tmp/meta" | sed -n 2p) || exit 11
[ "$(tr '\000' '\n' < "$tmp/meta" | sed -n 1p)" = "$commit" ] || exit 11
for p in $parents; do oid "$p" && [ "${#p}" = "${#commit}" ] || exit 11; done
set -- $parents
count=$#
if [ "$count" = 0 ]; then
  [ -z "$parent" ] || exit 22
  index=
  baseoid=$(git hash-object -t tree --stdin < /dev/null 2>/dev/null) && oid "$baseoid" || exit 11
else
  [ -n "$parent" ] || parent=1
  [ "${parent#0}" = "$parent" ] && [ "$parent" -le "$count" ] || exit 22
  index=$parent
  shift "$((parent - 1))"
  baseoid=$1
fi
"""

COMMIT_DIFF = _HELPERS + _GIT_READY + _COMMIT_RESOLVE + r"""{
  if [ "$count" = 0 ]; then
    git -c diff.renames=true -c diff.renameLimit=1000 -c diff.ignoreSubmodules=all -c core.quotePath=false -c diff.external= \
      diff-tree --root --no-commit-id -r -z --raw --numstat -M --no-ext-diff --no-textconv --no-color --no-abbrev "$commit" -- 2>/dev/null
  else
    git -c diff.renames=true -c diff.renameLimit=1000 -c diff.ignoreSubmodules=all -c core.quotePath=false -c diff.external= \
      diff-tree -r -z --raw --numstat -M --no-ext-diff --no-textconv --no-color --no-abbrev "$baseoid" "$commit" -- 2>/dev/null
  fi
  echo $? > "$tmp/rc"
} | head -c "$((limit + 1))" > "$tmp/out"
[ "$?" = 0 ] || exit 11
""" + _FRAME_CHECK + r"""
if [ -n "$history_branch" ]; then printf '@HISTORYBRANCH %s\n@HISTORYTIP %s\n' "$history_branch" "$history_tip"; fi
printf '@COMMIT 1\n@HEADOID %s\n@COMMITOID %s\n@PARENTS %s\n@PARENT %s\n@BASEOID %s\n@DETACHED %s\n@META %s\n@BYTES %s\n@DATA\n%s\n@END\n' \
  "$headoid" "$commit" "$parents" "$index" "$baseoid" "$detached" "$meta" "$size" "$enc"
"""

# Path and limit validation of the single-file diff scripts, independent of any HEAD lookup: `limit` is digits, `path` is one
# literal relative path (no control characters, no empty, `.` or `..` component, no `.git` component). Exit 9 or 22.
_FILE_DIFF_PATH = r"""
case "$limit" in ''|*[!0-9]*) exit 9;; esac
bad "$path" && exit 22
lc=$(printf '%s' "$path" | tr 'A-Z' 'a-z')
case "$path" in ''|/*|*/|*//*|.|..|./*|*/.|*/./*|../*|*/..|*/../*) exit 22;; esac
case "$lc" in .git|.git/*|*/.git|*/.git/*) exit 22;; esac
unset GIT_DIFF_OPTS GIT_ICASE_PATHSPECS GIT_GLOB_PATHSPECS GIT_NOGLOB_PATHSPECS
export GIT_LITERAL_PATHSPECS=1
"""


# The state of the active file of a `staged`, `unstaged` or `net` diff: a digest of the cheap metadata that diff depends on, never of
# its content or of any other file. needs: root (the current folder), tmp, limit (digits), path (one literal relative file) and
# statekind. Inputs: staged = the HEAD id, the HEAD entry and the index entry of the path; unstaged = the index entry and the
# identity of the working tree path; net = all three. The working tree identity is one `stat` of the path (type, device, inode, size,
# mtime and ctime with sub-second digits, mode) when no component is a symlink, `link` when one is, `nonfile` when a component is
# missing; no file is opened or read. Exit 22 invalid path or kind, 11 anything inconsistent. Prints one line:
#   @FILESTATE 1 <64 hex>
_FILE_STATE_BODY = r"""
case "$statekind" in staged|unstaged|net) ;; *) exit 22;; esac
fsheadoid=$(git rev-parse -q --verify 'HEAD^{commit}' 2>/dev/null) || fsheadoid=-
command -v sha256sum >/dev/null 2>&1 || exit 11
# Only the entry of exactly `path` counts. A literal pathspec naming a directory lists every descendant (`ls-files`) or the
# subtree id (`ls-tree`), and `stat` of a directory moves with its children: any of those would leak the state of files this
# grant never named. So the NUL-terminated listing is read into a file cut at a fixed size (the producer's own exit code is kept
# in a file, never a pipe status) and used only when it is complete, has at most 3 records (the stages of one conflicted file),
# has no LF at all (a legal descendant name may hold LF or TAB, and a record holding LF is never `<fields><TAB>path`) and EVERY
# record is `<fields><TAB>` followed by exactly `path` after the FIRST tab (a descendant like `path/x<TAB>path` never matches).
# Anything else (a directory, a cut or partly parsed listing) contributes the stable marker `nonfile`; nothing partial is ever
# hashed. No entry, a directory and a missing path are all `nonfile`, so the first or last child of a directory never moves its token. The HEAD commit id is never hashed (a commit moves with any file), only the entry of `path` in it. HEAD blobs must be mode 100644 or 100755. A non-file in the working tree is `nonfile` too. A path is never a TAB.
fstab=$(printf '\t')
fsexact() {
  fsway=$1
  shift
  { git "$@" 2>/dev/null; echo $? > "$tmp/fs.cut"; } | head -c 65537 > "$tmp/fs.l"
  fssz=$(wc -c < "$tmp/fs.l" | tr -d ' ')
  if [ "$fssz" -gt 65536 ]; then printf 'nonfile\n'; return 0; fi
  [ "$(cat "$tmp/fs.cut" 2>/dev/null)" = 0 ] || return 1
  fsk=$(tr -cd '\000' < "$tmp/fs.l" | wc -c | tr -d ' ')
  if [ "$fsk" = 0 ]; then printf 'nonfile\n'; return 0; fi
  if [ "$fsk" -gt 3 ] || [ "$(tr -cd '\n' < "$tmp/fs.l" | wc -c | tr -d ' ')" != 0 ] \
     || [ "$(tail -c 1 "$tmp/fs.l" | od -An -tx1 | tr -d ' ')" != 00 ]; then printf 'nonfile\n'; return 0; fi
  tr '\000' '\n' < "$tmp/fs.l" > "$tmp/fs.r"
  : > "$tmp/fs.o"
  while IFS= read -r fsl; do
    case "$fsl" in *"$fstab"*) ;; *) printf 'nonfile\n'; return 0;; esac
    [ "${fsl#*"$fstab"}" = "$path" ] || { printf 'nonfile\n'; return 0; }
    if [ "$fsway" = tree ]; then
      case "${fsl%%"$fstab"*}" in "100644 blob "*|"100755 blob "*) ;; *) printf 'nonfile\n'; return 0;; esac
    fi
    printf '%s\n' "$fsl" >> "$tmp/fs.o"
  done < "$tmp/fs.r"
  cat "$tmp/fs.o"
}
fswt() {
  rest=$path
  cur=.
  while [ -n "$rest" ]; do
    part=${rest%%/*}
    if [ "$part" = "$rest" ]; then rest=; else rest=${rest#*/}; fi
    cur=$cur/$part
    if [ -L "$cur" ]; then printf 'link\n'; return 0; fi
    if [ ! -e "$cur" ]; then printf 'nonfile\n'; return 0; fi
  done
  if [ ! -f "$cur" ]; then printf 'nonfile\n'; return 0; fi
  stat -c '%F:%d:%i:%s:%Y.%y:%Z.%z:%f' -- "$cur" 2>/dev/null
}
fsmaterial() {
  if [ "$statekind" != unstaged ]; then
    printf 'head %s\n' "$([ "$fsheadoid" = - ] && echo none || echo commit)"
    if [ "$fsheadoid" != - ]; then fsexact tree ls-tree -z "$fsheadoid" -- "$path" || return 1; fi
  fi
  printf '\nindex\n'
  fsexact index ls-files -s -z -- "$path" || return 1
  if [ "$statekind" != staged ]; then printf '\nworktree\n'; fswt || return 1; fi
}
{ fsmaterial; echo $? > "$tmp/fs.rc"; } | sha256sum > "$tmp/fs.out" 2>/dev/null
[ "$(cat "$tmp/fs.rc" 2>/dev/null)" = 0 ] || exit 11
read -r fsdigest fsrest < "$tmp/fs.out" || exit 11
[ "${#fsdigest}" = 64 ] && [ "$fsrest" = "-" ] || exit 11
fsline=$(printf '@FILESTATE 1 %s\n' "$fsdigest"; printf x); fsline=${fsline%x}
"""
# the conditional status poll prints the line itself, first
_FILE_STATE = _FILE_DIFF_PATH + _FILE_STATE_BODY + r"""
printf '%s' "$fsline"
"""
# the local diff scripts: only when the caller asks (`statekind` assigned), after every guard and before the diff is read; the
# line is printed first on success, never on a failure
_FOLD = r"""
if [ -n "${statekind:-}" ]; then
""" + _FILE_STATE_BODY + r"""
fi
"""
_FOLD_PRINT = r"""[ -z "${fsline:-}" ] || printf '%s' "$fsline"
"""

STATUS = _STATUS_TEMPLATE.replace("@FILESTATE@", "")
# `STATUS` plus the file state of `path` and `statekind`, printed first: the single run of a conditional status poll.
STATUS_FILE = _STATUS_TEMPLATE.replace("@FILESTATE@", _FILE_STATE)

# Shared start of the worktree and index diff scripts: the path rules, then pins HEAD (`headoid`) and refuses shallow.
_FILE_DIFF_START = _FILE_DIFF_PATH + r"""
headoid=$(git rev-parse -q --verify 'HEAD^{commit}' 2>/dev/null)
oid "$headoid" || exit 16
[ -e "$common/shallow" ] && exit 17
"""

# needs: base, root, gitdir, common, path (one tracked file, relative to the root, no control characters, no empty, `.` or `..`
# component, no `.git` component) and limit (digits: maximum raw bytes of the patch). Same preflight, pinned Git and partial
# clone refusal as STATUS. Internal contract of the staged (HEAD to index) diff of ONE regular file; no service uses it yet.
# The path is only ever a literal pathspec after `--` (GIT_LITERAL_PATHSPECS=1): no glob, magic or revision. The index entry
# and the HEAD entry are read first and must each be exactly that path as a regular file (mode 100644 or 100755, stage 0);
# a missing HEAD entry (added), a missing index entry (deleted, or the other side of a rename), a symlink, a gitlink, a
# directory or a conflict is refused with 23 and never shown as a plain change: renames are not detected (`--no-renames`)
# and are therefore refused on both paths. Identical entries are the distinct success `@CHANGED 0` with no patch. Otherwise
# one `git diff --cached -U3` of that path runs with no external diff, text conversion, color, prefix or context from config,
# it is taken against the pinned HEAD id, its output is bounded at the source, and afterwards (also when unchanged) the entries and HEAD are read again: any drift is 11. The patch is raw bytes for
# `parse_file_diff`, which never trusts its paths; binary files give Git's one-line summary. Exit codes of `STATUS` (9, 10, 11,
# 12, 13) plus 16 HEAD is unborn, 17 shallow repository, 22 invalid path, 23 unsupported entry, 24 no such tracked path.
# Exit 0 prints, each line ending with LF:
#   @STAGEDDIFF 1 / @HEADOID <oid> / @OLDMODE <mode> / @NEWMODE <mode> / @OLDOID <oid> / @NEWOID <oid> / @CHANGED <0|1> / @BYTES <n> / @DATA /
#   <one base64 line, empty when not changed> / @END
# Fingerprint of the whole index: the SHA-1 (or, for a repository with 64 digit ids, SHA-256) of exactly the bytes of
# `git ls-files -s -z` (stage, mode, id and path of every entry), streamed through a pipe so memory and disk stay bounded
# whatever the index size; nothing is written but two status words. Needs `tmp` and `headoid`. `indexfp` sets `fp` (never use it
# in a command substitution, where `exit` would not stop the script) and exits 11 unless the listing AND the digest tool both
# finished with status 0 and printed one digest of the expected width.
_INDEX_FP = r"""
indexfp() {
  fp=
  rm -f "$tmp/fp.l" "$tmp/fp.d" "$tmp/fp.out"
  if [ "${#headoid}" = 64 ]; then tool=sha256sum; width=64; else tool=sha1sum; width=40; fi
  command -v "$tool" >/dev/null 2>&1 || exit 11
  { git ls-files -s -z 2>/dev/null; echo $? > "$tmp/fp.l"; } | { "$tool" 2>/dev/null > "$tmp/fp.out"; echo $? > "$tmp/fp.d"; }
  [ "$(cat "$tmp/fp.l" 2>/dev/null)" = 0 ] && [ "$(cat "$tmp/fp.d" 2>/dev/null)" = 0 ] || exit 11
  [ "$(wc -l < "$tmp/fp.out" | tr -d ' ')" = 1 ] || exit 11
  read -r fp rest < "$tmp/fp.out" || exit 11
  [ "${#fp}" = "$width" ] && oid "$fp" && [ "$rest" = "-" ] || exit 11
}
"""

STAGED_FILE_DIFF = _HELPERS + _GIT_READY + _FILE_DIFF_START + r"""
tmp=$(mktemp -d "${TMPDIR:-/tmp}/recall-staged.XXXXXX") || exit 11
trap 'rm -rf "$tmp"' EXIT
""" + _INDEX_FP + r"""
tab=$(printf '\t')
rn=0
entries() {
  git ls-files -s -z -- "$path" 2>/dev/null > "$tmp/idx" || exit 11
  git ls-tree -z "$headoid" -- "$path" 2>/dev/null > "$tmp/head" || exit 11
  ic=$(tr -cd '\000' < "$tmp/idx" | wc -c | tr -d ' ')
  hc=$(tr -cd '\000' < "$tmp/head" | wc -c | tr -d ' ')
  if [ "$rn" = 1 ]; then
    git ls-files -s -z -- "$oldpath" 2>/dev/null > "$tmp/oidx" || exit 11
    git ls-tree -z "$headoid" -- "$oldpath" 2>/dev/null > "$tmp/ohead" || exit 11
  fi
}
case "${want:-}" in ''|A|D) [ -z "${oldpath:-}" ] || exit 23;; R) rn=1;; *) exit 23;; esac
if [ "$rn" = 1 ]; then
  # a rename: the destination only in the index, the literal `oldpath` (never a client value) only in HEAD
  [ -n "${oldpath:-}" ] || exit 23
  bad "$oldpath" && exit 22
  case "$oldpath" in /*|*/|*//*|.|..|./*|*/.|*/./*|../*|*/..|*/../*) exit 22;; esac
  case "$(printf '%s' "$oldpath" | tr 'A-Z' 'a-z')" in .git|.git/*|*/.git|*/.git/*) exit 22;; esac
  [ "$oldpath" != "$path" ] || exit 23
fi
entries
if [ -n "${want:-}" ]; then
  indexfp
  [ "${xhead:-}" = "$headoid" ] && [ -n "${xindex:-}" ] && [ "$fp" = "$xindex" ] || exit 25
fi
[ "$ic" = 0 ] && [ "$hc" = 0 ] && exit 24
if [ "$rn" = 1 ]; then
  [ "$ic" = 1 ] && [ "$hc" = 0 ] || exit 23
  [ "$(tr -cd '\000' < "$tmp/oidx" | wc -c | tr -d ' ')" = 0 ] && [ "$(tr -cd '\000' < "$tmp/ohead" | wc -c | tr -d ' ')" = 1 ] || exit 23
elif [ "${want:-}" = A ] && [ "$ic" = 1 ] && [ "$hc" = 0 ]; then
  :
elif [ "${want:-}" = D ] && [ "$ic" = 0 ] && [ "$hc" = 1 ]; then
  :
else
  [ "$ic" = 1 ] && [ "$hc" = 1 ] && [ -z "${want:-}" ] || exit 23
fi
# `<mode> <oid> <stage><TAB><path>` and `<mode> <type> <oid><TAB><path>`; control characters are refused above, so one line each
oldmode= oldoid= newmode= newoid=
if [ "$ic" = 1 ]; then
  irec=$(tr '\000' '\n' < "$tmp/idx")
  [ "${irec#*"$tab"}" = "$path" ] || exit 23
  set -- ${irec%%"$tab"*}
  newmode=$1 newoid=$2 stage=$3
  [ "$stage" = 0 ] || exit 23
  case "$newmode" in 100644|100755) ;; *) exit 23;; esac
  oid "$newoid" || exit 11
fi
if [ "$hc" = 1 ] || [ "$rn" = 1 ]; then
  if [ "$rn" = 1 ]; then hrec=$(tr '\000' '\n' < "$tmp/ohead"); hpath=$oldpath; else hrec=$(tr '\000' '\n' < "$tmp/head"); hpath=$path; fi
  [ "${hrec#*"$tab"}" = "$hpath" ] || exit 23
  set -- ${hrec%%"$tab"*}
  oldmode=$1 oldtype=$2 oldoid=$3
  [ "$oldtype" = blob ] || exit 23
  case "$oldmode" in 100644|100755) ;; *) exit 23;; esac
  oid "$oldoid" || exit 11
fi
""" + _FOLD + r"""
if [ "$rn" = 0 ] && [ "$ic" = 1 ] && [ "$hc" = 1 ] && [ "$newmode" = "$oldmode" ] && [ "$newoid" = "$oldoid" ]; then
  size=0
  enc=
  changed=0
else
  changed=1
  if [ "$rn" = 1 ]; then
    # Git itself must pair exactly these two literal paths (one record, status R, the ids and modes read above)
    git -c diff.renames=true -c diff.renameLimit=1000 -c diff.ignoreSubmodules=all -c core.quotePath=false -c diff.external= \
      diff-index --cached -r -z --raw -M --no-ext-diff --no-textconv --no-color --no-abbrev "$headoid" -- "$oldpath" "$path" \
      2>/dev/null | head -c 8192 | tr '\000' '\n' > "$tmp/raw"
    [ "$(wc -l < "$tmp/raw" | tr -d ' ')" = 3 ] || exit 23
    [ "$(sed -n 2p "$tmp/raw")" = "$oldpath" ] && [ "$(sed -n 3p "$tmp/raw")" = "$path" ] || exit 23
    case "$(sed -n 1p "$tmp/raw")" in ":$oldmode $newmode $oldoid $newoid R"[0-9][0-9][0-9]) ;; *) exit 23;; esac
  fi
  {
    if [ "$rn" = 1 ]; then
      git -c diff.external= -c diff.noprefix=false -c diff.mnemonicPrefix=false -c diff.context=3 -c diff.renames=true \
        -c diff.renameLimit=1000 -c diff.ignoreSubmodules=all -c diff.algorithm=default -c color.ui=false -c core.quotePath=false \
        diff --cached --no-ext-diff --no-textconv -M --no-color --no-color-moved --no-abbrev --diff-algorithm=default \
        --src-prefix=a/ --dst-prefix=b/ -U3 "$headoid" -- "$oldpath" "$path" 2>/dev/null
    else
      git -c diff.external= -c diff.noprefix=false -c diff.mnemonicPrefix=false -c diff.context=3 -c diff.renames=false \
        -c diff.ignoreSubmodules=all -c diff.algorithm=default -c color.ui=false -c core.quotePath=false \
        diff --cached --no-ext-diff --no-textconv --no-renames --no-color --no-color-moved --no-abbrev --diff-algorithm=default \
        --src-prefix=a/ --dst-prefix=b/ -U3 "$headoid" -- "$path" 2>/dev/null
    fi
    echo $? > "$tmp/rc"
  } | head -c "$((limit + 1))" > "$tmp/out"
  [ "$?" = 0 ] || exit 11
""" + _FRAME_CHECK + r"""
  # an intent-to-add entry has an index record but no patch
  if [ "$size" -le 0 ]; then [ -n "${want:-}" ] && exit 23; exit 11; fi
fi
cp "$tmp/idx" "$tmp/idx0" && cp "$tmp/head" "$tmp/head0" || exit 11
if [ "$rn" = 1 ]; then cp "$tmp/oidx" "$tmp/oidx0" && cp "$tmp/ohead" "$tmp/ohead0" || exit 11; fi
entries
cmp -s "$tmp/idx" "$tmp/idx0" && cmp -s "$tmp/head" "$tmp/head0" || exit 11
if [ "$rn" = 1 ]; then cmp -s "$tmp/oidx" "$tmp/oidx0" && cmp -s "$tmp/ohead" "$tmp/ohead0" || exit 11; fi
[ "$(git rev-parse -q --verify 'HEAD^{commit}' 2>/dev/null)" = "$headoid" ] || exit 11
if [ -n "${want:-}" ]; then indexfp; [ "$fp" = "$xindex" ] || exit 25; fi
""" + _FOLD_PRINT + r"""printf '@STAGEDDIFF 1\n@HEADOID %s\n@OLDMODE %s\n@NEWMODE %s\n@OLDOID %s\n@NEWOID %s\n@OLDPATH %s\n@CHANGED %s\n@BYTES %s\n@DATA\n%s\n@END\n' \
  "$headoid" "$oldmode" "$newmode" "$oldoid" "$newoid" "$([ "$rn" = 1 ] && printf '%s' "$oldpath")" "$changed" "$size" "$enc"
"""

# needs: base, root, gitdir, common, limit (digits). Metadata of the staged (HEAD to index) comparison of the whole project, used
# only to classify one file as a genuine addition or deletion: one bounded `git diff-index --cached -z --raw --numstat -M` against
# the pinned HEAD (the same record format as `COMPARE_DIFF`; intent-to-add entries do not appear, nothing in the working tree or
# of the untracked files is read, no content is returned, nothing is written). The fingerprint of the whole index is taken before
# and after and must agree (11 otherwise). Exit codes of `STATUS` (9 to 13), 16 unborn HEAD, 17 shallow. Exit 0 prints:
#   @STAGEDCOMPARE 1 / @HEADOID <oid> / @INDEXFP <oid> / @BYTES <n> / @DATA / <one base64 line> / @END
STAGED_COMPARE = _HELPERS + _GIT_READY + r"""
case "$limit" in ''|*[!0-9]*) exit 9;; esac
headoid=$(git rev-parse -q --verify 'HEAD^{commit}' 2>/dev/null)
oid "$headoid" || exit 16
[ -e "$common/shallow" ] && exit 17
tmp=$(mktemp -d "${TMPDIR:-/tmp}/recall-stagedcmp.XXXXXX") || exit 11
trap 'rm -rf "$tmp"' EXIT
""" + _INDEX_FP + r"""
indexfp
fp1=$fp
{
  git -c diff.renames=true -c diff.renameLimit=1000 -c diff.ignoreSubmodules=all -c core.quotePath=false -c diff.external= \
    diff-index --cached -z --raw --numstat -M --no-ext-diff --no-textconv --no-color --no-abbrev "$headoid" -- 2>/dev/null
  echo $? > "$tmp/rc"
} | head -c "$((limit + 1))" > "$tmp/out"
[ "$?" = 0 ] || exit 11
""" + _FRAME_CHECK + r"""
indexfp
[ "$fp" = "$fp1" ] || exit 11
[ "$(git rev-parse -q --verify 'HEAD^{commit}' 2>/dev/null)" = "$headoid" ] || exit 11
printf '@STAGEDCOMPARE 1\n@HEADOID %s\n@INDEXFP %s\n@BYTES %s\n@DATA\n%s\n@END\n' "$headoid" "$fp1" "$size" "$enc"
"""

# needs: as `STAGED_FILE_DIFF`. Internal contract of the unstaged (index to working tree) diff of ONE already tracked regular
# file; no service uses it yet. Same path rules, literal pathspec, pinned Git, bounds and exit codes as `STAGED_FILE_DIFF`
# (9, 10, 11, 12, 13, 16, 17, 22, 23, 24). The file must be a regular file in HEAD and a stage 0 regular file in the index
# (mode 100644 or 100755); anything else (added, intent-to-add, deleted, symlink, gitlink, conflict, rename) is 23. In the
# working tree no component of the path may be a symlink and the last one must be a regular file: a missing file, a type change
# (symlink, directory, fifo, device) or a symlinked parent is 23, never followed. Git runs `diff-files -p` (plumbing: unlike
# porcelain `diff` it never refreshes and rewrites the index, even with stale stat data) with no external diff or text
# conversion; a clean filter could only run when one is configured, which the preflight refuses (9).
# Identical content is the distinct success `@CHANGED 0`. Before and after Git runs, the index entry, the HEAD id and the file's identity (device, inode, size, mtime, type) are read and any
# difference is 11 (the identity needs GNU `stat`). Exit 0 prints, each line ending with LF:
#   @UNSTAGEDDIFF 1 / @HEADOID <oid> / @INDEXMODE <mode> / @INDEXOID <oid> / @CHANGED <0|1> / @BYTES <n> / @DATA / <one base64 line> / @END
_TRACKED_FILE_DIFF = _HELPERS + _GIT_READY + _FILE_DIFF_START + r"""
tmp=$(mktemp -d "${TMPDIR:-/tmp}/recall-unstaged.XXXXXX") || exit 11
trap 'rm -rf "$tmp"' EXIT
""" + _INDEX_FP + r"""
tab=$(printf '\t')
rn=0
entries() {
  git ls-files -s -z -- "$path" 2>/dev/null > "$tmp/idx" || exit 11
  git ls-tree -z "$headoid" -- "$path" 2>/dev/null > "$tmp/head" || exit 11
  ic=$(tr -cd '\000' < "$tmp/idx" | wc -c | tr -d ' ')
  hc=$(tr -cd '\000' < "$tmp/head" | wc -c | tr -d ' ')
  if [ "$rn" = 1 ]; then
    git ls-files -s -z -- "$oldpath" 2>/dev/null > "$tmp/oidx" || exit 11
    git ls-tree -z "$headoid" -- "$oldpath" 2>/dev/null > "$tmp/ohead" || exit 11
  fi
}
# a regular file, no symlink in any component below the root (the root is already its own real path)
worktree() {
  rest=$path
  cur=.
  while [ -n "$rest" ]; do
    part=${rest%%/*}
    if [ "$part" = "$rest" ]; then rest=; else rest=${rest#*/}; fi
    cur=$cur/$part
    [ -L "$cur" ] && return 1
    [ -e "$cur" ] || return 1
    if [ -n "$rest" ]; then [ -d "$cur" ] || return 1; fi
  done
  [ -f "$cur" ] || return 1
  stat -c '%d:%i:%s:%Y.%y:%f' -- "$cur" 2>/dev/null > "$tmp/wt" || exit 11
}
# the path is genuinely absent: every existing component is a real, readable and searchable directory (no symlink anywhere,
# not even a dangling one) and the first missing one is neither a file, a link nor hidden behind a denied permission
absent() {
  rest=$path
  cur=.
  while [ -n "$rest" ]; do
    part=${rest%%/*}
    if [ "$part" = "$rest" ]; then rest=; else rest=${rest#*/}; fi
    next=$cur/$part
    [ -L "$next" ] && return 1
    if [ ! -e "$next" ]; then
      [ -d "$cur" ] && [ -r "$cur" ] && [ -x "$cur" ] || return 1
      echo absent > "$tmp/wt"
      return 0
    fi
    [ -n "$rest" ] && { [ -d "$next" ] || return 1; }
    cur=$next
  done
  return 1
}
case "${want:-}" in ''|D|A) [ -z "${oldpath:-}" ] || exit 23;; R) rn=1;; *) exit 23;; esac
if [ "$rn" = 1 ]; then
  # edits at the destination of a rename staged in the index: the literal `oldpath` (the server's own classification, never a
  # client value) is only in HEAD, the destination only in the index
  [ -n "${oldpath:-}" ] || exit 23
  bad "$oldpath" && exit 22
  case "$oldpath" in /*|*/|*//*|.|..|./*|*/.|*/./*|../*|*/..|*/../*) exit 22;; esac
  case "$(printf '%s' "$oldpath" | tr 'A-Z' 'a-z')" in .git|.git/*|*/.git|*/.git/*) exit 22;; esac
  [ "$oldpath" != "$path" ] || exit 23
fi
entries
[ "$ic" = 0 ] && [ "$hc" = 0 ] && exit 24
# a staged deletion (HEAD entry, no index entry; the net diff only) or a staged addition (index entry, no HEAD entry), asked
# for with the pins of the staged comparison that called it genuine; the index must still be the one that was classified
gone=0 fresh=0
if [ "$ic" = 0 ] && [ "$hc" = 1 ] && [ "${want:-}" = D ] && [ "@STAGEDD@" = 1 ]; then
  gone=1
elif [ "$ic" = 1 ] && [ "$hc" = 0 ] && { [ "${want:-}" = A ] || [ "$rn" = 1 ]; }; then
  fresh=1
else
  [ "$ic" = 1 ] && [ "$hc" = 1 ] && [ "${want:-}" != A ] && [ "$rn" = 0 ] || exit 23
fi
if [ "$gone" = 1 ] || [ "$fresh" = 1 ]; then
  [ -n "${xindex:-}" ] && [ -n "${xhead:-}" ] || exit 23
  indexfp
  [ "$xhead" = "$headoid" ] && [ "$fp" = "$xindex" ] || exit 25
fi
if [ "$fresh" = 1 ]; then
  # an intent-to-add entry has an index record but no difference from HEAD (exit 0); a real addition, even an empty file, differs
  # (exit 1); any other status is a Git failure and refuses (never read as either)
  git -c diff.external= -c diff.ignoreSubmodules=all diff --cached --quiet --no-ext-diff --no-textconv --no-renames "$headoid" -- "$path" >/dev/null 2>&1
  case "$?" in 1) ;; 0) exit 23;; *) exit 11;; esac
fi
headmode= headblob=
if [ "$fresh" = 0 ]; then
  hrec=$(tr '\000' '\n' < "$tmp/head")
  [ "${hrec#*"$tab"}" = "$path" ] || exit 23
  set -- ${hrec%%"$tab"*}
  headmode=$1 headtype=$2 headblob=$3
  [ "$headtype" = blob ] || exit 23
  case "$headmode" in 100644|100755) ;; *) exit 23;; esac
  oid "$headblob" || exit 11
fi
ohmode= ohoid=
if [ "$rn" = 1 ]; then
  [ "$(tr -cd '\000' < "$tmp/oidx" | wc -c | tr -d ' ')" = 0 ] && [ "$(tr -cd '\000' < "$tmp/ohead" | wc -c | tr -d ' ')" = 1 ] || exit 23
  orec=$(tr '\000' '\n' < "$tmp/ohead")
  [ "${orec#*"$tab"}" = "$oldpath" ] || exit 23
  set -- ${orec%%"$tab"*}
  ohmode=$1 ohtype=$2 ohoid=$3
  [ "$ohtype" = blob ] || exit 23
  case "$ohmode" in 100644|100755) ;; *) exit 23;; esac
  oid "$ohoid" || exit 11
  headmode=$ohmode headblob=$ohoid
fi
indexmode= indexoid=
if [ "$gone" = 0 ]; then
  irec=$(tr '\000' '\n' < "$tmp/idx")
  [ "${irec#*"$tab"}" = "$path" ] || exit 23
  set -- ${irec%%"$tab"*}
  indexmode=$1 indexoid=$2 stage=$3
  [ "$stage" = 0 ] || exit 23
  case "$indexmode" in 100644|100755) ;; *) exit 23;; esac
  oid "$indexoid" || exit 11
fi
@RENAMEPAIR@cd -P -- "$root" 2>/dev/null || exit 9
# the working tree: a regular file, or (a deletion, or an addition removed again) provably absent
if [ "${want:-}" = D ]; then absent || exit 23
elif [ "$fresh" = 1 ] && { [ "$rn" = 0 ] || [ "@NET@" = 0 ]; }; then worktree || absent || exit 23
else worktree || exit 23; fi
""" + _FOLD + r"""
@NETPAIR@
{
  @PATCH@
  echo $? > "$tmp/rc"
} | head -c "$((limit + 1))" > "$tmp/out"
[ "$?" = 0 ] || exit 11
""" + _FRAME_CHECK + r"""
if [ "$size" = 0 ]; then changed=0; else changed=1; fi
cp "$tmp/idx" "$tmp/idx0" && cp "$tmp/head" "$tmp/head0" && cp "$tmp/wt" "$tmp/wt0" || exit 11
if [ "$rn" = 1 ]; then cp "$tmp/oidx" "$tmp/oidx0" && cp "$tmp/ohead" "$tmp/ohead0" || exit 11; fi
entries
if [ "${want:-}" = D ]; then absent || exit 11
elif [ "$fresh" = 1 ] && { [ "$rn" = 0 ] || [ "@NET@" = 0 ]; }; then worktree || absent || exit 11
else worktree || exit 11; fi
cmp -s "$tmp/idx" "$tmp/idx0" && cmp -s "$tmp/head" "$tmp/head0" && cmp -s "$tmp/wt" "$tmp/wt0" || exit 11
if [ "$rn" = 1 ]; then cmp -s "$tmp/oidx" "$tmp/oidx0" && cmp -s "$tmp/ohead" "$tmp/ohead0" || exit 11; fi
if [ "$gone" = 1 ] || [ "$fresh" = 1 ]; then indexfp; [ "$fp" = "$xindex" ] || exit 25; fi
[ "$(git rev-parse -q --verify 'HEAD^{commit}' 2>/dev/null)" = "$headoid" ] || exit 11
""" + _FOLD_PRINT + r"""if [ "@NET@" = 1 ]; then
  printf '@@@TAG@@ 1\n@HEADOID %s\n@OLDMODE %s\n@OLDOID %s\n@INDEXMODE %s\n@INDEXOID %s\n@OLDPATH %s\n@CHANGED %s\n@BYTES %s\n@DATA\n%s\n@END\n' \
    "$headoid" "$headmode" "$headblob" "$indexmode" "$indexoid" "$([ "$rn" = 1 ] && printf '%s' "$oldpath")" "$changed" "$size" "$enc"
else
  printf '@@@TAG@@ 1\n@HEADOID %s\n@INDEXMODE %s\n@INDEXOID %s\n@OLDPATH %s\n@CHANGED %s\n@BYTES %s\n@DATA\n%s\n@END\n' \
    "$headoid" "$indexmode" "$indexoid" "$([ "$rn" = 1 ] && printf '%s' "$oldpath")" "$changed" "$size" "$enc"
fi
"""

_PLAIN_PATCH = r"""git -c diff.external= -c diff.noprefix=false -c diff.mnemonicPrefix=false -c diff.context=3 -c diff.renames=false \
    -c diff.ignoreSubmodules=all -c diff.algorithm=default -c color.ui=false -c core.quotePath=false \
    @GITDIFF@ --no-ext-diff --no-textconv --no-renames --no-color --no-color-moved --no-abbrev --diff-algorithm=default \
    --src-prefix=a/ --dst-prefix=b/ -U3 @PIN@-- "$path" 2>/dev/null"""

# net only: after the staged pairing (HEAD original to index destination), Git must pair the same two literal paths again from
# HEAD to the working tree (nothing is hashed or written; an untracked file is never a candidate), and then draws that one patch
_NET_PAIR = r"""
if [ "$rn" = 1 ]; then
  git -c diff.renames=true -c diff.renameLimit=1000 -c diff.ignoreSubmodules=all -c core.quotePath=false -c diff.external= \
    diff-index -r -z --raw -M --no-ext-diff --no-textconv --no-color --no-abbrev "$headoid" -- "$oldpath" "$path" \
    2>/dev/null | head -c 8192 | tr '\000' '\n' > "$tmp/wraw"
  [ "$(wc -l < "$tmp/wraw" | tr -d ' ')" = 3 ] || exit 23
  [ "$(sed -n 2p "$tmp/wraw")" = "$oldpath" ] && [ "$(sed -n 3p "$tmp/wraw")" = "$path" ] || exit 23
  case "$(sed -n 1p "$tmp/wraw")" in ":$ohmode "[0-7][0-7][0-7][0-7][0-7][0-7]" $ohoid "*" R"[0-9][0-9][0-9]) ;; *) exit 23;; esac
fi
"""
_NET_PATCH = r"""if [ "$rn" = 1 ]; then
    git -c diff.external= -c diff.noprefix=false -c diff.mnemonicPrefix=false -c diff.context=3 -c diff.renames=true \
      -c diff.renameLimit=1000 -c diff.ignoreSubmodules=all -c diff.algorithm=default -c color.ui=false -c core.quotePath=false \
      diff-index -p --no-ext-diff --no-textconv -M --no-color --no-color-moved --no-abbrev --diff-algorithm=default \
      --src-prefix=a/ --dst-prefix=b/ -U3 "$headoid" -- "$oldpath" "$path" 2>/dev/null
  else
    """ + "@PLAIN@" + r"""
  fi"""

_RENAME_PAIR = r"""
if [ "$rn" = 1 ]; then
  # Git itself must pair exactly these two literal paths in the staged comparison (one record, status R, the ids and modes read)
  git -c diff.renames=true -c diff.renameLimit=1000 -c diff.ignoreSubmodules=all -c core.quotePath=false -c diff.external= \
    diff-index --cached -r -z --raw -M --no-ext-diff --no-textconv --no-color --no-abbrev "$headoid" -- "$oldpath" "$path" \
    2>/dev/null | head -c 8192 | tr '\000' '\n' > "$tmp/raw"
  [ "$(wc -l < "$tmp/raw" | tr -d ' ')" = 3 ] || exit 23
  [ "$(sed -n 2p "$tmp/raw")" = "$oldpath" ] && [ "$(sed -n 3p "$tmp/raw")" = "$path" ] || exit 23
  case "$(sed -n 1p "$tmp/raw")" in ":$ohmode $indexmode $ohoid $indexoid R"[0-9][0-9][0-9]) ;; *) exit 23;; esac
fi
"""

_PLAIN = _PLAIN_PATCH
UNSTAGED_FILE_DIFF = (_TRACKED_FILE_DIFF.replace("@NETPAIR@", "").replace("@PATCH@", _PLAIN_PATCH).replace("@RENAMEPAIR@", _RENAME_PAIR).replace("@STAGEDD@", "0").replace("@NET@", "0").replace("@GITDIFF@", "diff-files -p").replace("@PIN@", "").replace("@@@TAG@@", "@UNSTAGEDDIFF"))

# needs: as `STAGED_FILE_DIFF`. Internal contract of the net (HEAD to working tree) diff of ONE already tracked regular file,
# staged and unstaged changes together; no service uses it yet. It shares everything with `UNSTAGED_FILE_DIFF` (path rules,
# entry and working tree validation, bounds, drift guards, exit codes) except the Git call: `git diff-index -p` against the
# pinned HEAD id, plumbing that compares a commit with the working tree and never rewrites the index. A change staged and then
# undone in the working tree, or the other way round, nets out to the distinct success `@CHANGED 0`. Exit 0 prints, each line
# ending with LF:
#   @NETDIFF 1 / @HEADOID <oid> / @OLDMODE <HEAD blob mode> / @OLDOID <HEAD blob id> / @INDEXMODE <mode> / @INDEXOID <oid> / @CHANGED <0|1> / @BYTES <n> / @DATA / <base64> / @END
NET_FILE_DIFF = (_TRACKED_FILE_DIFF.replace("@NETPAIR@", _NET_PAIR).replace("@PATCH@", _NET_PATCH.replace("@PLAIN@", _PLAIN_PATCH)).replace("@RENAMEPAIR@", _RENAME_PAIR).replace("@STAGEDD@", "1").replace("@NET@", "1").replace("@GITDIFF@", "diff-index -p").replace("@PIN@", '"$headoid" ').replace("@@@TAG@@", "@NETDIFF"))

# needs: as `COMPARE_BASE` (base, root, gitdir, common, ref) plus path (as `STAGED_FILE_DIFF`) and limit (digits: maximum raw bytes
# of the patch). Internal contract of the committed diff of ONE regular file between the unique merge base of the local branch
# `ref` and the pinned HEAD, the same comparison as `COMPARE_DIFF`; no service uses it yet. The ids are resolved here and never
# taken from the caller; the working tree and the index are not read. The path is only a literal pathspec after `--`. The entry
# must be exactly that path as a blob of mode 100644 or 100755 in BOTH trees: added, deleted (also the other side of a rename),
# symlink, gitlink, directory or type change is refused with 23 and never shown as a plain change (renames are not detected,
# `--no-renames`); absent in both trees is 24. Identical mode and id is the distinct success `@CHANGED 0` with no patch. Otherwise
# one `git diff-tree -p -U3` between the two ids runs with no external diff, text conversion, color, prefix or config context,
# bounded at the source (12 over `limit`). Only immutable commits are compared, so a HEAD or branch that moves during the run
# does not change the result. Exit codes of `_COMPARE_RESOLVE` (9, 10, 11, 13 to 19) plus 12, 22, 23 and 24. Exit 0 prints, each
# line ending with LF:
#   @BRANCHDIFF 1 / @REF refs/heads/<ref> / @REFOID <oid> / @HEADOID <oid> / @BASEOID <oid> / @OLDMODE <mode> / @NEWMODE <mode> /
#   @OLDOID <oid> / @NEWOID <oid> / @CHANGED <0|1> / @BYTES <n> / @DATA / <one base64 line, empty when not changed> / @END
# Shared by `BRANCH_FILE_DIFF` and `COMMIT_FILE_DIFF`. needs: tmp, path and limit (validated), baseoid (the old side: a commit, or
# the empty tree) and target (the new side, a commit id), both computed by the script and never taken from the caller, and
# `allow_add` (1 only for a root commit: a regular file missing on the old side is then a plain addition). Reads the entry of
# `path` on both sides (`ls-tree`, literal pathspec), which must be exactly that path as a blob of mode 100644 or 100755 (23
# otherwise, 24 when absent on both sides), and renders the patch with one bounded `git diff-tree -p -U3`: no external diff, text
# conversion, color, prefix or context from config, no rename detection. Sets oldmode, newmode, oldoid, newoid (the old ones are
# empty for an addition), changed, size and enc.
_COMMITTED_FILE_DIFF = r"""
tab=$(printf '\t')
git ls-tree -z "$baseoid" -- "$path" 2>/dev/null > "$tmp/old" || exit 11
git ls-tree -z "$target" -- "$path" 2>/dev/null > "$tmp/new" || exit 11
oc=$(tr -cd '\000' < "$tmp/old" | wc -c | tr -d ' ')
nc=$(tr -cd '\000' < "$tmp/new" | wc -c | tr -d ' ')
[ "$oc" = 0 ] && [ "$nc" = 0 ] && exit 24
oldmode= oldoid= newmode= newoid=
opath=$path rn=0
case "${want:-}" in ''|A|D) [ -z "${oldpath:-}" ] || exit 23;; R) rn=1;; *) exit 23;; esac
if [ "$rn" = 1 ]; then
  # a rename: `path` is only in the target, the literal `oldpath` (from the caller's classification, never a client value) only
  # in the old side; never a root commit
  [ "$allow_add" = 0 ] && [ "$oc" = 0 ] && [ "$nc" = 1 ] || exit 23
  [ -n "${oldpath:-}" ] || exit 23
  bad "$oldpath" && exit 22
  case "$oldpath" in ''|/*|*/|*//*|.|..|./*|*/.|*/./*|../*|*/..|*/../*) exit 22;; esac
  case "$(printf '%s' "$oldpath" | tr 'A-Z' 'a-z')" in .git|.git/*|*/.git|*/.git/*) exit 22;; esac
  [ "$oldpath" != "$path" ] || exit 23
  git ls-tree -z "$baseoid" -- "$oldpath" 2>/dev/null > "$tmp/old" || exit 11
  git ls-tree -z "$target" -- "$oldpath" 2>/dev/null > "$tmp/oldnew" || exit 11
  [ "$(tr -cd '\000' < "$tmp/old" | wc -c | tr -d ' ')" = 1 ] || exit 23
  [ "$(tr -cd '\000' < "$tmp/oldnew" | wc -c | tr -d ' ')" = 0 ] || exit 23
  oc=1 opath=$oldpath
elif [ "$oc" = 0 ] && [ "$nc" = 1 ] && { [ "$allow_add" = 1 ] || [ "${want:-}" = A ]; }; then
  :
elif [ "$oc" = 1 ] && [ "$nc" = 0 ] && [ "${want:-}" = D ]; then
  :
else
  [ "$oc" = 1 ] && [ "$nc" = 1 ] && [ -z "${want:-}" ] || exit 23
fi
if [ "$oc" = 1 ]; then
  orec=$(tr '\000' '\n' < "$tmp/old")
  [ "${orec#*"$tab"}" = "$opath" ] || exit 23
  set -- ${orec%%"$tab"*}
  oldmode=$1 oldtype=$2 oldoid=$3
  [ "$oldtype" = blob ] || exit 23
  case "$oldmode" in 100644|100755) ;; *) exit 23;; esac
  oid "$oldoid" || exit 11
fi
if [ "$nc" = 1 ]; then
  nrec=$(tr '\000' '\n' < "$tmp/new")
  [ "${nrec#*"$tab"}" = "$path" ] || exit 23
  set -- ${nrec%%"$tab"*}
  newmode=$1 newtype=$2 newoid=$3
  [ "$newtype" = blob ] || exit 23
  case "$newmode" in 100644|100755) ;; *) exit 23;; esac
  oid "$newoid" || exit 11
fi
if [ "$rn" = 0 ] && [ "$nc" = 1 ] && [ "$newmode" = "$oldmode" ] && [ "$newoid" = "$oldoid" ]; then
  size=0
  enc=
  changed=0
else
  changed=1
  if [ "$rn" = 1 ]; then
    # Git itself must pair exactly these two literal paths (one record, status R, the very ids and modes read above); the
    # patch below is then drawn from the same pair with the same bounded, config-free options and rename detection on
    git -c diff.renames=true -c diff.renameLimit=1000 -c diff.ignoreSubmodules=all -c core.quotePath=false -c diff.external= \
      diff-tree -r -z --raw -M --no-ext-diff --no-textconv --no-color --no-abbrev "$baseoid" "$target" -- "$oldpath" "$path" \
      2>/dev/null | head -c 8192 | tr '\000' '\n' > "$tmp/raw"
    [ "$(wc -l < "$tmp/raw" | tr -d ' ')" = 3 ] || exit 23
    [ "$(sed -n 2p "$tmp/raw")" = "$oldpath" ] && [ "$(sed -n 3p "$tmp/raw")" = "$path" ] || exit 23
    case "$(sed -n 1p "$tmp/raw")" in ":$oldmode $newmode $oldoid $newoid R"[0-9][0-9][0-9]) ;; *) exit 23;; esac
    rpaths=1
  else
    rpaths=0
  fi
  {
    if [ "$rpaths" = 1 ]; then
      git -c diff.external= -c diff.noprefix=false -c diff.mnemonicPrefix=false -c diff.context=3 -c diff.renames=true \
        -c diff.renameLimit=1000 -c diff.ignoreSubmodules=all -c diff.algorithm=default -c color.ui=false -c core.quotePath=false \
        diff-tree -p --no-ext-diff --no-textconv -M --no-color --no-color-moved --no-abbrev --diff-algorithm=default \
        --src-prefix=a/ --dst-prefix=b/ -U3 "$baseoid" "$target" -- "$oldpath" "$path" 2>/dev/null
    else
    git -c diff.external= -c diff.noprefix=false -c diff.mnemonicPrefix=false -c diff.context=3 -c diff.renames=false \
      -c diff.ignoreSubmodules=all -c diff.algorithm=default -c color.ui=false -c core.quotePath=false \
      diff-tree -p --no-ext-diff --no-textconv --no-renames --no-color --no-color-moved --no-abbrev --diff-algorithm=default \
      --src-prefix=a/ --dst-prefix=b/ -U3 "$baseoid" "$target" -- "$path" 2>/dev/null
    fi
    echo $? > "$tmp/rc"
  } | head -c "$((limit + 1))" > "$tmp/out"
  [ "$?" = 0 ] || exit 11
""" + _FRAME_CHECK + r"""
  [ "$size" -gt 0 ] || exit 11
fi
"""

BRANCH_FILE_DIFF = _COMPARE_RESOLVE + _FILE_DIFF_PATH + r"""
tmp=$(mktemp -d "${TMPDIR:-/tmp}/recall-branchdiff.XXXXXX") || exit 11
trap 'rm -rf "$tmp"' EXIT
target=$headoid allow_add=0
if [ -n "${want:-}" ]; then [ "${xhead:-}" = "$headoid" ] && [ "${xref:-}" = "$refoid" ] && [ "${xbase:-}" = "$baseoid" ] || exit 25; fi
""" + _COMMITTED_FILE_DIFF + r"""
printf '@BRANCHDIFF 1\n@REF refs/heads/%s\n@REFOID %s\n@HEADOID %s\n@BASEOID %s\n@OLDMODE %s\n@NEWMODE %s\n@OLDOID %s\n@NEWOID %s\n@OLDPATH %s\n@CHANGED %s\n@BYTES %s\n@DATA\n%s\n@END\n' \
  "$ref" "$refoid" "$headoid" "$baseoid" "$oldmode" "$newmode" "$oldoid" "$newoid" "$([ "$rn" = 1 ] && printf '%s' "$oldpath")" "$changed" "$size" "$enc"
"""

# needs: as `COMMIT_DIFF` (commit, parent, limit) plus path (as `STAGED_FILE_DIFF`). Internal contract of the diff of ONE regular
# file in a commit against the selected parent (the first by default, 1-based selector; a root commit takes none and is compared
# with the empty tree); no service uses it yet. The commit is validated and its parents are read exactly as in `COMMIT_DIFF`
# (a full commit id that HEAD reaches; the parent id never comes from the caller), then the committed file diff is that of
# `BRANCH_FILE_DIFF` (same entry rules, 3 lines of context, bounds and exit codes 12, 22, 23, 24) with one difference: in a root
# commit a regular file is a plain addition (`@OLDMODE` and `@OLDOID` empty). An addition in any other commit, a deletion and
# a rename are 23. Exit 0 prints, each line ending with LF:
#   @COMMITFILEDIFF 1 / @HEADOID <oid> / @COMMITOID <oid> / @PARENTS <oids> / @PARENT <index, empty for a root> / @BASEOID <oid> /
#   @OLDMODE / @NEWMODE / @OLDOID / @NEWOID / @CHANGED <0|1> / @BYTES <n> / @DATA / <one base64 line, empty when not changed> / @END
COMMIT_FILE_DIFF = _HELPERS + _GIT_READY + _FILE_DIFF_PATH + _COMMIT_RESOLVE + r"""
target=$commit
if [ "$count" = 0 ]; then allow_add=1; else allow_add=0; fi
if [ -n "${want:-}" ]; then
  [ "${xhead:-}" = "$headoid" ] && [ "${xbase:-}" = "$baseoid" ] || exit 25
  [ -z "$history_branch" ] || [ "${xdetached:-}" = "$detached" ] || exit 25
fi
""" + _COMMITTED_FILE_DIFF + r"""
if [ -n "$history_branch" ]; then printf '@HISTORYBRANCH %s\n@HISTORYTIP %s\n' "$history_branch" "$history_tip"; fi
printf '@COMMITFILEDIFF 1\n'
if [ -n "$history_branch" ]; then printf '@DETACHED %s\n' "$detached"; fi
printf '@HEADOID %s\n@COMMITOID %s\n@PARENTS %s\n@PARENT %s\n@BASEOID %s\n@OLDMODE %s\n@NEWMODE %s\n@OLDOID %s\n@NEWOID %s\n@OLDPATH %s\n@CHANGED %s\n@BYTES %s\n@DATA\n%s\n@END\n' \
  "$headoid" "$commit" "$parents" "$index" "$baseoid" "$oldmode" "$newmode" "$oldoid" "$newoid" "$([ "$rn" = 1 ] && printf '%s' "$oldpath")" "$changed" "$size" "$enc"
"""
