import hashlib
import json
import math
import itertools
import time
from pathlib import Path
from typing import Protocol


class BoardExchange(Protocol):
    """Reserved for ODB++ / IPC-2581. No active adapters."""

    def read(self, data: bytes) -> dict: ...


from shapely.ops import unary_union
from .files import sheet, number, safe, require
from .geometry import board, drill, gerber, distance, matrix, register

ROOT = Path(__file__).resolve().parents[1]
DEMO = json.loads((ROOT / "samples/demo.json").read_text(encoding="utf8"))
ROLES = ["pcb", "bom", "profile", "drill"] + [
    s + k for s in "FB" for k in ["Cu", "Mask", "Paste", "Foil", "Pos"]
]
DFM = "width spacing edge drill ring mask assembly fid".split()
SMT = "missing extra shift bridge coverage areaRatio aspect volume".split()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def table(name, data, spec, role):
    rows = sheet(name, data)
    header = rows[0][1]
    out = []
    for loc, raw in rows[1:]:
        require(len(raw) == len(header) and all(raw), "表格缺失字段")
        row = dict(zip(header, raw))
        item = dict(raw=row, location=loc)
        if role == "bom":
            refs = row["refs"].replace(",", " ").split()
            require(refs and row["dnp"] in ("yes", "no"))
            item.update(
                refs=refs,
                qty=number(row["qty"]),
                dnp=row["dnp"] == "yes",
                part=row["part"],
                package=row["package"],
            )
        else:
            scale = {"in": 25.4, "mm": 1}[row["unit"]]
            a, b, _, d, e, _ = spec["matrix"]
            ang = number(row["angle"])
            item.update(
                ref=row["ref"],
                xy=matrix(spec)(number(row["x"]) * scale, number(row["y"]) * scale),
                side=row["side"],
                angle=(math.degrees(math.atan2(-d, a)) + (a * e - b * d) * ang) % 360,
            )
        out.append(item)
    return out, dict(function=role, unit="row" if role != "bom" else "pcs")


def compare(value, op, target, tol):
    if value is None:
        return "UNKNOWN"
    return (
        "PASS"
        if {
            ">=": value + tol >= target,
            "<=": value - tol <= target,
            "=": abs(value - target) <= tol,
        }[op]
        else "FAIL"
    )


def load(folder):
    folder = Path(folder)
    data = (folder / "project.json").read_bytes()
    spec = json.loads(data)
    return {
        "project.json": data,
        **{
            name: (folder / name).read_bytes()
            for s in spec["files"].values()
            if (name := safe(s["name"]))
            and (folder / name).is_file()
            and not (folder / name).is_symlink()
        },
    }


