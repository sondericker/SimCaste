"""Help for the Measure workspace: MLS measurement, the capture dialog, gating, calibration and the measurement graphs,
plus the "How MLS measurement works" guide."""
from ..explain_kb import T, _t
from . import add, related

NEW = [
    ("guide:mls", "How MLS and sweep measurement works",
     "How SimCaste measures a real loudspeaker with a maximum length sequence: the signal, the maths that turns a "
     "recording into an impulse response, gating, averaging and good practice."),
    ("act:measure", "Measure", "Opens the Measure workspace: measure real loudspeakers with a microphone and analyse "
                               "the results."),
    ("panel:measure", "Measure workspace", "Real measurements (MLS captures or imported impulse responses) shown with "
                                           "the same graph panels and tools as Analyze."),
    ("meas:pick", "Measurement", "Which measurement the graphs show, and renaming or deleting it."),
    ("meas:new", "New measurement", "Play a maximum length sequence through your speaker and record it with a "
                                    "microphone to get its impulse response."),
    ("meas:import", "Import impulse response", "Load an impulse response saved as a WAV file (from SimCaste or another "
                                               "measurement program)."),
    ("meas:export", "Export measurement", "Save the impulse response as WAV, or the frequency response as FRD or CSV "
                                          "for crossover tools."),
    ("meas:compare", "Compare measurements", "Overlay other measurements on the graphs, for example on- and off-axis "
                                             "or before and after a change."),
    ("meas:sim", "Compare with simulation", "Overlay a simulation run's predicted response on the measured one."),
    ("meas:gate_auto", "Automatic gate", "End the time window just before the first reflection arrives, so the "
                                         "response shows the speaker and not the room."),
    ("meas:gate_length", "Gate length", "How long after the first arrival the time window stays open."),
    ("meas:gate_pre", "Before onset", "How long before the first arrival the window opens."),
    ("meas:gate_taper", "Fade-out", "How much of the window is used for a smooth fade instead of a hard cut."),
    ("meas:mic_cal", "Microphone", "The measurement microphone used, with its calibration file: SimCaste removes the "
                                   "microphone's own response from the measurement."),
    ("meas:level_offset", "Level offset", "A fixed number of dB added to every level, for example to read approximate "
                                          "SPL."),
    ("cap:output", "Output", "The sound card output (and channel) that feeds the amplifier and speaker."),
    ("cap:input", "Input", "The sound card input (and channel) the measurement microphone is plugged into."),
    ("cap:reference", "Loopback reference", "A second input wired straight from the output, used to remove the sound "
                                            "card's delay so the time of flight is exact."),
    ("cap:rate", "Sample rate", "How many samples per second the sound card plays and records."),
    ("cap:length", "MLS length", "The length of one period of the sequence: longer catches longer room decays and "
                                 "gives finer frequency detail."),
    ("cap:averages", "Averages", "How many periods are recorded and averaged: each doubling lowers the noise by 3 dB."),
    ("cap:level", "Level", "How loud the sequence is played, in dB below the sound card's full scale."),
    ("cap:check", "Check level", "Plays a short burst and shows the microphone level, so you can set the gain before "
                                 "measuring."),
    ("cap:measure", "Measure", "Plays the sequence, records it and computes the impulse response."),
    ("graph:m_dashboard", "Measurement summary", "The quality of the measurement at a glance: signal to noise, input "
                                                 "level, gate, delay and reverberation."),
    ("graph:m_spl", "Measured frequency response", "How loud the speaker is at each frequency, from the gated (near "
                                                   "anechoic) part of the measurement, with the in-room response too."),
    ("graph:m_snr", "Signal vs noise", "The measured response and the noise that remained after averaging, at every "
                                       "frequency."),
    ("graph:m_impulse", "Measured impulse response", "The speaker's reaction to a single click, as measured, with the "
                                                     "gate window drawn over it."),
    ("graph:m_ir_db", "Impulse envelope (dB)", "The whole measured period on a dB scale: direct sound, reflections, "
                                               "room decay and the noise floor."),
    ("graph:m_schroeder", "Energy decay (Schroeder)", "How the sound energy in the room dies away, the basis for "
                                                       "reverberation times."),
    ("graph:m_rt60", "Reverberation time (RT60)", "How long the room takes for sound to die away by 60 dB, in octave "
                                                  "bands."),
    ("graph:m_spectrogram", "Spectrogram", "How each frequency starts and dies away over the first few hundred "
                                           "milliseconds, as a colour map."),
    ("graph:m_spec3d", "Spectrogram (3D)", "The spectrogram as a 3D landscape you can orbit: frequency across, time "
                                           "going back, level as height."),
]
for key, title, plain in NEW:
    if key not in T:
        _t(key, title, plain, "", "")

