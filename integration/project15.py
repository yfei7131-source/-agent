"""Project-scoped workbench and read-only local tools. No outbound transport."""

import asyncio
import csv
import io
import json
import re
from collections import Counter
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, Response, RedirectResponse
from integration import board15, memory15, vision15
from integration.session import ROOT, catalog_for, check_links
from integration.npi11 import FORMS


def ids(p):
    from mfg.api import project, store

    project(p)
    return [
        r[0]
        for r in store.query(
            "SELECT id FROM items WHERE project=? AND kind='r6' ORDER BY rowid DESC LIMIT 9",
            (p,),
        )
    ]


def get(p, key):
    from mfg.api import store

    obj = store.get(p, "r6", key)
    if obj["project"] != p:
        raise HTTPException(404)
    check_links(obj, catalog_for(p))
    if any(x.get("invalidated") for x in obj["rows"]):
        raise HTTPException(409, "已有引用失效，请复验")
    return obj


def revision_key(p):
    from mfg.api import store

    latest = ids(p)
    if not latest:
        return ""
    obj = get(p, latest[0])
    markers = [
        store.query("SELECT max(rowid) FROM items WHERE project=? AND kind=?", (p, k))[
            0
        ][0]
        for k in ("r6", "memo15", "deny15", "vision15", "process15")
    ]
    return board15.digest(
        json.dumps(
            [latest[0], obj["sha256"], markers, obj["rows"]], sort_keys=True
        ).encode()
    )


def context(p, key):
    from mfg.api import store

    log = store.items(p, "memo15")
    blocked = [x["source"] for x in store.items(p, "deny15")]
    cards = memory15.cards(p, blocked)
    if not key:
        return dict(sources=cards, memory=memory15.replay(log), release=False)
    result = get(p, key)
    changes = result.get("changes15", {})
    return dict(
        id=key,
        meta=result["meta"],
        sha256=result["sha256"],
        gaps=result.get("index15", {}).get("missing", []),
        rows=[
            {
                k: r.get(k)
                for k in (
                    "id",
                    "domain",
                    "rule",
                    "status",
                    "note",
                    "locator",
                    "fix",
                    "ecn",
                    "review",
                    "value",
                    "unit",
                    "xy",
                )
            }
            for r in result["rows"]
        ],
        changes=changes,
        diff=result["diff"],
        counts=Counter(r["status"] for r in result["rows"]),
        sources=cards,
        approved=result.get("effective", 0),
        memory=memory15.replay(log),
        suggestions=memory15.suggest(result, log),
        observations=[x for x in store.items(p, "vision15") if x["report"] == key][:10],
        release=False,
    )


def design(digest, kind, params=None):
    from integration.design15 import design_summary

    return design_summary(digest, kind, params)


