# Uninstalls Mac Drive Mount (also reachable from Settings > Apps > Installed apps).
# WinFsp is left installed; remove it separately from Installed apps if you want.
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    exit
}

$dest = Join-Path $env:ProgramFiles "Mac Drive Mount"
Write-Host "Uninstalling Mac Drive Mount ..." -ForegroundColor Cyan

Get-Process MacDriveManager -ErrorAction SilentlyContinue | Stop-Process -Force
if (Test-Path "$dest\macmount.exe") { & "$dest\macmount.exe" uninstall-service }   # unmounts all drives
& sc.exe delete MacDriveMount 2>&1 | Out-Null
Get-Process macmount -ErrorAction SilentlyContinue | Stop-Process -Force

Remove-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run" -Name MacDriveManager -ErrorAction SilentlyContinue
Remove-Item (Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs\Mac Drive Manager.lnk") -ErrorAction SilentlyContinue
Remove-Item "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\MacDriveMount" -Recurse -ErrorAction SilentlyContinue
# Settings, logs and saved (encrypted) passwords.
Remove-Item (Join-Path $env:ProgramData "MacDriveMount") -Recurse -Force -ErrorAction SilentlyContinue

# This script lives in $dest, so delete the folder from a separate process after we exit.
Start-Process cmd.exe -WindowStyle Hidden -ArgumentList "/c timeout /t 3 /nobreak >nul & rmdir /s /q `"$dest`""
Write-Host "Mac Drive Mount has been removed." -ForegroundColor Green
Start-Sleep -Seconds 2
