# SimCaste against the state of the art in loudspeaker simulation

*As of 2026-12-17, SimCaste 0.5.0 + commits to e81d2ba. Competitor facts checked against vendor pages, release
notes, papers and developer posts on the web (links under Sources); where a fact could not be checked this round,
the text says so.*

---

## 1. Summary

**Where SimCaste leads.** No other tool found puts this much under one roof, from a guided wizard to a cut list:
- **Solvers:**
  - a full 3D interior + exterior FEM (quadratic elements, an exact outer boundary, curved geometry);
  - a GPU transient (FDTD) solver, on NVIDIA (CUDA) and Apple (Metal) GPUs, with compiled CPU kernels as a fallback;
  - an exterior BEM;
  - a 2D axisymmetric FEM for round parts;
  - a 1D duct network and an eigenmode solver.
- **Large signal from a 3D model:** Bl(x), Kms(x), Le(x), L2/R2(x), reluctance force and coil / magnet heating,
  stepped in time against the exact *3D* acoustic load of each cone (a passive rational fit of the solved run), plus
  port compression. Outputs: THD and H2-H5, IMD, multitone, compression vs. level, max SPL at a THD limit, DC
  offset, pink-noise heating, and **auralization** with A/B listening (clean, everything, each effect alone).
  Klippel SIM-AUR does the nonlinear driver and auralization from measured data, but on common lumped enclosures;
  no tool found couples it to a 3D FEM of a folded line.
- **Workflow and outputs:**
  - a guided design wizard with an element list: any number of drivers, passive radiators and ports, each driver
    with its own horn / cover / phase plug, mids in their own chamber, a per-way crossover, drag in 3D;
  - sealed, ported, TL, 4th-order bandpass and three para-flex topologies, band-stop cavities on lines, and (for the
    para-flex) locks on width, height, depth and both tunings;
  - 44 graph types, including CTA-2034-A spinorama, CSD, balloons and an animated 3D field;
  - passive crossovers and active DSP blocks with biquad export;
  - Monte Carlo tolerance studies;
  - build plans with a cut list;
  - exports for the professional toolchain: VituixCAD FRD/ZMA sets, CTA-2034-A CSV, WAV impulses, SOFA, CLF2 text;
  - a test suite that checks every engine against exact solutions, analytic models and Hornresp.
- **Devices:** cone shapes with a break-up model fitted to measurements, phase plugs, waveguides (OS, R-OSSE,
  free-form, multi-cell), horn-shaped shells, slotted covers, and a compression driver designer with Smith slot
  placement. Horns, plugs and covers export as **STL and STEP**, ready for a 3D printer or CAD. Only COMSOL, which
  costs far more and needs an expert, covers most of the same physics.

**Where SimCaste is behind.** The biggest gaps today:
1. **Speed and scale.** No mirror symmetry, no model order reduction for sweeps, and a dense BEM capped at 3,200
   elements. Boundary Lab / BEAT (GPU BEM), Simcenter (BEMAO) and COMSOL (GPU direct solver, multi-GPU time
   explicit) scale further.
2. **The diaphragm as a structure:** shell or solid FEM of cones and domes, as in LOUDSOFT FINECone and COMSOL.
   SimCaste's ring model can be calibrated to measurements, but it can't predict rocking modes, dome break-up or
   material lay-ups.
3. **Optimization:** COMSOL has gradient-based shape optimization; VituixCAD optimizes crossovers against
   CTA-2034-A targets; Ath users loop around a BEM. SimCaste has only an equal-path plug optimizer and crossover
   suggestions.
4. **Measured-data imports:** no direct Klippel LSI file import (curves come in as CSV or polynomial coefficients),
   no Klippel SCN cone-velocity import, no SPICE netlists.
5. **Motor and cabinet structure:** no motor FEM (Bl(x) must be imported or estimated) and no panel vibration.

**Top improvements now**, ordered by value per unit of effort (details in §8):
1. **Mirror symmetry** in the 3D FEM, the transient solver and the BEM: 2-4× faster on symmetric cabinets.
2. **Fast frequency sweeps** by model order reduction (Krylov / Padé): about 10× fewer solves; the engine for
   optimization.
3. **A faster, bigger BEM** (bempp-cl, MIT, or ACA / H-matrix compression with GPU assembly), and a coupled FEM-BEM
   on the cabinet surface.
4. **Parametric optimization** of waveguides, plugs, boxes and lines on the fast engines, checked in 3D.
5. **Locks for every wizard box type** (the para-flex is the pilot).
6. **Klippel imports:** LSI parameter files for the large-signal model, SCN velocities as a cone source.
7. **Axisymmetric shell FEM for cones and domes**, coupled to the 2D solver.
8. **Cabinet panel vibration**, one-way coupled at first.
9. **Nonlinear propagation** (Westervelt term) in the FDTD for horns and compression drivers.
10. **SPICE netlist** import and export for the crossover.