def agent_tool(p, tool, args):
    if args:
        raise ValueError("unexpected arguments")

    def result(msg, available=True, **data):
        return dict(
            state="SUCCESS" if available else "BLOCKED",
            reason="" if available else "missing",
            summary=msg,
            release=False,
            **data,
        )

    latest = ids(p)
    key = latest[0] if latest else ""
    ctx = context(p, key)
    if tool == "knowledge_lookup":
        return result(
            f"可定位 {len(ctx['sources'])} 条技术资料，引用与计算判据分开管理。",
            bool(ctx["sources"]),
            sources=ctx["sources"],
        )
    if not key:
        return result("请先导入登记的 PCB，完成本机联合评审。", False)
    obj = get(p, key)
    meta = dict(report=key, sha256=obj["sha256"], missing=ctx["gaps"])
    if tool == "board_review":
        index = obj.get("index15", {})
        # A stored aggregate is insufficient. Re-parse the exact public bytes and independently
        # recompute copper width, board outline closure and minimum gap on demand.
        from integration.native import parse
        from integration.joint import clearance

        registry = json.loads((ROOT / "evidence/r6/boards.json").read_bytes())
        for label in ("prior", "Sofle"):
            if registry[label]["sha256"] != obj["sha256"]:
                continue
            raw = (board15.PUBLIC / (label + ".kicad_pcb")).read_bytes()
            if board15.digest(raw) != obj["sha256"]:
                raise ValueError("wrong revision")
            board = parse(raw)
            if index:
                if any(len(board[k]) != n for k, n in index["counts"].items()):
                    raise ValueError("source index changed")
                if (
                    index["cam"]["state"] != "UNKNOWN"
                    and board15.fabrication(board, {}, True) != index["cam"]
                ):
                    raise ValueError("recheck CAM")
            value, _, loc, xy = clearance(board["tracks"], None, None)
            meta["independent"] = dict(
                min_width_mm=min(t["width"] for t in board["tracks"]),
                minimum_gap_mm=value,
                segments=loc,
                xy=xy,
                closed=board["closed"],
                scope="已知异网同面直线段。未计铺铜，缺板厂限值。",
            )
            break
        return result(
            f"核对了 {len(obj['rows'])} 项评审，逐对象明细 {len(index.get('rows', []))} 条。CAM 状态 {index.get('cam', {}).get('state', '未导入')}。未关闭风险。",
            states=ctx["counts"],
            evidence=[x for x in ctx["rows"] if x["status"] != "PASS"][:4],
            **meta,
        )
    if tool == "revision_check":
        return result(
            "复验对照 "
            + json.dumps(ctx["changes"].get("counts", {}), ensure_ascii=False)
            + "，关闭需独立签审。"
            if ctx["changes"].get("prior")
            else "无同项目早期可比版本，请补齐两版资料。",
            bool(ctx["changes"].get("prior")),
            **meta,
        )
    if tool == "npi_report":
        ready = bool(obj.get("review_ledger"))
        # Re-render from the same checked record, never return raw file bytes to the model.
        if ready:
            from integration.npi11 import workbook

            sizes = {k: len(workbook(obj, k)) for k in FORMS}
        return result(
            "已生成五份可编辑工程草案。设备、受控变更和首件记录需复核。"
            if ready
            else "请先执行联合评审。",
            ready,
            bytes=sizes if ready else {},
            **meta,
        )
    if tool == "vision_check":
        return result(
            f"本版已记录 {len(ctx['observations'])} 次图像复核，候选区域需人工确认。",
            bool(ctx["observations"]),
            **meta,
        )
    if tool in ("design_review", "process_review"):
        groups = (
            ["process"] if tool == "process_review" else ["stencil", "reflow", "wave"]
        )
        from mfg.api import store

        saved = (
            store.query(
                "SELECT body FROM items WHERE project=? AND kind='process15' AND id=?",
                (p, key),
            )
            if tool == "process_review"
            else []
        )
        parts = (
            [json.loads(saved[0][0])["result"]]
            if saved
            else [design(obj["sha256"], k) for k in groups]
        )
        return result(
            " / ".join(x["summary"] for x in parts),
            all(x["state"] not in ("BLOCKED", "INFEASIBLE", "UNKNOWN") for x in parts),
            outputs=[
                dict(state=x["state"], files=x.get("files", []), summary=x["summary"])
                for x in parts
            ],
            **meta,
        )
    raise ValueError("unknown local tool")


