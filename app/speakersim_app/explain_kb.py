"""Plain-language explanations ("explain like I'm five") for everything a user can point at.

Each topic: (title, what it is in plain words, why it matters, typical values or a tip).
Keys: param:<driver json key>, graph:<graph id>, metric:<name>, wiz:<control>, type:<enclosure>,
setup:<card>, place:<preset>, tool:<analysis tool>, view:<display option>, drive:<control>,
panel:<area>, item:<project tree kind>, mesh:/sweep:<setting>, act:<toolbar action>.
"""

T = {}


def _t(key, title, plain, why="", typical=""):
    T[key] = (title, plain, why, typical)


# ============================================================ driver parameters
_t("param:Fs_Hz", "Fs: resonance frequency",
   "Every driver's cone is like a weight on a spring. If you push it and let go, it bounces at one natural "
   "speed. Fs is how many times per second it bounces when it's just hanging in the air.",
   "It tells you roughly how deep the driver can play. Lower Fs usually means deeper bass is possible.",
   "Subwoofers 18-40 Hz · woofers 30-60 Hz · midranges 60-150 Hz.")
_t("param:Re_ohm", "Re: voice-coil resistance",
   "The wire inside the driver (the voice coil) resists electricity a little, like a narrow pipe resists water. "
   "Re is that resistance measured with steady (DC) current.",
   "It sets how much current the amplifier pushes and how much power turns into heat in the coil.",
   "Usually a bit below the nominal impedance: an 8 Ω driver has Re around 5-7 Ω.")
_t("param:Le_mH", "Le: voice-coil inductance",
   "The coil is also a little electromagnet, so it resists fast changes in current. Le measures that.",
   "Higher Le makes the driver's impedance rise and its output fall at high frequencies.",
   "0.2-2 mH for most woofers.")
_t("param:Qms", "Qms: mechanical Q",
   "How 'bouncy' the cone's suspension is on its own. High Qms = it keeps ringing like a bell; low = it stops "
   "quickly, like a damped door.",
   "It's one part of the total control (Qts). It mostly shows in the height of the impedance peak.",
   "Typically 2-10.")
_t("param:Qes", "Qes: electrical Q",
   "How strongly the magnet and amplifier hold the cone back from bouncing. Lower Qes = a stronger brake.",
   "It usually dominates Qts, so it decides which box type suits the driver.",
   "0.2-0.6 for most woofers.")
_t("param:Qts", "Qts: total Q",
   "The overall 'bounciness control' of the driver, combining the mechanical and electrical brakes.",
   "It's the quickest guide to the right box: low Qts likes ported boxes and horns, higher Qts likes sealed boxes.",
   "0.2-0.4: ported or horn · 0.4-0.7: sealed · above 0.7: open baffle or very large box.")
_t("param:Vas_L", "Vas: equivalent air volume",
   "The cone's suspension is a spring. Vas is the size of a box of air that would be exactly as springy.",
   "Big Vas means the driver usually needs a big box; small Vas means it's happy in a small one.",
   "From a few liters (small woofers) to 400+ L (big subwoofers).")
_t("param:Sd_cm2", "Sd: cone area",
   "The area of the moving part of the cone: how big a 'paddle' the driver pushes the air with.",
   "A bigger paddle moves more air, so bass gets louder and deeper without as much back-and-forth travel.",
   "6.5\" ≈ 130 cm² · 10\" ≈ 350 cm² · 12\" ≈ 530 cm² · 15\" ≈ 850 cm² · 18\" ≈ 1150 cm².")
_t("param:Mms_g", "Mms: moving mass",
   "How heavy the moving parts are (cone, coil and the air that moves with them).",
   "Heavier cones go deeper but are less sensitive (need more power for the same loudness).",
   "Tens of grams for woofers, up to 300 g+ for big subwoofers.")
_t("param:Mmd_g", "Mmd: diaphragm mass",
   "The moving mass without the air that moves along with the cone.",
   "SimCaste adds the air load itself, so this is the 'pure' moving mass.", "")
_t("param:Cms_mm_per_N", "Cms: compliance",
   "How easy the suspension is to push: millimeters of travel for each newton of push. It's the opposite of stiffness.",
   "Softer suspension (bigger Cms) means lower Fs and bigger Vas.", "0.05-2 mm/N.")
_t("param:Bl_Tm", "Bl: motor strength",
   "How strongly the magnet pushes the coil for each amp of current. Think of it as the engine size.",
   "A strong motor controls the cone tightly and makes the driver more efficient.",
   "5-15 T·m for hi-fi woofers, 20-35 T·m for powerful pro subwoofers.")
_t("param:Rms_kg_s", "Rms: mechanical losses",
   "The friction and air drag that slow the cone down mechanically.", "Sets Qms together with the mass and spring.", "")
_t("param:Xmax_mm", "Xmax: linear excursion",
   "How far the cone can move out (or in) before it starts to distort. It's measured one way, from rest.",
   "It sets how loud the deepest bass can get cleanly: bass needs big cone movements.",
   "3-6 mm hi-fi woofers · 8-15 mm subwoofers · 15 mm+ long-throw subs.")
_t("param:max_added_mass_g", "Max add-on mass (passive radiators)",
   "The most extra mass the maker lets you glue or bolt onto a passive radiator's cone to tune it lower.",
   "More mass tunes the box lower, but past this limit the suspension sags and the radiator can bottom out.",
   "Often 1-4 times the radiator's own moving mass.")
