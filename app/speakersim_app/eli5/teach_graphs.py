"""Teaching pages for every Analysis graph: full rewrites of the short ones, plus 'Try this' exercises
and diagrams for the rest. Each graph page also shows its real screenshot (theme/help/graph_<id>.png),
added automatically by the Help Center."""
from . import DEEP, deep, img, related


def more(key, text):
    DEEP[key] = DEEP.get(key, "").rstrip() + "\n\n" + text.strip()


# ====================================================================== summary + frequency response
more("graph:dashboard", """
## Example
A 12-inch ported subwoofer might show: sensitivity 88 dB, F3 37 Hz, F10 28 Hz, Zmin 5.4 Ω, Fb 38 Hz. Read that as: "about average loudness, solid bass to the high 30s, usable output into the high 20s, an easy load for any amplifier, tuned near 38 Hz".

> **Try this:** run the same design twice with a different port length (or box size), pick the second run, and tick the first under **Compare with**. The tiles show both values side by side.
""")
related("graph:dashboard", "metric:sensitivity", "metric:f3", "metric:ripple", "metric:zmin", "metric:tuning fb", "metric:max spl")

more("graph:spl", """
@img concept_spl_reading | The features to look for in any frequency response.

> **Try this:** under **Placement** in the Setup tab, switch from Free space to Floor, then to Corner, and run again. Compare the three runs. The bass rises by several dB each time, because the hard surfaces act as mirrors. That is why a subwoofer in a corner sounds so much bigger.
""")
img("graph:spl", ("concept_boundaries", "Boundaries add bass. The placement presets model this with mirror images."))
related("graph:spl", "guide:reading", "graph:phase", "graph:maxspl", "metric:f3", "view:smoothing", "setup:placement")

more("graph:phase", """
@img concept_phase | Phase is the timing of a wave, as a fraction of a 360° cycle.

> **Try this:** in the Drive panel, add a delay of 2 ms to one driver and watch the phase curve start to spin faster with frequency. A pure delay is a straight line on a linear frequency axis; on the log axis it curves steeply upward.
""")
related("graph:phase", "graph:phase_u", "graph:gd", "drive:delay", "drive:polarity", "guide:acoustics")

more("graph:phase_u", """
> **Try this:** open Phase and Phase (unwrapped) side by side (layout 1×2). Every jump on the wrapped graph is just the curve crossing ±180°; the unwrapped curve shows there is really no jump at all.
""")
related("graph:phase_u", "graph:phase", "graph:gd")

more("graph:gd", """
@img concept_time_domain | A ported box's extra bass comes with more delay and ringing near its tuning.

> **Try this:** compare a sealed and a ported version of the same design (the wizard makes this quick). The ported one shows a bigger group-delay hump near Fb: deeper bass, paid for in timing.
""")
related("graph:gd", "graph:phase", "graph:step", "graph:impulse", "type:ported")

# ====================================================================== directivity
more("graph:spin", """
@img concept_polar | How directivity changes with frequency: wide in the bass, narrower in the treble.

> **Try this:** spinorama curves need the full far-field sphere. Turn on **Full-sphere points** (Simulation page ▸ More options) before running. For a subwoofer they all lie on top of each other (it radiates the same in all directions); for a midrange you will see sound power fall below on-axis as frequency rises.
""")
related("graph:spin", "graph:er", "graph:di", "graph:power", "graph:beam", "sweep:sphere")

deep("graph:er", """
## In plain words
In a room, you hear the speaker's direct sound first, then the same sound bouncing once off the floor, ceiling and side walls. Those **early reflections** arrive a few milliseconds later and strongly colour what you hear. This graph shows what the speaker sends in each of those directions.

## What it is
Part of the CTA-2034 spinorama. SimCaste averages the far-field response over the angles that, in a typical room, hit:
- the **floor** (below the listening axis),
- the **ceiling** (above),
- the **front wall** (behind),
- the **side walls** (left and right),
- the **rear wall** (to the side and back).
The "Early reflections" curve is the combination; each individual bounce is also drawn.

## How to read it
- The curves should be smooth and roughly parallel to the on-axis response, just a little lower. Then the reflections have the same "tone" as the direct sound, and the speaker sounds natural in a room.
- A dip or peak in one reflection direction (for example the floor bounce) that isn't in on-axis means that bounce sounds different from the direct sound.
- At low frequencies everything overlaps: bass goes everywhere.

## Example
A woofer playing up to 300 Hz will show all reflection curves almost identical. A midrange to 2 kHz will show the rear-wall curve dropping several dB above a few hundred hertz, because the box blocks sound from going backwards.

## Why you should care
Listening tests (Toole, Olive and others) show that a smooth early-reflection curve is one of the best predictors of a speaker that people like.

## Watch out for
Needs the full far-field sphere ([[sweep:sphere]]). The room geometry assumed is the CTA-2034 average, not your room.
""")
img("graph:er", ("concept_boundaries", "Reflections off hard surfaces behave like mirror-image speakers."))
related("graph:er", "graph:spin", "graph:di", "graph:power", "sweep:sphere")

