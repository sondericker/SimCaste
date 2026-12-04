"""Transient (time-domain) acoustic solver: FDTD on a cubic grid, on the NVIDIA GPU (CuPy) or the CPU (NumPy).

One run per driver kicks its cone with a smooth pulse and steps the air forward in time; Fourier transforms of
what it records give the same drive-independent transfer arrays as the FEM sweep (Za, H, probe rows G), for every
frequency at once, up to ~20 kHz on a 2 mm grid. Used above the 3D FEM range (project/engines.py, preset "fdtd").

    grid.build_grid(...)      the enclosure as solid cubes + each cone's moving faces
    engine.run(...)           the time stepping and the transforms -> fem.simulation.SweepResult

Scheme: staggered pressure / particle velocity (Yee) grid, rigid walls (zero normal velocity on any face touching a
solid cube), a split-field PML around the domain, cones as prescribed normal velocity on their faces. Recorded:
the force on every cone (-> Za), pressure at probe sample points (-> G) and, for the far field, a running DFT of
pressure and normal velocity on a closed box around the cabinet, projected with the Kirchhoff-Helmholtz integral
(-> H), exactly as the FEM does on its outer surface. Every record is multiplied by exp(-t / T): since that factor
passes through convolution, transfer = FT(response * w) / FT(drive * w) is the true transfer evaluated at
s = j w + 1 / T, i.e. every resonance gets the same small damping (bandwidth 1 / (pi T)) and the run can stop.
"""
