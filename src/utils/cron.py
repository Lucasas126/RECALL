"""Five-field cron expressions, shared by automations and the dream schedule."""

from __future__ import annotations

from croniter import croniter


def normalize_cron(expression: object) -> str | None:
    """The expression with single spaces if it is a valid five-field cron expression, else None."""
    text = " ".join(str(expression or "").split())
    if len(text.split()) != 5 or not croniter.is_valid(text):
        return None
    return text
