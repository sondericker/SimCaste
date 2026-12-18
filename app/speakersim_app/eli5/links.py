"""Cross-links and pictures for enclosure types, and fuller pages for the toolbar, project tree and
panels. Loaded last, so it can refine anything above."""
from . import DEEP, add, deep, img, related


def more(key, text):
    DEEP[key] = DEEP.get(key, "").rstrip() + "\n\n" + text.strip()


# ------------------------------------------------------------------ enclosure types
TYPES = {
    "type:sealed": (("concept_q_shapes", "Sealed boxes: the volume sets the Q and the shape of the bass."),
                    ("ex_sealed_10", "Example project: Sealed 10\"."), "sealed_10"),
    "type:ported": (("concept_helmholtz", "A port's air mass bounces on the box's air spring: deeper bass, steeper roll-off."),
                    ("ex_ported_12", "Example project: Ported 12\" subwoofer."), "ported_12"),
    "type:tl": (("concept_standing_wave", "A quarter-wave line: highest pressure at the closed end, fastest air at the mouth."),
                ("ex_tl_10", "Example project: Transmission line 10\"."), "tl_10"),
    "type:bandpass4": (("concept_enclosures", "In a bandpass box the driver is hidden; only the port speaks."),
                       ("ex_bandpass_12", "Example project: 4th-order bandpass 12\"."), "bandpass_12"),
    "type:paraflex": (("concept_paraflex", "The two paths of a para-flex, drawn from SimCaste's own geometry: the cone's front feeds the short HTR, its rear the long folded LTR, and both share one mouth."),
                      ("ex_paraflex_sub", "Example project: Para-flex sub (one of three para-flex examples)."), "paraflex_sub"),
}
for key, (concept, example, ex) in TYPES.items():
    img(key, concept, ("concept_enclosures", "The five box families as SimCaste builds them, side by side."), example)
    more(key, f"""
> **Try this:** open **File ▸ Example projects…** and load the "{ex}" project. It has a finished simulation, so you can explore its graphs and 3D pressure field at once, then change it and run again.
""")
    related(key, "guide:enclosures", "act:wizard", "act:examples", *[k for k in TYPES if k != key])

# ------------------------------------------------------------------ ELI5 itself
add("act:explain", "Opens the Help Center on whatever you last clicked (F1). Flashes when it has a page for it.", """
## What it does
Opens the **Help Center** (this window) on the thing you picked: a field, a graph, a button, a panel. Every page starts with plain words, then goes deeper: how to read it, examples, things to try, and links to related topics.

## How to use it
- **Click** something, then press **F1** or this button. The button flashes when what you clicked has a page.
- **F1** explains whatever has keyboard focus, or what's under the mouse.
- **Hover** over anything for a short one-line hint (a tooltip).
- **Help ▸ Help Center** opens the start page, with the theory pages and the glossary.
- **Help ▸ Quick start guide** opens the quick-start guide; **Help ▸ Welcome tour** replays the tour.
""")
related("act:explain", "guide:start", "guide:glossary", "guide:quickstart")

# ------------------------------------------------------------------ panels
deep("panel:viewport", """
## In plain words
The 3D view of your speaker: the box, the drivers (pink cones), the listening axis (pink arrow), probes and room boundaries. After a simulation, it can also show the air moving.

## Mouse
- **Left-drag**: orbit around the speaker.
- **Scroll**: zoom.
- **Right-drag** (or Shift+drag): pan.
- **Click**: pick a panel, driver or probe (and place things when a tool asks for a click).

## Keys
- **0 / 1 / 3 / 7**: iso, front, side and top views. **F**: fit to window.
- **X**: X-ray (see-through). **C**: section (cut in half, so you can click inside).
- **D**: add a driver. **M**: preview the mesh. **Esc**: cancel picking.

## After a run
Press **Show pressure** under the view to animate the pressure field (see [[field:show]]).
""")
related("panel:viewport", "act:iso", "act:xray", "act:section", "field:show", "act:add_driver")

