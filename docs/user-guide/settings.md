# user settings

The **Settings** button (gear, bottom of the left panel) opens the user settings dialog. They belong to the user, not to an agent, and are
shared with Telegram (`/settings`); agent options live in the [Agents](agents.md) tab. The dialog has a section list on the left (a strip
across the top on narrow screens); only one section shows at a time.

The **search box** above the section list finds a setting by name, description or related words (English or Spanish, accents and small typos are ignored): type "tempratura" or "notif", pick a result with the arrow keys and Enter, and the dialog opens the right section, scrolls to the setting and highlights it. Press `/` or Ctrl+K to focus the box and Esc to clear it. The agent editor has the same box above its settings.

| Section | Settings |
| --- | --- |
| General | show model thinking; show the agent's picture in replies (on by default); **Auto-fold reasoning and tool steps** (on by default, turning it off is kept: reasoning and tool steps are grouped in one collapsible block, "Reasoning and tools · N steps". When a reply finishes and you are at the bottom of the chat, it folds; chats you reopen show it folded. While you read higher up it stays open); **Pasting** (a text pasted into the message box longer than this many characters, default 5000, or lines, default 50, becomes a text file attachment; 0 turns a limit off); your **Profile picture**; theme and accent colour (**Appearance**, applied at once and synced across your devices); language of alerts and errors; **Default agent** (the agent new chats open with when you do not pick one, and the Telegram router's fallback when it is unsure and no core agent is set; empty means the first agent in your list) |
| Models | model profiles, default LLM model and default speech-to-text model (the model picker) |
| Chats & memory | maximum associative memory matches; days to keep disposable chats; approval mode for new chats; **Approval card expiry** (minutes a card waits before it is denied, 0 = it never expires; default from `terminal.approval_timeout_seconds`); the Smart reviewer's instructions |
| Telegram | choose the agent automatically (the orchestrator) and the core agent used when it is unsure (empty: *Same as default agent*) |
| Connections | your own account for each MCP server (see [MCP servers](mcp.md)); it has no Save button |
| Users | only for a user whose maximum level is `admin` (the tab is hidden for everyone else); see [users](#users-administrators-only) |

## model profiles

A profile is always active: every account starts with one profile called `Default`, and exactly one profile is active at a
time (you cannot delete the active one; activate another first). In **Settings > Models**, edit profiles and choose, per
role, whether it follows the active profile, is **fixed** to one model shared by all profiles, or keeps the existing setting.
Use **Subscription usage** beside the composer to switch quickly. The active choice is shared with Telegram. An explicit chat
model still wins; an agent with its own model keeps it unless that agent follows profiles or is fixed to a model.

Profiles can select models for chat, workers (three roles by complexity: low, medium, high), titles, Smart approval review, approval explanations, associative queries,
compaction, dreams, the Telegram agent router, embeddings and speech to text (role `transcription`). Precedence for a role:
the followed profile's value, then the fixed model, then the saved preference (`default_llm_model`, `default_stt_model`;
the preferences screen and the Telegram menu keep writing it, but a fixed value overrides it), then `user.yaml` or the
platform setting. Settings shows the model each role resolves to right now. Embeddings and transcription need an
OpenRouter-served model (or Ollama for embeddings) that you pick by hand; audio is billed to your own key. They do not
change agents' permissions or the models of shared agents. Profiles are stored per account in `model-profiles.json`,
separately from YAML and provider credentials; an older file saved with no active profile is read as `follow: []` with its
first profile active, so the models in use do not change.

## profile picture

