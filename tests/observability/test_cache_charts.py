import json
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path

from src.observability.charts import validate_chart
from src.observability.dashboard import build_section
from src.observability.records import CacheBasis, CacheClass, CacheStep, CallFunction, CallOutcome, ModelCallRecord, ModelProvider
from src.observability.network import StoreSource
from src.observability.store import ObservabilityStore, RunIdentity
from tests.observability.test_calls import CallsFixture, T0
from tests.permissions.test_permission_ui_api import UiApiFixture

P = ModelProvider
RW, PX = CacheBasis.READ_WRITE, CacheBasis.INPUT_PROXY


def chat(run, at, prov, model, tin=1000, cached=None, write=None, cls=None, prior=None, basis=None, outcome=CallOutcome.OK,
         step=None, user="user-a", fn=CallFunction.CHAT_TURN):
    step = step or (CacheStep.TOOL_FOLLOWUP if cls else None)
    return ModelCallRecord(run, float(at), user, fn, prov, model, outcome, 900, tin, 10, cached, None, None, None, "TimeoutError" if outcome is CallOutcome.ERROR else None,
                           cache_write_tokens=write, cache_prior_tokens=prior, cache_basis=basis, cache_class=cls, cache_step=step)


def comp(run, at, prov, model, cached, prior, basis=RW, tin=1000, **kw):
    return chat(run, at, prov, model, tin=tin, cached=cached, write=5, cls=CacheClass.COMPARABLE, prior=prior, basis=basis, **kw)


class CacheFixture(CallsFixture):
    def data(self, filters=None, variant="model"):
        return self.section("tokens", replace(filters or self.filters, variant=variant))

    @staticmethod
    def row(data, table, provider, model):
        t = next(t for t in data["tables"] if t["id"] == table)
        return dict(zip(t["columns"], next(r for r in t["rows"] if r[0] == provider and r[1] == model)))


class PairTests(CacheFixture):
    def test_same_model_on_two_providers_and_two_models_on_one_provider(self):
        run = self.run_for()
        self.insert(
            chat(run, T0, P.CLAUDE_SUBSCRIPTION, "sonnet-x", cached=900), chat(run, T0 + 1, P.OPENROUTER, "sonnet-x", cached=100),
            chat(run, T0 + 2, P.OPENROUTER, "other-y", cached=500), chat(run, T0 + 3, P.OPENROUTER, None, cached=None),
            chat(run, T0 + 4, P.CLAUDE_SUBSCRIPTION, None, cached=None))
        data = self.data()
        keys = [s["key"] for s in self.chart(data, "tokens_provider_model")["series"]]
        labels = [s["label"] for s in self.chart(data, "tokens_provider_model")["series"]]
        self.assertEqual(len(keys), 5)
        self.assertEqual(len(set(keys)), 5)
        self.assertEqual(len(set(labels)), 5)
        self.assertIn("Anthropic \u00b7 sonnet-x", labels)
        self.assertIn("OpenRouter \u00b7 sonnet-x", labels)
        self.assertIn("OpenRouter \u00b7 model not recorded", labels)
        self.assertIn("Anthropic \u00b7 model not recorded", labels)
        self.assertEqual(self.row(data, "cache_breakdown", "Anthropic", "sonnet-x")["Reuse"], "90.0%")
        self.assertEqual(self.row(data, "cache_breakdown", "OpenRouter", "sonnet-x")["Reuse"], "10.0%")
        self.assertEqual(self.row(data, "cache_breakdown", "OpenRouter", "other-y")["Reuse"], "50.0%")

    def test_unreported_cache_is_null_not_zero(self):
        run = self.run_for()
        self.insert(chat(run, T0, P.OPENROUTER, "m1", cached=None), chat(run, T0 + 1, P.OPENROUTER, "m1", cached=None, tin=None))
        data = self.data()
        r = self.row(data, "cache_breakdown", "OpenRouter", "m1")
        self.assertIsNone(r["Reuse"])
        self.assertIsNone(r["Cache read tokens"])
        self.assertIsNone(r["Estimated retention"])
        self.assertIsNone(r["Comparable calls"])
        self.assertIsNone(r["Full losses"])
        self.assertEqual(r["Calls without cache read"], 2)
        for kid in ("cache_reuse", "cache_retention", "cache_full_losses", "cache_comparable", "cache_write_tokens"):
            self.assertIsNone(self.kpi(data, kid)["value"], kid)
            self.assertIn("reason", self.kpi(data, kid))
        self.assertTrue(self.chart(data, "cache_reuse_model")["empty_reason"])


