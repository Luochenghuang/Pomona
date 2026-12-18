# Installs Mac Drive Mount. Run install.cmd (it asks for admin rights).
$ErrorActionPreference = "Stop"
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    exit
}

try {
    $src = $PSScriptRoot
    $dest = Join-Path $env:ProgramFiles "Mac Drive Mount"
    $version = "1.0.0"

    function Test-WinFsp {
        $k = Get-ItemProperty "HKLM:\SOFTWARE\WOW6432Node\WinFsp" -ErrorAction SilentlyContinue
        return [bool]($k -and $k.InstallDir -and (Test-Path (Join-Path $k.InstallDir "bin\winfsp-x64.dll")))
    }

    Write-Host "Installing Mac Drive Mount $version ..." -ForegroundColor Cyan
    if (-not (Test-WinFsp)) {
        Write-Host "Installing WinFsp (file system driver) ..."
        $p = Start-Process msiexec.exe -ArgumentList "/i `"$src\winfsp.msi`" /qb- /norestart" -Wait -PassThru
        if (-not (Test-WinFsp)) { throw "WinFsp installation failed (msiexec exit code $($p.ExitCode))." }
    } else {
        Write-Host "WinFsp is already installed."
    }

    # Stop a previous version so its files can be replaced.
    & sc.exe stop MacDriveMount 2>&1 | Out-Null
    Get-Process MacDriveManager, macmount -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep -Seconds 2

    Write-Host "Copying files to $dest ..."
    New-Item -ItemType Directory -Force $dest | Out-Null
    Copy-Item "$src\app\*" $dest -Recurse -Force
    Copy-Item "$src\uninstall.ps1", "$src\README.md", "$src\THIRD_PARTY_NOTICES.md" $dest -Force
    Copy-Item "$src\licenses" $dest -Recurse -Force
    if (Test-Path "$src\LICENSE") { Copy-Item "$src\LICENSE" $dest -Force }

    Write-Host "Installing and starting the service ..."
    & "$dest\macmount.exe" install-service

    # Tray helper at every user's logon (prompts for passwords of encrypted drives).
    Set-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run" -Name MacDriveManager `
        -Value "`"$dest\MacDriveManager.exe`" --tray"

    # Start menu shortcut.
    $lnk = Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs\Mac Drive Manager.lnk"
    $sh = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
    $sh.TargetPath = "$dest\MacDriveManager.exe"
    $sh.WorkingDirectory = $dest
    $sh.Save()

    # Entry in Settings > Apps > Installed apps, so it can be uninstalled from there.
    $u = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\MacDriveMount"
    New-Item $u -Force | Out-Null
    $props = @{
        DisplayName = "Mac Drive Mount"; DisplayVersion = $version; Publisher = "Mac Drive Mount"
        DisplayIcon = "$dest\MacDriveManager.exe"; InstallLocation = $dest
        UninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$dest\uninstall.ps1`""
    }
    foreach ($k in $props.Keys) { Set-ItemProperty $u -Name $k -Value $props[$k] }
    Set-ItemProperty $u -Name NoModify -Value 1 -Type DWord
    Set-ItemProperty $u -Name NoRepair -Value 1 -Type DWord
    $kb = [int]((Get-ChildItem $dest -Recurse | Measure-Object Length -Sum).Sum / 1KB)
    Set-ItemProperty $u -Name EstimatedSize -Value $kb -Type DWord

    Start-Process "$dest\MacDriveManager.exe" -ArgumentList "--tray"
    Write-Host ""
    Write-Host "Done. Plug in a Mac drive; it appears in Explorer within a few seconds." -ForegroundColor Green
    Write-Host "Encrypted drives: the tray icon asks for the password."
} catch {
    Write-Host ""
    Write-Host "Installation failed: $_" -ForegroundColor Red
}
Read-Host "Press Enter to close"
