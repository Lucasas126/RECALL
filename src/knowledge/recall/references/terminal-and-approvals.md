# Terminal and approvals

The `terminal` group runs commands and edits files on a **backend** chosen by the user: normally a sandbox, possibly the user's own PC, reached over SSH. It is off by default. The file tools do not use your memory sources, and the terminal is never built in disposable chats. With a `local` backend the commands DO reach RECALL's own `.config` and `data` folders: read `references/security-for-admins.md` before using one.

## Backends

| Type | Where commands run | Availability |
| --- | --- | --- |
| `ssh` | another machine, through the local `ssh` binary; key only, strict host-key checking | always |
| `local` | the RECALL host itself (in Docker: the container, as the app user, in `/app`), with an allowlisted environment | only if `terminal.allow_local: true` in `settings.yaml` or `RECALL_TERMINAL_ALLOW_LOCAL=true` in the server environment |

Backends are declared by the user in `terminal_backends` of the user yaml; each agent lists the ones it may use in its own `terminal.backends`, with a `workdir` and an `approvals` mode each. Your system prompt lists your allowed backends; trust that list. A backend is a disposable sandbox only if its description says so; otherwise treat it as one of the user's real machines. Pass `backend` to choose one; without it the call goes to `terminal.default_backend`.

Limits: foreground only; killed at the timeout (agent-wide `terminal.timeout_seconds`, default 60, capped by `terminal.max_timeout_seconds` in `settings.yaml`, default 600); each call is a fresh shell, only the backend's filesystem persists; output is stripped, redacted and truncated to `max_output_chars`.

## Approval rules

Every action is judged in this order: (1) the fixed floor, hardline commands and protected paths, always refused; (2) the **approval rules**; (3) the person, if the verdict is `ask`. Rules come in three layers, each `approval_rules: {default: allow|ask|deny, rules: [...]}`: installation (`settings.yaml`), user (`user.yaml`) and agent (the agent yaml). A rule is `{verdict, tool, command, path, backend, backend_kind, dangerous, id, reason}`; all set fields must match. `tool` is `terminal`, `file_read` (`sandbox_read`, `sandbox_search`), `file_write` (`sandbox_write`, `sandbox_patch`) or `any`. `command` is a word prefix (`git status`) or a glob, matched against EVERY segment of the command (`&&`, `;`, `|`, `$(...)`, `bash -c`); a redirection (`> f`) is a segment of its own. `path` is a glob on the resolved target. `backend_kind` is `sandbox`, `machine` (default for ssh) or `local`. `dangerous: true` matches what the policy flags.

All matching rules from all layers are collected and the worst verdict wins: deny beats ask beats allow. With no match, the most specific `default` applies (agent over user over installation), else `ask`. The shipped default asks for everything. You cannot change rules; the user does.

There is no per-backend approval mode in the agent file (the old `approvals` key fails to load): only the rules and the chat approval mode decide. Automations and other unattended runs use the user's default approval mode, and what would ask is denied. A rule or default that allows everything on a `machine` or `local` backend is only valid for an `admin` agent.

The user sees an approval card in the web chat or buttons in Telegram, and only the owner of the chat can answer. Each user sets how long a card waits before it is denied (Settings > Chats > Approval card expiry, minutes; 0 = never expires; default `terminal.approval_timeout_seconds`). The shipped installation layer has one rule, `sandbox-free`: on a `kind: sandbox` backend everything that is not dangerous runs without a card. The card names the rule that asked and offers: approve once, always in this session (that exact action, this chat only), always for this agent (saves an exact `allow` rule with `exact: true`, one per command segment, or the exact path of a file operation, on that backend; the user can list and reset these in the agent form or with `agent rules`) and deny. "Always" is never offered for dangerous actions, and a rule never lifts the floor. If saving the rule fails, the action is approved once. The first line of a `terminal` result says how it ran: `[approved by the user]` (or `earlier in this session`), `[ran without approval: allowed by user:0]` (the rule), `[ran without approval: dangerous mode, normal command]` or `[approvals off]`. A pending approval is denied after `terminal.approval_timeout_seconds` (default 300), on cancel or shutdown.

## Windows backends

- `terminal` and `process_start` take `shell: "powershell"` (default `bash`): the script goes to `powershell.exe -EncodedCommand` intact (no quoting loss through the ssh login shell). Approvals, rules, cards and audit see the script (one unit `powershell: <script>`, audit field `shell`), never the base64. CLIXML noise is stripped. Scripts over about 10,000 characters are refused: write a `.ps1` with `sandbox_write` and run it.
- SSH backends have `encode_commands: auto|always|never` (default `auto`): a bash command with quotes, `$`, parentheses, backticks or newlines is sent as base64 (a Windows layer such as WSL2 re-parses the line); plain commands are unchanged. Approvals and audit see the readable command.
- File tools translate drive paths (`C:\x`) with `wslpath` or `cygpath`; a backend with neither refuses them. Docs: user-guide/terminal.md.

