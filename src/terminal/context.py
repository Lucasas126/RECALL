"""The run a terminal tool is executing in: who is chatting, how to reach them, how to tell if they left.

ChatService binds a `RunContext` around each chat reply (in the worker thread that runs the tools). Code that
runs without one (dream sessions, scripts) is *unattended*: it can never ask a person for approval.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import json
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

from src.config.models import ApprovalMode
from src.providers.cancellation import CancellationToken


class RoundSteps:
    """The tool calls of the round in progress, in memory: name, arguments, result (bounded; safe across threads).

    The saved conversation only gets them when the round ends (the checkpoint), so the smart-mode reviewer reads them
    from here to see what the siblings of the call it is judging did. Cleared by the agent after each checkpoint.
    """

    MAX_STEPS = 12
    ARGS_CHARS = 400
    RESULT_CHARS = 400

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._steps: list[dict] = []

    def add(self, name: str, arguments: Any, result: Any) -> None:
        args = arguments if isinstance(arguments, str) else json.dumps(arguments, ensure_ascii=False, default=str)
        step = {"name": str(name), "arguments": args[: self.ARGS_CHARS], "result": str(result)[: self.RESULT_CHARS]}
        with self._lock:
            self._steps.append(step)
            del self._steps[: -self.MAX_STEPS]

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [dict(s) for s in self._steps]

    def clear(self) -> None:
        with self._lock:
            self._steps.clear()


@dataclass
class RunContext:
    user_id: str
    agent_id: str
    chat_id: str
    broker: Any  # ApprovalBroker
    emit: Callable[[str, dict], None]  # puts a ChatEvent of that kind (approval, approval_resolved) in the run's stream
    cancellation: CancellationToken | None = None
    # a person is attached and can answer an approval request; False unless the chat path says so explicitly
    interactive: bool = False
    tasks: Any = None  # TaskManager: what the `delegate` tools launch tasks through
    task_launches: int = 0  # tasks launched by this run (one parent turn), against max_launches_per_turn
    # a subagent task's run asks its PARENT chat (agent id, chat id) for approvals, so the cards appear where the user is
    approval_target: tuple[str, str] | None = None
    task: dict | None = None  # attribution of that run's approvals: {"id", "title", "kind" (ephemeral|agent), "worker"}
    # called with (backend name, folder relative to the backend's working folder) for each action a task's worker is
    # allowed to run; None outside tasks
    observe: Callable[[str, str], None] | None = None
    # where the approval/approval_resolved events go instead of `emit` (the task manager's events for the parent chat)
    approval_emit: Callable[[str, dict], None] | None = None
    # the chat's approval mode when the run started; `approval_mode_now` (when set) re-reads it at decision time, so a
    # change made during the run applies to the next action
    approval_mode: ApprovalMode = "normal"
    approval_mode_now: Callable[[], ApprovalMode] | None = None
    # called with True when the run starts waiting for an approval and False when it stops (pauses a task's timeout)
    approval_wait: Callable[[bool], None] | None = None
    # called before each approval request; returns a reason to DENY it without asking anyone (a task's approval cap)
    approval_gate: Callable[[], str | None] | None = None
    # writes narrow allow rules (a list of ApprovalRule) for an agent id to its configuration; raises when it cannot.
    # None where the chat service does not own the agent files: 'always for this agent' is then not offered
    learn_rules: Callable[[str, list], object] | None = None
    # returns a short explanation of an approval payload (or None); called off the tool thread after the card is out
    explain: Callable[[dict], str | None] | None = None
    # smart approval mode: decides an approval payload before its card (returns a src.terminal.reviewer.ReviewResult;
    # never raises, escalates on any failure); None where there is no reviewer
    review: Callable[[dict], Any] | None = None
    # the `permissions` tools' port (src/service/agent_permissions.AgentPermissions); None where the service does not
    # own the agent files, and then those tools refuse
    permissions: Any = None
    # the `reviewer` tools' port: an object with get(user_id) -> str and set(user_id, text) (the user's own reviewer
    # instructions); None where there is none, and then those tools refuse
    reviewer_prompt: Any = None
    # the `agents` tools' port (src/service/agent_admin.AgentAdmin); same rule
    agents: Any = None
    # the `automations` tools' port (src/service/automations.AutomationService); None where it is not available
    automations: Any = None
    # read-only: a queued web message of this chat would join the reply at its next safe boundary. A waiting tool that
    # opts in returns early when it is True; None where the reply does not take queued messages
    input_pending: Callable[[], bool] | None = None

    # the calls of the tool round in progress (filled by the agent as each call ends, cleared at each checkpoint)
    round_steps: RoundSteps = field(default_factory=RoundSteps)
    # how the tool call in progress was approved when it ran without a card (see TerminalSession.note_auto_approval);
    # the agent reads and clears it around each tool call and puts it on the action it emits
    auto_approval: dict | None = None
    # seconds the tool call in progress has spent waiting for an approval (a card or the smart reviewer); the broker and
    # the session add to it and the agent resets it before each call, so a tool's time can exclude the wait
    approval_wait_s: float = 0.0

    def mode(self) -> ApprovalMode:
        """The approval mode in force now."""
        return self.approval_mode_now() if self.approval_mode_now is not None else self.approval_mode


_current: ContextVar[RunContext | None] = ContextVar("recall_terminal_run", default=None)


def current_run() -> RunContext | None:
    return _current.get()


@contextmanager
def run_context(ctx: RunContext) -> Iterator[RunContext]:
    token = _current.set(ctx)
    try:
        yield ctx
    finally:
        _current.reset(token)
