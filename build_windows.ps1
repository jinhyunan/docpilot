$ErrorActionPreference = "Stop"
$env:PYTHONIOENCODING = "utf-8"

function Assert-ExitCode {
  param([string]$Step)
  if ($LASTEXITCODE -ne 0) {
    throw "Step '$Step' failed with exit code $LASTEXITCODE."
  }
}

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$WheelhouseRoot = Join-Path $Root "wheelhouse"
$RequirementsPath = Join-Path $Backend "requirements.txt"

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
  throw "python command not found on PATH. Install 64-bit CPython 3.11.x or 3.12.x. If you only have the 'py' launcher, run 'py -3.11 -m venv ...' manually or add python.exe to PATH."
}
$PythonExe = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $PythonExe) {
  throw "Cannot resolve python executable path."
}
if (-not (Test-Path $RequirementsPath)) {
  throw "requirements.txt not found: $RequirementsPath"
}

# Write the probe to a temp .py file and run it. Passing the snippet via
# `-c "..."` was a latent bug: the native argv parser on Windows eats the
# inner quotes of the f-string, producing a SyntaxError at runtime even
# though the PowerShell parser was happy.
$ProbeFile = [System.IO.Path]::GetTempFileName() + ".py"
$ProbeScript = @'
import sys, struct, platform
bits = 8 * struct.calcsize('P')
print(f"{sys.version_info[0]}.{sys.version_info[1]}|{bits}|{platform.machine()}")
'@
Set-Content -Path $ProbeFile -Value $ProbeScript -Encoding ASCII
try {
  $PyInfo = (& $PythonExe $ProbeFile).Trim()
  Assert-ExitCode "python runtime probe"
} finally {
  Remove-Item -Force -ErrorAction SilentlyContinue $ProbeFile
}
$Parts = $PyInfo.Split("|")
if ($Parts.Length -ne 3) {
  throw "Failed to detect Python runtime info from: $PythonExe (output: $PyInfo)"
}

$PyVersion = $Parts[0]
$PyBits = [int]$Parts[1]
$PyMachine = $Parts[2]

if ($PyBits -ne 64) {
  throw "64-bit Python is required. Current: $PyBits-bit at $PythonExe"
}

$MachineLower = $PyMachine.ToLowerInvariant()
if (($MachineLower -ne "amd64") -and ($MachineLower -ne "x86_64")) {
  throw "Unsupported CPU architecture: $PyMachine at $PythonExe. Use 64-bit CPython on AMD64/x86_64."
}

$WheelhouseName = ""
if ($PyVersion -eq "3.11") {
  $WheelhouseName = "py311-win_amd64"
} elseif ($PyVersion -eq "3.12") {
  $WheelhouseName = "py312-win_amd64"
} else {
  throw "Unsupported Python version: $PyVersion at $PythonExe. Use Python 3.11 or 3.12."
}

$Wheelhouse = Join-Path $WheelhouseRoot $WheelhouseName
if (-not (Test-Path $Wheelhouse)) {
  throw "Wheelhouse not found: $Wheelhouse"
}

$StaticIndex = Join-Path $Backend "static\index.html"
if (-not (Test-Path $StaticIndex)) {
  throw "Frontend static assets missing: $StaticIndex`nRun the frontend build first:`n  cd `"$Frontend`"`n  npm install`n  npm run build`nThis produces backend\static\index.html which PyInstaller will bundle."
}

Write-Host ("Python: {0} ({1}, {2}) at {3}" -f $PyVersion, $PyBits, $PyMachine, $PythonExe)
Write-Host ("Wheelhouse: {0}" -f $Wheelhouse)

Push-Location $Backend
try {
  Write-Host "[1/6] Prepare runtime data folders"
  $DataRoot = Join-Path $Backend "data"
  $null = New-Item -ItemType Directory -Force -Path $DataRoot
  $null = New-Item -ItemType Directory -Force -Path (Join-Path $DataRoot "config")
  $null = New-Item -ItemType Directory -Force -Path (Join-Path $DataRoot "projects")
  $null = New-Item -ItemType Directory -Force -Path (Join-Path $DataRoot "logs")
  $null = New-Item -ItemType Directory -Force -Path (Join-Path $DataRoot "temp")

  Write-Host "[2/6] Recreate venv"
  if (Test-Path ".venv") {
    # Clear read-only attrs that can block deletion on Windows (site-packages often has them).
    Get-ChildItem -Path ".venv" -Recurse -Force -ErrorAction SilentlyContinue | ForEach-Object {
      try { $_.Attributes = 'Normal' } catch { }
    }
    Remove-Item -Recurse -Force ".venv"
  }
  & $PythonExe -m venv .venv
  Assert-ExitCode "python -m venv .venv"

  Write-Host "[3/6] Validate wheel compatibility for current Python"
  $WheelCheckFile = [System.IO.Path]::GetTempFileName() + ".py"
  $WheelCheckScript = @'
import sys
from pathlib import Path
from pip._internal.models.wheel import Wheel
from pip._internal.utils.compatibility_tags import get_supported

wheelhouse = Path(sys.argv[1])
if not wheelhouse.exists():
    print(f"Wheelhouse not found: {wheelhouse}")
    raise SystemExit(2)

wheel_files = sorted(wheelhouse.glob("*.whl"))
if not wheel_files:
    print(f"No .whl files found in {wheelhouse}")
    raise SystemExit(2)

supported = set(get_supported())
incompatible = []
for wheel_file in wheel_files:
    try:
        wheel = Wheel(wheel_file.name)
    except Exception as exc:
        incompatible.append(f"{wheel_file.name} (parse error: {exc})")
        continue
    if not wheel.supported(supported):
        incompatible.append(wheel_file.name)

if incompatible:
    print("Incompatible wheels detected for this Python/platform:")
    for item in incompatible:
        print(f" - {item}")
    raise SystemExit(2)

print(f"Wheel compatibility check passed: {len(wheel_files)} wheels")
'@
  Set-Content -Path $WheelCheckFile -Value $WheelCheckScript -Encoding ASCII
  try {
    & ".\.venv\Scripts\python.exe" $WheelCheckFile "$Wheelhouse"
    Assert-ExitCode "wheel compatibility check"
  } finally {
    Remove-Item -Force -ErrorAction SilentlyContinue $WheelCheckFile
  }

  Write-Host "[4/6] Install dependencies from wheelhouse (offline)"
  & ".\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check --no-input --no-index --find-links "$Wheelhouse" -r "$RequirementsPath"
  Assert-ExitCode "pip install -r requirements.txt"
  & ".\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check --no-input --no-index --find-links "$Wheelhouse" pyinstaller
  Assert-ExitCode "pip install pyinstaller"

  Write-Host "[5/6] Build with PyInstaller"
  if (Test-Path "build") { Remove-Item -Recurse -Force "build" }
  if (Test-Path "dist") { Remove-Item -Recurse -Force "dist" }
  & ".\.venv\Scripts\pyinstaller.exe" --noconfirm ".\DocPilot.spec"
  Assert-ExitCode "pyinstaller DocPilot.spec"

  Write-Host "[6/6] Verify output"
  $Output = Join-Path $Backend "dist\DocPilot\DocPilot.exe"
  if (-not (Test-Path $Output)) {
    throw "Build failed: DocPilot.exe not found at $Output"
  }
  Write-Host ("Build completed: {0}" -f $Output)
}
finally {
  Pop-Location
}
