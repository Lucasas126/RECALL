"""OBS-07c: route templates, sizes before and after encoding, reads after a reply, bytes per web turn, turns by channel, A/B."""
import json
from datetime import timedelta

from src.observability.charts import validate_chart
from src.observability.dashboard import build_section
from src.observability.records import (
    ContentEncoding, HttpMeasurement, HttpMethod, ReplyRecord, RouteGroup, TrafficKind, TurnChannel, TurnOutcome, TurnRecord,
)
from src.observability.source import MetricsFilter
from src.utils.i18n import messages
from tests.observability.test_calls import call
from tests.observability.test_network import NOW, StoreFixture


def http(run, at, template="/api/me", route=RouteGroup.ACCOUNT, resp=1000, pre=..., enc=ContentEncoding.IDENTITY, kind=TrafficKind.API,
         inc=False, status=200):
    pre = resp if pre is ... else pre
    return HttpMeasurement(run, float(at), route, HttpMethod.GET, status, 10, resp, 0.05, inc, False, template, enc, pre, kind)


def turn(run, at, user="user-a", channel=TurnChannel.WEB):
    return TurnRecord(run, float(at), user, channel, TurnOutcome.OK, 100)


class TrafficFixture(StoreFixture):
    def setUp(self):
        super().setUp()
        self.run = self.run_for()
        self.filters = MetricsFilter.for_range("7d", now=NOW)

    def net(self, filters=None):
        return self.source.network(filters or self.filters)

    def table(self, data, tid):
        return next(t for t in data["tables"] if t["id"] == tid)


class RouteTableTests(TrafficFixture):
    def test_templates_static_and_unmatched_group_safely(self):
        rows = [http(self.run, self.t0 + i, template="/api/chats/{chat_id}", resp=500) for i in range(3)]
        rows += [http(self.run, self.t0 + 10, template=None, route=RouteGroup.STATIC, resp=100, pre=None, enc=None, kind=TrafficKind.STATIC),
                 http(self.run, self.t0 + 11, template=None, route=RouteGroup.OTHER, resp=None, pre=None, enc=None, kind=None, status=404),
                 http(self.run, self.t0 + 12, template="/api/files/{file_id}/raw", resp=9000, pre=None, enc=ContentEncoding.GZIP)]
        self.store.insert_http_samples(rows)
        table = self.table(self.net(), "net_routes")
        labels = [r[0] for r in table["rows"]]
        self.assertEqual(labels[0], "/api/files/{file_id}/raw")
        self.assertIn("(static files)", labels)
        chats = next(r for r in table["rows"] if r[0] == "/api/chats/{chat_id}")
        self.assertEqual(chats[1:3], [3, 3])
        unknown = next(r for r in table["rows"] if r[0] == "(no route template: other)")
        self.assertEqual(unknown[1:3], [1, 0])
        self.assertIsNone(unknown[3])  # no known size: not 0 B

    def test_top_n_with_the_rest_in_one_row(self):
        rows = [http(self.run, self.t0 + 20 + i, template=f"/api/t{i}/{{x}}", resp=10 + i) for i in range(25)]
        self.store.insert_http_samples(rows)
        table = self.table(self.net(), "net_routes")
        self.assertEqual(len(table["rows"]), 21)  # top 20 plus the rest
        self.assertEqual(table["rows"][-1][:3], ["(other routes)", 5, 5])

    def test_dashboard_traffic_excluded(self):
        self.store.insert_http_samples([http(self.run, self.t0, template="/api/admin/dashboard/{section}", route=RouteGroup.DASHBOARD),
                                        http(self.run, self.t0 + 1)])
        labels = [r[0] for r in self.table(self.net(), "net_routes")["rows"]]
        self.assertEqual(labels, ["/api/me"])


