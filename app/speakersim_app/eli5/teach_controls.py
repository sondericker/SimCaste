"""Teaching pages for controls: display options, graph tools, drive & crossover, the 3D field controls,
mesh and sweep settings, placement, the setup checklist, key metrics and the wizard settings."""
from . import DEEP, deep, img, related


def more(key, text):
    DEEP[key] = DEEP.get(key, "").rstrip() + "\n\n" + text.strip()


# ====================================================================== display options (Analysis ▸ Display)
deep("view:smoothing", """
## In plain words
Smoothing averages each curve over a small band of neighbouring frequencies, like blurring a photo slightly. Fine wiggles disappear and the overall trend stands out.

## The choices
- **Off**: the raw simulated curve, every detail.
- **1/48, 1/24 octave**: very light. Removes only the finest wiggles.
- **1/12, 1/6 octave**: moderate. Close to how we perceive tonal balance.
- **1/3 octave**: strong. Shows only broad trends (typical for room measurements).
- **1/2 octave, 1 octave**: very strong. Only the overall tilt remains.

SimCaste averages in the power domain over a band whose width is that fraction of an octave around each frequency.

## When to use it
- **Comparing designs** for overall balance: 1/6 or 1/3 octave.
- **Hunting for resonances**: turn it **off**. Smoothing hides narrow peaks and dips, which can still ring audibly (see [[graph:csd]]).

## Example
A quarter-wave design shows 6 dB of ripple unsmoothed. At 1/3 octave it looks nearly flat. Both are true; they answer different questions.

## Watch out for
Smoothing cannot add detail that wasn't simulated. If curves look jagged at Off, increase [[sweep:density]] instead.
""")
related("view:smoothing", "view:range", "sweep:density", "graph:spl", "guide:reading")

deep("view:normalize", """
## In plain words
Slides curves up or down so they line up at a point you choose. Then you compare **shapes**, not loudness.

## The choices
- **None**: the real levels (in dB SPL).
- **To on-axis SPL**: every curve is shown relative to the on-axis response. The on-axis becomes a flat 0 dB line, and off-axis or reflection curves show how they differ from it. Great for directivity.
- **At frequency**: every curve is shifted to 0 dB at the frequency in the **at** box below (for example 100 Hz).

## Example
Two subwoofer designs: one is 2 dB more sensitive. Without normalising it looks "better everywhere". Normalised at 80 Hz, you see the real difference: the other design reaches 5 Hz deeper.

## When to use it
- Comparing runs with different sensitivity or drive levels.
- Checking whether a design change altered the **shape** of the bass, not just the level.

## Watch out for
Normalising hides real sensitivity differences. Switch it back to None when loudness matters (for example max SPL).
""")
related("view:normalize", "view:diff", "view:normalize_at", "graph:spl", "view:compare")

deep("view:range", """
## In plain words
How tall the window is in decibels: how many dB fit between the top and the bottom of the graph.

## The choices
- **Auto**: SimCaste picks a span that fits the curves.
- **50 / 40 / 30 / 20 dB**: a fixed span below the maximum.

## How it changes what you see
- **50 dB**: everything looks smooth and flat; good for seeing the whole roll-off.
- **20 dB**: small ripples look big; good for judging flatness in the passband.

## Why you should care
The same curve can look excellent or terrible depending on the span. When comparing designs or screenshots, always use the **same** span. Audio publications usually show 5 dB per grid division for a fair picture.
""")
related("view:range", "view:smoothing", "graph:spl", "guide:reading")

deep("view:contrib", """
## In plain words
Shows each sound source as its own thin curve: the cone of each driver, and the sound from each port or line mouth, alongside the total.

## How to read it
- Where the thin curves add up to more than either alone, the sources are **in phase**: they help each other.
- Where the total is **below** the louder source, they are **cancelling** (out of phase).
- In a ported box: the port curve peaks near Fb, the cone curve dips there, and the total is smooth. Below Fb they fight each other and the total drops steeply.

@img concept_helmholtz | Cone and port work as a team near the tuning frequency.

## Why you should care
It explains every peak and dip in the total: which source makes it and why. It is the quickest way to understand a confusing response.

## Watch out for
Port and mouth contributions are estimated as point sources from the measured air flow (see [[graph:port_cone]]), so they are most accurate in the bass. They need a [[setup:probes|probe]] in each opening.
""")
related("view:contrib", "graph:port_cone", "graph:spl", "setup:probes")

