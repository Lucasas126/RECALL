"""Compatibility check between two persisted-schema snapshots (see `test_schema_guard`).

`incompatibilities(old, new)` lists what a file valid under `old` may no longer satisfy under `new`: a field removed
(a rename is a removal plus an addition), a narrower type, enum or constraint, an object that stops accepting extra
keys, and a required field that was not required before. Adding an optional field, widening a type or enum, or
relaxing a bound is allowed. The check is deliberately conservative: a schema shape it does not understand that
changed is reported, never accepted.

Limits: it sees the JSON schema only. A changed default, a validator that rewrites or rejects values, a field whose
meaning changed under the same name and type, and any file that is not in `snapshot.PERSISTED` are invisible to it.
"""

from __future__ import annotations

import json
from typing import Any

_ANNOTATIONS = {"title", "description", "examples", "$comment", "deprecated"}
_LOWER = {"minimum": min, "exclusiveMinimum": min, "minLength": min, "minItems": min, "minProperties": min}
_UPPER = {"maximum": max, "exclusiveMaximum": max, "maxLength": max, "maxItems": max, "maxProperties": max}
_STRUCTURE = {"$ref", "$defs", "properties", "required", "additionalProperties", "items", "prefixItems", "anyOf",
              "oneOf", "allOf", "type", "enum", "const", "default"}


def _types(node: dict) -> set[str] | None:
    value = node.get("type")
    if value is None:
        return None
    return set(value) if isinstance(value, list) else {value}


def _covered(old: set[str], new: set[str]) -> bool:
    """Whether every JSON type of `old` is accepted by `new` (an integer is also a number)."""
    return all(kind in new or (kind == "integer" and "number" in new) for kind in old)


def _resolve(node: Any, defs: dict) -> Any:
    seen = 0
    while isinstance(node, dict) and "$ref" in node and seen < 20:
        name = node["$ref"].rsplit("/", 1)[-1]
        extra = {key: value for key, value in node.items() if key != "$ref"}
        node = {**defs.get(name, {}), **extra}
        seen += 1
    return node


def _accepts(old: Any, new: Any, old_defs: dict, new_defs: dict, path: str, out: list[tuple[str, str]], depth: int = 0) -> None:
    """Report into `out` where `new` accepts less than `old` (path, kind)."""
    if depth > 12:
        return
    old, new = _resolve(old, old_defs), _resolve(new, new_defs)
    if old == new and "$ref" not in json.dumps(old):  # equal text with references may still mean other definitions
        return
    if not isinstance(old, dict) or not isinstance(new, dict):
        out.append((path, "shape changed"))
        return
    options = new.get("anyOf") or new.get("oneOf")
    branches = old.get("anyOf") or old.get("oneOf")
    if branches is not None or options is not None:  # every old branch must fit some new branch
        for index, branch in enumerate(branches or [old]):
            tries = [_try(branch, option, old_defs, new_defs, path, depth) for option in options or [new]]
            if all(tries):  # none fits: report the closest option (fewest findings), or the branch when types differ
                best = min(tries, key=len)
                same_shape = any(_types(_resolve(branch, old_defs)) == _types(_resolve(o, new_defs)) for o in options or [new])
                out.extend(best if same_shape else [(path if branches is None else f"{path}|{index}", "type narrowed")])
        return
    old_types, new_types = _types(old), _types(new)
    if new_types is not None and (old_types is None or not _covered(old_types, new_types)):
        out.append((path, "type narrowed"))
    if "const" in new and old.get("const") != new["const"]:
        out.append((path, "const narrowed"))
    if "enum" in new:
        values = old.get("enum") if "enum" in old else ([old["const"]] if "const" in old else None)
        if values is None or not set(map(repr, values)) <= set(map(repr, new["enum"])):
            out.append((path, "enum narrowed"))
    for key, pick in _LOWER.items():
        if key in new and (key not in old or pick(old[key], new[key]) != new[key]):
            out.append((path, f"{key} tightened"))
    for key, pick in _UPPER.items():
        if key in new and (key not in old or pick(old[key], new[key]) != new[key]):
            out.append((path, f"{key} tightened"))
    for key in ("pattern", "format", "multipleOf", "uniqueItems"):
        if key in new and old.get(key) != new[key]:
            out.append((path, f"{key} changed"))
    if "properties" in old or "properties" in new or "additionalProperties" in new or "required" in new:
        _object(old, new, old_defs, new_defs, path, out, depth)
    if "items" in old or "items" in new:
        if "items" in old and "items" in new:
            _accepts(old["items"], new["items"], old_defs, new_defs, f"{path}[]", out, depth + 1)
        elif "items" in new:
            out.append((f"{path}[]", "items constrained"))
    unknown = {key for key in (set(old) | set(new)) - _ANNOTATIONS - _STRUCTURE - set(_LOWER) - set(_UPPER)
               - {"pattern", "format", "multipleOf", "uniqueItems"} if old.get(key) != new.get(key)}
    for key in sorted(unknown):
        out.append((path, f"{key} changed"))


def _try(old, new, old_defs, new_defs, path, depth) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    _accepts(old, new, old_defs, new_defs, path, found, depth + 1)
    return found


def _object(old: dict, new: dict, old_defs: dict, new_defs: dict, path: str, out: list, depth: int) -> None:
    old_props, new_props = old.get("properties", {}), new.get("properties", {})
    for name, schema in old_props.items():
        child = f"{path}.{name}" if path else name
        if name not in new_props:
            out.append((child, "field removed"))
        else:
            _accepts(schema, new_props[name], old_defs, new_defs, child, out, depth + 1)
    for name in sorted(set(new.get("required", [])) - set(old.get("required", []))):
        out.append((f"{path}.{name}" if path else name, "required added"))
    old_extra, new_extra = old.get("additionalProperties", True), new.get("additionalProperties", True)
    if new_extra is False and old_extra is not False:
        out.append((path, "extra keys no longer accepted"))
    elif isinstance(new_extra, dict) and old_extra is not False:
        if isinstance(old_extra, dict):
            _accepts(old_extra, new_extra, old_defs, new_defs, f"{path}{{}}", out, depth + 1)
        else:
            out.append((f"{path}{{}}", "extra values constrained"))


def incompatibilities(old: dict[str, dict], new: dict[str, dict]) -> list[tuple[str, str, str]]:
    """(file, field path, kind) for everything valid under `old` that `new` may reject; sorted, deduplicated."""
    found: set[tuple[str, str, str]] = set()
    for name, schema in old.items():
        if name not in new:
            found.add((name, "", "file schema removed"))
            continue
        out: list[tuple[str, str]] = []
        _accepts(schema, new[name], schema.get("$defs", {}), new[name].get("$defs", {}), "", out)
        found.update((name, path, kind) for path, kind in out)
    return sorted(found)
