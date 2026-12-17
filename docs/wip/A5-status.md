# A5 conformal (cut-cell) FDTD walls: status (2026-12-17, Mac, paused)

## Windows CUDA check (2026-12-17, RTX 4070 Ti, branch at 7168599)
- The CUDA kernels (cut_p, copy_p) compile and match the CPU:
  - `test_conformal.py::test_cut_cell_pass_is_the_same_on_every_backend[True]`: passed (ran on the GPU, not skipped);
  - `test_fdtd.py::test_gpu_steps_match_cpu`: passed.
- The rest of the quick set in `test_conformal.py` and `test_fdtd.py` (`-m "not slow"`): 13 passed.
- The 7 slow tests of those two files: all passed (3 min 47 s, transient runs on the GPU):
  - `test_conformal.py`: test_cut_cells_stable_for_a_million_steps, test_sphere_and_tilted_duct_modes,
    test_throat_radiation_mass_with_conformal_walls (the throat gate re-run after cell linking);
  - `test_fdtd.py`: test_fdtd_matches_fem_on_a_sealed_box, ..._with_a_compression_driver, ..._with_real_cones,
    ..._with_cone_flex.
  - Only warnings: netgen retried meshing with other cell sizes ("OCC-Triangulation could not be built for
    face 4") and then succeeded.
- Not run here: the full suite and the other FDTD-related files listed under Next steps.


## Update 2026-12-17, later: finished on the Mac, not merged (the user decides)
Fixed: (1) groups of cut cells next to lining / fill could break the time-step bound; (2) linked cubes parted by
rounding and blew up after ~10^5 steps: the master's pressure is now copied; (3) real cones lost their moving faces:
the cone shell stays whole cubes. `SIMCASTE_CONFORMAL=off` gives the staircase.

Tests, with all fixes: test_cover, test_device, test_fdtd, test_horn, test_engines and the throat gate pass. The quick
conformal tests and the 10^6-step run passed before fix (3); the mode gate (sphere, duct) before fixes (2) and (3).
The full suite has not been run on this branch.

Transient vs a refined 3D FEM (2.6x finer; the default FEM mesh is itself 0.15-0.30 dB off), sealed box to 700 Hz.
Largest on-axis error / largest error of the device's own effect, dB:

| | 4 mm staircase | 4 mm conformal | 3 mm staircase | 3 mm conformal |
|---|---|---|---|---|
| no device | 0.17 | 0.15 | 0.23 | 0.15 |
| horn | 0.33 / 0.22 | 0.34 / 0.23 | 0.27 / 0.37 | 0.34 / 0.21 |
| parallel slots | 2.89 / 3.01 | 0.52 / 0.42 | 0.06 / 0.29 | 0.19 / 0.32 |
| centre hole | 4.28 / 4.26 | 3.98 / 4.04 | 1.99 / 2.02 | 2.44 / 2.37 |

Gate (device effect within ~0.2 dB): met by the horn, missed by the covers. Centre hole: peak at 585 Hz in the FEM,
566 / 606 / 593 / 598 Hz here (36 frequencies).
Cost: about +20 % run time at 4 mm, none measurable at 3 mm (rough; other jobs ran). twoway_td takes over 10 min on the
M2 either way, so there is no whole-run figure.
**Before merging: run the CUDA kernels (cut_p, copy_p) on the Windows machine:** test_conformal.py, test_fdtd.py.
`tools/fdtd_device_gate.py` repeats the comparison with the default FEM mesh as the reference.

The notes below are from before this update.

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
