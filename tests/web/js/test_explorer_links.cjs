// Explorer links in chat: the parser, the inline decoration, the footer list and how app.js wires them (no browser: a tiny DOM stand-in).
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const { test } = require("node:test");
const L = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "explorerlinks.js"));
const { marked } = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "vendor", "marked.umd.js"));

// ---- parser
assert.deepStrictEqual(L.parse("recall:notes:Recipes/pasta.md"), { root: "notes", path: "Recipes/pasta.md", folder: false, line: null });
assert.deepStrictEqual(L.parse("recall:notes:Recipes/"), { root: "notes", path: "Recipes/", folder: true, line: null });
assert.deepStrictEqual(L.parse("recall:notes:a.py#L42"), { root: "notes", path: "a.py", folder: false, line: 42 });
assert.strictEqual(L.parse("recall:notes:a.py#L0").line, null);
assert.strictEqual(L.parse("recall:notes:a.py#frag").line, null);
assert.strictEqual(L.parse("recall:notes:dir/#L3").line, null);  // a folder has no line
assert.deepStrictEqual(L.parse("recall:atlas:~/work/x/"), { root: "atlas", path: "~/work/x/", folder: true, line: null });
assert.deepStrictEqual(L.parse("recall:atlas:/srv/data/f.txt"), { root: "atlas", path: "/srv/data/f.txt", folder: false, line: null });
assert.strictEqual(L.parse("recall:notes:a%20b.md").path, "a b.md");
assert.strictEqual(L.parse("recall:notes:100%.md"), null);  // bad percent-encoding
assert.strictEqual(L.parse("https://example.com"), null);
assert.strictEqual(L.parse("recall:nopath"), null);
assert.strictEqual(L.parse("recall:notes:"), null);
assert.deepStrictEqual(L.parse("recall:git:atlas:repo@main"), { root: "atlas", path: "repo", branch: "main" });

// what marked does with the two spellings
const html = (md) => marked.parse(md, { breaks: true });
assert(html("[a](recall:notes:dir/a b.md)").includes("<p>[a]"));              // plain spaces: not a link
assert(html("[a](<recall:notes:dir/a b.md>)").includes('href="recall:notes:dir/a%20b.md"'));
assert.strictEqual(L.parse("recall:notes:dir/a%20b.md").path, "dir/a b.md");

assert.strictEqual(L.nameOf(L.parse("recall:notes:a/b/c.md")), "c.md");
assert.strictEqual(L.nameOf(L.parse("recall:notes:a/b/")), "b/");
assert.strictEqual(L.nameOf(L.parse("recall:atlas:~/")), "~/");

// ---- tiny DOM
class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.classes = new Set(); this.attrs = {}; this.dataset = {}; this.text = ""; this.hidden = false; }
  get classList() { return { add: (...c) => c.forEach((x) => this.classes.add(x)), remove: (c) => this.classes.delete(c), contains: (c) => this.classes.has(c) }; }
  set className(v) { this.classes = new Set(v.split(/\s+/).filter(Boolean)); }
  get className() { return [...this.classes].join(" "); }
  set textContent(v) { this.text = v; this.children = []; }
  get textContent() { return this.text + this.children.map((c) => c.textContent).join(""); }
  set innerHTML(v) { this.html = v; }
  setAttribute(k, v) { this.attrs[k] = v; }
  getAttribute(k) { return this.attrs[k] ?? null; }
  removeAttribute(k) { delete this.attrs[k]; }
  remove() { this.parent.children = this.parent.children.filter((n) => n !== this); this.parent = null; }
  get isConnected() { return this.tag === "body" || !!this.parent?.isConnected; }
  matches(sel) {
    if (sel === ":focus-visible") return !!this.keyboardFocus;
    if (sel === ":hover") return !!this.hover;
    if (sel.startsWith("[aria-describedby=")) return sel === `[aria-describedby="${this.attrs["aria-describedby"]}"]`;
    return sel.split(", ").some((option) => {
      const [tag, cls] = option.split(".");
      return (!tag || tag === this.tag) && (!cls || this.classes.has(cls));
    });
  }
  closest(sel) { return this.matches(sel) ? this : this.parent?.closest(sel); }
  contains(node) { return this === node || this.all().includes(node); }
  getBoundingClientRect() { return { left: 10, top: 20, bottom: 40, width: 40, height: 20 }; }
  append(...n) { n.forEach((x) => { x.parent = this; this.children.push(x); }); }
  prepend(...n) { n.forEach((x) => { x.parent = this; }); this.children.unshift(...n); }
  replaceChildren(...n) { this.text = ""; this.children.forEach((c) => { c.parent = null; }); this.children = []; this.append(...n); }
  get childNodes() { return this.children; }
  replaceWith(n) { const i = this.parent.children.indexOf(this); this.parent.children[i] = n; n.parent = this.parent; }
  all() { return this.children.flatMap((c) => [c, ...c.all()]); }
  querySelectorAll(sel) { return this.all().filter((c) => c.matches(sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0]; }
  find(cls) { return this.all().find((c) => c.classes.has(cls)); }
}
const doc = { createElement: (t) => new Node(t) };
const tr = (s, v = {}) => s.replace(/\{(\w+)\}/g, (m, k) => (k in v ? v[k] : m));
const anchor = (href, label = "label") => { const a = new Node("a"); a.attrs.href = href; a.append(Object.assign(new Node("#"), { text: label })); return a; };