_t("param:Xmech_mm", "Xmech: mechanical limit",
   "The travel at which the cone physically hits something. Never go here!", "Exceeding it damages the driver.", "")
_t("param:nominal_impedance_ohm", "Nominal impedance",
   "The driver's rated ('label') impedance, as printed on it: 4, 8 or 16 Ω.",
   "Your amplifier must be rated for it. Lower impedance draws more current.", "4 Ω or 8 Ω are most common.")
_t("param:power_aes_W", "Power rating",
   "How much amplifier power the driver can take continuously without overheating.",
   "Used for the thermal limit in the maximum-SPL analysis.",
   "Check which rating the datasheet means (AES, RMS, program); AES is the most honest.")
_t("param:sensitivity_dB", "Sensitivity",
   "How loud the driver plays with a small, standard signal (1 watt or 2.83 V, measured 1 m away).",
   "Every 3 dB more sensitivity is like doubling your amplifier power.", "85-90 dB hi-fi · 95-100 dB pro audio.")
_t("param:nominal_diameter_mm", "Nominal size", "The advertised size of the driver (10\", 12\", 15\"...).",
   "The real cone (Sd) is smaller than the label size.", "")
_t("param:cutout_diameter_mm", "Cut-out diameter", "The size of the hole you cut in the panel to mount the driver.",
   "Make sure the panel and nearby parts leave room for it.", "")
_t("param:mounting_depth_mm", "Mounting depth", "How far the driver sticks into the enclosure behind the panel.",
   "Check it fits before the back wall or an internal panel.", "")
_t("param:throat_diameter_mm", "Throat diameter",
   "The size of the exit hole of a compression driver, where the horn attaches.", "It must match the horn.", "1\" or 1.4\" or 2\".")
_t("param:pwt_sensitivity_dB", "Plane-wave-tube sensitivity",
   "How loud a compression driver is when fed into a long tube that absorbs all reflections.",
   "Used to set the strength of compression drivers in the simulation.", "")
_t("param:front_chamber_cm3", "Front chamber",
   "The thin layer of air between a compression driver's diaphragm and its phase plug.",
   "With the T/S data it lets SimCaste model the driver's motor and chambers.", "A few cm³.")
_t("param:rear_chamber_cm3", "Rear chamber", "The sealed air behind a compression driver's diaphragm.",
   "Only needed when the suspension values you entered leave it out.", "")
_t("param:plug_length_mm", "Plug channel length", "How far sound travels through the phase plug to the throat.",
   "The channels' air shapes the top of the response.", "5-15 mm.")
_t("param:chamber_exit_radius_mm", "Central exit radius",
   "For a phase plug with one hole in the middle: that hole's radius.", "Leave empty for ring slots.", "")
_t("param:L2_mH", "L2: the coil's second inductance",
   "Part of a better voice-coil model: an inductance that fades out at high frequencies, set together with R2.",
   "With L2 and R2 the impedance and the response above 1 kHz follow a real driver much more closely.",
   "Rarely on datasheets: fit it to a ZMA file.")
_t("param:R2_ohm", "R2: the coil's loss resistance",
   "Sets where L2 fades out: the losses of eddy currents in the motor's iron.",
   "Together with L2 it makes the inductance fall with frequency, as in a real voice coil.",
   "A few ohms to tens of ohms; fit it to a ZMA file.")
_t("param:vc_fit", "Voice coil fitted to an impedance curve",
   "Le, L2 and R2 fitted to the driver's measured impedance (a ZMA file), instead of the datasheet's single Le.",
   "The datasheet Le alone makes the response droop too early above about 1 kHz.",
   "Fitted values are marked as fitted; the datasheet values are kept.")
_t("device:compression_driver", "Compression driver designer",
   "Design a chamber, phase plug and throat; solved in 2D into a driver you can put on any horn.",
   "The chamber knee and its modes decide the top end; slot positions tame the modes.",
   "A simulated design, not a product; the motor values are your own.")
_t("param:measurement_setup", "Measurement setup",
   "How a measured curve was taken: baffle or test box, mic distance, gate, smoothing, near-field splice.",
   "The preview is put through the same conditions, so it compares like for like with the curve.",
   "Datasheets: often a gated test box, 1/6 octave, near-field below a few hundred Hz.")
_t("param:pwt_curve", "Plane-wave-tube curve",
   "The compression driver's measured response into a plane-wave tube, loaded from an FRD file.",
   "The simulation then uses the measured response instead of a generic one.", "")
_t("param:id", "Library id", "A short unique name SimCaste uses to find this driver.", "Projects refer to drivers by this id.", "")
_t("param:manufacturer", "Manufacturer", "Who makes the driver.", "", "")
_t("param:model", "Model", "The driver's model name or number.", "", "")
_t("param:kind", "Driver type",
   "Woofer = a cone driver for the bass (and mids). Tweeter = a small dome driver for the treble. "
   "Compression driver = a small high-frequency driver that feeds a horn.", "", "")
_t("param:typical_role", "Typical role", "What the driver is usually used for: subwoofer, woofer, mid-bass, midrange, tweeter...",
   "Fills the library's Role column and type filter. Automatic guesses it from type, size and Fs.",
   "A woofer-type driver can still play the midrange in your design.")
_t("param:source", "Source", "Where the numbers came from: ideally a link to the manufacturer's datasheet.",
   "So you (and others) can always check them.", "")
