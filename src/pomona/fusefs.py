"""Read-only FUSE filesystem (served by WinFsp) over an OpenVolume.

Importing this module loads WinFsp's FUSE DLL, so only the mount worker
process imports it.
"""
from __future__ import annotations

import calendar
import errno
import logging
import stat
import threading
import unicodedata
from collections import OrderedDict

import mfusepy
from mfusepy import FuseOSError, Operations

from .volumes import OpenVolume

log = logging.getLogger(__name__)

HFS_EPOCH_OFFSET = 2082844800  # seconds between 1904-01-01 and 1970-01-01


class _LRU(OrderedDict):
    def __init__(self, cap: int):
        super().__init__()
        self.cap = cap

    def get(self, k, default=None):
        if k in self:
            self.move_to_end(k)
            return self[k]
        return default

    def put(self, k, v):
        self[k] = v
        self.move_to_end(k)
        if len(self) > self.cap:
            self.popitem(last=False)


def _ns(entry, name: str, fstype: str) -> int:
    try:
        v = getattr(entry, f"get_{name}_as_integer")()
    except (OSError, AttributeError):
        return 0
    if not v:
        return 0
    if fstype == "apfs":
        return int(v)          # nanoseconds since 1970
    return (int(v) - HFS_EPOCH_OFFSET) * 10**9 if v > HFS_EPOCH_OFFSET else 0


class MacFS(Operations):
    use_ns = True

    def __init__(self, vol: OpenVolume):
        self.vol = vol
        self.fstype = vol.info.fstype
        self.lock = threading.RLock()
        self.attrs = _LRU(50000)
        self.entries = _LRU(2048)
        self.handles: dict[int, object] = {}
        self.next_fh = 1

    # -- helpers -----------------------------------------------------------
    def _entry(self, path: str):
        e = self.entries.get(path)
        if e is not None:
            return e
        try:
            e = self.vol.entry(path)
        except OSError:
            e = None
        if e is None and path != "/":
            e = self._lookup_normalized(path)
        if e is None:
            raise FuseOSError(errno.ENOENT)
        self.entries.put(path, e)
        return e

    def _lookup_normalized(self, path: str):
        """Windows sends NFC names; HFS+ (and some APFS) store NFD. Match ignoring the form."""
        parent, _, name = path.rpartition("/")
        try:
            pe = self._entry(parent or "/")
        except FuseOSError:
            return None
        want = unicodedata.normalize("NFC", name)
        try:
            for i in range(pe.number_of_sub_file_entries):
                child = pe.get_sub_file_entry(i)
                if child.name and unicodedata.normalize("NFC", child.name) == want:
                    return child
        except OSError:
            pass
        return None

    def _stat(self, e) -> dict:
        mode = e.file_mode or 0
        kind = stat.S_IFMT(mode)
        if kind == stat.S_IFDIR:
            perm = 0o555
        elif kind == stat.S_IFLNK:
            perm = 0o777
        else:
            kind = stat.S_IFREG
            perm = 0o555 if mode & 0o111 else 0o444
        mtime = _ns(e, "modification_time", self.fstype)
        st = {
            "st_mode": kind | perm,
            "st_nlink": e.number_of_links or 1,
            "st_size": e.size or 0 if kind != stat.S_IFDIR else 0,
            "st_mtime": mtime,
            "st_atime": _ns(e, "access_time", self.fstype) or mtime,
            "st_ctime": _ns(e, "inode_change_time", self.fstype) or mtime
            if self.fstype == "apfs" else _ns(e, "entry_modification_time", self.fstype) or mtime,
            "st_birthtime": _ns(e, "creation_time", self.fstype) or mtime,
        }
        if kind == stat.S_IFLNK:
            st["st_size"] = len((e.symbolic_link_target or "").encode())
        return st

    @staticmethod
    def _join(path: str, name: str) -> str:
        return ("/" if path == "/" else path + "/") + name

    # -- FUSE operations ---------------------------------------------------
    def getattr(self, path, fh=None):
        with self.lock:
            st = self.attrs.get(path)
            if st is None:
                st = self._stat(self._entry(path))
                self.attrs.put(path, st)
            return st

    def readdir(self, path, fh):
        with self.lock:
            e = self._entry(path)
            out = [".", ".."]
            try:
                for i in range(e.number_of_sub_file_entries):
                    child = e.get_sub_file_entry(i)
                    name = child.name
                    if not name or "/" in name or name.endswith("\r"):
                        continue  # skip HFS+ private metadata dirs and odd names
                    cpath = self._join(path, name)
                    st = self._stat(child)
                    self.attrs.put(cpath, st)
                    self.entries.put(cpath, child)
                    out.append(name)
            except OSError as ex:
                log.warning("directory read failed: %s", ex)
                raise FuseOSError(errno.EIO)
            return out

    def readlink(self, path):
        with self.lock:
            return self._entry(path).symbolic_link_target or ""

    def open(self, path, flags):
        if flags & 3:  # O_WRONLY / O_RDWR
            raise FuseOSError(errno.EROFS)
        with self.lock:
            e = self._entry(path)
            fh = self.next_fh
            self.next_fh += 1
            self.handles[fh] = e
            return fh

    def read(self, path, size, offset, fh):
        with self.lock:
            e = self.handles.get(fh) or self._entry(path)
            try:
                return e.read_buffer_at_offset(size, offset)
            except OSError as ex:
                log.warning("file read failed: %s", ex)
                raise FuseOSError(errno.EIO)

    def release(self, path, fh):
        with self.lock:
            self.handles.pop(fh, None)
        return 0

    def statfs(self, path):
        bs = 4096
        blocks = max(1, (self.vol.info.size or self.vol.info.part_size) // bs)
        return {"f_bsize": bs, "f_frsize": bs, "f_blocks": blocks, "f_bfree": 0, "f_bavail": 0,
                "f_files": 0, "f_ffree": 0, "f_namemax": 255}

    def getxattr(self, path, name, position=0):
        raise FuseOSError(errno.ENODATA if hasattr(errno, "ENODATA") else errno.ENOENT)

    def listxattr(self, path):
        return []


def mount(vol: OpenVolume, mountpoint: str, label: str) -> None:
    """Blocks until the filesystem is unmounted (or the process is killed)."""
    fsname = "APFS" if vol.info.fstype == "apfs" else "HFS+"
    opts = {
        "foreground": True,
        "uid": -1,
        "gid": -1,
        "volname": label[:32].replace(",", " "),
        "FileSystemName": fsname,
        "dothidden": True,
        "FileInfoTimeout": 10000,
        "DirInfoTimeout": 10000,
    }
    mfusepy.FUSE(MacFS(vol), mountpoint, **opts)
