"""Board-space, mm. Only exact registered design bytes may reach this stage."""

import csv
import hashlib
import io
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

from integration import cam
from integration.session import ROOT

PUBLIC = ROOT / "samples/r15/sofle"
FIELDS = {
    "bom": ("ref", "package"),
    "positions": ("ref", "side", "x_mm", "y_mm", "angle_deg"),
    "stencil": ("locator", "side", "x_mm", "y_mm", "length_mm", "width_mm", "foil_mm"),
}
CAM = {".gtl", ".gbl", ".gm1", ".drl"}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def template(board, kind):
    """Reference only. These are module anchors, never pick centres or observations."""
    f = io.StringIO()
    out = csv.writer(f)
    out.writerow(["sha256", *FIELDS[kind]])
    counts = Counter(p["ref"] for p in board["parts"])
    if kind != "stencil":
        for p in board["parts"]:
            if counts[p["ref"]] != 1:
                continue
            at = p["at"]
            vals = (
                [p["package"]]
                if kind == "bom"
                else [p["side"], *at[:2], at[2] if len(at) > 2 else 0]
            )
            out.writerow([board["sha256"], p["ref"], *vals])
    return f.getvalue().encode("utf-8-sig")


def number(v):
    if not re.fullmatch(r"-?[0-9]{1,5}(?:\.[0-9]{1,9})?", v):
        raise ValueError("unit or magnitude")
    return float(v)


def read_table(data, name, sha):
    src = csv.reader(io.StringIO(data.decode("utf-8-sig")), strict=True)
    cols = FIELDS[name]
    if next(src, None) != ["sha256", *cols]:
        raise ValueError("schema")
    seen = {}
    for fields in src:
        if (
            len(fields) != 1 + len(cols)
            or fields[0] != sha
            or fields[1] in seen
            or not all(x.strip() and len(x) <= 150 for x in fields)
        ):
            raise ValueError("missing, duplicate or foreign row")
        row = dict(zip(cols, fields[1:], strict=True))
        for k, v in list(row.items()):
            if k.endswith(("_mm", "_deg")):
                row[k] = number(v)
        if "side" in row and row["side"] not in ("F.Cu", "B.Cu"):
            raise ValueError("side")
        seen[fields[1]] = row
    if not seen:
        raise ValueError("empty")
    return seen


def fabrication(board, files, published):
    if published and files:
        raise ValueError("multiple CAM sources")
    if not files and not published:
        return {"state": "UNKNOWN"}
    basis = json.loads((ROOT / "evidence/r11/sources.json").read_bytes())["files"]
    selected = {
        Path(x["path"]).suffix: x for x in basis if Path(x["path"]).suffix in CAM
    }
    if not published and set(files) != CAM:
        raise ValueError("CAM requires both copper layers, profile and drill")
    versions = json.loads((ROOT / "evidence/r6/boards.json").read_bytes())
    release = next(
        (x["rev"] for x in versions.values() if x["sha256"] == board["sha256"]), None
    )
    text = {}
    for ext, rec in selected.items():
        raw = (
            (PUBLIC / Path(rec["path"]).name).read_bytes() if published else files[ext]
        )
        if rec["version"] != release or digest(raw) != rec["sha256"]:
            raise ValueError("CAM identity")
        text[ext] = raw.decode()
    holes = [(*p["xy"], p["drill"][0], p["drill"][-1]) for p in board["holes"]]
    dr = cam.compare_holes(holes, cam.drill(text[".drl"]))
    profile = cam.compare_profile(text[".gm1"], board["outline"])
    layers = {}
    for ext, side, face in [(".gtl", "F.Cu", "Top"), (".gbl", "B.Cu", "Bot")]:
        if (
            "TF.SameCoordinates,Original" not in text[ext]
            or "," + face not in text[ext]
        ):
            raise ValueError("origin")

        def count(points):
            return Counter((round(x, 6), round(y, 6)) for x, y in points)

        flashes = count(cam.flashes(text[ext]))
        pads = count(
            p["xy"]
            for p in board["pads"]
            if side in p["layers"] or "*.Cu" in p["layers"]
        )
        layers[side] = dict(
            pads=pads.total(),
            flashes=flashes.total(),
            same_center=(pads & flashes).total(),
        )
    conflict = bool(
        dr["miss"]
        or dr["extra"]
        or profile["matched"] != profile["board"]
        or profile["lines"] != profile["matched"]
        or profile["curves_excluded"]
    )
    return dict(
        state="REJECT_CAM" if conflict else "CANDIDATE",
        version=release,
        sources={k: v["sha256"] for k, v in selected.items()},
        layers=layers,
        profile=profile,
        drill=dr,
        precision_mm=0.001,
        release=False,
    )


