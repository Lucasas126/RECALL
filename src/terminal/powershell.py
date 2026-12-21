"""PowerShell mode of the terminal tools: the script is taken as written and sent as `-EncodedCommand`.

Passing PowerShell as an argument loses characters: the command goes through the SSH login shell, `bash -lc '...'`, and
then through the quoting of `powershell.exe`. UTF-16LE base64 has no quote, `$`, parenthesis or space, so no parser on
the way can change it. The approval policy, the rules, the card and the audit trail always see the SCRIPT, never the
base64 (see `TerminalSession.run`, which receives the script and only builds the wire command at the very end).
"""

from __future__ import annotations

import base64
import re
import xml.sax.saxutils

from src.terminal.policy import Assessment, _worse, assess

SHELLS = ("bash", "powershell")
UNIT_PREFIX = "powershell: "  # how a script appears to the approval rules (never equal to a bash command segment)
# `powershell.exe` takes the whole command line (about 32k characters on Windows); the base64 is 2.67x the script
MAX_WIRE_CHARS = 28_000
_FLAGS = "-NoProfile -NonInteractive -ExecutionPolicy Bypass"
# UTF-8 output without a BOM; in a try block because a host without a console can refuse to change the encoding
_PRELUDE = "try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false } catch {}\n"
_WINDOWS_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\)")


def check_shell(shell: str | None) -> str:
    """The shell name (`bash` when empty) or ValueError with a message for the model."""
    value = (shell or "bash").strip().lower()
    if value not in SHELLS:
        raise ValueError(f"unknown shell '{shell}'; use one of: {', '.join(SHELLS)}")
    return value


def is_windows_path(path: str | None) -> bool:
    return bool(path) and bool(_WINDOWS_PATH.match(path))


def _ps_quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def script_for(script: str, cwd: str | None) -> str:
    """The text PowerShell runs: the encoding line, `Set-Location` for a Windows working directory, then the script as given."""
    where = f"Set-Location -LiteralPath {_ps_quote(cwd)}\n" if is_windows_path(cwd) else ""
    return _PRELUDE + where + script


def bash_cwd(cwd: str, default: str = "~") -> str:
    """The directory the bash wrapper starts in: a Windows path cannot be `cd`-ed by bash, `Set-Location` handles it."""
    return default if is_windows_path(cwd) else cwd


def encode(script: str) -> str:
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")


def wire_command(script: str, cwd: str | None = None) -> str:
    """The single command line handed to the bash wrapper: `powershell.exe ... -EncodedCommand <base64>`."""
    return f"powershell.exe {_FLAGS} -EncodedCommand {encode(script_for(script, cwd))}"


def check_size(script: str, cwd: str | None = None) -> str | None:
    """An error text when the encoded command would not fit the Windows command line, else None."""
    size = len(wire_command(script, cwd))
    if size <= MAX_WIRE_CHARS:
        return None
    limit = (MAX_WIRE_CHARS - 200) * 3 // 8
    return (
        f"error: the PowerShell script is too long to pass on a command line ({len(script)} characters; the limit is about "
        f"{limit}). Write it to a file with sandbox_write and run it with a short script: & 'C:\\path\\script.ps1'"
    )


