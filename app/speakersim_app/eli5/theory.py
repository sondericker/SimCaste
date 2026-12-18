"""Help Center guide pages: theory of operation, how the FEM works, sound basics, drivers, enclosures,
reading graphs, accuracy, and the glossary. Keys: guide:<name>."""
from ..explain_kb import _t
from . import add, img, related

# ------------------------------------------------------------------ titles (explain_kb.T)
for key, title, plain in (
    ("guide:start", "Welcome to the Help Center",
     "Everything SimCaste can explain lives here: every graph, every driver parameter, every setting and button, "
     "plus the theory behind the simulation. Pick a topic on the left or search for a word."),
    ("guide:theory", "Theory of operation",
     "What SimCaste actually does when you press Run: from your box and drivers to a 3D model of the air, a "
     "solved sound field at every frequency, and the graphs you read."),
    ("guide:fem", "How the finite element method (FEM) works",
     "The FEM cuts the air into thousands of tiny pieces, writes a simple equation for each piece, and solves "
     "them all together. That is how SimCaste predicts sound without guessing."),
    ("guide:acoustics", "Sound basics for speaker builders",
     "Frequency, wavelength, decibels, phase and the log frequency axis: the five ideas you need to read every "
     "graph in SimCaste."),
    ("guide:drivers", "How a loudspeaker driver works",
     "A driver is a motor, a mass and a spring. The Thiele-Small parameters are simply numbers that describe those "
     "three parts, so a simulation can predict what the driver will do in a box."),
    ("guide:enclosures", "How enclosures shape the bass",
     "A box is not just a container: the air inside is a spring, ports and lines are masses and pipes, and together "
     "they decide how deep, how loud and how controlled the bass is."),
    ("guide:reading", "How to read the graphs",
     "Axes, log scales, decibels, curves and overlays: a step-by-step guide to reading any SimCaste graph, with the "
     "first five graphs every beginner should look at."),
    ("guide:accuracy", "How accurate is it? Limits and good practice",
     "What the simulation includes, what it leaves out, how it was validated, and the settings that matter for "
     "trustworthy results."),
    ("guide:devices", "How phase plugs, horns and compression drivers are simulated",
     "Real cone shapes, cone bending, losses in narrow gaps and the exact device shape in every solver, plus the "
     "exact solutions and measurements it was checked against."),
    ("guide:quickstart", "Quick start: your first simulation",
     "Five steps from nothing to results: create a box, set it up, run, analyze, and change things."),
    ("guide:glossary", "Glossary of terms",
     "Every acronym and technical word used in SimCaste, explained in one or two plain sentences, with links to the "
     "full explanation."),
):
    _t(key, title, plain, "", "")

# ------------------------------------------------------------------ welcome
add("guide:start", "Start here: how the Help Center is organized.", """
## How to get help in SimCaste
- **Hover** over anything for a short hint (a tooltip).
- **Click** something (a field, a graph, a button), then press **F1** or the **Explain** button. This window opens on that exact topic. ELI5 means "explain like I'm five": every page starts in plain words and then goes deeper.
- **Browse** the list on the left, or **search**: type any word (for example "port", "Qts" or "phase").
- Blue links inside a page jump to related topics. Use the **back** and **forward** arrows at the top like in a web browser.

## New to speaker design? Read these first, in order
- [[guide:acoustics]]: frequency, wavelength, decibels and phase.
- [[guide:drivers]]: what the Thiele-Small numbers mean.
- [[guide:enclosures]]: why boxes, ports and lines change the bass.
- [[guide:reading]]: how to read the graphs.
- [[guide:quickstart]]: your first simulation, step by step.

## Curious how it works inside?
- [[guide:theory]]: what happens when you press Run.
- [[guide:fem]]: the finite element method, explained without equations (and then with a few).
- [[guide:accuracy]]: how far you can trust the numbers.
- [[guide:devices]]: how phase plugs, horns, covers and compression drivers are simulated, and how that was checked.

## Looking for a word?
The [[guide:glossary]] explains every acronym (SPL, T/S, Qts, Vas, DI, CSD, FEM…) in a sentence or two.
""")

# ------------------------------------------------------------------ theory of operation
add("guide:theory", "The whole simulation pipeline, from geometry to graphs.", """
## The big idea
Most speaker calculators treat a box as a few ideal parts: a spring (the air), a mass (the port) and a piston (the cone). That works for simple boxes at low frequencies. It fails for folded lines, para-flex designs, big boxes at higher frequencies, and anything where the **shape** matters.

SimCaste instead simulates the **air itself**, in 3D, inside and around the enclosure. The box shape, the folds, the port flares, the baffle edges and the room boundaries all come out of the physics. No "correction factors" are needed.

@img concept_pipeline | The five stages of a simulation. Only the first three take time; everything after "Store" is instant.

## Step 1: geometry
SimCaste builds an exact 3D model of the enclosure: from the [[act:wizard|design wizard]], or from your imported STEP, IGES or STL file. The [[setup:drivers|drivers]] become circular pistons at their mounting positions, with their rear sides opening into the box. A large **sphere of air** is placed around everything, because the sound outside the box matters just as much as inside.

## Step 2: mesh
The air (inside the box, inside ports and lines, and around the box out to the sphere) is cut into thousands of small **tetrahedra** (4-cornered pyramids). This is the **mesh**. Small pieces are used where the shape is detailed or the frequency is high; bigger pieces where nothing much happens. See [[mesh:quality]] and [[mesh:f_max]].

@img concept_fem_mesh | Left: a 2D picture of a mesh around a box, colored by pressure. Right: inside each piece, pressure is a simple shape; added together they make the real curve.

## Step 3: solve the sound field at every frequency
For each frequency in the [[sweep:range|sweep]], SimCaste solves the **Helmholtz equation**, the law that tells how sound pressure waves move through air, on the whole mesh at once. The result is the pressure at every point of the mesh.
- Every driver is solved separately with a "unit" movement (1 m/s of cone velocity). Because sound in air adds up linearly, any mix of drivers, levels and delays can later be built from these separate solutions.
- At the sphere's surface the outgoing sound leaves without reflecting, so the air behaves as if it went on forever (an anechoic room). By default this uses an [[eng:exterior|exact boundary]], which lets the sphere hug the cabinet.
- Optional extras: [[sweep:losses|boundary-layer losses]] in narrow channels, and damping material (foam, fiber) as a lossy "equivalent air".

Above the [[sweep:fem_fmax|3D FEM limit]] the full 3D FEM solve would get very expensive, so the [[panel:solvers|Solver]] you chose takes over there: a piston on the baffle, a 1D network of the box, BEM radiation from the cabinet surface, or the [[eng:fdtd|transient solver]], which follows one short pulse through the whole cabinet on a grid of cubes and gets every frequency from one run.

@img concept_absorbing | The air domain ends in a sphere that swallows outgoing sound. The far-away sound (1 m, polars) is computed from what crosses that sphere.

## Step 4: couple the drivers (electrical + mechanical + acoustic)
A real driver is not a perfect piston: the air pushes back on it, and that changes how it moves. SimCaste couples each driver's **Thiele-Small model** (voice coil, magnet, moving mass, suspension) to the air forces from step 3. Out comes the actual cone motion, the impedance and the current, for any input voltage. See [[guide:drivers]].

## Step 5: store, then analyze instantly
The run stores compact "transfer" data: how each source makes pressure at every listening point, and how the air loads every cone. Then, when you change the [[drive:voltage|drive voltage]], [[drive:gain|gain]], [[drive:delay|delay]], [[drive:polarity|polarity]] or [[drive:hp|crossover filters]], every graph updates **instantly**, with no new simulation.

From the stored data SimCaste derives everything in Analysis: on-axis response, polars and spinorama, impedance, excursion, port air speed, max SPL, impulse and step responses, waterfalls and the 3D pressure field. See [[guide:reading]].

## What the sound outside looks like
Pressure at 1 m, 2 m or on a polar arc is computed from the sphere's surface with the **Kirchhoff-Helmholtz integral**: if you know the pressure and air movement on a closed surface, you can calculate the sound anywhere outside it. Room boundaries (floor, wall, corner) are added with **mirror images**: each hard surface acts like a mirror, so a second, mirrored speaker is added behind it. See [[setup:placement]].

@img concept_boundaries | Hard surfaces act as mirrors. Each mirror image adds bass: up to +6 dB per surface at low frequencies.

> **In one sentence:** SimCaste turns your box into a 3D cloud of tiny air pieces, solves the physics of sound on all of them at every frequency, couples the drivers' electrical and mechanical behavior, and stores the result so every graph and crossover change is instant.
""")
img("guide:theory")
related("guide:theory", "guide:fem", "guide:drivers", "guide:accuracy", "setup:simulation", "mesh:quality")

