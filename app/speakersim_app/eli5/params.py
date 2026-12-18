"""Driver (Thiele-Small and datasheet) parameters."""
from . import add

add("param:Fs_Hz", "Where the bare driver resonates. Woofers 20-50 Hz, mids 50-150 Hz; it sets how low the enclosure can go.", """
## What it is
Fs is the free-air resonance: the frequency at which the cone bounces most easily when the driver hangs in open air with nothing behind it. The cone and everything attached to it is a mass, and the surround and spider are a spring. Every mass on a spring has one frequency it prefers, and that is Fs. Physically Fs = 1 / (2π·√(Mms·Cms)): heavier cones and softer suspensions resonate lower.

## How it shows up in the sound
Below Fs the spring dominates and the cone barely moves for a given push, so output falls away quickly. Above Fs the mass dominates and the cone behaves like a piston, which is where a woofer does its real work. In the impedance curve Fs is the big peak; in a box that peak moves up (sealed) or splits in two (ported).

## Typical values
- Subwoofers: 18-35 Hz
- Woofers for full-range boxes: 25-50 Hz
- Mid-bass / 6.5": 35-70 Hz
- Midranges: 60-200 Hz
- Tweeters: 500-1500 Hz

## Why you should care
Fs is your first filter when choosing a driver. A box can extend the bass somewhat below Fs (ported and quarter-wave designs do this deliberately), but a driver with Fs = 60 Hz will never make a 25 Hz subwoofer, however clever the box. For a ported box the tuning usually lands within about ±30 % of Fs; for a quarter-wave line, the line is tuned near Fs; for a para-flex the long line sits a little below Fs.

## When you can ignore it
For drivers used high above their resonance (a midrange crossed at 300 Hz with Fs = 80 Hz), Fs matters little beyond making sure you cross over at least an octave above it.

## Watch out for
Datasheet Fs values drift: new suspensions are stiffer and loosen after hours of playing (Fs can drop 10-20 %). Temperature changes it too. Fs alone says nothing about efficiency or box size; always read it together with Qts and Vas.
""")

add("param:Re_ohm", "DC resistance of the voice coil. Usually 70-85 % of nominal impedance (≈3.2 Ω for an '4 Ω' driver).", """
## What it is
Re is the plain electrical resistance of the voice-coil wire, measured with direct current (like a multimeter would). It is the floor of the impedance curve: the impedance never drops below Re, apart from tiny measurement effects.

## How it affects the design
- Every watt the amplifier sends is partly wasted heating Re. Lower Re for the same motor strength (Bl) means more control and efficiency: the figure of merit is Bl²/Re.
- Re sets Qes together with Bl and the moving mass, so it shapes how well damped the bass is.
- Re rises as the coil heats up (copper: about +0.4 % per °C). At high power a coil at 150 °C has ~50 % more resistance, which lowers output (power compression) and changes the tuning slightly.

## Typical values
- "8 Ω" drivers: Re ≈ 5.5-6.8 Ω
- "4 Ω" drivers: Re ≈ 2.8-3.4 Ω
- Car audio dual-coil subs: often 2 × 2 Ω or 2 × 4 Ω

## Why you should care
Re tells you what the amplifier really sees at its hardest: the impedance minimum just above the box resonance sits close to Re. An amplifier rated for 4 Ω loads may struggle with a "4 Ω" sub whose minimum dips to 3 Ω across several drivers in parallel.

## Watch out for
Wiring several drivers in parallel divides the impedance: two 4 Ω drivers in parallel are 2 Ω nominal, with Re near 1.6 Ω. Check your amplifier is stable there.
""")

add("param:Le_mH", "Voice-coil inductance: makes impedance rise with frequency. Big subs 1-3 mH; high Le softens the top end.", """
## What it is
The voice coil is a coil of wire around an iron pole piece, so it is also an inductor. Le measures that inductance. An inductor resists fast changes of current, so the driver's impedance climbs as frequency rises.

## How it shows up
- The impedance curve slopes upward above the bass region instead of staying flat.
- Less current flows at higher frequencies, so the response of long-throw woofers rolls off earlier than the piston theory predicts.
- It shifts phase, which matters when designing passive crossovers (a Zobel network is often added to flatten it).

## Typical values
- Tweeters: 0.02-0.1 mH
- 6.5" mid-woofers: 0.3-1 mH
- 12-18" subwoofers: 1-4 mH (long coils with lots of iron)

## Why you should care
For subwoofers used below 100-150 Hz, Le barely matters. For a woofer used up to 1-2 kHz, a high Le means the top end droops and the passive crossover needs compensation. Drivers with copper shorting rings or caps in the motor have low and stable Le, which also lowers distortion.

## Watch out for
Real voice coils are not ideal inductors: their inductance falls with frequency (eddy currents in the iron). With Le alone the impedance above about 1 kHz comes out too high, so the modeled response droops too early. Add [[param:L2_mH|L2]] and [[param:R2_ohm|R2]], best by [[param:vc_fit|fitting the coil to a measured impedance curve]].
""")

