"""Help for the professional exchange and DSP features (improvement plan Phase 5): active DSP blocks and their
biquad export, SOFA and CLF directivity exports, and mesh import. Glossary terms for them too."""
from ..explain_kb import T, _t
from . import add, related
from .theory import GLOSSARY

NEW = [
    ("xo:dsp", "DSP blocks", "EQ, shelves, a Linkwitz transform, all-passes, steeper filters, delay or an FIR on one "
                             "way of an active crossover."),
    ("xo:dsp_export", "Export for a DSP", "The way's filters as biquad coefficients for a digital crossover, at 48 or "
                                         "96 kHz, checked against what SimCaste simulates."),
]
for key, title, plain in NEW:
    if key not in T:
        _t(key, title, plain, "", "")

PAGES = {
    "xo:dsp": ("EQ, shelves, Linkwitz transform, all-passes, steep filters, delay or an FIR on one way.", """
## What it is
An active crossover is a small computer (a DSP) in front of the amplifiers, and it can do much more than a high-pass and a low-pass. **Add DSP block** puts one more processing step on this way. The blocks run in order, top to bottom, and SimCaste includes them everywhere the crossover is used: these graphs, Analysis and the 3D field.

## The blocks
- **Parametric EQ**: a bell-shaped boost or cut at a frequency, as wide as its Q says (high Q = narrow). Use cuts to tame a peak; be careful with boosts, they cost amplifier power and excursion.
- **Low / high shelf**: lifts or lowers everything below (or above) a frequency, half of the gain at that frequency. A low shelf can make up for the baffle step.
- **Low / high pass, 1st and 2nd order**: gentle filters with a free Q.
- **Crossover filter**: Butterworth, Linkwitz-Riley or Bessel of any order up to 8 (6 dB per octave per order). Bessel has the gentlest phase.
- **Notch**: a deep, narrow cut (a cone break-up peak, a box resonance).
- **All-pass**: changes only the phase, to line up two ways without a delay.
- **Linkwitz transform**: turns a sealed box's own roll-off (its f0 and Q0, from the box model) into a lower, chosen one (fp, Qp). It is a bass boost: check the excursion graph.
- **Delay, gain, polarity**: the same as the way's own controls, at a point in the chain.
- **FIR filter**: any filter you designed elsewhere (rePhase, a room correction program), loaded from a WAV file or a text file of taps.

## How SimCaste computes them
Each block is its exact (analog) transfer function, so the simulation is independent of a DSP's sample rate. **Export for a DSP** turns the chain into the digital filters a real DSP runs and tells you how close they come.

> Untick a block to hear (see) the difference it makes. The order only matters for FIR blocks and for where you read the signal: the filters themselves multiply.
"""),
    "xo:dsp_export": ("The way's filters as biquad coefficients for a DSP, checked against the simulation.", """
## What you get
A DSP runs filters as **biquads**: second-order sections with five numbers each (b0, b1, b2, a1, a2). SimCaste breaks the way's filters (high- and low-pass, then the DSP blocks) into such sections and computes them for the DSP's sample rate. Two layouts:
- **Generic text**: one section per line, b0 b1 b2 a0 a1 a2, with the usual sign convention y[n] = b0 x[n] + b1 x[n-1] + b2 x[n-2] - a1 y[n-1] - a2 y[n-2].
- **miniDSP**: the "biquad1, b0=..." layout its advanced biquad window accepts. miniDSP uses a1 and a2 with the opposite sign; SimCaste writes them that way.

Gain, polarity and delay are listed in the header: set them on the DSP's own controls.

## Why the numbers are refined
The textbook route (the bilinear transform) squeezes the frequency axis towards half the sample rate: a filter at 10 kHz comes out several tenths of a dB off at 48 kHz, more near 20 kHz. SimCaste starts there, pre-warped so each section is exact at its own frequency, then adjusts the five numbers so the digital section's level matches the simulated one up to 0.4 x the sample rate (a weighted best fit, kept stable and minimum phase). Where one section cannot follow (a steep filter close to the top of the band) a second, small correction section is added.

## The check
The dialog reports the largest difference between the exported biquads and the simulated filters, up to 0.4 x the sample rate: within the top 20 dB of the response in plain dB, further down as the same small absolute amount (the deep stop band of a crossover does not matter). SimCaste's own tests hold it within **0.05 dB** at 48 and 96 kHz for filters from 30 Hz to 15 kHz. The phase follows within a few degrees in the audio band.

> FIR blocks are not converted: load the same file into the DSP. Check the DSP's own limits (number of biquads per output, maximum delay).
"""),
}
for key, (tip, body) in PAGES.items():
    add(key, tip, body)

related("xo:dsp", "xo:dsp_export", "xo:channel", "guide:crossover")
related("xo:dsp_export", "xo:dsp", "act:export_vituixcad")

GLOSSARY.update({
    "Biquad": ("A second-order digital filter section with five coefficients (b0, b1, b2, a1, a2). DSPs build every "
               "filter from a chain of them.", "xo:dsp_export"),
    "Bilinear transform": ("The usual way to turn an analog filter into a digital one. It squeezes the frequency axis "
                           "towards half the sample rate, which SimCaste corrects when it exports biquads.",
                           "xo:dsp_export"),
    "DSP": ("Digital signal processor: a small computer that filters, equalises and delays the signal before the "
            "amplifiers (an active crossover).", "xo:dsp"),
    "FIR": ("Finite impulse response: a filter given as a list of numbers (taps), able to shape level and phase "
            "separately. Loaded from a WAV or text file.", "xo:dsp"),
    "Linkwitz transform": ("A bass equaliser that turns a sealed box's natural roll-off (f0, Q0) into a lower, chosen "
                           "one (fp, Qp).", "xo:dsp"),
    "Parametric EQ": ("A bell-shaped boost or cut set by its frequency, gain and width (Q).", "xo:dsp"),
    "Shelf filter": ("An equaliser that lifts or lowers everything below (low shelf) or above (high shelf) a "
                     "frequency.", "xo:dsp"),
    "All-pass filter": ("A filter that changes only the phase, not the level. Used to line up two drivers in "
                        "time.", "xo:dsp"),
    "Bessel filter": ("A crossover filter with the gentlest phase change (nearly constant delay) and a soft "
                      "knee.", "xo:dsp"),
    "Sample rate": ("How many times per second a digital system measures the signal, e.g. 48 kHz. It can only "
                    "handle frequencies below half of it.", "xo:dsp_export"),
})
