"""A simulation worker killed by native code (a solver library out of memory) gets a plain explanation."""
from speakersim.project import jobs


def test_native_gpu_crash_is_explained(tmp_path):
    f = tmp_path / jobs.CRASH_FILE
    f.write_text('Windows fatal exception: access violation\n  File "nvmath/sparse/advanced/direct_solver.py", '
                 'line 1721 in factorize\n', encoding="utf-8")
    msg, trace = jobs.crash_message(3221225477, "speakersim.gpu: factorisation needs 10.0 GB ... (hybrid mode)", f)
    assert "NVIDIA GPU solver library crashed" in msg and "0xC0000005" in msg and "out of memory" in msg
    assert "hybrid mode" in msg and "Lower the 3D FEM limit" in msg
    assert "factorize" in trace


def test_other_exit_is_reported_plainly(tmp_path):
    msg, trace = jobs.crash_message(7, "", tmp_path / "missing.txt")
    assert "exited unexpectedly (code 7)" in msg and trace == ""


def _linger(q, beat):
    """A worker that writes the time to a file ten times a second, for up to 20 s."""
    import time
    jobs.end_with_parent()
    q.put(True)
    for _ in range(200):
        with open(beat, "w") as f:
            f.write(str(time.time()))
        time.sleep(0.1)


def _app(beat):
    """Stands in for the app: starts a worker, then dies without any clean-up."""
    import multiprocessing as mp
    import os
    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    ctx.Process(target=_linger, args=(q, beat)).start()
    q.get(timeout=60)
    os._exit(3)


def test_a_worker_ends_when_the_app_dies(tmp_path):
    import multiprocessing as mp
    import time
    beat = tmp_path / "beat.txt"
    p = mp.get_context("spawn").Process(target=_app, args=(str(beat),))
    p.start()
    p.join(60)
    assert p.exitcode == 3
    time.sleep(1.5)
    last = beat.stat().st_mtime_ns if beat.exists() else 0
    time.sleep(1.0)
    assert (beat.stat().st_mtime_ns if beat.exists() else 0) == last      # no more signs of life
