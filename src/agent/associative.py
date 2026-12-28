from __future__ import annotations

import json
import logging
import os
import re
import threading
from contextlib import closing
from fnmatch import fnmatchcase
from time import perf_counter
from typing import TYPE_CHECKING, Optional

from src.config.model_refs import OPENROUTER, is_claude_subscription, provider_of
from src.config.secrets import get_secret
from src.config import platform_overrides
from src.config.settings import ASSOC
from src.config.zdr import zdr_required
from src.core.chunking import excerpt
from src.observability.model_calls import calls_as, observed
from src.observability.records import AssociativeMode, CallFunction, StepKind, StepOutcome
from src.observability.steps import record_step, steps_enabled
from src.providers.cancellation import CancellationToken, GenerationCancelled
from src.providers.openrouter import OpenRouterProvider
from src.providers.provider import LLMProvider
from src.utils.logger import get_logger
from src.utils.logjson import log_event

if TYPE_CHECKING:
    from src.agent.agent import Agent

logger = get_logger("associative")

_SYSTEM_PROMPT = (
    "You are the associative-memory module of an assistant. The assistant has a long-term memory of past notes and "
    "OTHER, earlier conversations with this user; the current conversation is never in it.\n"
    "You receive the recent conversation as a transcript and the user's latest message. You do NOT answer the user "
    "and you do NOT continue the conversation: you only decide whether to search that memory, and with what query.\n\n"
    "SEARCH when the latest message asks about, or depends on, something the memory may hold and the transcript "
    "does not: the user's own life (people, pets, home, plans, trips, preferences, possessions such as their PC), "
    "their projects and setups, decisions or work from earlier conversations, research done for them, a reference to "
    "the past (\"remember\", \"last time\", \"what we did\"), or a question about what the assistant knows of a "
    "topic. A greeting before such a question does not change this.\n"
    "Reply NONE when the message is only a greeting, thanks, small talk or a short confirmation/instruction to go on "
    "(\"yes\", \"ok\", \"do it\", \"launch them\"), when the transcript already holds what is needed (mid-task "
    "follow-ups), or for general knowledge with no link to this user.\n\n"
    "Query: 2-6 keywords naming the specific concepts or entities, no sentences, no punctuation, no markdown, "
    "no commands, in the user's language. Output exactly one line: the query, or NONE.\n\n"
    "Examples:\n"
    "\"hi! what do you know about my PC?\" -> my PC hardware specs\n"
    "\"hey, what do you know about Atlas?\" (any name: a project, tool, person or place) -> Atlas\n"
    "\"what did we decide about the backup?\" -> backup decision\n"
    "\"tell me more about the cathedral style\" (the user had research on it) -> cathedral style details\n"
    "\"ok, go ahead with step 3\" -> NONE\n"
    "\"thanks!\" -> NONE\n"
    "\"how long do mushrooms keep in the fridge?\" -> NONE"
)

# what the query model sees of the recent conversation: a transcript in one user message (not real turns, so the
# small model does not slip into answering as the assistant), each message cut to this many characters
_TRANSCRIPT_MESSAGE_CHARS = 600
# a proposal longer than this many words, or one that looks like prose/markdown/a command, is not a query
_QUERY_MAX_WORDS = 8
# NONE, also when the model translated it to the user's language
_NONE = re.compile(r"^\W*(none|ninguna|ninguno|nada|n/a)\b", re.IGNORECASE)
_NOT_A_QUERY = re.compile(r"^\s*(#|```|[-*>] |\d+\. |\$ )|[`*|{}<>;=]|--|\s/\S")

_FRAGMENT_LIMIT = 400
# excerpt length of the fragments shown to the user and kept in the saved turn
_EXCERPT_LIMIT = _FRAGMENT_LIMIT  # the user sees as much of each fragment as the model got
# longest message searched as is in `question_only` mode
_QUESTION_LIMIT = 1000
# candidates fetched per lookup, from which the reserved mind-palace slots and the rest are chosen
_CANDIDATES = 50
_PALACE = "mind_palace"


class RecallResult(tuple):
    """`(suggestion, count)` plus the structured `fragments` and the proposed `query` (None when none was proposed).

    Each fragment is `{"address", "label", "score", "excerpt"}`: never a full chunk, so it can be persisted.
    """

    fragments: list[dict]
    query: Optional[str]
    searched: bool = True  # False when no lookup ran at all (the proposal was NONE): a skip, not "no matches"
    skip: Optional[StepOutcome] = None  # why no lookup ran: DECLINED (NONE) or DISCARDED (unusable model output)

    def __new__(
        cls, suggestion: Optional[str], count: int,
        fragments: list[dict] | None = None, query: Optional[str] = None,
    ) -> "RecallResult":
        result = super().__new__(cls, (suggestion, count))
        result.fragments = list(fragments or [])
        result.query = query
        return result


