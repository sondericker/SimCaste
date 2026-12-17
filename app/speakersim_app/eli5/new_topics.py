"""Topics for controls that had no explanation of their own: the Analysis bar (layout, presets, run and
compare, markers, units, graph menu), the 3D view controls in Results, the field-bar extras, the
driver library window and the remaining design-wizard controls."""
from ..explain_kb import T, _t
from . import add, img, related

NEW = [
    # key, title, plain words
    ("view:layout", "Graph layout", "How many graph tiles Analysis shows at once, and how they are arranged."),
    ("view:preset", "Graph presets", "Ready-made sets of graphs for a common question: overview, directivity, ports and limits, time domain and more."),
    ("view:run", "Run selector", "Which simulation run is the main one shown in every graph."),
    ("view:compare", "Compare with", "Other runs to overlay on the main run, so you can see what a change did."),
    ("view:markers", "Markers list", "All markers you have dropped on the graphs, with their exact values."),
    ("view:normalize_at", "Normalize at", "The frequency at which curves are lined up when normalizing 'At frequency'."),
    ("view:distance", "SPL at (reference distance)", "The listening distance the level graphs are shown for: 1 m or 2 m, scaled from the far field."),
    ("view:phase_ref", "Phase reference", "Whether the phase and group delay graphs include the sound's travel time to the listening point."),
    ("view:graph_select", "Graph type", "Choose which graph this tile shows. Every graph has its own help page."),
    ("view:graph_menu", "Graph menu (···)", "Export, copy and housekeeping for one graph: PNG, CSV, FRD/ZMA, clear markers, reset zoom."),
    ("view:units", "Units", "The length units SimCaste shows: inches, millimeters or centimetres."),
    ("drive:enabled", "Driver enabled", "Switch a driver on or off in the analysis, instantly, without re-simulating."),
    ("field:cut", "Cut position", "Where the section plane slices through the box."),
    ("field:run", "Field run", "Which simulation run's pressure field is shown in the 3D view."),
    ("field:play", "Pause / Play", "Freeze the pressure animation on one moment, or let it play."),
    ("field:qty", "Show (quantity)", "What the 3D field view colors: animated pressure, loudness (SPL) or timing (phase)."),
    ("field:plane", "Section plane", "Which direction the 3D field view slices the air: side, top or front."),
    ("field:cabinet", "Cabinet", "Show or hide the box walls in the 3D field view."),
    ("balloon:freq", "Balloon frequency", "Which frequency the directivity balloon shows."),
    ("balloon:range", "Balloon range", "How many dB below the loudest direction the balloon's smallest size stands for."),
    ("panel:driver_library", "Driver library", "Browse, search, add, edit, import and export drivers with their Thiele-Small data."),
    ("lib:search", "Search drivers", "Type part of a maker or model name to filter the driver list."),
    ("lib:filter_type", "Driver type filter", "Show only one class of driver: subwoofers, woofers, mid/bass or compression drivers."),
    ("lib:filter_maker", "Maker filter", "Show only drivers from one manufacturer."),
    ("lib:filter_data", "Data quality filter", "Show drivers by where their data came from: verified datasheets, unverified, or placeholders."),
    ("lib:new", "New driver", "Start a new, empty driver entry in your library."),
    ("lib:duplicate", "Duplicate driver", "Copy the selected driver to make a variant you can edit freely."),
    ("lib:delete", "Delete driver", "Remove a driver you added from your library."),
    ("lib:import_pdf", "Import datasheet PDF", "Read Thiele-Small values straight out of a manufacturer's PDF datasheet."),
    ("lib:import_json", "Import JSON", "Add drivers from a SimCaste driver file (for example one a friend exported)."),
    ("lib:export", "Export drivers", "Save your own drivers to a JSON file to back them up or share them."),
    ("lib:open_datasheet", "Open datasheet", "Open the driver's datasheet link or reference in your browser."),
    ("lib:save", "Save to my library", "Store your edits to this driver in your personal library."),
    ("lib:use", "Use this driver", "Put the selected driver into the project (or the wizard) and close the library."),
    ("lib:notes", "Notes", "Free text about the driver: where the data came from, measurements, quirks."),
    ("panel:wizard", "Design wizard", "Five guided steps from box type to a ready-to-simulate project, with live predictions."),
    ("wiz:driver_search", "Driver search", "Type to filter the drivers offered for your design."),
    ("wiz:port_shape", "Port shape", "Round tube or a slot along the bottom of the box."),
    ("wiz:reset", "Reset to the recommended design", "Throw away your slider changes and go back to the wizard's suggested design."),
    ("wiz:project_name", "Project name", "The name of the project the wizard creates (and its default file name)."),
    ("mesh:real_cones", "Cone drivers: real shape or flat disc", "Simulate each cone driver with its real dust cap, cone and surround, or as a flat disc."),
    ("mesh:cone_flex", "Cone flex (break-up)", "Above its ring frequency each part of a cone bends instead of moving with the voice coil."),
    ("device:phase_plug", "Phase plug", "A fixed solid in front of a cone that changes how its sound adds up at high frequencies."),
    ("device:horn", "Horn / waveguide", "A flared mouth on the baffle that steers the sound and loads the driver."),
    ("device:cover", "Slotted cover", "A plate with slots a little in front of the driver: slot loading."),
    ("param:cone_shape", "Cone shape", "The moving cone's real shape: depth, dust cap and surround, measured or estimated."),
    ("param:cone_breakup", "Cone break-up", "How the cone bends at high frequencies: physics only, or fitted to measured curves."),
]
for key, title, plain in NEW:
    if key not in T:
        _t(key, title, plain, "", "")

