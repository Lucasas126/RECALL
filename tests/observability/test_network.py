import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.observability.charts import validate_chart
from src.observability.dashboard import build_section
from src.observability.network import MAX_POINTS, StoreSource, choose_bucket_seconds
from src.observability.records import HttpMeasurement, HttpMethod, RouteGroup
from src.observability.source import NO_DATA, SECTIONS, MetricsFilter
from src.observability.store import ObservabilityStore, RunIdentity
from tests.permissions.test_permission_ui_api import UiApiFixture

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


def sample(run, at, route=RouteGroup.CHATS, status=200, resp=1000, dur=0.1, inc=False, stream=False):
    return HttpMeasurement(run, float(at), route, HttpMethod.GET, status, 10, resp, dur, inc, stream)


class StoreFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.clock = [NOW.timestamp() - 86400 * 6]
        self.store = ObservabilityStore(Path(tmp.name) / "obs" / "o.db", clock=lambda: self.clock[0])
        self.source = StoreSource(self.store)
        self.t0 = NOW.timestamp() - 86400

    def run_for(self, version="1.0.0", build="aaaaaaa"):
        ident = RunIdentity.create("web", version, build)
        self.store.start_run(ident)
        return ident.run_id

    def chart(self, data, cid):
        return next(c for c in data["charts"] if c["id"] == cid)

    def kpi(self, data, kid):
        return next(k for k in data["kpis"] if k["id"] == kid)


class NetworkSectionTests(StoreFixture):
    def test_registered_and_empty_store_says_so(self):
        self.assertIn("network", SECTIONS)
        data = build_section(self.source, "network", MetricsFilter.for_range("7d", now=NOW))
        self.assertEqual(data["charts"][0]["spec"]["empty_reason"], NO_DATA)
        other = build_section(self.source, "tokens", MetricsFilter.for_range("7d", now=NOW))
        self.assertEqual(other["charts"][0]["spec"]["empty_reason"], NO_DATA)

    def test_kpis_and_series(self):
        run = self.run_for()
        rows = [sample(run, self.t0 + i, resp=1000, dur=0.01 * (i + 1)) for i in range(10)]
        rows += [sample(run, self.t0 + 20, status=304, resp=0), sample(run, self.t0 + 21, status=500, resp=None, inc=True),
                 sample(run, self.t0 + 22, route=RouteGroup.DASHBOARD, resp=999_999)]
        rows += [sample(run, self.t0 + 30 + i, stream=True, dur=5.0 * (i + 1), resp=50) for i in range(3)]
        self.store.insert_http_samples(rows)
        data = self.source.network(MetricsFilter.for_range("7d", now=NOW))
        self.assertEqual(self.kpi(data, "response_bytes")["value"], 10_150)  # dashboard excluded
        self.assertEqual(self.kpi(data, "http_p50_ms")["value"], 60.0)
        self.assertEqual(self.kpi(data, "http_p95_ms")["value"], 100.0)  # nearest rank over 12 non-stream rows
        self.assertEqual(self.kpi(data, "stream_p50_ms")["value"], 10_000.0)
        self.assertIsNone(self.kpi(data, "stream_p95_ms")["value"])  # 3 samples
        self.assertIn("fewer than 5", self.kpi(data, "stream_p95_ms")["reason"])
        self.assertAlmostEqual(self.kpi(data, "incomplete_share")["value"], 100 / 15)
        self.assertAlmostEqual(self.kpi(data, "not_modified_share")["value"], 100 / 15)
        self.assertAlmostEqual(self.kpi(data, "error_rate")["value"], 100 / 15)
        self.assertEqual(self.kpi(data, "streams_finished")["value"], 3)
        ids = {k["id"] for k in data["kpis"]}
        self.assertFalse(ids & {"bytes_per_message", "bytes_per_idle_hour", "streams_open"})
        routes = {s["key"] for s in self.chart(data, "net_bytes_route")["series"]}
        self.assertNotIn("dashboard", routes)
        for spec in data["charts"]:
            validate_chart(spec)
        json.dumps(data)

    def test_dashboard_group_included_on_request(self):
        run = self.run_for()
        self.store.insert_http_samples([sample(run, self.t0, route=RouteGroup.DASHBOARD, resp=77)])
        data = StoreSource(self.store, include_dashboard=True).network(MetricsFilter.for_range("7d", now=NOW))
        self.assertEqual(self.kpi(data, "response_bytes")["value"], 77)

    def test_percentile_is_not_an_average_and_p95_gap_under_five(self):
        run = self.run_for()
        hour = self.t0 - self.t0 % 3600
        self.store.insert_http_samples([sample(run, hour + i, dur=d) for i, d in enumerate((0.1, 0.2, 0.9, 0.3))])
        data = self.source.network(MetricsFilter.for_range("7d", now=NOW))
        lat = {s["key"]: s["points"] for s in self.chart(data, "net_latency")["series"]}
        self.assertEqual(lat["p50"][0][1], 200.0)
        self.assertIsNone(lat["p95"][0][1])

    def test_unknown_bytes_stay_null(self):
        run = self.run_for()
        self.store.insert_http_samples([sample(run, self.t0, resp=None)])
        data = self.source.network(MetricsFilter.for_range("7d", now=NOW))
        self.assertIsNone(self.kpi(data, "response_bytes")["value"])

    def test_points_are_capped_for_every_range(self):
        run = self.run_for()
        self.store.insert_http_samples([sample(run, NOW.timestamp() - 3600 * 24 * 300 + i * 3600 * 7) for i in range(1000)])
        for key in ("7d", "30d", "90d", "1y"):
            data = self.source.network(MetricsFilter.for_range(key, now=NOW))
            for spec in data["charts"]:
                for series in spec["series"]:
                    self.assertLessEqual(len(series["points"]), MAX_POINTS)
        self.assertLessEqual(choose_bucket_seconds(365 * 86400) and 365 * 86400 / choose_bucket_seconds(365 * 86400), 400)

    def test_deployment_boundary_splits_a_bucket(self):
        old = self.run_for("1.0.0", "aaaaaaa")
        self.clock[0] += 3600
        new = self.run_for("1.1.0", "bbbbbbb")
        hour = (NOW.timestamp() - 86400) // 3600 * 3600
        self.store.insert_http_samples([sample(old, hour + 10, resp=100), sample(new, hour + 20, resp=300)])
        data = self.source.network(MetricsFilter.for_range("7d", now=NOW))
        total = self.chart(data, "net_samples")["series"][0]["points"]
        self.assertEqual([p[1] for p in total], [1, 1])  # one point per build, never mixed
        self.assertTrue(self.chart(data, "net_samples")["markers"])
        self.assertIn("1.1.0", self.chart(data, "net_samples")["markers"][-1]["label"])


