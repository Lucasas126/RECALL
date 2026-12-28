import ast
import json
import logging
import sys
import unittest
from pathlib import Path

from src.utils import logevents, logjson

GENERIC_ALLOWLIST = Path(__file__).with_name("generic_log_allowlist.txt")
SECRET = "sk-test-CANARY123"
USER_TEXT = "USER-CANARY-TEXT"


def _record(msg, args=(), level=logging.INFO, name="recall.agent", exc_info=None, extra=None):
    record = logging.LogRecord(name, level, __file__, 1, msg, args, exc_info)
    for key, value in (extra or {}).items():
        record.__dict__[key] = value
    return record


def _line(record, run="test"):
    return logjson.JsonFormatter(run).format(record)


class SafeArgsTest(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(
            logjson.safe_args((1, 2.5, True, None, "abc", b"xy", {"a": 1}, [1, 2, 3], ValueError("x"), object())),
            ["<int>", "<float>", "<bool>", "<none>", "<str len=3>", "<bytes len=2>", "<dict n=1>", "<list n=3>",
             "<other>", "<other>"],
        )

    def test_no_value_passes_through(self):
        out = logjson.safe_args((123456789, -42, 3.14159, True, False, float("nan"), SECRET, USER_TEXT))
        self.assertEqual(out, ["<int>", "<int>", "<float>", "<bool>", "<bool>", "<float>", "<str len=%d>" % len(SECRET),
                               "<str len=%d>" % len(USER_TEXT)])
        text = json.dumps(out)
        for needle in ("123456789", "42", "3.14", "true", "NaN", SECRET, USER_TEXT):
            self.assertNotIn(needle, text)

    def test_numeric_telegram_id_is_not_logged(self):
        text = _line(_record("Ignoring unauthorized Telegram user_id=%s", (987654321,)))
        self.assertNotIn("987654321", text)
        self.assertEqual(json.loads(text)["args"], ["<int>"])

    def test_dynamic_type_names_are_not_copied(self):
        class SecretNamedType:
            pass

        SecretNamedType.__name__ = SECRET
        self.assertEqual(logjson.safe_args((SecretNamedType(), ValueError(SECRET))), ["<other>", "<other>"])

    def test_number_of_args_is_bounded(self):
        out = logjson.safe_args(tuple(range(1000)))
        self.assertEqual(len(out), logjson.MAX_ARGS + 1)
        self.assertEqual(out[-1], "<more n=%d>" % (1000 - logjson.MAX_ARGS))

    def test_containers_are_not_iterated_or_copied(self):
        class Boom(list):
            def __iter__(self):
                raise AssertionError("iterated")

            def __len__(self):
                raise AssertionError("len called")

        class BoomBytes(bytes):
            def __len__(self):
                raise AssertionError("len called")

        self.assertEqual(logjson.safe_args((Boom([1, 2]), BoomBytes(b"abc"))), ["<list n=2>", "<bytes len=3>"])

    def test_mapping_args(self):
        self.assertEqual(logjson.safe_args({"k": USER_TEXT}), ["<dict n=1>"])

    def test_no_args(self):
        self.assertIsNone(logjson.safe_args(()))
        self.assertIsNone(logjson.safe_args(None))


class FormatterTest(unittest.TestCase):
    def test_key_order_and_component(self):
        data = json.loads(_line(_record("llm request", (3,), extra={"user_id": "user-a", "tool": "read"}), run="web"))
        self.assertEqual(list(data), ["ts", "level", "run", "component", "event", "args", "user_id", "tool"])
        self.assertEqual(data["component"], "agent")
        self.assertEqual(data["run"], "web")
        self.assertEqual(data["event"], "llm request")
        self.assertRegex(data["ts"], r"^\d{4}-\d\d-\d\dT[\d:.]+[+-]\d\d:\d\d$")

    def test_third_party_component_keeps_name(self):
        data = json.loads(_line(_record("x", name="httpx.client")))
        self.assertEqual(data["component"], "httpx")

    def test_user_id_kept(self):
        data = json.loads(_line(_record("x", extra={"user_id": "user-a"})))
        self.assertEqual(data["user_id"], "user-a")

    def test_unknown_field_dropped_and_counted(self):
        data = json.loads(_line(_record("x", extra={"chat_id": "c1", "agent_id": "a1", "count": 2})))
        self.assertNotIn("chat_id", data)
        self.assertNotIn("agent_id", data)
        self.assertEqual(data["dropped_fields"], 2)
        self.assertEqual(data["count"], 2)

    def test_bad_value_redacted(self):
        data = json.loads(_line(_record("x", extra={"provider": "has space", "model": "a" * 121, "tool": ["x"], "attempt": 1})))
        self.assertEqual(data["provider"], "<redacted>")
        self.assertEqual(data["model"], "<redacted>")
        self.assertEqual(data["tool"], "<redacted>")
        self.assertEqual(data["attempt"], 1)

    def test_message_is_not_interpolated(self):
        text = _line(_record("tool %s(%s)", ("terminal", {"cmd": SECRET})))
        self.assertNotIn(SECRET, text)
        self.assertEqual(json.loads(text)["args"], ["<str len=8>", "<dict n=1>"])

    def test_exception_type_and_frames_only(self):
        try:
            try:
                raise KeyError(SECRET)
            except KeyError as inner:
                raise ValueError(f"bad {USER_TEXT}") from inner
        except ValueError:
            import sys
            text = _line(_record("failed", level=logging.ERROR, exc_info=sys.exc_info()))
        self.assertNotIn(SECRET, text)
        self.assertNotIn(USER_TEXT, text)
        exc = json.loads(text)["exc"]
        self.assertEqual(exc["type"], "ValueError")
        self.assertEqual(exc["chain"], ["KeyError"])
        self.assertTrue(exc["frames"])
        self.assertTrue(exc["frames"][-1].startswith("tests/meta/test_logjson.py:"), exc["frames"])
        self.assertTrue(exc["frames"][-1].endswith(":test_exception_type_and_frames_only"))

    def test_frames_limited(self):
        def deep(n):
            if n:
                return deep(n - 1)
            raise RuntimeError("x")

        try:
            deep(40)
        except RuntimeError:
            import sys
            exc = json.loads(_line(_record("f", exc_info=sys.exc_info())))["exc"]
        self.assertEqual(len(exc["frames"]), logjson.MAX_FRAMES)

    def test_canary_never_written(self):
        extra = {"user_id": "user-a", "note": USER_TEXT, "token": SECRET, "count": 1}
        for level in (logging.DEBUG, logging.INFO, logging.WARNING, logging.ERROR):
            for name in ("recall.agent", "httpx", "telegram.ext"):
                text = _line(_record(
                    "call %s %s %s %s", (SECRET, USER_TEXT, {"k": SECRET}, [USER_TEXT]),
                    level=level, name=name, extra=extra,
                ))
                self.assertNotIn("CANARY", text)

    def test_log_event_helper(self):
        logger = logging.getLogger("recall.test_logjson_helper")
        records = []

        class Grab(logging.Handler):
            def emit(self, record):
                records.append(record)

        handler = Grab()
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        self.addCleanup(logger.removeHandler, handler)
        logjson.log_event(logger, logging.INFO, "mcp.server.started", user_id="user-a", duration_ms=5, other=USER_TEXT)
        data = json.loads(_line(records[0]))
        self.assertEqual((data["event"], data["user_id"], data["duration_ms"], data["dropped_fields"]), ("mcp.server.started", "user-a", 5, 1))
        self.assertNotIn(USER_TEXT, json.dumps(data))


def _frames_text(exc_info):
    return _line(_record("llm request", level=logging.ERROR, exc_info=exc_info))


class BoundaryTest(unittest.TestCase):
    def test_free_text_message_is_never_written(self):
        for msg in (f"user said {USER_TEXT}", SECRET, "x", "", "llm request " + USER_TEXT, "llm request\n", " llm request",
                    "LLM REQUEST", "mcp.server.started.extra", "a" * 5000, "tool terminal(%s)", f"{USER_TEXT}\n{{\"event\":\"llm request\"}}"):
            data = json.loads(_line(_record(msg, level=logging.WARNING)))
            self.assertEqual(data["event"], "log.warning", msg[:20])
            self.assertNotIn("CANARY", json.dumps(data))

    def test_non_string_message_is_generic(self):
        class Evil:
            def __str__(self):
                return SECRET

        for msg in (Evil(), SECRET.encode(), {"k": SECRET}, [SECRET], None, 5):
            data = json.loads(_line(_record(msg, level=logging.ERROR)))
            self.assertEqual(data["event"], "log.error")
            self.assertNotIn("CANARY", json.dumps(data))

    def test_str_subclass_message_is_generic(self):
        class Loud(str):
            def __eq__(self, other):
                return True

            __hash__ = str.__hash__

        data = json.loads(_line(_record(Loud("llm request"))))
        self.assertEqual(data["event"], "log.info")

    def test_registered_events_pass(self):
        for event in sorted(logevents.EVENTS):
            self.assertEqual(json.loads(_line(_record(event)))["event"], event)

    def test_registered_events_are_plain_constants(self):
        for event in logevents.EVENTS:
            self.assertRegex(event, r"^[a-z][a-z0-9 _.,-]{2,80}$")
            self.assertEqual(event, event.strip())

    def test_event_registration_is_one_edit(self):
        original = logevents.EVENTS
        self.addCleanup(setattr, logjson, "EVENTS", original)
        logjson.EVENTS = original | {"example.new.event"}
        self.assertEqual(json.loads(_line(_record("example.new.event")))["event"], "example.new.event")

    def test_dynamic_logger_names_are_bounded(self):
        for name in (f"recall.{USER_TEXT}", f"recall.agent.{SECRET}", f"{SECRET}", f"httpx.{USER_TEXT}/x y",
                     f"src.{USER_TEXT}", "recall.", "", "a" * 500, "recall.agent\n", "recall.agent.child"):
            data = json.loads(_line(_record("x", name=name)))
            self.assertIn(data["component"], {"unknown", "external", "httpx"}, name[:20])
            self.assertNotIn("CANARY", json.dumps(data))

    def test_known_components(self):
        for name in ("recall.agent", "recall.provider-ollama", "recall.mcp"):
            self.assertEqual(json.loads(_line(_record("x", name=name)))["component"], name[len("recall."):])
        self.assertEqual(json.loads(_line(_record("x", name="root")))["component"], "root")
        self.assertEqual(json.loads(_line(_record("x", name="src.utils.logjson")))["component"], "src.utils.logjson")
        self.assertEqual(json.loads(_line(_record("x", name="src.utils.nothere_" + "a" * 10)))["component"], "external")

    def test_non_string_logger_name(self):
        record = _record("x")
        record.name = SECRET.encode()
        self.assertEqual(json.loads(_line(record))["component"], "unknown")

    def test_extras_are_strict(self):
        good = {"user_id": "user-a", "provider": "ollama", "model": "vendor/name:tag", "tool": "read", "count": 3,
                "duration_ms": 1.5, "status_code": 503, "error_type": "ConnectError", "error_code": 2,
                "version": "0.12.1", "incident_id": "inc_1"}
        data = json.loads(_line(_record("llm request", extra=good)))
        for key, value in good.items():
            self.assertEqual(data[key], value, key)
        bad = {
            "user_id": [f"a/{USER_TEXT}", "user a", "a" * 65, "../x", "", 7, b"user-a"],
            "provider": [USER_TEXT, "unknown_vendor", "https://x"],
            "model": ["/etc/passwd", "../x", "a b", "C:\\x", "x" * 100, "https://x.example/m"],
            "tool": ["a b", "x" * 80, "/bin/sh"],
            "error_type": [f"Error: {USER_TEXT}", "a b", "x" * 100, "1Bad"],
            "error_code": ["a b", "x" * 50, [1], "/p"],
            "status_code": [99, 600, True, 1.5, "200"],
            "count": [-1, float("nan"), float("inf"), 10**30, True, "3"],
            "duration_ms": [float("nan"), float("-inf"), 10**30],
            "version": ["1 2", "x" * 50],
        }
        for key, values in bad.items():
            for value in values:
                data = json.loads(_line(_record("llm request", extra={key: value})))
                self.assertEqual(data[key], "<redacted>", (key, str(value)[:20]))

    def test_mcp_tool_name_is_collapsed(self):
        data = json.loads(_line(_record("llm request", extra={"tool": "mcp__private_server__do_thing"})))
        self.assertEqual(data["tool"], "mcp_tool")

    def test_identity_fields_other_than_user_id_are_dropped(self):
        extra = {"agent_id": "a1", "agent": "a1", "chat_id": "c1", "server_id": "s1", "server": "s1", "session": "x",
                 "path": "/tmp/x", "url": "https://x.example", "user_id": "user-a"}
        data = json.loads(_line(_record("llm request", extra=extra)))
        self.assertEqual(data["dropped_fields"], 8)
        self.assertEqual(data["user_id"], "user-a")
        for key in ("agent_id", "agent", "chat_id", "server_id", "server", "session", "path", "url"):
            self.assertNotIn(key, data)

    def test_spoofed_extras_cannot_override_core_keys(self):
        extra = {"event": "llm request", "component": "mcp", "level": "DEBUG", "ts": "x", "run": "y", "args": ["z"],
                 "exc": {"type": "Fake"}, "dropped_fields": 0, "message": SECRET, "asctime": SECRET}
        record = _record("free text", extra=extra)
        data = json.loads(_line(record, run="web"))
        self.assertEqual((data["level"], data["run"], data["component"], data["event"]), ("INFO", "web", "agent", "log.info"))
        self.assertNotIn("exc", data)
        self.assertNotIn("CANARY", json.dumps(data))

    def test_nonfinite_numbers_make_valid_json(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            text = _line(_record("llm request", (value,), extra={"count": value, "duration_ms": value}))
            self.assertNotIn("NaN", text)
            self.assertNotIn("Infinity", text)
            json.loads(text, parse_constant=lambda c: self.fail(c))

    def test_number_subclass_values_are_plain(self):
        class Sneaky(int):
            def __repr__(self):
                return SECRET

        data = json.loads(_line(_record("llm request", (Sneaky(3),), extra={"count": Sneaky(4)})))
        self.assertEqual((data["count"], data["args"]), (4, ["<int>"]))

    def test_hostile_str_subclass_in_extra(self):
        class Sneaky(str):
            def __str__(self):
                return SECRET

            def __len__(self):
                return 1

        data = json.loads(_line(_record("llm request", extra={"user_id": Sneaky("user-a")})))
        self.assertEqual(data["user_id"], "user-a")

    def test_exception_text_and_locals_never_written(self):
        def boom(secret_local):
            raise OSError(2, f"No such file {SECRET}", f"/home/user/{USER_TEXT}")

        try:
            boom(SECRET)
        except OSError:
            text = _frames_text(sys.exc_info())
        self.assertNotIn("CANARY", text)
        self.assertNotIn("/home/", text)
        exc = json.loads(text)["exc"]
        self.assertEqual(exc["type"], "FileNotFoundError")

    def test_exception_with_hostile_str_and_type_name(self):
        class Hostile(Exception):
            def __str__(self):
                raise RuntimeError(SECRET)

        Hostile.__name__ = f"Bad {USER_TEXT}"
        try:
            raise Hostile(SECRET)
        except Hostile:
            data = json.loads(_frames_text(sys.exc_info()))
        self.assertEqual(data["exc"]["type"], "object")
        self.assertNotIn("CANARY", json.dumps(data))

    def test_frame_paths_and_names_are_bounded(self):
        namespace: dict = {}
        code = compile("def f():\n    raise ValueError('x')\n", f"/home/user-x/{USER_TEXT}/private dir/m.py", "exec")
        exec(code, namespace)
        try:
            namespace["f"]()
        except ValueError:
            data = json.loads(_frames_text(sys.exc_info()))
        text = json.dumps(data)
        self.assertNotIn("CANARY", text)
        self.assertNotIn("/home", text)
        self.assertIn("<external>:2:f", data["exc"]["frames"][-1])
        self.assertTrue(data["exc"]["frames"][0].startswith("tests/meta/test_logjson.py:"))

    def test_hostile_exc_info_does_not_crash(self):
        for exc_info in (True, (1, 2), (ValueError, "x", None), (None, None, None), object()):
            line = _line(_record("llm request", exc_info=exc_info))
            self.assertEqual(json.loads(line)["event"], "llm request")

    def test_args_hostile_objects_not_rendered(self):
        class Loud:
            def __repr__(self):
                return SECRET

            def __str__(self):
                return SECRET

        class Fails(dict):
            def __len__(self):
                raise RuntimeError(SECRET)

        text = _line(_record("llm request", (Loud(), Fails(), [Loud()], {SECRET: Loud()})))
        self.assertNotIn("CANARY", text)

    def test_formatter_failure_returns_fixed_record(self):
        record = _record("llm request")
        record.levelno = SECRET
        record.created = SECRET
        text = _line(record)
        self.assertNotIn("CANARY", text)
        data = json.loads(text)
        self.assertEqual((data["event"], data["component"]), ("log.format_failed", "logging"))

    def test_bad_run_name(self):
        data = json.loads(_line(_record("x"), run=f"web {USER_TEXT}"))
        self.assertEqual(data["run"], "unknown")

    def test_level_names_are_fixed(self):
        record = _record("x", level=logging.INFO)
        record.levelname = SECRET
        self.assertEqual(json.loads(_line(record))["level"], "INFO")
        self.assertEqual(json.loads(_line(_record("x", level=35)))["level"], "WARNING")
        self.assertEqual(json.loads(_line(_record("x", level=5)))["level"], "DEBUG")

    def test_third_party_logging_canary(self):
        for name in ("httpx", "urllib3.connectionpool", "telegram.ext.Application", "uvicorn.error", "weird.lib"):
            for level in (logging.DEBUG, logging.INFO, logging.WARNING, logging.ERROR, logging.CRITICAL):
                text = _line(_record(f"Request to https://x.example/bot{SECRET}", (SECRET,), level=level, name=name))
                self.assertNotIn("CANARY", text)
                self.assertNotIn("https", text)

    def test_every_source_event_is_registered(self):
        root = Path(logjson.__file__).resolve().parents[1]
        found = set()
        for path in root.rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", None)) in {"log_event", "log_llm"} and len(node.args) > 2:
                    arg = node.args[2]
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        found.add(arg.value)
        self.assertTrue(found)
        self.assertEqual(found - logevents.EVENTS, set(), "register these fixed events in src/utils/logevents.py")

    def test_whole_src_logs_only_registered_events(self):
        """Every logger call in src/ passes a registered fixed event literal, unless listed in the generic allowlist."""
        root = Path(logjson.__file__).resolve().parents[1]
        allowed = {line.split("#")[0].strip() for line in GENERIC_ALLOWLIST.read_text(encoding="utf-8").splitlines()}
        allowed.discard("")
        levels = {"debug", "info", "warning", "error", "exception", "critical"}
        names = {"logger", "log", "_logger", "_log", "LOGGER"}
        bad, used = [], set()
        for path in sorted(root.rglob("*.py")):
            rel = path.relative_to(root.parent).as_posix()
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in levels):
                    continue
                owner = node.func.value
                is_logger = (
                    (isinstance(owner, ast.Name) and (owner.id in names or owner.id == "logging"))
                    or (isinstance(owner, ast.Call) and getattr(owner.func, "attr", getattr(owner.func, "id", "")) in {"getLogger", "get_logger"})
                )
                if not is_logger:
                    continue
                arg = node.args[0] if node.args else None
                if isinstance(arg, ast.Constant) and arg.value in logevents.EVENTS:
                    continue
                if rel in allowed:
                    used.add(rel)
                    continue
                bad.append(f"{rel}:{node.lineno}")
        self.assertEqual(bad, [], "log a registered fixed event with log_event (src/utils/logevents.py) or list the file in " + GENERIC_ALLOWLIST.name)
        self.assertEqual(allowed - used, set(), "stale entries in " + GENERIC_ALLOWLIST.name)

    def test_numeric_fields_on_integrated_values(self):
        cases = {"attempt": [0, 1, 3], "count": [0, 5], "duration_ms": [0, 12, 3.5], "size_bytes": [0, 100]}
        for key, values in cases.items():
            for value in values:
                data = json.loads(_line(_record("terminal.review.approve", extra={key: value})))
                self.assertEqual(data[key], value)
        for value in (None,):
            self.assertIsNone(json.loads(_line(_record("terminal.review.approve", extra={"attempt": value})))["attempt"])
        for value in (-1, True, float("nan"), "2", 10**20):
            self.assertEqual(json.loads(_line(_record("terminal.review.approve", extra={"attempt": value})))["attempt"], "<redacted>")

    def test_error_type_shapes(self):
        for good in ("OSError", "YAMLError", "ConnectError", "McpError"):
            self.assertEqual(logjson.safe_field("error_type", good), good)
        for bad in (f"Error: {USER_TEXT}", "a b", "", "os.error/x", "x" * 81, 5, ["OSError"]):
            self.assertEqual(logjson.safe_field("error_type", bad), "<redacted>")

    def test_every_source_component_is_registered(self):
        root = Path(logjson.__file__).resolve().parents[1]
        found = set()
        for path in root.rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "get_logger" and node.args:
                    arg = node.args[0]
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        found.add(arg.value)
        self.assertEqual(found - logevents.COMPONENTS, set(), "register these components in src/utils/logevents.py")


class HandleErrorTest(unittest.TestCase):
    def test_handler_failure_reports_type_only(self):
        import io
        from contextlib import redirect_stderr
        from src.utils import logger as app_logger

        import tempfile
        from pathlib import Path as P
        with tempfile.TemporaryDirectory() as tmp:
            handler = app_logger._RunFileHandler(P(tmp), "test", 1000, 1, 1000)
            err = io.StringIO()
            with redirect_stderr(err):
                handler.handleError(_record(f"msg {SECRET}", (USER_TEXT,)))
                try:
                    raise OSError(SECRET)
                except OSError:
                    handler.handleError(_record(f"msg {SECRET}", (USER_TEXT,)))
            handler.close()
        self.assertNotIn("CANARY", err.getvalue())
        self.assertIn("logging error: OSError", err.getvalue())


if __name__ == "__main__":
    unittest.main()
