"""Teaching pages for the simulation plan designer: the engines, the transient solver and its new methods, the plan
explorer and fidelity score, the smart seam and the Sound in motion view. Loaded after solvers.py, so its
panel:solvers page replaces the older one."""
from ..explain_kb import T, _t
from . import add, related

for key, title, plain, why in (
    ("eng:fem", "3D FEM", "The full 3D simulation: the air inside and around the cabinet, one frequency at a time.",
     "It is the reference every other engine is checked against."),
    ("eng:fdtd", "Transient solver", "Fires a short pulse from each cone and follows the sound through the whole "
     "cabinet and the air around it, in time.", "One run gives every frequency up to 20 kHz, with the cabinet's "
     "real shape, slots, ports, damping and 3D pictures."),
    ("eng:instant", "Instant", "No 3D at all: the box and its ports or lines as a 1D network, each cone as a piston.",
     "Answers in a second or two, like a classic box calculator but with the standing waves in ports and lines."),
    ("sim:explorer", "Plan explorer", "Every sensible plan for this design, by run time and fidelity.",
     "Shows what more time buys you, and picks the best plan for the time you have."),
    ("sim:fidelity", "Fidelity", "How completely a plan captures the physics that matters for this design (0-100).",
     "A quick way to compare plans without running them all."),
    ("sim:seam", "Smart seam", "Where the 3D and transient results are joined: the frequency where they agree best.",
     "A seamless join, and a built-in check that two independent methods agree."),
    ("graph:movie", "Sound in motion (3D)", "The transient solver's pulse moving through the air, frame by frame.",
     "You see the sound leave the cone, wrap round the cabinet, bounce off the edges and ring inside the box."),
):
    if key not in T:
        _t(key, title, plain, why, "")

add("panel:solvers", "The simulation plan: which engine covers which frequencies. Pick a tile, drag the hand-overs.", """
A loudspeaker simulation has two jobs: what the air does **inside** the box (ports, lines, chambers, standing
waves, damping) and how the sound gets **outside** to you (radiation, diffraction, directivity). No single method is
best at every frequency, so SimCaste chains engines: each covers the range where it is accurate and affordable, and
neighbours are blended where they meet.

## The plan diagram
Three lanes over the frequency range: **Sound outside**, **Inside the box** and **3D pictures** (where the pressure
field animation is available). Each coloured block is an engine; hover over it for what it does. The pink handles
are the hand-overs: drag them, or type the values below the diagram. Above the lanes, **smart seam** marks where the
[[sim:seam|3D and transient results are joined]].

## The configurations (tiles)
- **Instant**: no 3D: the [[eng:line|1D network]] and the [[eng:piston|baffled piston]]. A second or two.
- **Fast**: [[eng:fem|3D]] in the bass, then the baffled piston.
- **Ports & lines**: 3D, then the 1D network for ports and lines plus the piston.
- **Full detail**: 3D, the 1D network and [[eng:bem|BEM radiation]] from the cabinet shape.
- **Transient**: 3D in the bass, then the [[eng:fdtd|transient solver]] for the whole cabinet, up to the top or up
  to a frequency you choose (the piston above it).
- **All 3D**: 3D everywhere. The reference; very slow at high frequencies.

Each tile shows its best plan for your time budget: the estimated time on this computer and the
[[sim:fidelity|fidelity]]. **Recommended** marks the explorer's choice.

## Below the diagram
The bars show how well the plan covers each piece of physics for this design, and the big number is its fidelity.
**Engine settings ▸** has the 3D solver's options (outside air, wall losses, snapshots, box resonances) and the
transient solver's (window, cubes, resonance continuation, dispersion correction, damping, 3D fields, time movie).
""")
related("panel:solvers", "sim:explorer", "eng:fem", "eng:fdtd", "eng:line", "eng:bem", "eng:piston", "eng:instant",
        "sim:seam", "sim:fidelity", "eng:modes")

add("eng:fem", "The full 3D simulation: exact for everything the mesh resolves, slow at high frequencies.", """
The 3D finite-element method divides the air inside and around the cabinet into small tetrahedra and solves the
wave equation at each frequency, with the drivers' electrical and mechanical behaviour coupled in. Wall losses,
lining and fill are included. It is the reference the other engines are validated against.

Its cost grows steeply with frequency: the cells must be a fraction of a wavelength, so twice the frequency means
about eight times the cells. That is why the plan uses it in the bass and midrange and hands over above.
""")
related("eng:fem", "panel:solvers", "eng:exterior", "mesh:quality")

