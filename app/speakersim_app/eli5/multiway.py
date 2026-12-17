"""Multi-driver boxes, 2-way crossovers, wiring, baffle layout, port position and the hybrid solver cut-over."""
from ..explain_kb import T, _t
from . import add, related

NEW = [
    ("wiz:n_woofers", "Number of woofers", "How many identical woofers share the box: one to eight, working together."),
    ("wiz:tweeter", "Tweeter", "A small driver for the high notes, so the woofers only have to play the low ones (a 2-way speaker)."),
    ("wiz:woofer_wiring", "Woofer wiring", "How several woofers connect to the amplifier: side by side (parallel) or one after the other (series)."),
    ("wiz:xo_freq", "Crossover frequency", "The pitch where the woofers hand the sound over to the tweeter."),
    ("wiz:xo_type", "Crossover filter", "How steeply each driver is turned down past the crossover point."),
    ("wiz:tweeter_level_db", "Tweeter level", "Turns the tweeter up or down so it is as loud as the woofers."),
    ("wiz:tweeter_polarity", "Tweeter polarity", "Swaps the tweeter's + and - wires, so its cone moves the other way."),
    ("wiz:faces", "Driver panels", "Which side of the box each driver is mounted on. The box grows to fit them all."),
    ("wiz:layout", "Baffle layout", "Where each driver and the port sit on the front of the box. Drag them to move them."),
    ("wiz:port_face", "Port position", "Whether the round port opens on the front (baffle) or on the back panel."),
    ("xo:crossover", "Crossover", "Splits the music into a low part for the woofers and a high part for the tweeter."),
    ("xo:drivers", "Channel drivers", "Which drivers belong to this crossover channel."),
    ("xo:wiring", "Channel wiring", "How the drivers in one channel connect: parallel or series."),
    ("sweep:fem_fmax", "3D FEM limit", "The highest frequency the full 3D FEM simulation covers. A faster method, set by the Solver choice, takes over above it."),
]
for key, title, plain in NEW:
    if key not in T:
        _t(key, title, plain, "", "")

