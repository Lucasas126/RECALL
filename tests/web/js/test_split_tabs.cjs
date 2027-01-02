"use strict";
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const dir = path.join(__dirname, "..", "..", "..", "src", "web", "static");
const split = readFileSync(path.join(dir, "splitview.js"), "utf8");
const css = readFileSync(path.join(dir, "style.css"), "utf8");

// Exercise the real owner lifecycle without a browser. CSS rules are checked separately;
// only a browser can verify the actual iframe layout and scroll offsets.
function element(tag) {
  const classes = new Set();
  return {
    tag, children: [], style: {}, dataset: {}, hidden: false, inert: false,
    classList: {
      contains: (name) => classes.has(name),
      remove: (name) => classes.delete(name),
      toggle: (name, on) => on ? classes.add(name) : classes.delete(name),
    },
    append(...children) {
      for (const child of children) {
        child.remove();
        child.parentNode = this;
        this.children.push(child);
      }
    },
    prepend(child) { this.append(child); this.children.unshift(this.children.pop()); },
    remove() {
      if (!this.parentNode) return;
      this.parentNode.children.splice(this.parentNode.children.indexOf(this), 1);
      this.parentNode = null;
    },
    addEventListener() {}, setAttribute() {}, closest() { return null; },
    querySelector(selector) { return this.querySelectorAll(selector)[0]; },
    querySelectorAll(selector) {
      return this.children.flatMap((child) => [
        ...((selector.startsWith(".") ? child.className === selector.slice(1) : child.tag === selector) ? [child] : []),
        ...child.querySelectorAll(selector),
      ]);
    },
  };
}

function owner(tab = "chats") {
  const main = element("main");
  const html = element("html");
  const ids = new Map(["chat-view", "chat-list", "new-chat", "new-disposable-chat", "claude-usage", "dream-running", "under-composer"]
    .map((id) => [id, element("div")]));
  ids.get("under-composer").append(ids.get("claude-usage"), ids.get("dream-running"));
  const state = { tab, user: { id: "user-a", agents: [{ id: "nova" }] } };
  const panes = ["chat-1", "chat-2"].map((chatId) => ({ agentId: "nova", chatId, size: 0.5 }));
  const context = {
    document: {
      documentElement: html, readyState: "complete", querySelector: () => main,
      getElementById: (id) => ids.get(id), createElement: element, addEventListener() {},
    },
    state, tr: (text) => text, innerWidth: 1400,
    matchMedia: () => ({ matches: true }), addEventListener() {},
    localStorage: { getItem: () => JSON.stringify({ panes }), setItem() {} },
  };
  vm.runInNewContext(split, context);
  return { context, state, html, api: context.SplitView, view: main.children.find((child) => child.id === "split-view") };
}

for (const tab of ["agents", "dashboard"]) {
  test(`mounted chat panes stay laid out but inert on ${tab} and return as the same frames`, () => {
    const { state, html, api, view } = owner();
    api.restore();
    const frames = view.querySelectorAll("iframe");
    assert.equal(frames.length, 2);
    assert.equal(api.visible(), true);

    state.tab = tab;
    api.sync();
    assert.equal(view.hidden, false, "mounted iframes must not lose layout via [hidden]");
    assert.equal(view.inert, true);
    assert.equal(html.classList.contains("split-on"), false);
    assert.equal(api.visible(), false);

    state.tab = "chats";
    api.sync();
    assert.equal(view.hidden, false);
    assert.equal(view.inert, false);
    assert.equal(api.visible(), true);
    assert.equal(view.querySelectorAll("iframe")[0], frames[0]);
    assert.equal(view.querySelectorAll("iframe")[1], frames[1]);
  });
}

test("only mounted splits are parked: narrowing or resetting removes the frames and hides the view", () => {
  const { context, api, view } = owner("dashboard");
  assert.equal(view.hidden, true);
  assert.equal(view.inert, false);
  api.restore();
  assert.equal(view.inert, true);
  assert.equal(api.visible(), false);

  const assertUnmounted = () => {
    assert.equal(view.hidden, true);
    assert.equal(view.inert, false);
    assert.equal(api.visible(), false);
    assert.equal(view.querySelectorAll("iframe").length, 0);
  };
  context.innerWidth = 1000;
  api.sync();
  assertUnmounted();

  context.innerWidth = 1400;
  api.sync();
  assert.equal(view.inert, true);
  api.reset();
  assertUnmounted();
});

test("parked splits keep a flex layout off the normal flow without painting or taking pointer events", () => {
  const rule = css.match(/#split-view\[inert\][^{]*\{([^}]*)\}/)?.[1];
  assert.ok(rule, "parked split rule exists");
  for (const declaration of ["display: flex", "position: absolute", "inset: 0", "visibility: hidden", "pointer-events: none"]) {
    assert.ok(rule.includes(`${declaration};`), declaration);
  }
  assert.match(css, /@media \(max-width: 1099px\) \{ #split-view, #split-drop \{ display: none !important; \}/);
});