class EncodingTests(TrafficFixture):
    def test_mixed_known_and_unknown_pairs(self):
        self.store.insert_http_samples([
            http(self.run, self.t0, resp=1000, pre=4000, enc=ContentEncoding.GZIP),
            http(self.run, self.t0 + 1, resp=1000, pre=4000, enc=ContentEncoding.GZIP),
            http(self.run, self.t0 + 2, resp=500),  # identity: pre == sent
            http(self.run, self.t0 + 3, resp=7000, pre=None, enc=ContentEncoding.GZIP),  # unknown pre: left out
            http(self.run, self.t0 + 4, resp=900, pre=3000, enc=ContentEncoding.GZIP, inc=True),  # incomplete: left out
            http(self.run, self.t0 + 5, resp=1, pre=None, enc=None),  # old row
        ])
        data = self.net()
        ratio = next(k for k in data["kpis"] if k["id"] == "encoded_ratio")
        self.assertEqual((ratio["samples"], ratio["value"]), (3, 2500 / 8500))
        row = self.table(data, "net_kinds")["rows"][0]
        self.assertEqual(row[:3], ["api", 6, 3])

    def test_identity_is_one_and_never_a_saving(self):
        self.store.insert_http_samples([http(self.run, self.t0 + i, resp=300) for i in range(3)])
        ratio = next(k for k in self.net()["kpis"] if k["id"] == "encoded_ratio")
        self.assertEqual(ratio["value"], 1.0)
        spec = next(c for c in self.net()["charts"] if c["id"] == "net_encoding")
        self.assertEqual(spec["series"][0]["points"][0][1], 1.0)

    def test_old_rows_have_no_ratio_and_say_why(self):
        self.store.insert_http_samples([http(self.run, self.t0 + i, resp=300, pre=None, enc=None, kind=None) for i in range(3)])
        data = self.net()
        ratio = next(k for k in data["kpis"] if k["id"] == "encoded_ratio")
        self.assertIsNone(ratio["value"])
        self.assertEqual(ratio["samples"], 0)
        self.assertIn("size before and after", ratio["reason"])
        self.assertEqual(self.table(data, "net_kinds")["rows"][0][:3], ["unclassified", 3, 0])
        self.assertIsNone(self.table(data, "net_kinds")["rows"][0][5])


class BytesPerTurnTests(TrafficFixture):
    def test_aggregate_ratio_excludes_dashboard_and_needs_a_denominator(self):
        self.store.insert_http_samples([http(self.run, self.t0, resp=1000), http(self.run, self.t0 + 1, resp=3000),
                                        http(self.run, self.t0 + 2, resp=99999, route=RouteGroup.DASHBOARD)])
        none = next(k for k in self.net()["kpis"] if k["id"] == "bytes_per_web_turn")
        self.assertIsNone(none["value"])
        self.assertEqual(none["reason"], "no web turn recorded")
        self.store.insert_turns([turn(self.run, self.t0 + 5), turn(self.run, self.t0 + 6, channel=TurnChannel.TELEGRAM)])
        data = self.net()
        kpi = next(k for k in data["kpis"] if k["id"] == "bytes_per_web_turn")
        self.assertEqual((kpi["value"], kpi["samples"]), (4000.0, 1))
        chart = next(c for c in data["charts"] if c["id"] == "net_bytes_turn")
        self.assertIn("not the cost of one message", chart["series"] and chart["subtitle"])
        self.assertEqual([y for _, y in chart["series"][0]["points"] if y is not None], [4000.0])

    def test_zero_turns_gives_null_points_not_zero_division(self):
        self.store.insert_http_samples([http(self.run, self.t0, resp=1000)])
        for chart in self.net()["charts"]:
            if chart["id"] == "net_bytes_turn":
                self.assertTrue(all(y is None for _, y in chart["series"][0]["points"]))


