"""Conservative KiCad 5 measurements. Never converts, writes or certifies a board."""

import hashlib
import json
import math
from collections import Counter
from fractions import Fraction
from typing import Any

import sexpdata
from shapely import LineString, MultiLineString, get_parts, polygonize

from mfg.files import require
from mfg.geometry import child, one

EPS = 1e-6


def metrics(
    length: float, width: float, thickness: float, units: tuple[str, str, str]
) -> tuple[float, float]:
    require(units in (("mm",) * 3, ("um",) * 3), "需要一致正长度单位")
    require(
        all(
            type(x) in (float, int) and math.isfinite(x) and x > 0
            for x in (length, width, thickness)
        )
    )
    scale = 1000 if units[0] == "um" else 1
    a, b, t = (Fraction(str(x)) / scale for x in (length, width, thickness))
    return float(a * b / (2 * t * (a + b))), float(a * b * t)


def _nums(values: list, positive: bool = False) -> list:
    require(
        all(
            type(x) in (int, float)
            and math.isfinite(x)
            and abs(x) < 1e5
            and (not positive or x > 0)
            for x in values
        )
    )
    return values


def _point(node: list, tag: str) -> list:
    vals = _nums(one(node, tag))
    require(len(vals) == 2 or (tag == "at" and len(vals) == 3))
    return vals


def _number(node: list, tag: str) -> float:
    vals = _nums(one(node, tag), True)
    require(len(vals) == 1)
    return vals[0]


def parse(raw: bytes) -> dict[str, Any]:
    require(
        len(raw) <= 8_000_000 and raw.lstrip().startswith(b"(kicad_pcb"),
        "仅支持受限的 KiCad 20171130 原件",
    )
    root = sexpdata.loads(raw.decode("utf-8"))
    require(str(root[0]) == "kicad_pcb" and one(root, "version") == [20171130])
    allowed = {
        "version",
        "host",
        "general",
        "page",
        "title_block",
        "layers",
        "setup",
        "net",
        "net_class",
        "module",
        "segment",
        "via",
        "zone",
        "gr_line",
        "gr_arc",
        "gr_circle",
        "gr_text",
        "dimension",
    }
    require(
        all(isinstance(n, list) and n and str(n[0]) in allowed for n in root[1:]),
        "未支持图元",
    )
    layers = one(root, "layers")
    copper = [str(row[1]) for row in layers if str(row[1]).endswith(".Cu")]
    require(copper == ["F.Cu", "B.Cu"], "仅支持双面铜层")
    nets = {n[1]: str(n[2]) for n in child(root, "net")}
    general = one(root, "general")
    require(len(nets) == len(child(root, "net")) == one(general, "nets")[0])

    def network(n, optional=False):
        spec = one(n, "net", [])
        if not spec and optional:
            return None
        require(len(spec) in (1, 2) and spec[0] in nets)
        if len(spec) == 2:
            require(nets[spec[0]] == str(spec[1]))
        return spec[0]

    outline = []
    for n in root[1:]:
        if str(n[0]).startswith("gr_") and str(one(n, "layer")[0]) == "Edge.Cuts":
            require(str(n[0]) == "gr_line", "轮廓含未支持对象")
            outline.append([_point(n, "start"), _point(n, "end")])
    require(3 <= len(outline) <= 8192)
    shape = MultiLineString(outline)
    polygons = list(get_parts(polygonize([LineString(x) for x in outline])))
    closed = bool(
        polygons
        and shape.is_simple
        and shape.boundary.is_empty
        and all(p.is_valid for p in polygons)
    )
    pads = []
    holes = []
    parts = []
    paste = []
    tracks = []
    vias = []
    for i, n in enumerate(child(root, "module")):
        (ref,) = [str(z[2]) for z in child(n, "fp_text") if str(z[1]) == "reference"]
        pos = _point(n, "at")
        side = str(one(n, "layer")[0])
        require(side in copper)
        theta = math.radians(pos[2] if len(pos) == 3 else 0)
        c, s = math.cos(theta), math.sin(theta)
        transform = [c, s, pos[0], -s, c, pos[1]]
        parts.append(
            {
                "ref": ref,
                "side": side,
                "at": pos,
                "transform": transform,
                "package": str(n[1]),
            }
        )
        for j, p in enumerate(child(n, "pad")):
            local = _point(p, "at")
            x, y = local[:2]
            # Legacy KiCad stores the side-flipped local geometry in the placed module.
            xy = [pos[0] + x * c + y * s, pos[1] - x * s + y * c]
            size = _nums(one(p, "size"), True)
            require(len(size) == 2)
            stack = list(map(str, one(p, "layers")))
            loc = f"module[{i}].pad[{j}]"
            pad = {
                "loc": loc,
                "ref": ref,
                "number": str(p[1]),
                "kind": str(p[2]),
                "shape": str(p[3]),
                "size": size,
                "net": network(p, True),
                "xy": xy,
                "local": local,
                "layers": stack,
            }
            pads.append(pad)
            if any(v.endswith(".Paste") for v in stack):
                paste.append(len(pads) - 1)
            drill = one(p, "drill", [])
            if drill:
                oval = str(drill[0]) == "oval"
                values = _nums(drill[1:] if oval else drill, True)
                require(len(values) == (2 if oval else 1))
                holes.append(
                    {"loc": loc, "xy": xy, "drill": values, "kind": pad["kind"]}
                )
    for i, n in enumerate(child(root, "via")):
        xy = _point(n, "at")
        drill = _number(n, "drill")
        size = _number(n, "size")
        loc = f"via[{i}]"
        vias.append(
            {
                "xy": xy,
                "size": size,
                "drill": drill,
                "net": network(n),
                "layers": list(map(str, one(n, "layers"))),
                "loc": loc,
            }
        )
        holes.append({"loc": loc, "xy": xy, "drill": [drill], "kind": "via"})
    for i, n in enumerate(child(root, "segment")):
        side = str(one(n, "layer")[0])
        require(side in copper)
        tracks.append(
            {
                "loc": f"segment[{i}]",
                "xy": _point(n, "start"),
                "end": _point(n, "end"),
                "width": _number(n, "width"),
                "layer": side,
                "net": network(n),
            }
        )
    require(
        len(parts) == one(general, "modules")[0]
        and len(tracks) + len(vias) == one(general, "tracks")[0]
    )
    setup = one(root, "setup")
    limits = {
        k: _number(setup, k)
        for k in ("trace_min", "via_min_drill", "via_min_size")
        if child(setup, k)
    }
    return {
        "sha256": hashlib.sha256(raw).hexdigest(),
        "version": 20171130,
        "unit": "mm",
        "outline": outline,
        "closed": closed,
        "ends": [list(p.coords[0]) for p in shape.boundary.geoms],
        "copper": copper,
        "layers": [list(map(str, n)) for n in layers],
        "thickness": one(general, "thickness", []),
        "nets": nets,
        "parts": parts,
        "pads": pads,
        "holes": holes,
        "tracks": tracks,
        "vias": vias,
        "paste": paste,
        "zones": len(child(root, "zone")),
        "limits": limits,
    }


