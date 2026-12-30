"""The one-scan network section gives exactly what the per-query version gave, on a seeded fixture with edge cases."""
import math
import random
import unittest
from datetime import datetime, timezone

from src.observability.buckets import choose_bucket_seconds, rank
from src.observability.network import _FROM, _Scan, _covered_hours
from src.observability.records import ContentEncoding, HttpMeasurement, HttpMethod, RouteGroup, TrafficKind
from src.observability.traffic import PAIRED_COLUMNS, kind_table, route_table
from tests.observability.test_network import StoreFixture

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc).timestamp()
DAY = 86400
SUMS = ("n", "bytes", "nb", "inc", "n304", "n4", "n5", "ns", "pn", "pre", "sent")


def reference_percentiles(conn, params: dict, by_bucket: bool) -> dict:
    """The queries the section used before the single scan: window functions inside SQL."""
    part, sel = ("b, dep, st", "b, dep, st") if by_bucket else ("st", "-1 AS b, -1 AS dep, st")
    cur = conn.execute(
        "WITH base AS (SELECT CAST((s.at - :origin) / :size AS INTEGER) AS b, COALESCE(r.deployment_id, 0) AS dep,"
        f" s.stream AS st, s.duration_s AS d{_FROM}),"
        f" ranked AS (SELECT b, dep, st, d, row_number() OVER (PARTITION BY {part} ORDER BY d) AS rn,"
        f" count(*) OVER (PARTITION BY {part}) AS cnt FROM base)"
        f" SELECT {sel}, cnt, rn, d FROM ranked WHERE rn IN ((cnt * 50 + 99) / 100, (cnt * 95 + 99) / 100)", params)
    out: dict = {}
    for b, dep, st, cnt, rn, d in cur.fetchall():
        entry = out.setdefault((b, dep, st), {"n": cnt})
        for pct in (50, 95):
            if rn == rank(cnt, pct):
                entry[pct] = d
    return out


def reference_aggregate(conn, params: dict, keys: str) -> dict:
    cur = conn.execute(
        "SELECT CAST((s.at - :origin) / :size AS INTEGER) AS b, COALESCE(r.deployment_id, 0) AS dep, s.route AS route,"
        " s.stream AS st, count(*) AS n, total(s.response_bytes) AS bytes, count(s.response_bytes) AS nb,"
        " total(s.incomplete) AS inc, total(s.status = 304) AS n304, total(s.status >= 400 AND s.status < 500) AS n4,"
        " total(s.status >= 500) AS n5, count(s.status) AS ns," + PAIRED_COLUMNS + " min(s.at) AS first_at" + _FROM
        + " GROUP BY b, dep, route, st", params)
    names = [c[0] for c in cur.description]
    return {tuple(row[i] for i in range(4)): dict(zip(names, row)) for row in cur.fetchall()}


def reference_hours(conn, params: dict) -> int:
    return conn.execute("SELECT count(DISTINCT CAST(s.at / 3600 AS INTEGER))" + _FROM, params).fetchone()[0]


class ScanIdentityTests(StoreFixture):
    def seed(self, rows: int = 600) -> None:
        rng = random.Random(7)
        runs = [self.run_for("1.0.0", "aaaaaaa"), self.run_for("1.1.0", "bbbbbbb")]
        routes = list(RouteGroup)
        samples = []
        for i in range(rows):
            at = NOW - rng.uniform(0, 40 * DAY)
            if i % 50 == 0:  # exact edges of the 7 day window and of whole hours
                at = float(math.floor((NOW - 7 * DAY) / 3600) * 3600)
            known = rng.random() > 0.2
            samples.append(HttpMeasurement(
                runs[0] if at < NOW - 20 * DAY else runs[1], at, rng.choice(routes), HttpMethod.GET,
                rng.choice([200, 200, 304, 404, 500, None]), 10, rng.randint(0, 5000) if known else None,
                round(rng.choice([0.01, 0.02, 0.02, 0.5, 1.5, rng.random()]), 4), rng.random() < 0.1, rng.random() < 0.15,
                rng.choice([None, "/api/a", "/api/b/{id}", "/static/{path}"]),
                rng.choice([None, ContentEncoding.GZIP, ContentEncoding.IDENTITY]),
                rng.randint(0, 9000) if known and rng.random() > 0.3 else None,
                rng.choice([None, TrafficKind.API, TrafficKind.STATIC, TrafficKind.SSE])))
        self.store.insert_http_samples(samples)

    def test_scan_matches_the_per_query_version(self):
        self.seed()
        for days in (1, 7, 30, 90):
            for include in (0, 1):
                start, end = float(math.floor((NOW - days * DAY) / 60) * 60), float(NOW)
                size = choose_bucket_seconds(end - start)
                origin = math.floor(start / size) * size
                for params in ({"start": start, "end": end, "size": size, "origin": origin, "all": include},
                               {"start": start, "end": end, "size": end - start, "origin": start, "all": include}):
                    with self.subTest(days=days, include=include, size=params["size"]), self.store.reader() as conn:
                        scan = _Scan(conn, params)
                        self.assertEqual(scan.by_bucket(), reference_percentiles(conn, params, True))
                        self.assertEqual(scan.window(), reference_percentiles(conn, {**params, "size": end - start, "origin": start}, False))
                        self.assertEqual(_covered_hours(conn, params), reference_hours(conn, params))
                        self.assertEqual(scan.route_table(), route_table(conn, params))
                        self.assertEqual(scan.kind_table(), kind_table(conn, params))
                        ref = reference_aggregate(conn, params, "")
                        got: dict = {}
                        for r in scan.rows:  # fold the finer groups back to bucket, build, route and stream flag
                            acc = got.setdefault((r["b"], r["dep"], r["route"], r["st"]), dict.fromkeys(SUMS, 0))
                            for k in SUMS:
                                acc[k] += r[k]
                            acc["first_at"] = min(acc.get("first_at", math.inf), r["first_at"])
                        self.assertEqual(got.keys(), ref.keys())
                        for key, row in ref.items():
                            for k, v in got[key].items():
                                self.assertEqual(v, row[k], (key, k))

    def test_empty_window_has_no_rows_and_no_hours(self):
        self.seed(20)
        start, end = NOW + DAY, NOW + 2 * DAY
        params = {"start": start, "end": end, "size": 3600, "origin": start, "all": 0}
        with self.store.reader() as conn:
            scan = _Scan(conn, params)
            self.assertEqual((scan.rows, scan.by_bucket(), scan.window()), ([], {}, {}))
            self.assertEqual(_covered_hours(conn, params), 0)
            self.assertEqual(scan.route_table(), route_table(conn, params))
            self.assertEqual(scan.kind_table(), kind_table(conn, params))

    def test_sample_on_the_end_edge_is_left_out_and_on_the_start_edge_is_in(self):
        run = self.run_for()
        start, end = 7200.0, 14400.0
        self.store.insert_http_samples([HttpMeasurement(run, at, RouteGroup.CHATS, HttpMethod.GET, 200, 1, 1, 0.1) for at in (start, end - 1, end)])
        params = {"start": start, "end": end, "size": 3600, "origin": start, "all": 0}
        with self.store.reader() as conn:
            self.assertEqual(sum(r["n"] for r in _Scan(conn, params).rows), 2)
            self.assertEqual(_covered_hours(conn, params), reference_hours(conn, params))


if __name__ == "__main__":
    unittest.main()
