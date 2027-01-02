# HTTP API and error codes

The web UI is a thin client of these routes (served by `src/web/app.py`). Everything except login, `GET /health`, `GET /api/version` and `GET /api/localization`
needs the signed session cookie and is scoped to the session user. Application errors are `{"detail": "<localized message>"}`
plus an optional `"code"` (see [error codes](#error-codes)).

## route index

| area | routes |
| --- | --- |
| liveness | `GET /health` (public: HTTP 200 with plain-text `OK`; checks only that the web process responds and is excluded from traffic metrics) |
| session | `POST /api/login`, `POST /api/logout`, `GET /api/me` (the profile and agents, each agent and the user with `avatar` (see [profile pictures](#profile-pictures)), plus the user's effective `max_level` (read-only, [permission levels](../architecture/permissions.md)) and `terminal_backends`: `[{"name", "type", "description", "kind", "min_level"}]` sorted by name, the user's terminal backends for the agent form (`kind` is `sandbox`, `machine` or `local`, `min_level` the level the backend needs); never hosts, users or key paths), `GET /api/localization?language=en\|es`, `GET /api/version` (public: `{"version": "0.1.0", "build": null}`; `version` comes from `pyproject.toml`, `build` is the first 7 characters of `RECALL_BUILD` or `null`) |
| preferences | `GET`/`PATCH /api/preferences` (includes `approval_mode`, the default of new chats, and `approval_review_prompt`, the user's reviewer instructions; [details](user-yaml.md#preferences-api), including the Telegram orchestrator's `default_agent_id`, `orchestrator` / `core_agent_id` and the read-only `orchestrator_default`; the response also carries a read-only `limits` object `{soul_chars, memory_chars, user_chars}` from the `memory_limits` block of settings.yaml and a read-only `defaults` object with the effective defaults and number bounds), `GET /api/speech-to-text/models` |
| providers | `GET /api/claude/login`, `POST /api/claude/login/start` (returns `{"url"}`), `POST /api/claude/login/code` (`{"code"}`), `DELETE /api/claude/login/start` (cancel); `GET`/`PUT`/`DELETE /api/openrouter/key` (`{"key"}`; answers `{"configured", "own"}`, never the value) |
| models | `GET /api/claude/usage` ([plan usage](#claude-plan-usage)), `GET /api/providers/status`, `GET /api/models/catalog`, `GET /api/models`, `GET`/`POST /api/models/favorites`, `DELETE /api/models/favorites/<model_id>` ([models and providers](../user-guide/models-and-providers.md)) |
| model profiles | `GET`/`PUT /api/model-profiles`, `PATCH /api/model-profiles/active` (`{active: "<id>"}`; `null` is rejected with 422). A profile is always active. Responses: `{active, profiles: [{id, name, models, agents}], follow, follow_agents, fixed, fixed_agents, supported_roles, effective}`; an account with no saved file gets one `default` profile (pre-filled with its current chat and transcription models), persisted on first write. `follow`/`follow_agents` bind roles and agents to the active profile; `fixed`/`fixed_agents` hold one model for all profiles. Precedence: followed profile value, fixed, saved preference, `user.yaml`. `effective` maps every supported role to the model it resolves to now (`null` when it only follows a platform setting that is unset). Saving without the active profile, with duplicate ids or no profile is rejected. `transcription` accepts OpenRouter models only and is billed to the user's own key |
| agents | `GET`/`POST /api/agents`, `GET`/`PUT`/`DELETE /api/agents/<agent_id>`, `GET`/`PUT`/`DELETE /api/agents/<agent_id>/avatar` ([profile pictures](#profile-pictures)), `GET /api/tool-groups`, `GET /api/agents/<agent_id>/index`, `POST /api/agents/<agent_id>/index/reindex` (table below) |
| MCP | `GET /api/mcp`, `GET /api/mcp/<server_id>/tools`, `POST /api/mcp/<server_id>/connect`, `PUT /api/mcp/<server_id>/token`, `DELETE /api/mcp/<server_id>/connection` ([MCP servers](../user-guide/mcp.md)) |
| chats | `GET /api/chats`, `GET`/`POST /api/agents/<agent_id>/chats`, `POST .../chats/<chat_id>/disposable`, `GET`/`DELETE .../chats/<chat_id>`, `GET .../chats/<chat_id>/models`, `PUT .../model`, `PUT .../reasoning-effort`, `PUT .../approval-mode` (the chat's [approval mode](../user-guide/terminal.md#approval-modes); also read in `GET .../models`), `PUT .../compaction` (body `{auto: bool}`: the chat's automatic [compaction](../user-guide/memory.md#context-compaction) switch; also read in `GET .../models` as `compaction`), `PUT .../title`, `POST .../chats/<chat_id>/messages` (SSE, see [architecture](../architecture/overview.md#web-steering)), `GET .../chats/<chat_id>/stream` ([following a running reply](#following-a-running-reply)), `POST .../chats/<chat_id>/stop` ([stopping a reply](#stopping-a-reply)), `GET .../chats/<chat_id>/approvals`, `POST .../chats/<chat_id>/approvals/<approval_id>` ([terminal approvals](#terminal-approvals)) |
| approval rules | `GET`/`DELETE /api/agents/<agent_id>/approval-rules`, `DELETE .../approval-rules/<index>`, `POST .../approval-rules/reset`, `GET .../approval-rules/effective` ([learned approval rules](#learned-approval-rules)) |
| levels and administration | `GET /api/levels`, `GET /api/admin/users`, `POST /api/admin/users`, `PUT /api/admin/users/<user_id>/max-level` ([permission levels in the web UI](#permission-levels-in-the-web-ui)) |
| subagent tasks | `GET /api/tasks`, `GET /api/tasks/<task_id>`, `GET .../git`, `POST .../steer`, `POST .../stop`, `GET .../chat` ([table below](#subagent-tasks)) |
| dream and soul | `.../dream/settings\|status\|start\|cancel\|sessions`, `.../soul` (the response also carries `max_chars`, the application-wide SOUL limit, and `default`, the default SOUL.md template); `.../memories/<target>` returns its `limit` from settings.yaml, `.../soul/history`, `.../memories/<target>` ([dream mode](../user-guide/dream.md#web-api)) |

## providers and model catalog API

API (authenticated, scoped to the session user):

- `GET /api/providers/status?capability=chat|stt`: `{"main", "providers": [{"id",
  "label", "main", "available", "reason", "detail", "experimental",
  "zdr_applies", "capabilities"}]}`, the providers able to serve the capability.
  `reason` is `no_api_key`, `unreachable`, `cli_missing`, `logged_out` or
  `cli_unknown` when not available; `detail` is the variable name, host or hint,
  never a secret value.
- `GET /api/models/catalog?capability=chat|stt&provider=<id>&zdr=true&q=`:
  `{"models": [...]}`, the models of that one provider. An unavailable provider
  or one that cannot serve the capability is refused with 400 and the reason.
  Without `provider`, speech-to-text means OpenRouter and chat merges the
  available providers (Telegram). Each row has `provider`, `provider_label`,
  `main_provider` and `zdr_applies`.

## error codes

HTTP application errors are `{"detail": "<localized message>"}`; when the error has a
stable machine-readable code the body also has `"code"`, and the SSE `error` event of a
reply is `{"message", "code"}` instead of a plain string. The code is optional: errors
without one keep the plain shape, except when adding [Retry metadata](#retrying-a-failed-reply).
Telegram ignores the code. The web UI maps each code to a title, a hint and, where an action exists, a button; unknown codes fall back to the
message. Errors render as a dismissable card (`role="alert"`) in the transcript, not as raw
`[error]` text.

| code | raised when | web action |
| --- | --- | --- |
| `invalid_image`, `image_too_large`, `unsupported_image_type` | a profile picture upload is not a usable PNG/JPEG/WEBP/GIF (400), is over 5 MiB (413) or has another `Content-Type` (415); see [profile pictures](#profile-pictures) | the message is shown under the upload button |
| `no_agents` | the user has no agents (HTTP 404) | Create an agent (opens the new-agent form); the chat shows an empty state instead |
| `unknown_agent`, `unknown_chat` | the agent/chat does not exist or is not the user's | `unknown_chat`: Start a new chat |
| `missing_api_key` | the provider's API key variable is not set on the server | Choose another model |
| `provider_unreachable` | the Ollama/provider server did not answer | Choose another model |
| `claude_not_installed` | Claude Code is not installed | Choose another model |
| `claude_no_own_login` | the user has no `claude_config_dir` and is not listed in `default_login_users` (checked in the picker and before every Claude request) | hint to ask the administrator + Choose another model (no button sets it up) |
| `claude_not_logged_in` | Claude Code is not logged in | hint to sign in again in Settings, Providers + Open Settings (opens that tab) |
| `claude_too_old` | the installed Claude Code does not support the model | Choose another model |
| `chatgpt_not_signed_in`, `chatgpt_access_denied` | ChatGPT has no usable sign-in, or refused the account or model | hint to sign in again + Open Settings (providers) |
| `chatgpt_quota`, `chatgpt_unreachable` | the ChatGPT plan limit is reached, or ChatGPT could not be reached | Choose another model |
| `provider_unavailable` | Claude Code did not report its login state | Choose another model |
| `model_unavailable` | the model is not in the provider's catalog/installed | Choose another model |
| `rate_limited` | the upstream provider answered 429 | Choose another model |
| `agent_busy` | the agent or chat still has active/queued replies (also when converting a chat to or from disposable) | none (wait) |
| `mcp_not_connected` | an MCP tool needs an account the user has not connected | Open Settings |
| `level_exceeds_max` | an agent's `level` is above the user's `max_level` (HTTP 400, on `POST`/`PUT /api/agents`) | none (choose a lower level) |
| `level_below_required` | an agent's `level` is below what one of its services needs; the message names the service and the level (HTTP 400, same routes) | none (raise the level or remove the service) |
| `level_required_above_max` | an agent uses a service that needs more than the user's `max_level` (HTTP 400, same routes; also for an agent without a `level`) | none (remove the service or ask an administrator) |
| `approval_rule_not_allowed` | a rule or a `default: allow` allows everything on a `machine` or `local` backend for an agent below `admin` (HTTP 400, `POST`/`PUT /api/agents`) | shown under the rule editor |
| `admin_required` | the caller's `max_level` is not `admin` (HTTP 403, `/api/admin/...`) | none |
| `max_level_self_change` | an administrator tried to change their own `max_level` (HTTP 400) | none (ask another administrator) |
| `max_level_below_agents` | the new `max_level` is below the level of some of the user's agents (HTTP 409; the body also has `agents`: `[{"id", "name", "level", "declared"}]`) | the Users section lists them |

New codes are set with `UserMessageError(..., code="...")` or a class-level `code`. Provider failures that happen while a reply runs (Claude Code, ChatGPT, Ollama, a missing key) carry a `code` and a short translated `user_template` (`CodedError` in `src/utils/i18n.py`): the SSE `error` event, REST errors and Telegram show that text, never the raw upstream text, which goes to the server log only.

## agent routes

| method | route | result |
| --- | --- | --- |
| `GET` | `/api/tool-groups` | shared tool-group catalog available to the user's agents |
| `GET` | `/api/mcp` | shared MCP server catalog with the user's connection status (`auth_type`: `null`, `signin` or `token`; `token_label` and `token_help` for token servers) |
| `GET` | `/api/mcp/<server_id>/tools` | tools of a server the user has connected (`409` when not connected) |
| `POST` | `/api/mcp/<server_id>/connect` | starts the server's sign-in for the user; returns the status and sign-in URL |
| `PUT` | `/api/mcp/<server_id>/token` | body `{"token": ...}`: stores the user's access token for an http server after checking it with the server (`409` `mcp_not_connected` when the server rejects it); returns the status |
| `DELETE` | `/api/mcp/<server_id>/connection` | stops the user's server and deletes their stored credentials |
| `GET` | `/api/agents` | full configuration of each agent the user owns, including `chat_config.tool_groups` and `level`, its effective permission level: the declared one, else the lowest level covering its configuration |
| `GET` | `/api/agents/defaults` | defaults and bounds of the agent form fields, generated from the configuration models: `{chat_config, dream, terminal}`, each field `{default, min, max}` (`null` where the model has no default or bound), e.g. `dream.max_tokens` `{default: 500000, min: 0, max: null}`, `chat_config.max_tool_hops` `{default: null, min: 1, max: 100}` |
| `POST` | `/api/agents` | creates `agents/<id>.yaml` and appends the id to `agents` in `user.yaml` (`201`) |
| `GET` | `/api/agents/<agent_id>` | one agent's configuration, with the effective `level` and `avatar` |
| `PUT` | `/api/agents/<agent_id>` | replaces the agent; the body `id` may differ, which renames it (its profile picture moves with it). A body without `level` keeps the stored level, and ones without `avatar_style` or `hidden` keep the stored values |
| `DELETE` | `/api/agents/<agent_id>` | removes the agent from `user.yaml` and deletes its file (`204`) |
| `GET` | `/api/agents/<agent_id>/index` | memory index status: `sources`, `files`, `chats`, `chunks`, `last_reconcile`, `folders_reconciled_at`, `rebuilding`, `busy`, `model`, `error` |
| `POST` | `/api/agents/<agent_id>/index/reindex` | queues a reconcile of every source, folders included (`202`); body `{"full": true}` drops the index and rebuilds it |

The rules these routes follow (ids, renames, deletion, locks, `409` while replies run) are in
[managing agents](../user-guide/agents.md#managing-agents).

**Permission levels.** `POST`/`PUT /api/agents` accept an optional top-level `level` (`minimal`, `reader`, `assistant`, `collaborator`,
`operator`, `admin`; any case, always returned lowercase). One above the user's `max_level` is refused with HTTP 400 and code
`level_exceeds_max`; one below what the configuration needs, or a configuration that needs more than `max_level`, with
`level_below_required` / `level_required_above_max` (the rule applies to agents without a `level` too); an unknown name is a `422`. A `PUT` without `level` keeps the stored one. Reads always return the effective
`level`. The user's `max_level` is only exposed by `POST /api/login` and `GET /api/me`; no route accepts or changes it (it is not an
agent field and `PATCH /api/preferences` rejects it with `422`): only an administrator sets it, with the admin CLI.

## Profile pictures

Users and agents can have a picture. Only the owner reaches it: the routes are scoped to the session user, and an agent id that is not the
user's is a `404` (`unknown_agent`) before anything is read. An agent never sees these routes (the `permissions` tool group does not touch them).

| method | route | result |
| --- | --- | --- |
| `PUT` | `/api/agents/<agent_id>/avatar` | stores the picture of the agent; `200` `{"url", "has_alpha", "version"}` |
| `GET` | `/api/agents/<agent_id>/avatar` | the stored picture, `image/png` or `image/webp` (animated); `404` (`no_avatar`) when there is none |
| `DELETE` | `/api/agents/<agent_id>/avatar` | removes it (`204`, also when there was none) |
| `PUT` / `GET` / `DELETE` | `/api/me/avatar` | the same for the user's own picture |

`PUT` takes the **raw image bytes** as the body (no multipart) with `Content-Type: image/png`, `image/jpeg`, `image/webp` or `image/gif`. The declared type is only
checked against that list: the bytes are decoded with Pillow and the format is decided by their content. Limits: 5 MiB of body and 4096 x 4096
pixels (checked from the header, before decoding). The stored file is a PNG of at most 512 px on its longest side, with the EXIF rotation applied
and no metadata. An animation (GIF, animated WEBP or APNG) is kept as an animated WEBP with its frame durations and loop count, resized frame by
frame; only the first 100 frames are kept, and one whose frames x width x height exceed 64 million pixels is refused (`invalid_image`). `url` is the route to `GET` (add `?v=<version>`), `has_alpha` is true when some pixel is transparent, and
`version` changes with every upload. `GET` answers `Content-Type: image/png`, `X-Content-Type-Options: nosniff`,
`Cache-Control: private, max-age=0, must-revalidate` and an `ETag`; a request with a matching `If-None-Match` gets `304`.

| status | code | when |
| --- | --- | --- |
| `400` | `invalid_image` | not a decodable PNG, JPEG, WEBP or GIF (SVG, text, truncated files) or more than 4096 pixels on a side |
| `413` | `image_too_large` | more than 5 MiB (refused while reading, without buffering the rest) |
| `415` | `unsupported_image_type` | the `Content-Type` is not `image/png`, `image/jpeg`, `image/webp` or `image/gif` |
| `404` | `no_avatar`, `unknown_agent` | `GET` without a picture; an agent the user does not own |
| `400` | none | the agent id `_user` (the file name of the user's own picture) cannot have a picture |
| `500` | `avatar_storage` | the file could not be written, moved or removed |

The payloads carry the picture: `GET /api/agents`, `GET`/`POST`/`PUT /api/agents/<agent_id>` and the `agents` of `GET /api/me` and `POST /api/login`
have `avatar`, and `GET /api/me` / `POST /api/login` have the user's own `avatar`: `null`, or `{"url", "version", "style"}`, where `style`
is the saved style, `circle` or `free`. The agent's style is its `avatar_style` field ([agent.yaml](agent-yaml.md#avatar_style)); the user's is the
`avatar_style` preference ([preferences](user-yaml.md#preferences-api)). `avatar` is read-only information, not an agent field: a body read with `GET` and sent back with `PUT` is accepted and its `avatar` is ignored (only `avatar_style` is saved).

Files live in `data/<user_id>/.avatars/<agent_id>.png` and `_user.png` (`.webp` instead when the picture is animated), outside every agent's data folder, so the `agent:` source, the
folder tools and the memory tools cannot list or write them.

## Disposable chats

`POST /api/agents/<agent_id>/chats` accepts an optional JSON body `{"disposable": true}` (or
the query `?disposable=true`); without it a normal chat is created. The body can also carry `"page": "<id>"` (1 to 64 characters, the same id as the list's `page`): the new chat is then leased to that page in the same step that creates it, as if that page had listed it with `keep`, so it is not pruned before the page opens it. Chat summaries (list,
create, `GET .../chats/<chat_id>`, rename) include `"disposable": bool` and `"expires_at"`:
the ISO time a disposable chat will be deleted (last activity plus the user's
`disposable_retention_days`, default 30), `null` for normal chats. They also carry
`"origin"`: `"web"` (chats created by this API, and chats with no marker), `"automation"` (the hidden report chat of an
automation run: hidden, but an ordinary chat that accepts messages, never unread) or `"telegram"`
(created by the Telegram bot; stored in a `<chat_id>.origin.json` sidecar). The Telegram bot only
resumes chats whose origin is `telegram`; the API always creates `web` chats.

## Chat list parameters

`GET /api/chats` and `GET /api/agents/<agent_id>/chats` take these optional query parameters:

- `keep=<chat_id>`: the chat the page has open. The list never prunes it as an empty chat. Naming it also holds it for **120 seconds** (a lease the next list request renews), even without `page`; the lease is held per `page` id, or, without one, per kept chat.
- `page=<id>` (up to 64 characters): who is asking (a split-view pane, a browser tab, a device). A page holds one chat at a time: naming another `keep` releases the previous one, and chats that no page names any more are pruned again once their lease lapses. This lets several pages list at once without one deleting the empty chat another is showing.
- `include_hidden=true`: also lists hidden chats.
- `limit=<n>` (only `GET /api/chats`): summarise only the `n` newest chats plus those needing attention and `keep`; the total is in the `X-Total-Chats` header. `GET /api/chats` also carries `X-Dreams-Rev`, a short digest of the dream overview (built without counting pending chats, so a poll parses no transcript). `GET /api/dreams` returns the overview itself: one item per agent that can dream (has memory) or has a dream running, with `agent_id`, `agent_name`, `hidden`, `avatar`, `running` (`{session_id, started_at, cancelling}` or null), `trigger` (`hours`, `daily`, `cron`, `chats`, `messages`, or null for manual only), `next_run` (clock triggers), `every` / `left` (activity triggers) and `pending` (chats waiting for review, counted from cached per-chat facts, so the poll parses no transcript that did not change). The strip under the composer fetches it only when the digest changes (hidden agents are listed only with the `dreams_show_hidden` preference or while dreaming) (running sessions with open and stop, `POST /api/agents/<id>/dream/cancel`, and what is left until the next one), so it adds no poll of its own.

## Hidden chats

A chat can be hidden (a `<chat_id>.hidden.json` sidecar): chat summaries carry `"hidden": bool`. The chat an @mention opens with the
mentioned agent (origin `mention`) is born hidden; a chat the person creates is not. `GET /api/chats` and `GET /api/agents/<agent_id>/chats`
leave hidden chats out unless the query has `include_hidden=true`. A hidden chat stays reachable by id (`GET .../chats/<chat_id>`, sending
into it keeps it hidden), is still indexed, searched and reviewed by Dream like any chat, and is deleted like any chat. It is a list filter,
unrelated to the internal task chats of subagents, which are never listed and which the chat endpoints refuse to rename (`PUT .../title`) or delete (`DELETE .../chats/<chat_id>`) with `400` *this is an internal task chat*: they are viewed only through `GET /api/tasks/<task_id>/chat` and go away with their task.

`POST /api/agents/<agent_id>/chats/<chat_id>/disposable` with `{"disposable": true|false}`
converts the chat in either direction and returns its summary. Becoming disposable drops its
indexed chunks and excludes it from Dream; becoming normal counts it again from the start.
A chat with an active or queued reply returns `409` (`agent_busy`); an unknown chat is `404`
and a non-boolean value `422`. See [disposable chats](../user-guide/memory.md#disposable-chats).

## Following a running reply

Leaving a chat never stops its reply: the run belongs to the service, not to the HTTP request that started it, and only
explicit steering or Stop ends it early. Chat summaries (`GET /api/chats`, `GET .../chats`, the `chat` of
`GET .../chats/<chat_id>`) carry `active` (boolean), true while the chat has a reply running or queued.

`GET /api/agents/<agent_id>/chats/<chat_id>/stream` attaches another viewer (another tab, a page load) to the reply that is
running now. It returns the same SSE frames as the `messages` stream (`turn_metadata`, `reasoning`, `text`, `tool_start`, `tool`, `memory`, `approval`,
`approval_resolved`, `task_started`, `notice`, `usage`, `interrupted`, `error`, then `done`, each with the generation `id:`), starting with
the events produced so far (consecutive `reasoning`/`text` chunks arrive merged, and the replay keeps at most the last
5000 events) and continuing live until the reply ends. Viewers do not take events from each other and the stream of the
original `messages` request is unchanged; closing a viewer does not cancel the reply. Codes: `200` SSE; `204` (empty body)
when no reply is running, meaning the saved chat is complete; `404` unknown chat; `401` not logged in. The replay is
dropped when the reply ends, so after `204` read `GET .../chats/<chat_id>`.

On the `messages`, `queue/send` and `stream` streams the final `done` event carries `{"stored": {...}}` (the data is `""` when
the stored state could not be read): `chat` (`turns`, `active`), `messages` (the user turns of the last 25 shown ones, each
`{index, role: "user", source?}` with its stored `index`) and `window` (as in `GET .../chats/<chat_id>`). The web page edits and
live-syncs from it instead of reading the chat again after every reply.

The web stream emits `turn_metadata` (`{"provider": "chatgpt_subscription", "model": "chatgpt_subscription:example"}`)
before the first text/reasoning or interrupted snapshot carrying that turn's resolved model. Reasoning and text
SSE payloads remain strings. Stored assistant turns expose `provider` and `model` when recorded; clients must
not infer a historical provider from the chat's current selection. Older turns may lack these fields.

### retrying a failed reply

`POST /api/agents/<agent_id>/chats/<chat_id>/errors/<error_id>/retry` resumes an eligible failed model
call using the current chat model. It takes no message body and does not repeat completed tools or append a user turn.
Only the sender can retry. If the checkpoint is no longer available, the route returns `409` (`reply_retry_unavailable`).

Eligible failures add `error_id` and `retryable: true` to the SSE `error` payload seen by the sender; other errors keep
their usual string or `{message, code}` shape. A Retry stream sends `done` even after `error`, with `stored` when readable.
A new eligible failure replaces the old card with a new id. The chat read marks an eligible, undismissed card `retryable`
for the sender only.

### stopping a reply

`POST /api/agents/<agent_id>/chats/<chat_id>/stop` answers `202 {"status": "stopping"}` and cancels the chat's running
reply and any pending reply runs. It does not discard unsent messages in the persistent queue.
The stream of the cancelled reply ends with `interrupted` (the partial answer is kept in the chat)
and `done`. With nothing running it is a no-op that still answers `202`; an unknown chat is `404`.

### web message queue

All paths below are relative to `/api/agents/<agent_id>/chats/<chat_id>` and use the same session
and agent ownership checks as `/messages` (including shared agents).

| Method and path | Request and response |
| --- | --- |
| `POST /queue` | `{"content": "", "attachments": []}` (both fields optional; attachments use the `/messages` schema). Returns `202` with `{"status":"queued","item":{...},"queue":[...]}` while busy, or `{"status":"sent"}` if idle. |
| `GET /queue` | `200 {"items":[...]}` in arrival order. A queued recording carries `transcript` once speech-to-text has heard it (the `queue` change event fires again when it does). |
| `DELETE /queue/<item_id>` | Removes one item and returns `200 {"items":[...]}`. |
| `PUT /queue/<item_id>` | `{"content": "..."}`: replaces the text of an unsent item (attachments stay) and returns `200 {"items":[...]}`. |
| `POST /queue/hold` | `{"hold": true}` keeps the queue from being sent, even when the reply has ended, while an item is edited; `{"hold": false}` releases it and sends the queue if the chat is idle. A hold lapses after 90 s unless renewed. |
| `POST /queue/send` | **Steer**: sends all items as one turn, interrupting a running reply. Returns `200` with the same SSE format as `/messages`. |

While a reply runs, queued items are committed into it at the next safe boundary (before a model call, never between the tools of a round, or when a call ends without tool calls). The SSE stream of that reply then carries `queue_injected` (`{"ids": [...], "text": "...", "index": 12, "media": [...]}`; `index` is the stored position of the merged turn, `media` its stored files as the chat read returns them, present only when it has any): the reply so far is already saved as its own turn, the merged user turn follows, and the next `reasoning`/`text` events belong to the continued reply. Steer and Stop keep their hard-cut behaviour.

An item is `{"id": "<uuid hex>", "text": "...", "ts": "<ISO 8601>", "attachments": [...]}` plus
`author` when a shared-agent member queued it. Attachment previews contain only `name`, `modality`,
`mime_type` and `size` (decoded bytes); original data URLs stay on disk. A merged turn uses the
first item's author. The limit is 20 items and 40 MiB of encoded attachment data per chat queue.
Empty input, an empty send, exceeding limits, and internal task chats return `400`; invalid request
schemas return `422`, and unknown queue items return `404` (`unknown_queue_item`).

Emptying the queue removes its sidecar. When a reply ends without Stop and no other reply is pending,
the service sends the queue as a new, non-steering turn. Listen for `{ "kind": "queue" }` change notices
on `GET .../events` and use `/stream` to follow an automatically started reply. Call `/messages` directly
for slash commands or edits. Telegram continues to steer immediately; `/messages` retains that behavior.

### Claude plan usage

`GET /api/claude/usage` returns `{"available": true, "windows": [{"key", "percent", "resets_at"}]}` where `key` is
`session` (5 hours), `week`, `week_opus` or `week_sonnet` (only the windows the plan has), `percent` is 0-100 and
`resets_at` an ISO time or `null`. When it cannot be known: `{"available": false, "reason"}` with `no_own_login`,
`no_credentials`, `expired`, `unauthorized` or `unreachable`. Cached one minute per user; the token is never part of the
answer. The chat command `/usage` (sent as a message, answered like `/dream` and `/compact`) returns the same numbers as
text. See [plan usage](../user-guide/claude-subscription.md#plan-usage).

Tool steps are announced live: `tool_start` (`{"id", "name", "arguments"}`) is sent right before a tool runs, and the `tool` event that follows when it finishes (`{"id", "name", "arguments", "result", "error"}`) carries the same `id` (the provider's tool call id, else `call-<n>`). Tools run one after another, so each start is followed by its own final event. A tool that was interrupted never gets a final event: the stream then ends with `interrupted` (or `error`), and clients mark any step still running as stopped. A `tool_start` is part of the replay of `.../stream`, so a viewer that attaches mid-run sees the running steps. Stored `actions` are unchanged (finished tools only, without `id`), and Telegram ignores `tool_start`.

`GET /api/agents/{agent_id}/chats/{chat_id}` takes two optional query parameters to read a long chat in pages: `limit` (1 to 5000) returns only the last `limit` user and assistant messages (compaction dividers travel with their window and are not counted), and `before` (a stored `index`) returns the messages that come before it, so `limit=100&before=<first_index>` is the previous page. The answer carries `window: {total, hidden, first_index}`: how many messages the chat has, how many this answer leaves out before its first message, and the stored index to use as the next `before` (`null` when the answer is empty). Without parameters every message comes back and `hidden` is 0. A checkpoint of a reply that is still running is never included. Stored assistant messages (in `GET /api/agents/{agent_id}/chats/{chat_id}`) may include `timeline`: the turn's segments in order, `[{"type": "reasoning", "text": "..."}, {"type": "tool", "index": 0}, {"type": "text", "text": "..."}]`, where `index` points into the message's `actions`. It is absent for turns without thinking or tools and for turns saved before 0.1.2.

```
GET /api/agents/helper/chats/20260105-093000/stream
event: text
data: "Partial answer so far"

event: text
data: " and the rest, live"

event: usage
data: "context: ..."

event: done
data: ""
```

Pending approvals are visible both ways: replayed as `approval` events and listed by `GET .../approvals`.

## Event stream and chat subscriptions

`GET /api/events` is the person's one change stream (session required, async, no thread held while idle). `event: change` carries `{"kinds": [...]}` (`chats`, `agents`, `invitations`, `preferences`, `tasks`, `processes`), coalesced, and a `: keepalive` comment every 20 s. It never carries titles or text. When a chat's dots change (a reply starts or ends, a chat is read, an approval opens or closes) the same event also carries `"rows": [{"agent_id", "chat_id", "unread"?, "pending_approvals"?, "active"?}]`, the new values for those rows (merged per chat, at most 200 held per connection); only the people who reach that agent receive them, and the stream is per person. The page applies the rows at once and still refetches the list after its usual short delay; a client that ignores `rows` (or a server that sends none) works as before.

`GET /api/events?chats=1` additionally lets the page follow up to 4 chats (one per visible pane) on the same connection, so a split view needs one stream per tab instead of one per pane:

1. The stream starts with `event: ready`, data `{"handle": "<opaque>"}`. The handle belongs to this connection, to this person only, and dies with it. Keep it out of URLs and logs.
2. `POST /api/events/chats` with `{"handle", "generation", "slots": [{"slot": 0-3, "agent_id", "chat_id"}]}` replaces the whole set (an empty list stops watching). `204` on success. `generation` is an integer the page increases with every request (start at 1); a request not newer than the current one is refused, so a late answer cannot undo a newer choice. Any chat the person cannot reach (not their agent, not a member of the space, unknown chat) refuses the whole request with `404` and changes nothing; an unknown, closed or foreign handle or an old generation is `409` (`stale_watch`); more than 4 slots, a slot outside 0-3 or a bad body is `422`, a repeated slot `400`. Two slots may point at the same chat.
3. Each change arrives as `event: chat`, data `{"notices": [{"slot", "generation", "kinds": [...]}]}` with kinds among `renamed`, `deleted`, `queue`, `turn`, `reply_started`, `reply_done` (the same kinds as `GET .../chats/<chat_id>/events`). Kinds that happen close together coalesce per slot, but `queue` always stays a separate kind from `turn`, so a page can tell a queue edit from a stored turn. A notice names the slot, never the chat; ignore notices whose generation is older than the last one you posted. Pending notices of a slot are dropped when its chat is replaced, so nothing of the old chat arrives under the new one.
4. If the person loses access (leaves the space, the agent is unshared) the next change on that chat sends `{"slot", "generation", "gone": true}` once and the slot is released.

The web page opens `?chats=1` once per visible tab and subscribes the chats it shows (the panes of a split, else the open chat); a pane iframe has no stream of its own and gets its notices from its parent by `postMessage` (same origin, checked source). A page that sees no `ready` within 5 s treats the server as older and opens `GET .../chats/<chat_id>/events` per chat.

Reply and token streams (`/messages`, `/stream`) stay separate connections. `GET .../chats/<chat_id>/events` keeps working unchanged. A person may hold 16 streams; opening more closes the oldest.

## Terminal approvals

Agents with the [terminal tool group](../user-guide/terminal.md) pause a reply while an action waits for the user. Two extra
SSE events travel on `POST .../chats/<chat_id>/messages` (same framing as the others: `event`, `data` as JSON, `id` = the
generation id):

```
event: approval
data: {"id": "9f2c1a7be034", "tool": "terminal", "backend": "pc", "command": "rm -rf build", "cwd": "~/workspace", "reason": "recursive delete", "risk": "dangerous", "timeout_seconds": 300, "expires_at": 1767225900.5, "chat_id": "20261104-101500-a1b2c3", "agent_id": "aria", "options": ["once", "session", "agent"]}

event: approval_resolved
data: {"id": "9f2c1a7be034", "decision": "approved", "reason": "approved", "scope": "once"}
```

`backend` is the name of the user's terminal backend the action targets (the approval rules or the chat approval mode decided to ask). `risk` is `dangerous` (flagged by the policy) or `manual` (any other reason to ask: no rule allows it, an `ask` rule, or the chat approval mode). A card may also carry `explanation` (the reviewer's text in `smart` mode) and `denied_by_rule: true` (shown although a rule denies it, `unrestricted` mode). `tool` is `terminal`,
`sandbox_read`, `sandbox_write`, `sandbox_patch` or `sandbox_search`, or one of the `permissions` or `agents` tools (`agent_set_level`, `agent_set_tool_groups`, `agent_add_rule`, `agent_remove_rule`, `agent_reset_rules`, `agent_create`, `agent_update`, `agent_rename`, `agent_delete`: `backend` and `cwd` are empty, `command` is the multi-line diff, `options` is always `["once"]` and a `session` or `agent` answer is refused); `command` is the command line or a short description of the
file operation. `decision` is `approved` or `denied`; `reason` is `approved`, `denied by user`, `timed out`, `cancelled` or
`service shutdown`. `options` lists the approve scopes the card offers: `once` always, `session` and `agent` when
[the action may be remembered](../user-guide/terminal.md#remembering-an-approval) (a dangerous action only has `once`); `scope` of the
resolved event is what was granted (`once`, `session`, `agent`, `deny` for a refusal). The stream stays open and silent between the two events, and the reply resumes by itself afterwards.

`task_started` (`{"task_id", "goal", "title", "chat_id"}`, `chat_id` of the worker) is sent as soon as a task launched by this reply exists, so a `task_start` call that is still running (`wait=true` blocks until the worker ends) can already show its card with the Open chat button; the same stream also has the final `tool` event with the result.

`GET /api/agents/<agent_id>/chats/<chat_id>/approvals` returns the chat's pending approvals (same objects as the `approval`
event; `[]` when none), for clients that connect after the event was sent.

`POST /api/agents/<agent_id>/chats/<chat_id>/approvals/<approval_id>` with `{"decision": "approve" | "deny", "scope": "once" | "session" | "agent"}`
answers one. `scope` defaults to `once` and is ignored for `deny`:

```json
{"status": "approved", "scope": "session"}
```

(`"denied"` and `"scope": "deny"` for `deny`.) `session` remembers that exact action for this chat; `agent` also saves a narrow
`allow` rule in the agent's `approval_rules` and updates the running agent. A scope the card did not offer in its `options` is a `400`
and the card stays open. When the agent rule cannot be saved (the blanket-allow guardrail, an unwritable file or audit trail) the action
is **approved once**, `scope` is `once` and the response has `error` with the reason; nothing is written. Answering again with the same user is safe and returns the original outcome.

| status | when |
| --- | --- |
| `200` | answered (or already answered by this user) |
| `403` | the approval belongs to another user |
| `404` | unknown, expired, timed-out or cancelled approval, or the chat/agent is not the user's (`code: "unknown_approval"` for the first group) |
| `400` | the `scope` is not one of the card's `options` |
| `422` | `decision` is missing or not exactly `approve` / `deny`, or `scope` is not `once` / `session` / `agent` |

Telegram answers the same approvals with inline buttons (callback data `ap:<approval id>:y|s|a|n`, well under Telegram's 64 bytes).

### Permission levels in the web UI

| call | result |
| --- | --- |
| `GET /api/levels` | read only, any logged-in user. `levels`: the six levels in order, each `{name, number, title, parts, description, tool_groups}` (`parts` are the texts of the services the level adds over the one below, `description` joins them; the texts are English and have Spanish translations in `GET /api/localization`); `groups`: tool group id -> minimum level; `services`: every service key of `SERVICE_MIN_LEVEL` -> level; `backend_rules`: `{local, ssh_root, ssh}` -> level of each backend class; `mcp` and `delegation_targets` (their minimum level); `max_level`: the caller's maximum. Built from `src/config/levels.py`, `ceiling.py` and `levels_help.py`, so it is what is enforced. The agent form computes the level its choices need from it |
| `GET /api/agents/<agent_id>/approval-rules/effective` | owner only (another user's agent is a `404`, an administrator's included). `{layers: [{name: installation\|user\|agent, default, rules: [{index, learned, rule}]}], default}`: the three rule layers least to most specific and the default that applies when no rule matches |
| `GET /api/admin/users` | administrators only (`max_level` `admin`; `403 admin_required` for anyone else, `401` without a session). Every user: `{id, name, max_level, agent_count, agents: [{id, name, level, declared}], min_max_level, self}`, or `{id, error}` for a `user.yaml` that does not load. `level` is the higher of the declared and the required level; `min_max_level` the lowest maximum that still fits the agents |
| `GET /api/admin/platform-models` | administrators only (`403 admin_required` otherwise, `401` without a session); `{models: [{id, setting, model, owner, personal_profiles_can_change, profile_role, billing, key_variable, profile_billing, zdr, editable, override, default_model}], speech_to_text: {language, zdr, editable}}`. `owner` is `platform` (set in `settings.yaml`) or `user`; `billing` is `platform_secret`, `user_key` or `user_subscription`; `key_variable` is an environment variable NAME, never a value. `editable` is always `false`: nothing about speech to text can be changed here (it stays per user, billed to the user's key) |
| `PUT /api/admin/platform-models` | administrators only. Body `{"overrides": {"<id>": "<provider>:<model>" \| "<bare model>" \| null}}`; `null` clears an override, an empty body changes nothing. Only `chat_naming`, `approval_review`, `approval_explain`, `associative_query` and `orchestrator` are editable (`editable: true`); an unknown id or invalid reference is `400` and nothing is saved. Returns the same shape as the `GET`. `override` is the stored value and `default_model` the `settings.yaml` one; `model` and `billing` follow the effective model. Stored in `platform-models.json` in the configuration directory (no secrets; key variable names stay in `settings.yaml`) and read at every use, so no restart is needed |
| `PUT /api/admin/users/<user_id>/max-level` | body `{"max_level": "<level>"}` (unknown name: `422`); administrators only. Writes the line `max_level` of that user's `user.yaml` (comments and other keys stay) under the user's lock; effective on their next request. Refused: your own user (`400 max_level_self_change`), a maximum below the level of one of the user's agents (`409 max_level_below_agents` with the list; nothing is written), an unknown user (`404`). Returns the user's row as in the list. A logger line records who changed what |
| `POST /api/admin/users` | administrators only. Body `{id, name?, language?, max_level?, password?}` (same validation as `create-user`; default `max_level` `collaborator`; an unknown level is `422`, another invalid value `400 user_create_failed`, nothing is left behind). Returns the user's row plus `generated_password`, set only when no password was typed (shown once; a typed password is never returned) |
| `PUT /api/admin/users/<user_id>/provider-key` | administrators only. Body `{"key": "..."}` (never the query string). Stores the user's own OpenRouter key in `secrets.env` under `OPENROUTER_API_KEY_<USER>` and points that user's `user.yaml` at the NAME. Write-only: the answer is `{configured, own}`, the value is never returned, logged or audited |
| `POST /api/admin/users/<user_id>/claude/login/start`, `.../code` (body `{"code"}`), `DELETE .../start` | administrators only. The Claude sign-in of `/api/claude/login`, driven for that user; gives them a login folder inside their own config folder when they have none |
| `GET /api/admin/agent-templates`, `GET /api/admin/users/<user_id>/models`, `POST /api/admin/users/<user_id>/agents` | administrators only. Templates, the models of that user's provider, and the first agent (body `{id, name?, template?, model?}`, same path as the agent form; a template above the user's maximum is `400`) |

This is the only route that sets a `max_level`; every other body that carries one is a `422`.

### Approval rules in the agent body

`POST`/`PUT /api/agents` accept the agent layer `approval_rules` (`{default, rules}`, fields in [terminal](../user-guide/terminal.md#approval-rules)).
The agent form edits its hand-written rules through `PUT`: a body without `approval_rules` keeps the stored list (learned rules included),
`{"rules": []}` clears it, and a list replaces it (the form sends its rules followed by the learned ones). An invalid rule is a `422`
naming the field, the blanket-allow guardrail a `400` with `approval_rule_not_allowed`; nothing is written in either case.

### Learned approval rules

The rules in the agent file's `approval_rules` (the ones "Always for this agent" appends, and hand-written ones), for the logged-in
user's own agents only (another user's agent is a `404`):

| call | result |
| --- | --- |
| `GET /api/agents/<agent_id>/approval-rules` | `[{"index": 0, "learned": true, "rule": {...}}]`; `learned` is true for rules written from a card |
| `DELETE /api/agents/<agent_id>/approval-rules/<index>` | removes the rule at that position; returns the list that remains; `404` for a position that does not exist |
| `DELETE /api/agents/<agent_id>/approval-rules` or `POST .../approval-rules/reset` | removes every rule of the agent's list (its `default` stays); returns `[]` |

Each removal writes an `approval_rule` line to the agent's [audit file](../user-guide/terminal.md#audit). The agent form never overwrites
these rules: a `PUT /api/agents/<agent_id>` without `approval_rules` keeps the stored ones (`{"rules": []}` clears them). A running reply keeps the rules it
started with; the next reply uses the file.

## Subagent tasks

Tasks launched by the `delegate` tools (see [delegating tasks](../user-guide/delegation.md)). All routes need the session and only ever see the session user's tasks; another user's task id answers `404` like an unknown one.

| route | what it does |
| --- | --- |
| `GET /api/tasks?agent=<agent_id>&chat=<chat_id>&status=<running\|finished>&limit=<n>` | the user's tasks, oldest first; with `agent` and `chat`, only those launched from that parent chat; `status` keeps the running or the finished ones, `limit` (0-500) the newest N. Without both `agent` and `chat` (the task panel's cross-chat list) each task's `parent` also has `agent_name` and `title` (the parent chat's title; empty for an unattended task without a parent chat). Tasks also carry `unattended`, `trigger` and `created_at`, and `activity` (what a running task's worker is doing now, `{kind: "reasoning" \| "text" \| "tool", tool, detail}` with `detail` the first line of the tool's main argument, at most 80 characters; `null` when not running in this process or nothing happened yet). Each task: `id`, `title`, `goal` (first 300 characters), `target` (`{kind: "ephemeral" \| "agent", agent_id}`), `status` (`running`, `done`, `failed`, `cancelled`, `timed_out`), `reason`, `started_at`, `ended_at`, `elapsed_s` (active time: seconds awaiting approvals are excluded, at most twice the task's limit), `paused_s` (finished waits), `waiting_since` (start of the wait in progress, or `null`), `pause_cap_s`, `usage` (`{in, out}`), `parent` (`{agent_id, chat_id}`), `child` (`{agent_id, chat_id}` of the hidden worker chat), `result_preview` (300 characters), `result_truncated`, `error`. With both filters the response also has `active` (the parent chat has a reply running or queued) and `pending_wake` (a finished task's result is still on its way to the parent): the web UI polls every ~3 s while a task runs or `pending_wake` is true, and attaches to the wake reply through `GET .../stream` when `active` turns true. |
| `GET /api/tasks/<task_id>/git?refresh=<bool>` | the task record (as `GET /api/tasks/<task_id>`) with its `git` field resolved now. While a task's worker runs, each action it is allowed to run notes the folder it works in (the terminal call's working folder, or the folder of a file tool's path; never the command or file content) per backend, relative to the backend's working folder, at most 20 folders. Only the first read of a folder (or `refresh=true`) runs the Git project discovery of the files panel, with its grant, protected-path checks and audit, under the launching agent that owns the backend grant; the answer is cached in the task. `git` in the task list and detail is built from the cache only and is `null` when nothing was observed: `{state: "ok"\|"no_access"\|"protected"\|"not_git"\|"pending", origin: "observed", backend, project, branch, worktree, commit_short, extra_folders: [{backend, project}]}`. `project` is relative to the backend's working folder and `commit_short` is the HEAD seen when the folder was first resolved (the first observation, not the start of the task); the primary project is, in order: the one of the last successful file write or patch (`sandbox_write`, `sandbox_patch`), the latest place of an executed command, by its explicit working folder or the one named by a literal leading `cd <folder> &&` or `git -C <folder>` of a successful Bash command (the command is never stored), else the most used one. Failed, denied and unstarted actions never count, and on SSH backends a relative working folder is skipped. `rev` changes when the deciding signal moves to another folder, so a client reads again. A refused folder gives its state only, no path. |
| `GET /api/tasks/<task_id>` | the same record with the full `goal` and the capped `result` (50,000 characters) |
| `POST /api/agents/<agent>/chats/<chat>/errors/dismiss` | body `{"ids": [error_id, ...]}`: hide those stored reply errors (they stay in the chat). Returns `{dismissed}` |
| `POST /api/tasks/<task_id>/steer` | body `{"text": "..."}`: the user's correction goes into the running task, like the `task_steer` tool (the worker's reply is interrupted and kept, the correction appended). Returns `{id, status}` |
| `POST /api/tasks/<task_id>/stop` | stops a running task (its partial result is kept) and returns `{id, status}`; on a task that already ended it returns its status unchanged |
| `GET /api/tasks/<task_id>/stream` | read-only live view of a running task's worker reply: the same SSE frames as `GET .../chats/<chat_id>/stream` (replay of what was produced so far, then live `reasoning`, `tool_start`, `tool`, `text`), ended by `done` when the reply ends. Nothing running: only `done`. A task executed by the other process (Telegram or web): one `unavailable` frame, then `done` (no cross-process streaming; the UI falls back to polling the saved chat). Another user's task: 404 |
| `GET /api/tasks/<task_id>/chat` | the hidden worker chat, read-only, in the shape of `GET .../chats/<chat_id>` plus `task: {id, agent_id, chat_id, internal: true}`. There is no write route: the worker chat never appears in the chat lists |

Errors: `401` no session, `404` unknown task (`code: "unknown_task"`) or a task of another user, `400` empty or too long steer text, `409` steer or stop on a task that does not run in this process (already ended, or owned by another process). A wake turn in `GET .../chats/<chat_id>` has `role: "user"`, `source: "task"` and `task_ids`; the UI shows it as a "Task result" note, not as a message of the user.

## Background processes and unread state

| route | what it does |
| --- | --- |
| `GET /api/agents/<agent_id>/chats/<chat_id>/processes` | the chat's background processes (`{processes: [...]}`: id, command with secrets filtered, backend, elapsed time). Lost processes are marked before listing (`recover`). The web UI polls every ~3 s. |
| `POST /api/agents/<agent_id>/chats/<chat_id>/processes/<process_id>/stop` | stops one of the chat's processes (`202`, `{stopped}`); it does not wake the agent |
| `POST /api/agents/<agent_id>/chats/<chat_id>/read` | clears the chat's unread mark |

The chat list also returns, per chat, `unread` (a reply finished and the chat was not opened since; stored as `<chat_id>.unread.json` next to the chat), `pending_approvals` (count), `processes` (count), `tasks` (subagent tasks launched from the chat that are still running) and `task_results` (finished tasks whose result is still on its way to the chat). The web UI shows a blinking dot while the agent works, a background process runs or a subagent task is running or about to report back, and a steady dot for an unread reply or a pending approval. Server restarts keep this state, and so do other devices.

<a id="automations"></a>
## Automations

All routes need the session and only ever see the session user's automations; another user's id answers `404` like an unknown one. A rejected value is `400` with a readable message; an unknown field is `422`.

| route | what it does |
| --- | --- |
| `GET /api/automations` | `{automations: [...]}`, newest first; each record has `id`, `agent_id`, `agent_name`, `title`, `instruction`, `trigger`, `enabled`, `status` (`active`, `done`, `failed`), `next_run`, `last_run`, `runs`, `remember` (may the run write the agent's memory; absent in old records means true) and the last 20 `history` entries |
| `POST /api/automations` | create (`201`): `{agent_id, instruction, title?, remember? (default true), trigger: {kind, at \| minutes \| cron \| process}}`; the agent must be the user's own |
| `PATCH /api/automations/<id>` | change `instruction`, `title`, `remember` and/or `trigger` |
| `POST /api/automations/<id>/pause`, `.../resume` | pause or resume (resuming never replays what was missed) |
| `DELETE /api/automations/<id>` | delete (`204`) |

## Editing after Stop

The web UI gives every user bubble its stored index once a reply has ended, so it can be edited. It pairs the user bubbles on screen with the stored user messages
(not the assistant ones, whose count differs after a stopped, steered or failed reply), so Stop no longer leaves the edit buttons disabled until a reload.

## Checkpointed replies

After every tool round the agent stores the reply so far as an assistant turn marked `interrupted` and `checkpoint`; the next round and the final reply replace it. If the server stops mid-reply, the turn stays: the web UI shows it as interrupted and the model sees "Response cut off: the server stopped before it finished".

## Editing a message

`GET /api/agents/<agent_id>/chats/<chat_id>` returns each message with an `index`: its
position among the stored turns of the chat file (tool turns count, so indexes can skip).

`POST /api/agents/<agent_id>/chats/<chat_id>/messages` accepts an optional
`"edit_index": <int>` next to `content` and `attachments`. The index must belong to a
stored `user` turn. The service cancels and discards the chat's active and queued replies,
removes that turn and everything after it (kept in `<chat_id>.removed.json`), drops the
cached agent context and answers `content` as a normal message, streaming the usual SSE
events. The original turn's attachments are kept and any `attachments` sent are added to them; an optional
`"drop_attachments": [{"modality": "image|video|document|data", "index": <int>}]` removes some, each the
`index`-th (from 0, in the order the message shows them) attachment of that kind. Recordings are handled with `recordings`. An index that
is out of range or not a user turn returns `400` with `code: "invalid_edit_target"`; a
negative or non-integer value is a `422`; an unknown chat is `404`; a cancelled reply that
does not stop within 30 s gives `409` (`agent_busy`). Long-term memory is not rewound.
