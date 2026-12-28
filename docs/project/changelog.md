# changelog

The notes of each release are on the GitHub Releases page. This file groups what changed by topic, starting with 0.4.0, which
sums up everything since 0.2.0 (5 November 2026): 0.2.x and 0.3.x, 34 releases between 5 and 15 November.

## Unreleased

- Observability (no UI yet): web and Telegram processes record a run and passive HTTP counters in a local SQLite store under `data/.observability/`, with a bounded writer and incremental deletion of samples older than 90 days. New `observability` block in `settings.yaml` and `RECALL_OBSERVABILITY=0` to turn it off (nothing is created then). A store failure only logs `observability.unavailable`.
- Observability: model calls (chat turns, associative memory, compaction, titles, approval explanation and review, dream, subagent tasks, embeddings, transcription) are recorded as one metadata record each (user id, function, provider, model, outcome, duration, tokens and cost when the provider reports them), never text. Records older than the same 90 days are deleted. Chat usage figures are unchanged.
- Logs: one JSON-lines file per process (`logs/web.jsonl`, `telegram.jsonl`, `cli.jsonl`) replaces the per-run folders and per-component files. Records hold only technical data: the message template, arguments reduced to kinds and sizes (never values, not even numbers), a fixed allowlist of fields (user id, error code, duration, ...) and, for exceptions, the type and code frames without the message. New `logging` block in `settings.yaml` (`level` INFO by default, `retention_days` 14, `max_total_mb` 500, `max_file_mb` 50) and `RECALL_LOG_LEVEL` override. Old log folders are left untouched. MCP server output files now sit directly in the logs folder.
- Admin dashboard (preview): administrators get a Dashboard tab (Overview, Tokens, Errors, System, Deployments) with user and period filters, SVG charts and a data table per chart. No metrics are recorded yet, so every section says "no data recorded yet" until a metrics source is plugged in.
- Logs: the message of a record is never written. `event` is a fixed name registered in `src/utils/logevents.py` or a generic `log.<level>`, `component` a registered name or `external`/`unknown`, field values must fit a strict shape (else `<redacted>`), exception frames outside the repository and site-packages are `<external>`, and a failed log write reports only the error type on stderr.
- Logs: `httpx`, `httpcore`, `telegram`, `hpack` and `urllib3` stay at WARNING whatever the app log level, so request URLs (the Telegram Bot API puts the bot token in them) and payloads no longer reach the log files. Existing log files are not touched.
- Smart approval: the reviewer reads more context (last 10 user messages of up to 1500 characters, 8 steps with 300-character arguments and 200-character results, commands up to 6000 characters; `approval_review.max_input_chars` default 20000, your own value is kept). Its explanation is limited to 400 characters, stated in the prompt even with your own instructions: a longer one is rewritten (same verdict, within the attempts and timeout) or shortened to a complete sentence. `approval_explain` is unchanged.

## 0.13.2 (27 December 2026)

- Web: the *Automatic compaction* switch in the context panel keeps its size (the global button padding squeezed it), the switch sits beside its title and trigger lines, and on small phones the panel spans the strip with even padding.

## 0.13.1 (27 December 2026)

- Web: the usage meter labels OpenRouter with OR, marks pinned providers and aligns reset times. On phones the usage panel stays inside the chat, the composer has more room, and long chat titles get priority over agent names.
- Web: the buttons of the sidebar footer, Automations included, stay round (1:1) when hovered at every panel width; they no longer turn into ovals while they shrink.
- Web: the pulsing "working" dot in the chat list stays centred and round: it now pulses by changing its radius (with a soft edge) instead of scaling, so it no longer wobbles off the pixel grid. Other dots are unchanged; browsers without typed CSS properties show the dot at a fixed size with the fade.
- Fix: choosing a model (or sending) in a brand-new chat could fail with "unknown chat": a chat list already on its way, or another tab's, deleted the empty chat before the page had named it. A chat just created is now held as open for the lease time (one per agent, the next new chat replaces it), so empty chats still do not pile up and a really missing chat is still reported unknown.
- Web: on a sent voice note or audio file the open-in-panel button now sits outside the rounded player box, clear of its border, so it no longer touches the edge or overflows the bubble (desktop and phone).
- Web: on phones a sent voice note or audio file takes the full width of its row, even when it is the only one, and the message bubble widens to match; the open-in-panel button stays beside the player. Desktop and the composer are unchanged.
- Web: the context ring's panel has an *Automatic compaction* switch (this chat only, kept across reloads, with the trigger in force and a warning while it is off) and a *Compact now* button that runs `/compact`. Settings > Chats has a trigger in percent of the window (21-90, default 50) that applies live to agents with the default compaction; agents with their own trigger or units keep them. The 90 % safety cutoff does not depend on the switch.
- Web: a subtle hover tint marks the line under the pointer in the text reader and in the code of unified and split diffs. Selection, copy, wrapping and the added and deleted colours are unchanged; touch screens get no hover.
- Web: the local Changes list of a Git project shows every mark of a file in one centred column on the right (the staged mark keeps its outline). Group headers (Staged, Not staged...) are full-width buttons with a count; folding a group lasts until the project or agent changes, and survives a Git refresh. The folder of a file is shown beside its name when there is room.

## 0.13.0 (27 December 2026)

- Web: hidden diff tabs pause rendering and resume when selected. Returning to a diff by clicking its tab also restores focus for Esc.
- Audio: sent recordings keep their order and waveform space. Seeking and stopping playback work consistently across the player and composer.
- Terminal: process listings reuse unchanged records in a bounded cache and drop stale entries.

