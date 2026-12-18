# Third-party software

WinFsp - Windows File System Proxy, Copyright (C) Bill Zissimopoulos
<https://github.com/winfsp/winfsp>. GPLv3 with a FLOSS exception. The release zip contains its unmodified installer.

| Component | License | Source |
|---|---|---|
| Hashido (APFS writer, Copyright 2026 Ersin Zorba) | GPL-3.0 | [Pinned source](https://github.com/ErsinZorba/Hashido/tree/09f9a6cdc9f371a8bdfef072b3a63657929e8c55) |
| winfsp.net | GPL-3.0 with FLOSS exception | <https://github.com/winfsp/winfsp> |
| .NET runtime | MIT and third-party notices | <https://github.com/dotnet/runtime> |
| libfsapfs | LGPL-3.0-or-later | <https://github.com/libyal/libfsapfs> |
| libfshfs | LGPL-3.0-or-later | <https://github.com/libyal/libfshfs> |
| pystray | LGPL-3.0 | <https://github.com/moses-palmer/pystray> |
| mfusepy | ISC | <https://github.com/mxmlnkn/mfusepy> |
| Pillow | MIT-CMU | <https://github.com/python-pillow/Pillow> |
| pywin32 | PSF | <https://github.com/mhammond/pywin32> |
| six | MIT | <https://github.com/benjaminp/six> |
| PyInstaller bootloader | GPL-2.0-or-later with bootloader exception | <https://github.com/pyinstaller/pyinstaller> |
| Python (with Tcl/Tk and other bundled libraries) | PSF and others | <https://www.python.org> |

License texts are in the `licenses` folder and the .NET notices are in `app/writer` in the release zip. The libraries are used unmodified; you can replace
them by changing the installed versions and running `build.ps1`.
