// Geometry of the turn rail in a real browser (not part of the unit suite: it needs Playwright for Node and a running
// instance with the stress chat). Run it from a folder that has `playwright` installed:
//   RECALL_URL=http://127.0.0.1:8871 RECALL_USER=lab RECALL_PASSWORD=... RECALL_STRESS_CHAT=<agent>/<chat id> \
//   RECALL_STRESS_CHAT_MANY=<agent>/<chat id> RECALL_PLAYWRIGHT=/path/to/node_modules node turn_rail_geometry.mjs
// The stress chat has a 5000-character message, a 3000-character unbroken string, a 900+ character code line and 400
// paragraphs. For every width (a pane is a page of its own, so its width is what counts) and for the split view with 2, 3
// and 4 panes it asserts: no text or box of the chat reaches the rail column, at least 4px of air to the marks, marks at most
// 8px wide, no horizontal scroll, the rail inside its pane. Exit code 1 on any failure.
import { createRequire } from "node:module";

const require = createRequire((process.env.RECALL_PLAYWRIGHT || process.cwd()) + "/");
const { chromium } = require("playwright");
const BASE = process.env.RECALL_URL || "http://127.0.0.1:8871";
const USER = process.env.RECALL_USER || "lab";
const PASSWORD = process.env.RECALL_PASSWORD || "lab-password";
const STRESS = process.env.RECALL_STRESS_CHAT || "bot/20261220-000004-stress";
const MANY = process.env.RECALL_STRESS_CHAT_MANY || "bot/20261220-000005-many";
const WIDTHS = [240, 280, 320, 360, 390, 412, 560, 600, 768, 800, 1100, 1920];
const HEIGHTS = [800, 320];
let failures = 0;
const check = (label, ok, extra = "") => { console.log(ok ? "PASS" : "FAIL", label, ok ? "" : extra); if (!ok) failures++; };

// run inside a frame/page: the geometry of the chat against the rail
const measure = () => {
  const box = document.querySelector("#messages");
  const nav = document.querySelector(".turn-rail");
  if (!nav || nav.hidden) return { hidden: true };
  const rail = nav.getBoundingClientRect();
  const spans = [...nav.querySelectorAll(".turn-mark > span")].map((s) => s.getBoundingClientRect());
  const clip = (el, right) => {
    for (let e = el; e && e !== box; e = e.parentElement) {
      const o = getComputedStyle(e);
      if (o.overflowX !== "visible") right = Math.min(right, e.getBoundingClientRect().right);
    }
    return right;
  };
  let maxRight = 0; let who = "";
  for (const el of box.querySelectorAll(".chat-view *")) {
    const r = el.getBoundingClientRect();
    if (!r.width && !r.height) continue;
    const right = clip(el.parentElement ?? el, r.right);
    if (right > maxRight) { maxRight = right; who = el.tagName + "." + el.className; }
  }
  const walker = document.createTreeWalker(box.querySelector(".chat-view"), NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    if (!n.textContent.trim()) continue;
    const range = document.createRange(); range.selectNodeContents(n);
    for (const r of range.getClientRects()) {
      const right = clip(n.parentElement, r.right);
      if (right > maxRight) { maxRight = right; who = "text in " + n.parentElement.tagName; }
    }
  }
  const pane = document.querySelector("#messages-wrap").getBoundingClientRect();
  return {
    hidden: false, maxRight, who, railLeft: rail.left, railRight: rail.right, railTop: rail.top, railBottom: rail.bottom,
    markLeft: Math.min(...spans.map((s) => s.left)), maxMark: Math.max(...spans.map((s) => s.width)), marks: spans.length,
    paneRight: pane.right, paneTop: pane.top, paneBottom: pane.bottom,
    hscroll: document.documentElement.scrollWidth - document.documentElement.clientWidth, boxH: box.scrollWidth - box.clientWidth,
    railW: rail.width,
  };
};

