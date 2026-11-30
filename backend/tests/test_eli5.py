"""ELI5 coverage: every graph type and every driver-library field has a plain-language explanation."""
import importlib.util
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "app"
sys.path.insert(0, str(APP))


def _kb():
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
