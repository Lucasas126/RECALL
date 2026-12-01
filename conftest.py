"""pytest entry point for the suite (the tests themselves are `unittest` classes; pytest only runs them).

`uv run pytest` is the standard full run: two xdist workers (`addopts` in pyproject.toml), never more
than two whatever `-n` says, and a queue so that only one full run is active on the machine at a time.
See `tests/README.md` and `tests/support/suite_lock.py`.
"""

import os
from pathlib import Path

import pytest

os.environ.setdefault("RECALL_SESSION_SECRET", "test")

MAX_WORKERS = 2  # the machine this suite shares has two CPUs; more workers only add memory


def _is_full_run(config) -> bool:
    """No path given, or the tests folder / repository root itself (not a module, folder or `-k` slice)."""
    from tests.support import suite_lock

    if config.option.keyword or config.option.markexpr:
        return False
    targets = [Path(str(arg).split("::")[0]).resolve() for arg in (config.args or [])]
    return not targets or all(path in (suite_lock.TESTS_DIR, suite_lock.TESTS_DIR.parent) for path in targets)


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    if os.environ.get("PYTEST_XDIST_WORKER"):
        return  # workers inherit the lock of the controller that started them
    workers = getattr(config.option, "numprocesses", None)
    if isinstance(workers, int) and workers > MAX_WORKERS:
        config.option.numprocesses = MAX_WORKERS
    if _is_full_run(config):
        from tests.support import suite_lock

        suite_lock.acquire()  # runs before the workers start, so they see RECALL_TESTS_LOCK_HELD


def pytest_xdist_auto_num_workers(config):
    return MAX_WORKERS