class AggregationTests(CacheFixture):
    def test_reuse_is_weighted_over_matched_successful_calls_only(self):
        run = self.run_for()
        self.insert(
            chat(run, T0, P.OPENROUTER, "m", tin=1000, cached=500), chat(run, T0 + 1, P.OPENROUTER, "m", tin=9000, cached=9000),
            chat(run, T0 + 2, P.OPENROUTER, "m", tin=5000, cached=None),  # input without read: not matched
            chat(run, T0 + 3, P.OPENROUTER, "m", tin=7000, cached=7000, outcome=CallOutcome.ERROR),  # failed: excluded
            chat(run, T0 + 4, P.OPENROUTER, "m", tin=7000, cached=7000, fn=CallFunction.TITLE))  # not a chat turn
        data = self.data()
        self.assertAlmostEqual(self.kpi(data, "cache_reuse")["value"], 9500 / 10000 * 100)
        self.assertEqual(self.kpi(data, "cache_reuse")["samples"], 2)

    def test_weighted_retention_and_losses(self):
        run = self.run_for()
        self.insert(
            comp(run, T0, P.CLAUDE_SUBSCRIPTION, "s", cached=1000, prior=1000),    # 100%
            comp(run, T0 + 1, P.CLAUDE_SUBSCRIPTION, "s", cached=0, prior=1000),   # full loss
            comp(run, T0 + 2, P.CLAUDE_SUBSCRIPTION, "s", cached=600, prior=1000),  # partial
            comp(run, T0 + 3, P.CLAUDE_SUBSCRIPTION, "s", cached=2000, prior=1000),  # above 100: capped in the sum
            comp(run, T0 + 4, P.CLAUDE_SUBSCRIPTION, "s", cached=990, prior=1000),  # 99%: bin 4, not a loss
            comp(run, T0 + 5, P.CLAUDE_SUBSCRIPTION, "s", cached=950, prior=1000),  # exactly 95%: bin 3, not partial
            comp(run, T0 + 6, P.CLAUDE_SUBSCRIPTION, "s", cached=500, prior=1000, outcome=CallOutcome.ERROR),  # failed: out
            chat(run, T0 + 7, P.CLAUDE_SUBSCRIPTION, "s", cached=100, cls=CacheClass.MODEL_CHANGED))
        data = self.data()
        self.assertAlmostEqual(self.kpi(data, "cache_retention")["value"], (1000 + 0 + 600 + 1000 + 990 + 950) / 6000 * 100)
        self.assertEqual(self.kpi(data, "cache_comparable")["value"], 6)
        self.assertEqual(self.kpi(data, "cache_full_losses")["value"], 1)
        self.assertEqual(self.kpi(data, "cache_partial_losses")["value"], 1)
        self.assertEqual(self.kpi(data, "cache_partial_losses")["label"], "Partial losses")
        self.assertIsNone(self.kpi(data, "cache_retention_proxy")["value"])
        hist = self.chart(data, "cache_retention_histogram")
        self.assertEqual([p for p in hist["series"][0]["points"]],
                         [["<50%", 1], ["50-80%", 1], ["80-95%", 0], ["95-99%", 1], ["99-100%", 3]])
        row = self.row(data, "cache_breakdown", "Anthropic", "s")
        self.assertEqual(row["Comparable calls"], 6)
        self.assertEqual(row["Retention basis"], "Cache read + write")
        excl = {tuple(r[:3]): r[3] for r in next(t for t in data["tables"] if t["id"] == "cache_exclusions")["rows"]}
        self.assertEqual(excl[("Anthropic", "s", "Model changed")], 1)

    def test_bases_are_never_pooled_in_one_provider_figure(self):
        run = self.run_for()
        self.insert(comp(run, T0, P.CLAUDE_SUBSCRIPTION, "s", cached=500, prior=1000, basis=RW),
                    comp(run, T0 + 1, P.CHATGPT_SUBSCRIPTION, "g", cached=800, prior=1000, basis=PX))
        data = self.data()
        self.assertAlmostEqual(self.kpi(data, "cache_retention")["value"], 50.0)
        self.assertAlmostEqual(self.kpi(data, "cache_retention_proxy")["value"], 80.0)
        self.assertEqual(self.row(data, "cache_breakdown", "OpenAI", "g")["Retention basis"], "Previous input (proxy)")

    def test_openrouter_has_reuse_without_retention(self):
        run = self.run_for()
        self.insert(chat(run, T0, P.OPENROUTER, "sonnet-x", cached=400, cls=CacheClass.UNSUPPORTED_PROVIDER))
        data = self.data()
        self.assertEqual([s["key"] for s in self.chart(data, "cache_reuse_model")["series"]], ["openrouter|sonnet-x"])
        self.assertEqual(self.chart(data, "cache_retention_model")["series"], [])
        self.assertEqual(self.row(data, "cache_breakdown", "OpenRouter", "sonnet-x")["Reuse"], "40.0%")

    def test_unknown_historical_rows_are_not_measured_not_zero(self):
        run = self.run_for()
        self.insert(chat(run, T0, P.OPENROUTER, "m", cached=100))
        rows = next(t for t in self.data()["tables"] if t["id"] == "cache_exclusions")["rows"]
        self.assertEqual(rows[0][2], "Not measured (recorded before retention tracking)")

    def test_per_point_gap_is_null_and_pair_series_are_weighted(self):
        run = self.run_for()
        day = 86400
        self.insert(comp(run, T0, P.CLAUDE_SUBSCRIPTION, "s", cached=1000, prior=1000),
                    comp(run, T0 + 60, P.CLAUDE_SUBSCRIPTION, "s", cached=0, prior=3000),
                    chat(run, T0 + day / 2, P.CLAUDE_SUBSCRIPTION, "s", cached=None))
        chart = self.chart(self.data(), "cache_retention_model")
        values = [y for _, y in chart["series"][0]["points"]]
        self.assertAlmostEqual(values[0], 25.0)
        self.assertIsNone(values[-1])


