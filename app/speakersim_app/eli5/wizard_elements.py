"""The design wizard's element list: drivers, radiators and ports with roles and panels, the ways and their
crossover, port lengths, radiator tunings, midrange chambers, placement by dragging."""
from ..explain_kb import T, _t
from . import add, related

NEW = [
    ("wiz:elements", "Drivers, radiators and ports", "Everything that goes in the box: each driver, passive radiator and port, what it plays and which panel it is on."),
    ("wiz:add_driver", "Add driver", "Pick a driver from the library, say what it plays (woofer, midrange, tweeter or radiator), its panel and what sits in front of it."),
    ("wiz:add_port", "Add port", "A round or slot port on any panel. Its length is worked out on the Enclosure step from the box tuning."),
    ("wiz:add_radiator", "Add radiator", "A passive radiator on any panel: a cone without a motor that tunes the box like a port."),
    ("wiz:roles", "What a driver plays", "Woofer, midrange, tweeter or passive radiator: it decides the crossover channel a driver is in."),
    ("wiz:ways", "Ways", "How many frequency bands the speaker splits the sound into: woofers, midranges and tweeters each play one."),
    ("wiz:port_length", "Port length", "How long each port is. Tuned ports share the length that tunes the box; a set length stays as you give it."),
    ("wiz:radiator_fb", "Radiator tuning", "The tuning of one passive radiator: it sets the mass added to its cone."),
    ("wiz:mid_chamber", "Midrange chamber", "The small sealed box a midrange gets inside the cabinet (by default), so the woofer's pressure can't move its cone."),
    ("wiz:placement", "Placement", "Where each driver and port sits on its panel: drag it in 3D, type its position, or let the wizard place it."),
    ("wiz:pf_size", "Para-flex size and locks", "Width, height, depth and the two tunings, each with a lock: what you lock stays, the rest follows."),
    ("wiz:box_locks", "Box locks", "Lock the box values that must stay (a side, the volume, a tuning, a line length); the unlocked ones follow."),
    ("wiz:drag", "Drag to place", "Press on a driver or port in the 3D view and drag it across its panel; drag anywhere else to turn the view."),
]
for key, title, plain in NEW:
    if key not in T:
        _t(key, title, plain, "", "")

