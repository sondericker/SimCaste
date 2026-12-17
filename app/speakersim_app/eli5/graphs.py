"""Graphs in the Analysis workspace."""
from . import add

add("graph:dashboard", "The headline numbers of the run: sensitivity, F3/F6/F10, ripple, max SPL, Zmin, tunings.", """
## What it is
A summary card of the most important single numbers SimCaste extracts from the simulation. Each tile is a metric with its own help page (click a tile and press F1).

## How to use it
- Compare designs at a glance: run two variants and switch the Run selector; the numbers tell you quickly which one goes deeper (F3/F10), plays louder (Max SPL), or is flatter (ripple).
- Use it as a checklist: is the impedance minimum safe for your amplifier? Does the bass reach where you need it?

## Why you should care
Graphs carry more information, but numbers are easier to compare and to remember. A good habit: look at the dashboard first, then open the graph behind any number that surprises you.

## Watch out for
Single numbers hide shape. Two designs with the same F3 can sound very different if one has a 6 dB peak just above it. Always confirm with the SPL graph.
""")

add("graph:spl", "Loudness vs frequency on the listening axis at 1 m, 2.83 V. The main 'how does it sound' graph.", """
## What it is
The sound pressure level (SPL, in dB) your speaker produces at each frequency, measured on the listening axis (the pink arrow) at 1 meter for 2.83 V input, by default in free space. The x-axis is frequency on a log scale (bass on the left, treble on the right); the y-axis is loudness in decibels.

## How to read it
- Flat is neutral: the speaker plays every note equally loud.
- The low-frequency roll-off shows how deep it goes; F3/F6/F10 markers show where it is 3, 6 and 10 dB down.
- Peaks sound boomy or honky; dips sound hollow. Narrow dips are less audible than broad ones; broad peaks are the most audible flaw.
- The slope below the roll-off tells you the alignment: about 12 dB/octave for sealed boxes, 24 dB/octave for ported and quarter-wave designs, steeper for bandpass.
- Thin lines (when "contributions" is on) show each source: the cone and each port or line mouth separately. Where they add you see a peak; where they cancel, a dip.

## How it is computed
The FEM solves the air inside and around the box, so box resonances, port output, baffle-edge diffraction and the boundary planes (floor, walls) from the placement settings are all included. The drive settings (voltage, gain, delay, polarity, filters) are applied afterwards, instantly.

## Why you should care
It is the closest single graph to "what you will hear" on-axis. Use it to judge bass extension, balance and the effect of every design change.

## Watch out for
- Free-field results have less bass than a real room: rooms add a lot below about 100-200 Hz. Use the placement presets (floor, wall, corner) to see boundary gain.
- 1 m, 2.83 V is a reference; real listening is further away and louder. The **SPL at** setting in the Display panel shows the curve at 2 m instead ([[view:distance]]); both are scaled from the far field.
- Very sharp, narrow features at high frequency can come from the mesh resolution; check with a finer mesh before worrying.

## Comparing with a measurement
The graph's **⋯** menu has **Add a measured curve (FRD or ZMA)…**. Pick a text file from your measurement software (REW, ARTA and others export FRD) or a driver maker's download. FRD curves are drawn here as a white dash-dot line, ZMA curves on the Impedance graph, and both are saved in the project. A measurement's level depends on its voltage, mic distance and calibration, so an SPL curve is lined up with the simulation over its reference band when you add it; the legend shows the offset. **Line up measured levels with this run** does it again after a new run, and **Remove the measured curves** clears them. Compare the shape, not the absolute level, and remember a measurement includes the room unless it was gated or taken outdoors.
""")

