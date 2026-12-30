"""File system failures (full disk, permissions) around the migration runner (fictional trees only)."""

import contextlib
import errno
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.admin import users
from src.migrations import journal, recovery, restore, runner
from src.migrations.errors import MigrationError, describe_os_error
from src.migrations.registry import Migration
from src.migrations.runner import run_pending
from src.migrations.state import read_state
from tests.migrations.test_isolation import snapshot
from tests.migrations.test_runner import make, no_problems


def enospc(path="/x/journal.json"):
    return OSError(errno.ENOSPC, "No space left on device", path)


def denied(path="/x/.migrate.lock"):
    return PermissionError(errno.EACCES, "Permission denied", path)


class FsBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.config, self.data = self.base / "config", self.base / "data"
        (self.config / "user-a" / "agents").mkdir(parents=True)
        (self.config / "user-a" / "user.yaml").write_text("id: user-a\n")
        (self.config / "user-a" / "agents" / "nova.yaml").write_text("id: nova\n")
        self.data.mkdir()
        self.migrations = [make(1)]

    def run_it(self, migrations=None, **kwargs):
        kwargs.setdefault("validate", no_problems)
        return run_pending(self.config, self.data, migrations=migrations or self.migrations, **kwargs)

    def trees(self):
        return snapshot(self.config), snapshot(self.data)

    def runs(self):
        return journal.run_folders(self.config, runner.BACKUPS_DIR)


class DescribeTests(unittest.TestCase):
    def test_short_actionable_lines(self):
        text = describe_os_error(enospc("/some/dir/journal.json"))
        self.assertIn("no space left on device", text)
        self.assertIn("/some/dir/journal.json", text)
        self.assertIn("free disk space", text)
        self.assertNotIn("\n", text)
        self.assertIn("access", describe_os_error(denied()))
        self.assertTrue(describe_os_error(OSError("odd")))  # no errno, no path


class StartupAndRunFailureTests(FsBase):
    def test_full_disk_on_the_first_journal_write_is_a_clean_error_and_leaves_nothing(self):
        before = self.trees()
        with patch.object(journal, "write_text", side_effect=enospc()), self.assertRaises(MigrationError) as caught:
            self.run_it()
        self.assertIsInstance(caught.exception, MigrationError)
        self.assertIn("no space left", str(caught.exception))
        self.assertNotIn("Traceback", str(caught.exception))
        self.assertEqual(self.trees(), before)  # no empty run folder, no backups folder
        self.assertEqual(read_state(self.config).version, 0)
        self.assertEqual(self.run_it(dry_run=True).applied[0]["id"], "0001_test")  # the dry run is not blocked
        self.assertEqual(self.run_it().to_version, 1)

    def test_permission_error_on_the_lock_is_a_clean_error_without_a_no_changes_claim(self):
        with patch.object(runner, "exclusive_file_lock", side_effect=denied()), self.assertRaises(MigrationError) as caught:
            self.run_it()
        message = str(caught.exception)
        self.assertIn("permission denied", message)
        self.assertIn("access", message)
        self.assertNotIn("Nothing was changed", message)  # a generic file system error cannot promise that

    def test_error_in_the_staging_copy_is_clean(self):
        with patch.object(runner, "_copy_tree", side_effect=enospc("/x/staging")), self.assertRaises(MigrationError) as caught:
            self.run_it()
        self.assertIn("no space left", str(caught.exception))
        self.assertEqual(self.runs(), [])

    def test_startup_exits_with_a_short_message(self):
        with patch("src.config.settings.CONFIG_DIR", self.config), patch("src.config.settings.DATA_DIR", self.data), \
                patch("src.migrations.runner.discover", lambda: self.migrations), \
                patch("src.migrations.runner.validate_config", no_problems), \
                patch.object(journal, "write_text", side_effect=enospc()), self.assertRaises(SystemExit) as caught:
            runner.migrate_at_startup()
        text = str(caught.exception)
        self.assertTrue(text.startswith("RECALL cannot start: "))
        self.assertIn("no space left", text)
        self.assertNotIn("\n", text)

    def test_full_disk_during_recovery_is_clean_and_the_run_stays_unfinished(self):
        with patch.object(runner, "write_state", side_effect=OSError("disk full")), self.assertRaises(MigrationError):
            self.run_it()
        [(name, _)] = journal.unfinished(self.config)
        with patch.object(recovery, "_put_back", side_effect=enospc("/x/user-a/user.yaml")), self.assertRaises(MigrationError) as caught:
            self.run_it()
        self.assertIn("no space left", str(caught.exception))
        self.assertEqual(journal.unfinished(self.config)[0][0], name)  # never deleted
        self.assertEqual(self.run_it().to_version, 1)  # the next start rolls back and migrates

    def test_read_only_helpers_translate_too(self):
        self.run_it()
        with patch.object(restore.journal, "status_of", side_effect=denied("/x/.backups/pre-v0-1")), \
                self.assertRaises(MigrationError) as caught:
            runner.list_backups(self.config)
        self.assertIn("permission denied", str(caught.exception))
        with patch.object(runner.restore, "preview", side_effect=denied()), self.assertRaises(MigrationError):
            runner.preview_restore(self.config, self.data, "pre-v0-20260101T000000000000")
        with patch.object(runner.restore, "restore", side_effect=enospc()), self.assertRaises(MigrationError):
            runner.restore_backup(self.config, self.data, "pre-v0-20260101T000000000000", writers_stopped=True)
        with patch.object(runner, "read_state", side_effect=denied()), self.assertRaises(MigrationError):
            runner.status(self.config, self.migrations)


