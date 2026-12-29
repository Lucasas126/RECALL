"""Profile the sidebar list (`GET /api/chats`) on a synthetic, production-sized tree.

    uv run python scripts/profile_chat_list.py [--repeat 15] [--cprofile]

Builds a throw-away config and data folder (5 agents, hundreds of chats, about 1,000 process records and 400 task
records, a few of them running), points the service at it and times `list_all_chats_page` plus the dream digest the
route adds, cold (every in-memory cache dropped) and warm, with a per-component breakdown. Nothing outside the
temporary folder is read or written.
"""

from __future__ import annotations

import argparse
import cProfile
import json
import os
import pstats
import statistics
import tempfile
import sys
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

USER = "user-a"
AGENTS = {"atlas": 361, "nova": 265, "sage": 38, "iris": 9, "echo": 4}  # chats per agent
PROCESSES = 1013
TASKS = 407
RUNNING_PROCESSES = 6
RUNNING_TASKS = 4

CONFIG_TARGETS = (
    "src.config.loader.CONFIG_DIR", "src.service.chat.CONFIG_DIR", "src.config.settings.CONFIG_DIR",
)
DATA_TARGETS = (
    "src.config.loader.DATA_DIR", "src.service.chat.DATA_DIR", "src.core.sources.registry.DATA_DIR",
)