deep("view:diff", """
## In plain words
Instead of drawing other runs as their own curves, draw **how much they differ** from the main run. 0 dB means "the same"; +2 dB means "2 dB louder here".

## How to use it
1. Pick the main run in the **Run** selector (top left of Analysis).
2. Tick one or more runs under **Compare with**.
3. Turn on this option. Each compared run becomes a difference curve around a 0 dB line.

## Example
A [[sweep:param|parameter sweep]] of line length in 5 steps: in difference mode you see exactly which frequencies each extra 10 cm helps (+) or hurts (−).

## Why you should care
Small changes (1-2 dB) are hard to see between two full curves but obvious as a difference.

## Watch out for
The difference is relative to the main run. If you change the main run, all difference curves change.
""")
related("view:diff", "view:compare", "view:run", "sweep:param", "view:normalize")

# ====================================================================== graph tools
deep("tool:ab", """
## In plain words
Two movable vertical lines, A and B, that read the exact value of every curve at two frequencies and show the difference.

## How to use it
1. Click **A|B** on a graph. Two cursors appear.
2. Drag A and B to the frequencies you care about.
3. The readout above the graph shows each curve's value at A and at B, plus B − A.

## Example uses
- **Roll-off slope**: put A at 40 Hz and B at 20 Hz on the SPL graph. B − A of −24 dB over one octave confirms a 4th-order (ported) slope.
- **Design gain**: compare two runs at 30 Hz to read how many dB the bigger box gains.
- **Impedance**: read the two peak frequencies of a ported box.

## Tip
The ordinary hover cursor is linked across all graphs, so hovering at 40 Hz on SPL shows 40 Hz on impedance and excursion too.
""")
related("tool:ab", "tool:band", "tool:peaks", "tool:mark", "guide:reading")

deep("tool:peaks", """
## In plain words
Finds the bumps and dips in the main curve automatically and labels each one with its frequency, level and **Q** (how sharp it is).

## How to use it
Click **Peaks** on a graph. Triangles mark peaks (pointing up) and dips (pointing down), with labels.

## What Q means here
Q is the centre frequency divided by the width of the peak at −3 dB. **Q = 1** is a broad, gentle hump spanning more than an octave; **Q = 10** is a narrow spike. High-Q peaks are narrow (often less audible in the frequency response) but ring for longer (see [[graph:csd]]).

## Example uses
- **Impedance**: find the two peaks of a ported box and the line resonances of a TL instantly.
- **SPL**: find the frequency of a dip to look at in the [[graph:field|3D pressure field]].
- **EQ**: the frequency, gain and Q of a peak are exactly what you enter into a parametric equaliser to correct it.
""")
related("tool:peaks", "graph:z", "graph:spl", "tool:ab", "graph:csd")

deep("tool:band", """
## In plain words
Drag a shaded band over part of the graph, and SimCaste measures that part: the average level, how much it wobbles, and how much it tilts.

## How to use it
Click **Band**, then drag the band's edges to the range you want (for example 40-120 Hz).

## What it reports
- **Mean**: the average level in the band (power average for dB curves).
- **Ripple**: highest minus lowest point (peak-to-peak), in dB. Lower is flatter.
- **Slope**: the best-fit tilt in dB per octave. 0 is flat; negative falls toward the treble.

## Example uses
- "How flat is my sub from 30 to 80 Hz?" Read the ripple.
- "What's the roll-off slope below F3?" Put the band over the roll-off and read the slope (12 dB/oct sealed, 24 dB/oct ported).
- "Is my impedance above 3.2 Ω from 20 to 200 Hz?" Read the minimum.
""")
related("tool:band", "metric:ripple", "tool:ab", "tool:ref")

deep("tool:ref", """
## In plain words
A horizontal line you can drag to any level, like holding a ruler against the screen.

## How to use it
Click **Ref**, then drag the line up or down. Its level is shown on the line.

## Example uses
- Put it 3 dB below the passband and see exactly where each run crosses it (its F3).
- Put it at your amplifier's minimum impedance (for example 3.2 Ω) on the impedance graph and check the curve stays above it.
- Put it at Xmax on the excursion graph (it is drawn automatically there) or at 17 m/s on the port-velocity graph.
""")
related("tool:ref", "tool:band", "tool:ab", "metric:f3")

deep("tool:mark", """
## In plain words
Pins: double-click on a curve to drop a marker that shows the exact value at that point. Markers stay when you change settings, so you can see how things move.

## How to use it
- **Double-click** a curve to add a marker (M1, M2…). This works while **Mark** is switched on (it is on by default); switch it off to stop double-clicks dropping markers.
- All markers are listed in the **Markers** panel on the right. **Clear all** removes them.

## Example uses
- Mark the port tuning and the F3, then change the [[drive:hp|high-pass filter]] and watch the curve move away from the markers.
- Mark a dip you want to investigate, then open the 3D pressure field at that frequency.
""")
related("tool:mark", "view:markers", "tool:ab", "tool:peaks")