---

## 2. Claims checked

The first version of this comparison checked a "State of the art in loudspeaker simulation" report (December 2026).
Its findings still stand, updated where the tools have moved on:

| Claim | What I found |
|---|---|
| AKABAK 3 / ABEC: coupled BEM + LEM, multi-driver networks with crossovers | **Confirmed.** AKABAK 3 is the successor of ABEC 3 (not of the old AkAbak network simulator): LEM for the electrical and mechanical parts, BEM for the acoustics. A recent update added a DefDriver component and better mutual radiation impedance for multi-source systems (audioXpress). Users report long runs on big projects, much manual work with external meshes, and no rocking or break-up modes. No official current feature list could be fetched (the vendor site refused the connection). |
| LOUDSOFT: "2D/3D axisymmetric FEM + LEM", Bl(x), Kms(x), composite cone break-up | **Mostly confirmed:** FINECone is FEM of cones and domes (variable thickness, sandwich cones, glue joints); FINEMotor predicts Bl(x) and Xmax; FINEBox simulates coil heating and power compression. The newest version news found is from 2020 (FINECone 2020, FINE R+D 2020); no 2025-2026 release was found. |
| Klippel SIM / SIM-AUR: large-signal simulation and auralization | **Confirmed.** SIM-AUR takes the LSI's linear, nonlinear and thermal parameters, simulates drivers "mounted in common enclosure systems" with any signal, models long-term heating, and runs without a Klippel analyzer. The older AUR module is discontinued. |
| "PafLS (Vorsprung)" | **Not supported.** The only source describes PafLS as T/S templates on the PAFEC FE engine; treat it as historical. |
| COMSOL: thermoviscous acoustics, FEM-BEM, shape optimization | **Confirmed**, and 6.4 adds multi-GPU support for time-explicit pressure acoustics, a GPU sparse direct solver, JCA / JCAL poroacoustics in the time domain, and a transient loudspeaker driver model with magnetics and moving mesh. |
| Boundary Lab + BEAT: GPU BEM, "infers coupled interior FEM", Ath integration | **Now largely confirmed** by the project's README: exterior BEM, interior FEM and coupled FEM-BEM-LEM models "inferred from a configured physical system", CUDA and ROCm back-ends plus CPU, Ath4 bundled with permission, spinorama, balloons, channel level / polarity / delay / HPF / LPF. Licence **GPL-3.0** (so its code can't be used in SimCaste). An earlier user report said interior chambers broke the solver; whether the new interior FEM fixes that was not tested here. The developer's own benchmark was about 2× Bempp on a CPU, not 50-100×. |
| Strata FDTD, openCFS, bempp-cl | **Exist as described** (MIT licences; bempp-cl has OpenCL / Numba back-ends and an FMM interface). Not re-checked this round. |
| Hornresp as the 1D benchmark for tapped horns, TL and Paraflex | **Confirmed** and still maintained (2025 builds added a U-frame open baffle to the input wizard). Most Hornresp results are sound power, not SPL at a point. |
| "TU Graz research shows 1D TMM struggles with Paraflex" | **Not supported.** Hovorka's thesis *builds* a transmission-line model. SimCaste's own finding (para-flex lines are short and wide, so 3D is needed up to about 500 Hz) is the better basis. |
| Port compression needs Navier-Stokes / LES | **Overstated.** Industry practice is a velocity-dependent port resistance (Vanderkooy; Button et al., AES 2018); SimCaste now uses that route. |
| Meshing rules (4-6 quadratic elements per wavelength, CFL limit) | **Correct**, and SimCaste follows them. |
| Inflation layers in phase plugs | **Only for full thermoviscous (LNS) models.** SimCaste uses an exact narrow-slit fluid and a boundary-layer impedance, the route vendors recommend for engineering work. |
| SOFA and CLF for loudspeaker directivity | **Usable:** SOFA's *FreeFieldDirectivityTF* is meant for sources; CLF is open; GLL is AFMG's own and authored with AFMG tools. Binary CLF (CF1 / CF2) must be made with the CLF group's tools, so SimCaste writes CLF2 v2 **text** (decision D8). |

---

## 3. The landscape at a glance

✔ = has it, ◐ = partly or approximately, ✖ = no, ? = not verified. Each tool is judged on its documented features.

