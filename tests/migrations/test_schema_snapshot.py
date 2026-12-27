import json
import unittest

from tests.migrations import snapshot


class SchemaSnapshotTests(unittest.TestCase):
    def test_persisted_schema_is_unchanged(self):
        expected = json.loads(snapshot.SNAPSHOT.read_text(encoding="utf-8"))
        actual = json.loads(snapshot.render(snapshot.current()))
        if actual == expected:
            return
        changed = sorted(name for name in set(expected) | set(actual) if expected.get(name) != actual.get(name))
        self.fail(
            "The persisted schema changed (files: " + ", ".join(changed) + "). If a key was renamed or removed, add a "
            "migration in src/migrations/ and update the fixture in tests/migrations/fixtures/. Adding an optional "
            "key with a default needs no migration. Then regenerate the snapshot with: " + snapshot.COMMAND
        )

    def test_snapshot_is_deterministic(self):
        self.assertEqual(snapshot.render(snapshot.current()), snapshot.render(snapshot.current()))


if __name__ == "__main__":
    unittest.main()
