import json
import unittest

from src.observability.charts import validate_chart
from src.observability.dashboard import build_section
from src.observability.records import ApprovalKind, StepKind, StepOutcome, StepRecord
from src.observability.store import RunIdentity
from tests.observability.test_calls import NOW, T0, CallsFixture, call

A, S, O = StepKind, StepOutcome, StepRecord


def assoc(run, at, outcome, dur=100, count=None, mode="parallel", user="user-a"):
    return StepRecord(run, float(at), user, A.ASSOCIATIVE, mode, outcome, dur, count, "Boom" if outcome is S.ERROR else None)


def found(run, at, count=2, **kw):
    return assoc(run, at, S.FOUND, count=count, **kw)


def search(run, at, dur=50, user="user-a"):
    return StepRecord(run, float(at), user, A.ASSOCIATIVE_SEARCH, "parallel", S.OK, dur, 3)


def use(run, at, outcome, user="user-a"):
    return StepRecord(run, float(at), user, A.ASSOCIATIVE_USE, "parallel", outcome, 0)


def tool(run, at, kind="read", dur=100, outcome=S.OK, user="user-a"):
    return StepRecord(run, float(at), user, A.TOOL, kind, outcome, dur, None, "Boom" if outcome is S.ERROR else None)


def approval(run, at, kind="local", outcome=S.USER_APPROVED, dur=1000, user="user-a"):
    return StepRecord(run, float(at), user, A.APPROVAL, kind, outcome, dur, None, "Boom" if outcome is S.ERROR else None)


class StepFixture(CallsFixture):
    def steps(self, *rows):
        self.store.insert_agent_steps(list(rows))

    def perf(self, filters=None):
        return self.section("performance", filters)

    def only_steps(self, *rows):
        self.insert(call(self.run_for(), T0))
        self.steps(*rows)
        return self.perf()


class MemoryLatencyTests(StepFixture):
    def test_percentiles_nearest_rank_with_search_line(self):
        run = self.run_for()
        self.insert(call(run, T0), call(run, T0, user="user-b"))
        self.steps(*[found(run, T0 + i, dur=d) for i, d in enumerate((100, 200, 300, 400, 500, 600, 700, 800, 900, 1000))],
                   *[search(run, T0 + i, dur=10 * (i + 1)) for i in range(10)])
        chart = self.chart(self.perf(), "perf_memory_latency")
        self.assertEqual(self.values(chart, "p50"), [500])
        self.assertEqual(self.values(chart, "p95"), [1000])
        self.assertEqual(self.values(chart, "search_p95"), [100])
        self.assertEqual(chart["y"]["unit"], "ms")

    def test_p95_is_null_under_five_samples(self):
        run = self.run_for()
        data = self.only_steps(*[found(run, T0 + i, dur=100 * (i + 1)) for i in range(4)])
        chart = self.chart(data, "perf_memory_latency")
        self.assertEqual(self.values(chart, "p50"), [200])
        self.assertNotIn("p95", [s["key"] for s in chart["series"]])  # a series with no known point is not drawn

    def test_declined_and_errors_are_not_latency_samples_of_found_lookups(self):
        run = self.run_for()
        data = self.only_steps(*[found(run, T0 + i, dur=100) for i in range(5)], assoc(run, T0 + 9, S.ERROR, dur=9000))
        self.assertEqual(self.values(self.chart(data, "perf_memory_latency"), "p95"), [100])

    def test_series_per_mode_when_both_present(self):
        run = self.run_for()
        data = self.only_steps(*[found(run, T0 + i, dur=100, mode="parallel") for i in range(5)],
                               *[found(run, T0 + 10 + i, dur=900, mode="sequential") for i in range(5)])
        chart = self.chart(data, "perf_memory_latency")
        self.assertEqual(self.values(chart, "parallel_p50"), [100])
        self.assertEqual(self.values(chart, "sequential_p95"), [900])
        self.assertNotIn("p50", [s["key"] for s in chart["series"]])

    def test_no_steps_gives_reason_not_zero(self):
        chart = self.chart(self.only_steps(), "perf_memory_latency")
        self.assertEqual(chart["series"], [])
        self.assertTrue(chart["empty_reason"])

    def test_user_filter(self):
        run = self.run_for()
        self.insert(call(run, T0), call(run, T0, user="user-b"))
        self.steps(*[found(run, T0 + i, dur=100) for i in range(5)], *[found(run, T0 + 10 + i, dur=900, user="user-b") for i in range(5)])
        filters = self.filters.__class__.for_range("7d", "user-b", now=NOW)
        self.assertEqual(self.values(self.chart(self.perf(filters), "perf_memory_latency"), "p50"), [900])

    def test_deployment_split_in_one_bucket_keeps_builds_apart(self):
        old, new = self.run_for("1.0.0", "aaaaaaa"), None
        self.clock[0] = T0 + 100
        new = self.run_for("2.0.0", "bbbbbbb")
        self.insert(call(old, T0))
        self.steps(*[found(old, T0 + i, dur=100) for i in range(5)], *[found(new, T0 + 200 + i, dur=900) for i in range(5)])
        points = next(s for s in self.chart(self.perf(), "perf_memory_latency")["series"] if s["key"] == "p50")["points"]
        self.assertEqual([y for _, y in points if y is not None], [100, 900])
        self.assertTrue(self.chart(self.perf(), "perf_memory_latency")["markers"])


