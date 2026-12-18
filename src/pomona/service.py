"""The background manager: runs as the "PomonaDrive" Windows service.

* Every few seconds it scans all physical disks for APFS/HFS+ volumes.
* Volumes that should be mounted get a worker process (``pomona worker``)
  that serves the filesystem through WinFsp on a drive letter. Because the
  service runs as LocalSystem, the drive letters are global and visible to
  every user, and they come back by themselves after a restart.
* Encrypted APFS volumes are mounted with a password remembered in the config
  (DPAPI-encrypted) or one given this session through the named pipe by the
  Pomona Drive app / CLI.
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import string
import subprocess
import sys
import threading
import time

from . import config as cfgmod
from .config import Config, LOG_DIR, PIPE_NAME
from .volumes import VolumeInfo, check_password, scan_all
from .writer import Writer, admin_client, writer_path

log = logging.getLogger("pomona.service")

SCAN_INTERVAL = 5
MAX_RETRIES = 3
RETRY_DELAY = 30
CREATE_NO_WINDOW = 0x08000000


def worker_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "worker"]
    return [sys.executable, "-m", "pomona", "worker"]


def used_letters() -> set[str]:
    import win32api
    mask = win32api.GetLogicalDrives()
    return {string.ascii_uppercase[i] for i in range(26) if mask & (1 << i)}


class Mount:
    def __init__(self, proc: subprocess.Popen, letter: str):
        self.proc, self.letter, self.started = proc, letter, time.time()


class Manager:
    def __init__(self):
        self.cfg = Config()
        self.lock = threading.RLock()
        self.volumes: dict[str, VolumeInfo] = {}
        self.mounts: dict[str, Mount | Writer] = {}
        self.session_pw: dict[str, str] = {}
        self.wanted: dict[str, bool] = {}      # explicit mount/unmount this session
        self.errors: dict[str, str] = {}
        self.failures: dict[str, tuple[int, float]] = {}
        self.stop_event = threading.Event()
        self.wake = threading.Event()

    # -- main loop ---------------------------------------------------------
    def run(self) -> None:
        log.info("Pomona Drive service starting")
        threading.Thread(target=self._pipe_server, daemon=True).start()
        while not self.stop_event.is_set():
            try:
                self.scan()
                self.reconcile()
            except Exception:  # noqa: BLE001 - never let the loop die
                log.exception("scan/reconcile failed")
            self.wake.wait(SCAN_INTERVAL)
            self.wake.clear()
        log.info("stopping; unmounting all volumes")
        with self.lock:
            for key in list(self.mounts):
                self._unmount(key)
            for key, writer in self.mounts.items():
                writer.proc.wait()
                if error := writer.finish():
                    log.error("closing %s: %s", key, error)

    def stop(self) -> None:
        self.stop_event.set()
        self.wake.set()

    def scan(self) -> None:
        vols = {v.key: v for v in scan_all(self.cfg.data.get("images", []))}
        with self.lock:
            for k in vols.keys() - self.volumes.keys():
                log.info("found volume %s (%s) on %s", vols[k].name, k, vols[k].device)
                self.failures.pop(k, None)
            for k in self.volumes.keys() - vols.keys():
                log.info("volume %s disappeared", k)
                self.errors.pop(k, None)
                self.wanted.pop(k, None)
                self.session_pw.pop(k, None)  # unsaved passwords are forgotten on unplug
            self.volumes = vols

    def _want(self, key: str) -> bool:
        if key in self.wanted:
            return self.wanted[key]
        return self.cfg.should_automount(key)

    def password_for(self, key: str) -> str | None:
        return self.session_pw.get(key) or self.cfg.saved_password(key)

    def reconcile(self) -> None:
        with self.lock:
            # reap dead workers
            for key, m in list(self.mounts.items()):
                rc = m.proc.poll()
                if rc is None:
                    continue
                del self.mounts[key]
                if isinstance(m, Writer):
                    if error := m.finish():
                        log.error("APFS writer for %s: %s", key, error)
                        if key in self.volumes:
                            self.errors[key] = error
                            self.wanted[key] = False
                    continue  # never restart a writer, even after a clean exit
                if rc == 2:
                    self.errors[key] = "Wrong password"
                    self.session_pw.pop(key, None)
                    if self.cfg.saved_password(key):
                        self.cfg.set_password(key, None)
                    self.wanted[key] = False
                elif key in self.volumes:
                    n, _ = self.failures.get(key, (0, 0))
                    self.failures[key] = (n + 1, time.time())
                    self.errors[key] = ("WinFsp is not installed (get it from winfsp.dev)" if rc == 4 else
                                        f"Mount failed (exit code {rc}); see log")
                    log.warning("worker for %s exited with %s", key, rc)
            # unmount what is gone or no longer wanted
            for key, m in list(self.mounts.items()):
                info = self.volumes.get(key)
                if info is None or not self._want(key) or (isinstance(m, Writer) and info.device != m.device):
                    self._unmount(key)
            # mount what is wanted
            for key, info in self.volumes.items():
                if key in self.mounts or not self._want(key):
                    continue
                n, last = self.failures.get(key, (0, 0))
                if n >= MAX_RETRIES or (n and time.time() - last < RETRY_DELAY):
                    continue
                pw = None
                if info.locked:
                    pw = self.password_for(key)
                    if not pw:
                        continue  # waits for the user to unlock it
                self._mount(info, pw)

    # -- mounting ----------------------------------------------------------
    def _pick_letter(self, key: str) -> str | None:
        used = used_letters() | {m.letter for m in self.mounts.values()}
        pref = (self.cfg.data["volumes"].get(key, {}).get("letter") or "").upper()[:1]
        if pref and pref not in used:
            return pref
        for c in "MNOPQRSTUVWXYZLKJIHGFED":
            if c not in used:
                return c
        return None

    def _mount(self, info: VolumeInfo, password: str | None) -> None:
        letter = self._pick_letter(info.key)
        if not letter:
            self.errors[info.key] = "No free drive letter"
            return
        logf = open(os.path.join(LOG_DIR, f"worker-{info.key.replace(':', '_')}.log"), "ab")
        proc = subprocess.Popen(worker_command(), stdin=subprocess.PIPE, stdout=logf, stderr=logf,
                                creationflags=CREATE_NO_WINDOW)
        logf.close()
        job = {"info": info.to_dict(), "password": password, "mountpoint": f"{letter}:", "label": info.name}
        try:
            proc.stdin.write(json.dumps(job).encode())
            proc.stdin.close()
        except OSError:
            pass
        self.mounts[info.key] = Mount(proc, letter)
        self.errors.pop(info.key, None)
        v = self.cfg.vol(info.key)
        if v.get("name") != info.name:
            v["name"] = info.name
            self.cfg.save()
        log.info("mounting %s (%s) on %s:", info.name, info.key, letter)

    def _enable_write(self, info: VolumeInfo) -> dict:
        key = info.key
        current = self.mounts.get(key)
        if info.fstype != "apfs" or not isinstance(current, Mount) or current.proc.poll() is not None:
            return {"ok": False, "error": "Mount and unlock an APFS volume read-only first."}
        if not writer_path().is_file():
            return {"ok": False, "error": "PomonaWriter.exe is missing. Reinstall Pomona Drive."}
        password = self.password_for(key) if info.locked else None
        if info.locked and not password:
            return {"ok": False, "error": "Unlock the drive again first."}
        self._unmount(key)
        try:
            with open(os.path.join(LOG_DIR, "writer.log"), "ab") as logf:
                self.mounts[key] = Writer(info, current.letter, password, logf)
        except (OSError, ValueError) as e:
            self.errors[key] = str(e)
            self.wanted[key] = False
            return {"ok": False, "error": str(e)}
        self.wanted[key] = True
        self.errors.pop(key, None)
        return {"ok": True, "volumes": self.status()}

    def _unmount(self, key: str) -> None:
        m = self.mounts.get(key)
        if not m:
            return
        if isinstance(m, Writer):
            if not m.stopping:
                m.stop()  # keep the letter reserved until the final flush completes
            return
        del self.mounts[key]
        log.info("unmounting %s from %s:", key, m.letter)
        m.proc.terminate()  # WinFsp removes the drive when its process exits
        try:
            m.proc.wait(10)
        except subprocess.TimeoutExpired:
            m.proc.kill()

    # -- status / commands -------------------------------------------------
    def status(self) -> list[dict]:
        out = []
        with self.lock:
            for key, info in sorted(self.volumes.items(), key=lambda kv: (kv[1].device, kv[1].name)):
                m = self.mounts.get(key)
                if isinstance(m, Writer):
                    state = "saving" if m.stopping else "writable" if m.ready else "checking"
                elif m:
                    state = "mounted" if os.path.exists(f"{m.letter}:\\") else "mounting"
                elif key in self.errors:
                    state = "error"
                elif info.locked and not self.password_for(key):
                    state = "locked"
                else:
                    state = "unmounted"
                vcfg = self.cfg.data["volumes"].get(key, {})
                out.append({
                    "key": key, "name": info.name, "fstype": info.fstype, "disk": info.disk_label,
                    "size": info.size, "encrypted": info.locked, "state": state,
                    "letter": m.letter if m else None, "preferred_letter": vcfg.get("letter"),
                    "automount": self.cfg.should_automount(key), "remembered": bool(vcfg.get("password")),
                    "error": self.errors.get(key),
                })
        return out

    def handle(self, req: dict, pipe=None) -> dict:
        cmd = req.get("cmd")
        key = req.get("key")
        if cmd == "status":
            return {"ok": True, "volumes": self.status()}
        if cmd == "rescan":
            self.scan()
            self.reconcile()
            return {"ok": True, "volumes": self.status()}
        if cmd == "write" and (pipe is None or not admin_client(pipe)):
            return {"ok": False, "error": "Run as administrator to enable writing."}
        with self.lock:
            info = self.volumes.get(key)
            if self.stop_event.is_set():
                return {"ok": False, "error": "Service is stopping."}
            if info is not None and cmd == "write":
                return self._enable_write(info)
            if isinstance(self.mounts.get(key), Writer) and cmd != "unmount":
                return {"ok": False, "error": "Unmount the writable drive first."}
        if info is None:
            return {"ok": False, "error": "Volume not found (is the drive connected?)"}
        if cmd == "unlock":
            pw = req.get("password") or ""
            if info.locked and not check_password(info, pw):
                return {"ok": False, "error": "Wrong password"}
            with self.lock:
                self.session_pw[key] = pw
                self.cfg.set_password(key, pw if req.get("remember") else None)
                self.wanted[key] = True
                self.failures.pop(key, None)
                self.errors.pop(key, None)
        elif cmd == "mount":
            with self.lock:
                self.wanted[key] = True
                self.failures.pop(key, None)
                self.errors.pop(key, None)
        elif cmd == "unmount":
            with self.lock:
                self.wanted[key] = False
        elif cmd == "set":
            with self.lock:
                v = self.cfg.vol(key)
                if "letter" in req:
                    letter = (req["letter"] or "").upper().strip(": ")
                    if letter and (len(letter) != 1 or letter not in string.ascii_uppercase[3:]):
                        return {"ok": False, "error": "Drive letter must be D-Z"}
                    v["letter"] = letter or None
                    if key in self.mounts and letter and self.mounts[key].letter != letter:
                        self._unmount(key)  # remount on the new letter
                if "automount" in req:
                    v["automount"] = bool(req["automount"])
                self.cfg.save()
        elif cmd == "forget":
            self.cfg.set_password(key, None)
        else:
            return {"ok": False, "error": f"unknown command {cmd!r}"}
        self.reconcile()
        return {"ok": True, "volumes": self.status()}

    # -- named pipe server -------------------------------------------------
    def _pipe_server(self) -> None:
        import pywintypes
        import win32file
        import win32pipe
        import win32security

        # SYSTEM and Administrators: full; interactive (logged-on) users: read/write.
        sd = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
            "D:(A;;GA;;;SY)(A;;GA;;;BA)(A;;GRGW;;;IU)", win32security.SDDL_REVISION_1)
        sa = pywintypes.SECURITY_ATTRIBUTES()
        sa.SECURITY_DESCRIPTOR = sd
        while not self.stop_event.is_set():
            h = win32pipe.CreateNamedPipe(
                PIPE_NAME, win32pipe.PIPE_ACCESS_DUPLEX,
                win32pipe.PIPE_TYPE_MESSAGE | win32pipe.PIPE_READMODE_MESSAGE | win32pipe.PIPE_WAIT
                | 0x8,  # PIPE_REJECT_REMOTE_CLIENTS
                win32pipe.PIPE_UNLIMITED_INSTANCES, 1 << 20, 1 << 20, 0, sa)
            try:
                win32pipe.ConnectNamedPipe(h, None)
            except pywintypes.error as e:
                if e.winerror != 535:  # ERROR_PIPE_CONNECTED
                    win32file.CloseHandle(h)
                    continue
            threading.Thread(target=self._serve_client, args=(h,), daemon=True).start()

    def _serve_client(self, h) -> None:
        import pywintypes
        import win32file
        import win32pipe
        try:
            data = b""
            while True:
                hr, chunk = win32file.ReadFile(h, 65536)
                data += chunk
                if hr == 0:
                    break  # hr == 234 (ERROR_MORE_DATA) means keep reading
            try:
                resp = self.handle(json.loads(data.decode("utf-8")), pipe=h)
            except Exception as e:  # noqa: BLE001
                log.exception("pipe request failed")
                resp = {"ok": False, "error": str(e)}
            win32file.WriteFile(h, json.dumps(resp).encode("utf-8"))
            win32file.FlushFileBuffers(h)
        except pywintypes.error:
            pass
        finally:
            try:
                win32pipe.DisconnectNamedPipe(h)
            except pywintypes.error:
                pass
            win32file.CloseHandle(h)


def setup_logging(name: str) -> None:
    os.makedirs(LOG_DIR, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(os.path.join(LOG_DIR, name), maxBytes=2_000_000, backupCount=2,
                                             encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(h)
    root.setLevel(logging.INFO)


# --------------------------------------------------------------------------
# Windows service wrapper
# --------------------------------------------------------------------------
SERVICE_NAME = "PomonaDrive"


def run_as_service() -> None:
    import servicemanager
    import win32service
    import win32serviceutil

    class PomonaDriveService(win32serviceutil.ServiceFramework):
        _svc_name_ = SERVICE_NAME
        _svc_display_name_ = "Pomona Drive"
        _svc_description_ = "Mounts macOS (APFS / HFS+) drives as Windows drive letters."

        def __init__(self, args):
            super().__init__(args)
            self.manager = Manager()

        def SvcStop(self):
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
            self.manager.stop()

        def SvcDoRun(self):
            cfgmod.secure_data_dir()
            setup_logging("service.log")
            servicemanager.LogInfoMsg("Pomona Drive started")
            self.manager.run()

    servicemanager.Initialize(SERVICE_NAME, None)
    servicemanager.PrepareToHostSingle(PomonaDriveService)
    servicemanager.StartServiceCtrlDispatcher()


def install_service(exe: str) -> None:
    def sc(*args):
        r = subprocess.run(["sc.exe", *args], capture_output=True, text=True)
        print(r.stdout.strip() or r.stderr.strip())
        return r.returncode

    bin_path = f'"{exe}" --service'
    if sc("query", SERVICE_NAME) == 0:
        sc("stop", SERVICE_NAME)
        time.sleep(2)
        sc("config", SERVICE_NAME, "binPath=", bin_path, "start=", "auto")
    else:
        sc("create", SERVICE_NAME, "binPath=", bin_path, "start=", "auto", "DisplayName=", "Pomona Drive")
    sc("description", SERVICE_NAME, "Mounts macOS (APFS / HFS+) drives as Windows drive letters.")
    sc("failure", SERVICE_NAME, "reset=", "86400", "actions=", "restart/5000/restart/10000/restart/60000")
    cfgmod.secure_data_dir()
    sc("start", SERVICE_NAME)


def uninstall_service() -> None:
    subprocess.run(["sc.exe", "stop", SERVICE_NAME], capture_output=True)
    time.sleep(2)
    subprocess.run(["sc.exe", "delete", SERVICE_NAME], capture_output=True)
