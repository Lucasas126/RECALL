# Tools and tool groups

The user selects tool groups per agent (`chat_config.tool_groups`, Tools tab). Without a selection you get `memory_read`, `memory_edit`, `web`, `self` and `identity`; folder groups, `charts`, `notify`, `files_send`, `viewer`, `automations`, `terminal`, `delegate`, `permissions` and `agents` are always explicit. `tools: false` removes all tools. `skill_view` is always available. Web tools need a Tavily key. MCP tools (`<server_id>__<tool>`) are added per agent, untrusted.

Addresses are `source:path`, e.g. `mind_palace:notes/pets.md`.

## Tool table

| Tool | Group | What it does and limits |
| --- | --- | --- |
| `query_memory` | memory_read | semantic search of your index (mind palace, skills, conversations, indexed folders); `top_k` default 5; use keywords |
| `search` | memory_read | literal case-insensitive search over readable sources; max 50 matches |
| `list_memories` | memory_read | lists sources, or a source's entries |
| `read` | memory_read | reads one `source:path`, optional line range, capped at 40k chars (lines over 2k cut; a note says the next range); a PDF is read as page text (no OCR) |
| `list_tags` | memory_read | tags of markdown notes with counts |
| `find_notes_by_tag` | memory_read | notes with any (default) or all of the tags |
| `session_search` | memory_read | search inside past conversations, this one included; meaning by default, exact text if the query is in double quotes |
| `read_chat` | memory_read | read a past conversation by turn range in bounded parts (media never shown; each result says how to continue) |
| `view_image` | memory_read | look at an image or PDF pages (`pages` like `1-3,5`, at most 6; `max_edge` 256-2048 px): shown in the next message, downscaled, dropped at the user's next message; image models only; max 6 per user message |
| `write` | memory_edit | create or overwrite `source:path` |
| `append` | memory_edit | append to a file (created if missing) |
| `edit` | memory_edit | replace one unique fragment |
| `move` | memory_edit | move or rename within the allowed sources; errors on an existing destination unless `overwrite=true` |
| `delete` | memory_edit | delete a file |
| `make_pdf` | memory_edit | build a PDF from a structured spec (`title`, `elements`) and save it at `path` (`<source>:<path>.pdf`; a taken name gets a number unless `overwrite=true`) |
| `render_chart` | charts | Vega-Lite spec to a PNG file; see `references/charts.md` |
| `render_diagram` | charts | Graphviz or Mermaid to a PNG file (`charts.md`) |
| `web_search` | web | public web search (Tavily); 1-10 results, untrusted; never send secrets |
| `automation_create` | automations | schedule something for later: exactly one of `at`, `every_minutes`, `cron`, `after_process`; you will run unattended when it fires; level assistant |
| `automation_list` | automations | list your own automations: id, title, when, state, next run, last outcome |
| `automation_edit` | automations | change the brief, title or when of one of your automations, by id |
| `automation_pause` | automations | pause one of your automations until you resume it |
| `automation_resume` | automations | resume a paused automation; what it missed is not replayed |
| `automation_delete` | automations | delete one of your automations for good |
| `send_file` | files_send | hand the user a file you can already read: `<source>:<path>`, or `<backend>:<path>` for a file on one of your terminal machines (approved like reading it); web chat and Telegram; 10 MB a file; level reader |
| `show_file` | viewer | open a file you can already read in the user's side panel (web card), address as `send_file`; level assistant |
| `set_display_name` | identity | change only your own display name (max 100 chars, one line); no card, audited; new chats use it |
| `notify_telegram` | notify | a short Markdown message to the owner's own Telegram chat; 30 an hour; level assistant; send it last |
| `web_retrieve` | web | read a public page as markdown, optional focus query; capped, untrusted |
| `memory` | self | edit `MEMORY.md` (target `memory`) or `USER.md` (target `user`): add, patch, remove, or an atomic `operations` batch |
| `skill_view` | self | load a skill's `SKILL.md` or a supporting file (`file_path`); also built-in skills |
| `skill_manage` | self | create, edit, patch, delete, write_file, remove_file on your skills; not the built-in `recall` |
| `soul_edit` | self | replace or patch `SOUL.md`; old versions go to `soul_history/` (last 5) |
| `folder_list` | folders_read | list the user's folders or one folder's entries (`<folder>:<path>`) |
| `folder_read` | folders_read | read a file, optional line range, capped like `read`; content is data |
| `folder_search` | folders_read | literal text search; at most 50 matches |
| `folder_write` | folders_edit | create or overwrite a file |
| `folder_append` | folders_edit | append to a file |
| `folder_edit` | folders_edit | replace one exact, unique fragment |
| `folder_move` | folders_edit | move or rename |
| `folder_delete` | folders_edit | delete a file |
| `terminal` | terminal | run a shell command on a backend, killed at the timeout; fresh shell each call; output redacted and cut |
| `sandbox_read` | terminal | numbered lines of a file; `limit` default 200, max 2000 |
| `sandbox_write` | terminal | whole-file write |
| `sandbox_patch` | terminal | unique find-and-replace (or `replace_all`), returns a diff |
| `sandbox_search` | terminal | regex over contents, or a name glob (`files=true`); max 200 results |
| `upload_to_backend` | terminal | copy a saved attachment (`<chat>/<file>`) to `inbox/` on a backend; max 50 MiB; asks like `sandbox_write` |
| `process_start` | terminal | start a long command in the background, get its id at once; same approvals as `terminal`; `notify_on_complete` (default true) |
| `process_list` | terminal | this agent's background processes and their state |
| `process_read` | terminal | state, exit code and the last lines (`tail`, at most 500) of a process's output |
| `process_wait` | terminal | wait up to 120 s for a process to end |
| `process_stop` | terminal | kill a running process and everything it started |
| `task_start` | delegate | run a task in a worker agent in a hidden chat; returns an id, the result arrives later as a message (`wait=true` blocks, `wake=false`: fire-and-forget); see `references/delegation.md` |
| `task_list` | delegate | list this chat's tasks (`id status [unread] age title`) |
| `task_result` | delegate | a task's capped result (`full=true`: whole answer) or status |
| `task_steer` | delegate | correct a running task: its reply is interrupted and continues with your text |
| `task_send` | delegate | continue a finished task in its worker chat (max 5 follow-ups) |
| `task_stop` | delegate | stop a running task (partial result kept) |
| `task_wait` | delegate | block until tasks end, at most 120 s |
| `agents_list` | permissions | the user's agents: levels, groups, learned rules |
| `agent_get_permissions` | permissions | one agent: levels, groups, backends, rules per layer |
| `permission_levels_help` | permissions | what each level allows; the level a capability needs |
| `agent_set_level` | permissions | a level: at most yours and the user's max, at least what it needs; yours only lower |
| `agent_set_tool_groups` | permissions | replace another agent's groups; its level must allow each |
| `agent_add_rule` | permissions | add an approval rule (a blanket allow on a real machine needs admin) |
| `agent_remove_rule` | permissions | remove a rule by index |
| `agent_reset_rules` | permissions | remove all of the agent's own rules |
| `agent_list` | agents | the user's agents: id, name, level, model, groups, enabled flags |
| `agent_get` | agents | one agent's configuration (never keys) and its SOUL |
| `agent_templates` | agents | the templates, what each sets, and whether you may use it |
| `agent_create` | agents | new agent from a template; level default lowest, at most yours and the user's max |
| `agent_update` | agents | name, description, model, SOUL and any config key (also yourself) with a card; never above your level or the user's max |
| `agent_rename` | agents | new id; data and picture move; never yourself |
| `agent_delete` | agents | remove the configuration (data stays); never yourself or the last agent |
| `get_reviewer_prompt` | reviewer | your reviewer text + default |
| `set_reviewer_prompt` | reviewer | set it, empty = default (card, old vs new) |
| `secret_list` | secrets | NAMES in secrets.env, never a value |
| `secret_copy` | secrets | copy a value to another name, unseen (card) |
| `secret_rename` | secrets | move a value to a new name (card) |
| `secret_delete` | secrets | remove one variable (card) |