def mount(app, store, project):
    @app.get("/quick")
    def quick():
        return RedirectResponse("/quick.html")

    @app.get("/api/{p}/r15/public/{name}")
    def sample(p: str, name: str):
        project(p)
        if name not in ("prior", "Sofle"):
            raise HTTPException(404)
        path = board15.PUBLIC / (name + ".kicad_pcb")
        from integration.session import identify

        identify(path.read_bytes())
        return FileResponse(path, filename=path.name)

    @app.get("/api/{p}/r15/context")
    def current(p: str, key: str = ""):
        keys = ids(p)
        which = key or (keys[0] if keys else "")
        return dict(context(p, which), history=keys)

    @app.get("/api/{p}/r15/index/{key}")
    def index(p: str, key: str):
        project(p)
        return get(p, key).get("index15", {})

    @app.get("/api/{p}/r15/review/{key}.csv")
    def details(p: str, key: str):
        import csv

        data = index(p, key)
        if not data:
            raise HTTPException(404)
        out = io.StringIO()
        cols = [
            "domain",
            "rule",
            "locator",
            "xy",
            "status",
            "severity",
            "basis",
            "action",
            "value",
            "unit",
            "limit",
            "objects",
            "ref",
            "package",
            "layer",
            "side",
            "diameters",
            "volume_nL",
        ]
        w = csv.writer(out)
        w.writerow(["sha256", *cols])
        for row in data["rows"]:
            w.writerow([data["sha256"], *[row.get(k, "") for k in cols]])
        return Response(
            out.getvalue().encode("utf-8-sig"),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=objects.csv"},
        )

    @app.get("/api/{p}/r15/template/{key}/{kind}")
    def template(p: str, key: str, kind: str):
        project(p)
        r = get(p, key)
        if kind not in board15.FIELDS or not r.get("index15"):
            raise HTTPException(404)
        body = board15.template(
            {"sha256": r["sha256"], "parts": r["index15"]["anchors"]}, kind
        )
        return Response(
            body,
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={kind}.csv"},
        )

    @app.post("/api/{p}/r15/visual/{key}")
    def visual(p: str, key: str, data: dict):
        project(p)
        idx = get(p, key).get("index15")
        if not idx:
            raise HTTPException(409, "请先完成本版对象评审")
        try:
            rec = vision15.observe(data, idx)
        except (KeyError, ValueError, AttributeError, TypeError):
            raise HTTPException(422, "请核对图像尺寸、对象和带单位的测量值")
        store.put(p, "vision15", dict(rec, report=key))
        return rec

    @app.post("/api/{p}/r15/memory/{key}")
    def memory(p: str, key: str, data: dict):
        project(p)
        r = get(p, key)
        op = data.get("action")
        if op == "record":
            row = next((x for x in r["rows"] if x["id"] == data.get("row")), None)
            if not row:
                raise HTTPException(404)
            note = {
                k: memory15.protect(str(data.get(k, "")).strip())
                for k in ("cause", "fix", "retest")
            }
            record = dict(
                project=p,
                action=op,
                report=key,
                row=row["id"],
                scope=memory15.signature(row),
                board=r["meta"][::2],
                sha256=r["sha256"],
                status=row["status"],
                **note,
            )
        elif op in ("approve", "revoke"):
            prior = store.get(p, "memo15", data.get("target", ""))
            if (
                prior["action"] != "record"
                or prior["project"] != p
                or data.get("confirm") is not True
            ):
                raise HTTPException(409)
            record = dict(project=p, action=op, target=data["target"])
        else:
            raise HTTPException(422)
        return dict(id=store.put(p, "memo15", record), release=False)

    @app.post("/api/{p}/r15/withdraw")
    def withdraw(p: str, data: dict):
        project(p)
        sid = data.get("source")
        if sid not in {x["id"] for x in memory15.cards(p)}:
            raise HTTPException(404)
        store.put(p, "deny15", dict(source=sid), sid)
        return {"state": "WITHDRAWN", "release": False}

    @app.get("/api/{p}/r15/sources")
    def sources(p: str):
        project(p)
        current = context(p, "")["sources"]
        return Response(
            json.dumps(current, ensure_ascii=False),
            media_type="application/json",
            headers={"Content-Disposition": "attachment; filename=references.json"},
        )

    @app.post("/api/{p}/r15/process/{key}")
    def process(p: str, key: str, data: dict):
        from integration.design15 import design_summary

        project(p)
        r = get(p, key)
        result = design_summary(r["sha256"], "process", data, scope=[p, *r["meta"]])
        if result["state"] != "BLOCKED":
            store.put(p, "process15", dict(report=key, result=result), key)
        return result

    @app.get("/api/{p}/r15/design/{key}/{kind}")
    def candidate(p: str, key: str, kind: str):
        project(p)
        r = get(p, key)
        if kind not in ("process", "reflow", "wave", "stencil"):
            raise HTTPException(422)
        if kind == "process":
            rows = store.query(
                "SELECT body FROM items WHERE project=? AND kind='process15' AND id=?",
                (p, key),
            )
            if rows:
                return json.loads(rows[0][0])["result"]
        return design(r["sha256"], kind)

    @app.get("/api/{p}/r15/artifact/{key}/{kind}/{name}")
    def artifact(p: str, key: str, kind: str, name: str):
        rec = candidate(p, key, kind)
        for path in rec.get("files", []):
            target = (ROOT / path).resolve()
            if (
                target.name == name
                and target.is_relative_to((ROOT / "samples/r15/design").resolve())
                and target.is_file()
            ):
                return FileResponse(
                    target, filename=name, media_type="application/octet-stream"
                )
        raise HTTPException(404)