# ============================================================================== the guide
add("guide:mls", "How MLS measurement works: the signal, the maths, gating, averaging and good practice.", """
## The idea in one paragraph
To measure a loudspeaker you want its **impulse response**: what comes out when you feed it a single, infinitely short click. Everything else (frequency response, phase, waterfall, reverberation time) can be computed from it. A real click is useless, though: so short it carries almost no energy, and the result drowns in noise. An **MLS** (maximum length sequence) solves this. It sounds like loud white noise, so it carries a lot of energy, but it has a hidden mathematical structure that lets SimCaste turn the recording back into the exact impulse response.

@img concept_mls | One period of an MLS (left), its perfectly flat spectrum (middle), and its autocorrelation: a single spike.

## What an MLS is
An MLS of **order N** comes from an N-bit shift register with feedback. Every clock tick it shifts one bit along and feeds back a combination of some of its bits. With the right feedback taps the register walks through every possible non-zero state before repeating, so the output repeats every **L = 2^N − 1** samples. Mapped to +1 and −1, that bit stream is the MLS.

It has two near-magical properties:
- **A flat spectrum.** Every frequency gets exactly the same energy, like ideal white noise, but with no random dips.
- **A perfect autocorrelation.** Compare the sequence with shifted copies of itself, and it matches perfectly (score L) at zero shift and scores exactly −1 at every other shift. It is a spike.

## From the recording to the impulse response
SimCaste plays the MLS repeatedly. Once the speaker and room have settled, each recorded period is the MLS **circularly convolved** with the impulse response h. Correlating the recording with the original sequence undoes that convolution, because of the spike-like autocorrelation:

**correlation = (L + 1) · h − sum(h)**, so **h = (correlation + sum) / (L + 1)**

This is exact. There is no window, no division by small numbers and no regularisation. SimCaste computes the correlation with fast Fourier transforms (a few milliseconds even for a million samples).

Two practical consequences:
- **Latency doesn't matter.** A delay in the sound card or the air just shifts the impulse response along in time. It never smears it.
- **The period must be longer than the response.** Anything still ringing when the next period starts (a long room decay) wraps around to the start: **time aliasing**. Choose an MLS length longer than the room's reverberation time. 2^16 − 1 samples at 48 kHz is 1.37 s, plenty for most rooms.

## Averaging and signal-to-noise
Noise in the room isn't correlated with the sequence, so the correlation spreads it evenly over the whole period instead of concentrating it. Averaging A periods before the correlation lowers the noise by **10 · log10(A) dB**: 4 averages give 6 dB, 16 give 12 dB. SimCaste also keeps the difference between the periods, which tells it how much noise is left. That is the dotted noise curve on the frequency response graph and the **Signal vs noise** graph.

## Gating: hearing the speaker, not the room
At your microphone the speaker's own sound arrives first, then reflections from the floor, walls and ceiling. In the impulse response they're separated in time. Cutting the response off (**gating**) just before the first reflection leaves the speaker on its own: a **quasi-anechoic** measurement, as if you had an anechoic chamber.

The price is low-frequency detail. A gate of T seconds can't resolve frequencies below about **1/T**: a 5 ms gate is valid above about 200 Hz. The frequency response graph shades the region below that limit. Ways to push it lower:
- **Measure further from the floor and walls**, for example with the speaker raised on a stand, so the first reflection arrives later.
- **Use a near-field measurement** for the bass (microphone almost touching the cone or port), then splice the two.
- Compare with the **in-room (ungated)** curve, which shows the bass in your room, room modes included.

SimCaste's automatic gate looks for the first reflection in the impulse response and ends the window just before it, with a short fade-in before the onset and a smooth fade-out.

## Good practice
1. **Set up**: microphone at the listening axis (tweeter height for a 2-way, about 1 m away), speaker on a stand away from walls. Use the crossover: never feed a tweeter the full-range MLS.
2. **Start quiet**: level −30 dBFS, then **Check level** and raise it until the input peak sits between about −20 and −6 dBFS. Clipping ruins the measurement.
3. **Measure** with 4 averages (more in a noisy room).
4. **Check the summary**: signal to noise above 40 dB (60 dB is excellent), no clipping, a sensible gate.
5. **Load your microphone's calibration file**, if it has one, under Calibration.

## The other method: logarithmic sine sweeps
SimCaste also measures with an **exponential (logarithmic) sine sweep**, Farina's method: a pure tone that glides from low to high, spending the same time in every octave. Its **inverse filter** is the sweep reversed in time with its level tilted by −6 dB per octave, so the sweep convolved with it is a single impulse. Convolving the *recording* with the inverse filter gives the impulse response.

The clever part: because the frequency rises exponentially, the speaker's **harmonic distortion** (2nd, 3rd ... harmonics) comes out as separate impulse responses *before* the main one, each a fixed time earlier (T · ln k / ln(f2/f1)). SimCaste cuts them out: the main response is free of distortion, and the harmonic responses become the **Harmonic distortion** graph (THD and H2-H5).

**MLS or sweep?**
- **Sweep**: measures distortion; more robust when the speaker is driven hard (distortion doesn't pollute the response); gentler on tweeters (most energy at the low end). Allow enough silence after each sweep for the room to decay.
- **MLS**: quick, very robust against background noise for a given length, exact for linear systems.

## Combining measurements
- **Average** several microphone positions: **RMS (power)** averaging is the usual spatial average for a listening area; **vector** averaging aligns the impulse responses at their arrival first and keeps the phase.
- **Merge near field + far field**: a near-field measurement (microphone a few millimetres from the cone or port) has almost no room in it and gives the true bass; a gated far-field measurement gives everything above its gate limit. SimCaste level-matches the two around a splice frequency and cross-fades them. Note that the near field lacks the baffle step (the speaker's loss of bass as sound wraps around the cabinet), so the merged bass reads about 3-6 dB high relative to the far field in 4π space; compare with a simulation to see the expected step.

RMS averages and merges have a magnitude only, so their impulse response is the **minimum-phase** one with that magnitude.

## Limitations
- **Distortion shows up as spikes.** MLS assumes the system is linear. A speaker driven hard produces distortion that the correlation turns into small spurious spikes spread through the impulse response. Keep the level moderate.
- **One sound card.** Play and record on the same device (one clock). Separate devices drift apart and smear the result.
- **Level is relative.** 0 dB means the output reaches the input at full scale. Use **Level offset** to align with a known SPL if you want absolute numbers.
- Logarithmic sine sweeps are an alternative method that separates distortion from the response; MLS is faster, more robust to background noise for its length, and exact for linear systems.
""")
related("guide:mls", "panel:measure", "meas:new", "meas:gate_auto", "cap:averages", "graph:m_spl", "graph:m_impulse")

