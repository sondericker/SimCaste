"""Box types, wizard controls, metrics, placement, setup, simulation settings, drive and graph tools."""
from . import add, related

# ------------------------------------------------------------------ box types
add("type:sealed", "Air-tight enclosure: 12 dB/oct roll-off, tight and forgiving. Needs the most excursion per dB of bass.", """
## How it works
The back wave of the cone is trapped in a closed box. The trapped air acts as an extra spring behind the cone, raising its resonance to fc and controlling its movement. Nothing from the back is used for output.

## What it sounds like
Tight, well-damped, accurate bass with a gentle 12 dB/octave roll-off. Because that slope is gentle, it blends very naturally with room gain, so sealed subs often sound deeper in a room than their free-field F3 suggests.

## The key design number: Qtc
- 0.5: very damped, dry, rolls off early.
- 0.707: maximally flat (Butterworth), the usual target.
- 0.8-1.0: a little bump before roll-off, "punchier", more output from a smaller box.
- Above 1.1: boomy.

## Strengths
- Small boxes possible.
- Excellent transient response and low group delay.
- Very tolerant of driver parameter errors and build mistakes.
- The cone is controlled by the air spring at all frequencies, so it is safe below the passband.

## Weaknesses
- Least efficient way to make bass: every decibel comes from cone excursion, so long-throw drivers and more power are needed.

## When to choose it
Drivers with Qts 0.35-0.7, limited space, music where tight bass matters more than ultimate depth, or when you will equalize the bass (sealed boxes take EQ boost well, within excursion limits).
""")

add("type:ported", "Tuned port reuses the back wave for ~+3-6 dB of deep bass. 24 dB/oct roll-off, watch port noise.", """
## How it works
A tube or slot (the port) lets air in and out of the box. The air mass in the port bounces on the springy air in the box at one frequency: the tuning fb. Around fb the port radiates most of the sound and the cone hardly moves.

## What it sounds like
More output and deeper extension from the same driver and box size than sealed, with a steeper 24 dB/octave roll-off below fb. Well designed, it is full and powerful; badly designed (wrong tuning, small port) it sounds boomy, one-note, or noisy.

## Design choices
- Box volume and tuning together set the alignment (flat, slightly peaked, or extended with a gentle droop).
- Port area: bigger is quieter (lower air speed) but needs a longer port for the same tuning.
- Port shape: round tubes with flared ends are quietest; slots along a wall save space and use the wall as part of the port.

## Strengths
- About 3 dB more efficiency and deeper bass than sealed in the same volume.
- Much less cone excursion around fb: higher maximum output there.

## Weaknesses
- Below fb the cone is unloaded: excursion rises very fast, so a high-pass filter is mandatory.
- More group delay, port noise at high levels, and pipe resonances in long ports.

## When to choose it
Drivers with Qts around 0.2-0.45 and EBP above roughly 70-100, when you want maximum bass per liter and per watt.
""")

add("type:passive", "Sealed box plus a motorless cone tuned by its mass: ported-style bass, no port noise.", """
## How it works
A passive radiator (PR, or "drone cone") is a driver without a magnet or voice coil: a cone, a surround and a spider. It sits in the wall of an otherwise sealed box. When the woofer moves in, the box pressure rises and pushes the radiator out. The radiator's moving mass bounces on the box's air spring at one frequency, the tuning fb, exactly like the air in a port. Around fb the radiator does most of the work and the woofer barely moves.

## How it differs from a port
- The radiator's mass replaces the port's air mass, so a low tuning needs no long tube: you add mass to the cone instead.
- Its own suspension is a second spring in parallel with the box. That puts a notch (a dip to nothing) in the response just below fb, at the radiator's own resonance in the box. Below the notch the woofer and radiator cancel, so the roll-off is steeper than a port's.
- Nothing blows through a hole, so there is no port noise or pipe resonance. In exchange, the radiator needs a lot of travel: usually it must move more air than the woofer, so give it 1.5-2 times the woofer's cone area, or a lot of Xmax.

## How SimCaste models it
Each radiator is a real cone in the 3D model, driven only by the air pressure on its two faces. Mass, compliance and losses come from its library entry. The add-on mass (in the radiator's properties) is applied when the results are evaluated, so changing it re-tunes the design instantly, with no new simulation. Checked against Small's passive-radiator model (JAES 1974): the impedance minimum agrees within 2 % and the SPL within 0.5 dB when woofer and radiator share the front baffle.

## Front or back?
On the same baffle the woofer and radiator add up as one source. On the back panel they are on opposite sides of the box, so close to the speaker the sum depends on where you listen. The 3D simulation shows this; Small's simple model does not.

## When to choose it
Drivers that suit a ported box (Qts 0.2-0.45), when the box is too small for a quiet port of the right length, or when port noise matters. Plan a high-pass filter below the notch: the woofer unloads there just as in a ported box.
""")

add("type:tl", "Long folded channel behind the driver; its quarter-wave resonance reinforces the bass.", """
## How it works
The back wave of the cone travels down a long channel (the line) and comes out at the mouth. At the frequency where the line is a quarter wavelength long, the wave leaving the mouth is back in step with the front of the cone and reinforces it. The line also loads the cone, reducing its excursion around that frequency.

## Variants
- Transmission line (TL): heavily damped with stuffing, so mostly the fundamental helps; smooth, deep, low-coloration bass.
- Quarter-wave resonator (QW): lightly damped, more output and efficiency, but more higher-mode ripple.
- Tapered lines (narrowing or widening) shift the mode frequencies to tame ripple.

## Strengths
- Deep bass with modest cone excursion around the tuning.
- Low port noise thanks to a big mouth area.
- Smooth, natural low-end when well damped.

## Weaknesses
- Large and complex to build (folds, partitions).
- Higher resonances (at 3, 5, 7 times the fundamental) cause response ripple and need damping or careful driver placement along the line.

## When to choose it
Drivers with low Qts (≈ 0.2-0.45), tower designs, and when you value low distortion and a large radiating mouth over compactness. SimCaste's line maps show exactly which modes need damping.
""")

add("type:bandpass4", "Driver between a sealed and a ported chamber; only the port radiates. Loud in a narrow band.", """
## How it works
The driver is mounted on an internal wall between two chambers. The rear chamber is sealed (an air spring); the front chamber is ported. No cone is visible: all the sound comes out of the port. The front chamber and port form an acoustic band-pass filter.

## What it sounds like
Very high output over a limited band, with steep roll-offs on both sides. Everything above the band is filtered acoustically, which hides cone breakup and distortion products.

## Trade-offs
- Bandwidth vs gain: a narrow band gives a lot of gain; a wide band gives less. You cannot have both.
- Large group delay and port noise risk, since the port carries everything.
- Sensitive to tuning errors; hard to get flat.

## When to choose it
Car audio and dedicated subwoofers where a known narrow band (for example 35-90 Hz) must be loud from a limited amplifier.
""")