// ---- decoration
const box = new Node("div");
const file = anchor("recall:notes:Recipes/pasta.md#L7");
const folder = anchor("recall:atlas:~/work/");
const git = anchor("recall:git:atlas:repo@main", "branch");
const web = anchor("https://example.com");
box.append(file, folder, git, web);
L.decorate(box, doc, tr);
assert(file.classes.has("explorer-link") && folder.classes.has("explorer-link"));
assert.strictEqual(file.attrs.href, "#");
assert.deepStrictEqual(L.read(file), { root: "notes", path: "Recipes/pasta.md", folder: false, line: 7 });
assert.deepStrictEqual(L.read(folder), { root: "atlas", path: "~/work/", folder: true, line: null });
assert(file.attrs.title.includes("notes:Recipes/pasta.md#L7") && file.attrs.title.includes("Open in the panel"));
assert(folder.attrs.title.includes("Show in the Explorer"));
assert(file.children[0].classes.has("explorer-link-icon"));
assert(git.classes.has("explorer-link"));
assert(git.children[0].html.includes("<circle"));
assert.strictEqual(box.children[2].textContent, "branch");
assert.deepStrictEqual(L.read(git), { root: "atlas", path: "repo", branch: "main" });
assert.strictEqual(web.classes.size, 0);
// idempotent: a second run changes nothing (one icon, same data)
const before = file.children.length;
L.decorate(box, doc, tr);
assert.strictEqual(file.children.length, before);
assert.strictEqual(file.attrs["data-recall"], "recall:notes:Recipes/pasta.md#L7");

// flattenAll: places with no chat turn the links into their label
const plainBox = new Node("div");
plainBox.append(anchor("recall:notes:a.md", "A"), anchor("https://example.com", "W"));
L.flattenAll(plainBox, doc);
assert.strictEqual(plainBox.children[0].tag, "span");
assert.strictEqual(plainBox.children[1].tag, "a");

// ---- collect: de-duplicated by address without #L, first wins
const items = L.collect([
  file, anchor("recall:notes:Recipes/pasta.md#L99"), anchor("recall:notes:Recipes/pasta.md"), folder, web,
]);
assert.deepStrictEqual(items.map((i) => i.address), ["notes:Recipes/pasta.md", "atlas:~/work/"]);
assert.strictEqual(items[0].line, 7);
assert.deepStrictEqual(items.map((i) => i.name), ["pasta.md", "work/"]);

// ---- footer
assert.strictEqual(L.collapsedByDefault(3), false);
assert.strictEqual(L.collapsedByDefault(4), true);
const footer = new Node("div");
L.drawFooter(footer, items, doc, tr);
assert.strictEqual(footer.hidden, false);
assert.strictEqual(footer.children[0].tag, "div");          // 2 links: a plain header, list open
assert.strictEqual(footer.children[0].textContent, "2 links in this message");
const rows = footer.find("explorer-links-list").children;
assert.strictEqual(rows.length, 2);
const item = rows[0].children[0];
assert(item.classes.has("explorer-links-item") && item.tag === "button");
assert.deepStrictEqual(L.read(item), { root: "notes", path: "Recipes/pasta.md", folder: false, line: 7 });
assert.strictEqual(item.find("explorer-links-address").textContent, "notes:Recipes/pasta.md");
assert.strictEqual(item.find("explorer-links-name").textContent, "pasta.md");
L.drawFooter(footer, items.slice(0, 1), doc, tr);
assert.strictEqual(footer.children[0].textContent, "1 link in this message");
// more than 3: a button, folded until the reader opens it, and it stays as chosen after a refresh
const many = Array.from({ length: 5 }, (_, i) => ({ ...L.parse(`recall:notes:f${i}.md`), name: `f${i}.md`, address: `notes:f${i}.md` }));
L.drawFooter(footer, many, doc, tr);
assert.strictEqual(footer.children[0].tag, "button");
assert.strictEqual(footer.children[0].attrs["aria-expanded"], "false");
assert.strictEqual(footer.find("explorer-links-list"), undefined);
L.toggleFooter(footer);
L.drawFooter(footer, many, doc, tr);
assert.strictEqual(footer.children[0].attrs["aria-expanded"], "true");
assert.strictEqual(footer.find("explorer-links-list").children.length, 5);
L.drawFooter(footer, many.concat(many[0]), doc, tr);          // a refresh while streaming keeps the choice
assert.strictEqual(footer.children[0].attrs["aria-expanded"], "true");
L.drawFooter(footer, [], doc, tr);
assert.strictEqual(footer.hidden, true);
assert.strictEqual(footer.children.length, 0);

