# Builds dist\MacDriveMount-x.y.z.zip, plus a setup .exe if Inno Setup 6 is installed.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python -m pip install -q -r requirements.txt pyinstaller

if (-not (Test-Path installer\redist\winfsp.msi)) {
    New-Item -ItemType Directory -Force installer\redist | Out-Null
    $rel = Invoke-RestMethod https://api.github.com/repos/winfsp/winfsp/releases/latest
    $msi = $rel.assets | Where-Object name -like "*.msi" | Select-Object -First 1
    Invoke-WebRequest $msi.browser_download_url -OutFile installer\redist\winfsp.msi
}

.\.venv\Scripts\pyinstaller --noconfirm --clean macmount.spec
if ($LASTEXITCODE) { throw "PyInstaller failed" }

$pkg = "dist\MacDriveMount-1.0.0"
foreach ($old in $pkg, "$pkg.zip") { if (Test-Path $old) { Remove-Item $old -Recurse -Force } }
New-Item -ItemType Directory $pkg | Out-Null
Copy-Item dist\MacDriveMount "$pkg\app" -Recurse
Copy-Item installer\install.cmd, installer\install.ps1, installer\uninstall.ps1, README.md, THIRD_PARTY_NOTICES.md, installer\redist\winfsp.msi $pkg
Copy-Item docs "$pkg\docs" -Recurse
if (Test-Path LICENSE) { Copy-Item LICENSE $pkg }
.\.venv\Scripts\python tools\collect_licenses.py "$pkg\licenses"
if ($LASTEXITCODE) { throw "Collecting licenses failed" }
Compress-Archive "$pkg\*" "$pkg.zip"
Write-Host "Created $pkg.zip"

$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
          "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) { & $iscc installer\MacDriveMount.iss } else { Write-Host "Inno Setup 6 not found; skipped the setup .exe." }
