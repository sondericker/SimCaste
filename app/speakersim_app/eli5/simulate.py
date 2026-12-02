"""The Simulate workspace: frequencies, the job's size and time, and running it."""
from ..explain_kb import T, _t
from . import add, related

NEW = [
    ("panel:simulate", "Simulate page", "Where you choose the frequencies to simulate, see how big the job is, and run it."),
    ("act:simulate", "Simulate", "Opens the Simulate page: the step between designing the speaker and analysing the results."),
    ("sim:reset", "Reset to suggested", "Puts the frequency settings back to sensible values for this design."),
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
2. **Simulate** (this page): choose what to calculate and run it.
3. **Analyze**: explore the results in more than 35 graphs and the 3D views.

## On this page
- **Frequencies**: [[sweep:range|Start]], [[sweep:density|points per octave]] and [[mesh:quality|mesh quality]].
- **[[panel:solvers|Solvers]]**: where the [[sweep:fem_fmax|3D FEM]] stops, which faster solvers take over above it, and where the sweep ends. **Reset to suggested** and **Full range** fill in sensible values. **More options** has the full-sphere far field, wall losses and the 3D field frequencies.
- **This simulation**: the [[sim:estimate|size and estimated time]] of the run, updated as you change the settings.
- **Run**: the readiness check, **Run simulation** / **Cancel**, **Parameter sweep…**, and live [[sim:progress|progress]] with the time left.

When a run finishes, SimCaste opens it in **Analyze**.
""")
related("panel:simulate", "sim:estimate", "sim:progress", "sweep:range", "sweep:fem_fmax", "act:run")

add("act:simulate", "The Simulate page: set the frequencies and run the simulation (Ctrl+3).", """
## What it does
Switches to the [[panel:simulate|Simulate page]]: the frequency settings, the size and estimated time of the run, and the **Run** button with live progress.

The order is **Design → Simulate → Analyze**. Nothing on the Simulate page changes the geometry.
""")
related("act:simulate", "panel:simulate", "act:design", "act:analysis")

add("sim:reset", "Back to the suggested frequency settings for this design.", """
## What it sets
- **Start**: half the lowest resonance in the design (the woofer's Fs, or the port tuning if that's lower), so the whole bass roll-off is visible.
- **End**: 20 kHz, the top of human hearing.
- **3D FEM solver up to**: your default from **Settings…** (automatic from the box type unless you changed it).
- **12 points per octave** and **Standard** mesh quality.

**Full range** sets just the start and end to 20 Hz – 20 kHz.
""")
related("sim:reset", "sweep:range", "sweep:fem_fmax", "sweep:density", "mesh:quality")

add("sim:snaps", "Frequencies whose full 3D pressure field is stored, for the animated field view.", """
## In plain words
The animated pressure view in Design and Analyze needs the pressure everywhere in the air, which takes a lot of space to store. So SimCaste keeps it only at a few frequencies. Leave this empty for 8 frequencies spread across the 3D range, or type your own in Hz, separated by commas (for example `40, 85, 120`).

Only frequencies inside the 3D range can be stored; the fast analytic model above the switchover has no 3D field.
""")
related("sim:snaps", "field:show", "field:freq", "sweep:fem_fmax")

add("sim:estimate", "Frequencies, mesh size, estimated time and memory for the run, updated as you edit.", """
## What the numbers mean
- **Frequencies**: how many are calculated, and how many of them go to the full 3D solver (the slow part) and how many to the faster solvers above it.
- **Mesh**: the number of **unknowns**, the values the 3D solver works out at every frequency. SimCaste builds the actual mesh in the background (a second or two) to count them exactly. **Cells up to** is the largest mesh cell.
- **Estimated time**: from the number of unknowns and 3D frequencies. Real runs vary, so a likely range is shown too. After each run, SimCaste compares the real time with its estimate and tunes later estimates to your computer.
- **Memory**: a rough peak. Big meshes need several GB.
- **Complexity**: Light (under a minute), Moderate (under 5 min), Heavy (under 30 min) or Very heavy.

## Making it faster
The time grows roughly with the **square** of the unknowns for each 3D frequency, and the unknowns grow with the **cube** of the top 3D frequency. So the strongest lever is [[sweep:fem_fmax|3D FEM solver up to]]. Next come [[mesh:quality|mesh quality]] and [[sweep:density|points per octave]]. The end of the sweep ("Baffled piston up to") costs almost nothing; the 1D model is instant; BEM radiation adds a few seconds per frequency near its top.
""")
related("sim:estimate", "sweep:fem_fmax", "mesh:quality", "sweep:density", "guide:fem")

add("sim:progress", "How far the run has got: stage, elapsed time and roughly how long is left.", """
## What you see
- The **bar** and the **stage**: building the geometry, meshing, assembling, solving frequency by frequency, storing.
- **Elapsed** time and **about … left**. Before the solve reports progress, the time left comes from the estimate. Once frequencies are being solved, it comes from the measured speed of this run.

The solver works on several frequencies in parallel and finishes them in groups, so the bar can pause and then jump.

**Cancel** stops the run; nothing is saved from a cancelled run.
""")
related("sim:progress", "act:run", "act:cancel", "sim:estimate")
