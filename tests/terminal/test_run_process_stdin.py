from __future__ import annotations

import sys
import threading
import time
import unittest

from src.providers.cancellation import CancellationToken
from src.terminal.backends import run_process


def _run(script: str, payload: bytes | None, timeout: float, cancellation=None):
    import os
    return run_process(["bash", "-c", script], cwd=None, env={"PATH": os.environ.get("PATH", "")}, timeout=timeout,
                       stdin=payload, cancellation=cancellation)


def _feeders():
    return [t for t in threading.enumerate() if getattr(t, "_target", None) is not None
            and t._target.__name__ == "_feed_stdin"]


@unittest.skipIf(sys.platform == "win32", "needs bash")
class RunProcessStdinTests(unittest.TestCase):
    def test_slow_reader_gets_a_payload_larger_than_the_pipe_buffer(self):
        started = time.monotonic()
        result = _run("sleep 1; cat > /dev/null; echo done", b"x" * 300_000, 15)
        self.assertFalse(result.timed_out)
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.stdout.strip(), "done")
        self.assertLess(time.monotonic() - started, 10)

    def test_slow_reader_receives_every_byte(self):
        result = _run("sleep 1; wc -c", b"x" * 150_000, 15)
        self.assertFalse(result.timed_out)
        self.assertEqual(result.stdout.strip(), "150000")

    def test_no_stdin_closes_it_at_once(self):
        result = _run("cat; echo eof", None, 10)
        self.assertFalse(result.timed_out)
        self.assertEqual(result.stdout.strip(), "eof")

    def test_timeout_kills_a_process_that_never_reads_a_big_payload(self):
        started = time.monotonic()
        result = _run("sleep 30", b"x" * 500_000, 1)
        self.assertTrue(result.timed_out)
        self.assertLess(time.monotonic() - started, 10)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and _feeders():
            time.sleep(0.05)
        self.assertEqual(_feeders(), [])  # the writer thread ended when the process was killed

    def test_cancel_kills_a_process_that_never_reads_a_big_payload(self):
        token = CancellationToken()
        threading.Timer(0.5, token.cancel).start()
        started = time.monotonic()
        result = _run("sleep 30", b"x" * 500_000, 20, cancellation=token)
        self.assertTrue(result.cancelled)
        self.assertLess(time.monotonic() - started, 10)


if __name__ == "__main__":
    unittest.main()
