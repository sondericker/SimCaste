"""Help pages for the speaker role (sub / full range / mid-bass / midrange / top), the metrics that follow from it,
the acoustic-load graph, and the three workspaces (Design, Simulation, Analysis) with run management in Analysis.
Loaded last, so these pages replace older wording about "Simulate ▸ Analyze results"."""
from ..explain_kb import _t
from . import add, related

_t("setup:role", "Speaker role", "What the speaker is for: subwoofer, full range, mid-bass, midrange or top.")
_t("graph:load", "Acoustic load on the cone", "How hard the air pushes back on the cone, and how much of that "
   "becomes sound (dB relative to a large piston).")
_t("metric:f3_hi", "High −3 dB", "Where the top of the speaker's band has dropped 3 dB.")
_t("metric:coverage", "Coverage angle", "How wide the sound spreads before it is 6 dB quieter than straight ahead.")
_t("metric:di_avg", "Directivity index (average)", "How much the speaker focuses sound forward, averaged over its band.")
_t("metric:max_spl_band", "Max SPL in band", "The loudest level the speaker can play at every frequency of its band.")
_t("metric:max_spl_low_edge", "Max SPL at low edge", "How loud the speaker can play at the bottom of its band.")
_t("panel:analysis", "Analysis", "The results of your simulations: graphs, comparisons between runs, and the runs "
   "themselves.")

add("setup:role", "What this speaker is for. It picks the key metrics, the graphs and the default frequency range.", """
## What it is
The band of frequencies the speaker is meant to cover:

- **Subwoofer**: deep bass only, below about 120 Hz, used with other speakers above it.
- **Full range**: the whole audible range in one cabinet (bookshelf, tower, monitor, or one full-range driver).
- **Woofer / mid-bass**: bass up to the lower midrange: the woofer section of a 2- or 3-way, or a mid-bass horn.
- **Midrange**: the middle of the range (about 200 Hz to 3–5 kHz), between a woofer and a tweeter.
- **Top**: the high frequencies, a tweeter or compression driver, often on a horn.

The role describes the **band**, not the construction. A horn-loaded pair of woofers is a sub or a mid-bass, not a
top, even though it is a horn.

## Automatic or chosen
**Automatic** works it out from the design: a woofer and a tweeter together is full range; only tweeters or
compression drivers is a top; a low-pass at 200 Hz or less makes a sub; a high-pass at 250 Hz or more makes a
midrange; band-pass boxes and big, low-resonance woofers are subs. The reason is shown next to the suggestion. Pick
a role yourself whenever the guess is wrong.

## The band
**Band from** and **Band to** pin the edges of the band the speaker covers. Left at their lowest value they come
from the crossover or the filters (or stay open). Sensitivity, ripple, coverage and max SPL are measured inside
this band.

## What it changes in Analysis
- **Subwoofer**: F3, F6 and F10 (how deep it goes), max SPL in the band, group delay at F3. Graphs that only
  make sense for a full speaker in a room (spinorama, early reflections, beamwidth, energy-time curve) are hidden;
  polar plots stay, for cardioid and end-fire sub arrays.
- **Full range**: both −3 dB band edges, ripple, coverage angle, directivity index, and every graph including the
  CTA-2034 spinorama.
- **Mid-bass, midrange, top**: both −3 dB band edges, coverage angle horizontal and vertical, directivity index,
  max SPL in the band (and at its low edge for midranges and tops). The spinorama is hidden: it describes a whole
  speaker, not one section of it.

The PDF report and the frequency range suggested for a new run follow the role too.
""")
related("setup:role", "metric:f3", "metric:f3_hi", "metric:coverage", "graph:beam", "graph:spin", "graph:load")