add("param:L2_mH", "The coil's second inductance: with R2, makes the inductance fall with frequency like a real coil.", """
## What it is
A real voice coil sits in an iron motor. At high frequencies eddy currents in the iron push the coil's magnetic field out, so its inductance falls as frequency rises. A single inductance [[param:Le_mH|Le]] can't show that. The semi-inductance model adds a branch in series: L2 in parallel with a resistor [[param:R2_ohm|R2]]. At low frequencies L2 adds to Le; at high frequencies R2 shorts it out and only Le is left.

## How it shows up
- The impedance curve above 1 kHz rises more slowly, as a measured one does.
- More current flows at high frequencies than with Le alone, so the modeled response of a woofer or mid holds up several dB higher at 3-5 kHz.

## Typical values
Datasheets rarely give L2. Typical fits: L2 from about the same as Le up to a few times it.

## Where to get it
Use [[param:vc_fit|Fit the coil to a ZMA]] in the driver library: it fits Le, L2 and R2 to the driver's measured impedance curve. Leave L2 and R2 empty to use Le alone.
""")

add("param:R2_ohm", "The coil's loss resistance: sets the frequency where L2 fades out.", """
## What it is
R2 is the resistor in parallel with [[param:L2_mH|L2]] in the semi-inductance voice-coil model. It stands for the eddy-current losses in the motor's iron. The branch L2 ∥ R2 acts like an inductance below the frequency R2 / (2π L2) and like a resistance above it.

## How it shows up
- A low R2 makes L2 fade out early: the impedance rises slowly.
- A high R2 keeps L2 working to higher frequencies: the impedance rises more like a plain inductor.
- R2 also adds a little to the resistance the amplifier sees at high frequencies.

## Typical values
From a few ohms to a few tens of ohms in fitted models of woofers and mids.

## Where to get it
Like L2, R2 is rarely on a datasheet. Fit both with [[param:vc_fit|Fit the coil to a ZMA]]. Leave both empty to use Le alone; SimCaste uses the L2/R2 branch only when both are given.
""")

add("param:vc_fit", "Le, L2 and R2 fitted to a measured impedance curve (ZMA), marked as fitted in the library.", """
## What it is
A datasheet gives one inductance [[param:Le_mH|Le]], usually measured at 1 kHz. A real coil's inductance falls with frequency, so with Le alone the modeled impedance above about 1 kHz is too high, the current too low, and the response droops several dB too early. The fit finds the Le, [[param:L2_mH|L2]] and [[param:R2_ohm|R2]] that make the model's impedance follow a measured curve.

## How to use it
1. Get the driver's impedance curve as a ZMA file (lines of Hz, ohms, phase). Makers and sellers often publish them with the FRD files; measurement tools export them too.
2. In the driver library, choose **Fit the coil to a ZMA…** and open the file.
3. The fit looks at the band from well above the resonance to 20 kHz. The graph shows the curve, the current coil and the fitted coil; the error is the RMS difference over the band.
4. **Use the fit** keeps it. For a built-in driver it is stored as your own version of it.

## What is kept
The fitted values are marked as fitted, with the curve's name and the error; the datasheet's values are kept too, so **Back to the datasheet coil** takes the fit off. Editing the coil values by hand makes them your own values instead.

## Watch out for
Fit only a curve of this driver, measured in free air or on a baffle. The other T/S parameters stay as they are; if the resonance peak doesn't match, check them first.
""")

add("param:Qms", "How lightly the suspension damps itself. 2-10 typical; higher = less mechanical loss, bouncier cone.", """
## What it is
Qms describes the mechanical damping of the suspension alone, as if the motor were disconnected: friction in the surround and spider, air drag, losses in the cone material. Q is a "sharpness" number: a high Q resonance rings for a long time like a bell, a low Q resonance dies away quickly like hitting a cushion.

## How it fits with the other Qs
The total damping Qts combines the mechanical (Qms) and the electrical (Qes) parts: 1/Qts = 1/Qms + 1/Qes. In most woofers the electrical damping dominates (Qes is much lower than Qms), so Qms has a smaller influence on Qts.

## Typical values
- Most woofers: 3-8
- Very lossy suspensions (some vintage or paper-surround drivers): 1.5-3
- High-excursion subs with stiff spiders: 4-12

## Why you should care
Qms shows up as the height of the impedance peak: high Qms = a tall, narrow peak. It matters most when the amplifier's damping is weak (tube amps, long thin cables, passive crossovers in series) because then the mechanical losses are the main damping left.

## When you can ignore it
With a solid-state amplifier driving the woofer directly, small differences in Qms (5 vs 7) are barely audible.

## Watch out for
Qms is one of the least repeatable datasheet numbers; it changes with break-in and temperature. Don't pick drivers on Qms alone.
""")

add("param:Qes", "Electrical damping from the motor. Lower = stronger motor control. 0.2-0.5 typical for woofers.", """
## What it is
When the cone moves, the coil moving through the magnet generates a voltage (back-EMF). The amplifier, acting nearly like a short circuit, lets current flow from that voltage, and that current brakes the cone. Qes measures how strong that electrical braking is. Strong magnets (high Bl) and low coil resistance give a low Qes: a very well controlled cone.

## How it shapes the design
- Qes dominates Qts in most woofers, so it largely sets which box type suits the driver.
- The ratio Fs/Qes (the EBP, efficiency bandwidth product) is a quick box-type guide: around 50 or below suits sealed boxes, around 100 or above suits ported boxes.

## Typical values
- Pro-audio / horn woofers with huge motors: 0.15-0.3
- Hi-fi woofers: 0.3-0.5
- Small full-range drivers: 0.4-0.9

## Why you should care
A low Qes driver is efficient and tightly controlled but has less "natural" bass in a small sealed box; it is happiest in a ported box, a horn or a quarter-wave design. A high Qes driver sounds full in a small sealed box but gets boomy in a vented one.

## Watch out for
Anything in series with the voice coil (cable resistance, an inductor in a passive crossover, an amplifier with a high output impedance) adds to Re and raises the effective Qes. A crossover inductor of 0.5 Ω can make a tight woofer noticeably boomier.
""")