_t("param:EBP", "EBP (efficiency bandwidth product)",
   "Fs divided by Qes: a quick number that says which box a driver prefers.",
   "", "Below ~50: sealed · above ~90: ported · in between: either.")

# ============================================================ graphs
_t("graph:dashboard", "Key metrics",
   "The headline numbers of your design on one page: how deep it goes, how loud it plays, where the limits are.",
   "Start here, then open the graphs behind any number that surprises you.", "")
_t("graph:spl", "Frequency response (SPL)",
   "How loud the speaker plays at each pitch, from low (left) to high (right), measured 1 m in front of it.",
   "A flat line means every note comes out equally loud. The curve falling off on the left shows where the bass ends.",
   "The dotted lines mark F3/F6/F10, the points where the bass has dropped 3, 6 and 10 dB.")
_t("graph:phase", "Phase",
   "Sound is a wave going up and down. Phase tells you how far behind (in degrees) the speaker's wave is at each pitch.",
   "It matters when two speakers play together (crossovers, subwoofer + mains): if their phases differ, they can cancel.",
   "The 'minimum phase' curve is what physics requires for this frequency response; the 'excess' part is extra delay.")
_t("graph:phase_u", "Unwrapped phase",
   "The same phase, but without jumping back at ±180°, so you can see the total delay build up.", "", "")
_t("graph:gd", "Group delay",
   "How late each pitch arrives, in milliseconds. Bass systems always delay the deepest notes a little.",
   "Too much delay in the bass can make it sound slow or boomy.",
   "Rough audibility guide: a few ms around 50-100 Hz.")
_t("graph:spin", "Spinorama (CTA-2034-A)",
   "A standard set of curves that describes how a speaker sounds in a real room: straight ahead (on-axis), "
   "around the listening area (listening window), reflections off walls (early reflections) and all directions together "
   "(sound power).",
   "Smooth, parallel curves usually mean a speaker sounds good in a room.", "")
_t("graph:er", "Early reflections",
   "The sound that bounces once off the floor, ceiling and walls before it reaches you.",
   "You hear these together with the direct sound, so they color the tone.", "")
_t("graph:di", "Directivity index",
   "How much the speaker beams its sound forward compared with spreading it everywhere.",
   "0 dB = equal in all directions (normal for bass). Higher = more focused.", "+3 dB on a floor (half space), higher with horns.")
_t("graph:power", "Sound power",
   "All the sound the speaker sends out, in every direction added together.",
   "It sets how loud a room sounds overall, not just straight ahead.", "")
_t("graph:beam", "Beamwidth",
   "How wide (in degrees) the beam of sound is before it gets 6 dB quieter than straight ahead.",
   "Bass spreads everywhere (360°); higher notes get narrower.", "")
_t("graph:hmap", "Horizontal polar map",
   "A color picture of loudness: left-right angle (up) versus pitch (across). Bright = loud, dark = quiet.",
   "It shows at a glance how the sound spreads sideways at every frequency.", "")
_t("graph:vmap", "Vertical polar map", "The same picture for up-down angles.", "", "")
_t("graph:polar_h", "Horizontal polar plot",
   "A bird's-eye view of loudness all around the speaker at a few chosen pitches. The farther out the line, the louder.",
   "Round circles = sound everywhere; pointed shapes = beaming.", "")
_t("graph:polar_v", "Vertical polar plot", "The same, seen from the side (up and down).", "", "")
_t("graph:z", "Impedance",
   "How hard the speaker is for the amplifier to drive at each pitch, in ohms, with the phase angle dashed.",
   "The peaks reveal the system's resonances: in a ported box the dip between two peaks is the port tuning.",
   "The dip should stay above about 80 % of the nominal impedance for easy amplifiers.")
_t("graph:nyquist", "Impedance locus",
   "The impedance drawn as a curve on a map of resistance (sideways) and reactance (up-down).",
   "Engineers use it to see resonances as loops; each loop is one resonance.", "")
_t("graph:current", "Current", "How much current the speaker draws from the amplifier.", "", "")
_t("graph:epower", "Power",
   "Electrical power going in (and acoustic power coming out, scaled up so you can see it).",
   "Shows where the amplifier works hardest.", "")
_t("graph:eff", "Efficiency",
   "What percentage of the electrical power becomes sound. The rest becomes heat.",
   "Speakers are inefficient: a few percent is normal.", "0.5-3 % typical.")
_t("graph:x", "Cone excursion",
   "How far the cone moves back and forth at each pitch, compared with its safe limit (Xmax, red line).",
   "If the curve crosses Xmax, the bass distorts there: use less power or a high-pass filter.", "")
_t("graph:v", "Cone velocity", "How fast the cone moves.", "", "")
_t("graph:acc", "Cone acceleration", "How hard the cone is being shaken back and forth, in g.", "", "")
_t("graph:port_v", "Port air velocity",
   "How fast the air rushes in and out of the port (or line mouth).",
   "Above roughly 17 m/s you start to hear wind noise ('chuffing'). Make the port bigger if it goes over.",
   "Keep it under ~17 m/s at your intended power.")
_t("graph:port_mach", "Port Mach number", "The port air speed as a percentage of the speed of sound.",
   "", "Under 5 % stays quiet.")
_t("graph:port_cone", "Port vs total output",
   "How much of the sound comes out of the port compared with the whole speaker.",
   "Below tuning the port and cone fight each other; around tuning the port does most of the work.", "")
