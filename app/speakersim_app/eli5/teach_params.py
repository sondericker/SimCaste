"""Driver parameters: every Thiele-Small and library field gets 'where you'll see it' and 'try this'
sections, diagrams, and links; the thin library-metadata pages are rewritten."""
from . import DEEP, deep, img, related


def more(key, text):
    DEEP[key] = DEEP.get(key, "").rstrip() + "\n\n" + text.strip()


MS = ("concept_mass_spring", "A driver is a mass (Mms) on a spring (Cms / Vas) with a damper (Rms), pushed by a motor (Bl). "
      "It moves most easily at Fs; Q sets how sharp that peak is.")
QS = ("concept_q_shapes", "Box Q shapes the bass: low Q is tight with an early roll-off, high Q gives a boomy hump.")
IMP = ("concept_impedance", "Where Re, Le and the resonances show up on an impedance curve.")
EXC = ("concept_excursion", "Cone travel against frequency, with the Xmax limit.")

# ------------------------------------------------------------------ the core T/S set
more("param:Fs_Hz", """
## Where you'll see it in SimCaste
- **Impedance graph**: in free air the single impedance peak sits at Fs. In a box the peak moves up (sealed) or splits in two around the tuning (ported).
- **Design wizard**: suggested box sizes and port tunings are all scaled from Fs.

> **Try this:** open the Driver library, duplicate a driver, lower its Fs by 20% (keep everything else), and run the same box with both. The lower-Fs version goes deeper, but only if Vas and Qts allow it.
""")
img("param:Fs_Hz", MS)
related("param:Fs_Hz", "param:Qts", "param:Vas_L", "param:Mms_g", "param:Cms_mm_per_N", "graph:z", "guide:drivers")

more("param:Re_ohm", """
## Where you'll see it in SimCaste
- **Impedance graph**: the curve never goes below Re. The flat floor at low frequencies (and the minimum between resonances) sits just above it.
- **Current and Power graphs**: the heat in the coil is current² × Re.
""")
img("param:Re_ohm", IMP)
related("param:Re_ohm", "param:Le_mH", "param:nominal_impedance_ohm", "param:Qes", "graph:z", "metric:zmin")

more("param:Le_mH", """
## Where you'll see it in SimCaste
- **Impedance graph**: the steady rise toward the right-hand side is Le at work.
- **Impedance locus (Nyquist)**: the curve bends upward at high frequency.
- **SPL**: a large Le rolls off the treble of a woofer, acting like a gentle built-in low-pass filter.
""")
img("param:Le_mH", IMP)
related("param:Le_mH", "param:Re_ohm", "graph:z", "graph:nyquist")

for k in ("param:Qms", "param:Qes"):
    more(k, """
## Where you'll see it in SimCaste
- **Impedance graph**: the height and sharpness of the resonance peaks. High Qms gives tall, narrow peaks.
- **Design wizard**: it is combined into Qts, which picks the box type.
""")
    img(k, MS)
related("param:Qms", "param:Qes", "param:Qts", "param:Rms_kg_s", "graph:z")
related("param:Qes", "param:Qms", "param:Qts", "param:Bl_Tm", "param:Re_ohm", "param:EBP")

more("param:Qts", """
@img concept_q_shapes | What different system Q values do to the bass of a sealed box.

## Where you'll see it in SimCaste
- **Design wizard**: the box-type cards rate how well each type suits the driver, mostly from Qts.
- **SPL graph**: a high-Qts driver in a small sealed box makes a hump just above the roll-off.

> **Try this:** in the wizard, choose a sealed box and drag the volume slider. The live prediction shows the bass changing from a hump (small box, high Qtc) to a gentle slope (large box, low Qtc).
""")
img("param:Qts", MS)
related("param:Qts", "param:Qes", "param:Qms", "param:EBP", "type:sealed", "type:ported", "guide:enclosures")

