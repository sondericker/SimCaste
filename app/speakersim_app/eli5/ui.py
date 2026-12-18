"""Toolbar actions, panels and project-tree items."""
from ..explain_kb import T, _t
from . import add

# topics for buttons that had none before (title + plain text live in explain_kb.T)
for key, title, plain in (
    ("act:examples", "Example projects", "Ready-made designs with 3D models and finished simulations, from a simple sealed box to para-flex."),
    ("act:report", "Design report", "A multi-page PDF of the selected run with the key numbers and graphs."),
    ("act:import", "Import CAD", "Bring in your own enclosure model as STEP or IGES (exact) or STL (repaired automatically)."),
    ("act:library", "Driver library", "Browse, search, add and edit drivers (Thiele-Small parameters), including PDF datasheet import."),
    ("act:preview_mesh", "Preview mesh", "Builds the simulation mesh and shows it with its size, before you run."),
    ("act:port_probe", "Mark a port opening", "Click the rim of a port or line mouth to measure its air speed and output."),
    ("act:point_probe", "Interior probe", "Click an inside wall to record the pressure just inside the air there."),
    ("act:line_probe", "Trace a line", "Click points along a channel to record pressure all along it."),
    ("act:orient", "Units & orientation", "Set the units of an imported model and rotate it so UP and FRONT are right."),
    ("act:export_vituixcad", "Export for VituixCAD", "Each driver's simulated response at many angles, plus its impedance, as files VituixCAD reads."),
    ("act:export_cea2034", "Export CTA-2034-A curves", "The spinorama curves (on axis, listening window, early reflections, sound power, DIs) as a CSV file."),
    ("act:export_wav", "Export impulse responses", "The speaker's impulse responses as WAV files, for convolution in an audio program."),
    ("act:tolerance", "Driver tolerance study", "How much the results move when real drivers differ from their datasheet, as a band around each curve."),
):
    if key not in T:
        _t(key, title, plain, "", "")