class CompareTests(StoreFixture):
    def test_windows_deltas_percent_and_null_rules(self):
        old = self.run_for("1.0.0", "aaaaaaa")
        self.clock[0] += 86400
        new = self.run_for("1.1.0", "bbbbbbb")
        a0 = NOW - timedelta(days=2)
        b0 = NOW - timedelta(days=1)
        self.store.insert_http_samples([sample(old, a0.timestamp() + i, resp=100) for i in range(10)])
        self.store.insert_http_samples([sample(new, b0.timestamp() + i, resp=150) for i in range(10)])
        out = self.source.network_compare((a0, a0 + timedelta(hours=1)), (b0, b0 + timedelta(hours=1)))
        rows = {m["id"]: m for m in out["metrics"]}
        self.assertEqual(rows["response_bytes"]["a"]["value"], 1000)
        self.assertEqual(rows["response_bytes"]["delta"], 500)
        self.assertEqual(rows["response_bytes"]["percent"], 50.0)
        self.assertEqual(rows["bytes_per_request"]["delta"], 50)
        self.assertEqual(out["windows"]["a"]["samples"], 10)
        self.assertEqual(out["windows"]["b"]["builds"][0]["build"], "bbbbbbb")
        self.assertEqual(out["windows"]["a"]["coverage"]["hours"], 1)
        self.assertEqual(out["windows"]["a"]["coverage"]["share"], 1.0)
        self.assertFalse(set(rows) & {"bytes_per_message", "bytes_per_idle_hour"})
        # error rate zero in A: percent is null, delta stays
        self.store.insert_http_samples([sample(new, b0.timestamp() + 50, status=500)])
        out = self.source.network_compare((a0, a0 + timedelta(hours=1)), (b0, b0 + timedelta(hours=1)))
        rate = {m["id"]: m for m in out["metrics"]}["error_rate"]
        self.assertEqual(rate["a"]["value"], 0.0)
        self.assertIsNone(rate["percent"])
        self.assertIsNotNone(rate["delta"])

    def test_empty_window_is_null_and_bad_window_rejected(self):
        a0 = NOW - timedelta(days=3)
        out = self.source.network_compare((a0, a0 + timedelta(hours=1)), (a0, a0 + timedelta(hours=2)))
        rows = {m["id"]: m for m in out["metrics"]}
        self.assertIsNone(rows["response_bytes"]["delta"])
        self.assertEqual(out["windows"]["a"]["samples"], 0)
        self.assertEqual(out["windows"]["a"]["coverage"]["hours_with_samples"], 0)
        with self.assertRaises(ValueError):
            self.source.network_compare((a0, a0), (a0, a0 + timedelta(hours=1)))
        with self.assertRaises(ValueError):
            self.source.network_compare((a0.replace(tzinfo=None), a0 + timedelta(hours=1)), (a0, a0 + timedelta(hours=1)))

    def test_window_end_is_exclusive(self):
        run = self.run_for()
        a0 = NOW - timedelta(days=1)
        self.store.insert_http_samples([sample(run, a0.timestamp()), sample(run, a0.timestamp() + 3600)])
        out = self.source.network_compare((a0, a0 + timedelta(hours=1)), (a0, a0 + timedelta(hours=2)))
        self.assertEqual((out["windows"]["a"]["samples"], out["windows"]["b"]["samples"]), (1, 2))

    def test_reader_cannot_write(self):
        import sqlite3
        with self.store.reader() as conn, self.assertRaises(sqlite3.OperationalError):
            conn.execute("DELETE FROM http_samples")