more("param:Vas_L", """
@img concept_q_shapes | Vb/Vas sets the sealed-box Q: small box → high Q (hump); big box → low Q (gentle).

## Where you'll see it in SimCaste
- **Design wizard**: recommended box volumes scale with Vas. Expect them to be roughly 0.5-2 × Vas for a ported box.

> **Try this:** compare two drivers with the same Fs and Qts but different Vas in the wizard. The larger-Vas driver asks for a much bigger box for the same response.
""")
related("param:Vas_L", "param:Cms_mm_per_N", "param:Sd_cm2", "wiz:volume", "param:Qts")

more("param:Sd_cm2", """
@img concept_polar | A bigger cone radiates more bass, but beams sooner at higher frequencies.

## Where you'll see it in SimCaste
- **3D view**: drivers are drawn and simulated as pistons with exactly this area.
- **Excursion**: for the same bass output, double Sd means half the excursion.
- **Directivity graphs**: bigger cones start to beam at lower frequencies.
""")
related("param:Sd_cm2", "param:Xmax_mm", "param:displacement_volume_L", "graph:x", "graph:beam")

more("param:Mms_g", """
## Where you'll see it in SimCaste
- **Sensitivity and efficiency**: heavier cones are less efficient above resonance.
- **Fs**: more mass lowers the resonance (Fs = 1 / (2π √(Mms·Cms))).
""")
img("param:Mms_g", MS)
related("param:Mms_g", "param:Mmd_g", "param:Fs_Hz", "param:Cms_mm_per_N", "metric:sensitivity")

more("param:Mmd_g", """
## Where you'll see it in SimCaste
SimCaste's FEM computes the air load on the cone itself, so it uses Mmd (the mass without air) and lets the simulation add the real air mass for your box. If the datasheet only gives Mms, SimCaste derives Mmd by subtracting the standard air load for a piston of area Sd (both sides).
""")
img("param:Mmd_g", MS)
related("param:Mmd_g", "param:Mms_g", "guide:theory")

more("param:Cms_mm_per_N", """
## Where you'll see it in SimCaste
Cms and Vas are the same information in different units: Vas = ρc²·Sd²·Cms. SimCaste converts between them, so changing one in the library updates the other.
""")
img("param:Cms_mm_per_N", MS)
related("param:Cms_mm_per_N", "param:Vas_L", "param:Fs_Hz", "param:Mms_g")

more("param:Bl_Tm", """
## Where you'll see it in SimCaste
- **Impedance graph**: a strong motor (high Bl) makes tall impedance peaks, because the moving coil generates a large back-voltage.
- **Qes**: Qes falls with Bl² (Qes = 2π·Fs·Mms·Re / Bl²).
""")
img("param:Bl_Tm", MS)
related("param:Bl_Tm", "param:Qes", "param:Re_ohm", "param:Xmax_mm", "graph:z")

deep("param:Rms_kg_s", """
## In plain words
The cone's suspension is not perfectly springy: some of the energy is lost as heat every time it flexes, and the air rubbing past adds a little drag. Rms measures that "friction". It is the damper in the mass-spring picture.

## What it is
The mechanical resistance, in newton-seconds per metre (= kg/s): the force opposing the cone per metre per second of velocity. It turns motion into heat in the surround, spider and cone material.

## How it relates to the other numbers
- **Qms = 2π · Fs · Mms / Rms**: a large Rms means a low Qms (well damped mechanically).
- Total damping combines mechanical (Rms) and electrical (Bl²/Re) damping into Qts.

## Typical values
- 1-3 kg/s: most hi-fi woofers.
- 3-6 kg/s: larger woofers, stiffer suspensions.
- Up to 10 or more: lossy suspensions and big subwoofers.

## Where you'll see it in SimCaste
- **Impedance graph**: Rms limits the height of the resonance peak. Less Rms means a taller, sharper peak.
- In most designs the electrical damping dominates, so changing Rms moves the SPL only slightly.

## Why you should care
It is a small player in the frequency response, but it matters for matching simulations to measured impedance, and it adds damping that works even when the amplifier's damping is weak (for example with a passive crossover in series).
""")
img("param:Rms_kg_s", MS)
related("param:Rms_kg_s", "param:Qms", "param:Mms_g", "param:Fs_Hz", "graph:z")