def _mode(agent: "Agent") -> str:
    """`parallel` when the search runs beside the model, else `sequential` (what the turn set up for this lookup)."""
    parallel = getattr(agent, "_assoc_parallel", False)
    return (AssociativeMode.PARALLEL if parallel is True else AssociativeMode.SEQUENTIAL).value


def _search(agent: "Agent", query: str, limit: int, chat_id: str | None, extra: dict) -> list[dict]:
    """`agent.query_memory`, timed as an `associative_search` step (outcome and raw candidate count only)."""
    if not steps_enabled():
        return agent.query_memory(query, max(limit, _CANDIDATES), exclude_chat=chat_id, **extra)
    started = perf_counter()

    def step(outcome: StepOutcome, count: int | None = None, error: BaseException | None = None) -> None:
        record_step(
            agent.config.user_id, StepKind.ASSOCIATIVE_SEARCH, _mode(agent), outcome, (perf_counter() - started) * 1000,
            count, error,
        )

    try:
        found = agent.query_memory(query, max(limit, _CANDIDATES), exclude_chat=chat_id, **extra)
    except GenerationCancelled:
        step(StepOutcome.CANCELLED)
        raise
    except Exception as exc:
        step(StepOutcome.ERROR, error=exc)
        raise
    step(StepOutcome.OK, len(found))
    return found


def max_matches(agent: "Agent") -> int:
    """The user's own cap when set, else the application default (`top_n`). The threshold is never per user."""
    return getattr(agent, "associative_max_matches", None) or ASSOC.top_n


def palace_slots(agent: "Agent") -> int:
    """Slots reserved for the mind palace: the user's own value when set, else `palace_slots`; never above the cap."""
    own = getattr(agent, "associative_palace_slots", None)
    return min(ASSOC.palace_slots if own is None else own, max_matches(agent))


def _source_of(hit: dict) -> str:
    address = hit.get("address", "")
    return str(hit.get("source") or address.split(":", 1)[0])


def _rule_for(source: str):
    """The `source_rules` entry whose key matches `source` (case-insensitive wildcards, first in order), or None."""
    name = source.lower()
    for key, rule in ASSOC.source_rules.items():
        if fnmatchcase(name, key.lower()):
            return rule
    return None


def select_hits(found: list[dict], limit: int, slots: int) -> list[dict]:
    """Choose what to inject from hybrid-ordered candidates (stages documented in `AssociativeMemoryConfig`).

    1. Up to `slots` mind-palace chunks (outside `palace_exclude`) with similarity >= `palace_threshold`.
    2. The remaining places, up to `limit`, go to candidates >= their source's `min_score` (`source_rules`) or
       `score_threshold`.
    Each candidate is also checked against `max_per_address` and its source's `max_per_hint`. With
    `max_per_address: 0` and no `source_rules` this is exactly the original algorithm. The result keeps the hybrid order.
    """
    per_address: dict[str, int] = {}
    per_source: dict[str, int] = {}
    chosen: set[int] = set()

    def admit(hit: dict, score_needed: float | None) -> bool:
        """Take `hit` when its score and the count limits allow it; `score_needed` None = already checked."""
        source, address = _source_of(hit), hit.get("address", "")
        rule = _rule_for(source)
        if score_needed is not None:
            score_needed = rule.min_score if rule is not None and rule.min_score is not None else score_needed
            if hit["score"] < score_needed:
                return False
        if ASSOC.max_per_address and per_address.get(address, 0) >= ASSOC.max_per_address:
            return False
        if rule is not None and rule.max_per_hint is not None and per_source.get(source, 0) >= rule.max_per_hint:
            return False
        per_address[address] = per_address.get(address, 0) + 1
        per_source[source] = per_source.get(source, 0) + 1
        chosen.add(id(hit))
        return True

    def reserved(hit: dict) -> bool:
        address = hit.get("address", "")
        if _source_of(hit) != _PALACE or hit["score"] < ASSOC.palace_threshold:
            return False
        path = address.split(":", 1)[1] if ":" in address else address
        return not any(path.startswith(prefix) for prefix in ASSOC.palace_exclude)

    room = max(0, min(slots, limit))
    for hit in found:
        if len(chosen) >= room:
            break
        if reserved(hit):
            admit(hit, None)
    for hit in found:
        if len(chosen) >= limit:
            break
        if id(hit) not in chosen:
            admit(hit, ASSOC.score_threshold)
    return [hit for hit in found if id(hit) in chosen]