**Settings > General > Profile picture** sets your own picture, shown instead of the first letter of your name at the bottom of the left
panel (32 px). **Upload image** takes a PNG, JPEG, WEBP or GIF file of up to 5 MiB and 4096 x 4096 pixels; the server turns it into a PNG of at
most 512 px on its longest side (EXIF rotation applied, metadata removed; SVG is refused). An animated GIF, WEBP or APNG stays animated: it is
stored as an animated WEBP of at most 100 frames, each of at most 512 px. **Remove** goes back to the letter.
**No circle or border** shows the image as it is, with no circle, border or background (meant for transparent PNGs); without it the image
is cropped to fill the accent-bordered circle. Like Appearance, these apply at once and do not count as unsaved changes; the style is
saved as `avatar_style` in `preferences.json`. The file is `data/<user>/.avatars/_user.png`. Agents get their own picture in the
[agent form](agents.md).

## defaults and reset

Each row shows its help text, the control, a muted **Default: X** line (the effective default, so a number says for example `3 matches`
and the allowed range) and a **↺** button (*Reset to default*) enabled only while the value differs from the default. Defaults are returned
by `GET /api/preferences` in a `defaults` object; see the [preferences API](../reference/user-yaml.md#preferences-api).

A setting you never changed is stored as nothing, and a reset stores nothing again: it saves `null` for the associative matches, the
disposable days, the orchestrator switch, the default agent, the core agent and the default models, so they keep following the application (or your
`user.yaml` models) if the default changes later. Theme, language, show model thinking and show the agent's picture always hold a value, so a reset puts the
default value back. The theme and the accent colour apply immediately and are saved to your account at once; the other settings are applied by **Save settings**.

## numbers, saving and leaving

Numbers use a field with **−** / **+** buttons and a unit. Enter or leaving the field commits the value; a value outside the range is
moved to the nearest bound with a message under the field, and text that is not a whole number blocks saving.

Changes are saved with **Save settings**, which is enabled only when something changed; edits to the model profiles are saved by the same button. A line next to it counts the unsaved changes and a dot
on a section tab shows which section holds them; after saving, **Saved** appears and the dialog stays open. Closing the dialog (the close
button or Escape) with unsaved changes asks for confirmation first.

## appearance and art slots

**Settings > General > Appearance** holds choices applied at once, which do not count as unsaved changes. They are saved in `preferences.json` (`theme`, `accent`, `accent_color`, `background_dark`, `background_light`),
so every device you sign in on shows the same look, and each browser keeps a copy in `localStorage` so the page is painted before it loads.
On start the account's values win; a browser's own values are uploaded once if the account has none. Saving is best effort (no error if offline):

- **Theme**: system, light or dark (the Theme row above it).
- **Accent colour**: pink (default), blue, orange, green, violet or cyan (a saved "gold" now loads as orange). It colours the primary buttons, the active-chat bookmark, links and
  focus rings. Each colour has a dark-theme and a light-theme value, and every text/background pair is at least 4.5:1 (WCAG AA); `tests/web/test_web_theme.py` checks it.
- **Dark background** and **Light background**: one optional custom background for each theme. Each has its own five **presets** (the first dark one, Deep navy, is also the dark theme's
  own background), the same picker as the accent (square, hue slider, hex field) and a **Reset**. The Theme choice (the toggle in the sidebar, or System, which follows the OS)
  decides which theme is on, and that theme applies its own slot: with only the dark one set, the light theme keeps its own background, and the toggle always works. The slot is the
  base, so the text colour follows the theme, and the panels, side bar, code blocks and borders are derived from the colour (lighter or darker steps of it). It applies as you change it; a custom accent is
  kept readable on it. `background_dark` and `background_light` are `#rrggbb`; empty means that theme's own background. A colour far from its theme (for example a light colour in the dark slot)
  shows a note that the text may be hard to read. The older single background (`background_color` and `background_mode`) is no longer read: those keys are ignored if a file still has them.

The page sets `data-accent` and `data-theme` on `<html>` before first paint (`static/appearance.js`, loaded as a normal
script, so no inline script is needed). Fonts (Fraunces, Inter, Geist Mono) are served from `static/fonts/`, so the page makes no request
to any other site; their licence (SIL Open Font License 1.1) is in `static/fonts/LICENSES.md`. The login art (arch and capital) lives in
`static/art/`; `static/art/README.md` lists each slot, its size and how to swap it.

## code blocks in replies

Every fenced code block in a reply has a header with its language (`text` when the fence names none) and a **Copy** button that copies only the code. The button briefly reads "Copied", or "Failed to copy" if the browser refuses. It also works on plain `http://` pages, where the browser has no clipboard API. Blocks with a known language (Python, JavaScript, TypeScript, JSON, shell, YAML, HTML/XML, CSS, SQL, Markdown, diff, Dockerfile, INI/TOML) are coloured with the bundled highlight.js (`static/vendor/`, BSD-3-Clause); the language is never guessed, and a block still being written is coloured once its fence closes. Long lines scroll sideways.

## providers

The **Providers** tab holds what each provider needs from you:

- **Claude subscription**: shows whether you are signed in (and your plan). *Sign in* or *Sign in again* gives a link; open
  it, sign in to Claude and paste the code. Use it when the login expires. Needs `claude_config_dir` (see
  [Claude subscription](claude-subscription.md)). The chat error "Claude Code is not logged in" has an *Open Settings* button
  that opens this tab.
- **OpenRouter**: set your own API key. It is checked with OpenRouter before saving, stored under a variable of yours
  alone (`OPENROUTER_API_KEY_<USER>`) in `secrets.env` and never shown again; only your `user.yaml` is pointed at it. *Remove
  key* deletes it. Changes apply at once.

## install the web UI as an app

The web UI is an installable web app: it opens in its own window, without the browser bars. It needs HTTPS (or `localhost`); behind a reverse proxy that is usually already the case.

- **Windows (Edge or Chrome)**: open the address, then the install icon at the right of the address bar, or menu > Apps > Install this site as an app.
- **Android (Chrome)**: menu > Install app (or Add to Home screen).
- **iPhone (Safari)**: Share > Add to Home Screen. It must be Safari; other iOS browsers cannot install it the same way.

A service worker (`/sw.js`) keeps only the page shell (the page, scripts, styles, fonts and icons) so the app opens when the server is unreachable; it fetches from the network first, shows an "offline, reconnecting" page when there is no copy, and renews the copy on each new RECALL version. It never handles or stores: the API (`/api/`), live replies (event streams), login and logout, uploads, downloads, media, transcripts, any answer that sets a cookie, or any request that is not a plain GET. Chats are never available offline. Logging out also clears the worker's caches.

When a new RECALL version is installed while the app is open, a small banner in the page says so, with **Reload** (switches to the new version and reloads) and a dismiss button. The browser looks for a new version when the app opens and when you come back to it (at most every 5 minutes). It is only this banner: RECALL sends no system notifications and no push messages.

The session cookie is `SameSite=Lax` (so opening RECALL from a link in another app keeps you signed in) and lasts 30 days from your last activity: it is renewed at most once a day while you use the app.

### notifications (the bell)

The bell button in the side panel footer opens a small window with two independent switches, both off by default: **Browser notifications** and **Sound**.

**Browser notifications** is stored **per device** (this browser only, never in your server preferences). Turning it on asks the browser for permission; if the browser has blocked it, a short hint says so. The switch is disabled when the browser has no Notification API.

- A notification appears only while the page is **in the background** (tab hidden, another window focused). Nothing is shown while you are looking at the app.
- Triggers: a reply finished (also in chats you have not opened), a tool waiting for your approval, and an automation run that finished. The text is generic ("Reply ready", "Approval needed", "Automation finished") plus the chat or automation title, never message content. Clicking it focuses the app and opens that chat, or the Automations dialog.
- There is **no push**: no push service is involved. A closed or suspended app (a phone that put the page to sleep) gets nothing. On iPhone it is not verified that it works at all.
- Automations keep notifying through Telegram exactly as before; the browser notification is an extra. A page that is in the background asks the server about finished automation runs every ~20 s (`GET /api/automations/events`).

**Sound** is a quiet, short tone made by the browser itself (no audio file), saved in your preferences as `notify_sound` so it follows you across devices. It plays on the same triggers (reply finished, approval needed, automation finished) and needs no browser permission. Two variants: a low, soft ~150 ms tone when the event is for a chat you are not looking at (another chat, a hidden tab or an unfocused window), and an even shorter and quieter one when a reply ends in the chat you have open and in view. **Test sound** (hover it for the explanation) plays both, one after the other: the first is the normal one, the second the softer and shorter one. Browsers only allow sound after you have interacted with the page, so turning the switch on (or any click after a reload) enables it. The page releases the audio output when it is idle (30 s after the last sound, or when the page is hidden), so the sound does not keep the computer from sleeping; the next sound resumes it with a very short lead-in.

## users (administrators only)

The **Users** section of the settings dialog lists every user of the installation: name and id, maximum level (`max_level`, as a badge),
the number of agents and each agent with its level. A select and **Set maximum level** change another user's maximum
(`PUT /api/admin/users/<user_id>/max-level`); the change is written to that user's `user.yaml` and applies on their next request.
It is only shown to users whose own maximum is `admin` and the server checks it on every call (`403 admin_required` otherwise).

- You **cannot change your own maximum** (the select is disabled; ask another administrator).
- A maximum **below the level of one of the user's agents** is refused: the level an agent has, or the one its configuration needs when
  it declares none, counts. Picking such a level in the select lists the agents in the way and disables the button; the server answers
  `409 max_level_below_agents` with the same list. Lower those agents first (the user, or `python -m src.admin agent set`).
- Every change is logged by the web service (`administrator <id> changed the max_level of user <id>: <old> -> <new>`). The same can be
  done from the shell with `python -m src.admin user set --user U --set max_level=<level>`; `python -m src.admin user list` prints
  what this section shows. Sessions already open are not closed when a maximum is lowered, but every agent change is checked against the new value.

### Adding a user and onboarding them

**Add user** (administrators only) opens a four-step wizard in the Users section:

1. **Create the user**: id, name, language, maximum level (default `collaborator`) and a password. The same checks as `python -m src.admin create-user` apply. With the password field empty one is generated and shown **once** in the wizard; a typed password is never returned. A failed creation leaves no user folder behind.
2. **Provider access**: either write an OpenRouter API key for the user, or sign them in to Claude. The key is write-only: it is stored in `secrets.env` under a variable of that user alone (`OPENROUTER_API_KEY_<USER>`), the user's `user.yaml` names the variable, and the value is never returned, shown, logged or audited. It is accepted only in the request body. For Claude, the administrator opens the sign-in link and pastes the code; the user gets their own login folder in their config folder. The key is only format-checked (it is not sent anywhere).
3. **First agent**: pick a template and, optionally, a model from the list of that user's provider; the agent is created through the same path as the agent form.
4. **Review** of what was done.

Every step is an administrator-only route (`403 admin_required` otherwise) and writes one line without secrets to `<data>/<user>/admin_audit.jsonl` and to the log. The routes are in the [API reference](../reference/api.md#permission-levels-in-the-web-ui).

## platform models (administrators)

Administrators also see Settings > Platform models: a list of the models that `settings.yaml` sets for every user (chat naming, approval review and explanation, the associative-memory query model, the Telegram orchestrator), plus speech to text and embeddings, which each user chooses. For each entry it shows who chooses the model, who pays (a platform secret, the user's own key or the user's own subscription login), the environment variable name that holds the key (never its value) and whether a personal model profile can replace it for that user. Chat naming, approval review and explanation, the associative-memory query model and the orchestrator can be overridden there (or the override cleared to return to `settings.yaml`); the override is saved in `platform-models.json` in the configuration directory, takes effect without a restart, and a subscription model bills the requesting user's own login. Key variable names and everything else stay in `settings.yaml`. Each row carries a one-line description; approval review makes the safety call and deserves a stronger model than approval explanation, which only informs.
