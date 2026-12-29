Written by the RECALL 0.14.0 writers (`create_user`, `AgentStore.create`, `UserPreferencesStore.update`,
`TaskStore.save`) on an empty temporary tree; only `password_hash` was removed from `user.yaml`.
Seeded by hand, not written by a 0.14.0 code path: the task record's fields (a minimal record, the wake state is the
one `TaskManager.launch` writes). 0.14.0 writes none of the legacy keys the migrations remove, so this tree must
migrate as a no-op.
