"""Independent KiCad and integer-nanometre Excellon checks for the two approved revisions."""

import argparse
import csv
import hashlib
import io
import json
import re
import sys
import time
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from integration.board15 import PUBLIC, inspect, template
from integration.native import parse


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def nm(x):
    return int((Decimal(str(x)) * 1000000).to_integral_value())


def holes(path):
    # Independent reader for these fixed absolute metric files with horizontal or vertical slots.
    text = path.read_text(encoding="utf8")
    assert "METRIC" in text and "G90" in text and "decimal" in text
    tools = {k: nm(v) for k, v in re.findall(r"(?m)^T(\d+)C([\d.]+)$", text)}
    hits = []
    tip = None
    origin = None
    for line in text.splitlines():
        if line.startswith("T") and line[1:].isdigit():
            tip = tools.get(line[1:])
        elif "X" in line and not line.startswith(";"):
            match = re.fullmatch(r"(G0[01])?X(-?[\d.]+)Y(-?[\d.]+)", line)
            assert match and tip
            op, x, y = match.groups()
            a, b = nm(x), -nm(y)
            if op == "G00":
                assert origin is None
                origin = (a, b)
            elif op == "G01":
                x0, y0 = origin
                assert a == x0 or b == y0
                hits.append(
                    ((a + x0) // 2, (b + y0) // 2, tip, tip + abs(a - x0) + abs(b - y0))
                )
                origin = None
            else:
                hits.append((a, b, tip, tip))
    assert origin is None and hits
    return hits


def confusion(labels, calls):
    assert set(labels) == set(calls)
    if labels != calls:
        raise ValueError(
            "Mismatch at " + str([k for k in labels if labels[k] != calls[k]][:8])
        )
    return {
        "n": len(labels),
        "TP": sum(y and calls[k] for k, y in labels.items()),
        "TN": sum(not y and not calls[k] for k, y in labels.items()),
        "FP": sum(not y and calls[k] for k, y in labels.items()),
        "FN": sum(y and not calls[k] for k, y in labels.items()),
        "discordant": [k for k in labels if labels[k] != calls[k]][:8],
    }


def mapped(board, eda, raw, new):
    result = inspect(board, {}, new)
    assert result["sha256"] == eda["sha256"] == digest(raw) and not result["release"]
    rows = result["rows"]
    assert len(rows) == len({(r["rule"], r["locator"]) for r in rows})
    width = [r for r in rows if r["rule"] == "width"]
    cutoff = nm(re.search(rb"\(trace_min ([\d.]+)\)", raw)[1].decode())
    assert len(eda["tracks"]) == len(width)
    expected = {}
    actual = {}
    errors = []

    # Align by ordered start, end, layer and net name independently from row widths.
    def key(x, y, u, v, side, net):
        return (nm(x), nm(y), nm(u), nm(v), side, net)

    native = Counter(
        key(x, y, u, v, side, net) + (nm(w),)
        for x, y, u, v, w, side, net in eda["tracks"]
    )
    segments = re.findall(
        r"\(segment \(start ([^)]*)\) \(end ([^)]*)\) \(width ([^)]*)\) \(layer ([^)]*)\) \(net (\d+)\)",
        raw.decode(),
    )
    assert len(segments) == len(width)
    for i, r in enumerate(width):
        loc = f"segment[{i}]"
        assert loc == r["locator"] and nm(r["limit"]) == cutoff
        a = key(*r["xy"], *r["end"], r["layer"], board["nets"][r["net"]])
        b = a + (nm(r["value"]),)
        assert native[b] > 0, (loc, a)
        native[b] -= 1
        start, end, w, layer, net = segments[i]
        observed = [*map(nm, start.split()), *map(nm, end.split())]
        assert (
            tuple(observed) == a[:4]
            and int(net) == r["net"]
            and layer == r["layer"]
            and nm(w) == b[-1]
        )
        expected[loc] = nm(w) < cutoff
        actual[loc] = r["status"] == "FAIL"
        assert r["status"] in ("PASS", "FAIL")
    assert native.total() == 0
    # Independently derive all drilled holes from KiCad's pad and via arrays.
    refs = [
        (nm(x), nm(y), *sorted([nm(dx), nm(dy)]))
        for _, _, x, y, dx, dy, *_ in eda["pads"]
        if dx and dy
    ]
    refs.extend((nm(x), nm(y), nm(d), nm(d)) for x, y, d, *_ in eda["vias"])
    drill = [r for r in rows if r["rule"] == "drill"]
    assert len(refs) == len(drill)
    matches = {}
    occupied = set()
    for r in drill:
        d = r["diameters"]
        p = (*map(nm, r["xy"]), nm(min(d)), nm(max(d)))
        choices = [
            i
            for i, q in enumerate(refs)
            if all(abs(u - v) <= 2 for u, v in zip(p, q, strict=True))
        ]
        assert len(choices) == 1 and choices[0] not in occupied, (r["locator"], choices)
        occupied.add(choices[0])
        q = refs[choices[0]]
        errors.append(max(abs(u - v) for u, v in zip(p, q, strict=True)))
        matches[r["locator"]] = q
    if new:
        hits = holes(PUBLIC / "SofleKeyboard.drl")
        truth = {}
        used = set()
        for loc, (x, y, u, v) in matches.items():
            found = [
                i
                for i, (a, b, c, d) in enumerate(hits)
                if abs(x - a) <= 500
                and abs(y - b) <= 500
                and abs(u - c) <= 500
                and abs(v - d) <= 500
            ]
            assert len(found) <= 1 and used.isdisjoint(found)
            used.update(found)
            truth[loc] = not found
        assert all(r["status"] in ("PASS", "FAIL") for r in drill)
        registered = confusion(
            truth, {r["locator"]: r["status"] == "FAIL" for r in drill}
        )
        assert result["cam"]["drill"]["matched"] == len(used)
        assert len(result["cam"]["drill"]["extra"]) == len(hits) - len(used)
        registered.update(
            independent_matches=len(used),
            extra=len(hits) - len(used),
            cam_holes=len(hits),
            verdict=result["cam"]["state"],
        )
        assert result["cam"]["state"] == "REJECT_CAM"
    else:
        assert all(r["status"] == "UNKNOWN" for r in drill)
        registered = {
            "status": "UNKNOWN",
            "unscored": sum(r["status"] == "UNKNOWN" for r in drill),
        }
    return {
        "sha256": eda["sha256"],
        "KiCad": eda["tool"],
        "width_nm": cutoff,
        "width": confusion(expected, actual),
        "drill_geometry_count": len(matches),
        "max_axis_or_diameter_error_nm": max(errors),
        "registration": registered,
        "DFT_unlabeled": sum(
            r["domain"] == "DFT" and r["status"] == "UNKNOWN" for r in rows
        ),
        "DFA_unlabeled": sum(r["domain"] == "DFA" for r in rows),
        "states": result["states"],
    }


def synthetic(board, prior):
    rejected = []

    def reject(label, fn):
        try:
            fn()
        except ValueError:
            rejected.append(label)
        else:
            raise AssertionError(label)

    reject("cross_revision_CAM", lambda: inspect(prior, {}, True))
    reject("foreign_BOM", lambda: inspect(board, {"bom.csv": template(prior, "bom")}))
    reject(
        "foreign_positions",
        lambda: inspect(board, {"positions.csv": template(prior, "positions")}),
    )
    reject(
        "partial_CAM",
        lambda: inspect(board, {"x.drl": (PUBLIC / "SofleKeyboard.drl").read_bytes()}),
    )
    files = {}
    faults = {}
    for kind in ("bom", "positions"):
        rows = list(csv.reader(io.StringIO(template(board, kind).decode("utf-8-sig"))))
        if kind == "bom":
            rows[1][-1] = "unrelated"
            faults[kind] = {rows[1][1]}
        else:
            rows[1][2] = "F.Cu" if rows[1][2] == "B.Cu" else "B.Cu"
            rows[2][3] = str(Decimal(rows[2][3]) + Decimal("0.002"))
            rows[3][5] = str(Decimal(rows[3][5]) + Decimal(1))
            rows[4][3] = str(Decimal(rows[4][3]) + Decimal("0.001"))
            faults[kind] = {r[1] for r in rows[1:4]}
        target = io.StringIO()
        csv.writer(target).writerows(rows)
        files[kind + ".csv"] = target.getvalue().encode()
    out = inspect(board, files)["rows"]
    dfa = {}
    for kind, cases in faults.items():
        states = {
            r["ref"]: r["status"]
            for r in out
            if r["rule"] == kind and r["status"] != "REVIEW"
        }
        assert len(states) == 85 and set(states.values()) == {"PASS", "FAIL"}
        dfa[kind] = confusion(
            {k: k in cases for k in states},
            {k: v == "FAIL" for k, v in states.items()},
        )
    artificial = deepcopy(board)
    artificial["tracks"][0]["width"] = 0.199999
    artificial["tracks"][1]["width"] = 0.2
    for p in artificial["pads"]:
        p["layers"] = [v for v in p["layers"] if not v.endswith(".Mask")]
    sample = next(p for p in artificial["pads"] if p["net"])
    sample["layers"].append("F.Mask")
    probe = inspect(artificial, {})["rows"]
    assert [r["status"] for r in probe if r["rule"] == "width"][:2] == ["FAIL", "PASS"]
    dft = [r for r in probe if r["rule"] == "mask"]
    assert all(r["status"] == "UNKNOWN" and not r["release"] for r in dft)
    assert [r["objects"] for r in dft if r["objects"]] == [[sample["loc"]]]
    return {
        "rejected": rejected,
        "DFA": dfa,
        "dfm_below_and_exact": ["FAIL", "PASS"],
        "DFT": {
            "networks": len(dft),
            "single_mask_candidate": 1,
            "unqualified_passes": 0,
            "probe_access_labels": None,
        },
    }


def run(eda_dir):
    if not __debug__:
        raise RuntimeError("Assertions required for independent checks")
    t = time.perf_counter()
    cases = {}
    boards = []
    for name in ("prior", "Sofle"):
        raw = (PUBLIC / (name + ".kicad_pcb")).read_bytes()
        board = parse(raw)
        data = (eda_dir / (name + ".eda.json")).read_bytes()
        cases[name] = mapped(board, json.loads(data), raw, name == "Sofle")
        cases[name]["reference_sha256"] = digest(data)
        boards.append(board)
    return {
        "status": "HOLD",
        "release": False,
        "reference": "KiCad object geometry, PCB trace_min and fixed CAM only. No factory quality labels.",
        "real": cases,
        "board15_sha256": digest((ROOT / "integration/board15.py").read_bytes()),
        "interpretation": "Positive indicates a rule failure. No positive width examples on either actual board. DFA, DFT and factory defect rates unscored. Matching uses integer nm and a 500 nm per-axis and diameter CAM limit.",
        "synthetic": synthetic(boards[1], boards[0]),
        "seconds": time.perf_counter() - t,
        "rss_end_bytes": psutil.Process().memory_info().rss,
        "peak_windows_bytes": getattr(
            psutil.Process().memory_info(), "peak_wset", None
        ),
        "exit": 0,
        "paid_requests": 0,
    }


if __name__ == "__main__":
    arg = argparse.ArgumentParser()
    arg.add_argument("--eda", type=Path, default=ROOT / "runtime")
    print(json.dumps(run(arg.parse_args().eda), indent=2))