class CliTests(FsBase):
    def call(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                patch("src.migrations.runner.discover", lambda: self.migrations), \
                patch("src.migrations.runner.validate_config", no_problems):
            code = users.main(["migrate", *args, "--config-dir", str(self.config), "--data-dir", str(self.data)])
        return code, out.getvalue(), err.getvalue()

    def test_run_reports_one_error_line(self):
        with patch.object(journal, "write_text", side_effect=enospc()):
            code, out, err = self.call("run")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("error: "))
        self.assertEqual(len(err.strip().splitlines()), 1)
        self.assertIn("no space left", err)
        self.assertNotIn("Traceback", err)

    def test_dry_run_backups_and_restore_report_clean_errors(self):
        with patch.object(runner, "_copy_tree", side_effect=denied("/x/config")):
            code, _, err = self.call("run", "--dry-run")
        self.assertEqual((code, err.startswith("error: "), "Traceback" in err), (1, True, False))
        with patch.object(runner.restore, "list_backups", side_effect=denied()):
            code, _, err = self.call("backups")
        self.assertEqual((code, err.startswith("error: ")), (1, True))
        with patch.object(runner.restore, "restore", side_effect=enospc()):
            code, _, err = self.call("restore", "pre-v0-20260101T000000000000", "--confirm-writers-stopped")
        self.assertEqual((code, err.startswith("error: ")), (1, True))
        with patch.object(runner, "read_state", side_effect=denied()):
            code, _, err = self.call("status")
        self.assertEqual((code, err.startswith("error: ")), (1, True))


