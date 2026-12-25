"""Operator-only comparison, output aggregate counts. Detailed deltas stay local."""

import hashlib
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from integration.cam import compare_holes, compare_profile, drill, flashes
from integration.native import parse
from integration.registration import BoardID, native_index


def eq(left, right):
    return Counter(tuple(x) for x in left) == Counter(tuple(x) for x in right)


def compare(b, d):
    assert b["sha256"] == d["sha256"]
    pads = list(d["pads"])
    holes = {h["loc"]: h["drill"] for h in b["holes"]}

    def net(o):
        return b["nets"].get(o["net"], "")

    differences = Counter()
    errors = []
    for p in b["pads"]:
        q = min(
            (i for i in pads if i[:2] == [p["ref"], p["number"]]),
            key=lambda z: math.dist(p["xy"], z[2:4]),
        )
        pads.remove(q)
        errors.append(math.dist(p["xy"], q[2:4]))
        a = holes.get(p["loc"], [0])
        if [a[0], a[-1]] != q[4:6]:
            differences["hole"] += 1
        if net(p) != q[6]:
            differences["net"] += 1
        if p["size"] != q[7:9]:
            differences["size"] += 1
    assert not pads
    return {
        "tool": d["tool"],
        "pads": len(errors),
        "max_mm": max(errors),
        "over_1e_6": sum(e > 1e-6 for e in errors),
        "pad_errors": differences,
        "profile": eq([a + c for a, c in b["outline"]], d["profile"]),
        "tracks": eq(
            [
                t["xy"] + t["end"] + [t["width"], t["layer"], net(t)]
                for t in b["tracks"]
            ],
            d["tracks"],
        ),
        "vias": eq(
            [v["xy"] + [v["drill"], v["size"], net(v)] for v in b["vias"]], d["vias"]
        ),
        "copper": len(b["copper"]) == d["copper"],
        "thickness": b["thickness"] == [d["thickness"]],
        "parts": len(b["parts"]) == d["parts"],
        "nets": sorted(b["nets"].values()) == d["nets"],
        "zone_fill": "excluded, legacy fill is converted by native reader",
    }


def main():
    out = {}
    start = time.monotonic()
    for k in ("prior", "Sofle"):
        b = parse((Path(sys.argv[1]) / (k + ".kicad_pcb")).read_bytes())
        d = json.loads((root / "runtime" / (k + ".eda.json")).read_bytes())
        rev = json.loads((root / "evidence/r6/boards.json").read_bytes())[k]["rev"]
        comp = out[k] = compare(b, d)
        comp["indexed"] = len(
            list(native_index(BoardID("live", "Sofle", rev, "v1"), b))
        )
        for name, row in json.loads((root / "evidence/r7/cam.json").read_bytes())[
            k
        ].items():
            raw = (Path(sys.argv[2]) / k / name).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == row["sha256"]
            text = raw.decode()
            if name.endswith("drl"):
                hits = drill(text)
                dif = compare_holes(
                    [h["xy"] + [h["drill"][0], h["drill"][-1]] for h in b["holes"]],
                    hits,
                )
                (root / "runtime/drill-deltas.json").write_text(json.dumps(dif))
                comp["holes"] = {
                    key: (len(v) if isinstance(v, list) else v)
                    for key, v in dif.items()
                }
            elif name.endswith("gm1"):
                comp["gerber"] = compare_profile(text, b["outline"])
            else:
                comp[name[-3:]] = len(flashes(text))
    out.update(
        seconds=round(time.monotonic() - start, 3),
        date=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        cam="HOLD, no revision assertion or independent controls",
    )
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