def review(files, previous=None, policy=None):
    start = time.perf_counter()
    conf = json.loads(files["project.json"])
    require(conf.get("schema") == 1 and not conf.get("panel"), "仅单板 schema 1")
    meta = [conf[k] for k in ("board", "revision", "variant")]
    policy = policy or DEMO
    require(
        "DEMO" in policy["source"]
        and policy["version"]
        and set(policy["rules"]) == set(DEMO["rules"])
    )
    for name, (op, limit, unit) in policy["rules"].items():
        require(
            op == DEMO["rules"][name][0]
            and unit == DEMO["rules"][name][2]
            and number(limit) >= 0
        )
    require(all(type(k) == str and k.strip() and len(k) < 100 for k in meta))
    tol = number(policy["tolerance"])
    require(0 <= tol < 0.01)
    rows = []
    inventory = {}
    objects = {}
    layers = {}
    revision = meta[1]

    def record(rule, key, value=None, xy=None, src=(), note="", status=None, raw=None):
        cfg = policy["rules"].get(rule)
        op, target, unit = cfg if cfg else ("=", 0, "差异数")
        status = status or compare(value, op, target, tol if cfg else 0)
        rows.append(
            dict(
                id=rule + "/" + key,
                rule=rule,
                object=key,
                value=value,
                op=op,
                limit=target,
                unit=unit,
                tolerance=tol if cfg else 0,
                status=status,
                xy=xy,
                source=list(src),
                note=note,
                raw=raw,
                version=policy["version"] if cfg else "D1/D2-1",
            )
        )

    names = set()
    for role in ROLES:
        info = inventory[role] = dict(count=0, parsed=0, status="BLOCKED")
        try:
            spec = conf["files"][role]
            name = safe(spec["name"])
            require(name not in names, "文件不可复用为不同层")
            names.add(name)
            data = files[name]
            info.update(
                name=name,
                bytes=len(data),
                sha256=digest(data),
                revision=spec["revision"],
            )
            require(spec["revision"] == revision, "版本不符")
            if role == "pcb":
                pcb = board(data)
                require(pcb["meta"] == meta, "PCB 标识与版本不符")
                layers[role] = pcb
                info.update(
                    version=20240108,
                    unit="mm",
                    matrix=[1, 0, 0, 0, 1, 0],
                    count=sum(
                        len(pcb[k]) for k in ("parts", "pads", "tracks", "courts")
                    )
                    + 1,
                )
            else:
                if role == "bom" or role.endswith("Pos"):
                    items, details = table(name, data, spec, role)
                elif role == "drill":
                    items, details = drill(data, spec)
                else:
                    items, details = gerber(data, spec, role)
                info.update(details, count=len(items))
                if role != "bom" and not role.endswith("Pos"):
                    require(
                        spec.get("sha256") == info["sha256"],
                        "图层或钻孔缺版本摘要或内容不一致",
                    )
                if role != "bom":
                    info.update(matrix=spec["matrix"], controls=spec["controls"])
                    info["residuals"] = register(spec, items)
                if role == "bom" or role.endswith("Pos"):
                    mismatched = [
                        i
                        for i in items
                        if [i["raw"][k] for k in ("board", "revision", "variant")]
                        != meta
                    ]
                    for i in mismatched:
                        record(
                            "identity", role + "-" + i["location"], 1, src=[role], raw=i
                        )
                    require(not mismatched, "板号、版本或变体冲突")
                layers[role] = items
            info.update(parsed=info["count"], status="OK")
        except Exception as exc:
            info["error"] = (
                str(exc)[:150]
                if type(exc) == ValueError
                else type(exc).__name__ + " 缺文件或格式异常"
            )
            record("input", role, src=[role], note=info["error"], status="BLOCKED")
    if "pcb" not in layers:
        for r in DFM + SMT + ["bom", "position"]:
            record(r, "scope", src=["pcb"], note="缺可用原生板", status="BLOCKED")
    else:
        pcb = layers["pcb"]
        parts = pcb["parts"]

        def index(role):
            out = {}
            for i in layers.get(role, []):
                refs = i["refs"] if role == "bom" else [i["ref"]]
                if role == "bom":
                    record(
                        "qty",
                        i["location"],
                        abs(i["qty"] - len(refs)),
                        src=[role],
                        raw=i,
                    )
                for ref in refs:
                    if ref in out:
                        record(
                            "duplicate",
                            role + "-" + ref + "-" + i["location"],
                            1,
                            src=[role],
                            raw=i,
                        )
                    out[ref] = i
            return out

        bom = index("bom")
        front = index("FPos")
        back = index("BPos")
        for ref in front.keys() & back.keys():
            record(
                "duplicate",
                "pos-" + ref,
                1,
                src=["FPos", "BPos"],
                raw=[front[ref], back[ref]],
            )
        pos = front | back
        for ref in sorted(parts.keys() | bom.keys() | pos.keys()):
            part = parts.get(ref, {})
            xy = part.get("xy")
            for role, idx, flag in [("bom", bom, "bom"), ("pos", pos, "pos")]:
                source = (
                    ["pcb", "bom"]
                    if role == "bom"
                    else [
                        "pcb",
                        (
                            "F"
                            if ref in front
                            else "B"
                            if ref in back
                            else part.get("side", "F")
                        )
                        + "Pos",
                    ]
                )
                got = idx.get(ref)
                expect = part.get(flag, False)
                raw = dict(native=part, normalized=got)
                if source[-1] not in layers:
                    record(role, ref, src=source, note="表未配准或缺失", raw=raw)
                    continue
                record(
                    role,
                    ref,
                    int(bool(got) != expect),
                    xy,
                    source,
                    "缺件"
                    if expect and not got
                    else "多件或非贴装"
                    if got and not expect
                    else "一致",
                    raw=raw,
                )
                if not got or not expect:
                    continue
                if role == "bom":
                    for k in ["part", "package", "dnp"]:
                        v = got[k]
                        if k == "package":
                            v = conf.get("aliases", {}).get(v, v)
                        allowed = [part[k]] + (
                            conf.get("alternate", {}).get(ref, [])
                            if k == "part"
                            else []
                        )
                        record(k, ref, int(v not in allowed), xy, source, raw=raw)
                else:
                    record(
                        "side",
                        ref,
                        int(
                            got["side"] != part["side"] or source[-1][0] != got["side"]
                        ),
                        xy,
                        source,
                        raw=raw,
                    )
                    off = conf.get("offset", {}).get(ref)
                    per = conf.get("period", {}).get(part["package"], 360)
                    require(per in (90, 180, 360))
                    record(
                        "angle",
                        ref,
                        abs((got["angle"] - part["angle"] + per / 2) % per - per / 2),
                        xy,
                        source,
                        f"周期 {per}°",
                        raw=raw,
                    )
                    record(
                        "position",
                        ref,
                        math.dist(got["xy"], [x + d for x, d in zip(xy, off)])
                        if off is not None
                        else None,
                        xy,
                        source,
                        "板系吸取偏移 " + str(off),
                        raw=raw,
                    )

        pads = pcb["pads"]
        tracks = pcb["tracks"]
        copper = pads + tracks
        for o in copper + pcb["courts"]:
            objects[o["id"]] = {k: v for k, v in o.items() if k not in ("geom", "core")}
        for role, items in layers.items():
            if role in ("pcb", "bom") or role.endswith("Pos"):
                continue
            for o in items:
                objects[o["id"]] = {
                    k: v for k, v in o.items() if k not in ("geom", "core")
                }
        outline = pcb["bounds"]
        if "profile" in layers:
            paths = layers["profile"]
            if not (
                all(o["shape"] == "draw" for o in paths)
                and unary_union([o["core"] for o in paths]).equals(outline.boundary)
            ):
                record("profile", "shape", 1, src=["profile", "pcb"])
                inventory["profile"].update(
                    status="BLOCKED", error="外形与原生板不一致"
                )
                layers.pop("profile")
        for t in tracks:
            record("width", t["id"], t["w"], t["xy"], ["pcb"], raw=t["source"])
        for o in copper:
            g = o["core"]
            value = (
                g.distance(outline.boundary) - o["r"]
                if outline.covers(g)
                else -(o["geom"].difference(outline).area ** 0.5)
            )
            record(
                "edge",
                o["id"],
                value if "profile" in layers else None,
                o["xy"],
                ["pcb", "profile"],
            )

        def pair(rule, a, b, src, ok=True):
            record(
                rule,
                "+".join(sorted([a["id"], b["id"]])),
                distance(a, b) if ok else None,
                a["xy"],
                src,
                raw=[a.get("fileId", a["id"]), b.get("fileId", b["id"])],
            )

        for a, b in itertools.combinations(copper, 2):
            if a["side"] != b["side"] and "*" not in (a["side"], b["side"]):
                continue
            if a["net"] and a["net"] == b["net"]:
                continue
            pair("spacing", a, b, ["pcb"], a["net"] and b["net"])
        for a in (p for p in pads if p["fid"]):
            for b in copper:
                if b != a and b["side"] in (a["side"], "*"):
                    pair("fid", dict(a, id=a["ref"], fileId=a["id"]), b, ["pcb"])
        courts = pcb["courts"]
        for ref, p in parts.items():
            if p["pos"] and sum(c["id"] == ref for c in courts) != 1:
                record("assembly", ref, None, p["xy"], ["pcb"], "庭院缺失或不唯一")
        for a, b in itertools.combinations(courts, 2):
            if a["side"] == b["side"]:
                pair("assembly", a, b, ["pcb"])

        def at_center(o, items):
            candidates = [b for b in items if math.dist(o["xy"], b["xy"]) < 0.01]
            return candidates[0] if len(candidates) == 1 else None

        used = set()
        for p in (p for p in pads if p["hole"]):
            h = at_center(p, layers.get("drill", []))
            if h:
                used.add(h["id"])
            for k, v in [
                ("drill", h["w"] if h else None),
                (
                    "ring",
                    (p["w"] - h["w"]) / 2 - math.dist(p["xy"], h["xy"]) if h else None,
                ),
            ]:
                record(
                    k, p["id"], v, p["xy"], ["pcb", "drill"], raw=h["id"] if h else None
                )
            if h:
                record(
                    "holeMatch",
                    p["id"],
                    int(abs(p["hole"] - h["w"]) > tol),
                    p["xy"],
                    ["pcb", "drill"],
                    raw=[p["hole"], h["w"]],
                )
        for h in layers.get("drill", []):
            if h["id"] not in used:
                record("unmatchedHole", h["id"], 1, h["xy"], ["drill"])
        for s in "FB":
            cu, mask, paste, foil = [s + k for k in ["Cu", "Mask", "Paste", "Foil"]]
            side = [p for p in pads if p["side"] in (s, "*")]
            verified = set()
            masks = []
            seen = set()
            for p in side + [t for t in tracks if t["side"] == s]:
                c = at_center(p, layers.get(cu, []))
                ok = (
                    c
                    and p["shape"] == c["shape"]
                    and p["geom"].hausdorff_distance(c["geom"]) < 0.001
                )
                if ok:
                    seen.add(c["id"])
                record(
                    "copper",
                    s + p["id"],
                    int(not ok) if cu in layers else None,
                    p["xy"],
                    ["pcb", cu],
                    raw=c["id"] if c else None,
                )
                if p["shape"] == "draw":
                    continue
                m = at_center(p, layers.get(mask, []))
                if m and m["shape"] != "draw":
                    masks.append(dict(m, id=p["id"], fileId=m["id"]))
                    if ok and m["geom"].buffer(tol).covers(p["geom"]):
                        verified.add(p["id"])
                    record(
                        "maskExpose",
                        s + p["id"],
                        int(not m["geom"].buffer(tol).covers(p["geom"])),
                        p["xy"],
                        [mask, "pcb"],
                        raw=m["id"],
                    )
                else:
                    record(
                        "mask", s + p["id"], None, p["xy"], ["pcb", mask], "未唯一匹配"
                    )
            for c in layers.get(cu, []):
                if c["id"] not in seen:
                    record("unmatchedCu", c["id"], 1, c["xy"], [cu])
            if len(masks) != len(layers.get(mask, [])):
                record("mask", s, None, src=[mask], note="图元未完全对应")
            for a, b in itertools.combinations(masks, 2):
                # Include side for through-hole pairs.
                if a["id"] in {p["id"] for p in side if p["hole"]} and b["id"] in {
                    p["id"] for p in side if p["hole"]
                }:
                    a = dict(a, id=s + a["id"])
                pair("mask", a, b, ["pcb", mask])

            def stencil():
                actual = foil in layers
                src = ["pcb", cu, mask, paste] + ([foil] if actual else [])
                if paste not in layers or any(
                    k["shape"] != "rect"
                    for role in (paste, foil)
                    for k in layers.get(role, [])
                ):
                    for r in SMT:
                        record(
                            r, s, None, src=src, note="需矩形设计开口", status="BLOCKED"
                        )
                    return
                if not actual:
                    for r in ["missing", "extra", "shift"]:
                        record(r, s, None, src=src, note="仅设计预评审")
                targets = [p for p in side if p["paste"]]
                design = layers[paste]
                windows = layers[foil] if actual else design
                mode = "钢网文件比对，非实测" if actual else "仅设计预评审"
                t = conf.get("thickness")
                t = (
                    number(t)
                    if isinstance(t, (int, float))
                    and not isinstance(t, bool)
                    and not conf.get("step")
                    and 0 < t <= 1
                    else None
                )
                groups = {p["id"]: [] for p in targets}
                for role, items in (
                    [(paste, design), (foil, windows)] if actual else [(paste, design)]
                ):
                    for o in items:
                        hits = [
                            p for p in targets if p["geom"].covers(o["core"].centroid)
                        ]
                        key = hits[0]["id"] if len(hits) == 1 else None
                        if len(hits) > 1:
                            for hit in hits:
                                verified.discard(hit["id"])
                            record(
                                "ambiguous",
                                o["id"],
                                None,
                                o["xy"],
                                src,
                                "跨焊盘归属不唯一",
                                status="BLOCKED",
                            )
                        elif not key:
                            record(
                                "extra" if role == foil else "pasteExtra",
                                role + "@" + str(o["xy"]),
                                1,
                                o["xy"],
                                src,
                                mode,
                                raw=o["id"],
                            )
                        if key and role == paste:
                            groups[key].append(o)
                for p in targets:
                    key = p["id"]
                    ref = p["ref"]
                    g = groups[key]
                    matched = [
                        w for w in windows if p["geom"].covers(w["core"].centroid)
                    ]
                    risk = conf.get("classes", {}).get(ref, "工艺条件待核")
                    label = mode + " · " + risk
                    record("pasteMissing", key, int(not g), p["xy"], src, label)
                    if key not in verified or not g or p["shape"] != "rect":
                        for r in SMT:
                            record(
                                r,
                                key,
                                None,
                                p["xy"],
                                src,
                                "缺铜、阻焊或设计依据",
                                status="BLOCKED",
                            )
                        continue
                    if actual:
                        record(
                            "missing",
                            key,
                            max(0, len(g) - len(matched)),
                            p["xy"],
                            src,
                            label,
                            raw=[k["id"] for k in g],
                        )
                        record(
                            "extra",
                            key,
                            max(0, len(matched) - len(g)),
                            p["xy"],
                            src,
                            label,
                            raw=[k["id"] for k in matched],
                        )
                    union = unary_union([w["geom"] for w in matched])
                    record(
                        "coverage",
                        key,
                        p["geom"].intersection(union).area / p["geom"].area,
                        p["xy"],
                        src,
                        label,
                        raw=[w["id"] for w in matched],
                    )
                    remain = g.copy()
                    for i, w in enumerate(sorted(matched, key=lambda q: q["xy"]), 1):
                        oid = key + "#" + str(i)
                        objects[w["id"]]["windowKey"] = oid
                        if actual and remain:
                            nearest = min(
                                remain, key=lambda q: math.dist(w["xy"], q["xy"])
                            )
                            remain.remove(nearest)
                            record(
                                "shift",
                                oid,
                                math.dist(w["xy"], nearest["xy"]),
                                w["xy"],
                                src,
                                label,
                                raw=[w["id"], nearest["id"]],
                            )
                        area = w["geom"].area
                        perimeter = w["geom"].length
                        for r, v in [
                            ("areaRatio", area / (perimeter * t) if t else None),
                            ("aspect", min(w["w"], w["h"]) / t if t else None),
                            ("volume", area * t if t else None),
                        ]:
                            record(
                                r,
                                oid,
                                v,
                                w["xy"],
                                src,
                                label,
                                raw=dict(window=w["id"], A=area, P=perimeter, t=t),
                            )
                for a, b in itertools.combinations(windows, 2):
                    pair("bridge", a, b, src)

            stencil()
    if previous and previous["meta"][::2] == meta[::2]:
        for q in previous["issues"]:
            if (
                q["ID"].startswith("extra/")
                and "@" in q["对象"]
                and not any(r["id"] == q["ID"] for r in rows)
            ):
                role = q["对象"].split("@")[0]
                if (
                    role in layers
                    and role[0] + "Paste" in layers
                    and not any(
                        r["status"] == "BLOCKED" and role in r["source"] for r in rows
                    )
                ):
                    record(
                        "extra",
                        q["对象"],
                        0,
                        q["位置"],
                        q["证据"],
                        "原位置不再有孤立开口",
                    )
    for r in DFM + SMT:
        if not any(x["rule"] == r for x in rows):
            record(r, "scope", src=["pcb"], status="N/A", note="该支持域无适用对象")
    # Track and flash indices are local to a file. Do not infer closure across reordered sources.
    for r in rows:
        tokens = r["object"].split("+")
        ids = [
            objects[t]["source"]
            for t in tokens
            if t in objects and "source" in objects[t]
        ]
        if ids:
            r["identity"] = ids
        if r["rule"] == "bridge":
            r["identity"] = [
                objects[t].get("windowKey", t) for t in tokens if t in objects
            ]
    from .reports import npi

    result = dict(
        meta=meta,
        manifest=digest(files["project.json"]),
        inventory=inventory,
        policy=policy,
        objects=objects,
        rows=rows,
        bounds=list(layers["pcb"]["bounds"].bounds) if "pcb" in layers else None,
        coverage=dict(
            parsed=len(layers),
            expected=len(ROLES),
            failed=sorted(set(ROLES) - layers.keys()),
        ),
        mode={
            s: "钢网文件比对" if s + "Foil" in layers else "仅设计预评审" for s in "FB"
        },
    )
    result.update(npi(result, previous))
    result["seconds"] = time.perf_counter() - start
    return result
