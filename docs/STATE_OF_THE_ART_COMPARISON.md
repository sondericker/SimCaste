# SimCaste against the state of the art in loudspeaker simulation

*Compared with the "State of the art in loudspeaker simulation" report (December 2026), checked against vendor
documentation, papers and developer posts on the web, and against SimCaste as of commit afd3fcf (branch
loading-devices).*

> **Updates since this comparison (as of 2026-12-16).** The text below is kept as written on that date. Since then,
> from the ranked list:
> - **Done (improvement plan phases 1, 2 and 5):** passive radiators; VituixCAD FRD/ZMA polar sets, CEA-2034 CSV
>   and WAV impulse export (D4 part); R-OSSE waveguides; IGES import; volume mesh import (gmsh, VTK, NASTRAN, UNV);
>   Monte Carlo tolerance study; Hornresp cross-check in the tests; SOFA (AES69) and CLF2 text balloon export; the
>   large-signal driver model (C1: Bl(x), Kms(x), Le(x), thermal, port compression, stepped sine, IMD, max SPL,
>   pink-noise heating) with **in-app auralisation** (A/B listening between linear, everything and each effect
>   alone, the SIM-AUR idea); band-stop cavities on lines; active DSP blocks with biquad export; the transient
>   solver on the Apple GPU (Metal).
> - **Horns (§5.4):** horn-shaped shell bodies (the outside follows the flare at a set wall thickness) besides
>   solid blocks, and **STEP export** of horns next to STL, so a horn goes straight to a 3D printer or to CAD.
> - **Design:** the wizard builds multi-way speakers from an element list (any number of drivers with their own
>   loading devices, radiators and ports, mid chambers, per-way crossover, drag in 3D).
> - **Still open** from the list: speed (DECISION D5, Phase 3: model order reduction, FEM-BEM), shell FEM of the
>   cone / diaphragm (C2), optimisation, nonlinear propagation, Klippel SCN cone-motion import, SPICE netlists (large-signal curves import as CSV or polynomials).
> The tables below still show the old ✖ marks for the items above.

---

## 1. Summary

**Where SimCaste is already strong.** Few tools put this much under one roof:
- **Solvers:**
  - a full 3D interior + exterior FEM (quadratic elements, an exact outer boundary, curved geometry);
  - a GPU transient (FDTD) solver;
  - an exterior BEM;
  - a 2D axisymmetric FEM for round parts;
  - a 1D duct network and an eigenmode solver.
- **Workflow and outputs:**
  - a guided design wizard;
  - 44 graph types, including CEA-2034 spinorama, CSD, balloons and an animated 3D field;
  - passive crossover design;
  - build plans;
  - a test suite that checks every engine against exact solutions.
- **Devices:** the loading-device work goes beyond most dedicated tools: real cone shapes with a break-up model
  fitted to measurements, phase plugs, waveguides with multi-cell vanes, slotted covers, and a compression driver
  designer with Smith slot placement. Only COMSOL, which costs far more, covers most of the same physics.

**Where SimCaste is behind.** The other tools are ahead in four areas:
1. **Large-signal behaviour:** Bl(x), Kms(x), Le(x), thermal and port compression. Klippel and LOUDSOFT FINEBox model
   these. SimCaste stops at linear small-signal response plus limit lines. For the main use case, subwoofers and
   QW/TL lines, this is the largest gap.
2. **The diaphragm as a structure:** shell or solid FEM of cones and domes, as in LOUDSOFT FINECone and COMSOL.
   SimCaste's ring model is a good approximation that can be calibrated, but it can't predict rocking modes, dome
   break-up or material lay-ups.
3. **Scale and speed of the exterior BEM:** fast multipole or H-matrix methods and GPU, as in Boundary Lab / BEAT and
   bempp-cl. SimCaste's BEM is dense and capped at 3,200 elements.
4. **Exchange with the professional toolchain:**
   - CLF and GLL directivity files for EASE and ODEON;
   - polar FRD sets for VituixCAD;
   - SOFA;
   - mesh import;
   - Klippel parameter and scan import.

**Ten improvements to start with**, ordered by value per unit of effort (details in §8):
1. **Large-signal driver model:** time-domain nonlinear Bl, Kms and Le, a thermal model and port compression,
   driven against the linear acoustic load SimCaste already computes.
2. **Passive radiators** as a driver kind, for subwoofers.
3. **Exports:** polar FRD sets for VituixCAD, a CEA-2034 CSV, CLF (CF2) balloons and SOFA directivity.
4. **Mirror symmetry** in the 3D FEM, the transient solver and the BEM: 2–4× faster on symmetric cabinets.
5. **Fast frequency sweeps** by Krylov or Padé model order reduction: about 10× fewer solves in dense sweeps and
   parameter studies.
6. **A faster, bigger BEM**, by adopting bempp-cl (MIT licence) or adding ACA/H-matrix compression and a GPU
   assembly path, so full-range spinoramas no longer need the transient solver.
7. **Axisymmetric shell FEM for cones and domes**, coupled to the existing 2D solver: physical break-up, dome
   modes, and the input for designed compression drivers.