add("metric:f3_hi", "The upper band edge: where the response has fallen 3 dB above the band.", """
## What it is
The frequency above the band where the on-axis response is 3 dB below its average level in the band. With a
low-pass filter this is close to the filter frequency; without one it is where the driver itself runs out.

## How to read it
A "> 300 Hz" style value means the response was still within 3 dB at the top of the simulated range: simulate
higher to find the real edge.
""")
add("metric:coverage", "The −6 dB beamwidth, median over the usable band: how wide the sound spreads.", """
## What it is
At each frequency, the full angle (left plus right, or up plus down) where the response is still within 6 dB of
on-axis. The card shows the median over the usable band (between the −3 dB points) and the spread from the 10th
to the 90th percentile.

## How to read it
- 360° means no pattern control: the speaker radiates all round, as every speaker does at low frequencies.
- A horn top quoted as "90 × 40" should show about 90° horizontal and 40° vertical, and a narrow spread means the
  horn holds its pattern well across the band.
- Woofers narrow (beam) as the frequency rises. Where a woofer's coverage is much narrower than the tweeter's at
  the crossover, the off-axis sound has a hole.

See [[graph:beam]] for the curve.
""")
add("metric:di_avg", "Directivity index averaged over the band: 0 dB is all round, higher is more forward.", """
## What it is
The on-axis level minus the level averaged over all directions, averaged over the usable band, with its lowest and
highest values. 3 dB is a speaker that sends sound into a half space, 6 dB a quarter space, 10 dB and up a
directive horn.

## Why you should care
A steady DI across the band means the sound in a room keeps the same balance as on-axis. A DI that jumps at the
crossover changes the tone of the reflections. See [[graph:di]].
""")
add("metric:max_spl_band", "The level the speaker reaches at every frequency of its band before a limit is hit.", """
## What it is
The lowest value of the maximum-SPL curve inside the usable band: excursion, power handling and port air speed
are all checked, and the first one to run out sets the limit at each frequency. The card shows where in the band
that weakest point is.

## Why you should care
The peak of the max-SPL curve flatters the speaker; this number is what it can really do across its whole band.
See [[graph:maxspl]].
""")
add("metric:max_spl_low_edge", "Max SPL at the bottom of the band: where a mid or top usually runs out first.", """
## What it is
The maximum-SPL curve read at the lower −3 dB point. Midranges and tops are usually limited at the bottom of their
band, where excursion (cones, domes) or power (compression drivers) runs out.

## Why you should care
If it is much lower than the max SPL of the woofer at the crossover, move the crossover up or use a steeper
high-pass.
""")

add("graph:load", "The air's push-back on each cone, in dB relative to a large piston: how well it is loaded.", """
## What it is
The acoustic impedance the cone works against, front and back together, in dB relative to ρc·Sd² (the radiation
resistance of one side of a large piston, the 0 dB line). Two curves per driver:

- **R** (resistance, solid): the part of the load that turns into sound and box losses. The sound power is
  R × (cone speed)², so **+3 dB of R means +3 dB of output** for the same cone motion.
- **|X|** (reactance, dashed): air that moves with the cone (mass) or is squeezed in a closed box (spring). It
  stores energy and gives it back, without making sound.

With more than one cone, the solid curves include the push of the other cones as they are actually driven (two
woofers into one horn throat help each other); the dotted "alone" curve is the cone on its own.

## How to read it
- A cone in a plain box: R is far below 0 dB at low frequencies (a small cone barely grips the air) and rises
  about 6 dB per octave toward 0 dB as the cone gets large compared with the wavelength.
- A horn: R rises to near 0 dB well below where a bare cone would, from about the horn's cut-off frequency up.
  That is the whole point of horn loading. Ripples in R show reflections from the horn mouth.
- Sharp peaks in R and |X| come from the box, port or line resonances, not from radiation.

## Why you should care
It shows whether a horn or a coupled-cavity design really loads the driver across the band you want, and where it
stops: below that frequency the output drops and the excursion rises.
""")
related("graph:load", "graph:x", "graph:spl", "graph:z", "setup:role")

