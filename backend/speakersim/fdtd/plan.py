"""Sizing of an FDTD run: cube size, grid, time steps, memory and run time (no geometry needed)."""
from __future__ import annotations

import numpy as np

from ..constants import C0

PPW = 9.5                 # cubes per wavelength at the top frequency (2 mm at 18 kHz)
H_MIN, H_MAX = 0.0015, 0.006
PML = 16
WINDOW = 0.015            # s: time constant of the exponential window (resonance bandwidth 21 Hz)
RATE = {"gpu": 5.0e9, "cpu": 0.08e9}     # cell updates per second (RTX 4070 Ti measured 5.4e9; NumPy ~1e8)
BYTES_PER_CELL = 30.0


def cell_size(f_top: float) -> float:
    return float(np.clip(C0 / (max(f_top, 1.0) * PPW), H_MIN, H_MAX))


def margin(h: float) -> float:
    return max(0.03, 8 * h)


def grid_cells(extent, h: float) -> int:
    """Cells for a cabinet of outside size extent (m, 3 values)."""
    n = (np.asarray(extent, float) + 2 * margin(h) + 2 * (PML + 1) * h) / h
    return int(np.prod(np.ceil(n)))


def steps(h: float, f_top: float, window: float = WINDOW) -> int:
    from .engine import COURANT
    tau = 3.0 / (2 * np.pi * f_top)
    dt = COURANT * h / C0
    return int(np.ceil((12 * tau + 6.5 * window) / dt))


def surface_patches(extent, h: float) -> int:
    e = np.asarray(extent, float) + margin(h)
    return int(2 * (e[0] * e[1] + e[1] * e[2] + e[0] * e[2]) / (4 * h * h))


def estimate(extent, f_top: float, n_drivers: int, n_freqs: int, gpu: bool, h: float | None = None,
             window: float = WINDOW) -> dict:
    h = h or cell_size(f_top)
    cells = grid_cells(extent, h)
    st = steps(h, f_top, window)
    mem = cells * BYTES_PER_CELL + surface_patches(extent, h) * n_freqs * 16
    secs = n_drivers * st * cells / RATE["gpu" if gpu else "cpu"]
    return {"h": h, "cells": cells, "steps": st, "memory_gb": mem / 1e9, "seconds": secs}


def fit_memory(extent, f_top: float, n_freqs: int, budget_gb: float) -> float:
    """The finest cube size (from cell_size) whose run fits in budget_gb."""
    h = cell_size(f_top)
    while h < H_MAX and estimate(extent, f_top, 1, n_freqs, True, h)["memory_gb"] > budget_gb:
        h *= 1.1
    return h
