# memory

What the agent remembers and how it finds things again. Design details are in [associative memory internals](../architecture/associative-memory.md)
and [sources](../architecture/sources.md).

- **mind palace**: a private folder of notes per agent (`data/<user_id>/<agent_id>/mind_palace/`), written by the agent itself.
  The user does not normally read it. Always indexed.
- **conversations**: every chat is kept as a JSONL file and indexed one exchange per chunk.
- **personality and short memories**: `SOUL.md`, `MEMORY.md` and `USER.md` are always in the system prompt; skills are
  indexed. See [dream mode](dream.md#per-agent-files). A new agent's `SOUL.md` starts as a short default text that explains
  these files and the tools that edit them; the agent owns it and may rewrite it. To reset or opt in, empty the SOUL editor
  and use **Insert default template** in **Soul & memory**. Their maximum sizes (default 20000, 10000 and 10000
  characters) come from `memory_limits` of [settings.yaml](../reference/settings-yaml.md#memory-limits); each agent can override them in Advanced > Memory limits.
- **associative memory**: before each reply RECALL searches the agent's index and suggests the best fragments to the agent
  (modes, settings and the per-user maximum are below).
- **context compaction**: long chats summarise their older part instead of forgetting it (below).
- **dream mode**: background sessions in which the agent reviews recent conversations and curates its own files: [dream mode](dream.md).
- **user folders**: folders on the server (for example an Obsidian vault) that an agent may read and, optionally, edit
  (below). The Obsidian safe/auto overlay is a planned design: [overlay](../architecture/obsidian-overlay.md).
- **recall mode** (the agent enters its palace with a trimmed context and returns only what it needs) is planned, not implemented: [backlog](../project/backlog.md).

## associative memory

Each agent chooses in `chat_config` how it searches its memory before replying:

```yaml
chat_config:
  associative_memory: llm          # off | llm | question_only
  associative_execution: parallel  # parallel | sequential
```

- `off`: no search, no indicator and no associative-memory note in the system prompt
- `llm` (default): a small model reads the recent conversation and proposes a short
  search query, or decides nothing needs recalling
- `question_only`: the user's message (at most 1,000 characters) is searched as is, with
  no model call. It is faster, but it searches every message and cannot resolve references
  to earlier turns; the similarity threshold filters irrelevant hits

`associative_execution` (default `parallel`) chooses when the search runs. `parallel`
starts it beside the model call and, if it finds something while the reply is being
written, pauses the reply to add it (see
[associative recall in parallel](../architecture/overview.md#associative-recall-in-parallel)).
`sequential` waits for the search to finish before the model starts, so its result is
always in the first call and a reply is never paused, at the cost of the search time
added to the first token. The system prompt only mentions mid-reply hints in
`parallel`. It has no effect when `associative_memory` is `off`.

`true` and `false` from older agent files are still accepted and mean `llm` and `off`.
Other values are rejected when the agent is loaded. A chat without memory
(`has_memory: false`) never searches.

The root `settings.yaml` holds the framework-wide tuning shared by all agents. The
`llm` mode query step is a small, fast model call that runs before every reply, so it
should not use the chat's own model:

```yaml
associative_memory:
  context_messages: 8
  top_n: 5
  score_threshold: 0.45
  palace_slots: 2
  palace_threshold: 0.40
  palace_exclude: []
  max_per_address: 1
  source_rules:
    conversations: {max_per_hint: 1, min_score: 0.50}
    "obsidian*": {max_per_hint: 1, min_score: 0.50}
  usage_log: true
  query_model: openai/gpt-4o-mini
  api_key: OPENROUTER_API_KEY
  # zdr: true   # optional override of the user's require_zdr
```

`query_model` is an OpenRouter model ID (or a `claude_subscription:<model>`
reference, which runs with the requesting user's own Claude login; see
[claude subscription](claude-subscription.md)) and the optional `zdr` overrides the
user's `require_zdr` for these requests (true restricts routing to zero data
retention providers; unset follows the user). `api_key` names the env var holding the shared OpenRouter key.
Set `query_model: null` to propose the query with each chat's own provider, model and
ZDR flag instead (the only option for Ollama-only setups); `question_only` uses
neither. If the env var is unset or the query request fails, the error is logged, the
turn continues without associative memory and the indicator shows "skipped".
`context_messages` (at least 0) is how many recent messages the query model sees (as a quoted transcript, each
message cut to 600 characters, so the small model judges the conversation instead of continuing it),
`top_n` (at least 1, shipped 5) the application default for the maximum fragments injected per turn, and
`score_threshold` (0-1, shipped 0.45) the minimum similarity. On a small English test vault 0.35 was the best
cut (0.45 dropped correct hits), but on a real agent memory that is mostly about one subject everything
in-domain scores 0.44-0.60, so the tail below 0.45 was almost all noise; re-measure when the embeddings model
changes. The query model answers NONE for greetings, confirmations ("ok, go ahead"), mid-task follow-ups and
general knowledge, and a proposal that is not a short keyword query (prose, markdown, a command) is dropped. Each user can override the maximum in the web
Settings (`associative_max_matches` in their `preferences.json`, integer 1-20; empty or absent follows
`top_n`); a change applies from the next message. `score_threshold` is application-only and cannot be
set per user.

Of those fragments, `palace_slots` (shipped 2) are reserved for the agent's own mind palace: the best
mind-palace chunks with a similarity of at least `palace_threshold` (shipped 0.40) are taken first, and the
remaining places go to any chunk above `score_threshold`, in search order. Chats are numerous and tend to
outrank notes, so without the reservation the agent's curated notes rarely appeared. Unused reserved places go
to the normal fill, and nothing below its threshold is ever injected. `palace_exclude` lists mind-palace path
prefixes (for example an archive folder) that never take a reserved slot; they still compete as normal hits.
Each user can change the number of reserved slots in Settings (`associative_palace_slots`, at least 0, never more than
their maximum; 0 turns it off); the thresholds and exclusions are application-only. These defaults come from an
evaluation on about 200 real associative queries: with 5 fragments and hybrid search, the share of turns that got
at least one useful fragment rose from 79% to 93% with 2 reserved slots, while reserving slots for any document
(user folders included) added mostly noise.

**Selection rules.** On top of the thresholds, a hint is built in this order: the reserved palace places, then the
fill up to `top_n`; each chunk must also respect two limits. `max_per_address` (shipped 1; 0 = off) allows that
many chunks of one file or chat per hint (the first in search order wins), because several chunks of the same
file say the same thing. `source_rules` maps a source name (a folder's name, `conversations`, `mind_palace`...;
`*` and `?` wildcards, case-insensitive, first matching key wins) to `max_per_hint` (null = unlimited, 0 = never
inject that source) and `min_score` (replaces `score_threshold` for that source; reserved palace places keep
`palace_threshold`). Sources with no rule just use `score_threshold`. The shipped rules (conversations and
`obsidian*` folders: one chunk per hint, similarity at least 0.50) come from a study of 548 real turns: fragments
per turn fell from 3.8 to 1.8 and the share of injected fragments the agent used rose from 6.4% to 10.8%, keeping
about 78% of the useful ones. To get the exact previous behaviour set `max_per_address: 0` and `source_rules: {}`.
`usage_log` (shipped true) stores on each turn that got fragments `associative_usage`, a list of
`{address, read, cited}` (a tool call named the address or path; the reply text named it). It is only for
measuring: it never changes what is injected, is not sent to a model and is not shown in the chat.
Each fragment is shown with its address and heading path (or chat title and date) and
up to 400 characters of its text, cut at a sentence end when possible. Chunks of the
chat being answered are never suggested: that chat is already in the context.

## memory index

The search (associative memory and the `query_memory` tool) is hybrid: the chunks nearest to the query by
embedding and the best keyword matches (BM25 over a SQLite FTS5 table beside the vectors) are merged by
reciprocal rank fusion, so exact names, model numbers and rare words are found even when their embedding is not
close. The fused rank only orders the results; each hit's score stays its cosine similarity, which is what the
thresholds compare. An index built before hybrid search gets its keyword table filled from the stored chunks
on the next reconcile, without new embedding calls.

The search runs over the agent's vector index (`data/<user_id>/<agent_id>/.index`),
which covers the mind palace, the agent's skills (`agent:skills/**`), its conversations
and every user folder with `indexed: true` (see [user folders](#user-folders)).
`SOUL.md`, `MEMORY.md` and `USER.md` are not indexed: they are in every system prompt.
Hidden entries (names starting with `.`) are skipped. The search never updates the
index; it queries what is already indexed, which is kept current in the background:

- after each reply: the chat's new exchanges and the files the turn's tools wrote;
- when a chat opens and when a dream starts: a stat-only reconcile of the agent's own
  sources (unchanged files are never read; deleted files and chats are dropped);
- user folders: when a chat opens or the index worker is idle, once
  `folders_reconcile_minutes` have passed since the last scan, and on demand with
  **Reindex** in the agent's Folders tab.

The framework-wide settings live in the `index` block of the root `settings.yaml`:

```yaml
index:
  dir_name: .index          # index folder inside each agent's data folder
  collection: memory        # Chroma collection name
  file_types: [txt, md, jsonl]  # files the text search tools read; md and txt are indexed
  chunk_tokens: 400         # target chunk size, in estimated tokens (characters / 4)
  max_chunk_tokens: 600     # larger paragraphs and code blocks are split
  overlap_tokens: 60        # repeated at the start of the next chunk of the same section
  embed_batch: 64           # texts per embeddings request
  folders_reconcile_minutes: 10
```

Markdown is split by headings, then packed by paragraphs; fenced code blocks are kept
whole unless they exceed `max_chunk_tokens`. Each chunk starts with its context
(`<source>:<path> > <title> > <heading path>`). A conversation chunk is one exchange
(the user message and the reply), prefixed with the chat title and date. Skills are
one chunk per section, prefixed with the skill name and description.

The collection stores the embeddings model and the chunking scheme (a version plus
the three sizes above). When either differs from the current configuration (for
example after changing `models.embeddings` or a chunk size), the index is dropped and
rebuilt in the background on the next chat or dream start; searches return only what
the new index already holds until it is complete. The web UI shows the index status
and can force a rebuild (see [managing agents](agents.md#managing-agents)).

The web and Telegram processes may share a data folder. Chroma's persistent client is
not safe across processes, so every index access holds a short cross-process lock
(`.index/store.lock`) and reloads Chroma when another process wrote since; embedding
work holds a second lock (`.index/write.lock`) per file or chat. See the module notes
in `src/core/index.py`.

## user folders

`folders` lists folders on the machine running RECALL (an Obsidian vault, a project
notes folder) that one agent may use. each folder becomes a source named after it, so
`notes:Projects/plan.md` addresses a file inside the `notes` folder, with the usual path
guard; hidden entries (`.obsidian/`, `.git/`, `.trash/`) are left out of listings,
searches, reads and the index.

- names match `^[a-z0-9_-]{1,32}$`, are unique within the agent and cannot be a built-in
  source (`mind_palace`, `conversations`, `agent`, `dream`); invalid names are a `422`.
- the path must be an existing folder: saving an agent with a missing one is a `400`
  naming the folder. When an agent loads and a folder is missing (an unmounted drive, a
  moved vault), that folder is skipped with a warning in the log and the agent works
  without it; its indexed chunks are kept.
- `indexed: true` (default) adds the folder to the [memory index](#memory-index).
- in chats, `folders_read` gives `folder_list`, `folder_read` and `folder_search` over every
  folder, and `folders_edit` adds `folder_write`, `folder_append`, `folder_edit`,
  `folder_move` and `folder_delete`; with either group the generic memory tools can also
  read the folders, and with `folders_edit` they can write them. `read_only: true` refuses
  every write to that folder, whatever the groups. without a folder group the folders are
  still indexed but no tool can read them.
- dreams only read folders, and only with the `folders` dream tool group.

the former single `vault: <path>` key was removed; an agent file that still has it is
rejected with a message pointing to `folders`. move the path to
`folders: [{name: vault, path: <path>}]` and rename the `vault_read` / `vault_edit` tool
groups to `folders_read` / `folders_edit` and the `vault` dream tool group to `folders`.

## Disposable chats

A **disposable chat** is a normal chat that the agent does not learn from. Start one with the
clock button next to **New chat** in the web sidebar; it carries a clock badge in the chat
list and a banner above its messages saying when it will be deleted. Everything else (model,
reasoning effort, tools to read, attachments, editing a message) works as in any chat.

What a disposable chat changes:

- **Not learned from.** It is never listed or read by Dream, and it is not added to the memory
  index (so associative memory and `query_memory` never return its content). Converting a
  chat to disposable removes its already indexed chunks.
- **Persistent state is read-only.** The agent can still read and search its memory, SOUL,
  skills, notes and linked folders, but `memory`, `skill_manage`, `soul_edit`, and the
  write tools of the memory and folder groups (`write`, `append`, `edit`, `move`, `delete`,
  `folder_write`, `folder_append`, `folder_edit`, `folder_move`, `folder_delete`) are not
  offered to the model and are refused if called. Its system prompt says so and suggests
  converting the chat if the user wants something remembered. Web search and MCP tools are
  unchanged.
- **Deleted after inactivity.** A disposable chat is removed, with its sidecar files
  (title, model, effort, edit history), 30 days after its last activity (the modification
  time of its transcript). Change the period in **Settings > Days to keep disposable chats**
  (`disposable_retention_days`, at least 1; empty means 30). Expired chats are removed when chats
  are listed and once an hour by the scheduler; a chat with a running or queued reply is
  never removed.

Use **Make it a normal chat** in the banner to keep a disposable chat: it counts for Dream
and the index from then on (a Dream reviews all its turns, since none were reviewed before).
A normal chat has a **Make it disposable** button (clock icon) in the top bar for the opposite
conversion. Converting is refused while the chat has an active or queued reply. This is
independent of the model provider: the text of a disposable chat is still sent to the model
provider like any other chat. Telegram always creates normal chats.

The flag is the sidecar `<chat_id>.disposable.json` (`{"created_at": "..."}`).

## Editing an earlier message

Hover over (or, on touch screens, look at) one of your own messages in the web UI and
press the pencil to edit it. The bubble turns into a text box with *Save and resend*
(Ctrl/Cmd+Enter) and *Cancel* (Esc), and says how many messages after it will be removed.
Saving rewinds the same chat to that point: the message and everything after it (replies,
tool calls, later messages) leave the chat and the agent answers the new text from the
earlier history. There is no fork; the chat keeps its id.

- Attachments of the original message are kept and shown read-only; to change them, send a
  new message instead. Edit buttons are disabled while a reply is streaming.
- The removed turns are not deleted: they are appended to `<chat_id>.removed.json` next to
  the chat file (a list of `{removed_at, turns}`), which is also deleted with the chat.
- A generated chat title is dropped when you edit the first message (a title you chose
  stays), and the associative-memory context of the chat is rebuilt from the kept turns.
- Long-term memory is **not** rewound: memories the agent already wrote, Dream sessions and
  SOUL changes made from the removed turns stay as they are, and an index of the chat is
  refreshed with the next reconcile.
- Only your own stored messages can be edited; `/dream` command replies are not stored and
  have no edit button. Telegram has no edit control.

## Context compaction

A chat grows until it no longer fits the model's context window. Instead of dropping the oldest messages, RECALL
compacts them: a small model writes the agent's own notes on the older part of the chat (first person, merged with the
notes of the previous compaction) and those notes replace it in the context. The full chat stays on disk and in the
index, so details can still be found with associative memory or the agent's memory search.

- **When**: right after a reply is delivered, when the context has passed `compaction.trigger`; the next message waits
  for it. A turn that finds it due (for example after a long tool run) compacts first.
- **What the model sees**: the system prompt, untouched; a system message that starts with `[CONTEXT COMPACTED]` with
  the notes; then the recent tail (`compaction.keep_recent`), verbatim, always starting at a user message.
- **On demand**: `/compact` in the web chat or Telegram compacts the current chat now, whatever the trigger or the
  window. It summarises the older part and keeps the latest **20 %** of the conversation's tokens word for word;
  `/compact 10` (or `10%`) keeps the latest 10 % instead (1 to 90; anything else is refused, not taken as a focus), and
  `/compact <focus>` or `/compact 10 <focus>` tells the summary what to keep (for example `/compact keep the exact
  figures`). The share is of the conversation itself: the system prompt (SOUL, memories, skills index, notices) and the
  tool definitions are never summarised, never counted and never touched. The tail opens on one of your messages, so a
  message and the tool calls that answer it stay together; the share kept can therefore be a bit above or below the one
  asked, and the answer says the real figure (and when it is well above). RECALL answers the command itself (it is not
  stored and never reaches the model) with the tokens before and after. It is refused while the chat is replying; a
  message sent during a compaction waits for it. The automatic compaction keeps `keep_recent` of the window as before.
- **Settings** (per agent, `chat_config.compaction` in [agent.yaml](../reference/agent-yaml.md), web: Agents > Basic >
  Advanced): `enabled` (true), `mode` (`percent` of the model's window, or `tokens`), `trigger` (50), `keep_recent` (20)
  and `model` (`claude_subscription:haiku`, the user's own Claude login; null uses the chat's own model).
- **Per chat and trigger preference** (web): the context ring's panel has an *Automatic compaction* switch for the open
  chat only (stored with the chat, kept across reloads) and a *Compact now* button, which runs `/compact` and works with
  the switch off. With the switch off the chat is not compacted before or after a reply; when the context nears the
  window (90 %) the oldest messages are still cut as a last resort, and the panel warns about it. Settings > Chats has
  the automatic trigger in percent of the window (21-90, default 50). It applies live to agents that keep the default
  compaction (percent units, trigger 50, `keep_recent` 20); an agent with its own trigger, `tokens` units or
  `keep_recent` keeps them, and the panel names which one is in force. Agents with compaction disabled or without
  memory ignore both.
- **Stored**: a `compaction` turn in the chat's JSONL with the notes and the tokens before and after; a reloaded chat
  starts from the latest one. The web shows it as a divider with the tokens before and after and the share kept (marked
  when it came from `/compact`).
- **After a restart**: a reloaded chat gives the model back its tool calls and their results, not only the text. Each stored
  assistant turn keeps its actions (name, arguments, result) and a timeline of text and tools; the context is rebuilt from
  them in order, from the latest compaction on, so a long task cut in two by a deploy keeps its thread. The reload is
  lossless: the result of an action is stored exactly as the model received it (the only cap is
  `agent.max_tool_result_chars`), and the turn also keeps the provider's call ids, the argument text the model sent,
  the text of each round, and the calls a stop left unrun (`rounds`). A chat rebuilt after 30 idle minutes, an eviction,
  a restart or weeks later therefore sends the model the same context, byte for byte, as the live agent did, which
  keeps the provider's prompt cache valid. Turns written by older versions (results cut to 500 characters, marked
  `[stored result, cut for length]`, generated call ids) still load as before. A turn whose stored data does not add up
  falls back to its text alone. The web shows the whole result in a scrollable block of the step.
- **If the summary model fails**: it is retried once on the next turn; meanwhile, when the context reaches 90 % of the
  window, the oldest messages are cut and the model sees a `[CUTOFF CONVERSATION]` marker, so the chat keeps working.