def usage_log(fragments: list[dict], actions: list[dict], reply: object) -> list[dict]:
    """Measurement only: for each injected fragment, did a tool call touch it and did the reply cite it.

    `read` is true when any tool argument contains the address, its path or (for a chat) the chat id; `cited`
    when the reply text does. Small by design: `[{"address", "read", "cited"}]`; it is never sent to a model.
    """
    arguments = [json.dumps(action.get("arguments"), ensure_ascii=False, default=str) for action in actions]
    if isinstance(reply, list):
        text = " ".join(str(part.get("text", "")) for part in reply if isinstance(part, dict))
    else:
        text = str(reply or "")
    log = []
    for fragment in fragments:
        address = fragment["address"]
        path = address.split(":", 1)[1] if ":" in address else address
        needles = {address, path}
        if address.startswith("conversations:") and path.endswith(".jsonl"):
            needles.add(path[:-len(".jsonl")])
        needles.discard("")
        log.append({
            "address": address,
            "read": any(n in a for n in needles for a in arguments),
            "cited": any(n in text for n in needles),
        })
    return log


def recall(
    agent: "Agent", user_input: str, cancellation: CancellationToken | None = None,
    history: list[dict] | None = None, chat_id: str | None = None,
) -> RecallResult:
    """Return a transient hint block and the number of matching memory fragments.

    The result also carries the structured hits (`fragments`) and, in `llm` mode, the proposed `query`.
    Chunks of `chat_id` (the chat being answered, already in the context) are never suggested.
    """
    started_at = perf_counter()
    skip = StepOutcome.DECLINED
    if agent.config.associative_memory == "question_only":
        query = user_input.strip()[:_QUESTION_LIMIT] or None
        proposed = None  # the user's own message: not worth repeating
    else:
        verdict: list[StepOutcome] = []
        query = proposed = _propose_query(agent, user_input, cancellation, history, verdict=verdict)
        skip = verdict[0] if verdict else StepOutcome.DECLINED
    proposed_at = perf_counter()
    if cancellation is not None:
        cancellation.raise_if_cancelled()
    if not query:
        log_event(logger, logging.INFO, "associative.lookup.skipped", duration_ms=round((proposed_at - started_at) * 1000))
        no_lookup = RecallResult(None, 0)
        no_lookup.searched = False
        no_lookup.skip = skip
        return no_lookup
    limit = max_matches(agent)
    extra = {} if cancellation is None else {"cancellation": cancellation}
    found = _search(agent, query, limit, chat_id, extra)
    log_event(logger, logging.INFO, "associative.search.finished", duration_ms=round((perf_counter() - proposed_at) * 1000))
    hits = select_hits(found, limit, palace_slots(agent))
    if cancellation is not None:
        cancellation.raise_if_cancelled()
    if not hits:
        log_event(logger, logging.DEBUG, "associative.search.no_hits")
        return RecallResult(None, 0, query=proposed)
    log_event(logger, logging.INFO, "associative.search.hits", count=len(hits))
    lines = "\n".join(f"- [{_label(h)}] {_fragment(h.get('body', h['document']))}" for h in hits)
    suggestion = (
        "[associative memory] possibly-relevant fragments from your own memory "
        "(hints only — verify with your tools before relying on them):\n" + lines
    )
    return RecallResult(suggestion, len(hits), [_hit_view(h) for h in hits], proposed)


def _hit_view(hit: dict) -> dict:
    """What the user sees of a hit: its address, heading path or chat title, score and a short excerpt."""
    score = hit.get("score")
    return {
        "address": hit["address"],
        "label": hit.get("context") or None,
        "score": round(float(score), 4) if score is not None else None,
        "excerpt": _fragment(hit.get("body", hit["document"]), _EXCERPT_LIMIT),
    }


def _label(hit: dict) -> str:
    """A hit's address plus its heading path or chat title, e.g. `mind_palace:pets.md > Pets > Cats`."""
    context = hit.get("context")
    return f"{hit['address']} > {context}" if context else hit["address"]