add("type:paraflex", "Two quarter-wave lines (short and long) sharing one mouth: high output over two tuned bands.", """
## How it works
Following Hovorka (TU Graz, 2023): the driver sits on an internal panel. The front of the cone drives a short channel, the High Tuned Resonator (HTR). The back of the cone drives a long folded channel, the Low Tuned Resonator (LTR). The two lines join near the end and leave through one shared mouth. Each line is a quarter-wave resonator; their resonances (for example about 30 Hz and 95 Hz in the thesis case) combine into a broad, efficient, high-order bandpass.

## Design rules (from the thesis)
- Lengths: L_LTR > L_HTR > L_shared.
- Line areas at least the cone area (Sd); larger areas lower air speed and losses.
- Tunings typically 1.5-2 octaves apart. Too close and they merge into one peak; too far and a dip opens between them.

## Strengths
- Very high efficiency and maximum output for the cone area in its band.
- Moderate excursion across the band, low port noise thanks to large mouths.
- Fully enclosed driver: protected and acoustically filtered at high frequencies.

## Weaknesses
- Large, complex folded construction.
- Response ripple and significant group delay; designed to be equalized with DSP.
- Sensitive to dimensions: simulate before building (that is exactly what SimCaste is for).

## When to choose it
High-output subwoofers and mid-bass for live sound, low-Qts high-Bl drivers, and when you have DSP to shape the final response. The wizard can size the fold style (horizontal shelves or vertical serpentine) and orientation (mouth at the bottom or the top) for your tunings.
""")

# ------------------------------------------------------------------ wizard controls
add("wiz:volume", "Net internal air volume. Bigger = deeper bass and lower Q, but a bigger enclosure.", """
## What it is
The air volume inside the box after subtracting panels, ports and the driver. It is the spring the cone works against.

## How it changes the sound
- Sealed: smaller box = higher resonance fc and higher Qtc (more peak, less depth). Bigger box = lower fc and a more damped response, down to the driver's own limits.
- Ported: volume and tuning go together; a bigger box lets you tune lower with a flat response.

## Why you should care
It is the main trade-off between size and bass. The prediction graph updates as you move it: watch F3 and the shape just above it.

## Rule of thumb
Enclosure volumes are relative to the driver's Vas. For a Qts 0.4 driver, a sealed enclosure of about Vas / 3 to Vas / 2 gives Qtc 0.8-0.7 (Qtc = Qts × √(1 + Vas / Vb)).
""")

add("wiz:fb", "Port/line tuning frequency. Lower = deeper bass but longer port and more excursion below it.", """
## What it is
The frequency at which the port air mass resonates with the box air spring (or the long line's quarter-wave frequency in a para-flex). Around it, the port or line does most of the work.

## How to choose it
- Near the driver's Fs (±30 %) for flat alignments.
- Lower tuning gives deeper bass but a gentler slope above it (less output in the upper bass), a longer port, and more excursion just above the tuning.
- Higher tuning gives punch and output but less depth, and some peaking.

## Why you should care
It sets the bottom of the bass. Below the tuning output falls at 24 dB per octave and the cone is unloaded, so set a high-pass filter slightly below fb.
""")

add("wiz:port_diameter", "Port size. Bigger = lower air speed and less noise, but the port must get longer.", """
## What it is
The inner diameter of a round port tube.

## The trade-off
Port air speed goes down with area (doubling the diameter quarters the speed), but the required port length for the same tuning goes up with area (roughly with diameter squared). Large ports in small boxes may not fit; the wizard tells you and can fit the largest port that does.

## Rule of thumb
Keep peak air speed below about 17 m/s at your intended power (the wizard checks this). Flared ends lower noise further.
""")

add("wiz:slot_height", "Height of a slot port along the bottom. Slots use a wall as one side of the port.", """
## What it is
The opening height of a slot port that spans the inner width of the box.

## Why choose a slot
Slots give a large area in little space and can be built from flat panels; the box wall forms one side. They are slightly noisier per m/s than round flared ports and their length must be checked against the box depth.
""")

add("wiz:line_length", "Acoustic length of the line. Quarter-wave tuning ≈ 343 / (4 × length) Hz.", """
## What it is
The path length from the closed end (the driver) to the mouth of a quarter-wave line, measured along the center of the folds.

## How it sets the tuning
The fundamental resonance is about c / (4·L) (c = 343 m/s), slightly lowered by the end correction at the mouth. A 2.5 m line tunes to about 30-34 Hz.

## Why you should care
Longer lines go deeper but are larger and introduce more higher-mode ripple in the band you care about.
""")

add("wiz:line_area_ratio", "Line cross-section relative to the cone area. ~1-2× Sd is typical; bigger = less loss and noise.", """
## What it is
The cross-sectional area of the line (or para-flex channels) compared with the cone area Sd.

## The trade-off
Bigger areas mean lower air speeds (less noise and loss) and a stronger, cleaner line resonance, but a bigger box. Smaller areas raise losses and air speed and constrict the cone.

## Rules of thumb
TL designs often use 1-1.5 × Sd; quarter-wave and para-flex designs ≥ 1 × Sd (the thesis case used about 2.3 × Sd).
""")

add("wiz:line_loss", "How much damping (stuffing) the line has. More = smoother but less bass gain.", """
## What it is
A simple loss factor for the preview model that represents stuffing (fiber damping) in the line.

## Why you should care
Light damping gives the most output and efficiency but more ripple from higher modes; heavy damping smooths the response and lowers the higher modes but also lowers the fundamental's gain. The FEM simulation includes viscothermal wall losses; extra fibrous damping is a future addition, so use this setting to explore the trade-off.
""")

add("wiz:rear_volume", "Bandpass sealed (rear) chamber. Controls the low end and the cone's damping.", """
## What it is
The volume of the sealed chamber behind the driver in a 4th-order bandpass.

## How it works
It works like a sealed box: smaller = stiffer spring, higher low-frequency corner and more damping. It mostly sets where the low side of the band rolls off.
""")

add("wiz:front_volume", "Bandpass ported (front) chamber. With the port tuning it sets the band's width and gain.", """
## What it is
The volume of the ported chamber in front of the driver in a 4th-order bandpass.

## How it works
Together with the port it forms a resonator centered on the tuning. A smaller front chamber gives a wider band with less gain; a larger one a narrower band with more gain.
""")

add("wiz:power_w", "Amplifier power used for the checks (excursion and port speed). It does not change the 2.83 V curve.", """
## What it is
The power level at which the wizard checks cone excursion and port air speed.

## Why you should care
The response curve is shown at the standard 2.83 V, but limits depend on how hard you will drive it. Enter your real amplifier power (or the power you expect to use for loud music) to get honest warnings.
""")

add("wiz:proportions", "Enclosure shape ratio. Unequal sides spread internal standing waves; golden ratio is a classic choice.", """
## What it is
The width : height : depth ratio of the box.

## Why it matters
Parallel inner walls create standing waves at frequencies where a dimension is half a wavelength. If two dimensions are equal those modes stack up; ratios like the golden ratio spread them. For subwoofers used below about 100 Hz it matters little; for full-range and mid-bass boxes it matters more. Proportions also change the baffle width (diffraction and baffle step).

## Custom or a named shape
**Custom** (the default) lets you set width, height and depth one by one; each stays where you put it. Pick a named
shape and the box takes that ratio: from then on, changing one side scales the other two with it. Picking Custom
again keeps the box as it is and frees the sides.
""")

add("wiz:wall", "Panel thickness. Thicker = stiffer, quieter cabinet but less inner volume for the same outside.", """
## What it is
The thickness of the panels (19 mm / 0.75" MDF or plywood is typical).

## Why you should care
Cabinet walls vibrate and radiate sound of their own; thicker, braced panels reduce this. SimCaste treats walls as rigid, so wall thickness affects the inner dimensions but not panel resonances.
""")