more("param:Xmax_mm", """
@img concept_excursion | Keep the excursion curve under the Xmax line at the levels you want.

## Where you'll see it in SimCaste
- **Cone excursion graph**: the horizontal Xmax line.
- **Maximum SPL and Maximum drive voltage**: the excursion limit.
- **Key metrics**: "Max excursion" and where it happens.

> **Try this:** raise the drive voltage in the Drive panel until the excursion curve touches the Xmax line. Read the SPL at that voltage: that is the clean maximum at that frequency.
""")
related("param:Xmax_mm", "param:Xmech_mm", "param:Sd_cm2", "graph:x", "graph:maxspl", "drive:hp")

deep("param:Xmech_mm", """
## In plain words
Xmax is where the cone stops moving **cleanly**; Xmech is where it stops moving **at all**, because something physically hits. Going past Xmax adds distortion. Going past Xmech breaks things.

## What it is
Xmech (also called Xlim or Xdamage) is the one-way excursion at which a part collides: the voice-coil former bottoms out on the back plate, the spider hits the frame, or the surround is stretched to its limit.

## Typical relation
Xmech is often **1.5-3 × Xmax**. Long-throw subwoofers sometimes have Xmech only a little above Xmax. If the datasheet gives no Xmech, assume that a little above Xmax is all you have.

## Where you'll see it in SimCaste
A stored datasheet value in the Driver library. The [[graph:x|excursion graph]] and the limits ([[graph:maxspl]]) use Xmax. Compare your peak excursion with Xmech yourself to see how much safety margin you have.

@img concept_excursion | Xmax is the clean limit; Xmech, higher up, is the damage limit.

## Why you should care
Hitting Xmech makes a loud clack, tears suspensions and breaks coil formers. It is a damage threshold, not a sound-quality threshold. Keep a margin: design so that even bass-heavy music stays below Xmax at the expected power, and use a [[drive:hp|high-pass filter]], which protects the cone below a ported box's tuning.
""")
related("param:Xmech_mm", "param:Xmax_mm", "graph:x", "drive:hp")

# ------------------------------------------------------------------ ratings and sizes
deep("param:nominal_impedance_ohm", """
## In plain words
The "headline" impedance printed on the driver and the amplifier's speaker terminals: 4 Ω, 8 Ω, sometimes 2 Ω or 16 Ω. It's a rounded label, not an exact value.

## What it is
A standard rating (IEC 60268-5): the real impedance should not fall more than 20% below the nominal value anywhere in the driver's working range. An "8 Ω" driver might have Re = 6 Ω and dip to about 6.5 Ω above resonance.

## How it relates
- **Re** (DC resistance) is usually 0.7-0.9 × nominal.
- The real impedance varies a lot with frequency: see [[graph:z]]. Its lowest point above resonance is [[metric:zmin|Zmin]].

## Where you'll see it in SimCaste
In the Driver library and on driver cards. SimCaste itself always uses the full impedance from Re, Le and the coupled box model, never the nominal value.

## Why you should care
- Amplifiers are rated for minimum loads (for example "stable to 4 Ω"). Two 8 Ω drivers in parallel make 4 Ω; in series, 16 Ω.
- At the same voltage, a 4 Ω driver draws twice the current (and power) of an 8 Ω one. That's why sensitivity "per 2.83 V" favours lower impedances.
""")
related("param:nominal_impedance_ohm", "param:Re_ohm", "metric:zmin", "graph:z", "param:sensitivity_dB")

more("param:power_aes_W", """
## Where you'll see it in SimCaste
- **Maximum SPL** and **Maximum drive voltage** use it as the thermal limit.
- **Electrical power graph**: compare the real power at your drive level against it.
""")
related("param:power_aes_W", "graph:maxspl", "graph:vmax", "graph:epower", "graph:current")

