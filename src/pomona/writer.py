"""One explicitly requested APFS write session, owned by the Windows service."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from .volumes import VolumeInfo


def admin_client(pipe) -> bool:
    """The pipe also serves ordinary interactive users. Never trust an admin flag in JSON."""
    import win32security as security

    admins = security.CreateWellKnownSid(security.WinBuiltinAdministratorsSid)
    security.ImpersonateNamedPipeClient(pipe)
    try:
        return security.CheckTokenMembership(None, admins)
    finally:
        security.RevertToSelf()


def writer_path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "writer" / "PomonaWriter.exe"
    return Path(__file__).resolve().parents[2] / "dist" / "PomonaDrive" / "writer" / "PomonaWriter.exe"


class Writer:
    def __init__(self, info: VolumeInfo, letter: str, password: str | None, log):
        self.letter = letter
        self.ready = False
        self.error = None
        self.stopping = False
        self.device = info.device
        request = {"Source": info.device, "Offset": info.part_offset, "Length": info.part_size,
                   "VolumeId": str(uuid.UUID(info.key.removeprefix("apfs:"))),
                   "Letter": letter, "Password": password}
        self.proc = subprocess.Popen([os.fspath(writer_path())], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=log, creationflags=0x08000000)
        self.reader = threading.Thread(target=self._responses, daemon=True)
        self.reader.start()
        try:
            self.proc.stdin.write(json.dumps(request).encode() + b"\n")
            self.proc.stdin.flush()
        except OSError:
            self.proc.stdin.close()

    def _responses(self):
        with self.proc.stdout as stream:
            for line in stream:
                text = line.decode("utf-8", "replace").strip()
                if text == "READY":
                    self.ready = True
                elif text.startswith("ERROR "):
                    self.error = text[6:]

    def finish(self) -> str | None:
        self.proc.stdin.close()
        self.reader.join()
        return self.error or ("APFS writer stopped unexpectedly. Check the log before unplugging."
                              if self.proc.returncode or not self.stopping else None)

    def stop(self):
        # EOF lets WinFsp drain requests and the writer commit. Never TerminateProcess it.
        self.stopping = True
        self.proc.stdin.close()