add("wiz:folds", "How many times the line folds. More folds = more compact enclosure, more bends in the path.", """
## What it is
The number of internal partitions that fold the line back and forth.

## Why you should care
More folds fit a long line into a smaller footprint, but each bend adds a little path length and affects higher modes. "Automatic" lets the wizard choose a sensible shape for the target length.
""")

add("wiz:f_htr", "Para-flex short line tuning. Usually ~3-4× the low tuning (1.5-2 octaves above).", """
## What it is
The quarter-wave resonance of the High Tuned Resonator, the short channel fed by the front of the cone.

## How to choose it
Place it 1.5-2 octaves above the low tuning (about 2.8-4 times the frequency). It extends the upper end of the useful band and fills the region where the long line's output falls away. Too close to the low tuning and the two peaks merge; too far and a dip opens between them.

## Watch out for
The short line cannot be shorter than the space the driver needs, so big drivers limit how high it can go. The wizard warns when that happens.
""")

add("wiz:pf_fold", "How the long para-flex line folds: horizontal shelves (deep enclosure) or vertical serpentine (tall enclosure).", """
## What it is
The geometry used to fold the long line into the rear of the cabinet.

## The choices
- Horizontal shelves: the line runs back and forth front-to-back, stacked vertically. This is the thesis layout; it suits deep cabinets.
- Vertical serpentine: the line snakes up and down through vertical channels from front to back. It suits taller, shallower cabinets.

## Why you should care
Both obey the same acoustic rules; the choice is mostly about which box shape fits your space and how easy it is to build. Bend geometry slightly changes higher modes, so simulate both.
""")

add("wiz:pf_orientation", "Driver fires down (mouth at the floor, best for subs) or up (mouth at the top, for mids/tops).", """
## What it is
Which way the driver faces inside the para-flex, and therefore where the shared mouth ends up.

## Why you should care
- Firing down puts the mouth near the floor: the floor acts as a boundary that boosts bass (up to +6 dB), which is ideal for subwoofers.
- Firing up puts the mouth at the top of the front panel, nearer ear height when the box stands on a sub or a stand; better for mid-bass and tops.
""")

# ------------------------------------------------------------------ metrics
add("metric:sensitivity", "Average level at 2.83 V / 1 m in the passband. +3 dB = half the amplifier power needed.", """
## What it is
The mean on-axis SPL over a reference band of the passband, at 2.83 V and 1 m. SimCaste uses a band that starts at 2.5 times the lowest impedance peak, so the bass roll-off doesn't drag the number down.

## Why you should care
It is the efficiency of the complete system, not just the driver: the box shape, ports and lines all change it. Every 3 dB more means you need half the amplifier power for the same loudness.
""")

add("metric:f3", "Frequency where the bass is 3 dB below the passband. The usual 'how deep does it go' number.", """
## What it is
The frequency where the response falls 3 dB below the reference level, searching downward from the passband.

## How to use it
Compare designs, but read it together with the slope: a sealed box with F3 = 40 Hz still has useful output at 30 Hz (12 dB/oct), while a ported box with F3 = 35 Hz falls off a cliff below 30 Hz (24 dB/oct). In a room, boundary gain adds a lot below 100 Hz, so real-room bass goes deeper than the free-field F3.
""")

add("metric:f6", "Frequency where the bass is 6 dB down. Closer to where bass audibly fades in a room.", """
## What it is
Same as F3 but 6 dB down.

## Why you should care
Many designers prefer F6 as a practical extension figure, especially for systems with gentle slopes, because room gain often compensates the first few dB.
""")

add("metric:f10", "Frequency where the bass is 10 dB down: the practical 'last usable note' in a room.", """
## What it is
The −10 dB point of the bass roll-off.

## Why you should care
With room gain, output at F10 is often still clearly audible. It is a good comparison point for subwoofers with different slopes.
""")

add("metric:ripple", "Peak-to-peak variation (dB) in the reference band. Lower = flatter, more neutral.", """
## What it is
The difference between the highest and lowest level within the reference band.

## How to read it
±1.5 dB (3 dB peak-to-peak) is very good for a full-range system; quarter-wave and para-flex designs often show 6-15 dB, which DSP equalization then corrects. Narrow dips matter less than broad deviations.
""")

add("metric:max spl", "Loudest clean output at its best frequency, before excursion, power or port speed limits.", """
## What it is
The highest value of the Maximum SPL curve and the frequency where it occurs, together with the limit that applies.

## Why you should care
It tells you the system's ceiling. Look at the Maximum SPL graph for the full picture: the deep bass is usually much lower than the peak value because excursion limits dominate there.
""")

add("metric:zmin", "Lowest impedance above resonance: the hardest load your amplifier will see.", """
## What it is
The minimum of the impedance magnitude (excluding very low frequencies below resonance).

## Why you should care
Amplifiers are rated for minimum loads (for example 4 Ω or 2 Ω). With several drivers in parallel, Zmin can drop below what the amplifier can safely drive.
""")

add("metric:tuning fb", "Port tuning read from the impedance dip of the simulated system.", """
## What it is
The frequency of the impedance minimum between the two bass peaks of a vented system: where the port resonates and the cone barely moves.

## Why you should care
It verifies the built design hits the intended tuning. SimCaste's ported validation matches the analytic tuning to within about 0.1 Hz.
""")

add("metric:z peak", "Frequency of an impedance peak: an enclosure or driver resonance.", """
## What it is
The frequency of a local maximum in the impedance curve.

## Why you should care
In a sealed box the peak is the system resonance fc; in vented and line designs the peaks sit either side of each tuning. Watching them move as you change the design shows what changed acoustically.
""")

add("metric:max excursion", "Highest cone excursion at the current drive and the frequency where it occurs.", """
## What it is
The peak of the cone excursion curve at the drive voltage set in the Drive panel.

## Why you should care
Compare it with the driver's Xmax. If it is above Xmax at the level you plan to play, add a high-pass filter or reduce the low-bass level.
""")

add("metric:max air velocity", "Highest air speed in any port or line mouth at the current drive. Keep it under ~17 m/s.", """
## What it is
The maximum peak air velocity across all port probes.

## Why you should care
Above roughly 17 m/s ports become audible (chuffing) and compress. Enlarge the port area if it is too high at your intended level.
""")

add("metric:peak efficiency", "Best electrical-to-acoustic efficiency in the band, in percent.", """
## What it is
The maximum of the efficiency curve: acoustic power out divided by electrical power in.

## Why you should care
It shows how well the enclosure loads the driver. Horn-like designs (para-flex, quarter-wave) reach several times the efficiency of a sealed box in their band.
""")

# ------------------------------------------------------------------ placement
add("place:free", "No boundaries (4π, anechoic). The standard reference; real rooms add bass on top.", """
## What it is
The speaker floats in infinite space with nothing nearby: full-space (4π) radiation. This is how datasheets and anechoic measurements are referenced.

## Why you should care
It is the cleanest way to compare designs. Remember that any real floor, wall or corner will add bass below a few hundred hertz.
""")

add("place:floor", "Floor reflection: up to +6 dB of bass (half space, 2π), with a dip where the bounce arrives late.", """
## What it is
A rigid floor at the distance you set below the box. SimCaste uses the image method: the floor is replaced by a mirror image of the speaker.

## What it does
At low frequencies the image adds in phase: up to +6 dB. At the frequency where the path difference is half a wavelength, the reflection cancels and you get a dip (floor bounce). Putting the source very close to the floor pushes that dip higher, out of the bass range: one reason subwoofers sit on the floor.
""")

