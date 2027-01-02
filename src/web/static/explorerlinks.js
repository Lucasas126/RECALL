// Explorer links in chat: `[label](recall:<root>:<path>)` opens a file in the file panel, a trailing slash shows a folder in the
// Explorer, `#L<n>` on a file scrolls to that line. This file holds the link parser, the decoration of the rendered links
// (inline, style "B"), and the footer list under a message. Loaded before app.js; the page text comes in as arguments so
// app.js can translate it, and the DOM it touches is passed in so the Node tests run it without a browser.
"use strict";

(function (root) {
  const SCHEME = /^recall:/i;
  const COLLAPSE_AFTER = 3;   // more links than this: the footer list starts collapsed
  // The same shapes as the file panel's icons (filepanel.js keeps its own copy inside its closure).
  const ICONS = {
    folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>',
    branch: '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="8" r="2"/><path d="M6 7v10M18 10c0 5-12 2-12 7"/>',
    chevron: '<path d="m6 9 6 6 6-6"/>',
  };

  // Both the panel and the split owner validate the decoded address; only the parser handles the raw separators.
  const CONTROL = /[\u0000-\u001f\u007f-\u009f]/;
  const wellFormed = (value) => !/[\ud800-\udfff]/.test(value.replace(/[\ud800-\udbff][\udc00-\udfff]/g, ""));
  function validLocalBranch(branch) {
    return typeof branch === "string" && branch.length > 0 && branch.length <= 255 && !CONTROL.test(branch)
      && wellFormed(branch)
      && !branch.startsWith("-") && !branch.startsWith("refs/") && branch !== "@" && !branch.endsWith(".")
      && !branch.includes("..") && !branch.includes("@{") && !/[ ~^:?*\[\\]/.test(branch)
      && branch.split("/").every((part) => part && !part.startsWith(".") && !part.endsWith(".lock"))
      && encodeURIComponent(branch).replace(/%[\da-f]{2}/gi, "x").length <= 255;
  }
  function validBranchAddress({ root, path, branch }) {
    return typeof root === "string" && root.trim() === root && root.length > 0 && root.length <= 256 && !/[:/\\]/.test(root) && !CONTROL.test(root) && wellFormed(root)
      && typeof path === "string" && path.trim() === path && path.length > 0 && path.length <= 4096 && !CONTROL.test(path) && wellFormed(path)
      && validLocalBranch(branch);
  }
  function parseBranch(rest) {
    if (CONTROL.test(rest) || rest.includes("#")) return null;
    const colon = rest.indexOf(":"), at = rest.indexOf("@");
    if (colon < 1 || at <= colon + 1 || at !== rest.lastIndexOf("@")) return null;
    try {
      const [root, path, branch] = [rest.slice(0, colon), rest.slice(colon + 1, at), rest.slice(at + 1)].map(decodeURIComponent);
      const link = { root, path, branch };
      return validBranchAddress(link) ? link : null;
    } catch { return null; }
  }

  // The href of a link -> a decoded address for `openAddress`, or null.
  function parse(href) {
    const raw = String(href ?? "");
    const text = raw.trim();
    if (!SCHEME.test(text)) return null;
    let rest = text.slice("recall:".length);
    if (/^git:/i.test(rest)) return CONTROL.test(raw) ? null : parseBranch(rest.slice(4));
    let line = null;
    const hash = rest.indexOf("#");
    if (hash >= 0) {
      const match = /^L(\d+)$/.exec(rest.slice(hash + 1));
      if (match && Number(match[1]) > 0) line = Number(match[1]);
      rest = rest.slice(0, hash);
    }
    try { rest = decodeURIComponent(rest); } catch { return null; }
    const colon = rest.indexOf(":");
    if (colon <= 0) return null;
    const rootName = rest.slice(0, colon);
    const path = rest.slice(colon + 1);
    if (!path || /[\u0000-\u001f]/.test(rest)) return null;
    if (rootName.toLowerCase() === "git") return null;
    const folder = path.endsWith("/");
    return { root: rootName, path, folder, line: folder ? null : line };
  }

  // The name shown for a link target: the file name, or the folder name with a trailing slash.
  function nameOf(link) {
    if (link.branch !== undefined) return link.branch;
    const parts = link.path.replace(/\/+$/, "").split("/").filter(Boolean);
    const last = parts.length ? parts[parts.length - 1] : link.path;
    return link.folder ? `${last}/` : last;
  }

  // `root:path` as written, without the line (the footer shows and de-duplicates by this).
  function address(link) {
    return link.branch === undefined ? `${link.root}:${link.path}`
      : `git:${encodeURIComponent(link.root)}:${link.path.split("/").map(encodeURIComponent).join("/")}@${encodeURIComponent(link.branch)}`;
  }
  const keyOf = (link) => JSON.stringify(link.branch === undefined ? ["file", address(link)] : ["branch", address(link)]);
  const iconOf = (link) => link.branch !== undefined ? "branch" : link.folder ? "folder" : "file";

  // The links of some anchors (objects with getAttribute), without repeats: the address without `#L` decides, the first wins.
  function collect(anchors) {
    const seen = new Set();
    const items = [];
    for (const anchor of anchors) {
      const link = parse(anchor.getAttribute("data-recall") ?? anchor.getAttribute("href"));
      if (!link) continue;
      const key = keyOf(link);
      if (seen.has(key)) continue;
      seen.add(key);
      items.push({ ...link, name: nameOf(link), address: address(link) });
    }
    return items;
  }

  const collapsedByDefault = (count) => count > COLLAPSE_AFTER;

  function icon(doc, name) {
    const span = doc.createElement("span");
    span.className = "explorer-link-icon";
    span.innerHTML = `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${ICONS[name]}</svg>`;  // constant markup above
    return span;
  }

  const actionText = (link, translate) => translate(link.branch !== undefined ? "Open branch history" : link.folder ? "Show in the Explorer" : "Open in the panel");

  // Data the click handler reads (the same on an inline link and a footer item).
  function mark(node, link) {
    node.dataset.root = link.root;
    node.dataset.path = link.path;
    if (link.branch !== undefined) node.dataset.branch = link.branch;
    node.dataset.folder = link.folder ? "1" : "";
    node.dataset.line = link.line ? String(link.line) : "";
  }
  function read(node) {
    const { root: rootName, path, branch, folder, line } = node.dataset ?? {};
    if (!rootName || !path) return null;
    if (branch !== undefined) return { root: rootName, path, branch };
    return { root: rootName, path, folder: folder === "1", line: line ? Number(line) : null };
  }

  // Turns the explorer links under `container` (a rendered message body) into inline links. Safe to run twice. A `recall:`
  // link that cannot be opened (invalid address) becomes its plain label.
  function decorate(container, doc, translate) {
    for (const a of [...container.querySelectorAll("a")]) {
      const href = a.getAttribute("href");
      if (!SCHEME.test(String(href ?? "").trim()) || a.classList.contains("explorer-link")) continue;
      const link = parse(href);
      if (!link) { flatten(a, doc); continue; }
      a.classList.add("explorer-link");
      a.setAttribute("href", "#");  // the click handler takes over; nothing navigates
      a.setAttribute("data-recall", String(href).trim());
      a.setAttribute("title", `${address(link)}${link.line ? `#L${link.line}` : ""} - ${actionText(link, translate)}`);
      mark(a, link);
      a.prepend(icon(doc, iconOf(link)));
    }
  }

  // Replaces every `recall:` link under `container` by its label (places with no chat to open it with).
  function flattenAll(container, doc) {
    for (const a of [...container.querySelectorAll("a")]) {
      if (SCHEME.test(String(a.getAttribute("href") ?? "").trim())) flatten(a, doc);
    }
  }
  function flatten(a, doc) {
    const span = doc.createElement("span");
    span.className = "explorer-link-plain";
    span.append(...a.childNodes);
    a.replaceWith(span);
  }

  // The footer under a message: header ("N links in this message", a button that folds the list when there are more than 3)
  // and one item per link. `footer` is kept between renders (the fold choice lives on it); with no links it is emptied.
  function drawFooter(footer, items, doc, translate) {
    if (!items.length) { footer.replaceChildren(); footer.hidden = true; return; }
    footer.hidden = false;
    footer.className = "explorer-links-footer";
    const toggleable = collapsedByDefault(items.length);
    const open = !toggleable || footer.dataset.expanded === "1";  // the reader's choice is kept; until then more than 3 starts folded
    const title = translate(items.length === 1 ? "{count} link in this message" : "{count} links in this message", { count: items.length });
    let head;
    if (toggleable) {
      head = doc.createElement("button");
      head.type = "button";
      head.className = "explorer-links-head";
      head.setAttribute("aria-expanded", open ? "true" : "false");
      head.append(icon(doc, "chevron"));
    } else {
      head = doc.createElement("div");
      head.className = "explorer-links-head";
    }
    const label = doc.createElement("span");
    label.textContent = title;
    head.append(label);
    const children = [head];
    if (open) {
      const list = doc.createElement("ul");
      list.className = "explorer-links-list";
      for (const item of items) {
        const row = doc.createElement("li");
        const button = doc.createElement("button");
        button.type = "button";
        button.className = "explorer-links-item";
        button.title = `${item.address} - ${actionText(item, translate)}`;
        mark(button, item);
        const name = doc.createElement("span");
        name.className = "explorer-links-name";
        name.textContent = item.name;
        const where = doc.createElement("span");
        where.className = "explorer-links-address";
        where.textContent = item.address;
        button.append(icon(doc, iconOf(item)), name, where);
        row.append(button);
        list.append(row);
      }
      children.push(list);
    }
    footer.replaceChildren(...children);
  }

  // Click on the footer header: folds or opens the list.
  function toggleFooter(footer) { footer.dataset.expanded = footer.dataset.expanded === "1" ? "0" : "1"; }

  const api = { COLLAPSE_AFTER, parse, validBranchAddress, keyOf, nameOf, address, collect, collapsedByDefault, decorate, flattenAll, drawFooter, toggleFooter, read, mark };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.ExplorerLinks = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