add("graph:phase", "Timing of each frequency in degrees (wrapped to ±180°). Shows where sources arrive in or out of step.", """
## What it is
For every frequency, how far the sound's wave is shifted in time compared with the input, expressed as an angle (360° = one full cycle). This view wraps the angle into −180…+180°, so the curve jumps when it passes ±180°; those jumps are not real events.

## How to read it
- A smooth curve means smooth timing. Every resonance (box, port, line) rotates the phase quickly around its frequency.
- Below a ported box's tuning the phase turns a lot: that is the price of the extra bass.
- Comparing two drivers' phase around a crossover tells you whether they sum (in phase) or cancel (180° apart).

## Why you should care
Phase is what decides how drivers and ports add together, how a subwoofer blends with mains, and whether a crossover sums flat. It is also used to compute group delay, the impulse and the step response.

## Watch out for
Phase measured on a far axis includes a pure delay for the travel time to the microphone, which makes the curve spin fast at high frequencies. By default SimCaste removes that travel time (the note under the graph says so), so you see the speaker's own phase as if heard at the baffle. Set **Phase** to *Raw* in the Display panel to see it with the flight time included ([[view:phase_ref]]).
""")

add("graph:phase_u", "Phase without the ±180° jumps, so the total phase rotation is visible as one continuous curve.", """
## What it is
The same phase information as the Phase graph, but unwrapped: instead of jumping from −180° back to +180°, the curve continues smoothly downward, showing the total amount of rotation.

## How to read it
- Each 2nd-order resonance or filter adds about 180° of rotation through its band. A ported box (4th order) rotates about 360° through the bass.
- A steady downward slope at high frequencies indicates delay (time offset), for example between a driver and a port mouth further away.

## Why you should care
It makes it easy to count filter orders and to compare designs: a sealed box rotates less in the bass than a ported one, a bandpass more still. Less rotation generally means a tighter-sounding transient.
""")

add("graph:gd", "Delay per frequency in ms. Big bass group delay can make bass sound late or loose.", """
## What it is
Group delay is how much later each frequency band arrives, in milliseconds: the slope of the phase curve (−dφ/dω). It tells you whether the bass notes start at the same time as the rest of the sound.

## How to read it
- A flat line near zero is ideal.
- Every resonance adds a hump: ported boxes show a hump near the tuning frequency, bandpass and para-flex designs larger ones.
- Rule of thumb for audibility: below about 50 Hz, delays up to around 1-1.5 cycles are hard to hear; a bump of 20-30 ms at 30-40 Hz is common and generally acceptable, while large delays in the 50-150 Hz range are more easily heard as "slow" bass.

## Why you should care
It is the time-domain cost of bass extension. Steeper alignments (ported, quarter-wave, para-flex, bandpass) dig deeper at the price of more delay. If two designs reach the same depth, the one with less group delay usually sounds tighter.

## Watch out for
- Group delay at the very edges of the frequency range is affected by how the simulation range ends; ignore the first and last few points.
- By default the travel time of the sound to the listening point (about 2.9 ms at 1 m) is taken out, so a flat line sits near zero. With **Phase** set to *Raw* in the Display panel it is left in and the whole curve moves up by that amount ([[view:phase_ref]]).
""")

add("graph:spin", "Standard CTA-2034 set: on-axis, listening window, early reflections, sound power, and DI.", """
## What it is
The spinorama is the industry-standard family of curves (ANSI/CTA-2034) that describes a speaker's sound in a room from anechoic data. SimCaste computes it from the full sphere of far-field points:
- **On-axis**: straight ahead.
- **Listening window**: the average of ±10° vertical and ±30° horizontal, roughly where a listener sits.
- **Early reflections**: the average of the directions that hit the floor, ceiling and walls first.
- **Sound power**: the average over all directions (total energy into the room).
- **Directivity indexes**: how much the speaker beams (on-axis or listening window compared with power or reflections).

## How to read it
- Smooth, parallel curves that tilt down gently toward the treble are the signature of a speaker that sounds good in typical rooms.
- If the sound power curve has a dip that on-axis does not, the room will sound colored even though the direct sound is flat.

## Why you should care
Research (Toole, Olive) shows these curves predict listener preference far better than on-axis alone. For subwoofers it is less important (bass is nearly omnidirectional); for full-range and mid-bass designs it is central.

## Watch out for
The spinorama needs the far-field sphere (Simulation page ▸ More options ▸ Full-sphere points). At low frequencies all curves converge because everything radiates in all directions.
""")