def signature(item: dict) -> str:
    return hashlib.sha256(
        json.dumps(
            {k: v for k, v in item.items() if k != "loc"},
            sort_keys=True,
            ensure_ascii=False,
        ).encode()
    ).hexdigest()


def calculate(board: dict) -> dict:
    limits = board["limits"]
    ends = board["ends"]
    gap = math.dist(*ends) if len(ends) == 2 else None
    rows = []

    def add(
        domain,
        rule,
        obj,
        value,
        unit,
        loc,
        xy=None,
        status="UNKNOWN",
        limit=None,
        note="",
    ):
        rows.append(
            {
                "domain": domain,
                "id": rule + "/" + obj,
                "rule": rule,
                "object": obj,
                "value": value,
                "unit": unit,
                "limit": limit,
                "status": status,
                "locator": loc,
                "xy": xy,
                "version": "K5-design-1",
                "note": note,
                "effective": False,
                "release": False,
            }
        )

    def minimum(objects, field, rule, threshold):
        if not objects:
            add("DFM", rule, "none", None, "mm", "PCB", note="无可测对象")
            return
        target = limits.get(threshold)
        low = min(objects, key=lambda x: x[field])
        bad = [x for x in objects if target and x[field] < target - EPS]
        for x in bad or [low]:
            add(
                "DFM",
                rule,
                x["loc"],
                x[field],
                "mm",
                x["loc"],
                x["xy"],
                "UNKNOWN" if not target else "FAIL" if bad else "PASS",
                target,
                f"原设计 setup.{threshold}，共 {len(objects)} 项，列出全部越界或最小值。仅设计自检",
            )

    minimum(board["tracks"], "width", "width", "trace_min")
    minimum(board["vias"], "drill", "via-drill", "via_min_drill")
    minimum(board["vias"], "size", "via-size", "via_min_size")
    if board["vias"]:
        via = min(board["vias"], key=lambda x: x["size"] - x["drill"])
        add(
            "DFM",
            "ring",
            via["loc"],
            round((via["size"] - via["drill"]) / 2, 9),
            "mm",
            via["loc"],
            via["xy"],
            note="最小名义同心孔环，缺成品孔和偏心数据",
        )
    add(
        "DFM",
        "profile",
        "Edge.Cuts",
        len(board["outline"]),
        "count",
        "gr_line/Edge.Cuts",
        ends[0] if ends else board["outline"][0][0],
        "PASS" if board["closed"] else "FAIL",
        note=f"直线轮廓拓扑自检，未闭端点 {len(ends)}，两端距离 {gap if gap is not None else 'N/A'} mm。缺板厂公差",
    )
    add(
        "DFM",
        "zones",
        "copper",
        board["zones"],
        "count",
        "zone",
        note="铺铜未进行间距计算，缺完整阻焊与 CAM 配准",
    )
    counts = Counter(p["ref"] for p in board["parts"])
    for i, p in enumerate(board["parts"]):
        if counts[p["ref"]] > 1:
            add(
                "SMT",
                "duplicate-ref",
                f"module[{i}]",
                counts[p["ref"]],
                "count",
                f"module[{i}].fp_text",
                p["at"][:2],
                "REVIEW",
                1,
                "同名位号，核对装配变体与 BOM",
            )
    for layer in board["copper"]:
        add(
            "SMT",
            "placement",
            layer,
            sum(p["side"] == layer for p in board["parts"]),
            "count",
            "module.layer",
            note="封装数，缺 BOM、吸取中心和贴片坐标",
        )
    for side in ("F", "B"):
        pads = [
            board["pads"][i]
            for i in board["paste"]
            if side + ".Paste" in board["pads"][i]["layers"]
        ]
        add(
            "stencil",
            "paste",
            side,
            len(pads),
            "count",
            pads[0]["loc"] if pads else "pad.layers",
            pads[0]["xy"] if pads else None,
            note="仅锡膏层标志。无实际开口、厚度和 SPI，不推算面积比或体积",
        )
    for rule, reason in {
        "files": "缺同版配套资料与授权配准清单",
        "trial": "缺首件、试产、控制计划、PFMEA 与人工验收",
        "release": "工程辅助，禁止制造放行",
    }.items():
        add(
            "NPI",
            rule,
            "board",
            None,
            "—",
            "source.sha256",
            status="BLOCKED",
            note=reason,
        )
    signatures = {
        kind: [signature(x) for x in board[kind]]
        for kind in ("tracks", "vias", "parts", "pads", "holes")
    }
    return {
        "rows": rows,
        "gate": "BLOCKED",
        "release": False,
        "sha256": board["sha256"],
        "outline": board["outline"],
        "coverage": {
            k: len(board[k])
            for k in (
                "pads",
                "parts",
                "holes",
                "tracks",
                "vias",
                "paste",
                "nets",
                "outline",
                "layers",
            )
        },
        "signature": signatures,
        "network_digest": signature(
            {"nets": {str(k): v for k, v in board["nets"].items()}}
        ),
        "gap_mm": gap,
        "ends": ends,
        "copper": board["copper"],
        "layers": board["layers"],
        "thickness": board["thickness"],
        "excluded": "未验证原生 CAD 互操作、完整叠层、异形轮廓、铺铜、网络电气连通性和实物。禁止制造放行",
    }


def changes(result: dict, previous: dict | None) -> dict:
    if previous is None:
        return {"state": "baseline"}
    if (
        result["meta"][::2] != previous["meta"][::2]
        or previous["project"] != result["project"]
    ):
        raise ValueError("incomparable project, board or variant")
    if previous["sha256"] == result["sha256"]:
        return {"state": "unchanged"}
    diff = {}
    for k, items in result["signature"].items():
        new = Counter(items)
        old = Counter(previous["signature"][k])
        diff[k] = {
            "added": (new - old).total(),
            "removed": (old - new).total(),
            "same": (new & old).total(),
        }
    return {
        "state": "review",
        "from": previous["sha256"],
        "objects": diff,
        "outline_same": previous["outline"] == result["outline"],
        "layers_same": previous["layers"] == result["layers"],
        "layer_roles_same": [x[:3] for x in previous["layers"]]
        == [x[:3] for x in result["layers"]],
        "net_table_same": previous.get("network_digest") == result["network_digest"],
        "board_thickness_same": previous["thickness"] == result["thickness"],
        "closed": 0,
    }
