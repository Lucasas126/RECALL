// Drawing of the commit detail (the plain description comes from gitcommit.js). Every text goes in with textContent or
// setAttribute, never as markup. The file rows and the list/tree controls are the ones of the Changes section (gitchangesview.js),
// so a commit's files sit in the same fixed name, +, - and status tracks. The caller passes its own element, icon and translation
// helpers and the handlers; this file holds no state.
"use strict";

(function (root) {
  const GitChanges = (typeof module !== "undefined" && module.exports) ? require("./gitchanges.js") : root.GitChanges;
  const GitChangesView = (typeof module !== "undefined" && module.exports) ? require("./gitchangesview.js") : root.GitChangesView;
  const BACK_KEY = "commit:back";

  function draw({ el, icon, t }, v, on) {
    const h = { el, icon, t };
    const wrap = el("div", "fp-cdetail");
    const button = (key, cls, label, click) => {
      const b = el("button", cls, label);
      b.type = "button";
      b.dataset.gp = key;
      b.addEventListener("click", click);
      return b;
    };
    // header: Back, then "Commit <short id>" and what kind of commit it is
    const head = el("div", "fp-dochead");
    const back = el("button", "icon-btn fp-btn");
    back.type = "button";
    back.dataset.gp = BACK_KEY;
    back.title = t("Back to the history");
    back.setAttribute("aria-label", t("Back to the history"));
    back.append(icon("back"));
    back.addEventListener("click", () => on.back());
    const title = el("div", "fp-doctitle");
    const name = el("span", "fp-docname", `${t("Commit")} `);
    name.append(el("span", "fp-cid", v.short));
    title.append(name);
    if (v.subtitle) title.append(el("span", "fp-docpath", v.subtitle));
    head.append(back, title);
    wrap.append(head);

    const body = el("div", "fp-cbody");
    wrap.append(body);
    const parentChoice = () => {
      const set = el("div", "fp-cparents");
      set.setAttribute("role", "group");
      set.setAttribute("aria-label", t("Compare with parent"));
      set.append(el("span", "fp-cplabel", t("Compare with parent")));
      for (const p of v.parents) {
        const b = el("button", "fp-chsegbtn fp-cpbtn");
        b.type = "button";
        b.dataset.gp = `parent:${p.index}`;
        b.title = p.label;
        b.setAttribute("aria-pressed", String(p.checked));
        b.append(`${p.index} \u00b7 `, el("span", "fp-cid", p.short));
        b.addEventListener("click", () => on.setParent(p.index));
        set.append(b);
      }
      return set;
    };
    if (v.status === "loading") {
      // the parent choice stays while another parent reads, so the keyboard focus is not lost to the redraw
      if (v.parents.length) { const info = el("div", "fp-cinfo"); info.append(parentChoice()); body.append(info); }
      const n = el("p", "fp-note", t("Reading the commit…"));
      n.setAttribute("role", "status");
      body.append(n);
      return wrap;
    }
    if (v.status !== "ready") {
      if (v.error) {
        const n = el("p", "fp-note fp-error", v.error.message);
        n.setAttribute("role", "alert");
        n.append(" ", button("commit:retry", "fp-hbtn", t("Try again"), () => on.retry()));
        body.append(n);
      }
      return wrap;
    }

    // who, when, what
    const info = el("div", "fp-cinfo");
    info.append(el("h3", "fp-csubject", v.subject));
    const by = [v.author, v.dateText].filter(Boolean).join(" \u00b7 ");
    if (by) info.append(el("div", "fp-cby", by));
    const idline = el("div", "fp-cidline");
    idline.append(el("span", "fp-cid", v.short));
    const copy = el("button", "fp-hbtn fp-ccopy");
    copy.type = "button";
    copy.dataset.gp = "commit:copy";
    copy.title = t("Copy the full commit id");
    copy.setAttribute("aria-label", t("Copy the full commit id"));
    copy.append(icon("copy"), t("Copy id"));
    copy.addEventListener("click", () => on.copy(v.full));
    const live = el("span", "fp-ccopied", v.copy === "done" ? t("Copied") : "");
    live.setAttribute("aria-live", "polite");
    idline.append(copy, live);
    info.append(idline);
    if (v.copy === "failed") {
      const full = el("div", "fp-cfull fp-cid", v.full);   // selectable text, the fallback when the page cannot copy
      full.setAttribute("tabindex", "0");
      info.append(el("p", "fp-note", t("Could not copy by itself: select the id.")), full);
    }
    if (v.parents.length) info.append(parentChoice());
    body.append(info);

    // totals and the list/tree controls
    const bar = el("div", "fp-chbar");
    const sum = el("div", "fp-chline fp-ctotals");
    sum.append(el("span", "", v.baseText), el("span", "", GitChanges.filesLabel(v.totals.files, t)));
    const nums = el("span", "fp-mono");
    nums.append(el("span", "fp-chadd", `+${v.totals.additions}`), " ", el("span", "fp-chdel", `\u2212${v.totals.deletions}`));
    sum.append(nums);
    bar.append(...GitChangesView.viewControls(h, v, on));
    body.append(sum, bar);
    if (v.partial) { const n = el("p", "fp-note fp-chwarn", v.partialText); n.setAttribute("role", "status"); body.append(n); }
    if (v.empty) body.append(el("p", "fp-note", v.emptyText));
    else body.append(GitChangesView.diffFiles(h, v, on));
    body.append(el("p", "fp-note fp-chfoot", v.note));
    return wrap;
  }

  const api = { draw, BACK_KEY };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GitCommitView = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
