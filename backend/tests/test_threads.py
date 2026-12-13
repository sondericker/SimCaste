"""BLAS thread control for the threaded sweeps (fem/threads.py)."""
import threading

import numpy as np
import scipy.linalg  # noqa: F401  (loads scipy's own OpenBLAS too)

from speakersim.fem import threads


def _counts():
    return [n for _api, n in threads.blas_threads()]


def test_blas_single_limits_and_restores_even_when_overlapping():
    before = _counts()
    if not before:
        import pytest
        pytest.skip("threadpoolctl cannot see a BLAS here")
    with threads.blas_single():
        assert all(n == 1 for n in _counts())
        with threads.blas_single():                  # nested
            assert all(n == 1 for n in _counts())
        assert all(n == 1 for n in _counts())        # the outer block still holds the limit
    assert _counts() == before

    # overlapping blocks in two threads: the limit stays until the last one (here the main thread's) ends.
    # (OpenBLAS ignores a raise from a non-main thread, so the restore is only checked on the main thread.)
    inside, release = threading.Event(), threading.Event()

    def other():
        with threads.blas_single():
            inside.set()
            release.wait(10)
    with threads.blas_single():
        t = threading.Thread(target=other)
        t.start()
        assert inside.wait(10)
        release.set()
        t.join()
        assert all(n == 1 for n in _counts())        # the other thread's block ended; ours still holds
    assert _counts() == before

    with threads.blas_single(enabled=False):
        assert _counts() == before
    try:                                             # an exception inside restores too
        with threads.blas_single():
            raise RuntimeError
    except RuntimeError:
        pass
    assert _counts() == before
    np.dot(np.ones((50, 50)), np.ones((50, 50)))     # BLAS still works afterwards
