"""Regenerate assets/app.ico from src/pomona/logo.png, and docs/images from the real GUI with sample data (no drives or service needed)."""
import ctypes
import os
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import win32gui  # noqa: E402
import win32ui  # noqa: E402
from PIL import Image  # noqa: E402

from pomona import gui  # noqa: E402


def vol(key, name, fstype, size, state, letter=None, encrypted=False, automount=True):
    return dict(key=key, name=name, fstype=fstype, disk="External SSD (1000.2 GB)", size=size, encrypted=encrypted,
                state=state, letter=letter, preferred_letter=None, automount=automount, remembered=False, error=None)


VOLS = [
    vol("a", "Photos", "apfs", 1000.2e9, "mounted", "M"),
    vol("d", "Projects", "apfs", 500.1e9, "writable", "N", encrypted=True),
    vol("b", "Private Backup", "apfs", 500.1e9, "locked", encrypted=True),
    vol("c", "Old Archive", "hfs", 250.0e9, "unmounted", automount=False),
]
gui.call = lambda cmd, **kw: {"ok": True, "volumes": VOLS}


def capture(window, filename):
    """Save only this window (PrintWindow), never whatever else is on the screen."""
    window.update()
    capture_hwnd(int(window.wm_frame(), 16), filename)


def capture_hwnd(hwnd, filename):
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    w, h = right - left, bottom - top
    hdc = win32gui.GetWindowDC(hwnd)
    src = win32ui.CreateDCFromHandle(hdc)
    mem = src.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    bmp.CreateCompatibleBitmap(src, w, h)
    mem.SelectObject(bmp)
    if not ctypes.windll.user32.PrintWindow(hwnd, mem.GetSafeHdc(), 2):
        raise RuntimeError("PrintWindow failed")
    img = Image.frombuffer("RGB", (w, h), bmp.GetBitmapBits(True), "raw", "BGRX", 0, 1)
    # Trim the invisible resize border around the visible frame.
    img = img.crop((8, 0, w - 8, h - 8))
    img.save(os.path.join(ROOT, "docs", "images", filename))
    print(filename, img.size)


class ShotDialog(gui.UnlockDialog):
    def wait_window(self, window=None):
        self.pw.insert(0, "sample-text")
        capture(self, "unlock.png")
        self.destroy()


gui.make_logo(256).save(os.path.join(ROOT, "assets", "app.ico"),
                        sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])

root = tk.Tk()
gui.set_window_icon(root)
win = gui.ManagerWindow(root, standalone=True)
root.update()
win.tree.selection_set("a")
capture(root, "manager.png")
ShotDialog(root, next(v for v in VOLS if v["state"] == "locked"))
root.destroy()
