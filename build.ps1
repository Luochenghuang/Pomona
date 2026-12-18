# Builds dist\PomonaDrive-x.y.z.zip. With -Setup, also builds a setup .exe (needs Inno Setup 6; not tested).
param([switch]$Setup)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
Set-Location $PSScriptRoot

if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python -m pip install -q -r requirements.txt
if ($LASTEXITCODE) { throw "Installing dependencies failed" }

if (-not (Test-Path installer\redist\winfsp.msi)) {
    New-Item -ItemType Directory -Force installer\redist | Out-Null
    Invoke-WebRequest https://github.com/winfsp/winfsp/releases/download/v2.2/winfsp-2.2.26323.msi `
        -UseBasicParsing -OutFile installer\redist\winfsp.msi
}
if ((Get-FileHash installer\redist\winfsp.msi -Algorithm SHA256).Hash -ne "36ce01f9eedbbe6842b7fb4bedc79d7d4f71983e8aceb6877b46a07b331c7e19") {
    throw "winfsp.msi is not the expected file. Delete installer\redist\winfsp.msi and try again."
}

.\.venv\Scripts\pyinstaller --noconfirm --clean pomona.spec
if ($LASTEXITCODE) { throw "PyInstaller failed" }

$pkg = "dist\PomonaDrive-1.1.0"
foreach ($old in $pkg, "$pkg.zip") { if (Test-Path $old) { Remove-Item $old -Recurse -Force } }
New-Item -ItemType Directory $pkg | Out-Null
Copy-Item dist\PomonaDrive "$pkg\app" -Recurse
Copy-Item installer\install.cmd, installer\install.ps1, installer\uninstall.ps1, README.md, THIRD_PARTY_NOTICES.md, installer\redist\winfsp.msi $pkg
Copy-Item docs "$pkg\docs" -Recurse
New-Item -ItemType Directory "$pkg\src\pomona" | Out-Null
Copy-Item src\pomona\logo.png "$pkg\src\pomona"  # shown in the README
if (Test-Path LICENSE) { Copy-Item LICENSE $pkg }
.\.venv\Scripts\python tools\collect_licenses.py "$pkg\licenses"
if ($LASTEXITCODE) { throw "Collecting licenses failed" }
Compress-Archive "$pkg\*" "$pkg.zip"
Write-Host "Created $pkg.zip"

if (-not $Setup) { exit 0 }
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
          "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 not found" }
& $iscc installer\PomonaDrive.iss
if ($LASTEXITCODE) { throw "Inno Setup failed" }