# ------------------------------------------------------------------ FEM
add("guide:fem", "The finite element method in plain words, then with a bit of maths.", """
## The problem
Sound is a pressure wave. Inside a box with folds, slots and ports, the wave bounces, bends, resonates and leaks out in ways no simple formula can predict. We need the pressure **everywhere**, but "everywhere" has infinitely many points.

## The trick: cut it into small pieces
The finite element method (FEM) replaces "everywhere" with a **finite** number of points. The air is cut into small **elements** (SimCaste uses tetrahedra: little 4-cornered pyramids). Inside each element, pressure is assumed to follow a very simple shape, a gentle curve set by the values at the element's corners and edge midpoints (SimCaste uses quadratic, "second-order" elements, which follow curved waves much better than flat ones).

@img concept_fem_mesh | Left: the air cut into pieces. Right: the pressure along a line is built from simple "tent" shapes, one per point; their sum follows the real wave.

## Like a big group of springs
Picture every mesh point as a small ball connected to its neighbors by springs. Push one ball and the push spreads to its neighbors, then theirs, and so on. That is how a pressure wave travels. The FEM writes down, for every ball, "the forces from my neighbors must balance": one simple equation per point.

A typical SimCaste mesh has 20,000 to 300,000 points, so that makes 20,000 to 300,000 equations, all linked. A computer solves them together in a fraction of a second to a few seconds per frequency.

## What equation is being solved?
The **Helmholtz equation**, the wave equation for one frequency at a time:
- In words: "how much the pressure curves in space" balances "how fast it oscillates in time".
- In symbols: ∇²p + k²p = 0, where p is the complex pressure (size and timing) and k = 2πf/c is the wavenumber (c = 343 m/s, the speed of sound).
- At the cone: the air must move with the cone (the cone's velocity is the source).
- At the box walls: the air cannot go through, so the walls are rigid. Optionally they take a little energy (boundary-layer losses).
- At the outer sphere: the sound must leave without reflecting. By default SimCaste uses the exact outgoing-wave solution there ([[eng:exterior|exact boundary]]); an absorbing condition and a PML layer are the alternatives.

## From equations to a matrix
Each element contributes a small block of numbers ("stiffness" from how pressure bends, "mass" from how it compresses). These blocks are assembled into one giant but mostly empty (**sparse**) matrix A. The drivers go on the right-hand side b. Solving **A·p = b** gives the pressure p at every point. SimCaste uses a sparse direct solver (LU factorisation) and, for nearby frequencies, re-uses that factorisation to speed things up (GMRES iterations).

## Why the mesh size matters
A wave must be drawn by enough points to look like a wave. The rule is a minimum number of **elements per wavelength**. With quadratic elements SimCaste aims for about 5 per wavelength (the Standard [[mesh:quality|3D FEM mesh]]) at the [[mesh:f_max|highest 3D frequency]]. Higher frequencies mean shorter waves, so smaller elements and many more equations. That is why the solve time grows quickly with f max.

@img concept_wavelength | Short waves (high frequency) need small elements; long bass waves are easy.

> **Try this:** press **Preview mesh** in the Setup tab. You will see the tetrahedra, their count and an estimate of the solve time. Choose a finer 3D FEM mesh on the Simulation page and watch both grow.

## What the FEM gives you
- The full 3D pressure inside and outside the box (see [[graph:field]]).
- The force of the air on every cone (the "acoustic load"), which changes how the cone moves.
- Pressure and air speed at any probe, port mouth or line position.
- With the Kirchhoff-Helmholtz integral, the sound at any distance or angle.

## Why not just use a simple calculator?
Lumped (Thiele-Small box) calculators are perfect for a sealed or ported box well below the first internal resonance. SimCaste's [[act:wizard|wizard]] uses one for its instant previews. The FEM is needed for everything else: line and chamber resonances, port and slot shapes, baffle diffraction, directivity, multiple drivers interacting, and placement in a room. And SimCaste's FEM agrees with the analytic formulas where they are valid (see [[guide:accuracy]]).
""")
related("guide:fem", "guide:theory", "mesh:quality", "mesh:f_max", "sweep:density", "act:preview_mesh", "guide:accuracy")