# ------------------------------------------------------------------ Analysis bar
add("view:layout", "How many graphs at once: 1, 1×2, 2×1, 1×3 or 2×2 tiles.", """
## In plain words
Choose how many graphs you see side by side.

## The choices
- **1**: one big graph. Best for detail and screenshots.
- **1×2**: two side by side. Great for comparing, for example SPL next to impedance.
- **2×1**: two stacked. Good for wide graphs that share the frequency axis.
- **1×3**: three side by side.
- **2×2**: four tiles, the default overview.

## How to use it
Click a tile to select it (it gets a pink frame); the graph list on the left then fills that tile. The hover cursor is **linked**: point at 40 Hz in one graph and every tile shows 40 Hz.

> **Try this:** choose 2×1 and put SPL above Cone excursion. Hovering shows loudness and cone travel at exactly the same frequency.
""")
related("view:layout", "view:preset", "view:graph_select", "guide:reading")

add("view:preset", "Fill the tiles with a ready-made set of graphs for one question.", """
## In plain words
One click to fill all the graph tiles with a useful set.

## The presets
- **Overview**: key metrics, SPL, impedance, cone excursion. Start here.
- **Frequency & phase**: SPL, phase, group delay, maximum SPL.
- **Directivity**: spinorama, horizontal and vertical polar maps, horizontal polar plot.
- **Electrical & mechanical**: impedance, impedance locus, excursion, efficiency.
- **Ports & limits**: port air velocity, maximum SPL, port vs total output, maximum drive voltage.
- **Time domain**: impulse, step, waterfall, energy-time curve.
- **3D field**: pressure field and directivity balloon.

## Tip
After applying a preset you can still change any tile from the graph list on the left.
""")
related("view:preset", "view:layout", "guide:reading", "graph:dashboard")

add("view:run", "Which run all graphs show as the main (thick pink) curve.", """
## In plain words
Every time you press Run, SimCaste keeps the result as a **run**. This selector picks which run is the main one in every graph.

## How it works with comparisons
- The main run is drawn as the thick pink line.
- Runs ticked under [[view:compare|Compare with]] are overlaid in other colors.
- [[view:diff|Difference mode]] shows the other runs relative to this one.

## Tip
Runs are saved inside the .ssim project, so you can come back and compare later. Rename runs in the Project tree to remember what you changed (for example "port 10 cm longer").
""")
related("view:run", "view:compare", "view:diff", "item:run")

add("view:compare", "Tick other runs to overlay them on the main run.", """
## In plain words
Tick runs here to draw them on top of the main run in every graph, each in its own color.

## How to use it
1. Make a change to the design (for example a longer port) and run again.
2. Select the new run as the main one in the [[view:run|Run selector]].
3. Tick the old run here. Every graph now shows before and after.

## Tips
- [[view:normalize|Normalize]] to compare shapes when the levels differ.
- [[view:diff|Difference mode]] shows exactly how many dB each change made.
- A [[sweep:param|parameter sweep]] ticks all its steps here automatically.
""")
related("view:compare", "view:run", "view:diff", "view:normalize", "sweep:param")

