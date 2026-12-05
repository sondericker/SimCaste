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

# optional NVIDIA GPU acceleration (cuDSS), shipped as an installer component; needs requirements-gpu.txt
.venv\Scripts\python -c "import nvmath.sparse.advanced" 2>$null
if ($LASTEXITCODE -eq 0) {
    .venv\Scripts\python tools\build_gpu_addon.py
    if ($LASTEXITCODE -ne 0) { throw "assembling the GPU acceleration failed" }
    $out = Join-Path $env:TEMP "simcaste_gpu_check.txt"
    Remove-Item $out -ErrorAction SilentlyContinue
    Start-Process -FilePath "dist\SimCaste\SimCaste.exe" -ArgumentList "--gpu-check", "`"$out`"" -Wait
    Write-Host ("GPU check of the frozen app: " + (Get-Content $out -ErrorAction SilentlyContinue))
} else {
    Write-Host "GPU packages not installed (requirements-gpu.txt): building without the GPU component"
}

# the transient solver in the frozen app: GPU kernels (CuPy, from the GPU component) and CPU kernels (numba)
$out = Join-Path $env:TEMP "simcaste_fdtd_check.txt"
Remove-Item $out -ErrorAction SilentlyContinue
$p = Start-Process -FilePath "dist\SimCaste\SimCaste.exe" -ArgumentList "--fdtd-check", "`"$out`"" -Wait -PassThru
Write-Host ("Transient solver check of the frozen app:`n" + ((Get-Content $out -ErrorAction SilentlyContinue) -join "`n"))
if ($p.ExitCode -ne 0) { throw "the transient solver does not run in the frozen app" }

$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe",
          "${env:ProgramFiles}\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
    & $iscc packaging\installer.iss
    Write-Host "Installer built in dist\installer"
} else {
    Write-Host "Inno Setup 6 not found: skipping the installer (https://jrsoftware.org/isinfo.php)"
}
