#!/usr/bin/env bash
# Build SimCaste.app and SimCaste.dmg on macOS (run on a Mac; it cannot be cross-built from Windows).
#   bash tools/build_macos.sh
# Needs Python 3.12 from python.org (only on the build Mac; the .dmg bundles everything).
set -euo pipefail
cd "$(dirname "$0")/.."

PY=${PYTHON:-python3.12}
# Homebrew's Python is built for this Mac's macOS only, so the app it bundles won't open on older Macs
VPY=.venv/bin/python; [ -x "$VPY" ] || VPY=$PY
if "$VPY" -c "import sys; sys.exit(not sys.base_prefix.startswith(('/opt/homebrew', '/usr/local/Cellar')))"; then
  echo "WARNING: building with Homebrew Python; the app will only open on this Mac's macOS version or newer."
  echo "         Use Python 3.12 from python.org and delete .venv to build for other Macs."
fi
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
# sanity check before packaging. Python sometimes crashes in Qt / VTK / nanobind teardown *after* every test has
# passed (segfault or bus error at exit): judge the run by its JUnit report, not by a signal exit code.
mkdir -p build
rm -f build/pytest.xml
set +e
.venv/bin/python -m pytest -q -m "not slow" --junitxml=build/pytest.xml
rc=$?
set -e
if [ $rc -ne 0 ]; then
  if [ $rc -gt 128 ] && [ -f build/pytest.xml ] && .venv/bin/python - <<'PY'
import sys, xml.etree.ElementTree as ET
s = ET.parse("build/pytest.xml").getroot()
s = s if s.tag == "testsuite" else s.find("testsuite")
bad = int(s.get("failures", 0)) + int(s.get("errors", 0))
print(f"pytest: {s.get('tests')} tests, {bad} failed or errored")
sys.exit(1 if bad or int(s.get("tests", 0)) == 0 else 0)
PY
  then
    echo "pytest crashed on exit (code $rc) after every test passed: carrying on"
  else
    echo "ERROR: tests failed (pytest exit code $rc)"; exit 1
  fi
fi
.venv/bin/python -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging/speakersim.spec

# every bundled binary must load on the oldest macOS the app declares (LSMinimumSystemVersion). A Python built on this
# Mac (Homebrew, pyenv) targets this Mac's macOS, and on older systems the app then dies silently with no window.
MINOS=$(/usr/libexec/PlistBuddy -c "Print LSMinimumSystemVersion" dist/SimCaste.app/Contents/Info.plist)
TOO_NEW=$(find dist/SimCaste.app/Contents -type f \( -name "*.dylib" -o -name "*.so" -o -perm +111 \) -print0 |
  while IFS= read -r -d '' f; do
    v=$(vtool -show-build "$f" 2>/dev/null | awk '/minos/{print $2; exit}')
    [ -n "$v" ] && [ "$(printf '%s\n%s\n' "$v" "$MINOS" | sort -V | tail -1)" != "$MINOS" ] && echo "  needs macOS $v: ${f#dist/}"
  done || true)
if [ -n "$TOO_NEW" ]; then
  echo "ERROR: these bundled files need a newer macOS than $MINOS (the app would not open there):"
  echo "$TOO_NEW" | head -20
  echo "Build with Python 3.12 from python.org: PYTHON=/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12"
  echo "(and delete .venv first so it is recreated from that Python)."
  exit 1
fi

# smoke test: the frozen app must start, load the example and render
dist/SimCaste.app/Contents/MacOS/SimCaste --example --screenshot build/smoke.png
test -f build/smoke.png

# the transient solver in the frozen app: Metal GPU and numba CPU kernels, same answer
rm -f build/fdtd_check.txt
dist/SimCaste.app/Contents/MacOS/SimCaste --fdtd-check build/fdtd_check.txt || { cat build/fdtd_check.txt; echo "ERROR: transient solver check failed"; exit 1; }
cat build/fdtd_check.txt

# dmg contents: the app, an Applications shortcut to drag it onto, and first-launch help
STAGE=build/dmg
rm -rf "$STAGE" dist/SimCaste.dmg
mkdir -p "$STAGE"
cp -R dist/SimCaste.app "$STAGE/"
ln -s /Applications "$STAGE/Applications"
cat > "$STAGE/How to open SimCaste.txt" <<'EOF'
Installing SimCaste (Apple Silicon Macs: M1 or newer, macOS 26 Tahoe or newer)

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