# ====================================================================== drive & crossover
deep("drive:voltage", """
## In plain words
The voltage the amplifier sends to this driver (rms). Every level-dependent graph (SPL, excursion, port air speed, current, power) updates instantly, with no new simulation.

## Reference values
- **2.83 V** is the industry standard: 1 W into 8 Ω (2 W into 4 Ω). Sensitivity is quoted at this level.
- Power into a resistor: P = V² / R. 10 V into 4 Ω is 25 W; 20 V is 100 W; 40 V is 400 W.

## What changes when you raise it
- SPL rises **6 dB per doubling** of voltage. The shape stays the same.
- Excursion, cone velocity, port air speed and current all **double** per doubling.
- So the limits ([[param:Xmax_mm|Xmax]], port noise, thermal) come closer.

> **Try this:** set the voltage to your real amplifier's level (for example 20 V for about 100 W into 4 Ω). Then check the [[graph:x|excursion]] and [[graph:port_v|port velocity]] graphs against their limit lines.

## Why it doesn't need a new simulation
Sound in air is linear: twice the push gives exactly twice the pressure. SimCaste stores the response per volt and scales it instantly.
""")
related("drive:voltage", "drive:gain", "graph:maxspl", "graph:x", "graph:port_v", "metric:sensitivity")

deep("drive:gain", """
## In plain words
A volume knob for this one driver, in dB. Use it to balance drivers against each other.

## How it differs from Voltage
Voltage is the amplifier level for the whole system's reference. Gain is an extra trim on top, per driver. +6 dB of gain is the same as doubling that driver's voltage.

## Example uses
- A midrange is 4 dB more sensitive than the woofer: set its gain to −4 dB so they match.
- Two subwoofers in different boxes: trim the louder one down.
- Boundary placement adds bass: trim the sub down a few dB to compensate.

## Why you should care
It makes multi-driver balancing instant: no re-simulation, and every graph (including excursion and limits) uses the new level.
""")
related("drive:gain", "drive:voltage", "drive:delay", "drive:polarity", "drive:enabled")

deep("drive:delay", """
## In plain words
Makes this driver's sound start a little later, in milliseconds. Used to line up drivers so their sound arrives together.

## Why drivers need it
Sound takes about **2.9 ms per metre** (1 ms ≈ 34 cm). If one source sits further back (a woofer's voice coil behind a tweeter's, or a para-flex mouth far from the cone), its sound arrives late. Delaying the **closer** driver aligns them.

## How to use it
1. Look at the [[graph:phase|phase]] or [[graph:step|step response]] of the system around the crossover.
2. Add delay to the earlier-arriving driver in small steps (0.1-0.5 ms).
3. The best value gives the smoothest summed response through the crossover, and a single clean step.

## Example
A subwoofer 1.5 m behind the main speakers: delay the mains by about 4.4 ms so the bass arrives with them.

## Watch out for
Delay changes how drivers add at **every** frequency where they overlap. A large delay can create a comb of dips if both play the same range.
""")
related("drive:delay", "drive:polarity", "graph:phase", "graph:step", "graph:gd")

deep("drive:polarity", """
## In plain words
Flips this driver's signal upside down: when it would push, it pulls. Its sound becomes exactly opposite (180°).

## When it helps
- **Around a crossover**, two drivers can end up roughly opposite in phase. Instead of adding, they cancel and make a deep dip. Flipping one turns the dip into a sum. With 2nd-order (12 dB/octave) Butterworth or Linkwitz-Riley crossovers, one driver usually needs inverting.
- **Cardioid subwoofer arrays** use one rear-facing, inverted and delayed driver to cancel sound behind the array.

## How to check
Look at the SPL with [[view:contrib|contributions]] on. If the total dips below both drivers around the crossover, try inverting one.

@img concept_phase | 180° apart, two equal waves cancel completely.

## Watch out for
Polarity on its own does not fix a timing difference (see [[drive:delay]]). It is a flip, not a delay.
""")
related("drive:polarity", "drive:delay", "drive:hp", "drive:lp", "graph:phase")

