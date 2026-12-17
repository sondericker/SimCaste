# A5 conformal (cut-cell) FDTD walls: status (2026-12-17, Mac, paused)

Branch `a5-conformal-fdtd` (from main f86ccd5). Not pushed or merged.

## What is built
- `backend/speakersim/fdtd/conformal.py` (new):
  - Candidate cubes near the staircase walls are super-sampled 4^3 with the same geometry tests that build the staircase.
  - Air volume phi per cube. A face's open fraction alpha counts the sub-samples where both sides are air (no leaks).
  - A cube whose air splits into pieces keeps its largest piece.
  - **Cell linking**: a cube with phi < 0.3 shares one pressure with its most-open air neighbour.
  - Limiter: every cube or linked group keeps sum(alpha)/Phi <= 6, so the time step stays the uniform grid's. The proof is in the module docstring.
  - `table()` builds one CSR row per cut cell: undo the main kernel's divergence, then add the group's finite-volume flux.
  - `MeshOracle`: the voxelizer's winding-number rule at arbitrary sub-sample points. At cube centres it matches exactly.
  - `grid_from_oracle`, `ring_down`, `peak_near`: helpers for the cavity checks.
- Engine: a sparse pass `cut_p`, run after the pressure kernel and before the throats' `scale_p`. The bandwidth-bound kernels are untouched.
  - Written for NumPy (`engine._Stepper._cut_p`, three scipy CSR blocks), numba (`cpu.py`), CUDA (`engine._KERNELS`, written but not run here; no NVIDIA GPU on the Mac) and Metal (`metal.py`).
  - `set_p` gives linked cubes their master's pressure. Throat implicit factors use the group's Phi and are shared across a group.
- `grid.py`:
  - `_driver` masks are now a function of points: `_driver_shape`, exact=False for the staircase (unchanged) or exact=True for the real frame and pocket.
  - `_conformal()` composes the oracle: cabinet mesh (wizard/STEP; STL models keep their repaired voxels as a staircase), drivers, sealed cone pockets, horns/covers/front plugs.
  - Flat cone or throat faces move with the fraction of their area inside the cone radius.
  - `build_grid(..., conformal=None)` defaults to `grid.CONFORMAL = True`; `conformal=False` gives the old staircase unchanged.
- Source air layer: the pressure node sits d = (phi - 1/2) h above a moving face, and that air's inertia was missing from the force.
  - `engine._layer_mass` adds j w rho M to rigid cones' own load.
  - Compression drivers get z_L += j w rho M/S, and their H, G and D are rescaled to a true rho c source.
  - Applied on conformal grids only. Flexing cones are not corrected yet.

## Verified (numbers)
- Throat radiation mass vs 3D FEM (the `test_fdtd_matches_fem_with_a_compression_driver` setup, generic 1" CD), ratio of Im z_L:
  - staircase 1.224 / 1.19 / 0.94 at 5 / 3.3 / 2.5 mm
  - conformal with the layer term **0.979 / 1.005 / 1.034** (Pt max error 2.3 / 0.7 / 3.4 %, was 22 % at 5 mm)
  - This was measured with the older merging version, before cell linking. **Re-run it.**
- Sphere cavity (a = 0.1 m, 10 mm cubes), first three modes against the dispersion-corrected exact values (with linking):
  - staircase -2.4 / -1.9 / -2.2 %
  - conformal **+0.07 / -0.09 / +0.55 %**
- Tilted closed duct (0.3 x 0.05 x 0.05 m, rotated 20 deg / 11 deg, 10 mm cubes):
  - staircase about -9.4 % (wide spectrum)
  - conformal **-0.47 / -0.49 / -0.65 %**
  - Plain merging (small cubes made solid) gave -6 %. That is why cell linking is used.
- Mesh oracle equals the cabinet voxels at cube centres (0 mismatches at 5 and 3.3 mm).

## Unverified / open
- **No pytest run yet on the final code.** Run `backend/tests/test_conformal.py` (new) and every FDTD-related test: test_fdtd, test_horn, test_cover, test_compression, test_device, test_engine_suite, test_cabinet_refine, test_breakup_fit, test_report.
  - Existing tolerances may move, because conformal is on by default.
  - `test_grid_cone_faces_give_exact_area` and the GPU = CPU test now exercise cut cells.
- The 10^6-step stability test is written (`test_cut_cells_stable_for_a_million_steps`, slow) but not run.
- Device gates (horn, rect horn, cover; transient vs FEM, target ~0.5 dB -> ~0.2 dB) are not measured. Script: scratchpad `devices.py`, copy below. Its FEM caches are not kept.
- Speed cost not measured: `tools/bench.py --cases twoway_td`, conformal on vs off. Grid build adds about 2-5 s at 5-3.3 mm. The pass covers a few % of the cubes.
- CUDA kernel written to mirror numba/Metal but never compiled. The Windows GPU tests (`test_cut_cell_pass_is_the_same_on_every_backend[True]`, `test_gpu_steps_match_cpu`) will check it.
- `FACE_RULE = "mean"` was an experiment: worse on the duct. It could be removed.
- Flex-cone layer mass not done. Passive (non-driven) throats still see rho c - j w rho M (second order).
- The woofer cone-load median (Za, about 3 %) barely moved with the layer term. Look at why.
- docs/PLAN.md not updated yet (add a session entry and decision log line when finished).

## Next steps
1. `pytest backend/tests/test_conformal.py -m "not slow"`, then the FDTD-related files (batch into one run; netgen exit popups: conftest from a1-symmetry).
2. Re-run the throat gate (slow test in test_conformal.py) after cell linking.
3. Device gates before/after (script below) and decide whether to tighten test thresholds.
4. Bench twoway_td on/off; validation scripts (sealed fc / ported fb are FEM, so they should be unaffected).
5. PLAN.md entry, then merge when the user approves.

## devices.py (measurement script, was in the session scratchpad)
Runs FEM once per configuration (none, horn, rect1, rect3, cover_center, cover_parallel; doc set-ups copied from
test_horn / test_cover), then `engine.run(build_grid(doc, pls, h, conformal=False/True), ...)`. It prints the max
|device effect (FEM) - device effect (FDTD)| on axis, h60 and v60. End such scripts with flush + `os._exit(0)` (netgen
exit crash on macOS).