more("graph:di", """
> **Try this:** pick a driver that is large compared with the wavelength at the top of your range (for example a 12-inch woofer at 800 Hz, where the wavelength is about 43 cm). The DI rises steadily as the cone starts to beam: about 0 dB in the deep bass (sound goes everywhere equally), then higher.
""")
img("graph:di", ("concept_polar", "Directivity grows with frequency as the source gets large compared with the wavelength."))
related("graph:di", "graph:spin", "graph:power", "graph:beam", "graph:polar_h")

deep("graph:power", """
## In plain words
Imagine wrapping the speaker in a giant balloon and adding up **all** the sound leaving through it, in every direction. That total is the sound power. In a room, everything that doesn't come straight to your ears bounces around and eventually reaches you, so the sound power decides the room's overall "tone".

## What it is
The total acoustic power radiated over the whole sphere, shown in dB as an equivalent SPL (the level an omnidirectional source with the same power would make at 1 m). SimCaste integrates the far-field pressure over the full sphere of directions.

## How to read it
- At low frequencies the speaker radiates evenly, so sound power follows the on-axis response.
- Where the speaker starts to beam (higher frequencies, big cones), sound power falls below on-axis. The gap is the [[graph:di|directivity index]].
- Dips in sound power that are not in on-axis often mean cancellation between sources in some directions (for example a driver and a port far apart).

## Example
A sealed 10-inch woofer: sound power equals on-axis up to about 200 Hz, then sinks a few dB below it by 800 Hz as the cone beams.

## Why you should care
- In-room bass and the overall tonal balance follow the sound power.
- A speaker with smooth sound power sounds consistent wherever you sit.

## Watch out for
Needs the full far-field sphere ([[sweep:sphere]]) turned on before the run; otherwise the graph is greyed out. It is computed in free space; room boundaries are not included in this curve.
""")
related("graph:power", "graph:di", "graph:spin", "graph:balloon", "sweep:sphere")

deep("graph:beam", """
## In plain words
How wide is the "cone of sound" in front of the speaker? Beamwidth is the angle between the two directions where the sound has fallen **6 dB** (to half the pressure) compared with straight ahead.

## What it is
For every frequency SimCaste looks along the horizontal and vertical polar arcs and finds where the level first drops 6 dB below on-axis. The full angle between those two points is the beamwidth, in degrees.

## How to read it
- **360° (or a flat line at the top)**: the speaker never drops 6 dB in any direction. It is omnidirectional, which is normal for bass.
- **Falling curve**: the sound gets narrower as frequency rises, because the cone becomes large compared with the wavelength.
- **Horizontal and vertical curves differ** when the box or driver layout is not symmetric (for example two drivers stacked vertically).

## Example
A 6.5-inch driver: 360° up to about 400 Hz, then narrowing to around 140-180° at 800 Hz. A 12-inch woofer starts narrowing at a lower frequency.

@img concept_polar | Bigger cones and higher frequencies give narrower beams.

## Why you should care
- Choose crossover points where two drivers have similar beamwidth, so the sound's "spread" doesn't jump at the crossover.
- Narrow beamwidth reduces wall reflections but shrinks the sweet spot.

## Watch out for
Small wobbles come from side lobes and the angular resolution of the polar arcs.
""")
related("graph:beam", "graph:polar_h", "graph:hmap", "graph:di")

deep("graph:hmap", """
## In plain words
A heat map that shows, at a glance, how the sound changes as you walk around the speaker. Bright = as loud as on-axis; darker = quieter.

## What it is
The horizontal polar response normalised to on-axis, for every frequency and angle:
- **x-axis**: frequency (log scale).
- **y-axis**: horizontal angle, from −180° (behind on one side) through 0° (on-axis) to +180°.
- **Colour**: level relative to on-axis, in dB (the colour bar on the right). 0 dB is bright; −30 dB is dark.

## How to read it
- **All bright**: the speaker sends the same sound in every direction (normal in the bass).
- **Bright band narrowing around 0° toward the right**: beaming as frequency rises.
- **Dark "fingers" off to the sides**: cancellations (nulls), for example between two drivers, or a driver and its port.
- **Symmetrical top and bottom** is expected for a centred driver.

## Example
The screenshot shows a para-flex mid: fully bright below about 300 Hz, then the sides and rear darken above 400 Hz as the cone starts to beam.

## Why you should care
Smooth, gradually narrowing contours mean a speaker that sounds consistent off-axis and blends well with the room. Sudden dark spots or bright "wings" mean uneven off-axis sound.

## Watch out for
The map is normalised, so a peak in the on-axis response does not show here. Use it together with [[graph:spl]].
""")
related("graph:hmap", "graph:vmap", "graph:polar_h", "graph:beam", "graph:balloon")