add("view:markers", "All markers with their exact values. Clear all removes them.", """
## In plain words
The list of every marker you dropped on any graph (double-click on a curve), with its graph, frequency and value.

## How to use it
- Markers stay when you change drive settings or compare runs, so you can see how curves move relative to them.
- **Clear all** removes every marker. The graph menu (···) can clear the markers of one graph only.
""")
related("view:markers", "tool:mark", "view:graph_menu")

add("view:normalize_at", "The frequency where curves are lined up when Normalize is 'At frequency'.", """
## In plain words
When **Normalize** is set to *At frequency*, every curve is shifted so it reads 0 dB at this frequency.

## How to choose
Pick a frequency in the passband, where all designs play at full level: for subwoofers 60-100 Hz, for mid-bass 200-500 Hz. Avoid frequencies right on a peak or dip, or every curve gets shifted by that feature.
""")
related("view:normalize_at", "view:normalize")

add("view:distance", "The distance the level graphs are shown for: 1 m or 2 m, scaled from the far field.", """
## In plain words
Sound gets quieter as you move away from a speaker. This setting picks the distance the **SPL**, **spinorama**, **early reflections** and **maximum SPL** graphs are drawn for. The note under each graph says which distance is shown.

## What SimCaste actually computes
The simulation works out the sound far away from the cabinet (the *far field*, several meters out, where the speaker behaves like a point source) and then scales it back to 1 m. That is how loudspeaker makers quote sensitivity, so 1 m is the default.

- **1 m (far field, scaled)**: the standard reference distance.
- **2 m (far field, scaled)**: the same curve 6 dB lower (sound drops 6 dB each time the distance doubles).

## Why there is no "real" 1 m near field
Right next to a big cabinet, the sound from each driver and port arrives at slightly different times and angles, so a microphone at 1 m sees a slightly different curve from the scaled far-field one. The run does not store pressure that close to the box, so SimCaste does not pretend to show it. For a tall speaker heard from close by, compare with a gated measurement taken at that distance.
""")
related("view:distance", "graph:spl", "graph:maxspl", "view:phase_ref")

add("view:phase_ref", "Show phase with the travel time removed (default) or raw, with the flight time.", """
## In plain words
Sound needs time to travel: about 2.9 ms per meter. If that travel time stays in the phase, the phase curve spins faster and faster toward high frequencies and hides the speaker's own behavior.

- **Time of flight removed** (default): the phase is shown as if heard at the front of the baffle. What is left is the speaker itself: its filters, resonances and the small delays between drivers and ports. This is what you normally want, and what most measurement software shows after setting the delay.
- **Raw (with flight time)**: the phase as it arrives at the listening distance chosen under **SPL at**, travel time included. Use it when you need the absolute arrival time, for example to line up a subwoofer with mains at a known distance.

## What changes
Only the [[graph:phase|Phase]], [[graph:phase_u|Unwrapped phase]] and [[graph:gd|Group delay]] graphs. The level graphs, the impulse and the exports are not affected. The group delay moves by exactly the flight time (2.91 ms at 1 m).
""")
related("view:phase_ref", "graph:phase", "graph:gd", "view:distance")

add("view:graph_select", "Choose the graph for this tile. Greyed-out graphs need data this run doesn't have.", """
## In plain words
Pick what this tile shows. The list is grouped: summary, frequency response, directivity, electrical, mechanical, ports and lines, limits, time domain and 3D.

## Why some are greyed out
- **Port graphs** need a port probe ([[setup:probes]]).
- **Line maps** need a line probe traced through a channel ([[act:line_probe]]).
- **Interior pressure** needs an interior probe ([[act:point_probe]]).
- **Sound power and the balloon** need the full far-field sphere ([[sweep:sphere]]).

## Learn any graph
Select the graph and press F1 (or the Explain button) for its full page: what it shows, how to read it, an example and things to try. The [[guide:reading]] page gives an overview of all of them.
""")
related("view:graph_select", "guide:reading", "view:preset", "view:layout")

