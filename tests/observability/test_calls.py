import json
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.observability.charts import validate_chart
from src.observability.dashboard import build_section
from src.observability.network import StoreSource
from src.observability.records import CallFunction, CallOutcome, ModelCallRecord, ModelProvider, StepKind, StepOutcome, StepRecord
from src.observability.source import NO_DATA, MetricsFilter
from src.observability.store import ObservabilityStore, RunIdentity
from tests.permissions.test_permission_ui_api import UiApiFixture

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
T0 = NOW.timestamp() - 86400
ALL = ("overview", "tokens", "performance", "errors")


def call(run, at, user="user-a", fn=CallFunction.CHAT_TURN, prov=ModelProvider.OPENROUTER, outcome=CallOutcome.OK, dur=1000,
         tin=100, tout=50, cached=None, reasoning=None, cost=None, ttft=None, etype=None):
    if outcome is CallOutcome.ERROR and etype is None:
        etype = "TimeoutError"
    return ModelCallRecord(run, float(at), user, fn, prov, "model-a", outcome, dur, tin, tout, cached, reasoning, cost, ttft, etype)


class CallsFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.clock = [NOW.timestamp() - 86400 * 6]
        self.store = ObservabilityStore(Path(tmp.name) / "obs" / "o.db", clock=lambda: self.clock[0])
        self.source = StoreSource(self.store)
        self.filters = MetricsFilter.for_range("7d", now=NOW)

    def run_for(self, version="1.0.0", build="aaaaaaa"):
        ident = RunIdentity.create("web", version, build)
        self.store.start_run(ident)
        return ident.run_id

    def insert(self, *rows):
        self.store.insert_model_calls(list(rows))

    def section(self, name, filters=None):
        return getattr(self.source, name)(filters or self.filters)

    @staticmethod
    def chart(data, cid):
        return next(c for c in data["charts"] if c["id"] == cid)

    @staticmethod
    def kpi(data, kid):
        return next(k for k in data["kpis"] if k["id"] == kid)

    @staticmethod
    def values(chart, key):
        return [y for _, y in next(s for s in chart["series"] if s["key"] == key)["points"]]


class EmptyAndShapeTests(CallsFixture):
    def test_empty_store_says_so_in_every_section(self):
        for name in ALL:
            with self.subTest(name):
                data = build_section(self.source, name, self.filters)
                self.assertEqual(data["charts"][0]["spec"]["empty_reason"], NO_DATA)
                for kpi in data["kpis"]:
                    self.assertIsNone(kpi["value"])
                    self.assertEqual(kpi["reason"], NO_DATA)

    def test_every_chart_validates_and_data_is_json(self):
        run = self.run_for()
        self.insert(*[call(run, T0 + i * 600, ttft=200, dur=1500 + i, cached=10, reasoning=5) for i in range(30)],
                    call(run, T0 + 5, outcome=CallOutcome.ERROR, tin=None, tout=None))
        for name in ALL:
            data = build_section(self.source, name, self.filters)
            json.dumps(data)
            for chart in data["charts"]:
                validate_chart(chart["spec"])

    def test_chart_ids_match_the_synthetic_set(self):
        run = self.run_for()
        self.insert(*[call(run, T0 + i, ttft=100) for i in range(8)])
        expected = {
            "overview": {"tokens_by_function", "errors_by_type", "overview_response"},
            "tokens": {"tokens_area", "tokens_provider", "tokens_io", "tokens_share"},
            "performance": {"perf_response", "perf_ttft", "perf_speed", "perf_memory_latency", "perf_memory_outcomes", "perf_tools", "perf_approval", "perf_samples"},
            "errors": {"errors_time"},
        }
        for name, ids in expected.items():
            self.assertLessEqual(ids, {c["id"] for c in self.section(name)["charts"]}, name)

    def test_window_outside_data_is_empty(self):
        self.insert(call(self.run_for(), T0))
        later = MetricsFilter.for_range("7d", now=NOW + timedelta(days=30))
        self.assertEqual(self.section("tokens", later)["charts"][0]["empty_reason"], NO_DATA)


