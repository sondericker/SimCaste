# SpeakerSim desktop application: plan

> **This is the master plan and progress record.** Read it first when resuming work.
> Update the **Status** checklist and the **Decision log** whenever something is finished or decided.

## Status (update as work progresses)
Last updated: 2026-11-29

**Engine (done before the GUI work started)**
- [x] Helmholtz FEM solver (scikit-fem P2, BGT absorbing sphere, Kirchhoff-Helmholtz far field), `fem/solver.py`
- [x] Thiele-Small driver model + library (built-in + user JSON), `drivers/`
- [x] Geometry: OCC route (STEP, test boxes, ports) + STL voxel repair route, `geometry/`
- [x] Drive-independent sweep storage + instant re-evaluation (crossovers, levels), `fem/simulation.py`, `post/response.py`
- [x] Validation: sealed box vs analytic (fc 106.3 Hz in both), `backend/tests/validate_sealed_box.py`
- [x] Validation: ported sub vs analytic vented box (fb 37.7 Hz in both), `backend/tests/validate_ported_box.py`
- [x] Speed: MMD_AT_PLUS_A ordering + threaded frequency sweep (12k DOFs × 37 freqs ≈ 65 s)

**Phase 0: Foundations**
- [x] Pin new deps (PySide6 6.12.0, pyvista 0.49.3, pyvistaqt 0.14.1, vtk 9.7.2, pyqtgraph 0.14.0, pyinstaller 6.22.3, scikit-image 0.26.0, fast-simplification 0.2.0); Qt+VTK smoke test passes
- [x] `project/` model + `.ssim` save/load (`project/model.py`, `project/io.py`)
- [x] Headless pipeline + CLI: `python -m speakersim example|run|info|export` (`project/pipeline.py`, `cli.py`)
- [x] Worker-process job runner (progress, cancel, logs): `project/jobs.py` + Qt wrapper `app/speakersim_app/jobs.py`
- [x] App shell: dock layout (Project | 3D | Properties | Results/Log), menus, toolbar, dark/light theme, recent files, unit toggle (default in), unsaved-changes prompts, `--screenshot` flag for visual checks
- [x] pytest suite: `backend/tests/test_{project,validation,pipeline}.py`, 9 tests, ~1.5 min (`-m "not slow"` for quick runs)
- [x] Subcaste Sound branding: palette/QSS (`theme/__init__.py`), brand assets + icon, splash, welcome page, About (`brand_ui.py`), branded 3D look (charcoal cabinet, dark cones with red surrounds) and plots (red primary series)
- Also done early: minimal wizard (`geometry/wizard.py`: sealed + ported round port), display tessellation (`geometry/tessellate.py`), quick results dock (SPL/impedance/excursion; Xmax line; log axis 20/50/100…)

**Phase 1: Geometry, drivers, 3D placement**: in progress
- [x] Wizard engine: sealed, ported (round/slot), folded quarter-wave/TL (N folds, taller closed-end channel), 4th-order bandpass; mounts + automatic probes (port mid-duct, TL line path + mouth, chambers): `geometry/wizard.py`
- [x] Instant preview models + alignments (closed/vented/1-D lossy TL/bandpass; Qtc, QB3, Fs-tuned line): `lumped/preview.py`
- [x] Wizard design solver + plain-language checks (Xmax at power, port noise, EBP, port/driver fit, auto "make the port fit"): `geometry/wizard_design.py`
- [x] Visual 5-step wizard dialog (illustrated type cards, driver match verdict + glossary, live response/excursion/port-speed/impedance preview vs recommendation, to-scale section + 3D preview, review + run): `app/.../wizard/`
- [ ] Driver library manager (browse, add/edit with T/S validation, import/export)
- [ ] STEP/STL import with report + unit guess
- [ ] Driver placement/editing on picked faces; inspector editing
- Earlier plan line follows: Start with: editable wizard dialog (sealed/ported first, then QW/TL), STEP/STL import with report, driver library panel, drag-to-place drivers on picked faces.
- Known nits: the port bore looks faceted in the viewport (display tessellation too coarse on small faces); the inspector is read-only.