add("place:floor_back", "Floor + back wall: up to +12 dB of bass (quarter space, π). Distances set the dip frequencies.", """
## What it is
A floor and the wall behind the speaker, both rigid mirrors.

## What it does
Each boundary can add up to 6 dB in the deep bass (+12 dB with both), and each causes its own cancellation dip at a frequency set by its distance. A speaker far from the back wall gets a dip in the upper bass; pushing it close to the wall moves the dip up and makes the bass stronger.
""")

add("place:corner", "Floor + back + side wall: up to +18 dB of bass (eighth space, π/2). Loudest, least even.", """
## What it is
Three boundaries: the floor, the back wall and a side wall.

## What it does
The deepest bass gain (up to +18 dB), which is why subwoofers in corners sound so loud. The trade-off is uneven room response: corners excite all room modes strongly. SimCaste models only the three boundaries (not the whole room), so real rooms will add their own modes.
""")

# ------------------------------------------------------------------ setup checklist
for key, tip, text in (
    ("setup:enclosure", "The box geometry: from the wizard or an imported STEP, IGES or STL model, with units and orientation.",
     "## What it is\nThe first setup step: the enclosure the simulation will use. Wizard boxes are exact parametric geometry. Imported CAD needs the right units and orientation so that UP is up and FRONT faces the listener.\n\n## Why you should care\nWrong units make the box 25 times too big or small (inches vs millimeters), which moves every resonance. Wrong orientation makes 'on-axis' point at the ceiling. Use Units & orientation… to check."),
    ("setup:drivers", "Mount each driver by clicking the panel it sits on. Clicking inside a cut-out centers it there.",
     "## What it is\nThe drivers placed in the enclosure, each with a model from the library, a position and a direction.\n\n## Why you should care\nPosition matters acoustically: a driver's place along a quarter-wave line suppresses or excites line modes; its place on the baffle changes diffraction. In imported models with existing cut-outs, clicking inside the hole snaps the driver exactly into it."),
    ("setup:axis", "Which direction is 'straight ahead' (the pink arrow). All on-axis and polar graphs use it.",
     "## What it is\nThe listening axis: a reference point and direction. On-axis SPL, polar plots and the spinorama are all measured relative to it.\n\n## Why you should care\nFor a para-flex with a mouth at the bottom, or a sub with a side-firing driver, the 'front' is not obvious. Choose the direction a listener will face the speaker from. By default it follows the first driver."),
    ("setup:probes", "Measurement points: port/line mouths (air speed) and interior points (pressure inside).",
     "## What it is\nVirtual microphones and flow meters placed in the air: disc probes in ports and mouths measure volume flow and air speed; point probes record pressure; line probes record pressure along a channel.\n\n## Why you should care\nWithout a probe in a port, SimCaste can't report port air speed or port noise limits. Wizard boxes add probes automatically; imported models need you to mark each opening (and optionally trace lines)."),
    ("setup:placement", "Room boundaries for the simulation: free space, floor, floor + wall, or corner, with distances.",
     "## What it is\nRigid planes (floor, back wall, side wall) added to the far-field calculation by the image method.\n\n## Why you should care\nReal speakers sit on floors and near walls; each boundary adds bass and creates interference dips. Comparing presets shows how placement changes the bass you will actually hear."),
    ("setup:simulation", "Simulation settings live on the Simulation page: frequencies, 3D FEM limit, 3D FEM mesh and solver.",
     "## Where they are\nOn the [[panel:simulate|Simulation page]] (the step between Design and Analyze): the frequency range, the 3D FEM limit (where the full 3D FEM simulation hands over to a faster method), points per octave, the 3D FEM mesh and the solver.\n\n## Why you should care\nThey decide what is calculated and how long it takes. The Simulation page shows the size and estimated time before you run."),
    ("setup:preflight", "The final check before running. Red items block the run; yellow ones are warnings.",
     "## What it is\nAn automatic list of problems: missing drivers, unknown driver ids, probes outside the air, and so on.\n\n## Why you should care\nIt catches mistakes before you wait minutes for a simulation that can't be right."),
):
    add(key, tip, text)

