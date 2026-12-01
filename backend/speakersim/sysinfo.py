"""Memory of this computer (RAM, and the NVIDIA card when the GPU libraries are present).

Used to keep simulations inside what the machine can hold: the direct solver's memory grows faster than the
number of unknowns, and running out of memory in native code crashes the process instead of raising an error."""
from __future__ import annotations

import os
import sys


def ram_gb() -> tuple[float, float]:
    """(total, available) RAM in GB; (0, 0) when unknown."""
    try:
        if sys.platform == "win32":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS(); m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.ullTotalPhys / 2 ** 30, m.ullAvailPhys / 2 ** 30
        if sys.platform == "darwin":
            import subprocess
            total = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"]).strip()) / 2 ** 30
            return total, total * 0.6  # macOS compresses and pages aggressively; a conservative share
        pages, size = os.sysconf("SC_PHYS_PAGES"), os.sysconf("SC_PAGE_SIZE")
        avail = os.sysconf("SC_AVPHYS_PAGES")
        return pages * size / 2 ** 30, avail * size / 2 ** 30
    except Exception:  # noqa: BLE001
        return 0.0, 0.0


def gpu_gb() -> tuple[float, float]:
    """(total, free) memory of the NVIDIA card in GB; (0, 0) without the GPU libraries or a card."""
    try:
        from cuda.bindings import runtime as rt
        err, free, total = rt.cudaMemGetInfo()
        if int(err) != 0:
            return 0.0, 0.0
        return total / 2 ** 30, free / 2 ** 30
    except Exception:  # noqa: BLE001
        return 0.0, 0.0