add("param:Qts", "Overall damping. <0.3 ported/horn, 0.3-0.5 ported or sealed, >0.5 sealed or open baffle.", """
## What it is
Qts is the total damping of the driver at its resonance, combining the electrical braking of the motor (Qes) and the mechanical losses of the suspension (Qms): 1/Qts = 1/Qes + 1/Qms. It is the single most useful number for deciding which box a driver wants.

## The box-type rule of thumb
- Qts below about 0.3: strong motor, little natural bass. Best in ported boxes, horns, quarter-wave lines and para-flex designs, where the enclosure supplies the bass lift.
- 0.3 to 0.5: flexible. Works ported or sealed.
- 0.5 to 0.7: sealed boxes or infinite baffles.
- Above 0.7: open baffle, free-air car subs, or very large sealed boxes.

## How it relates to the box
In a sealed box the air spring raises both the resonance and the Q: Qtc = Qts·√(1 + Vas/Vb). Aiming for Qtc ≈ 0.707 gives the flattest (Butterworth) response; 0.5 is very tight and dry; 1.0 and above is peaky and boomy. The wizard uses this exact relation.

## Why you should care
Putting a driver in the "wrong" box type is the most common beginner mistake. A Qts = 0.25 pro woofer in a small sealed box sounds thin; a Qts = 0.6 driver in a ported box gives a one-note boom. The design wizard's "match" verdict is mostly about Qts and EBP.

## Watch out for
Qts measured on a fresh driver is often 10-15 % off after break-in. Series resistance (cables, crossover coils) raises it.
""")

add("param:Vas_L", "Air volume as stiff as the suspension. Big Vas = soft suspension = bigger enclosure needed for the same tuning.", """
## What it is
The suspension is a spring. Air trapped in a closed box is also a spring: the smaller the box, the stiffer. Vas is the volume of air whose springiness exactly equals the driver's suspension (for that driver's cone area). Vas = ρ·c²·Sd²·Cms, so it grows fast with cone size and with a soft suspension.

## How it drives box size
- Box volumes are always relative to Vas. A box much larger than Vas lets the driver's own spring dominate (the box barely changes anything). A box much smaller than Vas means the air spring dominates and pushes the resonance and Q up.
- Sealed box alignment: Vb = Vas / ((Qtc/Qts)² − 1). Ported QB3-style alignments are roughly Vb ≈ 15·Qts^2.87·Vas.

## Typical values
- 6.5" woofers: 10-30 L
- 10": 40-80 L
- 12": 60-150 L
- 15": 120-350 L
- 18": 200-500 L

## Why you should care
Vas tells you, before any simulation, roughly how big the box will be. Two 12" drivers with the same Fs but different Vas need very different boxes.

## Watch out for
Vas is the hardest Thiele-Small parameter to measure precisely; datasheet values can be off by 20 % or more, and Vas grows after break-in as the suspension loosens. If a design is very sensitive to Vas (small sealed boxes are), leave some margin.
""")

add("param:Sd_cm2", "Effective radiating cone area. More area moves more air: +6 dB per doubling at the same excursion.", """
## What it is
Sd is the effective area of the moving cone, including roughly half of the surround (which moves about half as far as the cone). It is the size of the "paddle" that pushes the air.

## Why it matters so much
How loud bass can get depends on volume displacement: Sd × excursion. Doubling Sd at the same excursion gives +6 dB of maximum output. A 15" driver (≈ 855 cm²) has about 2.6 times the area of a 10" (≈ 330 cm²), so it needs far less excursion for the same level.

## Typical values
- 6.5": 120-140 cm²
- 8": 200-230 cm²
- 10": 330-350 cm²
- 12": 480-530 cm²
- 15": 820-890 cm²
- 18": 1150-1250 cm²

## Where SimCaste uses it
- Ported and line designs: the port or line area is compared with Sd (line areas of 1-2 × Sd are common; the para-flex rules want line areas ≥ Sd).
- The FEM model: the cone is a piston of area Sd in the baffle.
- Max SPL: displacement-limited output = Sd × Xmax.

## Watch out for
Manufacturers sometimes quote the full outer diameter area. If Sd seems large for the size, it probably includes the whole surround and frame lip.
""")

