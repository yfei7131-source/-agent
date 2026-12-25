"""Joint deterministic review. Only the operator may bind technical observations."""

import math
from collections import Counter

import numpy as np
from shapely import LineString, STRtree, distance
from shapely.ops import nearest_points

from integration.native import signature
from integration.observations import validate
from integration.process import assess, number, present, stencil, thermal
from integration.registration import BoardID, native_index
from integration.session import FORMATS, Session, check_links, payload
from mfg.reports import export
from mfg.review import ROLES


def clearance(tracks, threshold, source):
    """Minimum straight same-layer different-known-net copper gap, excluding zones and pads."""
    best = None
    for side in ("F.Cu", "B.Cu"):
        t = [x for x in tracks if x["layer"] == side and x["net"]]
        if len({x["net"] for x in t}) < 2:
            continue
        lines = np.array([LineString((x["xy"], x["end"])) for x in t], dtype=object)
        widths = np.array([x["width"] for x in t])
        nets = np.array([x["net"] for x in t])
        tree = STRtree(lines)
        radius = 1.0
        while True:
            # Outside this search radius every edge gap is strictly larger than radius.
            a, b = tree.query(
                lines, predicate="dwithin", distance=radius + float(widths.max())
            )
            mask = (a < b) & (nets[a] != nets[b])
            a, b = a[mask], b[mask]
            if len(a):
                gaps = distance(lines[a], lines[b]) - (widths[a] + widths[b]) / 2
                m = gaps.argmin()
                gap = float(gaps[m])
                if gap <= radius:
                    i, j = a[m], b[m]
                    u, v = nearest_points(lines[i], lines[j])
                    if best is None or gap < best[0]:
                        best = (
                            gap,
                            [t[i]["loc"], t[j]["loc"]],
                            [(u.x + v.x) / 2, (u.y + v.y) / 2],
                        )
                    break
            radius *= 2
    if best is None:
        return None, "UNKNOWN", [], None
    gap, pair, xy = best
    status = "UNKNOWN"
    if number(threshold) and threshold >= 0 and present(source):
        status = "PASS" if gap + 1e-12 >= threshold else "FAIL"
    return round(gap, 9), status, pair, xy


def assembly(parts, placement):
    if not placement:
        return None, "UNKNOWN"
    counts = Counter(p["ref"] for p in parts)
    # Input includes populated references only. Unlisted DNP requires independent approval.
    wrong = {
        p["ref"]
        for p in parts
        if counts[p["ref"]] != 1 or placement.get(p["ref"]) != [p["package"], p["side"]]
    }
    wrong.update(set(placement) - set(counts))
    return len(wrong), "FAIL" if wrong else "PASS"


def reach(point, points, probe):
    try:
        tip, margin, pitch = probe["tip_mm"], probe["keepout_mm"], probe["pitch_mm"]
        if (
            not present(probe["source"])
            or not all(number(x) for x in (tip, margin, pitch, point["exposed_mm"]))
            or tip <= 0
            or margin < 0
            or pitch < tip
            or type(point["masked"]) is not bool
            or probe["side"] not in ("F", "B")
            or point["side"] not in ("F", "B")
            or any(
                len(q["xy"]) != 2
                or not all(map(number, q["xy"]))
                or q["side"] not in ("F", "B")
                for q in points
            )
            or not any(p is point for p in points)
        ):
            return "UNKNOWN"
        if (
            point["masked"]
            or point["side"] != probe["side"]
            or point["exposed_mm"] < tip
        ):
            return "FAIL"
        for x, y, r in probe["obstacles"]:
            if not all(map(number, (x, y, r))) or r < 0:
                return "UNKNOWN"
            if math.dist(point["xy"], (x, y)) < r + tip / 2 + margin:
                return "FAIL"
        if any(
            q is not point
            and q["side"] == point["side"]
            and math.dist(q["xy"], point["xy"]) < pitch
            for q in points
        ):
            return "FAIL"
        return "PASS"
    except (KeyError, TypeError, ValueError):
        return "UNKNOWN"


def completeness(inventory):
    if inventory is None:
        return None, "UNKNOWN"
    missing = sum(
        bool(
            inventory.get(k, {}).get("status") != "OK"
            or not inventory.get(k, {}).get("sha256")
        )
        for k in ROLES
    )
    return missing, "FAIL" if missing else "PASS"


def track(now, old):
    def safe(r):
        return (
            r.get("comparable") is True
            and bool(r.get("basis"))
            and not r.get("invalidated")
            and not r.get("conflict")
            and r.get("status") in ("PASS", "FAIL")
        )

    if not safe(now):
        return "不可比"
    if not old:
        return "新增" if now["status"] == "FAIL" else "基准"
    if not safe(old) or any(
        now.get(k) != old.get(k)
        for k in (
            "id",
            "object",
            "unit",
            "version",
            "locator",
            "limit",
            "basis",
            "scope_key",
            "citation",
        )
    ):
        return "不可比"
    if now["status"] == "PASS":
        return (
            "候选关闭"
            if old["status"] == "FAIL" or old.get("ecn") == "候选关闭"
            else "保留"
        )
    return (
        "复发"
        if old.get("ecn") == "候选关闭"
        else "保留"
        if old["status"] == "FAIL"
        else "新增"
    )


