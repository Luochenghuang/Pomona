"""Find macOS volumes (APFS, HFS+) on disks and open them for reading."""
from __future__ import annotations

import logging
import struct
import uuid
from dataclasses import asdict, dataclass, field

from .rawdisk import BlockDevice, RangeFile, list_physical_drives

log = logging.getLogger(__name__)

APFS_GUID = uuid.UUID("7C3457EF-0000-11AA-AA11-00306543ECAC")
HFS_GUID = uuid.UUID("48465300-0000-11AA-AA11-00306543ECAC")
CORESTORAGE_GUID = uuid.UUID("53746F72-6167-11AA-AA11-00306543ECAC")


class BadPassword(Exception):
    pass


class NeedsPassword(Exception):
    pass


@dataclass
class Partition:
    index: int
    offset: int
    size: int
    type_guid: str = ""
    unique_guid: str = ""
    name: str = ""


@dataclass
class VolumeInfo:
    key: str                 # stable identity used in the config ("apfs:<uuid>" / "hfs:<id>")
    fstype: str              # "apfs" | "hfs"
    name: str
    device: str              # \\.\PhysicalDriveN or image file path
    disk_label: str
    part_offset: int
    part_size: int
    apfs_index: int = 0
    locked: bool = False
    size: int = 0
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "VolumeInfo":
        return cls(**d)


# --------------------------------------------------------------------------
# Partition tables
# --------------------------------------------------------------------------
def _parse_gpt(dev: BlockDevice, ss: int) -> list[Partition] | None:
    hdr = dev.pread(ss, 92)
    if hdr[:8] != b"EFI PART":
        return None
    entries_lba, count, esize = struct.unpack_from("<QII", hdr, 72)
    count = min(count, 256)
    table = dev.pread(entries_lba * ss, count * esize)
    parts = []
    for i in range(count):
        e = table[i * esize:(i + 1) * esize]
        if len(e) < 128 or e[:16] == b"\0" * 16:
            continue
        first, last = struct.unpack_from("<QQ", e, 32)
        parts.append(Partition(
            index=i, offset=first * ss, size=(last - first + 1) * ss,
            type_guid=str(uuid.UUID(bytes_le=e[:16])).upper(),
            unique_guid=str(uuid.UUID(bytes_le=e[16:32])).upper(),
            name=e[56:128].decode("utf-16-le", "ignore").rstrip("\0"),
        ))
    return parts


def _parse_mbr(dev: BlockDevice) -> list[Partition] | None:
    mbr = dev.pread(0, 512)
    if len(mbr) < 512 or mbr[510:512] != b"\x55\xaa":
        return None
    parts = []
    for i in range(4):
        e = mbr[446 + i * 16: 462 + i * 16]
        ptype = e[4]
        lba, n = struct.unpack_from("<II", e, 8)
        if ptype == 0xEE:  # protective MBR: it's GPT
            return None
        if ptype and n:
            parts.append(Partition(index=i, offset=lba * 512, size=n * 512, type_guid=f"MBR:{ptype:02X}"))
    return parts


def partitions(dev: BlockDevice) -> list[Partition]:
    for ss in dict.fromkeys((dev.sector_size, 512, 4096)):
        p = _parse_gpt(dev, ss)
        if p is not None:
            return p
    p = _parse_mbr(dev)
    if p:
        return p
    # No table: the whole device may be a bare container/volume (common for images).
    return [Partition(index=0, offset=0, size=dev.size)]


def probe_fs(dev: BlockDevice, part: Partition) -> str | None:
    head = dev.pread(part.offset, 1536)
    if head[32:36] == b"NXSB":
        return "apfs"
    if head[1024:1026] in (b"H+", b"HX"):
        return "hfs"
    if part.type_guid == str(CORESTORAGE_GUID).upper():
        return "corestorage"
    return None


# --------------------------------------------------------------------------
# Discovery
# --------------------------------------------------------------------------
def _disk_label(dev: BlockDevice) -> str:
    gb = dev.size / 1e9
    name = dev.model or dev.path
    return f"{name} ({gb:.1f} GB)"


