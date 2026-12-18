# Installs Pomona Drive. Run install.cmd (it asks for admin rights). -Quiet skips the final key press.
param([switch]$Quiet)
$ErrorActionPreference = "Stop"
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    exit
}

try {
    $src = $PSScriptRoot
    $dest = Join-Path $env:ProgramFiles "Pomona Drive"
    $version = "1.1.1"

    function Test-WinFsp {
        $k = Get-ItemProperty "HKLM:\SOFTWARE\WOW6432Node\WinFsp" -ErrorAction SilentlyContinue
        return [bool]($k -and $k.InstallDir -and (Test-Path (Join-Path $k.InstallDir "bin\winfsp-x64.dll")))
    }

    Write-Host "Installing Pomona Drive $version ..." -ForegroundColor Cyan
    if (-not (Test-WinFsp)) {
        Write-Host "Installing WinFsp (file system driver) ..."
        $p = Start-Process msiexec.exe -ArgumentList "/i `"$src\winfsp.msi`" /qb- /norestart" -Wait -PassThru
        if (-not (Test-WinFsp)) { throw "WinFsp installation failed (msiexec exit code $($p.ExitCode))." }
    } else {
        Write-Host "WinFsp is already installed."
    }

    # Stop a previous version so its files can be replaced.
    & sc.exe stop PomonaDrive 2>&1 | Out-Null
    Get-Process PomonaDrive, pomona -ErrorAction SilentlyContinue | Stop-Process -Force

    # Version 1.0.0 was called "Mac Drive Mount": stop it and carry its settings over.
    $oldDest = Join-Path $env:ProgramFiles "Mac Drive Mount"
    $oldData = Join-Path $env:ProgramData "MacDriveMount"
    $data = Join-Path $env:ProgramData "PomonaDrive"
    & sc.exe stop MacDriveMount 2>&1 | Out-Null
    Get-Process MacDriveManager, macmount -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep -Seconds 2
    if ((Test-Path "$oldData\config.json") -and -not (Test-Path "$data\config.json")) {
        Write-Host "Keeping your settings from Mac Drive Mount ..."
        New-Item -ItemType Directory -Force $data | Out-Null
        # SYSTEM and Administrators only, before anything is copied in.
        & icacls.exe $data /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" | Out-Null
        if ($LASTEXITCODE) { throw "Could not protect the settings folder." }
        Copy-Item "$oldData\config.json" $data
    }

    Write-Host "Copying files to $dest ..."
    New-Item -ItemType Directory -Force $dest | Out-Null
    Copy-Item "$src\app\*" $dest -Recurse -Force
    Copy-Item "$src\uninstall.ps1", "$src\README.md", "$src\THIRD_PARTY_NOTICES.md" $dest -Force
    Copy-Item "$src\licenses" $dest -Recurse -Force
    if (Test-Path "$src\LICENSE") { Copy-Item "$src\LICENSE" $dest -Force }

    Write-Host "Installing and starting the service ..."
    & "$dest\pomona.exe" install-service
    $svc = Get-Service PomonaDrive
    try { $svc.WaitForStatus("Running", [TimeSpan]::FromSeconds(30)) } catch { throw "The service did not start." }

    # Tray helper at every user's logon (prompts for passwords of encrypted drives).
    Set-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run" -Name PomonaDrive `
        -Value "`"$dest\PomonaDrive.exe`" --tray"

    # Start menu shortcut.
    $lnk = Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs\Pomona Drive.lnk"
    $sh = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
    $sh.TargetPath = "$dest\PomonaDrive.exe"
    $sh.WorkingDirectory = $dest
    $sh.Save()

    # Entry in Settings > Apps > Installed apps, so it can be uninstalled from there.
    $u = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\PomonaDrive"
    New-Item $u -Force | Out-Null
    $props = @{
        DisplayName = "Pomona Drive"; DisplayVersion = $version; Publisher = "Luocheng Huang"
        DisplayIcon = "$dest\PomonaDrive.exe"; InstallLocation = $dest
        UninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$dest\uninstall.ps1`""
    }
    foreach ($k in $props.Keys) { Set-ItemProperty $u -Name $k -Value $props[$k] }
    Set-ItemProperty $u -Name NoModify -Value 1 -Type DWord
    Set-ItemProperty $u -Name NoRepair -Value 1 -Type DWord
    $kb = [int]((Get-ChildItem $dest -Recurse | Measure-Object Length -Sum).Sum / 1KB)
    Set-ItemProperty $u -Name EstimatedSize -Value $kb -Type DWord

    # The new version is running: remove what is left of Mac Drive Mount.
    if (Get-Service MacDriveMount -ErrorAction SilentlyContinue) { & sc.exe delete MacDriveMount | Out-Null }
    Remove-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run" -Name MacDriveManager -ErrorAction SilentlyContinue
    foreach ($old in (Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs\Mac Drive Manager.lnk"),
                     "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\MacDriveMount", $oldDest, $oldData) {
        if (Test-Path $old) { Remove-Item $old -Recurse -Force -ErrorAction SilentlyContinue }
    }

    Start-Process "$dest\PomonaDrive.exe" -ArgumentList "--tray"
    Write-Host ""
    Write-Host "Done. Plug in a Mac drive; it appears in Explorer within a few seconds." -ForegroundColor Green
    Write-Host "Encrypted drives: the tray icon asks for the password."
} catch {
    Write-Host ""
    Write-Host "Installation failed: $_" -ForegroundColor Red
    if ($Quiet) { exit 1 }
}
if (-not $Quiet) { Read-Host "Press Enter to close" }
