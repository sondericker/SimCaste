# A3 "BEM at scale" prototype: decision memo for D6 (DRAFT, incomplete)

Date: 2026-12-17. Branch `a3-bem-prototype` (from main f86ccd5). Machine: 8-core M2 Mac, 16 GB, shared with other
jobs (load average 18-27 during the runs, swap in use): absolute times carry contention; options were compared
under the same conditions, one heavy job at a time, `nice -n 10`. **Status: draft. Work was stopped part-way
(user ended the session); see docs/wip/A3-status.md for what is missing.**

## Options
- **A: bempp-cl 0.4.2** (MIT). Galerkin, pressure in continuous P1, velocity in DP0 (same patches as today),
  Burton-Miller with bempp's hypersingular operator (`fem/bem_proto/bempp_option.py`).
- **B: own BEM + H-matrix** (`fem/bem_proto/hmat.py`). Same collocation formulation, quadrature and self terms as
  `fem/bem.py`; cluster tree + block tree (eta = 1), ACA with partial pivoting + QR/SVD recompression (eps 1e-4),
  dense near blocks, GMRES (rtol 1e-6) with a block-Jacobi preconditioner (dense LU on clusters of ~384); all kernels,
  ACA and the H-matrix-vector product in Numba; complex128 or complex64 storage. No GPU path.
- **C: own dense BEM split by mirror symmetry** (branch a1-symmetry, copied to `fem/bem_proto/bem_sym.py`): a box
  surface separates exactly into 8 systems of N/8. Added at the coordinator's request.

## Measured so far

### Sphere gates (pulsating = monopole, oscillating = dipole; errors vs the analytic solution)
Mesh: octahedral sphere built in one octant and mirrored (exactly symmetric, so C splits it), ~8-10 elements per
wavelength (5,000 / 20,000 / 80,000 elements); "dense" (main) capped at 5,000 elements by memory. Surface = relative
L2 error of the surface pressure; far = at r = 10a and 20a on a 13-angle meridian. ka = pi is the first irregular
frequency (the irregular-frequency test).

| ka | option | elements | dofs | surface mono | surface dipole | far mono | far dipole | time s | peak MB |
|---|---|---|---|---|---|---|---|---|---|
| 0.1 | B | 5000 | 5000 | 9.65 % | 3.07 % | 0.14 % | 0.83 % | 17 | 542 |
| 0.1 | C | 5000 | 5000 | 9.66 % | 3.07 % | 0.14 % | 0.83 % | 7 | 829 |
| 0.1 | dense | 5000 | 5000 | 9.66 % | 3.07 % | 0.14 % | 0.83 % | 51 | 2525 |
| 0.5 | B | 5000 | 5000 | 2.04 % | 2.62 % | 0.19 % | 0.74 % | 17 | 491 |
| 0.5 | C | 5000 | 5000 | 2.04 % | 2.62 % | 0.19 % | 0.74 % | 6 | 831 |
| 0.5 | dense | 5000 | 5000 | 2.04 % | 2.62 % | 0.19 % | 0.74 % | 50 | 2325 |
| 1.0 | B | 5000 | 5000 | 1.17 % | 1.88 % | 0.31 % | 0.56 % | 17 | 612 |
| 1.0 | C | 5000 | 5000 | 1.17 % | 1.88 % | 0.31 % | 0.56 % | 7 | 861 |
| 1.0 | dense | 5000 | 5000 | 1.17 % | 1.88 % | 0.31 % | 0.56 % | 72 | 2013 |
| 3.14 | B | 5000 | 5000 | 1.15 % | 1.05 % | 1.28 % | 0.37 % | 8 | 641 |
| 3.14 | C | 5000 | 5000 | 1.15 % | 1.05 % | 1.28 % | 0.37 % | 3 | 877 |
| 3.14 | dense | 5000 | 5000 | 1.15 % | 1.05 % | 1.28 % | 0.37 % | 57 | 2310 |
| 5.0 | B | 5000 | 5000 | 1.03 % | 1.26 % | 0.30 % | 1.38 % | 8 | 663 |
| 5.0 | C | 5000 | 5000 | 1.03 % | 1.26 % | 0.30 % | 1.38 % | 3 | 858 |
| 5.0 | dense | 5000 | 5000 | 1.03 % | 1.26 % | 0.30 % | 1.38 % | 21 | 2213 |
| 10.0 | B | 5000 | 5000 | 1.38 % | 1.22 % | 1.73 % | 0.50 % | 8 | 600 |
| 10.0 | C | 5000 | 5000 | 1.38 % | 1.22 % | 1.73 % | 0.50 % | 4 | 790 |
| 10.0 | dense | 5000 | 5000 | 1.38 % | 1.22 % | 1.73 % | 0.50 % | 24 | 2143 |
| 20.0 | B | 20000 | 20000 | 0.86 % | 0.82 % | 0.77 % | 0.31 % | 25 | 2541 |
| 20.0 | C | 20000 | 20000 | 0.86 % | 0.82 % | 0.77 % | 0.31 % | 27 | 2754 |
| 20.0 | dense | 5000 | 5000 | 0.75 % | 0.76 % | 2.04 % | 1.72 % | 23 | 2549 |
| 40.0 | B | 80000 | 80000 | 0.67 % | 0.68 % | 0.22 % | 0.40 % | 139 | 4478 |
| 40.0 | C | 80000 | 80000 | 0.67 % | 0.68 % | 0.22 % | 0.40 % | 112 | 7840 |

