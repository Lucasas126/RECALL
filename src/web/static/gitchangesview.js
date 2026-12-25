// Drawing of the Changes section (the plain description comes from gitchanges.js). Every text goes in with textContent or
// setAttribute, never as markup. The caller passes its own element, icon and translation helpers and the handlers, so the
// panel keeps one set of tokens and this file holds no state.
"use strict";

(function (root) {
  const INDENT_PX = 14;   // nesting moves only the name cell; the right-hand tracks stay where they are (see filepanel.css)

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
    const button = (cls, label, name, click) => {
      const b = el("button", cls);
      b.type = "button";
      b.title = label;
      b.setAttribute("aria-label", label);
      b.append(icon(name));
      b.addEventListener("click", click);
      return b;
    };
    if (v.mode === "tree" && v.dirPaths.length) {
      const label = v.allFolded ? t("Expand all folders") : t("Collapse all folders");
      bar.append(button("icon-btn fp-btn", label, v.allFolded ? "expand" : "collapse", () => on.foldAll(v.dirPaths, !v.allFolded)));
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
    bar.append(toggle);
    wrap.append(bar);

    const isCompare = v.section === "compare";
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
      line.append(el("span", "", t("{n} files", { n: tot.files })));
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
    const mono = (cls, text) => el("span", `fp-chcell fp-chcell-${cls}`, text);
    const diffRow = (f, name, depth, withFolder) => {
      const e = f.entry;
      const row = el("div", "fp-chrow fp-chrow-dif");
      row.setAttribute("role", "group");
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
    };
    const cell = (kind, mark) => {
      const c = el("span", `fp-chcell fp-chcell-${kind}`);
      if (mark) {
        const g = el("span", `fp-glyph fp-glyph-${mark.tone}${mark.staged ? " fp-glyph-staged" : ""}`, mark.letter);
        g.setAttribute("role", "img");
        g.setAttribute("aria-label", mark.label);
        g.title = mark.label;
        c.append(g);
      }
      return c;
    };
    const fileRow = (entry, name, depth, staged, unstaged, withFolder) => {
      const row = el("div", "fp-chrow");
      row.setAttribute("role", "group");
      row.setAttribute("aria-label", [entry.path, entry.orig_path ? t("renamed from {path}", { path: entry.orig_path }) : "", [staged, unstaged].filter(Boolean).map((m) => m.label).join("; ")].filter(Boolean).join(". "));
      const nm = el("span", "fp-chname");
      if (depth) nm.style.paddingLeft = `${depth * INDENT_PX}px`;
      const top = el("span", "fp-chtop");
      const base = el("span", "fp-chbase", name);
      base.title = entry.path;
      top.append(base);
      if (entry.orig_path) top.append(el("span", "fp-chfrom", `\u2190 ${withFolder ? entry.orig_path.split("/").pop() : entry.orig_path}`));
      nm.append(top);
      if (withFolder && entry.path.includes("/")) nm.append(el("span", "fp-chdir", entry.path.replace(/\/$/, "").split("/").slice(0, -1).join("/")));
      if (entry.conflict) nm.append(el("span", "fp-chdir fp-chconf", entry.conflict));
      row.append(nm, cell("staged", staged), cell("unstaged", unstaged));
      return row;
    };
    if (v.mode === "tree") {
      const ul = el("ul", "fp-chrows");
      ul.setAttribute("role", "tree");
      for (const r of v.rows) {
        const li = el("li");
        li.setAttribute("role", "treeitem");
        if (r.type === "dir") {
          li.setAttribute("aria-expanded", String(r.open));
          const b = el("button", "fp-chrow fp-chfold");
          b.type = "button";
          b.dataset.gp = `fold:${r.path}`;
          b.setAttribute("aria-expanded", String(r.open));
          b.setAttribute("aria-label", r.label);
          b.title = r.path;
          const nm = el("span", "fp-chname");
          if (r.depth) nm.style.paddingLeft = `${r.depth * INDENT_PX}px`;
          nm.append(icon(r.open ? "chevron" : "chevronright"), el("span", "fp-chbase", r.name));
          const count = el("span", "fp-chcount", String(r.count));
          b.append(nm, count);
          b.addEventListener("click", () => on.toggleFolder(r.path));
          li.append(b);
        } else if (isCompare) {
          li.append(diffRow(r, r.name, r.depth + 1, false));
        } else {
          li.append(fileRow(r.entry, r.name, r.depth + 1, r.staged, r.unstaged, false));
        }
        ul.append(li);
      }
      wrap.append(ul);
    } else if (isCompare) {
      const ul = el("ul", "fp-chrows");
      ul.setAttribute("aria-label", t("Changed files"));
      for (const f of v.files) {
        const li = el("li");
        li.append(diffRow(f, f.entry.path.split("/").pop(), 0, true));
        ul.append(li);
      }
      wrap.append(ul);
    } else {
      for (const g of v.groups) {
        const h = el("h3", "fp-chgroup", `${g.title} (${g.count})`);
        const ul = el("ul", "fp-chrows");
        ul.setAttribute("aria-label", g.title);
        for (const item of g.items) {
          const li = el("li");
          const e = item.entry;
          const staged = g.id === "staged" ? item.mark : null;
          const unstaged = g.id === "staged" ? null : item.mark;
          li.append(fileRow(e, e.path.replace(/\/$/, "").split("/").pop() + (e.is_dir ? "/" : ""), 0, staged, unstaged, true));
          ul.append(li);
        }
        wrap.append(h, ul);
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
  const api = { draw, INDENT_PX, tabLabel, tabAria };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GitChangesView = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
