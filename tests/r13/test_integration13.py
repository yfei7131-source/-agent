"""R13-04/06/08: explicit local/cloud/hybrid modes, HTTP guard closure, tool whitelist
and productized API surface. Mock transport only; no network, no spend.
"""

import asyncio
import json

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from integration import access13
from integration.access13 import (
    CATALOG,
    CHAT_URL,
    ORIGIN,
    UserAccess,
    prompt_bound,
    register,
    worst_cost,
)

KEY = "sk-virtual-0123456789abcdef"
USAGE = {
    "prompt_tokens": 60,
    "completion_tokens": 1,
    "total_tokens": 61,
    "prompt_cache_hit_tokens": 0,
    "prompt_cache_miss_tokens": 60,
}


@pytest.fixture(autouse=True)
def fixed_off_peak(monkeypatch):
    monkeypatch.setattr(access13, "phase_for", lambda ts=None: "off")


class Play:
    """Synthetic OpenAI-compatible transport for mode/tool tests."""

    def __init__(self):
        self.calls = []
        self.fault = None  # None | "500"
        self.tool = "ok"  # ok | foreign | args

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url) == CHAT_URL
        data = json.loads(request.content)
        self.calls.append(data)
        if self.fault == "500":
            return httpx.Response(502, text="bad gateway")
        if self.fault == "401":
            return httpx.Response(
                401, json={"error": {"message": "Authentication Fails", "type": "authentication_error"}}
            )
        msgs = data["messages"]
        tool_result = any(m.get("role") == "tool" for m in msgs)
        if "tools" in data and not tool_result:
            name = {"ok": "ping", "foreign": "write_release", "args": "ping"}[self.tool]
            args = '{"cmd":"del"}' if self.tool == "args" else "{}"
            msg = {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_play_1",
                        "type": "function",
                        "function": {"name": name, "arguments": args},
                    }
                ],
            }
            finish = "tool_calls"
        else:
            msg = {"role": "assistant", "content": "DONE"}
            finish = "stop"
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-play",
                "model": data["model"],
                "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
                "usage": dict(USAGE),
            },
        )


def make(tmp_path, caps=None):
    play = Play()
    access = UserAccess(tmp_path / "r13", transport=httpx.MockTransport(play), caps=caps)
    return access, play


# ------------------------------------------------------------ R13-06 modes


def test_default_mode_local_never_sends(tmp_path):
    access, play = make(tmp_path)
    assert access.view()["mode"] == "local"
    assert access.view()["state"] == "NO_KEY"
    access.set_key(KEY)
    assert access.state() == "LOCAL_MODE"
    for kind in ("test", "generate", "stream", "tool"):
        r = asyncio.run(access.operate(kind))
        assert r["state"] == "LOCAL_MODE" and "reason" in r
    assert play.calls == []
    assert access.view()["requests"] == []
    assert access.ledger.summary()["settled"] == 0


def test_invalid_mode_is_rejected_and_keeps_local(tmp_path):
    access, _ = make(tmp_path)
    for bad in ("auto", "cloud-auto", "CLOUD", ""):
        with pytest.raises(ValueError):
            access.select_mode(bad)
    assert access.view()["mode"] == "local"


@pytest.mark.parametrize("mode", ["cloud", "hybrid"])
def test_switch_is_explicit_then_synthetic_ops_work(tmp_path, mode):
    access, play = make(tmp_path)
    access.set_key(KEY)
    assert asyncio.run(access.operate("generate"))["state"] == "LOCAL_MODE"
    assert play.calls == []
    access.select_mode(mode)
    assert access.view()["mode"] == mode and access.state() == "READY"
    r = asyncio.run(access.operate("generate"))
    assert r["state"] == "SUCCESS" and len(play.calls) == 1
    sent = play.calls[0]
    assert sent["model"] == "deepseek-flash" and sent["thinking"] == {"type": "disabled"}
    assert sent["messages"][0]["role"] == "system"