_t("graph:line_p", "Line pressure map",
   "A color picture of the air pressure inside the line or port, from the closed end (bottom) to the mouth (top), "
   "at every pitch (across).",
   "Bright bands are standing waves: where the line resonates. You can see the quarter-wave resonance build up.", "")
_t("graph:line_u", "Line velocity map", "The same picture for how fast the air moves inside the line.",
   "Fast air near the mouth means the line is radiating strongly.", "")
_t("graph:interior", "Interior pressure", "How loud it is inside the box at the probe points.",
   "Very high interior pressure can rattle panels.", "")
_t("graph:maxspl", "Maximum SPL",
   "The loudest the speaker can play at each pitch before something runs out: cone travel (Xmax), heat (power "
   "rating) or port noise.",
   "It shows where your design is limited and by what.", "")
_t("graph:vmax", "Maximum drive voltage", "The amplifier voltage at which each limit is reached.", "", "")
_t("graph:thd", "Harmonic distortion (THD, H2, H3)",
   "How much of the sound is unwanted overtones the speaker adds when it is driven hard, in percent.",
   "It shows how loud you can play before the bass turns muddy or rough.", "")
_t("graph:impulse", "Impulse response",
   "What the speaker does if you hit it with one very short click: the wiggle that follows is how it rings.",
   "Short, clean wiggles mean tight, accurate sound.", "")
_t("graph:step", "Step response", "What the speaker does when the signal suddenly switches on and stays on.", "", "")
_t("graph:etc", "Energy-time curve", "How quickly the sound energy dies away after a click, in dB.",
   "Fast decay = little ringing.", "")
_t("graph:csd", "Waterfall (CSD)",
   "Shows how each pitch fades away over time after the sound stops. Ridges that stay long are resonances that ring.",
   "Long ridges in the bass sound boomy.", "")
_t("graph:csd_map", "Spectral decay map", "The waterfall drawn as a flat color picture.", "", "")
_t("graph:field", "3D pressure field",
   "A slice through the air in and around the speaker, colored by how loud it is. In 'Pressure' mode it animates the "
   "sound wave moving.",
   "You can literally see the box resonate and the sound leave the port.", "")
_t("graph:balloon", "Directivity balloon",
   "A 3D shape showing how loud the speaker is in every direction. A ball = all directions equal.", "", "")

# ============================================================ metrics
_t("metric:sensitivity", "Sensitivity (passband level)",
   "How loud the design plays in its normal working range at 2.83 V, 1 m away.", "", "")
_t("metric:f3", "F3",
   "The pitch where the bass has dropped 3 dB (about half the power) below the normal level. The usual 'how deep' number.",
   "", "")
_t("metric:f6", "F6", "Where the bass has dropped 6 dB: clearly weaker but still useful.", "", "")
_t("metric:f10", "F10", "Where the bass has dropped 10 dB. In a room, walls boost bass, so this is often the real limit.", "", "")
_t("metric:ripple", "Passband ripple", "How much the response wobbles up and down in the normal range.",
   "Smaller is smoother.", "")
_t("metric:max spl", "Max SPL", "The loudest the design can play (at its best frequency) before reaching a limit.", "", "")
_t("metric:zmin", "Minimum impedance", "The lowest the impedance goes: the hardest point for your amplifier.", "", "")
_t("metric:tuning fb", "Tuning (fb)", "The frequency the port (or line) resonates at, where it helps the bass most.",
   "Below it, the output falls quickly and the cone moves a lot.", "")
_t("metric:z peak", "Impedance peak", "A resonance of the system. The Q value tells how sharp it is.", "", "")
_t("metric:max excursion", "Maximum excursion", "The furthest the cone moves at the current drive level.", "", "")
_t("metric:max air velocity", "Maximum port air speed", "The fastest the port air moves at the current drive level.", "", "")
_t("metric:peak efficiency", "Peak efficiency", "The best percentage of electrical power turned into sound.", "", "")

# ============================================================ enclosure types & wizard
_t("type:sealed", "Sealed enclosure", "An air-tight box. The trapped air acts like a spring behind the cone.",
   "Tight, accurate bass and small boxes. It needs more power for deep bass.", "")
_t("type:ported", "Ported enclosure (bass reflex)",
   "A box with a tube (port). The air in the port bounces on the air in the box and adds deep bass.",
   "More bass from the same box, but the cone unloads below the tuning: use a high-pass filter.", "")
_t("type:passive", "Passive radiator",
   "A sealed box with a second cone that has no magnet. The box air pushes it, and its mass tunes the box like a port.",
   "Ported-style deep bass from a small box, with no port noise. The radiator must move a lot of air.", "")
_t("type:tl", "Quarter-wave / transmission line",
   "A long folded channel behind the driver. Sound travels down it and comes out a quarter of a wave later, "
   "helping the bass.", "Deep, well-damped bass, but large and more complex to build.", "")
_t("type:bandpass4", "Bandpass enclosure",
   "The driver sits between two chambers; only the port plays. It's like a built-in acoustic filter.",
   "Very loud in a narrow bass band.", "")
_t("type:paraflex", "Para-flex",
   "Two quarter-wave lines: a short one fed by the front of the cone, a long one fed by the back, sharing one mouth.",
   "Two resonances add up to strong bass over a wide band, but it needs EQ.", "")