class RunFolderCleanupTests(FsBase):
    def test_failure_on_the_marker_removes_the_new_folder_and_the_backups_folder_it_made(self):
        before = self.trees()
        with patch.object(journal, "write_text", side_effect=enospc()), self.assertRaises(MigrationError):
            self.run_it()
        self.assertEqual(self.trees(), before)
        self.assertFalse((self.config / runner.BACKUPS_DIR).exists())

    def test_failure_on_the_journal_keeps_older_backups_and_removes_only_the_new_artifacts(self):
        self.run_it()
        older = self.runs()
        before = self.trees()
        real = journal.write_text
        def fail_on_journal(path, text, **kwargs):
            if Path(path).name == journal.JOURNAL_FILE:
                raise enospc()
            real(path, text, **kwargs)
        with patch.object(journal, "write_text", fail_on_journal), self.assertRaises(MigrationError):
            self.run_it([make(1), make(2)])
        self.assertEqual(self.runs(), older)
        self.assertEqual(self.trees(), before)

    def test_unknown_content_in_the_new_folder_is_never_deleted(self):
        real = journal.write_text
        def stray_then_fail(path, text, **kwargs):
            if Path(path).name == journal.JOURNAL_FILE:
                (Path(path).parent.parent / "stray.txt").write_text("not ours")
                raise enospc()
            real(path, text, **kwargs)
        with patch.object(journal, "write_text", stray_then_fail), self.assertRaises(MigrationError):
            self.run_it()
        [folder] = self.runs()
        self.assertEqual((folder / "stray.txt").read_text(), "not ours")
        self.assertEqual(journal.status_of(folder), "unreadable")  # the leftover blocks until it is handled by hand
        with self.assertRaises(MigrationError):
            self.run_it(dry_run=True)

    def test_dry_run_fails_closed_on_remnants_and_writes_nothing(self):
        folder = self.config / runner.BACKUPS_DIR / "pre-v0-20260101T000000000000"
        folder.mkdir(parents=True)
        (folder / journal.RUN_MARKER).write_text("2\n")
        (folder / journal.JOURNAL_DIR).mkdir()
        before = self.trees()
        with self.assertRaises(MigrationError) as caught:
            self.run_it(dry_run=True)
        self.assertIn("empty", str(caught.exception))
        self.assertEqual(self.trees(), before)
        self.assertEqual(self.run_it().to_version, 1)  # a real run removes the empty remnant and migrates
        self.assertFalse(folder.exists())

    def test_ambiguous_remnants_are_refused_by_both_modes_and_kept(self):
        folder = self.config / runner.BACKUPS_DIR / "pre-v0-20260101T000000000000"
        (folder / journal.JOURNAL_DIR).mkdir(parents=True)
        (folder / journal.RUN_MARKER).write_text("2\n")
        (folder / "user-a").mkdir()
        (folder / "user-a" / "user.yaml").write_text("id: user-a\n")
        before = self.trees()
        for dry in (True, False):
            with self.assertRaises(MigrationError):
                self.run_it(dry_run=dry)
            self.assertEqual(self.trees(), before)

    def test_a_config_file_named_like_the_run_marker_cannot_replace_it(self):
        (self.config / journal.RUN_MARKER).write_text("a config file, not a marker\n")
        result = self.run_it()
        self.assertEqual((result.backup / journal.RUN_MARKER).read_text(), f"{journal.FORMAT}\n")
        self.assertEqual((self.config / journal.RUN_MARKER).read_text(), "a config file, not a marker\n")
        self.assertEqual(journal.status_of(result.backup), journal.COMMITTED)
        self.assertEqual(journal.unfinished(self.config), [])


def failing_backup_removal(error):
    """An `rmtree` that fails inside the backups folder only (the staging copy is removed normally)."""
    real = shutil.rmtree
    def rmtree(path, *args, **kwargs):
        if runner.BACKUPS_DIR in Path(path).parts:
            raise error
        return real(path, *args, **kwargs)
    return patch.object(shutil, "rmtree", rmtree)


class RotationFailureTests(FsBase):
    def committed_runs(self, count):
        for number in range(1, count + 1):
            self.run_it([make(n) for n in range(1, number + 1)])

    def test_rotation_failure_after_the_commit_is_a_warning_not_a_failure(self):
        self.committed_runs(3)
        with failing_backup_removal(enospc("/x/old")), self.assertLogs("recall.migrations", "WARNING") as logs:
            result = self.run_it([make(n) for n in range(1, 5)])
        self.assertEqual(result.to_version, 4)
        self.assertEqual(read_state(self.config).version, 4)
        self.assertEqual(journal.read(result.backup)["status"], journal.COMMITTED)
        self.assertEqual(journal.unfinished(self.config), [])
        [warning] = result.warnings
        self.assertIn("committed", warning)
        self.assertIn("no space left", warning)
        self.assertNotIn("rolled back", warning.lower().replace("not rolled back", ""))
        self.assertTrue(any("migrations.backups.rotation_failed" in line for line in logs.output))

    def test_a_half_deleted_backup_never_looks_unfinished_and_is_cleaned_later(self):
        self.committed_runs(3)
        real = shutil.rmtree
        failing = [True]
        def partial(path, *args, **kwargs):
            if runner.BACKUPS_DIR not in Path(path).parts:
                return real(path, *args, **kwargs)
            if failing[0]:
                for item in sorted(Path(path).rglob(journal.JOURNAL_FILE)):
                    item.unlink()  # the journal goes first, then the disk fails
                raise enospc(str(path))
            return real(path, *args, **kwargs)
        with patch.object(shutil, "rmtree", partial):
            result = self.run_it([make(n) for n in range(1, 5)])
            self.assertTrue(result.warnings)
            self.assertEqual(journal.unfinished(self.config), [])  # not a run: it was renamed out of the way first
            self.assertEqual(runner.list_backups(self.config)[1], 1)  # listed as an ignored entry, not as a backup
            failing[0] = False
            self.assertEqual(self.run_it([make(n) for n in range(1, 6)]).to_version, 5)
        self.assertEqual([d.name for d in (self.config / runner.BACKUPS_DIR).iterdir() if d.name.startswith(journal.DELETING_PREFIX)], [])

    def test_a_failed_rename_leaves_the_old_backup_whole(self):
        self.committed_runs(3)
        oldest = self.runs()[0]
        with patch.object(Path, "rename", side_effect=denied(str(oldest))):
            result = self.run_it([make(n) for n in range(1, 5)])
        self.assertTrue(result.warnings)
        self.assertEqual(journal.status_of(oldest), journal.COMMITTED)

    def test_rotation_never_touches_an_unfinished_run_even_when_it_fails(self):
        self.committed_runs(2)
        with patch.object(runner, "write_state", side_effect=OSError("disk full")), self.assertRaises(MigrationError):
            self.run_it([make(n) for n in range(1, 4)])
        [(name, status)] = journal.unfinished(self.config)
        with failing_backup_removal(enospc()):
            runner._rotate_backups(self.config)
        self.assertEqual(journal.unfinished(self.config), [(name, status)])

    def test_cli_prints_the_warning_and_succeeds(self):
        self.committed_runs(3)
        out, err = io.StringIO(), io.StringIO()
        with patch("src.migrations.runner.discover", lambda: [make(n) for n in range(1, 5)]), \
                patch("src.migrations.runner.validate_config", no_problems), \
                failing_backup_removal(enospc("/x/old")), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = users.main(["migrate", "run", "--config-dir", str(self.config), "--data-dir", str(self.data)])
        self.assertEqual(code, 0)
        self.assertIn("warning: ", err.getvalue())
        self.assertIn("state version 3 -> 4", out.getvalue())


