# File panel API

Read-only routes behind the file panel (viewer/explorer). Code: `src/web/files_api.py` (routes), `src/service/files.py` (logic),
`src/utils/file_kinds.py` (kinds). All routes need the web session like the other `/api` routes and take `agent=ID` (query).
Errors are JSON `{"error": "..."}` with 400, 403, 404, 413 (or 504 when a backend times out).

## Roots

A root is the name of a readable source of the agent (`mind_palace`, `uploads`, a folder name...) or `backend:NAME` for a terminal
backend of the agent (only when it has the terminal group). Sources go through `Source.resolve/list/read_bytes` (traversal, links
leaving the source and hidden entries, names starting with `.`, are refused). Backends are read-only (`ls`, `stat`, `base64` through
the backend), refuse protected paths (keys, `.env`, secrets) and every access is written to the agent's terminal audit trail
(`file_panel_list`, `file_panel_stat`, `file_panel_read`).

Backends in `file_panel.open_backends` (default `local`, `dev`) are open; any other answers
`403 {"error":"approval_required","backend":"NAME"}` until `POST /api/files/grant`. Grants live in memory per web session
(per user, agent and backend), last 8 hours and are dropped on logout.

## Endpoints

- `GET /api/files/roots?agent=` -> `{"roots":[{"id","label","kind":"source"|"backend","open":bool,"granted":bool}]}`. Sources are
  `open` and `granted`. Backend ids are `backend:NAME`.
- `GET /api/files/list?agent=&root=&path=` -> `{"root","path","entries":[{"name","type":"dir"|"file","size","mtime"}],"truncated":bool}`.
  `path` is relative (`""` is the root); directories first, then by name (case-insensitive); `mtime` is Unix seconds; a folder
  with more than `file_panel.max_entries` entries is cut and `truncated` is true.
- `GET /api/files/info?agent=&root=&path=` -> `{"name","size","mime","kind","pages":N|null}`; `kind` is `markdown`, `text`, `code`,
  `image`, `pdf`, `csv`, `html` or `binary`; `pages` only for a PDF.
- `GET /api/files/content?agent=&root=&path=[&download=1]` -> the raw bytes with the right `Content-Type`, `X-Content-Type-Options: nosniff`,
  `Content-Security-Policy: sandbox` for html and svg, `Content-Disposition: inline` (`attachment` with `download=1`). 413 above
  `file_panel.max_file_mib` (default 25).
