"""Teaching pages for the Simulate workspace (set up & run, the console, runs, results) after the workflow became
Design (incl. the crossover) -> Simulate (incl. the results). Loaded last: refines earlier topics."""
from ..explain_kb import T, _t
from . import add, deep, related

for key, title, plain in (
    ("sim:console", "Console", "A live log of what the solver is doing: meshing, assembling, each frequency group "
                               "and how long it took."),
    ("sim:runs", "Runs", "Every finished simulation of this project, listed in Analysis: show, compare, rename or "
                         "delete it there."),
    ("sim:results", "Analysis", "The analysis of a finished run: more than 35 graphs, tools, comparisons and live drive "
                               "and crossover changes."),
):
    if key not in T:
        _t(key, title, plain, "", "")

add("panel:simulate", "Set the frequencies, check the job's size, run it (CPU or GPU), watch the console, then "
                      "analyze the runs.", "")
deep("panel:simulate", """
The Simulation workspace is where your design is turned into physics. You choose which frequencies to calculate,
SimCaste tells you how big the job is, you press **Run simulation** and watch it work in the console. When it
finishes, the run opens in the [[panel:analysis|Analysis]] workspace, the third button at the top right
(Design · Simulation · Analysis), where every run can be shown, compared, renamed or deleted.

@img design | The design you simulate comes from the Design workspace: enclosure, drivers, listening axis, probes and crossover.

## What a simulation actually does
When you press Run, SimCaste does five things, and the [[sim:console|console]] tells you about each one:
- **Mesh.** The air inside and around the enclosure is filled with millions of tiny tetrahedra (a [[mesh:quality|mesh]]). Small cells where the sound has to be resolved finely, bigger ones further out. The cabinet walls are the boundaries of this air.
- **Assemble.** The wave equation (the Helmholtz equation) is written down for every cell, giving one huge set of linked equations: one unknown per mesh point. Typical designs have 10,000 to 500,000 unknowns.
- **Solve, frequency by frequency.** For each frequency the equations are solved. The drivers push the air, the air pushes back on the cones (that is how the [[graph:z|impedance]] and [[graph:x|excursion]] come out), and the sound radiates away. SimCaste solves nearby frequencies in groups that share one expensive factorisation, which is many times faster than solving each one from scratch. If the speaker is mirror-symmetric, the equations also split into two or four smaller independent sets, with no loss of accuracy. SimCaste checks for this by itself, so there is nothing to set.
- **Far field.** From the field around the box, SimCaste calculates what you would hear at a distance in every direction: on-axis, polar plots, sound power. Room boundaries (floor, walls) from the [[setup:placement|placement]] are added here.
- **Store.** The results are saved in the project as a [[sim:runs|run]]. Because SimCaste stores what each driver does per volt (not just one curve), you can later change levels, delays, polarity and the [[act:crossover|crossover]] and every graph updates instantly, with no new simulation.

## The hybrid: 3D where it matters, fast where it doesn't
The full 3D FEM simulation is exact but its cost grows roughly with the **cube** of the top frequency: twice the frequency means about eight times the unknowns. So SimCaste is a hybrid. Up to the [[sweep:fem_fmax|3D FEM limit]] it solves the real 3D air; above that the [[panel:solvers|Solver]] you chose takes over (the baffled piston, the 1D box & line model, BEM radiation, or the transient solver for the whole cabinet), blended smoothly. The bass and midbass, where the enclosure, ports, lines and room dominate, get the full treatment; the treble, where the cones' own radiation dominates, is calculated in moments.

> A good default: the **Fast** solver with the 3D FEM limit at the suggested value (chosen automatically from the box type unless you changed it in Settings). For cabinet diffraction and the box's own resonances higher up, choose **Ports & lines** or **Transient** rather than raising the 3D FEM limit far: they cost much less. Watch the estimate either way.

## Choosing the settings
- **[[sweep:range|Start and end]].** Cover from about an octave below the lowest tuning (so you see the roll-off and [[graph:gd|group delay]]) to the top of what you care about. Subwoofers: maybe 10-300 Hz. Full-range: 20 Hz-20 kHz (the hybrid makes this cheap).
- **[[sweep:density|Points per octave]].** How finely the frequency axis is sampled. 12 is fine for smooth sealed and ported boxes; lightly damped quarter-wave lines and para-flex designs have sharp resonances and deserve 24.
- **[[mesh:quality|3D FEM mesh]].** Quick preview while you design, Standard for normal work, Fine or Very fine to confirm a design before you build it.
- **[[panel:solvers|Solver]].** Six configurations from All 3D FEM (slowest) to Instant (seconds); the lines under the drop-down say which method covers which frequencies.
- **More options.** [[eng:exterior|Outside air]], [[sweep:sphere|far-field sphere points]] (needed for sound power, directivity and the balloon), [[sweep:losses|boundary-layer losses]] (leave on: they damp ports and lines realistically), the [[sim:snaps|3D field frequencies]] (normally stored automatically) and [[eng:modes|Find the box's resonances]].
- **Suggested** puts back the range, 3D FEM limit and mesh SimCaste recommends for this design; **Full range** sets 20 Hz – 20 kHz.

## Reading the estimate
The [[sim:estimate|This simulation]] card measures the real mesh for your settings and predicts time and memory, tuned to your computer from earlier runs (separately for CPU and GPU). If the memory is beyond this computer, the Run button is blocked and the card says what to change, so you never wait minutes for a run that can't finish.

## CPU or GPU
Next to the Run button, **Use the GPU** runs the heavy step (the factorisation of each frequency group) on an NVIDIA graphics card. The results are identical; the speed is typically 5-100 times higher for that step. The switch is greyed out, with the reason in its tooltip, when there is no compatible card or the GPU component isn't installed. It is the same switch as in Settings ▸ Simulation. The [[eng:fdtd|transient solver]] uses the GPU whenever one is usable (an NVIDIA card, or the GPU of an Apple Silicon Mac), and all CPU cores otherwise. See [[sim:gpu]].

## While it runs
The [[sim:progress|progress bar]] shows the stage and the time left, and the [[sim:console|console]] lists each step as it happens. You can keep working in Design while a simulation runs. **Cancel** stops it; nothing from a canceled run is kept.

## After it finishes
The run appears in the [[sim:runs|Runs]] list and Analysis opens on it. From the Runs list you can **Analyze** any run again, **Compare** it with the others (overlaid in Analysis), **Rename** it or **Delete** it. Change the design and run again to build up a set of versions to compare, or use a [[sweep:param|parameter sweep]] to let SimCaste step one value for you.

## When something goes wrong
- **"Too big for this computer".** Lower the 3D FEM limit or choose a coarser 3D FEM mesh. The memory need grows very quickly with the top 3D frequency.
- **Very slow runs.** Check the estimate first; try the GPU, the Quick preview mesh, fewer points per octave or a faster solver while exploring.
- **Odd spikes at high frequency.** Often a mesh too coarse for that frequency: try Fine and compare the two runs.
- **A port or line shows no air speed.** It needs a probe: mark the opening in Design ▸ Setup (wizard boxes get them automatically).
""")
related("panel:simulate", "sim:console", "sim:runs", "sim:results", "sim:estimate", "sim:gpu", "sweep:fem_fmax",
        "sweep:range", "sweep:density", "mesh:quality", "sweep:param")

