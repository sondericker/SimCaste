<p align="center">
  <img src="app/speakersim_app/theme/brand/logo_full.png" alt="Subcaste Sound" width="420">
</p>

<h1 align="center">SimCaste</h1>

<p align="center"><b>The loudspeaker design, simulation and analysis suite by Subcaste Sound.</b><br>
Windows and macOS · design wizard · full 3D acoustic simulation · deep analysis</p>

---

## What it does

SimCaste takes a loudspeaker from idea to a design ready to build:

1. **Design**: a visual wizard (Type, Drivers, Enclosure, Review) builds sealed, ported (round or slot),
   transmission-line, 4th-order bandpass and para-flex enclosures. Drivers, passive radiators and ports are one list:
   add as many as you like, each on its own panel with its own horn, waveguide, slotted horn or cover; mids get their
   own sealed chamber, the crossover is suggested per way, and you drag elements into place in 3D. The box always
   grows to fit everything; width, height and depth stay exactly where you set them. Instant predictions (per driver,
   port and radiator) update when you let go of a slider. Band-stop cavities on lines. Or import your own cabinet from CAD (STEP, IGES, STL) or a
   volume mesh from another mesher (gmsh, VTK, NASTRAN, UNV). Messy STLs from SketchUp and similar are checked and
   rebuilt into a clean, closed surface automatically. Place drivers in 3D at any angle (click a panel, move, rotate,
   seat in a wall, fire through slots, cut the box open to see inside), add a tweeter and a crossover (passive, or
   active with DSP blocks and biquad export), line the walls, stuff the line. Loading devices: phase plugs, horns
   (OS, R-OSSE, tractrix, exponential, conical, rectangular and multi-cell), slotted horns, slotted covers, real cone
   shapes with break-up, and a compression driver designer. Horns are horn-shaped shells (the outside follows the
   flare at a wall thickness you set) or solid blocks, and export as **STL for 3D printing** or **STEP** for CAD.
2. **Simulation**: the air inside and around the cabinet is solved in 3D with the finite element method, coupled to
   each driver's Thiele-Small model. Ports, folded lines, box resonances, baffle diffraction, room boundaries and
   directivity all come out of the physics.
3. **Analysis**: more than 40 graphs (response, phase, impedance, excursion, port air speed, polar maps, spinorama,
   waterfall, impulse, box resonances, animated 3D pressure fields), cursors, markers, comparisons between runs, and
   live drive and crossover changes without re-simulating. **Large-signal behaviour** from a stored run (no new
   solve): distortion (THD, H2-H5, IMD), compression vs level, max SPL at a THD limit, port compression, coil
   heating under pink noise, and **listening**: a music clip through the model, played in the app with A/B switching
   between the clean and the distorted speaker (and each effect alone), from Bl(x), Kms(x), Le(x) curves (imported, or estimated and
   labelled so). Tolerance studies (Monte Carlo) and exports for other tools: VituixCAD FRD/ZMA, CTA-2034-A CSV, WAV
   impulses, SOFA and CLF2 text balloons, PDF reports and build plans with a cut list.

Every control explains itself: hover for a hint, press **F1** (or the **Explain** button) for the illustrated Help
Center, from "what is a decibel" to how the solvers work.

## Solvers

The full 3D FEM simulation is exact but its cost grows steeply with frequency, so you pick a configuration and the
frequency where faster solvers take over (the **3D FEM limit**). The transient solver is 3D too (a time-domain
model of the whole cabinet), so it sees horns, plugs and covers; designs with those use it above the 3D FEM limit. The Simulation workspace offers six configurations in one
drop-down, slowest and most complete first:

| Configuration | Up to the hand-over | Above it |
|---|---|---|
| **All 3D FEM** (over the full band) | 3D FEM everywhere | |
| **Transient** (3D FEM / FDTD to the top) | 3D FEM | time-domain FDTD of the whole cabinet (box resonances, ports, slots, diffraction, damping); NVIDIA GPU, or compiled multi-core CPU kernels (every Mac) |
| **Full detail** (3D FEM / 1D duct network / BEM / baffled piston) | 3D FEM | 1D network + boundary-element radiation from the real cabinet shape |
| **Ports & lines** (3D FEM / 1D duct network / baffled piston) | 3D FEM | 1D duct network inside the box (ports, lines, standing waves) + piston |
| **Fast** (3D FEM / baffled piston) | 3D FEM | each cone as a piston on its baffle, with edge diffraction |
| **Instant** (1D network / baffled piston) | (no 3D) | the box, ports and lines as a 1D network, each cone a piston on its baffle: seconds |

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
  **time movie** of the pulse (Analysis ▸ Sound in motion). A two-way bookshelf to 18 kHz takes about 4.5 minutes on an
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

Command line: `python -m speakersim example|run|info|export|largesignal|report|plans …` (see `--help`).

## Build the installer

```powershell
powershell -ExecutionPolicy Bypass -File tools\build_windows.ps1
```

PyInstaller one-folder build, a frozen smoke test (a real simulation in a worker process), the optional GPU add-on,
and an Inno Setup installer in `dist\installer\`.

## Tests

```bash
.venv\Scripts\python -m pytest -q                    # everything (slow 3D checks included: an hour or more)
.venv\Scripts\python -m pytest -q -m "not slow"      # quick (443 of 468 tests, ~10 min)
.venv\Scripts\python backend\tests\validate_sealed_box.py out\   # validation plots
.venv\Scripts\python backend\tests\validate_ported_box.py out\
```

## Project layout

| Path | What lives there |
|---|---|
| `backend/speakersim/fem/` | Helmholtz FEM, sweep, outside-air boundaries, BEM, eigenmodes, GPU solver, analytic piston |
| `backend/speakersim/fdtd/` | transient solver: cubic grid, GPU time stepping, far-field projection, run sizing |
| `backend/speakersim/lumped/` | analytic references, instant wizard predictions, 1D duct network, load fitting for the large-signal model |
| `backend/speakersim/geometry/` | wizard enclosures, STEP / IGES / STL / mesh import, orientation, loading devices, cavities, cut lists |
| `backend/speakersim/drivers/`, `materials/`, `crossover/`, `post/` | drivers (incl. large-signal data, compression drivers), damping, crossovers and DSP, analysis, large signal, exports and reports |
| `backend/speakersim/project/` | project model, `.ssim` files, pipeline, solver engines, estimates, worker jobs |
| `app/speakersim_app/` | the PySide6 / PyVista application (the only layer that imports Qt or VTK) |
| `packaging/`, `tools/` | PyInstaller spec, installer script, build and asset tools |
| `docs/PLAN.md` | master plan, status, decision log and session history |

## Licensing

SimCaste uses permissive or LGPL dependencies only (scikit-fem, NumPy/SciPy, netgen, PySide6 incl. Qt Multimedia
for the listening player, VTK/PyVista,
pyqtgraph, trimesh, matplotlib and others; see `LICENSE-THIRD-PARTY.txt`). GPL packages are deliberately avoided.
The optional GPU component redistributes NVIDIA's CUDA runtime, cuBLAS, nvJitLink and cuDSS under NVIDIA's
redistribution terms; it installs into its own folder and SimCaste runs without it.

---

<p align="center">© Subcaste Sound</p>