deep("graph:vmap", """
## In plain words
The same heat map as the horizontal one, but walking **over and under** the speaker instead of around it.

## What it is
The vertical polar response, normalised to on-axis:
- **x-axis**: frequency (log).
- **y-axis**: vertical angle (−180° below/behind through 0° on-axis to +180° above/behind).
- **Colour**: dB relative to on-axis.

## How to read it
- With drivers stacked vertically, the vertical map shows **lobing**: bright and dark bands that tilt with frequency, because the distance to each driver changes as you move up or down.
- Ports or line mouths far from the driver add their own pattern in the bass where both play.
- An asymmetric map (top different from bottom) is normal for a box that is not symmetric top to bottom.

## Why you should care
Vertical behaviour decides how the floor and ceiling reflections sound, and how much the sound changes when you stand up.

## Watch out for
As with the horizontal map, on-axis peaks are hidden by the normalisation.
""")
related("graph:vmap", "graph:hmap", "graph:polar_v", "graph:er")

deep("graph:polar_h", """
## In plain words
Stand in a circle around the speaker, seen from above, and note how loud it is at every angle, for one frequency. Draw those levels as a shape: that is the horizontal polar plot.

## What it is
A round graph for the frequencies you choose:
- **Angle**: 0° at the top is on-axis (the pink listening arrow). The angles run all the way round.
- **Radius**: level in dB, normalised so the loudest direction touches the outer ring.
- One curve per frequency; type frequencies in the box above the graph (press Enter to add; leave it empty to reset to the defaults).

## How to read it
- **A circle**: equal in all directions (omnidirectional).
- **A heart shape (cardioid)**: louder in front, quieter behind. Typical for a box once the wavelength is close to the box size.
- **A narrow lobe**: beaming. Small side lobes can appear.

@img concept_polar | Typical patterns at three frequencies.

## Example
The screenshot: a para-flex mid at 75, 158, 368 and 800 Hz. The low frequencies are nearly circles; 800 Hz has pulled in at the back.

## Why you should care
The pattern at your crossover frequency should be similar for both drivers. Wide patterns light up the room; narrow ones focus on the listener.

> **Try this:** type the crossover frequency into the box (for example 80) and press Enter to add it as a curve.
""")
related("graph:polar_h", "graph:polar_v", "graph:hmap", "graph:beam", "setup:axis")

deep("graph:polar_v", """
## In plain words
The same as the horizontal polar plot, but you walk the circle **vertically** (over the top of the speaker and under it), for one frequency at a time.

## What it is
- **0° at the top** is on-axis; +90° is straight up, −90° straight down.
- **Radius**: dB, normalised to the loudest direction.
- Choose frequencies in the box above the graph.

## How to read it
- Stacked drivers or a port far from the driver make the vertical pattern lopsided or lobed where they overlap in frequency.
- A pattern that tilts up or down means the sound is aimed above or below the listener at that frequency (often from crossover delay between drivers).

## Why you should care
The vertical pattern controls floor and ceiling reflections and how the sound changes between sitting and standing.
""")
img("graph:polar_v", ("concept_polar", "Polar patterns at different frequencies."))
related("graph:polar_v", "graph:polar_h", "graph:vmap", "drive:delay")

# ====================================================================== electrical
more("graph:z", """
@img concept_impedance | An annotated impedance curve of a ported box.

> **Try this:** make the port longer (lower Fb) and re-run. The dip between the two impedance peaks moves down with the tuning. That's how builders check a port's real tuning by measurement.
""")
related("graph:z", "graph:nyquist", "metric:zmin", "metric:z peak", "param:Re_ohm", "param:Le_mH")

deep("graph:nyquist", """
## In plain words
Another way to draw impedance. Instead of "size vs frequency", it plots the two parts of the impedance against each other: the **resistive** part (that turns power into heat and sound) to the right, and the **reactive** part (that only stores and returns energy) up or down. Frequency runs along the curve.

## What it is
- **x-axis**: resistance R (Ω).
- **y-axis**: reactance X (Ω). Positive means springy/inductive; negative means mass-like/capacitive.
- The curve starts at low frequency, near R = Re, and moves as frequency rises.

## How to read it
- **Each resonance draws a loop** (a circle-like shape). A sealed box draws one loop; a ported box two; lines and para-flex several.
- **Bigger loops** mean stronger, higher-Q resonances.
- At high frequency the curve heads upward as the coil inductance [[param:Le_mH|Le]] takes over.

## Example
The screenshot: a ported box draws two loops (one per impedance peak), joined near the port tuning.

## Why you should care
It separates resonances that overlap in the ordinary impedance graph, and engineers use it to fit driver models to measurements.
""")
related("graph:nyquist", "graph:z", "param:Le_mH", "param:Re_ohm")

deep("graph:current", """
## In plain words
How much electrical current flows from the amplifier into the driver at each frequency, for the drive voltage you set.

## What it is
Current = voltage ÷ impedance, in amps (rms). SimCaste computes it from the coupled driver model at the [[drive:voltage|drive voltage]].

## How to read it
- It is the **upside-down of the impedance graph**: current is low where impedance peaks (resonances) and high where impedance dips (Zmin and the port tuning).
- The highest current happens near the impedance minimum. That's where the amplifier works hardest.

## Example
At 2.83 V into a 4 Ω woofer with Zmin ≈ 3.5 Ω, the current peaks near 0.8 A. Turn the voltage up tenfold and the current is tenfold too.

## Why you should care
- Amplifiers have current limits. Low-impedance dips at high levels can trip protection or cause distortion.
- The voice coil heats with current² × Re: that's the [[graph:maxspl|thermal limit]].

## Watch out for
It scales directly with the drive voltage; raise the voltage in the Drive panel to see real-world levels.
""")
related("graph:current", "graph:z", "graph:epower", "drive:voltage", "metric:zmin")

