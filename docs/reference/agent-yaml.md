# agent.yaml reference

One file per agent: `.config/<user_id>/agents/<agent_id>.yaml`. The agent's personality is **not** here: it lives in
`data/<user_id>/<agent_id>/SOUL.md` (a missing file is an empty personality) with its memories and skills next to it, see
[dream mode](../user-guide/dream.md#per-agent-files). Agents have no `models` block (model ids belong to the user: see
[models and providers](../user-guide/models-and-providers.md)); unknown keys are rejected.

Defaults when a key is omitted: `stream: true`, `has_memory: true`, `reasoning: true`, `reasoning_effort: medium`,
`compaction.enabled: true`, `tools: true`, `associative_memory: llm`, `associative_execution: parallel`,
no dream trigger (manual only), `recall_knowledge: true`. The values in the example below are illustrative.

## agent file

```yaml
# <user_id>/agents/<agent_id>.yaml
id: aria
name: Aria
description: Helps with notes and planning  # optional; shown in the web agent list, not sent to the model
chat_config:
  stream: true                        # stream tokens as they arrive
  has_memory: true                   # keep conversation history in context
  reasoning: true                    # request and separate thinking tokens
  reasoning_effort: medium           # minimal | low | medium | high | xhigh | max
  reasoning_tokens: 20               # optional reasoning budget
  model: null                        # optional default chat model, e.g. claude_subscription:sonnet (see models and providers)
  use_task_complexity: false         # opt into worker models for incoming named delegation
  associative_memory: llm            # off | llm | question_only (see memory)
  associative_execution: parallel    # parallel | sequential
  keep_reasoning_in_memory: true     # store the thinking in context/history
  recall_knowledge: true             # the built-in, read-only `recall` skill (how RECALL works); false hides it from this agent
  max_tool_hops: 40                   # optional, at least 1, no fixed maximum: tool round-trips per turn (empty = settings.yaml agent.max_tool_hops)
  compaction:                        # summarise the older context of long chats (see memory: context compaction)
    enabled: true
    mode: percent                    # percent (of the model's context window) | tokens
    trigger: 50                      # compact when the context reaches this
    keep_recent: 20                  # recent tail kept verbatim; smaller than trigger
    model: claude_subscription:haiku # summary model; null = the chat's own model
  tools: true                       # enable the selected tool groups
  tool_groups: [memory_read, memory_edit, self]  # memory_read, memory_edit, web, self, identity, folders_read, folders_edit, terminal, delegate, permissions, agents
  mcp:                               # MCP servers enabled for this agent (see mcp.md)
    google_calendar: {tools: null, read_only: false, instructions: ""}
dream:                               # background self-review sessions (see dream.md)
                                     # no trigger = manual only (/dream start works either way); a leftover `enabled:` key is removed by migration 0002 at the first start
  every_hours: null                  # run every N hours, or
  daily_at: "04:00"                  # once a day at this local time, or
  cron: null                         # five-field cron in local time, e.g. "0 22 * * thu"
  every_chats: null                  # a session after N chats had a user message since the last dream started, or
  every_messages: null               # after N user messages since then; set only one of the five triggers
  model: null                        # null = the user's chat model
  reasoning_effort: medium
  max_tokens: 500000                 # input + output tokens per session
  max_minutes: 5                     # wall-clock limit (at least 1, no fixed maximum); wrap-up warning 1 minute before
  tools: [folders]                   # optional read groups for dreams: folders (default; also needs a folder read group), web (opt-in); `terminal` is rejected
  prompt: ""                         # empty = built-in default
  notify_telegram: false
folders:                             # user folders, each exposed as the source `<name>:` (see user folders)
  - name: notes                      # ^[a-z0-9_-]{1,32}$, unique, not a built-in source name
    path: /path/to/obsidian-vault    # must exist; never created
    indexed: true                    # feeds associative memory and query_memory (default true); un-indexing or removing the folder purges its chunks. A path that overlaps config, data, logs, the program folder, /proc, /sys, /dev, ~/.ssh or ~/.gnupg is rejected (see settings.yaml folders.allowed_roots)
    read_only: false                 # never writable, whatever the tool groups (default false)
terminal:                            # required by the `terminal` tool group (see the terminal guide)
  backends:                          # 1+ names from the user's `terminal_backends` in user.yaml, each with its own policy
    sandbox:
      workdir: ~/workspace           # default directory inside this backend (default ~ = its user's home)
      # timeout_seconds: 120         # optional per-backend override of the command timeout
    pc:
      workdir: ~
  default_backend: sandbox           # one of the keys above; required when more than one, used when a call names no backend
  timeout_seconds: 60                # default command timeout, at least 1 (capped by settings.yaml terminal.max_timeout_seconds)
  max_output_chars: 20000            # output returned to the model, at least 1 (capped by settings.yaml)
approval_rules:                      # optional: this agent's layer of approval rules (see below and the terminal guide)
  default: ask                       # allow | ask | deny for what no rule covers
  rules:
    - {verdict: allow, tool: file_write, backend_kind: sandbox, path: "~/workspace/*"}
level: collaborator                  # optional permission level (minimal|reader|assistant|collaborator|operator|admin); at most the owner's max_level
avatar_style: circle                 # optional: circle (default, the picture cropped into the accent-bordered circle) | free (shown as it is, for transparent PNGs)
hidden: false                        # optional: true leaves the agent out of the web agent selectors (not a security boundary)
delegation:                          # the `delegate` tool group (see the delegation guide); optional, defaults apply when the group is selected
  enabled: true                      # false removes `task_start` without removing the group
  allowed_groups: [web]              # groups a task may be granted; only `web` is grantable (never memory, folders, terminal, mcp, delegate)
  max_parallel: null                 # running tasks per chat, at least 1; can only lower settings.yaml subagents.max_parallel_per_parent (5)
  timeout_seconds: null              # wall clock per task, at least 1 s, no fixed maximum; null inherits subagents.timeout_seconds
  max_tokens: null                   # input + output tokens per task, any positive number; can only lower subagents.max_tokens (default: 5000000; 0 = no cap, not recommended)
  task_text_max_chars: 20000         # longest goal, context, instructions or steering text of a task, each; 0 = no limit
  default_model: null                # model of fresh workers when neither `model` nor a profile worker role applies (`provider:model`); null = the model of the launching chat
  targets: []                        # other agents of this user a task may be handed to: [{agent: scout, remember: false}]; empty = fresh workers only
```