# ---------------------------------------------------------------------- assessment
_RECURSE = r"(?:-recurse|-r\b|/s\b)"
_REMOVE = r"\b(?:remove-item|ri|rm|rmdir|rd|del|erase)\b"
_ROOT_TARGET = re.compile(
    r"""(?ix)(?:^|[\s'"=(])(?:
        [A-Z]:[\\/]*                           # a drive root
        |[A-Z]:[\\/]+(?:users|windows|program\s+files(?:\s+\(x86\))?|programdata)[\\/]*
        |[A-Z]:[\\/]+users[\\/]+[^\\/\s'"]+[\\/]*  # a whole profile
        |~[\\/]*|\$home[\\/]*|\$env:(?:userprofile|systemroot|windir|programfiles|homedrive)[\\/]*
        |/mnt/[a-z][\\/]*
    )(?=$|[\s'")*;|])"""
)
_PS_DANGEROUS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern, re.I), reason) for pattern, reason in (
        (_REMOVE + r"[^\n;|]*" + _RECURSE + r"|" + _RECURSE + r"[^\n;|]*" + _REMOVE, "recursive delete"),
        (r"\bformat-volume\b|\bclear-disk\b|\bremove-partition\b|\binitialize-disk\b|\bformat\s+[a-z]:", "formats or wipes a disk"),
        (r"\b(?:stop-computer|restart-computer|shutdown(?:\.exe)?\b)", "shuts down or restarts the machine"),
        (r"\bset-executionpolicy\b|\bset-mppreference\b|\bdisable-windowsoptionalfeature\b", "changes a system security setting"),
        (r"\b(?:invoke-expression|iex)\b|\[scriptblock\]::create", "runs text as code"),
        (r"\b(?:reg(?:\.exe)?\s+delete|remove-itemproperty|remove-item\s+hk[a-z]+:)", "deletes registry entries"),
        (r"\b(?:stop-process|taskkill(?:\.exe)?|stop-service)\b", "stops processes or services"),
        (r"-e(?:nc|ncodedcommand)?\s+[A-Za-z0-9+/=]{20,}", "runs an encoded command"),
        (r"\b(?:new-localuser|net(?:\.exe)?\s+user|add-localgroupmember|set-localuser)\b", "changes local accounts"),
        (r"\b(?:invoke-webrequest|iwr|invoke-restmethod|irm|curl|wget|start-bitstransfer)\b[^\n]*\|\s*(?:iex|invoke-expression)\b",
         "pipes a download into the interpreter"),
    )
)
_RECURSIVE_DELETE = re.compile(_REMOVE + r"[^\n;|]*" + _RECURSE + r"|" + _RECURSE + r"[^\n;|]*" + _REMOVE, re.I)


def assess_script(script: str, workdir: str | None = None, protected=None, cwd: str | None = None) -> Assessment:
    """The verdict for a PowerShell script, judged on its own text (as typed, never the base64).

    The bash assessment runs too (a PowerShell script can hold `rm -rf`, destructive SQL, a fork bomb or a protected
    path on a local backend) and the worse verdict wins. A recursive delete of a drive root, a profile or a system
    folder is `hardline`; the other patterns are `dangerous`. Best effort, like the bash policy: a false
    `dangerous` costs one tap.
    """
    result = assess(script, workdir, protected, cwd)
    if result.level in ("hardline", "protected"):
        return result
    for line in re.split(r"[\r\n;]+", script):
        if _RECURSIVE_DELETE.search(line) and _ROOT_TARGET.search(line):
            return Assessment("hardline", "recursive delete of a drive, profile or system folder")
    for pattern, reason in _PS_DANGEROUS:
        if pattern.search(script):
            result = _worse(result, Assessment("dangerous", f"PowerShell: {reason}"))
    return result


def rule_unit(script: str) -> str:
    """The single unit approval rules judge for a script: the whole text, marked so no bash command can equal it."""
    return UNIT_PREFIX + script.strip()


# ---------------------------------------------------------------------- CLIXML noise
_CLIXML_BLOCK = re.compile(r"#< CLIXML\r?\n?(?:\s*<Objs\b.*?</Objs>|\s*<Objs\b[^>]*/>)?[ \t]*\r?\n?", re.S)
_ERROR_S = re.compile(r'<S S="Error">(.*?)</S>', re.S)
_HEX = re.compile(r"_x([0-9A-Fa-f]{4})_")


def _unescape(text: str) -> str:
    text = xml.sax.saxutils.unescape(text, {"&quot;": '"', "&apos;": "'"})
    return _HEX.sub(lambda m: chr(int(m.group(1), 16)), text)


def strip_clixml(text: str) -> str:
    """Remove the `#< CLIXML <Objs>...</Objs>` blocks `powershell.exe` writes to stderr; keep the real error text.

    The progress and information records are dropped; every `<S S="Error">` string is turned back into plain text
    (`_x000D__x000A_` is a line break). Text outside the blocks stays as it was.
    """
    if "#< CLIXML" not in text:
        return text

    def replace(match: re.Match[str]) -> str:
        pieces = [_unescape(m.group(1)) for m in _ERROR_S.finditer(match.group(0))]
        message = "".join(pieces).replace("\r\n", "\n").replace("\r", "\n")
        return message.strip("\n") + "\n" if message.strip() else ""

    return _CLIXML_BLOCK.sub(replace, text).strip("\n") if _CLIXML_BLOCK.search(text) else text