class ReadsAfterReplyTests(TrafficFixture):
    def test_percentiles_and_incomplete_windows(self):
        self.store.insert_http_samples([http(self.run, self.t0, resp=1)])
        self.store.insert_replies([ReplyRecord(self.run, self.t0 + i, i, 10) for i in range(10)])
        data = self.net()
        p50 = next(k for k in data["kpis"] if k["id"] == "reads_p50")
        self.assertEqual((p50["value"], p50["samples"]), (4, 10))
        chart = next(c for c in data["charts"] if c["id"] == "net_reads")
        self.assertIn("approximate", chart["title"])
        validate_chart(chart)

    def test_window_cut_by_a_stop_is_excluded(self):
        old = self.run
        self.store.insert_http_samples([http(old, self.t0, resp=1)])
        self.store.insert_replies([ReplyRecord(old, self.t0 + i, 2, 10) for i in range(6)] + [ReplyRecord(old, self.t0 + 100, 99, 10)])
        self.clock[0] = self.t0 + 103  # the run ended 3 s into the last window
        self.store.end_run(old, "clean")
        p95 = next(k for k in self.net()["kpis"] if k["id"] == "reads_p95")
        self.assertEqual((p95["value"], p95["samples"]), (2, 6))

    def test_few_samples_hide_p95_and_none_says_why(self):
        self.store.insert_http_samples([http(self.run, self.t0, resp=1)])
        data = self.net()
        self.assertEqual(next(k for k in data["kpis"] if k["id"] == "reads_p50")["reason"], "no complete reply window recorded")
        self.assertEqual(next(c for c in data["charts"] if c["id"] == "net_reads")["empty_reason"], "no complete reply window recorded")
        self.store.insert_replies([ReplyRecord(self.run, self.t0 + i, 1, 10) for i in range(3)])
        data = self.net()
        self.assertEqual(next(k for k in data["kpis"] if k["id"] == "reads_p50")["value"], 1)
        p95 = next(k for k in data["kpis"] if k["id"] == "reads_p95")
        self.assertIsNone(p95["value"])
        self.assertIn("fewer than 5", p95["reason"])

    def test_user_filter_does_not_change_network(self):
        self.store.insert_http_samples([http(self.run, self.t0, resp=1000)])
        self.store.insert_turns([turn(self.run, self.t0 + 5)])
        other = MetricsFilter.for_range("7d", "user-b", now=NOW)
        self.assertEqual(json.dumps(self.net(), sort_keys=True), json.dumps(self.net(other), sort_keys=True))


class OverviewTurnsTests(TrafficFixture):
    def test_turns_by_channel_and_distinct_users(self):
        self.store.insert_turns([turn(self.run, self.t0 + 1), turn(self.run, self.t0 + 2, "user-b"), turn(self.run, self.t0 + 3),
                                 turn(self.run, self.t0 + 4, channel=TurnChannel.TELEGRAM), turn(self.run, self.t0 + 5, "user-c", TurnChannel.DREAM)])
        self.store.insert_model_calls([call(self.run, self.t0 + 1), call(self.run, self.t0 + 2, user="user-b")])
        data = build_section(self.source, "overview", self.filters)
        kpis = {k["id"]: k for k in data["kpis"]}
        self.assertEqual((kpis["turns"]["value"], kpis["turn_users"]["value"]), (5, 3))
        spec = next(c["spec"] for c in data["charts"] if c["spec"]["id"] == "turns_by_channel")
        self.assertEqual({s["key"]: sum(y for _, y in s["points"]) for s in spec["series"]}, {"web": 3, "telegram": 1, "dream": 1})
        self.assertNotIn("presen", json.dumps(kpis["turn_users"]).lower())
        filtered = build_section(self.source, "overview", MetricsFilter.for_range("7d", "user-b", now=NOW))
        self.assertEqual({k["id"]: k["value"] for k in filtered["kpis"]}["turn_users"], 1)

    def test_zero_turns_say_so_instead_of_zero(self):
        self.store.insert_model_calls([call(self.run, self.t0 + 1)])
        data = build_section(self.source, "overview", self.filters)
        kpis = {k["id"]: k for k in data["kpis"]}
        self.assertIsNone(kpis["turns"]["value"])
        self.assertEqual(kpis["turns"]["reason"], "no turn recorded in this window")
        spec = next(c["spec"] for c in data["charts"] if c["spec"]["id"] == "turns_by_channel")
        self.assertEqual(spec["empty_reason"], "no turn recorded in this window")