async function login(page) {
  await page.goto(BASE);
  await page.fill("#login-user", USER);
  await page.fill("#login-password", PASSWORD);
  await page.click("#login-form button[type=submit]");
  await page.waitForSelector("#chat-list li", { timeout: 20000 });
}

async function settle(target) {
  await target.waitForSelector("#messages .chat-view .msg", { timeout: 20000 });
  await target.waitForTimeout(1200);
}

function verify(label, m, { shortPane = false } = {}) {
  if (m.hidden) return check(`${label}: rail visible`, false, "rail hidden");
  check(`${label}: no text or box under the rail (max right ${m.maxRight.toFixed(1)} <= rail left ${m.railLeft.toFixed(1)}, ${m.who})`, m.maxRight <= m.railLeft + 0.01, m.who);
  check(`${label}: >= 4px of air between text and marks`, m.markLeft - m.maxRight >= 4, `air ${(m.markLeft - m.maxRight).toFixed(1)}`);
  check(`${label}: marks <= 8px wide (${m.maxMark})`, m.maxMark <= 8, String(m.maxMark));
  check(`${label}: column is 16px`, Math.abs(m.railW - 16) < 0.01, String(m.railW));
  check(`${label}: no horizontal scroll`, m.hscroll <= 0 && m.boxH <= 0, `page ${m.hscroll} box ${m.boxH}`);
  check(`${label}: rail inside its pane`, m.railRight <= m.paneRight + 0.01 && m.railTop >= m.paneTop - 0.01 && m.railBottom <= m.paneBottom + 0.01, JSON.stringify(m));
  if (shortPane) check(`${label}: marks grouped to fit (${m.marks})`, m.marks * 4 <= m.railBottom - m.railTop + 0.01, String(m.marks));
}

const browser = await chromium.launch({ args: ["--no-sandbox"] });
const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
const page = await ctx.newPage();
page.on("pageerror", (e) => { console.log("PAGE ERROR:", e.message); failures++; });
await login(page);
const state = await ctx.storageState();
await page.close();

// 1. a pane is its own page: every width, tall and short
for (const [chat, name] of [[STRESS, "stress"], [MANY, "many"]]) {
  for (const h of HEIGHTS) {
    for (const w of WIDTHS) {
      const p = await (await browser.newContext({ viewport: { width: w, height: h }, storageState: state })).newPage();
      await p.goto(`${BASE}/?pane=1#chat/${chat}`);
      await settle(p);
      verify(`${name} ${w}x${h}`, await p.evaluate(measure), { shortPane: h === 320 });
      await p.context().close();
    }
  }
}

// 2. the split view itself: 2, 3 and 4 panes
for (const [panes, width] of [[2, 1280], [3, 1280], [4, 1440]]) {
  const ctx2 = await browser.newContext({ viewport: { width, height: 800 }, storageState: state });
  const p = await ctx2.newPage();
  await p.goto(BASE);
  await p.waitForSelector("#chat-list li", { timeout: 20000 });
  const user = await p.evaluate(() => state.user.id);
  const list = [STRESS, MANY, STRESS.replace("000004-stress", "000001-thirty"), STRESS.replace("000004-stress", "000002-thirty-b")].slice(0, panes);
  await p.evaluate(([u, chats]) => localStorage.setItem(`splitView:${u}`, JSON.stringify({ panes: chats.map((c) => ({ agentId: c.split("/")[0], chatId: c.split("/")[1], size: 1 })), focus: null })), [user, list]);
  await p.reload();
  await p.waitForSelector("#split-row iframe", { timeout: 20000 });
  await p.waitForTimeout(3500);
  const frames = p.frames().filter((f) => f !== p.mainFrame());
  check(`split ${panes}: ${panes} panes open`, frames.length === panes, String(frames.length));
  for (const f of frames) {
    await settle(f);
    const m = await f.evaluate(measure);
    verify(`split ${panes} panes, pane ${Math.round(m.paneRight - 0 || 0)}`, m);
  }
  await ctx2.close();
}
await browser.close();
console.log(failures ? `${failures} FAILED` : "ALL PASSED");
process.exit(failures ? 1 : 0);
