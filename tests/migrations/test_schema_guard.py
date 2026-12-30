"""The schema guard: regenerating the current snapshot must not be enough to accept an incompatible change.

Three layers: (1) `schema_snapshot.json` is the current schema (see `test_schema_snapshot`); (2) `schema_baseline.json`
is the schema of the last release, changed only by `snapshot --rebaseline <release>` when a release is cut; (3) every
incompatibility between the baseline and the current schema must be listed in `schema_reviews.json` with a reason
and either a migration that handles it (id) plus the fixture file that covers it, or an explicit "exception" reason.
Optional fields with defaults, widened types and relaxed bounds are compatible and need nothing.

Limits: only what the JSON schema shows (see `schema_guard`); a changed default, a validator that rewrites values,
and files not in `snapshot.PERSISTED` are invisible. The reviews file is hand-edited: a reviewer reads it in the diff.
"""

import copy
import json
import re
import unittest
from pathlib import Path

from src.migrations.registry import discover
from tests.migrations import schema_guard, snapshot

FIXTURES = Path(__file__).parent / "fixtures"
TASK_FILE = "<data>/<user>/.tasks/<task id>.json"


def _obj(properties: dict, required: list | None = None, extra=None) -> dict:
    schema = {"type": "object", "properties": properties}
    if required is not None:
        schema["required"] = required
    if extra is not None:
        schema["additionalProperties"] = extra
    return {"f": schema}


def _kinds(old: dict, new: dict) -> list[str]:
    return [f"{path}:{kind}" for _name, path, kind in schema_guard.incompatibilities(old, new)]


STR, INT, BOOL = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}


class CompatibilityRulesTests(unittest.TestCase):
    def test_removed_and_renamed_fields(self):
        old = _obj({"a": STR, "b": INT})
        self.assertEqual(_kinds(old, _obj({"a": STR})), ["b:field removed"])
        self.assertEqual(_kinds(old, _obj({"a": STR, "c": INT})), ["b:field removed"])  # a rename is a removal

    def test_removed_file(self):
        self.assertEqual(schema_guard.incompatibilities(_obj({}), {}), [("f", "", "file schema removed")])

    def test_type_and_enum_narrowing(self):
        self.assertEqual(_kinds(_obj({"a": STR}), _obj({"a": INT})), ["a:type narrowed"])
        self.assertEqual(_kinds(_obj({"a": {"type": ["string", "null"]}}), _obj({"a": STR})), ["a:type narrowed"])
        self.assertEqual(_kinds(_obj({"a": {"enum": ["x", "y"]}}), _obj({"a": {"enum": ["x"]}})), ["a:enum narrowed"])
        self.assertEqual(_kinds(_obj({"a": STR}), _obj({"a": {"enum": ["x"]}})), ["a:enum narrowed"])
        self.assertEqual(_kinds(_obj({"a": {"anyOf": [STR, INT]}}), _obj({"a": {"anyOf": [STR]}})), ["a|1:type narrowed"])

    def test_tightened_constraints(self):
        self.assertEqual(_kinds(_obj({"a": INT}), _obj({"a": {**INT, "minimum": 1}})), ["a:minimum tightened"])
        self.assertEqual(_kinds(_obj({"a": {**INT, "minimum": 1}}), _obj({"a": {**INT, "minimum": 5}})), ["a:minimum tightened"])
        self.assertEqual(_kinds(_obj({"a": {**STR, "maxLength": 9}}), _obj({"a": {**STR, "maxLength": 3}})), ["a:maxLength tightened"])
        self.assertEqual(_kinds(_obj({"a": STR}), _obj({"a": {**STR, "pattern": "^x$"}})), ["a:pattern changed"])

    def test_required_additions_and_strict_extra_keys(self):
        self.assertEqual(_kinds(_obj({"a": STR}), _obj({"a": STR, "b": STR}, required=["b"])), ["b:required added"])
        self.assertEqual(_kinds(_obj({"a": STR}, extra=None), _obj({"a": STR}, extra=False)), [":extra keys no longer accepted"])

    def test_nested_changes_are_found_through_refs(self):
        def schema(inner):
            return {"f": {"type": "object", "properties": {"x": {"$ref": "#/$defs/Inner"}}, "$defs": {"Inner": inner}}}
        old, new = schema({"type": "object", "properties": {"a": STR}}), schema({"type": "object", "properties": {}})
        self.assertEqual(_kinds(old, new), ["x.a:field removed"])
        self.assertEqual(_kinds(schema({"type": "array", "items": STR}), schema({"type": "array", "items": INT})), ["x[]:type narrowed"])

    def test_compatible_changes_pass(self):
        old = _obj({"a": {**INT, "minimum": 5, "default": 1}, "e": {"enum": ["x"]}, "n": INT}, required=["a"])
        new = _obj({
            "a": {**INT, "minimum": 1, "default": 2, "title": "A", "description": "changed text"},
            "e": {"enum": ["x", "y"]}, "n": {"type": "number"},
            "added": {**BOOL, "default": False}, "u": {"anyOf": [STR, {"type": "null"}], "default": None},
        }, required=["a"])
        self.assertEqual(_kinds(old, new), [])
        self.assertEqual(_kinds(_obj({"a": STR}, extra=False), _obj({"a": STR})), [])  # relaxed

    def test_unknown_changed_keyword_is_reported(self):
        self.assertEqual(_kinds(_obj({"a": STR}), _obj({"a": {**STR, "weird": 1}})), ["a:weird changed"])


class BaselineGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline = json.loads(snapshot.BASELINE.read_text(encoding="utf-8"))
        cls.reviews = json.loads(snapshot.REVIEWS.read_text(encoding="utf-8")) if snapshot.REVIEWS.exists() else {"reviews": []}
        cls.current = json.loads(snapshot.render(snapshot.current()))
        cls.migrations = {migration.id for migration in discover()}

    def found(self) -> list[tuple[str, str, str]]:
        return schema_guard.incompatibilities(self.baseline["schemas"], self.current)

    def test_baseline_is_a_release(self):
        self.assertRegex(self.baseline["release"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(set(self.baseline), {"release", "hand_modelled", "schemas"})
        self.assertEqual(self.baseline["hand_modelled"], snapshot.HAND_MODELLED)

    def test_every_incompatibility_is_reviewed(self):
        keys = {(r["file"], r["field"], r["kind"]) for r in self.reviews["reviews"]}
        missing = [item for item in self.found() if item not in keys]
        self.assertEqual(
            missing, [],
            "The persisted schema is no longer compatible with release " + self.baseline["release"] + ". Add a migration "
            "and fixture coverage and list each item in tests/migrations/schema_reviews.json "
            '({"file", "field", "kind", "migration", "fixture"} or {..., "exception": "<why files stay valid>"}). '
            "Regenerating schema_snapshot.json does not make this pass.",
        )

    def test_reviews_are_valid_and_not_stale(self):
        found = set(self.found())
        for review in self.reviews["reviews"]:
            with self.subTest(review=review):
                self.assertIn((review["file"], review["field"], review["kind"]), found, "stale review: remove it")
                if "exception" in review:
                    self.assertGreater(len(review["exception"].strip()), 20, "an exception needs a real reason")
                    self.assertNotIn("migration", review)
                    continue
                self.assertIn(review["migration"], self.migrations)
                fixture = FIXTURES / review["fixture"]
                self.assertTrue(fixture.is_file(), f"fixture {review['fixture']} missing")
                text = fixture.read_text(encoding="utf-8")
                needle = review.get("legacy_value") or review["field"].split(".")[-1].split("|")[0]
                self.assertIn(needle, text, "the fixture does not contain the old value or field the migration must handle")

    def test_the_guard_notices_a_regenerated_incompatible_snapshot(self):
        # simulate "someone removed a field, added no migration and regenerated the snapshot"
        broken = copy.deepcopy(self.current)
        del broken["<user>/preferences.json"]["properties"]["theme"]
        self.assertIn(("<user>/preferences.json", "theme", "field removed"), schema_guard.incompatibilities(self.baseline["schemas"], broken))
        narrowed = copy.deepcopy(self.current)
        narrowed[TASK_FILE]["$defs"]["TaskWake"]["properties"]["state"]["enum"].remove("pending")
        self.assertTrue(any(kind == "enum narrowed" for _f, _p, kind in schema_guard.incompatibilities(self.baseline["schemas"], narrowed)))

    def test_every_persisted_file_is_in_the_baseline(self):
        self.assertEqual(set(self.baseline["schemas"]), set(snapshot.PERSISTED))


class TaskRecordSchemaTests(unittest.TestCase):
    """Task records are plain dicts in the code: the hand-kept model must know every wake state the service writes."""

    def test_wake_states_in_the_code_are_in_the_model(self):
        source = (Path(__file__).parents[2] / "src" / "service" / "tasks.py").read_text(encoding="utf-8")
        written = set(re.findall(r'"wake"[^\n]*?\{"state": "([a-z]+)"', source))
        written |= set(re.findall(r'record\["wake"\] = \{"state": "([a-z]+)"', source))
        written |= set(re.findall(r'_set_wake\([^\n]*?, "([a-z]+)"(?:, ids)?\)', source))
        written |= {"none"} if '"state": "pending" if wake else "none"' in source else set()
        allowed = set(snapshot.TaskWake.model_json_schema()["properties"]["state"]["enum"])
        self.assertTrue({"pending", "none", "consumed", "delivered", "orphaned", "claimed"} <= written, written)
        self.assertEqual(written - allowed, set(), "a wake state the service writes is missing in snapshot.TaskWake")

    def test_held_is_gone_from_the_current_model_and_migrated(self):
        self.assertNotIn("held", snapshot.TaskWake.model_json_schema()["properties"]["state"]["enum"])
        baseline = json.loads(snapshot.BASELINE.read_text(encoding="utf-8"))["schemas"][TASK_FILE]
        self.assertIn("held", baseline["$defs"]["TaskWake"]["properties"]["state"]["enum"])


if __name__ == "__main__":
    unittest.main()
