"""Help for the large-signal features (improvement plan Phase 2): the large-signal analysis, the drivers' large-signal
data, port compression and band-stop cavities. Glossary terms for them too."""
from ..explain_kb import T, _t
from . import add, related
from .theory import GLOSSARY

NEW = [
    ("act:large_signal", "Large-signal behaviour", "Distortion, compression, cone drift and heating when the speaker "
                                                   "is played loud, from the run you already have."),
    ("ls:data", "Large-signal data", "How a driver's force factor, suspension stiffness and inductance change as the "
                                     "cone moves, and how its coil heats."),
    ("ls:port", "Port compression", "A port loses output at high air speed: the air jets out of its ends and the "
                                    "energy is lost."),
    ("ls:distortion", "Reading the distortion graphs", "What THD, harmonics, intermodulation and compression mean and "
                                                       "what values are normal."),
    ("wiz:cavity", "Band-stop cavity", "A small closed box joined to a line by a neck, tuned to cancel one unwanted "
                                       "line resonance."),
]
for key, title, plain in NEW:
    if key not in T:
        _t(key, title, plain, "", "")

PAGES = {
    "act:large_signal": ("Distortion, compression, DC offset and heating at high level, from this run.", """
## What it does
The normal results are **small-signal**: they assume the driver behaves the same at any level. Real drivers do not. Push hard and the coil leaves the magnet gap (less force), the spider and surround stiffen, the inductance shifts with the cone, the coil heats up and its resistance rises, and the air in a port starts to jet. The sound gets louder more slowly than the input (compression) and picks up new frequencies that were not in the signal (distortion).

**Analysis ▸ Large-signal behaviour** runs the drivers as nonlinear machines against the box you simulated. Nothing is solved again: the acoustic load each cone sees (every box, port and line resonance) comes from the stored run, fitted once as a compact model (a few seconds, cached with the run).

## The analyses
- **Distortion at one level**: a sine stepped through the band at the chosen amplifier voltage. SPL against the linear prediction, THD and the harmonics H2 to H5, how far the cone's rest position drifts (DC offset), peak excursion against Xmax, coil current, port air speed.
- **Compression vs level**: the same at several voltages. How many dB the output falls short of the linear prediction as the level rises.
- **Max SPL at a THD limit**: per frequency, the loudest output before THD reaches the limit (or the amplifier runs out).
- **Intermodulation**: a low tone and a quieter high tone (4:1, IEC 60268-5); the sidebands the low tone puts on the high one.
- **Multitone**: many tones at once, like music; everything between the tones is distortion.
- **Pink noise**: coil heating over time and the power compression it causes.
- **Listen**: a music clip through the model, written as WAV files: linear, with everything, and each effect alone. The result opens as a player in the window: one button per version, and switching while it plays carries on from the same moment, so you can A/B the clean and the distorted speaker. Pick the sound output under Settings ▸ Audio.

## Where to find it
**Analysis** tab, bottom of the left column: **Deeper analysis ▸ Large-signal behaviour…** (also in the Analysis menu). It works on the run shown in the graphs.

## How to read the results
- **THD** (total harmonic distortion) in % or dB below the fundamental. Below 1 % (−40 dB) is clean for most listening; 3 % is clearly audible on pure tones, less on music; 10 % is the usual "this is the limit" figure for bass. Low frequencies tolerate more than the midrange, where the ear is most sensitive.
- **H2 vs H3**: a second harmonic (H2) is an octave up and sounds "warm"; it comes from lopsided behaviour (a motor or suspension that is not symmetric). H3 and higher odd harmonics sound harsher; they come from symmetric limits (the coil leaving the gap evenly on both sides).
- **Compression**: dB the output falls short of the linear prediction. 1 dB is the usual onset; 3 dB means the extra power is mostly turned into heat and distortion.
- **DC offset**: the cone's rest position drifting at high level. Over about 10 to 15 % of Xmax it pushes the cone toward one end of its travel and distortion rises quickly.
- **Max SPL at a THD limit**: the honest maximum loudness, per frequency. Compare with the small-signal **Max SPL** graph, which only stops at Xmax and the power rating.
- **Port compression**: the bass output that goes missing when the port air jets at high speed. Above about 17 m/s (peak) a port also starts to chuff (audible noise).

## Why it matters
Every speaker is designed at some level and played at another. The small-signal graphs show how a design sounds quietly; this shows what happens when it is turned up: where the bass runs out, which driver limits first, whether the port or the cone is the bottleneck, and how much amplifier power is actually useful. It is the difference between "the graph says 110 dB" and "it plays 104 dB cleanly".

## What it needs
Each driver's **large-signal data** ([[ls:data]]): curves of Bl, Kms and Le against excursion and its thermal constants. Without them a driver stays linear; tick **Estimate missing curves** to use generic shapes from Xmax, clearly marked ESTIMATED. Port compression ([[ls:port]]) needs a wizard ported or bandpass design.

> Harmonics above the run's top frequency are not known (the run did not solve there), so THD counts only those below it. Keep the band well below the run's top frequency.
"""),
    "ls:data": ("Bl, Kms and Le against excursion, plus the coil's thermal constants.", """
## What the curves are
- **Bl(x)**: the motor's force factor as the coil moves. It falls as the coil leaves the gap; a symmetric drop makes odd harmonics (H3), a lopsided one even harmonics (H2) and DC offset.
- **Kms(x)**: the suspension's stiffness. It rises toward the end of travel; an asymmetric suspension pushes the cone's rest position toward the softer side at high level.
- **Le(x)** (and L2, R2): the coil's inductance changes with its position; this makes distortion at higher frequencies and a reluctance force.
- **Thermal**: Rtv and Ctv (coil to magnet), Rtm and Ctm (magnet to air). The coil's resistance rises 0.39 % per kelvin (copper), so a hot coil plays quieter.

## Where the data comes from
Measured large-signal data comes from a Klippel LSI or similar and is often printed in reviews. In the driver library's **Large signal** group you can type polynomial coefficients, import a CSV of curves (x in mm with Bl, Kms or Cms, Le columns; units in the header), or use **Estimate** for generic shapes from Xmax:
Bl down to 82 % at Xmax, Kms four times as stiff at Xmech (or 2 × Xmax), a typical Le slope, thermal constants from the power rating.
Estimated curves are labelled ESTIMATED everywhere: they show the kind of behaviour, not this driver's.

## Units and scaling
The curves are scaled so that their value at rest equals the driver's T/S value (a warning appears when they differ by more than 10 %). Outside the measured range the curves continue straight, and results that drive the cone there are flagged.
"""),
    "ls:port": ("At high air speed a port's ends make a jet that wastes energy: less output and tuning shifts.", """
## Why ports compress
Air leaving a port at high speed does not turn the corner at its ends smoothly: it separates into a jet, and the jet's energy is lost (and it can chuff). The loss grows with the speed, so the port's resistance rises with level:

R(v) = R_lin + K ρ |v| / (2 A)

K is the loss coefficient of the ends: about **1.5** for sharp edges, **0.8** for a small flare, **0.3** for generously flared ends. At the tuning frequency the port does most of the work, so the output there falls short of the linear prediction by a few dB at high level, and the impedance dip at fb gets shallower.

## How SimCaste models it
A massless, weightless "plug" is placed across the port. With no loss it moves exactly as the air did in the run, so the small-signal result is unchanged. In the large-signal analysis the plug feels the jet loss, which acts back on the cone and the box. The plug's own load comes from the 1D duct model of the wizard design; the cone's load, and everything the run solved, is kept.

## Limits
- Wizard ported and bandpass designs only. An imported CAD file has no known duct to put the plug in.
- K is a single number for both ends. Real flares differ between the inside and the outside end.
- Chuffing noise itself, a broadband sound from turbulence, is not modelled. Above about 17 m/s rms it is likely.
"""),
    "ls:distortion": ("THD, harmonics, intermodulation, compression and DC offset: what they mean and normal values.", """
## The numbers
- **THD** (total harmonic distortion): the harmonics' total level as a percentage of the fundamental. Bass drivers near their limits reach 3-10 %; 10 % is a common limit for "Max SPL".
- **H2, H3, ...**: each harmonic's own level. H2 comes from asymmetry (Bl or Kms lopsided, Le slope); H3 from symmetric limits (both ends stiffen or lose force).
- **Intermodulation**: a low tone moving the cone changes how it plays a higher tone. The sidebands (f2 ± f1, f2 ± 2 f1) sound worse than harmonics because they are not musically related.
- **Compression**: how many dB the output is below what the linear model predicts at the same voltage. A heated coil, a stiffening suspension, a falling Bl and a jetting port all add to it.
- **DC offset**: the cone's average position moving away from rest at high level. It reduces the travel left on one side and can run away (a driver "jumping out").

## Reading the graphs
Compare with the linear prediction (dashed) first: where they part, the driver has reached its limit. Peak excursion with Xmax marked shows where the motor is the limit; port air speed shows where the port is.
"""),
    "wiz:cavity": ("A Helmholtz resonator on the line, tuned to cancel one of its pipe harmonics.", """
## Why
A quarter-wave line (transmission line, para-flex) has its useful resonance at the bottom and odd harmonics above it, at about 3, 5, 7 times that frequency. They come out of the mouth as peaks and dips above the bass band. A band-stop cavity removes one.

## How it works
A closed box joined to the line by a short neck is a Helmholtz resonator. At its tuning frequency it offers almost no resistance to air going in and out, so it holds the line's pressure near zero where it joins. The wave beyond that point carries almost nothing at that frequency: a deep, narrow notch. It works best at a pressure maximum of the harmonic, for the 3rd harmonic two thirds of the way along the line from its closed end. **Suggest** uses that position and the harmonic's frequency.

## Building it
SimCaste puts the cavity on the outside of a side wall: a small box glued on airtight, with a neck through the wall (a short tube into the box, or just a hole). The build plans and cut list include its boards and the neck hole. Tuning: f = c / 2π · √(A / (V · L_eff)), with L_eff the neck length plus end corrections (0.85 and 0.61 times its radius).

> A neck with a small radius makes a narrower, deeper notch but loses more in the neck. Stuffing in the cavity broadens and weakens the notch.
"""),
}
for key, (tip, body) in PAGES.items():
    add(key, tip, body)