deep("graph:epower", """
## In plain words
How much power the amplifier actually delivers to the driver, frequency by frequency.

## What it is
- **Real power** (W): the part that becomes heat in the coil and sound in the air.
- **Apparent power** (VA): voltage × current, including the part that sloshes back and forth in the coil inductance and the driver's resonances without doing work.

## How to read it
- Real power peaks where the impedance is lowest (more current at the same voltage).
- Apparent power is always at least as high as real power; the gap is large near resonances, where the load is very reactive.
- Compare real power with the driver's [[param:power_aes_W|power rating]].

## Example
A 4 Ω woofer at 2.83 V draws about 2 W where the impedance is close to 4 Ω, and much less on the impedance peaks.

## Why you should care
It shows where in frequency the amplifier and voice coil are stressed, and helps choose a sensible amplifier size.
""")
related("graph:epower", "graph:current", "graph:eff", "param:power_aes_W", "graph:maxspl")

deep("graph:eff", """
## In plain words
Of all the electrical power going in, what fraction comes out as sound? Usually a surprisingly small amount: the rest heats the voice coil.

## What it is
Efficiency = radiated acoustic power ÷ real electrical input power, in percent.

## How to read it
- Typical hi-fi woofers are **0.2-1%** efficient; pro woofers 2-5%; horns more.
- Peaks occur where the box or port loads the cone best (around the tuning) and where the cone radiates most efficiently.
- It falls in the deep bass, where the cone moves a lot but the long waves load it poorly.

## Why you should care
Efficiency decides how much amplifier power you need and how much heat the driver must survive for a given loudness. 3 dB more sensitivity means half the amplifier power.

## Watch out for
Sound power needs the full far-field sphere for the most accurate value; without it SimCaste estimates it from the available data.
""")
related("graph:eff", "graph:epower", "metric:peak efficiency", "metric:sensitivity", "graph:power")

# ====================================================================== mechanical
more("graph:x", """
@img concept_excursion | Sealed vs ported cone travel. The ported box barely moves at Fb, but unloads below it.

> **Try this:** add a high-pass filter (Drive panel → High-pass, LR4, about 0.7 × Fb) and watch the excursion below the tuning collapse. That's the single most effective protection for a ported or line subwoofer.
""")
related("graph:x", "param:Xmax_mm", "param:Xmech_mm", "metric:max excursion", "graph:maxspl", "drive:hp")

deep("graph:v", """
## In plain words
How fast the cone moves back and forth, in metres per second (peak).

## What it is
Velocity = 2π × frequency × excursion. At low frequencies the cone moves far but slowly; at higher frequencies it moves a tiny distance very quickly.

## How to read it
- It peaks near the system resonance, where the cone moves most easily.
- In a ported box it shows a deep dip at the tuning frequency (the port takes over).
- Above resonance it falls gently, because the cone's mass resists fast changes.

## Why you should care
At low frequencies the sound comes from the **volume velocity**: cone velocity × cone area. So this graph is a direct picture of how hard the cone is "pumping air". Compare it with [[graph:port_v]] to see which source does the work in each band.

## Example
The screenshot: a dip in velocity at the port tuning (about 38 Hz), with peaks either side, matching the two impedance peaks.
""")
related("graph:v", "graph:x", "graph:acc", "graph:port_v", "graph:port_cone")

deep("graph:acc", """
## In plain words
How hard the cone is being shaken: its acceleration, in metres per second squared (peak).

## What it is
Acceleration = 2π × frequency × velocity. Above the driver's resonance the cone's acceleration is roughly constant with frequency. That is exactly why a piston in a box produces a flat SPL above resonance.

## How to read it
- **Flat region** (above resonance): the "mass-controlled" range, where SPL is flat too.
- **Falling to the left**: below resonance the suspension and box air hold the cone back, so acceleration (and SPL) drop.
- In a ported box there's a notch at the tuning frequency.

## Why you should care
It connects the mechanics to the sound: on-axis pressure from a small piston is proportional to its acceleration × area. It also shows the mechanical stress on the cone and glue joints at high levels.
""")
related("graph:acc", "graph:v", "graph:x", "graph:spl")

# ====================================================================== ports and lines
more("graph:port_v", """
> **Try this:** in the design wizard, make the port diameter smaller and watch the live air-speed prediction jump. Half the diameter means a quarter of the area and four times the air speed for the same air flow.
""")
img("graph:port_v", ("concept_helmholtz", "The air in the port is the moving mass of the Helmholtz resonator."))
related("graph:port_v", "graph:port_mach", "wiz:port_diameter", "metric:max air velocity", "graph:maxspl")