add("sim:console", "What the solver is doing right now: mesh size, assembly, each frequency group's time, refinements.",
    """
## What it shows
Every step of the simulation as it happens, with the clock time and the time since the start:
- **simulating '…'**: what is being solved (drivers, enclosure type).
- **mesh ready … tetrahedra, … vertices**: the size of the 3D FEM mesh and how long it took to build.
- **assembled the FEM system … unknowns**: the number of equations to solve. This number decides time and memory.
- **solver: NVIDIA GPU / CPU**: which hardware does the heavy step.
- **factorised at … Hz on the GPU in … s; solving N frequencies …**: one frequency group starting. The factorisation is the expensive step; the frequencies of the group then reuse it.
- **group … Hz done: GMRES 9/8/7/1/… iterations**: one group finished. Each number is how many quick refinement steps one frequency needed to reach full accuracy (better than one part in ten billion). Numbers up to about 30 are healthy; the 1 or 2 in the middle is the frequency closest to where the group was factorised.
- **hybrid mode**: a big factorisation that didn't fit on the graphics card, so part of it lives in RAM (slower, still correct).
- **sweep finished …** and **finished 'Run N'**: done, with the total time.

## Why you should care
It tells you the simulation is alive and how it is progressing, and it explains slow runs: a huge number of unknowns, the CPU instead of the GPU, or hybrid memory. Warnings and errors appear in color.
""")
related("sim:console", "panel:simulate", "sim:gpu", "sim:progress")

