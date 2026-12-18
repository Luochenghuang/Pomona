<p align="center"><img src="src/pomona/logo.png" width="180" alt="Pomona Drive logo: a red pomegranate with the letter P, sitting on a drive"></p>

# Pomona Drive

**Open Mac drives on Windows.**

Mount macOS drives (**APFS** and **HFS+**, including **password-protected / encrypted APFS**) as
normal Windows drive letters. Mounts always start **read-only**. The source build also offers
**experimental APFS writing** for one session at a time.

> **Use this software at your own risk.** It comes with no warranty. Keep backups of anything important.

![Pomona Drive window, shown with sample data](docs/images/manager.png)

*Screenshots show the real app with made-up sample drives.*

## Install

**Step-by-step: [install guide](docs/INSTALL.md).** In short:

Extract `PomonaDrive-1.1.1.zip` (from [Releases](https://github.com/Luochenghuang/Pomona/releases)), double-click
**install.cmd** and approve the admin prompt. It:

1. installs [WinFsp](https://winfsp.dev) (the user-mode file system driver) if it isn't already installed,
2. installs and starts the **Pomona Drive** Windows service (auto-start, restarts on failure),
3. adds **Pomona Drive** to the Start menu and to every user's logon (tray icon).

Uninstall from Settings > Apps > Installed apps. WinFsp is listed there separately.

Upgrading from **Mac Drive Mount** 1.0.0 (the old name)? Just install: it is replaced, and your settings and saved
passwords are kept.

## Use

> If Windows offers to **format or initialize** the Mac drive, click **Cancel**: formatting erases it.

* **Unencrypted drives**: plug in and they appear in Explorer within a few seconds (M:, N:, …).
* **Encrypted drives**: when you plug one in, the tray app asks for the password. Tick the
  *Save password* box (off by default) to have it mount by itself at every boot and every time you plug it in;
  otherwise you are asked again after each restart or replug.

  ![Password prompt, shown with sample data](docs/images/unlock.png)

* **Pomona Drive** (Start menu or tray icon) lists every Mac volume and lets you unlock,
  mount or unmount it, pick a fixed drive letter, turn auto-mount off, or forget a saved password.

Command line (`C:\Program Files\Pomona Drive\pomona.exe`):

```
pomona list
pomona unlock "Macintosh HD" --remember
pomona set "Backup" --letter X --automount on
pomona unmount X
pomona mount-now \\.\PhysicalDrive2 M:      # one-off foreground mount, no service (admin)
pomona mount-now D:\disk.img M:             # raw (uncompressed) disk images work too
```

## Write to APFS (experimental, source build)

Back up the drive first. When unlocking an encrypted drive, tick **Write (experimental)** in the password
prompt; it is off by default and never remembered. For a drive that is already mounted, close all open files,
select it and click **Allow writing…**. Either way,
approve the administrator prompt and confirm the disk. Wait for **Writable**. Explorer can then
create folders, copy, edit, rename and delete files directly on the disk. All signed-in users can
write and deletions can be permanent. Do not run another driver or disk utility on the same disk.

![Confirmation before writing is allowed, shown with sample data](docs/images/write.png)

From an administrator terminal use `pomona write apfs:<full-uuid-from-pomona-list>` and confirm.
`pomona list` shows `checking`, then `writable` or an error. If validation fails, use **Mount**
to return to read-only access. Close files, choose **Unmount** and **wait for Not mounted**
before unplugging. Write permission never persists across mounts, even with a saved password.

## How it works

| Piece | What it does |
|---|---|
| `rawdisk.py` | Sector-aligned, cached, read-only reads from `\\.\PhysicalDriveN` |
| `volumes.py` | Parses GPT/MBR, finds APFS containers & HFS+ volumes, unlocks encrypted APFS ([libfsapfs](https://github.com/libyal/libfsapfs) / [libfshfs](https://github.com/libyal/libfshfs)) |
| `fusefs.py` | Read-only FUSE file system served by WinFsp (via [mfusepy](https://github.com/mxmlnkn/mfusepy)) |
| `service.py` | LocalSystem service: scans disks every 5 s, starts one mount worker per volume, global drive letters, named-pipe API |
| `config.py` | `%ProgramData%\PomonaDrive\config.json` (SYSTEM/Admins only); saved passwords encrypted with DPAPI under LocalSystem |
| `gui.py` | Tray icon + manager window (no admin needed; talks to the service over `\\.\pipe\PomonaDrive`) |

Logs: `%ProgramData%\PomonaDrive\logs\` (service.log plus one worker log per volume).

## Limits

* Writing requires one APFS volume per container on a GPT-partitioned USB drive or a configured raw
  test image. The service runs `writer/PomonaWriter` with [Hashido](https://github.com/ErsinZorba/Hashido)'s
  APFS checks, copy-on-write transactions and WinFsp mount. It refuses unsupported layouts, including
  snapshots, system volumes, and volumes whose encryption was changed after formatting. Use APFS
  (Encrypted) from initial format for password-protected writes. HFS+ and `mount-now` remain read-only.
* Encrypted APFS with a **password** works. Volumes locked to a Mac's **T2/Apple Silicon** chip
  (internal Mac SSDs) can't be decrypted off that Mac; external drives encrypted from Finder can.
* Legacy **CoreStorage** FileVault (macOS 10.7–10.12 HFS+ encryption) isn't supported.
* Compressed `.dmg` files aren't supported; raw images (`.img`, or `.dmg` created as "read/write") are.
* Saved passwords can be decrypted by anything running as SYSTEM/Administrator on this PC.

## Build

```
powershell -ExecutionPolicy Bypass -File build.ps1
```

Needs 64-bit Python 3.10, Git and the .NET 10 SDK. It downloads WinFsp, builds the pinned APFS
writer as a self-contained Windows x64 executable and creates `dist\PomonaDrive-1.1.1.zip`.
See [image tests](tests/image/README.md) for testing without a physical drive.

GitHub Actions builds the same zip on every push; pushing a version tag such as `v1.1.1` publishes it under
[Releases](https://github.com/Luochenghuang/Pomona/releases).

## Name

Pomona is the Roman goddess of fruit trees.

## License

© 2026 Luocheng Huang

This program is free software, licensed under the [GNU General Public License, version 3](LICENSE). It comes
with **no warranty**. If you distribute a modified version, you must share its source code under the same license.

## Credits

WinFsp - Windows File System Proxy, Copyright (C) Bill Zissimopoulos: <https://github.com/winfsp/winfsp>

Other components and their licenses: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Not affiliated with or endorsed by Apple Inc. Mac and macOS are trademarks of Apple Inc.
