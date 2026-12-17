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

# ---------------------------------------------------------------- directivity exports (D4b SOFA, D3 CLF)
for key, title, plain in (
    ("act:export_sofa", "Export SOFA directivity", "The run's complex directivity at 1 m as an AES69 SOFA file "
                                                   "(FreeFieldDirectivityTF) for room-acoustics and research tools."),
    ("act:export_clf", "Export CLF balloon", "A 5-degree balloon in 1/3-octave bands with sensitivity and impedance, "
                                             "as a CLF2 text file for room-acoustics programs."),
):
    if key not in T:
        _t(key, title, plain, "", "")

add("act:export_sofa", "The run's directivity as an AES69 SOFA file: complex pressure at 1 m, every direction and "
                       "frequency.", """
## What it writes
One **.sofa** file in the AES69 standard's FreeFieldDirectivityTF convention (SOFA 2.1, convention version 1.1), the format room-acoustics programs and research tools use for loudspeaker directivity. It holds the complex sound pressure (level and phase, in pascals at 1 m) in every direction the run computed: on axis, the horizontal and vertical orbits and the full sphere of directions, at every simulated frequency. Nothing is interpolated or smoothed.

## Options
- **Also each driver alone**: adds one measurement per driver, played at 2.83 V with no filters (the others silent but present), after the whole speaker with its current drive and crossover. A tool that applies its own crossover needs these.

## Directions and phase
The directions are in the speaker's own frame, the one SOFA and CLF share: x straight ahead (on axis), y to the speaker's left, z up. Azimuth counts counter-clockwise from the front towards the left, elevation upwards. Every direction's phase is measured from the same point (the run's acoustic reference), so files of several drivers line up in time.

## How it was checked
A checker written from the convention's table confirms every required attribute and variable, with the right dimensions and fixed values. The reference Python SOFA library (sofar) reads and verifies the file, and reading it back gives the simulated numbers exactly.
""")
add("act:export_clf", "A CLF2 v2 text balloon: 5 degrees, 1/3 octaves, sensitivity, impedance and phase, marked "
                      "as simulated.", """
## What it writes
A **CLF2 version 2 text file** (Common Loudspeaker Format): the directivity balloon on a 5-degree grid (72 arcs of 37 points) in 1/3-octave bands from 50 Hz up to the run's top band, relative to on axis, with phase balloons if you keep them. Also the on-axis sensitivity for 2.83 V at 1 m, its phase, the impedance in each band and the on-axis spectrum from 25 Hz to 20 kHz. Room-acoustics and sound-system programs import CLF.

## What the run needs
- **The full sphere.** The balloon covers every direction, so the run needs full-sphere points (Simulation page ▸ More options ▸ Full-sphere points). 1000 or more gives about 6 degrees between points; with the default 256 (about 13 degrees) the balloon is smoothed. The export dialog says what your run holds.
- **The frequency range.** CLF bands start at 50 Hz. Bands the run does not cover are left out, so run up to 20 kHz for a complete file.
- **Free space.** A run with a floor or walls is not a speaker's own directivity.

## How the numbers are made
Each band's level is the power average over the band; the phase is the complex average of the response relative to on axis (the 1 m travel time removed). The values between the run's directions come from a smooth interpolation over the sphere. Sensitivity is scaled to 2.83 V. With a passive crossover the impedance is what the amplifier sees; with an active one it is the first way's.

## Why text and not a CF2 binary
The CLF text format is published openly and any program may write it. The binary CF1 / CF2 files are made only by the CLF group's registered reader, which stamps the measuring author's license key into them: they are meant for measured data. So SimCaste writes the text file and labels it as simulated. To look at it, open it in the free CLF reader/viewer (File ▸ Open Text Format): it shows the balloon, polars, beamwidth and DI.

## How it was checked
An ideal monopole and dipole written and read back give the textbook DI (0 and 4.77 dB) and beamwidths (all round, and 120 degrees) within 0.1 dB and 2 degrees. The file has the field order of the CLF group's own version-2 samples.
""")
related("act:export_sofa", "act:export_clf", "graph:balloon", "graph:di")
related("act:export_clf", "act:export_sofa", "graph:balloon", "graph:beam")

