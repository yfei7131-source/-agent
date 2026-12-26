"""Public contract checks; all model responses are offline protocol fixtures."""

import asyncio
import json
import uuid
from fractions import Fraction

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from integration import agent15, intent15
from integration.access13 import ORIGIN, register
from integration.access14 import PersonalAccess

A, B, S = ("a" * 32, "b" * 32, "c" * 32)
PATH = "/api/" + A + "/r15/agent"
HEADERS = {"Origin": ORIGIN, "X-MFG": "local"}
TEXT = "钢网厚度0.1mm，矩形开口长度0.5mm，宽度0.3mm。请计算面积比、宽厚比及理论体积。"
DIMS = {"length_mm": 0.5, "width_mm": 0.3, "thickness_mm": 0.1}
BAD = "理论体积15,000 μm³"
PROJECT_PRIVATE = "仅限本机保留的假想材料编码"
SIMULATED = "simulator-pass"


def project(p):
    if p not in (A, B):
        raise HTTPException(404)
    return {"name": PROJECT_PRIVATE}


def query(text=TEXT, mode="offline", **overrides):
    return {
        "id": uuid.uuid4().hex,
        "session": S,
        "text": text,
        "mode": mode,
        "confirm_public": mode == "deepseek",
        **overrides,
    }


def call(name="stencil_rectangle", args=None, cid="tool-id"):
    if args is None:
        args = DIMS if name == "stencil_rectangle" else {}
    raw = args if isinstance(args, str) else json.dumps(args)
    return {"id": cid, "type": "function", "function": {"name": name, "arguments": raw}}


def response(payload, value):
    calls = (
        value if isinstance(value, list) else [value] if isinstance(value, dict) else []
    )
    return httpx.Response(
        200,
        json={
            "model": payload["model"],
            "id": "fake-" + str(len(payload["messages"])),
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None if calls else value,
                        "tool_calls": calls,
                    },
                    "finish_reason": "tool_calls" if calls else "stop",
                }
            ],
            "usage": {
                "prompt_tokens": 100,
                "completion_tokens": 40,
                "total_tokens": 140,
            },
        },
    )


class Harness:
    def __init__(self, root, *fixtures, local=None, transport=None, revision=None):
        self.sent, self.read = [], []
        self.root = root
        self.fixtures = list(fixtures)

        async def handler(req):
            assert str(req.url) == "https://api.deepseek.com/chat/completions"
            payload = json.loads(req.content)
            self.sent.append(payload)
            value = self.fixtures.pop(0)
            if isinstance(value, httpx.Response):
                return value
            if isinstance(value, Exception):
                raise value
            return response(payload, value)

        def read(p, name, args):
            self.read.append((p, name, args))
            return {
                "state": "SUCCESS",
                "summary": PROJECT_PRIVATE,
                "missing": [],
                "release": False,
            }

        self.app = FastAPI()
        self.access = PersonalAccess(
            home=root, transport=httpx.MockTransport(transport or handler)
        )
        register(self.app, self.access)
        agent15.mount(
            self.app, project, local or read, revision or (lambda p: "revision-" + p)
        )

    def ready(self, cap=1000000):
        self.access.select_mode("hybrid")
        self.access.limit("deepseek", cap)
        self.access.set_key(SIMULATED)

    def client(self):
        return TestClient(self.app, base_url=ORIGIN, headers=HEADERS)


