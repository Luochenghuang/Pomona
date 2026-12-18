"""Command-line entry point: ``pomona.exe <command>``."""
from __future__ import annotations

import argparse
import getpass
import json
import logging
import sys


def _fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1000
    return str(n)


def _print_status(vols: list[dict]) -> None:
    if not vols:
        print("No macOS volumes found. Is the drive connected?")
        return
    for v in vols:
        where = f"{v['letter']}:" if v["letter"] else "--"
        flags = []
        if v["encrypted"]:
            flags.append("encrypted")
        if v["remembered"]:
            flags.append("password saved")
        if not v["automount"]:
            flags.append("auto-mount off")
        print(f"{where:4} {v['state']:10} {v['name']}  [{v['fstype'].upper()}, {_fmt_size(v['size'])}]"
              f"  {', '.join(flags)}")
        print(f"     key: {v['key']}   disk: {v['disk']}")
        if v.get("error"):
            print(f"     error: {v['error']}")


def _resolve(vols: list[dict], ident: str) -> dict:
    ident_l = ident.lower().rstrip(":")
    for v in vols:
        if ident_l in (v["key"], v["name"].lower(), (v["letter"] or "").lower()):
            return v
    matches = [v for v in vols if v["key"].startswith(ident_l) or ident_l in v["name"].lower()]
    if len(matches) == 1:
        return matches[0]
    sys.exit(f"No single volume matches {ident!r}. Run 'pomona list'.")


def cmd_worker() -> int:
    """Internal: started by the service; serves one volume until killed."""
    from .service import setup_logging
    from .volumes import BadPassword, NeedsPassword, OpenVolume, VolumeInfo

    job = json.loads(sys.stdin.read())
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    info = VolumeInfo.from_dict(job["info"])
    try:
        vol = OpenVolume(info, job.get("password"))
    except (BadPassword, NeedsPassword) as e:
        logging.error("cannot unlock %s: %s", info.name, type(e).__name__)
        return 2
    except OSError as e:
        logging.error("cannot open %s: %s", info.name, e)
        return 3
    try:
        from . import fusefs  # loads WinFsp
    except OSError as e:
        logging.error("WinFsp is not installed or cannot be loaded: %s", e)
        return 4
    logging.info("serving %s on %s", info.name, job["mountpoint"])
    fusefs.mount(vol, job["mountpoint"], job.get("label") or info.name)
    return 0


def cmd_mount_now(args) -> int:
    """Foreground mount without the service (for testing / one-off use)."""
    from .volumes import BadPassword, OpenVolume, scan_device

    logging.basicConfig(level=logging.INFO)
    vols = scan_device(args.source)
    if not vols:
        sys.exit("No APFS/HFS+ volume found there.")
    info = vols[args.index]
    pw = args.password
    if info.locked and pw is None:
        pw = getpass.getpass(f"Password for '{info.name}': ")
    try:
        vol = OpenVolume(info, pw)
    except BadPassword:
        sys.exit("Wrong password.")
    try:
        from . import fusefs
    except OSError:
        sys.exit("WinFsp is not installed. Install it from https://winfsp.dev/rel/ (or run the installer).")
    print(f"Mounting '{info.name}' on {args.mountpoint} (Ctrl+C to unmount)")
    fusefs.mount(vol, args.mountpoint, info.name)
    return 0