related("act:large_signal", "ls:data", "ls:port", "ls:distortion", "graph:maxspl", "graph:x", "act:tolerance")
related("ls:data", "act:large_signal", "ls:distortion", "act:library")
related("ls:port", "act:large_signal", "graph:port_v", "ls:distortion")
related("ls:distortion", "act:large_signal", "ls:data", "ls:port")
related("wiz:cavity", "graph:spl", "act:plans")

GLOSSARY.update({
    "THD": ("Total harmonic distortion: the harmonics' total level as a percentage of the note played.",
            "ls:distortion"),
    "Harmonic distortion": ("New tones at 2, 3, 4... times the frequency played, made by a nonlinear driver.",
                            "ls:distortion"),
    "Intermodulation": ("Distortion where one tone changes how another is played, making sum and difference "
                        "tones.", "ls:distortion"),
    "Large signal": ("Behaviour at high level, where a driver's properties change with how far the cone moves "
                     "and how hot the coil is.", "act:large_signal"),
    "Bl(x), Kms(x), Le(x)": ("How the force factor, suspension stiffness and coil inductance change with the "
                             "cone's position.", "ls:data"),
    "DC offset": ("The cone's average position drifting away from rest when playing loud.", "ls:distortion"),
    "Power compression": ("Output falling short of the input at high level, mainly because the coil heats and "
                          "its resistance rises.", "ls:distortion"),
    "Port compression": ("A port losing output at high air speed because air jets out of its ends.", "ls:port"),
    "Loss coefficient": ("K: how much of the air's kinetic energy a port's ends lose (1.5 sharp, 0.3 well "
                         "flared).", "ls:port"),
    "Band-stop cavity": ("A Helmholtz resonator on a line, tuned to cancel one line resonance.", "wiz:cavity"),
    "Pipe harmonic": ("A line's resonances above its fundamental, at about 3, 5, 7... times it.", "wiz:cavity"),
    "Auralisation": ("Listening to a simulation: music played through the model and written as a sound file.",
                     "act:large_signal"),
    "Vector fitting": ("A method that turns sampled frequency data into a small set of resonances (a model a "
                       "time simulation can use).", "act:large_signal"),
    "Passivity": ("A model that cannot create energy. The fitted box load is kept passive so a simulation of it "
                  "stays stable.", "act:large_signal"),
})