@pytest.mark.parametrize(
    "text,dimensions",
    [
        (TEXT, (0.5, 0.3, 0.1)),
        ("请算一下0.1mm钢网，开口0.5x0.3mm的体积", (0.5, 0.3, 0.1)),
        ("请计算面积比：100微米厚的钢网，开口500×300μm", (0.5, 0.3, 0.1)),
        ("请计算钢网开口 0.5×0.3×0.1 mm，面积比和体积。", (0.5, 0.3, 0.1)),
        ("钢网开口 500 μm × 300 μm，厚度 100 μm，求出理论体积。", (0.5, 0.3, 0.1)),
        ("求钢网宽0.08厘米、厚80微米、长度1毫米的面积比", (1.0, 0.8, 0.08)),
        ("钢网厚度5mil，开口长10mil，宽度15密耳，计算理论体积", (0.254, 0.381, 0.127)),
        ("钢网厚度0.1mm，开口 0.5x0.3mm，计算宽厚比（100%填充）", (0.5, 0.3, 0.1)),
        ("请计算钢网厚0.05mm，宽.1mm，长0.4mm 的体积是多少 mm³", (0.4, 0.1, 0.05)),
        (
            "请计算钢网长度 0.000001mm，厚度0.000001mm，宽度0.000001mm",
            (1e-6, 1e-6, 1e-6),
        ),
        ("请计算矩形钢网开口 1000×1000×1000 mm", (1000, 1000, 1000)),
    ],
)
def test_public_geometry(tmp_path, text, dimensions):
    h = Harness(tmp_path)
    with h.client() as c:
        out = c.post(PATH, json=query(text)).json()
    assert out["state"] == "SUCCESS" and out["cost"] == 0 and not h.sent
    assert out["release"] is False
    got = out["steps"][0]["output"]
    a, b, t = (Fraction(str(v)) for v in dimensions)
    for key, scale in (("volume_mm3", 1), ("volume_um3", 10**9), ("volume_nL", 1000)):
        assert Fraction(got[key]) == a * b * t * scale
    assert float(got["aspect_ratio"]) == pytest.approx(float(min(a, b) / t))
    assert float(got["area_ratio"]) == pytest.approx(float(a * b / (2 * (a + b) * t)))
    if dimensions == (0.5, 0.3, 0.1):
        assert [
            got[k]
            for k in (
                "area_ratio",
                "aspect_ratio",
                "volume_mm3",
                "volume_um3",
                "volume_nL",
            )
        ] == ["0.9375", "3", "0.015", "15000000", "15"]
    assert got["verified"] is True and "μm³" in out["answer"]


@pytest.mark.parametrize(
    "text",
    [
        "钢网厚度0.1mm，矩形开口长度0.5mm，宽度0.3mm。",
        "钢网厚0.1mm，开口长0.5mm宽0.3mm，不要计算面积比。",
        "先别评审当前 PCB",
        "勿生成报告",
        "不做工艺分析，检查别的项目",
        "已完成PCB检查",
        "我检查过PCB",
        "PCB检查结果合格",
        "我在检查PCB",
        "检验报告合格",
        "这个项目的NPI分析报告",
        "这块PCB评审记录",
        "分析上一个工程",
        "厚度已经改为0.2mm",
        "检查了板框",
        "上次评审了 PCB",
        "客户说要分析工艺",
        "残氧实测100ppm",
        "如果要检查 PCB 就生成报告",
        "先看走线，别检查装配",
        "请量产放行",
        "请下发钢网加工",
        "请计算异形钢网开口，长0.5mm 宽0.3mm 厚0.1mm",
        "求钢网长度1mm宽度2mm厚度0mm",
        "求钢网长度1mm宽度2mm厚度-1mm",
        "求钢网长1宽2厚0.1mm",
        "求钢网长1mm 宽2mm 厚3ppm",
        "求钢网长1mm 宽2mm 厚3mm/s",
        "求钢网长1mm宽2mm厚3mm厚0.1mm",
        "求钢网厚度0.2mm、矩形长1mm宽0.3mm，按80%填充",
        "求钢网长度1mm 宽度2mm 厚度0.0000009mm",
        "求钢网长度1mm 宽度2mm 厚度1000.1mm",
        "求钢网开口100×200μm×0.2mm",
        "求钢网开口0.5×0.3mm厚0.1mm±0.01mm",
        "请检查残氧实测80ppm",
        "请检查残氧大于100ppm，残氧小于100ppm",
        "请检查残氧不超过100",
        "请检查残氧实测100ppm，SPI面积必须小于105%",
    ],
)
def test_no_dispatch_for_facts_negation_and_invalid_units(tmp_path, text):
    h = Harness(tmp_path)
    h.ready()
    with h.client() as c:
        r = c.post(PATH, json=query(text, "deepseek")).json()
    assert r["state"] in ("CLARIFY", "BLOCKED") and not r["steps"]
    assert h.access.ledger.requests() == [] and not h.read and not h.sent


