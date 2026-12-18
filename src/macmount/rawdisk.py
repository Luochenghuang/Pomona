"""Raw, read-only access to physical disks and disk image files.

Windows only allows sector-aligned reads on \\\\.\\PhysicalDriveN handles, so
BlockDevice hides that behind an aligned, cached ``pread``. ``RangeFile`` is a
seekable file-like view of one partition, which is what libfsapfs/libfshfs
want for ``open_file_object``.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import struct
import threading
from collections import OrderedDict

GENERIC_READ = 0x80000000
FILE_SHARE_READ = 0x1
FILE_SHARE_WRITE = 0x2
OPEN_EXISTING = 3
FILE_BEGIN = 0
IOCTL_DISK_GET_LENGTH_INFO = 0x0007405C
IOCTL_DISK_GET_DRIVE_GEOMETRY_EX = 0x000700A0
IOCTL_STORAGE_QUERY_PROPERTY = 0x002D1400
INVALID_HANDLE_VALUE = wt.HANDLE(-1).value

CHUNK = 256 * 1024          # cache granularity
CACHE_CHUNKS = 128          # 32 MiB per open device

if os.name == "nt":
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE]
    _k32.CreateFileW.restype = wt.HANDLE
    _k32.ReadFile.argtypes = [wt.HANDLE, wt.LPVOID, wt.DWORD, ctypes.POINTER(wt.DWORD), wt.LPVOID]
    _k32.ReadFile.restype = wt.BOOL
    _k32.SetFilePointerEx.argtypes = [wt.HANDLE, ctypes.c_longlong, ctypes.POINTER(ctypes.c_longlong), wt.DWORD]
    _k32.SetFilePointerEx.restype = wt.BOOL
    _k32.DeviceIoControl.argtypes = [wt.HANDLE, wt.DWORD, wt.LPVOID, wt.DWORD, wt.LPVOID, wt.DWORD,
                                     ctypes.POINTER(wt.DWORD), wt.LPVOID]
    _k32.DeviceIoControl.restype = wt.BOOL
    _k32.CloseHandle.argtypes = [wt.HANDLE]


def is_physical(path: str) -> bool:
    return path.startswith("\\\\.\\") or path.startswith("//./")


class BlockDevice:
    """A read-only block device: a physical drive or a raw image file."""

    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        self._cache: OrderedDict[int, bytes] = OrderedDict()
        self.model = ""
        self.serial = ""
        self.removable = False
        if is_physical(path):
            h = _k32.CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, None,
                                 OPEN_EXISTING, 0, None)
            if h == INVALID_HANDLE_VALUE or h is None:
                raise ctypes.WinError(ctypes.get_last_error())
            self._h = h
            self._f = None
            self.size = self._ioctl_length()
            self.sector_size = self._ioctl_sector_size() or 512
            self._query_descriptor()
        else:
            self._h = None
            self._f = open(path, "rb")
            self._f.seek(0, os.SEEK_END)
            self.size = self._f.tell()
            self.sector_size = 512
            self.model = os.path.basename(path)

    # -- ioctls ------------------------------------------------------------
    def _ioctl(self, code: int, inbuf: bytes | None, outsize: int) -> bytes:
        out = ctypes.create_string_buffer(outsize)
        ret = wt.DWORD()
        inb = ctypes.create_string_buffer(inbuf, len(inbuf)) if inbuf else None
        ok = _k32.DeviceIoControl(self._h, code, inb, len(inbuf) if inbuf else 0, out, outsize,
                                  ctypes.byref(ret), None)
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())
        return out.raw[: ret.value]

    def _ioctl_length(self) -> int:
        return struct.unpack("<q", self._ioctl(IOCTL_DISK_GET_LENGTH_INFO, None, 8)[:8])[0]

    def _ioctl_sector_size(self) -> int:
        try:
            data = self._ioctl(IOCTL_DISK_GET_DRIVE_GEOMETRY_EX, None, 256)
            return struct.unpack_from("<I", data, 20)[0]
        except OSError:
            return 512

    def _query_descriptor(self) -> None:
        try:
            # STORAGE_PROPERTY_QUERY{PropertyId=StorageDeviceProperty(0), QueryType=Standard(0)}
            data = self._ioctl(IOCTL_STORAGE_QUERY_PROPERTY, struct.pack("<II4x", 0, 0), 1024)
        except OSError:
            return

        def cstr(off: int) -> str:
            if not off or off >= len(data):
                return ""
            end = data.find(b"\0", off)
            return data[off:end].decode("ascii", "replace").strip()

        self.removable = bool(data[10])
        vendor, product = cstr(struct.unpack_from("<I", data, 12)[0]), cstr(struct.unpack_from("<I", data, 16)[0])
        self.serial = cstr(struct.unpack_from("<I", data, 24)[0])
        self.model = " ".join(p for p in (vendor, product) if p)

    # -- reading -----------------------------------------------------------
    def _read_raw(self, offset: int, size: int) -> bytes:
        if self._f is not None:
            self._f.seek(offset)
            return self._f.read(size)
        if not _k32.SetFilePointerEx(self._h, offset, None, FILE_BEGIN):
            raise ctypes.WinError(ctypes.get_last_error())
        buf = ctypes.create_string_buffer(size)
        got = wt.DWORD()
        if not _k32.ReadFile(self._h, buf, size, ctypes.byref(got), None):
            raise ctypes.WinError(ctypes.get_last_error())
        return buf.raw[: got.value]

    def _chunk(self, idx: int) -> bytes:
        data = self._cache.get(idx)
        if data is not None:
            self._cache.move_to_end(idx)
            return data
        start = idx * CHUNK
        size = min(CHUNK, self.size - start)
        if size <= 0:
            return b""
        # CHUNK is a multiple of every sector size; round the tail up too.
        ss = self.sector_size
        data = self._read_raw(start, (size + ss - 1) // ss * ss)[:size]
        self._cache[idx] = data
        if len(self._cache) > CACHE_CHUNKS:
            self._cache.popitem(last=False)
        return data

    def pread(self, offset: int, size: int) -> bytes:
        if offset >= self.size or size <= 0:
            return b""
        size = min(size, self.size - offset)
        out = bytearray()
        with self._lock:
            pos = offset
            end = offset + size
            while pos < end:
                idx, inner = divmod(pos, CHUNK)
                chunk = self._chunk(idx)
                if not chunk:
                    break
                piece = chunk[inner: inner + (end - pos)]
                if not piece:
                    break
                out += piece
                pos += len(piece)
        return bytes(out)

    def close(self) -> None:
        if self._h:
            _k32.CloseHandle(self._h)
            self._h = None
        if self._f:
            self._f.close()
            self._f = None


class RangeFile:
    """Seekable read-only file object covering [start, start+length) of a device."""

    def __init__(self, dev: BlockDevice, start: int, length: int):
        self.dev, self.start, self.length = dev, start, length
        self.pos = 0

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            size = self.length - self.pos
        size = max(0, min(size, self.length - self.pos))
        data = self.dev.pread(self.start + self.pos, size)
        self.pos += len(data)
        return data

    def seek(self, offset: int, whence: int = 0) -> int:
        if whence == 0:
            self.pos = offset
        elif whence == 1:
            self.pos += offset
        elif whence == 2:
            self.pos = self.length + offset
        self.pos = max(0, self.pos)
        return self.pos

    def tell(self) -> int:
        return self.pos

    get_offset = tell

    def get_size(self) -> int:
        return self.length

    def close(self) -> None:
        pass


def list_physical_drives(max_drives: int = 32) -> list[str]:
    """Return the \\\\.\\PhysicalDriveN paths that exist (needs admin to open)."""
    if os.name != "nt":
        return []
    found = []
    for n in range(max_drives):
        path = f"\\\\.\\PhysicalDrive{n}"
        h = _k32.CreateFileW(path, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None)
        if h not in (INVALID_HANDLE_VALUE, None):
            _k32.CloseHandle(h)
            found.append(path)
    return found
