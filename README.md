<p align="center">
  <img src="app/speakersim_app/theme/brand/logo_full.png" alt="Subcaste Sound" width="420">
</p>

<h1 align="center">SimCaste</h1>

<p align="center"><b>The loudspeaker design, simulation and measurement suite by Subcaste Sound.</b><br>
Windows and macOS · design wizard · full 3D acoustic simulation · measurement · deep analysis</p>

---

## What it does

SimCaste takes a loudspeaker from idea to measured prototype:

1. **Design**: a visual wizard builds sealed, ported (round or slot), transmission-line, 4th-order bandpass and
   para-flex enclosures around a driver from the library, with instant predictions while you drag the sliders. Or
   import your own cabinet from CAD (STEP, STL). Messy STLs from SketchUp and similar are checked and rebuilt into
   a clean, closed surface automatically. Place drivers in 3D at any angle (click a panel, move, rotate, seat in a wall, fire through slots, cut the box open to see
   inside), add a tweeter and a crossover, line the walls, stuff the line.
2. **Simulate**: the air inside and around the cabinet is solved in 3D with the finite element method, coupled to
   each driver's Thiele-Small model. Ports, folded lines, box resonances, baffle diffraction, room boundaries and
   directivity all come out of the physics.
3. **Analyze**: more than 40 graphs (response, phase, impedance, excursion, port air speed, polar maps, spinorama,
   waterfall, impulse, box resonances, animated 3D pressure fields), cursors, markers, comparisons between runs, and
   live drive and crossover changes without re-simulating.
4. **Measure**: MLS measurements through your audio interface (or imported impulse responses), gated, calibrated
   and overlaid on the simulation.

Every control explains itself: hover for a hint, press **F1** (or the **ELI5** button) for the illustrated Help
Center, from "what is a decibel" to how the solvers work.

## Solvers

The full 3D simulation is exact but its cost grows steeply with frequency, so you pick a configuration and the
frequencies where faster solvers take over. The **simulation plan** on the Simulate page does this visually: tiles for
each configuration, a band diagram of which engine covers which frequencies (drag the hand-overs), a fidelity score
with the physics each plan captures, and a **plan explorer** that charts every sensible plan by run time and fidelity
on *this* computer and recommends the best one for the time you are willing to wait.

| Configuration | Up to the hand-over | Above it |
|---|---|---|
| **Instant** (1D network / baffled piston) | (no 3D) | the box, ports and lines as a 1D network, each cone a piston on its baffle: seconds |
| **Fast** (3D FEM / baffled piston) | 3D FEM | each cone as a piston on its baffle, with edge diffraction |
| **Ports & lines** (3D FEM / 1D duct network / baffled piston) | 3D FEM | 1D duct network inside the box (ports, lines, standing waves) + piston |
| **Full detail** (3D FEM / 1D duct network / BEM / baffled piston) | 3D FEM | 1D network + boundary-element radiation from the real cabinet shape |
| **All 3D** (3D FEM over the full band) | 3D FEM everywhere | |
| **Transient** (3D FEM / FDTD to the top) | 3D FEM | time-domain FDTD of the whole cabinet (box resonances, ports, slots, diffraction, damping), optionally handing over to the piston above a chosen frequency; NVIDIA GPU, or compiled multi-core CPU kernels (every Mac) |

Under the hood:

- **3D FEM**: quadratic (P2) tetrahedral Helmholtz FEM (scikit-fem), coupled electro-mechanical drivers,
  viscothermal wall losses, porous lining and fill as equivalent fluids (Johnson-Champoux-Allard / Miki).
  Outside air by an **exact spherical-harmonic boundary** (the closed-form BEM of a sphere hugging the cabinet), an
  absorbing sphere, or a **PML**. Sweeps factorise once per 1.5 octaves and solve each frequency by preconditioned
  GMRES; optional **NVIDIA GPU** factorisation (cuDSS).
