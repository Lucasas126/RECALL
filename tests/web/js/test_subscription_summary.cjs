const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { test } = require('node:test');
const vm = require('node:vm');
const path = require('node:path');
const root = path.join(__dirname, '../../..');
const source = readFileSync(path.join(root, 'src/web/static/app.js'), 'utf8');
const marked = require(path.join(root, 'src/web/static/vendor/marked.umd.js'));

class Node {
  constructor(tag) { this.tag = tag; this.children = []; this._text = ''; }
  append(...nodes) { this.children.push(...nodes); }
  addEventListener() {}
  querySelectorAll() { return []; }
  cloneNode() { const copy = new Node(this.tag); copy._text = this.textContent; return copy; }
  set textContent(text) { this._text = text; this.children = []; }
  get textContent() { return this._text + this.children.map(n => typeof n === 'string' ? n : n.textContent).join(''); }
  set innerHTML(html) { this.html = html; this.textContent = html.replace(/<[^>]*>/g, ''); }
}
function load() {
  let sanitized = 0;
  const context = vm.createContext({
    document: { createElement: tag => new Node(tag) }, prefs: { thinkingOpen: false },
    localStorage: { setItem() {} }, tr: text => text === 'Reasoning summary' ? 'Resumen del razonamiento' : text,
    marked, DOMPurify: { sanitize(html) { sanitized++; return html; } },
    decorateCodeBlocks() {}, codeToHtml() {}, MARKDOWN_URI: /./, globalThis: { ExplorerLinks: { decorate() {}, flattenAll() {} } },
  });
  const functions = ['thinkingPreview', 'thinkingPlainText', 'thinkingSegment', 'renderMarkdown'];
  vm.runInContext(functions.map(name => source.match(new RegExp(`function ${name}\\([\\s\\S]*?\\n\\}`))[0]).join('\n'), context);
  return { context, sanitized: () => sanitized };
}

test('subscription summary uses the shared sanitized Markdown renderer and plain truncated preview', () => {
  const { context, sanitized } = load();
  const segment = context.thinkingSegment('chatgpt_subscription');
  segment.set('## Heading\n\n**Bold** and [link](https://example.com) ' + 'word '.repeat(30));
  const [header, body] = segment.node.children;
  assert.equal(header.children[0].textContent, 'Resumen del razonamiento');
  assert.match(body.html, /<h2>Heading<\/h2>/);
  assert.match(body.html, /<strong>Bold<\/strong>/);
  assert.equal(sanitized(), 1);
  assert.doesNotMatch(header.children[1].textContent, /\*\*|##|https:|\[link\]/);
  assert.match(header.children[1].textContent, /…$/);
  assert.ok(header.children[1].textContent.length <= 93);
  assert.equal(segment.node.open, false);
});

test('other and unknown providers retain literal thinking and original label', () => {
  for (const provider of ['openrouter', 'ollama', 'claude_subscription', null]) {
    const { context, sanitized } = load();
    const segment = context.thinkingSegment(provider);
    segment.set('**Literal**');
    assert.equal(segment.node.children[0].children[0].textContent, 'Thinking');
    assert.equal(segment.node.children[1].textContent, '**Literal**');
    assert.equal(sanitized(), 0);
  }
});

test('live SSE metadata configures the turn before string reasoning without consulting current model', () => {
  const calls = [];
  const context = vm.createContext({ sameSession: () => true, state: {}, tr: s => s });
  vm.runInContext(source.match(/function handleEvent\([\s\S]*?\n\}/)[0], context);
  const request = { reply: { turnMetadata: m => calls.push(m.provider), thinking: text => calls.push(text) } };
  context.handleEvent('event: turn_metadata\ndata: {"provider":"chatgpt_subscription"}', request);
  context.handleEvent('event: reasoning\ndata: "**Summary**"', request);
  assert.deepEqual(calls, ['chatgpt_subscription', '**Summary**']);
  assert.equal((source.match(/view\.turnMetadata\(m\)/g) || []).length, 2);
  assert.match(source, /thinking = thinkingSegment\(turnProvider\)/);
});

test('shared Markdown helper sanitizes before inserting HTML', () => {
  assert.match(source, /target\.innerHTML = DOMPurify\.sanitize\(marked\.parse/);
});
