"""Extract editable local primitives from the MIT Sofle board without distributing the original."""

import hashlib
import json
import re
import sys
from pathlib import Path

import sexpdata

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mfg.geometry import child, one


def primitives(path):
    s = json.loads(Path("samples/r9/design/geometry.json").read_bytes())
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != s["sha256"]:
        raise ValueError("revision")
    modules = child(sexpdata.loads(raw.decode("utf8")), "module")
    result = {}
    for item in s["pads"]:
        if item["shape"] != "custom":
            continue
        i, j = map(int, re.findall(r"\[(\d+)\]", item["id"]))
        pad = child(modules[i], "pad")[j]
        group = one(pad, "primitives")
        if len(group) != 1 or str(one(one(pad, "options"), "anchor")[0]) != "rect":
            raise ValueError("unsupported")
        poly = one(group, "gr_poly")
        result[item["id"]] = {
            "points": [v[1:] for v in child(one(poly, "pts"), "xy")],
            "width": one(poly, "width")[0],
        }
    return result


if __name__ == "__main__":
    Path(sys.argv[2]).write_bytes(
        (json.dumps(primitives(Path(sys.argv[1])), sort_keys=True) + "\n").encode()
    )