deep("drive:hp", """
## In plain words
A **high-pass** filter lets high frequencies through and removes low ones, below the frequency you set. It protects drivers from bass they can't handle.

## The choices
- **Type**: **Butterworth** (1st-4th order) is the flattest single filter. **Linkwitz-Riley** (2nd, 4th, 8th) is designed so a high-pass and a low-pass at the same frequency add up flat. That's the usual choice for crossovers.
- **Order** sets the steepness: 1st = 6 dB/octave, 2nd = 12, 3rd = 18, 4th = 24, 8th = 48 dB/octave.
- **Frequency**: the corner (−3 dB for Butterworth, −6 dB for Linkwitz-Riley).

## Example uses
- **Ported or line subwoofer**: an LR4 high-pass at about 0.7-0.8 × Fb. Below the tuning the cone is unloaded and its excursion soars; this filter stops that, often allowing several dB more clean output.
- **Mains with a subwoofer**: high-pass at the crossover (for example 80 Hz LR4) so the mains don't waste excursion on deep bass.

@img concept_crossover | A low-pass for the sub and a high-pass for the mains, adding up flat (Linkwitz-Riley 4th order).

> **Try this:** on a ported design, look at [[graph:x|Cone excursion]], then add an LR4 high-pass at 0.75 × Fb. The excursion below the tuning collapses.
""")
related("drive:hp", "drive:lp", "graph:x", "graph:maxspl", "type:ported", "drive:polarity")

deep("drive:lp", """
## In plain words
A **low-pass** filter lets low frequencies through and removes high ones, above the frequency you set.

## The choices
The same filter types and orders as the [[drive:hp|high-pass]]: Butterworth 1st-4th, Linkwitz-Riley 2nd/4th/8th.

## Example uses
- **Subwoofer**: low-pass at the crossover to the main speakers (often 60-100 Hz, LR4). That keeps voices out of the sub and its position unnoticeable.
- **Woofer in a 2-way**: low-pass where the tweeter or midrange takes over, before the cone starts to beam or break up.
- **Hide port and line resonances**: a quarter-wave or para-flex line has ripples above its working band, and a low-pass below them keeps them quiet.

@img concept_crossover | Crossovers share the frequency range between drivers.

## Watch out for
Filters change the phase. When two drivers overlap at a crossover, check the summed SPL and adjust [[drive:polarity]] or [[drive:delay]] if there's a dip.
""")
related("drive:lp", "drive:hp", "drive:polarity", "drive:delay", "graph:spl")

# ====================================================================== 3D pressure field (Design ▸ under the 3D view)
deep("field:show", """
## In plain words
Turns the 3D view into a slow-motion movie of the air: the box is cut open and the air is coloured by pressure. **Pink** is squeezed air (compression), **blue** is stretched air (suction), **black** is air at rest.

## How to use it
1. Run a simulation first: the button appears when the project has results with stored fields.
2. Press **Show pressure** under the 3D view.
3. Choose the run, the display ([[field:mode]]), where to cut ([[field:cut]]), and the frequency ([[field:freq]]).
4. Drag the **Cone cycle** slider ([[field:phase]]) to step through one in-out cycle by hand; **Pause / Play** freezes or restarts the animation.

## How to read it
- **The whole box one colour, swinging pink-blue**: the air is a single spring (low frequencies, below any internal resonance).
- **Pink and blue regions inside at the same time**: standing waves. The black lines between them (nodes) stay still.
- **Rings moving outward outside**: the sound leaving the box. Switch to the radiated [[field:scale|scale]] to see them clearly.

@img field | A para-flex at one frequency: the long line's standing wave and the sound leaving the mouth.

## Why you should care
It makes the physics visible: you can see why a dip happens, where a fold resonates, and where damping material would help.
""")
related("field:show", "field:freq", "field:phase", "field:mode", "field:cut", "field:scale", "field:sweep", "graph:field")

deep("field:freq", """
## In plain words
Which frequency's air movement you are watching. The slider is fine-grained: about a thousand positions from the lowest to the highest simulated frequency, so you can creep up on a resonance a fraction of a hertz at a time.

## Simulated or blended?
The label tells you:
- **simulated**: this exact frequency was solved by the FEM. The picture is exact.
- **blended 72-79**: between two simulated frequencies. The pressure field is blended smoothly from its two neighbours, and the drivers' motion is taken at the exact frequency. It's a good visual guide, but a very narrow resonance that falls between two simulated frequencies won't show its full strength. For that, raise the [[sweep:density|sweep density]] and run again.

## How to use it
- Drag the slider, or click it and use the arrow keys for the finest steps (Page Up/Down for bigger ones).
- Jump to frequencies you found in the graphs: an SPL dip, an impedance peak, a line resonance.
- Tick [[field:sweep|Sweep]] to glide through the range automatically.

## Example
On a transmission line, move to the first impedance peak above the tuning: you'll see the 3/4-wave standing wave, with two nodes along the line. That explains the ripple in the response at that frequency.
""")
related("field:freq", "field:sweep", "field:show", "sweep:snap", "tool:peaks")

