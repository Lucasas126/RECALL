// Admin dashboard view: section nav, filters and chart cards. The data and the drawn SVG come from
// /api/admin/dashboard/{section}; this file only lays them out. Pure helpers are exported for Node tests.
(function (root) {
  "use strict";

  const SECTIONS = [
    ["overview", "Overview"], ["tokens", "Tokens"], ["performance", "Performance"], ["network", "Network"], ["errors", "Errors"], ["system", "System"], ["deployments", "Deployments"],
  ];
  // one 24x24 stroke path per section, drawn like the other sidebar icons
  const SECTION_ICONS = {
    overview: "M4 4h7v7H4zM13 4h7v4h-7zM13 11h7v9h-7zM4 14h7v6H4z",
    tokens: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9 9h6M12 9v7",
    performance: "M13 3L5 14h6l-1 7 8-11h-6z",
    network: "M3 12h4l3-7 4 14 3-7h4",
    errors: "M12 3l10 18H2zM12 10v5M12 18v.01",
    system: "M4 5h16v10H4zM8 20h8M12 15v5",
    deployments: "M12 3v12M7 8l5-5 5 5M4 19h16",
  };
  const DAY = 86400000;
  // KPI cards of the network section: metric id, label, unit, whether lower is better (null: no judgement)
  const NET_KPIS = [
    ["bytes_per_request", "Download per request", "bytes", true],
    ["requests_per_min", "Requests per minute", "count", null],
    ["http_p95_ms", "HTTP latency p95", "ms", true],
    ["error_rate", "Server errors (5xx)", "percent", true],
    ["encoded_ratio", "Sent per byte before encoding", "ratio", true],
    ["bytes_per_web_turn", "Response bytes per web turn (aggregate)", "bytes", null],
    ["web_turns", "Web turns", "count", null],
    ["reads_p50", "Reads after a reply p50 (approximate)", "count", null],
    ["reads_p95", "Reads after a reply p95 (approximate)", "count", null],
  ];
  const NET_CHARTS = ["net_bytes_request", "net_requests", "net_latency", "net_encoding", "net_bytes_turn", "net_reads", "net_rss", "net_cpu"];
  // window choices: "<kind>:<days>"; kinds last (ends now) and prev (the same length just before)
  // single-period choices of the network timeline: "<kind>:<days>" like the windows below
  const NET_PERIODS = [["last:1", "Last 24 hours"], ["last:7", "Last 7 days"], ["last:30", "Last 30 days"], ["last:90", "Last 90 days"]];
  const NET_WINDOWS = [["last:7", "Last 7 days"], ["prev:7", "Previous 7 days"], ["last:1", "Last 24 hours"], ["prev:1", "Previous 24 hours"], ["last:30", "Last 30 days"], ["prev:30", "Previous 30 days"]];
  const RANGES = [["7d", "7 days"], ["30d", "30 days"], ["90d", "90 days"], ["1y", "1 year"]];

  function dashboardUrl(section, filters, theme) {
    const query = new URLSearchParams(filters.start ? { start: filters.start, end: filters.end, theme } : { range: filters.range, theme });
    if (filters.a) {
      query.set("a_start", filters.a[0]); query.set("a_end", filters.a[1]); query.set("b_start", filters.b[0]); query.set("b_end", filters.b[1]);
      if (filters.overlay) query.set("overlay", "true");
    }
    if (filters.user) query.set("user", filters.user);
    if (filters.variant) query.set("variant", filters.variant);
    return `/api/admin/dashboard/${encodeURIComponent(section)}?${query}`;
  }

  function formatCell(value) {
    if (value === null || value === undefined) return "\u2013";
    return typeof value === "number" ? value.toLocaleString("en") : String(value);
  }

  const minute = (ms) => Math.floor(ms / 60000) * 60000;
  const iso = (ms) => new Date(ms).toISOString();

  // One window as [start, end) ISO strings, cut to the minute so a repeated request is byte-identical (the ETag can match).
  // "last:7" ends now, "prev:7" is the 7 days before that, "before:<iso>" / "after:<iso>" are 7 days around a deployment.
  function resolveWindow(value, now) {
    const [kind, ...rest] = value.split(":");
    const arg = rest.join(":");
    const end = minute(now);
    if (kind === "last") return [iso(end - Number(arg) * DAY), iso(end)];
    if (kind === "prev") return [iso(end - 2 * Number(arg) * DAY), iso(end - Number(arg) * DAY)];
    const at = minute(Date.parse(arg));
    if (kind === "before") return [iso(at - 7 * DAY), iso(at)];
    if (kind === "after") return [iso(at), iso(Math.min(at + 7 * DAY, Math.max(end, at + 60000)))];
    throw new Error(`unknown window ${value}`);
  }

  function compareUrl(a, b) {
    return `/api/admin/dashboard/network/compare?${new URLSearchParams({ a_start: a[0], a_end: a[1], b_start: b[0], b_end: b[1] })}`;
  }

  // The visible range of the charts: from the earliest start to the latest end of the two windows.
  function spanOf(a, b) {
    return [a[0] < b[0] ? a[0] : b[0], a[1] > b[1] ? a[1] : b[1]];
  }

  function formatValue(value, unit) {
    if (value === null || value === undefined) return "\u2013";
    if (unit === "percent") return `${value.toFixed(1)}%`;
    if (unit === "bytes") {
      for (const [limit, suffix] of [[2 ** 30, "GB"], [2 ** 20, "MB"], [2 ** 10, "KB"]]) if (Math.abs(value) >= limit) return `${(value / limit).toFixed(1)} ${suffix}`;
      return `${value.toFixed(0)} B`;
    }
    if (unit === "ratio") return value.toFixed(2);
    if (unit === "ms") return Math.abs(value) >= 1000 ? `${(value / 1000).toFixed(1)} s` : `${value.toFixed(0)} ms`;
    if (Math.abs(value) >= 1000) return `${(value / 1000).toFixed(1).replace(/\.0$/, "")}k`;
    return Number.isInteger(value) ? String(value) : value.toFixed(1);
  }

  // Delta of one compared metric: text, percent text and the verdict ("better", "worse" or "" when neutral or unknown).
  // A null value is never turned into 0: the card says it is not available and why.
  function kpiView(row, unit, lowerIsBetter) {
    const a = row?.a?.value ?? null, b = row?.b?.value ?? null;
    if (a === null || b === null) {
      const reason = row?.reason || (a === null && b === null ? "no data in both windows" : a === null ? "no data in window A" : "no data in window B");
      return { available: false, reason };
    }
    const delta = row.delta, percent = row.percent;
    const sign = (n) => (n > 0 ? "+" : n < 0 ? "\u2212" : "");
    // a change that rounds to zero in the shown unit reads "0.0" or "0 B", never "-0.0"
    const shown = formatValue(Math.abs(delta), unit);
    const flat = delta === 0 || /^0(\.0+)?(\s|$)/.test(shown);
    const deltaText = delta === 0 ? "0" : flat ? shown : `${sign(delta)}${shown}`;
    const pct = percent === null || percent === undefined ? null : Math.abs(percent).toFixed(1);
    const percentText = pct === null ? "" : `${pct === "0.0" ? "" : sign(percent)}${pct}%`;
    // a change that rounds to zero is neutral: no sign and no better or worse colour
    const verdict = lowerIsBetter === null || flat ? "" : (delta < 0) === lowerIsBetter ? "better" : "worse";
    const samples = (row.a?.samples ?? null) === null ? "" : `${row.a.samples.toLocaleString("en")} / ${(row.b?.samples ?? 0).toLocaleString("en")}`;
    return { available: true, from: formatValue(a, unit), to: formatValue(b, unit), deltaText, percentText, verdict, samples };
  }

  // GET with If-None-Match: a 304 returns the JSON kept for that URL. `conditional(url, etag, signal)` resolves
  // {status, etag, body}; the cache is a Map url -> {etag, body} that keeps at most `limit` URLs (the least recently used goes first),
  // because the windows of the network section move every minute and each minute is a new URL.
  const CACHE_LIMIT = 24;
  async function cachedJson(cache, url, conditional, signal, limit = CACHE_LIMIT) {
    const held = cache.get(url);
    const res = await conditional(url, held?.etag, signal);
    if (res.status === 304) {
      if (!held) throw new Error("304 without a cached copy");
      cache.delete(url);
      cache.set(url, held);
      return held.body;
    }
    if (res.etag) {
      cache.delete(url);
      cache.set(url, { etag: res.etag, body: res.body });
      while (cache.size > limit) cache.delete(cache.keys().next().value);
    }
    return res.body;
  }

  // refresh choices of the selector: milliseconds (0 is manual) and the label; the units read the same in every language
  const AUTO_CHOICES = [[0, "Manual"], [10000, "10 s"], [30000, "30 s"], [60000, "1 min"], [300000, "5 min"], [900000, "15 min"], [1800000, "30 min"], [3600000, "1 h"]];
  const AUTO_DEFAULT = 60000;

  // Timing of the automatic refresh, free of the DOM so it is unit-tested with fake timers. `run(kind, signal)` loads and paints
  // and must not throw (it reports its own errors); `kind` is "auto" for a tick, anything else for a load the user asked for.
  // One load at a time: a new one aborts the previous. The next tick is armed only when a load ends, so ticks never overlap or pile up.
  // The page counts as "live" while it is open and visible; leaving that state aborts the load in flight, and coming back
  // runs at most one load (the interrupted one, or one tick when the data is older than the interval).
  function createRefresher({ run, onError, isVisible, now = Date.now, setTimer = setTimeout, clearTimer = clearTimeout, intervalMs = 0 }) {
    let interval = intervalMs, timer = null, controller = null, flight = null, open = false, paused = false, lastRun = null, sequence = 0;

    const live = () => open && isVisible();
    const disarm = () => { if (timer !== null) { clearTimer(timer); timer = null; } };
    function arm() {
      disarm();
      if (!live() || !interval || flight || lastRun === null) return;
      timer = setTimer(() => { timer = null; if (live() && !flight) start("auto"); }, Math.max(0, lastRun + interval - now()));
    }
    function abort() {
      sequence += 1;
      controller?.abort();
      controller = null;
      const interrupted = flight;
      flight = null;
      return interrupted;
    }
    function start(kind) {
      disarm();
      abort();
      // opened while hidden: nothing is requested now, sync() runs it when the page is visible
      if (open && !isVisible()) { paused = kind; return Promise.resolve(); }
      const mine = sequence;
      controller = new AbortController();
      flight = { kind };
      let done;
      try { done = Promise.resolve(run(kind, controller.signal)); } catch (error) { done = Promise.reject(error); }
      return done.then(() => undefined, (error) => { if (mine === sequence) onError?.(error); }).then(() => {
        if (mine !== sequence) return;   // aborted or replaced: the newer load or the pause owns the state
        flight = null;
        controller = null;
        lastRun = now();
        arm();
      });
    }
    return {
      start,
      // a new interval counts from now, not from the last load
      setInterval(ms) { interval = ms; if (lastRun !== null) lastRun = now(); arm(); },
      open() { open = true; paused = false; },
      close() { open = false; paused = false; disarm(); abort(); },
      // call when visibility or the page lifecycle changes
      sync() {
        if (!open) return;
        if (!isVisible()) {
          if (paused) return;
          paused = true;
          disarm();
          const interrupted = abort();
          if (interrupted) paused = interrupted.kind;
          return;
        }
        if (!paused) return;
        const resumed = paused;
        paused = false;
        if (resumed !== true) start(resumed);
        else if (interval && lastRun !== null && now() - lastRun >= interval) start("auto");
        else arm();
      },
      get running() { return flight !== null; },
    };
  }

  const KIND_WORDS = { first: "First run", deploy: "Deployment", rollback: "Rollback", restart: "Restart", unproven: "Unproven build" };

  // Tooltip rows of a chart marker: [label, value] pairs; `tr` translates the labels, `local` formats the instant in local time.
  function markerRows(marker, tr, local) {
    const info = marker.info || {};
    const rows = [[tr("Event"), tr(KIND_WORDS[info.run_kind] || (marker.kind === "release" ? "Deployment" : marker.kind))]];
    if (info.version) rows.push([tr("Version"), String(info.version)]);
    if (info.build) rows.push([tr("Build"), String(info.build).slice(0, 12)]);
    rows.push([tr("Effective"), local(info.effective_at || marker.at)]);
    if (info.window) rows.push([tr("Window"), info.window]);
    if (info.roles && info.roles.length) rows.push([tr("Process"), info.roles.join(", ")]);
    return rows;
  }

  // What a generic KPI card shows: an unknown value (null) is never 0, it is "not available" with the server's reason.
  function kpiDisplay(kpi) {
    if (kpi.value === null || kpi.value === undefined) return { available: false, reason: kpi.reason || "no data" };
    return { available: true, text: kpi.text };
  }

  const api = { kpiDisplay, SECTIONS, KIND_WORDS, markerRows, RANGES, NET_WINDOWS, NET_PERIODS, SECTION_ICONS, NET_KPIS, NET_CHARTS, dashboardUrl, createRefresher, AUTO_CHOICES, AUTO_DEFAULT, CACHE_LIMIT, formatCell, resolveWindow, compareUrl, spanOf, formatValue, kpiView, cachedJson };

  // Subtitle clauses that carry a number: the pattern reads the server's English text, the template is the translated sentence.
  api.SUBTITLE_CLAUSES = [
    [/^(\d+) calls without usage not counted$/, "{count} calls without usage not counted"],
    [/^showing the latest (\d+) points$/, "showing the latest {count} points"],
  ];

  // A drawn text is translated whole; a subtitle is clauses joined by "; ", some with a number: each clause is translated alone,
  // the number passed as a value. A clause without translation throws, like tr().
  api.translateText = function translateText(text, tr) {
    try { return tr(text); } catch (error) {
      if (!text.includes("; ") && !api.SUBTITLE_CLAUSES.some(([pattern]) => pattern.test(text)) && !api.isPairLabel(text)) throw error;
    }
    if (api.isPairLabel(text)) return api.translatePair(text, tr);
    return text.split("; ").map((clause) => {
      for (const [pattern, template] of api.SUBTITLE_CLAUSES) {
        const match = pattern.exec(clause);
        if (match) return tr(template, { count: match[1] });
      }
      return tr(clause);
    }).join("; ");
  };

  // A series or row label "Provider | model": the provider (and the words "model not recorded" or "Other models") are translated,
  // the model id is data and stays as recorded. The two sides are never merged, so the same model on two providers stays two labels.
  const PAIR_SEP = " · ";
  api.PAIR_SEP = PAIR_SEP;
  api.isPairLabel = (text) => text.includes(PAIR_SEP);
  api.translatePair = function translatePair(text, tr) {
    const at = text.indexOf(PAIR_SEP);
    const part = (value) => { try { return tr(value); } catch { return value; } };
    return `${part(text.slice(0, at))}${PAIR_SEP}${part(text.slice(at + PAIR_SEP.length))}`;
  };

  // A table cell that is text: translated when it is a fixed word of the dashboard ("Cache read + write", "First call of a turn"),
  // each side of " and " alone for a mixed basis; a model id or any other recorded name stays as it is.
  api.cellText = function cellText(text, tr) {
    const part = (value) => { try { return tr(value); } catch { return value; } };
    const whole = part(text);
    if (whole !== text || !text.includes(" and ")) return whole;
    return text.split(" and ").map(part).join(" + ");
  };

  // The reason of an empty chart as at most `maxLines` lines of `width` characters; the last is cut with an ellipsis, never clipped by the box.
  api.wrapReason = function wrapReason(text, width = 56, maxLines = 2) {
    const lines = [];
    let line = "";
    for (const word of String(text).split(/\s+/).filter(Boolean)) {
      if (line && (line + " " + word).length > width) { lines.push(line); line = word; } else line = line ? line + " " + word : word;
    }
    if (line) lines.push(line);
    if (lines.length > maxLines) {
      const last = lines.slice(maxLines - 1).join(" ");
      lines.length = maxLines;
      lines[maxLines - 1] = last.length > width ? last.slice(0, width - 1).trimEnd() + "\u2026" : last;
    }
    return lines.length ? lines : [""];
  };

  api.mount = function mount({ $, tr, conditional, sanitizeSvg, theme, users, timers = {} }) {
    const view = $("dashboard-view");
    const filters = { range: "30d", user: "" };
    let section = "overview";
    let auto = AUTO_DEFAULT;                 // chosen refresh interval in ms (0: manual), kept while this instance lives
    let userList = null;                     // the users of the filter, fetched while the dashboard is open and a section uses them
    let usersFlight = null;
    let painted = null;                      // what the body shows: section and a key of the data, to skip a repaint of identical data
    let pageGone = false;                    // pagehide until pageshow
    const cache = new Map();                 // url -> {etag, body} for the conditional requests of the network section
    const net = { spans: {}, period: "last:7", compare: false, a: "prev:7", b: "last:7", overlay: false, markers: new Map() };   // chosen windows and the deployments seen so far (at -> label)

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
        const button = el("button", id === section ? "active" : "");
        button.type = "button";
        button.dataset.section = id;
        if (id === section) button.setAttribute("aria-current", "page");
        button.append(svgIcon(SECTION_ICONS[id]), el("span", "", tr(label)));
        button.addEventListener("click", () => select(id));
        nav.append(button);
      }
      $("dashboard-title").textContent = tr(SECTIONS.find(([id]) => id === section)[1]);
    }

    // a new section: the title and the selection change at once, the view goes to the top and shows placeholders until the data comes
    function select(id) {
      if (id === section && !view.hidden) return;
      section = id;
      // the buttons stay in place (only their state changes): the sidebar handler that closes the phone drawer still finds the clicked one
      for (const button of $("dashboard-nav").children) {
        const on = button.dataset.section === id;
        button.classList.toggle("active", on);
        if (on) button.setAttribute("aria-current", "page"); else button.removeAttribute("aria-current");
      }
      $("dashboard-title").textContent = tr(SECTIONS.find(([key]) => key === id)[1]);
      syncFilters();
      wantUsers();
      view.scrollTop = 0;
      load("switch");
    }

    function skeleton() {
      const body = $("dashboard-body");
      body.replaceChildren();
      const kpis = el("div", "dash-kpis dash-skeleton");
      for (let i = 0; i < 4; i += 1) kpis.append(el("div", "dash-kpi dash-skel-box"));
      const grid = el("div", "dash-grid dash-skeleton");
      for (let i = 0; i < 4; i += 1) grid.append(el("div", "dash-skel-chart"));
      body.append(kpis, grid);
      body.setAttribute("aria-busy", "true");
    }

    // `placeholders`: the body is the skeleton, so it is not dimmed; the spinner is shown over it either way
    function busy(on, placeholders = false) {
      $("dashboard-stage").classList.toggle("loading", on && !placeholders);
      $("dashboard-body").setAttribute("aria-busy", String(on));
      $("dashboard-loading").hidden = !on;
    }

    // the user filter and the period are drawn from what is known; the users are fetched only when a section that uses them is shown
    function paintFilters() {
      const user = $("dashboard-user");
      user.replaceChildren(option("", tr("All users"), !filters.user));
      for (const item of userList || []) if (item.id) user.append(option(item.id, item.name || item.id, item.id === filters.user));
      $("dashboard-range").replaceChildren(...RANGES.map(([id, label]) => option(id, tr(label), id === filters.range)));
      paintAuto();
      wantUsers();
    }

    const pageLive = () => !document.hidden && !pageGone;
    // the users are fetched only for a section that uses them, while the dashboard is open and the page visible; sync retries on return
    function wantUsers() {
      if (!view.hidden && pageLive() && section !== "network" && userList === null && !usersFlight) fetchUsers();
    }

    async function fetchUsers() {
      const controller = new AbortController();
      usersFlight = controller;
      let list = [];
      try { list = await users(controller.signal); } catch { list = []; }
      if (usersFlight !== controller) return;
      usersFlight = null;
      userList = list;
      paintFilters();
    }

    function paintAuto() {
      const select = $("dashboard-auto");
      select.replaceChildren(...AUTO_CHOICES.map(([ms, label]) => option(String(ms), ms ? label : tr(label), ms === auto)));
    }

    function kpiCard(kpi) {
      const card = el("div", "dash-kpi");
      const shown = kpiDisplay(kpi);
      card.append(el("span", "dash-kpi-label", reasonText(kpi.label)));   // a label without a translation shows in English, never a blank page
      if (shown.available) {
        card.append(el("strong", "dash-kpi-value", shown.text));
        return card;
      }
      // reachable by keyboard, announced with its reason, and a tap or Enter shows the reason (a tooltip alone never shows on touch)
      const reason = reasonText(shown.reason);
      const value = el("strong", "dash-kpi-value dash-na", tr("Not available"));
      const why = el("small", "dash-na-reason", reason);
      why.hidden = true;
      why.id = `kpi-why-${kpi.id}`;
      value.tabIndex = 0;
      value.title = reason;
      value.setAttribute("role", "button");
      value.setAttribute("aria-describedby", why.id);
      value.setAttribute("aria-expanded", "false");
      const toggle = () => { why.hidden = !why.hidden; value.setAttribute("aria-expanded", String(!why.hidden)); };
      value.addEventListener("click", toggle);
      value.addEventListener("keydown", (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); toggle(); } });
      card.append(value, why);
      return card;
    }

    function dataTable(columns, rows) {
      const wrap = el("div", "dash-table-wrap");
      const table = el("table", "dash-table");
      const head = el("tr");
      for (const name of columns) head.append(el("th", "", reasonText(name)));
      const thead = el("thead");
      thead.append(head);
      table.append(thead);
      const body = el("tbody");
      for (const row of rows) {
        const line = el("tr");
        row.forEach((cell, index) => line.append(el(index === 0 ? "th" : "td", "", index === 0 && typeof cell === "string" ? labelText(cell) : typeof cell === "string" ? api.cellText(cell, tr) : formatCell(cell))));
        body.append(line);
      }
      table.append(body);
      wrap.append(table);
      return wrap;
    }

    const localTime = (iso) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

    // One tooltip at a time over the whole view: Esc or a tap anywhere else closes it
    let closeTip = null;
    document.addEventListener("keydown", (event) => { if (event.key === "Escape") closeTip?.(); });
    document.addEventListener("pointerdown", (event) => { if (!event.target.closest?.(".dash-marker, .dash-marker-hit")) closeTip?.(); });
    const HIT_SIZE = 32;   // chart units, about 26 CSS px at phone width: a finger can tap the dot (the dot itself is 8 units)

    // The server draws one dot per marker (aria-label "marker <at>"); here each becomes a focusable control with a tooltip
    // and gets a larger transparent circle behind it as the pointer target.
    function markerTips(figure, markers) {
      const byAt = new Map((markers || []).map((marker) => [`marker ${marker.at}`, marker]));
      if (!byAt.size) return;
      let tip = null, owner = null;
      const hide = () => { tip?.remove(); tip = null; owner = null; if (closeTip === hide) closeTip = null; };
      const show = (dot, marker) => {
        if (owner === dot) return;
        closeTip?.();
        owner = dot;
        closeTip = hide;
        tip = el("div", "dash-tip");
        tip.setAttribute("role", "tooltip");
        for (const [name, value] of markerRows(marker, tr, localTime)) {
          const row = el("div", "dash-tip-row");
          row.append(el("span", "dash-tip-name", name), el("span", "", value));
          tip.append(row);
        }
        figure.append(tip);
        const box = figure.getBoundingClientRect(), at = dot.getBoundingClientRect();
        const left = Math.min(Math.max(at.left - box.left + at.width / 2 - tip.offsetWidth / 2, 0), Math.max(box.width - tip.offsetWidth, 0));
        tip.style.left = `${left}px`;
        tip.style.top = `${at.bottom - box.top + 6}px`;
      };
      for (const dot of figure.querySelectorAll("[aria-label^='marker ']")) {
        const marker = byAt.get(dot.getAttribute("aria-label"));
        if (!marker) continue;
        const text = markerRows(marker, tr, localTime).map(([name, value]) => `${name}: ${value}`).join(", ");
        dot.setAttribute("aria-label", text);
        dot.setAttribute("tabindex", "0");
        dot.setAttribute("role", "button");
        dot.classList.add("dash-marker");
        const hit = document.createElementNS("http://www.w3.org/2000/svg", "rect");
        hit.setAttribute("class", "dash-marker-hit");   // the dots sit 6 units below the top edge: the target starts at the edge
        for (const [name, value] of [["x", -HIT_SIZE / 2], ["y", -6], ["width", HIT_SIZE], ["height", HIT_SIZE]]) hit.setAttribute(name, String(value));
        hit.setAttribute("transform", dot.getAttribute("transform") || "");
        hit.setAttribute("aria-hidden", "true");
        dot.before(hit);   // behind the dot, so the dot stays on top
        for (const target of [dot, hit]) {
          // hover is for a mouse or pen only: a touch tap also sends mouse events and would open and close the tip at once
          target.addEventListener("pointerenter", (event) => { if (event.pointerType !== "touch") show(dot, marker); });
          target.addEventListener("pointerleave", (event) => { if (event.pointerType !== "touch" && owner === dot && document.activeElement !== dot) hide(); });
          target.addEventListener("click", () => (owner === dot ? hide() : show(dot, marker)));  // touch: tap toggles
        }
        dot.addEventListener("focus", () => { if (dot.matches(":focus-visible")) show(dot, marker); });   // keyboard focus, not the focus a tap gives
        dot.addEventListener("blur", () => { if (owner === dot) hide(); });
      }
    }

    // an empty chart keeps its box; the server draws its text in English, here it is drawn again in the user's language
    function localizeEmpty(image, spec) {
      const [head, why] = image.querySelectorAll(".mark-text.role-mark text");
      if (!head || !why) return;
      head.textContent = tr("Not available");
      const x = why.querySelector("tspan")?.getAttribute("x") || "0";
      const lines = api.wrapReason(reasonText(spec.empty_reason));
      why.replaceChildren(...lines.map((line, i) => {
        const row = document.createElementNS("http://www.w3.org/2000/svg", "tspan");
        row.setAttribute("x", x);
        if (i) row.setAttribute("dy", "17");
        row.textContent = line;
        return row;
      }));
    }

    // Titles, axis titles, legends and subtitles are drawn by the server in English: each text that has a translation is replaced
    // (a wrapped subtitle is joined, translated and wrapped again); anything else, numbers and data names included, stays as drawn.
    function localizeLabels(image) {
      for (const text of image.querySelectorAll("text")) {
        const spans = [...text.querySelectorAll("tspan")];
        const whole = (spans.length ? spans.map((span) => span.textContent).join(" ") : text.textContent).trim();
        if (!whole) continue;
        let shown;
        try { shown = api.translateText(whole, tr); } catch { continue; }
        if (shown === whole) continue;
        if (!spans.length) { text.textContent = shown; continue; }
        const x = spans[0].getAttribute("x") || "0", dy = spans[1]?.getAttribute("dy") || "15";
        text.replaceChildren(...api.wrapReason(shown).map((line, i) => {
          const row = document.createElementNS("http://www.w3.org/2000/svg", "tspan");
          row.setAttribute("x", x);
          if (i) row.setAttribute("dy", dy);
          row.textContent = line;
          return row;
        }));
      }
    }

    // "(no route template: chats)" is built from a fixed word and a route group: the sentence is translated, the group is kept
    function labelText(text) {
      const match = /^\(no route template: (\w+)\)$/.exec(text);
      return match ? tr("(no route template: {route})", { route: match[1] }) : reasonText(text);
    }

    function chartCard({ spec, svg }) {
      const card = el("section", "dash-card");
      card.setAttribute("aria-label", spec.title);
      const figure = el("div", "dash-chart");
      figure.innerHTML = sanitizeSvg(svg);
      const image = figure.querySelector("svg");
      if (image) { image.setAttribute("role", "img"); image.setAttribute("aria-label", spec.title); }
      if (image && !spec.series.length && spec.empty_reason) localizeEmpty(image, spec);
      else if (image) localizeLabels(image);
      markerTips(figure, spec.markers);
      card.append(figure);
      return card;
    }

    // reasons come from the server in English: translated when known, shown as they are otherwise
    function reasonText(text) {
      try { return tr(text); } catch { return text; }
    }

    function svgIcon(path) {
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("class", "icon");
      svg.setAttribute("viewBox", "0 0 24 24");
      svg.setAttribute("aria-hidden", "true");
      svg.setAttribute("focusable", "false");
      const shape = document.createElementNS("http://www.w3.org/2000/svg", "path");
      shape.setAttribute("d", path);
      svg.append(shape);
      return svg;
    }

    function windowOptions(key) {
      if (key === "period") return NET_PERIODS.map(([id, label]) => [id, tr(label)]);
      const list = NET_WINDOWS.map(([id, label]) => [id, tr(label)]);
      const marks = [...net.markers].sort((x, y) => (x[0] < y[0] ? 1 : -1)).slice(0, 8);
      for (const [at, label] of marks) {
        list.push([`before:${at}`, tr("Before {label}", { label })], [`after:${at}`, tr("After {label}", { label })]);
      }
      return list;
    }

    const spanTime = (iso) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

    function windowSelect(key, labelText) {
      const label = el("label");
      const select = el("select");
      for (const [id, text] of windowOptions(key)) select.append(option(id, text, id === net[key]));
      select.addEventListener("change", () => { net[key] = select.value; load("same"); });
      label.append(el("span", "", labelText), select);
      // the exact span requested, in local time: the end is exclusive, as in the request
      const span = net.spans[key];
      if (span) label.append(el("small", "dash-net-span", `${spanTime(span[0])} \u2192 ${spanTime(span[1])}`));
      return label;
    }

    function netKpiCard([id, label, unit, lowerIsBetter], rows) {
      const view = kpiView(rows.get(id), unit, lowerIsBetter);
      const card = el("div", "dash-kpi dash-net-kpi");
      card.append(el("span", "dash-kpi-label", tr(label)));
      if (!view.available) {
        const value = el("strong", "dash-kpi-value dash-na", tr("Not available"));
        value.title = reasonText(view.reason);
        card.append(value);
        return card;
      }
      const values = el("strong", "dash-kpi-value");
      values.append(view.from, svgIcon("M5 12h14M13 6l6 6-6 6"), view.to);
      const delta = el("span", `dash-delta ${view.verdict}`.trim(), [view.deltaText, view.percentText && `(${view.percentText})`].filter(Boolean).join(" "));
      card.append(values, delta);
      if (view.samples) card.append(el("small", "dash-kpi-samples", tr("samples A / B: {samples}", { samples: view.samples })));
      return card;
    }

    function netChartCard(chart) {
      if (chart.spec.series.length) return chartCard(chart);
      const card = el("section", "dash-card dash-card-empty");
      card.setAttribute("aria-label", chart.spec.title);
      const text = el("p", "dash-na dash-na-small", tr("Not available"));
      text.title = reasonText(chart.spec.empty_reason || "no data");
      card.append(el("h3", "dash-card-title", reasonText(chart.spec.title)), text);
      return card;
    }

    function coverageText(label, win) {
      const share = win.coverage.share;
      const covered = share === null ? tr("coverage not available") : tr("coverage {share}%", { share: Math.round(share * 100) });
      return tr("{label}: {samples} samples, {covered}", { label, samples: win.samples.toLocaleString("en"), covered });
    }

    // the period bar of the network section: the period, and the opt-in switch to two compared periods
    function netBar(body) {
      for (const [key, label] of net.compare ? [["a", "Window A"], ["b", "Window B"]] : [["period", "Period"]]) body.append(windowSelect(key, tr(label)));
      return body;
    }

    function netBarHead() {
      const bar = el("div", "dash-net-bar");
      // same column shape as the period selects (a caption line, then the control): the checkbox row is as tall as a select and sits level with it
      const toggle = el("div", "dash-net-toggle");
      const spacer = el("span", "", "\u00a0");
      spacer.setAttribute("aria-hidden", "true");
      const row = el("label", "dash-net-check");
      const box = el("input");
      box.type = "checkbox";
      box.checked = net.compare;
      box.addEventListener("change", () => { net.compare = box.checked; load("same"); });
      row.append(box, el("span", "", tr("Compare two periods")));
      toggle.append(spacer, row);
      netBar(bar);
      if (net.compare) {
        const mode = el("label");
        const modeSelect = el("select");
        modeSelect.append(option("timeline", tr("Timeline"), !net.overlay), option("overlay", tr("Overlay A and B"), net.overlay));
        modeSelect.addEventListener("change", () => { net.overlay = modeSelect.value === "overlay"; load("same"); });
        mode.append(el("span", "", tr("Charts")), modeSelect);
        bar.append(mode);
      }
      bar.append(toggle, el("p", "dash-net-note", tr("Comparable activity, dashboard excluded")));
      return bar;
    }

    function collectMarkers(compare, data) {
      for (const win of Object.values(compare?.windows || {})) for (const marker of win.markers) net.markers.set(marker.at, marker.label);
      for (const chart of data.charts) for (const marker of chart.spec.markers || []) net.markers.set(marker.at, marker.label);
    }

    function netCharts(body, data) {
      const grid = el("div", "dash-grid dash-net-grid");
      const byId = new Map(data.charts.map((chart) => [chart.spec.id, chart]));
      // only what the server returned: the chosen charts, or its own empty chart when the period holds no samples
      const wanted = NET_CHARTS.map((id) => byId.get(id)).filter(Boolean);
      const shown = wanted.length ? wanted : data.charts;
      grid.append(...shown.map(netChartCard));
      body.append(grid);
      for (const table of data.tables || []) {
        const card = el("section", "dash-card");
        const title = table.window ? `${reasonText(table.title)} (${tr("Window")} ${table.window})` : reasonText(table.title);
        card.append(el("h3", "dash-card-title", title), dataTable(table.columns, table.rows));
        body.append(card);
      }
    }

    function paintNetwork(compare, data) {
      const body = $("dashboard-body");
      body.replaceChildren();
      collectMarkers(compare, data);
      body.append(netBarHead());
      const kpis = el("div", "dash-kpis");
      if (compare) {
        const rows = new Map(compare.metrics.map((row) => [row.id, row]));
        const known = NET_KPIS.filter(([id]) => rows.has(id));
        kpis.append(...known.map((kpi) => netKpiCard(kpi, rows)));
      } else {
        const byId = new Map(data.kpis.map((kpi) => [kpi.id, kpi]));
        const known = NET_KPIS.filter(([id]) => byId.has(id));
        kpis.append(...known.map(([id, label]) => kpiCard({ ...byId.get(id), label })));
      }
      body.append(kpis);
      netCharts(body, data);
      const foot = el("p", "dash-net-foot");
      if (compare) foot.append(coverageText(tr("Window A"), compare.windows.a), el("br"), coverageText(tr("Window B"), compare.windows.b), el("br"));
      foot.append(tr("HTTP bodies after compression, headers and TLS excluded"));
      body.append(foot);
    }

    // what a section needs from the server, as [paintFunction, data] after the conditional reads
    async function fetchNetwork(signal) {
      const now = Date.now();
      const get = (url) => cachedJson(cache, url, conditional, signal);
      if (!net.compare) {
        // one period, one request: the timeline never asks for the comparison
        const [start, end] = resolveWindow(net.period, now);
        net.spans = { period: [start, end] };
        return { compare: null, data: await get(dashboardUrl("network", { start, end }, theme())) };
      }
      const a = resolveWindow(net.a, now), b = resolveWindow(net.b, now);
      net.spans = { a, b };
      const [start, end] = spanOf(a, b);
      const [compare, data] = await Promise.all([
        get(compareUrl(a, b)), get(dashboardUrl("network", { start, end, a, b, overlay: net.overlay }, theme())),
      ]);
      return { compare, data };
    }

    // ---- Tokens: function view, a Provider / Model toggle for the token and cache charts, and the prompt-cache section
    // "provider" (default) or "model": which breakdown the token and cache charts show. The server draws only that one, so a
    // change asks for the other variant (the cached copy and the 304 answer keep it quick); it lasts while this instance lives.
    let tokenMode = "provider";

    // one short line under each figure (the count it rests on); the full explanations are in the details below the cards
    const CACHE_NOTES = {
      cache_reuse: (k) => tr("n = {count}", { count: k.samples }),
      cache_retention: (k) => tr("n = {count}", { count: k.samples }),
      cache_retention_proxy: (k) => tr("n = {count} · approximation", { count: k.samples }),
      cache_full_losses: (k) => tr("of {count}", { count: k.samples }),
      cache_partial_losses: (k) => tr("of {count} · provisional", { count: k.samples }),
      cache_comparable: () => tr("calls"),
      cache_coverage: (k) => tr("of {count} calls", { count: k.samples }),
      cache_write_tokens: (k) => tr("n = {count}", { count: k.samples }),
    };
    const CACHE_HELP = [
      ["Reuse", "Cache read over input, weighted, for successful calls that reported both."],
      ["Retention · Anthropic", "Exact basis: the previous call's cache read + write; only comparable calls."],
      ["Retention · OpenAI (est.)", "Estimate: the previous call's input as a proxy, because no cache write is reported."],
      ["Partial losses", "Comparable calls that kept more than 0 but less than 95% of the previous cache; the 95% threshold is provisional."],
      ["Full losses", "Comparable calls that read 0 from a previous cache that existed."],
      ["Comparable calls", "Calls whose previous call has a valid cache figure to compare with."],
      ["Cache coverage", "Share of calls that reported both input and cache read tokens."],
      ["Cache writes", "Cache write tokens as reported; only some providers report them."],
    ];

    function noteKpi(kpi) {
      const card = kpiCard(kpi);
      const note = CACHE_NOTES[kpi.id];
      if (note) card.append(el("small", "dash-kpi-samples", note(kpi)));
      return card;
    }

    function kpiRow(list, className) {
      const row = el("div", className);
      row.append(...list.map(noteKpi));
      return row;
    }

    function modeToggle() {
      const group = el("div", "dash-toggle");
      group.setAttribute("role", "group");
      group.setAttribute("aria-label", tr("Group token and cache charts by"));
      for (const [id, label] of [["provider", "Provider"], ["model", "Model"]]) {
        const button = el("button", "", tr(label));
        button.type = "button";
        button.setAttribute("aria-pressed", String(id === tokenMode));
        button.addEventListener("click", () => {
          if (tokenMode === id) return;
          tokenMode = id;
          for (const other of group.children) other.setAttribute("aria-pressed", String(other === button));
          load("same");    // the charts of the old variant stay, dimmed, until the other arrives
        });
        group.append(button);
      }
      return group;
    }

    // One row per provider and model: the pair is the unit (a model on two providers is two rows), figures as a small list so
    // a phone shows them without sideways scrolling. A figure nobody reported is "Not available", never 0.
    function breakdownList(table) {
      const list = el("ul", "dash-cache-rows");
      table.rows.forEach((row) => {
        const get = (name) => row[table.columns.indexOf(name)];
        const item = el("li", "dash-cache-row");
        const provider = String(get("Provider"));
        const model = String(get("Model"));
        item.append(el("strong", "dash-cache-name", api.translatePair(`${provider}${PAIR_SEP}${model}`, tr)));
        const grid = el("dl", "dash-cache-fig");
        const add = (name, value, extra) => {
          const box = el("div");
          box.append(el("dt", "", tr(name)), el("dd", value === null || value === undefined ? "dash-na" : "", value === null || value === undefined ? tr("Not available") : value));
          if (extra) box.append(el("small", "dash-kpi-samples", extra));
          grid.append(box);
        };
        const n = (value) => (value === null || value === undefined ? undefined : tr("{count} calls", { count: formatCell(value) }));
        add("Reuse", get("Reuse"), n(get("Reuse calls")));
        add("Estimated retention", get("Estimated retention"),
          get("Retention basis") ? `${api.cellText(get("Retention basis"), tr)}; ${n(get("Comparable calls"))}` : undefined);
        add("Full losses", get("Full losses") === null ? null : formatCell(get("Full losses")), n(get("Comparable calls")));
        add("Partial losses (provisional)", get("Partial losses (provisional)") === null ? null : formatCell(get("Partial losses (provisional)")), n(get("Comparable calls")));
        add("Input tokens", get("Input tokens") === null ? null : formatCell(get("Input tokens")));
        add("Cache read tokens", get("Cache read tokens") === null ? null : formatCell(get("Cache read tokens")));
        add("Cache write tokens", get("Cache write tokens") === null ? null : formatCell(get("Cache write tokens")));
        item.append(grid);
        list.append(item);
      });
      return list;
    }

    function paintTokens(data) {
      const byId = new Map(data.charts.map((chart) => [chart.spec.id, chart]));
      const body = $("dashboard-body");
      if (!byId.has("cache_retention_histogram")) return paint(data, true);
      body.replaceChildren();
      const isCache = (kpi) => kpi.id.startsWith("cache_");
      const tokenKpis = data.kpis.filter((kpi) => !isCache(kpi));
      const cacheKpis = new Map(data.kpis.filter(isCache).map((kpi) => [kpi.id, kpi]));
      const pick = (...ids) => ids.map((id) => cacheKpis.get(id)).filter(Boolean);
      const modeId = (provider, model) => (byId.has(model) ? model : provider);   // the server sent one of the two
      const charts = (...ids) => ids.map((id) => byId.get(id)).filter(Boolean);
      const grid = (list) => { const g = el("div", "dash-grid"); g.append(...list.map(chartCard)); return g; };

      if (tokenKpis.length) body.append(kpiRow(tokenKpis, "dash-kpis"));
      const bar = el("div", "dash-tokens-bar");
      bar.append(modeToggle());
      body.append(bar);
      body.append(grid(charts("tokens_area", modeId("tokens_provider", "tokens_provider_model"), "tokens_io", "tokens_share", "tokens_unknown")));

      const cacheBox = el("section", "dash-cache");
      cacheBox.setAttribute("aria-labelledby", "dash-cache-title");
      const title = el("h3", "dash-section-title", tr("Prompt cache"));
      title.id = "dash-cache-title";
      cacheBox.append(title, el("p", "dash-net-note dash-cache-intro",
        tr("Chat replies and task workers that finished. Each chat or task keeps its own previous cache, so contexts are never mixed. Retention is an estimate.")));
      cacheBox.append(kpiRow(pick("cache_reuse", "cache_retention", "cache_retention_proxy", "cache_partial_losses", "cache_full_losses",
        "cache_comparable", "cache_coverage", "cache_write_tokens"), "dash-kpis dash-cache-kpis"));
      const help = el("details", "dash-cache-help");
      help.append(el("summary", "", tr("How these figures are calculated")));
      const defs = el("dl", "dash-cache-fig");
      for (const [name, text] of CACHE_HELP) { const box = el("div"); box.append(el("dt", "", tr(name)), el("dd", "dash-cache-def", tr(text))); defs.append(box); }
      help.append(defs);
      cacheBox.append(help);
      cacheBox.append(grid(charts(modeId("cache_retention_provider", "cache_retention_model"), "cache_retention_histogram",
        modeId("cache_reuse_provider", "cache_reuse_model"))));
      const tables = new Map(data.tables.map((table) => [table.id, table]));
      const breakdown = tables.get("cache_breakdown");
      if (breakdown && breakdown.rows.length) {
        const card = el("section", "dash-card");
        card.append(el("h3", "dash-card-title", reasonText(breakdown.title)), breakdownList(breakdown));
        cacheBox.append(card);
      }
      const details = el("details", "dash-card dash-cache-details");
      details.append(el("summary", "", tr("Details by function, call position and exclusions")));
      for (const id of ["cache_functions", "cache_steps", "cache_exclusions"]) {
        const table = tables.get(id);
        if (!table) continue;
        details.append(el("h4", "dash-card-title", reasonText(table.title)));
        if (table.rows.length) details.append(dataTable(table.columns, table.rows));
        else details.append(el("p", "dash-na-reason", tr("No rows in this window")));
      }
      cacheBox.append(details);
      body.append(cacheBox);
    }

    function paint(data, generic) {
      if (section === "tokens" && !generic) return paintTokens(data);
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
        card.append(el("h3", "dash-card-title", reasonText(table.title)), dataTable(table.columns, table.rows));
        body.append(card);
      }
    }

    // the network windows replace the period; its samples carry no user, so the user filter is off there
    function syncFilters() {
      const network = section === "network";
      $("dashboard-range").closest("label").hidden = network;
      const user = $("dashboard-user");
      user.closest("label").hidden = network;   // its samples carry no user: the filter does not apply
    }

    // the request instant of the server is in `filters`; the rest of the body is what the page shows
    const dataKey = (value) => JSON.stringify(value, (key, item) => (key === "filters" ? undefined : item));

    // the user is working inside the body (a focused control or a selection): a refresh by the timer leaves it alone
    function userIsInside(body) {
      if (body.contains(document.activeElement) && document.activeElement !== body) return true;
      const selection = document.getSelection?.();
      return Boolean(selection && !selection.isCollapsed && selection.anchorNode && body.contains(selection.anchorNode));
    }

    // kind "switch": a new section, placeholders at once; "auto": the timer, nothing dims or announces; anything else keeps the old
    // content, dimmed, until the answer comes
    async function run(kind, signal) {
      const quiet = kind === "auto";
      if (!quiet) {
        $("dashboard-error").textContent = "";
        $("dashboard-status").textContent = tr("Loading…");
        if (kind === "switch") { skeleton(); busy(true, true); painted = null; } else busy(true);
      }
      const asked = section;
      try {
        syncFilters();
        const got = asked === "network"
          ? await fetchNetwork(signal)
          : { compare: null, data: await cachedJson(cache, dashboardUrl(asked, asked === "tokens" ? { ...filters, variant: tokenMode } : filters, theme()), conditional, signal) };
        if (signal.aborted) return;
        busy(false);
        $("dashboard-status").textContent = "";
        $("dashboard-error").textContent = "";
        const key = `${asked}\n${dataKey([got, net.spans])}`;
        const body = $("dashboard-body");
        if (quiet && painted === key) return;                  // nothing changed: the page stays as it is
        if (quiet && userIsInside(body)) return;               // the next tick tries again
        const top = view.scrollTop;
        if (asked === "network") paintNetwork(got.compare, got.data); else paint(got.data);
        painted = key;
        if (quiet) view.scrollTop = top;
      } catch (err) {
        if (signal.aborted) return;
        busy(false);
        if (kind === "switch") $("dashboard-body").replaceChildren();
        $("dashboard-status").textContent = "";
        $("dashboard-error").textContent = err.message;
        if (kind === "switch") painted = null;
      }
    }

    const refresher = createRefresher({
      run, isVisible: () => pageLive(), intervalMs: auto,
      now: timers.now, setTimer: timers.setTimer, clearTimer: timers.clearTimer,
    });
    const load = (kind = "same") => refresher.start(kind);

    // tab hidden, window minimised or page leaving: whatever is in flight stops and no timer runs until it is visible again
    function visibility() {
      if (!pageLive()) { usersFlight?.abort(); usersFlight = null; }
      refresher.sync();
      wantUsers();
      if (!refresher.running && view.hidden === false) { busy(false); $("dashboard-status").textContent = ""; }
    }
    document.addEventListener("visibilitychange", visibility);
    globalThis.addEventListener?.("pagehide", () => { pageGone = true; visibility(); });
    globalThis.addEventListener?.("pageshow", () => { pageGone = false; visibility(); });

    $("dashboard-user").addEventListener("change", (event) => { filters.user = event.target.value; load(); });
    $("dashboard-range").addEventListener("change", (event) => { filters.range = event.target.value; load(); });
    $("dashboard-refresh").addEventListener("click", () => load("same"));
    $("dashboard-auto").addEventListener("change", (event) => { auto = Number(event.target.value); refresher.setInterval(auto); });

    return {
      show() {
        view.hidden = false;
        refresher.open();
        paintNav();
        paintFilters();
        view.scrollTop = 0;
        load("switch");
      },
      hide() {
        view.hidden = true;
        refresher.close();
        usersFlight?.abort();
        usersFlight = null;
        userList = null;
        busy(false);
      },
      // a language change: nothing is fetched while the dashboard is closed
      relabel() { paintNav(); if (!view.hidden) paintFilters(); },
    };
  };

  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Dashboard = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