more("param:sensitivity_dB", """
@img concept_decibels | +3 dB of sensitivity = half the amplifier power for the same loudness.

## Where you'll see it in SimCaste
The datasheet value is for the driver on an infinite baffle. SimCaste's [[metric:sensitivity|sensitivity metric]] is the simulated value for your actual box, at 2.83 V and 1 m, averaged over the passband. It is often a little different, because of baffle size and box loading.
""")
related("param:sensitivity_dB", "metric:sensitivity", "param:nominal_impedance_ohm", "graph:eff")

deep("param:nominal_diameter_mm", """
## In plain words
The size the driver is sold as: "10-inch", "12-inch", "6.5-inch". It is the outer size of the frame, not the size of the moving cone.

## What it is
The nominal frame diameter in millimetres (or inches in the inch UI). A 12-inch woofer is about 300-310 mm across the frame.

## How it relates
- The cone's **effective** area [[param:Sd_cm2|Sd]] is what actually moves air. A 12-inch woofer has Sd around 480-530 cm², equivalent to a piston about 25 cm in diameter.
- The [[param:cutout_diameter_mm|cut-out diameter]] is the hole you saw in the baffle, smaller than the frame.

## Where you'll see it in SimCaste
- **Design wizard**: the size column of the driver picker.
- **Driver library**: a stored datasheet value. The simulation itself uses the cone area [[param:Sd_cm2|Sd]] for the piston, not this size.

## Why you should care
It is a rough guide only. Two "10-inch" drivers can have quite different Sd. Always compare Sd when comparing bass output.
""")
related("param:nominal_diameter_mm", "param:Sd_cm2", "param:cutout_diameter_mm", "param:mounting_depth_mm")

deep("param:cutout_diameter_mm", """
## In plain words
The size of the hole you cut in the baffle to mount the driver.

## What it is
The baffle cut-out diameter from the datasheet, in millimetres, for front mounting.

## Where you'll see it in SimCaste
- **Build plans** ([[act:plans]]): the driver hole on the panel drawings is cut to exactly this diameter. If it is missing, the plans fall back to the cone diameter and warn you to measure the driver first, so fill it in from the datasheet.
- **The simulation** doesn't use it: the simulated piston is sized from [[param:Sd_cm2|Sd]], and a solid frame ring seals around it.
- **Click-to-place**: when you click inside an existing hole of an imported model, SimCaste centres the driver on that hole.

## Why you should care
- Too small and the driver doesn't fit; too big and it won't seal.
- For flush mounting, rebate a recess the size of the frame and its thickness.
- Leave at least 15-20 mm of wood between the hole and the box edge for strength.
""")
related("param:cutout_diameter_mm", "param:nominal_diameter_mm", "param:mounting_depth_mm", "setup:drivers")

deep("param:mounting_depth_mm", """
## In plain words
How far the driver sticks into the box behind the baffle: from the mounting flange to the back of the magnet.

## What it is
The depth from the front mounting surface to the rearmost point, in millimetres.

## Where you'll see it in SimCaste
A stored datasheet value in the Driver library, for planning your build. SimCaste does **not** check it against your box: the simulation models the driver as a piston on the baffle, so check the clearance yourself, especially in folded designs where an inner wall sits close behind the driver.

## Why you should care
- The magnet needs space: put it less than about 1/3 of the magnet diameter from a wall and the airflow behind the cone is choked.
- A deep driver in a shallow box may need a spacer ring or a different layout.
""")
related("param:mounting_depth_mm", "param:displacement_volume_L", "param:cutout_diameter_mm", "setup:preflight")

deep("param:displacement_volume_L", """
## In plain words
The driver itself takes up space inside the box: its magnet, basket and the back of the cone. That space is no longer air, so the box has a little less "spring" than its inside dimensions suggest.

## What it is
The volume the driver occupies behind the baffle, in litres. Typical values are 0.3-1 L for 6-8-inch woofers, 2-4 L for 12-15-inch, and more for big subwoofers.

## Where you'll see it in SimCaste
A stored datasheet value. SimCaste's 3D model leaves the space behind the cone as air (the driver's body is not modelled as a solid), so the simulated box is the **net** air volume. When you build the box, **add** the displacement (and any bracing) to the inside volume so the real air volume matches the simulation.

## Why you should care
In a small box with a big driver, the displacement can be 5-10% of the volume, which is enough to raise the tuning and Q noticeably. Bracing and ports take volume too.
""")
related("param:displacement_volume_L", "wiz:volume", "param:mounting_depth_mm")

