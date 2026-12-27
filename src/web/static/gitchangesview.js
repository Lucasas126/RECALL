// Drawing of the Changes section (the plain description comes from gitchanges.js). Every text goes in with textContent or
// setAttribute, never as markup. The caller passes its own element, icon and translation helpers and the handlers, so the
// panel keeps one set of tokens and this file holds no state.
"use strict";

(function (root) {
  const GitChanges = (typeof module !== "undefined" && module.exports) ? require("./gitchanges.js") : root.GitChanges;
  const INDENT_PX = 14;   // nesting moves only the name cell; the right-hand tracks stay where they are (see filepanel.css)

  // One file of a comparison (also the files of one commit): name cell and the fixed +, -, status tracks. `h` is { el, icon, t }.
  function diffRow({ el }, f, name, depth, withFolder, on = {}) {
    const mono = (cls, text) => el("span", `fp-chcell fp-chcell-${cls}`, text);
    const e = f.entry;
    // a supported file of a comparison opens as a diff tab: a real button (Enter and Space work natively)
    const opens = Boolean(on.canOpenCompare && on.canOpenCompare(e));
    const row = el(opens ? "button" : "div", opens ? "fp-chrow fp-chrow-dif fp-chopen" : "fp-chrow fp-chrow-dif");
    if (opens) {
      row.type = "button";
      row.dataset.gp = `row:diff:${e.path}`;   // the row a diff tab came from, so Esc / Back can focus it again
      row.addEventListener("click", (event) => on.openCompare(e, event, row.dataset.gp));
      row.addEventListener("dblclick", () => on.keepCompare(e));
    } else row.setAttribute("role", "group");
    row.setAttribute("aria-label", f.label);
    const nm = el("span", "fp-chname");
    if (depth) nm.style.paddingLeft = `${depth * INDENT_PX}px`;
    const top = el("span", "fp-chtop");
    const base = el("span", "fp-chbase", name);
    base.title = e.path;
    top.append(base);
    if (e.old_path) top.append(el("span", "fp-chfrom", `\u2190 ${withFolder ? e.old_path.split("/").pop() : e.old_path}`));
    nm.append(top);
    if (withFolder && e.path.includes("/")) nm.append(el("span", "fp-chdir", e.path.split("/").slice(0, -1).join("/")));
    row.append(nm);
    if (f.meta) row.append(mono(`meta${f.meta.mono ? " fp-chcell-mono" : ""}`, f.meta.word));
    else row.append(mono("add", f.add), mono("del", f.del));
    const st = el("span", "fp-chcell fp-chcell-st");
    const g = el("span", `fp-glyph fp-glyph-${f.mark.tone}`, f.mark.letter);
    g.setAttribute("role", "img");
    g.setAttribute("aria-label", f.mark.label);
    g.title = f.mark.label;
    st.append(g);
    row.append(st);
    return row;
  }

  // A folder row of a tree: a button with its count.
  function foldRow({ el, icon }, r, on) {
    const b = el("button", "fp-chrow fp-chfold");
    b.type = "button";
    b.dataset.gp = `fold:${r.path}`;
    b.setAttribute("aria-expanded", String(r.open));
    b.setAttribute("aria-label", r.label);
    b.title = r.path;
    const nm = el("span", "fp-chname");
    if (r.depth) nm.style.paddingLeft = `${r.depth * INDENT_PX}px`;
    nm.append(icon(r.open ? "chevron" : "chevronright"), el("span", "fp-chbase", r.name));
    b.append(nm, el("span", "fp-chcount", String(r.count)));
    b.addEventListener("click", () => on.toggleFolder(r.path));
    return b;
  }

  // The files of a comparison or of one commit as a list or as a tree of the changed paths: `v.mode` "list" | "tree", `v.files`
  // (list) or `v.rows` (tree) from GitChanges.diffFields / treeRows. Used by the Branch comparison and the commit detail.
  function diffFiles(h, v, on) {
    const { el, t } = h;
    const ul = el("ul", "fp-chrows");
    if (v.mode === "tree") {
      ul.setAttribute("role", "tree");
      for (const r of v.rows) {
        const li = el("li");
        li.setAttribute("role", "treeitem");
        if (r.type === "dir") { li.setAttribute("aria-expanded", String(r.open)); li.append(foldRow(h, r, on)); }
        else li.append(diffRow(h, r, r.name, r.depth + 1, false, on));
        ul.append(li);
      }
    } else {
      ul.setAttribute("aria-label", t("Changed files"));
      for (const f of v.files) {
        const li = el("li");
        li.append(diffRow(h, f, f.entry.path.split("/").pop(), 0, true, on));
        ul.append(li);
      }
    }
    return ul;
  }

  // The fold-all button (tree only) and the list/tree toggle, shared by every view that draws files.
  function viewControls({ el, icon, t }, v, on) {
    const button = (cls, label, name, click) => {
      const b = el("button", cls);
      b.type = "button";
      b.title = label;
      b.setAttribute("aria-label", label);
      b.append(icon(name));
      b.addEventListener("click", click);
      return b;
    };
    const out = [];
    if (v.mode === "tree" && v.dirPaths.length) {
      const label = v.allFolded ? t("Expand all folders") : t("Collapse all folders");
      out.push(button("icon-btn fp-btn", label, v.allFolded ? "expand" : "collapse", () => on.foldAll(v.dirPaths, !v.allFolded)));
    }
    const toggle = el("div", "fp-viewtoggle");
    toggle.setAttribute("role", "group");
    toggle.setAttribute("aria-label", t("List shape"));
    for (const [id, name, label] of [["list", "list", t("View as list")], ["tree", "tree", t("View as tree")]]) {
      const b = button("fp-viewbtn", label, name, () => on.setView(id));
      b.dataset.gp = `view:${id}`;
      b.setAttribute("aria-pressed", String(v.mode === id));
      toggle.append(b);
    }
    out.push(toggle);
    return out;
  }

  function draw({ el, icon, t }, v, on) {
    const wrap = el("div", "fp-changes");
    // toolbar: refresh, collapse/expand all (tree only) and the list/tree toggle
    const bar = el("div", "fp-chbar");
    const seg = el("div", "fp-chseg");
    seg.setAttribute("role", "group");
    seg.setAttribute("aria-label", t("Which changes"));
    for (const [id, label, hint] of [["work", t("Local"), t("Uncommitted changes of the working tree")], ["compare", t("Branch"), t("Commits of this branch since the common base with another")]]) {
      const b = el("button", "fp-chsegbtn", label);
      b.type = "button";
      b.title = hint;
      b.dataset.gp = `mode:${id}`;
      b.setAttribute("aria-pressed", String(v.section === id));
      b.addEventListener("click", () => on.setMode(id));
      seg.append(b);
    }
    bar.append(seg, el("span", "fp-spacer"));
    bar.append(...viewControls({ el, icon, t }, v, on));
    wrap.append(bar);

    const isCompare = v.section === "compare";
    const h = { el, icon, t };
    if (isCompare) {
      const line = el("div", "fp-chline");
      line.append(el("span", "fp-mono", v.compare.headLabel || t("This branch")), el("span", "", t("against")));
      const ref = el("button", "fp-chref");
      ref.type = "button";
      ref.dataset.gp = "ref";
      ref.setAttribute("aria-haspopup", "menu");
      ref.setAttribute("aria-expanded", "false");
      ref.setAttribute("aria-label", t("Reference branch: {name}", { name: v.compare.ref }));
      ref.append(el("span", "fp-chrefname", v.compare.ref), icon("chevron"));
      if (!v.compare.choices.length) ref.setAttribute("disabled", "true");
      else ref.addEventListener("click", () => on.pickRef(ref, v.compare.choices));
      line.append(ref);
      wrap.append(line);
    }
    if (v.status === "loading") { const n = el("p", "fp-note", t("Reading the status…")); n.setAttribute("role", "status"); wrap.append(n); return wrap; }
    if (v.status !== "ready") {
      if (v.error) { const n = el("p", "fp-note fp-error", v.error.message); n.setAttribute("role", "alert"); wrap.append(n); }
      return wrap;
    }
    if (isCompare && v.compare.totals) {
      const tot = v.compare.totals;
      const line = el("div", "fp-chline");
      line.append(el("span", "", GitChanges.filesLabel(tot.files, t)));
      const sum = el("span", "fp-mono");
      sum.append(el("span", "fp-chadd", `+${tot.additions}`), " ", el("span", "fp-chdel", `\u2212${tot.deletions}`));
      line.append(sum, el("span", "", t("base {id}", { id: "" }).trim()), el("span", "fp-mono", v.compare.base));
      wrap.append(line);
    }
    if (!isCompare && v.head) {
      const line = el("div", "fp-chline");
      line.append(el("span", "fp-mono", v.head.label));
      if (v.head.upstream) line.append(el("span", "fp-mono", `\u2191${v.head.upstream.ahead} \u2193${v.head.upstream.behind}`));
      wrap.append(line);
    }
    if (v.partial) { const n = el("p", "fp-note fp-chwarn", t("Partial list: protected paths were left out.")); n.setAttribute("role", "status"); wrap.append(n); }
    if (v.empty) {
      wrap.append(el("p", "fp-note", isCompare ? v.compare.emptyText : t("No changes outside the exclusions.")), el("p", "fp-note fp-chfoot", v.note));
      return wrap;
    }
    // One fixed right-hand column holds every mark of the row (the staged one first, outlined); the glyphs are centred in it.
    const badges = (...marks) => {
      const c = el("span", "fp-chcell fp-chcell-badges");
      for (const mark of marks) {
        if (!mark) continue;
        const g = el("span", `fp-glyph fp-glyph-${mark.tone}${mark.staged ? " fp-glyph-staged" : ""}`, mark.letter);
        g.setAttribute("role", "img");
        g.setAttribute("aria-label", mark.label);
        g.title = mark.label;
        c.append(g);
      }
      return c;
    };
    const fileRow = (entry, name, depth, staged, unstaged, withFolder, section) => {
      // a tracked, textual change opens as a diff tab: a real button (Enter and Space work natively), nothing else is clickable
      const opens = Boolean(on.canOpen && on.canOpen(entry));
      const row = el(opens ? "button" : "div", opens ? "fp-chrow fp-chopen" : "fp-chrow");
      if (opens) {
        row.type = "button";
        row.dataset.gp = `row:${section}:${entry.path}`;   // section: staged / unstaged / conflicts group or "tree"
        row.addEventListener("click", (event) => on.openChange(entry, event, row.dataset.gp));
        row.addEventListener("dblclick", () => on.keepChange(entry));
      } else row.setAttribute("role", "group");
      row.setAttribute("aria-label", [entry.path, entry.orig_path ? t("renamed from {path}", { path: entry.orig_path }) : "", [staged, unstaged].filter(Boolean).map((m) => m.label).join("; ")].filter(Boolean).join(". "));
      const nm = el("span", "fp-chname");
      if (depth) nm.style.paddingLeft = `${depth * INDENT_PX}px`;
      const top = el("span", "fp-chtop");
      const base = el("span", "fp-chbase", name);
      base.title = entry.path;
      top.append(base);
      if (entry.orig_path) top.append(el("span", "fp-chfrom", `\u2190 ${withFolder ? entry.orig_path.split("/").pop() : entry.orig_path}`));
      // the folder sits after the name in the same line when there is room (the stylesheet wraps it to its own narrow line otherwise)
      if (withFolder && entry.path.includes("/")) top.append(el("span", "fp-chdir", entry.path.replace(/\/$/, "").split("/").slice(0, -1).join("/")));
      nm.append(top);
      if (entry.conflict) nm.append(el("span", "fp-chdir fp-chconf", entry.conflict));
      row.append(nm, badges(staged, unstaged));
      return row;
    };
    if (isCompare) wrap.append(diffFiles(h, v, on));
    else if (v.mode === "tree") {
      const ul = el("ul", "fp-chrows");
      ul.setAttribute("role", "tree");
      for (const r of v.rows) {
        const li = el("li");
        li.setAttribute("role", "treeitem");
        if (r.type === "dir") { li.setAttribute("aria-expanded", String(r.open)); li.append(foldRow(h, r, on)); }
        else li.append(fileRow(r.entry, r.name, r.depth + 1, r.staged, r.unstaged, false, "tree"));
        ul.append(li);
      }
      wrap.append(ul);
    } else {
      for (const g of v.groups) {
        const hd = el("h3", "fp-chgroup");
        const toggle = el("button", "fp-chghead");
        toggle.type = "button";
        toggle.dataset.gp = `group:${g.id}`;
        toggle.setAttribute("aria-expanded", String(g.open !== false));
        toggle.setAttribute("aria-label", `${g.title} (${g.count})`);
        toggle.append(icon(g.open === false ? "chevronright" : "chevron"), el("span", "fp-chgtitle", g.title), el("span", "fp-chgcount", String(g.count)));
        toggle.addEventListener("click", () => on.toggleGroup && on.toggleGroup(g.id));
        hd.append(toggle);
        wrap.append(hd);
        if (g.open === false) continue;
        const ul = el("ul", "fp-chrows");
        ul.setAttribute("aria-label", g.title);
        for (const item of g.items) {
          const li = el("li");
          const e = item.entry;
          const staged = g.id === "staged" ? item.mark : null;
          const unstaged = g.id === "staged" ? null : item.mark;
          li.append(fileRow(e, e.path.replace(/\/$/, "").split("/").pop() + (e.is_dir ? "/" : ""), 0, staged, unstaged, true, g.id));
          ul.append(li);
        }
        wrap.append(ul);
      }
    }
    wrap.append(el("p", "fp-note fp-chfoot", v.note));
    return wrap;
  }

  // The text of a section tab with its count (plain text; the panel draws the number in its own span) and its spoken name.
  const tabLabel = ({ t }, label, count) => (count ? `${label} ${count.label}` : label);
  const tabAria = ({ t }, label, count) => {
    if (!count) return label;
    return count.partial ? t("{label}, at least {n} changed paths", { label, n: count.n }) : t("{label}, {n} changed paths", { label, n: count.n });
  };
  const api = { draw, diffFiles, viewControls, INDENT_PX, tabLabel, tabAria };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GitChangesView = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
