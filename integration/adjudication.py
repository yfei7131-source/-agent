"""Evidence ledger. Unknown, revoked or incomparable objects never close."""

import collections
import math

from shapely import STRtree, box
from shapely.affinity import rotate


def assess_row(row):
    state = row["status"]
    if row.get("invalidated") or row.get("conflict"):
        state = "BLOCKED"
    missing = state not in ("PASS", "FAIL")
    return {
        "id": row["id"],
        "domain": row["domain"],
        "object": row["object"],
        "xy": row.get("xy"),
        "locator": row["locator"],
        "state": state,
        "criterion": row.get("limit"),
        "basis": row.get("basis") or row["version"],
        "required": row["note"] if missing else "",
        "action": row.get("fix"),
        "review": row.get("ecn", "不可比") if not missing else "不可比",
        "release": False,
    }


def ledger(result):
    entries = [assess_row(x) for x in result["rows"]]
    gaps = [e for e in entries if e["state"] not in ("PASS", "FAIL")]
    ends = result.get("ends", [])
    return {
        "states": dict(collections.Counter(x["state"] for x in entries)),
        "microgap_mm": math.dist(*ends) if len(ends) == 2 else None,
        "missing": gaps,
        "closed": 0,
        "manual_closed": [],
        "release": False,
        "confusion_matrix": None,
        "dispositions": [
            {
                "id": x["id"],
                "object": x["object"],
                "state": x["state"],
                "action": x["action"],
                "locator": x["locator"],
                "xy": x["xy"],
                "human_approval": None,
            }
            for x in gaps
            if x["state"] in ("UNKNOWN", "BLOCKED")
        ],
    }


def pad_distance(pads):
    """Exact oriented rectangular copper subset, skip unsupported/unknown nets explicitly."""
    groups = {}
    excluded = 0
    for p in pads:
        layers = [k for k in p["layers"] if k in ("F.Cu", "B.Cu")]
        if (
            p["shape"] != "rect"
            or not p["net"]
            or len(layers) != 1
            or p["kind"] != "smd"
        ):
            excluded += 1
            continue
        x, y = p["xy"]
        w, h = p["size"]
        rect = box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        angle = p["local"][2] if len(p["local"]) > 2 else 0
        groups.setdefault(layers[0], []).append(
            (p, rotate(rect, -angle, origin=(x, y)))
        )
    best = None
    for items in groups.values():
        tree = STRtree([t[1] for t in items])
        for i, (p, shape) in enumerate(items):
            # Limit dense inputs. Report no distance instead of a truncated minimum.
            if len(items) > 2000:
                return None, [], None, len(pads)
            for j in (
                tree.query(shape.buffer(best[0] + 1e-8)) if best else range(len(items))
            ):
                q, other = items[j]
                if i >= j or q["net"] == p["net"]:
                    continue
                d = shape.distance(other)
                if not best or d < best[0]:
                    best = (d, [p["loc"], q["loc"]], p["xy"])
    return (*(best or (None, [], None)), excluded)
