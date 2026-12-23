import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from integration.billing import BLOCK, Book, Controller, plan, quote
from integration.providers import MODELS, Vault


@pytest.fixture
def book(tmp_path):
    return Book.open_fixture(tmp_path / "isolated")


def reserve(b, n=1, p="deepseek", rid="a"):
    try:
        b.reserve(rid, p, n, "snapshot", int(time.time()) + 50)
        return True
    except BLOCK:
        return False


def test_limit_restart_no_borrow(book):
    assert reserve(book, 10_000_000)
    b = Book(book.home)
    assert not reserve(b, 1, rid="b")
    assert reserve(b, 10_000_000, "qwen", "b")
    assert not reserve(b, 1, "qwen", "c")
    assert not reserve(b, 1, rid="a")
    assert b.summary()["all"]["pending"] == 20_000_000


def test_shared(book):
    book.lower("all", 3)
    with ThreadPoolExecutor(6) as pool:
        assert (
            sum(
                pool.map(
                    lambda i: reserve(
                        Book(book.home), p=("qwen", "deepseek")[i % 2], rid=str(i)
                    ),
                    range(10),
                )
            )
            == 3
        )
    assert book.summary()["all"]["available"] == 0


def test_pending_late(book):
    assert reserve(book, 500)
    book.lower("deepseek", 0)
    assert not reserve(book, rid="b")
    with pytest.raises(BLOCK):
        book.lower("deepseek", 100)
    with pytest.raises(BLOCK):
        book.settle("a", 50, "wrong")
    book.seal()
    book.settle("a", 50, "snapshot")
    book.settle("a", 50, "snapshot")
    with pytest.raises(BLOCK):
        book.settle("a", 51, "snapshot")
    assert book.summary()["all"]["settled"] == 50 and not reserve(
        book, p="qwen", rid="next"
    )


def test_rollback(book):
    saved = book.db.read_bytes()
    assert reserve(book)
    book.db.write_bytes(saved)
    with pytest.raises(BLOCK):
        book.summary()


@pytest.mark.parametrize("n", [-1, False, 0, 1.5, 10_000_001])
def test_invalid(book, n):
    assert not reserve(book, n)


@pytest.mark.parametrize("provider", ["qwen", "deepseek"])
@pytest.mark.parametrize(
    "op",
    [
        "generate",
        "stream",
        "tool",
        "cancel",
        "swap",
        "redirect",
        "timeout",
        "429",
        "disconnect",
        "badtool",
        "replay",
    ],
)
def test_official_protocol_only_mock(book, provider, op):
    v = Vault("local")
    v.select("hybrid", MODELS[provider], "llm-test" if provider == "qwen" else "")
    v.replace("virtual-" + provider)
    calls = []

    async def post(request):
        obj = json.loads(request.content)
        assert request.headers["authorization"] == "Bearer virtual-" + provider
        assert request.url.scheme == "https" and request.url.host == (
            "api.deepseek.com"
            if provider == "deepseek"
            else "llm-test.cn-beijing.maas.aliyuncs.com"
        )
        assert "private" not in request.content.decode() and "history" not in obj
        assert plan(v, task, len(calls))[1] == request.content
        calls.append(obj)
        if op == "redirect":
            return httpx.Response(307, headers={"location": "https://invalid.example"})
        if op == "timeout":
            raise httpx.ReadTimeout("test")
        if op == "disconnect":
            raise httpx.ReadError("test")
        if op == "429":
            return httpx.Response(429)
        if op == "cancel":
            v.active.set()
        if op == "swap":
            v.replace("virtual-changed")
        tools = "tools" in obj
        message = {"content": "OK"}
        if tools:
            message = {
                "tool_calls": [
                    {
                        "id": "private",
                        "function": {
                            "name": "plugin" if op == "badtool" else "ping",
                            "arguments": "{}",
                        },
                    }
                ]
            }
        answer = {
            "id": "private",
            "model": MODELS[provider],
            "usage": {"prompt_tokens": 12, "completion_tokens": 1, "total_tokens": 13},
            "choices": [
                {"message": message, "finish_reason": "tool_calls" if tools else "stop"}
            ],
        }
        if task == "stream":
            c = answer["choices"][0]
            c["delta"] = c.pop("message")
            return httpx.Response(
                200,
                text="data: "
                + json.dumps(answer)
                + "\n\ndata: "
                + json.dumps(dict(answer, choices=[]))
                + "\n\ndata: [DONE]\n\n",
            )
        return httpx.Response(200, json=answer)

    task = op if op in ("generate", "stream") else "tool"
    ctl = Controller(book, httpx.MockTransport(post))
    result = asyncio.run(ctl.run(v, task, "same-attempt"))
    assert len(calls) == (3 if op in ("tool", "replay") else 1)
    assert (result["state"] == "SIMULATED") == (
        op in ("generate", "stream", "tool", "replay")
    )
    assert "private" not in str(result) and "virtual-" not in str(result)
    if op == "replay":
        v.replace("virtual-" + provider)
        assert asyncio.run(ctl.run(v, task, "same-attempt"))["state"] == "BLOCKED_COST"
        assert len(calls) == 3
    assert book.summary()[provider]["pending"] == len(calls) * quote(
        provider, {"quantum": 1, "tax_bp": 0}
    )


def test_actual_settings(book):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from integration.providers import ORIGIN, register

    app = FastAPI()
    calls = []
    register(app, Controller(book, httpx.MockTransport(lambda req: calls.append(req))))
    with TestClient(
        app, base_url=ORIGIN, headers={"origin": ORIGIN, "x-mfg": "local"}
    ) as c:
        url = "/api/r9/settings"

        def send(s, **d):
            return c.post(
                url, headers={"x-session": s["nonce"], "x-attempt": s["ticket"]}, json=d
            )

        s = send(
            c.get(url).json(),
            op="select",
            mode="cloud",
            model=MODELS["deepseek"],
            workspace="",
        ).json()
        old = s
        s = send(s, op="replace", credential="test-value").json()
        assert send(old, op="generate").status_code == 409
        assert send(s, op="tool", fields={}).status_code == 400
        s = send(s, op="lower", provider="all", micro=1).json()
        assert send(s, op="tool").json()["state"] == "BLOCKED_COST"
        assert not calls
        s = send(s, op="lower", provider="all", micro=0).json()
        assert not s["configured"] and not s["cost"]["all"]["available"]


def test_dead_price(book, monkeypatch):
    from integration.billing import HOME

    v = Vault("local")
    v.select("hybrid", MODELS["deepseek"], "")
    v.replace("virtual-user")
    ctl = Controller(Book(HOME))
    monkeypatch.setattr(ctl.book, "live", True)
    monkeypatch.setattr("integration.billing.ROOT", book.home)
    assert asyncio.run(ctl.run(v, "generate", "one"))["state"] == "BLOCKED_COST"
    with pytest.raises(BLOCK):
        quote("deepseek", {"quantum": 0, "tax_bp": 0})
    with pytest.raises(BLOCK):
        Controller(book)


def test_missing_witness(book):
    book.witness.unlink()
    with pytest.raises(BLOCK):
        book.summary()
    with pytest.raises(BLOCK):
        Book.open_fixture(book.home)