class TokensTests(CallsFixture):
    def test_by_function_stacks_input_plus_output(self):
        run = self.run_for()
        self.insert(call(run, T0, fn=CallFunction.CHAT_TURN, tin=100, tout=50), call(run, T0 + 1, fn=CallFunction.CHAT_TURN, tin=10, tout=5),
                    call(run, T0 + 2, fn=CallFunction.TITLE, tin=7, tout=3))
        data = self.section("tokens")
        area = self.chart(data, "tokens_area")
        self.assertEqual(area["y"]["stack"], "absolute")
        self.assertEqual(self.values(area, "chat_turn"), [165])
        self.assertEqual(self.values(area, "title"), [10])
        self.assertEqual(self.kpi(data, "tokens")["value"], 175)

    def test_unknown_usage_is_counted_apart_never_zero(self):
        run = self.run_for()
        self.insert(call(run, T0, tin=100, tout=50), call(run, T0 + 1, tin=None, tout=None), call(run, T0 + 2, tin=None, tout=None))
        data = self.section("tokens")
        self.assertEqual(self.kpi(data, "tokens")["value"], 150)
        self.assertEqual(self.kpi(data, "tokens")["samples"], 1)
        self.assertEqual(self.kpi(data, "unknown_usage")["value"], 2)
        self.assertEqual(self.values(self.chart(data, "tokens_unknown"), "chat_turn"), [2])

    def test_only_unknown_usage_gives_null_tokens_with_reason(self):
        self.insert(call(self.run_for(), T0, tin=None, tout=None))
        data = self.section("tokens")
        tokens = self.kpi(data, "tokens")
        self.assertIsNone(tokens["value"])
        self.assertIn("token usage", tokens["reason"])
        self.assertEqual(self.values(self.chart(data, "tokens_area"), "chat_turn"), [None])
        for key in ("input_tokens", "output_tokens", "cached_tokens", "reasoning_tokens", "cost"):
            self.assertIsNone(self.kpi(data, key)["value"])
            self.assertIn("reason", self.kpi(data, key))

    def test_cached_and_reasoning_are_separate_series_only_when_known(self):
        run = self.run_for()
        self.insert(call(run, T0, tin=100, tout=50))
        io = self.chart(self.section("tokens"), "tokens_io")
        self.assertEqual({s["key"] for s in io["series"]}, {"input", "output"})
        self.insert(call(run, T0 + 1, tin=100, tout=50, cached=40, reasoning=20))
        data = self.section("tokens")
        io = self.chart(data, "tokens_io")
        self.assertEqual({s["key"] for s in io["series"]}, {"input", "output", "cached", "reasoning"})
        self.assertEqual(self.values(io, "cached"), [40])
        self.assertEqual(self.values(io, "input"), [200])
        self.assertEqual(self.kpi(data, "cached_tokens")["samples"], 1)

    def test_by_provider(self):
        run = self.run_for()
        self.insert(call(run, T0, prov=ModelProvider.OPENROUTER, tin=1, tout=1), call(run, T0 + 1, prov=ModelProvider.OLLAMA, tin=5, tout=5))
        chart = self.chart(self.section("tokens"), "tokens_provider")
        self.assertEqual(self.values(chart, "openrouter"), [2])
        self.assertEqual(self.values(chart, "ollama"), [10])

    def test_cost_is_only_what_providers_reported(self):
        run = self.run_for()
        self.insert(call(run, T0), call(run, T0 + 1))
        self.assertIsNone(self.kpi(self.section("tokens"), "cost")["value"])
        self.insert(call(run, T0 + 2, cost=0.25), call(run, T0 + 3, cost=0.5))
        cost = self.kpi(self.section("tokens"), "cost")
        self.assertEqual((cost["value"], cost["samples"], cost["unit"]), (0.75, 2, "usd"))
        self.assertIn("Cost reported", cost["label"])


