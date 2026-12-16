"""Administrator command that names the old chats the normal naming never reached.

    python -m src.admin name-stale-chats [--user U] [--agent A] [--dry-run]

Runs the same pass the services run in the background every few minutes: chats without a title, with at least one user
and one assistant message, quiet for over an hour. Task chats, disposable and hidden chats and automation reports are
left out. `--dry-run` only counts them and calls no model. A title already stored (a rename, a concurrent naming) is
never overwritten. This process cannot see a reply running in a service, which is harmless: such a chat is not idle.
Prints one summary line.
"""

from __future__ import annotations

import sys

from src.admin.users import AdminError, check_user_id


def add_parsers(sub) -> None:
    naming = sub.add_parser("name-stale-chats", help="give a title to idle chats that were too short to be named")
    naming.add_argument("--user", default="", help="only this user id")
    naming.add_argument("--agent", default="", help="only this agent id")
    naming.add_argument("--dry-run", action="store_true", help="only count the chats; call no model")


def summary(totals: dict, *, dry_run: bool) -> str:
    if dry_run:
        return f"dry run: {totals['eligible']} chat(s) would be named; no model was called"
    return f"{totals['eligible']} chat(s) eligible: {totals['named']} named, {totals['failed']} failed (see the log)"


def run(args, service=None) -> int:
    try:
        if args.user:
            check_user_id(args.user)
        if service is None:
            from src.service.chat import ChatService

            service = ChatService()
        totals = service.name_stale_chats(user_id=args.user or None, agent_id=args.agent or None, dry_run=args.dry_run)
    except AdminError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(summary(totals, dry_run=args.dry_run))
    return 0