# ------------------------------------------------------------------ compression drivers
deep("param:throat_diameter_mm", """
## In plain words
Compression drivers (the motors behind horns) don't have an open cone. Their sound comes out of a small round hole, the **throat**. This is its diameter.

## What it is
The exit diameter of the compression driver, in millimetres. Common sizes are 25 mm (1"), 36 mm (1.4") and 51 mm (2").

## Where you'll see it in SimCaste
SimCaste models a compression driver as a pressure source at its throat. The throat must match the horn or waveguide it is placed on, or there will be a step that causes reflections.

## Why you should care
- Bigger throats handle more power and lower frequencies; smaller throats extend higher.
- A throat mismatch between driver and horn causes ripples in the response.
""")
related("param:throat_diameter_mm", "param:pwt_sensitivity_dB", "param:f_low_Hz", "param:f_high_Hz", "param:kind")

deep("param:pwt_sensitivity_dB", """
## In plain words
A way of measuring a compression driver without a horn: bolt it to a long, perfectly damped tube (a "plane-wave tube") and measure the sound inside. The result describes the driver itself, not the horn it will be used on.

## What it is
The SPL measured in a plane-wave tube of the throat's diameter, typically for 1 W, in dB. Values of 108-118 dB are typical.

## Where you'll see it in SimCaste
It is used to set the strength of the compression driver's pressure source at the throat. The horn shape (from your geometry) then decides how that becomes sound in the room.

## Why you should care
It lets you compare compression drivers fairly. The datasheet's "on horn" sensitivity mixes in the horn's gain.
""")
related("param:pwt_sensitivity_dB", "param:throat_diameter_mm", "param:kind")

deep("param:f_low_Hz", """
## In plain words
The lowest frequency the compression driver should be asked to play. Below it, the diaphragm moves too far and can be damaged.

## What it is
The datasheet's recommended minimum crossover frequency (or the low corner of its usable range), in Hz.

## Where you'll see it in SimCaste
- The compression-driver source rolls off below this frequency.
- Set your **high-pass** filter at or above it in the Drive panel, ideally an octave above for high power.

@img concept_crossover | A crossover sends low frequencies to the woofer and high frequencies to the compression driver.

## Why you should care
Compression drivers break from too much low-frequency energy long before they overheat. A steep high-pass (LR4 or more) at or above f low is essential.
""")
related("param:f_low_Hz", "param:f_high_Hz", "drive:hp", "param:kind")

deep("param:f_high_Hz", """
## In plain words
The highest frequency the compression driver reproduces usefully before its output falls away.

## What it is
The upper corner of the driver's usable range, in Hz (where its plane-wave-tube response has dropped noticeably).

## Where you'll see it in SimCaste
The compression-driver source rolls off above this frequency. It tells you whether a separate super-tweeter is needed.

## Why you should care
Large-format (2-inch) compression drivers often roll off around 10-14 kHz; 1-inch units reach 18-20 kHz. Choose the driver for the range it must cover.
""")
img("param:f_high_Hz", ("concept_crossover", "Crossover filters share the range between drivers."))
related("param:f_high_Hz", "param:f_low_Hz", "param:kind")

# ------------------------------------------------------------------ library metadata
deep("param:id", """
## In plain words
A unique short name for the driver inside SimCaste's library, like a file name. You never need to type it; it is how projects remember which driver they use.

## What it is
A text key (for example "generic-12-woofer" or "maker-model"). Each driver in the library has exactly one, and it never changes once set.

## Where you'll see it in SimCaste
- In the Project tree next to each driver ("Woofer · generic-12-woofer").
- In .ssim project files: each driver placement points at a library id.

## Why you should care
- If you open a project on a computer whose library lacks that driver, the preflight check reports an "Unknown driver model". Add the driver to that library (Import JSON or re-enter it) with the same id.
- **Duplicating** a driver gives the copy a new id ending in "-copy", so you can experiment without changing projects that use the original.
""")
related("param:id", "param:manufacturer", "param:model", "param:source", "panel:driver_table")

