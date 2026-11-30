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
# (drops Windows-only packages, Intel MKL/oneAPI runtimes, and the local editable "-e c:\..." line)
grep -v -i -E "^(pywin32|pefile|pywin32-ctypes|mkl|intel-|pypardiso|tbb|tcmlib|umf|-e |#)" requirements.txt > /tmp/simcaste-req.txt || true
.venv/bin/pip install -r /tmp/simcaste-req.txt
.venv/bin/pip install -e .

.venv/bin/python tools/make_brand_assets.py            # also writes app.icns
.venv/bin/python -m pytest -q -m "not slow"             # sanity check before packaging
.venv/bin/python -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging/speakersim.spec

# smoke test: the frozen app must start, load the example and render
dist/SimCaste.app/Contents/MacOS/SimCaste --example --screenshot build/smoke.png
test -f build/smoke.png

# dmg contents: the app, an Applications shortcut to drag it onto, and first-launch help
STAGE=build/dmg
rm -rf "$STAGE" dist/SimCaste.dmg
mkdir -p "$STAGE"
cp -R dist/SimCaste.app "$STAGE/"
ln -s /Applications "$STAGE/Applications"
cat > "$STAGE/How to open SimCaste.txt" <<'EOF'
Installing SimCaste (Apple Silicon Macs: M1 or newer)

1. Drag SimCaste onto the Applications folder in this window.
2. Open SimCaste from Applications. macOS will say it "cannot verify" the app
   because it isn't from the App Store or a registered developer. Click Done.
3. Open System Settings > Privacy & Security, scroll down, and click
   "Open Anyway" next to the SimCaste message. Confirm with your password.

You only have to do this once. Everything SimCaste needs (including Python)
is built in; nothing else has to be installed.
EOF
hdiutil create -volname "SimCaste" -srcfolder "$STAGE" -ov -format UDZO dist/SimCaste.dmg
echo "Built dist/SimCaste.dmg  (unsigned: see 'How to open SimCaste.txt' inside)"