_t("wiz:volume", "Enclosure size", "How much air is inside the box.", "Bigger usually means deeper bass but a larger cabinet.", "")
_t("wiz:fb", "Tuning", "The frequency the port resonates at.", "Lower tuning goes deeper but needs a longer port.", "")
_t("wiz:port_diameter", "Port diameter", "How wide the port tube is.",
   "Wider ports are quieter (less chuffing) but have to be longer for the same tuning.", "")
_t("wiz:slot_height", "Slot height", "How tall the slot-shaped port is (it spans the full inside width).", "", "")
_t("wiz:line_length", "Line length", "How long the folded channel is, measured along its middle.",
   "A longer line resonates lower: a quarter wave fits in it.", "Quarter-wave frequency ≈ 343 / (4 × length) Hz.")
_t("wiz:line_area_ratio", "Line area", "How wide the channel is compared with the cone area.", "", "About 1-2 × the cone area.")
_t("wiz:line_loss", "Stuffing", "Damping material in the line. It smooths out the ripples from the line's resonances.", "", "")
_t("wiz:rear_volume", "Rear chamber", "The sealed chamber behind the driver in a bandpass box.", "", "")
_t("wiz:front_volume", "Front chamber", "The ported chamber in front of the driver in a bandpass box.", "", "")
_t("wiz:power_w", "Power", "How much amplifier power you plan to use. It's only used to check cone travel and port noise.",
   "", "")
_t("wiz:proportions", "Proportions", "The shape of the box (width : height : depth). The volume stays the same.",
   "Unequal sides spread the box's internal resonances apart.", "")
_t("wiz:wall", "Wall thickness", "How thick the panels are.", "Thicker walls are stiffer and quieter but take space.", "19 mm (3/4\") is common.")
_t("wiz:folds", "Line folds", "How many times the line folds back on itself to fit in the box.", "", "")

# ============================================================ setup & settings
_t("setup:enclosure", "Enclosure", "The box itself: made by the wizard or imported from CAD.", "", "")
_t("setup:drivers", "Drivers", "The speakers mounted in the box. Click a panel in the 3D view to mount one.", "", "")
_t("setup:axis", "Listening axis",
   "The direction a listener sits in, shown as the pink arrow. 'On-axis' results are measured along it.", "", "")
_t("setup:probes", "Ports & probes",
   "Virtual microphones and air-speed meters inside the box: port probes measure air speed, interior probes measure pressure.",
   "", "")
_t("setup:placement", "Placement",
   "Where the speaker stands: in free space, on the floor, against a wall, or in a corner.",
   "Each surface nearby reflects the bass and adds about 6 dB at low frequencies.", "")
_t("setup:simulation", "Simulation settings", "Which frequencies to simulate and how fine the computer model is. They are on the Simulation page.", "", "")
_t("setup:preflight", "Preflight", "A checklist of anything missing or odd before you start a simulation.", "", "")
_t("place:free", "Free space", "The speaker hanging in the air with nothing nearby, like a measurement chamber.", "", "")
_t("place:floor", "On the floor", "The floor reflects the bass back up, making it about twice as loud (+6 dB).", "", "")
_t("place:floor_back", "Floor + wall", "Floor and the wall behind both reflect: up to +12 dB in the deep bass.", "", "")
_t("place:corner", "Corner", "Three surfaces reflect: the most bass boost (up to +18 dB), but also the most room boom.", "", "")
_t("mesh:quality", "3D FEM mesh",
   "The simulation splits the air into many small pieces. Finer pieces are more accurate but slower.", "", "")
_t("mesh:f_max", "Resolve up to", "The highest pitch the mesh is fine enough to handle accurately.",
   "Set automatically from the 3D FEM limit; the faster solvers above it need no mesh.", "")
_t("sweep:range", "Frequency range", "The lowest and highest pitch the simulation calculates.", "", "")
_t("sweep:density", "Density", "How many frequencies to calculate per octave. More = smoother curves, slower runs.", "", "")
_t("sweep:sphere", "Sphere points", "Virtual microphones all around the speaker, used for total sound power and the balloon.", "", "")
_t("sweep:snap", "3D field frequencies", "The pitches at which the full 3D sound field is saved for the 3D view.", "", "")
_t("sweep:losses", "Wall losses", "The tiny friction of air rubbing along the walls. It damps port and line resonances "
   "realistically.", "Leave it on.", "")

# ============================================================ analysis tools / display / drive
_t("tool:ab", "A|B cursors", "Two vertical markers you can drag. The readout shows both values and the difference.",
   "Great for questions like 'how much louder is 40 Hz than 80 Hz?'.", "")
_t("tool:peaks", "Peaks", "Automatically finds bumps and dips and labels them with frequency and Q (sharpness).", "", "")
_t("tool:band", "Band statistics", "Drag the shaded band over a range to get its average, min, max, ripple and slope.", "", "")
_t("tool:ref", "Reference line", "A draggable level line. The readout says where the curve stays above it.", "", "")
_t("tool:mark", "Markers", "With this on, double-click the graph to pin a labeled marker on the nearest curve.", "", "")
_t("view:smoothing", "Smoothing", "Averages the curve over a small range of pitches to hide tiny wiggles.",
   "1/3 or 1/6 octave matches what ears notice.", "")
