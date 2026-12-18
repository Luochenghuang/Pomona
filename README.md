<p align="center"><img src="src/pomona/logo.png" width="180" alt="Pomona Drive logo"></p>

# Pomona Drive

**Open Mac drives in Windows File Explorer.** Pomona Drive mounts APFS and HFS+ drives as
Windows drive letters, including password-protected APFS volumes. Drives open read-only by
default. You can turn on experimental write access for supported APFS drives.

![Pomona Drive showing sample drives](docs/images/manager.png)

## Install

Download the Pomona Drive zip from [Releases](https://github.com/Luochenghuang/Pomona/releases),
choose **Extract All**, then double-click **install.cmd** and approve the Windows administrator
prompt. See the [install guide](docs/INSTALL.md) for details.

**Upgrading Pomona Drive?** Unmount your drives, then run the new installer. Your settings and
saved passwords carry over. You don’t need to uninstall the previous version.

**Uninstall:** Go to **Settings > Apps > Installed apps** and remove **Pomona Drive**.
WinFsp (dependency) is listed separately. You can also uninstall it if no other app uses it.

## Connect a drive

Plug in your Mac drive. If Windows asks to **format or initialize** it, choose **Cancel** to
protect your files. The drive should appear in File Explorer within a few seconds.

For an encrypted drive, enter your password. Both options are off by default:

* **Write access (experimental, use with caution!)** lets you edit files for this mount only.
* **Save password (mount automatically at startup)** lets Pomona Drive unlock the drive when
  Windows starts or you reconnect it. Saving a password never turns on write access.

![Password prompt, shown with sample data](docs/images/unlock.png)

Open **Pomona Drive** from the Start menu or tray icon to manage drive letters, change auto-mount
settings, forget a password, or unmount a drive.

## Write to an APFS drive

Back up important files first. Select **Write access (experimental, use with caution!)** when unlocking the drive,
or close open files, select the drive in Pomona Drive and click **Allow writing…**. Approve the
Windows administrator prompt if shown. Wait for **Writable** before editing files in Explorer.

All signed-in users can change files while the drive is writable. Deletions may be permanent.
Don’t use another disk driver or partitioning tool on the same drive. If the initial check fails,
choose **Mount** to reopen the drive read-only.

**Before unplugging**, close your files, click **Unmount** and wait for **Not mounted**.
If you see **Saving**, leave the drive connected until Pomona Drive finishes.

## Compatibility

* **Windows:** 64-bit (x64) Windows 10 or 11. Installation and write access require administrator approval.
* **APFS:** Write access requires a single volume per container on a GPT-partitioned USB drive or
  a configured raw test image. Snapshots, system volumes and volumes whose encryption changed
  after formatting are read-only. For encrypted writes, the volume must have been formatted as
  **APFS (Encrypted)** from the start.
* **HFS+:** Read-only. Legacy CoreStorage FileVault encryption isn’t supported.
* **Encryption:** Password-protected external APFS drives are supported. Internal SSDs tied to
  a Mac’s T2 or Apple silicon chip can’t be unlocked on another computer. Administrators and
  programs running as SYSTEM on this PC can decrypt saved passwords.
* **Disk images:** Raw `.img` and uncompressed read/write `.dmg` images are supported. Compressed
  `.dmg` images aren’t supported.

## Command line

Run `C:\Program Files\Pomona Drive\pomona.exe` from a terminal. For `write`, use an administrator
terminal, copy the full `apfs:` key from `pomona list`, and type `WRITE` when prompted.

```
pomona list
pomona unlock "Macintosh HD" --remember
pomona set "Backup" --letter X --automount on
pomona write apfs:<volume-uuid>
pomona unmount X
pomona mount-now \\.\PhysicalDrive2 M:
pomona mount-now D:\disk.img M:
```

`mount-now` runs in the foreground without the service and is always read-only. Physical drives
require administrator privileges. Logs are in `%ProgramData%\PomonaDrive\logs\`.

## How it works

The Windows service scans for drives every five seconds and starts a worker for each mounted
volume. The tray app and CLI talk to the service over `\\.\pipe\PomonaDrive`. Settings are in
`%ProgramData%\PomonaDrive\config.json`. Windows DPAPI protects saved passwords under LocalSystem.

The read-only worker uses [libfsapfs](https://github.com/libyal/libfsapfs) and
[libfshfs](https://github.com/libyal/libfshfs) with [mfusepy](https://github.com/mxmlnkn/mfusepy)
and WinFsp. The separate APFS writer uses [Hashido](https://github.com/ErsinZorba/Hashido) for
filesystem checks, copy-on-write transactions and its WinFsp mount.

## Build

On Windows, install 64-bit Python 3.10, Git and the .NET 10 SDK, then run:

```
powershell -ExecutionPolicy Bypass -File build.ps1
```

The script downloads WinFsp, builds the APFS writer and creates the release zip in `dist\`.
See [image tests](tests/image/README.md) to test without a physical drive. GitHub Actions builds
and tests changes to `main`. A version tag such as `v1.2.0` publishes a pre-release after CI passes.

## License and credits

© 2026 Luocheng Huang. Pomona Drive is free software under the [GNU General Public License, version 3](LICENSE).
It comes with **no warranty**. Keep backups of important files.

WinFsp - Windows File System Proxy, Copyright (C) Bill Zissimopoulos: <https://github.com/winfsp/winfsp>

Other components and licenses: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Pomona Drive is named after the Roman goddess of fruit trees. It is not affiliated with or endorsed
by Apple Inc. Mac and macOS are trademarks of Apple Inc.