add("sim:runs", "Every finished simulation: open it in Analysis, Compare overlays it with the others.", """
## What a run is
A finished simulation stored in the project, together with a snapshot of the design as it was when you ran it. Old
runs therefore stay meaningful after you change the design, which is what makes comparisons possible.

## The buttons
- **Analyze ▸** opens the run in [[sim:results|Results]].
- **Compare** opens it in Analysis with every other run overlaid (switch on "overlays as differences" there to see exactly what changed).
- **Rename** gives it a meaningful name ("longer port", "Fine mesh").
- **Delete** removes it and its stored results (this can't be undone once the project is saved).

## Each row shows
The name, when it was made, the number of unknowns, how long it took, and whether it ran on the CPU or the GPU.

> Good habit: rename runs as you go. "Run 7" means nothing next week; "HTR 20 cm, Fine" does.
""")
related("sim:runs", "sim:results", "panel:simulate", "sweep:param")

add("sim:results", "The analysis of a run: 35+ graphs, cursors and tools, comparisons, live drive and crossover.", """
## What it is
The Analysis workspace. It shows one run, picked at the top left (or with
**Analyze** in the [[sim:runs|Runs]] list), in up to four graph tiles chosen from the catalog on the left.

@img analysis | Analysis: the run selector and graph catalog on the left, the graphs in the middle, display and drive settings on the right.

## What you can do here
- **Pick graphs** from the catalog: response, phase, group delay, spinorama, polar maps, impedance, excursion, port air speed, maximum SPL, impulse, waterfall and more. Every graph has its own explanation (click it, press F1).
- **Compare runs**: tick other runs under "Compare with"; "overlays as differences" shows exactly what changed.
- **Use the tools** on each graph: A|B cursors, peak finding, band statistics, a reference line, markers.
- **Hide a trace** by clicking its entry in a graph's legend: it disappears from every graph (a driver or port everywhere it appears, a compared run as a whole) and from the readouts and tools. Click the greyed entry to bring it back.
- **Change the drive live**: levels, delay, polarity and filters per driver, or the crossover. The graphs update instantly; no new simulation is needed because SimCaste stores what each driver does per volt.
- **Export** graphs, curves (FRD/ZMA for crossover tools) or a PDF report.

## Why you should care
This is where you decide whether the design is good: does the bass go deep enough, is the response smooth, does the port stay quiet at your level, does the cone stay within its limits?
""")
related("sim:results", "sim:runs", "graph:spl", "graph:z", "graph:x", "graph:port_v", "graph:maxspl")

add("act:analysis", "Analysis: the analysis of the finished runs (graphs, comparisons, live drive and crossover).", """
## Where it is now
Results is part of the Simulate workspace: the **Results** button at the top of Simulate, or **Analyze** on a run in
the Runs list. See [[sim:results]].
""")
add("act:simulate", "The Simulate workspace: set up and run the simulation, then analyze the runs.", """
## What it is
Everything after the design: the frequencies and mesh, the size estimate, Run (on the CPU or the GPU), the live
console, the list of runs and Analysis. See [[panel:simulate]].
""")
add("act:crossover", "The crossover editor: in Design, select Crossover in the project tree.", """
## Where it is now
The crossover is part of the design, like the enclosure and the drivers: select **Filters & crossover** in the project tree on
the left of the Design workspace and its editor opens in the main area (where the 3D model is). Setup's
**Next: Crossover** takes you there too. Templates (or **None**), filters, levels, delay and polarity are all set
there, and the result follows into Analysis.
""")
add("sim:gpu", "Run the solver's heavy step on an NVIDIA card: same results, often 5-100x faster. Switch: next to Run.")

