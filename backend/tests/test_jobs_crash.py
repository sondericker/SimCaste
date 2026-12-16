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
