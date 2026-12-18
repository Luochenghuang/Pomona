# End-to-end test for GitHub Actions: install 1.0.0, upgrade, restart the service, uninstall.
# It changes the whole PC, so it refuses to run anywhere else.
param([Parameter(Mandatory)][string]$NewZip)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
if ($env:GITHUB_ACTIONS -ne "true") { throw "Only run this on a throwaway GitHub Actions machine." }

$work = Join-Path $env:RUNNER_TEMP "pomona-test"
New-Item -ItemType Directory -Force $work | Out-Null

function Get-Checked($Url, $Out, $Sha) {
    Invoke-WebRequest $Url -UseBasicParsing -OutFile $Out
    if ((Get-FileHash $Out -Algorithm SHA256).Hash -ne $Sha) { throw "Unexpected file from $Url" }
}
function Assert($Condition, $What) {
    if (-not $Condition) { throw "FAILED: $What" }
    Write-Host "ok: $What"
}
function Wait-Mounted($Exe) {
    foreach ($i in 1..30) {
        $line = & $Exe list | Where-Object { $_ -match "^[D-Z]:\s+mounted\s+Encrypted" } | Select-Object -First 1
        if ($line) { return $line.Substring(0, 2) }
        Start-Sleep 2
    }
    & $Exe list | Out-Host
    Get-ChildItem "$env:ProgramData\*Drive*\logs\*" -ErrorAction SilentlyContinue | ForEach-Object { $_.Name; Get-Content $_ -Tail 30 } | Out-Host
    throw "FAILED: the test volume was not mounted"
}

# Encrypted APFS sample (password: "password") from the dissect.apfs test suite.
$gz = "$work\encrypted.bin.gz"; $img = "$work\encrypted.img"
Get-Checked "https://media.githubusercontent.com/media/fox-it/dissect.apfs/69323d3be2e21624fdd9f424cf70b8810f50c7da/tests/_data/encrypted.bin.gz" $gz "9780647470fd4a818c0c7ae86f70f2b7d39c48a5ccf2f89f0f2bd47d35915f1d"
$in = New-Object IO.Compression.GZipStream([IO.File]::OpenRead($gz), [IO.Compression.CompressionMode]::Decompress)
$out = [IO.File]::Create($img); $in.CopyTo($out); $out.Close(); $in.Close()

$exe = "$env:ProgramFiles\Pomona Drive\pomona.exe"
$json = @{ images = @($img) } | ConvertTo-Json
$upgrade = $true
try {
    Invoke-WebRequest "https://github.com/Luochenghuang/mac-drive-mount/releases/download/v1.0.0/MacDriveMount-1.0.0.zip" -UseBasicParsing -OutFile "$work\old.zip"
} catch {
    $upgrade = $false
    Write-Host "::warning::Version 1.0.0 is no longer available, so only a fresh install is tested."
}

if ($upgrade) {
    Write-Host "== Install 1.0.0 (Mac Drive Mount)"
    Expand-Archive "$work\old.zip" "$work\old"
    "" | powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$work\old\install.ps1" | Out-Host
    $oldExe = "$env:ProgramFiles\Mac Drive Mount\macmount.exe"
    Assert ((Get-Service MacDriveMount).Status -eq "Running") "old service is running"
    Stop-Service MacDriveMount
    [IO.File]::WriteAllText("$env:ProgramData\MacDriveMount\config.json", $json)
    Start-Service MacDriveMount
    Start-Sleep 8
    & $oldExe unlock Encrypted --password password --remember | Out-Host
    $d = Wait-Mounted $oldExe
    Assert ([IO.File]::ReadAllBytes("$d\dir\compressed-zlib-fork").Length -eq 7873) "old version reads a file from $d"
}

Write-Host "== Install Pomona Drive"
Expand-Archive $NewZip "$work\new"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$work\new\install.ps1" -Quiet | Out-Host
Assert ($LASTEXITCODE -eq 0) "installer succeeded"
if (-not $upgrade) {
    Stop-Service PomonaDrive
    [IO.File]::WriteAllText("$env:ProgramData\PomonaDrive\config.json", $json)
    Start-Service PomonaDrive
    Start-Sleep 8
    & $exe unlock Encrypted --password password --remember | Out-Host
}
$d = Wait-Mounted $exe
Assert $true "encrypted volume mounted on $d (password carried over from 1.0.0: $upgrade)"
Assert ([IO.File]::ReadAllBytes("$d\dir\compressed-zlib-fork").Length -eq 7873) "new version reads a file"
$wrote = $true; try { [IO.File]::WriteAllText("$d\x.txt", "x") } catch { $wrote = $false }
Assert (-not $wrote) "writing is refused"
Assert (-not (Get-Service MacDriveMount -ErrorAction SilentlyContinue)) "old service is gone"
Assert (-not (Test-Path "$env:ProgramFiles\Mac Drive Mount")) "old program folder is gone"
Assert (-not (Test-Path "$env:ProgramData\MacDriveMount")) "old settings folder is gone"
Assert (-not (Test-Path "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\MacDriveMount")) "old Installed apps entry is gone"
Assert ((Get-Process PomonaDrive -ErrorAction SilentlyContinue) -ne $null) "tray app is running"
Assert ((Get-CimInstance Win32_Service -Filter "Name='PomonaDrive'").StartMode -eq "Auto") "service starts with Windows"

