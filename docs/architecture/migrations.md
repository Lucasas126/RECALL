# state migrations

RECALL keeps one global **state version** for everything it persists in the config tree (`user.yaml`, agent yaml, `preferences.json`, model profiles, favorites, git pins) and in the data tree (for example task records). A release that renames or removes a stored key ships a numbered, idempotent migration that runs at startup, so an existing install never breaks and the code never has to read old formats. There are no down migrations: going back means running the previous image on the backup.

## how it works

- **State file**: `<config_dir>/.state-version.json` holds `{"version": N, "applied": [{"id", "at", "app_version"}]}`. A missing file is version 0 (an install older than the migrations). A new install with no users yet is stamped at the latest version without running anything.
- **Startup**: the web and Telegram entry points call `migrate_at_startup()` before any configuration is loaded. If nothing is pending it returns at once. The admin CLI never migrates by itself, except `migrate run`.
- **Lock**: a run holds an exclusive lock on `<config_dir>/.migrate.lock`; a second process waits, then finds nothing pending.
- **Newer-version guard**: if the state on disk is higher than the newest migration this code knows, RECALL refuses to start and says so (the state was written by a newer RECALL: upgrade, or restore a backup).
- **Link guard**: under the lock, before the staging copy, and again before the backup and swap (a dry run too), the runner fails closed on links. Config tree: no link where migrations work (user folders, `agents/` and its files, `user.yaml`, `preferences.json`, including relative aliases of them); the lock, state file, `.backups/`, its folders, their journals and staging leftovers must be real; any other link must be relative, resolve (every intermediate link followed) to a regular file inside the tree, and not point at bookkeeping or a migrated file. Data tree: the user folders, `.tasks/`, its `*.json` files and the agent folders must not be links, checked with the same traversal 0003 uses (entries that are not user ids are skipped by both); nothing below an agent folder is looked at. The config and data folders themselves may be links. Replace the link with a real file or folder.
- **Staging, validate, swap**: the config tree is copied to `.migrating-<timestamp>/` next to it (excluding `.backups/` and the lock); the pending migrations run on that copy; the copy is then validated with the real loaders (the same check as `python -m src.admin agent check`: every user and agent must load). Only if it passes is the previous tree copied to `.backups/pre-v<old>-<timestamp>/` and the staged files swapped in one atomic rename per file (it works when the config dir is a mounted volume). The state version is written last.
- **Data files**: writes under the data dir are held back and applied after the configuration validated and was swapped, each file after a `<file>.bak-mNNNN` copy. Migrations are idempotent, so a run that stops halfway is safe to repeat.
- **Backups and journal**: each real run owns one folder `.backups/pre-v<old>-<timestamp>/` that holds the previous config tree, the original of every data file the run will change (`.migration-journal/data/<relative path>`; no full data tree) and `.migration-journal/journal.json`. The journal has relative paths only, the status, and for every config and data file the run changes a before and an after fingerprint (sha256 and size; `null` before means the file did not exist). It is complete, with the copies, before the first live change, and written atomically with fsync of files and folders where the platform supports it. Under the lock a run never overwrites an existing backup folder. `.migration-journal` is a reserved name (not copied, staged or swapped) and, like everything in `.backups/`, must not contain links.
- **Commit marker**: the journal goes `preparing`, `applying`, `committed`; `committed` is written only after the state file was written and every changed live file and folder was fsynced. Before the first live change the journal also holds the exact fingerprint of the state file the run will write, the exact bytes of the `.bak-mNNNN` copies, and the folders the swap creates. A run that fails before the first live change removes its partial folder and leaves nothing behind.
- **Recovery**: a run left in `preparing` or `applying` (a crash, a failed state write, a failed commit marker) is rolled back automatically by the next real run, under the lock, before the state file is read and before any shortcut. `preparing` never touched a live file, so its folder is just removed. For `applying`, recovery first validates the journal (format, versions that match the known migrations, relative safe paths, no links in the run folder or on live paths) and checks all protected originals and all live files: each must be exactly the original or exactly what the run wrote. Anything else (a file edited since, a missing or corrupt original, an unreadable journal, two unfinished runs) stops recovery with an error and changes nothing. Only then it puts back the files the run changed (a file the run created is removed, byte-exact binary writes, atomic and fsynced), deletes the folders the swap created if empty, restores the state file last (or removes it if it did not exist), and marks the run `rolled_back`. Files nobody in the run touched are left alone. Recovery is idempotent and judged by fingerprints, so an interrupted recovery resumes on the next start. A dry run never recovers and refuses while a run is unfinished. Then the normal migration runs again.
- **Rotation**: the 3 newest `committed` (or pre-journal) backups and, separately, the 3 newest `rolled_back` ones are kept; an unfinished run is never removed, so a loop of failing attempts stays bounded and cannot push the good backups out.
- **Failure**: the original configuration is untouched before the swap; once the swap began, the originals are in the run folder, one clear ERROR names the migration, the file and the backup location, and the process exits non-zero (it refuses to start). **Rollback** is running the previous image; its config is the `.backups` copy if the swap already happened.