8. **Parametric optimisation:** waveguide, plug and box objectives (power response, DI, flatness, tuning) on the fast
   engines, then a check in 3D.
9. **Cabinet panel vibration**, one-way coupled at first: plate modes and radiated output from the interior
   pressure that is already computed.
10. **Import:** Klippel LSI large-signal parameters and SCN scanned cone velocities; gmsh, VTK and NASTRAN meshes
    through meshio.

---

## 2. What held up in the report, and what didn't

The report reads well, but some claims don't survive a check. This matters for decisions, so:

| Claim in the report | What I found |
|---|---|
| AKABAK 3 / ABEC: coupled BEM + LEM, multi-driver networks with crossovers | **Confirmed.** AKABAK 3 is the successor of ABEC 3 (not of the old AkAbak network simulator). LEM for the electrical and mechanical parts, BEM for the acoustics; drivers are bound to BEM diaphragm surfaces through their T/S data. Users report long runs on big projects (half a day) and some instability. |
| LOUDSOFT: "2D/3D axisymmetric FEM + LEM", Bl(x), Kms(x), composite cone break-up | **Mostly confirmed:** FINECone is FEM of cones and domes from DXF profiles (curvilinear, variable thickness, sandwich cones, glue joints, 5–30 s per run); FINEMotor predicts Bl(x) and Xmax from the winding; FINEBox simulates voice-coil heating and power compression in closed, reflex, ABR, band-pass and interport boxes. "Axisymmetric" was not confirmed by any source. |
| Klippel SIM / SIM-AUR: large-signal simulation and auralisation | **Confirmed.** Takes Bl(x), Kms(x), Le(x), L2(x), R2(x), reluctance force and Doppler from the LSI measurement; each nonlinearity can be switched on or off and auralised separately. |
| "PafLS (Vorsprung)", listed twice (once under Klippel) | **Not supported.** The only source on PafLS (Geoff Hill, Taylor & Francis) describes it as T/S-driven templates on top of the PAFEC finite-element engine. Nothing ties it to "Vorsprung" or to Klippel. Treat it as historical. |
| COMSOL: thermoviscous acoustics, FEM–BEM, shape optimisation | **Confirmed:** thermoviscous acoustics, hybrid FEM–BEM (e.g. the vented enclosure tutorial), gradient-based shape optimisation of a horn's radiation since 6.0, and a nonlinear (Westervelt) horn tutorial. |
| Boundary Lab + BEAT: GPL, GPU (CUDA + ROCm), "automatically infers coupled interior FEM", 50–100× speed-ups, Ath integration | **Partly confirmed.** It is a free, open-source BEM tool for free-standing speakers. Its engine was split out as BEAT_Engine (JWSound on GitHub). It has CUDA (via Julia), Apple Metal and CPU back-ends. ROCm is listed as a priority, not confirmed shipped. A user reports that interior chambers break the solver ("doesn't really support interior domains"). The developer's own benchmark is 93 s vs 182 s for Bempp on a CPU (2×), not 50–100×. The licence and the Ath integration were not confirmed. |
| Strata FDTD: Python/C++/PyTorch, non-uniform grids, PML, SDF geometry | **The project exists** (MIT, R. Walters), with OpenMP C++ kernels and PyTorch GPU. Speed numbers are self-reported. |
| openCFS: MIT, aeroacoustics, PML, Nitsche grids | **Confirmed** as open-source coupled-field FEM (since 2020) with aeroacoustic wave equations and non-conforming interfaces. PML was not confirmed in the papers I read (it is likely there). |
| bempp-cl: MIT, GPU | **Confirmed:** OpenCL (CPU and GPU) and Numba back-ends, Helmholtz operators, an FMM interface. |
| Hornresp as the 1D benchmark for tapped horns, TL and Paraflex | **Confirmed**, including a Paraflex model (users thank the developers for adding it). Note: most Hornresp results are sound power, not SPL at a point. |
| "TU Graz research shows 1D TMM struggles with Paraflex" | **Not supported.** Hovorka's bachelor thesis (TU Graz 2023) *builds* a transmission-line model of the Paraflex; I found no measurement chapter and no finding that 1D fails. The need for 3D is a reasonable engineering argument, not a published result. SimCaste's own finding (para-flex lines are short and wide, so 3D is needed up to about 500 Hz) is a better basis. |
| Port compression needs Navier-Stokes / LES | **Overstated.** Industry practice is a measured, velocity-dependent port resistance (Vanderkooy 1998; Button et al., Harman, AES 2018); CFD is used for research (Pene et al., L-Acoustics, AES 2020: < 1 dB near the tuning). A lumped nonlinear port is the practical choice. |
| Meshing rules (8–12 linear / 4–6 quadratic elements per wavelength, CFL dt <= dx / (c sqrt 3), 2^4 cost for 2x frequency in FDTD) | **Correct**, and SimCaste follows them (quadratic elements at about 6 per wavelength; the transient solver at the CFL limit). |
| "Anisotropic inflation layers 3–5 elements across delta_v" in phase plugs | **True for full thermoviscous (LNS) models only.** SimCaste uses the cheaper route the vendors also recommend for engineering work: an exact narrow-slit equivalent fluid in gaps and a boundary-layer impedance on walls (COMSOL calls these Narrow Region Acoustics and the thermoviscous boundary-layer impedance). No inflation layers are needed. |
| SOFA for loudspeaker directivity | **Usable:** AES69 (SOFA) is mostly HRTF and room-response data, but its *FreeFieldDirectivityTF* convention is meant for source directivity. CLF is the open standard that EASE, ODEON and CATT read; GLL is AFMG's own format and is written with AFMG's tools. |