add("eng:fdtd", "Time-domain simulation of the whole cabinet on cubes, on an NVIDIA GPU or the CPU.", """
## How it works
The cabinet and the air around it become millions of small cubes (2 mm for 18 kHz). Each cone gives one short
push; the solver steps the pressure and air velocity forward in time, a few million times per second of sound, and
records what arrives at the listening positions and at a closed surface around the cabinet. A Fourier transform
turns that one run into every frequency at once, and the surface gives the far field in every direction.

Because it simulates the real geometry, it includes what the faster engines leave out: the box's standing waves,
ports and lines, slots in panels, drivers behind panels, edge diffraction from the real cabinet shape, and the
damping material. It also produces **3D pressure fields** for the animation and a **time movie**
([[graph:movie|Sound in motion]]).

## Three refinements developed for SimCaste
- **Resonance continuation.** A run must end, so the solver fades the recorded sound out with an exponential window.
  That fade is exactly the same as looking at the response a little off the real frequency axis, which smears
  resonances. SimCaste applies three windows to the same run and fits each frequency with the curve one resonance
  makes, which it continues back onto the real axis. Sharp resonances return without a longer run: against the full
  3D solver the cone-load error drops from 17 % to 5 % (median), and a 10 ms run beats the old 15 ms one.
- **Dispersion correction.** On a grid of cubes, high frequencies travel very slightly slower than in air. The
  transform is evaluated at the frequency the grid actually uses for each wavelength, so high-frequency features land
  where they belong (about 0.5 % at the top).
- **Porous damping in the time domain.** Lining and fill become cubes of a lossy fluid whose density, flow
  resistance and stiffness are fitted to the same porous model the 3D solver uses, over the transient band. Fill
  agrees with the 3D solver to 0.16 dB (median); a lining test against a fully meshed foam layer is the most
  faithful of all models.

## Settings (Engine settings ▸ Transient solver)
- **Window**: how long each pulse is followed (Fast 10 ms, Standard 15 ms, Sharp 30 ms). With continuation on, Fast
  is usually enough.
- **Cubes**: automatic gives 9.5 cubes per wavelength at the top; Draft is about 3x faster, Fine about 2.5x slower.
- **Transient up to**: stop the transient solver below the top and use the piston above it; 6 kHz instead of
  20 kHz is about 15x faster.

## Where it runs
On an NVIDIA GPU it covers a bookshelf speaker to 18 kHz in about 4 minutes. Without one (every Mac, PCs without
NVIDIA) it runs on all CPU cores with compiled kernels, about 5-10x slower than a GPU: practical up to a few kHz. The
plan explorer estimates the time for this computer, fades plans that would take too long, and you can still choose
them. Compression drivers are not supported yet.
""")
related("eng:fdtd", "panel:solvers", "sim:explorer", "sim:seam", "graph:movie", "graph:field", "damp:panel")

add("eng:instant", "1D network plus baffled piston over the whole range: a second or two, no 3D.", """
Instant skips the 3D simulation entirely. The box, ports and lines become a network of one-dimensional ducts with
wall losses and fill (the [[eng:line|1D network]]), and each cone radiates as a [[eng:piston|piston on its baffle]].
It is the classic box-calculator approach with one difference: the ducts are real transmission lines, so pipe
resonances in ports and standing waves along lines are in the result.

Use it while sketching a design, then run a 3D plan for the real answer. Wizard designs only (it must know the
chambers and ports).
""")
related("eng:instant", "panel:solvers", "eng:line", "eng:piston")

