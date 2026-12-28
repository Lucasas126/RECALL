"""Capture `recall.*` records as the JSON the process log would hold, to assert on fixed events and absent content."""
from __future__ import annotations

import io
import json
import logging

from src.utils.logjson import JsonFormatter


class JsonCapture:
    """Context manager: every record under `recall` (and the module loggers named in `extra_loggers`) at DEBUG."""

    def __init__(self, *extra_loggers: str) -> None:
        self.names = ("recall", *extra_loggers)

    def __enter__(self) -> "JsonCapture":
        self.stream = io.StringIO()
        self.handler = logging.StreamHandler(self.stream)
        self.handler.setFormatter(JsonFormatter("test-run"))
        self.saved = []
        for name in self.names:
            logger = logging.getLogger(name)
            self.saved.append((logger, logger.level))
            logger.addHandler(self.handler)
            logger.setLevel(logging.DEBUG)
        return self

    def __exit__(self, *exc) -> None:
        for logger, level in self.saved:
            logger.removeHandler(self.handler)
            logger.setLevel(level)

    @property
    def text(self) -> str:
        return self.stream.getvalue()

    def records(self, component: str | None = None) -> list[dict]:
        found = [json.loads(line) for line in self.text.splitlines() if line]
        return [r for r in found if component is None or r["component"] == component]

    def events(self, component: str | None = None) -> list[str]:
        return [r["event"] for r in self.records(component)]

    def assert_fixed(self, test, component: str, canaries: tuple[str, ...]) -> list[dict]:
        """Every record of `component` is a literal event without args or dropped fields; no canary anywhere."""
        for canary in canaries:
            test.assertNotIn(canary, self.text)
        records = self.records(component)
        test.assertTrue(records, f"no {component} record captured")
        for record in records:
            test.assertNotIn("args", record)
            test.assertNotIn("dropped_fields", record)
            test.assertRegex(record["event"], r"^[a-z_]+(\.[a-z_]+)+$")
        return records