add("param:Mms_g", "Total moving mass including the air load. Heavier = lower Fs and lower efficiency.", """
## What it is
Mms is the mass of everything that moves: cone, dust cap, voice coil and former, part of the surround and spider, plus the air that is pushed along with the cone (the air load). It is the "mass" in the mass-and-spring picture.

## How it shapes the sound
- Heavier moving mass lowers Fs (for the same suspension) and lowers efficiency above resonance: sensitivity falls about 6 dB for each doubling of Mms, for the same motor.
- Above resonance the cone's acceleration (and so its output) is force divided by mass. Light cones play loud and fast; heavy cones play low.
- Subwoofers deliberately use heavy cones (100-500 g) to get low Fs with a small box; midranges use light cones (5-20 g) for efficiency.

## Typical values
- 6.5": 10-25 g
- 10": 30-90 g
- 12": 60-200 g
- 15": 90-300 g
- 18": 150-450 g

## Mmd versus Mms
Mmd is the cone assembly alone; Mms = Mmd + air load. The air load depends on how the driver is mounted, which is why simulation tools prefer Mmd and add the air load themselves. SimCaste's FEM adds the air load naturally because it solves the air.

## Watch out for
Adding mass rings to a driver lowers Fs but also lowers sensitivity and changes Qts. It is a valid tuning trick but not free.
""")

add("param:Mmd_g", "Cone assembly mass without the air load. FEM solvers want this; the air is simulated separately.", """
## What it is
Mmd is the mechanical moving mass alone: the cone, cap, coil, former and the moving parts of surround and spider. It excludes the air that moves along with the cone.

## Why it exists as a separate number
The mass of air moving with the cone depends on what is in front of and behind it: a big baffle, a small box, a horn throat. A datasheet's Mms includes a standard air load (usually measured in free air or on a test baffle). When a simulator models the air itself, as SimCaste's FEM does, it needs Mmd so the air load is not counted twice.

## Typical relation
Mms ≈ Mmd + about 2 × (8/3)·ρ·a³ for a piston of radius a radiating on both sides. For a 15" driver that air mass is around 10-15 g; for a 6.5" about 1 g.

## Why you should care
If only Mms is given, SimCaste estimates Mmd by subtracting the air load. If both are given and inconsistent, trust the measured values and check the impedance peak in the first simulation.
""")

add("param:Cms_mm_per_N", "Suspension softness: mm of travel per newton. Soft suspension = high Cms = low Fs and big Vas.", """
## What it is
Cms (compliance) is how soft the suspension is: how many millimeters the cone moves for each newton of steady push. It is the inverse of stiffness. The surround and spider set it.

## How it relates to the other parameters
- Fs = 1 / (2π·√(Mms·Cms)): a softer suspension lowers resonance.
- Vas = ρ·c²·Sd²·Cms: a softer suspension means the box air dominates sooner, so Vas grows.
- Large Cms with small Xmax is a warning sign: the cone can wander far at low frequencies with little force.

## Typical values
- Small mids: 0.5-1.5 mm/N
- Woofers: 0.1-0.5 mm/N
- Big subs: 0.05-0.25 mm/N

## Why you should care
Cms is the parameter that changes most with temperature and break-in, so Fs and Vas move with it. A sealed box makes the driver much less sensitive to Cms variation because the air spring dominates; that is one reason small sealed subs are so consistent.

## Watch out for
Suspensions are non-linear: they stiffen at large excursion. The small-signal Cms is only valid for small movements; at full power the effective compliance is lower, which shows up as compression and distortion.
""")

add("param:Bl_Tm", "Motor strength: newtons of force per amp. Bigger Bl = more control and efficiency (watch Bl²/Re).", """
## What it is
Bl is the force factor: the magnetic flux density B in the gap times the length l of voice-coil wire inside that field. One amp through the coil produces Bl newtons of force on the cone. It is also how many volts the coil generates per meter per second of movement (back-EMF).

## Why it matters
- Efficiency and control: the electrical damping goes with Bl²/Re. Double Bl and the driver is far more controlled (Qes drops to a quarter) and much more sensitive above resonance.
- Too much Bl for the box: an over-damped driver with weak natural bass, which wants a ported box, horn or line to restore the low end.
- Bl is not constant: as the coil moves out of the gap it drops, which is the main cause of bass distortion at high excursion. Xmax is usually defined from this.

## Typical values
- 6.5": 5-9 T·m
- 10-12": 10-25 T·m
- 15-18" pro woofers: 20-35 T·m

## Why you should care
Bl²/Re (the motor force factor squared over resistance) is a good "motor quality" number when comparing drivers of the same size: higher means better control, efficiency and usually lower distortion.

## Watch out for
Very high Bl woofers can sound thin in small sealed boxes; this is not a defect, they are designed for horns and vented boxes.
""")

add("param:Rms_kg_s", "Mechanical resistance (friction/drag) in kg/s. Sets Qms; usually a minor effect next to motor damping.", """
## What it is
Rms is the mechanical resistance: the friction and air drag that oppose the cone's velocity, in newton-seconds per meter (kg/s). It is what turns into heat in the suspension and cone material.

## How it relates
Qms = 2π·Fs·Mms / Rms. A large Rms means a low Qms (well damped mechanically).

## Typical values
1-6 kg/s for most woofers, up to 10 or more for lossy suspensions and large subs.

## Why you should care
Rms adds damping that does not depend on the amplifier, which helps when the electrical damping is weak. It also slightly lowers efficiency. In most designs it is a small player; it is listed mainly so simulations can reproduce the measured impedance peak accurately.
""")