**Phase 2: Mesh & run**: not started (basic Run/Cancel/progress/ETA already works from Phase 0)
**Phase 3: Results / graphs / 3D field**: in progress
- [x] Field probes sampled every frequency (point / disc flux / line path): `fem/probes.py`, stored in SweepResult.G; wizard adds port (mid-duct) + interior probes
- [x] Full-sphere far field (Fibonacci, `sweep.sphere_points`, default 256) for sound power / DI
- [x] Analysis engine `post/analysis.py`: SPL/phase/min-phase/excess phase+GD, CTA-2034 spinorama (LW/ER/SP/PIR/DIs), beamwidth, polar maps, impedance (R/X/peaks with Q), power/efficiency, excursion/velocity/acceleration, port velocity/Mach/monopole SPL, max SPL (excursion/thermal/port limits), impulse/step/ETC/CSD, F3/F6/F10/ripple/fb. Tests: `test_analysis.py` (port velocity vs lumped ±12 %, sound power vs monopole ±1 dB, DI≈0 at LF, min-phase, resonance Q)
- [x] Analysis workspace (`app/.../analysis/`): ~35 graph types in a catalogue, 1/2/3/4-panel layouts + presets, linked crosshair, A/B cursors with deltas, markers, peak/dip finder with Q, band statistics (mean/ripple/slope/σ), reference line, smoothing, normalisation, run overlays + difference mode, PNG/clipboard/CSV/FRD/ZMA export, key-metrics dashboard, live drive & crossover panel, Design | Analysis mode switch
- [x] 3D field view (section-plane SPL / animated pressure / phase with cabinet; directivity balloon): `post/field.py`, `analysis/field_view.py`
- [ ] Report export (PDF/HTML summary of a run)
**Phase 4: Engine scale + viscothermal losses**: not started, re-confirm with the user first
**Phase 5: Packaging / installers**: not started, re-confirm with the user first

## Decision log
- 2026-11-29: GUI stack = PySide6 + PyVista/VTK + pyqtgraph (pure Python). The user chose it over Electron/Tauri. The machine has only Python (no Node/Rust).
- 2026-11-29: Licensing rule: permissive or LGPL only, never GPL (no gmsh, no UMFPACK/scikit-umfpack, no electroacPy). MKL/PARDISO is not open source; avoid unless the user agrees.
- 2026-11-29: Units: the engine is SI internally; the UI displays the user's choice, defaulting to **inches**.
- 2026-11-29: Placeholder driver data is acceptable when real T/S specs are unavailable, but it must be labelled `generic`. The default test driver is `generic-12-woofer`.
- 2026-11-29: The user's `C:\Users\sonde\Downloads\wiseboxr2.stl` (inches, 18×30×13 in, multi-driver horn-like interior) is deferred as too complex/untested. Use it later as an STL-import smoke test.
- 2026-11-29: Target use: complex quarter-wave/TL enclosures with multiple drivers. This drives Phase 4 (solver scaling, boundary-layer losses).
- 2026-11-29: PyInstaller is GPL-2.0+ *with the bootloader exception*. It is a build tool only and bundled apps are not affected, so it is allowed. PySide6 is used under LGPL-3.0, which requires a onedir build (no static linking) and shipping licence notices.
- 2026-11-29: **Branding: SpeakerSim is a Subcaste Sound product.** Brand colours are red/white/black from the logo. The user called the colour "pink", but the logo red is #E60D0B, and that's what is used (one constant, `theme.BRAND_RED`). Dark theme is primary. Serif display face (Georgia) echoes the logo; Segoe UI for the UI. Assets are generated reproducibly by `tools/make_brand_assets.py` from the master logo in `app/speakersim_app/theme/brand/source/`. Surfaces: splash, toolbar lockup (SS monogram + "SUBCASTE SOUND / SpeakerSim"), welcome page, About dialog, taskbar icon (AppUserModelID `SubcasteSound.SpeakerSim`), QSettings org "Subcaste Sound".
- 2026-11-29: Brand accent shifted toward pink at the user's request: `BRAND_RED` = #EC2D5E (pink-red) with tokens BRAND_DEEP/DARK/HOVER; the logo artwork itself is unchanged.
- 2026-11-29: The user said "go ahead and finish": treat Phases 4–5 as approved. Priority: extensive scientific analysis with "fancy graphs of all kinds and flavors" plus analysis tools.
- 2026-11-29: Port flux is measured with a disc probe at mid-duct, not at the mouth: at the mouth plane the flow spreads and the central-difference gradient under-reads by ~18 %.
- 2026-11-29: Impulse/CSD: linear grid df <= f0/16, low-end slope extrapolation (no brick wall), 1/8-record pre-delay against circular wrap; CSD slices start at the impulse onset, not the peak.
- 2026-11-29: Simulations run in a separate process (spawn) so the UI never blocks and Cancel is clean.