class CompareTests(TrafficFixture):
    def test_ab_rows_carry_samples_and_no_fake_zero_division(self):
        a0, b0 = self.t0 - 86400 * 3, self.t0
        self.store.insert_http_samples([http(self.run, a0 + i, resp=1000, pre=2000, enc=ContentEncoding.GZIP) for i in range(4)]
                                       + [http(self.run, b0 + i, resp=500, pre=500) for i in range(2)])
        self.store.insert_turns([turn(self.run, b0 + 5)])
        from datetime import datetime, timezone
        wa = (datetime.fromtimestamp(a0, timezone.utc), datetime.fromtimestamp(a0, timezone.utc) + timedelta(hours=1))
        wb = (datetime.fromtimestamp(b0, timezone.utc), datetime.fromtimestamp(b0, timezone.utc) + timedelta(hours=1))
        out = self.source.network_compare(wa, wb)
        rows = {m["id"]: m for m in out["metrics"]}
        ratio = rows["encoded_ratio"]
        self.assertEqual((ratio["a"]["value"], ratio["b"]["value"], ratio["a"]["samples"], ratio["b"]["samples"]), (0.5, 1.0, 4, 2))
        turns = rows["bytes_per_web_turn"]
        self.assertIsNone(turns["a"]["value"])  # no web turn in A
        self.assertIsNone(turns["delta"])
        self.assertEqual(turns["reason"], "no web turn recorded")
        self.assertEqual(rows["web_turns"]["a"]["samples"], 0)
        self.assertIsNone(rows["reads_p50"]["a"]["value"])
        json.dumps(out)

    def test_ab_tables_are_per_window(self):
        a0 = self.t0 - 86400 * 2
        self.store.insert_http_samples([http(self.run, a0, template="/api/a"), http(self.run, self.t0, template="/api/b")])
        from datetime import datetime, timezone
        d = lambda t: datetime.fromtimestamp(t, timezone.utc)
        filters = MetricsFilter(None, d(a0), d(self.t0 + 3600), "day", windows=((d(a0), d(a0 + 3600)), (d(self.t0), d(self.t0 + 3600))))
        data = self.net(filters)
        ids = [t["id"] for t in data["tables"]]
        self.assertEqual(ids, ["net_routes_a", "net_kinds_a", "net_routes_b", "net_kinds_b"])
        self.assertEqual([r[0] for r in self.table(data, "net_routes_a")["rows"]], ["/api/a"])
        self.assertEqual(self.table(data, "net_routes_b")["window"], "B")


class BoundsTests(TrafficFixture):
    def test_points_stay_bounded_and_charts_validate(self):
        self.store.insert_http_samples([http(self.run, self.t0 + i * 60, resp=100) for i in range(300)])
        self.store.insert_turns([turn(self.run, self.t0 + i * 60) for i in range(300)])
        for rng in ("7d", "1y"):
            data = build_section(self.source, "network", MetricsFilter.for_range(rng, now=NOW))
            json.dumps(data)
            for chart in data["charts"]:
                validate_chart(chart["spec"])
                self.assertLessEqual(max((len(s["points"]) for s in chart["spec"]["series"]), default=0), 500)


class SpanishLabelTests(TrafficFixture):
    """Every fixed label the Overview and Network sections draw has a Spanish text (data names such as routes, roles and providers do not)."""

    def missing(self, section):
        es = messages("es")
        data = build_section(self.source, section, self.filters)
        found = [] if section == "network" else [k["label"] for k in data["kpis"]]  # the network page draws its own KPI cards
        for chart in data["charts"]:
            spec = chart["spec"]
            found += [spec["title"], spec.get("subtitle"), spec["y"].get("label") or spec["y"]["unit"]]
        for table in data["tables"]:
            found += [table["title"], *table["columns"]]
        return sorted({t for t in found if t and t not in es})

    def test_overview_and_network_labels_are_translated(self):
        rows = [http(self.run, self.t0 + i * 300, kind=kind) for i in range(20) for kind in TrafficKind]
        rows.append(http(self.run, self.t0 + 5, template=None, route=RouteGroup.OTHER, kind=None, pre=None, enc=None))
        self.store.insert_http_samples(rows)
        self.store.insert_turns([turn(self.run, self.t0 + i * 60) for i in range(30)])
        self.store.insert_model_calls([call(self.run, self.t0 + i * 600) for i in range(10)])
        for section in ("overview", "network"):
            with self.subTest(section):
                self.assertEqual(self.missing(section), [])

    def test_traffic_kinds_and_the_untemplated_route_are_translated(self):
        es = messages("es")
        for kind in (*(k.value for k in TrafficKind), "unclassified"):
            self.assertIn(kind, es)
        self.assertIn("(no route template: {route})", es)
        self.assertEqual(es["(no route template: {route})"].count("{route}"), 1)

    def test_subtitle_clauses_with_a_count_are_parameterized_in_spanish(self):
        es = messages("es")
        for clause in ("{count} calls without usage not counted", "showing the latest {count} points"):
            self.assertEqual(es[clause].count("{count}"), 1, clause)
        self.assertIn("Input plus output", es)