class MemoryOutcomesTests(StepFixture):
    def rows(self, run):
        return [assoc(run, T0, S.DECLINED), assoc(run, T0 + 1, S.DECLINED), assoc(run, T0 + 2, S.DISCARDED),
                assoc(run, T0 + 3, S.NO_MATCH, count=0), found(run, T0 + 4, 2), found(run, T0 + 5, 4),
                assoc(run, T0 + 6, S.ERROR), assoc(run, T0 + 7, S.CANCELLED)]

    def test_stacked_counts_with_human_labels(self):
        data = self.only_steps(*self.rows(self.run_for()))
        chart = self.chart(data, "perf_memory_outcomes")
        self.assertEqual(chart["kind"], "stacked_bar")
        self.assertEqual(chart["y"]["stack"], "absolute")
        self.assertEqual({s["label"]: s["points"][0][1] for s in chart["series"]},
                         {"No lookup needed": 2, "Query discarded": 1, "No matches": 1, "Found": 2, "Error": 1, "Cancelled": 1})
        self.assertEqual([s["key"] for s in chart["series"]], ["declined", "discarded", "no_match", "found", "error", "cancelled"])

    def test_kpis(self):
        run = self.run_for()
        data = self.only_steps(*self.rows(run), use(run, T0 + 20, S.USED), use(run, T0 + 21, S.USED), use(run, T0 + 22, S.USED),
                               use(run, T0 + 23, S.LATE))
        self.assertEqual(self.kpi(data, "fragments_per_found")["value"], 3.0)
        self.assertEqual(self.kpi(data, "late_hits")["value"], 25.0)
        self.assertEqual(self.kpi(data, "late_hits")["samples"], 4)
        self.assertAlmostEqual(self.kpi(data, "lookups_with_matches")["value"], 2 / 3 * 100)

    def test_kpis_are_null_with_reason_without_data(self):
        run = self.run_for()
        data = self.only_steps(assoc(run, T0, S.DECLINED))
        for kid in ("fragments_per_found", "late_hits", "lookups_with_matches"):
            self.assertIsNone(self.kpi(data, kid)["value"], kid)
            self.assertTrue(self.kpi(data, kid)["reason"], kid)
            self.assertEqual(self.kpi(data, kid)["samples"], 0)

    def test_only_outcomes_present_get_a_series_and_user_filter(self):
        run = self.run_for()
        self.insert(call(run, T0), call(run, T0, user="user-b"))
        self.steps(assoc(run, T0, S.DECLINED), found(run, T0 + 1, user="user-b"))
        chart = self.chart(self.perf(self.filters.__class__.for_range("7d", "user-b", now=NOW)), "perf_memory_outcomes")
        self.assertEqual([s["key"] for s in chart["series"]], ["found"])

    def test_empty_reason(self):
        chart = self.chart(self.only_steps(), "perf_memory_outcomes")
        self.assertEqual(chart["series"], [])
        self.assertTrue(chart["empty_reason"])

    def test_deployment_split_counts_are_per_build(self):
        old = self.run_for("1.0.0", "aaaaaaa")
        self.clock[0] = T0 + 100
        new = self.run_for("2.0.0", "bbbbbbb")
        self.insert(call(old, T0))
        self.steps(assoc(old, T0 + 1, S.DECLINED), assoc(new, T0 + 200, S.DECLINED), assoc(new, T0 + 201, S.DECLINED))
        series = self.chart(self.perf(), "perf_memory_outcomes")["series"][0]
        self.assertEqual([y for _, y in series["points"]], [1, 2])


