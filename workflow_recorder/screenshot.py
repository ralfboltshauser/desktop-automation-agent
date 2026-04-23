from __future__ import annotations

from pathlib import Path

import mss
from PIL import Image, ImageDraw


def _monitor_for_point(sct: mss.mss, x: int, y: int) -> dict:
    for mon in sct.monitors[1:]:
        if mon["left"] <= x < mon["left"] + mon["width"] and mon["top"] <= y < mon["top"] + mon["height"]:
            return mon
    return sct.monitors[0]


def capture_click_region(
    x: int,
    y: int,
    out_path: Path,
    *,
    max_width: int = 1280,
    mark_click: bool = True,
) -> Path:
    """Save a PNG of the monitor that contains (x, y), optionally marking the click."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with mss.mss() as sct:
        mon = _monitor_for_point(sct, x, y)
        shot = sct.grab(mon)
    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    if mark_click:
        lx = int(x - mon["left"])
        ly = int(y - mon["top"])
        draw = ImageDraw.Draw(img)
        r = 10
        draw.ellipse((lx - r, ly - r, lx + r, ly + r), outline="red", width=3)
    w, h = img.size
    if w > max_width:
        new_h = int(h * (max_width / w))
        img = img.resize((max_width, new_h), Image.Resampling.LANCZOS)
    img.save(out_path, format="PNG", optimize=True)
    return out_path
