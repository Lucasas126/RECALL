"""Validation of a (staged) config tree with the real loaders, as `python -m src.admin agent check` does."""

from __future__ import annotations

from pathlib import Path

from src.config.agents import AgentStore
from src.config.errors import describe_config_error
from src.config.levels import check_agent_level, effective_agent_level
from src.config.preferences import UserPreferencesStore
from src.migrations.context import MigrationContext


def validate_config(config_dir: Path, data_dir: Path) -> list[str]:
    """Problems found when loading every user, agent and preferences file under `config_dir`; empty means valid."""
    problems: list[str] = []
    ctx = MigrationContext(config_dir, data_dir)
    store = AgentStore(config_dir, data_dir)
    preferences = UserPreferencesStore(config_dir)
    for user_id in ctx.users():
        try:
            user = store.user(user_id)
        except Exception as exc:
            problems.append(f"{user_id}/user.yaml: {describe_config_error(exc)}")
            continue
        try:
            preferences.get(user_id)
        except Exception as exc:
            problems.append(f"{user_id}/preferences.json: {describe_config_error(exc.__cause__ or exc)}")
        for path in ctx.agent_files(user_id):
            try:
                store._read(path)
            except Exception as exc:
                problems.append(f"{user_id}/agents/{path.name}: {describe_config_error(exc)}")
        if any(line.startswith(f"{user_id}/agents/") for line in problems):
            continue
        for agent_id in user.agents:
            try:
                agent = store.load(user_id, agent_id)
                check_agent_level(agent, user, user.max_level)
                effective_agent_level(agent, user)
            except Exception as exc:
                problems.append(f"{user_id}/{agent_id}: {describe_config_error(exc)}")
    return problems
