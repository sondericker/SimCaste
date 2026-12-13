"""BLAS thread control for the threaded frequency sweeps.

The sweeps parallelise over frequencies with Python threads (SuperLU and most numpy work release the GIL). Each
worker also makes BLAS / LAPACK calls (scipy.linalg.lu_factor, matrix products in the Woodbury DtN update, far
fields), and numpy and scipy each load their own OpenBLAS with a pool of one thread per core. Several workers
calling into a many-threaded OpenBLAS at once oversubscribes the CPU and can exhaust OpenBLAS's fixed table of
memory buffers, which aborts the whole process ("Fatal Python error: Aborted", seen once in the 2D sweep; the
stress test tools/stress_axisym.py exercises it). Inside a threaded sweep the parallelism already comes from the
frequencies, so BLAS runs single-threaded there: `with blas_single(): ...`.

The OpenBLAS thread count is process-wide, so overlapping sweeps (e.g. two previews in the GUI process) share one
reference-counted limit, and the original counts come back when the last one ends. OpenBLAS only lets the main
thread RAISE its thread count (lowering works from any thread), so the counts come back when the last block ends
on the main thread: simulation jobs (worker processes, sweeps on their main thread) and the CLI get their full BLAS
back; the GUI's 2D previews run on a pool thread, so the GUI process keeps single-threaded BLAS after its first
preview (harmless: its heavy dense work runs in the job processes). Without threadpoolctl (BSD-3) this is a
no-op."""
from __future__ import annotations

import os
import threading
from contextlib import contextmanager

_lock = threading.Lock()
_depth = 0
_limiter = None


@contextmanager
def blas_single(enabled: bool = True):
    """BLAS / OpenMP pools limited to 1 thread while any such block runs (nested and concurrent blocks share it)."""
    global _depth, _limiter
    if not enabled or os.environ.get("SIMCASTE_SWEEP_BLAS") == "all":   # (the env switch: A/B benchmarks)
        yield
        return
    with _lock:
        if _depth == 0:
            try:
                from threadpoolctl import threadpool_limits
                _limiter = threadpool_limits(limits=1, user_api="blas")
            except Exception:           # threadpoolctl missing or a BLAS it cannot control: run as before
                _limiter = None
        _depth += 1
    try:
        yield
    finally:
        with _lock:
            _depth -= 1
            if _depth == 0 and _limiter is not None:
                try:
                    _limiter.restore_original_limits()
                finally:
                    _limiter = None


def blas_threads() -> list:
    """(library, threads) of the loaded BLAS pools (diagnostics)."""
    try:
        from threadpoolctl import threadpool_info
        return [(i["internal_api"], i["num_threads"]) for i in threadpool_info() if i["user_api"] == "blas"]
    except Exception:
        return []