def inspect(board, files, published=False):
    tables = {}
    cams = {}
    sha = board["sha256"]
    for path, data in files.items():
        ext = Path(path).suffix.lower()
        if ext in CAM and ext not in cams:
            cams[ext] = data
        elif path in {x + ".csv" for x in FIELDS}:
            tables[path[:-4]] = read_table(data, path[:-4], sha)
        else:
            raise ValueError("unsupported or duplicate document")
    fab = fabrication(board, cams, published)
    rows = []
    stats = {}

    def add(group, rule, key, xy, status, basis, action, **info):
        rows.append(
            dict(
                domain=group,
                rule=rule,
                locator=key,
                xy=xy,
                status=status,
                basis=basis,
                severity={
                    "FAIL": "高",
                    "UNKNOWN": "待核",
                    "REVIEW": "中",
                    "PASS": "设计自检",
                }[status],
                action=action,
                release=False,
                **info,
            )
        )

    t = board["limits"].get("trace_min")
    for seg in board["tracks"]:
        state = "UNKNOWN" if not t else "FAIL" if seg["width"] + 1e-12 < t else "PASS"
        add(
            "DFM",
            "width",
            seg["loc"],
            seg["xy"],
            state,
            "setup.trace_min",
            "复查局部铜宽与板厂能力",
            value=seg["width"],
            limit=t,
            unit="mm",
            net=seg["net"],
            layer=seg["layer"],
            end=seg["end"],
        )
    missed = set(fab.get("drill", {}).get("miss", []))
    for i, h in enumerate(board["holes"]):
        state = (
            "UNKNOWN"
            if fab["state"] == "UNKNOWN"
            else "FAIL"
            if i in missed
            else "PASS"
        )
        add(
            "DFM",
            "drill",
            h["loc"],
            h["xy"],
            state,
            "Excellon ±0.0005 mm / 轴与长短径",
            "核对孔表、钻孔版本与原点，不自动平移",
            diameters=h["drill"],
        )
    counts = Counter(p["ref"] for p in board["parts"])
    unique = {p["ref"]: p for p in board["parts"] if counts[p["ref"]] == 1}
    for kind in ("bom", "positions"):
        src = tables.get(kind, {})
        bad = 0
        matched = 0
        errors = []
        for i, p in enumerate(board["parts"]):
            ref = p["ref"]
            a = p["at"]
            other = src.get(ref)
            state = "UNKNOWN"
            if ref not in unique:
                state = "REVIEW"
            elif other:
                if kind == "bom":
                    ok = p["package"] == other["package"]
                else:
                    delta = math.dist(a[:2], [other["x_mm"], other["y_mm"]])
                    angle = abs(
                        math.remainder(
                            other["angle_deg"] - (a[2] if len(a) > 2 else 0), 360
                        )
                    )
                    errors.append(delta)
                    ok = (
                        delta <= 0.001 + 1e-10
                        and angle <= 0.001
                        and p["side"] == other["side"]
                    )
                matched += int(ok)
                bad += int(not ok)
                state = "PASS" if ok else "FAIL"
            add(
                "DFA",
                kind,
                f"module[{i}]",
                a[:2],
                state,
                "位号唯一、封装原文"
                if kind == "bom"
                else "板系锚点、面别、0.001 mm / 0.001° 比对",
                "复核重号、禁装位、贴片中心及机器库偏置",
                ref=ref,
                package=p["package"],
                side=p["side"],
                angle=a[2] if len(a) > 2 else 0,
            )
        stats[kind] = dict(
            matched=matched,
            conflicts=bad,
            unmatched=len(unique.keys() - src.keys()),
            extra=len(src.keys() - unique.keys()),
            ambiguous=sum(n for n in counts.values() if n > 1),
            max_error_mm=max(errors, default=None),
        )
    openings = tables.get("stencil", {})
    exposed = defaultdict(list)
    pads = {p["loc"]: p for p in board["pads"]}
    for pad in pads.values():
        if pad["net"] and any(v.endswith(".Mask") for v in pad["layers"]):
            exposed[pad["net"]].append(pad)
    offsets = []
    for k, row in openings.items():
        p = pads.get(k)
        if not p or row["side"][0] + ".Paste" not in p["layers"]:
            raise ValueError("stencil side")
        l, w, h = [row[v + "_mm"] for v in ("length", "width", "foil")]
        if min(l, w, h) <= 0:
            raise ValueError("dimension")
        error = math.dist(p["xy"], (row["x_mm"], row["y_mm"]))
        offsets.append(error)
        add(
            "SMT",
            "offset",
            k,
            p["xy"],
            "REVIEW",
            "矩形名义开口与板系投影；未给允许偏移",
            "核实钢片厚度、转移与实物套准",
            value=error,
            unit="mm",
            volume_nL=l * w * h * 1000,
            area_ratio=l * w / (2 * (l + w) * h),
        )
    stats["stencil"] = dict(
        count=len(openings),
        max_offset_mm=max(offsets, default=None),
        unmatched=len(board["paste"]) - len(openings),
    )
    for net, label in board["nets"].items():
        if not int(net):
            continue
        pts = exposed[int(net)]
        add(
            "DFT",
            "mask",
            f"net[{net}]",
            pts[0]["xy"] if pts else None,
            "UNKNOWN",
            "仅按网络与阻焊层建立候选，不推断探针可达",
            "补探针参数、器件包络与测试规范",
            label=label,
            objects=[p["loc"] for p in pts],
            value=len(pts),
        )
    missing = [k for k in FIELDS if k not in tables] + [
        "受控 ECN",
        "设备能力",
        "试产与首件实测",
        "测试治具",
    ]
    if fab["state"] != "CANDIDATE":
        missing.append("同版 CAM")
    return dict(
        sha256=sha,
        axes="mm / X→ Y↓",
        rows=rows,
        attachments=stats,
        cam=fab,
        imports={k: digest(v) for k, v in files.items()},
        missing=missing,
        counts={
            k: len(board[k])
            for k in (
                "pads",
                "parts",
                "holes",
                "tracks",
                "paste",
                "nets",
                "layers",
                "outline",
            )
        },
        states=Counter(x["status"] for x in rows),
        outline=board["outline"],
        nets=board["nets"],
        copper=board["copper"],
        release=False,
    )
