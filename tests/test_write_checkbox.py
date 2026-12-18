import tkinter as tk
import unittest
from unittest.mock import patch

from pomona import gui

KEY = "apfs:7cbff759-acd7-414c-9fc8-7a21bde5eca8"


def volume(state, fstype="apfs", error=None):
    return {"key": KEY, "name": "Test", "disk": "USB disk", "fstype": fstype, "state": state, "error": error}


class CheckboxTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        for name, target in (("start", "pomona.gui.os.startfile"), ("error", "pomona.gui.messagebox.showerror"),
                             ("call", "pomona.gui.call")):
            mock = patch(target, create=True)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def unlock(self, tick, states, fstype="apfs", ok=True):
        """Drive the real dialog, then run the main window until the wait is over."""
        replies = iter(states)

        def call(cmd, **kw):
            if cmd == "unlock":
                return {"ok": ok, "error": None if ok else "Wrong password"}
            return {"volumes": [volume(next(replies))]}

        self.call.side_effect = call
        seen = {}

        class Dialog(gui.UnlockDialog):
            def wait_window(self, window=None):
                seen["default"] = self.write.get()
                master = self.pw.master
                seen["texts"] = []
                for row in sorted(master.winfo_children(), key=lambda w: int(w.grid_info()["row"])):
                    if row.winfo_class() == "TFrame":
                        write, badge = row.winfo_children()
                        seen["texts"].append(write.cget("text"))
                        seen["badge"] = (badge.cget("text"), str(badge.cget("foreground")))
                        badge.event_generate("<Button-1>")
                        seen["clicked"] = self.write.get()
                    elif row.winfo_class() == "TCheckbutton":
                        seen["texts"].append(row.cget("text"))
                self.pw.insert(0, "secret")
                self.write.set(tick)
                self.ok()
                if self.winfo_exists():
                    self.destroy()

        Dialog(self.root, volume("locked", fstype))
        done = tk.BooleanVar(self.root)
        self.root.after(1000 + 1100 * len(states), done.set, True)
        self.root.wait_variable(done)
        return seen

    def unlock_request(self):
        return next(c for c in self.call.call_args_list if c.args == ("unlock",)).kwargs

    def test_off_by_default_and_never_asks(self):
        seen = self.unlock(False, [])
        self.assertIs(seen["default"], False)
        self.assertEqual(seen["texts"], ["Write access", "Save password (mount automatically at startup)"])
        self.assertEqual(seen["badge"], ("(experimental, use with caution!)", "#A86100"))
        self.assertTrue(seen["clicked"])
        self.start.assert_not_called()

    def test_ticked_waits_for_the_mount_then_asks_once(self):
        self.unlock(True, ["mounting", "mounted"])
        self.start.assert_called_once()
        self.assertEqual(self.start.call_args.args[1:], ("runas", f"write {KEY} --dialog"))
        # The choice is not sent to the service, so it cannot be saved.
        self.assertEqual(self.unlock_request(), {"key": KEY, "password": "secret", "remember": False})

    def test_wrong_password_or_failed_mount_never_asks(self):
        self.unlock(True, [], ok=False)
        self.start.assert_not_called()
        self.unlock(True, ["error"])
        self.start.assert_not_called()
        self.error.assert_called_once()

    def test_not_offered_for_hfs(self):
        self.assertEqual(self.unlock(False, [], fstype="hfs")["texts"],
                         ["Save password (mount automatically at startup)"])


if __name__ == "__main__":
    unittest.main()
