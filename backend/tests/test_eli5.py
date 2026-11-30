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
