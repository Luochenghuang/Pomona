# Uninstalls Pomona Drive (also reachable from Settings > Apps > Installed apps).
# WinFsp is left installed; remove it separately from Installed apps if you want.
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    exit
}

$dest = Join-Path $env:ProgramFiles "Pomona Drive"
Write-Host "Uninstalling Pomona Drive ..." -ForegroundColor Cyan

Get-Process PomonaDrive -ErrorAction SilentlyContinue | Stop-Process -Force
if (Test-Path "$dest\pomona.exe") { & "$dest\pomona.exe" uninstall-service }   # unmounts all drives
& sc.exe delete PomonaDrive 2>&1 | Out-Null
Get-Process pomona -ErrorAction SilentlyContinue | Stop-Process -Force

Remove-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run" -Name PomonaDrive -ErrorAction SilentlyContinue
Remove-Item (Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs\Pomona Drive.lnk") -ErrorAction SilentlyContinue
Remove-Item "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\PomonaDrive" -Recurse -ErrorAction SilentlyContinue
# Settings, logs and saved (encrypted) passwords.
Remove-Item (Join-Path $env:ProgramData "PomonaDrive") -Recurse -Force -ErrorAction SilentlyContinue

# This script lives in $dest, so delete the folder from a separate process after we exit.
Start-Process cmd.exe -WindowStyle Hidden -ArgumentList "/c ping -n 4 127.0.0.1 >nul & rmdir /s /q `"$dest`""
Write-Host "Pomona Drive has been removed." -ForegroundColor Green
Start-Sleep -Seconds 2