class RotationOwnershipTests(FsBase):
    """Rotation deletes only what it can prove it made; unknown names, links and look-alikes are never touched."""

    def backups(self):
        return self.config / runner.BACKUPS_DIR

    def committed_runs(self, count):
        for number in range(1, count + 1):
            self.run_it([make(n) for n in range(1, number + 1)])

    def test_unknown_names_survive_rotation(self):
        self.committed_runs(1)
        sentinel = self.backups() / ".deleting-personal"
        sentinel.mkdir()
        (sentinel / "notes.txt").write_text("keep")
        unrelated = self.backups() / "old-notes"  # an unrelated folder: no marker, no journal, so it reads as "legacy"
        unrelated.mkdir()
        (unrelated / "a.txt").write_text("keep")
        lookalike = self.backups() / "pre-v0-notes"
        lookalike.mkdir()
        (lookalike / "b.txt").write_text("keep")
        self.committed_runs(5)  # more rotations than the pool keeps
        for folder, name in ((sentinel, "notes.txt"), (unrelated, "a.txt"), (lookalike, "b.txt")):
            self.assertEqual((folder / name).read_text(), "keep", folder.name)

    def test_a_tombstone_with_a_run_id_is_swept_but_a_link_or_file_is_not(self):
        self.committed_runs(1)
        stale = self.backups() / ".deleting-pre-v0-20200101T000000000000"
        stale.mkdir()
        (stale / "x").write_text("old")
        (stale / journal.TOMBSTONE_MARKER).write_text(journal.TOMBSTONE_TEXT)
        target = self.base / "elsewhere"
        target.mkdir()
        (target / "keep.txt").write_text("keep")
        link = self.backups() / ".deleting-pre-v0-20200102T000000000000"
        link.symlink_to(target, target_is_directory=True)
        plain = self.backups() / ".deleting-pre-v0-20200103T000000000000"
        plain.write_text("a file")
        self.assertEqual(runner._rotate_backups(self.config), [])
        self.assertFalse(stale.exists())
        self.assertTrue(link.is_symlink())
        self.assertEqual((target / "keep.txt").read_text(), "keep")
        self.assertEqual(plain.read_text(), "a file")

    def test_a_run_id_folder_that_is_a_link_is_never_removed_or_followed(self):
        self.committed_runs(4)
        target = self.base / "elsewhere"
        target.mkdir()
        (target / "keep.txt").write_text("keep")
        link = self.backups() / "pre-v0-20190101T000000000000"
        link.symlink_to(target, target_is_directory=True)
        runner._rotate_backups(self.config)
        self.assertTrue(link.is_symlink())
        self.assertEqual((target / "keep.txt").read_text(), "keep")

    def test_unrelated_folders_still_do_not_count_as_unfinished_or_runs(self):
        unrelated = self.backups() / "old-notes"
        unrelated.mkdir(parents=True)
        self.assertEqual(journal.unfinished(self.config), [])
        self.assertEqual(self.run_it().to_version, 1)

    def remnant(self, marker):
        folder = self.backups() / "pre-v0-20260101T000000000000"
        (folder / journal.JOURNAL_DIR).mkdir(parents=True)
        marker(folder / journal.RUN_MARKER)
        return folder

    def test_a_marker_that_is_a_folder_with_contents_is_not_an_empty_remnant(self):
        def directory(path):
            path.mkdir()
            (path / "precious.txt").write_text("keep")
        folder = self.remnant(directory)
        self.assertFalse(journal.is_empty_remnant(folder))
        for dry in (True, False):
            with self.assertRaises(MigrationError):
                self.run_it(dry_run=dry)
            self.assertEqual((folder / journal.RUN_MARKER / "precious.txt").read_text(), "keep")

    def test_a_marker_with_other_content_or_an_empty_marker_folder_is_not_an_empty_remnant(self):
        for marker in (lambda p: p.write_text("hello\n"), lambda p: p.mkdir(), lambda p: p.symlink_to(self.base)):
            folder = self.remnant(marker)
            self.assertFalse(journal.is_empty_remnant(folder))
            with self.assertRaises(MigrationError):
                self.run_it()
            self.assertTrue(folder.is_dir())
            shutil.rmtree(folder)

    def test_enumeration_failure_after_the_commit_is_a_warning(self):
        self.committed_runs(1)
        real = Path.iterdir
        def broken(path):
            if path.name == runner.BACKUPS_DIR:
                raise denied(str(path))
            return real(path)
        with patch.object(Path, "iterdir", broken):
            warnings = runner._rotate_backups(self.config)
        self.assertEqual(len(warnings), 1)
        self.assertIn("permission denied", warnings[0])
        with patch.object(journal, "status_of", side_effect=denied()):  # classification fails
            warnings = runner._rotate_backups(self.config)
        self.assertEqual(len(warnings), 1)

    def test_a_run_whose_rotation_cannot_list_still_succeeds(self):
        self.committed_runs(1)
        real = journal.status_of
        def after_commit(folder):
            if read_state(self.config).version == 2:  # only once the new state is written: the rotation, not the start
                raise denied(str(folder))
            return real(folder)
        with patch.object(journal, "status_of", after_commit):
            result = self.run_it([make(1), make(2)])
        self.assertEqual(read_state(self.config).version, 2)
        self.assertEqual(len(result.warnings), 1)
        self.assertIn("committed", result.warnings[0])