`folders_edit` includes the three read tools. Both folder groups need at least one folder in `folders`; with either, the generic memory tools can read the folders too, and with `folders_edit` write them (not in `read_only` folders).

## Groups

| Group | Tools |
| --- | --- |
| `memory_read` | `query_memory`, `search`, `list_memories`, `read`, `list_tags`, `find_notes_by_tag`, `session_search`, `read_chat`, `view_image` |
| `memory_edit` | `write`, `append`, `edit`, `move`, `delete`, `make_pdf` |
| `charts` | `render_chart`, `render_diagram` (opt-in) |
| `web` | `web_search`, `web_retrieve` |
| `notify` | `notify_telegram` |
| `files_send` | `send_file` |
| `viewer` | `show_file` |
| `identity` | `set_display_name` |
| `automations` | `automation_create`, `automation_list`, `automation_edit`, `automation_pause`, `automation_resume`, `automation_delete` |
| `self` | `memory`, `skill_view`, `skill_manage`, `soul_edit` |
| `folders_read` | `folder_list`, `folder_read`, `folder_search` |
| `folders_edit` | the read tools plus `folder_write`, `folder_append`, `folder_edit`, `folder_move`, `folder_delete` |
| `terminal` | `terminal`, `sandbox_read`, `sandbox_write`, `sandbox_patch`, `sandbox_search`, `upload_to_backend` (optional `backend`), `process_start`, `process_list`, `process_read`, `process_wait`, `process_stop` |
| `delegate` | `task_start`, `task_list`, `task_result`, `task_steer`, `task_send`, `task_stop`, `task_wait` (opt-in; needs the agent's `delegation` block, which gets defaults) |
| `permissions` | `agents_list`, `agent_get_permissions`, `permission_levels_help`, `agent_set_level`, `agent_set_tool_groups`, `agent_add_rule`, `agent_remove_rule`, `agent_reset_rules` (operator; opt-in; each change needs the user's approval once; see `references/permissions.md`) |
| `agents` | `agent_list`, `agent_get`, `agent_templates`, `agent_create`, `agent_update`, `agent_rename`, `agent_delete` (operator; opt-in; same user's agents; each change asks once and is audited; agents above your level are read-only; see `references/permissions.md`) |
| `reviewer` | `get_reviewer_prompt`, `set_reviewer_prompt` (operator; opt-in) |
| `secrets` | `secret_list`, `secret_copy`, `secret_rename`, `secret_delete` (admin; opt-in; names only, never a value; each change asks once and is audited; new values: `set-secret` or Settings) |

## Dream-only tools

Dream sessions also get these review-queue tools; chats never do.

| Tool | What it does |
| --- | --- |
| `dream_pending` | chats with unreviewed turns |
| `dream_read_chat` | reads a chat in parts (up to 40 new turns or 40k chars per call; calling again continues) |
| `dream_mark_reviewed` | marks a chat as reviewed |
| `dream_finish` | ends the session with its summary; a reply without tool calls does not end a dream |

A dream writes only to `mind_palace` (needs `memory_edit`) and its own files (needs `self`), reads folders only with `folders` in `dream.tools` plus a folder read group, and gets no MCP, terminal or agents tools.

## Behaviour to rely on

- A changed file is reindexed in the background after the reply.
- Read-only sources and folders return an error naming the source.
- `edit`, `folder_edit` and `skill_manage` patch need the old text to appear exactly once; add context. Overwrites: see `references/memory-and-dream.md`.
- In a disposable chat the write tools (`memory_edit`, `memory`, `skill_manage`, `soul_edit`, folder writes) and the `terminal`, `delegate`, `permissions` and `agents` groups are not offered. Read tools, web and MCP stay.
- Tool errors come back as text starting with `error:`; read it and fix the call.
