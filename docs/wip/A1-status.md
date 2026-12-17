# Phase 3 hand-off

**A1 is finished and merged to `main` (2026-12-17); results in docs/PLAN.md. The A1 notes below are history.**

Branches: `a1-symmetry` (this one, A1), `a3-bem-prototype` (A3), `a5-conformal-fdtd` (A5); each has its own
`docs/wip/*-status.md`. A4 is not started. Nothing from Phase 3 except A2 is in `main` yet.

## A1 mirror symmetry: built, not merged
- `geometry/mirror.py` finds mirror planes of the tagged air domain, meshes one half (or quarter) and copies it
  across. `fem/symmetry.py` splits the assembled system into even / odd parts. `fem/bem.py` splits a box surface into
  eight systems of N/8; `MAX_ELEMENTS` went from 3,200 to 20,000. `SIMCASTE_SYMMETRY=off` turns the 3D FEM part off.
- Estimates, the Simulate page ("symmetric, so the solver needs only ...") and the help texts know about it.
- **Split vs whole solve, same mesh:** within 1e-10 dB on para-flex, ported sub, sealed box and Tifa 6.
- **3D sweep, split vs whole on the same mirrored mesh** (M2, machine busy, so rough): sealed (quarters) 36 -> 2.4 s,
  Tifa 6 270 -> 23.5 s, ported 52 -> 37 s, para-flex 3.3 -> 1.6 s. The ported sub on its ordinary mesh took 39 s, so
  it gained almost nothing. These were measured before the mesh trimming below, except sealed and Tifa 6.
- **Mesh trimming:** the cut halves edges that cross the plane, and netgen then halved the cells there.
  `keep_edge_sizes` + `EDGE_SEGMENTS` undo that. Tets, ordinary / mirrored before / mirrored now: para-flex 8,222 /
  11,408 / 9,270; sealed 13,022 / 17,280 / 13,100; ported 27,892 / 28,972 / 25,466; Tifa 6 41,137 / 45,680 / 43,686.
- **Mirrored vs ordinary mesh, largest response difference:** ported 0.85 dB (before trimming), para-flex 1.1 dB
  (before trimming), sealed 0.08 dB, Tifa 6 0.11 dB. The plan's 0.05 dB gate is below the mesh's own error on the
  para-flex: two meshes 5x finer still differ by 0.50 dB.
- **Para-flex against those fine meshes, before trimming:** mirrored at most 0.38-0.43 dB (median 0.04-0.05), ordinary
  0.95-1.34 dB (median 0.19-0.33). After trimming: mirrored at most
  0.20-0.40 dB (median 0.11-0.12), ordinary 0.95-1.23 dB (median 0.19-0.24); the two fine meshes differ by 0.33 dB.
  So the mirrored default mesh is still the closer one, on this one design. The ported sub has not been checked.

## Crash at exit (fixed here)
After a failed try netgen keeps the unfinished mesh in a global and aborts Python at exit (macOS crash dialogs).
`occ_builder.generate_mesh` keeps such meshes alive. `backend/tests/conftest.py` leaves straight after the report on a
Mac, because leftover Qt objects could abort too.

## Update, later on 2026-12-17
Benchmarks and the ported sub's fine-mesh check are done: numbers in docs/PLAN.md, last session entry. They replace
the rough timings above (the ported sub does gain: 3.9x on the 3D sweep).

## Tests
The full suite has no complete result on this branch: 48 tests passed, then it was stopped. **The user decides when to
run it; don't start it unasked.** Keep other checks to a few minutes.

`test_gc_guard.py` crashes a child process on purpose; on a Mac it now does so without a crash dialog.

## Next steps
1. A1: the full test run when the user says so; `tools/bench.py --cases twoway_bem` (may be slow: the BEM cap is
   now 20,000 elements).
2. Merge A1 to `main` after that.
3. Review A5, merge; then symmetry for the transient solver (half grid: rigid wall = even, pressure release = odd).
4. A3: take the memo to the user for DECISION D6 (option C, the exact symmetry split, is already in this branch).
5. A4 adaptive mesh refinement (shares the meshing code with A1).
6. Rebuild the Mac dev app. On the Windows MSI: `tools/bench.py` to check A2 with the NVIDIA GPU.

Scripts behind these numbers: `docs/wip/a1-scripts/` (run from the repository root with `PYTHONPATH=backend`;
`PPO=6 ... symref3.py` is the fine-mesh comparison). Delete `docs/wip/` when Phase 3 is merged.
