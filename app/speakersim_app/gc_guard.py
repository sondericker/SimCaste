"""Garbage collection on the GUI thread only.

Python's cyclic garbage collector runs in whichever thread happens to allocate when a generation fills up. In this
app that is often a solver thread (the 2D previews, the analysis), and the garbage it then frees can hold Qt widgets
from a closed dialog: destroying those off the GUI thread aborts the process ("Fatal Python error: Aborted"). So the
automatic collector is switched off and the same generational collection runs from a timer on the GUI thread
(the approach of pyqtgraph's GarbageCollector). Plain reference counting is unaffected: most objects still go away
at once."""
from __future__ import annotations

import gc

_timer = None


def collect() -> None:
    """One generational step, as the automatic collector would do it: generation 0 when it is over its threshold,
    the older ones only when they are too."""
    t0, t1, t2 = gc.get_threshold()
    n0, n1, n2 = gc.get_count()
    if n0 > t0:
        gc.collect(0)
        if n1 > t1:
            gc.collect(1)
            if n2 > t2:
                gc.collect(2)


def install(app, interval_ms: int = 500) -> None:
    """Switch the automatic collector off and collect from a timer owned by `app` (the QApplication)."""
    global _timer
    from PySide6.QtCore import QTimer
    gc.disable()
    if _timer is None:
        _timer = QTimer(app)
        _timer.timeout.connect(collect)
        _timer.start(interval_ms)