deep("field:mode", """
## In plain words
How the pressure is displayed: on a flat slice through the air, or painted on the inside walls of the box.

## The choices
- **Section · side**: a vertical slice from front to back (seen from the side). The best view for folded lines and para-flex designs.
- **Section · top**: a horizontal slice, seen from above.
- **Section · front**: a vertical slice parallel to the baffle.
- **Inside walls**: the box is cut open and the pressure is painted on the inner surfaces.

Move the slice through the box with the [[field:cut|Cut]] slider.

## Why you should care
Slices show the pattern of waves in the air. The walls view shows which panels are pushed hardest, which is where bracing and damping help most (SimCaste treats walls as rigid, but the pressure on them is real).
""")
related("field:mode", "field:cut", "field:show", "field:scale")

deep("field:scale", """
## In plain words
Sets which pressure counts as "full colour". Inside a box the pressure is far higher than the sound leaving it, so one scale can't show both well.

## The choices
- **Inside scale**: tuned to the loud pressure inside the box and lines. Internal standing waves are clear; the outside looks almost black.
- **Radiated scale**: tuned to the much quieter sound outside (often 20-40 dB lower). You see the waves leaving the box and wrapping around it; the inside looks saturated.

## Why you should care
Use the inside scale to understand resonances and folds; use the radiated scale to see how the sound spreads, for example from a port mouth near the floor.
""")
related("field:scale", "field:show", "field:mode")

deep("field:sweep", """
## In plain words
Glides the frequency slider slowly upward while the animation plays: a slow movie of the box from the deepest bass to the top of the range (about 50 seconds for the whole range), then it starts again at the bottom.

## How to use it
Tick **Sweep** under the 3D view. Untick it to stop on the current frequency. It only moves while the animation plays (not while paused).

## What to look for
- At the bottom of the range the whole box breathes as one.
- As frequency rises, standing waves appear inside lines and chambers, one more node at each resonance.
- Outside, the sound changes from spreading evenly in all directions to beaming forward.
""")
related("field:sweep", "field:freq", "field:show")

# ====================================================================== mesh + sweep settings
deep("mesh:quality", """
## In plain words
How finely the air is cut into small pieces (tetrahedra) for the simulation. Finer is more accurate, especially at higher frequencies, but takes longer.

## What it controls
The number of elements per **wavelength** at the highest frequency ([[mesh:f_max]]). SimCaste uses curved, second-order elements, which need only about 5 per wavelength for good accuracy.

@img concept_fem_mesh | The mesh: the air cut into small pieces, finer where it matters.

## The presets
- **Quick preview** (4 elements per wavelength): fast looks and big parameter sweeps.
- **Standard** (5): the default; accurate for most designs.
- **Fine** (6): to confirm a final design before you build.
- **Very fine** (8): when sharp features near the top of the range need checking.

## How to check it is fine enough
Run once at Standard and once at Fine. If the curves agree (within a fraction of a dB, peaks within about 1%), Standard was enough. If peaks shift, keep the finer setting.

> **Try this:** press **Preview mesh** (key M). You'll see the elements, their count and the estimated solve time. Changing the quality and previewing again shows the cost.

## Watch out for
Solve time grows quickly: roughly double the element count per step up in quality, and much more if you raise f max at the same time.
""")
related("mesh:quality", "mesh:f_max", "act:preview_mesh", "guide:fem", "guide:accuracy")

deep("mesh:f_max", """
## In plain words
The highest frequency the mesh is built to handle. The element size is chosen so waves at this frequency are drawn by enough points.

## How it is set
Automatically: SimCaste builds the mesh for the top of the **3D** range, that is the [[sweep:fem_fmax|3D solver switchover]] (or the end of the sweep if that is lower). The fast analytic model above the switchover needs no mesh. [[mesh:quality|Mesh quality]] decides how fine the mesh is at that frequency.

## The cost
Wavelength shrinks as frequency rises, so elements must shrink too. In 3D, doubling f max means elements half the size, which is about 8 times as many elements and much longer solves. Simulate only as high as you need: for a subwoofer 200-300 Hz is plenty; for a midrange, a little above its crossover.

@img concept_wavelength | Higher frequency → shorter waves → smaller elements.
""")
related("mesh:f_max", "mesh:quality", "sweep:range", "setup:preflight")

deep("sweep:range", """
## In plain words
The lowest and highest frequency the simulation solves.

## How to choose
- **Bottom**: about an octave below the lowest tuning or F3, so the roll-off, excursion rise and group delay below tuning are visible. For a sub tuned to 30 Hz, start at 15 Hz.
- **Top**: a little above the highest frequency the driver will play in this box (its crossover), so the low-pass region and any line resonances above the band show. Subwoofers: 200-300 Hz. Mid-bass: 500-1000 Hz.

## The cost
Each extra octave at the top costs much more than one at the bottom, because the mesh must be finer (see [[mesh:f_max]]).

## Example
A para-flex top cabinet crossed at 400 Hz: simulate 30-600 Hz. The examples use 15-250 Hz for subs and up to 800 Hz for the para-flex mid.
""")
related("sweep:range", "sweep:density", "mesh:f_max", "setup:simulation")