add("graph:er", "Average of the floor, ceiling and wall bounce directions: what the room hears just after the direct sound.", """
## What it is
The early-reflection curve averages the directions that reach the listener after one bounce: floor, ceiling, front wall, side walls and rear wall, following CTA-2034.

## How to read it
It should look like a smoothly tilted version of the on-axis curve. Bumps or dips that appear here but not on-axis are colourations you hear indirectly through the room.

## Why you should care
In a normal room more than half the sound you hear comes from reflections. A speaker can measure flat on-axis and still sound wrong if its reflections are uneven.
""")

add("graph:di", "How much the speaker beams forward vs everywhere, in dB. 0 dB = omnidirectional.", """
## What it is
The directivity index (DI) compares the on-axis (or listening-window) level with the average over all directions. 0 dB means the speaker radiates equally everywhere; +6 dB means it sends four times more energy forward than the average.

## How to read it
- At low frequencies the DI is near 0 (everything is omnidirectional when the wavelength is much larger than the box).
- It rises as frequency goes up and the baffle and driver become large compared with the wavelength (a baffle step of up to 6 dB happens in the 100-500 Hz range for typical boxes).
- A smoothly rising DI is good; sudden steps (often at crossovers) are what make speakers sound different off-axis.

## Why you should care
DI explains why a speaker that is flat on-axis can sound too bright or too dull in a room, and it lets you design the baffle and crossover for smooth power response.
""")

add("graph:power", "Total sound energy radiated in all directions vs frequency: what fills the room.", """
## What it is
The sound power: the average level over the whole sphere around the speaker, computed from the full-sphere far field (with the room boundaries if the placement uses them).

## How to read it
It is usually lower than on-axis at higher frequencies because the speaker beams. A smooth sound power curve gives a smooth room sound. Its low end tells you how much bass actually enters the room.

## Why you should care
For subwoofers and bass systems, sound power is often a better measure than on-axis, because bass reaches you from every direction via the room. Comparing placements (free space vs floor vs corner) is clearest here.
""")

add("graph:beam", "Angle within which the level stays within 6 dB of on-axis. Wide = even coverage.", """
## What it is
The beamwidth is the total angle (horizontal or vertical) in which the level is no more than 6 dB below on-axis. 360° means omnidirectional.

## How to read it
- Bass is wide (360°) and narrows as frequency rises.
- A beamwidth that narrows smoothly and steadily is good; one that jumps narrow-wide-narrow means coverage changes with pitch, so listeners off-axis hear a different tonal balance.

## Why you should care
For PA and installation work, beamwidth tells you how many people get the same sound. For hi-fi it shows where the baffle, driver size and crossover change the radiation pattern.
""")

add("graph:hmap", "Color map of level vs frequency and horizontal angle: the whole horizontal radiation at once.", """
## What it is
A heat map: frequency left-to-right, horizontal angle bottom-to-top, color = level (usually normalized to on-axis). It shows every horizontal polar curve at once.

## How to read it
- Bright horizontal band = sound concentrated at that angle.
- A smooth funnel shape that narrows toward high frequencies is the textbook good result.
- Fingers or islands of color show lobes and nulls, often from interference between two sources (a driver and a port, or two drivers).

## Why you should care
It is the fastest way to spot directivity problems such as lobing between a woofer and a port mouth, or narrowing caused by a big baffle.
""")

add("graph:vmap", "Color map of level vs frequency and vertical angle. Shows lobing between vertically stacked sources.", """
## What it is
Like the horizontal map, but in the vertical plane: angles up and down from the listening axis.

## How to read it
Speakers with sources stacked vertically (a woofer above a port, two woofers, a para-flex mouth below the driver) produce lobes in the vertical plane where the sources add or cancel depending on path length. Those appear as tilted bands and dark nulls.

## Why you should care
Floor and ceiling reflections and the listening height depend on the vertical pattern. A deep null near the listening axis at the crossover or the port's band means a dip at your ears even if the on-axis curve looks fine.
""")

