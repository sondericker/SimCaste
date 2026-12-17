"""Teaching pages for the solver engines (outside air, 1D network, BEM, piston, box resonances). The panel:solvers page itself lives in engines.py."""
from ..explain_kb import T, _t
from . import add, img, related

for key, title, plain, why in (
    ("panel:solvers", "Solvers", "Which calculation covers which frequencies: the full 3D FEM simulation where the box "
     "matters, faster solvers above it.", "It is the biggest lever on run time and on what the results include."),
    ("eng:exterior", "Outside air", "How the 3D model ends: what happens to sound leaving the ball of air around the "
     "box.", "The exact boundary lets that ball hug the cabinet, so there is less air to calculate."),
    ("eng:line", "1D box & line model", "The inside of the box as a network of tubes and chambers, above the 3D "
     "range.", "It keeps ports, lines and the box's front-to-back resonance in the results above the 3D FEM range."),
    ("eng:bem", "BEM radiation", "The sound radiated by the real cabinet shape, calculated on its outside surface.",
     "Every face, edge and corner shapes the response and the directivity, not just the front baffle."),
    ("eng:piston", "Baffled piston", "Each cone as a flat piston on its baffle, with sound bending around the "
     "baffle's edges.", "Covers the highest frequencies in seconds."),
    ("eng:modes", "Box resonances", "The box's own resonances, found directly from the 3D model.",
     "Shows exactly where a box rings, how sharply, and what the standing wave looks like."),
    ("graph:modes", "Box resonances (3D)", "The box's own resonances and the shape of each one.",
     "Tells you which resonance causes a peak or a notch, and where damping or a brace would help."),
):
    if key not in T:
        _t(key, title, plain, why, "")

add("eng:exterior", "How the 3D model ends. Automatic = the exact boundary: the least air to calculate, fastest.", """
The 3D simulation calculates the air inside the box and a ball of air around it. Sound leaving that ball must not
bounce back, and how that is done decides how big the ball has to be.

- **Automatic**: the exact boundary. It is the fastest and most accurate choice for every example SimCaste ships
  with.
- **Exact boundary (BEM)**: outside the ball the sound is described exactly as outgoing spherical waves, the same
  answer a boundary-element model of the outside air gives on a sphere. So the ball can hug the cabinet (5 cm of
  clearance): 25-45 % fewer unknowns than the absorbing sphere, and faster.
- **Absorbing sphere**: the classic approach. The edge of a larger ball (0.3 m clearance) absorbs outgoing sound
  approximately. Kept for comparison.
- **PML layer**: a "perfectly matched layer" around a tighter ball soaks up the outgoing sound like an anechoic
  wedge. Useful as a cross-check; it pays off only when the 3D FEM range goes high (above about 1 kHz).

All three give the same results within a fraction of a dB; they differ in speed.

## Air around the cabinet (the size of the simulated air)
Below **Outside air** you can set how much air the 3D model keeps around the cabinet: the clearance from the
cabinet's outermost corner to the edge of the ball. **Automatic** picks it for the treatment: 5 cm for the exact
boundary, 30 cm for the absorbing sphere, a small gap plus the layer for PML. The note below the field shows the
automatic value and how big the ball is for this design.

- With the **exact boundary**, a bigger ball changes nothing in the results; it only adds unknowns and time.
- With the **absorbing sphere**, a bigger ball is more accurate (the boundary is only approximate, and it gets
  better further away), at the cost of time and memory.
- Set it larger when you want to look at the 3D pressure field further out from the cabinet.

It applies to the 3D FEM solver only; the transient solver sizes its own grid around the cabinet.
""")
related("eng:exterior", "panel:solvers", "sweep:fem_fmax", "guide:fem")

add("eng:line", "Ports, lines and chambers above the 3D FEM range, as a network of tubes. Instant.", """
## What it is
Above the 3D FEM range, the inside of the box becomes a network of tubes and chambers: the chamber, the port, the
folds of a transmission line, the two lines of a para-flex. Sound travels along each tube as a plane wave. The
cross-sections come from your actual design, and damping (lining and fill) is included the same way the 3D model
includes it.

## What it gives you
- The load the box puts on each cone (so excursion and impedance stay right).
- The sound coming out of every port and line mouth, including the port's own pipe resonances.
- The front-to-back standing wave of a chamber, and port air speed and line pressure for the probe graphs.

## Limits
It knows nothing about standing waves **across** a chamber (width or height); those need the 3D model. For short,
wide lines (many para-flex designs) the plane-wave picture is approximate: the automatic 3D FEM range keeps those in 3D
up to 500 Hz.

For bandpass and para-flex designs it is always on: the driver sits inside the box, so above the 3D FEM range all sound
leaves through the port or mouth.
""")
related("eng:line", "panel:solvers", "damp:panel", "graph:port_v")

