# PyInstaller spec: builds dist\PomonaDrive\ with two executables sharing one runtime.
#   pomona.exe         console: service host, mount worker, CLI
#   PomonaDrive.exe  windowed: tray icon + manager window
block_cipher = None
# Unused, and OpenSSL 1.1.1 (pulled in by these) is not GPLv3-compatible.
no_openssl = ["ssl", "_ssl", "_hashlib"]
hidden = ["win32timezone", "pyfsapfs", "pyfshfs", "mfusepy", "pystray._win32"]

cli = Analysis(["entry_cli.py"], pathex=["src"], hiddenimports=hidden, excludes=["tkinter"] + no_openssl)
gui = Analysis(["entry_gui.py"], pathex=["src"], hiddenimports=hidden + ["PIL.ImageTk", "PIL._tkinter_finder"], excludes=no_openssl,
               datas=[("src/pomona/logo.png", "pomona")])

cli_exe = EXE(PYZ(cli.pure), cli.scripts, [], exclude_binaries=True, name="pomona",
              console=True, icon="assets/app.ico", version=None, uac_admin=False)
gui_exe = EXE(PYZ(gui.pure), gui.scripts, [], exclude_binaries=True, name="PomonaDrive",
              console=False, icon="assets/app.ico", uac_admin=False)

coll = COLLECT(cli_exe, cli.binaries, cli.datas, gui_exe, gui.binaries, gui.datas,
               name="PomonaDrive", strip=False, upx=False)
