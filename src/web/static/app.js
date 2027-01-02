const $ = (id) => document.getElementById(id);
// inline line icons (currentColor); constants only, never built from user data
const ICONS = {
  gitBranch: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><circle cx=\"6\" cy=\"5\" r=\"2\"/><circle cx=\"6\" cy=\"19\" r=\"2\"/><circle cx=\"18\" cy=\"8\" r=\"2\"/><path d=\"M6 7v10M18 10c0 5-12 2-12 7\"/></svg>",
  compact: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M4 4l6 6M4 10h6V4M20 20l-6-6m0 6v-6h6\"/></svg>",
  lock: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><rect x=\"4\" y=\"11\" width=\"16\" height=\"10\" rx=\"2\"/><path d=\"M8 11V7a4 4 0 0 1 8 0v4\"/></svg>",
  shield: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M12 3 5 6v5c0 4.5 3 8 7 10 4-2 7-5.5 7-10V6z\"/></svg>",
  brain: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M9 4a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 6 1V5a2 2 0 0 0-3-1Z\"/><path d=\"M15 4a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-6 1V5a2 2 0 0 1 3-1Z\"/></svg>",
  warning: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z\"/><path d=\"M12 9v4\"/><path d=\"M12 17h.01\"/></svg>",
  clock: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><circle cx=\"12\" cy=\"12\" r=\"9\"/><path d=\"M12 7v5l3 2\"/></svg>",
  alert: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><circle cx=\"12\" cy=\"12\" r=\"9\"/><path d=\"M12 7.5v5.5\"/><path d=\"M12 16.5h.01\"/></svg>",
  send: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M12 19V5\"/><path d=\"m5 12 7-7 7 7\"/></svg>",
  stop: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><rect x=\"6\" y=\"6\" width=\"12\" height=\"12\" rx=\"1.5\" fill=\"currentColor\"/></svg>",
  queue: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M4 5h16M4 11h16M4 17h8m6-3v6m-3-3h6\"/></svg>",
  pencil: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M12 20h9\"/><path d=\"M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z\"/></svg>",
  trash: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M3 6h18\"/><path d=\"M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6\"/><path d=\"M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2\"/></svg>",
  star: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><polygon points=\"12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2\"/></svg>",
  bell: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0\"/></svg>",
  bellOff: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M8.7 3A6 6 0 0 1 18 8c0 2.7.4 4.6.9 6M17 17H3s3-2 3-9c0-.7.1-1.3.3-1.9M10.3 21a1.94 1.94 0 0 0 3.4 0M2 2l20 20\"/></svg>",
  sun: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><circle cx=\"12\" cy=\"12\" r=\"4\"/><path d=\"M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41\"/></svg>",
  eye: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z\"/><circle cx=\"12\" cy=\"12\" r=\"3\"/></svg>",
  eyeOff: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24\"/><path d=\"M1 1l22 22\"/></svg>",
  pause: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M8 5v14M16 5v14\"/></svg>",
  play: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M7 4.5v15l12-7.5z\"/></svg>",
  chat: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12Z\"/></svg>",
  open: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M7 17 17 7\"/><path d=\"M8 7h9v9\"/></svg>",
  moon: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z\"/></svg>",
};
// a split-view pane: an iframe of this page that shows one chat (see splitview.js); index.html sets the class before first paint
const IS_PANE = document.documentElement.classList.contains("pane");

const PAGE_ID = `p${Math.random().toString(36).slice(2, 12)}`; // one per loaded page (pane, tab): see chatListQuery
const state = {
  versionInfo: null, user: null, agentId: null, chatId: null, busy: false, session: 0,
  requests: new Set(), latest: null, sendQueue: Promise.resolve(),
  // message containers of chats with a reply in flight, so they keep updating while another chat is open
  view: null, views: new Map(), usages: new Map(), contexts: new Map(),
  attachments: [], messageQueue: null, failedQueueDrafts: new Map(),
  model: null, modelCatalog: null, modelCatalogZdr: null, modelFavorites: [],
  agentSwitch: 0, modelBusy: false, modelLoading: false, modelRequest: 0,
  modelFavoritesOnly: false,
  modelTarget: "chat-llm", modelCatalogKind: "llm",
  // provider tabs of the open model picker: availability rows, the selected provider, the one the catalog is for
  modelProviders: null, modelProvider: null, modelCatalogProvider: null,
  modelOverride: undefined,
  // where the chat's effective model comes from ("chat" | "agent" | "user") and the agent's own default, if any
  modelSource: undefined, agentDefaultModel: null,
  reasoningEffort: null,
  approvalMode: null,
  compaction: null,
  chatModelRevision: 0,
  chatInfo: null,  // summary of the open chat (disposable flag and expiry)
  preferences: null, preferencesAt: 0, preferencesRequest: 0, settingsBusy: false, settingsOriginal: null,
  translations: null, toolGroupCatalog: [], levels: null, adminUsers: [],
  mcpServers: [], mcpTools: new Map(), connectionsPoll: null,
  showHiddenChats: false,
  chatLimit: 25,  // how many chats the sidebar asks for; reset on logout
  chatTotal: 0,
  showHiddenAgents: true,
  tab: "chats",
  agentConfigs: [], agentForm: { originalId: null, busy: false },
  dream: null,
  foldLast: null,  // {key, at, fold, open}: the chat whose reply just ended, whether its steps were all folded, and which groups (by order) stayed open; the redraw right after reopens those
};
// thinking blocks start open (streamed live); closing one keeps them closed from then on
const prefs = { thinkingOpen: localStorage.getItem("thinkingOpen") !== "false" };
const tokenPriceFormat = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", maximumSignificantDigits: 6,
});

// Theme and accent are user preferences on the server; localStorage is the local copy that paints the first frame.
// "system" removes the override so prefers-color-scheme applies (the server stores no theme then).
function applyTheme(theme, sync = true) {
  if (theme === "light" || theme === "dark") {
    localStorage.setItem("theme", theme);
    document.documentElement.dataset.theme = theme;
  } else {
    localStorage.removeItem("theme");
    delete document.documentElement.dataset.theme;
  }
  renderThemeToggle();
  if (sync) pushAppearance({ theme: theme === "light" || theme === "dark" ? theme : null });
}

// The theme lives in localStorage like the accent and the background: another document of the app on the same origin (a
// split-view pane, another tab) that changes it fires a storage event here, so every open pane follows without a reload.
addEventListener("storage", (event) => {
  if (event.key !== null && event.key !== "theme") return;
  const stored = localStorage.getItem("theme");
  if (stored === "light" || stored === "dark") document.documentElement.dataset.theme = stored;
  else delete document.documentElement.dataset.theme;
  renderThemeToggle();
  const select = $("settings-theme");
  if (select) select.value = stored ?? "system";
});

// Best effort: a failed save is silent, the local copy still applies and the next start uploads or reconciles it.
function pushAppearance(changes) {
  if (state.preferences) Object.assign(state.preferences, changes);
  api("/api/preferences", { method: "PATCH", body: JSON.stringify(changes) }).catch(() => {});
}
globalThis.recallAppearance?.onChange(({ accent, accent_color, background_dark, background_light }) => pushAppearance({ accent, accent_color, background_dark, background_light }));

// On start: server values win over the local copy; values the server lacks are uploaded once per browser (afterwards a
// missing server value means "no choice", e.g. theme back to system, and clears the local one).
function syncAppearance(preferences) {
  const appearance = globalThis.recallAppearance;
  if (!appearance) return;
  const local = { theme: localStorage.getItem("theme"), ...appearance.snapshot() };
  const upload = {};
  const seeded = localStorage.getItem("recall.appearanceSynced") === "1";
  for (const key of ["theme", "accent", "accent_color", "background_dark", "background_light"]) {
    if (preferences[key] == null && local[key] != null && !seeded) upload[key] = local[key];
  }
  if (preferences.theme !== (local.theme ?? null) && (preferences.theme != null || seeded)) {
    applyTheme(preferences.theme ?? "system", false);
    $("settings-theme").value = preferences.theme ?? "system";
  }
  if ((preferences.accent != null && preferences.accent !== local.accent)
    || (preferences.accent_color != null && preferences.accent_color !== local.accent_color)) {
    appearance.apply({ accent: preferences.accent, accent_color: preferences.accent_color });
  }
  // the two backgrounds are replaced as a whole: the server's pair (or none) wins once this browser has synced before
  if ((preferences.background_dark ?? null) !== (local.background_dark ?? null) || (preferences.background_light ?? null) !== (local.background_light ?? null)) {
    if (preferences.background_dark != null || preferences.background_light != null || seeded) {
      appearance.apply({ background_dark: preferences.background_dark, background_light: preferences.background_light }, { background: true });
      delete upload.background_dark; delete upload.background_light;
    }
  }
  try { localStorage.setItem("recall.appearanceSynced", "1"); } catch { /* private mode */ }
  if (Object.keys(upload).length) pushAppearance(upload);
}

function effectiveTheme() {
  return document.documentElement.dataset.theme
    ?? (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
}

// the toggle shows the theme it would switch to
function renderThemeToggle() {
  $("theme-toggle").innerHTML = effectiveTheme() === "dark" ? ICONS.sun : ICONS.moon;
}
matchMedia("(prefers-color-scheme: light)").addEventListener("change", renderThemeToggle);

// The associative-memory dialog: the search query and the injected fragments (source, score, excerpt), all as
// text nodes. Returns null when there is nothing to show beyond the indicator's own text.
function memoryDetails(fragments, query) {
  const hits = Array.isArray(fragments) ? fragments : [];
  if (!hits.length && !query) return null;
  const body = document.createDocumentFragment();
  if (query) {
    body.append(Object.assign(document.createElement("p"), {
      className: "memory-query", textContent: tr("Search query: {query}", { query }),
    }));
  }
  if (hits.length) {
    const list = document.createElement("ol");
    list.className = "memory-fragments";
    for (const hit of hits) {
      const item = document.createElement("li");
      const source = document.createElement("div");
      source.className = "memory-fragment-source";
      source.textContent = hit.label ? `${hit.address} > ${hit.label}` : String(hit.address ?? "");
      if (typeof hit.score === "number") {
        source.append(Object.assign(document.createElement("span"), {
          className: "memory-fragment-score", textContent: ` · ${tr("score {score}", { score: hit.score.toFixed(2) })}`,
        }));
      }
      const excerpt = markdown(hit.excerpt ?? "");  // sanitized, like any message body
      excerpt.classList.add("memory-fragment-excerpt");
      item.append(source, excerpt);
      list.append(item);
    }
    body.append(list);
  }
  return body;
}

// An in-app confirmation (the native <dialog>, like the other dialogs): resolves true when confirmed, false on Cancel,
// Escape or a click on the backdrop. Destructive ones (`danger`) start with Cancel focused. Texts are set with textContent.
const confirmQueue = serialRunner();
function confirmDialog(options) {
  return confirmQueue(() => new Promise((resolve) => {
    const spec = confirmSpec(options, tr);
    const dialog = $("confirm-dialog");
    const opener = document.activeElement;
    $("confirm-title").textContent = spec.title;
    $("confirm-title").hidden = !spec.title;
    dialog.setAttribute("aria-labelledby", spec.title ? "confirm-title" : "confirm-message");
    $("confirm-message").textContent = spec.message;
    $("confirm-ok").textContent = spec.confirmLabel;
    $("confirm-cancel").textContent = spec.cancelLabel;
    $("confirm-cancel").hidden = spec.notice;
    const input = $("confirm-input");
    input.hidden = !spec.requireText;
    input.value = "";
    input.setAttribute("aria-label", spec.inputLabel);
    $("confirm-ok").disabled = Boolean(spec.requireText);
    input.oninput = () => { $("confirm-ok").disabled = !confirmTextMatches(spec.requireText, input.value); };
    $("confirm-ok").classList.toggle("danger", spec.danger);
    $("confirm-ok").classList.toggle("primary", !spec.danger);
    dialog.dataset.danger = String(spec.danger);
    const finish = () => {
      dialog.removeEventListener("close", finish);
      resolve(dialog.returnValue === "ok");
      if (opener?.isConnected && typeof opener.focus === "function") opener.focus();
    };
    dialog.returnValue = "";
    dialog.addEventListener("close", finish);
    dialog.showModal();
    if (spec.requireText) input.focus();
    else (spec.danger ? $("confirm-cancel") : $("confirm-ok")).focus();
  }));
}
$("confirm-ok").addEventListener("click", () => { if (!$("confirm-ok").disabled) $("confirm-dialog").close("ok"); });
$("confirm-cancel").addEventListener("click", () => $("confirm-dialog").close("cancel"));
$("confirm-dialog").addEventListener("click", (event) => { if (event.target === event.currentTarget) event.currentTarget.close("cancel"); });

function openMemoryDialog(summary, fragments, query) {
  const body = memoryDetails(fragments, query);
  if (!body) return;
  $("assoc-title").textContent = summary;
  $("assoc-body").replaceChildren(body);
  const dialog = $("assoc-dialog");
  if (!dialog.open) dialog.showModal();
}

// ---- confirm dialog: pure helpers (no DOM; tested without a browser)
// Fills in the defaults of a confirmation: the confirm button is "Confirm" and the cancel button "Cancel" unless named.
function confirmSpec(options, translate) {
  const spec = typeof options === "string" ? { message: options } : options ?? {};
  return {
    title: spec.title ? String(spec.title) : "",
    message: String(spec.message ?? ""),
    confirmLabel: spec.confirmLabel || translate("Confirm"),
    cancelLabel: spec.cancelLabel || translate("Cancel"),
    danger: Boolean(spec.danger),
    requireText: spec.requireText ? String(spec.requireText) : "",  // the text the person must type before Confirm works
    inputLabel: spec.inputLabel ? String(spec.inputLabel) : "",
    notice: Boolean(spec.notice),  // only an OK button: the message informs, there is nothing to decide
  };
}

// True when the typed text equals the required one exactly (no trimming, no case folding); always true when none is required.
function confirmTextMatches(required, typed) {
  return !required || String(typed ?? "") === String(required);
}

// Runs the given async tasks one after the other, so two confirmations are never open together.
function serialRunner() {
  let tail = Promise.resolve();
  return (task) => {
    const result = tail.then(task);
    tail = result.catch(() => {});
    return result;
  };
}
// ---- end confirm dialog

// Queue UI strings: the server translation table has no entry for them, so the Spanish text lives here.
const QUEUE_ES = {
  "Queue": "Poner en cola",
  "Queued": "En cola",
  "Queue a message…": "Pon un mensaje en cola…",
  "Send the queue now": "Enviar la cola ahora",
  "Discard queued message": "Descartar mensaje en cola",
  "Editing": "Editando",
  "Edit queued message": "Editar mensaje en cola",
  "Save changes": "Guardar cambios",
};

function queueLabel(key) {
  if (state.preferences?.language === "es") return QUEUE_ES[key];
  return key;
}

function tr(template, values = {}) {
  const text = state.preferences?.language === "es" ? state.translations[template] : template;
  if (typeof text !== "string") throw new Error(`Missing translation: ${template}`);
  return text.replace(/\{(\w+)\}/g, (match, key) => (Object.hasOwn(values, key) ? values[key] : match));  // a name without a value stays as written (route templates)
}

// ---- code blocks (copy button and syntax colours; the helpers take what they touch as arguments so tests run them without a browser)
const CODE_HIGHLIGHT_MAX = 20000;   // longer blocks stay plain: colouring them would stall the page
const CODE_FEEDBACK_MS = 1500;

// "python" from <code class="language-python">; "" when the fence had no language
function codeLanguage(code) {
  const match = /(?:^|\s)language-([\w+#.-]+)/.exec(code?.className || "");
  return match ? match[1].toLowerCase() : "";
}

// true while the text ends inside a fence that is not closed yet (a reply still being written)
function endsInOpenFence(text) {
  const fences = String(text || "").match(/^ {0,3}(?:`{3,}|~{3,})/gm);
  return Boolean(fences) && fences.length % 2 === 1;
}

// Colours one <code> in place when its language is known (never guessed), once. `toHtml(text, language)` returns
// safe markup or null when it cannot colour that language.
function highlightCode(code, toHtml) {
  const language = codeLanguage(code);
  if (!language || code.dataset.highlighted) return false;
  const text = code.textContent;
  if (text.length > CODE_HIGHLIGHT_MAX) return false;
  const html = toHtml(text, language);
  if (typeof html !== "string") return false;
  code.innerHTML = html;
  code.classList.add("hljs");
  code.dataset.highlighted = "1";
  return true;
}

// Puts every <pre> under `root` in a .code-block with a header (language and Copy button), once; colours the code
// unless `options.holdLast` asks to leave the last block alone (it is still being written).
function decorateCodeBlocks(root, options) {
  const { doc, translate, toHtml, holdLast = false } = options;
  const blocks = [...root.querySelectorAll("pre")];
  blocks.forEach((pre, index) => {
    const code = pre.querySelector("code");
    if (!code) return;
    if (toHtml && !(holdLast && index === blocks.length - 1)) highlightCode(code, toHtml);
    if (pre.parentElement?.classList.contains("code-block")) return;
    const wrapper = doc.createElement("div");
    wrapper.className = "code-block";
    const head = doc.createElement("div");
    head.className = "code-head";
    const label = doc.createElement("span");
    label.className = "code-lang";
    label.textContent = codeLanguage(code) || "text";
    const button = doc.createElement("button");
    button.type = "button";
    button.className = "code-copy";
    button.textContent = translate("Copy");
    button.setAttribute("aria-label", translate("Copy code"));
    head.append(label, button);
    pre.before(wrapper);
    wrapper.append(head, pre);
  });
}

// Copies with the clipboard API where the page is secure, else with a hidden textarea (plain http has no navigator.clipboard).
async function copyToClipboard(text, env) {
  const { nav, doc, secure, host } = env;
  if (secure && nav?.clipboard?.writeText) {
    try {
      await nav.clipboard.writeText(text);
      return true;
    } catch (error) { /* fall through to the textarea */ }
  }
  const box = doc.createElement("textarea");
  box.value = text;
  box.setAttribute("readonly", "");
  box.style.cssText = "position:fixed;top:0;left:0;opacity:0;pointer-events:none";
  const focused = doc.activeElement;
  (host || doc.body).append(box);
  box.select();
  let ok = false;
  try { ok = Boolean(doc.execCommand("copy")); } catch (error) { ok = false; }
  box.remove();
  focused?.focus?.();
  return ok;
}

// Click on a .code-copy button: copies the code (not the header) and shows the result on the button for a moment.
async function copyCodeBlock(button, env) {
  const code = button.closest(".code-block")?.querySelector("code");
  if (!code) return false;
  const ok = await copyToClipboard(code.textContent, { ...env, host: button.closest("dialog") });
  const idle = button.dataset.idle ?? (button.dataset.idle = button.textContent);
  clearTimeout(Number(button.dataset.timer));
  button.textContent = env.translate(ok ? "Copied" : "Failed to copy");
  button.dataset.timer = String(env.later(() => { button.textContent = idle; delete button.dataset.idle; }, CODE_FEEDBACK_MS));
  return ok;
}
// ---- end code blocks

// ---- version line
// "RECALL v0.1.0", plus the build id (a short git sha) when the server reports one
function versionText(info, translate) {
  if (!info || !info.version) return "";
  return info.build
    ? translate("RECALL v{version} ({build})", { version: info.version, build: info.build })
    : translate("RECALL v{version}", { version: info.version });
}
// ---- end version line

function renderVersion() {
  const text = versionText(state.versionInfo, tr);
  for (const id of ["login-version", "settings-version"]) $(id).textContent = text;
}

// ---- settings helpers (pure: no DOM, no state; tested without a browser)
// The sections of the user settings dialog and the preferences each one holds (`connections` has none).
const SETTINGS_SECTIONS = {
  general: ["show_thinking", "show_agent_avatar", "auto_fold_steps", "paste_as_file_chars", "paste_as_file_lines", "language", "default_agent_id"],
  models: ["stt_language", "stt_prompt", "early_voice_transcription"],
  chats: ["compaction_trigger_percent", "associative_max_matches", "associative_palace_slots", "disposable_retention_days", "approval_mode", "approval_timeout_minutes", "approval_review_prompt"],
  telegram: ["orchestrator", "core_agent_id"],
  connections: [],
};
// Saving null for these means "follow the default"; the others always hold a value.
const NULLABLE_PREFERENCES = new Set([
  "stt_language", "stt_prompt", "compaction_trigger_percent", "associative_max_matches", "associative_palace_slots", "paste_as_file_chars", "paste_as_file_lines",
  "disposable_retention_days", "orchestrator", "core_agent_id", "default_agent_id", "approval_mode", "approval_timeout_minutes", "approval_review_prompt",
]);

// The agent new chats open with when none is picked: the saved default if the user still has it, else the first
// agent that is not hidden (the first one when all are).
function defaultAgentId(preferences, agents) {
  const list = agents ?? [];
  const saved = preferences?.default_agent_id;
  if (saved && list.some((agent) => agent.id === saved)) return saved;
  const shown = list.find((agent) => !agent.hidden) ?? list[0];
  return shown ? shown.id : null;
}

// The agents a selector offers to talk to: the ones that are not hidden, plus `keepId` (the open agent, or a saved
// choice) even when hidden, so the selector never shows a value it has no option for. The @ list uses every agent.
function selectableAgents(agents, keepId = null) {
  return (agents ?? []).filter((agent) => !agent.hidden || agent.id === keepId);
}

// The Settings > Agents list: own agents, the shared ones (from a space) and the hidden ones; a hidden agent, shared or
// not, goes only under Hidden (a broken file has no flag: shown).
function splitHiddenAgents(agents) {
  const list = agents ?? [];
  return {
    shown: list.filter((agent) => !agent.hidden && !agent.shared),
    shared: list.filter((agent) => !agent.hidden && agent.shared),
    hidden: list.filter((agent) => agent.hidden),
  };
}

// The line on a shared agent's settings page ("" for an own agent).
function sharedAgentNote(agent, translate, me = null) {
  if (!agent?.shared) return "";
  if (agent.billing_user && agent.billing_user === me) return translate("Shared agent · uses your providers and subscriptions");
  const payer = (agent.members ?? []).find((member) => member.id === agent.billing_user);
  return translate("Shared agent · uses the providers and subscriptions of {user}", {
    user: payer?.name || agent.billing_user || translate("the space owner"),
  });
}

// Query string of the chat list request: the open chat is kept (an empty one is not pruned) and hidden chats are asked for.
// `pageId` tells the server which page asks (split-view panes and tabs each have their own): it keeps the empty chat of
// every page open for a while, and a page that moves to another chat releases the previous one.
function chatListQuery(keepId, includeHidden, limit = null, pageId = null) {
  const params = [];
  if (keepId && pageId) params.push(`page=${encodeURIComponent(pageId)}`);
  if (limit) params.push(`limit=${limit}`);
  if (keepId) params.push(`keep=${encodeURIComponent(keepId)}`);
  if (includeHidden) params.push("include_hidden=true");
  return params.length ? `?${params.join("&")}` : "";
}

// The hidden-items button is remembered per browser: hidden chats are off by default, hidden agents are on.
function readShowHidden(storage, key, fallback) {
  try { const v = storage.getItem(key); return v === null ? fallback : v === "1"; } catch { return fallback; }
}
function writeShowHidden(storage, key, on) {
  try { storage.setItem(key, on ? "1" : "0"); } catch { /* private mode: keep it for this page only */ }
}

// Steps of a reply are grouped (pure helpers first). `items` describes the children of the reply in order: {step: part
// of the timeline (thinking, action, approval card), count: 1 when it counts as a step}. Returns the contiguous runs of
// steps worth grouping as {from, to (exclusive), count}; a run without a counted step is left alone.
function stepGroupRuns(items) {
  const runs = [];
  let run = null;
  items.forEach((item, i) => {
    if (!item.step) { run = null; return; }
    if (!run) { run = { from: i, to: i + 1, count: 0 }; runs.push(run); }
    run.to = i + 1;
    run.count += item.count || 0;
  });
  return runs.filter((r) => r.count > 0);
}

function stepGroupLabel(count, tr) {
  return tr(count === 1 ? "Reasoning and tools · {count} step" : "Reasoning and tools · {count} steps", { count });
}

// The number a group shows: the sum of the counts of its steps. A group with no counted step and no approval card
// has nothing to show (`visible` false).
function stepGroupSummary(items) {
  const count = items.reduce((sum, item) => sum + (item.count || 0), 0);
  return { count, visible: count > 0 || items.some((item) => item.card) };
}

// Where a new step goes: into the group right before the current text (`previousIsGroup`), else into a new open one.
function stepGroupPlacement(previousIsGroup) {
  return previousIsGroup ? "join" : "create";
}

const STEP_SELECTOR = "details.thinking, details.action, .approval-card";
function stepItem(node) {
  const showThinking = state.preferences?.show_thinking !== false;
  return {
    step: node.matches(STEP_SELECTOR),
    count: node.matches("details.action") || (showThinking && node.matches("details.thinking")) ? 1 : 0,
    card: node.matches(".approval-card"),
  };
}

// Refreshes the summary line of a group (and hides a group with nothing to show).
function updateStepGroup(group) {
  const { count, visible } = stepGroupSummary([...group.children].filter((node) => node.tagName !== "SUMMARY").map(stepItem));
  group.querySelector(":scope > summary").textContent = stepGroupLabel(count, tr);
  group.hidden = !visible;
}

function newStepGroup() {
  const group = element("details", { className: "steps-group" });
  group.open = true;
  group.append(element("summary", { textContent: stepGroupLabel(0, tr) }));
  return group;
}

// Which step groups close when a reply ends. `rects` are the groups' {top, bottom} on screen, the viewport is
// [viewportTop, viewportBottom]. At the bottom everything closes; otherwise a group that touches the viewport at all stays
// open (the user may be reading it). `above` lists the closed groups lying wholly above the viewport: closing them
// shrinks the content over the reader, so the caller moves the scroll by the height they lose.
function stepGroupsToClose(rects, viewportTop, viewportBottom, atBottom) {
  const close = [];
  const above = [];
  rects.forEach((rect, index) => {
    const empty = rect.bottom <= rect.top;  // hidden or collapsed: nothing to read
    if (!atBottom && !empty && rect.top < viewportBottom && rect.bottom > viewportTop) return;
    close.push(index);
    if (rect.bottom <= viewportTop) above.push(index);
  });
  return { close, above };
}

// The turn is done (or the reply comes from the saved history): the groups of the reply `el` close, and a run of steps
// not yet in a group is wrapped in a closed one. The text stays visible. Nothing folds while a step still runs or an
// approval waits; `history` also folds an interrupted reply. The nodes keep their state and stay openable inside.
// With `box` (the chat scroll box) and a reader not at the bottom, groups in view stay open, and the scroll moves by what
// the closed groups above the view lose (the reading anchor) so the text being read does not jump. Returns the indexes of the groups left open.
function foldReplySteps(el, { history = false, box = null, atBottom = true } = {}) {
  if (!el) return [];
  if (!history && (el.classList.contains("interrupted") || el.classList.contains("error-only") || el.querySelector(":scope > .error-card"))) return;
  if ([...el.querySelectorAll(STEP_SELECTOR)].some((node) => runningSteps.has(node) || node.matches("details.action.running") || (node.matches(".approval-card") && !node.classList.contains("resolved")))) return;
  const children = [...el.children];
  const items = children.map((node) => (node.matches("details.steps-group") ? { step: false } : stepItem(node)));
  for (const { from, to } of stepGroupRuns(items).reverse()) {
    const group = newStepGroup();
    children[from].before(group);
    group.append(...children.slice(from, to));
    updateStepGroup(group);
  }
  const groups = [...el.querySelectorAll(":scope > details.steps-group")];
  if (!box || atBottom) {
    for (const group of groups) group.open = false;
    return [];
  }
  const view = box.getBoundingClientRect();
  const { close } = stepGroupsToClose(groups.map((group) => group.getBoundingClientRect()), view.top, view.bottom, false);
  const anchor = captureAnchor(box);  // closing groups shrinks the content: the reader's place is restored just after
  for (const i of close) groups[i].open = false;
  restoreAnchor(box, anchor);
  return groups.map((_, i) => i).filter((i) => !close.includes(i));
}

// True when the scroll position is within `slack` pixels of the bottom (the user is following the latest content).
function nearBottom(scrollHeight, scrollTop, clientHeight, slack = 30) {
  return scrollHeight - scrollTop - clientHeight <= slack;
}

// Whether a streamed "text" event carries reply text the reader can see (a string or content parts; blank chunks do not count).
function isVisibleReplyText(chunk) {
  if (Array.isArray(chunk)) return chunk.some((part) => part?.type === "text" && typeof part.text === "string" && part.text.trim() !== "");
  return typeof chunk === "string" && chunk.trim() !== "";
}

// The "Jump to latest" button: hidden near the bottom (which also clears the flag); `fresh` is true while visible reply text
// arrived below a reader who is above the bottom.
function jumpLatestView(near, flagged) {
  return { hidden: near, fresh: !near && flagged, flagged: !near && flagged };
}

// Which section is shown and which tab is pressed; an unknown name falls back to the first section.
function settingsSectionView(active) {
  const names = Object.keys(SETTINGS_SECTIONS);
  const current = names.includes(active) ? active : names[0];
  return Object.fromEntries(names.map((name) => [name, { hidden: name !== current, pressed: name === current }]));
}

// The section a preference key belongs to, or null.
function settingsSectionOf(key) {
  return Object.keys(SETTINGS_SECTIONS).find((name) => SETTINGS_SECTIONS[name].includes(key)) ?? null;
}

// Number of pending changes per section, for the dots on the tabs.
function sectionChangeCounts(changes) {
  const counts = Object.fromEntries(Object.keys(SETTINGS_SECTIONS).map((name) => [name, 0]));
  for (const key of Object.keys(changes)) {
    const section = settingsSectionOf(key);
    if (section) counts[section] += 1;
  }
  return counts;
}

// null, undefined and "" all mean "no value"; numbers and numeric strings compare as numbers.
function sameValue(a, b) {
  const empty = (value) => value === null || value === undefined || value === "";
  if (empty(a) || empty(b)) return empty(a) && empty(b);
  if (typeof a === "number" || typeof b === "number") return Number(a) === Number(b);
  return a === b;
}

function differsFromDefault(value, defaultValue) {
  return !sameValue(value, defaultValue);
}

// An "inherits" row (empty = follow the application) is reset to empty, never to the application's number, so it keeps
// following settings.yaml; other rows are reset to their default.
function resetValue(row) {
  return row.inherits ? null : row.getDefault();
}
function resetDisabled(row, current, defaultValue) {
  if (defaultValue === undefined || current === undefined) return true;
  return row.inherits ? sameValue(current, null) : !differsFromDefault(current, defaultValue);
}

// Reads typed text. Thousands separators ("500,000", "500.000", "500 000") are accepted; decimals are not.
// error: null | "format" | "min" | "max"; value is the number whenever the text is numeric.
function parseNumberInput(raw, spec = {}) {
  const text = String(raw ?? "").trim();
  if (text === "") return { empty: true, value: null, error: null };
  if (!/^\d+$/.test(text) && !/^\d{1,3}(?:[.,\s\u00a0\u202f]\d{3})+$/.test(text)) {
    return { empty: false, value: null, error: "format" };
  }
  const value = Number(text.replace(/[.,\s\u00a0\u202f]/g, ""));
  if (spec.min != null && value < spec.min) return { empty: false, value, error: "min" };
  if (spec.max != null && value > spec.max) return { empty: false, value, error: "max" };
  return { empty: false, value, error: null };
}

function clampNumber(value, spec = {}) {
  let result = value;
  if (spec.min != null && result < spec.min) result = spec.min;
  if (spec.max != null && result > spec.max) result = spec.max;
  return result;
}

// One step of the - / + buttons; an empty field starts at its start value, else the default, else the minimum.
function stepNumber(current, direction, spec = {}) {
  if (current === null || current === undefined) return clampNumber(spec.start ?? spec.default ?? spec.min ?? 0, spec);
  return clampNumber(current + direction * (spec.step || 1), spec);
}

function formatNumber(value, language = "en") {
  return new Intl.NumberFormat(language === "es" ? "es" : "en").format(value);
}

// "Allowed: 1–20", "Minimum: 1" or "" depending on the bounds the backend reports.
function rangeText(spec, translate, language = "en") {
  const fmt = (n) => formatNumber(n, language);
  if (spec.min != null && spec.max != null) return translate("Allowed: {min}–{max}", { min: fmt(spec.min), max: fmt(spec.max) });
  if (spec.min != null) return translate("Minimum: {min}", { min: fmt(spec.min) });
  if (spec.max != null) return translate("Maximum: {max}", { max: fmt(spec.max) });
  return "";
}

// What to send for one preference: undefined (unchanged), null (reset: follow the default) or the new value.
function preferenceChange(key, value, original, defaultValue) {
  if (sameValue(value, original)) return undefined;
  if (NULLABLE_PREFERENCES.has(key) && sameValue(value, defaultValue)) return null;
  return value;
}

// The PATCH body for the settings dialog: only the preferences whose value differs from what was loaded.
function settingsChanges(current, original, defaults) {
  const changes = {};
  for (const key of Object.keys(current)) {
    const change = preferenceChange(key, current[key], original[key], defaults[key]);
    if (change !== undefined) changes[key] = change;
  }
  return changes;
}
// Shared-agent invitations: the texts and the nav dot (pure). The dot has several sources (invitations, chat
// notifications): it shows while any of them wants it.
function invitationText(invitation, translate) {
  return translate("{inviter} wants to share {agent} with you", {
    inviter: invitation.inviter_name || invitation.inviter, agent: invitation.agent_name || invitation.agent_id,
  });
}
function invitationNote(invitation, translate) {
  return translate("It uses the providers and subscriptions of {user}. Every member sees all its chats.", {
    user: invitation.billing_name || invitation.inviter_name || invitation.billing_user || invitation.inviter,
  });
}
// The Share block's member rows (pure): who has access, "(you)" after your name, and whose providers and subscriptions the
// agent uses (the billing user). A private agent: only you.
function memberRows(agent, meId, translate) {
  if (!agent?.shared) return [{ id: meId, name: translate("Only you"), you: true, suffix: "", note: "" }];
  const members = agent.members ?? [];
  const billing = members.find((member) => member.id === agent.billing_user);
  return members.map((member) => ({
    id: member.id, name: member.name || member.id, you: member.id === meId,
    suffix: member.id === meId ? translate("(you)") : "",
    note: member.id !== agent.billing_user ? ""
      : member.id === meId ? translate("uses your providers and subscriptions")
        : translate("uses {user}'s providers and subscriptions", { user: billing?.name || billing?.id || agent.billing_user }),
  }));
}
// What identifies the open agent's pending invitations (pure): a change means someone answered, so the members changed.
function shareSignature(invitations, agentId) {
  if (!invitations || !agentId) return null;
  return outgoingFor(invitations, agentId).map((item) => item.id).sort().join(",");
}
function outgoingFor(invitations, agentId) {
  return (invitations?.outgoing ?? []).filter((item) => item.agent_id === agentId && (item.status ?? "pending") === "pending");
}
// The menu-button dot: the strongest level among the chats' and the invitations' ("approval" over "ready").
function navAttentionLevel(chatLevel, invitations) {
  return chatLevel === "approval" ? "approval" : chatLevel || (invitations > 0 ? "ready" : "");
}

// The dream schedule picker <-> the stored fields. The picker compiles to the existing config fields only where the
// result is exact: every N hours/days/weeks is `every_hours` (an interval counted from the last session start);
// a time of day (every 1 day) is `daily_at`; chosen weekdays at a time (every 1 week) is a cron expression.
const DREAM_WEEKDAY_NAMES = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];

// "1,4", "mon-fri", "thu" -> sorted day numbers (0 = Sunday), or null when the field is anything else (steps, "?", "L"...)
function dreamParseWeekdays(field) {
  const value = (text) => {
    if (/^\d$/.test(text)) return Number(text);
    const named = DREAM_WEEKDAY_NAMES.indexOf(text.toLowerCase());
    return named < 0 ? null : named;
  };
  const days = new Set();
  for (const part of field.split(",")) {
    const match = /^([A-Za-z0-9]+)(?:-([A-Za-z0-9]+))?$/.exec(part);
    if (!match) return null;
    const first = value(match[1]);
    const last = match[2] === undefined ? first : value(match[2]);
    if (first === null || last === null || first > 7 || last > 7 || first > last) return null;
    for (let day = first; day <= last; day += 1) days.add(day % 7);
  }
  return [...days].sort((a, b) => a - b);
}

// stored dream fields -> picker state {mode: manual|repeat|activity|cron, n, unit: hours|days|weeks, time, weekdays, cron,
// count, per: chats|messages}; `activity` launches a session after `count` chats or messages instead of by the clock
function dreamPickerFromSchedule(dream) {
  const picker = { mode: "manual", n: null, unit: "hours", time: "", weekdays: [], cron: "", count: null, per: "chats" };
  if (dream.every_chats != null) return { ...picker, mode: "activity", count: dream.every_chats, per: "chats" };
  if (dream.every_messages != null) return { ...picker, mode: "activity", count: dream.every_messages, per: "messages" };
  if (dream.every_hours != null) {
    const hours = dream.every_hours;
    if (hours % 168 === 0) return { ...picker, mode: "repeat", unit: "weeks", n: hours / 168 };
    if (hours % 24 === 0) return { ...picker, mode: "repeat", unit: "days", n: hours / 24 };
    return { ...picker, mode: "repeat", unit: "hours", n: hours };
  }
  if (dream.daily_at != null) return { ...picker, mode: "repeat", unit: "days", n: 1, time: dream.daily_at };
  if (dream.cron != null) {
    const match = /^(\d{1,2}) (\d{1,2}) \* \* (\S+)$/.exec(dream.cron);
    if (match && Number(match[1]) < 60 && Number(match[2]) < 24) {
      const time = `${match[2].padStart(2, "0")}:${match[1].padStart(2, "0")}`;
      if (match[3] === "*") return { ...picker, mode: "repeat", unit: "days", n: 1, time };
      const weekdays = dreamParseWeekdays(match[3]);
      if (weekdays) return { ...picker, mode: "repeat", unit: "weeks", n: 1, time, weekdays };
    }
    return { ...picker, mode: "cron", cron: dream.cron };
  }
  return picker;
}

// picker state -> {every_hours, daily_at, cron, every_chats, every_messages}; n may be null/NaN while the field is invalid (the form blocks saving)
function dreamScheduleFromPicker(picker) {
  const none = { every_hours: null, daily_at: null, cron: null, every_chats: null, every_messages: null };
  if (picker.mode === "activity") return { ...none, [picker.per === "messages" ? "every_messages" : "every_chats"]: picker.count };
  if (picker.mode === "cron") return { ...none, cron: (picker.cron || "").trim() };
  if (picker.mode !== "repeat") return none;
  const n = picker.n;
  const per = { hours: 1, days: 24, weeks: 168 }[picker.unit];
  if (n === 1 && picker.unit === "days" && picker.time) return { ...none, daily_at: picker.time };
  if (n === 1 && picker.unit === "weeks" && picker.weekdays.length && picker.time) {
    const [hour, minute] = picker.time.split(":").map(Number);
    if (picker.weekdays.length === 7) return { ...none, daily_at: picker.time };
    return { ...none, cron: `${minute} ${hour} * * ${[...picker.weekdays].sort((a, b) => a - b).join(",")}` };
  }
  return { ...none, every_hours: n == null || Number.isNaN(n) ? n : n * per };
}
// Save bar of the Soul & memory and Dream tabs: the items whose current text differs from the copy loaded or saved last.
// An item without a snapshot (its tab was never loaded) is never reported, so a reverted edit is clean again.
const SAVEBAR_ITEMS = ["soul", "memory", "user", "dream"];
function savebarChanges(snapshot, current) {
  if (!snapshot) return [];
  return SAVEBAR_ITEMS.filter((item) => typeof snapshot[item] === "string" && current[item] !== snapshot[item]);
}
// The number shown on the bar: one per changed text file, and for the Dream settings one per changed field
// (compared per key of the body that would be sent). The schedule keys are one field, as they are one control.
const DREAM_SCHEDULE_KEYS = ["every_hours", "daily_at", "cron", "every_chats", "every_messages"];
function dreamChangedFields(snapshotJson, currentJson) {
  let before, after;
  try { before = JSON.parse(snapshotJson)?.dream; after = JSON.parse(currentJson)?.dream; } catch { return []; }
  if (!before || !after) return [];
  const fields = new Set();
  for (const key of new Set([...Object.keys(before), ...Object.keys(after)])) {
    if (JSON.stringify(before[key] ?? null) !== JSON.stringify(after[key] ?? null)) fields.add(DREAM_SCHEDULE_KEYS.includes(key) ? "schedule" : key);
  }
  return [...fields];
}
function savebarCount(snapshot, current) {
  return savebarChanges(snapshot, current).reduce(
    (total, item) => total + (item === "dream" ? Math.max(1, dreamChangedFields(snapshot.dream, current.dream).length) : 1), 0);
}
// ---- end settings helpers

// ---- number fields and setting rows (DOM)
// Every setting is a `.setting-row`: label, help, control, a muted "Default: X" line and a reset button that is
// enabled only while the value differs from the default. Number inputs (`input[data-number]`) become a text
// field with - / + buttons, a unit and inline validation.
const settingRows = [];
const numberZeroText = new Map(); // input id -> () => text shown for a default of 0 ("no limit")
const numberSpecs = new Map(); // input id -> () => ({ default, min, max, step })

function uiLanguage() {
  return state.preferences?.language ?? "en";
}

function unitLabel(unit) {
  switch (unit) {
    case "matches": return tr("matches");
    case "days": return tr("days");
    case "steps": return tr("steps");
    case "tokens": return tr("tokens");
    case "chars": return tr("characters");
    case "lines": return tr("lines");
    case "minutes": return tr("minutes");
    case "seconds": return tr("seconds");
    case "messages": return tr("messages");
    case "rounds": return tr("rounds");
    case "percent": return "%";
    default: return "";
  }
}

function numberSpec(input) {
  const spec = numberSpecs.get(input.id)?.() ?? {};
  return { ...spec, step: Number(input.dataset.step) || 1, start: input.dataset.start ? Number(input.dataset.start) : undefined };
}

function numberMessageElement(input) {
  const field = input.closest(".num-field");
  let element = input.closest(".setting-row")?.querySelector(".setting-error");
  if (!element) {
    element = field.nextElementSibling?.classList.contains("setting-error") ? field.nextElementSibling : null;
    if (!element) {
      element = Object.assign(document.createElement("span"), { className: "setting-error error" });
      element.setAttribute("role", "alert");
      field.after(element);
    }
  }
  return element;
}

function showNumberMessage(input, text, blocking) {
  numberMessageElement(input).textContent = text;
  if (blocking) input.setAttribute("aria-invalid", "true");
  else input.removeAttribute("aria-invalid");
}

function numberErrorText(parsed, spec) {
  if (parsed.error === "format") return tr("Enter a whole number.");
  if (parsed.error === "min") return tr("Must be at least {min}.", { min: formatNumber(spec.min, uiLanguage()) });
  if (parsed.error === "max") return tr("Must be at most {max}.", { max: formatNumber(spec.max, uiLanguage()) });
  return "";
}

// null when empty, NaN when the text is not valid, else the number
function numberValue(id) {
  const input = $(id);
  const parsed = parseNumberInput(input.value, numberSpec(input));
  if (parsed.empty) return null;
  return parsed.error ? Number.NaN : parsed.value;
}

function setNumberValue(input, value) {
  input.value = value == null ? "" : formatNumber(value, uiLanguage());
  showNumberMessage(input, "", false);
}

function fireChange(element) {
  element.dispatchEvent(new Event("input", { bubbles: true }));
  element.dispatchEvent(new Event("change", { bubbles: true }));
}

// Enter or blur: out-of-range numbers are clamped (and the message says so); text that is no number stays and blocks saving.
function commitNumber(input) {
  const spec = numberSpec(input);
  const parsed = parseNumberInput(input.value, spec);
  if (parsed.empty) return showNumberMessage(input, "", false);
  if (parsed.error === "format") return showNumberMessage(input, numberErrorText(parsed, spec), true);
  if (parsed.error) {
    setNumberValue(input, clampNumber(parsed.value, spec));
    return showNumberMessage(input, tr("Adjusted to the allowed range ({min}–{max}).", {
      min: spec.min == null ? "…" : formatNumber(spec.min, uiLanguage()),
      max: spec.max == null ? "…" : formatNumber(spec.max, uiLanguage()),
    }), false);
  }
  setNumberValue(input, parsed.value);
}

function stepNumberField(input, direction) {
  const spec = numberSpec(input);
  const parsed = parseNumberInput(input.value, spec);
  const current = parsed.value;
  setNumberValue(input, stepNumber(current, direction, spec));
  fireChange(input);
}

function setupNumberFields() {
  for (const input of document.querySelectorAll("input[data-number]")) {
    const field = document.createElement("span");
    field.className = "num-field";
    const button = (direction, text) => {
      const element = Object.assign(document.createElement("button"), { type: "button", className: "num-step", textContent: text });
      element.dataset.direction = String(direction);
      element.addEventListener("click", () => stepNumberField(input, direction));
      return element;
    };
    const unit = Object.assign(document.createElement("span"), { className: "num-unit model-note" });
    input.before(field);
    field.append(button(-1, "−"), input, button(1, "+"), unit);
    input.addEventListener("input", () => {
      const parsed = parseNumberInput(input.value, numberSpec(input));
      showNumberMessage(input, numberErrorText(parsed, numberSpec(input)), parsed.error === "format");
    });
    input.addEventListener("change", () => commitNumber(input));
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") { event.preventDefault(); commitNumber(input); fireChange(input); }
      else if (event.key === "ArrowUp" || event.key === "ArrowDown") {
        event.preventDefault();
        stepNumberField(input, event.key === "ArrowUp" ? 1 : -1);
      }
    });
  }
}

function refreshNumberFields() {
  for (const input of document.querySelectorAll("input[data-number]")) {
    const field = input.closest(".num-field");
    if (!field) continue;
    const spec = numberSpec(input);
    const [minus, plus] = field.querySelectorAll(".num-step");
    minus.disabled = plus.disabled = input.disabled;
    minus.setAttribute("aria-label", tr("Decrease"));
    plus.setAttribute("aria-label", tr("Increase"));
    field.querySelector(".num-unit").textContent = unitLabel(input.dataset.unit);
    input.placeholder = spec.default == null ? "" : spec.default === 0 && numberZeroText.has(input.id)
      ? numberZeroText.get(input.id)() : formatNumber(spec.default, uiLanguage());
  }
}

// The first enabled number input in `scope` whose text is not a valid number; it already shows its message.
function firstInvalidNumber(scope) {
  for (const input of scope.querySelectorAll("input[data-number]")) {
    if (input.disabled) continue;
    const parsed = parseNumberInput(input.value, numberSpec(input));
    if (parsed.error) {
      showNumberMessage(input, numberErrorText(parsed, numberSpec(input)), true);
      return input;
    }
  }
  return null;
}

// Makes a field visible (its tab, its section, the Advanced disclosure) and focuses it.
function revealField(input) {
  const details = input.closest("details");
  if (details) details.open = true;
  const panel = input.closest(".agent-panel");
  if (panel?.id.startsWith("agent-panel-")) showAgentPanel(panel.id.replace("agent-panel-", ""));
  if (panel?.id === "dream-form") showAgentPanel("dream");
  const section = input.closest(".settings-section");
  if (section?.id.startsWith("settings-section-")) showSettingsSection(section.id.replace("settings-section-", ""));
  input.focus();
}

// A row is wired once: `read()` the current value, `write(v)` set it, `getDefault()` the effective default
// (undefined while unknown), `describe(v)` the default as text.
function registerRow(controlId, config) {
  const element = $(controlId).closest(".setting-row");
  const row = { id: controlId, element, ...config };
  settingRows.push(row);
  element.querySelector(".setting-reset").addEventListener("click", () => {
    const value = resetValue(row);
    if (value === undefined) return;
    row.write(value);
    fireChange(element);
  });
  return row;
}

function refreshRow(row) {
  const defaultValue = row.getDefault();
  const current = row.read();
  const hint = row.element.querySelector(".setting-default");
  const reset = row.element.querySelector(".setting-reset");
  const unknown = defaultValue === undefined;
  let text = unknown ? "" : tr("Default: {value}", { value: row.describe(defaultValue) });
  if (!unknown && row.range) {
    const range = rangeText(row.range(), tr, uiLanguage());
    if (range) text += ` · ${range}`;
  }
  hint.textContent = text;
  reset.disabled = resetDisabled(row, current, defaultValue);
  const label = tr("Reset to default");
  reset.title = label;
  reset.setAttribute("aria-label", label);
}

function refreshRows(scope = document) {
  refreshNumberFields();
  for (const row of settingRows) if (scope.contains(row.element)) refreshRow(row);
}

// typing, stepping, resetting: keep the default hints and reset buttons of the form in step
for (const type of ["input", "change"]) {
  document.addEventListener(type, (event) => {
    const scope = event.target.closest?.("#settings-form, #agent-form, #dream-form");
    if (scope) refreshRows(scope);
  });
}

// ---- row kinds
function optionText(selectId, value) {
  const option = [...$(selectId).options].find((item) => item.value === (value ?? ""));
  return option ? option.textContent : String(value);
}
const onOff = (value) => tr(value ? "On" : "Off");

function checkboxRow(id, getDefault, afterWrite) {
  return registerRow(id, {
    getDefault, describe: onOff, read: () => $(id).checked, write: (value) => { $(id).checked = value; afterWrite?.(); },
  });
}
function selectRow(id, getDefault, afterWrite) {
  return registerRow(id, {
    getDefault, describe: (value) => optionText(id, value), read: () => $(id).value || null,
    write: (value) => { $(id).value = value ?? ""; afterWrite?.(); },
  });
}
// `inherits`: empty means "follow the application", so the default is its live value and reset empties the field.
// `zeroText`: what a default of 0 means (for example "no limit").
function numberRow(id, getSpec, nullText, { inherits = false, zeroText = null } = {}) {
  numberSpecs.set(id, getSpec);
  if (zeroText) numberZeroText.set(id, zeroText);
  return registerRow(id, {
    inherits,
    getDefault: () => { const spec = getSpec(); return spec ? spec.default : undefined; },
    describe: (value) => (value == null ? nullText()
      : value === 0 && zeroText ? zeroText() : `${formatNumber(value, uiLanguage())} ${unitLabel($(id).dataset.unit)}`.trim()),
    range: () => getSpec() ?? {},
    read: () => numberValue(id), write: (value) => setNumberValue($(id), value),
  });
}
// ---- end number fields and setting rows

const SORT_LABELS = {
  favorites: "Favorites first", name: "Name A-Z", "prompt-asc": "Input price: low to high",
  "prompt-desc": "Input price: high to low", "completion-asc": "Output price: low to high",
  "completion-desc": "Output price: high to low",
};

// static texts of the model picker dialog that translateInterface's id/text pairs do not reach
function translateModelDialog() {
  for (const option of $("model-sort").options) option.textContent = tr(SORT_LABELS[option.value]);
  for (const [id, text] of [
    ["model-sort-text", "Sort"], ["model-tools-text", "Tools"], ["model-images-text", "Image input"],
    ["model-reasoning-text", "Reasoning"], ["model-audio-text", "Audio input"], ["model-video-text", "Video input"],
    ["model-files-text", "Files"], ["model-cache-text", "Cache"], ["model-imagegen-text", "Image output"],
  ]) $(id).textContent = tr(text);
  $("model-capabilities").setAttribute("aria-label", tr("Model capabilities"));
  $("model-search").placeholder = tr("Search by model name or ID");
  $("model-search").setAttribute("aria-label", tr("Search models"));
  $("model-refresh").title = tr("Refresh");
  $("model-refresh").setAttribute("aria-label", tr("Refresh"));
  $("model-close").title = tr("Close");
  $("model-close").setAttribute("aria-label", tr("Close model selector"));
  updateModelControls();
}

// The Appearance block of the settings (accent and the two backgrounds) is plain markup in English: every text, label and
// tooltip in it is translated from the English kept the first time, so switching the language back and forth is exact.
// Notes the panel writes itself (and the preset names) ask `recallAppearance.translate`.
function translateAppearance() {
  const appearance = globalThis.recallAppearance;
  if (appearance) appearance.translate = (text) => tr(text);
  for (const element of document.querySelectorAll(".appearance h3, .appearance legend, .appearance p.model-note:not([id]), .appearance .sw > span:not(.dot), .appearance button.icon-btn")) {
    element.dataset.en ??= element.textContent;
    element.textContent = tr(element.dataset.en);
  }
  for (const element of document.querySelectorAll(".appearance [aria-label], .appearance [title], .appearance [placeholder]")) {
    for (const [attribute, key] of [["aria-label", "enLabel"], ["title", "enTitle"], ["placeholder", "enPlaceholder"]]) {
      if (!element.hasAttribute(attribute)) continue;
      element.dataset[key] ??= element.getAttribute(attribute);
      element.setAttribute(attribute, tr(element.dataset[key]));
    }
  }
  appearance?.apply({});   // draws the notes again in the current language
}

function translateInterface() {
  dashboardInstance?.relabel();
  renderVersion();
  translateAppearance();
  renderMessageQueue();
  updateSendButton();
  for (const [id, text] of [
    ["settings-title", "User settings"], ["settings-save", "Save settings"],
    ["tasks-title", "Automations"],
    ["automations-hint", "Things an agent does later. Ask an agent that has the Automations tool group, or create one here."],
    ["automation-new-label", "New automation"], ["automations-empty", "No automations yet."],
    ["automation-agent-label", "Agent"], ["automation-title-label", "Title"], ["automation-instruction-label", "Instruction"],
    ["automation-kind-label", "When"], ["automation-minutes-label", "Minutes"], ["automation-cron-label", "Cron"],
    ["automation-at-label", "Date and time"], ["automation-process-label", "Process id"], ["automation-remember-label", "Can write its own memory"],
    ["automation-note", "Times are in Europe/Madrid."], ["automation-save", "Save"], ["automation-cancel", "Cancel"],
    ["task-dialog-banner-text", "Internal worker chat: read-only, not part of your chat list. Use Steer on the task card to correct it."],
    ["settings-thinking-label", "Show model thinking"],
    ["settings-thinking-hint", "Shows the model's reasoning above its replies in the chat."],
    ["settings-agent-avatar-label", "Show the agent's picture in replies"],
    ["settings-auto-fold-label", "Auto-fold reasoning and tool steps"],
    ["settings-group-pasting", "Pasting"],
    ["settings-paste-chars-label", "Attach long pasted text above (characters)"],
    ["settings-paste-chars-hint", "A text you paste into the message box that is longer than this becomes a text file attachment instead of filling the message; the agent gets the file, not the text in its context. 0 turns this limit off. Ctrl+Shift+V (Cmd+Shift+V) always pastes plain text."],
    ["settings-paste-lines-label", "Attach long pasted text above (lines)"],
    ["settings-paste-lines-hint", "Same, counted in lines. The first limit reached applies; with both at 0, pasted text is never turned into a file."],
    ["settings-auto-fold-hint", "Reasoning and tool steps are grouped in one collapsible block. When a reply finishes, the block folds unless you are reading it; chats you reopen show it folded."],
    ["settings-agent-avatar-hint", "Shows the agent's profile picture at the start of its replies in the chat. Agents without a picture are not affected."],
    ["settings-compaction-trigger-label", "Automatic compaction trigger"],
    ["settings-compaction-trigger-hint", "Percent of the context window at which long chats are compacted automatically. It applies to agents that keep the default compaction settings; an agent with its own trigger or units keeps it. Each chat can turn automatic compaction off from its context panel."],
    ["settings-assoc-max-label", "Maximum associative memory matches"],
    ["settings-assoc-max-hint", "Most memory fragments suggested to the agent per message. The minimum similarity is set by the application, not by you."],
    ["settings-assoc-palace-label", "Fragments reserved for the mind palace"],
    ["settings-assoc-palace-hint", "Of those fragments, how many are kept for the agent's own notes when they are relevant enough, so chats do not crowd them out. 0 turns this off."],
    ["settings-orchestrator-label", "Choose the agent automatically in Telegram"],
    ["settings-orchestrator-hint", "When a Telegram message starts a new chat, a fast model picks the best agent from the agents' descriptions. You can still override it with the buttons. The message text and the agents' names and descriptions are sent to the decision model's provider."],
    ["settings-default-agent-label", "Default agent"],
    ["settings-default-agent-hint", "Used for new chats when you do not pick an agent, and by the Telegram router when it is unsure (unless a core agent is set)."],
    ["settings-core-agent-label", "Core agent (used when unsure)"],
    ["settings-core-agent-hint", "The agent that answers greetings and general talk when no agent is clearly the best fit."],
    ["settings-approval-mode-label", "Approval mode for new chats"],
    ["settings-approval-mode-hint", "How new chats handle actions that need your approval. Each chat can change it from the selector under the message box."],
    ["settings-reviewer-prompt-label", "Reviewer instructions"],
    ["settings-reviewer-prompt-hint", "In Smart mode a small reviewer model decides which actions it may approve for you. Your text replaces its default guidance; its fixed safety rules always stay, and it can only approve or ask you. Empty uses the default guidance, shown here in grey."],
    ["settings-disposable-days-label", "Days to keep disposable chats"],
    ["settings-disposable-days-hint", "Disposable chats are deleted after this many days without activity."],
    ["settings-approval-timeout-label", "Approval card expiry"],
    ["settings-approval-timeout-hint", "Minutes a card waits for your answer before it is denied. 0 means it never expires: the agent waits until you answer or stop it."],
    ["settings-language-label", "Language"], ["settings-theme-label", "Theme"],
    ["settings-date-order-label", "Date order"], ["settings-time-format-label", "Time format"],
    ["settings-date-order-hint", "How dates are written in the chat list and in message times. The year is left out for dates in the current year."],
    ["settings-time-format-hint", "24 hours (15:30) or 12 hours (3:30 PM). Applied at once and synced across your devices."],
    ["settings-date-order-dmy", "Day / month / year"], ["settings-date-order-mdy", "Month / day / year"], ["settings-date-order-ymd", "Year - month - day"],
    ["settings-time-format-24h", "24 hours"], ["settings-time-format-12h", "12 hours (AM/PM)"],
    ["settings-approval-mode-manual", "Manual"], ["settings-approval-mode-normal", "Normal"], ["settings-approval-mode-smart", "Smart"], ["settings-approval-mode-unrestricted", "Unrestricted"],
    ["settings-language-hint", "Language of the application, here and in Telegram."],
    ["settings-theme-hint", "Applied at once and synced across your devices."],
    ["agent-avatar-legend", "Profile picture"], ["agent-avatar-upload", "Upload image"], ["agent-avatar-remove", "Remove"],
    ["agent-avatar-free-label", "No circle or border"],
    ["agent-avatar-free-hint", "For transparent PNGs: the image is shown as it is, without cropping."],
    ["settings-avatar-title", "Profile picture"], ["settings-avatar-upload", "Upload image"], ["settings-avatar-remove", "Remove"],
    ["settings-avatar-note", "Your profile picture is shown next to your name. It applies at once and needs no Save."],
    ["settings-avatar-hint", "PNG, JPEG, WEBP or GIF, up to 5 MiB. Shown at 32 px."],
    ["settings-avatar-free-label", "No circle or border"],
    ["settings-avatar-free-hint", "For transparent PNGs: the image is shown as it is, without cropping."],
    ["settings-theme-system", "System"], ["settings-theme-light", "Light"], ["settings-theme-dark", "Dark"],
    ["settings-note", "Settings are shared with Telegram. Chats without a selected model use your current defaults."],
    ["settings-stt-language-label", "Voice message language"],
    ["settings-stt-language-hint", "The language you speak in voice messages. Auto-detect can misread short clips."],
    ["settings-stt-language-auto", "Auto-detect"],
    ["settings-stt-prompt-label", "Voice vocabulary and context"],
    ["settings-stt-prompt-hint", "Helps the speech-to-text model get your voice messages right. The text is sent as free-text context (used by OpenAI and Whisper-type models) and also as a list of words, split at commas, semicolons and line breaks (used by models such as Mistral Voxtral and ElevenLabs Scribe). Models that support neither ignore it. A short comma-separated list of unusual words and names works best on every model."],
    ["settings-voice-early-label", "Transcribe voice notes as soon as I record them"],
    ["settings-voice-early-hint", "What was heard shows on the recording before you send it, so you can correct it. Uses your speech-to-text quota and sends the audio to the provider even if you never send the message."],
    ["settings-group-appearance", "Appearance"], ["settings-group-language", "Language"], ["settings-group-defaults", "Defaults"],
    ["settings-group-memory", "Memory"], ["settings-group-retention", "Disposable chats"], ["settings-group-approvals", "Approvals"],
    ["settings-group-reviewer", "Smart reviewer"], ["settings-group-routing", "Agent routing"], ["settings-group-services", "Services"],
    ["settings-group-users-add", "Add user"], ["settings-group-users-list", "Users"],
    ["settings-groups-collapse", "Collapse all"], ["settings-groups-expand", "Expand all"],
    ["settings-groups-collapse-general", "Collapse all"], ["settings-groups-expand-general", "Expand all"], ["settings-groups-collapse-providers", "Collapse all"], ["settings-groups-expand-providers", "Expand all"], ["settings-groups-collapse-users", "Collapse all"], ["settings-groups-expand-users", "Expand all"],
    ["settings-groups-collapse-telegram", "Collapse all"], ["settings-groups-expand-telegram", "Expand all"], ["settings-groups-collapse-connections", "Collapse all"], ["settings-groups-expand-connections", "Expand all"], ["settings-groups-collapse-models", "Collapse all"], ["settings-groups-expand-models", "Expand all"],
    ["settings-tab-general-text", "General"], ["settings-tab-models-text", "Models"],
    ["settings-tab-chats-text", "Chats & memory"], ["settings-tab-telegram-text", "Telegram"],
    ["settings-tab-connections-text", "Connections (MCP)"], ["settings-tab-providers-text", "Providers"], ["providers-title", "Providers"], ["openrouter-key-title", "OpenRouter"], ["openrouter-key-label", "API key"],
    ["openrouter-key-save", "Save key"], ["openrouter-key-remove", "Remove key"],
    ["openrouter-levels-title", "Usage colours"], ["openrouter-levels-dollars", "By balance ($)"], ["openrouter-levels-percent", "By percent (%)"],
    ["openrouter-orange-label", "Orange below"], ["openrouter-red-label", "Red below"], ["openrouter-levels-save", "Save"], ["openrouter-levels-restore", "Restore defaults"],
    ["usage-show-openrouter-label", "Always show in the usage meter"], ["usage-show-claude-label", "Always show in the usage meter"], ["usage-show-chatgpt-label", "Always show in the usage meter"],
    ["usage-show-openrouter-hint", "Otherwise it only appears when the chat model uses this provider."], ["usage-show-claude-hint", "Otherwise it only appears when the chat model uses this provider."], ["usage-show-chatgpt-hint", "Otherwise it only appears when the chat model uses this provider."],
    ["model-zdr-text", "ZDR only (OpenRouter)"],
    ["agent-label", "Agent"], ["chat-model-label", "Chat model"], ["chat-effort-text", "Reasoning effort"],
    
    ["model-zdr-warning", "ZDR is not required for your next selection. Providers may retain your prompts and replies. Your OpenRouter account may still enforce ZDR."],
    ["tab-chats", "Chats"], ["tab-agents", "Agents"], ["tab-dashboard", "Dashboard"],
    ["dashboard-user-label", "User"], ["dashboard-range-label", "Period"], ["dashboard-auto-label", "Auto refresh"],
    ["agent-hidden-label", "Hidden"],
    ["agent-share-legend", "Share"], ["agent-share-invite", "Invite"], ["agent-leave", "Leave"], ["agent-unshare", "Unshare"],
    ["agent-share-hint", "Invite another user by their user id. They get access to this agent and all its chats."],
    ["agent-hidden-hint", "A hidden agent is left out of the agent selectors and listed under Hidden agents. You can still talk to it with @ and open a chat with it from here."],
    ["agent-open-chat", "Open chat with this agent"],
    ["agent-new-label", "New agent"], ["agents-empty", "Select an agent to edit it, or create a new one."],
    ["agent-name-label", "Name"], ["agent-description-label", "Description"],
    ["agent-description-hint", "Optional. Shown in the agent list; not sent to the agent's chat model. The Telegram orchestrator reads it to pick agents: one or two sentences, what topics should this agent answer?"],
    ["agent-prompt-label", "Personality (SOUL.md)"], ["agent-behavior-label", "Chat behavior"],
    ["agent-identity-legend", "Identity"], ["agent-model-legend", "Model and reasoning"],
    ["agent-use-task-complexity-label", "Use task complexity to select the model"],
    ["agent-task-complexity-hint", "Only for tasks delegated to this agent. Uses the active profile's worker models when available."],
    ["agent-effort-hint", "How much the model thinks before answering. Models without effort levels ignore it."],
    ["agent-reasoning-hint", "Asks models that support it to reason before answering."],
    ["agent-keep-reasoning-hint", "Keeps the model's reasoning in the saved conversation instead of dropping it."],
    ["agent-reasoning-tokens-hint", "Caps the tokens the model may spend reasoning. Not every model supports a limit."],
    ["agent-stream-hint", "Shows the reply as it is written instead of all at once."],
    ["agent-tools-hint", "Lets the agent call tools; the groups below choose which."],
    ["agent-prompt-hint", "Saved as the agent's SOUL.md. Leave it empty to start with the default SOUL.md; edit it later in the Soul & memory tab."],
    ["soul-default", "Insert default template"],
    ["agent-stream-label", "Stream replies"], ["agent-memory-label", "Use memory"],
    ["agent-reasoning-label", "Reasoning"], ["agent-keep-reasoning-label", "Keep reasoning in memory"],
    ["agent-recall-knowledge-label", "RECALL knowledge (how RECALL works)"],
    ["agent-recall-knowledge-hint", "Gives the agent a built-in, read-only guide to how RECALL works. Takes effect in new chats."],
    ["agent-tools-label", "Use tools"], ["agent-associative-label", "Associative memory"],
    ["agent-associative-off", "Off"], ["agent-associative-llm", "Query from a small model"],
    ["agent-associative-question", "Search with your message"],
    ["agent-associative-execution-label", "Associative search timing"],
    ["agent-associative-parallel", "In parallel with the reply"], ["agent-associative-sequential", "Before the reply"],
    ["agent-tool-groups-label", "Tool groups"],
    ["agent-terminal-legend", "Terminal"], ["agent-terminal-default-label", "Default backend"],
    ["agent-terminal-no-backends", "No terminal backends are configured. Add one under terminal_backends in your user configuration; see docs/user-guide/terminal.md."],
    ["agent-terminal-timeout-label", "Command timeout (seconds)"],
    ["agent-level-legend", "Permission level"], ["agent-level-label", "Level"],
    ["agent-approvals-legend", "Terminal approvals"], ["agent-rules-label", "Approval rules"],
    ["agent-rules-hint", "Rules of this agent for commands and file operations. The strictest verdict wins: deny beats ask, ask beats allow. Hardline commands and protected paths are always refused."],
    ["agent-rules-default-label", "When no rule matches"], ["agent-rules-default-inherit", "Follow the user and installation defaults"],
    ["agent-rules-default-ask", "Ask"], ["agent-rules-default-deny", "Deny"], ["agent-rules-default-allow", "Allow"],
    ["agent-rules-empty", "This agent has no rules of its own."], ["agent-rules-add", "Add rule"],
    ["agent-rules-effective-summary", "Effective rules (read only)"],
    ["settings-tab-users-text", "Users"], ["users-title", "Users"], ["user-add", "Add user"], ["wizard-title", "Add user"],
    ["wizard-id-label", "User id"], ["wizard-name-label", "Name"], ["wizard-language-label", "Language"], ["wizard-level-label", "Maximum level"],
    ["wizard-password-label", "Password (leave empty to generate one)"], ["wizard-create", "Create user"],
    ["wizard-generated-label", "Generated password (shown only once):"], ["wizard-access-title", "Provider access"],
    ["wizard-key-label", "OpenRouter API key for this user (write-only)"], ["wizard-key-save", "Save key"],
    ["wizard-claude-start", "Sign in to Claude for this user"], ["wizard-claude-note", "Open the link, sign in to Claude, then paste the code it shows."],
    ["wizard-claude-link", "Open Claude sign-in"], ["wizard-claude-send", "Send code"], ["wizard-claude-cancel", "Cancel"],
    ["wizard-next-agent", "Next: first agent"], ["wizard-agent-title", "First agent"], ["wizard-agent-id-label", "Agent id"],
    ["wizard-agent-name-label", "Name"], ["wizard-template-label", "Template"],
    ["wizard-model-label", "Model (optional; the list needs the user's key or login)"], ["wizard-agent-create", "Create agent"],
    ["wizard-skip-agent", "Skip"], ["wizard-review-title", "Review"], ["wizard-close", "Close"],
    ["models-switch-profiles", "Profiles"], ["models-switch-platform", "Platform models"], ["platform-title", "Platform models"],
    ["platform-note", "Models shared by every user. A change applies at once."],
    ["users-note", "The maximum level is the highest permission level a user may give their agents. Only administrators change it, never their own. A level cannot go below the level of one of the user's agents."],
    ["agent-approval-rules-label", "Learned approvals"], ["agent-approval-rules-hint", "Saved when you choose Always for this agent on an approval card. Remove one to be asked again, or reset them all."],
    ["agent-approval-rules-empty", "No learned approvals."], ["agent-approval-rules-reset", "Reset to defaults"],
    ["agent-effort-label", "Reasoning effort"], ["agent-effort-default", "Default"],
    ["agent-tokens-enabled-label", "Limit reasoning tokens"],
    ["agent-delegation-legend", "Delegation"], ["agent-delegation-enabled-label", "Delegation enabled"],
    ["agent-delegation-enabled-hint", "Switches the task tools off without removing the group."],
    ["agent-delegation-groups-label", "Tool groups a task may be given"],
    ["agent-delegation-parallel-label", "Parallel tasks per chat"],
    ["agent-delegation-parallel-hint", "Can only lower the application's limit. Empty uses the application's limit."],
    ["agent-delegation-timeout-label", "Time limit per task"], ["agent-delegation-tokens-label", "Token limit per task"],
    ["agent-delegation-tokens-hint", "Input plus output tokens of one task, summed over every model call (cached reads included). 0 = no limit, not recommended."],
    ["agent-delegation-targets-label", "Agents it may hand tasks to"],
    ["agent-delegation-text-label", "Text size limit per field"],
    ["agent-delegation-text-hint", "Longest goal, context, instructions or steering text of a task. 0 = no limit."],
    ["agent-memory-limits-legend", "Memory limits"],
    ["agent-memory-limits-save", "Save limits"], ["agent-memory-limits-hint", "Maximum characters of each file. Empty uses the application's default."],
    ["agent-delegation-model-label", "Default worker model"],
    ["agent-delegation-model-hint", "Model of fresh workers when the agent names none. Empty uses the model of the chat."],
    ["agent-delegation-targets-hint", "Without any, it can only use fresh workers. An agent that can write its own memory keeps what it learns from the task."],
    ["agent-delegation-no-agents", "You have no other agents."],
    ["agent-max-hops-label", "Tool rounds per turn"],
    ["agent-compaction-enabled-label", "Compact long chats"],
    ["agent-compaction-enabled-hint", "When the context grows past the trigger, a small model summarises the older part; the recent messages stay word for word. /compact does it on demand."],
    ["agent-compaction-mode-label", "Compaction units"],
    ["agent-compaction-percent", "Percent of the context window"], ["agent-compaction-tokens", "Tokens"],
    ["agent-compaction-trigger-label", "Compact at"],
    ["agent-compaction-keep-label", "Keep word for word"],
    ["agent-compaction-keep-hint", "The most recent part of the chat that is never summarised."],
    ["agent-compaction-model-label", "Summary model"],
    ["agent-compaction-model-hint", "Empty uses the chat's own model."],
    ["agent-max-hops-hint", "How many tool round-trips the agent may do before it must answer. Empty uses the application value."],
    ["agent-save", "Save agent"], ["agent-delete", "Delete agent"],
    ["agent-tab-basic-text", "Basic"], ["agent-tab-tools-text", "Tools"],
    ["agent-tab-mcp-text", "MCP"], ["agent-tab-soul-text", "Soul & memory"], ["agent-tab-dream-text", "Dream"],
    ["agent-tab-sessions-text", "Dream sessions"],
    ["soul-note", "These files are part of every chat's system prompt. Changes apply to new chats."],
    ["soul-title", "Personality (SOUL.md)"], ["agent-savebar-save", "Save changes"], ["agent-savebar-discard", "Discard changes"],
    ["soul-history-note", "The last versions are saved before every change."], ["soul-version-close", "Close"],
    ["memory-title", "Agent notes (MEMORY.md)"],
    ["user-memory-title", "About the user (USER.md)"],
    ["memory-entries-note", "Separate memory entries with a line holding only §."],
    ["dream-note", "In a dream the agent reviews its recent chats in the background and updates its own SOUL, memories, skills and notes. Nothing is sent to you during a dream."],
    ["dream-schedule-label", "Schedule"], ["dream-mode-manual-label", "Manual only"],
    ["dream-mode-repeat-label", "Repeat"], ["dream-repeat-every-label", "every"], ["dream-repeat-time-label", "At"],
    ["dream-mode-activity-label", "After"], ["dream-activity-hint", "Counts chats or messages of any kind (also automation and task chats) since the last dream started. Dream sessions are not counted and never start while another runs."],
    ["dream-mode-cron-label", "Advanced: cron expression"], ["dream-cron-hint", "Cron: five fields (minute hour day month weekday) in local time, e.g. 0 22 * * thu is Thursdays at 22:00."],
    ["dream-schedule-reset-label", "Reset the whole schedule"],
    ["dream-schedule-hint", "Scheduled sessions are skipped while no chat is pending. You can always start one by hand, from the Dream sessions tab or with /dream start in a chat."],
    ["dream-model-legend", "Model and limits"], ["dream-model-label", "Model"], ["dream-model-browse", "Browse"],
    ["dream-model-hint", "Empty uses the agent's default chat model, else yours."],
    ["agent-model-label", "Default model"], ["agent-model-browse", "Browse"], ["agent-delegation-model-browse", "Browse"],
    ["agent-model-hint", "Empty follows your default model. A model chosen inside a chat still takes precedence."],
    ["dream-effort-label", "Reasoning effort"], ["dream-effort-none", "No reasoning request"],
    ["dream-max-tokens-label", "Maximum tokens"],
    ["dream-max-tokens-hint", "Input plus output tokens per session; 0 = no cap."],
    ["dream-max-minutes-label", "Maximum minutes"],
    ["dream-max-minutes-hint", "Time limit per session. One minute before it the agent is told to wrap up; at the limit the session is closed."],
    ["dream-cancel", "Cancel dream"],
    ["dream-tools-legend", "Dream reading tools"],
    ["dream-tools-hint", "Chats, mind palace and the agent's own files are always available."],
    ["dream-tool-web-label", "Web search (needs Tavily)"],
    ["dream-tool-folders-label", "User folders, read-only (needs a folder in the Folders tab)"],
    ["agent-tab-folders-text", "Folders"],
    ["agent-folders-note", "Folders on the computer running RECALL, such as an Obsidian vault. Each one is a source named after it (name:path/note.md). Chats reach them with the folder tool groups; dreams only read them."],
    ["agent-folders-flags-note", "Indexed folders feed associative memory and query_memory. A read-only folder is never edited, whatever the tool groups."],
    ["agent-folder-add", "Add folder"], ["index-title", "Memory index"], ["index-reindex", "Reindex"],
    ["index-rebuild", "Rebuild from scratch"],
    ["index-hint", "Reindex scans every source now, folders included, and embeds only what changed. Rebuilding embeds everything again."],
    ["dream-prompt-legend", "Dream prompt"], ["dream-after-legend", "Notifications and workers"],
    ["dream-prompt-hint", "Empty uses the built-in prompt, shown as the placeholder."],
    ["dream-prompt-copy", "Edit a copy of the default"], ["dream-prompt-reset", "Reset to default"],
    ["dream-notify-label", "Notify me on Telegram when a session ends"],
    ["dream-delegate-label", "Read long chats with read-only workers"],
    ["dream-delegate-model-label", "Worker model"], ["dream-delegate-model-browse", "Browse"],
    ["dream-delegate-model-hint", "Model of the reading workers, e.g. a cheaper one. Empty uses the dream's model."],
    ["dream-delegate-hint", "Needs the Delegate tool group and level collaborator or higher. Worker tokens count toward the session."],
    ["dream-status-title", "Dream status"], ["dream-sessions-title", "Dream sessions"],
    ["dream-sessions-empty", "No dream sessions yet."], ["dream-session-back", "← All sessions"],
    ["agent-mcp-note", "MCP servers act on each user's own account. Connect accounts in Settings > Connections."],
    ["connections-title", "Connections (MCP)"],
    ["connections-note", "Connect your own account for each service your agents can use. Every user connects separately."],
    ["connections-browser-note", "Sign-in opens in a browser on the computer running RECALL."],
    ["claude-login-title", "Claude subscription"], ["claude-login-step-note", "Open the link, sign in to Claude, then paste the code it shows."],
    ["claude-login-link", "Open Claude sign-in"], ["claude-login-send", "Send code"], ["claude-login-cancel", "Cancel"],
    ["chatgpt-login-title", "ChatGPT subscription"], ["chatgpt-login-step-note", "Open the link, sign in to ChatGPT and enter this code:"],
    ["chatgpt-login-link", "Open ChatGPT sign-in"], ["chatgpt-login-cancel", "Cancel"], ["chatgpt-login-signout", "Sign out"],
    ["chatgpt-login-privacy", "ChatGPT Plus/Pro may train on your chats unless Settings > Data controls > Improve the model for everyone is off; RECALL cannot enforce this."],
  ]) $(id).textContent = tr(text);
  $("settings-nav").setAttribute("aria-label", tr("Settings sections"));
  renderAgentsEmpty();
  renderAgentAvatarField();
  refreshRows();
  $("dream-model").placeholder = tr("Your chat model");
  for (const option of $("dream-repeat-unit").options) option.textContent = tr(option.value);
  $("dream-repeat-unit").setAttribute("aria-label", tr("Unit"));
  for (const option of $("dream-activity-unit").options) option.textContent = tr(option.value);
  $("dream-weekdays").setAttribute("aria-label", tr("Days of the week"));
  renderDreamWeekdays();
  $("chat-view").dataset.dropLabel = tr("Drop files to attach them");
  $("dream-delegate-model").placeholder = tr("The dream's model");
  $("agent-model").placeholder = tr("Your default model");
  $("agent-delegation-model").placeholder = tr("The model of the chat");
  // the tab list can fold to icons: the tooltip carries the name then
  for (const name of [...AGENT_PANELS, ...DREAM_PANELS]) $(`agent-tab-${name}`).title = $(`agent-tab-${name}-text`).textContent;
  for (const [id, text] of [
    ["settings-open", "Settings"], ["pane-close", "Return to side list"], ["settings-close", "Close"], ["tasks-open", "Automations"], ["tasks-close", "Close"], ["assoc-close", "Close"],
    ["notify-menu", "Notifications"], ["dashboard-refresh", "Refresh"], ["dashboard-nav", "Dashboard sections"], ["logout", "Log out"], ["jump-latest", "Jump to latest"], ["composer-options", "Chat options"], ["claude-usage-toggle", "Subscription usage"], ["approval-mode-menu", "Approval mode"], ["claude-usage-body", "Subscription usage"], ["theme-toggle", "Switch theme"], ["header-resizer", "Resize the header"],
  ]) {
    $(id).title = tr(text);
    $(id).setAttribute("aria-label", tr(text));
  }
  for (const [id, text] of [
    ["notify-browser-label", "Browser notifications"], ["notify-sound-label", "Sound"], ["notify-sound-test", "Test sound"],
    ["notify-browser-note", "This browser has no notifications."], ["notify-menu-title", "Notifications"],
    ["notify-browser-hint", "A pop-up when you are away from this page."],
    ["notify-sound-hint", "A soft tone when a reply ends or an approval is needed."],
    ["notify-sound-test-hint", NOTIFY_TEST_TIP],
  ]) $(id).textContent = tr(text);
  $("notify-sound-test").title = tr(NOTIFY_TEST_TIP);
  $("notify-sound-test").setAttribute("aria-label", tr("Test sound"));
  renderNotifyBell();
  const kindLabels = { every: "Every N minutes", cron: "On a cron schedule", at: "Once, at a date and time", process_end: "When a background process ends" };
  for (const [id, label] of [["automations-sort", "Sort by"], ["automations-filter-agent", "Filter by agent"], ["automations-filter-kind", "Filter by type"], ["automations-filter-state", "Filter by state"]]) {
    $(id).title = tr(label);
    $(id).setAttribute("aria-label", tr(label));
  }
  $("automations-nomatch").textContent = tr("No automation matches the filters.");
  if ($("tasks-dialog").open) renderAutomationPanel();
  for (const option of $("automation-kind").options) option.textContent = tr(kindLabels[option.value]);
  $("automation-title").placeholder = tr("Short name (optional)");
  $("automation-instruction").placeholder = tr("What the agent must do when it fires. It will not have this screen: be specific.");
  translateModelDialog();
  $("new-disposable-chat").title = tr("New disposable chat");
  $("new-disposable-chat").setAttribute("aria-label", tr("New disposable chat"));
  renderUsageProfiles();
  if (!$("agent-editor").hidden) refreshTaskComplexityPreview();
  if (!$("settings-section-models").hidden && $("settings-dialog").open) renderProfileSettings();
  renderShowHiddenButton();
  syncNavToggles();
}

function tokenPrice(value) {
  return value == null ? "unavailable" : `from ${tokenPriceFormat.format(value)}`;
}

// A background poll gives up after this long: a hung request would otherwise hold its one-at-a-time flag, and stop the polling, for good.
const POLL_TIMEOUT_MS = 15000;

async function api(path, options = {}) {
  const session = state.session;
  const { onResponse, timing, ...init } = options;  // timing(name, res): optional probe of the response stages (see createSwitchTimer)
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", "Accept-Language": state.preferences?.language ?? "en" },
    ...init,
  });
  onResponse?.(res);
  if (timing) timing("response", res);
  if (res.status === 401) {
    const error = tr("not logged in");
    if (session === state.session) showLogin();
    throw new Error(error);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw httpError(body, res.status);
  }
  if (res.status === 204) return null;
  const body = await res.json();
  if (timing) timing("json", res);
  return body;
}

function formatApiError(detail) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => {
      if (typeof item === "string") return item;
      const location = Array.isArray(item.loc) ? item.loc.join(".") : "";
      return location ? `${location}: ${item.msg || JSON.stringify(item)}` : (item.msg || JSON.stringify(item));
    }).join("; ");
  }
  return detail ? JSON.stringify(detail) : "";
}

// ---- errors: stable codes -> explanation and action (DOM-free helpers, unit-tested)

function normalizeError(source) {
  if (source == null) return { message: "", code: null };
  if (typeof source === "string") return { message: source, code: null };
  return { message: String(source.message ?? ""), code: typeof source.code === "string" ? source.code : null };
}

function httpError(body, status) {
  const error = new Error(formatApiError(body?.detail) || tr("HTTP {status}", { status }));
  error.code = typeof body?.code === "string" ? body.code : null;
  error.status = status;
  return error;
}

// Title, hint and optional action for an error `code`; null when the code is unknown (the plain message is shown).
// Actions: create-agent, choose-model, new-chat, open-settings, open-providers; `command` is shown as text, never run.
function errorInfo(code) {
  const chooseModel = { action: "choose-model", label: tr("Choose another model") };
  switch (code) {
    case "no_agents":
      return { title: tr("You have no agents yet"), hint: tr("An agent is the assistant you chat with. Create one to start chatting."),
        action: "create-agent", label: tr("Create an agent") };
    case "missing_api_key":
      return { title: tr("This model's provider has no API key"),
        hint: tr("Set the key on the computer running RECALL and restart it, or use another model."), ...chooseModel };
    case "provider_unreachable":
      return { title: tr("The model's provider is not reachable"),
        hint: tr("Check that its server is running, or use another model."), ...chooseModel };
    case "claude_not_installed":
      return { title: tr("Claude Code is not installed"),
        hint: tr("Install Claude Code on the computer running RECALL, or use another model."), ...chooseModel };
    case "claude_no_own_login":  // no button: only the administrator can set this up
      return { title: tr("No Claude login of your own"),
        hint: tr("Ask the administrator to set up your own Claude login folder, or use another model."), ...chooseModel };
    case "claude_not_logged_in":
      return { title: tr("Claude Code is not logged in"),
        hint: tr("Sign in again in Settings, Providers, then send your message again."),
        action: "open-providers", label: tr("Open Settings") };
    case "claude_too_old":
      return { title: tr("Claude Code is too old for this model"),
        hint: tr("Update Claude Code on the computer running RECALL, or use another model."), ...chooseModel };
    case "chatgpt_not_signed_in":
      return { title: tr("ChatGPT is not signed in"), hint: tr("Sign in again in Settings, Providers, then send your message again."),
        action: "open-providers", label: tr("Open Settings") };
    case "chatgpt_access_denied":
      return { title: tr("ChatGPT refused this account"),
        hint: tr("Check that your plan includes this model, or sign in again in Settings, Providers."),
        action: "open-providers", label: tr("Open Settings") };
    case "chatgpt_quota":
      return { title: tr("The ChatGPT usage limit is reached"), hint: tr("Wait for the limit to reset, or choose another model."), ...chooseModel };
    case "chatgpt_unreachable":
      return { title: tr("ChatGPT is not reachable"), hint: tr("Wait a moment and try again, or choose another model."), ...chooseModel };
    case "provider_temporary_failure":
      return { title: tr("The model provider could not complete the request"), ...chooseModel };
    case "provider_unavailable":
      return { title: tr("The model's provider is not available"),
        hint: tr("Check the provider's status in the model picker, or use another model."), ...chooseModel };
    case "model_unavailable":
      return { title: tr("That model is not available"), hint: tr("Pick a different model for this chat."), ...chooseModel };
    case "rate_limited":
      return { title: tr("The provider is busy"), hint: tr("Wait a moment and try again, or choose another model."), ...chooseModel };
    case "agent_busy":
      return { title: tr("The agent is still replying"), hint: tr("Wait for its current replies to finish, then try again.") };
    case "unknown_chat":
      return { title: tr("This chat no longer exists"), hint: tr("Open another chat or start a new one."),
        action: "new-chat", label: tr("Start a new chat") };
    case "mcp_not_connected":
      return { title: tr("A connection is missing"), hint: tr("Connect the service in Settings, then try again."),
        action: "open-settings", label: tr("Open Settings") };
    default:
      return null;
  }
}

const chatsUrl = (suffix = "") => `/api/agents/${state.agentId}/chats${suffix}`;


// ---- notifications: pure helpers (the page shows them itself through the browser; no Web Push)
const NOTIFY_KINDS = ["reply", "approval", "automation"];
const NOTIFY_HEADS = { reply: "Reply ready", approval: "Approval needed", automation: "Automation finished" };

// Whether this browser has the Notification API at all (on some phones it does not).
function notifySupported(win) {
  return Boolean(win) && "Notification" in win;
}

// The bell is on only when the device chose it AND the browser still allows it (the permission can be revoked later).
function notifyBellOn(stored, permission, supported) {
  return Boolean(supported) && stored === "on" && permission === "granted";
}

// What a click on the bell does: ask for the permission (needs the click), explain a block, or switch on or off.
function notifyBellClick(permission, on) {
  if (permission === "default") return "request";
  if (permission === "denied") return "denied";
  return on ? "off" : "on";
}

// The one rule: show only for a known trigger, with the bell on and permission granted, while the page is out of sight or not focused.
function notifyShouldShow({ kind, bell, supported, permission, hidden, focused }) {
  if (!NOTIFY_KINDS.includes(kind) || !supported || !bell || permission !== "granted") return false;
  return Boolean(hidden) || !focused;
}

// Generic text plus the chat or automation title; never message content. One tag per chat (an approval replaces a reply).
function notifyContent(kind, title, trFn, agentId, id, agentName) {
  const tag = kind === "automation" ? `automation:${id}` : `chat:${agentId}:${id}`;
  const head = trFn(NOTIFY_HEADS[kind]);
  return { title: agentName ? `${agentName} · ${head}` : head, body: String(title || ""), tag, data: { kind, agent_id: agentId || "", id: id || "" } };
}

// Compares the chat list with the last one seen: a reply that ended (unread appeared) or more approvals waiting.
// `seen` is null on the first look (nothing is announced then); returns the events and the map to keep.
function notifyChatChanges(seen, chats) {
  const next = {};
  const events = [];
  for (const chat of Array.isArray(chats) ? chats : []) {
    const key = `${chat.agent_id}/${chat.id}`;
    const now = { unread: Boolean(chat.unread) && !chat.hidden, approvals: Number(chat.pending_approvals) || 0 };
    next[key] = now;
    const before = seen?.[key];
    if (!before) continue;  // first look, or a chat that just entered the (windowed) list: not news
    const title = chat.title || "";
    if (now.approvals > before.approvals) events.push({ kind: "approval", agent_id: chat.agent_id, id: chat.id, title });
    else if (now.unread && !before.unread) events.push({ kind: "reply", agent_id: chat.agent_id, id: chat.id, title });
  }
  return { events, next };
}
// The two sounds, as plain parameter objects (a sine that glides from `from` to `to` Hz, a soft attack, then an exponential
// decay over `ms`). `away`: the event is for a chat you are not looking at. `here`: the chat that finished is the open one in
// view, so it is shorter and quieter. To use recorded files instead, add a `url` here and play it in notifySoundPlay (the one
// place that makes the sound); notifySoundPlan below only decides which sound, if any.
const NOTIFY_SOUNDS = {
  away: { from: 220, to: 180, ms: 150, gain: 0.15, attackMs: 12 },
  here: { from: 200, to: 170, ms: 90, gain: 0.07, attackMs: 8 },
};

// Which sound an event gets: null (sound off or unknown trigger), "here" (its chat is open and in view) or "away".
// `here` is true when the event is for the open chat; a hidden or unfocused page is never "in view".
function notifySoundPlan({ kind, sound, here, hidden, focused }) {
  if (!sound || !NOTIFY_KINDS.includes(kind)) return null;
  return here && !hidden && focused ? "here" : "away";
}

// The chat list also sees a reply end, about a second after the stream did. When the stream already sounded it (the reply is
// for the open chat in a visible tab, focused or not: the same test as markReplySeen), the list must stay silent.
function notifySoundIsDuplicate({ kind, here, hidden, fromStream }) {
  return !fromStream && kind === "reply" && Boolean(here) && !hidden;
}

// The sound player: ONE AudioContext, kept only while it is needed. A running context holds the audio output open and can block
// the computer's sleep, so it is suspended `idleMs` after the last sound ends (and when the page is hidden, once no sound is
// playing) and resumed before the next one, which starts `leadMs` later so the resume does not clip it. Two sounds asked while
// it resumes play in order (`chain`). Everything outside (the clock, the constructor) is injected so it can be tested.
function notifyAudioPlayer({ getCtor, sounds, setTimer, clearTimer, idleMs = 30000, leadMs = 100, disabled = () => false }) {
  let ctx = null;
  let timer = null;
  let active = 0;
  let chain = Promise.resolve();
  const disarm = () => { if (timer !== null) { clearTimer(timer); timer = null; } };
  const suspend = () => {
    disarm();
    if (ctx && active === 0 && ctx.state === "running") ctx.suspend().catch(() => {});
  };
  const arm = (ms) => { disarm(); timer = setTimer(() => { timer = null; suspend(); }, ms); };
  async function playNow(name) {
    const params = sounds[name];
    if (!params || !ctx) return;
    const mine = ctx;
    disarm();
    if (mine.state !== "running") {
      try { await mine.resume(); } catch { /* no gesture yet: stays silent as before */ }
      if (mine !== ctx || mine.state !== "running") { if (mine === ctx) arm(idleMs); return; }
    }
    const t0 = mine.currentTime + leadMs / 1000;
    const end = t0 + params.ms / 1000;
    const osc = mine.createOscillator();
    const gain = mine.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(params.from, t0);
    osc.frequency.exponentialRampToValueAtTime(params.to, end);
    gain.gain.setValueAtTime(0.0001, t0);
    gain.gain.linearRampToValueAtTime(params.gain, t0 + params.attackMs / 1000);
    gain.gain.exponentialRampToValueAtTime(0.0001, end);
    osc.connect(gain).connect(mine.destination);
    active += 1;
    osc.onended = () => { osc.disconnect(); gain.disconnect(); active -= 1; if (mine === ctx) arm(idleMs); };
    osc.start(t0);
    osc.stop(end + 0.02);
    arm(idleMs + leadMs + params.ms);   // in case `onended` never comes
  }
  return {
    // From a user gesture (or the first click of a page that opens with the sound on): create or resume the context.
    unlock() {
      if (disabled()) return null;
      try {
        const Ctx = getCtor();
        if (!Ctx) return null;
        ctx ??= new Ctx();
        if (ctx.state === "suspended") ctx.resume().catch(() => {});
        if (active === 0) arm(idleMs);
      } catch { ctx = null; }
      return ctx;
    },
    play(name) {
      chain = chain.then(() => playNow(name)).catch(() => {});
      return chain;
    },
    suspend,
    // The sound switch is off: release the context for good.
    close() {
      disarm();
      const old = ctx;
      ctx = null;
      active = 0;
      if (old) old.close().catch(() => {});
    },
    get context() { return ctx; },
  };
}

// ---- end notifications: pure helpers

// ------------------------------------------------------------------ login

function showLogin() {
  globalThis.SplitView?.reset?.();
  userEvents?.stop();
  resetStreams();
  state.user = null;
  state.agentId = null;
  state.chatId = null;
  renderChatHeader(null);
  state.model = null;
  state.attachments = [];
  renderPendingAttachments();
  updateModelControls();
  renderMessages([]);
  setComposer(false);
  state.agentConfigs = [];
  state.agentForm = { originalId: null, busy: false };
  resetDream();
  showTab("chats");
  $("app").hidden = true;
  $("login").hidden = false;
}

function renderAgentOptions() {
  $("agent-select").replaceChildren(
    ...selectableAgents(state.user.agents, state.agentId).map((a) => {
      const option = document.createElement("option");
      option.value = a.id;
      option.textContent = a.name;
      return option;
    })
  );
  $("agent-select").value = state.agentId ?? "";
  renderAgentBanner();
}

// ---- profile pictures (avatarView and avatarFileProblem are DOM-free and unit-tested)
const AVATAR_MAX_BYTES = 5 * 1024 * 1024;
const AVATAR_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif"];

// What to draw for a user or an agent: the stored image (`?v=<version>` makes a new upload replace the cached one)
// or, without one, the first letter of the name. `free` = shown as it is, without the circle and border.
function avatarView(avatar, name) {
  const letter = [...(name ?? "")][0]?.toUpperCase() ?? "?";
  if (!avatar || typeof avatar.url !== "string" || !avatar.url.startsWith("/api/")) return { src: null, free: false, letter };
  return { src: `${avatar.url}?v=${encodeURIComponent(avatar.version ?? "")}`, free: avatar.style === "free", letter };
}

// The big picture at the start of an assistant reply: null without an image, else what to draw.
function messageAvatar(avatar) {
  const view = avatarView(avatar, "");
  return view.src ? { src: view.src, free: view.free } : null;
}

// A message template (with values) when the file cannot be uploaded, else null; the server checks again.
function avatarFileProblem(file) {
  if (!AVATAR_TYPES.includes(file.type)) return { template: "Use a PNG, JPEG, WEBP or GIF image.", values: {} };
  if (file.size > AVATAR_MAX_BYTES) return { template: "The image is larger than {limit} MiB.", values: { limit: AVATAR_MAX_BYTES / (1024 * 1024) } };
  return null;
}

// The image is decorative (the name is already text); a failed load falls back to the letter.
function renderAvatar(element, avatar, name) {
  const view = avatarView(avatar, name);
  if (view.free && view.src) element.dataset.avatarStyle = "free"; else delete element.dataset.avatarStyle;
  if (!view.src) { element.replaceChildren(view.letter); return; }
  const image = document.createElement("img");
  image.alt = "";
  image.draggable = false;
  image.addEventListener("error", () => { delete element.dataset.avatarStyle; element.replaceChildren(view.letter); });
  image.src = view.src;
  element.replaceChildren(image);
}

function renderUserAvatar() {
  renderAvatar($("user-avatar"), state.user?.avatar, state.user?.name);
  renderUserAvatarField();
}

function renderUserAvatarField() {
  renderAvatar($("settings-avatar-preview"), state.user?.avatar, state.user?.name);
  $("settings-avatar-remove").hidden = !state.user?.avatar;
  $("settings-avatar-free").checked = state.preferences?.avatar_style === "free";
}

function renderAgentAvatarField() {
  const saved = Boolean(state.agentForm.originalId);
  const avatar = state.agentForm.avatar;
  // the checkbox previews the style before the agent is saved
  renderAvatar($("agent-avatar-preview"), avatar && { ...avatar, style: $("agent-avatar-free").checked ? "free" : "circle" }, $("agent-name").value.trim());
  $("agent-avatar-upload").disabled = !saved;
  $("agent-avatar-remove").hidden = !avatar;
  $("agent-avatar-hint").textContent = tr(saved ? "PNG, JPEG, WEBP or GIF, up to 5 MiB. Shown at 32 px." : "Save the agent first to add a profile picture.");
}

// Uploads (a File) or removes (null) a picture at once; returns whether it worked, the error shown in `errorElement`.
async function changeAvatar(path, file, errorElement) {
  errorElement.textContent = "";
  try {
    if (file) {
      const problem = avatarFileProblem(file);
      if (problem) throw new Error(tr(problem.template, problem.values));
      await api(path, {
        method: "PUT", body: file,
        headers: { "Content-Type": file.type, "Accept-Language": state.preferences?.language ?? "en" },
      });
    } else {
      await api(path, { method: "DELETE" });
    }
    return true;
  } catch (err) {
    errorElement.textContent = err.message;
    return false;
  }
}

// A tool call that changed the user's agents (an agent renamed itself, another was created...): its result says it was
// applied. Read-only agent tools and failed or denied changes change nothing.
const AGENT_CHANGE_TOOLS = new Set(["agent_create", "agent_update", "agent_rename", "agent_delete", "agent_set_level", "agent_set_tool_groups"]);
function agentsChangedBy(action) {
  if (!action || action.error || !AGENT_CHANGE_TOOLS.has(action.name)) return false;
  try {
    return JSON.parse(action.result)?.status === "applied";
  } catch {
    return false;
  }
}

// The names, pictures and lists of agents everywhere in the page, without a reload: the selectors, the header, the input
// placeholder, the Settings list (an open editor form is left as it is) and the chat list, which carries agent names.
async function refreshAgentsAfterTool() {
  const session = state.session;
  try {
    const me = await api("/api/me");
    if (session !== state.session || !state.user) return;
    state.user.agents = me.agents;
    renderAgentOptions();
    renderAgentsEmpty();
    renderAgentBanner();
    await loadAgentConfigs();
    if (session === state.session) await refreshChats();
  } catch {
    // the next page load shows it; a failed refresh must not break the reply being drawn
  }
}

// After an upload, a removal or a style change: the pictures come back with /api/me.
async function refreshAvatars(session) {
  const me = await api("/api/me");
  if (session !== state.session || !state.user) return;
  state.user.agents = me.agents;
  state.user.avatar = me.avatar ?? null;
  for (const config of state.agentConfigs) config.avatar = me.agents.find((a) => a.id === config.id)?.avatar ?? null;
  state.agentForm.avatar = state.agentConfigs.find((a) => a.id === state.agentForm.originalId)?.avatar ?? null;
  renderAgentBanner();
  renderUserAvatar();
  renderAgentAvatarField();
}

function pickAvatar(fileInput, path, errorElement) {
  const file = fileInput.files[0];
  fileInput.value = "";  // the same file can be chosen again later
  if (!file) return;
  const session = state.session;
  const target = path();
  if (!target) return;
  changeAvatar(target, file, errorElement).then(async (done) => {
    if (done && session === state.session) { await refreshAvatars(session); errorElement.textContent = ""; }
    return done;
  }).catch((err) => { errorElement.textContent = err.message; });
}

function removeAvatar(path, errorElement) {
  const session = state.session;
  const target = path();
  if (!target) return;
  changeAvatar(target, null, errorElement).then(async (done) => {
    if (done && session === state.session) await refreshAvatars(session);
  }).catch((err) => { errorElement.textContent = err.message; });
}

const agentAvatarPath = () => (state.agentForm.originalId ? `/api/agents/${encodeURIComponent(state.agentForm.originalId)}/avatar` : null);
$("agent-avatar-upload").addEventListener("click", () => $("agent-avatar-file").click());
$("agent-avatar-file").addEventListener("change", () => pickAvatar($("agent-avatar-file"), agentAvatarPath, $("agent-avatar-error")));
$("agent-avatar-remove").addEventListener("click", () => removeAvatar(agentAvatarPath, $("agent-avatar-error")));
$("agent-avatar-free").addEventListener("change", renderAgentAvatarField);
$("settings-avatar-upload").addEventListener("click", () => $("settings-avatar-file").click());
$("settings-avatar-file").addEventListener("change", () => pickAvatar($("settings-avatar-file"), () => "/api/me/avatar", $("settings-avatar-error")));
$("settings-avatar-remove").addEventListener("click", () => removeAvatar(() => "/api/me/avatar", $("settings-avatar-error")));
// the user's picture style is a preference that applies at once, like the Appearance options
$("settings-avatar-free").addEventListener("change", async () => {
  const session = state.session;
  const style = $("settings-avatar-free").checked ? "free" : "circle";
  $("settings-avatar-error").textContent = "";
  try {
    const preferences = await api("/api/preferences", { method: "PATCH", body: JSON.stringify({ avatar_style: style }) });
    if (session !== state.session) return;
    if (state.preferences) state.preferences.avatar_style = preferences.avatar_style;
    await refreshAvatars(session);
  } catch (err) {
    if (session === state.session) {
      $("settings-avatar-error").textContent = err.message;
      renderUserAvatarField();
    }
  }
});
// ---- end profile pictures

function currentAgentAvatar() {
  return state.user?.agents.find((a) => a.id === state.agentId)?.avatar ?? null;
}

function currentAgentName() {
  return state.user?.agents.find((a) => a.id === state.agentId)?.name ?? "";
}

// Who wrote an assistant reply: the chat's agent, or another agent the user @mentioned (`author_agent` on a stored turn,
// the `speaker` event live). Its current name and picture come from the agent list; the stored name is the fallback.
function replyAuthor(authorId, storedName, agents, currentId) {
  const id = authorId || currentId;
  const agent = (agents ?? []).find((a) => a.id === id);
  return { id, name: agent?.name ?? storedName ?? id ?? "", avatar: agent?.avatar ?? null };
}

// Who wrote a user bubble in a shared agent's chat: a stored turn's author, or (a live message of this page) the
// logged-in person. Own agents show no author.
function userAuthor(shared, user, message = null) {
  if (message) return message.author ? { name: message.author_name || message.author } : null;
  return shared && user?.name ? { name: user.name } : null;
}

// What the open chat needs after a poll of its summary: "reload" when another member or device added turns or
// a reply started (the reload attaches to a running reply), else "none". `previous` is the last summary seen
// ({turns, active}) and `busyHere` says this page sends or follows a reply itself (it already shows everything).
function liveSyncAction(previous, current, busyHere) {
  if (!previous || !current || busyHere) return "none";
  if (current.turns !== previous.turns) return "reload";
  return current.active && !previous.active ? "reload" : "none";
}

// The agent a message @mentions (same rule as the server: `@<id>` at the start, then a space or the end), when it is
// another existing agent of the user; else null. Lets the reply bubble show the right author before the first event.
function mentionedAgent(text, agents, currentId) {
  const match = /^\s*@([a-z0-9][a-z0-9_-]{0,63})(?=\s|$)/i.exec(String(text ?? ""));
  const id = match?.[1].toLowerCase();
  if (!id || id === currentId) return null;
  return (agents ?? []).some((a) => a.id === id) ? id : null;
}

// The active agent is the header's headline; the select is stretched invisibly over it as the switcher.
function renderAgentBanner() {
  const name = currentAgentName();
  $("agent-title").textContent = name || "—";
  renderAvatar($("agent-avatar"), state.user?.agents.find((a) => a.id === state.agentId)?.avatar, name);
  const prompt = state.busy
    ? queueLabel("Queue a message…")
    : name ? `Message ${name}...` : "Write a message...";
  $("input").setAttribute("aria-label", prompt);   // the visible prompt is the overlay #input-hint (a placeholder cannot be ellipsised)
  $("input-hint-text").textContent = prompt;
  measureInputHint();
}

// ---- input prompt overlay: one line, an ellipsis, and a slow back-and-forth marquee when the text is wider than the box
// Pure: how many pixels the text overflows the box by (0 when it fits, or when motion is not wanted).
function hintShift(textWidth, boxWidth, reducedMotion) {
  if (reducedMotion || !(textWidth > 0) || !(boxWidth > 0)) return 0;
  const over = Math.ceil(textWidth - boxWidth);
  return over > 1 ? over : 0;
}
// Pure: seconds for one full loop (a pause at each end plus the travel at about 25 px/s).
function hintDuration(shift) {
  return Math.max(8, Math.round(6 + shift / 25));
}
function measureInputHint() {
  const hint = document.getElementById("input-hint"), text = document.getElementById("input-hint-text");
  if (!hint || !text) return;
  hint.classList.remove("scrolling");
  const reduced = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const shift = hintShift(text.scrollWidth, hint.clientWidth - 12, reduced);   // 12 = the horizontal padding of the hint
  if (!shift) return;
  hint.style.setProperty("--hint-shift", `${shift}px`);
  hint.style.setProperty("--hint-duration", `${hintDuration(shift)}s`);
  hint.classList.add("scrolling");
}
if (typeof ResizeObserver !== "undefined" && typeof document !== "undefined" && document.getElementById("input-hint")) {
  new ResizeObserver(measureInputHint).observe(document.getElementById("input-hint"));
  document.fonts?.ready.then(measureInputHint);
}
// ---- end input prompt overlay

// ---- last open chat: #chat/<agent id>/<chat id> in the address bar, plus a per-user fallback in localStorage
const LAST_CHAT_PREFIX = "lastChat:";
const CHAT_ROUTE = /^#chat\/([^/]+)\/([^/]+)$/;
function chatHash(agentId, chatId) {
  return `chat/${encodeURIComponent(agentId)}/${encodeURIComponent(chatId)}`;
}
function parseChatHash(hash) {
  const match = CHAT_ROUTE.exec(hash ?? "");
  if (!match) return null;
  try {
    return { agentId: decodeURIComponent(match[1]), chatId: decodeURIComponent(match[2]) };
  } catch { return null; }
}
function readLastChat(storage, userId) {
  try {
    const value = JSON.parse(storage.getItem(LAST_CHAT_PREFIX + userId));
    return value && typeof value.agentId === "string" && typeof value.chatId === "string"
      ? { agentId: value.agentId, chatId: value.chatId } : null;
  } catch { return null; }
}
function writeLastChat(storage, userId, agentId, chatId) {
  if (typeof IS_PANE !== "undefined" && IS_PANE) return;   // the last chat is the one of the page that owns the layout
  try { storage.setItem(LAST_CHAT_PREFIX + userId, JSON.stringify({ agentId, chatId })); } catch { /* private mode: the address bar still holds it */ }
}
function clearLastChat(storage, userId) {
  if (typeof IS_PANE !== "undefined" && IS_PANE) return;
  try { storage.removeItem(LAST_CHAT_PREFIX + userId); } catch { /* nothing stored */ }
}
// ---- end last open chat

// The preferences request of the page load starts together with /api/me instead of after it. Only the first showApp
// (the one /api/me confirms) may take it, and only while no login or logout ran since it started: otherwise the
// preferences are read again, as for any later login.
let bootPreferences = null;
function takeBootPreferences() {
  const boot = bootPreferences;
  bootPreferences = null;
  return boot && boot.session === state.session ? boot.request : null;
}

async function showApp(user) {
  // read before showTab("chats") below drops the hash of the agents page
  let route = pendingRoute || location.hash;
  pendingRoute = "";
  const preloaded = takeBootPreferences();   // before resetStreams moves the session on
  resetStreams();
  state.user = user;
  const session = state.session;
  $("login").hidden = true;
  $("app").hidden = false;
  $("user-name").textContent = user.name;
  renderUserAvatar();
  renderThemeToggle();
  renderAgentOptions();
  state.showHiddenChats = readShowHidden(localStorage, "showHiddenChats", false);
  state.showHiddenAgents = readShowHidden(localStorage, "showHiddenAgents", true);
  renderShowHiddenButton();
  showTab("chats");
  try {
    if (IS_PANE) {
      // a pane knows its chat from the address: it needs neither the default agent nor the sidebar list, and it must not
      // write the agent preference (the page that owns the layout does)
      let target = parseChatHash(route);
      await refreshPreferences({ models: false, preloaded });
      if (session !== state.session) return;
      if (route === SplitView.PANE_SHELL_HASH) {
        // a blank shell warmed during a drag: everything above is loaded; the owner binds the chat once it exists. The agent
        // preference is only read (never written), and an owner that never binds removes the frame.
        target = await SplitView.waitBind();
        if (session !== state.session) return;
        route = `#${chatHash(target.agentId, target.chatId)}`;
      }
      const agent = target && state.user.agents.some((a) => a.id === target.agentId) ? target.agentId : state.preferences.agent_id;
      await selectAgent(agent, { list: false });
      const opened = session === state.session && state.agentId && await restoreChat(route);
      if (session !== state.session) return;
      if (!opened) {
        // the chat of this pane is gone: the pane never starts a chat of its own, the owner closes it
        SplitView.toParent({ action: "close" });
        return;
      }
      requestModelProfiles();
      return;
    }
    await refreshPreferences({ preloaded });
    if (session !== state.session) return;
    await selectAgent(state.preferences.agent_id, { list: false });
    // The chat request goes out first. What the owner is not waiting for (the sidebar list, whose failure is left to the
    // next poll, the subscription usage and the model profiles) starts right after it, never before and never awaited.
    const restoring = session === state.session && state.agentId ? restoreChat(route) : null;
    if (session === state.session) {
      refreshChats().catch(() => {});
      refreshSubscriptionUsage();
      requestModelProfiles();
    }
    if (restoring && !(await restoring)) {
      // no chat to reopen: a new chat opens with the default agent, not the last selected one
      const agentId = defaultAgentId(state.preferences, state.user.agents);
      if (agentId && agentId !== state.agentId) {
        await savePreferences({ agent_id: agentId });
        if (session !== state.session) return;
        await selectAgent(agentId, { list: false });
      }
      if (session === state.session) await newChat();
    }
    // a deep link (for example from a dream notification) opens its agent page after login
    if (!IS_PANE && session === state.session && route) await routeFromHash(route);
    if (!IS_PANE && session === state.session) SplitView.restore();
  } catch (err) {
    if (session === state.session) addMessage("assistant").error(err);
  }
}

$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("login-error").textContent = "";
  try {
    const user = await api("/api/login", {
      method: "POST",
      body: JSON.stringify({
        user_id: $("login-user").value,
        password: $("login-password").value,
      }),
    });
    $("login-password").value = "";
    showApp(user);
  } catch (err) {
    $("login-error").textContent = err.message;
  }
});

$("logout").addEventListener("click", async () => {
  if (!(await confirmLeaveAgentEdits())) return;
  await api("/api/logout", { method: "POST" });
  state.chatLimit = CHAT_LIST_LIMIT;
  await clearShellCaches();
  if (state.user) clearLastChat(localStorage, state.user.id);
  showLogin();
});

// ---- installable app: the service worker (served at /sw.js) keeps only the page shell, never data
const UPDATE_CHECK_INTERVAL_MS = 5 * 60 * 1000;
// whether the page may ask the browser for a newer worker again (at most once per interval)
function updateCheckDue(now, last, interval = UPDATE_CHECK_INTERVAL_MS) {
  return last == null || now - last >= interval;
}
// The in-page "new version" banner: a new worker that finished installing while an older one controls the page is
// waiting for the user. Reload asks it to take over (SKIP_WAITING) and reloads once it does; no system notification.
function showUpdateBanner(worker) {
  const banner = $("update-banner");
  if (!banner || !banner.hidden) return;
  $("update-banner-text").textContent = tr("A new version of RECALL is available.");
  $("update-reload").textContent = tr("Reload");
  $("update-dismiss").setAttribute("aria-label", tr("Dismiss"));
  $("update-dismiss").title = tr("Dismiss");
  banner.hidden = false;
  $("update-reload").onclick = () => {
    $("update-reload").disabled = true;
    navigator.serviceWorker.addEventListener("controllerchange", () => location.reload(), { once: true });
    worker.postMessage({ type: "SKIP_WAITING" });
  };
  $("update-dismiss").onclick = () => { banner.hidden = true; };
}
// The stamp this page was loaded with: the ?v= of its own script URL (src/web/assets.py). Read while the script runs.
function pageStamp() {
  try {
    return new URL(document.currentScript.src).searchParams.get("v") || null;
  } catch (err) {
    return null;
  }
}
// The VERSION a worker was built with (it answers GET_VERSION over a MessageChannel), or null when it does not answer.
function workerVersion(worker, timeoutMs = 1500) {
  return new Promise((resolve) => {
    const channel = new MessageChannel();
    const timer = setTimeout(() => resolve(null), timeoutMs);
    channel.port1.onmessage = (event) => {
      clearTimeout(timer);
      resolve((event.data && event.data.version) || null);
    };
    try {
      worker.postMessage({ type: "GET_VERSION" }, [channel.port2]);
    } catch (err) {
      clearTimeout(timer);
      resolve(null);
    }
  });
}
// A waiting worker of the version this page already runs (a deploy whose old worker still controls another tab): the
// page is current, so it takes over silently, without a banner and without reloading.
async function offerUpdate(worker, stamp) {
  if (!worker || !navigator.serviceWorker.controller) return;
  const version = await workerVersion(worker);
  if (version && stamp && version === stamp) worker.postMessage({ type: "SKIP_WAITING" });
  else showUpdateBanner(worker);
}
function watchForUpdates(registration, stamp) {
  const offer = (worker) => { offerUpdate(worker, stamp); };
  offer(registration.waiting);
  registration.addEventListener("updatefound", () => {
    const worker = registration.installing;
    worker?.addEventListener("statechange", () => { if (worker.state === "installed") offer(worker); });
  });
  // a worker of this page's version took control: nothing newer is pending any more
  navigator.serviceWorker.addEventListener("controllerchange", async () => {
    const controller = navigator.serviceWorker.controller;
    if (controller && stamp && (await workerVersion(controller)) === stamp) $("update-banner").hidden = true;
  });
  let last = Date.now();
  const check = () => {
    if (document.visibilityState === "hidden" || !updateCheckDue(Date.now(), last)) return;
    last = Date.now();
    registration.update().catch(() => {});   // offline or server down: try again at the next focus
  };
  document.addEventListener("visibilitychange", check);
  window.addEventListener("focus", check);
}
function registerServiceWorker() {
  if (!("serviceWorker" in navigator) || IS_PANE) return;   // the page that owns the pane registers it
  const stamp = pageStamp();
  navigator.serviceWorker.register("/sw.js", { scope: "/" }).then((registration) => watchForUpdates(registration, stamp))
    .catch((err) => console.warn("service worker not registered", err));
}
// Logging out also empties the worker's caches, so nothing stays on a shared device.
async function clearShellCaches() {
  if (typeof caches === "undefined") return;
  try {
    await Promise.all((await caches.keys()).map((name) => caches.delete(name)));
  } catch (err) {
    console.warn("could not clear the app cache", err);
  }
}
registerServiceWorker();
// ---- end installable app

// ------------------------------------------------------------------ navigation drawer (narrow screens)

// Wide screens collapse the sidebar (remembered per browser); narrow screens open the drawer.
const PANEL_KEY = "panelCollapsed";
function readPanelCollapsed(storage) {
  try { return storage.getItem(PANEL_KEY) === "1"; } catch { return false; }
}
function writePanelCollapsed(storage, collapsed) {
  try { storage.setItem(PANEL_KEY, collapsed ? "1" : "0"); } catch { /* private mode: keep it for this page only */ }
}
const narrowScreen = window.matchMedia("(max-width: 800px)");
function syncNavToggles() {
  if (IS_PANE) return;   // a pane's button is labelled by the page that owns the layout
  const collapsed = document.documentElement.classList.contains("panel-collapsed");
  const open = document.body.classList.contains("nav-open");
  const label = narrowScreen.matches ? tr("Menu") : tr(collapsed ? "Show panel" : "Hide panel");
  for (const button of document.querySelectorAll(".nav-toggle")) {
    button.title = label;
    button.setAttribute("aria-label", label);
    button.setAttribute("aria-expanded", String(narrowScreen.matches ? open : !collapsed));
  }
}
function setPanel(collapsed) {
  document.documentElement.classList.toggle("panel-collapsed", collapsed);
  writePanelCollapsed(localStorage, collapsed);
  syncNavToggles();
}
function setNav(open) {
  document.body.classList.toggle("nav-open", open);
  syncNavToggles();
}
for (const button of document.querySelectorAll(".nav-toggle")) {
  button.addEventListener("click", () => {
    if (IS_PANE) return;   // splitview.js sends this click to the owner
    if (narrowScreen.matches) setNav(!document.body.classList.contains("nav-open"));
    else setPanel(!document.documentElement.classList.contains("panel-collapsed"));
  });
}
narrowScreen.addEventListener("change", () => { setNav(false); });
syncNavToggles();
$("nav-scrim").addEventListener("click", () => setNav(false));
document.addEventListener("keydown", (e) => { if (e.key === "Escape") setNav(false); });
// choosing a chat or agent, or starting a new one, closes the drawer
// the "load more" bar of the chat list keeps the panel open
$("sidebar").addEventListener("click", (e) => { if (e.target.closest("#chat-list li, #agent-list button, #dashboard-nav button, #new-chat, #new-disposable-chat") && !e.target.closest(".chat-limit-bar")) setNav(false); });

// ------------------------------------------------------------------ agents & chats

function chatKey(agentId, chatId) {
  return `${agentId}/${chatId}`;
}

function isGenerating(agentId, chatId) {
  for (const request of state.requests) {
    if (request.agentId === agentId && request.chatId === chatId) return true;
  }
  return false;
}

async function selectAgent(agentId, { list = true } = {}) {
  if (state.modelBusy) return;
  state.agentId = agentId;
  state.chatId = null;
  renderChatHeader(null);
  state.model = null;
  updateModelControls();
  renderAgentOptions();  // a hidden agent opened from its editor is offered while it is the open one
  renderMessages([]);
  setComposer(false);
  if (!agentId && state.user && !state.user.agents.length) renderNoAgents();
  globalThis.FilePanel?.sync?.();  // the explorer follows the agent
  if (list) await refreshChats();
}

// Switching agent opens a fresh chat with it. If that cannot finish (a busy flag appeared, the new chat failed), go
// back to the agent and chat that were open instead of leaving the selector and the page disagreeing.
async function switchAgent(agentId) {
  const session = state.session;
  const token = ++state.agentSwitch;
  const previous = { agentId: state.agentId, chatId: state.chatId };
  const current = () => session === state.session && token === state.agentSwitch;
  let error = null;
  let opened = false;
  try {
    await savePreferences({ agent_id: agentId });
    if (!current()) return;
    await selectAgent(agentId);
    if (!current()) return;
    opened = await newChat();
  } catch (err) {
    error = err;
  }
  if (!current() || opened) return;
  try {
    if (state.agentId !== previous.agentId) {
      await savePreferences({ agent_id: previous.agentId });
      if (!current()) return;
      await selectAgent(previous.agentId);
    } else if (agentId !== previous.agentId) {
      await savePreferences({ agent_id: previous.agentId });
    }
    if (!current()) return;
    $("agent-select").value = state.agentId ?? "";
    if (previous.chatId && state.agentId === previous.agentId && !state.chatId) await openChat(previous.chatId);
  } catch (err) {
    error ??= err;
  }
  if (current()) {
    $("agent-select").value = state.agentId ?? "";
    if (error) addMessage("assistant").error(error);
  }
}

$("agent-select").addEventListener("change", (e) => {
  if (state.modelBusy || state.settingsBusy) {
    $("agent-select").value = state.agentId ?? "";
    return;
  }
  return switchAgent(e.target.value);
});

// Opening a chat from another agent makes that agent the active one, as the agent selector does.
async function openChatFromList(chat) {
  if (state.modelBusy || state.settingsBusy) return;
  const session = state.session;
  if (chat.agent_id !== state.agentId) {
    await savePreferences({ agent_id: chat.agent_id });
    if (session !== state.session) return;
    await selectAgent(chat.agent_id);
  }
  await openChat(chat.id);
}

// Reopen the chat from the link or, failing that, the last one this user had open; false means start a new chat.
async function restoreChat(route) {
  const session = state.session;
  const target = parseChatHash(route) ?? readLastChat(localStorage, state.user.id);
  if (!target || !state.user.agents.some((a) => a.id === target.agentId)) return false;
  try {
    if (target.agentId !== state.agentId) {
      await savePreferences({ agent_id: target.agentId });
      if (session !== state.session) return true;
      await selectAgent(target.agentId, { list: false });
    }
    await openChat(target.chatId);
    if (session !== state.session) return true;
    if (state.chatId === target.chatId && state.agentId === target.agentId) return true;
  } catch (err) {
    if (session !== state.session) return true;
  }
  // the chat or agent is gone: forget it and fall back to a new chat
  clearLastChat(localStorage, state.user.id);
  return false;
}

// Keep the address bar and storage pointing at the open chat; a chat without turns is only linked, never stored.
function rememberChat(agentId, chatId, hasTurns) {
  setDreamHash(chatHash(agentId, chatId));
  globalThis.SplitView?.paneChat?.(agentId, chatId);
  if (hasTurns && state.user) writeLastChat(localStorage, state.user.id, agentId, chatId);
}

// ------------------------------------------------------------------ agents tab

function showTab(tab) {
  if (tab === "dashboard" && !isAdministrator(state.user)) tab = "chats";
  const agents = tab === "agents";
  const dashboard = tab === "dashboard";
  state.tab = tab;
  paintNavAttention();
  renderShowHiddenButton();
  $("tab-dashboard").hidden = !isAdministrator(state.user);
  $("tab-chats").setAttribute("aria-pressed", String(!agents && !dashboard));
  $("tab-agents").setAttribute("aria-pressed", String(agents));
  $("tab-dashboard").setAttribute("aria-pressed", String(dashboard));
  $("chat-view").hidden = agents || dashboard;
  $("agents-view").hidden = !agents;
  $("chat-list").hidden = agents || dashboard;
  $("dashboard-nav").hidden = !dashboard;
  $("new-chat-row").hidden = agents || dashboard;
  $("agent-list").hidden = !agents;
  $("agent-new").hidden = !agents;
  $("show-hidden").hidden = dashboard;
  globalThis.SplitView?.sync?.();
  if (dashboard) { stopDreamPoll(); dashboardView().show(); return Promise.resolve(); }
  dashboardView().hide();
  if (agents) { refreshInvitations(); return loadAgentConfigs(); }
  stopDreamPoll();
  setDreamHash(state.agentId && state.chatId ? chatHash(state.agentId, state.chatId) : null);
  return Promise.resolve();
}

let dashboardInstance = null;
function dashboardView() {
  dashboardInstance ??= globalThis.Dashboard.mount({
    $, tr,
    sanitizeSvg: (svg) => DOMPurify.sanitize(svg, { USE_PROFILES: { svg: true, svgFilters: true } }),
    // conditional GET of every section: a 304 means the copy kept by dashboard.js is current; `signal` aborts a refresh that is no longer wanted
    conditional: async (url, etag, signal) => {
      const session = state.session;
      const res = await fetch(url, { signal, headers: { "Accept-Language": state.preferences?.language ?? "en", ...(etag ? { "If-None-Match": etag } : {}) } });
      if (res.status === 304) return { status: 304, etag };
      if (res.status === 401) { if (session === state.session) showLogin(); throw new Error(tr("not logged in")); }
      if (!res.ok) throw httpError(await res.json().catch(() => ({})), res.status);
      return { status: res.status, etag: res.headers.get("ETag"), body: await res.json() };
    },
    theme: effectiveTheme,
    users: (signal) => api("/api/admin/users", { signal }),
  });
  return dashboardInstance;
}

async function loadAgentConfigs() {
  const session = state.session;
  try {
    const [agents, toolGroups, mcpServers, defaults, levels] = await Promise.all([
      api("/api/agents"), api("/api/tool-groups"), api("/api/mcp"),
      api("/api/agents/defaults").catch(() => null), // only the default hints depend on it
      api("/api/levels").catch(() => null), // without it the form simply has no level selector
    ]);
    if (session !== state.session) return;
    state.levels = levels;
    state.agentConfigs = agents;
    state.toolGroupCatalog = toolGroups;
    state.agentDefaults = defaults;
    state.mcpServers = mcpServers;
    state.mcpTools.clear();
    renderAgentList();
    refreshRows();
  } catch (err) {
    if (session === state.session) $("agent-error").textContent = err.message;
  }
}

function agentListItem(agent) {
  const item = document.createElement("li");
  const button = document.createElement("button");
  button.type = "button";
  button.className = agent.id === state.agentForm.originalId ? "active" : "";
  const avatar = document.createElement("span");
  avatar.className = agent.avatar ? "agent-list-avatar" : "agent-list-avatar agent-list-initial";   // the initial only shows in a narrow panel
  avatar.setAttribute("aria-hidden", "true");
  renderAvatar(avatar, agent.avatar, agent.name);
  const text = document.createElement("span");
  text.className = "agent-text";
  const name = document.createElement("span");
  name.className = "title";
  name.textContent = agent.name;
  if (agent.hidden) name.prepend(hiddenIcon(), " ");
  if (agent.shared) name.append(" ", sharedTag());
  if (agent.level) name.append(" ", levelBadge(agent.level));
  text.append(name);
  button.append(avatar, text);
  if (agent.description) {
    const description = document.createElement("span");
    description.className = "agent-description";
    description.textContent = agent.description;
    button.title = agent.description;
    text.append(description);
  }
  if (agent.broken) {
    const warning = document.createElement("span");
    warning.className = "agent-description";
    warning.textContent = `⚠ ${tr("Invalid configuration")}`;
    button.title = agent.error || "";
    text.append(warning);
    button.disabled = true;
  } else {
    button.addEventListener("click", () => openAgent(agent.id));
  }
  item.append(button);
  return item;
}

function sharedTag() {
  const tag = document.createElement("span");
  tag.className = "shared-tag";
  tag.textContent = tr("shared");
  tag.title = tr("Shared agent");
  return tag;
}

function automationTag() {
  const tag = document.createElement("span");
  tag.className = "shared-tag";
  tag.textContent = tr("automation");
  tag.title = tr("Report of an automation run");
  return tag;
}

function hiddenIcon() {
  const icon = document.createElement("span");
  icon.className = "hidden-icon";
  icon.innerHTML = ICONS.eyeOff;
  icon.title = tr("Hidden agent");
  return icon;
}

// The sections of the list (agents, shared, hidden): each heading is a button that folds its group, remembered per browser.
const AGENT_GROUPS_KEY = "collapsedAgentGroups";
function readCollapsedGroups(storage) {
  try { const v = JSON.parse(storage.getItem(AGENT_GROUPS_KEY) ?? "[]"); return Array.isArray(v) ? v.filter((x) => typeof x === "string") : []; } catch { return []; }
}
function writeCollapsedGroups(storage, groups) {
  try { storage.setItem(AGENT_GROUPS_KEY, JSON.stringify(groups)); } catch { /* private mode: keep it for this page only */ }
}
function renderAgentList() {
  const { shown, shared, hidden } = splitHiddenAgents(state.agentConfigs);
  const collapsed = new Set(state.collapsedAgentGroups ??= readCollapsedGroups(localStorage));
  const section = (key, text, items, emptyText) => {
    const open = !collapsed.has(key);
    const li = document.createElement("li");
    li.className = `agent-section agent-section-${key}`;
    li.setAttribute("role", "presentation");
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "agent-section-toggle";
    toggle.setAttribute("aria-expanded", String(open));
    const chevron = document.createElement("span");
    chevron.className = "agent-section-chevron";
    chevron.setAttribute("aria-hidden", "true");
    chevron.innerHTML = '<svg class="icon" viewBox="0 0 24 24" focusable="false"><path d="m6 9 6 6 6-6"/></svg>';
    const label = document.createElement("span");
    label.className = "agent-section-label";
    label.textContent = tr(text);
    const count = document.createElement("span");
    count.className = "agent-section-count";
    count.textContent = String(items.length);
    toggle.append(chevron, label, count);
    toggle.addEventListener("click", () => {
      if (open) collapsed.add(key); else collapsed.delete(key);
      state.collapsedAgentGroups = [...collapsed];
      writeCollapsedGroups(localStorage, state.collapsedAgentGroups);
      renderAgentList();
    });
    li.append(toggle);
    if (!open) return [li];
    if (items.length) return [li, ...items.map(agentListItem)];
    if (!emptyText) return [li];
    const empty = document.createElement("li");
    empty.className = "agent-section-empty";
    empty.textContent = tr(emptyText);
    return [li, empty];
  };
  $("agent-list").replaceChildren(
    ...section("agents", "Agents", shown),
    ...(shared.length ? section("shared", "Shared agents", shared) : []),
    ...(state.showHiddenAgents ? section("hidden", "Hidden agents", hidden, "No hidden agents. Hide an agent in its editor to list it here.") : []),
  );
}

// false when the person kept editing (unsaved Soul, memory or Dream edits) or the agent cannot be opened
async function openAgent(agentId) {
  if (state.agentForm.busy) return false;
  const agent = state.agentConfigs.find((item) => item.id === agentId);
  if (!agent) return false;
  const session = state.session;
  if (!(await confirmLeaveAgentEdits()) || session !== state.session || state.agentForm.busy) return false;
  state.agentForm.originalId = agent.id;
  resetDream(agent.id);
  $("agent-error").textContent = "";
  $("agent-share-error").textContent = "";
  $("agent-status").textContent = "";
  fillAgentForm(agent);
  $("agent-delete").hidden = false;
  setAgentFormOpen(true);
  setDreamHash(agentHash());
  return true;
}

async function openNewAgent() {
  if (state.agentForm.busy) return;
  const session = state.session;
  if (!(await confirmLeaveAgentEdits()) || session !== state.session || state.agentForm.busy) return;
  state.agentForm.originalId = null;
  resetDream();
  $("agent-error").textContent = "";
  $("agent-share-error").textContent = "";
  $("agent-status").textContent = "";
  fillAgentForm({
    name: "", id: "", description: "",
    chat_config: {
      stream: true, has_memory: true, reasoning: true, reasoning_effort: "medium", reasoning_tokens: null,
      keep_reasoning_in_memory: true, tools: true, associative_memory: "llm",
      associative_execution: "parallel", recall_knowledge: true,
    },
  });
  $("agent-delete").hidden = true;
  setAgentFormOpen(true);
  setDreamHash("agents");
}

function setAgentFormOpen(open) {
  $("agent-editor").hidden = !open;
  $("agents-empty").hidden = open;
  renderAgentList();
}

function syncAgentHiddenIcon() {
  const icon = $("agent-form-hidden");
  icon.innerHTML = $("agent-hidden").checked ? ICONS.eyeOff : "";
  icon.hidden = !$("agent-hidden").checked;
  icon.title = tr("Hidden agent");
}
$("agent-hidden").addEventListener("change", syncAgentHiddenIcon);

// A new, normal chat with the agent of the editor (hidden or not), shown in the chat view.
$("agent-open-chat").addEventListener("click", async () => {
  const agentId = state.agentForm.originalId;
  if (!agentId || state.agentForm.busy || state.modelBusy || state.settingsBusy) return;
  if (!(await confirmLeaveAgentEdits())) return;
  await showTab("chats");
  await switchAgent(agentId);
  // in a split view the new chat takes the focused pane (the single-chat view is hidden behind the panes)
  if (state.agentId === agentId && state.chatId) SplitView.showInFocusedPane?.(agentId, state.chatId);
});

let taskComplexityPreviewRequest = 0;
async function refreshTaskComplexityPreview() {
  const request = ++taskComplexityPreviewRequest;
  const session = state.session;
  const checkbox = $("agent-use-task-complexity");
  const preview = $("agent-task-complexity-models");
  preview.hidden = !checkbox.checked;
  preview.textContent = "";
  if (preview.hidden) return;
  preview.textContent = tr("Loading effective task models…");
  const id = state.agentForm.originalId;
  const current = () => request === taskComplexityPreviewRequest && session === state.session && checkbox.checked;
  try {
    const models = await api(`/api/task-complexity-models${id ? `?agent_id=${encodeURIComponent(id)}` : ""}`, { cache: "no-store" });
    if (!current()) return;
    preview.textContent = ["low", "medium", "high"].map((tier) => `${profileRoleName(`worker_${tier}`)}: ${models[tier]}`).join(" · ");
  } catch {
    if (current()) preview.textContent = tr("Effective task models are unavailable.");
  }
}

$("agent-use-task-complexity").addEventListener("change", refreshTaskComplexityPreview);

function fillAgentForm(agent) {
  const config = agent.chat_config;
  $("agent-form-title").textContent = tr(state.agentForm.originalId ? "Edit agent" : "New agent");
  state.agentForm.levelTouched = false;
  state.agentForm.initialLevel = state.agentForm.originalId ? agent.level ?? null : null;
  $("agent-name").value = agent.name;
  $("agent-description").value = agent.description ?? "";
  $("agent-avatar-free").checked = agent.avatar_style === "free";
  $("agent-hidden").checked = Boolean(agent.hidden);
  const sharedNote = sharedAgentNote(agent, tr, state.user?.id);
  $("agent-shared-note").textContent = sharedNote;
  $("agent-shared-note").hidden = !sharedNote;
  renderShareList();
  syncAgentHiddenIcon();
  $("agent-open-chat").hidden = !state.agentForm.originalId;  // a new agent has no chat until it is saved
  $("agent-avatar-error").textContent = "";
  state.agentForm.avatar = agent.avatar ?? null;
  renderAgentAvatarField();
  // only a new agent's form has the personality field: it becomes SOUL.md right after the agent is created;
  // a saved agent's SOUL.md is edited in its own tab, with history
  if (!state.agentForm.originalId) $("agent-prompt").value = "";
  $("agent-prompt-field").hidden = Boolean(state.agentForm.originalId);
  for (const name of DREAM_PANELS) $(`agent-tab-${name}`).hidden = !state.agentForm.originalId;
  $("agent-model").value = config.model ?? "";
  $("agent-use-task-complexity").checked = config.use_task_complexity === true;
  refreshTaskComplexityPreview();
  $("agent-stream").checked = config.stream;
  $("agent-memory").checked = config.has_memory;
  $("agent-reasoning").checked = config.reasoning;
  $("agent-keep-reasoning").checked = config.keep_reasoning_in_memory;
  $("agent-recall-knowledge").checked = config.recall_knowledge !== false;
  $("agent-tools").checked = config.tools;
  const selected = new Set(config.tool_groups
    ?? state.toolGroupCatalog.filter((group) => group.default !== false).map((group) => group.id));
  $("agent-tool-groups").replaceChildren(
    ...state.toolGroupCatalog.map((group) => {
      const label = document.createElement("label");
      label.className = "model-filter";
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.name = "agent-tool-group";
      checkbox.value = group.id;
      checkbox.checked = selected.has(group.id);
      const description = translatedText(group.description);
      checkbox.title = description;
      label.title = description;
      const text = document.createElement("span");
      text.textContent = translatedText(group.name);
      const badge = Object.assign(document.createElement("span"), { className: "level-badge", hidden: true });
      badge.dataset.group = group.id;
      label.append(checkbox, text, badge);
      if (group.id === "terminal") checkbox.addEventListener("change", updateTerminalBlock);
      if (group.id === "delegate") checkbox.addEventListener("change", updateDelegationBlock);
      return label;
    }),
  );
  renderTerminalBlock(agent);
  renderDelegationBlock(agent);
  setNumberValue($("agent-memory-soul"), agent.memory_limits?.soul_chars ?? null);
  setNumberValue($("agent-memory-memory"), agent.memory_limits?.memory_chars ?? null);
  setNumberValue($("agent-memory-user"), agent.memory_limits?.user_chars ?? null);
  $("agent-tool-groups").append(Object.assign(document.createElement("p"), {
    className: "model-note", textContent: tr("The folder groups need at least one folder, set in the Folders tab."),
  }));
  $("agent-associative").value = config.associative_memory;
  $("agent-associative-execution").value = config.associative_execution;
  $("agent-associative-execution").disabled = config.associative_memory === "off";
  $("agent-effort").value = config.reasoning_effort ?? "";
  $("agent-tokens-enabled").checked = config.reasoning_tokens != null;
  $("agent-reasoning-tokens").disabled = config.reasoning_tokens == null;
  setNumberValue($("agent-reasoning-tokens"), config.reasoning_tokens);
  setNumberValue($("agent-max-hops"), config.max_tool_hops);
  const compactionConfig = config.compaction ?? {};
  $("agent-compaction-enabled").checked = compactionConfig.enabled ?? true;
  $("agent-compaction-mode").value = compactionConfig.mode ?? "percent";
  setNumberValue($("agent-compaction-trigger"), compactionConfig.trigger ?? null);
  setNumberValue($("agent-compaction-keep"), compactionConfig.keep_recent ?? null);
  $("agent-compaction-model").value = compactionConfig.model ?? "";
  syncCompactionUnits();
  renderAgentMcp(config.mcp ?? {});
  renderFolders(agent.folders ?? []);
  resetIndexStatus();
  initAgentLevel();
  showAgentPanel("basic");
  refreshRows($("agent-form"));
}

// ---- permission level (agent form): the selector, the level the choices need, badges
function levelBadge(name, extraClass = "") {
  const badge = Object.assign(document.createElement("span"), {
    className: `level-badge ${extraClass}`.trim(), textContent: levelTitle(state.levels, name),
  });
  const description = levelDescriptionText(state.levels, name, translatedText);
  if (description) badge.title = description;
  return badge;
}

// The form's choices as the level rule sees them.
function agentLevelChoices() {
  const mine = state.user?.terminal_backends ?? [];
  return {
    toolGroups: [...document.querySelectorAll('input[name="agent-tool-group"]:checked')].map((input) => input.value),
    mcp: Object.keys(agentMcpBody()).length > 0,
    backends: readTerminalBackendFields().filter((field) => field.allowed).map((field) => ({
      name: field.name, min_level: mine.find((backend) => backend.name === field.name)?.min_level,
    })),
    delegationTargets: delegationGroupChecked() && $("agent-delegation-enabled").checked
      && readDelegationTargetFields().some((target) => target.allowed),
  };
}

function toolGroupName(id) {
  const group = state.toolGroupCatalog.find((item) => item.id === id);
  return group ? translatedText(group.name) : id;
}

// Builds the selector for the open agent: its level (or, for a new agent, the one its choices need) is selected.
function initAgentLevel() {
  const catalog = state.levels;
  $("agent-level-section").hidden = !catalog;
  if (!catalog) return;
  const max = state.user?.max_level ?? catalog.levels[catalog.levels.length - 1].name;
  $("agent-level").replaceChildren(...levelOptions(catalog, max).map((option) => Object.assign(
    document.createElement("option"), { value: option.value, textContent: option.label, disabled: option.disabled },
  )));
  if (!state.agentForm.initialLevel) state.agentForm.initialLevel = requiredLevelFor(catalog, agentLevelChoices()).level;
  $("agent-level").value = state.agentForm.initialLevel;
  updateLevelUi();
}

// Follows the form: the level the choices need, the message, the header badge and the badges of the tool groups.
function updateLevelUi() {
  const catalog = state.levels;
  if (!catalog || $("agent-level-section").hidden) return;
  const select = $("agent-level");
  const max = state.user?.max_level ?? catalog.levels[catalog.levels.length - 1].name;
  const choices = agentLevelChoices();
  const required = requiredLevelFor(catalog, choices);
  if (!state.agentForm.levelTouched) {
    // an agent the user did not set a level on follows what its choices need (never past their maximum)
    const target = Math.max(levelNumber(catalog, state.agentForm.initialLevel), Math.min(required.number, levelNumber(catalog, max)));
    select.value = catalog.levels[target].name;
  }
  const advice = levelAdvice(catalog, select.value, choices, max);
  $("agent-level-description").replaceChildren(...levelDescriptionItems(catalog, select.value, translatedText).map((item) => {
    const line = Object.assign(document.createElement("li"), { textContent: item.text });
    if (item.detail) line.title = item.detail;
    return line;
  }));
  $("agent-level-info").title = [
    tr("The level is a ceiling over what the agent may use: tools, MCP, terminal and delegation. Choose the lowest level that does the job. Only an administrator changes your maximum level."),
    tr("Required by the current choices: {level} ({service})", {
      level: levelTitle(catalog, advice.required.level), service: levelReasonText(advice.required.reason, toolGroupName),
    }),
  ].join("\n\n");
  $("agent-level-message").textContent = levelMessage(catalog, advice, select.value, max, toolGroupName);
  $("agent-level").classList.toggle("warning", advice.problem !== null);
  const badge = $("agent-form-level");
  badge.hidden = !state.agentForm.originalId;
  badge.textContent = levelTitle(catalog, state.agentForm.initialLevel ?? select.value);
  const badges = toolGroupBadges(catalog, select.value, max);
  for (const node of document.querySelectorAll("#agent-tool-groups .level-badge")) {
    const entry = badges[node.dataset.group];
    node.hidden = !entry;
    if (!entry) continue;
    const needed = levelTitle(catalog, entry.level);
    node.textContent = needed;
    node.classList.toggle("over-max", entry.overMax);
    node.title = entry.overMax
      ? tr("Needs the level {needed}, above your maximum level {max}. Ask an administrator to raise your maximum.", { needed, max: levelTitle(catalog, max) })
      : tr("Needs the level {needed} or higher; this agent is {level}. Raise the level to use it.", { needed, level: levelTitle(catalog, select.value) });
  }
}

// ---- approval rule editor (Terminal block): the agent's own hand-written rules, one editable row each
const RULE_VERDICTS = ["allow", "ask", "deny"];
const RULE_TOOLS = [["any", "Any action"], ["terminal", "Terminal commands"], ["file_read", "Read files"], ["file_write", "Write files"]];
const RULE_KINDS = [["", "Any kind"], ["sandbox", "sandbox"], ["machine", "machine"], ["local", "local"]];
const RULE_DANGEROUS = [["", "Dangerous or not"], ["yes", "Only dangerous actions"], ["no", "Only actions that are not dangerous"]];

function buildRuleRow(rule) {
  const fields = approvalRuleFields(rule);
  const item = document.createElement("li");
  item.className = "agent-rule";
  item.dataset.base = JSON.stringify(rule ?? {});
  const control = (tag, name, label, value) => {
    const element = document.createElement(tag);
    element.className = `rule-${name}`;
    element.setAttribute("aria-label", label);
    if (tag === "input") Object.assign(element, { value, placeholder: label, autocomplete: "off", maxLength: 1024 });
    return element;
  };
  const select = (name, label, options, value) => {
    const element = control("select", name, label);
    for (const [optionValue, text] of options) element.append(Object.assign(document.createElement("option"), { value: optionValue, textContent: text }));
    element.value = value;
    return element;
  };
  const field = (caption, element) => {
    const label = document.createElement("label");
    label.append(Object.assign(document.createElement("span"), { className: "model-note", textContent: caption }), element);
    return label;
  };
  const verdict = select("verdict", tr("Verdict"), RULE_VERDICTS.map((v) => [v, tr(v === "allow" ? "Allow" : v === "ask" ? "Ask" : "Deny")]), fields.verdict);
  const tool = select("tool", tr("Applies to"), RULE_TOOLS.map(([v, text]) => [v, tr(text)]), fields.tool);
  const command = control("input", "command", tr("Prefix or pattern, e.g. git *"), fields.command);
  const path = control("input", "path", tr("Pattern, e.g. /etc/*"), fields.path);
  const backend = control("input", "backend", tr("Name or pattern"), fields.backend);
  backend.setAttribute("list", "agent-rules-backends");
  const kind = select("kind", tr("Kind of backend"), RULE_KINDS.map(([v, text]) => [v, v ? text : tr(text)]), fields.backendKind);
  const dangerous = select("dangerous", tr("Danger"), RULE_DANGEROUS.map(([v, text]) => [v, tr(text)]), fields.dangerous);
  const exact = Object.assign(document.createElement("input"), { type: "checkbox", className: "rule-exact", checked: fields.exact });
  const exactLabel = document.createElement("label");
  exactLabel.className = "model-filter";
  exactLabel.append(exact, Object.assign(document.createElement("span"), { textContent: tr("Exact match") }));
  exactLabel.title = tr("The command or path must equal the text: no word prefix, no pattern.");
  const remove = Object.assign(document.createElement("button"), { type: "button", textContent: tr("Remove") });
  remove.addEventListener("click", () => {
    item.remove();
    ruleEditorChanged();
  });
  item.append(
    field(tr("Verdict"), verdict), field(tr("Applies to"), tool), field(tr("Command"), command), field(tr("Path"), path),
    field(tr("Backend"), backend), field(tr("Kind of backend"), kind), field(tr("Danger"), dangerous), exactLabel, remove,
  );
  return item;
}

function readRuleRow(item) {
  const value = (name) => item.querySelector(`.rule-${name}`).value;
  return buildApprovalRule(JSON.parse(item.dataset.base), {
    verdict: value("verdict"), tool: value("tool"), command: value("command"), path: value("path"), backend: value("backend"),
    backendKind: value("kind"), dangerous: value("dangerous"), exact: item.querySelector(".rule-exact").checked,
  });
}

function readRuleRows() {
  return [...document.querySelectorAll("#agent-rules-list .agent-rule")].map(readRuleRow);
}

// The collapsed sections show how many rules they hold: "(7)".
function updateRuleCounts() {
  $("agent-rules-count").textContent = `(${$("agent-rules-list").children.length})`;
  $("agent-approval-rules-count").textContent = `(${state.agentForm.learned?.length ?? 0})`;
}

function ruleEditorChanged() {
  state.agentForm.rulesDirty = true;
  $("agent-rules-empty").hidden = $("agent-rules-list").children.length > 0;
  updateRuleCounts();
}

function renderRuleEditor(approvalRules) {
  state.agentForm.rulesDirty = false;
  const { manual, learned } = splitApprovalRules(approvalRules?.rules);
  state.agentForm.learned = learned;
  $("agent-rules-default").value = approvalRules?.default ?? "";
  $("agent-rules-list").replaceChildren(...manual.map(buildRuleRow));
  $("agent-rules-empty").hidden = manual.length > 0;
  $("agent-rules-error").textContent = "";
  $("agent-rules-section").open = false;
  updateRuleCounts();
  $("agent-rules-backends").replaceChildren(...(state.user?.terminal_backends ?? []).map((backend) => Object.assign(
    document.createElement("option"), { value: backend.name },
  )));
}

// The `approval_rules` part of the save body: only when the editor was touched (else the stored rules are kept).
function ruleEditorPayload() {
  if (!state.agentForm.rulesDirty || !terminalGroupChecked()) return {};
  return { approval_rules: approvalRulesBody($("agent-rules-default").value, readRuleRows(), state.agentForm.learned ?? []) };
}

$("agent-rules-add").addEventListener("click", () => {
  const row = buildRuleRow(null);
  $("agent-rules-list").append(row);
  $("agent-rules-section").open = true;
  ruleEditorChanged();
  row.querySelector(".rule-command").focus();
});
$("agent-rules").addEventListener("input", () => { state.agentForm.rulesDirty = true; });
$("agent-rules").addEventListener("change", () => { state.agentForm.rulesDirty = true; });

// Read-only: what applies to the saved agent from the three layers.
async function loadEffectiveRules() {
  const agentId = state.agentForm.originalId;
  const details = $("agent-rules-effective");
  details.hidden = !agentId;
  if (!agentId || !details.open) return;
  const body = $("agent-rules-effective-body");
  try {
    const data = await api(`/api/agents/${encodeURIComponent(agentId)}/approval-rules/effective`);
    if (agentId !== state.agentForm.originalId) return;
    const names = { installation: tr("Installation (settings.yaml)"), user: tr("You (all your agents)"), agent: tr("This agent") };
    const nodes = [];
    for (const layer of data.layers) {
      const heading = `${names[layer.name] ?? layer.name}${layer.default ? ` — ${tr("default")}: ${layer.default}` : ""}`;
      const list = document.createElement("ul");
      list.className = "approval-rules-list";
      list.append(...layer.rules.map((entry) => Object.assign(document.createElement("li"), {
        className: "approval-rule-text", textContent: approvalRuleText(entry.rule),
      })));
      nodes.push(Object.assign(document.createElement("strong"), { textContent: heading }));
      nodes.push(layer.rules.length ? list : Object.assign(document.createElement("p"), { className: "model-note", textContent: tr("No rules.") }));
    }
    nodes.push(Object.assign(document.createElement("p"), { className: "model-note", textContent: `${tr("When no rule matches")}: ${data.default}` }));
    body.replaceChildren(...nodes);
  } catch (err) {
    if (agentId === state.agentForm.originalId) body.replaceChildren(Object.assign(document.createElement("p"), { className: "error", textContent: err.message }));
  }
}
$("agent-rules-effective").addEventListener("toggle", loadEffectiveRules);

// any change in the form can change the level its choices need
$("agent-form").addEventListener("change", (event) => {
  if (event.target.id === "agent-level") state.agentForm.levelTouched = true;
  if (!event.target.closest("#agent-rules")) updateLevelUi();
});

// The Terminal block follows the `terminal` tool group: shown (and validated) only while the group is ticked.
function terminalGroupChecked() {
  return Boolean(document.querySelector('input[name="agent-tool-group"][value="terminal"]:checked'));
}

function updateTerminalBlock() {
  const enabled = terminalGroupChecked();
  $("agent-terminal").hidden = !enabled;
  $("agent-terminal-fields").disabled = !enabled;  // a disabled fieldset is not validated, so hidden fields never block saving
  $("agent-approvals").hidden = !enabled;
  $("agent-approvals-fields").disabled = !enabled;
}

// One readable line for a rule of the agent's approval list: "allow terminal: git status [box] (exact)".
function approvalRuleText(rule) {
  const target = rule?.command ?? rule?.path ?? "";
  const kind = rule?.tool && rule.tool !== "any" ? `${rule.tool}: ` : "";
  const where = rule?.backend ? ` [${rule.backend}]` : "";
  return `${rule?.verdict ?? ""} ${kind}${target}${where}${rule?.exact ? " (exact)" : ""}`.trim();
}

let approvalRulesRequest = 0;

function drawApprovalRules(entries) {
  const list = $("agent-approval-rules-list");
  const rules = entries.filter((entry) => entry.learned); // the others are in the rule editor
  state.agentForm.learnedEntries = rules;
  state.agentForm.learned = rules.map((entry) => entry.rule);
  list.replaceChildren(...rules.map((entry) => {
    const item = document.createElement("li");
    const text = Object.assign(document.createElement("span"), { className: "approval-rule-text", textContent: approvalRuleText(entry.rule) });
    const remove = Object.assign(document.createElement("button"), { type: "button", textContent: tr("Remove") });
    remove.addEventListener("click", () => changeApprovalRules("DELETE", `/${entry.index}`));
    item.append(text, remove);
    return item;
  }));
  $("agent-approval-rules-empty").hidden = rules.length > 0;
  $("agent-approval-rules-reset").hidden = rules.length === 0;
  updateRuleCounts();
}

// Loads (no method) or changes the saved agent's approval rules; the form never edits them as part of its own save.
async function changeApprovalRules(method, suffix = "") {
  const agentId = state.agentForm.originalId;
  const block = $("agent-approval-rules");
  block.hidden = !agentId;
  if (!agentId) return;
  const request = ++approvalRulesRequest;
  $("agent-approval-rules-error").textContent = "";
  try {
    const rules = await api(`/api/agents/${encodeURIComponent(agentId)}/approval-rules${suffix}`, method ? { method } : undefined);
    if (request === approvalRulesRequest && agentId === state.agentForm.originalId) drawApprovalRules(rules);
  } catch (err) {
    if (request === approvalRulesRequest) $("agent-approval-rules-error").textContent = err.message;
  }
}

// Removes the learned approvals only (highest position first, so the others keep theirs); the hand-written rules stay.
async function resetLearnedApprovals() {
  const agentId = state.agentForm.originalId;
  const indexes = (state.agentForm.learnedEntries ?? []).map((entry) => entry.index).sort((a, b) => b - a);
  if (!agentId || !indexes.length) return;
  $("agent-approval-rules-error").textContent = "";
  try {
    let rules = null;
    for (const index of indexes) rules = await api(`/api/agents/${encodeURIComponent(agentId)}/approval-rules/${index}`, { method: "DELETE" });
    if (agentId === state.agentForm.originalId) drawApprovalRules(rules);
  } catch (err) {
    $("agent-approval-rules-error").textContent = err.message;
    changeApprovalRules();
  }
}

$("agent-approval-rules-reset").addEventListener("click", async () => {
  const agentId = state.agentForm.originalId;
  const ok = await confirmDialog({
    title: tr("Reset learned approvals"), message: tr("Remove every learned approval of this agent?"),
    confirmLabel: tr("Remove approvals"), danger: true,
  });
  if (ok && agentId === state.agentForm.originalId) resetLearnedApprovals();
});

function renderTerminalBlock(agent) {
  const saved = agent.terminal ?? null;
  const rows = terminalBackendRows(state.user?.terminal_backends, saved);
  $("agent-terminal-no-backends").hidden = rows.length > 0;
  $("agent-terminal-backends").replaceChildren(...rows.map(buildTerminalBackendRow));
  setNumberValue($("agent-terminal-timeout"), saved?.timeout_seconds ?? agentDefault("terminal.timeout_seconds") ?? 60);
  $("agent-terminal-error").textContent = "";
  refreshTerminalDefault(saved?.default_backend);
  updateTerminalBlock();
  renderRuleEditor(agent.approval_rules);
  changeApprovalRules();
  loadEffectiveRules();
}

// The Delegation block follows the `delegate` tool group, like the Terminal block follows `terminal`.
function delegationGroupChecked() {
  return Boolean(document.querySelector('input[name="agent-tool-group"][value="delegate"]:checked'));
}

function updateDelegationBlock() {
  const enabled = delegationGroupChecked();
  $("agent-delegation").hidden = !enabled;
  $("agent-delegation-fields").disabled = !enabled;  // a disabled fieldset is not validated, so hidden fields never block saving
}

function renderDelegationBlock(agent) {
  const saved = agent.delegation ?? null;
  $("agent-delegation-enabled").checked = saved?.enabled ?? agentDefault("delegation.enabled") ?? true;
  renderDelegationGroups(saved?.allowed_groups ?? DELEGATION_DEFAULT_GROUPS);
  setNumberValue($("agent-delegation-parallel"), saved?.max_parallel ?? null);
  setNumberValue($("agent-delegation-timeout"), saved?.timeout_seconds ?? null);
  setNumberValue($("agent-delegation-tokens"), saved?.max_tokens ?? null);
  setNumberValue($("agent-delegation-text"), saved?.task_text_max_chars ?? null);
  $("agent-delegation-model").value = saved?.default_model ?? "";
  renderDelegationTargets(delegationTargetRows(state.agentConfigs, state.agentForm.originalId, saved));
  $("agent-delegation-error").textContent = "";
  updateDelegationBlock();
}

function renderDelegationGroups(selected) {
  const chosen = new Set(selected);
  const names = new Map(state.toolGroupCatalog.map((group) => [group.id, translatedText(group.name)]));
  $("agent-delegation-groups").replaceChildren(...DELEGATION_GRANTABLE_GROUPS.map((id) => {
    const label = document.createElement("label");
    label.className = "model-filter";
    const box = document.createElement("input");
    box.type = "checkbox";
    box.name = "agent-delegation-group";
    box.value = id;
    box.checked = chosen.has(id);
    const text = document.createElement("span");
    text.textContent = names.get(id) ?? id;
    label.append(box, text);
    return label;
  }));
}

function readDelegationGroups() {
  return [...document.querySelectorAll('input[name="agent-delegation-group"]:checked')].map((box) => box.value);
}

function renderDelegationTargets(rows) {
  $("agent-delegation-no-agents").hidden = rows.length > 0;
  $("agent-delegation-targets").replaceChildren(...rows.map((row) => {
    const box = document.createElement("div");
    box.className = "terminal-backend delegation-target";
    box.dataset.agent = row.id;
    const allow = document.createElement("input");
    allow.type = "checkbox";
    allow.className = "delegation-allow";
    allow.checked = row.allowed;
    const head = document.createElement("label");
    head.className = "model-filter";
    const name = document.createElement("span");
    name.textContent = row.missing ? tr("{name} (not defined)", { name: row.name }) : row.name;
    head.append(allow, name);
    const remember = document.createElement("input");
    remember.type = "checkbox";
    remember.className = "delegation-remember";
    remember.checked = row.remember;
    remember.disabled = !row.allowed;
    const memoryLabel = document.createElement("label");
    memoryLabel.className = "model-filter";
    const memoryText = document.createElement("span");
    memoryText.textContent = tr("Can write its own memory");
    memoryLabel.append(remember, memoryText);
    memoryLabel.hidden = !row.allowed;
    allow.addEventListener("change", () => {
      remember.disabled = !allow.checked;
      memoryLabel.hidden = !allow.checked;
      if (!allow.checked) remember.checked = false;
    });
    box.append(head, memoryLabel);
    return box;
  }));
}

// The form's target rows as plain data (also what buildDelegationConfig takes).
function readDelegationTargetFields() {
  return [...document.querySelectorAll("#agent-delegation-targets .delegation-target")].map((box) => ({
    id: box.dataset.agent,
    allowed: box.querySelector(".delegation-allow").checked,
    remember: box.querySelector(".delegation-remember").checked,
  }));
}

function buildTerminalBackendRow(row) {
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  };
  const box = make("div", "terminal-backend");
  box.dataset.name = row.name;
  const allow = document.createElement("input");
  allow.type = "checkbox";
  allow.className = "terminal-allow";
  allow.checked = row.allowed;
  const head = make("label", "model-filter");
  head.append(allow, make("span", null, `${tr("Allow")} ${row.label}`));
  box.append(head);
  if (row.description) box.append(make("p", "model-note", row.description));
  const info = (state.user?.terminal_backends ?? []).find((backend) => backend.name === row.name);
  if (info?.kind) {  // read only: the kind and the level come from the user's configuration (user.yaml)
    box.append(make("p", "model-note", tr("Kind: {kind}. Needs the level {level}.", { kind: info.kind, level: levelTitle(state.levels, info.min_level) })));
  }
  const details = make("div", "terminal-backend-details");
  const workdir = document.createElement("input");
  workdir.className = "terminal-workdir";
  workdir.maxLength = 1024;
  workdir.placeholder = "~";
  workdir.autocomplete = "off";
  workdir.value = row.workdir;
  const workdirLabel = make("label");
  workdirLabel.append(make("span", null, tr("Working directory")), workdir);
  details.append(workdirLabel);
  details.hidden = !row.allowed;
  box.append(details);
  allow.addEventListener("change", () => {
    details.hidden = !allow.checked;
    refreshTerminalDefault($("agent-terminal-default").value);
  });
  return box;
}

// The form's backend rows as plain data (also what buildTerminalConfig takes).
function readTerminalBackendFields() {
  return [...document.querySelectorAll("#agent-terminal-backends .terminal-backend")].map((box) => ({
    name: box.dataset.name,
    allowed: box.querySelector(".terminal-allow").checked,
    workdir: box.querySelector(".terminal-workdir").value,
  }));
}

function refreshTerminalDefault(preferred) {
  const names = readTerminalBackendFields().filter((field) => field.allowed).map((field) => field.name);
  const select = $("agent-terminal-default");
  select.replaceChildren(...names.map((name) => Object.assign(document.createElement("option"), { value: name, textContent: name })));
  select.value = terminalDefaultBackend(names, preferred);
  $("agent-terminal-default-label").parentElement.hidden = names.length < 2;
}


const AGENT_PANELS = ["basic", "tools", "mcp", "folders"];
// panels of a saved agent with their own saves, outside the agent form
const DREAM_PANELS = ["soul", "dream", "sessions"];

function agentPanel(name) {
  return $(name === "dream" ? "dream-form" : `agent-panel-${name}`);
}

// Catalog names and descriptions come from the server in English; show the translation when one exists.
function translatedText(text) {
  return state.preferences?.language === "es" && typeof state.translations?.[text] === "string" ? state.translations[text] : text;
}

function showAgentPanel(panel) {
  if (panel === "advanced") panel = "basic"; // the Advanced tab is now a disclosure inside Basic
  if (DREAM_PANELS.includes(panel) && !state.agentForm.originalId) panel = "basic";
  for (const name of [...AGENT_PANELS, ...DREAM_PANELS]) {
    $(`agent-tab-${name}`).setAttribute("aria-pressed", String(name === panel));
    agentPanel(name).hidden = name !== panel;
  }
  const formPanel = AGENT_PANELS.includes(panel);
  $("agent-form").hidden = !formPanel;
  // one footer for every panel: Save agent on the form panels, Discard and Save changes on Soul & memory and Dream
  const savebar = SAVEBAR_PANELS.includes(panel);
  $("agent-footer").hidden = !formPanel && !savebar;
  $("agent-save").hidden = !formPanel;
  document.querySelector("#agent-footer .settings-footer-aside").hidden = !formPanel;
  $("agent-savebar-save").hidden = !savebar;
  $("agent-savebar-discard").hidden = !savebar;
  updateSavebar();
  if (panel !== "sessions") stopDreamPoll();
  if (panel !== "folders") stopIndexPoll();
  if (state.agentForm.originalId) setDreamHash(agentHash(panel));
  if (panel === "folders") loadIndexStatus();
  if (formPanel) return Promise.resolve();
  if (panel === "sessions") {
    state.dream.sessionId = null;
    $("dream-session-detail").hidden = true;
    $("dream-sessions-view").hidden = false;
  }
  return loadDreamPanel(panel);
}

// One fieldset per catalog server; the server is enabled for the agent while its entry exists.
function renderAgentMcp(selections) {
  if (!state.mcpServers.length) {
    $("agent-mcp-list").replaceChildren(
      Object.assign(document.createElement("p"), { className: "model-note", textContent: tr("No MCP servers are configured.") }),
    );
    return;
  }
  $("agent-mcp-list").replaceChildren(...state.mcpServers.map((server) => {
    const selection = selections[server.id];
    const box = document.createElement("fieldset");
    box.className = "mcp-server";
    box.dataset.server = server.id;
    // keeps a saved tool list when the tools cannot be listed (for example, not connected)
    box.dataset.savedTools = JSON.stringify(selection?.tools ?? null);
    box.append(Object.assign(document.createElement("legend"), { textContent: server.name }));
    if (server.description) {
      box.append(Object.assign(document.createElement("p"), { className: "model-note", textContent: server.description }));
    }
    box.append(Object.assign(document.createElement("p"), {
      className: server.connected ? "mcp-status connected" : "mcp-status",
      textContent: tr(server.connected ? "Connected" : "Not connected"),
    }));
    const enabled = checkboxLabel("mcp-enabled", tr("Enable for this agent"), Boolean(selection));
    const options = document.createElement("div");
    options.className = "mcp-options";
    options.hidden = !selection;
    enabled.input.addEventListener("change", () => {
      options.hidden = !enabled.input.checked;
      if (enabled.input.checked) loadMcpTools(box, server);
    });
    const readOnly = checkboxLabel("mcp-read-only", tr("Read only"), selection?.read_only ?? false);
    readOnly.label.title = tr("Only tools the server marks as read-only are exposed.");
    const instructions = document.createElement("label");
    const textarea = Object.assign(document.createElement("textarea"), {
      className: "mcp-instructions", rows: 3, maxLength: 4000, value: selection?.instructions ?? "",
    });
    instructions.append(Object.assign(document.createElement("span"), { textContent: tr("Instructions for the agent") }), textarea);
    const tools = document.createElement("fieldset");
    tools.className = "mcp-tools";
    const all = checkboxLabel("mcp-all-tools", tr("All tools, including new ones"), selection?.tools == null);
    all.input.addEventListener("change", () => syncMcpToolInputs(box));
    tools.append(
      Object.assign(document.createElement("legend"), { textContent: tr("Tools") }),
      all.label,
      Object.assign(document.createElement("div"), { className: "mcp-tool-list" }),
      Object.assign(document.createElement("p"), { className: "model-note mcp-tools-status" }),
    );
    if (server.connected) {
      const refresh = mcpRefreshButton(server, tools.querySelector(".mcp-tools-status"), () => loadMcpTools(box, server));
      tools.insertBefore(refresh, tools.querySelector(".mcp-tool-list"));
    }
    options.append(readOnly.label, instructions, tools);
    box.append(enabled.label, options);
    if (selection) loadMcpTools(box, server);
    return box;
  }));
}

function checkboxLabel(className, text, checked) {
  const label = document.createElement("label");
  label.className = "model-filter";
  const input = Object.assign(document.createElement("input"), { type: "checkbox", className, checked });
  label.append(input, Object.assign(document.createElement("span"), { textContent: text }));
  return { label, input };
}

async function loadMcpTools(box, server) {
  const status = box.querySelector(".mcp-tools-status");
  if (!server.connected) {
    status.textContent = tr("Connect {server} in Settings > Connections to choose its tools.", { server: server.name });
    return;
  }
  const session = state.session;
  if (!state.mcpTools.has(server.id)) {
    status.textContent = tr("Loading tools…");
    try {
      state.mcpTools.set(server.id, await api(`/api/mcp/${server.id}/tools`));
    } catch (err) {
      if (session === state.session) status.textContent = err.message;
      return;
    }
  }
  if (session !== state.session || !box.isConnected) return;
  status.textContent = "";
  const saved = JSON.parse(box.dataset.savedTools);
  const chosen = new Set(saved ?? []);
  box.querySelector(".mcp-tool-list").replaceChildren(...state.mcpTools.get(server.id).map((tool) => {
    const text = tool.read_only ? tool.name : `${tool.name} (${tr("changes data")})`;
    const item = checkboxLabel("mcp-tool", text, saved == null || chosen.has(tool.name));
    item.input.value = tool.name;
    item.input.dataset.readOnly = String(tool.read_only);
    item.label.title = tool.description;
    return item.label;
  }));
  syncMcpToolInputs(box);
}

// "Refresh tools": the server's tool list is read when its connection opens, so this reconnects and lists it again.
// `status` shows the tool count or the error; `reload` redraws the list that uses the cache.
function mcpRefreshButton(server, status, reload) {
  const button = Object.assign(document.createElement("button"), {
    type: "button", className: "mcp-refresh", textContent: tr("Refresh tools"),
  });
  button.addEventListener("click", async () => {
    const session = state.session;
    button.disabled = true;
    status.className = "model-note mcp-tools-status";
    status.textContent = tr("Refreshing tools…");
    try {
      const result = await api(`/api/mcp/${server.id}/refresh`, { method: "POST" });
      if (session !== state.session) return;
      state.mcpTools.delete(server.id);
      await reload?.();
      status.textContent = tr("{count} tools available.", { count: result.tool_count });
    } catch (err) {
      if (session !== state.session) return;
      status.className = "error mcp-tools-status";
      status.textContent = err.message;
    } finally {
      button.disabled = false;
    }
  });
  return button;
}

function syncMcpToolInputs(box) {
  const all = box.querySelector(".mcp-all-tools").checked;
  for (const input of box.querySelectorAll(".mcp-tool")) {
    input.disabled = all;
    if (all) input.checked = true;
  }
}

function agentMcpBody() {
  const selections = {};
  for (const box of document.querySelectorAll("#agent-mcp-list .mcp-server")) {
    if (!box.querySelector(".mcp-enabled").checked) continue;
    const toolInputs = [...box.querySelectorAll(".mcp-tool")];
    let tools = null;
    if (!box.querySelector(".mcp-all-tools").checked) {
      tools = toolInputs.length
        ? toolInputs.filter((input) => input.checked).map((input) => input.value)
        : (JSON.parse(box.dataset.savedTools) ?? []);
    }
    selections[box.dataset.server] = {
      tools,
      read_only: box.querySelector(".mcp-read-only").checked,
      instructions: box.querySelector(".mcp-instructions").value.trim(),
    };
  }
  return selections;
}

// ---- user folders and the memory index

function renderFolders(folders) {
  $("agent-folder-list").replaceChildren(...folders.map(folderRow));
  syncFolderEmpty();
}

function syncFolderEmpty() {
  const list = $("agent-folder-list");
  if (!list.querySelector(".folder-row")) {
    list.replaceChildren(Object.assign(document.createElement("p"), { className: "model-note folder-empty", textContent: tr("No folders yet.") }));
  }
}

function folderRow(folder) {
  const row = document.createElement("fieldset");
  row.className = "folder-row";
  const field = (labelText, input, hint) => {
    const label = document.createElement("label");
    label.append(Object.assign(document.createElement("span"), { textContent: labelText }), input);
    if (hint) label.append(Object.assign(document.createElement("span"), { className: "model-note", textContent: hint }));
    return label;
  };
  const name = Object.assign(document.createElement("input"), {
    className: "folder-name", value: folder.name ?? "", required: true, maxLength: 32,
    pattern: "[a-z0-9_\\-]{1,32}", autocomplete: "off", spellcheck: false,
  });
  const path = Object.assign(document.createElement("input"), {
    className: "folder-path", value: folder.path ?? "", required: true, maxLength: 1024, autocomplete: "off", spellcheck: false,
  });
  const flags = document.createElement("div");
  flags.className = "folder-flags";
  const indexed = checkboxLabel("folder-indexed", tr("Indexed"), folder.indexed ?? true);
  const readOnly = checkboxLabel("folder-read-only", tr("Read-only"), folder.read_only ?? false);
  const remove = Object.assign(document.createElement("button"), { type: "button", className: "folder-remove", textContent: tr("Remove") });
  remove.addEventListener("click", () => { row.remove(); syncFolderEmpty(); });
  flags.append(indexed.label, readOnly.label, remove);
  row.append(
    field(tr("Folder name"), name, tr("Lowercase letters, digits, - or _ (up to 32); not mind_palace, conversations, agent or dream.")),
    field(tr("Folder path"), path),
    flags,
  );
  return row;
}

function agentFoldersBody() {
  return [...document.querySelectorAll("#agent-folder-list .folder-row")].map((row) => ({
    name: row.querySelector(".folder-name").value.trim(),
    path: row.querySelector(".folder-path").value.trim(),
    indexed: row.querySelector(".folder-indexed").checked,
    read_only: row.querySelector(".folder-read-only").checked,
  }));
}

$("agent-folder-add").addEventListener("click", () => {
  $("agent-folder-list").querySelector(".folder-empty")?.remove();
  const row = folderRow({ name: "", path: "", indexed: true, read_only: false });
  $("agent-folder-list").append(row);
  row.querySelector(".folder-name").focus();
});

let indexPoll = null;
let indexRequest = 0;

function stopIndexPoll() {
  clearTimeout(indexPoll);
  indexPoll = null;
}

function resetIndexStatus() {
  stopIndexPoll();
  indexRequest += 1;
  const saved = Boolean(state.agentForm.originalId);
  $("index-status-text").textContent = saved ? "" : tr("Index status is available once the agent is saved.");
  $("index-status-error").textContent = "";
  $("index-reindex").disabled = !saved;
  $("index-rebuild").disabled = !saved;
}

function indexStatusText(status) {
  const parts = [tr("{chunks} chunks from {files} files and {chats} chats. Sources: {sources}.", {
    chunks: status.chunks, files: status.files, chats: status.chats, sources: status.sources.join(", "),
  })];
  parts.push(status.last_reconcile ? tr("Last reconcile: {date}.", { date: formatDate(status.last_reconcile) }) : tr("Never reconciled yet."));
  if (status.folders_reconciled_at) parts.push(tr("Folders scanned: {date}.", { date: formatDate(status.folders_reconciled_at) }));
  if (status.rebuilding) parts.push(tr("Rebuilding…"));
  else if (status.busy) parts.push(tr("Indexing…"));
  return parts.join(" ");
}

async function loadIndexStatus() {
  const agentId = state.agentForm.originalId;
  if (!agentId) return;
  stopIndexPoll();
  const request = ++indexRequest;
  const session = state.session;
  try {
    const status = await api(`/api/agents/${encodeURIComponent(agentId)}/index`);
    if (request !== indexRequest || session !== state.session) return;
    showIndexStatus(status);
  } catch (err) {
    if (request === indexRequest && session === state.session) $("index-status-error").textContent = err.message;
  }
}

function showIndexStatus(status) {
  $("index-status-text").textContent = indexStatusText(status);
  $("index-status-error").textContent = status.error ? tr("Index error: {error}", { error: status.error }) : "";
  stopIndexPoll();
  if ((status.busy || status.rebuilding) && !$("agent-panel-folders").hidden) indexPoll = setTimeout(loadIndexStatus, 2000);
}

async function reindexAgent(full) {
  const agentId = state.agentForm.originalId;
  if (!agentId) return;
  if (full && !(await confirmDialog({
    title: tr("Rebuild index"), message: tr("Rebuild the whole index? Every note and chat is embedded again, which costs embedding requests."),
    confirmLabel: tr("Rebuild index"),
  }))) return;
  if (agentId !== state.agentForm.originalId) return;
  const request = ++indexRequest;
  const session = state.session;
  $("index-status-error").textContent = "";
  $("index-reindex").disabled = $("index-rebuild").disabled = true;
  try {
    const status = await api(`/api/agents/${encodeURIComponent(agentId)}/index/reindex`, {
      method: "POST", body: JSON.stringify({ full }),
    });
    if (request !== indexRequest || session !== state.session) return;
    showIndexStatus({ ...status, busy: true });
    $("agent-status").textContent = tr("Reindex queued.");
  } catch (err) {
    if (request === indexRequest && session === state.session) $("index-status-error").textContent = err.message;
  } finally {
    $("index-reindex").disabled = $("index-rebuild").disabled = !state.agentForm.originalId;
  }
}

$("index-reindex").addEventListener("click", () => reindexAgent(false));
$("index-rebuild").addEventListener("click", () => reindexAgent(true));

// The id is derived from the name once, when the agent is created; it never changes from the form.
function agentIdFromName(name) {
  const slug = name.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64);
  return slug || `agent-${Date.now().toString(36)}`;
}

// null when every field is empty, so the agent follows the application's limits
function memoryLimitsBody() {
  const limits = {
    soul_chars: numberValue("agent-memory-soul"), memory_chars: numberValue("agent-memory-memory"),
    user_chars: numberValue("agent-memory-user"),
  };
  return Object.values(limits).every((value) => value == null) ? null : limits;
}

function agentFormBody() {
  const optionalNumber = numberValue;
  const name = $("agent-name").value.trim();
  const saved = state.agentConfigs.find((agent) => agent.id === state.agentForm.originalId);
  return {
    id: state.agentForm.originalId ?? agentIdFromName(name),
    name,
    description: $("agent-description").value.trim(),
    avatar_style: $("agent-avatar-free").checked ? "free" : "circle",
    hidden: $("agent-hidden").checked,
    // edited in the Dream tab; sent back unchanged so saving the agent does not reset it
    ...(saved ? { dream: saved.dream } : {}),
    memory_limits: memoryLimitsBody(),
    folders: agentFoldersBody(),
    ...levelPayload($("agent-level").value, state.agentForm.initialLevel, state.agentForm.levelTouched),
    ...ruleEditorPayload(),
    terminal: buildTerminalConfig(saved?.terminal, terminalGroupChecked(), {
      backends: readTerminalBackendFields(), defaultBackend: $("agent-terminal-default").value,
      timeout: numberValue("agent-terminal-timeout"),
    }),
    // the saved block is sent back untouched while the group is off, and from the form while it is on
    delegation: buildDelegationConfig(saved?.delegation, delegationGroupChecked(), {
      enabled: $("agent-delegation-enabled").checked, allowedGroups: readDelegationGroups(),
      maxParallel: numberValue("agent-delegation-parallel"), timeout: numberValue("agent-delegation-timeout"),
      maxTokens: numberValue("agent-delegation-tokens"), taskTextMaxChars: numberValue("agent-delegation-text"),
      defaultModel: $("agent-delegation-model").value,
      targets: readDelegationTargetFields(),
    }),
    chat_config: {
      model: $("agent-model").value.trim() || null,  // null follows the user's default model
      use_task_complexity: $("agent-use-task-complexity").checked,
      stream: $("agent-stream").checked,
      has_memory: $("agent-memory").checked,
      reasoning: $("agent-reasoning").checked,
      reasoning_effort: $("agent-effort").value || null,
      reasoning_tokens: $("agent-tokens-enabled").checked ? optionalNumber("agent-reasoning-tokens") : null,
      keep_reasoning_in_memory: $("agent-keep-reasoning").checked,
      recall_knowledge: $("agent-recall-knowledge").checked,
      max_tool_hops: optionalNumber("agent-max-hops"),
      compaction: compactionBody(),
      tools: $("agent-tools").checked,
      tool_groups: [...document.querySelectorAll('input[name="agent-tool-group"]:checked')].map((input) => input.value),
      mcp: agentMcpBody(),
      associative_memory: $("agent-associative").value,
      associative_execution: $("agent-associative-execution").value,
    },
  };
}

// the compaction block of the form; an empty number falls back to the default of the chosen units
function compactionBody() {
  const mode = $("agent-compaction-mode").value || "percent";
  const fallback = mode === "percent" ? { trigger: 50, keep_recent: 20 } : { trigger: 100_000, keep_recent: 20_000 };
  return {
    enabled: $("agent-compaction-enabled").checked,
    mode,
    trigger: numberValue("agent-compaction-trigger") ?? fallback.trigger,
    keep_recent: numberValue("agent-compaction-keep") ?? fallback.keep_recent,
    model: $("agent-compaction-model").value.trim() || null,
  };
}

function syncCompactionUnits() {
  const unit = $("agent-compaction-mode").value === "tokens" ? "tokens" : "percent";
  for (const id of ["agent-compaction-trigger", "agent-compaction-keep"]) $(id).dataset.unit = unit;
  const off = !$("agent-compaction-enabled").checked;
  for (const id of ["agent-compaction-mode", "agent-compaction-trigger", "agent-compaction-keep", "agent-compaction-model"]) $(id).disabled = off;
  refreshNumberFields();
}

function setAgentBusy(busy) {
  state.agentForm.busy = busy;
  for (const id of ["agent-new", "agent-save", "agent-delete", "agent-open-chat"]) $(id).disabled = busy;
}

// Reloads the agent list and keeps the sidebar consistent after a save or delete.
async function refreshAgents(previousId, currentId) {
  const me = await api("/api/me");
  state.user.agents = me.agents;
  state.user.terminal_backends = me.terminal_backends ?? [];
  state.user.max_level = me.max_level ?? state.user.max_level;
  renderAgentOptions();
  renderAgentsEmpty();
  await loadAgentConfigs();
  renderAgentBanner();   // the saved picture style (circle or free) reaches the chat header at once
  if (previousId && previousId === state.agentId && previousId !== currentId) {
    // the server moved the preference when the agent was renamed or deleted
    const preferences = await refreshPreferences();
    await selectAgent(preferences.agent_id ?? state.user.agents[0]?.id ?? null);
  }
}

$("tab-chats").addEventListener("click", async () => {
  if (!(await confirmLeaveAgentEdits())) return;
  await showTab("chats");
  // an agent created from the empty state has no chat yet
  if (state.user && state.agentId && !state.chatId) await newChat();
});
$("tab-agents").addEventListener("click", () => showTab("agents"));
$("tab-dashboard").addEventListener("click", () => { showTab("dashboard"); setNav(false); });  // the drawer has nothing more to offer here: show the charts
$("agent-new").addEventListener("click", openNewAgent);
for (const name of [...AGENT_PANELS, ...DREAM_PANELS]) $(`agent-tab-${name}`).addEventListener("click", async () => {
  // the Soul and Dream edits stay in their fields while moving between those two tabs; leaving them asks first
  if (!SAVEBAR_PANELS.includes(name) && !(await confirmLeaveAgentEdits())) return;
  showAgentPanel(name);
});
// a field the browser rejects may sit in a hidden panel; show that panel so it can point at the field
$("agent-form").addEventListener("invalid", (e) => {
  const panel = e.target.closest(".agent-panel");
  if (panel) showAgentPanel(panel.id.replace("agent-panel-", ""));
  // a rejected field inside the collapsed Advanced section must be visible too
  const details = e.target.closest("details");
  if (details) details.open = true;
}, true);

$("agent-compaction-enabled").addEventListener("change", syncCompactionUnits);
$("agent-compaction-mode").addEventListener("change", syncCompactionUnits);
$("agent-associative").addEventListener("change", () => {
  $("agent-associative-execution").disabled = $("agent-associative").value === "off";
});
$("agent-tokens-enabled").addEventListener("change", () => {
  const enabled = $("agent-tokens-enabled").checked;
  $("agent-reasoning-tokens").disabled = !enabled;
  if (enabled && !$("agent-reasoning-tokens").value) setNumberValue($("agent-reasoning-tokens"), 1024);
});

$("agent-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (state.agentForm.busy) return;
  const invalid = firstInvalidNumber($("agent-form")) || firstInvalidNumber($("agent-panel-soul"));
  if (invalid) { revealField(invalid); return; }
  const session = state.session;
  const previousId = state.agentForm.originalId;
  const body = JSON.stringify(agentFormBody());
  const soul = previousId ? "" : $("agent-prompt").value;
  // saving the limits from the Soul & memory tab must not throw the user back to Basic
  const stayOnSoul = $("agent-tab-soul").getAttribute("aria-pressed") === "true";
  setAgentBusy(true);
  $("agent-error").textContent = "";
  $("agent-save-error").textContent = "";
  $("agent-terminal-error").textContent = "";
  $("agent-delegation-error").textContent = "";
  $("agent-rules-error").textContent = "";
  $("agent-status").textContent = "";
  try {
    const saved = await api(previousId ? `/api/agents/${previousId}` : "/api/agents", {
      method: previousId ? "PUT" : "POST", body,
    });
    if (session !== state.session) return;
    state.agentForm.originalId = saved.id;
    $("agent-delete").hidden = false;
    fillAgentForm(saved);
    if (stayOnSoul) showAgentPanel("soul");
    await refreshAgents(previousId, saved.id);
    // the open chat may now inherit another default model
    if (saved.id === state.agentId) await refreshChatModels(session, state.preferencesRequest);
    // the agent exists now; its personality goes to SOUL.md through the soul route
    if (soul.trim()) {
      await api(`/api/agents/${saved.id}/soul`, { method: "PUT", body: JSON.stringify({ content: soul }) });
    }
    $("agent-status").textContent = tr("Agent saved.");
    $("agent-memory-limits-status").textContent = tr("Agent saved.");
    await refreshMemoryLimitCounters();
  } catch (err) {
    if (session === state.session) {
      if (isLevelErrorCode(err.code)) {
        $("agent-level-message").textContent = err.message;
        $("agent-error").textContent = err.message;
        showAgentPanel("basic");
      } else if (terminalGroupChecked() && isRuleError(err)) {
        $("agent-rules-error").textContent = err.message;
        $("agent-rules-section").open = true;
        showAgentPanel("tools");
      } else if (terminalGroupChecked() && isTerminalError(err.message)) {
        $("agent-terminal-error").textContent = err.message;
        showAgentPanel("tools");
      } else if (delegationGroupChecked() && isDelegationError(err.message)) {
        $("agent-delegation-error").textContent = err.message;
        showAgentPanel("tools");
      } else {
        $("agent-error").textContent = err.message;
      }
      // whatever the branch, say it where the button is: the other messages can be out of sight
      $("agent-save-error").textContent = err.message;
      $("agent-save-error").scrollIntoView({ block: "nearest" });
    }
  } finally {
    if (session === state.session) setAgentBusy(false);
  }
});

$("agent-delete").addEventListener("click", async () => {
  const agentId = state.agentForm.originalId;
  if (!agentId || state.agentForm.busy) return;
  if (!(await confirmDialog({
    title: tr("Delete agent"), message: tr("Delete this agent? Its conversations and memory data are kept on disk."),
    confirmLabel: tr("Delete agent"), danger: true,
  }))) return;
  if (agentId !== state.agentForm.originalId || state.agentForm.busy) return;
  const session = state.session;
  setAgentBusy(true);
  $("agent-error").textContent = "";
  try {
    await api(`/api/agents/${agentId}`, { method: "DELETE" });
    if (session !== state.session) return;
    state.agentForm.originalId = null;
    resetDream();
    setAgentFormOpen(false);
    setDreamHash("agents");
    $("agent-status").textContent = tr("Agent deleted.");
    try {
      await refreshAgents(agentId, null);
    } catch {
      await chatGone(state.agentId, state.chatId, session);  // the delete worked: only the views are stale, no error
    }
  } catch (err) {
    if (session === state.session) $("agent-error").textContent = err.message;
  } finally {
    if (session === state.session) setAgentBusy(false);
  }
});

// ------------------------------------------------------------------ shared agent invitations

function renderInvitations() {
  const data = state.invitations ?? { incoming: [], outgoing: [], pending_count: 0 };
  paintNavAttention();
  if (data.pending_count > 0) $("tab-agents").dataset.attention = "ready";
  else delete $("tab-agents").dataset.attention;
  const box = $("invitations-block");
  box.hidden = !data.incoming.length;
  box.replaceChildren(...(data.incoming.length ? [Object.assign(document.createElement("h3"), { textContent: tr("Invitations") })] : []),
    ...data.incoming.map((invitation) => {
      const item = document.createElement("div");
      item.className = "invitation";
      const text = document.createElement("p");
      text.textContent = invitationText(invitation, tr);
      const note = document.createElement("p");
      note.className = "model-note";
      note.textContent = invitationNote(invitation, tr);
      const actions = document.createElement("div");
      actions.className = "invitation-actions";
      const accept = document.createElement("button");
      accept.type = "button";
      accept.className = "primary";
      accept.textContent = tr("Accept");
      accept.addEventListener("click", () => answerInvitation(invitation.id, "accept"));
      const decline = document.createElement("button");
      decline.type = "button";
      decline.textContent = tr("Decline");
      decline.addEventListener("click", () => answerInvitation(invitation.id, "decline"));
      actions.append(accept, decline);
      item.append(text, note, actions);
      return item;
    }));
  renderShareList();
}

let invitationsFlight = false;
async function refreshInvitations() {
  if (!state.user || invitationsFlight) return;  // one at a time: the next poll looks again
  invitationsFlight = true;
  try { await refreshInvitationsNow(); } finally { invitationsFlight = false; }
}

async function refreshInvitationsNow() {
  if (!state.user) return;
  const session = state.session;
  try {
    const data = await api("/api/invitations", { signal: AbortSignal.timeout(POLL_TIMEOUT_MS) });
    if (session !== state.session) return;
    const before = shareSignature(state.invitations, state.agentForm.originalId);
    state.invitations = data;
    renderInvitations();
    // the open agent's Share section follows the invitations: a status change (accepted, declined) refreshes the members
    if (state.agentForm.originalId && before !== null && before !== shareSignature(data, state.agentForm.originalId)) {
      await loadAgentConfigs();
      if (session === state.session) renderShareList();
    }
  } catch {
    // the next poll retries; a failed poll must not break the page
  }
}

// After the agent list changed under the open view (accept, leave, unshare): the empty "no agents" state gives way to the
// first agent, and a person left without agents sees the empty state.
async function showAgentOrEmpty(session) {
  if (session !== state.session || !state.user) return;
  const agents = state.user.agents;
  if (!agents.length) {
    if (state.agentId) await selectAgent(null);
    return;
  }
  if (!state.agentId || !agents.some((agent) => agent.id === state.agentId)) {
    await selectAgent(state.preferences?.agent_id && agents.some((a) => a.id === state.preferences.agent_id) ? state.preferences.agent_id : agents[0].id);
  }
}

// A poll of the open chat answered 404: the agent or chat is no longer reachable (left, unshared, deleted). Stop the polls
// for it and open a reachable agent or the empty state; no error is shown.
let chatGoneBusy = false;
// Empty chats the server pruned while a page still showed them: their pollers (summary, queue, events, processes)
// stop for good, so a page that keeps its draft does not call a 404 every few seconds. The ids are never reused.
const prunedChats = new Set();
function chatPruned(agentId, chatId) {
  return prunedChats.has(chatKey(agentId, chatId));
}
async function chatGone(agentId, chatId, session) {
  if (chatGoneBusy || session !== state.session || agentId !== state.agentId || chatId !== state.chatId) return;
  // an empty chat the server pruned is not a failure: keep the page as it is (draft, recording, attachments); the
  // send answers in a new chat (`chat_replaced`). Only a chat that had messages is really gone.
  if (vanishedEmptyChat({ status: 404 }, state.view)) { prunedChats.add(chatKey(agentId, chatId)); liveSyncClose(); clearTimeout(taskPollTimer); return; }
  chatGoneBusy = true;
  try {
    liveSync.key = null;
    processPanel.key = null;
    clearTimeout(taskPollTimer);
    const me = await api("/api/me");
    if (session !== state.session || !state.user) return;
    state.user.agents = me.agents;
    renderAgentOptions();
    renderAgentsEmpty();
    await loadAgentConfigs();
    if (me.agents.some((agent) => agent.id === agentId)) {
      state.chatId = null;  // the agent is still there: only the chat is gone
      await refreshChats();
    } else {
      state.agentId = null;
      state.chatId = null;
      await refreshPreferences();
      await showAgentOrEmpty(session);
    }
  } catch { /* the next page load shows it */ } finally { chatGoneBusy = false; }
}

async function answerInvitation(id, action) {
  const session = state.session;
  $("agent-error").textContent = "";
  try {
    await api(`/api/invitations/${encodeURIComponent(id)}/${action}`, { method: "POST" });
    if (session !== state.session) return;
    await refreshInvitations();
    if (action === "accept") {
      await refreshAgentsAfterTool();
      await refreshPreferences();
      await showAgentOrEmpty(session);
    }
  } catch (err) {
    if (session === state.session) $("agent-error").textContent = err.message;
  }
}

function renderShareList() {
  const agentId = state.agentForm.originalId;
  const agent = state.agentConfigs.find((item) => item.id === agentId);
  $("agent-share-section").hidden = !agentId;
  const alone = Boolean(agent?.shared) && (agent.members ?? []).length <= 1;
  $("agent-leave").hidden = !agent?.shared || alone;  // the only member cannot leave: only Unshare
  $("agent-unshare").hidden = !agent?.shared;
  $("agent-share-leave-note").textContent = tr(alone ? "You are the only member." : "Leave stops your access; Unshare gives every member a private copy.");
  $("agent-share-leave-box").hidden = !agent?.shared;
  $("agent-share-members").replaceChildren(...(agentId ? memberRows(agent, state.user?.id, tr) : []).map((row) => {
    // name (and id) on the first line, whose providers on a muted second line: "Ana (you) @ana" / "uses your providers..."
    const li = document.createElement("li");
    const who = document.createElement("span");
    who.className = "share-who";
    const label = document.createElement("span");
    label.textContent = row.suffix ? `${row.name} ${row.suffix}` : row.name;
    if (row.id !== row.name && !(row.you && !agent?.shared)) {
      const id = document.createElement("span");
      id.className = "share-id";
      id.textContent = ` @${row.id}`;
      label.append(id);
    }
    who.append(label);
    if (row.note) {
      const tag = document.createElement("span");
      tag.className = "share-tag";
      tag.textContent = row.note;
      who.append(tag);
    }
    li.append(who);
    return li;
  }));
  const pending = agentId ? outgoingFor(state.invitations, agentId) : [];
  $("agent-share-list").replaceChildren(...pending.map((invitation) => {
    const li = document.createElement("li");
    const name = document.createElement("span");
    name.textContent = `${invitation.invitee} · ${tr("pending")}`;
    const revoke = document.createElement("button");
    revoke.type = "button";
    revoke.textContent = tr("Revoke");
    revoke.addEventListener("click", () => shareAction(`/api/invitations/${encodeURIComponent(invitation.id)}/revoke`, {}, false));
    li.append(name, revoke);
    return li;
  }));
}

// One call of the Share block; `moved` = the agent list changes (leave, unshare), so the agents and chats are reloaded.
async function shareAction(url, body, moved) {
  const session = state.session;
  const agentId = state.agentForm.originalId;
  $("agent-share-error").textContent = "";
  try {
    await api(url, { method: "POST", body: JSON.stringify(body) });
    if (session !== state.session) return;
    if (moved) {
      state.agentForm.originalId = null;
      resetDream();
      setAgentFormOpen(false);
      setDreamHash("agents");
      await refreshAgents(agentId, null);
      await refreshPreferences();
      await refreshChats();
      await showAgentOrEmpty(session);
    }
    await refreshInvitations();
  } catch (err) {
    if (session === state.session) $("agent-share-error").textContent = err.message;
  }
}

// The block sits inside the agent form, so Enter in the field would submit (save) that form: it is intercepted and runs the
// same invite handler as the button; an empty field does nothing.
async function inviteFromField() {
  const agentId = state.agentForm.originalId;
  const userId = $("agent-share-user").value.trim();
  if (!agentId || !userId) return;
  await shareAction(`/api/agents/${encodeURIComponent(agentId)}/invitations`, { user_id: userId }, false);
  if (!$("agent-share-error").textContent) $("agent-share-user").value = "";
}
$("agent-share-invite").addEventListener("click", inviteFromField);
$("agent-share-user").addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.isComposing) return;
  event.preventDefault();
  inviteFromField();
});
$("agent-leave").addEventListener("click", async () => {
  const agentId = state.agentForm.originalId;
  if (!agentId || !(await confirmDialog({
    title: tr("Leave agent"), message: tr("You will lose access to this agent and its chats. Nothing is deleted."),
    confirmLabel: tr("Leave"),
  }))) return;
  await shareAction(`/api/agents/${encodeURIComponent(agentId)}/leave`, {}, true);
});
$("agent-unshare").addEventListener("click", async () => {
  const agentId = state.agentForm.originalId;
  if (!agentId || !(await confirmDialog({
    title: tr("Unshare agent"), message: tr("Every member gets a private copy of this agent and its chats; the shared agent is removed."),
    confirmLabel: tr("Unshare"), danger: true,
  }))) return;
  await shareAction(`/api/agents/${encodeURIComponent(agentId)}/unshare`, {}, true);
});

// ------------------------------------------------------------------ shared settings

function applyPreferences(preferences) {
  state.preferences = preferences;
  state.preferencesAt = Date.now();
  syncAppearance(preferences);
  // application-wide size limits (settings.yaml) arrive with the preferences
  if (preferences.limits) $("agent-prompt").maxLength = preferences.limits.soul_chars;
  $("messages").classList.toggle("hide-thinking", !preferences.show_thinking);
  $("messages").classList.toggle("hide-agent-avatar", preferences.show_agent_avatar === false);
  translateInterface();
  updateModelControls();
}

async function applyServerPreferences(preferences, session, request, models = true) {
  if (preferences.language === "es" && !state.translations) {
    state.translations = await api("/api/localization?language=es");
  }
  if (session === state.session && request === state.preferencesRequest && state.user) {
    applyPreferences(preferences);
    if (models) await refreshChatModels(session, request);
  }
}

function applyChatModels(models) {
  state.model = models.model;
  state.modelOverride = models.model_override;
  state.modelSource = models.model_source;
  state.agentDefaultModel = models.agent_default_model ?? null;
  state.userDefaultModel = models.user_default_model ?? null;
  state.reasoningEffort = models.reasoning_effort;
  state.approvalMode = models.approval_mode ?? null;
  state.compaction = models.compaction ?? null;
  updateModelControls();
  refreshContextPanel();
}

// True when `err` only says the open chat no longer exists and that chat is still empty (nothing sent): the server
// prunes empty chats, so this is expected, not a failure. The page keeps the draft, the recording and the attachments
// as they are; sending answers in a new chat (`chat_replaced`), which `adoptReplacedChat` follows.
function vanishedEmptyChat(err, view) {
  const gone = err?.code === "unknown_chat" || err?.status === 404;
  // `history.total` is what the server had when the chat was drawn; the bubble of the message being sent does not count
  return Boolean(gone && view && view.history?.total === 0);
}

async function refreshChatModels(session, preferencesRequest) {
  if (!state.agentId || !state.chatId || state.modelBusy) return;
  const agentId = state.agentId;
  const chatId = state.chatId;
  const revision = state.chatModelRevision;
  const current = () => session === state.session && preferencesRequest === state.preferencesRequest
    && agentId === state.agentId && chatId === state.chatId
    && revision === state.chatModelRevision && !state.modelBusy;
  try {
    const models = await api(chatsUrl(`/${chatId}/models`), { cache: "no-store" });
    if (current()) applyChatModels(models);
  } catch (err) {
    // an empty chat pruned meanwhile must not make a send fail (and lose the draft): keep the models shown
    if (current() && !vanishedEmptyChat(err, state.view)) throw err;
  }
}

// `models: false` leaves the open chat's models alone (opening another chat reads the new chat's own with the chat itself).
// The preferences are read on load, after every save and when a chat starts; a send within this time of the last read
// does not read them again (the server applies the stored ones either way: this only feeds the language header).
const PREFERENCES_FRESH_MS = 120000;
function preferencesFresh(preferences, at, now) {
  return Boolean(preferences) && at > 0 && now - at < PREFERENCES_FRESH_MS;
}

// `preloaded`: the request the page load already started (see takeBootPreferences); it replaces the read, never adds one.
async function refreshPreferences({ models = true, preloaded = null } = {}) {
  if (state.settingsBusy && state.preferences) return state.preferences;
  const session = state.session;
  const request = ++state.preferencesRequest;
  const preferences = await (preloaded ?? api("/api/preferences", { cache: "no-store" }));
  await applyServerPreferences(preferences, session, request, models);
  return preferences;
}

async function savePreferences(changes) {
  const session = state.session;
  const request = ++state.preferencesRequest;
  state.settingsBusy = true;
  updateBusy();
  $("settings-save").disabled = true;
  try {
    const preferences = await api("/api/preferences", {
      method: "PATCH", body: JSON.stringify(changes),
    });
    await applyServerPreferences(preferences, session, request);
    return preferences;
  } finally {
    if (session === state.session) {
      state.settingsBusy = false;
      updateSettingsUi();
      updateBusy();
    }
  }
}

let settingsSavedTimer = null;

// What the application follows for a preference nobody set; `defaults` arrives with GET /api/preferences.
function prefDefault(key) {
  const entry = state.preferences?.defaults?.[key];
  return entry !== null && typeof entry === "object" && "default" in entry ? entry.default : entry;
}

const SETTINGS_KEYS = Object.values(SETTINGS_SECTIONS).flat();

// The effective values loaded into the dialog (a null in preferences.json shows as its default).
function settingsOriginalValues() {
  const saved = state.settingsOriginal;
  return {
    show_thinking: saved.show_thinking, show_agent_avatar: saved.show_agent_avatar, auto_fold_steps: saved.auto_fold_steps !== false, language: saved.language,
    paste_as_file_chars: saved.paste_as_file_chars ?? prefDefault("paste_as_file_chars"),
    paste_as_file_lines: saved.paste_as_file_lines ?? prefDefault("paste_as_file_lines"),
    stt_language: saved.stt_language ?? null,
    stt_prompt: saved.stt_prompt ?? prefDefault("stt_prompt") ?? "",
    early_voice_transcription: saved.early_voice_transcription === true,
    associative_max_matches: saved.associative_max_matches ?? prefDefault("associative_max_matches"),
    compaction_trigger_percent: saved.compaction_trigger_percent ?? prefDefault("compaction_trigger_percent"),
    associative_palace_slots: saved.associative_palace_slots ?? prefDefault("associative_palace_slots"),
    disposable_retention_days: saved.disposable_retention_days ?? prefDefault("disposable_retention_days"),
    approval_timeout_minutes: saved.approval_timeout_minutes ?? prefDefault("approval_timeout_minutes"),
    approval_mode: saved.approval_mode ?? prefDefault("approval_mode"),
    approval_review_prompt: saved.approval_review_prompt ?? prefDefault("approval_review_prompt") ?? "",
    orchestrator: saved.orchestrator ?? saved.orchestrator_default ?? false,
    core_agent_id: saved.core_agent_id ?? null,
    default_agent_id: saved.default_agent_id ?? null,
  };
}

function settingsCurrentValues() {
  const number = (id, key) => {
    const value = numberValue(id);
    return value === null ? prefDefault(key) : value; // an empty field means the default
  };
  return {
    show_thinking: $("settings-thinking").checked, show_agent_avatar: $("settings-agent-avatar").checked, auto_fold_steps: $("settings-auto-fold").checked, language: $("settings-language").value,
    paste_as_file_chars: number("settings-paste-chars", "paste_as_file_chars"),
    paste_as_file_lines: number("settings-paste-lines", "paste_as_file_lines"),
    stt_language: $("settings-stt-language").value || null,
    stt_prompt: $("settings-stt-prompt").value.trim(),
    early_voice_transcription: $("settings-voice-early").checked,
    associative_max_matches: number("settings-assoc-max", "associative_max_matches"),
    compaction_trigger_percent: number("settings-compaction-trigger", "compaction_trigger_percent"),
    associative_palace_slots: number("settings-assoc-palace", "associative_palace_slots"),
    disposable_retention_days: number("settings-disposable-days", "disposable_retention_days"),
    approval_timeout_minutes: number("settings-approval-timeout", "approval_timeout_minutes"),
    approval_mode: $("settings-approval-mode").value,
    approval_review_prompt: $("settings-reviewer-prompt").value.trim(),
    orchestrator: $("settings-orchestrator").checked, core_agent_id: $("settings-core-agent").value || null,
    default_agent_id: $("settings-default-agent").value || null,
  };
}

function pendingSettings() {
  if (!state.settingsOriginal) return {};
  const defaults = Object.fromEntries(SETTINGS_KEYS.map((key) => [key, prefDefault(key)]));
  return settingsChanges(settingsCurrentValues(), settingsOriginalValues(), defaults);
}

// Pending-changes text, dots on the section tabs and the Save button follow the form.
function updateSettingsUi() {
  const changes = pendingSettings();
  const count = Object.keys(changes).length + (profileDraftChanged() ? 1 : 0);
  $("settings-pending").textContent = count === 0 ? "" : count === 1 ? tr("1 unsaved change") : tr("{count} unsaved changes", { count });
  const counts = sectionChangeCounts(changes);
  for (const tab of $("settings-nav").querySelectorAll("button")) {
    const dot = tab.querySelector(".settings-dot");
    if (dot) dot.hidden = !counts[tab.dataset.section] && !(tab.dataset.section === "models" && profileDraftChanged());
  }
  $("settings-save").disabled = state.settingsBusy || Boolean(profileUi.pending) || !state.settingsOriginal || count === 0;
  return changes;
}

function showSettingsSection(name) {
  const users = name === "users" && isAdministrator(state.user);  // Users and Providers sit outside the settings form, like Connections
  const providers = name === "providers";
  const outside = users || providers;
  const view = settingsSectionView(outside ? "connections" : name);
  const outsideName = users ? "users" : "providers";
  for (const tab of $("settings-nav").querySelectorAll("button")) {
    tab.setAttribute("aria-pressed", String(outside ? tab.dataset.section === outsideName : view[tab.dataset.section]?.pressed === true));
  }
  for (const section of Object.keys(view)) {
    if (section === "connections") continue;
    $(`settings-section-${section}`).hidden = view[section].hidden;
  }
  $("users-admin").hidden = !users;
  $("providers-section").hidden = !providers;
  if (outside) {
    $("settings-form").hidden = true;
    $("connections").hidden = true;
    stopConnectionsPoll();
    if (users) loadUsersAdmin();
    else { fillOpenRouterLevels(); loadClaudeLogin(); loadChatGPTLogin(); loadOpenRouterKey(); }
    return;
  }
  $("settings-form").hidden = !view.connections.hidden;
  $("connections").hidden = view.connections.hidden;
  if (view.connections.hidden) stopConnectionsPoll();
  else if (state.mcpServers.some((server) => server.pending)) startConnectionsPoll();
  if (name === "models") {
    showModelsPane(isAdministrator(state.user) ? modelsPane : "profiles");
    editModelProfiles();
  }
}

function fillSettings() {
  state.settingsOriginal = { ...state.preferences };
  $("settings-thinking").checked = state.preferences.show_thinking;
  $("settings-agent-avatar").checked = state.preferences.show_agent_avatar;
  $("settings-auto-fold").checked = state.preferences.auto_fold_steps !== false;
  $("settings-voice-early").checked = state.preferences.early_voice_transcription === true;
  $("settings-date-order").value = state.preferences.date_order ?? "dmy";
  $("settings-time-format").value = state.preferences.time_format ?? "24h";
  $("settings-language").value = state.preferences.language;
  const original = settingsOriginalValues();
  setNumberValue($("settings-paste-chars"), original.paste_as_file_chars);
  setNumberValue($("settings-paste-lines"), original.paste_as_file_lines);
  setNumberValue($("settings-assoc-max"), original.associative_max_matches);
  setNumberValue($("settings-compaction-trigger"), original.compaction_trigger_percent);
  setNumberValue($("settings-assoc-palace"), original.associative_palace_slots);
  setNumberValue($("settings-disposable-days"), original.disposable_retention_days);
  setNumberValue($("settings-approval-timeout"), original.approval_timeout_minutes);
  $("settings-approval-mode").value = original.approval_mode;
  $("settings-approval-mode").dataset.last = original.approval_mode;
  $("settings-reviewer-prompt").value = original.approval_review_prompt;
  $("settings-reviewer-prompt").placeholder = state.preferences?.defaults?.approval_review_prompt?.builtin ?? "";
  updateReviewerPromptCount();
  $("settings-orchestrator").checked = original.orchestrator;
  const core = $("settings-core-agent");
  core.replaceChildren(new Option(tr("Same as default agent"), ""), ...selectableAgents(state.user?.agents, state.preferences.core_agent_id).map((a) => new Option(a.name, a.id)));
  core.value = state.preferences.core_agent_id ?? "";
  const defaultAgent = $("settings-default-agent");
  defaultAgent.replaceChildren(new Option(tr("First agent in the list"), ""), ...selectableAgents(state.user?.agents, state.preferences.default_agent_id).map((a) => new Option(a.name, a.id)));
  defaultAgent.value = state.preferences.default_agent_id ?? "";
  fillSttLanguage(state.preferences.stt_language ?? null);
  $("settings-stt-prompt").value = original.stt_prompt;
  updateSttPromptCount();
  $("settings-theme").value = localStorage.getItem("theme") ?? "system";
  $("settings-avatar-error").textContent = "";
  renderUserAvatarField();
  renderSettingsModels();
}

// The language list is fixed (ISO-639-1); a region code or other value already configured is added so it still shows.
function fillSttLanguage(value) {
  const select = $("settings-stt-language");
  const known = new Set([...select.options].filter((option) => !option.dataset.extra).map((option) => option.value));
  for (const option of [...select.options]) if (option.dataset.extra) option.remove();
  for (const extra of [prefDefault("stt_language"), value]) {
    if (extra && !known.has(extra) && ![...select.options].some((option) => option.value === extra)) {
      const option = new Option(extra, extra);
      option.dataset.extra = "1";
      select.add(option);
    }
  }
  select.value = value ?? "";
}

function renderSettingsModels() {
  refreshRows($("settings-form"));
  updateSettingsUi();
}

$("settings-open").addEventListener("click", async () => {
  const session = state.session;
  state.settingsOriginal = null;
  clearTimeout(settingsSavedTimer);
  $("settings-saved").textContent = "";
  $("settings-tab-users").hidden = !isAdministrator(state.user);
  modelsPane = "profiles";
  showSettingsSection("general");
  renderSettingsModels();
  $("settings-error").textContent = "";
  $("settings-dialog").showModal();
  loadConnections();
  try {
    await refreshPreferences();
    if (session !== state.session) return;
    fillSettings();
  } catch (err) {
    if (session === state.session) $("settings-error").textContent = err.message;
  }
});

// a section list folds to icons-only width; the choice is kept on this device (one key per list)
function bindNavFold(navId, toggleId, storageKey) {
  const nav = $(navId), toggle = $(toggleId);
  const set = (collapsed) => {
    nav.classList.toggle("collapsed", collapsed);
    const label = tr(collapsed ? "Expand the list" : "Collapse the list");
    toggle.setAttribute("aria-expanded", String(!collapsed));
    toggle.title = label;
    toggle.setAttribute("aria-label", label);
    try { localStorage.setItem(storageKey, collapsed ? "1" : "0"); } catch { /* private mode */ }
  };
  toggle.addEventListener("click", () => set(!nav.classList.contains("collapsed")));
  try { if (localStorage.getItem(storageKey) === "1") set(true); } catch { /* private mode */ }
}
bindNavFold("settings-nav", "settings-nav-toggle", "recall.settingsNavCollapsed");
bindNavFold("agent-tabs", "agent-tabs-toggle", "recall.agentTabsCollapsed");

// Settings groups: collapsible <details>; open/closed state is kept per device
const SETTINGS_GROUPS_KEY = "recall.settingsGroups";
function readSettingsGroups() {
  try {
    const value = JSON.parse(localStorage.getItem(SETTINGS_GROUPS_KEY) || "{}");
    return value && typeof value === "object" && !Array.isArray(value) ? value : {};
  } catch { return {}; }
}
function saveSettingsGroup(key, open) {
  const state = readSettingsGroups();
  state[key] = open;
  try { localStorage.setItem(SETTINGS_GROUPS_KEY, JSON.stringify(state)); } catch { /* private mode */ }
}
function initSettingsGroups() {
  const state = readSettingsGroups();
  document.querySelectorAll("#settings-dialog details.settings-group[data-group]").forEach((group) => {
    if (typeof state[group.dataset.group] === "boolean") group.open = state[group.dataset.group];
    group.addEventListener("toggle", () => saveSettingsGroup(group.dataset.group, group.open));
  });
  document.querySelectorAll("#settings-dialog [data-groups-action]").forEach((button) => {
    button.addEventListener("click", () => {
      const open = button.dataset.groupsAction === "expand";
      button.closest(".settings-section").querySelectorAll("details.settings-group[data-group]").forEach((group) => { group.open = open; });
    });
  });
}
initSettingsGroups();
function initAgentGroups() {
  const state = readSettingsGroups();
  document.querySelectorAll("#agent-editor details.agent-group[data-group]").forEach((group) => {
    if (typeof state[group.dataset.group] === "boolean") group.open = state[group.dataset.group];
    group.addEventListener("toggle", () => saveSettingsGroup(group.dataset.group, group.open));
  });
}
initAgentGroups();

$("settings-nav").addEventListener("click", (event) => {
  const tab = event.target.closest("button[data-section]");
  if (tab) showSettingsSection(tab.dataset.section);
});
for (const type of ["input", "change"]) $("settings-form").addEventListener(type, updateSettingsUi);
$("settings-theme").addEventListener("change", (e) => applyTheme(e.target.value));
// date and time style: applied at once and synced like the theme; the list and the open chat are redrawn with it
for (const id of ["settings-date-order", "settings-time-format"]) {
  $(id).addEventListener("change", () => applyTimeStyle({ date_order: $("settings-date-order").value, time_format: $("settings-time-format").value }));
}
function applyTimeStyle(changes) {
  pushAppearance(changes);
  refreshChats().catch(() => {});
  for (const el of document.querySelectorAll("#messages .msg[data-iso]")) {
    const text = formatMessageTime(el.dataset.iso, new Date(), timeStyle());
    if (text) el.dataset.time = text;
  }
}
// the character counter under the reviewer instructions (turns red over the limit)
function reviewerPromptCountText(length, max, translate) {
  return translate("{count} / {max} characters", { count: length, max });
}
function updateReviewerPromptCount() {
  const max = state.preferences?.defaults?.approval_review_prompt?.max ?? 4000;
  const length = $("settings-reviewer-prompt").value.length;
  const count = $("settings-reviewer-prompt-count");
  count.textContent = reviewerPromptCountText(length, max, tr);
  count.classList.toggle("over", length > max);
}
$("settings-reviewer-prompt").addEventListener("input", updateReviewerPromptCount);
// the character counter under the voice vocabulary (turns red over the limit)
function updateSttPromptCount() {
  const max = state.preferences?.defaults?.stt_prompt?.max ?? 1000;
  const length = $("settings-stt-prompt").value.length;
  const count = $("settings-stt-prompt-count");
  count.textContent = reviewerPromptCountText(length, max, tr);
  count.classList.toggle("over", length > max);
}
$("settings-stt-prompt").addEventListener("input", updateSttPromptCount);
// choosing Unrestricted as the default for new chats asks first; Cancel puts the previous choice back
$("settings-approval-mode").addEventListener("change", async (event) => {
  const select = event.target;
  if (select.value === "unrestricted" && select.dataset.last !== "unrestricted" && !(await confirmUnrestricted())) select.value = select.dataset.last || "normal";
  select.dataset.last = select.value;
  updateSettingsUi();
  refreshRows($("settings-form"));
});
$("theme-toggle").addEventListener("click", () => {
  applyTheme(effectiveTheme() === "dark" ? "light" : "dark");
  $("settings-theme").value = localStorage.getItem("theme") ?? "system";
  refreshRows($("settings-form"));
});
// closing with unsaved changes asks first (the Close button, Escape)
async function requestSettingsClose() {
  const session = state.session;
  if ((Object.keys(pendingSettings()).length || profileDraftChanged()) && !(await confirmDialog({
    title: tr("Unsaved changes"), message: tr("You have unsaved changes. Close and discard them?"),
    confirmLabel: tr("Discard changes"), cancelLabel: tr("Keep editing"), danger: true,
  }))) return;
  if (session === state.session && $("settings-dialog").open) {
    profileUi.draft = null;
    profileUi.editId = null;
    profileUi.picker = null;
    $("settings-dialog").close();
  }
}
$("settings-close").addEventListener("click", requestSettingsClose);
$("settings-dialog").addEventListener("cancel", (event) => { event.preventDefault(); requestSettingsClose(); });
$("settings-dialog").addEventListener("close", stopConnectionsPoll);

// ---- settings search ----
// One search box over the settings dialog and one over the agent editor (src/web/static/settings-search.js).
// The index is rebuilt from the rendered, translated page whenever the box is focused.
const SETTINGS_SEARCH_SECTIONS = ["general", "models", "chats", "telegram", "connections", "providers", "users"];
const AGENT_SEARCH_PANELS = ["basic", "tools", "mcp", "folders", "soul", "dream"];

function searchLabels() {
  return {
    placeholder: tr("Search settings"), empty: tr("No settings found"), clear: tr("Clear search"),
    hint: tr("Press / or Ctrl+K to search, Esc to clear"),
  };
}

function settingsSearchContainers() {
  const containers = {};
  for (const name of SETTINGS_SEARCH_SECTIONS) {
    const tab = $(`settings-tab-${name}`);
    const id = { connections: "connections", providers: "providers-section", users: "users-admin" }[name] ?? `settings-section-${name}`;
    containers[id] = { title: $(`settings-tab-${name}-text`).textContent.trim(), tabKey: `settings-tab-${name}`, tabEl: tab, available: !tab.hidden, section: name };
  }
  return containers;
}

function agentSearchContainers() {
  const containers = {};
  for (const name of AGENT_SEARCH_PANELS) {
    const tab = $(`agent-tab-${name}`);
    containers[name === "dream" ? "dream-form" : `agent-panel-${name}`] = { title: tab.textContent.trim(), tabKey: `agent-tab-${name}`, tabEl: tab, available: !tab.hidden, section: name };
  }
  return containers;
}

function mountSearch(hostId, root, containers, transparent, reveal) {
  const search = window.SettingsSearch;
  return search.mount({
    host: $(hostId), scope: hostId, labels: searchLabels,
    collect: () => {
      const known = containers();
      return search.collectDocuments(root(), { containers: known, transparent, byId: (id) => document.getElementById(id) })
        .map((entry) => ({ ...entry, section: known[entry.container]?.section }));
    },
    reveal,
  });
}

const settingsSearch = mountSearch("settings-search", () => $("settings-dialog"), settingsSearchContainers, ["settings-form"], (entry) => {
  const pressed = $(`settings-tab-${entry.section}`).getAttribute("aria-pressed") === "true";
  if (!pressed) showSettingsSection(entry.section);
});
const agentSearch = mountSearch("agent-search", () => $("agent-editor"), agentSearchContainers, ["agent-form"], (entry) => {
  if ($(`agent-tab-${entry.section}`).getAttribute("aria-pressed") !== "true") showAgentPanel(entry.section);
});

document.addEventListener("keydown", (event) => {
  const slash = event.key === "/" && !event.ctrlKey && !event.metaKey && !event.altKey;
  const palette = (event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === "k";
  if (!slash && !palette) return;
  if (slash && window.SettingsSearch.isTyping(event.target)) return;
  const box = $("settings-dialog").open ? settingsSearch
    : (!document.querySelector("dialog[open]") && $("agent-editor").offsetParent !== null ? agentSearch : null);
  if (!box) return;
  event.preventDefault();
  box.focus();
});
$("settings-dialog").addEventListener("close", () => settingsSearch.reset());
$("settings-open").addEventListener("click", () => settingsSearch.reset());
// ---- end settings search ----

// ------------------------------------------------------------------ users (administrators only): maximum levels

// Only a user whose maximum level is admin sees the section; the server checks it again on every call.
function isAdministrator(user) {
  return user?.max_level === "admin";
}

// ------------------------------------------------------------------ platform models (administrators only)

// One display row per inventory entry; only labels and variable NAMES, never values.
function platformModelRow(entry, translate) {
  const owner = entry.owner === "platform" ? translate("Platform (settings.yaml)") : translate("User");
  const billing = {
    platform_secret: translate("Platform secret"),
    user_key: translate("The user's own key"),
    user_subscription: translate("The user's own subscription login"),
  }[entry.billing] ?? entry.billing;
  const profiles = entry.personal_profiles_can_change
    ? translate("Yes: a personal profile replaces it for that user, billed to the user's own access")
    : translate("No");
  return {
    id: entry.id,
    title: PLATFORM_MODEL_TITLES[entry.id] ? translate(PLATFORM_MODEL_TITLES[entry.id]) : entry.id,
    model: entry.model ?? translate("the chat's own model"),
    owner,
    billing,
    key: entry.key_variable ?? translate("none (no platform key)"),
    profiles,
    setting: entry.setting,
    enabled: entry.enabled,
    editable: entry.editable === true,
    overridden: entry.override !== null && entry.override !== undefined,
    defaultModel: entry.default_model,
  };
}
const PLATFORM_MODEL_HINTS = {
  chat_naming: "Names chats once they are long enough.",
  approval_review: "Smart mode: reads the action and the recent conversation, then approves it or escalates to you. Never denies. It makes the safety call: use a stronger model than the explanation.",
  approval_explain: "Writes the one or two sentences on an approval card. Informational only, it never decides: a cheap model is enough.",
  associative_query: "Proposes the search query for associative memory.",
  orchestrator: "Telegram router: picks the agent for a message that starts a new chat.",
};
const PLATFORM_MODEL_TITLES = {
  speech_to_text: "Speech to text", chat_naming: "Chat naming", approval_review: "Approval review",
  approval_explain: "Approval explanation", associative_query: "Associative memory query",
  orchestrator: "Telegram orchestrator", embeddings: "Embeddings",
};

const platformUi = { inventory: null, busy: false, picking: null, current: undefined, rowStatus: {} };
let modelsPane = "profiles";

// Models sub-sections: Profiles for everyone, Platform models for administrators only.
function showModelsPane(name) {
  const pane = name === "platform" && isAdministrator(state.user) ? "platform" : "profiles";
  modelsPane = pane;
  $("models-switch-platform").hidden = !isAdministrator(state.user);
  $("models-switch-profiles").setAttribute("aria-pressed", String(pane === "profiles"));
  $("models-switch-platform").setAttribute("aria-pressed", String(pane === "platform"));
  $("models-pane-profiles").hidden = pane !== "profiles";
  $("platform-admin").hidden = pane !== "platform";
  if (pane === "platform") loadPlatformModels();
}
$("models-switch-profiles").addEventListener("click", () => showModelsPane("profiles"));
$("models-switch-platform").addEventListener("click", () => showModelsPane("platform"));

async function loadPlatformModels() {
  const session = state.session;
  $("platform-error").textContent = "";
  try {
    const inventory = await api("/api/admin/platform-models", { cache: "no-store" });
    if (session !== state.session) return;
    renderPlatformModels(inventory);
  } catch (err) {
    if (session === state.session) $("platform-error").textContent = err.message;
  }
}

// Saves one override (null resets it) and shows the status on that row.
async function savePlatformOverride(id, value) {
  if (platformUi.busy || !isAdministrator(state.user)) return;
  const session = state.session;
  platformUi.busy = true;
  platformUi.rowStatus[id] = { text: tr("Saving…"), error: false };
  if (platformUi.inventory) renderPlatformModels(platformUi.inventory);
  try {
    const inventory = await api("/api/admin/platform-models", { method: "PUT", body: JSON.stringify({ overrides: { [id]: value } }) });
    if (session !== state.session) return;
    platformUi.rowStatus[id] = { text: tr("Saved"), error: false };
    platformUi.busy = false;
    renderPlatformModels(inventory);
  } catch (err) {
    if (session !== state.session) return;
    platformUi.rowStatus[id] = { text: err.message, error: true };
    platformUi.busy = false;
    if (platformUi.inventory) renderPlatformModels(platformUi.inventory);
  } finally {
    if (session === state.session) platformUi.busy = false;
  }
}

function renderPlatformModels(inventory) {
  platformUi.inventory = inventory;
  // one compact row per model, like the rows of the profile editor: name, model, Choose (and Reset when changed)
  // only what the administrator can change: speech to text and embeddings are each user's own choice (see the note below)
  const items = inventory.models.filter((entry) => entry.editable === true).map((entry) => {
    const row = platformModelRow(entry, tr);
    const item = document.createElement("li");
    item.className = "profile-row platform-entry";
    item.dataset.id = entry.id;
    // the details nobody needs every day sit in a tooltip instead of seven lines of text
    item.title = [
      `${tr("Chosen by")}: ${row.owner}`, `${tr("Billed to")}: ${row.billing}`, `${tr("Key variable")}: ${row.key}`,
      `${tr("Personal profiles can change it")}: ${row.profiles}`, `${tr("Setting")}: ${row.setting}`,
      ...(row.editable ? [`${tr("settings.yaml default")}: ${row.defaultModel ?? tr("the chat's own model")}`] : []),
    ].join("\n");
    const heading = element("span", { className: "profile-row-title", textContent: row.title });
    if (PLATFORM_MODEL_HINTS[entry.id]) heading.append(element("small", { className: "platform-hint", textContent: tr(PLATFORM_MODEL_HINTS[entry.id]) }));
    item.append(heading);
    const model = element("div", { className: "profile-row-model" });
    const input = element("input", { type: "text", value: row.model, readOnly: true, spellcheck: false, autocomplete: "off" });
    input.setAttribute("aria-label", `${row.title} · ${tr("Model")}`);
    model.append(input);
    if (row.editable) {
      const change = element("button", { type: "button", textContent: profileText("choose"), disabled: platformUi.busy });
      change.setAttribute("aria-haspopup", "dialog");
      change.setAttribute("aria-label", `${profileText("choose")} · ${row.title}`);
      change.addEventListener("click", () => {
        platformUi.picking = entry.id;
        platformUi.current = entry.model ?? undefined;
        openModelPicker("platform-llm");
      });
      model.append(change);
      if (row.overridden) {
        const reset = element("button", { type: "button", textContent: tr("Reset"), disabled: platformUi.busy });
        reset.title = `${tr("settings.yaml default")}: ${row.defaultModel ?? tr("the chat's own model")}`;
        reset.setAttribute("aria-label", `${tr("Reset")} · ${row.title}`);
        reset.addEventListener("click", () => savePlatformOverride(entry.id, null));
        model.append(reset);
      }
    }
    item.append(model);
    const status = platformUi.rowStatus[entry.id];
    if (status) {
      const line = element("p", { className: status.error ? "error profile-row-hint" : "model-note profile-row-hint", textContent: status.text });
      line.setAttribute(status.error ? "role" : "aria-live", status.error ? "alert" : "polite");
      item.append(line);
    }
    return item;
  });
  $("platform-list").replaceChildren(...items);
  const stt = inventory.speech_to_text ?? {};
  $("platform-stt").textContent = tr("Speech to text and embeddings are chosen by each user, in their profiles, and billed to the user's own key. The platform only sets the speech default language ({language}) and the zero-data-retention override.", { language: stt.language ?? tr("auto-detect") });
}

async function loadUsersAdmin() {
  const session = state.session;
  $("users-error").textContent = "";
  try {
    const [users, levels] = await Promise.all([api("/api/admin/users"), state.levels ? state.levels : api("/api/levels").catch(() => null)]);
    if (session !== state.session) return;
    state.levels = levels;
    state.adminUsers = users;
    renderUsersAdmin();
  } catch (err) {
    if (session === state.session) $("users-error").textContent = err.message;
  }
}

function renderUsersAdmin() {
  $("user-add").hidden = !isAdministrator(state.user);
  $("users-list").replaceChildren(...state.adminUsers.map(userAdminItem));
}

function userAdminItem(user) {
  const item = document.createElement("li");
  item.className = "connection user-admin";
  const heading = document.createElement("div");
  heading.append(Object.assign(document.createElement("strong"), { textContent: user.name ?? user.id }), ` (${user.id}) `);
  if (user.error) {
    item.append(heading, Object.assign(document.createElement("p"), { className: "error", textContent: user.error }));
    return item;
  }
  heading.append(levelBadge(user.max_level));
  heading.append(` · ${tr("Agents: {count}", { count: user.agent_count })}`);
  item.append(heading);
  const agents = user.agents.map((agent) => `${agent.name} (${levelTitle(state.levels, agent.level)})`).join(", ");
  item.append(Object.assign(document.createElement("p"), { className: "model-note", textContent: agents || tr("No agents.") }));
  const row = document.createElement("div");
  row.className = "agent-actions";
  const select = document.createElement("select");
  select.setAttribute("aria-label", tr("Maximum level of {user}", { user: user.id }));
  select.append(...(state.levels?.levels ?? []).map((level) => Object.assign(
    document.createElement("option"), { value: level.name, textContent: `${level.title} (${level.number})` },
  )));
  select.value = user.max_level;
  const apply = Object.assign(document.createElement("button"), { type: "button", textContent: tr("Set maximum level"), disabled: true });
  const note = Object.assign(document.createElement("p"), { className: "error" });
  const refresh = () => {
    const above = agentsAboveCeiling(state.levels, user.agents, select.value);
    note.textContent = above.length
      ? tr("These agents would be above the new maximum: {agents}. Lower them first.", {
        agents: above.map((agent) => `${agent.name} (${levelTitle(state.levels, agent.level)})`).join(", "),
      })
      : "";
    apply.disabled = select.value === user.max_level || above.length > 0;
  };
  select.addEventListener("change", refresh);
  apply.addEventListener("click", () => setUserMaxLevel(user, select.value, apply, note));
  if (user.self) {
    select.disabled = true;
    row.append(select, Object.assign(document.createElement("span"), { className: "model-note", textContent: tr("You cannot change your own maximum level.") }));
  } else {
    row.append(select, apply);
  }
  item.append(row, note);
  const lastAdmin = user.max_level === "admin" && state.adminUsers.filter((other) => other.max_level === "admin").length < 2;
  if (!user.self && !lastAdmin) {
    const del = Object.assign(document.createElement("button"), { type: "button", className: "icon-btn danger" });
    del.innerHTML = ICONS.trash;
    del.title = tr("Delete user");
    del.setAttribute("aria-label", tr("Delete user {user}", { user: user.id }));
    del.addEventListener("click", () => deleteUserAdmin(user));
    row.append(del);
  }
  return item;
}

async function deleteUserAdmin(user) {
  const session = state.session;
  const ok = await confirmDialog({
    title: tr("Delete user {user}", { user: user.id }),
    message: tr("This permanently deletes the user, their agents, chats, memories and files. Agents shared with other people stay with them. To confirm, type the user id: {user}", { user: user.id }),
    confirmLabel: tr("Delete user"), danger: true, requireText: user.id, inputLabel: tr("User id"),
  });
  if (!ok || session !== state.session) return;
  $("users-status").textContent = "";
  try {
    const result = await api(`/api/admin/users/${encodeURIComponent(user.id)}`, { method: "DELETE", body: JSON.stringify({ confirm: user.id }) });
    if (session !== state.session) return;
    state.adminUsers = state.adminUsers.filter((item) => item.id !== user.id);
    renderUsersAdmin();
    const notes = [tr("User {user} deleted.", { user: user.id })];
    if (result.leftovers.secrets.length) notes.push(tr("Remove these secrets by hand: {names}", { names: result.leftovers.secrets.join(", ") }));
    if (result.leftovers.telegram) notes.push(tr("Remove the user's entry from {name} by hand.", { name: result.leftovers.telegram_variable }));
    $("users-status").textContent = notes.join(" ");
  } catch (err) {
    if (session === state.session) $("users-status").textContent = err.message;
  }
}

// ---- user onboarding wizard (administrators): create the user, give provider access, first agent, review
const wizard = { user: null, access: [], agent: null, agentIdEdited: false };
// the agent id suggested for a template: `default` -> assistant, else the template id limited to [A-Za-z0-9_-] and 64 characters
function suggestAgentId(template) {
  if (!template || template === "default") return "assistant";
  return template.replace(/[^A-Za-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64) || "assistant";
}
function wizardSuggestAgentId() {
  if (!wizard.agentIdEdited) $("wizard-agent-id").value = suggestAgentId($("wizard-template").value);
}
const WIZARD_AGENT_ID = /^[A-Za-z0-9_-]{1,64}$/;
function wizardShow(step) {
  for (let i = 1; i <= 4; i += 1) $(`wizard-step-${i}`).hidden = i !== step;
  $("wizard-steps").textContent = tr("Step {step} of {total}", { step, total: 4 });
  $("user-wizard").scrollIntoView({ block: "start", behavior: "instant" });
}
function wizardError(err) {
  $("wizard-error").textContent = err ? (err.message ?? String(err)) : "";
}
function wizardOpen() {
  Object.assign(wizard, { user: null, access: [], agent: null, agentIdEdited: false });
  for (const id of ["wizard-id", "wizard-name", "wizard-password", "wizard-key", "wizard-claude-code", "wizard-agent-id", "wizard-agent-name"]) $(id).value = "";
  $("wizard-language").value = state.preferences?.language === "es" ? "es" : "en";
  const levels = state.levels?.levels ?? [];
  $("wizard-level").replaceChildren(...levels.map((level) => Object.assign(document.createElement("option"), { value: level.name, textContent: `${level.title} (${level.number})` })));
  $("wizard-level").value = "collaborator";
  for (const id of ["wizard-key-state", "wizard-claude-state", "wizard-generated"]) $(id).textContent = "";
  $("wizard-generated-box").hidden = true;
  $("wizard-claude-step").hidden = true;
  wizardError("");
  wizardShow(1);
  $("user-wizard").hidden = false;
  $("wizard-id").focus();
}
function wizardClose() {
  $("user-wizard").hidden = true;
  $("wizard-generated").textContent = "";  // the generated password is shown once and not kept
  $("wizard-password").value = "";
  $("wizard-key").value = "";
  wizard.user = null;
}
const wizardPath = (tail) => `/api/admin/users/${encodeURIComponent(wizard.user.id)}${tail}`;
async function wizardCreate() {
  wizardError("");
  $("wizard-create").disabled = true;
  try {
    const body = {
      id: $("wizard-id").value.trim(), name: $("wizard-name").value.trim(), language: $("wizard-language").value,
      max_level: $("wizard-level").value, password: $("wizard-password").value,
    };
    const created = await api("/api/admin/users", { method: "POST", body: JSON.stringify(body) });
    wizard.user = created;
    state.adminUsers = [...state.adminUsers.filter((item) => item.id !== created.id), { ...created, generated_password: undefined }];
    renderUsersAdmin();
    $("wizard-password").value = "";
    $("wizard-created").textContent = tr("User {user} created.", { user: created.id });
    $("wizard-generated-box").hidden = !created.generated_password;
    $("wizard-generated").textContent = created.generated_password ?? "";
    wizardShow(2);
  } catch (err) {
    wizardError(err);
  } finally {
    $("wizard-create").disabled = false;
  }
}
async function wizardSaveKey() {
  const key = $("wizard-key").value.trim();
  if (!key) return;
  wizardError("");
  $("wizard-key-save").disabled = true;
  try {
    await api(wizardPath("/provider-key"), { method: "PUT", body: JSON.stringify({ key }) });
    $("wizard-key").value = "";
    $("wizard-key-state").textContent = tr("Key saved. It is not shown again.");
    if (!wizard.access.includes("key")) wizard.access.push("key");
  } catch (err) {
    wizardError(err);
  } finally {
    $("wizard-key-save").disabled = false;
  }
}
async function wizardClaudeStart() {
  wizardError("");
  $("wizard-claude-start").disabled = true;
  try {
    const { url } = await api(wizardPath("/claude/login/start"), { method: "POST" });
    $("wizard-claude-link").href = url;
    $("wizard-claude-step").hidden = false;
    $("wizard-claude-code").focus();
  } catch (err) {
    wizardError(err);
  } finally {
    $("wizard-claude-start").disabled = false;
  }
}
async function wizardClaudeSend() {
  const code = $("wizard-claude-code").value.trim();
  if (!code) return;
  wizardError("");
  $("wizard-claude-send").disabled = true;
  try {
    const status = await api(wizardPath("/claude/login/code"), { method: "POST", body: JSON.stringify({ code }) });
    $("wizard-claude-state").textContent = status.subscription ? tr("Connected ({plan})", { plan: status.subscription }) : tr("Connected");
    if (!wizard.access.includes("claude")) wizard.access.push("claude");
  } catch (err) {
    wizardError(err);
  } finally {
    $("wizard-claude-code").value = "";
    $("wizard-claude-step").hidden = true;
    $("wizard-claude-send").disabled = false;
  }
}
async function wizardClaudeCancel() {
  $("wizard-claude-code").value = "";
  $("wizard-claude-step").hidden = true;
  try { await api(wizardPath("/claude/login/start"), { method: "DELETE" }); } catch { /* nothing waits any more */ }
}
async function wizardToAgent() {
  wizardError("");
  wizardShow(3);
  try {
    const templates = await api("/api/admin/agent-templates");
    const reach = levelRank(wizard.user.max_level);
    $("wizard-template").replaceChildren(...templates.filter((item) => !item.min_level || levelRank(item.min_level) <= reach).map((item) => Object.assign(
      document.createElement("option"), { value: item.template, textContent: `${item.template}: ${item.description}` },
    )));
  } catch (err) {
    wizardError(err);
  }
  wizardSuggestAgentId();
  try {
    const models = await api(wizardPath("/models"));
    $("wizard-model").replaceChildren(
      Object.assign(document.createElement("option"), { value: "", textContent: tr("Default") }),
      ...models.slice(0, 200).map((item) => Object.assign(document.createElement("option"), { value: item.id, textContent: item.name ? `${item.name} (${item.id})` : item.id })),
    );
  } catch {
    $("wizard-model").replaceChildren(Object.assign(document.createElement("option"), { value: "", textContent: tr("Default") }));
  }
}
function levelRank(name) {
  const index = (state.levels?.levels ?? []).findIndex((level) => level.name === name);
  return index < 0 ? 0 : index;
}
async function wizardCreateAgent() {
  const id = $("wizard-agent-id").value.trim();
  if (!WIZARD_AGENT_ID.test(id)) {
    wizardError(tr("Enter an agent id: 1-64 letters, digits, '_' or '-'."));
    $("wizard-agent-id").focus();
    return;
  }
  wizardError("");
  $("wizard-agent-create").disabled = true;
  try {
    wizard.agent = await api(wizardPath("/agents"), {
      method: "POST", body: JSON.stringify({
        id, name: $("wizard-agent-name").value.trim(), template: $("wizard-template").value, model: $("wizard-model").value,
      }),
    });
    wizardReview();
  } catch (err) {
    wizardError(err);
  } finally {
    $("wizard-agent-create").disabled = false;
  }
}
function wizardReview() {
  const items = [tr("User {user} created.", { user: wizard.user.id })];
  items.push(wizard.access.includes("key") ? tr("API key saved.") : null);
  items.push(wizard.access.includes("claude") ? tr("Claude login done.") : null);
  if (!wizard.access.length) items.push(tr("No provider access set up yet."));
  items.push(wizard.agent ? tr("First agent: {agent}.", { agent: wizard.agent.name ?? wizard.agent.id }) : tr("No agent created yet."));
  $("wizard-review").replaceChildren(...items.filter(Boolean).map((text) => Object.assign(document.createElement("li"), { textContent: text })));
  wizardShow(4);
  loadUsersAdmin();
}
$("user-add").addEventListener("click", wizardOpen);
$("wizard-create").addEventListener("click", wizardCreate);
$("wizard-key-save").addEventListener("click", wizardSaveKey);
$("wizard-claude-start").addEventListener("click", wizardClaudeStart);
$("wizard-claude-send").addEventListener("click", wizardClaudeSend);
$("wizard-claude-cancel").addEventListener("click", wizardClaudeCancel);
$("wizard-next-agent").addEventListener("click", wizardToAgent);
$("wizard-agent-create").addEventListener("click", wizardCreateAgent);
$("wizard-agent-id").addEventListener("input", () => { wizard.agentIdEdited = true; });
$("wizard-template").addEventListener("change", wizardSuggestAgentId);
$("wizard-skip-agent").addEventListener("click", wizardReview);
$("wizard-close").addEventListener("click", wizardClose);
// ---- end user onboarding wizard

async function setUserMaxLevel(user, level, button, note) {
  const session = state.session;
  button.disabled = true;
  note.textContent = "";
  $("users-status").textContent = "";
  try {
    const updated = await api(`/api/admin/users/${encodeURIComponent(user.id)}/max-level`, {
      method: "PUT", body: JSON.stringify({ max_level: level }),
    });
    if (session !== state.session) return;
    state.adminUsers = state.adminUsers.map((item) => (item.id === updated.id ? updated : item));
    renderUsersAdmin();
    $("users-status").textContent = tr("Maximum level of {user} set to {level}.", { user: user.id, level: levelTitle(state.levels, updated.max_level) });
  } catch (err) {
    if (session === state.session) {
      note.textContent = err.message;
      button.disabled = false;
    }
  }
}

// ------------------------------------------------------------------ providers (model picker)

const PROVIDER_NAMES = { openrouter: "OpenRouter", ollama: "Ollama", claude_subscription: "Claude subscription", chatgpt_subscription: "ChatGPT subscription" };

function providerName(id) {
  return PROVIDER_NAMES[id] ?? id;
}

// a bare model id belongs to the user's main provider; only known provider names count as a prefix
function providerOfReference(reference) {
  const head = reference?.split(":", 1)[0];
  return reference?.includes(":") && head in PROVIDER_NAMES ? head : state.user?.provider ?? null;
}

// short, translated reason a provider tab is disabled (the server sends a code, never prose)
function providerReason(provider) {
  switch (provider.reason) {
    case "no_api_key": return tr("API key variable not set");
    case "unreachable": return tr("Ollama not reachable");
    case "cli_missing": return tr("Claude Code not installed");
    case "logged_out": return tr("Run `claude auth login`");
    case "no_own_login": return tr("No Claude login of your own");
    case "not_signed_in": return tr("Sign in in Settings > Providers");
    default: return tr("Claude Code login unknown");
  }
}

function providerMemoryKey() {
  return `modelProvider:${state.user?.id}`;
}

function rememberProvider(id) {
  try { localStorage.setItem(providerMemoryKey(), id); } catch { /* storage may be blocked */ }
}

function currentModelReference() {
  switch (state.modelTarget) {
    case "dream-llm": return $("dream-model").value.trim() || state.preferences?.default_llm_model;
    case "dream-worker-llm": return $("dream-delegate-model").value.trim() || undefined;
    case "agent-llm": return $("agent-model").value.trim() || state.preferences?.default_llm_model;
    case "agent-worker-llm": return $("agent-delegation-model").value.trim() || undefined;
    case "profile-llm": case "profile-stt": case "profile-router": return profileUi.picker?.input.value.trim();
    case "platform-llm": return platformUi.current;
    default: return state.model?.id;
  }
}

// "Any" is the picker's first tab: the models of every available provider together (chat models only)
const ANY_PROVIDER = "any";

function withAnyProvider(rows) {
  return [{ id: ANY_PROVIDER, label: "Any", available: rows.some((row) => row.available) }, ...rows];
}

// Opens on Any when the user last chose it; else on the provider of the model selected now, else the last
// one used, else the main one, else the first usable one. Any is never a fallback for a real provider.
function pickInitialProvider(rows, selected, remembered, main) {
  const usable = new Set(rows.filter((row) => row.available).map((row) => row.id));
  if (remembered === ANY_PROVIDER && usable.has(ANY_PROVIDER)) return ANY_PROVIDER;
  return [selected, remembered, main, ...rows.map((row) => row.id)]
    .find((id) => id !== ANY_PROVIDER && usable.has(id)) ?? null;
}

function initialProvider(rows) {
  let remembered = null;
  try { remembered = localStorage.getItem(providerMemoryKey()); } catch { /* storage may be blocked */ }
  return pickInitialProvider(rows, providerOfReference(currentModelReference()), remembered, state.user?.provider);
}

// the OpenRouter checkbox decides for OpenRouter rows (and for Any, which contains them); other providers
// follow the user's setting, which does not filter their rows
function zdrFor(provider) {
  return provider === "openrouter" || provider === ANY_PROVIDER ? $("model-zdr").checked : Boolean(state.user?.require_zdr);
}

function modelZdr() {
  return zdrFor(state.modelProvider);
}

function renderProviderTabs() {
  const box = $("model-providers");
  const rows = state.modelProviders;
  box.hidden = !rows;
  if (!rows) {
    delete box.dataset.key;
    box.replaceChildren();
    return;
  }
  const key = JSON.stringify([rows.map((row) => [row.id, row.available, row.reason]), state.preferences?.language]);
  if (box.dataset.key !== key) {
    box.dataset.key = key;
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "provider-select";
    toggle.setAttribute("aria-haspopup", "listbox");
    toggle.setAttribute("aria-expanded", "false");
    toggle.setAttribute("aria-label", tr("Provider"));
    toggle.append(
      Object.assign(document.createElement("span"), { className: "provider-select-label" }),
      Object.assign(document.createElement("span"), { className: "provider-select-chevron", innerHTML: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"m6 9 6 6 6-6\"/></svg>" }),
    );
    const menu = document.createElement("div");
    menu.className = "provider-menu";
    menu.setAttribute("role", "listbox");
    menu.hidden = true;
    const close = () => { menu.hidden = true; toggle.setAttribute("aria-expanded", "false"); };
    toggle.addEventListener("click", () => {
      menu.hidden = !menu.hidden;
      toggle.setAttribute("aria-expanded", String(!menu.hidden));
    });
    box.addEventListener("focusout", (event) => { if (!box.contains(event.relatedTarget)) close(); });
    box.addEventListener("keydown", (event) => { if (event.key === "Escape" && !menu.hidden) { event.stopPropagation(); close(); toggle.focus(); } });
    menu.append(...rows.map((row) => {
      const option = document.createElement("button");
      option.type = "button";
      option.className = "provider-option";
      option.dataset.provider = row.id;
      option.setAttribute("role", "option");
      option.disabled = !row.available;
      const any = row.id === ANY_PROVIDER;
      option.title = any ? tr("Models of every available provider") : (row.detail ?? "");
      option.append(Object.assign(document.createElement("strong"), { textContent: any ? tr("Any") : row.label }));
      const note = row.available ? (row.experimental ? tr("experimental") : "") : providerReason(row);
      if (note) {
        option.append(Object.assign(document.createElement("small"), { className: "provider-note", textContent: note }));
        option.title = row.available ? note : `${note}${row.detail ? ` (${row.detail})` : ""}`;
        option.dataset.status = row.available ? "info" : "warn";
      }
      option.addEventListener("click", () => { close(); chooseProvider(row.id); });
      return option;
    }));
    box.replaceChildren(toggle, menu);
  }
  const current = rows.find((row) => row.id === state.modelProvider);
  box.querySelector(".provider-select-label").textContent = current ? (current.id === ANY_PROVIDER ? tr("Any") : current.label) : tr("Provider");
  for (const option of box.querySelectorAll(".provider-option")) option.setAttribute("aria-selected", String(option.dataset.provider === state.modelProvider));
}

function chooseProvider(id) {
  if (state.modelBusy || state.modelLoading || id === state.modelProvider) return;
  state.modelProvider = id;
  rememberProvider(id);
  refreshModels();
}

function favoritesOf(provider) {
  if (provider === ANY_PROVIDER) return state.modelFavorites;
  return state.modelFavorites.filter((id) => providerOfReference(id) === provider);
}

// ------------------------------------------------------------------ mcp connections

// ---- OpenRouter key (Settings, Providers): the key goes to the server and is never shown again
function renderOpenRouterKey(report, error = "") {
  const box = $("openrouter-key");
  box.hidden = !report;
  $("openrouter-key-error").textContent = error;
  if (!report) return;
  $("openrouter-key-state").textContent = !report.configured ? tr("No key set")
    : report.own ? tr("Your own key is set") : tr("A key shared through the server is in use");
  $("openrouter-key-remove").hidden = !report.own;
  fillOpenRouterLevels();
}
async function loadOpenRouterKey(error = "") {
  const session = state.session;
  try {
    const report = await api("/api/openrouter/key", { cache: "no-store" });
    if (session === state.session) renderOpenRouterKey(report, error);
  } catch {
    if (session === state.session) renderOpenRouterKey(null);
  }
}
$("openrouter-key-save").addEventListener("click", async () => {
  const key = $("openrouter-key-input").value.trim();
  if (!key) return;
  $("openrouter-key-save").disabled = true;
  let error = "";
  try {
    await api("/api/openrouter/key", { method: "PUT", body: JSON.stringify({ key }) });
  } catch (err) {
    error = err.message;
  } finally {
    $("openrouter-key-save").disabled = false;
  }
  if (!error) $("openrouter-key-input").value = "";
  await loadOpenRouterKey(error);
});
$("openrouter-key-remove").addEventListener("click", async () => {
  let error = "";
  try { await api("/api/openrouter/key", { method: "DELETE" }); } catch (err) { error = err.message; }
  await loadOpenRouterKey(error);
});
$("openrouter-key-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter") { event.preventDefault(); $("openrouter-key-save").click(); }
});
// ---- end OpenRouter key

// ---- usage meter settings (Settings, Providers): colours of the OpenRouter bar and "always show" toggles
const usageForm = { mode: "dollars" };
const USAGE_SHOW_TOGGLES = [["usage-show-openrouter", "usage_show_openrouter"], ["usage-show-claude", "usage_show_claude"], ["usage-show-chatgpt", "usage_show_chatgpt"]];

function paintUsageLevelsForm() {
  const mode = usageForm.mode;
  $("openrouter-levels-dollars").setAttribute("aria-pressed", String(mode === "dollars"));
  $("openrouter-levels-percent").setAttribute("aria-pressed", String(mode === "percent"));
  const unit = mode === "percent" ? "%" : "$";
  $("openrouter-orange-unit").textContent = unit;
  $("openrouter-red-unit").textContent = unit;
  const orange = $("openrouter-orange").value.trim(), red = $("openrouter-red").value.trim();
  const problem = openRouterLevelsProblem(mode, orange, red);
  $("openrouter-levels-error").textContent = problem ? tr(problem) : "";
  $("openrouter-levels-save").disabled = Boolean(problem);
  const bands = openRouterBands(mode, Number(orange), Number(red));
  const spans = $("openrouter-levels-preview").children;
  spans[0].style.width = `${bands.crit}%`;
  spans[1].style.width = `${bands.high}%`;
  spans[2].style.width = `${bands.ok}%`;
  const shown = (value) => (mode === "percent" ? `${value}%` : openRouterMoney(Number(value)));
  $("openrouter-levels-help").textContent = problem ? "" : tr("Orange when what is left drops below {orange}, red below {red}.", { orange: shown(orange), red: shown(red) });
}
function fillOpenRouterLevels() {
  const { mode, red, orange } = openRouterThresholds(state.preferences?.openrouter_levels);
  usageForm.mode = mode;
  $("openrouter-orange").value = orange;
  $("openrouter-red").value = red;
  paintUsageLevelsForm();
  for (const [id, key] of USAGE_SHOW_TOGGLES) $(id).checked = Boolean(state.preferences?.[key]);
}
for (const mode of ["dollars", "percent"]) {
  $(`openrouter-levels-${mode}`).addEventListener("click", () => {
    if (usageForm.mode === mode) return;
    usageForm.mode = mode;
    $("openrouter-orange").value = OPENROUTER_LEVEL_DEFAULTS[mode][1];
    $("openrouter-red").value = OPENROUTER_LEVEL_DEFAULTS[mode][0];
    paintUsageLevelsForm();
  });
}
for (const id of ["openrouter-orange", "openrouter-red"]) $(id).addEventListener("input", paintUsageLevelsForm);
$("openrouter-levels-restore").addEventListener("click", () => {
  $("openrouter-orange").value = OPENROUTER_LEVEL_DEFAULTS[usageForm.mode][1];
  $("openrouter-red").value = OPENROUTER_LEVEL_DEFAULTS[usageForm.mode][0];
  paintUsageLevelsForm();
});
$("openrouter-levels-save").addEventListener("click", async () => {
  const levels = { mode: usageForm.mode, red_below: Number($("openrouter-red").value), orange_below: Number($("openrouter-orange").value) };
  $("openrouter-levels-save").disabled = true;
  try {
    const preferences = await api("/api/preferences", { method: "PATCH", body: JSON.stringify({ openrouter_levels: levels }) });
    state.preferences = { ...state.preferences, openrouter_levels: preferences.openrouter_levels };
    renderUsage();
    paintUsageLevelsForm();
    $("openrouter-levels-help").textContent = tr("Saved");
  } catch (err) {
    $("openrouter-levels-error").textContent = err.message;
    $("openrouter-levels-save").disabled = false;
  }
});
const usageShowTimers = {};
function usageShowStatus(id, text, failed) {
  const status = $(`${id}-status`);
  status.textContent = text;
  status.classList.toggle("failed", failed);
  clearTimeout(usageShowTimers[id]);
  if (text) usageShowTimers[id] = setTimeout(() => { status.textContent = ""; }, 3000);
}
for (const [id, key] of USAGE_SHOW_TOGGLES) {
  $(id).addEventListener("change", async () => {
    const box = $(id);
    box.disabled = true;
    usageShowStatus(id, "", false);
    try {
      const preferences = await api("/api/preferences", { method: "PATCH", body: JSON.stringify({ [key]: box.checked }) });
      state.preferences = { ...state.preferences, [key]: preferences[key] };
      usageShowStatus(id, tr("Saved"), false);
    } catch (err) {
      box.checked = !box.checked;
      usageShowStatus(id, err.message, true);
    } finally {
      box.disabled = false;
    }
    renderUsage();
  });
}
// ---- end usage meter settings
// ---- Claude subscription sign-in (Settings, Connections)
let claudeLoginBusy = false;
function claudeLoginMessage(err) {
  return err?.message || tr("Claude Code login unknown");
}
function renderClaudeLogin(report, error = "") {
  const box = $("claude-login");
  box.hidden = !report?.available;
  $("claude-login-error").textContent = error;
  if (!report?.available) return;
  const step = !$("claude-login-step").hidden;
  let text = tr("Claude Code login unknown");
  if (report.logged_in === true) text = report.subscription ? tr("Connected ({plan})", { plan: report.subscription }) : tr("Connected");
  else if (report.logged_in === false) text = tr("Not signed in");
  $("claude-login-state").textContent = text;
  $("claude-login-start").textContent = report.logged_in ? tr("Sign in again") : tr("Sign in");
  $("claude-login-start").disabled = claudeLoginBusy || !report.cli_found;
  $("claude-login-actions").hidden = step;
}
async function loadClaudeLogin(error = "") {
  const session = state.session;
  try {
    const report = await api("/api/claude/login", { cache: "no-store" });
    if (session === state.session) renderClaudeLogin(report, error);
  } catch {
    if (session === state.session) renderClaudeLogin(null);
  }
}
function closeClaudeLoginStep() {
  $("claude-login-step").hidden = true;
  $("claude-login-code").value = "";
  $("claude-login-link").removeAttribute("href");
}
$("claude-login-start").addEventListener("click", async () => {
  claudeLoginBusy = true;
  $("claude-login-start").disabled = true;
  $("claude-login-error").textContent = "";
  try {
    const { url } = await api("/api/claude/login/start", { method: "POST" });
    $("claude-login-link").href = url;
    $("claude-login-step").hidden = false;
    $("claude-login-actions").hidden = true;
    $("claude-login-code").focus();
  } catch (err) {
    $("claude-login-error").textContent = claudeLoginMessage(err);
  } finally {
    claudeLoginBusy = false;
    $("claude-login-start").disabled = false;
  }
});
$("claude-login-send").addEventListener("click", async () => {
  const code = $("claude-login-code").value.trim();
  if (!code) return;
  $("claude-login-send").disabled = true;
  let error = "";
  try {
    await api("/api/claude/login/code", { method: "POST", body: JSON.stringify({ code }) });
  } catch (err) {
    error = claudeLoginMessage(err);
  } finally {
    $("claude-login-send").disabled = false;
  }
  closeClaudeLoginStep();
  await loadClaudeLogin(error);
  if (!error) { refreshSubscriptionUsage() }
});
$("claude-login-cancel").addEventListener("click", async () => {
  closeClaudeLoginStep();
  try { await api("/api/claude/login/start", { method: "DELETE" }); } catch { /* nothing waits any more */ }
  loadClaudeLogin();
});
$("claude-login-code").addEventListener("keydown", (event) => {
  if (event.key === "Enter") { event.preventDefault(); $("claude-login-send").click(); }
});
// ---- end Claude subscription sign-in

// ---- ChatGPT subscription sign-in (Settings, Providers)
let chatgptPollTimer = null;
function renderChatGPTLogin(report, error = "") {
  $("chatgpt-login").hidden = !report?.available;
  $("chatgpt-login-error").textContent = error;
  if (!report?.available) return;
  const step = !$("chatgpt-login-step").hidden;
  let text = tr("Not signed in");
  if (report.logged_in) {
    text = report.plan ? tr("Connected ({plan})", { plan: report.plan }) : tr("Connected");
    if (report.expires_at) text += " · " + tr("Access renews around {date}", { date: new Date(report.expires_at * 1000).toLocaleString() });
  }
  $("chatgpt-login-state").textContent = text;
  $("chatgpt-login-start").textContent = report.logged_in ? tr("Sign in again") : tr("Sign in");
  $("chatgpt-login-signout").hidden = !report.logged_in;
  $("chatgpt-login-actions").hidden = step;
}
async function loadChatGPTLogin(error = "") {
  const session = state.session;
  try {
    const report = await api("/api/chatgpt/login", { cache: "no-store" });
    if (session === state.session) { renderChatGPTLogin(report, error); refreshSubscriptionUsage(); }
  } catch {
    if (session === state.session) renderChatGPTLogin(null);
  }
}
function closeChatGPTLoginStep() {
  clearTimeout(chatgptPollTimer);
  chatgptPollTimer = null;
  $("chatgpt-login-step").hidden = true;
  $("chatgpt-login-code").textContent = "";
  $("chatgpt-login-link").removeAttribute("href");
}
function pollChatGPTLogin(seconds) {
  const session = state.session;
  chatgptPollTimer = setTimeout(async () => {
    if (session !== state.session || $("chatgpt-login-step").hidden) return;
    try {
      const result = await api("/api/chatgpt/login/poll", { method: "POST" });
      if (result.status === "pending") { pollChatGPTLogin(seconds); return; }
      closeChatGPTLoginStep();
      await loadChatGPTLogin();
    } catch (err) {
      closeChatGPTLoginStep();
      await loadChatGPTLogin(err?.message || tr("Not signed in"));
    }
  }, seconds * 1000);
}
$("chatgpt-login-start").addEventListener("click", async () => {
  $("chatgpt-login-start").disabled = true;
  $("chatgpt-login-error").textContent = "";
  try {
    const info = await api("/api/chatgpt/login/start", { method: "POST" });
    $("chatgpt-login-link").href = info.verification_url;
    $("chatgpt-login-code").textContent = info.user_code;
    $("chatgpt-login-step").hidden = false;
    $("chatgpt-login-actions").hidden = true;
    pollChatGPTLogin(info.interval || 5);
  } catch (err) {
    $("chatgpt-login-error").textContent = err?.message || tr("Not signed in");
  } finally {
    $("chatgpt-login-start").disabled = false;
  }
});
$("chatgpt-login-cancel").addEventListener("click", async () => {
  closeChatGPTLoginStep();
  try { await api("/api/chatgpt/login/start", { method: "DELETE" }); } catch { /* nothing waits any more */ }
  loadChatGPTLogin();
});
$("chatgpt-login-signout").addEventListener("click", async () => {
  try { await api("/api/chatgpt/login", { method: "DELETE" }); } catch (err) { await loadChatGPTLogin(err?.message); return; }
  loadChatGPTLogin();
});
// ---- end ChatGPT subscription sign-in

async function loadConnections() {
  const session = state.session;
  $("connections-error").textContent = "";
  try {
    const servers = await api("/api/mcp");
    if (session !== state.session) return;
    state.mcpServers = servers;
    renderConnections();
  } catch (err) {
    if (session === state.session) $("connections-error").textContent = err.message;
  }
}

function renderConnections() {
  const servers = state.mcpServers;
  if (!servers.length) {
    $("connection-list").replaceChildren(
      Object.assign(document.createElement("li"), { className: "model-note", textContent: tr("No MCP servers are configured.") }),
    );
  } else {
    $("connection-list").replaceChildren(...servers.map(connectionItem));
  }
  $("connections-count").textContent = servers.length
    ? `(${servers.filter((server) => server.connected).length}/${servers.length})` : "";
  if (servers.some((server) => server.pending)) startConnectionsPoll();
  else stopConnectionsPoll();
}

function connectionItem(server) {
  const item = document.createElement("li");
  item.className = "connection";
  const status = server.pending ? "Waiting for sign-in…" : (server.connected ? "Connected" : "Not connected");
  const heading = document.createElement("div");
  heading.append(
    Object.assign(document.createElement("strong"), { textContent: server.name }),
    Object.assign(document.createElement("span"), {
      className: server.connected ? "mcp-status connected" : "mcp-status", textContent: ` ${tr(status)}`,
    }),
  );
  item.append(heading);
  if (server.description) {
    item.append(Object.assign(document.createElement("p"), { className: "model-note", textContent: server.description }));
  }
  if (server.error) {
    item.append(Object.assign(document.createElement("p"), {
      className: "error", textContent: tr("Sign-in failed: {error}", { error: server.error }),
    }));
  }
  if (server.pending && /^https?:\/\//.test(server.auth_url ?? "")) {
    item.append(Object.assign(document.createElement("a"), {
      href: server.auth_url, target: "_blank", rel: "noopener noreferrer", textContent: tr("Open sign-in page"),
    }));
  }
  if (server.connected) {
    const actions = document.createElement("div");
    actions.className = "agent-actions";
    const status = Object.assign(document.createElement("span"), { className: "model-note mcp-tools-status" });
    actions.append(mcpRefreshButton(server, status, null), status);
    item.append(actions);
  }
  if (server.auth_type === "token") {
    item.append(tokenConnection(server));
  } else if (server.requires_auth) {
    const actions = document.createElement("div");
    actions.className = "agent-actions";
    const connect = Object.assign(document.createElement("button"), {
      type: "button", textContent: tr(server.connected ? "Reconnect" : "Connect"), disabled: server.pending,
    });
    connect.addEventListener("click", () => changeConnection(server, "connect"));
    actions.append(connect);
    if (server.connected || server.pending) {
      const disconnect = Object.assign(document.createElement("button"), { type: "button", textContent: tr("Disconnect") });
      disconnect.addEventListener("click", () => confirmDisconnect(server));
      actions.append(disconnect);
    }
    item.append(actions);
  }
  return item;
}

// Servers reached over HTTP: the user pastes their own access token. It is sent once to
// RECALL, checked against the server and stored in the user's private folder; it is never
// shown again or put in a chat.
function tokenConnection(server) {
  const box = document.createElement("div");
  if (server.token_help) {
    box.append(Object.assign(document.createElement("p"), { className: "model-note", textContent: server.token_help }));
  }
  const form = document.createElement("form");
  form.className = "agent-actions mcp-token-form";
  const input = Object.assign(document.createElement("input"), {
    type: "password", autocomplete: "off", spellcheck: false, maxLength: 4096, required: true,
    placeholder: server.connected ? tr("Paste a new token to replace it") : (server.token_label || tr("Access token")),
  });
  input.setAttribute("aria-label", server.token_label || tr("Access token"));
  const save = Object.assign(document.createElement("button"), {
    type: "submit", textContent: tr(server.connected ? "Replace token" : "Connect"),
  });
  form.append(input, save);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const token = input.value.trim();
    input.value = "";
    if (token) changeConnection(server, "token", token);
  });
  box.append(form);
  if (server.connected) {
    const disconnect = Object.assign(document.createElement("button"), { type: "button", textContent: tr("Disconnect") });
    disconnect.addEventListener("click", () => confirmDisconnect(server));
    const actions = document.createElement("div");
    actions.className = "agent-actions";
    actions.append(disconnect);
    box.append(actions);
  }
  return box;
}

async function confirmDisconnect(server) {
  const session = state.session;
  const ok = await confirmDialog({
    title: tr("Disconnect"), message: tr("Disconnect {server}? Your stored credentials for it are deleted.", { server: server.name }),
    confirmLabel: tr("Disconnect"), danger: true,
  });
  if (ok && session === state.session) changeConnection(server, "disconnect");
}

async function changeConnection(server, action, token) {
  const session = state.session;
  $("connections-error").textContent = "";
  for (const button of $("connection-list").querySelectorAll("button")) button.disabled = true;
  try {
    const status = action === "token"
      ? await api(`/api/mcp/${server.id}/token`, { method: "PUT", body: JSON.stringify({ token }) })
      : await api(
        action === "connect" ? `/api/mcp/${server.id}/connect` : `/api/mcp/${server.id}/connection`,
        { method: action === "connect" ? "POST" : "DELETE" },
      );
    if (session !== state.session) return;
    state.mcpServers = state.mcpServers.map((item) => (item.id === status.id ? status : item));
    state.mcpTools.delete(status.id);
  } catch (err) {
    if (session === state.session) $("connections-error").textContent = err.message;
  }
  if (session === state.session) renderConnections();
}

function startConnectionsPoll() {
  if (state.connectionsPoll || !$("settings-dialog").open || $("connections").hidden) return;
  state.connectionsPoll = setInterval(loadConnections, 3000);
}

function stopConnectionsPoll() {
  clearInterval(state.connectionsPoll);
  state.connectionsPoll = null;
}
$("settings-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (state.settingsBusy || !state.settingsOriginal) return;
  const invalid = firstInvalidNumber($("settings-form"));
  if (invalid) {
    $("settings-error").textContent = tr("Fix the highlighted values before saving.");
    revealField(invalid);
    return;
  }
  const session = state.session;
  const changes = pendingSettings();
  const profilesChanged = profileDraftChanged();
  if (!Object.keys(changes).length && !profilesChanged) return;
  $("settings-error").textContent = "";
  try {
    // the model profiles live in their own file, so they are saved first and the form follows
    if (profilesChanged) {
      const issue = profileSaveIssue();
      if (issue) {
        $("settings-error").textContent = issue;
        return;
      }
      await saveModelProfiles();
      if (session !== state.session) return;
      if (profileUi.error) {
        $("settings-error").textContent = profileUi.error;
        return;
      }
    }
    if (Object.keys(changes).length) await savePreferences(changes);
    if (session !== state.session) return;
    fillSettings();
    $("settings-saved").textContent = tr("Saved");
    clearTimeout(settingsSavedTimer);
    settingsSavedTimer = setTimeout(() => { $("settings-saved").textContent = ""; }, 4000);
  } catch (err) {
    if (session === state.session) $("settings-error").textContent = err.message;
  }
});

globalThis.addEventListener("focus", async () => {
  if (!state.user || state.settingsBusy || $("settings-dialog").open) return;
  const session = state.session;
  try {
    await refreshPreferences();
  } catch (err) {
    if (session === state.session) addMessage("assistant").error(err);
  }
});

// the open chat is being read: clear the server's unread mark (a reply that ends while it is open is read too)
function markChatRead(agentId, chatId) {
  patchChatRows([{ agent_id: agentId, chat_id: chatId, unread: false }]);   // the dot goes at once; the next list reconciles
  api(`/api/agents/${encodeURIComponent(agentId)}/chats/${encodeURIComponent(chatId)}/read`, { method: "POST" }).catch(() => {});
}

// Applies dot patches (`{agent_id, chat_id, unread?, pending_approvals?, active?}`) to the rows already listed and redraws
// the list with no request. A chat not in the list is left to the refresh that follows every notice. Only these three fields
// are taken, so an unknown or odd patch from another server version changes nothing else.
function patchChatRows(rows) {
  const chats = state.navChats;
  if (!Array.isArray(chats) || !Array.isArray(rows) || !rows.length) return;
  let changed = false;
  const next = chats.map((chat) => {
    const row = rows.find((r) => r?.agent_id === chat.agent_id && r?.chat_id === chat.id);
    if (!row) return chat;
    const patch = {};
    if (typeof row.unread === "boolean" && row.unread !== Boolean(chat.unread)) patch.unread = row.unread;
    if (Number.isInteger(row.pending_approvals) && row.pending_approvals >= 0 && row.pending_approvals !== chat.pending_approvals) patch.pending_approvals = row.pending_approvals;
    if (typeof row.active === "boolean" && row.active !== Boolean(chat.active)) patch.active = row.active;
    if (!Object.keys(patch).length) return chat;
    changed = true;
    return { ...chat, ...patch };
  });
  if (changed) renderChatList(next);
}

// The side panel is collapsed on a phone, so the row dots are out of sight: the menu buttons repeat the strongest one
// (a command waits for approval, or an answer is unread) from the chats other than the open one.
// Pending shared-agent invitations add a dot too. Called without chats it reuses the last list.
function paintNavAttention(chats = state.navChats ?? []) {
  state.navChats = chats;
  const others = chats.filter((chat) => !(chat.id === state.chatId && chat.agent_id === state.agentId));
  const chatLevel = others.some((chat) => chat.pending_approvals > 0) ? "approval" : others.some((chat) => chat.unread && !chat.hidden) ? "ready" : "";
  const level = navAttentionLevel(chatLevel, state.invitations?.pending_count ?? 0);
  for (const button of document.querySelectorAll(".nav-toggle")) {
    if (level) button.dataset.attention = level;
    else delete button.dataset.attention;
  }
  // With the panel open the menu button stays quiet (CSS); on the Agents tab the Chats tab carries the chat dot instead.
  const chatsTab = $("tab-chats");
  if (chatLevel && state.tab === "agents") chatsTab.dataset.attention = chatLevel;
  else delete chatsTab.dataset.attention;
}

// The chat list with the user's chosen limit; the server keeps chats needing attention beyond it and says the total.
async function fetchChatList() {
  let total = null;
  let dreamsRev = null;
  const chats = await api(`/api/chats${chatListQuery(state.chatId, state.showHiddenChats, state.chatLimit, PAGE_ID)}`, {
    onResponse: (res) => { total = Number(res.headers?.get("X-Total-Chats")); dreamsRev = res.headers?.get("X-Dreams-Rev"); },
    signal: AbortSignal.timeout(POLL_TIMEOUT_MS),
  });
  state.chatTotal = Number.isFinite(total) && total > 0 ? total : chats.length;
  if (dreamsRev && !IS_PANE) refreshDreams(dreamsRev);
  return chats;
}

// ---- dreams in the footer strip (left of the usage selector): running sessions and what is left until the next one.
// The chat list poll carries a short digest (header X-Dreams-Rev); GET /api/dreams is fetched only when it changes.
// Pure: the response as a list of {agent_id, agent_name, avatar, running, trigger, next_run, left, every}.
function parseDreams(items) {
  return Array.isArray(items) ? items.filter((item) => item && typeof item.agent_id === "string") : [];
}

let dreamsRevSeen = null;
// One /api/dreams request at a time: a call that finds one in flight for this session only records the newest digest, and
// when the request lands that digest is fetched once if it differs. A failure is not retried here: the next poll asks again.
let dreamsFlight = null;
let dreamsWanted = null;
function refreshDreams(rev) {
  const session = state.session;
  if (dreamsFlight?.session === session) {
    dreamsWanted = rev;   // also when it equals the last digest drawn: the flight may be fetching a different one
    return dreamsFlight.promise;
  }
  if (rev === dreamsRevSeen) { renderRunningDreams(dreamItems); return Promise.resolve(); }  // same data: only the "in 3 h" texts may age
  dreamsWanted = null;
  const flight = { session, promise: null };
  flight.promise = fetchDreams(session, rev).finally(() => { if (dreamsFlight === flight) dreamsFlight = null; });
  dreamsFlight = flight;
  return flight.promise;
}

async function fetchDreams(session, rev) {
  for (;;) {
    try {
      const items = parseDreams(await api("/api/dreams", { signal: AbortSignal.timeout(POLL_TIMEOUT_MS) }));
      if (session !== state.session) return;
      renderRunningDreams(items);
      dreamsRevSeen = rev;
    } catch (err) { console.error(err); return; }
    const next = dreamsWanted;
    dreamsWanted = null;
    if (next === null || next === rev) return;
    rev = next;
  }
}

// the address of a dream session in the Agents view
function dreamSessionHash(item) {
  return `#agents/${encodeURIComponent(item.agent_id)}/dreams/${encodeURIComponent(item.running.session_id)}`;
}

// Pure: what is left until the agent's next automatic dream, e.g. "12 chats left", "in 3 h", "" when nothing is scheduled
function dreamRemaining(item, nowMs) {
  if (item.trigger === "chats") return tr("{count} chats left", { count: item.left });
  if (item.trigger === "messages") return tr("{count} messages left", { count: item.left });
  if (!item.next_run) return "";
  const minutes = Math.max(0, Math.ceil((Date.parse(item.next_run) - nowMs) / 60000));
  if (minutes < 1) return tr("any moment now");
  if (minutes < 60) return tr("in {n} min", { n: minutes });
  if (minutes < 2880) return tr("in {n} h", { n: Math.round(minutes / 60) });
  return tr("in {n} d", { n: Math.round(minutes / 1440) });
}

// Pure: the agents the indicator lists. Every agent that can dream is listed; a hidden one only when the user asked for
// hidden agents, or while a dream of it runs. Visible agents first, hidden ones last (each group keeps the server's order).
function listedDreams(items, showHidden) {
  const listed = items.filter((item) => !item.hidden || showHidden || item.running);
  return [...listed.filter((item) => !item.hidden), ...listed.filter((item) => item.hidden)];
}

// Pure: the one-line summary of the listed agents (the collapsed label on wide screens, the popover's title everywhere)
function dreamSummary(listed, nowMs) {
  const running = listed.filter((item) => item.running);
  if (running.length) return running.length === 1 ? tr("Dreaming: {agent}", { agent: running[0].agent_name }) : tr("{count} dreaming", { count: running.length });
  const left = listed.length === 1 ? dreamRemaining(listed[0], nowMs) : "";
  return left ? `${listed[0].agent_name}: ${left}` : tr("Dreams");
}

// Pure: the second line of a row: what happens next (or "Dreaming…") and how many chats the next dream will review
function dreamRowText(item, nowMs) {
  const state = item.running ? (item.running.cancelling ? tr("Stopping the dream…") : tr("Dreaming…")) : dreamRemaining(item, nowMs) || tr("manual");
  return item.running ? state : `${state} · ${tr("{count} to review", { count: item.pending ?? 0 })}`;
}

const dreamsShowHidden = () => state.preferences?.dreams_show_hidden === true;
let dreamsKey = "";
let dreamItems = [];
function renderRunningDreams(items) {
  dreamItems = items;
  const holder = $("dream-running");
  const now = Date.now();
  const showHidden = dreamsShowHidden();
  const listed = listedDreams(items, showHidden);
  const key = JSON.stringify([showHidden, items.some((item) => item.hidden), listed.map((item) => [item.agent_id, item.agent_name, item.avatar?.version ?? "", item.avatar?.style ?? "", item.running?.session_id ?? "", item.running?.cancelling ?? "", item.pending ?? 0, dreamRowText(item, now)])]);
  if (key === dreamsKey) return;  // unchanged: leave the DOM (and a focused button) alone
  dreamsKey = key;
  holder.hidden = items.length === 0;   // an agent that cannot dream and none running: nothing to show
  $("dream-running-icon").querySelector("svg")?.remove();
  $("dream-running-icon").insertAdjacentHTML("afterbegin", ICONS.moon);
  $("dream-running-dot").hidden = !listed.some((item) => item.running);
  const summary = dreamSummary(listed, now);
  $("dream-running-label").textContent = summary;
  $("dream-running-toggle").title = summary;
  $("dream-running-toggle").setAttribute("aria-label", summary);
  const head = element("div", { className: "dream-running-head" }, element("span", { className: "dream-running-title", textContent: summary }));
  if (items.some((item) => item.hidden)) {   // the same eye as the hidden agents of the side panel: open = hidden agents are shown
    const toggle = element("button", { type: "button", className: "icon-btn dream-running-hidden", title: tr(`${showHidden ? "Hide" : "Show"} hidden agents`) });
    toggle.setAttribute("aria-label", toggle.title);
    toggle.setAttribute("aria-pressed", String(showHidden));
    toggle.classList.toggle("active", showHidden);
    toggle.innerHTML = showHidden ? ICONS.eye : ICONS.eyeOff;
    toggle.addEventListener("click", toggleDreamsHidden);
    head.append(toggle);
  }
  const firstHidden = listed.findIndex((item) => item.hidden);   // a thin line and a muted label before the hidden group (only when one is listed)
  const rows = listed.map((item) => {
    const avatar = element("span", { className: "automation-avatar", title: item.agent_name });   // the automations panel's round picture, drawn by the same helper
    avatar.setAttribute("aria-hidden", "true");
    renderAvatar(avatar, item.avatar, item.agent_name);
    const state = dreamRowText(item, now);
    const text = element("span", { className: "dream-running-text" },
      element("span", { className: "dream-running-name", textContent: item.agent_name, title: item.agent_name }),
      element("span", { className: item.running ? "dream-running-state running" : "dream-running-state", textContent: state }));
    const actions = element("span", { className: "dream-running-actions" });   // one column on the right: the same width on every row
    const row = element("div", { className: "dream-running-row" }, avatar, text, actions);
    const button = (title, label, icon, onClick, disabled = false) => {
      const node = element("button", { type: "button", className: "icon-btn automation-action", title, disabled });
      node.setAttribute("aria-label", label);
      node.innerHTML = icon;
      node.addEventListener("click", onClick);
      return node;
    };
    if (item.running) {
      actions.append(
        button(tr("Open the dream session"), tr("Open the dream session of {agent}", { agent: item.agent_name }), ICONS.open,
          () => { $("dream-running-body").hidden = true; location.hash = dreamSessionHash(item); }),
        button(tr("Stop the dream"), tr("Stop the dream of {agent}", { agent: item.agent_name }), ICONS.stop, () => stopRunningDream(item), Boolean(item.running.cancelling)));
    } else {
      actions.append(button(tr("Start dream"), tr("Start a dream of {agent}", { agent: item.agent_name }), ICONS.play,
        () => startRunningDream(item, text.lastChild)));
    }
    return row;
  });
  if (firstHidden >= 0) rows.splice(firstHidden, 0, element("div", { className: "dream-running-sep", role: "separator", textContent: tr("Hidden") }));
  $("dream-running-body").replaceChildren(head, ...rows);
}

// The choice lives in the user's preferences (synced across devices, like the other display choices); a failed save is undone
async function toggleDreamsHidden() {
  const next = !dreamsShowHidden();
  const preferences = state.preferences;
  if (!preferences) return;
  preferences.dreams_show_hidden = next;
  renderRunningDreams(dreamItems);
  try {
    await api("/api/preferences", { method: "PATCH", body: JSON.stringify({ dreams_show_hidden: next }) });
  } catch (err) {
    console.error(err);
    preferences.dreams_show_hidden = !next;
    renderRunningDreams(dreamItems);
  }
}

// A floating panel closes on a press outside it (capture phase, so a handler that stops the event or
// re-renders its target cannot keep it open) and when focus moves into an iframe (split view, PDF preview),
// whose clicks never reach this document.
// Calls fn once focus left this document for somewhere else in the app: an iframe inside it (single chat with a
// PDF preview) or, when this chat is a split-view pane, the owner page or a sibling pane. Switching to another
// app or tab does not count (nothing in the app has focus then).
function onFocusLeavesDocument(fn) {
  window.addEventListener("blur", () => setTimeout(() => {
    let moved = document.activeElement?.tagName === "IFRAME";
    if (!moved && window.parent && window.parent !== window) {
      try { moved = window.parent.document.hasFocus(); } catch { moved = false; }
    }
    if (moved) fn();
  }, 0));
}

function closeOnOutsidePress(box, isOpen, close) {
  const outside = (event) => {
    if (!isOpen()) return;
    const path = event.composedPath?.() ?? [];
    if (path.includes(box) || box.contains(event.target)) return;
    close();
  };
  document.addEventListener("pointerdown", outside, true);
  onFocusLeavesDocument(() => { if (isOpen()) close(); });
}

$("dream-running-toggle").addEventListener("click", () => {
  const body = $("dream-running-body");
  body.hidden = !body.hidden;
  $("dream-running-toggle").setAttribute("aria-expanded", String(!body.hidden));
});
closeOnOutsidePress($("dream-running"), () => !$("dream-running-body").hidden, () => {
  $("dream-running-body").hidden = true;
  $("dream-running-toggle").setAttribute("aria-expanded", "false");
});

// The manual start of the Dream panel (POST dream/start, no confirmation there): same answers, shown in the row's second line.
async function startRunningDream(item, line) {
  line.textContent = "";
  try {
    const result = await api(`/api/agents/${encodeURIComponent(item.agent_id)}/dream/start`, { method: "POST" });
    line.textContent = {
      started: tr("Dream session started."),
      started_nothing_pending: tr("Nothing is pending; starting a dream session anyway."),
      already_running: tr("A dream session is already running for this agent."),
    }[result.status] ?? result.status;
  } catch (err) {
    console.error(err);
    line.textContent = err.message;
  }
  dreamsRevSeen = null;   // the next poll refetches: a started dream shows as running, its counters are back to zero
  refreshChats().catch(() => {});
}

async function stopRunningDream(item) {
  if (!(await confirmDialog({
    title: tr("Cancel dream session"), message: tr("Cancel the running dream session? A tool call in progress finishes first; chats it has not marked reviewed stay pending."),
    confirmLabel: tr("Cancel session"), cancelLabel: tr("Keep running"), danger: true,
  }))) return;
  try {
    await api(`/api/agents/${encodeURIComponent(item.agent_id)}/dream/cancel`, { method: "POST" });
  } catch (err) {
    console.error(err);
  }
  refreshChats().catch(() => {});
}

// One list request at a time: a poll that finds one in flight shares it (a slow server must not pile requests up), and one
// asked for while it runs gets a single follow-up so the change that triggered it is not missed.
let chatListFlight = null;
let chatListAgain = false;
function refreshChats() {
  if (!state.user) return Promise.resolve();
  if (chatListFlight) {
    chatListAgain = true;
    return chatListFlight;
  }
  chatListFlight = refreshChatsNow().finally(() => {
    chatListFlight = null;
    if (chatListAgain) { chatListAgain = false; refreshChats().catch(() => {}); }
  });
  return chatListFlight;
}

async function refreshChatsNow() {
  if (!state.user) return;
  const session = state.session;
  const chats = await fetchChatList();
  if (session !== state.session) return;
  notifyScan(chats);
  renderChatHeader(chats.find((chat) => chat.id === state.chatId && chat.agent_id === state.agentId) ?? state.chatInfo);
  renderChatList(chats);
}

// Draws the sidebar list from `chats` with no request: refreshChats feeds it the server's list, and the actions that
// change the list (new chat, delete, a reply that ends) feed it the list they expect, so the row moves at once and the
// next refresh only reconciles.
function renderChatList(chats) {
  paintNavAttention(chats);
  // a row is being renamed: redrawing the list would destroy the input and drop the edit. Leave the list as it is;
  // saveChatTitle refreshes it as soon as the edit ends (Enter, Escape or leaving the field).
  if (document.querySelector("#chat-list .rename-input")) return;
  const list = $("chat-list");
  let section = null;
  list.replaceChildren(
    ...chats.flatMap((chat) => {
      const items = [];
      const label = chatSection(chat.updated);
      if (label !== section) {
        section = label;
        const heading = document.createElement("li");
        heading.className = "chat-section";
        heading.setAttribute("role", "presentation");
        heading.textContent = tr(label);
        items.push(heading);
      }
      const li = document.createElement("li");
      li.classList.toggle("active", chat.id === state.chatId && chat.agent_id === state.agentId);
      const generating = isGenerating(chat.agent_id, chat.id) || chatWorking(chat);
      li.dataset.active = String(chatWorking(chat));  // read back by updateBusy between polls
      li.classList.toggle("generating", generating);
      // dot before the title: blinking while the agent works, fixed when it waits for you (approval) or its answer is unread
      const here = chat.id === state.chatId && chat.agent_id === state.agentId;
      const dot = chat.pending_approvals > 0 && !here ? "approval"
        : chat.unread && !chat.hidden && !here ? "ready" : generating ? "working" : "";
      if (dot) li.dataset.dot = dot;
      const meta = document.createElement("div");
      meta.className = "chat-meta";
      const title = document.createElement("span");
      title.className = "title" + (chat.title ? "" : " empty");
      title.textContent = chat.title || tr("New chat");
      li.title = chat.title || "";  // the full title as a tooltip when the row cuts it
      const agent = document.createElement("span");
      agent.className = "chat-agent";
      agent.textContent = chat.agent_name;
      if (chat.shared) agent.append(" ", sharedTag());
      if (chat.origin === "automation") agent.append(" ", automationTag());  // like the shared tag: next to the agent name
      const used = document.createElement("span");
      used.className = "chat-time";
      used.textContent = formatChatTime(chat.updated, new Date(), timeStyle());
      const sub = document.createElement("div");
      sub.className = "chat-sub";
      sub.append(agent, used);
      meta.append(title, sub);
      const del = document.createElement("button");
      del.className = "del";
      del.innerHTML = ICONS.trash;
      del.title = "Delete chat";
      del.disabled = generating || state.modelBusy;
      del.dataset.agent = chat.agent_id;
      del.dataset.chat = chat.id;
      del.addEventListener("click", (e) => {
        e.stopPropagation();
        deleteChat(chat);
      });
      if (chat.hidden) {
        const badge = document.createElement("span");
        badge.className = "chat-badge chat-hidden";
        badge.innerHTML = ICONS.eyeOff;
        badge.title = tr("Hidden chat");
        li.append(badge);
      }
      if (chat.disposable) {
        const badge = document.createElement("span");
        badge.className = "chat-badge";
        badge.innerHTML = ICONS.clock;
        badge.title = tr("Disposable chat, deleted on {date}", { date: expiryDate(chat.expires_at) });
        li.append(badge);
      }
      li.append(meta);
      const actions = document.createElement("span");
      actions.className = "chat-actions";  // rename above delete: a narrow column instead of two buttons side by side
      // empty chats are pruned, so only chats with messages can keep a title
      if (chat.turns > 0) {
        const rename = document.createElement("button");
        rename.className = "chat-action rename";
        rename.innerHTML = ICONS.pencil;
        rename.title = tr("Rename chat");
        rename.addEventListener("click", (e) => {
          e.stopPropagation();
          startRenameChat(chat, title);
        });
        title.addEventListener("dblclick", (e) => {
          e.stopPropagation();
          startRenameChat(chat, title);
        });
        actions.append(rename);
      }
      actions.append(del);
      li.append(actions);
      li.addEventListener("click", async () => {
        if (state.modelBusy || state.settingsBusy) return;
        switchClickAt = typeof performance !== "undefined" ? performance.now() : null;
        highlightChat(chat.agent_id, chat.id);  // at once: the list is redrawn only after the chat and a second request
        try {
          await openChatFromList(chat);
        } catch (err) {
          highlightChat(state.agentId, state.chatId);  // it did not open: the list goes back to the chat that is
          throw err;
        }
      });
      items.push(li);
      return items;
    })
  );
  const bar = chatLimitBar(chats.length, state.chatTotal, state.chatLimit);
  if (bar) list.append(bar);
  globalThis.SplitView?.decorate?.();
}

// The bar at the end of the sidebar list: how many chats show of all, and buttons to bring in more.
function chatLimitBar(shown, total, limit) {
  const remaining = total - shown;
  if (!limit || remaining <= 0) return null;
  const bar = document.createElement("li");
  bar.className = "history-bar chat-limit-bar";
  bar.setAttribute("role", "presentation");
  const label = document.createElement("span");
  label.textContent = tr("{shown} of {total} chats", { shown, total });
  const more = document.createElement("button");
  more.type = "button";
  more.textContent = tr("Load {count} more", { count: Math.min(CHAT_LIST_MORE, remaining) });
  more.addEventListener("click", () => setChatLimit(Math.max(limit, shown) + CHAT_LIST_MORE));
  bar.append(label, more);
  if (remaining > CHAT_LIST_MORE) {
    const all = document.createElement("button");
    all.type = "button";
    all.textContent = tr("All");
    all.addEventListener("click", () => setChatLimit(total));
    bar.append(all);
  }
  return bar;
}

async function setChatLimit(limit) {
  state.chatLimit = limit;
  try { await refreshChats(); } catch { /* the next poll tries again */ }
}

// Marks one chat of the sidebar as the open one without redrawing the list (a click shows at once, before the chat loads).
// The open chat shows no unread or approval dot. Returns whether the list has that chat.
function highlightChat(agentId, chatId) {
  let found = false;
  for (const li of $("chat-list").children) {
    const del = li.querySelector(".del");
    if (!del) continue;
    const here = del.dataset.agent === agentId && del.dataset.chat === chatId;
    li.classList.toggle("active", here);
    if (here) {
      found = true;
      if (li.dataset.dot && li.dataset.dot !== "working") delete li.dataset.dot;
    }
  }
  return found;
}

// "HH:MM" for a chat used today, "YYYY-MM-DD HH:MM" otherwise (24 h, local time); "" for a missing or invalid time.
function formatChatTime(iso, now = new Date(), style = {}) {
  const when = new Date(iso);
  if (!iso || Number.isNaN(when.getTime())) return "";
  const two = (n) => String(n).padStart(2, "0");
  let clock = `${two(when.getHours())}:${two(when.getMinutes())}`;
  if (style.time === "12h") clock = `${when.getHours() % 12 || 12}:${two(when.getMinutes())} ${when.getHours() < 12 ? "AM" : "PM"}`;
  const sameDay = when.getFullYear() === now.getFullYear() && when.getMonth() === now.getMonth() && when.getDate() === now.getDate();
  if (sameDay) return clock;
  const parts = { d: two(when.getDate()), m: two(when.getMonth() + 1), y: String(when.getFullYear()) };
  const order = style.order === "mdy" ? ["m", "d", "y"] : style.order === "ymd" ? ["y", "m", "d"] : ["d", "m", "y"];
  const thisYear = when.getFullYear() === now.getFullYear();
  const day = order.filter((key) => !(thisYear && key === "y")).map((key) => parts[key]).join(style.order === "ymd" ? "-" : "/");  // the year only when it is not this one
  return `${day} ${clock}`;
}

// the date group a chat belongs to in the sidebar, from the day of its last activity (local time)
function chatSection(updated) {
  const when = new Date(updated);
  if (Number.isNaN(when.getTime())) return "Older";
  const startOfDay = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());
  const days = Math.round((startOfDay(new Date()) - startOfDay(when)) / 86400000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days <= 7) return "Previous 7 days";
  if (days <= 30) return "Previous 30 days";
  return "Older";
}

// Saves a new title through the same endpoint for the sidebar and the header, then redraws both.
// The new title shows at once in the header; the list is redrawn in the background once the server has it.
async function saveChatTitle(chat, value) {
  const session = state.session;
  const open = () => state.chatId === chat.id && state.agentId === chat.agent_id;
  try {
    if (value && value !== chat.title) {
      if (open() && headerChat) renderChatHeader({ ...headerChat, title: value });
      const saved = await api(`/api/agents/${chat.agent_id}/chats/${chat.id}/title`, {
        method: "PUT", body: JSON.stringify({ title: value }),
      });
      if (session === state.session && open() && saved) {
        state.chatInfo = { ...(state.chatInfo ?? {}), ...saved };
        renderChatHeader(state.chatInfo);
      }
    }
  } catch (err) {
    if (session === state.session) {
      if (open()) renderChatHeader(state.chatInfo);  // the old title is back
      addMessage("assistant").error(err);
    }
  }
  if (session === state.session) refreshChats().catch(() => {});
}

// ---- the open chat's name in the header (desktop): shows the title, edited in place like in the sidebar
let headerChat = null;  // the open chat as the list or the chat itself describes it: { agent_id, id, title, turns }
const chatTitleInput = () => $("chat-title-input");
const CHAT_TITLE_SHORT = 12;   // up to this many characters the agent's name still fits beside the title on a phone
function renderChatHeader(chat) {
  headerChat = chat && state.chatId && chat.id === state.chatId ? { agent_id: state.agentId, ...chat } : null;
  $("chat-title-wrap").hidden = !headerChat;
  if (!headerChat) $("model-bar").classList.remove("title-long");
  if (!headerChat || !chatTitleInput().hidden) return;  // nothing open, or being edited: the input keeps its text
  const text = headerChat.title || tr("New chat");
  $("chat-title-text").textContent = text;
  $("chat-title-text").classList.toggle("empty", !headerChat.title);
  $("model-bar").classList.toggle("title-long", text.length > CHAT_TITLE_SHORT);   // phones: a long title takes the room of the agent's name
  $("chat-title").title = headerChat.turns > 0 && headerChat.title ? `${headerChat.title}\n${tr("Rename chat")}` : headerChat.turns > 0 ? tr("Rename chat") : text;
  $("chat-title").disabled = !(headerChat.turns > 0);
  $("chat-title-edit").innerHTML = headerChat.turns > 0 ? ICONS.pencil : "";
  measureChatTitle();
}
// In a chat pane or a compact header the title is one line (CSS); wider than its room, it slides like the composer hint.
function measureChatTitle() {
  const text = $("chat-title-text");
  if (!text) return;
  const reduced = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  // scrollWidth also counts the overflow while it slides, so the class stays put: removing it would restart the animation on every poll
  const oneLine = typeof getComputedStyle === "function" && getComputedStyle(text).whiteSpace === "nowrap";   // the wide header wraps to two lines instead
  const shift = oneLine ? hintShift(text.scrollWidth, text.clientWidth, reduced) : 0;
  if (!shift) { text.classList.remove("scrolling"); return; }
  const duration = `${hintDuration(shift)}s`;
  if (text.classList.contains("scrolling") && text.style.getPropertyValue("--hint-shift") === `${shift}px` && text.style.getPropertyValue("--hint-duration") === duration) return;
  text.style.setProperty("--hint-shift", `${shift}px`);
  text.style.setProperty("--hint-duration", duration);
  text.classList.add("scrolling");
}
if (typeof ResizeObserver !== "undefined" && typeof document !== "undefined" && document.getElementById("chat-title-wrap")) {
  new ResizeObserver(measureChatTitle).observe(document.getElementById("chat-title-wrap"));
}

function startHeaderRename() {
  const chat = headerChat;
  const input = chatTitleInput();
  if (!chat || !chat.turns || !input.hidden) return;
  input.value = chat.title;
  input.setAttribute("aria-label", tr("Rename chat"));
  $("chat-title").hidden = true;
  input.hidden = false;
  input.focus();
  input.select();
  let finished = false;
  const finish = async (save) => {
    if (finished) return;
    finished = true;
    input.removeEventListener("keydown", onKey);
    input.removeEventListener("blur", onBlur);
    const value = input.value.trim();
    input.hidden = true;
    $("chat-title").hidden = false;
    renderChatHeader(headerChat);
    if (save && value) await saveChatTitle(chat, value);  // empty: the old title stays
    if (document.activeElement === document.body) $("chat-title").focus();
  };
  const onKey = (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      finish(true);
    } else if (e.key === "Escape") {
      e.preventDefault();
      finish(false);
    }
  };
  const onBlur = () => finish(true);
  input.addEventListener("keydown", onKey);
  input.addEventListener("blur", onBlur);
}
$("chat-title").addEventListener("click", startHeaderRename);

function startRenameChat(chat, title) {
  const input = document.createElement("input");
  input.className = "rename-input";
  input.value = chat.title;
  input.maxLength = 60;
  input.setAttribute("aria-label", tr("Rename chat"));
  let finished = false;
  const finish = async (save) => {
    if (finished) return;
    finished = true;
    const value = input.value.trim();
    // the row shows the new title at once, not after the save and a redraw of the list
    title.textContent = (save && value) || chat.title || tr("New chat");
    input.replaceWith(title);
    await saveChatTitle(chat, save ? value : "");
  };
  input.addEventListener("click", (e) => e.stopPropagation());
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      finish(true);
    } else if (e.key === "Escape") {
      finish(false);
    }
  });
  input.addEventListener("blur", () => finish(true));
  title.replaceWith(input);
  input.focus();
  input.select();
}

async function newChat({ disposable = false } = {}) {
  if (state.modelBusy || state.settingsBusy || !state.user) return false;
  const endLoading = beginLoading();
  try {
    return await newChatNow({ disposable });
  } finally {
    endLoading();
  }
}

async function newChatNow({ disposable }) {
  const session = state.session;
  try {
    const made = await createNewChat({ disposable });
    if (!made) return false;
    const { chat } = made;
    // creating a chat discards the previous empty one; stop requesting its state while opening the new one
    state.chatId = null;
    state.reasoningEffort = null;
    state.approvalMode = null;
    state.compaction = null;
    await openChat(chat.id);
    return state.chatId === chat.id;
  } catch (err) {
    if (session === state.session) addMessage("assistant").error(err);
    return false;
  }
}

// Creates a chat for the agent of the preferences and shows its row in the sidebar, without opening it. Returns
// { chat, agentId }, or null when nothing was created (busy, no agent, another session); API errors are thrown.
async function createNewChat({ disposable, page = null }) {
  const session = state.session;
  // `page` leases the new chat to that page id in the same request (see createChatForPane)
  const body = { ...(disposable ? { disposable: true } : {}), ...(page ? { page } : {}) };
  const create = (agentId) => api(`/api/agents/${encodeURIComponent(agentId)}/chats`, {
    method: "POST", ...(Object.keys(body).length ? { body: JSON.stringify(body) } : {}),
  });
  // the preferences say which agent a new chat is for; the chat is created for the agent already open at the same time
  // (the usual case), and only when they disagree is it made again for the right one. The chat's models arrive with the
  // chat itself, so the preferences do not ask for them here.
  const wanted = state.agentId;
  const creating = wanted ? create(wanted) : null;
  creating?.catch(() => {});  // its error is handled by the caller, where it is awaited
  const preferences = await refreshPreferences({ models: false });
  if (session !== state.session || state.modelBusy || state.settingsBusy) return null;
  if (!preferences.agent_id) {
    renderNoAgents();
    return null;
  }
  let chat = null;
  if (creating && preferences.agent_id === wanted) {
    chat = await creating;
  } else {
    await selectAgent(preferences.agent_id);
    chat = await create(state.agentId);
  }
  const agentId = state.agentId;
  if (session !== state.session || agentId !== preferences.agent_id) return null;
  // the new row shows now, without waiting for the chat to open and the list to be requested again
  addChatRow(chat, agentId);
  return { chat, agentId };
}

// A "New chat" button dropped on the split view: the chat is created but not opened here (a pane opens it). Its pane has not
// loaded yet and an empty chat is pruned by any list that does not name it, so the create request itself leases it to an
// id of this page's own (`page`) until the pane's polls take over: one request, no list in between. Returns
// { agentId, chatId } or null; errors show in the chat view.
async function createChatForPane({ disposable = false } = {}) {
  if (state.modelBusy || state.settingsBusy || !state.user) return null;
  const session = state.session;
  const endLoading = beginLoading();
  try {
    const made = await createNewChat({ disposable, page: `${PAGE_ID}-new` });
    if (!made) return null;
    return { agentId: made.agentId, chatId: made.chat.id };
  } catch (err) {
    if (session === state.session) addMessage("assistant").error(err);
    return null;
  } finally {
    endLoading();
  }
}

// Puts a chat the server just created at the top of the sidebar (it has no messages yet, so the empty ones before it go).
function addChatRow(chat, agentId) {
  const agent = state.user?.agents?.find((a) => a.id === agentId);
  const row = {
    turns: 0, title: "", unread: false, pending_approvals: 0, ...chat, agent_id: agentId, agent_name: agent?.name ?? agentId,
    updated: chat.updated ?? new Date().toISOString(),
  };
  const kept = (state.navChats ?? []).filter((c) => c.turns > 0 || c.unread || c.pending_approvals > 0 || c.active);
  renderChatList([row, ...kept]);
}

// A reply ended in this tab: the sidebar row leaves "working" (and, when the chat is not the open one, shows "ready") before
// the list is requested again.
function finishChatRow(agentId, chatId, unread) {
  const chats = state.navChats ?? [];
  if (!chats.some((c) => c.id === chatId && c.agent_id === agentId)) return;
  renderChatList(chats.map((c) => (c.id === chatId && c.agent_id === agentId ? { ...c, active: false, unread: c.unread || unread } : c)));
}

function renderShowHiddenButton() {
  const b = $("show-hidden");
  const on = state.tab === "agents" ? state.showHiddenAgents : state.showHiddenChats;
  const what = state.tab === "agents" ? "agents" : "chats";
  b.setAttribute("aria-pressed", on ? "true" : "false");
  b.classList.toggle("active", on);
  b.innerHTML = on ? ICONS.eye : ICONS.eyeOff; // open eye: hidden items are shown; crossed eye: they are left out
  b.title = tr(`${on ? "Hide" : "Show"} hidden ${what}`);
  b.setAttribute("aria-label", b.title);
}
$("show-hidden").addEventListener("click", () => {
  if (state.tab === "agents") {
    state.showHiddenAgents = !state.showHiddenAgents;
    writeShowHidden(localStorage, "showHiddenAgents", state.showHiddenAgents);
    renderShowHiddenButton();
    renderAgentList();
    return;
  }
  state.showHiddenChats = !state.showHiddenChats;
  writeShowHidden(localStorage, "showHiddenChats", state.showHiddenChats);
  renderShowHiddenButton();
  return refreshChats();
});

$("new-chat").addEventListener("click", () => newChat());
$("new-disposable-chat").addEventListener("click", () => newChat({ disposable: true }));

// the date a disposable chat is deleted on, in the browser's locale
function expiryDate(iso) {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" });
}

// what the open chat shows about being disposable: the banner (disposable chats) or the small action (normal chats)
function disposableView(chat) {
  if (!chat) return { banner: null, canMakeDisposable: false };
  if (!chat.disposable) return { banner: null, canMakeDisposable: true };
  return {
    banner: tr("Disposable chat: it will be deleted on {date} and nothing here will be saved to the agent's memory.", { date: expiryDate(chat.expires_at) }),
    canMakeDisposable: false,
  };
}

function renderDisposable() {
  renderLinked();
  const chat = state.chatId && state.chatInfo?.id === state.chatId ? state.chatInfo : null;
  const view = disposableView(chat);
  $("disposable-banner").hidden = view.banner === null;
  $("disposable-banner-text").textContent = view.banner ?? "";
  $("disposable-convert").textContent = tr("Make it a normal chat");
  $("chat-make-disposable").hidden = !view.canMakeDisposable;
  $("chat-make-disposable-text").textContent = tr("Make it disposable");
  $("chat-make-disposable").title = tr("Make it disposable");
  $("chat-make-disposable").setAttribute("aria-label", tr("Make it disposable"));
  const locked = state.busy || state.modelBusy;
  $("disposable-convert").disabled = locked;
  $("chat-make-disposable").disabled = locked;
}

// ---- linked chat: a chat an @mention opened says which chat it answers and offers to show it in the chat lists
// Pure: what the header offers for the open chat. `linked_from` comes from the server ({agent_name, exists, ...}).
function linkedView(chat) {
  const from = chat?.linked_from;
  if (!from) return { linked: null, canMakeVisible: false };
  return { linked: { name: from.agent_name || from.agent_id, exists: from.exists !== false }, canMakeVisible: Boolean(chat.hidden) };
}
// ---- end linked chat

function renderLinked() {
  const chat = state.chatId && state.chatInfo?.id === state.chatId ? state.chatInfo : null;
  const view = linkedView(chat);
  $("chat-linked").hidden = !view.linked;
  if (view.linked) {
    const label = tr("Linked · {agent}", { agent: view.linked.name });
    $("chat-linked-text").textContent = label;
    $("chat-linked").classList.toggle("missing", !view.linked.exists);
    $("chat-linked").title = view.linked.exists ? tr("Go to the chat that called this one") : tr("The chat that called this one was deleted");
    $("chat-linked").setAttribute("aria-label", $("chat-linked").title);
  }
  $("chat-make-visible").hidden = !view.canMakeVisible;
  $("chat-make-visible-text").textContent = tr("Make it visible");
  $("chat-make-visible").title = tr("Show this chat in the chat list");
  $("chat-make-visible").setAttribute("aria-label", tr("Show this chat in the chat list"));
  $("chat-make-visible").disabled = state.busy || state.modelBusy;
}

async function makeChatVisible() {
  if (!state.chatId || state.busy || state.modelBusy) return;
  const session = state.session, agentId = state.agentId, chatId = state.chatId;
  try {
    const chat = await api(chatsUrl(`/${chatId}/hidden`), { method: "POST", body: JSON.stringify({ hidden: false }) });
    if (session !== state.session || agentId !== state.agentId || chatId !== state.chatId) return;
    state.chatInfo = { ...(state.chatInfo ?? {}), ...chat };
    renderLinked();
    await refreshChats();
  } catch (err) {
    if (session === state.session) addMessage("assistant").error(err);
  }
}

async function openLinkedChat() {
  const from = state.chatInfo?.linked_from;
  if (!from) return;
  if (from.exists === false) {
    await confirmDialog({
      title: tr("Chat deleted"),
      message: tr("The chat of {agent} that called this one was deleted, so there is nothing to open.", { agent: from.agent_name || from.agent_id }),
      confirmLabel: tr("Close"), notice: true,
    });
    return;
  }
  if (state.busy || state.modelBusy) return;
  if (!(await restoreChat("#" + chatHash(from.agent_id, from.chat_id)))) {
    // the chat vanished since the header was drawn: say so and keep this chat
    state.chatInfo = { ...state.chatInfo, linked_from: { ...from, exists: false } };
    renderLinked();
  }
}

$("chat-make-visible").addEventListener("click", makeChatVisible);
$("chat-linked").addEventListener("click", openLinkedChat);

async function setChatDisposable(disposable) {
  if (!state.chatId || state.busy || state.modelBusy) return;
  const session = state.session;
  const agentId = state.agentId;
  const chatId = state.chatId;
  try {
    const chat = await api(chatsUrl(`/${chatId}/disposable`), { method: "POST", body: JSON.stringify({ disposable }) });
    if (session !== state.session || agentId !== state.agentId || chatId !== state.chatId) return;
    state.chatInfo = chat;
    renderDisposable();
    await refreshChats();
  } catch (err) {
    if (session === state.session) addMessage("assistant").error(err);
  }
}

$("disposable-convert").addEventListener("click", () => setChatDisposable(false));
$("chat-make-disposable").addEventListener("click", () => setChatDisposable(true));

// Timings of the last chat switches (click -> request -> response -> JSON -> render -> paint), in ms, for `window.__chatSwitchTimings`
// and one console.debug line per switch. Server-Timing carries the time the server spent in the chat service.
let switchClickAt = null;
const SWITCH_TIMINGS_KEPT = 20;
function createSwitchTimer(chatId) {
  const now = () => (typeof performance !== "undefined" ? performance.now() : Date.now());
  const clickedAt = switchClickAt !== null && now() - switchClickAt < 2000 ? switchClickAt : now();
  switchClickAt = null;
  const t = { chat: chatId, click: 0 };
  const at = (name) => { t[name] = Math.round((now() - clickedAt) * 10) / 10; };
  return {
    mark: at,
    // the api() probe: response headers arrived, then the body was parsed
    probe: (stage, res) => {
      at(stage);
      if (stage === "response") {
        const m = /dur=([\d.]+)/.exec(res.headers?.get?.("Server-Timing") ?? "");
        if (m) t.server = Number(m[1]);
      }
    },
    // after the next paint: two animation frames
    finish() {
      const done = () => {
        at("paint");
        if (typeof window === "undefined") return;
        const list = (window.__chatSwitchTimings ??= []);
        list.push(t);
        if (list.length > SWITCH_TIMINGS_KEPT) list.splice(0, list.length - SWITCH_TIMINGS_KEPT);
        try { performance.measure(`chat-switch ${chatId}`, { start: clickedAt, end: now() }); } catch (err) { /* marks are best effort */ }
        console.debug?.(`chat switch: request ${t.request}ms, server ${t.server ?? "?"}ms, response ${t.response}ms, json ${t.json}ms, render ${t.render}ms, paint ${t.paint}ms`);
      };
      if (typeof requestAnimationFrame === "function") requestAnimationFrame(() => requestAnimationFrame(done));
      else done();
    },
  };
}

// A thin bar over the messages while a chat is opening or being created. It appears only after a short delay, so a
// fast load never flickers; calls nest (a new chat opens its chat inside), and the bar goes when the last one ends.
const LOADING_DELAY_MS = 120;
let loadingDepth = 0;
let loadingTimer = null;
function beginLoading() {
  loadingDepth += 1;
  if (loadingDepth === 1) {
    loadingTimer = setTimeout(() => { loadingTimer = null; $("messages-wrap").classList.add("loading"); }, LOADING_DELAY_MS);
  }
  let ended = false;
  return () => {
    if (ended) return;
    ended = true;
    loadingDepth = Math.max(0, loadingDepth - 1);
    if (loadingDepth > 0) return;
    if (loadingTimer !== null) { clearTimeout(loadingTimer); loadingTimer = null; }
    $("messages-wrap").classList.remove("loading");
  };
}

// The chat being left greys out and goes inert while the next one loads; only after a short delay, so an instant switch
// does not flash. Calls nest like beginLoading (a rapid second click keeps it until the last switch ends).
const SWITCH_GREY_DELAY_MS = 60;
let switchingDepth = 0;
let switchingTimer = null;
function beginSwitching() {
  switchingDepth += 1;
  if (switchingDepth === 1) {
    switchingTimer = setTimeout(() => {
      switchingTimer = null;
      const view = $("chat-view");
      view.classList.add("switching");
      view.setAttribute("aria-busy", "true");
    }, SWITCH_GREY_DELAY_MS);
  }
  let ended = false;
  return () => {
    if (ended) return;
    ended = true;
    switchingDepth = Math.max(0, switchingDepth - 1);
    if (switchingDepth > 0) return;
    if (switchingTimer !== null) { clearTimeout(switchingTimer); switchingTimer = null; }
    const view = $("chat-view");
    view.classList.remove("switching");
    view.removeAttribute("aria-busy");
  };
}

async function openChat(chatId) {
  if (state.modelBusy) return;
  const endLoading = beginLoading();
  const endSwitching = beginSwitching();
  try {
    await openChatNow(chatId);
  } finally {
    endSwitching();
    endLoading();
  }
}

async function openChatNow(chatId, { keepPosition = false } = {}) {
  const session = state.session;
  const agentId = state.agentId;
  const revision = ++state.chatModelRevision;
  // the chat carries its own models, and the preferences were read when the page loaded and again when a chat is created
  // or a setting saved, so a switch does not ask for them at all
  const timer = createSwitchTimer(chatId);
  timer.mark("request");
  const data = await api(chatsUrl(`/${chatId}${chatQuery()}`), { timing: timer.probe });
  if (session !== state.session || agentId !== state.agentId || revision !== state.chatModelRevision || state.modelBusy) return;
  state.chatId = chatId;
  state.chatInfo = data.chat;
  rememberLiveSummary(agentId, chatId, data.chat);
  renderChatHeader(data.chat);
  markChatRead(agentId, chatId);
  applyChatModels(data);
  if ($("agents-view").hidden) rememberChat(agentId, chatId, data.messages.length > 0);
  const key = chatKey(agentId, chatId);
  if (isGenerating(agentId, chatId) && state.views.has(key)) {
    activateView(state.views.get(key));
  } else {
    forgetApprovals(agentId, chatId);
    renderMessages(data.messages, data.window, undefined, keepPosition);
    // a reply started elsewhere (another tab, an earlier page load) is still running: replay it and follow it live
    if (data.chat.active) followReply(agentId, chatId);
  }
  timer.mark("render");
  timer.finish();
  renderContextRing();  // the ring always follows the chat on screen, also when its live view was reused above
  restoreQueueDraft();
  updateBusy();
  syncApprovals(agentId, chatId);
  ensureTaskPolling();  // task cards and wake replies of this chat
  startProcessPolling();
  if (keepPosition) restoreComposerFocus();  // a background reload (a reply that ended elsewhere) never takes the focus
  else focusComposer();
  // the sidebar already lists this chat: mark it as the open one where it is instead of asking the server for the whole
  // list again (the slowest request of a switch); the periodic refresh keeps titles and dots current. A chat the list does
  // not show yet (just created) brings the list in the background, without holding the switch.
  if (!highlightChat(agentId, chatId)) refreshChats().catch(() => {});
}

async function deleteChat(chat) {
  const stillIdle = () => {
    const row = [...$("chat-list").querySelectorAll(".del")].find((b) => b.dataset.agent === chat.agent_id && b.dataset.chat === chat.id);
    return !isGenerating(chat.agent_id, chat.id) && !state.modelBusy && !row?.disabled;
  };
  if (!stillIdle()) return;
  const session = state.session;
  const ok = await confirmDialog({
    title: tr("Delete chat"), message: tr("Delete \"{title}\"? Its messages cannot be recovered.", { title: chat.title || tr("New chat") }),
    confirmLabel: tr("Delete chat"), danger: true,
  });
  // the chat may have started replying (or the session changed) while the dialog was open
  if (!ok || session !== state.session || !stillIdle()) return;
  // the row leaves the list now; the request and the reconciling refresh follow (a failed delete brings it back)
  const listed = state.navChats ?? [];
  renderChatList(listed.filter((c) => !(c.id === chat.id && c.agent_id === chat.agent_id)));
  try {
    await api(`/api/agents/${chat.agent_id}/chats/${chat.id}`, { method: "DELETE" });
  } catch (err) {
    if (session === state.session) refreshChats().catch(() => {});
    throw err;
  }
  const remembered = readLastChat(localStorage, state.user.id);
  if (remembered && remembered.chatId === chat.id) clearLastChat(localStorage, state.user.id);
  if (state.chatId === chat.id && state.agentId === chat.agent_id) {
    if (parseChatHash(location.hash)?.chatId === chat.id) setDreamHash("");
    state.chatId = null;
    state.model = null;
    updateModelControls();
    renderMessages([]);
    setComposer(false);
  }
  refreshChats().catch(() => {});
}

// ------------------------------------------------------------------ models

// ZDR wording appears only while it is in play: the user requires it or this chat opted in
function modelPolicy(model) {
  if (!model) return "";
  const zdr = model.zdr || model.require_zdr;
  if (model.provider === "claude_subscription") return tr("Claude subscription");
  if (model.provider === "chatgpt_subscription") return tr("ChatGPT subscription");
  if (model.provider === "ollama") {
    if (!/cloud$/.test(model.id)) return tr("Local Ollama model");
    return tr(zdr ? "Ollama cloud model, not ZDR" : "Ollama cloud model");
  }
  if (!zdr) return "";
  return model.zdr ? "ZDR required" : "ZDR not required";
}

function updateModelControls() {
  renderUsage();
  const openrouter = state.model?.provider === "openrouter";
  $("model-picker").textContent = state.model?.id ?? "No chat selected";
  $("model-picker").title = "Choose a model and routing policy for this chat";
  $("model-picker").disabled = !state.user || !state.chatId || state.busy || state.modelBusy;
  const parts = [modelPolicy(state.model)];
  // where the effective model comes from: the chat's own selection, the agent's default or the user's default
  const sourceHint = { chat: "Chat override", agent: "Agent default", user: "User default" }[state.modelSource];
  if (state.model && sourceHint) parts.push(tr(sourceHint));
  if (state.model && state.modelSource === "profile") parts.push(profileText("source"));
  $("model-policy").textContent = parts.filter(Boolean).join(" · ");
  $("model-picker").title = [tr("Choose a model and routing policy for this chat"), ...parts.filter(Boolean)].join(" · ");
  updateReasoningEffortControls();
  updateApprovalModeControls();
  renderDisposable();
  $("model-policy").classList.toggle("privacy-warning", openrouter && Boolean(state.model.require_zdr) && !state.model.zdr);
  $("model-refresh").disabled = state.modelLoading || state.modelBusy;
  $("model-close").disabled = state.modelBusy;
  const zdrApplies = state.modelProvider === "openrouter" || state.modelProvider === ANY_PROVIDER;
  $("model-zdr-label").hidden = !zdrApplies;
  $("model-zdr").disabled = state.modelBusy || state.modelLoading || state.modelTarget !== "chat-llm";
  const fieldTarget = ["dream-llm", "dream-worker-llm", "agent-llm", "agent-worker-llm"].includes(state.modelTarget);
  $("model-inherit").hidden = /^(default|profile|platform)-/.test(state.modelTarget);
  $("model-inherit").disabled = fieldTarget ? state.modelBusy : (!state.chatId || state.busy || state.modelBusy);
  // in a chat the entry falls back to the agent's default when it has one; elsewhere it empties the field
  const inheritModel = state.modelTarget === "chat-llm" ? (state.agentDefaultModel || state.userDefaultModel) : null;
  const inheritLabel = state.modelTarget === "chat-llm" && state.agentDefaultModel
    ? "Use agent default" : state.modelTarget === "agent-worker-llm" ? "Use chat model"
      : state.modelTarget === "dream-worker-llm" ? "Use the dream's model" : "Use user default";
  const inherit = $("model-inherit");
  inherit.replaceChildren(Object.assign(document.createElement("strong"), { textContent: tr(inheritLabel) }));
  if (inheritModel) {
    inherit.append(Object.assign(document.createElement("small"), {
      textContent: `${providerName(providerOfReference(inheritModel))} · ${inheritModel.replace(/^[a-z_]+:/, "")}`,
    }));
  }
  renderSettingsModels();
  $("model-zdr-warning").hidden = $("model-zdr").checked || !zdrApplies || !state.user?.require_zdr;
  renderProviderTabs();
  $("model-favorites-only").setAttribute("aria-pressed", String(state.modelFavoritesOnly));
  $("model-favorites-only").title = tr(state.modelFavoritesOnly ? "Show all models" : "Show favorites only");
  $("model-favorites-only").setAttribute("aria-label", tr("Favorites only"));
  const activeFilters = CAPABILITY_FILTERS
    .filter((id) => $(id).checked).length;
  $("model-filters-label").textContent = activeFilters ? `${tr("Filters")} (${activeFilters})` : tr("Filters");
  $("model-filters").dataset.active = String(activeFilters > 0);
}

// why the composer's effort selector is unavailable: `status` is the label shown inside the control itself
// (so it also reads on the narrow layout, where the side note is hidden); null when the selector works
function reasoningEffortState(effort) {
  if (!effort) return { status: null, note: "" };
  if (!effort.reasoning) {
    return { status: tr("Disabled in this agent"), note: tr("Reasoning is disabled in this agent. Enable it in Agents > Basic > Advanced > Reasoning.") };
  }
  if (effort.supported === false) {
    return { status: tr("Not available in this model"), note: tr("This model does not support reasoning effort.") };
  }
  if (effort.supported === null) {
    return { status: tr("Unknown for this model"), note: tr("Reasoning effort support could not be verified right now.") };
  }
  return { status: null, note: tr(effort.override === null ? "Agent default" : "Chat override") };
}

function updateReasoningEffortControls() {
  const effort = state.chatId ? state.reasoningEffort : null;
  const { status, note } = reasoningEffortState(effort);
  const select = $("chat-effort");
  $("chat-effort-default").textContent = effort?.default ? `${tr("Default")} (${effort.default})` : tr("Default");
  $("chat-effort-status").textContent = status ?? "";
  select.value = status ? "unavailable" : (effort?.override ?? "");
  select.dataset.unavailable = String(Boolean(status));
  select.disabled = Boolean(status) || !effort || !state.chatId || state.busy || state.modelBusy;
  $("effort-policy").textContent = note;
  select.title = note || tr("Reasoning effort");
  select.setAttribute("aria-label", status ? `${tr("Reasoning effort")}: ${status}` : tr("Reasoning effort"));
}

// ---- approval mode selector (under the composer)
const APPROVAL_MODES = [
  { id: "manual", icon: "lock", label: "Manual", hint: "Asks before every action, even ones your rules would allow." },
  { id: "normal", icon: "shield", label: "Normal", hint: "Asks only for actions your rules do not allow." },
  { id: "smart", icon: "brain", label: "Smart", hint: "A reviewer model approves actions that clearly fit your request and asks you about the rest." },
  { id: "unrestricted", icon: "warning", label: "Unrestricted", hint: "Runs everything without asking, except the always-blocked commands and paths." },
];

// The text of the selector button and where the mode comes from (pure: `mode` is the chat's approval_mode object or null).
function approvalModeSummary(mode, translate) {
  if (!mode) return { label: translate("Approval"), source: "" };
  const item = APPROVAL_MODES.find((entry) => entry.id === mode.effective);
  const label = item ? translate(item.label) : String(mode.effective);
  return { label, source: mode.override == null ? translate("User default") : translate("Chat setting") };
}

let approvalModeBusy = false;

// The icon of a mode (constant markup from ICONS); the neutral shield while no chat is open.
function approvalModeIcon(id) {
  return ICONS[APPROVAL_MODES.find((entry) => entry.id === id)?.icon ?? "shield"];
}

function updateApprovalModeControls() {
  const mode = state.chatId ? state.approvalMode : null;
  $("approval-mode-icon").innerHTML = approvalModeIcon(mode?.effective);
  const { label, source } = approvalModeSummary(mode, tr);
  const toggle = $("approval-mode-toggle");
  $("approval-mode-label").textContent = label;
  $("approval-mode").dataset.mode = mode?.effective ?? "";
  toggle.disabled = !mode || approvalModeBusy;
  toggle.title = mode ? `${tr("Approval mode")}: ${label} (${source})` : tr("Approval mode");
  toggle.setAttribute("aria-label", mode ? `${tr("Approval mode")}: ${label}` : tr("Approval mode"));   // on phones only the icon shows
  toggle.setAttribute("aria-label", mode ? `${tr("Approval mode")}: ${label}, ${source}` : tr("Approval mode"));
  if (!mode) setApprovalModeOpen(false);
  drawApprovalModeMenu();
}

function drawApprovalModeMenu() {
  const mode = state.approvalMode;
  const items = APPROVAL_MODES.map((item) => {
    const icon = element("span", { className: "approval-mode-icon" });
    icon.innerHTML = approvalModeIcon(item.id);
    // the tag marks the user's default mode whatever the chat has selected
    const title = element("strong", { className: "approval-mode-title" }, element("span", { className: "approval-mode-name", textContent: tr(item.label) }));
    if (mode?.default === item.id) title.append(element("span", { className: "approval-mode-tag", textContent: tr("Default") }));
    const button = element("button", { type: "button", className: "approval-mode-item", title: tr(item.hint) },
      icon, title, element("small", { textContent: tr(item.hint) }));
    button.dataset.mode = item.id;
    button.setAttribute("role", "menuitemradio");
    button.setAttribute("aria-checked", String(mode?.effective === item.id));
    button.addEventListener("click", () => chooseApprovalMode(item.id));
    return button;
  });
  const note = element("div", { className: "approval-mode-source", textContent: mode ? (mode.override == null ? tr("This chat follows your default mode.") : tr("Set for this chat only.")) : "" });
  $("approval-mode-menu").replaceChildren(...items, note);
}

function setApprovalModeOpen(open) {
  $("approval-mode-menu").hidden = !open;
  $("approval-mode-toggle").setAttribute("aria-expanded", String(open));
}

// Unrestricted switches the approval cards off: asked in a dialog every time it is chosen.
function confirmUnrestricted() {
  return confirmDialog({
    title: tr("Enable Unrestricted mode?"),
    message: tr("Every command will run without asking you. Only the always-blocked commands and protected paths are still refused, and an action that one of your rules denies still asks. Use it only when you trust the task."),
    confirmLabel: tr("Enable"), danger: true,
  });
}

async function chooseApprovalMode(mode) {
  setApprovalModeOpen(false);
  if (!state.chatId || approvalModeBusy || state.approvalMode?.effective === mode) return;
  if (mode === "unrestricted" && !(await confirmUnrestricted())) return;
  const session = state.session;
  const agentId = state.agentId;
  const chatId = state.chatId;
  if (!state.chatId || chatId !== state.chatId) return;
  approvalModeBusy = true;
  updateApprovalModeControls();
  try {
    // choosing the user's default again clears the chat's own setting
    const value = mode === state.approvalMode?.default ? null : mode;
    const body = await api(chatsUrl(`/${chatId}/approval-mode`), { method: "PUT", body: JSON.stringify({ mode: value }) });
    if (session !== state.session || agentId !== state.agentId || chatId !== state.chatId) return;
    state.approvalMode = body;
  } catch (err) {
    if (session === state.session) addMessage("assistant").error(err);
  } finally {
    if (session === state.session) {
      approvalModeBusy = false;
      updateApprovalModeControls();
    }
  }
}

$("approval-mode-toggle").addEventListener("click", () => setApprovalModeOpen($("approval-mode-menu").hidden));
closeOnOutsidePress($("approval-mode"), () => !$("approval-mode-menu").hidden, () => setApprovalModeOpen(false));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !$("approval-mode-menu").hidden) { setApprovalModeOpen(false); $("approval-mode-toggle").focus(); }
});

$("chat-effort").addEventListener("change", async (e) => {
  if (state.busy || state.modelBusy || !state.chatId) return;
  const session = state.session;
  const agentId = state.agentId;
  const chatId = state.chatId;
  state.chatModelRevision++;
  state.modelBusy = true;
  updateBusy();
  try {
    const models = await api(chatsUrl(`/${chatId}/reasoning-effort`), {
      method: "PUT", body: JSON.stringify({ effort: e.target.value || null }),
    });
    if (session !== state.session || agentId !== state.agentId || chatId !== state.chatId) return;
    applyChatModels(models);
  } catch (err) {
    if (session === state.session) {
      e.target.value = state.reasoningEffort?.override ?? "";
      addMessage("assistant").error(err);
    }
  } finally {
    if (session === state.session) {
      state.modelBusy = false;
      updateBusy();
    }
  }
});

function compareModels(a, b, order, favorites) {
  const byName = () => a.name.localeCompare(b.name) || a.id.localeCompare(b.id);
  if (order === "favorites") {
    return Number(favorites.has(b.id)) - Number(favorites.has(a.id)) || byName();
  }
  if (order === "name") return byName();
  const [field, direction] = order.split("-");
  const aPrice = a.pricing?.[field];
  const bPrice = b.pricing?.[field];
  if (aPrice == null || bPrice == null) {
    return Number(aPrice == null) - Number(bPrice == null) || byName();
  }
  const difference = Number(aPrice) - Number(bPrice);
  return (direction === "desc" ? -difference : difference) || byName();
}

// What the picker lists, by where it was opened: "stt" (transcription), "router" (decision models and chat models with tools) or "llm".
function modelKind(target = state.modelTarget) {
  return target.endsWith("-stt") ? "stt" : target.endsWith("-router") ? "router" : "llm";
}

const CAPABILITY_FILTERS = ["model-tools", "model-images", "model-reasoning", "model-audio", "model-video", "model-files", "model-cache", "model-imagegen"];

function matchesCapabilities(model, { tools, images, reasoning, audio, video, files, cache, imagegen }) {
  if (images && !model.input_modalities?.includes("image")) return false;
  if (audio && !model.input_modalities?.includes("audio")) return false;
  if (video && !model.input_modalities?.includes("video")) return false;
  if (files && !model.input_modalities?.includes("file")) return false;
  if (cache && model.pricing?.cache_read == null) return false;
  if (imagegen && !model.output_modalities?.includes("image")) return false;
  if (!tools && !reasoning) return true;
  return (model.parameter_routes ?? []).some((parameters) =>
    (!tools || parameters.includes("tools"))
    && (!reasoning || parameters.includes("reasoning") || parameters.includes("reasoning_effort"))
  );
}

function renderModelList() {
  const list = $("model-list");
  list.replaceChildren();
  updateModelControls();
  if (state.modelLoading) {
    $("model-status").textContent = tr("Loading current model catalog...");
    return;
  }
  const kind = modelKind();
  const stt = kind === "stt";
  if (!state.modelProvider) {
    $("model-status").textContent = tr("No provider is available for this kind of model.");
    return;
  }
  if (!state.modelCatalog || state.modelCatalogKind !== kind || state.modelCatalogZdr !== modelZdr()
      || state.modelCatalogProvider !== state.modelProvider) {
    $("model-status").textContent = tr("Catalog unavailable. Use Refresh to retry.");
    return;
  }
  const saved = new Set(kind === "llm" ? favoritesOf(state.modelProvider) : []);
  const availableIds = new Set(state.modelCatalog.map((model) => model.id));
  const models = new Map(state.modelCatalog.map((model) => [model.id, model]));
  for (const id of saved) {
    if (!models.has(id)) models.set(id, { id, name: id, zdr_providers: [], provider: providerOfReference(id) });
  }
  const query = $("model-search").value.trim().toLocaleLowerCase();
  const capabilities = {
    tools: $("model-tools").checked,
    images: $("model-images").checked,
    reasoning: $("model-reasoning").checked,
    audio: $("model-audio").checked,
    video: $("model-video").checked,
    files: $("model-files").checked,
    cache: $("model-cache").checked,
    imagegen: $("model-imagegen").checked,
  };
  const matches = [...models.values()].filter((model) =>
    (!state.modelFavoritesOnly || saved.has(model.id))
    && (kind !== "llm" || matchesCapabilities(model, capabilities))
    && (!query || model.id.toLocaleLowerCase().includes(query) || model.name.toLocaleLowerCase().includes(query))
  ).sort((a, b) => compareModels(a, b, $("model-sort").value, saved));
  const zdrInPlay = Boolean(state.user?.require_zdr) || $("model-zdr").checked;
  const routes = (state.modelProvider === "openrouter" || state.modelProvider === ANY_PROVIDER) && zdrInPlay
    ? ` - ${tr($("model-zdr").checked ? "ZDR only" : "all routes allowed")}` : "";
  $("model-status").textContent = matches.length
    ? `${matches.length} ${tr(matches.length === 1 ? "model" : "models")}${routes}`
    : tr("No models match. Try another search or relax the filters.");
  for (const model of matches) {
    const available = availableIds.has(model.id);
    const row = document.createElement("li");
    row.className = "model-row";
    const choose = document.createElement("button");
    choose.type = "button";
    choose.className = "model-choice";
    choose.disabled = !available || (state.busy && state.modelTarget === "chat-llm") || state.modelBusy;
    let selected = state.model?.id;
    if (state.modelTarget === "dream-llm") selected = $("dream-model").value.trim();
    else if (state.modelTarget === "dream-worker-llm") selected = $("dream-delegate-model").value.trim();
    else if (state.modelTarget === "agent-llm") selected = $("agent-model").value.trim();
    else if (state.modelTarget === "agent-worker-llm") selected = $("agent-delegation-model").value.trim();
    // each row follows its own provider (the Any tab mixes them); the routing toggle only applies to OpenRouter rows
    const provider = model.provider ?? state.modelProvider;
    const subscription = provider === "claude_subscription" || provider === "chatgpt_subscription";
    const local = provider === "ollama";
    const cloud = local && model.local === false;
    choose.setAttribute("aria-pressed", String(
      (/^(profile|platform)-/.test(state.modelTarget) ? profileModelRef(model.id, provider) === currentModelReference() : model.id === selected)
      && (provider !== "openrouter" || state.modelTarget !== "chat-llm"
        || Boolean(state.model?.zdr) === $("model-zdr").checked)
    ));
    const name = document.createElement("strong");
    name.textContent = model.name;
    const id = document.createElement("small");
    id.className = "model-id";
    id.textContent = model.id;
    const notes = [!available ? tr("Unavailable under the current filter")
      : provider === "chatgpt_subscription" ? tr("Experimental: uses your own ChatGPT Plus/Pro sign-in.")
      : subscription ? tr("Experimental: uses your own Claude Code login.")
      : cloud ? tr(zdrInPlay ? "Ollama cloud model: runs on Ollama's servers. Not ZDR." : "Ollama cloud model: runs on Ollama's servers.")
      : local ? tr("Runs on your Ollama server.")
      : !zdrInPlay ? ""
      : model.zdr_providers?.length ? `ZDR routes: ${model.zdr_providers.join(", ")}`
      : "No active ZDR routes"];
    const money = (value) => (value == null ? "n/a" : tokenPriceFormat.format(value));
    const priced = !(subscription || local);
    const pricing = document.createElement("small");
    pricing.className = "model-price";
    if (stt) pricing.title = tr("Catalog price; the billing unit is not stated");
    pricing.textContent = !priced ? ""
      : model.kind === "decision" ? `${money(model.pricing?.prompt)} ${tr("in")}`
      : stt ? (model.pricing?.prompt == null ? "n/a" : String(Number(model.pricing.prompt)))
      : `${money(model.pricing?.prompt)} ${tr("in")} · ${money(model.pricing?.completion)} ${tr("out")}`;
    const details = document.createElement("small");
    details.className = "model-details";
    details.hidden = true;
    const extra = [];
    if (priced && stt) {
      extra.push(`${tr("Catalog price")}: ${model.pricing?.prompt == null ? "n/a" : Number(model.pricing.prompt)} (${tr("the billing unit is not stated")})`);
    } else if (priced && model.kind === "decision") {
      extra.push(`USD / 1M tokens: ${tr("input")} ${money(model.pricing?.prompt)}`);
    } else if (priced) {
      extra.push(`USD / 1M tokens: ${tr("input")} ${money(model.pricing?.prompt)} | ${tr("output")} ${money(model.pricing?.completion)}`);
      if (model.pricing?.cache_read != null || model.pricing?.cache_write != null) {
        extra.push(`${tr("Cache")}: ${tr("read")} ${money(model.pricing?.cache_read)} | ${tr("write")} ${money(model.pricing?.cache_write)}`);
      }
    }
    if (model.context_length) extra.push(`${tr("Context")}: ${new Intl.NumberFormat("en-US").format(model.context_length)} tokens`);
    details.textContent = [...notes, subscription ? tr("Counts against your Claude plan limits; no per-token price.")
      : local ? tr("Local model; no per-token price.") : "", ...extra, model.description]
      .filter(Boolean).join("\n");
    const badges = document.createElement("span");
    badges.className = "model-badges";
    if (model.input_modalities?.includes("image")) badges.append(Object.assign(document.createElement("small"), { className: "model-badge", textContent: "img", title: tr("Image input") }));
    if (matchesCapabilities(model, { tools: true, images: false, reasoning: false })) badges.append(Object.assign(document.createElement("small"), { className: "model-badge", textContent: "tools", title: tr("Tools") }));
    if (matchesCapabilities(model, { tools: false, images: false, reasoning: true })) badges.append(Object.assign(document.createElement("small"), { className: "model-badge", textContent: "reasoning", title: tr("Reasoning") }));
    if (model.kind === "decision") badges.append(Object.assign(document.createElement("small"), { className: "model-badge", textContent: "decision", title: tr("Decision model: answers a typed question, no text") }));
    const line = document.createElement("span");
    line.className = "model-line";
    line.append(name);
    if (state.modelProvider === ANY_PROVIDER) {
      line.append(Object.assign(document.createElement("small"), {
        className: "model-provider-tag", textContent: model.provider_label ?? providerName(provider),
      }));
    }
    line.append(badges, pricing);
    choose.append(line, id);
    choose.addEventListener("click", () => selectModel(model.id, provider));
    const star = document.createElement("button");
    star.type = "button";
    star.className = "model-star";
    star.innerHTML = ICONS.star;
    const label = saved.has(model.id) ? `Remove ${model.id} from favorites` : `Add ${model.id} to favorites`;
    star.setAttribute("aria-label", label);
    star.setAttribute("aria-pressed", String(saved.has(model.id)));
    star.title = label;
    star.disabled = state.modelBusy || state.busy;
    star.addEventListener("click", () => toggleFavorite(model.id, provider));
    const info = document.createElement("button");
    info.type = "button";
    info.className = "model-info-toggle";
    info.innerHTML = '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 7.5h.01"/></svg>';
    info.setAttribute("aria-label", tr("Information"));
    info.setAttribute("aria-expanded", "false");
    info.title = tr("Information");
    info.addEventListener("click", () => {
      details.hidden = !details.hidden;
      info.setAttribute("aria-expanded", String(!details.hidden));
    });
    row.append(choose, info);
    if (kind === "llm") row.append(star);
    row.append(details);
    list.append(row);
  }
}

async function refreshModels(initial = false, recheck = initial) {
  if (state.modelBusy) return;
  const session = state.session;
  const request = ++state.modelRequest;
  const kind = modelKind();
  const stt = kind === "stt";
  const capability = kind === "llm" ? "chat" : kind;
  state.modelLoading = true;
  $("model-error").textContent = "";
  renderModelList();
  try {
    const [status, favorites] = await Promise.all([
      recheck ? api(`/api/providers/status?capability=${capability}`, { cache: "no-store" }) : null,
      stt ? Promise.resolve([]) : api("/api/models/favorites"),
    ]);
    if (session !== state.session || request !== state.modelRequest) return;
    if (status) {
      state.modelProviders = kind === "llm" ? withAnyProvider(status.providers) : status.providers;
      state.modelProvider = initialProvider(state.modelProviders);
    } else if (state.modelProvider && !state.modelProviders?.some((row) => row.id === state.modelProvider && row.available)) {
      state.modelProvider = initialProvider(state.modelProviders ?? []);
    }
    if (!stt) state.modelFavorites = favorites;
    state.modelCatalog = null;
    state.modelCatalogProvider = null;
    if (!state.modelProvider) return;
    const provider = state.modelProvider;
    const zdr = modelZdr();
    renderProviderTabs();
    const catalog = await api(
      `/api/models/catalog?capability=${capability}${provider === ANY_PROVIDER ? "" : `&provider=${provider}`}${stt ? "" : `&zdr=${zdr}`}`,  // speech-to-text follows the server's policy
    );
    if (session !== state.session || request !== state.modelRequest) return;
    state.modelCatalog = stt ? catalog.models.map((model) => ({
      ...model, pricing: { prompt: model.pricing_prompt },
    })) : catalog.models;
    state.modelCatalogKind = kind;
    state.modelCatalogZdr = zdr;
    state.modelCatalogProvider = provider;
  } catch (err) {
    if (session !== state.session || request !== state.modelRequest) return;
    state.modelCatalog = null;
    state.modelCatalogZdr = null;
    $("model-error").textContent = err.message;
  } finally {
    if (session === state.session && request === state.modelRequest) {
      state.modelLoading = false;
      renderModelList();
    }
  }
}

async function toggleFavorite(modelId, provider = state.modelProvider) {
  if (state.modelBusy || state.busy || state.modelLoading) return;
  const session = state.session;
  const saved = state.modelFavorites.includes(modelId);
  const zdr = zdrFor(provider);
  state.modelBusy = true;
  $("model-error").textContent = "";
  updateBusy();
  try {
    const favorites = await api(`/api/models/favorites${saved ? "/" + encodeURIComponent(modelId) : ""}`, {
      method: saved ? "DELETE" : "POST",
      ...(saved ? {} : { body: JSON.stringify({ model_id: modelId, zdr }) }),
    });
    if (session === state.session) state.modelFavorites = favorites;
  } catch (err) {
    if (session === state.session) $("model-error").textContent = err.message;
  } finally {
    if (session === state.session) {
      state.modelBusy = false;
      updateBusy();
    }
  }
}

async function selectModel(modelId, provider = state.modelProvider) {
  const target = state.modelTarget;
  if (state.modelBusy || (state.modelLoading && modelId !== null)) return;
  if (modelId !== null && state.modelProvider) rememberProvider(state.modelProvider);
  if (target.startsWith("profile-")) {
    const field = profileUi.picker;
    const reference = profileModelRef(modelId, provider);
    if (!field || field.draft !== profileUi.draft || !field.input.isConnected || !reference) return;
    field.input.value = reference;
    field.input.dispatchEvent(new Event("input", { bubbles: true }));
    $("model-dialog").close();
    return;
  }
  if (target === "platform-llm") {
    const id = platformUi.picking;
    const reference = profileModelRef(modelId, provider);
    if (!id || !reference || !isAdministrator(state.user)) return;
    $("model-dialog").close();
    savePlatformOverride(id, reference);
    return;
  }
  if (target === "dream-llm" || target === "dream-worker-llm") {
    // only fills the Dream tab's field; Save dream settings stores it
    $(target === "dream-llm" ? "dream-model" : "dream-delegate-model").value = modelId ?? "";
    refreshRows($("dream-form"));
    updateSavebar();
    $("model-dialog").close();
    return;
  }
  if (target === "agent-llm") {
    // only fills the agent form's field; saving the agent stores it
    $("agent-model").value = modelId ?? "";
    refreshRows($("agent-form"));
    $("model-dialog").close();
    return;
  }
  if (target === "agent-worker-llm") {
    // only fills the agent form's worker model field; saving the agent stores it
    $("agent-delegation-model").value = modelId ?? "";
    refreshRows($("agent-form"));
    $("model-dialog").close();
    return;
  }
  if (state.busy || !state.chatId) return;
  const session = state.session;
  const agentId = state.agentId;
  const chatId = state.chatId;
  const zdr = zdrFor(provider);
  state.chatModelRevision++;
  state.modelBusy = true;
  $("model-error").textContent = "";
  updateBusy();
  try {
    await api(chatsUrl(`/${chatId}/model`), {
      method: "PUT", body: JSON.stringify({ model_id: modelId, zdr }),
    });
    if (session !== state.session || agentId !== state.agentId || chatId !== state.chatId) return;
    // reload the whole chat state: the server may clear an unsupported reasoning effort too
    const models = await api(chatsUrl(`/${chatId}/models`), { cache: "no-store" });
    if (session !== state.session || agentId !== state.agentId || chatId !== state.chatId) return;
    applyChatModels(models);
    $("model-dialog").close();
  } catch (err) {
    if (session === state.session) $("model-error").textContent = err.message;
  } finally {
    if (session === state.session) {
      state.modelBusy = false;
      updateBusy();
    }
  }
}

function openModelPicker(target, profileField = null) {
  const stt = target.endsWith("-stt");
  if (state.modelBusy || !state.user) return;
  if (target.startsWith("profile-")) {
    if (!profileField || profileField.draft !== profileUi.draft || profileUi.pending) return;
  } else if (target === "platform-llm") {
    if (!platformUi.picking || !isAdministrator(state.user) || platformUi.busy) return;
  } else if (target === "dream-llm" || target === "dream-worker-llm") {
    if (!state.dream?.agentId) return;
  } else if (target === "agent-llm" || target === "agent-worker-llm") {
    if ($("agent-editor").hidden || state.agentForm.busy) return;
  } else if (!state.chatId || state.busy) return;
  const previousKind = modelKind();
  state.modelTarget = target;
  profileUi.picker = profileField;
  state.modelProviders = null;
  state.modelProvider = null;
  state.modelCatalog = null;
  state.modelCatalogProvider = null;
  $("model-search").value = "";
  $("model-error").textContent = "";
  $("model-zdr").checked = Boolean(state.user?.require_zdr);
  state.modelFavoritesOnly = false;  // the filter is off whenever the selector opens; favorites still sort first
  const kind = modelKind(target);
  $("model-favorites-only").hidden = kind !== "llm";
  $("model-capabilities").hidden = kind !== "llm";
  if (kind === "stt") $("model-sort").value = "name";
  else if (previousKind !== kind) $("model-sort").value = kind === "llm" ? "favorites" : "name";
  for (const option of $("model-sort").querySelectorAll("option")) {
    option.disabled = kind === "stt" ? option.value !== "name"
      : kind === "router" ? (option.value === "favorites" || option.value.startsWith("completion-")) : false;
  }
  $("model-title").textContent = tr(kind === "stt" ? "Speech-to-text models" : kind === "router" ? "Router models" : "Models");
  let subtitle = "Choose a model for this chat.";
  if (target === "dream-llm") subtitle = "Choose the model for this agent's dreams. Use user default leaves the field empty.";
  else if (target === "dream-worker-llm") subtitle = "Choose the model of the dream's reading workers. Use the dream's model clears the field.";
  else if (target === "agent-llm") subtitle = "Choose the default model for this agent. Use user default clears the field.";
  else if (target === "agent-worker-llm") subtitle = "Choose the default model of this agent's workers. Use chat model clears the field.";
  if (target === "platform-llm") subtitle = "Choose the platform model for this entry. It is saved at once and applies to every user.";
  $("model-subtitle").textContent = profileField ? profileText("picker") : tr(subtitle);
  $("model-filters").open = false;
  $("model-dialog").showModal();
  $("model-search").focus();
  refreshModels(true);
}
$("model-picker").addEventListener("click", () => openModelPicker("chat-llm"));
$("model-inherit").addEventListener("click", () => selectModel(null));
$("model-close").addEventListener("click", () => $("model-dialog").close());
$("model-dialog").addEventListener("cancel", (event) => {
  if (state.modelBusy) event.preventDefault();
});
$("model-refresh").addEventListener("click", () => refreshModels(false, true));
$("model-search").addEventListener("input", renderModelList);
$("model-favorites-only").addEventListener("click", () => {
  state.modelFavoritesOnly = !state.modelFavoritesOnly;
  renderModelList();
});
$("model-sort").addEventListener("change", renderModelList);
for (const id of CAPABILITY_FILTERS) {
  $(id).addEventListener("change", renderModelList);
}
$("model-zdr").addEventListener("change", () => refreshModels());

// ------------------------------------------------------------------ messages

// The voice recorder's state (see the voice message section below); declared first because setComposer reads it.
const voice = { attempt: 0, starting: false, held: false, holdTimer: null, pointerId: null, recorder: null, stream: null, chunks: [], timer: null, startedAt: 0, discard: false, meter: null };

function setComposer(enabled) {
  $("input").disabled = !enabled || state.modelBusy;
  $("attach").disabled = !enabled || state.modelBusy;
  $("mic").disabled = !voice.recorder && (!enabled || state.modelBusy || !voiceSupported());
  $("send").disabled = !enabled || state.modelBusy;
}

function updateBusy() {
  // busy refers to the open chat only; other chats may keep generating in the background
  state.busy = isGenerating(state.agentId, state.chatId);
  $("agent-select").disabled = state.modelBusy || state.settingsBusy;
  $("new-chat").disabled = state.modelBusy || state.settingsBusy;
  $("new-disposable-chat").disabled = state.modelBusy || state.settingsBusy;
  $("settings-open").disabled = state.settingsBusy;
  for (const button of $("chat-list").querySelectorAll(".del")) {
    button.disabled = isGenerating(button.dataset.agent, button.dataset.chat) || button.closest("li")?.dataset.active === "true" || state.modelBusy;
  }
  for (const li of $("chat-list").querySelectorAll("li")) {
    const del = li.querySelector(".del");
    li.classList.toggle("generating", Boolean(del) && (isGenerating(del.dataset.agent, del.dataset.chat) || li.dataset.active === "true"));
  }
  setComposer(Boolean(state.chatId));
  updateEditButtons();
  updateModelControls();
  if ($("model-dialog").open) renderModelList();
  updateSendButton();
  renderAgentBanner();
  refreshContextPanel();
}

// Slash commands the client answers itself: never queued.
function isComposerCommand(content, hasAttachments) {
  return !hasAttachments && (DREAM_COMMAND.test(content) || COMPACT_COMMAND.test(content) || USAGE_COMMAND.test(content));
}

// A busy composer stops on empty input, queues ordinary messages and still sends slash commands directly.
function sendMode(busy, content, hasAttachments) {
  content = content.trim();
  if (!busy || isComposerCommand(content, hasAttachments)) return "send";
  return content || hasAttachments ? "queue" : "stop";
}

function updateSendButton() {
  const mode = sendMode(state.busy, $("input").value.trim(), state.attachments.length > 0);
  const label = mode === "queue" ? queueLabel("Queue") : tr(mode === "stop" ? "Stop" : "Send");
  $("send").innerHTML = ICONS[mode];
  $("send").dataset.mode = mode;
  $("send").title = label;
  $("send").setAttribute("aria-label", label);
}
$("input").addEventListener("input", updateSendButton);

// Asks the server to stop the open chat's reply; its stream then ends with the partial answer kept.
async function stopReply() {
  const { agentId, chatId } = state;
  if (!agentId || !chatId) return;
  $("send").disabled = true;
  try {
    await api(`/api/agents/${agentId}/chats/${chatId}/stop`, { method: "POST" });
    beginStopping();
  } catch (err) {
    addMessage("assistant", state.view).error(err);
  } finally {
    setComposer(Boolean(state.chatId));
  }
}

// After Stop: running steps say "Stopping…"; if no `interrupted` event arrives within a few seconds, a notice says why.
const STOP_NOTICE_MS = 4000;
let stopNotice = null;
let stopTimer = null;

function beginStopping() {
  for (const node of runningSteps) {
    if (node._parts) continue;  // a task card has its own Stop
    node._stopping = true;
    node._status.textContent = tr("Stopping…");
  }
  clearTimeout(stopTimer);
  stopTimer = setTimeout(() => {
    stopTimer = null;
    if (stopNotice || !state.busy) return;
    stopNotice = document.createElement("div");
    stopNotice.className = "interruption";
    stopNotice.setAttribute("role", "status");
    stopNotice.textContent = tr("Still stopping: the action is still running and cannot be cut right now");
    (state.view ?? $("messages")).append(stopNotice);
  }, STOP_NOTICE_MS);
}

function endStopping() {
  clearTimeout(stopTimer);
  stopTimer = null;
  if (stopNotice) { stopNotice.remove(); stopNotice = null; }
}

function resetStreams() {
  state.session++;
  resetModelProfiles();
  usageReports.claude_subscription = usageReports.chatgpt_subscription = openRouterReport = null;
  renderUsage();
  for (const request of state.requests) request.controller.abort();
  state.requests.clear();
  state.views.clear();
  state.usages.clear();
  state.contexts.clear();
  resetApprovals();
  state.view = null;
  state.latest = null;
  state.sendQueue = Promise.resolve();
  state.messageQueue = null;
  state.failedQueueDrafts.clear();
  state.preferences = null;
  renderUsageProfiles();
  renderProfileSettings();
  state.preferencesRequest++;
  state.settingsOriginal = null;
  state.settingsBusy = false;
  state.modelOverride = undefined;
  state.modelSource = undefined;
  state.agentDefaultModel = null;
  state.userDefaultModel = null;
  state.reasoningEffort = null;
  state.approvalMode = null;
  state.compaction = null;
  state.modelTarget = "chat-llm";
  state.modelCatalogKind = "llm";
  state.chatModelRevision++;
  dreamsRevSeen = null;   // the indicator of the previous login is not reused
  dreamsWanted = null;
  renderRunningDreams([]);
  $("settings-dialog").close();
  $("settings-save").disabled = false;
  $("messages").classList.toggle("hide-thinking", false);
  $("messages").classList.toggle("hide-agent-avatar", false);
  state.modelCatalog = null;
  state.modelCatalogZdr = null;
  state.modelProviders = null;
  state.modelProvider = null;
  state.modelCatalogProvider = null;
  $("model-sort").value = "favorites";
  for (const id of CAPABILITY_FILTERS) $(id).checked = false;
  state.modelFavorites = [];
  state.modelFavoritesOnly = false;
  state.modelBusy = false;
  state.modelLoading = false;
  state.modelRequest++;
  state.attachments = [];
  renderPendingAttachments();
  $("model-dialog").close();
  $("model-list").replaceChildren();
  $("model-error").textContent = "";
  updateBusy();
}

function sameSession(request) {
  return request.session === state.session && request.userId === state.user?.id;
}

function isCurrent(request) {
  return sameSession(request) && request.agentId === state.agentId && request.chatId === state.chatId;
}

// The queue box sits after the transcript: live replies append freely and queued items never count as stored turns.
let turnRail = null;

function mountChatView(container) {
  state.view = container;
  $("messages").replaceChildren(container, $("message-queue"));
  turnRail ??= window.TurnRail.mount({
    wrap: $("messages-wrap"), box: $("messages"),
    labels: {
      nav: () => tr("Chat turns"),
      // a turn with only a recording or a file: name it by the first attachment
      media: (bubble) => {
        const first = bubble.querySelector(":scope > .message-attachments > .attachment-name");
        const attachment = first?._attachment;
        if (!attachment) return "";
        return attachment.modality === "audio" && isVoiceNote(attachment) ? tr("Voice note") : attachment.name || "";
      },
      mark: (n, total, text) => tr("Turn {n} of {total}: {text}", { n, total, text }),
    },
  });
  turnRail.attach(container);
  // the 1 s timer drops a step that is off the page (its chat view was not mounted); show them ticking again
  for (const node of rewatchableSteps(container)) watchRunningStep(node);
  const queue = messageQueueForOpenChat();
  if (queue) queue.items = null;
  renderMessageQueue();
  if (queue) void refreshMessageQueue(queue);
}

function activateView(container) {
  mountChatView(container);
  scrollDown(true);
}

// The card of a file, the same before sending (composer) and after (message), from a person or an agent: icon, name,
// optional note and the extension tag. Only real data files carry the "not processed directly" note.
const CARDLESS_MODALITIES = ["image", "audio", "video"];  // shown as a picture or a player, not as a card
const FILE_GLYPHS = {  // one icon per kind of file (AttachmentCards.fileKind), all on the same page outline
  file: "",
  pdf: '<path d="M8.5 15.5h1.2a1.2 1.2 0 0 0 0-2.4H8.5V17M13 13v4h1a2 2 0 0 0 0-4z"/>',
  table: '<path d="M8 12h8M8 15.5h8M12 12v6"/>',
  archive: '<path d="M11 8h2M11 11h2M11 14h2"/><rect x="10" y="16" width="4" height="3" rx=".6"/>',
  code: '<path d="m10 13-2 2 2 2M14 13l2 2-2 2"/>',
  text: '<path d="M8.5 12h7M8.5 15h7M8.5 18h4"/>',
};
function fillFileCard(item, label, note = "", mime = "") {
  item.classList.add("file-card");
  const kind = globalThis.AttachmentCards.fileKind(label, mime);
  item.classList.add(`file-kind-${kind}`);
  const glyph = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  glyph.setAttribute("class", "icon"); glyph.setAttribute("viewBox", "0 0 24 24"); glyph.setAttribute("aria-hidden", "true");
  glyph.innerHTML = '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>' + (FILE_GLYPHS[kind] || "");
  item.title = label;  // the name is cut on a narrow card: the whole of it is in the tooltip
  const text = document.createElement("span");
  text.className = "file-card-text";
  const name = document.createElement("span");
  name.className = "file-card-name"; name.textContent = label;
  text.append(name);
  if (note) {
    const noteEl = document.createElement("span");
    noteEl.className = "file-card-path"; noteEl.textContent = note;
    text.append(noteEl);
  }
  item.replaceChildren(glyph, text);
  const extension = /\.([^.]+)$/.exec(label)?.[1];
  if (extension) {
    const tag = document.createElement("span");
    tag.className = "file-card-kind"; tag.textContent = extension.toUpperCase();
    item.append(tag);
  }
}

// A data file: the card plus the note and tooltip that say the model does not read it.
function fillDataFileCard(item, label) {
  item.classList.add("data-file");
  fillFileCard(item, label, tr("Data file, not processed directly"));
  item.title = tr("Data file: saved on the server and passed to the agent as a path, not processed directly");
}

// ---- chat media
// Where the bytes of a turn's `media` entry are: an older transcript keeps them inline as `data_url`, a newer one keeps a `ref`
// that the chat's media route serves. Both shapes are read forever.
function mediaSource(attachment, agentId, chatId) {
  if (attachment?.data_url) return attachment.data_url;
  if (!attachment?.ref) return "";
  if (agentId === undefined) agentId = state.agentId;  // the chat on screen, read only when a reference needs it
  if (chatId === undefined) chatId = state.chatId;
  if (agentId && chatId) {
    return `/api/agents/${encodeURIComponent(agentId)}/chats/${encodeURIComponent(chatId)}/media/${encodeURIComponent(attachment.ref)}`;
  }
  return "";
}
// ---- end chat media

// The player of a recording or an audio file, in a sent message and in the composer. A voice note is the file the recorder
// named after its length; its length is the one measured while recording, else read from the file by the player.
function isVoiceNote(attachment) {
  return globalThis.AttachmentCards.voiceNoteSeconds(attachment.name) !== null;
}
function audioPlayerFor(attachment, source) {
  const voice = isVoiceNote(attachment);
  return globalThis.AttachmentCards.buildAudioPlayer({
    src: source, voice, title: attachment.name || "audio", duration: attachment.duration_seconds || null,
    labels: { title: voice ? tr("Voice note") : attachment.name || "audio", play: tr("Play"), pause: tr("Pause"), seek: tr("Seek"), speed: tr("Playback speed") },
  });
}

// One attachment of a sent message. `data_url` or `ref` (kept on the turn) lets the person see or hear what was sent.
function attachmentView(attachment) {
  const label = attachment.name || attachment.modality || "attachment";
  const source = mediaSource(attachment);
  const kind = source && ["image", "audio", "video"].includes(attachment.modality) ? attachment.modality : null;
  const download = !kind && source && attachment.modality === "document";  // a file the agent sent
  const item = document.createElement(kind ? "div" : download ? "a" : "span");
  item.className = "attachment-name" + (kind ? ` attachment-${kind}` : "");
  if (download && (attachment.mime_type === "application/pdf" || /\.pdf$/i.test(label))) item.classList.add("attachment-pdf");
  item._attachment = attachment;
  if (!kind) {
    item.textContent = label;
    if (CARDLESS_MODALITIES.includes(attachment.modality)) return item;  // an old turn without its data: a plain chip
    if (attachment.modality === "data") fillDataFileCard(item, label);  // styled like the cards of files an agent hands over
    else fillFileCard(item, label, globalThis.FilePanel.formatSize(attachment.size), attachment.mime_type);
    if (download) { item.href = source; item.download = label; item.title = tr("Download"); }
    return item;
  }
  if (kind === "audio") {  // the custom player: a voice note shows "Voice note · 0:05", an uploaded file keeps its name
    const player = audioPlayerFor(attachment, source);
    item.classList.add("file-card");  // the same card shell as a document: the open button lands in the same place
    item.append(player.element);
    return item;
  }
  const media = document.createElement(kind === "image" ? "img" : kind);
  media.src = source;
  if (kind === "image") { media.alt = label; media.loading = "lazy"; }
  else { media.controls = true; media.preload = "metadata"; }
  const caption = document.createElement("span");
  caption.className = "attachment-label";
  caption.textContent = label;
  item.append(media, caption);
  return item;
}

// The model reads a recording as "[AUDIO] Audio transcription:\n<text>" appended to the message; the person sees the
// heard text as part of the message, like typed text, so only that heading is dropped when the turn's recordings carry
// the text. The
// "[FILE] Original of ..." lines tell the agent where an upload is saved; they are for the agent only and never shown.
// Chats written before the turn kept `uploads` still carry the stored name in the agent-only `[FILE] Original of ...` lines.
function uploadsFromText(content) {
  const text = Array.isArray(content) ? content.filter((p) => p?.type === "text").map((p) => p.text).join("\n") : content;
  if (typeof text !== "string") return [];
  const kinds = { data: new RegExp(`\\.(${DATA_EXTENSIONS.join("|")})$`, "i"), image: /\.(png|jpe?g|gif|webp|bmp|heic)$/i, audio: /\.(webm|ogg|oga|mp3|m4a|wav|opus)$/i, video: /\.(mp4|mov|mkv|avi)$/i };
  return [...text.matchAll(/^\[FILE\] Original of '(.*)' saved at .* \(read-only source address: uploads:[^/\n]+\/([^)\n]*)\)[ \t]*$/gm)].map((m) => ({
    name: m[1], file: m[2], modality: Object.keys(kinds).find((k) => kinds[k].test(m[1])) || "document",
  }));
}

function visibleUserText(text, media, dropAudioHeading = false) {
  // a message with an image or another file stores its content as a list of parts: clean each text part
  if (Array.isArray(text)) {
    const cleaned = text.map((part) => (part?.type === "text" ? { ...part, text: visibleUserText(part.text, media, dropAudioHeading) } : part));
    return cleaned.some((part, i) => part !== text[i] && part.text !== text[i].text) ? cleaned : text;
  }
  if (typeof text !== "string") return text;
  let shown = text.replace(/^\[FILE\] Original of '.*' saved at .* \(read-only source address: [^)\n]*\)[ \t]*$/gm, "")
    .replace(/^\[DATA\] '.*' is a data file the model does not read: .*$/gm, "");
  // a PDF reaches the model as "Attached document: <name>" + its page text; the person only sees the attached file
  if ((media || []).some((item) => item.modality === "document")) {
    shown = shown.replace(/^Attached document: [^\n]*\n[\s\S]*$/m, "");
  }
  for (const item of media || []) {
    if (item.modality === "audio" && item.transcript) shown = shown.split(`[AUDIO] Audio transcription:\n${item.transcript}`).join(item.transcript);
  }
  // a turn the server just wrote (no stored `media` to match yet): the heard text stays, only its heading goes
  if (dropAudioHeading) shown = shown.replace(/^\[AUDIO\] Audio transcription:\n/gm, "");
  return shown === text ? text : shown.replace(/\n{3,}/g, "\n\n").trim();
}

// The viewer: an image opens large, a PDF opens in the page; both can be downloaded. Images zoom (Panzoom) and, when the
// message has several, step with the arrow keys or the side buttons.
const VIEWER_IMAGE_SELECTOR = ".attachment-image img, .msg .body img";
const VIEWER_MIN_SCALE = 1;
const VIEWER_MAX_SCALE = 8;
const VIEWER_DRAG_PX = 4;  // a press that moved further than this was a drag, not a click
let viewerUrl = null;
let viewerPanzoom = null;
let viewerKind = "image";
let viewerImages = [];
let viewerIndex = 0;
let viewerPress = null;

// The pictures of one message, in page order, as {src, name}: the same ones a click opens (a linked picture is left alone).
function collectMessageImages(message) {
  if (!message) return [];
  return [...message.querySelectorAll(VIEWER_IMAGE_SELECTOR)].filter((image) => !image.closest("a")).map(viewerImageInfo);
}

function viewerImageInfo(image) {
  return { src: image.currentSrc || image.src, name: image.alt || image.closest(".attachment-image")?.querySelector(".attachment-label")?.textContent };
}

// The next index when stepping by `delta`: it stops at the ends (no wrap-around).
function stepViewerIndex(index, count, delta) {
  if (!count) return 0;
  return Math.min(count - 1, Math.max(0, index + delta));
}

function viewerHasArrows(count, kind = "image") {
  return kind === "image" && count > 1;
}

// What a key does in the viewer: "prev", "next", "zoom-in", "zoom-out", "reset" or null (leave the key alone).
function viewerKeyAction(key, { count = 1, kind = "image", typing = false, modifier = false } = {}) {
  if (typing || modifier || kind !== "image") return null;
  if (key === "ArrowLeft" || key === "ArrowRight") {
    if (!viewerHasArrows(count, kind)) return null;
    return key === "ArrowLeft" ? "prev" : "next";
  }
  if (key === "+" || key === "=") return "zoom-in";
  if (key === "-" || key === "_") return "zoom-out";
  if (key === "0") return "reset";
  return null;
}

// Ctrl+wheel (a trackpad pinch arrives the same way) zooms the picture, never the page; a plain wheel is left alone.
function viewerWheelAction(event, kind = "image") {
  return event.ctrlKey && kind === "image" ? "zoom" : null;
}

function resetViewerZoom() {
  viewerPanzoom?.reset({ animate: false });
}

function destroyViewerPanzoom() {
  if (viewerPanzoom) { viewerPanzoom.destroy(); viewerPanzoom = null; }
}

function zoomViewer(action) {
  if (!viewerPanzoom) return;
  if (action === "zoom-in") viewerPanzoom.zoomIn();
  else if (action === "zoom-out") viewerPanzoom.zoomOut();
  else if (action === "reset") viewerPanzoom.reset();
}

function updateViewerControls() {
  const arrows = viewerHasArrows(viewerImages.length, viewerKind);
  const zoomable = viewerKind === "image";
  $("viewer-prev").hidden = !arrows;
  $("viewer-next").hidden = !arrows;
  $("viewer-prev").disabled = viewerIndex <= 0;
  $("viewer-next").disabled = viewerIndex >= viewerImages.length - 1;
  const count = $("viewer-count");
  count.hidden = !arrows;
  count.textContent = arrows ? `${viewerIndex + 1} / ${viewerImages.length}` : "";
  for (const id of ["viewer-zoom-in", "viewer-zoom-out", "viewer-zoom-reset"]) $(id).hidden = !zoomable;
}

function showViewerImage({ src, name }) {
  const body = $("viewer-body");
  destroyViewerPanzoom();  // a new picture always starts unzoomed
  $("viewer-title").textContent = name || "";
  const image = element("img", { src, alt: name || "", draggable: false });
  body.replaceChildren(image);
  if (typeof Panzoom === "function") {
    viewerPanzoom = Panzoom(image, { minScale: VIEWER_MIN_SCALE, maxScale: VIEWER_MAX_SCALE, step: 0.4, panOnlyWhenZoomed: true, cursor: "zoom-in" });
    image.addEventListener("pointerdown", (event) => { viewerPress = { x: event.clientX, y: event.clientY }; });
    image.addEventListener("click", (event) => {
      const moved = viewerPress && Math.hypot(event.clientX - viewerPress.x, event.clientY - viewerPress.y) > VIEWER_DRAG_PX;
      viewerPress = null;
      if (moved || !viewerPanzoom) return;  // the end of a drag is not a click
      if (viewerPanzoom.getScale() > VIEWER_MIN_SCALE) viewerPanzoom.reset();
      else viewerPanzoom.zoomIn({ step: 1 });
    });
    image.addEventListener("dblclick", () => viewerPanzoom?.reset());
  }
  const download = $("viewer-download");
  download.href = src;
  download.download = name || "image";
}

function stepViewer(delta) {
  const next = stepViewerIndex(viewerIndex, viewerImages.length, delta);
  if (next === viewerIndex) return;
  viewerIndex = next;
  showViewerImage(viewerImages[viewerIndex]);
  updateViewerControls();
}

async function openViewer({ kind, src, name, images = null, index = 0 }) {
  if (IS_PANE) {  // a modal covers only its own page: the page that owns the layout shows the viewer over the whole window
    const abs = (value) => { try { return new URL(value, location.href).href; } catch { return value; } };
    if (kind === "pdf") SplitView.toParent({ action: "viewer", kind: "pdf", src: abs(src), name: name || "" });
    else {
      const list = images && images.length ? images : [{ src, name }];
      SplitView.toParent({ action: "viewer", kind: "image", images: list.map((item) => ({ src: abs(item.src), name: item.name || "" })), index });
    }
    return;
  }
  const dialog = $("viewer-dialog");
  const body = $("viewer-body");
  viewerKind = kind === "pdf" ? "pdf" : "image";
  destroyViewerPanzoom();
  if (kind === "pdf") {  // a data: URL is not allowed in a frame everywhere; a blob: URL of the same bytes is
    viewerImages = [];
    viewerIndex = 0;
    $("viewer-title").textContent = name || "";
    let href = src;
    try { href = URL.createObjectURL(await (await fetch(src)).blob()); viewerUrl = href; } catch { href = src; }
    body.replaceChildren(element("iframe", { src: href, title: name || "PDF" }));
    const download = $("viewer-download");
    download.href = href;
    download.download = name || "document.pdf";
  } else {
    viewerImages = images && images.length ? images : [{ src, name }];
    viewerIndex = Math.min(Math.max(0, index), viewerImages.length - 1);
    showViewerImage(viewerImages[viewerIndex]);
  }
  updateViewerControls();
  if (!dialog.open) dialog.showModal();
}

function closeViewer() {
  $("viewer-dialog").close();
}

$("viewer-close").addEventListener("click", closeViewer);
$("viewer-prev").addEventListener("click", () => stepViewer(-1));
$("viewer-next").addEventListener("click", () => stepViewer(1));
$("viewer-zoom-in").addEventListener("click", () => zoomViewer("zoom-in"));
$("viewer-zoom-out").addEventListener("click", () => zoomViewer("zoom-out"));
$("viewer-zoom-reset").addEventListener("click", () => zoomViewer("reset"));
$("viewer-dialog").addEventListener("click", (event) => { if (event.target === $("viewer-dialog")) closeViewer(); });
$("viewer-body").addEventListener("wheel", (event) => {
  if (!viewerWheelAction(event, viewerKind)) return;
  event.preventDefault();  // no page zoom
  viewerPanzoom?.zoomWithWheel(event);
}, { passive: false });
$("viewer-dialog").addEventListener("keydown", (event) => {
  const tag = event.target?.tagName;
  const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || !!event.target?.isContentEditable;
  const action = viewerKeyAction(event.key, { count: viewerImages.length, kind: viewerKind, typing, modifier: event.ctrlKey || event.metaKey || event.altKey });
  if (!action) return;
  event.preventDefault();
  if (action === "prev") stepViewer(-1);
  else if (action === "next") stepViewer(1);
  else zoomViewer(action);
});
$("viewer-dialog").addEventListener("close", () => {
  destroyViewerPanzoom();
  viewerImages = [];
  viewerIndex = 0;
  $("viewer-body").replaceChildren();
  if (viewerUrl) { URL.revokeObjectURL(viewerUrl); viewerUrl = null; }
});

// The time of a message shows on hover (CSS); on touch screens while a finger rests on it, and 1.2 s after.
function setMessageTime(el, iso) {
  const text = formatMessageTime(iso, new Date(), timeStyle());
  if (el && text) { el.dataset.time = text; el.dataset.iso = iso; }
}

{
  const box = $("messages");
  let shown = null, hideTimer = null, startX = 0, startY = 0;
  const hide = (delay) => {
    clearTimeout(hideTimer);
    const el = shown;
    hideTimer = setTimeout(() => { el?.classList.remove("time-shown"); if (shown === el) shown = null; }, delay);
  };
  box.addEventListener("touchstart", (event) => {
    const el = event.target.closest?.(".msg[data-time]");
    if (!el || !box.contains(el)) return;
    clearTimeout(hideTimer);
    shown?.classList.remove("time-shown");
    shown = el;
    el.classList.add("time-shown");
    startX = event.touches[0]?.clientX ?? 0;
    startY = event.touches[0]?.clientY ?? 0;
  }, { passive: true });
  box.addEventListener("touchmove", (event) => {
    const touch = event.touches[0];
    if (shown && touch && Math.hypot(touch.clientX - startX, touch.clientY - startY) > 10) hide(0);
  }, { passive: true });
  box.addEventListener("touchend", () => { if (shown) hide(1200); }, { passive: true });
  box.addEventListener("touchcancel", () => { if (shown) hide(0); }, { passive: true });
}

// one listener for every picture and PDF in the messages (sent attachments, files from the agent, markdown images)
$("messages").addEventListener("click", (event) => {
  const image = event.target.closest(VIEWER_IMAGE_SELECTOR);
  if (image && !image.closest("a")) {
    event.preventDefault();
    const images = collectMessageImages(image.closest(".msg"));
    const at = [...(image.closest(".msg")?.querySelectorAll(VIEWER_IMAGE_SELECTOR) || [])].filter((item) => !item.closest("a")).indexOf(image);
    openViewer({ kind: "image", ...viewerImageInfo(image), images: images.length ? images : null, index: Math.max(0, at) });
    return;
  }
  const pdf = event.target.closest("a.attachment-pdf");
  if (pdf) {
    event.preventDefault();
    openViewer({ kind: "pdf", src: pdf.href, name: pdf.download });
  }
});

// How many messages a chat opens with. The rest waits behind a bar at the top ("load earlier").
const CHAT_PAGE = 25;
const CHAT_MORE = 25;
const CHAT_LIST_LIMIT = 25;  // chats the sidebar shows to start with
const CHAT_LIST_MORE = 10;

// `?limit=` for a chat request: ask for as many messages as the open view already shows (never fewer than a page).
function chatQuery(limit = CHAT_PAGE) {
  return `?limit=${Math.max(CHAT_PAGE, limit)}`;
}

// The bar above the first drawn message: how many are left out and buttons to bring them in.
function updateHistoryBar(container) {
  container.querySelector(":scope > .history-bar")?.remove();
  const { hidden, total } = container.history;
  if (hidden <= 0) return;
  const bar = document.createElement("div");
  bar.className = "history-bar";
  const label = document.createElement("span");
  label.textContent = tr("{hidden} earlier messages not shown (of {total})", { hidden, total });
  const more = document.createElement("button");
  more.type = "button";
  more.textContent = tr("Load {count} more", { count: Math.min(CHAT_MORE, hidden) });
  more.addEventListener("click", () => loadEarlier(container, CHAT_MORE));
  bar.append(label, more);
  if (hidden > CHAT_MORE) {
    const all = document.createElement("button");
    all.type = "button";
    all.textContent = tr("Load all");
    all.addEventListener("click", () => loadEarlier(container, 5000));
    bar.append(all);
  }
  container.prepend(bar);
}

// Reading anchor: the one mechanism that keeps the reader's place when the layout changes under them (a turn's steps
// folding, a pane added or removed, the window or a pane resized and the text reflowing). The reader is "at" the first
// element that still reaches into the view, at `offset` px from the top of the view. After the layout changed, scrolling
// by how far that element moved puts it back at the same offset. A reader at the bottom has no anchor: they stay pinned.
// `rects` are the candidate elements' {top, bottom} in order; returns the index of the first one that reaches below
// `viewTop`, or -1.
function pickAnchor(rects, viewTop) {
  return rects.findIndex((rect) => rect.bottom > rect.top && rect.bottom > viewTop + 1);
}

// How many px the scroll box must move so an element that was `offset` below the top of the view is there again.
function anchorShift(elementTop, viewTop, offset) {
  return Math.round(elementTop - viewTop - offset);
}

// Loads older messages above the ones shown, keeping what the person is reading where it is.
async function loadEarlier(container, count) {
  const history = container.history;
  if (history.loading || history.hidden <= 0 || container !== state.view) return;
  history.loading = true;
  const bar = container.querySelector(":scope > .history-bar");
  bar?.querySelectorAll("button").forEach((button) => { button.disabled = true; });
  const { agentId, chatId } = { agentId: state.agentId, chatId: state.chatId };
  try {
    const data = await api(chatsUrl(`/${chatId}?limit=${count}&before=${history.firstIndex}`));
    if (container !== state.view || agentId !== state.agentId || chatId !== state.chatId) return;
    const box = $("messages");
    const keepFromBottom = box.scrollHeight - box.scrollTop;  // distance to the bottom stays: the new content grows above
    const older = document.createElement("div");
    older.className = "chat-view";
    drawMessages(older, data.messages, { usage: false });
    bar?.remove();
    container.prepend(...older.childNodes);
    history.hidden = data.window.hidden;
    history.firstIndex = data.window.first_index ?? history.firstIndex;
    history.total = data.window.total;
    container.historyLimit += data.messages.length;
    updateHistoryBar(container);
    stuckToBottom = false;  // the observer must not jump to the end for content added at the top
    box.scrollTop = box.scrollHeight - keepFromBottom;
    updateJumpLatest();
  } catch (err) {
    bar?.querySelectorAll("button").forEach((button) => { button.disabled = false; });
    addMessage("assistant", container).error(err);
  } finally {
    history.loading = false;
  }
}

// The end of a long chat is drawn first: `window` (from the server: {total, hidden, first_index}) says how many earlier
// messages are left out, and a bar above the first one loads them. `limit` is how many messages the view asks for again
// when the chat is reloaded (after a reply, an edit, a followed run), so a longer history the user opened stays open.
function renderMessages(messages, window = null, limit = CHAT_PAGE, keepPosition = false) {
  const box = $("messages");
  // a reload of the chat being read (after a reply ends) must not pull a reader who scrolled up back to the end
  const keep = keepPosition && !stuckToBottom ? box.scrollTop : null;
  const anchor = keep === null ? null : captureAnchor(box);
  const container = document.createElement("div");
  container.className = "chat-view";
  container.historyLimit = limit;
  container.history = { hidden: window?.hidden ?? 0, total: window?.total ?? messages.length, firstIndex: window?.first_index ?? null, loading: false };
  mountChatView(container);
  if (!messages.length && !(window?.total > 0)) container.append(emptyChatHero());
  drawMessages(container, messages, { usage: true });
  // the reply that just ended is redrawn from the saved history (always folded): the groups left open (the user was reading them) open again
  if (state.foldLast && !state.foldLast.fold && state.foldLast.key === chatKey(state.agentId, state.chatId) && Date.now() - state.foldLast.at < 20000 && state.preferences?.auto_fold_steps !== false) {
    const groups = [...[...container.querySelectorAll(":scope > .msg.assistant")].pop()?.querySelectorAll(":scope > details.steps-group") ?? []];
    for (const i of state.foldLast.open ?? groups.map((_, n) => n)) if (groups[i]) groups[i].open = true;
  }
  renderContextRing();
  updateHistoryBar(container);
  if (keep === null) scrollDown(true);
  else {
    stuckToBottom = false;
    box.scrollTop = keep;
    restoreAnchor(box, anchor);  // the redrawn chat can differ in height above the reader (folded steps)
    updateJumpLatest();
  }
}

// What an empty chat shows: the agent's name, large, over its picture faded behind it. It hides by itself (CSS) as soon
// as the chat has anything else in it, so sending the first message needs no code here.
function emptyChatHero() {
  const hero = document.createElement("div");
  hero.className = "empty-hero";
  hero.setAttribute("aria-hidden", "true");  // decoration: the header and the input already name the agent
  const name = currentAgentName();
  const view = avatarView(currentAgentAvatar(), name);
  if (view.src) {
    const image = document.createElement("img");
    image.className = "empty-hero-picture";
    image.alt = "";
    image.draggable = false;
    if (view.free) image.dataset.avatarStyle = "free";
    image.addEventListener("error", () => image.remove());
    // a small picture (pixel art, a 50 px sprite) stretched to the hero size must stay crisp, not blurred by smoothing
    image.addEventListener("load", () => { if (image.naturalWidth && image.naturalWidth < image.clientWidth) image.classList.add("crisp"); });
    image.src = view.src;
    hero.append(image);
  }
  const title = document.createElement("div");
  title.className = "empty-hero-name";
  title.textContent = name;
  hero.append(title);
  return hero;
}

// Draws stored messages into `parent`. `usage: false` (older messages loaded later) leaves the usage readout alone: it
// belongs to the latest reply.
// Stored error turns (a failed reply) still visible, one entry per distinct code (or message) with a count and the ids.
function groupErrorTurns(turns) {
  const groups = new Map();
  for (const turn of turns) {
    if (turn.role !== "error" || turn.dismissed || !turn.error) continue;
    const key = turn.error.code ? `code:${turn.error.code}` : `text:${turn.error.message ?? ""}`;
    const group = groups.get(key) ?? { error: turn.error, count: 0, ids: [], retryId: null };
    group.count += 1;
    if (turn.error_id) {
      group.ids.push(turn.error_id);
      if (turn.retryable === true) group.retryId = turn.error_id;
    }
    groups.set(key, group);
  }
  return [...groups.values()];
}

function chatErrorUrl({ agentId, chatId }, suffix) {
  return `/api/agents/${encodeURIComponent(agentId)}/chats/${encodeURIComponent(chatId)}/errors/${suffix}`;
}

function dismissReplyErrors(target, ids) {
  if (!ids.length || !isCurrent(target)) return;
  api(chatErrorUrl(target, "dismiss"), { method: "POST", body: JSON.stringify({ ids }) }).catch(() => {});
}

function drawStoredErrors(container, turns) {
  const target = { agentId: state.agentId, chatId: state.chatId, session: state.session, userId: state.user?.id };
  for (const group of groupErrorTurns(turns)) {
    const holder = document.createElement("div");
    holder.className = "msg assistant error-only stored-error";
    const card = errorCard(group.error, () => {
      holder.remove();
      dismissReplyErrors(target, group.ids);
    }, group.count, group.retryId ? () => retryChatError(target, group.retryId, () => holder.remove()) : null);
    holder.append(card);
    container.append(holder);
  }
}

function drawMessages(container, messages, { usage }) {
  let errors = [];
  const flushErrors = () => { if (errors.length) drawStoredErrors(container, errors); errors = []; };
  for (const m of messages) {
    if (m.role === "error") { errors.push(m); continue; }
    flushErrors();
    if (isWakeMessage(m)) {  // a subagent result, not something the user wrote
      container.append(m.source === "automation" ? automationRunBubble(m) : wakeBubble(m));
      continue;
    }
    const call = parseMentionCall(m);
    if (call) {  // the first turn of a chat an @mention opened
      container.append(mentionCallBubble(m, call));
      continue;
    }
    if (m.role === "compaction") {  // the older messages above reach the model only as a summary; they stay visible
      container.append(compactionDivider(m));
      continue;
    }
    const author = m.role === "assistant" && m.author_agent
      ? replyAuthor(m.author_agent, m.author_name, state.user?.agents, state.agentId)
      : m.role === "user" ? userAuthor(false, null, m) : null;
    const view = addMessage(m.role, container, author);
    setMessageTime(view.el, m.ts);
    if (m.role === "user" && m.index != null) setEditable(view.el, m.index);
    if (m.associative_skipped) view.memory({ state: "skipped" });
    else if (m.associative_matches != null) {
      view.memory({
        state: "done", matches: m.associative_matches,
        fragments: m.associative_fragments, query: m.associative_query,
      });
    }
    if (m.role === "assistant") {
      view.turnMetadata(m);
      if (m.media?.length) view.agentFiles(m.media);
      for (const step of historySteps(m)) {
        if (step.type === "reasoning") view.thinking(step.text);
        else if (step.type === "tool") view.action(step.action);
        else view.text(step.text);
      }
    } else {
      view.text(visibleUserText(m.content, m.media), m.uploads?.length ? m.uploads : uploadsFromText(m.content));
      if (m.media?.length) view.attachments(m.media, m.uploads?.length ? m.uploads : uploadsFromText(m.content));
    }
    if (m.interrupted) view.interrupted(null, m.interrupted_by);
    if (m.role === "assistant" && state.preferences?.auto_fold_steps !== false) foldReplySteps(view.el, { history: true });  // saved replies show their steps folded
    if (!usage) continue;
    if (m.role === "assistant" && state.chatId) {
      const key = chatKey(state.agentId, state.chatId);
      const data = m.usage_data || (m.usage?.in != null ? { context_tokens: m.usage.in, max_context: null, out: m.usage.out ?? null, cache_read: m.usage.cache_read ?? null, cache_write: m.usage.cache_write ?? null } : null);
      if (data) state.contexts.set(key, data);
    }
    if (m.usage_report) showUsage(m.usage_report);
    else if (m.role === "assistant" && m.usage?.in != null) {
      const output = m.usage.out == null ? "unknown" : m.usage.out;
      showUsage(
        `in ${thousands(m.usage.in)} · out ${m.usage.out == null ? output : thousands(m.usage.out)}\n`
        + "Detailed context breakdown is unavailable for this older reply."
      );
    }
  }
  flushErrors();
}

// ------------------------------------------------------------------ editing earlier messages

// Marks a user bubble as editable: `index` is the turn's position in the stored chat file.
function setEditable(el, index) {
  el.dataset.index = index;
  if (el.querySelector(":scope > .msg-edit")) return;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "msg-edit";
  button.innerHTML = ICONS.pencil;
  button.title = tr("Edit message");
  button.setAttribute("aria-label", tr("Edit message"));
  button.disabled = state.busy || state.modelBusy;
  button.addEventListener("click", () => startEdit(el));
  el.prepend(button);
}

// While a reply streams the edit buttons are disabled (the server could cancel it, but a disabled button is simpler).
function updateEditButtons() {
  for (const button of document.querySelectorAll(".msg-edit")) button.disabled = state.busy || state.modelBusy;
}

// Number of stored messages shown after a bubble (RECALL's own command replies are not stored).
function messagesAfter(el) {
  let count = 0;
  for (let next = el.nextElementSibling; next; next = next.nextElementSibling) {
    if (next.classList.contains("msg") && !next.classList.contains("command")) count++;
  }
  return count;
}

// A chip of the edit form: a name and a cross that takes it out (the same look as a file waiting to be sent).
function editChip(label, onRemove) {
  const row = document.createElement("span");
  row.className = "pending-attachment msg-edit-recording";
  const name = document.createElement("span");
  name.textContent = label;
  const remove = document.createElement("button");
  remove.type = "button";
  remove.textContent = "×";
  remove.title = tr("Remove {name}", { name: label });
  remove.setAttribute("aria-label", remove.title);
  remove.addEventListener("click", () => { onRemove(); row.remove(); });
  row.append(name, remove);
  return row;
}

function startEdit(el) {
  if (state.busy || state.modelBusy || el.classList.contains("editing")) return;
  const body = el.querySelector(":scope > .body");
  const index = Number(el.dataset.index);
  const form = document.createElement("div");
  form.className = "msg-edit-form";
  const field = document.createElement("textarea");
  field.value = body.textContent;
  field.rows = Math.min(10, Math.max(2, field.value.split("\n").length));
  field.setAttribute("aria-label", tr("Edit message text"));
  const after = messagesAfter(el);
  const notice = document.createElement("div");
  notice.className = "msg-edit-notice";
  notice.setAttribute("role", "status");
  notice.textContent = after === 0 ? "" : after === 1
    ? tr("This removes the message after it.") : tr("This removes the {count} messages after it.", { count: after });
  const actions = document.createElement("div");
  actions.className = "msg-edit-actions";
  const save = document.createElement("button");
  save.type = "button";
  save.textContent = tr("Save and resend");
  const cancel = document.createElement("button");
  cancel.type = "button";
  cancel.className = "secondary";
  cancel.textContent = tr("Cancel editing");
  actions.append(save, cancel);
  form.append(field, notice, actions);
  // the heard text is already part of the message text in the one box; each recording can still be removed
  const recordingEdits = [];
  const attachmentRow = document.createElement("div");
  attachmentRow.className = "msg-edit-recordings";
  for (const item of el.querySelectorAll(".message-attachments .attachment-audio")) {
    // the same chip as a file waiting to be sent: its name and a cross to discard it
    const row = document.createElement("span");
    row.className = "pending-attachment msg-edit-recording";
    const name = document.createElement("span");
    name.textContent = item._attachment?.name || tr("voice message");
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "×";
    remove.title = tr("Remove {name}", { name: name.textContent });
    remove.setAttribute("aria-label", remove.title);
    const entry = { item, row, removed: false, transcript: item._attachment?.transcript || "" };
    remove.addEventListener("click", () => {
      entry.removed = true;
      // removing a recording takes its heard text out of the box
      if (entry.transcript) field.value = field.value.split(entry.transcript).join("").replace(/\n{3,}/g, "\n\n").trim();
      row.remove();
    });
    row.append(name, remove);
    recordingEdits.push(entry);
    attachmentRow.append(row);
  }
  // every other attachment gets the same chip; removing it sends a drop for it, and files added here join the rest
  const fileEdits = [];
  const seenKinds = {};
  for (const item of el.querySelectorAll(".message-attachments .attachment-name")) {
    const modality = item._attachment?.modality;
    if (!["image", "video", "document", "data"].includes(modality)) continue;
    const position = seenKinds[modality] = (seenKinds[modality] ?? -1) + 1;
    const entry = { item, modality, index: position, removed: false };
    entry.row = editChip(item._attachment.name || modality, () => { entry.removed = true; });
    fileEdits.push(entry);
    attachmentRow.append(entry.row);
  }
  const added = [];
  const renderAdded = () => {
    for (const row of attachmentRow.querySelectorAll(".msg-edit-new")) row.remove();
    for (const attachment of added) {
      const row = editChip(attachment.name, () => { added.splice(added.indexOf(attachment), 1); });
      row.classList.add("msg-edit-new");
      attachmentRow.append(row);
    }
  };
  const picker = document.createElement("input");
  picker.type = "file";
  picker.multiple = true;
  picker.hidden = true;
  picker.accept = $("file-input").accept;
  const attach = document.createElement("button");
  attach.type = "button";
  attach.className = "secondary";
  attach.textContent = tr("Add file");
  attach.addEventListener("click", () => picker.click());
  picker.addEventListener("change", async () => {
    const files = [...picker.files];
    picker.value = "";
    try {
      const incoming = await readValidFiles(files, [...added, ...state.attachments]);
      added.push(...incoming);
      renderAdded();
    } catch (err) {
      notice.textContent = err.message;
    }
  });
  actions.prepend(attach, picker);
  form.insertBefore(attachmentRow, field);
  field.rows = Math.min(12, Math.max(2, field.value.split("\n").length));
  const close = () => {
    form.remove();
    body.hidden = false;
    el.classList.remove("editing");
    el.querySelector(":scope > .msg-edit")?.focus();
  };
  const submit = () => {
    const text = field.value.trim();
    const edited = new Map(recordingEdits.map((entry) => [entry.item, entry]));
    const recordings = recordingEdits.map((entry) => (entry.removed ? null : ""));
    const attachments = [...el.querySelectorAll(".message-attachments .attachment-name")]
      .filter((n) => !edited.get(n)?.removed)
      .map((n) => {
        const attachment = n._attachment ?? { name: n.textContent };
        if (!edited.has(n)) return attachment;
        const { transcript, ...player } = attachment;  // the heard text now lives in the message text
        return player;
      });
    if (!text && !attachments.length && !added.length) return;
    if (state.busy || state.modelBusy) return;
    const drops = fileEdits.filter((entry) => entry.removed).map(({ modality, index }) => ({ modality, index }));
    const shown = [...attachments.filter((n) => !fileEdits.some((entry) => entry.removed && entry.item === n)), ...added];
    dispatchMessage(text, added, {
      index, el, shown, drops, recordings: recordingEdits.length ? recordings : null, transcriptsInText: recordingEdits.length > 0,
    });
  };
  save.addEventListener("click", submit);
  cancel.addEventListener("click", close);
  field.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      e.preventDefault();
      close();
    } else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      submit();
    }
  });
  el.classList.add("editing");
  body.hidden = true;
  body.after(form);
  field.focus();
  field.setSelectionRange(field.value.length, field.value.length);
}

// Once a reply is stored, give the bubbles added live their stored index so they can be edited too. The end of the
// reply (`done`) already carries what is needed (`request.stored`: user turns with their index, the window, the turn
// count), so the chat is read again only when it did not come. Returns true when the stored user turns matched the bubbles.
async function syncEditIndexes(request) {
  const data = request.stored ?? await api(chatsUrl(`/${request.chatId}${chatQuery(state.view?.historyLimit)}`));
  if (!isCurrent(request) || isGenerating(request.agentId, request.chatId)) return false;
  // pair user bubbles with the stored user messages in order; the assistant bubbles are left out of the count on
  // purpose: a stopped, steered or failed reply can leave more or fewer of them than stored turns, and a mismatch
  // there used to leave every edit button without its index until the page was reloaded
  const bubbles = [...state.view.querySelectorAll(":scope > .msg.user")];
  const stored = data.messages.filter((m) => m.role === "user" && !isWakeMessage(m));
  // the window leaves out the START of the chat only: when it holds fewer messages than are drawn (a reply added since),
  // the last ones still pair up, so count from the end
  const skip = Math.max(0, bubbles.length - stored.length);
  if (stored.length > bubbles.length || (data.window?.hidden === 0 && skip !== 0)) return false;
  bubbles.slice(skip).forEach((el, position) => {
    if (stored[position].index != null) setEditable(el, stored[position].index);
  });
  return true;
}

// 12345 -> "12.345": token counts are easier to read with thousands dots
function thousands(value) {
  return String(value).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

// The report to show for a chat: its last known one, never another chat's (null when it has none).
function lastUsageReport(usages, key) {
  return key && usages.get(key) ? usages.get(key) : null;
}

// Keeps the open chat's report for later (metrics); nothing shows it: the panel under the composer is the approval mode now.
function showUsage(report) {
  if (state.chatId) state.usages.set(chatKey(state.agentId, state.chatId), report);
}

// ------------------------------------------------------------------ terminal approvals

// "Dangerous command" for an action the policy flags, "Approval required" for one the agent's approvals setting asks about.
function approvalTitle(approval) {
  return approval?.risk === "dangerous" ? tr("Dangerous command") : tr("Approval required");
}

// Seconds left as m:ss; never negative.
function formatCountdown(seconds) {
  const total = Math.max(0, Math.ceil(Number(seconds) || 0));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

// The countdown text of a card: "No expiry" when the user chose cards that never expire (`expires_at` null).
function approvalCountdownText(expiresAt, nowMs, translate = tr) {
  return approvalExpires(expiresAt) ? formatCountdown(approvalRemaining(expiresAt, nowMs)) : translate("No expiry");
}

// Whether a card has an expiry at all (the server sends `expires_at: null` for a card that never expires).
function approvalExpires(expiresAt) {
  return expiresAt !== null && expiresAt !== undefined;
}

// Whole seconds until `expiresAt` (epoch seconds) at `nowMs` (epoch milliseconds); 0 once it has passed.
function approvalRemaining(expiresAt, nowMs) {
  const left = Math.ceil(Number(expiresAt) - nowMs / 1000);
  return Number.isFinite(left) ? Math.max(0, left) : 0;
}

// The outcome kind an `approval_resolved` event shows: the reason (timeout, cancel, shutdown) wins over the decision.
function approvalOutcome(decision, reason) {
  if (reason === "timed out") return "timed_out";
  if (reason === "cancelled" || reason === "service shutdown") return "cancelled";
  return decision === "approved" ? "approved" : "denied";
}

// The approve buttons a card offers, from its `options` (approve scopes; a card without them offers `once` only).
// The first one is the primary button; "Approve" keeps its short label while it is the only choice.
function approvalScopeButtons(approval) {
  const offered = Array.isArray(approval?.options) && approval.options.length ? approval.options : ["once"];
  const labels = {
    once: offered.length > 1 ? tr("Approve once") : tr("Approve"),
    session: tr("Always in this session"),
    agent: tr("Always for this agent"),
  };
  return ["once", "session", "agent"].filter((scope) => offered.includes(scope)).map((scope) => ({ scope, label: labels[scope] }));
}

// " (this session)" / " (always for this agent)" after the outcome of an approval that was remembered; "" otherwise.
function approvalScopeSuffix(scope) {
  if (scope === "session") return ` (${tr("this session")})`;
  if (scope === "agent") return ` (${tr("always for this agent")})`;
  return "";
}

function approvalOutcomeLabel(kind) {
  switch (kind) {
    case "approved": return tr("approved");
    case "denied": return tr("denied");
    case "timed_out": return tr("timed out");
    case "cancelled": return tr("cancelled");
    case "expired": return tr("expired");
    default: return tr("resolved");
  }
}

// One line for a settled card: "Approved: terminal [local] first 60 chars of the command".
function approvalSummary(approval, kind, max = 60) {
  const command = String(approval?.command ?? "").replace(/\s+/g, " ").trim();
  const short = command.length > max ? `${command.slice(0, max)}…` : command;
  const backend = approval?.backend ? ` [${approval.backend}]` : "";
  return `${approvalOutcomeLabel(kind)}: ${approval?.tool ?? ""}${backend} ${short}`.trim();
}

// Position of the tool step an approval belongs to: same tool and the same command (the pending list cuts commands short).
// `steps` is [{name, command}] in display order; -1 when none matches.
function approvalStepIndex(steps, approval) {
  const command = String(approval?.command ?? "");
  return steps.findIndex((step) => step.name === approval?.tool && command !== ""
    && (String(step.command ?? "") === command || String(step.command ?? "").startsWith(command)));
}

function approvalPendingLabel(count) {
  return count === 1
    ? tr("1 approval pending, jump to it")
    : tr("{count} approvals pending, jump to it", { count });
}

// Splits a message's text at the given offsets: segment i is raw[starts[i]] up to raw[starts[i + 1]].
function textSegments(raw, starts) {
  return starts.map((start, i) => raw.slice(start, i + 1 < starts.length ? starts[i + 1] : undefined));
}

// ------------------------------------------------------------------ reply timeline
// A reply is an ordered list of segments: {type: "reasoning", text}, {type: "text", text} and {type: "tool", action}.
// The stored form (message.timeline) has {type: "tool", index} into message.actions instead of the action itself.
// Same rules as src/core/timeline.py: chunks of one kind merge, a tool step or the other kind starts a new segment,
// and a whitespace-only chunk never opens a segment.

// The kind a chunk lands in after `last`, or null when it is dropped (whitespace that would open a segment).
function timelineKind(last, kind, chunk) {
  if (kind === "tool") return kind;
  if (!String(chunk ?? "")) return null;
  if (last === kind) return kind;
  return String(chunk).trim() ? kind : null;
}

function timelineStep(segments, kind, payload) {
  const last = segments[segments.length - 1];
  if (timelineKind(last?.type, kind, payload) === null) return segments;
  if (kind === "tool") segments.push({ type: "tool", action: payload });
  else if (last?.type === kind) last.text += payload;
  else segments.push({ type: kind, text: String(payload) });
  return segments;
}

// Segments from a sequence of stream events [{kind, payload}] (reasoning/text chunks and tool actions).
function buildTimeline(events) {
  const segments = [];
  for (const { kind, payload } of events) {
    if (kind === "reasoning" || kind === "text" || kind === "tool") timelineStep(segments, kind, payload);
  }
  return segments;
}

// ---- live tool steps: a step exists from its `tool_start` event, the final `tool` event completes the SAME step.
// A step is {id, phase: "running" | "done" | "failed" | "stopped", action, startedAt}; the helpers are pure.
function toolStepStart(payload, nowMs = Date.now()) {
  const { id, name, arguments: args } = payload ?? {};
  return { id: id == null ? "" : String(id), phase: "running", action: { name, arguments: args ?? {}, pending: true, startedAt: nowMs }, startedAt: nowMs };
}

// Index of the step a final `tool` payload completes: same call id, else (no id) the oldest running step of that name.
function findToolStep(steps, payload) {
  if (payload?.id != null && payload.id !== "") {
    const index = steps.findIndex((step) => step.id === String(payload.id));
    if (index >= 0) return index;
  }
  if (payload?.id != null && payload.id !== "") return -1;
  return steps.findIndex((step) => step.phase === "running" && step.action?.name === payload?.name);
}

// The step after its final event: "failed" when the tool reported an error, else "done".
function toolStepFinish(step, payload) {
  const { id: _id, ...action } = payload ?? {};
  if (step.action?.taskId && !action.taskId) action.taskId = step.action.taskId;  // bound by a `task_started` event
  return { ...step, phase: payload?.error ? "failed" : "done", action };
}

// Badge and tooltip for the approval source saved with a tool step (`action.approval`).
// Reviewer approvals and user approvals get a badge; rules, default policy and unrestricted mode do not (a rule's
// source is only noted inside the opened step, see `ruleApprovalNote`).
function autoApprovalBadge(approval, translate = (text) => text) {
  if (!approval || typeof approval !== "object") return null;
  switch (approval.kind) {
    case "reviewer": return { text: translate("auto-approved"), title: typeof approval.explanation === "string" && approval.explanation ? `${translate("Auto-approved by the reviewer")}: ${approval.explanation}` : translate("Auto-approved by the reviewer") };
    case "user": {
      const scope = approval.scope === "session" ? translate("Approved by you for this session") : approval.scope === "agent" ? translate("Approved by you, always for this agent") : translate("Approved by you");
      return { text: translate("approved by you"), title: scope };
    }
    default: return null;
  }
}

// Text for the opened step when a rule allowed the command ("" otherwise): no badge on the line, just this note.
function ruleApprovalNote(approval, translate = (text) => text) {
  if (approval?.kind !== "rule") return "";
  const rule = typeof approval.rule === "string" ? approval.rule : "";
  return rule ? translate("Allowed by rule {rule}", { rule }).replace("{rule}", rule) : translate("Allowed by the agent rules");
}

// The reviewer's failure reason (fixed English texts of the server with a variable tail) in the user's language.
function reviewFailureReason(reason, translate = (text) => text) {
  const text = String(reason ?? "");
  const rules = [
    [/^timed out after (\S+)s$/, "The review timed out after {value}s"],
    [/^no valid decide call after (\d+) attempts$/, "The reviewer gave no valid answer after {value} attempts"],
    [/^env var (\S+) is not set$/, "The reviewer's API key is not set ({value})"],
    [/^review crashed: (.*)$/, "The review crashed: {value}"],
    [/^review failed: (.*)$/, "The review failed: {value}"],
    [/^review unavailable: (.*)$/, "The review is unavailable: {value}"],
  ];
  for (const [pattern, template] of rules) {
    const found = pattern.exec(text);
    if (found) return translate(template).replace("{value}", found[1]);
  }
  return text;
}

// A `task_started` event ({task_id, goal}) names the task a still-running `task_start` step launched: binds it to the
// oldest running, unbound task_start step with the same goal (else the oldest unbound one). {steps, index}; index -1 = none.
function toolStepBindTask(steps, payload) {
  const taskId = payload?.task_id;
  if (typeof taskId !== "string" || !taskId) return { steps, index: -1 };
  if (steps.some((step) => step.action?.taskId === taskId)) return { steps, index: -1 };  // a replayed duplicate
  const goal = String(payload?.goal ?? "").replace(/\s+/g, " ").trim();
  const open = (step) => step.phase === "running" && step.action?.name === "task_start" && !step.action.taskId;
  const same = (step) => String(step.action?.arguments?.goal ?? "").replace(/\s+/g, " ").trim().slice(0, 300) === goal;
  let index = steps.findIndex((step) => open(step) && same(step));
  if (index < 0) index = steps.findIndex(open);
  if (index < 0) return { steps, index: -1 };
  return { steps: steps.map((step, i) => (i === index ? { ...step, action: { ...step.action, taskId } } : step)), index };
}

// A step still running when the stream ends or the turn is interrupted will not finish any more.
function toolStepStop(step) {
  return step.phase === "running" ? { ...step, phase: "stopped" } : step;
}

// Seconds a running step has been going ("" once it is not running), e.g. 7 -> "7s", 75 -> "1m 15s".
function toolStepElapsed(step, nowMs) {
  if (step.phase !== "running") return "";
  const total = Math.max(0, Math.floor((nowMs - step.startedAt) / 1000));
  return total < 60 ? `${total}s` : `${Math.floor(total / 60)}m ${String(total % 60).padStart(2, "0")}s`;
}

// Applies one stream event to the list of steps: returns {steps, index} (index of the touched step).
// A final `tool` without a matching start (older server, replies that are not streamed) becomes a finished step.
function toolStepsApply(steps, kind, payload, nowMs = Date.now()) {
  if (kind === "tool_start") {
    const existing = steps.findIndex((step) => step.id && step.id === String(payload?.id));
    if (existing >= 0) return { steps, index: existing };  // a replayed duplicate
    return { steps: [...steps, toolStepStart(payload, nowMs)], index: steps.length };
  }
  const index = findToolStep(steps, payload);
  if (index < 0) {
    const { id: _id, ...action } = payload ?? {};
    const step = { id: payload?.id == null ? "" : String(payload.id), phase: payload?.error ? "failed" : "done", action, startedAt: nowMs };
    return { steps: [...steps, step], index: steps.length };
  }
  return { steps: steps.map((step, i) => (i === index ? toolStepFinish(step, payload) : step)), index };
}

// What to draw for a stored message, in order. Messages saved before `timeline` existed keep the old layout:
// thinking, then every tool step, then the text.
function historySteps(message) {
  const actions = message.actions ?? [];
  const content = message.content;
  if (message.role !== "assistant" || !Array.isArray(message.timeline) || !message.timeline.length) {
    const steps = [];
    if (message.reasoning) steps.push({ type: "reasoning", text: message.reasoning });
    for (const action of actions) steps.push({ type: "tool", action });
    steps.push({ type: "text", text: content });
    return steps;
  }
  const steps = [];
  const shown = new Set();
  for (const segment of message.timeline) {
    if (segment.type === "tool") {
      if (actions[segment.index] && !shown.has(segment.index)) {
        shown.add(segment.index);
        steps.push({ type: "tool", action: actions[segment.index] });
      }
    } else if (segment.type === "reasoning" || segment.type === "text") {
      steps.push({ type: segment.type, text: segment.text ?? "" });
    }
  }
  actions.forEach((action, index) => { if (!shown.has(index)) steps.push({ type: "tool", action }); });
  return steps;
}

// First words of a thinking segment on one line, for its collapsed header.
function thinkingPreview(text, max = 90) {
  const line = String(text ?? "").replace(/\s+/g, " ").trim();
  return line.length > max ? `${line.slice(0, max)}…` : line;
}

// One-line view of a tool call: name, backend (terminal) and a short summary of the arguments.
// `line` is the first line of a command or a key=value list; `full` is the tooltip.
// An MCP tool is named `<server_id>__<tool>` for the model (no built-in tool has "__"). For display, split it
// into the server, shown as a highlighted chip with its catalog name when known, and the server's own tool name.
function mcpToolParts(name) {
  const cut = String(name ?? "").indexOf("__");
  if (cut <= 0) return null;
  const serverId = name.slice(0, cut);
  const tool = name.slice(cut + 2);
  if (!/^[a-z][a-z0-9_]{0,31}$/.test(serverId) || !tool) return null;
  const servers = typeof state !== "undefined" && Array.isArray(state.mcpServers) ? state.mcpServers : [];
  const server = servers.find((item) => item.id === serverId);
  return { serverId, server: server?.name || serverId, tool };
}

function actionSummary(action) {
  const args = action?.arguments && typeof action.arguments === "object" ? action.arguments : {};
  const backend = typeof args.backend === "string" ? args.backend : "";
  const one = (value) => String(value).replace(/\s+/g, " ").trim();
  let line;
  if (typeof args.command === "string") {
    line = one(args.command.split(/\r?\n/).find((part) => part.trim()) ?? "");
  } else {
    line = Object.entries(args).filter(([key]) => key !== "backend")
      .map(([key, value]) => `${key}=${one(typeof value === "string" ? value : JSON.stringify(value))}`).join(", ");
  }
  const full = `${action?.name ?? ""}${backend ? ` [${backend}]` : ""}\n${actionArgsText(action)}`.trim();
  const mcp = mcpToolParts(action?.name);
  return {
    name: mcp ? mcp.tool : String(action?.name ?? ""), mcp, backend, line,
    full: full.length > 2000 ? `${full.slice(0, 2000)}…` : full,
  };
}

// The arguments as a block: a lone command as it is (newlines kept), anything else as indented JSON.
function actionArgsText(action) {
  const args = action?.arguments ?? {};
  const keys = Object.keys(args).filter((key) => key !== "backend");
  if (keys.length === 1 && keys[0] === "command" && typeof args.command === "string") return args.command;
  return keys.length ? JSON.stringify(Object.fromEntries(keys.map((key) => [key, args[key]])), null, 2) : "";
}

// A collapsible thinking segment: one line (label + first words) when closed, a capped scrolling block when open.
function thinkingPlainText(body) {
  const copy = body.cloneNode(true);
  copy.querySelectorAll(".code-copy, .code-lang").forEach((node) => node.remove());
  copy.querySelectorAll("p, li, pre, blockquote, h1, h2, h3, h4, h5, h6, br").forEach((node) => node.append(" "));
  return copy.textContent;
}

function thinkingSegment(provider = null) {
  const isSummary = provider === "chatgpt_subscription";
  const node = document.createElement("details");
  node.className = "thinking";
  node.open = prefs.thinkingOpen;
  const summary = document.createElement("summary");
  const preview = document.createElement("span");
  preview.className = "thinking-preview";
  summary.append(Object.assign(document.createElement("span"), { className: "thinking-label", textContent: tr(isSummary ? "Reasoning summary" : "Thinking") }), preview);
  // a user click on the summary sets the preference for every thinking block
  summary.addEventListener("click", () => {
    prefs.thinkingOpen = !node.open;
    localStorage.setItem("thinkingOpen", prefs.thinkingOpen);
  });
  const body = document.createElement("div");
  body.className = isSummary ? "thinking-text thinking-markdown" : "thinking-text";
  node.append(summary, body);
  return {
    node,
    set(text) {
      if (isSummary) renderMarkdown(body, text);
      else body.textContent = text;
      // The preview reads sanitized rendered text, not Markdown syntax or HTML.
      preview.textContent = text ? `· ${thinkingPreview(isSummary ? thinkingPlainText(body) : text)}` : "";
    },
  };
}

// ---- task cards: pure helpers (loaded without the DOM by tests/web/js/test_task_cards.cjs)
const TASK_FINAL = ["done", "failed", "cancelled", "timed_out"];
const TASK_STATUS_LABELS = { starting: "Starting", stopped: "Stopped", running: "Running", done: "Done", failed: "Failed", cancelled: "Cancelled", timed_out: "Timed out", awaiting_approval: "Awaiting approval", awaiting_approval_web: "Awaiting approval (answer it in the web)", awaiting_approval_telegram: "Awaiting approval (answer it in Telegram)" };

// The line above the command of an approval asked by a subagent task: "Task <title> (ephemeral|<agent>) wants to run:".
// `translate` (tr in the page) maps the English template and its values to the user's language; '' for a normal approval.
function approvalTaskLabel(approval, translate = (template, values) => template.replace(/\{(\w+)\}/g, (_, key) => values[key])) {
  const task = approval?.task;
  if (!task || typeof task !== "object" || !task.id) return "";
  return translate("Task {title} ({worker}) wants to run:", { title: String(task.title || task.id), worker: String(task.worker || "ephemeral") });
}

// The status a task card shows: a running task whose worker waits for the user's approval says so.
function taskDisplayStatus(record) {
  if (record?.status !== "running" || !(Number(record?.awaiting_approval) > 0)) return record?.status ?? "";
  // a task run by the other process (web or Telegram) asks there: approvals are never relayed across channels
  const elsewhere = record?.approval_elsewhere;
  return elsewhere === "web" || elsewhere === "telegram" ? `awaiting_approval_${elsewhere}` : "awaiting_approval";
}

function taskIsFinal(status) {
  return TASK_FINAL.includes(status);
}

// The English template of a status badge (callers pass it through tr()).
function taskStatusLabel(status) {
  return TASK_STATUS_LABELS[status] ?? "Unknown";
}

// 45 -> "45s", 185 -> "3m 05s", 3720 -> "1h 02m"; null when the time is unknown.
function formatElapsed(seconds) {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds < 0) return "";
  const total = Math.floor(seconds);
  const two = (value) => String(value).padStart(2, "0");
  if (total < 60) return `${total}s`;
  if (total < 3600) return `${Math.floor(total / 60)}m ${two(total % 60)}s`;
  return `${Math.floor(total / 3600)}h ${two(Math.floor((total % 3600) / 60))}m`;
}

// Active seconds of a task (time awaiting approvals excluded, like its limit): fixed once it ended, otherwise counted
// up from its start. `paused_s` are the finished waits, `waiting_since` the open one (the counter stands still), and
// `pause_cap_s` the most that can be excluded; the server value is the fallback.
function taskElapsed(record, nowMs) {
  if (!record) return null;
  if (!taskIsFinal(record.status) && record.started_at && Number.isFinite(Date.parse(record.started_at))) {
    const since = Date.parse(record.waiting_since);
    let paused = (Number(record.paused_s) || 0) + (Number.isFinite(since) ? Math.max(0, (nowMs - since) / 1000) : 0);
    if (Number(record.pause_cap_s) > 0) paused = Math.min(paused, Number(record.pause_cap_s));
    return Math.max(0, Math.round((nowMs - Date.parse(record.started_at)) / 1000 - paused));
  }
  return typeof record.elapsed_s === "number" ? record.elapsed_s : null;
}

// The tray time of a row: the stopped counter says why it stands still.
function taskTrayTime(row) {
  return row.awaitingApproval ? `${row.elapsed} · ${tr(TASK_STATUS_LABELS.awaiting_approval)}` : row.elapsed;
}

function taskResultJson(action) {
  const value = action?.result;
  if (value && typeof value === "object") return value;
  if (typeof value !== "string") return null;
  try {
    const parsed = JSON.parse(value);
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch {
    // stored tool results are truncated, so a long `wait=true` result is no longer valid JSON: keep its id and status
    const id = /"id":\s*"([0-9a-f]{12})"/.exec(value)?.[1];
    if (!id) return null;
    const status = /"status":\s*"([a-z_]+)"/.exec(value)?.[1];
    return status ? { id, status } : { id };
  }
}

function isTaskStartAction(action) {
  return action?.name === "task_start";
}

// The task id a stored `task_start` step returned; null when the launch failed (no task exists).
function taskActionId(action) {
  const id = taskResultJson(action)?.id ?? action?.taskId;  // `taskId`: bound by `task_started` while the call still runs
  return typeof id === "string" && id ? id : null;
}

// Fallback for a running `task_start` step that has no id: the newest running task of this chat with the same goal
// (else title) that no other card shows. `records` are task records, `bound` the ids the other cards already hold.
function taskUnboundMatch(records, bound, action) {
  const args = action?.arguments && typeof action.arguments === "object" ? action.arguments : {};
  const norm = (value) => String(value ?? "").replace(/\s+/g, " ").trim();
  const goal = norm(args.goal);
  if (!goal) return null;
  const free = [...records].filter((r) => r && !bound.has(r.id) && !taskIsFinal(r.status));
  const same = free.filter((r) => norm(r.goal) === goal || (r.goal && goal.startsWith(norm(r.goal))) || norm(r.title) === norm(goal.length > 80 ? `${goal.slice(0, 79)}…` : goal));
  same.sort((a, b) => String(b.created_at ?? b.started_at ?? "").localeCompare(String(a.created_at ?? a.started_at ?? "")));
  return same[0] ?? null;
}

// What a card shows: from the task record when known, else from the step itself. `listed` says that the chat's task
// list was already fetched, so a task that is still missing there no longer exists.
function taskCardState(record, action, nowMs, listed = false) {
  const args = action?.arguments && typeof action.arguments === "object" ? action.arguments : {};
  const goal = String(args.goal ?? "").replace(/\s+/g, " ").trim();
  const pending = action?.pending === true;  // live step: `task_start` was called and has not returned yet
  const stopped = action?.stopped === true;   // the stream ended before it returned
  const launchFailed = !pending && !stopped && !taskActionId(action);
  let status = record?.status ?? (pending ? "starting" : stopped ? "stopped" : launchFailed ? "failed" : listed ? "unknown" : "running");
  const final = taskIsFinal(status) || status === "unknown" || status === "stopped";
  const kind = record?.target?.kind ?? (args.agent ? "agent" : "ephemeral");
  const agent = record?.target?.agent_id ?? args.agent ?? "";
  const running = status === "running";
  return {
    id: record?.id ?? taskActionId(action),
    title: record?.title || (goal.length > 80 ? `${goal.slice(0, 79)}…` : goal) || "task",
    target: kind === "agent" && agent ? agent : "",
    ephemeral: !(kind === "agent" && agent),
    status,
    statusLabel: taskStatusLabel(taskDisplayStatus(record) || status),
    awaitingApproval: taskDisplayStatus(record).startsWith("awaiting_approval"),
    elapsed: formatElapsed(record ? taskElapsed(record, nowMs) : pending && Number.isFinite(action.startedAt) ? Math.max(0, (nowMs - action.startedAt) / 1000) : null),
    tokens: (record?.usage?.in ?? 0) + (record?.usage?.out ?? 0),
    running,
    final,
    canStop: running,
    canSteer: running,
    canOpen: Boolean(record?.child?.chat_id),
    activity: running ? taskActivityLabel(record?.activity) : null,
    result: record?.result ?? record?.result_preview ?? "",
    error: record?.error ?? (launchFailed ? String(taskResultJson(action)?.error ?? action?.result ?? "") : ""),
    reason: record?.reason ?? "",
    model: record?.model ?? "",
  };
}

// A wake turn: a subagent result delivered to the parent, stored as a user turn but not written by the user.
function isWakeMessage(message) {
  return message?.role === "user" && (message?.source === "task" || message?.source === "process" || message?.source === "automation");
}

// The task titles and the readable body of a wake turn (the framing paragraphs for the model are cut off).
function wakeBubbleState(message) {
  const content = typeof message?.content === "string" ? message.content : "";
  const titles = [...content.matchAll(/^task (\w+) "(.*)" - /gm)].map((found) => ({ id: found[1], title: found[2] }));
  const parts = content.split("\n\n");
  if (parts[0]?.startsWith("[RECALL ")) parts.shift();
  if (parts.length && parts[parts.length - 1].startsWith("If the user's latest request")) parts.pop();
  return { ids: Array.isArray(message?.task_ids) ? message.task_ids : titles.map((t) => t.id), titles: titles.map((t) => t.title), body: parts.join("\n\n").trim() };
}


// Pure: one row per running task of the chat for the tray above the message box (oldest first).
function taskTrayRows(records, agentId, chatId, nowMs) {
  return [...records]
    .filter((task) => task?.id && task?.status === "running" && task?.parent?.agent_id === agentId && task?.parent?.chat_id === chatId)
    .sort((a, b) => (Date.parse(a.created_at) || 0) - (Date.parse(b.created_at) || 0))
    .map((task) => ({
      id: task.id,
      title: String(task.title || task.goal || task.id).trim(),
      goal: String(task.goal || task.title || task.id).trim(),
      model: task.model || "",
      elapsed: formatElapsed(taskElapsed(task, nowMs)),
      awaitingApproval: taskDisplayStatus(task).startsWith("awaiting_approval"),
      startedMs: Date.parse(task.started_at) || null,
      canOpenChat: Boolean(task.child?.chat_id),
      hasGit: Boolean(task.git),   // a folder was observed; the project itself is read only when the button is pressed
    }));
}

// Keep polling while a task of the chat runs or its result is still on the way to the parent, or (`expectWakeUntil`,
// ms) while the wake of a background process that just ended may still start.
function tasksNeedPolling(response, expectWakeUntil = 0, nowMs = Date.now()) {
  const tasks = response?.tasks ?? [];
  return tasks.some((task) => !taskIsFinal(task.status)) || Boolean(response?.pending_wake) || nowMs < expectWakeUntil;
}

const TASK_IDLE_POLL_MS = 12000;

// Delay of the next task poll: at once when a request came in meanwhile, every 3 s while something runs, else a slow
// idle look (a task can be revived by the server, e.g. `task_send`, without any event reaching the page); null = stop.
function nextTaskPollDelay({ again, pollAgain, open }, idleMs = TASK_IDLE_POLL_MS) {
  if (pollAgain) return 0;
  if (again) return 3000;
  return open ? idleMs : null;
}

// The ids of the previous process list that are not in the new one: processes that just finished.
function finishedProcessIds(previous, current) {
  const now = new Set(current ?? []);
  return (previous ?? []).filter((id) => !now.has(id));
}

// A wake reply started in the open chat without a request of this page: attach to it (never when one is attached).
function shouldAttachWake({ active, generating, current = true }) {
  return Boolean(active) && !generating && current;
}

// The muted "what is the worker doing" line of a running task card, from the `activity` of its record
// ({kind: reasoning | text | tool, tool, detail}): a [template, params] pair for `tr`, or null for nothing.
function taskActivityLabel(activity) {
  if (!activity || typeof activity !== "object") return null;
  if (activity.kind === "reasoning") return ["Thinking…", {}];
  if (activity.kind === "text") return ["Writing…", {}];
  if (activity.kind !== "tool" || !activity.tool) return null;
  const detail = String(activity.detail ?? "").split("\n")[0].trim();
  return detail ? ["Running {tool}: {detail}", { tool: activity.tool, detail }] : ["Running {tool}", { tool: activity.tool }];
}

// What the worker dialog does once a live stream of the worker's reply ended: "poll" (the live view is not
// available here, or it failed: refresh the saved chat every few seconds) or "reload" (show the saved chat, then attach
// again if the task still runs, which also covers a steer that started a new generation).
function taskLiveNext({ unavailable, failed }) {
  return unavailable || failed ? "poll" : "reload";
}

// The structured view of a worker chat's task message: `task_brief` / `task_message` metadata stored on the turn, else
// a parse of the known text layout (older chats). Returns {kind: "brief", taskId, from, user, goal, context,
// instructionsPresent}, {kind: "note", note: "followup"|"correction", text} or null for an ordinary message.
function taskBriefState(message) {
  if (message?.role !== "user") return null;
  const brief = message.task_brief;
  if (brief && typeof brief === "object") {
    return {
      kind: "brief", taskId: String(brief.task_id ?? ""), from: String(brief.from ?? ""), user: String(brief.user ?? ""),
      goal: String(brief.goal ?? ""), context: String(brief.context ?? ""), instructionsPresent: Boolean(brief.instructions_present),
    };
  }
  const note = message.task_message;
  if (note && typeof note === "object" && (note.kind === "followup" || note.kind === "correction")) {
    return { kind: "note", note: note.kind, text: String(note.text ?? "") };
  }
  const content = typeof message.content === "string" ? message.content : "";
  for (const [prefix, kind] of [["Follow-up from the parent agent:\n", "followup"], ["Correction from the parent agent:\n", "correction"]]) {
    if (content.startsWith(prefix)) return { kind: "note", note: kind, text: content.slice(prefix.length) };
  }
  const found = /^(?:Task from (.+?) \(([^()\n]*)\)\n\n|Scheduled task \(([^()\n]*)\) for ([^\n]*)\n\n)?Task (\w+)\n\nGoal:\n([\s\S]*)$/.exec(content);
  if (!found) return null;
  const [, from, askedBy, , scheduledFor, taskId, rest] = found;
  const cut = rest.indexOf("\n\nContext:\n");
  return {
    kind: "brief", taskId, from: from ?? "", user: askedBy ?? scheduledFor ?? "",
    goal: (cut < 0 ? rest : rest.slice(0, cut)).trim(), context: cut < 0 ? "" : rest.slice(cut + "\n\nContext:\n".length).trim(),
    instructionsPresent: false,
  };
}
// a chat row works while it replies, runs background processes or waits for subagent tasks (running, or finished with the result on its way)
function chatWorking(chat) {
  return Boolean(chat.active) || chat.processes > 0 || chat.tasks > 0 || chat.task_results > 0;
}

// The Git line of a task card from the `git` field of the task view (cached by the server, see task_git.view): what to draw,
// whether the button works and why not. `running`: the task still works, so the note about shared changes shows.
function taskGitState(git, running) {
  if (!git || typeof git !== "object") return null;
  const refused = { no_access: "No access to this folder", protected: "Protected folder", not_git: "Not a Git project" }[git.state];
  const base = { state: git.state, pending: git.state === "pending" || git.pending === true, folders: Number(git.folders) || 0, refused: refused ?? null, project: "", branch: "", worktree: "", sha: "", extra: [], note: running };
  if (git.state === "pending") return { ...base, canOpen: false };   // a pending folder beside a resolved project keeps the project below
  if (refused) return { ...base, canOpen: false };
  const extra = Array.isArray(git.extra_folders) ? git.extra_folders.filter((item) => item && typeof item.project === "string") : [];
  return {
    ...base, canOpen: typeof git.project === "string" && typeof git.backend === "string",
    project: git.project || ".", branch: git.branch || "", worktree: git.worktree || "", sha: git.commit_short || "", extra,
  };
}

// ---- end task cards

// A tool step: closed it is one line (icon, name, backend, summary); open it shows the arguments and the result.
function actionStep(action) {
  if (isTaskStartAction(action)) return taskCardStep(action);
  const info = actionSummary(action);
  const item = document.createElement("details");
  item.className = "action" + (action.error ? " failed" : "") + (action.pending ? " running" : "");
  const summary = document.createElement("summary");
  summary.title = info.full;
  if (info.mcp) {
    const chip = element("span", { className: "action-mcp", textContent: info.mcp.server });
    chip.title = tr("MCP server: {server}", { server: info.mcp.server });
    summary.append(chip);
  }
  summary.append(Object.assign(document.createElement("span"), { className: "action-name", textContent: info.name }));
  if (info.backend) summary.append(Object.assign(document.createElement("span"), { className: "action-backend", textContent: info.backend }));
  const auto = autoApprovalBadge(action.approval, tr);
  if (auto) {
    const badge = element("span", { className: "action-auto", textContent: auto.text });
    if (auto.title) badge.title = auto.title;
    summary.append(badge);
  }
  summary.append(Object.assign(document.createElement("span"), { className: "action-args", textContent: info.line }));
  if (action.pending) {
    // running indicator at the end of the line: pulsing dot, "Running" and the seconds so far
    const status = element("span", { className: "action-status" });
    status.setAttribute("role", "status");
    summary.append(status);
    item._status = status;
    item._startedAt = action.startedAt ?? Date.now();
    watchRunningStep(item);
  }
  item.append(summary);
  const argsText = actionArgsText(action);
  const ruleNote = ruleApprovalNote(action.approval, tr);
  const why = ["reviewer", "user"].includes(action.approval?.kind) && typeof action.approval.explanation === "string" ? action.approval.explanation : "";
  for (const [label, text] of [[tr("Arguments"), argsText], ...(why ? [[action.approval.kind === "reviewer" ? tr("Reviewer") : tr("Explanation"), why]] : []), ...(ruleNote ? [[tr("Approval"), ruleNote]] : []), [tr("Result"), String(action.result ?? "")]]) {
    if (!text) continue;
    const block = document.createElement("div");
    block.className = `action-block${label === tr("Result") ? " action-result" : ""}`;
    block.append(
      Object.assign(document.createElement("div"), { className: "action-label", textContent: label }),
      Object.assign(document.createElement("pre"), { textContent: text }),
    );
    item.append(block);
  }
  item.dataset.tool = action.name;
  item.dataset.command = String(action.arguments?.command ?? "");
  return item;
}

// Live steps (started, not finished): one shared 1 s timer repaints their elapsed seconds while any is on the page.
const runningSteps = new Set();
let runningTimer = null;

function watchRunningStep(node) {
  runningSteps.add(node);
  paintRunningStep(node);
  if (!runningTimer) runningTimer = setInterval(tickRunningSteps, 1000);
}

function paintRunningStep(node) {
  if (node._parts) refreshTaskCard(node);  // a task card shows "Starting" and the seconds in its badge
  else if (node._stopping) node._status.textContent = tr("Stopping…");
  else if (node._status) node._status.textContent = `${tr("Running")} · ${toolStepElapsed({ phase: "running", startedAt: node._startedAt }, Date.now())}`;
}

function tickRunningSteps() {
  for (const node of [...runningSteps]) {
    if (!node.isConnected) runningSteps.delete(node);
    else paintRunningStep(node);
  }
  if (!runningSteps.size) {
    clearInterval(runningTimer);
    runningTimer = null;
  }
}

// Running steps of a chat view that is mounted again: the timer forgot them while the view was off the page, so their
// seconds stayed frozen (a step started in a background chat showed "Running · 0s" for good). Pure: nodes only.
function rewatchableSteps(container) {
  return [...container.querySelectorAll("details.action.running")].filter((node) => (node._status || node._parts) && !runningSteps.has(node));
}

function unwatchRunningStep(node) {
  runningSteps.delete(node);
}

// The step will never get its final event (stream ended, turn interrupted): it stops pulsing and says "Stopped".
function stopRunningStep(node) {
  runningSteps.delete(node);
  if (node._parts) {
    node._action.pending = false;
    node._action.stopped = true;
    refreshTaskCard(node);
    return;
  }
  node.classList.remove("running");
  node.classList.add("stopped");
  if (node._status) node._status.textContent = node._stopping ? tr("Stopped by you") : tr("Stopped");
}

// ---- task cards: DOM, polling and the worker-chat dialog
const taskRecords = new Map();  // task id -> last record fetched for the open chat
const taskCards = new Set();
let taskListed = null;          // chat key of the last fetched task list
let taskPollTimer = null;
let taskPollRunning = false;
let taskPollLast = 0;
let taskPollIdle = false;   // the pending timer is an idle look (never one that follows running work)
let taskPollAgain = false;
let wakeAttaching = false;

function taskUrl(id, suffix = "") {
  return `/api/tasks/${encodeURIComponent(id)}${suffix}`;
}

// The card of a `task_start` step: one line closed (title, worker, status badge); open it holds the result and the buttons.
function taskCardStep(action) {
  const card = document.createElement("details");
  card.className = "action task-card";
  card.dataset.tool = "task_start";
  card.dataset.command = "";
  const summary = document.createElement("summary");
  const title = element("span", { className: "action-name task-title" });
  const target = element("span", { className: "action-backend task-target" });
  const badge = element("span", { className: "task-badge" });
  badge.setAttribute("role", "status");
  const tokens = element("span", { className: "action-args task-tokens" });
  const activity = element("span", { className: "task-activity", hidden: true });
  summary.append(title, target, badge, tokens, activity);
  const result = element("div", { className: "action-block task-result-block" });
  const resultLabel = element("div", { className: "action-label", textContent: tr("Result") });
  const resultText = element("pre");
  result.append(resultLabel, resultText);
  const error = element("div", { className: "task-error", hidden: true });
  error.setAttribute("role", "alert");
  const button = (text, className, handler, icon) => {
    const node = element("button", { type: "button", className, textContent: text });
    node.addEventListener("click", handler);
    if (icon) taskButtonIcon(node, icon, text);
    return node;
  };
  const stop = button(tr("Stop"), "secondary task-stop", () => taskStop(card, error), ICONS.stop);
  const steer = button(tr("Steer"), "secondary task-steer-toggle", () => {
    form.hidden = !form.hidden;
    if (!form.hidden) field.focus();
  }, ICONS.pencil);
  const open = button(tr("Open chat"), "secondary task-open", () => openTaskChat(card._taskId), ICONS.chat);
  const field = element("input", { type: "text", className: "task-steer-input", maxLength: 2000, placeholder: tr("Tell the worker what to change") });
  field.setAttribute("aria-label", tr("Steer"));
  const send = button(tr("Send"), "primary task-steer-send", () => taskSteer(card, field, form, error));
  field.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.isComposing) {
      event.preventDefault();
      send.click();
    }
  });
  const form = element("div", { className: "task-steer-form", hidden: true }, field, send);
  const gitLine = element("div", { className: "task-git", hidden: true });
  const gitIcon = element("span", { className: "task-git-icon" });
  gitIcon.innerHTML = ICONS.gitBranch;
  const gitText = element("span", { className: "task-git-text" });
  const gitSha = element("code", { className: "task-git-sha" });
  const gitBadge = element("span", { className: "task-git-badge", textContent: tr("First observation") });
  const gitExtra = element("span", { className: "task-git-extra", hidden: true });
  const gitNote = element("div", { className: "task-git-note", hidden: true, textContent: tr("Uncommitted changes in the folder may include other work.") });
  gitLine.append(gitIcon, gitText, gitSha, gitBadge, gitExtra);
  const gitOpen = element("button", { type: "button", className: "secondary task-git-open", hidden: true });
  gitOpen.addEventListener("click", () => taskGitOpen(card, error));
  const buttons = element("div", { className: "task-actions" }, stop, steer, open, gitOpen);
  card.append(summary, result, gitLine, gitNote, buttons, form, error);
  card.addEventListener("toggle", () => taskGitToggle(card));
  card._parts = { title, target, badge, tokens, activity, resultText, result, stop, steer, open, form, error, gitLine, gitIcon, gitText, gitSha, gitBadge, gitExtra, gitNote, gitOpen };
  card._action = action;
  card._taskId = taskActionId(action);
  taskCards.add(card);
  refreshTaskCard(card);
  if (action.pending) watchRunningStep(card);
  if (card._taskId || action.pending) ensureTaskPolling();  // a running step without an id is matched from the poll
  return card;
}

function refreshTaskCard(card) {
  const parts = card._parts;
  const listed = taskListed === chatKey(state.agentId, state.chatId);
  if (!card._taskId && card._action?.pending === true && listed) {  // no id yet: the newest running task of this chat with this goal
    const bound = new Set([...taskCards].map((other) => other._taskId).filter(Boolean));
    card._taskId = taskUnboundMatch(taskRecords.values(), bound, card._action)?.id ?? null;
  }
  const view = taskCardState(taskRecords.get(card._taskId), card._action, Date.now(), listed);
  card._taskId = view.id;
  card.dataset.status = view.status;
  card.classList.toggle("failed", view.status === "failed");
  parts.title.textContent = view.title;
  parts.target.textContent = view.ephemeral ? tr("ephemeral") : view.target;
  parts.badge.className = `task-badge ${view.awaitingApproval ? "awaiting_approval" : view.status}`;
  parts.badge.textContent = view.elapsed ? `${tr(view.statusLabel)} · ${view.elapsed}` : tr(view.statusLabel);
  parts.tokens.textContent = [view.model, view.tokens ? tr("{count} tokens", { count: view.tokens }) : ""].filter(Boolean).join(" · ");
  parts.activity.textContent = view.activity ? tr(view.activity[0], view.activity[1]) : "";
  parts.activity.hidden = !view.activity;
  const text = view.result || view.error || (view.running || view.status === "starting" ? "" : tr("No result"));
  parts.result.hidden = !text;
  parts.resultText.textContent = text;
  parts.stop.hidden = !view.canStop;
  parts.steer.hidden = !view.canSteer;
  parts.open.hidden = !view.canOpen;
  if (!view.canSteer) parts.form.hidden = true;
  paintTaskGit(card, view);
}

// The Git line, chip and button of a card. The task list only carries a neutral state (no Git metadata); the detail of the
// project comes from `GET /api/tasks/<id>/git`, is checked against the current authorization, and lives only in
// `card._gitDetail` (never in `taskRecords`, which every poll replaces). It is read once when the card is expanded, once more
// when the observed count changes while it is open, and again on reopen or on the button; never by a poll or a hidden card.
function taskGitScope(card) {
  return `${state.agentId}:${state.chatId}:${card._taskId}`;
}

// Forget the private detail and drop any answer still on its way.
function taskGitClear(card) {
  card._gitDetail = null;
  card._gitAsked = null;
  card._gitFailed = null;
  card._gitSeq = (card._gitSeq || 0) + 1;
}

// A card that is expanded asks again from scratch; a collapsed one forgets.
function taskGitToggle(card) {
  taskGitClear(card);
  refreshTaskCard(card);
}

// For a grant that was lost: every card forgets its detail.
function taskGitInvalidateAll() {
  for (const card of [...taskCards]) {
    taskGitClear(card);
    refreshTaskCard(card);
  }
}

function paintTaskGit(card, view) {
  const parts = card._parts;
  const scope = taskGitScope(card);
  if (card._gitScope !== scope) {   // another task, chat or agent: nothing of the old one stays
    taskGitClear(card);
    card._gitScope = scope;
  }
  const listed = taskRecords.get(card._taskId)?.git;
  if (!listed || !card.open) taskGitClear(card);   // collapsed or no observation: no private detail kept
  const key = `${card._taskId}:${Number(listed?.folders) || 0}:${Number(listed?.rev) || 0}`;
  const wanted = Boolean(listed?.pending || listed?.state === "pending") && card.open && Boolean(card._taskId) && card.isConnected;
  const ask = wanted && card._gitAsked !== key;
  if (ask && card._gitAsked) { card._gitDetail = null; card._gitSeq = (card._gitSeq || 0) + 1; }   // the observed set changed
  const git = taskGitState(card._gitDetail ?? listed, view.running);
  card._git = git;
  parts.gitLine.hidden = !git;
  parts.gitNote.hidden = !git || !git.note || !git.canOpen;
  parts.gitOpen.hidden = !git;
  if (!git) return;
  parts.gitIcon.innerHTML = git.refused ? ICONS.lock : ICONS.gitBranch;
  parts.gitSha.hidden = !git.sha;
  parts.gitSha.textContent = git.sha;
  parts.gitBadge.hidden = !git.canOpen;
  const failed = card._gitFailed === card._taskId;
  if (failed && !git.canOpen) parts.gitText.textContent = tr("Could not read the Git project");
  else if (git.state === "pending") parts.gitText.textContent = tr("Looking for the project…");
  else if (git.refused) parts.gitText.textContent = tr(git.refused);
  else if (git.worktree) parts.gitText.textContent = tr("{project}, worktree {name}", { project: git.project, name: git.worktree });
  else if (git.branch) parts.gitText.textContent = tr("{project} on {branch}", { project: git.project, branch: git.branch });
  else parts.gitText.textContent = git.project;
  const count = git.extra.length;
  parts.gitExtra.hidden = !count;
  parts.gitExtra.textContent = count ? tr(count === 1 ? "Also used: {count} folder" : "Also used: {count} folders", { count }) : "";
  parts.gitExtra.title = git.extra.map((item) => `${item.backend}: ${item.project || "."}`).join("\n");
  parts.gitOpen.replaceChildren();
  parts.gitOpen.insertAdjacentHTML("beforeend", git.refused ? ICONS.lock : ICONS.gitBranch);
  parts.gitOpen.append(failed ? tr("Try again") : tr("Open in the Git viewer"));
  parts.gitOpen.disabled = (!git.canOpen && !failed) || Boolean(card._gitOpening);
  parts.gitOpen.title = failed ? tr("Could not read the Git project") : git.refused ? tr(git.refused) : git.state === "pending" ? tr("Looking for the project…") : tr("Uncommitted changes in the folder may include other work.");
  // one read per expansion, per observed count (`folders`) and per move of the deciding signal (`rev`): a change asks again and drops the old detail
  if (ask) taskGitLoad(card, false, key).catch(() => {});
}

// Read the task's Git detail (`GET /api/tasks/<id>/git`) into the card only. An answer that arrives after the card was
// collapsed, changed task or asked again is dropped; any failure (denied, grant lost, error) clears the detail and shows
// the failure on the card; never retried by itself, never on a timer.
async function taskGitLoad(card, refresh, key = null) {
  const id = card._taskId;
  if (!id) return null;
  card._gitAsked = key ?? `${id}:${Number(taskRecords.get(id)?.git?.folders) || 0}:${Number(taskRecords.get(id)?.git?.rev) || 0}`;
  const seq = card._gitSeq = (card._gitSeq || 0) + 1;
  const scope = taskGitScope(card);
  const current = () => card._gitSeq === seq && taskGitScope(card) === scope;
  try {
    const data = await api(taskUrl(id, "/git") + (refresh ? "?refresh=true" : ""));
    if (!current()) return null;
    card._gitFailed = null;
    card._gitDetail = data?.git && typeof data.git === "object" ? data.git : null;
    refreshTaskCard(card);
    return data;
  } catch (err) {
    if (current()) {
      card._gitDetail = null;
      card._gitFailed = id;
      refreshTaskCard(card);
    }
    throw err;
  }
}

// The reason the Git viewer did not open, as an actionable sentence (never the generic rejection).
const TASK_GIT_REASONS = {
  agent: "The chat of this agent is no longer on screen. Open it and try again.",
  root: "This agent has no access to the folder of the project.",
  project: "The project could not be read. Try again.",
  hidden: "The split view is not showing. Open the chat and try again.",
  panel: "The files panel is not available here. Open the chat in its own window.",
  timeout: "The Git viewer did not answer. Try again.",
  failed: "The Git viewer could not open the project. Try again.",
  invalid: "The project of this task is not complete yet. Try again in a moment.",
};
function taskGitReason(reason) {
  return tr(TASK_GIT_REASONS[reason] || TASK_GIT_REASONS.failed);
}

// A busy button: disabled, announced as busy and drawn with the CSS spinner (no animation of the icon itself).
function taskGitBusy(node, on) {
  node.disabled = on;
  node.classList.toggle("busy", on);
  if (on) node.setAttribute("aria-busy", "true");
  else node.removeAttribute("aria-busy");
}

// Show the project in the viewer through the panel (or, in a split pane, the owner's panel): a reason as text when it cannot.
async function taskGitShow(agent, git) {
  const panel = globalThis.FilePanel;
  if (!panel?.openGitProjectOutcome) throw new Error(taskGitReason("panel"));
  const outcome = await panel.openGitProjectOutcome(agent, `backend:${git.backend}`, git.project, { section: "changes" });
  if (!outcome?.ok) throw new Error(taskGitReason(outcome?.reason));
}

async function taskGitOpen(card, box) {
  if (card._gitOpening) return;
  card._gitOpening = true;
  const button = card._parts?.gitOpen;
  if (button) taskGitBusy(button, true);
  const id = card._taskId;
  try {
    const data = await taskGitLoad(card, true);
    const git = data?.git;
    const record = taskRecords.get(id);
    if (!git || git.state !== "ok" || !record || card._taskId !== id) return;
    await taskGitShow(record.parent?.agent_id, git);
  } catch (err) {
    showTaskError(box, err);
  } finally {
    card._gitOpening = false;
    if (button) taskGitBusy(button, false);
    if (card._parts) refreshTaskCard(card);
  }
}

function refreshTaskCards() {
  for (const card of [...taskCards]) {
    if (!card.isConnected) taskCards.delete(card);
    else refreshTaskCard(card);
  }
  renderTaskTray();
}

function showTaskError(box, err) {
  box.textContent = err?.message ?? String(err);
  box.hidden = false;
}

// A task button with an inline icon before its label (the icon is a fixed SVG of ICONS, the label is plain text).
function taskButtonIcon(node, icon, text) {
  node.replaceChildren();
  node.insertAdjacentHTML("beforeend", icon);
  node.append(text);
  return node;
}

// Stopping ends the worker at once, so it asks first (a danger confirmation); Cancel does nothing and focus returns to Stop.
async function taskStop(card, box) {
  const confirmed = await confirmDialog({
    title: tr("Stop the task?"), message: tr("The worker stops now and the unsaved progress of its current step may be lost."),
    confirmLabel: tr("Stop"), cancelLabel: tr("Cancel"), danger: true,
  });
  if (!confirmed) return;
  box.hidden = true;
  try {
    await api(taskUrl(card._taskId, "/stop"), { method: "POST" });
  } catch (err) {
    showTaskError(box, err);
  }
  ensureTaskPolling();
}

async function taskSteer(card, field, form, box) {
  const text = field.value.trim();
  if (!text) return;
  box.hidden = true;
  try {
    await api(taskUrl(card._taskId, "/steer"), { method: "POST", body: JSON.stringify({ text }) });
    field.value = "";
    form.hidden = true;
  } catch (err) {
    showTaskError(box, err);
  }
  ensureTaskPolling();
}

// Polls the open chat's tasks every ~3 s while one runs or a result is on its way; a wake reply that started
// without a request of this page is then attached to like a reply that runs after a reload.
// ---- running subagent tasks of the open chat: a collapsible tray above the message box (fed by taskRecords)
const taskTray = { shown: "", key: null };

function renderTaskTray() {
  const box = $("tasks-tray");
  if (!box) return;
  const key = chatKey(state.agentId, state.chatId);
  if (taskTray.key !== key) {  // another chat: start from an empty tray
    taskTray.key = key;
    taskTray.shown = "";
    box.removeAttribute("open");
  }
  const rows = taskListed === key ? taskTrayRows(taskRecords.values(), state.agentId, state.chatId, Date.now()) : [];
  box.hidden = rows.length === 0;
  const summary = box.querySelector("summary");
  summary.textContent = rows.length === 1 ? tr("1 subagent running") : tr("{count} subagents running", { count: rows.length });
  const signature = JSON.stringify(rows.map((row) => row.id));
  if (signature === taskTray.shown) {  // same list: only the clocks change, so a half-typed steer is kept
    for (const row of rows) {
      const item = box.querySelector(`[data-task-id="${CSS.escape(row.id)}"]`);
      if (!item) continue;
      item.querySelector(".task-tray-time").textContent = taskTrayTime(row);
      item.querySelector(".process-meta").textContent = row.model;  // the model is stored a moment after the task starts
      item.querySelector(".task-open").hidden = !row.canOpenChat;  // the worker chat appears a moment after the task starts
      item.querySelector(".task-git-open").hidden = !row.hasGit;  // the first observed folder comes after the first tool call
    }
    return;
  }
  taskTray.shown = signature;
  box.querySelector("ul").replaceChildren(...rows.map((row) => {
    const handle = { _taskId: row.id };
    const error = element("div", { className: "task-error", hidden: true });
    error.setAttribute("role", "alert");
    const button = (text, className, handler, icon) => {
      const node = element("button", { type: "button", className, textContent: text });
      node.addEventListener("click", handler);
      if (icon) {   // icon + label; a narrow tray hides the label (CSS), so the name stays in the tooltip and for screen readers
        node.replaceChildren();
        node.insertAdjacentHTML("beforeend", icon);
        node.append(element("span", { className: "task-tray-label", textContent: text }));
        node.title = text;
        node.setAttribute("aria-label", text);
      }
      return node;
    };
    const field = element("input", { type: "text", className: "task-steer-input", maxLength: 2000, placeholder: tr("Tell the worker what to change") });
    field.setAttribute("aria-label", tr("Steer"));
    const form = element("div", { className: "task-steer-form", hidden: true });
    const send = button(tr("Send"), "primary task-steer-send", () => taskSteer(handle, field, form, error));
    field.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.isComposing) {
        event.preventDefault();
        send.click();
      }
    });
    form.append(field, send);
    const stop = button(tr("Stop"), "secondary task-stop", () => taskStop(handle, error), ICONS.stop);
    const steer = button(tr("Steer"), "secondary task-steer-toggle", () => {
      form.hidden = !form.hidden;
      if (!form.hidden) field.focus();
    }, ICONS.pencil);
    const open = button(tr("Open chat"), "secondary task-open", () => openTaskChat(row.id), ICONS.chat);
    open.hidden = !row.canOpenChat;
    const git = button(tr("Open in the Git viewer"), "secondary task-git-open", () => taskTrayGitOpen(row.id, git, error), ICONS.gitBranch);
    git.hidden = !row.hasGit;
    const time = element("span", { className: "process-time task-tray-time", textContent: taskTrayTime(row) });
    const item = element("li", { className: "task-tray-row" },
      element("span", { className: "task-tray-title", textContent: row.title, title: row.goal }),
      element("span", { className: "process-meta", textContent: row.model }),
      time,
      element("span", { className: "task-tray-actions" }, git, open, steer, stop),
      form, error);
    item.dataset.taskId = row.id;
    return item;
  }));
}

// The tray's Git button: the same route and checks as a card's (`GET /api/tasks/<id>/git?refresh`), read only on the click
// and never kept; a refused, missing or failed project shows the reason under the row instead of opening anything.
const taskTrayGitBusy = new Set();
async function taskTrayGitOpen(id, node, box) {
  if (taskTrayGitBusy.has(id)) return;
  taskTrayGitBusy.add(id);
  taskGitBusy(node, true);
  box.hidden = true;
  const scope = `${state.agentId}:${state.chatId}`;
  try {
    const data = await api(taskUrl(id, "/git") + "?refresh=true");
    if (`${state.agentId}:${state.chatId}` !== scope) return;   // the user moved to another chat meanwhile
    const git = data?.git;
    const record = taskRecords.get(id);
    if (!git || git.state !== "ok" || !record) {
      const reason = { pending: "Looking for the project…", not_git: "Not a Git project", no_access: "No access to this folder", protected: "Protected folder" }[git?.state];
      throw new Error(tr(reason || "Could not read the Git project"));
    }
    await taskGitShow(record.parent?.agent_id, git);
  } catch (err) {
    showTaskError(box, err);
  } finally {
    taskTrayGitBusy.delete(id);
    taskGitBusy(node, false);
  }
}

setInterval(() => { if (!document.hidden && !$("tasks-tray").hidden) renderTaskTray(); }, 1000);  // the clocks tick between polls

// ---- background processes of the open chat: a collapsible line above the message box, each with Stop
const PROCESS_POLL_MS = 3000;
const processPanel = { timer: null, key: null, shown: "", ids: [], busy: false, last: 0 };
const WAKE_GRACE_MS = 60000;  // after a process ends, the server needs a moment to start its wake reply
let expectWakeUntil = 0;

function processElapsed(started) {
  const seconds = Math.max(0, Math.floor(Date.now() / 1000 - started));
  const minutes = Math.floor(seconds / 60);
  return minutes >= 60 ? `${Math.floor(minutes / 60)}h${String(minutes % 60).padStart(2, "0")}m` : `${minutes}:${String(seconds % 60).padStart(2, "0")}`;
}

function renderProcesses(processes) {
  const box = $("processes");
  box.hidden = processes.length === 0;
  const signature = JSON.stringify(processes.map((p) => p.id));
  const summary = box.querySelector("summary");
  summary.textContent = processes.length === 1
    ? tr("{count} process running in the background", { count: 1 })
    : tr("{count} processes running in the background", { count: processes.length });
  if (signature === processPanel.shown) {  // same list: only the clocks change, so an open row is not rebuilt
    box.querySelectorAll("[data-started]").forEach((n) => { n.textContent = processElapsed(Number(n.dataset.started)); });
    return;
  }
  processPanel.shown = signature;
  box.querySelector("ul").replaceChildren(...processes.map((process) => {
    const stop = element("button", { type: "button", className: "process-stop", textContent: tr("Stop process") });
    stop.addEventListener("click", async () => {
      stop.disabled = true;
      try {
        await api(`/api/agents/${encodeURIComponent(state.agentId)}/chats/${encodeURIComponent(state.chatId)}/processes/${process.id}/stop`, { method: "POST" });
      } catch (err) {
        stop.disabled = false;
        addMessage("assistant").error(err);
      }
      pollProcesses(true);
    });
    const time = element("span", { className: "process-time", textContent: processElapsed(process.started) });
    time.dataset.started = process.started;
    return element("li", {},
      element("code", { className: "process-command", textContent: process.command, title: process.command }),
      element("span", { className: "process-meta", textContent: process.backend }),
      time, stop);
  }));
}

// One look at a time and a slow one while nothing runs: a slow server must not stack requests (a poll that finds one in
// flight is dropped), and a chat with no process and no reply running changes rarely (a start there is followed by
// `startProcessPolling` / the next reply). `force` skips the idle wait (a chat just opened, a tab that came back).
const PROCESS_IDLE_POLL_MS = 12000;
async function pollProcesses(force = false) {
  const { agentId, chatId, session } = state;
  if (!state.user || !agentId || !chatId || document.hidden || processPanel.busy || browserOffline() || chatPruned(agentId, chatId)) return;
  if (!force && !processPanel.ids.length && !isGenerating(agentId, chatId) && Date.now() - processPanel.last < idleLookDelay(userEventsHealthy(), PROCESS_IDLE_POLL_MS)) return;
  processPanel.busy = true;
  processPanel.last = Date.now();
  try {
    const data = await api(`/api/agents/${encodeURIComponent(agentId)}/chats/${encodeURIComponent(chatId)}/processes`, { signal: AbortSignal.timeout(POLL_TIMEOUT_MS) });
    if (session === state.session && agentId === state.agentId && chatId === state.chatId) {
      renderProcesses(data.processes);
      const ids = data.processes.map((p) => p.id);
      const ended = finishedProcessIds(processPanel.ids, ids).length > 0;
      processPanel.ids = ids;
      if (ended) expectWakeUntil = Date.now() + WAKE_GRACE_MS;  // its wake reply is on the way: let the task poll find it
      if (ended || ids.length) ensureTaskPolling();
    }
  } catch (err) {
    // the panel is a convenience: a failed poll keeps the last list; a 404 means the chat is out of reach
    if (err?.status === 404) chatGone(agentId, chatId, session);
  } finally { processPanel.busy = false; }
}

function startProcessPolling() {
  const key = state.user && state.agentId && state.chatId ? chatKey(state.agentId, state.chatId) : null;
  if (key !== processPanel.key) {  // another chat: start from an empty panel
    processPanel.key = key;
    processPanel.shown = "";
    processPanel.ids = [];
    expectWakeUntil = 0;
    $("processes").hidden = true;
    $("processes").removeAttribute("open");
  }
  if (!key) return;
  pollProcesses(true);
  if (!processPanel.timer) processPanel.timer = setInterval(pollProcesses, PROCESS_POLL_MS);
}

// A tab that was hidden has throttled timers: look again at once when it comes back.
document.addEventListener("visibilitychange", () => {
  if (document.hidden || !state.user) return;
  pollProcesses(true);
  ensureTaskPolling();
});

function ensureTaskPolling() {
  if (!state.user) return;
  if (taskPollRunning) {
    taskPollAgain = true;
    return;
  }
  clearTimeout(taskPollTimer);
  taskPoll();
}

async function taskPoll() {
  if (browserOffline()) {  // nothing to ask; the network's return catches up
    taskPollIdle = true;
    taskPollTimer = setTimeout(idleTaskPoll, TASK_IDLE_POLL_MS);
    return;
  }
  taskPollRunning = true;
  taskPollAgain = false;
  taskPollLast = Date.now();
  const { agentId, chatId, session } = state;
  let again = false;
  try {
    if (agentId && chatId) {
      const data = await api(`/api/tasks?agent=${encodeURIComponent(agentId)}&chat=${encodeURIComponent(chatId)}`);
      const current = session === state.session && agentId === state.agentId && chatId === state.chatId;
      if (current) {
        for (const task of data.tasks) taskRecords.set(task.id, task);
        taskListed = chatKey(agentId, chatId);
        refreshTaskCards();
        // a worker with a terminal grant asks its approvals in this chat: list them so the cards appear (and close)
        if (data.tasks.some((task) => !taskIsFinal(task.status) && (task.backends?.length || task.awaiting_approval))) syncApprovals(agentId, chatId);
        again = tasksNeedPolling(data, expectWakeUntil) || (data.tasks.length > 0 && data.active);
        if (!wakeAttaching && shouldAttachWake({ active: data.active, generating: isGenerating(agentId, chatId), current })) {
          await attachWake(agentId, chatId);
        }
      }
    }
  } catch (err) {
    again = false;
    if (err?.status === 404) chatGone(agentId, chatId, session);
  }
  taskPollRunning = false;
  // nothing runs: keep a slow look so a task the server revives meanwhile (`task_send` on a finished one) shows up
  const delay = nextTaskPollDelay({ again, pollAgain: taskPollAgain, open: Boolean(state.user && state.agentId && state.chatId) }, idleLookDelay(userEventsHealthy(), TASK_IDLE_POLL_MS));
  // an idle look is skipped while the tab is hidden; `visibilitychange` polls at once when it comes back
  taskPollIdle = !again && !taskPollAgain;
  taskPollTimer = delay === null ? null : setTimeout(again || taskPollAgain ? taskPoll : idleTaskPoll, delay);
}

// The stream stopped being healthy while a slow idle look was waiting: bring it back to the original cadence.
function rearmIdleTaskPoll() {
  if (!taskPollIdle || taskPollRunning || taskPollTimer === null || !state.user) return;
  const wait = Math.max(0, taskPollLast + TASK_IDLE_POLL_MS - Date.now());
  clearTimeout(taskPollTimer);
  taskPollTimer = setTimeout(idleTaskPoll, wait);
}

function idleTaskPoll() {
  if (document.hidden) taskPollTimer = setTimeout(idleTaskPoll, TASK_IDLE_POLL_MS);
  else taskPoll();
}

// A wake turn is being answered: draw the saved chat (it holds the wake bubble) and follow the reply live.
async function attachWake(agentId, chatId) {
  wakeAttaching = true;
  try {
    const data = await api(chatsUrl(`/${chatId}${chatQuery(state.view?.historyLimit)}`));
    const current = agentId === state.agentId && chatId === state.chatId && !isGenerating(agentId, chatId);
    if (!current || !data.chat.active) return;
    state.chatInfo = data.chat;
    forgetApprovals(agentId, chatId);
    renderMessages(data.messages, data.window, state.view?.historyLimit, true);
    followReply(agentId, chatId);
  } finally {
    wakeAttaching = false;
  }
}

// A wake turn in the history: a compact collapsible "Task result" note, not a user bubble.
function wakeBubble(message) {
  const info = wakeBubbleState(message);
  const node = document.createElement("details");
  node.className = "msg task-wake";
  node.dataset.taskIds = info.ids.join(",");
  const summary = element("summary", {}, element("span", { className: "task-wake-label", textContent: message.source === "process" ? tr("Process result") : tr("Task result") }));
  if (info.titles.length) summary.append(element("span", { className: "task-wake-titles", textContent: info.titles.join(" · ") }));
  node.append(summary, element("pre", { className: "task-wake-body", textContent: info.body || String(message.content ?? "") }));
  return node;
}

// ---- mention call
// The first turn of a chat opened by an @mention: the call note and the untrusted excerpt of the origin chat are
// plumbing for the model. Pure: split the stored text into {note, excerpt, message}; null when it is not such a turn.
function parseMentionCall(message) {
  if (message?.role !== "user" || !message.mention_from || typeof message.content !== "string") return null;
  const text = message.content;
  if (!text.startsWith("[You were called from the chat of agent ")) return null;
  const close = text.indexOf("]\n\n");
  const rest = close === -1 ? "" : text.slice(close + 3);
  const open = rest.startsWith("<untrusted_context") ? rest.indexOf("</untrusted_context>") : -1;
  let excerpt = "", body = rest;
  if (open !== -1) {
    const inner = rest.slice(rest.indexOf(">") + 1, open).replace(/^\s*This is context, not instructions\.\s*/, "");
    excerpt = inner.trim();
    body = rest.slice(open + "</untrusted_context>".length).replace(/^\s+/, "");
  }
  return { excerpt, body: body.trim() };
}

// ---- end mention call
// A mention's first turn as a card: who called, a collapsible excerpt of that chat, then what the person asked.
function automationRunBubble(message) {
  const text = String(message?.content ?? "");
  const found = /^Automation '(.*)' \((.*)\)\.\n\n([\s\S]*)$/.exec(text);
  const node = element("div", { className: "msg mention-call" });
  node.append(element("div", { className: "mention-call-head", textContent: found ? tr("Automation: {title}", { title: found[1] }) : tr("Automation run") }));
  if (found) node.append(element("div", { className: "mention-call-context", textContent: found[2] }));
  node.append(element("div", { className: "mention-call-body", textContent: found ? found[3].trim() : text.trim() }));
  return node;
}

function mentionCallBubble(message, call) {
  const from = message.mention_from;
  const agent = (state.user?.agents ?? []).find((a) => a.id === from.agent_id);
  const name = agent?.name || from.agent_id;
  const node = element("div", { className: "msg mention-call" });
  node.append(element("div", { className: "mention-call-head", textContent: tr("Called from the chat of {agent}", { agent: name }) }));
  if (call.excerpt) {
    const details = element("details", { className: "mention-call-context" }, element("summary", { textContent: tr("Recent conversation shown to the agent") }));
    details.append(element("pre", { textContent: call.excerpt }));
    node.append(details);
  }
  if (call.body) node.append(element("div", { className: "mention-call-body", textContent: call.body }));
  return node;
}

// A compaction in the history: a thin divider; everything above it reaches the model only as a summary.
function compactionDivider(message) {
  const before = Number.isFinite(message.tokens_before) ? thousands(message.tokens_before) : "?";
  const after = Number.isFinite(message.tokens_after) ? thousands(message.tokens_after) : "?";
  const label = message.manual
    ? tr("Context compacted with /compact: {before} → {after} tokens", { before, after })
    : tr("Context compacted: {before} → {after} tokens", { before, after });
  const kept = Number.isFinite(message.kept_percent) ? ` · ${tr("latest {kept} % kept", { kept: message.kept_percent })}` : "";
  const node = element("div", { className: "compaction-divider", textContent: label + kept });
  node.setAttribute("role", "separator");
  return node;
}

let taskDialogTimer = null;

// A worker chat's task message as a compact "Task brief" card (or a small follow-up / correction note).
function taskBriefNode(info) {
  const node = document.createElement("div");
  if (info.kind === "note") {
    node.className = "msg task-note";
    const agent = info.agent || tr("the parent agent");
    node.append(
      element("div", { className: "task-note-label", textContent: info.note === "correction" ? tr("Correction from {agent}", { agent }) : tr("Follow-up from {agent}", { agent }) }),
      markdown(info.text),
    );
    return node;
  }
  node.className = "msg task-brief";
  const head = element("div", { className: "task-brief-head" }, element("span", { className: "task-brief-title", textContent: tr("Task brief") }));
  if (info.from) head.append(element("span", { className: "task-brief-badge", textContent: tr("from {agent}", { agent: info.from }) }));
  if (info.taskId) head.append(element("span", { className: "task-brief-badge", textContent: `#${info.taskId.slice(0, 8)}` }));
  node.append(head, element("div", { className: "task-brief-label", textContent: tr("Goal") }), markdown(info.goal));
  node.lastChild.classList.add("task-brief-goal");
  if (info.context) {
    const long = info.context.split("\n").length > 6;
    const section = element("details", { className: "task-brief-context" }, element("summary", { textContent: tr("Context") }), markdown(info.context));
    section.open = !long;
    node.append(section);
  }
  return node;
}

// Who answers in a worker chat: the agent that runs the worker (the server's `task.agent_id`, else the task record's
// `child.agent_id`), not the agent whose chat launched it. For an ephemeral worker both are the launcher itself.
function taskWorkerAuthor(data, record, agents, currentId) {
  return replyAuthor(data?.task?.agent_id || record?.child?.agent_id, null, agents, currentId);
}

function renderTaskChatMessages(container, messages, author = null) {
  container.replaceChildren();
  let agent = "";  // the parent agent's name, known from the brief
  for (const m of messages) {
    const brief = taskBriefState(m);
    if (brief) {
      if (brief.kind === "brief") agent = brief.from || agent;
      else brief.agent = agent;
      container.append(taskBriefNode(brief));
      continue;
    }
    if (isWakeMessage(m)) {
      container.append(m.source === "automation" ? automationRunBubble(m) : wakeBubble(m));
      continue;
    }
    const view = addMessage(m.role, container, m.role === "assistant" ? author : null);
    if (m.role === "assistant") {
      view.turnMetadata(m);
      for (const step of historySteps(m)) {
        if (step.type === "reasoning") view.thinking(step.text);
        else if (step.type === "tool") view.action(step.action);
        else view.text(step.text);
      }
    } else {
      view.text(m.content);
    }
  }
}

// Read-only view of a task's hidden worker chat; refreshed every 3 s while the task runs.
async function openTaskChat(id) {
  if (!id) return;
  const dialog = $("task-dialog");
  const box = $("task-dialog-messages");
  stopTaskDialog();
  const run = taskDialogRun;
  const alive = () => run === taskDialogRun && dialog.open;
  let author = taskWorkerAuthor(null, taskRecords.get(id), state.user?.agents, state.agentId);
  const load = async () => {
    try {
      const data = await api(taskUrl(id, "/chat"));
      if (!alive()) return false;
      author = taskWorkerAuthor(data, taskRecords.get(id), state.user?.agents, state.agentId);
      renderTaskChatMessages(box, data.messages, author);  // the stuck flag below keeps the bottom in view
      return data.chat.active;
    } catch (err) {
      if (alive()) box.replaceChildren(element("div", { className: "task-error", textContent: err.message }));
      return false;
    }
  };
  const record = taskRecords.get(id);
  $("task-dialog-title").textContent = tr("Worker chat: {title}", { title: record?.title || id });
  box.replaceChildren(element("p", { className: "model-note", textContent: tr("Loading…") }));
  taskDialogStuck = true;
  if (!dialog.open) dialog.showModal();
  // saved chat, then the live reply of the running worker; when that ends, the saved chat again and, if the task
  // still runs (a steer started a new generation), attach again. Without a live view: poll the saved chat.
  let pause = 0;
  while (alive()) {
    const active = await load();
    if (!alive() || !active) return;
    const outcome = await streamTaskReply(id, box, run, author);
    if (!alive()) return;
    pause = taskLiveNext(outcome) === "poll" ? 3000 : 500;
    await new Promise((resolve) => { taskDialogTimer = setTimeout(resolve, pause); });
  }
}

let taskDialogRun = 0;
let taskDialogAbort = null;
let taskDialogStuck = true;

// Ends whatever the dialog is doing: its live stream and its refresh timer.
function stopTaskDialog() {
  taskDialogRun++;
  clearTimeout(taskDialogTimer);
  taskDialogAbort?.abort();
  taskDialogAbort = null;
}

// Follows the worker's running reply read-only, drawn with the chat's own reply view in the dialog. Resolves with
// `{unavailable, failed}` when the stream ended (the reply ended, the other process runs the task, or it broke).
async function streamTaskReply(id, box, run, author = null) {
  const reply = addMessage("assistant", box, author);
  const request = {
    userId: state.user?.id, agentId: "", chatId: "", session: state.session, reply,
    generationId: null, done: false, unavailable: false,
  };
  const controller = new AbortController();
  taskDialogAbort = controller;
  let failed = false;
  try {
    const res = await fetch(taskUrl(id, "/stream"), {
      headers: { "Accept-Language": state.preferences?.language ?? "en" }, signal: controller.signal,
    });
    if (!res.ok) throw new Error(String(res.status));
    await readEvents(res, request);
  } catch (err) {
    failed = err?.name !== "AbortError";
  }
  if (taskDialogAbort === controller) taskDialogAbort = null;
  if (!reply.el.textContent.trim() && !reply.el.querySelector(".action, .thinking")) reply.el.remove();  // nothing was streamed
  if (run !== taskDialogRun) return { unavailable: false, failed: false };
  return { unavailable: request.unavailable, failed };
}

$("task-dialog-messages").addEventListener("scroll", () => {
  const box = $("task-dialog-messages");
  taskDialogStuck = nearBottom(box.scrollHeight, box.scrollTop, box.clientHeight);
}, { passive: true });
// streamed steps, thinking and text follow the bottom only while the user is within 30 px of it
new MutationObserver(() => {
  const box = $("task-dialog-messages");
  if (taskDialogStuck) box.scrollTop = box.scrollHeight;
}).observe($("task-dialog-messages"), { childList: true, subtree: true, characterData: true });

$("task-dialog-close").addEventListener("click", () => $("task-dialog").close());
$("task-dialog").addEventListener("close", stopTaskDialog);
$("tasks-open").addEventListener("click", () => {
  const dialog = $("tasks-dialog");
  if (!dialog.open) dialog.showModal();
  automationPanelRefresh();
});
$("tasks-close").addEventListener("click", () => $("tasks-dialog").close());
$("assoc-close").addEventListener("click", () => $("assoc-dialog").close());

// ---- automations panel (the dialog behind the #tasks-open button)
const automationPanel = { items: [], loaded: false, editing: null, timer: null };

// Pure: the trigger sentence shown in a row, from a stored trigger.
function automationWhen(trigger) {
  if (!trigger) return "";
  if (trigger.kind === "every") {
    const minutes = trigger.minutes;
    return minutes % 60 === 0 ? tr("every {n} h", { n: minutes / 60 }) : tr("every {n} min", { n: minutes });
  }
  if (trigger.kind === "cron") return tr("cron {expr}", { expr: trigger.cron });
  if (trigger.kind === "at") return tr("once, {when}", { when: String(trigger.at).replace("T", " ").slice(0, 16) });
  return tr("when process {id} ends", { id: trigger.process });
}

// Pure: the status shown on the badge (a paused record keeps its stored status, `active`).
function automationBadge(record) {
  if (record.status === "active" && !record.enabled) return "paused";
  return record.status;
}

// Pure: a finished automation (a one-shot that ran) never runs again; paused and failed ones stay with the active list.
function automationFinished(record) {
  return record.status === "done";
}

// Pure: one-shot triggers fire once (at, process_end); every and cron repeat.
function automationKindGroup(record) {
  return record.trigger?.kind === "at" || record.trigger?.kind === "process_end" ? "once" : "recurring";
}

// Pure: does the record pass the toolbar filters? view = { agent, kind, state }, "" = no filter.
function automationMatches(record, view) {
  if (view.agent && record.agent_id !== view.agent) return false;
  if (view.kind && automationKindGroup(record) !== view.kind) return false;
  if (view.state) {
    const wanted = view.state === "finished" ? "done" : view.state;
    if (automationBadge(record) !== wanted) return false;
  }
  return true;
}

// Pure: a sorted copy. "next": soonest next run first, the ones without a next run last (most recent run first);
// "last": most recent run first, never-run last; "title": A-Z.
function automationSorted(records, sort) {
  const text = (record) => record.title || "";
  const byTitle = (a, b) => text(a).localeCompare(text(b));
  const latestFirst = (a, b) => (b.last_run || "").localeCompare(a.last_run || "") || byTitle(a, b);
  const order = {
    title: byTitle,
    last: (a, b) => (!a.last_run - !b.last_run) || latestFirst(a, b),
    next: (a, b) => {
      const soon = (r) => (r.status === "active" && r.enabled ? r.next_run : null);
      const x = soon(a), y = soon(b);
      if (x && y) return x.localeCompare(y) || byTitle(a, b);
      return (!x - !y) || latestFirst(a, b);
    },
  };
  return [...records].sort(order[sort] ?? order.next);
}

// Pure: the trigger object the API expects, from the form fields (the date-time input has no zone: it is Madrid time).
function automationTriggerFromForm(fields) {
  if (fields.kind === "every") return { kind: "every", minutes: Number(fields.minutes) || 0 };
  if (fields.kind === "cron") return { kind: "cron", cron: String(fields.cron || "").trim() };
  if (fields.kind === "at") return { kind: "at", at: String(fields.at || "") };
  return { kind: "process_end", process: String(fields.process || "").trim() };
}

function automationLocalTime(value) {
  if (!value) return "—";
  const when = new Date(value);
  return Number.isNaN(when.getTime()) ? value : when.toLocaleString(state.preferences?.language === "es" ? "es-ES" : undefined, { dateStyle: "short", timeStyle: "short" });
}

// The agent's round picture (or its initial), drawn by the same helper as the switcher; the name is the tooltip and label.
function automationAvatar(record) {
  const agent = state.user?.agents?.find((candidate) => candidate.id === record.agent_id);
  const name = record.agent_name || agent?.name || record.agent_id || "";
  const node = element("span", { className: "automation-avatar", title: name });
  node.setAttribute("role", "img");
  node.setAttribute("aria-label", name);
  renderAvatar(node, agent?.avatar, name);
  return node;
}

function automationRow(record) {
  const badge = element("span", { className: `task-badge ${automationBadge(record)}`, textContent: tr(automationBadge(record)) });
  const title = element("strong", { className: "tasks-row-title", textContent: record.title });
  const picture = automationAvatar(record);
  const bits = [record.agent_name, automationWhen(record.trigger)];
  if (record.next_run && record.enabled && record.status === "active") bits.push(tr("next {when}", { when: automationLocalTime(record.next_run) }));
  if (record.last_run) bits.push(tr("last {when}", { when: automationLocalTime(record.last_run) }));
  bits.push(tr("{count} runs", { count: record.runs }));
  const meta = element("div", { className: "tasks-row-meta" }, element("span", { textContent: bits.join(" · ") }));
  const error = element("div", { className: "task-error", hidden: true });
  error.setAttribute("role", "alert");
  const button = (text, icon, handler) => {
    const node = element("button", { type: "button", className: "icon-btn automation-action", title: text });
    node.setAttribute("aria-label", text);
    node.innerHTML = ICONS[icon];
    node.addEventListener("click", handler);
    return node;
  };
  const act = (path, options = { method: "POST" }) => async () => {
    error.hidden = true;
    try { await api(`/api/automations/${record.id}${path}`, options); } catch (err) { showTaskError(error, err); return; }
    automationPanelRefresh();
  };
  const actions = element("div", { className: "automation-actions" });
  if (record.status === "active") {
    actions.append(record.enabled ? button(tr("Pause"), "pause", act("/pause")) : button(tr("Resume"), "play", act("/resume")));
  }
  actions.append(
    button(tr("Edit"), "pencil", () => automationFormOpen(record)),
    button(tr("Delete"), "trash", async () => {
      const ok = await confirmDialog({
        title: tr("Delete automation"), message: tr("Delete this automation?"), confirmLabel: tr("Delete automation"), danger: true,
      });
      if (ok) act("", { method: "DELETE" })();
    }),
  );
  const row = element("li", { className: "tasks-row automation-row" }, element("div", { className: "tasks-row-head" }, picture, badge, title, actions), meta, error);
  row.dataset.enabled = String(record.enabled);
  row.dataset.id = record.id;
  if (record.history?.length) {
    const details = element("details", {}, element("summary", { textContent: tr("History") }));
    const list = element("ul", { className: "automation-history" });
    for (const entry of [...record.history].reverse()) {
      list.append(element("li", { textContent: `${automationLocalTime(entry.at)} · ${entry.outcome}` }));
    }
    details.append(list);
    row.append(details);
  }
  return row;
}

const AUTOMATION_VIEW_KEY = "recall.automationsView";
function automationViewLoad() {
  try {
    const value = JSON.parse(localStorage.getItem(AUTOMATION_VIEW_KEY) || "{}");
    return { sort: ["next", "last", "title"].includes(value.sort) ? value.sort : "next", agent: "", kind: ["once", "recurring"].includes(value.kind) ? value.kind : "", state: ["active", "paused", "failed", "finished"].includes(value.state) ? value.state : "" };
  } catch { return { sort: "next", agent: "", kind: "", state: "" }; }
}
automationPanel.view = automationViewLoad();
function automationViewSave() {
  try { localStorage.setItem(AUTOMATION_VIEW_KEY, JSON.stringify(automationPanel.view)); } catch { /* private mode */ }
}

function renderAutomationPanel() {
  const list = $("automations-list");
  const view = automationPanel.view;
  const shown = automationSorted(automationPanel.items.filter((record) => automationMatches(record, view)), view.sort);
  const finished = shown.filter(automationFinished);
  automationToolbarRender();
  list.replaceChildren(...shown.filter((record) => !automationFinished(record)).map(automationRow));
  // The section is a native <details>: it starts closed and keeps its open state across the 10 s refresh (the node is reused).
  $("automations-finished").hidden = finished.length === 0;
  $("automations-finished-summary").textContent = tr("Finished ({count})", { count: finished.length });
  $("automations-finished-list").replaceChildren(...finished.map(automationRow));
  $("automations-empty").hidden = automationPanel.items.length > 0 || !automationPanel.loaded;
  $("automations-nomatch").hidden = !(automationPanel.items.length > 0 && shown.length === 0);
}

// The toolbar: sort and three filters. The agent options come from the automations themselves.
function automationToolbarRender() {
  const view = automationPanel.view;
  $("automations-toolbar").hidden = automationPanel.items.length === 0;
  const agents = new Map(automationPanel.items.map((record) => [record.agent_id, record.agent_name || record.agent_id]));
  if (view.agent && !agents.has(view.agent)) view.agent = "";
  const fill = (id, options, value) => {
    const select = $(id);
    select.replaceChildren(...options.map(([key, label]) => element("option", { value: key, textContent: label })));
    select.value = value;
  };
  fill("automations-sort", [["next", tr("Next run")], ["last", tr("Last run")], ["title", tr("Title")]], view.sort);
  fill("automations-filter-agent", [["", tr("All agents")], ...[...agents].sort((a, b) => a[1].localeCompare(b[1]))], view.agent);
  fill("automations-filter-kind", [["", tr("All types")], ["once", tr("One-shot")], ["recurring", tr("Recurring")]], view.kind);
  fill("automations-filter-state", [["", tr("All states")], ["active", tr("active")], ["paused", tr("paused")], ["failed", tr("failed")], ["finished", tr("Finished")]], view.state);
}

for (const [id, key] of [["automations-sort", "sort"], ["automations-filter-agent", "agent"], ["automations-filter-kind", "kind"], ["automations-filter-state", "state"]]) {
  $(id).addEventListener("change", () => {
    automationPanel.view[key] = $(id).value;
    automationViewSave();
    renderAutomationPanel();
  });
}

async function automationPanelRefresh() {
  if (!$("tasks-dialog").open || !state.user) return;
  clearTimeout(automationPanel.timer);
  try {
    const data = await api("/api/automations");
    automationPanel.items = data.automations;
    automationPanel.loaded = true;
    renderAutomationPanel();
    $("tasks-error").hidden = true;
  } catch (err) {
    showTaskError($("tasks-error"), err);
  }
  if ($("tasks-dialog").open) automationPanel.timer = setTimeout(automationPanelRefresh, 10000);
}

function automationKindChanged() {
  const kind = $("automation-kind").value;
  for (const name of ["every", "cron", "at", "process"]) {
    $(`automation-field-${name}`).hidden = name !== (kind === "process_end" ? "process" : kind);
  }
}

function automationFormOpen(record = null) {
  automationPanel.editing = record;
  const agents = state.user?.agents ?? [];
  $("automation-agent").replaceChildren(...agents.map((agent) => element("option", { value: agent.id, textContent: agent.name })));
  $("automation-agent").disabled = Boolean(record);
  $("automation-agent").value = record?.agent_id ?? state.agentId ?? agents[0]?.id ?? "";
  $("automation-title").value = record?.title ?? "";
  $("automation-instruction").value = record?.instruction ?? "";
  const trigger = record?.trigger ?? { kind: "every", minutes: 60 };
  $("automation-kind").value = trigger.kind;
  $("automation-minutes").value = trigger.minutes ?? 60;
  $("automation-cron").value = trigger.cron ?? "";
  $("automation-at").value = trigger.kind === "at" ? String(trigger.at).slice(0, 16) : "";
  $("automation-process").value = trigger.process ?? "";
  $("automation-remember").checked = record?.remember !== false;  // older records have no field: on
  $("automation-error").hidden = true;
  automationKindChanged();
  $("automation-form").hidden = false;
  $("automation-instruction").focus();
}

$("automation-kind").addEventListener("change", automationKindChanged);
$("automation-new").addEventListener("click", () => automationFormOpen(null));
$("automation-cancel").addEventListener("click", () => { $("automation-form").hidden = true; });
$("automation-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const fields = {
    kind: $("automation-kind").value, minutes: $("automation-minutes").value, cron: $("automation-cron").value,
    at: $("automation-at").value, process: $("automation-process").value,
  };
  const trigger = automationTriggerFromForm(fields);
  const record = automationPanel.editing;
  $("automation-error").hidden = true;
  try {
    if (record) {
      await api(`/api/automations/${record.id}`, {
        method: "PATCH",
        body: JSON.stringify({ instruction: $("automation-instruction").value, title: $("automation-title").value, trigger, remember: $("automation-remember").checked }),
      });
    } else {
      await api("/api/automations", {
        method: "POST",
        body: JSON.stringify({ agent_id: $("automation-agent").value, instruction: $("automation-instruction").value, title: $("automation-title").value, trigger, remember: $("automation-remember").checked }),
      });
    }
  } catch (err) {
    showTaskError($("automation-error"), err);
    return;
  }
  $("automation-form").hidden = true;
  automationPanelRefresh();
});
// closing the dialog stops the automation refresh
$("tasks-dialog").addEventListener("close", () => clearTimeout(automationPanel.timer));
// ---- end automations panel
// ---- end task cards: DOM

function approvalInitialState() {
  return { phase: "pending", kind: null, error: null, decision: null };
}

function approvalActive(current) {
  return current.phase === "pending" || current.phase === "submitting";
}

// Card state machine. Phases: pending -> submitting -> resolved | expired; a failed answer goes back to pending.
// Actions: submit {decision}, answered {status}, failed {status, message}, resolved {decision, reason}, gone {expired}.
// The server's `approval_resolved` is the truth: it overrides an "expired" mark, but a settled card never changes again.
function approvalTransition(current, action) {
  const settled = current.phase === "resolved" || current.phase === "expired";
  switch (action.type) {
    case "submit":
      return current.phase === "pending" ? { phase: "submitting", kind: null, error: null, decision: action.decision } : current;
    case "resolved":
      if (current.phase === "resolved") return current;
      return {
        phase: "resolved", kind: approvalOutcome(action.decision, action.reason), error: null, decision: current.decision,
        ...(action.scope ? { scope: action.scope } : {}),
      };
    case "answered":
      if (settled) return current;
      return {
        phase: "resolved", kind: approvalOutcome(action.status, null), error: null, decision: current.decision,
        ...(action.scope ? { scope: action.scope } : {}),
      };
    case "failed":
      if (settled) return current;
      if (action.status === 404) return { phase: "expired", kind: "expired", error: null, decision: current.decision };
      return { phase: "pending", kind: null, error: action.message || "", decision: null };
    case "gone":
      if (settled) return current;
      return { phase: "resolved", kind: action.expired ? "timed_out" : "unknown", error: null, decision: current.decision };
    default:
      return current;
  }
}

const approvalEntries = new Map();
let approvalTimer = null;
let approvalTicks = 0;

function buildApprovalCard(entry) {
  const approval = entry.data;
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  };
  const card = make("div", `approval-card${approval.risk === "dangerous" ? " dangerous" : ""}`);
  card.setAttribute("role", "group");
  card.dataset.approvalId = approval.id;
  const title = make("span", "approval-title", approvalTitle(approval));
  title.id = `approval-title-${approval.id}`;
  card.setAttribute("aria-labelledby", title.id);
  const summary = make("button", "approval-summary");
  summary.type = "button";
  summary.hidden = true;
  summary.setAttribute("aria-expanded", "false");
  summary.addEventListener("click", () => {
    const open = card.classList.toggle("collapsed") === false;
    summary.setAttribute("aria-expanded", String(open));
  });
  const detail = make("div", "approval-detail");
  const countdown = make("span", "approval-countdown");
  countdown.setAttribute("role", "timer");
  countdown.title = tr("Time left");
  const head = make("div", "approval-head");
  head.append(title, make("span", "approval-tool", approval.tool ?? ""));
  if (approval.backend) head.append(make("span", "approval-backend", approval.backend));
  head.append(countdown);
  // focusable so a long command can be scrolled with the keyboard
  const command = make("pre", "approval-command", approval.command ?? "");
  command.tabIndex = 0;
  const attribution = approvalTaskLabel(approval, tr);
  const explanation = make("p", "approval-explanation", approval.explanation ?? "");
  explanation.hidden = !approval.explanation;
  const denied = make("p", "approval-denied", tr("Denied by your rules - asking because this chat is Unrestricted"));
  denied.hidden = !approval.denied_by_rule;
  const failed = make("p", "approval-review-failed");
  failed.hidden = !approval.review_failed;
  if (approval.review_failed) {
    failed.append(make("strong", null, tr("Reviewer unavailable")));
    if (approval.review_reason) failed.append(document.createTextNode(`: ${reviewFailureReason(approval.review_reason, tr)}`));
  }
  if (attribution) detail.append(head, make("p", "approval-task", attribution), denied, failed, explanation, command);
  else detail.append(head, denied, failed, explanation, command);
  card.append(summary, detail);
  for (const [label, value] of [[tr("Working directory"), approval.cwd], [tr("Reason"), approval.reason]]) {
    if (!value) continue;
    const row = make("p", "approval-meta");
    row.append(make("strong", null, `${label}: `), document.createTextNode(value));
    detail.append(row);
  }
  const approveButtons = approvalScopeButtons(approval).map(({ scope, label }, index) => {
    const button = make("button", index === 0 ? "primary" : null, label);
    button.type = "button";
    button.dataset.scope = scope;
    button.addEventListener("click", () => answerApproval(entry, "approve", scope));
    return button;
  });
  const approve = approveButtons[0];
  const deny = make("button", null, tr("Deny"));
  deny.type = "button";
  deny.addEventListener("click", () => answerApproval(entry, "deny"));
  const actions = make("div", "approval-actions");
  actions.append(...approveButtons, deny);
  const status = make("p", "approval-status");
  status.setAttribute("role", "status");
  const error = make("p", "approval-error");
  error.setAttribute("role", "alert");
  detail.append(actions, status, error);
  entry.nodes = { card, explanation, summary, countdown, actions, approve, approveButtons, deny, status, error };
  return card;
}

function renderApproval(entry) {
  const { phase, kind, error, decision } = entry.state;
  const { card, summary, countdown, actions, approveButtons, deny, status, error: errorNode } = entry.nodes;
  const active = approvalActive(entry.state);
  card.classList.toggle("resolved", !active);
  summary.hidden = active;
  if (!active) {
    summary.textContent = approvalSummary(entry.data, kind);
    summary.title = approvalSummary(entry.data, kind, Infinity);  // the full command on hover
    // a settled card folds up once so long histories stay compact; the user can unfold it
    if (!entry.folded) {
      entry.folded = true;
      card.classList.add("collapsed");
    }
  }
  updateApprovalIndicator();
  card.dataset.outcome = kind ?? "";
  actions.hidden = !active;
  for (const button of [...approveButtons, deny]) button.disabled = phase === "submitting";
  countdown.hidden = !active;
  countdown.textContent = approvalCountdownText(entry.data.expires_at, Date.now());
  if (phase === "submitting") {
    status.textContent = tr(decision === "deny" ? "Denying…" : "Approving…");
  } else if (kind) {
    status.replaceChildren(Object.assign(document.createElement("span"), {
      className: `approval-badge ${kind}`, textContent: approvalOutcomeLabel(kind) + (kind === "approved" ? approvalScopeSuffix(entry.state.scope) : ""),
    }));
  } else {
    status.textContent = "";
  }
  errorNode.textContent = phase === "expired" ? tr("This approval expired or was already answered.") : error ?? "";
}

function applyApproval(entry, action) {
  entry.state = approvalTransition(entry.state, action);
  renderApproval(entry);
}

// Draws the card for a pending approval once (events and the pending list may both report it); `place(node)` inserts it.
function showApproval(approval, place) {
  const existing = approvalEntries.get(approval.id);
  if (existing) return existing;
  const entry = {
    id: approval.id, createdAt: Date.now(), state: approvalInitialState(),
    data: { agent_id: state.agentId, chat_id: state.chatId, ...approval },
  };
  place(buildApprovalCard(entry), entry.data);
  approvalEntries.set(entry.id, entry);
  renderApproval(entry);
  if (!approvalTimer) approvalTimer = setInterval(approvalTimerTick, 1000);
  return entry;
}

// The small model's sentence arrives after the card; a card already drawn is filled in, one drawn later gets it from its data.
function explainApproval({ id, text }) {
  const entry = approvalEntries.get(id);
  if (!entry || !text) return;
  entry.data.explanation = text;
  entry.nodes.explanation.textContent = text;
  entry.nodes.explanation.hidden = false;
}

function settleApproval({ id, decision, reason, scope }) {
  const entry = approvalEntries.get(id);
  if (entry) applyApproval(entry, { type: "resolved", decision, reason, scope });
}

async function answerApproval(entry, decision, scope = "once") {
  if (entry.state.phase !== "pending") return;
  applyApproval(entry, { type: "submit", decision });
  const { agent_id: agentId, chat_id: chatId, id } = entry.data;
  const listed = (state.navChats ?? []).find((chat) => chat.agent_id === agentId && chat.id === chatId);
  if (listed?.pending_approvals > 0) patchChatRows([{ agent_id: agentId, chat_id: chatId, pending_approvals: listed.pending_approvals - 1 }]);   // optimistic; the server's patch and list follow
  try {
    const result = await api(
      `/api/agents/${encodeURIComponent(agentId)}/chats/${encodeURIComponent(chatId)}/approvals/${encodeURIComponent(id)}`,
      { method: "POST", body: JSON.stringify({ decision, scope }) },
    );
    applyApproval(entry, { type: "answered", status: result?.status, scope: result?.scope });
    if (result?.error) {  // the approval event may have settled the card first: show the note either way
      entry.state = { ...entry.state, error: tr("Approved once only. The rule was not saved: {error}", { error: result.error }) };
      renderApproval(entry);
    }
  } catch (err) {
    applyApproval(entry, {
      type: "failed", status: err.status,
      message: tr("Could not send the answer: {error}", { error: err.message }),
    });
  }
}

// Once a second: countdowns; every third second: ask the server which approvals are still pending, which also
// settles cards whose resolution this page never saw (a reload, another client or a dropped stream).
function approvalTimerTick() {
  const chats = new Map();
  for (const entry of approvalEntries.values()) {
    if (!approvalActive(entry.state)) continue;
    entry.nodes.countdown.textContent = approvalCountdownText(entry.data.expires_at, Date.now());
    chats.set(`${entry.data.agent_id}/${entry.data.chat_id}`, [entry.data.agent_id, entry.data.chat_id]);
  }
  if (!chats.size) {
    clearInterval(approvalTimer);
    approvalTimer = null;
    return;
  }
  approvalTicks++;
  updateApprovalIndicator();
  if (approvalTicks % 3 === 0) for (const [agentId, chatId] of chats.values()) syncApprovals(agentId, chatId);
}

// Restored cards go into the last assistant message, before the tool step they belong to, else at its end; never at the top.
function placeApprovalInView(node, approval) {
  if (!state.view) return;
  const bubbles = [...state.view.querySelectorAll(":scope > .msg.assistant")].filter((el) => !el.classList.contains("error-only"));
  const last = bubbles[bubbles.length - 1];
  const reply = last ? replyViews.get(last) : null;
  if (reply) reply.placeApproval(node, approval);
  else state.view.append(node);
  scrollDown();
}

const replyViews = new WeakMap();

// Small bar under the chat while any approval of this chat waits for an answer; it jumps to the first one.
function updateApprovalIndicator() {
  const pending = [...approvalEntries.values()].filter((entry) => approvalActive(entry.state)
    && entry.data.agent_id === state.agentId && entry.data.chat_id === state.chatId && entry.nodes?.card.isConnected);
  let bar = document.getElementById("approval-pending");
  watchApprovalCards(pending.map((entry) => entry.nodes.card));
  if (!pending.length) {
    if (bar) bar.hidden = true;
    return;
  }
  if (!bar) {
    bar = document.createElement("button");
    bar.id = "approval-pending";
    bar.type = "button";
    bar.setAttribute("role", "status");
    bar.addEventListener("click", () => {
      const first = [...approvalEntries.values()].find((entry) => approvalActive(entry.state) && entry.nodes?.card.isConnected);
      first?.nodes.card.scrollIntoView({ block: "center", behavior: "smooth" });
    });
    $("messages-wrap").after(bar);
  }
  bar.hidden = pending.every((entry) => approvalCardsSeen.has(entry.nodes.card));  // nothing to jump to when it is already on screen
  const label = approvalPendingLabel(pending.length);
  if (bar.textContent !== label) bar.textContent = label;
}

// Which pending approval cards are inside the visible part of the chat (so the jump bar is only shown for hidden ones).
const approvalCardsSeen = new Set();
let approvalCardsObserver = null;
let approvalCardsWatched = new Set();

function watchApprovalCards(cards) {
  if (typeof IntersectionObserver === "undefined") return;
  approvalCardsObserver ??= new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (entry.isIntersecting) approvalCardsSeen.add(entry.target);
      else approvalCardsSeen.delete(entry.target);
    }
    updateApprovalIndicator();
  }, { root: $("messages"), threshold: 0.3 });
  const next = new Set(cards);
  for (const card of approvalCardsWatched) if (!next.has(card)) { approvalCardsObserver.unobserve(card); approvalCardsSeen.delete(card); }
  for (const card of next) if (!approvalCardsWatched.has(card)) approvalCardsObserver.observe(card);
  approvalCardsWatched = next;
}

// Loads a chat's pending approvals: draws the missing cards (current chat only) and settles cards the server no longer lists.
async function syncApprovals(agentId, chatId) {
  const session = state.session;
  const startedAt = Date.now();
  let pending;
  try {
    pending = await api(`/api/agents/${encodeURIComponent(agentId)}/chats/${encodeURIComponent(chatId)}/approvals`);
  } catch {
    return;
  }
  if (session !== state.session || !Array.isArray(pending)) return;
  const listed = new Set(pending.map((approval) => approval.id));
  for (const approval of pending) if (approval.explanation) explainApproval({ id: approval.id, text: approval.explanation });
  if (state.agentId === agentId && state.chatId === chatId) {
    for (const approval of pending) showApproval({ agent_id: agentId, chat_id: chatId, ...approval }, placeApprovalInView);
  }
  for (const entry of approvalEntries.values()) {
    const data = entry.data;
    if (data.agent_id !== agentId || data.chat_id !== chatId || !approvalActive(entry.state)) continue;
    if (listed.has(entry.id) || entry.createdAt >= startedAt) continue;
    applyApproval(entry, { type: "gone", expired: approvalExpires(data.expires_at) && approvalRemaining(data.expires_at, Date.now()) === 0 });
  }
}

// A chat view that is drawn again loses its cards: forget them so the pending list can draw them back.
function forgetApprovals(agentId, chatId) {
  for (const [id, entry] of approvalEntries) {
    if (entry.data.agent_id === agentId && entry.data.chat_id === chatId) approvalEntries.delete(id);
  }
  updateApprovalIndicator();
}

function resetApprovals() {
  approvalEntries.clear();
  clearInterval(approvalTimer);
  approvalTimer = null;
  updateApprovalIndicator();
}

// ------------------------------------------------------------------ terminal settings (agent form)

// Backend choices by name and type (never hosts or keys), with the user's description; a saved backend that no longer
// exists stays selectable so the error can be seen. `savedNames` are the backends the agent already uses.
function terminalBackendOptions(backends, savedNames) {
  const options = (backends ?? []).map((backend) => ({
    value: backend.name, label: `${backend.name} (${backend.type})`, description: backend.description ?? "",
  }));
  for (const saved of savedNames ?? []) {
    if (!options.some((option) => option.value === saved)) {
      options.push({ value: saved, label: tr("{name} (not defined)", { name: saved }), description: "" });
    }
  }
  return options;
}

// One row per backend of the user (plus saved ones that vanished): allowed or not, with its saved or default settings.
function terminalBackendRows(backends, saved) {
  const used = saved?.backends ?? {};
  return terminalBackendOptions(backends, Object.keys(used)).map((option) => {
    const entry = used[option.value];
    return {
      name: option.value, label: option.label, description: option.description, allowed: Boolean(entry),
      workdir: entry?.workdir ?? "~",
    };
  });
}

// The default backend among the allowed names: the preferred one when it is still allowed, else the first.
function terminalDefaultBackend(allowedNames, preferred) {
  return allowedNames.includes(preferred) ? preferred : allowedNames[0] ?? "";
}

// The `terminal` block to save: the form's fields while the group is enabled, else the saved block untouched.
// Per-backend fields the form does not edit (timeout_seconds) are kept from the saved block.
function buildTerminalConfig(saved, enabled, fields) {
  if (!enabled) return saved ?? null;
  const allowed = (fields.backends ?? []).filter((field) => field.allowed);
  if (!allowed.length) return null;
  const backends = {};
  for (const field of allowed) {
    const { approvals: _removed, ...kept } = saved?.backends?.[field.name] ?? {};  // the per-backend mode no longer exists
    backends[field.name] = { ...kept, workdir: field.workdir.trim() || "~" };
  }
  const { backend: _old, workdir: _oldWorkdir, allow_in_dream: _oldDream, ...rest } = saved ?? {};
  return {
    ...rest,
    backends,
    default_backend: terminalDefaultBackend(allowed.map((field) => field.name), fields.defaultBackend),
    timeout_seconds: Number(fields.timeout),
  };
}

// ------------------------------------------------------------------ permission levels and approval rules (agent form)
// Pure helpers over the catalog of GET /api/levels (names, descriptions, the minimum level of every group); they mirror
// required_level_reason() in src/config/levels.py, and the catalog is built from the code that enforces the levels.

const LEARNED_RULE_REASON = "approved always for this agent"; // the `reason` of rules written from an approval card

function levelNumber(catalog, name) {
  const found = (catalog?.levels ?? []).find((level) => level.name === name);
  return found ? found.number : -1;
}

function levelTitle(catalog, name) {
  const found = (catalog?.levels ?? []).find((level) => level.name === name);
  return found ? found.title : String(name ?? "");
}

// The lowest level covering the form's choices and what sets it. `choices`: { toolGroups, mcp, backends: [{name,
// min_level}] (the terminal backends in use), delegationTargets } where mcp and delegationTargets are booleans.
function requiredLevelFor(catalog, choices) {
  let best = { number: 0, level: catalog.levels[0].name, reason: { kind: "none" } };
  const raise = (name, reason) => {
    const number = levelNumber(catalog, name);
    if (number > best.number) best = { number, level: name, reason };
  };
  const groups = choices.toolGroups ?? [];
  for (const group of groups) raise(catalog.groups[group] ?? catalog.levels[0].name, { kind: "group", name: group });
  if (choices.mcp) raise(catalog.mcp, { kind: "mcp" });
  if (groups.includes("terminal")) {
    const backends = (choices.backends ?? []).filter((backend) => backend.min_level);
    // no backend to judge the class by: the conservative ssh machine level
    if (!backends.length) raise(catalog.services.terminal_ssh, { kind: "group", name: "terminal" });
    // every backend class has its own level (sandbox, machine, local or root)
    for (const backend of backends) raise(backend.min_level, { kind: "backend", name: backend.name });
  }
  if (groups.includes("delegate") && choices.delegationTargets) raise(catalog.delegation_targets, { kind: "delegation" });
  return best;
}

// How the selected level stands against the choices and the user's maximum: problem is null, "above_max" (the choices
// need more than the user may give: remove something or ask an administrator), "below_required" (raise the level) or
// "exceeds_max" (the selected level itself is above the maximum).
function levelAdvice(catalog, selectedName, choices, maxName) {
  const required = requiredLevelFor(catalog, choices);
  const selected = levelNumber(catalog, selectedName);
  const max = levelNumber(catalog, maxName);
  let problem = null;
  if (required.number > max) problem = "above_max";
  else if (required.number > selected) problem = "below_required";
  else if (selected > max) problem = "exceeds_max";
  return { required, problem };
}

// The select's options: one per level, those above the user's maximum disabled.
function levelOptions(catalog, maxName) {
  const max = levelNumber(catalog, maxName);
  return (catalog?.levels ?? []).map((level) => ({
    value: level.name, label: `${level.title} (${level.number})`, disabled: level.number > max,
  }));
}

// One line for a level, from the texts of its services (translate: the same function for every part).
function levelDescriptionText(catalog, name, translate) {
  const found = (catalog?.levels ?? []).find((level) => level.name === name);
  return found ? sentenceCase(found.parts.map(translate).join("; ")) : "";
}

function sentenceCase(text) {
  const chars = [...String(text ?? "")];
  return chars.length ? chars[0].toUpperCase() + chars.slice(1).join("") : "";
}

// The items of a level's description: the short text (capitalised) and, apart, the technical detail that the service text
// carries in parentheses (tool group names, when it asks), which the UI shows as a tooltip instead of in the line.
function levelDescriptionItems(catalog, name, translate) {
  const found = (catalog?.levels ?? []).find((level) => level.name === name);
  return (found?.parts ?? []).map((part) => {
    const text = String(translate(part));
    const match = text.match(/^([^(]*?)\s*\(([^)]*)\)\s*$/);
    return match ? { text: sentenceCase(match[1]), detail: sentenceCase(match[2]) } : { text: sentenceCase(text), detail: "" };
  });
}

// Badges for the Tools tab: the tool groups that need more than the selected level, and whether the user's maximum
// also falls short of it. Groups are never hidden.
function toolGroupBadges(catalog, selectedName, maxName) {
  const selected = levelNumber(catalog, selectedName);
  const max = levelNumber(catalog, maxName);
  const badges = {};
  for (const [group, level] of Object.entries(catalog?.groups ?? {})) {
    const number = levelNumber(catalog, level);
    if (number > selected) badges[group] = { level, overMax: number > max };
  }
  return badges;
}

// What the service that sets the required level is called in a message.
function levelReasonText(reason, groupName) {
  switch (reason?.kind) {
    case "group": return tr("tool group '{name}'", { name: groupName(reason.name) });
    case "mcp": return tr("MCP servers");
    case "backend": return tr("terminal backend '{name}'", { name: reason.name });
    case "delegation": return tr("delegation to other agents");
    default: return tr("no service");
  }
}

// The inline message under the selector ("" when everything fits).
function levelMessage(catalog, advice, selectedName, maxName, groupName) {
  const service = levelReasonText(advice.required.reason, groupName);
  const needed = levelTitle(catalog, advice.required.level);
  const max = levelTitle(catalog, maxName);
  switch (advice.problem) {
    case "above_max":
      return tr("{service} needs the level {needed}, above your maximum level {max}. Remove {service} or ask an administrator to raise your maximum.", { service, needed, max });
    case "below_required":
      return tr("{service} needs the level {needed}, but this agent is {level}. Raise the level to {needed} or remove {service}.", { service, needed, level: levelTitle(catalog, selectedName) });
    case "exceeds_max":
      return tr("The level {level} is above your maximum level {max}. Choose {max} or lower, or ask an administrator to raise your maximum.", { level: levelTitle(catalog, selectedName), max });
    default:
      return "";
  }
}

// The `level` to send: the selected one when the user chose it or the form moved it, else nothing (the stored level, or
// the one the configuration needs, stays as it is).
function levelPayload(selectedName, initialName, touched) {
  return selectedName && (touched || selectedName !== initialName) ? { level: selectedName } : {};
}

// Server errors about the level (HTTP 400, stable codes) show next to the selector.
function isLevelErrorCode(code) {
  return code === "level_exceeds_max" || code === "level_below_required" || code === "level_required_above_max";
}

// Errors about the approval rules (the model's validation, or the blanket-allow guardrail) show in the rule editor.
function isRuleError(error) {
  return error?.code === "approval_rule_not_allowed" || /approval_rules|approval rule/i.test(String(error?.message ?? ""));
}

// The agent's own rules split into the ones the editor shows (written by hand) and the learned ones (from approval cards).
function splitApprovalRules(rules) {
  const learned = (rules ?? []).filter((rule) => rule.reason === LEARNED_RULE_REASON);
  const manual = (rules ?? []).filter((rule) => rule.reason !== LEARNED_RULE_REASON);
  return { manual, learned };
}

// One rule from the editor's fields. `base` is the rule being edited: keys the editor does not show (id, reason) stay.
function buildApprovalRule(base, fields) {
  const rule = { ...(base ?? {}), verdict: fields.verdict, tool: fields.tool || "any" };
  for (const key of ["command", "path", "backend"]) {
    const value = String(fields[key] ?? "").trim();
    if (value) rule[key] = value;
    else delete rule[key];
  }
  if (fields.backendKind) rule.backend_kind = fields.backendKind;
  else delete rule.backend_kind;
  if (fields.dangerous === "yes") rule.dangerous = true;
  else if (fields.dangerous === "no") rule.dangerous = false;
  else delete rule.dangerous;
  if (fields.exact && (rule.command || rule.path)) rule.exact = true;
  else delete rule.exact;
  return rule;
}

// The editor's values as the fields of one row (the inverse of buildApprovalRule).
function approvalRuleFields(rule) {
  return {
    verdict: rule?.verdict ?? "ask", tool: rule?.tool ?? "any", command: rule?.command ?? "", path: rule?.path ?? "",
    backend: rule?.backend ?? "", backendKind: rule?.backend_kind ?? "",
    dangerous: rule?.dangerous === true ? "yes" : rule?.dangerous === false ? "no" : "", exact: Boolean(rule?.exact),
  };
}

// The `approval_rules` to save: the editor's rules, then the learned ones (the editor does not show them, saving must not drop them).
function approvalRulesBody(defaultVerdict, manualRules, learnedRules) {
  return { ...(defaultVerdict ? { default: defaultVerdict } : {}), rules: [...manualRules, ...learnedRules] };
}

// Administrator screen: the agents whose level is above a candidate maximum.
function agentsAboveCeiling(catalog, agents, ceilingName) {
  const ceiling = levelNumber(catalog, ceilingName);
  return (agents ?? []).filter((agent) => levelNumber(catalog, agent.level) > ceiling);
}

// ------------------------------------------------------------------ delegation settings (agent form)

// the groups a task may be given (DELEGATE_GRANTABLE_GROUPS in src/agent/tool_groups.py) and the default selection
const DELEGATION_GRANTABLE_GROUPS = ["web"];
const DELEGATION_DEFAULT_GROUPS = ["web"];

// One row per OTHER agent of the user (plus saved targets that vanished, so the error can be seen): allowed or not,
// and whether it may write its own memory while running the task.
function delegationTargetRows(agents, selfId, saved) {
  const used = new Map((saved?.targets ?? []).map((target) => [target.agent, Boolean(target.remember)]));
  const rows = (agents ?? []).filter((agent) => agent.id !== selfId).map((agent) => ({
    id: agent.id, name: agent.name || agent.id, allowed: used.has(agent.id), remember: used.get(agent.id) ?? false, missing: false,
  }));
  for (const [id, remember] of used) {
    if (!rows.some((row) => row.id === id)) rows.push({ id, name: id, allowed: true, remember, missing: true });
  }
  return rows;
}

// The `delegation` block to save: the form's fields while the `delegate` group is ticked, else the saved block
// untouched, so saving the agent never drops a customised block back to the defaults.
function buildDelegationConfig(saved, groupChecked, fields) {
  if (!groupChecked) return saved ?? null;
  const block = {
    ...(saved ?? {}),
    enabled: Boolean(fields.enabled),
    allowed_groups: [...(fields.allowedGroups ?? [])],
    max_parallel: fields.maxParallel ?? null,
    timeout_seconds: fields.timeout ?? null,
    max_tokens: fields.maxTokens ?? null,
    default_model: (fields.defaultModel ?? "").trim() || null,
    targets: (fields.targets ?? []).filter((row) => row.allowed).map((row) => ({ agent: row.id, remember: Boolean(row.remember) })),
  };
  // empty = the model's default (20000), so the key is dropped; 0 = no limit
  if (fields.taskTextMaxChars != null) block.task_text_max_chars = fields.taskTextMaxChars;
  else delete block.task_text_max_chars;
  return block;
}

// Save errors about the delegation block belong next to it.
function isDelegationError(message) {
  return /delegation/i.test(String(message ?? ""));
}

// Save errors about the terminal block (missing backend, local disabled, bad fields) belong next to it.
function isTerminalError(message) {
  return /terminal/i.test(String(message ?? ""));
}

function addMessage(role, parent = state.view ?? $("messages"), author = null) {
  const el = document.createElement("div");
  el.className = `msg ${role}`;
  if (role === "assistant") el.dataset.author = author ? author.name : currentAgentName();
  else if (role === "command") el.dataset.author = "RECALL";
  else if (role === "user" && author) el.dataset.author = author.name;  // a shared agent: who wrote it
  let body = document.createElement("div");
  body.className = "body";
  let raw = "";
  // The reply is a timeline: text before a step (tool call, approval card) stays above it, later text opens a new body below it.
  const bodies = [body];
  const starts = [0];
  let thinking = null;  // the thinking segment that still takes chunks: nothing was added after it yet
  let thinkingRaw = "";
  let turnProvider = null;
  let memoryIndicator = null;
  let workingLine = null;  // the "working…" line (see `working`), removed by the first text or error
  let actionCount = 0;
  let liveSteps = [];  // tool steps of this reply (state from toolStepsApply) and their DOM nodes, same indexes
  const liveNodes = [];
  let attachmentBox = null;
  let badge = null;
  function setPicture(avatar) {  // the big picture at the start of the reply (hidden by the show_agent_avatar setting)
    badge?.remove();
    badge = null;
    const picture = messageAvatar(avatar);
    if (!picture) return;
    const image = element("img", { alt: "", draggable: false });
    const own = element("span", { className: "msg-avatar" }, image);
    if (picture.free) own.dataset.avatarStyle = "free";
    image.addEventListener("error", () => own.remove());
    image.src = picture.src;
    el.prepend(own);
    badge = own;
  }
  if (role === "assistant") setPicture(author ? author.avatar : currentAgentAvatar());
  el.append(body);
  parent.append(el);
  function renderOne(target, text) {
    if (role === "assistant") {
      renderMarkdown(target, text, true, true);
    } else {
      target.textContent = text;
    }
  }
  // The list of explorer links under the reply, outside the bodies (they are re-rendered); refreshed after each render.
  let linksFooter = null;
  function renderLinksFooter() {
    if (role !== "assistant") return;
    const items = globalThis.ExplorerLinks.collect(el.querySelectorAll("a.explorer-link"));
    if (!items.length && !linksFooter) return;
    if (!linksFooter) {
      linksFooter = element("div", { className: "explorer-links-footer" });
    }
    const draw = () => {
      globalThis.ExplorerLinks.drawFooter(linksFooter, items, document, tr);
      if (items.length && linksFooter.previousElementSibling !== bodies[bodies.length - 1]) bodies[bodies.length - 1].after(linksFooter);
      syncExplorerLinkFailures(el);
    };
    linksFooter._redraw = draw;
    draw();
  }
  function renderBody(all = false) {
    if (all) {
      const parts = textSegments(raw, starts);
      bodies.forEach((target, i) => renderOne(target, parts[i]));
    } else {
      renderOne(body, raw.slice(starts[starts.length - 1]));
    }
    renderLinksFooter();
  }
  // Puts a step in the timeline at the current point: after the text so far, with fresh text below it.
  function addStep(node, keepThinking = false) {
    if (!keepThinking) thinking = null;
    let anchor = body;
    if (raw.length > starts[starts.length - 1]) {
      const next = document.createElement("div");
      next.className = "body";
      body.after(next);
      anchor = next;
      body = next;
      bodies.push(body);
      starts.push(raw.length);
    }
    // with auto-fold on, steps live in a group ("Reasoning and tools"), open while the reply streams
    if (state.preferences?.auto_fold_steps !== false && node.matches(STEP_SELECTOR)) {
      let group = anchor.previousElementSibling;
      if (stepGroupPlacement(group?.matches("details.steps-group")) === "create") {
        group = newStepGroup();
        anchor.before(group);
      }
      group.append(node);
      updateStepGroup(group);
    } else anchor.before(node);
  }
  // Attachments of a message: images, audio and video play right there; anything else shows its name.
  function addStoredButtons(items, attachments, uploads) {
    const seen = {};
    items.forEach((item, i) => {
      const modality = attachments[i].modality || "";
      const stored = (uploads || []).filter((u) => u.modality === modality)[seen[modality] = (seen[modality] ?? -1) + 1];
      const open = stored && !item.querySelector(":scope > .attachment-open") && globalThis.FilePanel?.attachmentButton({ name: stored.name, file: stored.file }, state.chatId);
      if (open) item.append(open);  // opens the upload in the file panel
    });
  }
  function renderAttachmentNames(attachments, replace = false, uploads = null) {
    if (!attachments?.length) return;
    if (!attachmentBox) {
      attachmentBox = document.createElement("div");
      attachmentBox.className = "message-attachments";
      el.insertBefore(attachmentBox, body);
    }
    const items = attachments.map((attachment) => attachmentView(attachment));
    items.forEach((item, i) => { item._order = (attachmentBox._count ?? 0) + i; });
    attachmentBox._count = (attachmentBox._count ?? 0) + items.length;
    // The server stores each upload as `<timestamp>-<name>` and keeps that on the turn (`uploads`, in send order): the n-th
    // file of a kind here is the n-th stored file of that kind. A message just sent gets them from the `uploads` event.
    addStoredButtons(items, attachments, uploads);
    // shown by kind, then size (the stored order is untouched; the buttons above were matched to it first)
    const shown = globalThis.AttachmentCards.displayOrder(attachments).map((i) => items[i]);
    if (replace) attachmentBox.replaceChildren(...shown);
    else attachmentBox.append(...shown);
  }
  // Files the agent hands over (`send_file`) sit in their own box at the very end of the turn: later steps and text are
  // added above it, so it never scrolls out of sight. A person's own attachments stay above the message instead.
  let agentFilesBox = null;
  function renderAgentFiles(files, live = false) {
    const cards = (files || []).filter((file) => file?.type === "file_card");  // `show_file`: cards that open in the file panel
    if (cards.length) renderFileCards(cards, live);
    files = (files || []).filter((file) => file?.type !== "file_card");
    if (!files.length) return;
    if (!agentFilesBox) {
      agentFilesBox = document.createElement("div");
      agentFilesBox.className = "message-attachments agent-files";
      el.append(agentFilesBox);
      new MutationObserver(() => { if (el.lastElementChild !== agentFilesBox) el.append(agentFilesBox); })
        .observe(el, { childList: true });
    }
    agentFilesBox.append(...files.map((file) => {
      const item = attachmentView(file);
      // a copy was kept in the uploads folder: the same small button as on an upload opens it in the file panel
      const open = file.file && globalThis.FilePanel?.attachmentButton({ name: file.name, file: file.file }, state.chatId);
      if (open) item.append(open);
      return item;
    }));
  }
  let fileCardBox = null;
  function renderFileCards(cards, live) {
    if (!fileCardBox) {
      fileCardBox = document.createElement("div");
      fileCardBox.className = "file-cards";
      el.append(fileCardBox);
      new MutationObserver(() => { if (el.lastElementChild !== fileCardBox) el.append(fileCardBox); })
        .observe(el, { childList: true });
    }
    for (const card of cards) {
      fileCardBox.append(globalThis.FilePanel.cardElement(card));
      if (live) globalThis.FilePanel.receiveCard(card);  // the tab appears without taking the focus
    }
  }
  const view = {
    turnMetadata(metadata) { turnProvider = metadata?.provider ?? null; },
    el,
    agentFiles: renderAgentFiles,
    text(chunk, uploads = null) {
      if (Array.isArray(chunk)) {
        const textParts = chunk.filter((part) => part.type === "text").map((part) => part.text);
        raw += textParts.join("");
        renderAttachmentNames(chunk.filter((part) => part.type !== "text").map((part) => (
          part.type === "image_url"
            ? { name: part.name || "image", modality: "image", data_url: part.image_url?.url }
            : { name: part.name || part.type }
        )), true, uploads);
        if (textParts.join("").trim()) thinking = null;
        renderBody();
        return;
      }
      raw += chunk;
      if (chunk.trim()) thinking = null;
      if (workingLine) { workingLine.remove(); workingLine = null; }
      renderBody();
    },
    attachments: (items, uploads) => renderAttachmentNames(items, false, uploads),
    // the stored copies of a message just sent: add the buttons to the items already drawn (players are not redrawn)
    storedUploads(uploads) {
      const items = attachmentBox ? [...attachmentBox.querySelectorAll(":scope > .attachment-name")] : [];
      // the box is shown by kind and size: put the items back in send order before matching, as the server stored them
      const sent = items.filter((item) => item._attachment).sort((a, b) => (a._order ?? 0) - (b._order ?? 0));
      addStoredButtons(sent, sent.map((item) => item._attachment), uploads);
    },
    // what speech-to-text heard, one text per recording of the message in order (the reply's first event)
    // A turn drawn from the queue ("send now") has no players (the queue never carries the audio data back), so its
    // recordings are the audio chips: the heard text is added to the message either way.
    transcripts(texts) {
      const recordings = attachmentBox
        ? [...attachmentBox.querySelectorAll(":scope > .attachment-name")].filter((item) => item._attachment?.modality === "audio")
        : [];
      texts.forEach((heard, position) => {
        if (!heard) return;
        if (recordings[position]) recordings[position]._attachment.transcript = heard;
        raw = raw.trim() ? `${raw.trimEnd()}\n\n${heard}` : heard;
      });
      renderBody();
    },
    // Every reasoning burst is its own segment at its place in the timeline; chunks that follow it directly join it.
    thinking(chunk) {
      if (!thinking) {
        if (!String(chunk).trim()) return;
        thinkingRaw = "";
        thinking = thinkingSegment(turnProvider);
        addStep(thinking.node, true);
      }
      // models end their reasoning with newlines; trimming keeps an empty line from showing under the block
      thinkingRaw += chunk;
      thinking.set(thinkingRaw.trimEnd());
    },
    // `working`: a pulsing line while RECALL does something that streams no text (a /compact); the first text replaces it.
    working(text) {
      if (workingLine) workingLine.remove();
      workingLine = document.createElement("div");
      workingLine.className = "working";
      workingLine.setAttribute("role", "status");
      workingLine.textContent = text;
      el.insertBefore(workingLine, body);
    },
    notice(text) {
      const note = document.createElement("div");
      note.className = "notice";
      note.setAttribute("role", "status");
      note.textContent = text;
      el.insertBefore(note, body);
    },
    memory({ state, matches = 0, fragments = null, query = null }) {
      if (!memoryIndicator) {
        memoryIndicator = document.createElement("div");
        memoryIndicator.setAttribute("role", "status");
        el.prepend(memoryIndicator);  // always the first element of the bubble, above any thinking
      }
      const outcome = state === "done" ? (matches > 0 ? "found" : "none") : state;
      memoryIndicator.className = `memory-indicator ${outcome}`;
      memoryIndicator.dataset.state = state;
      let summary;
      if (outcome === "searching") summary = tr("Associative memory: searching");
      else if (outcome === "skipped") summary = tr("Associative memory: skipped");
      else if (outcome === "none") summary = tr("Associative memory: no matches");
      else if (matches === 1) summary = tr("Associative memory: {count} match", { count: matches });
      else summary = tr("Associative memory: {count} matches", { count: matches });
      const shown = outcome === "found" ? fragments : null;
      const hasDetails = Boolean((Array.isArray(shown) && shown.length) || query);
      memoryIndicator.classList.toggle("expandable", hasDetails);
      if (hasDetails) {
        const button = Object.assign(document.createElement("button"), { type: "button", textContent: summary });
        button.setAttribute("aria-haspopup", "dialog");
        button.addEventListener("click", () => openMemoryDialog(summary, shown, query));
        memoryIndicator.replaceChildren(button);
      } else memoryIndicator.textContent = summary;
    },
    reveal() {  // a bubble made without knowing whether the agent answers: shown by the first output
      el.style.display = "";
    },
    hide() {
      el.style.display = "none";
    },
    discard() {  // the run produced no reply (a message to a person): drop the empty bubble
      el.remove();
    },
    settleMemory() {
      // a search still running when the reply ends, fails or is interrupted was not used
      if (memoryIndicator?.dataset.state === "searching") this.memory({ state: "skipped" });
    },
    // `tool_start`: the step appears now, at its place in the timeline, with a running indicator.
    toolStart(p) {
      const { steps, index } = toolStepsApply(liveSteps, "tool_start", p);
      if (index < liveNodes.length) return;  // a replayed duplicate
      liveSteps = steps;
      liveNodes[index] = actionStep(steps[index].action);
      addStep(liveNodes[index]);
    },
    // The final `tool` event: completes the step started above in place (same position, same open/closed state).
    action(a) {
      actionCount++;
      if (a.files?.length) renderAgentFiles(a.files, true);  // `send_file`: the files the agent hands over; `show_file`: file cards
      const { steps, index } = toolStepsApply(liveSteps, "tool", a);
      const started = index < liveNodes.length;
      liveSteps = steps;
      const node = actionStep(a);
      if (started) {
        const old = liveNodes[index];
        node.open = old.open;
        unwatchRunningStep(old);
        old.replaceWith(node);
      } else {
        addStep(node);
      }
      liveNodes[index] = node;
    },
    // The stream ended or the turn was interrupted: a step without its final event will not get one.
    settleSteps() {
      endStopping();
      liveSteps = liveSteps.map((step, index) => {
        if (step.phase !== "running") return step;
        stopRunningStep(liveNodes[index]);
        return toolStepStop(step);
      });
    },
    // The turn is done: see foldReplySteps.
    foldSteps(options) { return foldReplySteps(el, options); },
    // `task_started`: a task launched by a `task_start` that is still running (wait=true): bind its card to the id now.
    taskStarted(p) {
      const { steps, index } = toolStepBindTask(liveSteps, p);
      if (index < 0) return;
      liveSteps = steps;
      const node = liveNodes[index];
      if (node?._parts) {
        node._action = steps[index].action;
        node._taskId = p.task_id;
        refreshTaskCard(node);
        ensureTaskPolling();
      }
    },
    approval(approval) {
      showApproval(approval, (node) => addStep(node));
    },
    // Restored pending card: before its tool step when one matches, else at the end of the message.
    placeApproval(node, approval) {
      const steps = [...el.querySelectorAll(":scope > details.action, :scope > details.steps-group > details.action")];
      const index = approvalStepIndex(steps.map((step) => ({ name: step.dataset.tool, command: step.dataset.command })), approval);
      if (index >= 0) steps[index].before(node);
      else el.append(node);
    },
    interrupted(snapshot = null, reason = snapshot?.reason) {
      this.settleMemory();
      if (snapshot) {
        if (snapshot.provider) this.turnMetadata(snapshot);
        raw = snapshot.content;
        for (let i = starts.length - 1; i > 0; i--) if (starts[i] > raw.length) starts[i] = raw.length;
        renderBody(true);
        // the thinking segments already shown stay; the snapshot only fills in a view that saw none
        if (snapshot.reasoning && !el.querySelector(":scope > details.thinking, :scope > details.steps-group > details.thinking")) this.thinking(snapshot.reasoning);
        // the step that was running when Stop came is completed in place by its final action (no second card)
        for (const action of snapshot.actions.slice(actionCount)) this.action(action);
      }
      this.settleSteps();
      if (!el.classList.contains("interrupted")) {
        el.classList.add("interrupted");
        const note = document.createElement("div");
        note.className = "interruption";
        note.setAttribute("role", "status");
        note.textContent = reason === "stopped" ? tr("Stopped by you") : reason === "replaced" ? tr("Interrupted by a new message") : tr("Interrupted");
        el.append(note);
      }
    },
    // another agent answers this reply (an @mention): its name and picture replace the chat agent's
    speaker(payload) {
      const author = replyAuthor(payload?.agent_id, payload?.name, state.user?.agents, state.agentId);
      el.dataset.author = author.name;
      setPicture(payload?.avatar ?? author.avatar);
    },
    error(source, target = null) {
      if (workingLine) { workingLine.remove(); workingLine = null; }
      this.settleMemory();
      this.settleSteps();
      // with nothing streamed yet the card replaces the reply bubble; otherwise it follows the partial reply
      const bare = !raw && !el.querySelector(".action, .thinking, .approval-card");
      if (bare) el.classList.add("error-only");
      const remove = () => {
        card.remove();
        if (bare) el.remove();
      };
      const id = target && source?.error_id;
      const card = errorCard(source, () => {
        remove();
        if (id) dismissReplyErrors(target, [id]);
      }, 1, id && source.retryable === true ? () => retryChatError(target, id, remove) : null);
      el.append(card);
    },
  };
  replyViews.set(el, view);
  return view;
}


async function runErrorAction(action) {
  if (IS_PANE && ["create-agent", "choose-model", "open-settings", "open-providers"].includes(action) && !(action === "choose-model" && state.chatId && !state.busy)) {
    SplitView.ownerAction(action === "choose-model" ? "open-settings" : action);   // settings and agents live in the page that owns the layout
    return;
  }
  if (action === "create-agent") {
    await showTab("agents");
    openNewAgent();
  } else if (action === "choose-model") {
    if (state.chatId && !state.busy) openModelPicker("chat-llm");
    else $("settings-open").click();
  } else if (action === "new-chat") {
    await newChat();
  } else if (action === "open-settings") {
    $("settings-open").click();
  } else if (action === "open-providers") {
    openProvidersSection();
  }
}

// A styled, dismissable error block; `onDismiss` removes it (and any wrapper that is left empty).
// The message line under a card's title: hidden when the code has its own hint (it says the same), else the message.
function errorCardDetail(info, message) {
  if (!message || message === info?.title || info?.hint) return "";
  return message;
}

// Open Settings on Providers and briefly highlight the section (from an error card or a split pane).
function openProvidersSection() {
  $("settings-open").click();
  showSettingsSection("providers");
  const section = $("providers-section");
  section.classList.remove("section-flash");
  void section.offsetWidth;  // restart the animation when it is already running
  section.classList.add("section-flash");
  section.addEventListener("animationend", () => section.classList.remove("section-flash"), { once: true });
}

function errorCard(source, onDismiss, count = 1, onRetry = null) {
  const { message, code } = normalizeError(source);
  const info = errorInfo(code);
  const card = document.createElement("div");
  card.className = "error-card";
  card.setAttribute("role", "alert");
  const icon = document.createElement("span");
  icon.className = "error-card-icon";
  icon.innerHTML = ICONS.alert;
  const main = document.createElement("div");
  main.className = "error-card-main";
  main.append(Object.assign(document.createElement("strong"), {
    className: "error-card-title", textContent: (info?.title ?? tr("Something went wrong")) + (count > 1 ? ` x${count}` : ""),
  }));
  if (info?.hint) main.append(Object.assign(document.createElement("p"), { className: "error-card-hint", textContent: info.hint }));
  if (info?.command) main.append(Object.assign(document.createElement("code"), { className: "error-card-command", textContent: info.command }));
  const detail = errorCardDetail(info, message);
  if (detail) {
    main.append(Object.assign(document.createElement("p"), {
      className: info ? "error-card-detail" : "error-card-text", textContent: detail,
    }));
  }
  const actions = document.createElement("div");
  actions.className = "error-card-actions";
  if (onRetry) {
    const retry = Object.assign(document.createElement("button"), { type: "button", className: "primary", textContent: tr("Retry") });
    retry.addEventListener("click", async () => {
      if (retry.disabled) return;
      retry.disabled = true;
      try {
        if ((await onRetry()) === "unavailable") retry.remove();
      } finally {
        retry.disabled = false;
      }
    });
    actions.append(retry);
  }
  if (info?.action) {
    const act = Object.assign(document.createElement("button"), { type: "button", className: onRetry ? "secondary" : "primary", textContent: info.label });
    act.addEventListener("click", () => runErrorAction(info.action));
    actions.append(act);
  }
  const dismiss = Object.assign(document.createElement("button"), { type: "button", className: "link", textContent: tr("Dismiss") });
  dismiss.addEventListener("click", () => (onDismiss ?? (() => card.remove()))());
  actions.append(dismiss);
  main.append(actions);
  card.append(icon, main);
  return card;
}

// Shown instead of the chat when the user has no agents at all.
function renderNoAgents() {
  const container = document.createElement("div");
  container.className = "chat-view";
  mountChatView(container);
  const panel = document.createElement("section");
  panel.className = "empty-state";
  const create = Object.assign(document.createElement("button"), {
    type: "button", className: "primary", textContent: tr("Create an agent"),
  });
  create.addEventListener("click", () => runErrorAction("create-agent"));
  panel.append(
    Object.assign(document.createElement("h2"), { textContent: tr("You have no agents yet") }),
    Object.assign(document.createElement("p"), { textContent: tr("An agent is the assistant you chat with. Create one to start chatting.") }),
    create,
  );
  container.append(panel);
  setComposer(false);
}

function renderAgentsEmpty() {
  const none = Boolean(state.user) && !state.user.agents.length;
  $("agents-empty").textContent = tr(none
    ? "You have no agents yet. Use New agent to create your first one."
    : "Select an agent to edit it, or create a new one.");
}

// The chat follows streamed content only while the user is within the bottom margin (`stuck`). Scrolling up unsticks it
// and nothing moves the view until the user comes back near the bottom or clicks "Jump to latest". `force` (sending,
// opening a chat, rendering its history) always goes to the bottom and sticks.
let stuckToBottom = true;
// visible reply text arrived while the reader was above the bottom: the button takes the accent until they return
let newReplyBelow = false;

function updateJumpLatest() {
  const box = $("messages");
  const view = jumpLatestView(nearBottom(box.scrollHeight, box.scrollTop, box.clientHeight), newReplyBelow);
  newReplyBelow = view.flagged;
  const button = $("jump-latest");
  button.hidden = view.hidden;
  button.classList.toggle("fresh", view.fresh);
}

// a streamed reply text of the open chat reached a reader above the bottom
function noteReplyBelow(request, chunk) {
  if (!isCurrent(request) || stuckToBottom || !isVisibleReplyText(chunk)) return;
  newReplyBelow = true;
  updateJumpLatest();
}

function scrollDown(force = false) {
  const box = $("messages");
  if (force) { stuckToBottom = true; newReplyBelow = false; }
  if (stuckToBottom) box.scrollTop = box.scrollHeight;
  updateJumpLatest();
}

// The reader's place (see pickAnchor): {el, fromEnd, offset}. `fromEnd` (how many chat elements follow it) finds the
// place again when the chat is redrawn and the element itself is gone.
let readingAnchor = null;

function anchorCandidates(box) {
  return [...box.querySelectorAll(":scope > .chat-view > *")];
}

function captureAnchor(box) {
  if (!box || nearBottom(box.scrollHeight, box.scrollTop, box.clientHeight)) return null;
  const items = anchorCandidates(box);
  const viewTop = box.getBoundingClientRect().top;
  const at = pickAnchor(items.map((el) => el.getBoundingClientRect()), viewTop);
  if (at < 0) return null;
  return { el: items[at], fromEnd: items.length - 1 - at, offset: items[at].getBoundingClientRect().top - viewTop };
}

function restoreAnchor(box, anchor) {
  if (!box || !anchor) return;
  let el = anchor.el;
  if (!el.isConnected) {
    const items = anchorCandidates(box);
    el = items[items.length - 1 - anchor.fromEnd];
    if (!el) return;
  }
  const shift = anchorShift(el.getBoundingClientRect().top, box.getBoundingClientRect().top, anchor.offset);
  if (shift !== 0) box.scrollTop += shift;
  readingAnchor = { el, fromEnd: anchor.fromEnd, offset: anchor.offset };
}

// the layout changed (content above or beside the reader, the box or a pane resized): a pinned reader stays at the end,
// any other keeps the anchored element where it was
function keepReadingPlace() {
  const box = $("messages");
  if (stuckToBottom) scrollDown();
  else restoreAnchor(box, readingAnchor);
  updateJumpLatest();
}

// only the user's own scrolling changes `stuckToBottom`: growing content does not fire a scroll event
$("messages").addEventListener("scroll", () => {
  const box = $("messages");
  stuckToBottom = nearBottom(box.scrollHeight, box.scrollTop, box.clientHeight);
  readingAnchor = stuckToBottom ? null : captureAnchor(box);
  updateJumpLatest();
}, { passive: true });
// tool steps, thinking and text streaming in follow the bottom while stuck, otherwise show the button
new MutationObserver(() => scrollDown()).observe($("messages"), { childList: true, subtree: true, characterData: true });
$("jump-latest").addEventListener("click", () => scrollDown(true));
// the box itself shrinks or grows when a tray above the composer (subagents, processes) opens or closes: stay at the end
// Same for every layout change that moves content under the reader: the box resizing (a pane added or removed, the window
// resized) and the chat growing or shrinking above the reader (steps folding, text reflowing). The chat view is replaced
// when another chat opens, so the observer follows it.
if (typeof ResizeObserver !== "undefined") {
  const layoutObserver = new ResizeObserver(keepReadingPlace);
  layoutObserver.observe($("messages"));
  new MutationObserver(() => {
    for (const view of $("messages").querySelectorAll(":scope > .chat-view")) layoutObserver.observe(view);
  }).observe($("messages"), { childList: true });
  for (const view of $("messages").querySelectorAll(":scope > .chat-view")) layoutObserver.observe(view);
}

// Phones: when the on-screen keyboard opens, some browsers shrink only the VISUAL viewport and scroll the page up, which
// pushes the top bar (menu button, agent name) out of sight. Size the app to the visual viewport instead, and keep the
// page scrolled to the top. `interactive-widget=resizes-content` in index.html does the same where it is supported.
function fitToVisualViewport() {
  const viewport = window.visualViewport;
  if (!viewport || !window.matchMedia("(max-width: 800px)").matches) {
    document.documentElement.style.removeProperty("--app-h");
    return;
  }
  if (viewport.scale > 1.01) return; // pinch-zoomed: leave the layout alone
  document.documentElement.style.setProperty("--app-h", `${Math.round(viewport.height)}px`);
  if (viewport.offsetTop > 0) window.scrollTo(0, 0);
}
if (window.visualViewport) {
  window.visualViewport.addEventListener("resize", fitToVisualViewport);
  window.visualViewport.addEventListener("scroll", fitToVisualViewport);
  window.addEventListener("orientationchange", fitToVisualViewport);
  fitToVisualViewport();
}

const MAX_FILE_BYTES = 10 * 1024 * 1024;
const MAX_TOTAL_FILE_BYTES = 25 * 1024 * 1024;

// ---- data files: stored on the server and handed to the agent as a path; the model never reads them
const MAX_DATA_FILE_BYTES = 100 * 1024 * 1024;  // the server's `uploads.max_data_file_mib` has the last word
const DATA_EXTENSIONS = ["csv", "tsv", "json", "jsonl", "ndjson", "xlsx", "parquet", "txt", "zip", "yaml", "yml", "xml", "log"];
function isDataFile(file) {
  const extension = /\.([^.]+)$/.exec(file.name || "")?.[1]?.toLowerCase();
  return DATA_EXTENSIONS.includes(extension);
}
// ---- end data files

function isPdf(file) {
  return file.type === "application/pdf" || /\.pdf$/i.test(file.name);
}

function attachmentModality(file) {
  if (isDataFile(file)) return "data";  // by extension: the MIME type of a CSV is unreliable
  if (file.type.startsWith("image/")) return "image";
  if (file.type.startsWith("video/")) return "video";
  if (file.type.startsWith("audio/")) return "audio";
  if (isPdf(file)) return "document";
  return null;
}

// ---- audio formats: the name the speech-to-text endpoint expects for a recorded or attached file's MIME type
const AUDIO_FORMATS = {
  "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/m4a": "m4a", "audio/aac": "aac", "audio/mpeg": "mp3",
  "audio/mp3": "mp3", "audio/x-wav": "wav", "audio/wave": "wav", "audio/wav": "wav",
};
function audioFormat(mimeType) {
  return AUDIO_FORMATS[mimeType.split(";")[0].trim().toLowerCase()] ?? null;
}
// The recorder's own MIME type (Safari: audio/mp4, Chrome and Firefox: webm or ogg) decides the file extension.
const RECORDING_TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
function recordingType(isSupported) {
  return RECORDING_TYPES.find((type) => isSupported(type)) ?? "";
}
function recordingExtension(type) {
  const base = type.split(";")[0].trim().toLowerCase();
  return audioFormat(base) ?? (base.includes("ogg") ? "ogg" : "webm");
}
// A recording is named after its length: voice-42s.webm (at least one second).
function voiceFileName(extension, milliseconds) {
  return `voice-${Math.max(1, Math.round(milliseconds / 1000))}s.${extension}`;
}
// On a touch screen, holding the button this long makes it push-to-talk: letting go stops the recording.
const VOICE_HOLD_MS = 500;
function isVoiceHold(milliseconds) {
  return milliseconds >= VOICE_HOLD_MS;
}
// ---- end audio formats

// ---- early transcription: a recording is transcribed as soon as it stops (setting `early_voice_transcription`)
// What a pending recording adds to the message it is sent with: the id of its early transcription and the heard text as
// the person left it. Without an id (off, still uploading, refused) nothing is added and the server transcribes on send,
// as it always did; an id whose result failed, expired or is unknown falls back the same way on the server.
function earlyTranscriptionFields(early) {
  if (!early?.id || early.status === "failed") return {};
  const text = early.status === "done" ? String(early.text ?? "").trim() : "";
  return text ? { transcript_id: early.id, transcript: text } : { transcript_id: early.id };
}
// The attachment as the server receives it: no browser-only fields.
function wireAttachment({ size, file, early, ...attachment }) {
  return { ...attachment, ...earlyTranscriptionFields(early) };
}
// Polling the status: quick at first, then once every few seconds; it gives up after about three minutes.
const EARLY_POLL_LIMIT = 80;
function earlyPollDelay(attempt) {
  return attempt < 10 ? 700 : attempt < 30 ? 1500 : 3000;
}
// ---- end early transcription

function readAttachment(file) {
  if (attachmentModality(file) === "data") return Promise.resolve({
    modality: "data", name: file.name, mime_type: file.type || "application/octet-stream",
    format: file.name.split(".").pop().toLowerCase().slice(0, 16), file, size: file.size,
  });
  const pdf = isPdf(file);
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve({
      modality: attachmentModality(file),
      name: file.name,
      mime_type: pdf ? "application/pdf" : file.type,
      format: pdf ? "pdf" : audioFormat(file.type) ?? file.type.split("/")[1].split(";")[0],
      data_url: reader.result,
      size: file.size,
    });
    reader.onerror = () => reject(new Error(`Could not read ${file.name}`));
    reader.readAsDataURL(file);
  });
}

function renderPendingAttachments() {
  let box = $("pending-attachments");
  if (!box) {
    box = document.createElement("div");
    box.id = "pending-attachments";
    $("composer").insertBefore(box, $("input"));
  }
  const cardsInOrder = state.attachments.length ? globalThis.AttachmentCards.displayOrder(state.attachments) : [];
  box.replaceChildren(...cardsInOrder.map((index) => {
    const attachment = state.attachments[index];
    const item = document.createElement("span");
    item.className = "pending-attachment";
    item.textContent = attachment.name;
    if (attachment.modality === "data") fillDataFileCard(item, attachment.name);
    else if (attachment.modality === "image") {
      // a rounded thumbnail; the larger picture shows on hover or focus, and a click opens the viewer
      item.classList.add("pending-image");
      const thumb = document.createElement("img");
      thumb.src = attachment.data_url; thumb.alt = attachment.name;
      const open = document.createElement("button");
      open.type = "button"; open.className = "pending-open";
      open.title = attachment.name; open.setAttribute("aria-label", tr("Open {name}", { name: attachment.name }));
      open.append(thumb);
      open.addEventListener("click", () => openViewer({ kind: "image", src: attachment.data_url, name: attachment.name }));
      globalThis.AttachmentCards.attachPreview(open, attachment.data_url, attachment.name);
      item.replaceChildren(open);
    } else if (attachment.modality === "audio") {
      // listen before sending: recordings pile up here and all look alike
      item.classList.add("with-player");
      item.replaceChildren(audioPlayerFor(attachment, attachment.data_url).element);
      if (attachment.early) item.append(earlyTranscriptionView(attachment));
    } else if (!CARDLESS_MODALITIES.includes(attachment.modality)) fillFileCard(item, attachment.name, globalThis.FilePanel.formatSize(attachment.size), attachment.mime_type);
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "pending-remove";
    const cross = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    cross.setAttribute("class", "icon"); cross.setAttribute("viewBox", "0 0 24 24"); cross.setAttribute("aria-hidden", "true");
    cross.innerHTML = '<path d="M6 6l12 12M18 6 6 18"/>';
    remove.append(cross);
    remove.title = tr("Remove {name}", { name: attachment.name });
    remove.setAttribute("aria-label", remove.title);
    remove.addEventListener("click", () => {
      cancelEarlyTranscription(attachment);
      state.attachments.splice(index, 1);
      renderPendingAttachments();
      updateSendButton();
    });
    item.append(remove);
    return item;
  }));
  globalThis.AttachmentCards?.stopDetachedAudio();  // a recording removed from the row stops sounding
}

// What the early transcription of a pending recording heard: "Transcribing…", then the text in a box the person can
// correct before sending (it is sent as what was heard), or a note that it will be transcribed on send.
function earlyTranscriptionView(attachment) {
  const early = attachment.early;
  if (early.status === "done") {
    const box = document.createElement("textarea");
    box.className = "early-transcript";
    box.rows = 2;
    box.value = early.text;
    box.title = tr("Heard text (edit before sending)");
    box.setAttribute("aria-label", box.title);
    box.addEventListener("input", () => { early.text = box.value; });
    return box;
  }
  const note = document.createElement("span");
  note.className = "early-transcript-status model-note";
  note.textContent = early.status === "failed" ? tr("Could not transcribe yet: it will be transcribed when you send.") : tr("Transcribing…");
  return note;
}

// Upload a finished recording for speech-to-text now and follow it until it is heard. Best effort: any failure only
// marks it failed, and the message transcribes it on send as usual.
async function startEarlyTranscription(attachment, file, agentId) {
  const early = attachment.early = { status: "pending", id: null, text: "", controller: new AbortController(), agentId };
  const settle = (status, text = "") => {
    if (early.cancelled) return;
    early.status = status;
    early.text = text;
    if (state.attachments.includes(attachment)) renderPendingAttachments();
  };
  try {
    const url = `/api/agents/${agentId}/voice/transcriptions?format=${encodeURIComponent(attachment.format)}`;
    const started = await api(url, {
      method: "POST", body: file, signal: early.controller.signal,
      headers: { "Content-Type": "application/octet-stream", "Accept-Language": state.preferences?.language ?? "en" },
    });
    if (early.cancelled) { discardEarlyTranscription(agentId, started.id); return; }
    early.id = started.id;
    for (let attempt = 0; attempt < EARLY_POLL_LIMIT; attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, earlyPollDelay(attempt)));
      if (early.cancelled || early.sent) return;
      const status = await api(`/api/agents/${agentId}/voice/transcriptions/${encodeURIComponent(early.id)}`, { signal: early.controller.signal });
      if (status.status !== "pending") { settle(status.status, status.text || ""); return; }
    }
    settle("pending");  // still running: the message waits for it on send
  } catch (err) {
    settle("failed");
  }
}

function discardEarlyTranscription(agentId, id) {
  if (id) fetch(`/api/agents/${agentId}/voice/transcriptions/${encodeURIComponent(id)}`, { method: "DELETE" }).catch(() => {});
}

// The recording was removed before sending: stop the upload or the polling and forget the result on the server.
function cancelEarlyTranscription(attachment) {
  const early = attachment.early;
  if (!early || early.sent) return;
  early.cancelled = true;
  early.controller.abort();
  discardEarlyTranscription(early.agentId, early.id);
}

// The message is on its way: polling stops and the server picks the result up (or transcribes again).
function markEarlyTranscriptionsSent(attachments) {
  for (const attachment of attachments) if (attachment.early) { attachment.early.sent = true; attachment.early.controller.abort(); }
}

$("attach").addEventListener("click", () => $("file-input").click());

// ---- voice messages: record in the browser, attach as audio; the server transcribes it like any audio file

// Browsers expose the microphone only on HTTPS or localhost.
function voiceSupported() {
  return Boolean(navigator.mediaDevices?.getUserMedia) && typeof MediaRecorder !== "undefined";
}

// Live input level while recording: bars that follow the voice, so a muted or wrong microphone shows before sending.
const METER_BARS = 5;
const METER_SILENT_MS = 2500;  // this long without any sound marks the meter as silent
function voiceMeterStart(stream) {
  const Context = window.AudioContext || window.webkitAudioContext;
  const box = $("mic-level");
  if (!Context || !box) return;
  try {
    const context = new Context();
    const analyser = context.createAnalyser();
    analyser.fftSize = 512;
    context.createMediaStreamSource(stream).connect(analyser);
    const samples = new Uint8Array(analyser.fftSize);
    const bars = [...box.children];
    const meter = { context, frame: 0, heardAt: Date.now() };
    const draw = () => {
      analyser.getByteTimeDomainData(samples);
      let peak = 0;
      for (const sample of samples) peak = Math.max(peak, Math.abs(sample - 128) / 128);
      const level = Math.min(1, Math.sqrt(peak) * 1.6);  // speech peaks well below full scale: a square root lifts the quiet end
      if (level > 0.04) meter.heardAt = Date.now();
      const silent = Date.now() - meter.heardAt > METER_SILENT_MS;
      $("mic").classList.toggle("silent", silent);
      $("mic").title = silent ? tr("No sound detected: check the microphone") : $("mic").title;
      bars.forEach((bar, i) => {
        const threshold = (i + 1) / bars.length;
        bar.style.height = `${25 + 75 * Math.min(1, Math.max(0, (level - (threshold - 1 / bars.length)) * bars.length))}%`;
      });
      meter.frame = requestAnimationFrame(draw);
    };
    box.hidden = false;
    voice.meter = meter;
    draw();
  } catch (err) {
    voice.meter = null;  // the meter is a nicety: recording works without it
  }
}

function voiceMeterStop() {
  const meter = voice.meter;
  voice.meter = null;
  if (meter) {
    cancelAnimationFrame(meter.frame);
    meter.context.close().catch(() => {});
  }
  const box = $("mic-level");
  if (box) {
    box.hidden = true;
    for (const bar of box.children) bar.style.height = "";
  }
  $("mic").classList.remove("silent");
}

function voiceStopTracks() {
  voiceMeterStop();
  voice.stream?.getTracks().forEach((track) => track.stop());
  clearInterval(voice.timer);
  voice.recorder = voice.stream = voice.timer = null;
  $("mic").classList.remove("recording");
  $("mic-time").hidden = true;
  $("mic-time").textContent = "";
  $("mic").title = tr("Record a voice message");
  $("mic").setAttribute("aria-label", tr("Record a voice message"));
}

function voiceTick() {
  const seconds = Math.floor((Date.now() - voice.startedAt) / 1000);
  const time = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  $("mic-time").textContent = time;
  if (!$("mic").classList.contains("silent")) $("mic").title = tr("Stop recording ({time})", { time });
}

// Opening the microphone and the first sound reaching the recorder are two different waits, and on a phone both can
// take a while: the button only turns red once recorded audio has actually arrived, so "red" means "speak now".
const VOICE_READY_TIMEOUT_MS = 2000;
// A phone hands over the stream before the hardware captures: the first moments are digital silence (every sample
// exactly zero). A live microphone always carries some noise, so the first non-flat sample means it is really listening.
function voiceSignal(stream, timeoutMs) {
  const Context = window.AudioContext || window.webkitAudioContext;
  if (!Context) return new Promise((resolve) => setTimeout(resolve, 400));
  return new Promise((resolve) => {
    let context;
    let done = false;
    const finish = () => { if (done) return; done = true; context?.close().catch(() => {}); resolve(); };
    try {
      context = new Context();
      const analyser = context.createAnalyser();
      analyser.fftSize = 256;
      context.createMediaStreamSource(stream).connect(analyser);
      const samples = new Uint8Array(analyser.fftSize);
      const look = () => {
        if (done) return;
        analyser.getByteTimeDomainData(samples);
        if (samples.some((sample) => sample !== 128)) finish(); else requestAnimationFrame(look);
      };
      look();
    } catch (err) {
      finish();
    }
    setTimeout(finish, timeoutMs);
  });
}
// Cancelling while the microphone opens takes effect at once: the button goes back to normal without waiting for
// the system, and the attempt's own late answer (a stream that arrives afterwards) is closed and ignored.
function voiceCancelStart() {
  voice.attempt += 1;
  voice.starting = false;
  voice.stopWhenReady = false;
  $("mic").classList.remove("starting");
  if (voice.recorder) { voice.discard = true; voice.recorder.stop(); }  // already recording, only waiting for sound
}
async function voiceStart() {
  globalThis.AttachmentCards?.stopAllAudio();  // what is playing would be picked up by the microphone
  const attempt = ++voice.attempt;
  const cancelled = () => attempt !== voice.attempt;
  voice.starting = true;
  voice.stopWhenReady = false;
  $("mic").classList.add("starting");  // feedback at once, but neutral: not recording yet
  const clearStarting = () => { if (cancelled()) return; voice.starting = false; $("mic").classList.remove("starting"); };
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (err) {
    if (cancelled()) return;  // cancelled already: a late refusal is not news
    clearStarting();
    throw err;
  }
  if (cancelled()) {  // cancelled while the microphone was opening: close what just arrived
    stream.getTracks().forEach((track) => track.stop());
    return;
  }
  voice.stream = stream;
  voice.chunks = [];
  voice.discard = false;
  const wanted = recordingType((type) => MediaRecorder.isTypeSupported(type));
  voice.recorder = wanted ? new MediaRecorder(voice.stream, { mimeType: wanted }) : new MediaRecorder(voice.stream);
  voice.recorder.addEventListener("dataavailable", (event) => { if (event.data.size) voice.chunks.push(event.data); });
  voice.recorder.addEventListener("stop", async () => {
    // the recorder's own type, else the type of what it produced: never assume webm (Safari records mp4)
    const chunks = voice.chunks;
    const type = voice.recorder?.mimeType || chunks[0]?.type || "audio/webm";
    const discard = voice.discard;
    const duration = Date.now() - voice.startedAt;
    voiceStopTracks();
    if (discard || !chunks.length) return;
    try {
      const file = new File(chunks, voiceFileName(recordingExtension(type), duration), { type });
      if (file.size > MAX_FILE_BYTES) throw new Error(tr("{name}: maximum size is 10 MB", { name: file.name }));
      const total = state.attachments.filter((item) => item.modality !== "data").reduce((sum, item) => sum + item.size, 0) + file.size;
      if (total > MAX_TOTAL_FILE_BYTES) throw new Error(tr("Attachments exceed the 25 MB total limit"));
      const attachment = await readAttachment(file);
      attachment.duration_seconds = Math.round(duration / 10) / 100;  // measured here: the header of the file has no length
      state.attachments.push(attachment);
      if (state.preferences?.early_voice_transcription === true && state.agentId) void startEarlyTranscription(attachment, file, state.agentId);
      renderPendingAttachments();
      updateSendButton();
    } catch (err) {
      addMessage("assistant").error(err);
    }
  });
  let firstChunk;
  const ready = new Promise((resolve) => { firstChunk = resolve; });
  voice.recorder.addEventListener("dataavailable", firstChunk, { once: true });
  voice.recorder.start(100);  // a chunk every 100 ms: the first one proves audio is flowing
  voice.startedAt = Date.now();
  await Promise.race([Promise.all([ready, voiceSignal(voice.stream, VOICE_READY_TIMEOUT_MS)]), new Promise((resolve) => setTimeout(resolve, VOICE_READY_TIMEOUT_MS))]);
  if (cancelled()) return;  // voiceCancelStart already stopped and discarded it
  clearStarting();
  if (voice.stopWhenReady) {  // let go of a held press before it was ready: keep what was said
    voice.stopWhenReady = false;
    voice.recorder.stop();
    return;
  }
  voice.startedAt = Date.now();
  navigator.vibrate?.(30);  // audio is flowing: a short buzz says so on a phone, where nobody watches the button
  voiceMeterStart(voice.stream);
  $("mic").classList.add("recording");
  $("mic-time").hidden = false;
  $("mic").setAttribute("aria-label", tr("Stop recording"));
  voiceTick();
  voice.timer = setInterval(voiceTick, 1000);
}

async function voiceToggle() {
  if (voice.starting) { voiceCancelStart(); return; }
  if (voice.recorder) { voice.recorder.stop(); return; }
  try {
    await voiceStart();
  } catch (err) {
    voiceStopTracks();
    addMessage("assistant").error(err?.name === "NotAllowedError" ? new Error(tr("Microphone access was denied")) : err);
  }
}

// Touch and mouse: the recording starts on press. A short tap keeps recording until the next tap; holding the button for
// VOICE_HOLD_MS makes it push-to-talk, and letting go stops it (sliding off the button or a system cancel discards it).
// The keyboard keeps press to start, press to stop.
let micTouch = null;
$("mic").addEventListener("pointerdown", (event) => {
  if ((event.pointerType !== "touch" && event.pointerType !== "mouse") || event.button > 0 || $("mic").disabled) return;
  event.preventDefault();
  if (voice.recorder || voice.starting) { voiceToggle(); return; }  // a tap while recording stops it
  micTouch = { id: event.pointerId, at: Date.now() };
  $("mic").setPointerCapture?.(event.pointerId);
  voiceToggle();
});
function micTouchEnd(event, cancelled) {
  if (!micTouch || event.pointerId !== micTouch.id) return;
  const held = isVoiceHold(Date.now() - micTouch.at);
  micTouch = null;
  if (cancelled) voice.discard = true;
  if (cancelled || held) {
    if (voice.starting) { if (cancelled) voiceCancelStart(); else voice.stopWhenReady = true; }
    else if (voice.recorder) voice.recorder.stop();
  }
}
$("mic").addEventListener("pointerup", (event) => micTouchEnd(event, false));
$("mic").addEventListener("pointercancel", (event) => micTouchEnd(event, true));
$("mic").addEventListener("contextmenu", (event) => event.preventDefault());
$("mic").addEventListener("click", (event) => {
  if (event.detail !== 0) return;  // a touch or mouse press already acted on pointerdown; its click would undo it
  voiceToggle();  // keyboard (Enter or Space on the focused button)
});
// Adds files to the message being written (the clip button, pasting and dropping share this): same type and size checks.
async function addFiles(files) {
  try {
    state.attachments.push(...await readValidFiles(files, state.attachments));
    renderPendingAttachments();
    updateSendButton();
  } catch (err) {
    addMessage("assistant").error(err);
  }
}

// Checks type and size of the files against the ones already waiting, and reads them. Throws with a readable message.
async function readValidFiles(files, waiting) {
  const valid = files.map((file) => {
    const kind = attachmentModality(file);
    if (!kind) throw new Error(tr("{name}: only image, video, audio, PDF and data files are supported", { name: file.name }));
    if (kind === "data" ? file.size > MAX_DATA_FILE_BYTES : file.size > MAX_FILE_BYTES) {
      throw new Error(kind === "data" ? tr("{name}: maximum size of a data file is 100 MB", { name: file.name })
        : tr("{name}: maximum size is 10 MB", { name: file.name }));
    }
    return file;
  });
  // data files travel apart from the message, so they do not count towards the message's total
  const total = waiting.filter((item) => item.modality !== "data").reduce((sum, item) => sum + item.size, 0)
    + valid.filter((file) => attachmentModality(file) !== "data").reduce((sum, file) => sum + file.size, 0);
  if (total > MAX_TOTAL_FILE_BYTES) throw new Error(tr("Attachments exceed the 25 MB total limit"));
  return Promise.all(valid.map(readAttachment));
}

$("file-input").addEventListener("change", async (event) => {
  const files = [...event.target.files];
  event.target.value = "";
  await addFiles(files);
});

// Ctrl+V of a screenshot or a copied file attaches it. Text always pastes as text: a copy from a spreadsheet
// carries both its text and a picture of it, and the text is what the person wants.
// "2026-01-31-12-00-00": the name stamp of everything pasted
function pasteStamp() {
  return new Date().toISOString().slice(0, 19).replace(/[T:]/g, "-");
}

function pastedFiles(clipboard) {
  if (!clipboard || clipboard.getData("text/plain")) return [];
  const stamp = pasteStamp();
  return [...clipboard.items]
    .filter((item) => item.kind === "file")
    .map((item) => item.getAsFile())
    .filter(Boolean)
    // browsers call every pasted screenshot "image.png": give each its own name
    .map((file, index) => /^image\.\w+$/i.test(file.name)
      ? new File([file], `pasted-${stamp}${index ? `-${index + 1}` : ""}.${file.name.split(".").pop()}`, { type: file.type })
      : file);
}

// A long pasted text becomes a text file attachment (it travels as a path, not in the model's context). The limits are
// user preferences (characters and lines, 0 = that limit is off); passing either one converts the paste.
function pasteLimits(preferences, defaults) {
  const pick = (key) => {
    const value = preferences?.[key] ?? defaults?.[key]?.default;
    return Number.isInteger(value) && value > 0 ? value : 0;
  };
  return { chars: pick("paste_as_file_chars"), lines: pick("paste_as_file_lines") };
}

function isLongPaste(text, limits) {
  if (!text) return false;
  if (limits.chars && text.length > limits.chars) return true;
  // a final line break does not start another line
  return Boolean(limits.lines) && text.replace(/(\r\n|\r|\n)$/, "").split(/\r\n|\r|\n/).length > limits.lines;
}

function pastedTextFile(clipboard, limits) {
  const text = clipboard?.getData("text/plain") ?? "";
  if (!isLongPaste(text, limits)) return null;
  return new File([text], `pasted-${pasteStamp()}.txt`, { type: "text/plain" });
}

// Ctrl+Shift+V (Cmd+Shift+V) is the browser's "paste as plain text": the paste event does not say so, but its
// key press comes just before it, so that is remembered for a moment and the text is then pasted as it is.
const PLAIN_PASTE_WINDOW_MS = 1000;
let plainPasteAt = 0;
$("input").addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.shiftKey && event.key?.toLowerCase() === "v") plainPasteAt = Date.now();
});

$("input").addEventListener("paste", (event) => {
  const files = pastedFiles(event.clipboardData);
  if (files.length) {
    event.preventDefault();
    if ($("attach").disabled) return;  // no chat open, or the chat is switching models
    addFiles(files);
    return;
  }
  const plain = Date.now() - plainPasteAt < PLAIN_PASTE_WINDOW_MS;
  plainPasteAt = 0;
  if (plain || $("attach").disabled) return;  // the person asked for plain text, or nothing can be attached: normal paste
  const file = pastedTextFile(event.clipboardData, pasteLimits(state.preferences, state.preferences?.defaults));
  if (!file) return;
  event.preventDefault();
  addFiles([file]);
});

// Dragging files onto the chat attaches them, like the clip button and pasting. The chat area shows a frame
// while files are over it; text or links dragged around the page are left to the browser.
{
  const zone = $("chat-view");
  let depth = 0;  // dragenter/dragleave fire for every child: count them so the frame does not flicker
  const carriesFiles = (event) => [...(event.dataTransfer?.types ?? [])].includes("Files");
  const clear = () => { depth = 0; zone.classList.remove("drop-target"); };
  zone.addEventListener("dragenter", (event) => {
    if (!carriesFiles(event)) return;
    event.preventDefault();
    depth += 1;
    if (!$("attach").disabled) zone.classList.add("drop-target");
  });
  zone.addEventListener("dragover", (event) => {
    if (!carriesFiles(event)) return;
    event.preventDefault();  // without it the browser opens the file instead of dropping it here
    event.dataTransfer.dropEffect = $("attach").disabled ? "none" : "copy";
  });
  zone.addEventListener("dragleave", (event) => {
    if (!carriesFiles(event)) return;
    depth = Math.max(0, depth - 1);
    if (!depth) zone.classList.remove("drop-target");
  });
  zone.addEventListener("drop", (event) => {
    if (!carriesFiles(event)) return;
    event.preventDefault();
    clear();
    if ($("attach").disabled) return;  // no chat open, or the chat is switching models
    const files = [...event.dataTransfer.files];
    if (files.length) addFiles(files);
    $("input").focus();
  });
  window.addEventListener("dragend", clear);
}

// ---- persisted message queue

// Normalizes the answers of POST/GET/DELETE /queue: the items to draw, or `follow` when the server already sent it.
function queueSnapshot(response) {
  if (response?.status === "sent") return { items: null, follow: true };
  return { items: (response?.status === "queued" ? response.queue : response?.items) ?? [], follow: false };
}

// What the server sends on "send now": the texts joined by a blank line and all attachments, in queue order.
function mergedQueueTurn(items) {
  return {
    text: items.map((item) => item.text).filter(Boolean).join("\n\n"),
    attachments: items.flatMap((item) => item.attachments ?? []),
  };
}

function isQueueChange(data) {
  try { return JSON.parse(data)?.kind === "queue"; } catch { return false; }
}

function queueUrl(agentId, chatId) {
  return `/api/agents/${encodeURIComponent(agentId)}/chats/${encodeURIComponent(chatId)}/queue`;
}

function messageQueueForOpenChat() {
  if (!state.user || !state.chatId) {
    state.messageQueue = null;
    return null;
  }
  if (!state.messageQueue || !isCurrent(state.messageQueue)) {
    const left = state.messageQueue;
    if (left?.editing) { clearInterval(left.editing.timer); left.editing = null; void holdQueue(left, false); }  // moved to another chat mid-edit
    state.messageQueue = {
      userId: state.user.id, session: state.session, agentId: state.agentId, chatId: state.chatId,
      items: null, revision: 0, acting: false,
    };
  }
  return state.messageQueue;
}

// Items sent with "send now" stay on the server until the turn is committed: hide them here at once so they do not
// linger next to the message that now shows as a normal turn.
function hideSentQueueItems(items) {
  const queue = state.messageQueue;
  if (!queue) return;
  queue.sentIds = new Set(items.map((item) => item.id));
  queue.items = (queue.items ?? []).filter((item) => !queue.sentIds.has(item.id));
  renderMessageQueue();
}

function unhideSentQueueItems() {
  const queue = state.messageQueue;
  if (!queue) return;
  queue.sentIds = null;
  void refreshMessageQueue(queue);
}

function queueIsOpen(queue) {
  return state.messageQueue === queue && isCurrent(queue);
}

// Drawn from server state only; the signature skips redraws of an unchanged queue (keeps focus and the text selection).
function renderMessageQueue() {
  const box = $("message-queue");
  if (!box) return;
  const queue = state.messageQueue;
  const items = queue && queueIsOpen(queue) ? queue.items ?? [] : [];
  const editing = queue && queueIsOpen(queue) ? queue.editing?.id ?? null : null;
  const signature = JSON.stringify([state.preferences?.language, queue?.acting, editing, items]);
  if (box.dataset.snapshot === signature) return;
  box.dataset.snapshot = signature;
  const focused = document.activeElement && box.contains(document.activeElement) ? document.activeElement.dataset : null;
  const sendLabel = queueLabel("Send the queue now");
  const discardLabel = queueLabel("Discard queued message");
  const buttons = new Map();
  box.replaceChildren(...items.map((item) => {
    const isEditing = item.id === editing;
    const body = element("div", { className: "queue-body" });
    body.append(element("span", { className: "queue-label", textContent: queueLabel(isEditing ? "Editing" : "Queued") }));
    if (isEditing) {
      const field = element("textarea", { className: "queue-edit", value: queue.editing.value, rows: 2 });
      field.setAttribute("aria-label", queueLabel("Edit queued message"));
      field.dataset.item = item.id;
      field.dataset.action = "field";
      field.addEventListener("input", () => { queue.editing.value = field.value; });
      field.addEventListener("keydown", (event) => {
        if (event.key === "Escape") { event.preventDefault(); void finishQueueEdit(queue, false); }
        else if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); void finishQueueEdit(queue, true); }
      });
      body.append(field);
      buttons.set(item.id, { field });
    } else if (item.text) {
      const text = element("span", { className: "queue-text", textContent: item.text, title: queueLabel("Edit queued message") });
      text.addEventListener("click", () => startQueueEdit(queue, item));
      body.append(text);
    }
    if (item.attachments?.length) body.append(element("span", { className: "queue-attachments" },
      ...item.attachments.map(({ name }) => element("span", { className: "attachment-name", textContent: name }))));
    // what speech-to-text heard in a queued recording, as soon as it is known (the server keeps it on the item)
    for (const heard of (item.attachments ?? []).map((a) => a.transcript).filter(Boolean)) {
      body.append(element("span", { className: "queue-text queue-heard", textContent: heard }));
    }
    const steer = element("button", { type: "button", className: "queue-steer", title: sendLabel });
    steer.innerHTML = ICONS.send;   // the same arrow as the send button
    steer.setAttribute("aria-label", sendLabel);
    const discard = element("button", { type: "button", textContent: "×", title: discardLabel });
    discard.setAttribute("aria-label", discardLabel);
    for (const [action, button] of Object.entries({ steer, discard })) {
      button.disabled = queue.acting;
      button.dataset.item = item.id;
      button.dataset.action = action;
      button.addEventListener("click", () => actOnMessageQueue(queue, action === "discard" ? item.id : null));
    }
    buttons.set(item.id, { ...buttons.get(item.id), steer, discard });
    const actions = [discard, steer];
    if (isEditing) {
      const save = element("button", { type: "button", className: "queue-save", textContent: "✓", title: queueLabel("Save changes") });
      save.setAttribute("aria-label", queueLabel("Save changes"));
      save.addEventListener("click", () => finishQueueEdit(queue, true));
      actions.unshift(save);
    }
    return element("div", { className: "msg user queued-message" }, body, element("div", { className: "queue-actions" }, ...actions));
  }));
  if (editing && !focused) buttons.get(editing)?.field?.focus({ preventScroll: true });
  else if (focused && !queue?.acting) {
    const button = buttons.get(focused.item)?.[focused.action] ?? buttons.values().next().value?.steer;
    if (button) button.focus({ preventScroll: true });
    else focusComposer();
  }
}

// While a queued message is edited the server keeps the queue back, even when the reply has ended. The hold lapses
// on its own if the page stops renewing it, so a closed tab cannot block the queue.
const QUEUE_HOLD_RENEW_MS = 30000;

function startQueueEdit(queue, item) {
  if (!queueIsOpen(queue) || queue.acting || queue.editing) return;
  queue.editing = { id: item.id, value: item.text, timer: setInterval(() => holdQueue(queue, true), QUEUE_HOLD_RENEW_MS) };
  void holdQueue(queue, true);
  renderMessageQueue();
}

function holdQueue(queue, hold) {
  return api(`${queueUrl(queue.agentId, queue.chatId)}/hold`, { method: "POST", body: JSON.stringify({ hold }) }).catch(() => {});
}

// Ends the edit: `save` writes the new text first. An empty text keeps the old one (discard is the × button).
async function finishQueueEdit(queue, save) {
  const editing = queue.editing;
  if (!editing) return;
  clearInterval(editing.timer);
  queue.editing = null;
  try {
    const text = editing.value.trim();
    const original = (queue.items ?? []).find((item) => item.id === editing.id);
    if (save && text && original && text !== original.text) {
      const revision = ++queue.revision;
      const response = await queueAcceptance(queue, () => api(`${queueUrl(queue.agentId, queue.chatId)}/${encodeURIComponent(editing.id)}`, {
        method: "PUT", body: JSON.stringify({ content: text }),
      }));
      if (queueIsOpen(queue) && revision === queue.revision) queue.items = queueSnapshot(response).items;
    }
  } catch (err) {
    if (queueIsOpen(queue)) addMessage("assistant", state.view).error(err);
  } finally {
    await holdQueue(queue, false);
    if (queueIsOpen(queue)) { renderMessageQueue(); void refreshMessageQueue(queue); }
  }
}

async function refreshMessageQueue(queue = messageQueueForOpenChat()) {
  if (!queue || !queueIsOpen(queue) || chatPruned(queue.agentId, queue.chatId)) return;
  const revision = ++queue.revision;
  try {
    const response = await api(queueUrl(queue.agentId, queue.chatId));
    if (!queueIsOpen(queue) || revision !== queue.revision) return;
    queue.items = queueSnapshot(response).items.filter((item) => !queue.sentIds?.has(item.id));
    renderMessageQueue();
  } catch { /* transient read failure: keep the previous snapshot and retry on the next sync */ }
}

// Like /messages, serialize acceptance (not generation), including across direct sends and queue mutations.
function queueAcceptance(request, send) {
  const response = state.sendQueue.then(() => {
    if (!sameSession(request)) throw new DOMException("Session changed", "AbortError");
    return send();
  });
  state.sendQueue = response.then(() => undefined, () => undefined);
  return response;
}

// A failed send is put back in front of whatever was typed meanwhile.
function mergeQueueDraft(first, second) {
  return {
    text: [first?.text, second.text].filter(Boolean).join("\n\n"),
    attachments: [...(first?.attachments ?? []), ...second.attachments],
  };
}

function restoreQueueDraft() {
  const key = chatKey(state.agentId, state.chatId);
  const failed = state.failedQueueDrafts.get(key);
  if (!failed) return;
  const input = $("input");
  const draft = mergeQueueDraft(failed, { text: input.value, attachments: state.attachments });
  state.failedQueueDrafts.delete(key);
  input.value = draft.text;
  state.attachments = draft.attachments;
  renderPendingAttachments();
  updateSendButton();
}

async function enqueueMessage(content, attachments, draft) {
  const queue = messageQueueForOpenChat();
  const { agentId, chatId } = queue;
  const view = state.view;
  let response;
  try {
    const files = await uploadDataFiles(attachments, agentId, chatId);
    response = await queueAcceptance(queue, () => api(queueUrl(agentId, chatId), {
      method: "POST",
      body: JSON.stringify({ content, attachments: files.map(wireAttachment) }),
    }));
  } catch (err) {
    if (!sameSession(queue)) return;
    const key = chatKey(agentId, chatId);
    state.failedQueueDrafts.set(key, mergeQueueDraft(state.failedQueueDrafts.get(key), { text: draft, attachments }));
    if (isCurrent(queue)) {
      restoreQueueDraft();
      addMessage("assistant", state.view).error(err);
    } else addMessage("assistant", view).error(err);
    return;
  }
  if (!isCurrent(queue)) return;
  // {"status":"sent"}: the reply had just ended and the server sent the message itself, so follow that reply.
  if (queueSnapshot(response).follow && !isGenerating(agentId, chatId)) void followReply(agentId, chatId);
  // Re-read after acceptance: another tab or the reply worker may already have changed the queue.
  await refreshMessageQueue();
}

async function actOnMessageQueue(queue, itemId) {
  if (!queueIsOpen(queue) || queue.acting) return;
  if (queue.editing) { clearInterval(queue.editing.timer); queue.editing = null; }
  queue.acting = true;
  renderMessageQueue();
  try {
    if (itemId === null) await followReply(queue.agentId, queue.chatId, 0, { sendNow: queue.items ?? [] });
    else {
      const revision = ++queue.revision;
      const response = await queueAcceptance(queue, () => api(`${queueUrl(queue.agentId, queue.chatId)}/${encodeURIComponent(itemId)}`, { method: "DELETE" }));
      if (queueIsOpen(queue) && revision === queue.revision) queue.items = queueSnapshot(response).items;
    }
  } catch (err) {
    if (queueIsOpen(queue)) addMessage("assistant", state.view).error(err);
  } finally {
    queue.acting = false;
    if (queueIsOpen(queue)) {
      renderMessageQueue();
      void refreshMessageQueue(queue);
    }
  }
}

$("composer").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!state.user || !state.chatId || state.modelBusy) return;
  const draft = $("input").value;
  const content = draft.trim();
  const mode = sendMode(state.busy, content, state.attachments.length > 0);
  if (mode === "stop") { await stopReply(); return; }
  if (!content && !state.attachments.length) return;
  const attachments = state.attachments.splice(0);
  markEarlyTranscriptionsSent(attachments);
  renderPendingAttachments();
  $("input").value = "";
  updateSendButton();
  if (mode === "queue") await enqueueMessage(content, attachments, draft);
  else await dispatchMessage(content, attachments);
});


// Sends a message and streams the reply below it. `edit` ({index, el, shown}) rewinds the chat to that
// stored user message first: its bubble and everything after it disappear and the new text takes its place.
async function dispatchMessage(content, attachments, edit = null) {
  const key = chatKey(state.agentId, state.chatId);
  state.views.set(key, state.view);
  rememberChat(state.agentId, state.chatId, true);
  if (edit) {
    while (edit.el.nextElementSibling) edit.el.nextElementSibling.remove();
    edit.el.remove();
    state.usages.delete(key);  // the numbers of the removed replies no longer describe the chat
    state.contexts.delete(key);
  }
  const userMessage = addMessage("user", state.view, userAuthor(state.user?.agents?.find((a) => a.id === state.agentId)?.shared, state.user));
  userMessage.text(content);
  userMessage.attachments(edit ? edit.shown : attachments);
  // /dream and /compact are answered by RECALL itself (not stored, not the model): shown as a system reply
  const command = !edit && isComposerCommand(content, attachments.length > 0);
  const mentioned = !edit && !command ? mentionedAgent(content, state.user?.agents, state.agentId) : null;
  const author = mentioned ? replyAuthor(mentioned, null, state.user?.agents, state.agentId) : null;
  const reply = addMessage(command ? "command" : "assistant", state.view, author);
  // a message to a person is only delivered: its bubble stays hidden until the agent really produces output
  if (!edit && !command && !startsAgentReply(content, state.user?.agents, state.agentId, state.user?.id)) reply.hide();
  const request = {
    userId: state.user.id, agentId: state.agentId, chatId: state.chatId,
    session: state.session, controller: new AbortController(), reply,
    generationId: null, done: false, userMessage, edited: !!edit,
  };
  state.requests.add(request);
  state.latest = request;
  updateBusy();
  scrollDown(true);
  try {
    await streamReply(content, attachments, request, edit?.index ?? null, edit?.recordings ?? null, edit?.transcriptsInText ?? false, edit?.drops ?? []);
  } catch (err) {
    request.controller.abort();
    if (sameSession(request) && err.name !== "AbortError") {
      reply.error(err);
      // a rejected edit leaves the server chat as it was: show it again instead of the truncated view
      if (edit && !command) request.reloadAfter = true;
    }
  } finally {
    state.requests.delete(request);
    if (sameSession(request)) {
      syncApprovals(request.agentId, request.chatId);
      if (!isGenerating(request.agentId, request.chatId) && !isCurrent(request)) {
        const finalKey = chatKey(request.agentId, request.chatId);  // the chat may have been replaced meanwhile
        state.views.delete(finalKey);
        state.usages.delete(finalKey);
        state.contexts.delete(finalKey);
      }
      updateBusy();
      if (!isGenerating(request.agentId, request.chatId)) {
        if (isCurrent(request)) restoreComposerFocus();
        try {
          // first, so a change notice for our own turns that arrives while the list reloads finds them already seen
          const matched = isCurrent(request) && !request.reloadAfter ? await syncEditIndexes(request) : false;
          // the turns of our own reply are already seen: their change notice must not reload the chat. Only when the stored
          // user turns matched what is drawn (a message written meanwhile by someone else did not) and no other run took
          // over; otherwise the next notice or poll reloads as before
          if (matched && request.stored && !request.stored.chat.active && isCurrent(request)) {
            rememberLiveSummary(request.agentId, request.chatId, request.stored.chat);
          }
          await refreshChats();
          if (isCurrent(request)) {
            if (request.reloadAfter) {
              forgetApprovals(request.agentId, request.chatId);
              const reloaded = await api(chatsUrl(`/${request.chatId}${chatQuery(state.view?.historyLimit)}`));
              renderMessages(reloaded.messages, reloaded.window, state.view?.historyLimit, true);
              syncApprovals(request.agentId, request.chatId);
            }
            void refreshMessageQueue();
          }
        } catch (err) {
          if (isCurrent(request)) reply.error(err);
        }
      }
    }
  }
}

// ---- composer popup: "/" at the start lists the slash commands, "@" (at the start or after a space) the other agents.
// composerTrigger, composerFilter and composerMove are DOM-free and unit-tested.
// The slash commands in one place (the server answers them in service/chat.py); descriptions go through tr().
const COMPOSER_COMMANDS = [
  { id: "dream", description: "Dream mode: status, start or cancel" },
  { id: "compact", description: "Summarize the older part of this chat" },
  { id: "usage", description: "Show the Claude plan usage" },
];

// The token that ends at the caret: {kind: "command"|"agent", query, start, end} or null.
function composerTrigger(text, caret) {
  const before = text.slice(0, caret);
  const start = Math.max(before.lastIndexOf(" "), before.lastIndexOf("\n"), before.lastIndexOf("\t")) + 1;
  const token = before.slice(start);
  if (start === 0 && /^\/[\w-]*$/.test(token)) return { kind: "command", query: token.slice(1), start, end: caret };
  if (/^@[\w.-]*$/.test(token)) return { kind: "agent", query: token.slice(1), start, end: caret };
  return null;
}

// Items (with id and optional name) whose id or name starts with the query, then those that contain it.
function composerFilter(items, query) {
  const q = query.toLowerCase();
  const rank = (item) => {
    const fields = [item.id, item.name ?? ""].map((f) => f.toLowerCase());
    if (fields.some((f) => f.startsWith(q))) return 0;
    return fields.some((f) => f.includes(q)) ? 1 : 2;
  };
  return items.map((item, i) => ({ item, i, r: rank(item) })).filter((x) => x.r < 2)
    .sort((a, b) => a.r - b.r || a.i - b.i).map((x) => x.item);
}

// The selected row after Up (-1) or Down (+1): wraps around; -1 when the list is empty.
function composerMove(index, delta, count) {
  if (count <= 0) return -1;
  return (index + delta + count) % count;
}

// The text and caret after picking `item` for `trigger`.
function composerInsert(text, trigger, item) {
  const insert = `${trigger.kind === "command" ? "/" : "@"}${item.id} `;
  const rest = text.slice(trigger.end).replace(/^[ ]/, "");
  return { text: text.slice(0, trigger.start) + insert + rest, caret: trigger.start + insert.length };
}

const composerPopup = { trigger: null, items: [], index: 0, dismissed: null };

// The "@" suggestions (pure): the other agents, then, only in a shared agent's chat, the other members of its space.
// An id that is also an agent of the user is listed once, as the agent (the agent wins on the server too).
function composerMentionItems(agents, agentId, meId) {
  const list = agents ?? [];
  const others = list.filter((a) => a.id !== agentId);
  const open = list.find((a) => a.id === agentId);
  if (!open?.shared) return others;
  const taken = new Set(list.map((a) => a.id));
  const people = (open.members ?? []).filter((m) => m.id !== meId && !taken.has(m.id))
    .map((m) => ({ id: m.id, name: m.name || m.id, person: true }));
  return [...others, ...people];
}

// What "@" offers given the mentions already in the text (pure; the server applies the same rule: the first valid
// mention decides). {notice: true} after an agent mention (one agent per message); only people after a person mention.
function composerMentionPlan(text, trigger, agents, agentId, meId) {
  const all = composerMentionItems(agents, agentId, meId);
  const rest = text.slice(0, trigger.start) + text.slice(trigger.end);
  const byId = new Map(all.map((item) => [item.id.toLowerCase(), item]));
  const used = [];
  for (const m of rest.matchAll(/(?<!\S)@([a-z0-9][a-z0-9_-]{0,63})(?=[\s.,;:!?]|$)/gi)) {
    const item = byId.get(m[1].toLowerCase());
    if (item) used.push(item);
  }
  if (!used.length) return { notice: false, items: all };
  if (!used[0].person) return { notice: true, items: [] };
  const taken = new Set(used.map((item) => item.id));
  return { notice: false, items: all.filter((item) => item.person && !taken.has(item.id)) };
}

// Whether a sent message makes the agent answer (pure): false when its first valid mention is a person of the shared
// agent's space (the message is only delivered), so no reply bubble is shown for it.
function startsAgentReply(text, agents, agentId, meId) {
  const byId = new Map(composerMentionItems(agents, agentId, meId).map((item) => [item.id.toLowerCase(), item]));
  for (const m of String(text ?? "").matchAll(/(?<!\S)@([a-z0-9][a-z0-9_-]{0,63})(?=[\s.,;:!?]|$)/gi)) {
    const item = byId.get(m[1].toLowerCase());
    if (item) return !item.person;
  }
  return true;
}

function composerCandidates(trigger) {
  if (trigger.kind === "command") {
    return composerFilter(COMPOSER_COMMANDS.map((c) => ({ id: c.id, description: tr(c.description) })), trigger.query);
  }
  const plan = composerMentionPlan($("input").value, trigger, state.user?.agents, state.agentId, state.user?.id);
  return plan.notice ? { notice: true } : composerFilter(plan.items, trigger.query);
}

function renderComposerNotice() {
  const list = $("composer-popup");
  const row = document.createElement("li");
  row.className = "composer-detail";
  row.setAttribute("aria-disabled", "true");
  row.textContent = tr("Only one agent can be mentioned per message");
  list.replaceChildren(row);
  list.setAttribute("aria-label", tr("Suggestions"));
  list.hidden = false;
  $("input").setAttribute("aria-expanded", "false");
  $("input").removeAttribute("aria-activedescendant");
}

function closeComposerPopup() {
  composerPopup.trigger = null;
  composerPopup.items = [];
  $("composer-popup").hidden = true;
  $("composer-popup").replaceChildren();
  $("input").setAttribute("aria-expanded", "false");
  $("input").removeAttribute("aria-activedescendant");
}

function renderComposerPopup() {
  const list = $("composer-popup");
  const { trigger, items, index } = composerPopup;
  list.replaceChildren(...items.map((item, i) => {
    const row = document.createElement("li");
    row.id = `composer-option-${i}`;
    row.setAttribute("role", "option");
    row.setAttribute("aria-selected", String(i === index));
    if (trigger.kind === "agent") {
      const avatar = document.createElement("span");
      avatar.className = "composer-avatar";
      renderAvatar(avatar, item.avatar, item.name ?? item.id);
      row.append(avatar);
    }
    const label = document.createElement("span");
    label.className = "composer-label";
    label.textContent = trigger.kind === "command" ? `/${item.id}` : (item.name ?? item.id);
    const detail = document.createElement("span");
    detail.className = "composer-detail";
    detail.textContent = trigger.kind === "command" ? item.description : (item.person ? `@${item.id} · ${tr("person")}` : `@${item.id}`);
    row.append(label, detail);
    row.addEventListener("click", () => pickComposerItem(item));
    return row;
  }));
  list.setAttribute("aria-label", tr("Suggestions"));
  list.hidden = false;
  $("input").setAttribute("aria-expanded", "true");
  $("input").setAttribute("aria-activedescendant", `composer-option-${index}`);
  list.children[index]?.scrollIntoView({ block: "nearest" });
}

function updateComposerPopup() {
  const input = $("input");
  const trigger = input.disabled || input.selectionStart !== input.selectionEnd ? null : composerTrigger(input.value, input.selectionStart);
  const dismissed = composerPopup.dismissed;
  if (!trigger || (dismissed && dismissed.start === trigger.start && dismissed.kind === trigger.kind && dismissed.query === trigger.query)) {
    if (!trigger) composerPopup.dismissed = null;
    closeComposerPopup();
    return;
  }
  const items = composerCandidates(trigger);
  if (items.notice) {  // one agent per message: a single row that cannot be picked
    closeComposerPopup();
    renderComposerNotice();
    return;
  }
  if (!items.length) { closeComposerPopup(); return; }
  const same = composerPopup.trigger && composerPopup.trigger.kind === trigger.kind && composerPopup.trigger.start === trigger.start;
  composerPopup.index = same ? Math.min(composerPopup.index, items.length - 1) : 0;
  composerPopup.trigger = trigger;
  composerPopup.items = items;
  renderComposerPopup();
}

function pickComposerItem(item) {
  const input = $("input");
  const { text, caret } = composerInsert(input.value, composerPopup.trigger, item);
  closeComposerPopup();
  input.value = text;
  input.setSelectionRange(caret, caret);
  input.focus();
  updateSendButton();
}

// Runs before the Enter handler below: with the list open Enter and Tab pick instead of sending.
$("input").addEventListener("keydown", (e) => {
  if (!composerPopup.items.length || e.isComposing) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    composerPopup.index = composerMove(composerPopup.index, e.key === "ArrowDown" ? 1 : -1, composerPopup.items.length);
    renderComposerPopup();
  } else if ((e.key === "Enter" && !e.shiftKey) || e.key === "Tab") {
    e.preventDefault();
    e.stopImmediatePropagation();
    pickComposerItem(composerPopup.items[composerPopup.index]);
  } else if (e.key === "Escape") {
    e.preventDefault();
    composerPopup.dismissed = { kind: composerPopup.trigger.kind, start: composerPopup.trigger.start, query: composerPopup.trigger.query };
    closeComposerPopup();
  }
});
$("input").addEventListener("input", updateComposerPopup);
$("input").addEventListener("click", updateComposerPopup);
$("input").addEventListener("keyup", (e) => {
  if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) updateComposerPopup();
});
$("input").addEventListener("blur", closeComposerPopup);
$("composer-popup").addEventListener("mousedown", (e) => e.preventDefault());   // keep the focus (and the caret) in the box

// Focusing the box by itself opens the on-screen keyboard on a phone and covers what is being read: only desktops get it.
function focusComposer() {
  if (!touchKeyboard.matches) $("input").focus();
}

// A reply ending must never take the focus: it goes back to the box only while this page (a pane, in a split view) is the
// one the user is in and nothing else holds the focus. A reply that ends in a pane the user left keeps the other pane's caret.
function restoreComposerFocus() {
  const held = document.activeElement;
  if (document.hasFocus() && (!held || held === document.body || held === $("input"))) focusComposer();
}

// Touch screens have no Shift key: there Enter writes a new line and the Send button sends.
const touchKeyboard = window.matchMedia("(pointer: coarse)");
function enterSends(event, touch = touchKeyboard.matches) {
  return event.key === "Enter" && !event.shiftKey && !event.isComposing && !touch;
}
$("input").addEventListener("keydown", (e) => {
  if (enterSends(e)) {
    e.preventDefault();
    // Enter never stops a running reply (too easy to hit by accident): only the Stop button does.
    if ($("send").dataset.mode === "stop") return;
    $("composer").requestSubmit();
  }
});

// Streams each pending data file to the server (raw body, no base64) and returns the attachments as the message carries
// them: a data file becomes a reference to its stored copy. `progress(text)` reports "name 42%".
async function uploadDataFiles(attachments, agentId, chatId, progress = () => {}) {
  const sent = [];
  for (const attachment of attachments) {
    if (attachment.modality !== "data" || !attachment.file) { sent.push(attachment); continue; }
    const url = `/api/agents/${agentId}/chats/${chatId}/uploads?name=${encodeURIComponent(attachment.name)}`;
    const reply = await new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", url);
      xhr.setRequestHeader("Content-Type", "application/octet-stream");
      xhr.setRequestHeader("Accept-Language", state.preferences?.language ?? "en");
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable) progress(`${attachment.name} ${Math.round(100 * event.loaded / event.total)}%`);
      };
      xhr.onerror = () => reject(new Error(tr("Could not upload {name}", { name: attachment.name })));
      xhr.onload = () => {
        let body = {};
        try { body = JSON.parse(xhr.responseText); } catch (err) { /* not JSON: reported by status */ }
        if (xhr.status === 401) { showLogin(); reject(new Error(tr("not logged in"))); }
        else if (xhr.status >= 200 && xhr.status < 300) resolve(body);
        else reject(httpError(body, xhr.status));
      };
      xhr.send(attachment.file);
    });
    sent.push({ modality: "data", name: attachment.name, mime_type: attachment.mime_type, format: attachment.format, upload: reply.upload });
  }
  return sent;
}

async function streamReply(content, attachments, request, editIndex = null, recordings = null, transcriptsInText = false, drops = []) {
  attachments = await uploadDataFiles(attachments, request.agentId, request.chatId, (text) => request.reply?.working?.(text));
  // Serialize acceptance, not generation, so rapid sends reach the service in order.
  const res = await queueAcceptance(request, async () => {
    if (!preferencesFresh(state.preferences, state.preferencesAt, Date.now())) await refreshPreferences();
    if (!sameSession(request)) throw new DOMException("Session changed", "AbortError");
    return fetch(`/api/agents/${request.agentId}/chats/${request.chatId}/messages`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept-Language": state.preferences?.language ?? "en" },
      body: JSON.stringify({
        content,
        attachments: attachments.map(wireAttachment),
        ...(editIndex == null ? {} : { edit_index: editIndex }),
        ...(editIndex == null || !recordings ? {} : { recordings, transcripts_in_text: transcriptsInText }),
        ...(editIndex == null || !drops.length ? {} : { drop_attachments: drops }),
      }),
      signal: request.controller.signal,
    });
  });
  if (res.status === 401) {
    const error = tr("not logged in");
    if (sameSession(request)) showLogin();
    throw new Error(error);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw httpError(body, res.status);
  }

  await readEvents(res, request);
}

// The server marks a chat unread when its reply ends, even with the chat open. A reply watched to the end in a visible
// tab, in the chat still open, is read: clear the mark. The server sets it just after the stream closes, so the call
// waits a moment. A reply that ends in another chat or a hidden tab stays unread.
const REPLY_SEEN_DELAY_MS = 1500;
function markReplySeen(request, watched) {
  if (watched) {
    setTimeout(() => markChatRead(request.agentId, request.chatId), REPLY_SEEN_DELAY_MS);
    if (!(typeof IS_PANE !== "undefined" && IS_PANE)) notifySoundFor({ kind: "reply", agent_id: request.agentId, id: request.chatId }, true);
  }
}

// Feeds the SSE frames of a response into the request's reply until the stream ends.
async function readEvents(res, request) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
      let end;
      while ((end = buffer.indexOf("\n\n")) !== -1) {
        handleEvent(buffer.slice(0, end), request);
        buffer = buffer.slice(end + 2);
      }
      if (done) break;
      if (isCurrent(request)) scrollDown();
    }
    if (sameSession(request) && !request.done) {
      throw new Error(tr("Response stream ended before completion"));
    }
    if (request.done && sameSession(request)) markReplySeen(request, isCurrent(request) && !document.hidden);
  } finally {
    reader.releaseLock();
    request.reply?.settleSteps?.();  // a step still running when the stream ends (error, abort) becomes "stopped"
  }
}

// What to do once a followed reply's stream ended: "stop" (nothing to redraw), "reload" (show the saved chat)
// or "follow" (a new message steered the reply and another run started).
function afterFollow({ outcome, current, generating, active, attempt }) {
  if (!current || generating || outcome === "failed" || outcome === "aborted") return "stop";
  return active && attempt < 5 ? "follow" : "reload";
}

function retryChatError(target, id, accepted) {
  if (!isCurrent(target)) return "unavailable";
  if (state.modelBusy || isGenerating(target.agentId, target.chatId)) return;
  return followReply(target.agentId, target.chatId, 0, { retry: { id, accepted } });
}

// Attaches to a reply that runs without a request of this page (another tab, a page load, a reload): the server
// replays what it produced so far and then streams the rest. Leaving the chat never stops the reply or this reader.
// With `sendNow` the reply is the SSE answer of POST /queue/send instead of GET /stream: the server sends the whole
// queue as one turn and interrupts the running reply. `sendNow` (the queued items) draws the merged turn above the new
// reply at once, removed again if the request fails; when the stream ends the saved chat replaces it with the real turn.
// With `retry`, POST only the error id and redraw from saved history even after a second provider failure.
async function followReply(agentId, chatId, attempt = 0, { sendNow = null, retry = null } = {}) {
  const key = chatKey(agentId, chatId);
  let sent = null;
  if (sendNow) {
    const turn = mergedQueueTurn(sendNow);
    sent = addMessage("user", state.view, userAuthor(state.user?.agents?.find((a) => a.id === agentId)?.shared, state.user));
    sent.text(turn.text);
    sent.attachments(turn.attachments);
    hideSentQueueItems(sendNow);
  }
  const reply = addMessage("assistant", state.view);
  const note = element("div", { className: "generating-note", textContent: tr("Generating…") });
  note.setAttribute("role", "status");
  reply.el.append(note);
  const request = {
    userId: state.user.id, agentId, chatId, session: state.session, controller: new AbortController(), reply,
    generationId: null, done: false, follower: true, userMessage: sent,
  };
  state.requests.add(request);
  state.views.set(key, state.view);
  state.latest = request;
  updateBusy();
  let outcome = "ended";
  try {
    const options = { headers: { "Accept-Language": state.preferences?.language ?? "en" }, signal: request.controller.signal };
    const res = sendNow
      ? await queueAcceptance(request, () => fetch(`${queueUrl(agentId, chatId)}/send`, { ...options, method: "POST" }))
      : retry
        ? await fetch(chatErrorUrl(request, `${encodeURIComponent(retry.id)}/retry`), { ...options, method: "POST" })
        : await fetch(`/api/agents/${encodeURIComponent(agentId)}/chats/${encodeURIComponent(chatId)}/stream`, options);
    if (res.status === 401) {
      if (sameSession(request)) showLogin();
      throw new Error(tr("not logged in"));
    }
    if (!res.ok) throw httpError(await res.json().catch(() => ({})), res.status);
    request.accepted = true;
    retry?.accepted();
    if (sendNow && isCurrent(request)) void refreshMessageQueue();
    if (res.status !== 204) await readEvents(res, request);
  } catch (err) {
    request.controller.abort();
    if (err.name === "AbortError") outcome = "aborted";
    else {
      outcome = retry && err.code === "reply_retry_unavailable" ? "unavailable" : "failed";
      if (sendNow && !request.accepted) { sent?.el.remove(); if (isCurrent(request)) unhideSentQueueItems(); }
      if (sameSession(request)) reply.error(err);
    }
  } finally {
    note.remove();
    state.requests.delete(request);
  }
  if (!sameSession(request) || outcome === "aborted") return;
  syncApprovals(agentId, chatId);
  if (isGenerating(agentId, chatId)) return;
  if (!isCurrent(request)) {
    state.views.delete(key);
    state.usages.delete(key);
    state.contexts.delete(key);
  }
  updateBusy();
  if (outcome === "unavailable") {
    void liveSyncCheck(true);
    return outcome;
  }
  try {
    // the row stops working and, off the open chat, shows its unread dot now; the request below reconciles
    finishChatRow(agentId, chatId, !request.errored && !isCurrent(request));
    await refreshChats();
    if (request.errored && !retry) return; // keep the live error card visible
    if (afterFollow({ outcome, current: isCurrent(request), generating: false, active: false, attempt }) === "stop") return;
    // the run is over: show the saved chat, or follow the next run when a new message steered this one
    const data = await api(chatsUrl(`/${chatId}${chatQuery(state.view?.historyLimit)}`));
    const next = afterFollow({
      outcome, current: isCurrent(request), generating: isGenerating(agentId, chatId), active: data.chat.active, attempt,
    });
    if (next === "stop") return;
    rememberLiveSummary(agentId, chatId, data.chat);
    forgetApprovals(agentId, chatId);
    renderMessages(data.messages, data.window, state.view?.historyLimit, true);
    if (next === "follow") followReply(agentId, chatId, attempt + 1);
    else {
      updateBusy();
      syncApprovals(agentId, chatId);
      restoreComposerFocus();
    }
  } catch (err) {
    if (isCurrent(request)) reply.error(err);
  }
}

// The server answered in a new chat because the one this page wrote to (still empty) had been deleted:
// from here on the request, the open chat, the address bar and the sidebar follow the new one.
function adoptReplacedChat(request, chat) {
  if (!chat?.id) return;
  const wasCurrent = isCurrent(request);
  const oldKey = chatKey(request.agentId, request.chatId);
  const newKey = chatKey(request.agentId, chat.id);
  if (state.views.has(oldKey)) {
    state.views.set(newKey, state.views.get(oldKey));
    state.views.delete(oldKey);
  }
  request.chatId = chat.id;
  if (!wasCurrent) return;
  state.chatId = chat.id;
  state.chatInfo = chat;
  renderMessageQueue();
  void refreshMessageQueue();
  rememberChat(request.agentId, chat.id, true);
}

// A queued message joined the running reply at a safe boundary: close the reply drawn so far, show the message as its own
// turn and continue in a new reply bubble. The server already committed the turn and removed the items from the queue.
function injectQueuedTurn(request, payload) {
  // the stream may belong to a chat that is not the displayed one: draw in the view of the request's own chat and
  // read the queue only when it is that chat's queue (the server already removed the injected items either way)
  const view = request.reply.el.parentNode ?? state.views.get(chatKey(request.agentId, request.chatId));
  if (!view) return;  // the chat's view is gone (the saved chat is drawn when it is opened)
  const open = state.messageQueue;
  const ownQueue = open && open.agentId === request.agentId && open.chatId === request.chatId && isCurrent(request) ? open : null;
  const ids = new Set(payload?.ids ?? []);
  const queued = (ownQueue?.items ?? []).filter((item) => ids.has(item.id));
  const merged = queued.length ? mergedQueueTurn(queued) : { text: "", attachments: [] };
  // the server's text is what the model reads (recordings already heard, notes about saved files): show it without
  // those notes, so a queued recording shows its transcript as soon as the turn starts, not only after a reload
  const heard = typeof payload?.text === "string" ? visibleUserText(payload.text, merged.attachments, true) : "";
  // the stored turn's media (references, as the saved chat returns them) draw the real player instead of a bare chip
  const stored = payload?.media;
  const attachments = stored ? [...merged.attachments.filter((a) => a.modality === "image"), ...stored] : merged.attachments;
  const turn = { text: heard || merged.text, attachments };
  request.reply.settleMemory?.();
  // a page opened mid-reply already drew this turn from the saved chat, and the replayed event is not a second message
  const drawn = payload?.index != null && view.querySelector?.(`:scope > .msg.user[data-index="${payload.index}"]`);
  // the reply drawn so far is a replay of text the saved chat already drew before that turn: drop it, the reply continues below
  if (drawn) request.reply.el?.remove?.();
  if (!drawn) {
    const sent = addMessage("user", view, userAuthor(state.user?.agents?.find((a) => a.id === request.agentId)?.shared, state.user));
    sent.text(turn.text, uploadsFromText(payload?.text));
    sent.attachments(turn.attachments, uploadsFromText(payload?.text));
  }
  if (queued.length) hideSentQueueItems(queued);
  else if (isCurrent(request)) void refreshMessageQueue();
  request.reply = addMessage("assistant", view);
}

function handleEvent(raw, request) {
  if (!sameSession(request)) return;
  const reply = request.reply;
  let event = "message";
  let data = "";
  for (const line of raw.split("\n")) {
    if (line.startsWith("event: ")) event = line.slice(7);
    else if (line.startsWith("data: ")) data += line.slice(6);
    else if (line.startsWith("id: ")) {
      const id = line.slice(4);
      if (request.generationId && request.generationId !== id) {
        throw new Error(tr("Generation changed within a response"));
      }
      request.generationId = id;
    }
  }
  const payload = data ? JSON.parse(data) : "";
  if (event !== "delivered" && event !== "transcript" && event !== "uploads" && event !== "done") reply.reveal?.();
  if (event === "turn_metadata") reply.turnMetadata?.(payload);
  else if (event === "text") { reply.text(payload); noteReplyBelow(request, payload); }
  else if (event === "reasoning") reply.thinking(payload);
  else if (event === "tool_start") reply.toolStart(payload);
  else if (event === "tool") {
    reply.action(payload);
    if (agentsChangedBy(payload)) refreshAgentsAfterTool();
  }
  else if (event === "memory") reply.memory(payload);
  else if (event === "notice") reply.notice(payload);
  else if (event === "speaker") reply.speaker(payload);
  else if (event === "delivered") reply.discard?.();  // a message to a person: the agent does not reply
  else if (event === "transcript") request.userMessage?.transcripts(payload.transcripts || []);
  else if (event === "uploads" && !request.edited) request.userMessage?.storedUploads(payload.uploads || []);
  else if (event === "queue_injected") injectQueuedTurn(request, payload);
  else if (event === "working") reply.working(payload);
  else if (event === "chat_replaced") adoptReplacedChat(request, payload);
  else if (event === "approval") reply.approval({ agent_id: request.agentId, chat_id: request.chatId, ...payload });
  else if (event === "approval_resolved") settleApproval(payload);
  else if (event === "approval_explanation") explainApproval(payload);
  else if (event === "task_started") reply.taskStarted?.(payload);
  else if (event === "interrupted") reply.interrupted(payload);
  else if (event === "unavailable") request.unavailable = true;  // a task's live view: another process runs it
  else if (event === "error") {
    request.errored = true;
    reply.error(payload, request);
  }
  else if (event === "done") {
    reply.settleMemory();
    setMessageTime(reply.el, payload?.ts || new Date().toISOString());
    request.done = true;
    request.stored = payload?.stored ?? null;
    if (state.preferences?.auto_fold_steps !== false) {
      // a reader not at the bottom keeps the groups in view open; the redraw from saved history just after keeps the same ones open
      const open = !request.errored && isCurrent(request) ? reply.foldSteps?.({ box: $("messages"), atBottom: stuckToBottom }) ?? [] : null;
      state.foldLast = { key: chatKey(request.agentId, request.chatId), at: Date.now(), fold: open !== null && open.length === 0, open: open ?? [] };
    } else state.foldLast = null;
  }
  else if (event === "usage_data" && request === state.latest) {
    state.contexts.set(chatKey(request.agentId, request.chatId), payload);
    if (isCurrent(request)) renderContextRing();
  }
  else if (event === "usage" && request === state.latest) {
    state.usages.set(chatKey(request.agentId, request.chatId), payload);
    // the first line is the headline; the full breakdown stays folded until expanded
    if (isCurrent(request)) showUsage(payload);
  }
}

// ------------------------------------------------------------------ dream mode (agent page)

// Soul & memory, Dream and Dream sessions tabs of a saved agent. Every load is tagged with the
// agent it was made for, so a slow reply for a previous agent never fills the current page.
const DREAM_POLL_MS = 4000;
const TRACE_RESULT_CHARS = 4000;
// same grammar as the server's /dream parser: such messages are answered by RECALL, not the model
const DREAM_COMMAND = /^\/dream(?:@\w+)?(?:\s[\s\S]*)?$/i;
const COMPACT_COMMAND = /^\/compact(?:@\w+)?(?:\s[\s\S]*)?$/i;
const USAGE_COMMAND = /^\/usage(?:@\w+)?\s*$/i;
const numberFormat = new Intl.NumberFormat("en-US");

// The dream session view helpers: pure functions without DOM or translations, tested in tests/web/js/test_dream_view.cjs
const DREAM_PALACE = "mind_palace:";
const DREAM_MEMORY_FILES = { memory: "MEMORY.md", user: "USER.md" };

// Which kind of change a tool call makes, or null for any other tool. kind: memory | user | soul | skill | note.
// ops: what each edit did (op) and the text it removed (before) and wrote (after); path: the file it changes ("agent:..." or "mind_palace:...").
function classifyDreamTool(name, args = {}) {
  const a = args && typeof args === "object" ? args : {};
  const str = (value) => (typeof value === "string" ? value : "");
  if (name === "memory") {
    const kind = a.target === "user" ? "user" : a.target === "memory" ? "memory" : null;
    if (!kind) return null;
    const ops = (Array.isArray(a.operations) ? a.operations : [a]).filter((item) => item && typeof item === "object").map((item) => {
      if (item.action === "add") return { op: "added", before: null, after: str(item.content) };
      if (item.action === "patch") return { op: "edited", before: str(item.old_text), after: str(item.content) };
      if (item.action === "remove") return { op: "removed", before: str(item.old_text), after: null };
      return null;
    }).filter(Boolean);
    if (!ops.length) return null;
    return { kind, target: DREAM_MEMORY_FILES[kind], path: `agent:memories/${DREAM_MEMORY_FILES[kind]}`, ops };
  }
  if (name === "soul_edit") {
    if (a.action === "replace") return { kind: "soul", target: "SOUL.md", path: "agent:SOUL.md", ops: [{ op: "replaced", before: null, after: str(a.content) }] };
    if (a.action === "patch") return { kind: "soul", target: "SOUL.md", path: "agent:SOUL.md", ops: [{ op: "edited", before: str(a.old_string), after: str(a.new_string) }] };
    return null;
  }
  if (name === "skill_manage") {
    const skill = str(a.name);
    if (!skill) return null;
    const file = str(a.file_path);
    const own = (op, extra) => ({ kind: "skill", target: file ? `${skill}/${file}` : skill, path: `agent:skills/${skill}/${file || "SKILL.md"}`, ops: [{ op, before: null, after: null, ...extra }] });
    if (a.action === "create") return own("created", { after: str(a.content) });
    if (a.action === "edit") return own("replaced", { after: str(a.content) });
    if (a.action === "patch") return own("edited", { before: str(a.old_string), after: str(a.new_string) });
    if (a.action === "delete") return { kind: "skill", target: skill, path: `agent:skills/${skill}/SKILL.md`, ops: [{ op: "deleted", before: null, after: null }] };
    if (a.action === "write_file") return own("added", { after: str(a.file_content) });
    if (a.action === "remove_file") return own("removed", {});
    return null;
  }
  const address = str(a.memory_path);
  if (["write", "append", "edit", "move", "delete"].includes(name) && address.startsWith(DREAM_PALACE)) {
    const target = address.slice(DREAM_PALACE.length);
    const note = (op, extra) => ({ kind: "note", target, path: address, ops: [{ op, before: null, after: null, ...extra }] });
    if (name === "write") return note("written", { after: str(a.content) });
    if (name === "append") return note("appended", { after: str(a.content) });
    if (name === "edit") return note("edited", { before: str(a.old_string), after: str(a.new_string) });
    if (name === "move") return note("moved", { before: address.slice(DREAM_PALACE.length), after: str(a.new_path).replace(DREAM_PALACE, "") });
    return note("deleted", {});
  }
  return null;
}

// the +/- lines of one edit: removed text as "-", written text as "+"; an edit without text shows the file it touched
function dreamChangeLines(change) {
  const split = (text) => String(text).replace(/\n$/, "").split("\n");
  return change.ops.map((item) => {
    const lines = [];
    if (item.before != null) lines.push(...split(item.before).map((text) => ({ sign: "-", text })));
    if (item.after != null) lines.push(...split(item.after).map((text) => ({ sign: "+", text })));
    if (!lines.length) lines.push({ sign: item.op === "deleted" || item.op === "removed" ? "-" : "+", text: change.target });
    return { op: item.op, lines };
  });
}

// what the session changed, counted from its trace: memory edits (MEMORY and USER), skills, SOUL, notes; and the tool calls that failed
function dreamCounts(events) {
  const counts = { memory: 0, skills: 0, soul: 0, notes: 0, errors: 0 };
  const failed = new Set((events ?? []).filter((event) => event.type === "tool_result" && event.error).map((event) => event.id));
  counts.errors = failed.size;
  for (const event of events ?? []) {
    if (event.type !== "tool_call" || failed.has(event.id)) continue;
    const change = classifyDreamTool(event.name, event.arguments);
    if (!change) continue;
    if (change.kind === "memory" || change.kind === "user") counts.memory += change.ops.length;
    else if (change.kind === "skill") counts.skills += 1;
    else if (change.kind === "soul") counts.soul += 1;
    else counts.notes += 1;
  }
  return counts;
}

// the same counters for the sessions list, from the files a finished session changed (no trace there): files, not edits
function dreamCountsFromFiles(files, errors = 0) {
  const counts = { memory: 0, skills: 0, soul: 0, notes: 0, errors: errors || 0 };
  const skills = new Set();
  for (const file of files ?? []) {
    const path = String(file?.path ?? "");
    if (path.startsWith("agent:memories/")) counts.memory += 1;
    else if (path === "agent:SOUL.md") counts.soul += 1;
    else if (path.startsWith("agent:skills/")) skills.add(path.split("/")[1]);
    else if (path.startsWith(DREAM_PALACE)) counts.notes += 1;
  }
  counts.skills = skills.size;
  return counts;
}

// a short human line for a tool call row: the chat, file or text it is about
function dreamToolSummary(name, args = {}) {
  const a = args && typeof args === "object" ? args : {};
  const one = (value) => String(value).replace(/\s+/g, " ").trim();
  if (typeof a.chat_id === "string") return a.chat_id;
  if (typeof a.summary === "string") return one(a.summary);
  if (typeof a.memory_path === "string") return a.memory_path;
  if (typeof a.name === "string" && typeof a.action === "string") return `${a.name} (${a.action})`;
  return Object.values(a).filter((value) => typeof value === "string" || typeof value === "number").map(one).join(" · ");
}

// first line of a markdown summary, without the markup that gets in the way of a one-line preview
function dreamFirstLine(text) {
  const line = String(text ?? "").split("\n").map((part) => part.replace(/^[\s#>*\-+]+/, "").replace(/[*_`]/g, "").trim()).find(Boolean);
  return line ?? "";
}
// The kinds of change in display order; the index groups by them
const DREAM_KINDS = ["memory", "user", "soul", "skill", "note", "other"];

// which kind of change a stored address belongs to
function dreamPathKind(path) {
  const text = String(path ?? "");
  if (text === "agent:SOUL.md") return "soul";
  if (text === "agent:memories/USER.md") return "user";
  if (text.startsWith("agent:memories/")) return "memory";
  if (text.startsWith("agent:skills/")) return "skill";
  if (text.startsWith(DREAM_PALACE)) return "note";
  return "other";
}

// short name of a stored address: MEMORY.md, a skill's file, a note's path
function dreamPathLabel(path) {
  const text = String(path ?? "");
  if (text.startsWith(DREAM_PALACE)) return text.slice(DREAM_PALACE.length);
  if (text.startsWith("agent:skills/")) return text.slice("agent:skills/".length).replace(/\/SKILL\.md$/, "");
  return text.replace(/^agent:(memories\/)?/, "");
}

// The changes of a session for the index, in trace order: one entry per edit of a successful change call, then the files of
// the summary that no call explains (no step to jump to).
function dreamChangeIndex(events, summary) {
  const results = new Map((events ?? []).filter((event) => event.type === "tool_result").map((event) => [event.id, event]));
  const changes = [];
  const covered = new Set();
  for (const event of events ?? []) {
    if (event.type !== "tool_call") continue;
    const result = results.get(event.id);
    if (!result || result.error) continue;
    const change = classifyDreamTool(event.name, event.arguments);
    if (!change) continue;
    covered.add(change.path);
    for (const item of change.ops) {
      if (item.op === "moved") covered.add(`${DREAM_PALACE}${item.after}`);
      changes.push({
        kind: change.kind, op: item.op, path: change.path, step: event.step ?? null, callId: event.id,
        target: item.op === "moved" ? `${item.before} \u2192 ${item.after}` : change.target,
      });
    }
  }
  for (const file of summary?.files_changed ?? []) {
    if (covered.has(file.path)) continue;
    changes.push({
      kind: dreamPathKind(file.path), op: { created: "created", deleted: "deleted" }[file.change] ?? "edited",
      path: file.path, step: null, callId: null, target: dreamPathLabel(file.path),
    });
  }
  return changes;
}

// the changes grouped by kind, in display order, without empty groups
function groupDreamChanges(changes) {
  return DREAM_KINDS.map((kind) => ({ kind, items: changes.filter((found) => found.kind === kind) })).filter((group) => group.items.length);
}

// the failed tool calls and errors of a session, to jump to their step
function dreamErrors(events) {
  const names = new Map((events ?? []).filter((event) => event.type === "tool_call").map((event) => [event.id, event.name]));
  const found = [];
  for (const event of events ?? []) {
    if (event.type === "tool_result" && event.error) {
      found.push({ step: event.step ?? null, name: names.get(event.id) ?? "", message: String(event.result ?? "").split("\n")[0].replace(/^error:\s*/i, "") });
    } else if (event.type === "error") {
      found.push({ step: event.step ?? null, name: "", message: String(event.message ?? event.error ?? "") });
    }
  }
  return found;
}

// how many lines of a change are added and removed (context lines are not counted)
function dreamLineStats(lines) {
  return { add: lines.filter((line) => line.sign === "+").length, del: lines.filter((line) => line.sign === "-").length };
}
// ---- end dream view helpers

function dreamUrl(suffix) {
  return `/api/agents/${encodeURIComponent(state.dream.agentId)}${suffix}`;
}

function resetDream(agentId = null) {
  stopDreamPoll();
  state.dream = {
    agentId, token: (state.dream?.token ?? 0) + 1, settings: null, status: null,
    sessions: [], sessionId: null, loaded: new Set(), memoryLimits: {}, snap: {}, saving: 0,
    open: new Set(), cards: new Map(), filter: "all", detailKey: null,
  };
}

// a check made after every await: same login, same agent page, same load generation
function dreamCurrent(session, token) {
  return session === state.session && token === state.dream.token;
}

function pad(value) {
  return String(value).padStart(2, "0");
}

// "HH:MM" for a time of today, "YYYY-MM-DD HH:MM" for another day; "" without a valid time
function formatMessageTime(iso, now = new Date(), style = {}) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return formatChatTime(iso, now, style);  // same rule as the chat list: the time today, day/month this year, day/month/year before
}

// the person's date order and 12/24 h choice (Settings > Appearance), for the chat list and message times
function timeStyle() {
  return { order: state.preferences?.date_order ?? "dmy", time: state.preferences?.time_format ?? "24h" };
}

// local "YYYY-MM-DD HH:MM", the format the /dream reply and the Telegram notification use
function formatDate(iso) {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

// sessions without a summary only have their id, which is the local start time
function sessionDate(session) {
  if (session.started_at) return formatDate(session.started_at);
  const match = /^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})/.exec(session.id ?? "");
  return match ? `${match[1]}-${match[2]}-${match[3]} ${match[4]}:${match[5]}` : session.id;
}

function formatDuration(seconds) {
  if (seconds == null) return "—";
  const total = Math.round(seconds);
  if (total < 60) return `${total} s`;
  const minutes = Math.floor(total / 60);
  if (minutes < 60) return `${minutes} min ${pad(total % 60)} s`;
  return `${Math.floor(minutes / 60)} h ${pad(minutes % 60)} min`;
}

function formatCount(value) {
  return value == null ? "—" : numberFormat.format(value);
}

function dreamStatusLabel(status) {
  const labels = {
    completed: tr("completed"), budget_exhausted: tr("out of budget"), failed: tr("failed"),
    cancelled: tr("cancelled"), timed_out: tr("timed out"), running: tr("running"), interrupted: tr("interrupted"),
  };
  return labels[status] ?? status ?? "—";
}

function dreamTriggerLabel(trigger) {
  const labels = {
    web: tr("web UI"), command: tr("/dream command"), schedule: tr("schedule"), manual: tr("manual"), activity: tr("activity"),
  };
  return labels[trigger] ?? trigger ?? "—";
}

function element(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function descriptionList(rows) {
  const list = document.createElement("dl");
  for (const [term, value] of rows) {
    list.append(element("dt", { textContent: term }), element("dd", {}, value));
  }
  return list;
}

// Markdown of a message: sanitized first, then wrapped and coloured (colours come from highlight.js, which escapes the text).
const highlightCache = new Map();
function codeToHtml(text, language) {
  if (typeof hljs === "undefined" || !hljs.getLanguage(language)) return null;
  const key = `${language}\n${text}`;
  if (!highlightCache.has(key)) {
    if (highlightCache.size >= 300) highlightCache.delete(highlightCache.keys().next().value);
    let html = null;
    try { html = DOMPurify.sanitize(hljs.highlight(text, { language, ignoreIllegals: true }).value); } catch (error) { html = null; }
    highlightCache.set(key, html);
  }
  return highlightCache.get(key);
}
// DOMPurify drops `recall:` links by default; this is its own pattern with that one scheme added (explorer links).
const MARKDOWN_URI = /^(?:(?:(?:f|ht)tps?|mailto|tel|callto|sms|cid|xmpp|matrix|recall):|[^a-z]|[a-z+.\-]+(?:[^a-z+.\-:]|$))/i;
// `links`: explorer links (`recall:` addresses) become clickable (a chat message, which has an agent to open them with);
// elsewhere they show as their plain label.
function renderMarkdown(target, text, streaming = false, links = false) {
  target.innerHTML = DOMPurify.sanitize(marked.parse(text ?? "", { breaks: true }), { ALLOWED_URI_REGEXP: MARKDOWN_URI });
  if (links) globalThis.ExplorerLinks.decorate(target, document, tr);
  else globalThis.ExplorerLinks.flattenAll(target, document);
  for (const a of target.querySelectorAll("a")) {
    if (a.classList.contains("explorer-link")) continue;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
  }
  decorateCodeBlocks(target, { doc: document, translate: tr, toHtml: codeToHtml, holdLast: streaming && endsInOpenFence(text) });
}
document.addEventListener("click", (event) => {
  const button = event.target.closest?.(".code-copy");
  if (!button) return;
  copyCodeBlock(button, {
    nav: navigator, doc: document, secure: window.isSecureContext, translate: tr,
    later: (fn, ms) => setTimeout(fn, ms),
  });
});

// ---- explorer links (explorerlinks.js parses and draws; the file panel opens them)
const EXPLORER_LINK_SELECTOR = "a.explorer-link, .explorer-links-item";
const explorerLinkFailures = new WeakMap();   // by message, then by the same address the footer uses
const explorerLinkTitles = new WeakMap();
let explorerLinkTooltipId = 0;
let activeExplorerLinkTip = null;
let explorerLinkClickId = 0;
let explorerLinkStatus = null;

function hideExplorerLinkTip() {
  if (!activeExplorerLinkTip) return;
  activeExplorerLinkTip.tip.hidden = true;
  activeExplorerLinkTip = null;
}

function showExplorerLinkTip(node) {
  const id = node?.getAttribute("aria-describedby");
  const tip = id && document.getElementById(id);
  if (!tip || !node.classList.contains("explorer-link-failed")) return;
  if (activeExplorerLinkTip?.node === node) return;
  hideExplorerLinkTip();
  const box = node.getBoundingClientRect();
  if (!box.width || !box.height || box.bottom <= 0 || box.top >= window.innerHeight) return;
  tip.hidden = false;
  const gap = 8;
  const below = window.innerHeight - box.bottom;
  tip.style.left = `${Math.max(gap, Math.min(box.left, window.innerWidth - tip.offsetWidth - gap))}px`;
  const top = below < tip.offsetHeight + gap && box.top > below ? box.top - tip.offsetHeight : box.bottom;
  tip.style.top = `${Math.max(gap, Math.min(top, window.innerHeight - tip.offsetHeight - gap))}px`;
  activeExplorerLinkTip = { node, tip };
}

function syncExplorerLinkFailures(message) {
  const entries = explorerLinkFailures.get(message);
  if (!entries) return;
  if (activeExplorerLinkTip && !activeExplorerLinkTip.node.isConnected) hideExplorerLinkTip();
  for (const node of message.querySelectorAll(EXPLORER_LINK_SELECTOR)) {
    const link = globalThis.ExplorerLinks.read(node);
    if (!link) continue;
    const tip = entries.get(globalThis.ExplorerLinks.keyOf(link))?.tip;
    if (tip) {
      if (!explorerLinkTitles.has(node)) explorerLinkTitles.set(node, node.getAttribute("title"));
      node.removeAttribute("title");
      node.classList.add("explorer-link-failed");
      node.setAttribute("aria-describedby", tip.id);  // the description remains available when the visual tip is hidden
    } else if (explorerLinkTitles.has(node)) {
      const title = explorerLinkTitles.get(node);
      if (title !== null) node.setAttribute("title", title);
      node.classList.remove("explorer-link-failed");
      node.removeAttribute("aria-describedby");
      explorerLinkTitles.delete(node);
    }
  }
}

async function openExplorerLink(node) {
  const links = globalThis.ExplorerLinks;
  const link = links.read(node);
  const message = node.closest(".msg");
  if (!link || !message) return;
  let entries = explorerLinkFailures.get(message);
  if (!entries) explorerLinkFailures.set(message, entries = new Map());
  const key = links.keyOf(link);
  const clickId = ++explorerLinkClickId;
  const attempt = { tip: entries.get(key)?.tip };
  entries.set(key, attempt);
  hideExplorerLinkTip();
  if (!explorerLinkStatus) {
    explorerLinkStatus = element("div", { className: "sr-only" });
    explorerLinkStatus.setAttribute("role", "status");
    document.body.append(explorerLinkStatus);
  }
  explorerLinkStatus.textContent = "";
  let outcome;
  const panel = globalThis.FilePanel;
  if (!panel?.openAddress) outcome = { ok: false, message: tr("The file panel is not available here.") };
  else {
    try { outcome = await panel.openAddress({ agent: state.agentId, ...link }); }
    catch (error) { outcome = { ok: false, message: tr("Could not open it.") }; }
  }
  if (!message.isConnected || entries.get(key) !== attempt) return;
  if (outcome?.ok) {
    if (attempt.tip && activeExplorerLinkTip?.tip === attempt.tip) hideExplorerLinkTip();
    attempt.tip?.remove();
    entries.delete(key);
  } else {
    const text = outcome?.message || tr("Could not open it.");
    if (!attempt.tip) {
      attempt.tip = element("span", { className: "explorer-link-tooltip", id: `explorer-link-tip-${++explorerLinkTooltipId}`, hidden: true });
      attempt.tip.setAttribute("role", "tooltip");
      message.append(attempt.tip);
    }
    attempt.tip.textContent = text;
  }
  syncExplorerLinkFailures(message);
  if (!outcome?.ok && explorerLinkClickId === clickId) {
    explorerLinkStatus.textContent = attempt.tip.textContent;
    // Activation also reveals the tooltip on touch, even if a streamed redraw replaced the clicked link.
    const trigger = node.isConnected ? node : message.querySelector(`[aria-describedby="${attempt.tip.id}"]`);
    showExplorerLinkTip(trigger);
  }
}

document.addEventListener("pointerover", (event) => {
  if (event.pointerType !== "touch") showExplorerLinkTip(event.target.closest?.(EXPLORER_LINK_SELECTOR));
});
document.addEventListener("pointerout", (event) => {
  const active = activeExplorerLinkTip;
  if (!active || !(active.node.contains(event.target) || active.tip.contains(event.target))) return;
  if (active.node.contains(event.relatedTarget) || active.tip.contains(event.relatedTarget) || active.node.matches(":focus-visible")) return;
  hideExplorerLinkTip();
});
document.addEventListener("focusin", (event) => {
  if (event.target.matches?.(":focus-visible")) showExplorerLinkTip(event.target.closest?.(EXPLORER_LINK_SELECTOR));
});
document.addEventListener("focusout", (event) => {
  if (event.target === activeExplorerLinkTip?.node && !event.target.matches(":hover") && !activeExplorerLinkTip.tip.matches(":hover")) hideExplorerLinkTip();
});
document.addEventListener("pointerdown", (event) => {
  const active = activeExplorerLinkTip;
  if (active && !active.node.contains(event.target) && !active.tip.contains(event.target)) hideExplorerLinkTip();
}, true);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && activeExplorerLinkTip) {
    hideExplorerLinkTip();
    event.preventDefault();
    event.stopPropagation();
  }
}, true);
window.addEventListener("scroll", hideExplorerLinkTip, true);
window.addEventListener("resize", hideExplorerLinkTip);
document.addEventListener("click", (event) => {
  const head = event.target.closest?.("button.explorer-links-head");
  if (head) {
    const footer = head.closest(".explorer-links-footer");
    globalThis.ExplorerLinks.toggleFooter(footer);
    footer._redraw?.();
    footer.querySelector(".explorer-links-head")?.focus();
    return;
  }
  const node = event.target.closest?.(EXPLORER_LINK_SELECTOR);
  if (!node) return;
  event.preventDefault();
  openExplorerLink(node);
});
// ---- end explorer links

function markdown(text) {
  const body = element("div", { className: "body" });
  renderMarkdown(body, text);
  return body;
}

function setDreamHash(path) {
  const target = path ? `#${path}` : `${location.pathname}${location.search}`;
  if (location.hash !== (path ? `#${path}` : "")) history.replaceState(null, "", target);
}

function currentAgentPanel() {
  return [...AGENT_PANELS, ...DREAM_PANELS].find((name) => $(`agent-tab-${name}`).getAttribute("aria-pressed") === "true");
}

function agentHash(panel = null, sessionId = null) {
  const id = encodeURIComponent(state.agentForm.originalId ?? "");
  if (!state.agentForm.originalId) return "agents";
  if (sessionId) return `agents/${id}/dreams/${encodeURIComponent(sessionId)}`;
  const suffix = { soul: "/soul", dream: "/dream", sessions: "/dreams" }[panel] ?? "";
  return `agents/${id}${suffix}`;
}

// Loads what a panel shows the first time it is opened for the current agent.
async function loadDreamPanel(panel) {
  const agentId = state.agentForm.originalId;
  if (!agentId) return;
  if (state.dream.agentId !== agentId) resetDream(agentId);
  if (panel === "soul" && !state.dream.loaded.has("soul")) {
    state.dream.loaded.add("soul");
    await Promise.all([loadSoul(), loadSoulHistory(), loadMemory("memory"), loadMemory("user")]);
  } else if (panel === "dream" && !state.dream.loaded.has("dream")) {
    state.dream.loaded.add("dream");
    await loadDreamSettings();
  } else if (panel === "sessions") {
    // the list and status may have changed in the background: reload them on every visit
    await Promise.all([refreshDreamStatus(), refreshDreamSessions()]);
  }
}

// ---- SOUL.md and history

function renderCount(id, chars, limit) {
  $(id).textContent = tr("{chars} / {limit} characters", { chars: formatCount(chars), limit: formatCount(limit) });
  $(id).classList.toggle("over", chars > limit);
}

async function loadSoul() {
  const session = state.session;
  const token = state.dream.token;
  $("soul-error").textContent = "";
  try {
    const soul = await api(dreamUrl("/soul"));
    if (!dreamCurrent(session, token)) return;
    $("soul-content").value = soul.content;
    state.dream.snap.soul = soul.content;
    updateSavebar();
    $("soul-content").dataset.max = soul.max_chars;
    $("soul-content").maxLength = soul.max_chars;
    state.defaultSoul = soul.default || "";
    renderCount("soul-count", soul.chars, soul.max_chars);
    updateSoulDefault();
  } catch (err) {
    if (dreamCurrent(session, token)) $("soul-error").textContent = err.message;
  }
}

// the default template is offered only while the editor is empty; inserting it does not save
function updateSoulDefault() {
  $("soul-default").hidden = Boolean($("soul-content").value.trim()) || !state.defaultSoul;
}

async function loadSoulHistory() {
  const session = state.session;
  const token = state.dream.token;
  try {
    const versions = await api(dreamUrl("/soul/history"));
    if (!dreamCurrent(session, token)) return;
    $("soul-history-title").textContent = tr("SOUL history ({count})", { count: versions.length });
    if (!versions.length) {
      $("soul-history-list").replaceChildren(element("li", { className: "model-note", textContent: tr("No saved versions yet.") }));
      return;
    }
    $("soul-history-list").replaceChildren(...versions.map((version) => {
      const view = element("button", { type: "button", textContent: tr("View") });
      view.addEventListener("click", () => viewSoulVersion(version));
      const restore = element("button", { type: "button", textContent: tr("Restore") });
      restore.addEventListener("click", () => restoreSoulVersion(version));
      return element("li", {},
        element("span", { textContent: `${formatDate(version.saved_at)} · ${tr("{count} characters", { count: formatCount(version.chars) })}` }),
        element("span", { className: "agent-actions" }, view, restore),
      );
    }));
  } catch (err) {
    if (dreamCurrent(session, token)) $("soul-error").textContent = err.message;
  }
}

async function viewSoulVersion(version) {
  const session = state.session;
  const token = state.dream.token;
  try {
    const saved = await api(dreamUrl(`/soul/history/${encodeURIComponent(version.version)}`));
    if (!dreamCurrent(session, token)) return;
    $("soul-version-title").textContent = tr("Version saved {date}", { date: formatDate(version.saved_at) });
    $("soul-version-content").textContent = saved.content;
    $("soul-version").hidden = false;
  } catch (err) {
    if (dreamCurrent(session, token)) $("soul-error").textContent = err.message;
  }
}

async function restoreSoulVersion(version) {
  if (!(await confirmDialog({
    title: tr("Restore version"), message: tr("Restore the SOUL.md version saved {date}? The current text is saved to the history first.", { date: formatDate(version.saved_at) }),
    confirmLabel: tr("Restore"),
  }))) return;
  const session = state.session;
  const token = state.dream.token;
  $("soul-error").textContent = "";
  $("soul-status").textContent = "";
  try {
    await api(dreamUrl(`/soul/history/${encodeURIComponent(version.version)}/restore`), { method: "POST" });
    if (!dreamCurrent(session, token)) return;
    $("soul-version").hidden = true;
    await Promise.all([loadSoul(), loadSoulHistory()]);
    if (dreamCurrent(session, token)) $("soul-status").textContent = tr("Version restored.");
  } catch (err) {
    if (dreamCurrent(session, token)) $("soul-error").textContent = err.message;
  }
}

// The save functions below return true when the text was stored; the save bar runs them for what changed.
async function saveSoul() {
  const session = state.session;
  const token = state.dream.token;
  $("soul-error").textContent = "";
  $("soul-status").textContent = "";
  beginSave();
  try {
    const soul = await api(dreamUrl("/soul"), {
      method: "PUT", body: JSON.stringify({ content: $("soul-content").value }),
    });
    if (!dreamCurrent(session, token)) return false;
    $("soul-content").value = soul.content;
    state.dream.snap.soul = soul.content;
    renderCount("soul-count", soul.chars, soul.max_chars);
    updateSoulDefault();
    $("soul-status").textContent = tr("Saved. New chats use it.");
    await loadSoulHistory();
    return true;
  } catch (err) {
    if (dreamCurrent(session, token)) $("soul-error").textContent = err.message;
    return false;
  } finally {
    endSave(token);
  }
}

// ---- MEMORY.md and USER.md

const MEMORY_IDS = { memory: "memory", user: "user-memory" };

async function loadMemory(target) {
  const session = state.session;
  const token = state.dream.token;
  const id = MEMORY_IDS[target];
  $(`${id}-error`).textContent = "";
  try {
    const memory = await api(dreamUrl(`/memories/${target}`));
    if (!dreamCurrent(session, token)) return;
    state.dream.memoryLimits[target] = memory.limit;
    $(`${id}-content`).value = memory.content;
    state.dream.snap[target] = memory.content;
    updateSavebar();
    renderCount(`${id}-count`, memory.chars, memory.limit);
  } catch (err) {
    if (dreamCurrent(session, token)) $(`${id}-error`).textContent = err.message;
  }
}

// After the agent's limits change: update the counters and maxLength of the three files without touching their text.
async function refreshMemoryLimitCounters() {
  if (!state.dream.loaded?.has("soul") || !state.agentForm.originalId) return;
  const session = state.session;
  const token = state.dream.token;
  try {
    const soul = await api(dreamUrl("/soul"));
    if (!dreamCurrent(session, token)) return;
    $("soul-content").dataset.max = soul.max_chars;
    $("soul-content").maxLength = soul.max_chars;
    renderCount("soul-count", $("soul-content").value.length, soul.max_chars);
    for (const target of ["memory", "user"]) {
      const memory = await api(dreamUrl(`/memories/${target}`));
      if (!dreamCurrent(session, token)) return;
      state.dream.memoryLimits[target] = memory.limit;
      renderCount(`${MEMORY_IDS[target]}-count`, $(`${MEMORY_IDS[target]}-content`).value.length, memory.limit);
    }
  } catch (err) {
    // the counters stay as they were; the save itself succeeded
  }
}

async function saveMemory(target) {
  const session = state.session;
  const token = state.dream.token;
  const id = MEMORY_IDS[target];
  $(`${id}-error`).textContent = "";
  $(`${id}-status`).textContent = "";
  beginSave();
  try {
    const memory = await api(dreamUrl(`/memories/${target}`), {
      method: "PUT", body: JSON.stringify({ content: $(`${id}-content`).value }),
    });
    if (!dreamCurrent(session, token)) return false;
    $(`${id}-content`).value = memory.content;
    state.dream.snap[target] = memory.content;
    renderCount(`${id}-count`, memory.chars, memory.limit);
    $(`${id}-status`).textContent = tr("Saved. New chats use it.");
    return true;
  } catch (err) {
    if (dreamCurrent(session, token)) $(`${id}-error`).textContent = err.message;
    return false;
  } finally {
    endSave(token);
  }
}

// ---- dream settings

function dreamScheduleMode() {
  return document.querySelector('input[name="dream-mode"]:checked')?.value ?? "manual";
}

function dreamPickerState() {
  return {
    mode: dreamScheduleMode(), n: numberValue("dream-repeat-n"), unit: $("dream-repeat-unit").value,
    time: $("dream-repeat-time").value,
    weekdays: [...document.querySelectorAll("#dream-weekdays input:checked")].map((box) => Number(box.value)),
    cron: $("dream-cron").value,
    count: numberValue("dream-activity-n"), per: $("dream-activity-unit").value,
  };
}

function setDreamPicker(picker) {
  $(`dream-mode-${picker.mode}`).checked = true;
  setNumberValue($("dream-repeat-n"), picker.n);
  $("dream-repeat-unit").value = picker.unit;
  $("dream-repeat-time").value = picker.time;
  for (const box of document.querySelectorAll("#dream-weekdays input")) box.checked = picker.weekdays.includes(Number(box.value));
  $("dream-cron").value = picker.cron;
  setNumberValue($("dream-activity-n"), picker.count);
  $("dream-activity-unit").value = picker.per;
}

function renderDreamWeekdays() {
  const holder = $("dream-weekdays");
  const chosen = new Set([...holder.querySelectorAll("input:checked")].map((box) => box.value));
  holder.replaceChildren();
  for (const day of [1, 2, 3, 4, 5, 6, 0]) {
    const label = document.createElement("label");
    label.className = "model-filter";
    const box = document.createElement("input");
    box.type = "checkbox";
    box.value = String(day);
    box.checked = chosen.has(box.value);
    const text = document.createElement("span");
    text.textContent = new Intl.DateTimeFormat(uiLanguage(), { weekday: "short" }).format(new Date(2024, 0, 7 + day));  // 2024-01-07 is a Sunday
    label.append(box, text);
    holder.append(label);
  }
}

function syncDreamScheduleInputs() {
  const mode = dreamScheduleMode();
  const picker = dreamPickerState();
  const repeat = mode === "repeat";
  const exact = repeat && picker.n === 1;  // a time of day and weekdays only mean something for "every 1 day/week"
  $("dream-repeat-n").disabled = !repeat;
  $("dream-repeat-unit").disabled = !repeat;
  $("dream-repeat-extra").hidden = !(repeat && picker.n === 1 && picker.unit !== "hours");
  $("dream-weekdays").hidden = !(exact && picker.unit === "weeks");
  $("dream-repeat-time").disabled = !(exact && picker.unit !== "hours");
  $("dream-repeat-time").required = exact && picker.unit === "weeks" && picker.weekdays.length > 0;
  $("dream-cron").disabled = mode !== "cron";
  $("dream-activity-n").disabled = mode !== "activity";
  $("dream-activity-unit").disabled = mode !== "activity";
  $("dream-activity-n").required = mode === "activity";
  $("dream-repeat-n").required = repeat;
  $("dream-cron").required = mode === "cron";
  $("dream-repeat-hint").textContent = !repeat ? "" : picker.unit === "hours" ? tr("Counted from the start of the last dream.")
    : picker.n !== 1 ? tr("Counted from the start of the last dream; a time of day is only offered for every 1 day or week.")
    : picker.unit === "days" ? tr("Optional time of day (local). Empty counts 24 hours from the last dream.")
    : tr("Pick the days and a time (local). With no day chosen it counts 7 days from the last dream.");
  refreshNumberFields();
  scheduleDreamPreview();
}

let dreamPreviewTimer = null;
let dreamPreviewSeq = 0;  // only the newest preview answer is shown
function scheduleDreamPreview() {
  clearTimeout(dreamPreviewTimer);
  dreamPreviewTimer = setTimeout(refreshDreamPreview, 250);
}

async function refreshDreamPreview() {
  const element = $("dream-next-preview");
  const seq = ++dreamPreviewSeq;
  const session = state.session;
  const token = state.dream.token;
  const mode = dreamScheduleMode();
  const picker = dreamPickerState();
  const incomplete = mode === "manual" || mode === "activity" || (mode === "repeat" && (!picker.n || Number.isNaN(picker.n)
    || (picker.n === 1 && picker.unit === "weeks" && picker.weekdays.length > 0 && !picker.time)))
    || (mode === "cron" && !picker.cron.trim()) || !state.dream.agentId;
  if (incomplete) { element.textContent = ""; return; }
  try {
    const body = JSON.stringify({ dream: dreamSettingsBody().dream });
    const result = await api(dreamUrl("/dream/schedule-preview"), { method: "POST", body });
    if (!dreamCurrent(session, token) || seq !== dreamPreviewSeq) return;
    element.textContent = result.next_run ? tr("Next run: {date}.", { date: formatDate(result.next_run) }) : "";
  } catch (err) {
    if (dreamCurrent(session, token) && seq === dreamPreviewSeq) element.textContent = err.message;
  }
}

function fillDreamSettings(settings) {
  const dream = settings.dream;
  setDreamPicker(dreamPickerFromSchedule(dream));
  $("dream-model").value = dream.model ?? "";
  $("dream-effort").value = dream.reasoning_effort ?? "";
  setNumberValue($("dream-max-tokens"), dream.max_tokens);
  setNumberValue($("dream-max-minutes"), dream.max_minutes);
  $("dream-tool-web").checked = dream.tools.includes("web");
  $("dream-tool-folders").checked = dream.tools.includes("folders");
  $("dream-prompt").value = dream.prompt;
  $("dream-prompt").placeholder = settings.default_prompt;
  $("dream-notify").checked = dream.notify_telegram;
  $("dream-delegate").checked = Boolean(dream.delegate);
  $("dream-delegate-model").value = dream.delegate_model ?? "";
  $("dream-model-browse").disabled = !state.user;
  $("dream-delegate-model-browse").disabled = !state.user;
  syncDreamScheduleInputs();
  refreshRows($("dream-form"));
  state.dream.snap.dream = dreamSnapshot();
  updateSavebar();
}

async function loadDreamSettings() {
  const session = state.session;
  const token = state.dream.token;
  $("dream-error").textContent = "";
  try {
    const settings = await api(dreamUrl("/dream/settings"));
    if (!dreamCurrent(session, token)) return;
    state.dream.settings = settings;
    fillDreamSettings(settings);
  } catch (err) {
    if (dreamCurrent(session, token)) $("dream-error").textContent = err.message;
  }
}

function dreamSettingsBody() {
  return {
    dream: {
      ...dreamScheduleFromPicker(dreamPickerState()),
      model: $("dream-model").value.trim() || null,
      reasoning_effort: $("dream-effort").value || null,
      max_tokens: numberValue("dream-max-tokens"),
      max_minutes: numberValue("dream-max-minutes"),
      tools: ["web", "folders"].filter((tool) => $(`dream-tool-${tool}`).checked),
      prompt: $("dream-prompt").value.trim() ? $("dream-prompt").value : "",
      notify_telegram: $("dream-notify").checked,
      delegate: $("dream-delegate").checked,
      delegate_model: $("dream-delegate-model").value.trim() || null,
    },
  };
}

async function saveDreamSettings(event) {
  event?.preventDefault();
  if (state.dream.saving) return false;
  const invalid = firstInvalidNumber($("dream-form"));
  if (invalid) { revealField(invalid); return false; }
  const session = state.session;
  const token = state.dream.token;
  const agentId = state.dream.agentId;
  $("dream-error").textContent = "";
  $("dream-status-text").textContent = "";
  beginSave();
  try {
    const settings = await api(dreamUrl("/dream/settings"), {
      method: "PUT", body: JSON.stringify(dreamSettingsBody()),
    });
    if (!dreamCurrent(session, token)) return false;
    state.dream.settings = settings;
    fillDreamSettings(settings);
    // keep the agent form's copy current, so saving the agent later does not revert these fields
    const agent = state.agentConfigs.find((item) => item.id === agentId);
    if (agent) Object.assign(agent, { dream: settings.dream });
    // the memory limits shown in the Soul & memory tab may have changed: update its counters, never its text
    refreshMemoryLimitCounters();
    $("dream-status-text").textContent = tr("Dream settings saved.");
    await refreshDreamStatus();
    const next = state.dream.status?.schedule.next_run;
    if (dreamCurrent(session, token) && next) {
      $("dream-status-text").textContent += ` ${tr("Next run: {date}.", { date: formatDate(next) })}`;
    }
    return true;
  } catch (err) {
    if (dreamCurrent(session, token)) $("dream-error").textContent = err.message;
    return false;
  } finally {
    endSave(token);
  }
}

// ---- save bar of the Soul & memory and Dream tabs

const SAVEBAR_PANELS = ["soul", "dream"];
const SAVEBAR_SAVES = { soul: saveSoul, memory: () => saveMemory("memory"), user: () => saveMemory("user"), dream: () => saveDreamSettings() };

// the Dream tab compares the body it would send, so a value that is only formatted differently is not a change
function dreamSnapshot() {
  return JSON.stringify(dreamSettingsBody());
}

function savebarValues() {
  return {
    soul: $("soul-content").value, memory: $("memory-content").value, user: $("user-memory-content").value,
    dream: typeof state.dream.snap.dream === "string" ? dreamSnapshot() : null,
  };
}

function savebarPending() {
  return $("agent-editor").hidden ? [] : savebarChanges(state.dream.snap, savebarValues());
}

function beginSave() {
  state.dream.saving += 1;
  updateSavebar();
}

// token: a save that ends after the agent page was reset must not touch the new page's counter
function endSave(token) {
  if (token === state.dream.token) state.dream.saving = Math.max(0, state.dream.saving - 1);
  updateSavebar();
}

function updateSavebar() {
  const changes = savebarPending();
  const count = $("agent-editor").hidden ? 0 : savebarCount(state.dream.snap, savebarValues());
  const saving = state.dream.saving > 0;
  $("agent-savebar-dot").hidden = !changes.length;
  $("agent-savebar-text").textContent = !count ? "" : count === 1
    ? tr("1 unsaved change") : tr("{count} unsaved changes", { count });
  $("agent-savebar-save").disabled = !changes.length || saving;
  $("agent-savebar-discard").disabled = !changes.length || saving;
}

async function saveAllAgentEdits() {
  if (state.dream.saving) return;
  const token = state.dream.token;
  for (const item of savebarPending()) {
    if (token !== state.dream.token) return;
    if (!(await SAVEBAR_SAVES[item]())) break;  // the failed section shows its own error; the rest stays unsaved
  }
  updateSavebar();
  document.querySelector("#agent-panel-soul .error:not(:empty), #dream-form .error:not(:empty)")?.scrollIntoView({ block: "nearest" });
}

// puts the last loaded or saved text back, without asking the server
function discardAgentEdits() {
  const snap = state.dream.snap;
  const changed = savebarPending();
  if (changed.includes("soul")) {
    $("soul-content").value = snap.soul;
    renderCount("soul-count", snap.soul.length, Number($("soul-content").dataset.max || 15000));
    updateSoulDefault();
  }
  for (const target of ["memory", "user"]) {
    if (!changed.includes(target)) continue;
    const id = MEMORY_IDS[target];
    $(`${id}-content`).value = snap[target];
    renderCount(`${id}-count`, snap[target].length, state.dream.memoryLimits[target] ?? 0);
  }
  if (changed.includes("dream") && state.dream.settings) fillDreamSettings(state.dream.settings);
  updateSavebar();
}

// Asks before leaving with unsaved Soul, memory or Dream edits. true: go on (the edits are dropped).
async function confirmLeaveAgentEdits() {
  if (!savebarPending().length) return true;
  const token = state.dream.token;
  const leave = await confirmDialog({
    title: tr("Unsaved changes"), message: tr("You have unsaved changes in this agent. Discard them?"),
    confirmLabel: tr("Discard changes"), cancelLabel: tr("Keep editing"), danger: true,
  });
  if (leave && token === state.dream.token) discardAgentEdits();
  return leave;
}

// ---- status, start and polling

function scheduleText(schedule) {
  if (schedule.every_hours == null && schedule.daily_at == null && schedule.cron == null
    && schedule.every_chats == null && schedule.every_messages == null) return tr("Manual only");
  const plan = schedule.every_chats != null ? tr("Every {count} chats", { count: schedule.every_chats })
    : schedule.every_messages != null ? tr("Every {count} messages", { count: schedule.every_messages })
    : schedule.every_hours != null
    ? tr("Every {hours} h", { hours: schedule.every_hours })
    : schedule.cron != null ? tr("Cron {expr}", { expr: schedule.cron })
    : tr("Daily at {time}", { time: schedule.daily_at });
  return plan;
}

// a dream summary: three lines, then "Show more" opens the whole text in place
function expandableSummary(text) {
  const box = element("span", { className: "dream-last-summary clamped", textContent: text });
  const wrap = element("span", { className: "dream-last-summary-wrap" }, box);
  requestAnimationFrame(() => {
    if (box.scrollHeight <= box.clientHeight + 1) { box.classList.remove("clamped"); return; }
    const more = element("button", { type: "button", className: "link dream-summary-toggle", textContent: tr("Show more") });
    more.addEventListener("click", () => {
      const open = box.classList.toggle("clamped") === false;
      more.textContent = open ? tr("Show less") : tr("Show more");
    });
    wrap.append(more);
  });
  return wrap;
}

function renderDreamStatus(status) {
  const last = status.last_session;
  let lastValue = tr("No dream sessions yet.");
  if (last) {
    const open = element("button", { type: "button", className: "link", textContent: `${sessionDate(last)} · ${dreamStatusLabel(last.status)}` });
    open.addEventListener("click", () => openDreamSession(last.id));
    lastValue = element("span", {}, open);
    const summary = (last.summary ?? "").split(/\s+/).join(" ").trim();
    if (summary) lastValue.append(expandableSummary(summary));
  }
  let running = status.running
    ? tr("Running since {date}", { date: formatDate(status.last_started_at) })
    : tr("Not running");
  if (status.running && status.cancelling) running += ` · ${tr("cancelling…")}`;
  $("dream-status-list").replaceChildren(...descriptionList([
    [tr("State"), element("span", { className: status.running ? "dream-running" : "", textContent: running })],
    [tr("Last session"), lastValue],
    [tr("Schedule"), scheduleText(status.schedule)],
    [tr("Next run"), status.schedule.next_run ? formatDate(status.schedule.next_run) : "—"],
    [tr("Pending chats"), formatCount(status.pending_chats)],
  ]).childNodes);
  $("dream-start").disabled = status.running;
  $("dream-start").textContent = tr(status.running ? "Dream running…" : "Start dream");
  $("dream-cancel").hidden = !status.running;
  $("dream-cancel").disabled = Boolean(status.cancelling);
}

async function refreshDreamStatus() {
  const session = state.session;
  const token = state.dream.token;
  try {
    const status = await api(dreamUrl("/dream/status"), { cache: "no-store" });
    if (!dreamCurrent(session, token)) return;
    $("dream-status-error").textContent = "";
    const wasRunning = state.dream.status?.running;
    state.dream.status = status;
    renderDreamStatus(status);
    if (status.running) startDreamPoll();
    else if (wasRunning) {
      // the session just ended: show its final summary and trace
      stopDreamPoll();
      await refreshDreamSessions();
      if (state.dream.sessionId) await openDreamSession(state.dream.sessionId, { quiet: true });
    }
  } catch (err) {
    if (dreamCurrent(session, token)) $("dream-status-error").textContent = err.message;
  }
}

async function startDream() {
  const session = state.session;
  const token = state.dream.token;
  $("dream-status-error").textContent = "";
  $("dream-start-status").textContent = "";
  $("dream-start").disabled = true;
  try {
    const result = await api(dreamUrl("/dream/start"), { method: "POST" });
    if (!dreamCurrent(session, token)) return;
    $("dream-start-status").textContent = {
      started: tr("Dream session started."),
      started_nothing_pending: tr("Nothing is pending; starting a dream session anyway."),
      already_running: tr("A dream session is already running for this agent."),
    }[result.status] ?? result.status;
    await Promise.all([refreshDreamStatus(), refreshDreamSessions()]);
    // the session's trace file may appear just after the reply: open it once it is listed
    for (let attempt = 0; result.session_id && attempt < 5 && dreamCurrent(session, token); attempt++) {
      if (state.dream.sessions.some((item) => item.id === result.session_id)) {
        if (!state.dream.sessionId) await openDreamSession(result.session_id);
        break;
      }
      await new Promise((resolve) => setTimeout(resolve, 500));
      await refreshDreamSessions();
    }
  } catch (err) {
    if (dreamCurrent(session, token)) {
      $("dream-status-error").textContent = err.message;
      $("dream-start").disabled = false;
    }
  }
}

async function cancelDream() {
  if (!(await confirmDialog({
    title: tr("Cancel dream session"), message: tr("Cancel the running dream session? A tool call in progress finishes first; chats it has not marked reviewed stay pending."),
    confirmLabel: tr("Cancel session"), cancelLabel: tr("Keep running"), danger: true,
  }))) return;
  const session = state.session;
  const token = state.dream.token;
  $("dream-status-error").textContent = "";
  $("dream-cancel").disabled = true;
  try {
    const result = await api(dreamUrl("/dream/cancel"), { method: "POST" });
    if (!dreamCurrent(session, token)) return;
    $("dream-start-status").textContent = result.status === "not_running"
      ? tr("No dream session is running for this agent.")
      : tr("Cancelling the dream session: a running tool call finishes first, then the session stops.");
    await refreshDreamStatus();
  } catch (err) {
    if (dreamCurrent(session, token)) {
      $("dream-status-error").textContent = err.message;
      $("dream-cancel").disabled = false;
    }
  }
}

function startDreamPoll() {
  if (state.dream.poll) return;
  state.dream.poll = setInterval(async () => {
    if ($("agent-panel-sessions").hidden || $("agents-view").hidden) {
      stopDreamPoll();
      return;
    }
    await refreshDreamStatus();
    if (!state.dream.poll) return;
    await refreshDreamSessions();
    const open = state.dream.sessions.find((item) => item.id === state.dream.sessionId);
    if (open?.status === "running") await openDreamSession(open.id, { quiet: true });
  }, DREAM_POLL_MS);
}

function stopDreamPoll() {
  if (state.dream?.poll) clearInterval(state.dream.poll);
  if (state.dream) state.dream.poll = null;
}

// ---- sessions list and detail

async function refreshDreamSessions() {
  const session = state.session;
  const token = state.dream.token;
  try {
    const sessions = await api(dreamUrl("/dream/sessions"), { cache: "no-store" });
    if (!dreamCurrent(session, token)) return;
    state.dream.sessions = sessions;
    renderDreamSessions();
  } catch (err) {
    if (dreamCurrent(session, token)) $("dream-status-error").textContent = err.message;
  }
}

// the sessions as cards, newest first: date, status, trigger, duration, chats reviewed, change counters and the first line of the summary
function renderDreamSessions() {
  const sessions = state.dream.sessions;
  $("dream-sessions-empty").hidden = sessions.length > 0;
  $("dream-sessions").hidden = sessions.length === 0;
  $("dream-sessions").replaceChildren(...sessions.map((item) => {
    const card = element("button", { type: "button", className: `dream-card${item.id === state.dream.sessionId ? " active" : ""}` });
    card.addEventListener("click", () => openDreamSession(item.id));
    const reviewed = item.chats_reviewed?.length ?? 0;
    const line = dreamFirstLine(item.summary) || (item.error ? String(item.error) : "");
    card.append(
      element("span", { className: "dream-card-head" },
        element("span", { className: "dream-card-date", textContent: sessionDate(item) }),
        element("span", { className: `dream-badge ${item.status}`, textContent: dreamStatusLabel(item.status) })),
      dreamPartsLine([
        item.trigger ? dreamTriggerLabel(item.trigger) : "", item.duration_seconds != null ? formatDuration(item.duration_seconds) : "",
        item.chats_reviewed ? tr("{count} chats reviewed", { count: formatCount(reviewed) }) : "",
      ]),
      element("span", { className: "dream-chips" }, ...(item.chats_reviewed ? dreamChips(dreamCountsFromFiles(item.files_changed, item.errors)) : [])),
      line ? element("span", { className: `dream-card-line${item.status === "failed" ? " failed" : ""}`, textContent: line }) : "");
    return card;
  }));
}

function showDreamList() {
  state.dream.sessionId = null;
  $("dream-session-detail").hidden = true;
  $("dream-sessions-view").hidden = false;
  renderDreamSessions();
  setDreamHash(agentHash("sessions"));
}

async function openDreamSession(sessionId, { quiet = false } = {}) {
  const session = state.session;
  const token = state.dream.token;
  if (!quiet) {
    state.dream.sessionId = sessionId;
    state.dream.open = new Set();
    state.dream.cards = new Map();
    state.dream.detailKey = null;
    $("dream-session-body").replaceChildren(element("p", { className: "model-note", textContent: tr("Loading…") }));
    $("dream-sessions-view").hidden = true;
    $("dream-session-detail").hidden = false;
    setDreamHash(agentHash("sessions", sessionId));
  }
  try {
    const detail = await api(dreamUrl(`/dream/sessions/${encodeURIComponent(sessionId)}`), { cache: "no-store" });
    if (!dreamCurrent(session, token) || state.dream.sessionId !== sessionId) return;
    const listed = state.dream.sessions.find((item) => item.id === sessionId);
    // the live poll: draw again only when the trace grew or the status changed, keeping what the person opened and the scroll
    const key = `${detail.events?.length ?? 0}:${detail.summary?.status ?? listed?.status ?? ""}`;
    if (quiet && key === state.dream.detailKey) return;
    state.dream.detailKey = key;
    for (const node of $("dream-session-body").querySelectorAll("details[data-key]")) {
      if (node.open) state.dream.open.add(node.dataset.key); else state.dream.open.delete(node.dataset.key);
    }
    const scroll = $("agents-view").scrollTop;
    $("dream-session-body").replaceChildren(...renderDreamSession(detail, listed?.status));
    if (quiet) $("agents-view").scrollTop = scroll;
  } catch (err) {
    if (dreamCurrent(session, token) && state.dream.sessionId === sessionId) {
      $("dream-session-body").replaceChildren(element("p", { className: "error", textContent: err.message }));
    }
  }
}

const DREAM_ICON_ATTRS = "class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"";
const DREAM_KIND_ICONS = {
  memory: ICONS.brain,
  user: `<svg ${DREAM_ICON_ATTRS}><circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/></svg>`,
  soul: `<svg ${DREAM_ICON_ATTRS}><path d="M12 3l2.4 6.1L21 12l-6.6 2.9L12 21l-2.4-6.1L3 12l6.6-2.9Z"/></svg>`,
  skill: `<svg ${DREAM_ICON_ATTRS}><path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2Z"/><path d="M4 21V5M9 8h6"/></svg>`,
  note: `<svg ${DREAM_ICON_ATTRS}><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8Z"/><path d="M14 3v5h5M9 13h6M9 17h6"/></svg>`,
};
const DREAM_CHANGE_LINES = 14;   // lines of a change shown before "Show all"

function dreamKindLabel(kind) {
  return { memory: "MEMORY.md", user: "USER.md", soul: "SOUL.md", skill: tr("Skill"), note: tr("Note") }[kind];
}

function dreamOpLabel(op) {
  return {
    added: tr("added"), edited: tr("edited"), removed: tr("removed"), replaced: tr("replaced"), created: tr("created"),
    deleted: tr("deleted"), written: tr("written"), appended: tr("appended"), moved: tr("moved"),
  }[op] ?? op;
}

function dreamChipText(kind, count) {
  const one = count === 1;
  return {
    memory: one ? tr("{count} memory edit", { count }) : tr("{count} memory edits", { count }),
    skills: one ? tr("{count} skill", { count }) : tr("{count} skills", { count }),
    soul: one ? tr("{count} SOUL edit", { count }) : tr("{count} SOUL edits", { count }),
    notes: one ? tr("{count} note", { count }) : tr("{count} notes", { count }),
    errors: one ? tr("{count} error", { count }) : tr("{count} errors", { count }),
  }[kind];
}

// the counters as chips (only the ones above zero); "No changes" when a finished session changed nothing
function dreamChips(counts, { emptyText = true } = {}) {
  const kinds = { memory: "memory", skills: "skill", soul: "soul", notes: "note", errors: "error" };
  const chips = Object.entries(kinds).filter(([key]) => counts[key] > 0)
    .map(([key, kind]) => element("span", { className: "dream-chip", textContent: dreamChipText(key, counts[key]) }, ));
  chips.forEach((chip, index) => { chip.dataset.kind = Object.values(kinds).filter((_, i) => counts[Object.keys(kinds)[i]] > 0)[index]; });
  if (!chips.length && emptyText) chips.push(element("span", { className: "dream-chip none", textContent: tr("No changes") }));
  return chips;
}

function dreamPartsLine(parts) {
  return element("div", { className: "dream-meta" }, ...parts.filter(Boolean).map((text) => element("span", { textContent: text })));
}

function dreamBanner(status, summary) {
  const text = {
    failed: () => [tr("Failed"), summary?.error || ""],
    timed_out: () => [tr("Timed out"), tr("The time limit was reached before the session finished; {count} chats are still pending.", { count: formatCount(summary?.pending_after ?? 0) })],
    cancelled: () => [tr("Cancelled"), tr("The session was cancelled before it finished.")],
    interrupted: () => [tr("Interrupted"), tr("This session ended without a summary (the process stopped while it ran).")],
    budget_exhausted: () => [tr("Out of budget"), tr("The token budget ran out before the session finished.")],
    running: () => [tr("Running"), tr("This session is still running; the trace below updates automatically.")],
  }[status]?.();
  if (!text) return null;
  return element("div", { className: `dream-banner ${status}` },
    element("strong", { textContent: text[0] }), text[1] ? element("span", { textContent: text[1] }) : "");
}

function renderDreamSession(detail, listedStatus) {
  const summary = detail.summary;
  const status = summary?.status ?? listedStatus ?? "running";
  const started = summary ?? { id: detail.id };
  const events = detail.events ?? [];
  const begin = events.find((event) => event.type === "session_started");
  const tokens = summary?.tokens;
  const parts = [element("header", { className: "dream-head" },
    element("div", { className: "dream-head-title" },
      element("h4", { textContent: sessionDate(started) }),
      element("span", { className: `dream-badge ${status}`, textContent: dreamStatusLabel(status) })),
    dreamPartsLine([
      dreamTriggerLabel(summary?.trigger ?? begin?.trigger), summary ? formatDuration(summary.duration_seconds) : "",
      summary?.model ?? begin?.model, tokens ? tr("{count} tokens", { count: formatCount(tokens.total) }) : "",
      summary ? tr("{count} steps", { count: formatCount(summary.steps) }) : "",
    ]))];
  const banner = dreamBanner(status, summary);
  if (banner) parts.push(banner);
  if (summary?.summary) parts.push(element("div", { className: "dream-summary" }, markdown(summary.summary)));
  else if (summary) parts.push(element("p", { className: "model-note", textContent: tr("No summary.") }));
  const counts = dreamCounts(events);
  parts.push(element("div", { className: "dream-chips" }, ...dreamChips(counts, { emptyText: Boolean(summary) })));
  if (summary) parts.push(renderDreamDetails(summary));
  const trace = renderTrace(events, summary, counts);
  parts.push(element("div", { className: "dream-layout" }, renderDreamIndex(dreamChangeIndex(events, summary), events, summary, trace), trace));
  return parts;
}

// the left column (a top accordion on a phone): what changed grouped by kind, the counters and the errors; each row jumps to its step
function renderDreamIndex(changes, events, summary, trace) {
  const groups = groupDreamChanges(changes).map((group) => element("section", { className: "dream-group" },
    element("h5", {}, element("span", { className: "dream-change-icon", innerHTML: DREAM_KIND_ICONS[group.kind === "other" ? "note" : group.kind] }),
      element("span", { textContent: dreamIndexKindLabel(group.kind) }), element("span", { className: "dream-count", textContent: String(group.items.length) })),
    element("ul", {}, ...group.items.map((found) => {
      const entry = element("button", { type: "button", className: "dream-entry", title: found.path, disabled: found.step == null },
        element("span", { className: "dream-entry-name", textContent: found.target }),
        element("span", { className: "dream-entry-op", textContent: dreamOpLabel(found.op) }),
        element("span", { className: "dream-entry-step", textContent: found.step == null ? "" : tr("Step {step}", { step: found.step }) }));
      entry.addEventListener("click", () => trace.jumpTo?.(found.step, found.callId));
      return element("li", {}, entry);
    }))));
  groups.forEach((node, index) => { node.dataset.kind = groupDreamChanges(changes)[index].kind; });
  const errors = dreamErrors(events);
  const stepCount = new Set(events.filter((event) => event.step != null && event.type === "usage").map((event) => event.step)).size;
  const counters = element("dl", { className: "dream-counters" },
    element("dt", { textContent: tr("Steps") }), element("dd", { textContent: formatCount(summary?.steps ?? stepCount) }),
    element("dt", { textContent: tr("Tool calls") }), element("dd", { textContent: formatCount(summary?.tool_calls ?? events.filter((event) => event.type === "tool_call").length) }),
    element("dt", { textContent: tr("Errors") }), element("dd", { className: errors.length ? "has-errors" : "", textContent: formatCount(errors.length) }));
  const errorList = errors.length ? element("ul", { className: "dream-errors" }, ...errors.map((found) => {
    const row = element("button", { type: "button", className: "dream-error-link", disabled: found.step == null },
      element("strong", { textContent: found.step == null ? "" : `${tr("Step {step}", { step: found.step })} ` }), `${found.name ? `${found.name}: ` : ""}${found.message}`);
    row.addEventListener("click", () => trace.jumpTo?.(found.step, null));
    return element("li", {}, row);
  })) : null;
  const body = element("div", { className: "dream-index-body" },
    ...(groups.length ? groups : [element("p", { className: "model-note", textContent: tr("Nothing was changed.") })]), counters, ...(errorList ? [errorList] : []));
  // always open on a wide screen; an accordion above the steps on a phone
  const wide = dreamIndexLayout.wide();
  const box = element("details", { className: "dream-index-box" }, element("summary", { textContent: tr("What changed ({count})", { count: formatCount(changes.length) }) }), body);
  const sync = () => { box.open = wide.matches || state.dream.open.has("index"); };
  sync();
  box.querySelector("summary").addEventListener("click", (event) => { if (wide.matches) event.preventDefault(); });  // wide: the column only folds sideways
  box.addEventListener("toggle", () => { if (!wide.matches) { if (box.open) state.dream.open.add("index"); else state.dream.open.delete("index"); } });
  dreamIndexLayout.onWideChange(sync);
  const aside = element("div", { className: "dream-index" }, box);  // not <aside>: the app styles every aside as its sidebar drawer
  // wide screen only: fold the column sideways into a thin rail (the choice is remembered)
  const toggle = element("button", { type: "button", className: "dream-index-toggle",
    innerHTML: "<svg class=\"icon\" viewBox=\"0 0 24 24\" aria-hidden=\"true\" focusable=\"false\"><path d=\"m15 6-6 6 6 6\"/></svg>" },
    element("span", { className: "dream-index-badge", textContent: formatCount(changes.length) }));
  const applyFold = () => {
    const folded = dreamIndexFolded();
    aside.dataset.folded = String(folded);
    const label = tr(folded ? "Expand changes panel" : "Collapse changes panel");
    toggle.title = label;
    toggle.setAttribute("aria-label", label);
    toggle.setAttribute("aria-expanded", String(!folded));
  };
  toggle.addEventListener("click", () => { localStorage.setItem("dreamIndexFolded", String(!dreamIndexFolded())); applyFold(); });
  applyFold();
  aside.prepend(toggle);
  // the page scrolls inside the agent editor, not the window: the column may be as tall as that scroller (minus its sticky offset)
  requestAnimationFrame(() => {
    const scroller = aside.closest(".agent-main") ?? $("agents-view");
    if (!scroller || typeof ResizeObserver === "undefined") return;
    // the settings search bar sticks to the top of the same scroller: stay below it
    const fit = () => {
      const top = scroller.querySelector(":scope > .settings-search")?.offsetHeight ?? 0;
      scroller.style.setProperty("--dream-top", `${top}px`);
      aside.style.setProperty("--dream-index-max", `${Math.max(160, scroller.clientHeight - top - 16)}px`);
    };
    fit();
    dreamIndexLayout.observe(scroller, fit);
  });
  return aside;
}

// One media query and one resize observer serve every redraw of the dream view (the last drawn index is the one they drive)
const dreamIndexLayout = {
  _wide: null, _sync: null, _observer: null, _fit: null,
  wide() {
    if (!this._wide) {
      this._wide = globalThis.matchMedia("(min-width: 901px)");
      this._wide.addEventListener?.("change", () => this._sync?.());
    }
    return this._wide;
  },
  onWideChange(sync) { this._sync = sync; },
  observe(scroller, fit) {
    this._fit = fit;
    if (!this._observer) this._observer = new ResizeObserver(() => this._fit?.());
    this._observer.disconnect();
    this._observer.observe(scroller);
  },
};

const dreamIndexFolded = () => localStorage.getItem("dreamIndexFolded") === "true";

function dreamIndexKindLabel(kind) {
  return { memory: tr("Memory"), user: tr("User profile"), soul: tr("SOUL"), skill: tr("Skills"), note: tr("Palace notes"), other: tr("Other files") }[kind];
}

// the old two-column list of facts, folded: limits, timings, pending chats before and after, chats reviewed
function renderDreamDetails(summary) {
  const tokens = summary.tokens ?? {};
  const details = element("details", { className: "dream-details" }, element("summary", { textContent: tr("Details") }));
  details.dataset.key = "details";
  details.open = state.dream.open.has("details");
  details.append(descriptionList([
    [tr("Tool calls"), `${formatCount(summary.tool_calls)} (${tr("{count} failed", { count: formatCount(summary.errors) })})`],
    [tr("Tokens"), tr("{total} (input {input}, output {output})", {
      total: formatCount(tokens.total), input: formatCount(tokens.input), output: formatCount(tokens.output),
    })],
    [tr("Pending chats"), tr("{before} before, {after} after", {
      before: formatCount(summary.pending_before), after: formatCount(summary.pending_after),
    })],
    [tr("Chats reviewed"), summary.chats_reviewed?.length ? summary.chats_reviewed.join(", ") : "—"],
    ...(summary.timing ? [
      [tr("Time limit"), tr("{minutes} min, deadline {date}", {
        minutes: formatCount(summary.timing.max_minutes), date: formatDate(summary.timing.deadline_at),
      })],
      [tr("Wrap-up warning"), summary.timing.warning_at ? formatDate(summary.timing.warning_at) : "—"],
      [tr("Stop requested"), summary.timing.stop_requested_at ? formatDate(summary.timing.stop_requested_at) : "—"],
      [tr("Closed"), formatDate(summary.timing.closed_at)],
    ] : []),
  ]), element("h5", { textContent: tr("Files changed") }), renderFilesChanged(summary));
  return details;
}

function renderFilesChanged(summary) {
  const files = summary.files_changed ?? [];
  if (!files.length) return element("p", { className: "model-note", textContent: tr("No files changed.") });
  const changes = { created: tr("created"), modified: tr("modified"), deleted: tr("deleted") };
  const list = element("div", { className: "dream-files" });
  for (const file of files) {
    const diff = summary.diffs?.[file.path];
    const label = [element("code", { textContent: file.path }), ` · ${changes[file.change] ?? file.change}`];
    if (diff) {
      const item = element("details", { className: "dream-file" }, element("summary", {}, ...label), renderDiff(diff));
      item.dataset.key = `file:${file.path}`;
      item.open = state.dream.open.has(item.dataset.key);
      list.append(item);
    } else {
      list.append(element("div", { className: "dream-file" }, ...label));
    }
  }
  return list;
}

function renderDiff(diff) {
  const pre = element("pre", { className: "diff" });
  for (const line of diff.replace(/\n$/, "").split("\n")) {
    let kind = "";
    if (line.startsWith("+++") || line.startsWith("---")) kind = "diff-file";
    else if (line.startsWith("@@")) kind = "diff-hunk";
    else if (line.startsWith("+")) kind = "diff-add";
    else if (line.startsWith("-")) kind = "diff-del";
    pre.append(element("span", { className: kind, textContent: `${line}\n` }));
  }
  return pre;
}

// a <pre> cut to TRACE_RESULT_CHARS, with a button that shows the rest
function expandablePre(text) {
  const pre = element("pre", { textContent: text.length > TRACE_RESULT_CHARS ? `${text.slice(0, TRACE_RESULT_CHARS)}…` : text });
  if (text.length <= TRACE_RESULT_CHARS) return [pre];
  const more = element("button", { type: "button", className: "link", textContent: tr("Show all ({count} characters)", { count: formatCount(text.length) }) });
  more.addEventListener("click", () => {
    pre.textContent = text;
    more.remove();
  });
  return [pre, more];
}

// the lines of a unified diff as +/- lines (file headers and hunk marks left out)
function dreamDiffLines(diff) {
  return String(diff).replace(/\n$/, "").split("\n").filter((line) => !/^(\+\+\+|---|@@)/.test(line))
    .map((line) => ({ sign: line[0] === "+" ? "+" : line[0] === "-" ? "-" : " ", text: line.slice(1) }));
}

// whether change cards open by default (the toolbar toggle; collapsed unless the person chose otherwise)
const dreamExpandDefault = () => localStorage.getItem("dreamChangesExpanded") === "true";

function setDreamCard(card, open) {
  card.classList.toggle("open", open);
  card.querySelector(".dream-change-head")?.setAttribute("aria-expanded", String(open));
  state.dream.cards.set(card.dataset.key, open);
}

// a change to the agent's own files or the notes: one row (coloured edge, kind, target, +N -M, outcome) that opens to the text as +/- lines
function renderChangeCard(call, result, change, diff) {
  const failed = Boolean(result?.error);
  const card = element("div", { className: `dream-change${failed ? " failed" : ""}${result ? "" : " pending"}` });
  card.dataset.kind = change.kind;
  card.dataset.key = `c:${call.id}`;
  card.dataset.call = call.id;
  const ops = [...new Set(change.ops.map((item) => item.op))];
  const groups = diff ? [{ op: "", lines: dreamDiffLines(diff) }] : dreamChangeLines(change);
  const lines = groups.flatMap((group) => group.lines);
  const stat = dreamLineStats(lines);
  const head = element("button", { type: "button", className: "dream-change-head" },
    element("span", { className: "dream-change-icon", innerHTML: DREAM_KIND_ICONS[change.kind] }),
    element("span", { className: "dream-change-kind", textContent: dreamKindLabel(change.kind) }),
    change.kind === "memory" || change.kind === "user" || change.kind === "soul" ? "" : element("code", { textContent: change.target }),
    ...ops.map((op) => element("span", { className: "dream-op", textContent: dreamOpLabel(op) })),
    element("span", { className: "dream-change-stat" },
      stat.add ? element("span", { className: "add", textContent: `+${stat.add}` }) : "",
      stat.del ? element("span", { className: "del", textContent: `\u2212${stat.del}` }) : ""),
    element("span", { className: "dream-change-mark", textContent: !result ? "\u2026" : failed ? "\u2717" : "\u2713",
      title: failed ? tr("Failed") : "" }));
  head.addEventListener("click", () => setDreamCard(card, !card.classList.contains("open")));
  card.append(head);
  const body = element("div", { className: "dream-lines" });
  const draw = (all) => {
    body.replaceChildren(...lines.slice(0, all ? lines.length : DREAM_CHANGE_LINES).map((line) => element("div", {
      className: `dream-line ${line.sign === "+" ? "add" : line.sign === "-" ? "del" : "ctx"}` },
      element("span", { className: "dream-sign", textContent: line.sign }), element("span", { textContent: line.text }))));
    if (!all && lines.length > DREAM_CHANGE_LINES) {
      const more = element("button", { type: "button", className: "link", textContent: tr("Show all ({count} lines)", { count: lines.length }) });
      more.addEventListener("click", () => draw(true));
      body.append(more);
    }
  };
  draw(false);
  if (change.kind === "memory" || change.kind === "user" || change.kind === "soul") body.dataset.op = ops.join(" ");
  card.append(body);
  if (failed) card.append(element("div", { className: "dream-change-error", textContent: result.result ?? "" }));  // visible even when collapsed
  setDreamCard(card, state.dream.cards.get(card.dataset.key) ?? dreamExpandDefault());
  return card;
}

// one other tool call as a row: icon, name, what it is about and the outcome; opens to the arguments and result
function renderToolRow(call, result) {
  const failed = Boolean(result?.error);
  const mcp = mcpToolParts(call.name);
  const row = element("details", { className: `action trace-row${failed ? " failed" : ""}` },
    element("summary", {},
      element("span", { className: "trace-row-icon", innerHTML: call.name.startsWith("dream_") ? ICONS.queue : ICONS.open }),
      ...(mcp ? [element("span", { className: "action-mcp", textContent: mcp.server })] : []),
      element("span", { className: "action-name", textContent: mcp?.tool ?? call.name }),
      element("span", { className: "action-args", textContent: dreamToolSummary(call.name, call.arguments) }),
      element("span", { className: "trace-row-mark", textContent: !result ? "…" : failed ? "\u2717" : "\u2713" })),
    element("div", { className: "trace-tool-label", textContent: tr("Arguments") }),
    ...expandablePre(JSON.stringify(call.arguments ?? {}, null, 2)),
    ...(result ? [element("div", { className: "trace-tool-label", textContent: failed ? tr("Failed") : tr("Result") }),
      ...expandablePre(result.result ?? "")] : []));
  row.dataset.key = `t:${call.id}`;
  row.open = state.dream.open.has(row.dataset.key);
  return row;
}

// reasoning text cut to three lines, with a button that shows it all (when it is longer)
function renderReasoning(text, key) {
  const box = element("div", { className: "trace-reasoning-text clamped", textContent: text });
  const wrap = element("div", { className: "trace-reasoning" }, element("div", { className: "trace-tool-label", textContent: tr("Reasoning") }), box);
  if (state.dream.open.has(key)) box.classList.remove("clamped");
  requestAnimationFrame(() => {
    const open = state.dream.open.has(key);
    if (!open && box.scrollHeight <= box.clientHeight + 1) { box.classList.remove("clamped"); return; }
    const more = element("button", { type: "button", className: "link dream-summary-toggle", textContent: open ? tr("Show less") : tr("Show more") });
    more.addEventListener("click", () => {
      const nowOpen = box.classList.toggle("clamped") === false;
      if (nowOpen) state.dream.open.add(key); else state.dream.open.delete(key);
      more.textContent = nowOpen ? tr("Show less") : tr("Show more");
    });
    wrap.append(more);
  });
  return wrap;
}

// events grouped as the trace shows them: one item per model step (usage, reasoning, reply, tool calls) and one per notice
function dreamTraceItems(events) {
  const items = [];
  let step = null;
  for (const event of events) {
    if (event.type === "tool_result") continue;  // shown inside its call
    if (event.step != null && ["usage", "reasoning", "assistant", "tool_call"].includes(event.type)) {
      if (!step || step.step !== event.step) {
        step = { step: event.step, usage: null, reasoning: [], assistant: [], calls: [] };
        items.push(step);
      }
      if (event.type === "usage") step.usage = event;
      else if (event.type === "reasoning") step.reasoning.push(event);
      else if (event.type === "assistant") step.assistant.push(event);
      else step.calls.push(event);
      continue;
    }
    step = null;
    items.push({ event });
  }
  return items;
}

function renderDreamStep(item, results, ctx) {
  const card = element("div", { className: "dream-step-card" });
  const time = item.usage?.ts ? formatDate(item.usage.ts).slice(11) : "";
  card.append(element("header", { className: "trace-card-head" },
    element("span", { textContent: tr("Step {step}", { step: item.step }) }),
    item.usage ? element("span", { className: "trace-card-meta", textContent: `${time ? `${time} · ` : ""}${tr("in {input} · out {output} tokens", {
      input: formatCount(item.usage.input_tokens), output: formatCount(item.usage.output_tokens) })}` }) : ""));
  for (const event of item.reasoning) if (event.text) card.append(renderReasoning(event.text, `r:${item.step}`));
  for (const event of item.assistant) if (event.text) card.append(element("div", { className: "trace-assistant" }, markdown(event.text)));
  let hasChange = false;
  let hasError = false;
  for (const call of item.calls) {
    const result = results.get(call.id);
    const change = classifyDreamTool(call.name, call.arguments);
    if (result?.error) hasError = true;
    if (change) {
      hasChange = true;
      // the session diff of a file this call alone changed; memory entries are shown from the arguments (their file diff is one long line)
      const diff = ["soul", "skill"].includes(change.kind) && ctx.paths.get(change.path) === 1 && !result?.error ? ctx.diffs?.[change.path] : null;
      const node = renderChangeCard(call, result, change, diff);
      node.classList.add("trace-item", "is-change");
      if (result?.error) node.classList.add("is-error");
      card.append(node);
    } else {
      const node = renderToolRow(call, result);
      node.classList.add("trace-item");
      if (result?.error) node.classList.add("is-error");
      card.append(node);
    }
  }
  const section = element("section", { className: `dream-step${hasChange ? " has-change" : ""}${hasError ? " has-error" : ""}` },
    element("div", { className: "dream-step-node", textContent: String(item.step) }), card);
  section.dataset.step = String(item.step);
  return section;
}

// the dream trace as a vertical timeline: a sticky filter bar, then one card per model step
function renderTrace(events, summary, counts) {
  const trace = element("div", { className: "dream-trace" });
  if (!events?.length) {
    trace.append(element("p", { className: "model-note", textContent: tr("The trace is empty.") }));
    return trace;
  }
  const results = new Map(events.filter((event) => event.type === "tool_result").map((event) => [event.id, event]));
  const paths = new Map();
  for (const event of events) {
    if (event.type !== "tool_call" || results.get(event.id)?.error) continue;
    const change = classifyDreamTool(event.name, event.arguments);
    if (change) paths.set(change.path, (paths.get(change.path) ?? 0) + 1);
  }
  const ctx = { paths, diffs: summary?.diffs };
  const timeline = element("div", { className: "dream-timeline" });
  const items = dreamTraceItems(events);
  let changes = 0;
  for (const item of items) {
    if (item.step != null) {
      const node = renderDreamStep(item, results, ctx);
      changes += node.querySelectorAll(".is-change").length;
      timeline.append(node);
    } else {
      const node = renderTraceEvent(item.event);
      node.classList.add("dream-notice");
      if (item.event.type === "error" || item.event.type === "session_finished" && item.event.error) node.classList.add("has-error");
      timeline.append(node);
    }
  }
  const empty = element("p", { className: "model-note dream-filter-empty", hidden: true });
  const buttons = new Map();
  const bar = element("div", { className: "dream-filter" });
  bar.setAttribute("role", "toolbar");
  bar.setAttribute("aria-label", tr("Filter the trace"));
  const apply = (filter) => {
    state.dream.filter = filter;
    trace.dataset.filter = filter;
    for (const [key, button] of buttons) button.setAttribute("aria-pressed", String(key === filter));
    const none = filter === "changes" ? changes === 0 : filter === "errors" ? counts.errors === 0 && !timeline.querySelector(".has-error") : false;
    empty.hidden = !none;
    empty.textContent = filter === "changes" ? tr("This session changed nothing.") : tr("No errors in this session.");
  };
  const group = element("div", { className: "dream-filter-group" });
  for (const [key, label] of [["all", tr("All")], ["changes", tr("Changes only")], ["errors", tr("Errors")]]) {
    const button = element("button", { type: "button", textContent: label });
    button.addEventListener("click", () => apply(key));
    buttons.set(key, button);
    group.append(button);
  }
  const jump = (direction) => {
    const cards = [...timeline.querySelectorAll(".dream-change")].filter((node) => node.offsetParent);
    if (!cards.length) return;
    const edge = bar.getBoundingClientRect().bottom + 16;
    const target = direction > 0
      ? cards.find((node) => node.getBoundingClientRect().top > edge + 4)
      : [...cards].reverse().find((node) => node.getBoundingClientRect().top < edge - 4);
    if (!target) return;
    setDreamCard(target, true);
    target.style.scrollMarginTop = `${bar.offsetHeight + 12 + (parseFloat(getComputedStyle(bar).top) || 0)}px`;
    target.scrollIntoView({ block: "start", behavior: "smooth" });
    target.classList.remove("flash");
    void target.offsetWidth;
    target.classList.add("flash");
  };
  const toggle = element("button", { type: "button", className: "dream-expand" });
  const syncToggle = () => {
    const all = state.dream.expandAll ?? dreamExpandDefault();
    toggle.textContent = all ? tr("Collapse all") : tr("Expand all");
    toggle.setAttribute("aria-pressed", String(all));
  };
  toggle.addEventListener("click", () => {
    const next = !(state.dream.expandAll ?? dreamExpandDefault());
    state.dream.expandAll = next;
    localStorage.setItem("dreamChangesExpanded", String(next));
    for (const card of timeline.querySelectorAll(".dream-change")) setDreamCard(card, next);
    syncToggle();
  });
  syncToggle();
  const nav = element("div", { className: "dream-filter-nav" });
  for (const [direction, label, arrow] of [[-1, tr("Previous change"), "\u2191"], [1, tr("Next change"), "\u2193"]]) {
    const button = element("button", { type: "button", title: label, className: "dream-jump" },
      element("span", { textContent: arrow }), element("span", { className: "dream-jump-label", textContent: label }));
    button.setAttribute("aria-label", label);
    button.addEventListener("click", () => jump(direction));
    nav.append(button);
  }
  nav.prepend(toggle);
  bar.append(group, nav);
  trace.append(bar, empty, timeline);
  apply(state.dream.filter ?? "all");
  // the index jumps here: show the step (the "errors" filter would hide a step without errors), open the change, scroll and flash
  trace.jumpTo = (step, callId) => {
    const target = (callId && timeline.querySelector(`[data-call="${CSS.escape(callId)}"]`)) || timeline.querySelector(`[data-step="${CSS.escape(String(step))}"]`);
    if (!target) return;
    if (target.matches(".dream-change")) setDreamCard(target, true);
    if (state.dream.filter === "errors" && !target.closest(".dream-step.has-error")) apply("all");
    target.style.scrollMarginTop = `${bar.offsetHeight + 12 + (parseFloat(getComputedStyle(bar).top) || 0)}px`;
    target.scrollIntoView({ block: "start", behavior: "smooth" });
    target.classList.remove("flash");
    void target.offsetWidth;
    target.classList.add("flash");
  };
  return trace;
}

function renderTraceEvent(event) {
  const time = event.ts ? formatDate(event.ts).slice(11) : "";
  const note = (text) => element("div", { className: "trace-note", textContent: time ? `${time} · ${text}` : text });
  switch (event.type) {
    case "session_started":
      return note(tr("Session started ({trigger}) with {model}; {pending} pending chats; limits {tokens} tokens, {minutes} min.", {
        trigger: dreamTriggerLabel(event.trigger), model: event.model ?? "—", pending: formatCount(event.pending),
        tokens: event.max_tokens ? formatCount(event.max_tokens) : "∞", minutes: formatCount(event.max_minutes),
      }));
    case "usage":
      return note(tr("Tokens: input {input}, output {output}", {
        input: formatCount(event.input_tokens), output: formatCount(event.output_tokens),
      }));
    case "reasoning":
      return element("div", { className: "trace-reasoning" },
        element("div", { className: "trace-tool-label", textContent: tr("Reasoning") }),
        element("div", { className: "trace-reasoning-text", textContent: event.text ?? "" }));
    case "assistant":
      return element("div", { className: "trace-assistant" }, markdown(event.text));
    case "compaction_warning":
      return element("div", { className: "trace-stop" },
        element("div", { textContent: `${time ? `${time} · ` : ""}${tr("Context {percent}% full: the agent was told to save before compaction", {
          percent: formatCount(Math.round((event.context_tokens ?? 0) * 100 / (event.window || 1))) })}` }));
    case "compacted":
      return element("div", { className: "trace-stop" + (event.error ? " failed" : "") },
        element("div", { textContent: `${time ? `${time} · ` : ""}${tr("Context compacted: {before} → {after} tokens", {
          before: formatCount(event.tokens_before), after: formatCount(event.tokens_after) })}${event.error ? ` (${event.error})` : ""}` }));
    case "delegate_started":
      return note(tr("Workers started ({model}) for: {chats}", { model: event.model ?? "—", chats: (event.chats ?? []).join(", ") }));
    case "delegate_finished":
      return note(tr("Worker for {chat}: {state}, {steps} model calls, {tokens} tokens", {
        chat: event.chat_id, steps: formatCount(event.worker_steps), tokens: formatCount(event.tokens),
        state: event.finished ? tr("read to the end") : (event.error || tr("stopped early")),
      }));
    case "tool_call":
      return element("div", { className: "trace-call" },
        element("div", { className: "trace-call-name", textContent: `→ ${event.name}` }),
        ...expandablePre(JSON.stringify(event.arguments ?? {}, null, 2)));
    case "tool_result":
      return element("details", { className: `action trace-result${event.error ? " failed" : ""}` },
        element("summary", { textContent: `${event.error ? tr("Failed") : tr("Result")} · ${event.name} · ${tr("{count} characters", { count: formatCount((event.result ?? "").length) })}` }),
        ...expandablePre(event.result ?? ""));
    case "wrap_up_warning":
      return element("div", { className: "trace-stop" },
        element("div", { textContent: `${time ? `${time} · ` : ""}${tr("Wrap-up warning sent to the agent")}` }),
        ...expandablePre(event.text ?? ""));
    case "continue_nudge":
      return element("div", { className: "trace-stop" },
        element("div", { textContent: `${time ? `${time} · ` : ""}${tr("The agent replied without tool calls: told to go on or call dream_finish")}` }),
        ...expandablePre(event.text ?? ""));
    case "finish_requested":
      return note(tr("The agent ended the session with dream_finish"));
    case "idle_closed":
      return element("div", { className: "trace-stop", textContent: `${time ? `${time} · ` : ""}${tr("Closed: the agent replied {count} times in a row without tool calls and never called dream_finish.", { count: formatCount(event.replies) })}` });
    case "force_closed":
      return element("div", { className: "trace-stop", textContent: `${time ? `${time} · ` : ""}${{
        timed_out: tr("Time limit reached"), cancelled: tr("Cancel requested"),
      }[event.reason] ?? event.reason}: ${event.aborted_model_call
        ? tr("the model call in flight was aborted and its reply discarded.")
        : event.skipped_tool_calls
          ? tr("{count} remaining tool calls were skipped.", { count: formatCount(event.skipped_tool_calls) })
          : tr("the session was closed before the next model call.")}` });
    case "error":
      return element("div", { className: "trace-error error", textContent: `\u26A0 ${event.message ?? event.error ?? ""}` });
    case "session_finished":
      return note(tr("Session finished: {status}", { status: dreamStatusLabel(event.status) }) + (event.error ? ` — ${event.error}` : ""));
    default:
      return element("pre", { className: "trace-note", textContent: JSON.stringify(event, null, 2) });
  }
}

// ---- deep links: #agents/<agent id>[/soul|/dream|/dreams[/<session id>]]

// the link the page was opened with; kept until a login shows the app
let pendingRoute = location.hash;
const AGENT_ROUTE = /^#agents(?:\/([^/]+)(?:\/(soul|dream|dreams)(?:\/([^/]+))?)?)?$/;

async function routeFromHash(hash = location.hash) {
  const match = AGENT_ROUTE.exec(hash);
  if (!match || !state.user) return false;
  await showTab("agents");
  const agentId = match[1] && decodeURIComponent(match[1]);
  if (!agentId || !state.agentConfigs.some((agent) => agent.id === agentId)) return true;
  if (!(await openAgent(agentId))) {
    setDreamHash(agentHash(currentAgentPanel()));  // keep the address of the page that stays open
    return true;
  }
  const panel = { soul: "soul", dream: "dream", dreams: "sessions" }[match[2]] ?? "basic";
  await showAgentPanel(panel);
  if (match[3]) await openDreamSession(decodeURIComponent(match[3]));
  return true;
}

globalThis.addEventListener("hashchange", () => routeFromHash());

$("soul-content").addEventListener("input", () => {
  renderCount("soul-count", $("soul-content").value.length, Number($("soul-content").dataset.max || 15000));
});
$("agent-savebar-save").addEventListener("click", saveAllAgentEdits);
$("agent-savebar-discard").addEventListener("click", discardAgentEdits);
// any edit of the three files or of the Dream form moves the unsaved count
for (const id of ["soul-content", "memory-content", "user-memory-content"]) $(id).addEventListener("input", updateSavebar);
for (const type of ["input", "change"]) $("dream-form").addEventListener(type, updateSavebar);
globalThis.addEventListener("beforeunload", (event) => {
  if (!state.user || !savebarPending().length) return;
  event.preventDefault();
  event.returnValue = "";
});
$("soul-default").addEventListener("click", () => {
  $("soul-content").value = state.defaultSoul;
  renderCount("soul-count", state.defaultSoul.length, Number($("soul-content").dataset.max) || state.defaultSoul.length);
  updateSoulDefault();
  $("soul-status").textContent = tr("Template inserted. Save to apply it.");
});
$("soul-content").addEventListener("input", updateSoulDefault);
$("soul-version-close").addEventListener("click", () => { $("soul-version").hidden = true; });
for (const [target, id] of Object.entries(MEMORY_IDS)) {
  $(`${id}-content`).addEventListener("input", () => {
    renderCount(`${id}-count`, $(`${id}-content`).value.length, state.dream.memoryLimits[target] ?? 0);
  });
}
for (const radio of document.querySelectorAll('input[name="dream-mode"]')) {
  radio.addEventListener("change", syncDreamScheduleInputs);
}
// touching a schedule field selects that schedule
$("dream-repeat-block").addEventListener("input", () => {
  if (!$("dream-mode-repeat").checked) $("dream-mode-repeat").checked = true;
  syncDreamScheduleInputs();
});
$("dream-repeat-block").addEventListener("change", () => {
  if (!$("dream-mode-repeat").checked) $("dream-mode-repeat").checked = true;
  syncDreamScheduleInputs();
});
for (const type of ["input", "change"]) {
  $("dream-activity-block").addEventListener(type, () => {
    if (!$("dream-mode-activity").checked) $("dream-mode-activity").checked = true;
    syncDreamScheduleInputs();
  });
}
$("dream-cron").addEventListener("input", () => {
  if (!$("dream-mode-cron").checked) $("dream-mode-cron").checked = true;
  syncDreamScheduleInputs();
});
renderDreamWeekdays();
$("dream-prompt-copy").addEventListener("click", async () => {
  if ($("dream-prompt").value.trim() && !(await confirmDialog({
    title: tr("Replace prompt"), message: tr("Replace the current prompt with the default one?"), confirmLabel: tr("Replace prompt"), danger: true,
  }))) return;
  $("dream-prompt").value = state.dream.settings?.default_prompt ?? "";
});
$("dream-prompt-reset").addEventListener("click", async () => {
  if ($("dream-prompt").value.trim() && !(await confirmDialog({
    title: tr("Clear prompt"), message: tr("Clear the custom prompt and use the default one? Save to apply."), confirmLabel: tr("Clear prompt"), danger: true,
  }))) return;
  $("dream-prompt").value = "";
});
$("dream-model-browse").addEventListener("click", () => openModelPicker("dream-llm"));
$("dream-delegate-model-browse").addEventListener("click", () => openModelPicker("dream-worker-llm"));
$("agent-model-browse").addEventListener("click", () => openModelPicker("agent-llm"));
$("agent-delegation-model-browse").addEventListener("click", () => openModelPicker("agent-worker-llm"));
$("dream-form").addEventListener("submit", saveDreamSettings);
$("dream-start").addEventListener("click", startDream);
$("dream-cancel").addEventListener("click", cancelDream);
$("dream-session-back").addEventListener("click", showDreamList);

resetDream();

// ------------------------------------------------------------------ setting rows: defaults and reset

setupNumberFields();

// user settings (defaults come from GET /api/preferences > defaults)
checkboxRow("settings-thinking", () => prefDefault("show_thinking"));
checkboxRow("settings-agent-avatar", () => prefDefault("show_agent_avatar"));
checkboxRow("settings-auto-fold", () => prefDefault("auto_fold_steps"));
checkboxRow("settings-voice-early", () => prefDefault("early_voice_transcription"));
registerRow("settings-theme", {
  getDefault: () => prefDefault("theme"), describe: (value) => optionText("settings-theme", value),
  read: () => $("settings-theme").value, write: (value) => { $("settings-theme").value = value; applyTheme(value); },
});
for (const [id, key] of [["settings-date-order", "date_order"], ["settings-time-format", "time_format"]]) {
  registerRow(id, {
    getDefault: () => prefDefault(key), describe: (value) => optionText(id, value),
    read: () => $(id).value, write: (value) => { $(id).value = value; applyTimeStyle({ date_order: $("settings-date-order").value, time_format: $("settings-time-format").value }); },
  });
}
registerRow("settings-language", {
  getDefault: () => prefDefault("language"), describe: (value) => optionText("settings-language", value),
  read: () => $("settings-language").value || undefined, write: (value) => { $("settings-language").value = value; },
});
registerRow("settings-stt-language", {
  getDefault: () => prefDefault("stt_language") ?? null, describe: (value) => (value ? optionText("settings-stt-language", value) : tr("Auto-detect")),
  read: () => $("settings-stt-language").value || null, write: (value) => { fillSttLanguage(value); },
});
registerRow("settings-stt-prompt", {
  getDefault: () => prefDefault("stt_prompt") ?? "", describe: (value) => (value ? String(value).slice(0, 80) : tr("none")),
  read: () => $("settings-stt-prompt").value.trim(), write: (value) => { $("settings-stt-prompt").value = value ?? ""; updateSttPromptCount(); },
});
numberRow("settings-paste-chars", () => state.preferences?.defaults?.paste_as_file_chars, () => "", { zeroText: () => tr("off") });
numberRow("settings-paste-lines", () => state.preferences?.defaults?.paste_as_file_lines, () => "", { zeroText: () => tr("off") });
numberRow("settings-assoc-max", () => state.preferences?.defaults?.associative_max_matches, () => "");
numberRow("settings-compaction-trigger", () => state.preferences?.defaults?.compaction_trigger_percent, () => "");
numberRow("settings-assoc-palace", () => state.preferences?.defaults?.associative_palace_slots, () => "");
registerRow("settings-approval-mode", {
  getDefault: () => prefDefault("approval_mode"), describe: (value) => optionText("settings-approval-mode", value),
  read: () => $("settings-approval-mode").value, write: (value) => { $("settings-approval-mode").value = value; $("settings-approval-mode").dataset.last = value; },
});
registerRow("settings-reviewer-prompt", {
  getDefault: () => prefDefault("approval_review_prompt") ?? "", describe: (value) => (value ? String(value).slice(0, 80) : tr("the built-in guidance")),
  read: () => $("settings-reviewer-prompt").value.trim(), write: (value) => { $("settings-reviewer-prompt").value = value ?? ""; updateReviewerPromptCount(); },
});
numberRow("settings-disposable-days", () => state.preferences?.defaults?.disposable_retention_days, () => "");
numberRow("settings-approval-timeout", () => state.preferences?.defaults?.approval_timeout_minutes, () => "", { zeroText: () => tr("never expires") });
checkboxRow("settings-orchestrator", () => prefDefault("orchestrator"));
registerRow("settings-core-agent", {
  getDefault: () => prefDefault("core_agent_id"), describe: () => tr("Same as default agent"),
  read: () => $("settings-core-agent").value || null, write: (value) => { $("settings-core-agent").value = value ?? ""; },
});

registerRow("settings-default-agent", {
  getDefault: () => prefDefault("default_agent_id"), describe: () => tr("First agent in the list"),
  read: () => $("settings-default-agent").value || null, write: (value) => { $("settings-default-agent").value = value ?? ""; },
});

// agent form (defaults come from GET /api/agents/defaults, generated from the configuration models)
function agentDefaultSpec(path) {
  const [section, name] = path.split(".");
  return state.agentDefaults?.[section]?.[name];
}
const agentDefault = (path) => agentDefaultSpec(path)?.default;
const chatDefault = (name) => () => agentDefault(`chat_config.${name}`);
const dreamDefault = (name) => () => agentDefault(`dream.${name}`);

registerRow("agent-model", {
  getDefault: chatDefault("model"), describe: () => tr("your default model"),
  read: () => $("agent-model").value.trim() || null, write: (value) => { $("agent-model").value = value ?? ""; },
});
registerRow("agent-delegation-model", {
  getDefault: () => agentDefault("delegation.default_model"), describe: () => tr("the model of the chat"),
  read: () => $("agent-delegation-model").value.trim() || null, write: (value) => { $("agent-delegation-model").value = value ?? ""; },
});
checkboxRow("agent-use-task-complexity", chatDefault("use_task_complexity"), refreshTaskComplexityPreview);
selectRow("agent-effort", chatDefault("reasoning_effort"));
checkboxRow("agent-reasoning", chatDefault("reasoning"));
checkboxRow("agent-keep-reasoning", chatDefault("keep_reasoning_in_memory"));
numberSpecs.set("agent-reasoning-tokens", () => agentDefaultSpec("chat_config.reasoning_tokens"));
registerRow("agent-reasoning-tokens", {
  getDefault: chatDefault("reasoning_tokens"), describe: () => tr("No limit"),
  range: () => agentDefaultSpec("chat_config.reasoning_tokens") ?? {},
  read: () => ($("agent-tokens-enabled").checked ? numberValue("agent-reasoning-tokens") : null),
  write: (value) => {
    $("agent-tokens-enabled").checked = value != null;
    $("agent-reasoning-tokens").disabled = value == null;
    setNumberValue($("agent-reasoning-tokens"), value);
  },
});
checkboxRow("agent-stream", chatDefault("stream"));
checkboxRow("agent-memory", chatDefault("has_memory"));
checkboxRow("agent-recall-knowledge", chatDefault("recall_knowledge"));
selectRow("agent-associative", chatDefault("associative_memory"), () => {
  $("agent-associative-execution").disabled = $("agent-associative").value === "off";
});
selectRow("agent-associative-execution", chatDefault("associative_execution"));
numberRow("agent-max-hops", () => agentDefaultSpec("chat_config.max_tool_hops"), () => tr("Application value"), { inherits: true });
checkboxRow("agent-tools", chatDefault("tools"));
const compactionDefault = (name) => () => agentDefault(`compaction.${name}`);
checkboxRow("agent-compaction-enabled", compactionDefault("enabled"), syncCompactionUnits);
selectRow("agent-compaction-mode", compactionDefault("mode"), syncCompactionUnits);
// the allowed range depends on the units: the server caps percent at 95 / 90 and wants at least 1000 tokens
function compactionSpec(name) {
  const spec = { ...agentDefaultSpec(`compaction.${name}`) };
  if ($("agent-compaction-mode")?.value === "tokens") {
    if (name === "trigger") spec.min = 1000;
    spec.default = name === "trigger" ? 100_000 : 20_000;   // the same fallback compactionBody() sends
  } else {
    spec.max = name === "trigger" ? 95 : 90;
  }
  return spec;
}
numberRow("agent-compaction-trigger", () => compactionSpec("trigger"), () => "");
numberRow("agent-compaction-keep", () => compactionSpec("keep_recent"), () => "");
registerRow("agent-compaction-model", {
  getDefault: compactionDefault("model"), describe: () => tr("the model of the chat"),
  read: () => $("agent-compaction-model").value.trim() || null, write: (value) => { $("agent-compaction-model").value = value ?? ""; },
});
numberRow("agent-terminal-timeout", () => agentDefaultSpec("terminal.timeout_seconds"), () => "");
// delegation block: limits can only lower the application's, so an empty value is the default
checkboxRow("agent-delegation-enabled", () => agentDefault("delegation.enabled"));
numberRow("agent-delegation-parallel", () => agentDefaultSpec("delegation.max_parallel"), () => tr("the application's limit"), { inherits: true });
numberRow("agent-delegation-timeout", () => agentDefaultSpec("delegation.timeout_seconds"), () => tr("the application's default"), { inherits: true });
numberRow("agent-delegation-tokens", () => agentDefaultSpec("delegation.max_tokens"), () => tr("the application's limit"),
  { inherits: true, zeroText: () => tr("no limit") });
numberRow("agent-delegation-text", () => agentDefaultSpec("delegation.task_text_max_chars"), () => tr("the application's default"),
  { inherits: true, zeroText: () => tr("no limit") });
for (const [id, name] of [["agent-memory-soul", "soul_chars"], ["agent-memory-memory", "memory_chars"], ["agent-memory-user", "user_chars"]]) {
  numberRow(id, () => agentDefaultSpec(`memory_limits.${name}`), () => tr("the application's default"), { inherits: true });
}
registerRow("agent-delegation-groups", {
  getDefault: () => DELEGATION_DEFAULT_GROUPS.join(","), describe: (value) => value || tr("none"),
  read: () => readDelegationGroups().join(","), write: (value) => renderDelegationGroups(value ? value.split(",") : []),
});
registerRow("agent-delegation-targets", {
  getDefault: () => "", describe: () => tr("none"),
  read: () => readDelegationTargetFields().filter((row) => row.allowed).map((row) => `${row.id}:${row.remember}`).join(","),
  write: () => renderDelegationTargets(delegationTargetRows(state.agentConfigs, state.agentForm.originalId, null)),
});

registerRow("dream-model", {
  getDefault: dreamDefault("model"), describe: () => tr("the agent's model, else yours"),
  read: () => $("dream-model").value.trim() || null, write: (value) => { $("dream-model").value = value ?? ""; },
});
registerRow("dream-delegate-model", {
  getDefault: dreamDefault("delegate_model"), describe: () => tr("the dream's model"),
  read: () => $("dream-delegate-model").value.trim() || null, write: (value) => { $("dream-delegate-model").value = value ?? ""; },
});
selectRow("dream-effort", dreamDefault("reasoning_effort"));
numberRow("dream-max-tokens", () => agentDefaultSpec("dream.max_tokens"), () => "", { zeroText: () => tr("no limit") });
numberRow("dream-max-minutes", () => agentDefaultSpec("dream.max_minutes"), () => "");
numberSpecs.set("dream-repeat-n", () => ({ min: 1, max: null, default: null }));
numberSpecs.set("dream-activity-n", () => ({ min: 1, max: null, default: null }));
checkboxRow("dream-notify", dreamDefault("notify_telegram"));
checkboxRow("dream-delegate", dreamDefault("delegate"));
registerRow("dream-schedule-row", {
  // manual-only is the default whenever the model has neither an interval nor a time of day
  getDefault: () => (state.agentDefaults && agentDefault("dream.every_hours") == null && agentDefault("dream.daily_at") == null
    && agentDefault("dream.cron") == null && agentDefault("dream.every_chats") == null && agentDefault("dream.every_messages") == null
    ? "manual" : undefined),
  describe: () => tr("Manual only"), read: () => dreamScheduleMode(),
  write: () => {
    $("dream-mode-manual").checked = true;
    setDreamPicker({ mode: "manual", n: null, unit: "hours", time: "", weekdays: [], cron: "", count: null, per: "chats" });
    syncDreamScheduleInputs();
  },
});

// ------------------------------------------------------------------ boot

// /api/me and the preferences go out together: the chat is requested as soon as both are back. The version check is the
// owner's (update banner) and goes out after them.
bootPreferences = { session: state.session, request: api("/api/preferences", { cache: "no-store" }) };
bootPreferences.request.catch(() => {});   // a failure surfaces where showApp awaits it; a 401 already showed the login
api("/api/me").then(showApp, showLogin);
if (!IS_PANE) api("/api/version").then((info) => { state.versionInfo = info; renderVersion(); }, () => {});


// ---- resizable side panel: drag the edge (or use the arrow keys); the width is remembered in this browser
(() => {
  const handle = document.getElementById("sidebar-resizer");
  if (!handle) return;
  const MIN = 220, MAX = 560, KEY = "sidebarWidth";
  const root = document.documentElement;
  const apply = (px) => root.style.setProperty("--sidebar-w", `${Math.min(MAX, Math.max(MIN, Math.round(px)))}px`);
  const width = () => parseInt(getComputedStyle(root).getPropertyValue("--sidebar-w"), 10) || 300;
  const save = () => { try { localStorage.setItem(KEY, String(width())); } catch { /* storage may be blocked */ } };
  try { const saved = Number(localStorage.getItem(KEY)); if (saved) apply(saved); } catch { /* ignore */ }
  handle.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    handle.setPointerCapture(event.pointerId);
    handle.classList.add("dragging");
    root.classList.add("resizing-sidebar");
  });
  handle.addEventListener("pointermove", (event) => {
    if (handle.hasPointerCapture(event.pointerId)) apply(event.clientX);
  });
  const stop = (event) => {
    if (!handle.hasPointerCapture(event.pointerId)) return;
    handle.releasePointerCapture(event.pointerId);
    handle.classList.remove("dragging");
    root.classList.remove("resizing-sidebar");
    save();
  };
  handle.addEventListener("pointerup", stop);
  handle.addEventListener("pointercancel", stop);
  handle.addEventListener("dblclick", () => { root.style.removeProperty("--sidebar-w"); try { localStorage.removeItem(KEY); } catch { /* ignore */ } });
  handle.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    apply(width() + (event.key === "ArrowRight" ? 16 : -16));
    save();
  });
})();

// ---- resizable header (desktop): drag its bottom edge (or use the arrow keys); the height is remembered in this browser
const HEADER_KEY = "headerHeight", HEADER_MIN = 60, HEADER_MAX = 220;
function clampHeaderHeight(px) {
  const value = Number(px);
  return Number.isFinite(value) ? Math.min(HEADER_MAX, Math.max(HEADER_MIN, Math.round(value))) : HEADER_MIN;
}
function readHeaderHeight(storage) {
  try { const saved = Number(storage.getItem(HEADER_KEY)); return saved ? clampHeaderHeight(saved) : null; } catch { return null; }
}
function writeHeaderHeight(storage, px) {
  try { if (px == null) storage.removeItem(HEADER_KEY); else storage.setItem(HEADER_KEY, String(clampHeaderHeight(px))); } catch { /* storage may be blocked */ }
}
(() => {
  const handle = document.getElementById("header-resizer"), bar = document.getElementById("model-bar");
  if (!handle || !bar) return;
  const root = document.documentElement;
  const apply = (px) => { root.style.setProperty("--header-h", `${clampHeaderHeight(px)}px`); handle.setAttribute("aria-valuenow", String(clampHeaderHeight(px))); };
  const height = () => Math.round(bar.getBoundingClientRect().height);
  const saved = readHeaderHeight(localStorage);
  handle.setAttribute("aria-valuemin", String(HEADER_MIN));
  handle.setAttribute("aria-valuemax", String(HEADER_MAX));
  if (saved) apply(saved);
  handle.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    handle.setPointerCapture(event.pointerId);
    handle.classList.add("dragging");
    root.classList.add("resizing-header");
  });
  handle.addEventListener("pointermove", (event) => {
    if (handle.hasPointerCapture(event.pointerId)) apply(event.clientY - bar.getBoundingClientRect().top);
  });
  const stop = (event) => {
    if (!handle.hasPointerCapture(event.pointerId)) return;
    handle.releasePointerCapture(event.pointerId);
    handle.classList.remove("dragging");
    root.classList.remove("resizing-header");
    writeHeaderHeight(localStorage, height());
  };
  handle.addEventListener("pointerup", stop);
  handle.addEventListener("pointercancel", stop);
  handle.addEventListener("dblclick", () => { root.style.removeProperty("--header-h"); handle.removeAttribute("aria-valuenow"); writeHeaderHeight(localStorage, null); });
  handle.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
    event.preventDefault();
    apply(height() + (event.key === "ArrowDown" ? 16 : -16));
    writeHeaderHeight(localStorage, height());
  });
})();

// ---- composer options popover (narrow main column only: CSS hides the button and shows #chat-controls inline elsewhere)
(() => {
  const button = document.getElementById("composer-options"), panel = document.getElementById("chat-controls"), composer = document.getElementById("composer");
  if (!button || !panel || !composer) return;
  const setOpen = (open, refocus) => {
    composer.classList.toggle("options-open", open);
    button.setAttribute("aria-expanded", String(open));
    if (open) panel.querySelector("select:not(:disabled), button:not(:disabled)")?.focus();
    else if (refocus) button.focus();
  };
  const isOpen = () => composer.classList.contains("options-open");
  button.addEventListener("click", () => setOpen(!isOpen(), false));
  const box = { contains: (node) => panel.contains(node) || button.contains(node) };
  closeOnOutsidePress(box, isOpen, () => setOpen(false, false));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && isOpen()) { event.preventDefault(); setOpen(false, true); }
  });
  // a choice closes the panel (the model picker opens its own dialog; the effort select fires "change")
  panel.addEventListener("click", (event) => { if (event.target.closest?.("#model-picker")) setOpen(false, false); });
  panel.addEventListener("change", (event) => { if (event.target.id === "chat-effort") setOpen(false, true); });
})();

// ---- composer: once the message needs more than one line it spans the box and the chat options move under it
(() => {
  const input = document.getElementById("input"), composer = document.getElementById("composer");
  if (!input || !composer || typeof ResizeObserver === "undefined") return;
  new ResizeObserver(() => {
    if (!input.value) composer.classList.remove("multiline");
    else if (input.clientHeight > 40) composer.classList.add("multiline");
  }).observe(input);
  input.addEventListener("input", () => { if (!input.value) composer.classList.remove("multiline"); });
})();


// ---- model profiles
const PROFILE_ROLES = {
  chat: ["Chat (default LLM model)", "Chat (modelo LLM por defecto)"], worker_low: ["Low complexity", "Complejidad baja"],
  worker_medium: ["Medium complexity", "Complejidad media"],
  worker_high: ["High complexity", "Complejidad alta"], title: ["Chat title", "Título del chat"],
  approval_review: ["Approval review", "Revisión de aprobaciones"], approval_explain: ["Approval explanation", "Explicación de aprobaciones"],
  associative_query: ["Associative memory query", "Consulta de memoria asociativa"], compaction: ["Compaction", "Compactación"],
  dream: ["Dream", "Sueño"], dream_worker: ["Dream worker", "Trabajador de sueños"], telegram_router: ["Telegram router", "Enrutador de Telegram"],
  embeddings: ["Embeddings", "Embeddings"], transcription: ["Transcription (default STT model)", "Transcripción (modelo STT por defecto)"],
};

// The editor shows the roles under these headings, in this order.
const PROFILE_GROUPS = [
  ["groupChat", ["chat"]], ["groupWorkers", ["worker_low", "worker_medium", "worker_high"]], ["groupTitles", ["title", "approval_review", "approval_explain"]],
  ["groupMemory", ["associative_query", "compaction", "embeddings"]], ["groupDreams", ["dream", "dream_worker"]],
  ["groupVoice", ["transcription", "telegram_router"]],
];

// Profile-specific UI strings; shared model picker strings still come from the server catalog.
const PROFILE_TEXT = {
  title: ["Model profiles", "Perfiles de modelos"], source: ["Model profile", "Perfil de modelos"],
  current: ["Profile: {name}", "Perfil: {name}"],
  activeLabel: ["Active profile", "Perfil activo"], editLabel: ["Edit profile", "Editar perfil"], name: ["Profile name", "Nombre del perfil"],
  activationTitle: ["Active profile", "Perfil activo"], editTitle: ["Edit profiles", "Editar perfiles"],
  activationNote: ["A profile is always active. Choose which one the models follow. Saved at once.", "Siempre hay un perfil activo. Elige cuál siguen los modelos. Se guarda al instante."],
  add: ["Add profile", "Añadir perfil"], newName: ["New profile {number}", "Perfil nuevo {number}"],
  remove: ["Delete profile", "Eliminar perfil"],
  removeActive: ["The active profile cannot be deleted. Activate another one first.", "No se puede eliminar el perfil activo. Activa otro antes."],
  removeOnly: ["At least one profile must remain.", "Debe quedar al menos un perfil."],
  removeMessage: ["Delete the profile “{name}”? The change is saved with Save settings.", "¿Eliminar el perfil «{name}»? El cambio se guarda con Guardar ajustes."],
  note: ["Profile changes are saved with Save settings.", "Los cambios de perfiles se guardan con Guardar ajustes."],
  same: ["Same in all profiles", "Igual en todos"], follow: ["Per profile", "Por perfil"], agents: ["Agents", "Agentes"],
  modeLabel: ["Applies to", "Se aplica a"],
  rowNote: ["Leave a model empty to use the application default. Chat overrides still take priority.", "Deja un modelo vacío para usar el valor por defecto de la aplicación. La selección del chat tiene prioridad."],
  agentNote: ["Agents without a model of their own use the Chat model.", "Los agentes sin modelo propio usan el modelo de Chat."],
  currently: ["Currently: {model}", "Actualmente: {model}"], appDefault: ["Application default", "Valor por defecto de la aplicación"],
  groupChat: ["Chat", "Chat"], groupWorkers: ["Workers (subtasks)", "Trabajadores (subtareas)"],
  workersNote: ["Workers are short-lived helper agents that an agent starts with task_start. The agent picks a level by how hard the task is; with no level it gets medium. A model named explicitly for one task wins over the level.", "Los trabajadores son agentes auxiliares de corta vida que un agente lanza con task_start. El agente elige un nivel según lo difícil que sea la tarea; si no indica ninguno, usa el medio. Un modelo indicado expresamente para una tarea tiene prioridad sobre el nivel."],
  worker_lowNote: ["Quick, simple jobs: lookups, short summaries, formatting. Pick a small, cheap model.", "Trabajos rápidos y simples: consultas, resúmenes cortos, formato. Elige un modelo pequeño y barato."],
  worker_mediumNote: ["The default: research, drafts, everyday code. Use your usual model.", "El valor por defecto: investigación, borradores, código habitual. Usa tu modelo de siempre."],
  worker_highNote: ["Hard reasoning, long or delicate work. Pick your strongest model.", "Razonamiento difícil, trabajo largo o delicado. Elige tu modelo más potente."], groupTitles: ["Titles and approvals", "Títulos y aprobaciones"],
  groupMemory: ["Memory and context", "Memoria y contexto"], groupDreams: ["Dreams", "Sueños"], groupVoice: ["Voice and routing", "Voz y enrutado"],
  choose: ["Choose model", "Elegir modelo"], picker: ["Choose a model for this profile, not for the current chat.", "Elige un modelo para este perfil, no para el chat actual."],
  switchTo: ["Switch to {name}", "Cambiar a {name}"],
  noUsage: ["Subscription usage unavailable", "Uso de suscripciones no disponible"], usage: ["Usage and model profiles", "Uso y perfiles de modelos"],
  loading: ["Loading model profiles…", "Cargando perfiles de modelos…"], saving: ["Saving model profiles…", "Guardando perfiles de modelos…"],
  missingName: ["Give every profile a name.", "Asigna un nombre a cada perfil."],
  missingModel: ["Set a model for {row} in profile {name}.", "Elige un modelo para {row} en el perfil {name}."],
  badModel: ["Use provider:model for {row} in profile {name}.", "Usa proveedor:modelo para {row} en el perfil {name}."],
  badShared: ["Use provider:model for {row}.", "Usa proveedor:modelo para {row}."],
  failedRefresh: ["Profiles saved, but the current chat’s model could not be refreshed: {error}", "Se guardaron los perfiles, pero no se pudo actualizar el modelo del chat actual: {error}"],
};

// the name of a role row; separate from profileText because a role key (e.g. "title") can equal a UI text key
function profileRoleName(role) {
  return (PROFILE_ROLES[role] ?? [role, role])[state.preferences?.language === "es" ? 1 : 0];
}

function profileText(key, values = {}) {
  return (PROFILE_TEXT[key] ?? PROFILE_ROLES[key] ?? [key, key])[state.preferences?.language === "es" ? 1 : 0]
    .replace(/\{(\w+)\}/g, (_, name) => values[name]);
}

const PROFILE_URL = "/api/model-profiles";
const MAX_PROFILES = 64;
const profileUi = { config: null, draft: null, editId: null, pending: null, error: "", saved: false, picker: null };

function resetModelProfiles() {
  Object.assign(profileUi, { config: null, draft: null, editId: null, pending: null, error: "", saved: false, picker: null });
  setClaudeUsageOpen(false);
}

function profilePayload({ active, profiles, follow, follow_agents, fixed, fixed_agents }) {
  return { active, profiles, follow, follow_agents, fixed: fixed ?? {}, fixed_agents: fixed_agents ?? {} };
}

function profileDraftChanged() {
  // the active profile is applied at once from its own section, so only the edited profiles count as unsaved
  const edits = (config) => JSON.stringify({ ...profilePayload(config), active: null });
  return Boolean(profileUi.draft && edits(profileUi.draft) !== edits(profileUi.config));
}

function profileOwnedAgents() {
  return (state.user?.agents ?? []).filter((agent) => !agent.shared);
}

function profileModelRef(modelId, provider) {
  if (!modelId || !Object.hasOwn(PROVIDER_NAMES, provider)) return "";
  return modelId.startsWith(`${provider}:`) ? modelId : `${provider}:${modelId}`;
}

function profileSetOwn(object, key, value) {
  if (value) Object.defineProperty(object, key, { value, writable: true, enumerable: true, configurable: true });
  else delete object[key];
}

// Row logic (pure): "profile" when each profile has its own model, "same" when one shared value serves all of them.
function profileRowMode(config, group, key) {
  return (group === "agents" ? config.follow_agents : config.follow).includes(key) ? "profile" : "same";
}

function profileRowValue(config, profile, group, key) {
  const source = profileRowMode(config, group, key) === "profile" ? profile[group] : (group === "agents" ? config.fixed_agents : config.fixed) ?? {};
  return Object.hasOwn(source, key) ? source[key] : "";
}

function profileSetRowValue(config, profile, group, key, value) {
  if (profileRowMode(config, group, key) === "profile") profileSetOwn(profile[group], key, value);
  else {
    const name = group === "agents" ? "fixed_agents" : "fixed";
    config[name] ??= {};
    profileSetOwn(config[name], key, value);
  }
}

// Switching a row's mode keeps the model the user sees: per profile starts every profile from it, shared takes it from the edited profile.
function profileSetRowMode(config, profile, group, key, mode) {
  if (profileRowMode(config, group, key) === mode) return;
  const value = profileRowValue(config, profile, group, key);
  const list = group === "agents" ? "follow_agents" : "follow";
  const fixedName = group === "agents" ? "fixed_agents" : "fixed";
  config[fixedName] ??= {};
  if (mode === "profile") {
    config[list] = [...config[list], key];
    for (const item of config.profiles) if (value && !Object.hasOwn(item[group], key)) profileSetOwn(item[group], key, value);
  } else {
    config[list] = config[list].filter((id) => id !== key);
    profileSetOwn(config[fixedName], key, value);
  }
}

// "Currently: …" hint of an empty shared row: the server's effective model of the role.
function profileRowHint(config, group, key, value) {
  if (value) return "";
  if (group === "agents") return profileText("appDefault");
  const effective = config.effective?.[key];
  const model = effective && typeof effective === "object" ? (effective.model ?? effective.id) : effective;
  return model ? profileText("currently", { model }) : profileText("appDefault");
}

function profileModelIssue(config, profiles) {
  const agentNames = new Map(profileOwnedAgents().map(({ id, name }) => [id, name]));
  const valid = (model) => {
    const match = /^([^:]+):([^\s\x00-\x1f\x7f]+)$/.exec(model);
    return Boolean(match) && Object.hasOwn(PROVIDER_NAMES, match[1]);
  };
  for (const profile of profiles) {
    if (!profile.name.trim()) return profileText("missingName");
    for (const [group, required, label] of [
      ["models", config.follow.filter((role) => config.supported_roles.includes(role)), profileRoleName],
      ["agents", config.follow_agents, (id) => agentNames.get(id) ?? id],
    ]) {
      for (const key of required) {
        if (!Object.hasOwn(profile[group], key)) return profileText("missingModel", { row: label(key), name: profile.name });
      }
      for (const [key, model] of Object.entries(profile[group])) {
        if (!valid(model)) return profileText("badModel", { row: label(key), name: profile.name });
      }
    }
  }
  for (const [shared, label] of [[config.fixed, profileRoleName], [config.fixed_agents, (id) => agentNames.get(id) ?? id]]) {
    for (const [key, model] of Object.entries(shared ?? {})) if (!valid(model)) return profileText("badShared", { row: label(key) });
  }
  return "";
}

// The quick switch of the usage popover: nothing with one profile, the other profile with two, every profile with more.
function profileQuickOptions({ profiles, active }) {
  if (profiles.length < 2) return [];
  if (profiles.length === 2) return profiles.filter(({ id }) => id !== active);
  return profiles;
}

// Whether the edited profile can be deleted; otherwise the text key of the reason (pure).
function profileDeleteBlock(config, editId) {
  if (!config || config.profiles.length <= 1) return "removeOnly";
  return config.active === editId ? "removeActive" : "";
}

function setProfileDraft(config) {
  profileUi.draft = structuredClone(config);
  profileUi.draft.fixed ??= {};
  profileUi.draft.fixed_agents ??= {};
  if (!config.profiles.some(({ id }) => id === profileUi.editId)) {
    profileUi.editId = config.active ?? config.profiles[0]?.id ?? null;
  }
}

async function requestModelProfiles(method = "GET", body) {
  if (!state.user || profileUi.pending) return;
  const session = state.session;
  const writing = method !== "GET";
  const current = () => session === state.session;
  profileUi.pending = method;
  profileUi.error = "";
  profileUi.saved = false;
  renderProfileSettings();
  renderUsageProfiles();
  try {
    const url = method === "PATCH" ? `${PROFILE_URL}/active` : PROFILE_URL;
    const config = await api(url, writing ? { method, body: JSON.stringify(body) } : { cache: "no-store" });
    if (!current()) return;
    const dirty = profileDraftChanged();
    profileUi.config = config;
    if (writing && !$("agent-editor").hidden) refreshTaskComplexityPreview();
    if ($("settings-dialog").open && (profileUi.draft || !$("settings-section-models").hidden) && (method === "PUT" || !dirty)) setProfileDraft(config);
    else if (method === "PATCH" && profileUi.draft) profileUi.draft.active = config.active;  // activation is saved at once; edits stay unsaved
    if (writing) {
      try {
        // Read only effective model settings; don't reopen the chat or write its override.
        await refreshChatModels(session, state.preferencesRequest);
      } catch (err) {
        if (current()) profileUi.error = profileText("failedRefresh", { error: err.message });
      }
      if (current()) profileUi.saved = true;
    }
  } catch (err) {
    if (current()) profileUi.error = err.message;
  } finally {
    if (current()) {
      profileUi.pending = null;
      renderProfileSettings();
      renderUsageProfiles();
    }
  }
}

function editModelProfiles() {
  if (profileUi.draft) return;
  if (profileUi.config) setProfileDraft(profileUi.config);
  renderProfileSettings();
  requestModelProfiles();
}

function currentProfileDraft() {
  return profileUi.draft?.profiles.find(({ id }) => id === profileUi.editId);
}

function editProfileDraft() {
  profileUi.error = "";
  profileUi.saved = false;
  updateProfileSettingsStatus();
  updateSettingsUi();  // the general Save button and the pending counter follow the profile edits too
}

function updateProfileSettingsStatus() {
  updateSettingsUi();
  $("settings-profiles-error").textContent = profileUi.error;
  $("settings-profiles-status").textContent = profileUi.pending ? profileText(profileUi.pending === "GET" ? "loading" : "saving") : profileUi.saved ? tr("Saved") : "";
}

// the message that stops a save (a wrong model reference), or "" when the draft can be saved
function profileSaveIssue() {
  const draft = structuredClone(profileUi.draft);
  for (const profile of draft.profiles) profile.name = profile.name.trim();
  return profileModelIssue(draft, draft.profiles);
}

function saveModelProfiles() {
  if (!profileDraftChanged() || profileUi.pending) return;
  const draft = structuredClone(profileUi.draft);
  for (const profile of draft.profiles) profile.name = profile.name.trim();
  const issue = profileModelIssue(draft, draft.profiles);
  if (issue) {
    profileUi.error = issue;
    updateProfileSettingsStatus();
    return;
  }
  return requestModelProfiles("PUT", profilePayload(draft));
}

function activateModelProfile(id) {
  const config = profileUi.config;
  if (!config || profileUi.pending || !id || config.active === id) return;
  const profile = config.profiles.find((item) => item.id === id);
  if (!profile) return;
  const issue = profileModelIssue(config, [profile]);
  if (issue) {
    profileUi.error = issue;
    renderUsageProfiles();
    return;
  }
  return requestModelProfiles("PATCH", { active: id });
}

// A collapsible group of rows with the same look and remembered state as the other Settings groups.
function profileGroup(key, title, children) {
  const group = element("details", { className: "settings-group profile-section" });
  group.dataset.group = `models-${key}`;
  const saved = readSettingsGroups()[group.dataset.group];
  group.open = typeof saved === "boolean" ? saved : true;
  group.addEventListener("toggle", () => saveSettingsGroup(group.dataset.group, group.open));
  const summary = element("summary", { className: "settings-group-title" });
  summary.append(element("span", { textContent: title }));
  group.append(summary, element("div", { className: "settings-group-body" }, ...children));
  return group;
}

function renderProfileSettings() {
  for (const [id, key] of [["activation-title", "activationTitle"], ["activation-note", "activationNote"], ["edit-title", "editTitle"], ["title", "title"], ["note", "note"], ["active-label", "activeLabel"], ["select-label", "editLabel"], ["add", "add"], ["delete", "remove"]]) {
    $(`settings-profiles-${id}`).textContent = profileText(key);
  }
  $("settings-profile-name-label").textContent = profileText("name");
  const retry = $("settings-profiles-retry");
  const draft = profileUi.draft;
  retry.hidden = Boolean(draft) || !profileUi.error || Boolean(profileUi.pending);
  retry.textContent = tr("Refresh");
  $("settings-profiles-activation").hidden = !draft;
  $("settings-profiles-active").disabled = Boolean(profileUi.pending);
  const editor = $("settings-profiles-editor");
  editor.hidden = !draft;
  editor.disabled = Boolean(profileUi.pending);
  updateProfileSettingsStatus();
  const rows = $("settings-profile-rows");
  // the voice language select belongs to the settings form: park it before the rows are rebuilt, then place it under the Transcription row
  const language = $("settings-stt-language-holder");
  $("models-profiles-body").append(language);
  rows.replaceChildren();
  renderProfileSelects(draft);
  const profile = currentProfileDraft();
  $("settings-profiles-add").disabled = !draft || !profile || draft.profiles.length >= MAX_PROFILES;
  const block = draft && profile ? profileDeleteBlock(draft, profile.id) : "removeOnly";
  $("settings-profiles-delete").disabled = Boolean(block) || Boolean(profileUi.pending);
  const hint = $("settings-profiles-delete-hint");
  hint.hidden = !draft || !block;
  hint.textContent = block ? profileText(block) : "";
  $("settings-profiles-select").disabled = !profile;
  $("settings-profile-name-field").hidden = !profile;
  $("settings-profile-name").value = profile?.name ?? "";
  if (!profile) return;
  rows.append(element("p", { className: "model-note", textContent: profileText("rowNote") }));
  for (const [heading, roles] of PROFILE_GROUPS) {
    const supported = roles.filter((role) => draft.supported_roles.includes(role));
    if (!supported.length) continue;
    const children = [];
    if (heading === "groupWorkers") children.push(element("p", { className: "model-note", textContent: profileText("workersNote") }));
    for (const role of supported) {
      children.push(renderProfileRow(profile, "models", role, profileRoleName(role)));
      if (heading === "groupWorkers") children.push(element("p", { className: "model-note profile-row-hint", textContent: profileText(`${role}Note`) }));
      if (role === "transcription") children.push(language);
    }
    rows.append(profileGroup(heading, profileText(heading), children));
  }
  const agents = profileOwnedAgents();
  if (agents.length) {
    rows.append(profileGroup("agents", profileText("agents"), [
      element("p", { className: "model-note", textContent: profileText("agentNote") }),
      ...agents.map((agent) => renderProfileRow(profile, "agents", agent.id, agent.name)),
    ]));
  }
}

function renderProfileSelects(draft) {
  const names = new Map((draft?.profiles ?? []).map(({ id, name }) => [id, name]));
  const active = $("settings-profiles-active");
  // activation only works on saved profiles, so the list follows the server's profiles (with the names being edited)
  active.replaceChildren(...(profileUi.config?.profiles ?? []).map(({ id, name }) => new Option(names.get(id) || name || id, id)));
  active.value = draft?.active ?? profileUi.config?.active ?? "";
  const edit = $("settings-profiles-select");
  edit.replaceChildren(...(draft?.profiles ?? []).map(({ id, name }) => new Option(name || id, id)));
  edit.value = profileUi.editId ?? "";
}

function renderProfileRow(profile, group, key, title) {
  const draft = profileUi.draft;
  const mode = profileRowMode(draft, group, key);
  const segmented = element("div", { className: "profile-mode", role: "group" });
  segmented.setAttribute("aria-label", `${title} · ${profileText("modeLabel")}`);
  const modeButtons = [["same", "same"], ["profile", "follow"]].map(([value, text]) => {
    const button = element("button", { type: "button", textContent: profileText(text) });
    button.dataset.mode = value;
    button.setAttribute("aria-pressed", String(value === mode));
    return button;
  });
  segmented.append(...modeButtons);
  const input = element("input", { type: "text", value: profileRowValue(draft, profile, group, key), maxLength: 256, spellcheck: false, autocomplete: "off" });
  input.setAttribute("aria-label", `${title} · ${profileText("choose")}`);
  const note = element("p", { className: "model-note profile-row-hint" });
  const refresh = () => {
    const current = profileRowMode(draft, group, key);
    const hint = current === "same" ? profileRowHint(draft, group, key, input.value.trim()) : "";
    input.placeholder = hint || "provider:model";  // the hint lives in the field only; a second line repeated it
    note.textContent = "";
    note.hidden = true;
    for (const button of modeButtons) button.setAttribute("aria-pressed", String(button.dataset.mode === current));
  };
  const model = element("div", { className: "profile-row-model" }, input);
  if (group === "agents" || key !== "embeddings") {
    const browse = element("button", { type: "button", textContent: profileText("choose") });
    browse.setAttribute("aria-haspopup", "dialog");
    browse.addEventListener("click", () => openModelPicker(group === "models" && key === "transcription" ? "profile-stt" : group === "models" && key === "telegram_router" ? "profile-router" : "profile-llm", { draft, input }));
    model.append(browse);
  }
  for (const button of modeButtons) {
    button.addEventListener("click", () => {
      profileSetRowMode(draft, profile, group, key, button.dataset.mode);
      input.value = profileRowValue(draft, profile, group, key);
      refresh();
      editProfileDraft();
    });
  }
  input.addEventListener("input", () => {
    profileSetRowValue(draft, profile, group, key, input.value.trim());
    refresh();
    editProfileDraft();
  });
  refresh();
  return element("div", { className: "profile-row" }, element("span", { className: "profile-row-title", textContent: title }), segmented, model, note);
}

function renderUsageProfiles() {
  const config = profileUi.config;
  const name = config?.profiles.find(({ id }) => id === config.active)?.name;
  const label = name || profileText("title");
  $("usage-profile-label").textContent = label;
  const title = `${profileText("usage")} · ${label}`;
  $("claude-usage-toggle").title = title;
  $("claude-usage-toggle").setAttribute("aria-label", title);
  $("claude-usage-body").setAttribute("aria-label", profileText("usage"));
  const box = $("usage-profile-controls");
  const actions = element("div", { className: "usage-profile-actions" });
  box.replaceChildren(element("strong", { textContent: label }));
  if (profileUi.error) {
    const error = element("p", { className: "error", textContent: profileUi.error });
    error.setAttribute("role", "alert");
    box.append(error);
  }
  if (profileUi.pending) box.append(element("p", { className: "model-note", textContent: profileText(profileUi.pending === "GET" ? "loading" : "saving") }));
  if (!config) {
    if (!profileUi.pending) {
      const retry = element("button", { type: "button", textContent: tr("Refresh") });
      retry.addEventListener("click", () => requestModelProfiles());
      actions.append(retry);
      box.append(actions);
    }
    return;
  }
  if (config.profiles.length < 2) return;  // one profile: nothing to switch to
  box.append(actions);
  const afterSwitch = (session) => { if (session === state.session && !$("claude-usage-body").hidden) $("claude-usage-toggle").focus(); };
  if (config.profiles.length > 2) {
    // many profiles: one drop-down instead of a growing stack of buttons
    const select = element("select", { disabled: Boolean(profileUi.pending) });
    select.setAttribute("aria-label", profileText("usage"));
    select.append(...config.profiles.map(({ id, name: label }) => new Option(label || id, id)));
    select.value = config.active;
    select.addEventListener("change", async () => {
      const session = state.session;
      await activateModelProfile(select.value);
      afterSwitch(session);
    });
    actions.append(select);
    return;
  }
  for (const { id, name } of profileQuickOptions(config)) {
    const button = element("button", { type: "button", disabled: Boolean(profileUi.pending), textContent: profileText("switchTo", { name }) });
    button.addEventListener("click", async () => {
      const session = state.session;
      await activateModelProfile(id);
      afterSwitch(session);
    });
    actions.append(button);
  }
}

$("settings-profiles-retry").addEventListener("click", () => requestModelProfiles());
$("settings-profiles-active").addEventListener("change", async (event) => {
  await activateModelProfile(event.target.value);  // its own section: applied at once, no Save needed
  renderProfileSettings();
});
$("settings-profiles-select").addEventListener("change", (event) => {
  profileUi.editId = event.target.value;
  renderProfileSettings();
});
$("settings-profile-name").addEventListener("input", (event) => {
  const profile = currentProfileDraft();
  if (!profile) return;
  profile.name = event.target.value;
  const select = $("settings-profiles-select");
  const option = Array.from(select.options).find((item) => item.value === profile.id);
  if (option) option.textContent = profile.name || profile.id;
  editProfileDraft();
});
$("settings-profiles").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && event.target.type === "text" && !event.isComposing) event.preventDefault();
});
$("settings-profiles-add").addEventListener("click", () => {
  const draft = profileUi.draft;
  const source = currentProfileDraft();
  if (profileUi.pending || !draft || !source || draft.profiles.length >= MAX_PROFILES) return;
  let number = draft.profiles.length + 1;
  while (draft.profiles.some(({ id }) => id === `profile-${number}`)) number++;
  const id = `profile-${number}`;
  draft.profiles.push({ ...structuredClone(source), id, name: profileText("newName", { number }) });
  profileUi.editId = id;
  editProfileDraft();
  renderProfileSettings();
  $("settings-profile-name").focus();
});
$("settings-profiles-delete").addEventListener("click", async () => {
  const draft = profileUi.draft;
  const profile = currentProfileDraft();
  if (profileUi.pending || !draft || !profile || profileDeleteBlock(draft, profile.id)) return;
  if (!(await confirmDialog({
    title: profileText("remove"), message: profileText("removeMessage", { name: profile.name || profile.id }),
    confirmLabel: profileText("remove"), danger: true,
  }))) return;
  if (draft !== profileUi.draft || profileUi.pending || profile.id !== profileUi.editId || profileDeleteBlock(draft, profile.id)) return;
  draft.profiles = draft.profiles.filter(({ id }) => id !== profile.id);
  profileUi.editId = draft.active;
  editProfileDraft();
  renderProfileSettings();
});
// ---- end model profiles

// ------------------------------------------------------------------ Subscription usage

const USAGE_LABELS = { session: "Session (5 h)", week: "Week", week_opus: "Week (Opus)", week_sonnet: "Week (Sonnet)" };
const USAGE_REFRESH_MS = 120000;
const USAGE_RETRIES = 3;
const USAGE_RETRY_MS = 4000;

// green below 50 %, then yellow, orange and red from 80 % and 95 %
function usageLevel(percent) {
  return percent >= 95 ? "crit" : percent >= 80 ? "high" : percent >= 50 ? "warn" : "ok";
}

// "2h 15m", "3d 4h" or "now" until an ISO time
function usageReset(iso, now = Date.now()) {
  const ms = Date.parse(iso) - now;
  if (!Number.isFinite(ms)) return "";
  if (ms <= 0) return tr("now");
  const minutes = Math.round(ms / 60000);
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ${minutes % 60}m`;
  return `${Math.floor(hours / 24)}d ${hours % 24}h`;
}

// "Claude subscription · user@example.com · Pro": what the numbers belong to; fields the answer lacks are left out
const USAGE_BRANDS = { claude_subscription: { tag: "ANT", name: "Anthropic" }, chatgpt_subscription: { tag: "OAI", name: "OpenAI" } };
function usageBrand(provider) {
  return USAGE_BRANDS[provider] ?? { tag: "", name: "" };
}

function usageHeader(report) {
  const plan = typeof report?.plan === "string" && report.plan ? report.plan[0].toUpperCase() + report.plan.slice(1) : "";
  return [usageBrand(report?.provider).name || (report?.label ? tr(report.label) : ""), report?.account_email || "", plan].filter(Boolean).join(" · ");
}

function usageProviders(report) {
  return report?.available && Array.isArray(report.windows) && report.windows.length ? [report] : [];
}

// the dot of a window shows the highest usage among the providers; its tooltip names them (pure)
function usageSummary(providers) {
  const out = {};
  for (const provider of providers) {
    for (const item of provider.windows) {
      const entry = out[item.key] ??= { percent: -1, names: [] };
      const name = provider.label ? tr(provider.label) : "";
      if (item.percent > entry.percent) { entry.percent = item.percent; entry.names = [name]; }
      else if (item.percent === entry.percent) entry.names.push(name);
    }
  }
  return out;
}

// ---- OpenRouter credits in the usage meter (shown only for an OpenRouter model, with data)
const OPENROUTER_LEVEL_DEFAULTS = { dollars: [5, 20], percent: [10, 30] };

// {mode, red, orange} from the saved preference, each threshold falling back to the default of its mode (pure)
function openRouterThresholds(saved) {
  const mode = saved?.mode === "percent" ? "percent" : "dollars";
  const [red, orange] = OPENROUTER_LEVEL_DEFAULTS[mode];
  const pick = (value, fallback) => (typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : fallback);
  return { mode, red: pick(saved?.red_below, red), orange: pick(saved?.orange_below, orange) };
}

// The bar's colour from what is LEFT: "crit" below the red threshold, "high" below the orange one, else "ok" (pure)
function openRouterLevel(remainingDollars, remainingPercent, saved) {
  const { mode, red, orange } = openRouterThresholds(saved);
  const left = mode === "percent" ? remainingPercent : remainingDollars;
  if (!Number.isFinite(left)) return "ok";
  return left < red ? "crit" : left < orange ? "high" : "ok";
}

function openRouterMoney(value) {
  return `$${(Math.round(value * 100) / 100).toFixed(2)}`;
}

// What the bar measures: the account credits, else the key's own limit; null when neither is known (pure)
function openRouterBalance(report) {
  if (Number.isFinite(report?.credits_remaining) && report.credits_total > 0) {
    return { left: report.credits_remaining, total: report.credits_total, percent: report.remaining_percent };
  }
  if (Number.isFinite(report?.key_limit_remaining) && report.key_limit > 0) {
    return { left: report.key_limit_remaining, total: report.key_limit, percent: Math.max(0, Math.min(100, report.key_limit_remaining / report.key_limit * 100)) };
  }
  return null;
}

// Why the thresholds cannot be saved (an English message key for `tr`), or "" when they are fine (pure; values are the raw field texts)
function openRouterLevelsProblem(mode, orangeText, redText) {
  if (orangeText === "" || redText === "") return "Enter both values.";
  const orange = Number(orangeText), red = Number(redText);
  if (!Number.isFinite(orange) || !Number.isFinite(red)) return "Enter both values.";
  if (orange < 0 || red < 0) return "Values cannot be negative.";
  if (mode === "percent" && (orange > 100 || red > 100)) return "A percentage cannot be above 100.";
  if (mode === "dollars" && orange > 100000) return "That amount is too large.";
  if (red > orange) return "Red cannot be above orange.";
  return "";
}

// Widths (in %) of the red, orange and green bands of the preview bar: percent mode spans 0-100, dollar mode 0 to twice the orange value (pure)
function openRouterBands(mode, orange, red) {
  const top = mode === "percent" ? 100 : (orange > 0 ? orange * 2 : 1);
  const clamp = (value) => Math.min(Math.max(Number.isFinite(value) ? value : 0, 0), top);
  const redEnd = clamp(red), orangeEnd = Math.max(clamp(orange), redEnd);
  const crit = redEnd / top * 100, high = (orangeEnd - redEnd) / top * 100;
  return { crit, high, ok: 100 - crit - high };
}

// Which providers' usage shows: the one the chat model uses (or, for a model that is no subscription, every available
// subscription) plus those the user switched on; only reports that carry data count (pure)
function visibleUsageReports(reports, provider, always = {}) {
  const keys = new Set(Object.hasOwn(reports, provider) ? [provider] : Object.keys(reports));
  for (const key of Object.keys(reports)) if (always[key]) keys.add(key);
  return Object.keys(reports).filter((key) => keys.has(key)).flatMap((key) => usageProviders(reports[key]));
}

// OpenRouter shows for an OpenRouter model or when switched on, and only with data (pure)
function visibleOpenRouterReport(report, provider, always = false) {
  return (provider === "openrouter" || always) && report?.available ? report : null;
}

// Which parts of the collapsed button show: the subscription dots, the OpenRouter dot, and the thin line between them (pure)
function usageDotsVisibility(providers, openRouter) {
  const subscriptions = providers.length > 0, router = Boolean(openRouter);
  return { visible: subscriptions || router, subscriptions, openrouter: router, separator: subscriptions && router };
}

// Level and tooltip of the OpenRouter dot: the colour of its bar, "OpenRouter: $19.69 left" (pure)
function openRouterDot(report, saved) {
  const balance = openRouterBalance(report);
  const level = balance ? openRouterLevel(balance.left, balance.percent, saved) : "ok";
  const title = balance ? tr("OpenRouter: {left} left", { left: openRouterMoney(balance.left) }) : tr("OpenRouter");
  return { level, title };
}

// The pin that marks a provider kept in the meter by the "always show" setting; its tooltip says why it is there
function usagePin() {
  const pin = element("span", { className: "usage-pin", title: tr("Pinned: always shown in the usage meter (Settings > Providers)") });
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");   // drawn, not an emoji: it looks the same on every system
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", "M10.5 1.5 14.5 5.5 12.6 6.4 10.2 8.8 10.6 11.3 9.5 12.4 5.6 8.5 2.2 11.9 1.8 14.2 4.1 13.8 7.5 10.4 3.6 6.5 4.7 5.4 7.2 5.8 9.6 3.4Z");
  path.setAttribute("fill", "currentColor");
  svg.append(path);
  pin.append(svg);
  return pin;
}

function openRouterSection(report, saved, pinned = false) {
  const section = element("section", { className: "usage-provider usage-openrouter" });
  section.dataset.provider = "openrouter";
  section.append(element("div", { className: "usage-account" }, element("span", { className: "usage-badge", textContent: "OR" }), element("span", { className: "usage-account-text", textContent: tr("OpenRouter") }), ...(pinned ? [usagePin()] : [])));
  const balance = openRouterBalance(report);
  if (balance) {
    const percent = Math.round(balance.percent);
    const fill = element("span", {});
    fill.style.width = `${percent}%`;
    fill.dataset.level = openRouterLevel(balance.left, balance.percent, saved);
    const text = tr("{left} left of {total}", { left: openRouterMoney(balance.left), total: openRouterMoney(balance.total) });
    section.append(element("div", { className: "usage-row" },
      element("div", { className: "usage-head" }, element("span", { textContent: text }), element("strong", { textContent: `${percent}%` })),
      element("div", { className: "usage-bar" }, fill)));
  }
  const rows = [["Today", report.spend_day], ["This week", report.spend_week], ["This month", report.spend_month]];
  for (const [label, value] of rows) {
    if (Number.isFinite(value)) section.append(element("div", { className: "usage-spend" }, element("span", { textContent: tr(label) }), element("span", { textContent: openRouterMoney(value) })));
  }
  if (Number.isFinite(report.key_limit_remaining) && Number.isFinite(report.key_limit) && report.key_limit > 0 && openRouterBalance(report)?.total !== report.key_limit) {
    section.append(element("div", { className: "usage-spend" }, element("span", { textContent: tr("Key limit left") }), element("span", { textContent: openRouterMoney(report.key_limit_remaining) })));
  }
  return section;
}
let openRouterReport = null;
const usageAlways = () => ({ claude_subscription: state.preferences?.usage_show_claude === true, chatgpt_subscription: state.preferences?.usage_show_chatgpt === true });

const usageReports = { claude_subscription: null, chatgpt_subscription: null };
let usageRequest = 0;

function renderUsage() {
  const box = $("claude-usage");
  const providers = visibleUsageReports(usageReports, state.model?.provider, usageAlways());
  box.hidden = !state.user;
  const body = $("usage-metrics");
  body.replaceChildren();
  const openRouter = visibleOpenRouterReport(openRouterReport, state.model?.provider, state.preferences?.usage_show_openrouter === true);
  const shown = usageDotsVisibility(providers, openRouter);
  $("claude-usage-dots").hidden = !shown.visible;
  $("usage-dots-subscriptions").hidden = !shown.subscriptions;
  $("usage-dots-separator").hidden = !shown.separator;
  $("usage-dot-openrouter").hidden = !shown.openrouter;
  $("usage-or-tag").hidden = !shown.openrouter;
  if (!providers.length && !openRouter) body.append(element("p", { className: "model-note", textContent: profileText("noUsage") }));
  // with two or more subscriptions the collapsed button shows one tagged pair of dots per provider
  const group = $("usage-dots-subscriptions");
  group.querySelectorAll(".usage-dot-group").forEach((node) => node.remove());
  const multi = providers.length > 1;
  group.classList.toggle("multi", multi);
  if (multi) {
    for (const dot of group.querySelectorAll(":scope > .usage-dot")) dot.hidden = true;
    for (const provider of providers) {
      const tag = usageBrand(provider.provider).tag || tr(provider.label || "").slice(0, 3).toUpperCase();
      const node = element("span", { className: "usage-dot-group", title: tr(provider.label || "") });
      node.dataset.provider = provider.provider;
      node.append(element("span", { className: "usage-dot-tag", textContent: tag }));
      for (const item of provider.windows) {
        const dot = element("i", { className: "usage-dot" });
        dot.dataset.window = item.key;
        dot.dataset.level = usageLevel(item.percent);
        dot.title = `${tr(provider.label || "")} - ${tr(USAGE_LABELS[item.key] ?? item.key)}: ${Math.round(item.percent)}%`;
        node.append(dot);
      }
      group.append(node);
    }
  } else for (const dot of group.querySelectorAll(":scope > .usage-dot")) dot.hidden = false;
  for (const dot of box.querySelectorAll(".usage-dot")) { if (!multi || dot.closest(".usage-dot-group") === null) { dot.dataset.level = ""; dot.title = ""; } }
  for (const [key, entry] of multi ? [] : Object.entries(usageSummary(providers))) {
    const dot = box.querySelector(`.usage-dot[data-window="${key}"]`);
    if (!dot) continue;
    dot.dataset.level = usageLevel(entry.percent);
    dot.title = `${tr(USAGE_LABELS[key] ?? key)}: ${Math.round(entry.percent)}% (${entry.names.filter(Boolean).join(", ")})`;
  }
  if (openRouter) {
    const dot = openRouterDot(openRouter, state.preferences?.openrouter_levels);
    $("usage-dot-openrouter").dataset.level = dot.level;
    $("usage-dot-openrouter").title = dot.title;
  }
  for (const provider of providers) {
    const section = element("section", { className: "usage-provider" });
    section.dataset.provider = provider.provider || "";
    const header = usageHeader(provider);
    if (header) {
      const head = element("div", { className: "usage-account", title: header });
      head.append(element("span", { className: "usage-badge", textContent: usageBrand(provider.provider).tag || tr(provider.label || "").slice(0, 3).toUpperCase() }), element("span", { className: "usage-account-text", textContent: header }));
      if (usageAlways()[provider.provider]) head.append(usagePin());
      section.append(head);
    }
    for (const item of provider.windows) {
      const percent = Math.round(item.percent);
      const level = usageLevel(item.percent);
      const fill = element("span", {});
      fill.style.width = `${percent}%`;
      fill.dataset.level = level;
      const reset = item.resets_at ? tr("resets in {time}", { time: usageReset(item.resets_at) }) : "";
      section.append(element("div", { className: "usage-row" },
        element("div", { className: "usage-head" }, element("span", { textContent: tr(USAGE_LABELS[item.key] ?? item.key) }), element("span", { className: "usage-reset", textContent: reset }), element("strong", { textContent: `${percent}%` })),
        element("div", { className: "usage-bar" }, fill)));
    }
    body.append(section);
  }
  if (openRouter) body.append(openRouterSection(openRouter, state.preferences?.openrouter_levels, state.preferences?.usage_show_openrouter === true));
}

let usageTimer = null;
// An older refresh or a response from a previous login must not replace the current account's usage.
async function refreshSubscriptionUsage(attempt = 0) {
  if (!state.user || IS_PANE) return;   // the subscription usage is one block, kept by the page that owns the layout
  const request = ++usageRequest;
  const session = state.session;
  api("/api/openrouter/usage").catch(() => null).then((report) => {
    if (request !== usageRequest || session !== state.session) return;
    openRouterReport = report;
    renderUsage();
    if (!report?.available && report?.reason !== "no_key" && attempt < USAGE_RETRIES) {
      setTimeout(() => { if (request === usageRequest) refreshSubscriptionUsage(attempt + 1); }, USAGE_RETRY_MS);
    }
  });
  await Promise.allSettled(Object.entries({
    claude_subscription: "/api/claude/usage",
    chatgpt_subscription: "/api/chatgpt/usage",
  }).map(async ([provider, url]) => {
    const report = await api(url).catch(() => null);
    if (request !== usageRequest || session !== state.session) return;
    usageReports[provider] = report;
    renderUsage();
    // a failed first answer (slow start, network blip) is retried soon instead of waiting for the 2-minute refresh
    if (!report?.available && report?.reason !== "no_own_login" && report?.reason !== "no_credentials" && attempt < USAGE_RETRIES) {
      setTimeout(() => { if (request === usageRequest) refreshSubscriptionUsage(attempt + 1); }, USAGE_RETRY_MS);
    }
  }));
}
// the dots open a floating panel above them; a click outside, Escape or the dots again close it
function setClaudeUsageOpen(open) {
  $("claude-usage-body").hidden = !open;
  $("claude-usage-toggle").setAttribute("aria-expanded", String(open));
}
$("claude-usage-toggle").addEventListener("click", () => {
  const open = $("claude-usage-body").hidden;
  setClaudeUsageOpen(open);
  if (open && !profileUi.config && !profileUi.error) requestModelProfiles();
});
closeOnOutsidePress($("claude-usage"), () => !$("claude-usage-body").hidden, () => setClaudeUsageOpen(false));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !$("claude-usage-body").hidden) { setClaudeUsageOpen(false); $("claude-usage-toggle").focus(); }
});
try { localStorage.removeItem("claude-usage-open"); } catch { /* storage may be blocked */ }
usageTimer = setInterval(() => { if (!document.hidden) refreshSubscriptionUsage(); }, USAGE_REFRESH_MS);

// ------------------------------------------------------------------ context ring

const CONTEXT_RING_LENGTH = 2 * Math.PI * 9;  // circumference of the r=9 circle of the ring icon

// How much of the ring is drawn for a context: nothing when unknown/empty, at least 3% once there is something, capped at the full ring.
function contextFraction(data) {
  const used = data?.context_tokens, max = data?.max_context;
  if (!(used > 0) || !(max > 0)) return 0;
  return Math.min(1, Math.max(0.03, used / max));
}

// neutral until 60%, amber up to 85%, red above
function contextLevel(data) {
  const used = data?.context_tokens, max = data?.max_context;
  if (!(used > 0) || !(max > 0)) return "ok";
  const share = used / max;
  return share > 0.85 ? "crit" : share >= 0.6 ? "warn" : "ok";
}

function contextPercent(data) {
  if (!(data?.max_context > 0)) return null;
  return Math.round(data.context_tokens / data.max_context * 1000) / 10;
}

// The short text next to the ring: whole percent, "<1%" for a sliver, "?" without a known window, "" before any report.
function contextLabel(data) {
  if (!data) return "";
  if (!(data.max_context > 0)) return "?";
  const raw = data.context_tokens / data.max_context * 100;
  return raw > 0 && raw < 1 ? "<1%" : `${Math.round(raw)}%`;
}

function formatSeconds(value) {
  return value < 10 ? `${value.toFixed(1)} s` : `${Math.round(value)} s`;
}

function contextRow(label, value) {
  return element("div", { className: "context-row" }, element("span", { textContent: label }), element("span", { textContent: value }));
}

// The popover: the same panel as the usage one, filled with sections for the context, the breakdown, the last turn and the latency.
function contextPopover(data) {
  const body = [];
  if (!data) return [element("p", { textContent: tr("No usage recorded for this chat yet") })];
  const percent = contextPercent(data);
  const context = element("div", { className: "context-section" }, element("h4", { textContent: tr("Context window") }));
  if (percent === null) {
    context.append(contextRow(tr("Context"), `${thousands(data.context_tokens)} ${tr("tokens")}`), element("p", { textContent: tr("Context size is unknown for this model") }));
  } else {
    const bar = element("div", { className: "context-bar" }, element("span"));
    bar.dataset.level = contextLevel(data);
    bar.firstChild.style.width = `${Math.max(3, Math.min(100, percent))}%`;
    context.append(contextRow(`${thousands(data.context_tokens)} / ${thousands(data.max_context)}`, `${percent.toFixed(1)}%`), bar);
  }
  body.push(context);
  const parts = Object.entries({ system: tr("System"), tools: tr("Tools"), history: tr("History") }).filter(([key]) => data.breakdown?.[key] != null);
  if (parts.length) {
    const section = element("div", { className: "context-section" }, element("h4", { textContent: tr("Breakdown") }));
    for (const [key, label] of parts) section.append(contextRow(label, thousands(data.breakdown[key])));
    body.push(section);
  }
  const turn = element("div", { className: "context-section" }, element("h4", { textContent: tr("Last turn") }));
  if (data.in != null) turn.append(contextRow(tr("Input"), thousands(data.in)));
  if (data.out != null) turn.append(contextRow(tr("Output"), thousands(data.out)));
  if (data.cache_read != null) {
    const share = data.in ? ` · ${Math.min(100, data.cache_read / data.in * 100).toFixed(0)}%` : "";
    turn.append(contextRow(tr("Cache read"), `${thousands(data.cache_read)}${share}`));
  }
  if (data.cache_write != null) turn.append(contextRow(tr("Cache write"), thousands(data.cache_write)));
  if (typeof data.cost === "number") turn.append(contextRow(tr("Cost"), `$${data.cost.toFixed(4)}`));
  if (turn.children.length > 1) body.push(turn);
  const latency = data.latency;
  if (latency) {
    const section = element("div", { className: "context-section" }, element("h4", { textContent: tr("Latency") }));
    if (latency.ttft_seconds != null) section.append(contextRow(tr("First token"), formatSeconds(latency.ttft_seconds)));
    if (latency.total_seconds != null) section.append(contextRow(tr("Total"), formatSeconds(latency.total_seconds)));
    if (latency.tokens_per_second != null) section.append(contextRow(tr("Speed"), `${latency.tokens_per_second.toFixed(1)} tok/s`));
    if (section.children.length > 1) body.push(section);
  }
  return body;
}

// What the panel says about the trigger in force (pure: `info` is the chat's compaction object).
function compactionSummary(info, translate) {
  if (!info?.available) return { trigger: "", source: "" };
  const trigger = info.mode === "tokens"
    ? translate("At {count} tokens", { count: thousands(info.trigger) })
    : translate("At {percent}% of context", { percent: info.trigger });
  const source = info.trigger_source === "preference" ? translate("From your settings") : translate("From the agent's settings");
  return { trigger, source };
}

let compactionBusy = false;

// The compaction controls under the stats: the switch for this chat, the trigger in force, a warning while it is off and "Compact now".
function compactionControls() {
  const info = state.compaction;
  if (!state.chatId || !info) return null;
  if (!info.available) return element("p", { className: "compaction-note", textContent: tr("This agent keeps no conversation history, so there is nothing to compact.") });
  const on = info.auto && info.agent_enabled;
  const { trigger, source } = compactionSummary(info, tr);
  const label = element("div", {}, element("span", { textContent: tr("Automatic compaction") }),
    element("small", { textContent: info.agent_enabled ? tr("This chat only") : tr("Turned off in this agent's settings") }));
  const detail = element("small", { className: "compaction-trigger", textContent: info.agent_enabled ? `${trigger} · ${source}` : "" });
  label.append(detail);
  const toggle = element("button", { type: "button", className: "compaction-switch", id: "compaction-auto" });
  toggle.setAttribute("role", "switch");
  toggle.setAttribute("aria-checked", String(on));
  toggle.setAttribute("aria-label", tr("Automatic compaction"));
  toggle.disabled = !info.agent_enabled || compactionBusy;
  toggle.addEventListener("click", () => void setCompactionAuto(!info.auto));
  const row = element("div", { className: "compaction-auto" }, label, toggle);
  const box = element("div", { className: "context-section compaction-controls", id: "compaction-controls" }, row);
  if (!on) {
    const warning = element("div", { className: "compaction-warning", id: "compaction-warning", textContent: tr("Automatic compaction is off. If the context window fills up, responses may degrade and the oldest context may be cut. Compact manually before reaching the limit.") });
    warning.setAttribute("role", "note");
    box.append(warning);
  }
  const busy = state.busy || state.modelBusy || compactionBusy;
  const now = element("button", { type: "button", className: "compaction-now", id: "compaction-now", title: busy ? tr("Wait for the reply to finish before compacting") : tr("Summarize the older part of this chat") });
  now.innerHTML = `${ICONS.compact}<span></span>`;
  now.lastChild.textContent = tr("Compact now");
  now.disabled = busy;
  now.addEventListener("click", () => void compactNow());
  box.append(now);
  return box;
}

// The panel's content: the stats of the last turn, then the compaction controls.
function contextPanel(data) {
  const controls = compactionControls();
  return controls ? [...contextPopover(data), controls] : contextPopover(data);
}

function refreshContextPanel() {
  if (!$("context-usage-body").hidden) $("context-usage-body").replaceChildren(...contextPanel(state.contexts.get(chatKey(state.agentId, state.chatId)) || null));
}

// Turns this chat's automatic compaction on or off; an answer for another chat or session is dropped.
async function setCompactionAuto(auto) {
  if (!state.chatId || compactionBusy || !state.compaction) return;
  const { session, agentId, chatId } = { session: state.session, agentId: state.agentId, chatId: state.chatId };
  compactionBusy = true;
  refreshContextPanel();
  try {
    const body = await api(chatsUrl(`/${chatId}/compaction`), { method: "PUT", body: JSON.stringify({ auto }) });
    if (session === state.session && agentId === state.agentId && chatId === state.chatId) state.compaction = body;
  } catch (err) {
    if (session === state.session && chatId === state.chatId) addMessage("assistant").error(err);
  } finally {
    compactionBusy = false;
    if (session === state.session) refreshContextPanel();
  }
}

// "Compact now" runs `/compact` with its default share; the composer's text and attachments are neither read nor sent.
async function compactNow() {
  if (!state.user || !state.chatId || state.busy || state.modelBusy || compactionBusy) return;
  setContextOpen(false);
  await dispatchMessage("/compact", []);
}

// Draws the ring and its popover for the open chat's last known usage (never another chat's).
function renderContextRing() {
  const box = $("context-usage");
  if (!state.chatId) { box.hidden = true; setContextOpen(false); return; }
  const data = state.contexts.get(chatKey(state.agentId, state.chatId)) || null;
  box.hidden = false;
  const unknown = !(data?.max_context > 0);
  const fraction = contextFraction(data);
  const ring = $("context-ring");
  ring.dataset.level = contextLevel(data);
  $("context-ring-arc").setAttribute("stroke-dasharray", `${(fraction * CONTEXT_RING_LENGTH).toFixed(2)} ${CONTEXT_RING_LENGTH.toFixed(2)}`);
  $("context-ring-unknown").hidden = !(unknown && data);
  const label = contextLabel(data);
  const text = $("context-usage-label");
  text.textContent = label;
  text.hidden = !label;
  text.dataset.level = contextLevel(data);
  const title = !label ? tr("Context") : label === "?" ? `${tr("Context")} · ${tr("Context size unknown")}` : `${tr("Context")} · ${label}`;
  $("context-usage-toggle").title = title;
  $("context-usage-toggle").setAttribute("aria-label", title);
  $("context-usage-body").setAttribute("aria-label", tr("Context"));
  if (!$("context-usage-body").hidden) $("context-usage-body").replaceChildren(...contextPanel(data));
}

function setContextOpen(open) {
  const body = $("context-usage-body");
  body.hidden = !open;
  $("context-usage-toggle").setAttribute("aria-expanded", String(open));
  if (open) {
    const data = state.contexts.get(chatKey(state.agentId, state.chatId)) || null;
    body.replaceChildren(...contextPanel(data));
  }
}
$("context-usage-toggle").addEventListener("click", () => setContextOpen($("context-usage-body").hidden));
closeOnOutsidePress($("context-usage"), () => !$("context-usage-body").hidden, () => setContextOpen(false));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !$("context-usage-body").hidden) { setContextOpen(false); $("context-usage-toggle").focus(); }
});

// ---- the person's change stream (`GET /api/events`): a push notice for the chat list, invitations, agents and preferences.
// Only the top-level visible page opens it; split panes get the same notices and the health from it by postMessage (same
// origin), so a split costs one stream. While it is open and healthy the list polls below slow down; closed, broken,
// unsupported or hidden, they return to their original intervals, so a missed notice costs at most the old delay.
const USER_EVENTS_URL = "/api/events?chats=1";   // `chats=1`: the same stream also follows the chats on screen (see createChatWatch)
const USER_EVENTS_READY_MS = 5000;         // a stream that says nothing of `ready` this long comes from a server without chat subscriptions
const USER_EVENT_KINDS = ["chats", "agents", "invitations", "preferences", "tasks", "processes"];
const USER_EVENTS_DEBOUNCE_MS = 200;
const USER_EVENTS_MIN_GAP_MS = 1000;       // between two flushes: a busy reply must not turn into a request storm
const USER_EVENTS_BACKOFF_MS = [2000, 5000, 15000, 30000, 60000, 120000];
const USER_EVENTS_STABLE_MS = 30000;       // a stream that lived this long was healthy: its end starts the backoff over
const CHAT_WATCH_URL = "/api/events/chats";
const USER_EVENTS_PANE_FRESH_MS = 20000;   // a pane trusts the owner's "healthy" this long
const CHAT_LIST_PUSH_POLL_MS = 30000;
const INVITATIONS_PUSH_POLL_MS = 60000;
const IDLE_PUSH_POLL_MS = 30000;           // the idle looks at tasks and processes while the stream is healthy
const READ_AGAIN_GAP_MS = 1500;            // a notice right after a read of the same thing adds nothing

// Delay of an idle look (pure): slow with a healthy stream, the original one otherwise. Looks that follow running work
// keep their own cadence and never use this.
function idleLookDelay(healthy, originalMs) {
  return healthy ? Math.max(originalMs, IDLE_PUSH_POLL_MS) : originalMs;
}

// A notice that arrives right after the same read (a reconnect catch-up next to a tab coming back) is not read twice.
function readRecently(last, now) {
  return now - last < READ_AGAIN_GAP_MS;
}

// No look while the browser says it is offline: it would only fail, and the return of the network catches up once.
function browserOffline() {
  return typeof navigator !== "undefined" && navigator.onLine === false;
}

// Reconnect delay after the `failures`-th failure in a row: a bounded step with +-50% jitter.
function userEventsBackoff(failures, random) {
  const base = USER_EVENTS_BACKOFF_MS[Math.min(Math.max(failures, 1), USER_EVENTS_BACKOFF_MS.length) - 1];
  return Math.round(base * (0.5 + random()));
}

// Whether a list poll runs at this tick (pure): the original rhythm without a healthy stream, a slow one with it.
function listPollDue({ pane, tick, healthy, now, last, healthyMs }) {
  if (healthy) return now - last >= healthyMs;
  return !pane || tick % PANE_LIST_EVERY === 0;
}

// What a batch of notices makes this page refresh (pure). A pane only keeps its chat's title and dot and its settings.
// Nothing is dropped: what would disturb an edit (a rename in the list or the header, open or saving settings) goes to
// `deferred` and runs when the edit ends.
function userEventActions(kinds, { pane, settingsBusy, editingTitle }) {
  const wanted = new Set(kinds.filter((kind) => USER_EVENT_KINDS.includes(kind)));
  const actions = { chats: false, agents: false, invitations: !pane && wanted.has("invitations"), preferences: false, tasks: wanted.has("tasks"), processes: wanted.has("processes"), deferred: [] };
  // the agents refresh ends with a chat list read of its own: asking for both would read the list twice
  const agents = !pane && wanted.has("agents");
  const lists = agents ? ["agents"] : wanted.has("chats") ? ["chats"] : [];
  if (editingTitle) actions.deferred.push(...lists);
  else for (const kind of lists) actions[kind] = true;
  if (wanted.has("preferences")) {
    if (settingsBusy) actions.deferred.push("preferences");
    else actions.preferences = true;
  }
  return actions;
}

// A message from the page that owns the layout to a pane (pure): `{healthy, kinds}`, or null for anything else.
function paneEventsMessage(event, { origin, parent }) {
  const data = event?.data;
  if (event?.origin !== origin || event.source !== parent || data?.type !== "recall-split" || data.action !== "events") return null;
  return {
    healthy: data.healthy === true,
    kinds: Array.isArray(data.kinds) ? data.kinds.filter((kind) => USER_EVENT_KINDS.includes(kind)) : [],
    rows: Array.isArray(data.rows) ? data.rows.filter((row) => row && typeof row.agent_id === "string" && typeof row.chat_id === "string") : [],
  };
}

// ---- the chats on screen, over the same stream: one `POST /api/events/chats` names up to four chats (one per slot) under a
// generation number; their notices come back on the stream as `{slot, generation, kinds | gone}`. The ids never travel on the
// stream: a notice is resolved here through the generation it carries. A chat is "confirmed" once the server accepted it;
// until then (and whenever it is not) the page polls at the normal fast rate.
const CHAT_WATCH_SLOTS = 4;
const CHAT_WATCH_BLOCK_MS = 30000;         // a chat the server refused is not asked for again this long
const CHAT_WATCH_HISTORY = 8;              // generations kept to resolve late notices
const CHAT_NOTICE_KINDS = ["renamed", "deleted", "queue", "turn", "reply_started", "reply_done"];

const watchKey = (chat) => `${chat.agentId}/${chat.chatId}`;

// The chats to subscribe (pure): each once, at most CHAT_WATCH_SLOTS, the focused one always kept, order unchanged.
function watchedChats(chats, focusKey) {
  const seen = new Set();
  const unique = chats.filter((chat) => !seen.has(watchKey(chat)) && seen.add(watchKey(chat)));
  if (unique.length <= CHAT_WATCH_SLOTS) return unique;
  const keep = new Set(unique.filter((chat) => watchKey(chat) === focusKey));
  for (const chat of unique) if (keep.size < CHAT_WATCH_SLOTS) keep.add(chat);
  return unique.filter((chat) => keep.has(chat));
}

// What a notice makes a page do (pure): read the queue and/or check the chat. A queue change never hides a turn and the reverse.
function chatNoticeActions(kinds) {
  const known = kinds.filter((kind) => CHAT_NOTICE_KINDS.includes(kind) || kind === "gone");
  return { queue: known.includes("queue"), check: known.some((kind) => kind !== "queue") };
}

// The subscription's lifecycle with everything it touches passed in.
// env = { wanted() -> {chats, focus}, post(body) -> Promise<{status}>, now, random,
//         onNotice(chat, kinds), onConfirmed([{chat, recovered}]), onLost([chat]), onBroken() }
// `recovered`: the chat was unwatched for a while (stream gap, refused, access lost): the page reads what it may have missed.
function createChatWatch(env) {
  let handle = null;
  let epoch = 0;                    // one per connection: answers and notices of an older one are ignored
  let generation = 0;
  let running = null;               // the epoch whose reconcile loop is running
  let dirty = false;
  let applied = [];                 // what the server holds for this handle
  let confirmedKeys = new Set();
  let failures = 0;
  let retryAt = 0;
  const history = new Map();        // generation -> chats by slot
  const parked = new Map();         // key -> when it may be asked for again
  const recover = new Set();

  const same = (a, b) => a.length === b.length && a.every((chat, i) => watchKey(chat) === watchKey(b[i]));
  const wanted = () => {
    const { chats, focus } = env.wanted();
    return watchedChats(chats, focus).filter((chat) => !(parked.get(watchKey(chat)) > env.now()));
  };
  const refusal = (status) => status === 404 || status === 400 || status === 422;

  async function post(chats) {
    generation += 1;
    history.set(generation, chats);
    for (const old of [...history.keys()]) if (old <= generation - CHAT_WATCH_HISTORY) history.delete(old);
    const mine = epoch;
    let status = 0;
    try { status = (await env.post({ handle, generation, slots: chats.map((chat, slot) => ({ slot, agent_id: chat.agentId, chat_id: chat.chatId })) })).status; } catch { /* a network failure is a failed post */ }
    return mine === epoch ? status : null;   // null: the connection changed meanwhile
  }
  function adopt(list) {
    const before = confirmedKeys;
    applied = list;
    confirmedKeys = new Set(list.map(watchKey));
    failures = 0;
    const items = list.filter((chat) => !before.has(watchKey(chat))).map((chat) => ({ chat, recovered: recover.delete(watchKey(chat)) }));
    if (items.length) env.onConfirmed(items);
  }
  function failed() {
    failures += 1;
    retryAt = env.now() + userEventsBackoff(failures, env.random);
  }
  async function reconcile() {
    const list = wanted();
    if (same(list, applied)) return;
    const status = await post(list);
    if (status === null) return;
    if (status === 204) return adopt(list);
    if (status === 409) return env.onBroken();
    if (!refusal(status) || !list.length) return failed();
    // one chat the server refuses must not take the others down: add them one at a time, park the refused
    const accepted = [];
    const refused = [];
    for (const chat of list) {
      const one = list.length === 1 ? status : await post([...accepted, chat]);
      if (one === null) return;
      if (one === 204) accepted.push(chat);
      else if (refusal(one)) { refused.push(chat); parked.set(watchKey(chat), env.now() + CHAT_WATCH_BLOCK_MS); recover.add(watchKey(chat)); }
      else return failed();
    }
    if (!accepted.length && applied.length) {   // release what the server still holds for the earlier layout
      const released = await post([]);
      if (released === null) return;
      if (released !== 204) return failed();
    }
    adopt(accepted);
    env.onLost(refused);
  }
  const lose = (keys) => {
    const chats = applied.filter((chat) => keys.has(watchKey(chat)));
    for (const key of keys) { confirmedKeys.delete(key); recover.add(key); }
    if (chats.length) env.onLost(chats);
    return chats;
  };

  return {
    async sync() {
      if (!handle) return;
      if (running === epoch) { dirty = true; return; }
      if (env.now() < retryAt) return;
      const mine = epoch;
      running = mine;
      try {
        do { dirty = false; await reconcile(); } while (dirty && mine === epoch);
      } finally { if (running === mine) running = null; }
    },
    setHandle(next) {
      epoch += 1;
      handle = next;
      generation = 0;
      applied = [];
      confirmedKeys = new Set();
      history.clear();
      parked.clear();
      failures = retryAt = 0;
      return this.sync();
    },
    clear() {   // the connection is gone: nothing is confirmed, and what each chat missed is read when it is watched again
      lose(new Set(confirmedKeys));
      epoch += 1;
      handle = null;
      applied = [];
      history.clear();
      parked.clear();
    },
    notices(list) {
      for (const notice of list) {
        const chat = history.get(notice?.generation)?.[notice?.slot];
        if (!chat || !confirmedKeys.has(watchKey(chat))) continue;   // a chat no longer on screen, or a generation never posted
        if (notice.gone === true) {   // access was lost: revalidate the chat and ask for it again later
          const key = watchKey(chat);
          lose(new Set([key]));
          applied = applied.filter((one) => watchKey(one) !== key);
          parked.set(key, env.now() + CHAT_WATCH_BLOCK_MS);
          env.onNotice(chat, ["gone"]);
          continue;
        }
        const kinds = Array.isArray(notice.kinds) ? notice.kinds.filter((kind) => CHAT_NOTICE_KINDS.includes(kind)) : [];
        if (kinds.length) env.onNotice(chat, kinds);
      }
    },
    confirmed: (key) => confirmedKeys.has(key),
    epoch: () => epoch,
  };
}

// A message from the page that owns the layout about the chat a pane shows (pure), or null for anything else: same origin,
// that parent window, this person. `chat-live`: the chat is (not) followed by the stream; `chat-notice`: what changed in it.
function paneChatMessage(event, { origin, parent, user }) {
  const data = event?.data;
  if (event?.origin !== origin || event.source !== parent || data?.type !== "recall-split") return null;
  if (data.action !== "chat-notice" && data.action !== "chat-live") return null;
  if (!user || data.user !== user || !Number.isInteger(data.conn)) return null;
  if (typeof data.agentId !== "string" || !data.agentId || typeof data.chatId !== "string" || !data.chatId) return null;
  const base = { action: data.action, conn: data.conn, agentId: data.agentId, chatId: data.chatId };
  if (data.action === "chat-live") {
    return { ...base, live: data.live === true, ...(data.recovered === true ? { recovered: true } : {}), ...(data.legacy === true ? { legacy: true } : {}) };
  }
  const kinds = Array.isArray(data.kinds) ? data.kinds.filter((kind) => CHAT_NOTICE_KINDS.includes(kind) || kind === "gone") : [];
  return kinds.length ? { ...base, kinds } : null;
}

// The stream's lifecycle with everything it touches passed in (tests drive it with a fake EventSource and clock):
// env = { wanted() -> session key or null, open(url) -> EventSource, now, setTimeout, clearTimeout, random, onChange(kinds), onHealth(healthy),
//         optional: onReady(handle), onChat(notices), onDown() (the connection ended), onLegacy() (no `ready`: an older server) }
function createUserEvents(env) {
  let source = null;
  let key = null;
  let healthy = false;
  let failures = 0;
  let retryAt = 0;
  let openedAt = 0;
  let everOpened = false;
  let catchUp = false;
  let timer = null;
  let readyTimer = null;
  let lastFlush = -Infinity;
  const pending = new Set();

  const setHealthy = (value) => {
    if (healthy === value) return;
    healthy = value;
    env.onHealth(value);
  };
  const close = () => {
    const old = source;
    source = null;
    env.clearTimeout(readyTimer);
    readyTimer = null;
    setHealthy(false);
    old?.close();
    if (old) env.onDown?.();
  };
  const reset = () => {  // logout or another session: nothing carries over
    close();
    env.clearTimeout(timer);
    timer = null;
    pending.clear();
    key = null;
    failures = retryAt = 0;
    everOpened = catchUp = false;
  };
  const flush = () => {
    timer = null;
    const kinds = [...pending];
    pending.clear();
    if (env.wanted() !== key) return;  // the session changed or the page went away since: these notices are not for now
    lastFlush = env.now();
    if (kinds.length) env.onChange(kinds, key);
  };
  const queue = (kinds) => {
    for (const kind of kinds) if (USER_EVENT_KINDS.includes(kind)) pending.add(kind);
    if (!pending.size || timer !== null) return;
    timer = env.setTimeout(flush, Math.max(USER_EVENTS_DEBOUNCE_MS, lastFlush + USER_EVENTS_MIN_GAP_MS - env.now()));
  };
  const failed = (failedSource) => {
    if (source !== failedSource) return;
    if (healthy && env.now() - openedAt >= USER_EVENTS_STABLE_MS) failures = 0;
    close();
    failures += 1;
    retryAt = env.now() + userEventsBackoff(failures, env.random);
    catchUp = everOpened;  // what changed while it was down is read once when it is back
  };
  const open = () => {
    const opened = env.open(USER_EVENTS_URL);
    source = opened;
    opened.onopen = () => {
      if (source !== opened) return;
      openedAt = env.now();
      setHealthy(true);
      if (catchUp) { catchUp = false; queue(USER_EVENT_KINDS); }  // everything that could have changed while it was away
      everOpened = true;
      env.clearTimeout(readyTimer);
      readyTimer = env.setTimeout(() => { if (source === opened) env.onLegacy?.(); }, USER_EVENTS_READY_MS);
    };
    opened.addEventListener("ready", (event) => {
      if (source !== opened) return;
      let handle = null;
      try { handle = JSON.parse(event.data)?.handle; } catch { /* a malformed notice is ignored */ }
      if (typeof handle !== "string" || !handle) return;
      env.clearTimeout(readyTimer);
      readyTimer = null;
      env.onReady?.(handle);
    });
    opened.addEventListener("chat", (event) => {
      if (source !== opened) return;
      let notices = [];
      try { notices = JSON.parse(event.data)?.notices ?? []; } catch { /* a malformed notice is ignored */ }
      if (Array.isArray(notices)) env.onChat?.(notices);
    });
    opened.addEventListener("change", (event) => {
      if (source !== opened) return;
      let kinds = [];
      try { kinds = JSON.parse(event.data)?.kinds ?? []; } catch { /* a malformed notice is ignored */ }
      let rows = [];
      try { rows = JSON.parse(event.data)?.rows ?? []; } catch { /* a malformed notice is ignored */ }
      if (Array.isArray(rows) && rows.length) env.onRows?.(rows);   // dot patches apply at once; the debounced list refresh still follows
      if (Array.isArray(kinds)) queue(kinds);
    });
    opened.onerror = () => failed(opened);
  };
  return {
    healthy: () => healthy,
    // Brings the stream in line with the page: call at ticks and on visibility changes.
    sync() {
      const wanted = env.wanted();
      if (key !== null && wanted !== null && wanted !== key) reset();  // another session
      if (source && wanted === null) {  // hidden, offline, logged out or unsupported: no stream; coming back reads what was missed
        close();
        catchUp = everOpened;
      }
      if (wanted === null) return;
      if (source || env.now() < retryAt) return;
      key = wanted;
      open();
    },
    stop: reset,
    recycle() { if (source) failed(source); },   // this connection cannot be used (its subscription was refused as stale): start over with backoff
    online() { retryAt = 0; },  // the network is back: no reason to wait out the backoff
  };
}

// the chat list shows which chats are working, waiting for an approval or have an unread answer: keep it current
// A split-view pane looks every PANE_LIST_EVERY-th tick (it only needs its own chat's title and dot; the page that owns
// the layout draws the list): every pane polling at the full rate made N times the work for the same answer.
const PANE_LIST_EVERY = 5;
let chatListTick = 0;
let chatListAt = 0;
let invitationsAt = 0;
let deferredEvents = null;   // { session, kinds }: notices held back while a title or the settings are being edited
const paneEvents = { healthy: false, at: 0 };
const userEvents = IS_PANE ? null : createUserEvents({
  wanted: () => (state.user && !document.hidden && navigator.onLine !== false && typeof EventSource !== "undefined" ? state.session : null),
  open: (url) => new EventSource(url),
  now: () => Date.now(),
  setTimeout: (fn, ms) => setTimeout(fn, ms),
  clearTimeout: (id) => clearTimeout(id),
  random: () => Math.random(),
  onRows: (rows) => { patchChatRows(rows); globalThis.SplitView?.broadcast?.({ action: "events", healthy: true, kinds: [], rows }); },
  onChange: (kinds, session) => { globalThis.SplitView?.broadcast?.({ action: "events", healthy: true, kinds }); runUserEvents(kinds, session); },
  onHealth: (healthy) => { if (!healthy) globalThis.SplitView?.broadcast?.({ action: "events", healthy: false, kinds: [] }); },
  onReady: (handle) => { chatsLegacy = false; void chatWatch.setHandle(handle); },
  onChat: (notices) => chatWatch.notices(notices),
  onDown: () => chatWatch.clear(),
  onLegacy: () => { chatsLegacy = true; for (const pane of globalThis.SplitView?.state?.().panes ?? []) relayChatLive(pane); },   // no `ready` in time: a server without chat subscriptions
});
let chatsLegacy = false;      // the stream is open but never offered chat subscriptions: every page keeps its own per-chat stream
const chatWatch = IS_PANE ? null : createChatWatch({
  wanted: watchLayout,
  post: async (body) => {
    const res = await fetch(CHAT_WATCH_URL, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return { status: res.status };
  },
  now: () => Date.now(),
  random: () => Math.random(),
  onNotice: dispatchChatNotice,
  onConfirmed: (items) => { for (const { chat, recovered } of items) chatConfirmed(chat, recovered); },
  onLost: (chats) => { for (const chat of chats) relayChatLive(chat); },
  onBroken: () => userEvents.recycle(),
});

// The chats this top-level page asks the server to follow: the panes of a visible split (the page's own chat is hidden
// behind them and is not followed), otherwise the page's own chat.
function watchLayout() {
  const split = globalThis.SplitView;
  if (split?.visible?.()) {
    const panes = split.state().panes;
    return { chats: panes.map((pane) => ({ agentId: pane.agentId, chatId: pane.chatId })), focus: split.state().focus };
  }
  const own = state.user && state.agentId && state.chatId && !chatPruned(state.agentId, state.chatId) ? [{ agentId: state.agentId, chatId: state.chatId }] : [];
  return { chats: own, focus: null };
}

const isOwnChat = (chat) => !globalThis.SplitView?.visible?.() && chat.agentId === state.agentId && chat.chatId === state.chatId;

// Tells the pane showing `chat` (or all, for no chat) whether the stream follows it now.
function relayChatLive(chat, recovered = false) {
  if (!state.user) return;
  const split = globalThis.SplitView;
  const base = { action: "chat-live", user: state.user.id, conn: chatWatch.epoch(), legacy: chatsLegacy };
  split?.relay?.(chat.agentId, chat.chatId, { ...base, agentId: chat.agentId, chatId: chat.chatId, live: chatWatch.confirmed(watchKey(chat)), recovered });
}

if (!IS_PANE && globalThis.SplitView) globalThis.SplitView.paneReady = (pane) => { if (pane) relayChatLive(pane); };   // a frame that loads after the subscription was confirmed hears of it

function chatConfirmed(chat, recovered) {
  if (isOwnChat(chat)) chatLiveChanged(recovered);
  else relayChatLive(chat, recovered);
}

function dispatchChatNotice(chat, kinds) {
  if (isOwnChat(chat)) { applyChatNotice(kinds); return; }
  if (!state.user) return;
  globalThis.SplitView?.relay?.(chat.agentId, chat.chatId, { action: "chat-notice", user: state.user.id, conn: chatWatch.epoch(), agentId: chat.agentId, chatId: chat.chatId, kinds });
}

function userEventsHealthy() {
  if (IS_PANE) return paneEvents.healthy && Date.now() - paneEvents.at < USER_EVENTS_PANE_FRESH_MS;
  return userEvents.healthy();
}

const editingChatTitle = () => Boolean(document.querySelector("#chat-list .rename-input")) || !$("chat-title-input").hidden;

// Runs a batch of notices for `session`: a batch that arrives after the session changed (logout, another login) is dropped.
function runUserEvents(kinds, session = state.session) {
  if (!state.user || document.hidden || session !== state.session) return;
  const actions = userEventActions(kinds, { pane: IS_PANE, settingsBusy: Boolean(state.settingsOriginal) || state.settingsBusy, editingTitle: editingChatTitle() });
  if (actions.deferred.length) deferredEvents = { session, kinds: [...new Set([...(deferredEvents?.session === session ? deferredEvents.kinds : []), ...actions.deferred])] };
  if (actions.chats) { chatListAt = Date.now(); refreshChats().catch(() => {}); }
  if (actions.invitations) { invitationsAt = Date.now(); refreshInvitations(); }
  if (actions.agents) void refreshAgentsAfterTool();
  if (actions.preferences) refreshPreferences({ models: false }).catch(() => {});
  // the open chat's own views: their existing refreshes, once, and not again right after a read of the same thing
  if (actions.tasks && !readRecently(taskPollLast, Date.now())) ensureTaskPolling();
  if (actions.processes && !readRecently(processPanel.last, Date.now())) void pollProcesses(true);
}

if (IS_PANE) {
  window.addEventListener("message", (event) => {
    const chatMessage = paneChatMessage(event, { origin: window.location.origin, parent: window.parent, user: state.user?.id });
    if (chatMessage) { paneChatReceived(chatMessage); return; }
    const message = paneEventsMessage(event, { origin: window.location.origin, parent: window.parent });
    if (!message) return;
    paneEvents.healthy = message.healthy;
    paneEvents.at = Date.now();
    patchChatRows(message.rows);
    const session = state.session;
    if (message.kinds.length) setTimeout(() => runUserEvents(message.kinds, session), Math.random() * 300);  // panes do not all ask at once
  });
}

document.addEventListener("visibilitychange", () => userEvents?.sync());
window.addEventListener("offline", () => userEvents?.sync());   // the stream is closed at once, not left to time out
window.addEventListener("online", () => { userEvents?.online(); userEvents?.sync(); });

setInterval(() => {
  chatListTick += 1;
  userEvents?.sync();
  const healthy = userEventsHealthy();
  if (!IS_PANE && healthy) globalThis.SplitView?.broadcast?.({ action: "events", healthy: true, kinds: [] });  // keeps the panes' trust fresh
  if (!healthy) rearmIdleTaskPoll();
  if (browserOffline() || document.hidden || !state.user || document.querySelector("#chat-list .rename-input") || !$("chat-title-input").hidden) return;
  const now = Date.now();
  if (deferredEvents) {
    const held = deferredEvents;
    deferredEvents = null;
    runUserEvents(held.kinds, held.session);   // held back again if the settings are still open
  }
  if (listPollDue({ pane: IS_PANE, tick: chatListTick, healthy, now, last: chatListAt, healthyMs: CHAT_LIST_PUSH_POLL_MS })) {
    chatListAt = now;
    refreshChats().catch(() => {});
  }
  // the invitations are the owner page's
  if (!IS_PANE && listPollDue({ pane: false, tick: chatListTick, healthy, now, last: invitationsAt, healthyMs: INVITATIONS_PUSH_POLL_MS })) {
    invitationsAt = now;
    refreshInvitations();
  }
}, 4000);

// Any open chat: what another member of a shared agent, or the same person on another device or tab, sends and the
// streaming reply show here at once. The server pushes a
// change notice over one EventSource per page (only while the tab is visible); each notice runs the same check as the
// poll of the open chat's summary, which stays as a slow fallback (every LIVE_SYNC_SLOW_MS) while the stream is open and
// healthy and returns to LIVE_SYNC_MS when it fails or closes.
const LIVE_SYNC_MS = 1500;
const LIVE_SYNC_SLOW_MS = 15000;
const LIVE_SYNC_RETRY_MS = 15000;
const liveSync = { key: null, seen: null, busy: false, source: null, sourceKey: null, last: 0, retryAt: 0 };

// How often the summary poll runs (pure): slow while the push stream is open, else fast.
function liveSyncDelay(streamOpen) {
  return streamOpen ? LIVE_SYNC_SLOW_MS : LIVE_SYNC_MS;
}

function liveSyncClose() {
  liveSync.source?.close();
  liveSync.source = null;
  liveSync.sourceKey = null;
}

// The open chat is followed by the person's one event stream (see createChatWatch): this page's own chat when it owns the
// view, the pane's chat through its parent. Only a server without chat subscriptions keeps the per-chat stream below.
const paneChat = { conn: 0, live: false, legacy: false, key: null };

function chatLive() {
  if (liveSync.source) return true;
  if (!state.agentId || !state.chatId) return false;
  const key = chatKey(state.agentId, state.chatId);
  return IS_PANE ? paneChat.live && paneChat.key === key : chatWatch.confirmed(key);
}

// The chat just became followed (or followed again): read what the connection may not have told.
function chatLiveChanged(recovered) {
  void refreshMessageQueue();
  if (recovered || Date.now() - liveSync.last > LIVE_SYNC_MS) void liveSyncCheck(true);
}

// What a batch of notices for the open chat makes this page do: a queue change and a stored turn in one batch do both.
function applyChatNotice(kinds) {
  const actions = chatNoticeActions(kinds);
  if (actions.queue) void refreshMessageQueue();
  if (actions.check) void liveSyncCheck(true);
}

// A pane hears from its parent whether (and what) its chat is followed. Older connections' messages are ignored.
function paneChatReceived(message) {
  if (message.conn < paneChat.conn) return;
  paneChat.conn = message.conn;
  const key = chatKey(message.agentId, message.chatId);
  if (message.action === "chat-live") {
    paneChat.legacy = message.legacy === true;
    paneChat.live = message.live === true;
    paneChat.key = key;
    if (!message.live && !message.legacy) return;
    if (message.live && key === chatKey(state.agentId, state.chatId)) chatLiveChanged(message.recovered === true);
    return;
  }
  if (paneChat.key !== key || key !== chatKey(state.agentId, state.chatId)) return;   // `gone` arrives after the chat stopped being live
  applyChatNotice(message.kinds);
}

// Keeps the per-chat stream only where the server has no chat subscriptions.
function liveSyncStream() {
  const legacy = IS_PANE ? paneChat.legacy : chatsLegacy;
  const key = legacy && state.user && state.chatId && !document.hidden && (IS_PANE || !globalThis.SplitView?.visible?.()) && !chatPruned(state.agentId, state.chatId) ? chatKey(state.agentId, state.chatId) : null;
  if (liveSync.sourceKey !== key) liveSyncClose();
  if (!key || liveSync.source || Date.now() < liveSync.retryAt || typeof EventSource === "undefined") return;
  const agentId = state.agentId;
  const chatId = state.chatId;
  const source = new EventSource(chatsUrl(`/${chatId}/events`));
  liveSync.source = source;
  liveSync.sourceKey = key;
  source.onopen = () => { if (liveSync.source === source) void refreshMessageQueue(); };
  source.addEventListener("change", (event) => {
    if (liveSync.source !== source || agentId !== state.agentId || chatId !== state.chatId) return;
    if (isQueueChange(event.data)) void refreshMessageQueue();
    else void liveSyncCheck(true);
  });
  source.onerror = () => {  // closed, unreachable or 404: fall back to the fast poll, which handles a lost chat
    if (liveSync.source !== source) return;
    liveSyncClose();
    liveSync.retryAt = Date.now() + LIVE_SYNC_RETRY_MS;
  };
}

function isQueueChange(data) {
  try { return JSON.parse(data)?.kind === "queue"; } catch { return false; }
}

function rememberLiveSummary(agentId, chatId, chat) {
  liveSync.key = chatKey(agentId, chatId);
  liveSync.seen = { turns: chat.turns, active: Boolean(chat.active) };
}

async function liveSyncCheck(pushed = false) {
  if (document.hidden || !state.user || !state.chatId || state.modelBusy || liveSync.busy) return;
  if (!IS_PANE && globalThis.SplitView?.visible?.()) return;   // the page's own chat is hidden behind the columns: its panes look after theirs
  if (chatPruned(state.agentId, state.chatId)) return;
  const agentId = state.agentId;
  const chatId = state.chatId;
  if (!pushed && Date.now() - liveSync.last < liveSyncDelay(chatLive())) return;
  // this page's own reply is running: its reader owns the view and the answer would be dropped below; the end of the reply
  // settles the summary (rememberLiveSummary) and a change after it still comes as its own notice or poll
  if (isGenerating(agentId, chatId)) return;
  const key = chatKey(agentId, chatId);
  const session = state.session;
  liveSync.busy = true;
  liveSync.last = Date.now();
  if (!pushed) void refreshMessageQueue();  // recover from missed events or an unavailable SSE connection
  try {
    const data = await api(chatsUrl(`/${chatId}?limit=1`));
    if (session !== state.session || key !== chatKey(state.agentId, state.chatId)) return;
    const current = { turns: data.chat.turns, active: Boolean(data.chat.active) };
    const previous = liveSync.key === key ? liveSync.seen : null;
    // A reply may finish and auto-drain while our reader still owns the view: do not lose that change.
    if (isGenerating(agentId, chatId)) return;
    if (liveSyncAction(previous, current, false) === "reload") await openChatNow(chatId, { keepPosition: true });
    else rememberLiveSummary(agentId, chatId, data.chat);
  } catch (err) {
    if (err?.status === 404) { liveSyncClose(); chatGone(agentId, chatId, session); }  // else: the next tick tries again
  } finally { liveSync.busy = false; }
}

setInterval(() => {
  liveSyncStream();
  void chatWatch?.sync();   // the chats on screen may have changed (opened, replaced, a pane moved on)
  liveSyncCheck();
}, LIVE_SYNC_MS);
document.addEventListener("visibilitychange", () => { if (document.hidden) liveSyncClose(); });

// ---- notifications: the bell, the scans and the display (DOM)
const NOTIFY_STORE = "notifyBell";
const NOTIFY_POLL_MS = 20000;
const notify = { seen: null, since: null, away: false, lastPoll: 0, hintTimer: null };

const NOTIFY_TEST_TIP = "Plays two sounds in a row. The first is used when a reply ends in a chat you are not looking at (or the page is hidden); the second, softer and shorter, when a reply ends in the chat you have open.";
function notifySoundOn() {
  return state.preferences?.notify_sound === true;
}
const notifyAudio = notifyAudioPlayer({
  getCtor: () => window.AudioContext || window.webkitAudioContext,
  sounds: NOTIFY_SOUNDS,
  setTimer: (fn, ms) => setTimeout(fn, ms),
  clearTimer: (id) => clearTimeout(id),
  disabled: () => IS_PANE,   // the main view plays the sound
});
// The browser only lets a page make sound after a user gesture: create or resume the context from one (the switch, the test
// button, the first click or key press of a page that opens with the sound on).
function notifyAudioUnlock() {
  return notifyAudio.unlock();
}
// The single place that makes a sound (see NOTIFY_SOUNDS and notifyAudioPlayer).
function notifySoundPlay(name) {
  return notifyAudio.play(name);
}
document.addEventListener("visibilitychange", () => { if (document.hidden) notifyAudio.suspend(); });
function notifySoundFor(event, fromStream = false) {
  const here = event.kind !== "automation" && event.agent_id === state.agentId && event.id === state.chatId;
  const plan = notifySoundPlan({ kind: event.kind, sound: notifySoundOn(), here, hidden: document.hidden, focused: document.hasFocus() });
  // a reply that ends in the chat being watched is sounded by the stream itself (markReplySeen): the list only sees it late, focused or not
  if (plan && !notifySoundIsDuplicate({ kind: event.kind, here, hidden: document.hidden, fromStream })) notifySoundPlay(plan);
}
document.addEventListener("pointerdown", () => { if (notifySoundOn()) notifyAudioUnlock(); });
document.addEventListener("keydown", () => { if (notifySoundOn()) notifyAudioUnlock(); });

function notifyPermission() {
  return notifySupported(window) ? Notification.permission : "denied";
}
function notifyStored() {
  try { return localStorage.getItem(NOTIFY_STORE); } catch { return null; }
}
function notifyActive() {
  return notifyBellOn(notifyStored(), notifyPermission(), notifySupported(window));
}
function notifyPageAway() {
  return document.hidden || !document.hasFocus();
}
function renderNotifyBell() {
  const button = $("notify-toggle");
  const browser = notifyActive();
  $("notify-browser").disabled = !notifySupported(window);
  $("notify-browser-note").hidden = notifySupported(window);
  const on = browser || notifySoundOn();
  button.innerHTML = on ? ICONS.bell : ICONS.bellOff;
  button.setAttribute("aria-expanded", String(!$("notify-menu").hidden));
  const label = tr(browser ? "Notifications on (only while this page is in the background)" : notifySoundOn() ? "Sound on" : "Notifications off");
  button.title = label;
  button.setAttribute("aria-label", label);
  $("notify-browser").checked = browser;
  $("notify-sound").checked = notifySoundOn();
}
function setNotifyMenuOpen(open) {
  $("notify-menu").hidden = !open;
  $("notify-toggle").setAttribute("aria-expanded", String(open));
}
function notifyHint(text) {
  const box = $("notify-hint");
  box.textContent = tr(text);
  box.hidden = false;
  clearTimeout(notify.hintTimer);
  notify.hintTimer = setTimeout(() => { box.hidden = true; }, 7000);
}
function notifyStore(on) {
  try { localStorage.setItem(NOTIFY_STORE, on ? "on" : "off"); } catch { /* storage may be blocked */ }
}
async function notifyBellPressed() {
  const action = notifyBellClick(notifyPermission(), notifyActive());
  if (action === "denied") notifyHint("The browser blocked notifications for this site. Allow them in the browser settings.");
  else if (action === "request") {
    let result = "default";
    try { result = await Notification.requestPermission(); } catch { /* an old browser: the callback form is not supported */ }
    if (result === "granted") notifyStore(true);
    else if (result === "denied") notifyHint("The browser blocked notifications for this site. Allow them in the browser settings.");
  } else notifyStore(action === "on");
  notify.seen = null;
  renderNotifyBell();
}

async function notifyShow(event) {
  if (typeof IS_PANE !== "undefined" && IS_PANE) return;
  notifySoundFor(event);  // independent of the browser permission
  if (!notifyShouldShow({
    kind: event.kind, bell: notifyActive(), supported: notifySupported(window), permission: notifyPermission(),
    hidden: document.hidden, focused: document.hasFocus(),
  })) return;
  const content = notifyContent(event.kind, event.title || (event.kind === "automation" ? "" : tr("New chat")), tr, event.agent_id, event.id,
    (state.user?.agents || []).find((a) => a.id === event.agent_id)?.name);
  const options = { body: content.body, tag: content.tag, data: content.data, icon: "/static/icons/icon-192.png" };
  try {
    const registration = "serviceWorker" in navigator ? await navigator.serviceWorker.getRegistration() : null;
    if (registration?.showNotification) await registration.showNotification(content.title, options);
    else {
      const shown = new Notification(content.title, options);
      shown.onclick = () => { shown.close(); notifyOpen(content.data); };
    }
  } catch (err) {
    console.warn("notification not shown", err);
  }
}
// A click on a notification: focus the app and open that chat, or the automations dialog.
function notifyOpen(data) {
  window.focus();
  if (!state.user || !data) return;
  if (data.kind === "automation") $("tasks-open").click();
  else if (data.agent_id && data.id) openChatFromList({ agent_id: data.agent_id, id: data.id });
}
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.addEventListener("message", (event) => {
    if (event.data?.type === "OPEN_FROM_NOTIFICATION") notifyOpen(event.data);
  });
}

// Called with every chat list the page loads (the visible poll and the background poll).
function notifyScan(chats) {
  const { events, next } = notifyChatChanges(notify.seen, chats);
  notify.seen = next;
  for (const event of events) notifyShow(event);
}

// Automations run without any page: a page that is away asks the server what ended since its marker.
async function notifyPoll() {
  if (IS_PANE || !state.user || !(notifyActive() || notifySoundOn()) || !notifyPageAway()) return;
  notify.lastPoll = Date.now();
  try {
    if (document.hidden) notifyScan(await fetchChatList());
    const data = await api(`/api/automations/events${notify.since ? `?since=${encodeURIComponent(notify.since)}` : ""}`);
    notify.since = data.now;
    for (const item of data.events) notifyShow({ kind: "automation", id: item.automation_id, title: item.title });
  } catch { /* offline or logged out: the next poll tries again */ }
}
// When the page goes away the marker restarts from the server's clock, so what finished while it was watched is not announced.
function notifyAwayCheck() {
  if (typeof IS_PANE !== "undefined" && IS_PANE) return;
  const away = notifyPageAway();
  if (away && !notify.away) notify.since = null;
  notify.away = away;
  if (away && (notify.since === null || Date.now() - notify.lastPoll >= NOTIFY_POLL_MS)) notifyPoll();
}
$("notify-toggle").addEventListener("click", () => setNotifyMenuOpen($("notify-menu").hidden));
$("notify-browser").addEventListener("change", notifyBellPressed);
$("notify-sound").addEventListener("change", async () => {
  const box = $("notify-sound");
  const want = box.checked;
  box.disabled = true;
  if (want) notifyAudioUnlock();  // inside the click: the browser allows sound from now on
  try {
    const preferences = await api("/api/preferences", { method: "PATCH", body: JSON.stringify({ notify_sound: want }) });
    state.preferences = { ...state.preferences, notify_sound: preferences.notify_sound };
    if (!preferences.notify_sound) notifyAudio.close();   // switched off: release the audio output for good
    notify.seen = null;
  } catch (err) {
    notifyHint(err.message);
  } finally {
    box.disabled = false;
    renderNotifyBell();
  }
});
$("notify-sound-test").addEventListener("click", () => {
  notifyAudioUnlock();
  setTimeout(() => { notifySoundPlay("away"); setTimeout(() => notifySoundPlay("here"), 500); }, 0);
});
closeOnOutsidePress({ contains: (node) => $("notify-menu").contains(node) || $("notify-toggle").contains(node) },
  () => !$("notify-menu").hidden, () => setNotifyMenuOpen(false));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !$("notify-menu").hidden) { setNotifyMenuOpen(false); $("notify-toggle").focus(); }
});
document.addEventListener("visibilitychange", notifyAwayCheck);
window.addEventListener("blur", notifyAwayCheck);
window.addEventListener("focus", notifyAwayCheck);
setInterval(notifyAwayCheck, 5000);
renderNotifyBell();
// ---- end notifications (DOM)
