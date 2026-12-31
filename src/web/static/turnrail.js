// Turn rail: a thin column of marks at the right edge of the chat, one mark per turn (a user message and everything the
// agent did in answer). Marks tell how long a turn is, the current one follows the scroll, a click or a touch-and-drag on the
// rail jumps to a turn. The pure helpers (turns, mark length, grouping, current turn, keyboard step) take what they touch as
// arguments so the Node tests run them without a browser; the DOM part at the end only runs in the page.
"use strict";

(function (root) {
  // ------------------------------------------------------------------ pure helpers
  const MIN_TURNS = 3;        // fewer turns than this and the rail stays hidden
  const COLUMN_PX = 16;       // the width the rail reserves at the right of the chat text
  const MIN_MARK_PX = 3;
  const MAX_MARK_PX = 8;      // a hard cap: a huge turn never makes a huge mark
  const MIN_PITCH_PX = 4;     // marks closer than this are grouped
  const MAX_PITCH_PX = 10;
  const TIP_CHARS = 80;
  const REFERENCE_OFFSET_PX = 12;   // a turn is "current" once its top is this close to the top of the view

  // The rail has something to show only from three turns on.
  const shouldShow = (count) => Number(count) >= MIN_TURNS;

  // The length of a mark from the size of its turn (any positive measure, here its height in px): a logarithmic scale from
  // MIN_MARK_PX at SHORT_TURN_PX or less to MAX_MARK_PX at LONG_TURN_PX or more, so short, medium and long turns look different.
  const SHORT_TURN_PX = 80;
  const LONG_TURN_PX = 3000;
  function markLength(size) {
    const s = Number(size);
    if (!(s > SHORT_TURN_PX)) return MIN_MARK_PX;
    if (s >= LONG_TURN_PX) return MAX_MARK_PX;
    return MIN_MARK_PX + (MAX_MARK_PX - MIN_MARK_PX) * (Math.log(s / SHORT_TURN_PX) / Math.log(LONG_TURN_PX / SHORT_TURN_PX));
  }

  // Sizes of the turns from the top of each one: a turn lasts until the next one starts, the last until `end`.
  function turnSizes(tops, end) {
    return tops.map((top, i) => Math.max(0, (i + 1 < tops.length ? tops[i + 1] : end) - top));
  }

  // Which marks to draw in `height` px for `count` turns: one per turn while they keep MIN_PITCH_PX between them, otherwise
  // fewer marks that each stand for a run of turns ({from, to} inclusive, in order, no gaps, sizes differ by at most one).
  function layout(count, height) {
    const total = Math.floor(Number(count) || 0);
    const room = Number(height) || 0;
    if (!shouldShow(total) || room < MIN_PITCH_PX) return { groups: [], pitch: 0, track: 0 };
    const marks = Math.min(total, Math.floor(room / MIN_PITCH_PX));
    const groups = [];
    for (let g = 0; g < marks; g++) groups.push({ from: Math.floor((g * total) / marks), to: Math.floor(((g + 1) * total) / marks) - 1 });
    const pitch = Math.min(MAX_PITCH_PX, room / marks);
    return { groups, pitch, track: pitch * marks };
  }

  // The largest turn of each group decides the length of its mark.
  const groupSizes = (sizes, groups) => groups.map((g) => Math.max(0, ...sizes.slice(g.from, g.to + 1)));

  const groupOfTurn = (groups, turn) => groups.findIndex((g) => turn >= g.from && turn <= g.to);

  // The turn under a point of the rail: `y` from the top of the marks, `track` their total height.
  function turnAtY(y, track, count) {
    if (!(count > 0) || !(track > 0)) return -1;
    return Math.min(count - 1, Math.max(0, Math.floor((y / track) * count)));
  }

  // The current turn: the last one that started above the reference line of the view; at the very end of the chat, the last.
  function currentTurn(tops, scrollTop, atBottom) {
    if (!tops.length) return -1;
    if (atBottom) return tops.length - 1;
    const line = scrollTop + REFERENCE_OFFSET_PX + 1;
    let lo = 0;
    let hi = tops.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (tops[mid] <= line) lo = mid;
      else hi = mid - 1;
    }
    return lo;
  }

  // `[` and `]`: the previous or next turn, stopping at the ends. `dir` is -1 or 1.
  function stepTurn(current, dir, count) {
    if (!(count > 0)) return -1;
    if (current < 0) return dir > 0 ? 0 : count - 1;
    return Math.min(count - 1, Math.max(0, current + (dir < 0 ? -1 : 1)));
  }

  // The first characters of a message on one line, for the card and the labels.
  function tipText(text, max = TIP_CHARS) {
    const flat = String(text ?? "").replace(/\s+/g, " ").trim();
    return flat.length > max ? `${flat.slice(0, max).trimEnd()}...` : flat;
  }

  // Touch drag. The finger moves the chat relative to the turn that was current at touch down: every DRAG_STEP px of travel is one
  // turn (the step follows the rail: its pitch per turn, kept between the two limits), up is earlier, down is later. The
  // result comes from the total travel, not from the last move, so it stops at the first and last turn and comes back as soon
  // as the finger reverses. A touch that travels less than TAP_SLOP_PX is a tap, not a drag.
  const DRAG_MIN_STEP_PX = 3;
  const DRAG_MAX_STEP_PX = 14;
  const TAP_SLOP_PX = 8;
  const dragStarted = (dy) => Math.abs(Number(dy) || 0) >= TAP_SLOP_PX;
  const dragStep = (count, track) => Math.min(DRAG_MAX_STEP_PX, Math.max(DRAG_MIN_STEP_PX, count > 0 ? track / count : DRAG_MAX_STEP_PX));
  function dragTurn(start, dy, step, count) {
    if (!(count > 0)) return -1;
    const moved = Math.trunc((Number(dy) || 0) / step);
    return Math.min(count - 1, Math.max(0, start + moved));
  }
  // The turn for a finger at `y` and the origin to keep: when the finger goes past the first or last turn the origin moves
  // with it (the finger is "at" that end), so reversing needs one step of travel and not the whole overshoot.
  function dragAt(start, originY, y, step, count) {
    const turn = dragTurn(start, y - originY, step, count);
    const wanted = start + Math.trunc((y - originY) / step);
    const origin = turn === wanted ? originY : y - (turn - start) * step;
    return { turn, originY: origin };
  }

  // What the person wrote in a turn, for the card and the label: only the message text (the `.body` blocks of the bubble). The
  // attachment players and cards, the edit form, buttons and every other part of the bubble are not text of the message.
  // A turn with no text at all (a recording or a file alone) gets `fallback(bubble)`, when the page gives one.
  function turnText(bubble, fallback) {
    const bodies = bubble?.querySelectorAll ? [...bubble.querySelectorAll(":scope > .body")] : [];
    // the "[AUDIO] Audio transcription:" heading is a note for the model; a recording without text leaves only that line behind
    const text = tipText(bodies.map((b) => b.textContent.replace(/^\[AUDIO\] Audio transcription:[ \t]*$/gm, "")).join(" "));
    if (text || typeof fallback !== "function") return text;
    return tipText(fallback(bubble));
  }

  // The shortcut keys must not fire while the person types.
  function isTypingTarget(target) {
    if (!target) return false;
    const tag = String(target.tagName || "").toUpperCase();
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || Boolean(target.isContentEditable);
  }

  // ------------------------------------------------------------------ DOM (runs only in the page)
  // The rail lives in #messages-wrap, so every pane of the split view (each one is its own page) gets its own, sized by the
  // pane and not by the window. `labels.nav()` and `labels.mark(n, total, text)` give the translated texts; `labels.media(bubble)` names a turn with no text.
  function mount({ wrap, box, labels }) {
    const doc = wrap.ownerDocument;
    const nav = doc.createElement("nav");
    nav.className = "turn-rail";
    nav.hidden = true;
    const tip = doc.createElement("div");
    tip.className = "turn-tip";
    tip.setAttribute("aria-hidden", "true");
    const halo = doc.createElement("div");   // a soft accent glow at the right edge that follows the pointer; it never takes a touch
    halo.className = "turn-halo";
    halo.setAttribute("aria-hidden", "true");
    const glow = doc.createElement("i");     // the gradient: centred on the pointer, never moved to stay inside; `halo` clips what falls outside the pane
    halo.append(glow);
    wrap.append(nav, tip, halo);

    let view = null;            // the chat view being followed
    let bubbles = [];           // user bubbles of the loaded turns
    let tops = [];              // their tops inside the scrolled content
    let signature = "";
    let current = -1;
    let groups = [];
    let track = 0;
    let marks = [];
    let frame = 0;
    let mutations = null;
    let resize = null;
    let shown = -1;             // the turn the card describes

    let hovering = false;       // a mouse is over the rail
    function moveHalo(y) {
      const wrapRect = wrap.getBoundingClientRect();
      glow.style.top = `${y - wrapRect.top - glow.offsetHeight / 2}px`;
    }
    function setHalo(state, y) {
      if (state === "off") { delete halo.dataset.state; return; }
      if (y !== undefined) moveHalo(y);
      halo.dataset.state = state;
    }

    const fine = () => !(root.matchMedia && root.matchMedia("(pointer: coarse)").matches);

    function measure() {
      bubbles = view ? [...view.querySelectorAll(":scope > .msg.user:not(.queued-message)")] : [];
      const base = box.getBoundingClientRect().top - box.scrollTop;
      tops = bubbles.map((b) => b.getBoundingClientRect().top - base);
    }

    function paint() {
      const show = shouldShow(bubbles.length);
      wrap.classList.toggle("has-rail", show);
      if (!show) { endHold(); nav.hidden = true; groups = []; signature = ""; marks = []; nav.replaceChildren(); return; }
      wrap.style.setProperty("--rail-right", `${Math.max(0, box.offsetWidth - box.clientWidth)}px`);
      nav.hidden = false;
      const lay = layout(bubbles.length, nav.clientHeight);
      const sizes = turnSizes(tops, box.scrollHeight);
      const lens = groupSizes(sizes, lay.groups).map((s) => Math.round(markLength(s) * 2) / 2);
      const sig = `${bubbles.length}|${lay.groups.length}|${lay.pitch}|${lens.join(",")}`;
      groups = lay.groups;
      track = lay.track;
      if (sig !== signature) {
        signature = sig;
        marks = groups.map((g, i) => {
          const b = doc.createElement("button");
          b.type = "button";
          b.className = "turn-mark";
          b.style.height = `${lay.pitch}px`;
          b.dataset.group = String(i);
          const dash = doc.createElement("span");
          dash.style.width = `${lens[i]}px`;
          b.append(dash);
          return b;
        });
        nav.replaceChildren(...marks);
        nav.setAttribute("aria-label", labels.nav());
        for (let i = 0; i < marks.length; i++) marks[i].setAttribute("aria-label", labels.mark(groups[i].from + 1, bubbles.length, turnText(bubbles[groups[i].from], labels.media)));
      }
      paintCurrent();
    }

    function paintCurrent() {
      const at = groupOfTurn(groups, current);
      marks.forEach((m, i) => m.classList.toggle("current", i === at));
    }

    function follow() {
      const next = currentTurn(tops, box.scrollTop, box.scrollHeight - box.scrollTop - box.clientHeight < 4);
      if (next === current) return;
      current = next;
      paintCurrent();
    }

    function schedule() {
      if (frame) return;
      frame = root.requestAnimationFrame(() => {
        frame = 0;
        measure();
        paint();
        current = -2;           // force the repaint of the current mark after a redraw
        follow();
      });
    }

    function goTo(turn, animate = false) {
      if (turn < 0 || turn >= tops.length) return;
      box.scrollTo({ top: Math.max(0, tops[turn] - REFERENCE_OFFSET_PX + 4), behavior: animate ? "smooth" : "auto" });
    }

    function showTip(turn, mark) {
      if (turn < 0 || !bubbles[turn]) return hideTip();
      shown = turn;
      const wrapRect = wrap.getBoundingClientRect();
      const markRect = mark.getBoundingClientRect();
      const sb = Math.max(0, box.offsetWidth - box.clientWidth);
      const width = Math.max(80, Math.min(240, wrapRect.width - COLUMN_PX - sb - 16));
      tip.style.width = `${width}px`;
      tip.replaceChildren();
      const small = doc.createElement("small");
      small.textContent = `${turn + 1} / ${bubbles.length}`;
      tip.append(small, doc.createTextNode(turnText(bubbles[turn], labels.media)));
      mark.setAttribute("aria-label", labels.mark(turn + 1, bubbles.length, turnText(bubbles[turn], labels.media)));   // the text of a live turn can change after the marks were drawn
      tip.dataset.show = "1";
      const centre = markRect.top - wrapRect.top + markRect.height / 2;
      const h = tip.offsetHeight;
      tip.style.top = `${Math.max(4, Math.min(wrapRect.height - h - 4, centre - h / 2))}px`;
    }

    function hideTip() { shown = -1; delete tip.dataset.show; }

    // desktop: hover shows the card, a click jumps
    nav.addEventListener("pointerover", (event) => {
      if (event.pointerType === "touch" || !fine()) return;
      const m = event.target.closest?.(".turn-mark");
      if (m) showTip(groups[Number(m.dataset.group)].from, m);
    });
    nav.addEventListener("pointerleave", (event) => {
      if (event.pointerType === "touch") return;
      hovering = false;
      hideTip();
      if (!held) setHalo("off");
    });
    nav.addEventListener("focusin", (event) => {
      const m = event.target.closest?.(".turn-mark");
      if (m && event.target.matches(":focus-visible")) showTip(groups[Number(m.dataset.group)].from, m);
    });
    nav.addEventListener("focusout", hideTip);
    // a press and release on a mark jumps once, on release (pointer up); the click that follows a pointer press is ignored, so
    // a drag or a tap never jumps twice. Only a keyboard click (detail 0) jumps from the click event.
    nav.addEventListener("click", (event) => {
      if (event.detail !== 0) return;
      const m = event.target.closest?.(".turn-mark");
      if (m) goTo(groups[Number(m.dataset.group)].from);
    });

    // touch and mouse: a press anywhere on the rail only shows the held shadow. A tap on a mark jumps on release; a drag moves the chat
    // turn by turn, relative to the turn that was current when the finger went down (up = earlier, down = later).
    let held = null;            // {id, y, from, turn, onMark, moved}
    const endHold = () => { held = null; nav.classList.remove("held"); wrap.classList.remove("rail-dragging"); hideTip(); setHalo(hovering ? "hover" : "off"); };
    const holdTurn = (turn) => {
      const at = groupOfTurn(groups, turn);
      if (at < 0 || !marks[at]) return;
      showTip(turn, marks[at]);
      goTo(turn);
    };
    nav.addEventListener("pointerdown", (event) => {
      if ((held && held.id !== event.pointerId) || !event.isPrimary) return;
      if (event.pointerType === "mouse" && event.button !== 0) return;
      const m = event.target.closest?.(".turn-mark");
      held = { id: event.pointerId, y: event.clientY, originY: event.clientY, from: Math.max(0, current), turn: -1, mark: m ? Number(m.dataset.group) : -1, moved: false };
      nav.setPointerCapture?.(event.pointerId);
      nav.classList.add("held");
      if (event.pointerType === "mouse") {   // a mouse drag that starts on the rail must not select the chat text it veers over; this lasts only until the gesture ends
        root.getSelection?.()?.removeAllRanges();
        wrap.classList.add("rail-dragging");
      }
      setHalo("held", event.clientY);
    });
    nav.addEventListener("pointermove", (event) => {
      if (event.pointerType === "mouse" && fine() && !held) { hovering = true; setHalo("hover", event.clientY); }
      if (!held || event.pointerId !== held.id) return;
      moveHalo(event.clientY);
      if (!held.moved && !dragStarted(event.clientY - held.y)) return;
      held.moved = true;
      const { turn, originY } = dragAt(held.from, held.originY, event.clientY, dragStep(tops.length, track), tops.length);
      held.originY = originY;
      if (turn === held.turn) return;
      held.turn = turn;
      holdTurn(turn);
    });
    nav.addEventListener("pointerup", (event) => {
      if (!held || event.pointerId !== held.id) return;
      const tap = !held.moved && held.mark >= 0 && groups[held.mark];
      const target = tap ? groups[held.mark].from : -1;
      endHold();
      if (target >= 0) goTo(target);
    });
    const cancelHold = (event) => { if (held && event.pointerId === held.id) endHold(); };
    nav.addEventListener("pointercancel", cancelHold);
    nav.addEventListener("lostpointercapture", cancelHold);
    root.addEventListener?.("blur", () => { if (held) endHold(); });

    // `[` and `]`
    doc.addEventListener("keydown", (event) => {
      if ((event.key !== "[" && event.key !== "]") || event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented) return;
      if (isTypingTarget(event.target) || isTypingTarget(doc.activeElement) || nav.hidden || doc.querySelector("dialog[open]")) return;
      const next = stepTurn(current, event.key === "]" ? 1 : -1, tops.length);
      if (next >= 0) { event.preventDefault(); goTo(next); }
    });

    box.addEventListener("scroll", () => { if (!frame) frame = root.requestAnimationFrame(() => { frame = 0; follow(); }); }, { passive: true });
    if (typeof root.ResizeObserver !== "undefined") new root.ResizeObserver(schedule).observe(box);

    return {
      // follow another chat view (the page swaps it when a chat opens)
      attach(next) {
        mutations?.disconnect();
        resize?.disconnect();
        view = next;
        endHold();
        mutations = new root.MutationObserver(schedule);
        mutations.observe(next, { childList: true });
        if (typeof root.ResizeObserver !== "undefined") { resize = new root.ResizeObserver(schedule); resize.observe(next); }
        schedule();
      },
      refresh: schedule,
    };
  }

  const api = {
    MIN_TURNS, COLUMN_PX, MIN_MARK_PX, MAX_MARK_PX, MIN_PITCH_PX, MAX_PITCH_PX, TIP_CHARS, REFERENCE_OFFSET_PX,
    DRAG_MIN_STEP_PX, DRAG_MAX_STEP_PX, TAP_SLOP_PX, dragStarted, dragStep, dragTurn, dragAt,
    shouldShow, markLength, turnSizes, layout, groupSizes, groupOfTurn, turnAtY, currentTurn, stepTurn, tipText, turnText, isTypingTarget, mount,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.TurnRail = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