def cmd_write(args) -> int:
    from .ipc import ServiceUnavailable, call

    def dialog(text, flags):
        import ctypes
        return ctypes.windll.user32.MessageBoxW(None, text, "Pomona Drive", flags)

    try:
        # No partial matches or drive letters: they can silently identify the wrong disk.
        key = args.volume.lower()
        v = next((v for v in call("status")["volumes"] if v["key"] == key), None)
        if not v or v["fstype"] != "apfs" or v["state"] != "mounted":
            raise ValueError("Use the full key of a mounted read-only APFS volume from 'pomona list'.")
        warning = (f"Enable experimental writing on {v['letter']}: {v['name']}?\n{v['disk']}\n{key}\n\n"
                   "This changes the disk and can cause data loss. Back up first and close open files. "
                   "All signed-in users can change or permanently delete files. Do not use another disk driver. "
                   "Unmount and wait for saving to finish before unplugging.")
        if args.dialog:
            confirmed = dialog(warning, 0x134) == 6  # Yes/No, warning icon, default No
        else:
            confirmed = input(warning + "\nType WRITE to continue: ") == "WRITE"
        if not confirmed:
            if not args.dialog:
                print("Writing cancelled: confirmation did not match WRITE.", file=sys.stderr)
            return 1
        result = call("write", key=key)
        if not result.get("ok"):
            raise ValueError(result.get("error", "Cannot enable writing."))
        print("Checking the volume. Wait for 'writable' in Pomona Drive or 'pomona list' before editing.")
        return 0
    except (ServiceUnavailable, ValueError) as e:
        if args.dialog:
            dialog(str(e), 0x10)
            return 1
        sys.exit(str(e))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pomona", description="Mount macOS (APFS/HFS+) drives on Windows.")
    sub = p.add_subparsers(dest="cmd", metavar="command")
    sub.add_parser("list", help="show detected macOS volumes and their state")
    s = sub.add_parser("unlock", help="unlock an encrypted volume and mount it")
    s.add_argument("volume", help="name, key or drive letter")
    s.add_argument("--remember", action="store_true", help="save the password so it mounts at every startup")
    s.add_argument("--password", help="password (prompted if omitted)")
    s = sub.add_parser("write", help="remount one APFS drive writable until unmounted (experimental, admin)")
    s.add_argument("volume", help="full volume key from 'pomona list'")
    s.add_argument("--dialog", action="store_true", help=argparse.SUPPRESS)
    for name in ("mount", "unmount", "forget-password"):
        sub.add_parser(name).add_argument("volume")
    s = sub.add_parser("set", help="change a volume's drive letter / auto-mount")
    s.add_argument("volume")
    s.add_argument("--letter")
    s.add_argument("--automount", choices=["on", "off"])
    sub.add_parser("scan", help="probe disks directly (needs admin), bypassing the service")
    s = sub.add_parser("mount-now", help="mount a disk or image in the foreground without the service")
    s.add_argument("source", help=r"\\.\PhysicalDriveN or path to a raw .img/.dmg (uncompressed)")
    s.add_argument("mountpoint", help="drive letter, e.g. M:")
    s.add_argument("--index", type=int, default=0, help="which volume, if there are several")
    s.add_argument("--password")
    sub.add_parser("install-service")
    sub.add_parser("uninstall-service")
    sub.add_parser("run", help="run the manager in the foreground (debugging)")
    # "worker" (internal, started by the service) is dispatched before parsing above.
    if argv is None and len(sys.argv) > 1 and sys.argv[1] == "worker":
        return cmd_worker()
    args = p.parse_args(argv)

    if args.cmd == "worker":
        return cmd_worker()
    if args.cmd == "write":
        return cmd_write(args)
    if args.cmd == "mount-now":
        return cmd_mount_now(args)
    if args.cmd == "scan":
        from .volumes import scan_all
        for v in scan_all():
            print(f"{v.name!r:30} {v.fstype:5} locked={v.locked} key={v.key} on {v.device}")
        return 0
    if args.cmd == "install-service":
        from .service import install_service
        install_service(sys.executable)
        return 0
    if args.cmd == "uninstall-service":
        from .service import uninstall_service
        uninstall_service()
        return 0
    if args.cmd == "run":
        from .service import Manager
        logging.basicConfig(level=logging.INFO)
        m = Manager()
        try:
            m.run()
        except KeyboardInterrupt:
            m.stop()
        return 0

    from .ipc import ServiceUnavailable, call
    try:
        if args.cmd in (None, "list"):
            _print_status(call("status")["volumes"])
            return 0
        v = _resolve(call("status")["volumes"], args.volume)
        if args.cmd == "unlock":
            pw = args.password if args.password is not None else getpass.getpass(f"Password for '{v['name']}': ")
            r = call("unlock", key=v["key"], password=pw, remember=args.remember)
        elif args.cmd == "set":
            kw = {}
            if args.letter is not None:
                kw["letter"] = args.letter
            if args.automount:
                kw["automount"] = args.automount == "on"
            r = call("set", key=v["key"], **kw)
        else:
            r = call({"forget-password": "forget"}.get(args.cmd, args.cmd), key=v["key"])
    except ServiceUnavailable as e:
        sys.exit(str(e))
    if not r.get("ok"):
        sys.exit(r.get("error", "failed"))
    _print_status(r["volumes"])
    return 0