def test_transient_failure_keeps_reservation_and_does_not_switch_mode(tmp_path):
    access, play = make(tmp_path)
    access.set_key(KEY)
    access.select_mode("hybrid")
    play.fault = "500"
    r = asyncio.run(access.operate("generate"))
    assert r["state"] == "UNKNOWN" and r["http_status"] == 502
    assert len(play.calls) == 1
    assert access.view()["mode"] == "hybrid" and access.state() == "READY"
    rows = access.view()["requests"]
    assert len(rows) == 1 and rows[0]["state"] == "unknown" and rows[0]["settled_micro"] is None
    assert access.ledger.summary()["reserved"] == rows[0]["reserved_micro"] > 0
    play.fault = None
    assert asyncio.run(access.operate("generate"))["state"] == "SUCCESS"
    assert len(play.calls) == 2


def test_deterministic_failure_releases_reservation_and_keeps_mode(tmp_path):
    access, play = make(tmp_path)
    access.set_key(KEY)
    access.select_mode("cloud")
    play.fault = "401"
    r = asyncio.run(access.operate("generate"))
    assert r["state"] == "FAILED" and r["http_status"] == 401
    assert len(play.calls) == 1
    assert access.view()["mode"] == "cloud" and access.state() == "READY"
    rows = access.view()["requests"]
    assert len(rows) == 1 and rows[0]["state"] == "failed"
    assert access.ledger.summary()["reserved"] == 0


def test_budget_block_does_not_switch_mode_or_send(tmp_path):
    access, play = make(tmp_path)
    access.set_key(KEY)
    access.select_mode("cloud")
    access.limit("deepseek", 10)
    r = asyncio.run(access.operate("generate"))
    assert r["state"] == "BLOCKED_BUDGET" and r["reason"] in ("provider_cap", "cost_unbounded")
    assert play.calls == []
    assert access.view()["mode"] == "cloud"
    rows = access.view()["requests"]
    assert rows == [] or all(x["state"] != "reserved" for x in rows)


def test_guard_closes_engineering_apis_in_cloud_mode(tmp_path):
    from mfg.api import Guard

    access, play = make(tmp_path)
    app = FastAPI()
    app.state.mfg_mode = lambda request: "local"  # R12 cookie mode stays local
    app.add_middleware(Guard)
    register(app, access)

    @app.get("/api/projects")
    def projects():
        return {"ok": True}

    with TestClient(
        app, base_url=ORIGIN, headers={"x-mfg": "local", "origin": ORIGIN}
    ) as client:
        assert client.get("/api/projects").status_code == 200
        assert client.get("/api/r9/user").status_code == 200

        def mode(m):
            r = client.post("/api/r9/user", json={"op": "mode", "mode": m})
            assert r.status_code == 200 and r.json()["mode"] == m

        mode("cloud")
        assert client.get("/api/projects").status_code == 403
        assert client.post("/api/projects").status_code == 403
        assert client.get("/api/r9/user").status_code == 200
        assert client.post("/api/r9/user", json={"op": "mode", "mode": "cloud"}).status_code == 200
        mode("hybrid")
        assert client.get("/api/projects").status_code == 200
        mode("local")
        assert client.get("/api/projects").status_code == 200
    assert play.calls == []


# ------------------------------------------------------------ R13-04 planning/tool


def test_tool_two_round_plan_settles_each_round(tmp_path):
    access, play = make(tmp_path)
    access.set_key(KEY)
    access.select_mode("cloud")
    r = asyncio.run(access.operate("tool"))
    assert r["state"] == "SUCCESS" and r["roundCount"] == 2 and r["content"] == "DONE"
    assert len(play.calls) == 2
    first, second = play.calls
    assert "tools" in first and [t["function"]["name"] for t in first["tools"]] == ["ping"]
    assert any(m.get("role") == "tool" and m.get("content") == "pong" for m in second["messages"])
    assert second["messages"][-2]["tool_calls"][0]["function"]["name"] == "ping"
    rows = access.view()["requests"]
    assert len(rows) == 2 and {x["round"] for x in rows} == {1, 2}
    assert all(x["state"] == "settled" for x in rows)
    assert r["cost_micro"] == sum(x["settled_micro"] for x in rows)
    assert r["reserved_micro"] == sum(x["reserved_micro"] for x in rows)
    assert access.ledger.summary()["reserved"] == 0