add("eng:bem", "The sound radiated by the real cabinet shape (every face and edge). Slower; up to the limit shown.", """
## What it is
The boundary element method (BEM) calculates the sound outside the cabinet from its outside surface only: the walls
(rigid), the cone fronts and the port / line mouths (moving). It solves the exact wave equation of the outside air, so
diffraction from every face, edge and corner, the interaction between cones and ports, and the directivity come out
of the physics.

## Compared with the baffled piston
The baffled piston knows only the front baffle's outline. BEM sees the whole box: side and back panels, depth, the
real position of a rear port. It matters most for narrow or deep cabinets, rear ports and directivity.

## Imported cabinets
BEM also works for an imported model (STEP, IGES, STL or a volume mesh) when its outside is a simple convex shape:
boxes, wedges, sloped or bevelled sides. SimCaste checks this while it measures the mesh, and says so if a step, a
horn, a handle or feet stand out, or if a driver isn't mounted in an outside panel. Ports of imported cabinets are
closed above the 3D FEM range, with BEM as with the baffled piston: only wizard designs have the 1D box & line model
that knows what comes out of a port there.

## Cost and limit
The surface is divided into small triangles, about 7 per wavelength, so the work grows quickly with frequency. Each
cabinet therefore has a top frequency (shown under the Solver drop-down); above it the baffled piston takes over. Expect a few
seconds per frequency near the top.
""")
related("eng:bem", "panel:solvers", "eng:piston", "graph:hmap")

add("eng:piston", "Each cone as a piston on its baffle with edge diffraction: the top of the range in seconds.", """
Each cone is treated as a flat circular piston in its baffle. Its beaming (narrowing directivity at high
frequencies) is exact for a piston, and sound bending around the baffle's edges adds the baffle step and the familiar
diffraction ripple. With the 1D model on, port and mouth output is added the same way.

It covers everything up to Stop.

It ignores the cabinet's other faces and anything inside the box, which matter mostly at lower frequencies where the
3D model, the 1D model or the BEM are in charge.
""")
related("eng:piston", "panel:solvers", "eng:bem")

add("eng:modes", "The box's own resonances from the 3D model: frequency, Q and a picture of each.", """
## What it is
Every box has frequencies at which its air rings by itself: standing waves across the width, height and depth,
along a line, in a port. SimCaste finds them directly from the 3D model (an eigenvalue calculation), together with how
sharp each one is (its Q) and the shape of its standing wave.

## Why it helps
A peak or notch in the response is often one of these resonances. The **[[graph:modes|Box resonances]]** graph in
Analysis shows each one in 3D, so you can see where it lives: that is where damping material or a brace does
the most good.

## Good to know
- It looks up to the top of the 3D FEM range (or the value you set), lowest first.
- It costs roughly as much as a few extra frequency groups of the sweep.
- Q tells you how long it rings: above 50 it rings for a long time, below 10 it is well damped. Lining and fill
  lower the Q.
""")
related("eng:modes", "graph:modes", "damp:panel", "panel:solvers")

add("graph:modes", "The box's resonances in 3D: pick one to see its standing wave (pink and blue = high pressure).", """
@img graph_modes | A box resonance on a section plane: pink and blue are opposite pressures, black is a node.

## How to read it
Pick a resonance at the top. The section plane shows its pressure pattern, animated as it rings: pink and blue are
compression and suction half a cycle apart, black bands are pressure nodes. Move the plane through the box with the
slider and choose the side, top or front view.

The label tells you the frequency, the Q (how sharply it rings) and, for chamber modes, which way the standing wave
runs ("across the height", "across the width and depth").

## Using it
- Match a peak or notch in the SPL graph to a resonance at the same frequency.
- Damping material works best where the color is strongest (high pressure for absorbent on the walls, high air
  speed between the pressure maxima for fill).
- A brace or a different box proportion moves the resonances; compare runs to see them move.

Switch it on in Simulation ▸ More options ▸ Find the box's resonances.
""")
related("graph:modes", "eng:modes", "graph:field", "damp:panel", "graph:spl")

# bullets above are wrapped onto indented continuation lines for readability; the help markup wants one line each
import re as _re  # noqa: E402

from . import DEEP as _DEEP  # noqa: E402

for _k in ("eng:exterior", "eng:line", "eng:bem", "eng:piston", "eng:modes", "graph:modes"):
    if _k in _DEEP:
        _DEEP[_k] = _re.sub(r"\n {2,}(?=\S)", " ", _DEEP[_k])