class TokenSubtitleTests(CallsFixture):
    def test_missing_usage_warning_survives_truncated_points(self):
        run = self.run_for()
        self.insert(*[call(run, NOW.timestamp() - 86400 * 360 + i * 1800, tin=None, tout=None) for i in range(1200)])
        far = MetricsFilter(None, NOW - timedelta(days=365), NOW, "week")
        from src.observability import calls
        original = calls.MAX_POINTS
        calls.MAX_POINTS = 3
        try:
            import src.observability.buckets as buckets
            buckets_max, buckets.MAX_POINTS = buckets.MAX_POINTS, 3
            try:
                subtitle = self.chart(self.source.tokens(far), "tokens_area")["subtitle"]
            finally:
                buckets.MAX_POINTS = buckets_max
        finally:
            calls.MAX_POINTS = original
        self.assertIn("calls without usage not counted", subtitle)
        self.assertIn("showing the latest 3 points", subtitle)

    def test_subtitle_without_unknown_usage_has_no_warning(self):
        self.insert(call(self.run_for(), T0))
        subtitle = self.chart(self.section("tokens"), "tokens_area")["subtitle"]
        self.assertNotIn("without usage", subtitle)

    def test_unknown_count_is_a_whole_number_in_the_subtitle(self):
        self.insert(call(self.run_for(), T0, tin=None, tout=None), call(self.run_for(), T0 + 1, tin=None, tout=None))
        subtitle = self.chart(self.section("tokens"), "tokens_area")["subtitle"]
        self.assertIn("2 calls without usage", subtitle)
        self.assertNotIn("2.0", subtitle)


class PerformanceTests(CallsFixture):
    def test_nearest_rank_percentiles(self):
        run = self.run_for()
        self.insert(*[call(run, T0 + i, dur=(i + 1) * 100) for i in range(20)])  # 100..2000
        data = self.section("performance")
        self.assertEqual(self.kpi(data, "response_p50_ms")["value"], 1000)   # rank ceil(.5*20) = 10
        self.assertEqual(self.kpi(data, "response_p95_ms")["value"], 1900)   # rank 19
        resp = self.chart(data, "perf_response")
        self.assertEqual(self.values(resp, "median"), [1000])
        self.assertEqual(self.values(resp, "p95"), [1900])

    def test_p95_is_null_under_five_samples_but_p50_is_not(self):
        run = self.run_for()
        self.insert(*[call(run, T0 + i, dur=(i + 1) * 100) for i in range(4)])
        data = self.section("performance")
        self.assertEqual(self.kpi(data, "response_p50_ms")["value"], 200)
        p95 = self.kpi(data, "response_p95_ms")
        self.assertIsNone(p95["value"])
        self.assertIn("fewer than 5", p95["reason"])
        self.assertEqual(self.values(self.chart(data, "perf_response"), "p95"), [None])
        self.insert(call(self.run_for(), T0 + 9, dur=900))
        self.assertIsNotNone(self.kpi(self.section("performance"), "response_p95_ms")["value"])

    def test_percentiles_are_not_averaged_across_buckets(self):
        run = self.run_for()
        day = 86400
        a = [call(run, T0 - day + i, dur=100) for i in range(5)]
        b = [call(run, T0 + i, dur=100 * (i + 1)) for i in range(5)] + [call(run, T0 + 9, dur=10_000)]
        self.insert(*a, *b)
        data = self.section("performance")
        self.assertEqual(self.kpi(data, "response_p95_ms")["value"], 10_000)  # window rank, not a mean of bucket p95s

    def test_only_finished_chat_replies_count_for_response_time(self):
        run = self.run_for()
        self.insert(*[call(run, T0 + i, dur=100) for i in range(5)], call(run, T0 + 10, fn=CallFunction.TITLE, dur=99_999),
                    call(run, T0 + 11, outcome=CallOutcome.ERROR, dur=88_888))
        self.assertEqual(self.kpi(self.section("performance"), "response_p95_ms")["value"], 100)

    def test_ttft_per_provider_streaming_only(self):
        run = self.run_for()
        self.insert(*[call(run, T0 + i, ttft=100 * (i + 1)) for i in range(5)],
                    *[call(run, T0 + 10 + i, prov=ModelProvider.OLLAMA, ttft=50) for i in range(2)],
                    call(run, T0 + 20, prov=ModelProvider.CHATGPT_SUBSCRIPTION, ttft=None))
        data = self.section("performance")
        chart = self.chart(data, "perf_ttft")
        self.assertEqual({s["key"] for s in chart["series"]}, {"openrouter", "ollama"})
        self.assertEqual(self.values(chart, "openrouter"), [300])
        self.assertEqual(self.values(chart, "ollama"), [50])
        self.assertEqual(self.kpi(data, "ttft_p50_ms")["samples"], 7)

    def test_no_ttft_gives_empty_chart_and_null_kpi(self):
        self.insert(call(self.run_for(), T0))
        data = self.section("performance")
        self.assertIn("first-token", self.chart(data, "perf_ttft")["empty_reason"])
        self.assertIsNone(self.kpi(data, "ttft_p50_ms")["value"])
        self.assertIn("reason", self.kpi(data, "ttft_p50_ms"))

    def test_output_speed_uses_generation_time_and_the_rate_unit(self):
        run = self.run_for()
        # 100 output tokens over (2000 - 1000) ms = 100 tokens/s
        self.insert(call(run, T0, tout=100, dur=2000, ttft=1000), call(run, T0 + 1, tout=300, dur=4000, ttft=1000))
        data = self.section("performance")
        speed = self.chart(data, "perf_speed")
        self.assertEqual(speed["y"]["unit"], "rate")
        self.assertEqual(self.values(speed, "openrouter"), [100.0])  # 400 tokens / 4 s: pooled, not a mean of rates
        self.assertEqual(self.kpi(data, "output_speed")["value"], 100.0)
        self.assertEqual(self.kpi(data, "output_speed")["unit"], "rate")

    def test_output_speed_skips_calls_missing_a_part(self):
        run = self.run_for()
        self.insert(call(run, T0, tout=None, dur=2000, ttft=500), call(run, T0 + 1, tout=100, dur=2000, ttft=None),
                    call(run, T0 + 2, tout=100, dur=500, ttft=500), call(run, T0 + 3, tout=100, dur=400, ttft=500))
        data = self.section("performance")
        self.assertIsNone(self.kpi(data, "output_speed")["value"])
        self.assertIn("output tokens", self.kpi(data, "output_speed")["reason"])
        self.assertTrue(self.chart(data, "perf_speed")["empty_reason"])

    def test_step_charts_without_steps_say_why(self):
        self.insert(call(self.run_for(), T0))
        data = self.section("performance")
        for cid in ("perf_memory_latency", "perf_memory_outcomes", "perf_tools", "perf_approval"):
            chart = self.chart(data, cid)
            self.assertEqual(chart["series"], [])
            self.assertTrue(chart["empty_reason"])
            self.assertFalse(chart["empty_reason"].lower().startswith("not available"))


