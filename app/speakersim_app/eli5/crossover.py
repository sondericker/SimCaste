"""Help for the Crossover workspace (templates, active and passive crossovers, parts, the graphs), the "How
crossovers work" guide, and the wizard's published designs."""
from ..explain_kb import T, _t
from . import add, related

NEW = [
    ("guide:crossover", "How crossovers work",
     "Why a speaker with several drivers needs a crossover, active versus passive, filter alignments, and how to "
     "design one in SimCaste."),
    ("act:crossover", "Crossover", "Opens the crossover editor (Design: select Crossover in the project tree): design the filters between the drivers and see "
                                   "the whole speaker's response."),
    ("panel:crossover", "Crossover editor", "Templates, filters or passive parts for each way, and the whole "
                                               "speaker's response, phase, impedance and filter curves."),
    ("xo:source", "Response from", "Which responses the crossover is judged on: the instant box model, or a "
                                   "finished 3D simulation."),
    ("xo:template", "Crossover template", "A ready-made crossover (active or passive, gentle or steep) designed for "
                                          "these drivers at the chosen frequency."),
    ("xo:fc", "Crossover frequency", "Where the woofer hands over to the tweeter."),
    ("xo:channel", "Crossover way", "One way of the crossover (for example the woofer's low-pass) with its filter "
                                    "or network, delay and polarity."),
    ("xo:parts", "Network parts", "The coils, capacitors and resistors of a passive crossover, from the amplifier to "
                                  "the driver."),
    ("xo:lpad", "L-pad", "Two resistors that turn a driver down (usually the tweeter) without changing the impedance "
                         "the filter sees."),
    ("xo:match", "Match levels", "Sets the tweeter's level (gain, or L-pad) so its output matches the woofer's."),
    ("xo:standard", "Standard part values", "Rounds every part to a value you can buy."),
    ("xo:partslist", "Parts list", "Everything you need to build the passive crossover, ready to copy."),
    ("xo:g_spl", "Speaker response", "Each way after its filter, and their sum: what you hear on axis."),
    ("xo:g_phase", "Crossover phase", "The phase of each way and of the sum. Where the ways overlap their phases "
                                      "should be close, or they cancel."),
    ("xo:g_z", "Amplifier load", "The impedance the amplifier sees through the crossover."),
    ("xo:g_filter", "Filter curves", "The voltage that reaches each driver, relative to the amplifier's output."),
    ("wiz:published", "Published designs", "Start from an enclosure a driver maker recommends, or a published kit."),
    ("wiz:own_model", "Your own model", "Bring in a box you drew in a CAD or modeling program (STL or STEP)."),
]
for key, title, plain in NEW:
    if key not in T:
        _t(key, title, plain, "", "")