deep("panel:tree", """
## In plain words
Everything in your project, as a list: the enclosure, the drivers, the listening axis, probes and every simulation run.

## How to use it
- **Click an item** to see and edit its details in the [[panel:properties|Properties]] panel (and to highlight it in 3D).
- **Click a run** to open it in Results.
- **Right-click a run** for: Open in Results, Compare with all other runs, Rename… and Delete….

## The items
[[item:enclosure]] · [[item:driver]] · [[item:axis]] · [[item:probes]] · [[item:run]]

The simulation settings (frequencies, mesh) are on the [[panel:simulate|Simulation page]].
""")
related("panel:tree", "panel:properties", "item:run", "setup:enclosure")

deep("panel:properties", """
## In plain words
The details of whatever you selected in the Project tree (or clicked in 3D), shown in your units and editable.

## What you'll find
- **Enclosure**: inside and outside dimensions, wall thickness, net volume, port length and tuning (wizard boxes); file, units and orientation (imports).
- **Driver**: its label, the driver model, and which way it fires (with presets, or a custom direction picked from a face).
- **Axis, probes**: positions and directions.

Every field has its own help page: click it and press F1.
""")
related("panel:properties", "panel:tree", "setup:simulation")

deep("panel:log", """
## In plain words
SimCaste's diary: what it is doing and what happened. Progress of simulations, finished runs, warnings and errors.

## When to look here
- A simulation finished but something looks odd: the log lists mesh size, solve times and any warnings.
- Something didn't happen when you clicked: the reason is usually written here.
""")
related("panel:log", "act:run", "setup:preflight")

deep("panel:analysis", """
## In plain words
Where the results live: tiles of graphs, with tools on every graph, and live drive and crossover controls on the right.

## The parts
- **Left**: the [[view:run|Run]] selector, [[view:compare|Compare with]] and the list of all graphs.
- **Top**: [[view:layout|Layout]] (how many tiles) and [[view:preset|Preset]] (ready-made sets).
- **Center**: the graph tiles. Click one to select it; choose its graph from the list or its own drop-down.
- **Right**: Display options ([[view:smoothing]], [[view:normalize]], [[view:range]], [[view:contrib]], [[view:diff]]), [[drive:voltage|Drive & crossover]] per driver, and [[view:markers|Markers]].

## Everything is instant
Changing display options, drive levels, delays, polarity or filters never needs a new simulation.

New here? Read [[guide:reading]].
""")
related("panel:analysis", "guide:reading", "view:preset", "view:layout", "drive:voltage")

deep("panel:catalog", """
## In plain words
The list of every graph type, grouped by topic. Click one to show it in the selected tile (the one with the pink frame).

## The groups
Summary · Frequency response · Directivity · Electrical · Mechanical · Ports & lines · Limits · Time domain · 3D field.

## Greyed out?
Some graphs need extra data: port probes, line probes, interior probes or the far-field sphere. See [[view:graph_select]].

Every graph has its own page here: select it and press F1, or browse **Graphs** in this window.
""")
related("panel:catalog", "view:graph_select", "guide:reading")

deep("panel:driver_table", """
## In plain words
All drivers in the library, one per row, with the numbers that matter most for choosing one.

## The columns
- **Maker, Model**: who makes it and what it is called.
- **Size**: nominal frame size.
- **Fs, Qts, Vas**: the three key bass numbers (resonance, damping, springiness). See [[guide:drivers]].
- **Sd**: cone area. **Xmax**: clean cone travel. **Power**: thermal rating.
- **Data**: datasheet (verified), unverified or placeholder, plus "mine" for drivers you added.

## Tips
- Click a column header to sort, for example by Fs to find the deepest drivers, or by Xmax for the most output.
- Low Qts (under 0.4) drivers suit ported, line and para-flex boxes; higher Qts suit sealed boxes.
""")
related("panel:driver_table", "panel:driver_library", "param:Fs_Hz", "param:Qts", "param:Vas_L", "param:Xmax_mm")

