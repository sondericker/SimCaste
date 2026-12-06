""".ssim project files.

A .ssim file is a zip:
    project.json            Project.to_dict()
    assets/<file>           imported CAD (copied in, so projects are portable)
    results/<run-id>/...    SweepResult.save() output for each run
    measurements/<id>/ir.npz  impulse response (+ noise estimate) of each acoustic measurement

While open, a project lives in a temporary working folder (`ProjectDocument.workdir`);
saving zips that folder atomically (write to .tmp, then replace).
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path

from .model import Project

PROJECT_JSON = "project.json"


class ProjectDocument:
    def __init__(self, project: Project | None = None, path: str | Path | None = None):
        self.project = project or Project()
        self.path = Path(path) if path else None
        self.workdir = Path(tempfile.mkdtemp(prefix="speakersim_"))
        (self.workdir / "assets").mkdir()
        (self.workdir / "results").mkdir()
        (self.workdir / "measurements").mkdir()

    # ------------------------------------------------------------ files
    @property
    def assets_dir(self) -> Path:
        return self.workdir / "assets"

    def results_dir(self, run_id: str) -> Path:
        return self.workdir / "results" / run_id

    def add_asset(self, src: str | Path) -> str:
        """Copy a CAD file into the project; returns its asset name."""
        src = Path(src)
        name = src.name
        stem, suf, k = src.stem, src.suffix, 1
        while (self.assets_dir / name).exists() and not _same_file(self.assets_dir / name, src):
            k += 1
            name = f"{stem}_{k}{suf}"
        shutil.copy2(src, self.assets_dir / name)
        return name

    def asset_path(self, name: str) -> Path:
        p = self.assets_dir / name
        if not p.exists():
            raise FileNotFoundError(f"asset '{name}' missing from project")
        return p

    def load_run(self, run_id: str):
        from ..fem.simulation import SweepResult
        return SweepResult.load(self.results_dir(run_id))

    # ------------------------------------------------------------ measurements
    def measurement_dir(self, mid: str) -> Path:
        return self.workdir / "measurements" / mid

    def save_measurement(self, rec, ir, noise=None, extras=None):
        """Store a measurement's arrays (and optional extras such as harmonic responses) and add its record."""
        import numpy as np
        d = self.measurement_dir(rec.id)
        d.mkdir(parents=True, exist_ok=True)
        ex = {f"x_{k}": np.asarray(v) for k, v in (extras or {}).items()}
        np.savez_compressed(d / "ir.npz", ir=np.asarray(ir, np.float64),
                            noise=np.asarray(noise if noise is not None else [], np.float64), **ex)
        if rec not in self.project.measurements:
            self.project.measurements.append(rec)

    def load_measurement(self, mid: str):
        """(impulse response, noise estimate or None)."""
        import numpy as np
        with np.load(self.measurement_dir(mid) / "ir.npz") as z:
            ir, noise = z["ir"], z["noise"]
        return ir, (noise if noise.size == ir.size else None)

    def load_measurement_extras(self, mid: str) -> dict:
        import numpy as np
        with np.load(self.measurement_dir(mid) / "ir.npz") as z:
            return {k[2:]: z[k] for k in z.files if k.startswith("x_")}

    def delete_measurement(self, mid: str):
        self.project.measurements = [m for m in self.project.measurements if m.id != mid]
        shutil.rmtree(self.measurement_dir(mid), ignore_errors=True)

    def delete_run(self, run_id: str):
        self.project.runs = [r for r in self.project.runs if r.id != run_id]
        shutil.rmtree(self.results_dir(run_id), ignore_errors=True)

    # ------------------------------------------------------------ save / open
    def save(self, path: str | Path | None = None):
        path = Path(path) if path else self.path
        if path is None:
            raise ValueError("no file name given")
        if path.suffix.lower() != ".ssim":
            path = path.with_suffix(".ssim")
        (self.workdir / PROJECT_JSON).write_text(json.dumps(self.project.to_dict(), indent=2), encoding="utf-8")
        tmp = path.with_suffix(".ssim.tmp")
        keep = {m.id for m in self.project.measurements}
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(self.workdir.rglob("*")):
                rel = f.relative_to(self.workdir)
                if rel.parts[0] == "measurements" and len(rel.parts) > 1 and rel.parts[1] not in keep:
                    continue        # data of a measurement that was removed
                if rel.as_posix() == "crash.txt":
                    continue        # the simulation worker's crash trace (project.jobs) is not part of the project
                if f.is_file():
                    z.write(f, rel.as_posix())
        os.replace(tmp, path)
        self.path = path

    @staticmethod
    def open(path: str | Path) -> "ProjectDocument":
        path = Path(path)
        doc = ProjectDocument(path=path)
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():  # guard against zip-slip
                target = (doc.workdir / name).resolve()
                if not str(target).startswith(str(doc.workdir.resolve())):
                    raise ValueError(f"unsafe path in project file: {name}")
            z.extractall(doc.workdir)
        doc.project = Project.from_dict(json.loads((doc.workdir / PROJECT_JSON).read_text(encoding="utf-8")))
        # drop run records whose data is missing
        doc.project.runs = [r for r in doc.project.runs if (doc.results_dir(r.id) / "sweep.npz").exists()]
        (doc.workdir / "measurements").mkdir(exist_ok=True)
        doc.project.measurements = [m for m in doc.project.measurements
                                    if (doc.measurement_dir(m.id) / "ir.npz").exists()]
        return doc

    def close(self):
        shutil.rmtree(self.workdir, ignore_errors=True)

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


def _same_file(a: Path, b: Path) -> bool:
    try:
        return a.stat().st_size == b.stat().st_size and a.read_bytes() == b.read_bytes()
    except OSError:
        return False
