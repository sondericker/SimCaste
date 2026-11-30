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
                 "expect response ripple that wants DSP equalisation.")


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
]
BY_ID = {e.id: e for e in EXAMPLES}