add("graph:polar_h", "Classic round polar plot (horizontal) at chosen frequencies: the shape of the radiation.", """
## What it is
A circular plot: angle around the circle, level from the center outward, one curve per selected frequency. The listening axis points up.

## How to read it
- A circle = omnidirectional; a cardioid (heart shape) = more forward than back; narrow lobes = beaming.
- Compare frequencies: as they rise, the shape usually narrows.

## Why you should care
It shows the actual shape, including rear radiation, which the maps and beamwidth summarize. Useful for cardioid subwoofer designs and for checking what goes behind a speaker toward the wall.
""")

add("graph:polar_v", "Round polar plot in the vertical plane at chosen frequencies.", """
## What it is
The vertical version of the polar plot: up is the listening axis, the circle goes over the top and under the bottom of the speaker.

## Why you should care
Vertical behavior controls floor and ceiling reflections and how the sound changes when you stand up or sit down. Stacked sources and floor-firing mouths show their interference patterns here most clearly.
""")

add("graph:z", "Electrical impedance vs frequency: what the amplifier sees, and a fingerprint of the enclosure tuning.", """
## What it is
The driver's electrical impedance |Z| in ohms (and its phase) across frequency, as seen by the amplifier terminals. SimCaste computes it from the coupled driver-plus-air model, so the box's acoustic behavior is visible in it.

## How to read it
- **Sealed box**: one peak at the system resonance fc.
- **Ported box**: two peaks with a dip between them; the dip is the port tuning fb (the port does the work there, so the cone barely moves).
- **Quarter-wave / para-flex**: several peaks and dips, one pair per line resonance.
- The minimum above resonance (Zmin) is the hardest load for the amplifier.
- The rise at high frequency comes from the voice-coil inductance Le.

## Why you should care
- It is the quickest check that a box is tuned where you intended: the impedance dip of a ported box is fb.
- It tells you whether your amplifier can drive the load safely (watch Zmin with multiple drivers in parallel).
- Passive crossover design needs it.

## Watch out for
Big peaks are not a problem for amplifiers (less current), but they make passive crossovers behave differently than the "nominal" impedance suggests.
""")

add("graph:nyquist", "Impedance drawn as a curve in the R-jX plane. Resonances become loops; useful for experts.", """
## What it is
A Nyquist (locus) plot: the real part of the impedance (resistance) horizontally, the imaginary part (reactance) vertically, traced across frequency.

## How to read it
Every resonance draws a loop. A sealed box shows one large circle; a ported box two loops. Loop size relates to how strongly the resonance is excited, and its position relates to the damping.

## Why you should care
It separates closely spaced resonances that overlap in the magnitude plot and is handy for matching models to measurements. Most users can ignore it.
""")

add("graph:current", "Amplifier current per frequency at the chosen drive. Peaks where the impedance dips.", """
## What it is
The current (amps) flowing into the driver at the chosen drive voltage. It is voltage divided by impedance.

## Why you should care
Amplifiers are limited by current as well as voltage. Low-impedance dips draw the most current; that is where an amplifier clips or protects first, and where speaker cables waste the most power.
""")

add("graph:epower", "Electrical power the driver draws vs frequency (real watts and apparent power).", """
## What it is
The power delivered by the amplifier at each frequency at the chosen drive: the real power (turned into heat and sound) and the apparent power (what the amplifier must supply including the reactive part).

## Why you should care
It shows where in the spectrum the amplifier works hardest, and lets you compare the heat load of different designs at the same output level.
""")

add("graph:eff", "Share of electrical power turned into sound, in %. Typical speakers are only 0.5-2 % efficient.", """
## What it is
Acoustic output power divided by electrical input power, in percent.

## How to read it
Hi-fi speakers are about 0.3-1 % efficient; pro woofers on horns and well-loaded quarter-wave designs reach 5-20 % over their band. Peaks show where box resonances help the driver radiate.

## Why you should care
It is the honest measure of what a box design gains. A para-flex or horn can multiply the efficiency in its band, which is why they play so loud for their amplifier size.
""")

