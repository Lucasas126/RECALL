"""Experimental provider that bills requests to the user's own ChatGPT Plus/Pro plan via the Codex backend."""
from __future__ import annotations

import json
import logging
import time
from contextlib import closing
from typing import Any, ClassVar, Iterator

import httpx

from src.config.model_refs import chatgpt_model
from src.providers.reply_retry import TransientReplyError
from src.providers.cancellation import CancellationToken
from src.providers.chatgpt_subscription import catalog
from src.providers.chatgpt_subscription.convert import (
    REASONING_KEY, conversation_key, convert_messages, convert_tools, reasoning_effort as codex_effort,
)
from src.providers.chatgpt_subscription.errors import (
    SIGN_IN_AGAIN, AccessDenied, BackendUnreachable, ChatGPTSubscriptionError, NotSignedIn, ResponseFailed,
    UsageLimitReached,
)
from src.providers.chatgpt_subscription.headers import BASE_URL, request_headers
from src.providers.provider import LLMProvider, elapsed_ms, log_llm
from src.providers.transport import stream_chat
from src.utils.logger import get_logger

logger = get_logger("provider-chatgpt-subscription")

_LIMIT_CODES = ("usage_limit_reached", "rate_limit_exceeded", "insufficient_quota")
_LIMIT_HINT = "The ChatGPT plan's usage limit is reached. Wait for it to reset (see your ChatGPT usage settings), or choose another model."


def _error_fields(body: Any) -> tuple[str, str]:
    """`(code, message)` from an error payload shaped `{"error": {...}}`, `{"detail": ...}` or a bare error object."""
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except ValueError:
            return "", body[:300]
    if not isinstance(body, dict):
        return "", str(body)[:300]
    error = body.get("error") if isinstance(body.get("error"), dict) else body
    detail = error.get("detail") if isinstance(error.get("detail"), str) else ""
    code = str(error.get("code") or error.get("type") or "")
    return code, str(error.get("message") or detail or "")[:300]


def _reset_hint(body: Any) -> str:
    try:
        error = (json.loads(body) if isinstance(body, str) else body).get("error") or {}
        seconds = error.get("resets_in_seconds")
    except (ValueError, AttributeError):
        return ""
    if isinstance(seconds, (int, float)) and seconds > 0:
        minutes = max(1, round(seconds / 60))
        return f" It resets in about {minutes} minute{'s' if minutes != 1 else ''}."
    return ""


def raise_for_status(status: int, body: str) -> None:
    """Translate an HTTP error of the backend into an actionable `ProviderUnavailable`."""
    code, message = _error_fields(body)
    if status == 401:
        raise NotSignedIn(f"ChatGPT rejected the sign-in (HTTP 401). {SIGN_IN_AGAIN}")
    if status == 403:
        raise AccessDenied(
            "ChatGPT refused this account or workspace (HTTP 403)"
            + (f": {message}" if message else "") + ". Check that your plan includes this model or sign in again."
        )
    if status == 429 or code in _LIMIT_CODES:
        raise UsageLimitReached(_LIMIT_HINT + _reset_hint(body))
    if status == 408 or 500 <= status < 600:
        raise TransientReplyError(f"ChatGPT backend error {status}")
    raise ChatGPTSubscriptionError(f"ChatGPT backend error {status}" + (f": {message}" if message else ""))


def _failure(response: dict | None, event: dict) -> ChatGPTSubscriptionError | TransientReplyError:
    """The error for a `response.failed`, `response.incomplete` or `error` event."""
    kind = event.get("type", "")
    if kind == "response.incomplete":
        reason = ((response or {}).get("incomplete_details") or {}).get("reason") or "unknown"
        return ResponseFailed(
            f"ChatGPT stopped the answer early ({reason}). "
            + ("Shorten the conversation or choose a model with a larger context." if reason == "max_output_tokens"
               else "Try again or choose another model.")
        )
    code, message = _error_fields((response or {}).get("error") or event)
    if code in _LIMIT_CODES:
        return UsageLimitReached(_LIMIT_HINT)
    if code in {"server_error", "overloaded_error", "request_timeout"}:
        return TransientReplyError(f"ChatGPT could not finish the answer ({code})")
    return ResponseFailed(f"ChatGPT could not finish the answer{f' ({code})' if code else ''}: {message or 'no detail given'}")