# ------------------------------------------------------------------ simulation settings
add("mesh:quality", "Element size vs frequency. Finer = more accurate at high frequency, slower to solve.", """
## What it is
SimCaste fills the air with small tetrahedra (the mesh) and solves the wave equation on them. Quality sets how many elements per wavelength are used at the highest frequency.

## Why you should care
Too coarse and high-frequency results become wrong (resonances shift, wiggles appear). Too fine and solves take long. The presets are tuned for good accuracy; use Fine to confirm a result you will build from.
""")
add("mesh:f_max", "Highest frequency the 3D FEM mesh is built for: the 3D FEM limit, or Stop if that is lower.", """
## What it is
The frequency the mesh element size is designed for.

## Why you should care
Results above it are unreliable. The preflight check warns when the sweep goes higher than the mesh supports.
""")
add("sweep:range", "Lowest and highest frequency simulated. Cover about an octave below and above what you care about.", """
## What it is
The frequency span of the simulation.

## Why you should care
Wider ranges take longer (and the top end needs a finer mesh). Include at least an octave below the box tuning so the roll-off and group delay are visible.
""")
add("sweep:density", "Frequencies per octave. More = smoother curves and better resonance detail, slower.", """
## What it is
How many frequencies are solved in each octave (logarithmically spaced).

## Why you should care
Sharp resonances (lightly damped lines and ports) need 12-24 per octave to be captured accurately. Analysis smoothing can't recreate detail that wasn't solved.
""")
add("sweep:sphere", "Far-field points on a full sphere: needed for sound power, DI, spinorama and the balloon.", """
## What it is
The number of directions around the speaker where the far-field level is computed.

## Why you should care
Sound power, directivity index, the spinorama and the 3D balloon need them; 0 turns them off for faster runs. A few hundred points are enough for bass and mid-bass.
""")
add("sweep:snap", "Frequencies for the 3D field view. Normally every sweep frequency is stored automatically.", """
## What it is
The frequencies at which the full 3D pressure field is saved for the field views.

## Why you should care
Leave it empty: SimCaste stores every simulated frequency when the mesh is small enough, so the pressure-field slider is smooth. Enter a list only to save space on huge meshes.
""")
add("sweep:losses", "Air friction and heat exchange at the walls. Keeps port and line resonances realistically damped.", """
## What it is
Viscothermal boundary-layer losses: the thin layer of air at every wall loses energy through friction and heat exchange.

## Why you should care
Without them, narrow ports and long lines show unrealistically sharp resonances. SimCaste's implementation is validated against Kirchhoff's duct theory (within about 2 %). Leave it on unless you compare with a lossless textbook model.
""")
add("mesh:real_cones", "Cone drivers as their real shape or as a flat disc: Automatic picks where it matters.", """
## What it is
A cone driver can be simulated as a flat disc of area Sd sitting in its mounting hole, or with its real moving
surface: a dust cap, a cone recessed into the frame and a rolled surround. The cap and cone move with the voice coil;
the surround moves less towards its outer edge. The sizes come from the driver library (or are estimated from Sd when
the driver has none, which the library marks as estimated).

## Automatic (the default)
SimCaste uses the real shape for a driver when it changes the answer, and says why in the setup checklist:
- **The 3D FEM range reaches the cone's size.** Above ka ≈ 0.6 (about 500 Hz for a 6.5", 300 Hz for a 10", 200 Hz for a
  15") the cone's cavity and depth change the response by half a decibel or more: a lift of 2–3 dB around ka ≈ 1.3,
  then the cone's own dips.
- **The driver takes up a noticeable part of the box.** The motor and the cone's cavity are not box air. Once they
  take 2 % of a wizard box's air, the box resonance moves up by up to about 1 %, just as in the real cabinet.
- **A phase plug is fitted.** The plug's effect depends entirely on the cone's shape.

Otherwise the flat disc is used: it gives the same answer there and meshes faster. Choose **Real shape** or **Flat
disc** to decide yourself.

## Cone breakup (flex)
A real cone is not rigid. Each part of it stops following the voice coil above its local ring frequency, which
depends on the cone material, its radius and how steep the cone is: the outer edge goes first, and the part that still
moves shrinks towards the center as the frequency rises. SimCaste models this for every real-shaped cone (in the 3D
solver, the transient solver and the phase-plug preview): above the flex onset the edge moves less and lags, and the
voice coil carries less mass. Without it, a rigid deep cone shows deep, sharp dips at a few kHz that real drivers
mostly do not have. See [[mesh:cone_flex]].

## Limits
The real shape is built for drivers in the wall (wizard boxes, STEP files and STL models); a driver mounted behind a
panel keeps the flat disc. The transient solver builds the shape from its cubes, so it is only as fine as the cube
size: a cone shell thinner than one cube is drawn one cube thick, and the narrow gap under the dust cap may close up.
""")
add("mesh:cone_flex", "How SimCaste models the cone bending at high frequencies (break-up).", """
## What it is
Below a certain frequency a cone is stiff in its own plane and moves as one piece. Above the **ring frequency** of a
point on the cone, f = c·cos(α) / (2π r), that point is in bending instead: c is the speed of sound in the cone
material, r the radius and α the angle between the cone surface and the axis. The outer edge has the lowest ring
frequency, so it starts to flex first (the **flex onset**); as the frequency rises the still-rigid center shrinks
until, above the ring frequency at the voice coil, the whole cone is bending.

For a 16 cm paper cone at 60° this gives about 1.8 kHz, and about 5 kHz for aluminum, as the laser measurements of
Adams (Audio, 1981) found.

## How SimCaste uses it
The cone is split into rings. Each ring follows the voice coil below its ring frequency and moves less and later
above it (a smooth second-order roll-off). The same ring motion drives the air in the 3D FEM solver, the transient solver
and the phase-plug preview, and the force of the air on the rings comes back to the voice coil the same way. As the
outer rings let go, the voice coil carries less of the moving mass, which keeps the on-axis level up while the
radiating area shrinks; that is why real drivers keep playing above break-up and get wider dispersion.

## Watch out for
- The cone material sets c. Paper, polypropylene and aluminum are built in; drivers without a material in the
  library are treated as paper.
- This is the average behavior. Real cones also show a fine structure of narrow peaks and dips above the onset
  (standing waves in the outer part), which depends on details no datasheet gives. Treat results above the onset as
  the trend, not the exact curve.
- The share of the mass that never lets go (voice coil, former, dust cap) is set to 35 % until it can be calibrated
  against measurements.
""")
related("mesh:cone_flex", "mesh:real_cones", "device:phase_plug")
related("device:phase_plug", "guide:devices")
add("device:phase_plug", "A fixed solid in front of the cone that smooths its high-frequency response.", """
## What it is
A phase plug is a solid shape, often a bullet, that sits in front of a cone driver and does not move. It is
mounted on the pole piece (through a cone with an open center, in place of a dust cap), held just in front of the
dust cap, or shaped to follow the cone a few millimeters in front of it (**conformal**), usually with ring slots cut
through it. The cone still moves exactly as before; only the air in front of it is shaped differently.

## The types you can pick by name
Open **Horn, waveguide, slots, phase plug…** (a driver's properties, or the wizard's Tune step) and choose:
- **Woofers and mid-woofers (cones):** *Bullet plug on the pole piece* (the classic mid-woofer plug, in place of the
  dust cap), *Dust-cap plug* (held just in front of the cap), *Conformal plug* (follows the cone at a small gap) and
  *Ring-slot compression plug* (conformal with annular slots: the plug of cone mid horns). *Fine-tune…* opens the
  plug designer for the exact shape.
- **Dome tweeters:** *Center plug in front of the dome* (a small bullet over the dome's center) and *Ring-slot plug
  over the dome* (a short horn throat for the dome). The tweeter itself stays a flat piston in the simulation; the
  plug is placed over an estimated dome, so treat fine detail above ~15 kHz as approximate.
- **Compression drivers:** the plug is inside the driver. Keep the one it was bought with, or pick a *central exit*
  or *one, two or three ring slots at Smith's radii*: the compression driver designer opens with that plug, saves a
  new driver to your library, and the placement switches to it.

## What goes together
A phase plug works on its own or under a **horn or waveguide** (the plug sits in front of the cone, the horn's throat
over it). A **slotted cover** already does the plug's job with its plate and slots, so it takes no plug and no horn. A **slotted horn** is a horn with a ring-slot plug built into its throat: the plug comes with it.

## Why you should care
Sound from the middle of a cone and from its edge travels different distances to you. At high frequencies those
paths differ by half a wavelength, and the two cancel: the on-axis response gets dips, and the cavity in front of
the cone adds a peak. A plug fills the middle of that cavity and changes the path lengths, which moves and smooths
those dips. It mostly matters above about 2 kHz for a 6.5" driver and above about 1 kHz for a 10".

## How to use it
Select a driver, scroll to **Loading device** in its properties and press **Design / Edit the phase plug…**. The designer:
- **Start from** a template sized to the cone: **bullet** (on the pole), **cap** (a dome in front of the dust cap),
  **conformal** (follows the cone, no slots) or **ring slots** (follows the cone, with ring slots at equal-area radii);
- **Ring slots** and **Slot width** (conformal plugs only): 1 to 6 annular openings through the plug. Each slot takes the
  sound from its own band of cone area, so the paths to the front come out nearly the same length;
- **Equalize the paths** adjusts the plug's sizes (and the slot radii) to make the path spread to the front as small as
  it can while keeping the plug clear of the cone at Xmax, and shows the spread before and after. It never makes the
  spread smaller than the bare cone's: a plug can only lengthen a straight path, so it evens them out by lengthening
  the short ones;
- draws the plug in section over the real cone, with the cone at ±Xmax dotted, so you can see it clears;
- warns when the plug would touch the cone, the pole or the frame;
- gives the design numbers, bare vs with the plug, updated as you type:
  - **air in front of the cone**, and how much of it the plug fills;
  - **path differences to the front**: the spread of the shortest air paths from the cone to the front plane,
    going round the plug, and where that spread reaches half a wavelength (where cancellation starts);
  - for a plug in front of the dust cap, the **chamber under the plug**: its volume, the exit ring between the
    plug's edge and the cone, the compression (cone area covered / exit area), the frequency above which the
    chamber cuts the cap's output (c·S / 2πV) and its first resonance;
  - for a conformal plug, the **air layer** between plug and cone: its volume, the exits (slots plus the outer ring),
    the compression, the low-pass of the layer and its first resonance (the longest stretch of layer between exits);
- **Preview the response** solves the bare driver and the driver with the plug in a large flat baffle (about 15 s;
  later previews only re-solve the plug) and overlays them, on axis and 45° off axis. **Show** switches the graph between the level at 2.83 V and 1 m (from the driver's T/S data) and the change
  from the bare driver; a measured curve you added on the SPL graph ([[graph:spl]]) is drawn over the level.

The full 3D run uses the plug exactly as drawn. Above the 3D FEM range the transient solver takes over whatever
solver you picked (the faster ones would not see the plug), with cubes small enough for the plug's narrowest gap. A plug turns on the real cone shape
for that driver, because the cone's shape decides what the plug does.

**Export STL… / Export STEP…** write the plug in millimeters, base down at z = 0 with the axis along +Z: the STL
for a 3D printer's slicer, the STEP as an exact solid for CAD (to add a threaded hole for the pole, or a mounting
spider). A plug with ring slots comes out as separate rings: add spokes or bridges to hold them together.

## Watch out for
- A driver without measured cone sizes in the library gets a shape estimated from Sd. The preview still shows the
  trend, but measure the real cone before building a plug.
- Cone flex is modeled from the cone's material and shape, not from a measurement. A plug cannot fix break-up.
- A plug in front of a dust cap often makes the paths from the cap *longer* (the sound has to go round it): it
  smooths the response by filling the cavity and shaping the exit, not by shortening every path.
- A plug in front of the dust cap needs a support (a bridge or the frame); the simulation does not include it. The
  rings of a slotted plug need bridges across the slots too; the simulation treats the slots as open all the way round.
- A thin air layer behind a conformal plug resonates: keep its first resonance above the band you use the driver in.
  More slots shorten the stretches between exits and push it up.
""")
related("device:phase_plug", "mesh:real_cones")
add("device:horn", "A flared mouth on the baffle that steers the sound and loads the driver.", """
## What it is
A horn (or waveguide) is a flared, fixed part on the baffle in front of a driver. The driver fires into its narrow
end (the throat) and the sound leaves through the wide end (the mouth). Two shapes are made here:
- **Round**: waveguides (oblate spheroid), exponential, tractrix and conical.
- **Rectangular**: a waveguide with its own angle across the width and across the height (for example 90° × 50°:
  wide side to side, narrower up and down, so less sound bounces off the floor and ceiling). The throat is round;
  the opening turns into a rounded rectangle towards the mouth.

## Why you should care
- **Directivity:** from the frequency where the mouth is about a wavelength around, the horn holds the sound to its
  coverage angle (90° is common for home speakers). Below that the sound spreads as from the bare driver. Matching
  the horn's coverage to the woofer's beaming at the crossover makes the off-axis sound, and so the room sound,
  even.
- **Loading:** the air in the throat pushes back harder on the driver, so it makes more sound for the same drive:
  several dB on axis, most of it from the narrower beam.
- **Cut-off:** exponential and tractrix horns stop loading below their cut-off; waveguides and cones have none and
  simply let go below where the mouth controls the sound.

## How to use it
Select a driver, scroll to **Loading device** and press **Design a horn…**. Pick a profile and set the throat (it
should match the driver's opening), the mouth, the length (a tractrix sets its own length), a flange and a
roundover at the mouth. **Start from a waveguide of** sizes an OS waveguide for the driver and the coverage you
pick. The read-outs give depth, coverage, cut-off and where the mouth takes control. **Preview the response**
solves the bare driver and the driver with the horn on a large flat baffle and overlays them on axis, 30° and 60°
off axis. **Show** switches the graph between the level at 2.83 V and 1 m (from the driver's T/S data) and the change
from the bare driver; a measured curve you added on the SPL graph ([[graph:spl]]) is drawn over the level. The 3D run then uses the horn as drawn; above the 3D FEM range the transient solver takes over (the faster
solvers would not see the horn).

**In the design wizard** a 2-way (sealed or ported box with a tweeter) has **Tweeter waveguide** on the Tune step:
none, a round 90° waveguide or a rectangular 90° × 50° one, sized for the tweeter. The prediction then includes the
waveguide's real on-axis effect (solved once, about 2 s) and the tweeter is leveled again, since a waveguide often
adds 6 to 10 dB above the frequency where its mouth takes hold. Just below that its gain climbs steeply, and that
turns the tweeter's phase: a crossover there can leave a deep notch in the sum. The checks say so; cross over
higher (about 1.5 times that frequency) or try **Invert tweeter polarity** and watch the sum. The baffle
layout makes room for the waveguide. A waveguide you edit from the tweeter's properties stays when you edit the
design again (it shows as "your own").

**Mid horns (cone-loaded).** For a cone midrange the row **Mid horn** offers four templates sized from the
cone and the band's lower edge (taken from the driver's high-pass, or type it):
- **PA conical** and **Waveguide (OS)** *hold the pattern*: the mouth is as wide as Keele's rule asks to keep 90°
  down to that frequency (mouth width ≈ 25 300 / (angle × frequency) in meters: 70 cm for 90° at 400 Hz). They
  are big, because a small mouth simply can't steer long waves.
- **Exponential** and **Tractrix** *load the cone*: their cut-off sits a little below the band, so they add level
  (often 10 dB or more) and cut excursion from the band's edge, but they narrow the beam only higher up.

The throat is the cone's frame opening. The fit line warns when a horn can't hold its angle, or load, down to the
band's lower edge.

To build it, **Export build plans** ([[act:plans]]) adds the horn's section, a disc-stack cut list and a 1:1
template, plus the profile as a CSV for a CNC lathe.

For a **rectangular** waveguide pick *Rectangular* under Shape: set the mouth width and height, how square its
corners are (2 = an oval mouth, 6 = a rounded rectangle) and whether the width runs side to side or up and down.
**Start from a waveguide of 90° × 50°** sizes one for the driver. Its preview is **approximate**: each plane is
solved as a round waveguide with that plane's profile (good for the trend: where each plane narrows, the rough
level gain). The 3D run uses the real shape; in our checks the full 3D solvers agree on its effect.

**Multi-cell horns.** Set **Cells** above 1 × 1 to split a rectangular waveguide with thin vanes, the classic way
to spread high frequencies evenly over a wide angle: each cell aims at its own slice of the coverage (3 cells
across a 90° horn: about 30° each). The vanes sit at fixed fractions of the opening, so they fan out with the
walls; set how thick they are and how deep they start (the cells are fed together from the throat). The section
shows them in pink. The quick preview leaves the vanes out; the 3D run, the build plans and the STL include them.
Vanes thinner than the transient solver's cubes are drawn one cube thick there (so no sound slips between cells).

**R-OSSE waveguides.** The profile *R-OSSE (rolled-back mouth)* is Marcel Batík's free-standing waveguide
formula (R-OSSE paper, rev. 6, 2022, as used by the Ath design tool). Its mouth does not stop at a flat edge: the
wall keeps curving and **rolls back** towards the baffle, so there is almost no mouth diffraction. Throat and mouth
diameter are r0 and R; the shape parameters are those of the paper and of Ath's `R-OSSE = { ... }` block:
coverage half-angle a, throat angle a0, throat expansion k, apex radius r, apex shift m, bending b and throat shape
q. The length follows from them. The defaults are the paper's worked example (an "ST260"-like waveguide: 260 mm
wide, about 78 mm deep on a 1" throat), and SimCaste reproduces exactly those numbers. Every solver, the STL and the
build plans' section use the rolled-back shape; the disc-stack cut list stops where the roll-back starts.

**Your own profile.** *Your own profile (CSV)* reads a profile from CAD or another tool: rows of *axial distance,
radius* from the throat to the mouth (mm or inches; commas, semicolons or spaces; a header line is fine). The
profile may fold back like an R-OSSE. **Save as CSV…** writes any round profile the same way, so you can take an
R-OSSE to CAD or back.

**Body: horn-shaped or block.** *Horn-shaped* (the default for a new horn) makes the outside follow the flare at
the **Wall thickness** you set, measured square to the wall, like a printed or molded horn; the flange is a ring
that thick at the mouth. *Block* is a solid with flat sides (a horn turned or milled out of a block of wood). The
outside matters little to the sound in front, but a shell leaves air around the horn on the baffle, and every
solver uses the shape you pick. R-OSSE waveguides roll back to the baffle, so they are always a block. The
transient solver draws a wall thinner than 1.5 of its cubes that thick, so no sound leaks through it.

**Export STL… / Export STEP…** write the horn's body in millimeters with the throat at the origin and the axis
along +Z: the STL for a 3D printer's slicer, the STEP as an exact solid for CAD (to add mounting tabs, screw
holes or a driver flange). The vanes of a multi-cell horn are included.

## Watch out for
- A sharp mouth edge diffracts: a roundover or a flange smooths the response.
- A throat narrower than the driver covers part of it; a much wider one leaves a step that reflects sound.
- Below where its mouth takes control a horn can't hold its angle: a bigger mouth beams more in its own plane.
""")
related("device:horn", "device:phase_plug", "act:plans", "guide:devices")
add("device:cover", "A plate with slots a little in front of the driver: slot loading.", """
## What it is
A slotted cover is a plate held a few millimeters in front of a driver by a spacer ring. The sound has to leave
through the plate's openings: parallel slots, ring slots, radial slots or one central hole. The thin layer of air
between the driver and the plate is the **chamber**. Slot-loaded woofers, compact PA boxes and many "acoustic
lens" covers work this way.

## Why you should care
- **A resonance:** the chamber's air acts as a spring and the air in the openings as a mass. Together they lift the
  level around their resonance and roll the output off above it, like a built-in acoustic low-pass. A small open
  area, a deep chamber or a thick plate lowers it.
- **Compression:** the driver's area squeezed into a smaller open area (the *compression ratio*) loads the driver
  harder at low frequencies, the way a horn throat does.
- **Where the sound comes from:** the openings become the source, so slots shape the pattern; parallel slots
  narrow it across the slots more than along them.
- **Chamber modes:** at the chamber's first radial mode the pressure across the cone stops being even, which can
  leave a dip.

## How to use it
Select a driver, scroll to **Loading device** and press **Design a slotted cover…**. Pick a pattern and set the
chamber depth and diameter, the plate thickness, the ring around it, and the openings (width, number, the circle
they stay in). **Start from a cover squeezing 3 : 1** sizes the openings for the compression you choose. The
read-outs give the open area and compression, the chamber volume, the resonance and the first chamber mode.
**Preview the response** solves the bare driver and the driver with the cover on a large flat baffle and overlays
them on axis, 30° and 60° off axis. The preview is exact for a central hole and for ring slots without bridges;
parallel and radial slots are previewed as rings with the same open area (marked *approximate*). **Show** switches the graph between the level at 2.83 V and 1 m (from the driver's T/S data) and the change
from the bare driver; a measured curve you added on the SPL graph ([[graph:spl]]) is drawn over the level. The 3D run uses
the real shape; above the 3D FEM range the transient solver takes over (the faster solvers would not see the cover),
with cubes small enough for the slots.

A driver takes a horn or a slotted cover, not both. **Export STL… / Export STEP…** in the designer write the cover
in millimeters, baffle side at z = 0 with the axis along +Z, for a 3D printer or CAD. **Export build plans**
([[act:plans]]) adds the cover's drawing, a 1:1 template of the plate and an STL too.

## Watch out for
- The chamber must clear the cone, the surround and the dust cap at full excursion: give it at least Xmax plus a
  few millimeters.
- Ring slots need bridges to hold the rings; the 3D run and the STL include them, the quick preview leaves them out.
- Very narrow slots (a few millimeters) add friction losses the 3D solvers only roughly include.
""")
related("device:cover", "device:horn", "device:phase_plug", "act:plans", "guide:devices")
related("mesh:real_cones", "device:phase_plug")
add("device:compression_driver", "Design your own compression driver: diaphragm, chamber, phase plug, throat.", """
## What it is
A compression driver pushes a large, light diaphragm against a very thin layer of air, the **chamber**. The air
leaves through the **phase plug**: a solid block with ring-shaped slots that guide it from the diaphragm to a
small **throat**, where a horn takes over. Squeezing a large area into a small one (the **compression ratio**)
matches the light diaphragm to the air, which is why these drivers are so efficient.

## Why you should care
- **The chamber knee:** the chamber's air is a spring. Above a certain frequency it stops passing the diaphragm's
  motion on, and the top end rolls off. A thinner chamber or a lower compression ratio moves the knee up.
- **Chamber modes:** across the chamber the pressure is not even at high frequencies. At the first radial mode
  the output can fall into a deep dip. Smith's rule puts the slots where they cancel these modes: each slot drains
  its own share of the diaphragm, at the radius where that mode has no net effect.
- **The slots and the exit bore** add their own small resonances and friction losses.

## How to use it
In the driver library press **Design a compression driver…**. Set the diaphragm diameter, the dome height (0 for a
flat diaphragm; a dome bulges toward the plug, and the plug's underside follows it at the chamber depth), chamber depth,
compression ratio and number of ring slots (0 gives one central exit), the plug length, throat diameter and the
straight exit bore. The slots are placed by Smith's rule automatically (on a dome, the version for the dome's own
modes); the read-out lists their radii and widths, the chamber volume, the ideal chamber knee, the first chamber mode and the throat's own compression. Enter your motor values
(Re, Le, BL, moving mass, Fs, Qms, rear chamber). **Preview the response** solves the chamber and plug in 2D with
the losses in the narrow gaps and shows the level in an endless plane-wave tube at 1 mW, next to the ideal
chamber model, and the impedance. **Save to my library** stores the solved design: put it on any horn like a
catalog driver.

## Watch out for
- The result is a simulated design, not a product, and the library marks it so.
- Only flat and dome diaphragms with ring slots are modeled for now; ring (annular) diaphragms, radial slots, the
  voice-coil gap and the rear chamber's lining are not.
- On a dome no slot layout cancels a chamber mode completely: the chamber's springiness puts the slots' flow a
  little out of step with the dome. Smith's positions for the dome are the best choice at low frequency; near the
  mode the best place moves slightly outward.
- The motor values are yours: the defaults are an example, not a real driver's data.
""")
related("device:compression_driver", "device:horn", "panel:driver_library", "guide:devices")
add("sweep:param", "Run the design several times while stepping one value; results open overlaid.", """
## What it is
A parameter sweep: pick a design value (a line length, box depth, port tuning, wall distance), a range and a number of steps. SimCaste simulates each variant in turn and opens the results overlaid in Results.

## Why you should care
It answers "what if it were a bit longer?" without guessing, and shows the sensitivity of the design: if a 5 % change in a dimension moves the response a lot, build carefully.

## Watch out for
Each step is a full simulation. Steps that don't fit geometrically are skipped, and the dialog tells you which in advance.
""")
add("sweep:steps", "Number of variants to simulate, evenly spaced between From and To.", """
## What it is
How many versions are simulated.

## Why you should care
3-5 steps usually show the trend clearly. Time grows linearly: 5 steps take five times as long as one run.
""")