deep("graph:port_mach", """
## In plain words
The port air speed compared with the speed of sound (343 m/s). It's just another way of showing [[graph:port_v|port air velocity]], but one engineers use to set limits independently of units.

## What it is
Mach = peak port air velocity ÷ 343 m/s, shown in **percent** of the speed of sound. 5% is about 17 m/s.

## How to read it
- Below **3%** (≈10 m/s): quiet and linear.
- Around **5%** (≈17 m/s): audible chuffing and compression begin in a typical flared port. The labelled line marks this threshold.
- Above **10%**: strong noise, compression and turbulence; the simulated (linear) result is no longer realistic.
- The curve scales with the drive level: double the voltage, double the Mach number.

## Example
The screenshot (12-inch ported sub at 2.83 V): the curve peaks at about 1% near the tuning. Five times the voltage (about 14 V, roughly 50 W into 4 Ω) would reach the 5% line.

## Why you should care
Port noise ruins clean bass at high levels. If the curve crosses the line at the levels you need, make the port larger (and longer, to keep the tuning) or flare its ends.

## Watch out for
SimCaste is a linear simulation: it shows when you **reach** the limit, not what the distortion sounds like beyond it.
""")
related("graph:port_mach", "graph:port_v", "wiz:port_diameter", "graph:maxspl")

deep("graph:port_cone", """
## In plain words
Who makes the bass: the cone or the port? This graph shows how much of the total sound comes out of each port or line mouth, compared with everything together.

## What it is
SimCaste measures the air flow (volume velocity) through each port probe and estimates the sound it radiates as a simple point source (a monopole). That is plotted next to the total on-axis output.

## How to read it
- **Around the tuning frequency** the port output is close to the total: the port does most of the work and the cone barely moves.
- **Above tuning** the port output falls away and the cone takes over.
- **Below tuning** port and cone are out of phase and partly cancel, which is why the total falls steeply.
- In lines and para-flex designs the mouth contributes at several resonances.

## Example
The screenshot: the port curve meets the total near 38 Hz (Fb), then falls away above it.

## Why you should care
It shows whether the port is tuned where you want it, and where it might leak unwanted midrange (a port resonance that sticks out above the bass range).

## Watch out for
The port's radiation is estimated as a monopole, so it ignores baffle effects at the mouth. That is good in the bass, rougher at higher frequencies.
""")
related("graph:port_cone", "graph:port_v", "graph:spl", "view:contrib", "setup:probes")

more("graph:line_p", """
@img concept_standing_wave | In a quarter-wave line the pressure is highest at the closed end and lowest at the mouth.

> **Try this:** open Line pressure map and Line velocity map side by side. At each line resonance the pressure is highest exactly where the air speed is lowest, and the other way round. That's a standing wave.
""")
related("graph:line_p", "graph:line_u", "type:tl", "act:line_probe", "wiz:line_length")

deep("graph:line_u", """
## In plain words
How fast the air moves at every point along a transmission line, quarter-wave line or channel, for every frequency, shown as a heat map.

## What it is
- **x-axis**: frequency.
- **y-axis**: position along the traced line (from the start of the line probe to its end).
- **Colour**: air particle velocity (bright = fast).
Made from a line probe you trace through the channel (Setup → **Trace a line…**).

## How to read it
- Bright vertical bands are **resonances**: at those frequencies the air sloshes strongly.
- Along a band, bright spots are **velocity maxima** (anti-nodes) and dark spots are **nodes**. For a quarter-wave line the first resonance is brightest at the mouth.
- Higher resonances (3/4, 5/4 wavelength) show more bright and dark spots along the line.

@img concept_standing_wave | Air speed (blue) is greatest at the open mouth of a quarter-wave line.

## Why you should care
- **Where to put damping**: fibre or foam works best where the air moves fastest. Place it at velocity maxima of the resonances you want to tame.
- **Noise**: very high air speed near a narrow mouth can chuff, like a port.

## Watch out for
Needs a line probe. If the graph is greyed out, trace one first ([[act:line_probe]]).
""")
related("graph:line_u", "graph:line_p", "act:line_probe", "type:tl", "wiz:line_loss")

deep("graph:interior", """
## In plain words
A virtual microphone **inside** the box. It shows how loud the sound is at each interior probe you placed.

## What it is
SPL in dB at each [[act:point_probe|interior probe]]. Pressure inside a box is much higher than outside, often 130-150 dB in the bass at normal drive levels, because the air is squeezed in a closed space.

## How to read it
- In a sealed box the interior pressure is fairly flat in the bass, then falls above the first internal resonance.
- **Peaks** are internal standing waves (box modes, line resonances). If they leak out through a port or thin walls, they colour the sound.
- Comparing probes at different positions shows where a resonance is strongest.

## Example
A probe at the closed end of a transmission line shows big peaks at each line resonance, because the pressure is highest there.

## Why you should care
It helps you decide where to place damping material and find resonances that could excite the box walls.
""")
related("graph:interior", "act:point_probe", "setup:probes", "graph:line_p")

