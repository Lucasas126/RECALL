import copy
import json
import unittest

from src.observability.charts import empty_chart, format_number, make_chart, validate_chart


def good() -> dict:
    return make_chart(
        "tokens", "Tokens", "line", "time", "tokens",
        [{"key": "a", "label": "A", "points": [["2026-01-01T00:00:00", 10], ["2026-01-02T00:00:00", None]]}],
        markers=[{"at": "2026-01-02T00:00:00", "label": "v1", "kind": "release"}], bucket="day",
    )


class ChartContractTests(unittest.TestCase):
    def test_valid_spec_is_json_serialisable(self):
        self.assertEqual(json.loads(json.dumps(good()))["id"], "tokens")

    def test_empty_chart_needs_reason(self):
        self.assertEqual(empty_chart("x", "X", "no data recorded yet")["empty_reason"], "no data recorded yet")
        spec = empty_chart("x", "X", "r")
        spec["empty_reason"] = None
        with self.assertRaises(ValueError):
            validate_chart(spec)

    def test_rejects_bad_shapes(self):
        cases = {
            "kind": lambda s: s.update(kind="pie"),
            "x type": lambda s: s["x"].update(type="log"),
            "unit": lambda s: s["y"].update(unit="kg"),
            "stack": lambda s: s["y"].update(stack="wide"),
            "bucket": lambda s: s.update(bucket="year"),
            "text y": lambda s: s["series"][0]["points"].__setitem__(0, ["2026-01-01T00:00:00", "7"]),
            "zero-length point": lambda s: s["series"][0]["points"].__setitem__(0, ["2026-01-01T00:00:00"]),
            "bad date": lambda s: s["series"][0]["points"].__setitem__(0, ["yesterday", 1]),
            "nan": lambda s: s["series"][0]["points"].__setitem__(0, ["2026-01-01T00:00:00", float("nan")]),
            "bool": lambda s: s["series"][0]["points"].__setitem__(0, ["2026-01-01T00:00:00", True]),
            "marker kind": lambda s: s["markers"][0].update(kind="party"),
            "marker date": lambda s: s["markers"][0].update(at="x"),
            "dup key": lambda s: s["series"].append(copy.deepcopy(s["series"][0])),
            "no id": lambda s: s.update(id=""),
        }
        for name, mutate in cases.items():
            spec = good()
            mutate(spec)
            with self.subTest(name), self.assertRaises(ValueError):
                validate_chart(spec)

    def test_not_a_dict(self):
        with self.assertRaises(ValueError):
            validate_chart([])

    def test_category_axis_needs_string_x(self):
        spec = make_chart("c", "C", "bar", "category", "count", [{"key": "k", "label": "K", "points": [["a", 1]]}])
        spec["series"][0]["points"][0][0] = 3
        with self.assertRaises(ValueError):
            validate_chart(spec)

    def test_format_number(self):
        self.assertEqual(format_number(1_500_000, "tokens"), "1.5M")
        self.assertEqual(format_number(12_000, "tokens"), "12k")
        self.assertEqual(format_number(950, "tokens"), "950")
        self.assertEqual(format_number(None), "\u2013")
        self.assertEqual(format_number(2048, "bytes"), "2.0 KB")
        self.assertEqual(format_number(1500, "ms"), "1.5 s")
        self.assertEqual(format_number(12.34, "percent"), "12.3%")


if __name__ == "__main__":
    unittest.main()