PAGES = {
    "act:measure": ("The Measure workspace: real measurements with a microphone (Ctrl+4).", """
## What it does
Opens the [[panel:measure|Measure workspace]]: make MLS measurements with your sound card and a measurement microphone, or import impulse responses, and analyse them with the same graphs and tools as Analyze.

The four workspaces: **Design** the speaker, **Simulate** it, **Analyze** the simulation, and **Measure** the real thing. See [[guide:mls]].
"""),
    "panel:measure": ("Measurements analysed with the same graph panels and tools as Analyze.", """
## The parts
- **Left**: the measurement shown, **New measurement…**, **Import WAV…**, **Export**, rename and delete; other measurements to **compare**; a simulation run to compare with; and the graph list.
- **Centre**: the same tiled graph panels as Analyze, with layouts, presets, cursors, markers, A|B, Peaks, Band and Ref.
- **Right**: display options, the **gate** (time window) of the selected measurement, **calibration** (microphone file and level offset), and markers.

## What you need
A sound card with an input and an output (a USB audio interface is best), an amplifier, and a measurement microphone (an omnidirectional one, ideally with a calibration file). A USB measurement microphone also works, as the input with a separate output device, but then playback and recording run on two different clocks, which can smear the result slightly (see [[guide:mls]]). One interface for both is better.

## Saved with the project
Measurements are stored inside the .ssim file, with their gates. The microphone calibration and level offset are project settings.
"""),
    "meas:pick": ("Choose, rename or delete the measurement the graphs show.", """
## In plain words
The graphs show this measurement. **Rename…** gives it a helpful name (for example "woofer, 1 m, on axis"). **Delete** removes it from the project; this can't be undone.
"""),
    "meas:new": ("Measure with a maximum length sequence: devices, level check, then Measure.", """
## Step by step
1. Choose the **output** that feeds your amplifier and the **input** with the microphone (and their channels).
2. Keep the defaults to start: 48 kHz, an MLS of 2^16 − 1 (1.37 s), 4 averages, level −20 dBFS.
3. Press **Check level**. Raise the level (or the microphone gain) until the input peak is between about −20 and −6 dBFS, without clipping.
4. Name the measurement and press **Measure**.

SimCaste plays the sequence, records it, averages the periods and computes the impulse response. All the graphs update. See [[guide:mls]] for what happens inside.

## Safety
MLS is loud broadband noise. Start quiet, protect tweeters with a crossover (never feed a tweeter full-range MLS), and protect your ears.
"""),
    "meas:import": ("Load an impulse response from a WAV file.", """
## In plain words
Any impulse response saved as a WAV file works: one exported from SimCaste, or from REW, ARTA, HOLMImpulse and similar programs. SimCaste uses the first channel and the file's sample rate, then gates and analyses it like its own measurements.

Imported responses have no noise estimate, so the noise curve and the **Signal vs noise** graph aren't available for them.
"""),
    "meas:export": ("Save the impulse response (WAV) or the gated frequency response (FRD, CSV).", """
## The formats
- **WAV**: the full impulse response (normalised, 32-bit float), to use in other measurement programs.
- **FRD**: frequency, dB and phase of the gated response, the format crossover tools such as VituixCAD and XSim read.
- **CSV**: frequency, gated level, phase and the in-room level, for spreadsheets.

The FRD and CSV files include your microphone calibration and level offset.
"""),
    "meas:compare": ("Overlay other measurements: on/off axis, before/after, different positions.", """
## In plain words
Tick measurements to draw them on top of the selected one, in their own colours. Each uses its own gate. **Show overlays as differences** (right panel) draws them relative to the selected one, which makes small changes easy to see.
"""),
    "meas:sim": ("Overlay a simulation run's predicted response on the measured one.", """
## In plain words
Pick one of the project's simulation runs and its on-axis prediction appears on the measured **Frequency response** graph, dashed. The prediction is shifted in level to match the measurement in the middle of the valid band (the shift is shown in its name), because the measurement's absolute level depends on your amplifier and microphone gain.

Differences to look for: room effects below the gate limit, baffle-edge ripples, driver break-up, and an enclosure that's tuned differently from the plan.
"""),
    "meas:gate_auto": ("Ends the window just before the first reflection.", """
## In plain words
SimCaste looks for the first reflection in the impulse response (a jump back up in the envelope after the direct sound) and closes the window just before it. If none is found, as in an anechoic chamber or a loopback test, it uses 20 ms.

Turn it off to set the length yourself, for example to compare measurements with the same gate. See [[guide:mls]].
"""),
    "meas:gate_length": ("Window length after the first arrival. Longer = valid to lower frequencies.", """
## The trade-off
A gate of T seconds resolves frequencies down to about **1/T**: 5 ms → 200 Hz, 10 ms → 100 Hz. Longer gates let more reflections in, which show up as ripples in the response.
"""),
    "meas:gate_pre": ("How long before the first arrival the window opens (a short fade-in).", """
## In plain words
The window starts a little before the first arrival with a short fade-in, so the start of the impulse response isn't cut. 0.5 ms is typical.
"""),
    "meas:gate_taper": ("Part of the window used for a smooth fade-out instead of a hard cut.", """
## In plain words
A hard cut at the end of the window adds ripples to the frequency response. A half-Hann fade over the last part of the window avoids them. 25 % is a good compromise between a smooth result and using the full window.
"""),
    "meas:mic_cal": ("Pick the microphone used; its calibration is removed from the measurement.", """
## In plain words
Measurement microphones aren't perfectly flat, especially at the top of the range. Most come with a **calibration file** listing the deviation in dB at each frequency (miniDSP UMIK-1 / UMIK-2, Dayton EMM-6 / iMM-6 / UMM-6, Sonarworks, Behringer ECM8000 from third-party calibrations ...). SimCaste subtracts it from the measurement.

## Your microphone list
- **Add…** (Add microphone): choose the calibration file and give the microphone a name (the model and serial number is a good choice). It's saved on this computer for every project.
- **Microphone**: pick which one the selected measurement was made with. New measurements use the last one you picked.
- **Remove**: takes a microphone off your list. Measurements made with it keep their own copy of its calibration, so projects stay correct on other computers too.

## File formats
Plain text with lines of "frequency dB" (an optional phase column, header and comment lines are ignored). miniDSP files also carry a **sensitivity factor** and the serial number in their first line; SimCaste shows both. The sensitivity matters only for absolute SPL: enter your calibration under **Level offset** if you need it.

## USB measurement microphones
A USB microphone such as the UMIK-1 is its own sound card: choose it as the input in **New measurement**, with your interface or the Mac's output for playback. Playback and recording then run on two clocks, which can smear the result slightly at high frequencies; one interface with an XLR microphone avoids that.
"""),
    "meas:level_offset": ("Adds a fixed number of dB to every level, for example to read SPL.", """
## In plain words
MLS levels are relative: 0 dB means the output reaches the input at full scale. If you know your system's calibration (for example with a sound level meter), enter the offset here and the graphs read in approximate dB SPL.
"""),
    "cap:output": ("The output and channel that feed the amplifier.", """
## In plain words
Choose the sound card output connected to your amplifier, and the channel (1 = left, 2 = right on most cards). Use the same sound card for input and output, so both run on one clock.
"""),
    "cap:input": ("The input and channel the measurement microphone is connected to.", """
## In plain words
Choose the sound card input with the measurement microphone and its channel. Turn on phantom power if the microphone needs it, and set the gain so **Check level** shows a peak between about −20 and −6 dBFS.
"""),
    "cap:reference": ("A loopback from the output into a second input, for an exact time of flight.", """
## What it does
Every sound card adds a small, fixed delay between playing and recording. Wire the output (or a split of it) straight into a second input channel and tick **Loopback reference**: SimCaste measures that delay and removes it. Time zero is then the moment the signal left the card, so the arrival time shows the real **time of flight** and the summary shows the microphone distance.

Without it everything still works; the delay just includes the sound card.
"""),
    "cap:rate": ("Samples per second. 48 kHz covers the audible range.", """
## In plain words
48 kHz measures to well above 20 kHz. 96 kHz doubles the bandwidth (useful for tweeters' break-up) but halves the length of each MLS period in seconds. The sound card must support the rate for both input and output.
"""),
    "cap:length": ("One MLS period: 2^N − 1 samples. Must be longer than the room's decay.", """
## Choosing it
The period has to be longer than everything you're measuring, room decay included; otherwise the tail wraps around (**time aliasing**). It also sets the finest frequency detail (1 / period).
- **2^15 − 1 (0.68 s at 48 kHz)**: small, damped rooms.
- **2^16 − 1 (1.37 s)**: most rooms. The default.
- **2^17 − 1 (2.7 s) and up**: large or reverberant rooms, and for accurate RT60.
"""),
    "cap:averages": ("Periods averaged: every doubling lowers the noise by 3 dB.", """
## In plain words
The noise drops by 10 · log10(averages) dB: 4 → 6 dB, 16 → 12 dB, 64 → 18 dB. The measurement takes (averages + 2) periods. In a quiet room 4 is plenty; in a noisy one use more, or raise the level.
"""),
    "cap:level": ("Playback level in dBFS. Start quiet; MLS is loud broadband noise.", """
## In plain words
0 dBFS is the loudest the sound card can play. MLS has the same peak and average level, so it sounds louder than music at the same peak. Start at −30 to −20 dBFS, use **Check level**, and raise it gradually. Too loud and the speaker distorts (MLS turns distortion into spurious spikes); too quiet and the noise rises.
"""),
    "cap:check": ("Plays a short burst and shows the input peak. Aim for −20 to −6 dBFS.", """
## In plain words
Plays one short MLS period and shows the peak level at the microphone input: green between −20 and −6 dBFS, amber outside, red if it clipped. Adjust the level or the input gain, then press **Measure**.
"""),
    "cap:measure": ("Plays the MLS, records it and computes the impulse response.", """
## What happens
SimCaste plays the sequence for (averages + 2) periods: one to let the speaker and room settle, the averaged ones, and one spare so the last period is complete. It records at the same time, averages the steady-state periods and deconvolves them into the impulse response (see [[guide:mls]]). If the input clipped or stayed silent, it tells you why instead of keeping a bad result.
"""),
}
for key, (tip, body) in PAGES.items():
    add(key, tip, body)