- **1D duct network**: chambers, ports and lines as exact lossy two-ports, cross-sections from the real geometry.
- **BEM**: Burton-Miller collocation on the cabinet surface, free of irregular frequencies.
- **FDTD** (transient): the whole cabinet and the air around it on a cubic grid (2 mm for 18 kHz), stepped in time on the
  GPU (CuPy) or on all CPU cores (numba), one pulse per driver; far field by Kirchhoff-Helmholtz projection. Lining and fill
  as lossy porous cubes fitted to the same JCA / Miki material. Three refinements developed for SimCaste:
  **resonance continuation** (three exponential windows of one run, each frequency fitted with a one-pole curve and
  continued back to the real axis: sharp box resonances without longer runs), **dispersion-warped transforms** (each
  frequency evaluated where the grid really carries it) and a **smart seam** (the hand-over to the 3D FEM goes where
  the two engines agree best; the agreement is reported). It also delivers **3D pressure fields** up to the top and a
  **time movie** of the pulse (Analyze ▸ Sound in motion). A two-way bookshelf to 18 kHz takes about 4.5 minutes on an
  RTX 4070 Ti.
- **Box resonances**: eigenmodes of the 3D model by shift-invert Arnoldi, shown in 3D.

Accuracy is checked against analytic models (sealed box, vented box, pulsating and oscillating spheres, rigid-box
resonances) and against full-3D reference runs. See [docs/PLAN.md](docs/PLAN.md) for the numbers.

## Install

**Windows**: download `SimCaste-<version>-setup.exe` from the repository's **Releases** page and run it. The
optional *NVIDIA GPU acceleration* component installs the CUDA libraries for faster 3D runs on NVIDIA cards.

**macOS**: build the `.dmg` with `bash tools/build_macos.sh` (unsigned: the first launch is right-click ▸ Open).

## Run from source

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt        # macOS: .venv/bin/pip
.venv\Scripts\pip install -e .
.venv\Scripts\python -m speakersim_app               # add --example to open an example
```

Command line: `python -m speakersim example|run|info|export|report|plans …` (see `--help`).

## Build the installer

```powershell
powershell -ExecutionPolicy Bypass -File tools\build_windows.ps1
```

PyInstaller one-folder build, a frozen smoke test (a real simulation in a worker process), the optional GPU add-on,
and an Inno Setup installer in `dist\installer\`.

## Tests

```bash
.venv\Scripts\python -m pytest -q                    # everything (~6 min)
.venv\Scripts\python -m pytest -q -m "not slow"      # quick (~45 s)
.venv\Scripts\python backend\tests\validate_sealed_box.py out\   # validation plots
.venv\Scripts\python backend\tests\validate_ported_box.py out\
```

## Project layout

| Path | What lives there |
|---|---|
| `backend/speakersim/fem/` | Helmholtz FEM, sweep, outside-air boundaries, BEM, eigenmodes, GPU solver, analytic piston |
| `backend/speakersim/fdtd/` | transient solver: cubic grid, GPU time stepping, far-field projection, run sizing |
| `backend/speakersim/lumped/` | analytic references, instant wizard predictions, 1D duct network |
| `backend/speakersim/geometry/` | wizard enclosures, STEP and STL routes, orientation |
| `backend/speakersim/drivers/`, `materials/`, `crossover/`, `post/`, `measure/` | drivers, damping, crossovers, analysis and reports, measurements |
| `backend/speakersim/project/` | project model, `.ssim` files, pipeline, solver engines, estimates, worker jobs |
| `app/speakersim_app/` | the PySide6 / PyVista application (the only layer that imports Qt or VTK) |
| `packaging/`, `tools/` | PyInstaller spec, installer script, build and asset tools |
| `docs/PLAN.md` | master plan, status, decision log and session history |

## Licensing

SimCaste uses permissive or LGPL dependencies only (scikit-fem, NumPy/SciPy, netgen, PySide6, VTK/PyVista,
pyqtgraph, trimesh, matplotlib and others; see `LICENSE-THIRD-PARTY.txt`). GPL packages are deliberately avoided.
The optional GPU component redistributes NVIDIA's CUDA runtime, cuBLAS, nvJitLink and cuDSS under NVIDIA's
redistribution terms; it installs into its own folder and SimCaste runs without it.

---

<p align="center">© Subcaste Sound</p>
