"""Drive Hornresp (free Windows program by David McBean, closed source) to make the reference data for the
Hornresp cross-check (backend/tests/test_hornresp.py, improvement plan B4).

Development tool only: needs Hornresp installed (default C:\\Users\\<you>\\Hornresp or C:\\Hornresp) and pywinauto
(BSD, not shipped with SimCaste). It types into Hornresp's own windows, so leave the mouse alone while it runs.

    .venv/Scripts/python tools/hornresp_run.py [case ...] [--hornresp C:/path/Hornresp.exe]

For each case in backend/tests/hornresp_cases.py it writes the Hornresp input record built from the SimCaste
design into Hornresp's Import folder, imports it, calculates (closed-box / chamber resonances not masked), exports
all chart data, and copies the record and the chart data to backend/tests/data/hornresp/<case>_record.txt and
<case>.txt. Each import adds a record to Hornresp's own database and files to its Import / Export folders; all
are removed again afterwards.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "tests"))
sys.path.insert(0, str(ROOT / "backend"))
DATA = ROOT / "backend" / "tests" / "data" / "hornresp"
INPUT = "Hornresp - Input Parameters"


def _find_exe(given=None) -> Path:
    for c in ([given] if given else []) + [Path.home() / "Hornresp" / "Hornresp.exe", Path("C:/Hornresp/Hornresp.exe")]:
        if c and Path(c).is_file():
            return Path(c)
    raise SystemExit("Hornresp.exe not found; pass --hornresp")


class Hornresp:
    def __init__(self, exe: Path):
        warnings.filterwarnings("ignore")          # 32-bit target from 64-bit Python: fine for the win32 backend
        from pywinauto import Application
        self.exe = exe
        self.dir = exe.parent
        try:
            self.app = Application(backend="win32").connect(path=str(exe))
        except Exception:
            self.app = Application(backend="win32").start(str(exe), work_dir=str(self.dir))
            time.sleep(6)
        self.dismiss_all()

    # ------------------------------------------------------------ windows
    def visible(self):
        return [w for w in self.app.windows() if w.is_visible()]

    def main(self):
        return next(w for w in self.visible() if w.window_text().startswith("Hornresp -"))

    def boxes(self):
        return [w for w in self.visible() if w.class_name() == "#32770"]

    def press(self, win, text):
        win.set_focus()
        next(c for c in win.children() if c.window_text() == text).click_input()
        time.sleep(1.0)

    def dismiss_all(self, answer="&No"):
        """Close message boxes and the first-run dialogs (OK where offered, else `answer`)."""
        for _ in range(6):
            bx = self.boxes() + [w for w in self.visible() if w.window_text() == "About Hornresp"]
            if not bx:
                return
            b = bx[0]
            texts = [c.window_text() for c in b.children()]
            self.press(b, "OK" if "OK" in texts else answer)

    def to_input(self):
        for _ in range(6):
            self.dismiss_all()
            m = self.main()
            if m.window_text() == INPUT:
                return m
            m.set_focus()
            m.type_keys("{ESC}")
            time.sleep(1.0)
        raise RuntimeError("could not return to the input parameters window")

    def _file_dialog(self, title, name, button):
        d = next(w for w in self.visible() if w.window_text() == title)
        if button == "&Open":
            lb = next(c for c in d.children() if c.class_name() == "ThunderRT6ListBox")
            idx = lb.item_texts().index(name)
            # select with the keyboard: Hornresp ignores programmatic selection, and its item rectangles are in
            # unscaled units on a high-DPI screen, so a click at them can land on the wrong row
            lb.click_input(coords=(5, 5))
            lb.type_keys("{HOME}" + "{DOWN}" * idx)
            time.sleep(0.4)
            if lb.item_texts()[lb.selected_indices()[0]] != name:
                raise RuntimeError(f"could not select {name} in the import list")
        else:
            tb = next(c for c in d.children() if c.class_name() == "ThunderRT6TextBox" and c.is_visible())
            tb.set_focus()
            tb.type_keys(name, with_spaces=True)
            time.sleep(0.4)
        self.press(d, button)

    # ------------------------------------------------------------ actions
    def import_record(self, text: str, name: str):
        """Write `text` to Import/<name>.txt and import it (it becomes the last record)."""
        imp = self.dir / "Import"
        imp.mkdir(exist_ok=True)
        for f in imp.glob("sc_*.txt"):                 # only this tool's own earlier records
            f.unlink()
        crlf = "\r\n".join(text.replace("\r\n", "\n").split("\n"))
        (imp / f"{name}.txt").write_bytes(crlf.encode("latin-1"))
        m = self.to_input()
        m.set_focus()
        m.menu_select("File->Import->Hornresp Record...")
        time.sleep(1.5)
        self._file_dialog("Import Hornresp Record", f"{name}.txt", "&Open")
        time.sleep(1.0)
        err = [b for b in self.boxes() if b.window_text() == "Error"]
        if err:
            msg = " ".join(c.window_text() for c in err[0].children() if c.window_text() != "OK")
            self.press(err[0], "OK")
            for w in self.visible():
                if w.window_text() == "Import Hornresp Record":
                    self.press(w, "Cancel")
            raise RuntimeError(f"Hornresp refused the record: {msg}")
        self.dismiss_all()

    def calculate(self):
        m = self.to_input()
        m.set_focus()
        next(c for c in m.children() if c.window_text() == "&Calculate").click_input()
        time.sleep(3.0)
        for _ in range(6):                          # e.g. "mask closed-box enclosure resonances?" -> No
            bx = self.boxes()
            if not bx:
                break
            texts = [c.window_text() for c in bx[0].children()]
            self.press(bx[0], "&No" if "&No" in texts else "OK")
            time.sleep(2.0)
        t0 = time.time()
        while self.main().window_text() == INPUT and time.time() - t0 < 60:
            time.sleep(1.0)
        if self.main().window_text() == INPUT:
            raise RuntimeError("Hornresp did not calculate (invalid record?)")

    def export_all(self, name: str) -> Path:
        m = self.main()
        m.set_focus()
        m.menu_select("Window->4  Acoustical Power")
        time.sleep(1.5)
        m = self.main()
        m.menu_select("File->Export->All Chart Data...")
        time.sleep(1.5)
        out = self.dir / "Export" / f"{name}.txt"
        if out.exists():
            out.unlink()
        self._file_dialog("Export All Chart Data", name, "&Save")
        self.dismiss_all("&Yes")
        t0 = time.time()
        while not out.exists() and time.time() - t0 < 20:
            time.sleep(0.5)
        return out

    def delete_current(self):
        """Delete the record on show (the imported one) from Hornresp's database."""
        m = self.to_input()
        m.set_focus()
        next(c for c in m.children() if c.window_text() == "&Delete").click_input()
        time.sleep(1.0)
        self.dismiss_all("&Yes")


def run(cases, exe):
    import hornresp_cases as hc
    DATA.mkdir(parents=True, exist_ok=True)
    hr = Hornresp(exe)
    for name in cases:
        rec = hc.record(name)
        tag = f"sc_{name}"[:16]
        hr.import_record(rec, tag)
        hr.calculate()
        out = hr.export_all(tag)
        shutil.copyfile(out, DATA / f"{name}.txt")
        out.unlink()                                    # leave Hornresp's folders as they were
        (hr.dir / "Import" / f"{tag}.txt").unlink(missing_ok=True)
        (DATA / f"{name}_record.txt").write_bytes(rec.encode("latin-1"))
        hr.delete_current()
        print(f"{name}: {DATA / (name + '.txt')}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cases", nargs="*")
    ap.add_argument("--hornresp")
    a = ap.parse_args()
    import hornresp_cases as hc
    run(a.cases or list(hc.CASES), _find_exe(a.hornresp))
