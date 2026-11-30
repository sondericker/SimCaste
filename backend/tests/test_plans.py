"""Build plans: the cut list must reproduce the enclosure exactly, and the PDF must render for every box type."""
import sys
import warnings
from pathlib import Path

import numpy as np
import pytest

APP = Path(__file__).resolve().parents[2] / "app"
EX = APP / "speakersim_app" / "examples"

VARIANTS = [("sealed", {}), ("ported", {}), ("ported", {"port_shape": "slot"}), ("tl", {}), ("bandpass4", {}),
            ("paraflex", {}), ("paraflex", {"pf_fold": "vertical"}), ("paraflex", {"pf_orientation": "up"})]


def _design(kind, change):
    from speakersim.drivers import DriverLibrary
    from speakersim.geometry import wizard_design as wd
    drv = DriverLibrary().get("generic-12-woofer")
    c = wd.recommended(kind, drv)
    for k, v in change.items():
        setattr(c, k, v)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        p, insts, _ = wd.build(c, drv)
    return p, insts[0], drv


@pytest.mark.parametrize("kind,change", VARIANTS)
def test_cutlist_rebuilds_the_enclosure(kind, change):
    from speakersim.geometry.cutlist import build_cutlist, wall_volume_check
    p, inst, drv = _design(kind, change)
    cl = build_cutlist(p, [(inst, drv)])
    # boards add up to exactly the walls + internal panels (minus mouths / slot openings)
    assert abs(wall_volume_check(p, cl)) < 1e-6
    # no two boards overlap
    bs = cl.boards
    for i in range(len(bs)):
        for j in range(i + 1, len(bs)):
            ov = np.minimum(bs[i].hi, bs[j].hi) - np.maximum(bs[i].lo, bs[j].lo)
            assert np.any(ov <= 1e-6), (bs[i].name, bs[j].name)
    # exactly one driver cut-out, inside its board
    holes = [(b, h) for b in bs for h in b.holes if h.what == "driver cut-out"]
    assert len(holes) == 1
    b, h = holes[0]
    u, v = b.size
    assert h.d / 2 <= h.u <= u - h.d / 2 + 1e-6 and h.d / 2 <= h.v <= v - h.d / 2 + 1e-6
    # quantities add up and identical boards are grouped
    assert sum(q for _, _, q, _ in cl.groups) == len(bs)
    assert any(q == 2 and "Side" in n for _, _, q, n in cl.groups)


def test_round_port_gets_a_hole_and_a_tube():
    from speakersim.geometry.cutlist import build_cutlist
    p, inst, drv = _design("ported", {})
    cl = build_cutlist(p, [(inst, drv)])
    assert len(cl.tubes) == 1
    front = next(b for b in cl.boards if b.role == "front")
    assert any(h.what == "port tube" and abs(h.d - cl.tubes[0].outer_d) < 1e-9 for h in front.holes)


def test_fractions_and_units():
    from speakersim.post.plans import fmt_len
    assert fmt_len(0.0254 * 14.5, "in") == '14 1/2"'
    assert fmt_len(0.0254 * 0.75, "in") == '3/4"'
    assert fmt_len(0.019, "mm") == "19 mm"


@pytest.mark.parametrize("example", ["ported_12", "tl_10", "paraflex_top", "bandpass_12", "slot_15"])
def test_plans_pdf_renders(tmp_path, example):
    from speakersim.post.plans import build_cutlist_for, write_plans
    from speakersim.project.io import ProjectDocument
    doc = ProjectDocument.open(EX / example / f"{example}.ssim")
    out = write_plans(doc, tmp_path / "plans.pdf", units="in", png_dir=tmp_path / "png")
    assert Path(out).stat().st_size > 20_000
    cl = build_cutlist_for(doc)
    pages = len(list((tmp_path / "png").glob("page_*.png")))
    inner = any(b.role == "internal" for b in cl.boards)
    assert pages == 3 + (1 if inner else 0) + len(cl.groups)


def test_plans_refuse_imported_cad(tmp_path):
    from speakersim.post.plans import plans_available, write_plans
    from speakersim.project.io import ProjectDocument
    doc = ProjectDocument.open(EX / "paraflex_sub" / "paraflex_sub.ssim")
    ok, why = plans_available(doc)
    assert not ok and "wizard" in why
    with pytest.raises(ValueError):
        write_plans(doc, tmp_path / "x.pdf")