_t("view:normalize", "Normalise", "Shifts curves so a chosen point sits at 0 dB, to compare shapes rather than levels.", "", "")
_t("view:range", "dB span", "How many dB the graph shows from top to bottom.", "", "")
_t("view:contrib", "Contributions", "Shows each driver's (and port's) own share of the total sound.", "", "")
_t("view:diff", "Difference mode", "Draws other runs as the difference from the main run, so changes stand out.", "", "")
_t("drive:voltage", "Voltage", "The signal level sent to the driver. 2.83 V is the standard for sensitivity.", "", "")
_t("drive:gain", "Gain", "Turns this driver up or down in dB.", "", "")
_t("drive:delay", "Delay", "Makes this driver play later, in milliseconds. Used to line up drivers.", "", "")
_t("drive:polarity", "Polarity", "Flips the signal upside down. Useful when two drivers cancel each other.", "", "")
_t("drive:hp", "High-pass filter", "Lets high notes through and turns down very low notes.",
   "Protects the cone below the port tuning.", "")
_t("drive:lp", "Low-pass filter", "Lets low notes through and turns down high notes: makes a subwoofer only play bass.", "", "")

# ============================================================ panels, tree items, actions
_t("panel:viewport", "3D view", "Your speaker in 3D. Drag to rotate, scroll to zoom, right-drag to pan. "
   "The pink arrow is the listening axis.", "", "")
_t("panel:tree", "Project", "Everything in your design, in one list. Select an item to see and edit it.", "", "")
_t("panel:properties", "Properties", "Details of the selected item. Most values can be edited here.", "", "")
_t("panel:log", "Log", "Messages from SimCaste: what it did and anything that went wrong.", "", "")
_t("panel:analysis", "Analysis", "Graphs of your simulation results. Pick graphs on the left, tools on each graph.", "", "")
_t("panel:catalog", "Graph catalog", "All the graph types. Click one to show it in the selected panel.", "", "")
_t("panel:driver_table", "Driver list", "Every driver in the library. Click a column title to sort.", "", "")
_t("item:enclosure", "Enclosure", "The box: its type, size and volume.", "", "")
_t("item:driver", "Driver", "One driver mounted in the enclosure: which model, where, and which way it points.", "", "")
_t("item:axis", "Listening axis", "Where the listener is, as seen from the speaker.", "", "")
_t("item:probes", "Probes", "Virtual measuring points inside the box.", "", "")
_t("item:mesh", "Mesh", "How finely the air is divided up for the simulation (set on the Simulation page).", "", "")
_t("item:sweep", "Sweep", "Which frequencies are simulated (set on the Simulation page).", "", "")
_t("item:run", "Simulation run", "One finished simulation with all its results.", "", "")
_t("act:run", "Run simulation", "Starts the full 3D sound simulation of your design. It runs in the background.", "", "")
_t("act:xray", "X-ray", "Makes the box see-through so you can see inside.", "", "")
_t("act:section", "Section", "Cuts the box in half to show the inside.", "", "")
_t("act:explain", "Explain", "Click (or press F1) to explain whatever you have selected.", "", "")
_t("act:design", "Design mode", "Build and set up the speaker.", "", "")
_t("act:analysis", "Analysis mode", "Look at the simulation results.", "", "")

# words in on-screen labels -> topic (for read-only rows and metric cards)
LABEL_TOPICS = [
    ("cabinet walls", "damp:walls"), ("fs · qts", "param:Qts"), ("fs", "param:Fs_Hz"), ("qts", "param:Qts"), ("vas", "param:Vas_L"),
    ("sd ·", "param:Sd_cm2"), ("xmax", "param:Xmax_mm"), ("sensitivity", "metric:sensitivity"),
    ("f3", "metric:f3"), ("f6", "metric:f6"), ("f10", "metric:f10"), ("ripple", "metric:ripple"),
    ("max spl", "metric:max spl"), ("zmin", "metric:zmin"), ("tuning", "metric:tuning fb"),
    ("z peak", "metric:z peak"), ("max excursion", "metric:max excursion"), ("air velocity", "metric:max air velocity"),
    ("efficiency", "metric:peak efficiency"), ("net volume", "wiz:volume"), ("gross volume", "wiz:volume"),
    ("port length", "wiz:fb"), ("port diameter", "wiz:port_diameter"), ("line length", "wiz:line_length"),
    ("quarter-wave", "wiz:line_length"), ("lining", "damp:lining"), ("fill", "damp:fill"),
    ("how much", "damp:extent"), ("wall", "wiz:wall"), ("resolve up to", "mesh:f_max"),
    ("quality", "mesh:quality"), ("density", "sweep:density"), ("sphere", "sweep:sphere"), ("3d field", "sweep:snap"),
    ("from", "sweep:range"), ("to", "sweep:range"), ("model", "param:model"), ("position", "item:driver"),
    ("fires toward", "item:driver"), ("direction", "item:axis"), ("reference", "item:axis"),
]


def topic_for_label(text: str):
    low = text.lower().strip()
    for word, key in LABEL_TOPICS:
        if low.startswith(word) or f" {word}" in f" {low}":
            return key
    return None

_t("param:displacement_volume_L", "Displacement volume",
   "How much space the driver itself takes up inside the box (the magnet and basket).",
   "Add it to the box volume so the air inside stays what you designed.", "Often 1-5 L for big woofers.")
_t("param:f_low_Hz", "Low corner (compression driver)",
   "The lowest pitch a compression driver plays comfortably. Below it, it gets quiet and can be damaged.",
   "Keep the crossover well above it.", "")