add("act:wizard", "Guided new design: pick an enclosure type and driver, tune with live curves, SimCaste sizes it.", """
## What it does
Opens the design wizard: six steps from box type to a finished, simulation-ready project (Type, Drivers, Tune the box, Material & damping, Driver layout, Review). Every step shows predictions (response, excursion, port speed, impedance) and plain-language checks.

## When to use it
Whenever you start a new design and don't already have CAD. It is also a fast way to explore: try the same driver in a sealed, ported and para-flex box and compare.
""")
add("act:edit_design", "Reopen the design wizard on this design to change the drivers, box, port or crossover.", """
## What it does
Opens the same wizard pages the design was made with, filled in with the current design. The box type is fixed
(start a new design to change it). You can change:
- **Driver**: a different woofer, the number of woofers, or add / remove the tweeter;
- **Tune**: size, tuning, port and the crossover; the dashed curve is the design as it was before this edit, and the button **Back to the design as it was** undoes everything;
- **Tune** also holds the box shape: proportions, port position, line folds;
- **Material & damping**: wall thickness, how stiff the panels are, wall lining and stuffing;
- **Driver layout**: where the drivers and port sit on the baffle.

**Review your changes** lists every number before and after, and what will happen to the crossover.

## What stays
Apply changes updates the box and drivers only. Your crossover parts, drive levels, room placement, probes and
simulation settings stay. The crossover follows the drivers: a tweeter you add gets a High channel, a removed
tweeter takes its channel with it, and a crossover frequency, tweeter level or polarity you change in the wizard
is written into the filters (filters you tuned on the Crossover page are kept otherwise).

Earlier simulation runs stay for comparison but show the old design: run the simulation again to see the change.
""")
add("act:new", "Start an empty project. You then import CAD or use the wizard.", "## What it does\nCreates a blank project. Unsaved changes in the current one prompt you first.")
add("act:open", "Open a saved .ssim project with all its designs and results.", "## What it does\nOpens a SimCaste project file. The .ssim contains the design, any imported CAD and every simulation run, so it is self-contained and can be shared.")
add("act:save", "Save the design, imported CAD and all simulation results in one .ssim file.", "## What it does\nWrites the project file. Results are stored compactly (drive-independent transfer data), so analysis and crossover changes stay instant after reopening.")
add("act:iso", "Three-quarter view from the front right, above.", "## What it does\nTurns the camera to a classic product view. Drag to orbit, scroll to zoom, right-drag to pan.")
add("act:front", "Look straight at the front baffle.", "## What it does\nFront view, looking along the listening axis toward the speaker.")
add("act:top", "Look down from above. Good for checking driver and port positions.", "## What it does\nTop view.")
add("act:side", "Side view. Best for seeing folds, lines and the pressure field sections.", "## What it does\nSide view; combine with Section to see the inside of folded designs.")
add("act:fit", "Zoom so the whole speaker fills the view.", "## What it does\nResets the zoom to fit everything in the scene.")
add("act:xray", "See-through cabinet: shows internal panels, lines and drivers.", "## What it does\nMakes the enclosure translucent so internal structure is visible. Picking still hits the outer surface; use Section to click inside walls.")
add("act:section", "Cut the enclosure in half so you can see and click the inside.", "## What it does\nClips the model with a vertical plane through the middle. Needed for clicking inside walls (interior probes, tracing lines).")
add("act:add_driver", "Choose a driver model, then click the panel it mounts on. Snaps into existing cut-outs.", """
## What it does
Asks for a driver from the library, then waits for a click on a panel in the 3D view. The driver is mounted flush with that panel, facing outward.

## Tips
- Clicking inside an existing hole of an imported model centers the driver exactly in it.
- Select the driver in the Project tree afterwards to move it numerically, change the model or flip it.
""")
add("act:run", "Mesh and solve the design in 3D. Runs in the background; results open in Results.", """
## What it does
Builds the mesh, solves the coupled driver and air model at every frequency, and stores the results as a run in the project.

## What to expect
Simple boxes take seconds; large folded designs a minute or two. You can keep working; progress and the solver console show on the Simulation page. When finished, Analysis opens and the Show pressure bar becomes available in Design.
""")
add("act:cancel", "Stop the running simulation. Partial results are discarded.", "## What it does\nTerminates the worker process. Nothing from the canceled run is kept.")
add("act:explain", "Explains whatever you last clicked or focused (F1). Flashes when an explanation exists.", """
## What it does
Opens the help page for the thing you picked: a field, a graph, a button, a panel. Hover gives a one-line hint; this card gives the full story.

## Tips
F1 explains the thing with keyboard focus or under the mouse; the button explains your last pick. Help ▸ Quick start guide opens the quick-start guide; Help ▸ Welcome tour replays the tour.
""")
add("act:design", "Design workspace: the 3D model, setup checklist and properties.", "## What it is\nWhere you build and set up the speaker, and watch the pressure field after a run.")
add("act:analysis", "Analysis: 35+ graphs, comparison and live drive/crossover changes.", "## What it is\nWhere results live. Graph tiles, presets, comparisons between runs, markers and the drive panel are all here.")
add("act:examples", "Open ready-made projects with 3D models and finished results.", "## What it does\nOpens the examples gallery. Each example is a complete project you can modify and re-run; the 3D models (STEP/STL) are included.")
add("act:report", "Export a PDF report of the selected run: key numbers, the main graphs and how it was simulated.", """
## What it does
Writes a five-page PDF of the selected run, ready to share:
- **Summary**: the enclosure (in your units), the drivers and their data source, the key numbers (sensitivity, F3, max SPL, ripple) and the frequency response.
- **Electrical, mechanical and limits**: impedance, cone excursion against Xmax, maximum SPL.
- **Directivity and ports**: the spinorama, the horizontal directivity map, port air speed (or the directivity index).
- **Phase and time domain**: phase, group delay, impulse and step response.
- **How it was simulated**: the solver configuration, the 3D FEM limit, which engine covered which frequencies, the 3D FEM mesh and outside air, damping, placement, the transient solver and the smart seam agreement (when used), the box resonances found, and the run time.

Everything comes from the run as it was made, even if the design has changed since. The graphs use the current drive and crossover settings of Analysis.
""")
add("act:import", "Load your own enclosure from STEP or IGES (exact) or STL (auto-repaired).", """
## What it does
Opens a CAD file and walks you through units and orientation. STEP and IGES models are used exactly; STL meshes are repaired into a watertight volume automatically.

## IGES files
Many programs write IGES as loose surfaces rather than solid bodies. SimCaste sews the surfaces together and closes them into solids; the inside faces of the walls become the cavity. If the surfaces have gaps the import says so: export solid bodies (or STEP) instead. A file ending in .igs or .iges works; its own units are read from the file.

## Tips
Model the enclosure as solid walls with the air cavities empty. Existing driver cut-outs are detected so drivers snap into them.
""")
add("act:library", "Browse and edit drivers: real datasheet entries, filters, PDF datasheet import.", "## What it does\nOpens the driver library: a searchable table with filters, details and suggested boxes for each driver. You can add your own drivers or read values from a PDF datasheet.")
add("act:preview_mesh", "Build the mesh and show it with its element count and estimated solve size.", "## What it does\nMeshes the current design and draws the mesh in the 3D view, so you can see whether small features are resolved before committing to a run.")
add("act:port_probe", "Click a port or line mouth: SimCaste measures air speed and port output inside the duct.", "## What it does\nAdds a disc probe a little inside the opening, where the flow is even, so air speed and port output can be reported.")
add("act:point_probe", "Click an inside wall: records the pressure 5 cm into the air there.", "## What it does\nAdds a point probe; its pressure appears in the Interior pressure graph.")
add("act:line_probe", "Click points along a channel (closed end → mouth); Enter or Finish line to end.", "## What it does\nEach click lands in the middle of the channel. The finished line records pressure and velocity along its whole length for the line maps.")
add("act:orient", "Set import units and rotate the model so UP is up and FRONT faces the listener.", "## What it does\nReopens the import settings for an imported model: units (mm, cm, in, m) and 90° rotations about each axis.")