# ------------------------------------------------------------------ acoustics basics
add("guide:acoustics", "Frequency, wavelength, decibels, phase and log axes.", """
## 1. Frequency: how fast the air wiggles
Sound is the air pushing and pulling back and forth. **Frequency** is how many times per second that happens, in hertz (Hz). Low frequencies are bass (a kick drum is about 50-80 Hz); high frequencies are treble (cymbals are around 5,000-15,000 Hz). People hear roughly 20 Hz to 20,000 Hz.

@img concept_log_axis | The audio range, split into the bands people usually talk about.

## 2. The log frequency axis
Almost every graph in SimCaste has frequency on a **logarithmic** axis: each doubling of frequency (an **octave**) gets the same width. 20→40 Hz looks as wide as 1,000→2,000 Hz. This matches how we hear: every octave sounds like the same "step" in pitch.

## 3. Wavelength: how big the wave is
The wavelength λ is the distance between two pressure peaks: **λ = 343 / f** meters. At 34 Hz a wave is 10 meters long; at 3,430 Hz it is 10 cm. When something is small compared with the wavelength, sound flows around it as if it were not there. When it is big, it blocks, reflects and beams the sound. This one idea explains why:
- bass spreads in all directions while treble beams forward ([[graph:polar_h|polar plots]]);
- a quarter-wave line must be about a quarter of a wavelength long ([[type:tl]]);
- boxes have internal resonances once their size reaches half a wavelength.

@img concept_wavelength | A 343 Hz wave is 1 m long; an 86 Hz wave is 4 m long.

## 4. Decibels: how loud
Loudness is measured in **decibels (dB)**, a logarithmic scale. Useful facts:
- **+6 dB** = twice the sound pressure, which is what doubling the cone movement or the voltage does.
- **+3 dB** = twice the acoustic power, which is what doubling the amplifier power does.
- **+10 dB** sounds roughly twice as loud.
- **1 dB** is about the smallest change most people notice in music.
- **dB SPL** means "relative to the quietest sound we can hear" (20 micropascals).

@img concept_decibels | The decibel scale with everyday sounds.

## 5. Phase: when the wave arrives
Two waves can be the same size but arrive at different times. **Phase** measures the delay as a fraction of one cycle, in degrees: 360° is one whole cycle late, 180° is half a cycle (the two waves exactly cancel), and 0° means perfectly in step. Phase decides whether two sources (two drivers, or a driver and its port) **add up or cancel**. See [[graph:phase]].

@img concept_phase | The pink wave is a quarter cycle (90°) late. The dashed one is half a cycle (180°) late: added to the input, it would cancel it.

## 6. Resonance and Q
A **resonance** is a frequency where something "wants" to move: a cone on its suspension, the air in a port, the air in a pipe. At resonance a small push gives a big movement. **Q** describes how sharp the resonance is: high Q is a tall, narrow peak that rings on; low Q is a gentle, well-damped bump. Every box design is really a way of arranging resonances. See [[param:Qts]] and [[guide:enclosures]].

> **Remember these three:** λ = 343/f · +6 dB is double the pressure · 180° is cancellation.
""")
related("guide:acoustics", "guide:reading", "guide:drivers", "graph:spl", "graph:phase", "guide:glossary")

# ------------------------------------------------------------------ drivers
add("guide:drivers", "The driver as motor + mass + spring, and what each T/S number means.", """
## What's inside a driver
- A **voice coil** (a coil of wire) sits in the gap of a strong **magnet**. Current through the coil pushes it forward or back. The push per amp is [[param:Bl_Tm|Bl]].
- The coil is glued to the **cone**, the paddle that pushes the air. Its moving mass (cone, coil and the air that moves with it) is [[param:Mms_g|Mms]]; its area is [[param:Sd_cm2|Sd]].
- The **suspension** (spider and surround) centers the cone and pulls it back like a spring. Its softness is [[param:Cms_mm_per_N|Cms]], also expressed as the equivalent air volume [[param:Vas_L|Vas]].
- Friction and losses in the suspension are [[param:Rms_kg_s|Rms]], which sets [[param:Qms|Qms]].

@img concept_mass_spring | A driver is a mass on a spring with a damper, pushed by a motor. It moves most easily at its resonance Fs; Q decides how sharp that peak is.

## The Thiele-Small (T/S) parameters
In the 1970s Neville Thiele and Richard Small showed that a handful of numbers predict a driver's bass behavior in any box. SimCaste uses them to couple each driver to its 3D sound field:
- [[param:Fs_Hz|Fs]]: the resonance, where the mass and spring bounce on their own.
- [[param:Qts|Qts]], [[param:Qes|Qes]], [[param:Qms|Qms]]: how damped that bounce is. Electrical damping (Qes) comes from the magnet and amplifier; mechanical damping (Qms) from the suspension.
- [[param:Vas_L|Vas]]: how springy the suspension is, given as a volume of air. It is the key to box size.
- [[param:Re_ohm|Re]] and [[param:Le_mH|Le]]: the coil's resistance and inductance (the electrical side).
- [[param:Xmax_mm|Xmax]]: how far the cone can move cleanly. That sets the bass loudness limit.
- [[param:sensitivity_dB|Sensitivity]]: how loud it plays per watt or per 2.83 V.

## How a driver "talks" to the box
The air in the box is another spring, added to the suspension. A small box is a stiff spring: it raises the resonance and the Q. A port or line adds a second resonance that takes over in the deep bass. SimCaste does not use formulas for this: the 3D air field pushes back on the cone, and the driver model responds. That is why folded lines and multi-chamber designs come out right.

@img concept_q_shapes | The same driver in boxes of different size: a smaller box gives a higher Q (more hump), a bigger box a lower Q (a gentler, earlier roll-off).

## Which box suits which driver?
A quick guide from Qts and [[param:EBP|EBP]] (= Fs/Qes):
- Qts below about 0.35, EBP above 100: ported, line, horn or para-flex.
- Qts 0.35-0.55: either. A ported box gives deeper bass; a sealed box is tighter and smaller.
- Qts above 0.55, EBP below 50: sealed or open baffle.
The [[act:wizard|design wizard]] checks this for you.

> **Never trust made-up numbers.** SimCaste's library marks placeholder drivers as "generic". Real drivers cite their datasheet. If you type in your own driver, use the manufacturer's data or your own measurements.
""")
related("guide:drivers", "param:Fs_Hz", "param:Qts", "param:Vas_L", "param:Bl_Tm", "param:Xmax_mm", "panel:driver_table")

