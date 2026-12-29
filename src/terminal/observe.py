"""Which folder of a backend a tool call works in, as a path relative to the backend's working folder."""

from __future__ import annotations

import posixpath
import shlex

FILE_TOOLS = frozenset({"sandbox_read", "sandbox_write", "sandbox_patch", "sandbox_search", "send_file", "view_image"})
DEFAULT_CWD = "~/workspace"  # what the terminal tool sends when the model gives no folder (see TerminalSession.local_cwd)


def observed_folder(workdir: str, tool: str, cwd: str | None, path: str, *, ssh: bool = False) -> str | None:
    """The folder a call works in relative to `workdir` ('' is the working folder itself), or None when it cannot be told.

    A file tool works in the folder of its resolved `path`; any other tool in its `cwd`. A folder outside the working
    folder, or one that cannot be compared with it (`~` against an absolute path), gives None. Nothing of the command
    or of a file's content is read. On SSH a relative `cwd` is relative to the login folder of the remote shell, not to
    the working folder (`remote_cd` does not join them), so it cannot be compared and gives None.
    """
    base = _clean(workdir)
    if ssh and tool not in FILE_TOOLS and cwd and cwd != DEFAULT_CWD and not cwd.startswith(("/", "~")):
        return None
    if tool in FILE_TOOLS and path:
        target = posixpath.dirname(_clean(path))
    elif not cwd or cwd == DEFAULT_CWD:
        target = base
    else:
        target = _clean(cwd)
        if not target.startswith(("/", "~")):
            target = posixpath.normpath(posixpath.join(base, target))
    if target.startswith("~") != base.startswith("~") or (target.startswith("/") != base.startswith("/") and not base.startswith("~")):
        return None
    if base == "/":
        rel = target.lstrip("/") or ""
    elif target == base:
        rel = ""
    elif target.startswith(base + "/"):
        rel = target[len(base) + 1:]
    else:
        return None
    if any(c in rel for c in ("\x00", "\n", "\r")) or len(rel) > 1024:
        return None
    return rel


def _clean(path: str) -> str:
    return posixpath.normpath(path) if path else "."


def is_explicit_cwd(cwd: str | None) -> bool:
    """True when the model gave a working folder (the default one is not a statement about where the work is)."""
    return bool(cwd) and cwd != DEFAULT_CWD


# Words that make the target of a command depend on something this reader does not evaluate.
_UNSAFE_WORDS = frozenset({"eval", "source", "pushd", "popd", "exec", "xargs", "env", "sudo", "ssh", "bash", "sh", "zsh", "dash", "watch"})
_SEPARATORS = frozenset({"&&", ";", "||", "|", "&"})
_REDIRECTS = frozenset({">", ">>", ">|", ">&", "&>", "&>>", "<", "<<", "<<<", "<&"})
_BAD_CHARS = frozenset("$`*?[]{}\\\n\r\x00")


def command_hint(command: str) -> str | None:
    """The one folder a Bash command literally says it works in, as typed, or None.

    Only a command that starts with `cd <folder> && ...` (or is just `cd <folder>`) or `git -C <folder> ...` counts.
    Anything dynamic or ambiguous gives None: variables, substitutions, globs, newlines, `;` or `||` after the `cd`, a
    second `cd` or `-C` to another folder, `--git-dir` / `--work-tree`, `pushd`, `eval`, a nested shell, a redirect to
    an absolute, home or `..` path. Nothing is evaluated and the command is not kept: the caller stores the folder only.
    """
    if not command or len(command) > 2000 or any(c in _BAD_CHARS for c in command):
        return None
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return None
    if len(tokens) < 2 or any(t in ("(", ")") for t in tokens):
        return None
    first = None
    if tokens[0] == "cd" and (len(tokens) == 2 or tokens[2] == "&&"):
        first = tokens[1]
    elif tokens[0] == "git" and len(tokens) >= 4 and tokens[1] == "-C":
        first = tokens[2]
    if first is None:
        return None
    targets = set()
    for i, token in enumerate(tokens):
        previous = tokens[i - 1] if i else None
        if token in _UNSAFE_WORDS and (previous is None or previous in _SEPARATORS):
            return None
        if token.startswith(("GIT_DIR=", "GIT_WORK_TREE=", "--git-dir", "--work-tree")):
            return None
        if token == "cd" and (previous is None or previous in _SEPARATORS):
            targets.add(tokens[i + 1] if i + 1 < len(tokens) else "")
        elif token == "-C" and previous == "git":
            targets.add(tokens[i + 1] if i + 1 < len(tokens) else "")
        elif previous in _REDIRECTS and (token.startswith(("/", "~")) or ".." in token.split("/")):
            return None
    if len(targets) != 1 or next(iter(targets)) != first:
        return None
    if not first or first.startswith("-") or "\x00" in first or (first.startswith("~") and first not in ("~",) and not first.startswith("~/")):
        return None
    return first


def hint_folder(workdir: str, cwd: str | None, command: str, *, ssh: bool = False) -> str | None:
    """`command_hint` as a folder relative to the working folder, taken from the folder the command started in."""
    hint = command_hint(command)
    if hint is None:
        return None
    if hint.startswith(("/", "~")):
        joined = hint
    else:
        if ssh and is_explicit_cwd(cwd) and not cwd.startswith(("/", "~")):
            return None
        joined = posixpath.join(cwd if is_explicit_cwd(cwd) else workdir, hint)
    return observed_folder(workdir, "terminal", joined, "", ssh=ssh)
