"""Copy the license files of bundled packages into the folder given as the first argument."""
import glob
import importlib.metadata as md
import os
import shutil
import sys

dest = sys.argv[1]
for name in ("libfsapfs-python", "libfshfs-python", "pystray", "mfusepy", "pillow", "pywin32", "six", "pyinstaller"):
    files = [f for f in md.files(name) or [] if any(k in f.name.lower() for k in ("license", "copying"))
             and not f.name.endswith((".py", ".pyc"))]
    if not files:
        sys.exit(f"no license file found for {name}")
    for f in files:
        out = os.path.join(dest, name, "_".join(f.parts[-3:]))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        shutil.copyfile(f.locate(), out)
found = [p for p in glob.glob(os.path.join(sys.base_prefix, "LICENSE*")) if os.path.isfile(p)]
if not found:
    sys.exit("Python license not found")
for p in found:
    os.makedirs(os.path.join(dest, "python"), exist_ok=True)
    shutil.copy(p, os.path.join(dest, "python"))