| Capability | COMSOL | AKABAK 3 / ABEC | LOUDSOFT suite | Klippel SIM | Hornresp | Boundary Lab | VituixCAD | **SimCaste** |
|---|---|---|---|---|---|---|---|---|
| Lumped / T/S system model | ✔ | ✔ (SPICE-like LEM) | ✔ | ✔ | ✔ | ✔ (LEM) | ◐ (enclosure tool; mainly measured data) | ✔ |
| 1D lines / horns (TMM) | ◐ | ✔ | ◐ | ✖ | ✔ | ✖ | ✖ | ✔ (duct network, Hornresp-checked) |
| 3D interior FEM | ✔ | ✖ (BEM interior) | ◐ | ✖ | ✖ | ◐ (new; not tested here) | ✖ | ✔ |
| Exterior BEM | ✔ | ✔ | ✖ | ✖ | ✖ | ✔ (GPU) | ✖ (diffraction tool) | ◐ (dense, 3,200 elements) |
| Exact or absorbing exterior FEM | ✔ (PML) | n/a | ◐ | ✖ | ✖ | ? | ✖ | ✔ (exact DtN, PML, absorbing) |
| Time domain / transient | ✔ (time explicit, multi-GPU) | ✖ | ✖ | ✔ (lumped, nonlinear) | ✖ | ✖ | ✖ | ✔ (GPU FDTD) |
| Axisymmetric 2D FEM | ✔ | ✔ | ◐ | ✖ | ✖ | ✖ | ✖ | ✔ |
| Narrow-gap viscothermal losses | ✔ (also full LNS) | ◐ | ◐ | ✖ | ◐ (line losses) | ✖ | ✖ | ✔ (narrow slit + boundary layer) |
| Porous damping | ✔ (JCA, JCAL, Biot) | ◐ | ◐ | ✖ | ◐ | ✖ | ✖ | ✔ (JCA, Miki; FEM and FDTD) |
| Cone / dome structural FEM | ✔ | ✖ | ✔ (FINECone) | ✖ | ✖ | ✖ | ✖ | ◐ (ring model, fitted to measurements) |
| Motor magnetics Bl(x), Le(x) | ✔ (AC/DC) | ✖ | ✔ (FINEMotor) | measured (LSI) | ✖ | ✖ | ✖ | ◐ (imported or estimated curves; no motor FEM) |
| Large-signal distortion | ✔ (with effort) | ✖ | ◐ (FINEBox) | ✔ | ✖ | ✖ | ✖ | ✔ (against the 3D load) |
| Auralization of distortion | ✖ | ✖ | ✖ | ✔ (SIM-AUR) | ✖ | ✖ | ✖ | ✔ (in-app A/B player, WAV) |
| Thermal / power compression | ◐ | ✖ | ✔ | ✔ | ✖ | ✖ | ✖ | ✔ (coil + magnet, pink noise) |
| Port compression / noise | ◐ (CFD) | ✖ | ◐ | ? | ✖ | ✖ | ✖ | ◐ (lumped jet loss; wizard ports only) |
| Passive radiators | ✔ | ✔ | ✔ | ◐ | ✔ | ? | ✔ | ✔ (3D, 1D, instant) |
| Crossover design | ◐ | ✔ (active + passive) | ✔ | ✖ | ◐ | ◐ (level, delay, HPF/LPF) | ✔ (passive, IIR, FIR; best in class) | ✔ (passive + active DSP, biquad export) |
| Optimization | ✔ (gradient-based shape) | ✖ | ✖ | ✖ | ✖ | ◐ (with Ath) | ✔ (crossover, CTA-2034-A targets) | ◐ (plug path equalizer, crossover suggest) |
| Tolerance / Monte Carlo | ◐ (UQ Module, extra cost) | ? | ? | ✖ | ✖ | ✖ | ? | ✔ |
| Phase plugs, waveguides, compression drivers | ✔ (by hand) | ✔ (with Ath) | ✖ | ✖ | ◐ (horns only) | ✔ (waveguides via Ath) | ✖ | ✔ (dedicated designers) |
| Printable / CAD export of devices | ◐ (CAD export) | ✖ | ✖ | ✖ | ✖ | ◐ (Ath writes meshes) | ✖ | ✔ (STL + STEP: horns, plugs, covers) |
| GPU acceleration | ✔ (GPU direct solver, multi-GPU) | ✖ | ✖ | ✖ | ✖ | ✔ (CUDA, ROCm) | ✖ | ✔ (cuDSS factorization; FDTD on CUDA and Metal) |
| Spinorama / power / DI | ✔ (by hand) | ✔ | ✖ | ✖ | ✖ | ✔ | ✔ | ✔ (+ CTA-2034-A CSV) |
| Build plans / cut lists | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✔ (wizard designs) |
| Guided workflow for non-experts | ✖ | ✖ | ◐ | ✖ | ◐ (input wizard) | ◐ | ◐ | ✔ |
| Price | very high | moderate | high | very high | free | free (GPL-3.0) | free | — |

**Other tools.**

