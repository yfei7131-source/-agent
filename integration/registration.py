"""Registration contract for PCB, CAM, BOM, placement and foil. No format guessing."""

import math
from dataclasses import astuple, dataclass

from mfg.review import ROLES, review


@dataclass(frozen=True)
class BoardID:
    project: str
    board: str
    revision: str
    variant: str

    def scope(self):
        fields = list(astuple(self))
        if not all(isinstance(x, str) and x.strip() for x in fields):
            raise ValueError("incomplete board key")
        return fields


@dataclass(frozen=True)
class Transform:
    """Coordinates in mm, x right, y down. Mirror local X before clockwise rotation."""

    unit: str
    side: str
    origin: tuple[float, float]
    clockwise: float
    mirror: bool

    def normalize(self, x, y, angle=0):
        if (
            self.unit not in ("mm", "in", "um")
            or self.side not in ("F", "B", "both")
            or type(self.mirror) != bool
            or len(self.origin) != 2
            or not all(
                type(v) in (int, float) and math.isfinite(v)
                for v in (*self.origin, x, y, angle, self.clockwise)
            )
        ):
            raise ValueError("invalid coordinates")
        scale = {"mm": 1, "in": 25.4, "um": 0.001}[self.unit]
        theta = math.radians(self.clockwise)
        c, s = math.cos(theta), math.sin(theta)
        if self.mirror:
            x, angle = -x, 180 - angle
        return (
            self.origin[0] + scale * (c * x - s * y),
            self.origin[1] + scale * (s * x + c * y),
            (angle + self.clockwise) % 360,
        )


def bundle(project: str, key: BoardID, files: dict, previous=None):
    """Reuse the validated 14-role readers. Alignment does not imply a passing review."""
    r = review(files, previous)
    scope = key.scope()
    bound = scope == [project, *r["meta"]]
    inv = r["inventory"]
    aligned = bound and all(inv.get(k, {}).get("status") == "OK" for k in ROLES)
    rows = []
    for row in r["rows"] if bound else ():
        refs = [(k, inv[k].get("sha256")) for k in row["source"] if k in inv]
        rows.append(dict(row, scope=scope, source_digests=refs, release=False))
    return {
        "scope": scope,
        "aligned": aligned,
        "files": inv if bound else {},
        "checks": rows,
        "release": False,
        "gate": "HOLD",
        "reason": "" if aligned else "identity or registration incomplete",
    }


def native_index(key, board):
    """Stable source addresses within one revision, never array positions across ECNs."""
    scope = key.scope()
    if board["unit"] != "mm" or board["copper"] != ["F.Cu", "B.Cu"]:
        raise ValueError("unsupported native frame")
    for i, part in enumerate(board["parts"]):
        yield {
            "scope": scope,
            "role": "pcb",
            "sha256": board["sha256"],
            "id": f"module[{i}]",
            "ref": part["ref"],
            "side": part["side"],
            "xy": part["at"][:2],
            "matrix": part["transform"],
        }
    for kind in ("pads", "tracks", "holes", "vias"):
        for obj in board[kind]:
            yield {
                "scope": scope,
                "role": kind,
                "sha256": board["sha256"],
                "id": kind + "/" + obj["loc"],
                "xy": obj["xy"],
                "layers": obj.get("layers", [obj.get("layer", "through")]),
            }
