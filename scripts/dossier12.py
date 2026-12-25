"""Offline provenance cross-check. Read only immutable public blobs, no archive extraction."""

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from integration import native, reference
from integration.session import identify


def origin(raw, net):
    """Compare legacy KiCad fields without inferring a pick centre or moving the origin."""
    schematic = reference._tree(net)
    project = Path(
        reference._get(reference._get(schematic, "design"), "source")[0]
    ).stem
    comps = reference._all(reference._get(schematic, "components"), "comp")
    symbols = {}
    for item in comps:
        ref = reference._get(item, "ref")[0]
        if ref in symbols:
            raise ValueError("ambiguous schematic")
        footprints = reference._all(item, "footprint")
        symbols[ref] = footprints[0][1] if footprints else None
    board = native.parse(raw)
    source = reference._tree(raw)
    refs = Counter(x["ref"] for x in board["parts"])
    counts = Counter()
    rows = []
    for idx, (part, node) in enumerate(
        zip(board["parts"], reference._all(source, "module"), strict=True)
    ):
        key = part["ref"]
        at = reference._get(node, "at")
        reference._exact(at, part["at"])
        if (
            reference._get(node, "layer") != [part["side"]]
            or node[1] != part["package"]
            or [t[2] for t in reference._all(node, "fp_text") if t[1] == "reference"]
            != [key]
        ):
            raise ValueError("independent source mismatch")
        state = (
            "ambiguous"
            if refs[key] != 1
            else "unmapped"
            if key not in symbols
            else "package_conflict"
            if symbols[key] != node[1]
            else "same_ref_package"
        )
        counts[state] += 1
        rows.append(
            {
                "module": idx,
                "ref": key,
                "side": part["side"],
                "package": part["package"],
                "origin_mm": part["at"][:2],
                "angle_deg": part["at"][2] if len(at) == 3 else 0,
                "comparison": state,
            }
        )
    wrong_name = project != "SofleKeyboard"
    return {
        "net_origin": project,
        "origin_conflict": wrong_name,
        "modules": len(rows),
        "symbols": len(symbols),
        "comparisons": dict(counts),
        "net_only": len(set(symbols) - set(refs)),
        "status": "REJECT_NET"
        if wrong_name
        or set(counts) != {"same_ref_package"}
        or set(symbols) != set(refs)
        else "NEEDS_REVIEW",
        "placement": "board module anchors, not machine centroids",
        "objects": rows,
        "release": False,
    }


def audit(folder):
    manifest = json.loads((ROOT / "samples/r12/public.json").read_bytes())
    index = {}
    for rec in manifest["sources"]:
        path = folder / rec["blob"]
        raw = path.read_bytes()
        if (
            path.is_symlink()
            or rec["bytes"] != len(raw)
            or hashlib.sha256(raw).hexdigest() != rec["sha256"]
            or hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest() != rec["blob"]
        ):
            raise ValueError("wrong object")
        index[rec["source"], Path(rec["path"]).name] = (rec, raw)
    license_body = index["kicad", "pcbnew.adoc"][1]
    if b"Creative Commons Attribution License" not in license_body:
        raise ValueError("rights")
    for card in manifest["cards"]:
        doc, raw = index["kicad", card["filename"]]
        start, end = card["lines"]
        lines = raw.splitlines()
        if (
            not 0 < start <= end <= len(lines)
            or doc["version"] != card["version"]
            or (
                hashlib.sha256(b"\n".join(lines[start - 1 : end])).hexdigest()
                != card["span_sha256"]
            )
        ):
            raise ValueError("source drift")
    result = {}
    for label in ("prior", "sofle"):
        doc, raw = index[label, "SofleKeyboard.kicad_pcb"]
        net_doc, net = index[label, "SofleKeyboard.net"]
        license_doc, notice = index[label, "LICENSE"]
        if not (
            identify(raw) == ["Sofle", doc["version"], "v1"]
            and net_doc["version"] == license_doc["version"] == doc["version"]
            and b"MIT License" in notice
        ):
            raise ValueError("scope")
        entry = origin(raw, net)
        result[label] = dict(
            entry,
            revision=doc["version"],
            sha256=doc["sha256"],
            net_sha256=net_doc["sha256"],
        )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.folder), indent=1))