# ====================================================================== limits
more("graph:maxspl", """
@img concept_excursion | In the deep bass the cone's excursion is usually the first limit.

> **Try this:** add a high-pass filter in the Drive panel and watch the deep-bass part of the curve change. Then raise the port size in the wizard and see the port-velocity limit move up.
""")
related("graph:maxspl", "graph:vmax", "graph:x", "graph:port_v", "param:Xmax_mm", "param:power_aes_W")

deep("graph:vmax", """
## In plain words
How many volts you can send to the driver at each frequency before something hits its limit. It's the same information as [[graph:maxspl]], but as an amplifier setting instead of a loudness.

## What it is
For each frequency, SimCaste scales the drive voltage up until the first limit is reached. Each limit that applies is drawn as its own dashed curve, and the solid pink line is the lowest of them, which is the real maximum:
- **Excursion**: the voltage at which the cone reaches [[param:Xmax_mm|Xmax]].
- **Port velocity**: the voltage at which the port air reaches the noise threshold.
- **Thermal**: the voltage at which the coil reaches the driver's [[param:power_aes_W|power rating]] (when the driver has one).

## How to read it
- **A tall, narrow spike in the excursion curve** sits at a ported box's tuning frequency: the cone barely moves there, so it could take a huge voltage before reaching Xmax. Around the tuning the port is usually the real limit instead.
- **Low, flat values in the deep bass**: the cone runs out of travel early. A high-pass filter helps a lot.
- **Curves rising toward the right**: at higher frequencies the cone moves less per volt, so more voltage is allowed.

## Example
The screenshot (12-inch ported sub): the excursion curve spikes at about 38 Hz (Fb). The port-velocity curve is lowest around the tuning and rises steeply above it. The pink maximum stays around 15-40 V through the bass.

## Why you should care
It tells you how big an amplifier is useful, and where in frequency the system needs protecting (a high-pass filter or limiter).
""")
related("graph:vmax", "graph:maxspl", "graph:x", "graph:port_v", "drive:hp")

# ====================================================================== time domain
more("graph:impulse", """
@img concept_time_domain | Time-domain behaviour of sealed and ported boxes.

> **Try this:** run the same driver in a sealed enclosure and in a ported enclosure, and compare their impulses. The ported enclosure's has a longer tail: the port resonance rings on after the click.
""")
related("graph:impulse", "graph:step", "graph:etc", "graph:csd", "graph:gd")

deep("graph:step", """
## In plain words
What happens if the input suddenly jumps to a steady level and stays there? A perfect speaker would jump too and hold. A real one jumps, overshoots, swings back and settles. That settling is the step response.

## What it is
The output over time for a sudden step at the input, computed from the simulated frequency response (the running sum of the [[graph:impulse|impulse response]]).

## How to read it
- **A sharp rise** shows good high-frequency response.
- **Speakers can't hold a steady push**: any speaker with a bass roll-off returns to zero, because a cone in a box can't keep pushing the air one way forever. How fast it returns depends on the low-frequency roll-off.
- **Overshoot and swings below zero** come from resonances: sealed boxes settle quickly; ported, line and bandpass boxes swing more and longer.

@img concept_time_domain | The ported box's extra bass shows as a longer, deeper swing.

## Why you should care
It is the most intuitive picture of "tight" versus "boomy" bass, and of time alignment between drivers. In a well-aligned multi-way speaker the step looks like a single smooth rise and fall.

## Watch out for
The response is band-limited to the simulated range, so small ripples at the start are a mathematical side-effect, not real ringing.
""")
related("graph:step", "graph:impulse", "graph:gd", "graph:csd")

deep("graph:etc", """
## In plain words
When does the sound energy arrive, and how fast does it die away? The energy-time curve shows the level of the impulse response over time, in dB, so even quiet late arrivals become visible.

## What it is
The envelope of the impulse response (its overall "loudness" over time) on a logarithmic (dB) scale.

## How to read it
- **The main peak** is the direct sound.
- **A straight, steep decay** after the peak means clean, quickly dying output.
- **Bumps after the peak** are delayed arrivals: a port mouth or line exit further away than the cone, or a resonance building up and releasing energy.
- **A slow, sloping tail** is a resonance ringing on.

## Example
The screenshot (ported box): the main peak, then a regular series of small ripples decaying at a steady rate. That is the port resonance ringing.

## Why you should care
Delayed energy 10-20 dB below the main arrival can still be heard as smearing. The ETC makes it easy to spot.
""")
related("graph:etc", "graph:impulse", "graph:csd")