add("view:graph_menu", "Export (PNG, CSV, FRD/ZMA), copy, clear this graph's markers, reset zoom.", """
## What's in it
- **Export image (PNG, high resolution)**: a crisp picture for documents and forums.
- **Copy image to clipboard**: paste straight into an email or chat.
- **Export data (CSV)**: the numbers behind every curve, for a spreadsheet.
- **Export SPL as FRD** and **impedance as ZMA**: the standard text formats that crossover-design programs (for example VituixCAD or XSim) read. Design a passive crossover from SimCaste's simulated driver-in-box data.
- **Clear markers on this graph**.
- **Reset zoom** (double-clicking the graph does the same).
""")
related("view:graph_menu", "tool:mark", "act:report")

add("view:units", "Units shown everywhere: lengths (in, mm or cm), box volumes (ft³ or L) and temperatures (°C or °F).", """
## In plain words
Choose the units SimCaste shows you. Set them in **Settings… ▸ General**; they apply everywhere, to every project
you open.

- **Length units**: box sizes, port lengths, distances.
- **Box volumes follow the length units**: cubic feet (ft³) with inches, liters with millimeters or centimeters.
  Small chambers (a tweeter's or a midrange's) get extra digits so they still mean something.
- **Temperature**: the voice coil's heating in the large-signal results. With Celsius a rise is shown in kelvin
  (a rise of 1 K is a rise of 1 °C); with Fahrenheit it is shown in °F (a 1 K rise is 1.8 °F).

## Defaults for new work
- **Graph smoothing**: how much the Analysis graphs are smoothed when you open them (1/12 octave is a common
  choice; 1/3 octave shows the trend, off shows every wiggle).
- **Drive level**: the amplifier voltage new designs start with. 2.83 V is the industry reference for sensitivity
  (it is 1 W into 8 Ω); 2.00 V is 1 W into 4 Ω. Each project keeps its own level once it exists.

## Good to know
- The simulation always works in SI units (meters, kelvin) internally, so changing units never changes a result.
- Imported CAD has its **own** units, which you set when importing (Units & orientation). A model drawn in inches
  but imported as millimeters would be 25 times too small.
- Driver data stays in datasheet units (Vas in liters, Sd in cm², Xmax in mm), as manufacturers print it.
""")
related("view:units", "act:orient", "setup:enclosure")

add("drive:enabled", "Mute or unmute this driver in all graphs, instantly.", """
## In plain words
Untick to remove this driver's sound from every graph, as if its amplifier channel were off. Tick to bring it back. No new simulation is needed.

## Why it's useful
- See what each driver contributes on its own in a multi-driver design.
- Check a subwoofer alone, then with the mains.
- Find which driver causes a dip around a crossover.

## Good to know
The muted driver's cone still sits in the box and is moved by the air. The simulation knows it is there; it just isn't driven.
""")
related("drive:enabled", "drive:gain", "view:contrib")

# ------------------------------------------------------------------ field bar extras (Design view)
add("field:cut", "Moves the section plane through the enclosure (front-back, top-bottom or side-side).", """
## In plain words
Slides the slice through the box, like moving a knife through a loaf of bread.

## How to use it
Drag it to put the cut through the part you care about: the middle of a line's channel, through a port, or through the driver. It has no effect in the *Inside walls* view.

## Tip
For folded lines, cut through the center of the channels (usually the middle of the box width) to see the standing wave along the whole fold.
""")
related("field:cut", "field:mode", "field:show")

add("field:run", "Which run's pressure field to animate.", """
## In plain words
If the project has several runs, choose which one the 3D view animates. Each run keeps its own stored fields.

## Tip
Compare a design before and after a change by switching runs at the same frequency.
""")
related("field:run", "field:show", "view:run")

add("field:play", "Freeze the animation (Pause) or let it run (Play).", """
## In plain words
Pause stops the animation on one moment in the cycle, so you can look at the pattern carefully or take a screenshot. Play continues.

## Tip
At a resonance, pause at the moment the colors are strongest to see the standing-wave pattern most clearly.
""")
related("field:play", "field:show", "field:freq")

# ------------------------------------------------------------------ 3D views in Results
add("field:qty", "Pressure (animated), SPL (loudness, dB) or phase (timing) on the section.", """
## The choices
- **Pressure (animated)**: the real pressure swinging through one cycle. Pink is compression, blue is suction. The most intuitive view.
- **SPL**: the loudness (dB) at each point, not animated. Shows where sound is strong or weak, including standing-wave nodes inside and quiet zones outside.
- **Phase**: the timing at each point, in degrees. Areas with the same color move together; colors cycling outward show waves traveling away.

@img concept_phase | Phase is the timing within a cycle.
""")
related("field:qty", "graph:field", "field:plane")

