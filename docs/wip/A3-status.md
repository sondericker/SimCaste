# A3 BEM-at-scale prototype: hand-off (2026-12-17, stopped part-way)

## Update 2026-12-17, later: D6 decided (own BEM: C, then B)
- C: `bem.max_elements()` from the RAM (done). B: `fem/bem_fast.py`, picked by `bem.solve_surface` (done; checked to
  4,080 elements, 0.0006 dB from dense). `geometry/outer.py`: outside of convex imported cabinets (done, no caller).
- Next: use `outer.py` in `project/engines.py` (`plan`, `_bem_surface`) and on the Simulate page; time B at 10,000+
  elements without symmetry; cabinet against the 3D FEM; freeze test; help texts; full test suite.
- The prototype code and tools named below were removed (see git history).

Branch `a3-bem-prototype` (worktree `.claude/worktrees/a3-bem-prototype`, from main f86ccd5). Not pushed, not merged.
Draft memo: `docs/benchmarks/2026-12-17-A3-bem-prototype.md`. Raw results: `docs/benchmarks/a3/*.jsonl`.

## Done and verified (numbers in the memo)
- Option B `backend/speakersim/fem/bem_proto/hmat.py` (ACA H-matrix + GMRES, Numba): matches dense `fem/bem.py` to
  2e-6..5e-6 (sphere 5,120 elements) and to 0.001 dB on the bookshelf far field at 3.2k elements.
- Option C `fem/bem_proto/bem_sym.py` = copy of branch a1-symmetry's `fem/bem.py` (do not edit; it will come from A1).
- Option A `fem/bem_proto/bempp_option.py` (bempp-cl P1/DP0 Burton-Miller): smoke-tested on the sphere (ka 1 and the
  irregular ka = pi: 0.1-0.3 % with 642 dofs); either sign of the coupling works.
- Sphere gates for dense / C / B, ka 0.1-40, on a mirror-symmetric octahedral sphere (`octasphere` in the runner).
  ka 40 / 80k elements: B 139 s, 4.5 GB (complex64, leaf 32); C 112 s, 7.8 GB.
- PyPI facts: bempp-cl and pyopencl have Win x64 + macOS arm64 wheels; exafmm(-t) has no wheels, needs FFTW3 (GPL),
  clang unsupported. bempp-cl never uses OpenCL on macOS; ~135 s Numba JIT per new process.

## Not done / unverified
- Box scaling 10k / 30k / 50k for B and C (run was stopped), B at ~130k (20 kHz, use `--c64 --leaf 32`), and A at
  3k / 10k. Note dense (main) is skipped above ~3k by the 7 GB memory guard (`A3_MEM_LIMIT_GB`).
- Option A sphere gate over ka (only the ka = 1 smoke on an icosphere: `a3/sphere_icosphere_partial.jsonl`).
- Cabinet vs 3D FEM: script `tools/bem_prototype_fem.py` written but never run (sealed 10" bookshelf, 300-1200 Hz).
- PyInstaller freeze of bempp-cl: script `tools/bem_prototype_freeze_smoke.py` ready, not run.
- Low-ka surface-pressure error (9.7 % at ka 0.1 for dense/B/C) not investigated (try coupling -j/(k + 1/L)).
- No GPU path (Metal) for B; complex64-vs-complex128 equality check (stand-in for CPU-vs-GPU 1e-4) not run.
- Memo's recommendation is provisional.

## Next steps (one heavy job at a time, `nice -n 10`; netgen scripts end with flush + os._exit(0))
1. `PYTHONPATH=backend .venv/bin/python tools/bem_prototype.py scaling --opts C,B --n 10000,30000,50000`
2. `... scaling --opts B --n 130000 --c64` (watch memory; add `--leaf 32` support to the scaling case if needed)
3. `... scaling --opts A --n 3000,10000` and `... sphere --opts A --ka 0.1,1,3.141592653589793,10,20,40`
4. `.venv/bin/python tools/bem_prototype_fem.py --fhi 1200` (FEM run; netgen)
5. Freeze test: `pyinstaller --onedir tools/bem_prototype_freeze_smoke.py` in the scratchpad, run the exe.
6. `tools/bem_prototype.py report` -> refresh the memo tables; finalise the recommendation.
