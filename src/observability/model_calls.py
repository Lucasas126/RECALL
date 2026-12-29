"""Records every provider call without touching the providers: a call context plus a transparent provider proxy.

`call_context` carries the internal user id and the function label of the code making a call (a ContextVar, copied
into threads with `bind`). `ObservedProvider` wraps one provider object; each `invoke`, `invoke_sync`,
`invoke_embeddings` and `transcribe` produces exactly one `ModelCallRecord` handed to the injected sink. Recording
never changes a call's result or exception; a call made outside any context is passed through and only counted.
"""
from __future__ import annotations

import asyncio
import contextvars
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from typing import Any, Final

from src.observability.cache_chain import CacheChain
from src.observability.records import CallFunction, CallOutcome, ModelCallRecord, ModelProvider
from src.providers.cancellation import GenerationCancelled
from src.providers.provider import safe_model

_ERROR_TYPE_RE: Final = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")


@dataclass(frozen=True, slots=True)
class CallContext:
    """Who is calling and why. `user_id` is the internal opaque id, never a name."""

    user_id: str
    function: CallFunction
    chain: CacheChain | None = None  # an Agent's cache chain: only its chat and task-worker calls carry one
    tools_key: int | None = None  # in-memory fingerprint of the tool definitions this call sends, never stored


_CONTEXT: contextvars.ContextVar[CallContext | None] = contextvars.ContextVar("model_call_context", default=None)


@contextmanager
def call_context(
    user_id: str, function: CallFunction, *, chain: CacheChain | None = None, tools_key: int | None = None,
) -> Iterator[CallContext]:
    """Attribute provider calls made inside the block (and in contexts copied from it) to a user and function.

    `chain` (an Agent's) makes each call of the block also measure prompt-cache retention against the previous one."""
    ctx = CallContext(user_id, CallFunction(function), chain, tools_key)
    token = _CONTEXT.set(ctx)
    try:
        yield ctx
    finally:
        _CONTEXT.reset(token)


def current_context() -> CallContext | None:
    return _CONTEXT.get()


def bind(fn: Callable[..., Any]) -> Callable[..., Any]:
    """`fn` that runs in a copy of the caller's context: use it for threads and executors, which do not inherit one."""
    ctx = contextvars.copy_context()
    return lambda *args, **kwargs: ctx.run(fn, *args, **kwargs)