# ------------------------------------------------------------------ drive & crossover
add("drive:voltage", "Drive level in volts rms. 2.83 V is the standard (1 W into 8 Ω); +6 dB per doubling.", """
## What it is
The voltage applied to the driver for all graphs that depend on level (SPL, excursion, port air speed, current).

## Why you should care
Raise it to see behavior at your real listening level: double the voltage = +6 dB SPL, double the excursion and double the port air speed. The SPL graph's shape doesn't change, but the limits come closer.
""")
add("drive:gain", "Level trim for this driver in dB, applied instantly without re-simulating.", """
## What it is
A gain adjustment in decibels for this driver's signal.

## Why you should care
In multi-driver systems it balances levels between drivers (for example padding a sensitive mid down to match the woofer).
""")
add("drive:delay", "Delays this driver's signal (ms). Aligns sources so they arrive together.", """
## What it is
A pure time delay applied to the driver's signal.

## Why you should care
Drivers and mouths at different depths arrive at different times; delay realigns them so they sum properly through a crossover. 1 ms ≈ 34 cm of path difference.
""")
add("drive:polarity", "Flips the signal (+/−). Fixes cancellation when two sources are 180° out of step.", """
## What it is
Inverts the driver's signal.

## Why you should care
Around a crossover, two sources can be roughly opposite in phase; inverting one turns a deep cancellation dip into a sum. Also used in cardioid arrays.
""")
add("drive:hp", "High-pass filter for this driver. Essential below a ported enclosure's tuning to protect the cone.", """
## What it is
A filter that removes frequencies below its corner frequency (Butterworth or Linkwitz-Riley, chosen order).

## Why you should care
Below a vented box's tuning the cone is unloaded and excursion soars; a high-pass slightly below fb protects the driver. In multi-way systems it keeps low frequencies out of mids and tweeters.
""")
add("drive:lp", "Low-pass filter for this driver: keeps it out of frequencies it shouldn't play.", """
## What it is
A filter that removes frequencies above its corner.

## Why you should care
Subwoofers and woofers are usually low-passed at the crossover to the mains or mids, which also hides their cone breakup.
""")