# ------------------------------------------------------------------ enclosures
add("guide:enclosures", "Sealed, ported, transmission line, bandpass and para-flex: how each one works.", """
## Why a box at all?
A bare cone makes sound from its front **and** its back, in opposite phase. In the bass, where the waves are long, the back wave sneaks around and cancels the front wave, so there is almost no bass. A box stops the back wave. What the box then does with that back wave is what makes the five families different.

@img concept_enclosures | Side cuts through the five box families. Pink: where the cone's sound comes out. Blue: sound from a port or line mouth.

## Sealed ([[type:sealed]])
The back wave is trapped. The air inside is a **spring** that stiffens the suspension. Result: a gentle 12 dB/octave roll-off, tight transient behavior and forgiving tuning. It needs more cone movement for deep bass. The box size sets the system Q (see the picture below).

@img concept_q_shapes | Sealed boxes: Qtc 0.707 is the classic "flattest" alignment; higher Qtc adds a hump; lower Qtc is tighter but rolls off earlier.

## Ported, or bass reflex ([[type:ported]])
A tube or slot lets the back wave out, but the **air in the port** is a mass that bounces on the **springy air in the box**: a Helmholtz resonator, like blowing over a bottle. At the tuning frequency [[wiz:fb|Fb]] the port does most of the work and the cone barely moves. Result: deeper bass from the same driver, a steeper 24 dB/octave roll-off, and more ringing. Below Fb the cone unloads, so use a high-pass filter.

@img concept_helmholtz | The air in the port bounces on the box air. Ported boxes go deeper, then fall off faster.

## Passive radiator ([[type:passive]])
A sealed box with a second cone that has no motor. The box air pushes it, and its **mass** bounces on the box's air spring, just like the air in a port, so it tunes the box to [[wiz:fb|Fb]]. You tune it by adding mass to the cone instead of lengthening a tube. There is no port noise, but the radiator must move a lot of air, and its own suspension adds a deep notch just below the tuning, so the roll-off is even steeper than a port's.

## Transmission line and quarter-wave ([[type:tl]])
The back wave travels down a long folded pipe. At the frequency where the pipe is a **quarter of a wavelength** long, the wave leaves the mouth in step with the front and reinforces the bass. A tapered line and damping material shape the response. Lines give deep, well-controlled bass, but they are big. Their higher pipe resonances (3/4, 5/4 wavelength…) make ripples that SimCaste shows clearly.

@img concept_standing_wave | In a quarter-wave line the pressure is largest at the closed end and the air speed is largest at the mouth.

## Bandpass ([[type:bandpass4]])
The driver sits inside, between a sealed chamber and a ported chamber. Only the port speaks. The output is a band of bass with filtering built in (it rolls off above and below). It can be very loud in a narrow band, and it is sensitive to tuning.

## Para-flex ([[type:paraflex]])
Two quarter-wave lines sharing one mouth, after the TU Graz bachelor thesis by Hovorka (2023). The driver is completely enclosed: it lies on an internal panel in a front column and fires **down**.
- The **front** of the cone drives the short **High Tuned Resonator (HTR)**: the column below the driver, straight down to the mouth.
- The **rear** of the cone drives the long **Low Tuned Resonator (LTR)**: up from the panel, over the top of an internal partition, folded back and forth down through the rear of the box, then forward along the bottom to join the HTR just above the mouth.
- The two line resonances (for example about 30 Hz and 95 Hz) combine into one broad, very efficient band. The rule is L(LTR) > L(HTR) > L(shared).

@img concept_paraflex | The two paths: pink, the cone's front into the short HTR; blue, the cone's rear through the long folded LTR. Both leave through one mouth.

SimCaste's wizard can fold the long line as horizontal shelves or as a vertical serpentine, and flip the design so the driver fires up with the mouth at the top. Because of the folds and the two interacting resonances, these designs really need a 3D simulation.

## Where SimCaste helps most
Sealed and ported boxes are well described by simple formulas, and the FEM agrees with them. Lines, bandpass and para-flex designs have internal resonances, folds and interactions that formulas miss. Those are where the 3D simulation pays off.
""")
related("guide:enclosures", "type:sealed", "type:ported", "type:passive", "type:tl", "type:bandpass4", "type:paraflex", "act:wizard")

# ------------------------------------------------------------------ reading graphs
add("guide:reading", "Axes, scales, overlays: how to read any graph, and the five to start with.", """
## Step 1: read the axes
- The **x-axis** is almost always frequency, on a log scale (bass left, treble right). See [[guide:acoustics]].
- The **y-axis** says what is measured: dB SPL (loudness), Ω (impedance), mm (cone travel), m/s (air speed), degrees (phase), ms (time).
- Some graphs have a second y-axis on the right (impedance phase, for example). Its curve is drawn dashed.

## Step 2: read the curves
- The thick pink line is your main result.
- Thin lines are **contributions**: the cone, each port, each line mouth. Switch them with [[view:contrib]].
- Other colors are **other runs** you ticked under "Compare with". Use [[view:diff]] to see differences directly.
- Dashed vertical lines and labels mark key frequencies (F3, Fb, peaks).

@img concept_spl_reading | A frequency response with the main features labeled.

## Step 3: use the tools
Every graph has the same tools: hover (the cursor is linked across all graphs), [[tool:ab|A|B]] cursors, [[tool:peaks|Peaks]], [[tool:band|Band]] statistics, a [[tool:ref|Ref]] line and [[tool:mark|markers]]. Drag a box to zoom; double-click to reset.

## The first five graphs to look at
- [[graph:dashboard|Key metrics]]: the headline numbers.
- [[graph:spl|SPL]]: how deep, how flat, how loud.
- [[graph:z|Impedance]]: is it safe for your amplifier, and where are the resonances?
- [[graph:x|Cone excursion]]: will the cone hit its limits?
- [[graph:port_v|Port air velocity]] (ported designs): will the port chuff and whistle?
Then [[graph:maxspl|Maximum SPL]] combines the limits into "how loud can it play at each frequency".

## Then explore by category
- Frequency response: [[graph:spl]], [[graph:phase]], [[graph:gd]]
- Directivity: [[graph:spin]], [[graph:hmap]], [[graph:polar_h]], [[graph:di]], [[graph:beam]]
- Electrical: [[graph:z]], [[graph:nyquist]], [[graph:current]], [[graph:epower]], [[graph:eff]]
- Mechanical: [[graph:x]], [[graph:v]], [[graph:acc]]
- Ports and lines: [[graph:port_v]], [[graph:port_mach]], [[graph:port_cone]], [[graph:line_p]], [[graph:line_u]], [[graph:interior]]
- Limits: [[graph:maxspl]], [[graph:vmax]]
- Time domain: [[graph:impulse]], [[graph:step]], [[graph:etc]], [[graph:csd]], [[graph:csd_map]]
- 3D: [[graph:field]], [[graph:balloon]]

> **Tip:** use the **Preset** menu above the graphs. It fills the tiles with a ready-made set (Overview, Ports, Directivity…) so you don't have to choose graphs one by one.
""")
related("guide:reading", "guide:acoustics", "view:layout", "view:preset", "view:smoothing", "graph:dashboard")