## How to resume after an interruption
1. Read this file's Status + Decision log, then `git log --oneline -20` and `git status`.
2. Pick the first unchecked item in the current phase.
3. Run `.venv/Scripts/python -m pytest backend/tests -q` (once the suite exists) to make sure the tree is green.
4. When an item is done, tick it here and add any decisions to the log.

## Context
The FEM engine (`backend/speakersim/`) now works and is validated against analytic models: a sealed box, and a ported sub (tuning 37.7 Hz in both FEM and analytic). There is no application yet; the engine is only reachable through test scripts. The user wants a professional, deployable loudspeaker design and analysis tool. Required features:
- Import STL/STEP enclosures, or build a box with an in-app wizard.
- A driver library, with drivers placed in the box through a 3D UI.
- A run produces all the standard graphs.

Its main purpose is analysing complex quarter-wave / transmission-line enclosures with multiple drivers. The stack is decided: **PySide6 (LGPL) + PyVista/VTK (BSD) + pyqtgraph (MIT)**, pure Python, shipped with PyInstaller. All new packages are permissive or LGPL, in line with the README's no-GPL rule.

The work is large, so it is split into phases. Each phase ends with something runnable. This approval covers the architecture and **Phases 0–3**, which take the app from nothing to running a design and seeing graphs. Phases 4–5 are planned now but will be re-confirmed before starting.

## Architecture
```
backend/speakersim/          existing engine (unchanged API, extended)
  project/   NEW  Project model + .ssim file I/O + pipeline (geometry -> mesh -> sweep)
  geometry/wizard.py NEW  parametric enclosures (sealed, ported, slot port, QW/TL straight + folded, bandpass)
  post/metrics.py    NEW  derived curves (port air velocity, power response, DI, max SPL, CSD)
app/speakersim_app/  NEW  Qt GUI (only layer that imports Qt/VTK)
  main.py, main_window.py, theme/ (dark + light QSS, icons)
  viewport/  3D scene (pyvistaqt QtInteractor): enclosure, drivers, ports, clip planes, picking, gizmos
  panels/    project tree, properties inspector, driver library browser/editor, mesh & sweep settings
  wizard/    box wizard dialog (live 3D preview)
  results/   graph workspace (pyqtgraph), 3D field viewer, export (CSV, PNG, FRD/ZMA)
  jobs/      worker process runner (progress, cancel, logs)
```
Rules:
- The engine stays Qt-free and testable headless.
- The GUI talks to it only through `project/`.
- Simulations run in a **separate process** (`multiprocessing`, spawn), so the UI never freezes and Cancel kills the job cleanly. Progress comes back over a queue through the existing `run_sweep(progress=...)` hook.