| Tool | What it is today | Relevance to SimCaste |
|---|---|---|
| **LEAP 5 (LinearX)** | Was the leading lumped + crossover design tool. Forum posts say the company closed after the owner's death and the phone line is cut; copies need a USB dongle. Not confirmed by an official source. | Effectively legacy. Its users now look at VituixCAD, AKABAK or SimCaste. |
| **WinISD** | Free lumped box designer (sealed, ported, bandpass, passive radiators). Forum users say the 0.7 line has not been updated in about 10 years. | SimCaste's Instant engine and wizard cover its job, plus 3D. |
| **BassBox Pro / X-Over Pro (Harris Tech)** | Commercial lumped box and crossover designers. Current version and features could not be verified this round. | Same niche as WinISD; SimCaste covers it. |
| **ABEC 3 / VACS** | Superseded by AKABAK 3 (same developer); VACS was its viewer. | See AKABAK. |
| **Ansys Mechanical (acoustics)** | General FEM with harmonic acoustics, poroelastic media and a Westervelt horn example. | Like COMSOL: deep physics, expert tool, high price. |
| **Simcenter 3D Acoustics (Siemens)** | FEM and BEM acoustics; BEMAO adapts the model to each frequency; 2506 release sped up panel transmission loss by 40 %. Speakers are named as a target market; no loudspeaker-specific workflow was found. | Industrial NVH tool; ahead on scale, far from a loudspeaker workflow. |
| **Actran (Hexagon)** | Vibro-acoustic FEM with infinite elements; panel radiation. | The reference for coupled cabinet-panel work (C7). |
| **bempp-cl, openCFS, Strata FDTD** | Open-source solvers (MIT): BEM with FMM, coupled-field FEM, PyTorch FDTD. | Libraries, not products; bempp-cl is the candidate for A3. |

**What this means for positioning.** No single tool covers SimCaste's span: design wizard → 3D physics → devices →
large signal and listening → crossover and DSP → exports → build plans. The professional tools are deeper in single
areas: Klippel (measured nonlinearity), LOUDSOFT (transducer internals), COMSOL and Simcenter (anything, at a cost
in expertise and money) and AKABAK (BEM + LEM networks). The free tools (Hornresp, VituixCAD, Boundary Lab, WinISD)
are each a stage of a pipeline the user stitches together by hand; Boundary Lab is moving toward SimCaste's ground
(interior FEM, LEM, GPU) but has no wizard, large signal, devices or build plans. SimCaste's best strategy is to stay
the integrated one, then win on speed and optimization, not to rebuild COMSOL.

---

## 4. Numerical methods: what we do vs. best practice

| Method | Best practice (report + literature) | SimCaste today | Verdict |
|---|---|---|---|
| **FEM interior** | Quadratic elements at 4-6 per wavelength; local refinement at edges, throats, flares; PML or infinite elements outside | Quadratic tets at about 6 per wavelength, curved (isoparametric) geometry, a mesh per frequency band, device-focused sizing; exact spherical DtN boundary (25-45 % fewer unknowns than an absorbing sphere), PML optional; SuperLU or GPU cuDSS, one factorization per 1.5 octaves then GMRES; volume meshes from other meshers accepted | **At or above practice.** Missing: error-driven adaptive refinement and symmetry. |
| **BEM exterior** | Galerkin or collocation with higher-order elements, Burton-Miller; FMM or H-matrices; GPU; symmetry planes | Collocation, constant triangles, Burton-Miller, dense; capped at 3,200 elements (about 7 per wavelength) | **Behind.** Correct, but O(N²) memory and O(N³) solve. The most direct speed and scale gap. |
| **FDTD** | Staggered grid, CFL limit, PML, frequency-dependent boundaries, conformal or sub-cell walls | CuPy (NVIDIA), Metal (Apple) and numba CPU kernels, exponential window, porous media as lossy cubes, resonance continuation, dispersion warp, a smart seam with the FEM | **Strong, one weakness:** staircased walls set a horn throat's radiation mass only to ±20 %. A conformal or cut-cell wall would fix it. |
| **LEM / TMM** | SPICE-like networks, coupled to the 3D boundaries (AKABAK) | T/S + L2/R2 coil model, 1D duct networks above the 3D range (checked against Hornresp), compression driver two-ports, passive networks with ABCD matrices, active DSP blocks | **Good.** Missing: a free-form network editor and SPICE netlists. |
| **Large signal** | Lumped nonlinear driver (Klippel) on a lumped box; or full time-domain multiphysics (COMSOL) | Passive pole-residue fit of the solved 3D load (< 0.05 dB), nonlinear driver + thermal + port plugs stepped in time (numba), gated against Duffing, thermal and energy checks | **Ahead of practice for systems:** the nonlinear driver sees the real 3D line and port resonances. Missing: Doppler, motor FEM. |
| **Thermoviscous** | LNS for micro-acoustics; narrow-region or boundary-layer impedance otherwise | Exact narrow-slit equivalent fluid, boundary-layer impedance on walls, in 3D and 2D, validated | **Right choice** for loudspeakers. |
| **Structural** | Shell or solid FEM, orthotropic materials, two-way coupling with the air | Hat-function rings with Butterworth decoupling (Kaizer), surround resonance; fitted to measurements at several angles | **Approximate.** Fine for systems; not enough to *design* a cone or dome. |
| **Nonlinear acoustics** | Westervelt in the time domain for horns above ~130 dB | None | **Missing.** Niche, but cheap to add to the FDTD. |
| **Frequency sweeps** | Model order reduction (Krylov / Padé): about 10× fewer solves | Grouped factorization + preconditioned GMRES; adaptive extra points at sharp resonances | **Good engineering, but MOR would be a step change** for dense sweeps and optimization. |
| **Optimization** | Adjoint gradient (COMSOL); parametric loops (Ath + BEM); crossover optimizers (VituixCAD) | Equal-path plug optimizer; crossover synthesis by least squares; para-flex lock solver (finds sizes for set tunings) | **Behind** for horns, boxes and crossovers. |

