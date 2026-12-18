"""Pomona Drive: tray icon + window for unlocking and managing Mac drives.

Runs in the user's session and talks to the service over its named pipe, so
it needs no admin rights. Started at logon with ``--tray``: it sits in the
notification area and pops up a password prompt when an encrypted Mac drive
that has no saved password is plugged in.
"""
from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
import uuid
from tkinter import messagebox, simpledialog, ttk

from . import __version__
from .ipc import ServiceUnavailable, call
from .logo import make_logo

POLL_MS = 4000
COPYRIGHT = "© 2026 Luocheng Huang. Free software under the GNU GPLv3, with no warranty."
HOME_URL = "https://github.com/Luochenghuang/Pomona"
WINFSP_URL = "https://github.com/winfsp/winfsp"
STATE_TEXT = {
    "mounted": "Read-only", "mounting": "Mounting…", "locked": "Locked (password needed)",
    "checking": "Checking before writing…", "writable": "Writable", "saving": "Saving, do not unplug…",
    "unmounted": "Not mounted", "error": "Error",
}


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.1f} {unit}"
        n /= 1000
    return ""


def set_window_icon(root: tk.Tk) -> None:
    """Use the app logo for this window and every window opened from it."""
    try:
        from PIL import ImageTk

        root.app_icons = [ImageTk.PhotoImage(make_logo(n), master=root) for n in (64, 32, 16)]  # keep a reference
        root.iconphoto(True, *root.app_icons)
    except (ImportError, OSError, tk.TclError):
        pass  # a missing icon must not stop the app from opening


class AboutDialog(simpledialog.Dialog):
    """Version, license and credits. WinFsp's FLOSS exception requires its notice and link in the app."""

    def __init__(self, parent):
        super().__init__(parent, title="About Pomona Drive")

    def body(self, master):
        def line(text, url=None, **kw):
            label = ttk.Label(master, text=text, **kw)
            label.pack(anchor="w", pady=(0, 6))
            if url:
                label.config(foreground="#0a5fb4", cursor="hand2")
                label.bind("<Button-1>", lambda e: os.startfile(url))

        line(f"Pomona Drive {__version__}", font=("Segoe UI", 12, "bold"))
        line(COPYRIGHT)
        line(HOME_URL, HOME_URL)
        line("WinFsp - Windows File System Proxy, Copyright (C) Bill Zissimopoulos")
        line(WINFSP_URL, WINFSP_URL)
        line("Other components are listed in THIRD_PARTY_NOTICES.md in the program folder.")

    def buttonbox(self):
        ttk.Button(self, text="Close", command=self.cancel).pack(pady=(0, 10))
        self.bind("<Escape>", self.cancel)


def ask_to_write(parent, key: str) -> None:
    """Request Windows elevation for this mount only."""
    try:
        volume = uuid.UUID(key.removeprefix("apfs:"))
        exe = os.path.join(os.path.dirname(sys.executable), "pomona.exe")
        os.startfile(exe, "runas", f"write apfs:{volume} --dialog")
    except (OSError, ValueError) as e:
        if getattr(e, "winerror", None) != 1223:  # UAC cancelled
            messagebox.showerror("Pomona Drive", str(e), parent=parent)


def write_when_mounted(root, key: str, tries: int = 30) -> None:
    """Writing starts from a finished read-only mount, so wait for that and then ask."""
    try:
        v = next((v for v in call("status").get("volumes", []) if v["key"] == key), None)
    except ServiceUnavailable:
        v = None
    state = v["state"] if v else None
    if state == "mounted":
        ask_to_write(root, key)
    elif state in ("mounting", "unmounted") and tries > 0:
        root.after(1000, write_when_mounted, root, key, tries - 1)
    else:
        messagebox.showerror("Pomona Drive", (v and v.get("error")) or
                             "The drive was not mounted, so writing was not turned on.", parent=root)