Write-Host "== Restart the service, as after a reboot"
Restart-Service PomonaDrive
Start-Sleep 3
$d = Wait-Mounted $exe
Assert (Test-Path "$d\hardlink") "volume came back on $d without asking for the password"

# Exercise the packaged writer through the installed service on a disposable image, not a physical disk.
$sample = "$work\single.dmg"
Get-Checked "https://raw.githubusercontent.com/log2timeline/dfvfs/4699b0cb7b5804e4176530b88b66af2e12b5f07f/test_data/apfs_encrypted.dmg" $sample "33fe6f183aeb1a95fec68efdab17d59aedbad3d8ef1a117d411117376d9d8485"
$key = "apfs:b6a7a545-e45a-43cf-95e9-850969086d38"
function Wait-Sample($State) {
    foreach ($i in 1..30) {
        $line = & $exe list | Where-Object { $_ -match "^(.{2})\s+$State\s+SingleVolume\s" } | Select-Object -First 1
        if ($line) { return $line.Substring(0, 2) }
        Start-Sleep 2
    }
    & $exe list | Out-Host
    throw "Timed out waiting for SingleVolume: $State"
}
Stop-Service PomonaDrive
$cfg = "$env:ProgramData\PomonaDrive\config.json"
$data = Get-Content -Raw $cfg | ConvertFrom-Json
$data.images = @($img, $sample)
[IO.File]::WriteAllText($cfg, ($data | ConvertTo-Json -Depth 8))
Start-Service PomonaDrive
Wait-Sample locked | Out-Host
& $exe unlock $key --password apfs-TEST | Out-Host
Wait-Sample mounted | Out-Host
# Send exact ASCII bytes. Windows PowerShell's native pipeline can prepend a BOM
# to the first line, which would cancel the CLI's exact WRITE confirmation.
python -c "import subprocess, sys; sys.exit(subprocess.run(sys.argv[1:], input=b'WRITE\n').returncode)" $exe write $key
Assert ($LASTEXITCODE -eq 0) "administrator can request writing (exit code $LASTEXITCODE)"
$drive = Wait-Sample writable
$folder = "$drive\PomonaTest"
[IO.Directory]::CreateDirectory($folder) | Out-Null
[IO.File]::WriteAllText("$folder\partial", "test data")
[IO.File]::Move("$folder\partial", "$folder\saved.txt")
[IO.File]::WriteAllText("$folder\delete", "temporary")
[IO.File]::Delete("$folder\delete")
# Enough changes to grow and shrink the file system's trees; checked again on macOS.
[IO.Directory]::CreateDirectory("$folder\many") | Out-Null
foreach ($i in 1..60) { [IO.File]::WriteAllText("$folder\many\note $i.txt", "note number $i") }
foreach ($i in 1..30) { [IO.File]::Delete("$folder\many\note $i.txt") }
$large = New-Object byte[] 300000
for ($i = 0; $i -lt $large.Length; $i++) { $large[$i] = ($i * 7) % 251 }
[IO.File]::WriteAllBytes("$folder\large.bin", $large)
& $exe unmount $key | Out-Host
Wait-Sample unmounted | Out-Host
& $exe mount $key | Out-Host
$drive = Wait-Sample mounted
Assert ([IO.File]::ReadAllText("$drive\PomonaTest\saved.txt") -eq "test data") "encrypted write survived read-only remount"
Assert (-not (Test-Path "$drive\PomonaTest\delete")) "deletion persisted"
Assert (Test-Path "$drive\passwords.txt") "original file still present"

Write-Host "== Uninstall"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$env:ProgramFiles\Pomona Drive\uninstall.ps1" | Out-Host
Start-Sleep 8
Assert (-not (Get-Service PomonaDrive -ErrorAction SilentlyContinue)) "service is gone"
Assert (-not (Test-Path "$d\hardlink")) "drive letter is gone"
Assert (-not (Test-Path "$env:ProgramFiles\Pomona Drive")) "program folder is gone"
Assert (-not (Test-Path "$env:ProgramData\PomonaDrive")) "settings and saved passwords are gone"
Assert (-not (Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run").PomonaDrive) "startup entry is gone"
New-Item -ItemType Directory -Force build\apple | Out-Null
Copy-Item $sample build\apple\written.img
Write-Host "All install tests passed."