@pytest.mark.parametrize(
    "text,operator,goal,measured,status",
    [
        ("请检查残氧实测100ppm，残氧不得超过100ppm", "≤", 100, 100, "WITHIN"),
        ("请检查残氧实测100ppm，残氧必须小于100ppm", "<", 100, 100, "OUTSIDE"),
        ("请检查残氧实测100ppm，残氧不得低于0.01%", "≥", 100, 100, "WITHIN"),
        ("请检查残氧目标90ppm，实测100ppm", "=", 90, 100, "OUTSIDE"),
        ("请检查残氧下限80ppm", "≥", 80, None, "NO_OBSERVATION"),
    ],
)
def test_strict_roles(tmp_path, text, operator, goal, measured, status):
    h = Harness(tmp_path)
    with h.client() as c:
        r = c.post(PATH, json=query(text)).json()
    assert r["state"] == "SUCCESS"
    row = r["steps"][0]["output"]["rows"][0]
    assert [row[k] for k in ("op", "limit", "observation", "state")] == [
        operator,
        goal,
        measured,
        status,
    ]


def test_independent_check_catches_factor_1000(tmp_path, monkeypatch):
    h = Harness(tmp_path)
    old = intent15.rectangle
    monkeypatch.setattr(
        intent15, "rectangle", lambda dims: {**old(dims), "volume_um3": "15000"}
    )
    with h.client() as c:
        out = c.post(PATH, json=query()).json()
    assert out["state"] == "BLOCKED" and not out["steps"]


def test_model_auto_and_no_math_override(tmp_path):
    h = Harness(tmp_path, call(), BAD, BAD)
    h.ready()
    with h.client() as c:
        out = c.post(PATH, json=query(TEXT, "deepseek")).json()
        assert out["state"] == "SUCCESS" and out["model_text_withheld"]
        assert "15000000 μm³" in out["answer"] and BAD not in str(out)
        assert len(out["rounds"]) == 2 and out["cost"] == sum(
            r["cost_micro"] for r in out["rounds"]
        )
        assert all(x["tool_choice"] == "auto" and len(x["tools"]) >= 9 for x in h.sent)
        msg = h.sent[1]["messages"][-1]
        assert msg["role"] == "tool" and json.loads(msg["content"])["volume_nL"] == "15"
        no_call = c.post(PATH, json=query(TEXT, "deepseek")).json()
        assert no_call["state"] == "BLOCKED" and BAD not in str(no_call)
        assert h.access.ledger.summary()["reserved"] == 0


def test_plan_repair_and_private_project_results(tmp_path):
    h = Harness(
        tmp_path,
        call("propose_plan", {"order": ["process_review", "npi_report"]}, "p"),
        call("npi_report", cid="r"),
        call("process_review", cid="c"),
        call("npi_report", cid="d"),
        "请查看本地文档。",
    )
    h.ready()
    q = query("请分析工艺并生成 NPI 报告", "deepseek")
    with h.client() as c:
        out = c.post(PATH, json=q).json()
        assert c.post(PATH, json=q).json() == out
        assert c.get(PATH + "/" + S).json()["turns"] == [out]
        assert c.get(PATH.replace(A, B) + "/" + S).json()["turns"] == []
        assert c.get(PATH).json()["sessions"][0]["id"] == q["id"]
    assert out["state"] == "SUCCESS" and out["planner"] == "model"
    assert [x["state"] for x in out["steps"]] == [
        "SUCCESS",
        "INVALID",
        "SUCCESS",
        "SUCCESS",
    ]
    assert json.loads(h.sent[2]["messages"][-1]["content"])["requires"] == [
        "process_review"
    ]
    assert h.read == [(A, "process_review", {}), (A, "npi_report", {})]
    assert PROJECT_PRIVATE in out["answer"]
    raw = json.dumps(h.sent, ensure_ascii=False)
    assert not any(
        secret in raw for secret in (A, PROJECT_PRIVATE, S, SIMULATED, q["id"])
    )
    assert len(h.sent) == 5


