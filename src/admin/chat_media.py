"""Administrator command that moves the files inline in old chat transcripts to the chats' media folders.

    python -m src.admin chat-media migrate [--user U] [--agent A] [--force]

Each inline base64 `data_url` of a turn's `media` becomes a reference to a file in `<agent data dir>/.chat_media/<chat>/`.
Safe to run again (a transcript with nothing inline is not touched) and while the services run (each transcript is
rewritten under its lock; the original is kept once as `<chat>.jsonl.bak-media`). The services run the same migration once
per agent in the background at start; `--force` ignores the marker they leave. Prints one summary line.
"""

from __future__ import annotations

import sys

from src.admin.users import AdminError, check_user_id


def add_parsers(sub) -> None:
    media = sub.add_parser("chat-media", help="move the files inline in old chat transcripts to the chats' media folders")
    msub = media.add_subparsers(dest="chat_media_command", required=True)
    migrate = msub.add_parser("migrate", help="rewrite transcripts with inline files (idempotent, keeps a .bak-media backup)")
    migrate.add_argument("--user", default="", help="only this user (or space) id")
    migrate.add_argument("--agent", default="", help="only this agent id")
    migrate.add_argument("--force", action="store_true", help="also agents already marked as migrated")


def summary(totals: dict) -> str:
    return (
        f"chat media: {totals['files']} file(s), {totals['bytes'] / 1_000_000:.1f} MB moved from {totals['chats']} chat(s) "
        f"of {totals['agents']} agent(s); {totals['skipped']} chat(s) skipped"
    )


def run(args) -> int:
    from src.config.settings import DATA_DIR
    from src.utils.chat_media import migrate_data_dir

    try:
        if args.user:
            check_user_id(args.user)
        totals = migrate_data_dir(DATA_DIR, user=args.user or None, agent=args.agent or None, force=args.force)
    except AdminError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(summary(totals))
    return 0