class NetworkApiTests(UiApiFixture):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = ObservabilityStore(Path(tmp.name) / "obs" / "o.db")
        ident = RunIdentity.create("web", "1.0.0", "aaaaaaa")
        store.start_run(ident)
        now = datetime.now(timezone.utc).timestamp()
        store.insert_http_samples([sample(ident.run_id, now - 3600 + i) for i in range(6)])
        self.service.metrics_source = StoreSource(store)

    def test_admin_only_and_etag(self):
        self.assertEqual(self.anonymous.get("/api/admin/dashboard/network").status_code, 401)
        self.assertGreaterEqual(self.operator.get("/api/admin/dashboard/network").status_code, 400)
        first = self.admin.get("/api/admin/dashboard/network?range=7d")
        self.assertEqual(first.status_code, 200)
        etag = first.headers["etag"]
        self.assertEqual(first.json()["section"], "network")
        again = self.admin.get("/api/admin/dashboard/network?range=7d", headers={"If-None-Match": etag})
        self.assertEqual((again.status_code, again.content), (304, b""))
        other = self.admin.get("/api/admin/dashboard/network?range=30d", headers={"If-None-Match": etag})
        self.assertEqual(other.status_code, 200)

    def test_compare_endpoint(self):
        url = "/api/admin/dashboard/network/compare"
        q = "?a_start=2026-01-01T00:00:00&a_end=2026-01-01T01:00:00&b_start=2026-01-02T00:00:00Z&b_end=2026-01-02T01:00:00Z"
        self.assertGreaterEqual(self.operator.get(url + q).status_code, 400)
        body = self.admin.get(url + q).json()
        self.assertEqual(set(body), {"windows", "metrics"})
        self.assertEqual(self.admin.get(url + "?a_start=x&a_end=y&b_start=x&b_end=y").status_code, 400)
        bad = q.replace("T01:00:00&b_start", "T00:00:00&b_start")
        self.assertEqual(self.admin.get(url + bad).status_code, 400)


if __name__ == "__main__":
    unittest.main()