# ------------------------------------------------------------------ accuracy
add("guide:accuracy", "What's modeled, what isn't, validation, and settings that matter.", """
## What the simulation includes
- The exact 3D shape of the air inside and outside the box, including folds, slots, port flares and baffle edges.
- Every driver coupled electrically and mechanically to the air (T/S model with voice-coil inductance).
- Multiple drivers interacting through the shared air.
- Radiation into free space, plus floor, wall and corner boundaries ([[setup:placement]]).
- Optional viscous and thermal losses in narrow channels ([[sweep:losses]]) and damping materials as lossy air.
- Phase plugs, horns, slotted covers and compression drivers, in every solver that can see them ([[guide:devices]]).
- Above the [[sweep:fem_fmax|3D FEM limit]], whatever the chosen [[panel:solvers|Solver]] includes: from cone radiation only (Fast) to the whole cabinet with ports, slots, diffraction and damping (Transient).

## What it leaves out
- **The cone is simplified.** It is a flat rigid piston unless the real cone shape is in use ([[mesh:real_cones]]); then its bending is modeled as rings letting go one by one ([[mesh:cone_flex]]), which is approximate until it is calibrated to a measurement ([[param:cone_breakup]]). Leaks through the voice-coil gap and pole vent are not modeled.
- **The box walls are rigid.** Panel vibration is not modeled. Brace your real box.
- **It is linear (small signal).** Port compression, port noise, suspension non-linearity and Bl drop at high excursion are not simulated. SimCaste warns using limits instead: [[param:Xmax_mm|Xmax]], port air speed and thermal power ([[graph:maxspl]]).
- **The room is idealised.** Boundaries are perfect, infinite mirrors. Real rooms add their own modes below about 200 Hz.
- **The driver data must be right.** Results are only as good as the T/S parameters. Datasheets vary by ±10-20% between samples.

## How it was validated
SimCaste's test suite compares the FEM with the classic analytic models where those are exact:
- **Sealed box:** the system resonance fc and Q match the textbook formulas within about 2%.
- **Ported box:** the tuning Fb and the impedance peaks match within about 2%.
- **Passive radiator box:** the impedance minimum matches Small's passive-radiator model within 2 %, the level within 0.5 dB and the radiator's travel within 3 %, with woofer and radiator on one baffle ([[type:passive]]). With the radiator on the back panel the 3D result is up to about 2 dB lower near the tuning at the front, because the two sources sit on opposite sides of the box; Small's model treats them as one point.
- **Boundary-layer losses** match Kirchhoff's analytic tube solution.
- **Against Hornresp**, the long-standing free horn and line simulator: the same sealed box, ported box, straight transmission line and para-flex were run in both programs. Every impedance peak agrees within 1.5 %, the level within 1 dB and the cone travel within 5 %. SimCaste's resonances sit about 1.4 % lower because it includes the air the cone carries inside the box, which Hornresp leaves out ([[eng:instant|the 1D network]] is what was compared).
- **The 2D solver for round parts** matches a piston in a baffle within 0.2 % and a pulsating sphere within 0.3 %; devices agree between the 3D FEM and the transient solver within about 0.5 dB ([[guide:devices]]).
- **The transient solver** agrees with the full 3D FEM solver on a two-way bookshelf speaker: on-axis level within about 0.3 dB (median) and cone loading within about 5 %; where the two are joined they agree to about 0.3 dB.
These checks are re-run after every change to the engine.

## Settings that matter for trustworthy results
- **Mesh quality and f max:** if a sharp feature appears near the top of the range, re-run with a finer mesh ([[mesh:quality]]). If it moves or disappears, it was a mesh effect.
- **Sweep density:** narrow resonances need enough frequency points ([[sweep:density]]).
- **Losses:** turn on boundary-layer losses for long lines and narrow slots, or the peaks come out too sharp.
- **Solver:** above the 3D FEM limit, Fast shows only the cones' radiation. If the inside of the box matters up there (ports, lines, box resonances), use Ports & lines or Transient.
- **Placement:** compare like with like. Free space shows less bass than a floor or corner.

> **Good practice:** look at trends and differences between designs. A 1 dB difference at one frequency is within the uncertainty of real driver data; a 5 dB dip that moves with the line length is real physics.
""")
related("guide:accuracy", "guide:fem", "mesh:quality", "sweep:density", "sweep:losses", "setup:placement", "guide:devices")


