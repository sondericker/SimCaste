"""Loading devices, the theory behind them: path differences, compression ratio and the chamber low-pass, chamber
modes and Smith's slots, annular vs radial slots, plug families, cone-loaded mid horns, slot loading and lenses,
reading a datasheet curve; plus the compression driver designer's excursion graph and rear chamber fill."""
from ..explain_kb import T, _t
from . import add, related

NEW = [
    ("device:path_difference", "Path differences",
     "Sound from different parts of a cone reaches you at different times; where the delays reach half a period, it cancels."),
    ("device:compression_ratio", "Compression ratio",
     "Diaphragm area over the slot (or throat) area: how much the chamber squeezes the air flow into the horn."),
    ("device:chamber_modes", "Chamber modes and Smith slots",
     "The thin air layer over a diaphragm resonates across its width; slots at the right radii stop those resonances."),
    ("device:plug_families", "Phase plug families",
     "Bullet, cap, conformal, ring-slot, radial-sector and Centauri-style plugs: how they differ and what they cost."),
    ("device:mid_horns", "Cone-loaded mid horns",
     "A cone midrange feeding a horn through a short chamber or plug: more output and control, with care up top."),
    ("device:slot_loading", "Slot loading and acoustic lenses",
     "A slot in front of a driver, or a lens of plates or perforations, reshapes how the sound spreads."),
    ("guide:datasheet_curves", "Reading a datasheet curve",
     "What a maker's frequency and impedance curves really show, and how to compare them with a simulation."),
    ("device:cd_excursion", "Compression driver excursion",
     "How far the diaphragm moves at 1 W, next to the chamber depth it must never close."),
    ("device:cd_rear_fill", "Rear chamber fill",
     "Fiber or foam behind a compression driver's diaphragm: the chamber acts bigger and its spring is damped."),
]
for key, title, plain in NEW:
    if key not in T:
        _t(key, title, plain, "", "")