class ErrorsTests(CallsFixture):
    def rows(self, run):
        return [
            call(run, T0, outcome=CallOutcome.ERROR, etype="TimeoutError", fn=CallFunction.CHAT_TURN, tin=None, tout=None),
            call(run, T0 + 1, outcome=CallOutcome.ERROR, etype="TimeoutError", fn=CallFunction.CHAT_TURN, tin=None, tout=None),
            call(run, T0 + 9, outcome=CallOutcome.ERROR, etype="RateLimitError", fn=CallFunction.TITLE, prov=ModelProvider.OLLAMA, tin=None, tout=None),
            call(run, T0 + 2, outcome=CallOutcome.CANCELLED, tin=None, tout=None),
            call(run, T0 + 3, outcome=CallOutcome.ABANDONED, tin=None, tout=None),
            call(run, T0 + 4), call(run, T0 + 5),
        ]

    def test_kpis_count_outcomes_and_rate(self):
        self.insert(*self.rows(self.run_for()))
        data = self.section("errors")
        self.assertEqual([self.kpi(data, k)["value"] for k in ("errors", "cancelled", "abandoned")], [3, 1, 1])
        self.assertAlmostEqual(self.kpi(data, "error_rate")["value"], 3 / 7 * 100)

    def test_series_by_error_type_and_outcome(self):
        self.insert(*self.rows(self.run_for()))
        data = self.section("errors")
        by_type = self.chart(data, "errors_time")
        self.assertEqual([s["key"] for s in by_type["series"]], ["TimeoutError", "RateLimitError"])
        self.assertEqual(self.values(by_type, "TimeoutError"), [2])
        outcome = self.chart(data, "errors_outcome")
        self.assertEqual([self.values(outcome, k) for k in ("error", "cancelled", "abandoned")], [[3], [1], [1]])

    def test_grouped_table_has_no_content_and_the_version(self):
        self.insert(*self.rows(self.run_for("2.0.0", "bbbbbbb")))
        table = self.section("errors")["tables"][0]
        self.assertEqual(table["columns"], ["Error type", "Function", "Provider", "Count", "First seen", "Last seen", "Version"])
        first = table["rows"][0]
        self.assertEqual(first[:4], ["TimeoutError", "chat_turn", "OpenRouter", 2])
        self.assertEqual((first[4], first[5], first[6]), ("2026-12-19 12:00 UTC", "2026-12-19 12:00 UTC", "2.0.0"))
        self.assertEqual(table["rows"][1][:4], ["RateLimitError", "title", "Ollama", 1])

    def test_no_errors_gives_null_free_zero_counts_and_a_reason(self):
        self.insert(call(self.run_for(), T0))
        data = self.section("errors")
        self.assertEqual(self.kpi(data, "errors")["value"], 0)
        self.assertEqual(data["tables"], [])
        self.assertEqual(self.chart(data, "errors_time")["empty_reason"], "no errors in this window")