add("field:plane", "Slice direction: Side (YZ), Top (XZ) or Front (XY), moved with the slider.", """
## The choices
- **Side (YZ)**: a vertical slice from front to back. The best for folded lines and para-flex designs.
- **Top (XZ)**: a horizontal slice seen from above.
- **Front (XY)**: a vertical slice parallel to the baffle.

The slider beside it moves the slice through the box.
""")
related("field:plane", "field:qty", "graph:field", "field:cut")

add("field:cabinet", "Show or hide the see-through cabinet over the pressure section.", """
## In plain words
Ticked, the box is drawn see-through on top of the pressure slice so you know where the walls, ports and drivers are. Unticked, you see only the air.
""")
related("field:cabinet", "graph:field")

add("balloon:freq", "Choose the frequency of the 3D directivity balloon.", """
## In plain words
Slide to change the frequency the balloon shows. At low frequencies the balloon is a round ball (sound goes everywhere equally); as frequency rises it bulges forward.

> **Try this:** drag from the lowest to the highest frequency and watch the ball turn into a forward-pointing shape as the speaker starts to beam.
""")
related("balloon:freq", "graph:balloon", "balloon:range")

add("balloon:range", "Slider, 3 to 40 dB: how far below the loudest direction the balloon's smallest size goes.", """
## In plain words
The balloon's size and color show level, compared with the loudest direction. **Range** sets how many dB the shape covers, from 3 dB to 40 dB:
- **Small range (3-10 dB)**: exaggerates small differences, so even a speaker that is almost omnidirectional shows its shape.
- **Large range (30-40 dB)**: the full picture, including deep nulls behind or between drivers.

## Tip
Use a small range in the bass (where everything is nearly round) and a larger one higher up where the speaker beams. The color bar follows the range.
""")
related("balloon:range", "graph:balloon", "balloon:freq")

# ------------------------------------------------------------------ driver library
add("panel:driver_library", "Your driver database: search, edit, import datasheets, export and choose drivers.", """
## In plain words
Where every driver SimCaste knows about lives, with its Thiele-Small parameters. Built-in drivers come with SimCaste; you can add your own.

## The parts
- **Search and filters** (top left): find drivers by name, type, maker or data quality.
- **Table**: one row per driver with the key numbers (Fs, Qts, Vas, Sd, Xmax, power). Click a column header to sort.
- **Editor** (right): every parameter of the selected driver. Built-in drivers are read-only. **Duplicate** one to edit a copy.
- **Buttons**: New, Duplicate, Delete, Import datasheet PDF, Import JSON, Export, Open datasheet, Save, Use this driver.

## Where your drivers are stored
In a file in your user folder: on a Mac, ~/Library/Application Support/SimCaste/drivers.json; on Windows, %APPDATA%/SimCaste. Use **Export** to back them up.

> **Never invent driver data.** Use the datasheet or your own measurements, and fill in the **Source** field. Placeholder drivers are marked "generic".
""")
related("panel:driver_library", "panel:driver_table", "guide:drivers", "lib:import_pdf", "param:source")