// ---- app.js wiring
const app = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const start = app.indexOf("const MARKDOWN_URI");
const end = app.indexOf("function markdown(text)");
assert(start > 0 && end > start, "markdown block not found");
const uri = new Function(app.slice(start, app.indexOf("\n", start)) + "; return MARKDOWN_URI;")();
assert(uri.test("recall:notes:a.md") && uri.test("https://example.com") && uri.test("mailto:a@b.c") && uri.test("#x"));
assert(!uri.test("javascript:alert(1)") && !uri.test("data:text/html,x") && !uri.test("recallx:notes:a"));
assert(app.includes("renderMarkdown(target, text, true, true)"), "chat replies must render with explorer links on");
assert(/openAddress\(\{ agent: state\.agentId, \.\.\.link \}\)/.test(app));

const wired = app.slice(app.indexOf("const EXPLORER_LINK_SELECTOR"), app.indexOf("// ---- end explorer links"));
function mount(FilePanel = {}) {
  const body = new Node("body");
  const events = {};
  const document = { body, getElementById: (id) => body.all().find((node) => node.id === id), addEventListener: (type, cb) => { events[type] = cb; } };
  const window = { innerWidth: 400, innerHeight: 300, addEventListener() {} };
  const element = (tag, props) => Object.assign(new Node(tag), { style: {}, offsetWidth: 120, offsetHeight: 32 }, props);
  const { openExplorerLink, syncExplorerLinkFailures } = new Function("globalThis", "state", "tr", "element", "document", "window",
    wired + "; return { openExplorerLink, syncExplorerLinkFailures };")({ ExplorerLinks: L, FilePanel }, { agentId: "example_agent" }, tr, element, document, window);
  const message = new Node("div");
  message.className = "msg assistant";
  body.append(message);
  const prose = new Node("p");
  const footer = new Node("div");
  message.append(prose, footer);
  const draw = (href) => {
    const inline = anchor(href);
    prose.replaceChildren(new Node("#"), inline, new Node("#"), anchor("recall:notes:other.md"));
    L.decorate(prose, doc, tr);
    L.drawFooter(footer, L.collect(prose.querySelectorAll("a")), doc, tr);
    syncExplorerLinkFailures(message);
    return { inline, row: footer.find("explorer-links-item") };
  };
  const click = (node) => events.click({ target: node, preventDefault() {} });
  return { message, prose, body, draw, openExplorerLink, events, click };
}

test("a failed click marks inline and footer links, exposes a tooltip, and leaves the sentence intact", async () => {
  const calls = [];
  const failureText = "No existe <example>";
  const page = mount({ openAddress: async (args) => { calls.push(args); return { ok: false, message: failureText }; } });
  const { inline, row } = page.draw("recall:notes:a.md#L7");
  const before = [...page.prose.children];
  page.events.pointerover({ target: inline, pointerType: "mouse" });
  assert.deepStrictEqual(calls, [], "rendering and hovering must not check the target");
  page.click(row);
  await Promise.resolve();
  assert.deepStrictEqual(calls, [{ agent: "example_agent", root: "notes", path: "a.md", folder: false, line: 7 }]);
  assert.deepStrictEqual(page.prose.children, before);
  const tip = page.message.find("explorer-link-tooltip");
  assert.strictEqual(tip.getAttribute("role"), "tooltip");
  assert.strictEqual(tip.textContent, failureText);
  assert.strictEqual(tip.hidden, false, "failure immediately shows the tooltip (including touch)");
  assert.strictEqual(page.body.find("sr-only").textContent, failureText);
  for (const node of [inline, row]) {
    assert(node.classes.has("explorer-link-failed"));
    assert.strictEqual(node.getAttribute("title"), null);
    assert.strictEqual(node.getAttribute("aria-describedby"), tip.id);
  }
  assert(!page.prose.children.at(-1).classes.has("explorer-link-failed"));

  page.events.pointerout({ target: row, relatedTarget: tip });
  assert(!tip.hidden, "pointer can move onto the tooltip");
  page.events.pointerout({ target: tip, relatedTarget: page.prose });
  assert(tip.hidden);
  page.events.pointerover({ target: inline, pointerType: "mouse" });
  assert(!tip.hidden);
  page.events.pointerout({ target: inline, relatedTarget: page.prose });
  inline.keyboardFocus = true;
  page.events.focusin({ target: inline });
  assert(!tip.hidden);
  page.events.keydown({ key: "Escape", preventDefault() {}, stopPropagation() {} });
  assert(tip.hidden);
  assert(inline.classes.has("explorer-link-failed"), "dismissal must not clear failure state");
});