deep("param:manufacturer", """
## In plain words
Who makes the driver.

## What it is
The manufacturer's name, as printed on the datasheet. Placeholder drivers that are not real products are labelled as generic.

## Where you'll see it in SimCaste
- **Driver library**: the "All makers" filter, and the first column of the table.
- **Design wizard**: the driver picker.

## Why you should care
Use it to find drivers quickly, and to check which datasheet the T/S numbers came from (see [[param:source]]).
""")
related("param:manufacturer", "param:model", "param:source", "lib:filter_maker")

deep("param:model", """
## In plain words
The product name or part number of the driver, exactly as the manufacturer writes it.

## What it is
The model designation from the datasheet (for example "12W-ABC-4"). Together with the manufacturer it identifies the real product.

## Where you'll see it in SimCaste
In the driver library table, the wizard's driver picker, driver cards and the design report.

## Why you should care
Many drivers come in versions (4 Ω and 8 Ω, or revised suspensions) with different T/S numbers. Check that the model matches **exactly** the one you will buy.
""")
related("param:model", "param:manufacturer", "param:source", "param:nominal_impedance_ohm")

deep("param:kind", """
## In plain words
What sort of driver this is: subwoofer, woofer, midrange, full-range, tweeter or compression driver.

## What it is
A category used for filtering and for choosing how SimCaste models the driver:
- **Cone drivers** (subwoofer, woofer, midrange, full-range) are simulated as pistons with the full T/S model. Their back radiates into the enclosure.
- **Tweeters** (dome drivers) use the same T/S model, but their back is sealed inside the tweeter itself, so only the front radiates and the enclosure air doesn't load them.
- **Compression drivers** are simulated as a source at the throat ([[param:throat_diameter_mm|throat size]]). The horn's load on the throat comes from the solve, and the driver's own model is applied to it: its motor and chambers (T/S data plus the [[param:front_chamber_cm3|front chamber]]), a datasheet [[param:pwt_curve|plane-wave-tube curve]], or at least the [[param:pwt_sensitivity_dB|plane-wave-tube sensitivity]]. With the motor model you also get its impedance and excursion, and a passive crossover sees its real impedance.

## Where you'll see it in SimCaste
- The "All types" filter in the Driver library.
- The design wizard lists cone drivers and tweeters. Tweeters can be added to sealed and ported enclosures for a 2-way speaker.

## Why you should care
Use the right category so the right fields are shown and the right model is used.
""")
related("param:kind", "param:throat_diameter_mm", "lib:filter_type", "panel:driver_table")

deep("param:source", """
## In plain words
Where the numbers came from. SimCaste never invents driver data: every real driver must say which datasheet or measurement it was copied from.

## What it is
A reference: usually the datasheet's name and date, or a web link. You can open it with **Open datasheet** in the library. Placeholder drivers are clearly marked "generic" instead.

## Where you'll see it in SimCaste
- **Driver library**: the Source field, plus the "Any data" filter (real or generic).
- **Design report**: the drivers used and their data source.

## Why you should care
- A simulation is only as good as its driver data.
- Datasheets get revised and some list "nominal" values. If your results matter, measure your own drivers and record that as the source.
""")
related("param:source", "param:id", "lib:open_datasheet", "lib:import_pdf", "lib:filter_data")

more("param:EBP", """
## Where you'll see it in SimCaste
The design wizard's box-type cards use EBP together with Qts to rate each enclosure type for your driver.

> **Rule of thumb:** EBP below 50 suits sealed; 50-100 either; above 100 ported, line or para-flex.
""")
related("param:EBP", "param:Fs_Hz", "param:Qes", "param:Qts", "guide:enclosures")