class FunctionAndClassTests(CacheFixture):
    def test_task_worker_counts_and_is_listed_apart(self):
        run = self.run_for()
        self.insert(
            comp(run, T0, P.CLAUDE_SUBSCRIPTION, "s", cached=1000, prior=1000, tin=2000),
            comp(run, T0 + 1, P.CLAUDE_SUBSCRIPTION, "s", cached=0, prior=1000, tin=2000, fn=CallFunction.TASK_WORKER),
            chat(run, T0 + 2, P.CLAUDE_SUBSCRIPTION, "s", cached=500, fn=CallFunction.TITLE))  # other functions stay out
        data = self.data()
        self.assertEqual(self.kpi(data, "cache_comparable")["value"], 2)
        self.assertAlmostEqual(self.kpi(data, "cache_retention")["value"], 50.0)
        table = next(t for t in data["tables"] if t["id"] == "cache_functions")
        rows = {r[0]: dict(zip(table["columns"], r)) for r in table["rows"]}
        self.assertEqual(rows["Chat replies"]["Estimated retention"], "100.0%")
        self.assertEqual(rows["Task workers"]["Full losses"], 1)
        self.assertEqual(rows["Task workers"]["Calls"], 1)

    def test_new_classes_are_listed_as_exclusions_with_labels(self):
        run = self.run_for()
        self.insert(chat(run, T0, P.CLAUDE_SUBSCRIPTION, "s", cached=1, cls=CacheClass.MODEL_UNKNOWN),
                    chat(run, T0 + 1, P.CLAUDE_SUBSCRIPTION, "s", cached=1, cls=CacheClass.TOOLS_UNKNOWN))
        reasons = {r[2] for r in next(t for t in self.data()["tables"] if t["id"] == "cache_exclusions")["rows"]}
        self.assertEqual(reasons, {"Model id not recognised", "Tools could not be compared"})

    def test_every_exclusion_class_has_a_label(self):
        from src.observability.cache_charts import CLASS_LABELS
        self.assertEqual(set(CLASS_LABELS) - {"not_measured"}, {c.value for c in CacheClass} - {"comparable"})

    def test_coverage_kpi_counts_matched_calls(self):
        run = self.run_for()
        self.insert(chat(run, T0, P.OPENROUTER, "m", cached=5), chat(run, T0 + 1, P.OPENROUTER, "m", cached=None))
        self.assertAlmostEqual(self.kpi(self.data(), "cache_coverage")["value"], 50.0)


