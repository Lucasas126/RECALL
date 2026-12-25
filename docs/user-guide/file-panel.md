# File panel

The file panel lets you browse and read the files an agent can reach, without asking the agent to paste them: its sources
(mind palace, uploads, your folders) and, when it has the terminal group, its terminal backends.

- Pick a root, open folders, and view Markdown, text, code, images, PDFs (page by page), CSV and HTML (shown sandboxed). Other files can be downloaded.
- One click on a file previews it in a replaceable tab (its name in italics); the next preview takes its place. Double-click the file or the tab, or press **Keep tab** in the document header, to keep it. File cards, files an agent sends and uploads always open as kept tabs.
- **Git projects** (terminal backends only): on a backend folder the explorer shows a quiet "Git projects" strip. Its actions menu saves the folder you are in as a project (or removes it) and shows the branches of the project root. Saved projects are yours, per agent; the list is read locally and never contacts a machine. Opening one runs a fresh read-only check (it asks for the usual approval when the backend needs it) and then lists the folder. The branch selector shows the current branch and the linked worktrees; picking a worktree opens that folder, checked again, and never switches branches. A branch with no worktree you can reach is listed as information only: its files cannot be browsed yet. Removing a saved project works offline.
- **Files / Changes** (a Git project you opened with "Show branches of this folder" or a saved project): the strip offers **Files** (normal browsing) and **Changes**. Changes reads the local working tree status when you open it or press Refresh (never on a timer): conflicts, staged, not staged and untracked paths, as a grouped list or as a tree of the changed paths only (toggle at the top right). The staged and not-staged marks sit in two fixed columns at the right. A "partial list" notice means protected paths were left out; submodules are not included and local changes show no line counts. Moving to another folder returns to Files.
- On a terminal backend, reading a Git project includes its history, not only the files in the folder: the branch comparison, the commit list and a commit's changes name the paths, modes and line counts of committed changes (including files that are gone from the folder or exist on other branches), never file content. The usual backend approval covers it, and protected paths are left out.
- It is read-only: nothing can be edited, deleted or run from the panel.
- Hidden entries (names starting with `.`) and secrets (keys, `.env` files, the secrets file) are never listed or served.
- Backends listed in `file_panel.open_backends` (default `local` and `dev`) open at once. Any other backend asks you to allow it first; the permission lasts 8 hours or until you log out.
- Files over 25 MiB are not served; folders with more than 2000 entries are cut. Both limits are in [settings.yaml](../reference/settings-yaml.md#file_panel).
- Every read on a backend is written to the agent's terminal audit trail.

Developers: [file panel API](../architecture/file-panel-api.md).