PAGES = {
    "wiz:elements": ("Every driver, radiator and port in the design.", """
## In plain words
The list on the Drivers step is the whole speaker: every **driver** (with what it plays), every **passive radiator** and every **port**, each on a panel of the box. Add as many as you like with **Add driver…**, **Add port…** and **Add radiator…**; **Duplicate** copies one (handy for five identical tweeters), **Edit…** changes its model, role, panel or loading device, **Remove** takes it out.

## Fixed parts
Some enclosure types need certain parts: a transmission line, para-flex or bandpass box is built around its driver (and a bandpass around its port). Those show **(fixed)**: you can change their model and what is in front of them, not remove or move them. Extra midranges and tweeters go on any panel of those boxes.

## Sealed, ported or passive radiator
Those three are one family here: a box with a port is ported, a box with radiators is a passive-radiator box, a box with neither is sealed. Add or remove ports and radiators and the type follows.

## The predicted response
The graph beside the list shows the **Total** and one curve per element, each in its own color: what each driver's
cone, each port and each radiator contributes. Untick an element's check box above the graph to hide its curve (the
Total stays the sum of everything); tick **Total** off to look at the parts alone. Where a port and the cone are
out of phase, their curves can each be louder than the Total: that is the port taking over from the cone.
"""),
    "wiz:add_driver": ("Add any driver from the library, in any role, on any panel.", """
## What you choose
- **Driver**: from the library (search, filter, or add your own there).
- **Role**: woofer, midrange, tweeter or passive radiator. A compression driver can play the midrange or the treble. It decides which crossover channel the driver joins.
- **Loading device**: a horn, waveguide, slotted horn (a horn with a slotted phase plug in its throat), slotted cover or phase plug in front of it (not for radiators). A compression driver always gets a horn or waveguide.
- **Panel**: front, back, left, right, top or bottom.
- **How many**: several identical ones at once.

## Different drivers in one way
Each driver is its own entry, so five tweeters can be five models, each with its own waveguide or plug. The quick prediction sums them; the 3D simulation treats each one exactly where it is.
"""),
    "wiz:add_port": ("A round or slot port on any panel.", """
## What you choose
- **Shape**: a round tube or a slot (a rectangular duct). Turn a slot 90° to run it up and down.
- **Size**: the inside diameter, or the slot's width and height.
- **Panel**: any of the six.

## Its length
You don't set the tuning here. On the Enclosure step every port is **tuned** by default: all the tuned ports share the length that gives the box tuning you ask for. Untick **Tuned** for one port to give it a fixed length; the others then make up the rest of the tuning (and the checks say when they can't).

## Several ports
Two ports of the same area tune like one port of twice the area, so each can be shorter or smaller. The box grows deep enough for every tube, so ports on opposite panels both need their own depth.
"""),
    "wiz:add_radiator": ("A passive radiator on any panel: it tunes the box like a port.", """
## In plain words
A passive radiator looks like a woofer without a magnet. The air the woofer pushes into the box moves it, and at the box tuning it does the job a port does, without port noise and without a long tube inside the box.

## What you choose
- **Radiator**: the wizard starts with the library radiator closest in size to your woofer; **Choose from the library…** opens on the passive radiators.
- **Panel**: any of the six. Radiators often go on the back or the side.
- **How many**: several identical radiators at once.

## How much radiator
The radiators move more than the woofer near the tuning, so they need more cone area. The note under the list gives the **radiator cone area as a multiple of the woofers'**: aim for at least 1.5×. That is why a passive-radiator template can start with two radiators: one of the size closest to the woofer is too small on its own. You can remove one, or choose a larger one, and the note tells you where you stand.

## Its tuning
You don't set the tuning here: on the Enclosure step each radiator gets the mass added to its cone for the box tuning (see Radiator tuning).
"""),
    "wiz:roles": ("Woofer, midrange, tweeter or passive radiator.", """
## What the role does
The role decides the crossover channel. **Woofers** take the bass up to the first crossover point. **Midranges** play between the two crossover points of a 3-way, or from their high-pass up in a speaker without woofers. **Tweeters** take everything above the last point. **Passive radiators** have no channel at all: they are driven by the air in the box and tune it, like a port.

## Choosing
A 5 to 7 inch cone can be a woofer (2-way) or a midrange (3-way). A compression driver can be a midrange on a large horn or a tweeter. The wizard offers only the roles a driver can sensibly take.

## Midranges get their own chamber
Every midrange is built with a small sealed chamber behind it, inside the cabinet. Without it, the woofer's box pressure would push the midrange cone around.
"""),
    "wiz:ways": ("1, 2 or 3 way: how the sound is split between the drivers.", """
## In plain words
A **1-way** speaker plays everything from one kind of driver. A **2-way** splits the sound at one crossover point between woofers and tweeters (or midranges and tweeters). A **3-way** splits it twice: woofers below the first point, midranges between the two, tweeters above the second.

## The controls
- **Filter**: the slope of every crossover filter (Linkwitz-Riley 4th order is the usual choice: the two sides sum flat).
- **Crossover points**: one per pair of ways. **Suggest crossover** picks them from the drivers (above twice each driver's resonance, below where a cone starts to beam).
- **Levels**: midranges and tweeters are usually louder than woofers; **Match levels** trims them to the way below. **Invert** flips a way's polarity when the sum dips at a crossover.
- With **no woofer**, the lowest way gets a protective high-pass.

The Crossover page of the project gets these as its starting filters; you can change every part there.
"""),
    "wiz:port_length": ("Tuned automatically, or a length you set.", """
## Tuned
With **Tuned** ticked, a port's length comes from the **box tuning** on the Box tab. All tuned ports share one effective length, so together they tune the box to it. The slider shows the length that gives.

## A set length
Untick **Tuned** and set the length yourself, for example to fit a port tube you already have. The tuned ports then make up the difference. If the fixed ones already tune the box higher than asked, no length can bring it down: the check says so, and the tuning shown is the one the box really has.

## The box follows
A port must fit inside the box with some air at its inner end. When a port is too long for the depth, the box grows along it. Ports on opposite panels each need their own share of the depth. Bigger ports are longer for the same tuning, but keep the air quieter.
"""),
    "wiz:radiator_fb": ("Each passive radiator tuned on its own, or like the box.", """
## In plain words
A passive radiator is tuned by the mass on its cone: more mass, lower tuning. With **Box tuning** ticked it is tuned to the box tuning on the Box tab; untick it to give this radiator its own tuning. The line below shows the mass to add.

## When it can't
A radiator whose own moving mass already tunes the box below the target can't be tuned higher by adding mass: that is an error in the checks. Use a lighter radiator, a smaller box or a lower tuning. If the mass needed is more than the maker allows, the check warns too.

## Several radiators
Radiators share the box. Tuning them differently spreads their resonances, which can smooth the response at the cost of some output at the box tuning. The 3D simulation uses each radiator's own mass.
"""),
    "wiz:mid_chamber": ("The sealed box behind a midrange.", """
## Why
A midrange shares the cabinet with the woofer. Without a wall around its back, the woofer's pressure inside the box would push the midrange cone, and the midrange's back wave would leak out through the ports. So by default every midrange is built with its own small **sealed chamber** inside the cabinet, behind the driver.

## Or open to the main box
Pick **Chamber: Open to the main box** when you add or edit the midrange (or untick **Own sealed chamber** on the
Enclosure step) and it simply sits in the cabinet like a woofer, its back working into the same air. That saves the
chamber's room and suits a full-range driver in a small box, or a mid in a box of its own design. The checks then
remind you that the woofers' bass (and the port's) moves the mid's cone too: more excursion and intermodulation,
which the 3D and 1D solvers include. The quick prediction treats the mid as if it had the whole box to itself.

## Its size
**Automatic** sizes it for a Qtc of about 0.7 from the driver's data (clamped between about 0.6 and 15 liters). Untick it to set the volume yourself: bigger is lower and softer, smaller is tighter with a higher resonance.

## In the box
The chamber takes room inside the cabinet, so the box grows to keep the net volume for the woofer. It is drawn in the 3D view, simulated in 3D and in the box & line model, and stuffed like the rest of the box.
"""),
    "wiz:placement": ("Where each driver and port sits on its panel.", """
## Three ways to place
- **Drag** a driver or port across its panel in the 3D view.
- **Type** its position here: across and up, on the outside of the panel, from its left and bottom edges. On a side panel "across" runs from the back to the front; on the top and bottom "up" runs from the back to the front.
- **Auto**: the wizard places it, clear of everything on the same panel and of whatever reaches in from the other panels (magnets, port tubes, midrange chambers).

## Changing the panel
Pick another panel in the list. The part is then placed there automatically.

## Problems
Parts too close to an edge, overlapping on a panel, or running into each other inside the box are errors in the checks. Move one, or make the box bigger. **Place everything automatically** starts over.

## On an imported model
**Numbers** on the model are its holes: driver cut-outs, slots and other openings. **Letters** are its flat panels, outside and inside, at any angle. Each driver starts on the hole that fits it best.
- **On**: pick a number or a letter from the list. A check mark shows the holes that suit the driver.
- **Click to place**: press it, then click a number, a letter or any wall of the model. Click the same spot again to reach the wall behind it.
- **Drag** the driver along its wall, or type how far to shift it across and up.
- **Flip** makes it fire out of the other side of the wall.
- **Mounted** (STL models): in the wall, or behind it and firing through it. Behind is for slots, or a hole smaller than the cone.
- **Auto** finds the best free place again.
"""),
    "wiz:drag": ("Drag drivers and ports in the 3D view.", """
## How
Press on a driver (its pink ring, cone, dome or horn) or a port opening (a round port has a filled disc to grab), hold, and move the mouse: it slides across its own panel. Let go and the box is rebuilt with it there. Press anywhere else to turn the view as usual; the wheel zooms.

## What happens next
The position is checked like a typed one: too close to an edge, overlapping another part, or running into something inside the box is shown in the checks. The prediction updates, and the baffle step follows the box.

## Tips
Turn the view to see the side, top or back panels before dragging the parts on them. To put a part on another panel, change its panel on the Placement tab (or on the Drivers step). **Auto** on the Placement tab gives a part back to the wizard's layout.
"""),
    "wiz:pf_size": ("Lock what matters; the wizard fits the rest.", """
## Five values, five locks
A para-flex box has five values: **Width**, **Height**, **Depth**, **Low tuning** and **High tuning**. Each has a lock button beside its slider. A **locked** value stays put when something else changes; an **unlocked** one may change. You can still move a locked slider yourself.

A new design starts with both tunings locked and the sides unlocked: the tunings size the box.

## What moves when you change something
- **A side you move** is held at that size. The other unlocked sides grow or shrink together, keeping their shape, so the tunings stay where they are.
- **A tuning you move** changes the inside first. The fewest **folds** that reach it are used. The front column (the one the driver fires into) gets deeper to shorten the folds; with vertical folds the gaps at the dividers' ends open instead. The high tuning moves the driver panel. If that isn't enough, the unlocked sides change size.
- **All three sides locked:** the box keeps its size and only the inside changes.

## What the box can reach
With a side locked, the tuning sliders only go as far as the box allows. An unlocked tuning shows the value the box really gives. A locked tuning that the box can't reach is flagged in the checks: unlock a side or change the size. The size panel shows the real **Long line** and **Short line**.

## Examples
- Lock **Width** and **Height** (it has to fit a shelf) and move the low tuning: only the depth changes.
- Lock all three sides and move the tunings to see what that box can do.
- Lock the **Depth** and both tunings, and move the **Width**: the height follows.

With vertical folds there can be a jump between two fold counts. Tunings in between need a different size, so the slider snaps to the nearest one. **Reset the box to the recommendation** unlocks the sides again.
"""),
    "wiz:box_locks": ("Lock what must stay; the rest follows.", """
## Locks on every box
Every box value on the Box tab has a lock button beside its slider. A **locked** value stays put when you move something else; an **unlocked** one may change to make room. You can still move a locked slider yourself. With nothing locked the box behaves as before.

- **Sealed, ported, passive radiator:** Width, Height, Depth, Net volume and Box tuning.
- **Transmission line:** Width, Height, Depth, Line length and Line area.
- **4th-order bandpass:** Width, Height, Depth, Rear chamber and Front chamber.
- **Para-flex:** its own five locks (see *Para-flex size and locks*).

## What moves when you change something
The value you move and every locked value are held. The unlocked values change as little as they can: two free sides grow or shrink by the same factor, so the shape stays close to what it was. A value that the locks don't allow stops where the box can go and the slider snaps back to it; a lock is never broken to reach it.

## Box tuning
Locked (the default), the ports retune as the box changes: their length follows. Unlocked, the ports keep the length they have, so a bigger box tunes lower and a smaller one higher. Moving the tuning slider retunes the ports either way.

## Examples
- The speaker has to fit a shelf: lock **Height** and **Depth**, then move the **Net volume**. Only the width changes.
- Keep the volume while trying shapes: lock **Net volume** and move the **Width**. The height and depth follow.
- A transmission line for a fixed spot: lock **Height** and **Depth**, then move the **Line length**. The line gets more folds and narrower channels.

With sealed and ported boxes, the unlocked sliders only span what the locked values allow.
"""),
}
for key, (tip, body) in PAGES.items():
    add(key, tip, body)

related("wiz:elements", "wiz:add_driver", "wiz:add_port", "wiz:add_radiator", "wiz:roles", "wiz:ways")
related("wiz:add_radiator", "wiz:radiator_fb", "type:passive", "wiz:faces")
related("wiz:add_driver", "wiz:roles", "device:horn", "wiz:faces")
related("wiz:add_port", "wiz:port_length", "wiz:fb")
related("wiz:roles", "wiz:ways", "wiz:mid_chamber")
related("wiz:ways", "wiz:xo_freq", "wiz:xo_type", "wiz:tweeter_level_db", "xo:crossover")
related("wiz:port_length", "wiz:add_port", "wiz:fb")
related("wiz:radiator_fb", "type:passive", "wiz:fb")
related("wiz:mid_chamber", "wiz:roles")
related("wiz:placement", "wiz:drag", "wiz:faces")
related("wiz:drag", "wiz:placement")
related("wiz:box_locks", "wiz:dims", "wiz:volume", "wiz:fb", "wiz:line_length", "wiz:pf_size")
related("wiz:pf_size", "type:paraflex", "wiz:fb", "wiz:line_area_ratio", "wiz:folds")
