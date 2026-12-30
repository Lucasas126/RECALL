"""Approval broker: a tool thread asks, a person answers (web card, Telegram button), the thread resumes.

`request()` emits an `approval` event through the run's event stream and BLOCKS the calling tool thread until
the owner resolves it, the timeout passes (deny), the chat run is cancelled/interrupted/discarded (deny) or the
service shuts down (deny). Only the chat's owner may resolve. Resolving twice is safe.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Literal
from uuid import uuid4

from src.observability.records import ApprovalKind, StepKind, StepOutcome
from src.observability.steps import record_step
from src.utils.i18n import InputError, UserMessageError
from src.utils.logger import get_logger
from src.utils.logjson import log_event

logger = get_logger("terminal")

Risk = Literal["dangerous", "manual"]
DECISION_LOG_SIZE = 50
SESSION_GRANTS_PER_CHAT = 500
_RESOLVED_KEEP = 500
_POLL_SECONDS = 0.2


class ApprovalNotFound(UserMessageError):
    """Unknown, expired or already closed approval id."""

    code = "unknown_approval"


class ApprovalForbidden(UserMessageError):
    """Someone other than the chat's owner tried to resolve an approval."""

    code = "approval_forbidden"


@dataclass
class Outcome:
    approved: bool
    reason: str  # 'approved' | 'denied by user' | 'timed out' | 'cancelled' | 'service shutdown'
    by_user: bool = False
    approval_id: str = ""  # the card that was answered; empty when nobody was asked (a cap, a shutdown)
    scope: str = ""  # what an approval was granted for: once | session | agent; deny for an answered refusal; "" when not asked
    note: str = ""  # a problem that cut an "always" short (the approval stays a one-time one): text for the user
    explanation: str = ""  # what the card said about the action when it was answered (reviewer's or the small model's words)

    @property
    def status(self) -> str:
        return "approved" if self.approved else "denied"


@dataclass
class Learn:
    """What 'approve for the session / always for this agent' remembers for one card.

    `signature` identifies the exact action for the session grant; `rules` are the narrow allow rules for 'agent'.
    `persist(rules)` writes them to the agent's configuration (raises when it cannot: the approval then stays a
    one-time one); `apply(rules)` adds them to the rule set of the running agent so its next call is not asked again.
    """

    signature: str
    rules: list = field(default_factory=list)  # list[ApprovalRule]
    persist: Callable[[list], None] | None = None
    apply: Callable[[list], None] | None = None


@dataclass
class Answer:
    """What `answer()` did: the status of the approval, the scope really granted and why a wider one was refused."""

    status: str  # approved | denied
    scope: str  # once | session | agent for an approval, deny for a refusal
    error: Exception | None = None


@dataclass
class _Pending:
    id: str
    user_id: str
    agent_id: str
    chat_id: str
    payload: dict
    run: Any
    event: threading.Event = field(default_factory=threading.Event)
    outcome: Outcome | None = None
    options: tuple[str, ...] = ("once",)
    learn: Learn | None = None
    answering: threading.Lock = field(default_factory=threading.Lock)