---

## 3. The landscape at a glance

✔ = has it, ◐ = partly or approximately, ✖ = no. Each tool is judged on its documented features.

| Capability | COMSOL | AKABAK 3 / ABEC | LOUDSOFT suite | Klippel SIM | Hornresp | Boundary Lab | VituixCAD | **SimCaste** |
|---|---|---|---|---|---|---|---|---|
| Lumped / T/S system model | ✔ | ✔ (SPICE-like LEM) | ✔ | ✔ | ✔ | ◐ | ◐ (uses measured data) | ✔ |
| 1D lines / horns (TMM) | ◐ | ✔ | ◐ | ✖ | ✔ | ✖ | ✖ | ✔ (duct network) |
| 3D interior FEM | ✔ | ✖ (BEM interior) | ◐ | ✖ | ✖ | ✖ (interiors unsupported) | ✖ | ✔ |
| Exterior BEM | ✔ | ✔ | ✖ | ✖ | ✖ | ✔ (GPU) | ✖ (diffraction tool) | ◐ (dense, 3,200 elements) |
| Exact or absorbing exterior FEM | ✔ (PML) | n/a | ◐ | ✖ | ✖ | ✖ | ✖ | ✔ (exact DtN, PML, absorbing) |
| Time domain / transient | ✔ (dG, FEM) | ✖ | ✖ | ✔ (lumped, nonlinear) | ✖ | ✖ | ✖ | ✔ (GPU FDTD) |
| Axisymmetric 2D FEM | ✔ | ✔ | ◐ | ✖ | ✖ | ✖ | ✖ | ✔ |
| Narrow-gap viscothermal losses | ✔ (also full LNS) | ◐ | ◐ | ✖ | ◐ (line losses) | ✖ | ✖ | ✔ (narrow slit + boundary layer) |
| Porous damping | ✔ (JCA, Biot) | ◐ | ◐ | ✖ | ◐ | ✖ | ✖ | ✔ (JCA, Miki) |
| Cone / dome structural FEM | ✔ | ✖ | ✔ (FINECone) | ✖ | ✖ | ✖ | ✖ | ◐ (ring model, fitted to measurements) |
| Motor magnetics Bl(x), Le(x) | ✔ (AC/DC) | ✖ | ✔ (FINEMotor) | measured (LSI) | ✖ | ✖ | ✖ | ✖ (Le, L2, R2 fit only) |
| Large-signal distortion | ✔ (with effort) | ✖ | ◐ (FINEBox thermal) | ✔ | ✖ | ✖ | ✖ | ✖ (limit lines only) |
| Thermal / power compression | ◐ | ✖ | ✔ | ✔ | ✖ | ✖ | ✖ | ✖ |
| Port compression / noise | ◐ (CFD) | ✖ | ◐ | ✖ | ✖ | ✖ | ✖ | ◐ (air-speed limits) |
| Passive radiators | ✔ | ✔ | ✔ | ◐ | ✔ | ? | ✔ | ✖ |
| Crossover design | ◐ | ✔ (active + passive) | ✔ | ✖ | ◐ | ✖ | ✔ (best in class) | ✔ (passive, Linkwitz/BW active) |
| Shape optimisation | ✔ (gradient-based) | ✖ | ✖ | ✖ | ✖ | ◐ (with Ath) | ✔ (crossover optimiser) | ◐ (plug path equaliser) |
| Phase plugs, waveguides, compression drivers | ✔ (by hand) | ✔ (with Ath) | ✖ | ✖ | ◐ (horns only) | ✔ (waveguides) | ✖ | ✔ (dedicated designers) |
| GPU acceleration | ◐ | ✖ | ✖ | ✖ | ✖ | ✔ | ✖ | ✔ (cuDSS factorisation, FDTD) |
| Spinorama / power / DI | ✔ (by hand) | ✔ | ✖ | ✖ | ✖ | ✔ | ✔ | ✔ |
| Build plans / cut lists | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✔ |
| Guided workflow for non-experts | ✖ | ✖ | ◐ | ✖ | ◐ (wizard) | ◐ | ◐ | ✔ |
| Price | very high | moderate | high | very high | free | free | free | — |

**What this means for positioning.** No single tool covers SimCaste's span: design wizard → 3D physics → devices →
crossover → build plans. The professional tools are deeper in single areas: Klippel (nonlinearity), LOUDSOFT
(transducer internals), COMSOL (anything, at a cost in expertise and money) and AKABAK (BEM + LEM networks). The
free tools (Hornresp, VituixCAD, Boundary Lab) are each a single stage of a pipeline the user stitches together by
hand. SimCaste's best strategy is to stay the integrated one and close the gaps that matter to loudspeaker *system*
designers, not to rebuild COMSOL.