# ------------------------------------------------------------------ graph tools and view options
for key, tip, text in (
    ("tool:ab", "Two draggable cursors that read values at two frequencies and show the difference.",
     "## What it is\nCursors A and B on a graph. The readout shows each curve's value at both and the difference.\n\n## Why you should care\nPerfect for measuring how much one design gains over another at a given frequency, or the slope of a roll-off between two points."),
    ("tool:peaks", "Finds and labels peaks and dips, with their Q (sharpness).",
     "## What it is\nAutomatic peak and dip detection on the main curve, with frequency, level and Q.\n\n## Why you should care\nIdentifies resonances quickly; Q tells you how narrow they are (high Q = narrow and often less audible, but longer ringing)."),
    ("tool:band", "Statistics over a draggable band: mean level, ripple and slope.",
     "## What it is\nA band you drag over the graph; the readout reports the mean, peak-to-peak ripple and slope (dB/octave) inside it.\n\n## Why you should care\nGives honest numbers for 'how flat is it from 40 to 120 Hz?' or 'what slope is this roll-off?'."),
    ("tool:ref", "A draggable horizontal reference line for reading levels against a target.",
     "## What it is\nA horizontal line you can drag to any level.\n\n## Why you should care\nUseful to check where curves cross a target (for example −3 dB from the passband) by eye."),
    ("tool:mark", "Markers: double-click a curve to pin its value; markers are listed on the right.",
     "## What it is\nPinned points on curves with their exact values.\n\n## Why you should care\nKeep track of interesting points (tuning, dips) while you change drive settings or compare runs."),
    ("view:smoothing", "Averages the curve over a fraction of an octave. Hides fine detail, shows the trend.",
     "## What it is\nFractional-octave smoothing (1/24 to 1/3 octave).\n\n## Why you should care\nSmoothing reflects how we hear broad balance, but it hides narrow resonances. Use it to compare trends, and turn it off when hunting for problems."),
    ("view:normalize", "Shifts curves so they meet at one frequency: compare shapes, not levels.",
     "## What it is\nNormalisation sets every curve to 0 dB at a chosen frequency (or to the on-axis curve).\n\n## Why you should care\nWhen comparing designs with different sensitivities, normalizing makes shape differences obvious."),
    ("view:range", "Vertical scale span of the graphs (dB).",
     "## What it is\nHow many decibels the vertical axis spans.\n\n## Why you should care\nA 50 dB span makes everything look flat; a 20 dB span exaggerates small ripples. Compare designs at the same span."),
    ("view:contrib", "Shows each source separately: the cone and every port or line mouth.",
     "## What it is\nThin extra curves for each driver and each port probe's estimated contribution.\n\n## Why you should care\nExplains where peaks and dips come from: sources adding or cancelling."),
    ("view:diff", "Shows overlaid runs as the difference from the main run.",
     "## What it is\nCompared runs are drawn as overlay − primary in dB.\n\n## Why you should care\nMakes small design changes easy to quantify; parameter sweeps read beautifully this way."),
):
    add(key, tip, text)