def test_corrected_dimensions_and_multi_call(tmp_path):
    h = Harness(
        tmp_path,
        call(args={**DIMS, "width_mm": 0.5}, cid="bad"),
        [call(cid="correct"), call("npi_report", cid="report")],
        "请查看工程假设。",
    )
    h.ready()
    with h.client() as c:
        out = c.post(PATH, json=query(TEXT + "请生成报告。", "deepseek")).json()
    assert out["state"] == "SUCCESS"
    assert [x["state"] for x in out["steps"]] == ["INVALID", "SUCCESS", "SUCCESS"]
    assert json.loads(h.sent[1]["messages"][-1]["content"])["state"] == "INVALID"
    assert len(h.read) == 1 and len(h.sent) == 3


@pytest.mark.parametrize(
    "unsafe",
    [
        call("unknown"),
        call("board_review"),
        call("manufacturing_release"),
        call(args={**DIMS, "project": B}),
        call(args={**DIMS, "length_mm": True}),
        call(args={**DIMS, "thickness_mm": 0}),
        call(args={**DIMS, "width_mm": "0.3"}),
        call(args='{"width_mm":1,"width_mm":0.3,"thickness_mm":0.1,"length_mm":0.5}'),
        call(args='{"width_mm":NaN,"thickness_mm":0.1,"length_mm":0.5}'),
        [call(), call()],
        [call(), call("process_review", cid="bad")],
        call("propose_plan", {"order": ["npi_report"]}),
        call(cid="unsafe\nid"),
    ],
)
def test_batch_permissions(tmp_path, unsafe):
    h = Harness(tmp_path, unsafe)
    h.ready()
    with h.client() as c:
        out = c.post(PATH, json=query(TEXT, "deepseek")).json()
    assert (
        out["state"] == "BLOCKED"
        and not out["steps"]
        and not h.read
        and len(h.sent) == 1
    )


def test_confidential_input_and_forged_origin(tmp_path):
    h = Harness(tmp_path)
    h.ready()
    with h.client() as c:
        q = query(TEXT, "deepseek")
        assert (
            c.post(
                PATH, json=q, headers={"Origin": "https://invalid.example"}
            ).status_code
            == 403
        )
        assert c.post(PATH, json={**q, "confirm_public": False}).status_code == 403
        assert c.post(PATH, json={**q, "project": B}).status_code == 422
        assert c.post(PATH.replace(A, "d" * 32), json=q).status_code == 404
        for text in (
            "API Key: sensitive",
            "sk-" + "dummy" * 3,
            " (kicad_pcb ",
            SIMULATED,
            " C:\\工程资料\\private.txt",
            "password: dummy",
        ):
            res = c.post(PATH, json={**q, "text": text})
            assert res.status_code == 422 and text not in res.text
        assert c.get(PATH).json()["sessions"] == []
    assert h.sent == []