add("param:max_added_mass_g", "Passive radiators only: the most extra mass the maker allows on the cone for tuning.", """
## What it is
A passive radiator is tuned by its moving mass: heavier cone, lower tuning. Makers sell radiators with a light cone and a threaded rod or rings so you can add mass, and give the most you may add. SimCaste's wizard works out the add-on mass for the tuning you pick, and the radiator's properties panel lets you change it later.

## Why there is a limit
The radiator's suspension holds the cone centered. Every gram added pulls it down a little under gravity (in a radiator mounted on a vertical baffle, the cone sags) and lowers its own resonance. Past the maker's limit the cone sits off-center, runs out of travel on one side and can bottom out on loud bass notes.

## How SimCaste uses it
- The wizard warns when the mass it needs is above this limit, and suggests a bigger box, a second radiator or a higher tuning.
- With no limit in the library entry, no warning is given: check the datasheet.

## Typical values
Often 1-4 times the radiator's own moving mass (Mms): 50-100 g for a 6.5" radiator, several hundred grams for a 12" or 15".
""")

add("param:Xmax_mm", "Linear excursion, one way. Beyond it distortion rises fast. Sub 10-25 mm, woofer 4-12 mm.", """
## What it is
Xmax is how far the cone can move in one direction (peak, not peak-to-peak) while staying reasonably linear. Manufacturers define it differently: most use the coil-overhang geometry ((coil height − gap height)/2), better ones use the point where Bl drops to 82 % or where distortion reaches 10 %.

## Why it matters
Bass output is limited by volume displacement: Sd × Xmax. Below the box's tuning (ported) or below the system resonance (sealed), excursion rises steeply for every frequency step down, so Xmax usually sets the maximum low-bass level long before the amplifier runs out of power.

## Typical values
- 6.5" mid-woofers: 4-8 mm
- 10-12" hi-fi woofers: 6-15 mm
- 12-18" subwoofers: 12-30 mm
- Pro woofers for horns: 4-10 mm (they rely on area and horn loading instead)

## Where SimCaste uses it
- The Cone excursion graph draws an Xmax line.
- Max SPL is limited where the excursion reaches Xmax.
- The wizard warns when your chosen power pushes the cone past Xmax and suggests a high-pass filter.

## Watch out for
Exceeding Xmax doesn't instantly break a driver, but distortion climbs fast. Exceeding Xmech can destroy it. Ported boxes unload completely below tuning: always use a high-pass filter a little below fb.
""")

add("param:Xmech_mm", "Absolute mechanical limit. The coil or cone physically hits something here; never reach it.", """
## What it is
Xmech (sometimes Xlim or Xdamage) is the excursion at which something physically collides: the coil former bottoms on the back plate, the spider hits the frame, or the surround is stretched to its limit.

## Why you should care
Hitting Xmech produces a loud clack, tears suspensions and breaks coil formers. It is a damage threshold, not a sound-quality threshold. Keep a safety margin: design so that even with bass-heavy music the cone stays below Xmax at the expected power, and use a high-pass filter.

## Typical relation
Xmech is often 1.5-3 × Xmax. If the datasheet gives no Xmech, assume that Xmax plus a little is all you have.
""")

add("param:nominal_impedance_ohm", "The 'label' impedance (4 or 8 Ω). The real minimum is usually a bit below it, near Re.", """
## What it is
The rounded impedance class the manufacturer prints on the driver: 2, 4, 8 or 16 Ω. By standard convention the impedance should not drop more than 20 % below this value across the driver's useful range.

## Why you should care
It is a quick check for amplifier compatibility. The real behavior is in the impedance curve: in a box, the minimum just above resonance is close to Re, and resonance peaks can be 5-20 times higher. SimCaste's impedance graph shows the true curve and the Zmin metric shows the lowest point.

## Watch out for
Multiple drivers: parallel wiring divides impedance, series wiring adds it. Two 8 Ω drivers in parallel are a 4 Ω load.
""")

add("param:power_aes_W", "Continuous thermal power handling (AES noise test). Real music limits are usually excursion, not heat.", """
## What it is
The power the driver survives continuously for two hours with a standardized pink-noise signal (AES2). It is a thermal rating: how much heat the coil can shed.

## Why it can mislead
Thermal power handling and excursion limits are different things. A sub rated 1000 W can easily exceed Xmax at 200 W at 25 Hz in a ported box below tuning. In the bass, excursion usually runs out before heat does. SimCaste's wizard uses the power you enter to check both cone excursion and port air speed.

## Typical values
6.5" woofers 50-150 W, 12" 200-600 W, 15-18" pro woofers 500-2000 W.

## Watch out for
"Peak" or "music" ratings are often 2-4 × the AES rating and are marketing numbers. Long-term heat also raises Re (power compression), costing several dB at high levels.
""")

add("param:sensitivity_dB", "SPL at 1 m from 1 W (or 2.83 V). +3 dB is like doubling the amplifier power.", """
## What it is
How loud the driver plays at 1 meter with a standard input: 1 watt (W) or 2.83 volts (V) (which is 1 W into 8 Ω, or 2 W into 4 Ω). It is measured on a baffle, usually averaged over its piston range.

## How to read it
- Every +3 dB of sensitivity equals doubling the amplifier power; +10 dB equals ten times the power.
- 2.83 V ratings flatter 4 Ω drivers by 3 dB compared to a 1 W rating, because they draw twice the power.

## Typical values
- Hi-fi woofers: 84-90 dB
- Pro woofers and horns: 95-105 dB
- Long-throw subwoofers: 82-90 dB (they trade efficiency for low Fs and small boxes)

## Why you should care
Sensitivity is efficiency: how much of the amplifier's work becomes sound. It also matters for matching drivers in multi-way systems: the least sensitive one sets the level the others must be padded down to.

## Watch out for
Datasheet sensitivity is measured where the driver radiates into half space (2π) on a baffle. In a real box at low frequencies (full space, 4π) the bass is up to 6 dB lower; SimCaste's simulation includes that automatically.
""")

