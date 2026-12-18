# PyInstaller spec: one-folder build (keeps PySide6 / Qt as replaceable shared
# libraries, as the LGPL-3.0 requires). Build with:  tools\build_windows.ps1
# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

datas = []
datas += collect_data_files("speakersim", includes=["drivers/data/*.json"])
datas += collect_data_files("speakersim_app", includes=["theme/brand/*.png", "theme/brand/*.ico", "theme/brand/*.icns", "theme/tour/*.png", "theme/help/*.png",
                                                       "examples/*/*"])
for pkg in ("netgen", "trimesh", "skfem", "pyvista", "pyqtgraph", "matplotlib", "skimage"):
    datas += collect_data_files(pkg)
datas += [(os.path.join(ROOT, "LICENSE-THIRD-PARTY.txt"), ".")]

import glob, sys
binaries = collect_dynamic_libs("netgen")
# OpenCASCADE (netgen-occt) installs its DLLs into <env>/bin, outside site-packages
if sys.platform == "win32":
    binaries += [(f, ".") for f in glob.glob(os.path.join(sys.prefix, "bin", "TK*.dll"))]
else:  # macOS / Linux: netgen-occt ships libTK* shared libraries
    for pat in ("lib/libTK*.dylib", "lib/libTK*.so*"):
        binaries += [(f, ".") for f in glob.glob(os.path.join(sys.prefix, pat))]

hidden = []
for pkg in ("speakersim", "speakersim_app", "skfem", "netgen", "pyvistaqt", "vtkmodules", "fast_simplification",
            "h5netcdf"):     # h5netcdf + h5py (hook in pyinstaller-hooks-contrib): SOFA export
    hidden += collect_submodules(pkg)
hidden += ["scipy.sparse.linalg", "scipy.spatial", "scipy.signal", "PySide6.QtSvg", "_cffi_backend"]
# standard-library modules CuPy (in the optional GPU component, not analysed here) needs at run time
hidden += ["unittest.mock", "asyncio", "bdb", "decimal", "email.parser", "email.feedparser", "html.entities", "shlex",
           "ssl", "uuid", "importlib.resources.readers"]
if sys.platform == "darwin":       # the transient solver on the Apple GPU (Metal) through PyObjC
    hidden += collect_submodules("Metal") + collect_submodules("objc") + ["Foundation", "CoreFoundation"]

a = Analysis(
    [os.path.join(SPECPATH, "launch.py")],
    pathex=[os.path.join(ROOT, "backend"), os.path.join(ROOT, "app")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    # the NVIDIA GPU packages ship only in the separate GPU add-on (not open source: never in the main app)
    excludes=["tkinter", "pytest", "IPython", "notebook", "PyQt5", "PyQt6", "nvmath", "cuda", "nvidia", "cutensor",
              "cupy", "cupy_backends", "cupyx", "fastrlock",    # CuPy ships in the optional GPU component only
              "sounddevice", "_sounddevice_data"],              # measurement was removed (0.3.1): no audio I/O
    # all platforms: netgen's metadata-based OCCT loader points outside the frozen app
    # (KeyError 'tkernel'); the bundled libTK* resolve via the app folder / @rpath instead
    runtime_hooks=[os.path.join(SPECPATH, "rthook_netgen.py")],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="SimCaste",
    icon=os.path.join(ROOT, "app", "speakersim_app", "theme", "brand",
                      "app.ico" if sys.platform == "win32" else "app.icns"),
    console=False,
    version=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="SimCaste")

if sys.platform == "darwin":
    app = BUNDLE(coll, name="SimCaste.app",
                 icon=os.path.join(ROOT, "app", "speakersim_app", "theme", "brand", "app.icns"),
                 bundle_identifier="com.subcastesound.simcaste",
                 info_plist={"CFBundleDisplayName": "SimCaste", "CFBundleShortVersionString": "0.5.1",
                             "NSHighResolutionCapable": True,
                             # oldest macOS the bundled binaries load on (PySide6 6.12's bindings need 26); on older
                             # systems Finder then says so instead of the app silently dying with no window.
                             # tools/build_macos.sh fails the build if any bundled file needs a newer macOS.
                             "LSMinimumSystemVersion": "26.0",
                             "CFBundleDocumentTypes": [{"CFBundleTypeName": "SimCaste project",
                                                        "CFBundleTypeExtensions": ["ssim"],
                                                        "CFBundleTypeRole": "Editor"}]})