---

## 5. Component physics

### 5.1 Subwoofers and large signal (the main use case)

**What the field does.** Klippel's four mechanisms are standard: Bl(x), Kms(x), Le(x, i) with the reluctance force,
and thermal and port compression. FINEBox simulates thermal and power compression in boxes; SIM-AUR simulates and
auralizes the mechanisms from measured curves on common enclosures.

**SimCaste today (since 2026-12-14).** The same mechanisms (no Doppler), driven against the run's solved 3D load,
so every line and port resonance is in the nonlinear result; port compression through massless "port plugs" with
jet-loss presets; stepped sine, compression vs. level, max SPL at a THD limit, two-tone IMD, multitone, pink-noise
heating and WAV auralization played in the app with A/B switching. Curves come from CSV or polynomials, or are
generic shapes labelled ESTIMATED. No new 3D solve is needed.

**Still partial:**
- port compression only on wizard ported / bandpass designs (imported CAD keeps the linear port);
- no direct Klippel LSI file import;
- no Doppler term;
- drivers without Xmax data (e.g. the para-flex thesis driver) give no large-signal result.

### 5.2 Paraflex and folded multi-resonator designs
SimCaste does what the literature recommends:
- full 3D FEM inside the folds, with the 1D duct model only where it agrees with 3D (an automatic 3D range of
  500 Hz for para-flex);
- three para-flex topologies in the wizard, with locks on width, height, depth and both tunings (2026-12-17): the
  user can hold the box size and explore the tunings the box can reach, or the reverse;
- band-stop cavities (3rd, 5th or both) as a wizard element, in 3D, 1D and the build plans; the 3D notch lands
  within 0.5 % of the 1D prediction, but the 1D model overstates the notch depth (no neck losses);
- a Hornresp cross-check of sealed, ported, TL and Paraflex cases in the test suite;
- a TU Graz thesis case among the examples.

**Missing:** tapped-horn and front-loaded-horn wizard types (Hornresp has both; SimCaste models them only from
imported CAD), and locks for the other box types (planned).

### 5.3 Compression drivers and phase plugs

**What SimCaste has:** Smith slot positions for flat and dome diaphragms; narrow-slit losses; a solved two-port
saved as a library driver; phase plug and slotted cover designers with STL / STEP export.

**What the literature adds:**
- **Radial-channel plugs** (Dodd & Oclee-Brown, AES 2008): need a sector (periodic) 3D model; still open (P1/P3).
- **Diaphragm modes and channel placement together** (Oclee-Brown, Southampton 2012): needs the shell FEM (C2).
- **Annular (ring) diaphragms:** next in PLAN; also covered by a recent patent on modally coupled annular diaphragms.
- **Nonlinear propagation in the plug and horn:** a measurable share of distortion at high SPL (B3).

### 5.4 Horns and waveguides
SimCaste covers OS, R-OSSE, exponential, tractrix, conical and free-form (CSV) profiles, round and rectangular;
multi-cell horns with vanes; slotted horns (horn + phase plug); horn-shaped shells at a set wall thickness or solid
blocks; mouth roundovers; a 1D Webster check; 2D previews in about 3 s; 3D FEM and transient runs; and STL / STEP
export.

The community standard (Ath, with ABEC, AKABAK or Boundary Lab) still adds **parametric optimization** against an
error function. That is now the main missing piece for waveguide designers.

### 5.5 Tweeters
SimCaste models domes through the real-cone route and the break-up model. Missing: an orthotropic shell FEM of the
dome and a detailed rear chamber (ferrofluid damping is lumped). Fine for system design; driver design needs C2.

---

## 6. Meshing and solver practice

| Practice | SimCaste |
|---|---|
| Quadratic elements, 4-6 per wavelength | ✔ about 6 per wavelength, P2, curved |
| Local refinement at edges and throats | ✔ device-focused sizing; ◐ no error-driven refinement yet |
| Symmetry planes (half / quarter) | ✖ in the solvers (a symmetry plane in an imported volume mesh is mirrored on import) |
| PML at λ/4, 5-8 layers | ✔ PML available, but the exact DtN boundary makes it mostly unnecessary |
| Boundary-layer resolution | ✔ by model (narrow slit + boundary-layer impedance), not by mesh |
| A mesh per frequency band | ✔ (3D FEM, 2D, BEM) |
| Convergence check | ✔ the 2D solver re-solves each band top on a 1.5× finer mesh; ◐ the 3D FEM relies on presets |

