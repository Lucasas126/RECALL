"""Agent files: `dream.enabled` is gone, a schedule is on exactly when a trigger is set.

`enabled: false` with a trigger clears the trigger (the owner had switched the schedule off); `enabled: true` is
just dropped. The dropped pairs are cut out of the file text at the exact positions PyYAML reports for them, so every
other byte (comments, quoting, key order, flow or block style, line endings) stays as it was. The whole result is
parsed again and must equal the expected document; a file that cannot be edited that way safely (anchors, aliases or
merge keys touching the `dream` block, an unexpected layout) stops the migration with an error before anything is
written. Nothing is ever rewritten from a dump.
"""

from __future__ import annotations

import yaml

from src.migrations.errors import MigrationError

ID = "0002_dream_schedule_enabled"
DESCRIPTION = "agent files: drop dream.enabled; enabled: false clears the dream triggers"

# same list as the DreamConfig triggers at the time of writing; frozen here so a migration never changes meaning
_TRIGGERS = ("every_hours", "daily_at", "cron", "every_chats", "every_messages")
_BREAKS = "\r\n"


def _expected(dream: dict) -> dict:
    new = {key: value for key, value in dream.items() if key != "enabled"}
    if dream.get("enabled") is False:
        for key in _TRIGGERS:
            new.pop(key, None)
    return new


def _content_end(node: yaml.Node) -> int:
    """Index just after the last character of the node's content (a collection's end mark runs past comments)."""
    if isinstance(node, yaml.ScalarNode) or node.flow_style:
        return node.end_mark.index
    last = node.value[-1]
    return _content_end(last[1] if isinstance(last, tuple) else last)


def _line_start(text: str, index: int) -> int:
    return max(text.rfind("\n", 0, index), text.rfind("\r", 0, index)) + 1


def _line_end(text: str, index: int) -> int:
    """Index after the line break that ends the line holding `index` (or the end of the text)."""
    while index < len(text) and text[index] not in _BREAKS:
        index += 1
    if text.startswith("\r\n", index):
        return index + 2
    return min(index + 1, len(text))


def _find_pair(root: yaml.Node, name: str) -> tuple[yaml.Node, yaml.Node] | None:
    """The last `name:` pair of a mapping node (the one safe_load keeps)."""
    found = None
    for key, value in root.value:
        if isinstance(key, yaml.ScalarNode) and key.value == name:
            found = (key, value)
    return found


def _cut_flow(text: str, drop: list) -> list[tuple[int, int]]:
    """Spans to delete from a flow mapping: each dropped pair with the comma that goes with it."""
    spans = []
    for key, value in drop:
        start, end = key.start_mark.index, value.end_mark.index
        probe = end
        while probe < len(text) and text[probe] in " \t":
            probe += 1
        if probe < len(text) and text[probe] == ",":  # pair and the comma after it
            end = probe + 1
            while end < len(text) and text[end] in " \t":
                end += 1
        else:  # last pair: take the comma before it when only blanks lie between
            probe = start
            while probe > 0 and text[probe - 1] in " \t":
                probe -= 1
            if probe > 0 and text[probe - 1] == ",":
                start = probe - 1
        spans.append((start, end))
    return spans


def _cut_block(text: str, drop: list, path) -> list[tuple[int, int]]:
    """Spans to delete from a block mapping: the whole lines of each dropped pair."""
    spans = []
    for key, value in drop:
        start = _line_start(text, key.start_mark.index)
        if text[start:key.start_mark.index].strip():
            raise MigrationError(f"{path}: a dream key shares its line with other content; edit the file by hand")
        end = max(_content_end(value), key.end_mark.index)
        while end > 0 and text[end - 1] in _BREAKS:  # a block scalar's end mark already sits after its line break
            end -= 1
        spans.append((start, _line_end(text, end)))
    return spans


def edit_agent_text(text: str, drop: set[str], path) -> str:
    """`text` without the `drop` keys of the top-level `dream` mapping; MigrationError when that is not safe."""
    try:
        root = yaml.compose(text, Loader=yaml.SafeLoader)
        events = list(yaml.parse(text, Loader=yaml.SafeLoader))
    except yaml.YAMLError as exc:
        raise MigrationError(f"{path} is not valid YAML: {exc}") from exc
    if not isinstance(root, yaml.MappingNode):
        raise MigrationError(f"{path}: the document is not a mapping; edit the dream block by hand")
    pair = _find_pair(root, "dream")
    if pair is None:
        raise MigrationError(f"{path}: `dream` comes from a merge key; edit the dream block by hand")
    key, dream = pair
    if not isinstance(dream, yaml.MappingNode) or dream.start_mark.index <= key.start_mark.index:
        raise MigrationError(f"{path}: `dream` is an alias or not a mapping; edit the dream block by hand")
    lo, hi = dream.start_mark.index, dream.end_mark.index
    for event in events:
        inside = lo <= event.start_mark.index < hi
        if inside and (isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None)):
            raise MigrationError(f"{path}: the dream block uses an anchor or alias; edit it by hand")
    if any(isinstance(k, yaml.ScalarNode) and k.tag == "tag:yaml.org,2002:merge" for k, _ in dream.value):
        raise MigrationError(f"{path}: the dream block uses a merge key; edit it by hand")
    dropping = [(k, v) for k, v in dream.value if isinstance(k, yaml.ScalarNode) and k.value in drop]
    if dream.flow_style:
        spans = _cut_flow(text, dropping)
    else:
        spans = _cut_block(text, dropping, path)
    out = text
    for start, end in sorted(spans, reverse=True):
        out = out[:start] + out[end:]
    if not dream.flow_style and len(dropping) == len(dream.value):  # nothing left: the key holds an empty mapping
        colon = text.index(":", key.end_mark.index)
        out = out[:colon + 1] + " {}" + out[colon + 1:]
    return out


def _plan(ctx) -> list[tuple]:
    plan = []
    for user_id in ctx.users():
        for path in ctx.agent_files(user_id):
            data = ctx.read_yaml(path)
            if not isinstance(data, dict) or not isinstance(data.get("dream"), dict) or "enabled" not in data["dream"]:
                continue
            drop = {"enabled"} | (set(_TRIGGERS) if data["dream"]["enabled"] is False else set())
            text = edit_agent_text(ctx.read_text(path), drop, path)
            want = dict(data, dream=_expected(data["dream"]))
            try:
                got = yaml.safe_load(text)
            except yaml.YAMLError as exc:
                raise MigrationError(f"{path}: the edited text is not valid YAML ({exc}); edit the dream block by hand") from exc
            if got != want:
                raise MigrationError(f"{path}: the edited text does not match the expected document; edit the dream block by hand")
            plan.append((path, text))
    return plan


def apply(ctx) -> dict:
    plan = _plan(ctx)  # every file is checked before the first one is written
    for path, text in plan:
        ctx.write_text(path, text)
    return {"agent_files_changed": len(plan)}
