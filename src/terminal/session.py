"""One agent's terminal: the backend, the approval policy and the audit trail around every action."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from src.config.models import AgentTerminalConfig, TerminalSettings
from src.providers.cancellation import GenerationCancelled
from src.terminal.audit import audit_writable, write_audit
from src.terminal.backends import Backend, LocalBackend, Result, SshBackend
from src.terminal.context import current_run
from src.terminal.observe import hint_folder, is_explicit_cwd, observed_folder
from src.terminal import powershell
from src.terminal.policy import Assessment, assess
from src.terminal.protected import ProtectedPaths, build_protected
from src.terminal.approvals import Learn, add_approval_wait
from src.terminal.rules import Action, ApprovalRule, Decision, RuleSet, action_signature, evaluate, offered_scopes, rule_key, rules_for_action
from src.observability.records import ApprovalKind, StepKind, StepOutcome
from src.observability.steps import record_step
from src.utils.logger import get_logger
from src.utils.logjson import log_event

logger = get_logger("terminal")
MAX_COMMAND_CHARS = 20_000


def _finished_event(result: Result) -> str:
    """The fixed log event for a command that ran: only how it ended, never what it printed."""
    if result.cancelled:
        return "terminal.command.cancelled"
    if result.timed_out:
        return "terminal.command.timed_out"
    return "terminal.command.succeeded" if result.exit_code == 0 else "terminal.command.failed"

# file tools that change files (kind `file_write`); `off` never lets them run unattended
WRITE_TOOLS = frozenset({"sandbox_write", "sandbox_patch"})
READ_TOOLS = frozenset({"sandbox_read", "sandbox_search", "send_file", "view_image"})
AUDIT_FAILED = "error: the action was not run because the terminal audit trail could not be written. Tell the user."

DENIED_HINT = "Do not retry this action; tell the user what you wanted to do and why, and let them decide."
PROTECTED_NOTICE = (
    "Denied: protected path: {why}. SSH keys, secrets files, .env files, login credentials, MCP credentials and process "
    "environments are off limits to agents on the local backend in every approval mode, and so is writing audit trails, "
    "user/agent/settings configuration files and known_hosts files. No one can approve access to them from here. "
    "Do not try another way to reach them (other tools, paths, globs, scripts). "
)


def tool_kind(tool: str) -> str:
    """The rule kind of a terminal tool: `terminal`, `file_read` (sandbox_read/search) or `file_write` (write/patch)."""
    return "file_write" if tool in WRITE_TOOLS else "file_read" if tool in READ_TOOLS else "terminal"


class ReviewFailed(Exception):
    """Stands for a reviewer that gave no decision, so its step has an error type to record (never any text)."""


@dataclass(frozen=True)
class Ruling:
    """The outcome of `decide`: whether to run, what to tell the model, the audit label and the rule that decided."""

    allowed: bool
    text: str
    label: str  # 'approved', 'auto:rule', 'denied:unattended', ... (the audit `decision`)
    decision: Decision | None = None  # None for the fixed floor and for the same-operation second step
    layer: str | None = None
    rule: str | None = None
    approval_id: str = ""
    scope: str = ""  # once | session | agent when the user approved, deny when the user was asked and refused, else ''
    explanation: str = ""  # the smart-mode reviewer's words, when it decided or escalated
    review_reason: str = ""  # why the reviewer FAILED to decide (no key, timeout...): never mixed into `explanation`


class TerminalSession:
    """Runs commands through a backend after the approval policy allowed them.

    `unattended` forces the no-client behaviour (dream sessions); otherwise the active chat run decides: no
    run context, or one flagged non-interactive, is unattended too.
    """

    def __init__(
        self, backend: Backend, config: AgentTerminalConfig, settings: TerminalSettings, *,
        user_id: str, agent_id: str, name: str, audit_file: Path | None = None, unattended: bool = False,
        local: bool | None = None, rules: RuleSet | None = None, kind: str | None = None,
        rules_provider: Callable[[], RuleSet] | None = None,
    ):
        self.backend = backend
        self.name = name  # the key in the user's terminal_backends
        self.config = config
        self.policy = config.backends[name]  # this backend's workdir and approval mode
        self.settings = settings
        self.user_id = user_id
        self.agent_id = agent_id
        self.audit_file = audit_file
        self.unattended = unattended
        # the protected-path rules apply to the local backend only (ssh backends are other machines)
        self.local = isinstance(backend, LocalBackend) if local is None else local
        # the approval rules (installation, user and agent layers); none = the legacy per-backend mode alone
        self._rules = rules if rules is not None else RuleSet()
        # returns the current rule set (it keeps the last good one when the files cannot be read); none = `rules` is fixed
        self._rules_provider = rules_provider
        self._learned: tuple[ApprovalRule, ...] = ()  # learned rules not yet seen in a reloaded rule set
        self._learned_base: RuleSet | None = None
        self.kind = kind or ("local" if self.local else "machine")  # sandbox | machine | local

    @property
    def rules(self) -> RuleSet:
        """The approval rules in force now: the provider's current set (when there is one) plus rules learned since."""
        if self._rules_provider is None:
            return self._rules
        fresh = self._rules_provider()
        learned, base = self._learned, self._learned_base
        if learned and fresh is not base:  # the files were reloaded after the rules were persisted: they hold them now
            self._learned, self._learned_base = (), None
            learned = ()
        return self._with_learned(fresh, learned)

    @rules.setter
    def rules(self, value: RuleSet) -> None:
        self._rules = value

    @staticmethod
    def _with_learned(current: RuleSet, learned: tuple[ApprovalRule, ...]) -> RuleSet:
        known = {rule_key(rule) for rule in current.layer("agent").rules}
        for rule in learned:
            if rule_key(rule) not in known:
                current = current.with_rule("agent", rule)
                known.add(rule_key(rule))
        return current

    def add_rules(self, rules: list[ApprovalRule]) -> None:
        """Append rules to the agent layer of the running rule set (a learned 'always for this agent'); skips duplicates."""
        if self._rules_provider is None:
            self._rules = self._with_learned(self._rules, tuple(rules))  # one assignment: a concurrent decision sees the old or the new set
            return
        base = self._rules_provider()
        known = {rule_key(rule) for rule in self._learned}
        added = tuple(rule for rule in rules if rule_key(rule) not in known)
        self._learned_base = base
        self._learned = (*self._learned, *added)

    # ------------------------------------------------------------------ protected paths
    def protected(self) -> ProtectedPaths | None:
        """The protected set right now (recomputed on every call), or None on a backend that is not local."""
        return build_protected(self.settings.protected_paths) if self.local else None

    def local_cwd(self, cwd: str | None = None) -> str:
        """The directory a local command really runs in (mirrors LocalBackend.run)."""
        base = Path(self.workdir).expanduser()
        target = Path(cwd).expanduser() if cwd and cwd != "~/workspace" else base
        return str(target if target.is_absolute() else base / target)

    @property
    def workdir(self) -> str:
        return self.policy.workdir

    # ------------------------------------------------------------------ limits
    @property
    def output_limit(self) -> int:
        return min(self.config.max_output_chars, self.settings.max_output_chars)

    def timeout_for(self, requested: int | float | None) -> float:
        default = min(self.config.timeout_for_backend(self.name), self.settings.max_timeout_seconds)
        if requested is None:
            return float(default)
        try:
            value = float(requested)
        except (TypeError, ValueError):
            return float(default)
        return float(max(1.0, min(value, self.settings.max_timeout_seconds)))

    # ------------------------------------------------------------------ policy
    def decide(
        self, tool: str, display: str, assessment: Assessment, cwd: str, detail: str = "", *, command: str = "",
        path: str = "", shell: str = "bash",
    ) -> Ruling:
        """Allow, ask or deny one action: the fixed floor first, then the approval rules (see `src.terminal.rules`)."""
        if assessment.level == "protected":  # before every rule and before the unattended handling
            text = PROTECTED_NOTICE.format(why=assessment.reason or "keys and secrets") + DENIED_HINT
            return Ruling(False, text, "denied:protected", None, "floor", "protected")
        if assessment.level == "hardline":
            why = assessment.reason or "matches the hardline blocklist"
            return Ruling(False, (
                f"Blocked: this action ({why}) is on the hardline blocklist and can never run on this backend, "
                f"whatever the approval mode. {DENIED_HINT}"
            ), "hardline", None, "floor", "hardline")
        run = current_run()
        dangerous = assessment.level == "dangerous"
        attended = not self.unattended and run is not None and run.interactive
        mode = run.mode() if run is not None else "normal"
        kind = tool_kind(tool)
        action = Action(
            kind, command if kind == "terminal" else "", path, self.name, self.kind, dangerous, assessment.reason, shell,
        )
        # unrestricted never asks: it needs the verdict as if somebody could answer, to tell `ask` (runs) from `deny`
        decision = evaluate(self.rules, action, attended=attended or mode == "unrestricted")
        if mode == "manual" and decision.verdict == "allow":  # nothing runs on its own: the rule's allow becomes a card
            decision = Decision("ask", decision.layer, decision.rule, decision.source, "this chat's approval mode is manual")
            if not attended:
                decision = Decision("deny", decision.layer, decision.rule, "unattended", decision.reason, asked="ask")
        if decision.verdict == "allow":
            label = "auto:rule" if decision.source == "rule" else "auto:default"
            return Ruling(True, "", label, decision, decision.layer, decision.rule)
        denied_by_rule = False
        if mode == "unrestricted":
            if decision.verdict == "ask":
                return Ruling(True, "", "auto:unrestricted", decision, decision.layer, decision.rule)
            if decision.source == "rule" and attended:  # ask even so: the user wrote that rule, so they see it overridden
                denied_by_rule = True
        # smart: where a card would appear (an `ask`, or an `ask` that became a deny because nobody is attached)
        review = mode == "smart" and (decision.verdict == "ask" or decision.source == "unattended")
        if decision.verdict == "deny" and not denied_by_rule and not review:
            return Ruling(False, self._denial(decision, assessment), "denied:unattended" if decision.source == "unattended" else "denied:rule",
                          decision, decision.layer, decision.rule)
        risk = "dangerous" if dangerous else "manual"
        # a subagent task's run is answered in its parent's chat, attributed to the task
        target_agent, target_chat = run.approval_target or (self.agent_id, run.chat_id)
        signature = action_signature(action)
        grants = getattr(run.broker, "session_allows", None)
        if not dangerous and not denied_by_rule and grants is not None and grants(self.user_id, target_agent, target_chat, signature):
            return Ruling(True, "", "approved:session", decision, decision.layer, decision.rule, scope="session")
        # a rule's reason says which rule asked; the policy's reason says why the action is dangerous
        if denied_by_rule:
            reason = f"explicitly denied by {decision.rule or 'the rules'}; asking because this chat is unrestricted"
        else:
            reason = decision.reason + (f"; {assessment.reason}" if dangerous and assessment.reason else "")
        shown = display + (f"\n{detail}" if detail else "")
        explanation = ""
        review_reason = ""
        if review:
            result = self._timed_review(run, {
                "tool": tool, "command": shown, "cwd": cwd, "reason": reason, "risk": risk, "backend": self.name,
                "agent_id": target_agent, "chat_id": target_chat, **({"task": dict(run.task)} if run.task else {}),
                "round_steps": run.round_steps.snapshot(),
            })
            if result is not None and getattr(result, "approved", False):
                return Ruling(True, "", "approved:reviewer", decision, decision.layer, decision.rule,
                              explanation=str(getattr(result, "explanation", "") or ""))
            if result is not None:  # a model explanation stays an explanation; a failure (no key, timeout...) has its own reason
                explanation = str(getattr(result, "explanation", "") or "")
                review_reason = "" if explanation else str(getattr(result, "reason", "") or "")
            if not attended:  # the reviewer could not approve and nobody can be asked
                return Ruling(False, self._denial(decision, assessment), "denied:unattended", decision, decision.layer,
                              decision.rule, explanation=explanation, review_reason=review_reason)
        options, learn = self._offer(run, action, decision, signature, mode)
        if denied_by_rule:
            options, learn = ("once",), None
        outcome = run.broker.request(
            self.user_id, target_agent, target_chat, run, tool, shown, cwd, reason, risk, backend=self.name, task=run.task,
            backend_kind=self.kind, **({"options": options, "learn": learn} if learn else {}),
            **({"explanation": explanation} if explanation else {}), **({"review_reason": review_reason} if review_reason else {}),
            **({"denied_by_rule": True} if denied_by_rule else {}),
        )
        approval_id = getattr(outcome, "approval_id", "") or ""
        if outcome.reason == "cancelled" and run.cancellation is not None:
            run.cancellation.raise_if_cancelled()  # the user interrupted: end the turn, not just this tool
        if outcome.approved:
            return Ruling(True, "", "approved:unrestricted-deny-card" if denied_by_rule else "approved", decision, decision.layer,
                          decision.rule, approval_id, getattr(outcome, "scope", "") or "once",
                          str(getattr(outcome, "explanation", "") or explanation), review_reason)
        return Ruling(
            False, f"Denied: the user did not approve this action ({outcome.reason}). {DENIED_HINT}",
            f"denied:{outcome.reason}", decision, decision.layer, decision.rule, approval_id, "deny", explanation, review_reason,
        )

    def _timed_review(self, run, payload: dict):
        """`_review`, recorded as an approval step of kind `reviewer` (approved, escalated or error); the model call counts
        as approval wait, not as the tool's own time. Nothing is recorded where the run has no reviewer."""
        if run.review is None:
            return None
        started = time.monotonic()
        outcome = StepOutcome.CANCELLED
        try:
            result = self._review(run, payload)
            if result is None or getattr(result, "reason", ""):  # broke its contract, or escalated without a decision
                outcome = StepOutcome.ERROR
            else:
                outcome = StepOutcome.APPROVED if getattr(result, "approved", False) else StepOutcome.ESCALATED
            return result
        finally:
            waited = time.monotonic() - started
            add_approval_wait(run, waited)
            record_step(self.user_id, StepKind.APPROVAL, ApprovalKind.REVIEWER.value, outcome, waited * 1000,
                        error=ReviewFailed() if outcome is StepOutcome.ERROR else None)

    @staticmethod
    def _review(run, payload: dict):
        """The smart-mode reviewer's verdict on an action that would need a card; None when the run has no reviewer.

        The reviewer's contract is to never raise; a break of it escalates (the user is asked) and is logged.
        """
        if run.review is None:
            return None
        try:
            result = run.review(payload)
        except GenerationCancelled:
            raise
        except Exception:
            logger.error("terminal.review.broken", exc_info=True)
            return None
        if run.cancellation is not None:
            run.cancellation.raise_if_cancelled()
        verdict = getattr(result, "verdict", None)
        event = {"approve": "terminal.review.approve", "escalate": "terminal.review.escalate"}.get(verdict, "terminal.review.unknown")
        log_event(logger, logging.INFO, event, attempt=getattr(result, "attempts", None))
        return result

    def _offer(self, run, action: Action, decision: Decision, signature: str, mode: str = "normal") -> tuple[tuple[str, ...], Learn | None]:
        """The approve scopes the card offers and what they remember. Only a plain chat run offers more than `once`
        (a subagent task asks in its parent's chat and is never remembered); `agent` needs the service's writer."""
        if run.task is not None or getattr(run, "approval_target", None) is not None:
            return ("once",), None
        scopes = offered_scopes(self.rules, action, decision=decision)
        if mode == "manual":  # a learned allow rule would never take effect in this mode
            scopes = tuple(scope for scope in scopes if scope != "agent")
        writer = getattr(run, "learn_rules", None)
        if "agent" in scopes and writer is None:
            scopes = tuple(scope for scope in scopes if scope != "agent")
        if len(scopes) == 1:
            return scopes, None
        rules = rules_for_action(action) if "agent" in scopes else []
        agent_id = self.agent_id
        persist = (lambda learned: writer(agent_id, learned)) if "agent" in scopes else None
        return scopes, Learn(signature, rules, persist, self.add_rules)

    @staticmethod
    def _denial(decision: Decision, assessment: Assessment) -> str:
        """The text for the model when a rule denies, or when an `ask` became a denial because nobody can answer."""
        if decision.source != "unattended":
            return f"Denied: {decision.reason}. {DENIED_HINT}"
        return f"Denied: this action needs approval ({decision.reason}) and nobody is attached to approve it. {DENIED_HINT}"

    @staticmethod
    def approval_info(decision: str, ruling: Ruling | None = None) -> dict | None:
        """How an action was approved, for the UI: {kind, rule?, explanation?, scope?}. Without a card: reviewer, rule, default...;
        `user` when the user answered a card (with the card's explanation and what they granted: once, session or agent).
        None for the second step of an operation already authorized."""
        if decision in ("approved", "approved:unrestricted-deny-card"):
            info = {"kind": "user", "scope": (ruling.scope if ruling is not None and ruling.scope else "once")}
            if ruling is not None and ruling.explanation:
                info["explanation"] = ruling.explanation
            return info
        if decision == "approved:session":
            return {"kind": "user", "scope": "session"}
        kinds = {"approved:reviewer": "reviewer", "auto:unrestricted": "unrestricted", "auto:rule": "rule",
                 "auto:default": "default"}
        kind = kinds.get(decision)
        if kind is None:
            return None
        info: dict = {"kind": kind}
        if kind in ("rule", "default") and ruling is not None:
            by = ruling.rule or ""
            if by:
                info["rule"] = by
        if kind == "reviewer" and ruling is not None and ruling.explanation:
            info["explanation"] = ruling.explanation
        return info

    def approval_note(self, decision: str, ruling: Ruling | None = None) -> str:
        """One short line for the model: how a command that ran was authorized (so it knows whether the user saw it)."""
        if decision == "approved:session":
            return "[approved by the user earlier in this session]"
        if decision == "approved:reviewer":
            return "[approved by the reviewer]"
        if decision == "approved:unrestricted-deny-card":
            return "[approved by the user although a rule denied it]"
        if decision == "auto:unrestricted":
            return "[ran without approval: unrestricted mode]"
        if decision.startswith("approved"):
            return "[approved by the user]"
        if decision in ("auto:rule", "auto:default"):
            by = ruling.rule if ruling is not None and ruling.rule else (ruling.layer + " default" if ruling and ruling.layer else "approval rules")
            return f"[ran without approval: allowed by {by}]"
        return ""

    # ------------------------------------------------------------------ execution
    def authorize(
        self, tool: str, display: str, command: str, *, cwd: str | None = None, assessment: Assessment | None = None,
        preapproved: bool = False, detail: str = "", path: str = "", shell: str = "bash",
    ) -> tuple[tuple[str, Ruling, Assessment, str] | None, str | None]:
        """The checks before anything runs: validation, the fixed floor, the approval rules and the audit file.

        Returns ((cwd, ruling, assessment, decision), None) when the action may run, else (None, text for the model).
        With `shell="powershell"` `command` is the PowerShell SCRIPT as written: it is what is assessed, matched by the
        rules, shown on the card and audited (the base64 of `-EncodedCommand` is built only in `run`).
        Refusals are audited here; the caller audits the run itself.
        """
        cwd = cwd or self.workdir
        if "\x00" in command or "\x00" in display:
            self._audit(tool, display.replace("\x00", "\\0"), cwd, "denied:invalid", None, 0.0)
            return None, "error: the action contains a NUL byte"
        if len(command) > MAX_COMMAND_CHARS:
            self._audit(tool, display, cwd, "denied:invalid", None, 0.0)
            return None, f"error: command is longer than {MAX_COMMAND_CHARS} characters; use sandbox_write for large content"
        if shell == "powershell" and (too_long := powershell.check_size(command, cwd)):
            self._audit(tool, display, cwd, "denied:invalid", None, 0.0, shell=shell)
            return None, too_long
        check = powershell.assess_script if shell == "powershell" else assess
        verdict = assessment or check(
            command, None, self.protected(), self.local_cwd(powershell.bash_cwd(cwd)) if self.local else None,
        )
        try:
            if preapproved and verdict.level != "protected":  # the second step of an operation whose first step was already authorized
                ruling = Ruling(True, "", "approved:same-operation")
            else:
                ruling = self.decide(tool, display, verdict, cwd, detail, command=command, path=path, shell=shell)
        except GenerationCancelled:
            self._audit(tool, display, cwd, "cancelled", None, 0.0, verdict=verdict.level, shell=shell)
            raise
        decision = ruling.label
        if not ruling.allowed:
            self._audit(tool, display, cwd, decision, None, 0.0, verdict=verdict.level, ruling=ruling, shell=shell)
            log_event(logger, logging.INFO, "terminal.command.not_run", user_id=self.user_id)
            return None, ruling.text
        if not audit_writable(self.audit_file):  # fail closed: nothing runs that cannot be recorded
            log_event(logger, logging.ERROR, "terminal.audit.refused_run", user_id=self.user_id)
            return None, AUDIT_FAILED
        info = self.approval_info(decision, ruling)
        if info is not None and (run := current_run()) is not None and run.auto_approval is None:
            run.auto_approval = info  # the first approval of a tool call is the one shown
        self._observe(tool, cwd, path)
        return (cwd, ruling, verdict, decision), None

    def _observe(self, tool: str, cwd: str, path: str) -> None:
        """Tell the task running this call which folder it works in (structured cwd or file path only)."""
        run = current_run()
        if run is None or run.task is None or run.observe is None:
            return
        folder = observed_folder(self.workdir, tool, cwd, path, ssh=isinstance(self.backend, SshBackend))
        if folder is not None:
            run.observe(self.name, folder)

    def signal(self, tool: str, *, cwd: str | None = None, path: str = "", command: str = "", ok: bool = True, ran: bool = True, shell: str = "bash") -> None:
        """Tell the task what an action that RAN says about where the work is (see task_git.SIGNALS). A failed edit or command is never an edit or a hint; an explicit folder counts once the command ran.

        A successful file write or patch is an `edit` of the folder of its path; an explicit working folder is a `cwd`; a
        literal `cd` / `git -C` at the start of a Bash command that succeeded is a `hint`. The command text is read here
        and never kept: only the folder goes on.
        """
        run = current_run()
        if run is None or run.task is None or run.observe is None or not ran:
            return
        ssh = isinstance(self.backend, SshBackend)
        if tool in ("sandbox_write", "sandbox_patch"):
            kinds = [("edit", observed_folder(self.workdir, tool, None, path, ssh=ssh))] if ok else []
        else:
            kinds = []
            if is_explicit_cwd(cwd):
                kinds.append(("cwd", observed_folder(self.workdir, tool, cwd, "", ssh=ssh)))
            if ok and shell == "bash" and command:
                kinds.append(("hint", hint_folder(self.workdir, cwd, command, ssh=ssh)))
        for kind, folder in kinds:
            if folder is not None:
                run.observe(self.name, folder, kind)

    def run(
        self, tool: str, display: str, command: str, *, cwd: str | None = None, timeout: int | float | None = None,
        stdin: bytes | str | None = None, assessment: Assessment | None = None, preapproved: bool = False,
        detail: str = "", path: str = "", shell: str = "bash",
    ) -> tuple[Result | None, str | None]:
        """Authorize and execute; returns (result, None) or (None, denial text for the model).

        `detail` is extra text for the approval card only (a preview of what a file tool will write); it is not audited.
        `path` is the resolved target of a file tool, for the `path` match of the approval rules.
        `shell="powershell"`: `command` is a PowerShell script; the backend gets `powershell.exe -EncodedCommand ...` and the
        CLIXML noise is removed from the output. Everything before the backend (policy, rules, card, audit) sees the script.
        """
        allowed, denial = self.authorize(
            tool, display, command, cwd=cwd, assessment=assessment, preapproved=preapproved, detail=detail, path=path,
            shell=shell,
        )
        if denial is not None:
            return None, denial
        requested = cwd  # what the model asked for: the folder `authorize` fills in for a call without one is not a statement
        cwd, ruling, verdict, decision = allowed
        started = time.monotonic()
        if shell == "powershell":
            result = self.backend.run(powershell.wire_command(command, cwd), powershell.bash_cwd(cwd),
                                      self.timeout_for(timeout), stdin)
            result.stderr, result.stdout = powershell.strip_clixml(result.stderr), powershell.strip_clixml(result.stdout)
        else:
            result = self.backend.run(command, cwd, self.timeout_for(timeout), stdin)
        elapsed = time.monotonic() - started
        if tool == "terminal":  # an executed call; a command that failed or timed out says nothing about where the work is
            self.signal(tool, cwd=requested, command=command, shell=shell, ran=result.exit_code is not None and not result.cancelled,
                        ok=result.exit_code == 0 and not result.timed_out and not result.cancelled)
        result.approval = self.approval_note(decision, ruling)
        self._audit(tool, display, cwd, decision, result.exit_code, elapsed, timed_out=result.timed_out, verdict=verdict.level,
                    ruling=ruling, cancelled=result.cancelled, shell=shell)
        log_event(logger, logging.INFO, _finished_event(result), user_id=self.user_id, duration_ms=int(elapsed * 1000))
        if result.cancelled:  # the user pressed Stop: the command was killed; end the turn, not just this tool
            current = current_run()
            token = current.cancellation if current is not None else None
            if token is not None:
                token.raise_if_cancelled()
            raise GenerationCancelled("generation interrupted by user")
        return result, None

    def _audit(self, tool: str, command: str, cwd: str, decision: str, exit_code: int | None, elapsed: float,
               *, timed_out: bool = False, verdict: str | None = None, ruling: Ruling | None = None,
               cancelled: bool = False, shell: str = "bash") -> bool:
        extra: dict = {"verdict": verdict} if verdict else {}
        if shell != "bash":
            extra["shell"] = shell
        if cancelled:
            extra["cancelled"] = True
        if ruling is not None:  # which layer and rule decided, what they said, and the approval card that was answered
            if ruling.layer:
                extra["layer"] = ruling.layer
            if ruling.rule:
                extra["rule"] = ruling.rule
            if ruling.decision is not None:
                extra["rule_verdict"] = ruling.decision.verdict
            elif ruling.layer == "floor":
                extra["rule_verdict"] = "deny"
            if ruling.approval_id:
                extra["approval_id"] = ruling.approval_id
            if ruling.scope:
                extra["scope"] = ruling.scope
            if ruling.explanation:
                extra["explanation"] = ruling.explanation
            if ruling.review_reason:
                extra["review_failed"] = ruling.review_reason
        return write_audit(
            self.audit_file, user=self.user_id, agent=self.agent_id, backend=self.name,
            tool=tool, command=command, cwd=cwd, decision=decision, exit_code=exit_code,
            duration_ms=int(elapsed * 1000), timed_out=timed_out, **extra,
        )

    def audit_refusal(self, tool: str, display: str, reason: str) -> None:
        """Record an action refused before it reached `run` (an invalid path, for instance)."""
        self._audit(tool, display, self.workdir, "denied:invalid", None, 0.0)
        log_event(logger, logging.INFO, "terminal.command.refused", user_id=self.user_id)