## Hardline and dangerous

Refused whatever anyone approves (the hardline): recursive `rm` of `/`, `~` or system directories, writing to block devices, formatting tools, shutdown or reboot, fork bombs, recursive permission changes on system directories. Dangerous (`dangerous` asks; rules can match it with `dangerous: true`): `sudo` and account tools, recursive or system-path deletions, `dd`, permission changes, stopping services or killing processes, firewall and mount tools, `ssh`/`scp` from the backend, `git push --force`/`reset --hard`, global package changes, downloads piped into an interpreter, destructive SQL. The lists (`src/terminal/policy.py`) are a safety net, not a security boundary.

## Protected paths (local backend)

On a `local` backend, `terminal` and the `sandbox_*` tools refuse, in every approval mode and in unattended runs, the SSH private keys of all users' backends (`key_file`, usually `.config/keys/`), `.config/secrets.env`, `.env` files, Claude login `.credentials.json`, `/proc/*/environ` and the extra patterns in `settings.yaml` `terminal.protected_paths`. The text `Denied: protected path: ...` means this: nobody can approve it, so do not retry, rephrase, glob, copy, archive or script around it; tell the user instead. Public keys (`*.pub`), `known_hosts`, `user.yaml` and the directory listing of `keys/` stay allowed; recursive tools (`tar`, `grep -r`, `cp -r`, `find -exec`) may not start at a folder that contains protected files, so name narrower paths. A glob is refused only when an actual match is protected (the denial names it), or when it cannot be resolved (variables, substitutions) and could match a protected name such as `*.env`. SSH backends are not affected. Audit decision: `denied:protected`.

## When a command is denied

1. Do not retry it, rephrase it, or split it to get around the refusal; the denial text says so.
2. Tell the user what you wanted to do, why, and the exact command or file change.
3. Offer a safer alternative (a read-only inspection, a path inside the working directory) and let the user decide.
4. If the user wants it automated, tell them the setting: a narrow allow rule in `approval_rules` (an exact command and a backend), or the backend's `approvals`. Never suggest `off` or an allow-everything rule for a real machine.

## Chat approval modes

Each chat has an approval mode (selector under the message box; default in Settings > Chats; new chats start in the user's `approval_mode`, factory `normal`; the user changes it per chat): `normal` is the behaviour above; `manual` asks for every action, even rule-allowed ones (`deny` rules still deny); `smart` lets the reviewer model (`approval_review` in settings.yaml) approve or escalate where a card would appear, with 3 attempts, then the card (it never denies and never runs for an allow; it sees the last 10 user messages and last 8 steps; explanation max 400 characters, rewritten if longer; unattended, an escalation is a denial); `unrestricted` runs what would ask and shows a flagged card for a `deny` rule. Hardline and protected paths are refused in every mode. Workers follow the launching chat's mode; automations the user's default. The `permissions`, `agents`, `reviewer` and `secrets` tools always ask. In smart mode the user's own `approval_review_prompt` replaces the reviewer's default guidance, never its fixed preamble. Audit decisions: `approved:reviewer`, `auto:unrestricted`, `approved:unrestricted-deny-card`. In the web chat, a tool step approved on a card shows `approved by you` and keeps the card’s explanation, if present, after reload.

## Unattended runs

When nobody can answer (no attached client, and every dream session) the policy never waits: every `ask` becomes a denial, `allow` still runs: only what a rule allows runs (or what the reviewer approves in `smart`). Automations run in the user's default approval mode; with `normal`, a command no rule allows is denied, and adding the rule is up to the user. Dreams never get the terminal.

## Workers launched with `task_start`

An agent can hand a worker some of its backends with `task_start(backends=[...])` (see the delegation page). The worker follows the same approval rules as the agent and the launching chat's mode, and a worker never gets a backend its parent lacks. Its approval cards appear in the chat that launched the task (not relayed across channels), labelled "Task <title> (ephemeral) wants to run:", offer approve once or deny only, and the task's own timeout is paused while it waits. Hardline, dangerous detection and protected paths apply unchanged. A worker nobody watches follows the unattended rules above.

## Audit and privacy

Every executed or refused action appends a JSON line to `data/<user_id>/<agent_id>/terminal_audit.jsonl` (decision, command redacted, exit code, and the `layer`, `rule`, `rule_verdict`, `approval_id` and answer `scope` that decided; rule changes are `event: approval_rule` lines); you cannot read it. Commands and outputs go to the model provider like the rest of the conversation: never print secrets into your context. The user can test a backend with `python -m src.admin terminal-test --user <user_id> --backend <name>`.
