const assert = require("node:assert/strict");
const path = require("node:path");
const { test } = require("node:test");

const D = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "dashboard.js"));

const spec = {
  x: { type: "time" },
  series: [
    { key: "a", label: "Alpha", points: [["2026-03-01T00:00:00", 5], ["2026-03-02T00:00:00", null]] },
    { key: "b", label: "Beta", points: [["2026-03-02T00:00:00", 1200]] },
  ],
};

test("the url carries range, theme and the optional user", () => {
  assert.equal(D.dashboardUrl("tokens", { range: "7d", user: "" }, "dark"), "/api/admin/dashboard/tokens?range=7d&theme=dark");
  assert.match(D.dashboardUrl("errors", { range: "1y", user: "user-b" }, "light"), /user=user-b/);
  assert.equal(D.dashboardUrl("tokens", { range: "7d", variant: "model" }, "dark"), "/api/admin/dashboard/tokens?range=7d&theme=dark&variant=model");
});

test("cells show a gap as an en dash and group thousands", () => {
  assert.equal(D.formatCell(null), "\u2013");
  assert.equal(D.formatCell(1200), "1,200");
  assert.equal(D.formatCell("x"), "x");
});

test("every section and range is listed", () => {
  assert.deepEqual(D.SECTIONS.map(([id]) => id), ["overview", "tokens", "performance", "network", "errors", "system", "deployments"]);
  assert.equal(D.SECTIONS.length, 7);
  assert.deepEqual(D.RANGES.map(([id]) => id), ["7d", "30d", "90d", "1y"]);
});

test("windows are cut to the minute, A before B, and deployment windows frame the marker", () => {
  const now = Date.parse("2026-12-20T12:00:45Z");
  assert.deepEqual(D.resolveWindow("last:7", now), ["2026-12-13T12:00:00.000Z", "2026-12-20T12:00:00.000Z"]);
  assert.deepEqual(D.resolveWindow("prev:7", now), ["2026-12-06T12:00:00.000Z", "2026-12-13T12:00:00.000Z"]);
  assert.deepEqual(D.resolveWindow("before:2026-12-18T10:00:00Z", now), ["2026-12-11T10:00:00.000Z", "2026-12-18T10:00:00.000Z"]);
  assert.deepEqual(D.resolveWindow("after:2026-12-18T10:00:00Z", now)[1], "2026-12-20T12:00:00.000Z");
  assert.deepEqual(D.spanOf(D.resolveWindow("prev:7", now), D.resolveWindow("last:7", now)), ["2026-12-06T12:00:00.000Z", "2026-12-20T12:00:00.000Z"]);
  assert.match(D.dashboardUrl("network", { start: "2026-12-06T12:00:00.000Z", end: "2026-12-20T12:00:00.000Z" }, "dark"), /start=.*&end=.*&theme=dark/);
});

test("a null KPI is never shown as zero and keeps its reason", () => {
  const nullRow = { a: { value: null, samples: 0 }, b: { value: null, samples: 0 }, delta: null, percent: null, reason: "no sample with a usable value" };
  assert.deepEqual(D.kpiView(nullRow, "bytes", true), { available: false, reason: "no sample with a usable value" });
  assert.equal(D.kpiView(undefined, "bytes", true).available, false);
  const half = { a: { value: 5 }, b: { value: null }, delta: null, percent: null };
  assert.deepEqual(D.kpiView(half, "ms", true), { available: false, reason: "no data in window B" });
});

test("deltas are better when lower, worse when higher, neutral without judgement", () => {
  const row = (a, b) => ({ a: { value: a }, b: { value: b }, delta: b - a, percent: a ? (b - a) / a * 100 : null });
  const down = D.kpiView(row(2048, 1024), "bytes", true);
  assert.equal(down.verdict, "better");
  assert.equal(down.from, "2.0 KB");
  assert.equal(down.deltaText, "\u22121.0 KB");
  assert.equal(down.percentText, "\u221250.0%");
  assert.equal(D.kpiView(row(100, 150), "ms", true).verdict, "worse");
  assert.equal(D.kpiView(row(10, 12), "count", null).verdict, "");
  assert.equal(D.kpiView(row(0, 4), "count", null).percentText, "");
});

test("the ETag is sent back and a 304 reuses the cached JSON", async () => {
  const cache = new Map();
  const seen = [];
  const server = async (url, etag) => {
    seen.push(etag);
    return etag === '"v1"' ? { status: 304, etag } : { status: 200, etag: '"v1"', body: { n: 1 } };
  };
  assert.deepEqual(await D.cachedJson(cache, "/u", server), { n: 1 });
  assert.deepEqual(await D.cachedJson(cache, "/u", server), { n: 1 });
  assert.deepEqual(seen, [undefined, '"v1"']);
  assert.equal((await D.cachedJson(cache, "/other", server)).n, 1);
  await assert.rejects(D.cachedJson(new Map(), "/x", async () => ({ status: 304 })), /without a cached copy/);
});

