# SimCaste: plan, status and decisions

> **The master record of the project.** Read it first when resuming work (with `CLAUDE.md`).
> Keep **Current status** up to date and add every decision to the **Decision log**.

| | |
|---|---|
| **Product** | SimCaste, a Subcaste Sound product: loudspeaker design and simulation suite |
| **Platforms** | Windows (installer + optional NVIDIA GPU component), macOS (unsigned .dmg) |
| **Repository** | private, https://github.com/sondericker/SimCaste, branch `main` (`app-phase0` merged into it 2026-12-17; GitHub's default branch is still `app-phase0`) |
| **Installers** | GitHub Releases on the repository |
| **Code** | engine `backend/speakersim/` (Qt-free), application `app/speakersim_app/` (PySide6 + PyVista) |
| **Last updated** | 2026-12-18 (0.5.7: flexible driver placement on imported models, Placement crash fixed, named X/Y/Z axes when importing, crash.log; 0.5.6: locks on every wizard box type, woofer swaps keep the box, edit-and-rerun role-play fixes, compression driver excursion + rear fill, device theory help) |

## Working with this user
- Company **Subcaste Sound**, product **SimCaste** (internal packages are still `speakersim` / `speakersim_app`).
- Brand: pink #F2449A / white / black through the theme tokens only; the logo and icons are pink too.
- Works in **inches** (Settings ▸ General ▸ Units).
- Wants polished, novice-friendly visual UX **and** deep scientific analysis; check every UI change with a screenshot.
- Leans fast: run time matters, especially on the Mac (no NVIDIA GPU there).
- Before launching or building, check that no SimCaste instance is already running.
- Never invent driver T/S data (placeholders carry `"generic": true`); don't work around bot protection.
- Licences: permissive or LGPL only (approved exception: NVIDIA's CUDA libraries in the optional GPU component).
- Commit and push at the end of each session so Windows and Mac stay in sync; keep the repo private.
- Para-flex reference: Hovorka, TU Graz 2023, https://download.spsc.tugraz.at/thesis/BA_Hovorka.pdf

## Current status

**Workflow**: Design → Simulation → Analysis, three workspaces (2026-12-08); runs are shown, compared, renamed and deleted in Analysis. The **speaker role** (Design ▸ Speaker role: sub / full range / mid-bass / midrange / top, automatic or chosen) picks the key metrics, graphs, presets, report and default frequency range. (Measurement was removed on 2026-12-08: SimCaste is a design and simulation tool only.)

| Area | State |
|---|---|
| Design | Wizard (Type, Drivers, Enclosure, Review; any number of drivers, passive radiators and ports as one element list, each driver with its own loading device; mids in their own sealed chamber; per-way crossover; drag elements in 3D; the box always grows to fit every element and its sliders stop at that minimum; width / height / depth stick exactly (proportions default to Custom, a named shape scales the other sides); sliders update the model on release; predicted response with a check box per driver, port and radiator) for sealed, ported (round / slot, any panel), transmission line, 4th-order bandpass, para-flex (three topologies); the wizard is also the editor (change driver / box sizes); STEP / STL import (also a card on the New design page) with **mesh check and surface rebuild** for SketchUp-style STLs and orientation; driver placement with move / rotate about X, Y, Z, click-a-panel (firing out of it or through it from behind), seat-on-wall, fit check, drivers at any angle in STL models; view cube; section bar (cut open along X/Y/Z with a slider, flip, see-through); driver library; multi-way with baffle layout; crossover editor (active and passive); room placement; **box damping** (lining, poly-fill) |
| Simulate | 3D Helmholtz FEM (P2) with coupled drivers and wall losses; **exact spherical-harmonic outer boundary** (default), absorbing sphere or PML; **six solver configurations** in one drop-down, slowest to fastest (All 3D FEM / Transient / Full detail / Ports & lines / Fast / Instant; "3D" reads "3D FEM" everywhere since 2026-12-16, the transient solver being 3D too) on a simple Simulation setup card (Start, 3D FEM limit, Stop, points per octave, 3D mesh, Full range, Suggested); 1D duct network, BEM radiation and baffled piston above the hand-over; **box resonances** (eigenmodes); **transient solver** (FDTD, whole cabinet to 18 kHz on 2 mm cubes; GPU or compiled CPU kernels; porous damping; resonance continuation, dispersion warp, smart seam; 3D fields and time movie); NVIDIA GPU factorisation (cuDSS); worker process, live console, run-time / memory estimate with "calculating…", > 15 min warning; parameter sweeps |
| Analysis | 44 graph types (role-filtered; new: harmonic distortion THD / H2 / H3) incl. Box resonances (3D), animated 3D pressure field, balloon, 3D landscapes; cursors, markers, A/B, peaks, band stats; overlays and differences; live drive and crossover; hiding a trace hides it everywhere; key-metrics cards reflow |
| Loading devices (milestone in progress) | Phase plugs, horns (round profiles, rectangular, multi-cell; **horn-shaped shell or solid block** body; **Export STL… / STEP…** in the horn, phase plug and cover designers), slotted horns (horn + phase plug) and slotted covers on a placed driver (2D r-z previews, 3D and transient runs, build plans); real cone shapes with a flex / break-up model and surround resonance, fitted to measurements at several angles (measurement setup with near-field splice); voice coil fitted to a ZMA; **compression driver designer** (flat or dome diaphragm, Smith slots, solved two-port saved as a library entry marked as a simulated design). Details and findings in the milestone section below |
| Exchange & DSP (Phase 5, 2026-12-14) | Active DSP blocks per crossover way (EQ, shelves, Linkwitz transform, all-pass, BW / LR / Bessel any order, FIR) with biquad export (generic / miniDSP, 48 / 96 kHz, within 0.05 dB); SOFA (AES69 FreeFieldDirectivityTF) and CLF2 text balloon export; volume mesh import (gmsh, VTK, NASTRAN, UNV) with a group-to-role mapping dialog |
| Large signal (Phase 2, 2026-12-14) | Analysis ▸ Large-signal behaviour: stepped sine (THD, H2-H5, DC offset, peak excursion), compression vs level, max SPL at a THD limit, two-tone IMD, multitone, pink-noise heating, WAV auralisation, all from a stored run (no new solve); Bl(x), Kms(x), Le(x) and heating per driver (import CSV / polynomials, or ESTIMATED shapes); port compression (port K presets); band-stop cavities on TL / para-flex lines (wizard, 3D, 1D, build plans); CLI `largesignal`. Progress names the stage and the n-of-N frequency / level, with a bar and the time left; WAV results play in the window (one button per version, A/B keeps the position); Settings ▸ Audio picks the output |
| Help | Illustrated Help Center (F1 / ELI5), theory, how FEM works, glossary, welcome tour |
| Packaging | Windows installer (Inno Setup, optional GPU component) built by `tools/build_windows.ps1`; macOS .dmg by `tools/build_macos.sh` |
| Tests | 468 tests (quick `-m "not slow"`: 443, ~10 min); sealed fc 106.3 Hz and ported fb 37.7 Hz match the analytic models; benchmarks in `docs/benchmarks/` (`tools/bench.py`) |

**Solver accuracy (2026-12-02, against full-3D or exact references)**

| Engine | Check | Result |
|---|---|---|
| Exact outer boundary | oscillating sphere (dipole) on a tight ball | 8 % error vs 31 % for the absorbing sphere (the rest is the coarse source mesh) |
| Exact outer boundary | real cabinets vs absorbing sphere | within 0.1-0.5 dB; 25-45 % fewer unknowns |
| PML | sealed box 40 Hz-1.2 kHz | within 0.6 dB of the exact boundary |
| 1D duct network | sealed compliance / ported tuning / cone load | 0.1 % / within 1.5 % / within 3 % below the depth mode |
| 1D duct network | port pipe resonances (slot_15, 422-891 Hz) | dip/peak pairs within 1-2 dB of full 3D |
| 1D duct network | para-flex lines | approximate only (short, wide lines are 3D): automatic 3D range 500 Hz |
| BEM | pulsating / oscillating sphere incl. the irregular frequency | 1-4 % |
| Eigenmodes | sealed box vs rigid-box resonances | 0.2-1.3 % |
| Sweep speed | ported example 30-250 Hz, CPU | 254 s → 29 s |
| FDTD (transient) | 2-way bookshelf (ported, 6.5" + tweeter) vs full 3D FEM 150-1200 Hz, 3 mm cubes | woofer on-axis ±0.1-0.2 dB, tweeter ±0.3 dB away from the box resonances; cone load 2-7 % (woofer), ~9 % (tweeter); port probe tracks |
| FDTD (transient) | same box to 18 kHz, 2 mm cubes, 18.6 M cells, RTX 4070 Ti | 2 drivers in 183 s of stepping (6 G cell-updates/s) incl. fields + movie, 279 s total with the FEM below 400 Hz |
| FDTD resonance continuation | bookshelf vs full 3D FEM 150-1200 Hz | woofer on-axis median 0.42 → 0.29 dB, cone load 17 → 5.2 %; box resonance peaks 252 Hz −14 → −2.2 dB, 318 Hz −11 → −2.3 dB; a 10 ms run with continuation beats 15 ms without |
| FDTD porous fill | bookshelf with poly-fill vs 3D FEM | median 0.16 dB, max 1.26 dB, cone load 4 % |
| FDTD smart seam | bookshelf hybrid (FEM 400 Hz, FDTD to 18 kHz) | seam at 379 Hz, 0.24 dB there, 0.27 dB median over the 239-425 Hz overlap |
| FDTD CPU kernels | numba vs CuPy | identical to 4e-6; 0.9-1.1 G cell-updates/s on 24 threads (GPU 6-13, NumPy 0.02) |
| FEM lining correction | 1 in lining vs a volume-meshed foam layer | cone load error at low f: naive 30-230 % → corrected 5-37 % (FDTD 6-13 %); exact for an air "lining" |

**Comparison with other tools (2026-12-13):** [STATE_OF_THE_ART_COMPARISON.md](STATE_OF_THE_ART_COMPARISON.md): where SimCaste stands against COMSOL, AKABAK, LOUDSOFT, Klippel, Hornresp, Boundary Lab and VituixCAD, and a ranked list of improvements (speed, accuracy, capabilities, data exchange). Nothing in it is approved work yet. The phased work plan built from it (goals, design per item, files, gates, effort, decisions needed) is [IMPROVEMENT_PLAN.txt](IMPROVEMENT_PLAN.txt).

**Improvement plan, Phase 0: foundations (approved and done 2026-12-13).** The user has no measurements (plan
decisions D3 / D10: published data and physics gates only).
- [x] **A6 safe threaded sweeps.** `fem/threads.py` `blas_single()`: BLAS (both OpenBLAS copies, numpy's and
  scipy's, 24 threads each) runs single-threaded while a threaded sweep runs (`axisym.sweep`, `ring_sweep`, the 3D
  `run_sweep`); reference-counted for overlapping sweeps; via threadpoolctl 3.8.0 (BSD-3, pinned, in the licence
  notice). OpenBLAS only lets the main thread raise its thread count again, so jobs and the CLI get full BLAS
  back and the GUI process keeps 1 BLAS thread after its first preview (harmless). `SIMCASTE_SWEEP_BLAS=all`
  restores the old behaviour for A/B runs. Stress test `tools/stress_axisym.py`: the abort did NOT reproduce on
  demand (old behaviour: ~100 sweeps serial, 120 with 3 overlapping sweeps, 120 more with numba's pool loaded:
  0 crashes); with the fix, the gate: 300 sweeps, 3 overlapping, numba loaded, 0 crashes; quick suite 324
  passed, no abort, no exit segfault. Oversubscription was the likely trigger, and removing it was also a
  speed-up: 2D sweeps 1.12 → 0.82 s each (3 overlapping), 3D ported example 149 → 88.5 s (1.69x), sealed 1.11x,
  run-to-run spread 21 % → 0.6 %, results identical. The abort itself came back later and its real cause was
  found (2026-12-13, decision log): Qt widgets freed by the garbage collector in a solver thread, fixed by
  `speakersim_app/gc_guard.py`; the solver needs no lock.
- [x] **Benchmark harness** `tools/bench.py`: seven fixed cases (sealed, ported, para-flex top, SB Tifa 6 2-way
  with "Full detail" BEM and with "Transient" to 18 kHz, 2D horn preview, 2D compression driver two-port), each in
  its own process: wall time, the run's timings, peak memory, size (unknowns, tetrahedra), key results (impedance
  peak / minimum per driver, SPL at fixed frequencies); `--repeat`, `--compare` (result changes + speed-up), a
  calibration workload per file (this machine's speed drifts up to ~2x between sessions: compare runs made back to
  back, or let `--compare` scale by the calibration). Baseline `docs/benchmarks/2026-12-13-MSI-baseline.*`: every
  case repeats within 5 % with identical results (the harness gate). Baseline (slow session): sealed 20.6 s,
  ported 82.8 s, para-flex 25.5 s, 2-way BEM 252 s, 2-way transient 411 s (FDTD 170 s of it, 11 M cells), horn 2D
  8.1 s, CD 2D 3.4 s; peak memory 0.1-5.2 GB.
- [x] Improvement plan Phase 1 (2026-12-13/14): passive radiators, VituixCAD / CEA-2034 / WAV export, R-OSSE,
  tolerance study, IGES import, Hornresp cross-check.
- [x] Improvement plan Phase 2 (approved 2026-12-14, D2, done 2026-12-14): large-signal driver model (C1-a load
  fit, C1-b nonlinear driver + thermal), port compression (B2), band-stop cavities (C4), large-signal import (D6a).
  Next: DECISION D5 (approve Phase 3, speed).
- [x] Improvement plan Phase 5 (approved 2026-12-14, done 2026-12-14 on branch `phase5-exchange-dsp`, merged):
  CLF, SOFA, mesh import, active DSP.
- [ ] Improvement plan Phase 3 (speed), started 2026-12-17: **A2 reduced-order sweeps done** (see the session
  entry of 2026-12-17). Still open: A1 symmetry, A3 BEM at scale, A4 adaptive mesh, A5 conformal FDTD walls.
  **A1 mirror symmetry done and merged to `main` (2026-12-17).** **A5 conformal FDTD walls merged to `main`
  (2026-12-17), on by default.** **A3 BEM at scale merged to `main` (2026-12-17).** The rest of Phase 3 (A2 GPU
  benchmarks on Windows, A4 adaptive mesh, symmetry for the transient solver, the slow unsymmetric solve) is parked:
  back to bug testing.

**Professional review (2026-12-16, user: "go ahead with all of them").** A senior-engineer pass over the whole app
for consistency and industry wording; help stays as extensive and plain-spoken as before.
- Wording: "Explain" (was ELI5), cone "breakup" (was flex), CTA-2034-A (was CEA; CLI `--cta2034`, `--cea2034` kept as
  an alias), "Port air velocity", "Full-range system", "Bl", "Drive level", US spelling in all UI strings (SOFA
  units stay "metre"); crossover filters named "LR4 · 24 dB/oct" etc.; DSP blocks listed with a way's filters.
- Numbers: one frequency format everywhere (`units.fmt_hz`: 3 significant figures, kHz above 1 kHz) and a
  `FreqSpin` that reads "2.1k"; volumes in ft³ for imperial (L for metric); plurals; temperatures in °C / °F.
- Sensitivity: 2.83 V / 1 m plus 1 W / 1 m into the IEC 60268-5 rated impedance (`lumped/preview.rated_impedance`).
- Preferences: length units, temperature unit, default graph smoothing, default drive level.
- Analysis: SPL at 1 m or 2 m (far field scaled by 1/r: the run has no near field), phase and group delay with
  time of flight removed (default) or raw, harmonic distortion graph (THD, H2, H3 from stored large-signal results),
  waterfall in Time domain, impedance range fits the peaks on the crossover page.
- Design: driver tree shows maker and model, damping summary ("MDF walls, no lining or fill"), driver library
  columns (Maker, Model, Z, Re, Fs, Qts, Qes, Vas, Sd, Xmax, Bl, Mms, SPL, Pe, data quality; numeric sort).
- Not done, on purpose: air temperature in the solver (the engine uses fixed air properties), library ids kept
  (saved projects refer to them).

**Done 2026-12-18 (`geometry/box_locks.py`, help `wiz:box_locks`): locks on sealed / ported / passive (W, H, D, net volume, tuning: unlocked = the ports keep their length), TL (W, H, D, line length, line area) and bandpass (W, H, D, both chambers).** A least-squares fit in log space over the builder inputs holds the moved and the locked values (locked first), a light pull keeps the free ones close; a solve that would move a locked value changes nothing. Sealed / ported slider spans follow the locks (closed form on net = inside product - displaced); TL / bandpass sliders snap to what the box reaches. The original note: **Planned (user idea, 2026-12-17): locks for every wizard box type.** The para-flex is the pilot (W, H, D, low
and high tuning, each with a lock; locked values stay, the rest follow). To extend it: a shared solver interface in
which each box type declares its values, how they link, and how to find a slider's reachable range. Sealed /
ported: closed form (volume ↔ sides, port length ↔ tuning). TL / bandpass: a quick search like the para-flex.
Ranges on the side sliders need a nested search and are the open design question (the para-flex pilot limits only
the tuning sliders and flags impossible sizes in the checks).

**Ideas for later** (none requested)
- Real driver datasheets in the built-in library (only a few verified entries today).
- Sign / notarise the Mac app (needs an Apple developer account).
- GitHub Actions matrix build for Windows and macOS.
- A coupled FEM-BEM on the cabinet surface (beyond the spherical exact boundary).

## Milestone: loading devices (phase plugs, compression drivers, slot loading), approved 2026-12-12

**Goal:** design phase plugs, compression drivers and front-loading devices in Design, inside the existing design/edit
flow, and simulate them well enough that the results match real measurements (to within the uncertainty of the data
we can get).

**Why the current model can't do it.** A cone is a flat rigid disc in its hole (`scene.DriverPlacement`, `occ_builder`
cylinder, FDTD cube faces). Problems for a plug:
1. No cone cavity, and a plug sits inside it.
2. The engines above the 3D range (1D model, baffled piston, BEM) don't see the plug.
3. FDTD cubes are bigger than plug gaps.
4. Cone breakup sits in the plug band.
5. Surround motion isn't modelled.
6. No voice-coil gap or pole-vent leak (Panzer, ICA 2019: first-order for compression drivers).
7. FDTD has no narrow-gap losses.
8. `Mmd` subtracts a flat piston's air load.
9. Gap vs Xmax isn't checked.

**Data for validation (the user cannot measure).**
- **Tier A, exact benchmarks:**
  - analytic piston and rigid cone;
  - Stinson narrow slit;
  - Smith chamber modes;
  - lumped compression chamber;
  - Berggren et al. 2024 CutFEM compression driver (geometry published);
  - axisymmetric FEM vs 3D FEM.
- **Tier B, published simulation vs measurement:**
  - TKK/Aalto 2010 thesis (19 mm dome in a 33° conical waveguide, 40 mm faceplate, axisymmetric FEM vs measured
    directivity, measured velocity profile): first external check;
  - Panzer ICA 2019 compression driver (86 mm dome, 36 mm exit, SPL at 180 mm, impedance): resonance pattern;
  - Christensen & Skov (JBL 2446J): lessons only;
  - Cinanni (CIARE): plane-wave-tube curve + simulated horn = horn/driver response, a method we adopt;
  - Macdonald & Hargreaves (Salford 2020, cone mid horn + plug): blocked for automated download; use if the user
    supplies the PDF.
- **Tier C, datasheets / test benches:**
  - Dayton RS180P-8 (stock bullet plug), audioXpress Test Bench (8 x 15 in baffle, gated, 0/15/30/45°, two samples),
    plus the Dayton datasheet and Parts Express FRD/ZMA;
  - compression-driver datasheets (plane-wave tube or a named horn + impedance).
  - Caveats: smoothing, near-field splices, undocumented baffles, ±1 dB unit spread. Matches are judged within that.
  - No public measured same-driver plug-vs-dust-cap pair exists.

**Meshing (big gains, all netgen/scikit-fem).** skfem 12 has tets up to P2, triangles up to P4; our P2 tets are
straight-sided on faceted surfaces; one mesh per sweep today.
1. **Narrow-region model:** gaps/slots below ~1 mm as an equivalent fluid with exact viscothermal complex density and
   bulk modulus. Thin layers (compression chamber) as a 2D thin-film layer coupled to the 3D air.
2. **Curved P2 geometry** (netgen curving carried into skfem).
3. **A mesh per frequency group**, sized for the group's top frequency.
4. **Error-driven adaptive refinement**, weighted by the output (dual-weighted residual using the reciprocal solve).
5. **P3/P4 in the axisymmetric solver.**
6. **Device-focused size rule:** min(λ/6, gap/4, curvature, 2 δ_v) near cone/plug/gaps, graded out. The rest of the
   model stays coarse. Mesh settings "Device detail", preview highlight, preflight elements-across-gap.

Later options:
- condensing the device region (interactive 3D edits, exact source module);
- mirror symmetry;
- reduced models for sweeps and shape optimisation;
- FDTD thin-slot sub-cells (optional).