# ---------------------------------------------------------------- the three workspaces
add("panel:analysis", "Analysis: the graphs of your runs, comparisons, and the runs themselves (rename, delete).", """
## What it is
The third workspace, after Design and Simulation (Ctrl+4). Every finished run opens here.

## On the left
- **Runs**: click a run to show it. Tick other runs to overlay them on it, so you can see what a change did
  ("Show overlays as differences" on the right shows only the change). **Rename…** and **Delete…** act on the
  run that is shown; right-click any run for the same and for "Compare with all other runs".
- **Graphs**: the catalogue. Click one to show it in the selected tile. Only graphs that mean something for the
  speaker's [[setup:role|role]] are listed; greyed ones need data the run doesn't have (a full sphere, a port).

## In the middle and on the right
Up to four graph tiles (layout and presets at the top), display options, live drive and crossover changes, and
markers.
""")
related("panel:analysis", "sim:runs", "sim:results", "setup:role", "view:compare")
add("sim:results", "The Analysis workspace: graphs, comparisons, live drive and crossover, and the runs.", """
## Where it is
The **Analysis** button at the top right (Ctrl+4), or **Open in Analysis** on the Simulation page. It opens on
every finished run by itself. See [[panel:analysis]].
""")
add("sim:runs", "Every finished simulation, listed in Analysis: show, compare, rename or delete it there.", """
## What a run is
A finished simulation stored in the project, together with a snapshot of the design as it was when you ran it. Old
runs therefore stay meaningful after you change the design, which is what makes comparisons possible.

## Where they are
In the **Runs** list at the top left of [[panel:analysis|Analysis]]:
- **Click** a run to show it.
- **Tick** other runs to overlay them for comparison.
- **Rename…** gives it a meaningful name ("longer port", "Fine mesh").
- **Delete…** removes it and its stored results (this can't be undone once the project is saved).
- **Right-click** for "Compare with all other runs".

The Simulation page shows the latest run with a button that opens it in Analysis.

> Good habit: rename runs as you go. "Run 7" means nothing next week; "HTR 20 cm, Fine" does.
""")
add("act:analysis", "Analysis: graphs of the finished runs, comparisons, renaming and deleting runs (Ctrl+4).", """
## What it is
The third workspace. See [[panel:analysis]].
""")
add("act:simulate", "The Simulation workspace: frequencies, mesh, solver and Run, with the live console (Ctrl+3).", """
## What it is
Everything needed to run a simulation: the frequencies and mesh, the size and time estimate, Run (on the CPU or
the GPU) and the live console. Finished runs open in [[panel:analysis|Analysis]]. See [[panel:simulate]].
""")
add("view:run", "The runs of this project: click one to show it, tick others to compare, rename or delete them.", """
## What it is
The list of finished simulations. The run shown in every graph is in bold with a ▸. Tick other runs to overlay
them; right-click a run for more. See [[sim:runs]].
""")
add("view:compare", "Tick runs in the Runs list to overlay them on the shown run.", """
## What it is
Overlaid runs are drawn in other colours on every graph. Switch on "Show overlays as differences" to see only what
changed. See [[sim:runs]].
""")
add("view:layout", "How many graph tiles Analysis shows at once, and how they are arranged.")

# ---------------------------------------------------------------- the draggable pressure legend
_t("field:range", "Pressure colour range", "The colour legend next to a pressure view: drag it to change the range.")
add("field:range", "Drag a value on the legend to change the colour range; black is always zero pressure.", """
## What it is
The colour legend beside every animated pressure view (Design ▸ Show pressure, the 3D pressure field, box
resonances and Sound in motion). Black in the middle is zero pressure (air at rest), pink is compression, blue is
suction. The colours span −R to +R.

## How to use it
- **Drag a value**: grab any number on the bar and drag it. The value follows the mouse, so pulling the top label
  toward the middle narrows the range and the weak pressures elsewhere in the speaker become visible; pushing it
  outward widens the range.
- **Mouse wheel** over the bar zooms the range in or out.
- **Double-click** or **Auto** goes back to the automatic range.
- Small triangles at the ends mean the strongest pressure is beyond the range: those places show in the end
  colours (saturated).

The range you set stays while you change the frequency, the cycle or the cut, so you can compare like for like.

## Why you should care
The pressure right at a cone or inside a small chamber is often 20-40 dB above the rest of the field. With the full
range the rest looks black; narrowing it shows the waves in the line, at the port and around the cabinet.
""")
related("field:range", "field:phase")