- `GET /api/files/git/project?agent=&root=backend:NAME&path=` -> read-only Git discovery of the project folder `path` (relative to
  the backend's working folder, `""` is that folder) on a granted terminal backend; sources are refused (400). Answer:
  `{"root","path","head":{"state":"branch"|"detached"|"unborn","branch":str|null,"commit":sha|null},"branches":[{"name","commit","current","worktree":path|null}],"worktrees":[{"path","head","branch","state":"branch"|"detached"|"unborn"|"bare","current","locked","prunable"}],"hidden_worktrees":N,"truncated":bool}`.
  Code: `src/service/git_projects.py` (checks) and `git_project_scripts.py` (fixed scripts). Same backend grant, protected paths
  and audit trail as the other backend routes (`file_panel_git_root`, `_git_common`, `_git_read`); nothing is written or persisted.
  Order: (1) the canonical project root and its Git directory (a `.git` folder, or a one-line `gitdir:` file) are resolved without
  starting Git; (2) the common directory of a linked worktree is resolved and its back link verified; every one of these must be
  inside the working folder and not protected; (3) only then Git runs, pinned to those directories, with user and system config
  ignored, hooks, fsmonitor, pager, prompts and lazy fetch off, for the HEAD and `refs/heads`. Worktrees come from the common
  directory's own records (bounded by `file_panel.max_entries` while scanning); the candidates are validated in Python first (absolute, normalized, inside the working folder, not protected) and only those are opened for the back-link check (`file_panel_git_verify`); one outside the working folder, missing or protected
  is only counted in `hidden_worktrees`; a listed worktree must also point back (its `.git` file names its record), or it is hidden. The folder must be the project root. Anything ambiguous is refused with
  `unsupported_layout` (symlinked `.git`, `worktrees` folder, config or HEAD, malformed or unterminated one-line files, object alternates, an `[include]` section in the repository or worktree config, control characters or tabs in paths, forged or partial
  worktree records, cut output). Branches and worktrees are capped (`truncated`). Error `code`: `not_git_repository`,
  `not_project_root`, `unsupported_layout` (400), `git_unavailable`, `not_found` (404), `outside_authorized_folder`, `protected_path` (403).
  Commits, diffs, remote branches and checkout are out of scope.
- `GET /api/files/git/status?agent=&root=backend:NAME&path=` -> read-only working tree status of the project folder (same grant, protected paths, project-root rules, scope checks and audit as `git/project`; tool `file_panel_git_status`). One fixed script (`STATUS` in `git_project_scripts.py`) re-checks the local config files, then runs `git status --porcelain=v2 -z` once with no optional locks (the index is never rewritten), hooks, fsmonitor, filters, pager, prompts or lazy fetch. Output is bounded (raw 192 KiB and 5000 entries, shipped as one base64 line in a fixed envelope that `src/service/git_status.py` decodes strictly). Answer: `{"root","path","head":{"state","branch","commit"},"upstream","ahead","behind","entries":[{"path","kind":"changed"|"renamed"|"copied"|"untracked"|"conflict","staged","unstaged","orig_path","is_dir","conflict"}],"partial":bool,"exclusions":["submodules"]}`; paths are relative to the project root, exact UTF-8. One entry per path (staged and unstaged together); an untracked directory is one entry. An entry whose path or rename/copy origin is protected is left out and `partial` is true (no count, no hint). Submodules are never traversed and are always declared in `exclusions`: an empty `entries` with `partial` false means only "no changes outside the declared exclusions", never "clean". No file content. Errors (`code`): `status_too_large` (413, raw output or entry count over the limit), `partial_clone_unsupported` (400), `status_unreadable` (502, malformed or truncated data), plus those of `git/project`.
- `GET /api/files/git/compare?agent=&root=backend:NAME&path=&ref=` -> committed changes of HEAD since its unique merge base with the local branch `ref` (default `main`), read-only. Never the working tree, index or untracked files (`git/status` covers those). Same login, session grant (or open backend), project-root rules, scope checks, protected paths and audit as `git/status` (tool `file_panel_git_compare`). **Scope:** reading Git history is part of the File Explorer's read access to the backend: the answer can name paths, modes and line counts of files that no longer exist in the live folder, or that only exist on other branches. There is no separate grant, flag or approval; the existing backend approval covers it. The merge base and every id are computed by Git in the repository, never taken from the client; `ref` is validated before any backend is contacted (strict UTF-8, no control characters or leading dash or slash, at most 255 bytes: `invalid_reference`) and used by the fixed script only as the quoted `refs/heads/<ref>`, never as a revision expression. Answer: `{"root","path","reference":{"name","commit"},"head":{"commit","detached"},"merge_base","files":[{"path","status":"added"|"deleted"|"modified"|"typechange"|"renamed"|"copied","old_path","old_mode","new_mode","additions","deletions","binary","submodule","mode_only"}],"totals":{"files","additions","deletions","binary"},"partial":bool,"exclusions":["submodule_contents","working_tree"]}`. `additions`/`deletions` are null for binary files and submodules; a submodule appears as one entry (mode `160000`, `submodule` true) and its contents are never read. A file whose path or rename/copy origin is protected is dropped before the totals and `partial` is true (no count, no hint). Git may read blobs to count lines, but no file content is returned. Bounded: raw 192 KiB and 5000 files. Errors (`code`): `invalid_reference` (400), `reference_not_found` (404), `unborn_head`, `no_common_history`, `ambiguous_merge_base` (409), `shallow_unsupported`, `partial_clone_unsupported` (400), `compare_too_large` (413), `compare_unreadable` (502, malformed data), plus those of `git/project`. Code: `src/service/git_compare.py` (strict decoder and parser), `COMPARE_DIFF` in `git_project_scripts.py`.
- `GET /api/files/git/history?agent=&root=backend:NAME&path=&count=&skip=&tip=` -> one page of the commits reachable from HEAD (`--topo-order`), read-only. Same login, session grant (or open backend), project-root rules, scope checks and audit (tool `file_panel_git_history`) as `git/compare`; reading history is covered by the File Explorer's existing read access, no new grant. `count` is 1-200 (default 50), `skip` 0-9999999. The first page has no `tip`; it answers with `tip` (HEAD at that moment). Send that `tip` back with `skip` (the previous `next_skip`) for the next pages, so commits made meanwhile do not shift them; a `skip` without `tip` is refused. `tip` must be a full lowercase object id of the repository's width, never a name or expression, and a commit HEAD still reaches (checked in the repository). Answer: `{"root","path","head":{"commit","detached"},"tip","skip","count","commits":[{"commit","parents","author","time","subject"}],"more":bool,"next_skip":int|null}`: full ids, author display name (no email), author time in seconds, subject line only; no body, patch, note, signature or mailmap. The decoder checks that the answer echoes the requested `skip` and `tip`. Bounded: 192 KiB raw. Errors (`code`): `invalid_count`, `invalid_skip`, `invalid_tip` (400, before any backend), `stale_history` (409, the `tip` is no longer part of HEAD: start again without it), `unborn_head` (409), `shallow_unsupported`, `partial_clone_unsupported` (400), `history_too_large` (413), `history_too_deep` (413, `skip` limit), `history_unreadable` (502), plus those of `git/project`. Code: `src/service/git_history.py`, `HISTORY` in `git_project_scripts.py`.
- `GET /api/files/git/commit?agent=&root=backend:NAME&path=&commit=&parent=` -> one commit reachable from HEAD and its changed files against one of its parents, read-only, same access and audit (tool `file_panel_git_commit`). `commit` is a full object id of the repository's width (never a name or expression) that HEAD reaches. `parent` is the 1-based index into the commit's own parent list, default 1 (the first parent); an id is never accepted, and the parent list is read from the commit itself. A root commit is compared with the empty tree and takes no `parent`. Answer: `{"root","path","head","commit":{"commit","parents","author","time","subject"},"parent":int|null,"base","files":[...as git/compare],"totals","partial","exclusions":["submodule_contents","patches"]}`; `base` is the selected parent or the empty tree. Protected paths (either rename side) are dropped before the totals and `partial` is true. No patch, body, email or file content; a submodule is one metadata entry. The decoder verifies the commit, parent index, parent list and base against the request. Bounded: 192 KiB raw and 5000 files. Errors (`code`): `invalid_commit`, `invalid_parent` (400, also an index beyond the parent list or any `parent` on a root commit), `commit_not_found` (404, not a commit or not reachable from HEAD), `compare_too_large` (413, files), `commit_too_large` (413, bytes), `commit_unreadable` (502), `unborn_head` (409), `shallow_unsupported`, `partial_clone_unsupported` (400), plus those of `git/project`. Code: `src/service/git_commit.py`, `COMMIT_DIFF` in `git_project_scripts.py`.
- History section: `githistory.js` / `githistoryview.js` (paged commits; each row is a button) and the commit detail `gitcommit.js` / `gitcommitview.js`, which calls `GET /api/files/git/commit` only on an explicit action (open a row, choose a parent of a merge, retry) with a full object id taken from a loaded row, the first parent by default and no `parent` for a root commit. The answer must echo the commit and parent asked for; answers of another agent, project, commit or parent, or after going back, are dropped. The file rows and list/tree controls are the Changes ones (`gitchangesview.js`). Back or Esc closes the detail and the history state (pages, tip) is untouched, so nothing is refetched.
- Saved Git project shortcuts (per user and agent; the explorer's "Git projects" strip, `src/web/static/gitprojects.js`, uses them). Stored in the user's `git-project-pins.json` (atomic writes under a lock, at most 50 per user) as `agent`, `backend` name and normalized folder only: never a grant, ref, commit, file content or cached Git state. Identity is agent + backend + folder.
- Changes section of an opened Git project: `gitchanges.js` (state, stale-answer guards, pure list/tree view model), `gitchangesview.js` (drawing with text nodes only), a thin `gitStatus` method in the files client and the section switch in `filepanel.js`. It calls `GET /api/files/git/status` only on an explicit action (open the section, Refresh). The Branch mode of the same section calls `GET /api/files/git/compare` (reference from the opened project data, default `main`) only on an explicit action (choose Branch, choose a reference, Refresh while Branch is shown); answers of another agent, project, reference or an older request are dropped.
  - `GET /api/files/git/pins?agent=` -> `{"pins":[{"root":"backend:NAME","path","granted":bool}],"hidden":N}` in saved order. It reads local storage and the current grants only: no backend is contacted and nothing is audited. A shortcut whose backend the agent no longer has (or no longer has the terminal group for) is not named, only counted in `hidden`. `granted` is the live state for this web session; open a shortcut with the discovery route above, which rechecks the grant.
  - `POST /api/files/git/pins?agent=` with `{"root":"backend:NAME","path":""}` -> `{"root","path","created":bool}`. It runs the same Git discovery as `git/project` (same grant, protected paths, audit and errors, nothing is granted for you) and saves only when it succeeds; a repeated add returns `created:false`. 409 `git_pins_full` at the limit. The body is strict (unknown fields or wrong types: 422). Malformed input (backend name outside `^[a-z][a-z0-9_-]{0,31}$`, absolute, `..` or over-long folder, control or line-separator characters) is 400 on add and remove, before any backend is contacted; the folder is normalized (`./p/` is `p`). Shortcuts are keyed by the logged-in person and the agent id, not by the agent's owner, so a shared agent keeps one list per member.
  - `DELETE /api/files/git/pins?agent=&root=&path=` -> `{"root","path","removed":bool}`. Needs no grant and no backend (works offline); removing an unknown shortcut is `removed:false`. Only the caller's own list is touched.
  - Sources are refused (400); an agent the caller cannot reach is 404. Storage failures are 500 and an unreadable file is never overwritten.
- `GET /api/files/pdf-page?agent=&root=&path=&page=N&width=PX` -> `image/png` of the 1-based page (`width` clamped to 200..2000, default 800);
  404 for a page out of range, 400 when the file is not a PDF.
- `POST /api/files/grant?agent=` with `{"backend":"NAME"}` -> `{"ok":true}`; 404 when the agent has no such backend.

## Errors

| Status | When |
| --- | --- |
| 400 | invalid path (`..`, absolute, control characters), a directory where a file is needed, not a PDF |
| 403 | `approval_required` (with `backend`), hidden entry, protected path, path outside the source |
| 404 | unknown root, missing file or page, unknown agent (and another user's agent) |
| 413 | file larger than `file_panel.max_file_mib` |

Settings: [`file_panel`](../reference/settings-yaml.md#file_panel).


## file_card event

The `show_file` tool (group `viewer`, level `assistant`) opens a file the agent can already read in the file panel. No bytes
travel: the tool validates the file with the rules of `send_file` (`check_file` in `src/agent/toolsets/fileaccess.py`) and queues
this entry on the agent's outbox:

```json
{"type": "file_card", "root": "notes", "path": "sub/recipe.md", "name": "recipe.md",
 "kind": "markdown", "agent": "example_agent", "title": "optional"}
```

- `root`: the source name, or `backend:<name>` for a file on a terminal machine (`path` is then the backend path as given).
- `path`: the part of the address after the first colon; `name`: the file name; `kind`: `file_kind(name)[0]` (`markdown`, `text`,
  `code`, `image`, `pdf`, `csv`, `html` or `binary`); `agent`: the agent id; `title` only when given.
- Transport: the agent loop moves the outbox into the tool event, `("tool", {..., "id": ..., "files": [card]})`, so the web sees
  it in `files` of the action, next to any `send_file` attachments (those have no `type`). The same list is stored with the
  assistant turn as `media` and replayed on reload, so the card survives reopening the chat. Consumers must ignore entries
  they do not know: the Telegram bot skips cards, and code reading `media` uses `.get("modality")`.
- Not built in a disposable chat or an automation's task.