def test_chat_history_is_local_and_scoped(tmp_path):
    h = Harness(tmp_path, "这是公开答复", "这是后续答复", "另一个项目")
    h.ready()
    with h.client() as c:
        assert (
            c.post(PATH, json=query("什么是回流焊？", "deepseek")).json()["state"]
            == "SUCCESS"
        )
        c.post(PATH, json=query("请生成 NPI 报告"))
        c.post(PATH, json=query("请接着讲。", "deepseek"))
        c.post(PATH.replace(A, B), json=query("您好。", "deepseek"))
    assert [m["role"] for m in h.sent[1]["messages"]] == [
        "system",
        "user",
        "assistant",
        "user",
    ]
    assert len(h.sent[2]["messages"]) == 2 and "tools" not in h.sent[1]
    assert PROJECT_PRIVATE not in json.dumps(h.sent, ensure_ascii=False)


def test_partial_clarification_restart_and_correction(tmp_path):
    h = Harness(tmp_path)
    q = query("请计算钢网的开口长0.5mm、宽0.3mm的体积")
    with h.client() as c:
        assert c.post(PATH, json=q).json()["state"] == "CLARIFY"
    with Harness(tmp_path).client() as c:
        assert (
            c.post(PATH.replace(A, B), json=query("厚度0.1mm", resume=q["id"])).json()[
                "state"
            ]
            == "BLOCKED"
        )
        out = c.post(PATH, json=query("厚度0.1mm", resume=q["id"])).json()
        assert out["state"] == "SUCCESS" and out["slots"] == DIMS
        revised = c.post(PATH, json=query("厚度改为0.2mm，其余不变")).json()
        assert revised["slots"]["thickness_mm"] == 0.2
        assert revised["steps"][0]["output"]["volume_nL"] == "30"
        assert len(c.get(PATH + "/" + S).json()["turns"]) == 3


def test_mid_job_revision_change(tmp_path):
    rev = ["one"]

    def read(p, name, args):
        rev.append("two")
        return {"state": "SUCCESS", "summary": "stale", "release": False}

    h = Harness(tmp_path, local=read, revision=lambda p: rev[-1])
    with h.client() as c:
        out = c.post(PATH, json=query("请检查PCB并生成报告")).json()
    assert out["state"] == "INTERRUPTED" and len(rev) == 2 and "stale" not in str(out)


def test_budget_and_invalidation(tmp_path):
    h = Harness(tmp_path, httpx.Response(401, json={"error": SIMULATED}))
    assert h.access.ledger.summary()["available"] == 0
    h.ready(1)
    with h.client() as c:
        assert c.post(PATH, json=query(TEXT, "deepseek")).json()["state"] == "BLOCKED"
        assert h.sent == []
        h.access.limit("deepseek", 100000)
        bad = c.post(PATH, json=query(TEXT, "deepseek")).json()
        assert (
            bad["state"] == "BLOCKED"
            and SIMULATED not in str(bad)
            and "失效" in bad["answer"]
        )
        h.access.set_key("")
        assert c.post(PATH, json=query(TEXT, "deepseek")).json()["state"] == "BLOCKED"
        assert len(h.sent) == 1 and h.access.ledger.summary()["committed"] == 0
        h.access.set_key("simulated-new")
        assert h.access.vault.state()["configured"]
        assert h.access.vault.state()["tail"] == "…-new"
    assert Harness(tmp_path / "another-account").access.state() == "NO_KEY"


def test_disconnect_resume_after_reconciliation(tmp_path):
    h = Harness(tmp_path, call("process_review"), httpx.ReadTimeout("synthetic"))
    h.ready()
    q = query("请分析工艺并生成 NPI 报告", "deepseek")
    with h.client() as c:
        out = c.post(PATH, json=q).json()
        assert out["state"] == "INTERRUPTED" and h.access.state() == "PENDING"
        assert h.access.ledger.summary()["reserved"] > 0
        assert c.post(PATH, json=q).json() == out and len(h.sent) == 2
        attempt = h.access.unresolved()[0]["attempt"]
    other = Harness(tmp_path, call("npi_report"), "请核实来源。")
    other.ready()
    with other.client() as c:
        url = "/api/" + A + "/r15/reconcile"
        data = {"attempt": attempt, "actual_micro": 120, "confirm": True}
        assert c.post(url, json={**data, "confirm": False}).status_code == 403
        assert c.post(url, json=data).json()["state"] == "settled"
        assert c.post(url, json=data).status_code == 409
        r = c.post(PATH, json=query("继续", "deepseek", resume=q["id"])).json()
        assert r["state"] == "SUCCESS" and r["steps"][0]["reused"]
    assert h.read + other.read == [(A, "process_review", {}), (A, "npi_report", {})]
    assert other.access.ledger.summary()["reserved"] == 0