class RecallJob:
    """Associative recall running in a worker thread while the main model already generates."""

    def __init__(self, agent: "Agent", history: list[dict], user_input: str, chat_id: str | None = None) -> None:
        self._agent = agent
        self._chat_id = chat_id
        self._history = history
        self._user_input = user_input
        self._token = CancellationToken()
        self._done = threading.Event()
        self._lock = threading.Lock()
        self._waker: CancellationToken | None = None
        self._cut_ok: threading.Event | None = None
        self._result: tuple[Optional[str], int] = RecallResult(None, 0)
        self.failed = False  # the lookup raised, as opposed to finding nothing
        self._step: tuple[StepOutcome, int | None] | None = None  # how the lookup ended, for the step records
        self._use: StepOutcome | None = None  # USED or LATE, once the turn has settled a found hint
        self._use_recorded = False
        self._mode = _mode(agent)
        self.started_at = perf_counter()
        self.finished_at: float | None = None
        self._thread = threading.Thread(target=self._run, name="associative-recall", daemon=True)

    def start(self) -> "RecallJob":
        self._thread.start()
        return self

    def ready(self) -> bool:
        return self._done.is_set()

    def wait(self, timeout: float | None = None) -> bool:
        """Block until the job finishes (or `timeout` seconds pass); whether it has finished."""
        return self._done.wait(timeout)

    def result(self) -> tuple[Optional[str], int]:
        """The suggestion and match count of a finished job; (None, 0) when nothing was found (see `failed`)."""
        return self._result

    def cancel(self) -> None:
        self._token.cancel()

    def has_hit(self) -> bool:
        return self._done.is_set() and bool(self._result[0])

    def attach(self, waker: CancellationToken, cut_ok: threading.Event) -> None:
        """Cancel `waker` once the job has a hit and `cut_ok` is set, i.e. the reply may be cut right now."""
        with self._lock:
            self._waker, self._cut_ok = waker, cut_ok
            if self.has_hit() and cut_ok.is_set():
                waker.cancel()

    def detach(self) -> None:
        with self._lock:
            self._waker = self._cut_ok = None

    def settle(self, used: bool) -> None:
        """The turn's decision on a found hint: used, or late (it came after the reply stopped accepting it).

        Only the first call counts. Records the `associative_use` step once the lookup has also finished with a hit.
        """
        with self._lock:
            if self._use is None:
                self._use = StepOutcome.USED if used else StepOutcome.LATE
            self._record_use()

    def _record_use(self) -> None:
        """Caller holds the lock. One `associative_use` row per found lookup, once both facts are known."""
        if self._use_recorded or self._use is None or self._step is None or self._step[0] is not StepOutcome.FOUND:
            return
        self._use_recorded = True
        if steps_enabled():
            record_step(self._agent.config.user_id, StepKind.ASSOCIATIVE_USE, self._mode, self._use, 0)

    def _outcome(self, error: BaseException | None) -> tuple[StepOutcome, int | None]:
        """How the finished lookup counts as a step: a skip, no match, N found, an error or a cancellation."""
        if self.failed:
            return StepOutcome.ERROR, None
        if error is not None:
            return StepOutcome.CANCELLED, None
        suggestion, count = self._result
        if getattr(self._result, "searched", True) is False:
            return getattr(self._result, "skip", None) or StepOutcome.DECLINED, None
        return (StepOutcome.FOUND, count) if suggestion else (StepOutcome.NO_MATCH, 0)

    def _run(self) -> None:
        error: BaseException | None = None
        try:
            self._result = recall(
                self._agent, self._user_input, self._token, history=self._history, chat_id=self._chat_id,
            )
        except GenerationCancelled as exc:
            error = exc
            log_event(logger, logging.DEBUG, "associative.recall.cancelled")
        except Exception as exc:  # a failed lookup must never break the turn
            error = exc
            self.failed = True
            logger.error("associative.recall.failed", exc_info=True)
        finally:
            with self._lock:
                self.finished_at = perf_counter()
                outcome, count = self._outcome(error)
                self._step = (outcome, count)
                if steps_enabled():
                    record_step(
                        self._agent.config.user_id, StepKind.ASSOCIATIVE, self._mode, outcome,
                        (self.finished_at - self.started_at) * 1000, count, error if self.failed else None,
                    )
                self._record_use()
                self._done.set()
                if self._result[0] and self._waker is not None and self._cut_ok.is_set():
                    self._waker.cancel()


