import dotenv

dotenv.load_dotenv()  # before the imports below: settings read environment variables when imported

import uvicorn  # noqa: E402

from src.config.settings import DATA_DIR, WEB_HOST, WEB_PORT  # noqa: E402
from src.migrations.runner import migrate_at_startup  # noqa: E402
from src.observability.runtime import open_runtime  # noqa: E402
from src.utils.logger import setup_logging  # noqa: E402
from src.utils.memory import limit_malloc_arenas  # noqa: E402
from src.web.app import create_app  # noqa: E402


def main():
    limit_malloc_arenas()  # before any worker thread exists
    setup_logging("web")
    migrate_at_startup()  # before any configuration is loaded; exits non-zero if the state cannot be migrated
    uvicorn.run(create_app(observability=open_runtime("web", DATA_DIR)), host=WEB_HOST, port=WEB_PORT)


if __name__ == "__main__":
    main()
