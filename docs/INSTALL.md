# Install guide

> **Use this software at your own risk.** It comes with no warranty. Keep backups of anything important.

## What you need

* 64-bit (x64) Windows 10 or 11
* An administrator account

## Install

1. Download `PomonaDrive-1.2.1.zip` from [Releases](https://github.com/Luochenghuang/Pomona/releases).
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
3. If the drive is encrypted, enter your password. Select **Save password (mount automatically at startup)**
   to unlock it automatically when Windows starts or you reconnect the drive. This does not save write access.

   ![Password prompt, sample data](images/unlock.png)
4. The drive appears in File Explorer, usually as **M:**.

## Write to an APFS drive (experimental)

Back up the drive and close all open files. Tick **Write access (experimental, use with caution!)** in the password prompt, or select
a mounted volume and click **Allow writing…**. Approve the Windows administrator prompt if shown.
Wait for **Writable** before copying or editing.
All interactive users can write. Deleted files may be gone permanently. Do not use another driver or
partitioning program on the same disk. If the check fails, select **Mount** for read-only access.

This is for single-volume APFS containers on USB drives with GPT partitions, including supported
password-encrypted volumes. A saved password never enables writing. HFS+, snapshots, system volumes,
and drives whose encryption was changed after setup are not supported for writing.

## Disconnect a drive

Close any files you have open from it, open **Pomona Drive**, select the drive and click **Unmount**.
Wait for **Not mounted** before unplugging, restarting Windows or upgrading. **Saving** means the writer is
still closing. If you see an error, changes may not have been saved. The next mount is read-only.

An unsaved password is remembered until you unplug the drive or restart the PC.

## If something goes wrong

* Open **Pomona Drive** from the Start menu and check the **Status** column.
* Logs are in `%ProgramData%\PomonaDrive\logs` (administrator rights needed).
* Check that the **Pomona Drive** service is running in `services.msc`.

## Uninstall

1. Go to **Settings > Apps > Installed apps > Pomona Drive > Uninstall**. This also deletes the app's
   settings and saved passwords.
2. WinFsp stays, because other programs may use it. Uninstall it from the same list if you don't need it.

## Credits

WinFsp - Windows File System Proxy, Copyright (C) Bill Zissimopoulos: <https://github.com/winfsp/winfsp>