class OwnershipEvidenceTests(FsBase):
    """A name alone is never proof: stale staging and leftovers are removed only with positive ownership evidence."""

    def sentinel(self, parent: Path, name: str) -> Path:
        folder = parent / name
        folder.mkdir(parents=True)
        (folder / "keep.txt").write_text("keep")
        return folder

    def stage(self, name: str, marker: str | None = None) -> Path:
        folder = self.sentinel(self.config, name)
        if marker is not None:
            (folder / runner.STAGING_MARKER).write_text(marker)
        return folder

    def test_stale_staging_with_evidence_is_removed_and_everything_else_kept(self):
        owned = self.stage(".migrating-20200101T000000000000", runner.STAGING_TEXT)
        notes = self.stage(".migrating-notes")
        lookalike = self.stage(".migrating-20200102T000000000000")  # exact id, no evidence
        wrong = self.stage(".migrating-20200103T000000000000", "hello\n")
        folder_marker = self.stage(".migrating-20200104T000000000000")
        (folder_marker / runner.STAGING_MARKER).mkdir()
        (folder_marker / runner.STAGING_MARKER / "inner.txt").write_text("keep")
        unrelated = self.sentinel(self.config, "user-b-notes")
        self.assertEqual(self.run_it().to_version, 1)
        self.assertFalse(owned.exists())
        for kept in (notes, lookalike, wrong, folder_marker):
            self.assertEqual((kept / "keep.txt").read_text(), "keep", kept.name)
        self.assertEqual((folder_marker / runner.STAGING_MARKER / "inner.txt").read_text(), "keep")
        self.assertEqual((unrelated / "keep.txt").read_text(), "keep")

    def test_a_staging_link_or_file_is_never_followed_or_removed(self):
        target = self.sentinel(self.base, "elsewhere")
        link = self.config / ".migrating-20200101T000000000000"
        link.symlink_to(target, target_is_directory=True)
        with self.assertRaises(MigrationError):  # the link guard refuses it first, as before
            self.run_it()
        self.assertEqual((target / "keep.txt").read_text(), "keep")

    def test_a_crashed_run_leaves_its_own_staging_removable(self):
        def interrupted(config_dir, data_dir):
            raise KeyboardInterrupt  # the validation: the run dies before it commits, its staging stays behind
        with patch.object(runner.shutil, "rmtree", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_it(validate=interrupted)
        [left] = self.config.glob(".migrating-*")
        self.assertTrue((left / runner.STAGING_MARKER).is_file())
        self.assertEqual(self.run_it().to_version, 1)
        self.assertEqual(list(self.config.glob(".migrating-*")), [])

    def test_the_staging_marker_is_never_migrated_or_swapped(self):
        result = self.run_it()
        self.assertFalse((self.config / runner.STAGING_MARKER).exists())
        self.assertFalse((result.backup / runner.STAGING_MARKER).exists())

    def test_a_staging_that_cannot_be_removed_is_a_warning_and_the_run_goes_on(self):
        owned = self.stage(".migrating-20200101T000000000000", runner.STAGING_TEXT)
        with patch.object(runner.journal, "remove_marked_tree", side_effect=enospc(str(owned))), \
                self.assertLogs("recall.migrations", "WARNING"):
            self.assertEqual(self.run_it().to_version, 1)
        self.assertTrue(owned.exists())

    def test_tombstones_need_the_rotation_marker_not_just_a_valid_name(self):
        self.run_it()
        backups = self.config / runner.BACKUPS_DIR
        by_name = self.sentinel(backups, ".deleting-pre-v0-20200101T000000000000")  # valid id, no evidence
        wrong = self.sentinel(backups, ".deleting-pre-v0-20200102T000000000000")
        (wrong / journal.TOMBSTONE_MARKER).write_text("x\n")
        directory = self.sentinel(backups, ".deleting-pre-v0-20200103T000000000000")
        (directory / journal.TOMBSTONE_MARKER).mkdir()
        owned = self.sentinel(backups, ".deleting-pre-v0-20200104T000000000000")
        (owned / journal.TOMBSTONE_MARKER).write_text(journal.TOMBSTONE_TEXT)
        self.assertEqual(runner._rotate_backups(self.config), [])
        self.assertFalse(owned.exists())
        for kept in (by_name, wrong, directory):
            self.assertEqual((kept / "keep.txt").read_text(), "keep", kept.name)

    def test_rotation_marks_a_backup_before_it_hides_it(self):
        for number in range(1, 5):
            self.run_it([make(n) for n in range(1, number + 1)])
        seen = []
        real = shutil.rmtree
        def spy(path, *args, **kwargs):
            if Path(path).name.startswith(journal.DELETING_PREFIX) or Path(path).parent.name.startswith(journal.DELETING_PREFIX):
                seen.append(Path(path).name)
            return real(path, *args, **kwargs)
        with patch.object(shutil, "rmtree", spy):
            runner._rotate_backups(self.config)  # nothing more to rotate: no evidence-less deletion happens
        self.assertEqual(seen, [])

    def test_an_interrupted_removal_keeps_its_marker_until_last(self):
        for number in range(1, 4):
            self.run_it([make(n) for n in range(1, number + 1)])
        real = shutil.rmtree
        def fail(path, *args, **kwargs):
            if journal.DELETING_PREFIX in str(path):
                raise enospc(str(path))
            return real(path, *args, **kwargs)
        with patch.object(shutil, "rmtree", fail):
            result = self.run_it([make(n) for n in range(1, 5)])
        self.assertTrue(result.warnings)
        [leftover] = [d for d in (self.config / runner.BACKUPS_DIR).iterdir() if d.name.startswith(journal.DELETING_PREFIX)]
        self.assertTrue((leftover / journal.TOMBSTONE_MARKER).is_file())  # still provably ours, retried next time
        self.assertEqual(self.run_it([make(n) for n in range(1, 6)]).to_version, 5)
        self.assertEqual([d.name for d in (self.config / runner.BACKUPS_DIR).iterdir() if d.name.startswith(journal.DELETING_PREFIX)], [])


if __name__ == "__main__":
    unittest.main()