## CLI

```
python -m src.admin migrate status                 # version, applied and pending migrations
python -m src.admin migrate run --dry-run          # migrate a temporary copy, validate, report; writes nothing
python -m src.admin migrate run                    # apply the pending migrations
```

All three take `--config-dir` and `--data-dir`, so a migration can be rehearsed on a copy of a real install.

## writing a migration

Add `src/migrations/NNNN_slug.py` with the next number (1, 2, 3... no gaps) defining:

```python
ID = "0004_example"            # equals the module name
DESCRIPTION = "what it does"

def apply(ctx) -> dict:        # returns summary counts
    ...
```

Rules:

- Work on **raw** dicts (`ctx.read_yaml`, `ctx.read_json`), never on the current pydantic models: a migration must keep its meaning when the models change. Freeze any constant it needs inside the module.
- Be **idempotent**: a second run changes nothing and returns zero counts. Only write files that actually change.
- Use `ctx.users()`, `ctx.agent_files(user)`, `ctx.preferences_file(user)`, `ctx.agent_data_dirs()`, and write with `ctx.write_json`, `ctx.write_yaml` or `ctx.write_text`. YAML written by `write_yaml` loses comments; when an agent file may carry hand comments, edit the text instead (see `0002_dream_schedule_enabled`).
- Do not take the services' own locks: migrations run before any service starts.

Existing migrations: `0001` preferences (drop `background_color`/`background_mode`, accent `gold` to `orange`), `0002` agent files (`dream.enabled`), `0003` task records (wake state `held` to `pending`).

## tests that guard it

- `tests/migrations/test_runner.py`: ordering, idempotency, fresh install, newer-version guard, failure leaves the original byte-identical, validation failure aborts the swap, lock, backup rotation, dry run. `test_recovery.py`: recovery of every crash point, resumed recovery, drift, damaged originals and journals, ambiguous runs, links, bounded retention. `test_journal.py`: journal contents, protected originals, injected failures (state write, swap, backup), unfinished runs refuse start and dry run, rotation keeps unfinished and committed correctly.
- `tests/migrations/fixtures/v0_13/`: a fictional tree as 0.13 wrote it, with the legacy keys. `test_upgrade_fixture.py` copies it, runs the migrations, loads everything with the real loaders and checks the legacy keys are gone and the values kept. When a migration changes the shape of a file, add the old shape to the fixture.
- `tests/migrations/schema_snapshot.json`: the JSON schema of the persisted models. If it changes, `test_schema_snapshot.py` fails: add the migration and update the fixture if a key was renamed or removed, then regenerate the snapshot with `uv run python -m tests.migrations.snapshot --update`. Adding an optional key with a default needs a snapshot regeneration only.