add("guide:devices", "How SimCaste simulates phase plugs, horns, slotted covers and compression drivers.", """
## In plain words
Most box simulators treat a driver's cone as a flat, stiff disc. That is fine for bass, but it falls apart as soon
as something sits right in front of the cone: a phase plug, a horn, a slotted cover, or the thin chamber of a
compression driver. Those parts work at high frequencies, in gaps a millimeter wide, on a cone that is no longer
stiff. So SimCaste models the real thing: the real cone shape, the cone bending, the friction in narrow gaps, and
the exact shape of every device, and then checks the result against exact solutions and real measurements.

## 1. The real cone, not a flat disc
- **The real shape.** The cone, dust cap and surround are drawn as a revolved profile ([[param:cone_shape]]). Each
  shape is marked *measured*, *datasheet* or *estimated*, so you know how much to trust it.
- **Curved elements.** The mesh follows the curved surfaces instead of cutting corners. A ball's volume error drops
  from 9 % to 0.1 %, and a piston's air mass matches the textbook to 0.03 %.
- **Chosen automatically.** The real shape is used when it matters ([[mesh:real_cones]]):
  - when the 3D FEM range reaches the frequency where real and flat cones start to differ (k a about 0.6);
  - when the driver takes up 2 % or more of the box's air;
  - always when a device is fitted.
- **Fs stays right.** The real cone carries a little more air than a flat one. That extra mass is taken off the
  moving mass, so the driver's resonance stays at the datasheet value.

## 2. Cones bend: break-up, surround, voice coil
- **Break-up.** Above a certain frequency the outer part of the cone stops following the voice coil. SimCaste
  splits the cone into rings, each one letting go at its own ring frequency, set by the cone's material
  ([[mesh:cone_flex]]). The same ring motion drives the air and feels the air pushing back, so the energy always
  balances.
- **The surround** can have its own resonance (the rubber rim rocking), fitted only when the measurement asks for it.
- **The voice coil** can be fitted to the driver's measured impedance curve, a ZMA file ([[param:vc_fit]]). A
  datasheet's single Le makes the top end droop several dB too early.
- **Calibrated to your measurements.** The break-up numbers can be fitted to measured curves at several angles at
  once ([[param:cone_breakup]]). Fitting on-axis only gets the on-axis curve right but bends the off-axis curves
  wrong. Every value says whether it is *physics only*, *calibrated to the datasheet* or *calibrated to your
  measurement*.

## 3. A fast, exact 2D solver for round parts
Plugs, round horns, covers and compression chambers are round, so they can be solved on a half cross-section
(an "axisymmetric" solver) in seconds instead of minutes. That is what the device dialogs' previews use.
- **Exact outside air.** The sound leaving the model is handled with an exact boundary (spherical harmonics), so
  the model doesn't need a big air ball and has no reflections from its edge.
- **Losses in narrow gaps.** Slots and chambers under about a millimeter wide lose energy to air friction and heat.
  They are modeled with the exact narrow-slit equations, and the walls of wider passages get boundary-layer losses.
- **Checked against exact answers:**
  - a piston in a baffle: load and level within 0.2 % up to k a = 7;
  - a pulsating sphere within 0.3 %;
  - a closed slit matches the lossy-tube formula within 1 %;
  - the air on a real 6.5" or 10" cone matches the full 3D FEM solver within 0.33 %.

## 4. Every engine sees the device
A device is part of the geometry in every solver, not a correction added afterwards.
- **3D FEM.** The device is cut out of the air exactly, from STEP and STL enclosures alike.
- **Transient solver.** The device is built from cubes, and the cube size is picked from the narrowest gap.
- **Engines that can't see devices are kept away.** Above the 3D FEM range a device forces the transient solver
  (the faster solvers would not see it), and the Simulation page and the pre-run check say so.
- **Cross-checked in 3D.** The 3D FEM and the transient solver, two completely different methods, agree on what
  each device does:
  - a waveguide within 0.5 dB on axis;
  - a rectangular one within 0.55 dB on axis and 0.4 dB at 60°;
  - a slotted cover within 0.25 dB, its resonance within 2.6 %.

## 5. Phase plugs
- **Templates and mounts:** bullet, cap dome, conformal (a plug following the cone at a set gap) and ring slots,
  in front of the dust cap or through the pole ([[device:phase_plug]]).
- **Fit checks.** The plug is checked against the cone at full excursion (Xmax plus a margin), so it can't hit it.
- **Path lengths.** The read-outs measure the spread of the shortest air paths from the cone to the mouth, and the
  frequency where that spread starts to cancel sound.
- **Equalize the paths.** The optimiser reshapes the plug to shrink the spread. It refuses results that would just
  make the plug vanish.
- **Chamber read-outs.** A conformal plug also shows its chamber: volume, compression, low-pass and first mode.

## 6. Horns and waveguides
- **Profiles:** oblate-spheroidal (OS) waveguides, exponential, tractrix and conical horns, round or rectangular
  (with their own horizontal and vertical angles), even multi-cell horns with vanes ([[device:horn]]).
- **Checked against the classics.** Flanged tube resonances match the exact formula within 2 Hz. An exponential
  horn shows no loading below cut-off and matches Webster's horn equation above it.
- **Templates for mid horns** follow Keele's pattern rule for constant-coverage horns, and put the cut-off below
  the band for loading horns.
- **In the wizard,** a tweeter waveguide's on-axis gain comes from the 2D solver and goes into the crossover
  design. A crossover set too low for the waveguide is flagged.
- **Build plans:** a disc-stack cut list, 1:1 templates and an STL of every horn ([[act:plans]]).

## 7. Slotted covers
- **What they are:** a plate a few millimeters in front of the cone, with parallel, ring or radial slots or one
  central hole ([[device:cover]]).
- **One shape for every solver.** The 3D FEM, the transient solver and the STL route all use the same 2D outline,
  so their volumes agree within 1 %.
- **Read-outs:** compression ratio, chamber resonance and the first chamber mode. The previews' resonance peaks land
  within 5 % of the estimate.

## 8. Compression drivers
- **Two ways to describe a real driver.** A compression driver acts on its horn as a source with its own
  impedance. SimCaste builds that source from the motor's T/S data plus the chamber sizes, or from the datasheet's
  plane-wave-tube curve. The horn's load is applied after the solve, so trying another driver needs no re-run.
- **Design your own** ([[device:compression_driver]]): flat or dome diaphragm, chamber, phase plug slots and exit
  bore, solved in 2D with the gap losses.
  - **Smith's slot positions:** each slot sits where it cancels a chamber resonance. For domes this uses the dome's
    own modes; we found that on a dome no slot layout cancels them completely, and say so.
  - **Exact checks:** the solved driver matches the ideal chamber model at low frequency within 0.1 dB, and a third
    load is predicted within 1 %.
  - **Labeled:** saved designs are marked *simulated design, not a product*.

## 9. Compared like for like with measurements
A datasheet curve is not measured on an endless baffle. The measurement setup ([[param:measurement_setup]])
recreates the conditions:
- **Baffle:** the test box or baffle, solved with BEM and edge diffraction;
- **Distance, gate and smoothing:** the microphone distance, the time gate and the smoothing;
- **Near-field splice:** a close-mic measurement spliced in below a set frequency.

Measured FRD and ZMA files, or curves traced off a datasheet picture, are drawn over the results ([[graph:spl]]).

## 10. How far to trust it
- **The exact checks above** hold to fractions of a percent.
- **Against a real driver,** the Dayton RS180P-8 with its published curves, an automatic test guards the honest
  result:
  - impedance peak within 0.4 %;
  - 600 Hz-2 kHz level 1.2 dB RMS from Dayton's curve;
  - off-axis falloff at 1-3 kHz within 1 dB;
  - the break-up region 3.4 dB RMS over four angles, without the cone's measured depth and plug size.
- **Not modeled yet:**
  - leaks through the voice-coil gap and pole vent;
  - plugs that aren't round (sector or Centauri types);
  - ring (annular) diaphragms; rear-chamber fill is an estimate ([[device:cd_rear_fill]]).

See also [[guide:accuracy]].
""")
related("guide:devices", "device:phase_plug", "device:horn", "device:cover", "device:compression_driver",
        "mesh:real_cones", "mesh:cone_flex", "param:cone_breakup", "param:measurement_setup", "param:vc_fit",
        "guide:accuracy")

# ------------------------------------------------------------------ quick start (page body comes from help.GUIDE)
add("guide:quickstart", "Five steps from nothing to results.", "")