class DeploymentSplitAndBucketTests(CallsFixture):
    def test_a_bucket_shared_by_two_builds_is_two_points(self):
        old = self.run_for("1.0.0", "aaaaaaa")
        self.clock[0] = T0 + 100
        new = self.run_for("1.1.0", "bbbbbbb")
        self.insert(*[call(old, T0 + i, dur=100) for i in range(6)], *[call(new, T0 + 200 + i, dur=900) for i in range(6)])
        data = self.section("performance")
        resp = self.chart(data, "perf_response")
        median = [y for _, y in next(s for s in resp["series"] if s["key"] == "median")["points"] if y is not None]
        self.assertEqual(median, [100, 900])  # never merged into one value
        points = next(s for s in resp["series"] if s["key"] == "median")["points"]
        self.assertIn(None, [y for _, y in points])  # the line is broken between the builds
        tokens = self.values(self.chart(self.section("tokens"), "tokens_area"), "chat_turn")
        self.assertEqual([y for y in tokens if y is not None], [900, 900])
        self.assertEqual([m["info"]["version"] for m in resp["markers"]], ["1.0.0", "1.1.0"])

    def test_bucket_is_server_chosen_and_points_are_capped(self):
        run = self.run_for()
        self.insert(*[call(run, NOW.timestamp() - 86400 * 360 + i * 7200) for i in range(2000)])
        long = MetricsFilter(None, NOW - timedelta(days=365), NOW, "week")
        data = self.section("tokens", long)
        for chart in data["charts"]:
            for series in chart["series"]:
                self.assertLessEqual(len(series["points"]), 500)
        self.assertEqual(self.chart(data, "tokens_area")["bucket"], "day")
        short = self.section("tokens", MetricsFilter(None, NOW - timedelta(hours=3), NOW, "day"))
        self.assertIn(short["charts"][0]["bucket"], (None, "hour"))

    def test_user_filter_uses_the_internal_user_id(self):
        run = self.run_for()
        self.insert(call(run, T0, user="user-a", tin=10, tout=0), call(run, T0 + 1, user="user-b", tin=1000, tout=0, dur=7000),
                    call(run, T0 + 2, user="user-b", outcome=CallOutcome.ERROR, tin=None, tout=None))
        only_a = MetricsFilter.for_range("7d", "user-a", now=NOW)
        self.assertEqual(self.kpi(self.section("tokens", only_a), "tokens")["value"], 10)
        self.assertEqual(self.kpi(self.section("errors", only_a), "errors")["value"], 0)
        self.assertEqual(self.kpi(self.section("tokens"), "tokens")["value"], 1010)
        self.assertEqual(self.kpi(self.section("overview", MetricsFilter.for_range("7d", "user-b", now=NOW)), "errors")["value"], 1)
        nobody = MetricsFilter.for_range("7d", "user-c", now=NOW)
        self.assertEqual(self.section("tokens", nobody)["charts"][0]["empty_reason"], NO_DATA)

    def test_overview_marks_chats_unavailable(self):
        self.insert(call(self.run_for(), T0))
        chats = self.kpi(self.section("overview"), "chats")
        self.assertIsNone(chats["value"])
        self.assertIn("not recorded", chats["reason"])

    def test_reader_cannot_write(self):
        self.insert(call(self.run_for(), T0))
        self.section("tokens")
        self.assertEqual(self.store.count_model_calls(), 1)