# ------------------------------------------------------------------ pressure field
add("field:show", "Animates the simulated air pressure inside and around the enclosure (pink = compression).", """
## What it is
The pressure field from the last simulation, shown in the 3D view and animated in slow motion: pink is compressed air, blue is rarefied air, black is at rest.

## How to read it
- Uniform color inside the box swinging back and forth: the air acts as one spring (low frequencies, below any internal resonance).
- Patterns with pink and blue regions inside: standing waves. Their nodes (black lines) are where pressure stays still.
- Waves moving away outside: the radiated sound. Choose the radiated color scale to see them.

## Why you should care
It makes the physics visible. You can see a port breathing at its tuning, a quarter-wave line's pressure maximum at its closed end, or both para-flex lines at work, which builds real intuition for design decisions.
""")
add("field:freq", "Which frequency's field to show. Slide through to watch patterns form at resonances.", """
## What it is
Selects the frequency of the displayed field (all simulated frequencies are stored).

## Why you should care
Jump to the frequencies of peaks and dips you saw in the graphs and look at what the air is doing there: it is the fastest way to understand an unexpected dip.
""")
add("field:mode", "Section through the air, or pressure painted on the inner walls with the enclosure cut open.", """
## What it is
How the field is displayed: a flat slice (side, top or front, positioned with the Cut slider), or the interior wall surfaces.

## Why you should care
Slices show the pattern in the air; the walls view shows where panels are pushed hardest, which is where bracing and damping help most.
""")
add("field:scale", "Color range: tuned to the loud inside, or to the much quieter wave leaving the enclosure.", """
## What it is
Which pressure counts as full color. Inside the box pressure is often 20-40 dB higher than outside.

## Why you should care
The inside scale shows internal patterns; the radiated scale shows the sound leaving the box (the inside then looks saturated).
""")
add("field:sweep", "Steps through the frequencies automatically, one cycle each: a slow movie of the enclosure.", """
## What it is
Automatic stepping of the frequency slider.

## Why you should care
A relaxing way to see how the field evolves from deep bass upward, and to spot frequencies worth a closer look.
""")

related("type:passive", "type:ported", "type:sealed", "param:max_added_mass_g", "wiz:fb", "graph:x", "guide:enclosures")