add("sim:explorer", "Every plan by run time and fidelity; drag the budget line, click a dot to use that plan.", """
## Reading the chart
Each dot is one plan: a configuration with particular hand-over frequencies (for the transient solver also its top
frequency and window). Left to right is the estimated run time **on this computer** (logarithmic: each step is
several times longer), bottom to top the [[sim:fidelity|fidelity]]. Colours match the configuration tiles.

The **dashed line** joins the best plans: for each amount of time, nothing beats them. Plans below the line are
dominated: another plan is both faster and more faithful. The **ring** is your current plan, the **star** the
recommendation. Faded dots would take too long or need too much memory here; you can still choose them.

## The budget
Drag the dotted pink line to the longest you are willing to wait. The recommendation is the most faithful plan
within it (a point of fidelity is not worth doubling the time). **Use the recommended plan** applies it; clicking
any dot applies that plan.

## Where the times come from
The 3D solver's time is scaled from the mesh measured for this design; the transient solver's from its cube count
and steps. Both learn from your finished runs, so the estimates sharpen as you use SimCaste.
""")
related("sim:explorer", "sim:fidelity", "panel:solvers", "eng:fdtd", "sim:estimate")

add("sim:fidelity", "How completely a plan captures the physics that matters for this design (0-100).", """
The fidelity score weighs seven pieces of physics by how much they matter for **this** design and **where** in the
frequency range they matter:

- **Box resonances** (up to a few kHz), **Ports & lines** (only when the design has them), **Cabinet shape & edges**
  (baffle step and diffraction, from the midrange up), **Slots & odd shapes** (imported CAD and drivers behind
  panels), **Damping material** (only when there is lining or fill), **Directivity** (above about 1 kHz) and **3D
  pictures**.

Each engine has a quality for each of them, taken from SimCaste's validation runs (for example the transient solver
is within a few tenths of a dB of the 3D solver on box and port behaviour, the baffled piston knows nothing about the
inside of the box). The score is the weighted average over the frequency range: 100 = everything as the full 3D
solver would see it.

It ranks plans; it is not a promise of a particular error in dB.
""")
related("sim:fidelity", "sim:explorer", "panel:solvers")

add("sim:seam", "The 3D and transient results are joined where they agree best, and the agreement is reported.", """
The transient solver produces every frequency of its band from one run, so it can start well below the 3D hand-over
at no extra cost. Between the hand-over divided by 1.5 and the hand-over, both engines have answers. SimCaste
compares them (on-axis level and cone loading) and places the join where they agree best, blending over about a
sixth of an octave either side.

The run log reports the agreement, for example "agree best at 268 Hz (0.38 dB there, 0.37 dB median over the
overlap)". Two completely different methods agreeing that closely is a strong check on both. A large number points
at a problem worth a look (a very coarse mesh, or a resonance right at the hand-over).
""")
related("sim:seam", "eng:fdtd", "panel:solvers")

add("graph:movie", "The pulse from each driver moving through the air: play it, scrub it, move the plane.", """
The transient solver works in time, so it can show what the frequency graphs cannot: the sound itself travelling.
Each driver's cone makes one short push; the movie shows the pressure on a section plane from the moment the cone
moves until the sound has left the cabinet behind.

## What to look for
- The wavefront leaving the cone, and the **edge diffraction**: a second, weaker wave starting at each cabinet edge
  as the main wave passes it (the cause of the baffle-step ripple).
- Sound wrapping round to the sides and back at low frequencies, beaming forward at high ones.
- Inside the box, the back wave bouncing between the walls (box resonances) and leaking out of a port or slot.
- With damping, how quickly the inside goes quiet.

## Controls
**Driver** picks whose pulse to watch, **Plane** and the slider place the section, **Time** scrubs (the label says
how far sound has travelled), Play/Pause and speed. Colours use a square-root scale so faint reflections stay visible
next to the strong wave at the cone; pink and blue are compression and suction, black is the undisturbed air.

Switch it on in Simulate ▸ Engine settings ▸ Transient solver ▸ Time movie (on by default).
""")
related("graph:movie", "eng:fdtd", "graph:field")

# bullets above are wrapped onto indented continuation lines for readability; the help markup wants one line each
import re as _re  # noqa: E402

from . import DEEP as _DEEP  # noqa: E402

for _k in ("panel:solvers", "eng:fem", "eng:fdtd", "eng:instant", "sim:explorer", "sim:fidelity", "sim:seam",
           "graph:movie"):
    if _k in _DEEP:
        _DEEP[_k] = _re.sub(r"\n {2,}(?=\S)", " ", _DEEP[_k])
