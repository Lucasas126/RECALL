"""One full test run at a time per machine.

A full run keeps both CPUs busy and about 1 GB of memory, so several of them at once (for example
several agents or developers sharing one box) slow everything down and can exhaust memory. The runners
call `acquire_for_full_run()` before a full run; a second one waits here until the first ends. The lock
is an OS file lock, so it is released when the process ends, even if it is killed.

Small runs (one module, one folder) never wait. Set `RECALL_TESTS_NO_LOCK=1` to skip the lock, and
`RECALL_TESTS_LOCK` to use another lock file. CI runners (`CI` set) skip it too: they are not shared.
"""

from __future__ import annotations

import atexit
import os
import sys
import time
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows: no file lock, runs are not serialised
    fcntl = None  # type: ignore[assignment]

HELD_ENV = "RECALL_TESTS_LOCK_HELD"  # inherited by xdist workers so they do not wait for their own parent
TESTS_DIR = Path(__file__).resolve().parent.parent
_held = None  # the open lock file; it keeps the lock until `release()` closes it when the process exits


def lock_path() -> Path:
    return Path(os.environ.get("RECALL_TESTS_LOCK") or "/tmp/recall-tests.lock")


def disabled() -> bool:
    return fcntl is None or bool(os.environ.get("RECALL_TESTS_NO_LOCK") or os.environ.get("CI") or os.environ.get(HELD_ENV))


def is_full_unittest_run(argv: list[str]) -> bool:
    """`python -m unittest` / `unittest discover` over the whole tests folder (or the repo root) with the default pattern."""
    if not argv or not argv[0].endswith(("-m unittest", "unittest", "unittest/__main__.py")):
        return False  # not started by the unittest runner (pytest, an IDE, a script importing the tests)
    args = argv[1:]
    if not args:
        return True  # bare `python -m unittest` discovers from the current folder
    if args[0] != "discover":
        return False
    start, pattern, positional = ".", "test*.py", []
    rest = iter(args[1:])
    for arg in rest:
        if arg in ("-s", "--start-directory"):
            start = next(rest, start)
        elif arg in ("-p", "--pattern"):
            pattern = next(rest, pattern)
        elif arg in ("-t", "--top-level-directory"):
            next(rest, None)
        elif not arg.startswith("-"):
            positional.append(arg)
    if positional:
        start = positional[0]
        pattern = positional[1] if len(positional) > 1 else pattern
    return Path(start).resolve() in (TESTS_DIR, TESTS_DIR.parent) and pattern in ("test*.py", "test_*.py")


def acquire(wait_notice_seconds: float = 20.0) -> None:
    """Take the lock, waiting if another full run holds it. Idempotent."""
    global _held
    if _held is not None or disabled():
        return
    path = lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+")
    try:
        os.chmod(path, 0o666)  # other users on the machine must be able to queue on it as well
    except OSError:
        pass
    started, noticed, next_notice = time.monotonic(), False, 0.0
    try:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                elapsed = time.monotonic() - started
                if elapsed >= next_notice:  # once at the start, then every `wait_notice_seconds`
                    holder = _read_holder(path)
                    print(f"[tests] another full test run is in progress{holder}; waiting for it to finish "
                          f"(RECALL_TESTS_NO_LOCK=1 skips the queue)", file=sys.stderr, flush=True)
                    noticed, next_notice = True, elapsed + wait_notice_seconds
                time.sleep(1.0)
        handle.seek(0)
        handle.truncate()
        handle.write(f"{os.getpid()} {' '.join(sys.argv[:6])}\n")
        handle.flush()
    except BaseException:  # interrupted while queued: never leave the handle open
        handle.close()
        raise
    _held = handle
    atexit.register(release)
    os.environ[HELD_ENV] = str(os.getpid())  # child processes of this run (xdist workers) skip the queue
    waited = time.monotonic() - started
    if noticed:
        print(f"[tests] waited {waited:.0f} s; running now", file=sys.stderr, flush=True)


def release() -> None:
    """Close the lock file, which releases the lock. Runs at exit; the lock is held for the whole run until then."""
    global _held
    handle, _held = _held, None
    if handle is not None:
        handle.close()


def _read_holder(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return f" ({text})" if text else ""


def acquire_for_full_run() -> None:
    """Called by `tests/__init__.py` when unittest imports the tests package: queue only for a full run."""
    if not disabled() and is_full_unittest_run(sys.argv):
        acquire()