def _query_model(agent: "Agent") -> tuple[LLMProvider, str, bool]:
    """The provider, model and ZDR flag for query proposal: the configured small model, else the chat's own."""
    model = getattr(agent.config, "profile_associative_model", None)
    if isinstance(model, str) and model:
        provider = provider_of(model, agent.config.provider_name)
        return agent.provider_named(provider, "model profile: associative_query"), model, (
            provider == OPENROUTER and zdr_required(agent.config.require_zdr, ASSOC.zdr)
        )
    query_model = platform_overrides.effective_model("associative_query", ASSOC.query_model)
    if query_model is None:
        return agent.provider, agent.config.models.chat, agent.zdr_required
    if is_claude_subscription(query_model):  # ZDR is an OpenRouter filter; it never applies here
        return agent.claude_provider("associative_memory.query_model"), query_model, False
    zdr = zdr_required(agent.config.require_zdr, ASSOC.zdr)
    api_key = get_secret(ASSOC.api_key).strip()
    if not api_key:
        raise RuntimeError(f"associative query model needs the env var {ASSOC.api_key} to be set")
    return observed(OpenRouterProvider(api_key=api_key)), query_model, zdr


def _propose_query(
    agent: "Agent", user_input: str, cancellation: CancellationToken | None = None,
    history: list[dict] | None = None, verdict: list[StepOutcome] | None = None,
) -> Optional[str]:
    """Ask the memory subagent (trimmed context) for a search query, or None when no lookup is needed.

    When `verdict` is a list and there is no query, it receives DECLINED (NONE or empty) or DISCARDED (unusable output).
    """
    recent = [
        m for m in (agent.messages[1:] if history is None else history)
        if m.get("role") in ("user", "assistant") and _text(m.get("content"))
    ][-ASSOC.context_messages:] if ASSOC.context_messages else []
    messages = [{"role": "system", "content": _SYSTEM_PROMPT}, {"role": "user", "content": _transcript(recent, user_input)}]
    provider, model, zdr = _query_model(agent)
    # streamed to stay reliable on models whose non-streaming content can come back empty (e.g. R1)
    text = ""
    with calls_as(agent.config.user_id, CallFunction.ASSOCIATIVE):
        started = provider.invoke(
            messages, model, stream=True, reasoning=False, tools=None,
            cancellation=cancellation,
            zdr=zdr,
        )
    with closing(started) as chunks:
        for chunk in chunks:
            if isinstance(chunk, tuple) and chunk[0] == "content":
                text += chunk[1]
            elif isinstance(chunk, dict):
                text = chunk.get("response") or text
    query, skip = _classify_query(text)
    if verdict is not None and skip is not None:
        verdict.append(skip)
    return query


def _classify_query(text: str) -> tuple[Optional[str], Optional[StepOutcome]]:
    """`(query, None)`, or `(None, DECLINED)` for NONE and `(None, DISCARDED)` for output that is not a keyword query."""
    text = text.strip()
    if not text or _NONE.match(text):
        return None, StepOutcome.DECLINED
    line = text.splitlines()[0].strip().strip('"').strip()
    if not line or len(line.split()) > _QUERY_MAX_WORDS or _NOT_A_QUERY.search(line):
        log_event(logger, logging.INFO, "associative.query.discarded")
        return None, StepOutcome.DISCARDED
    return line, None


def _clean_query(text: str) -> Optional[str]:
    """The proposed query, or None for NONE and for output that is not a keyword query (an answer, markdown, a command)."""
    return _classify_query(text)[0]


def _text(content: object) -> str:
    """The text of a message: a string, or the text parts of a multimodal list."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(part.get("text", "") for part in content if isinstance(part, dict) and part.get("type") == "text")
    return ""


def _transcript(recent: list[dict], user_input: str) -> str:
    """The recent conversation and the latest message as one block of quoted data for the query model."""
    def cut(text: str) -> str:
        text = " ".join(text.split())
        return text if len(text) <= _TRANSCRIPT_MESSAGE_CHARS else text[:_TRANSCRIPT_MESSAGE_CHARS] + " [...]"
    lines = [f"{m['role'].upper()}: {cut(_text(m.get('content')))}" for m in recent]
    return (
        "<transcript>\n" + ("\n".join(lines) if lines else "(no earlier messages)") + "\n</transcript>\n"
        f"<latest_user_message>\n{cut(user_input)}\n</latest_user_message>\n"
        "Search query or NONE:"
    )


def _fragment(text: str, limit: int = _FRAGMENT_LIMIT) -> str:
    """A single-line excerpt of at most `limit` characters, cut at a sentence end when possible."""
    return excerpt(text, limit)
