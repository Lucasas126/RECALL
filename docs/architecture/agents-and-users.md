# agents and users

The platform is multi-user. Each **user** (a human, identified by `user_id`) owns one or more **agents**; each agent belongs to
exactly one user. Users never see each other's agents, data or memories, and nothing is shared implicitly between agents.
How to manage them day to day is in the [agents guide](../user-guide/agents.md); the files are described in the
[user.yaml](../reference/user-yaml.md) and [agent.yaml](../reference/agent-yaml.md) references.

```
user --owns--> agent --scoped--> sources (mind_palace, conversations, agent files, dream state, user folders)
```

## identity resolution

Channels map an external identity to a `user_id`; unknown identities are rejected. There is no registration flow.

- **web**: the Argon2 `password_hash` in `.config/<user_id>/user.yaml` is checked at login and the id is stored in a signed,
  HTTP-only session cookie (see [web authentication](../reference/settings-yaml.md#web-authentication)).
- **Telegram**: `TELEGRAM_ALLOWED_USERS` maps `<telegram_id>=<user_id>` entries, several users per bot ([Telegram](../user-guide/telegram.md)).
- **CLI** (`cli.py`): the `USER_ID` / `AGENT_ID` values of `.env`.

After that the target agent is chosen (explicit selection, else the user's last used agent (`agent_id`), else the first one in `agents`; new chats nobody picked an agent for use the
user's default agent, `default_agent_id`, falling back to the first one),
its `SourceRegistry` is built scoped to user and agent, and the message is handled.

## data layout

```
data/<user_id>/<agent_id>/
  SOUL.md  soul_history/  memories/  skills/     the agent's own files (source `agent`)
  mind_palace/  conversations/                    notes and chats
  dream/                                          dream state (not readable by tools)
  .index/                                         vector index (Chroma + manifest)
```

Profile pictures live beside these folders, never inside one: `data/<user_id>/.avatars/<agent_id>.png` and `_user.png` (the user's own),
so no agent tool can list or write them (see [profile pictures](../reference/api.md#profile-pictures)).

Everything an agent produces lives under its user's folder. The vector index belongs to the agent, so retrieval never
crosses users or agents. See [dream mode](../user-guide/dream.md#per-agent-files) for the file roles.

## what an agent instance is

- **identity**: id, name, description and its own files: `SOUL.md`, memories, skills.
- **data scope**: its mind palace, conversations and user folders.
- **tool policy**: the tool groups and MCP servers it may use.
- **chat behavior**: streaming, reasoning, memory, associative-memory mode, optional default model, dream settings.

Model ids and providers belong to the **user**, not the agent: the user's defaults apply unless the agent sets
`chat_config.model` or a chat has its own selection (precedence: chat > agent > user; see
[models and providers](../user-guide/models-and-providers.md)). Embeddings use the user configuration.

## Shared agents (spaces)

A space is a pseudo-user (`kind: space`, id `space-<8 hex>`) that owns agents shared by several member users; it has no
password and never logs in. Design and plan: [shared agents](../project/design-shared-agents.md).

Implemented:

- A space's `max_level` is derived: the lowest `max_level` of its members. A missing or invalid member makes the space
  unusable (fail closed: its agents answer 404 and are left out of listings, even if it was valid before).
- Data stays keyed by `(owner, agent)`, where the owner is the user or the space. Every `/api/agents/{agent_id}/...` route
  resolves the owner with `ChatService.agent_owner(person, agent)`: the person's own agent first, else the agent of a
  space they belong to, else the person's own id (so a non-member gets the same 404 as for another user's agent).
  What is per person (preferences, language, usage, audit) keeps using the logged-in person.
- `GET /api/agents` and `GET /api/chats` include the space agents and their chats with `shared: true` and `space_id`; all
  members see the same chats and approvals.
- The admin user list (`/api/admin/users`, `user_overview`) does not list spaces; the admin CLI has `space` commands.
- The list of spaces is cached and reused while the `space-*` folders and their `user.yaml` files are unchanged.

- **Owner resolution** is by id: agent ids must be unique across a person's private agents and their spaces; a clash is refused
  at share and accept time. `resolve_owner(user, agent)` in `src/config/spaces.py` is the single lookup.
- **Isolation.** Private agents cannot @mention, delegate to or list a space's agents, and the other way round; inside one
  space they work as between agents of one user.
- **Billing.** The space has a `billing_user` (the creator). Its provider settings, secret variable names and Claude login are
  copied at creation; Claude login and usage resolve against that user's folder only.
- **Speaker.** A message to a space agent is stored with `author` and sent with a `[NAME]` prefix. `USER.md` has one
  `## <member id>` section per member (`src/agent/user_sections.py`), limit scaled by member count (max 5x).
- **Moving** (`src/service/agent_move.py`, `AgentMover`): share moves the agent from a user to a space, unshare moves it back to
  the only member or copies it to each member, and leaving regroups it into the space of the remaining members. Each move needs
  the agent idle (no active or queued reply, checked under the slot lock), moves config, data, avatar and automations (copies
  start paused), does not copy `.index` (reindexed in the new owner), and writes an audit entry in each affected owner.
  Unshare copies drop keys and MCP tokens and cap the level by the user's `max_level`.
- **Invitations** (`src/service/invitations.py`): one JSON file per invitation in `<data>/.invitations/` (`pending`, `accepted`,
  `declined`, `revoked`), written atomically and serialised by a lock. `ChatService.invite|accept|decline|revoke|leave_shared`
  with routes `POST /api/agents/{id}/invitations`, `GET /api/invitations`, `POST /api/invitations/{id}/accept|decline|revoke`,
  `POST /api/agents/{id}/leave|unshare`. Nothing moves until accept; any member may invite or revoke.
- **Web.** The agent settings have a Share block, the Agents tab a "Shared" section, the pending invitations and a dot; chats of
  shared agents carry a "shared" tag.
- **Live sync.** `ChatService.changes` (`src/service/live.py`) is an in-process notifier per `(owner, agent, chat)`: send, `@person` delivery, edit/rewind, reply start/end, rename and delete publish a kind; nothing is kept without subscribers. `GET /api/agents/{id}/chats/{chat}/events` (same membership 404) streams `event: change` `{kind}` as SSE with a keepalive comment every 20 s. The web client opens one EventSource for the open chat of any agent (another member, or the same person on another device or tab) while the tab is visible and runs its summary check on each notice; the 1.5 s poll stays as a fallback (every 15 s while the stream is healthy).

Notifications go to every member; Telegram replies only to the speaker. `delete-user` (admin CLI, or the trash button in Settings > Users) takes a user out of their spaces first: shared agents stay with the other members. A user folder removed by hand instead makes their spaces unusable until `space remove-member` is run. User view: [shared agents](../user-guide/shared-agents.md).

## isolation

Isolation is enforced in one place: the per-agent `SourceRegistry` (path resolution and traversal guard) and the per-agent
index namespace. A user folder belongs to the agent that lists it in `folders:`; paths are validated when the agent is saved.
Binding an Obsidian vault through the safe/auto overlay (a per-agent shadow tree) is a planned design, see
[overlay](obsidian-overlay.md); today a user folder pointing at the vault is the way to use one.

## tool separation

- each agent has a **tool-group policy**: a selection from the shared catalog (`memory_read`, `memory_edit`, `web`, `self`,
  `folders_read`, `folders_edit`, `terminal`, `delegate`, see [tools](../reference/tools.md#tool-group-catalog));
- each agent also chooses which shared **MCP servers** it uses, optionally read-only, with a tool selection and extra
  instructions; they act on the agent's own user's connected account ([MCP servers](../user-guide/mcp.md));
- legacy `allow`/`deny` lists are still accepted as an additional per-tool filter;
- dream sessions use their own toolset ([dream mode](../user-guide/dream.md#dream-toolset)); recall mode (planned) would restrict it further.

The effective toolset is `agent_policy ∩ mode_toolset`. For a tool call: (1) is the tool in one of the agent's selected
groups, (2) does the current mode expose it, (3) does the target `source:path` resolve inside one of this agent's sources?
If any check fails the call is rejected before touching data.

## subagent tasks

The `delegate` tool group (async `task_start`, the wake, task tools; see [delegation](../user-guide/delegation.md)) adds a second kind of chat run, owned by the
`TaskManager` in `src/service/tasks.py`, which `ChatService` creates and binds to every reply through `RunContext.tasks`:

- **Store.** `data/<user_id>/.tasks/` holds one JSON record per task (read-modify-write under `.state.lock`, atomic writes), `<id>.run.lock` held by the executing process
  (a free lock on a non-terminal task means its executor died: `failed`, `owner_lost`) and `.state.json` with the per-user rate-limit cooldown.
  The folder starts with a dot, so it cannot collide with an agent folder.
- **Worker chat.** A hidden chat of the launching agent, created with a `<chat_id>.task.json` mark (`ConversationsSource`, `ChatTask`) written before the transcript exists, plus the
  disposable flag. `chats()`, `latest()` and `prune_empty()` skip task chats; `Agent` reads the mark to become an ephemeral worker (the parent's `instructions` as its system prompt, no
  SOUL, memory, MCP or associative search, only the granted tool groups) and `DISPOSABLE_BLOCKED_TOOLS` keeps it from launching tasks (depth 1).
- **Run.** The manager drives the worker through the public `ChatService.send` in a daemon thread and a watchdog thread (wall clock; the token cap is enforced from a usage hook the agent calls after each
  model call, set up in `ChatService._run`). A stop uses `ChatService.cancel_chat_run`, which cancels without deleting. Provider rate limits end the task as `failed`/`rate_limit` and
  block new launches for a cooldown; nothing is retried.
- **Async tools (phase 2a).** `task_start` returns the id at once (`wait=true` still blocks, `wake=false` is fire-and-forget). `task_list`, `task_result`, `task_wait` (max 120 s, polls like
  `ApprovalBroker.request` and honours the parent's `CancellationToken`), `task_stop`, `task_steer` and `task_send` are methods of the manager (`list_for`, `result`, `wait`, `stop_task`,
  `steer`, `send`) that take an `owner` (agent id, chat id) the tools fill from `RunContext`, so a task is only reachable from the chat that launched it. A UI passes `owner=None` after its
  own user check. `steer` reuses `ChatService.send` on the worker chat: the unfinished reply is interrupted and kept, the correction is appended, and the driver thread follows the continuation's
  feed, so the task only ends when the corrected reply ends. `send` (task_send) is another `ChatService.send` into the same persisted worker chat (full context) with a new run lock, a fresh
  timeout and token cap (`base_in/base_out` keep the earlier usage in the record), at most `subagents.max_followups` per task.
- **Wake.** When a task with `wake.state = pending` ends, `TaskManager._schedule_wake` starts a ~1.5 s debounce timer (`subagents.wake_debounce_seconds`) per parent chat. The flush
  (`_deliver`) claims every unread result of the chat atomically under the store lock (`pending -> claimed`, so two flushes or two processes never deliver the same result), builds one
  text (`wake_frame`/`wake_block`: header `[RECALL task result, not written by the user]`, one `<task_result untrusted="true">` block per task, an instruction to answer the user's latest request first)
  and calls `ChatService.send_system(..., source="task", meta={"task_ids", "task_runs"}, steer=False, frame=wake_frame)`. That builds a `_MessageRun` and goes through `_enqueue(steer=False)`: it
  is only appended behind the chat's runs and never cancels the active reply. A wake that is still queued when a second result arrives is merged into (one generation); the turn is logged by
  `Agent.invoke(meta=...)` as a user-role turn with `source: "task"` and `task_ids` (`get_chat` returns both). A user message keeps ordinary steering priority: a queued or generating wake is
  cancelled like any run, and the user's turn finds the wake turn in the history because `invoke` logs it before generating. Rules: results read through `task_wait`, `task_result` or
  `wait=true` become `consumed` and never wake (`task_wait` and `process_wait` also return early when `RunContext.input_pending` says a queued web message is deliverable, the same rule as `_steer_source`: no hold, no `keep_queue`, not cancelled; whatever has not ended keeps its own wake; tasks a `task_wait` is blocked on are skipped by the flush; a cancelled wait re-schedules); there is no cap on wake turns in a row: every result of a task the agent launched
  wakes the parent; delivery is idempotent (a run id
  `<task>:<follow-up n>` already listed in a turn of the chat is marked delivered, never rewritten); a cancelled task (stop, shutdown) sends no wake. Wake states: `none | pending | claimed |
  delivered | consumed | orphaned` (`held` was written by versions up to 0.14 with the removed `max_auto_wakes` cap; the service no longer reads it, migration `0003` turns such records into `pending` once at the first start).
- **Parent chat deleted.** `ChatService.delete_chat` (also `discard_chat`) first calls `TaskManager.cancel_for_parent`: the chat's running tasks are stopped (`cancelled`/`parent_deleted`,
  wake `orphaned`). A result whose chat is gone when the flush runs is `orphaned` too (the record and the worker chat stay readable); the chat is never recreated.
- **Recovery.** `TaskManager.recover()` (called from `ChatService.start_dream_scheduler`, i.e. at start of the web and Telegram processes) fails non-terminal tasks whose run lock is free
  (`owner_lost`, the parent is told) and schedules delivery of terminal tasks whose wake is `pending` or a stale `claimed` (only for chats whose origin the process serves, see the next item).
- **Process split (phase 4).** `web.py` and `run_telegram.py` are two processes with separate `ChatService`s that share only files. `ChatService(origins=...)` declares the chat origins a process drives
  (`create_app` → `{"web"}`, `build_application` → `{"telegram"}`; tests and the CLI declare none, then a process delivers its own tasks' wakes as before and claims nothing). The *executor* of a task is the
  process that runs the parent's turn; the *origin* of the parent chat (`<chat_id>.origin.json`) names the process that must deliver its wake. Mechanisms, all through the task store, no broker:
  (1) **commands inbox**: `TaskStore.enqueue` appends `{id, kind: stop|steer|send, text}` to `<task_id>.cmd.jsonl` under the store lock; `TaskManager.stop_task/steer/send` called for a task that is not
  live here but whose run lock another process holds return `{status: "queued", command}` instead of an error (`send` for a finished task just runs here). The executor's `poll_commands` (every 1 s, only
  while it has live tasks; also once more when a task ends) takes the file (`take_commands`, at-most-once), applies each through the ordinary `stop`/`steer`/`send` paths and records
  `{id, kind, status: applied|rejected|failed, note}` in the record's `commands` (`command_outcome`; the web view shows the last five). (2) **wake claim**: a finished task whose process does not serve the
  parent's origin leaves `wake.state=pending`; `poll_wakes` (every ~2 s, started by `ChatService.start_task_poller`, called from `start_dream_scheduler`, stopped in `close`) delivers the chats of its origins
  through the same `_deliver`, whose `_claim` is atomic under the store lock and writes `claimed_by` (process id) and `claimed_at`; a claim older than 60 s is taken over, so two pollers deliver once and a
  crash between claim and delivery loses nothing. (3) **recovery in the poller**: `_fail_dead` runs on every pass, not only at start-up. (4) **approvals are not relayed** (design decision 6): the executor
  mirrors `awaiting_approval` and `approval_channel` into the record only so that the other channel's task card says *awaiting approval (answer it in Web|Telegram)* (`view()["approval_elsewhere"]`); the
  approval card itself stays in the executor's channel. Task lists read the store, so every process shows the tasks of the parent chat wherever they run.
- **Task event hook.** `TaskManager.subscribe(callback)` (returns an unsubscribe function; `ChatService._tasks`) calls `callback(event: dict)` on the thread that raised it, errors are logged and
  ignored, listeners must not block. Events: `task_started` (`task_id`, `agent_id`, `chat_id` of the parent, `status`, `followup` for a task_send), `task_finished` (`status`, `reason`),
  `task_wake` (`chat_id`, `agent_id`, `task_ids`: a wake generation was queued; attach to it with `ChatService.follow`) and `task_orphaned` (`task_ids`). The web and Telegram layers
  subscribe to these in later tasks (task cards, a push of the wake reply); nothing in phase 2a does.
- **Terminal grants and approvals (phase 3).** `task_start(backends=[...])`: `TaskManager.launch` checks the names against `grantable_backends` (the parent's own `terminal.backends`, only with the
  `terminal` group; `delegate.granted_backends`), adds `terminal` to the task's groups and records `grant.backends`; the `ChatTask` mark also stores `backends`, `title` and `unattended`. `Agent._become_worker`
  narrows its copy of the config to those backends (the agent's approval rules apply unchanged) and `build_tools(worker_terminal=True)` keeps the terminal
  group in the otherwise disposable chat (`Agent._blocked_tools`: "excluded from learning" is separate from "tools blocked"; memory/self/folder-edit/`delegate` stay blocked). `TerminalSession.decide`
  is unchanged except for the routing: `ChatService._work` calls `TaskManager.bind_worker(context, mark)` for a task chat, which sets `RunContext.approval_target` (parent agent and chat),
  `task` (id, title, kind, worker: the attribution put in the approval payload), `approval_emit` (task events `task_approval` / `task_approval_resolved` for the parent chat, with `agent_id`, `chat_id`,
  `task_id`, `data`), `approval_wait` (pauses `_LiveTask.active_seconds`, which the watchdog compares with the timeout) and `interactive = not mark.unattended`. `ApprovalBroker.request` keys the
  pending approval by (user, parent agent, parent chat), so `ChatService.list_approvals`/`resolve_approval` and the owner check work unchanged; `pending_for_task` feeds `awaiting_approval` in
  `TaskManager.view` (task card and `/tasks`). The web polls the chat's approvals while a task with backends runs (`taskPoll` → `syncApprovals`); Telegram handles the two task events in
  `_handle_task_event` and registers the card under the parent chat. Approvals are shown only in the channel of the parent chat (no relay between channels). Unattended (`interactive=False`, for phase 7):
  the existing policy denies what would ask and runs only what an approval rule allows.
- **Not built yet** (later phases): other agents as workers, cross-process commands.

## @mentions of another agent

A hidden agent (`hidden: true` in its [config](../reference/agent-yaml.md#hidden)) can be mentioned like any other: hiding only affects the web selectors.

A person's message in agent A's chat that starts with `@<agent_id>` of another agent of the same user is answered by
that agent (B) instead of A; an unknown id or A's own id leaves it a normal message to A. Detection is in
`ChatService.send`, so web, Telegram and the API behave alike; edits, task messages and task chats never mention.

- **Permissions**: B runs through its normal path (its slot and agent factory) with its own SOUL, model, tool groups,
  level, approval rules and memory. It is not capped by A, unlike a subagent task. A does not run on that turn and
  never gets B's tools; only a person can trigger a mention.
- **B's prompt**: a note that it was called from A's chat and that its reply is shown there and kept in its own
  conversation, then up to `MENTION_CONTEXT_CHARS` (4000) characters of A's recent user/assistant turns inside an
  `<untrusted_context>` block marked as context, not instructions, then the text without the `@id` prefix.
- **Storage**: B answers in one chat of its own per originating A chat (origin `mention`, a `.mention.json` mark),
  reused by later mentions from that chat. That chat is born hidden (a `.hidden.json` mark): chat lists leave it out unless they ask
  for hidden chats, while indexing, search and Dream treat it as any chat. A's chat keeps the message as typed (`mention`) and a copy of B's reply
  with `author_agent` and `author_name`; A's model reads it as `[reply from agent B (<name>)]`.
- **Display and control**: A's chat stream is B's stream, opened by a `speaker` event (id, name, avatar). The web UI
  draws the reply with B's name and picture, live and from history. While B runs, A's chat is active: a reload
  follows B's run, Stop cancels it, and B's approval cards are listed there. Cards carry B's agent and chat ids,
  so they are answered in B's chat and an "always" rule lands on B. Telegram opens the reply with "<B name>:".
- The record of a running mention is in memory only; after a restart there is nothing left to follow.
