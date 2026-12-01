"""Test package. Importing it makes a bare `python -m unittest discover -s tests` safe to run:

- the web session secret has a test value when the environment has none;
- a full unittest run waits its turn behind any other full run on the machine (`tests/support/suite_lock.py`).
"""

import os

os.environ.setdefault("RECALL_SESSION_SECRET", "test")

from tests.support.suite_lock import acquire_for_full_run  # noqa: E402

acquire_for_full_run()