add("param:nominal_diameter_mm", "Size class of the driver (frame diameter). Use Sd, not this, for any calculation.", """
## What it is
The size the driver is sold as: 6.5", 10", 12", 15", 18". It refers roughly to the frame's outer diameter, not the moving area.

## Why you should care
It tells you what physically fits on a baffle and what size class the driver belongs to. For acoustics, Sd (the effective cone area) matters, and two "12-inch" drivers can differ by 15 % in Sd. Use the cut-out diameter and mounting depth to check the physical fit.
""")

add("param:cutout_diameter_mm", "Hole size needed in the baffle to mount the driver (front-mounted).", """
## What it is
The diameter of the hole you cut in the panel so the driver drops in from the front, with its flange resting on the baffle.

## Why you should care
SimCaste uses the driver's dimensions to cut the mounting hole in wizard-made boxes, and the setup checks whether the driver fits on the chosen panel. Rear-mounted drivers need a different (smaller) hole and a chamfer behind it so the cone can breathe.

## Watch out for
Leave enough wood around the cut-out; a 15" driver in a 16" wide panel leaves a fragile ring. Brace large baffles.
""")

add("param:mounting_depth_mm", "How far the driver sticks into the enclosure behind the baffle. Check it against inner depth and folds.", """
## What it is
The depth from the mounting flange to the back of the magnet.

## Why you should care
In folded lines, para-flex designs and small boxes, the magnet can collide with internal panels or block a channel. A magnet that fills most of a line's cross-section acts like a constriction and shifts the tuning. Check that the box depth minus the baffle thickness exceeds the mounting depth with room for air to flow.
""")

add("param:measurement_setup", "How a measured curve was taken, applied to the preview so the two compare like for like.", """
## What it is
A published response curve is never "the driver" on its own: it is the driver on some baffle, measured at some
distance, with the room cut out by a time gate, smoothed, and often spliced with a close-up measurement at low
frequencies. The measurement setup describes those conditions, and the device previews put the simulated driver
through the same ones. Nothing is measured here.

## The settings
- **Baffle**: an endless flat baffle (2π, no edges), or the front of a closed test box of a given size with the
  driver at a given place. A box adds the baffle step (about 6 dB less at low frequencies) and edge ripples.
- **Mic distance**: how far away the microphone was.
- **Gate**: the time window after the first arrival. Reflections after it are cut, and below about 1 / gate the
  curve smears out, as the real measurement does.
- **Smoothing**: the fractional-octave smoothing the curve was published with.
- **Near-field below**: many datasheets splice a close-up (near-field) measurement in at low frequencies, where a
  gated far-field measurement can't reach. Close to the cone the microphone hears the cone itself, not the baffle,
  so below the splice the curve has the endless-baffle shape (no baffle step), its level matched to the far-field
  curve at the splice frequency. Parts Express states its splice frequency with its FRD files (for example 450 Hz).
- **Voltage** and **temperature**: the drive level and the air.

## Where to find the conditions
Datasheets and test reports usually state the voltage, distance and smoothing; the baffle and gate less often.
When a condition isn't stated, compare shapes rather than absolute levels in that region.
""")

add("param:cone_breakup", "How the cone bends at high frequencies: physics only, or fitted to a curve.", """
## What it is
Above a few kHz a real cone stops moving as one piece. The edge starts to bend first and, as the frequency rises,
the part that still moves with the voice coil shrinks towards the center. SimCaste models this ring by ring from
the cone's material and shape (**physics only**). Three numbers in that model are estimates:
- **Wave speed**: how stiff the cone material is for its weight. It sets when each ring starts to bend.
- **Damping**: whether the edge rings up with a peak before it lets go (low) or rolls off softly (high).
- **Rigid share**: the part of the moving mass that never lets go (coil, former, dust cap).

## Calibrate to a curve
**Calibrate to a curve…** fits those three numbers to an SPL curve of the *bare* driver: one you measured, or a
datasheet graph you digitized (graph ⋯ menu ▸ Digitize a datasheet graph). Say how the curve was measured (baffle,
gate, smoothing) so like is compared with like. Only the curve's shape counts, not its level. The dialog shows the
physics-only curve, the fitted one, and the error of each.

**Use several angles when you have them.** Tick the on-axis curve and the off-axis curves of the same measurement
set (the off-axis angle is read from names like *driver@30* or *driver_30deg*, and can be set in the list). They
are fitted together with one shared level. An on-axis curve alone can be matched by numbers that get the
directivity wrong; with the off-axis curves too, the fit has to get the bending right, not just the on-axis level.

**Also fit the surround's own resonance** adds a fourth effect: the rubber or foam roll at the edge can resonate on
its own, riding on the cone edge, which shows as a bump or a dip in the response (often 1-3 kHz on big woofers). Its
frequency and damping are fitted too, and kept only if they lower the error clearly (by at least 0.25 dB RMS), so a
curve without such a feature doesn't get one invented.

## What it changes
The fit is kept with the driver in your driver library, labeled *calibrated to the datasheet* or *to your
measurement*. Phase plug, horn and cover previews and the 3D run then use it. It is a fit, not a prediction:
it describes this driver above its break-up, and **Back to physics only** removes it.
""")