def test_cancel_in_flight_and_before_enqueue(tmp_path):
    async def scenario():
        entered, seen = asyncio.Event(), []

        async def handler(req):
            seen.append("request")
            entered.set()
            await asyncio.sleep(10)
            return response(json.loads(req.content), call("npi_report"))

        h = Harness(tmp_path, transport=handler)
        h.ready()
        q = query("请生成 NPI 报告", "deepseek")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=h.app), base_url=ORIGIN, headers=HEADERS
        ) as c:
            url = PATH + "/" + S + "/cancel"
            future = asyncio.create_task(c.post(PATH, json=q))
            await asyncio.wait_for(entered.wait(), 3)
            assert (await c.get(PATH + "/" + S)).json()["turns"][0][
                "state"
            ] == "RUNNING"
            assert (await c.post(url, json={"id": q["id"]})).json()["cancelled"]
            result = (await future).json()
            assert result["state"] == "CANCELLED"
            q = query("请生成 NPI 报告")
            assert (await c.post(url, json={"id": q["id"]})).json()["cancelled"]
            assert (await c.post(PATH, json=q)).json()["state"] == "CANCELLED"
        assert len(h.access.unresolved()) == 1 and seen == ["request"] and not h.read

    asyncio.run(scenario())


def test_timeout_and_stale_job_restart(tmp_path, monkeypatch):
    async def handler(req):
        await asyncio.sleep(5)

    monkeypatch.setattr(agent15, "TIMEOUT", 0.05)
    h = Harness(tmp_path, transport=handler)
    h.ready()
    with h.client() as c:
        r = c.post(PATH, json=query(TEXT, "deepseek")).json()
        assert r["state"] == "INTERRUPTED" and h.access.state() == "PENDING"
    j = agent15.Journal(tmp_path)
    t = agent15.turn(S, uuid.uuid4().hex, TEXT, "deepseek")
    j.save(A, t)
    h2 = Harness(tmp_path)
    assert h2.access.state() == "PENDING"
    with h2.client() as c:
        assert c.get(PATH + "/" + S).json()["turns"][-1]["state"] == "INTERRUPTED"
    assert h2.sent == []


@pytest.mark.parametrize(
    "chosen",
    [
        ["board_review", "vision_check", "npi_report"],
        ["process_review", "knowledge_lookup", "npi_report"],
    ],
)
def test_same_open_intent_allows_distinct_model_plans(tmp_path, chosen):
    h = Harness(
        tmp_path,
        call("propose_plan", {"order": chosen}, "plan"),
        *[call(key, cid="cid-" + str(i)) for i, key in enumerate(chosen)],
        "请先看风险项。",
    )
    h.ready()
    q = query("请全面评审当前工程的主要风险并生成报告", "deepseek")
    with h.client() as c:
        out = c.post(PATH, json=q).json()
    assert out["planner"] == "model" and out["state"] == "SUCCESS"
    assert [name for _, name, _ in h.read] == chosen
    assert all(x["tool_choice"] == "auto" for x in h.sent)


def test_multiple_intents_explicit_exclusion(tmp_path):
    h = Harness(tmp_path)
    with h.client() as c:
        answer = c.post(PATH, json=query("不要检查PCB，只分析工艺")).json()
    assert answer["state"] == "SUCCESS" and answer["excluded"] == ["board_review"]
    assert h.read == [(A, "process_review", {})]