# ------------------------------------------------------------------ project tree items
for key, body, rel in (
    ("item:enclosure", """
## What you can do
- See the box's inside and outside sizes, net volume and (for ported designs) port length and tuning.
- For imported CAD: reopen [[act:orient|Units & orientation]] if the model is the wrong size or the wrong way round.
""", ("setup:enclosure", "act:wizard", "act:import", "act:orient")),
    ("item:driver", """
## What you can do
- Change the driver model (swap a 10" for a 12" in the same place).
- Rename it (its label, such as "Woofer").
- Change which way it fires.
- Its **drive** settings (level, delay, polarity, filters) are in Results, because changing them needs no new simulation.
""", ("setup:drivers", "act:add_driver", "drive:voltage", "panel:driver_library")),
    ("item:notes", """
## What you can do
Click **Add design notes** and write what the speaker is for: the goal ("flat to 40 Hz in a small room", "loud and clean for a garage band"), the room it goes in, size and weight limits, the budget, materials, or anything you tried and why you changed it. The notes save with the project, can be undone like any other edit (Ctrl+Z), and appear on an **About this design** page near the front of the PDF report, so anyone reading the report knows what you were aiming for. The first line also shows in the project tree, so start with a short headline.
""", ("item:run", "act:save")),
    ("item:axis", """
## What you can do
Set it from a driver (it then follows the driver) or from a panel you pick. Every on-axis graph, polar and spinorama refers to it.
""", ("setup:axis", "graph:spl", "graph:polar_h")),
    ("item:probes", """
## What you can do
See and edit all probes: port and line-mouth discs (air speed), interior points (pressure) and traced lines (pressure and velocity maps). Wizard designs add the important ones automatically.
""", ("setup:probes", "act:port_probe", "act:point_probe", "act:line_probe")),
    ("item:mesh", """
## What you can do
Mesh settings are on the [[panel:simulate|Simulation page]]: [[mesh:quality]] (the top frequency follows the 3D FEM range automatically). **Design ▸ Preview mesh** shows the mesh in 3D.
""", ("mesh:quality", "mesh:f_max", "act:preview_mesh", "guide:fem")),
    ("item:sweep", """
## What you can do
On the [[panel:simulate|Simulation page]]: the [[sweep:range|frequency range]], [[sweep:density|density]], [[sweep:sphere|far-field sphere]], [[sweep:losses|wall losses]] and [[sim:snaps|3D field frequencies]].
""", ("setup:simulation", "sweep:range", "sweep:density")),
    ("item:run", """
## What you can do
- **Click** it to open it in Results.
- **Right-click** it for **Open in Results**, **Compare with all other runs**, **Rename…** (to remember what you changed, such as "port +5 cm") and **Delete…** (to keep the project file small).
""", ("view:run", "view:compare", "act:run")),
):
    more(key, body)
    related(key, *rel)

# ------------------------------------------------------------------ toolbar actions
for key, body, rel in (
    ("act:run", """
## Before it starts
A [[setup:preflight|preflight check]] lists anything missing or doubtful. Red items must be fixed; yellow ones are warnings.

## What happens
Geometry → mesh → solve at every frequency → store. See [[guide:theory]]. Run it from the [[panel:simulate|Simulation page]], which shows the progress and the time left.

@img concept_pipeline | The stages of a run.
""", ("guide:theory", "setup:preflight", "act:cancel", "panel:simulate", "sim:progress")),
    ("act:xray", "## Tip\nCombine with the side view to see folded lines from the side.", ("act:section", "act:side", "panel:viewport")),
    ("act:section", "## Tip\nUse it before placing interior probes or tracing a line, so you can click on the inside walls.", ("act:xray", "act:point_probe", "act:line_probe")),
    ("act:design", "## Also here\nThe Setup checklist, Project tree, Properties and, after a run, the animated pressure field.", ("act:analysis", "panel:viewport", "setup:enclosure")),
    ("act:analysis", "## New here?\nRead [[guide:reading]] for a tour of the graphs.", ("act:design", "panel:analysis", "guide:reading")),
    ("act:new", "## Then\nUse the [[act:wizard|design wizard]] or [[act:import|import CAD]] to create the enclosure.", ("act:wizard", "act:import", "act:open")),
    ("act:open", "## Tip\nRecently used projects are under **File ▸ Open recent**. Example projects are under **File ▸ Example projects…**.", ("act:save", "act:examples")),
    ("act:save", "## Tip\nRuns are saved inside the project, so a project with many runs can get large. Delete runs you no longer need.", ("act:open", "item:run")),
    ("act:iso", "## Other views\n[[act:front]] · [[act:side]] · [[act:top]] · [[act:fit]]", ("act:front", "act:side", "act:top", "panel:viewport")),
    ("act:front", "## Tip\nThe best view for checking driver and port positions on the baffle.", ("act:iso", "act:side", "act:top")),
    ("act:top", "## Tip\nUseful for checking that drivers and probes are centered left-right.", ("act:iso", "act:front", "act:side")),
    ("act:side", "## Tip\nThe pressure field's side section is seen best from here.", ("act:section", "field:mode", "act:iso")),
    ("act:fit", "## Tip\nPress it whenever you lose the model after zooming or panning.", ("panel:viewport", "act:iso")),
    ("act:cancel", "## Tip\nCancelling is safe: your design is untouched. If runs take too long, choose a coarser 3D FEM mesh, a lower 3D FEM limit or a faster solver.", ("act:run", "mesh:quality")),
):
    more(key, body)
    related(key, *rel)

