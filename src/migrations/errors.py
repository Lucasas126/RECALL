"""Errors of the state migration system."""

from __future__ import annotations


class MigrationError(RuntimeError):
    """A migration run failed or must not start; the message says what happened and where the backups are."""