# ------------------------------------------------------------------ usage
def _count(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _amount(value: object) -> float | None:
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 and value == value
    return float(value) if ok and value != float("inf") else None


@dataclass(frozen=True, slots=True)
class Usage:
    """Usage as a provider reported it. None is unknown, never 0."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_tokens: int | None = None
    reasoning_tokens: int | None = None
    cost_usd: float | None = None
    cache_write_tokens: int | None = None  # only when the provider reported it: absent is unknown, not 0

    @classmethod
    def from_api(cls, usage: object) -> "Usage":
        """Read a provider's usage dict (OpenAI style); a missing or malformed field stays None.

        Cost is taken only from a reported `cost`, so a list-price estimate is never recorded as a charge.
        """
        if not isinstance(usage, dict):
            return cls()
        prompt = usage.get("prompt_tokens_details")
        completion = usage.get("completion_tokens_details")
        return cls(
            input_tokens=_count(usage.get("prompt_tokens")),
            output_tokens=_count(usage.get("completion_tokens")),
            cached_tokens=_count(prompt.get("cached_tokens")) if isinstance(prompt, dict) else None,
            reasoning_tokens=_count(completion.get("reasoning_tokens")) if isinstance(completion, dict) else None,
            cost_usd=_amount(usage.get("cost")),
            cache_write_tokens=_count(prompt.get("cache_write_tokens")) if isinstance(prompt, dict) else None,
        )

    def __add__(self, other: "Usage") -> "Usage":
        """Field-wise sum where a field unknown on both sides stays unknown."""
        def add(a, b):
            return b if a is None else a if b is None else a + b
        return Usage(*(add(getattr(self, f), getattr(other, f)) for f in self.__slots__))


def total_usage(records: "list[ModelCallRecord]") -> Usage:
    """Sum the usage of several calls (for example every hop of one turn)."""
    total = Usage()
    for r in records:
        total += Usage(r.input_tokens, r.output_tokens, r.cached_tokens, r.reasoning_tokens, r.cost_usd, r.cache_write_tokens)
    return total


def _error_type(exc: BaseException) -> str:
    name = type(exc).__name__
    return name if _ERROR_TYPE_RE.fullmatch(name) else "Exception"


class _ObservedStream:
    """Iterator over a provider stream that reports how it ended. `close()` works even before the first read."""

    def __init__(self, call: "_Call", source: Iterator) -> None:
        self._call = call
        self._source = source

    def __iter__(self) -> "_ObservedStream":
        return self

    def __next__(self):
        try:
            item = next(self._source)
        except StopIteration:
            self._call.finish(CallOutcome.OK)  # no final dict: success, usage unknown
            raise
        except (Exception, asyncio.CancelledError) as exc:
            self._call.fail(exc)
            raise
        self._call.first_item()
        if isinstance(item, dict):  # the single final result
            self._call.finish(CallOutcome.OK, Usage.from_api(item.get("usage")))
        return item

    def close(self) -> None:
        self._call.finish(CallOutcome.ABANDONED)  # no-op when a result was already recorded
        close = getattr(self._source, "close", None)
        if close:
            close()

    def __del__(self) -> None:  # dropped without close: still one record
        try:
            self._call.finish(CallOutcome.ABANDONED)
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------ recorder
class _Call:
    """One call in flight: measures time and emits exactly one record."""

    def __init__(self, recorder: "CallRecorder", ctx: CallContext, provider: ModelProvider, model: object) -> None:
        self._recorder = recorder
        self._ctx = ctx
        self._provider = provider
        self._model = model
        self._start = recorder._monotonic()
        self._step = ctx.chain.take_step() if ctx.chain is not None else None  # fixed when the call starts
        self._first: int | None = None
        self.done = False

    def first_item(self) -> None:
        if self._first is None:
            self._first = self._elapsed()

    def _elapsed(self) -> int:
        return max(0, round((self._recorder._monotonic() - self._start) * 1000))

    def finish(self, outcome: CallOutcome, usage: Usage | None = None, error: BaseException | None = None) -> None:
        if self.done:
            return
        self.done = True
        self._recorder._emit(
            self._ctx, self._provider, self._model, outcome, self._elapsed(), usage or Usage(), self._first,
            _error_type(error) if outcome is CallOutcome.ERROR and error is not None else None,
            self._step, self._start,
        )

    def fail(self, exc: BaseException) -> None:
        cancelled = isinstance(exc, (GenerationCancelled, asyncio.CancelledError))
        self.finish(CallOutcome.CANCELLED if cancelled else CallOutcome.ERROR, error=exc)


class CallRecorder:
    """Turns calls into records for one process run. `sink` receives each record (for example `MetricsWriter.record`)."""

    def __init__(
        self, run_id: str, sink: Callable[[ModelCallRecord], object], *,
        clock: Callable[[], float] = time.time, monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.run_id = run_id
        self._sink = sink
        self._clock = clock
        self._monotonic = monotonic
        self.unattributed = 0  # calls made outside any call_context: not recorded
        self.sink_errors: dict[str, int] = {}  # sink failures by exception class name only: not recorded
        self.rejected = 0  # records that failed validation (a bug at the caller): not recorded
        self.cache_errors = 0  # cache measurements that failed: the record is still written, without cache figures

    def _begin(self, provider: object, model: object) -> _Call | None:
        ctx = current_context()
        if ctx is None:
            self.unattributed += 1
            return None
        return _Call(self, ctx, ModelProvider.normalize(getattr(provider, "name", None)), model)

    def _cache_figures(self, ctx, provider, model, outcome, usage, step, started) -> dict:
        """Cache retention fields of one chat call, from the Agent's chain; {} when the call has no chain."""
        if ctx.chain is None or step is None:
            return {}
        try:
            figures = ctx.chain.observe(
                step, provider, safe_model(model), ctx.tools_key, outcome, usage.input_tokens, usage.cached_tokens,
                usage.cache_write_tokens, started, self._monotonic(),
            )
        except Exception:  # noqa: BLE001 - measuring must never break a call or lose its record
            self.cache_errors += 1
            return {}
        return dict(
            cache_class=figures.cache_class, cache_step=figures.step, cache_prior_tokens=figures.prior_tokens,
            cache_basis=figures.basis, cache_gap_s=figures.gap_s,
        )

    def _emit(self, ctx, provider, model, outcome, duration_ms, usage, ttft_ms, error_type, step=None, started=0.0) -> None:
        cache = self._cache_figures(ctx, provider, model, outcome, usage, step, started)
        try:
            record = ModelCallRecord(
                self.run_id, self._clock(), ctx.user_id, ctx.function, provider, safe_model(model), outcome,
                duration_ms, usage.input_tokens, usage.output_tokens, usage.cached_tokens, usage.reasoning_tokens,
                usage.cost_usd, ttft_ms, error_type, usage.cache_write_tokens, **cache,
            )
        except ValueError:
            self.rejected += 1
            return
        try:
            self._sink(record)
        except Exception as exc:  # noqa: BLE001 - observing a call must never break it
            self.sink_errors[_error_type(exc)] = self.sink_errors.get(_error_type(exc), 0) + 1

    # one call, no streaming
    def call(self, provider: object, model: object, fn: Callable[[], Any], usage_of: Callable[[Any], object] | None = None):
        """Run `fn()`, record it, return its result. `usage_of(result)` yields the usage dict (default: result["usage"])."""
        call = self._begin(provider, model)
        if call is None:
            return fn()
        try:
            result = fn()
        except (Exception, asyncio.CancelledError) as exc:
            call.fail(exc)
            raise
        if usage_of is None:
            usage_of = lambda r: r.get("usage") if isinstance(r, dict) else None  # noqa: E731
        call.finish(CallOutcome.OK, Usage.from_api(usage_of(result)))
        return result

    # streaming
    def stream(self, provider: object, model: object, start: Callable[[], Iterator]):
        """Call `start()` now and return its items unchanged, recording once.

        Timing starts here, not at the first read. A failure of `start()` itself is recorded as an error and raised.
        Afterwards the record is made at the final dict (ok, with its usage), at an error or cancellation, or when
        the consumer closes the stream before a final result (abandoned, usage unknown); later events add nothing.
        """
        call = self._begin(provider, model)
        if call is None:
            return start()
        try:
            source = start()
        except (Exception, asyncio.CancelledError) as exc:
            call.fail(exc)
            raise
        return _ObservedStream(call, source)

    def observe(self, provider: object, function: CallFunction | None = None) -> "ObservedProvider":
        return ObservedProvider(provider, self, function)


class ObservedProvider:
    """Proxy for a provider object: the four call methods are recorded, everything else is delegated untouched."""

    def __init__(self, provider: object, recorder: CallRecorder, function: CallFunction | None = None) -> None:
        self._provider = provider
        self._recorder = recorder
        self._function = function  # forced label, for a provider used for one purpose only

    def __getattr__(self, name: str):
        return getattr(self._provider, name)

    @property
    def wrapped(self) -> object:
        return self._provider

    @contextmanager
    def _labelled(self, default: CallFunction | None):
        ctx = current_context()
        label = self._function or default
        if ctx is None or label is None or label is ctx.function:
            yield
        else:
            with call_context(ctx.user_id, label):
                yield

    @staticmethod
    def _arg(args: tuple, kwargs: dict, index: int, name: str, default=None):
        return kwargs[name] if name in kwargs else args[index] if len(args) > index else default

    def invoke(self, *args, **kwargs):
        model = self._arg(args, kwargs, 1, "model")
        if not self._arg(args, kwargs, 2, "stream", True):
            return self._recorder.call(self._provider, model, lambda: self._provider.invoke(*args, **kwargs))
        return self._recorder.stream(self._provider, model, lambda: self._provider.invoke(*args, **kwargs))

    def invoke_sync(self, *args, **kwargs):
        model = self._arg(args, kwargs, 1, "model")
        return self._recorder.call(self._provider, model, lambda: self._provider.invoke_sync(*args, **kwargs))

    def invoke_embeddings(self, *args, **kwargs):
        model = self._arg(args, kwargs, 1, "model")
        with self._labelled(CallFunction.EMBEDDINGS):
            # vectors only: the providers parse no usage, so tokens stay unknown
            return self._recorder.call(
                self._provider, model, lambda: self._provider.invoke_embeddings(*args, **kwargs), lambda r: None
            )

    def transcribe(self, *args, **kwargs):
        with self._labelled(CallFunction.TRANSCRIPTION):
            return self._recorder.call(
                self._provider, kwargs.get("model"), lambda: self._provider.transcribe(*args, **kwargs), lambda r: None
            )


# ------------------------------------------------------------------ process recorder
_ACTIVE: CallRecorder | None = None


def install_recorder(recorder: CallRecorder) -> None:
    """Make `recorder` the one `observed()` wraps providers with; the runtime does this at start (one per process)."""
    global _ACTIVE
    _ACTIVE = recorder


def uninstall_recorder(recorder: CallRecorder) -> None:
    """Stop wrapping new providers (providers already wrapped keep their recorder, whose sink then drops records)."""
    global _ACTIVE
    if _ACTIVE is recorder:
        _ACTIVE = None


def calls_as(user_id: str, function: CallFunction, *, chain: CacheChain | None = None, tools_key: int | None = None):
    """`call_context` while observability is on, a no-op context otherwise."""
    return nullcontext() if _ACTIVE is None else call_context(user_id, function, chain=chain, tools_key=tools_key)


def observed(provider):
    """`provider` wrapped for recording while observability is on; the same object, untouched, when it is off."""
    recorder = _ACTIVE
    if recorder is None or isinstance(provider, ObservedProvider):
        return provider
    return recorder.observe(provider)