add("param:cone_shape", "The shape of the moving cone: depth, dust cap, surround. Measure it for phase-plug work.", """
## What it is
The sizes of the parts of a cone driver that move air, used when **Real cone shapes** is on (Simulation ▸ More
options):
- **Cone depth**: from the edge of the cone (where it meets the surround) down to where it meets the dust cap.
- **Dust cap diameter and height**: the dome in the middle. *Inverted* caps dip in; *none* means an open center
  with a fixed pole piece or a stock phase plug.
- **Surround width and roll height**: the rubber or foam ring at the edge.
- **Voice coil diameter**.
- **Cone profile**: *straight* (a plain cone) or *curved* (steep near the coil, flattening towards the edge).
- **Shape data**: whether you measured it, took it from the datasheet drawing, or it is estimated.

## How to measure your driver
1. Lay a straight edge across the frame, over the surround.
2. With a depth gauge or ruler, measure down to where the cone meets the dust cap: that, minus the roll height, is the
   cone depth.
3. Measure the dust cap's diameter, and its height above (or below) where it meets the cone.
4. Measure the surround from where it meets the cone to where it meets the frame, and how high its roll stands.
5. The voice coil diameter is on most datasheets.

Leave the sizes empty and SimCaste estimates them from Sd (marked *estimated*). That is fine for boxes. For phase
plugs and anything close to the cone, measured sizes matter: the gap between plug and cone is what the plug is about.

## What SimCaste keeps exact
Whatever the sizes, the moving area is fitted so it equals the datasheet Sd exactly (the surround counts with its
outer half moving less), so bass behavior never changes.
""")

add("param:throat_diameter_mm", "Exit diameter of a compression driver; it must match the horn's throat.", """
## What it is
For compression drivers (horn drivers), the diameter of the opening where sound leaves the driver and enters the horn: typically 1", 1.4" or 2".

## Why you should care
The horn and the driver must have the same throat size; a mismatch causes reflections and response ripple. Larger throats handle more power and lower frequencies; smaller throats extend higher.
""")

add("param:front_chamber_cm3", "Air between a compression driver's diaphragm and its phase plug.", """
## What it is
The thin layer of air in front of a compression driver's diaphragm, up to the phase plug. Datasheets rarely give it;
it is the diaphragm's area times the gap (often 0.5-1 mm), plus the volume of any groove.

## Why you should care
This air is a spring between the diaphragm and the throat: above the corner c · St / (2 pi V) it starts to short the
diaphragm's output, so it sets where the top octave falls. With it and the T/S data SimCaste models the driver's
motor and chambers (its impedance and excursion too), not just a generic source.
""")

add("param:rear_chamber_cm3", "Sealed air behind a compression driver's diaphragm (optional).", """
## What it is
The closed volume behind the diaphragm. Give it only when the Cms / Fs you entered are the bare suspension's; a
datasheet's Fs usually already includes the rear chamber.

## Why you should care
A small rear chamber stiffens the diaphragm and raises its resonance, which moves the bottom of the driver's useful
band up. If you enter it while the Fs you typed already includes it, the model counts the spring twice and the
resonance lands too high: compare the simulated impedance peak with the datasheet's.
""")

add("param:plug_length_mm", "Length of the phase plug's channels, diaphragm side to the exit.", """
## What it is
How far the sound travels through the phase plug's slots or holes, from the front chamber to the throat.

## Why you should care
The channels are short tubes: their air is a mass at low frequencies and a line with its own resonances higher up.
Together with the front chamber they shape the top of the response: the chamber's air is a spring, the channels'
air a mass, and the two resonate. Measure it on a drawing or a cut-away of the driver if the maker doesn't give it;
for several slots of different lengths use their average.
""")

add("param:chamber_exit_radius_mm", "For a plug with one central hole: its radius (adds the chamber's air flow).", """
## What it is
Only for a phase plug that is a single hole in the middle: the hole's radius. The air then has to run sideways
through the thin front chamber from the whole diaphragm to the middle.

## Why you should care
That sideways flow is an extra air mass that lowers the chamber's resonance, sometimes by an octave in a thin
chamber. Leave it empty for a plug with ring slots: their paths are short by design, which is why compression
drivers use them. A model that leaves this mass out puts the chamber resonance too high.
""")

add("param:pwt_curve", "The datasheet's plane-wave-tube response, as an FRD file.", """
## What it is
A compression driver's response measured into a plane-wave tube (no horn), loaded from a text file of frequency and
dB (an FRD from the maker, or a digitized datasheet graph), with the input power it was measured at.

## Why you should care
SimCaste then drives the horn with that measured response instead of a generic one. With the T/S data and the front
chamber as well, the curve sets the level and the model keeps the impedance and the horn's effect on the driver.
""")