class NetworkApiTests(UiApiFixture):
    """The network section through the web API: explicit windows, ETag and the admin gate."""

    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ObservabilityStore(Path(tmp.name) / "o.db")
        ident = RunIdentity.create("web", "1.0.0", "aaaaaaa")
        self.store.start_run(ident)
        self.t0 = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=1)
        self.store.insert_http_samples([sample(ident.run_id, self.t0.timestamp() + i, resp=100 * (i + 1)) for i in range(20)])
        self.service.metrics_source = StoreSource(self.store)
        self.url = "/api/admin/dashboard/network?start={}&end={}".format(
            (self.t0 - timedelta(days=1)).isoformat().replace("+00:00", "Z"), (self.t0 + timedelta(days=1)).isoformat().replace("+00:00", "Z"))

    def test_window_returns_the_four_ui_charts_and_etag_gives_304(self):
        res = self.admin.get(self.url)
        self.assertEqual(res.status_code, 200)
        ids = [c["spec"]["id"] for c in res.json()["charts"]]
        for wanted in ("net_bytes_request", "net_requests", "net_latency", "net_rss"):
            self.assertIn(wanted, ids)
        rss = next(c for c in res.json()["charts"] if c["spec"]["id"] == "net_rss")
        self.assertEqual(rss["spec"]["series"], [])
        self.assertIn("no process samples", rss["spec"]["empty_reason"])
        again = self.admin.get(self.url, headers={"If-None-Match": res.headers["ETag"]})
        self.assertEqual(again.status_code, 304)

    def test_compare_has_etag_too(self):
        lo, mid, hi = (self.t0 + timedelta(days=d) for d in (-2, 0, 1))
        url = "/api/admin/dashboard/network/compare?" + "&".join(f"{k}={v.isoformat().replace('+00:00', 'Z')}" for k, v in
              (("a_start", lo), ("a_end", mid), ("b_start", mid), ("b_end", hi)))
        res = self.admin.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.admin.get(url, headers={"If-None-Match": res.headers["ETag"]}).status_code, 304)

    def test_half_or_reversed_windows_are_client_errors(self):
        for query in ("start=2026-12-01T00:00:00Z", "start=2026-12-02T00:00:00Z&end=2026-12-01T00:00:00Z"):
            self.assertEqual(self.admin.get(f"/api/admin/dashboard/network?{query}").status_code, 400, query)

    def test_only_administrators_read_it(self):
        for url in (self.url, "/api/admin/dashboard/network/compare?a_start=2026-12-01&a_end=2026-12-02&b_start=2026-12-02&b_end=2026-12-03"):
            self.assertEqual(self.operator.get(url).status_code, 403)
            self.assertEqual(self.anonymous.get(url).status_code, 401)

    def test_runtime_wires_the_store_source_for_the_network_section_only(self):
        from src.observability.source import NullSource
        from src.observability.sessions import SessionTracker
        from src.web.app import create_app

        class Runtime:
            """The contract create_app reads: store, run_id, process_sample_s, sessions, start/stop/record."""
            store = self.store
            run_id = "r"
            process_sample_s = 60
            sessions = SessionTracker("r", lambda record: True)

            def start(self): return False
            def stop(self): pass
            def record(self, sample): return False

        self.service.metrics_source = NullSource()
        create_app(self.service, observability=Runtime())
        self.assertIsInstance(self.service.metrics_source, StoreSource)
        self.assertEqual(self.admin.get("/api/admin/dashboard/tokens?range=7d").json()["charts"][0]["spec"]["empty_reason"], NO_DATA)

    def test_disabled_runtime_wires_nothing(self):
        from src.observability.source import NullSource
        from src.web.app import create_app

        self.service.metrics_source = NullSource()
        app = create_app(self.service, observability=None)
        self.assertIsInstance(self.service.metrics_source, NullSource)
        self.assertNotIn("HttpCounterMiddleware", [m.cls.__name__ for m in app.user_middleware])


