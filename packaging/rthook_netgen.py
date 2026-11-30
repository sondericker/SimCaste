# PyInstaller runtime hook. netgen locates its OpenCASCADE DLLs through the
# 'netgen-occt' package metadata, whose file list points outside the frozen app.
# The DLLs are bundled next to the executable instead (see speakersim.spec), so
# make that lookup report "not installed": netgen then skips its own loader and
# Windows resolves the DLLs from the application folder.
import importlib.metadata as _md

_orig_metadata = _md.metadata


def _metadata(name):
    if name.replace("_", "-").lower() == "netgen-occt":
        raise _md.PackageNotFoundError(name)
    return _orig_metadata(name)


_md.metadata = _metadata
