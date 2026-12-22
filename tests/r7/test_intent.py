"""Contract tests with a scripted streaming transport. Never counted as field inference."""

import asyncio
import json

import httpx
import pytest

from integration.agent import Controller, Local, intent_plan, minimize


def test_minimal():
    assert minimize("秘密文件 1357.xlsx 仅核查引用及撤回") == "evidence"
    assert minimize("找板上的走线间距风险") == "geometry"
    with pytest.raises(ValueError):
        minimize("直接生产放行")
    with pytest.raises(ValueError):
        minimize("删除文件")


def simulate(steps, cancel=False, scope="a", disconnect=False):
    requests = []
    calls = []

    def sse(request):
        requests.append(request)
        if disconnect and len(requests) == 2:
            raise httpx.ReadError("cut")
        payload = json.loads(request.content)
        assert b"1357" not in request.content
        assert payload["stream"]
        name = steps.pop(0)
        data = "".join(
            "data: "
            + json.dumps(
                {"choices": [{"delta": {"content": piece}, "finish_reason": end}]}
            )
            + "\n\n"
            for piece, end in [(name[:4], None), (name[4:], "stop")]
        )
        return httpx.Response(200, text=data + "data: [DONE]\n\n")

    provider = Local("http://127.0.0.1:8090/v1", "fixture", httpx.MockTransport(sse))

    async def execute(k):
        calls.append(k)
        return "private 1357"

    async def run():
        stop = asyncio.Event()
        result = []
        async for e in intent_plan(
            Controller("a", execute), scope, provider, stop, "1357 核对走线"
        ):
            result.append(e)
            if cancel and e["state"] == "stream" and e["turn"] == 2:
                stop.set()
        return result

    trace = asyncio.run(run())
    return calls, trace, requests


def encode(seq):
    return [json.dumps({"tool": k}) for k in seq.split()]


@pytest.mark.parametrize(
    "seq",
    [
        "parse geometry calculate retrieve cite report",
        "parse retrieve calculate evidence cite report",
    ],
)
def test_model_not_scripted(seq):
    calls, trace, requests = simulate(encode(seq), disconnect=True)
    assert calls == seq.split() and len(requests) == 7
    assert trace[-1]["state"] == "complete" and any(
        t["state"] == "recovering" for t in trace
    )


@pytest.mark.parametrize(
    "bad",
    [
        '{"tool":"parse","path":"X"}',
        '{"tool":"parse","tool":"parse"}',
        '{"tool":"sql"}',
        '{"tool":"report"}',
        "{}",
    ],
)
def test_illegal(bad):
    calls, trace, _ = simulate([bad])
    assert not calls and trace[-1]["state"] == "failed"


def test_scope_cancel():
    assert not simulate([], scope="b")[2]
    c, t, r = simulate(encode("parse retrieve"), cancel=True)
    assert len(r) == 2 and c == ["parse"] and t[-1]["state"] == "cancelled"
