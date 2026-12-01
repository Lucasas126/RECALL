# Tests layout

Tests are grouped by domain. A file goes in the folder of the code it exercises; when a test
crosses domains (for example a web API test for approvals), the domain folder wins over `web/`.

| Folder | What it covers |
|---|---|
| `agent/` | agent loop, associative memory, compaction, prompt cache, tool hops, memory tools, timeline |
| `agent/dream/` | dream sessions: scheduler, limits, workers, compaction, API |
| `approvals/` | approval rules, approval memory, explanations |
| `permissions/` | levels, ceiling, permission UI and CLI, permission tool escalation, secrets |
| `terminal/` | terminal tools, backends, processes, protected paths, hardening, file sending to backends |
| `tasks/` | subagents, async tasks, steering, task panel and Telegram cards |
| `providers/` | provider routing, catalog, MCP, cancellation, Telegram transport |
| `providers/claude/` | Claude subscription provider |
| `chat/` | chat service: titles, windows, model picker, edit, summaries, disposable chats |
| `config/` | agent config, settings, preferences, defaults, user models, localization |
| `admin/` | admin CLI: users and agents |
| `avatars/` | avatar images, paths and API |
| `automations/` | automation tools, service and web |
| `telegram_bot/` | Telegram bot behavior (not `telegram/`: that name would shadow the library) |
| `web/` | web app API and static assets (theme, icons, media) |
| `web/js/` | all Node tests (`*.cjs`) plus `test_node_suite.py`, which runs them in the Python suite |
| `knowledge/` | recall docs, index, chunking, search paging, session search |
| `tools/` | tool implementations: pdf, view_image, identity, agents tool, notify, web search filters |
| `meta/` | cross-cutting: version, entrypoint environment |
| `support/` | shared helpers and fakes (`auth_helpers`, `admin_helpers`, `terminal_helpers`...) |

## Running the suite

| What | Command |
|---|---|
| Everything (standard) | `uv run pytest` |
| Everything, stdlib only | `uv run python -m unittest discover -s tests` |
| One module | `uv run python -m unittest tests.config.test_localization` |
| One folder | `uv run python -m unittest discover -s tests/terminal -t .` |
| Node tests alone | `node --test tests/web/js/*.cjs` |

`uv run pytest` runs the same `unittest` tests on two worker processes (about 2.5 minutes instead of 4);
install the runner once with `uv sync` (it is a dev dependency group). `RECALL_SESSION_SECRET` does not need to be
set: `tests/__init__.py` and `conftest.py` give it a test value when it is missing.

### One full run at a time

A full run uses both CPUs and about 1 GB of memory. On a machine shared by several people or agents,
several at once slow everything down and can run it out of memory, so a **full run takes a lock and
queues behind any other full run**. This is automatic, nobody has to remember a script:

- `uv run pytest` with no path (or the `tests` folder) and `python -m unittest discover -s tests`
  with the default pattern take the lock before the first test. A second one prints
  `[tests] another full test run is in progress ...; waiting` and starts when the first ends.
- Runs of one module, one folder, a `-k` or `-p` slice never wait.
- The lock is an operating-system file lock (`/tmp/recall-tests.lock`): it is released when the process ends,
  even if it is killed, so it cannot stay stuck. The file holds the command of the run that has it.
- pytest never uses more than two workers, whatever `-n` says.
- Skipped on CI (the `CI` variable is set) and on Windows. Skip it by hand with `RECALL_TESTS_NO_LOCK=1`;
  use another lock file with `RECALL_TESTS_LOCK=<path>`.
- The lock only covers memory and CPU contention between test runs; it does not protect other programs on the
  machine. Run long suites with `nice -n 10` when production shares the box.

Every folder is a package (`__init__.py`). Import helpers and other test modules by package path,
for example `from tests.support.auth_helpers import login`.