### Project model (`project/model.py`)
A dataclass tree, serialised to JSON:
- `Project`: name, units (mm/in, display only; the engine stays SI), `Enclosure`, `drivers: [DriverInstance]`, `ports`, `foam: [FoamRegion]`, `MeshSettings`, `SweepSettings`, `drives` (voltage, polarity, delay, gain, crossover per driver), result references.
- `Enclosure`: one of `{kind: "step"|"stl"|"wizard", path/params, units, transform}`.
- `DriverInstance` wraps the existing `DriverPlacement` (`geometry/scene.py`) plus a driver id and mounting (front/rear mount, cutout).
- `.ssim` file is a zip containing `project.json`, a copy of the imported CAD (so files stay portable), and `results/<run-id>/` from `SweepResult.save()`, which already exists in `fem/simulation.py`.

### Pipeline (`project/pipeline.py`)
`build_geometry → build_mesh → FEMModel → run_sweep → evaluate`. It reuses:
- `occ_builder.load_step/build_air_mesh/cut_hole/add_port`
- `stl_builder.load_stl/stl_report/build_air_mesh` (the voxel route for messy STLs, like the user's `wiseboxr2.stl`)
- `FEMModel`, `run_sweep`, `evaluate`, `impulse_response`, `group_delay`

Changing drive or crossover only re-runs `evaluate()`, which is instant because `SweepResult` stores drive-independent transfer data. The GUI exploits this: crossover and level edits update the graphs live, with no re-solve.

## Phases

### Phase 0: Foundations
- Add pinned deps: PySide6, pyvista, pyvistaqt, vtk, pyqtgraph, pyinstaller. Also pin scikit-image and fast-simplification, which `stl_builder` already uses but `requirements.txt` doesn't list.
- `project/` model, `.ssim` save/load, and a headless pipeline with a CLI (`python -m speakersim run project.ssim`) for testing.
- Job runner (worker process, progress, cancel, log capture).
- App shell: main window with dockable panels (Project tree | 3D viewport | Inspector | Log/Progress), menu bar, toolbar, dark theme, recent files, settings. A unit toggle defaults to **inches** (the user works in inches).
- pytest suite: project round-trip, pipeline on the ported-sub case, and the existing two validations converted into tests with tolerances.

### Phase 1: Geometry, drivers, 3D placement
- **Import** STEP (exact OCC route) and STL (voxel route). An import report shows triangles, watertightness, open edges and bodies (`stl_report` already exists). Unit selection with a guess from the bounding box.
- **Box wizard** (`geometry/wizard.py` + dialog with live preview): sealed, ported (round or slot, front/rear/side), quarter-wave/TL (straight, folded with N folds, tapered), 4th/6th-order bandpass. Parameters in user units. Shows computed net volume, port tuning (`lumped/reference.py: port_length_for`) and line length/fundamental. This extends the existing `sealed_box`, `add_port` and `quarter_wave_line`.
- **3D viewport**:
  - Shaded or x-ray enclosure, section/clip planes, standard views, measure tool, and a hollow interior view (essential for QW lines).
  - Drivers drawn as real-size frames and cones; ports highlighted.
- **Driver placement**: drag a driver from the library onto a panel face. VTK picks the face, and the driver snaps flush with its axis set by the face normal. Then:
  - Move it with a constrained in-plane gizmo, or type exact coordinates in the inspector.
  - Flip front/back mounting.
  - Checks: cutout fits the panel, no overlap with other drivers, and the back of the driver has air (reuses the `_check_tags` logic before meshing).
- **Driver library panel**: searchable table with filters (size, kind, Fs, Qts). Editor form in datasheet units with live T/S consistency warnings (`Driver.complete()` already produces these). Import/export JSON. User entries go in `%APPDATA%/SpeakerSim/drivers.json`, through the existing `DriverLibrary`. More real drivers are added to `builtin_drivers.json` as verified datasheets become available. Placeholder entries stay labelled "generic".

### Phase 2: Mesh & run
- Mesh settings presets: Draft, Standard, Fine, from f_max and elements per wavelength. Mesh preview in the viewport (wireframe + cut) with a DOF and memory estimate before running.
- Sweep settings: range and points per octave, snapshot frequencies for the 3D field, observation set.
- Run, with a progress bar, ETA, Cancel, and the log. Results are stored as named runs inside the project so runs can be compared side by side.

### Phase 3: Results
Graph workspace: tabbed or tiled pyqtgraph plots with log-frequency axes, cursors/readouts, overlays of multiple runs, and per-driver/port contribution toggles. Export to PNG/CSV and FRD/ZMA (for crossover tools).

**Standard graphs:**
- SPL on-axis, with per-driver contributions
- Phase
- Group delay
- Electrical impedance (magnitude and phase), per driver
- Cone excursion vs Xmax
- Cone velocity
- **Port/line-mouth air velocity**. New: computed from the pressure gradient at the port mouth, via `post/metrics.py` and a port tag in the mesher.
- Horizontal and vertical polar plots, and directivity heatmaps (`Observation` already gives arcs)
- Power response and directivity index. Needs a sphere observation set, added to `Observation`.
- Max SPL, limited by Xmax and by power
- Impulse and step response (`impulse_response` exists)
- CSD waterfall

**3D field view:** animated pressure (real part × e^{jωt}) on clip planes and the enclosure surface. Also SPL colour maps and a directivity balloon, from `snap_fields` at the snapshot frequencies.

**Live drive panel:** per-driver voltage, polarity, delay, gain and crossover (BW/LR, already in `post/response.py`). Edits re-run `evaluate()` instantly.

### Phase 4: Engine scale and accuracy for complex QW (to be re-confirmed)
- **Solver scaling.** Folded multi-driver QW lines up to a few hundred Hz may need 10⁵–10⁶ DOFs. SuperLU will hit time and memory limits there; today 12k DOFs takes about 2 s per frequency. Options to benchmark:
  - Re-use the symbolic factorisation across frequencies.
  - P1 elements in low-ka regions.
  - MUMPS (CeCILL-C, LGPL-compatible) if a Windows/macOS wheel is usable.
  - Iterative solvers with a shifted-Laplacian preconditioner.
- **Viscothermal boundary-layer losses** in narrow lines and ports, as an impedance boundary on walls. Without them, line resonances come out too peaky.
- Validation: a straight QW line against a lumped/1-D TL model, plus a published TL measurement if one is available.

### Phase 5: Packaging (to be re-confirmed)
- PyInstaller onedir build (LGPL-friendly) with the netgen/VTK data files collected.
- Windows installer via Inno Setup, app icon, file association for `.ssim`, crash log.
- A macOS `.app`/`.dmg` must be built on a Mac. Plan: a GitHub Actions matrix build (Windows + macOS).

## Critical files
- New: `backend/speakersim/project/{model,io,pipeline}.py`, `backend/speakersim/geometry/wizard.py`, `backend/speakersim/post/metrics.py`, `app/speakersim_app/**`, `tests/test_*.py`, `requirements.txt`
- Extended:
  - `fem/simulation.py`: sphere `Observation`, progress for the mesh stage
  - `geometry/occ_builder.py`: slot ports, folded lines, port tagging
  - `drivers/library.py`: search/filter helpers
  - `geometry/scene.py`: mounting metadata
- Reused as-is: `fem/solver.py`, `post/response.py`, `lumped/reference.py`, `stl_builder.py`, `mesh/acoustic_mesh.py`

## Verification
- `pytest backend/tests`:
  - Sealed and ported validations stay within tolerance: impedance peak/minimum within 2%, SPL below fc within 1 dB.
  - Project save/load round-trip.
  - Wizard boxes mesh without errors.
  - Pipeline CLI end to end on a small ported box.
- GUI smoke test: launch with `python -m speakersim_app`, then:
  1. Use the wizard to make a ported sub.
  2. Drag in the generic 12" driver.
  3. Run at Draft quality.
  4. Check the graphs match `validate_ported_box.py`.
  5. Change the crossover and confirm the graphs update without a re-solve.
  6. Save, reopen, compare.
  7. Import `wiseboxr2.stl` (inches) and confirm the import report and 3D display work.
- Screenshots of each phase's deliverable are shared for review.