for key, tip, body, rel in (
    ("lib:search", "Filter the list by any part of the maker or model name.",
     "## In plain words\nType any part of a name, for example \"12\" or a maker's name; the table updates as you type. It combines with the type, maker and data filters.",
     ("lib:filter_type", "lib:filter_maker", "lib:filter_data")),
    ("lib:filter_type", "Show only subwoofers (12\"+), woofers (8-10\"), mid/bass (7\" and under) or compression drivers.",
     "## The choices\n- **All types**\n- **Subwoofers (12\" and up)**\n- **Woofers (8-10\")**\n- **Mid/bass (7\" and under)**\n- **Compression drivers** (for horns)\n\nSizes are the nominal frame sizes (see [[param:nominal_diameter_mm]]).",
     ("param:kind", "lib:search")),
    ("lib:filter_maker", "Show drivers from one manufacturer only.",
     "## In plain words\nPick a maker to narrow the list. \"All makers\" shows everything.",
     ("param:manufacturer", "lib:search")),
    ("lib:filter_data", "Filter by data quality: verified datasheet, unverified, or placeholder.",
     "## The choices\n- **Any data**: everything.\n- **Datasheet (verified)**: values checked against the manufacturer's datasheet, which is cited in Source.\n- **Unverified**: entered from a datasheet but not yet double-checked.\n- **Placeholder**: generic, made-up drivers for experiments. They are not real products.\n\n## Why you should care\nBuild real boxes only from verified data, or from your own measurements.",
     ("param:source", "panel:driver_library")),
    ("lib:new", "Create an empty driver entry and fill in its datasheet values.",
     "## How to use it\n1. Press **New**.\n2. Type the maker, model and type.\n3. Fill in the T/S values from the datasheet: at least Fs, Re, Qms, Qes (or Qts), Vas (or Cms), Sd, and ideally Le, Bl, Mms, Xmax and power.\n4. Put the datasheet reference in **Source**.\n5. **Save to my library**.\n\nRed fields show problems (missing or impossible values) and must be fixed before saving. **Import datasheet PDF** can fill most fields for you.",
     ("lib:import_pdf", "lib:save", "guide:drivers")),
    ("lib:duplicate", "Copy the selected driver (new id, '(copy)' added) to make an editable variant.",
     "## In plain words\nMakes a copy of the selected driver with a new id ending in \"-copy\" and \"(copy)\" added to the model name. Built-in drivers can't be edited directly, so duplicate them to experiment.\n\n## Example uses\n- Try \"what if Qts were 0.05 higher?\" without touching the real data.\n- Enter your own measured values for a driver next to the datasheet version.",
     ("param:id", "lib:new", "lib:save")),
    ("lib:delete", "Remove one of your own drivers (built-in drivers can't be deleted).",
     "## In plain words\nDeletes the selected driver from your personal library, after asking. Projects that use it will then report an unknown driver in the preflight check, so export a backup first if you're unsure.",
     ("lib:export", "param:id")),
    ("lib:import_pdf", "Read T/S values from a PDF datasheet automatically; check them before saving.",
     "## How it works\nChoose a manufacturer's PDF (or a text file). SimCaste reads the text, finds parameters by their usual names and units (Fs, Qts, Vas, Sd, Xmax…), converts the units, and fills in a new driver for you to review.\n\n## Always check\nDatasheets use different layouts and names. Compare every filled field with the PDF, correct anything wrong, and fill in what was missed. Then **Save**.\n\n## Good to know\nScanned (image-only) PDFs contain no text to read; type the values in by hand.",
     ("lib:new", "param:source", "lib:save")),
    ("lib:import_json", "Add drivers from a SimCaste .json driver file.",
     "## In plain words\nLoads drivers that were exported from SimCaste (by you on another computer, or by a friend) into your library.",
     ("lib:export", "panel:driver_library")),
    ("lib:export", "Save all your own drivers to a .json file (backup or sharing).",
     "## In plain words\nWrites every driver you added (not the built-in ones) to a JSON file. Use it to back up your library, move it to another computer, or share drivers. **Import JSON** reads it back.",
     ("lib:import_json", "panel:driver_library")),
    ("lib:open_datasheet", "Open the Source link or reference in your browser.",
     "## In plain words\nOpens the datasheet URL from the driver's **Source** field, so you can check the numbers against the original.",
     ("param:source",)),
    ("lib:save", "Store your edits in your personal library. Red fields must be fixed first.",
     "## In plain words\nSaves the edited driver. If any field is highlighted red (missing or impossible), fix it first. SimCaste refuses to save drivers that would make the simulation meaningless.",
     ("lib:new", "lib:duplicate")),
    ("lib:use", "Choose the selected driver for the project or wizard and close the library.",
     "## In plain words\nPicks this driver: for the selected driver placement in the project, or in the design wizard. The library closes.",
     ("setup:drivers", "act:wizard")),
    ("lib:notes", "Free-text notes about the driver.",
     "## In plain words\nAnything worth remembering: \"measured my pair on 2026-11-30\", \"datasheet Vas looks high\", \"use with LR4 at 80 Hz\".",
     ("param:source",)),
):
    add(key, tip, body)
    related(key, *rel)