deep("graph:csd", """
## In plain words
A **waterfall** shows the frequency response at the moment the signal stops, and then again a little later, and later still, stacked like slices. You can see which frequencies die away immediately and which keep ringing.

## What it is
Cumulative spectral decay (CSD): SimCaste takes the impulse response, cuts it off at a series of later and later start times, and computes the frequency response of what's left each time. The slices are drawn one behind the other:
- **x-axis**: frequency.
- **y-axis**: level (dB).
- **Depth** (slice by slice, front to back): time after the signal stops.

## How to read it
- **Good**: the slices drop away quickly and evenly at every frequency.
- **Ridges** that stay high as you go back in time are **resonances** that keep ringing: box modes, port and line resonances.
- In the bass, everything decays slower, simply because a bass cycle lasts a long time (a 40 Hz cycle is 25 ms).

## Why you should care
A resonance that rings is heard as boom or hangover, even if it barely shows in the ordinary frequency response.

## Watch out for
The time resolution in the bass is limited by the physics (long cycles), so waterfalls of subwoofers always look slow. Compare designs with each other rather than against an ideal.
""")
related("graph:csd", "graph:csd_map", "graph:impulse", "graph:etc")

deep("graph:csd_map", """
## In plain words
The same information as the waterfall, seen from above as a heat map: how long each frequency keeps sounding after the signal stops.

## What it is
- **x-axis**: frequency.
- **y-axis**: time after the signal stops (ms), increasing upward.
- **Colour**: remaining level in dB (bright = still loud).

## How to read it
- Ideally the bright area hugs the bottom of the map: everything dies away fast.
- **Bright "flames" or columns reaching upward** are frequencies that keep ringing (resonances).
- The bass part is naturally taller, because low frequencies have long cycles.

## Example
The screenshot (ported box): the brightest, tallest column sits at the low end around the port tuning.

## Why you should care
Easier to read than a waterfall when you're hunting for exactly **which** frequency rings and for how long.
""")
related("graph:csd_map", "graph:csd", "graph:etc")

# ====================================================================== 3D
deep("graph:field", """
## In plain words
See the sound itself. A slice through the air, inside and around the box, coloured by the sound pressure, and animated so you can watch waves breathe in and out of the box at the frequency you choose.

## What it is
The 3D pressure field the simulation computed, shown on a **section plane**:
- **Frequency**: pick any stored frequency. With the **Transient** solver the slider continues above the 3D FEM limit, all the way to Stop, with fields from the [[eng:fdtd|transient solver]] (the label says which solver drew the picture).
- **Show**: *Pressure (animated)* plays one cycle over and over. Pink is compression (air squeezed), blue is suction. *SPL* shows the loudness in dB. *Phase* shows the timing (which parts move together).
- **Plane**: Side (YZ), Top (XZ) or Front (XY) cut, with a slider to move the cut through the box.
- **Cabinet**: show or hide the box walls.
- **Pause**: freeze the animation.

## How to read it
- **Uniform colour inside the box** (bass, sealed): the whole box breathes as one, acting as a spring.
- **Bands of pink and blue inside a line or box**: standing waves. Their spacing is half a wavelength.
- **Strong colour at a port mouth**: the port is radiating (around its tuning).
- **Outside**: sound spreading out in rings. Notice how it wraps around the box in the bass.

## Example
Try a transmission line at its first resonance: the pressure is highest (strongest colour) at the closed end and fades toward the mouth, a perfect quarter-wave.

@img field | Pressure around a para-flex at one frequency (from the welcome tour).

## Why you should care
It builds intuition no graph can: you can see why a fold resonates, where damping should go, and how a port and cone interact.

> **Try this:** in the Design view press **Show pressure** under the 3D view, then press the sweep button to step through the frequencies. Watch the standing waves form in the line as the frequency rises.
""")
related("graph:field", "field:show", "field:freq", "field:mode", "field:scale", "field:sweep", "sweep:snap")

deep("graph:balloon", """
## In plain words
A 3D picture of where the sound goes. Imagine the speaker in the middle of a rubber balloon that bulges out where the sound is loud and pulls in where it is quiet.

## What it is
The far-field level in every direction at one frequency:
- **Shape (radius)** and **colour** both show the level, relative to the loudest direction.
- **The cabinet** sits in the middle, turned the way it stands in the room (shrunk to fit: the balloon shows directions, not distances). Untick **Cabinet** to see the balloon alone.
- **Frequency slider**: choose the frequency.
- **Range** slider (3 to 40 dB): how far below the maximum the smallest radius goes. Small ranges exaggerate small differences.
- The white arrow is the listening axis.

## How to read it
- **A ball**: omnidirectional. Normal for bass, when the box is small compared with the wavelength.
- **An apple or heart shape**: louder in front, a dent at the back.
- **A forward-pointing lobe**: beaming at high frequencies. Side lobes or dents show cancellations.

## Example
The screenshot: a para-flex mid at 800 Hz. It is still fairly round, with the front (on-axis) direction loudest and the sides starting to darken. At 200 Hz it is a perfect ball.

## Why you should care
It shows directivity in all directions at once, which neither horizontal nor vertical polars can do alone.

## Watch out for
Needs the full far-field sphere turned on before the run ([[sweep:sphere]]).
""")
related("graph:balloon", "graph:polar_h", "graph:hmap", "graph:power", "sweep:sphere")

# ====================================================================== 3D landscapes
from ..explain_kb import T as _T, _t as _tt  # noqa: E402
from . import add  # noqa: E402