GRAPH_PAGES = {
    "graph:m_dashboard": ("SNR, input level, gate, delay, reverberation: is this a good measurement?", """
## What it shows
- **Signal to noise**: the impulse response's energy against the noise left after averaging. Above 60 dB is excellent, 40 to 60 dB usable, below 40 dB raise the level or average more.
- **Input peak**: the highest level the microphone input reached. Aim for −20 to −6 dBFS. "Clipped" means the measurement is distorted: measure again more quietly.
- **Gate** and **Valid from**: the time window and the lowest frequency it resolves (about 1 / gate length).
- **Time of flight** (with a loopback reference) and the microphone distance it implies, or the **arrival delay**, which then includes the sound card's latency.
- **Reverberation**: the room's broadband T30 (or T20 / EDT if the decay range is too small).
- **Noise floor**: the level at the end of the period, relative to the impulse peak.
- **MLS** and **Sample rate**: the settings used.

## Why it matters
Check this first. A low SNR, clipping or a very short gate explain most odd-looking results.
"""),
    "graph:m_spl": ("Gated (quasi-anechoic) response, in-room response, noise and an optional simulation.", """
## What it shows
- **Gated (quasi-anechoic)**: the speaker's own response, computed from the impulse response up to the first reflection. Valid above the gate limit; the shaded region below it isn't trustworthy.
- **In room (ungated)**: the whole impulse response, reflections and room modes included. That's what you hear at that spot in the bass.
- **Noise after averaging** (dotted): what's left of the background noise. Where it comes close to the response, that part isn't reliable.
- **Simulated** (dashed, if chosen): a simulation run's prediction, shifted in level to match.

## Reading it
Look at the gated curve above the limit for the speaker's character: level balance, the crossover region, break-up. The in-room curve shows the bass you actually get in that room. The level is relative (0 dB = full-scale transfer) unless you set a level offset.

## Tips
Use smoothing (1/6 or 1/3 octave) to see the trend. Tick other measurements under **Compare with** to see on- and off-axis curves together.
"""),
    "graph:m_snr": ("The response and the noise left after averaging, at every frequency.", """
## What it shows
The in-room response and the noise that remained after averaging, computed from how much the recorded periods differed from each other. The vertical gap between them is the signal-to-noise ratio at each frequency.

## Reading it
- A gap of **40 dB or more** is a clean measurement there.
- Where the gap shrinks to **20 dB or less**, small details in the response are noise. That's usually at the very bottom (room noise, traffic) and the very top (microphone and preamp hiss).
- To improve it: raise the level, average more, or measure when it's quieter.

Needs a capture with 2 or more averages; imported impulse responses don't carry a noise estimate.
"""),
    "graph:m_impulse": ("The measured impulse response with the gate window over it.", """
## What it shows
The impulse response, normalised to its peak, around the first arrival (time 0), with the **gate window** dashed on top: it rises just before the onset, stays open, then fades out before the first reflection.

## Reading it
- A **tight, single main peak** means a speaker that responds quickly and evenly.
- **Ringing** after the peak shows resonances (break-up, a cabinet or port resonance).
- **A second pulse** a few milliseconds later is a reflection (floor, wall, desk) and should be outside the gate. If it falls inside, raise the speaker and microphone or shorten the gate.
- In a multi-way speaker, separate early peaks can be drivers arriving at different times.
"""),
    "graph:m_ir_db": ("The whole measured period in dB: direct sound, reflections, decay, noise floor.", """
## What it shows
The envelope of the impulse response in dB relative to its peak, over the whole measured period: the direct sound, each reflection, the room's reverberant decay, and finally the **noise floor** (dashed).

## Reading it
- **Reflections** appear as spikes after the main peak; the first one sets the longest possible gate.
- **The decay slope** shows the room's reverberation: steep in a damped room, shallow in a live one.
- **The noise floor** should be well below the decay: 40 to 60 dB below the peak or more. If the decay reaches the floor quickly, raise the level or average more.
- If the decay is still falling at the end of the period, the MLS is too short: choose a longer one to avoid time aliasing.
"""),
    "graph:m_schroeder": ("Backward-integrated energy decay; EDT, T20 and T30 come from its slope.", """
## What it shows
The **Schroeder curve**: the sound energy still to come at each moment, in dB. It's a smooth version of the room's decay, made by integrating the squared impulse response backwards from the end. The mean noise power is subtracted first, and the integration stops where the decay meets the noise, as ISO 3382 recommends.

## Reading it
Reverberation times come from straight-line fits to parts of the curve, scaled to a 60 dB decay:
- **EDT** (early decay time): 0 to −10 dB, × 6. Closest to how reverberant the room sounds.
- **T20**: −5 to −25 dB, × 3.
- **T30**: −5 to −35 dB, × 2.

A curve that bends (fast at first, then slow) means a room with two decay behaviours, for example a damped area and a live one.
"""),
    "graph:m_rt60": ("Reverberation time per octave band, 63 Hz to 8 kHz.", """
## What it shows
EDT, T20 and T30 for each octave band, from the band-filtered impulse response. Each value needs enough decay above the noise (20 dB for EDT, 35 dB for T20, 45 dB for T30); bands without enough appear as gaps instead of wrong numbers.

## Typical values
- **Living rooms**: 0.3 to 0.6 s in the mid range.
- **Studios and control rooms**: 0.2 to 0.4 s, even across the bands.
- **Bare rooms and halls**: 1 s and more.

Bass bands are usually longer (absorption is hardest there) and the values scatter more, because few room modes fall in a low octave.
"""),
    "graph:m_spectrogram": ("Short-time spectra: how each frequency starts and dies away.", """
## What it shows
A colour map with frequency across and time upward: the spectrum of short (about 6 ms) slices of the impulse response, starting just before the first arrival. Bright means loud.

## Reading it
- The **bottom edge** is the direct sound: bright across the whole band.
- **Vertical streaks** that last are resonances still ringing: room modes in the bass, cabinet or driver resonances higher up.
- **Horizontal bands** a few milliseconds up are reflections arriving.

It complements the waterfall: the waterfall has better frequency detail, the spectrogram better time detail.
"""),
    "graph:m_spec3d": ("The spectrogram as a 3D landscape: frequency across, time back, level up.", """
## What it shows
The same data as the spectrogram, lifted into 3D: frequency across, time going back, level as height and colour. Lines mark −20 and −40 dB.

## Reading it
- The **front ridge** is the direct sound.
- **Ridges running back** are resonances that keep ringing: easy to spot as long "fins" in the landscape.
- **A low, flat back** is a fast, clean decay.

Drag to orbit, scroll to zoom, and use the range slider to change how many dB the landscape covers.
"""),
}
for key, (tip, body) in GRAPH_PAGES.items():
    add(key, tip, body)

