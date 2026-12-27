// Appearance: accent colour, a user preference kept on the server (synced by app.js) with a local copy in localStorage
// (like the light/dark theme) so it is applied without network and applied as data-accent on <html>.
// The accent is one of the named swatches or "custom": any colour picked with the colour input, whose variables are derived
// here for the current theme (kept at least AA, 4.5:1, against the theme's surfaces, like the swatches).
// A custom background colour works the same way, with one optional slot per theme (dark and light): the active theme (the
// toggle, or the system setting when automatic) applies its own slot and never changes because of it. The slot is the base, so
// the text colours follow the theme, and the surfaces, borders and code background are derived from the colour as inline variables.
// This file is loaded synchronously in <head>, so the saved values are applied before first paint (no flash).
(() => {
  "use strict";
  const ACCENTS = ["pink", "blue", "orange", "green", "violet", "cyan"];
  const ACCENT_KEY = "recall.accent";
  const CUSTOM_KEY = "recall.accentColor";
  const DEFAULT_CUSTOM = "#ff6b9d";
  const BG_KEYS = { dark: "recall.bgDark", light: "recall.bgLight" };
  const THEMES = ["dark", "light"];
  // the single background of earlier versions (colour + base) is not migrated: its keys are just removed
  for (const old of ["recall.bgColor", "recall.bgMode"]) { try { localStorage.removeItem(old); } catch { /* private mode */ } }
  const BG_TEXT = { dark: { text: "#ededed", muted: "#a8a8a8" }, light: { text: "#161616", muted: "#4a4a45" } };
  const BG_VARIABLES = ["--bg", "--panel", "--raised", "--side", "--code-bg", "--line", "--line-strong", "--text", "--muted"];
  // one click sets the colour of its slot: five dark and five light examples
  const BACKGROUND_PRESETS = [
    { name: "Deep navy", color: "#010911", mode: "dark" }, { name: "Midnight blue", color: "#1b2a41", mode: "dark" },
    { name: "Forest green", color: "#14261f", mode: "dark" }, { name: "Plum", color: "#2a1a2e", mode: "dark" },
    { name: "Slate", color: "#1f2933", mode: "dark" },
    { name: "Off-white", color: "#fafafa", mode: "light" }, { name: "Cream", color: "#f5ecd7", mode: "light" },
    { name: "Mint", color: "#e6f2ec", mode: "light" }, { name: "Ice blue", color: "#e8eef7", mode: "light" },
    { name: "Lavender", color: "#efeaf6", mode: "light" },
  ];
  const HEX = /^#[0-9a-f]{6}$/i;
  const MIN_CONTRAST = 4.5;
  // the surfaces text sits on, by theme (the values of --bg, --panel and --raised in style.css)
  const SURFACES = { dark: ["#010911", "#0b131b", "#151d24"], light: ["#fafaf8", "#ffffff", "#ebebe6"] };
  const ON_ACCENT = { dark: "#0f0f14", light: "#ffffff" };
  const VARIABLES = ["--accent", "--accent-strong", "--on-accent", "--accent-soft"];
  const root = document.documentElement;

  const read = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
  const write = (key, value) => { try { localStorage.setItem(key, value); } catch { /* private mode: the choice lasts for this page only */ } };

  // ---- colour maths (sRGB, WCAG relative luminance)
  const toRgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const toHex = (rgb) => "#" + rgb.map((v) => Math.round(Math.min(255, Math.max(0, v))).toString(16).padStart(2, "0")).join("");
  const luminance = (hex) => {
    const [r, g, b] = toRgb(hex).map((v) => { const c = v / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const contrast = (a, b) => { const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };
  const toHsl = (hex) => {
    const [r, g, b] = toRgb(hex).map((v) => v / 255);
    const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2, d = max - min;
    if (d === 0) return [0, 0, l];
    const s = d / (1 - Math.abs(2 * l - 1));
    const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return [(h * 60 + 360) % 360, s, l];
  };
  const fromHsl = (h, s, l) => {
    const c = (1 - Math.abs(2 * l - 1)) * s, x = c * (1 - Math.abs(((h / 60) % 2) - 1)), m = l - c / 2;
    const [r, g, b] = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x] : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x];
    return toHex([(r + m) * 255, (g + m) * 255, (b + m) * 255]);
  };
  const toHsv = (hex) => {
    const [r, g, b] = toRgb(hex).map((v) => v / 255);
    const max = Math.max(r, g, b), d = max - Math.min(r, g, b);
    let h = 0;
    if (d) { h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4; h = (h * 60 + 360) % 360; }
    return [h, max ? d / max : 0, max];
  };
  const fromHsv = (h, s, v) => {
    const hh = ((h % 360) + 360) % 360, c = v * s, x = c * (1 - Math.abs(((hh / 60) % 2) - 1)), m = v - c;
    const [r, g, b] = hh < 60 ? [c, x, 0] : hh < 120 ? [x, c, 0] : hh < 180 ? [0, c, x] : hh < 240 ? [0, x, c] : hh < 300 ? [x, 0, c] : [c, 0, x];
    return toHex([(r + m) * 255, (g + m) * 255, (b + m) * 255]);
  };
  const mix = (a, b, share) => toHex(toRgb(a).map((v, i) => v * share + toRgb(b)[i] * (1 - share)));
  const worst = (hex, surfaces) => Math.min(...surfaces.map((surface) => contrast(hex, surface)));

  // The variables of a custom background: the colour is --bg; panels and raised areas move away from it (lighter on a dark base,
  // toward white and then darker on a light one), the side bar and code blocks sit a step below, borders are tints of the text.
  function backgroundVariables(hex, mode) {
    const [white, black] = ["#ffffff", "#000000"];
    const dark = mode === "dark";
    const { text, muted: baseMuted } = BG_TEXT[mode];
    const raised = dark ? mix(white, hex, 0.08) : mix(black, hex, 0.06);
    let muted = baseMuted;
    for (let share = 0; share <= 1 && contrast(muted, raised) < MIN_CONTRAST; share += 0.1) muted = mix(text, baseMuted, share);
    return {
      "--bg": hex,
      "--panel": dark ? mix(white, hex, 0.04) : mix(white, hex, 0.6),
      "--raised": raised,
      "--side": dark ? mix(black, hex, 0.2) : mix(black, hex, 0.03),
      "--code-bg": dark ? mix(black, hex, 0.35) : mix(black, hex, 0.05),
      "--line": dark ? mix(white, hex, 0.14) : mix(black, hex, 0.12),
      "--line-strong": dark ? mix(white, hex, 0.4) : mix(black, hex, 0.45),
      "--text": text,
      "--muted": muted,
    };
  }

  // The accent variables for a picked colour in a theme: the colour itself when it reads well on the surfaces, else the same hue
  // and saturation with its lightness moved (lighter on dark, darker on light) just until it does.
  function accentVariables(hex, theme) {
    const surfaces = surfacesFor(theme);
    const [h, s, l0] = toHsl(hex);
    const step = theme === "dark" ? 0.01 : -0.01;
    let l = l0, accent = hex;
    for (let i = 0; i < 100 && worst(accent, surfaces) < MIN_CONTRAST; i++) { l = Math.min(1, Math.max(0, l + step)); accent = fromHsl(h, s, l); }
    const strong = fromHsl(h, s, Math.min(1, Math.max(0, l + (theme === "dark" ? 0.08 : -0.08))));
    const onAccent = contrast(accent, ON_ACCENT.dark) >= contrast(accent, ON_ACCENT.light) ? ON_ACCENT.dark : ON_ACCENT.light;
    return {
      "--accent": accent,
      "--accent-strong": worst(strong, surfaces) >= worst(accent, surfaces) ? strong : accent,
      "--on-accent": onAccent,
      "--accent-soft": mix(accent, surfaces[0], theme === "dark" ? 0.16 : 0.1),
    };
  }

  const surfacesFor = (theme) => {
    if (!background[theme]) return SURFACES[theme];
    const variables = backgroundVariables(background[theme], theme);
    return [variables["--bg"], variables["--panel"], variables["--raised"]];
  };
  const prefersLight = () => { try { return matchMedia("(prefers-color-scheme: light)").matches; } catch { return false; } };
  const currentTheme = () => (root.dataset.theme === "light" || (!root.dataset.theme && prefersLight()) ? "light" : "dark");
  // "gold" was a swatch before it became "orange": a saved choice keeps working
  const accentId = (value) => (value === "gold" ? "orange" : value);
  const validColour = (value) => (HEX.test(value ?? "") ? value.toLowerCase() : null);

  let custom = validColour(read(CUSTOM_KEY)) ?? DEFAULT_CUSTOM;
  // the custom background of each theme: a colour, or null for that theme's own background
  const background = { dark: null, light: null };

  function applyBackground() {
    for (const name of BG_VARIABLES) root.style.removeProperty(name);
    const theme = currentTheme(), color = background[theme];
    if (!color) { delete root.dataset.bg; return; }
    root.dataset.bg = theme;
    for (const [name, value] of Object.entries(backgroundVariables(color, theme))) root.style.setProperty(name, value);
  }
  function setBackground(theme, color) {
    background[theme] = validColour(color);
    applyBackground();
    if (root.dataset.accent === "custom") applyCustom();
  }
  const setBackgrounds = (dark, light) => {
    background.dark = validColour(dark);
    background.light = validColour(light);
    applyBackground();
    if (root.dataset.accent === "custom") applyCustom();
  };
  const forget = (key) => { try { localStorage.removeItem(key); } catch { /* idem */ } };
  setBackgrounds(read(BG_KEYS.dark), read(BG_KEYS.light));

  function clearCustomVariables() { for (const name of VARIABLES) root.style.removeProperty(name); }
  function applyCustom() {
    const variables = accentVariables(custom, currentTheme());
    for (const [name, value] of Object.entries(variables)) root.style.setProperty(name, value);
  }
  function setAccent(accent) {
    accent = accentId(accent);
    if (accent === "custom") {
      root.dataset.accent = "custom";
      applyCustom();
      return;
    }
    clearCustomVariables();
    root.dataset.accent = ACCENTS.includes(accent) ? accent : "pink";
  }

  setAccent(read(ACCENT_KEY));

  // The accent is also a user preference on the server (synced across devices): app.js reads the local copy with `snapshot`,
  // applies the server's values with `apply`, and is told with `onChange` when the user picks another accent.
  const listeners = [];
  let repaint = () => {};
  const notify = () => { for (const listener of listeners) { try { listener(snapshot()); } catch { /* best effort */ } } };
  const snapshot = () => {
    const accent = accentId(read(ACCENT_KEY));
    return { accent: accent === "custom" || ACCENTS.includes(accent) ? accent : null, accent_color: validColour(read(CUSTOM_KEY)), background_dark: validColour(read(BG_KEYS.dark)), background_light: validColour(read(BG_KEYS.light)) };
  };
  // texts the panel draws itself (notes, preset names) go through `translate`, which app.js replaces once the language is known
  const t = (text) => globalThis.recallAppearance.translate(text);
  globalThis.recallAppearance = {
    snapshot,
    translate: (text) => text,
    presets: BACKGROUND_PRESETS,
    onChange: (listener) => { listeners.push(listener); },
    // apply values from the server (keys left out or null are kept) and refresh the local copy
    apply({ accent, accent_color: colour, background_dark: bgDark, background_light: bgLight } = {}, { background: replaceBackground = false } = {}) {
      if (bgDark !== undefined || bgLight !== undefined || replaceBackground) {
        const dark = validColour(bgDark), light = validColour(bgLight);
        if (dark) write(BG_KEYS.dark, dark); else forget(BG_KEYS.dark);
        if (light) write(BG_KEYS.light, light); else forget(BG_KEYS.light);
        setBackgrounds(dark, light);
      }
      const picked = validColour(colour);
      if (picked) { custom = picked; write(CUSTOM_KEY, picked); }
      const named = accentId(accent);
      if (named === "custom" || ACCENTS.includes(named)) { setAccent(named); write(ACCENT_KEY, named); }
      repaint();
    },
  };

  // Another document of this app on the same origin (a split-view pane, another tab) changed the choice: the storage event fires
  // here, not there, so take the new values from the local copy and apply them at once, without a reload.
  const STORED_KEYS = [ACCENT_KEY, CUSTOM_KEY, BG_KEYS.dark, BG_KEYS.light];
  try {
    addEventListener("storage", (event) => {
      if (event.key !== null && !STORED_KEYS.includes(event.key)) return;
      custom = validColour(read(CUSTOM_KEY)) ?? DEFAULT_CUSTOM;
      setBackgrounds(read(BG_KEYS.dark), read(BG_KEYS.light));
      setAccent(read(ACCENT_KEY));
      repaint();
    });
  } catch { /* no window events: the next load applies it */ }

  // the derived variables depend on the theme: recompute when it changes (the toggle, or the system setting when automatic)
  const retheme = () => {
    // the theme changed: its own slot (or its own default background) applies
    applyBackground();
    if (root.dataset.accent === "custom") applyCustom();
    paintBackground();
  };
  let paintBackground = () => {};
  try { new MutationObserver(retheme).observe(root, { attributes: true, attributeFilter: ["data-theme"] }); } catch { /* no observer: the next load applies it */ }
  try { matchMedia("(prefers-color-scheme: light)").addEventListener("change", retheme); } catch { /* idem */ }

  // One colour picker (square + hue slider + hex field in a panel opened by a round button) serves both the accent and the background.
  // `get` returns the current colour or null; `set(hex)` is called with each pick; `describe(hex)` gives the note under the picker.
  function colourPicker(prefix, { trigger, get, set, describe, extra, fallback = DEFAULT_CUSTOM }) {
    const $ = (id) => document.getElementById(id);
    const panel = $(`${prefix}-panel`), area = $(`${prefix}-sv`), thumb = $(`${prefix}-sv-thumb`);
    const hue = $(`${prefix}-hue`), hexField = $(`${prefix}-hex`), preview = $(`${prefix}-preview`), note = $(`${prefix}-note`);
    let hsv = toHsv(get() ?? fallback);
    const colour = () => get() ?? fallback;
    const paint = (fromHexField = false) => {
      extra?.(colour());
      if (trigger) trigger.style.background = colour();
      if (!panel) return;
      const [h, s, v] = hsv;
      area.style.setProperty("--h", String(Math.round(h)));
      thumb.style.left = `${s * 100}%`;
      thumb.style.top = `${(1 - v) * 100}%`;
      hue.value = String(Math.round(h));
      if (!fromHexField) hexField.value = get() ?? "";
      const shown = describe(get());
      preview.style.background = shown.preview;
      note.textContent = shown.note;
    };
    const commit = (fromHexField = false) => { set(fromHsv(...hsv)); paint(fromHexField); };
    const sync = () => { hsv = toHsv(colour()); paint(); };
    if (trigger && panel) {
      const toggle = (open) => { panel.hidden = !open; trigger.setAttribute("aria-expanded", String(open)); };
      trigger.addEventListener("click", () => toggle(panel.hidden));
      panel.addEventListener("keydown", (event) => { if (event.key === "Escape") { toggle(false); trigger.focus?.(); } });

      // saturation (x) and brightness (y) on the square; arrows move 1%, with Shift 10%
      const pick = (event) => {
        const box = area.getBoundingClientRect();
        const clamp = (value) => Math.min(1, Math.max(0, value));
        hsv = [hsv[0], clamp((event.clientX - box.left) / (box.width || 1)), clamp(1 - (event.clientY - box.top) / (box.height || 1))];
        commit();
      };
      area.addEventListener("pointerdown", (event) => { area.setPointerCapture?.(event.pointerId); area.dragging = true; pick(event); });
      area.addEventListener("pointermove", (event) => { if (area.dragging) pick(event); });
      const stop = () => { area.dragging = false; };
      area.addEventListener("pointerup", stop);
      area.addEventListener("pointercancel", stop);
      area.addEventListener("keydown", (event) => {
        const amount = event.shiftKey ? 0.1 : 0.01;
        const move = { ArrowLeft: [-amount, 0], ArrowRight: [amount, 0], ArrowUp: [0, amount], ArrowDown: [0, -amount] }[event.key];
        if (!move) return;
        event.preventDefault();
        hsv = [hsv[0], Math.min(1, Math.max(0, hsv[1] + move[0])), Math.min(1, Math.max(0, hsv[2] + move[1]))];
        commit();
      });
      hue.addEventListener("input", () => { hsv = [Number(hue.value) % 360, hsv[1], hsv[2]]; commit(); });
      hexField.addEventListener("input", () => {
        const typed = hexField.value.trim();
        const hex = validColour(typed.startsWith("#") ? typed : `#${typed}`);
        if (!hex) return;
        const [h, s, v] = toHsv(hex);
        hsv = [s && v ? h : hsv[0], s, v];   // grey and black carry no hue: keep the one on the slider
        commit(true);
      });
    }
    return { paint, sync };
  }

  document.addEventListener("DOMContentLoaded", () => {
    const $ = (id) => document.getElementById(id);
    const radios = [...document.querySelectorAll('input[name="accent"]')];
    const customSwatch = $("appearance-accent-custom");

    const accentPicker = colourPicker("accent", {
      trigger: $("appearance-accent-color"),
      get: () => custom,
      set: (hex) => {
        custom = hex;
        setAccent("custom");
        write(CUSTOM_KEY, custom);
        write(ACCENT_KEY, "custom");
        notify();
        for (const radio of radios) radio.checked = radio.value === "custom";
      },
      describe: (hex) => {
        const applied = accentVariables(hex, currentTheme())["--accent"];
        return { preview: applied, note: applied === hex ? "" : t("Adjusted slightly so it stays readable in this theme.") };
      },
      extra: (hex) => { if (customSwatch) { customSwatch.style.setProperty("--d", hex); customSwatch.style.setProperty("--l", hex); } },
    });

    // ---- background colours: one block per theme, each with its presets, the same picker, a reset; applied live and kept like the accent
    const slotUi = THEMES.map((theme) => {
      const id = `background-${theme}`;
      const reset = $(`${id}-reset`), note = $(`${id}-warning`), presetBox = $(`${id}-presets`);
      const buttons = [];
      for (const preset of BACKGROUND_PRESETS) {
        if (!presetBox) break;
        if (preset.mode !== theme) continue;
        const button = document.createElement("button");
        button.type = "button";
        button.className = "bg-preset";
        button.dataset.mode = preset.mode;
        button.dataset.colour = preset.color;
        button.style.background = preset.color;
        button.setAttribute("aria-label", t(preset.name));
        button.title = t(preset.name);
        button.addEventListener("click", () => commit(preset.color));
        presetBox.append(button);
        buttons.push([preset, button]);
      }
      const picker = colourPicker(id, {
        trigger: $(`appearance-${id}`),
        get: () => background[theme],
        fallback: theme === "dark" ? "#010911" : "#fafafa",
        set: (hex) => commit(hex, false),
        describe: (hex) => ({ preview: hex ?? "transparent", note: "" }),
      });
      const paint = () => {
        for (const [preset, button] of buttons) {
          const active = background[theme] === preset.color;
          button.setAttribute("aria-pressed", String(active));
          button.classList.toggle("active", active);
        }
        if (reset) reset.disabled = !background[theme];
        if (note) note.textContent = background[theme] && contrast(BG_TEXT[theme].text, background[theme]) < MIN_CONTRAST ? t("The text may be hard to read on this colour.") : "";
        picker.paint();
      };
      function commit(color, resync = true) {
        setBackground(theme, color);
        if (background[theme]) write(BG_KEYS[theme], background[theme]); else forget(BG_KEYS[theme]);
        if (resync) picker.sync(); else paint();
        accentPicker.paint();
        notify();
      }
      reset?.addEventListener("click", () => commit(null));
      return { paint, sync: picker.sync };
    });
    paintBackground = () => { for (const slot of slotUi) slot.paint(); };

    accentPicker.paint();
    paintBackground();
    repaint = () => {
      accentPicker.sync();
      for (const slot of slotUi) slot.sync();
      paintBackground();
      for (const radio of radios) radio.checked = radio.value === root.dataset.accent;
    };
    for (const radio of radios) {
      radio.checked = radio.value === root.dataset.accent;
      radio.addEventListener("change", () => {
        if (!radio.checked) return;
        setAccent(radio.value);
        write(ACCENT_KEY, radio.value);
        notify();
      });
    }
  });
})();