class ApprovalBroker:
    def __init__(
        self, timeout_seconds: float = 300.0, user_timeout: Callable[[str], float | None] | None = None,
        on_change: Callable[[str, str, str], None] | None = None,
    ):
        self.timeout_seconds = timeout_seconds
        self.on_change = on_change  # (user, agent, chat) when a card opens or closes: the chat lists' pending counts
        # the user's own card timeout in seconds (0 = never expires), or None to use `timeout_seconds`
        self.user_timeout = user_timeout
        self._lock = threading.Lock()
        self._pending: dict[str, _Pending] = {}
        self._closed_ids: dict[str, tuple[str, Outcome]] = {}  # id -> (user_id, outcome), bounded
        self._log: dict[str, deque] = {}
        self._session_grants: dict[tuple[str, str, str], dict[str, None]] = {}  # (user, agent, chat) -> signatures
        self._shutdown = False

    # ---------------------------------------------------------------- asking
    def request(
        self, user_id: str, agent_id: str, chat_id: str, run: Any, tool: str, command: str, cwd: str,
        reason: str, risk: Risk, *, backend: str = "", timeout_seconds: float | None = None, task: dict | None = None,
        options: tuple[str, ...] = ("once",), learn: Learn | None = None, explanation: str = "",
        denied_by_rule: bool = False, review_reason: str = "", backend_kind: str = "",
    ) -> Outcome:
        """Emit an approval event and block until it is decided; `run` has `.emit(kind, data)` and `.cancellation`.

        `agent_id`/`chat_id` are the chat that shows the card: for a subagent task's run, its PARENT chat, with `task`
        (id, title, kind, worker) attributing the request. `options` are the approve scopes the card offers (`once`,
        `session`, `agent`; `learn` carries what the last two remember). A run may route its events elsewhere (`approval_emit`) and
        be told while it waits (`approval_wait`), which a task uses to pause its wall-clock timeout.
        A given `explanation` (the smart-mode reviewer's) is on the card from the start and replaces the separate
        explainer; a `review_reason` says the reviewer FAILED to decide (the card shows it apart from any explanation);
        `denied_by_rule` flags a card asked although a rule denies the action (unrestricted mode).
        `backend_kind` (local, sandbox, machine; empty for a card that is not a terminal action) is the only thing about
        the backend that the wait's performance record keeps: never the backend's own name.
        """
        timeout = self._timeout_for(user_id) if timeout_seconds is None else timeout_seconds
        expires = timeout > 0  # 0: the card waits until it is answered, cancelled or the service stops
        gate = getattr(run, "approval_gate", None)
        if gate is not None and (refusal := gate()):  # e.g. a task past its approval cap: denied, nobody is asked
            return Outcome(False, refusal)
        approval_id = uuid4().hex[:12]
        now = time.time()
        payload = {
            "id": approval_id, "tool": tool, "command": command, "cwd": cwd, "reason": reason, "risk": risk,
            "timeout_seconds": int(timeout), "expires_at": (now + timeout) if expires else None, "chat_id": chat_id, "agent_id": agent_id,
            "backend": backend, "options": list(options),
        }
        if task:
            payload["task"] = dict(task)
        if explanation:
            payload["explanation"] = explanation
        if review_reason:
            payload["review_failed"] = True
            payload["review_reason"] = review_reason
        if denied_by_rule:
            payload["denied_by_rule"] = True
        item = _Pending(approval_id, user_id, agent_id, chat_id, payload, run, options=tuple(options), learn=learn)
        with self._lock:
            if self._shutdown:
                return Outcome(False, "service shutdown")
            self._pending[approval_id] = item
        if self.on_change is not None:
            self._notify(user_id, agent_id, chat_id)
        waiting = getattr(run, "approval_wait", None)
        if waiting is not None:
            _safe(waiting, True)
        waited_from = time.monotonic()
        try:
            try:
                _emitter(run)("approval", dict(payload))
            except Exception:  # an unreachable client is the same as nobody answering
                logger.error("terminal.approval.deliver_failed", exc_info=True)
            if not explanation:
                self._explain_async(item)
            deadline = (time.monotonic() + timeout) if expires else None
            cancellation = getattr(run, "cancellation", None)
            while not item.event.wait(_POLL_SECONDS):
                if cancellation is not None and _is_cancelled(cancellation):
                    self._close(item, Outcome(False, "cancelled"))
                elif deadline is not None and time.monotonic() >= deadline:
                    self._close(item, Outcome(False, "timed out"))
        finally:
            if waiting is not None:
                _safe(waiting, False)
        outcome = item.outcome or Outcome(False, "cancelled")
        _note_wait(run, user_id, backend_kind, outcome, time.monotonic() - waited_from)
        if not outcome.explanation:
            outcome.explanation = str(item.payload.get("explanation") or "")
        return outcome

    def _notify(self, user_id: str, agent_id: str, chat_id: str) -> None:
        try:
            self.on_change(user_id, agent_id, chat_id)
        except Exception:
            logger.error("terminal.approval.change_callback_failed", exc_info=True)

    def _timeout_for(self, user_id: str) -> float:
        """The card timeout for this user in seconds: their own choice (0 = never expires) or the installation default."""
        if self.user_timeout is not None:
            try:
                chosen = self.user_timeout(user_id)
            except Exception:  # an unreadable preference must not block or widen anything: the default applies
                logger.warning("terminal.approval.timeout_unreadable", exc_info=True)
                chosen = None
            if chosen is not None:
                return max(0.0, float(chosen))
        return self.timeout_seconds

    # ---------------------------------------------------------------- explaining
    def _explain_async(self, item: _Pending) -> None:
        """Ask the run's `explain` for a sentence about the card without delaying it; failures leave the card as it is."""
        explain = getattr(item.run, "explain", None)
        if explain is None:
            return
        snapshot = dict(item.payload)

        def work() -> None:
            try:
                text = explain(snapshot)
            except Exception:
                logger.warning("terminal.approval.explain_failed", exc_info=True)
                return
            text = " ".join(str(text or "").split())
            if not text:
                return
            with self._lock:
                if item.outcome is not None:  # answered meanwhile: nobody needs it
                    return
                item.payload["explanation"] = text
            try:
                _emitter(item.run)("approval_explanation", {"id": item.id, "text": text})
            except Exception:
                logger.error("terminal.approval.explanation_deliver_failed", exc_info=True)

        threading.Thread(target=work, name=f"approval-explain-{item.id}", daemon=True).start()

    # ---------------------------------------------------------------- answering
    def resolve(self, approval_id: str, user_id: str, decision: str, scope: str = "once") -> str:
        """The owner approves or denies; returns 'approved' or 'denied' (idempotent for a user's own answer)."""
        return self.answer(approval_id, user_id, decision, scope).status

    def answer(self, approval_id: str, user_id: str, decision: str, scope: str = "once") -> Answer:
        """Like `resolve`, with the scope: `once`, `session` (remember the exact action for this chat) or `agent`.

        A scope the card did not offer is an InputError. When writing the agent rule fails, the approval is granted
        for this one action only and the failure comes back in `Answer.error` (nothing is lost, nothing is widened).
        """
        if decision not in ("approve", "deny"):
            raise InputError("decision must be 'approve' or 'deny'")
        if scope not in ("once", "session", "agent"):
            raise InputError("scope must be 'once', 'session' or 'agent'")
        with self._lock:
            item = self._pending.get(approval_id)
            closed = self._closed_ids.get(approval_id)
        if item is None:
            if closed is None:
                raise ApprovalNotFound("unknown or expired approval: {approval_id}", approval_id=approval_id)
            owner, outcome = closed
            if owner != user_id:
                raise ApprovalForbidden("this approval belongs to another user")
            if not outcome.by_user:
                raise ApprovalNotFound("unknown or expired approval: {approval_id}", approval_id=approval_id)
            return Answer(outcome.status, outcome.scope)
        if item.user_id != user_id:
            raise ApprovalForbidden("this approval belongs to another user")
        if decision == "deny":
            outcome = Outcome(False, "denied by user", by_user=True, scope="deny")
            won = self._close(item, outcome)
            final = outcome if won else (item.outcome or outcome)
            return Answer(final.status, final.scope)
        if scope not in item.options:
            raise InputError("this approval does not offer the scope '{scope}'", scope=scope)
        error: Exception | None = None
        with item.answering:  # two answers at once must not both write a rule
            if item.outcome is not None:
                return Answer(item.outcome.status, item.outcome.scope)
            granted = scope
            if scope != "once" and item.learn is None:
                granted = "once"
            elif scope == "agent":
                learn = item.learn
                try:
                    if learn.persist is None:
                        raise RuntimeError("the agent's rules cannot be changed from here")
                    learn.persist(list(learn.rules))
                except Exception as exc:  # the approval stays a one-time one
                    log_event(logger, logging.WARNING, "terminal.approval.remember_failed", error_type=type(exc).__name__)
                    error, granted = exc, "once"
                else:
                    if learn.apply is not None:
                        _safe_apply(learn.apply, list(learn.rules))
            elif scope == "session":
                self._grant_session(item, item.learn.signature)
            outcome = Outcome(True, "approved", by_user=True, scope=granted)
            won = self._close(item, outcome)
        final = outcome if won else (item.outcome or outcome)
        return Answer(final.status, final.scope, error)

    # ---------------------------------------------------------------- session grants
    def _grant_session(self, item: _Pending, signature: str) -> None:
        with self._lock:
            grants = self._session_grants.setdefault((item.user_id, item.agent_id, item.chat_id), {})
            grants.pop(signature, None)
            grants[signature] = None
            while len(grants) > SESSION_GRANTS_PER_CHAT:
                grants.pop(next(iter(grants)))

    def session_allows(self, user_id: str, agent_id: str, chat_id: str, signature: str) -> bool:
        """True when the user approved exactly this action 'for this session' in this chat."""
        with self._lock:
            return signature in self._session_grants.get((user_id, agent_id, chat_id), ())

    def forget_chat(self, user_id: str, agent_id: str, chat_id: str) -> None:
        """The chat is gone: so are its session grants."""
        with self._lock:
            self._session_grants.pop((user_id, agent_id, chat_id), None)

    def _close(self, item: _Pending, outcome: Outcome) -> bool:
        with self._lock:
            if item.outcome is not None:
                return False
            outcome.approval_id = item.id
            item.outcome = outcome
            self._pending.pop(item.id, None)
            self._closed_ids[item.id] = (item.user_id, outcome)
            while len(self._closed_ids) > _RESOLVED_KEEP:
                self._closed_ids.pop(next(iter(self._closed_ids)))
            log = self._log.setdefault(item.user_id, deque(maxlen=DECISION_LOG_SIZE))
            log.append({
                "id": item.id, "ts": time.time(), "agent_id": item.agent_id, "chat_id": item.chat_id,
                "tool": item.payload["tool"], "backend": item.payload["backend"], "command": item.payload["command"][:500],
                "risk": item.payload["risk"], "decision": outcome.status, "reason": outcome.reason,
                "scope": outcome.scope,
            })
        try:  # tell every client before the tool thread resumes
            _emitter(item.run)("approval_resolved", {
                "id": item.id, "decision": outcome.status, "reason": outcome.reason, "scope": outcome.scope,
            })
        except Exception:
            logger.error("terminal.approval.resolution_deliver_failed", exc_info=True)
        item.event.set()
        if self.on_change is not None:
            self._notify(item.user_id, item.agent_id, item.chat_id)
        return True

    # ---------------------------------------------------------------- inspection
    def pending(self, user_id: str, agent_id: str, chat_id: str) -> list[dict]:
        with self._lock:
            return [dict(p.payload) for p in self._pending.values()
                    if p.user_id == user_id and p.agent_id == agent_id and p.chat_id == chat_id]

    def pending_counts(self, user_id: str, agent_id: str) -> dict[str, int]:
        """Approvals waiting per chat of this agent, in one pass (a chat list needs it for every chat)."""
        return self.pending_counts_all(user_id).get(agent_id, {})

    def pending_counts_all(self, user_id: str) -> dict[str, dict[str, int]]:
        """Approvals waiting per agent, then per chat, of the user, in one pass."""
        counts: dict[str, dict[str, int]] = {}
        with self._lock:
            for p in self._pending.values():
                if p.user_id == user_id:
                    per_chat = counts.setdefault(p.agent_id, {})
                    per_chat[p.chat_id] = per_chat.get(p.chat_id, 0) + 1
        return counts

    def pending_for_task(self, user_id: str, task_id: str) -> int:
        """How many approvals a subagent task is waiting on right now."""
        with self._lock:
            return sum(1 for p in self._pending.values()
                       if p.user_id == user_id and (p.payload.get("task") or {}).get("id") == task_id)

    def get(self, approval_id: str) -> dict | None:
        with self._lock:
            item = self._pending.get(approval_id)
            return dict(item.payload) if item else None

    def recent_decisions(self, user_id: str) -> list[dict]:
        with self._lock:
            return list(self._log.get(user_id, ()))

    def close(self) -> None:
        """Service shutdown: every waiting tool is denied."""
        with self._lock:
            self._shutdown = True
            items = list(self._pending.values())
        for item in items:
            self._close(item, Outcome(False, "service shutdown"))