add("graph:x", "How far the cone travels (peak mm) at the chosen drive. Compare with the Xmax line.", """
## What it is
The peak excursion of the cone, in millimetres one way, at each frequency for the current drive level.

## How to read it
- Sealed boxes: excursion rises steadily toward low frequencies and flattens below fc.
- Ported boxes: a deep dip at the tuning fb (the port does the work), and a steep rise below fb where the port no longer loads the cone; this is why a high-pass filter is essential.
- Quarter-wave and para-flex designs: dips at each line resonance.
- The Xmax line shows the linear limit.

## Why you should care
In the bass, excursion is usually the first limit you hit, long before amplifier power or heat. If the curve crosses Xmax, either turn down, add a high-pass filter, or pick a driver with more displacement (Sd × Xmax).

## Watch out for
This is for the drive voltage set in the Drive panel. Raise the voltage to see your real use case (+6 dB = double the excursion).
""")

add("graph:v", "Cone velocity vs frequency. Related to how much air the cone pushes at each pitch.", """
## What it is
The peak velocity of the cone in meters per second.

## Why you should care
Cone velocity times area is the volume velocity of the cone, which is what radiates sound at low frequencies. It peaks at resonances; comparing it with the port velocity shows which source does the work in each band.
""")

add("graph:acc", "Cone acceleration vs frequency. In the bass, radiated pressure follows the acceleration.", """
## What it is
The peak acceleration of the cone. For a small source at low frequency, the radiated pressure is proportional to the volume acceleration, so this graph resembles the cone's own contribution to the SPL.

## Why you should care
It is a physics-oriented view used to understand why output rises or falls: flat acceleration = flat output from the cone. Most users can stay with SPL and excursion.
""")

add("graph:port_v", "Peak air speed in the port or line mouth. Above ~17 m/s you will hear chuffing.", """
## What it is
The peak air velocity in each port or line mouth (marked with a probe), in meters per second, at the chosen drive level. SimCaste measures it from the simulated air flow inside the duct.

## How to read it
- It peaks near the port tuning or the line resonance.
- Around 15-20 m/s audible noise (chuffing, whistling) and compression start for round flared ports; straight-edged slots start a little earlier.
- The line drawn on the graph marks the usual noise threshold.

## Why you should care
Port noise is one of the most audible flaws of vented boxes at high levels. If the curve crosses the line, enlarge the port area (and lengthen it to keep the tuning), flare the ends, or use a slot along a wall.

## Watch out for
Air speed scales with drive: +6 dB of level doubles it. Check at the power you actually intend to use.
""")

add("graph:port_mach", "Port air speed as a fraction of the speed of sound. Above ~0.05 Mach, non-linear losses grow.", """
## What it is
The port's peak air velocity divided by the speed of sound (343 m/s). 0.05 Mach ≈ 17 m/s.

## Why you should care
Acoustic engineers use Mach number because non-linear port behavior (turbulence, compression, jetting) scales with it. Keep it below about 0.05 for clean output, and well below 0.1 at all costs.
""")

add("graph:port_cone", "How much of the output comes from the port(s) vs the cone, per frequency.", """
## What it is
The level contributed by each port or line mouth compared with the total output.

## How to read it
Near the tuning the port provides almost all the bass; an octave above it its contribution has fallen far, and the cone takes over. In a para-flex, the shared mouth carries both line resonances.

## Why you should care
It explains the shape of the SPL curve and shows where port resonances (higher pipe modes) leak into the midrange, which you might want to damp.
""")

add("graph:line_p", "Pressure along the length of a quarter-wave line vs frequency: standing waves made visible.", """
## What it is
A map: position along the line (from the closed end or driver to the mouth) vertically, frequency horizontally, color = pressure level. It comes from the line probes (automatic in wizard boxes; trace your own for imports).

## How to read it
- At the quarter-wave resonance, pressure is maximal at the closed end and minimal at the mouth.
- Higher modes (3/4 wave, 5/4 wave…) show additional pressure maxima along the line at roughly 3, 5, 7 times the fundamental.
- Bright spots far from the mouth at mid frequencies show where damping material is most effective (stuff at pressure maxima of the unwanted modes).

## Why you should care
It is the best tool for understanding and damping quarter-wave and para-flex designs: you can see which modes exist, where they peak, and whether your stuffing or a driver offset (placing the driver along the line) suppresses them.
""")