@pytest.mark.parametrize("bad", ["foreign", "args"])
def test_tool_outside_whitelist_never_reaches_round_two(tmp_path, bad):
    access, play = make(tmp_path)
    access.set_key(KEY)
    access.select_mode("cloud")
    play.tool = bad
    r = asyncio.run(access.operate("tool"))
    assert r["state"] == "TOOL_MISMATCH" and len(play.calls) == 1
    assert "roundCount" not in r
    rows = access.view()["requests"]
    assert len(rows) == 1 and rows[0]["state"] == "settled"


def test_tool_round_two_blocked_when_budget_cannot_cover_it(tmp_path):
    play = Play()
    probe, _ = make(tmp_path / "probe")
    m = probe.model()
    payload = probe._payload("tool")
    worst1 = worst_cost(m, "off", prompt_bound(payload["messages"], payload["tools"]), payload["max_tokens"])
    assert worst1 > 0
    access = UserAccess(
        tmp_path / "capped",
        transport=httpx.MockTransport(play),
        caps={"deepseek": worst1, "qwen": 0},
    )
    access.set_key(KEY)
    access.select_mode("cloud")
    r = asyncio.run(access.operate("tool"))
    assert r["state"] == "BLOCKED_BUDGET" and r["rounds"][0]["state"] == "SUCCESS"
    assert len(play.calls) == 1
    rows = access.view()["requests"]
    assert len(rows) == 1 and rows[0]["state"] == "settled"
    assert access.ledger.summary()["reserved"] == 0


# ------------------------------------------------------------ R13-08 product surface


def test_catalog_has_only_authorized_deepseek_and_zero_budget_qwen(tmp_path):
    access, _ = make(tmp_path)
    v = access.view()
    by_id = {m["id"]: m for m in v["models"]}
    assert set(by_id) == {"deepseek-flash", "deepseek-v4-pro", "qwen-flash-2025-07-28"}
    assert by_id["deepseek-flash"]["enabled"] and by_id["deepseek-v4-pro"]["enabled"]
    assert by_id["qwen-flash-2025-07-28"]["enabled"] is False
    assert v["caps"]["authorized"] == {"deepseek": 1000000, "qwen": 0}
    assert v["priceTable"] == "2026-12-26.R13"
    access.set_key(KEY)
    with pytest.raises(ValueError):
        access.select_model("qwen-flash-2025-07-28")
    access.select_model("deepseek-v4-pro")
    assert access.view()["selected"]["model"] == "deepseek-v4-pro"
    assert CATALOG["deepseek-v4-pro"].context >= 1000000


def test_user_api_roundtrip_through_http(tmp_path):
    access, play = make(tmp_path)
    app = FastAPI()
    register(app, access)
    with TestClient(app, base_url=ORIGIN, headers={"origin": ORIGIN}) as client:
        v = client.get("/api/r9/user").json()
        assert v["mode"] == "local" and v["state"] == "NO_KEY"
        r = client.post(
            "/api/r9/user", json={"op": "key", "credential": KEY}, headers={"x-mfg": "local"}
        )
        assert r.status_code == 200 and r.json()["key"]["configured"] is True
        assert KEY not in r.text and KEY[-4:] in r.json()["key"]["tail"]
        assert client.post(
            "/api/r9/user", json={"op": "mode", "mode": "cloud"}, headers={"x-mfg": "local"}
        ).json()["mode"] == "cloud"
        out = client.post("/api/r9/user", json={"op": "test"}, headers={"x-mfg": "local"}).json()
        assert out["result"]["state"] == "SUCCESS"
        assert out["state"] == "READY" and out["cost"]["settled"] > 0
        assert len(play.calls) == 1
        # Without the custom header the guard rejects state changes.
        assert client.post("/api/r9/user", json={"op": "mode", "mode": "local"}).status_code == 403