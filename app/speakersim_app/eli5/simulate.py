"""The Simulate workspace: frequencies, the job's size and time, and running it."""
from ..explain_kb import T, _t
from . import add, related

NEW = [
    ("panel:simulate", "Simulation page", "Where you choose the frequencies to simulate, see how big the job is, and run it."),
    ("act:simulate", "Simulate", "Opens the Simulation page: the step between designing the speaker and analyzing the results."),
    ("sim:reset", "Suggested", "Puts the frequency range, 3D FEM limit and mesh back to the values suggested for this design."),
    ("sim:snaps", "3D field frequencies", "The frequencies whose full pressure field is stored for the animated 3D view."),
    ("sim:estimate", "Simulation size", "How many frequencies, how big the mesh is, and roughly how long and how much memory the run will take."),
    ("sim:progress", "Progress", "How far the running simulation has got, and roughly how long is left."),
]
for key, title, plain in NEW:
    if key not in T:
        _t(key, title, plain, "", "")

add("panel:simulate", "Set the frequencies, check the job's size and time, then run (or cancel) the simulation.", """
## The three steps of SimCaste
1. **Design**: build the enclosure, place the drivers, set the listening axis, probes and room placement.
2. **Simulation** (this page): choose what to calculate and run it.
3. **Analysis**: explore the runs in more than 40 graphs and the 3D views; compare, rename and delete runs.

## On this page
- **Simulation setup**: [[sweep:range|Start and Stop]], the [[sweep:fem_fmax|3D FEM limit]] (where the full 3D FEM simulation hands over to a faster method), [[sweep:density|points per octave]] and the [[mesh:quality|3D FEM mesh]]. **Full range** sets 20 Hz – 20 kHz; **Suggested** puts back the values recommended for this design.
- **Solver**: one of [[panel:solvers|six configurations]], from All 3D FEM (slowest, most exact) to Instant (seconds). The lines under it say which method covers which frequencies for this design. **More options** has the outside air, full-sphere far field, wall losses, 3D field frequencies and the box-resonance search.
- **This simulation**: the [[sim:estimate|size and estimated time]] of the run, updated as you change the settings.
- **Run**: the readiness check, **Run simulation** / **Cancel**, **Parameter sweep…**, and live [[sim:progress|progress]] with the time left.

When a run finishes, SimCaste opens it in **Analyze**.
""")
related("panel:simulate", "sim:estimate", "sim:progress", "sweep:range", "sweep:fem_fmax", "act:run")

add("act:simulate", "The Simulation page: set the frequencies and run the simulation.", """
## What it does
Switches to the [[panel:simulate|Simulation page]]: the frequency settings, the size and estimated time of the run, and the **Run** button with live progress.

The order is **Design → Simulation → Analysis**. Nothing on the Simulation page changes the geometry.
""")
related("act:simulate", "panel:simulate", "act:design", "act:analysis")

add("sim:reset", "Back to the suggested frequency range, 3D FEM limit and mesh for this design.", """
## What it sets
- **Start**: half the lowest resonance in the design (the woofer's Fs, or the port tuning if that's lower), so the whole bass roll-off is visible.
- **Stop**: 20 kHz, the top of human hearing.
- **3D FEM limit**: your default from **Settings…** (automatic from the box type unless you changed it).
- **12 points per octave** and the **Standard** 3D FEM mesh.

It leaves the solver as it is. **Full range** sets just Start and Stop to 20 Hz – 20 kHz.
""")
related("sim:reset", "sweep:range", "sweep:fem_fmax", "sweep:density", "mesh:quality")

add("sim:snaps", "Frequencies whose full 3D pressure field is stored, for the animated field view.", """
## In plain words
The animated pressure view in Design and Analyze needs the pressure everywhere in the air, which takes a lot of space to store. So SimCaste keeps it only at a few frequencies. Leave this empty for 8 frequencies spread across the 3D FEM range, or type your own in Hz, separated by commas (for example `40, 85, 120`).

Only frequencies inside the 3D FEM range can be stored this way. With the **Transient** solver you get 3D fields above the 3D FEM limit too, all the way to Stop, automatically.
""")
related("sim:snaps", "field:show", "field:freq", "sweep:fem_fmax")

add("sim:estimate", "Frequencies, mesh size, estimated time and memory for the run, updated as you edit.", """
## What the numbers mean
- **Frequencies**: how many are calculated, and how many of them go to the full 3D FEM solver (the slow part) and how many to the faster method above it.
- **Mesh**: the number of **unknowns**, the values the 3D FEM solver works out at every frequency. SimCaste builds the actual mesh in the background (a second or two) to count them exactly. **Cells up to** is the largest mesh cell. If the line says **symmetric**, the speaker is its own mirror image (left/right, top/bottom or both), so the solver works on the matching halves or quarters separately: the same answer in less time and memory.
- **Estimated time**: from the number of unknowns and 3D frequencies. Real runs vary, so a likely range is shown too. After each run, SimCaste compares the real time with its estimate and tunes later estimates to your computer.
- **Memory**: a rough peak. Big meshes need several GB.
- **Complexity**: Light (under a minute), Moderate (under 5 min), Heavy (under 30 min) or Very heavy.

## Making it faster
The time grows roughly with the **square** of the unknowns for each 3D frequency, and the unknowns grow with the **cube** of the top 3D frequency. So the strongest lever is the [[sweep:fem_fmax|3D FEM limit]]. A **mirror-symmetric** speaker (drivers, ports and braces matching across the middle) solves faster than a lopsided one of the same size. Next come the [[mesh:quality|3D FEM mesh]] and [[sweep:density|points per octave]]. Above the 3D FEM limit the cost depends on the [[panel:solvers|solver]]: Fast and Ports & lines add almost nothing, Full detail adds a few seconds per frequency near the top of its BEM range, and Transient adds minutes on a GPU (NVIDIA, or an Apple Silicon Mac's; much longer on a CPU alone), growing steeply with **Stop**. **Instant** needs no 3D at all: a few seconds.
""")
related("sim:estimate", "sweep:fem_fmax", "mesh:quality", "sweep:density", "guide:fem")

add("sim:progress", "How far the run has got: stage, elapsed time and roughly how long is left.", """
## What you see
- The **bar** and the **stage**: building the geometry, meshing, assembling, solving frequency by frequency, storing.
- **Elapsed** time and **about … left**. Before the solve reports progress, the time left comes from the estimate. Once frequencies are being solved, it comes from the measured speed of this run.

The solver works on several frequencies in parallel and finishes them in groups, so the bar can pause and then jump.

**Cancel** stops the run; nothing is saved from a canceled run.
""")
related("sim:progress", "act:run", "act:cancel", "sim:estimate")