- Web: the Appearance block of the settings (accent colour, the dark and light backgrounds, preset names, picker labels and notes) is translated to Spanish.
- Web: Esc in a diff tab (not in a field, with no menu open) and Back to the Files tab return to the Files tab without closing the diff and focus the row it came from, at the same scroll, while the same project, section (staged / not staged), branch, commit and parent are shown; otherwise the Files tab is shown and nothing is read. A commit file returns to the commit detail. Up / Down move among the openable file rows. Nothing is stored.
- Web: the "N of M chats" bar at the end of the sidebar chat list wraps onto several lines in a narrow sidebar instead of cutting the start of the label and pushing the "All" button past the edge.
- Web: in Changes > Local, a tracked text change (modified, added, deleted or renamed) is a button that opens its diff as a file-panel tab: one click previews (one replaceable preview per agent), a double click keeps it, Enter works from the keyboard. Staged-only files open as Staged, unstaged-only as Not staged, files changed on both sides as All changes (a file in both lists opens the same tab) with the existing selector; a rename opens at its new name only. Untracked, conflicted, copied, type-changed and folder rows stay plain. The files of a commit in History open the same way (see below).
- Web: in History, a supported file of a commit detail (modified, added, deleted, renamed) opens its diff as a file-panel tab with the same click, double click and Enter behavior, against the parent shown for a merge or the empty tree for a root commit. The tab keeps the exact commit and parent (identity, name "Commit abc1234, parent 2", saved tab, which is read again only when the tab is shown); an invalid saved commit or parent is dropped and never replaced by another parent, and an answer for another commit or parent is not drawn. A rename opens at its new name only.
- Web: a diff tab has a compact toolbar over the diff: wrap long lines (an explicit choice over the default of each layout), unified / before-after (offered only while the panel is at least 640 px wide; the request is kept and comes back when the panel widens again) and previous / next change with the position ("2 / 5"), next to the existing `n` and `p` keys of the viewer. Buttons have ES/EN labels, pressed states and keep keyboard focus; nothing is stored and the toolbar is not drawn while loading or on errors.
- Web: in Changes > Branch, a supported file of the comparison (modified, added, deleted, renamed; not submodules, copies or type changes) opens its diff as a file-panel tab with the same click, double click and Enter behavior. The tab shows the merge base with the compared branch to HEAD and is named after the exact branch that was compared (kept in the tab identity and the saved tab, which is read again only when the tab is shown). A rename opens at its new name only, there is no selector, and a stored tab with an invalid branch name is dropped instead of falling back to `main`. Only an answer for that file and branch is drawn.
- Web: new reusable diff viewer module (`diffviewer.js`, scoped styles in `filepanel.css`) that draws the answer of `GET /api/files/git/diff` as a unified view with aligned old/new line numbers, context gaps only where the hunks skip lines, literal text, progressive and cancellable rendering, and states for rename, binary, submodule, mode-only and empty files. It also has an old/new split view that applies only when its panel is at least 640px wide. Split wraps long lines by default, unified does not (an explicit choice wins), and changed words inside paired deleted/added lines are emphasised, and known languages (by file name) are syntax-coloured with the bundled highlight.js and the existing token colours, per hunk and side, read back as plain data and never inserted as markup (plain text above 200,000 characters per side or when highlighting fails). Within a file, `next()` and `previous()` move between the changes already drawn (also `n` and `p` while the viewer itself has focus, never with modifiers or in a field), announce "Change N of M" politely and keep the scroll across layout changes. Changed-word emphasis is capped at 30,000 spans per file (both sides counted, whole pairs in document order): past it, that pair and the following ones are drawn without emphasis, with all text, line colours and syntax colour kept, and one notice says so. Not shown in the file panel yet.
- Web: in the split view, the sidebar **New chat** and **New disposable chat** buttons can be dragged onto the panels like a chat row. Dropping creates a new chat (for the agent of your preferences, like a click) and shows it: on a panel it replaces that panel's chat, on the bar between panels it adds a panel, and with no panels open the chat on screen becomes the first panel and the new chat goes to the dropped side. Nothing is created if the drag is cancelled or dropped elsewhere. Clicking works as before.
- File panel API: new read-only `GET /api/files/git/diff` returns the diff of one tracked file of a Git project on a granted terminal backend (`staged`, `unstaged`, `net`, `branch` against a local branch, or `commit` against a chosen parent), with additions, deletions, renames, binary and mode metadata. Same login, session approval, protected paths and audit as the other Git routes; fixed errors, bounded size, never cached (`Cache-Control: no-store`), no new permission. No UI yet.
- Web: an explicitly opened Git project in the file explorer has Files / Changes sections. Changes reads the real local status once per action (no polling): grouped list (conflicts, staged, not staged, untracked) or a tree of the changed paths only, with an accessible list/tree toggle; a partial answer is flagged, nothing is counted that the server did not send. Changes also has Local / Branch: Branch compares the current HEAD with a local branch (default `main`, any other local branch from the project data, with or without a worktree; nothing is checked out) using `GET /api/files/git/compare`, one read per explicit action, with the same list/tree, fixed `+`/`-` and status columns, a partial notice, an empty state and translated errors. The tab count stays the local one.
- Web: the Git explorer has a third **History** section: commits reachable from HEAD, newest first, 50 per page (short id, subject, author name, relative time, merge marker), plain text rows, read only on opening, Refresh or **Load more** (next page anchored to the first page's tip; keyboard focus stays on the button). If the branch moved meanwhile, the loaded commits are kept with a translated alert and a Restart action. Each commit is a button that opens its detail inside the panel through `GET /api/files/git/commit` (full id only): short id and a copy button (the full id is shown to select when copying is not possible), subject, author, date, totals and the changed files as a list or tree with the same fixed name, +, - and status columns as Branch (a zero side is hidden, its slot stays). Merges choose the parent to compare with (every parent, the first by default; only the chosen comparison is read); a root commit is compared with the empty tree. Back or Esc restores the loaded pages, scroll and focus without reading the history again; loading, empty, partial and translated error states are covered and answers that arrive late are dropped. No patches yet.
- File panel API: new read-only `GET /api/files/git/history` (paged commits reachable from HEAD: ids, parents, author name, time, subject; pages stay anchored to the first page's tip) and `GET /api/files/git/commit` (one commit against a chosen parent, default the first; a root commit against the empty tree). Same read access as the other Git routes, protected paths left out (`partial`), no patches, bodies or emails. No UI yet. See [file panel API](../architecture/file-panel-api.md).
- File panel API: new read-only `GET /api/files/git/compare` lists the committed changes of the current HEAD since its merge base with a local branch (default `main`): per file status, rename sides, modes, additions and deletions (null for binary files and submodules), never file content, the working tree or submodule contents. Git history is part of the file explorer's existing read access to a backend (no new approval); protected paths are left out (`partial`). Bounded and fail-closed. No UI yet. See [file panel API](../architecture/file-panel-api.md).
- File panel API: new read-only `GET /api/files/git/status` returns the working tree status of a Git project folder on a granted terminal backend (staged and unstaged changes, renames, untracked, conflicts, HEAD state). Bounded, no hooks, filters or index writes, protected paths left out (`partial`), submodules declared as excluded; never reports a plain "clean". See [file panel API](../architecture/file-panel-api.md).
- Web: the file explorer has a "Git projects" strip on terminal-backend folders: save or remove the current project folder, open saved projects (fresh read-only discovery, usual session approval), see the current branch and pick a linked worktree to browse its folder. Branches without an accessible worktree are shown as information only. The saved list reads local storage only, nothing is checked while browsing, and folders that are not Git projects look as before.
- File panel API: new read-only `GET /api/files/git/project` discovers the HEAD (branch, detached or unborn), local branches and linked worktrees of a project folder on a granted terminal backend. It runs fixed, bounded Git reads with no hooks, pager, prompts or writes (Git reads the repository's own config; the user's global and the system config are ignored), keeps to the backend's working folder and audits each call. No UI yet. See [file panel API](../architecture/file-panel-api.md).
- File panel API: saved Git project shortcuts per user and agent, `GET`/`POST`/`DELETE /api/files/git/pins`, kept in the user's `git-project-pins.json` (agent, backend name and folder only, at most 50). Adding needs a successful Git discovery on an already granted backend and grants nothing; listing never contacts a backend; removing works offline. No UI yet. See [file panel API](../architecture/file-panel-api.md).
- Web: the agents list in the side panel shows an agent's profile picture when it has one (the initial of every agent only in a narrow panel), and the sections Agents, Shared agents and Hidden agents are clearer bars with an accent, a count and a fold button; the folded sections are remembered per browser.
- Fix: the dream, usage and context panels close on any press outside them (the dream panel stayed open after using a select box).
- Fix: the maskable and touch app icons use the current theme background (`#010911`) instead of the old grey.
- Fix: the side panel footer buttons shrink instead of disappearing when the panel is narrow.
- Web: the custom background is now one per theme. **Settings > Appearance** has a **Dark background** and a **Light background**, each with its own five presets, colour picker and Reset; the dark/light base choice is gone (the slot is the base). The theme toggle and the System theme (which follows the OS) pick the theme and each theme applies its own slot, so the toggle works with a background set; an unset slot is that theme's own background. Synced as the preferences `background_dark` and `background_light` (`#rrggbb`) in place of `background_color` and `background_mode`; those old keys, if still in a `preferences.json` or a request, are ignored without error, and the old browser keys `recall.bgColor`/`recall.bgMode` are removed (the earlier choice is not migrated).
- Chat: `task_wait` and `process_wait` return early when a message waits in the web queue (already pending or queued meanwhile), so it reaches the next model call without cancelling anything; running tasks and processes keep running and still notify. Telegram and send-now are unchanged.
- Web: in the file panel a click on a file in the explorer opens a replaceable preview tab (italic name) instead of piling up tabs. Double-click the file or the tab, or use the Keep tab button, to keep it; opening an already open file just shows it. Cards, agent files and uploads open kept tabs as before.
- Fix: in a small window, a tablet, a phone or a compact tab the chat name stays in the header (it disappeared below 800 px of window or 560 px of chat panel even with room to spare). It shows on one line in the room the other buttons leave and slides slowly back and forth when it is wider, like in the split view panels (same code); it hides only when no room is left.
- Web: in the split view, the "drop here" hints of the panes now disappear whenever the drag of a chat ends, is cancelled, leaves the window, ends on any other target or goes back over the sidebar.
- Dream: `dream_read_chat`, `read_chat_part` and `dream_delegate` no longer cut a turn at 4000 characters. A part is sized by its final tool JSON (40,000 characters, escaping and notes included); a turn that does not fit is split (`fragment`, `next_offset`) and the next call continues inside it, so the end of a long message is always seen. `remaining_after` counts a half-delivered turn, only whole turns are ever marked reviewed, and a reread continues with `from_turn` plus the new `from_offset`. The session keeps its place in a half-read turn through marks and compaction; a restart replays from the last stored mark. Context turns are shortened to 1000 characters each.
- Fix: reloading a page with a chat to restore no longer waits for the chat list. The list loads in the background, so a slow or timed-out first request cannot leave the chat unrestored and the composer disabled.
- Fix: concurrent dream indicator requests on a cold load share one `GET /api/dreams`; the newest digest is fetched once after it lands.
- Fix: the chat list poll no longer parses every transcript on a cold start. Its dream digest (`X-Dreams-Rev`) is now built from a directory scan and the review watermarks instead of the pending-chat count, so listing chats costs what it did in 0.11; `GET /api/dreams` still returns the exact `pending` count.

## 0.12.0 (23 December 2026)

- Web: the dark theme's own background is now a deep navy (`#010911`, surfaces derived from it) and is the first background preset ("Deep navy", replacing "Neutral black"); the light theme is unchanged. The gold accent swatch becomes **Orange** (`#e97b32` dark, `#a84e12` light, both at least AA); a saved `gold` accent loads as `orange`. PWA background and offline page follow the new dark base.
- Fix: the web UI no longer keeps the audio output open while idle, which could stop the computer from sleeping (seen with the installed app on Windows). The notification sound uses one audio context that is suspended 30 s after the last sound ends, and when the page is hidden, and resumed before the next sound (which starts 100 ms later so it is not clipped). Turning the Sound switch off releases the context; split panes never create one.
- Fix: the file panel keeps its open or closed state when a second chat is added in parallel or a chat leaves the split view. Before, the switch applied the stored choice of the other mode and could close it.
- Terminal: new optional `shell` parameter on `terminal` and `process_start` (`bash` default, `powershell`). A PowerShell script is sent intact as `-EncodedCommand`, so quotes, `$` and parentheses survive the SSH login shell. Approval policy, rules, cards and the audit trail see the script itself (`powershell: <script>` as one rule unit, audit field `shell`); CLIXML noise is removed from the output. Scripts over about 10,000 characters are refused. See [PowerShell on a Windows backend](../user-guide/terminal.md#powershell-on-a-windows-backend).
- Fix: bash commands with quotes, `$`, parentheses or newlines failed on a WSL2 backend (a Windows layer re-parses the ssh command line). SSH backends now send such commands as base64 (new backend option `encode_commands: auto|always|never`, default `auto`; plain commands are unchanged). Approvals and the audit still see the readable command; `process_start` and the file tools work through it. The base64 line is wrapped in `bash -lc '...'` so it also works when the SSH default shell of the Windows machine is PowerShell 5.1, and every remote line ends with `; exit $LASTEXITCODE` so exit codes survive that shell (they were reported as 1).
- Fix: `sandbox_write` and `sandbox_patch` create the temporary file next to the target (a target in `/` made it `//...`), write a writable file in place when the directory refuses a new one, and translate Windows drive paths with `wslpath` or `cygpath` (refused with a clear message elsewhere).
- Web: the dream session view is redesigned: sessions as cards with change counters, a header with status banner and a folded Details, a timeline of step cards with a sticky filter bar (All, Changes only, Errors, previous and next change, Expand all or Collapse all), changes as collapsed one-row cards that open to their +/- lines (failed ones show the error), and a "What changed" index (left column, or an accordion on a phone) that jumps to each change. UI only, no API change.
- Web: the agent editor's tab list (Basic, Tools, MCP, Folders, Soul & memory, Dream, Dream sessions) has an icon per tab and folds to an icons-only rail with the same fold button as the Settings section list; the choice is remembered on the device. On narrow screens it stays a row of icon-and-name tabs.
- Web: the Soul & memory and Dream tabs of the agent editor share one sticky save bar instead of a Save button under each section. Every agent panel and the Settings dialog now use the same sticky footer: status on the left, Discard and the accented Save button on the right (stacked on a phone). It counts the changed items truthfully (one per changed file and one per changed dream setting; reverting an edit clears it), **Discard changes** puts the saved text back and **Save changes** stores what changed (SOUL.md, MEMORY.md, USER.md, dream settings). Leaving with unsaved edits (another agent or tab, Chats, log out, closing the page) asks first. Saving the dream settings no longer reloads the Soul & memory text, so an unsaved edit there is kept.
- Fix: a chat reloaded from its file now gives the model exactly the context the live agent had, so a rebuilt agent (idle 30 minutes, evicted, after a restart or 20 days later) no longer breaks the provider's prompt cache or loses context. A tool result is stored whole, as the model received it (the 500-character cut is gone; the only cap is `agent.max_tool_result_chars` with its per-round budget), and an assistant turn also stores `rounds`: the provider's call ids, the argument text the model sent, the text of each round and the calls a stop left unrun. A reloaded assistant message keeps its `reasoning` as the live one did, and a mid-reply turn written before a queued message is no longer replayed as a plain message. Older chats (results cut to 500 characters, generated call ids) load as before, with no migration. Chat files grow with long results.
- Web: a tool step shows the whole stored result in the usual compact block, which scrolls. The limit is display only. Telegram keeps its own display limits.
- Fix: a queued message injected into a reply while you are looking at another chat (or a parallel chat) is now drawn in the chat it belongs to, not in the one on screen. The queue of the displayed chat is left alone.
- Fix: a queued voice note injected into a running reply now shows its audio player at once (not a bare file chip), and reloading the page in the middle of that reply no longer draws the injected message twice. The `queue_injected` event carries the stored turn's `index` and `media`.
- Web: the dreams indicator under the composer is a moon on narrow screens (up to 520 px): only the icon, with the pulsing green dot while something dreams, and a 40 px tap target. Its text moved into the popover, so the usage meter, the approval mode and the profile selector always fit (single chat and split view).
- Web: the dreams popover lists every agent that can dream, not only those with a trigger: an agent with no trigger reads "manual" and keeps its start button. Each row also says how many chats are waiting for the next dream ("3 to review", the same count the dream session works from; per-chat facts are cached, so the list poll stays cheap). Hidden agents are left out unless you press the eye button in the popover (same icon as the hidden agents of the side panel); a hidden agent that is dreaming is always listed. The choice is the new user preference `dreams_show_hidden` (default `false`, synced across devices). `GET /api/dreams` items gained `hidden` and `pending`, and `trigger` may be null.
- Web: a sent voice note or audio file no longer overflows its card on a phone: the player shrinks and the open-in-file-panel button stays inside the card, on the same row.
- Dream: the "Schedule enabled" switch is gone. A schedule is on exactly when a trigger is set (`every_hours`, `daily_at`, `cron`, `every_chats` or `every_messages`); with none the dream is manual only, and a manual start always works. Existing agent files with `dream.enabled` still load: `enabled: false` with a trigger turns that agent into manual only (so nothing starts dreaming that you had switched off), `enabled: true` is ignored, and the key is not written back. `GET /dream/status` `schedule.enabled` is now `schedule.scheduled`; `agent_list` returns `dream_scheduled` instead of `dream_enabled`, and `agent_update` no longer accepts that alias (set `dream` with a trigger instead).
- Fix: the ChatGPT subscription provider now hits the prompt cache. Each request sends a stable `prompt_cache_key` plus the `session-id` and `x-client-request-id` headers per conversation, replays the encrypted reasoning of every turn (not only the newest) and sends the system prompt and notes as `developer` messages of `input` (the backend does not cache the top-level `instructions` of the newer models; `instructions` is now a fixed short text), so the request prefix only grows between turns. Before, the cache showed 0% and the plan allowance drained quickly. The model picker now offers only the models the live ChatGPT list returns (the built-in list of older `gpt-5.x` names, which the ChatGPT-account route rejects, is gone); when the list cannot be read it says so instead of showing guesses, and a model already chosen keeps working (its context window is read from the live list on first use, with a short timeout).
- Telegram: the `/dream` status text changed. The "schedule off / dream mode disabled" line is gone; the schedule line is built from the agent's triggers ("Schedule: none (manual only)." when none is set, otherwise every N hours, daily at, cron, or every N chats or messages).
- Dream: edge cases of the legacy `dream.enabled` key in agent files. Only a literal `false` clears the triggers (the agent is manual only from then on, and the trigger is lost once the agent file is saved). Any other value of `enabled`, `true` or not a boolean, is ignored and the triggers decide.
- ChatGPT subscription: the model list is only the live catalog, so changing a model or adding a favourite fails while the catalog cannot be reached (agents whose model is unchanged keep working). The context window is looked up from the catalog (4 s timeout).
- Fix: an unknown context window is no longer remembered as 0 for the life of the agent. When a provider could not tell the window (a catalog timeout, a failed model list or `/api/show`), percent-based compaction never triggered. The agent now leaves it unset and asks again after about 60 s; a known value is still fetched once and kept.
- Fix: the dream session view no longer adds a resize observer and a media query listener on every redraw; one of each is reused.
- Web: the usage popover is compact and fits its content without wrapping; the dreams, usage and context popovers use the approval menu font; the dreams button has the same height as its neighbours under the composer.
- **Upgrading / rolling back.** SSH backends now send commands with quotes, `$` or newlines as base64 by default; set `encode_commands: never` on a backend to opt out. API changes: `GET /dream/status` `schedule.enabled` is now `schedule.scheduled`, and `agent_list` returns `dream_scheduled` instead of `dream_enabled`. Chat files gain `rounds` and `mid_reply` and keep whole tool results, so they are bigger. To roll back to 0.11.x, first back up the agent files and `preferences.json`: 0.11.x rejects the new `accent: orange`, `dreams_show_hidden` and `encode_commands` keys and reads a missing `dream.enabled` as off.

## 0.11.3 (17 December 2026)

- Web: attachments have a new look, before sending and in the sent message. Voice notes and audio files use a custom player (round accent play button, waveform that fills while playing, click or drag to seek, arrow keys, speed 1x / 1.5x / 2x); the player is one slim row (play, waveform, `0:01 / 0:09`, speed pill); a voice note reads "Voice note", an uploaded audio file shows its name above it. Attachments show pictures first, then audio, then documents (largest first). Audio and document cards share one shell, with the open-in-file-panel button at the far right. Pictures are rounded thumbnails (a larger preview on hover in the composer, click opens the viewer). Documents and data files share one card with an icon by type, the name and the size. In the composer the cards scroll sideways, show the remove cross on hover (always on touch screens) and audio plays on click.
- Web: the length of a recording is now reliable. Browser recordings have no length in the file header, so players showed 0:00. The length measured while recording is stored on the turn (`duration_seconds` on an audio attachment); other and older files are decoded once in the browser (small files only, waiting until the card is near the screen) and, if that is not possible, read by seeking.
- Web: "Open chat with this agent" in the agents tab now works with a split view open: the new chat takes the focused pane instead of staying hidden behind the panes.
- Dream: a new trigger by activity. `dream.every_chats` or `dream.every_messages` start a session after N chats (with a user message) or N user messages since the last dream started, instead of by the clock; exclusive with the other three schedules, no numeric ceiling. Every kind of chat counts (also hidden, automation and task chats, so agents that only work through tasks dream too); dream sessions never count, never trigger themselves and never stack. The counter is kept in the dream state and survives restarts; a manual or activity start zeroes it (clock-driven starts do not). Settings > Dream has an "After N chats / messages" option; `GET /dream/status` shows `activity`.
- Web: a Dreams indicator at the far left of the strip under the composer shows the dreams running now (open the session, stop) and what is left until each agent's next dream (time, chats or messages left). The chat list poll carries a short digest (`X-Dreams-Rev`) and the page fetches `GET /api/dreams` only when it changes.

## 0.11.2 (17 December 2026)

- Web: a reply that ends no longer moves the keyboard focus. With two chats side by side, when the reply in one pane finished, the text cursor jumped from the box you were typing in to the pane that had just finished. Now the box only gets the focus back when this page is the one in use and nothing else holds the focus (after your own send in the pane you are in, as before); a background reload of a chat never takes it.
- Web: a message that joins the running reply from the queue no longer shows the notes written for the model (`[FILE] Original of ...`, the `[AUDIO]` heading); it shows the typed text and what was heard, as the saved chat does.
- Web: a queued recording shows what was heard as soon as the speech-to-text finishes, without reloading the page (the queue list items carry `transcript` on a recording, and the queue change event fires again).
- Web: the theme, accent colour and background colour changed in one pane of the split view (or in another tab) now apply at once in every other open pane, instead of only after a reload. The panes are separate documents of the app, and each one only read the stored choice when it started; now it listens for the storage event.

## 0.11.1 (16 December 2026)

- Web: the notification sound no longer plays twice for a reply that ends in the open chat. The stream sounded it, and about a second later the chat list saw the same reply as unread and sounded it again whenever the window had no focus (another window or monitor, DevTools). The list now stays silent for the open chat in a visible tab, focused or not. Replies in other chats, approvals and automations sound as before.

## 0.11.0 (16 December 2026)

- Web: notification sound. The bell in the side panel now opens a small window with two independent switches: **Browser notifications** (unchanged behaviour, permission flow included) and a new **Sound** (off by default, saved as the `notify_sound` user preference, so it syncs across devices), plus **Test sound**. The sound is generated with Web Audio (no audio file): a low sine glide of about 150 ms at low volume when a reply ends, an approval is needed or an automation finishes for a chat you are not looking at, and a shorter, quieter one when the reply ends in the open chat in view. It works without the browser notification permission. Both sounds are small parameter objects in `NOTIFY_SOUNDS` (app.js), so they can be swapped for recorded files in one place.
- Dream: new schedule option `dream.cron`, a five-field cron expression in local time (for example `0 22 * * thu` for Thursdays at 22:00), parsed and validated like automation cron triggers. Exclusive with `every_hours` and `daily_at`; same skip rules (no chat pending, `dream/.lock` held); a tick missed while the process was down runs once on restart, like `daily_at`. Settings > Dream has a friendlier schedule picker: Manual, "Repeat every N hours / days / weeks" (every 1 day takes a time of day, every 1 week takes weekday chips and a time), and an advanced cron expression, with a live "Next run" preview (`POST /api/agents/<id>/dream/schedule-preview`). It stores into `every_hours`, `daily_at` and `cron` only where exact, so existing configs load unchanged. Also available in `agent_update`, `python -m src.admin agent set` and `/dream` status.
- Automations: they remember, and the run chat is the report chat. A new per-automation setting *Can write its own memory* (field `remember`, default on, old records count as on; `automation_create`/`automation_edit`, `/api/automations`, a checkbox in the panel) lets the run keep `memory_edit` and the `memory` tool, but never SOUL, skills, folders, delegation or automations. The chat the run executed in is now kept as the automation's hidden chat (origin `automation`, never unread) with every step visible, and becomes a normal chat with all tools when the run ends; with the setting off the old disposable run and text-only report stay. Security: an unattended agent that reads the web and can write memory is a prompt-injection risk, which is why only memory tools are kept and the whole run stays visible.

- Chats: short chats get a title too. Chat naming waited for `chat_naming.min_messages` (5) messages, so a chat of one to four messages kept its first message as title forever. Now a chat without a title, with a user and an assistant message and no activity for an hour is named by a background sweep (every 15 minutes) with the same model. Task chats, hidden, disposable and automation chats, chats with a reply in flight and renamed chats are skipped. For old chats run once `python -m src.admin name-stale-chats [--user U] [--agent A] [--dry-run]`.
- Web: a queued message no longer waits for the whole reply to end. The running reply picks it up at the next safe boundary: right before the next model call (after all tools of a round finished, never between tools) or after a call that ended without tool calls, where the reply goes on for another call instead of stopping. The text so far is saved as its own turn, the message follows as a user turn, and the page shows it between two reply bubbles (new SSE event `queue_injected`). Nothing is cancelled. **Steer** and **Stop** still cut the reply at once; Telegram is unchanged.

- Web: **Settings > Appearance > Background colour**. Ten presets (five dark, five light) or the same colour picker as the accent; pick a custom background and declare it a dark or a light base (the app cannot know); the base sets the text colour and the theme rules, and panels, side bar, code blocks and borders are derived from the colour. Live preview, Reset button, synced across devices as the new preferences `background_color` (`#rrggbb`) and `background_mode` (`dark`|`light`).
- Web: Automations panel polish. Finished automations (one-shot runs that already happened) go in a separate "Finished (N)" section, collapsed by default; paused and failed ones stay in the main list. Rows show the agent's avatar and icon buttons (pause/resume, edit, delete) with tooltips. "New automation" fits on one line, also on phones. A small toolbar sorts (next run, last run, title) and filters (agent, one-shot or recurring, state); the choice is remembered in this browser. Default order is now soonest next run first.
- Web: a folded approval card (the one-line "approved: ..." row) is a little taller and sits clear of the reply text above it, and it no longer shifts when opened or closed; reasoning blocks and approval cards use a slightly larger font, and tool output a touch larger.

## 0.10.5 (15 December 2026)

- Associative memory: configurable selection rules, on by default. At most `max_per_address` chunks (default 1) of one file or chat per hint, and a per-source table `source_rules` (`max_per_hint`, `min_score`; default: conversations and folders named `obsidian*` get 1 chunk and similarity 0.50). Based on 548 real turns: fewer fragments (3.8 to 1.8 per turn) and more of them used (6.4% to 10.8%). The previous behaviour is `max_per_address: 0` and `source_rules: {}`. New `usage_log` (default on): each turn with fragments stores `associative_usage` (`{address, read, cited}` per fragment), for measurement only.
- Subagents: every task result now wakes the parent agent. The `subagents.max_auto_wakes` cap (3 result-started turns in a row without a user message) is removed: it held later results until the user wrote, so an agent that launched many workers could wait forever for finished results. A `max_auto_wakes` key left in `settings.yaml` is ignored with a warning; results already `held` on disk are delivered after the upgrade.
- Associative memory: the hint the model was given is now kept in the chat history, right after the user message it was added to, and the model sees it again on later turns (the turn stores the exact text as `associative_hint`; it is never shown as a message). Before, a later turn saw its own earlier answer without the fragments it was based on, checked the facts again and sometimes retracted them. Compaction summarises hints with the rest; chats saved before this change load as before.
- Web: a running tool step no longer freezes at "Running · 0s" when you return to its chat. The seconds timer forgot steps whose chat was off the page; opening the chat again now starts it for them.
- Automations: every run now leaves a report chat. A new hidden, ordinary chat of the agent, titled `<automation name> - <date time>` and badged *Automation* when hidden chats are shown, holds the instruction and the result (or the failure, stop or timeout; a start that was given up is reported too). It is written when the run ends with no extra model call, you can open it and answer, and the agent then has the report as context. Hidden chats never get an unread mark, a sidebar dot or a notification.

## 0.10.4 (8 December 2026)

- Subagents: the closeout now yields a real final summary or says plainly that it did not. A closeout attempt cut while the worker was still working (its turn ended on a tool call, or its text came before its last tool step) is no longer taken as the summary and marked ok, so the next attempt runs. Every attempt after the first, and the retry of an empty result, runs without tools and asks only for the final message. When no attempt writes one, the result says *closeout produced no real summary* and adds automatic facts computed by the system (the worker's last tool actions and last text, bounded); `closeout.ok` is true only for a real summary.
- Tools: the large readers can no longer flood the model's context. `search` and `folder_search` cut each hit line around the match (with the original length); `search` caps its output and ends with the next `offset`; `query_memory` cuts huge chunk bodies and `top_k` stays within 1-20. Any tool result is capped at `agent.max_tool_result_chars` (default 50000) in chats, dreams and workers, and the results of one tool round together may add at most 3 times that (later ones are cut harder). Only that global cap bounds `list_memories`, `folder_list`, `list_tags`, `find_notes_by_tag`, the semantic `session_search` and `query_memory`, and MCP results. A dream whose `search` matched multi-megabyte chat lines used to overflow the context.
- Tools: everything that reads can be read on in bounded parts. New `read_chat` (a past conversation by turn range, media never shown, turns framed as untrusted text); `session_search` exact matches, `folder_search`, `sandbox_search`, `process_read` (`from_line`), `task_result` (`offset`) and `web_retrieve` (`offset`; keep the same `query`) page, and `sandbox_read` keeps whole lines within the output limit; each capped result ends with how to continue.
- Config: the subagent (task) and dream limits no longer have artificial floors or ceilings. `subagents.max_tokens`, the per-agent `delegation.max_tokens`, `timeout_seconds` (at least 1 s), parallel limits, launches per turn, result size, follow-ups, auto-wakes, rate-limit cooldown, the `closeout_*` fields and the dream `max_tokens` / `max_minutes` accept any positive number (0 keeps meaning "no cap" where it did, `closeout_attempts: 0` is off). Defaults are unchanged (5 000 000 tokens, 600 s). A `task_start` call may ask for any `max_tokens`, but still only lowers the configured cap. The settings form no longer shows a maximum for these fields.
- Config: no more artificial numeric ceilings or floors anywhere. Terminal (timeouts, output size, approval timeout), MCP, web search, chat naming, approval explainer and reviewer, associative memory, router, index chunk sizes and batch, video, PDF, uploads, file panel, provider timeouts, compaction, `dream.every_hours`, `max_tool_hops` (was 100), SOUL/MEMORY/USER character limits, the Telegram idle time, the automation interval (was 31 days) and the user preferences (associative matches and slots, disposable-chat retention, approval card expiry, paste-as-file thresholds) accept any value above the sanity minimum (usually 1; 0 where it turns a feature off). What stays bounded is only what would break: positive values, `chunk_tokens` > `overlap_tokens`, `default_timeout_seconds` <= `max_timeout_seconds`, `keep_recent` < `trigger`, percentages up to 100, similarity and confidence 0..1, TCP ports, and `web_search` `top_k` (1-20, the Tavily limit). Defaults are unchanged.
- Web: the "Write a message..." hint of the message box no longer slides left of where typed text starts when it scrolls (it is clipped to the same area as the text).
- Web: the chat keeps your reading place when the layout changes under you. A reply ending (its steps fold), a split pane being added or removed, and a window or pane resize that reflows the text no longer shift or jump the chat: one reading anchor (the first message in view and its offset) is restored after each change, and a reader at the bottom stays pinned there.
- Web: a long text pasted into the message box becomes a file attachment. Past 5000 characters or 50 lines (whichever comes first) the paste is attached as `pasted-<date>-<time>.txt`, shown as the usual file card, uploaded and handed to the agent as a path instead of filling the message and the model's context. Ctrl+Shift+V (Cmd+Shift+V) pastes the text as it is, and with no chat open it pastes normally. Both limits are user preferences (`paste_as_file_chars`, `paste_as_file_lines`, Settings > General > Pasting); 0 turns a limit off. Voice transcriptions are not affected.
- Web: every attachment that is not a picture, recording or video now shows the same file card (icon, name and an accent tag with the extension), whether you attach it (composer chip and sent message) or an agent sends it. Files from an agent stay downloadable links, PDFs still open in the viewer, and only real data files keep the "not processed directly" note.
- Memory: reading a chat to build an agent's context, compact it, name it, review it in a dream or answer an @mention no longer parses the stored attachments (voice notes, pictures and videos kept as data URLs); checking that a chat exists no longer reads it; editing a message reads only that message; a task's final answer reads only the worker's answers. A chat file is read line by line instead of as one string.
- Web: the agent kept in memory for each chat is now released after 30 minutes without use, and at most 20 are kept (the least recently used idle ones go first); a subagent task's worker agent is released as soon as the task ends. A released chat rebuilds its agent from the transcript on its next message, as after a restart. Before, every chat used since the start kept its agent, with whole tool outputs in its context, until the process restarted.
- Chat: the files of a message (voice notes, videos, PDFs, files an agent sends) are no longer stored inside the chat transcript as base64. They live in the agent's `.chat_media/<chat>/` folder for as long as the chat exists, the transcript keeps a small reference, and the web UI loads them from `GET /api/agents/{agent}/chats/{chat}/media/{ref}`. Opening, editing, compacting or naming a chat no longer reads every attachment ever sent (one real chat was 33.6 MB, 95% of it files), which cuts the web process's memory use. Older transcripts keep working as they are; deleting a chat deletes its files. A migration moves the old inline files: it runs once per agent in the background at start (one log line), or with `python -m src.admin chat-media migrate`; each rewritten transcript keeps a `<chat>.jsonl.bak-media` copy.
- Memory: the web process no longer grows by hundreds of MB over hours. It caps glibc malloc arenas at 2 (`MALLOC_ARENA_MAX`, also set in the Docker image). At debug level it logs RSS, threads and open index stores every minute.

## 0.10.3 (6 December 2026)

- Web: the sidebar follows your actions at once: a new chat's row appears, a deleted chat's row leaves and a finished reply stops "working" (and shows "ready" when it is not the open chat) before the server list is requested again; the request only reconciles.
- Web: faster chat list. With `limit` only the requested page of chats is summarised (before, every chat was read and summarised and then cut), the sidebar, invitations and process panel polls run one request at a time, and split-view panes no longer poll the chat list and invitations (the page that owns them does). The slow housekeeping of the list (process recovery after a restart) now runs at most every 30 seconds per agent instead of on every list.
- Web: a chat that the page keeps open and that was pruned as empty is no longer polled over and over: the polling stops once the server says it is gone.
- Web: fixed a message lost with its chat when you sent it to an empty chat that had been pruned meanwhile (for example a recording left unsent while you visited another chat). The chat a message is being sent to, including the replacement chat, is now protected from the empty-chat prune until the message is queued (before, a chat list during the speech-to-text of a recording could delete the replacement chat and the request ended with no reply). If the replacement is lost anyway a new one is tried, up to 3 chats in all, and a final failure is shown as an error instead of an empty answer.
- Subagents: a worker that hits its time or token cap after a long run now gets to write its closeout summary. Each closeout attempt may use `closeout_tokens` plus three times the latest context size; before, every model call resent a context larger than the fixed 20 000 tokens, so the attempt was cut on its first call and the summary was lost.
- Terminal: fixed a command that is fed input (`sandbox_write`, `sandbox_patch`, `upload_to_backend`) hanging until its timeout when the host was slow to start it and the payload was larger than the pipe buffer (about 64 KB): the input is now written from its own thread until it is all sent and the pipe is closed, whatever the reader's speed.
- Web: closing a split-view pane no longer leaves the sidebar marking the chat behind the columns as open: the row loses its active look while the columns show and gets it back at once when the last column closes.
- Tasks: the running time of a task (card, tray, Tasks panel, Telegram `/tasks`, the seconds in the result handed to the parent agent) is now its **active** time: the time it spends waiting for your approval is not counted, as it is not counted against its limit (at most 2 times the limit, as before). The tray counter stops while the task is awaiting approval and says so. The task record keeps `paused_s` and `paused_since` (also read from a task running in another process); `GET /api/tasks` adds `paused_s`, `waiting_since` and `pause_cap_s`. Older records without them work as before.
- Web: fixed a new empty chat vanishing ("unknown chat") in a split-view pane, or in a second tab or device, while you recorded or typed a draft: each pane's chat list poll pruned the empty chat of the others. The server now remembers, for 2 minutes after each list request (renewed by every poll), the chat each page holds open (`page` and `keep` parameters of the chat list) and does not prune it; a page that opens another chat releases the previous one, and chats nobody polls for are still pruned. There is still no grace period by age.
- Voice messages: new setting **Voice vocabulary and context** (web Settings > Models, up to 1000 characters; also `models.stt_prompt` in `user.yaml`). The text is sent with every speech-to-text request as free-text context (`prompt`, used by OpenAI and Whisper-type models) and as a word list (`keyterms`, used by for example Mistral Voxtral and ElevenLabs Scribe), so names and domain words ("Terms: Alice, Springfield, invoice") are heard right. Models that support neither ignore it; a model that rejects keyterms is retried without them; empty sends nothing; it is never logged. A short comma-separated list works best.

## 0.10.2 (5 December 2026)

- Web: the usage meter shows an **OpenRouter** section when the current model is an OpenRouter one and you have an OpenRouter key: a bar of the credits left ("$19.69 left of $45.00") and your spend today, this week and this month (`GET /api/openrouter/usage`, cached for a minute). The bar turns orange and red by remaining dollars (below 20 and 5) or by remaining percent (below 30 and 10); change the mode and the thresholds in Settings > Providers > OpenRouter.
- Agents: a list sent by the model as text (for example `backends: "[\"dev\"]"` in `task_start`) is parsed back into a list before the tool runs; text that is not a valid list gets a clear error naming the parameter instead of a confusing failure inside the tool. Applies to every tool with list or object parameters.
- Web: split view: a chat dragged from the list onto an open pane **replaces** that pane's chat (the pane keeps its place and width; a chat that is already open only takes the focus), and on the outer third or so of a pane's width (35% each side, 48 to 240 px), between panes or at the ends of the row it opens a new pane at that exact place. While dragging, the pane to replace is outlined with a "Replace" label, or a bar marks the slot of the new pane; when no more panes fit, only replacing is offered. Reordering a pane by its handle also highlights where it lands, and a pane swaps with its neighbour once the pointer is 35% into it.

## 0.10.0 (3 December 2026)

- Web UI voice notes: new setting "Transcribe voice notes as soon as I record them" (off by default). When on, a recording is transcribed as soon as it stops and the heard text shows, editable, on the recording before sending; sending reuses it or falls back to transcribing on send. New `voice/transcriptions` endpoints and the `transcript_id`/`transcript` attachment fields.
- Web (touch screens): the message box is tighter: 38 px buttons instead of 44 px, less padding, and once the text needs more than one line it takes the whole width with the buttons on a row under it, instead of a narrow column between them.
- Web: the folded "approved" / "denied" notes of terminal approvals in the chat are much more compact (one small line of about 20 px instead of 44 px, thinner border, tight stacking); hovering one shows the full command.
- Web: a search box at the top of the settings dialog and of the agent editor finds a setting by its name, description or related words in English or Spanish (for example "notifications", "oscuro", "context"). It ignores accents, tolerates typos and matches word beginnings. Press `/` or Ctrl+K to focus it, the arrow keys and Enter to pick a result (Esc clears). Picking one opens the right tab and group, scrolls to the setting and highlights it. It is computed in the browser (`settings-search.js`).
- Web: switching chats greys out and freezes the chat you are leaving until the new one is shown (only when the load takes
  longer than a blink). Each switch logs its timings (`window.__chatSwitchTimings`), and the chat route sends a `Server-Timing` header.
- Web: the sidebar shows the 25 newest chats with "Load 10 more" / "Load all" buttons (`GET /api/chats?limit=N`, total in the `X-Total-Chats` header; chats needing attention are always included), and each chat row shows its last-use time.
- Web: renaming a chat in the sidebar is no longer cut short when a reply or step finishes, and the rename and delete buttons sit a little further apart.
- Web: new settings **Date order** (day/month/year, month/day/year or year-month-day) and **Time format** (24 h or 12 h) apply to the chat list and the message times, are synced across devices, and the year is left out for dates in the current year.
- Web: each message shows its time (`HH:MM`, or date and time for another day) when you hover it, or hold a finger on it on touch screens.
- Web: experimental **split view**. On a wide screen with a mouse (1100 px or more), drag a chat from the list to the left or right of the chat area to open it beside the current one; each pane is a full chat with its own composer. A click in the list replaces the focused pane, a button at the right end of each pane header returns it to the list, one subscription usage bar sits under all the columns, separators resize, and the layout is remembered per user. The files panel is one panel for the whole split, at the right of all columns: a switcher of the agents that have a pane (shown when there are several; it follows the focused pane) with one explorer at a time, and its button appears only in the rightmost pane.
- Web: the file panel explorer has a one-row toolbar (location menu, collapsed path, refresh, sort menu), rows with file-type icons and a marked open file, and a tab strip with the close button at the right end.
- Web: the files panel makes the agent obvious (the active agent in the switcher is a filled pill, a "Files of <agent>" line with its avatar sits above the explorer, and document tabs of another agent carry its small avatar), the open tab stands out from the background tabs, and the explorer has back and forward buttons (also Alt+Left/Alt+Right and the mouse back/forward buttons inside the panel) over a per-agent history of folders and tab focus. The browser history is not touched.
- Web: document tabs of the files panel can be reordered by dragging them inside the tab strip (a bar shows where the tab lands; "Files" stays first) or with Ctrl+Shift+Left/Right on the focused tab; the order is remembered for the session.
- Web: **split view opens a dropped chat faster**. The pane starts loading as soon as the drag begins (a hidden frame the drop adopts), so it is ready about 0.5 s sooner; a pane no longer asks for the update check, the chat list, the model profiles before its chat, or the default-agent write, and reads its chat as soon as the preferences arrive.

## 0.9.3 (2 December 2026)

- Web: new preference **Auto-fold reasoning and tool steps** (Settings > General > Appearance, on by default; turning it off is kept). Reasoning and
  tool steps are grouped in one collapsible block ("Reasoning and tools · N steps"). When a reply finishes, the block
  folds unless you are reading it (a block in view stays open; the others close without moving the text you read); chats you reopen show it folded.
- Web: the "jump to latest" button stays round on touch screens, and the associative memory pill keeps its compact size.

## 0.9.2 (2 December 2026)

- Web: the file panel can sort a folder by name or by modification date (newest first to start; click the active one again to
  reverse). Folders stay on top and the choice is remembered.
- Web: chat rows size to their text again (a long title takes at most two lines plus the agent name) instead of being
  stretched by the rename and delete buttons.
- Web: the Chats and Agents tabs keep the same spacing whether or not an attention dot is shown.
- Web: the associative memory badge no longer covers the first lines of a reply, and a step allowed by a rule shows the rule's
  name instead of "undefined".
- Settings: the platform models list shows the approval explanation before the approval review.

## 0.9.1 (2 December 2026)

- Web: a queued message can be edited in place (click its text; Enter saves, Esc cancels). While it is edited the queue is
  held back even if the reply has ended, and goes out when the edit is done. Clicking a queued message no longer sends it;
  only the send button does. The context ring follows the chat on screen when you switch chats.
- Approvals: each user sets how long an approval card waits before it is denied (Settings > Chats > Approval card expiry,
  minutes; 0 = it never expires). The default stays `terminal.approval_timeout_seconds`.
- Approvals: the shipped `settings.yaml` has one installation rule, `sandbox-free`: on a backend of `kind: sandbox` everything
  that is not dangerous runs without a card; machines and the local backend still ask. A user or agent `ask` rule takes it back.
- Chat: a queued voice message is transcribed while it waits, so sending the queue does not wait for speech-to-text; the
  transcript of a queued recording sent with "send now" shows at once.
- Web: the chat header actions (make visible, make disposable, linked chat) fold to icons when the chat panel is narrow
  and never overlap; the file panel can no longer shrink the chat column below 400 px.
- Web: when you edit an earlier message you can now remove any of its attachments (images, videos, PDFs, data files, recordings)
  and add new ones; the files you keep stay, and the new ones join them. Lists beside an agent's picture no longer run under it,
  the usage panel has spacing under the account line, and the chat rows and section tabs lose a leftover gap.

## 0.9.0 (2 December 2026)

Sums up the 0.8 series (0.8.0 to 0.8.6) and removes the compatibility code it carried. Upgrade from 0.8.6 only.

- **Breaking: the per-backend `approvals` key is gone.** `terminal.backends.<name>.approvals` (`manual | dangerous | off`) no longer
  exists: what asks is decided only by the approval rules (installation, user, agent) and the chat approval mode. An agent file that
  still has the key fails to load with a message saying so; delete the line, and where you want "everything that is not dangerous" on a
  backend, add a rule `{verdict: allow, backend: <name>, dangerous: false}` (or `backend_kind: sandbox` in `settings.yaml` for every
  agent). Workers follow the same rules as their agent and the launching chat's mode; automations use the user's default approval mode,
  so with `normal` they do only what a rule allows.
- **Breaking: the 0.8.6 read-time migrations are removed.** A model profile with the old `worker` role and the index layout from before
  0.8.6 are no longer converted. Upgrade to 0.8.6 first and open each agent once, then upgrade.
- Terminal: an ssh backend of kind `sandbox` can be used from level `assistant`; `upload_to_backend` copies a saved attachment into a
  backend inbox.
- Web: files an agent sends open in the file panel; data-file cards in the composer; a mention chat links to the chat it came from and
  can be shown in the chat lists; the queue's send-now shows the transcript at once.

## 0.8.6 (1 December 2026)

- Models: the model picker shows providers, prices, context and capability chips; a router class lists decision models and chat models with tools.
- Memory: SOUL, MEMORY and USER limits default to 20000 / 10000 / 10000 characters and each agent can override them (agent editor, Soul & memory). Delegated task text has its own per-agent limit and worker results default to 30000 characters.
- Chat: messages sent during a reply are queued, kept on disk and sent as one turn; hold-to-record voice notes with listening before sending; a context ring with a usage popover.
- Uploads: data files (CSV, XLSX, ZIP...) can be attached; they are kept on the server and never read by the model (`uploads.max_data_file_mib`).
- Delegation: workers get closeout turns after a timeout, token cap or empty result (`subagents.closeout_*`).
- Delegation: `task_start` takes `complexity` (`low`, `medium`, `high`); an agent's task timeout overrides the application default.
- Migration: saved model profiles with the old `worker` role are converted to `worker_medium` when read. Existing `settings.yaml` files keep their old memory limits until edited.

## 0.8.3 (29 November 2026)

- Mobile: the approval mode button now has the same measures as the Claude usage button (smaller touch margin), so its pressed state no longer overlaps the message box.

## 0.8.2 (29 November 2026)

- Mobile: the approval mode and Claude usage buttons no longer paint their hover/open background over the invisible touch area around them (it looked far taller than the button and overlapped the message box).

## 0.8.1 (29 November 2026)

- Shared agents: `notify_telegram` takes an optional `to` (a member's user id) to message one member instead of all of them; a non-member is refused.
- **Migration:** the old per-backend shorthand `approvals: smart` of agent files no longer loads (it was accepted as `dangerous` during 0.8.0). A file that still says `smart` fails to load: change it to `approvals: dangerous`. Valid values: `manual`, `dangerous`, `off`.
- Approval badge: a tool step that ran without an approval card shows a small badge saying how it was approved (by the reviewer, in unrestricted mode, by a rule or by the `dangerous` shorthand). See [approval modes](../user-guide/terminal.md#approval-modes).
- Reviewer failures: when the `smart` reviewer cannot decide (no key, timeout, no valid answer), the card shows a separate **Reviewer unavailable** line with the reason instead of passing it off as an explanation.

## 0.8.0 (29 November 2026)

- Approval modes: every chat has an approval mode (`manual`, `normal`, `smart`, `unrestricted`), chosen with the selector under the message box, with your default for new chats in Settings > Chats. In `smart` a reviewer model may approve what clearly fits your request; you can write its instructions (Settings > Chats, or the opt-in `reviewer` tool group). See [approval modes](../user-guide/terminal.md#approval-modes).
- **Migration:** the per-backend shorthand `approvals: smart` of agent files was renamed `approvals: dangerous` (same behaviour). For this one release a file that still says `smart` keeps loading (as `dangerous`) with a deprecation warning in the log; from the next release the value `smart` is no longer valid there and such a file fails to load, so change it to `dangerous` now. `smart` now only names a chat approval mode.

## 0.7.5 (29 November 2026)

- File panel: the explorer names the agent whose files it shows and the locations have clear names (Mind palace, Conversations, Agent files, Uploads); the open button of a chat attachment now opens the stored file, sits beside the audio player and stays inside it on narrow screens; the panel button keeps next to the disposable chat button; text wraps by default and JSON Lines files are highlighted.

## 0.7.4 (28 November 2026)

- File panel: a panel on the right of the chat, opened from the header, with tabs. It shows Markdown, code and text (highlighted, lines wrapped), images, CSV tables, HTML (sandboxed) and PDFs page by page, and has a read-only file explorer for an agent's sources and terminal backends. Backends listed in `file_panel.open_backends` open freely; any other asks once per session. Files you attach open in it too. The opt-in tool group `viewer` (`show_file`) lets an agent open a file for you with a card in the chat. See [file panel](../user-guide/file-panel.md).
- File panel API: read-only `/api/files/*` routes to browse and view an agent's sources and terminal backends (new `file_panel:` settings). See [file panel](../user-guide/file-panel.md).
- Fix: the audio player of sent voice messages kept a few pixels of width, so it showed no duration and could not be replayed.

## 0.7.0 (27 November 2026)

- Delete a user: `python -m src.admin delete-user --user U --yes --confirm U` and a trash button in Settings > Users (type the user id to confirm). Removes the user's config and data and their invitations; shared agents stay with the other members. Secrets and `TELEGRAM_ALLOWED_USERS` are not edited: the names to remove by hand are listed.
- Shared agents: several users use one agent (same SOUL, memory, mind palace, skills, tools and chats). See [shared agents](../user-guide/shared-agents.md).
  - Share from the agent settings by user id. The invited person gets an invitation with Accept or Decline (a dot marks the Agents tab and menu button). The Share section lists the members and who pays ("uses <Name>'s providers and subscriptions"). `/api/invitations` routes.
  - The level is the lowest member's; the creator pays. Each message shows the author's name and the model sees a `[NAME]` prefix; `USER.md` has one section per member.
  - Leave or unshare: unshare gives each member a private copy (automations paused); an orphan data folder is moved to `.trash` instead of blocking.
  - Notifications go to every member. Telegram replies only to the person speaking, and the router and default agent include shared agents.
  - `@name` works anywhere in a message, one agent at most, people never mixed with agents. `@person` is a message to people: the agent does not run.
  - Members see each other's messages and replies instantly (server push, `GET /api/agents/{a}/chats/{c}/events`, SSE), with a slow poll as fallback.
  - Admin `space` and `agent share|unshare` commands.
- Web UI: any open chat follows changes made elsewhere at once (another tab or device of the same person, or another member of a shared agent): the server pushes a notice (`GET /api/agents/{a}/chats/{c}/events`, SSE) and the page reloads the chat or attaches to the running reply; a slow poll is the fallback.
- Fix (web): the agent editor no longer throws "chats is not defined" when it draws approval rules (it affected every agent editor since mid-November).
- Web UI: a context ring under the message box shows how full the context window is, with a panel for the breakdown, the last turn and the latency (stream event `usage_data`, stored as `usage_data` in the turn).
- Web UI: the context ring shows its percentage as text next to it (`41%`, `<1%`, `?` when the window is unknown), in the same color as the arc and part of the button's accessible name.
- Web UI: the plan usage panel names the subscription, the account e-mail and the plan ("Claude subscription · user@example.com · Max"), shown only to the user whose login it is.
- Mentions: `@agent` is recognised anywhere in a message (start or after a space, not in emails), also for private agents; the first valid mention decides and only one agent runs per message.

## 0.6.2 (26 November 2026)

- Web UI: the one-line message prompt now lines up with the text caret in the narrow composer.

## 0.6.1 (26 November 2026)

- Web UI: browser notifications now show the agent name in the first line ("<agent> · Reply ready"); the chat title stays below.
- Web UI: on narrow screens the model and reasoning controls move out of their own row into a panel opened by one options button next to the attach button; wide layouts are unchanged.
- Web UI: a long agent name in the message prompt stays on one line; if it does not fit it scrolls slowly in a loop (only an ellipsis with reduced motion).

## 0.6.0 (26 November 2026)

- Web UI: optional in-browser notifications (a bell in the side panel footer, per device, off by default; no Web Push). The page itself shows "Reply ready", "Approval needed" and "Automation finished" with the chat or automation title, only while it is in the background; clicking opens the chat or the Automations dialog. New `GET /api/automations/events` lists runs that ended since a marker (ids, title and status only). Telegram notifications of automations are unchanged. Removed the Tasks tab of the former Tasks dialog (a list of background tasks nobody used); the dialog is now **Automations** only.
- Web UI: a new version is announced by a small in-page banner ("A new version of RECALL is available", Reload and dismiss) instead of being applied silently. The service worker no longer calls `skipWaiting` on install; Reload posts `SKIP_WAITING` and reloads on `controllerchange`. The page checks for a new worker on focus (at most every 5 minutes). No notifications or push.
- Web UI: on screens up to 600 px wide the make-disposable button shows only its icon (44 px target, name kept in `aria-label` and `title`).
- Web UI: the theme and the accent colour are now user preferences kept on the server (`theme`, `accent`, `accent_color` in `/api/preferences`), so they follow you across devices. Each browser keeps a local copy so the first paint has no flash and works offline; on start the server's values win, and a browser's own values are uploaded once when the server has none. Saving is best effort and silent.
- Web UI: installable as an app (Windows, Android, iPhone). A service worker served at `/sw.js` keeps only the page shell for offline start-up (network first; never the API, event streams, uploads, downloads, media or cookie-setting answers) and logout clears its caches. The session cookie is now `SameSite=Lax` and lasts 30 days from the last activity (renewed at most once a day; it was strict and 14 days fixed). Voice recordings pick a supported type (Safari records `audio/mp4`) and name the file `.m4a`, `.ogg` or `.webm` after the real type. See [install the web UI as an app](../user-guide/settings.md#install-the-web-ui-as-an-app).
- Web UI voice messages: editing a message that has a recording now shows what was heard inside the one text box (correct it like any text), and the recording appears as a chip with its name and a cross to discard it, like a file waiting to be sent; the player stays after saving. The heard text is shown at the normal message size. While recording, the red button shows a small live level meter (8 bars) next to the elapsed time, and after 2.5 s without sound it dims, shows "!" and its tooltip asks to check the microphone. The edit request accepts `recordings` and `transcripts_in_text`.

## 0.5.5

- Web UI image viewer: Ctrl+wheel (and trackpad pinch) and the new zoom buttons or the `+`, `-` and `0` keys zoom only the image (1x to 8x, drag to pan, double click resets) instead of the whole page; when a message has several images, the left and right arrow keys and two side buttons step through them, with a counter. Zoom uses the bundled Panzoom library (MIT).
- New opt-in tool group `charts` (level `assistant`): `render_chart` draws Vega-Lite charts and `render_diagram` draws Graphviz diagrams as PNG files in a writable source, with a dark (default) or light theme and a bundled Open Sans font; no browser or network. `render_diagram` also draws Mermaid (flowchart, sequence, Gantt, Sankey) with a vendored Mermaid script in headless Chromium (new `playwright` dependency, no browser download). The Docker image now includes Graphviz and Chromium (`chromium-headless-shell`); installs outside Docker need Chromium for Mermaid.
- Safe parallel memory writes: every write tool (palace, folders, `memory`, `skill_manage`, `soul_edit`) holds the agent's lock for its whole read-modify-write (folders have their own lock, outside the folder), files are replaced atomically (temporary file, `fsync`, rename, permissions kept), and a whole-file write is refused when the file changed since the chat last read it (or was never read), instead of silently dropping the other change. As a result, `remember` subagent tasks are no longer refused while the target agent replies elsewhere or runs another remember task. See [concurrent writes](../architecture/sources.md#concurrent-writes).

- A subagent task may ask for up to 20 approvals per run (it was 10), so a worker that edits code under manual approvals can finish a normal task.
- Fix (web): the running-subagents tray and the task cards did not appear when a finished task was continued with `task_send` while the chat was open (the page stopped asking once every task was final); it now keeps a slow look (every ~12 s, visible tab only) next to the 3 s poll while something runs.
- A subagent task's worker chat can no longer be renamed or deleted through the chat endpoints (`PUT .../title`, `DELETE .../chats/<chat_id>`): they answer `400` "this is an internal task chat". It goes away with its task (retention pruning, or when the task is removed); a chat that must stay is created with an @mention.
- Hidden chats and hidden agents: the chat opened by an @mention is hidden from the chat list (the eye button at the right of the tabs lists it; still indexed and searched), and an agent can be marked `hidden` to leave the web selectors and be listed under **Hidden agents** (still reachable with `@`); every agent's editor gets **Open chat with this agent**.
- Web UI: the Worker chat dialog shows the name and picture of the agent that runs the worker on its replies, not those of the agent whose chat launched the task.

## 0.5.2

- Agent settings show the real application default (tool rounds per turn, delegation parallel tasks, time and tokens, read live from `settings.yaml`) instead of a vague text; reset empties those fields so they keep following the application.
- Web UI (desktop): the chat header shows the chat's name, editable in place (same rename as the side panel), and its height can be dragged taller (agent picture scales with it, remembered per browser). The phone header is unchanged.
- Agent settings, Tools tab: the tool, terminal and delegation selections come first; the approval rules, the learned approvals and the default verdict for unmatched actions follow in a "Terminal approvals" block where the two lists are collapsed by default with a count, and rule rows are more compact.
- The model picker is compact: providers are one scrollable row of chips (a dot marks an unavailable or experimental provider, details in the tooltip), search, favorites and refresh share one row, sort and the ZDR and capability filters sit in the collapsed Filters section, "Use ... default" is a small first entry, and each model is one line with badges and a price, with its details behind an info button. The dialog texts are translated to Spanish.
- Memory search is hybrid: keyword matches (BM25) are merged with the embedding matches, so exact names and model numbers are found. Existing indexes get their keyword table from the stored chunks, without new embedding calls.
- Associative memory injects up to 5 fragments by default (was 3), and 2 of them are reserved for the agent's own mind palace when relevant enough (similarity 0.40). Each user can change both in Settings; new `settings.yaml` keys `palace_slots`, `palace_threshold`, `palace_exclude`.

## 0.5.1

- Fix: the reply to an @mention shows the mentioned agent's name and picture from the first moment, instead of the chat's agent until its first words arrive.

## 0.5.0

Sums up the 0.4.x line (0.4.0 to 0.4.7, 16 to 19 November 2026) and adds what is new in this release.

### The 0.4.x line in short

- **Approval rules apply at once (0.4.3):** a rule added, removed, reset or denied is honoured by the next action in chats already running; level and tool groups still apply in new chats. One invalid agent file no longer breaks the web UI for its user, and a `user.yaml` whose id differs from its folder is refused with a clear error.
- **Remote MCP servers (0.4.4 to 0.4.6):** catalog servers can use streamable HTTP with a per-user access token pasted in Settings > Connections (checked, stored with mode 600, never shown again); `<config_dir>/mcp_servers.yaml` adds servers for one installation and survives image updates.
- **Agents can rename themselves (0.4.1):** the optional tool group `identity` with `set_display_name`, audited, no approval card.
- **Open source (0.4.2):** the repository was cleaned for publication and legacy config keys were removed (agent files that still carry `max_steps` or `memory_limits` must drop them).
- **Stop really stops (0.4.7):** Stop kills a running terminal command within about a second and aborts the associative-memory search; a draft survives when the server deletes an empty chat meanwhile.

### New in this release

- Message box: typing `/` at the start opens a list of the slash commands (`/dream`, `/compact`, `/usage`), and typing `@` at the start or after a space lists your other agents (with their picture). Up/Down move, Enter or Tab picks (Enter does not send while the list is open), Escape closes, a click picks; a command inserts `/name `, an agent `@agent_id `.
- New: @mention another agent in a chat. A message that starts with `@<agent_id>` of another of your agents is answered by that agent, with its own permissions, model and memory (the chat's agent does not run). It sees a short, untrusted excerpt of the chat. The reply shows with its name and picture, is kept in both chats (in its own one chat per originating chat) and can be stopped; its approvals are answered as its own. New `speaker` SSE event and `author_agent`/`author_name` on history messages.
- Fix: the usage line under the message box no longer vanishes while the agent replies, on send or on switching chats: it stays openable with the chat's last known report and updates when the reply finishes. It stays hidden in a new chat or one without a report, and never shows another chat's numbers.
- Fix: a voice message's transcript now shows once, as small text under the player, right after it is transcribed (it used to appear only after a reload) and no longer repeats as a raw "[AUDIO] Audio transcription:" block in the message text or the edit box. The model still receives the block. Editing a voice message keeps the recording and its transcript. New `transcript` SSE event.
- Fix: changing the agent in the top selector opens a fresh chat with it; if that cannot finish, the selector and the page go back to the previous agent and chat instead of disagreeing.
- Fix: the subagent tray above the message box shows each worker's model even when the row appeared before the model was known.

## 0.4.7

- Fix: an empty chat deleted by the server while you wrote or recorded in it (another tab, the phone) no longer costs you the draft: the page keeps the text, the recording and the attachments, and sending still works (the reply arrives in a new chat that the page follows).
- Fix: pressing Stop while an agent runs a terminal command now kills the command within about a second (it used to wait for the command or its timeout). The agent is told on its next turn that the action was stopped by the user and killed, the audit log marks it `cancelled`, and the web UI shows the step as *Stopping…* then *Stopped by you*, with a notice if the stop takes more than a few seconds.
- Fix: Stop also aborts the associative-memory search (its embedding request) instead of leaving it running.

## 0.4.6

- Fix: connecting an http MCP server with a token failed with "JSON decode error" (the web UI sent the body as an object instead of JSON). A test now checks that no call sends a raw object as body.

## 0.4.5

- Local MCP catalog: `<config_dir>/mcp_servers.yaml` (a `servers:` map, same format as `settings.yaml`) adds servers for one installation without editing the tracked `settings.yaml`, and survives image updates. Ids already in `settings.yaml` are refused.

## 0.4.4

- Remote MCP servers over streamable HTTP. A catalog server can be `transport: http` with a `url` (https, or plain http only to a private-network host) and `auth: {type: token}`. Each user pastes their own access token in Settings > Connections; RECALL checks it with the server before keeping it, stores it in the user's folder (mode 600) and never shows it again. If the server later rejects the token, tools ask the user to connect again. New route `PUT /api/mcp/<server_id>/token`. stdio servers work as before.

## 0.4.3

- Approval rules now apply at once in chats that are already running: a rule added, removed or reset (permission tools, web form, CLI or file edit) and a `deny` are honoured by the next action, not only in new chats. An unreadable agent or user file keeps the last good rules. The permission cards and tool results say what applies at once (approval rules) and what only applies in new chats (level, tool groups).
- One invalid agent file no longer breaks the web UI for its user: the **Agents** tab lists it as *Invalid configuration* with the reason, preferences load, and the other agents work. `agent list` marks it too.
- A `user.yaml` whose `id` differs from its folder is refused with an error naming both values; `agent check` reports it.

## 0.4.0

### Upgrading

- Every user needs `max_level` in `user.yaml` (0.3.0); `terminal.allow_in_dream` no longer exists.
- Remove `prompt_cache.trim_slack_percent` and `conversation_messages_retained` from a custom `settings.yaml`: compaction replaces them (0.3.7).
- `dream.max_steps` is gone; remove it from agent files (0.3.25).
- `questions.md` in an agent's palace is now `for_user.md` (0.3.8).
- The daily task token budget is removed and tasks have no token cap unless `max_tokens` is set (0.3.6).
- Sent audio and video are stored with the message and take disk space (0.3.11).
- The Docker image installs Tesseract (English and Spanish) for scanned PDFs; outside Docker it is a system program.

### New in this release (since 0.3.29)

- `/compact` shows "Compacting the chat…" in the web chat (a pulsing line, replaced by the result) and keeps Telegram's "typing…" on until it ends. Before, nothing showed until the end.
- Web: a message sent to an empty chat that was deleted meanwhile (by another tab, the phone or a chat list refresh) is answered in a new chat and the page follows it, instead of failing with "unknown chat". Telegram already did this since 0.3.18. Editing an old message still needs its chat.
- `atomic_write_text` no longer retries a refused file replacement on Windows. If Windows holds the file at that instant, the save fails with an error instead of being retried.
- Tests: the Node tests run inside the Python suite (`tests/web/js/test_node_suite.py`), the model picker tests are repaired, and the Windows-only tests are gone. The suite has 2343 tests and skips none on Linux.
- Docs: one backlog (`docs/project/backlog.md`) and status texts brought up to date.

### Agents that work together (0.2.0 to 0.3.6)

- **Subagents**: `task_start` hands work to a fresh worker or to one of your own agents; results return to the parent chat; `task_list`, `task_result`, `task_wait`, `task_steer`, `task_send` and `task_stop` manage them. Workers inherit the parent's tools by default; limits are 5 running tasks per chat and 10 per user.
- **Background processes**: `process_start`, `process_list`, `process_read`, `process_wait` and `process_stop` run long commands without the terminal timeout.
- **Task tray** above the message box lists the running tasks of the chat, with Stop, Steer and Open chat.
- **Default worker model** per agent, and a per-agent limit of tool rounds.

### Permissions and agent administration (0.3.0 to 0.3.1, 0.3.17)

- Six **permission levels** (minimal to admin) with a ceiling per user (`max_level`) and a level per agent; one module decides which tools exist at each level and refuses the rest.
- **Approval rules** (allow, ask, deny) in three layers: installation, user, agent. Cards offer once, this session or always.
- Tool groups `permissions` and `agents` let an operator-level agent manage other agents, always through an approval card and audited. An agent can only lower its own level.
- Tool group `secrets` (admin only): list, copy, rename and delete secrets by name, never seeing a value.
- **Approval explanations**: a small model adds one or two sentences to each approval card, on the web and on Telegram (0.3.8).

### Memory (0.3.3 to 0.3.7, 0.3.20, 0.3.25 to 0.3.29)

- **Context compaction**: older turns are summarised when the context passes a threshold, configurable per agent; `/compact [share] [focus]` does it by hand (0.3.7).
- **`session_search`**: agents search their own conversations, by meaning or by exact text.
- **Associative memory** is quieter: minimum similarity 0.45, one hint per turn, a dialog that shows the query and each fragment, and the built-in RECALL manual indexed as a read-only source.
- **Dream mode**: a `dream_tasks.md` queue, `for_user.md`, compaction of its own context, optional read-only workers, rereading reviewed chats, a trace viewer and no stated time limit.
- A "Memory habits" block in the prompt of every agent with memory, and a fuller default dream prompt (0.3.20).

### Files, voice and Telegram (0.3.7 to 0.3.22)

- **PDFs**: `make_pdf` builds them; `view_image` lets a model look at an image or at PDF pages; `read` and `folder_read` return a PDF as page text; `move` copies bytes so PDFs and images arrive intact.
- **`send_file`** (also from a terminal machine) and **`notify_telegram`** tools, with a short retry for connections that cannot be opened.
- **Voice messages** in the web UI (microphone button, transcription shown under the player) and a per-user language (`models.stt_language`).
- Each turn records whether it came from Telegram or the web UI, and the model sees it.
- Telegram: approval cards are deleted once answered and leave a tick or a cross; actions stay inside the collapsible block.

### Web interface (0.2.1 to 0.3.29)

- **New look** (0.2.3): editorial layout, accent colours, decorative architecture, self-hosted fonts, site icons and a pixel-art logo (0.2.2, 0.3.2).
- **Settings > Providers** (0.3.17): sign in or renew the Claude subscription from the web, and each user can set their own OpenRouter key, checked before it is saved.
- **Claude plan usage** and `/usage` (0.3.8), moved under the message box as two dots with a floating panel (0.3.23).
- **Stop button**, with a note that says whether you stopped the reply or a new message did (0.3.29); a reply that is cut by a restart is saved and shown as cut off (0.3.11).
- **Activity dot** in the chat list for working, answer ready or waiting for approval; the unread state is kept on the server (0.3.12).
- **Faster chats**: the chat list no longer re-parses every transcript and long chats open with the last 25 messages and a "load earlier" bar (0.3.15 to 0.3.16).
- Attachments: paste with Ctrl+V, drag files onto the chat, thumbnails, players for audio and video, and a viewer for pictures and PDFs (0.3.11, 0.3.25, 0.3.29).
- **Agent editor** with a section list on the left; **animated profile pictures** shown at the start of replies (0.3.19 to 0.3.21).
- Phones: the top bar stays visible with the keyboard open, the side drawer works, Enter writes a new line on touch screens and the selectors become icons (0.2.1, 0.3.3, 0.3.14).

### Fixes worth knowing

- Reloading the page while an agent replies no longer draws the reply twice (0.3.15).
- Editing earlier messages after pressing Stop works (0.3.14); tool calls and results come back when a chat reloads.
- Background processes that no longer exist after a restart are marked `lost` (0.3.13).
- Reading a task with `task_result` no longer wakes the chat (0.3.5).
- The Telegram bot answers in a new chat when its empty chat was deleted before the first message (0.3.18).

### Known gaps

The open list is in [backlog.md](backlog.md). The main ones: no zero-downtime restarts, no cost control, Node tests are not run by the GitHub workflow, and `/dreamstart` and `/dreamcancel` are not in the web chat.
