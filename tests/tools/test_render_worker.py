"""The long-lived SVG render worker: same output as the one-shot child, time limit, crash recovery, no leftovers."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import unittest

from src.utils import charts_render
from src.utils.charts_render import ChartError, RenderWorker, ROOT

SPEC = {
    "data": {"values": [{"a": i, "b": i * i} for i in range(10)]},
    "mark": "line",
    "encoding": {"x": {"field": "a", "type": "quantitative"}, "y": {"field": "b", "type": "quantitative"}},
}
REQUEST = {"kind": "vegalite_svg", "spec": SPEC}


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class RenderWorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.worker = RenderWorker(idle_seconds=0)
        self.addCleanup(self.worker.close)

    def test_lazy_start_and_reuse(self) -> None:
        self.assertIsNone(self.worker.pid)
        first = self.worker.render(REQUEST, 30)
        pid = self.worker.pid
        self.assertIsNotNone(pid)
        self.assertEqual(self.worker.render(REQUEST, 30), first)
        self.assertEqual(self.worker.pid, pid)

    def test_output_is_identical_to_the_one_shot_child(self) -> None:
        old = charts_render._run_worker(REQUEST, 60)
        self.assertEqual(self.worker.render(REQUEST, 30), old)

    def test_timeout_kills_the_worker_and_the_next_render_works(self) -> None:
        with self.assertRaises(ChartError) as caught:
            self.worker.render(REQUEST, 0.05)  # the first call alone needs about 0.4 s to load vl-convert
        self.assertIn("longer than", str(caught.exception))
        self.assertIsNone(self.worker.pid)
        self.assertTrue(self.worker.render(REQUEST, 30).startswith(b"<svg"))

    def test_killed_worker_is_replaced(self) -> None:
        self.worker.render(REQUEST, 30)
        pid = self.worker.pid
        os.kill(pid, signal.SIGKILL)
        self.worker._proc.wait()
        self.assertTrue(self.worker.render(REQUEST, 30).startswith(b"<svg"))
        self.assertNotEqual(self.worker.pid, pid)

    def test_crash_during_a_render_is_an_error_not_a_hang(self) -> None:
        class Crashing(RenderWorker):
            def _start(self):
                self._proc = subprocess.Popen(
                    [sys.executable, "-c", "import sys; sys.stdin.buffer.read(4); sys.exit(7)"],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0, cwd=ROOT,
                )
                self._count = 0
                return self._proc

        crashing = Crashing(idle_seconds=0)
        self.addCleanup(crashing.close)
        with self.assertRaises(ChartError) as caught:
            crashing.render(REQUEST, 10)
        self.assertIn("ended unexpectedly", str(caught.exception))
        self.assertIsNone(crashing.pid)

    def test_a_bad_spec_is_an_error_and_the_worker_keeps_serving(self) -> None:
        with self.assertRaises(ChartError):
            self.worker.render({"kind": "vegalite_svg", "spec": {"mark": "nonsense"}}, 30)
        pid = self.worker.pid
        self.assertIsNotNone(pid)
        self.assertTrue(self.worker.render(REQUEST, 30).startswith(b"<svg"))
        self.assertEqual(self.worker.pid, pid)

    def test_restart_after_max_renders(self) -> None:
        worker = RenderWorker(idle_seconds=0, max_renders=2)
        self.addCleanup(worker.close)
        worker.render(REQUEST, 30)
        worker.render(REQUEST, 30)
        pid = worker.pid
        worker.render(REQUEST, 30)
        self.assertNotEqual(worker.pid, pid)

    def test_idle_worker_exits(self) -> None:
        worker = RenderWorker(idle_seconds=0.2)
        self.addCleanup(worker.close)
        worker.render(REQUEST, 30)
        pid = worker.pid
        for _ in range(50):
            if worker.pid is None and not alive(pid):
                break
            time.sleep(0.1)
        self.assertIsNone(worker.pid)
        self.assertFalse(alive(pid))  # reaped, not a zombie

    def test_close_leaves_no_process(self) -> None:
        self.worker.render(REQUEST, 30)
        pid = self.worker.pid
        self.worker.close()
        self.assertFalse(alive(pid))
        self.worker.close()  # idempotent


if __name__ == "__main__":
    unittest.main()
