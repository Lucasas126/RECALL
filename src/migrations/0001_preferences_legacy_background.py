"""preferences.json: drop the old single background and rename the `gold` accent to `orange`."""

from __future__ import annotations

ID = "0001_preferences_legacy_background"
DESCRIPTION = "preferences.json: drop background_color/background_mode, accent gold -> orange"

_DROPPED = ("background_color", "background_mode")


def apply(ctx) -> dict:
    changed = 0
    for user_id in ctx.users():
        path = ctx.preferences_file(user_id)
        if not path.is_file():
            continue
        data = ctx.read_json(path)
        if not isinstance(data, dict):
            continue
        new = {key: value for key, value in data.items() if key not in _DROPPED}
        if new.get("accent") == "gold":
            new["accent"] = "orange"
        if new != data:
            ctx.write_json(path, new)
            changed += 1
    return {"preferences_files_changed": changed}
