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


_status = 0


def pytest_sessionfinish(session, exitstatus):
    global _status
    _status = int(exitstatus)


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config):
    """The run is over and its report written: leave without Python's teardown on a Mac, where destroying the leftover
    Qt and netgen objects in no particular order can abort (a crash dialog for every test run)."""
    if sys.platform == "darwin":
        import os
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(_status)
