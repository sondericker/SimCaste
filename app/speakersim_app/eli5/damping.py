"""Teaching pages for box damping (wall lining and fibre fill): Design panel ▸ Box damping."""
from ..explain_kb import T, _t
from . import add, related

for key, title, plain, why in (
    ("damp:panel", "Box damping", "Soft material inside the cabinet (lining on the walls, fill in the air) that soaks "
     "up sound bouncing around inside.", "It tames the box's internal resonances: the sharp peaks and narrow notches."),
    ("damp:lining", "Lining", "A layer of foam or fibreglass glued to the inside walls.",
     "It absorbs the reflections between the walls that cause standing waves in the midrange."),
    ("damp:fill", "Fill", "Polyester fibre (poly-fill) packed into the box or the start of a line.",
     "It damps line and chamber resonances strongly and makes a sealed box act a little bigger."),
    ("damp:walls", "Cabinet walls", "How much the cabinet's own panels damp the sound inside.",
     "Real panels flex and absorb a little, so a real box rings far less than one with perfectly rigid walls."),
    ("damp:extent", "How much of the line", "How far from the closed end the line is stuffed.",
     "More fill = smoother response but less bass from the line's mouth."),
):
    if key not in T:
        _t(key, title, plain, why, "")

add("damp:panel", "Lining on the walls and fill in the air, as in a real cabinet: calms internal resonances. "
                  "Included in the 3D simulation.", """
Every cabinet has air inside that can ring. Sound from the back of the cone bounces between the walls, and at certain
frequencies the reflections line up into **standing waves**. Lines and chambers (transmission lines, para-flex,
bandpass) are built to resonate on purpose at their tuning, but they also have higher resonances you don't want. In
the simulation these show up as sharp peaks with deep, narrow notches next to them.

Real speaker builders tame them with soft, porous material. Sound moving through it rubs against millions of fibres
and turns into a tiny amount of heat. SimCaste offers the two classic treatments, plus the cabinet itself:

- **[[damp:walls|Cabinet walls]]**: how much the panels themselves damp the sound (on by default: typical MDF or
  plywood).
- **[[damp:lining|Lining]]**: foam or fibreglass on the inside walls. Good against midrange reflections between
  the walls.
- **[[damp:fill|Fill]]**: polyester fibre (poly-fill) packed into the air: the whole box, the sealed chamber of a
  bandpass, or the first part of a line.

## How SimCaste simulates it
- **Lining** is treated as a special wall: instead of reflecting everything, a lined wall reflects less, more so at
  higher frequencies, exactly as a porous layer of that thickness would. The mesh and the run time don't change.
- **Fill** turns the air in the filled part into a "lossy air": sound travels a bit slower there and fades as it
  goes. The material model is the Johnson-Champoux-Allard model for fibres, with the airflow resistance of
  polyester fibre measured by Garai and Pompoli (2005).

## What to expect
- Line and chamber peaks get lower and wider, and the narrow notches fill in.
- Fill in a sealed box lowers the resonance slightly (the box acts 5-10% bigger) and smooths it.
- Fill in a line or a ported box also takes away some of the output of the line's mouth or the port. That is the
  trade-off: smoother but a little less bass from the opening.
- Lining does little in the deep bass (the waves are much longer than the layer is thick); it works from the
  lower midrange up.

## Limits (be honest with yourself)
- Real fill varies a lot with the fibre and how it's packed, so treat the results as **the right trend**, not exact
  numbers. Measure the finished box.
- Very loose fill in the deep bass moves with the air; the model holds the fibres still, so it slightly
  overstates the damping there.
- The instant previews (wizard sliders and the crossover's box model) ignore damping. The 3D simulation includes it.

> **Try this:** run your design, set Fill to "packed medium", run again, and compare the two runs in Analyze
> results. Watch the narrow notches between 200 and 600 Hz.
""")
related("damp:panel", "damp:walls", "damp:lining", "damp:fill", "damp:extent", "guide:enclosures")