deep("sweep:density", """
## In plain words
How many frequencies are solved per octave. More points draw smoother curves and catch narrow resonances, but each one costs a solve.

## How to choose
- **6-8 per octave**: quick looks at simple sealed or ported boxes.
- **12 per octave**: the usual choice.
- **24 per octave or more**: lightly damped lines, para-flex and bandpass designs with sharp resonances, or when you need accurate Q values.

## Why it matters
Points are spaced evenly on the log axis. A resonance with Q = 10 is only about 1/7 octave wide; with 6 points per octave it can fall between two points and be missed or look smaller than it is. [[view:smoothing|Smoothing]] can't recreate detail that wasn't solved.

## The cost
Solve time grows in proportion to the number of frequencies. SimCaste speeds up neighbouring frequencies by re-using work, so doubling the density costs a little less than double.
""")
related("sweep:density", "sweep:range", "view:smoothing", "tool:peaks")

deep("sweep:sphere", """
## In plain words
Computes the sound in every direction around the speaker, not just in front and on the horizontal and vertical arcs. That full picture is needed for total sound power, directivity index, the spinorama and the 3D balloon.

## What it is
A number of far-field directions spread evenly over a sphere. Zero turns it off. A few hundred points are plenty for bass and mid-bass, where the patterns are smooth.

## Which graphs need it
[[graph:power|Sound power]], [[graph:di|Directivity index]] (full-sphere version), [[graph:spin|Spinorama]] sound power curves, [[graph:er|early reflections]] (most accurate), and the [[graph:balloon|directivity balloon]]. They are greyed out until a run with sphere points exists.

## The cost
Small: the far field is computed from the stored sphere surface after the solve. It adds some time and file size, not much.
""")
related("sweep:sphere", "graph:power", "graph:balloon", "graph:spin", "graph:di")

deep("sweep:snap", """
## In plain words
Which frequencies keep a copy of the full 3D pressure field, for the pressure-field views. Normally you leave this empty and SimCaste keeps all of them.

## How it works
Storing the pressure at every mesh point for every frequency takes space. SimCaste stores every simulated frequency while the total stays within a size budget. If you enter a list here, only those frequencies are stored.

## When to set it
Only for very large meshes where file size matters. Then enter the frequencies you want to look at (for example the tuning and the line resonances).
""")
related("sweep:snap", "field:freq", "graph:field")

deep("sweep:losses", """
## In plain words
Real air rubs against the walls and exchanges heat with them. In the thin layer of air next to every surface, a little sound energy is lost each cycle. This setting adds those losses to the simulation.

## Where it matters
- **Narrow ports and slots**: the losses lower and broaden the tuning peak slightly.
- **Long transmission lines and para-flex channels**: lots of wall area, so the higher line resonances are damped noticeably.
- **Big open boxes**: almost no effect.

## Accuracy
SimCaste's implementation is validated against Kirchhoff's analytic solution for sound in tubes, within about 2%.

## When to turn it off
Only when comparing with a lossless textbook model. Otherwise leave it on, or line resonances come out unrealistically sharp.
""")
related("sweep:losses", "type:tl", "type:paraflex", "guide:accuracy")

deep("sweep:param", """
## In plain words
"What if it were a bit longer?" A parameter sweep answers that for you: it simulates the same design several times, changing one value step by step, and shows all the results overlaid.

## How to use it
1. Open **Simulation ▸ Parameter sweep…** (Ctrl+Shift+P), or the **Parameter sweep…** button on the Simulate page.
2. Pick a value to vary: a line length, box depth, port tuning, wall distance or driver position.
3. Set **From**, **To** and the number of [[sweep:steps|Steps]].
4. The dialog checks which steps fit geometrically and estimates the total time.
5. Run. The results open overlaid in Analysis, ready to compare (try [[view:diff|difference mode]]).

## Example
Sweep a para-flex long-line length from 2.2 to 2.8 m in 4 steps: watch the low tuning move down and the ripple pattern shift.

## Why you should care
It shows how sensitive the design is. If a 5% change moves the response a lot, build carefully; if not, you have freedom.

## Watch out for
Each step is a full simulation, so time adds up. Steps that don't fit are skipped, and the dialog lists them in advance.
""")
related("sweep:param", "sweep:steps", "view:diff", "view:compare")

