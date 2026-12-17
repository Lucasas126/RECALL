"""Chat messages and tools (OpenAI chat shape) -> Responses API `instructions`, `input` items and tools."""
from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from src.providers.provider import UnsupportedModalityError

DEFAULT_INSTRUCTIONS = "You are a helpful assistant."
# assistant-message key holding the encrypted reasoning items of that turn (see `ChatGPTSubscriptionProvider`)
REASONING_KEY = "codex_reasoning_items"
# RECALL's effort names -> the ones the Codex backend accepts
_EFFORTS = {"minimal": "low", "low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh", "max": "xhigh"}


def _text_of(content: Any) -> str:
    """Plain text of a message content (string or list of parts); non-text parts are skipped."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts = []
    for part in content:
        if isinstance(part, str):
            parts.append(part)
        elif isinstance(part, dict) and part.get("type") in (None, "text", "input_text", "output_text"):
            parts.append(str(part.get("text", "")))
    return "\n".join(p for p in parts if p)


def _user_parts(content: Any) -> list[dict]:
    if isinstance(content, str):
        return [{"type": "input_text", "text": content}]
    parts: list[dict] = []
    for part in content or []:
        if isinstance(part, str):
            parts.append({"type": "input_text", "text": part})
            continue
        kind = part.get("type")
        if kind in ("text", "input_text"):
            parts.append({"type": "input_text", "text": str(part.get("text", ""))})
        elif kind == "image_url":
            image = part.get("image_url")
            url = image.get("url") if isinstance(image, dict) else image
            parts.append({"type": "input_image", "image_url": url})
        elif kind == "input_image":
            parts.append(dict(part))
        elif kind in ("input_audio", "video_url"):
            raise UnsupportedModalityError(
                "The ChatGPT subscription provider accepts text and image input only; "
                f"remove the {'audio' if kind == 'input_audio' else 'video'} attachment or choose another model."
            )
        else:
            raise ValueError(f"unsupported message content part {kind!r}")
    return parts


def conversation_key(messages: list[dict]) -> str | None:
    """A stable id of the conversation: a UUID derived from its first user message (None when there is none).

    The Codex backend routes requests to a prompt cache by this key, so every request of one conversation must send
    the same one. The first user message survives later turns, system-prompt edits and hints; compaction changes it.
    """
    for message in messages:
        if message.get("role") == "user":
            digest = hashlib.sha256(json.dumps(message.get("content"), sort_keys=True).encode()).hexdigest()
            return str(uuid.UUID(digest[:32]))
    return None


def convert_messages(messages: list[dict]) -> tuple[str, list[dict]]:
    """`(instructions, input items)` for a chat history.

    The system messages before the first conversation item become `instructions`; later ones (hints, notes) stay in
    place as `developer` messages, so `instructions` is the same on every request of a conversation.
    tool results become `function_call_output` items keyed by call id.
    Encrypted reasoning is replayed on every assistant turn that has it, so the prefix of the input only grows
    between requests (a changing history prefix would miss the prompt cache).
    """
    instructions: list[str] = []
    items: list[dict] = []
    for message in messages:
        role = message.get("role")
        content = message.get("content")
        if role in ("system", "developer"):
            text = _text_of(content)
            if text and items:  # a note inside the history stays where it is: `instructions` must not change
                items.append({"type": "message", "role": "developer", "content": [{"type": "input_text", "text": text}]})
            elif text:
                instructions.append(text)
        elif role == "user":
            items.append({"type": "message", "role": "user", "content": _user_parts(content)})
        elif role == "assistant":
            items.extend(dict(item) for item in message.get(REASONING_KEY) or [])
            text = _text_of(content)
            if text:
                items.append({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]})
            for call in message.get("tool_calls") or []:
                function = call.get("function") or {}
                arguments = function.get("arguments", "")
                items.append({
                    "type": "function_call", "call_id": call["id"], "name": function.get("name", ""),
                    "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments),
                })
        elif role == "tool":
            items.append({"type": "function_call_output", "call_id": message["tool_call_id"], "output": _text_of(content)})
        else:
            raise ValueError(f"unsupported message role {role!r}")
    return "\n\n".join(instructions) or DEFAULT_INSTRUCTIONS, items


def convert_tools(tools: list[dict] | None) -> list[dict]:
    """OpenAI function specs -> Responses function tools (flat shape)."""
    converted = []
    for tool in tools or []:
        function = tool.get("function") or tool
        entry = {
            "type": "function", "name": function["name"],
            "parameters": function.get("parameters") or {"type": "object", "properties": {}},
            "strict": False,
        }
        if function.get("description"):
            entry["description"] = function["description"]
        converted.append(entry)
    return converted


def reasoning_effort(effort: str | None) -> str:
    """The Codex effort for a RECALL effort (None: medium)."""
    return _EFFORTS.get(effort or "medium", "medium")