related("act:measure", "panel:measure", "guide:mls")
related("panel:measure", "guide:mls", "meas:new", "meas:gate_auto", "graph:m_spl")
related("meas:new", "guide:mls", "cap:level", "cap:check", "cap:averages")
related("meas:gate_auto", "meas:gate_length", "graph:m_impulse", "guide:mls")
related("meas:gate_length", "meas:gate_auto", "graph:m_spl")
related("meas:mic_cal", "meas:level_offset", "graph:m_spl")
related("cap:length", "cap:averages", "graph:m_ir_db", "guide:mls")
related("cap:reference", "graph:m_dashboard", "guide:mls")
related("graph:m_spl", "graph:m_snr", "meas:gate_auto", "meas:sim", "meas:mic_cal")
related("graph:m_impulse", "meas:gate_auto", "graph:m_ir_db", "graph:step")
related("graph:m_ir_db", "graph:m_schroeder", "cap:length")
related("graph:m_schroeder", "graph:m_rt60", "graph:m_ir_db")
related("graph:m_rt60", "graph:m_schroeder")
related("graph:m_spectrogram", "graph:m_spec3d", "graph:csd")
related("graph:m_spec3d", "graph:m_spectrogram", "graph:csd3d")

for key, title, plain in (
        ("cap:interface", "Audio interface", "The sound card used for measurements: output, input, channels, sample "
                                             "rate and loopback, set once in Settings."),
        ("cap:spl_cal", "SPL calibration", "Records an acoustic calibrator so measurements read in true dB SPL "
                                           "instead of relative dB.")):
    if key not in T:
        _t(key, title, plain, "", "")