Findings:
- B and C reproduce the dense solver to 1e-5 or better at every ka (same formulation): accuracy is a property of the
  formulation and mesh, not of B or C.
- Far field: within 1 % at ka 0.1-5 and 20-40 at these meshes; 1.3 % (monopole) at ka = pi and 1.7 % at ka = 10 with
  5,000 elements; a finer mesh is needed there for the 1 % gate. The irregular frequency stays controlled (no spike).
- Surface pressure: 0.7-1.4 % at ka >= 1, but 2-10 % at ka <= 0.5 (monopole 9.7 % at ka = 0.1). This is the low-k
  behaviour of the Burton-Miller coupling a = -j/k with collocation; the 1 % gate on surface pressure (it sets the
  radiation impedance) fails at low ka for all of dense / B / C. Untested remedy: a coupling like -j/(k + 1/L).
- **ka = 40 (80,000 elements): B in 139 s, 4.5 GB peak (complex64, leaf 32, 16 GMRES iterations, max ACA rank 38);
  C in 112 s, 7.8 GB peak** (only 2 of the 8 symmetry sectors are excited by these symmetric sources: C's best case).
- Option A smoke test (ka = 1, icosphere 5,120 triangles / 2,562 P1 dofs): surface error 0.04-0.05 %, far 0.09-0.19 %
  (P1 Galerkin is ~20x more accurate per unknown than collocation P0), but **assembly 151 s plus ~135 s of Numba
  compilation in every new process** (bempp's kernels are mostly not cached); 642 dofs: 15 s warm. On macOS bempp-cl
  always uses Numba (it never tries OpenCL on Darwin).

### Bookshelf box (0.224 x 0.399 x 0.283 m, 2 cone patches, 6 elements per wavelength): incomplete
Only the 3,000-element row finished before the stop:

| target N | option | elements | f (6/wavelength) | time s | peak MB | detail |
|---|---|---|---|---|---|---|
| 3000 | B | 3232 | 3040 | 4.4 | 482 | {'assembly_s': 3.12, 'solve_s': 0.47, 'iters': [13, 13], 'max_rank': 19, 'compression': 0.4305}; max dB vs first option at this N 0.0000 |
| 3000 | C | 3232 | 3040 | 1.4 | 604 | {'mirror_planes': 3}; max dB vs first option at this N 0.0009 |
| 3000 | dense | 3232 | 3040 | 5.7 | 2324 | {}; max dB vs first option at this N 0.0009 |
| 10000 | dense | 10264 | 5550.4 | | | needs ~8 GB |

(B, C and dense agree to 0.001 dB on the far field.) The 10k-50k rows, A, and the 130k (20 kHz) case were not run.
The coordinator's own C measurements (same Mac, 7 elements/wavelength, NumPy kernels): 3,008 in 1.2 s, 11,088 in 6 s,
20,096 in 16 s, 41,456 (10 kHz) in 87 s, 4.7 GB peak.

Element counts the bookshelf needs (box_surface makes 2 right triangles per h x h square; outer area 0.531 m2):
5 kHz 8.1k (6/wavelength) / 11.1k (7); 10 kHz 32.5k / 44.2k; 20 kHz 130k / 177k. So 50k elements reaches ~12.5 kHz;
20 kHz needs ~130k (or ~75k with near-equilateral triangles).

## Practical checks for option A (partly done)
- PyPI: bempp-cl 0.4.2 is a pure-Python wheel (py3-none-any), its deps (numba, numpy, scipy, meshio) all have
  Windows x64 and macOS arm64 wheels; pyopencl 2026.1.5 has cp312 wheels for both. Installs and runs here (macOS arm64).
- **FMM: not available.** bempp's FMM needs exafmm-t, which is not on PyPI (any platform), builds from source with
  autotools, needs **FFTW3 (GPL)** plus BLAS/LAPACK, and its docs say clang is not supported. The GPL dependency
  breaks the licence rule; without it option A is dense only (O(N^2) memory: 10k P1 dofs ~ 6+ GB), so A cannot reach
  50k elements on these machines.
- OpenCL: not used on macOS by bempp-cl at all; on Windows it needs an OpenCL CPU driver (not tested).
- PyInstaller freeze: not yet tried (script ready: tools/bem_prototype_freeze_smoke.py).
- Licences: bempp-cl MIT, numba / llvmlite BSD-2, meshio MIT, pyopencl MIT: fine. exafmm-t BSD-3 but needs FFTW3 GPL.

## Provisional recommendation (to be confirmed by the missing runs)
- For what the product does today (a plain box from `wizard.frame`), **option C already covers ~10 kHz
  (41k elements) in ~1.5 min per frequency on this Mac** and is exact; it is the cheapest next step and should be
  merged first (A1).
- **Option B is the path past that**: it does not need symmetry (imported CAD, horns, off-axis features), its memory
  grows ~linearly (80k elements in 4.5 GB complex64 vs C's 7.8 GB with only 2 sectors live; C with all 8 sectors
  live at 130k would need ~34 GB), and it keeps the validated formulation. B's kernels and H-matrix can also be
  applied inside C's symmetry sectors (each sector is an N/8 system whose entries are sums of mirrored kernel
  entries), combining both gains.
- **Option A is not recommended**: no usable FMM (GPL FFTW, no wheels, no clang), so dense-only; very slow Numba
  assembly and a ~2 min JIT per process on macOS. Its advantage is accuracy per unknown (P1 Galerkin); worth
  revisiting only as a reference solver for tests.

## Remaining work to productise (estimates, rough)
- C: merge A1, raise MAX_ELEMENTS by available memory (~1 day).
- B: Numba entries per symmetry sector, near-field preconditioner tuning, CPU-vs-complex64 checks, frequency-sweep
  reuse (tree, near-field geometry), engines.py integration and progress, tests and PyInstaller check (~1.5-2 weeks).
  GPU (CuPy on Windows / Metal on Mac) assembly of near blocks: further ~1 week.
- A: FMM would require an LGPL/BSD FFT replacement for FFTW in exafmm-t and own wheels for both platforms (weeks,
  not recommended).
