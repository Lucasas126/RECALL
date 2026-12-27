"""Agent files: `dream.enabled` is gone, a schedule is on exactly when a trigger is set.

`enabled: false` with a trigger clears the trigger (the owner had switched the schedule off); `enabled: true` is
just dropped. The key lines are removed from the text so hand-written comments survive; only a file whose `dream`
block cannot be edited that way (flow style, multi-line values) is rewritten without its comments.
"""

from __future__ import annotations

import re

import yaml

ID = "0002_dream_schedule_enabled"
DESCRIPTION = "agent files: drop dream.enabled; enabled: false clears the dream triggers"

# same list as the DreamConfig triggers at the time of writing; frozen here so a migration never changes meaning
_TRIGGERS = ("every_hours", "daily_at", "cron", "every_chats", "every_messages")
_KEY_RE = re.compile(r"^(\s+)([A-Za-z_]+)\s*:")


def _expected(dream: dict) -> dict:
    new = {key: value for key, value in dream.items() if key != "enabled"}
    if dream.get("enabled") is False:
        for key in _TRIGGERS:
            new.pop(key, None)
    return new


def _edit_text(text: str, drop: set[str]) -> str | None:
    """The text without the `drop` keys of the top-level `dream:` block, or None when it is not a simple block."""
    lines = text.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if re.match(r"^dream:\s*(#.*)?$", line)), None)
    if start is None:
        return None
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or lines[end][0] in " \t#"):
        end += 1
    block = lines[start + 1:end]
    indents = [len(m.group(1)) for line in block if (m := _KEY_RE.match(line))]
    if not indents:
        return None
    child = min(indents)
    kept, skip_deeper = [], False
    for line in block:
        stripped = line.strip()
        if skip_deeper and stripped and (len(line) - len(line.lstrip())) > child and not stripped.startswith("#"):
            return None  # a multi-line value of a dropped key: leave it to the fallback
        skip_deeper = False
        match = _KEY_RE.match(line)
        if match and len(match.group(1)) == child and match.group(2) in drop:
            skip_deeper = True
            continue
        kept.append(line)
    if not any(_KEY_RE.match(line) for line in kept):
        return None  # nothing left in the block: the fallback writes `dream: {}`
    return "".join(lines[:start + 1] + kept + lines[end:])


def apply(ctx) -> dict:
    changed = rewritten = 0
    for user_id in ctx.users():
        for path in ctx.agent_files(user_id):
            data = ctx.read_yaml(path)
            if not isinstance(data, dict) or not isinstance(data.get("dream"), dict) or "enabled" not in data["dream"]:
                continue
            expected = _expected(data["dream"])
            drop = {"enabled"} | (set(_TRIGGERS) if data["dream"]["enabled"] is False else set())
            text = _edit_text(ctx.read_text(path), drop)
            if text is not None:
                try:
                    ok = (yaml.safe_load(text) or {}).get("dream") == expected
                except yaml.YAMLError:
                    ok = False
                if ok:
                    ctx.write_text(path, text)
                    changed += 1
                    continue
            data["dream"] = expected
            ctx.write_yaml(path, data)  # comments of this file are lost
            changed += 1
            rewritten += 1
    return {"agent_files_changed": changed, "agent_files_rewritten_without_comments": rewritten}
