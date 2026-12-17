// Every attachment that is not a picture or a player is shown as the same card (icon, name, extension tag), from a person
// or an agent; runs the real helpers from app.js against a tiny DOM stand-in.
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "web", "static", "app.js"), "utf8");
const start = src.indexOf("const CARDLESS_MODALITIES");
const end = src.indexOf("// The model reads a recording as");
assert(start > 0 && end > start, "file card block not found in app.js");

class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.classes = new Set(); this.attrs = {}; this.text = ""; }
  get classList() { return { add: (...c) => c.forEach((x) => this.classes.add(x)), contains: (c) => this.classes.has(c) }; }
  set className(v) { this.classes = new Set(v.split(/\s+/).filter(Boolean)); }
  get className() { return [...this.classes].join(" "); }
  set textContent(v) { this.text = v; this.children = []; }
  get textContent() { return this.text + this.children.map((c) => c.textContent).join(""); }
  setAttribute(k, v) { this.attrs[k] = v; }
  set innerHTML(v) { this.html = v; }
  append(...n) { this.children.push(...n); }
  replaceChildren(...n) { this.text = ""; this.children = n; }
  find(cls) { return this.children.flatMap((c) => [c, ...c.children]).find((c) => c.classes.has(cls)); }
}
globalThis.AttachmentCards = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "attachments.js"));
globalThis.FilePanel = require(path.join(__dirname, "..", "..", "..", "src", "web", "static", "filepanel.js"));
const document = { createElement: (t) => new Node(t), createElementNS: (_, t) => new Node(t) };
const tr = (s) => s;
const { attachmentView } = new Function("document", "tr",
  src.slice(start, end) + "; return { attachmentView };")(document, tr);

const att = (modality, name, extra = {}) => ({ modality, name, mime_type: "x", data_url: "data:;base64,QQ==", ...extra });
const tag = (item) => item.find("file-card-kind")?.textContent;
const note = (item) => item.find("file-card-path")?.textContent;

// an agent's zip: a download link with the card
const zip = attachmentView(att("document", "archive.zip"));
assert.strictEqual(zip.tag, "a");
assert(zip.classes.has("file-card") && zip.classes.has("attachment-name"));
assert.strictEqual(zip.download, "archive.zip");
assert.strictEqual(zip.title, "Download");
assert.strictEqual(tag(zip), "ZIP");
assert(zip.children[0].attrs.class === "icon" && zip.find("file-card-name").textContent === "archive.zip");
assert.strictEqual(note(zip), undefined);  // not a "data file" note
assert.strictEqual(zip._attachment.name, "archive.zip");

// a PDF keeps the class the viewer click handler looks for
const pdf = attachmentView(att("document", "handout.pdf", { mime_type: "application/pdf" }));
assert(pdf.classes.has("attachment-pdf") && pdf.classes.has("file-card"));
assert.strictEqual(tag(pdf), "PDF");

// no extension: no tag
assert.strictEqual(tag(attachmentView(att("document", "README"))), undefined);

// a person's data file keeps its note; another upload (no data_url kept) gets the card without it
const csv = attachmentView(att("data", "sales.csv", { data_url: undefined }));
assert.strictEqual(csv.tag, "span");
assert(csv.classes.has("data-file"));
assert.strictEqual(note(csv), "Data file, not processed directly");
const docx = attachmentView(att("document", "report.docx", { data_url: undefined }));
assert(docx.classes.has("file-card") && !docx.classes.has("data-file"));
assert.strictEqual(tag(docx), "DOCX");
assert.strictEqual(note(docx), undefined);
assert.strictEqual(docx.href, undefined);

// pictures and players are not cards
const img = attachmentView(att("image", "a.png"));
assert(img.classes.has("attachment-image") && !img.classes.has("file-card"));

// the composer chip uses the same helper
assert(/else if \(!CARDLESS_MODALITIES\.includes\(attachment\.modality\)\) fillFileCard\(item, attachment\.name, /.test(src));
console.log("ok");

// the composer's remove cross: a named, labelled icon button (not a text "×"), and every card kind is ordered through displayOrder
assert(/remove\.className = "pending-remove"/.test(src) && /remove\.setAttribute\("aria-label", remove\.title\)/.test(src));
assert(!/remove\.textContent = "×"/.test(src.slice(src.indexOf("function renderPendingAttachments"))), "the composer cross is an icon");
assert(/displayOrder\(attachments\)\.map\(\(i\) => items\[i\]\)/.test(src), "sent attachments are shown by kind then size");
// the open-in-panel button is added to each item by its stored position before the display order is applied
assert(src.indexOf("item.append(open)") < src.indexOf("displayOrder(attachments)"));
console.log("ok static");