`recall_knowledge` (default `true`, Basic > Advanced in the Agents tab) adds one line to the skills index and lets `skill_view` read the
built-in `recall` skill that ships with the code; see [RECALL knowledge](../user-guide/recall-knowledge.md). It applies to new chats.

The `terminal` block is only used when `terminal` is in `tool_groups`. The model picks the backend per call (the five tools
take an optional `backend` argument limited to these names); approvals, working directory and timeout follow the backend it
picks. A backend that does not resolve (unknown name, `local` while `terminal.allow_local` is off) is disabled with a warning
in the log and the agent keeps the others; when none resolves, or the block is missing, the agent still loads with the
terminal tools not built. `terminal.backend`, `workdir` and `approvals` at the top level of the block no longer exist. Dreams have no terminal: `dream.tools: [terminal]` and `terminal.allow_in_dream` are rejected with a validation error. See the
[terminal guide](../user-guide/terminal.md).

<a id="approval_rules"></a>`approval_rules` (optional) is the agent layer of the [approval rules](../user-guide/terminal.md#approval-rules): `default` (`allow`, `ask` or `deny`)
and `rules`, a list of `{verdict, tool, id, command, path, backend, backend_kind, dangerous, exact, reason}`; unknown keys are rejected. `exact: true` makes `command` / `path` match literally; the rules appended by *Always for this agent* on an approval card are exact `allow` rules with `reason: approved always for this agent` (list or reset them in the agent form, the [API](api.md#learned-approval-rules) or `python -m src.admin agent rules`). Saving the agent from the web form keeps this block. It adds to the
installation and user lists; deny beats ask beats allow. There is no per-backend approval mode (the old `approvals` key fails to load):
a `default: allow` or a rule that allows everything on a `machine` or `local` backend needs `level: admin` (a `sandbox` backend
only needs operator), else the agent does not load.

<a id="delegation"></a>The `delegation` block belongs to the `delegate` tool group, which exposes `task_start` (phase 1: a synchronous worker in a hidden
chat). The group is opt-in; selecting it without the block saves the defaults above. Unknown keys are rejected, and `allowed_groups` entries other
than `web` are refused. The timeout overrides the global default when set; parallel and token limits can only be lowered ([settings.yaml](settings-yaml.md#subagents)). See the
[delegation guide](../user-guide/delegation.md).

`delegation.targets` is a list of `{agent: <id>, remember: <bool>}` entries (default `[]`, at most 20, no duplicates, never the agent itself). Each `agent` must be
another agent of the same user: saving through the web app, the API or the admin CLI refuses unknown ones, `agent check` warns about them,
and renaming or deleting an agent rewrites (renames) or drops it in the other agents' lists. `task_start(agent=...)` only accepts a listed agent; the task runs
as that agent (its own SOUL and settings, its tool groups intersected with the grant) and the worker chat is stored under it. The target's
`chat_config.use_task_complexity` (default `false`) routes only incoming named delegation through the active profile's worker models.
See [handing a task to another agent](../user-guide/delegation.md#handing-a-task-to-another-agent) for model selection and fallback. `remember: false` (default) keeps the
task excluded from learning with memory writes blocked; `remember: true` makes it a hidden but ordinary chat the target's Dream may review, and the target keeps
its own `memory_read`/`memory_edit`/`self` tools (not `soul_edit`/`skill_manage`). A `remember` task is refused while the target is replying elsewhere.

### Memory limits

Optional `memory_limits` block: `soul_chars`, `memory_chars` and `user_chars` (any integer of at least 1) override, for this
agent only, the application defaults of the [`memory_limits` block of settings.yaml](settings-yaml.md#memory-limits). Each key is
optional; one left out (or the whole block) follows the application. A space agent multiplies the effective `user_chars` by its
members. The Agents tab shows the three fields under Advanced; empty means the application's default.

the agent's personality lives only in `data/<user_id>/<agent_id>/SOUL.md` (a
missing file is an empty personality; the agent YAML has no personality field),
with its memories and skills next to it; see [dream mode](../user-guide/dream.md#per-agent-files) for the
layout and the prompt assembly. when `tool_groups` is omitted, the default is
`[memory_read, memory_edit, web, self, identity]`; folder groups are always explicit.

## avatar_style

`avatar_style` is a top-level field, `circle` (default) or `free`; any other value is invalid. It only says how the agent's profile picture is
drawn: `circle` crops the image to fill the 32 px accent-bordered circle, `free` shows it whole (`object-fit: contain`) with no circle, border
or background, for transparent PNGs. It is written to the file only when it is not the default. A save without it (an API client that does not
know the field) keeps the stored value; the web form always sends it. The picture itself is not in this file: it is uploaded in the web form
(Basic > Profile picture) or with `PUT /api/agents/<agent_id>/avatar` ([API](api.md#profile-pictures)) and stored as
`data/<user_id>/.avatars/<agent_id>.png`, outside the agent's data folder. Renaming the agent moves it; deleting the agent keeps it, like the rest of the
data. Change the style from the CLI with `python -m src.admin agent set --user U --agent A --set avatar_style=free`.

## hidden

`hidden` is a top-level boolean, `false` by default (written to the file only when `true`). It is a presentation flag: the web UI leaves a
hidden agent out of the agent selectors (new chat, chat header, default and core agent choices) and lists it under **Hidden agents** in
Settings > Agents. Nothing else changes: the agent can be reached with `@<agent_id>`, is a delegation target, runs automations and keeps its
permissions, and the `@` list of the message box includes it. It is not a security boundary. A save without the field (an API client that does
not know it) keeps the stored value; the web form always sends it. `GET /api/me` and `GET /api/agents` carry it. From the CLI:
`python -m src.admin agent set --user U --agent A --set hidden=true`.

## level

The `permissions` tool group (view the user's agents and change their level, tool groups and approval rules; on itself groups and rules within its level and its level only lower; each change with the
user's approval) needs `level: operator` or higher, so `tool_groups: [..., permissions]` with a lower declared level is refused like any
group above the level. The `permission-manager` template ([admin CLI](../user-guide/admin-cli.md#templates)) sets it up.

The `agents` tool group (list, create, edit, rename and delete the user's agents, never their level, groups or rules; each change with the user's approval) has the same
minimum level, `operator`. The `guide` template holds both groups.

`level` is a top-level field (never under `chat_config`, which accepts unknown keys). It is optional. Without it the agent's
effective level is the lowest level that covers its configuration (tool groups, terminal backends, MCP servers, delegation
targets; see [permissions](../architecture/permissions.md#levels-and-services)).

**The rule**, checked when the agent is loaded, created or updated (web API, service and admin CLI):
`required level of the configuration <= effective level <= the owner's` [`max_level`](user-yaml.md#max_level-permission-levels).
An agent that breaks it is invalid and is not saved. The error names the agent, the service that needs the higher level and the
level it needs: HTTP 400 with code `level_exceeds_max` (declared level above `max_level`), `level_below_required` (declared level
below what the configuration needs) or `level_required_above_max` (the configuration needs more than `max_level`; remove that
service or ask an administrator to raise it). The level is also enforced at run time: tools of a group above the level are not built
and a call to one is refused (see [permissions](../architecture/permissions.md)).

Saving an agent without `level` (the current web form) keeps the stored level; changing it needs a new value, and removing it means
editing the file.

## loading

`load_agent(user_id, agent_id?)` reads `user.yaml` and the agent file, resolves the provider key from the environment and the effective `level` / `max_level`, and returns a `ResolvedAgent` (used to build the `Agent` and its `SourceRegistry`). if `agent_id` is omitted, the user's first agent is used.

checks today: the agent belongs to the user, the provider key env var (if configured) is set, and the level rule above holds.

planned: a `defaults.yaml < user.yaml < agent.yaml` merge, resource/folder
references, and a `ConfigStore` with a channel→user index for routing incoming
messages.

## mutability

`settings.yaml` is read at start-up (restart to change it). `user.yaml` and agent files are re-read on every request, and the
cached agent runtime of a chat is rebuilt on its next message when either file (or `.config/secrets.env`) changed on disk, whoever
changed it: the web API, the [admin CLI](../user-guide/admin-cli.md) in another process, or a hand edit. A file left invalid by a
hand edit does not stop the services: they keep the last good configuration, log the error and show a notice in the chat (an agent that was never loaded, for instance after an upgrade, is listed in the **Agents** tab as *Invalid configuration* with the reason, while the user's other agents keep working); the
agent list keeps working. Model favorites, per-chat selections and agent edits made through
the APIs above are persisted immediately, without restarting.