add("param:pwt_sensitivity_dB", "Compression driver sensitivity measured on a plane-wave tube (no horn gain).", """
## What it is
Sensitivity of a compression driver measured into a plane-wave tube: an infinitely long tube that absorbs everything, so no horn gain or directivity is included. It allows fair comparison between drivers independent of the horn.

## Why you should care
Real-world sensitivity on a horn will be higher (the horn adds gain by concentrating sound into a smaller angle) and less flat. Use this number to compare drivers, not to predict the final system level.
""")

for k, (title, text) in {
    "param:id": ("Unique key of the library entry; projects store it to find the driver again.",
                 "## What it is\nThe identifier SimCaste uses to find this driver in the library, for example 'lavoce-wan102.50-8'. Projects save the id, not a copy of the parameters, so editing a user library entry changes every project that uses it.\n\n## Why you should care\nIf you share a project with someone, they need the same library entry (built-in drivers are always there; your own entries live in your user library and travel with the project's notes). Never reuse an id for a different driver."),
    "param:manufacturer": ("Who makes the driver. Built-in entries cite the datasheet in Source.",
                           "## What it is\nThe brand. SimCaste's built-in library contains real drivers with datasheet values cited in the Source field, and a few placeholder entries clearly marked as generic.\n\n## Why you should care\nSame-brand driver families often share motor and suspension designs, which helps when you want matched woofers and mids."),
    "param:model": ("Exact model name as printed on the datasheet.",
                    "## What it is\nThe model designation. Check it carefully: manufacturers sell close variants (4 Ω vs 8 Ω, different coil sizes) whose parameters differ a lot."),
    "param:kind": ("Cone (woofer), dome tweeter, passive radiator or compression driver.",
                   "## What it is\nThe driver category. It controls which boxes the wizard suggests (compression drivers are not offered as woofers) and how the driver is modeled: cone drivers as pistons with Thiele-Small parameters, compression drivers by their sensitivity and throat."),
    "param:typical_role": ("What the driver is usually used for: subwoofer, woofer, mid-bass, midrange...",
                           "## What it is\nThe job a driver is normally bought for: subwoofer, woofer, mid-bass, midrange, tweeter, mid/high horn driver or passive radiator. It fills the Role column of the library and its type filter, so you can find midranges without knowing their part numbers.\n\n## How it is set\nLeft on Automatic, SimCaste guesses it from the type, the size and the free-air resonance Fs: a small cone with a high Fs is a midrange, a large cone with a very low Fs a subwoofer. Built-in drivers whose maker sells them for a specific job say so. For your own entries, pick it here.\n\n## Why you should care\nIt is a starting point, not a rule. In the wizard you still choose the Role each driver plays in your design, and a woofer-type driver can play the midrange in a three-way."),
    "param:source": ("Where the numbers came from (datasheet link or measurement). Placeholders say 'generic'.",
                     "## What it is\nThe provenance of the parameters: the datasheet URL or document, or your own measurement. SimCaste never invents data for real products; placeholder drivers are flagged generic.\n\n## Why you should care\nA simulation is only as good as its driver data. Datasheet values are typical, not your exact sample; for serious work, measure your own drivers (impedance with added mass or a test box) and enter those values."),
}.items():
    add(k, title, text)

add("param:EBP", "Efficiency bandwidth product Fs/Qes: <50 sealed, 50-100 either, >100 ported.", """
## What it is
EBP = Fs / Qes. It combines resonance and motor strength into one quick box-type indicator.

## How to use it
- EBP around 50 or below: the driver suits sealed boxes.
- 50 to 100: either works; let the size and target response decide.
- 100 and above: the driver wants a vented box, horn or quarter-wave loading.

## Why you should care
It is the fastest sanity check when browsing a driver catalog for a particular box type. It is a rule of thumb, not a law: use it together with Qts and the wizard's predicted response.
""")

add("param:displacement_volume_L", "Volume the driver itself takes up inside the enclosure. Subtract it from the gross volume.", """
## What it is
The space taken by the driver's frame, magnet and cone inside the box. Big subwoofers can displace 3-8 liters.

## Why you should care
The air spring depends on the net air volume. In small boxes, forgetting the driver displacement raises the real tuning or resonance noticeably. SimCaste's FEM simulation subtracts it automatically because it models the geometry, but hand calculations need it.
""")

add("param:f_low_Hz", "Lowest frequency the datasheet recommends using the driver at.", """
## What it is
The low end of the manufacturer's recommended band. Below it the driver may be beyond its excursion limits or simply inefficient.

## Why you should care
Use it as a guide for the crossover or high-pass filter. In horn or line loading the useful range can extend below it, but check the excursion graph.
""")

add("param:f_high_Hz", "Highest recommended frequency: above it the cone breaks up or beams. Cross over below it.", """
## What it is
The top of the recommended band. Above it the cone stops moving as one rigid piston (breakup), the response gets ragged and the sound beams into a narrow angle.

## Why you should care
Cross over at least half an octave below this. For woofers, the beaming frequency (where the wavelength equals the cone diameter: about 1.1 kHz for a 12") is another practical limit for a smooth off-axis response.
""")

from . import related as _related  # noqa: E402
_related("param:max_added_mass_g", "type:passive", "param:Mms_g", "param:Fs_Hz", "param:Xmax_mm")
