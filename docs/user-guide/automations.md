# Automations

> **Status: implemented** (service, agent tools and the web tab).

An automation is something an agent does later, without you in the chat: "every morning at 8, summarise my notes and message me",
"on Friday at 9, remind me to call the bank", "when the build process ends, tell me how it went".

## What it is

A durable record per automation, stored in `data/<user>/.automations/<id>.json`:

- **who**: the owner (a RECALL user) and the agent that runs it. An agent never schedules another user's agent.
- **what**: the `instruction` the agent receives when it fires (up to 4000 characters).
- **when**: the `trigger`.
- the state: enabled or paused, `active`, `done` (a finished one-off) or `failed`, the next run, the last run, how many runs, and the last 20 outcomes.

At most 50 automations per user. Finished and failed records are removed after 30 days.

## Triggers

All times are in **Europe/Madrid** unless the trigger names another zone, and cron follows daylight saving time.

| kind | fields | meaning |
| --- | --- | --- |
| `at` | `at` (`2026-11-20T09:00`) | once, then the automation is `done`; must be in the future |
| `every` | `minutes` (5 or more) | repeatedly, counted from the last run |
| `cron` | `cron` (five fields, `30 8 * * mon-fri`) | on a cron schedule; not more often than every 5 minutes |
| `process_end` | `process` (`p1a2b3c4d`) | once, when that background process of the owner ends (a process you stopped does not count) |

Calendar and conversation events are not triggers.

## How it runs

When an automation is due, the service starts an **unattended task** for its agent (`TaskManager.launch_unattended`, the same
entry point as `python -m src.admin task run`). That means:

- The agent runs with **its own SOUL**, its web group and its terminal. The result stays in the task record too.
- **It can write its own memory** (setting *Can write its own memory*, on by default, per automation; older automations count as on).
  Then the run keeps `memory_edit` and the `memory` tool and mind-palace writes, only if the agent has those groups and never above its
  level. SOUL (`soul_edit`) and skills (`skill_manage`) stay out, and so do folders, delegation, automations and charts. Turn it off
  and the run is disposable: it reads, but nothing is written or learned from it.
- **Security**: an unattended agent that reads the web and can write memory is a prompt-injection risk (a page could try to plant
  something in its memory). That is why only the memory tools are kept, and why the whole run (reasoning, tool calls and results) stays
  visible in its chat. Turn the setting off for automations that read untrusted pages and need no memory.
- **Every run gets its own report chat**, titled `<automation name> - <date time>`: an ordinary chat of the agent, hidden from the
  chat list (turn on *show hidden chats* to see it, with an *Automation* badge). With *Can write its own memory* on, it is the very
  chat the run executed in: the instruction first (collapsed), then every step (reasoning, tool calls, results) and the final message,
  and the agent learns from it like from any chat. With it off it holds the instruction and the result only, written when the run ends
  without an extra model call. Either way a failure, stop or timeout is reported too, even for a trivial run or a start that was given
  up. Open it and answer: from then on it is a normal chat with all of the agent's tools. It never shows an unread dot, adds to the
  unread count or raises a notification (a hidden chat is quiet). Telegram is unchanged: only the agent's own `notify_telegram`
  or `send_file` sends anything.
- **Nobody can approve**: what would ask for approval is denied; only what an [approval rule](terminal.md#approval-rules) allows runs, and protected paths are refused.
- **Approval mode**: an automation has no chat, so it runs in the user's default [approval mode](terminal.md#approval-modes) read when it fires (`smart` lets the reviewer approve what fits and denies the rest; `unrestricted` only if that default is `unrestricted`, otherwise never). With `normal` (the factory default) an automation does only what your approval rules allow: if one needs a command, add a narrow allow rule for it; this is your responsibility, nothing widens it on its own.
- The task limits, token budget and the provider's rate-limit cooldown apply.
- **An automation's task may also message you.** Besides the groups above it keeps `notify` (`notify_telegram`) and `files_send`
  (`send_file`), but only if the agent itself holds those groups and its level allows them. No other task gets them: a worker started from a
  chat, or a plain scheduled task, still cannot write to your phone. The 30 messages an hour per agent apply.
- The agent's level is the ceiling: an automation never does more than its agent could.

## Guards

- At least **5 minutes** between runs of one automation, at most **6 runs an hour** and **48 a day** (a skipped run says why in its history).
- **After downtime** a missed run is made up **once**: an hourly automation that missed five hours runs one time when the server returns, not five.
- A run that cannot start (the provider's plan limit, task limits) is retried on the next check, up to 5 times, then skipped; the schedule goes on.
- If the agent was deleted, the automation is marked `failed` and disabled.
- Pausing and resuming never replays what was missed meanwhile.

The scheduler is a thread that checks every 30 seconds, started with the dream scheduler; its state is on disk, so it survives restarts.
The service is `AutomationService` (`src/service/automations.py`), reachable as `ChatService.automations`.

## Asking an agent

Give the agent the `automations` tool group (level `assistant`) and say it in plain words: "remind me on Friday at 9 to call the bank",
"every weekday at 8:30 tell me the three most important things in my notes", "when the build finishes, tell me how it went". The agent
calls `automation_create`; it writes the instruction for its future self, because it will not have this chat when it fires. The tools are
`automation_create`, `automation_list`, `automation_edit`, `automation_pause`, `automation_resume` and `automation_delete`
([tools reference](../reference/tools.md#automations)).

- An agent only sees and changes **its own** automations, for the user it works for. The owner and the agent are never parameters.
- The tools are refused inside an automation's own run, so a scheduled run cannot create more schedules.
- Pausing keeps the record; deleting removes it.

## The web tab

The **Automations** dialog (the list button in the side panel) lists every automation of your agents, newest first:
a badge (*active*, *paused*, *done*, *failed*), the agent, when it fires, the next and last run, how many runs, and a collapsible **History** with the
last 20 outcomes (started, skipped and why, could not start). Each row has **Pause** or **Resume**, **Edit** and **Delete**. **New automation** opens a form:
the agent, an optional title, the instruction, and *when* (every N minutes, a cron schedule, once at a date and time, or when a background process ends).
Times are Europe/Madrid. The list refreshes every 10 seconds while the tab is open. Editing keeps the agent; to move one to another agent, create a new one.

The same operations are an API, all scoped to the signed-in user (another user's id answers `404`):
`GET /api/automations`, `POST /api/automations`, `PATCH /api/automations/<id>`, `POST /api/automations/<id>/pause`, `.../resume`, `DELETE /api/automations/<id>`
([API](../reference/api.md#automations)).

## Not built yet

- Choosing an existing chat for the result (each run always gets its own new hidden chat).