def scan_device(path: str) -> list[VolumeInfo]:
    import pyfsapfs  # imported lazily so the GUI does not need them

    out: list[VolumeInfo] = []
    try:
        dev = BlockDevice(path)
    except OSError as e:
        log.debug("cannot open %s: %s", path, e)
        return out
    try:
        label = _disk_label(dev)
        for part in partitions(dev):
            try:
                fs = probe_fs(dev, part)
            except OSError:
                continue
            if fs == "apfs":
                c = pyfsapfs.container()
                try:
                    c.open_file_object(RangeFile(dev, part.offset, part.size))
                    for i in range(c.number_of_volumes):
                        v = c.get_volume(i)
                        out.append(VolumeInfo(
                            key=f"apfs:{v.identifier}".lower(), fstype="apfs", name=v.name or f"APFS volume {i + 1}",
                            device=path, disk_label=label, part_offset=part.offset, part_size=part.size,
                            apfs_index=i, locked=bool(v.is_locked()), size=c.size,
                        ))
                except OSError as e:
                    log.warning("APFS container on %s @%d unreadable: %s", path, part.offset, e)
                finally:
                    c.close()
            elif fs == "hfs":
                hdr = dev.pread(part.offset + 1024, 512)
                vol_id = hdr[104:112].hex()  # finderInfo[6..7] = 64-bit volume UUID
                if vol_id == "0" * 16:
                    vol_id = part.unique_guid or f"{dev.serial or path}-{part.offset}"
                name = _hfs_name(dev, part)
                out.append(VolumeInfo(
                    key=f"hfs:{vol_id}".lower(), fstype="hfs", name=name, device=path, disk_label=label,
                    part_offset=part.offset, part_size=part.size, size=part.size,
                ))
            elif fs == "corestorage":
                log.info("CoreStorage (legacy FileVault 2) volume on %s is not supported", path)
    finally:
        dev.close()
    return out


def _hfs_name(dev: BlockDevice, part: Partition) -> str:
    import pyfshfs

    v = pyfshfs.volume()
    try:
        v.open_file_object(RangeFile(dev, part.offset, part.size))
        return v.name or "Mac HD (HFS+)"
    except OSError:
        return "Mac HD (HFS+)"
    finally:
        try:
            v.close()
        except OSError:
            pass


def scan_all(images: list[str] | None = None) -> list[VolumeInfo]:
    vols: list[VolumeInfo] = []
    for path in list_physical_drives() + list(images or []):
        vols.extend(scan_device(path))
    return vols


# --------------------------------------------------------------------------
# Opening a volume for file access
# --------------------------------------------------------------------------
class OpenVolume:
    """An opened, unlocked volume exposing libyal file entries by path."""

    def __init__(self, info: VolumeInfo, password: str | None = None):
        import pyfsapfs
        import pyfshfs

        self.info = info
        self.dev = BlockDevice(info.device)
        rf = RangeFile(self.dev, info.part_offset, info.part_size)
        if info.fstype == "apfs":
            self._container = pyfsapfs.container()
            self._container.open_file_object(rf)
            self.vol = self._container.get_volume(info.apfs_index)
            if self.vol.is_locked():
                if not password:
                    raise NeedsPassword(info.name)
                self.vol.set_password(password)
                if not self.vol.unlock():
                    raise BadPassword(info.name)
        elif info.fstype == "hfs":
            self._container = None
            self.vol = pyfshfs.volume()
            self.vol.open_file_object(rf)
        else:
            raise ValueError(f"unsupported filesystem {info.fstype}")

    def entry(self, path: str):
        if path in ("", "/"):
            return self.vol.get_root_directory()
        return self.vol.get_file_entry_by_path(path)

    def close(self) -> None:
        try:
            self.vol.close() if self.info.fstype == "hfs" else None
            if self._container is not None:
                self._container.close()
        finally:
            self.dev.close()


def check_password(info: VolumeInfo, password: str) -> bool:
    try:
        OpenVolume(info, password).close()
        return True
    except BadPassword:
        return False
