"""Digitising a datasheet graph (post/digitize.py) on a drawn picture with a known curve."""
import numpy as np
import pytest

from speakersim.post import digitize as dg

W, H = 900, 540
X0, X1 = 60, 860            # 20 Hz .. 20 kHz
Y0, Y1 = 500, 20            # 50 .. 110 dB


def _xpix(f):
    return X0 + (X1 - X0) * np.log10(f / 20.0) / 3.0


def _ypix(v):
    return Y0 + (Y1 - Y0) * (v - 50.0) / 60.0


def _spl(f):
    return 90 - 12 * np.log10(1 + (60 / f) ** 4) / 2 - 8 * np.log10(1 + (f / 8000) ** 6) / 2 \
        + 3 * np.exp(-np.log2(f / 1500) ** 2 * 4)


def _picture(grid=(200, 200, 200), curves=((0, 0, 0), (230, 30, 40)), width=2):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    for dec in (20, 200, 2000):
        for m in range(1, 10):
            f = dec * m / 2 if dec == 20 else dec * m / 2
            if 20 <= f <= 20000:
                d.line([(_xpix(f), Y1), (_xpix(f), Y0)], fill=grid, width=1)
    for v in range(50, 111, 10):
        d.line([(X0, _ypix(v)), (X1, _ypix(v))], fill=grid, width=1)
    d.rectangle([X0, Y1, X1, Y0], outline=(0, 0, 0), width=2)
    f = np.geomspace(25, 18000, 600)
    for k, col in enumerate(curves):
        y = _spl(f) - 15 * k
        d.line(list(zip(_xpix(f), _ypix(y))), fill=col, width=width)
    return np.asarray(im, dtype=np.uint8)


AX = dg.Axis(_xpix(100.0), 100.0, _xpix(10000.0), 10000.0, log=True)
AY = dg.Axis(_ypix(60.0), 60.0, _ypix(100.0), 100.0)


def _check(rec, offset=0.0):
    f = np.asarray(rec["f"])
    err = np.asarray(rec["mag"]) - (_spl(f) - offset)
    assert f[0] < 30 and f[-1] > 15000
    assert np.median(np.abs(err)) < 0.2 and np.max(np.abs(err)) < 0.8


def test_axes_round_trip_and_checks():
    assert np.isclose(AX.value(AX.pixel(1234.0)), 1234.0) and np.isclose(AY.value(AY.pixel(87.0)), 87.0)
    for bad in (dg.Axis(10, 100, 11, 1000, True), dg.Axis(10, 100, 200, 100), dg.Axis(10, 0, 200, 100, True)):
        with pytest.raises(ValueError):
            bad.check()


@pytest.mark.parametrize("grid", [(200, 200, 200), (0, 0, 0)])
def test_trace_a_black_curve(grid):
    """Grey grid, and a black grid in the curve's own colour (the vertical lines are stepped over)."""
    img = _picture(grid)
    f0 = 400.0
    pts = dg.trace(img, _xpix(f0), _ypix(_spl(f0)) + 1)          # a click a pixel off the line
    rec = dg.to_record(AX, AY, pts, "spl", "black", "sheet.png")
    _check(rec)
    assert rec["source"] == "sheet.png" and rec["phase"] is None and len(rec["f"]) < 600


def test_trace_the_red_curve_only():
    img = _picture()
    f0 = 3000.0
    pts = dg.trace(img, _xpix(f0), _ypix(_spl(f0) - 15))
    _check(dg.to_record(AX, AY, pts, "spl", "red"), offset=15)


def test_hand_points_and_the_file(tmp_path):
    from PIL import Image
    p = tmp_path / "sheet.png"
    Image.fromarray(_picture()).save(p)
    img = dg.load_image(p)
    assert img.shape == (H, W, 3)
    f = np.array([50.0, 200, 1000, 5000, 15000])
    pts = np.c_[_xpix(f), _ypix(_spl(f))]
    rec = dg.to_record(AX, AY, pts[::-1], "z", "by hand")
    assert np.allclose(rec["f"], f, rtol=1e-6) and np.allclose(rec["mag"], _spl(f), atol=1e-6)
    from speakersim.post.reference import check
    assert check(rec) == rec
    with pytest.raises(ValueError):
        dg.to_record(AX, AY, pts[:2], "spl", "two")


@pytest.mark.parametrize("grid", [(200, 200, 200), (0, 0, 0)])
def test_trace_a_jpeg(grid):
    """A JPEG (blurred colours, ringing round the lines), clicked on a grid-line crossing: the curve, not the grid."""
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(_picture(grid)).save(buf, "JPEG", quality=75)
    img = np.asarray(Image.open(buf).convert("RGB"))
    for k, f0 in ((0, 400.0), (1, 3000.0)):                      # 3 kHz: on a vertical grid line
        pts = dg.trace(img, _xpix(f0), _ypix(_spl(f0) - 15 * k))
        _check(dg.to_record(AX, AY, pts, "spl", "jpeg"), offset=15 * k)


def test_dialog_calibrate_trace_erase_and_add():
    import os
    import sys
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from speakersim_app.analysis.digitize_dialog import DigitizeDialog
    dlg = DigitizeDialog(kind="spl")
    ok = dlg.bb.buttons()[0]
    dlg.set_image(_picture(), "sheet.png")
    assert dlg.mode == "x1" and not ok.isEnabled() and dlg.name.text() == "sheet"
    dlg.spins["y1"].setValue(60.0)
    for k, x, y in (("x1", _xpix(100.0), 0), ("x2", _xpix(10000.0), 0), ("y1", 0, _ypix(60.0)),
                    ("y2", 0, _ypix(100.0))):
        assert dlg.mode == k
        dlg.click(x, y)
    assert dlg.mode == "trace"
    dlg.click(_xpix(400.0), _ypix(_spl(400.0)))
    n = len(dlg.pts)
    assert n > 500 and ok.isEnabled()
    dlg._set_mode("erase")
    dlg.click(_xpix(1000.0), _ypix(_spl(1000.0)))
    assert n - 30 < len(dlg.pts) < n
    dlg._set_mode("add")
    dlg.click(_xpix(1000.0), _ypix(_spl(1000.0)))
    dlg.accept()
    rec = dlg.record
    _check(rec)
    assert rec["kind"] == "spl" and rec["source"] == "sheet.png" and rec["name"] == "sheet"
    dlg2 = DigitizeDialog(kind="z")
    assert dlg2.spins["y2"].suffix() == " Ω"
