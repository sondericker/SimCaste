# SpeakerSim: guide for Claude

Desktop loudspeaker design and analysis tool (Windows + macOS), **a Subcaste Sound product**. Import or build an enclosure, place drivers from a library, and run a frequency-domain acoustic FEM. The output is the standard graphs plus 3D pressure fields. The main use case is complex quarter-wave/TL enclosures with multiple drivers.

**Master plan, progress checklist and decision log: [docs/PLAN.md](docs/PLAN.md). Read it first when resuming work, and keep its Status section up to date.**

## Layout
- `backend/speakersim/`: engine, Qt-free and headless-testable.
  - `fem/`: Helmholtz FEM (`solver.py`) + threaded frequency sweep (`simulation.py`)
  - `drivers/`: T/S driver model + library (built-in JSON + `%APPDATA%/SpeakerSim/drivers.json`)
  - `geometry/`: `occ_builder.py` (STEP + generated boxes, exact), `stl_builder.py` (voxel repair for messy STLs), `scene.py` (placements, mesh settings)
  - `mesh/`, `materials/` (porous foam), `post/` (drive evaluation, SPL, impulse), `lumped/` (analytic references for validation)
  - `project/`: Project model, `.ssim` I/O, pipeline, worker-process jobs. `geometry/wizard.py`: parametric boxes. `cli.py`: command line
- `app/speakersim_app/`: PySide6 + PyVista GUI (main_window, viewport/, panels/, results/, theme/). It is the only layer allowed to import Qt/VTK.
- `backend/tests/`: validation scripts (sealed box, ported box vs analytic models).

## Commands (Windows; the venv is at `.venv`; the package is installed editable via `pip install -e .`)
- GUI: `.venv/Scripts/python -m speakersim_app [file.ssim] [--example] [--run] [--screenshot out.png]`. `--screenshot` saves the window and exits; use it to check UI changes visually.
- CLI: `.venv/Scripts/python -m speakersim example x.ssim | run x.ssim | info x.ssim | export x.ssim outdir`
- Tests: `.venv/Scripts/python -m pytest -q` (~1.5 min); quick: `-m "not slow"`
- Validation plots: `.venv/Scripts/python backend/tests/validate_ported_box.py <out_dir>` (~1 min), `validate_sealed_box.py` likewise.

## Rules
- **Licensing:** permissive or LGPL dependencies only. Never GPL (no gmsh, scikit-umfpack, electroacPy). Pin exact versions in `requirements.txt`.
- **Units:** the engine is SI internally; the UI shows the user's units (default inches).
- **Drivers:** never invent T/S data and present it as real. Placeholder entries are marked `"generic": true`; real ones cite their datasheet in `source`.
- **Engine changes:** re-run both validation scripts after any engine change. The sealed fc and ported fb must still match the analytic model (within ~2%).
- **Solver:** time convention e^{+jωt}. `solve_complex` uses SuperLU with `MMD_AT_PLUS_A`, which releases the GIL, so sweeps parallelise with threads.
- **Brand (Subcaste Sound):** pink-red/white/black only (the logo artwork keeps its own red); use the colour tokens in `app/speakersim_app/theme/__init__.py` (`BRAND_RED` #EC2D5E pink-red, `BRAND_DEEP`, `BRAND_DARK`, `BRAND_HOVER`) and never hard-code new accent colours. Serif (`theme.SERIF`) for display text, sans for the UI. Regenerate logo/icon assets with `tools/make_brand_assets.py`; don't hand-edit them. Check every UI change visually with `--screenshot`.
