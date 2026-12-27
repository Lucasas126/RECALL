// Background refresh of the local Git status (no DOM, no drawing): a conditional read of the status of the project the
// Changes section shows, only while that section is open and the page visible. The controller of the section (gitchanges.js)
// owns the data; this one asks again and hands over a changed answer. It takes the files client, the section controller and the
// timer functions as arguments, so the Node tests run it with fakes.
//
// Rules it keeps: one request at a time; an explicit read (open, refresh) wins and cancels a running refresh; the validator is
// only sent against the snapshot it came from (same agent, project and data) and never after an error; an unchanged answer (304,
// no body is read) changes nothing; the answer of an old agent, project or snapshot is dropped; leaving (hidden, closed, other
// project) cancels and stops the timer; a refused access (any 4xx, a revoked approval included) stops it until `resume`. The
// timer reads only the status: never a comparison, a history or a diff.
"use strict";

(function (root) {
  const INTERVAL_MS = 3000;
  const defaultTimers = { set: (fn, ms) => setTimeout(fn, ms), clear: (id) => clearTimeout(id) };

  function createStatusRefresh({ client, changes, onFileState = () => {}, intervalMs = INTERVAL_MS, timers = defaultTimers }) {
    const view = { visible: false, open: false };
    const state = { phase: "idle", error: null, fileState: null, validator: null };   // phase: idle | waiting | reading | stopped
    let timer = null, flight = null, snapshot = null, target = null, generation = 0, targetGen = 0;

    const ctl = () => changes.state;
    const active = () => view.visible && view.open && ctl().status === "ready" && Boolean(ctl().place) && state.phase !== "stopped";
    const stamp = () => ({ agent: ctl().agent, key: ctl().key, data: ctl().data });
    const same = (from) => ctl().agent === from.agent && ctl().key === from.key && ctl().data === from.data;
    function clearTimer() { if (timer !== null) { timers.clear(timer); timer = null; } }
    function cancel() {
      generation++;
      if (flight) { flight.abort.abort(); flight = null; }
      if (state.phase === "reading") state.phase = "idle";
    }
    function schedule() {
      clearTimer();
      if (!active() || flight) return;
      state.phase = "waiting";
      timer = timers.set(() => { timer = null; tick(); }, intervalMs);
    }
    // The validator belongs to one snapshot: it is sent only while that snapshot is the one on screen.
    const validatorNow = () => (snapshot && state.validator && same(snapshot) ? state.validator : null);

    async function tick() {
      if (!active() || flight || ctl().status === "loading") return;
      const from = stamp();
      const mine = ++generation;
      const abort = new AbortController();
      flight = { abort, from };
      state.phase = "reading";
      const place = ctl().place;
      const asked = target, askedGen = targetGen;   // the target is read once: a switch while the read runs must not take its answer
      let result = null, failure = null;
      try {
        result = await client.gitStatusConditional(from.agent, place.root, place.path, { validator: validatorNow(), signal: abort.signal, ...(asked || {}) });
      } catch (error) { failure = error; }
      if (generation !== mine) return;   // cancelled: whoever cancelled has already moved on
      flight = null;
      state.phase = "idle";
      if (failure) {
        if (failure.name === "AbortError") return schedule();
        state.error = failure;
        snapshot = null; state.validator = null;   // no validator after an error
        if (typeof failure.status === "number" && failure.status >= 400 && failure.status < 500) { state.phase = "stopped"; return; }
        return schedule();   // a transient failure (network, server): keep the data, ask again later
      }
      state.error = null;
      if (!same(from) || ctl().status !== "ready") return schedule();
      if (targetGen === askedGen && asked && result.fileState != null) { state.fileState = result.fileState; onFileState(result.fileState, asked); }
      if (!result.notModified) {
        if (changes.applyRefresh(result.data, from)) snapshot = stamp();
        else if (same(from)) snapshot = from;
      } else snapshot = from;
      state.validator = result.validator || null;
      schedule();
    }

    // Where the person is: the page is visible or hidden, the Changes section open or closed. Saying the same again does nothing.
    // Becoming visible and open reads at once when a status is already shown; after an explicit read the wait starts from its answer.
    function setView(next) {
      const was = view.visible && view.open;
      Object.assign(view, next);
      const on = view.visible && view.open;
      if (on === was) return;
      if (!on) { cancel(); clearTimer(); if (state.phase !== "stopped") state.phase = "idle"; return; }
      if (active() && !flight) { clearTimer(); tick(); }
    }
    // The file whose diff inputs the same read reports (`file`, `kind`), or null for none.
    // A real change (not the same file and kind again) forgets the state learned for the old one, drops a read asked for it and,
    // when the refresh is running, asks again at once for the new one. The same target again does nothing.
    function setTarget(next) {
      const wanted = next && next.file && next.kind ? { file: next.file, kind: next.kind } : null;
      if ((wanted?.file ?? null) === (target?.file ?? null) && (wanted?.kind ?? null) === (target?.kind ?? null)) return;
      target = wanted;
      targetGen++;
      state.fileState = null;
      if (!flight && timer === null) return;
      cancel(); clearTimer();
      if (active() && wanted) tick(); else schedule();
    }
    // The section controller changed (call it from its change callback): an explicit read cancels the refresh, a change of agent,
    // project or snapshot drops what is running and what was learned, a finished explicit read starts the wait again.
    function notify() {
      const c = ctl();
      if (flight && (c.status === "loading" || !same(flight.from))) cancel();
      if (snapshot && (c.status === "loading" || !same(snapshot))) { snapshot = null; state.validator = null; state.fileState = null; }   // an explicit read has no validator of its own
      if (c.status === "loading" || !c.place) { cancel(); clearTimer(); state.phase = "idle"; return; }   // an explicit read also lifts a stop
      if (c.status === "ready" && c.place && active() && !flight && timer === null) {
        // a fresh explicit answer: the person has just seen the status, wait one interval; access refused earlier is asked again
        schedule();
      }
    }
    // An explicit read or a retry resumes a stopped refresh.
    function resume() { if (state.phase === "stopped") { state.phase = "idle"; state.error = null; } if (active()) { clearTimer(); tick(); } }
    function dispose() { cancel(); clearTimer(); state.phase = "idle"; view.visible = false; view.open = false; }
    return { state, setView, setTarget, notify, resume, dispose, tick };
  }

  const api = { createStatusRefresh, INTERVAL_MS };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GitStatusRefresh = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