class _FrozenDatetime(datetime):
    """`datetime` whose `now()` reads the instant of the running test case."""

    current = None

    @classmethod
    def now(cls, tz=None):
        return cls.current.instant.astimezone(tz) if tz else cls.current.instant.replace(tzinfo=None)


class CallsApiTests(UiApiFixture):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store_clock = [NOW.timestamp() - 7200]
        store = self.store = ObservabilityStore(Path(tmp.name) / "o.db", clock=lambda: self.store_clock[0])
        ident = RunIdentity.create("web", "1.0.0", "aaaaaaa")
        store.start_run(ident)
        now = NOW.timestamp()
        self.instant = NOW  # what the dashboard reads as "now": frozen, so a request never straddles a minute boundary
        patcher = mock.patch("src.observability.source.datetime", _FrozenDatetime)
        patcher.start()
        self.addCleanup(patcher.stop)
        _FrozenDatetime.current = self
        store.insert_model_calls([call(ident.run_id, now - 3600 + i, user="user-a", ttft=100) for i in range(6)]
                                 + [call(ident.run_id, now - 3000, user="user-b", tin=7, tout=1)])
        store.insert_agent_steps([
            StepRecord(ident.run_id, now - 3500 + i, "user-a", StepKind.TOOL, "sandbox_read", StepOutcome.OK, 100 + i) for i in range(6)
        ] + [StepRecord(ident.run_id, now - 3400, "user-a", StepKind.APPROVAL, "local", StepOutcome.USER_APPROVED, 900)])
        self.service.metrics_source = StoreSource(store)

    def test_admin_only_and_user_filter(self):
        for name in ALL:
            self.assertGreaterEqual(self.operator.get(f"/api/admin/dashboard/{name}?range=7d").status_code, 400)
        body = self.admin.get("/api/admin/dashboard/tokens?range=7d&user=user-b").json()
        self.assertEqual(next(k for k in body["kpis"] if k["id"] == "tokens")["value"], 8)

    def test_etag_gives_304_for_the_same_window(self):
        window = "range=7d&theme=dark"
        for name in ALL:
            with self.subTest(name):
                res = self.admin.get(f"/api/admin/dashboard/{name}?{window}")
                self.assertEqual(res.status_code, 200)
                etag = res.headers["ETag"]
                again = self.admin.get(f"/api/admin/dashboard/{name}?{window}", headers={"If-None-Match": etag})
                self.assertEqual((again.status_code, again.content), (304, b""))
                other = self.admin.get(f"/api/admin/dashboard/{name}?{window.replace('7d', '30d')}", headers={"If-None-Match": etag})
                self.assertEqual(other.status_code, 200)

    def test_etag_is_stable_across_seconds_and_changes_with_the_minute(self):
        def etag(name, at):
            self.instant = at
            res = self.admin.get(f"/api/admin/dashboard/{name}?range=7d&theme=dark")
            self.assertEqual(res.status_code, 200)
            return res.headers["ETag"]

        for name in ALL:
            with self.subTest(name):
                first = etag(name, NOW + timedelta(seconds=1, microseconds=300000))
                self.assertEqual(etag(name, NOW + timedelta(seconds=2, microseconds=900000)), first)
                self.assertEqual(etag(name, NOW + timedelta(seconds=59)), first)

    def test_etag_changes_when_the_minute_rolls_over_a_new_deployment(self):
        self.store_clock[0] = NOW.timestamp() + 90  # a run starts inside the minute after NOW
        self.store.start_run(RunIdentity.create("web", "2.0.0", "bbbbbbb"))
        for name in ALL:
            with self.subTest(name):
                self.instant = NOW + timedelta(seconds=61)
                before = self.admin.get(f"/api/admin/dashboard/{name}?range=7d").headers["ETag"]
                self.instant = NOW + timedelta(seconds=119)
                self.assertEqual(self.admin.get(f"/api/admin/dashboard/{name}?range=7d").headers["ETag"], before)
                self.instant = NOW + timedelta(seconds=121)
                self.assertNotEqual(self.admin.get(f"/api/admin/dashboard/{name}?range=7d").headers["ETag"], before)


if __name__ == "__main__":
    unittest.main()
