// Drawing of the History section (the plain description comes from githistory.js). Every text goes in with textContent or
// setAttribute, never as markup. A commit row is a timeline entry holding one button that opens the commit's detail. The caller passes its own element, icon and translation helpers and the handlers.
"use strict";

(function (root) {
  const MORE_KEY = "history:more";   // the load more button, and the end-of-list stand-in that keeps the keyboard focus

  function draw({ el, icon, t }, v, on) {
    const wrap = el("div", "fp-history");
    const note = (cls, text, role) => { const n = el("p", `fp-note ${cls}`.trim(), text); if (role) n.setAttribute("role", role); return n; };
    const button = (key, label, click) => {
      const b = el("button", "fp-hbtn", label);
      b.type = "button";
      b.dataset.gp = key;
      b.addEventListener("click", click);
      return b;
    };

    if (v.status === "loading" && !v.rows.length) { wrap.append(note("", t("Reading the history…"), "status")); return wrap; }
    if (v.error) {
      const alert = note("fp-error", v.error.message, "alert");
      alert.append(" ", button("history:restart", t("Try again"), () => on.restart()));
      wrap.append(alert);
      return wrap;
    }
    if (v.empty) { wrap.append(note("", v.emptyText)); return wrap; }

    const line = el("div", "fp-chline");
    line.append(icon("branch"), el("span", "fp-mono", v.headerLabel || t("This branch")));
    if (v.tipShort) line.append(el("span", "", t("since")), el("span", "fp-mono", v.tipShort));
    wrap.append(line);

    if (v.stale) {
      const alert = el("div", "fp-chline fp-error");
      alert.setAttribute("role", "alert");
      alert.append(icon("warn"), el("span", "", t("The branch moved while you were reading.")), " ", button("history:restart", t("Back to the start"), () => on.restart()));
      wrap.append(alert);
    }

    const ul = el("ul", "fp-timeline");
    ul.setAttribute("aria-label", t("Commits"));
    for (const r of v.rows) {
      const li = el("li", "fp-hrow");
      const dot = el("span", `fp-hdot${r.merge ? " fp-hdot-merge" : ""}`);
      dot.setAttribute("aria-hidden", "true");
      const btn = el("button", "fp-hrowbtn");
      btn.type = "button";
      btn.dataset.gp = `commit:${r.id}`;
      btn.setAttribute("aria-label", r.label);
      btn.addEventListener("click", () => on.openCommit(r));
      const subject = el("span", "fp-hsubject", r.subject);
      subject.title = r.subject;
      const meta = el("span", "fp-hmeta");
      meta.append(el("span", "fp-hsha", r.short));
      if (r.author) meta.append(el("span", "fp-hwho", r.author));
      if (r.when) meta.append(el("span", "", r.when));
      if (r.merge) meta.append(el("span", "fp-hmerge", `\u00b7 ${r.mergeLabel}`));
      btn.append(subject, meta);
      li.append(dot, btn);
      ul.append(li);
    }
    wrap.append(ul);

    const foot = el("div", "fp-hmore");
    foot.setAttribute("aria-live", "polite");
    if (v.loadingMore) {
      const spin = el("span", "fp-spin");
      spin.setAttribute("aria-hidden", "true");
      const slot = el("span", "fp-hloading");   // keeps the focus key of the button it replaces
      slot.dataset.gp = MORE_KEY;
      slot.setAttribute("tabindex", "-1");
      slot.append(spin, t("Loading more…"));
      foot.append(slot);
    } else if (v.more || v.moreError) {
      if (v.moreError) { const a = el("span", "fp-error", v.moreError.message); a.setAttribute("role", "alert"); foot.append(a, " "); }
      foot.append(button(MORE_KEY, v.moreError ? t("Try again") : t("Load more"), () => on.loadMore()));
      if (!v.moreError) foot.append(el("span", "fp-hcount", v.loadedText));
    } else if (v.stale) {
      foot.append(t("No more pages can be loaded."));
    } else {
      const end = el("p", "fp-hend", v.endText);
      end.dataset.gp = MORE_KEY;
      end.setAttribute("tabindex", "-1");
      foot.append(end);
    }
    wrap.append(foot);
    return wrap;
  }

  const api = { draw, MORE_KEY };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GitHistoryView = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