class UnlockDialog(simpledialog.Dialog):
    def __init__(self, parent, vol: dict):
        self.vol = vol
        self.result = None
        super().__init__(parent, title="Unlock Mac drive")

    def body(self, master):
        ttk.Label(master, text=f"“{self.vol['name']}” is encrypted.", font=("Segoe UI", 10, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 2))
        ttk.Label(master, text=self.vol["disk"]).grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 10))
        ttk.Label(master, text="Password:").grid(row=2, column=0, sticky="w")
        self.pw = ttk.Entry(master, show="•", width=34)
        self.pw.grid(row=2, column=1, sticky="we", padx=(6, 0))
        self.write = tk.BooleanVar(value=False)  # for this mount only; never saved
        if self.vol["fstype"] == "apfs":
            row = ttk.Frame(master)
            row.grid(row=3, column=0, columnspan=2, sticky="w", pady=(10, 0))
            write = ttk.Checkbutton(row, text="Write access", variable=self.write)
            write.pack(side="left")
            badge = ttk.Label(row, text="(experimental, use with caution!)", foreground="#A86100")
            badge.pack(side="left", padx=(2, 0))
            badge.bind("<Button-1>", lambda _: write.invoke())
        self.remember = tk.BooleanVar(value=False)
        ttk.Checkbutton(master, text="Save password (mount automatically at startup)", variable=self.remember).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.err = ttk.Label(master, text="", foreground="#c0392b")
        self.err.grid(row=5, column=0, columnspan=2, sticky="w", pady=(6, 0))
        return self.pw

    def validate(self):
        pw = self.pw.get()
        if not pw:
            self.err.config(text="Enter the drive's password.")
            return False
        self.config(cursor="watch")
        self.update()
        try:
            r = call("unlock", key=self.vol["key"], password=pw, remember=self.remember.get())
        except ServiceUnavailable as e:
            r = {"ok": False, "error": str(e)}
        finally:
            self.config(cursor="")
        if not r.get("ok"):
            self.err.config(text=r.get("error", "Failed"))
            self.pw.select_range(0, tk.END)
            return False
        self.result = r
        if self.write.get():
            # The dialog is about to close, so wait on the main window instead.
            root = self.nametowidget(".")
            root.after(500, write_when_mounted, root, self.vol["key"])
        return True