for key, tip, text in (
    ("panel:viewport", "The 3D view of your design. Drag to orbit, scroll to zoom, click to pick.",
     "## What it is\nThe interactive 3D scene: the enclosure, drivers, listening axis, probes and boundary planes. After a run, Show pressure animates the field here.\n\n## Controls\nLeft-drag orbit, scroll zoom, right-drag pan; keys 0/1/3/7 for views, X see-through, C section."),
    ("panel:tree", "Everything in the project: enclosure, drivers, axis, probes, mesh, sweep and runs.",
     "## What it is\nThe project structure. Select an item to edit it in Properties; select a run to open it in Results."),
    ("panel:properties", "Editable details of what is selected in the Project tree.",
     "## What it is\nThe inspector: numbers and options for the selected item, in your display units."),
    ("panel:log", "Progress and messages from simulations and actions.",
     "## What it is\nThe log: progress bars, finished runs and warnings. Look here if something didn't work as expected."),
    ("panel:analysis", "The graph tiles: choose layouts and graphs, compare runs.",
     "## What it is\nThe main analysis area. Each tile shows one graph with its own tools."),
    ("panel:catalog", "All graph types grouped by topic. Click one to show it in the selected tile.",
     "## What it is\nThe graph catalog. Each graph has its own help page."),
    ("panel:driver_table", "The driver catalog: sort and filter by size, Fs, Qts, Vas, Xmax and more.",
     "## What it is\nAll drivers in the library with their key parameters. Real entries cite their datasheet; placeholders are marked generic."),
    ("item:enclosure", "The box: wizard parameters or imported CAD with units and orientation.",
     "## What it is\nThe enclosure item. For wizard boxes, Properties shows dimensions, volumes and tunings; for imports, the units, orientation and file."),
    ("item:driver", "A mounted driver: model, position, direction and drive settings.",
     "## What it is\nOne driver instance. Its position and direction can be edited numerically; its drive settings (level, delay, polarity, filters) live in Results."),
    ("item:notes", "Your notes on the design: goals, room, budget, build notes.",
     "## What it is\nFree text about what this speaker is for. It is saved inside the project file and printed on an "
     "'About this design' page of the PDF report."),
    ("item:axis", "The listening axis (pink arrow): reference point and direction for on-axis results.",
     "## What it is\nThe on-axis definition used by SPL, polar plots and the spinorama."),
    ("item:probes", "Measurement probes in ports, lines and inside the box.",
     "## What it is\nThe list of probes, both your own and the automatic ones from the wizard."),
    ("item:mesh", "Mesh settings: the highest frequency and how fine the elements are.",
     "## What it is\nControls the accuracy and size of the simulation mesh."),
    ("item:sweep", "Simulation settings: frequency range, resolution, far-field sphere, losses, placement.",
     "## What it is\nEverything about which frequencies are solved and what is computed."),
    ("item:run", "A finished simulation. Open it in Results; several runs can be compared.",
     "## What it is\nA stored result with a snapshot of the design at the time it was run, so old runs stay meaningful after you change the design."),
):
    add(key, tip, text)

