"""Render Vega-Lite specs and Graphviz DOT text to PNG bytes (the engine behind `render_chart` and `render_diagram`; Mermaid is in `charts_mermaid`).

No browser and no network: Vega-Lite goes through vl-convert, DOT through the system `dot` and then vl-convert's
SVG rasteriser. The vl-convert work runs in a child process (`python -m src.utils.charts_render`) so a time limit
can really stop it. PNG tools start one child per call; the dashboard's SVG charts go through `RenderWorker`, one
long-lived child that keeps vl-convert loaded (starting it costs about 0.4 s) and is killed and restarted on a timeout.
"""
from __future__ import annotations

import json
import os
import re
import select
import shutil
import struct
import subprocess
import sys
import threading
import time
import atexit
from pathlib import Path
from typing import Any

from src.utils.charts_theme import (
    FONT_DIR, get_theme, graphviz_defaults, register_fonts, themed_spec,  # noqa: F401  (FONT_DIR re-exported for tests)
)

MAX_SPEC_BYTES = 1_000_000
MAX_DOT_BYTES = 200_000
MAX_SIDE = 4000  # pixels of the PNG, after the 2x scale
SCALE = 2
MAX_LOGICAL_SIDE = MAX_SIDE // SCALE
RENDER_TIMEOUT = 40
DOT_TIMEOUT = 20
WORKER_IDLE_SECONDS = 300  # the SVG worker exits after this long without a render (its memory goes back)
WORKER_MAX_RENDERS = 500  # and is replaced after this many renders, whatever vl-convert keeps
DIAGRAM_KINDS = ("graphviz", "mermaid")
ROOT = Path(__file__).resolve().parents[2]


class ChartError(ValueError):
    """Bad input or a failed render, worded for the agent."""


def png_size(data: bytes) -> tuple[int, int]:
    if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 24:
        raise ChartError("the renderer did not produce a PNG image")
    return struct.unpack(">II", data[16:24])


def _find_url_keys(node: Any, path: str = "") -> str | None:
    """The path of the first `url` key (a data source, a lookup or an image) outside inline data rows."""
    if isinstance(node, dict):
        for key, value in node.items():
            here = f"{path}.{key}" if path else str(key)
            if key == "url":
                return here
            if key == "datasets" or (key == "values" and isinstance(value, list)):
                continue  # inline rows are plain data, whatever their field names
            if found := _find_url_keys(value, here):
                return found
    elif isinstance(node, list):
        for index, item in enumerate(node):
            if found := _find_url_keys(item, f"{path}[{index}]"):
                return found
    return None


def check_chart_spec(spec: Any) -> dict:
    if not isinstance(spec, dict):
        raise ChartError("'spec' must be a Vega-Lite JSON object (a dict), not text or a list")
    if not spec:
        raise ChartError("'spec' is empty")
    try:
        size = len(json.dumps(spec))
    except (TypeError, ValueError) as exc:
        raise ChartError(f"'spec' is not valid JSON data: {exc}") from exc
    if size > MAX_SPEC_BYTES:
        raise ChartError(f"'spec' is {size // 1000} KB; the limit is {MAX_SPEC_BYTES // 1000} KB. Aggregate or sample the data")
    if found := _find_url_keys(spec):
        raise ChartError(
            f"'{found}': remote and file data are not allowed (there is no network or file access); "
            "put the rows inline in data.values"
        )
    for side in ("width", "height"):
        value = spec.get(side)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > MAX_LOGICAL_SIDE:
            raise ChartError(f"'{side}' {value} is too large; the image is rendered at {SCALE}x and may be at most {MAX_SIDE} px per side")
    return spec


def _run_worker(request: dict, timeout: int) -> bytes:
    try:
        done = subprocess.run(
            [sys.executable, "-m", "src.utils.charts_render"],
            input=json.dumps(request).encode(), capture_output=True, timeout=timeout, cwd=ROOT, check=False,
            env={**os.environ, "PYTHONPATH": str(ROOT)},
        )
    except subprocess.TimeoutExpired as exc:
        raise ChartError(f"rendering took longer than {timeout} s and was stopped; simplify it") from exc
    if done.returncode != 0:
        detail = done.stderr.decode("utf-8", "replace").strip().splitlines()
        reason = detail[-1][:400] if detail else f"exit code {done.returncode}"
        raise ChartError(f"rendering failed: {reason}")
    return done.stdout