# ------------------------------------------------------------------ probes, import, report (fuller pages)
for key, body, rel in (
    ("act:port_probe", """
## How to use it
1. Press **Mark a port opening** in the Setup tab (Ports & probes).
2. Click on the rim or inside of a port or line mouth in the 3D view. Use [[act:section|Section]] if it is hidden.
3. SimCaste places a disc probe a little inside the opening, where the air flows evenly.

## What you get
[[graph:port_v|Port air velocity]], [[graph:port_mach|Port Mach number]], [[graph:port_cone|Port vs total output]], port contributions on the SPL graph, and the port limit in [[graph:maxspl|Maximum SPL]].

## Good to know
Wizard designs add port probes automatically. Imported CAD needs one per opening.
""", ("setup:probes", "graph:port_v", "act:point_probe", "act:line_probe")),
    ("act:point_probe", """
## How to use it
1. Turn on [[act:section|Section]] so you can see inside.
2. Press **Interior probe**, then click on an inside wall. The probe sits about 5 cm into the air from that spot.

## What you get
The [[graph:interior|Interior pressure]] graph: the SPL at that point inside the box at every frequency.

## Where to put probes
- At the closed end of a line (where pressure is highest at the line's resonances).
- In a corner of a large box (where all box modes have a pressure maximum).
- Either side of a slot or partition, to compare chambers.
""", ("setup:probes", "graph:interior", "act:section")),
    ("act:line_probe", """
## How to use it
1. Turn on [[act:section|Section]] and choose the side view.
2. Press **Trace a line…** and click points along the channel, from the closed end to the mouth. Each click snaps to the middle of the channel, and the path is drawn live.
3. Press **Finish line** or Enter.

## What you get
The [[graph:line_p|Line pressure map]] and [[graph:line_u|Line velocity map]]: standing waves along the whole path, at every frequency.

@img concept_standing_wave | What the line maps reveal: pressure and air speed along a quarter-wave line.
""", ("setup:probes", "graph:line_p", "graph:line_u", "type:tl")),
    ("act:report", """
## What's inside
The project summary (enclosure, drivers, settings), the key metrics, and the main graphs (SPL, impedance, excursion, port velocity, maximum SPL and more) for the selected run, at the current drive and display settings.

## Tip
Set the drive level, filters and placement you care about before exporting. The report shows exactly what the graphs show.
""", ("graph:dashboard", "view:graph_menu", "item:run")),
    ("act:orient", """
## Why it matters
- **Units**: a model drawn in inches but read as millimeters is 25.4 times too small, and every resonance moves by the same factor.
- **Orientation**: SimCaste needs to know which way is UP (for the floor and placement) and which way is FRONT (for the listening axis).

## How to check
After setting them, look at the Properties of the enclosure: are the outside sizes what you designed? Does the front view show the baffle?
""", ("act:import", "setup:enclosure", "view:units")),
    ("act:preview_mesh", """
## What to look for
- **Small features** (thin slots, port flares, narrow gaps) should have several elements across them.
- **Element count and estimated time**: if the solve would take too long, lower the [[mesh:quality|quality]] or the [[mesh:f_max|top frequency]].

@img concept_fem_mesh | A mesh: the air cut into small pieces.
""", ("mesh:quality", "mesh:f_max", "guide:fem")),
    ("act:examples", """
## The examples
Sealed 10", ported 12", slot-ported 15", transmission line 10", 4th-order bandpass 12", and three para-flex designs (sub, mid, top). Each has a finished simulation, so every graph and the 3D pressure field work immediately.

## Tip
Open an example, change one thing (a port length, the driver, the placement), run again, and compare the two runs. It's the fastest way to learn.
""", ("type:sealed", "type:ported", "type:tl", "type:bandpass4", "type:paraflex")),
    ("act:import", """
## Preparing your model
- Model the **air** spaces as empty, with solid walls around them (as you would build it).
- Include driver cut-outs. SimCaste centers drivers on them when you click inside a hole.
- STEP (or IGES) is exact and preferred; STL works and is repaired automatically.
""", ("act:orient", "setup:enclosure", "act:add_driver")),
    ("act:library", "## See also\nThe [[panel:driver_library]] page explains every part of the library window.", ("panel:driver_library", "guide:drivers")),
):
    more(key, body)
    related(key, *rel)

