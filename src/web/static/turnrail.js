// Turn rail: a thin column of marks at the right edge of the chat, one mark per turn (a user message and everything the
// agent did in answer). Marks tell how long a turn is, the current one follows the scroll, a click or a touch-and-drag on the
// rail jumps to a turn. The pure helpers (turns, mark length, grouping, current turn, keyboard step) take what they touch as
// arguments so the Node tests run them without a browser; the DOM part at the end only runs in the page.
"use strict";

(function (root) {
  // ------------------------------------------------------------------ pure helpers
  const MIN_TURNS = 3;        // fewer turns than this and the rail stays hidden
  const COLUMN_PX = 16;       // the width the rail reserves at the right of the chat text
  const MIN_MARK_PX = 4;
  const MAX_MARK_PX = 8;      // a hard cap: a huge turn never makes a huge mark
  const MIN_PITCH_PX = 4;     // marks closer than this are grouped
  const MAX_PITCH_PX = 10;
  const TIP_CHARS = 80;
  const REFERENCE_OFFSET_PX = 12;   // a turn is "current" once its top is this close to the top of the view

  // The rail has something to show only from three turns on.
  const shouldShow = (count) => Number(count) >= MIN_TURNS;

  // The length of a mark from the size of its turn (any positive measure, here its height in px): grows with the square
  // root, starts at MIN_MARK_PX and never goes past MAX_MARK_PX.
  function markLength(size) {
    const s = Math.max(0, Number(size) || 0);
    return Math.min(MAX_MARK_PX, MIN_MARK_PX + 1.2 * Math.sqrt(s / 100));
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

  // The shortcut keys must not fire while the person types.
  function isTypingTarget(target) {
    if (!target) return false;
    const tag = String(target.tagName || "").toUpperCase();
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || Boolean(target.isContentEditable);
  }

  const api = {
    MIN_TURNS, COLUMN_PX, MIN_MARK_PX, MAX_MARK_PX, MIN_PITCH_PX, MAX_PITCH_PX, TIP_CHARS, REFERENCE_OFFSET_PX,
    shouldShow, markLength, turnSizes, layout, groupSizes, groupOfTurn, turnAtY, currentTurn, stepTurn, tipText, isTypingTarget,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.TurnRail = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
