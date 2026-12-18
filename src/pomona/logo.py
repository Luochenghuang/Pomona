"""The app logo, loaded from logo.png (a square image with a transparent background)."""
from __future__ import annotations

import os


def make_logo(size: int = 256):
    from PIL import Image

    with Image.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.png")) as img:
        return img.convert("RGBA").resize((size, size), Image.LANCZOS)
