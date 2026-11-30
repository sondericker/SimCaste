#!/usr/bin/env bash
# Build SimCaste.app and SimCaste.dmg on macOS (run on a Mac; it cannot be cross-built from Windows).
#   bash tools/build_macos.sh
# Needs Python 3.12 from python.org (only on the build Mac; the .dmg bundles everything).
set -euo pipefail
cd "$(dirname "$0")/.."

PY=${PYTHON:-python3.12}
if [ ! -x .venv/bin/python ]; then
  "$PY" -m venv .venv
fi
.venv/bin/pip install --upgrade pip wheel
# requirements.txt was frozen on Windows; install the cross-platform set, then the project itself
grep -v -i -E "^(pywin32|pefile|pywin32-ctypes)" requirements.txt > /tmp/simcaste-req.txt || true
.venv/bin/pip install -r /tmp/simcaste-req.txt
.venv/bin/pip install -e .

.venv/bin/python tools/make_brand_assets.py            # also writes app.icns
.venv/bin/python -m pytest -q -m "not slow"             # sanity check before packaging
.venv/bin/python -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging/speakersim.spec

# smoke test: the frozen app must start, load the example and render
dist/SimCaste.app/Contents/MacOS/SimCaste --example --screenshot build/smoke.png
test -f build/smoke.png

rm -f dist/SimCaste.dmg
hdiutil create -volname "SimCaste" -srcfolder dist/SimCaste.app -ov -format UDZO dist/SimCaste.dmg
echo "Built dist/SimCaste.dmg  (unsigned: first launch = right-click > Open)"