test("the overlay url carries both windows", () => {
  const f = { start: "s", end: "e", a: ["a1", "a2"], b: ["b1", "b2"], overlay: true };
  const url = D.dashboardUrl("network", f, "dark");
  assert.match(url, /a_start=a1&a_end=a2&b_start=b1&b_end=b2&overlay=true/);
  assert.doesNotMatch(D.dashboardUrl("network", { ...f, overlay: false }, "dark"), /overlay/);
});

test("a marker tooltip lists kind, version, build, local time and process", () => {
  const tr = (text) => text;
  const rows = D.markerRows({ at: "2026-12-20T10:00:00+00:00", kind: "release", info: { run_kind: "deploy", version: "1.1.0", build: "bbbbbbbcccccccdddd", roles: ["web"] } }, tr, (iso) => `local(${iso})`);
  assert.deepEqual(rows, [["Event", "Deployment"], ["Version", "1.1.0"], ["Build", "bbbbbbbccccc"], ["Effective", "local(2026-12-20T10:00:00+00:00)"], ["Process", "web"]]);
  const restart = D.markerRows({ at: "x", kind: "restart", info: { run_kind: "restart" } }, tr, (iso) => iso);
  assert.equal(restart[0][1], "Restart");
  const shifted = D.markerRows({ at: "-3600", kind: "release", info: { run_kind: "deploy", effective_at: "real", window: "A" } }, tr, (iso) => iso);
  assert.deepEqual(shifted.slice(-2), [["Effective", "real"], ["Window", "A"]]);
});

test("a delta that rounds to zero carries no sign", () => {
  const tiny = D.kpiView({ a: { value: 0.7 }, b: { value: 0.65 }, delta: -0.04, percent: -0.2 }, "rate", null);
  assert.equal(tiny.deltaText, "0.0");
  assert.equal(tiny.percentText, "\u22120.2%");
  assert.equal(D.kpiView({ a: { value: 1000 }, b: { value: 1000.4 }, delta: 0.4, percent: 0 }, "bytes", true).deltaText, "0 B");
  assert.equal(D.kpiView({ a: { value: 5 }, b: { value: 7 }, delta: 2, percent: 40 }, "rate", null).deltaText, "+2");
});

test("a generic KPI with a null value is not available with its reason, never 0", () => {
  assert.deepEqual(D.kpiDisplay({ value: null, text: "\u2013", reason: "no call reported token usage" }), { available: false, reason: "no call reported token usage" });
  assert.equal(D.kpiDisplay({ value: null }).available, false);
  assert.ok(D.kpiDisplay({ value: null }).reason);
  assert.deepEqual(D.kpiDisplay({ value: 0, text: "0" }), { available: true, text: "0" });
  assert.equal(D.kpiDisplay({ value: 12, text: "12" }).text, "12");
});

test("the generic KPI card exposes the reason by keyboard and touch", () => {
  const source = require("node:fs").readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "dashboard.js"), "utf8");
  const card = source.slice(source.indexOf("function kpiCard"), source.indexOf("function dataTable"));
  for (const part of ["tabIndex = 0", "aria-describedby", "aria-expanded", 'addEventListener("click"', "keydown", "value.title", 'tr("Not available")']) {
    assert.ok(card.includes(part), part);
  }
});

test("a change that rounds to zero has no sign and no better or worse verdict", () => {
  const flat = D.kpiView({ a: { value: 385.2 }, b: { value: 385.0 }, delta: -0.2, percent: -0.04 }, "ms", true);
  assert.equal(flat.deltaText, "0 ms");
  assert.equal(flat.percentText, "0.0%");
  assert.equal(flat.verdict, "");
  const up = D.kpiView({ a: { value: 100 }, b: { value: 100.02 }, delta: 0.02, percent: 0.02 }, "count", true);
  assert.equal(up.percentText, "0.0%");
  assert.equal(up.verdict, "");
  assert.equal(D.kpiView({ a: { value: 100 }, b: { value: 90 }, delta: -10, percent: -10 }, "ms", true).verdict, "better");
  assert.equal(D.kpiView({ a: { value: 100 }, b: { value: 90 }, delta: -10, percent: -10 }, "ms", true).percentText, "\u221210.0%");
});

test("an empty chart reason wraps to at most two lines and is never cut without an ellipsis", () => {
  assert.deepEqual(D.wrapReason("tool execution is not recorded yet"), ["tool execution is not recorded yet"]);
  const two = D.wrapReason("the search step is not timed: only the query model call is recorded");
  assert.equal(two.length, 2);
  assert.ok(two.every((line) => line.length <= 56));
  const long = D.wrapReason("word ".repeat(60));
  assert.equal(long.length, 2);
  assert.ok(long[1].endsWith("\u2026") && long[1].length <= 56);
});