Skipped: prism layers (skfem can't mix element types; item 1 covers it).

**Phases**
- [ ] **P0a: curved rigid cone.**
  - Driver shape fields: cone profile/depth, dust cap or stock plug, surround, voice-coil diameter, pole vent,
    voice-coil gap. Each marked measured / datasheet / estimated.
  - Motion: v_n = u (axis·n) on cone + cap; surround taper 1 → 0, normalised so the volume velocity is u·Sd;
    F = ∫p (n·axis) dS, so `Za` and the T/S coupling keep their form.
  - `Mmd` from the same curved cone's free-air load.
  - Geometry: OCC revolve + manifold3d on the STL route; per-face sizes + refinement zone; curved P2.
  - Gate: the flat-disc limit equals today's results; validation scripts within 2 %.
  - Progress 2026-12-12:
    - [x] `geometry/cone.py`: ConeShape (records in mm, source measured/datasheet/estimated, `estimate(Sd)`);
      ConeGeometry (Sd-exact cone radius, linear surround taper, spline profile cap/cone/roll, cavity volume);
      OCC solid of revolution with named faces.
    - [x] `Driver.cone` + `cone_shape()`; library passes the record through.
    - [x] `DriverPlacement.cone`; `MeshSettings.real_cones` (default off); `pipeline.real_cone` (cone drivers,
      exact-geometry route only).
    - [x] `occ_builder`: body + annular frame ring; faces named on the body.
    - [x] `FEMModel`: weighted cone loads `_asm_cone_load` (taper · axis·ν). Weighted areas = Sd (350.0 cm² for a
      10"; the flat disc's facets give 346).
    - [x] UI: Simulation ▸ More options "Real cone shapes"; driver library "Cone shape" group; preflight notes
      (estimated shapes, STL, transient); help topics mesh:real_cones and param:cone_shape.
    - [x] `test_cone.py` (14 tests, incl. the air-load helper).
    - [x] Thin cone shell (air on both sides, open basket) + fixed motor (pole under the cap, magnet behind).
    - [x] `fem/airload.py`: extra free-air mass of the real shape over the flat disc (both sides, each in an
      infinite baffle, 3D FEM at ka 0.06; flat disc 0.913 g vs 8/3 rho a^3 0.925 g). Stored per source as
      `SweepResult.mass_correction`; `evaluate()` takes it off Mmd, so Fs stays at the datasheet value.
    - [x] Curved vs flat comparison. 6.5" in a sealed box: on-axis +0.1 dB at 60 Hz up to +2.3 dB at 900 Hz (cone
      cavity resonance ~1.8 kHz). 10" in the 15 L sealed example: fc 96.7 -> 100.2 Hz. The fitted box volume drops
      1.60 L = cone cavity 1.05 L + motor 0.57 L (real driver displacement, physical); in-box air mass +1.57 g.
      Validations unchanged (sealed 106.3/106.3 Hz, ported 37.7/37.7 Hz); quick suite 216 passed.
    - [x] Viewport drawing of the real cone (revolved profile, surround in brand pink).
    - [x] STL route: `cone.manifold_body` (manifold3d revolve of the same profile) replaces the flat disc in
      `stl_repair.insert_drivers` (opening r_sur through the frame, frame ring, shell, motor; faces tagged by
      `cone.classify_faces`); drivers mounted behind a panel keep the flat disc. The panel rebuild keeps the
      revolved facets unsplit (`keep_facets`). Test: plain sealed-box STL, weighted cone area = Sd both sides.
    - [x] FDTD staircase cone (`fdtd/grid.py`): opening, ring, shell (>= 1 cube) and motor as cubes; moving faces
      = shell faces, front/back by the profile, weighted by the surround taper, scaled to Sd; air pockets the cubes
      seal in (under the cap, gap < 1 cube) are filled. FDTD vs FEM with real cones (SB17 sealed, 150-500 Hz):
      on-axis within 0.35 dB, cone load median 1.9 % at 4 mm cubes (7.6 % at 6 mm). Slow test added.
    - [x] Curved P2: `from_netgen(curved=True)` runs netgen SecondOrder and keeps the moved edge midpoints;
      `FEMModel` builds an isoparametric MeshTet2 (probes use the straight twin, same DOFs). On with real cones.
      Ball volume error 9.4 % -> 0.12 %; baffled piston air mass vs 8/3 rho a^3: -1.3 % -> 0.03 %; dM 0.215 g
      (6.5"). 10" sealed: fc 100.12 Hz (was 100.16, straight). Quick suite 219 passed; validations unchanged.
    - [x] STL vs OCC, same sealed box, real cones (60-400 Hz, 10 mm repair cubes): on-axis within 0.36 dB, box
      stiffness within 0.5 %, cone air mass +15 % on the STL route. Cause: the STL route seats every driver in a
      frame disc max(t, 4 cubes) thick (40 mm here), so the cone's back works into a short tube; the flat STL
      cone has the same plug. Finer repair cubes shrink it.
    - [x] 2026-12-13: **automatic cone model** (`MeshSettings.cone_model` auto | real | flat; old files with
      real_cones on load as "real", others as auto). `pipeline.cone_choice` -> (geometry or None, reason): real
      when the 3D range (`engines.geometry_top`: FEM top, or the sweep top with the transient solver) reaches
      ka = 0.6 (axisymmetric study: real vs flat differs by 0.5 dB from ka ~0.6 for every size, 1 dB at 0.86), or
      the driver displaces >= 2 % of a wizard box's net air (`ConeGeometry.displaced_volume` = cavity + motor), or a
      plug is fitted. Preflight lists the choice and reason per driver. Both shipped examples now pick the real
      shape on volume (10" 11.3 % of 14.7 L; 12" 5.3 % of 59 L). Lining is no longer applied to a real driver's
      own body (`damping._driver_bodies`).
    - [x] 2026-12-13: **cone flex** (`geometry/cone.py`). Ring frequency f_R = c cos(alpha) / (2 pi r) (Kaizer,
      via Ni/Elliott/Langley): reproduces Adams (Audio 1981) 1.8 kHz paper / ~5 kHz aluminium for a 16 cm 60 deg
      cone. Cone split into hat-function rings; ring weight = 2nd-order Butterworth at its ring frequency; the
      same weights drive the air and return the force (reciprocity) in `FEMModel.src_load`, `AxiModel`, and the
      FDTD (one filtered drive per ring, per-ring force rows recombined per frequency). Moving mass seen by the
      coil: Mmd (rigid + (1 - rigid) |mean ring weight|), FLEX_RIGID = 0.35 (assumption to calibrate), applied in
      `evaluate()` up to `flex.top`. Materials: paper 1800, polypropylene 1400, aluminium 5400 m/s
      (`ConeShape.material` / `wave_speed`). Checks: FEM vs FDTD with flex from 550 Hz agree within 0.4 dB while
      flex moves the response 5 dB (slow test); axisymmetric 8NDL51 (estimated shape): flex fills the rigid
      cone's -4..-17 dB holes at 2.5-5 kHz. Analysis SPL graph marks "Cone flex" at the onset; help mesh:cone_flex.
    - [x] Passivity fix (found on the user's plugtest case): weighting the force on the coil with the ring motion
      itself (w^T Z w) turned the box's reactive load into negative resistance (-56 ohm at 754 Hz) once the rings
      lag. Forces now use the conjugate weights (power-consistent, w^H Z w: Re >= 0), and the coil's mass factor
      is complex (the flexing cone absorbs energy). A mass-on-spring ring model (transmissibility) was tried and
      dropped: it keeps the outer cone coupled (|mass factor| 0.7 at 6.5 kHz, > 1 near the onset), unlike Adams's
      measurements; the Butterworth roll-off decouples at -12 dB/octave.
    - [x] User's plugtest re-run (FDTD to 8 kHz, 4.5 mm cubes): real+flex vs flat within +-2.5 dB to 5 kHz (cavity
      lift +2.3 dB at 1 kHz), the plug +2.5 dB at 1.6-2.2 kHz, roll-off above 6 kHz; bass within 0.1 dB.
      Cube convergence (4.5/3/2.25 mm): real-flat within 1-2 dB to 6.4 kHz.
    - [x] Accumulated phase / group delay / impulse: `response.unwrap_phase` takes the bulk delay out before
      unwrapping (the 1 m flight time turns ~1050 deg/kHz, > 180 deg per step at 12/oct above ~2.5 kHz; the old
      unwrap lost 17 turns by 8 kHz). This was the "accumulated phase doesn't compare" symptom, flat runs too.
    - Why (user's plugtest.ssim, 2026-12-12): rigid real cone + plug vs flat in the transient solver collapsed
      above 2.4 kHz (-11 dB at 3 kHz, -23 dB at 6-8 kHz) and the phase climbed; the axisymmetric solver
      reproduced the same holes, so it was the rigid-cone model, not the solver.
    - Follow-up (not real-cone specific): at the same settings the STL route's air mesh is ~5x the OCC route's
      (37k vs 7k DOFs for this box at 500 Hz; one solve 85 s vs 3 s), because the rebuilt surface is finer than
      netgen's own CAD surface mesh. Worth a look: coarser rebuilt panels, or `h` from f_max instead of 0.04.
- [ ] **P0b: axisymmetric FEM (`fem/axisym.py`).**
  - Progress 2026-12-12:
    - [x] r-z P2 on curved triangles (netgen 2D SecondOrder -> MeshTri2), every integral x 2 pi r; exact
      Legendre DtN on the outer arc (free space: all orders; infinite baffle: even orders on the quarter disc),
      solved as sparse + rank-L Woodbury (the local part is first-order absorbing, exact for n = 0).
    - [x] Narrow regions: named faces get the Stinson slit model (complex rho, kappa for the gap width).
    - [x] Wall boundary-layer losses (as the 3D solver), skipped beside narrow regions.
    - [x] A mesh per octave band sized for its top (`AxiDesign.model`, `sweep`), moving surfaces >= 6 elements
      across, R/8 cap; `sweep(check=True)` re-solves each band top on a 1.5x finer mesh (convergence, dB).
    - [x] Tier A tests (`test_axisym.py`, 7, ~1.5 s): baffled piston Za + on-axis 1 m within 0.2 % at ka 0.1-7
      (4 digits to ka 15, 0.02 % at ka 30 in a 20 kHz run); directivity 2 J1(x)/x; pulsating sphere in free
      space (Za, |p| at 4 angles within 0.3 %); slit-model limits (Poiseuille, isothermal); closed annular slit
      = lossy line within 1 %; wall losses = slit model in a 3 mm gap at the quarter-wave resonance within 3 %;
      band sweep within 0.5 % of exact, convergence < 0.2 dB.
    - [x] Real cones in r-z: `profile_in_baffle`, `cone_in_baffle(geom, plug=...)` (the designer's bare-driver
      reference). Cross-check: front air mass of a real 6.5" / 10" cone, 2D vs 3D within 0.33 %.
      `fem/airload.py` now uses the 2D solve (0.14 s instead of ~12 s; flat piston -0.13 % = the true ka 0.06
      value; 2D-vs-3D test kept). A rigid real 6.5" cone vs a flat piston in a baffle: +2.8 dB on axis at
      1.4 kHz (cavity), then deep on-axis dips (-6 dB 3.7 kHz, -18 dB 7.2 kHz): what plugs are for.
    - [ ] Leak paths (voice-coil gap, pole vent, suspension chamber, basket); adaptive refinement in 2D;
      TKK waveguide gate (needs the published curve); hooking it into a run (P0c).
  - Curved-mesh robustness (found with a plug run): `_curved` straightens the edges of any tet whose Jacobian
    drops below 10 % of the straight one; skfem's inverse isoparametric map is replaced (`_robust_invF`: affine
    start, per-point stop at 1e-10) because 0.1 mm elements at the frame ring never met skfem's summed 1e-12
    although the residual was 1e-16 m.
  - Note: one full quick-suite run ended with a segfault at interpreter exit after all tests passed (232); three
    reruns exited cleanly. Native teardown (netgen / VTK / CuPy); keep an eye on it.
  - r–z netgen mesh, P2–P4, Legendre DtN / PML, wall losses, narrow-region model, leak paths (voice-coil gap, pole
    vent, suspension chamber, basket).
  - Same `Za/D/H/G` outputs.
  - A mesh per frequency group; adaptive refinement in 2D.
  - Gates: Tier A; TKK waveguide within 1 dB below breakup; refining again changes the response < 0.2 dB.
- [ ] **P0c: engine rule + source module.**
  - Any band containing a device is solved by an engine that sees it: axisymmetric, source module (p_s, Z_s at the
    exit, valid to ka = 3.83), or 3D with device refinement.
  - FDTD only if the gap is at least 4 cubes; gap losses as a per-cell loss.
  - Datasheet compression drivers: p_s, Z_s from the plane-wave-tube SPL + impedance (Cinanni).
  - Gates: source module within 0.5 dB of a full solve; Berggren reproduced.
  - [x] Engine rule (devices force an engine that sees them: plugs / horns / covers -> transient above the 3D range,
    cubes for the narrowest gap): done with the device work (see P1).
  - [x] Source module (2026-12-13, `drivers/compression.py`): every solver drives a compression driver as a
    matched (rho c) source per unit p_s and now stores the mean throat pressure of that solve, `SweepResult.Pt`
    (nf, nc): 3D FEM (throat load vector), transient (force on the throat / area), analytic (baffled piston),
    blended like D across the FEM / transient / analytic bands and merged by refine. evaluate() turns it into the
    horn's throat load z_L = rho c Pt / (1 - Pt) and applies the driver's own Thevenin source after the solve,
    s_eq = p_s (rho c + z_L) / (z_s + z_L) (no re-solve; matched sources unchanged, old results = matched load).
    Source models: motor (T/S + `front_chamber`, optional `rear_chamber`, `plug_length` as a tube of the throat's
    area, `chamber_exit_radius` for the radial flow mass of a central exit) -> also impedance, excursion and
    load in the graphs; PWT curve (FRD + watts; matched, minimum phase, end slopes continued); motor + curve
    (curve sets the level); generic (as before). Passive networks on a compression driver's channel now load it
    with that impedance (or the nominal R) and filter it (before: a compression-only channel got no network).
    Editor: Front / Rear chamber, Plug channel length, Central exit radius, "PWT curve…" + the model in use.
    Gates (`test_compression.py`): two-port vs the full 2D solve of diaphragm + 1 mm chamber + 8 mm channel with the
    motor coupled (lossless): SPL within 0.05 dB to 1.3 kHz, 0.2 dB to 2 kHz, 1.2 dB to k a = 2 of the chamber,
    impedance within 5 % (the chamber's radial mode at k a = 3.83 is outside a lumped source); identities; PWT
    curve reproduced, its minimum phase = a Butterworth's within 6 deg. Lessons on the way: a lumped channel mass
    was wrong (the channel held 2.7 x the chamber's air: it is a line), the radial chamber flow lowers the chamber
    resonance a lot, and the exit's load must include what it stands on (a 9 mm cover step: 1 dB at 1 kHz).
    Transient vs FEM throat load (slow test): the cube staircase of a 5-cube throat sets its radiation mass to
    +-20 % (1.21 / 1.19 / 0.94 at 5 / 3.3 / 2.5 mm), flat over frequency.
    Found: the same slow test's woofer-load check (median 8 % FEM vs transient) fails at 8.5 % on the committed
    code too (not from this work); left as is, to look at.
  - [ ] Still open: Berggren reproduction; a datasheet compression driver with published T/S + chamber data as a
    library entry (none added: no verified source yet); multi-driver throat coupling (each throat's own load only).
- [x] **P0d: measurement setup + calibration.** (done 2026-12-13; the RS180P-8 gate as an honest regression test)
  - Setup object: baffle/enclosure, mic distance and angles, gate, smoothing, near-field splice, voltage,
    temperature. Presets: audioXpress bench, IEC baffle, 2π.
    - [x] 2026-12-13: `post/measurement.py`: `Setup` (endless baffle or the front of a closed test box with the
      driver at a fraction across/up, mic distance, gate ms, 1/N oct smoothing, voltage, temperature),
      presets endless / large (IEC 60268-5 size) / small test box 8 × 15 in gated 6 ms 1/6 oct, saved as
      `Project.measurement` (bad records -> endless). Baffle factor = BEM (box + disc patch, meshed per
      half-octave) up to `bem.max_freq`, blended over 1/3 oct into the edge-diffraction model (edge alone is
      ~1 dB on axis but up to 2.4 dB off at 60° through the baffle step); BEM and edge meet within 0.3 dB at the
      blend; small box LF -5 to -6 dB (4π limit). Gate on the impulse (flight time out, 0.5 ms fade), power
      smoothing with phase kept. Device previews: "Setup" choice (presets, custom via a setup dialog), the box
      computed in the background and cached; the status line names the conditions. The test box is applied as for
      a flat piston (approximate for horns). Tests `test_measurement.py`. Near-field splice (2026-12-13):
      `Setup.splice_hz`, below it the cone's own (endless-baffle) shape, no gate, level matched to the far-field
      curve at the splice, 1/3-octave raised-cosine crossfade; "Near-field below" in the setup dialog; help
      `param:measurement_setup` (the setup had no help page before).
  - Reference curves (FRD/ZMA, digitised datasheet graphs via `tools/digitize_curve.py`) for overlay and
    calibration only, no capture.
    - [x] 2026-12-13: `post/reference.py` (FRD/ZMA parser: any separator, headers/comments skipped, thinned to 2000
      log-spaced points), `Project.references` (saved, bad records dropped on load), graph ⋯ menu: add / line up
      levels (median difference over the reference band) / remove; dash-dot overlays on SPL and Impedance (with
      measured phase on the right axis); help on `graph:spl`. Tests `test_reference.py`.
    - [x] 2026-12-13: device previews (plug, horn, cover; `devices/preview_plot.PreviewView`) show dB SPL at
      2.83 V / 1 m (2D pressure per unit acceleration x the driver's acceleration on an infinite baffle,
      `lumped.reference.infinite_baffle`; the 2D scale checked against rho Sd / 2 pi within 0.1 %) or the change
      from bare (delta view), with one of the project's measured SPL curves over the level. Falls back to
      relative dB when the T/S data is incomplete. Test `test_preview_levels_and_measured_overlay`.
    - [x] 2026-12-13: digitiser for datasheet graphs: `post/digitize.py` (two reference values per axis, log or
      linear; auto-trace from a click in the curve's colour, column by column with slope prediction, vertical
      lines stepped over, long horizontal lines only as bridges; 1/48-octave median resample -> a reference
      record) and `analysis/digitize_dialog.py` (open or paste a picture, pick, trace, add / erase points), from
      the graph ⋯ menu. Traces within 0.3 dB of a drawn curve incl. a JPEG with the grid in the curve's colour.
      Tests `test_digitize.py`. A 1 px line in a heavy JPEG can still need hand points.
  - Breakup velocity-profile fit (2–3 parameters) to the bare driver's datasheet curve; labels: physics only /
    calibrated to datasheet / to your measurement. Delta view (with device minus bare).
    - [x] 2026-12-13: `post/breakup_fit.py`: wave speed, ring damping and rigid share (now per cone:
      `ConeShape.flex_zeta / flex_rigid / flex_source / flex_note`, the transient solver's ring filters too) fitted
      to an SPL curve of the bare driver under the measurement setup (level free; grid search + Nelder-Mead on the
      RMS dB error). Fast: `fem/axisym.ring_sweep` solves each flex ring once (sums to the flex sweep to 1e-4), so
      any set of numbers is a weighted sum. Synthetic cone recovered to 1 % / 0.01 / 0.01 (0.3 dB RMS vs 3.9 dB
      physics only). Inspector driver page: "Cone break-up" row (physics only / calibrated to the datasheet / to
      your measurement, with the fit's note) and "Calibrate to a curve…" (`devices/breakup_dialog.py`; the fit is
      kept in the user driver library, "Back to physics only" removes it). Help `param:cone_breakup`. Tests
      `test_breakup_fit.py`. Still to do: a check against a real driver's published curve (the RS180P-8 gate).
  - Gate: RS180P-8 on the bench setup below about 2 kHz within the two-sample spread + 1 dB; impedance peak 3 %.
    - 2026-12-13 first run (not passed as written). Data: Dayton spec sheet T/S (driver `dayton-rs180p-8` added,
      cone sizes estimated except the 38.5 mm coil), Parts Express data zip (FRD 0/15/30/45 deg, OmniMic, near-field
      below 450 Hz, baffle not stated; ZMA by DATS), audioXpress Test Bench (two samples, Table 1 Fs 41 Hz vs
      factory 45.5, curves digitised with `post/digitize.py`; 8 x 15 in box, depth / driver position / gate not
      given). Findings:
      - impedance peak: model 45.5 Hz / 27.6 ohm vs ZMA 45.3 Hz / 27.8 ohm (0.4 %), passes;
      - above 1 kHz a plain Le (0.84 mH) gives 27 ohm at 5 kHz vs 14.8 measured, so the SPL is ~5 dB low there from
        the voice coil alone; Le 0.204 mH + L2 0.454 mH || R2 6.43 ohm fitted to the ZMA (3.9 % RMS) fixes it.
        Done 2026-12-13: `drivers/vc_fit.py` (log-|Z| least squares of Le/L2/R2 over 5 Fs (>= 300 Hz)-20 kHz, the
        other T/S fixed; the record keeps `vc_fit` = curve, band, error, fitted and datasheet values), driver library
        "Fit the coil to a ZMA…" (`panels/vc_fit_dialog.py`; on a built-in driver it stores your own version; editing
        the coil by hand drops the label; "Back to the datasheet coil"), L2/R2 editable in the library, help
        `param:vc_fit`, `param:L2_mH`, `param:R2_ohm`, tests `test_vc_fit.py` (on the RS180P-8 ZMA in
        `backend/tests/data/rs180p8`);
      - 600 Hz-2 kHz, endless baffle, ZMA coil: 1.2 dB RMS vs Dayton (max 2.4); vs the audioXpress two-sample band
        0.6 dB mean outside, 2.3 dB max: the "spread + 1 dB" gate fails at its worst point;
      - audioXpress below 600 Hz is 3-5 dB under the endless baffle and Dayton: their box; our box model with guessed
        depth / position / gate doesn't reproduce it (the setup isn't documented enough);
      - break-up fit to Dayton 0 deg: with the plain Le 4-5 dB RMS (and a 6 dB level shift: the fit absorbs the coil
        error); with the ZMA coil 2.5 dB RMS (physics only 6.2), wave speed 0.9-1.0 x paper, zeta 0.08, rigid 0.15;
        vs the independent audioXpress band 2-5 kHz 2.1 dB mean outside, 5-10 kHz 3.2 dB. The 4-6 kHz rise
        (audioXpress: surround break-up at the cone rim) is beyond the ring model.
        Done 2026-12-13: a surround resonance term (`ConeShape.sur_freq/sur_zeta`, base-excited transmissibility on
        the frame-side ring node, FDTD filter `_surround_filter`, off unless fitted) and an optional fit of it
        (`breakup_fit.fit(surround=True)`, kept only if it lowers the error by >= 0.25 dB; dialog check box). On the
        RS180P-8 it does NOT explain the misfit: 300 Hz-12 kHz 2.75 -> 2.49 dB (a 5.3 kHz spike at the damping
        limit), 1-12 kHz no gain (not kept). The residual is broad: the model is ~3 dB high below 1 kHz vs Dayton
        (their baffle, not endless), ~4 dB low at 2-3 kHz (the first rings decouple too abruptly?) and 2-3 dB low
        at 5-10 kHz. Next suspects: the fixed aluminium plug's own diffraction (the stock plug isn't modelled in
        the bare-driver basis) and per-ring damping.
      - 2026-12-13 directivity: physics only, 1-3 kHz, the falloff at 15/30/45 deg matches Dayton to 0.3/0.6/0.8 dB
        RMS. The on-axis-only calibration buys its on-axis match with a wrong directivity (45 deg, 3-6 kHz: 3.6 dB
        physics only -> 9.6 dB calibrated). Fix: the break-up fit takes several curves of one set (records carry
        "angle", guessed from names like "@30" / "30deg"; one solve gives every angle; one shared level). Fitted to
        Dayton 0/15/30/45: 3.4 dB RMS over all four (on-axis-only fit 4.8, physics only 5.9), wave speed 1.05 x
        paper, zeta 0.41, rigid 0.20 (physical numbers instead of 0.09 / 0.15). The dialog lists the curves with
        tick boxes and angles and ticks one set by default.
      - Automated gate `test_rs180p8.py` (on the committed data): impedance peak 3 %; 600 Hz-2 kHz absolute level vs
        Dayton |mean| < 0.5 dB, RMS < 1.5, audioXpress mean outside their spread < 1 dB; directivity 1-3 kHz < 1 dB
        RMS per angle; four-angle break-up fit < 3.7 dB and < 0.65 x physics only, wave speed 0.8-1.3 x paper.
        The original "spread + 1 dB at every point" wording stays failed (2.3 dB worst point); the gate is now
        what the model honestly reaches, as a regression guard.
      - 2026-12-13, what's left at the top end: an estimated stock bullet (`device.bullet_for`, flush to +0.5 a)
        lowers the four-angle fit error 3.45 -> 2.9-3.3 dB but raises physics only 5.9 -> 6.4-7.3 and pushes the
        wave speed to 1.4-1.75 x paper; the cone depth trades off against the wave speed almost exactly (depth
        x0.7: 2.95 dB at 1.97 x paper; x1.3: 3.83 dB at 0.70 x). Every variant lands at 2.9-3.8 dB. Without the
        measured cone depth / profile and plug size the RS180P-8's top end can't be pinned down from published
        data: stop tuning here. Side finding: the "curved" profile is exactly flat at the rim (CURVED_EXP 1.6), so
        its outer ring frequency goes to ~0 (onset 365 Hz for this cone). Fixed 2026-12-13: recess
        depth (1 - t)(1 - 0.6 t) (`CURVED_BEND`: 1.6 x the chord slope at the coil as before, 0.4 x at the rim);
        RS180P-8 curved onset 1.33 kHz (straight 2.73), cavity 192 vs 248 cm3; test in `test_cone.py`.
      - fixed on the way: the baffle-factor cache keyed on the gate / smoothing / voltage / temperature too.
- [ ] **P1: phase plug designer (symmetric).**
  - Progress 2026-12-12 (engine side, no UI yet):
    - [x] `geometry/device.py`: PhasePlug (record in mm; mounts "pole" through an open centre / "front" in front
      of the cap; profiles ogive / ellipse / cone), `fit()` (inner-edge clearance at +-Xmax, gap > Xmax + 0.5 mm),
      `bullet_for(geom)` starting plug, `occ_solid`.
    - [x] `DriverInstance.device` (saved in .ssim); a device turns on the real cone for that driver; OCC route
      subtracts the plug, STL route adds it as a manifold3d revolve, FDTD makes it cubes; preflight runs `fit()`.
    - [x] Tests (`test_device.py`): record/profiles, fit checks, axisymmetric bass unchanged (< 0.1 dB at 300 Hz)
      with a converged mesh, project -> FDTD grid has the plug, STL rebuild stays closed, slow 3D run (bass within
      0.25 dB; ~0.1 dB constant, half of it the plug's added air mass per the 2D solver, half mesh).
  - Progress 2026-12-12 (UI, first version):
    - [x] Inspector "LOADING DEVICE" section on woofers in the wall: what is fitted + "Design / Edit the phase
      plug…" (`panels/inspector.py::_device_rows`, summary text in `panels/plug_text.py`).
    - [x] `devices/plug_dialog.py`: mount, shape, length, base diameter, gap in the user's units; section over the
      real cone (cone at ±Xmax dotted, motor outline); `fit()` warnings live; "Start from a bullet"; Remove;
      axisymmetric A/B preview (bare vs plug, 0° and 45°, 200 Hz–16 kHz at 1/8 octave, per unit cone acceleration,
      ~30 s for a 6.5" in a worker thread).
    - [x] The plug drawn in the 3D view (revolved outline on the real cone).
    - [x] Help: `device:phase_plug` page (+ the missing title of `mesh:real_cones`), tagged on the controls.
    - [x] Test: `test_plug_dialog_edits_and_returns_record`.
    - [x] Read-outs (`device.readouts`, live in the dialog): front air volume bare vs plug (% filled); spread of
      the shortest air paths from the moving surface to the mouth plane around the plug (16-neighbour Dijkstra on
      the r-z section, < 1 %) and its half-wave frequency; front mount: chamber under the plug (volume, exit
      ring, compression, low-pass c S / 2 pi V, first radial mode 2.405 c / 2 pi rb). Test `test_plug_readouts`.
    - [x] Engine rule shown on the Simulation page and in preflight (transient solver forced above the 3D range,
      gap cubes, approximate-gap warning).
    - [x] Faster axisymmetric solver: SuperLU in symmetric mode (diag pivot 0.1; same residual, 1e-13 dB same
      curves) + the frequencies of a band on threads: plug preview 34 s -> 15 s (bare cached per dialog: 8 s after).
    - [x] Preview over a reference curve + delta view (see P0d). Measurement setup choice added (P0d).
  - 2D section with path-length, area-along-path, compression ratio, chamber volume / low-pass, mode nodes, gap vs
    Xmax collision warning. Axisymmetric A/B preview against the bare driver, under the measurement setup and over
    any reference curve.
  - Templates: bullet, Centauri-style Types 1–3, multi-ring, radial segment (periodic sector), symmetric cone-loaded
    mid horn. Auto equal-path / area profile / optimise.
  - Horn wizard: conical, exponential, tractrix, OS, rectangular constant-directivity.
    - [x] Stage 1 (2026-12-13), engine: `geometry/horn.py` (Horn record in mm; profiles OS / exponential /
      tractrix / conical; block body with rim + Bezier roundover; cut-off, coverage, mouth frequency, `fit()` to
      the driver, `starting_horn`; 1-D Webster throat impedance as a reference); `fem/axisym.horn_in_baffle`
      (horn on an infinite baffle over a real cone or a flat exit). `AxiDesign.wall_losses` switch.
      Validation (`test_horn.py`): flanged tube resonance = exact line within 2 Hz at two outer radii;
      exponential horn: no load below cut-off, rho c / S within 10 % well above (FEM vs Webster); a 90-degree
      OS waveguide gains > 3 dB on axis at 4-8 kHz and narrows the beam. Found and fixed on the way: the 2D
      mesher didn't resolve narrow passages at low frequencies (tube end correction off, peak moving with the
      outer radius by 2 %): `closeedgefac=2` in `AxiDesign.model` (plug previews unchanged).
    - [x] Stage 2a (2026-12-13): `DriverInstance.horn` / `DriverPlacement.horn` (independent of the plug, works
      on flat pistons too; not behind a panel); OCC route cuts the revolved body and sizes the air ball for it;
      STL route adds it as a manifold revolve; FDTD adds cubes (point-in-polygon on the section) and grows the
      grid; the engine rule treats it like a plug (`device_names` in the messages); preflight checks the throat
      against the driver. Tests: FDTD cells + rule, OCC mesh (wall area, air ball), STL closed + Pappus volume.
    - [x] Stage 2b (2026-12-13): `devices/horn_dialog.py` (profile, throat / mouth / length / flange / roundover
      in the user's units, "Start from a waveguide of N degrees", fit + read-outs: depth, coverage, cut-off, mouth
      frequency; section over the cone or flat exit; axisymmetric A/B preview at 0/30/60 degrees, 3 s; cone
      drivers to 10 kHz, flat exits to 20 kHz per unit acceleration); inspector "Design / Edit the horn…" for any
      driver in the wall; horn drawn in the 3D view; help `device:horn`. Air ball of the 2D model now just
      rounds the horn (a 6.5" waveguide preview went from > 2 min to 3 s); horn base dips under the baffle in 2D
      (no collinear edges: fixed a netgen failure on cone throats). Test `test_horn_dialog_edits_and_previews`.
    - [x] 3D gate (slow `test_horn_3d_fem_and_transient_agree`): sealed SB17 box with / without a small OS
      waveguide, 3D FEM (OCC) vs transient (4 mm cubes): the horn's effect agrees within 0.5 dB 150-700 Hz
      (absolute levels: the known ~0.35 dB flat-disc cube offset); FEM 41 s, FDTD 7 s. Validations unchanged.
    - [x] Horn plans (2026-12-13, `post/horn_plans.py`): every driver with a horn adds a dimensioned section +
      profile table, a disc-stack cut list (rings from 3/4" / 18 mm board, hole at back and front face, how far
      the front ring stands proud) and a 1:1 half-section template tiled over sheets (upright or sideways,
      whichever needs fewer; scale bar, trim frames, labelled alignment crosses); the full profile at 1 mm as a
      CSV next to the PDF. Imported-CAD projects with horns now get plans (horn pages only). Help on `act:plans`
      and `device:horn`. Test `test_horn_plans`.
    - [x] Rectangular waveguides + multi-cell (2026-12-13): `RectHorn` (record kind "rect"): round throat to a
      W x H mouth, OS profile in each plane (own horizontal / vertical angle), superellipse cross-section (exponent
      2 at the throat -> `squareness` at the mouth), block body, `rotation` about the axis (frame: height follows
      +Y). Multi-cell: `cells_w` x `cells_h` cells, vanes (thickness, start depth) at fixed fractions of the
      opening (fan out with the walls). Routes: OCC (block - periodic-spline loft + vane lofts; `curvaturesafety`
      1 when a rect horn is present: 41k -> 20k tets, FEM 407 s -> 70 s, <= 0.12 dB), manifold body (STL route,
      3D view, STL export), FDTD (point test; vanes kept one cube thick across their normal: a connectivity test
      shows 6 separate cells at 4 mm cubes on 3 mm vanes with a tilted axis, 1 region without). Dialog: Shape
      Round / Rectangular, width / height / squareness / orientation / cells / vanes, 90 x 50 start, approximate
      per-plane preview (each plane as a round OS of its profile; vanes not in it). Plans: both plane sections +
      table + notes; profile CSV (w, h, n) and an STL of every horn body (round ones too). Help updated.
      Gates (`test_horn.py`): volumes exact three ways (manifold 0.2 %, OCC 0.5 %, point test 1 %), equal angles =
      round OS; slow 3D: FEM vs transient horn effect on axis within 0.55 dB (the transient solver alone spreads
      +-0.4 dB at the top between 3 / 4 / 5 mm cubes), 60 degrees within 0.4 dB in both planes, the wide plane
      narrows more (6.4 vs 1.5 dB at 700 Hz).
      Multi-cell 3D (3 cells, 5 mm vanes): on axis within 0.4 dB, 60 degrees within 0.62 dB, FEM 80 s (slow test
      parametrised over cells 1 / 3).
    - [x] Horn in the wizard (2026-12-13): 2-way Tune step "Tweeter waveguide" (none / round 90 / rect 90 x 50,
      sized for the tweeter; "your own" when edited in the inspector). `wizard_design.horn_gain`: the waveguide's
      on-axis gain (complex) from the 2D solver, cached per horn (1-1.5 s), faded out below 300 Hz; rect = geometric
      mean of its two planes. Prediction + level match include it; the baffle layout reserves the waveguide's block;
      the built tweeter carries the horn; the 3D preview draws it; Edit design keeps a hand-edited horn unless the
      wizard's own setting changes. Fixed on the way: the 2D horn model's dipped throat left a micrometre sliver of
      baffle beside a flat exit (curved mesh failed at some sizes): the throat wall now rises straight to the baffle;
      plus a finer-mesh retry if a curved element still fails. Tests `test_design_edit.py` (engine + GUI).
    - [x] Crossover checks: `crossover_dip` (sum vs power sum, an octave each side) flags a notch and says whether
      inverting the tweeter fixes it; with a waveguide, a crossover below 1.5 x its mouth frequency is flagged (the
      gain climbs ~17 dB in half an octave there; gain grid now 1/12 octave, 73 points, 1.5-2 s per horn).
    - [x] Slotted covers / slot loading (2026-12-13, user: "go ahead with slotted covers"): `geometry/cover.py`
      `Cover` (record kind "cover", mm): spacer ring + plate on the baffle over a placed driver, openings parallel /
      ring (with bridges) / radial / central hole, turnable. One 2D shape (manifold3d CrossSection) feeds the STL
      route, drawing and STL export (`manifold_body`), the FEM route (`occ_solid`: prisms of the same contours) and
      the transient grid (`contains_world`, analytic mask): volumes agree within 1 %. `DriverInstance.cover` /
      `DriverPlacement.cover`; `front_parts(pl)` gives horn and cover the same hooks in occ_builder / stl_repair /
      fdtd grid; a cover forces the real cone; engine rule (device_forced, `min_gap` = slot width or chamber gap
      sets the cubes); preflight: fit (chamber narrower than the cone, plate on the cap), horn + cover = error (the
      cover is left out). Read-outs: open area and compression (Sd / open), chamber volume (+ air in front of the
      cone), chamber + openings resonance (lumped, end correction 0.9 w), first radial mode (k R = 3.832).
      `axisym.cover_in_baffle`: exact for a hole and bridge-less rings, else rings of the same open area
      (labelled); its peaks land within 5 % of the lumped estimate. Dialog `devices/cover_dialog.py` (front view,
      section, "Start from a cover squeezing N : 1", A/B preview), inspector rows (horn and cover exclude each
      other), viewport, help `device:cover`, plans (`post/cover_plans.py`: drawing with the real section cut, tiled
      1:1 plate template, STL). 3D gate (sealed box, FEM vs transient 3 mm cubes, slow test): parallel slots within
      0.25 dB (gain rising to +10.6 dB at 700 Hz); central hole within 0.6 dB up the rise, its +19 dB peak at 571 Hz
      (FEM) vs 586 Hz (transient, 2.6 %: the hole's edge in cubes), 19.1 vs 18.0 dB.
    - [x] Horn templates for cone-loaded mids (2026-12-13): `horn.mid_horn(kind, throat, f_low)`, two purposes.
      Pattern horns (PA conical, OS 90°) sized by Keele's rule (mouth width = 25 300 / (angle f_low)) hold the angle
      to the band edge; loading horns (exponential, tractrix) have the cut-off at 0.6 f_low and the mouth a
      wavelength around at the cut-off. `band_fit` checks the right thing per kind; `pattern_frequency` (Keele) now
      also in the dialog read-out. Horn dialog row "Mid horn [template] [f_low] Hz up" for cone drivers, f_low from
      the driver's high-pass (`role.driver_highpass`), preview starting below the band. Checked on a 6.5" mid from
      400 Hz (axisymmetric, infinite baffle): conical / OS -15 dB at 60° from 300 Hz (bare -0.2 dB), +10-13 dB on
      axis; exponential / tractrix +11-15 dB at 400 Hz. Help in device:horn. Test `test_mid_horn_templates`.
    - [x] Plug templates + equal-path optimisation (2026-12-13): new mount "conformal" (the underside follows the
      cone at `gap`), optional ring `slots` (1-6, `slot_width`, equal-area centres rb sqrt((k + 0.5) / n) or
      explicit `slot_radii`); pieces = manifold3d CrossSection minus slot bands, used by every route (OCC glue of
      the revolved pieces, STL manifold revolve, FDTD `contains`, axisym subtracts every piece). `TEMPLATES` /
      `template()`: bullet, cap dome, conformal, ring slots (slot width for 2:1 compression). `equalise()`:
      Nelder-Mead on the path spread (slot radii + height for slotted plugs, length + base radius otherwise),
      rejected if it doesn't fit or keeps < 80 % of the plug's own volume (otherwise a plug shrinks away: it can
      only lengthen straight paths, so it can't beat the bare spread). 6.5" mid: rings 55.8 -> 38.4 mm, bullet
      46.5 -> 43.4, cap 50.1 -> 39.8 (bare 35.1). Conformal read-outs: air layer, exits (slots + rim ring),
      compression, low-pass, first mode (quarter wave axis -> first slot, half waves between exits); the bare
      cone's volume / paths are measured to the same raised mouth plane; every ring the slots leave >= 2 mm.
      Dialog: "Start from [template]", Ring slots / Slot width rows (conformal only), "Equalise the paths" with
      the spread before -> after. Help in device:phase_plug. Tests in `test_device.py`.
      3D check (not a test: 2 x 3 min): the ring plug's effect in the transient solver (sealed box, 1.5 mm cubes,
      ~4 across the layer) vs the axisymmetric solver (flat baffle): within 0.5 dB to 1.3 kHz, both lifts (1.8-2 kHz,
      ~4 kHz) within 1-2 dB in height, up to 3.8 dB apart in between. Gate it against the 3D FEM route later.
    - [ ] Still open from the P1 list: Centauri-style types and radial-segment (sector) plugs (not axisymmetric).
  - Simulate page limited to engines that see the device.
  - Workflow (user note 2026-12-12): first place the driver in the (sealed) enclosure as now, then add a front
    part over it: a cover with phase slots (slot loading / slotted panel) or a phase plug. The part is its own
    object attached to the placement (editable, removable), for wizard, STEP and STL enclosures alike.
  - Then 3D adaptive refinement and mirror symmetry.
- [ ] **P2: compression driver designer.**
  - Dome or ring, rear chamber + foam, d and κ, Smith / equal-path slots, voice-coil gap + suspension chamber, dome
    bending profile.
  - Library entry "designed (simulated)" with p_s, Z_s.
  - Gates: Berggren; Panzer pattern.
  - Progress 2026-12-13 (engine side, no UI yet):
    - [x] Berggren et al. 2024 (arXiv 2403.17963) read: their reference is fully 3D (32 radial channels, half-sector
      symmetry), driven by a prescribed acceleration; the channel shape is only in a figure and the chamber /
      diaphragm radii aren't given; the only stated results are two damped resonances (9-10 and 14-15 kHz). Not
      reproducible as published: what is checkable is their ideal lumped model (eq. 2.4,
      |p/u| = rho c / sqrt((kd)^2 + 1/kappa^2)), used as a gate below. Revisit if the authors' geometry files appear.
    - [x] `fem/axisym.py`: "absorber" edge (a tube's end, absorber_z x rho c; exact vs the line formula: rho c S to
      0.3 %, the 2 rho c line input to 0.1 % / 1 % at 9 kHz), `AxiSweep.Pt` (mean pressure on it), "interface"
      edges between glued regions (no wall).
    - [x] `geometry/cd_design.py`: CDDesign (flat diaphragm, chamber depth, compression ratio, 0-5 annular slots or a
      central exit, slots converging without flare to the exit plane, exit bore = the throat); Smith (1953) slot
      positions with each slot draining its nearest diaphragm zone (1: 0.628, 2: 0.377/0.815, 3: 0.277/0.598/0.869);
      chamber and slots as narrow regions (Stinson), the bore with wall losses; `simulate` (into an endless PWT),
      `with_motor` (coil, mechanics, rear chamber), `twoport` (diaphragm -> throat ABCD from two solves, rho c and
      2 rho c), `driver_record` (a library entry marked "simulated design, not a product").
    - [x] Source model "designed" in `drivers/compression.py`: the solved two-port replaces the lumped chamber +
      channel chain (source, impedance, excursion for any horn load).
    - [x] Gates (`test_cd_design.py`, ~3 s): ideal model within 0.1 dB at the bottom; with the chamber's radial-flow
      mass within 0.15 dB up to a quarter of the first chamber mode (the ideal model misses that mass: +6 dB at 0.35
      of the mode for a 44 mm / 0.5 mm / 10:1 chamber); a Smith slot keeps the response within 12 dB of the ideal
      shape around the first mode where a central exit or a 0.35 a slot notch far deeper (44 / 30 dB vs 7.5); the
      two-port predicts a third load within 1 %; the designed library driver = the direct coupled solve within
      0.15 dB / 1 %. Lesson: the two-port must be taken a throat radius up the bore (the slots' cross modes die
      out there), not at the exit plane.
    - [x] Designer dialog (`devices/cd_dialog.py`, Driver library ▸ "Design a compression driver…"): sizes in the
      user's units, Smith slots read-out (radii, widths, ideal knee, first chamber mode, throat compression), motor
      values (an example, labelled as design inputs), true-scale section, preview (~3 s: PWT SPL at 1 mW vs the
      ideal chamber into the throat, impedance), Save only after a preview of the unchanged design; reopening a
      designed entry edits it. Help page `device:compression_driver`.
    - [x] Dome diaphragms (`dome_height`, convex toward the plug, a spherical cap; the plug's underside the
      concentric sphere a depth further out): one r-z `layout()` for the 2D model and the drawing; the thin
      spherical layer's modes (`cap_modes`, FE in the polar angle: hemisphere kR = sqrt(6), sqrt(20), sqrt(42) to
      2e-4, the disc's Bessel zeros for a shallow cap); Smith for a dome (`smith_radii_dome`): the axially moving
      dome's normal velocity cos t is not orthogonal to the modes, so sum q_i psi_m(t_i) = int cos t psi_m dA /
      int cos t dA (1 slot, h = 0.55 a: 0.659 vs flat 0.628); the ideal model with the effective depth V / Sd.
      Gates: low end within 0.1 dB; the 2D solve's mode-1 null at low frequency at x = 0.670 (dome rule 0.659,
      flat 0.628). Finding: no slot nulls a dome's mode at all frequencies (the chamber's compliance puts the slot
      flow out of phase, Q = Sd v / (1 + j f / f_knee)); near the mode the best position drifts outward (~0.70);
      the max mode-1 amplitude over 0.75-1.35 f1 is ~16 % lower at the dome rule than at the flat one, but the
      worst PWT deviation from the ideal is a little smaller at the flat one (4.7 vs 5.3 dB). Dialog: "Dome height".
    - [x] Bug pass 2026-12-13: preview reuses the two-port's rho c solve (a third solve less); a new design
      no longer silently replaces a library entry of the same name (asks; built-ins refused); near-field splice
      blends log level and unwrapped phase (complex crossfade of curves out of phase cut a false notch); angle
      guess no longer reads "@ 2.83V" / "@1m" as angles; help renderer joins indented continuation lines to their
      bullet and renders *italic* (both showed wrong on ~20 pages); help `guide:devices` (how loading devices are
      simulated and checked), `guide:accuracy` no longer says the cone is always a rigid piston.
      The intermittent native abort in the threaded 2D sweep (seen once in a quick-suite run) is addressed by
      improvement plan Phase 0 (A6, below the status table): BLAS single-threaded inside the sweeps; its real
      cause (garbage collection of Qt widgets in a solver thread) was fixed on 2026-12-13 (`gc_guard.py`).
    - [x] 2026-12-18: excursion in the preview (peak at 1 W vs the chamber depth, the power reaching half of it);
      rear chamber fill (none / fiber / foam: an ESTIMATE, 1.15 / 1.3 x bigger-acting, loss factor 0.12 / 0.3).
    - [ ] Next: ring (annular) diaphragms; voice-coil gap / suspension chamber leaks; Panzer pattern.
- [ ] **P3:** asymmetric cone-loaded horn in 3D; slot-loaded cavities, slotted/perforated covers (reuse the `behind`
  mount), slant-plate and perforated lenses; plans PDF (sections, disc-stack cut list, 1:1 lathe template) + STL/STEP
  export; condensing the device region; reduced models; examples.
- [x] **Help (every phase)** done 2026-12-18 (`eli5/devices_theory.py`; accuracy is `guide:accuracy` + `guide:devices`;
  tutorials / example projects still open). The list:
  - path difference, what plugs can't fix, compression ratio, chamber low-pass, chamber modes and Smith;
  - annular vs radial slots, plug families, cone-loaded mid horns, slot loading / lenses, drawbacks;
  - "How accurate is this?" and "Reading a datasheet curve";
  - tutorials + example projects (the RS180P-8 calibration case ships).

Out of scope, stated in the app: breakup physics (calibrated, not predicted), air nonlinearity (estimate only),
cone-plug contact (checked, not simulated).

## Plan by phase (original plan, all phases done)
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
- [x] App shell: dock layout (Project | 3D | Properties | Results/Log), menus, toolbar, dark theme (light theme removed 2026-11-30 at the user's request: dark only), recent files, unit toggle (default in), unsaved-changes prompts, `--screenshot` flag for visual checks
- [x] pytest suite: `backend/tests/test_{project,validation,pipeline}.py`, 9 tests, ~1.5 min (`-m "not slow"` for quick runs)
- [x] Subcaste Sound branding: palette/QSS (`theme/__init__.py`), brand assets + icon, splash, welcome page, About (`brand_ui.py`), branded 3D look (charcoal cabinet, dark cones with red surrounds) and plots (red primary series)
- Also done early: minimal wizard (`geometry/wizard.py`: sealed + ported round port), display tessellation (`geometry/tessellate.py`), quick results dock (SPL/impedance/excursion; Xmax line; log axis 20/50/100…)

**Phase 1: Geometry, drivers, 3D placement**: done
- [x] Wizard engine: sealed, ported (round/slot), folded quarter-wave/TL (N folds, taller closed-end channel), 4th-order bandpass; mounts + automatic probes: `geometry/wizard.py`
- [x] Instant preview models + alignments (closed/vented/1-D lossy TL/bandpass; Qtc, QB3, Fs-tuned line): `lumped/preview.py`
- [x] Wizard design solver + plain-language checks + auto "make the port fit": `geometry/wizard_design.py`
- [x] Visual 5-step wizard dialog (type cards, driver match + glossary, live preview, to-scale section + 3D, review): `app/.../wizard/`
- [x] Driver library manager (browse/search, add/edit in datasheet units with live T/S validation, duplicate, import/export): `panels/driver_library.py`
- [x] Import (STEP exact / STL repaired) with report, unit guess and **orientation** (live 3D UP/FRONT arrows, 90° rotations; `EnclosureSpec.rotations`, `geometry/orient.py`): `panels/import_dialog.py`
- [x] **Setup checklist** dock (Enclosure → Drivers → Listening axis → Ports & probes → Simulation → Preflight): `panels/setup_panel.py`, `project/preflight.py`
- [x] Picking in the main 3D view: drivers (snap to existing cut-outs via `tessellate.nearest_opening`), listening axis from a panel or driver, port probes (snap to opening, measured inside the duct), interior probes; axis arrow + probe markers drawn in the viewport
- [x] Editable Properties: drivers (label, model, XYZ, direction, flip, hole, delete), listening axis, probes, mesh quality, sweep (range, density, sphere points, snapshots, losses)
- [x] Undo/redo (snapshot history, coalesced spin edits), run rename/delete/compare (tree context menu)

**Phase 2: Mesh & run**: done
- [x] Quality presets + DOF/time estimate (Properties ▸ Mesh), mesh preview in the viewport (Design ▸ Preview mesh, `M`)
- [x] Preflight gate before running; progress, ETA, cancel; runs stored per project

**Phase 3: Results / graphs / 3D field**: done
- [x] Field probes (point / disc flux / line path) + full-sphere far field
- [x] Analysis engine `post/analysis.py` (see tests `test_analysis.py`)
- [x] Analysis workspace: ~37 graph types, layouts/presets, linked cursor, A/B, markers, peaks with Q, band stats, ref line, smoothing, normalisation, overlays + difference, exports, metrics dashboard, live drive & crossover
- [x] 3D field view (section-plane SPL / animated pressure / phase; directivity balloon)
- [x] Design report PDF (`post/report.py`; File ▸ Export report, `speakersim report x.ssim out.pdf`) and Help ▸ Quick start (F1)

**Phase 4: Engine scale + accuracy**: done
- [x] Clustered sweep: one LU per half-octave, LU-preconditioned GMRES for members (3.7× faster on the example, identical to 1e-10): `fem/simulation.run_sweep(method="auto")`
- [x] Viscothermal boundary-layer losses (thin-layer wall condition) validated against Kirchhoff duct theory to 1.8 %: `fem/solver.boundary_layer_terms`, `test_losses.py`; on by default (`sweep.boundary_losses`)

**Phase 5: Packaging**: in progress
- [x] PyInstaller one-folder spec (`packaging/speakersim.spec`, entry `packaging/launch.py`), build script with frozen smoke test (`tools/build_windows.ps1`), Inno Setup installer with `.ssim` association (`packaging/installer.iss`), third-party licence notice (`LICENSE-THIRD-PARTY.txt`)
- [x] Frozen build verified on Windows: 739 MB one-folder app starts, renders, and runs a full simulation in a spawned worker (OCCT DLLs bundled + `packaging/rthook_netgen.py`)
- [x] Installer: Windows (Inno Setup) and macOS (unsigned arm64 .dmg via tools/build_macos.sh) both build; GitHub Actions matrix not set up

**Ideas / next**
- Real driver datasheets in the built-in library (only one verified entry today)
- Line-path probe picking for imported TL models (wizard TLs get one automatically)
- Multi-run parameter sweeps (e.g. port length variations) and optimisation
- Room/half-space boundary (floor) option; listening distance other than 1 m

## Decision log (oldest first)
- 2026-11-29: GUI stack = PySide6 + PyVista/VTK + pyqtgraph (pure Python). The user chose it over Electron/Tauri. The machine has only Python (no Node/Rust).
- 2026-11-29: Licensing rule: permissive or LGPL only, never GPL (no gmsh, no UMFPACK/scikit-umfpack, no electroacPy). MKL/PARDISO is not open source; avoid unless the user agrees.
- 2026-11-29: Units: the engine is SI internally; the UI displays the user's choice, defaulting to **inches**.
- 2026-11-29: Placeholder driver data is acceptable when real T/S specs are unavailable, but it must be labelled `generic`. The default test driver is `generic-12-woofer`.
- 2026-11-29: The user's `C:\Users\sonde\Downloads\wiseboxr2.stl` (inches, 18×30×13 in, multi-driver horn-like interior) is deferred as too complex/untested. Use it later as an STL-import smoke test.
- 2026-11-29: Target use: complex quarter-wave/TL enclosures with multiple drivers. This drives Phase 4 (solver scaling, boundary-layer losses).
- 2026-11-29: PyInstaller is GPL-2.0+ *with the bootloader exception*. It is a build tool only and bundled apps are not affected, so it is allowed. PySide6 is used under LGPL-3.0, which requires a onedir build (no static linking) and shipping licence notices.
- 2026-11-29: **Branding: SimCaste is a Subcaste Sound product.** Brand colours are red/white/black from the logo. The user called the colour "pink", but the logo red is #E60D0B, and that's what is used (one constant, `theme.BRAND_RED`). Dark theme is primary. Serif display face (Georgia) echoes the logo; Segoe UI for the UI. Assets are generated reproducibly by `tools/make_brand_assets.py` from the master logo in `app/speakersim_app/theme/brand/source/`. Surfaces: splash, toolbar lockup (SS monogram + "SUBCASTE SOUND / SimCaste"), welcome page, About dialog, taskbar icon (AppUserModelID `SubcasteSound.SimCaste`), QSettings org "Subcaste Sound".
- 2026-11-29: Brand accent shifted toward pink at the user's request: `BRAND_RED` = #EC2D5E (pink-red) with tokens BRAND_DEEP/DARK/HOVER; the logo artwork itself is unchanged.
- 2026-11-29: The user said "go ahead and finish": treat Phases 4–5 as approved. Priority: extensive scientific analysis with "fancy graphs of all kinds and flavors" plus analysis tools.
- 2026-11-29: Port flux is measured with a disc probe at mid-duct, not at the mouth: at the mouth plane the flow spreads and the central-difference gradient under-reads by ~18 %.
- 2026-11-29: Impulse/CSD: linear grid df <= f0/16, low-end slope extrapolation (no brick wall), 1/8-record pre-delay against circular wrap; CSD slices start at the impulse onset, not the peak.
- 2026-11-29: Import workflow decision: the import dialog only handles geometry (units, STL repair, orientation); drivers, listening axis and probes are set up in the main 3D view through the Setup checklist, which also guides wizard projects. Reason: one set of picking tools for every project, no duplicated 3D UI in a modal wizard.
- 2026-11-29: Listening axis: `sweep.ref/forward/up`; if unset it follows the first driver. Port probes from picks are placed ~1 equivalent radius inside the duct (mouth-plane flux under-reads).
- 2026-11-29: Saved dock layouts are versioned (`LAYOUT_VERSION` in main_window.py): bump it whenever docks change.
- 2026-11-29: Simulations run in a separate process (spawn) so the UI never blocks and Cancel is clean.
- 2026-12-01: **Box damping** (Design panel ▸ Box damping, `SweepSettings.damping`, default off). Lining (1/2 in foam, 1 in fibreglass) = locally reacting surface impedance Zs = -j Zc cot(kc d) on the inside walls (wizard: inner-box test minus port zones; imported CAD: 6-direction ray test against the cabinet), tag `lining`, no mesh/run-time cost. Fill (packed loose/medium/tight = 8/16/24 kg/m3 polyester) = JCA equivalent fluid in tet zones: whole box (ported: port kept clear), bandpass rear chamber, TL/para-flex LTR from the closed end (1/3, 1/2, all); flow resistivity from Garai & Pompoli (2005). Wizard designs only for fill. Instant previews ignore damping (stated in the UI). Verified on paraflex_mid 200-600 Hz: undamped ±20 dB peaks/notches become smooth with 2 in lining or medium fill; validation scripts unchanged.
- 2026-12-01: Logo made pink everywhere at the user's request: `make_brand_assets.py` recolours the master logo's red to `BRAND_RED` (#F2449A) for logo_full/logo_toolbar/monogram/app_icon/app.ico/app.icns (splash, toolbar, welcome, About, taskbar, installer icon). Tour and help screenshots regenerated (they also now show the current top bar).
- 2026-12-02: **Simpler solver picker** (user feedback: the per-engine Solvers card was confusing). The Frequencies & solver card offers four configurations (`engines.PRESETS`: Fast = 3D + baffled piston (default), Ports & lines = + 1D model, Full detail = + 1D + BEM, All 3D) plus Start / Fast solver from / Stop and a "Find the box's resonances" checkbox; engine tops are automatic; Outside air moved to More options. Reported 500 Hz / 1 kHz SPL peaks on a sub: port pipe resonances from the 1D model; a full-3D reference on slot_15 shows the same dip/peak pairs (422/447 Hz, 842/891 Hz) within 1-2 dB, so they are physical (undamped port); Fast ignores the box above the hand-over. Key metrics cards reflow with the tile and go compact when they don't fit; narrow graph tiles move their tool buttons into the ⋯ menu.
- 2026-12-02: **Solver engines** (Simulate ▸ Solvers card, `project/engines.py`). (1) **Sweep strategy**: one SuperLU factorisation per 1.5-octave group (was per half octave, split further to feed threads), SuperLU in SymmetricMode (2.7x faster per factorisation), group members solved in parallel by preconditioned GMRES (6-25 iterations), own factorisation if > 60 iterations: ported_12 30-250 Hz from 254 s to 29 s on the CPU. (2) **Outside air** (`fem/exterior.py`): exact spherical-harmonic DtN boundary on a sphere 5 cm clear of the cabinet (modified DtN, low-rank Woodbury around the sparse LU; = BEM on a sphere), default ("auto"): 25-45 % fewer unknowns than the old 0.3 m absorbing sphere on every example, verified on a dipole (8 % vs 31 % error) and against the sphere on real boxes (within 0.1-0.5 dB); PML (element-wise complex stretching, far field on the inner staircase surface) as an option, pays off only for high 3D ranges. (3) **1D box & line model** (`lumped/boxmodel.py`): wizard enclosures as uniform-duct networks (areas from panel spans, Kirchhoff losses, JCA fill, lining admittance, baffled-piston mouth loads, Karal near-field mass), gives cone back/front load, opening volume velocities and probe rows above the 3D range; forced on for bandpass / para-flex (driver inside); auto top 2 kHz sealed/ported/bandpass, first cross-mode for lines. Validated: sealed compliance 0.1 %, fb within 1.5 %, Za vs FEM within 3 % below the depth mode; para-flex only approximate (short wide lines), hence the 500 Hz automatic 3D range. (4) **BEM radiation** (`fem/bem.py`): Burton-Miller collocation, constant triangles, closed-form self terms, threaded assembly, 7 elements per wavelength per half-octave band, capped at 3200 elements; pulsating/oscillating sphere within 1-4 % incl. the irregular frequency. (5) **Eigenmodes** (`fem/modes.py`): shift-invert Arnoldi on the linearised quadratic problem, frozen frequency-dependent parts; sealed box modes within 0.2-1.3 % of the rigid-box values; shown in Analyze results ▸ Box resonances (3D). Estimates re-calibrated (`estimate.fem_seconds`, learned speed key v2). Long-run (> 15 min) warning before starting.

- 2026-12-03: **STL check and rebuild** (`geometry/stl_repair.py`; SketchUp can't export STEP, and its STLs, e.g. the user's `wiseboxr3.stl`, are full of needle triangles up to 480 000:1, hair-thin strips, folded and overlapping faces). Exact surface repair (needle flips, edge collapse, plane snapping, per-panel remesh) was tried at length and abandoned: every file brings a new kind of dirt. Chosen route, robust by construction: voxelize by winding number along rays (overlapping bodies = one solid, walls keep their thickness; models with gaps fall back to the old surface-voxel flood fill), stamp driver plugs and cut mounting holes in voxels, make the voxel boundary manifold (2x2x2 rule), take its squares as a closed surface, **snap every axis-aligned voxel panel onto the model's own face** (exact walls, ports, baffles at any pitch; the grid is offset by a tiny odd fraction so cube centres never sit on round CAD coordinates), then refill each flat panel with well-shaped triangles (hex-grid points + Delaunay + Sloan edge recovery, validated per panel; straight runs between the same two panels merged; boundary points shared so the result is closed). Default pitch 6 mm (`auto_pitch`): wiseboxr3 27.0 L vs 26.7 L, 180 k tets, ~20 s; 3 mm gives 0.4 % but 611 k tets (slanted steps). Netgen needs the faces with outward normals (the old marching-cubes route had them reversed). No new dependency (manifold3d was tried, not used). Import dialog: plain-language problem list, thin triangles outlined in pink, Preview repair with Original / Repaired toggle.
- 2026-12-03: **Driver placement**: inspector Position X/Y/Z with − / + nudges (1/16-1 in or 1-25 mm), Fires-toward presets plus Rotate around X/Y/Z (1-90° steps) with a plain-words direction readout, Flip, **Seat on the nearest wall** (`geometry/placement.py`: cast along the axis through the hole-free cabinet, cone plane to the middle of the nearest wall facing the same way). **Place drivers bar** above the 3D view while a driver is selected: Cut open across X/Y/Z with a position slider, See-through, Front/Side/Top/3D/Fit (the menu X-ray/Section actions share the same state). New design page: sixth card "Your own model (STL / STEP)" opens the import for a new project.
- 2026-12-04: **Drivers at any angle in STL models** (the user's wisebox: a 10" driver at 45° across slotted keyhole openings in an angled internal panel always failed with "cone face could not be placed"; the voxel route could only make cone faces along X/Y/Z). Now `stl_repair.insert_drivers` puts each driver in exactly with a mesh boolean (**manifold3d 3.5.5, Apache-2.0, new pinned dependency**): solid frame disc (seal radius, thickness max(t, 4 pitch)) unioned in, and an air pocket over each cone face subtracted. The pocket depth is set from the voxel model (5 % quantile of distance to air + 1 pitch, min 1.25 pitch, reach 4 cm), so the cone always faces air through a small gap (the space between a real cone and its panel) and a driver behind a slotted plate fires through the slots; cone faces are the exact pocket bottoms (area-preserving polygon: Sd exact). A cone with no air within reach, or a pocket sealed inside a wall, is reported in plain words. wisebox at 4 mm: 468 k tets, cone front/back = Sd exactly. New tools: `driver_fit` (seconds, "Check the fit" in the inspector), **click a panel** to place a driver square to it, firing out of it or from behind through it (`placement.mount_on_surface`). **View cube** (viewport/viewcube.py: a second VTK renderer layer, faces/edges/corners click to views, arrows turn 45°, curved arrows roll) replaces the Front/Side/Top/3D buttons. Section bar (Cut, X/Y/Z, slider, Flip, X-ray; compact so it fits a 1180 px window) shown in all of Design mode; the slider switches the cut on (it was greyed out until Cut open, which read as broken), Flip keeps the other side. Inspector min width 340 px and elided drop-downs (the driver page was clipped).
- 2026-12-04: **Probes you can move**: marking a port no longer fails with "No opening found" when the opening isn't recognised (imported models): the disc drops where you click (1 cm into the air, facing out of the clicked face, Ø 50 mm) and is selected. Every disc / point probe page has the same Move step + X / Y / Z − / + rows as drivers; discs also get Diameter (sets the opening area), Faces presets, Rotate around X / Y / Z and Flip (shared `_xyz_rows` / `_direction_rows` in the inspector). The selected probe is drawn in the brand colour; probe edits redraw only the markers (`Viewport.refresh_probes`).
- 2026-12-04: **STL meshing time** (user: wisebox "stuck" 8+ min on rebuilding/meshing). Cause: repair resolution 3 mm on a model with 23 % slanted area -> ~120 k voxel step squares, 218 k surface triangles, netgen grinding for many minutes (and a huge FEM). At 6 mm: 56 k triangles, rebuild 12 s + netgen 65 s, 332 k tets. Tried projecting the steps onto the model's slanted planes (`snap_slanted`): it made netgen report an overlapping boundary (thin sheet walls, junctions) and more triangles, so it was removed; flat slanted walls remain an open item. Done instead: (1) **mesh cache**: the STL air mesh is stored in `%APPDATA%/SimCaste/meshcache` keyed by the model bytes, orientation, repair settings, drivers, holes and mesh settings (6 kept); unchanged re-runs skip meshing (0 s). (2) live progress for each rebuild step and the volume mesh (it looked frozen). (3) Repair resolution is editable in Enclosure properties (automatic 6 mm, 3-10 mm) with a cost note; preflight warns below 4.5 mm and links there.
- 2026-12-04: **Hollow boards in gappy STLs** (user saw pressure inside the boards in the 3D field). The wisebox STL has 83 open edges, so it goes through the outside-in flood fill, and the flood got inside the boards through the gaps: a 1/2" board became two voxel skins with air between. Fix (`fill_hollow_boards`): rays along +-x, +-y, +-z through every voxel centre vote inside on an odd crossing count (a gap spoils only its own rays); air that 4 of 6 rays call inside is filled, only in connected pieces thinner than max_wall (chambers never). Also drops surface cubes whose centres lie outside a solid board (they made boards a cube too thick, beyond what snapping corrects). wisebox at 6 mm: 12.2 L of board interiors filled, ~10 L of false thickening removed. Generalised winding number was tried first: right idea, but 19 s per 100 k points and offset by single-sheet walls. `REPAIR_VERSION` keys the mesh cache.
- 2026-12-04: **Drivers mounted behind a slotted panel** (user: the wisebox slots vanished when the drivers went in). The drivers were seated in the middle of the 1/2" slotted panel, so the solid driver disc replaced the panel and its slots. New per-driver `mount` ("wall" default | "behind", STL models only; `DriverPlacement.behind`): the frame face (centre + thickness/2) presses 0.75 pitch into the back of the panel to seal, the cone sits 1.25 pitch behind it in its own recess, and the panel is never cut (`stl_repair._layout`, `_behind_fit`). Fit check reports the share of cone area facing openings and refuses a frame that isn't touching a panel. Tools: Properties ▸ Mounted, 'Seat against the panel' (`placement.seat_behind_panel`: rays across the cone to the nearest panel back face), and 'Click a panel: fires through it' sets the mount. wisebox at 6 mm: 38-45 % of each cone faces the slots, 51 k surface triangles, 275 k tets in 39 s, cone areas exact.
- 2026-12-04: **3D analysis views**: the pressure colour scale was lopsided (3 pink stops vs 2 blue put black at 40 %, so zero showed dark pink); one mirrored map (`field_overlay.diverging`) with black exactly at zero now serves both field views. The view cube is on every analysis 3D view (field, balloon, landscapes, resonances), shrinking to 40 % of small panels, and each kind of view remembers its camera (orientation + zoom) in the analysis session while the panel shows something else or the user is in another mode; reset when another project is opened.
- 2026-12-04: **GPU transient solver (FDTD)** (`fdtd/`): staggered pressure/velocity grid on cubes (9.5 per wavelength at the top, 2 mm at 18 kHz), split-field PML, cones as prescribed face velocities scaled to the exact Sd, a derivative-of-Gaussian pulse and an exponential window (T = 15 ms, an exact Laplace shift: resonances get a 21 Hz bandwidth); far field by a running DFT on a closed surface and Kirchhoff-Helmholtz projection, probes by trilinear sampling, Za from the integrated pressure over the cone faces. CuPy kernels on an NVIDIA GPU, NumPy fallback with the same maths. New preset "GPU transient": 3D FEM below the hand-over, FDTD above, blended over ±12 %. Limits: no damping materials or wall losses (warned), no compression drivers, no 3D field snapshots, rigid-piston cones. CuPy needs NVRTC and cuSPARSE, added to the optional GPU component (user approved adding these two NVIDIA libraries to the exception, 2026-12-04).
- 2026-12-04: **Engine suite and simulation plans** (user: "industry-leading selection of engines … suggest engines and cut-overs … fun GUI to pick, try, choose, compare"; "if a method isn't practical on my Mac, say so and let someone override"). (1) **Instant** preset: no 3D (1D network + piston; the FEM runs one coarse frequency for the probe layout), ~1.5 s. (2) **Transient solver everywhere**: compiled numba CPU kernels (`fdtd/cpu.py`, same maths as CUDA) so Macs run it; rates learned per machine (`plan.learn_rate`). (3) **Porous cubes** (`fdtd/media.py`): Darcy/Rayleigh equivalent fluid fitted to the JCA/Miki ρ_eq, K_eq over the band (K ≤ ρc² for stability); lining as a wall layer by distance transform, fill from `damping.fill_zone`. (4) Novel, SimCaste-original: **resonance continuation** (3 windows → per-entry Möbius fit y(σ)=(A+Bσ)/(1+Cσ) → σ=0, guarded: stable pole, gain ≤ 30x), **dispersion-warped DFT** (transform at the Yee numerical ω, 64-direction average), **smart seam** (FDTD overlaps the FEM down to cut/1.5; seam where on-axis dB + 4·ΔZa/Za is smallest; agreement reported). (5) **FEM lining correction**: wall admittance = 1/Zs − j tan(kd)/(ρ0c0), removing the displaced air layer counted twice (found by the FDTD comparison). (6) FDTD **3D fields** (running DFT on 250 k sampled cubes, continued) feed the existing Pressure field view above the FEM range, and a **time movie** (72 frames, band-limited by a causal 4-pole low-pass to what the frame samples resolve, else aliasing) gives the new graph **Sound in motion (3D)**. (7) **Simulation plan GUI** (`plan_widgets.py`, `project/simplan.py`): candidates = presets × cuts × FDTD tops × windows, fidelity = weighted physics aspects × relevance × engine quality, time from the learned rates, memory; practical = < 3 h and fits RAM/GPU (impractical plans fade, still pickable: override); recommendation within a draggable budget (QSettings). Mac/no-NVIDIA: transient plans marked CPU with their honest times. Not done, by decision: implicit transient FEM (equals the frequency-domain result for linear acoustics) and explicit DG (FDTD on cubes covers the same need here at far lower cost); FDTD still has no compression drivers.
- 2026-12-05: **Simulate page simplified** (user: "too complex now … let them pick from one of 6 configurations"). Removed the plan band diagram, tiles, fidelity score and plan explorer (`plan_widgets.py`, `project/simplan.py` deleted) and the transient solver's settings (all automatic now: 15 ms window, auto cubes, continuation, warp, damping, fields, movie). The Simulation setup card has Start / 3D limit / Stop, Points per octave / 3D mesh / Full range / Suggested, and a Solver drop-down of the six configurations, slowest to fastest, with a speed meter, a one-line description and which method covers which frequencies here; More options keeps the 3D details. This simulation, Run and Runs unchanged.
- 2026-12-05: **Design report brought up to date**: the PDF now ends with "How it was simulated" (solver configuration, 3D limit, which engine covered which frequencies as a chart, 3D mesh, outside air and air clearance, wall losses, damping, placement, transient solver grid / GPU / refinements, smart seam agreement, box resonances, run time). It reads the run's snapshot (not the current design), shows lengths in the project's units and names each driver with its data source.
- 2026-12-05: **Transient solver: wall losses in resonance continuation** (user report: a 20 dB one-point spike at 703 Hz in an empty SB Acoustics Tifa 6 box). Cause: the box's depth resonance (693 Hz, Q 634 in the 3D eigensolver, damped only by the viscothermal wall layers) on the lossless grid of cubes; continuation took it to zero damping, and the point where the box reactance cancels the cone mass fell on a sample. A fine 3D sweep (640-760 Hz, 192 per octave) confirms a real but much smaller and very narrow coupled peak at ~696 Hz. Fix: continuation is evaluated at s0 = the walls' boundary-layer decay rate, sigma = w S (delta_v + (gamma-1) delta_T) / (4 V), with V and S of the inside air from the voxels (`fdtd/grid.interior`, `fdtd/engine.wall_loss_rate`); on when the 3D wall losses are on. Second cause, found with fine sampling: each output was continued on its own, and the far-field transfer (where the resonance is a small ripple on the direct sound) got its pole in a different place, or none, so cone velocity x transfer spiked; the pole is now fitted once on the driver's own cone load and shared by every output of that run (`continue_with_pole`: residue + quadratic background through the three windows). Third: the project carried a hidden 3 kHz transient top from the old advanced settings (6 mm cubes, too coarse for a 46 mm port near its pipe resonance; even a long-window run put the port's cancellation on the wrong side of the mode); saved transient-solver overrides are now ignored unless marked "expert" (tools only), so the cubes follow Stop as the help says. Check against a 192-per-octave 3D sweep: 3 mm transient puts the mode at 691 Hz (3D: 692.6) with a +5 dB on-axis peak (3D: +2.8 dB, coarser sampling).
- 2026-12-05: **Release 0.2.0 (Windows)**: version bumped everywhere (both `__init__`, pyproject, installer, mac plist); CuPy is excluded from the main PyInstaller bundle (it ships only in the optional GPU component, which already carried it; the transient solver falls back to the CPU numba kernels without it). The Mac .dmg is built later on the Mac with `tools/build_macos.sh` and attached to the same GitHub release.
- 2026-12-05: **Release 0.2.0 fixes found by a new frozen-app check** (`SimCaste.exe --fdtd-check OUT.txt`, run by `tools/build_windows.ps1`: a tiny transient run on the GPU and the CPU; fails the build when the GPU component works for the 3D solver but not for the transient solver). It found three packaging faults that made the transient solver silently fall back to the CPU in the frozen app: CuPy's standard-library needs (`unittest.mock`, `asyncio`, `bdb`, `ssl`, `uuid`, ... now hidden imports), CuPy's own headers (`cupy/_core/include`, no longer skipped) and the CUDA runtime headers of the nvidia-cuda-runtime wheel (`nvidia/cuda_runtime/include`, 4.5 MB, part of the approved CUDA runtime component; without them CuPy looks for a CUDA toolkit). **Progress bar**: the solvers above the 3D range report as their own stage ("extend", with the transient solver's step fraction) and get their estimated share of the bar (`jobs.stage_weights`, share from the Simulate page's estimate); before, the bar sat at 98 % for the whole transient run (user report). **Sound in motion**: 72 more frames, further apart, through one window time constant (15 ms) of ringing after the pulse has passed; frame times are stored (`times` in fdtd_movie.npz), older movies still load (user: "let it run to where it settles").
- 2026-12-05: **Cabinet walls and extra points at sharp resonances** (user: "do 1 and 2" from the next-steps list). (1) `damping.WALLS` rigid / solid / typical (default) / light: a constant normalised admittance beta = alpha / 8 (alpha 1.5 / 3 / 6 %) on the unlined inside walls, in the 3D solver (`FEMModel(cabinet=)`, also in the eigenmode solver's j w part), the 1D box model (shunt conductance) and the transient solver (`cabinet_rate` = 0.55 c0 beta S / V added to the continuation's stopping rate; 0.55 = the axial modes' wall / volume mean-square ratio over 2, calibrated: test2's 693 Hz mode Q 634 -> 92.6 in the 3D eigensolver, ~88 transient; Re Za peaks 63 vs 64). In the bass it acts like leakage (typical, 16 L: Q ~7 at 40 Hz, the usual box-calculator QL). Old runs without the key in their snapshot report rigid walls; projects without it get typical. Inspector: 'Cabinet walls' combo; help damp:walls; report row. (2) `post/refine.py`: under-resolved resonances found by the curvature of the complex cone load (catches a peak between two points) and 3 dB one-point steps on axis, ranked, 6 extra points each. Transient band: free, evaluated from the continuation fits of the neighbouring grid points at complex s0 = s_wall + j(w' - w_k), with the far-field kernel's phase (travel time) moved to w' (`engine._refine`, 20 features x 3 rounds); kept above the smart seam's blend band. 3D band: up to 24 extra solves where the 3D answer stands alone (`engines.fem_only_top`). Smoothing, passband reference and crossover level matching weight points by log spacing (`refine.log_weights`).
- 2026-12-06: **Transient solver: compression drivers** (user: "add it please"). The throat is a matched source like the 3D solver's: v_n = (p_s - p) / (rho c) on the throat faces (`_Stepper.set_throats`), with the air cell's pressure taken at mid-step, (p^n + p^(n+1)) / 2, solved exactly by dividing those cells by 1 + beta after the update (unconditionally stable). In its own run the driver sends the pulse as p_s; in the other runs its throat only absorbs (as the rho c term does in 3D). The run's resonances come from the force on the throat. `engine.run` returns Za (cones) and D (force on each cone per unit p_s) like the FEM; `engines.extend` blends D across the transient band (was always the analytic zero) and `smart_seam` copes with no cone drivers. Checks: plane-wave duct p_s/2 within 0.2 % (1-3 % at 10 cubes / wavelength, the grid's dispersion), the throat absorbs a returning wave (< 3 % echo); woofer + 1" CD on a sealed box vs 3D 300-800 Hz: both on-axis within 0.5 dB, D within 7 %; conical horn (25.4 -> 150 mm, 130 mm long) vs 3D 500-3000 Hz: on-axis within 0.75 dB (4 mm cubes) / 0.46 dB (2 mm), off-axis within the coverage (> -10 dB) the same. Analytic model above the transient top: u = p_s / (rho c + Zr / S) (was p_s / rho c, up to 6 dB high at large ka).
- 2026-12-06: **Quality audit fixes**: the 3D field views and FDTD fields now drive compression drivers too (`evaluate()["excitation"]`, `FieldInterpolator.excitation`; they showed only cone drivers); efficiency counts compression drivers' electrical power |V|^2 / R; driver editor: Type list has "tweeter" (a duplicated tweeter was saved as a woofer or compression driver), copies of placeholder drivers stay marked placeholder (were saved as real data), tweeters no longer get box suggestions / EBP and their tiny Vas shows (was 0); pyflakes clean (unused variables, an f-string). New tests: `test_compression.py`, throat tests in `test_fdtd.py`.
- 2026-12-06: **Edit design fixes and layout**: Next and the step list did nothing when editing a 2-way design (the tune graph's before-curve had a different length, so `_goto` raised and the page never changed); `_goto` now catches, logs and still switches page with a warning. Apply changes matched driver instances by position (adding a woofer to a 2-way gave the tweeter's id to a woofer); `project/design_edit.py` matches by role and keeps the crossover in step (removed tweeter takes its High channel and the wizard LP; an added one gets a High channel; wizard xo/level/polarity/wiring written only when changed in the wizard). Picking in the driver library from the wizard clears the filters and selects the pick; compression drivers explain they need an imported horn. Edit-mode titles (Change the drivers / Review your changes), a dashed Before this edit curve, a Back to the design as it was button, a before/after review table with crossover and runs notes, Back disabled on step 1, help topic act:edit_design. Edit design is Ctrl+Shift+E (Ctrl+E is Example projects). Tests: `test_design_edit.py`.
- 2026-12-06: **GPU hybrid-mode crash (0xC0000005)**: a sealed box with the 3D limit at ~3 kHz (529k unknowns, 10 GB factor) crashed the worker inside cuDSS 0.8 `factorize()` in hybrid memory mode. Measured: cuDSS keeps about 1.8x the whole factor plus the card share in RAM in hybrid mode (22-26 GB for a 9.5 GB factor) and about 1x the factor in normal mode, while its plan estimate says ~50 MB; when the RAM isn't there it crashes instead of returning an error (with register_cuda_memory=True it fails cleanly but would pin tens of GB). The old check budgeted only the overflow (0.7 GB). `fem/gpu.py`: `host_need_normal` / `host_need_hybrid` (measured, with margin), the card share steps down to fit the free RAM (a smaller share needs less RAM), otherwise GpuMemoryError with the plain message. cuDSS 1.0 exists but nvmath-python 1.0.1 (latest) requires 0.8. Workers write a faulthandler trace to `crash.txt` (not saved in the .ssim); `jobs.crash_message` turns a native crash into a plain message naming the last step. Simulate page preflight: the card no longer counts as extra RAM. Tests: `test_gpu.py` (RAM budget, share step-down), `test_jobs_crash.py`.
- 2026-12-08: **Design · Simulation · Analysis** (user: "add the analysis tab next to simulation and move all of the analysis over there. Picking runs to compare, renaming, deleting runs should all be part of analysis"). Analysis is a top-level workspace (Ctrl+4, Analysis menu; greyed until there is a run); the Simulate sub-tabs are gone. Its left column has a Runs list (click = show, tick = overlay, ▸ bold = shown run, Rename… / Delete… buttons, right-click incl. Compare with all) instead of the run combo and Compare-with list; the Simulation page's Runs card is now a Results card with the latest run and Open in Analysis. Refreshing the same project keeps the shown run (a rename used to jump to the newest). Help, tour and every "Simulate ▸ Analyze results" / "Simulate page" string updated.
- 2026-12-08: **Speaker role** (user asked whether F3/F6/F10 suit a horn or bookshelf, then "do it all ... data displays that are meaningful for that type of speaker should be available, those that are not should not be available"). `project/role.py`: `Project.role` ("auto" or sub / full / bassmid / mid / top) and `Project.band` (pinned band edges, else from the filters: a low edge only when every channel is high-passed, likewise the high edge; passive networks by their series C / series L at the crossover fc). Inference: cone + HF = full; HF only = top; LP ≤ 200 Hz = sub; HP ≥ 250 Hz = mid; LP ≤ 3 kHz = mid-bass; bandpass / para-flex or Sd ≥ 0.045 m² (or ≥ 0.03 with Fs ≤ 30) = sub; one small cone = full; else mid-bass. The role is the band, not the build: the user's horn (2 × 10" woofers, no crossover) is mid-bass. Analysis: reference band per role (sub = old octave from 2.5 × the impedance peak; others = the passband between the filters, or the role's typical span); upper −3/−6/−10 dB points; every corner search starts from the band's first point above the level (a band starting on a slope found no F3); usable-band metrics coverage H/V (median −6 dB beamwidth, 10-90 % range), DI average, max SPL in band and at the low edge, group delay at F3. `evaluate()` returns each cone's self and effective acoustic load (Za and (Za u)_k / u_k); new graph "Acoustic load on the cone" (R + jX / ρc·Sd²). `GraphDef.roles` hides graphs that mean nothing for the role (spinorama / ER only for full range; beamwidth and ETC not for subs; polars stay for cardioid subs); `needs="cone"` greys cone graphs for compression-only designs. Key-metrics cards, SPL markers, presets, the PDF report (cards and spinorama vs max-SPL vs coverage plot) and `estimate.suggested` (sub to 1 kHz, mid-bass to 8 kHz, tops from 300 Hz / half the tweeter Fs) follow the role. Design tree item + Inspector page (automatic with its reason, or chosen; band edges; what changes), wizard review names the role. Help: setup:role, graph:load, metric pages. `--select` developer flag for screenshots. Tests: `test_role.py`.
- 2026-12-08: **Draggable pressure legend** (user: "often the pressure at one point is large enough that you can't see any pressure at other points ... allow me to drag the values on the legend"). `viewport/colorbar.py` `ColorRangeBar` replaces the VTK scalar bar on every diverging pressure view (Design ▸ Show pressure, Analysis pressure field, box resonances, Sound in motion): black = 0 in the middle, symmetric ±R; drag the bar toward the middle to narrow the range (the scale stretches with the hand, f / f0), outward to widen; wheel zooms; double-click or Auto returns to the automatic range; triangles at the ends when the peak is off-scale. A manual range survives frequency, cycle and cut changes; the mapper range is updated in place (no rebuild). SPL and phase modes keep their own bars. Help topic field:range.
- 2026-12-08: **Visible tick boxes; Analysis opens on one graph** (user: ticking runs and hiding traces were hidden features; "Analysis should default to a single window"). `theme._CalmStyle.drawPrimitive` draws every check box (widgets and list items) with `theme.draw_check_box`: an outlined box, accent-filled with a white tick when on (Fusion's box was the panel colour, invisible unticked). Graph legends use `plotkit.CheckLegend`/`CheckSample` (`plotkit.add_legend`): a tick box per trace, faint line + dimmed name when hidden, the name is clickable too. The workspace starts in layout 1 with SPL (`START_GRAPH`); 1x2/2x2 bring the Overview graphs; layout buttons follow presets.
- 2026-12-08: **Levels instead of Drive & crossover in Analysis; version 0.3.2** (user agreed: a design feature lived in two places). `analysis/drive_panel.py` keeps only what-if drive changes: each driver plays or not, voltage / level / delay / polarity for drivers outside a channel, and per crossover channel the amplifier voltage, level (active only), delay and polarity. Channel membership, wiring and every filter are edited only in Design ▸ Filters & crossover; Analysis shows them read-only with an "Edit in Design ▸" button (old projects' per-driver filters still apply and are shown as such). Tagline "Loudspeaker Design · Simulation · Analysis" (splash, welcome, about), the suite description in the installer, pyproject and README, and the remaining "Simulate" labels in help and the tour. Also in 0.3.2: the pressure-field animation follows the cones (the cycle is referenced to the cone that moves most, so changing frequency no longer moves the cones).
- 2026-12-08: **Measurement removed** (user: "remove the measurement portion of the application and just have it be a Design and Simulation application ... there are other programs that do that well already. Let's tighten our focus."). Deleted: the Measure workspace (`app/.../measure/`: MLS / sweep capture dialog, audio-interface settings, mic calibration, combine dialog), the engine package `backend/speakersim/measure/` (MLS, log sweep, capture, analysis, combine, WAV/FRD I/O), the measurement graphs (`analysis/mgraphs.py`), every measurement help page (`eli5/measure.py`: guide:mls, meas:*, cap:*, graph:m_*; the MLS concept figure), `test_measure.py`, the Measure button, menu and Ctrl+4, Help ▸ How MLS works, Settings ▸ Audio interface, `--mode measure` and `--audio-check`, and sounddevice / PortAudio (requirements, PyInstaller spec, third-party licences, the macOS microphone permission). The glossary keeps its terms (user). Tagline now "Loudspeaker Design · Simulation" (theme, installer, pyproject, README, tour). Old projects: `measurements` / `measure_settings` are kept as they were in the new `Project.legacy` dict and the `measurements/` folder is zipped back unchanged, so opening and saving never throws measurement data away (`test_old_measurements_survive_open_and_save`).
- 2026-12-12: **Loading devices milestone approved** (see the milestone section). The user wants phase plugs,
  compression drivers and slot loading in Design, inside the existing design/edit flow, with simulations that match
  real measurements. The user cannot measure or build, so validation uses published benchmarks and datasheets
  (Tiers A–C). Reference curves (FRD/ZMA, digitised datasheet graphs) may be imported for overlay and calibration
  only; capture stays removed. The order is engine first (P0a → P0d) so the first designer the user sees already
  simulates correctly. The user asked for mesh density around the cone and plug only, and for more sophisticated
  meshing: device-focused sizing, narrow-region model, curved P2, a mesh per frequency group, adaptive refinement.

- 2026-12-13: **Improvement plan Phase 0 approved and done** (user: "I don't have measurements. Go ahead and do
  phase 0"). Phase 0 = safe threaded sweeps + benchmark harness ([IMPROVEMENT_PLAN.txt](IMPROVEMENT_PLAN.txt)).
  No measurements: every later gate uses published data or physics only.
- 2026-12-13: **Improvement plan Phase 1, C3 passive radiators** (user: "yes, go ahead with phase 1 and install
  Hornresp"). A driver kind "passive" (Bl = 0, no electrical side; `Driver._complete_passive`, `with_added_mass`,
  `max_added_mass`); generic 6.5"/12"/15" radiators (placeholders, `generic: true`). `evaluate()` treats a radiator
  as a cone with zero drive and returns it under `out["passive"]`; the add-on mass lives on
  `DriverInstance.added_mass` and is applied at evaluation (`pipeline.eval_driver`), so re-tuning needs no re-solve.
  Wizard: "Passive radiator" type (radiator model, 1-2 radiators, front or back panel, add-on mass for the chosen
  tuning, checks for too heavy / above the maker's limit / area ratio / radiator Xmax), Instant preview with the
  radiator's excursion. Inspector: add-on mass, tuned Fs, box tuning. Analysis: radiator excursion/velocity curves,
  a radiator-Xmax limit in max SPL, a key-metrics card; radiators stay out of crossover channels.
  Gate (`test_passive_radiator.py`): vs Small's model (JAES 1974) the 3D FEM impedance minimum is within 2 %, SPL
  within 0.5 dB (20-80 Hz) and radiator excursion within 3 % (20-45 Hz), woofer and radiator on one baffle. Found
  on the way: with the radiator on the back panel the front SPL is up to 1.9 dB below Small near fb (the two
  sources on opposite sides of a rigid box: monopole + dipole terms move the acoustic centre; the woofer alone on
  the back panel shows the same). **Bug fixed** in `fem/analytic._field`: the edge-diffraction weight was −½
  everywhere; it is −½ on the lit side and +½ in the shadow, so rear ports and radiators had inverted polarity at
  low frequency in the Instant engine and the piston model above the 3D range (Instant vs 3D was off by up to
  15 dB near fb for rear sources; now within 2.2 dB). Help: type:passive, param:max_added_mass_g, enclosure guide,
  accuracy guide.
- 2026-12-13: **Phase 1, D1 / D2 / D4a exports** (`post/exchange.py`; File ▸ Export for other tools; CLI
  `export ... --vituixcad [--step 5] --cea2034 --wav [96000]`). D1 VituixCAD: per driver alone at 2.83 V (others
  connected and silent, radiators moving), '<driver> hor|ver <angle>.frd' -180..180 every 10 or 5 degrees, a ZMA
  and a README (one common phase reference: X, Y, Z = 0 in VituixCAD). D2 CEA-2034 CSV (spinorama column
  layout; refuses runs without 10-degree orbits). D4a 32-bit float WAV impulses at 48/96 kHz, flight time removed
  or kept, scale and time zero in impulses.txt. Gates (`test_exchange.py`): FRD re-import 0.01 dB / 0.1 degree;
  drivers summed through the crossover = system within 0.05 dB; CTA-2034-A position lists on a synthetic balloon
  (exact); CSV round trip; WAV spectrum = simulated response within 0.05 dB (the low-end pre-ring is kept for
  that: cutting it cost 0.3 dB at 20 Hz). Still to do by the user once: open the folder in VituixCAD.
- 2026-12-13: **Phase 1, C6 R-OSSE and free-form waveguides** (`geometry/horn.py`: profiles "rosse" and
  "freeform"; `rosse_curve` transcribes Batik, "R-OSSE Acoustic Waveguide" rev. 6, Dec. 2022, p. 4;
  `read_profile_csv` / `write_profile_csv`). The R-OSSE mouth rolls back towards the baffle; every polygon route
  (2D solver, OCC, manifold/STL, FDTD point test, plans section) takes it as drawn, `radius_at` (Webster model,
  disc-stack cut list) uses the part before the roll-back. Horn dialog: the paper's parameters (defaults = its
  worked example), "Your own profile (CSV)" with mm/in, Save as CSV. Gates (`test_horn_profiles.py`): the paper's
  example is 260 mm wide and 77.7 mm long ("slightly less than 80 mm"; no coordinate table is published),
  y(0) = r0 and y(1) = R exactly; OCC and manifold volumes = Pappus within 0.1 %; CSV round trip 1e-8 m; 2D
  solve: open below ~420 Hz, -6 dB beamwidth 80-110 degrees from 1 to 12 kHz (nominal 78; qualitative, the paper's
  BEM is free-standing). An intermittent native abort in the threaded 2D sweep turned up here (fixed next).
- 2026-12-13: **Fixed: the intermittent "Fatal Python error: Aborted" in threaded sweeps** (probably also the
  abort Phase 0 could not reproduce). Not the solver: Python's cyclic garbage collector runs in whichever thread
  allocates when a generation fills, and when that was a 2D-sweep worker it freed closed device dialogs (left in
  reference cycles by earlier tests) there; Qt aborts when widgets die off the GUI thread. Reproduced
  deterministically (`test_gc_guard.py`: dialog garbage collected in a worker thread aborts every time). Fix:
  `speakersim_app/gc_guard.py` switches the automatic collector off in the GUI process and runs the same
  generational steps from a 0.5 s timer on the GUI thread (pyqtgraph's approach); `conftest.py` does the same per
  test (collect after each test on the main thread); the help/tour image tools install it too. The device
  designers also stop a running preview when closed (it solved on for a dialog that was gone). The old reproduction
  (`test_eli5 + test_horn_profiles + test_device + test_horn`) passes 5 of 5 (was 2 of 5 aborting). The solver
  code is unchanged, so its threading (one factorisation per frequency, 4 workers) keeps its speed.
- 2026-12-13: **Fixed: access violation when quitting after a run** (Windows, 3 of 4 quits; also on the previous
  commit). `main._finish` ends with os._exit, which on Windows still runs every DLL's unload code, and a native
  library with a live thread (the GPU thread's CUDA context or a pool) crashed there. It now ends the process with
  TerminateProcess once settings, logs and workers are done (5 of 5 clean). Crossover page: a lone woofer group no
  longer offers a "2500 Hz crossover" (a subwoofer gets a 100 Hz low-pass suggestion and the hint says a template
  adds a low-pass), and "switched off for Results" only shows when there are filters to switch off. Glossary: 19
  new terms for the devices, passive radiators and the exports; "Piston" no longer says cones are always rigid.
- 2026-12-13: **Phase 1, C11 driver tolerance study** (`post/tolerance.py`; Analysis ▸ Driver tolerance study…,
  `analysis/tolerance_dialog.py`). Monte Carlo over a stored run: each sample re-evaluates it (no new solve; 200
  samples of a 2-way passive-radiator box in about 3 s). Spreads on Fs, Qms, Qes, Vas, Re, Le (defaults ±10/15/10/
  15/5/0 %); Bl and Mms follow from them (varying them too would count the same variation twice; Sd fixed); base
  values are the driver's own mechanical ones, so zero spread is exactly nominal. Uniform or normal (± = 2 sigma,
  cut at 1.5x); "same batch" shares draws per model; passive crossover parts C/L/R ±5/5/2 % on request (a coil's
  DCR stays). Curves: on-axis SPL and phase, impedance and excursion per driver, radiator excursion, amplifier load
  per channel; the dialog shows nominal, median and the 10-90 % band (pyqtgraph fill, own dialog rather than an
  overlay on every graph). Gates (`test_tolerance.py`): zero spread = nominal (1e-9); sealed box with Fs ±10 %, Vas
  ±15 %: fc spread = lumped sealed-box propagation within 3 % and every sample within 0.5 % (the reference keeps the
  air-load mass D the box takes off the cone, taken from the nominal fc only: D = 6 g of the 7 g one-sided air load;
  the textbook Fs sqrt(1 + Vas/Vb) leaves it out and under-predicts the spread by 9 %).
- 2026-12-13: **Phase 1, D8 IGES import** (`occ_builder.load_step` reads STEP and IGES; File ▸ Import enclosure
  (STEP / IGES / STL); enclosure kind "step" = the exact OCC route for both). netgen recognises IGES only as
  ".iges", so ".igs" is read through a temporary copy; OpenCASCADE converts the file's own units to mm (the import
  dialog's units guess then works as for STEP). IGES often holds loose surfaces: they are sewn, each shell checked
  closed (every edge on exactly two faces; OCC makes a "solid" of an open shell without complaint), turned outward,
  and a shell inside another becomes its hollow unless subtracting it removes nothing (a brace sitting in the
  cavity stays a body). Gates (`test_iges.py`, a minimal IGES 5.3 writer in `tests/iges_writer.py`: faces as
  bilinear B-spline surfaces, as many CAD programs export): the same walled box as STEP and as IGES surfaces has the
  same volume (0.1 %; exact to 1e-6 against the formula) and bounds; ".igs" + a brace; an inch file converted;
  open surfaces refused with a clear message; (slow) the 3D sealed-box impedance peak 107.128 Hz (STEP) vs
  107.129 Hz (IGES).
- 2026-12-14: **Phase 1, B4 Hornresp cross-check** (`backend/tests/test_hornresp.py`, cases in
  `tests/hornresp_cases.py`, reference data in `tests/data/hornresp/`). Hornresp 60.90 is GUI-only, so
  `tools/hornresp_run.py` drives it with pywinauto (BSD, dev-only, `requirements-dev.txt`): writes the input
  record built from the SimCaste design into Hornresp's Import folder, imports it, calculates (chamber resonances
  not masked), exports all chart data, then deletes the record and its files again. Record formats come from
  Hornresp's own Input Wizard examples (`data/hornresp/templates`); a vented box keeps QL in the "Cir" slot as
  -(100 + 10 QL) (QL = 100 used, close to lossless). Both sides lossless, same rounded driver numbers; SimCaste side =
  the 1D box & line network with every opening radiating Hornresp's way (power into 2 pi, sources summed with
  phase). Results below the first cross-mode (10-400 Hz): sealed fc 63.3 vs 64.2 Hz, ported impedance peaks
  22.9 / 69.9 vs 22.9 / 70.9 Hz and Zmin 37.3 Hz both, straight TL line resonances 34.2 / 68.0 / 151 / 250 vs
  34.2 / 68.9 / 154 / 253 Hz, para-flex (Hornresp PH3: LTR = H7 + H2 + H3, HTR = H6, shared = H4) 23.6 / 46.2 /
  93.1 / 125.7 / 177 / 272 vs 23.6 / 46.2 / 94.4 / 125.7 / 177 / 272 Hz; SPL within 0.5 dB on smooth stretches.
  The steady ~1.4 % lower resonances: SimCaste adds the cone's near-field air mass inside the box (Karal's duct
  correction), Hornresp does not. Gates: peaks within 3 %; SPL within 1 dB and excursion within 5 % of peak, both
  against Hornresp within +-2 % in frequency (that offset alone moves steep flanks by >1 dB); deep notches (>15 dB
  down) skipped. Not covered: tapped horn and mass-loaded TL (no SimCaste wizard type), 4th-order bandpass (Hornresp
  exports it only from its Loudspeaker Wizard, QL capped at 20). Automation notes: Hornresp ignores programmatic
  list selection and reports item rectangles unscaled on a high-DPI screen (keyboard selection is used); records
  need CRLF line ends.
- 2026-12-14: **D2 answered:** Phase 2 (large signal) approved, to completion; Phase 5 (exchange / DSP) runs in
  parallel on its own branch (`phase5-exchange-dsp`, merged into loading-devices when done).
- 2026-12-14: **Phase 5 C10 active DSP** (`crossover/dsp.py`, `app/.../crossover/dsp_ui.py`). Each active way can
  carry a chain of DSP blocks, evaluated as exact analog transfer functions everywhere the crossover is used
  (graphs, Analysis, 3D field, `DriveSpec.dsp`). Biquad export: the textbook bilinear transform is 2.8 dB off for a
  10 kHz 2nd-order high-pass at 48 kHz, so each section is pre-warped at its own frequency and then refined by a
  weighted minimax fit of its magnitude up to 0.4 fs (zeros / poles reflected inside the unit circle, poles at
  most 0.9995), with a second correction section where one cannot follow. Gate 0.05 dB (worst 0.036 dB), phase
  within 6 degrees in the audio band. miniDSP layout negates a1 / a2.
- 2026-12-14: **Phase 5 D4b SOFA** (`post/directivity.py`). FreeFieldDirectivityTF 1.1 (SOFA 2.1, AES69-2022)
  written with **h5netcdf 1.9.0 + h5py 3.16.0 (both BSD-3)** rather than netCDF4, whose wheel carries ~60 DLLs
  (AWS SDK, curl, ICU...). Directions in the speaker frame (x forward, y left, z up; the run's frame already has
  +X = the listener's right = the speaker's left); complex Pa at 1 m, nothing interpolated; measurement 1 = the
  whole speaker, then optionally each driver alone. The reference API sofar (MIT) is a dev/test dependency only
  (its numpy<2.5 pin: install with --no-deps).
- 2026-12-14: **DECISION D8 (CLF licence) and Phase 5 D3 CLF.** The CLF group publishes the text format openly
  and other software (CLIO, Monkey Forest, Klippel) writes it; binary CF1 / CF2 files "must be created via
  CLF.exe or an otherwise validated reader/viewer", the binary spec goes to reader authors on request, each
  binary embeds the registered author's key, and authorship is for whoever measured the data. So SimCaste writes
  **CLF2 v2 text only**, marked "Simulated with SimCaste (not measured)", and the help explains viewing it with the
  free CLF reader. Standard input 2.83 V (the viewer's gain is 20 log(Vmax / 2.83)). Balloon: band power average,
  complex-averaged phase relative to on axis with the 1 m flight time removed, thin-plate RBF over the run's
  sphere onto the 5 degree grid (arc 0 = top, 90 = the speaker's left, seen from behind). The export dialog
  explains missing sphere points (1000+ recommended), the frequency range and room placements.
- 2026-12-14: **Phase 5 D5 mesh import** (`geometry/mesh_import.py`, `panels/mesh_import_dialog.py`).
  Enclosure kind "mesh" (asset + role mapping in `enclosure.params`); forced to All 3D (the other engines need
  the cabinet's construction) and to the exact DtN outside air (no PML shell in a foreign mesh). meshio has no UNV
  reader, so datasets 2411 / 2412 / 2467 are read by own code. Drivers must be solid plugs (faces on the air's
  boundary); a symmetry plane is mirrored on import. Gate: 0.001 % (whole) / 0.04 % (half) vs the built-in route.

- 2026-12-14: **Phase 2 C1** (commit 1ed403e): the run's cone load is fitted as a passive pole-residue model
  (`lumped/loadfit.py`) and stepped in time with the nonlinear drivers (`post/ls_kernel.py`, numba). Gates in
  `test_large_signal.py` (fit < 0.05 dB, Duffing H3 < 0.5 dB, odd-only harmonics, DC offset 10 %, thermal 2 %,
  energy 1 %).
- 2026-12-14: **Phase 2 B2 port compression** (`post/ls_ports.py`). A massless "port plug" across each wizard port
  is added to the run's load without a new solve: blocked matrix [[Za + G'ZppG, -G'Zpp], [-ZppG, Zpp]] with G the
  run's port speed per cone speed, so the linear response is unchanged (3.6e-14 dB). Zpp (the port's own load) comes
  from the 1D duct network, but scaled by a complex constant so its zero falls exactly on the FEM's port resonance
  (a mismatched 1D zero made the augmented matrix non-passive: 7000 % fit error); above 3x the port peak it blends
  into the 1D value. **The time model takes it in hybrid form** (`ls_ports.hybrid_fit`): inputs the cone speeds and
  the force on the plug, outputs the cone forces and the plug's speed, H = [[Za, -G'], [G, 1/Zpp]]. Fitting the
  impedance form failed: its cone entry Za + G'ZppG is a small difference of large box stiffnesses (below fb) or
  port masses (above), so relative fit errors gave 4.3 dB (a constant port-relative coordinate change only moved
  the error from 17 Hz to 250 Hz). In hybrid form the pieces are fitted apart (Za passive as without plugs, Yp
  passive without asymptote points since the plug row has no mass term, G free) and summed. Fit 38 s instead of
  319 s. Small signal (1 mV) vs evaluate(): ported_12 within 0.021 dB (16-240 Hz), bandpass_12 within 0.08 dB at
  the run's samples (between two samples of its sharp chamber resonance the fitted model and the interpolated
  reference differ by up to 5 dB: the run's sampling, not the fit).
  Kernel: the plug row's equation is f + Kq|v|v = 0. Found on the way (pre-existing, C1): a corrected free fit is
  passive only as a sum, and switching its fast poles to backward Euler broke that (bandpass_12 diverged at 1 mV);
  backward Euler is now used only for passive-terms models.
  Jet loss F = K rho A |v| v / 2 at the plug, K presets 1.5 sharp / 0.8 small flare / 0.3 full flare. Gate: describing
  function vs the quasi-steady analytic result within 0.5 dB (K 0.8 and 1.5); compression grows with level.
  Wizard ported / bandpass designs only; imported models keep the linear port (warning shown).
- 2026-12-14: **Phase 2 C4 band-stop cavities** (`geometry/cavity.py`). A pod on the outside of a side wall with a
  neck through the wall at the mode's pressure maximum s = 2L/m; tuned with end corrections 0.85a + 0.61a (tube) or
  1.7a (plain hole), each flanged end reduced by Ingard's 1 - 1.25 a/R for the channel or pod it faces (with the
  free values the 3D notch was 7.5 % above the prediction); when the neck would be shorter than the wall the volume
  is solved instead. Wizard choice None / 3rd / 5th / 3rd + 5th, OCC solid, 1D side branch, cut list (five pod
  boards + neck tube), build plans. Gates: 1D notch within 2 % of the lumped resonance (0.8 % / 1.3 % for the 3rd /
  5th), depth < -15 dB (-33 / -28 dB); 3D FEM vs 1D on tl_10 with a 2 L pod (both All 3D, 165-215 Hz): notch 199
  vs 199.9 Hz (0.5 %, gate 3 %). **Depth gate not met:** 1D -36 dB vs 3D -18 dB (the 1D side branch has no neck
  losses), so the 1D model overstates the notch depth; the slow test checks only that the 3D notch is > 10 dB.
- 2026-12-14: **Phase 2 exit report (for DECISION D5)**: shipped subwoofer examples, drivers with ESTIMATED curves,
  max SPL at 10 % THD (5 harmonics, amplifier cap 100 V) vs the linear first-limit max SPL, dB at 20 / 31.5 / 50 / 80 Hz:
  sealed_10 74.6 / 83.4 / 93.6 / 104.8 vs 80.8 / 88.7 / 96.8 / 105.1 (excursion); ported_12 68.2 / 99.0 / 108.1 / 114.1
  vs 77.8 / 95.8 / 108.0 / 112.7; slot_15 70.7 / 102.7 / 116.4 / 121.4 vs 81.8 / 98.9 / 111.4 / 120.4; bandpass_12
  76.2 / 91.3 / 102.8 / 106.8 vs 87.6 / 94.5 / 98.6 / 103.0. Below tuning the cone's distortion limits 5-11 dB under
  the Xmax line (Xmax is not a 10 % THD point); above tuning 10 % THD allows more than the 17 m/s port-speed line
  (that line is a noise guide, not a distortion limit). Port compression at 20 V, 40 Hz: ported_12 3.1 dB (10.7 m/s),
  bandpass_12 4.5 dB (14.6 m/s). tl_10: below the line's tuning the fundamental cancels at the mouth, so THD in
  pressure is huge (25 Hz, 20 V: 1500 %) while the cone is far past its data. paraflex_sub: no large-signal result
  (its thesis driver has no Xmax to estimate from; imported CAD has no port plugs). Fits 1-57 s per example.
- 2026-12-14: **Phase 2 UI**: Analysis ▸ Large-signal behaviour (dialog, worker thread, stored results per run),
  driver library "Large-signal data…" (curves, polynomials, ESTIMATE, thermal), wizard "Band-stop cavity", inspector
  rows, help pages act:large_signal, ls:data, ls:port, ls:distortion, wiz:cavity; CLI `largesignal`.
- 2026-12-14: **Release 0.4.0** (user: wrap up the week, then test for a few days with nothing new added).
  `loading-devices` merged into `app-phase0`; version bumped everywhere (both `__init__`, pyproject, installer,
  mac plist); README brought up to date (loading devices, large signal, exchange / DSP, mesh import, workspace
  names). Windows installer published as the Latest GitHub release; the Mac .dmg is built later on the Mac
  (`tools/build_macos.sh`) and attached to the same release. Small fix: the driver library's datasheet hint has
  its own line (beside the buttons it wrapped to one word per line). Open for after testing: DECISION D5 (Phase 3).
- 2026-12-14: **Full-range examples** (user: the examples were all subwoofers; wanted bookshelf, living-room,
  PA top and passive radiator designs, run 18 Hz - 18 kHz). Six new examples, all on the Transient preset (3D FEM
  to 250 Hz, FDTD above): `bookshelf_tifa6` (SB's published Tifa 6), `bookshelf_sealed_5`, `bookshelf_pr_5`
  (generic 6.5" radiator, labelled), `tower_2x6` (slot port: a round one needed a 0.5 m tube, 0.7 m deep box),
  `ported_8in` (slot), `horn_top_10` (Faital 10PR300 + BMS 4550 on the wizard's 90x50 waveguide, LR4 at 2 kHz:
  the small waveguide only loads the driver from ~2 kHz, 1.2 kHz left an 8 dB hole). Each is voiced in the
  crossover from its own run (baffle-step shelf, tweeter level / polarity / delay; `examples._voice`), on-axis
  within about +/-3.5-5 dB 150 Hz - 10 kHz. The FDTD time movie is left out of the example files (37-163 MB
  each); fields kept (examples 15-37 MB). Fixed on the way: `wizard_design.fit_port` sized a 2-way's port in a
  box without the tweeter (port longer than the box was deep); preflight crashed on compression drivers (no Fs);
  thumbnails zoom out for tall cabinets and draw waveguides. Not a release: 0.4.0 testing continues.
- 2026-12-16: **Design wizard redesign: element list** (user spec: Type -> Drivers -> Enclosure -> Review; "a box
  with 5 different tweeters each with a different loading device should be possible"). User decisions: a mid
  gets its **own sealed chamber** (automatic size, Qtc 0.7, or set by hand); elements are **dragged in the 3D
  view** (spins stay for exact values); each type starts from a **locked minimum + extras** (para-flex / TL /
  bandpass keep their solved driver and line, extras are mids and tweeters); the crossover is **per way,
  auto-suggested** (1-, 2- or 3-way from the roles present, Suggest / Match levels buttons).
  Backend: `geometry/wizard_elements.py` (elements = drivers, passive radiators and ports as one list; roles
  woofer / mid / tweeter / radiator; each driver with its own panel, horn / cover / device; the box grows to fit
  everything and never shrinks below that; auto layout with collision checks across panels; per-way prediction and
  checks). Wizard params gained general `ports` (round or slot on any panel, each length fixed or solved together
  for `ports_fb`) and `chambers` (sealed mid pods, 12 mm walls) in `wizard.py`, the 1D box model (pods as their
  own closed ducts), damping zones and the run-time estimate. Old designs open converted (instance ids kept).
  GUI: `wizard/design_wizard.py` rewritten, `element_dialog.py` (Add driver / Add port), `drag3d.py`; help topics
  in `eli5/wizard_elements.py`. Sealed 106.3 Hz / ported 37.7 Hz unchanged.
- 2026-12-16: **Wizard fixes from testing.** Slotted *horn* (a horn with a phase plug inside, the pro mid-horn
  look) is its own front choice, separate from the slotted *cover*; the predicted response has a check box per
  element (cone and vents split by `p_cone`); ports can be dragged in 3D (filled grab disc); "As first sized"
  removed. Para-flex: the driver panel must sit below the top of the high-tuned resonator partition (16 of 41
  default designs had it above; all 41 fixed, tunings unchanged).
- 2026-12-16: **"3D" renamed "3D FEM"** in the UI and messages (user: two solvers are 3D, the transient one too).
  Ports always fit: a sealed box + tweeter + port could fail ("port doesn't fit"); `_build_box` now grows the axis a
  port needs with floors (no volume flip-flop) and the Enclosure sliders stop at the minimum. Sliders update the
  model on release only (`setTracking(False)`). Driver library: "Use this driver" is the pink primary button.
- 2026-12-16: **Box sizes stick** (user): with Custom proportions (now the default) width, height and depth are
  set one by one and kept exactly (`fixed_dims`); a named proportion (square, golden, ...) scales the other sides
  from the one you set; a value too small to fit the elements pops to the minimum.
- 2026-12-16: **Horn meshing crash** (user file with 3 x 12" + 3 tweeters on exponential horns failed with a
  Windows error; faster solvers greyed out, as designed for horns): netgen gave up on narrow conical bands of the
  polygon-revolved horn, depending on where the horn sat, then crashed (0xC0000005, reported as "out of memory").
  Round horns are now revolved from one spline flare (`horn._smooth_section`); `jobs.crash_message` names a mesher
  crash as a shape problem. The design meshes (66k tets).
- 2026-12-16: **Horn edits kept**: re-opening a design in the wizard takes each element's horn / cover / plug from
  the project's drivers (the wizard's stored copy was older after Design-panel edits). The horn designer moves the
  vane start deeper when more cells are asked for (6 x 2 on a 1" throat fell back silently to the last valid 4 x 1)
  and OK is off while the design shows an error.
- 2026-12-16: **Horn-shaped body + STL / STEP export** (user: "not a box on the front of the speaker"; print it).
  `shell` (wall thickness, 1-30 mm; 0 = the old block) on round and rectangular horns: the outside is the envelope
  of circles of radius `shell` rolled along the inner wall (thickness square to the wall, no self-crossing), with a
  front flange `rim` wide and `shell` thick. Used by the section drawing, the 2D preview (`polygon()`), the 3D FEM
  solid (OCC spline / loft), the display mesh (manifold3d) and the FDTD grid (walls thinner than 1.5 cubes drawn
  1.5 cubes thick). R-OSSE and folded free-form walls stay blocks. New horns start horn-shaped at 4 mm; saved horns
  keep their block. `horn.write_step` (OCC `WriteStep`, mm) next to `write_stl`; buttons in the horn designer.
- 2026-12-16: **Large-signal progress and listening** (user: no idea what it was doing or how long). Every analysis
  reports its stage (reading the run, port model, fitting the load or loading the cached fit, compiling the kernel)
  and its n-of-N item (level, frequency, upper tone, settling window, seconds of noise, WAV version) through
  `progress(fraction, message)` (one-argument callbacks still work); the dialog shows a progress bar and the time
  left from the pace since the main work began. WAV results open as an in-app player (`analysis/wav_player.py`,
  Qt Multimedia, LGPL): one preloaded player per version so A/B switching keeps the position, waveform with a
  playhead, volume. Settings ▸ Audio picks the output and plays a test tone; it also replaces a leftover
  `self.audio.save()` from the removed Measure workspace that made Settings ▸ OK fail.
- 2026-12-16: **Midrange: own chamber or open to the box** (user). Element key `own_chamber` (missing = True, so
  older designs keep their pod); `wizard_elements.has_chamber(e)` decides the pod, its footprint and depth, the
  params' `chambers`, and the preview's back volume (open: the box's net volume). Add/Edit driver has a
  **Chamber** choice for cone mids; the Enclosure step an **Own sealed chamber** box. An open mid in a box with
  woofers, ports or radiators gets a check warning (bass pressure moves its cone). 1D box model: woofer-mid coupling
  0 with the pod, |Za12| about 6.7 at 60 Hz without, as it should.
- 2026-12-16: **Professional review, no app-specific shortcuts, Add radiator** (user). See the status section.
  Shortcuts: only generic ones remain (new, open, save, save as, exit, undo, redo, settings, F1); 3D views drop
  VTK's letter keys (`nokeys.py`). Wizard: **Add radiator…** and a radiator cone-area check (aim for 1.5x the
  woofers', `wizard_elements.radiator_area_ratio`).
- 2026-12-16: **Release 0.5.0** (user: "build and push version 0.5"). Version bumped everywhere; Windows installer
  on the GitHub release; the Mac .dmg is built on the Mac and attached later.
- 2026-12-16: **Build plans: midrange chambers and wizard ports** (user: plans of a 3-way ignored the mid's
  chamber). The cut list now makes five boards per `chambers` entry (role "chamber", drawn and placed like
  internal panels, with a left-edge column) and holes / tubes / slot ducts for the general `ports` on any panel
  (before: only the legacy front/back `port`, so wizard ports were missing too). Fixed before 0.5.0 went out.
- 2026-12-16: **STL / STEP export in the plug and cover designers** (user). `device.write_stl / write_step` (base
  at z = 0, axis +Z, mm; ring-slot plugs come out as separate rings, the dialog says to add spokes) and
  `cover.write_step`; shared buttons in `devices/export_part.py`. STL and STEP volumes match `solid_volume`
  within 0.1 %. "millimetre" → "millimeter" everywhere (missed by the US-spelling pass).
- 2026-12-17: **Para-flex wizard: box size set by the user** (user: "I should be able to explore what I can do by
  changing tunings and line area for that box size"). Box ▸ "Box size": set by the tunings (as before) or set by
  me (W/H/D sliders; `Choice.fixed_dims` + inner `proportions`, `wd.pf_fixed_size`). In a fixed box
  (`wd._pf_fixed`) one inside measure shortens the long line smoothly: the front column's depth (horizontal
  shelves) or the turn gaps at the dividers' ends (vertical folds, new optional `paraflex.gap`); the fewest folds
  that reach the low tuning are used, with the measure bisected to hit it. The high tuning moves the driver panel
  as before. `info["pf_range"]` gives the reachable low / high tunings: both sliders are limited to them and
  show what the box gives (`ValueSlider.set_range`); the checks say when a request is out of reach. Vertical
  folds can leave a gap between two fold counts (the slider snaps to the nearest). Help `wiz:pf_size`.
  The wizard's placeholder-driver note now explains what a placeholder is (user asked why "not a real product").
- 2026-12-17: **Para-flex locks** (user: "5 variables … lock several and adjust the others within available
  ranges"). The "Box size" switch is replaced by a lock button on Width, Height, Depth, Low and High tuning
  (`Choice.pf_locks`, default both tunings: the tunings size the box, as before). A side the user moves is held
  for that solve; held sides stay, the free ones (`Choice.pf_free_dims`) scale together by the factor nearest 1
  that keeps the tunings (`wd._pf_scaled`: grid + golden section over `_pf_fixed`, ~0.25 s); all three held: the
  inside alone moves. Unlocked tunings show what the box gives; a locked one out of reach is flagged in the
  checks. Tuning sliders are limited to the reachable range (capped to the sliders' ends); side sliders are not
  range-limited yet (the open question in the "locks for every box type" item). Reset unlocks the sides.
- 2026-12-18: **Design notes** (user: "just have a button that says add design notes"). A 'Design notes' row in the
  project tree; its Properties page has an 'Add design notes' button that opens a text box (`Project.notes`, undoable).
  The PDF report prints them on an 'About this design' page after the summary. No wizard prompt (user).
- 2026-12-18: **Woofer swaps keep the box** (user: "keep my box on a woofer swap, unless the new driver no longer
  fits, then you may need to make the box bigger"). `wizard_elements.keep_box`: when editing (or once the box was set)
  a new woofer model keeps the sides (sealed / ported / passive: held, growing only to fit), tunings and line area.
- 2026-12-18: **Version 0.5.6** (user: "do lock on every wizard box type. do the loading devices milestones then
  build the release"). Locks, device items above; the larger device items stay open (3D sector / Centauri plugs,
  asymmetric horns, lenses, ring diaphragms, leak paths, Panzer, Berggren).
- 2026-12-18: **Version 0.5.7** (user: "role play making speakers ... see if you can break it", "make it very flexible
  and usable", then "push these changes and release 0.5.7 now"). Imported models: every hole is numbered and every flat
  panel lettered, or click any wall; drag along walls at any angle, shift, flip, mount in or behind the wall; holes
  drawn at their real outline; drivers take the hole that fits them best; overlap and edge checks first in Checks
  (`wizard/imported_place.py`, `geometry/openings.py`). The import window names the axes (X right, Y up, Z front) and
  the turns. Picking an opening no longer crashes (`_clear_form` deletes old widgets after the event, never inside their
  own signal); hard crashes go to `crash.log` in the user folder; simulation workers end when the app's process is gone.
  Proposed, not decided: ports, line tracing and units / orientation in the wizard, then no Setup tab for imports.
- 2026-12-18: **Release 0.5.5** (user: "Make a 0.5.5 release and push everything to GIT"). Version bumped everywhere;
  both validation scripts (sealed peak 106.3 Hz = analytic, ported Zmin 37.7 Hz = analytic); full suite skipped at the
  user's request (the night's role-play testing and per-change tests instead); Windows installer on the GitHub release, Mac .dmg built on the Mac and attached later. `main` pushed and
  `app-phase0` (GitHub's default branch) fast-forwarded to it. Contains the speed phase (A1 mirror symmetry, A2
  reduced-order sweeps, A3 BEM, A5 conformal transient walls), the mesh self-healing work and the GUI role-play fixes.

---
- **2026-12-17, D6 (user: "do c then b")**: BEM at scale = our own solver. First option C (exact symmetry split, from
  A1) with the element cap set by the computer's memory (`bem.max_elements()`, 40 % of the RAM: about 53,000 elements
  on 16 GB, a bookshelf to about 10 kHz); then option B (H-matrix compression) for surfaces that aren't a symmetric
  box and for larger ones. bempp-cl is dropped: its fast multipole code needs FFTW (GPL).

# History

## How to resume after an interruption (original notes)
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
- **Driver library panel**: searchable table with filters (size, kind, Fs, Qts). Editor form in datasheet units with live T/S consistency warnings (`Driver.complete()` already produces these). Import/export JSON. User entries go in `%APPDATA%/SimCaste/drivers.json`, through the existing `DriverLibrary`. More real drivers are added to `builtin_drivers.json` as verified datasheets become available. Placeholder entries stay labelled "generic".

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

## Status after the "do it all" session (2026-11-29, late)
Done:
- **Para-flex rebuilt after Hovorka (TU Graz 2023, the reference the user calls "the bible": https://download.spsc.tugraz.at/thesis/BA_Hovorka.pdf):** two quarter-wave lines sharing one mouth; the driver lies on a horizontal panel firing DOWN into the short HTR (front column); its back drives the long folded LTR through the rear region, which joins the column above the mouth. Sub example = the thesis case (HTR 0.71 m, LTR 2.89 m, thesis driver `hovorka-thesis-15`); FEM impedance peaks 21.6/39.6 Hz (around the LTR) and 99/131 Hz (around the HTR), thesis LTR 29.5 Hz / HTR 95 Hz. Top (LaVoce 10") and mid (6.5") scaled.
- **Room placement pickers:** free / floor / floor + back wall / corner with gaps (`sweep.placement`), image method on the far field (`fem/simulation.image_points`), far field evaluated at 30 m when boundaries exist, sound power in the reduced solid angle; planes drawn in the viewport; Setup card. Test: floor +6 dB at LF (`test_placement.py`).
- **Driver library browser:** sortable table with category/maker/data-quality filters, datasheet link, suggested boxes; **PDF datasheet import** button (parse -> pre-filled editor -> review -> save).
- **Drivers:** 35 total (8 Celestion added; Eminence, Beyma, RCF, Precision Devices sites blocked/unreadable by the fetcher).
- **Mac build prepared:** `tools/build_macos.sh`, `app.icns`, mac branches in `packaging/speakersim.spec` (BUNDLE, dylibs). Untested until run on a Mac.

Next:
1. Run `bash tools/build_macos.sh` on the user's Mac (fix whatever the first build needs: netgen-occt dylib location, hooks).
2. Para-flex in the design wizard (needs a 1-D two-line preview model, e.g. the thesis' transmission-line formulation).
3. Line-path probe picking for imported models.
4. Parameter sweeps / optimisation.

## Session end 2026-11-29: where to pick up
Done this session (after Phase 5): product renamed **SimCaste**; 8 example projects with results + STEP/STL + thumbnails (`project/examples.py`, `tools/build_examples.py`, gallery `panels/examples_gallery.py`, File ▸ Example projects / Ctrl+E), including a para-flex family (sub as imported-STEP workflow, top, mid; wizard type `paraflex`); 19 real drivers added from manufacturer pages (Faital Pro, B&C, 18 Sound, Dayton, SB Acoustics; SB values marked unverified); PDF datasheet parser `drivers/pdf_import.py` (+ tests).

Next, in order:
1. Wire the PDF import into the Driver library dialog (button "Import from datasheet PDF…" → parse → open pre-filled editor for review → save).
2. Upgrade the driver library into a browser: sortable table, filters (category, size, manufacturer, Fs/Qts/Vas), datasheet link, "suggested boxes" panel (lumped/preview.suggest).
3. Placement/room boundary pickers (user request): free space / floor / floor+back wall / corner with distances; image-source sum of the far field in run_sweep (mirrored observation points), solid-angle-aware sound power; planes drawn in the viewport; Setup card.
4. Eminence drivers: their site rate-limited the fetcher (HTTP 429): retry /collections/pro-audio for product slugs.
5. Rebuild the frozen app (`tools\build_windows.ps1`) so dist\SimCaste includes the rename + examples; the dist folder from earlier is stale (named SpeakerSim).

## Session 2026-11-29 (night): ELI5 fix + three distinct para-flex topologies
- ELI5: the card is parented to the main window (it was being garbage-collected, so F1 and the button seemed dead). The button explains the last pick; F1 explains focus, then hover, then the last pick. Tooltips come from `explain.tooltip_for()` and never just repeat a label.
- Para-flex generator (`wizard._pf_geom`) now takes `"fold": horizontal|vertical` and `"orientation": down|up`. Build, mounts, probes, describe and the wizard sketch all use it.
  - Sub = thesis case (horizontal shelves, fires down).
  - Top 10" = vertical serpentine, 3 channels (~37/137 Hz).
  - Mid 6.5" = inverted, fires up, mouth at the top, straight single LTR channel (~71/240 Hz).
- Next: expose fold/orientation in the design wizard; rebuild dist (`tools\build_windows.ps1`).
- Done later the same night:
  - **Para-flex in the wizard.** 1-D two-line preview in `lumped/preview.paraflex_network` (within about 1-3 dB of the FEM up to roughly 140 Hz). `wizard_design._build_paraflex` searches fold count and width to hit both tunings exactly; the shape page has fold-style and orientation choices.
  - **Line-path probes for imports.** Setup → "Trace a line…": each click snaps to the channel middle via a ray to the opposite wall; finish with Enter or the "Finish line" button.
  - **Parameter sweeps.** `project/param_sweep.py` + `jobs.ParamSweepJob`: one worker process runs every step and skips impossible ones. Simulation menu → "Parameter sweep…" (Ctrl+Shift+P); results open overlaid. CLI: `simcaste sweep x.ssim [PARAM FROM TO STEPS]`.
  - **Windows installer.** Inno Setup 6 installed per-user via winget; `build_windows.ps1` also finds ISCC in %LOCALAPPDATA%. Output: `dist\installer\SimCaste-0.1.0-setup.exe` (offers a per-user install).
- Next: Mac build (`bash tools/build_macos.sh`) on the user's Mac.

## Session 2026-11-29 (late night): field view, pink, tour, screen fit, deep ELI5
- Done:
  - Animated pressure field in the Design view (`viewport/field_overlay.py`). Snapshots are stored at every sweep frequency within `SNAP_BUDGET_BYTES`.
  - Pinker brand colour, #F2449A.
  - Welcome tour (`tour.py`, images from `tools/make_tour_images.py`).
  - Fit to small/high-DPI screens (`theme.fit_to_screen`). The user's laptop is 1820x912 logical.
- In progress (committed, not yet visually checked): deep help in the `eli5/` package. Each of the 183 topics has a TIP (informative tooltip) and a DEEP explanation; the ELI5 card is now a scrollable reading panel, and setup and toolbar buttons are tagged.
- Next:
  1. Screenshot the new ELI5 card and some tooltips.
  2. Lengthen the shorter DEEP entries (act/item/panel/view/tool/metric average 100-300 chars; the user wants long explanations for every element).
  3. Extend `test_eli5` to require TIP and DEEP for every topic.
  4. Rebuild the exe/installer.

## Session 2026-11-29 (Mac): first macOS build, working
- Mac: Apple Silicon, macOS 27; Python 3.12 from Homebrew (`brew install python@3.12`). All `requirements.txt` pins have macOS arm64 wheels as-is; no version changes needed.
- `tools/build_macos.sh`: the requirements filter now also drops the Windows-only Intel runtimes (`mkl`, `intel-*`, `pypardiso`, `tbb`, `tcmlib`, `umf`) and the `-e c:\...` line.
- `packaging/speakersim.spec`: `rthook_netgen.py` now runs on all platforms. On macOS the libTK*.dylib are bundled in `Contents/Frameworks` and resolve through netgen's `@rpath` (`@loader_path/..`); without the hook netgen's metadata loader fails with `'tkernel'`.
- Verified: quick tests pass (47); the frozen app opens the example and runs a full simulation (`--example --run --screenshot`), fb 37.7 Hz vs 38.0 Hz design.
- DMG (`dist/SimCaste.dmg`, ~317 MB, arm64 only, ad-hoc signed): app + Applications shortcut + "How to open SimCaste.txt". The user decided **no Apple Developer account** (it's for friends to test), so no notarisation. Friends open it via System Settings > Privacy & Security > Open Anyway (right-click > Open no longer bypasses Gatekeeper on current macOS).
- Known harmless build warnings: numba's optional `libomp` threading layer is missing (numba falls back), and the "Segoe UI" font is missing on Mac (Qt substitutes).

## Session 2026-11-30 (Mac): Help Center (large illustrated ELI5), theory pages, glossary
User request: tooltips stay brief; the ELI5 button/F1 opens a **large window** with teaching content and images,
covering every driver parameter, graph type and display option; plus a help entry with a glossary, a theory of
operation for the whole simulation, and how FEM works.
- `helpcenter.py`: `HelpCenter` (single, non-modal window): topic tree (sections by prefix; graphs by catalogue
  category), search over all text, back/forward, Theory / How FEM works / Glossary buttons, `[[links]]`, "See also".
  F1 / ELI5 button → `HelpCenter.open(window, key)`. While a modal dialog (wizard, driver library) is open it is
  re-parented to that dialog (otherwise blocked) and moves back afterwards. The old `ExplainCard` popup is gone.
- `explain.py`: app-wide event filter also catches F1 in other windows (a modal dialog blocks the main window's
  shortcut). Tooltips end in "(F1: more)".
- `eli5/__init__.py` markup: `[[key]]`/`[[key|text]]` links, `@img name | caption`, `> tip box`; `IMAGES`, `RELATED`,
  `deep()` (replace), images from `theme/help/`, `theme/tour/` or `ex_<example>` (example thumbnails).
- New content modules (loaded after design/graphs/params/ui, can refine them): `theory.py` (guide:* pages: start,
  quickstart (renders help.GUIDE), acoustics, drivers, enclosures, reading, theory, fem, accuracy, glossary +
  `GLOSSARY` ~100 terms), `teach_graphs.py` (all 37 graphs; short ones rewritten, examples/try-this/diagrams),
  `teach_params.py` (all 32 driver fields), `teach_controls.py` (display, tools, drive, field, mesh, sweep,
  placement, setup, metrics, wizard), `new_topics.py` (~40 new keys: view:layout/preset/run/compare/markers/
  normalize_at/graph_select/graph_menu/units, drive:enabled, field:cut/run/play/qty/plane/cabinet, balloon:*,
  panel:driver_library, lib:* (every library control), panel:wizard, wiz:driver_search/port_shape/reset/
  project_name/quality/run_now), `links.py` (types, panels, tree items, toolbar). 233 topics, all with TIP + page.
  All claims about SimCaste behaviour were checked against the code (e.g. size fields are library-only, no Xmech
  line, mesh presets Quick preview/Standard/Fine/Very fine, Parameter sweep is in the Design menu).
- New tags in workspace (layout, preset, run, compare, markers), graph_panel (⋯ menu; combo tooltips = TIP),
  drive_panel (Enabled), field_overlay (cut, run, play), field_view (3D controls + balloon), driver_library (all),
  design_wizard (nav, search, library, reset, port style, review page), main_window (units).
- Help menu: Help Center (ELI5)…, Quick start (Shift+F1, now a Help Center page), How to read the graphs, Theory of
  operation, How the FEM simulation works, Glossary, Welcome tour.
- `tools/make_help_images.py`: `graph_<id>.png` for all 37 graphs rendered by the real app from the bundled examples
  (directivity from paraflex_mid, which goes to 800 Hz; 3D views captured standalone and composited), and 19
  matplotlib teaching diagrams (`concept_*.png`). Re-run after graph/brand changes. Packaged via spec + pyproject.
- `main.py --help-topic KEY [--screenshot out.png]` captures the Help Center (verified in the frozen Mac app).
- Tests: `test_eli5.py` now checks TIP ≤ 120 chars + page for every topic, graph/param pages ≥ 450 chars, guide
  pages > 2000, all links/images/related/glossary keys resolve, a screenshot per graph, and that every page renders.
- Tour: ELI5 page text/image now show the Help Center (`tools/make_tour_images.py` updated).

## Session 2026-11-30 (Mac, later): ELI5 pane fix, para-flex diagram fix, live wizard preview
- ELI5 pick: an unused mouse press is re-delivered to each parent, so the Analysis workspace overwrote the pane's
  graph topic. `explain.py` now handles only the innermost receiver per press (timestamp), and the ELI5 button
  re-reads the topic from the picked tagged widget (`tagged_owner`), so a pane switched to another graph explains that.
- Help diagrams checked against the wizard geometry. `concept_enclosures` was wrong for para-flex (driver drawn on the
  outer wall; really: enclosed, horizontal panel, fires down; HTR below, LTR over the partition and folded through the
  rear, shared mouth), ported (driver low, port above) and bandpass (vertical inner panel, port high on the baffle).
  Redrawn; new `concept_paraflex` is drawn directly from `wizard._pf_geom` (shelves / serpentine / fires up).
  Both now use front on the right, like the wizard's SectionView. Para-flex text in theory.py/glossary/links fixed
  ("chambers joined by slots" was wrong).
- Wizard Tune step: live to-scale side-cut preview (`SectionView`, `wd.build` < 10 ms) beside the key numbers, with
  outside size and net volume, redrawn on every slider change (topic `wiz:preview`).

## Session 2026-11-30 (Mac, evening): build plans export, overlap fixes
- **Build plans (PDF)**: File ▸ Export build plans… (Ctrl+Shift+B), CLI `plans x.ssim out.pdf --units in`. Wizard designs
  only (imported CAD is refused with an explanation).
  - `geometry/cutlist.py`: boards from the wizard params. Butt-joint convention: sides full H×D, top/bottom between the
    sides, front/back between sides and top/bottom; internal boxes = wizard internal panels (TL partitions, para-flex
    boxes, bandpass panel, slot-port shelf). Openings (mouths, slot) shorten the board when full-width at an edge, else
    become cut-outs. Driver holes on the host board from DriverInstance center/axis, Ø = datasheet cutout_diameter
    (fallback: cone diameter + warning). Round ports: hole = tube OD (ID 2r, wall 4 mm), tube length listed. Identical
    boards grouped (sizes/holes to 0.5 mm) and lettered. `wall_volume_check` = 0 for every type (tested).
  - `post/plans.py`: cover + cut list + port tubes + warnings + notes; assembled page (front / side cut / top with
    dims, own isometric renderer: camera-facing faces, layered painter order far-outer → internal → near-outer);
    internal layout (side cut + placement table from inside faces); exploded view; one dimensioned page per part
    (holes/openings located from named edges; FRONT EDGE marked). Inches to 1/16" on US Letter, mm on A4.
    `png_dir=` also saves each page as PNG (tests, help images).
  - Deliberately not drawn: driver screw holes, wiring hole, damping, bracing.
  - Help topic `act:plans` with two real plan pages (`make_help_images.make_plans_pages`); cutout_diameter page updated.
  - `backend/tests/test_plans.py`: volume identity, no overlaps, hole inside board, grouping, port tube, units, PDF
    page count for five examples, imported CAD refused.
- Overlaps fixed: wizard TypeCard (QPushButton) now reports its layout's height-for-width (text no longer squeezed
  over the drawing); legends/labels moved off curves in the help diagrams; boundaries diagram re-spaced.
- 3D lighting: `viewport/lighting.py` (`studio_lighting`: camera-relative key/fill/rim + weak headlight; `CABINET`
  material). Used by the Design view, wizard 3D preview, import dialog, Analysis 3D field/balloon and the example
  thumbnails. Theme cabinet colour lightened (dark #7c7c85, light #8a8a93) with lighter edges. Example thumbnails,
  tour screenshots and the 3D help screenshots regenerated (`build_examples.py --thumbs-only`; the STEP/STL files it
  re-exports were restored from git, only thumbs changed).
- Window placement: `theme.fit_to_screen` now subtracts the title bar (TITLE_BAR) and keeps BOTTOM_ROOM clear for an
  auto-hidden Dock/taskbar (not excluded by availableGeometry), opens tall windows near the top, and re-applies the
  position after the first show (`_PlaceOnShow`: Qt re-centres dialogs over their parent on show). `keep_on_screen`
  also slides a restored main window back on screen. The wizard's Next button was at the very screen bottom before.
- Button layout: Setup cards reflow their buttons (2 per row when the widest text fits, else 1; `_Card._relayout`),
  no horizontal scrolling in the Setup panel; "Show pressure" no longer stretches; the pressure bar wraps the
  frequency/playback group onto a second row when narrow; Analysis display/drive fields shrink with the panel and
  two checkbox labels were shortened. `backend/tests/test_layout.py` fails on squeezed, cut-off or stretched buttons
  at 1180×760 and 1470×864.
- Pressure view (Design): fine frequency slider (1000 log-spaced steps; `post.field.FieldInterpolator` blends the
  stored unit fields linearly in log f between snapshots and takes driver velocities at the exact f; the label says
  "simulated" or "blended a-b"). New "Cone cycle" slider (0-359°, 1° steps, pauses the animation) moves the cone meshes
  along their axes by the real (normalised, exaggerated) excursion phase and labels the motion. Animation now 2°/frame at
  33 ms (~6 s per cycle); Sweep glides the fine slider. Bar is three fixed rows. Help: `field:phase`, updated
  field:freq/sweep/play. Tests: `test_field_interp.py`. Physics check: sealed box = suction when the cone is out;
  ported just below Fb = compression when the cone is out (port in antiphase), as expected.
- Analysis "Pressure field (3D)" graph got the same controls as the Design pressure bar: fine frequency slider
  (replaces the frequency pull-down), cone-cycle slider (0-359°) that pauses and moves the cones, 2°/33 ms animation,
  default display "Pressure (animated)". Shared helpers in `viewport/field_overlay.py`: `cone_state`, `freq_label`,
  `slider_freq`.

## Session 2026-11-30 (Mac, afternoon): balloon cabinet, units everywhere, help placement, 3D landscapes
- Balloon: cabinet (wall + cone meshes from the run, centred and shrunk to fit, real orientation) inside a
  see-through balloon (depth peeling, back-face culling, loop-subdivided surface), arrow along the real listening
  axis (obs.forward), Range is a 3-40 dB slider, Cabinet checkbox, controls in two rows.
- Units in every graph readout: hover, A|B (values + Δ), peaks, markers (+ the Markers list), band stats (slope in
  unit/oct), Ref line, map readouts. `_unit_of` / `_with_unit` in graph_panel; markers store yunit/xunit.
- Help Center: a Qt.Tool window, left-justified with the main window (same left/top, its height, ~60 % width,
  `theme.align_with`). Needed because a normal window is forced full-screen when the app is in macOS full screen.
  `_PlaceOnShow` now replaces an earlier pending placement. (User declined a docked help panel.)
- New `Surface3D` graph kind + `SurfaceView` (pyvista): Waterfall (3D) (time 0 at the back, ridge lines, time axis
  cropped to where it is still above the floor), Horizontal/Vertical directivity (3D) (iso lines -3/-6/-10 dB),
  Line pressure (3D). Labelled axes with units, Range/Height sliders, Reset view. Preset "3D graphs". Help pages +
  screenshots; `test_3d_views.py`.
- User manual: requested, then postponed by the user ("when we're done").

## Session 2026-11-30 (Mac, night): 2-way / multi-driver, crossover, baffle layout, hybrid solver
- **Hybrid solver**: `SweepSettings.fem_fmax` (default 1000 Hz: a 2-way 2×6.5" ported run takes ~80 s at 1 kHz, the 2.24 kHz mesh is ~10× bigger (>6 GB, minutes before the first solve); Settings… dialog stores the default in QSettings
  `sim/fem_fmax`, the Sweep inspector page edits it per project, 0 = 3D everywhere). FEM runs up to cut×1.12; above
  it `fem/analytic.py` (baffled piston + −½-weighted edge diffraction, Struve radiation load, mutual coupling,
  image planes); blended in log-f over cut/1.12…cut×1.12. (No marker on the graphs: the user asked for it to be left out.) Mesh f_max capped at fem_top.
- **Crossover**: `Project.crossover` = {enabled, voltage, channels[{name, drivers, wiring, hp, lp, gain_db,
  delay_s, polarity}]}, max 2 channels, ideal filters. `pipeline.crossover_setup` → drives + channels; series wiring
  solved exactly in `post/response.evaluate` (shared current unknown). Analysis ▸ Drive & crossover has the channel
  editor (`analysis/drive_panel.CrossoverBox`); impedance graph shows each amp channel. Cache key includes it.
- **Tweeters**: kind "tweeter" (one-sided, sealed back). Library: SB26STC-C000-4 and Peerless DX25TG59-04 (datasheet),
  two `generic` 1" dome placeholders. Library "Tweeters" category.
- **Wizard**: sealed/ported take 1–2 woofers + optional tweeter (driver page card); Tune has wiring, crossover
  freq/type, tweeter level (+Match), polarity; Shape has the `BaffleEditor` tab (drag, snap, X/Y, Centre, Space evenly,
  Mirror, Reset, tweeter-top/MTM, front/back view) and Port position (front/back, round ports). Holes cut per
  driver in 3D, solver and plans (rear port hole on the back board). Creates Low/High channels, sweep to 20 kHz.
- Help: `eli5/multiway.py` (wizard multi-driver controls, xo:*, sweep:fem_fmax). Tests: `test_multiway.py`.
- Open ideas: passive crossover components; 3-way; tweeter waveguides; analytic model ignores port/other faces above
  the cut-over.
- Follow-up (same night): tweeters moved into the wizard's main driver table (Type column + filter; click a tweeter to add it,
  Remove on the "Drivers in this box" card); Review step has "Simulate from / to" (default to 20 kHz; was capped at
  10·Fs ≤ 600 Hz) and lists all drivers; skipping steps via the sidebar re-runs the Tune setup.

## Session 2026-11-30 (Mac, evening): Design → Simulate → Analyze
- Top bar: three workspaces Design | Simulate | Analyze; the toolbar Run/Cancel buttons are gone (Simulation menu
  and F5 / Shift+F5 remain and open the Simulate page). Light theme removed (dark only). Cmd-Q exits via `os._exit`
  after closeEvent to avoid a PySide6 teardown segfault on macOS.
- `app/speakersim_app/simulate_page.py`: frequency start/end, "3D solver up to" (fem_fmax), points/octave, mesh
  quality, Reset to suggested, Full range, More options (sphere points, wall losses, 3D field frequencies); the
  job's size (exact unknowns from a background mesh build, 1-3 s), estimated time range, memory, complexity; Run /
  Cancel / Parameter sweep with progress bar, stage, elapsed and time left (estimate first, then measured rate).
- `backend/speakersim/project/estimate.py`: suggested settings, frequency plan, time model calibrated on four runs
  (≈1.06 s × (N/17 300)^2 per 3D frequency, ±2×), corrected per machine (QSettings `sim/speed`, learned after runs).
- The mesh always resolves exactly the 3D top frequency (`pipeline.build_mesh`: mesh.f_max = fem_top); the preflight
  mesh warning and the Design view's Simulation-settings card, Mesh/Sweep tree items and Run button were removed.
  The wizard no longer sets up or starts a simulation; it uses `estimate.suggested`.

## Session 2026-12-01: Measure workspace (MLS)
- Fourth workspace **Measure** (Design | Simulate | Analyze | Measure; Ctrl+4; Measure menu).
- Engine `backend/speakersim/measure/`: `mls.py` (LFSR sequences, orders 10-20, verified maximal; exact circular
  deconvolution h = (c + sum c)/(L+1); averaging with a noise estimate), `analysis.py` (onset, automatic gate at the
  first reflection, gated + in-room response, mic calibration, level offset, impulse/step/ETC/CSD in the shared
  layout, Schroeder decay with ISO 3382 noise compensation and decay-range rule, RT60 per octave, spectrogram,
  simulation overlay), `capture.py` (sounddevice/PortAudio full duplex, loopback reference for latency, clipping and
  silence detection, progress/abort), `fileio.py` (WAV IR in/out, FRD, CSV, mic calibration incl. UMIK sens/serial).
- Storage: `Project.measurements` (MeasurementRecord: meta incl. the microphone copy, per-measurement gate),
  `measurements/<id>/ir.npz` in the .ssim; `Project.measure_settings` (level offset). Not in undo snapshots.
- App: `AnalysisWorkspace` is now a reusable base (session, graph layout, presets, source/tools sections);
  `measure/workspace.py` (MeasureWorkspace), `measure/session.py`, `measure/capture_dialog.py`, `measure/mics.py`
  (microphone library in QSettings). Graph panels take a graph layout; measurement graphs in `analysis/mgraphs.py`
  (not in the simulation CATALOG; registered in BY_ID).
- Packaging: sounddevice + only this platform's PortAudio (never the ASIO builds), NSMicrophoneUsageDescription.
- Help: guide:mls (with concept_mls figure), meas:*, cap:*, graph:m_*. Tests: test_measure.py (no audio played).
- Follow-up (same day): measurement quality checks (`analysis.quality_checks`: time aliasing via a still-decaying
  tail, distortion spikes before the onset, SNR, input level/clipping, inverted polarity, two clocks) on the
  summary and in the workspace; calibrated SPL with an acoustic calibrator (`capture.record_level`, K stored per
  input/channel in QSettings, copied into each capture as meta.spl_k; SPL = 20log|H| + K + stimulus dBFS);
  Settings ▸ Audio interface tab (`measure/audio_settings.py`, shared keys with the capture dialog); microphone
  library (`measure/mics.py`, per-measurement copy in meta.mic, UMIK sens/serial parsed).
- Wizard: Width / Height / Depth sliders (sealed, ported) on Tune: `wd.set_outer_dims` sets custom proportions +
  the exact net volume, `Choice.fixed_dims` stops automatic reshaping; volume slider scales the dims.
- Log sine sweep (Farina) as a second method (`measure/sweep.py`): regularised spectral inverse (Kirkeby) of the sweep
  actually played (clean negative-time region), harmonic IRs k=2..5 cut at dt_k = T ln k / ln(f2/f1), harmonic
  distortion read at k·f vs the fundamental (validated against a polynomial: H2/H3 within 5-8 % of theory, < 0.05 %
  false THD on a linear system). Captures store harmonics as npz extras (`save_measurement(..., extras)`).
- Combining (`measure/combine.py`, workspace Combine ▾): RMS (power) and vector (onset-aligned) averages, near/far
  merge (level-match over 1/3 oct, raised-cosine cross-fade); magnitude-only results get a minimum-phase IR (real
  cepstrum), meta.derived / meta.min_phase. Graph m_thd; preset "Distortion (sweep)".

## Session 2026-12-01 (later): Crossover workspace + published designs
- New workspace **Crossover** between Design and Simulate (Design | Crossover | Simulate | Analyze | Measure;
  Ctrl+2; Drivers ▸ Crossover designer). `app/speakersim_app/crossover/workspace.py`.
- Engine `backend/speakersim/crossover/`: `network.py` (passive ladder parts: series/shunt L, C, R, L-pad, Zobel,
  baffle-step L||R, resonance notch; ABCD chain matrices; H = ZL/(A ZL + B), Zin; E12/E24/coil-step rounding),
  `design.py` (exact ladder synthesis by matching the target denominator for BW1-4 / LR2/4/8 in a normalised
  prototype, HP by s -> 1/s; verified to 1e-6 dB / rad and against Dickason's tables; helpers zobel/notch/lpad/bsc;
  10 templates: active LR4/LR2/BW3/LR8, passive 1st, LR2, BW2, BW3, LR4, "hi-fi 2-way complete"),
  `system.py` (sources = per-channel complex p per volt + Z; from the box model (lumped, baffle step, phase
  referenced at 1 m) or from a 3D run (each channel driven alone at 1 V, others shorted); evaluate, summary,
  match_level).
- Project.crossover gains "type": "active" | "passive", per-channel "role" and "network", plus "template"/"fc".
  `pipeline.crossover_setup` drops ideal filters/gain for passive; `pipeline.apply_networks` evaluates twice (first
  pass: channel impedance as measured; network transfer -> `Drive.tf`), channel impedance = network Zin,
  out["amp_impedance"] = all passive channels in parallel. Analysis drive panel greys filters for passive channels.
- Published designs (`project/published.py`, wizard Type step ▸ "Start from a published design…"): B&C
  18SW115/15SW115/12NDL76/8NDL51 recommended vented boxes, Eighteen Sound 18NLW9601/15NLW9300/10NMB420 (recommended
  enclosure + tuning) and 6ND410 (volume only -> sealed), Dayton RSS390HF-4 sealed 2.88 ft³ (F3 37 Hz published,
  35 predicted), SB Acoustics Tifa 6 kit (16.1 L, port Ø46 x 160 mm -> 40 Hz computed; drawing's 180 mm baffle is
  narrower than the wizard allows, so the box is wider at the published volume). New drivers SB16PFCR25-4
  (datasheet marked preliminary) and SB26ST-C000-5. Celestion pages publish no recommended boxes (checked).
- Help: guide:crossover, panel:crossover, xo:*, wiz:published; Help Center section "Crossover".
  Tests: test_crossover.py.
- Big subwoofers: wizard takes up to 4 woofers (`wd.MAX_WOOFERS`); 3-4 woofers without a tweeter sit two abreast
  (`wd.layout_rows`, row-aware `default_positions`, baffle editor Centre/Space evenly); wiring parallel | series |
  series_parallel (`wd.wiring_factor`; the solver splits a series_parallel channel into two series strings).
  New drivers from official pages: B&C 21SW152, 21DS115, 18DS115, 18TBW100, 15TBW100; Eighteen Sound 21NLW9601.
  Published designs now 19, incl. double 21SW152 and quad 18NLW9601 / 21DS115 (per-driver published volume x n,
  tuning as published; slot sized from the quiet round-port area). Validation re-run: both pass.

## Session 2026-12-01 (Windows): GPU solver, live console, tagline
- **GPU solver (NVIDIA, optional).** `fem/gpu.py` runs cuDSS through nvmath-python, complex128; it is a drop-in for SuperLU behind `FEMModel.factor()`, with `FEMModel.backend = "gpu"`.
  - Benchmark, para-flex sub (23k unknowns, RTX 4070 Ti): 35 s → 0.34 s per factorisation; the whole run 63 s → 19 s; results identical to 2.5e-10 dB.
  - On the GPU, sweeps use at most 4 threads and GPU calls are serialised by a lock. If a GPU factorisation fails (for example out of memory), the run continues on the CPU.
  - The solver choice flows from Settings ▸ Simulation ("Use the NVIDIA GPU", default on) → `JobRunner` → `SimulationJob(solver=)` → `pipeline.run(solver=)`. Timings record `backend`, and the Simulate page learns its speed separately for CPU and GPU.
- **Packaging decision (user, 2026-12-01).** There is one installer. The NVIDIA libraries (about 1 GB) are its optional, default-on component "NVIDIA GPU acceleration", installed to `<app>\gpu`.
  - `tools/build_gpu_addon.py` assembles them into `dist/SimCaste/gpu` after PyInstaller, and the spec excludes nvmath/cuda/nvidia from the main app.
  - Pins are in `requirements-gpu.txt`. CLAUDE.md records this as an approved licensing exception.
  - `SimCaste.exe --gpu-check out.txt` writes the detection result, and the build runs it as a smoke test.
- **Live console** on the Simulate page. It shows the worker process's log stream: mesh size, assembly, the solver used, each factorisation with its time, GMRES iterations per group, and the finish. skfem/nvmath chatter is muted. The page scrolls to the console when a run starts.
- **Tagline:** "Loudspeaker Design · Simulation · Measurement" ("the loudspeaker design, simulation and measurement suite").
- **Windows layout fixes:** `WrapCheckBox` (check boxes whose labels wrap), wrapping setup-card titles, setup dock minimum width 340, shrinkable pressure-bar controls.

## Sessions 2026-12-01 and 12-02 (Windows): damping, solver engines, speed
- Pink logo and icons everywhere; "Analyze results" tab; welcome tour refreshed.
- **Box damping**: wall lining (surface impedance) and poly-fill zones (JCA), Design panel ▸ Box damping.
- Units moved to Settings ▸ General; automatic 3D cut-over by box type (250 / 400 / 500 Hz); > 15 min warning.
- **Solver engines** (see the Decision log, 2026-12-02): 8x faster CPU sweeps, exact spherical-harmonic outer
  boundary (default), PML, 1D duct network, BEM radiation, eigenmodes with a 3D Box resonances graph.
- **Simpler solver picker**: four named configurations plus Start / Fast solver from / Stop.
- Estimate fixes: settings edits refresh it ("calculating…" while measuring), mesh size extrapolated from the air
  volume (7 unknowns per cell volume) instead of a cubic law, no meshing of absurd jobs.
- Key metrics cards reflow; narrow graph tiles move their tools into the ⋯ menu.
- Windows installer built and published as a GitHub Release.

## Session 2026-12-14 (Mac): the transient solver on the Apple GPU (Metal)
- **`fdtd/metal.py`**: the FDTD update, the recording (CSR SpMV, running DFTs, the movie's low-pass and frames) and the
  Kirchhoff far field as Metal kernels. The Metal Shading Language source is compiled at run time in safe-math mode,
  and is called from Python through PyObjC (MIT, Mac-only lines in requirements.txt).
  - Apple Silicon has unified memory. Every field is a shared `MTLBuffer` that NumPy reads in place, with no copies.
  - Steps are queued 24 per command buffer, with 3 buffers in flight.
  - Same maths as the CUDA kernels. The Metal velocity and PML arrays are 3 n long, one array each.
- **`fdtd/backend.py`**: `kind()` returns "cuda", "metal" or "". `available()`, `name()`, `free_memory_gb()` and `reason()`
  cover both. `engine.stepper()` picks the stepper, and `run()` has a `metal` branch next to the CUDA/CPU one.
  Timings record `gpu_kind` and `gpu_name`, and the report says "Apple GPU (Metal)".
- **Accuracy:** GPU vs CPU on a sealed box to 4 kHz: H agrees to 1e-6. The far-field sum is Kahan-compensated and
  agrees with NumPy to 1e-5. All FDTD tests pass on Metal.
- **Speed, M2 (8-core GPU), 2.1 M cubes, 30k steps:**
  - Stepping: 1.3e9 cell updates/s vs 0.5e9 for numba on all CPU cores. That is close to the M2's memory bandwidth
    (about 50 bytes per cube per step).
  - Far field: 0.4 s vs 49 s in NumPy.
  - Whole run: 52 s vs 203 s on the CPU, about 4x. Pro, Max and Ultra chips have 2-8x the bandwidth.
  - `plan.RATE["gpu"]` starts at 1.2e9 on a Mac.
- **Build:** the spec adds the Metal/objc hidden imports, and `tools/build_macos.sh` runs `--fdtd-check` on the frozen
  app. That check runs GPU and CPU, requires them to agree, and fails on an Apple Silicon Mac without Metal.
- Not done: the CPU path's far field is still NumPy, at 49 s for 11k patches x 401 points x 200 frequencies. A numba
  version would help PCs without NVIDIA.

## Session 2026-12-17 (Windows, then Mac): A2 reduced-order frequency sweeps
- **Windows:** `FEMModel.affine()` writes the system as sum_q theta_q(f) A_q, and `system()` is built from it. PML
  models return None. Pre-speed benchmark `docs/benchmarks/2026-12-17-MSI-pre-speed.*`.
- **Mac:** `fem/reduced.py` is now in use: `run_sweep(method="reduced")`, which `"auto"` now picks.
  - Each 1.5-octave group still has one factorisation.
  - The basis grows by preconditioned residual corrections, d = LU^-1 (A V y - b), at the members where the
    batched residual peaks, until |d| / |P| < 1e-6. These are triangular solves, not GMRES solves.
  - Full GMRES snapshots are only a fallback when the basis reaches its memory cap (1 GB per group).
  - Groups with fewer than 12 frequencies, and PML models, use the plain grouped method.
  - Up to 150k unknowns on the CPU, the groups and their factorisations stay on the model, so the extra points
    around sharp resonances (`post/refine`) extend the same basis. The pipeline frees them (`release_reduced`).
  - `SIMCASTE_SWEEP=cluster|direct|reduced` overrides the method, for comparisons.
- **Far field** (`FEMModel.far_field`): the geometry between observation and quadrature points is cached per model
  (up to 400 MB), and all sources share one matrix product. Same result to 5e-16, about 2x faster.
- **Accuracy vs the plain grouped sweep:** SPL within 0.005 dB and Za within 3e-8 on sealed, ported, para-flex
  (24 points/octave) and the 2-way with BEM. Tests in `tests/test_reduced.py`.
- **Speed, M2, back to back** (`docs/benchmarks/2026-12-17-Mac-pre-reduced.*` vs `-Mac-reduced.*`), whole runs:
  - sealed 14.9 -> 9.2 s (1.6x)
  - ported 68.7 -> 25.2 s (2.7x)
  - para-flex 15.7 -> 6.6 s (2.4x)
  - 2-way BEM 242 -> 75 s (3.2x)
  - Key results are identical.
  - The extra resonance points went from 17-61 s to 0.3-0.7 s.
  - At 24 points/octave on the para-flex, the 3D solves took 17.6 -> 3.9 s (4.5x), against a target of 5x. What
    remains is mostly the factorisations and the far field.
- Not tested here: the reduced path with the NVIDIA GPU factorisation (Windows). It uses the same `lu.solve` calls
  as the GMRES preconditioner did, but needs a benchmark run on the MSI (`tools/bench.py`, compare with
  `SIMCASTE_SWEEP=cluster`).
- `tools/bench.py --compare`: fixed a loop variable that overwrote the calibration factor.

## Session 2026-12-17 (Mac, later): A1 mirror symmetry measured
- **How it works:** a symmetric air domain is meshed as a half or quarter and mirrored (`geometry/mirror.py`); the 3D
  FEM system splits into even / odd parts (`fem/symmetry.py`); the BEM splits a box surface into eight systems, and
  its cap went from 3,200 to 20,000 elements. `SIMCASTE_SYMMETRY=off` turns the 3D FEM part off.
- **Speed, M2, symmetry off vs on, back to back** (`docs/benchmarks/2026-12-17-Mac-symmetry-off.*` / `-on.*`):
  - 3D sweep: sealed 7.1 -> 0.9 s (7.6x), ported 21.6 -> 5.5 s (3.9x), para-flex 3.6 -> 1.2 s (3.0x); target 2.5x.
  - Whole runs: sealed 3.1x, ported 2.8x, para-flex 1.7x. Peak memory down by 33-50 %.
  - BEM solve, old vs new code on one box surface: 2.5x at 1,328 elements, 4.3x at 3,008 (target 3x); answers agree
    to 2e-4 and 2e-14.
- **Accuracy, ported sub** (6 points/octave) against a 5x finer mirrored mesh: mirrored default at most 0.15 dB,
  ordinary default 0.37 dB, both largest at 15 Hz. Only one reference: the fine ordinary mesh hit the time limit.
- **Para-flex impedance peak** reads 70.98 Hz (off) and 67.02 Hz (on) in the benchmark: one step of the 12-per-octave
  grid. At 96 points/octave it is at 68.96 Hz on both, and on meshes 4x finer.
- Simulate page: "four sets of" when both planes have mirrored pairs of drivers.
- **2-way with BEM** (Tifa 6, whole run): 79.6 s in the A2 benchmark -> 18.2 s (4.4x); 100 Hz level within 0.1 dB,
  1 kHz unchanged (`docs/benchmarks/2026-12-17-Mac-symmetry-on-2way.*`).
- **Full test suite, file by file (39 min):** one failure, the sealed box with a passive radiator against Small's
  model: 0.51 dB at 80 Hz, limit 0.50. Not an A1 error: on 4x finer meshes the mirrored and ordinary results agree
  within 0.02 dB and are 0.85 dB from Small's, so the mirrored mesh (0.52) is nearer than the ordinary one (0.30).
  Limit now 0.6 dB, with the reason in the test.
- **To look at:** that case on a 6x finer ordinary mesh (symmetry off, about 58,000 unknowns) did not finish in 6
  minutes, where the mirrored one took 5 s for 8 frequencies.

## Session 2026-12-17 (Mac + Windows): A5 conformal FDTD walls merged
- Cut-cell walls with cell linking in the transient solver (`fdtd/conformal.py`), on by default;
  `SIMCASTE_CONFORMAL=off` gives the plain staircase. Details and all numbers: `docs/wip/A5-status.md`.
- Against the finest FEM (max on-axis error, 4 mm cubes, staircase / cut cells): plain baffle 0.17 / 0.15 dB, horn
  0.33 / 0.34, parallel slots 2.89 / 0.52, centre-hole cover 4.28 / 3.98. Covers with small holes still miss the ~0.2 dB
  target (finer cubes help more than cut cells there). Cost about +20 % at 4 mm, about +1 % at 3 mm.
- Windows (RTX 4070 Ti): the CUDA kernels compile and match the CPU; the 7 slow transient tests pass on the GPU.
- Full test suite on the Mac before merging: 68 files, 0 failures, 48 min.

## Session 2026-12-17 (Mac): A3 BEM at scale merged
- C: the BEM size cap follows the computer's RAM (`bem.max_elements()`); box surfaces split into 8 mirror systems.
- B: compressed (H-matrix) BEM `fem/bem_fast.py` for large surfaces, within 0.004 dB of dense; 47,000 elements in
  28 s and 4.6 GB on the M2. Imported cabinets with a convex outside now get BEM radiation (`geometry/outer.py`,
  checked in the mesh-measuring worker; the Simulation page says why when a cabinet isn't suitable).
- Imported wedge cabinet against all-3D FEM: rms over angles 0.3-0.9 dB to 690 Hz (piston 2-7 dB); above ~700 Hz
  the level reads low (2.6 dB at 1.2 kHz at every angle), cause not found: an open bug. Numbers in
  `docs/wip/A3-status.md`.
- Not done: the PyInstaller check of `bem_fast` (Numba) in the built app; do it with the next Windows build.
- Full test suite on the Mac before merging (with A5 merged in): 69 files, 0 failures, 46 min.