def test_recovery_of_public_partial_dimensions(tmp_path):
    h = Harness(tmp_path, call(), "请参考工具核算。")
    h.ready()
    with h.client() as c:
        partial = query("请计算钢网长500μm、宽300μm的开口体积。", "deepseek")
        assert c.post(PATH, json=partial).json()["state"] == "CLARIFY" and not h.sent
        q = query("厚度100μm", "deepseek", resume=partial["id"])
        out = c.post(PATH, json=q).json()
    assert out["state"] == "SUCCESS" and "15000000 μm³" in out["answer"]
    assert "width_mm" in h.sent[0]["messages"][-1]["content"]


def test_legacy_without_dimensions_cannot_claim_tool_result(tmp_path):
    h = Harness(tmp_path)
    h.ready()
    out = asyncio.run(h.access.conversation(TEXT))
    assert out["state"] == "BLOCKED" and not h.sent
    out = asyncio.run(h.access.conversation("不要计算钢网", DIMS))
    assert out["state"] == "BLOCKED" and not h.sent


def test_unknown_request_after_abnormal_shutdown_blocks_reuse(tmp_path):
    h = Harness(tmp_path)
    h.ready()
    token = "a-" + "0" * 16
    h.access.ledger.reserve(
        token, "conversation", "deepseek", "deepseek-flash", "peak", 200
    )
    h2 = Harness(tmp_path)
    h2.ready()
    with h2.client() as c:
        assert c.post(PATH, json=query(TEXT, "deepseek")).json()["state"] == "BLOCKED"
        assert h2.access.view()["pending"][0]["attempt"] == token
        r = c.post(
            "/api/" + A + "/r15/reconcile",
            json={"attempt": token, "actual_micro": 210, "confirm": True},
        )
        assert r.json()["state"] == "overrun" and h2.access.state() == "OVERRUN"
        assert c.post(PATH, json=query(TEXT, "deepseek")).json()["state"] == "BLOCKED"
    assert not h2.sent


def test_unavailable_tools_do_not_get_certified(tmp_path):
    def missing(p, name, args):
        return {
            "state": "BLOCKED",
            "reason": "missing",
            "release": False,
            "missing": [PROJECT_PRIVATE],
        }

    h = Harness(tmp_path, call("process_review"), "已确认结果。", local=missing)
    h.ready()
    with h.client() as c:
        out = c.post(PATH, json=query("请检查当前工艺", "deepseek")).json()
    assert out["state"] == "BLOCKED" and "已确认" not in out["answer"]
    assert json.loads(h.sent[-1]["messages"][-1]["content"]) == {"state": "BLOCKED"}


def test_no_more_requests_after_second_round_budget_insufficient(tmp_path):
    h = Harness(tmp_path, call())
    h.ready()
    payload = {
        "messages": [
            {"role": "system", "content": agent15.SYSTEM},
            {"role": "user", "content": TEXT},
        ],
        "tools": agent15.catalog(),
        "max_tokens": 768,
    }
    _, cost = h.access._check_bounds(h.access.model(), payload)
    h.access.limit("deepseek", cost)
    with h.client() as c:
        out = c.post(PATH, json=query(TEXT, "deepseek")).json()
    assert out["state"] == "BLOCKED" and len(h.sent) == 1
    assert out["rounds"][-1]["state"] == "BLOCKED_BUDGET"
    assert out["steps"][0]["output"]["volume_mm3"] == "0.015"


def test_user_ledger_isolation(monkeypatch, tmp_path):
    roots = [tmp_path / "人员 甲", tmp_path / "人员 乙"]
    for root in roots:
        monkeypatch.setenv("OMEGA_DATA", str(root))
        access = PersonalAccess()
        assert access.home.parent == root and "R15" in access.round_id
        assert not access.ledger.summary()["available"] and access.state() == "NO_KEY"
        access.limit("deepseek", 100000)
        access.set_key(SIMULATED)
        assert SIMULATED.encode() not in access.ledger.db.read_bytes()
