"""Prompt-cache retention measured per model call, in memory, before a record is written.

A `CacheChain` belongs to one Agent (so to one active conversation) and lives only as long as it. It remembers the
figures of the previous chat call, never anything else: the stored record gets a class and numbers, no link to the
previous record, no chat or user identity, no content, no hash, no tool name. The chain is reset when the history it
described is gone (a chat is opened, the context is compacted or cut), and broken by any call that did not finish with
usage, so a failure never pairs two calls around it. Nothing here changes what a call does.

The denominator is the previous call's input that could have been read from the cache:
- Claude subscription: previous cache read + cache write, only when BOTH were reported (never a missing one as 0).
- ChatGPT subscription: previous total input, a proxy (no cache write is reported), only when the previous call
  reported a cache read.
- Any other provider: no figures to compare (`unsupported_provider`).
Retention is `cached_tokens / cache_prior_tokens` and may exceed 1; it is not capped here, only when aggregating.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

from src.observability.records import CacheBasis, CacheClass, CacheStep, CallOutcome, ModelProvider


@dataclass(frozen=True, slots=True)
class CacheFigures:
    """What the chain adds to a record."""

    cache_class: CacheClass
    step: CacheStep | None
    prior_tokens: int | None = None
    basis: CacheBasis | None = None
    gap_s: float | None = None


@dataclass(frozen=True, slots=True)
class _Prior:
    provider: ModelProvider
    model: str | None
    tools: object  # the tool definitions as sent, compared by equality only and never stored
    input_tokens: int
    read: int | None
    write: int | None
    ended: float  # monotonic seconds


class CacheChain:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._prior: _Prior | None = None
        self._break: CacheClass | None = None
        self._step = CacheStep.NEW_TURN

    def begin_turn(self) -> None:
        """A user message starts a new turn: the next call is a new turn, the ones after it tool follow-ups."""
        with self._lock:
            self._step = CacheStep.NEW_TURN

    def take_step(self) -> CacheStep:
        with self._lock:
            step, self._step = self._step, CacheStep.TOOL_FOLLOWUP
            return step

    def clear(self) -> None:
        """A different conversation is now active: forget everything, the next call is the first of its own."""
        with self._lock:
            self._prior, self._break, self._step = None, None, CacheStep.NEW_TURN

    def reset(self, reason: CacheClass) -> None:
        """The history the previous call saw is gone: the next call is not comparable and starts a new baseline."""
        with self._lock:
            self._prior = None
            self._break = reason

    def observe(
        self, step: CacheStep, provider: ModelProvider, model: str | None, tools: object, outcome: CallOutcome,
        input_tokens: int | None, cached_tokens: int | None, write_tokens: int | None, started: float, ended: float,
    ) -> CacheFigures:
        with self._lock:
            prior, pending = self._prior, self._break
            self._prior, self._break = None, None
            if outcome is not CallOutcome.OK:
                self._break = CacheClass.AFTER_INCOMPLETE
                return CacheFigures(CacheClass.CALL_INCOMPLETE, step)
            if input_tokens is None:
                self._break = CacheClass.AFTER_INCOMPLETE
                return CacheFigures(CacheClass.USAGE_UNKNOWN, step)
            self._prior = _Prior(provider, model, tools, input_tokens, cached_tokens, write_tokens, ended)
            if pending is not None:
                return CacheFigures(pending, step)
            if prior is None:
                return CacheFigures(CacheClass.INITIAL, step)
            gap = max(0.0, started - prior.ended)
            if prior.provider is not provider:
                return CacheFigures(CacheClass.PROVIDER_CHANGED, step, gap_s=gap)
            if model is None or prior.model is None:  # unknown never equals unknown: two unsafe ids may differ
                return CacheFigures(CacheClass.MODEL_UNKNOWN, step, gap_s=gap)
            if prior.model != model:
                return CacheFigures(CacheClass.MODEL_CHANGED, step, gap_s=gap)
            if tools is None or prior.tools is None:
                return CacheFigures(CacheClass.TOOLS_UNKNOWN, step, gap_s=gap)
            if prior.tools != tools:
                return CacheFigures(CacheClass.TOOLS_CHANGED, step, gap_s=gap)
            if provider is ModelProvider.CLAUDE_SUBSCRIPTION:
                basis = CacheBasis.READ_WRITE
                prior_tokens = None if prior.read is None or prior.write is None else prior.read + prior.write
            elif provider is ModelProvider.CHATGPT_SUBSCRIPTION:
                basis = CacheBasis.INPUT_PROXY
                prior_tokens = prior.input_tokens if prior.read is not None else None
            else:
                return CacheFigures(CacheClass.UNSUPPORTED_PROVIDER, step, gap_s=gap)
            if cached_tokens is None:
                return CacheFigures(CacheClass.CURRENT_UNREPORTED, step, gap_s=gap)
            if prior_tokens is None:
                return CacheFigures(CacheClass.PRIOR_UNREPORTED, step, gap_s=gap)
            if prior_tokens == 0:
                return CacheFigures(CacheClass.PRIOR_EMPTY, step, gap_s=gap)
            return CacheFigures(CacheClass.COMPARABLE, step, prior_tokens, basis, gap)
