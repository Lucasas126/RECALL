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
});

test("the data table has one row per x and keeps gaps as null", () => {
  const { columns, rows } = D.chartTable(spec);
  assert.deepEqual(columns, ["", "Alpha", "Beta"]);
  assert.deepEqual(rows, [["2026-03-01 00:00", 5, null], ["2026-03-02 00:00", null, 1200]]);
});

test("cells show a gap as an en dash and group thousands", () => {
  assert.equal(D.formatCell(null), "\u2013");
  assert.equal(D.formatCell(1200), "1,200");
  assert.equal(D.formatCell("x"), "x");
});

test("every section and range is listed", () => {
  assert.deepEqual(D.SECTIONS.map(([id]) => id), ["overview", "tokens", "performance", "errors", "system", "deployments"]);
  assert.deepEqual(D.RANGES.map(([id]) => id), ["7d", "30d", "90d", "1y"]);
});
