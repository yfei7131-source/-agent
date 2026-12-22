"""Read-only comparison of KiCad metric Gerber flashes and Excellon holes.
Unsupported geometry remains excluded, so a match never qualifies a stencil.
"""

import math
import re
from collections import Counter


def flashes(text):
    if not all(
        tag in text for tag in ("%MOMM*%", "%FSLAX46Y46*%", "M02*", "TF.FileFunction,")
    ):
        raise ValueError("unqualified units, precision or layer")
    pts = []
    for s in text.splitlines():
        if s.endswith("D03*"):
            m = re.fullmatch(r"X(-?\d+)Y(-?\d+)D03\*", s)
            if not m:
                raise ValueError("unsupported flash")
            x, y = m.groups()
            pts.append((int(x) * 1e-6, -int(y) * 1e-6))
    return pts


def drill(text):
    lines = text.splitlines()
    if ("INCH" in lines) == ("METRIC" in lines) or not all(
        tag in text for tag in ("M48", "G90", "M30", "decimal")
    ):
        raise ValueError("not absolute decimal")
    dia = {}
    tool = None
    slot = None
    hits = []
    for line in text.splitlines():
        if line.startswith(";") or line in (
            "M48",
            "METRIC",
            "INCH",
            "%",
            "G05",
            "G90",
            "M15",
            "M16",
            "M30",
            "FMAT,2",
            "T0",
            "G01",
            "G00",
            "M95",
            "G04",
        ):
            continue
        if match := re.fullmatch(r"T(\d+)C(\d+\.?\d*)", line):
            dia[match[1]] = float(match[2])
        elif match := re.fullmatch(r"T(\d+)", line):
            tool = dia[match[1]]
        elif match := re.fullmatch(r"(G00|G01)?X(-?\d+\.?\d*)Y(-?\d+\.?\d*)", line):
            x, y = float(match[2]), -float(match[3])
            if not tool:
                raise ValueError("tool missing")
            if match[1] == "G00":
                if slot:
                    raise ValueError("nested slot")
                slot = x, y
            elif match[1] == "G01":
                if not slot:
                    raise ValueError("slot start")
                hits.append(
                    (
                        (slot[0] + x) / 2,
                        (slot[1] + y) / 2,
                        tool,
                        tool + math.dist(slot, (x, y)),
                    )
                )
                slot = None
            else:
                hits.append((x, y, tool, tool))
        elif line.strip():
            raise ValueError("unsupported drill command")
    if slot:
        raise ValueError("unfinished slot")
    return [tuple(v * 25.4 for v in h) for h in hits] if "INCH" in lines else hits


def compare_holes(eda, hits, precision=0.001):
    # nearest available match within half of the Excellon last digit per axis.
    unused = dict(enumerate(hits))
    errors = []
    for i, (x, y, a, b) in enumerate(eda):
        key = next(
            (
                k
                for k, (u, v, c, d) in unused.items()
                if max(abs(x - u), abs(y - v), abs(min(a, b) - c), abs(max(a, b) - d))
                <= precision / 2 + 1e-9
            ),
            None,
        )
        if key is None:
            errors.append(i)
        else:
            del unused[key]
    return {
        "eda": len(eda),
        "drill": len(hits),
        "matched": len(eda) - len(errors),
        "miss": errors,
        "extra": list(unused),
    }


def compare_profile(text, outline):
    flashes(text)

    def key(a, b):
        return tuple(
            sorted((tuple(round(x, 6) for x in a), tuple(round(x, 6) for x in b)))
        )

    original = Counter(key(a, b) for a, b in outline)
    actual = Counter()
    last = None
    for x, y, d in re.findall(r"(?m)^X(-?\d+)Y(-?\d+)D0([12])\*", text):
        pt = (int(x) / 1e6, -int(y) / 1e6)
        if d == "1" and last:
            actual[key(last, pt)] += 1
        last = pt
    return {
        "board": original.total(),
        "lines": actual.total(),
        "matched": (actual & original).total(),
        "curves_excluded": len(re.findall(r"G0[23]X", text)),
    }