PAGES = {
    "device:path_difference": ("Delays across the cone, and what a plug can and can't fix.", """
## In plain words
A cone is not a point. Sound from its middle and from its rim travel different distances to your ear, and a deep
cone adds more: the centre sits further back than the rim. When two paths differ by half a wavelength, their sound
cancels. On axis that makes a dip; off axis it makes the beam narrow and lumpy.

## Where it starts
The first cancellation sits where the longest and shortest paths differ by half a wavelength:
f = c / (2 Δ). A 30 mm spread cancels at about 5.7 kHz; 10 mm at about 17 kHz. The phase plug dialog shows the
spread and this frequency for your plug ([[device:phase_plug]]).

## What a phase plug fixes
A plug fills the space in front of the cone so every part of the cone reaches the mouth over a similar distance.
It also fills the cavity in front of a deep cone, which removes that cavity's own resonance (the bump and notch you
see on bare deep cones in the kHz range).

## What it can't fix
- **Break-up.** Once the cone bends, its parts move with different phases. A plug evens out the paths, not the
  motion ([[mesh:cone_flex]]).
- **A driver that is simply too big** for the frequency: its beaming comes from its size, and a plug only smooths it.
- **Surround and dust cap resonances,** and anything in the motor.
- **Its own resonances.** The gaps between plug and cone are small chambers with their own modes; a plug that is too
  tight makes new peaks.
"""),
    "device:compression_ratio": ("Diaphragm area over slot area, and the chamber's low-pass.", """
## In plain words
In a compression driver the diaphragm pushes air through slots much smaller than itself. The **compression ratio**
is the diaphragm's area divided by the slots' area (often 8 : 1 to 15 : 1). Squeezing the flow matches the light
air of the horn to the heavy diaphragm, so more of the motor's work becomes sound.

## The price: the chamber low-pass
Between diaphragm and plug sits a thin layer of air, the **compression chamber**. It acts as a spring that lets
some of the diaphragm's motion go into squeezing air instead of pushing it through the slots. Above a **knee**
frequency the chamber takes more and more of it, and the output falls. For a chamber of depth d and compression
ratio R the knee is roughly f = c / (2 π R d): a 0.5 mm chamber at 10 : 1 rolls off from about 11 kHz.

## Trade-offs
- A **higher ratio** gives more output low down but moves the knee down and raises the pressure in the chamber
  (more distortion from the air itself at high level).
- A **thinner chamber** moves the knee up but needs a stiff, well-centred diaphragm: it must never touch the plug
  ([[device:cd_excursion]]).
- The **throat compression** (diaphragm over throat area) sets how hard the horn is driven.

The designer shows the knee, the ideal curve and the solved curve side by side ([[device:compression_driver]]).
"""),
    "device:chamber_modes": ("Why slot positions matter: Smith's rule, rings vs radial slots.", """
## In plain words
The chamber is a disc of air a fraction of a millimetre thick but tens of millimetres wide. Sound runs across it,
from the middle to the rim and back, and at some frequencies it rings: the **chamber modes**. The first one for a
44 mm flat diaphragm sits near 9-10 kHz. A mode makes a peak and a deep notch in the response.

## Smith's rule
In 1953 B. H. Smith showed that if each slot takes the air from its own zone of the diaphragm, placed where the mode
shapes cross zero, the modes can't be excited through the slots. For one ring slot that is at 0.63 of the radius;
for two at 0.38 and 0.82; for three at 0.28, 0.60 and 0.87. The designer places slots there by default.

On a **dome** the motion along the axis is not uniform over the surface, so no layout cancels a mode at every
frequency. SimCaste uses the dome's own modes for the positions and tells you the residual.

## Rings or radial slots
- **Annular (ring) slots** follow Smith directly: each ring is one zone. They are the classic layout and the one
  SimCaste designs and solves in 2D.
- **Radial slots** (spokes from the centre) let each slot run over all radii, so they can't sort the air by zone;
  their path lengths to the throat are equal by design instead. They need a 3D model and are not designed here yet.
"""),
    "device:plug_families": ("Bullet, cap, conformal, ring, sector and Centauri-style plugs.", """
## The families
- **Bullet** (pole piece plug): a fixed, pointed shape on the pole in place of the dust cap. It fills the middle of
  the cone and stays cool, which is why many midranges use one.
- **Cap** dome: a fixed dome in front of the dust cap. A simple way to fill a shallow cone's centre.
- **Conformal:** a plug that follows the cone at a set gap, opened by ring slots. It acts like a compression driver's
  plug on a cone: strong control over the paths, with its own chamber and modes.
- **Ring slots:** concentric channels in a disc; each ring takes one zone of the cone.
- **Radial sectors:** wedge-shaped openings; easier to make, but not round, so only a 3D model sees them.
- **Centauri-style:** a flared, petal-like body that guides each sector of the cone into the horn; also 3D.

SimCaste designs and solves the round ones (bullet, cap, conformal, ring slots) in 2D and 3D. Sector and Centauri
types aren't round, so they need a 3D model; they are not in the designer yet.

## What every plug costs
A plug needs **clearance**: the cone moves by Xmax and the plug must clear it with margin, which limits how close
it can sit ([[device:phase_plug]] checks it at full excursion). Every gap is a small chamber with its own resonance.
A plug blocks the vent of a vented pole. And a plug adds a part that can buzz if it isn't fixed firmly.
"""),
    "device:mid_horns": ("A cone midrange driving a horn: why, and what to watch.", """
## In plain words
A midrange cone on a horn gets louder for the same power (often 6-10 dB) and its spread follows the horn instead of
narrowing with frequency. Large-format systems use cone mids on horns from a few hundred hertz to a few kilohertz.

## How it's built
The cone fires into a short **throat** through a chamber or a phase plug. The horn's mouth sets the lowest
frequency it controls (roughly where the mouth's circumference is a wavelength); its cut-off sets where loading
starts. The SimCaste templates put the cut-off below the band and follow Keele's rule for a constant-coverage
pattern ([[device:horn]]).

## What to watch
- **The chamber in front of the cone** is a low-pass, like a compression driver's ([[device:compression_ratio]]).
  Keep it small or use a plug.
- **The cone's path differences** grow with its size; a plug helps ([[device:path_difference]]).
- **Break-up** sets the top end: a cone on a horn usually hands over well below its break-up.
- **Throat pressure:** a small throat at high level adds distortion from the air itself.

A 2D preview shows the horn's loading and the on-axis gain in seconds; a 3D run shows the pattern.
"""),
    "device:slot_loading": ("Slots and lenses in front of drivers, and their drawbacks.", """
## Slot loading
A plate with a slot in front of a driver (a **slotted cover**, [[device:cover]]) turns a round source into a narrow
one. The sound then spreads widely across the slot and stays narrower along it, which helps when drivers sit side
by side. The cavity behind the slot is a small chamber with a resonance that must sit above the band.

## Acoustic lenses
- **Slant-plate lens:** a stack of tilted plates that make the sound travel further near the edges, bending the
  wave front so it spreads wider. Classic on 1950s-70s horn tweeters.
- **Perforated lens:** a perforated plate or a stack of them that slows the sound by a set amount in each region.

Both are 3D devices and are not in the designers yet; a slotted cover is.

## Drawbacks
- Every cavity is a resonator. A cover's chamber, the gaps in a lens: each one adds a peak and a dip.
- The slot or plates add path length, which costs some output at the top.
- Lenses are heavy, rattle-prone and hard to build accurately.
- What looks right on axis can be lumpy off axis. Always check the polar map and the 3D field.
"""),
    "guide:datasheet_curves": ("What a maker's curves show, and how to compare like with like.", """
## The frequency response
- **Conditions:** usually 2.83 V (1 W into 8 Ω) at 1 m, on a baffle (an IEC baffle, a test box, or an endless wall),
  often measured closer and scaled. A baffle lifts the top and shapes the bottom; a test box adds its own bass
  roll-off and edge ripple. SimCaste recreates the setup ([[param:measurement_setup]]).
- **Smoothing:** most curves are smoothed (1/3 to 1/12 octave), which hides narrow dips.
- **Gating:** to avoid room echoes the measurement is cut after a few milliseconds, which makes the bottom end
  untrustworthy below a few hundred hertz unless spliced with a near-field measurement.
- **Angles:** curves at 30° and 60° show the beaming and break-up better than the on-axis one.

## The impedance curve
Usually measured in free air: the peak is Fs, the dip above it is Re plus a little, and the rising top end is the
voice-coil inductance. A curve far above the datasheet Fs often means the driver was measured in a box.

## Compression drivers
Their curves are measured in a **plane-wave tube** (an endless pipe of the throat's size) at 1 mW, or on a specific
horn. The tube curve is the driver alone; the horn curve includes the horn. Compare the designer's preview with the
tube curve ([[device:compression_driver]]).

## Comparing with a simulation
Use the same distance, the same angle, the same smoothing and the same drive. Trace the curve into SimCaste as a
reference curve ([[graph:spl]]) and look at shapes and differences, not single points.
"""),
    "device:cd_excursion": ("Peak excursion at 1 W next to the chamber depth.", """
## In plain words
The diaphragm of a compression driver moves back and forth only a fraction of a millimetre, but the chamber in front
of it is only a fraction of a millimetre deep. If it moves as far as the chamber depth, it hits the phase plug. The
**Excursion** graph in the designer's preview shows the peak excursion at 1 W into the nominal impedance against
frequency, with the chamber depth as a dashed line.

## Reading it
- Excursion grows quickly toward the bottom of the band (two to four times for every halving of frequency above
  the resonance, depending on how much the horn's load controls the diaphragm) and peaks around its resonance. That is why compression drivers need a high-pass filter.
- Excursion grows with the square root of the power: four times the power, twice the excursion.
- The read-out gives the power at which the peak excursion reaches **half the chamber depth**, a sensible limit for
  low distortion; touching the plug happens at twice that excursion, at four times that power.

## What changes it
A lower crossover point, a smaller diaphragm or a lower resonance raise it; a higher crossover, more Bl or a stiffer
suspension lower it. A deeper chamber gives more room but lowers the chamber's knee ([[device:compression_ratio]]).
"""),
    "device:cd_rear_fill": ("Fiber or foam in the rear chamber: an estimated effect.", """
## In plain words
Behind the diaphragm sits the sealed **rear chamber**. Its air acts as an extra spring on the diaphragm, raising
the resonance. Filling it with fiber or foam does two things:
- the air inside compresses more gently (closer to isothermal), so the chamber **acts bigger**, about 15 % with
  light fiber and 30 % with dense foam;
- the fill **takes energy out**, damping the spring and smoothing the impedance peak at the resonance.

## How SimCaste models it
As an estimate: the rear chamber's stiffness is divided by the bigger-acting factor and given a loss factor (0.12
light, 0.3 dense). These are typical values, not a measurement of a specific material, and the designer's preview
labels them as such. The chamber's own standing waves (high in the band for a small chamber) are not modeled.

## When it matters
Mostly for the low end of the driver: a smaller rear chamber or a light diaphragm make its spring matter more. With
"None (air)" the chamber is plain air, exactly as before.
"""),
}
for key, (tip, body) in PAGES.items():
    add(key, tip, body)

related("device:path_difference", "device:phase_plug", "device:plug_families", "mesh:cone_flex")
related("device:compression_ratio", "device:compression_driver", "device:chamber_modes", "device:cd_excursion")
related("device:chamber_modes", "device:compression_driver", "device:compression_ratio", "device:plug_families")
related("device:plug_families", "device:phase_plug", "device:path_difference", "device:chamber_modes")
related("device:mid_horns", "device:horn", "device:compression_ratio", "device:path_difference")
related("device:slot_loading", "device:cover", "device:horn")
related("guide:datasheet_curves", "param:measurement_setup", "graph:spl", "guide:reading", "guide:accuracy")
related("device:cd_excursion", "device:compression_driver", "device:compression_ratio")
related("device:cd_rear_fill", "device:compression_driver", "device:cd_excursion")
related("guide:devices", "device:path_difference", "device:compression_ratio", "device:chamber_modes",
        "device:plug_families", "device:mid_horns", "device:slot_loading", "guide:datasheet_curves")
