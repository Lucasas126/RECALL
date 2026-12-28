import logging
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from src.terminal import resolve
from src.utils.i18n import InputError
from src.utils.logjson import JsonFormatter
import io
import json

CANARY = "CANARY-BACKEND-TEXT"


class ResolveLogTest(unittest.TestCase):
    def test_disabled_backend_logs_fixed_event_without_names_or_error_text(self):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(JsonFormatter("test"))
        root = logging.getLogger()
        root.addHandler(handler)
        self.addCleanup(root.removeHandler, handler)
        old = root.level
        root.setLevel(logging.INFO)
        self.addCleanup(root.setLevel, old)
        user = SimpleNamespace(id="user-a")
        terminal = SimpleNamespace(backends=["bad-one", "good"])

        def fake(_user, name, allow_local=False):
            if name == "bad-one":
                raise InputError(f"backend {CANARY} unreachable")
            return name

        with patch.object(resolve, "resolve_backend", fake):
            result = resolve.resolve_backends(user, terminal, agent_id="example_agent", allow_local=False)
        self.assertEqual(list(result), ["good"])
        text = stream.getvalue()
        for secret in (CANARY, "bad-one", "example_agent"):
            self.assertNotIn(secret, text)
        data = json.loads(text.splitlines()[0])
        self.assertEqual((data["event"], data["user_id"], data["error_type"], data["level"]),
                         ("terminal.backend.disabled", "user-a", "InputError", "WARNING"))


if __name__ == "__main__":
    unittest.main()