---

## 7. Data exchange

| Format | Industry use | SimCaste |
|---|---|---|
| STEP / IGES / STL import | Geometry | ✔ all three (exact OCC route, IGES surfaces sewn into solids, STL repair) |
| Mesh import (gmsh .msh, VTK, NASTRAN, UNV) with named groups | Bring your own mesh | ✔ (meshio + own UNV reader; group-to-role mapping; 3D FEM only) |
| STL / STEP export of devices | 3D printing, CAD | ✔ horns, phase plugs, slotted covers (mm) |
| FRD / ZMA | Crossover tools | ✔ export from graphs, import as reference curves |
| Polar FRD sets (hor / ver, VituixCAD naming) | VituixCAD | ✔ |
| CTA-2034-A CSV | Spinorama tools | ✔ |
| CLF | EASE, ODEON, CATT | ◐ CLF2 v2 **text** (marked as simulated); binary CF2 is not written (D8) |
| GLL | EASE (AFMG's format) | ✖ (CLF is the practical route) |
| SOFA (AES69, FreeFieldDirectivityTF) | Research, auralization | ✔ (whole speaker, optionally each driver) |
| Klippel LSI parameters | Large-signal input | ◐ curves as CSV or polynomial coefficients typed in; no direct file import |
| Klippel SCN velocities / geometry | Measured cone motion as a source | ✖ |
| SPICE netlists | Crossover co-simulation | ✖ |
| WAV | Auralization, convolution | ✔ impulse responses; large-signal listening clips |
| DSP coefficients | Active speakers | ✔ biquads (generic / miniDSP, 48 / 96 kHz) |
| PDF report + build plans | Documentation | ✔ (no competitor found has build plans) |

---

## 8. Ways to improve SimCaste

Effort is a rough guess for this codebase: S = days, M = 1-3 weeks, L = a month or more. Every library named is
permissive (MIT, BSD) unless noted, in line with the no-GPL rule.

**Done since the first comparison (2026-12-13 to 2026-12-17):** passive radiators (C3), Helmholtz band-stop
cavities (C4), R-OSSE and free-form profiles (C6), active DSP (C10), tolerance study (C11), large-signal driver model
with auralization (C1), nonlinear port resistance (B2, lumped), Hornresp cross-check (B4), VituixCAD and CTA-2034
exports (D1, D2), CLF2 text (D3), SOFA and WAV (D4), mesh import (D5), Klippel-style curve import (D6a), IGES (D8),
safe threaded sweeps (A6); also horn shells and STL / STEP export, the element-list wizard, para-flex locks.

### Ranked open items

| Rank | # | What | Why it is worth it | Effort |
|---|---|---|---|---|
| 1 | A1 | **Mirror symmetry** (one or two planes) in the 3D FEM, transient solver and BEM, with even / odd sources | Most cabinets are left/right symmetric: half the unknowns, 2-4× faster, half the memory | M |
| 2 | A2 | **Model order reduction** for sweeps (Krylov / Padé, two-model error estimate) | About 10× fewer factorizations in dense and parameter sweeps; the engine for C5 | M-L |
| 3 | A3 | **BEM at scale** (bempp-cl, MIT, or ACA / H-matrix + GPU assembly) and a **coupled FEM-BEM on the cabinet surface** | Lifts the 3,200-element cap: full-range diffraction and spinoramas without the transient solver, the ground Boundary Lab and Simcenter hold | M (bempp) / L (own) |
| 4 | C5 | **Optimization:** power-response flatness, DI target, listening-window deviation, tuning, port speed, volume; Nelder-Mead or CMA-ES on the fast engines, best candidates checked in 3D; a crossover optimizer against CTA-2034-A targets | What Ath users do by hand and VituixCAD does for crossovers; turns SimCaste into a design assistant | M-L |
| 5 | W1 | **Locks for every wizard box type** (new, planned 2026-12-17): a shared solver interface; closed form for sealed / ported, a quick search for TL / bandpass; reachable ranges on the side sliders | The para-flex pilot works; consistency across types | M |
| 6 | D6b | **Klippel imports:** LSI parameter files for the large-signal model; SCN geometry and velocity as a per-ring cone source | Measured drivers become exact model inputs without retyping | M |
| 7 | B6 | **Large-signal coverage** (new): port plugs for imported CAD ports, cavity neck losses in the 1D model (it overstates the notch depth), a Doppler term | Closes the partial marks in §3 and §5.1 | S-M |
| 8 | C2 | **Axisymmetric shell FEM of cones and domes**, two-way coupled to the 2D solver | Real break-up; dome modes for tweeters and the compression driver designer; the FINECone use case | L |
| 9 | C7 | **Cabinet panel vibration**, one-way first | Large flat QW/TL panels ring; only COMSOL, Actran and the NVH tools do this | M |
| 10 | B3 | **Westervelt term in the FDTD** | Horn and compression-driver distortion above ~130 dB | M |
| 11 | D9 | **SPICE netlists** (import / export of the passive crossover) | Co-simulation with circuit tools | S-M |
| 12 | A5 | **Conformal (cut-cell) walls in the FDTD** | Removes the ±20 % throat-mass staircase error without smaller cubes | M |
| 13 | A4 | **Error-driven adaptive refinement** in 3D | Fewer unknowns for the same accuracy | M |
| 14 | C9 | **Sector (periodic) 3D models** for radial-slot and Centauri-type plugs (P1/P3) | Radial plugs are common and not axisymmetric | M |
| 15 | W2 | **Tapped-horn and front-loaded-horn wizard types** (new) | Hornresp's home ground; today only via imported CAD | M |
| 16 | B1 | **Voice-coil gap and pole-vent leak paths** (P0b) | First-order in compression drivers | M |
| 17 | B5 | **Published validations as gates** (TKK waveguide, Panzer compression driver) | External benchmarks build credibility | M |
| 18 | D7 | **Documented scripting API** and batch parameter runs | Engineers automate (COMSOL and AKABAK allow it) | S-M |
| 19 | C8 | **Motor FEM** (axisymmetric magnetostatics): Bl(x), Le(x) from the motor | Feeds C1 without measurements; lower priority | L |

### What not to copy

- **Full linearized Navier-Stokes everywhere:** the narrow-slit and boundary-layer models give the same answer in
  loudspeaker gaps at a tiny fraction of the cost.
- **LES/CFD for ports:** the lumped nonlinear resistance captures what users need.
- **Rebuilding COMSOL's generality:** SimCaste's edge is the integrated, guided workflow.
- **dG-FEM time domain:** the GPU FDTD covers broadband transients; spend effort on conformal walls (A5).
- **Boundary Lab / BEAT code:** GPL-3.0, so out of bounds; bempp-cl (MIT) is the route for a faster BEM.

### Suggested order

1. **Next (weeks):** A1 symmetry, W1 locks for every box type, B6 large-signal coverage.
2. **Then:** A2 MOR + C5 optimization (they share the fast-sweep engine), A3 BEM at scale, D6b Klippel imports.
3. **Longer term:** C2 shell FEM, C7 panels, B3 Westervelt, C8 motor FEM.

---

## Sources

- AKABAK 3: [diyAudio thread](https://www.diyaudio.com/community/threads/akabak-3.353871/post-6395819); [audioXpress: AKABAK update (DefDriver, mutual radiation)](https://audioxpress.com/tags/boundary-element); [audioXpress: Designing a Three-Way Column Loudspeaker Using Akabak](https://audioxpress.com/article/speakers-designing-a-three-way-column-loudspeaker-using-akabak); [Panzer, AkAbak network simulator (IOA)](https://www.ioa.org.uk/system/files/proceedings/jw_panzer_akabak_r_-_an_electroacoustic_network_simulator.pdf)
- Boundary Lab / BEAT: [GitHub repository and README](https://github.com/JWSound/boundary-lab); [diyAudio Boundary Lab thread](https://www.diyaudio.com/community/threads/boundary-lab.440847/); [post on BEAT vs Bempp timing](https://www.diyaudio.com/community/threads/boundary-lab.440847/post-8382672)
- PafLS: [Geoff Hill, "PafLS" (Taylor & Francis)](https://www.taylorfrancis.com/chapters/mono/10.4324/9781351116428-30/pafls-geoff-hill)
- Strata FDTD: [repository mirror](https://github.qingwei-s.workers.dev/rjwalters/strata-fdtd)
- LOUDSOFT: [FINECone simulation and applications](https://resources.prismsound.com/tm/FINECone_Simulation_and_applications.pdf); [LOUDSOFT brochure](https://resources.prismsound.com/tm/LOUDSOFT_brochure.pdf); [FINEBox](https://www.prismsound.com/test_measure/products_subs/loudsoft/products_finebox.php); [FINEMotor](https://www.prismsound.com/test_measure/products_subs/loudsoft/products_finemotor.php)
- Klippel: [SIM-AUR product page](https://www.klippel.de/products/rd-system/modules/sim-aur-simulation-auralization.html); [SIM-AUR manual](https://klippel.de/manuals/simulation-auralisation/simaur/simaur.html); [AUR (discontinued)](https://www.klippel.de/products/rd-system/modules/aur-auralization.html); [SCN modules](https://klippel.de/products/rd-system/modules/scn-modules.html); [transducer nonlinearities](https://www.klippel.de/know-how/measurements/transducer-parameters/transducer-nonlinearities-curve-shape.html)
- COMSOL: [Acoustics Module 6.4 updates](https://www.comsol.com/release/6.4/acoustics-module); [6.4 GPU press release](https://www.comsol.com/press-release/comsol-speeds-simulation-with-expanded-nvidia-gpu-support-for-comsol-multiphysics-to-enable-faster-simulation-in-version-64-14612); [Acoustics Module 6.0 updates (shape optimization)](https://WWW.COMSOL.COM/release/6.0/acoustics-module); [vented loudspeaker enclosure (FEM-BEM)](https://doc.comsol.com/6.4/doc/com.comsol.help.models.aco.vented_loudspeaker_enclosure/vented_loudspeaker_enclosure.html); [nonlinear propagation in a horn (Westervelt)](https://www.comsol.com/blogs/simulating-nonlinear-sound-propagation-in-an-acoustic-horn)
- Ansys: [harmonic Westervelt horn example](https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/ans_acous/acous_ex_harmonic_horn.html); [poroelastic acoustics](https://ansyshelp.ansys.com/public/views/secured/corp/v252/en/ans_thry/thyacous_poroelastic.html)
- Simcenter: [Simcenter 3D Acoustics 2506, what's new](https://blogs.sw.siemens.com/simcenter/simcenter-3d-acoustics-2506-discover-whats-new/); [BEMAO](https://blogs.sw.siemens.com/simcenter/bemao-efficient-and-accurate-broadband-acoustic-simulation/)
- Actran: [Wikipedia](https://en.wikipedia.org/wiki/Actran); [Actran VibroAcoustics](https://hexagon.com/products/actran-vibroacoustics)
- openCFS: [openCFS – Part Acoustics (arXiv 2207.04443)](https://arxiv.org/abs/2207.04443)
- bempp-cl: [JOSS paper](https://joss.theoj.org/papers/10.21105/joss.02879.pdf); [GPU H-matrix BEM (arXiv 1711.01897)](https://arxiv.org/pdf/1711.01897)
- Hornresp: [diyAudio Hornresp thread](https://www.diyaudio.com/community/threads/hornresp.119854/post-4990521); [Hornresp update 5740-250413 (2025)](https://www.diyaudio.com/community/posts/8007350)
- Ath: [Ath 4.8.2 user guide](https://at-horns.eu/release/Ath-4.8.2-UserGuide.pdf); [diyAudio Ath4 thread](https://diyaudio.com/community/threads/acoustic-horn-design-the-easy-way-ath4.338806/page-682)
- VituixCAD: [VituixCAD software page (V3.0 feature list)](https://kimmosaunisto.net/Software/Software.html); [diyAudio VituixCAD thread (spinorama export)](https://www.diyaudio.com/community/threads/vituixcad.307910/post-5983487)
- LEAP / LinearX: [diyAudio "LinearX LEAP is available" thread (forum reports, unofficial)](https://www.diyaudio.com/community/threads/linearx-leap-is-avaible.353669/latest)
- WinISD: [WinISD Pro test versions](https://jahonen.kapsi.fi/Audio/WinISDpro/); [diyAudio "WinISD alternatives"](https://www.diyaudio.com/community/threads/winisd-alternatives.386462/)
- Paraflex: [Hovorka, Modelling a Paraflex Loudspeaker System (TU Graz BA thesis)](https://download.spsc.tugraz.at/thesis/BA_Hovorka.pdf)
- Compression drivers: [Dodd & Oclee-Brown, annular-channel phase plugs (IOA)](https://www.ioa.org.uk/system/files/proceedings/m_dodd_j_oclee-brown_a_new_methodology_for_the_acoustic_design_of_compression_driver_phase-plugs_with_conce.pdf); [radial-channel phase plugs (IOA)](https://www.ioa.org.uk/system/files/proceedings/m_dodd_jack_oclee-brown_a_new_methodology_for_the_acoustic_design_of_compression_driver_phase_plugs_with_radial_c.pdf); [Oclee-Brown PhD thesis](https://eprints.soton.ac.uk/348798/1/Jack_20Oclee-Brown_20PhD_20Thesis.pdf); [US12156006B2 modally coupled annular diaphragm](https://patents.google.com/patent/US12156006)
- Ports: [Button et al., AES 2018](https://www.aes.org/e-lib/browse.cfm?elib=19788); [nonlinear port parameters patent](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/11310586)
- Model order reduction: [Krylov MOR error estimation (arXiv 2412.10559)](https://arxiv.org/html/2412.10559v1)
- Directivity formats: [AFMG GLL format](https://www.afmg.eu/en/gll-loudspeaker-file-format); [ODEON GLL application note](https://odeon.dk/pdf/ApplicationNote_GLL.pdf); [CEA-2034 preview](https://webstore.ansi.org/preview-pages/CEA/preview_ANSI+CEA+2034+Final+2013.pdf)
- Scanned velocities into BEM: [Acoustics 2024 (DOAJ)](https://doaj.org/article/2f86a192115d43f4b5da0aaa3e5fb4ae)
