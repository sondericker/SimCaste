"""Published designs: enclosures that driver manufacturers recommend (or sell as kits), as wizard starting points.

Every entry cites where its numbers come from; nothing here is estimated. Where a source leaves something out
(a tuning, a crossover), the entry says so and SimCaste's own suggestion is used and labelled as such.

Volumes are net internal volumes as published. Port sizes are not part of most recommendations: the wizard sizes
a port that reaches the published tuning and fits the box, and its checks report the port's air speed.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..constants import C0
from ..drivers import DriverLibrary
from ..geometry import wizard_design as wd
from .model import DriverInstance, EnclosureSpec, Project


@dataclass
class PublishedDesign:
    id: str
    title: str
    maker: str
    use: str                    # "Subwoofer", "PA bass", "Mid-bass", "Bookshelf 2-way", ...
    kind: str                   # wizard type: sealed | ported
    driver_id: str
    volume_l: float             # published net volume (litres)
    fb: float | None            # published tuning (Hz); None for sealed
    source: str                 # URL
    published: str              # what the source states, in short
    notes: str = ""
    tweeter_id: str | None = None
    outer_mm: tuple | None = None        # published outside W x H x D (mm): the box is built at exactly this size
    port_d_mm: float | None = None       # published port inner diameter (mm)
    port_len_mm: float | None = None     # published port length (mm); with volume and diameter it sets the tuning
    tags: list = field(default_factory=list)
    n_woofers: int = 1                   # several identical woofers, each with the published volume (summed here)
    wiring: str = "parallel"
    port_shape: str = "round"

    def tuning(self) -> float | None:
        """The tuning: as published, or computed from the published port (Helmholtz, with end corrections)."""
        if self.fb:
            return self.fb
        if self.port_d_mm and self.port_len_mm:
            from ..lumped.reference import port_end_correction
            r = self.port_d_mm / 2000
            A = np.pi * r * r
            L = self.port_len_mm / 1000 + port_end_correction(r)
            return float(C0 / (2 * np.pi) * np.sqrt(A / (self.volume_l / 1000 * L)))
        return None


_BC = "B&C Speakers product page (8 Ω), recommended enclosure"
_18 = "Eighteen Sound product page (8 Ω), Recommended Enclosure / Recommended Tuning"

DESIGNS = [
    PublishedDesign("bc-18sw115-vented", "B&C 18SW115 vented subwoofer", "B&C Speakers", "Subwoofer", "ported",
                    "bc-18sw115", 150.0, 35.0, "https://www.bcspeakers.com/en/products/lf-driver/18/8/18SW115",
                    f"{_BC}: 150 dm³, tuned to 35 Hz."),
    PublishedDesign("bc-15sw115-vented", "B&C 15SW115 vented subwoofer", "B&C Speakers", "Subwoofer", "ported",
                    "bc-15sw115", 90.0, 40.0, "https://www.bcspeakers.com/en/products/lf-driver/15/8/15SW115",
                    f"{_BC}: 90 dm³, tuned to 40 Hz."),
    PublishedDesign("bc-12ndl76-vented", "B&C 12NDL76 vented bass", "B&C Speakers", "PA bass", "ported",
                    "bc-12ndl76", 42.0, 65.0, "https://www.bcspeakers.com/en/products/lf-driver/12/8/12NDL76",
                    f"{_BC}: 42 dm³, tuned to 65 Hz.",
                    "A high tuning: this is a punchy PA mid-bass box, meant to be used with a subwoofer."),
    PublishedDesign("bc-8ndl51-vented", "B&C 8NDL51 vented mid-bass", "B&C Speakers", "Mid-bass", "ported",
                    "bc-8ndl51", 14.0, 65.0, "https://www.bcspeakers.com/en/products/lf-driver/8/8/8NDL51",
                    f"{_BC}: 14 dm³, tuned to 65 Hz."),
    PublishedDesign("18s-18nlw9601-vented", "Eighteen Sound 18NLW9601 vented subwoofer", "Eighteen Sound",
                    "Subwoofer", "ported", "18sound-18nlw9601", 200.0, 40.0,
                    "https://www.eighteensound.it/en/products/lf-driver/18-0/8/18NLW9601",
                    f"{_18}: 200 dm³, 40 Hz."),
    PublishedDesign("18s-15nlw9300-vented", "Eighteen Sound 15NLW9300 vented bass", "Eighteen Sound", "PA bass",
                    "ported", "18sound-15nlw9300", 100.0, 44.0,
                    "https://www.eighteensound.it/en/products/lf-driver/15-0/8/15NLW9300",
                    f"{_18}: 100 dm³, 44 Hz.",
                    "The maker describes it as a woofer for compact vented enclosures of 65-130 litres."),
    PublishedDesign("18s-10nmb420-vented", "Eighteen Sound 10NMB420 vented mid-bass", "Eighteen Sound", "Mid-bass",
                    "ported", "18sound-10nmb420", 25.0, 70.0,
                    "https://www.eighteensound.it/en/products/lf-driver/10-0/8/10nmb420",
                    f"{_18}: 25 dm³, 70 Hz."),
    PublishedDesign("18s-6nd410-closed", "Eighteen Sound 6ND410 closed midrange", "Eighteen Sound", "Midrange",
                    "sealed", "18sound-6nd410", 30.0, None,
                    "https://www.eighteensound.it/en/products/lf-driver/6-5/8/6ND410",
                    "Eighteen Sound product page (8 Ω): Recommended Enclosure 30 dm³ (no tuning published).",
                    "The page gives a volume but no tuning and says the driver suits closed or reflex boxes, so this "
                    "template is a closed (sealed) box of the recommended volume."),
    PublishedDesign("dayton-rss390hf-sealed", "Dayton Audio RSS390HF-4 sealed subwoofer", "Dayton Audio",
                    "Subwoofer", "sealed", "dayton-rss390hf-4", 2.88 * 28.3168, None,
                    "https://www.daytonaudio.com/product/126/rss390hf-4-15-reference-hf-subwoofer-4-ohm",
                    "Dayton Audio product page: optimum sealed box 2.88 ft³ (81.6 L), F3 37 Hz (BassBox).",
                    "The same page lists a vented 8.96 ft³ box without its tuning, so only the sealed one is "
                    "included."),
    PublishedDesign("sb-tifa6", "SB Acoustics Tifa 6 (2-way bookshelf kit)", "SB Acoustics", "Bookshelf 2-way",
                    "ported", "sbacoustics-sb16pfcr25-4", 16.1, None,
                    "https://sbacoustics.com/wp-content/uploads/2026/05/Tifa-6-cabinet-drawing.pdf",
                    "SB Acoustics Tifa 6 cabinet drawing: internal volume 16.1 L, cabinet about 180 × 380.5 × 270 mm, "
                    "port tube Ø50 mm (2 mm wall) × 160 mm. Woofer SB16PFCR25-4, tweeter SB26ST-C000-5.",
                    "The drawing does not include the crossover, so the crossover is SimCaste's suggested starting "
                    "point (design your own on the Crossover page). The tuning is computed from the published port "
                    "and volume; the port tube's flare is not modelled. The drawing's 180 mm baffle is narrower "
                    "than SimCaste allows for this woofer's hole plus wood at each side, so the box keeps the "
                    "published volume and the drawing's proportions but comes out a little wider. Where the port "
                    "sits on the cabinet is not taken from the drawing.",
                    tweeter_id="sbacoustics-sb26st-c000-5", outer_mm=(180.0, 380.5, 270.0), port_d_mm=46.0,
                    port_len_mm=160.0),
]
_BC2 = "B&C Speakers product page (8 Ω), Recommended enclosure / Recommended tuning"
DESIGNS += [
    PublishedDesign("bc-21sw152-vented", "B&C 21SW152 vented subwoofer", "B&C Speakers", "Subwoofer", "ported",
                    "bc-21sw152", 190.0, 33.0, "https://www.bcspeakers.com/en/products/lf-driver/21/8/21SW152",
                    f"{_BC2}: 190 dm³, 33 Hz.", port_shape="slot"),
    PublishedDesign("bc-21ds115-vented", "B&C 21DS115 vented subwoofer", "B&C Speakers", "Subwoofer", "ported",
                    "bc-21ds115", 170.0, 40.0, "https://www.bcspeakers.com/en/products/lf-driver/21/8/21DS115",
                    f"{_BC2}: 170 dm³, 40 Hz.", port_shape="slot"),
    PublishedDesign("18s-21nlw9601-vented", "Eighteen Sound 21NLW9601 vented subwoofer", "Eighteen Sound",
                    "Subwoofer", "ported", "18sound-21nlw9601", 200.0, 38.0,
                    "https://www.eighteensound.it/en/products/lf-driver/21-0/8/21NLW9601",
                    f"{_18}: 200 dm³, 38 Hz.", port_shape="slot"),
    PublishedDesign("bc-18ds115-vented", "B&C 18DS115 vented subwoofer", "B&C Speakers", "Subwoofer", "ported",
                    "bc-18ds115", 100.0, 40.0, "https://www.bcspeakers.com/en/products/lf-driver/18/8/18DS115",
                    f"{_BC2}: 100 dm³, 40 Hz.",
                    "A very low Qts (0.20) driver: compact and efficient, with little deep bass unless equalised."),
    PublishedDesign("bc-18tbw100-vented", "B&C 18TBW100 vented subwoofer", "B&C Speakers", "Subwoofer", "ported",
                    "bc-18tbw100", 200.0, 32.0, "https://www.bcspeakers.com/en/products/lf-driver/18/8/18TBW100",
                    f"{_BC2}: 200 dm³, 32 Hz.", port_shape="slot"),
    PublishedDesign("bc-15tbw100-vented", "B&C 15TBW100 vented subwoofer", "B&C Speakers", "Subwoofer", "ported",
                    "bc-15tbw100", 95.0, 40.0, "https://www.bcspeakers.com/en/products/lf-driver/15/8/15TBW100",
                    f"{_BC2}: 95 dm³, 40 Hz."),
    # big multi-woofer subs: each woofer gets the maker's recommended volume (the tuning is unchanged)
    PublishedDesign("bc-21sw152-x2", "Double B&C 21SW152 subwoofer (2 × 190 L)", "B&C Speakers", "Big subwoofer",
                    "ported", "bc-21sw152", 2 * 190.0, 33.0,
                    "https://www.bcspeakers.com/en/products/lf-driver/21/8/21SW152",
                    f"{_BC2}: 190 dm³, 33 Hz per driver.",
                    "Two drivers sharing one box, each with the recommended volume (SimCaste doubles the volume and "
                    "port area; the tuning stays as published). Parallel wiring: about 4 Ω.",
                    n_woofers=2, port_shape="slot"),
    PublishedDesign("18s-18nlw9601-x4", "Quad Eighteen Sound 18NLW9601 subwoofer (4 × 200 L)", "Eighteen Sound",
                    "Big subwoofer", "ported", "18sound-18nlw9601", 4 * 200.0, 40.0,
                    "https://www.eighteensound.it/en/products/lf-driver/18-0/8/18NLW9601",
                    f"{_18}: 200 dm³, 40 Hz per driver.",
                    "Four drivers two abreast in one box, each with the recommended volume (SimCaste scales the volume "
                    "and port area; the tuning stays as published). Series-parallel wiring keeps about 8 Ω.",
                    n_woofers=4, wiring="series_parallel", port_shape="slot"),
    PublishedDesign("bc-21ds115-x4", "Quad B&C 21DS115 subwoofer (4 × 170 L)", "B&C Speakers", "Big subwoofer",
                    "ported", "bc-21ds115", 4 * 170.0, 40.0,
                    "https://www.bcspeakers.com/en/products/lf-driver/21/8/21DS115",
                    f"{_BC2}: 170 dm³, 40 Hz per driver.",
                    "Four 21-inch drivers two abreast, each with the recommended volume (scaled by SimCaste; tuning as "
                    "published). Series-parallel wiring keeps about 8 Ω.",
                    n_woofers=4, wiring="series_parallel", port_shape="slot"),
]
BY_ID = {d.id: d for d in DESIGNS}


def choice_for(d: PublishedDesign, lib: DriverLibrary | None = None) -> wd.Choice:
    """Wizard choice for a published design (volume, tuning and drivers as published)."""
    lib = lib or DriverLibrary()
    drv = lib.get(d.driver_id)
    tw = lib.get(d.tweeter_id) if d.tweeter_id else None
    c = wd.recommended(d.kind, drv)
    if d.n_woofers > 1:
        wd.scale_for_woofers(c, d.n_woofers)
        c.woofer_wiring = d.wiring
    if d.kind == "ported" and d.port_shape == "slot":
        c.port_shape = "slot"
        c.proportions = "Classic bookshelf (0.65 : 1 : 0.8)" if d.n_woofers < 3 else c.proportions
    c.volume = d.volume_l / 1000.0
    fb = d.tuning()
    if fb:
        c.fb = float(fb)
    if tw is not None:
        c.tweeter_id = tw.id
        c.xo_freq = wd.recommended_xo(drv, tw)
    if d.port_d_mm:
        c.port_shape, c.port_diameter = "round", d.port_d_mm / 1000.0
    if d.outer_mm:
        vol = c.volume
        wd.set_outer_dims(c, drv, tw, [x / 1000.0 for x in d.outer_mm])
        c.volume = vol          # keep the published net volume; the shape follows the drawing's proportions
    elif d.kind == "ported" and c.port_shape == "round":
        c.port_diameter = max(c.port_diameter, wd.min_port_diameter(c, drv))
        wd.fit_port(c, drv)
    elif d.kind == "ported":
        # a slot as tall as a quiet round port's area needs over the box's inside width (air speed, all woofers)
        rnd = wd.Choice(**{**c.__dict__, "port_shape": "round"})
        A = np.pi * (wd.min_port_diameter(rnd, drv) / 2) ** 2 * max(1, d.n_woofers)
        inner_w = wd.build(c, drv)[0]["inner"][0]
        c.slot_height = float(np.clip(A / inner_w, 0.015, 0.4))
        wd.fit_port(c, drv)
    if tw is not None:
        c.tweeter_level_db = wd.match_tweeter_level(c, drv, tw)
    return c


def project_for(d: PublishedDesign, lib: DriverLibrary | None = None) -> Project:
    """A complete project (enclosure, drivers, crossover) for a published design."""
    lib = lib or DriverLibrary()
    drv = lib.get(d.driver_id)
    c = choice_for(d, lib)
    tw = lib.get(d.tweeter_id) if d.tweeter_id else None
    params, insts, _ = wd.build(c, drv, tw)
    p = Project(name=d.title, enclosure=EnclosureSpec(kind="wizard", params=params),
                drivers=[DriverInstance(**i) for i in insts], notes=f"{d.published} Source: {d.source}")
    if tw is None and d.n_woofers > 1:
        p.crossover = {"enabled": True, "voltage": 2.83, "channels": [
            {"name": "Low (woofers)", "drivers": [i.id for i in p.drivers], "wiring": d.wiring, "role": "low",
             "hp": None, "lp": None, "gain_db": 0.0, "delay_s": 0.0, "polarity": 1}]}
    if tw is not None:
        woof = [i for i in p.drivers if lib.get(i.driver_id).kind != "tweeter"]
        twt = [i for i in p.drivers if lib.get(i.driver_id).kind == "tweeter"]
        p.crossover = {"enabled": True, "voltage": 2.83, "channels": [
            {"name": "Low (woofer)", "drivers": [i.id for i in woof], "wiring": "parallel", "role": "low",
             "hp": None, "lp": wd.xo_spec(c, False), "gain_db": 0.0, "delay_s": 0.0, "polarity": 1},
            {"name": "High (tweeter)", "drivers": [i.id for i in twt], "wiring": "parallel", "role": "high",
             "hp": wd.xo_spec(c, True), "lp": None, "gain_db": float(c.tweeter_level_db), "delay_s": 0.0,
             "polarity": int(c.tweeter_polarity)}]}
    return p


def describe(d: PublishedDesign) -> str:
    vol = f"{d.volume_l:.0f} L" if d.volume_l >= 20 else f"{d.volume_l:.1f} L"
    fb = d.tuning()
    t = {"sealed": "Sealed", "ported": "Ported"}[d.kind]
    if d.n_woofers > 1:
        t = f"{d.n_woofers} drivers · {t}"
    return f"{t} · {vol}" + (f" · {fb:.0f} Hz" if fb and d.kind == "ported" else "")


