// Admin dashboard view: section nav, filters and chart cards. The data and the drawn SVG come from
// /api/admin/dashboard/{section}; this file only lays them out. Pure helpers are exported for Node tests.
(function (root) {
  "use strict";

  const SECTIONS = [
    ["overview", "Overview"], ["tokens", "Tokens"], ["performance", "Performance"], ["errors", "Errors"], ["system", "System"], ["deployments", "Deployments"],
  ];
  const RANGES = [["7d", "7 days"], ["30d", "30 days"], ["90d", "90 days"], ["1y", "1 year"]];

  function dashboardUrl(section, filters, theme) {
    const query = new URLSearchParams({ range: filters.range, theme });
    if (filters.user) query.set("user", filters.user);
    return `/api/admin/dashboard/${encodeURIComponent(section)}?${query}`;
  }

  // The exact values of a chart as a table: one row per x, one column per series; null shows as an en dash.
  function chartTable(spec) {
    const xs = [];
    const seen = new Set();
    for (const series of spec.series) for (const [x] of series.points) if (!seen.has(x)) { seen.add(x); xs.push(x); }
    const lookup = spec.series.map((series) => new Map(series.points));
    const rows = xs.map((x) => [spec.x.type === "time" ? x.slice(0, 16).replace("T", " ") : x,
      ...lookup.map((map) => (map.get(x) ?? null))]);
    return { columns: ["", ...spec.series.map((series) => series.label)], rows };
  }

  function formatCell(value) {
    if (value === null || value === undefined) return "\u2013";
    return typeof value === "number" ? value.toLocaleString("en") : String(value);
  }

  const api = { SECTIONS, RANGES, dashboardUrl, chartTable, formatCell };

  api.mount = function mount({ $, tr, api: request, sanitizeSvg, theme, users }) {
    const view = $("dashboard-view");
    const filters = { range: "30d", user: "" };
    let section = "overview";
    let ticket = 0;

    function el(tag, className, text) {
      const node = document.createElement(tag);
      if (className) node.className = className;
      if (text !== undefined) node.textContent = text;
      return node;
    }

    function option(value, label, selected) {
      const node = el("option", "", label);
      node.value = value;
      node.selected = selected;
      return node;
    }

    function paintNav() {
      const nav = $("dashboard-nav");
      nav.replaceChildren();
      for (const [id, label] of SECTIONS) {
        const button = el("button", "", tr(label));
        button.type = "button";
        button.setAttribute("aria-pressed", String(id === section));
        button.addEventListener("click", () => { section = id; paintNav(); load(); });
        nav.append(button);
      }
    }

    async function paintFilters() {
      const user = $("dashboard-user");
      user.replaceChildren(option("", tr("All users"), !filters.user));
      let list = [];
      try { list = await users(); } catch { list = []; }
      for (const item of list) if (item.id) user.append(option(item.id, item.name || item.id, item.id === filters.user));
      const range = $("dashboard-range");
      range.replaceChildren(...RANGES.map(([id, label]) => option(id, tr(label), id === filters.range)));
    }

    function kpiCard(kpi) {
      const card = el("div", "dash-kpi");
      card.append(el("span", "dash-kpi-label", kpi.label), el("strong", "dash-kpi-value", kpi.text));
      return card;
    }

    function dataTable(columns, rows) {
      const wrap = el("div", "dash-table-wrap");
      const table = el("table", "dash-table");
      const head = el("tr");
      for (const name of columns) head.append(el("th", "", name));
      const thead = el("thead");
      thead.append(head);
      table.append(thead);
      const body = el("tbody");
      for (const row of rows) {
        const line = el("tr");
        row.forEach((cell, index) => line.append(el(index === 0 ? "th" : "td", "", formatCell(cell))));
        body.append(line);
      }
      table.append(body);
      wrap.append(table);
      return wrap;
    }

    function chartCard({ spec, svg }) {
      const card = el("section", "dash-card");
      card.setAttribute("aria-label", spec.title);
      const figure = el("div", "dash-chart");
      figure.innerHTML = sanitizeSvg(svg);
      const image = figure.querySelector("svg");
      if (image) { image.setAttribute("role", "img"); image.setAttribute("aria-label", spec.title); }
      card.append(figure);
      if (spec.series.length) {
        const details = el("details", "dash-data");
        details.append(el("summary", "", tr("Data")));
        const { columns, rows } = chartTable(spec);
        details.append(dataTable(columns, rows));
        card.append(details);
      }
      return card;
    }

    function paint(data) {
      const body = $("dashboard-body");
      body.replaceChildren();
      if (data.kpis.length) {
        const row = el("div", "dash-kpis");
        row.append(...data.kpis.map(kpiCard));
        body.append(row);
      }
      const grid = el("div", "dash-grid");
      grid.append(...data.charts.map(chartCard));
      body.append(grid);
      for (const table of data.tables) {
        const card = el("section", "dash-card");
        card.append(el("h3", "dash-card-title", table.title), dataTable(table.columns, table.rows));
        body.append(card);
      }
    }

    async function load() {
      const mine = ++ticket;
      $("dashboard-error").textContent = "";
      $("dashboard-status").textContent = tr("Loading…");
      try {
        const data = await request(dashboardUrl(section, filters, theme()));
        if (mine !== ticket) return;
        $("dashboard-status").textContent = "";
        paint(data);
      } catch (err) {
        if (mine !== ticket) return;
        $("dashboard-status").textContent = "";
        $("dashboard-error").textContent = err.message;
      }
    }

    $("dashboard-user").addEventListener("change", (event) => { filters.user = event.target.value; load(); });
    $("dashboard-range").addEventListener("change", (event) => { filters.range = event.target.value; load(); });
    $("dashboard-refresh").addEventListener("click", load);

    return {
      show() { view.hidden = false; paintNav(); paintFilters(); load(); },
      hide() { view.hidden = true; ticket += 1; },
      relabel() { paintNav(); paintFilters(); },
    };
  };

  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Dashboard = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
