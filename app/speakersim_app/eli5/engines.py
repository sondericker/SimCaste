"""Teaching pages for the solver configurations: the engines, the transient solver and its methods, the smart seam
and the Sound in motion view. Loaded after solvers.py, so its panel:solvers page replaces the older one."""
from ..explain_kb import T, _t
from . import add, related

for key, title, plain, why in (
    ("eng:fem", "3D FEM", "The full 3D FEM simulation: the air inside and around the cabinet, one frequency at a time.",
     "It is the reference every other engine is checked against."),
    ("eng:fdtd", "Transient solver", "Fires a short pulse from each driver and follows the sound through the whole "
     "cabinet and the air around it, in time.", "One run gives every frequency up to 20 kHz, with the cabinet's "
     "real shape, slots, ports, damping and 3D pictures."),
    ("eng:instant", "Instant", "No 3D at all: the box and its ports or lines as a 1D network, each cone as a piston.",
     "Answers in a second or two, like a classic box calculator but with the standing waves in ports and lines."),
    ("sim:seam", "Smart seam", "Where the 3D and transient results are joined: the frequency where they agree best.",
     "A seamless join, and a built-in check that two independent methods agree."),
    ("graph:movie", "Sound in motion (3D)", "The transient solver's pulse moving through the air, frame by frame.",
     "You see the sound leave the cone, wrap round the cabinet, bounce off the edges and ring inside the box."),
):
    if key not in T:
        _t(key, title, plain, why, "")

add("panel:solvers", "Six solver configurations, from the slowest and most complete to the fastest.", """
A loudspeaker simulation has two jobs: what the air does **inside** the box (ports, lines, chambers, standing
waves, damping) and how the sound gets **outside** to you (radiation, diffraction, directivity). No single method is
best at every frequency, so each configuration uses the full [[eng:fem|3D FEM simulation]] up to the **3D FEM limit** and a
faster method above it, blended where they meet. You only pick the configuration; SimCaste sets the rest.

## The six configurations (slowest to fastest)
- **All 3D FEM**: 3D FEM everywhere. The most exact, very slow at high frequencies. Good for subwoofers.
- **Transient**: 3D FEM in the bass, then the [[eng:fdtd|transient solver]] (a 3D time-domain model, so it sees horns, plugs and covers) for the whole cabinet up to Stop: box resonances, ports, slots, diffraction and damping, plus 3D pictures and the [[graph:movie|Sound in motion]] movie. Minutes on a GPU (NVIDIA, or an Apple Silicon Mac's), much longer on a CPU alone.
- **Full detail**: 3D FEM, then the [[eng:line|1D network]] inside the box and [[eng:bem|BEM radiation]] from the cabinet shape.
- **Ports & lines**: 3D FEM, then the 1D network for ports and lines plus the [[eng:piston|baffled piston]].
- **Fast**: 3D FEM, then the baffled piston. The everyday choice.
- **Instant**: no 3D FEM: the 1D network and the baffled piston. A second or two.

Under the drop-down, the dots show the speed (more pink = faster) and the lines below say which method covers which
frequencies for this design. **More options** has the 3D FEM solver's details (outside air, wall losses, snapshots, box
resonances). Bandpass and para-flex designs always use the 1D network above the 3D FEM limit (the driver is inside the
box, so all sound leaves through the port or mouth).

## Which one?
Start with **Fast**. Use **Ports & lines** for ported boxes, lines and para-flex designs, **Transient** when you want
the whole cabinet right up to the treble (and the 3D pictures and movie there), **All 3D FEM** for subwoofers and short
ranges, **Instant** while sketching.

## Peaks and dips above the 3D FEM limit
With **Ports & lines**, **Full detail** or **Transient** you may see narrow dip-and-peak pairs, for example around
500 Hz and 1 kHz. They are real: a port is also a pipe with its own resonances (at about 343 / (2 × port length) Hz
and multiples), and a box has front-to-back standing waves. A full 3D FEM check on a ported example shows the same peaks
within 1-2 dB. Lining and fill ([[damp:panel|Box damping]]) tame them, in the box and in the simulation. **Fast**
does not show them because it ignores the inside of the box above the 3D FEM limit.

> **Try this:** run once with Fast, once with Ports & lines, and compare the runs. Where they differ, the inside of
> the box is at work.
""")
related("panel:solvers", "sweep:fem_fmax", "eng:fem", "eng:fdtd", "eng:line", "eng:bem", "eng:piston", "eng:instant", "sim:seam",
        "eng:modes")

