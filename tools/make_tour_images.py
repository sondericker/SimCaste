"""Capture the welcome-tour illustrations from the real app.

    python tools/make_tour_images.py

Writes app/speakersim_app/theme/tour/*.png (re-run after UI changes so the tour stays accurate).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "app" / "speakersim_app" / "theme" / "tour"
EX = ROOT / "app" / "speakersim_app" / "examples"
W = 760  # stored width (the tour scales them to fit)


def main():
    from PySide6.QtCore import QRect, Qt, QTimer
    from PySide6.QtGui import QImage
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from speakersim_app import theme
    from speakersim_app.main_window import MainWindow

    app = QApplication(sys.argv)
    from speakersim_app import gc_guard
    gc_guard.install(app)
    try:
        theme.apply(app)
    except Exception:  # noqa: BLE001
        pass
    OUT.mkdir(parents=True, exist_ok=True)

    def save(img, name, crop: QRect | None = None):
        if isinstance(img, str):
            img = QImage(img)
        else:
            img = img.toImage() if hasattr(img, "toImage") else img
        if crop is not None:
            img = img.copy(crop)
        img = img.scaledToWidth(W, Qt.SmoothTransformation)
        img.save(str(OUT / f"{name}.png"))
        print("wrote", name)

    w = MainWindow()
    w.resize(1500, 900)
    w.show()

    def go():
        try:
            from speakersim_app.wizard.design_wizard import DesignWizard
            # 1 wizard: the type page
            wiz = DesignWizard("in", w)
            wiz.resize(1320, 860); wiz.show(); QTest.qWait(600)
            save(wiz.grab(), "wizard")
            wiz._pick_type("paraflex"); wiz._goto(2); QTest.qWait(700)
            save(wiz.grab(), "wizard_tune")
            wiz.done(0)
            # 2 examples gallery
            from speakersim_app.panels.examples_gallery import ExamplesGallery
            gal = ExamplesGallery(w); gal.resize(1200, 800); gal.show(); QTest.qWait(600)
            save(gal.grab(), "examples")
            gal.close()
            # 3 setup checklist + 3D view on a real project
            w.open_path(str(EX / "paraflex_top" / "paraflex_top.ssim"), confirm=False)
            QTest.qWait(1200)
            w.set_mode("design")
            w.d_setup.raise_(); QTest.qWait(500)
            save(w.grab(), "design")
            # the Design panel with Filters & crossover selected: tree + buttons on the left, controls in Properties
            w.tree.select("crossover"); QTest.qWait(1200)
            save(w.grab(), "setup")
            w.tree.select("enclosure"); QTest.qWait(400)
            # 4 the Simulate page (frequencies, size and time, Run)
            w.set_mode("simulate")
            for _ in range(100):                           # until the background mesh measurement is shown
                QTest.qWait(200)
                if "unknowns" in w.simulate.e_mesh.text():
                    break
            print("simulate page mesh:", w.simulate.e_mesh.text()[:50])
            save(w.grab(), "topbar")
            # 5 analysis workspace
            w.set_mode("analysis"); QTest.qWait(1500)
            save(w.grab(), "analysis")
            # 6 pressure field
            w.set_mode("design"); QTest.qWait(400)
            fb = w.viewport.field_bar
            fb.show_btn.setChecked(True); QTest.qWait(1200)
            fb.freq.setValue(int(fb.freq.maximum() * 0.55)); QTest.qWait(800)
            w.viewport.view_side(); QTest.qWait(600)
            w.viewport.plotter.render(); QTest.qWait(200)
            shot = OUT / "_field.png"
            w.viewport.screenshot(str(shot))
            img = QImage(str(shot))  # the box sits in the middle of a wide view: crop to it
            save(img, "field", QRect(int(img.width() * 0.25), int(img.height() * 0.14),
                                     int(img.width() * 0.62), int(img.height() * 0.66)))
            shot.unlink(missing_ok=True)
            fb.show_btn.setChecked(False)
            # 7 ELI5: the Help Center on a graph page
            from speakersim_app.helpcenter import HelpCenter
            hc = HelpCenter.open(w, "graph:spl"); hc.resize(1240, 820); QTest.qWait(700)
            save(hc.grab(), "eli5")
            hc.close()
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc()
        w.dirty = False
        app.quit()

    QTimer.singleShot(1500, go)
    app.exec()


if __name__ == "__main__":
    main()