# ------------------------------------------------------------------ wizard extras
add("panel:wizard", "Five guided steps: enclosure type → driver → tune → shape → review.", """
## The steps
1. **Box type**: sealed, ported, transmission line, bandpass or para-flex. Each card shows what it is good at, and how well it suits the driver.
2. **Driver**: pick from the library (search box above the list).
3. **Tune**: move the sliders (box size, tuning, port size, line length…) while the live predictions update: response, excursion, port air speed and impedance.
4. **Shape**: proportions, wall thickness, folds and orientation.
5. **Review & create**: name the project, choose the simulation quality, and run.

**Back** and **Next** move between steps; **Cancel** closes without creating anything.

## About the predictions
The wizard's live curves come from a fast lumped (analytic) model, so they are instant. The full 3D FEM simulation runs after you create the design and is more accurate, especially for lines and para-flex designs.
""")
related("panel:wizard", "act:wizard", "guide:enclosures", "guide:drivers")

add("wiz:driver_search", "Type part of a maker or model name to filter the drivers.", """
## In plain words
Filters the driver list as you type. Can't find your driver? Use **Add or edit drivers in the library…** to add it from its datasheet.
""")
related("wiz:driver_search", "panel:driver_library", "lib:new")

add("wiz:port_shape", "Round tube (quieter per m/s) or slot along the bottom (compact, flat-pack).", """
## The choices
- **Round tube**: a cylindrical port. With flared ends it is the quietest per unit of air speed. It needs room behind the baffle for its length.
- **Slot along the bottom**: a flat channel the full inner width of the box, using the bottom panel as one wall. Large area in little space, easy to build from flat panels; slightly noisier at the same air speed.

## How to choose
Use whichever fits your box. The wizard warns if a tube is longer than the box is deep.
""")
img("wiz:port_shape", ("concept_helmholtz", "Either way, the port's air is the moving mass of the resonator."))
related("wiz:port_shape", "wiz:port_diameter", "wiz:slot_height", "graph:port_v")

add("wiz:reset", "Back to the wizard's recommended design for this driver and enclosure type.", """
## In plain words
Undoes all your slider changes on the Tune step and restores the design the wizard recommended for this driver and box type. It's a safe starting point if you've wandered off.
""")
related("wiz:reset", "panel:wizard")

add("wiz:project_name", "Name of the new project (also the suggested file name).", """
## In plain words
The project's name, shown in the title bar and the Project tree, and suggested when you first save. You can rename it later.
""")
related("wiz:project_name", "act:save")


# ------------------------------------------------------------------ wizard live preview (Tune step)
_t("wiz:preview", "Live preview", "A to-scale side cut of your design that redraws as you move the sliders.", "", "")
add("wiz:preview", "To-scale side cut of your design, redrawn live as you move the sliders.", """
## In plain words
A cut-away picture of the box, seen from the side with the front on the right, drawn to scale from the exact geometry the wizard will build. Move any slider and watch it change: the box grows or shrinks, a port gets longer, a line gets more folds, a para-flex's short and long lines move.

## What you see
- **Walls and internal panels** at their real thickness.
- **The driver** (pink) where it will be mounted, firing the way it will fire.
- **Ports, line channels and mouths** where the air goes in and out.
- Below it: the **outside size** and the **net air volume**.

## Why it helps
You can see straight away whether a port is getting too long for the box, whether a line has room to fold, or whether the box is turning into a shape you can't fit in your room. The **Shape & size** step then lets you change the proportions, folds and orientation, and shows a 3D view.
""")
related("wiz:preview", "panel:wizard", "wiz:volume", "wiz:fb", "wiz:line_length", "guide:enclosures")
img("wiz:preview", ("concept_enclosures", "The five box families as SimCaste builds them."))

# ------------------------------------------------------------------ pressure view: cone cycle slider
_t("field:phase", "Cone cycle", "Step the driver cone through one full in-and-out cycle (360°) by hand and see the "
   "pressure at every moment of it.", "", "")