class ToolsTests(StepFixture):
    def test_percentiles_table_and_kpi(self):
        run = self.run_for()
        data = self.only_steps(*[tool(run, T0 + i, "read", dur=100 * (i + 1)) for i in range(5)],
                               tool(run, T0 + 10, "mcp", dur=50, outcome=S.ERROR), tool(run, T0 + 11, "mcp", dur=70),
                               tool(run, T0 + 12, "search", dur=10, outcome=S.CANCELLED))
        chart = self.chart(data, "perf_tools")
        self.assertEqual(self.values(chart, "p50"), [200])  # cancelled calls are not execution samples
        self.assertEqual(self.values(chart, "p95"), [500])
        table = next(t for t in data["tables"] if t["id"] == "tools")
        self.assertEqual(table["rows"][0], ["read", 5, 300, 500, 0.0])
        self.assertEqual(table["rows"][1], ["MCP tools", 2, 50, None, 50.0])
        self.assertEqual(table["rows"][2][:2], ["search", 1])
        self.assertIsNone(table["rows"][2][2])  # only a cancelled call: no duration known
        self.assertAlmostEqual(self.kpi(data, "tool_error_share")["value"], 1 / 8 * 100)
        self.assertEqual(self.kpi(data, "tool_error_share")["samples"], 8)

    def test_no_tools_gives_null_kpi_and_reason(self):
        data = self.only_steps()
        self.assertIsNone(self.kpi(data, "tool_error_share")["value"])
        self.assertTrue(self.kpi(data, "tool_error_share")["reason"])
        self.assertTrue(self.chart(data, "perf_tools")["empty_reason"])
        self.assertFalse([t for t in data["tables"] if t["id"] == "tools"])

    def test_user_filter(self):
        run = self.run_for()
        self.insert(call(run, T0), call(run, T0, user="user-b"))
        self.steps(*[tool(run, T0 + i, dur=100) for i in range(5)], *[tool(run, T0 + 10 + i, "sandbox_read", dur=900, user="user-b") for i in range(5)])
        data = self.perf(self.filters.__class__.for_range("7d", "user-b", now=NOW))
        self.assertEqual(self.values(self.chart(data, "perf_tools"), "p50"), [900])
        self.assertEqual([r[0] for r in next(t for t in data["tables"] if t["id"] == "tools")["rows"]], ["sandbox_read"])

    def test_deployment_split(self):
        old = self.run_for("1.0.0", "aaaaaaa")
        self.clock[0] = T0 + 100
        new = self.run_for("2.0.0", "bbbbbbb")
        self.insert(call(old, T0))
        self.steps(*[tool(old, T0 + i, dur=100) for i in range(5)], *[tool(new, T0 + 200 + i, dur=700) for i in range(5)])
        points = next(s for s in self.chart(self.perf(), "perf_tools")["series"] if s["key"] == "p50")["points"]
        self.assertEqual([y for _, y in points if y is not None], [100, 700])


