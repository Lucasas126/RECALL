# Design: persist failed replies (ERR-02)

Status: design only, nothing implemented yet.

## Problem
A failed reply is logged (`service/chat.py` `_work`, "reply failed") and put on `run.events`; the web sends an SSE `error` and the page draws `errorCard`. Nothing reaches the stored chat, so a reload loses the card.

## Storage shape
One transcript line per failure, role `error`: `{"role":"error","content":"","ts":...,"error":{"code":<str|null>,"message":<short localized>},"dismissed":false,"run":<generation id>}`.
- code from `error_code(exc)`, message from `error_message(language, exc)`; never payloads, stderr or tracebacks (they stay in the log).
- `dismissed: true` hides it; the line is never deleted. Dismissal is an in-place rewrite of that line under the chat's queue lock (a new `ConversationsSource.dismiss_errors`).
- Partial text: the agent already stores a checkpoint/partial turn; the error line follows it. If nothing was stored, nothing is added.

## Code paths
- Write: `ChatService._work` except branch (after `logger.exception`), via a new `ConversationsSource.append_error`. Covers queued, mention, automation, task/wake and Telegram-origin runs, all go through `_work`.
- Exclude from the model: `Agent._load_recent_context` already keeps only user/assistant; compaction (`compaction.covers_until`, `last_compaction`) and `_naming_*` filter by role; `chat_excerpt`, `_copy_mention_reply`, `session_search`, `read_chat`, index exchanges (`core/index.py`) look at user/assistant only. Add tests per path. `read_chat` renders every role, so it needs an explicit skip.
- Read: `_SHOWN_ROLES` in `conversations.py` gets `error` (the window index and `_ROLE_PREFIXES`); `get_chat` exposes `error`, `dismissed`.
- Dismissal on the next user message: `ChatService._prepare_message` (the single place a user turn is stored) marks all undismissed error lines dismissed. A manual X calls a new endpoint `POST /api/agents/{a}/chats/{c}/errors/dismiss`.
- Grouping: pure helper (Python for the API, JS for the UI) collapses errors since the last user turn by code, with a count.
- Background runs: reuse the existing unread mark (`_mark_unread`, cleared by `mark_chat_read` when the chat is opened) as the "viewed" signal: a background error line is exempt from dismissal by a later message from another channel and is cleared only when the user opens the chat after the failure. Open decision, see below.
- UI: history render in `renderHistory` (app.js, around the interrupted handling) draws `errorCard(...)` for `role: error`; counts as text "x3"; icons are SVG only.

## Open decisions
1. Unread mark is per chat, not per error: viewing clears the "viewed" state for all errors of the chat.
2. Dismissal needs a rewrite of a jsonl line (or a sidecar `<chat>.errors.json`); line rewrite chosen unless review prefers a sidecar.
