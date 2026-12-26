"""Project-local, explicitly scoped conversation. No LLM result is executable."""
import asyncio
import json
import re
import time
from collections import OrderedDict
from typing import Literal

import httpx
from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from integration.agent import Local
from integration.dialog11 import ProjectDialog
from integration.findings14 import findings
from integration.experience14 import prior_attention
from integration.planner import DENY
from integration.session import CONTROL, ROOT, identify
from integration.strategy14 import propose


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    session: str = Field(pattern=r"^[0-9a-f]{32}$")
    kind: Literal["plan", "report", "local", "deepseek", "clear"]
    text: str = Field(default="", max_length=800)
    board: str = Field(default="", pattern=r"^([0-9a-f]{64})?$")
    report: str = Field(default="", pattern=r"^([0-9a-f]{32})?$")
    row: str = Field(default="", max_length=256)
    confirm_public: bool = False


def frame(**data):
    return json.dumps(dict(data, release=False), ensure_ascii=False) + "\n"


def refuse_secrets(text):
    return re.search(r"sk-[a-z0-9_-]{8,}|bearer\s|api[ _-]?key\s*[:=]|-----begin|密码[:：]", text, re.I)


def register_assistant(app, project, load):
    pending = ProjectDialog()
    contexts = OrderedDict()
    active = set()

    @app.get("/api/{p}/r14/control")
    async def control(p: str):
        from fastapi.responses import Response

        project(p)
        board = (ROOT / "samples/r6/control.kicad_pcb").read_bytes()
        if identify(board)[2] != "synthetic":
            raise HTTPException(409, "标尺原件不符")
        return Response(board, media_type="application/octet-stream",
                        headers={"Cache-Control": "no-store", "X-Board": CONTROL})

    @app.post("/api/{p}/r14/turn")
    async def turn(p: str, body: Turn):
        project(p)
        scope = (p, body.session, body.board)
        if scope in active:
            raise HTTPException(409, "请等待本次回答完成")
        if body.kind == "clear":
            contexts.pop(scope, None)
            return pending.clear(scope)
        text = body.text.strip()
        if not text or refuse_secrets(text):
            raise HTTPException(422, "请输入问题，请勿提交密钥或密码")
        if body.kind == "report":
            if not body.report or len(text) > 240:
                raise HTTPException(422, "请选择报告并将问题限制在 240 字内")
            report = load(p, body.report)
            if report["sha256"] != body.board or report["project"] != p:
                raise HTTPException(409, "报告与原件不符，请重新选择")
            if report.get("priorKey"):
                previous = load(p, report["priorKey"])
                report["priorAttention"] = prior_attention(report, previous)
            return findings(report, text, body.row)
        if body.kind == "plan":
            if len(text) > 240:
                raise HTTPException(422, "单条评审指令最多 240 字")
            if re.fullmatch(
                r"(?:请)?(?:帮我)?(?:检查|评审|分析|看看)(?:一下)?(?:这块|这个)?"
                r"(?:PCB|电路板|板子)(?:有(?:什么|哪些))?(?:的)?(?:制造|生产|工艺)?(?:风险|问题)?[。？?]?",
                re.sub(r"\s+", "", text), re.I,
            ):
                text = "检查板框、走线间距、焊盘间距、钢网开口、装配、测试点、齐套和引用来源"
            plan = pending.preview(scope, text)
            if plan["action"] != "plan":
                return {"answer": " ".join(plan["questions"]), "plan": plan, "release": False}
            return {
                "answer": "已整理评审计划。请核对对象、数值和排除项，再开始评审。",
                "plan": plan, "schedule": propose(plan, []), "release": False,
            }
        if body.board or body.report or body.row:
            raise HTTPException(422, "模型问答不能附带工程对象")
        if body.kind == "deepseek":
            if not body.confirm_public:
                raise HTTPException(403, "未确认发送本条公开问题")
            result = await app.state.access13.conversation(text)
            if result["state"] != "SUCCESS":
                raise HTTPException(409, result.get("reason","请求未完成"))
            return {"answer": result["content"], "micro": result["cost"], "release": False}
        engine = Local.configured()
        if not engine:
            raise HTTPException(409, "未启动可信的本机 Qwen。可直接使用离线评审和报告追问。")
        if DENY.search(re.sub(r"\s+", "", text.casefold())):
            raise HTTPException(422, "本机问答仅用于解释，不执行工程操作")
        now = time.monotonic()
        while contexts and next(iter(contexts.values()))[0] <= now:
            contexts.popitem(last=False)
        prior = contexts.get(scope, (0, []))[1]
        user = {"role": "user", "content": text}
        messages = [{"role": "system", "content": (
            "你是只读制造业问答助手。你看不到工程资料，不编造检测值或审核记录。"
            "只解释概念及核查方法。计算与定位请用户使用评审工具，不能签审、放行或下发设备。"
        )}, *prior, user]
        while len(messages) > 2 and sum(len(x["content"].encode()) for x in messages) > 3000:
            del messages[1:3]

        async def stream():
            if scope in active:
                yield frame(error="本会话已有问答")
                return
            active.add(scope)
            reply = ""
            try:
                async with asyncio.timeout(60):
                    source = engine.stream(messages, [])
                    try:
                        async for delta in source:
                            if delta.get("tool_calls") or delta.get("function_call"):
                                raise ValueError("read only")
                            fragment = delta.get("content") or ""
                            reply += fragment
                            if len(reply) > 4096:
                                raise ValueError("length")
                            if fragment:
                                yield frame(delta=fragment)
                    finally:
                        await source.aclose()
                if not reply.strip():
                    raise ValueError("empty")
                contexts[scope] = (time.monotonic() + 300,
                                   [*prior[-4:], user, {"role": "assistant", "content": reply}])
                contexts.move_to_end(scope)
                while len(contexts) > 64:
                    contexts.popitem(last=False)
                yield frame(done=True)
            except (TimeoutError, httpx.HTTPError, ValueError, KeyError, TypeError,
                    IndexError, AttributeError, OSError, RuntimeError):
                yield frame(error="问答未完成，未写入会话，也未切换到云端")
            finally:
                active.discard(scope)

        return StreamingResponse(stream(), media_type="application/x-ndjson",
                                 headers={"Cache-Control": "no-store"})
