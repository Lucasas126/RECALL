"""Validation of a (staged) config tree with the real loaders: the same check as `python -m src.admin agent check`."""

from __future__ import annotations

from pathlib import Path

from src.config.errors import describe_config_error
from src.config.preferences import UserPreferencesStore
from src.migrations.context import MigrationContext


def validate_config(config_dir: Path, data_dir: Path) -> list[str]:
    """Errors found when loading every user, agent and preferences file under `config_dir`; empty means valid.

    Warnings of the admin check (unset key variables, unusable terminal backends...) are not problems here."""
    from src.admin.agents import check_user  # imported here: the admin package imports the migrations package

    problems: list[str] = []
    preferences = UserPreferencesStore(config_dir)
    for user_id in MigrationContext(config_dir, data_dir).users():
        errors, _warnings, _count = check_user(user_id, config_dir=config_dir, data_dir=data_dir)
        problems += errors
        try:
            preferences.get(user_id)
        except Exception as exc:
            problems.append(f"{user_id}/preferences.json: {describe_config_error(exc.__cause__ or exc)}")
    return problems