_t("param:f_high_Hz", "High corner (compression driver)", "The highest pitch the compression driver reaches.", "", "")


# ============================================================ brief tooltips (acronyms decoded)
SHORT = {
    "param:Fs_Hz": "Fs = free-air resonance frequency",
    "param:Re_ohm": "Re = voice-coil DC resistance",
    "param:Le_mH": "Le = voice-coil inductance",
    "param:Qms": "Qms = mechanical Q (suspension damping)",
    "param:Qes": "Qes = electrical Q (motor damping)",
    "param:Qts": "Qts = total Q (overall resonance control)",
    "param:Vas_L": "Vas = air volume as springy as the suspension",
    "param:Sd_cm2": "Sd = effective cone (piston) area",
    "param:Mms_g": "Mms = moving mass, including air load",
    "param:Mmd_g": "Mmd = moving mass of the diaphragm only",
    "param:Cms_mm_per_N": "Cms = suspension compliance (softness)",
    "param:Bl_Tm": "Bl = force factor (motor strength)",
    "param:Rms_kg_s": "Rms = mechanical resistance (losses)",
    "param:Xmax_mm": "Xmax = maximum linear cone travel (one way)",
    "param:Xmech_mm": "Xmech = mechanical travel limit",
    "param:power_aes_W": "AES = Audio Engineering Society power test",
    "param:sensitivity_dB": "SPL at 1 W (or 2.83 V), 1 m",
    "param:nominal_impedance_ohm": "Rated impedance (4, 8 or 16 Ω)",
    "param:EBP": "EBP = efficiency-bandwidth product (Fs / Qes)",
    "param:pwt_sensitivity_dB": "PWT = plane-wave tube",
    "graph:spl": "SPL = sound pressure level (loudness)",
    "graph:gd": "Delay of each frequency, in ms",
    "graph:spin": "CTA-2034-A spinorama directivity curves",
    "graph:er": "Reflections off floor, ceiling and walls",
    "graph:di": "DI = directivity index",
    "graph:beam": "Coverage angle at −6 dB",
    "graph:nyquist": "Impedance as R + jX (resistance + reactance)",
    "graph:x": "Peak cone travel vs Xmax",
    "graph:port_mach": "Port speed as % of the speed of sound",
    "graph:etc": "ETC = energy-time curve",
    "graph:csd": "CSD = cumulative spectral decay",
    "graph:csd_map": "CSD = cumulative spectral decay (image)",
    "graph:maxspl": "Max SPL before a limit is reached",
    "graph:field": "3D sound-pressure field slice",
    "metric:f3": "F3 = −3 dB bass extension",
    "metric:f6": "F6 = −6 dB bass extension",
    "metric:f10": "F10 = −10 dB bass extension",
    "metric:tuning fb": "fb = port / line tuning frequency",
    "metric:zmin": "Zmin = lowest impedance",
    "metric:z peak": "Impedance peak = a resonance",
    "type:tl": "TL = transmission line",
    "type:paraflex": "Two quarter-wave lines sharing a mouth",
    "drive:hp": "HP = high-pass filter",
    "drive:lp": "LP = low-pass filter",
    "tool:ab": "Two cursors with differences",
}


def brief(key: str) -> str:
    """One-line tooltip: the acronym decoded, or the topic's title."""
    if key in SHORT:
        return SHORT[key]
    title = T.get(key, ("",))[0]
    return title


# toolbar / menu actions
_t("act:wizard", "New design wizard", "A step-by-step guide that designs an enclosure for you: pick an enclosure type and a driver, "
   "move a few sliders while watching the predicted sound, and it sizes everything.", "The easiest way to start.", "")
_t("act:edit_design", "Edit design", "Reopens the design wizard on this design to change its drivers, box, port or "
   "crossover.", "Shows every number before and after, then keeps your crossover parts and settings.",
   "")
_t("act:new", "New project", "Starts an empty project.", "", "")
_t("act:open", "Open project", "Opens a saved SimCaste project (.ssim file) with its designs and results.", "", "")
_t("act:save", "Save project", "Saves the design and all simulation results in one .ssim file.", "", "")
_t("act:iso", "3D view", "Turns the view to a 3/4 angle from the front, so you see the front, side and top at once.", "", "")
_t("act:front", "Front view", "Looks straight at the front panel (the baffle).", "", "")
_t("act:top", "Top view", "Looks down on the speaker from above.", "", "")
_t("act:side", "Side view", "Looks at the speaker from the side, good for seeing folds and lines.", "", "")
_t("act:fit", "Fit to window", "Zooms so the whole speaker fills the view.", "", "")
_t("act:add_driver", "Add driver", "Choose a driver model, then click the panel in the 3D view where it should be mounted.",
   "Clicking inside an existing hole centers the driver on that hole.", "")
_t("act:cancel", "Stop simulation", "Stops a simulation that is running. Nothing is saved from that run.", "", "")