PAGES = {
    "guide:crossover": ("Why speakers need crossovers, active versus passive, and how to design one here.", """
## Why a crossover
No single driver plays everything well. A woofer moves the air bass needs but beams and breaks up in the treble; a tweeter is light and wide-dispersing but would be destroyed by bass. The **crossover** sends each driver only its own part of the range: a **low-pass** filter for the woofer and a **high-pass** for the tweeter. Around the **crossover frequency** both play, and their sounds add up.

## Active or passive
- **Active** (DSP): the filters work on the signal before the amplifiers, one amplifier channel per way. The filters are exact, and levels, delays and slopes can be anything. SimCaste models them as ideal filters.
- **Passive**: one amplifier, and a network of coils (L), capacitors (C) and resistors (R) between it and each driver. The network's behavior depends on the driver's impedance, which is not a plain resistance: it peaks at resonance and rises with frequency. SimCaste computes the network against the driver's real impedance curve, so you see what the built crossover will do.

## Alignments
- **Linkwitz-Riley** (2nd, 4th, 8th order): the two outputs are each 6 dB down at the crossover and add up flat. The usual choice. 2nd order needs the tweeter wired inverted.
- **Butterworth** (1st to 4th): each output 3 dB down at the crossover. 1st and 3rd order add up flat in level; 2nd and 4th give a 3 dB bump.
- Steeper slopes (higher order) protect the tweeter better and keep the drivers' overlap narrow, at the cost of more phase shift (and, passive, more parts).

## Designing one in SimCaste
- Open the **Crossover** page (after creating a design with a tweeter).
- Pick a **template** and a frequency (SimCaste suggests one from the drivers), then **Apply template**.
- **Match levels** sets the tweeter's level so it matches the woofer.
- Adjust: filter types and frequencies, polarity and delay, or each passive part. The graphs update instantly.
- Check the **whole speaker** curve is smooth through the crossover and the **amplifier load** stays above about 3.2 Ω.
- After a 3D simulation, choose it under **Response from**: the same crossover is then judged on the real responses, including baffle diffraction and the drivers' positions.
- The crossover is used by the Analysis graphs and the 3D field too.

> A smooth summed response matters most around the crossover frequency. If the sum dips there, try inverting the tweeter's polarity or adjusting the delay.
"""),
    "panel:crossover": ("Design the crossover and see the whole speaker's response.", """
## What it shows
On the left: where the responses come from, the template, the amplifier and tools, and one card per **way** (woofer, tweeter) with its filter or passive network. On the right: the [[xo:g_spl|whole speaker's response]], [[xo:g_phase|phase]], the [[xo:g_z|impedance the amplifier sees]] and the [[xo:g_filter|filter curves]].

## Where it fits
Design builds the enclosure and places the drivers, **Crossover** shares the range between them, Simulate runs the 3D physics, Analyze explores the results. You can come back to the crossover editor any time: after a simulation it can use the 3D results. See [[guide:crossover]].
"""),
    "act:crossover": ("Opens the crossover editor (Design: select Crossover in the project tree).", """
## What it does
Switches to the crossover editor, where you design the filters between the drivers and see the whole speaker's response. See [[panel:crossover]].
"""),
    "xo:source": ("Box model (instant) or a finished 3D simulation.", """
## Box model
Each driver in its enclosure (the same lumped model as the wizard's preview) with a simple baffle-step estimate from the front panel's width. Instant, and good for choosing the crossover type and frequency. It does not know where the drivers sit, the cone's break-up, or the edge diffraction of the cabinet.

## 3D simulation
Each way's real on-axis response and impedance from a finished run, with each way driven alone. Diffraction, the drivers' positions (and so their relative timing) and the enclosure are all in it. The dashed curve shows the sum 30° off axis, so you can check the crossover works off axis too.

> For a passive crossover, the other way's drivers are treated as shorted while one way is evaluated, a small approximation that only matters where both ways play.
"""),
    "xo:template": ("Ready-made crossovers, active or passive, designed for these drivers.", """
## What applying one does
It replaces the crossover with the template's filters at the chosen frequency, keeping which drivers belong to which way. Passive templates are calculated for each way's nominal impedance (the classic textbook design), then evaluated against the drivers' real impedance. After applying, **Match levels** runs automatically.

## The templates
- **Active Linkwitz-Riley 24 dB/oct**: the modern DSP default.
- **Active LR 12 dB/oct** and **Butterworth 18 dB/oct**: gentler slopes, more overlap.
- **Active LR 48 dB/oct**: very steep; the drivers hardly overlap.
- **Passive 1st order**: one part per way; the drivers overlap widely.
- **Passive 2nd-order LR / Butterworth**: the usual hi-fi starting points.
- **Passive 3rd-order Butterworth / 4th-order LR**: steeper, more parts, more sensitive to the drivers' impedance.
- **Passive hi-fi (complete)**: 2nd-order LR plus a [[xo:parts|Zobel]] on the woofer, a baffle-step circuit and an [[xo:lpad|L-pad]] on the tweeter; on a 3-way the mid gets its own Zobel and L-pad.

> A template is a starting point. Real drivers are not textbook loads, so expect to adjust: usually the tweeter level, sometimes the frequency or a part value.
"""),
    "xo:fc": ("Where the woofer hands over to the tweeter.", """
## How to choose
- At least about **2 x the tweeter's resonance** (Fs), more with gentle slopes: near its resonance a tweeter distorts and can be damaged.
- Below where the woofer starts to **beam** (its sound narrows when the wavelength gets shorter than the cone): roughly 343 / cone diameter in meters, in Hz.
- SimCaste suggests a frequency between the two; the summary warns if the tweeter is crossed too close to its resonance.
"""),
    "xo:channel": ("One way of the crossover: its filter or network, delay and polarity.", """
## Active way
A high-pass and a low-pass filter (choose type, order and frequency), a level and a delay.

## Passive way
The network's parts from the amplifier (top) to the driver (bottom). Each part can be bypassed (untick it), changed, moved or removed, and **Add part** adds a new one with sensible values for this driver and crossover frequency.

## Delay and polarity
**Invert polarity** swaps the driver's + and - wires. **Delay** shifts the way in time (a DSP delay, or in a passive design the effect of moving the driver back). Both change how the ways add up where they overlap.
"""),
    "xo:parts": ("Coils, capacitors and resistors between the amplifier and the driver.", """
## The parts
- **Series coil / capacitor / resistor**: in the signal path. A series coil passes the bass and blocks the treble (low-pass); a series capacitor does the opposite (high-pass). The coil's resistance (DCR) is included: it costs a little level.
- **Shunt capacitor / coil / resistor**: across the driver, to the return wire. A shunt capacitor bypasses the treble (low-pass); a shunt coil bypasses the bass (high-pass).
- **L-pad**: turns the driver down; see [[xo:lpad]].
- **Zobel**: a resistor and capacitor across a woofer (R = 1.25 x Re, C = Le / R²) that cancels the voice coil's rising impedance, so the low-pass behaves as designed.
- **Baffle-step circuit**: a coil with a resistor in parallel, in series with the woofer. It turns the woofer's treble down a few dB to make up for the baffle step (the bass spreading all around while the treble beams forward).
- **Resonance notch**: a resistor, coil and capacitor in series across a tweeter, tuned to its resonance, that flattens its impedance peak.

## Order matters
Parts are listed from the amplifier to the driver. A Zobel or notch belongs next to the driver, an L-pad after the filter, and a baffle-step circuit at the start of the woofer's way. **Add part** puts each one in its usual place; ▲ moves a part towards the amplifier.
"""),
    "xo:lpad": ("Turns a driver down without changing what the filter sees.", """
## In plain words
Tweeters are usually more sensitive than woofers. An L-pad is a resistor in series and one across the tweeter, chosen so the tweeter gets less voltage while the filter in front still sees about the same impedance (so the filter's frequency stays put). Set the **cut** in dB and SimCaste computes both resistors.

## Tip
**Match levels** sets the cut for you. If the tweeter is less sensitive than the woofer, no L-pad can raise it: the woofer has to be turned down instead (for example with a baffle-step circuit), or choose a more sensitive tweeter.
"""),
    "xo:match": ("Levels the tweeter with the woofer.", """
## What it does
Compares the woofer's output just below the crossover with the tweeter's just above it, and sets the tweeter's gain (active) or L-pad (passive) so they match, to the nearest 0.5 dB. A passive network's response shifts when the L-pad changes, so it repeats this a few times until it settles.
"""),
    "xo:standard": ("Rounds each part to a value you can buy.", """
## What it does
Capacitors go to the E12 series (…4.7, 5.6, 6.8, 8.2, 10 µF…), resistors to E24, coils to 0.05 mH steps (0.01 mH below 0.5 mH). The graphs update, so you can see whether the rounding matters. Usually it doesn't; if it does, combine two parts (capacitors in parallel add up).
"""),
    "xo:partslist": ("Everything you need to build the passive crossover.", """
## What it lists
Each way's parts in order from the amplifier, with their values, and whether a driver is wired with inverted polarity. **Copy parts list** puts it on the clipboard as plain text.

> Use coils with the listed resistance (DCR) or lower, capacitors rated for at least 100 V and resistors of 10 W or more for a hi-fi speaker.
"""),
    "xo:g_spl": ("Each way after its filter, and the whole speaker.", """
## How to read it
- Pink: the whole speaker, the sum of the ways with their phase. This is what you hear on axis.
- Solid colors: each way after its filter or network.
- Dotted: each way with no filter, for reference.
- Dashed gray (3D source): the whole speaker 30° off axis.

Look for a smooth pink curve through the crossover region. A dip there means the ways are cancelling: try the other polarity or some delay. A hump means they overlap too much.
"""),
    "xo:g_phase": ("The phase of each way and of the sum.", """
## How to read it
Where two ways overlap, their phases should be close; then they add. If they are about 180° apart they cancel. Phase wraps at ±180°, so a jump from +180 to -180 is not a real step.
"""),
    "xo:g_z": ("The impedance the amplifier sees.", """
## How to read it
- **Passive**: the pink curve is the whole speaker's load on the amplifier (both ways in parallel); each way's curve with its network is shown in color and the drivers alone dotted. Keep the minimum above about 3.2 Ω for most amplifiers: the summary reports it.
- **Active**: each amplifier channel sees its own drivers only, so the curves are the drivers' impedances.
"""),
    "xo:g_filter": ("The voltage that reaches each driver.", """
## How to read it
The gain from the amplifier to each driver's terminals, in dB. For an active crossover this is the ideal filter. For a passive network it is the network loaded by the driver's real impedance: you can see where the driver's resonance or inductance pulls the filter away from the textbook shape, which is what a Zobel or notch corrects.
"""),
    "wiz:published": ("Manufacturer-recommended enclosures and published kits, with their sources.", """
## What they are
Designs whose numbers come from the source, not from SimCaste: the enclosures that B&C Speakers, Eighteen Sound and Dayton Audio recommend for their drivers, and the SB Acoustics Tifa 6 bookshelf kit. Each one links to the page it came from.

## What the wizard does with one
It sets the enclosure type, the drivers, the published volume and tuning, and opens the **Tune** step: change anything from there. Where the source leaves something out (a port size, a crossover), SimCaste fills it in and says so: ports are sized to reach the tuning and fit the box, and a kit's crossover starts from SimCaste's suggestion (design your own on the [[panel:crossover|crossover editor]]).

> Manufacturers' recommended boxes are usually aimed at pro use with plenty of power: the wizard's checks may warn about excursion or port air speed at full power. That is normal: use a high-pass filter, or less power.
"""),
    "wiz:own_model": ("Start a new design from a box you drew yourself (STL, STEP or IGES).", """
## When to use it
You drew the enclosure in SketchUp, Fusion, Onshape, FreeCAD or similar: a folded horn, a transmission line, anything the wizard's box types don't cover. Export it as **STEP** (or **IGES**) if your program can (exact geometry) or as **STL** (SketchUp, most modeling programs).

## What happens next
1. The import window reads the file, guesses its units and lets you turn it so the front faces the listener.
2. For an STL it also **checks the mesh**: gaps, faces stuck together, overlapping parts and the long, thin triangles SketchUp writes are listed in plain words, and the thin ones are outlined in pink. **Preview repair** shows the rebuilt surface; the repair also runs by itself when you simulate.
3. In the main 3D view, add drivers from the library and move or turn them into place (the Setup checklist guides you).

> How the repair works: the model is filled with small cubes, the outside of those cubes becomes a closed surface, walls that run along X, Y or Z are moved back onto your model's exact faces, and every flat panel is filled with well-shaped triangles. Slanted surfaces follow the **repair resolution** in small steps.
"""),
}
for key, (tip, body) in PAGES.items():
    add(key, tip, body)

related("guide:crossover", "panel:crossover", "xo:template", "xo:fc", "xo:parts", "drive:hp", "drive:lp")
related("panel:crossover", "guide:crossover", "xo:source", "xo:template", "xo:g_spl")
related("xo:source", "panel:crossover", "guide:accuracy")
related("xo:template", "xo:fc", "xo:match", "guide:crossover")
related("xo:fc", "xo:template", "wiz:xo_freq", "param:Fs_Hz")
related("xo:channel", "xo:parts", "drive:polarity", "drive:delay")
related("xo:parts", "xo:lpad", "xo:standard", "xo:partslist", "param:Le_mH")
related("xo:lpad", "xo:match", "xo:parts")
related("xo:match", "xo:lpad", "drive:gain")
related("xo:standard", "xo:parts", "xo:partslist")
related("xo:g_spl", "xo:g_phase", "drive:polarity", "drive:delay")
related("xo:g_phase", "xo:g_spl")
related("xo:g_z", "xo:parts", "graph:z")
related("xo:g_filter", "xo:parts", "xo:g_z")
related("wiz:published", "panel:wizard", "wiz:fb", "panel:crossover")
related("wiz:own_model", "panel:wizard", "wiz:published")