def process_rows(packet):
    bands = packet.get("limits", {})
    for k in (
        "speed",
        "line_force",
        "separation",
        "oxygen",
        "spi_volume",
        "spi_area",
        "spi_height",
    ):
        item = packet.get(k, {})
        pair = bands.get(k, (None, None))
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            pair = (None, None)
        yield assess(
            k,
            item.get("value"),
            item.get("unit"),
            *pair,
            item.get("source"),
            target=item.get("target"),
        )
    prof = packet.get("profile", {})
    yield from thermal(
        prof.get("zones"),
        prof.get("samples"),
        prof.get("liquidus"),
        prof.get("channel"),
        prof.get("source"),
        bands,
    ).values()
    foil = packet.get("foil", {})
    yield from stencil(
        foil.get("vertices"),
        foil.get("thickness"),
        foil.get("neighbors", []),
        foil.get("unit"),
        foil.get("source"),
        bands,
    ).values()


FIX = {
    "DFM": "核实间距、板厂能力和铺铜后重跑 DRC",
    "DFA": "逐位号复核 BOM、替代料、面别与贴片程序",
    "DFT": "核对探针直径、阻焊开窗、针距及禁布区",
    "NPI": "补齐同版签审资料，复查变更单与首件",
    "SMT": "比对材料批次、设备能力和实测数据，人工复核首件",
    "stencil": "核对受控开口、局部厚度与锡量实测",
}