test("failure survives a redraw and a pending retry; success restores both original titles", async () => {
  let finish;
  const panel = { openAddress: async () => ({ ok: false, message: "Browsing was not allowed." }) };
  const page = mount(panel);
  const href = "recall:notes:docs/";
  const first = page.draw(href);
  const titles = [first.inline, first.row].map((node) => node.getAttribute("title"));
  await page.openExplorerLink(first.inline);
  const { inline, row } = page.draw(href);
  assert(inline.classes.has("explorer-link-failed") && row.classes.has("explorer-link-failed"));
  panel.openAddress = () => new Promise((resolve) => { finish = resolve; });
  const retry = page.openExplorerLink(row);
  assert(inline.classes.has("explorer-link-failed") && row.classes.has("explorer-link-failed"));
  finish({ ok: true });
  await retry;
  for (const [i, node] of [inline, row].entries()) {
    assert(!node.classes.has("explorer-link-failed"));
    assert.strictEqual(node.getAttribute("aria-describedby"), null);
    assert.strictEqual(node.getAttribute("title"), titles[i]);
  }
  assert.strictEqual(page.message.find("explorer-link-tooltip"), undefined);
});

test("the latest click for an address wins when attempts complete out of order", async () => {
  const pending = [];
  const page = mount({ openAddress: () => new Promise((resolve) => pending.push(resolve)) });
  const { inline, row } = page.draw("recall:notes:a.md");
  const first = page.openExplorerLink(inline);
  const second = page.openExplorerLink(row);
  pending[1]({ ok: true });
  await second;
  pending[0]({ ok: false, message: "Old failure" });
  await first;
  assert(!inline.classes.has("explorer-link-failed"));
  assert(!row.classes.has("explorer-link-failed"));
});

test("a missing panel produces a tooltip rather than throwing", async () => {
  const page = mount();
  const { inline } = page.draw("recall:notes:a.md");
  await page.openExplorerLink(inline);
  assert.strictEqual(page.message.find("explorer-link-tooltip").textContent, "The file panel is not available here.");
});


test("branch syntax splits one raw @ before decoding and uses typed footer identities", () => {
  const encoded = "recall:git:atlas:repo%40old%23one@feature/two%40three%23four";
  assert.deepStrictEqual(L.parse(encoded), { root: "atlas", path: "repo@old#one", branch: "feature/two@three#four" });
  assert.deepStrictEqual(L.parse("recall:git:atlas:.@topic"), { root: "atlas", path: ".", branch: "topic" });
  for (const bad of ["atlas:@topic", "atlas:.@", ":.@topic", "atlas:.%40topic", "atlas:repo@topic@other", "atlas:repo@topic#L1", "atlas:repo%00@topic", "atlas:repo@topic%0A", "atlas:repo@topic%", "atlas:repo@topic\n"]) {
    assert.equal(L.parse(`recall:git:${bad}`), null, bad);
  }
  const items = L.collect([anchor(encoded), anchor(encoded.replace("%40old", "%40%6Fld")), anchor("recall:git:atlas:.@topic"), anchor("recall:atlas:topic")]);
  assert.equal(items.length, 3);
  assert.equal(items[0].name, "feature/two@three#four");
  assert.notEqual(L.keyOf(items[1]), L.keyOf(items[2]));
});


test("a branch footer only opens on click and shares the inline failure and successful retry", async () => {
  const calls = [];
  const page = mount({ openAddress: async (args) => { calls.push(args); return calls.length === 1 ? { ok: false, message: "Branch not found" } : { ok: true }; } });
  const { inline, row } = page.draw("recall:git:atlas:.@topic%23one");
  assert.equal(calls.length, 0);
  await page.openExplorerLink(row);
  assert.deepEqual(calls[0], { agent: "example_agent", root: "atlas", path: ".", branch: "topic#one" });
  for (const node of [inline, row]) assert(node.classes.has("explorer-link-failed"));
  await page.openExplorerLink(inline);
  for (const node of [inline, row]) assert(!node.classes.has("explorer-link-failed"));
});