---

## 4. Numerical methods: what we do vs. best practice

| Method | Best practice (report + literature) | SimCaste today | Verdict |
|---|---|---|---|
| **FEM interior** | Quadratic elements at 4–6 per wavelength; local refinement at edges, throats, flares; PML or infinite elements outside | Quadratic tets at about 6 per wavelength, curved (isoparametric) geometry, a mesh per frequency band, device-focused sizing; exact spherical DtN boundary (25–45 % fewer unknowns than an absorbing sphere), PML optional; SuperLU or GPU cuDSS, one factorisation per 1.5 octaves then GMRES | **At or above practice.** Missing: error-driven adaptive refinement (planned) and symmetry. |
| **BEM exterior** | Galerkin or collocation with higher-order elements, Burton-Miller against irregular frequencies; FMM or H-matrices; GPU; symmetry planes (4–8× less) | Collocation, constant triangles, Burton-Miller, dense; capped at 3,200 elements (about 7 per wavelength), which caps the frequency for a given cabinet | **Behind.** Correct, but O(N²) memory and O(N³) solve. This is the most direct speed and scale gap. |
| **FDTD** | Staggered grid, CFL limit, PML, frequency-dependent boundaries (ADE), conformal or sub-cell walls against staircasing | GPU (CuPy) and numba CPU kernels, exponential window, porous media as lossy cubes, resonance continuation, dispersion warp, a seam with the FEM | **Strong, one weakness:** staircased walls set a horn throat's radiation mass only to ±20 % (measured: 1.21 / 1.19 / 0.94 at 5 / 3.3 / 2.5 mm cubes). A conformal or cut-cell wall treatment would fix it. |
| **LEM / TMM** | SPICE-like networks, coupled to the 3D boundaries (AKABAK) | T/S + L2/R2 coil model, 1D duct networks for wizard boxes above the 3D range, compression driver two-ports, passive networks with ABCD matrices | **Good.** Missing: nonlinear lumped elements and a free-form network editor (AKABAK's strength). |
| **Thermoviscous** | LNS for micro-acoustics; narrow-region or boundary-layer impedance otherwise | Exact narrow-slit equivalent fluid (Stinson), boundary-layer impedance on walls, both in 3D and 2D, validated (Poiseuille, isothermal limits, a slit at its quarter-wave resonance within 3 %) | **Right choice** for loudspeakers. Full LNS is only needed for microspeakers and hearing devices. |
| **Structural** | Shell or solid FEM, orthotropic materials, two-way coupling with the air | Hat-function rings with Butterworth decoupling at the ring frequency (Kaizer), surround resonance, reciprocity-correct force; fitted to measurements at several angles | **Approximate.** Fine for systems; not enough to *design* a cone or dome. |
| **Nonlinear acoustics** | Westervelt in the time domain for horns above ~130 dB | None | **Missing.** Niche, but cheap to add to the FDTD. |
| **Frequency sweeps** | Model order reduction (Krylov / Padé): about 10× fewer solves; used in Ansys | Grouped factorisation + preconditioned GMRES; adaptive extra points at sharp resonances | **Good engineering, but MOR would be a step change** for dense sweeps and for optimisation. |
| **Optimisation** | Adjoint gradient (COMSOL); parametric loops (Ath + ABEC) | Equal-path plug optimiser; crossover synthesis by least squares | **Behind** for horns and boxes. |

---

## 5. Component physics

### 5.1 Subwoofers and large signal (the main use case)

**What the field does.** Klippel's four mechanisms are now standard:
- **Bl(x):** the force factor falls as the coil leaves the gap, giving asymmetric compression and intermodulation.
- **Kms(x):** the suspension hardens progressively; an asymmetric suspension pushes the coil off centre (DC offset).
- **Le(x, i):** the inductance changes with coil position and current, adding reluctance force.
- **Thermal and port compression:** the coil heats up and loses output; the port loses output and adds noise at high
  air speed.

FINEBox simulates thermal and power compression in boxes. SIM-AUR simulates and auralises the four mechanisms from
measured curves.

**SimCaste today.** Linear response, with limit lines: Xmax, port air speed and Mach, thermal power, and the max-SPL
graph.

**Why it matters.** At the levels a QW/TL subwoofer runs, the linear model overstates output by several dB near the
excursion and port limits, and says nothing about distortion or the DC offset.

**The good news.** SimCaste already computes the hard part: the exact *linear* acoustic load on each cone (Za from 3D
FEM, including every line and port resonance). The nonlinear part is the driver, which is lumped. So the
large-signal model can be added without new 3D solves:
1. Fit the acoustic load seen by each cone (and each port mouth) with a rational function (vector fitting) to get a
   small state-space model.
2. Integrate the nonlinear driver equations (Bl(x), Kms(x), Le(x), L2/R2(x), reluctance force, coil temperature)
   coupled to that state-space model in the time domain, with sine, multitone or music input.
3. Report:
   - harmonic and intermodulation distortion;
   - compression vs. level;
   - DC offset;
   - the coil temperature;
   - "maximum SPL at X % THD" as a curve, not a limit line.

The port's nonlinear resistance (Vanderkooy; Button et al.) goes into the duct network the same way.

### 5.2 Paraflex and folded multi-resonator designs
SimCaste does what the report recommends:
- full 3D FEM inside the folds, with the 1D duct model only where it agrees with 3D (an automatic 3D range of
  500 Hz for para-flex);
- three para-flex topologies in the wizard;
- a TU Graz thesis case among the examples.

Two things are missing:
- **Helmholtz band-stop cavities,** with their necks' viscous end corrections. The narrow-slit model already covers
  the neck; what's missing is a wizard element.
- **A cross-check against Hornresp's Paraflex model,** as a published 1D reference, in the test suite.

### 5.3 Compression drivers and phase plugs

**What SimCaste has:**
- Smith slot positions for flat and dome diaphragms;
- narrow-slit losses in the chamber and slots;
- a solved two-port saved as a library driver;
- a source model from T/S data or a plane-wave-tube curve.

**What the literature adds:**
- **Radial-channel plugs** (Dodd & Oclee-Brown, AES 2008): modal design has no simple Smith equivalent for radial
  slots. This needs a sector (periodic) 3D model; it is in PLAN as P1/P3.
- **Diaphragm modes and channel placement together** (Oclee-Brown's PhD, Southampton 2012): if the diaphragm's
  mechanical modes and the cavity's acoustic modes meet a coupling condition, a non-rigid diaphragm stops limiting
  the response. That needs the shell FEM in §8, C2, and is the step that makes the compression driver designer
  state of the art.
- **Annular (ring) diaphragms:** next in PLAN. They are also covered by a recent patent on modally coupled annular
  diaphragms, so a design tool for them is current.
- **Nonlinear propagation in the plug and horn** is a measurable share of compression driver distortion at high
  SPL (AES papers; COMSOL's and Ansys's Westervelt horn examples).

### 5.4 Horns and waveguides
SimCaste covers:
- OS, exponential, tractrix and conical profiles, round and rectangular;
- multi-cell horns with vanes;
- the Keele pattern rule;
- mouth roundovers;
- a 1D Webster check;
- 2D previews in about 3 s;
- 3D FEM and transient runs checked against each other.

The community standard (Ath, with ABEC or Boundary Lab) adds:
- **R-OSSE profiles and free-form mouth terminations;**
- **parametric optimisation** against an error function (users already do this with MATLAB or Octave loops around
  Ath).

That is the clearest missing piece for waveguide designers.

### 5.5 Tweeters
SimCaste models domes through the real-cone route and the flex model.
- **Missing structure:** an orthotropic shell FEM of the dome, and the rear chamber with its damping (ferrofluid
  damping is lumped: an Rms term).
- **Fine as it is:** for system design, a measured or fitted tweeter is enough.
- **Needed for driver design:** the shell FEM in §8, C2.

---

## 6. Meshing and solver practice

| Practice | SimCaste |
|---|---|
| Quadratic elements, 4–6 per wavelength | ✔ about 6 per wavelength, P2, curved |
| Local refinement at edges and throats | ✔ device-focused sizing; ◐ no error-driven refinement yet |
| Symmetry planes (half / quarter) | ✖ planned (PLAN: "mirror symmetry") |
| PML at λ/4, 5–8 layers | ✔ PML available, but the exact DtN boundary makes PML mostly unnecessary (no tuning, fewer unknowns) |
| Boundary-layer resolution | ✔ by model (narrow slit + boundary-layer impedance), not by mesh |
| A mesh per frequency band | ✔ (3D FEM, 2D, BEM) |
| Convergence check | ✔ the 2D solver re-solves each band top on a 1.5× finer mesh; ◐ the 3D FEM relies on presets |

---

## 7. Data exchange

| Format | Industry use | SimCaste |
|---|---|---|
| STEP / STL import | Geometry | ✔ both (exact OCC route, STL repair) |
| IGES | Old CAD | ✖ (OCC can read it; cheap to add) |
| Mesh import (gmsh .msh, VTK, NASTRAN, UNV) with named groups | Bring your own mesh | ✖. meshio (MIT) reads all of these; skfem already uses its mesh model |
| STL export of devices | 3D printing | ✔ horns, covers, plugs |
| FRD / ZMA | Crossover tools | ✔ export from graphs, import as reference curves |
| **Polar FRD sets** (hor/ver, VituixCAD naming) | VituixCAD crossover design | ✖, though all the data is there (polar maps, balloons) |
| **CEA-2034 CSV** (on-axis, listening window, early reflections, sound power, DIs) | Spinorama tools | ◐ graph exists, no standard export |
| **CLF (CF2)** | EASE, ODEON, CATT room simulation (open format) | ✖. The balloon is already computed |
| GLL | EASE (AFMG's format, authored with AFMG tools) | ✖ (CLF is the practical route) |
| **SOFA (AES69, FreeFieldDirectivityTF)** | Research, auralisation | ✖ |
| Klippel LSI parameters (Bl(x), Kms(x), Le(x)) | Large-signal input | ✖ (needed for §5.1) |
| Klippel SCN velocities / geometry | Measured cone motion as a BEM / FEM source | ✖. The source is already "per ring", so a measured radial velocity profile maps on directly |
| SPICE netlists | Crossover co-simulation | ✖ (passive networks are SimCaste's own format) |
| WAV impulse responses | Auralisation, convolution | ◐ (impulse and step graphs, no WAV export) |
| PDF report + build plans | Documentation | ✔ (no competitor has build plans) |

---

## 8. Ways to improve SimCaste

Effort is a rough guess for this codebase: S = days, M = 1–3 weeks, L = a month or more. Every library named is
permissive (MIT, BSD) unless noted, in line with the no-GPL rule.

### A. Speed

| # | What | Why it is worth it | Effort |
|---|---|---|---|
| A1 | **Mirror symmetry** (one or two planes) in the 3D FEM, transient solver and BEM, with even/odd sources | Most cabinets are left/right symmetric: half the unknowns, so 2–4× faster solves and half the memory | M |
| A2 | **Model order reduction** for frequency sweeps (Krylov / Padé around a few expansion points, with the "two consecutive models" error estimate used in Ansys) | Dense sweeps (24/oct, 20 Hz–1 kHz) and parameter sweeps re-use one reduced model: about 10× fewer factorisations (Lenzi et al. report an order of magnitude); also the engine for optimisation (C5) | M–L |
| A3 | **BEM at scale:** adopt bempp-cl (MIT; OpenCL or Numba, FMM interface) or add ACA / H-matrix compression plus GPU assembly of our own kernels | The 3,200-element cap ends the BEM's frequency range on big cabinets. Lifting it gives full-range cabinet diffraction and spinoramas without the transient solver, the use case Boundary Lab is built around | M (bempp) / L (own) |
| A4 | **Error-driven adaptive refinement** (planned) | Fewer unknowns for the same accuracy; finer mesh only where it changes the answer | M |
| A5 | **Conformal (cut-cell) walls in the FDTD** | The ±20 % throat-mass staircase error goes away without smaller cubes (half the cube = 16× the cost) | M |
| A6 | **Run the threaded 2D sweep safely** (an intermittent native abort was seen under load): one solver process per frequency group, or a lock around the factorisation | Reliability, not speed, but needed before the 2D solver drives an optimiser | S |

### B. Simulation accuracy

| # | What | Why | Effort |
|---|---|---|---|
| B1 | **Voice-coil gap and pole-vent leak paths** (planned P0b) | First-order effect in compression drivers (Panzer) and on cone drivers' back load at high frequency | M |
| B2 | **Nonlinear port resistance** (velocity-dependent, measured-coefficient model) in the duct network and as a boundary in 3D | Port compression at 15–20 m/s is a dB-level error in subwoofer output; cheap compared with CFD | S–M |
| B3 | **Westervelt term in the FDTD** (nonlinear propagation) | Horn and compression-driver distortion above ~130 dB in the throat; a small change to the update equations, solved in the time domain as COMSOL does | M |
| B4 | **A Hornresp cross-check** for tapped horns and Paraflex in the test suite | An independent 1D reference for the duct network; builds credibility with the DIY and pro-audio community | S |
| B5 | **Published validations as gates:** the TKK waveguide (already planned), the Panzer compression driver pattern, a COMSOL-published loudspeaker tutorial geometry | More external benchmarks like the RS180P-8 gate | M |

### C. Capabilities

| # | What | Why | Effort |
|---|---|---|---|
| C1 | **Large-signal driver model:** time-domain Bl(x), Kms(x), Le(x), L2/R2(x), reluctance force, Doppler; two-time-constant thermal model; coupled to a state-space fit of the solved acoustic load (§5.1). Outputs: THD and IMD vs. frequency and level, compression, DC offset, coil temperature, max SPL at X % THD; optional auralisation (WAV). Input: polynomial curves typed in or imported from Klippel LSI exports | The biggest gap for the core use case (subwoofers, QW/TL). Klippel and LOUDSOFT own this space; no system-level 3D tool does it end to end | L |
| C2 | **Axisymmetric shell FEM of cones and domes** (thin shell of revolution, isotropic or orthotropic, with surround and spider stiffness), two-way coupled to the existing 2D acoustic solver; measured SCN velocity profiles as an alternative source | Real break-up instead of the ring model; dome modes for tweeters and for the compression driver designer (Oclee-Brown's mode-matching condition); the FINECone use case inside SimCaste | L |
| C3 | **Passive radiators** as a driver kind (mass, compliance, damping, area; no motor), in the wizard (sealed + PR), all solvers and the duct network | A standard subwoofer alignment that every competitor (Hornresp, AKABAK, VituixCAD, WinISD) supports | S–M |
| C4 | **Helmholtz band-stop cavities** as a wizard element for QW/TL and Paraflex (neck and volume tuned to an odd pipe resonance) | Modern Paraflex practice per the report; SimCaste already models the neck losses | S–M |
| C5 | **Optimisation:** objectives such as power response flatness, DI target, listening-window deviation, Fb or line tuning, port speed, box volume; parameters from the wizard, horn (OS, R-OSSE), plug and cover records; Nelder-Mead or CMA-ES on the fast engines (2D, duct network, MOR), best candidates checked in 3D | What Ath users do by hand with MATLAB, and COMSOL does with adjoints; turns SimCaste from a simulator into a design assistant | M–L |
| C6 | **R-OSSE and free-form waveguide profiles**, mouth terminations with rollback | Today's community-standard waveguides | S |
| C7 | **Cabinet panel vibration:** plate-mode estimate per panel (material, thickness, bracing), then one-way coupling: the solved interior pressure drives the panels, and their radiation adds to the output; two-way later | Large flat QW/TL panels ring; competitors outside COMSOL and Actran don't do this, and builders care | M (one-way) |
| C8 | **Motor FEM (magnetostatics, axisymmetric):** Bl(x) and Le(x) from the motor geometry | Feeds C1 when no measurement exists; FINEMotor's job. Lower priority: most users buy drivers | L |
| C9 | **Sector (periodic) 3D models** for radial-slot plugs and Centauri-type plugs (planned P1/P3) | Radial phase plugs (Dodd & Oclee-Brown 2008) are common and not axisymmetric | M |
| C10 | **Active DSP** in the crossover: biquads, PEQ, shelves, all-pass, delay, FIR; export of coefficients | Most current speakers are active; VituixCAD and AKABAK support active filters | M |
| C11 | **Driver tolerance study:** Monte-Carlo over ±10–20 % T/S spread, showing a band, not one curve | Professional practice; datasheets vary that much between samples (as the help says) | S |

### D. Professional workflow and data exchange

| # | What | Why | Effort |
|---|---|---|---|
| D1 | **VituixCAD export:** polar FRD sets (0–180°, hor + ver, their naming) per driver, plus ZMA | Lets users design crossovers in the tool the DIY and small-pro world uses, from SimCaste's 3D data | S |
| D2 | **CEA-2034 CSV** export (all spin curves and DIs in the standard layout) | Compare against measured spinoramas and share in the standard way | S |
| D3 | **CLF (CF2) balloon export** | Simulated speakers go straight into EASE, ODEON or CATT room designs: a pro-audio requirement | M |
| D4 | **SOFA export** (FreeFieldDirectivityTF) and **WAV impulse responses** | Research and auralisation tools | S–M |
| D5 | **Mesh import** via meshio (gmsh, VTK, NASTRAN, UNV) with named groups for cones, ports and walls | Users with their own CAD and meshing pipeline (the AKABAK and openCFS crowd) | M |
| D6 | **Klippel imports:** LSI parameter export (for C1) and SCN geometry and velocity (for C2) | Measured drivers become exact model inputs | M |
| D7 | **Scripting API and batch runs:** document the Python API (the CLI already exists), parameter sweeps from a script | Engineers automate; COMSOL (LiveLink, Java API) and AKABAK (scripts) both allow it | S–M |
| D8 | **IGES import** | Older CAD | S |

### E. What not to copy

- **Full linearized Navier-Stokes (LNS) everywhere:** the narrow-slit and boundary-layer models give the same answer
  in loudspeaker gaps at a tiny fraction of the cost. Keep LNS for validation if ever.
- **LES/CFD for ports:** a measured nonlinear resistance (B2) captures what users need; CFD is research.
- **Rebuilding COMSOL's generality** (arbitrary physics coupling): SimCaste's edge is the integrated, guided
  workflow.
- **dG-FEM time domain:** the GPU FDTD already covers broadband transients; spend effort on conformal walls (A5)
  instead.

### Suggested order

1. **Quick wins (each a few days):** D1, D2, C3, B4, C6, C11, A6.
2. **Next (weeks):** A1 symmetry, B2 port nonlinearity, then C1 large-signal (the flagship gap for subwoofers).
3. **Then:** A3 BEM at scale, A2 MOR + C5 optimisation (they share the fast-sweep engine), D3 CLF.
4. **Longer term:** C2 shell FEM (completes the compression driver and tweeter story), C7 panels, B3 Westervelt, C8
   motor FEM.

---

## Sources

- AKABAK 3: [diyAudio thread](https://www.diyaudio.com/community/threads/akabak-3.353871/post-6395819); [audioXpress: Designing a Three-Way Column Loudspeaker Using Akabak](https://audioxpress.com/article/speakers-designing-a-three-way-column-loudspeaker-using-akabak); [Panzer, AkAbak network simulator (IOA)](https://www.ioa.org.uk/system/files/proceedings/jw_panzer_akabak_r_-_an_electroacoustic_network_simulator.pdf)
- Boundary Lab / BEAT: [diyAudio Boundary Lab thread](https://www.diyaudio.com/community/threads/boundary-lab.440847/); [post on BEAT vs Bempp timing](https://www.diyaudio.com/community/threads/boundary-lab.440847/post-8382672)
- PafLS: [Geoff Hill, "PafLS" (Taylor & Francis)](https://www.taylorfrancis.com/chapters/mono/10.4324/9781351116428-30/pafls-geoff-hill)
- Strata FDTD: [repository mirror](https://github.qingwei-s.workers.dev/rjwalters/strata-fdtd)
- LOUDSOFT: [FINECone simulation and applications](https://resources.prismsound.com/tm/FINECone_Simulation_and_applications.pdf); [LOUDSOFT brochure](https://resources.prismsound.com/tm/LOUDSOFT_brochure.pdf); [FINEBox](https://www.prismsound.com/test_measure/products_subs/loudsoft/products_finebox.php); [FINEMotor](https://www.prismsound.com/test_measure/products_subs/loudsoft/products_finemotor.php)
- Klippel: [SIM-AUR manual](https://klippel.de/manuals/simulation-auralisation/simaur/simaur.html); [SIM manual](https://klippel.de/manuals/simulation-auralisation/sim2/sim2.html); [SCN modules](https://klippel.de/products/rd-system/modules/scn-modules.html); [transducer nonlinearities](https://www.klippel.de/know-how/measurements/transducer-parameters/transducer-nonlinearities-curve-shape.html)
- COMSOL: [Acoustics Module](https://www.comsol.com/acoustics-module); [Acoustics Module 6.0 updates (shape optimisation)](https://WWW.COMSOL.COM/release/6.0/acoustics-module); [vented loudspeaker enclosure (FEM–BEM)](https://doc.comsol.com/6.4/doc/com.comsol.help.models.aco.vented_loudspeaker_enclosure/vented_loudspeaker_enclosure.html); [nonlinear propagation in a horn (Westervelt)](https://www.comsol.com/blogs/simulating-nonlinear-sound-propagation-in-an-acoustic-horn)
- Ansys: [harmonic Westervelt horn example](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/ans_acous/acous_ex_harmonic_horn.html); [poroelastic acoustics](https://ansyshelp.ansys.com/public/views/secured/corp/v252/en/ans_thry/thyacous_poroelastic.html)
- Actran: [Wikipedia](https://en.wikipedia.org/wiki/Actran); [Actran VibroAcoustics](https://hexagon.com/products/actran-vibroacoustics)
- openCFS: [openCFS – Part Acoustics (arXiv 2207.04443)](https://arxiv.org/abs/2207.04443)
- bempp-cl: [JOSS paper](https://joss.theoj.org/papers/10.21105/joss.02879.pdf); [GPU H-matrix BEM (arXiv 1711.01897)](https://arxiv.org/pdf/1711.01897)
- Hornresp: [diyAudio Hornresp thread](https://www.diyaudio.com/community/threads/hornresp.119854/post-4990521)
- Ath: [Ath 4.8.2 user guide](https://at-horns.eu/release/Ath-4.8.2-UserGuide.pdf); [diyAudio Ath4 thread](https://diyaudio.com/community/threads/acoustic-horn-design-the-easy-way-ath4.338806/page-682)
- VituixCAD: [diyAudio VituixCAD thread (spinorama export)](https://www.diyaudio.com/community/threads/vituixcad.307910/post-5983487)
- Paraflex: [Hovorka, Modelling a Paraflex Loudspeaker System (TU Graz BA thesis)](https://download.spsc.tugraz.at/thesis/BA_Hovorka.pdf)
- Compression drivers: [Dodd & Oclee-Brown, annular-channel phase plugs (IOA)](https://www.ioa.org.uk/system/files/proceedings/m_dodd_j_oclee-brown_a_new_methodology_for_the_acoustic_design_of_compression_driver_phase-plugs_with_conce.pdf); [radial-channel phase plugs (IOA)](https://www.ioa.org.uk/system/files/proceedings/m_dodd_jack_oclee-brown_a_new_methodology_for_the_acoustic_design_of_compression_driver_phase_plugs_with_radial_c.pdf); [Oclee-Brown PhD thesis](https://eprints.soton.ac.uk/348798/1/Jack_20Oclee-Brown_20PhD_20Thesis.pdf); [US12156006B2 modally coupled annular diaphragm](https://patents.google.com/patent/US12156006)
- Ports: [Button et al., AES 2018](https://www.aes.org/e-lib/browse.cfm?elib=19788); [nonlinear port parameters patent](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/11310586)
- Model order reduction: [Krylov MOR error estimation (arXiv 2412.10559)](https://arxiv.org/html/2412.10559v1)
- Directivity formats: [AFMG GLL format](https://www.afmg.eu/en/gll-loudspeaker-file-format); [ODEON GLL application note](https://odeon.dk/pdf/ApplicationNote_GLL.pdf); [CEA-2034 preview](https://webstore.ansi.org/preview-pages/CEA/preview_ANSI+CEA+2034+Final+2013.pdf)
- Scanned velocities into BEM: [Acoustics 2024 (DOAJ)](https://doaj.org/article/2f86a192115d43f4b5da0aaa3e5fb4ae)
