import hashlib
import multiprocessing
import tempfile
import unittest
from pathlib import Path

from src.migrations import runner
from src.migrations.errors import MigrationError
from src.migrations.registry import Migration, check_sequence
from src.migrations.runner import run_pending, status
from src.migrations.state import read_state


def tree_hash(root: Path) -> dict:
    """Relative path -> content hash of every file, ignoring runner bookkeeping."""
    skip = {runner.LOCK_FILE, runner.BACKUPS_DIR, ".state-version.json"}
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*")) if p.is_file() and p.relative_to(root).parts[0] not in skip
    }


def add_marker(name: str):
    """A migration that appends its name to `order.txt` once (idempotent)."""
    def apply(ctx):
        path = ctx.config_dir / "order.txt"
        lines = path.read_text().split() if path.exists() else []
        if name not in lines:
            lines.append(name)
        ctx.write_text(path, " ".join(lines))
        return {"changed": 1}
    return apply


def make(number: int, apply=None) -> Migration:
    return Migration(number, f"{number:04d}_test", "test", apply or add_marker(f"m{number}"))


def no_problems(config_dir, data_dir):
    return []


class RunnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Path(tmp.name) / "config"
        self.data = Path(tmp.name) / "data"
        (self.config / "user-a" / "agents").mkdir(parents=True)
        (self.config / "user-a" / "user.yaml").write_text("id: user-a\n")
        (self.config / "user-a" / "agents" / "nova.yaml").write_text("id: nova\n")
        self.data.mkdir()

    def run_it(self, migrations, **kwargs):
        kwargs.setdefault("validate", no_problems)
        return run_pending(self.config, self.data, migrations=migrations, **kwargs)

    def test_runs_in_order_and_bumps_version(self):
        result = self.run_it([make(1), make(2), make(3)])
        self.assertEqual((result.from_version, result.to_version), (0, 3))
        self.assertEqual([item["id"] for item in result.applied], ["0001_test", "0002_test", "0003_test"])
        self.assertEqual((self.config / "order.txt").read_text(), "m1 m2 m3")
        state = read_state(self.config)
        self.assertEqual(state.version, 3)
        self.assertEqual([item["id"] for item in state.applied], ["0001_test", "0002_test", "0003_test"])
        self.assertIn("app_version", state.applied[0])

    def test_second_run_changes_nothing(self):
        self.run_it([make(1), make(2)])
        before = tree_hash(self.config)
        result = self.run_it([make(1), make(2)])
        self.assertEqual(result.applied, [])
        self.assertEqual(tree_hash(self.config), before)
        self.assertEqual(len(list((self.config / runner.BACKUPS_DIR).iterdir())), 1)

    def test_only_new_migrations_run_later(self):
        self.run_it([make(1)])
        result = self.run_it([make(1), make(2)])
        self.assertEqual([item["id"] for item in result.applied], ["0002_test"])
        self.assertEqual((self.config / "order.txt").read_text(), "m1 m2")
        self.assertEqual(read_state(self.config).version, 2)

    def test_migrations_are_idempotent_when_rerun_by_hand(self):
        migration = make(1)
        migration.apply(__import__("src.migrations.context", fromlist=["x"]).MigrationContext(self.config, self.data))
        self.run_it([migration])
        self.assertEqual((self.config / "order.txt").read_text(), "m1")

    def test_fresh_install_is_stamped_without_running(self):
        for item in list(self.config.iterdir()):
            import shutil
            shutil.rmtree(item)
        result = self.run_it([make(1), make(2)])
        self.assertTrue(result.fresh)
        self.assertEqual(read_state(self.config).version, 2)
        self.assertFalse((self.config / "order.txt").exists())

    def test_missing_config_dir_is_created_and_stamped(self):
        import shutil
        shutil.rmtree(self.config)
        self.assertTrue(self.run_it([make(1)]).fresh)
        self.assertEqual(read_state(self.config).version, 1)

    def test_newer_state_refuses_to_start(self):
        self.run_it([make(1), make(2)])
        before = tree_hash(self.config)
        with self.assertRaises(MigrationError) as caught:
            self.run_it([make(1)])
        self.assertIn("newer RECALL", str(caught.exception))
        self.assertEqual(tree_hash(self.config), before)
        self.assertTrue(status(self.config, [make(1)]).newer)

    def test_failure_leaves_original_byte_identical(self):
        def boom(ctx):
            (ctx.config_dir / "user-a" / "user.yaml").write_text("id: changed\n")
            raise ValueError("bad key")
        before = tree_hash(self.config)
        with self.assertRaises(MigrationError) as caught:
            self.run_it([make(1), make(2, boom)])
        self.assertIn("0002_test", str(caught.exception))
        self.assertIn("bad key", str(caught.exception))
        self.assertEqual(tree_hash(self.config), before)
        self.assertEqual(read_state(self.config).version, 0)
        self.assertFalse(list(self.config.glob(f"{runner.STAGING_PREFIX}*")))
        self.assertFalse((self.config / runner.BACKUPS_DIR).exists())

    def test_validation_failure_aborts_the_swap(self):
        before = tree_hash(self.config)
        with self.assertRaises(MigrationError) as caught:
            self.run_it([make(1)], validate=lambda c, d: ["user-a/user.yaml: broken"])
        self.assertIn("user-a/user.yaml: broken", str(caught.exception))
        self.assertEqual(tree_hash(self.config), before)
        self.assertEqual(read_state(self.config).version, 0)

    def test_validation_receives_the_migrated_staging_copy(self):
        seen = {}
        def check(config_dir, data_dir):
            seen["text"] = (config_dir / "order.txt").read_text()
            seen["live"] = (self.config / "order.txt").exists()
            return []
        self.run_it([make(1)], validate=check)
        self.assertEqual(seen, {"text": "m1", "live": False})

    def test_swap_applies_changes_additions_and_deletions(self):
        (self.config / "user-a" / "gone.txt").write_text("x")
        (self.config / "same.txt").write_text("keep")
        def apply(ctx):
            (ctx.config_dir / "user-a" / "gone.txt").unlink()
            (ctx.config_dir / "user-a" / "agents" / "nova.yaml").write_text("id: nova\nname: Nova\n")
            (ctx.config_dir / "user-a" / "new").mkdir()
            (ctx.config_dir / "user-a" / "new" / "f.txt").write_text("n")
        self.run_it([make(1, apply)])
        self.assertFalse((self.config / "user-a" / "gone.txt").exists())
        self.assertEqual((self.config / "user-a" / "agents" / "nova.yaml").read_text(), "id: nova\nname: Nova\n")
        self.assertEqual((self.config / "user-a" / "new" / "f.txt").read_text(), "n")
        self.assertEqual((self.config / "same.txt").read_text(), "keep")

    def test_backup_holds_the_previous_tree_and_old_ones_rotate(self):
        for number in range(1, 6):
            result = self.run_it([make(n) for n in range(1, number + 1)])
        backups = sorted((self.config / runner.BACKUPS_DIR).iterdir())
        self.assertEqual(len(backups), 3)
        self.assertEqual([b.name.split("-")[1] for b in backups], ["v2", "v3", "v4"])
        self.assertEqual((result.backup / "order.txt").read_text(), "m1 m2 m3 m4")
        self.assertFalse((result.backup / runner.BACKUPS_DIR).exists())

    def test_data_files_are_written_after_validation_with_backup(self):
        task = self.data / "user-a" / "nova" / "chat.task.json"
        task.parent.mkdir(parents=True)
        task.write_text('{"wake": "held"}')
        def apply(ctx):
            ctx.write_json(task, {"wake": "pending"})
            self.assertEqual(ctx.read_json(task), {"wake": "pending"})  # a read sees the held write
            return {"tasks": 1}
        with self.assertRaises(MigrationError):
            self.run_it([make(1, apply)], validate=lambda c, d: ["nope"])
        self.assertEqual(task.read_text(), '{"wake": "held"}')
        result = self.run_it([make(1, apply)])
        self.assertEqual(result.data_files, 1)
        self.assertIn("pending", task.read_text())
        self.assertEqual(task.with_name("chat.task.json.bak-m0001").read_text(), '{"wake": "held"}')

    def test_dry_run_writes_nothing(self):
        before = tree_hash(self.config)
        result = self.run_it([make(1), make(2)], dry_run=True)
        self.assertTrue(result.dry_run)
        self.assertEqual([item["id"] for item in result.applied], ["0001_test", "0002_test"])
        self.assertEqual(sorted(p.name for p in self.config.iterdir()), ["user-a"])
        self.assertEqual(tree_hash(self.config), before)

    def test_dry_run_reports_validation_failure(self):
        with self.assertRaises(MigrationError):
            self.run_it([make(1)], dry_run=True, validate=lambda c, d: ["bad"])
        self.assertEqual(sorted(p.name for p in self.config.iterdir()), ["user-a"])

    def test_damaged_state_file_is_an_error(self):
        (self.config / ".state-version.json").write_text("{not json")
        with self.assertRaises(MigrationError):
            self.run_it([make(1)])

    def test_registry_rejects_gaps(self):
        with self.assertRaises(MigrationError):
            check_sequence([make(1), make(3)])

    def test_status(self):
        info = status(self.config, [make(1), make(2)])
        self.assertEqual((info.version, info.latest, [m.number for m in info.pending]), (0, 2, [1, 2]))


def _slow(ctx):
    import time
    time.sleep(0.5)
    add_marker("slow")(ctx)
    return {}


def _locked_worker(config, data, queue):
    result = run_pending(config, data, migrations=[make(1, _slow)], validate=no_problems)
    queue.put([item["id"] for item in result.applied])


class LockTests(unittest.TestCase):
    def test_two_runners_apply_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            config, data = Path(tmp) / "config", Path(tmp) / "data"
            (config / "user-a").mkdir(parents=True)
            (config / "user-a" / "user.yaml").write_text("id: user-a\n")
            data.mkdir()
            ctx = multiprocessing.get_context("fork")
            queue = ctx.Queue()
            procs = [ctx.Process(target=_locked_worker, args=(config, data, queue)) for _ in range(2)]
            for proc in procs:
                proc.start()
            results = sorted(queue.get(timeout=30) for _ in procs)
            for proc in procs:
                proc.join(10)
            self.assertEqual(results, [[], ["0001_test"]])
            self.assertEqual((config / "order.txt").read_text(), "slow")
            self.assertEqual(len(list((config / runner.BACKUPS_DIR).iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