for key, title, plain in (
    ("graph:csd3d", "Waterfall (3D)", "The waterfall as a real 3D landscape you can orbit: how each frequency dies "
                                      "away after the sound stops."),
    ("graph:hmap3d", "Horizontal directivity (3D)", "How loud the speaker is at every horizontal angle and frequency, "
                                                    "shown as a landscape: the ridge is straight ahead."),
    ("graph:vmap3d", "Vertical directivity (3D)", "The same landscape for the vertical plane: over and under the "
                                                  "speaker."),
    ("graph:line3d", "Line pressure (3D)", "The pressure all along a traced line or channel at every frequency, as a "
                                           "landscape: each peak is a standing wave."),
):
    if key not in _T:
        _tt(key, title, plain, "", "")

COMMON = """
## Moving around
- **Drag** to orbit, **scroll** to zoom, **right-drag** to pan. **Reset view** returns to the starting angle.
- **Range** sets how many dB below the highest point are shown (anything lower sits on the floor).
- **Height** stretches or flattens the landscape, to make small differences easier to see.
- The axes are labelled with their real values and units: frequency along the front, the second axis along the left, level up the back-right post and on the colour bar.
"""

add("graph:csd3d", "Spectral decay in 3D: frequency across, time stepping toward you, level as height.", """
## In plain words
Imagine the frequency response printed on a card. Now print it again a few milliseconds after the music stops, and again a little later, and stand the cards one behind the other. That is a **waterfall**. Frequencies that die away at once disappear after the first card; frequencies that **ring** stick up card after card.

## How to read it
- **Frequency** runs left to right along the front (log scale).
- **Time** steps toward you: the back ridge is the full response (time 0), each ridge in front of it is a little later.
- **Height and colour** are the level, in dB below the peak.
- A thin white line traces each time slice, like a printed waterfall.
- The time axis stops where everything has decayed below the floor, so you see only the part that matters.

## What to look for
- **Clean**: the ridges drop away quickly and evenly at every frequency.
- **A ridge that stays high toward the front** is a resonance that keeps ringing: a port, a line resonance or a box mode.
- In the bass everything decays slower, simply because a bass cycle is long (a 40 Hz cycle lasts 25 ms). Compare designs with each other rather than with a perfect ideal.
""" + COMMON + """
> **Try this:** run the same driver in a sealed enclosure and in a ported enclosure, and compare their waterfalls. The ported enclosure's keeps a ridge going near its tuning frequency.
""")
related("graph:csd3d", "graph:csd", "graph:csd_map", "graph:impulse", "graph:etc")

for key, plane in (("graph:hmap3d", "horizontal"), ("graph:vmap3d", "vertical")):
    add(key, f"{plane.capitalize()} directivity as a landscape: angle across, frequency across, level as height.", f"""
## In plain words
The {plane} polar map, lifted into 3D. Walk round the speaker ({'left and right' if plane == 'horizontal' else 'over and under'}) and up the frequency range: the height of the landscape is how loud it is, compared with straight ahead.

## How to read it
- **Frequency** runs left to right along the front.
- **Angle** runs front to back along the left edge (0° is on-axis; ±180° is behind).
- **Height and colour**: dB relative to on-axis. The flat plateau is "as loud as on-axis"; valleys are quieter directions.
- **White contour lines** mark −3, −6 and −10 dB: the −6 dB line is the edge of the beamwidth.

## What to look for
- **A wide, flat plateau in the bass**: the speaker sends the same sound everywhere (normal).
- **The plateau narrowing into a ridge toward high frequencies**: the speaker starts to beam.
- **Holes or sudden valleys**: cancellations between sources (two drivers, or a driver and its port).
- Smooth, gradually narrowing contours mean even off-axis sound.
""" + COMMON + """
> **Try this:** turn the view so you look straight down: you get the flat polar map back, with the contour lines showing the beamwidth.
""")
    related(key, "graph:hmap" if plane == "horizontal" else "graph:vmap", "graph:beam", "graph:balloon",
            "graph:polar_h" if plane == "horizontal" else "graph:polar_v", "sweep:sphere")

add("graph:line3d", "Pressure along a traced line at every frequency, as a landscape of standing waves.", """
## In plain words
The line pressure map in 3D. Along the left edge is the position inside the line, from its start to the mouth; along the front is frequency; the height is how loud the pressure is at that point. Every resonance of the line shows up as a ridge, and the peaks along a ridge are where the air is squeezed hardest.

## How to read it
- **Frequency** runs left to right along the front.
- **Position along line** runs from the start of the traced line (front) to its end (back).
- **Height and colour**: SPL inside the line, in dB.

## What to look for
- **Ridges** at the line's resonances: the first (quarter-wave) has one peak at the closed end; higher ones have more peaks and valleys along the line.
- **Valleys (nodes)** are where the pressure stays still and the air moves fastest. Damping material works best near the velocity maxima, between the pressure peaks.
""" + COMMON + """
> **Try this:** open the Line velocity map next to it: velocity peaks sit exactly where these pressure valleys are.
""")
related("graph:line3d", "graph:line_p", "graph:line_u", "act:line_probe", "type:tl")
