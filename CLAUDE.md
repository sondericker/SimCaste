# SimCaste: guide for Claude

Desktop loudspeaker design and analysis tool (Windows + macOS), **a Subcaste Sound product**. Import or build an enclosure, place drivers from a library, and run a frequency-domain acoustic FEM. The output is the standard graphs plus 3D pressure fields. The main use case is complex quarter-wave/TL enclosures with multiple drivers.

**Master plan, progress checklist and decision log: [docs/PLAN.md](docs/PLAN.md). Read it first when resuming work, and keep its Status section up to date.**

## Layout
- `backend/speakersim/`: engine, Qt-free and headless-testable.
  - `fem/`: Helmholtz FEM (`solver.py`) + threaded frequency sweep (`simulation.py`: one factorisation per 1.5-octave group, members by preconditioned GMRES); `exterior.py` (outside air: exact DtN boundary = default, absorbing sphere, PML); `modes.py` (box resonances, shift-invert eigensolver); `bem.py` (Burton-Miller BEM radiation from the cabinet surface); `analytic.py` (baffled piston)
  - `fdtd/`: transient solver (FDTD on a cubic grid, CuPy kernels on an NVIDIA GPU, NumPy fallback): `grid.py` (enclosure as cubes, cone faces, far-field surface, probe samplers), `engine.py` (time stepping, exponential window, transforms to Za/H/G), `plan.py` (cube size, run size/time, learned rates), `media.py` (lining/fill as porous cubes), `cpu.py` (numba kernels for machines without NVIDIA, e.g. every Mac); resonance continuation, dispersion warp, 3D fields and the time movie live in `engine.py`; used above the 3D range by the "Transient" preset (`project/engines.py`, incl. the smart seam)
  - `drivers/`: T/S driver model + library (built-in JSON + `%APPDATA%/SimCaste/drivers.json`)
  - `geometry/`: `occ_builder.py` (STEP + generated boxes, exact), `stl_builder.py` (STL route: load, rebuild, netgen), `stl_repair.py` (mesh check + surface rebuild: winding voxels, wall snapping, exact drivers at any angle via manifold3d booleans, panel remesh, `driver_fit`), `placement.py` (seat a driver in a wall, mount on a clicked panel), `scene.py` (placements, mesh settings)
  - `mesh/`, `materials/` (porous foam; `damping.py`: wall lining as a surface impedance + poly-fill zones, `SweepSettings.damping`), `post/` (drive evaluation, SPL, impulse), `lumped/` (analytic references for validation; `boxmodel.py`: 1D duct network of wizard enclosures above the 3D range)
  - `crossover/`: passive networks (`network.py`), synthesis + templates (`design.py`), whole-speaker response through the crossover (`system.py`)
  - `project/`: Project model, `.ssim` I/O, pipeline, worker-process jobs, preflight, `engines.py` (which solver covers which frequencies, `SweepSettings.engines` / `.exterior`; combines and blends them), `estimate.py` (run-time model), `role.py` (speaker role sub/full/mid-bass/mid/top and passband: picks metrics, graphs, presets, default range). `geometry/wizard.py` + `wizard_design.py`: parametric boxes and the wizard's solver; `geometry/orient.py`: CAD orientation; `lumped/preview.py`: instant wizard predictions; `post/analysis.py`: all scientific analysis; `post/report.py`: PDF report; `cli.py`: command line
- `app/speakersim_app/`: PySide6 + PyVista GUI, three workspaces Design · Simulation · Analysis (main_window, viewport/ (incl. viewcube.py), panels/ incl. setup checklist, import, driver library, inspector; analysis/ workspace + graphs + 3D field; wizard/; theme/). It is the only layer allowed to import Qt/VTK.
- `packaging/` + `tools/build_windows.ps1`: PyInstaller one-folder build, smoke test, Inno Setup installer.
- `backend/tests/`: validation scripts (sealed box, ported box vs analytic models).

## Commands (Windows; the venv is at `.venv`; the package is installed editable via `pip install -e .`)
- GUI: `.venv/Scripts/python -m speakersim_app [file.ssim] [--example] [--run] [--help-topic KEY] [--screenshot out.png]`. `--screenshot` saves the window and exits; use it to check UI changes visually. With `--help-topic graph:spl` it captures the Help Center on that page instead.
- CLI: `.venv/Scripts/python -m speakersim example x.ssim | run x.ssim | info x.ssim | export x.ssim outdir | report x.ssim out.pdf | plans x.ssim out.pdf [--units in]` (plans: build drawings + cut list, wizard designs only)
- Build: `powershell -ExecutionPolicy Bypass -File tools\build_windows.ps1` (smoke test, GPU check and `SimCaste.exe --fdtd-check out.txt`: the transient solver on the GPU and CPU in the frozen app)
- Tests: `.venv/Scripts/python -m pytest -q` (~1.5 min); quick: `-m "not slow"`
- Validation plots: `.venv/Scripts/python backend/tests/validate_ported_box.py <out_dir>` (~1 min), `validate_sealed_box.py` likewise.

## Rules
- **Licensing:** permissive or LGPL dependencies only. Never GPL (no gmsh, scikit-umfpack, electroacPy). Pin exact versions in `requirements.txt`.
  - **Approved exception (user decisions 2026-12-01 and 2026-12-04):** NVIDIA's redistributable CUDA runtime, cuBLAS/cuBLASLt, nvJitLink and cuDSS (via `nvmath-python`), plus NVRTC and cuSPARSE (for the CuPy kernels of the FDTD solver), for optional GPU acceleration. They are never in the main app folder: `tools/build_gpu_addon.py` puts them in `dist/SimCaste/gpu`, the installer offers them as the optional (default-on) "NVIDIA GPU acceleration" component, and the PyInstaller spec excludes them. Pins in `requirements-gpu.txt`. Use is switched in Settings ▸ Simulation; `fem/gpu.py` detects them and falls back to the CPU.
- **Units:** the engine is SI internally; the UI shows the user's units (default inches).
- **Drivers:** never invent T/S data and present it as real. Placeholder entries are marked `"generic": true`; real ones cite their datasheet in `source`.
- **Engine changes:** re-run both validation scripts after any engine change. The sealed fc and ported fb must still match the analytic model (within ~2%).
- **Solver:** time convention e^{+jωt}. `solve_complex` uses SuperLU with `MMD_AT_PLUS_A`, which releases the GIL, so sweeps parallelise with threads.
- **Brand (Subcaste Sound):** pink/white/black only, logo included (the master artwork in `brand/source` is red; `make_brand_assets.py` recolours every logo/icon output to `BRAND_RED`); use the colour tokens in `app/speakersim_app/theme/__init__.py` (`BRAND_RED` #F2449A pink, `BRAND_DEEP`, `BRAND_DARK`, `BRAND_HOVER`) and never hard-code new accent colours. Serif (`theme.SERIF`) for display text, sans for the UI. Regenerate logo/icon assets with `tools/make_brand_assets.py`; don't hand-edit them. Check every UI change visually with `--screenshot`.
- **Shell scripts:** long inline Python heredocs through the Bash tool sometimes fail to parse here; write patch scripts to the scratchpad and run them instead.
