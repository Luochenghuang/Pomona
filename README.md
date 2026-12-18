# Mac Drive Mount

Mount macOS drives (**APFS** and **HFS+**, including **password-protected / encrypted APFS**) as
normal Windows drive letters. Mounts are **read-only** and are designed to come back after a restart.

> **Status: early, lightly tested.** Mounting, unlocking and reading APFS have been tested with sample disk
> images, and the installer has been run on one PC. Physical drives, remounting after a restart, uninstalling and
> native HFS+ volumes have not been tested yet. Keep backups.

![Mac Drive Manager window, shown with sample data](docs/images/manager.png)

*Screenshots show the real app with made-up sample drives.*

## Install

**Step-by-step: [install guide](docs/INSTALL.md).** In short:

Extract `MacDriveMount-1.0.0.zip` (from [Releases](https://github.com/Luochenghuang/mac-drive-mount/releases)), double-click
**install.cmd** and approve the admin prompt. It:

1. installs [WinFsp](https://winfsp.dev) (the user-mode file system driver) if it isn't already installed,
2. installs and starts the **Mac Drive Mount** Windows service (auto-start, restarts on failure),
3. adds **Mac Drive Manager** to the Start menu and to every user's logon (tray icon).

Uninstall from Settings > Apps > Installed apps. WinFsp is listed there separately.

## Use

> If Windows offers to **format or initialize** the Mac drive, click **Cancel**: formatting erases it.

* **Unencrypted drives**: plug in and they appear in Explorer within a few seconds (M:, N:, …).
* **Encrypted drives**: when you plug one in, the tray app asks for the password. Tick the
  *Save password* box (off by default) to have it mount by itself at every boot and every time you plug it in;
  otherwise you are asked again after each restart or replug.

  ![Password prompt, shown with sample data](docs/images/unlock.png)

* **Mac Drive Manager** (Start menu or tray icon) lists every Mac volume and lets you unlock,
  mount or unmount it, pick a fixed drive letter, turn auto-mount off, or forget a saved password.

Command line (`C:\Program Files\Mac Drive Mount\macmount.exe`):

```
macmount list
macmount unlock "Macintosh HD" --remember
macmount set "Backup" --letter X --automount on
macmount unmount X
macmount mount-now \\.\PhysicalDrive2 M:      # one-off foreground mount, no service (admin)
macmount mount-now D:\disk.img M:             # raw (uncompressed) disk images work too
```

## How it works

| Piece | What it does |
|---|---|
| `rawdisk.py` | Sector-aligned, cached, read-only reads from `\\.\PhysicalDriveN` |
| `volumes.py` | Parses GPT/MBR, finds APFS containers & HFS+ volumes, unlocks encrypted APFS ([libfsapfs](https://github.com/libyal/libfsapfs) / [libfshfs](https://github.com/libyal/libfshfs)) |
| `fusefs.py` | Read-only FUSE file system served by WinFsp (via [mfusepy](https://github.com/mxmlnkn/mfusepy)) |
| `service.py` | LocalSystem service: scans disks every 5 s, starts one mount worker per volume, global drive letters, named-pipe API |
| `config.py` | `%ProgramData%\MacDriveMount\config.json` (SYSTEM/Admins only); saved passwords encrypted with DPAPI under LocalSystem |
| `gui.py` | Tray icon + manager window (no admin needed; talks to the service over `\\.\pipe\MacDriveMount`) |

Logs: `%ProgramData%\MacDriveMount\logs\` (service.log plus one worker log per volume).

## Limits

* **Read-only.** Writing to APFS from Windows is not supported (and is how drives get corrupted).
* Encrypted APFS with a **password** works. Volumes locked to a Mac's **T2/Apple Silicon** chip
  (internal Mac SSDs) can't be decrypted off that Mac; external drives encrypted from Finder can.
* Legacy **CoreStorage** FileVault (macOS 10.7–10.12 HFS+ encryption) isn't supported.
* Compressed `.dmg` files aren't supported; raw images (`.img`, or `.dmg` created as "read/write") are.
* Saved passwords can be decrypted by anything running as SYSTEM/Administrator on this PC.

## Build

```
powershell -ExecutionPolicy Bypass -File build.ps1
```

Needs 64-bit Python 3.10. It downloads WinFsp and creates `dist\MacDriveMount-1.0.0.zip`.

GitHub Actions builds the same zip on every push; pushing a version tag such as `v1.0.0` publishes it under
[Releases](https://github.com/Luochenghuang/mac-drive-mount/releases).

## License

© 2026 Luocheng Huang

This program is free software, licensed under the [GNU General Public License, version 3](LICENSE). It comes
with **no warranty**. If you distribute a modified version, you must share its source code under the same license.

## Credits

WinFsp - Windows File System Proxy, Copyright (C) Bill Zissimopoulos: <https://github.com/winfsp/winfsp>

Other components and their licenses: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Not affiliated with or endorsed by Apple Inc. Mac and macOS are trademarks of Apple Inc.
