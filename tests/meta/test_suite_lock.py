import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.support import suite_lock

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = "import sys; sys.path.insert(0, sys.argv[1]); from tests.support import suite_lock; suite_lock.acquire(); {extra}"


class SuiteLockLifecycleTests(unittest.TestCase):
    def run_holder(self, lock: Path, extra: str = "") -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if k not in ("CI", suite_lock.HELD_ENV, "RECALL_TESTS_NO_LOCK")}
        env["RECALL_TESTS_LOCK"] = str(lock)
        return subprocess.run([sys.executable, "-W", "error::ResourceWarning", "-c", SCRIPT.format(extra=extra), str(ROOT)],
                              env=env, capture_output=True, text=True, timeout=60)

    def test_the_lock_file_is_closed_at_exit_without_a_resource_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            done = self.run_holder(Path(tmp) / "t.lock")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("ResourceWarning", done.stderr)

    def test_the_lock_is_held_until_release_and_free_afterwards(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / "t.lock"
            probe = ("import fcntl, sys; h = open(sys.argv[2], 'a+'); "
                     "\ntry:\n fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB); print('free')\nexcept BlockingIOError:\n print('held')")
            extra = ("import subprocess; "
                     f"print(subprocess.run([sys.executable, '-c', {probe!r}, sys.argv[1], sys.argv[2]], capture_output=True, text=True).stdout.strip()); "
                     "suite_lock.release(); "
                     f"print(subprocess.run([sys.executable, '-c', {probe!r}, sys.argv[1], sys.argv[2]], capture_output=True, text=True).stdout.strip())")
            env = {k: v for k, v in os.environ.items() if k not in ("CI", suite_lock.HELD_ENV, "RECALL_TESTS_NO_LOCK")}
            env["RECALL_TESTS_LOCK"] = str(lock)
            done = subprocess.run([sys.executable, "-W", "error::ResourceWarning", "-c", SCRIPT.format(extra=extra), str(ROOT), str(lock)],
                                  env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.split(), ["held", "free"])


if __name__ == "__main__":
    unittest.main()