def _usage(response: dict, model: str) -> dict | None:
    raw = response.get("usage")
    if not isinstance(raw, dict):
        return None
    prompt, completion = raw.get("input_tokens") or 0, raw.get("output_tokens") or 0
    usage = {
        "prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": raw.get("total_tokens") or prompt + completion,
        "provider": "chatgpt_subscription", "model": model,
    }
    cached = (raw.get("input_tokens_details") or {}).get("cached_tokens")
    if cached is not None:
        usage["prompt_tokens_details"] = {"cached_tokens": cached}
    reasoning = (raw.get("output_tokens_details") or {}).get("reasoning_tokens")
    if reasoning is not None:
        usage["completion_tokens_details"] = {"reasoning_tokens": reasoning}
    return usage


def _message_text(output: list) -> str:
    return "".join(
        part.get("text", "") for item in output if isinstance(item, dict) and item.get("type") == "message"
        for part in item.get("content") or [] if isinstance(part, dict) and part.get("type") == "output_text"
    )


CONTEXT_LOOKUP_TIMEOUT = 4.0  # seconds a cold model-list fetch may take when only a context window is needed


class ChatGPTSubscriptionProvider(LLMProvider):
    """Streams the Codex backend's Responses API with the user's ChatGPT sign-in; RECALL keeps the tool loop."""

    name: ClassVar[str] = "chatgpt_subscription"

    # object with `current()` returning an object with `access_token` and `account_id`; refreshes expiring tokens
    credentials: Any
    base_url: str = BASE_URL
    timeout_seconds: float = 300  # longest silence from the stream before the request fails

    def context_window(self, model: str):
        """The window of `model` from the account's live catalog, loaded on first use (short timeout, cached by
        the catalog); None when the sign-in or the list is unavailable. Called once per agent or session."""
        model = chatgpt_model(model)
        try:
            models = catalog.DEFAULT_CATALOG.models(self.credentials.current(), self.base_url, timeout=CONTEXT_LOOKUP_TIMEOUT)
        except ChatGPTSubscriptionError:
            return None
        for entry in models:
            if entry.slug == model:
                return entry.context_window
        return None

    def supported_modalities(self, model: str) -> set[str]:
        return {"text", "image"}

    def invoke_embeddings(self, input: list[str], model: str, cancellation: CancellationToken | None = None):
        raise ChatGPTSubscriptionError(
            "the ChatGPT subscription provider cannot compute embeddings; keep embeddings on OpenRouter or Ollama"
        )

    def invoke(self, messages: list[dict], model: str, stream=True, reasoning=False, reasoning_tokens=None, reasoning_effort=None, tools=None, cancellation: CancellationToken | None = None, *, zdr: bool = False):
        """Stream (kind, text) tuples then a final dict, like the other providers; `zdr` does not apply here."""
        events = self._run(messages, chatgpt_model(model), reasoning, reasoning_effort, tools, cancellation)
        if stream:
            return events
        final = None
        for event in events:
            if isinstance(event, dict):
                final = event
        return final

    def _payload(self, messages: list[dict], model: str, reasoning: bool, effort: str | None, tools: list[dict] | None) -> dict:
        instructions, items = convert_messages(messages)
        payload: dict = {"model": model, "instructions": instructions, "input": items, "store": False, "stream": True}
        key = conversation_key(messages)
        if key:
            payload["prompt_cache_key"] = key
        if tools:
            payload.update(tools=convert_tools(tools), tool_choice="auto", parallel_tool_calls=True)
        if reasoning:
            payload["reasoning"] = {"effort": codex_effort(effort), "summary": "auto"}
            payload["include"] = ["reasoning.encrypted_content"]
        return payload

    def _run(
        self, messages: list[dict], model: str, reasoning: bool, effort: str | None, tools: list[dict] | None,
        cancellation: CancellationToken | None,
    ) -> Iterator[tuple[str, str] | dict]:
        if not model:
            raise ValueError("a ChatGPT subscription model name is required")
        payload = self._payload(messages, model, reasoning, effort, tools)
        headers = {**request_headers(self.credentials.current()), "Accept": "text/event-stream"}
        if "prompt_cache_key" in payload:
            # the backend derives its cache affinity from this header (the Codex CLI sends the same id as the key)
            headers["session-id"] = payload["prompt_cache_key"]
            headers["x-client-request-id"] = payload["prompt_cache_key"]
        log_llm(logger, logging.DEBUG, "llm request", "chatgpt_subscription", model, count=len(messages))
        started = time.monotonic()
        text, thinking = "", ""
        calls: list[dict] = []
        reasoning_items: list[dict] = []
        completed: dict | None = None
        try:
            with closing(stream_chat(
                f"{self.base_url.rstrip('/')}/responses", payload, headers=headers, cancellation=cancellation,
                timeout=self.timeout_seconds,
            )) as lines:
                for line in lines:
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if not data or data == "[DONE]":
                        continue
                    try:
                        event = json.loads(data)
                    except ValueError:
                        continue
                    kind = event.get("type", "")
                    if kind == "response.output_text.delta" and event.get("delta"):
                        text += event["delta"]
                        yield ("content", event["delta"])
                    elif kind == "response.reasoning_summary_text.delta" and event.get("delta"):
                        thinking += event["delta"]
                        yield ("reasoning", event["delta"])
                    elif kind == "response.reasoning_summary_part.added" and thinking:
                        thinking += "\n\n"
                        yield ("reasoning", "\n\n")
                    elif kind == "response.output_item.done":
                        item = event.get("item") or {}
                        if item.get("type") == "function_call":
                            calls.append({
                                "id": item.get("call_id") or item.get("id") or "", "name": item.get("name", ""),
                                "arguments": item.get("arguments") or "",
                            })
                        elif item.get("type") == "reasoning" and item.get("encrypted_content"):
                            reasoning_items.append(
                                {key: item[key] for key in ("type", "id", "summary", "encrypted_content") if key in item}
                            )
                    elif kind == "response.completed":
                        completed = event.get("response") or {}
                        break
                    elif kind in ("response.failed", "response.incomplete"):
                        raise _failure(event.get("response"), event)
                    elif kind == "error":
                        raise _failure(None, event)
        except httpx.HTTPStatusError as exc:
            raise_for_status(exc.response.status_code, exc.response.text)
        except httpx.RequestError as exc:
            if cancellation is not None:
                cancellation.raise_if_cancelled()
            raise BackendUnreachable(
                f"Could not reach ChatGPT ({type(exc).__name__}). Check the server's internet connection and try again."
            ) from exc
        if completed is None:
            raise ResponseFailed("The ChatGPT stream ended before the answer was complete. Try again.")
        output = completed.get("output") or []
        if not text and not calls:  # nothing was streamed: take the finished output
            text = _message_text(output)
            if text:
                yield ("content", text)
            calls = [
                {"id": item.get("call_id") or item.get("id") or "", "name": item.get("name", ""), "arguments": item.get("arguments") or ""}
                for item in output if isinstance(item, dict) and item.get("type") == "function_call"
            ]
        if not thinking.strip():  # public summary only; never encrypted content or raw reasoning text
            thinking = "\n\n".join(
                part["text"]
                for item in output if isinstance(item, dict) and item.get("type") == "reasoning"
                for part in (item.get("summary") or [])
                if isinstance(part, dict) and part.get("type") == "summary_text"
                and isinstance(part.get("text"), str) and part["text"].strip()
            )
            if thinking:
                yield ("reasoning", thinking)
        usage = _usage(completed, model)
        log_llm(logger, logging.DEBUG, "llm response", "chatgpt_subscription", model, duration_ms=elapsed_ms(started))
        final = {
            "reasoning": thinking, "response": text, "usage": usage, "model": model,
            "tool_calls": [call for call in calls if call["name"]] or None,
        }
        if reasoning_items:
            final[REASONING_KEY] = reasoning_items
        yield final
