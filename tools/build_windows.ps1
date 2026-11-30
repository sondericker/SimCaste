# Build the Windows app (one-folder) and, if Inno Setup is installed, the installer.
#   powershell -ExecutionPolicy Bypass -File tools\build_windows.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"

& $py tools\make_brand_assets.py | Out-Null
& $py -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\speakersim.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

# smoke test: the frozen app must start, load the example and render
& "dist\SimCaste\SimCaste.exe" --example --screenshot "build\smoke.png"
if (-not (Test-Path "build\smoke.png")) { throw "frozen app did not start" }
Write-Host "App built: dist\SimCaste\SimCaste.exe (smoke test passed)"

$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe",
          "${env:ProgramFiles}\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
    & $iscc packaging\installer.iss
    Write-Host "Installer built in dist\installer"
} else {
    Write-Host "Inno Setup 6 not found: skipping the installer (https://jrsoftware.org/isinfo.php)"
}
