"""Example projects, from a simple sealed box to a para-flex style quarter-wave bandpass.

Each example is defined here (parametric, reproducible). `tools/build_examples.py`
builds them, exports their enclosures as STEP + STL, renders a 3D thumbnail and
runs the simulation, writing ready-to-explore `.ssim` files into
`app/speakersim_app/examples/`.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..drivers import DriverLibrary
from ..geometry import wizard, wizard_design as wd
from .model import DriverInstance, EnclosureSpec, Project


@dataclass
class Example:
    id: str
    title: str
    level: int  # 1 (simple) .. 5 (advanced)
    summary: str
    idea: str  # the design idea, in plain language
    build: object  # () -> Project   (import-route examples: (step_asset) -> Project)
    import_route: bool = False  # enclosure delivered as an imported STEP model
    params: dict | None = None  # wizard params used to create the CAD of import-route examples


def _sweep(p: Project, f_lo, f_hi, ppo=12):
    p.sweep.f_min, p.sweep.f_max, p.sweep.points_per_octave = f_lo, f_hi, ppo
    p.mesh.f_max = f_hi
    p.sweep.snap_freqs = []
    return p


def _from_choice(name, kind, driver_id, notes, tweak=None, f=(15.0, 250.0)):
    lib = DriverLibrary()
    d = lib.get(driver_id)
    c = wd.recommended(kind, d)
    if tweak:
        tweak(c)
    if kind in ("ported", "bandpass4"):
        wd.fit_port(c, d)
    params, insts, _ = wd.build(c, d)
    p = Project(name=name, enclosure=EnclosureSpec(kind="wizard", params=params),
                drivers=[DriverInstance(**i) for i in insts], notes=notes)
    return _sweep(p, *f)


def sealed_bookshelf():
    return _from_choice("Sealed 10\" woofer", "sealed", "generic-10-woofer",
                        "Air-tight box sized for Qtc 0.707 (maximally flat).", f=(20.0, 400.0))


def ported_sub():
    from . import example_ported_sub
    p = example_ported_sub()
    p.name = "Ported 12\" subwoofer"
    p.notes = "The validated reference case: 59 L, 100 mm round port tuned to 38 Hz."
    return _sweep(p, 15.0, 250.0)


def slot_sub():
    def tw(c):
        c.port_shape, c.slot_height, c.proportions = "slot", 0.035, "Classic bookshelf (0.65 : 1 : 0.8)"
    return _from_choice("Slot-ported 15\" subwoofer", "ported", "generic-15-sub",
                        "QB3-style alignment with a full-width slot port along the bottom.", tw)


def tl_lavoce():
    params, drivers = wizard.tl_example()
    p = Project(name="Folded transmission line, LaVoce 10\"", enclosure=EnclosureSpec(kind="wizard", params=params),
                drivers=[DriverInstance(**d) for d in drivers],
                notes="Two-fold quarter-wave line behind a real driver (LaVoce WAN102.50).")
    return _sweep(p, 20.0, 400.0)


def bandpass_sub():
    return _from_choice("4th-order bandpass 12\"", "bandpass4", "generic-12-woofer",
                        "Sealed rear chamber + ported front chamber; only the port radiates.", f=(15.0, 250.0))


def paraflex_params(w, h, d, front_depth, junction_height, htr_length, folds=3, t=0.019,
                    fold="horizontal", orientation="down"):
    """Para-flex wizard params (Hovorka two-line layout and its variants, see geometry/wizard.py)."""
    return {"type": "paraflex", "inner": [w, h, d], "wall": t,
            "paraflex": {"front_depth": front_depth, "panel": t, "folds": folds, "junction_height": junction_height,
                         "htr_length": htr_length, "fold": fold, "orientation": orientation}}


# sub: the thesis case (ch. 5.2): HTR 0.5 m + 0.2 m shared, LTR 2.5 m (+0.2 shared), areas ~2000 cm2,
# driver = the thesis' 15" (hovorka-thesis-15); thesis tunings 95 Hz (HTR) / 29.5 Hz (LTR)
PARAFLEX_SUB = paraflex_params(0.55, 1.00, 0.85, 0.38, 0.22, 0.40, folds=3)
# top: a DIFFERENT topology: the LTR snakes through three vertical channels front-to-back (serpentine)
# instead of horizontal shelves; shorter, deeper cabinet; LaVoce 10" (real driver). LTR ~37 Hz, HTR ~137 Hz.
PARAFLEX_TOP = paraflex_params(0.38, 0.54, 0.62, 0.25, 0.10, 0.28, folds=3, fold="vertical")
# mid: inverted slim column: driver fires UP, the LTR is one straight drop down the back and the shared
# mouth is at the TOP of the front (near ear height when it stands on a sub). LTR ~69 Hz, HTR ~231 Hz.
PARAFLEX_MID = paraflex_params(0.20, 0.55, 0.33, 0.18, 0.07, 0.14, folds=1, fold="vertical", orientation="up")

PARAFLEX_NOTE = ("Para-flex after Hovorka (TU Graz, 2023): two quarter-wave lines sharing one mouth. The driver lies "
                 "on a horizontal panel: its front drives the short High Tuned Resonator (the front column), its "
                 "back the long Low Tuned Resonator that winds through the rear and joins the front column just "
                 "before the mouth. "
                 "Two resonances (LTR low, HTR about 1.5-2 octaves higher) combine like a high-order bandpass; "
                 "expect response ripple that wants DSP equalization.")


def _paraflex(name, params, driver_id, f_range, step_asset=None):
    m = wizard.mounts(params)[0]
    p = Project(name=name, drivers=[DriverInstance("Woofer", driver_id, m["center"], m["axis"])], notes=PARAFLEX_NOTE)
    if step_asset:
        p.enclosure = EnclosureSpec(kind="step", asset=step_asset, units="m", recenter=False)
        p.sweep.probes = wizard.default_probes(params)  # imported models need explicit probes
    else:
        p.enclosure = EnclosureSpec(kind="wizard", params=params)
    fr = wizard.frame(params)
    p.sweep.ref = [fr["outer"][0] / 2, fr["outer"][1] / 2, fr["baffle_z_outer"]]
    p.sweep.points_per_octave = 16  # the two-line response is detailed
    p.sweep.forward, p.sweep.up = [0.0, 0.0, 1.0], [0.0, 1.0, 0.0]
    return _sweep(p, *f_range)


def paraflex_sub(step_asset=None):
    return _paraflex('Para-flex sub 15" (TU Graz thesis case)', PARAFLEX_SUB, "hovorka-thesis-15", (15.0, 250.0),
                     step_asset)


def paraflex_top():
    return _paraflex('Para-flex top 10" (LaVoce)', PARAFLEX_TOP, "lavoce-wan102.50-8", (30.0, 500.0))


def paraflex_mid():
    return _paraflex('Para-flex mid 6.5"', PARAFLEX_MID, "generic-6.5-mid", (50.0, 800.0))


# ------------------------------------------------------------------------------------------ full-range examples
FULL_RANGE = (18.0, 18000.0)


def _full_range(p: Project, c, lib) -> Project:
    """Settings of a full-range example: as the wizard's Create button sets them (suggested 3D FEM limit, mesh and
    points per octave), then 18 Hz - 18 kHz on the Transient preset (3D FEM, then the transient solver to the top)."""
    from . import estimate
    from .pipeline import fem_top
    p.enclosure.wizard_choice = wd.choice_to_dict(c)
    sg = estimate.suggested(p, lib)
    p.sweep.fem_fmax = sg["fem_fmax"]
    p.sweep.points_per_octave = sg["points_per_octave"]
    p.mesh.elements_per_wavelength = sg["elements_per_wavelength"]
    p.sweep.f_min, p.sweep.f_max = FULL_RANGE
    p.sweep.engines = {"preset": "fdtd"}
    p.sweep.snap_freqs = []
    p.mesh.f_max = fem_top(p)
    return p


VOICED = (" Voicing (DSP, set from this run's on-axis response, no new solve): a baffle-step shelf on the woofer and "
          "the tweeter's level, polarity and delay chosen so the two add evenly through the crossover.")


def _voice(p: Project, low_dsp=None, low_delay=0.0, high_gain=None, high_polarity=1, high_delay=0.0) -> Project:
    """Final voicing of a 2-way example's crossover (values found by flattening the stored run's on-axis response
    150 Hz - 10 kHz): woofer-channel EQ blocks and delay, tweeter-channel level, polarity and delay."""
    chs = {c.get("role"): c for c in p.crossover.get("channels", [])}
    low, high = chs["low"], chs["high"]
    if low_dsp:
        low["dsp"] = [dict(b, on=True) for b in low_dsp]
    low["delay_s"] = float(low_delay)
    if high_gain is not None:
        high["gain_db"] = float(high_gain)
    high["polarity"] = int(high_polarity)
    high["delay_s"] = float(high_delay)
    p.notes = (p.notes or "") + VOICED
    return p


def _shelf(fc, g):
    return {"type": "high_shelf", "fc": float(fc), "gain_db": float(g), "q": 0.5}


def _two_way(name, kind, woofer_id, tweeter_id, notes, n_woofers=1, proportions=None, tweak=None, xo=None,
             level=None, voicing=None):
    """A 2-way design as the wizard makes it: recommended box for the woofer(s), tweeter, crossover at the
    recommended frequency, tweeter level matched, port fitted. xo / level: set by hand (a compression driver has
    no T/S data for the wizard's own suggestions). voicing: _voice() arguments."""
    from .design_edit import wizard_crossover
    lib = DriverLibrary()
    drv, tw = lib.get(woofer_id), lib.get(tweeter_id)
    c = wd.recommended(kind, drv)
    if n_woofers > 1:
        wd.scale_for_woofers(c, n_woofers)
    if proportions:
        c.proportions = proportions
    c.tweeter_id = tw.id
    c.xo_freq = float(xo) if xo else wd.recommended_xo(drv, tw)
    if tweak:
        tweak(c)
    if kind == "ported":
        wd.fit_port(c, drv)
    c.tweeter_level_db = float(level) if level is not None else wd.match_tweeter_level(c, drv, tw)
    params, insts, _ = wd.build(c, drv, tw)
    drivers = [DriverInstance(**i) for i in insts]
    p = Project(name=name, enclosure=EnclosureSpec(kind="wizard", params=params), drivers=drivers, notes=notes)
    p.crossover = wizard_crossover(c, drivers, lib) or {}
    if voicing:
        _voice(p, **voicing)
    return _full_range(p, c, lib)


def tifa6():
    from . import published as pb
    lib = DriverLibrary()
    d = pb.BY_ID["sb-tifa6"]
    p = pb.project_for(d, lib)
    p.name = "SB Acoustics Tifa 6 bookshelf"
    # active voicing in place of SB's passive network (not modelled here): crossover LR4 at 2 kHz
    _voice(p, low_dsp=[_shelf(350, -7)], low_delay=0.0004, high_gain=-1.0)
    return _full_range(p, pb.choice_for(d, lib), lib)


def sealed_bookshelf_5():
    return _two_way("Sealed 5\" 2-way bookshelf", "sealed", "sbacoustics-sb15nrx2c30-8", "sb-sb26adc-c000-4",
                    "Small sealed 2-way: SB Acoustics SB15NRX2C30-8 woofer and SB26ADC tweeter, crossover as the "
                    "design wizard suggests it.",
                    voicing=dict(low_dsp=[_shelf(500, -7)], low_delay=7.5e-5, high_gain=-1.5, high_polarity=-1))


def tower_2x6():
    return _two_way("Ported 2-way tower, two 6\" woofers", "ported", "sbacoustics-sb17nrx2c35-8",
                    "sb-sb26stc-c000-4",
                    "Living-room floorstander: two SB Acoustics SB17NRX2C35-8 woofers in parallel and an SB26STC "
                    "tweeter in a tall ported cabinet, crossover as the design wizard suggests it. A slot port "
                    "along the bottom keeps the cabinet a normal depth.", n_woofers=2,
                    proportions="Tall tower (0.5 : 1.6 : 0.6)", tweak=_slot,
                    voicing=dict(low_dsp=[_shelf(250, -7)], high_gain=0.5, high_polarity=-1, high_delay=3.75e-4))


def _slot(c):
    c.port_shape = "slot"     # a round port this size needs a ~0.5 m tube, which makes the cabinet 0.7 m deep


def ported_8in():
    return _two_way("Ported 8\" 2-way", "ported", "dayton-rs225-8", "sb-sb29rdc-c000-4",
                    "Larger living-room 2-way: Dayton Audio RS225-8 8\" woofer and SB Acoustics SB29RDC tweeter "
                    "(29 mm dome, for the lower crossover an 8\" needs) in a slot-ported cabinet, crossover as the "
                    "design wizard suggests it.", proportions=[0.62, 1.0, 0.7], tweak=_slot,
                    voicing=dict(low_dsp=[_shelf(250, -6)], low_delay=1.25e-4, high_gain=-8.0, high_polarity=-1))


def passive_radiator_5():
    return _two_way("Passive radiator 5\" 2-way bookshelf", "passive", "sbacoustics-sb15nrx2c30-8",
                    "sb-sb26adc-c000-4",
                    "Bookshelf 2-way tuned by a passive radiator instead of a port: SB Acoustics SB15NRX2C30-8 woofer, "
                    "SB26ADC tweeter and a 6.5\" radiator on the front baffle. The radiator is the library's GENERIC "
                    "6.5\" placeholder (representative values, not a real product): swap in a real radiator's "
                    "datasheet data before building.", proportions="Classic bookshelf (0.65 : 1 : 0.8)",
                    voicing=dict(low_dsp=[_shelf(500, -7)], high_gain=-2.0, high_polarity=-1, high_delay=3.25e-4))


def _cd_waveguide(c):
    c.tweeter_horn = wd.tweeter_horn_preset("rect", DriverLibrary().get(c.tweeter_id))
    c.port_shape = "slot"     # full port area: a round port that fits would be small for a 300 W woofer


def horn_top_10():
    # starting level: datasheets give 113 dB (BMS 4550 on a 90x75 horn, 1 W) vs 98 dB (10PR300), about -14 dB;
    # the run showed the waveguide loads the driver from ~2 kHz (1.2 kHz left a 8 dB hole), so it crosses there
    return _two_way("10\" + horn 2-way top", "ported", "faitalpro-10pr300", "bms-4550",
                    "A compact PA / monitor top: Faital Pro 10PR300 woofer in a small ported box tuned to about 80 Hz "
                    "(used with a subwoofer) and a BMS 4550 1\" compression driver on a 90° x 50° waveguide. "
                    "Crossover LR4 at 2 kHz: this small waveguide only loads the driver from about 2 kHz (a lower "
                    "crossover left an 8 dB hole). A parametric cut tames the woofer's 630 Hz rise; the driver trim "
                    "starts from the datasheet sensitivities (113 vs 98 dB).",
                    proportions="Classic bookshelf (0.65 : 1 : 0.8)", tweak=_cd_waveguide, xo=2000.0, level=-18.0,
                    voicing=dict(low_dsp=[{"type": "peq", "fc": 630.0, "gain_db": -8.0, "q": 1.0}],
                                 high_gain=-18.0, high_polarity=-1, high_delay=7.5e-5))


EXAMPLES = [
    Example("sealed_10", "Sealed 10\" woofer", 1, "The simplest box: an air spring behind the cone.",
            "An air-tight box. Volume sets the system Q; here it is sized for a maximally flat (Qtc 0.707) "
            "response.", sealed_bookshelf),
    Example("ported_12", "Ported 12\" subwoofer", 2, "Bass reflex with a round port, validated against theory.",
            "A tuned port reuses the back wave to extend the bass. This one matches the analytic vented-box "
            "model to 0.1 Hz.", ported_sub),
    Example("slot_15", "Slot-ported 15\" subwoofer", 2, "Large sub with a full-width slot port.",
            "Same principle with a slot along the bottom: a big port area keeps the air speed low at high "
            "output.", slot_sub),
    Example("bandpass_12", "4th-order bandpass 12\"", 3, "Driver hidden between two chambers.",
            "Sealed rear chamber, ported front chamber: high output in a narrow band, everything above it "
            "filtered out acoustically.", bandpass_sub),
    Example("tl_10", "Folded transmission line 10\"", 4, "Two-fold quarter-wave line, real LaVoce driver.",
            "A long folded channel behind the driver: its quarter-wave resonance reinforces the bass. "
            "The line-pressure maps show the standing waves.", tl_lavoce),
    Example("paraflex_sub", 'Para-flex sub 15" (thesis case)', 5, "The TU Graz para-flex, rebuilt; imported-CAD workflow.",
            "Hovorka's thesis geometry and driver: the front of the cone drives a 0.7 m High Tuned Resonator "
            "(thesis: 95 Hz), the back a 2.7 m folded Low Tuned Resonator (thesis: 29.5 Hz), sharing one mouth. "
            "Delivered as an imported STEP model with drivers, axis and probes set up.",
            paraflex_sub, import_route=True, params=PARAFLEX_SUB),
    Example("paraflex_top", 'Para-flex top 10" (serpentine)', 5, "A different fold: the long line snakes up and down.",
            'Real LaVoce 10" driver firing down into a short front line. The long rear line crosses over the top, '
            'then snakes down, up and down through three vertical channels before joining the front at the mouth. '
            'Tunings about 37 Hz and 137 Hz.', paraflex_top),
    Example("paraflex_mid", 'Para-flex mid 6.5" (inverted)', 5, "Upside down: driver fires up, mouth at the top.",
            'A slim column: the 6.5" driver fires UP into a short front line that ends in a mouth at the top of the '
            'front; the long line runs down the front column, under the partition and straight up the back to join it. Tunings about 69 Hz and '
            '231 Hz.', paraflex_mid),
    Example("bookshelf_tifa6", "SB Acoustics Tifa 6 bookshelf", 2, "A published 2-way kit, full range.",
            "SB Acoustics' own bookshelf kit: a 6.5\" woofer and a 1\" tweeter in a 16 L ported cabinet, built from "
            "their cabinet drawing. Simulated from 18 Hz to 18 kHz: bass, crossover region, baffle diffraction and "
            "directivity in one run.", tifa6),
    Example("bookshelf_sealed_5", "Sealed 5\" 2-way bookshelf", 2, "Small sealed 2-way, full range.",
            "A compact sealed box: gentle bass roll-off that blends well near a wall or with a subwoofer. A 5\" "
            "woofer and a 1\" tweeter, simulated from 18 Hz to 18 kHz.", sealed_bookshelf_5),
    Example("tower_2x6", "2-way tower, two 6\" woofers", 3, "Living-room floorstander, full range.",
            "Two 6\" woofers share the bass in a tall ported cabinet, a 1\" tweeter on top. More bass and output "
            "than a bookshelf; the 3D field shows how the two woofers and the tweeter combine at the crossover.",
            tower_2x6),
    Example("ported_8in", "Ported 8\" 2-way", 3, "A bigger 2-way for the living room, full range.",
            "An 8\" woofer reaches lower and plays louder; the 29 mm tweeter allows the lower crossover an 8\" "
            "needs. Watch how the woofer narrows its dispersion approaching the crossover.", ported_8in),
    Example("bookshelf_pr_5", "Passive radiator 5\" bookshelf", 3, "Bass tuned by a passive radiator, no port.",
            "A passive radiator works like a port without port noise: a cone with no motor, moved by the box "
            "pressure. Its mass sets the tuning. The radiator here is a generic placeholder; simulated from "
            "18 Hz to 18 kHz.", passive_radiator_5),
    Example("horn_top_10", "10\" + horn top", 3, "PA-style top: woofer plus compression driver on a waveguide.",
            "A 10\" woofer for the low mids and a 1\" compression driver on a 90° x 50° waveguide for the highs: "
            "loud, with controlled directivity. Meant to sit on a subwoofer; simulated from 18 Hz to 18 kHz.",
            horn_top_10),
]
BY_ID = {e.id: e for e in EXAMPLES}