GLOSSARY.update({
    "SOFA": ("Spatially Oriented Format for Acoustics: the AES69 standard file for directional acoustic data, here a "
             "speaker's directivity at 1 m.", "act:export_sofa"),
    "AES69": ("The Audio Engineering Society standard that defines SOFA files.", "act:export_sofa"),
    "CLF": ("Common Loudspeaker Format: a speaker's directivity balloon, sensitivity and impedance for room-acoustics "
            "programs. SimCaste writes its text version.", "act:export_clf"),
    "Directivity balloon": ("A speaker's level in every direction at one frequency, drawn as a 3D shape.",
                            "act:export_clf"),
    "1/3 octave": ("A frequency band one third of an octave wide (e.g. 800 to 1000 Hz); the usual bands of room "
                   "acoustics.", "act:export_clf"),
})

# ---------------------------------------------------------------- volume mesh import (D5)
if "act:import_mesh" not in T:
    _t("act:import_mesh", "Import volume mesh", "A tetrahedral air mesh made in another mesher (gmsh, VTK, NASTRAN, "
                                                "UNV), its groups mapped to air, walls, drivers and outside air.", "", "")
add("act:import_mesh", "Bring a tetrahedral air mesh from another mesher and say what each of its groups is.", """
## When to use it
SimCaste meshes its own designs and imported CAD automatically. Use this when you already have a volume mesh from another program (gmsh, Salome, ANSYS, a research code) and want SimCaste to solve exactly that mesh, element for element. Read formats: gmsh .msh, VTK .vtk / .vtu, NASTRAN bulk data (.bdf, .nas) and I-DEAS universal files (.unv).

## What the mesh must hold
- **Tetrahedra of the air**, inside the cabinet and outside it.
- **The air outside up to a sphere.** Mark the sphere's surface as the **exterior boundary**: SimCaste turns it into open space with its exact outside-air boundary.
- **Each driver as a solid plug**, about as thick as a cone, sitting in its hole. Its front face (and back face, for a cone open at the back) is a surface group touching the air. A zero-thickness sheet inside the air cannot be driven.
- **Groups** (gmsh physical groups, VTK region numbers, NASTRAN property ids, UNV groups): one per role. Triangles of the boundary in no group are taken as rigid walls.

## The roles
- **Air**, **Porous zone** (pick foam or fiber fill) for volumes.
- **Wall** (rigid, with boundary-layer losses), **Lined wall** (uses the lining chosen under Damping), **Driver front / back face** (pick the driver and give it a label; faces with the same label are one driver), **Port mouth** (a disc there measures the port's air speed and output), **Exterior boundary**, **Symmetry plane**, or **Ignore**.

## Symmetry
Give only half of a symmetric speaker and mark the cut as the symmetry plane: SimCaste mirrors the mesh on import, so the run still sees the whole speaker. A driver on the plane is completed; a driver off it gets a mirrored twin.

## Good to know
The mesh is used as it is: its element size sets the highest frequency it resolves (about 5 quadratic elements per wavelength). Linear tetrahedra are raised to quadratic ones; quadratic tetrahedra keep their curved edges. The run uses the 3D FEM solver over the whole sweep, because the other engines need the cabinet's construction. Checked: a sealed box meshed outside SimCaste gives the same box resonance as SimCaste's own route within 0.01 % (whole) and 0.05 % (mirrored half).
""")
related("act:import_mesh", "act:import", "eng:exterior")

GLOSSARY.update({
    "Tetrahedral mesh": ("The air split into small four-cornered cells (tetrahedra); the 3D FEM solver computes the "
                         "pressure on them.", "act:import_mesh"),
    "Symmetry plane": ("A mirror plane through a symmetric speaker: model one half, SimCaste mirrors it to the "
                       "whole.", "act:import_mesh"),
    "Physical group": ("A named set of elements in a mesh file (gmsh's term), such as the walls or a driver's "
                       "face.", "act:import_mesh"),
})