class NetworkChartPolishTests(StoreFixture):
    def make(self):
        old = self.run_for("1.0.0", "aaaaaaa")
        self.clock[0] += 3 * 86400
        new = self.run_for("1.1.0", "bbbbbbb")
        rows = []
        for i in range(0, 6 * 86400, 600):
            rows.append(sample(old if i < 3 * 86400 else new, NOW.timestamp() - 7 * 86400 + i, resp=100))
        self.store.insert_http_samples(rows)

    def test_markers_are_deployments_only_and_unique_per_chart(self):
        self.make()
        data = self.source.network(MetricsFilter.for_range("30d", now=NOW))
        for chart in data["charts"]:
            keys = [(m["at"], m["label"]) for m in chart["markers"]]
            self.assertEqual(len(keys), len(set(keys)), chart["id"])
            self.assertTrue(all(m["kind"] in ("release", "restart", "rollback") for m in chart["markers"]))

    def test_requests_chart_is_a_rate_in_req_per_minute(self):
        self.make()
        chart = self.chart(self.source.network(MetricsFilter.for_range("7d", now=NOW)), "net_requests")
        self.assertEqual((chart["y"]["unit"], chart["y"]["label"]), ("rate", "req/min"))

    def test_rss_card_without_samples_says_so(self):
        self.make()
        self.assertIn("no process samples", self.chart(self.source.network(MetricsFilter.for_range("7d", now=NOW)), "net_rss")["empty_reason"])

    def windows(self):
        a = (NOW - timedelta(days=7), NOW - timedelta(days=4))
        b = (NOW - timedelta(days=4), NOW - timedelta(days=1))
        return a, b

    def test_two_windows_give_bands_and_overlay_shifts_b_onto_a(self):
        self.make()
        a, b = self.windows()
        base = MetricsFilter(None, a[0], b[1], "day", windows=(a, b))
        data = self.source.network(base)
        req = self.chart(data, "net_requests")
        self.assertEqual([x["label"] for x in req["bands"]], ["A", "B"])
        over = self.source.network(MetricsFilter(None, a[0], b[1], "day", windows=(a, b), overlay=True))
        req = self.chart(over, "net_requests")
        self.assertEqual([s["label"] for s in req["series"]], ["Requests A", "Requests B"])
        self.assertEqual(req["x"]["relative"], "day")
        for s in req["series"]:  # offsets from each window's end: all in [-3d, 0]
            xs = [datetime.fromisoformat(x).timestamp() for x, _ in s["points"]]
            self.assertTrue(-3 * 86400 - 600 <= min(xs) and max(xs) <= 0, s["label"])
        lat = self.chart(over, "net_latency")
        self.assertEqual([s["label"] for s in lat["series"]], ["p95 A", "p95 B"])
        self.assertTrue(all(m["label"][:3] in ("A: ", "B: ") for m in req["markers"]))
        self.assertFalse(req.get("bands"))


class SplitBucketTests(StoreFixture):
    def test_mid_bucket_deployment_keeps_the_rate_constant_and_breaks_the_line(self):
        old = self.run_for("1.0.0", "aaaaaaa")
        self.clock[0] += 3600
        new = self.run_for("1.1.0", "bbbbbbb")
        hour = (NOW.timestamp() - 86400) // 3600 * 3600
        # one request every 10 s (6 per minute) over two hours; the new build takes over 15 minutes into the second half hour
        rows = [sample(old if t < hour + 2700 else new, t) for t in range(int(hour), int(hour) + 7200, 10)]
        self.store.insert_http_samples(rows)
        chart = self.chart(self.source.network(MetricsFilter.for_range("7d", now=NOW)), "net_requests")
        points = chart["series"][0]["points"]
        values = [y for _, y in points if y is not None]
        self.assertTrue(values)
        for value in values:
            self.assertAlmostEqual(value, 6.0, delta=0.2)
        self.assertIn(None, [y for _, y in points])  # the segment across the split is not drawn


class MarkerPayloadTests(StoreFixture):
    def test_markers_carry_kind_version_build_and_merged_roles(self):
        first = self.run_for("1.0.0", "aaaaaaa")
        self.clock[0] += 3600
        self.store.start_run(RunIdentity.create("web", "1.1.0", "bbbbbbb"))
        self.clock[0] += 3600
        self.store.start_run(RunIdentity.create("web", "1.1.0", "bbbbbbb"))  # same build again: a restart
        self.store.insert_http_samples([sample(first, self.clock[0] - 7000 + i) for i in range(10)])
        data = self.source.network(MetricsFilter.for_range("7d", now=datetime.fromtimestamp(self.clock[0] + 600, timezone.utc)))
        marks = self.chart(data, "net_requests")["markers"]
        self.assertEqual([m["info"]["run_kind"] for m in marks], ["first", "deploy", "restart"])
        deploy = marks[1]
        self.assertEqual((deploy["kind"], deploy["info"]["version"], deploy["info"]["build"]), ("release", "1.1.0", "bbbbbbb"))
        self.assertEqual(deploy["info"]["roles"], ["web"])  # the roles that start together are listed on one marker
        self.assertEqual(marks[2]["kind"], "restart")
