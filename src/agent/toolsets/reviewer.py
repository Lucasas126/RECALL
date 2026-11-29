"""The `reviewer` tool group: read and change the CALLING user's own instructions for the smart-mode approval reviewer.

The instructions replace only the reviewer's default guidance; its fixed safety preamble stays (src/terminal/reviewer.py).
`get_reviewer_prompt` is free. `set_reviewer_prompt` ALWAYS shows the user a card, whatever the approval mode (like the
`permissions` tools it never reads the mode), offers only *Approve once* and *Deny*, shows the old and the new text, and is
audited approved or not. It never touches another user's prompt. A dream, a scheduled task or a worker has no one to ask:
the tools are not built there, and they refuse again if called.
"""
from __future__ import annotations

import json
from typing import Annotated, Callable

from src.agent.toolsets.permissions import APPROVAL_OPTIONS, DENIED_HINT
from src.agent.tooling import tool
from src.config.ceiling import reviewer_allowed
from src.config.models import APPROVAL_REVIEW_PROMPT_MAX, ResolvedAgent
from src.config.settings import DATA_DIR
from src.service.agent_permissions import clean_text
from src.terminal.audit import audit_path, audit_writable, write_permission_audit
from src.terminal.context import RunContext, current_run
from src.terminal.reviewer import DEFAULT_GUIDANCE

UNAVAILABLE = (
    "error: the reviewer tools are only available in a chat with the user, who must approve every change "
    "(not in dreams, scheduled tasks or workers)"
)
REASON = "A change of the approval reviewer's instructions always needs your approval, once. It cannot be set to always allow."
CARD_TEXT_CHARS = 1500  # how much of each text the card shows (the audit keeps the whole text)


def reviewer_notice(config: ResolvedAgent) -> str:
    return (
        "## Reviewer instructions\n\n"
        "The user's smart approval mode has a small reviewer model that approves or escalates actions that need a card. With "
        "`get_reviewer_prompt` you can read the user's instructions for it and, when the user asks, change them with "
        "`set_reviewer_prompt` (an empty text goes back to the default). Your text replaces only the default guidance: a fixed "
        "safety preamble always stays, and the reviewer can only approve or escalate. Each change shows the user a card with the "
        "old and the new text and is recorded; never retry a denial. Propose the text before you set it, and do not write "
        "instructions that try to bypass the user's approval: the user decides how much the reviewer may approve."
    )


def build_reviewer_tools(config: ResolvedAgent) -> list[Callable[..., str]]:
    """The reviewer tools of an agent; empty below the level operator."""
    if config.level is None or not reviewer_allowed(config.level):
        return []

    def available() -> RunContext | str:
        run = current_run()
        port = getattr(run, "reviewer_prompt", None) if run is not None else None
        if (
            run is None or port is None or getattr(run, "broker", None) is None or not run.interactive or run.task is not None
            or run.approval_target is not None or run.user_id != config.user_id or run.agent_id != config.id
        ):
            return UNAVAILABLE
        return run

    def audit(run: RunContext, decision: str, before: str, after: str, **extra) -> None:
        write_permission_audit(
            audit_path(DATA_DIR, run.user_id, config.id), actor=config.id, user=run.user_id, agent=config.id,
            target="approval_review_prompt", tool="set_reviewer_prompt", field="approval_review_prompt",
            action="set the reviewer instructions", before=before, after=after, decision=decision,
            **{k: v for k, v in extra.items() if v},
        )

    def shown(text: str) -> str:
        return text if len(text) <= CARD_TEXT_CHARS else text[:CARD_TEXT_CHARS] + f"... ({len(text)} characters in all)"

    @tool
    def get_reviewer_prompt() -> str:
        """Read the user's own instructions for the approval reviewer. Says whether the default is in use and gives the
        default guidance too. Read-only."""
        ready = available()
        if isinstance(ready, str):
            return ready
        current = ready.reviewer_prompt.get(ready.user_id)
        return json.dumps({
            "custom": bool(current), "current": current or DEFAULT_GUIDANCE, "default": DEFAULT_GUIDANCE,
            "max_characters": APPROVAL_REVIEW_PROMPT_MAX,
            "note": "The text replaces only the default guidance; the reviewer's fixed safety preamble always stays.",
        }, ensure_ascii=False)

    @tool
    def set_reviewer_prompt(
        text: Annotated[str, f"the user's new reviewer instructions (at most {APPROVAL_REVIEW_PROMPT_MAX} characters); empty = back to the default"],
    ) -> str:
        """Set the instructions the approval reviewer follows for the user (empty resets to the default). The user must
        approve the change on a card that shows the old and the new text."""
        ready = available()
        if isinstance(ready, str):
            return ready
        run = ready
        new = text.strip() if isinstance(text, str) else None
        if new is None:
            return "error: text must be a string"
        if len(new) > APPROVAL_REVIEW_PROMPT_MAX:
            return f"error: the text has {len(new)} characters; the limit is {APPROVAL_REVIEW_PROMPT_MAX}. Shorten it."
        old = run.reviewer_prompt.get(run.user_id)
        if new == old:
            return json.dumps({"status": "unchanged", "custom": bool(old)})
        if not audit_writable(audit_path(DATA_DIR, run.user_id, config.id)):  # fail closed: no unrecorded change
            return "error: the audit file is not writable, so nothing can be changed. Tell the user."
        card = "\n".join([
            f"Agent '{clean_text(config.name)}' [{config.id}] (level {config.level.label}) asks to change YOUR approval reviewer instructions.",
            "Now: " + (shown(old) if old else "(the default guidance)"),
            "New: " + (shown(new) if new else "(back to the default guidance)"),
            "The reviewer's fixed safety preamble stays. Approving applies exactly this change, once. It is written to the audit log.",
        ])
        outcome = run.broker.request(
            run.user_id, run.agent_id, run.chat_id, run, "set_reviewer_prompt", card, "", REASON, "manual", options=APPROVAL_OPTIONS,
        )
        approval_id = getattr(outcome, "approval_id", "") or ""
        if outcome.reason == "cancelled" and run.cancellation is not None:
            run.cancellation.raise_if_cancelled()
        if not outcome.approved or getattr(outcome, "scope", "once") not in ("", "once"):
            audit(run, "denied", old, new, reason=outcome.reason, approval_id=approval_id, chat=run.chat_id)
            return f"error: the user did not approve this change ({outcome.reason}). {DENIED_HINT}"
        try:
            run.reviewer_prompt.set(run.user_id, new)
        except Exception as exc:  # preferences could not be saved
            audit(run, "approved", old, new, reason=type(exc).__name__, approval_id=approval_id, chat=run.chat_id, applied=False)
            return f"error: the instructions could not be saved ({type(exc).__name__}). Nothing was changed."
        audit(run, "approved", old, new, approval_id=approval_id, chat=run.chat_id, applied=True)
        return json.dumps({"status": "applied", "approved_by": "user", "custom": bool(new)})

    return [get_reviewer_prompt, set_reviewer_prompt]