class RenderWorker:
    """One long-lived `python -m src.utils.charts_render --serve` child that draws many specs.

    Lazy start, one render at a time (the lock), a real time limit per render (a stuck child is killed, the next
    render starts a fresh one), and an exit when idle or after MAX_RENDERS so its memory does not stay or grow.
    A crash in vl-convert ends the child only; the render that was running gets a ChartError.
    """

    def __init__(self, idle_seconds: float = WORKER_IDLE_SECONDS, max_renders: int = WORKER_MAX_RENDERS):
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._count = 0
        self._idle_seconds = idle_seconds
        self._max_renders = max_renders
        self._timer: threading.Timer | None = None

    @property
    def pid(self) -> int | None:
        proc = self._proc
        return proc.pid if proc is not None and proc.poll() is None else None

    def _start(self) -> subprocess.Popen:
        self._proc = subprocess.Popen(
            [sys.executable, "-m", "src.utils.charts_render", "--serve"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0, cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(ROOT)},
        )
        self._count = 0
        return self._proc

    def _stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        if proc.poll() is None:
            proc.kill()
        for stream in (proc.stdin, proc.stdout):
            try:
                if stream:
                    stream.close()
            except OSError:
                pass
        proc.wait()  # reaped here: no zombie

    @staticmethod
    def _read(fd: int, size: int, deadline: float) -> bytes:
        data = b""
        while len(data) < size:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([fd], [], [], left)[0]:
                raise TimeoutError
            chunk = os.read(fd, size - len(data))
            if not chunk:
                raise EOFError
            data += chunk
        return data

    def render(self, request: dict, timeout: float) -> bytes:
        payload = json.dumps(request).encode()
        with self._lock:
            self._cancel_timer()
            try:
                return self._render(payload, timeout)
            finally:
                self._arm_timer()

    def _render(self, payload: bytes, timeout: float) -> bytes:
        deadline = time.monotonic() + timeout
        proc = self._proc
        if proc is None or proc.poll() is not None or self._count >= self._max_renders:
            self._stop()
            proc = self._start()
        try:
            proc.stdin.write(len(payload).to_bytes(4, "big") + payload)
            head = self._read(proc.stdout.fileno(), 5, deadline)
            body = self._read(proc.stdout.fileno(), int.from_bytes(head[1:], "big"), deadline)
        except TimeoutError:
            self._stop()
            raise ChartError(f"rendering took longer than {timeout:g} s and was stopped; simplify it") from None
        except (EOFError, OSError):
            code = proc.poll() if proc.poll() is not None else None
            self._stop()
            raise ChartError(f"rendering failed: the render process ended unexpectedly (exit code {code if code is not None else 'unknown'})") from None
        self._count += 1
        if head[0] != 0:
            raise ChartError(f"rendering failed: {body.decode('utf-8', 'replace')}")
        return body

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _arm_timer(self) -> None:
        if self._proc is not None and self._idle_seconds > 0:
            self._timer = threading.Timer(self._idle_seconds, self._on_idle)
            self._timer.daemon = True
            self._timer.start()

    def _on_idle(self) -> None:
        if self._lock.acquire(blocking=False):
            try:
                self._stop()
                self._timer = None
            finally:
                self._lock.release()

    def close(self) -> None:
        """Stop the child (idempotent). It would also exit by itself when this process goes away (its stdin closes)."""
        with self._lock:
            self._cancel_timer()
            self._stop()


_worker = RenderWorker()
atexit.register(_worker.close)


def close_render_worker() -> None:
    """Stop the shared SVG render worker; the next render starts a new one."""
    _worker.close()


def render_vegalite_svg(spec: dict, timeout: int = RENDER_TIMEOUT) -> str:
    """The SVG text of an already themed Vega-Lite spec, drawn in the shared long-lived worker process."""
    return _worker.render({"kind": "vegalite_svg", "spec": spec}, timeout).decode("utf-8")


def render_chart_png(spec: Any, theme: str = "", width: int = 0, height: int = 0) -> bytes:
    """A PNG of a Vega-Lite spec in the theme, with the agent's own `config` merged over it."""
    check_chart_spec(spec)
    palette = get_theme(theme)
    for name, value in (("width", width), ("height", height)):
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= MAX_LOGICAL_SIDE:
            raise ChartError(f"'{name}' must be a whole number from 1 to {MAX_LOGICAL_SIDE} (or 0 to keep the spec's own)")
    final = themed_spec(spec, palette)
    if width:
        final["width"] = width
    if height:
        final["height"] = height
    data = _run_worker({"kind": "vegalite", "spec": final}, RENDER_TIMEOUT)
    w, h = png_size(data)
    if w > MAX_SIDE or h > MAX_SIDE:
        raise ChartError(f"the image would be {w}x{h} px; the limit is {MAX_SIDE}x{MAX_SIDE}. Use a smaller width, height or fewer facets")
    return data


# attributes (and HTML-like label tags) through which Graphviz reads a file
_DOT_FILE_ATTRS = (
    "image", "imagepath", "fontpath", "shapefile", "stylesheet",
    "labelfontpath",
)
_DOT_FILE_RE = re.compile(r"(?<![A-Za-z0-9_])[\"']?(" + "|".join(_DOT_FILE_ATTRS) + r")[\"']?\s*=", re.IGNORECASE)
_DOT_TAG_RE = re.compile(r"<\s*img\b|\bsrc\s*=", re.IGNORECASE)