class UnknownOutcomeReason(Exception):
    """Stands for a card that closed with a reason this recorder does not know (its text is never recorded)."""


_WAIT_OUTCOMES = {
    "denied by user": StepOutcome.DENIED, "timed out": StepOutcome.TIMED_OUT, "cancelled": StepOutcome.CANCELLED,
    "service shutdown": StepOutcome.SHUTDOWN,
}


def add_approval_wait(run: Any, seconds: float) -> None:
    """Add a wait to the run's tool-call accumulator, so the tool's own time can leave it out. Never raises."""
    try:
        run.approval_wait_s = float(run.approval_wait_s) + max(0.0, seconds)
    except (AttributeError, TypeError, ValueError):  # a run without the field (a stand-in): nothing to subtract from
        pass


def _note_wait(run: Any, user_id: str, backend_kind: str, outcome: Outcome, waited_s: float) -> None:
    """Record how long a card was open and how it ended (only a card that was asked; rule allows never get here)."""
    add_approval_wait(run, waited_s)
    result = StepOutcome.USER_APPROVED if outcome.approved else _WAIT_OUTCOMES.get(outcome.reason, StepOutcome.ERROR)
    record_step(user_id, StepKind.APPROVAL, backend_kind or ApprovalKind.INTERNAL.value, result, waited_s * 1000,
                error=UnknownOutcomeReason() if result is StepOutcome.ERROR else None)


def _emitter(run: Any):
    """Where a run's approval events go: its `approval_emit` (a task's parent chat) or its own stream."""
    return getattr(run, "approval_emit", None) or run.emit


def _safe_apply(callback, rules: list) -> None:
    try:
        callback(rules)
    except Exception:  # the rule is saved; the running agent picks it up with its next rebuild
        logger.error("terminal.approval.rules_apply_failed", exc_info=True)


def _safe(callback, value: bool) -> None:
    try:
        callback(value)
    except Exception:
        logger.error("terminal.approval.wait_callback_failed", exc_info=True)


def _is_cancelled(token: Any) -> bool:
    from src.providers.cancellation import GenerationCancelled

    try:
        token.raise_if_cancelled()
    except GenerationCancelled:
        return True
    return False