deep("sweep:steps", """
## In plain words
How many versions of the design a parameter sweep simulates, spaced evenly between From and To.

## How to choose
3-5 steps usually show the trend clearly. More steps give a smoother picture but take proportionally longer: 5 steps take about five times as long as one run.

## Example
From 30 to 40 Hz in 3 steps simulates 30, 35 and 40 Hz.
""")
related("sweep:steps", "sweep:param")

# ====================================================================== placement
img("place:free", ("concept_boundaries", "Free space vs floor vs corner: each hard surface adds a mirror-image source."))
more("place:free", """
## When to use it
- Comparing designs on equal terms.
- Matching datasheets and anechoic measurements.
- Midrange and tweeter work, where boundaries matter less.

> **Try this:** run the same design in Free space and in Corner and compare. The extra bass is entirely due to placement.
""")
related("place:free", "place:floor", "place:floor_back", "place:corner", "setup:placement")

img("place:floor", ("concept_boundaries", "The floor acts as a mirror: a second, image speaker below it."))
more("place:floor", """
## Example
A subwoofer with its port 10 cm above the floor: the cancellation dip lands far above its working range, leaving almost a clean +6 dB in the bass. Raise the same box to 1 m and a dip appears near 100-150 Hz.
""")
related("place:floor", "place:free", "place:floor_back", "setup:placement", "graph:spl")

img("place:floor_back", ("concept_boundaries", "Floor and wall: two mirrors, more bass, two dips set by the distances."))
related("place:floor_back", "place:floor", "place:corner", "setup:placement")

img("place:corner", ("concept_boundaries", "A corner adds three mirrors: the most bass, the least even."))
related("place:corner", "place:floor_back", "place:free", "setup:placement")

# ====================================================================== setup checklist
for k, extra in (
    ("setup:enclosure", "> **Try this:** select the enclosure in the Project tree. The Properties panel shows its inside and outside sizes and net volume, in your units."),
    ("setup:drivers", "> **Try this:** select a driver in the Project tree, then use **Driver library…** to swap the model. All graphs follow after the next run."),
    ("setup:axis", "> **Try this:** for a para-flex with its mouth at the bottom, keep the axis on the driver if you listen in front of it. Use **Pick a panel** if the mouth is the main source and faces you."),
    ("setup:probes", "> **Try this:** add an interior probe at the closed end of a line and another near the mouth. After a run, the [[graph:interior]] graph shows the pressure difference between them."),
    ("setup:placement", "@img concept_boundaries | Hard surfaces act like mirrors that add bass."),
    ("setup:simulation", "@img concept_pipeline | What happens when you press Run."),
    ("setup:preflight", "> **Try this:** remove a driver's model and press Run. The preflight shows a red item with a button to fix it."),
):
    more(k, extra)
related("setup:enclosure", "act:wizard", "act:import", "act:orient", "item:enclosure")
related("setup:drivers", "act:add_driver", "act:library", "panel:driver_table", "guide:drivers")
related("setup:axis", "graph:spl", "graph:polar_h", "graph:spin")
related("setup:probes", "act:port_probe", "act:point_probe", "act:line_probe", "graph:port_v", "graph:line_p")
related("setup:placement", "place:free", "place:floor", "place:floor_back", "place:corner")
related("setup:simulation", "sweep:range", "sweep:density", "mesh:quality", "mesh:f_max", "sweep:sphere", "sweep:losses")
related("setup:preflight", "setup:simulation", "act:run")

