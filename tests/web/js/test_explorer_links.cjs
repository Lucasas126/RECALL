// Explorer links in chat: the parser, the inline decoration, the footer list and how app.js wires them (no browser: a tiny DOM stand-in).
const assert = require("assert");
const fs = require("fs");
const path = require("path");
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
assert.deepStrictEqual(L.parse("recall:git:atlas:repo@main"), { unsupported: true });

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
  append(...n) { n.forEach((x) => { x.parent = this; this.children.push(x); }); }
  prepend(...n) { n.forEach((x) => { x.parent = this; }); this.children.unshift(...n); }
  replaceChildren(...n) { this.text = ""; this.children = []; this.append(...n); }
  get childNodes() { return this.children; }
  replaceWith(n) { const i = this.parent.children.indexOf(this); this.parent.children[i] = n; n.parent = this.parent; }
  all() { return this.children.flatMap((c) => [c, ...c.all()]); }
  querySelectorAll(sel) { return this.all().filter((c) => (sel === "a" ? c.tag === "a" : false)); }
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
assert.strictEqual(box.children[2].tag, "span");           // a phase-2 link is its plain label
assert.strictEqual(box.children[2].textContent, "branch");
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

// the panel is absent: a notice, no crash
const wired = app.slice(app.indexOf("async function openExplorerLink"), app.indexOf("document.addEventListener(\"click\", (event) => {\n  const head"));
const notices = [];
const run = new Function("globalThis", "state", "tr", "element", "setTimeout", "LINK_NOTICE_MS", wired + "; return openExplorerLink;")(
  { ExplorerLinks: L, FilePanel: {} }, { agentId: "example_agent" }, tr,
  (tag, props) => { const n = new Node(tag); Object.assign(n, props); notices.push(n); return n; }, () => 0, 1);
const li = new Node("li"); const parent = new Node("ul"); parent.querySelectorAll = () => []; parent.append(li); parent.after = undefined;
const clicked = new Node("button"); mark(clicked);
function mark(n) { L.mark(n, L.parse("recall:notes:a.md")); }
li.append(clicked);
li.after = (n) => { li.notice = n; };
clicked.closest = () => li;
run(clicked).then(() => {
  assert(li.notice.textContent.includes("not available"));
  assert(clicked.classes.has("explorer-link-failed"));
  console.log("ok");
});
