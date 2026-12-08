from __future__ import annotations

import inspect
import json
import types as _types
from typing import Annotated, Callable, Union, get_args, get_origin, get_type_hints



ROUND_BUDGET_FACTOR = 3  # the results of one round together may add at most this many times the per-result cap
ROUND_MIN_CHARS = 1000   # a result is never cut below this by the round budget (so it still says something useful)


def round_limit(used: int) -> int:
    """The cap for the next result of a round that has already added `used` chars to the context."""
    from src.config.settings import TOOL_RESULT_MAX_CHARS

    return min(TOOL_RESULT_MAX_CHARS, max(ROUND_MIN_CHARS, TOOL_RESULT_MAX_CHARS * ROUND_BUDGET_FACTOR - used))


def cap_result(text: str, limit: int | None = None) -> str:
    """One tool result cut to `limit` chars (default `agent.max_tool_result_chars`) with a visible note.

    The safety net for every tool: whatever a tool returns, it never adds more than this to the model's context."""
    if limit is None:
        from src.config.settings import TOOL_RESULT_MAX_CHARS

        limit = TOOL_RESULT_MAX_CHARS
    if len(text) <= limit:
        return text
    return (f"{text[:limit]}\n…[tool result cut: {len(text)} chars, showing the first {limit}. "
            "Narrow the request (a path, a line range, a smaller limit or a more specific query) to see the rest]")


_JSON_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean", list: "array", dict: "object"}


def _json_schema(annotation) -> dict:
    """Map a (possibly Optional/parametrized-list) annotation to a JSON-schema type."""
    origin = get_origin(annotation)
    if origin is Union or (hasattr(_types, "UnionType") and origin is _types.UnionType):
        non_none = [a for a in get_args(annotation) if a is not type(None)]
        if non_none:
            return _json_schema(non_none[0])  # unwrap Optional[X] -> X
    if origin in (list, tuple):
        args = get_args(annotation)
        item = _JSON_TYPES.get(args[0], "string") if args else "string"
        return {"type": "array", "items": {"type": item}}
    return {"type": _JSON_TYPES.get(annotation, "string")}


def openai_spec(func: Callable) -> dict:
    """Derive an OpenAI-style tool spec from a function's signature, type hints and docstring.

    Parameter descriptions come from ``Annotated[type, "description"]``; the tool
    description is the function's docstring and the tool name is the function name.
    """
    hints = get_type_hints(func, include_extras=True)
    properties: dict[str, dict] = {}
    required: list[str] = []
    for name, param in inspect.signature(func).parameters.items():
        annotation = hints.get(name, str)
        description = ""
        if get_origin(annotation) is Annotated:
            args = get_args(annotation)
            annotation = args[0]
            description = next((a for a in args[1:] if isinstance(a, str)), "")
        prop = _json_schema(annotation)
        if description:
            prop["description"] = description
        properties[name] = prop
        if param.default is inspect.Parameter.empty:
            required.append(name)
    return {
        "type": "function",
        "function": {
            "name": func.__name__,
            "description": (inspect.getdoc(func) or "").strip(),
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


def tool(func: Callable) -> Callable:
    """Mark a function as a tool, attaching its generated OpenAI spec as ``.tool_spec``."""
    func.tool_spec = openai_spec(func)  # type: ignore[attr-defined]
    return func


_STRUCTURED = {"array": list, "object": dict}


def coerce_arguments(spec: dict | None, args: dict) -> tuple[dict, str | None]:
    """Fix arguments a model sent as text although the spec asks for a list or an object.

    Some models and providers serialise a list as a JSON string (`'["dev"]'`). A text that parses to the declared
    type is replaced by the parsed value; any other mismatch returns a clear error naming the parameter, so the
    model can correct it instead of reading a confusing failure from deep inside the tool.
    Returns (arguments, error); the error is None when everything fits.
    """
    properties = ((spec or {}).get("function") or {}).get("parameters", {}).get("properties") or {}
    if not isinstance(args, dict):
        return args, None
    fixed = dict(args)
    for name, value in args.items():
        expected = _STRUCTURED.get((properties.get(name) or {}).get("type"))
        if expected is None or value is None or isinstance(value, expected):
            continue
        parsed = None
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
            except ValueError:
                parsed = None
        if isinstance(parsed, expected):
            fixed[name] = parsed
            continue
        example = '["a", "b"]' if expected is list else '{"key": "value"}'
        return args, f"error: `{name}` must be a {'list' if expected is list else 'JSON object'}, e.g. {example}; got {type(value).__name__}."
    return fixed, None
