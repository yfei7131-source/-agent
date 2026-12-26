"""Local visual triage. Pixel coordinates, human labels and derived SI values stay separate."""

import base64
import hashlib
import math
import re
from collections import deque

import numpy as np

FACTORS = {
    "mm": ("mm", 1),
    "μm": ("mm", 0.001),
    "mil": ("mm", 0.0254),
    "ppm": ("ppm", 1),
    "°C": ("°C", 1),
    "%": ("%", 1),
}
TYPES = {
    "drawing": {"mm", "μm", "mil"},
    "equipment": {"°C", "ppm", "%"},
    "defect": set(),
}


def regions(image, kind):
    # Candidate groups only. Connected colour and contrast evidence, no OCR inference.
    r, g, b = image.astype(np.int16).transpose(2, 0, 1)
    if kind == "defect":
        mask = (r > 145) & (r - g > 65) & (r - b > 65)
    elif kind == "equipment":
        mask = ((g > 135) & (g - r > 52) & (g - b > 28)) | ((r > 155) & (r - g > 64))
    elif kind == "drawing":
        mask = np.maximum.reduce([r, g, b]) < 95
    else:
        raise ValueError("type")
    height, width = mask.shape
    # Connect neighbouring cells, then recover exact foreground bounds inside each component.
    tile = 4
    cells = {(int(y) // tile, int(x) // tile) for y, x in zip(*np.where(mask))}
    hits = []
    while cells:
        seed = cells.pop()
        q = deque([seed])
        group = [seed]
        while q:
            y, x = q.popleft()
            for i in range(y - 1, y + 2):
                for j in range(x - 2, x + 3):
                    if (i, j) in cells:
                        cells.remove((i, j))
                        group.append((i, j))
                        q.append((i, j))
        if len(group) < 2:
            continue
        ys, xs = zip(*group)
        left = min(xs) * tile
        top = min(ys) * tile
        yy, xx = np.where(mask[top : (max(ys) + 1) * tile, left : (max(xs) + 1) * tile])
        box = [
            left + int(min(xx)),
            top + int(min(yy)),
            left + int(max(xx)) + 1,
            top + int(max(yy)) + 1,
        ]
        w, h = box[2] - box[0], box[3] - box[1]
        hits.append(
            dict(
                box=box,
                pixels=len(xx),
                retained=bool(
                    min(w, h) >= 4
                    and len(xx) >= 14
                    and max(w / h, h / w) <= 18
                    and w * h < width * height * 0.48
                ),
            )
        )
    return sorted(hits, key=lambda x: (-int(x["retained"]), -x["pixels"], x["box"]))


def observe(payload, index):
    w, h = payload["width"], payload["height"]
    kind = payload["kind"]
    if any(type(x) != int or x < 16 or x > 640 for x in [w, h]):
        raise ValueError("resolution")
    pixels = base64.b64decode(payload["rgb"], validate=True)
    if len(pixels) != w * h * 3:
        raise ValueError("pixels")
    raw = regions(np.frombuffer(pixels, dtype=np.uint8).reshape(h, w, 3), kind)
    obj = payload["object"]
    if obj not in {row["locator"] for row in index["rows"]}:
        raise ValueError("unknown object")
    label = payload.get("label", "").strip()
    normalized = None
    if label:
        m = re.fullmatch(
            r"(-?[0-9]{1,6}(?:\.[0-9]{1,6})?)\s*(mm|μm|mil|ppm|°C|%)", label
        )
        if not m or m[2] not in TYPES[kind]:
            raise ValueError("missing or invalid unit")
        n = float(m[1])
        unit, f = FACTORS[m[2]]
        if (
            n < 0
            and unit != "°C"
            or unit == "°C"
            and n < -273.15
            or unit == "%"
            and n > 100
        ):
            raise ValueError("range")
        normalized = {"value": n * f, "unit": unit, "origin": "人工录入，未独立识别"}
    valid = [x for x in raw if x["retained"]]
    return dict(
        kind=kind,
        sha256=index["sha256"],
        raster=hashlib.sha256(pixels).hexdigest(),
        width=w,
        height=h,
        object=obj,
        candidates=valid[:24],
        raw=len(raw),
        blocked=len(raw) - len(valid),
        normalized=normalized,
        original=label,
        state="REVIEW" if valid else "UNKNOWN",
        release=False,
        human_required=True,
    )