add("graph:line_u", "Air velocity along the line vs frequency. Velocity peaks are where the air moves most.", """
## What it is
Like the line pressure map, but showing the air particle velocity along the line.

## How to read it
Velocity is high where pressure is low and vice versa. The mouth of a quarter-wave line is a velocity maximum at resonance.

## Why you should care
Fibrous damping works by friction on moving air, so it is most effective where the velocity of the unwanted modes is high. Combine this map with the pressure map to place stuffing smartly.
""")

add("graph:interior", "Pressure at interior probes vs frequency: how hard the air inside is working.", """
## What it is
The sound pressure level at each interior probe you placed (or the automatic ones).

## How to read it
Inside a box, pressure is usually 20-40 dB higher than outside at low frequency. Peaks show internal resonances (standing waves between parallel panels, line modes).

## Why you should care
High internal pressure at a particular frequency drives the panels into vibration (cabinet resonances you hear as coloration). It also guides bracing and damping placement.
""")

add("graph:maxspl", "Loudest clean output per frequency, limited by excursion (Xmax), power, or port air speed.", """
## What it is
For every frequency, the highest SPL the system can produce before the first limit is reached: cone excursion reaching Xmax, the amplifier power or the driver's thermal rating, or port air speed reaching the noise threshold. The graph shows which limit applies where.

## How to read it
- In the deep bass the excursion limit usually dominates, so the curve rises steeply with frequency.
- Around the port or line tuning the cone barely moves, so the power limit takes over (a high plateau), unless the port air speed limit comes first.
- The label tells you which limit is active.

## Why you should care
Sensitivity says how loud it is at 2.83 V; max SPL says how loud it can get. Two subs with the same response can differ by 10 dB in maximum output. This is the graph for "will it be loud enough?".

## Watch out for
It is a small-signal estimate: real drivers compress a few dB before Xmax (heating, suspension non-linearity). Treat it as a ceiling, not a target.
""")

add("graph:thd", "Overtones the speaker adds when driven hard: total (THD), 2nd and 3rd harmonic, in percent.", """
## What it is
When a speaker is pushed hard, its motor and suspension stop behaving like a perfect spring and magnet. The cone then moves a little differently from the signal, and the speaker adds overtones that were not in the music: the **2nd harmonic** (H2, one octave up), the **3rd harmonic** (H3, an octave and a fifth up) and higher ones. **THD** (total harmonic distortion) adds them all up, as a percentage of the sound you asked for.

## Where the data comes from
This graph does not need a new simulation, but it needs a stored large-signal result. Open **Deeper analysis ▸ Large-signal behavior…** and run **Distortion at one level (stepped sine)** or **Compression vs level**. The results are saved with the run and appear here: the main level with H2 (dashed) and H3 (dotted), and THD at every other stored level.

## How to read it
- Below 1 % (the lower dotted line) distortion is very hard to hear on music.
- Around 3-10 % in the deep bass is common for small woofers at high level; above 10 % (the orange line) it sounds rough.
- H2 is the softer, "warm" kind; H3 and higher sound harsher, so a curve where H3 dominates is worse than the THD number alone suggests.
- Distortion usually rises steeply below the box tuning, where the cone moves the most: a high-pass filter helps there.

## Watch out for
The large-signal data (Bl(x), Kms(x), Le(x)) may be generic shapes labelled ESTIMATED when the driver has no measured curves; then treat these numbers as a rough guide, not a datasheet. See [[ls:distortion]] for what the numbers mean in detail.
""")

add("graph:vmax", "Highest drive voltage per frequency before a limit is reached. Useful for amp and limiter settings.", """
## What it is
The maximum input voltage at each frequency before excursion, power or port speed limits are hit.

## Why you should care
It translates directly into amplifier and limiter settings: if the safe voltage at 30 Hz is 20 V, a limiter or high-pass filter should keep the low bass below that. It also shows how much amplifier you really need.
""")