add("eng:fem", "The full 3D FEM simulation: exact for everything the mesh resolves, slow at high frequencies.", """
The 3D finite-element method divides the air inside and around the cabinet into small tetrahedra and solves the
wave equation at each frequency, with the drivers' electrical and mechanical behaviour coupled in. Wall losses,
lining and fill are included. It is the reference the other engines are validated against.

Its cost grows steeply with frequency: the cells must be a fraction of a wavelength, so twice the frequency means
about eight times the cells. That is why the configurations use it in the bass and midrange, up to the 3D FEM limit, and hand over above.
""")
related("eng:fem", "panel:solvers", "eng:exterior", "mesh:quality")

add("eng:fdtd", "Time-domain simulation of the whole cabinet on cubes, on the GPU (NVIDIA or Apple Silicon) or the CPU.", """
## How it works
The cabinet and the air around it become millions of small cubes (2 mm for 18 kHz). Each cone gives one short
push; the solver steps the pressure and air velocity forward in time, about 300,000 times per second of sound, and
records what arrives at the listening positions and at a closed surface around the cabinet. A Fourier transform
turns that one run into every frequency at once, and the surface gives the far field in every direction.

Because it simulates the real geometry, it includes what the faster engines leave out: the box's standing waves,
ports and lines, slots in panels, drivers behind panels, edge diffraction from the real cabinet shape, and the
damping material. It also produces **3D pressure fields** for the animation and a **time movie**
([[graph:movie|Sound in motion]]).

## Five refinements developed for SimCaste
- **Resonance continuation.** A run must end, so the solver fades the recorded sound out with an exponential window.
  That fade is exactly the same as looking at the response a little off the real frequency axis, which smears
  resonances. SimCaste applies three windows to the same run and fits each frequency with the curve one resonance
  makes, which it continues back onto the real axis. Sharp resonances return without a longer run: against the full
  3D FEM solver the cone-load error drops from 17 % to 5 % (median), and a 10 ms run beats the old 15 ms one.
- **Dispersion correction.** On a grid of cubes, high frequencies travel very slightly slower than in air. The
  transform is evaluated at the frequency the grid actually uses for each wavelength, so high-frequency features land
  where they belong (about 0.5 % at the top).
- **Porous damping in the time domain.** Lining and fill become cubes of a lossy fluid whose density, flow
  resistance and stiffness are fitted to the same porous model the 3D FEM solver uses, over the transient band. Fill
  agrees with the 3D FEM solver to 0.16 dB (median). Against a reference with the foam layer fully meshed, the
  transient solver's lining came closest of all the models.
- **Wall losses.** Real walls drag on the air in a thin layer (viscosity and heat exchange), which damps every box
  resonance a little. The 3D FEM solver includes it; the grid of cubes does not, so continuing a resonance all the way
  back would make an empty box ring as if its walls were perfectly lossless: a spike of 20 dB or more at one
  frequency. The continuation therefore stops at the damping the walls give (worked out from the box's inside volume
  and wall area), plus the damping of the [[damp:walls|cabinet walls]] you chose, which matches the 3D FEM solver's
  box resonances (a 16 L box at 700 Hz: Q about 630 with rigid walls, about 90 with typical ones). Around a sharp
  resonance the same fits also give extra frequency points for free, so the graph shows its real shape instead
  of one spiky point.
- **One set of resonances per run.** Everything one driver's pulse produces (the load on its cone, the sound in every
  direction, the probes) rings with the same resonances. SimCaste finds each resonance on the cone's load, where it
  shows most clearly, and uses it for every other result. Fitted separately, a resonance that shows only weakly in
  the far field lands in a slightly different place, and the response spikes where cone movement and radiation
  disagree.

Its settings are automatic: 9.5 cubes per wavelength at Stop, a 15 ms window, damping, 3D fields and the time movie
all on. To make it faster, lower Stop.

## Where it runs
On an NVIDIA GPU it covers a bookshelf speaker to 18 kHz in about 4 minutes. On a Mac with Apple Silicon (M1 or
newer) it runs on the Mac's own GPU (Metal), about 3-4x faster than its CPU cores; the bigger the chip (Pro, Max,
Ultra), the faster. Without a usable GPU it runs on all CPU cores with compiled kernels, about 10x slower than an
NVIDIA GPU: practical up to a few kHz. This simulation shows the estimated time for this computer before you run.

## Compression drivers and horns
A [[param:kind|compression driver]] is simulated as it is in the 3D FEM solver: a source at its throat with the air's
own resistance (rho c) behind it, scaled by its plane-wave-tube sensitivity. In its own pulse it pushes sound into
the horn; in the other drivers' pulses it soaks up the sound that comes back down the horn, as a real driver's
diaphragm and phase plug do. The horn's own resonances are found on the throat the way a cone driver's are found on
the cone. The cubes turn a smooth horn flare into small steps, which is accurate as long as the cubes are much
smaller than the wavelength, as the automatic 9.5 cubes per wavelength at Stop keeps them.
""")
related("eng:fdtd", "panel:solvers", "sim:seam", "graph:movie", "graph:field", "damp:panel")