img("type:paraflex", ("field", "The simulated pressure inside and around a para-flex at one frequency."))
PF = ("concept_paraflex", "Para-flex variants as SimCaste builds them: horizontal shelves, vertical serpentine, and flipped (fires up).")
for k in ("wiz:pf_fold", "wiz:pf_orientation", "wiz:f_htr"):
    img(k, PF)

# ------------------------------------------------------------------ build plans export
from ..explain_kb import T as _T, _t as _tt  # noqa: E402
if "act:plans" not in _T:
    _tt("act:plans", "Export build plans",
        "A PDF a carpenter can build from: a cut list, dimensioned drawings of the finished box, an exploded view, "
        "and one dimensioned drawing for every panel you have to cut.", "", "")
add("act:plans", "PDF to build it: cut list, dimensioned enclosure and exploded drawings, one drawing per panel.", """
## In plain words
Design it, simulate it, analyze it, then **build it**. File ▸ **Export build plans (PDF)…** turns your design into drawings a carpenter can cut from.

## What's in the PDF
- **Cover and cut list**: every part with a letter, quantity, length, width and thickness, plus what is on it (driver cut-out, port hole, opening). Identical boards are listed once with their quantity, for example "Side ×2".
- **Port tubes** for round ports: inside and outside diameter and length.
- **Assembled box**: front, side (cut through the middle) and top views with the overall sizes, the driver and port holes dimensioned from the outside edges, and a 3D view.
- **Internal layout** (lines, bandpass, para-flex, slot ports): where each internal panel goes, measured from the inside faces.
- **Exploded view**: every part pulled apart and labeled.
- **One page per panel**: a dimensioned drawing with every hole and opening located from the edges, and which edge is the front.

@img plans_assembled | The assembled-box page of a para-flex: front, side cut, top and a 3D view.

@img plans_panel | A panel page: the para-flex enclosure's driver mounting panel, with the cut-out located from the left and front edges.

## How the box goes together
Plain butt joints: the **sides** are full height and depth; **top and bottom** fit between the sides; **front and back** fit between the sides and between top and bottom. Internal panels fit between the inside faces. Built this way, the air inside matches the simulation.

## What it leaves out (on purpose)
- **Driver screw holes**: mark them from your actual driver.
- **A hole for the speaker wire**: the simulation has no such hole, and it is easy to add where your terminal goes.
- Damping material, bracing and feet.

## Check before cutting
The driver cut-out comes from the driver's datasheet when the library has it. If not, the plan uses the cone diameter and says so in **Check before cutting**: measure your driver first.

## Units
The plans use the units chosen in the status bar: inches to the nearest 1/16" (with millimeters in the cut list) on US Letter paper, or millimeters on A4.

## Horns
Every driver with a horn ([[device:horn]]) adds three things, for wizard boxes and imported CAD alike:
- **Section**: the horn cut through its axis with the throat, mouth, outside diameter and depth, and a table of the inside diameter every few millimeters.
- **Disc stack**: rings cut from boards (3/4" or 18 mm), glued from the baffle up. Each ring's hole is listed at its back face (small) and front face (large): cut the small hole, then shape the bevel to the line.
- **Template 1:1**: the half section at true size, spread over as many sheets as it needs. Print at **100 %**, check the scale bar, trim the sheets on their frames and butt them together; the labeled crosses check the alignment. Use it to check a turned horn or to make a router or lathe gauge.

The whole profile at 1 mm steps is saved as a CSV next to the PDF, for a CNC lathe or a revolve in CAD.

## Good to know
Box plans are made for boxes from the **design wizard**. Imported CAD can't be split into boards automatically, so its plans hold only the horns.
""")
related("act:plans", "act:report", "act:wizard", "device:horn", "panel:driver_library", "param:cutout_diameter_mm",
        "view:units")
img("act:plans")