class BoundsAndFilterTests(CacheFixture):
    def test_cardinality_is_bounded_with_other_series(self):
        run = self.run_for()
        self.insert(*[chat(run, T0 + i, P.OPENROUTER, f"model-{i:02d}", tin=100 + i, cached=10) for i in range(15)])
        data = self.data()
        series = self.chart(data, "tokens_provider_model")["series"]
        self.assertEqual(len(series), 11)
        self.assertEqual(series[-1]["key"], "other")
        self.assertEqual(len(next(t for t in data["tables"] if t["id"] == "cache_breakdown")["rows"]), 15)

    def test_user_filter_and_time_window(self):
        run = self.run_for()
        self.insert(chat(run, T0, P.OPENROUTER, "a", cached=500, user="user-a"), chat(run, T0 + 1, P.OPENROUTER, "b", cached=100, user="user-b"))
        data = self.data(replace(self.filters, user="user-b"))
        self.assertEqual([r[1] for r in next(t for t in data["tables"] if t["id"] == "cache_breakdown")["rows"]], ["b"])
        self.assertAlmostEqual(self.kpi(data, "cache_reuse")["value"], 10.0)

    def test_everything_validates_and_is_json(self):
        run = self.run_for()
        self.insert(comp(run, T0, P.CLAUDE_SUBSCRIPTION, "s", cached=500, prior=1000), chat(run, T0 + 5, P.OPENROUTER, "m", cached=3))
        for variant in ("provider", "model"):
            data = build_section(self.source, "tokens", replace(self.filters, variant=variant))
            json.dumps(data)
            for c in data["charts"]:
                validate_chart(c["spec"])

    def test_only_the_asked_variant_of_each_pair_is_built(self):
        run = self.run_for()
        self.insert(comp(run, T0, P.CLAUDE_SUBSCRIPTION, "s", cached=500, prior=1000), chat(run, T0 + 5, P.OPENROUTER, "m", cached=3))
        pairs = {"provider": ("tokens_provider", "cache_reuse_provider", "cache_retention_provider"),
                 "model": ("tokens_provider_model", "cache_reuse_model", "cache_retention_model")}
        for variant, other in (("provider", "model"), ("model", "provider")):
            ids = [c["id"] for c in self.data(variant=variant)["charts"]]
            with self.subTest(variant):
                self.assertEqual(len(ids), 8)
                self.assertTrue(set(pairs[variant]) <= set(ids))
                self.assertFalse(set(pairs[other]) & set(ids))
        self.assertEqual(self.data(variant="provider")["kpis"], self.data(variant="model")["kpis"])
        self.assertEqual(self.data(variant="provider")["tables"], self.data(variant="model")["tables"])
        self.assertEqual([c["id"] for c in self.section("tokens")["charts"]], [c["id"] for c in self.data(variant="provider")["charts"]])