add("eng:instant", "1D network plus baffled piston over the whole range: a second or two, no 3D.", """
Instant skips the 3D simulation entirely. The box, ports and lines become a network of one-dimensional ducts with
wall losses and fill (the [[eng:line|1D network]]), and each cone radiates as a [[eng:piston|piston on its baffle]].
It is the classic box-calculator approach with one difference: the ducts are real transmission lines, so pipe
resonances in ports and standing waves along lines are in the result.

Use it while sketching a design, then run one of the 3D configurations (Fast or slower) for the real answer. Wizard designs only (it must know the
chambers and ports).
""")
related("eng:instant", "panel:solvers", "eng:line", "eng:piston")

add("sim:seam", "The 3D and transient results are joined where they agree best, and the agreement is reported.", """
The transient solver produces every frequency of its band from one run, so it can start well below the 3D FEM limit
at no extra cost. Between the 3D FEM limit divided by 1.5 and the 3D FEM limit, both engines have answers. SimCaste
compares them (on-axis level and cone loading) and places the join where they agree best, blending over about a
sixth of an octave either side.

The [[sim:console|console]] reports the agreement, for example "agree best at 268 Hz (0.38 dB there, 0.37 dB median over the
overlap)". Two completely different methods agreeing that closely is a strong check on both. A large number points
at a problem worth a look (a very coarse mesh, or a resonance right at the 3D FEM limit).
""")
related("sim:seam", "eng:fdtd", "panel:solvers")

add("graph:movie", "The pulse from each driver moving through the air: play it, scrub it, move the plane.", """
The transient solver works in time, so it can show what the frequency graphs cannot: the sound itself travelling.
Each driver's cone makes one short push; the movie shows the pressure on a section plane from the moment the cone
moves until the sound has left the cabinet behind (closely spaced frames), and then on through the next 15 ms or so
while the box rings and the sound settles (frames further apart; the time label always shows the real time).

## What to look for
- The wavefront leaving the cone, and the **edge diffraction**: a second, weaker wave starting at each cabinet edge
  as the main wave passes it (the cause of the baffle-step ripple).
- Sound wrapping round to the sides and back at low frequencies, beaming forward at high ones.
- Inside the box, the back wave bouncing between the walls (box resonances) and leaking out of a port or slot.
- With damping, how quickly the inside goes quiet.

## Controls
**Driver** picks whose pulse to watch, **Plane** and the slider place the section, **Time** scrubs (the label says
how far sound has travelled), Play/Pause and speed. Colours are compressed so faint reflections stay visible next to
the strong wave at the cone; pink and blue are compression and suction, black is the undisturbed air. The movie
shows sound up to the frequency its frame can draw (shown top right).

Every run with the Transient configuration makes it.
""")
related("graph:movie", "eng:fdtd", "graph:field")

# bullets above are wrapped onto indented continuation lines for readability; the help markup wants one line each
import re as _re  # noqa: E402

from . import DEEP as _DEEP  # noqa: E402

for _k in ("panel:solvers", "eng:fem", "eng:fdtd", "eng:instant", "sim:seam", "graph:movie"):
    if _k in _DEEP:
        _DEEP[_k] = _re.sub(r"\n {2,}(?=\S)", " ", _DEEP[_k])
