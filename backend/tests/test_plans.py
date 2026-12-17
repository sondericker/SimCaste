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
    inner = any(b.role in ("internal", "chamber") for b in cl.boards)
    assert pages == 3 + (1 if inner else 0) + len(cl.groups)


def test_plans_refuse_imported_cad(tmp_path):
    from speakersim.post.plans import plans_available, write_plans
    from speakersim.project.io import ProjectDocument
    doc = ProjectDocument.open(EX / "paraflex_sub" / "paraflex_sub.ssim")
    ok, why = plans_available(doc)
    assert not ok and "wizard" in why
    with pytest.raises(ValueError):
        write_plans(doc, tmp_path / "x.pdf")


def test_horn_plans(tmp_path):
    """Horn plans: disc stack covers the depth, the CSV follows the profile, 1:1 template layout is true to
    scale, and horns make plans available for imported CAD (horn pages only) and add pages to wizard plans."""
    import numpy as np
    from speakersim.drivers import DriverLibrary
    from speakersim.geometry.horn import Horn, starting_horn
    from speakersim.post.horn_plans import disc_stack, profile_csv, template_layout
    from speakersim.post.plans import plans_available, write_plans
    from speakersim.project.io import ProjectDocument
    h = Horn(profile="exponential", throat_radius=0.0127, mouth_radius=0.06, length=0.08, rim=0.01)
    st = disc_stack(h, 0.018)
    assert len(st) == 5 and st[0]["back"] == pytest.approx(0.0254) and st[-1]["front"] == pytest.approx(0.12)
    assert all(a["front"] == pytest.approx(b["back"]) for a, b in zip(st, st[1:]))
    assert st[-1]["proud"] == pytest.approx(5 * 0.018 - 0.08)
    rows = np.loadtxt(profile_csv(h, "mm").splitlines()[1:], delimiter=",")
    assert rows[0, 1] == pytest.approx(12.7) and rows[-1, 0] == pytest.approx(80) and rows[-1, 1] == pytest.approx(60)
    assert np.allclose(rows[:, 1], h.radius_at(rows[:, 0] / 1000) * 1000, atol=1e-3)
    sideways, nx, ny, lo, (ww, wh), win = template_layout(h, (11.0, 8.5))
    assert nx * ny == 1 and win[2] * 11.0 * 0.0254 == pytest.approx(ww)      # axes width on paper = data span

    lib = DriverLibrary()
    for ex, wizard in (("paraflex_sub", False), ("sealed_10", True)):
        doc = ProjectDocument.open(EX / ex / f"{ex}.ssim")
        base = None
        if wizard:
            write_plans(doc, tmp_path / "base.pdf", units="in", png_dir=tmp_path / "base")
            base = len(list((tmp_path / "base").glob("*.png")))
        d = doc.project.drivers[-1]
        d.horn = starting_horn(lib.get(d.driver_id).piston_radius).to_record()
        assert plans_available(doc)[0]
        out = tmp_path / f"{ex}.pdf"
        write_plans(doc, out, units="mm", png_dir=tmp_path / ex)
        pages = len(list((tmp_path / ex).glob("*.png")))
        assert (tmp_path / f"{ex} horn 1.csv").exists()
        assert pages >= (base or 0) + 3


def test_rect_horn_plans(tmp_path):
    """A rectangular waveguide: one plans page (both plane sections + table), its CSV gives width / height /
    exponent, and a closed STL of the body is saved next to the PDF."""
    import numpy as np
    trimesh = pytest.importorskip("trimesh")
    from speakersim.drivers import DriverLibrary
    from speakersim.geometry.horn import rect_mesh_local, starting_rect_horn
    from speakersim.post.plans import write_plans
    from speakersim.project.io import ProjectDocument
    doc = ProjectDocument.open(EX / "paraflex_sub" / "paraflex_sub.ssim")
    d = doc.project.drivers[-1]
    h = starting_rect_horn(DriverLibrary().get(d.driver_id).piston_radius, 90, 50)
    d.horn = h.to_record()
    write_plans(doc, tmp_path / "r.pdf", units="mm", png_dir=tmp_path / "png")
    assert len(list((tmp_path / "png").glob("*.png"))) == 1
    rows = np.loadtxt((tmp_path / "r horn 1.csv").read_text().splitlines()[1:], delimiter=",")
    assert rows[-1, 1] * 2 == pytest.approx(h.mouth_width * 1000, rel=1e-4) and rows[-1, 3] == pytest.approx(6.0)
    m = trimesh.load(tmp_path / "r horn 1.stl")
    assert m.is_watertight and abs(m.volume) == pytest.approx(rect_mesh_local(h).volume() * 1e9, rel=0.01)


def test_wizard_mid_chamber_and_ports_in_the_plans(tmp_path):
    """A wizard design's midrange chamber is five boards around its air box, and its general ports (front, back,
    slot) get their holes, tubes and duct cut-out; the drawings render."""
    from types import SimpleNamespace
    from speakersim.drivers import DriverLibrary
    from speakersim.geometry import wizard, wizard_elements as we
    from speakersim.geometry.cutlist import build_cutlist, wall_volume_check
    import speakersim.post.plans as plans
    lib = DriverLibrary()
    c = we.template("ported", lib.get("generic-12-woofer"), lib)
    c.elements.append(we.new_element("mid", "generic-6.5-mid"))
    c.elements.append(we.new_element("port", diameter=0.05, face="back"))
    c.elements.append(we.new_element("port", shape="slot", slot_w=0.15, slot_h=0.03, face="front"))
    we.sync(c, lib)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        p, insts, _ = we.build(c, lib)
    assert p.get("chambers") and p.get("ports")
    cl = build_cutlist(p, [(i, lib.get(i["driver_id"])) for i in insts])
    pod = [b for b in cl.boards if b.role == "chamber"]
    assert len(pod) == 5
    (olo, ohi), (ilo, ihi) = wizard.pod_boxes(p["chambers"][0])
    # the five boards fill the pod's shell exactly (outer box minus air box)
    assert sum(float(np.prod(b.hi - b.lo)) for b in pod) == pytest.approx(
        float(np.prod(np.array(ohi) - olo) - np.prod(np.array(ihi) - ilo)), rel=1e-9)
    assert abs(wall_volume_check(p, cl)) < 1e-9
    front = next(b for b in cl.boards if b.role == "front")
    back = next(b for b in cl.boards if b.role == "back")
    assert any(h.what == "port tube" for h in back.holes)
    assert any(x.what == "slot port" for x in front.cutouts)
    assert len(cl.tubes) == sum(1 for pt in p["ports"] if pt.get("shape", "round") == "round")
    doc = SimpleNamespace(project=SimpleNamespace(name="t", enclosure=SimpleNamespace(kind="wizard", params=p),
                                                  drivers=[], units="in", runs=[]))
    orig = plans.build_cutlist_for
    plans.build_cutlist_for = lambda doc, lib=None: cl
    try:
        out = plans.write_plans(doc, tmp_path / "plans.pdf", units="in", png_dir=tmp_path / "png")
    finally:
        plans.build_cutlist_for = orig
    assert Path(out).stat().st_size > 20_000
    assert len(list((tmp_path / "png").glob("page_*.png"))) == 3 + 1 + len(cl.groups)