# ------------------------------------------------------------------ glossary
# term -> (definition, topic key or "")
GLOSSARY: dict[str, tuple[str, str]] = {
    "Absorbing boundary": ("An outer surface of the simulated air that swallows outgoing sound so the air behaves as if it went on forever (see also Exact boundary, PML).", "eng:exterior"),
    "Acoustic impedance": ("How hard the air pushes back on a moving surface. It changes how a cone moves in a box.", "guide:theory"),
    "Alignment": ("A named recipe for box size and tuning that gives a particular response shape (for example Butterworth, QB3 or Bessel).", "guide:enclosures"),
    "Anechoic": ("Without echoes, like a perfect outdoor space. SimCaste's default 'free space' is anechoic.", "place:free"),
    "Back EMF": ("The voltage a moving voice coil generates. It opposes the amplifier and is why impedance peaks at resonance.", "param:Bl_Tm"),
    "Baffle": ("The front panel of the box that the drivers are mounted in.", ""),
    "Baffle step": ("The rise of about 6 dB from bass to treble when a baffle starts to block sound from going backwards (when it is large compared with the wavelength).", "graph:spl"),
    "Bandpass": ("A box where the driver is hidden inside and only a port radiates, so the output is a band of frequencies.", "type:bandpass4"),
    "Beamwidth": ("The angle within which the sound stays within 6 dB of on-axis. It narrows as frequency rises.", "graph:beam"),
    "Bl": ("Force factor: the magnet's push per amp of coil current, in tesla-meters.", "param:Bl_Tm"),
    "Boundary-layer losses": ("Energy lost to friction and heat exchange in the thin layer of air next to walls. Important in long narrow lines.", "sweep:losses"),
    "Butterworth": ("A filter or alignment with the flattest possible passband. For a sealed box it means Qtc = 0.707.", "drive:hp"),
    "Cms": ("Compliance of the suspension: how many millimeters the cone moves per newton of force.", "param:Cms_mm_per_N"),
    "Compression": ("Air squeezed to higher pressure. In the 3D field it is shown pink (blue is rarefaction, or suction).", "graph:field"),
    "Contribution": ("The share of the total sound coming from one source (a cone, a port or a line mouth).", "view:contrib"),
    "Crossover": ("Filters that split the signal so each driver plays only its own frequency range.", "drive:hp"),
    "CSD": ("Cumulative spectral decay, or waterfall: how the response dies away over time after the signal stops.", "graph:csd"),
    "CTA-2034": ("A standard (also called the spinorama) that summarizes a speaker's directivity in a few curves that predict in-room sound.", "graph:spin"),
    "dB": ("Decibel: a logarithmic ratio. +6 dB doubles the pressure, +3 dB doubles the power.", "guide:acoustics"),
    "dB SPL": ("Sound pressure level relative to 20 µPa, the threshold of hearing.", "graph:spl"),
    "DI": ("Directivity index: how much more sound goes forward than on average in all directions, in dB.", "graph:di"),
    "Diffraction": ("Sound bending around edges. Box edges cause small ripples in the response.", "graph:spl"),
    "Driver": ("A single loudspeaker unit (woofer, midrange, tweeter): motor, cone and suspension.", "guide:drivers"),
    "EBP": ("Efficiency bandwidth product, Fs/Qes. A quick hint: high means ported, low means sealed.", "param:EBP"),
    "Efficiency": ("The fraction of electrical power that becomes sound. It is usually below 2%.", "graph:eff"),
    "Element": ("One small piece of the mesh (a tetrahedron in SimCaste).", "guide:fem"),
    "ER": ("Early reflections: the sound that bounces once off the floor, ceiling and walls before reaching you.", "graph:er"),
    "ETC": ("Energy-time curve: the envelope of the impulse response in dB, which shows when energy arrives.", "graph:etc"),
    "Excursion": ("How far the cone moves from rest, in millimeters (peak).", "graph:x"),
    "F3, F6, F10": ("The frequencies where the bass is 3, 6 or 10 dB below the passband level.", "metric:f3"),
    "Far field": ("Far enough from the speaker that the sound falls by 6 dB per doubling of distance and the pattern no longer changes with distance.", "guide:theory"),
    "Fb": ("Box tuning frequency: the resonance of the port or vent air mass with the box air.", "wiz:fb"),
    "FEM": ("Finite element method: solving physics by cutting space into small elements.", "guide:fem"),
    "Free field": ("Sound radiating into open space with no reflections (4π).", "place:free"),
    "Frequency": ("How many times per second the air vibrates, in hertz (Hz).", "guide:acoustics"),
    "Frequency response": ("Loudness as a function of frequency, usually on-axis at 1 m.", "graph:spl"),
    "Fs": ("Free-air resonance of a driver.", "param:Fs_Hz"),
    "Group delay": ("How long each frequency is delayed, in milliseconds. It comes from the slope of the phase.", "graph:gd"),
    "Helmholtz equation": ("The wave equation for one frequency; SimCaste solves it on the mesh.", "guide:fem"),
    "Helmholtz resonator": ("A volume of air with a neck (a port): the air in the neck bounces on the springy air in the volume.", "type:ported"),
    "Impedance": ("The total opposition to current (resistance plus reactance) the amplifier sees, in ohms.", "graph:z"),
    "Impulse response": ("The output for an infinitely short click. It contains all the information of the frequency response.", "graph:impulse"),
    "Kirchhoff-Helmholtz integral": ("The formula that calculates sound anywhere outside a closed surface from the pressure and air speed on it.", "guide:theory"),
    "Le": ("Voice-coil inductance. It makes impedance rise at high frequencies.", "param:Le_mH"),
    "Linkwitz-Riley": ("A crossover filter type whose low-pass and high-pass outputs add up flat.", "drive:hp"),
    "Listening axis": ("The direction (pink arrow) all on-axis, polar and spinorama results refer to.", "setup:axis"),
    "Listening window": ("The average of the on-axis and nearby angles (±10° vertical, ±30° horizontal).", "graph:spin"),
    "Lumped model": ("A simplified model that treats the box as a few ideal parts (spring, mass). It is fast but ignores shape.", "guide:fem"),
    "Mach number": ("Air speed divided by the speed of sound. Port air above about Mach 0.05 starts to be audible.", "graph:port_mach"),
    "Max SPL": ("The loudest the system can play at each frequency before a limit (excursion, heat, port speed) is reached.", "graph:maxspl"),
    "Mesh": ("The set of small elements the air is cut into for the simulation.", "mesh:quality"),
    "Minimum phase": ("A system whose phase follows from its magnitude response alone. Excess phase is the remainder (delay, cancellations).", "graph:phase"),
    "Mms": ("Moving mass of the driver, including the air that moves with the cone.", "param:Mms_g"),
    "Monopole": ("A small source that radiates equally in all directions, like a port mouth at low frequency.", "graph:port_cone"),
    "Nyquist plot": ("Impedance drawn as resistance versus reactance, a loop with one turn per resonance.", "graph:nyquist"),
    "Octave": ("A doubling of frequency (for example 50 to 100 Hz).", "guide:acoustics"),
    "On-axis": ("Straight in front of the speaker along the listening axis.", "setup:axis"),
    "Para-flex": ("An enclosed, down-firing driver feeding a short line (HTR) from its front and a long folded line (LTR) from its rear, sharing one mouth; after Hovorka (TU Graz, 2023).", "type:paraflex"),
    "Passband": ("The frequency range where the speaker plays at full level.", "metric:ripple"),
    "Phase": ("Timing of a wave as a fraction of a cycle, in degrees.", "graph:phase"),
    "PIR": ("Predicted in-room response: a weighted mix of listening window, early reflections and sound power.", "graph:spin"),
    "Piston": ("A rigid moving surface. SimCaste treats cones as pistons unless cone break-up (flex) is switched on.", "guide:accuracy"),
    "Polar plot": ("Loudness around a circle at one frequency: the speaker's radiation pattern.", "graph:polar_h"),
    "Port": ("A tube or slot that lets air in and out of a box, tuned to resonate at Fb.", "type:ported"),
    "Probe": ("A virtual microphone or air-speed meter you place in the model.", "setup:probes"),
    "Q": ("Quality factor: how sharp and long-ringing a resonance is.", "param:Qts"),
    "Qes, Qms, Qts": ("The electrical, mechanical and total damping of a driver's resonance.", "param:Qts"),
    "Qtc": ("Total Q of the system: a driver in a sealed enclosure. 0.707 is the flattest alignment.", "type:sealed"),
    "Quarter-wave resonance": ("A pipe closed at one end resonates when its length is a quarter of the wavelength.", "type:tl"),
    "Re": ("DC resistance of the voice coil.", "param:Re_ohm"),
    "Reactance": ("The part of impedance that stores energy (mass, springs, inductance) instead of burning it.", "graph:nyquist"),
    "Resonance": ("A frequency where a system moves very easily and rings.", "guide:acoustics"),
    "Ripple": ("Small ups and downs in the passband, in dB peak-to-peak.", "metric:ripple"),
    "Rms": ("Mechanical resistance of the suspension (losses). Also root-mean-square, the effective value of a signal.", "param:Rms_kg_s"),
    "Sd": ("Effective radiating area of the cone.", "param:Sd_cm2"),
    "Sensitivity": ("SPL at 1 m for 2.83 V (or 1 W) input.", "metric:sensitivity"),
    "Smoothing": ("Averaging a curve over a fraction of an octave to show trends.", "view:smoothing"),
    "Sound power": ("The total acoustic power radiated in all directions.", "graph:power"),
    "Spinorama": ("See CTA-2034.", "graph:spin"),
    "SPL": ("Sound pressure level, in dB.", "graph:spl"),
    "Standing wave": ("A wave pattern that stays in place because waves reflect back and forth (in a line or a box).", "graph:line_p"),
    "Step response": ("The output for a sudden, held step in input: how quickly and cleanly the system settles.", "graph:step"),
    "Sweep": ("The list of frequencies the simulation solves.", "sweep:range"),
    "T/S parameters": ("Thiele-Small parameters: the numbers that describe a driver for bass simulation.", "guide:drivers"),
    "Tetrahedron": ("A pyramid with four triangular faces, the element shape SimCaste's mesh uses.", "guide:fem"),
    "Transmission line": ("A long folded pipe behind the driver that resonates at a quarter wavelength to support the bass.", "type:tl"),
    "Tuning": ("The resonance frequency of a port, line or chamber.", "metric:tuning fb"),
    "Vas": ("The volume of air as springy as the driver's suspension.", "param:Vas_L"),
    "Volume velocity": ("Air flow in m³/s: area times velocity. It is what makes bass sound.", "graph:port_cone"),
    "Waterfall": ("See CSD.", "graph:csd"),
    "Wavelength": ("Distance between two pressure peaks: λ = 343/f meters.", "guide:acoustics"),
    "Xmax": ("Maximum linear excursion of the cone, one way, in mm.", "param:Xmax_mm"),
    "Xmech": ("The excursion at which the cone hits mechanical limits (damage risk).", "param:Xmech_mm"),
    "Zmin": ("The lowest impedance above resonance, which matters for amplifier safety.", "metric:zmin"),
    "3D FEM limit": ("The highest frequency the full 3D FEM simulation covers; the chosen solver takes over above it.", "sweep:fem_fmax"),
    "BEM": ("Boundary element method: the sound radiated by the cabinet, calculated on its outside surface only.", "eng:bem"),
    "Exact boundary": ("SimCaste's default edge for the simulated air: outgoing sound described exactly as spherical waves, so the air ball can hug the cabinet.", "eng:exterior"),
    "FDTD": ("Finite-difference time-domain: the transient solver's method, stepping pressure and air speed forward in time on a grid of cubes.", "eng:fdtd"),
    "PML": ("Perfectly matched layer: an absorbing shell around the simulated air that soaks up outgoing sound like an anechoic wedge.", "eng:exterior"),
    "1D network": ("The box, ports and lines as a chain of tubes and chambers: fast, and keeps their pipe resonances.", "eng:line"),
    "Smart seam": ("Where the 3D and transient results are joined: the frequency where they agree best.", "sim:seam"),
    "Solver": ("The calculation method. On the Simulation page you pick one of six configurations, from All 3D FEM to Instant.", "panel:solvers"),
    "Transient solver": ("Follows one short pulse from each cone through the whole cabinet in time and gets every frequency from that one run.", "eng:fdtd"),
    "Passive radiator": ("A driver with no magnet or coil. The air in the box moves it, and with its added mass it tunes the box like a port does.", "type:passive"),
    "Add-on mass": ("Weight screwed onto a passive radiator's cone to lower the box tuning.", "param:max_added_mass_g"),
    "FRD / ZMA": ("Plain text files of a frequency response (FRD) or an impedance (ZMA) that crossover programs read.", "act:export_vituixcad"),
    "VituixCAD": ("A free crossover and system design program. SimCaste exports each driver's responses for it.", "act:export_vituixcad"),
    "Impulse WAV": ("The speaker's impulse response saved as an audio file, for convolution in a player or room simulator.", "act:export_wav"),
    "Convolution": ("Playing music through a measured or simulated impulse response, so you hear what that system would do.", "act:export_wav"),
    "Loading device": ("Anything in front of a cone that shapes its sound: a horn, a waveguide, a phase plug or a slotted cover.", "guide:devices"),
    "Horn": ("A flared duct in front of a driver. It loads the cone for more output and controls where the sound goes.", "device:horn"),
    "Waveguide": ("A short, wide horn used mainly to control directivity rather than to add output.", "device:horn"),
    "Throat": ("The narrow end of a horn, where the driver sits.", "device:horn"),
    "Mouth": ("The wide, open end of a horn or line, where the sound leaves.", "device:horn"),
    "R-OSSE": ("A published waveguide profile (Batík) whose mouth rolls back smoothly towards the baffle.", "device:horn"),
    "Phase plug": ("A solid shape in front of a cone or in a compression driver that keeps sound from different parts of the diaphragm in step.", "device:phase_plug"),
    "Slotted cover": ("A plate with slots in front of a driver. It acts as a small phase plug and protects the cone.", "device:cover"),
    "Compression driver": ("A small diaphragm pressing into a narrow throat through a phase plug; it drives a horn.", "device:compression_driver"),
    "Two-port": ("A box with an input and an output that describes how something passes sound on, such as a compression driver's chamber and slots.", "device:compression_driver"),
    "Cone break-up": ("At high frequencies a cone stops moving as one piece and ripples, which colors the response.", "param:cone_breakup"),
    "2D (axisymmetric) solver": ("A fast solver for round parts: it solves one slice through the axis and spins it, used by the device previews.", "guide:devices"),
    "STEP / IGES": ("CAD file formats that store exact surfaces and solids. SimCaste uses them exactly as drawn.", "act:import"),
    "STL": ("A CAD file format made of triangles only. SimCaste checks it and rebuilds a watertight surface.", "act:import"),
    "Tolerance band": ("The range most real samples of a design fall in when drivers differ from their datasheet (the middle 80 % of many simulated samples).", "act:tolerance"),
    "Monte Carlo": ("Working out a spread by trying many random variations and looking at all the results together.", "act:tolerance"),
    "Voice-coil fit": ("Inductance values (Le, L2, R2) fitted to a measured impedance curve so the treble impedance is right.", "param:vc_fit"),
}
add("guide:glossary", "Every acronym and technical word in one place.", "")
