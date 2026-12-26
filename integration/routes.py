"""Protected by the R2 origin, size and local-header middleware."""

import asyncio
import csv
import hashlib
import json
from typing import Literal

from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from integration.agent import Controller, Local, intent_plan, plan
from integration.assistant14 import register_assistant
from integration.strategy14 import propose
from integration.experience14 import prior_attention
from integration.dialog11 import ProjectDialog
from integration.joint import Joint
from integration.observations import bound
from integration.planner import interpret
from integration.session import Session, catalog_for, check_links, payload


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    instruction: str = Field(min_length=1, max_length=240)


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    row: str = Field(min_length=1, max_length=160)
    note: str = Field(min_length=1, max_length=500)


def register(app: FastAPI, store, project, worker, lock: asyncio.Lock):
    active: dict[str, asyncio.Event] = {}
    dialog = ProjectDialog()

    def summaries(p):
        project(p)
        items = store.query(
            """SELECT id,json_extract(body,'$.meta') FROM items
                WHERE project=? AND kind='r6' ORDER BY rowid DESC""",
            (p,),
        )
        return [{"id": i, "meta": json.loads(meta)} for i, meta in items]

    def load(p, key):
        project(p)
        result = store.get(p, "r6", key)
        was = result["effective"], result["candidates"]
        check_links(result, catalog_for(p))
        if was != (result["effective"], result["candidates"]):
            store.query(
                "UPDATE items SET body=? WHERE project=? AND kind='r6' AND id=?",
                (json.dumps(result, ensure_ascii=False), p, key),
            )
        return result

    register_assistant(app, project, load)

    @app.post("/api/{p}/r11/dialog")
    async def follow_up(p: str, body: PlanRequest):
        project(p)
        return dialog.preview(p, body.instruction)

    @app.post("/api/{p}/r11/dialog/clear")
    async def clear_dialog(p: str):
        project(p)
        return dialog.clear(p)

    @app.post("/api/{p}/r8/plan")
    async def preview(p: str, body: PlanRequest):
        project(p)
        return interpret(body.instruction)

    @app.get("/api/{p}/r11/{key}/{kind}")
    async def npi(
        p: str, key: str, kind: Literal["PFMEA", "SOP", "Control", "FAI", "8D"]
    ):
        from integration.npi11 import workbook

        result = load(p, key)
        if not result.get("review_ledger") or any(
            x.get("invalidated") for x in result["rows"]
        ):
            raise HTTPException(409, "请重新执行联合评审")
        data = await asyncio.to_thread(workbook, result, kind)
        fresh = load(p, key)
        if fresh["rows"] != result["rows"] or fresh["effective"] != result["effective"]:
            raise HTTPException(409, "评审发生改变，请刷新")
        return Response(
            data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="{kind}-{result["sha256"][:12]}.xlsx"',
                "Cache-Control": "no-store",
            },
        )

    @app.get("/api/{p}/r6")
    async def history(p: str):
        return summaries(p)

    @app.post("/api/{p}/r6")
    async def run(
        p: str,
        file: UploadFile,
        use_model: bool = False,
        fixture: bool = Form(False),
        detailed: bool = Form(False),
        published_cam: bool = Form(False),
        attachments: list[UploadFile] | None = None,
        adaptive: bool = Form(False),
        expected_digest: str = Form("", max_length=64),
        instruction: str = Form("", max_length=240),
    ):
        project(p)
        if p in active:
            raise HTTPException(409, "本项目已有评审")
        source = await file.read(8_000_001)
        if len(source) > 8_000_000 or not (file.filename or "").lower().endswith(
            ".kicad_pcb"
        ):
            raise HTTPException(422, "只接受登记的 KiCad 原件")
        if expected_digest and hashlib.sha256(source).hexdigest() != expected_digest:
            raise HTTPException(409, "计划与文件不符，请重新选择原件")
        files15 = {}
        for item in attachments or []:
            if not detailed or not item.filename or item.filename in files15 or len(files15) >= 7:
                raise HTTPException(422, "文件清单重复或超限")
            files15[item.filename] = await item.read()
        if detailed and not instruction:
            raise HTTPException(422, "请指定联合评审范围")
        engine = Local.configured() if use_model else None
        if use_model and not engine:
            raise HTTPException(409, "未启用获准本机端点，请选离线")
        try:
            if instruction and not engine:
                workflow = interpret(instruction)
                if workflow["action"] != "plan":
                    raise HTTPException(422, " / ".join(workflow["questions"]))
            cls = Joint if instruction else Session
            session = cls(p, source, catalog=catalog_for(p), worker=worker)
            if instruction:
                session.plan = None if engine else workflow
                session.packet = bound(
                    [p, *session.meta], hashlib.sha256(source).hexdigest(), fixture
                )
            elif fixture:
                raise ValueError("fixture needs a scoped task")
        except (ValueError, OSError, TypeError, RecursionError) as exc:
            raise HTTPException(
                422, "请核对指令、原件摘要和观测范围。合成数据仅限 control 标尺。"
            ) from exc
        if p in active:
            raise HTTPException(409, "本项目已有评审")
        stop = active[p] = asyncio.Event()

        async def events():
            try:
                async with lock:
                    prior = next(
                        (
                            x
                            for x in summaries(p)
                            if x["meta"][::2] == session.meta[::2]
                        ),
                        None,
                    )
                    if prior:
                        session.previous = load(p, prior["id"])
                    decisions = []
                    def choose(plan, history):
                        snapshot = propose(plan, history)
                        decisions.append(snapshot)
                        return snapshot["order"][0]

                    ctl = Controller(
                        p,
                        session.step,
                        structured=bool(instruction),
                        schedule=choose if adaptive and instruction and not engine else None,
                        semantic_sink=lambda plan: setattr(session, "plan", plan),
                    )
                    stream = (
                        intent_plan(ctl, p, engine, stop, instruction)
                        if instruction
                        else plan(ctl, p, engine, stop)
                    )
                    async for event in stream:
                        if event["state"] == "complete" and not stop.is_set():
                            if instruction and prior:
                                prior_result = load(p, prior["id"])
                                session.result["priorAttention"] = prior_attention(
                                    session.result, prior_result
                                )
                                session.result["priorKey"] = prior["id"]
                            if decisions:
                                session.result["scheduling"] = decisions
                            if detailed:
                                from integration import board15, memory15
                                idx = await asyncio.to_thread(board15.inspect, session.board, files15, published_cam)
                                idx["anchors"] = session.board["parts"]
                                session.result["index15"] = idx
                                peers = [x for x in summaries(p) if x["meta"][::2] == session.meta[::2]][:8]
                                session.result["changes15"] = dict(
                                    memory15.history(session.result, [load(p,x["id"]) for x in peers]),
                                    prior=[x["id"] for x in peers])
                            if not stop.is_set():
                                event["id"] = store.put(p, "r6", session.result)
                            else:
                                event["state"]="cancelled"
                        yield json.dumps(event) + "\n"
            except (HTTPException, ValueError, KeyError, OSError, csv.Error):
                yield json.dumps({"state": "failed", "release": False}) + "\n"
            finally:
                stop.set()
                active.pop(p, None)

        return StreamingResponse(events(), media_type="application/x-ndjson")

    @app.post("/api/{p}/r6/stop")
    async def cancel(p: str):
        project(p)
        dialog.clear(p)
        if p in active:
            active[p].set()
        return {"stopped": p in active}

    @app.get("/api/{p}/r6/{key}")
    async def detail(p: str, key: str):
        result = load(p, key)
        from integration.review12 import reading

        return {
            **{k: v for k, v in result.items() if k != "signature"},
            "reading": reading(result, catalog_for(p)),
        }

    @app.post("/api/{p}/r6/{key}/note")
    async def annotate(p: str, key: str, body: Note):
        result = load(p, key)
        for row in result["rows"]:
            if row["id"] == body.row:
                row["review"] = body.note
                store.query(
                    "UPDATE items SET body=? WHERE project=? AND kind='r6' AND id=?",
                    (json.dumps(result, ensure_ascii=False), p, key),
                )
                return {"release": False}
        raise HTTPException(404, "缺少评审行")

    @app.get("/api/{p}/r6/{key}/{kind}")
    async def download(p: str, key: str, kind: Literal["xlsx", "docx", "csv", "md"]):
        result = load(p, key)
        if any(row.get("invalidated") for row in result["rows"]):
            raise HTTPException(409, "引用失效，须重新评审")
        data = await worker("export", [payload(result), kind])
        if result["effective"] and load(p, key)["effective"] != result["effective"]:
            raise HTTPException(409, "引用失效，请重新查看")
        return Response(
            data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f'attachment; filename="R6-{key[:8]}.{kind}"'
            },
        )