class ManagerWindow:
    def __init__(self, root: tk.Tk, standalone: bool):
        self.root = root
        self.standalone = standalone
        self.win = root if standalone else tk.Toplevel(root)
        self.win.title("Pomona Drive")
        self.win.geometry("980x360")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.vols: list[dict] = []

        cols = ("letter", "name", "type", "size", "state", "auto")
        self.tree = ttk.Treeview(self.win, columns=cols, show="headings", selectmode="browse")
        for c, t, w in (("letter", "Drive", 60), ("name", "Volume", 220), ("type", "Format", 110),
                        ("size", "Size", 80), ("state", "Status", 190), ("auto", "Auto-mount", 90)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True, padx=8, pady=(8, 4))
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.update_buttons())
        self.tree.bind("<Double-1>", lambda e: self.primary_action())

        self.status = ttk.Label(self.win, text="", foreground="#555")
        self.status.pack(fill="x", padx=10)

        footer = ttk.Frame(self.win)
        footer.pack(side="bottom", fill="x", padx=10, pady=(0, 6))
        ttk.Label(footer, text=COPYRIGHT, foreground="#555").pack(side="left")
        about = ttk.Label(footer, text="About", foreground="#0a5fb4", cursor="hand2")
        about.pack(side="right")
        about.bind("<Button-1>", lambda e: AboutDialog(self.win))

        bar = ttk.Frame(self.win)
        bar.pack(fill="x", padx=8, pady=8)
        self.b_unlock = ttk.Button(bar, text="Unlock…", command=self.unlock)
        self.b_mount = ttk.Button(bar, text="Mount", command=lambda: self.simple("mount"))
        self.b_unmount = ttk.Button(bar, text="Unmount", command=lambda: self.simple("unmount"))
        self.b_open = ttk.Button(bar, text="Open", command=self.open_drive)
        self.b_letter = ttk.Button(bar, text="Drive letter…", command=self.change_letter)
        self.b_auto = ttk.Button(bar, text="Toggle auto-mount", command=self.toggle_auto)
        self.b_forget = ttk.Button(bar, text="Forget password", command=lambda: self.simple("forget"))
        self.b_write = ttk.Button(bar, text="Allow writing…", command=self.allow_writing)
        for b in (self.b_unlock, self.b_mount, self.b_unmount, self.b_open, self.b_write, self.b_letter,
                  self.b_auto, self.b_forget):
            b.pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Refresh", command=lambda: self.refresh("rescan")).pack(side="right")
        self.refresh()
        self._tick()

    def close(self):
        if self.standalone:
            self.root.destroy()
        else:
            self.win.destroy()

    def alive(self) -> bool:
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False

    def _tick(self):
        if self.alive():
            self.refresh()
            self.win.after(POLL_MS, self._tick)

    def selected(self) -> dict | None:
        sel = self.tree.selection()
        return next((v for v in self.vols if v["key"] == sel[0]), None) if sel else None

    def refresh(self, cmd: str = "status", result: dict | None = None):
        try:
            r = result or call(cmd)
        except ServiceUnavailable as e:
            self.status.config(text=str(e))
            return
        self.vols = r.get("volumes", [])
        keep = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for v in self.vols:
            state = STATE_TEXT.get(v["state"], v["state"])
            if v["state"] == "error" and v.get("error"):
                state = f"Error: {v['error']}"
            fmt = v["fstype"].upper().replace("HFS", "HFS+") + (" (encrypted)" if v["encrypted"] else "")
            self.tree.insert("", "end", iid=v["key"], values=(
                f"{v['letter']}:" if v["letter"] else "", v["name"], fmt, _size(v["size"]), state,
                "On" if v["automount"] else "Off"))
        if keep and self.tree.exists(keep[0]):
            self.tree.selection_set(keep)
        elif self.vols:
            self.tree.selection_set(self.vols[0]["key"])
        self.update_buttons()

    def update_buttons(self):
        v = self.selected()
        st = v["state"] if v else None
        writing = st in ("checking", "writable", "saving")
        message = "No Mac drives connected." if not self.vols else f"{len(self.vols)} Mac volume(s) found."
        if writing:
            message = "Do not unplug. Close files, click Unmount, and wait for Not mounted."
        elif v and v.get("error"):
            message = v["error"]
        self.status.config(text=message, wraplength=900)

        def en(b, on):
            b.state(["!disabled"] if on else ["disabled"])
        en(self.b_unlock, bool(v and v["encrypted"] and st in ("locked", "error", "unmounted")))
        en(self.b_mount, bool(v and st in ("unmounted", "error")))
        en(self.b_unmount, st in ("mounted", "mounting", "checking", "writable"))
        en(self.b_open, st in ("mounted", "writable"))
        en(self.b_write, st == "mounted" and v["fstype"] == "apfs")
        en(self.b_letter, bool(v and not writing))
        en(self.b_auto, bool(v and not writing))
        en(self.b_forget, bool(v and not writing and v["remembered"]))

    def allow_writing(self):
        v = self.selected()
        if v and v["fstype"] == "apfs" and v["state"] == "mounted":
            ask_to_write(self.win, v["key"])

    def primary_action(self):
        v = self.selected()
        if not v:
            return
        if v["state"] in ("mounted", "writable"):
            self.open_drive()
        elif v["state"] == "locked":
            self.unlock()

    def _do(self, cmd: str, **kw):
        v = self.selected()
        if not v:
            return
        try:
            r = call(cmd, key=v["key"], **kw)
        except ServiceUnavailable as e:
            messagebox.showerror("Pomona Drive", str(e), parent=self.win)
            return
        if not r.get("ok"):
            messagebox.showerror("Pomona Drive", r.get("error", "Failed"), parent=self.win)
            return
        self.refresh(result=r)

    def simple(self, cmd: str):
        if target := self.selected():
            if target["state"] == "writable" and cmd == "unmount" and not messagebox.askokcancel(
                    "Unmount writable drive", f"Close all files and finish copying to {target['letter']}: first.\n"
                    "Unmount now and save changes?", parent=self.win, default="cancel"):
                return
            self._do(cmd)

    def unlock(self):
        v = self.selected()
        if v:
            d = UnlockDialog(self.win, v)
            if d.result:
                self.refresh(result=d.result)

    def open_drive(self):
        v = self.selected()
        if v and v["letter"]:
            os.startfile(f"{v['letter']}:\\")

    def change_letter(self):
        v = self.selected()
        if not v:
            return
        cur = v.get("preferred_letter") or v.get("letter") or ""
        s = simpledialog.askstring("Drive letter", f"Drive letter for “{v['name']}” (D–Z, blank = automatic):",
                                   initialvalue=cur, parent=self.win)
        if s is not None:
            self._do("set", letter=s.strip())

    def toggle_auto(self):
        v = self.selected()
        if v:
            self._do("set", automount=not v["automount"])


class TrayApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.withdraw()
        set_window_icon(self.root)
        self.q: queue.Queue = queue.Queue()
        self.window: ManagerWindow | None = None
        self.prompted: set[str] = set()
        self.prompting = False
        import pystray

        menu = pystray.Menu(
            pystray.MenuItem("Open Pomona Drive", lambda: self.q.put("open"), default=True),
            pystray.MenuItem("Exit", lambda: self.q.put("exit")),
        )
        self.icon = pystray.Icon("PomonaDrive", make_logo(64), "Pomona Drive", menu)
        self.icon.run_detached()

    def run(self):
        self.root.after(200, self._pump)
        self.root.after(1500, self._watch)
        self.root.mainloop()
        self.icon.stop()

    def _pump(self):
        try:
            while True:
                msg = self.q.get_nowait()
                if msg == "open":
                    self.open()
                elif msg == "exit":
                    self.root.quit()
                    return
        except queue.Empty:
            pass
        self.root.after(200, self._pump)

    def open(self):
        if self.window and self.window.alive():
            self.window.win.deiconify()
            self.window.win.lift()
            self.window.win.focus_force()
        else:
            self.window = ManagerWindow(self.root, standalone=False)

    def _watch(self):
        """Prompt for a password when a new locked drive shows up."""
        try:
            vols = call("status").get("volumes", [])
        except ServiceUnavailable:
            vols = []
        present = {v["key"] for v in vols}
        self.prompted &= present  # re-prompt after the drive is unplugged and plugged back in
        if not self.prompting:
            for v in vols:
                if v["state"] == "locked" and v["automount"] and v["key"] not in self.prompted:
                    self.prompted.add(v["key"])
                    self.prompting = True
                    try:
                        self.icon.notify(f"“{v['name']}” is encrypted. Enter its password to mount it.",
                                         "Mac drive connected")
                    except Exception:  # noqa: BLE001 - notifications are best-effort
                        pass
                    UnlockDialog(self.root, v)
                    self.prompting = False
                    break
        self.root.after(POLL_MS, self._watch)


def _single_instance(name: str) -> bool:
    import win32api
    import win32event
    import winerror
    _single_instance.handle = win32event.CreateMutex(None, False, name)
    return win32api.GetLastError() != winerror.ERROR_ALREADY_EXISTS


def main() -> int:
    if "--tray" in sys.argv:
        if not _single_instance("Local\\PomonaDriveTray"):
            return 0
        TrayApp().run()
    else:
        root = tk.Tk()
        set_window_icon(root)
        ManagerWindow(root, standalone=True)
        root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
