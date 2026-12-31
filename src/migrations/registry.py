"""The ordered list of migrations: one module `NNNN_slug.py` per migration in this package."""

from __future__ import annotations

import importlib
import pkgutil
import re
from dataclasses import dataclass
from types import ModuleType
from typing import Callable

from src.migrations.errors import MigrationError

_MODULE_RE = re.compile(r"^(\d{4})_[a-z0-9_]+$")


@dataclass(frozen=True)
class Migration:
    number: int
    id: str
    description: str
    apply: Callable  # (MigrationContext) -> dict of summary counts


def check_sequence(migrations: list[Migration]) -> list[Migration]:
    """The migrations sorted by number; numbers must be 1, 2, 3... with no gap or repeat."""
    ordered = sorted(migrations, key=lambda item: item.number)
    for expected, item in enumerate(ordered, start=1):
        if item.number != expected:
            raise MigrationError(f"Migration numbers must run 1, 2, 3... without gaps; found {item.id} at position {expected}.")
    return ordered


def discover(package: ModuleType | None = None) -> list[Migration]:
    """Load the migration modules of `package` (default: `src.migrations`), in order."""
    package = package or importlib.import_module("src.migrations")
    found: list[Migration] = []
    for info in pkgutil.iter_modules(package.__path__):
        match = _MODULE_RE.match(info.name)
        if not match:
            continue
        module = importlib.import_module(f"{package.__name__}.{info.name}")
        if getattr(module, "ID", None) != info.name:
            raise MigrationError(f"Migration module {info.name} must define ID = {info.name!r}.")
        found.append(Migration(int(match.group(1)), module.ID, module.DESCRIPTION, module.apply))
    return check_sequence(found)