class SpanishTextTests(CacheFixture):
    def test_every_label_the_cache_section_can_send_has_a_spanish_text(self):
        from src.observability import cache_charts as cc
        from src.utils.i18n import messages
        es = messages("es")
        run = self.run_for()
        self.insert(comp(run, T0, P.CLAUDE_SUBSCRIPTION, "s", cached=500, prior=1000), comp(run, T0 + 1, P.CHATGPT_SUBSCRIPTION, "g", cached=5, prior=9, basis=PX),
                    chat(run, T0 + 2, P.OPENROUTER, "m", cached=3), chat(run, T0 + 3, P.OPENROUTER, "m", cached=1, cls=CacheClass.MODEL_UNKNOWN))
        data = self.data()
        words = set()
        for kpi in (k for k in data["kpis"] if k["id"].startswith("cache_")):
            words.update((kpi["label"], kpi.get("reason", "")))
        for table in data["tables"]:
            words.add(table["title"])
            words.update(table["columns"])
        for chart in (c for c in data["charts"] if c["id"].startswith("cache_") or c["id"] == "tokens_provider_model"):
            words.update((chart["title"], chart.get("subtitle") or "", chart.get("empty_reason") or "", (chart["x"].get("label") or "")))
        words.update(cc.CLASS_LABELS.values())
        words.update(cc.STEP_LABELS.values())
        words.update(cc.FUNCTION_LABELS.values())
        words.update(cc.BASIS_LABELS.values())
        words.update((cc.NO_MODEL, cc.OTHER_LABEL))
        words.discard("")
        missing = []
        for w in words:
            clauses = w.split("; ") if w.count("; ") else [w]
            if w not in es:  # the browser translates the whole text first, then clause by clause
                missing += [c for c in clauses if c not in es]
        self.assertEqual(sorted(missing), [])


class VariantApiTests(UiApiFixture):
    """The `variant` parameter of the Tokens section through the web API, on a real store."""

    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ObservabilityStore(Path(tmp.name) / "o.db")
        ident = RunIdentity.create("web", "1.0.0", "aaaaaaa")
        self.store.start_run(ident)
        now = time.time()
        self.store.insert_model_calls([chat(ident.run_id, now - 3600 + i, P.OPENROUTER, f"m{i % 2}", cached=100) for i in range(6)])
        self.service.metrics_source = StoreSource(self.store)
        self.url = "/api/admin/dashboard/tokens?range=7d"

    def ids(self, res):
        return [c["spec"]["id"] for c in res.json()["charts"]]

    def test_default_is_provider_and_each_variant_carries_only_its_charts(self):
        default, provider, model = (self.admin.get(self.url + q) for q in ("", "&variant=provider", "&variant=model"))
        self.assertEqual(self.ids(default), self.ids(provider))
        self.assertIn("tokens_provider", self.ids(provider))
        self.assertNotIn("tokens_provider_model", self.ids(provider))
        self.assertIn("tokens_provider_model", self.ids(model))
        self.assertNotIn("cache_reuse_provider", self.ids(model))

    def test_the_tag_differs_per_variant_and_a_matching_tag_gives_304(self):
        provider, model = (self.admin.get(self.url + q) for q in ("&variant=provider", "&variant=model"))
        self.assertNotEqual(provider.headers["ETag"], model.headers["ETag"])
        for res, q in ((provider, "&variant=provider"), (model, "&variant=model")):
            self.assertEqual(self.admin.get(self.url + q, headers={"If-None-Match": res.headers["ETag"]}).status_code, 304)
        self.assertEqual(self.admin.get(self.url + "&variant=model", headers={"If-None-Match": provider.headers["ETag"]}).status_code, 200)

    def test_an_unknown_variant_is_a_client_error(self):
        for value in ("nope", "", "Model"):
            self.assertEqual(self.admin.get(f"{self.url}&variant={value}").status_code, 400, value)
        self.assertEqual(self.operator.get(self.url + "&variant=model").status_code, 403)


if __name__ == "__main__":
    unittest.main()
