import json
import unittest

from src.observability.charts import validate_chart
from src.observability.dashboard import build_section
from src.observability.source import NO_DATA, SECTIONS, MetricsFilter, NullSource
from tests.permissions.test_permission_ui_api import UiApiFixture
from tests.support.observability_fixtures import SyntheticSource


class SourceTests(unittest.TestCase):
    def test_null_source_is_empty_with_reason_for_every_section(self):
        for section in SECTIONS:
            with self.subTest(section):
                data = build_section(NullSource(), section, MetricsFilter.for_range("7d"))
                self.assertEqual(data["kpis"], [])
                for chart in data["charts"]:
                    self.assertEqual(chart["spec"]["empty_reason"], NO_DATA)
                    self.assertIn(NO_DATA, chart["svg"])

    def test_synthetic_specs_are_valid_and_deterministic(self):
        filters = MetricsFilter.for_range("30d", "user-a")
        for section in SECTIONS:
            first, second = getattr(SyntheticSource(1), section)(filters), getattr(SyntheticSource(1), section)(filters)
            self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))
            for spec in first["charts"]:
                validate_chart(spec)

    def test_bad_range_and_section(self):
        with self.assertRaises(ValueError):
            MetricsFilter.for_range("2d")
        with self.assertRaises(ValueError):
            build_section(NullSource(), "nope", MetricsFilter.for_range("7d"))


class DashboardApiTests(UiApiFixture):
    def test_admin_gets_empty_state_by_default(self):
        body = self.admin.get("/api/admin/dashboard/overview?range=7d").json()
        self.assertEqual(body["filters"]["bucket"], "day")
        self.assertEqual(body["charts"][0]["spec"]["empty_reason"], NO_DATA)

    def test_admin_gets_synthetic_data(self):
        self.service.metrics_source = SyntheticSource(3)
        body = self.admin.get("/api/admin/dashboard/tokens?range=90d&user=user-b&theme=light").json()
        self.assertEqual(body["filters"]["user"], "user-b")
        self.assertEqual(body["filters"]["bucket"], "week")
        self.assertEqual(len(body["charts"]), 4)
        self.assertTrue(all(c["svg"].lstrip().startswith("<svg") for c in body["charts"]))
        overview = self.admin.get("/api/admin/dashboard/overview").json()
        self.assertEqual(overview["kpis"][0]["text"][-1], "M")

    def test_non_admin_and_anonymous_are_refused(self):
        for section in SECTIONS:
            with self.subTest(section):
                self.assertEqual(self.operator.get(f"/api/admin/dashboard/{section}").status_code, 403)
                self.assertEqual(self.anonymous.get(f"/api/admin/dashboard/{section}").status_code, 401)

    def test_bad_input_is_a_client_error(self):
        for url in ("/api/admin/dashboard/nope", "/api/admin/dashboard/overview?range=3d", "/api/admin/dashboard/overview?theme=pink"):
            with self.subTest(url):
                self.assertEqual(self.admin.get(url).status_code, 400)


if __name__ == "__main__":
    unittest.main()
