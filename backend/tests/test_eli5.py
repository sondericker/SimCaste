"""ELI5 coverage: every graph type and every driver-library field has a plain-language explanation."""
import importlib.util
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "app"
sys.path.insert(0, str(APP))


def _kb():
    import speakersim_app.eli5  # noqa: F401  (registers the remaining topics)
    from speakersim_app.explain_kb import T, topic_for_label
    return T, topic_for_label


def test_every_graph_explained():
    T, _ = _kb()
    from speakersim_app.analysis.graphs import CATALOG
    missing = [g.id for g in CATALOG if f"graph:{g.id}" not in T]
    assert not missing, f"graphs without ELI5 text: {missing}"


def test_every_driver_field_explained():
    T, _ = _kb()
    from speakersim_app.panels.driver_library import GROUPS
    keys = [k for _, items in GROUPS for k, _, _ in items]
    missing = [k for k in keys if f"param:{k}" not in T]
    assert not missing, f"driver fields without ELI5 text: {missing}"


def test_entries_are_well_formed_and_metric_labels_map():
    T, topic_for_label = _kb()
    for key, (title, plain, why, typ) in T.items():
        assert title and plain and len(plain) > 20, key
    for label in ("Sensitivity", "F3", "F6", "F10", "Max SPL", "Zmin Woofer", "Tuning fb", "Z peak 1"):
        assert topic_for_label(label) in T, label


def test_tooltips_stay_brief():
    """Tooltips are short labels (the ELI5 card holds the explanations)."""
    import ast
    long = []
    for f in (APP / "speakersim_app").rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not isinstance(n, ast.Call):
                continue
            args = [n.args[0]] if isinstance(n.func, ast.Attribute) and n.func.attr == "setToolTip" and n.args else []
            args += [k.value for k in n.keywords if k.arg == "tip"]
            for a in args:
                if isinstance(a, ast.Constant) and isinstance(a.value, str) and len(a.value) > 60:
                    long.append(f"{f.name}:{n.lineno}")
    assert not long, f"tooltips over 60 characters: {long}"


def test_welcome_tour_shows_until_dismissed(tmp_path):
    from PySide6.QtCore import QSettings
    from speakersim_app.tour import PAGES, SETTING, TOUR_DIR, should_show
    s = QSettings(str(tmp_path / "t.ini"), QSettings.IniFormat)
    assert should_show(s)
    s.setValue(SETTING, True)
    assert not should_show(s)
    missing = [img for img, *_ in PAGES if img != "__logo__" and not (TOUR_DIR / f"{img}.png").exists()]
    assert not missing, f"tour images missing (run tools/make_tour_images.py): {missing}"


# ---------------------------------------------------------------- Help Center content
def _content():
    from speakersim_app.eli5 import DEEP, IMAGES, RELATED, TIP, image_path
    from speakersim_app.explain_kb import T
    return T, TIP, DEEP, IMAGES, RELATED, image_path


def test_every_topic_has_brief_tip_and_full_page():
    """Tooltips stay brief; every topic has a long ELI5 page; graphs and driver parameters teach properly."""
    T, TIP, DEEP, *_ = _content()
    assert not [k for k in T if k not in TIP], "topics without a tooltip"
    long_tips = [k for k, v in TIP.items() if len(v) > 120]
    assert not long_tips, f"tooltips over 120 characters: {long_tips}"
    special = {"guide:glossary", "guide:quickstart"}   # rendered from the glossary / quick-start guide
    assert not [k for k in T if k not in DEEP and k not in special], "topics without an ELI5 page"
    thin = [k for k in T if k.split(":")[0] in ("graph", "param") and len(DEEP.get(k, "")) < 450]
    assert not thin, f"graph/parameter pages too short to teach: {thin}"
    for g in ("guide:theory", "guide:fem", "guide:acoustics", "guide:drivers", "guide:enclosures", "guide:reading",
              "guide:accuracy"):
        assert len(DEEP[g]) > 2000, g


def test_help_links_and_images_resolve():
    import re
    from speakersim_app.analysis.graphs import CATALOG
    from speakersim_app.eli5.theory import GLOSSARY
    T, TIP, DEEP, IMAGES, RELATED, image_path = _content()
    bad = []
    for k, text in DEEP.items():
        bad += [("link", k, m) for m in re.findall(r"\[\[(.+?)\]\]", text) if m.split("|")[0].strip() not in T]
        bad += [("img", k, m) for m in re.findall(r"^\s*@img\s+([^|]+)", text, re.M) if image_path(m.strip()) is None]
    bad += [("img", k, n) for k, v in IMAGES.items() for n, _ in v if image_path(n) is None]
    bad += [("related", k, r) for k, v in RELATED.items() for r in v if r not in T]
    bad += [("glossary", t, key) for t, (_, key) in GLOSSARY.items() if key and key not in T]
    bad += [("graph screenshot", g.id, "") for g in CATALOG if image_path(f"graph_{g.id}") is None]
    assert not bad, f"broken help references (run tools/make_help_images.py for images): {bad}"


def test_help_center_renders_every_page(qapp=None):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from speakersim_app.helpcenter import HelpCenter, page_html
    T, *_ = _content()
    for k in T:
        html = page_html(k, 600)
        assert len(html) > 200, k
    hc = HelpCenter()
    hc.show_topic("graph:spl"); hc.show_topic("guide:fem"); hc.back()
    assert hc._current == "graph:spl"
    hc.search.setText("port noise")
    assert "of" in hc.count.text()
    hc.close()
