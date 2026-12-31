Written by the RECALL 0.14.0 writers (`create_user`, `AgentStore.create`, `UserPreferencesStore.update`,
`TaskStore.save`) on an empty temporary tree; only `password_hash` was removed from `user.yaml`.
Seeded by hand, not written by a 0.14.0 code path: the task record, with every field `TaskManager.launch` and the end of a
run write, and a pending wake (the parent chat `chat-example` is created by the startup test). 0.14.0 writes none of the legacy keys the migrations remove, so this tree must
migrate as a no-op.