def build(root: Path) -> tuple[Path, Path, list]:
    """Write the fixture; returns the config dir, the data dir and the run locks to keep held."""
    from src.utils.files import NonBlockingFileLock

    config, data = root / "config", root / "data"
    (config / USER / "agents").mkdir(parents=True)
    (config / USER / "user.yaml").write_text(
        f"id: {USER}\nname: User A\nmax_level: admin\nprovider: {{name: ollama}}\nagents: [{', '.join(AGENTS)}]\n", encoding="utf-8",
    )
    for agent in AGENTS:
        (config / USER / "agents" / f"{agent}.yaml").write_text(f"id: {agent}\nname: {agent.title()}\n", encoding="utf-8")
    chats: dict[str, list[str]] = {}
    for agent, count in AGENTS.items():
        folder = data / USER / agent / "conversations"
        folder.mkdir(parents=True)
        ids = []
        for index in range(count):
            chat_id = f"20260101-{index // 3600:02d}{index // 60 % 60:02d}{index % 60:02d}-{index:06x}"
            lines = [{"role": "user", "content": f"question {index}", "ts": "2026-01-01T10:00:00+00:00"},
                     {"role": "assistant", "content": f"answer {index} " + "x" * 6000, "ts": "2026-01-01T10:00:05+00:00"}]
            (folder / f"{chat_id}.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
            if index % 40 == 0:
                (folder / f"{chat_id}.unread.json").write_text('{"since": "2026-01-01T10:00:05+00:00"}\n', encoding="utf-8")
            ids.append(chat_id)
        chats[agent] = ids
    names = list(AGENTS)
    processes = data / USER / ".processes"
    processes.mkdir(parents=True)
    for index in range(PROCESSES):
        agent = names[index % len(names)]
        running = index < RUNNING_PROCESSES
        record = {
            "id": f"p{index:08x}", "user": USER, "agent": agent, "chat_id": chats[agent][index % len(chats[agent])],
            "backend": "local", "command": "sleep 1", "cwd": "", "started": 1_700_000_000 + index,
            "state": "running" if running else "exited", "exit_code": None if running else 0, "ended": None if running else 1_700_000_100 + index,
            "pid": 1, "notify": True, "kind": "local", "max_lifetime": 3600.0,
        }
        (processes / f"{record['id']}.json").write_text(json.dumps(record), encoding="utf-8")
        (processes / f"{record['id']}.log").write_text("output\n", encoding="utf-8")
    tasks = data / USER / ".tasks"
    tasks.mkdir(parents=True)
    locks = []
    for index in range(TASKS):
        agent = names[index % len(names)]
        running = index < RUNNING_TASKS
        record = {
            "id": f"{index:012x}", "user_id": USER, "parent": {"agent_id": agent, "chat_id": chats[agent][index % len(chats[agent])]},
            "depth": 1, "status": "running" if running else "done", "reason": None,
            "created_at": f"2026-01-01T09:{index // 60 % 60:02d}:{index % 60:02d}+00:00", "ended_at": None,
            "wake": {"state": "delivered"},
        }
        (tasks / f"{record['id']}.json").write_text(json.dumps(record), encoding="utf-8")
        if running:  # an executor holds the run lock, so the dead-task sweep leaves the task alone
            lock = NonBlockingFileLock(tasks / f"{record['id']}.run.lock")
            assert lock.acquire()
            locks.append(lock)
    return config, data, locks


def drop_caches(service) -> None:
    """Forget every in-memory cache the list reads through, as after a restart."""
    from src.agent.toolsets.processes import process_registry
    from src.core.sources import conversations

    registry = process_registry(service_data_dir())
    with registry._list_cache_lock:
        registry._list_cache.clear()
    store = service._tasks.store
    with store._cache_guard:
        store._cache.clear()
    conversations._FACTS.clear()


def service_data_dir() -> Path:
    from src.service import chat

    return chat.DATA_DIR


def timed(fn, *args, **kwargs):
    start = time.perf_counter()
    result = fn(*args, **kwargs)
    return (time.perf_counter() - start) * 1000, result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repeat", type=int, default=15, help="warm repetitions")
    parser.add_argument("--cprofile", action="store_true", help="also print the top functions of one warm call")
    parser.add_argument("--limit", type=int, default=25, help="page size the sidebar asks for")
    args = parser.parse_args()

    os.environ.setdefault("RECALL_SESSION_SECRET", "profile")
    with tempfile.TemporaryDirectory() as directory:
        from src.agent.toolsets.processes import process_registry
        from src.service.chat import ChatService
        from src.web.app import _dreams_revision

        config, data, locks = build(Path(directory))
        patches = [patch(t, config) for t in CONFIG_TARGETS] + [patch(t, data) for t in DATA_TARGETS]
        for item in patches:
            item.start()
        try:
            service = ChatService(agent_factory=lambda *a, **k: None)
            registry = process_registry(data)

            def route():
                chats, total = service.list_all_chats_page(USER, None, False, args.limit, None)
                digest = _dreams_revision(service.running_dreams(USER, count_pending=False))
                return chats, total, digest

            parts = {
                "process_registry.list": lambda: registry.list(USER),
                "tasks.parent_activity (per agent)": lambda: [service._tasks.parent_activity(USER, a) for a in AGENTS],
                "approvals.pending_counts (per agent)": lambda: [service._approvals.pending_counts(USER, a) for a in AGENTS],
                "conversations.listing (all agents)": lambda: [service._conversations(USER, a).listing() for a in AGENTS],
                "list_all_chats_page": lambda: service.list_all_chats_page(USER, None, False, args.limit, None),
                "running_dreams (digest header)": lambda: service.running_dreams(USER, count_pending=False),
                "whole route": route,
            }
            rows = []
            for name, fn in parts.items():
                drop_caches(service)
                cold, _ = timed(fn)
                warm = [timed(fn)[0] for _ in range(args.repeat)]
                rows.append((name, cold, statistics.median(warm), max(warm)))
            chats, total, _ = route()
            print(f"fixture: {len(AGENTS)} agents, chats {list(AGENTS.values())}, {PROCESSES} process records, {TASKS} task records")
            print(f"route returns {len(chats)} chats of {total} (limit {args.limit})\n")
            print(f"{'component':42} {'cold ms':>9} {'warm p50':>9} {'warm max':>9}")
            for name, cold, p50, worst in rows:
                print(f"{name:42} {cold:9.1f} {p50:9.1f} {worst:9.1f}")
            if args.cprofile:
                profiler = cProfile.Profile()
                profiler.enable()
                route()
                profiler.disable()
                print("\nwarm call, top 15 by cumulative time:")
                pstats.Stats(profiler).sort_stats("cumulative").print_stats(15)
        finally:
            for item in reversed(patches):
                item.stop()
            for lock in locks:
                lock.release()


if __name__ == "__main__":
    main()