add("cap:interface", "Settings ▸ Audio interface: the measurement sound card, set once.", """
## In plain words
Like most audio applications, SimCaste remembers which sound card you measure with. Set it once here:
- **Output** (and channel) feeding the amplifier, and **Input** (and channel) with the measurement microphone.
- **Loopback reference**: an extra input wired from the output, to remove the sound card's delay (see [[cap:reference]]).
- **Sample rate**: 48 kHz is the usual choice.
- **SPL calibration** for the chosen input (see [[cap:spl_cal]]).

The **New measurement** dialog starts from these choices; you can still change them there for a single measurement. **Rescan devices** picks up an interface plugged in while SimCaste is open.

## USB audio interfaces
Plug the interface in, then choose it as both output and input: one device means one clock, the most accurate setup. Use its microphone input with phantom power for condenser measurement microphones.
""")
related("cap:interface", "cap:spl_cal", "cap:reference", "meas:new", "guide:mls")

add("cap:spl_cal", "Calibrate with a 94 / 114 dB calibrator so levels read in dB SPL.", """
## What it does
An **acoustic calibrator** is a small device that fits over the microphone and plays a steady tone of known level, usually **94 dB SPL** (or 114 dB) at 1 kHz. SimCaste records it (nothing is played) and works out how many dBFS your input reads for that SPL. From then on, measurements made with that input read in **dB SPL**.

## Step by step
1. In **Settings ▸ Audio interface**, choose the input and channel and set the input gain you'll measure with.
2. Press **Calibrate with an acoustic calibrator…**, enter the calibrator's level, fit it, switch it on, and press **Record 3 s**.
3. Check the reading (the tone should be about 1 kHz and must not clip), then **Save calibration**.

**Keep the input gain the same** afterwards: changing it breaks the calibration. Recalibrate if you change the gain, the microphone or the interface.

## What the SPL means
For an MLS measurement, the graph shows the SPL a sine wave with the same RMS level as the stimulus would produce at the microphone. That is the usual convention in measurement software, so results compare directly with datasheets measured at 2.83 V / 1 m when you set the level accordingly.

No calibrator? Levels stay relative (0 dB = full-scale transfer). Use **Level offset** to align with a sound level meter reading.
""")
related("cap:spl_cal", "cap:interface", "meas:level_offset", "graph:m_spl")