add("field:phase", "Hold the animation at any moment of the cone's 360° in-out cycle; the cone moves with it.", """
## In plain words
Sound is the cone pushing and pulling the air, over and over. One complete push and pull is a **cycle**, 360°. This slider lets you stop time at any point of that cycle and step through it slowly, one degree at a time.

## How to use it
- **Drag the slider** (or click it and use the arrow keys for 1° steps): the animation pauses, and the view shows the pressure at exactly that moment.
- **The cone moves too**: the pink cone slides in and out along its axis as you drag (its travel is exaggerated so you can see it), and the label says what it is doing: *pushed out*, *moving in*, *pulled in*, *moving out*.
- **The cycle is counted from the cone**: **0°** is the cone pushed fully out, **90°** moving in, **180°** pulled fully in and **270°** moving out, at every frequency. Changing the frequency doesn't move the cone; the colors show what the air does at that moment of the cone's motion. (With several drivers, the cycle follows the one that moves the most.)
- **Play** starts the animation again; the slider follows it round.

@img concept_phase | Phase is the position within one cycle: 0° to 360°.

## What to look for
- **Sealed box**: when the cone is pushed **out**, the box air is stretched (blue, suction); pulled **in**, it is squeezed (pink, compression). The box is a spring.
- **Outside the box at low frequencies**: the *same* color as inside, which surprises people. Outside, the air can slip sideways out of the way, so moving it at a steady speed takes no push; only **speeding it up or slowing it down** does. The pressure in front of the cone follows the cone's **acceleration**, not its position. At 0° the cone is fully out and being pulled back hardest, so it pulls away from the air in front: blue, like the box. At 180° it shoves outward hardest: pink. At 90° and 270° the cone passes the middle at full speed and the outside goes black. Inside, the trapped air can't escape, so it follows the cone's **position** (a spring). At higher frequencies, where the box is no longer small next to the wavelength, the outside shifts towards the cone's speed and the match fades.
- **Ported box, above the tuning**: the same as a sealed box.
- **Ported box, just below the tuning**: surprise. The box is **compressed while the cone moves out**, because the air in the port is swinging the other way. That is why the port and cone cancel below the tuning and the bass falls off steeply.
- **Lines and para-flex designs**: at a line resonance you can watch the pressure maximum stay at the closed end while the mouth "breathes" a quarter cycle later.

> **Try this:** go to the frequency of a dip in the SPL graph, then drag the cycle slider slowly from 0° to 180°. Watch where pink and blue sit at the same moment: two regions moving in opposite directions are what cancel.
""")
related("field:phase", "field:show", "field:freq", "field:play", "graph:field", "graph:phase")

add("field:play", "Pause or play the pressure animation (dragging the cone-cycle slider pauses it).", """
## In plain words
**Pause** freezes the animation at the current moment of the cycle; **Play** lets it run again. While paused, the **Cone cycle** slider is in charge: drag it to any moment of the cycle.

## Good to know
The animation steps 2° at a time, about 6 seconds per cycle, so you can follow the waves move. Dragging the cycle slider pauses it automatically.
""")
related("field:play", "field:phase", "field:show", "field:sweep")


add("sim:gpu", "Run the solver's heavy step on an NVIDIA graphics card: often 5-100x faster, same accuracy.", """
## What it does
Every frequency group of a simulation needs one big sparse factorisation (a way of preparing the huge equation
system so it can be solved quickly). With the GPU switch on, that step runs on the NVIDIA card using NVIDIA's cuDSS
solver; the rest (assembling the equations, the iterative refinement at each frequency, the far field) stays on
the processor. Everything is computed in full double precision, so the results are the same as on the CPU.

## How much faster
On the para-flex sub example (23,000 unknowns) one factorisation takes about 35 s on the CPU and 0.3 s on an
RTX 4070 Ti; the whole run drops from about 63 s to about 19 s (meshing and saving don't change). The bigger the
mesh, the bigger the gain.

## What you need
- An NVIDIA graphics card (GeForce RTX or similar) with an up-to-date driver.
- The "NVIDIA GPU acceleration" option in the SimCaste installer (ticked by default). It contains NVIDIA's CUDA
  and cuDSS libraries, about 1 GB; on a computer without an NVIDIA card you can untick it to save the space.

## Good to know
- If the card runs out of memory on a very large mesh, SimCaste finishes the run on the CPU automatically and
  says so in the console.
- macOS and computers without an NVIDIA card simply use the CPU for the 3D FEM solver.
- The switch is for the 3D FEM solver. The [[eng:fdtd|transient solver]] always uses the GPU when one is usable: an
  NVIDIA card (about 10x faster than all CPU cores together) or an Apple Silicon Mac's own GPU (about 3-4x faster
  than its CPU cores), and the CPU otherwise.
""")
