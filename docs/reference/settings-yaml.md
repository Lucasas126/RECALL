# settings.yaml (framework settings)

The root `settings.yaml` holds framework-wide defaults shared by every user and agent. It never contains secrets: keys
that need one hold the **name** of an environment variable (see [environment variables](environment-variables.md)).
Per-user values are in [user.yaml](user-yaml.md), per-agent values in [agent.yaml](agent-yaml.md). The file is read at start-up; restart the
web UI and the Telegram bot after editing it. In Docker you can mount your own copy (see [Docker](../deployment/docker.md#persistent-state)).

| block | keys | documented in |
| --- | --- | --- |
| `paths` | `config_dir` (`.config`), `data_dir` (`data`), `logs_dir` (`logs`) | [Docker](../deployment/docker.md#persistent-state) |
| `index` | `dir_name`, `collection`, `file_types`, `chunk_tokens`, `max_chunk_tokens`, `overlap_tokens`, `embed_batch`, `folders_reconcile_minutes` | [memory](../user-guide/memory.md#memory-index) |
| `agent` | `max_tool_hops` (default 50): tool round-trips before a final answer is forced; an agent can override it with `chat_config.max_tool_hops`; the model is warned when 2 rounds remain. `max_tool_result_chars` (default 50000, at least 1): safety net on any one tool result (chats, dreams, workers); a longer one is cut with a note telling the model to narrow the request. The results of one tool round together may add at most 3 times this (later ones are cut harder, never below 1000 chars) | here |
| `memory_limits` | `soul_chars` (20000), `memory_chars` (10000), `user_chars` (10000): maximum sizes of SOUL.md, MEMORY.md and USER.md | [memory limits](#memory-limits) |
| `web` | `host`, `port`, `session_secret_env`, `public_url` | [web authentication](#web-authentication) |
| `telegram` | `allowed_users_env` (default `TELEGRAM_ALLOWED_USERS`), `chat_idle_minutes` (default `60`, at least 1; `RECALL_TELEGRAM_CHAT_IDLE_MINUTES` overrides it) | [Telegram](../user-guide/telegram.md#telegram-access) |
| `video`, `pdf`, `speech_to_text` | frame sampling, OCR and transcription defaults | [files and media](../user-guide/files-and-media.md) |
| `uploads` | `retention_days` (default `30`, at least 1): how long the server keeps a copy of each file sent in a chat; `max_data_file_mib` (default `100`, at least 1): largest data file (CSV, XLSX, ZIP...) the web UI accepts | [files and media](../user-guide/files-and-media.md#saved-copies-of-your-files) |
| `prompt_cache` | `enabled`, `anthropic_providers` | [prompt caching](#prompt-caching) |
| `tavily` | `api_key` (variable name), `timeout_seconds`, `max_content_chars` | [shared web access](#shared-web-access-tavily) |
| `associative_memory` | `context_messages`, `top_n`, `score_threshold`, `palace_slots`, `palace_threshold`, `palace_exclude`, `max_per_address`, `source_rules`, `usage_log`, `query_model`, `api_key`, `zdr` | [memory](../user-guide/memory.md#associative-memory) |
| `chat_naming` | `model`, `api_key`, `zdr`, `min_messages` | [chat naming](#chat-naming) |
| `approval_explain` | `enabled`, `model`, `api_key`, `zdr`, `max_context_chars` | [approval explanations](#approval-explanations) |
| `approval_review` | `model`, `api_key`, `zdr`, `timeout_seconds`, `max_attempts`, `max_input_chars` | [approval review](#approval-review) |
| `mcp` | `connect_timeout_seconds`, `call_timeout_seconds`, `refresh_hours`, `servers` (more servers can go in `<config_dir>/mcp_servers.yaml`) | [MCP servers](../user-guide/mcp.md) |

## folders

```yaml
folders:
  allowed_roots: []   # default: no restriction beyond the reserved places
```

`allowed_roots` is a list of paths. When not empty, every user folder of every agent must be equal to or inside one of them. Whatever is listed, a folder can never equal, contain or sit inside the config, data or logs folder, the RECALL program folder, `/proc`, `/sys`, `/dev`, `~/.ssh` or `~/.gnupg` (symlinks are resolved). Saving such an agent fails with a message naming the problem; an already saved agent loads without that folder and a warning in the log. Files protected by the terminal rules ([terminal](#terminal) `protected_paths`) are never exposed by a folder. Restart after changing it.

## memory limits

```yaml
memory_limits:
  soul_chars: 20000    # at least 1
  memory_chars: 10000  # at least 1
  user_chars: 10000    # at least 1
```

Maximum characters of an agent's `SOUL.md`, `MEMORY.md` and `USER.md`. These are the defaults of every agent (an agent can override each one with its own
[`memory_limits`](agent-yaml.md#memory-limits) block) and apply to writes by the agent, by dreams and by the web editors. `MEMORY.md` and `USER.md`
are injected in every system prompt with a `used/limit` counter. Lowering a limit does not truncate existing text: the
file just cannot be saved or extended until it fits. Values outside the bounds, or unknown keys, stop the start-up.

## web authentication

Web users are preconfigured; there is no registration flow. Add an Argon2 password
hash to each user's `user.yaml`:

```yaml
id: user-a
name: User A
password_hash: "$argon2id$..."
```

Generate a hash without putting the password in a file or command history:

```powershell
uv run python -m src.web.auth
```

The web UI uses a signed, HTTP-only `recall_session` cookie. Set the session
signing secret through the environment variable named by `web.session_secret_env`
(default: `RECALL_SESSION_SECRET`) before starting `web.py`. Use a long random
value and keep it outside YAML and source control. Logging out clears the session.

The web UI binds to `web.host`/`web.port` in `settings.yaml` (default
`127.0.0.1:8000`). The `RECALL_WEB_HOST` environment variable, when set and not
empty, overrides `web.host`; it is read from the process environment when the
settings load, not from `.env`. The Docker image sets it to `0.0.0.0` (see
[deployment](../deployment/docker.md)).

`web.public_url` (default empty) is the address users open the web UI at, for
example `http://<server-ip>:8000`. When set, Telegram [dream
notifications](../user-guide/dream.md#telegram-notification) include a link to the session
(`<public_url>/#agents/<agent_id>/dreams/<session_id>`); when empty they stay
text-only. The `RECALL_PUBLIC_URL` environment variable, when set and not empty,
overrides it; like `RECALL_WEB_HOST` it is read from the process environment, not
from `.env` (Docker Compose passes `.env` to the containers' environment, so
there it works). A trailing `/` is dropped; a value that does not start with
`http://` or `https://` stops startup with an error. The link is sent as a
Telegram `text_link` so it is clickable; Telegram accepts IP addresses and
domains but rejects `localhost`, in which case the message falls back to plain
text (copy the address by hand). Use the server's LAN IP, not `localhost`.

## shared web access (tavily)

Tavily uses a **framework-wide key**, shared by all users and agents. This is
separate from each user's chat/embedding provider credentials and shares one
Tavily account's quota and billing. Put the key in the ignored root `.env` file
(the normal entry points load it), or set it in the process environment:

```dotenv
TAVILY_API_KEY=your_tavily_api_key
```

The root `settings.yaml` references the variable name, never its value:

```yaml
tavily:
  api_key: TAVILY_API_KEY
  timeout_seconds: 30
  max_content_chars: 16000
```

`timeout_seconds` must be above 0 and `max_content_chars` an integer of at least 1 (no fixed maximum). The client resolves the key when constructed,
not when settings are imported. An unset/blank key leaves web access unavailable;
it does not prevent normal chat. Restart after changing configuration or the key.

## prompt caching

Prompt caching lets the provider reuse the part of a request it has already
processed (the system prompt and earlier messages), billed at a fraction of the
input price. It is framework-wide, in the root `settings.yaml`:

```yaml
prompt_cache:
  enabled: true
  anthropic_providers: [Amazon Bedrock]
```

How each model family is handled:

- **Claude on OpenRouter** (`anthropic/...` and `~anthropic/...` aliases) does not
  cache on its own. When `enabled` is true, RECALL puts a `cache_control` breakpoint
  on the system prompt and another on the last message that has text, on every chat
  request (streaming or not). The second breakpoint moves forward each turn, and the
  provider reuses the longest prefix it already has, so a conversation keeps reading
  its history from the cache. The cache lives about five minutes since its last use
  (OpenRouter's default). A system prompt shorter than the model's minimum
  (roughly 1,000-4,000 tokens, depending on the model) is not cached at all, which
  costs nothing. Cache writes are billed above the normal input price and reads
  well below it; a chat that sends fewer than two messages within the cache
  lifetime pays the write without ever reading it.
- **Other models** (DeepSeek, GPT, Gemini, Grok, ...) cache the repeated prefix on
  their own, so RECALL sends their requests unchanged. Which ones do is up to
  OpenRouter and the provider.
- The associative-memory hint, the `[CUTOFF CONVERSATION]` marker and other
  `system` messages that follow the conversation do not break the cache: the
  prefix before them is unchanged.

`anthropic_providers` is the list of OpenRouter provider names tried first for
Claude requests (`provider.order`). It exists because routing matters for caching:
in tests, requests routed through Google Vertex lost the cache whenever any text
after the breakpoint changed, and sometimes without a visible reason, while Amazon
Bedrock behaved as documented. Other providers stay available as a fallback, and
the ZDR policy still applies on top, so the list is a preference, not a restriction.
An unknown provider name is ignored and the request still works, so a renamed or
dropped provider degrades to OpenRouter's default routing. Use an empty list (`[]`)
to let OpenRouter choose freely. Requiring the `Anthropic` provider alone (no
fallback) returned "no endpoints found" when tested with ZDR on, so it is not a
useful value here.

Long chats are kept within the window by [context compaction](../user-guide/memory.md#context-compaction):
the older part becomes a summary placed right after the system prompt, so the system prompt and its cache are never
touched; the history after the summary is cached again from the next turn.

What still invalidates the cache, by design:

- Changing the agent's tools, personality (`SOUL.md`, read when a chat starts) or model. Tools come before the
  system prompt in the cached prefix, so a change in the tool list (an MCP server
  connecting, going down or being disabled) also invalidates the system prompt. That
  is why MCP notes live in the system prompt and are not split into a separate block.
- A different chat or model: each has its own prefix.
- A pause longer than the cache lifetime.
- Editing earlier messages, and a compaction (once, when the summary replaces the older messages).

The web debug panel and the saved `usage_report` show the result on a second line
of the usage report:

```
cache: read=4958 (91% of input) write=13
```

`read` are input tokens served from the cache, `write` tokens stored in it for
later, and the percentage is the share of input that was read. The line is absent
when the provider returns no breakdown (it is unknown, not zero). The report covers
the last model call of the turn, so a turn that used tools shows the final call
only. The chat history also stores `cache_read` and `cache_write` next to the saved
input and output tokens. Prefer this line to the cost estimate when checking that
caching works: after the first message of a chat, `read` should be close to the
whole previous context.

## telegram orchestrator

Opt-in automatic agent choice for Telegram messages that start a new chat (user-facing behaviour in
[Telegram](../user-guide/telegram.md#telegram-orchestrator-automatic-agent-choice)):

```yaml
orchestrator:
  enabled: false                 # default false; users can override it in Settings
  model: typesafe/jev-1.14       # OpenRouter decision model
  api_key: OPENROUTER_API_KEY    # env var NAME of the key, never the secret
  # zdr: true                    # optional override of the user's require_zdr; unset follows the user
  min_confidence: 0.6            # 0..1; below it the pick is "uncertain" and the user gets candidate buttons
  timeout_seconds: 4             # above 0; a slower router is ignored (preferred agent answers)
  grace_seconds: 8               # seconds before a confident pick answers
  uncertain_grace_seconds: 20    # seconds before the default (core or preferred) agent answers when unsure
```

`model` must be a *decision model* served by OpenRouter's alpha Decisions API (`POST /api/alpha/decisions`); others
that share the API are `perplexity/pplx-decider-flash-v1.2`, `liquid/d1.1` and `cloudflare/clef-flash`. Unknown keys or
out-of-range values stop the start-up. The per-user switch `orchestrator` and the `core_agent_id` live in the user's
[preferences](user-yaml.md#preferences-api). Only the message text and the agents' ids, names and descriptions are sent.

## file_panel

Limits of the read-only [file panel](../user-guide/file-panel.md) ([API](../architecture/file-panel-api.md)); every key is optional.

```yaml
file_panel:
  open_backends: [local, dev]  # terminal backends browsable without a confirmation; others need the user's grant (8 h per web session)
  max_file_mib: 25             # at least 1; larger files answer 413
  max_entries: 2000            # at least 1; a longer folder is listed truncated
```

## terminal

Framework-wide limits of the [terminal tool group](../user-guide/terminal.md); every key is optional and unknown keys stop the
start-up:

```yaml
terminal:
  approval_timeout_seconds: 300  # at least 1; a pending approval is denied after this long, unless the user set their own expiry (Settings, 0 = never)
  allow_local: false             # accept `type: local` backends (commands run on THIS host); trusted single-user installs only
  default_timeout_seconds: 60    # at least 1, must not exceed max_timeout_seconds
  max_timeout_seconds: 600       # at least 1; ceiling for any command timeout
  max_output_chars: 20000        # at least 1; ceiling for the output returned to the model
  protected_paths: []            # extra glob patterns (repo-relative or absolute) a `local` backend may never read or use
```

`protected_paths` adds to the built-in set of the local backend (SSH private keys of every user's backends, `.config/secrets.env`,
`.env` files, `.config/**/keys/`, Claude login credentials, `/proc/*/environ`); see
[protected paths](../user-guide/terminal.md#protected-paths-local-backend). A pattern that matches a folder protects everything
inside it. It has no effect on SSH backends.

`RECALL_TERMINAL_ALLOW_LOCAL=true|false` in the process environment overrides `allow_local` (so a server can enable the local
backend without editing the tracked file); see [environment variables](environment-variables.md). A local backend gives its agent
the whole host: inside Docker, every user's `/app/.config` and `/app/data` ([security notes](../deployment/security.md#terminal-sandbox)).

## approval_rules

The installation layer of the [approval rules](../user-guide/terminal.md#approval-rules) (same shape as in `user.yaml` and the agent file):

```yaml
approval_rules:
  default: ask   # allow | ask | deny for what no rule covers
  rules:         # [{verdict, tool, id, command, path, backend, backend_kind, dangerous, reason}]
    # shipped: free on disposable sandboxes, dangerous actions still ask; trusts each backend's `kind`
    - {verdict: allow, tool: any, id: sandbox-free, backend_kind: sandbox, dangerous: false}
```

Shipped: `default: ask` and no rules (every action asks, as with `manual`), plus a commented example that allows `ls`, `cat`, `git status`
and file reads on `sandbox` backends. Deny beats ask beats allow across the three layers; the user and agent lists add to this one. Hardline
commands and protected paths are refused before any rule is read. Unknown keys stop the start-up. A rule or default that allows everything on
a `machine` or `local` backend makes every agent below `admin` that uses such a backend invalid. Edit it and restart.

## subagents

Framework-wide limits of the [delegate tool group](../user-guide/delegation.md) (a worker agent in a hidden chat); every key is optional and unknown keys
stop the start-up. An agent's [`delegation` block](agent-yaml.md#delegation) can override the default timeout and lower the parallel and token limits. Depth is fixed at 1 (a worker cannot launch tasks).

```yaml
subagents:
  max_parallel_per_parent: 5     # at least 1; tasks running at once for one parent chat
  max_parallel_per_user: 10      # at least 1; tasks running at once for one user
  max_launches_per_turn: 5       # at least 1; task_start calls in one parent turn
  timeout_seconds: 600           # default wall clock per task, at least 1 s, no fixed maximum
  max_tokens: 5000000            # any number of tokens (no fixed maximum) = input + output tokens of one task, summed over every model call (cached reads included; counted after each call). 0 = no cap, NOT recommended
  result_max_chars: 30000        # at least 1; longest result text handed back to the parent
  rate_limit_cooldown_seconds: 300  # seconds, 0 = none; after a provider rate limit (429) no task starts for this long
  max_followups: 5               # 0 = none; task_send follow-ups per task
  wake_debounce_seconds: 1.5     # at least 0; results ending within this window are delivered as one message
  closeout_attempts: 2           # 0 = off; closeout turns after a timeout, token cap or empty result (0 = off)
  closeout_seconds: 60           # at least 1; wall clock of one closeout attempt
  closeout_tokens: 20000         # at least 1; tokens one closeout attempt may use beyond the task's token cap, plus 3 times the worker's latest context size
```

A provider rate limit fails the task (reason `rate_limit`) and blocks launches for the cooldown; it is never retried. The same numbers are stated to the agent in
the `task_start` description and its system prompt.

## approval explanations

A small model writes one or two sentences on every approval card (web and Telegram): what the action does and why
the agent is probably running it. It reads the last few turns of the chat plus the tool, backend, directory and command.

```yaml
approval_explain:
  enabled: true
  model: claude_subscription:haiku
  api_key: OPENROUTER_API_KEY
  # zdr: true
  max_context_chars: 3000
```

`model`, `api_key` and `zdr` work as in [chat naming](#chat-naming) (a `claude_subscription:` model runs with the
requesting user's own Claude login). `max_context_chars` (at least 1) limits the conversation tail it sees. The text is
in the user's language. Behavior:

- the card is shown at once and the sentence is added when the model answers (an `approval_explanation` event); a
  failure or an answer after the card was settled leaves the card as it was;
- the explanation is informational only: it never changes the risk, the options or the decision, and the command is
  always shown as is. The command and the conversation are untrusted data for that model;
- `enabled: false` turns it off for everyone.

## approval review

In the `smart` approval mode, a small model reviews an action before its approval card is shown: it approves it (no
card) when it is clearly part of what the user asked in the conversation, and otherwise escalates (the card is shown,
with the model's explanation). It can never deny and never widens permissions.

```yaml
approval_review:
  model: claude_subscription:haiku
  api_key: OPENROUTER_API_KEY
  # zdr: true
  timeout_seconds: 20
  max_attempts: 3
  max_input_chars: 20000
```

`model`, `api_key` and `zdr` work as in [approval explanations](#approval-explanations). It reads the last ten user
messages, the last eight tool steps of the current reply and the action. The decision comes only from a forced `decide`
tool call; text in tool results, files and web pages is data and never counts as authorisation. Any failure (provider
error, `timeout_seconds` for all attempts together, no valid call after `max_attempts`) escalates: the card is shown. The explanation is at most 400 characters: a longer valid answer is sent back once or more (within `max_attempts` and the timeout) to be rewritten with the same verdict and `enough_context`; if the rewrite fails, the first decision stands with its explanation shortened to a complete sentence or an ellipsis.

The prompt is a fixed safety preamble plus a guidance part. Each user can replace the guidance with their own text (the
`approval_review_prompt` preference or `user.yaml` key, at most 4000 characters, empty = the built-in guidance); the preamble can
not be edited. See [reviewer instructions](../user-guide/terminal.md#reviewer-instructions).

## chat naming

The root `settings.yaml` holds a framework-wide small model used to generate chat
titles. Like Tavily, it uses one shared key referenced by env var name:

```yaml
chat_naming:
  model: openai/gpt-4o-mini
  api_key: OPENROUTER_API_KEY
  # zdr: true   # optional override of the user's require_zdr
  min_messages: 5
```

`model` is an OpenRouter model ID (or a `claude_subscription:<model>` reference,
which runs with the requesting user's own Claude login; see
[claude subscription](../user-guide/claude-subscription.md)), the optional `zdr` overrides the user's
`require_zdr` (true restricts routing to zero data retention providers; unset follows
the user), and `min_messages` (at least 1) is the number of user and assistant messages
required before a title is generated. Behavior:

- the title is generated once, after the reply that reaches `min_messages`, and stored
  in `<chat_id>.title.json` next to the chat's other metadata; it is not regenerated
- shorter chats are named by an idle sweep: a chat with no title, at least one user and one assistant message and
  no message for over an hour (fixed, not configurable) gets a title from the same model and rules, whatever its length.
  The services check every 15 minutes. Task chats, disposable and hidden chats, automation reports, chats with a reply
  running or queued and chats that already have a title (also a rename) are skipped; a chat written to again just
  restarts the hour. Run it once by hand for old chats with `python -m src.admin name-stale-chats [--user U] [--agent A]
  [--dry-run]` (`--dry-run` calls no model)
- the model must call a `set_chat_title` tool; only a valid argument (one line, at most 35 characters, no
  "Title:" label) is stored, never plain text. An invalid answer is retried once; if it fails again
  nothing is stored and naming is tried again after the next reply
- if the env var is unset or the naming request fails, a warning is logged and the
  chat keeps its previous title; the reply has already been delivered by then. An
  unreadable title file is an explicit error, not a fallback
- the title is shown in the chat list and removed with the chat
- users can rename a chat with messages from the web chat list (✎ or double-click the title),
  or with `PUT /api/agents/<agent_id>/chats/<chat_id>/title` and `{"title": "..."}`. the
  title is trimmed to one line of 1-60 characters (otherwise `400`) and replaces the
  stored one; automatic naming never overwrites an existing title

## observability

```yaml
observability:
  enabled: true          # false: nothing is recorded and no file or folder is created
  db_path: null          # null: <data_dir>/.observability/obs.sqlite3
  detail_days: 90        # per-request samples older than this are deleted
  writer_capacity: 2048  # samples queued in memory; further ones are dropped and counted
  writer_batch_size: 100 # samples stored per transaction (at most writer_capacity)
  process_sample_s: 60   # seconds between samples of this process (memory, CPU, threads, open files); at least 10
```

Each web and Telegram process opens a local SQLite store (WAL), records one run (role, version, build), counts HTTP exchanges with a passive ASGI middleware (outermost layer of the web app) and writes them in batches from one background thread. The default folder `.observability` sits directly in the data folder, beside the per-user folders: it is not a valid user or agent id, and uploads cleanup, chat media walks and user folder pickers skip or refuse it. Only counts, byte sizes, a fixed route group, method, status and durations are stored: no URLs, headers, payloads, paths or user ids. The environment variable `RECALL_OBSERVABILITY` (`0` or `1`) overrides `enabled`. If the store cannot be opened or started, one registered log event (`observability.unavailable`) is written and the process continues without metrics. A clean shutdown flushes the writer and records a clean stop; a run without a stop stays open. A retention thread deletes samples older than `detail_days` in batches of 500 with short transactions (first pass a minute after start, then hourly); runs and deployments are kept. Every `process_sample_s` seconds (and once at start and at a clean stop) the process also stores its own resident memory, CPU percent since the previous sample (unknown for the first), thread count and open file descriptors or handles, read with `psutil`; the host, cgroup and container are never read, and a value the platform does not give is stored as unknown, never 0. Process samples are deleted with the same `detail_days` rule. Writer counters (written, dropped, lag) are available in code only; there is no UI or API yet.

Turns and reads after replies (schema v7), exact semantics:

- `turns`: one row per finished turn, written at the single point where the chat service ends a turn (web, Telegram, tasks, automations, dream; other callers are `other`): time, user id, channel, outcome (`ok`, `error`, `cancelled`, `interrupted`) and duration. No text.
- `replies`: one row per successful web chat send (the POST of the chat messages route). `reads_after` counts GET requests of the chat window, one agent's chat list or all chats made with the same session cookie and STARTED within 10 seconds after the reply stream finished. These are reads observed after the reply, not proof that the reply caused them, and several browser tabs share one cookie, so reads from any tab count. A new send closes the previous window of that cookie; at most 1000 windows are open at once (a reply beyond that opens no window and is counted in memory only).
- The cookie is only ever held as a salted in-memory HMAC for as long as its reply window is open; it is never written or logged. There is no session duration, presence or session-hour metric and the browser sends no extra beacons.
- Windows are expired lazily: a finished window is written when the next web request arrives (about 40 seconds after the reply at the earliest), and at a clean shutdown every still open window is flushed as it stands. On an idle server the row is therefore persisted late, and a window cut short by shutdown holds fewer than 10 seconds of observation; a crash loses open windows.
- Recording never raises: a failure in any step is counted and the request or stream continues.
- Both tables are deleted with the same `detail_days` rule.

Dashboard use (admin Overview and Network tabs; no new settings):

- Overview adds finished turns by channel (web, telegram, task, automation, dream, other) and the number of distinct users who had a turn in the window (a count of users with turns, not of users present). Both follow the user filter; with no turn the cards say so instead of showing 0.
- Network adds, per window: a table of response sizes and counts by declared route template (top 20 by bytes, the rest in one row; requests without a template are grouped as static files or by route group, never by path); a table of bytes before and after encoding by traffic kind and a "sent per byte before encoding" ratio over responses that know both sizes (older rows and unknown sizes are left out, identity is exactly 1); reads after a reply p50 and p95 over windows that were not cut short by a stop (labelled approximate, with the sample count); and response bytes per web turn, an aggregate of all non-dashboard traffic divided by web turns, not the cost of one message (no value when there is no web turn). HTTP and reply rows carry no user, so the Network tab ignores the user filter. The A/B comparison shows the same metrics with the sample count of each window.

## logging

```yaml
logging:
  level: INFO           # DEBUG, INFO, WARNING, ERROR or CRITICAL
  retention_days: 14    # rotated files older than this are deleted
  max_total_mb: 500     # above this total the oldest rotated files go first
  max_file_mb: 50       # a file rotates early above this size
```

Each process writes one JSON-lines file in the logs folder (`web.jsonl`, `telegram.jsonl`, `cli.jsonl`), rolled at local midnight to `<run>.YYYY-MM-DD.jsonl`. The environment variable `RECALL_LOG_LEVEL` overrides `level`. Records contain only technical data. The message is never written: `event` is a fixed name registered in `src/utils/logevents.py` (for example `llm response`, `mcp.server.started`) or a generic `log.<level>`, and `component` is a registered name, `external` (other libraries) or `unknown`. Positional arguments are never written as values: each is reduced to its kind (`<int>`, `<str len=8>`, `<list n=3>`, `<other>`), at most 16 per record, so even numeric ids and booleans do not appear; fields come from an allowlist with strict shapes (`user_id`, `error_code`, `status_code`, `provider`, `model`, `tool`, `duration_ms`, `count`, ...; a value that does not fit is `<redacted>`, NaN and infinity never appear) and, for exceptions, the record has the type and code frames without the message. The only identity in a record is the internal `user_id`. A failed log write prints only the error type on stderr. Cleanup removes only rotated files of this layout; older `<timestamp>_<run>` folders and any other file are never touched. Read the files with `python -m src.utils.logview`.

```
python -m src.utils.logview [web|telegram|cli] [--level WARNING] [--since 2h] [--user ID] [--follow] [--dir PATH]
```

prints `time LEVEL component event key=value ...`, oldest first; `--follow` (needs a run) keeps printing new lines of the live file.

The admin dashboard (Dashboard tab, administrators only) reads this store. Overview, Tokens, Performance and Errors come from the model call records: tokens by function and provider (input plus output as reported; cached and reasoning tokens are drawn as separate lines because they are parts of input and output, never added again), response time p50 and p95 per bucket (nearest rank over finished chat replies, p95 empty under 5 samples), time to first token and output tokens per second per provider (streaming calls that know both values), errors by type and by outcome with a grouped table, and cost only when a provider reported one. A call without usage is counted apart, never as 0, and a value that cannot be known shows "Not available" with its reason. Buckets are chosen by the server (at most 500 points) and a deployment change inside a bucket starts a new point. Tokens shows tokens by provider or by provider and model, and the prompt-cache section (the Provider / Model toggle chooses the breakdown of the three chart pairs: tokens, cache reuse and estimated retention; the endpoint takes `variant=provider|model`, default `provider`, anything else is a client error, and the server draws only the chosen one, so each variant has its own ETag and the page asks again when the toggle changes): reuse (weighted read over input), estimated retention (comparable chat calls only, per basis), full and partial losses, a retention histogram and tables by provider and model, call position and exclusion reason; a figure nobody reported is Not available, never 0. Performance also reads the recorded agent steps: associative lookup latency (whole lookup per mode, plus the index search p95) and outcomes (no lookup needed, query discarded, no matches, found, error, cancelled) with fragments per found lookup, late hits and lookups with matches; tool execution time without the approval wait, with a table by tool kind (every MCP tool is one row); approval wait for the smart reviewer and for cards, with outcomes by kind. The dashboard only shows what is implemented with real data: a metric that is not measured (active chats, bytes per message, open streams) is not in the payload or the interface, and a section without content is not in the navigation. A value that is known to exist but has no data in the window (an empty window, a p95 under 5 samples) stays as an empty state with its reason. Deployments lists the builds seen in the window (version, build, first and last seen, runs per role, unexpected stops) and the runs that started in it.