def check_dot(source: Any) -> str:
    if not isinstance(source, str) or not source.strip():
        raise ChartError("'source' must be non-empty DOT text")
    if len(source.encode()) > MAX_DOT_BYTES:
        raise ChartError(f"'source' is larger than {MAX_DOT_BYTES // 1000} KB")
    if match := _DOT_FILE_RE.search(source):
        raise ChartError(f"the attribute '{match.group(1)}' is not allowed: diagrams cannot read files")
    if _DOT_TAG_RE.search(source):
        raise ChartError("<img> and src= in labels are not allowed: diagrams cannot read files")
    return source


def _body_start(source: str) -> int:
    """The index just after the `{` that opens the graph body (skipping quoted names and comments)."""
    i, n = 0, len(source)
    while i < n:
        char = source[i]
        if char == '"':
            i += 1
            while i < n and source[i] != '"':
                i += 2 if source[i] == "\\" else 1
        elif source.startswith("//", i) or char == "#":
            i = source.find("\n", i)
            i = n if i < 0 else i
        elif source.startswith("/*", i):
            i = source.find("*/", i + 2)
            i = n if i < 0 else i + 1
        elif char == "{":
            return i + 1
        i += 1
    raise ChartError("'source' is not a DOT graph: expected 'digraph name { ... }' or 'graph name { ... }'")


def themed_dot(source: str, theme: str = "") -> str:
    """DOT with the theme's defaults placed first in the body, so anything the agent sets itself wins."""
    check_dot(source)
    defaults = graphviz_defaults(get_theme(theme))
    start = _body_start(source)
    inject = f'\n graph [{defaults["graph"]}]; node [{defaults["node"]}]; edge [{defaults["edge"]}];\n'
    return source[:start] + inject + source[start:]


def render_dot_png(source: Any, theme: str = "") -> bytes:
    themed = themed_dot(check_dot(source), theme)
    executable = shutil.which("dot")
    if executable is None:
        raise ChartError("Graphviz is not installed on this machine, so diagrams cannot be drawn: ask the administrator to install it (apt install graphviz)")
    try:
        done = subprocess.run(
            [executable, "-Tsvg"], input=themed.encode(), capture_output=True, timeout=DOT_TIMEOUT, check=False,
            env={"PATH": os.environ.get("PATH", ""), "GV_FILE_PATH": "/nonexistent", "LANG": "C.UTF-8"},
        )
    except subprocess.TimeoutExpired as exc:
        raise ChartError(f"Graphviz took longer than {DOT_TIMEOUT} s and was stopped; simplify the graph") from exc
    except OSError as exc:
        raise ChartError(f"Graphviz could not be run ({exc.strerror or exc}); it must be installed (apt install graphviz)") from exc
    if done.returncode != 0 or not done.stdout.strip():
        lines = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise ChartError(f"invalid DOT: {lines[0][:300] if lines else 'dot failed'}")
    data = _run_worker({"kind": "svg", "svg": done.stdout.decode("utf-8", "replace")}, RENDER_TIMEOUT)
    w, h = png_size(data)
    if w > MAX_SIDE or h > MAX_SIDE:
        raise ChartError(f"the diagram would be {w}x{h} px; the limit is {MAX_SIDE}x{MAX_SIDE}. Split it or use fewer nodes")
    return data


def _render_request(request: dict) -> bytes:
    import vl_convert

    if request["kind"] == "vegalite":
        return vl_convert.vegalite_to_png(request["spec"], scale=SCALE, allowed_base_urls=[])
    if request["kind"] == "vegalite_svg":
        return vl_convert.vegalite_to_svg(request["spec"], allowed_base_urls=[]).encode("utf-8")
    return vl_convert.svg_to_png(request["svg"], scale=SCALE)


def _worker_main() -> None:
    """One request on stdin, the result on stdout, then exit."""
    request = json.load(sys.stdin)
    register_fonts()
    sys.stdout.buffer.write(_render_request(request))


def _serve_main() -> None:
    """Frames: 4-byte length + JSON request in; 1 status byte (0 ok, 1 error) + 4-byte length + payload out. Ends at EOF."""
    out = os.fdopen(os.dup(1), "wb", buffering=0)
    os.dup2(2, 1)  # anything a library prints goes to stderr, never into the frames
    register_fonts()
    inp = sys.stdin.buffer
    while True:
        head = inp.read(4)
        if len(head) < 4:
            return
        body = inp.read(int.from_bytes(head, "big"))
        try:
            status, data = 0, _render_request(json.loads(body))
        except Exception as exc:  # noqa: BLE001 - reported to the caller, the worker keeps serving
            lines = str(exc).strip().splitlines()
            status, data = 1, (lines[-1] if lines else type(exc).__name__)[:400].encode()
        out.write(bytes([status]) + len(data).to_bytes(4, "big") + data)


if __name__ == "__main__":
    _serve_main() if sys.argv[1:] == ["--serve"] else _worker_main()