test("ratio unit, samples of both windows and the reasons of an unknown comparison", () => {
  assert.equal(D.formatValue(0.4167, "ratio"), "0.42");
  assert.equal(D.formatValue(1, "ratio"), "1.00");
  const known = D.kpiView({ a: { value: 0.5, samples: 1200 }, b: { value: 1, samples: 3 }, delta: 0.5, percent: 100 }, "ratio", true);
  assert.equal(known.samples, "1,200 / 3");
  assert.equal(known.verdict, "worse");
  // no denominator in A: the server's reason is shown, never a zero or an infinite change
  const none = D.kpiView({ a: { value: null, samples: 0 }, b: { value: 4000, samples: 2 }, delta: null, percent: null, reason: "no web turn recorded" }, "bytes", null);
  assert.deepEqual(none, { available: false, reason: "no web turn recorded" });
  assert.deepEqual(D.NET_KPIS.map(([id]) => id).slice(4), ["encoded_ratio", "bytes_per_web_turn", "web_turns", "reads_p50", "reads_p95"]);
  assert.deepEqual(D.NET_CHARTS.filter((id) => ["net_encoding", "net_bytes_turn", "net_reads"].includes(id)).length, 3);
});

test("a chart is translated by its drawn texts and a KPI label without a translation never blanks the page", () => {
  const source = require("node:fs").readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "dashboard.js"), "utf8");
  assert.match(source, /function localizeLabels\(image\)/);
  assert.match(source, /dash-kpi-label", reasonText\(kpi\.label\)/);
  assert.match(source, /\(no route template: \{route\}\)/);
});

test("network KPI values wrap between the two values instead of clipping", () => {
  const css = require("node:fs").readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "style.css"), "utf8");
  const rule = css.split("\n").find((line) => line.startsWith(".dash-net-kpi .dash-kpi-value {"));
  assert.match(rule, /flex-wrap: wrap/);
  assert.doesNotMatch(rule, /nowrap/);
  assert.match(css, /\.dash-kpis:has\(\.dash-net-kpi\) \{ grid-template-columns: repeat\(auto-fit, minmax\(210px/);
});

test("a subtitle with a number is translated clause by clause with the number as a value", () => {
  const es = {
    "Input plus output": "Entrada mas salida",
    "{count} calls without usage not counted": "{count} llamadas sin uso, no contadas",
    "showing the latest {count} points": "mostrando los ultimos {count} puntos",
  };
  const tr = (template, values = {}) => {
    if (typeof es[template] !== "string") throw new Error(`Missing translation: ${template}`);
    return es[template].replace(/\{(\w+)\}/g, (m, key) => (Object.hasOwn(values, key) ? values[key] : m));
  };
  for (const n of [1, 7, 1162]) {
    assert.equal(D.translateText(`Input plus output; ${n} calls without usage not counted`, tr),
      `Entrada mas salida; ${n} llamadas sin uso, no contadas`);
  }
  assert.equal(D.translateText("Input plus output; 3 calls without usage not counted; showing the latest 500 points", tr),
    "Entrada mas salida; 3 llamadas sin uso, no contadas; mostrando los ultimos 500 puntos");
  assert.equal(D.translateText("Input plus output", tr), "Entrada mas salida");
  assert.throws(() => D.translateText("Unknown words; 2 calls without usage not counted", tr), /Missing translation/);
  assert.throws(() => D.translateText("Plain unknown", tr), /Missing translation/);
});

test("every section has an icon and the network timeline offers single periods", () => {
  for (const [id] of D.SECTIONS) assert.ok(D.SECTION_ICONS[id], id);
  assert.deepEqual(D.NET_PERIODS.map(([id]) => id), ["last:1", "last:7", "last:30", "last:90"]);
  const url = D.dashboardUrl("network", { start: "2026-12-01T00:00:00.000Z", end: "2026-12-08T00:00:00.000Z" }, "dark");
  assert.doesNotMatch(url, /a_start|overlay/);
});

test("a provider and model label translates the provider only and keeps the two sides apart", () => {
  const es = { "Anthropic": "Anthropic", "OpenRouter": "OpenRouter", "model not recorded": "modelo no registrado" };
  const tr = (text) => { if (!(text in es)) throw new Error("missing"); return es[text]; };
  assert.equal(D.translateText("Anthropic \u00b7 sonnet-x", tr), "Anthropic \u00b7 sonnet-x");
  assert.equal(D.translateText("Anthropic \u00b7 model not recorded", tr), "Anthropic \u00b7 modelo no registrado");
  assert.equal(D.translateText("OpenRouter \u00b7 sonnet-x", tr), "OpenRouter \u00b7 sonnet-x");
  assert.notEqual(D.translateText("Anthropic \u00b7 sonnet-x", tr), D.translateText("OpenRouter \u00b7 sonnet-x", tr));
});

test("a table cell translates fixed words and keeps recorded names", () => {
  const es = { "Cache read + write": "Lectura + escritura", "Previous input (proxy)": "Entrada anterior" };
  const tr = (text) => { if (!(text in es)) throw new Error("missing"); return es[text]; };
  assert.equal(D.cellText("Cache read + write", tr), "Lectura + escritura");
  assert.equal(D.cellText("Cache read + write and Previous input (proxy)", tr), "Lectura + escritura + Entrada anterior");
  assert.equal(D.cellText("vendor/model-x", tr), "vendor/model-x");
});
