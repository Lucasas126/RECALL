import os

import dotenv

dotenv.load_dotenv()  # before the imports below: settings read environment variables when imported

from telegram import Update  # noqa: E402

from src.config.secrets import get_secret  # noqa: E402
from src.config.settings import DATA_DIR  # noqa: E402
from src.observability.runtime import open_runtime  # noqa: E402
from src.telegram.bot import build_application  # noqa: E402
from src.migrations.runner import migrate_at_startup  # noqa: E402
from src.utils.logger import setup_logging  # noqa: E402


def main() -> None:
    token = get_secret("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set in the environment or in .config/secrets.env.")
    setup_logging("telegram")
    migrate_at_startup()  # before any configuration is loaded; exits non-zero if the state cannot be migrated
    # Telegram remembers the last allowed_updates list; request all so button callbacks arrive.
    observability = open_runtime("telegram", DATA_DIR)
    if observability is not None:
        observability.start()
    try:
        build_application(token).run_polling(allowed_updates=Update.ALL_TYPES)
    finally:
        if observability is not None:
            observability.stop()


if __name__ == "__main__":
    main()