class Joint(Session):
    def __init__(self, *args, packet=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.packet = packet or {}
        self.scope = BoardID(self.project, *self.meta)
        self.extras = {}
        self.plan = None
        if self.previous and (
            self.previous["project"] != self.project
            or self.previous["meta"][::2] != self.meta[::2]
        ):
            raise ValueError("project scope")

    def integrate(self):
        r = self.result
        p = self.packet
        if p:
            validate(p, self.scope.scope(), r["sha256"])

        def add(
            domain,
            rule,
            value,
            unit,
            status,
            locator,
            note,
            xy=None,
            limit=None,
            basis="",
            obj="board",
            detail=None,
        ):
            r["rows"].append(
                {
                    "id": rule + "/" + obj,
                    "rule": rule,
                    "object": obj,
                    "domain": domain,
                    "locator": locator,
                    "unit": unit,
                    "value": value,
                    "status": status,
                    "limit": limit,
                    "xy": xy,
                    "version": "joint-1",
                    "note": note,
                    "release": False,
                    "effective": False,
                    "basis": basis,
                    "detail": detail,
                    "comparable": bool(basis),
                }
            )

        gap, status, pair, xy = clearance(
            self.board["tracks"], p.get("gap_mm"), p.get("gap_source")
        )
        add(
            "DFM",
            "clearance",
            gap,
            "mm",
            status,
            " + ".join(pair) or "segment",
            "异网同层直线铜边净距，负值表示重叠。未覆盖铺铜、孔、焊盘。段号不可跨版认定同一对象",
            xy,
            p.get("gap_mm"),
        )
        if self.plan and "pad_gap" in self.plan["goals"]:
            from integration.adjudication import pad_distance

            distance, locs, point, excluded = pad_distance(self.board["pads"])
            add(
                "DFM",
                "pad_gap",
                distance,
                "mm",
                "UNKNOWN",
                " + ".join(locs) or "pads",
                "异网矩形贴片焊盘子集。未提供板厂能力，不能判定。",
                point,
                detail={
                    "excluded": excluded,
                    "requested_mm": self.plan["params"].get("pad_gap_mm"),
                },
            )
        n, status = assembly(self.board["parts"], p.get("placements"))
        add(
            "DFA",
            "assembly",
            n,
            "count",
            status,
            "module × BOM × CPL",
            "按位号、封装和面别联合检查，缺 BOM 或坐标不判定",
            limit=0,
            basis=p.get("placement_source", ""),
        )
        points = p.get("testpoints", [])
        if not points:
            add(
                "DFT",
                "access",
                None,
                "mm",
                "UNKNOWN",
                "testpoints",
                "缺测试点表、探针参数或可达面证据",
            )
        for pt in points:
            probe = p.get("probe", {})
            status = reach(pt, points, probe)
            add(
                "DFT",
                "access",
                pt.get("exposed_mm"),
                "mm",
                status,
                "testpoints/" + pt["id"],
                "圆形裸露区，按面别、针尖、针距和禁布圆检查",
                pt["xy"],
                probe.get("tip_mm"),
                probe.get("source", ""),
                pt["id"],
                probe,
            )
        n, status = completeness(p.get("inventory"))
        add(
            "NPI",
            "inventory",
            n,
            "count",
            status,
            "14 input roles",
            "检查 14 项输入摘要和解析状态，制造和 ECN 仍须人工批准",
            limit=0,
            basis=p.get("inventory_source", ""),
        )
        for item in process_rows(p):
            k = item["metric"]
            domain = "stencil" if k in {"ratio", "volume", "bridge"} else "SMT"
            add(
                domain,
                k,
                item["value"],
                item["unit"],
                item["status"],
                " / ".join(item["source"]) or "process/" + k,
                "仅按材料与设备窗口交集比对。缺少规格、实测或基准时保留未知",
                limit=item["window"],
                basis=signature(
                    {
                        "window": item["window"],
                        "key": k,
                        "sources": item["source"],
                        "target": item.get("target"),
                    }
                )
                if item["window"]
                else "",
                detail=item,
            )
        denied = set((self.plan or {}).get("excluded", []))
        if denied:
            from integration.optimize import GROUPS

            rules = {
                "gap": {"clearance", "tracks"},
                "outline": {"profile"},
                "aperture": {"paste", "ratio", "volume", "bridge"},
                "assembly": {"assembly", "placement"},
                "test": {"access"},
                "inventory": {"inventory"},
            }
            blocked = {x for g in denied for x in rules.get(g, GROUPS.get(g, [g]))}
            r["rows"] = [x for x in r["rows"] if x["rule"] not in blocked]
        if len(r["rows"]) != len({row["id"] for row in r["rows"]}):
            raise ValueError("duplicate identity")
        r["scope"] = self.scope.scope()
        r["indexed"] = sum(1 for _ in native_index(self.scope, self.board))
        r["excluded"] = (
            "仅设计与给定资料复核。铺铜、装配公差、完整叠层、可制造性和人工批准须另核。"
        )
        for row in r["rows"]:
            row.update(
                scope_key=[self.project, *self.meta[::2]], fix=FIX[row["domain"]]
            )
            if row["rule"] == "profile":
                row.update(comparable=True, basis="native Edge.Cuts topology")
        r["observation"] = signature(p) if p else None

    def lifecycle(self):
        old = {x["id"]: x for x in self.previous["rows"]} if self.previous else {}
        for row in self.result["rows"]:
            row["ecn"] = track(row, old.pop(row["id"], None))
        from integration.review12 import design, recheck

        self.extras["design"] = design(self.result)
        recheck(self.result, self.previous)
        self.result["unmatched"] = {k: "不可比" for k in old}
        self.result["diff"]["closed"] = 0
        self.result["diff"]["review"] = dict(
            Counter(x["ecn"] for x in self.result["rows"])
        )
        from integration.adjudication import ledger

        self.result["review_ledger"] = ledger(self.result)
        self.result["extras"] = self.extras
        if self.plan:
            self.result["plan"] = self.plan

    async def step(self, name):
        if name == "process":
            from integration.optimize import optimize_packet

            review = optimize_packet(self.packet, self.plan)
            from integration.process12 import audit

            self.extras["process"] = review
            self.extras["uncertainty"] = audit(
                self.packet, scope=self.scope.scope(), digest=self.result["sha256"]
            )
            return "window checked" if review["complete"] else "missing measurements"
        if name == "geometry":
            self.extras["geometry"] = {
                side: sum(x["layer"] == side for x in self.board["tracks"])
                for side in self.board["copper"]
            }
            return "copper layers indexed"
        if name == "evidence":
            counts = {}
            if self.catalog:
                import sqlite3

                try:
                    with self.catalog.open() as db:
                        counts = dict(
                            db.execute(
                                "select state,count(*) from source where project=? group by state",
                                (self.project,),
                            )
                        )
                except (OSError, sqlite3.Error, ValueError):
                    self.extras["evidence"] = {"available": False}
                    return "failed"
            self.extras["evidence"] = {
                "available": bool(self.catalog),
                "states": counts,
            }
            return "source list checked" if self.catalog else "no catalog"
        if name == "report":
            check_links(self.result, self.catalog)
            self.lifecycle()
            doc = payload(self.result)
            batch = {}
            for suffix in FORMATS:
                batch[suffix] = (
                    await self.worker("export", [doc, suffix])
                    if self.worker
                    else export(doc, suffix)
                )
            prior = self.result["effective"]
            check_links(self.result, self.catalog)
            if self.result["effective"] != prior:
                raise ValueError("invalidated during export")
            self.artifacts = batch
            return "HOLD reports rendered"
        await super().step(name)
        if name == "calculate":
            self.integrate()
        if name == "retrieve":
            return self.state
        if name == "cite":
            return "applicable" if self.result["effective"] else "approval missing"
        return "done"
