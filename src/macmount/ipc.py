"""Client side of the service's named pipe."""
from __future__ import annotations

import json

from .config import PIPE_NAME


class ServiceUnavailable(Exception):
    pass


def call(cmd: str, **kw) -> dict:
    import pywintypes
    import win32pipe

    req = json.dumps({"cmd": cmd, **kw}).encode("utf-8")
    try:
        data = win32pipe.CallNamedPipe(PIPE_NAME, req, 1 << 20, 30000)
    except pywintypes.error as e:
        raise ServiceUnavailable(
            "The Mac Drive Mount service is not running. Start it from services.msc "
            f"or reinstall the app. ({e.strerror})") from e
    return json.loads(data.decode("utf-8"))