for key, title, plain in (
        ("cap:method", "Measurement method", "MLS (maximum length sequence) or a logarithmic sine sweep, which also "
                                             "measures harmonic distortion."),
        ("cap:sweep", "Sweep settings", "How long the sweep lasts, the frequency range it covers, and the silence after "
                                        "it for the room to decay."),
        ("meas:combine", "Combine measurements", "Make a new measurement by averaging several, or by joining a "
                                                 "near-field and a far-field one."),
        ("meas:average", "Average measurements", "Average several measurements (for example microphone positions) into "
                                                 "one, as an RMS (power) or a vector average."),
        ("meas:merge", "Merge near field and far field", "Join a near-field measurement (true bass) and a gated "
                                                         "far-field one (everything above) into one full-range "
                                                         "response."),
        ("graph:m_thd", "Harmonic distortion", "How much of the output is harmonics (2nd, 3rd, 4th, 5th) instead of the "
                                               "tone played, at every frequency, from a log-sweep measurement.")):
    if key not in T:
        _t(key, title, plain, "", "")

add("cap:method", "MLS, or a log sine sweep (which also measures harmonic distortion).", """
## The two methods
- **MLS**: a repeating noise-like sequence. Fast, very robust against background noise, exact for a linear system. Distortion turns into small spurious spikes, so keep the level moderate.
- **Logarithmic sine sweep**: a tone gliding from low to high. Distortion is separated out cleanly and measured (the **Harmonic distortion** graph), and the response itself stays clean even when the speaker is driven hard.

Both give the same impulse response and every graph works with either. See [[guide:mls]] for how each works.
""")
add("cap:sweep", "Sweep length, range and the silence after it (for the room to decay).", """
## Settings
- **Sweep length**: 3-10 s is typical. Longer sweeps put more energy into every frequency (better signal to noise) and resolve distortion better.
- **Sweep range**: normally 20 Hz to 20 kHz. The end can't exceed half the sample rate. Start higher (for example 1 kHz) for a tweeter measured on its own, to protect it.
- **Silence after**: the time recorded after each sweep. It must be longer than the room's decay (the impulse response keeps this much), and it sets the longest usable gate. 1 s suits most rooms.
- **Averages**: repeat the sweep and average, 3 dB less noise per doubling.
""")
add("meas:combine", "Average measurements, or merge a near-field and a far-field one.", """
## What it does
Creates a **new** measurement from existing ones (the originals stay as they are):
- [[meas:average|Average measurements…]]: several positions into one.
- [[meas:merge|Merge near-field + far-field…]]: a full-range response from a near-field bass measurement and a gated far-field one.
""")
add("meas:average", "RMS (power) or vector average of several measurements.", """
## Which average?
- **RMS (power) average**: averages the energy at each frequency. The standard spatial average for a listening area or for smoothing out room effects: measure at several positions (for example a 30 cm grid around the listening seat) and average. Uses the gated responses (speaker only) or the in-room ones.
- **Vector average**: lines the impulse responses up at their arrival and averages them sample by sample, keeping phase. Good for repeated measurements at the same spot (lower noise) and for small position changes on axis.

The RMS result has a magnitude only; its impulse response is the minimum-phase one, so time-domain graphs show an idealised version. Below the highest gate limit of the averaged measurements the average isn't valid and is rolled off.
""")
add("meas:merge", "Join a near-field bass measurement to a gated far-field one at a splice frequency.", """
## Why
A gated far-field measurement is accurate only above its gate limit (often 200-500 Hz in a normal room). A **near-field** measurement, with the microphone a few millimetres from the cone (or port mouth), is dominated by the speaker so much that the room hardly matters: it gives the true bass, but it's only valid up to roughly where the cone starts to beam.

## How
Choose the near-field and far-field measurements and the **splice** frequency, somewhere both are valid (typically 150-400 Hz, above the far field's gate limit). SimCaste shifts the near field to match the far field's level around the splice and cross-fades over a third of an octave.

## Things to know
- The near field doesn't include the **baffle step** (in free space the bass falls by up to 6 dB as the sound wraps around the cabinet), so the merged bass reads high compared with an anechoic measurement. Compare with a simulation run, which includes it.
- For a ported speaker, measure the cone and the port in the near field, and sum them in a measurement program that supports area scaling, or use the cone near field below the port tuning only.
- The merged response has a magnitude only; its phase is minimum phase.
""")
add("graph:m_thd", "Total harmonic distortion and H2-H5 in %, from a log-sweep measurement.", """
## What it shows
How much of the sound coming out is **harmonics** of the tone going in, at each fundamental frequency, at the level you measured at:
- **THD**: all harmonics together (2nd to 5th), as a percentage of the fundamental.
- **H2, H3, H4, H5**: each harmonic on its own.

## Reading it
- **Below 1 %** (the dashed line) is low for a woofer in its passband; **0.1 %** is excellent.
- Distortion rises at the **bottom** of a driver's range (the cone moves furthest), near the **enclosure tuning** (a ported box unloads below it) and at **resonances** (break-up, a cabinet panel).
- **H2** (even order) sounds mild; **H3** and higher odd harmonics sound harsher at the same percentage.
- Distortion depends on level: measure at a realistic volume, then a few dB louder, and compare.

Only log-sweep measurements carry the harmonic responses; for MLS measurements this graph isn't available.
""")
related("cap:method", "cap:sweep", "guide:mls", "graph:m_thd")
related("cap:sweep", "cap:method", "cap:averages")
related("meas:combine", "meas:average", "meas:merge")
related("meas:average", "meas:combine", "meas:merge", "graph:m_spl")
related("meas:merge", "meas:combine", "meas:gate_length", "graph:m_spl")
related("graph:m_thd", "cap:method", "graph:m_spl", "guide:mls")