# ====================================================================== key metrics
for k, extra, rel in (
    ("metric:sensitivity", "## Example\n88 dB at 2.83 V is a typical hi-fi woofer system; 95 dB and up is pro-audio territory. To play 6 dB louder than a 88 dB speaker, a 94 dB one needs a quarter of the amplifier power.",
     ("param:sensitivity_dB", "graph:spl", "graph:eff", "drive:voltage")),
    ("metric:f3", "@img concept_spl_reading | F3 is where the response first falls 3 dB below the passband.",
     ("metric:f6", "metric:f10", "graph:spl", "tool:ref")),
    ("metric:f6", "## Example\nA sealed box with F3 = 45 Hz and a ported box with F3 = 40 Hz may have nearly the same F6. The sealed box's gentler slope catches up.",
     ("metric:f3", "metric:f10", "graph:spl")),
    ("metric:f10", "## Example\nIn a typical living room, a sub's F10 of 25 Hz in free space often means audible, useful output down to the low 20s.",
     ("metric:f3", "metric:f6", "setup:placement")),
    ("metric:ripple", "> **Try this:** use the [[tool:band|Band]] tool to measure ripple over your own choice of range. The metric uses the reference band; the tool lets you pick.",
     ("tool:band", "graph:spl", "view:smoothing")),
    ("metric:max spl", "> **Try this:** add a high-pass filter and watch Max SPL. Below the tuning it often rises, because the cone no longer wastes excursion on frequencies it can't play.",
     ("graph:maxspl", "graph:vmax", "drive:hp")),
    ("metric:zmin", "## Example\nA nominal 4 Ω driver typically shows Zmin around 3.2-3.6 Ω. Two in parallel make about 1.7 Ω, too low for many amplifiers.",
     ("graph:z", "param:nominal_impedance_ohm", "param:Re_ohm")),
    ("metric:tuning fb", "@img concept_impedance | The impedance dip between the two peaks is the port tuning.",
     ("wiz:fb", "graph:z", "type:ported")),
    ("metric:z peak", "@img concept_impedance | Impedance peaks mark resonances of the driver-plus-box system.",
     ("graph:z", "tool:peaks")),
    ("metric:max excursion", "@img concept_excursion | Compare the peak excursion with Xmax.",
     ("graph:x", "param:Xmax_mm", "drive:hp", "drive:voltage")),
    ("metric:max air velocity", "> **Try this:** raise the drive voltage to your real level and watch this number. Double the voltage, double the air speed.",
     ("graph:port_v", "graph:port_mach", "wiz:port_diameter")),
    ("metric:peak efficiency", "## Example\nA sealed hi-fi woofer: about 0.3-0.5%. A well-loaded para-flex or quarter-wave sub in its band: 1-3%.",
     ("graph:eff", "metric:sensitivity")),
):
    more(k, extra)
    related(k, *rel)

# ====================================================================== wizard settings
img("wiz:volume", ("concept_q_shapes", "Sealed box: smaller volume → higher Q (hump), bigger → lower Q."))
related("wiz:volume", "param:Vas_L", "type:sealed", "type:ported", "wiz:fb")
img("wiz:fb", ("concept_helmholtz", "The port tuning is the bounce frequency of the port's air on the box's air."))
related("wiz:fb", "metric:tuning fb", "wiz:port_diameter", "type:ported", "graph:x")
img("wiz:port_diameter", ("concept_helmholtz", "A bigger port means slower air (less noise), but it must be longer for the same tuning."))
related("wiz:port_diameter", "wiz:fb", "graph:port_v", "graph:port_mach", "wiz:slot_height")
related("wiz:slot_height", "wiz:port_diameter", "wiz:fb", "graph:port_v")
img("wiz:line_length", ("concept_standing_wave", "Quarter-wave: the line is a quarter of a wavelength long at its tuning."))
related("wiz:line_length", "type:tl", "wiz:line_area_ratio", "wiz:line_loss", "graph:line_p")
related("wiz:line_area_ratio", "wiz:line_length", "param:Sd_cm2", "type:tl", "type:paraflex")
related("wiz:line_loss", "wiz:line_length", "sweep:losses", "type:tl", "graph:line_u")
related("wiz:rear_volume", "wiz:front_volume", "type:bandpass4")
related("wiz:front_volume", "wiz:rear_volume", "wiz:fb", "type:bandpass4")
related("wiz:power_w", "drive:voltage", "graph:x", "graph:port_v", "param:power_aes_W")
related("wiz:proportions", "wiz:wall", "wiz:volume")
related("wiz:wall", "wiz:proportions", "guide:accuracy")
related("wiz:folds", "wiz:line_length", "type:tl")
related("wiz:f_htr", "type:paraflex", "wiz:pf_fold", "wiz:fb")
related("wiz:pf_fold", "type:paraflex", "wiz:pf_orientation", "wiz:f_htr")
related("wiz:pf_orientation", "type:paraflex", "wiz:pf_fold", "place:floor")
for k, extra in (
    ("wiz:power_w", "## Example\nA 4 Ω sub on a 250 W amplifier: enter 250 W. The wizard converts it to about 32 V and checks the excursion and port air speed at that level."),
    ("wiz:rear_volume", "> **Try this:** shrink the rear chamber and watch the predicted band's lower edge move up and the bump at its low end grow."),
    ("wiz:front_volume", "> **Try this:** make the front chamber smaller: the band widens and the peak output falls. Make it bigger: a narrower, louder band."),
    ("wiz:folds", "> **Try this:** compare 2 and 4 folds for the same line length. The box becomes taller and shallower or the other way round, while the predicted tuning stays almost the same."),
    ("wiz:wall", "## Example\n18-19 mm (3/4\") MDF or birch plywood is standard for hi-fi; 25 mm or braced 18 mm for big subwoofers."),
    ("wiz:slot_height", "> **Try this:** switch the port shape to Slot and compare the box depth needed against a round tube of the same area."),
):
    more(k, extra)