PAGES = {
    "wiz:n_woofers": ("One to eight identical woofers in the same enclosure.", """
## In plain words
Two woofers move twice the air of one. That gives about **6 dB more output** at the same cone travel, or the same loudness with half the excursion each. Four give about 12 dB more: the way to a really big subwoofer.

## No woofer at all
In a **sealed** enclosure you can pick **× 0 (no woofer)** and add a tweeter or a compression driver: a high-frequency **top** (a horn tweeter on its own, for use above a separate bass or mid speaker). The box is then only as big as the drivers and their horn need, the crossover slider becomes the driver's **high-pass** (it protects the driver), and the project gets a single high channel. Ported and passive-radiator boxes need a woofer to work, so the option is off for them.

## What the wizard does
- It **scales the box volume** (and the port area) with the count: each woofer needs the same amount of air behind it as it would alone, so the bass shape stays the same.
- Two woofers sit one above the other (or around the tweeter in the **MTM** arrangement). Three or four woofers in a subwoofer (no tweeter) sit **two abreast**, so the box stays a sensible shape.
- On the Tune step you choose the **wiring** (parallel or series), which sets the impedance the amplifier sees.

## Tip
Use two identical woofers. Mixing different models in one box makes them fight each other.
"""),
    "wiz:tweeter": ("Click a tweeter in the driver list to add it (2-way). Remove takes it out again.", """
## How to add one
Tweeters are in the same driver list as the woofers (the **Type** column says *Tweeter*; the list filter can show just the tweeters). In a **sealed** or **ported** box, **click a tweeter** to put it in the box, just as you click a woofer to choose it. The *Drivers in this box* card shows what's in the box. **Remove** takes the tweeter out again.

## In plain words
Big cones are good at bass but bad at high notes: they get **beamy** (the sound narrows to a torch-beam straight ahead) and their response gets ragged. A small dome tweeter plays the high notes much more cleanly and spreads them widely.

## What changes when you add one
- The Tune step gets **crossover** controls: frequency, filter type, tweeter level and polarity.
- The prediction shows the woofer and tweeter parts and their sum up to 20 kHz.
- The tweeter is sealed at the back (it does not use the box air), so the box size doesn't change.
- The project you create has a **Low** and a **High** crossover channel, ready for the Analysis view.

## Placeholders
Entries marked *(placeholder)* use typical values for a 1" dome, not a real product. Use them to explore, then pick a real tweeter with datasheet data before you build.
"""),
    "wiz:woofer_wiring": ("Parallel halves the impedance; series doubles it.", """
## In plain words
- **Parallel**: both woofers connect straight to the amplifier terminals. Two 8 Ω woofers look like **4 Ω**. The amplifier delivers more current, so you get more output.
- **Series**: the current flows through one woofer and then the other. Two 8 Ω woofers look like **16 Ω**, so you get less output from the same amplifier.
- **Series-parallel** (four woofers): two series pairs, connected in parallel. Four 8 Ω woofers look like **8 Ω**, the same as one: the usual way to wire four subwoofer drivers to one amplifier channel.

## How to choose
Pick the wiring that lands nearest the impedance your amplifier is rated for. Most home amplifiers are happy at 4-8 Ω. Below about 3.2 Ω many will run hot or shut down, and the wizard warns you about that.

## In the simulation
Series wiring is modelled exactly: the same current flows through both woofers, so if one sees a different acoustic load (near a port, say), the voltage splits unevenly, just as in real life.
"""),
    "wiz:xo_freq": ("Where the woofers hand over to the tweeter.", """
## In plain words
Below this pitch the woofers play; above it the tweeter does. Around the crossover point they both play and their sound adds up.

## How to choose
- **Not too low**: a tweeter pushed near its own resonance (Fs) distorts and can be damaged. Keep the crossover at least **2× the tweeter's Fs**.
- **Not too high**: above roughly 343 / (2 × cone radius) Hz, the woofer starts to **beam**. That is about 2.5 kHz for a 6.5" woofer, but only about 1.3 kHz for a 12".
- The wizard suggests a value between those two limits and warns you when you go outside them.

## Typical values
1.8-3 kHz for 5-7" woofers with a 1" dome tweeter.
"""),
    "wiz:xo_type": ("How steeply each driver is turned down past the crossover.", """
## In plain words
A crossover filter doesn't cut off like a switch: it **turns the driver down gradually**, by so many dB per octave.

## The choices
- **Linkwitz-Riley 4th order (24 dB/oct)**: the usual choice. The woofer and tweeter are both 6 dB down at the crossover and sum flat, in phase.
- **Linkwitz-Riley 2nd order (12 dB/oct)**: gentler, so more overlap. Usually needs the tweeter's polarity inverted to sum flat.
- **Butterworth 2nd / 3rd order**: classic alternatives with a small bump or different phase behaviour.

## About "ideal" filters
SimCaste applies these as exact mathematical (active / DSP-style) filters on the drive signal. A real passive crossover built from coils and capacitors interacts with the drivers' impedance, so its result differs somewhat.
"""),
    "wiz:tweeter_level_db": ("Trims the tweeter so it plays as loud as the woofers.", """
## In plain words
Tweeters are usually **more sensitive** than woofers (louder for the same voltage), so they need turning down to balance the sound. In a passive crossover that is done with a resistor network (an *L-pad*); with DSP it is just a level setting.

## Match tweeter level
The **Match tweeter level** button compares the woofers' output just below the crossover with the tweeter's just above it, and sets the trim so they meet.

## Typical values
−2 to −8 dB for a 1" dome with home-audio woofers. With two woofers in parallel the woofers get louder, so the tweeter needs less cut.
"""),
    "wiz:tweeter_polarity": ("Flips the tweeter's wires: needed with some filter types.", """
## In plain words
Inverting the polarity makes the tweeter's dome move **in** when it would have moved **out**. At the crossover both drivers play together, so whether their sounds add up or cancel depends on their timing.

## When to use it
- **Linkwitz-Riley 4th order**: normally **not** inverted.
- **Linkwitz-Riley 2nd order, Butterworth 2nd**: normally inverted.

## How to check
Watch the summed curve around the crossover frequency. A deep notch there means the polarity is wrong.
"""),
    "wiz:faces": ("Pick the panel each driver is mounted on: front, back, sides, top or bottom.", """
## In plain words
Every woofer, tweeter and passive radiator in the box gets its own **panel**: the front (the baffle), the back, the left or right side, the top or the bottom. Pick one for each driver on step 2.

## The box always fits
You can't make the box too small for its drivers. The wizard works out what every panel needs:
- each panel must be **wide and tall enough** for the holes on it, with wood left between them and at the edges;
- two opposite panels must be **far enough apart** for the magnets of the drivers on both of them, plus some air.

The box starts at the volume your tuning asks for and only grows where the drivers need room. If it has to grow, it is bigger than the target, and the Tune step's prediction uses the real size.

## Why put drivers elsewhere?
- **Side-firing woofers** keep a subwoofer's front narrow, and two opposite woofers cancel each other's shaking of the cabinet (force-cancelling).
- A **passive radiator on the back** or a side frees the front and keeps its motion away from the listener.
- A **down-firing** woofer couples to the floor (leave a gap under the box).

## Good to know
Bass below about 200 Hz spreads in all directions, so a woofer on the side sounds about the same as one on the front. Tweeters and midrange beam, so keep them on the front, facing the listener. The front panel's layout can be fine-tuned on the Driver layout step; drivers on other panels are centred automatically.
"""),
    "wiz:layout": ("Drag the drivers and port on the front of the enclosure. Red means overlap or too close to an edge.", """
## In plain words
This is a to-scale view of the box's front panel (the **baffle**). Each circle is a driver or the port, drawn at its real cut-out size.

## Tools
- **Drag** a circle to move it. **Snap** keeps positions on a grid.
- **X / Y** boxes type an exact position for the selected item, measured from the box's outside bottom-left corner.
- **Centre** moves the selection to the middle of the width. **Space evenly** spreads everything evenly up the baffle. **Mirror** flips the layout left to right (for the other speaker of a pair). **Reset** restores the wizard's layout.
- **Arrangement**: *Tweeter on top* (woofers below it) or *MTM* (woofer, tweeter, woofer, symmetric about the tweeter).
- **Front / Back** shows the rear panel when the port is on the back.

## Rules the editor checks
Cut-outs must not overlap (it keeps a 15 mm gap) and must stay clear of the box walls. Anything breaking those rules is drawn **red** and listed on the Review step.

## Why placement matters
- Keep the tweeter and woofers **close together**: the farther apart they are, the more their sounds interfere off-axis around the crossover.
- An **off-centre tweeter** spreads the edge-diffraction ripples over different frequencies, which makes them smaller.
- The holes are cut exactly where you place the drivers, in the 3D model, in the simulation and on the build plans.
"""),
    "wiz:port_face": ("Port on the front panel or the back panel.", """
## In plain words
- **Front**: the port opens on the baffle next to the drivers. It is easy to place, and the speaker can sit close to a wall.
- **Back**: the port opens on the rear panel. That keeps the baffle clean and the port noise away from you, but leave **at least 15-20 cm behind the box**, or the wall chokes the port and changes the tuning.

## In the simulation
The rear port is modelled exactly: the 3D FEM solver sees the tube on the back panel, and its sound arrives from behind and diffracts around the box. Switch the baffle view to **Back** to place it. The build plans put the hole on the back board.
"""),
    "xo:crossover": ("Channels of drivers that share a filter, level, delay and wiring.", """
## In plain words
A crossover splits the amplifier's signal: **lows** go to the woofers and **highs** go to the tweeter. In SimCaste each **channel** is a group of drivers that gets the same filtered signal.

## Settings for each channel
- **Drivers**: tick which drivers belong to it. A driver can be in only one channel; ticking it in another channel moves it there.
- **Wiring**: how the channel's drivers connect (parallel or series).
- **High-pass / Low-pass**: the filter type and frequency.
- **Level, Delay, Polarity**: the trim, a time offset (for example, to line up acoustic centres) and the + / − swap.
- **Amplifier**: the voltage the amplifier puts out (2.83 V = 1 W into 8 Ω, the usual reference).

## Instant
Changing the crossover re-evaluates every graph **without re-simulating**. The simulation stores how each driver behaves acoustically, and the crossover is applied afterwards. The impedance graph also shows what each amplifier channel sees.

## Limits
Up to two channels (a 2-way) with ideal (active-style) filters. Drivers that aren't in any channel use their own per-driver settings below.
"""),
    "xo:drivers": ("Tick the drivers this channel feeds.", """
## In plain words
Each crossover channel feeds the drivers ticked here. Usually that's all the woofers on **Low** and the tweeter on **High**. A driver ticked in one channel is removed from the other automatically.
"""),
    "xo:wiring": ("Parallel or series wiring for the drivers in this channel.", """
## In plain words
With more than one driver in a channel, this sets how they connect to that amplifier channel:
- **Parallel**: impedance divides (two 8 Ω → 4 Ω), more current, louder.
- **Series**: impedance adds (two 8 Ω → 16 Ω), the same current through both.

The impedance graph shows the channel's total as a thicker line: that is what the amplifier has to drive.
"""),
    "sweep:fem_fmax": ("Highest frequency for the full 3D FEM solver; the chosen Solver covers the rest.", """
## In plain words
The full 3D FEM simulation is very accurate, but the work grows roughly with the **cube of the frequency**: doubling the top frequency means about 8× the mesh and time. Running a tweeter's range to 20 kHz in 3D can take hours and lots of memory.

So SimCaste is a **hybrid**:
- **Below the 3D FEM limit**, the full 3D FEM solver does the work. It captures everything: box modes, ports, lines, the room.
- **Above it**, the method depends on the [[panel:solvers|Solver]]: each cone as a **piston on its baffle** with **edge diffraction** (Fast), plus the 1D network for ports and lines (Ports & lines), plus BEM radiation (Full detail), or the transient solver for the whole cabinet (Transient).
- Around the 3D FEM limit the two are **blended smoothly**.

All 3D FEM ignores the 3D FEM limit (3D everywhere) and Instant ignores it too (no 3D at all), so the field is greyed out for those two.

## Choosing a value
- **Automatic** (default): chosen from the box type, leaning fast. **250 Hz** for sealed and ported boxes (nearly everything they do happens below it), **400 Hz** for bandpass, **500 Hz** for transmission lines and para-flex (their line resonances sit in the low midrange, and only the 3D FEM solver sees them).
- **1000 Hz**: also the upper bass and the box's higher internal resonances and port pipe resonances. Roughly 8× the time of 500 Hz and 60× the time of 250 Hz.
- **2000 Hz**: 3D through a typical 2 kHz crossover. Roughly 8-10× the time and memory.
- **Higher (4-8 kHz)**: slower again, and needs a lot of memory for big boxes.
- **Everything in 3D FEM**: choose the **All 3D FEM** solver. Accurate but long: the "long painful sim".

With **Fast**, the box's insides, the port and line output and box damping are not included above the 3D FEM limit: if a curve looks suspiciously smooth up there, that's why. Ports & lines and Transient keep them.

Set the default for new projects in **Settings…**; change it per project on the **Simulation** page.

## What the faster methods leave out
The baffled piston ignores the box's other faces, internal resonances and port output; the 1D network adds ports and lines but not standing waves across a chamber; the transient solver includes all of it. These things matter mostly in the bass, where the 3D FEM solver is used.
"""),
}
for key, (tip, body) in PAGES.items():
    add(key, tip, body)