add("graph:impulse", "The speaker's reaction to a single click: how cleanly and quickly it starts and stops.", """
## What it is
The output in time when the input is an infinitely short click (computed from the frequency response by an inverse Fourier transform).

## How to read it
- A sharp single spike followed by quick settling is ideal.
- Long ringing after the main peak shows resonances (box, port, line).
- Bass-limited systems (like subwoofers) always have a long, smooth tail because they cannot reproduce the short click.

## Why you should care
It shows time-domain behavior that is hidden in magnitude graphs: ringing resonances and delayed arrivals (a port mouth far from the driver).

## Watch out for
The simulated range is limited, so the impulse is band-limited and has some pre-ringing from the windowing. Compare designs with the same settings rather than reading absolute shapes.
""")

add("graph:step", "Response to a sudden constant push: shows timing, polarity and how drivers/ports line up.", """
## What it is
The output when the input jumps from zero to a constant value and stays there (integral of the impulse).

## How to read it
- A clean rising edge that decays smoothly is good. Speakers cannot hold a constant pressure, so the response always falls back to zero; bass-limited systems fall faster.
- Separate humps show sources arriving at different times (a port or line mouth arriving after the cone, or a woofer after a tweeter).
- An upside-down start shows inverted polarity.

## Why you should care
It is the most intuitive time-domain view for checking alignment between sources: ideally everything arrives together and in the same direction.
""")

add("graph:etc", "Energy-time curve: the envelope of the impulse in dB, showing how quickly energy dies away.", """
## What it is
The envelope (magnitude) of the impulse response on a decibel scale versus time.

## How to read it
The fast initial drop is good; plateaus or late bumps show stored energy (resonances) or delayed sources.

## Why you should care
It makes small late arrivals and slow decays visible that are lost in the linear impulse plot. Useful for judging how "clean" a line or port design is in time.
""")

add("graph:csd", "Waterfall: how each frequency dies away over time after the signal stops. Long ridges = resonances.", """
## What it is
A cumulative spectral decay (CSD) plot: a stack of frequency responses taken at successive moments after the signal stops, drawn as a 3D waterfall.

## How to read it
- Frequencies that decay quickly drop away to the front.
- Long ridges that stay high for a long time are resonances storing energy: box modes, port and line resonances, cone breakup.

## Why you should care
Two speakers with the same frequency response can sound very different if one rings. The waterfall shows that ringing directly and is the best tool for judging damping in lines and para-flex designs.
""")

add("graph:csd_map", "Spectral decay shown as a flat color map: frequency vs time, color = level.", """
## What it is
The same information as the waterfall, drawn from above as a color map: frequency horizontally, time vertically, color = level.

## Why you should care
Easier to read precise decay times than the 3D waterfall. Long bright streaks upward are resonances that keep ringing.
""")

add("graph:field", "The simulated pressure in a slice through the air, animated. Shows standing waves and radiation.", """
## What it is
A section through the 3D air domain colored by pressure at a stored frequency, optionally animated in time. The Design view's Show pressure bar offers the same, with a frequency slider.

## How to read it
Pink is compression, blue is suction, black is rest. Inside a box you see standing-wave patterns; outside, the waves radiating away. Resonances look like simple, strong patterns.

## Why you should care
It builds intuition: you can literally see a port breathing, a quarter-wave line's pressure maximum at its closed end, or a para-flex's two lines working together.
""")

add("graph:balloon", "3D shape of the radiation at one frequency: distance from center = level in that direction.", """
## What it is
A 3D surface around the speaker where the distance from the center in each direction is the level radiated that way, at a chosen frequency. It needs the full-sphere far field.

## How to read it
A sphere means omnidirectional (typical for bass). As frequency rises the balloon stretches forward; lobes and dents show interference.

## Why you should care
It shows the complete radiation, including up, down and behind, in one picture. Great for cardioid designs, floor-firing mouths and understanding where reflections will come from.
""")