add("damp:walls", "How lossy the cabinet's panels are: rigid, braced, the board you build from (MDF, plywood, "
                  "poplar...) or thin.", """
## Why it matters
With perfectly rigid, airtight walls the only thing that damps an empty box's standing waves is the air rubbing
along the walls, which is tiny: a 16 L box rings at its first standing wave (about 700 Hz) with a Q of about 600,
which in a graph is a spike one or two points wide. Real cabinets ring far less. Their panels flex a little,
the joints and the driver gasket leak a little, and the wood absorbs a little of the sound that hits it.

## The choices
- **Rigid (ideal, no losses)**: the textbook box; only the air's own wall losses. Useful to see every resonance at
  its sharpest.
- **Thick, well braced (any board)**: heavy, braced panels (about 1.5 % of the sound hitting a wall is absorbed).
- **MDF (typical)** (default): about 3 %. The 16 L box above rings with a Q of about 90 at 700 Hz.
- **Thin or unbraced panels**: about 6 %.

## The board you build from
The other choices are common cabinet boards, each assumed 3/4 in (18-19 mm) thick with ordinary bracing:
- **HDF / hardboard**: about 2.5 %. Denser and stiffer than MDF.
- **Baltic birch plywood (void-free)**: about 2.5 %. All-birch plies, no voids: stiff and well sealed.
- **Hardwood plywood (oak, maple, walnut face)**: about 3 %. Like MDF; the core varies.
- **Marine plywood (okoume / meranti)**: about 3 %. Void-free but lighter than birch.
- **Poplar plywood (poplar core)**: about 3.5 %. Light and less stiff: the panels move more.
- **Softwood plywood (pine / fir sheathing)**: about 4 %. Core voids and rough faces leak a little.
- **Solid poplar (glued-up boards)**: about 3 %. Light, fairly stiff along the grain.
- **Solid hardwood (oak, maple, walnut)**: about 2.5 %. Heavy and stiff.
- **Particleboard / chipboard**: about 3.5 %. Heavy but weak: the panels flex.
- **OSB (oriented strand board)**: about 4.5 %. Voids and strands leak and buzz.

These are estimates scaled from MDF by each board's weight, stiffness and internal damping, not measurements: the
real loss depends more on thickness, bracing and how well the joints are glued and sealed than on the board. A
thinner board or a big unbraced panel moves towards **Thin or unbraced panels**; heavy bracing towards **Thick,
well braced**.

## How SimCaste simulates it
Each inside wall (not lined walls, not ports) absorbs that small share of the sound hitting it, in the 3D
simulation, the transient solver and the 1D box model alike. Lining and fill come on top. In the bass the same loss
acts like the small air leaks of a real box: with typical walls in a 16 L box, about the "QL = 7" that box calculators
assume.

> **Try this:** run a design once with Rigid and once with Typical and compare. The bass hardly moves; the narrow
> peaks above a few hundred Hz get lower and wider.
""")
related("damp:walls", "damp:panel", "damp:lining")

add("damp:lining", "Foam or fibreglass on the inside walls (ports left bare). Absorbs reflections from the lower "
                   "midrange up.", """
## What it is
A layer of porous material glued to the inside walls of the cabinet. SimCaste lines every inside wall and partition,
and keeps port tubes and slots bare (lined ports would get narrower and noisier).

## The choices
- **Acoustic foam, 1 in**: the usual thin foam. Mild: it mostly works above about 500 Hz.
- **Acoustic foam, 2 in**: twice as thick, so it reaches about an octave lower. The best general choice.
- **Fibreglass / mineral wool, 1 in**: denser; similar reach to 1 in foam, absorbs more at high frequencies.

The page shows how much of the sound hitting the lining it soaks up at 100 Hz, 300 Hz and 1 kHz.

## Why thickness matters
A porous layer absorbs best where the air moves fastest, about a quarter wavelength away from the wall. At 300 Hz a
quarter wavelength is 29 cm, much more than any lining, so thin linings do little in the bass. That's why lines and
chambers are also **filled**.
""")
related("damp:lining", "damp:panel", "damp:fill")

add("damp:fill", "Polyester fibre packed into the box or the start of a line: loose, medium or tight "
                 "(0.5 / 1 / 1.5 lb per cubic foot).", """
## What it is
Loose polyester fibre (poly-fill, pillow stuffing) packed into the air of the cabinet.

## Where SimCaste puts it
- **Sealed box**: the whole box.
- **Ported box**: the box, with the port kept clear. Ported boxes are usually lined only, or filled loosely,
  because fill also quietens the port.
- **Bandpass**: the sealed rear chamber; the ported front chamber stays open.
- **Transmission line and para-flex**: from the closed end of the line (behind the driver) toward the mouth; choose
  [[damp:extent|how much]] of the line. The short line in front of a para-flex cone stays open.

## Packing
- **Loose**: about 0.5 lb per cubic foot (8 kg/m³). Gentle.
- **Medium**: about 1 lb per cubic foot (16 kg/m³). The classic amount.
- **Tight**: about 1.5 lb per cubic foot (24 kg/m³). Strong damping, noticeably less output from a line's mouth.

Denser packing resists the airflow more (the resistance rises faster than the density), so tight fill damps much
more than loose fill.
""")
related("damp:fill", "damp:panel", "damp:extent", "damp:lining")

add("damp:extent", "How much of the line is stuffed, from the closed end: a third, a half or all of it.", """
## Why lines are stuffed from the closed end
The unwanted higher resonances of a line have their fastest air movement spread along the line, while the wanted
fundamental relies on the air near the mouth moving freely. Stuffing the closed-end part damps the unwanted
resonances most for the least loss of bass.

- **First third**: light touch; keeps most of the line's bass.
- **First half**: the usual starting point.
- **The whole line**: smoothest, but the mouth output and the bass reinforcement drop the most.
""")
related("damp:extent", "damp:fill", "damp:panel")

# bullets above are wrapped onto indented continuation lines for readability; the help markup wants one line each
import re as _re  # noqa: E402

from . import DEEP as _DEEP  # noqa: E402

for _k in ("damp:panel", "damp:walls", "damp:lining", "damp:fill", "damp:extent"):
    if _k in _DEEP:
        _DEEP[_k] = _re.sub(r"\n {2,}(?=\S)", " ", _DEEP[_k])