related("wiz:n_woofers", "wiz:woofer_wiring", "wiz:layout", "wiz:tweeter")
related("wiz:tweeter", "wiz:xo_freq", "wiz:xo_type", "wiz:tweeter_level_db", "xo:crossover")
related("wiz:woofer_wiring", "xo:wiring", "wiz:n_woofers")
related("wiz:xo_freq", "wiz:xo_type", "wiz:tweeter", "xo:crossover")
related("wiz:xo_type", "wiz:xo_freq", "wiz:tweeter_polarity", "drive:hp", "drive:lp")
related("wiz:tweeter_level_db", "wiz:tweeter", "drive:gain")
related("wiz:tweeter_polarity", "wiz:xo_type", "drive:polarity")
related("wiz:faces", "wiz:layout", "wiz:n_woofers", "type:passive")
related("wiz:layout", "wiz:port_face", "wiz:n_woofers", "wiz:tweeter")
related("wiz:port_face", "wiz:layout", "wiz:fb")
related("xo:crossover", "xo:drivers", "xo:wiring", "drive:hp", "drive:lp", "wiz:xo_type")
related("xo:drivers", "xo:crossover")
related("xo:wiring", "xo:crossover", "wiz:woofer_wiring")
related("sweep:fem_fmax", "guide:fem", "guide:accuracy", "sweep:range")

