# SimCaste

The loudspeaker design, simulation and measurement suite by **Subcaste Sound**.

## Run it
```
.venv\Scripts\python -m speakersim_app
```
Start with *Explore example projects* or *Design a new speaker…* on the welcome page. F1 opens the quick-start guide.
Command line: `.venv\Scripts\simcaste --help`. Tests: `.venv\Scripts\python -m pytest -q`.

Desktop loudspeaker simulation (Windows + macOS): import an enclosure from CAD, add drivers from a library, and get frequency response, impedance, excursion, impulse response and animated 3D pressure fields.

## Approach
- Frequency-domain acoustic FEM (Helmholtz) for interior and near-field air, with absorbing outer boundary and near-to-far-field extrapolation.
- Thiele-Small electro-mechanical driver model coupled to the computed acoustic load.
- Porous foam as equivalent-fluid regions (Delany-Bazley-Miki, Johnson-Champoux-Allard).

## Dependencies (permissive licenses only)
scikit-fem (BSD), scipy/numpy (BSD), netgen-mesher (LGPL-2.1), bempp-cl (MIT), trimesh (MIT), meshio (MIT), FastAPI (MIT).
GPL packages (e.g. gmsh, electroacPy) are intentionally avoided.

## Dev setup
```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt   # macOS: .venv/bin/pip
```
