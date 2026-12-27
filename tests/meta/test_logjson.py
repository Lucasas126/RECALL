import json
import logging
import unittest

from src.utils import logjson

SECRET = "sk-test-CANARY123"
USER_TEXT = "USER-CANARY-TEXT"


def _record(msg, args=(), level=logging.INFO, name="recall.test", exc_info=None, extra=None):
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
            [1, 2.5, True, None, "<str len=3>", "<bytes len=2>", "<dict n=1>", "<list n=3>", "<ValueError>", "<object>"],
        )

    def test_mapping_args(self):
        self.assertEqual(logjson.safe_args({"k": USER_TEXT}), ["<dict n=1>"])

    def test_no_args(self):
        self.assertIsNone(logjson.safe_args(()))
        self.assertIsNone(logjson.safe_args(None))


class FormatterTest(unittest.TestCase):
    def test_key_order_and_component(self):
        data = json.loads(_line(_record("hello %s", (3,), extra={"user_id": "user-a", "tool": "read"}), run="web"))
        self.assertEqual(list(data), ["ts", "level", "run", "component", "event", "args", "user_id", "tool"])
        self.assertEqual(data["component"], "test")
        self.assertEqual(data["run"], "web")
        self.assertEqual(data["event"], "hello %s")
        self.assertRegex(data["ts"], r"^\d{4}-\d\d-\d\dT[\d:.]+[+-]\d\d:\d\d$")

    def test_third_party_component_keeps_name(self):
        data = json.loads(_line(_record("x", name="httpx")))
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
        logjson.log_event(logger, logging.INFO, "event_done", user_id="user-a", duration_ms=5, other=USER_TEXT)
        data = json.loads(_line(records[0]))
        self.assertEqual((data["event"], data["user_id"], data["duration_ms"], data["dropped_fields"]), ("event_done", "user-a", 5, 1))
        self.assertNotIn(USER_TEXT, json.dumps(data))


if __name__ == "__main__":
    unittest.main()
