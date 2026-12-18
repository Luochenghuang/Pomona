# Install guide

> **Early version.** Physical drives, remounting after a restart and uninstalling have not been tested yet.
> The app only reads from Mac drives, but keep a backup of anything important.

## What you need

* 64-bit (x64) Windows 10 or 11
* An administrator account

## Install

1. Get `MacDriveMount-1.0.0.zip` from the repository's **Releases** page. If there is no release,
   [build it yourself](../README.md#build).
2. Right-click the zip and choose **Extract All**. Don't run anything from inside the zip.
3. Open the extracted folder and double-click **install.cmd** (type *Windows Command Script*).
4. Approve the administrator prompt. The app is not code-signed, so if Windows shows
   "Windows protected your PC", choose **More info > Run anyway** if you trust where you got the zip.
5. Wait for the green **Done** message and press Enter.

| File in the zip | Purpose |
|---|---|
| `install.cmd` | **Open this one.** Starts the installer |
| `install.ps1` | The installer itself |
| `winfsp.msi` | WinFsp, the driver that provides drive letters (installed automatically if missing) |
| `app\` | The program |
| `uninstall.ps1` | Used when you uninstall from Windows Settings |

## Connect a drive

1. Plug in the Mac drive.
2. **If Windows offers to format or initialize it, click Cancel.** Formatting erases the drive.
3. If the drive is encrypted, enter its password. **Save password** is off by default; tick it to have the
   drive mount without asking after a restart.

   ![Password prompt, sample data](images/unlock.png)
4. The drive appears in File Explorer, usually as **M:**.

## Disconnect a drive

Close any files you have open from it, open **Mac Drive Manager**, select the drive and click **Unmount**.

An unsaved password is remembered until you unplug the drive or restart the PC.

## If something goes wrong

* Open **Mac Drive Manager** from the Start menu and check the **Status** column.
* Logs are in `%ProgramData%\MacDriveMount\logs` (administrator rights needed).
* Check that the **Mac Drive Mount** service is running in `services.msc`.

## Uninstall

1. Go to **Settings > Apps > Installed apps > Mac Drive Mount > Uninstall**. This also deletes the app's
   settings and saved passwords.
2. WinFsp stays, because other programs may use it. Uninstall it from the same list if you don't need it.

## Credits

WinFsp - Windows File System Proxy, Copyright (C) Bill Zissimopoulos: <https://github.com/winfsp/winfsp>
