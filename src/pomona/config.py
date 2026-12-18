"""Persistent settings in %ProgramData%\\PomonaDrive (SYSTEM/Administrators only).

Remembered passwords are encrypted with DPAPI under the account that runs the
service (LocalSystem), so only that account on this machine can decrypt them.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import threading

APP_NAME = "PomonaDrive"
DATA_DIR = os.environ.get("POMONA_DATA_DIR") or os.path.join(
    os.environ.get("ProgramData", r"C:\ProgramData"), APP_NAME)
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
LOG_DIR = os.path.join(DATA_DIR, "logs")
PIPE_NAME = os.environ.get("POMONA_PIPE") or r"\\.\pipe\PomonaDrive"
# Kept from the app's first name, so passwords saved by 1.0.0 still decrypt.
_ENTROPY = b"MacDriveMount/v1"

DEFAULTS = {
    "automount_all": True,   # mount every detected macOS volume (unlocked or with saved password)
    "images": [],            # raw disk image files to treat like disks
    "volumes": {},           # key -> {"letter": "M", "automount": bool, "password": "<dpapi b64>", "name": ...}
}


def protect(secret: str) -> str:
    import win32crypt
    blob = win32crypt.CryptProtectData(secret.encode("utf-8"), APP_NAME, _ENTROPY, None, None, 0x1)
    return base64.b64encode(blob).decode()


def unprotect(blob: str) -> str | None:
    import win32crypt
    try:
        _, data = win32crypt.CryptUnprotectData(base64.b64decode(blob), _ENTROPY, None, None, 0x1)
        return data.decode("utf-8")
    except Exception:  # noqa: BLE001 - corrupt or from another account
        return None


def secure_data_dir() -> None:
    """Create the data dir readable only by SYSTEM and Administrators."""
    os.makedirs(LOG_DIR, exist_ok=True)
    subprocess.run(
        ["icacls", DATA_DIR, "/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F"],
        capture_output=True, creationflags=0x08000000,
    )


class Config:
    def __init__(self, path: str = CONFIG_PATH):
        self.path = path
        self.lock = threading.RLock()
        self.data = json.loads(json.dumps(DEFAULTS))
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data.update(json.load(f))
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            pass  # keep defaults on a corrupt file rather than refusing to start

    def save(self) -> None:
        with self.lock:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
            os.replace(tmp, self.path)

    def vol(self, key: str) -> dict:
        with self.lock:
            return self.data["volumes"].setdefault(key, {})

    def should_automount(self, key: str) -> bool:
        v = self.data["volumes"].get(key, {})
        return v.get("automount", self.data.get("automount_all", True))

    def saved_password(self, key: str) -> str | None:
        blob = self.data["volumes"].get(key, {}).get("password")
        return unprotect(blob) if blob else None

    def set_password(self, key: str, password: str | None) -> None:
        with self.lock:
            v = self.vol(key)
            if password is None:
                v.pop("password", None)
            else:
                v["password"] = protect(password)
            self.save()
