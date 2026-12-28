"""A metric is implemented with real data or it is not in the payload: no section may carry a not-instrumented placeholder."""
import json
import unittest

from src.observability.dashboard import build_section
from src.observability.records import HttpMeasurement, HttpMethod, ProcessSample, RouteGroup
from src.observability.source import SECTIONS, MetricsFilter
from src.observability.store import RunIdentity
from tests.observability.test_calls import NOW, T0, CallsFixture, call

FORBIDDEN = ("not instrumented", "not recorded", "not timed", "not derivable", "denominator")


class PlaceholderGuardTests(CallsFixture):
    def populate(self):
        old = self.run_for("1.0.0", "aaaaaaa")
        self.clock[0] = T0 + 3600
        new = self.run_for("1.1.0", "bbbbbbb")
        self.clock[0] = T0 + 7200
        self.insert(*[call(new, T0 + 100 + i, ttft=120) for i in range(8)])
        self.store.insert_http_samples([HttpMeasurement(new, T0 + 100 + i, RouteGroup.CHATS, HttpMethod.GET, 200, 10, 900, 0.05, False, False)
                                        for i in range(8)])
        self.store.insert_process_samples([ProcessSample(new, T0 + 60 * i, 50_000_000, 3.0, 4, 10) for i in range(3)])
        self.store.end_run(old, "clean")

    def strings(self, data):
        for kpi in data["kpis"]:
            yield f"kpi {kpi['id']}", str(kpi.get("reason") or "")
        for chart in data["charts"]:
            spec = chart["spec"]
            yield f"chart {spec['id']}", " ".join(str(spec.get(k) or "") for k in ("empty_reason", "subtitle"))
        for table in data["tables"]:
            yield f"table {table['id']}", str(table["title"])

    def check(self, label):
        for section in SECTIONS:
            data = build_section(self.source, section, self.filters)
            json.dumps(data)
            for where, text in self.strings(data):
                for word in FORBIDDEN:
                    self.assertNotIn(word, text.lower(), f"{label} {section} {where}")

    def test_no_section_says_it_is_not_instrumented_with_data(self):
        self.populate()
        self.check("populated")

    def test_no_section_says_it_is_not_instrumented_when_empty(self):
        self.check("empty")

    def test_removed_placeholders_are_gone(self):
        self.populate()
        net = {k["id"] for k in self.source.network(self.filters)["kpis"]}
        self.assertFalse(net & {"streams_open", "bytes_per_message", "bytes_per_idle_hour"})
        self.assertNotIn("chats", {k["id"] for k in self.source.overview(self.filters)["kpis"]})


class DeploymentsTests(CallsFixture):
    def test_empty_store_keeps_the_empty_state(self):
        data = build_section(self.source, "deployments", self.filters)
        self.assertEqual(data["tables"], [])
        self.assertTrue(data["charts"][0]["spec"]["empty_reason"])

    def test_builds_runs_per_role_and_unexpected_stops(self):
        self.clock[0] = T0
        first = self.run_for("1.0.0", "aaaaaaa")
        self.clock[0] = T0 + 3600
        web2 = self.run_for("1.1.0", "bbbbbbb")
        ident = RunIdentity.create("worker", "1.1.0", "bbbbbbb")
        self.store.start_run(ident)
        data = self.source.deployments(self.filters)
        table = {t["id"]: t for t in data["tables"]}
        rows = table["deployments"]["rows"]
        self.assertEqual([r[0] for r in rows], ["1.1.0", "1.0.0"])  # newest first
        self.assertEqual(rows[0][4], "web 1, worker 1")
        self.assertEqual(rows[1][5], 1)  # the first run never ended and a newer run of its role followed
        self.assertEqual(len(table["runs"]["rows"]), 3)
        kpis = {k["id"]: k["value"] for k in data["kpis"]}
        self.assertEqual((kpis["deployments"], kpis["runs"], kpis["unexpected_stops"]), (2, 3, 1))
        self.assertNotEqual(first, web2)
