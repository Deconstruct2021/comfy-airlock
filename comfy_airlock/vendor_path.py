"""Put the vendored packages on sys.path when ComfyUI has not installed them."""

from __future__ import annotations

import sys
from pathlib import Path


def enable() -> None:
    vendor = Path(__file__).resolve().parent.parent / "vendor"
    if not vendor.is_dir():
        return
    entry = str(vendor)
    if entry not in sys.path:
        sys.path.insert(0, entry)