if "wiz:dims" not in T:
    _t("wiz:dims", "Width, height and depth", "The enclosure's outside dimensions. Set them directly and the volume, "
                                              "port and prediction follow.", "", "")
add("wiz:dims", "Outside width / height / depth. Moving one changes the volume; the port keeps the tuning.", """
## In plain words
Sometimes the box has to fit a space: a shelf, a car trunk, under a desk. Set the **outside** width, height and depth here and SimCaste works out everything else:
- the **net air volume** inside (walls, port tube and driver displacement subtracted), so the **Enclosure size** slider moves to match;
- the **port length** for your tuning (a bigger box needs a shorter port for the same tuning);
- the prediction, the checks and the preview.

Moving **Enclosure size** instead scales all three dimensions together, keeping their proportions.

## How the sides behave
- With **Proportions: Custom** (the default) each side is your own: set the width and only the width changes, and it
  stays exactly where you put it.
- With a named shape (square, golden ratio, ...) the shape is kept: set one side and the other two follow it.
- The model updates when you let go of a slider, not while you drag it.

## Limits
The box can't be smaller than everything in it needs: drivers, ports, mid chambers. A horn or waveguide in front
of a driver doesn't count: it may reach past the panel's edges (a big horn on a small box), it only keeps other
parts on the same panel out of its way. Ask for less and the value
pops up to the smallest size that fits; the sliders stop there. Adding a port or a driver that doesn't fit grows the
box automatically (along the side the port or driver needs), so a design never fails because an element is too big
for the box.

Available for sealed and ported enclosures; lines, para-flex and bandpass boxes are sized from their acoustic paths.
""")
related("wiz:dims", "wiz:volume", "wiz:fb", "wiz:proportions", "wiz:port_diameter")
