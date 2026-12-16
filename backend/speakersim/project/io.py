""".ssim project files.

A .ssim file is a zip:
    project.json            Project.to_dict()
    assets/<file>           imported CAD (copied in, so projects are portable)
    results/<run-id>/...    SweepResult.save() output for each run
    measurements/...        only in projects from SimCaste 0.3 and older: kept as it was, no longer used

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
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(self.workdir.rglob("*")):
                rel = f.relative_to(self.workdir)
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


def safe_filename(name: str, fallback: str = "project") -> str:
    """A project name as a file name valid on Windows and macOS: inch marks become "-inch" (10" -> 10-inch),
    other characters files can't hold are dropped."""
    import re
    s = re.sub(r"(\d)\s*(?:\"|”|'')", r"\1-inch", str(name or ""))
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f“”]', "", s)
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s or fallback
