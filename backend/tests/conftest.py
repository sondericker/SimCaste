import gc
import sys
from pathlib import Path

import pytest

# validation scripts in this folder are importable as modules
sys.path.insert(0, str(Path(__file__).resolve().parent))


@pytest.fixture(autouse=True)
def _collect_on_main_thread():
    """As in the app (speakersim_app/gc_guard.py): no automatic garbage collection, which could run in a solver
    thread and destroy Qt widgets left by an earlier test there (the process aborts); collect after each test on the
    main thread instead."""
    gc.disable()
    yield
    gc.collect()
