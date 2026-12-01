"""Data files attached to a chat: which names count as data and a bounded, read-only summary of one.

Data files are only stored; the model never receives their content. The summary is computed by streaming the stored
file (nothing is executed, archives are never opened) and is limited to a size, a row or line count and a header.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

DATA_EXTENSIONS = frozenset({
    "csv", "tsv", "json", "jsonl", "ndjson", "xlsx", "parquet", "txt", "zip", "yaml", "yml", "xml", "log",
})
_ROW_FORMATS = {"csv": ",", "tsv": "\t"}
_LINE_FORMATS = {"jsonl", "ndjson"}
_TEXT_FORMATS = {"txt", "json", "yaml", "yml", "xml", "log"}
MAX_HEADER_CHARS = 200
_CHUNK = 1 << 20


def data_extension(name: str) -> str | None:
    """The lower-case extension of `name` when it is a data file type, else None."""
    _, dot, extension = (name or "").rpartition(".")
    extension = extension.lower()
    return extension if dot and extension in DATA_EXTENSIONS else None


def _size_text(size: int) -> str:
    if size < 1024:
        return f"{size} bytes"
    for unit in ("KiB", "MiB", "GiB"):
        size /= 1024
        if size < 1024 or unit == "GiB":
            return f"{size:.1f} {unit}"
    raise AssertionError("unreachable")


def _count_lines(path: Path) -> int:
    """Lines of a file read in chunks (a last line without a newline counts)."""
    lines = 0
    last = b"\n"
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            lines += chunk.count(b"\n")
            last = chunk[-1:]
    return lines + (last != b"\n")


def _truncate(text: str) -> str:
    return text if len(text) <= MAX_HEADER_CHARS else text[:MAX_HEADER_CHARS] + "..."


def _csv_rows(path: Path, delimiter: str) -> tuple[int, list[str]]:
    """Data rows (not counting the header or blank lines, quoted newlines included) and the header fields."""
    header: list[str] = []
    rows = 0
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        for record in csv.reader(handle, delimiter=delimiter):
            if not record:
                continue
            if not header:
                header = record
            else:
                rows += 1
    return rows, header


def _jsonl_rows(path: Path) -> tuple[int, str | None]:
    """Non-blank lines and the keys of the first one when it is a JSON object."""
    rows = 0
    keys: str | None = None
    with path.open("rb") as handle:
        for line in handle:
            if not line.strip():
                continue
            if rows == 0 and len(line) <= 1 << 16:
                try:
                    first = json.loads(line)
                except ValueError:
                    first = None
                if isinstance(first, dict):
                    keys = ", ".join(str(key) for key in list(first)[:50])
            rows += 1
    return rows, keys


def summarise(path: Path, name: str) -> str:
    """One line describing a stored data file: size and, by type, rows and header or lines."""
    size = path.stat().st_size
    parts = [f"{_size_text(size)}" if size else "empty file"]
    extension = data_extension(name)
    if size and extension in _ROW_FORMATS:
        try:
            rows, header = _csv_rows(path, _ROW_FORMATS[extension])
        except csv.Error:  # a field over the parser limit: fall back to physical lines
            parts.append(f"{_count_lines(path)} lines")
        else:
            parts.append(f"{rows} rows")
            if header:
                parts.append("header: " + _truncate(", ".join(header)))
    elif size and extension in _LINE_FORMATS:
        rows, keys = _jsonl_rows(path)
        parts.append(f"{rows} rows")
        if keys:
            parts.append("keys of the first row: " + _truncate(keys))
    elif size and extension in _TEXT_FORMATS:
        parts.append(f"{_count_lines(path)} lines")
    return f"[DATA] '{name}' is a data file the model does not read: " + ", ".join(parts)