class ApprovalTests(StepFixture):
    def test_wait_split_reviewer_vs_card_and_kpi(self):
        run = self.run_for()
        data = self.only_steps(*[approval(run, T0 + i, "local", dur=1000 * (i + 1)) for i in range(5)],
                               *[approval(run, T0 + 10 + i, "reviewer", S.APPROVED, dur=200) for i in range(5)],
                               approval(run, T0 + 20, "local", S.TIMED_OUT, dur=600000))
        chart = self.chart(data, "perf_approval")
        self.assertEqual(self.values(chart, "card_p50"), [3000])  # the timeout is not a decision wait
        self.assertEqual(self.values(chart, "card_p95"), [5000])
        self.assertEqual(self.values(chart, "reviewer_p50"), [200])
        self.assertEqual(self.kpi(data, "card_wait_p50")["value"], 3000)
        self.assertEqual(self.kpi(data, "card_wait_p50")["samples"], 5)

    def test_table_counts_outcomes_by_kind(self):
        run = self.run_for()
        data = self.only_steps(approval(run, T0, "local"), approval(run, T0 + 1, "local", S.DENIED), approval(run, T0 + 2, "local", S.DENIED),
                               approval(run, T0 + 3, "sandbox", S.CANCELLED), approval(run, T0 + 4, "reviewer", S.ESCALATED),
                               approval(run, T0 + 5, "reviewer", S.APPROVED), approval(run, T0 + 6, "internal", S.SHUTDOWN),
                               approval(run, T0 + 7, "machine", S.ERROR))
        table = next(t for t in data["tables"] if t["id"] == "approvals")
        cols = table["columns"]
        rows = {r[0]: dict(zip(cols[1:], r[1:])) for r in table["rows"]}
        self.assertEqual(rows["Local"]["Approved by user"], 1)
        self.assertEqual(rows["Local"]["Denied"], 2)
        self.assertEqual(rows["Sandbox"]["Cancelled"], 1)
        self.assertEqual((rows["Reviewer"]["Reviewer approved"], rows["Reviewer"]["Reviewer escalated"]), (1, 1))
        self.assertEqual(rows["Internal"]["Shutdown"], 1)
        self.assertEqual(rows["Machine"]["Error"], 1)
        self.assertEqual(table["rows"][0][0], "Local")  # most approvals first

    def test_card_kpi_null_with_reason_when_only_reviewer(self):
        run = self.run_for()
        data = self.only_steps(*[approval(run, T0 + i, "reviewer", S.APPROVED) for i in range(6)])
        kpi = self.kpi(data, "card_wait_p50")
        self.assertIsNone(kpi["value"])
        self.assertTrue(kpi["reason"])
        self.assertEqual(kpi["samples"], 0)

    def test_p95_null_under_five_and_user_filter(self):
        run = self.run_for()
        self.insert(call(run, T0), call(run, T0, user="user-b"))
        self.steps(*[approval(run, T0 + i, dur=500) for i in range(4)], *[approval(run, T0 + 10 + i, "reviewer", S.APPROVED, dur=800, user="user-b") for i in range(3)])
        chart = self.chart(self.perf(), "perf_approval")
        self.assertEqual(self.values(chart, "card_p50"), [500])
        self.assertNotIn("card_p95", [s["key"] for s in chart["series"]])
        only_b = self.perf(self.filters.__class__.for_range("7d", "user-b", now=NOW))
        self.assertEqual(self.values(self.chart(only_b, "perf_approval"), "reviewer_p50"), [800])

    def test_empty(self):
        data = self.only_steps()
        self.assertTrue(self.chart(data, "perf_approval")["empty_reason"])
        self.assertIsNone(self.kpi(data, "card_wait_p50")["value"])
        self.assertFalse([t for t in data["tables"] if t["id"] == "approvals"])


class ShapeTests(StepFixture):
    def seeded(self):
        run = self.run_for()
        self.insert(*[call(run, T0 + i, ttft=100) for i in range(8)])
        self.steps(found(run, T0), assoc(run, T0 + 1, S.DECLINED), search(run, T0), tool(run, T0), approval(run, T0),
                   approval(run, T0 + 1, "reviewer", S.APPROVED), use(run, T0, S.LATE))

    def test_every_chart_validates_json_and_order(self):
        self.seeded()
        data = build_section(self.source, "performance", self.filters)
        json.dumps(data)
        for chart in data["charts"]:
            validate_chart(chart["spec"])
        ids = [c["spec"]["id"] for c in data["charts"]]
        self.assertEqual(ids[ids.index("perf_memory_latency") + 1], "perf_memory_outcomes")
        self.assertEqual(ids[-1], "perf_samples")

    def test_points_stay_within_budget(self):
        run = self.run_for()
        self.insert(call(run, T0), call(run, T0, user="user-b"))
        self.steps(*[found(run, T0 + i * 3600, dur=100) for i in range(24 * 5)])
        for chart in self.perf()["charts"]:
            for s in chart["series"]:
                self.assertLessEqual(len(s["points"]), 500)

    def test_output_is_deterministic_for_the_same_window(self):
        self.seeded()
        first = json.dumps(build_section(self.source, "performance", self.filters), sort_keys=True)
        later = json.dumps(build_section(self.source, "performance", self.filters), sort_keys=True)
        self.assertEqual(first, later)

    def test_step_rows_outside_the_window_are_ignored(self):
        run = self.run_for()
        self.insert(call(run, T0), call(run, T0, user="user-b"))
        self.steps(*[found(run, NOW.timestamp() + 86400 + i) for i in range(5)])
        self.assertEqual(self.chart(self.perf(), "perf_memory_outcomes")["series"], [])


if __name__ == "__main__":
    unittest.main()
