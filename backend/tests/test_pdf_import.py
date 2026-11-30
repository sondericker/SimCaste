"""Datasheet import: label/unit styles of different manufacturers, and a real PDF round trip."""
import pytest

from speakersim.drivers.pdf_import import import_datasheet, parse_text

STYLE_A = """THIELE-SMALL PARAMETERS
Resonance Frequency Fs 42 Hz
DC Resistance Re 5.3 Ω
Voice Coil Inductance Le 0.67 mH
Mechanical Factor Qms 7.8
Electrical Factor Qes 0.39
Total Factor Qts 0.37
Equivalent Air Volume to Cms Vas 113.3 dm³
Effective Piston Area Sd 539 cm²
Moving mass Mms 51.4 g
Force Factor BL 13.5 T·m
Max. Linear Excursion Xmax ± 7.4 mm
Sensitivity (2.83V/1m) 97 dB
Nominal Impedance 8 Ω
"""

STYLE_B = """Fs ........ 28.3 Hz
Re 6.5 ohms
Le 860 uH
Qms 1.46
Qes 0.51
Qts 0.38
Vas 2.01 ft3
Sd 33.1 sq.in
Mms 35.8 g
Cms 0.88 mm/N
BL 9.05 Tm
Xmax 0.28 in
"""

STYLE_TABLE = """Parameter
Fs
32
Hz
Sd
0.121 m2
Vas
187 L
"""


def test_style_a_labels_and_units():
    r, _ = parse_text(STYLE_A)
    assert r["Fs_Hz"] == 42 and r["Re_ohm"] == 5.3 and r["Le_mH"] == 0.67
    assert (r["Qms"], r["Qes"], r["Qts"]) == (7.8, 0.39, 0.37)
    assert r["Vas_L"] == pytest.approx(113.3) and r["Sd_cm2"] == 539 and r["Bl_Tm"] == 13.5
    assert r["Xmax_mm"] == pytest.approx(7.4) and r["sensitivity_dB"] == 97 and r["nominal_impedance_ohm"] == 8


def test_style_b_imperial_and_micro_units():
    r, _ = parse_text(STYLE_B)
    assert r["Le_mH"] == pytest.approx(0.86)
    assert r["Vas_L"] == pytest.approx(2.01 * 28.3168, rel=1e-4)
    assert r["Sd_cm2"] == pytest.approx(33.1 * 6.4516, rel=1e-4)
    assert r["Xmax_mm"] == pytest.approx(0.28 * 25.4)
    assert r["Cms_mm_per_N"] == 0.88


def test_values_on_next_line_and_si_area():
    r, _ = parse_text(STYLE_TABLE)
    assert r["Fs_Hz"] == 32 and r["Sd_cm2"] == pytest.approx(1210) and r["Vas_L"] == 187


def test_pdf_round_trip(tmp_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(8.27, 11.69))
    for i, ln in enumerate(STYLE_A.replace("³", "3").replace("²", "2").splitlines()):
        fig.text(0.1, 0.95 - i * 0.03, ln, fontsize=10)
    pdf = tmp_path / "Faital 12PR320 datasheet.pdf"
    fig.savefig(pdf)
    rec, ev = import_datasheet(pdf)
    assert rec["Fs_Hz"] == 42 and rec["Qts"] == 0.37 and rec["Sd_cm2"] == 539
    assert rec["verified"] is False
    from speakersim.drivers.library import record_to_driver
    rec["id"] = "test-imported"
    d = record_to_driver(rec).complete()
    assert d.Fs == 42