add("act:export_vituixcad", "Polar FRD files and a ZMA per driver, for designing the crossover in VituixCAD.", """
## What it writes
A folder with, for every driver:
- '<driver> hor <angle>.frd' and '<driver> ver <angle>.frd' from -180 to +180 degrees (every 10 or 5 degrees): the driver playing **on its own** at 2.83 V, 1 m. The other drivers stay connected but silent, so the air coupling between them is included, and passive radiators move with the driver that plays.
- '<driver>.zma': its impedance in the box.
- README.txt with the angle and phase conventions.

## The one thing to get right in VituixCAD
Every file's phase is measured from one common point, so the distance between the drivers is already in the files. In VituixCAD's Drivers tab set **X, Y and Z to 0 for every driver**. Entering the real positions counts the offsets twice.

## How it was checked
Re-reading the files gives the simulated curves to 0.01 dB and 0.1 degree, and the drivers summed through SimCaste's own crossover reproduce the whole speaker within 0.05 dB.
""")
add("act:export_cea2034", "The CTA-2034-A (spinorama) curves of the shown run as a CSV file.", """
## What it writes
One CSV: Frequency, On Axis, Listening Window, Early Reflections, Sound Power, Early Reflections DI, Sound Power DI and Estimated In-Room Response, in dB, with the drive and crossover of Analysis. This is the column layout spinorama tools read.

## Where the curves come from
The horizontal and vertical orbits of the run (every 10 degrees is needed), averaged in power exactly as CTA-2034-A lists the positions. Sound power uses the full sphere of directions when the run has one, otherwise the standard's orbit estimate. See [[graph:spin]].
""")
add("act:export_wav", "Impulse responses as 32-bit float WAV files (on axis and off axis), for convolution.", """
## What it writes
WAV files of the whole speaker's impulse response, on axis and at 30 and 60 degrees each way (horizontal and vertical), at 48 or 96 kHz, plus impulses.txt with each file's scale and time zero.

## Options
- **Flight time removed** (usual): the 1 m travel time is taken out, so the pulse starts near the beginning of the file.
- **Flight time kept**: the files keep the true arrival time, for comparing timing between files.

## Good to know
The response is band-limited to the simulated range and tapered gently at the top, so the files do not ring. The level is normalized to a peak of 0.5; impulses.txt gives the factor back to pascals. Checked: the spectrum of each file matches the simulated response within 0.05 dB.
""")
add("act:tolerance", "How much the results move when real drivers differ from their datasheet, as a band around each curve.", """
## Why
No two drivers of the same model are identical. Resonance, Q and compliance typically differ by 10 to 20 % from the datasheet, the coil resistance by a few %. A design that only looks good with the exact datasheet values is fragile; a professional looks at the band the real speakers will fall in.

## What it does
It takes the selected run and evaluates it again many times (200 by default), each time with the driver data changed by a random amount within the spreads you set. No new simulation is needed: the solve does not depend on the driver data, so 200 samples take a second or two. The graph shows the curve with the datasheet values, the median of the samples (dashed) and a band holding the middle 80 % of them (10th to 90th percentile). Curves: on-axis SPL and phase, each driver's impedance, every cone's excursion (radiators too) and the amplifier's load per crossover channel.

## The settings
- **Spreads** are plus or minus, sample to sample. Bl and the moving mass follow from Fs, Vas, Qes and Re, so they are not set separately (that would count the same variation twice). The cone area stays.
- **Distribution**: even within the limits, or a bell curve where the limit is two standard deviations (95 % of samples inside).
- **Same batch**: drivers of the same model get the same values in each sample, like a matched pair. Off, each driver varies on its own, which is the harder test for a multi-driver design.
- **Crossover parts**: with a passive crossover, capacitors, coils and resistors can vary too (defaults 5 %, 5 % and 2 %).

## Where to find it
**Analysis** tab, bottom of the left column: **Deeper analysis ▸ Driver tolerance study…** (also in the Analysis menu). It works on the run shown in the graphs.

## How to read the results
- **A narrow band** means the design is robust: any pair you build will sound like the simulation.
- **A wide band in the bass** (several dB around the tuning or the box resonance) means the alignment depends on exact driver values. Typical fixes: a slightly lower Q alignment (a bit more box volume or a lower tuning), or measure your drivers and tune the box to the drivers you actually have.
- **A wide band around the crossover** in a 2-way means the drivers' level and phase at the crossover move a lot: the sum can dip or bump. Gentler slopes or a crossover point away from a driver's resonance help.
- **Left / right mismatch**: in a stereo pair each speaker is one sample. If the band is 2 dB wide, the two speakers can differ by up to that much, and the stereo image shifts toward the louder one. Matched drivers (the **Same batch** box) show what buying a matched pair buys you.
- **Impedance and amplifier load**: check the lowest value of the band. A minimum that dips below about 3 Ω in some samples can trouble a modest amplifier.

## Why it matters
Simulations use one set of numbers; manufacturing does not. Professional designs are checked over the spread before parts are ordered, because the cost of a design that only works with ideal drivers turns up later as speakers that measure differently from each other. A minute here tells you which numbers to measure before you build and how much safety margin the design has.

## Checked
With no spread the samples equal the nominal response exactly. On a sealed box, the spread of the resonance matches the lumped-box formula sample by sample within 0.5 %.
""")