SHORT.update({
    "act:wizard": "Design an enclosure step by step", "act:new": "Start an empty project",
    "act:open": "Open a .ssim project", "act:save": "Save design + results",
    "act:iso": "3/4 view", "act:front": "Look at the baffle", "act:top": "Look from above",
    "act:side": "Look from the side", "act:fit": "Zoom to fit", "act:xray": "See through the enclosure",
    "act:section": "Cut the enclosure in half", "act:add_driver": "Mount a driver on a panel",
    "act:run": "Start the 3D simulation", "act:cancel": "Stop the simulation",
    "act:design": "Build and set up the speaker", "act:analysis": "Explore the simulation results",
    "act:explain": "Explain what you picked (F1)",
    "place:free": "No walls nearby (4π)", "place:floor": "Floor reflection: about +6 dB bass",
    "place:floor_back": "Floor + wall: up to +12 dB bass", "place:corner": "Three surfaces: up to +18 dB bass",
    "type:sealed": "Air-tight enclosure: tight, accurate bass", "type:ported": "Tuned port adds deep bass",
    "type:bandpass4": "Two chambers, only the port plays", "type:passive": "Motorless cone tunes the box",
    "view:smoothing": "Average out small wiggles", "view:normalize": "Shift curves to compare shapes",
    "view:range": "Vertical scale of the graphs", "view:contrib": "Each driver's own share",
    "view:diff": "Show changes vs the main run",
    "drive:voltage": "Signal level (2.83 V = standard)", "drive:gain": "Level trim in dB", "drive:delay": "Play later, in ms",
    "drive:polarity": "Flip the signal upside down",
    "sweep:range": "Lowest and highest frequency", "sweep:density": "Frequencies per octave",
    "mesh:quality": "Finer = more accurate, slower",
})


# para-flex wizard controls
_t("wiz:f_htr", "High tuning (short line)",
   "The front of the cone feeds a short channel. Like blowing across a short bottle, it rings at a high note: "
   "this sets that note.", "It fills in the upper bass, above the long line's tuning.",
   "Usually 1.5 to 2 octaves above the low tuning (about 3 to 4 times the frequency).")
_t("wiz:pf_fold", "Long-line folding",
   "The long line is too long to fit straight, so it is folded. Shelves fold it back and forth like a "
   "zig-zag lying down; the serpentine folds it up and down like a snake standing up.",
   "Same sound idea, different cabinet shape: shelves suit deep boxes, the serpentine suits taller ones.", "")
_t("wiz:pf_orientation", "Orientation",
   "Which way the driver points inside the box. Firing down puts the shared mouth at the bottom (near the "
   "floor, good for subs); firing up puts it at the top (closer to your ears, good for mids and tops).",
   "The floor helps bass; height helps clarity.", "")
SHORT.update({"wiz:f_htr": "Short line (HTR) tuning", "wiz:pf_fold": "How the long line folds",
              "wiz:pf_orientation": "Driver up or down; mouth position"})


# parameter sweeps
_t("sweep:param", "Parameter sweep",
   "Instead of guessing, let SimCaste try several versions: pick one value (a line length, the box depth, "
   "a port tuning), a range and how many steps. It simulates each version and lays the results on top of "
   "each other in Results, so you see exactly what that value changes.",
   "It answers 'what if it were a bit longer?' without building anything.",
   "Each step is a full simulation, so 4 steps take about 4 times as long as one run.")
_t("sweep:steps", "Steps", "How many versions to simulate, evenly spaced from 'From' to 'To'.", "",
   "3 to 5 steps usually show the trend clearly.")
SHORT.update({"sweep:param": "Value to step over several runs", "sweep:steps": "Number of versions"})


# pressure field in the Design view
_t("field:show", "Pressure field",
   "Sound is the air being squeezed and stretched very fast. This shows that squeezing as color, in slow motion: "
   "pink is air pushed together (higher pressure), blue is air pulled apart (lower pressure), black is calm. "
   "Watch the colors swing back and forth: that is the sound wave moving.",
   "You can see where the box works hard: standing waves in a line, the port 'breathing', or a corner that "
   "rings at one note.",
   "Inside a box the pressure is usually far higher than outside, so pick 'Scale: radiated wave' to see the "
   "sound leaving the box.")
_t("field:freq", "Frequency",
   "Which note (pitch) you are looking at. Low numbers are deep bass, high numbers higher notes. Slide it to "
   "watch the patterns change: at some notes the air inside settles into fixed patterns (standing waves).",
   "Resonances in the graphs show up here as strong, simple patterns.", "")
_t("field:mode", "Section or walls",
   "A section is a flat slice through the air, like cutting a cake to see inside. 'Inside walls' paints the "
   "pressure onto the inner surfaces of the box instead, with the box cut in half so you can look in.", "", "")
_t("field:scale", "Color scale",
   "Sets how strong a pressure counts as 'full red'. Inside the box: tuned to the air inside. Radiated wave: "
   "tuned to the much weaker sound outside, so the waves leaving the box become visible (the inside then "
   "looks saturated).", "", "")
_t("field:sweep", "Sweep",
   "Plays through the frequencies one after another, one wave cycle each, like a slow movie of the box from "
   "deep bass upward.", "", "")
SHORT.update({"field:show": "Animate the pressure from the last run", "field:freq": "Pitch to look at",
              "field:mode": "Slice through the air or paint the walls", "field:scale": "What counts as full color",
              "field:sweep": "Step through the frequencies"})


_t("sim:gpu", "Use the NVIDIA GPU",
   "A graphics card is a chip with thousands of tiny calculators. The hardest step of the simulation (solving a "
   "huge set of equations at each group of frequencies) can run on it much faster than on the main processor.",
   "On a typical para-flex run the solving step drops from about a minute to about ten seconds, with identical results.",
   "Needs an NVIDIA card and the installer's 'NVIDIA GPU acceleration' option.")
