"""R13 ordinary-user model access: pricing bounds, ledger, key vault, modes.

All transports are local mock transports; no network and no spend happens here.
"""

import asyncio
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from integration import access13
from integration.access13 import (
    AUTH,
    CATALOG,
    CHAT_URL,
    ORIGIN,
    TASKS,
    TOOL_PROMPT,
    TOOL_SPEC,
    Blocked,
    Ledger,
    UserAccess,
    actual_cost,
    phase_for,
    prompt_bound,
    register,
    worst_cost,
)

KEY = "sk-virtual-0123456789abcdef"


@pytest.fixture(autouse=True)
def fixed_off_peak(monkeypatch):
    monkeypatch.setattr(access13, "phase_for", lambda ts=None: "off")


def usage(p=60, c=1, hit=0, miss=60):
    return {
        "prompt_tokens": p,
        "completion_tokens": c,
        "total_tokens": p + c,
        "prompt_cache_hit_tokens": hit,
        "prompt_cache_miss_tokens": miss,
    }


class Router:
    """Deterministic synthetic-only DeepSeek-compatible transport."""

    def __init__(self):
        self.calls = []
        self.fault = None  # None | "timeout" | "401" | "500" | "badstream" | "mismatch" | "badusage"

    def __call__(self, request: httpx.Request) -> httpx.Response:
        data = json.loads(request.content)
        self.calls.append({"url": str(request.url), "data": data,
                           "auth": request.headers.get("authorization", ""),
                           "accept": request.headers.get("accept", "")})
        assert str(request.url) == CHAT_URL
        assert request.method == "POST"
        assert data["model"] in ("deepseek-flash", "deepseek-v4-pro")
        assert data["thinking"] == {"type": "disabled"}
        assert data["max_tokens"] <= 512
        if self.fault == "timeout":
            raise httpx.ReadTimeout("synthetic timeout", request=request)
        if self.fault == "401":
            return httpx.Response(401, json={"error": {"message": "Authentication Fails", "type": "authentication_error"}})
        if self.fault == "500":
            return httpx.Response(502, text="bad gateway")
        stream = data.get("stream") is True
        has_tool_result = any(m.get("role") == "tool" for m in data["messages"])
        has_tool = "tools" in data and not has_tool_result
        if has_tool:
            message = {
                "role": "assistant", "content": "",
                "tool_calls": [{"id": "call_synth_1", "type": "function",
                                "function": {"name": "ping", "arguments": "{}"}}],
            }
            finish = "tool_calls"
        elif has_tool_result:
            message = {"role": "assistant", "content": "DONE"}
            finish = "stop"
        else:
            message = {"role": "assistant", "content": "10" if not stream else ""}
            finish = "stop"
        use = usage(c=16 if stream else 1) if stream else usage(c=1)
        rid = "chatcmpl-synth"
        model = "wrong-model" if self.fault == "mismatch" else data["model"]
        if stream:
            pieces = ["1", " 2", " 3", " 4", " 5"]
            events = []
            for i, piece in enumerate(pieces):
                events.append({"id": rid, "model": model, "choices": [
                    {"index": 0, "delta": {"content": piece},
                     "finish_reason": "stop" if i == len(pieces) - 1 else None}]})
            events.append({"id": rid, "model": model, "choices": [], "usage": use})
            body = "".join("data: " + json.dumps(e) + "\n\n" for e in events)
            if self.fault != "badstream":
                body += "data: [DONE]\n\n"
            return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
        use2 = dict(use)
        if self.fault == "badusage":
            use2["completion_tokens"] = 999
            use2["total_tokens"] = use2["prompt_tokens"] + 999
        return httpx.Response(200, json={
            "id": rid, "model": model,
            "choices": [{"index": 0, "message": message, "finish_reason": finish}],
            "usage": use2,
        })


def make(tmp_path, caps=None):
    router = Router()
    access = UserAccess(tmp_path / "r13", transport=httpx.MockTransport(router), caps=caps)
    return access, router


def ready(access):
    access.set_key(KEY)
    access.select_mode("cloud")
    return access


# ---------------------------------------------------------------- pricing


def test_phase_boundaries_and_safety_margin():
    import datetime as dt

    def ts(y, mo, d, h, mi):
        return dt.datetime(y, mo, d, h, mi, tzinfo=dt.timezone(dt.timedelta(hours=8))).timestamp()

    # 2026-12-26 is Saturday -> off peak all day
    assert phase_for(ts(2026, 12, 26, 10, 0)) == "off"
    # Monday 2026-12-28: boundaries with 5 minute safety margin on peak side
    assert phase_for(ts(2026, 12, 28, 8, 50)) == "off"
    assert phase_for(ts(2026, 12, 28, 8, 56)) == "peak"
    assert phase_for(ts(2026, 12, 28, 11, 59)) == "peak"
    assert phase_for(ts(2026, 12, 28, 12, 4)) == "peak"
    assert phase_for(ts(2026, 12, 28, 12, 6)) == "off"
    assert phase_for(ts(2026, 12, 28, 14, 0)) == "peak"
    assert phase_for(ts(2026, 12, 28, 18, 6)) == "off"
    assert phase_for(ts(2026, 12, 28, 13, 30)) == "off"


def test_worst_and_actual_cost_follow_official_formula():
    flash = CATALOG["deepseek-flash"]
    pro = CATALOG["deepseek-v4-pro"]
    # flash off-peak: miss 1 CNY/M = 1000 nano/token; out 4 CNY/M = 4000 nano/token
    assert worst_cost(flash, "off", 1000, 10) == 1040
    # flash peak doubles the price of every component
    assert worst_cost(flash, "peak", 1000, 10) == 2080
    # pro off-peak: miss 4.5 -> 4500, out 13.5 -> 13500 nano/token
    assert worst_cost(pro, "off", 1000, 10) == 4635
    # actual with 800 cache hits (20 nano) + 200 misses (1000) + 5 output (4000)
    assert actual_cost(flash, "off", usage(p=1000, c=5, hit=800, miss=200)) == (800 * 20 + 200 * 1000 + 5 * 4000 + 999) // 1000
    # missing cache breakdown -> all prompt tokens charged as miss (conservative)
    assert actual_cost(flash, "off", usage(p=1000, c=5, hit=0, miss=0)) == (1000 * 1000 + 5 * 4000 + 999) // 1000


def test_prompt_bound_covers_utf8_bytes():
    msgs = [{"role": "user", "content": "检查钢网开口" * 20}]
    raw = json.dumps({"messages": msgs, "tools": []}, ensure_ascii=False,
                     separators=(",", ":")).encode()
    assert prompt_bound(msgs, []) >= len(raw) + 32
    assert prompt_bound(TOOL_PROMPT, TOOL_SPEC) > len(json.dumps(TOOL_PROMPT, ensure_ascii=False).encode())


# ---------------------------------------------------------------- product flow


def test_default_local_blocks_before_any_send(tmp_path):
    access, router = make(tmp_path)
    assert access.state() == "NO_KEY"
    access.set_key(KEY)
    assert access.state() == "LOCAL_MODE"
    for kind in ("test", "generate", "stream", "tool"):
        out = asyncio.run(access.operate(kind))
        assert out["state"] == "LOCAL_MODE"
    assert router.calls == []
    assert access.ledger.requests() == []
    assert access.ledger.summary()["settled"] == 0


def test_ordinary_user_flow_generate_stream_tool(tmp_path):
    access, router = make(tmp_path)
    access.select_model("deepseek-flash")
    ready(access)
    assert access.state() == "READY"

    out = asyncio.run(access.operate("test"))
    assert out["state"] == "SUCCESS" and out["finish"] == "stop"
    assert out["usage"]["prompt_tokens"] == 60 and out["usage"]["completion_tokens"] == 1
    assert 0 < out["cost_micro"] <= out["reserved_micro"]
    req = router.calls[-1]
    assert req["url"] == CHAT_URL and req["auth"] == "Bearer " + KEY
    assert req["data"]["messages"][1]["content"] == "Reply OK."
    assert req["data"]["max_tokens"] == 8

    out = asyncio.run(access.operate("generate"))
    assert out["state"] == "SUCCESS" and out["content"] == "10"
    assert out["reserved_micro"] == worst_cost(CATALOG["deepseek-flash"], "off",
                                               prompt_bound(TASKS["generate"]["messages"]), 8)

    out = asyncio.run(access.operate("stream"))
    assert out["state"] == "SUCCESS" and out["finish"] == "stop"
    assert out["frames"] == 5 and out["content"] == "1 2 3 4 5"
    assert router.calls[-1]["accept"] == "text/event-stream"
    assert router.calls[-1]["data"]["stream_options"] == {"include_usage": True}

    out = asyncio.run(access.operate("tool"))
    assert out["state"] == "SUCCESS" and out["roundCount"] == 2
    assert out["content"] == "DONE" and out["usage"]["completion_tokens"] == 2
    ping_call = router.calls[-2]
    done_call = router.calls[-1]
    assert ping_call["data"]["tools"][0]["function"]["name"] == "ping"
    roles = [m["role"] for m in done_call["data"]["messages"]]
    assert roles[-2:] == ["assistant", "tool"]
    assert done_call["data"]["messages"][-1]["content"] == "pong"
    assert done_call["data"]["messages"][-1]["tool_call_id"] == "call_synth_1"
    # the only tool feedback ever sent is the whitelisted synthetic "pong"
    tool_results = [m for c in router.calls for m in c["data"].get("messages", [])
                    if m.get("role") == "tool"]
    assert tool_results and all(m["content"] == "pong" for m in tool_results)

    s = access.ledger.summary()
    assert s["settled"] > 0 and s["reserved"] == 0 and s["available"] == AUTH["deepseek"] - s["settled"]
    rows = access.ledger.requests(20)
    assert len(rows) == 5 and all(r["state"] == "settled" for r in rows)
    assert all(r["settled_micro"] == r["settled_micro"] and r["settled_micro"] <= r["reserved_micro"] for r in rows)


def test_budget_cap_blocks_before_dispatch(tmp_path):
    access, router = make(tmp_path)
    ready(access)
    access.limit("deepseek", 100)  # far below one worst-case request (~300 micro)
    out = asyncio.run(access.operate("test"))
    assert out["state"] == "BLOCKED_BUDGET"
    assert router.calls == [] and access.ledger.requests() == []

    access.limit("deepseek", 0)
    assert access.state() == "NO_BUDGET"
    assert asyncio.run(access.operate("test"))["state"] == "BLOCKED_BUDGET"
    assert router.calls == []

    # raise back within authorization works, above authorization rejected
    access.limit("deepseek", 1_000_000)
    with pytest.raises(ValueError):
        access.limit("deepseek", 1_000_001)
    with pytest.raises(ValueError):
        access.limit("deepseek", -1)
    with pytest.raises(ValueError):
        access.limit("qwen", 1)


def test_account_level_concurrency_single_reservation(tmp_path):
    ledger = Ledger(tmp_path / "race", caps={"deepseek": 1000, "qwen": 0})

    def compete(i):
        try:
            ledger.reserve(f"a-{i}", "test", "deepseek", "deepseek-flash", "off", 400)
            return True
        except Blocked:
            return False

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(compete, range(6)))
    assert sum(results) == 2  # 2 x 400 <= 1000, the third would exceed
    s = ledger.summary()
    assert s["reserved"] == 800 and s["available"] == 200
    with pytest.raises(Blocked):
        ledger.reserve("a-x", "test", "qwen", "qwen-flash-2025-07-28", "off", 1)


def test_qwen_zero_budget_never_selectable(tmp_path):
    access, router = make(tmp_path)
    with pytest.raises(ValueError):
        access.select_model("qwen-flash-2025-07-28")
    assert access.model().id == "deepseek-flash"
    # even a hand-edited ledger cannot spend on qwen: cap is zero
    access.ledger.set_meta("model", "qwen-flash-2025-07-28")
    assert access.model().id == "deepseek-flash"
    with pytest.raises(Blocked):
        access.ledger.reserve("q-1", "test", "qwen", "qwen-flash-2025-07-28", "off", 1)


# ---------------------------------------------------------------- failures


def test_timeout_keeps_reservation_and_never_retries(tmp_path):
    access, router = make(tmp_path)
    ready(access)
    router.fault = "timeout"
    out = asyncio.run(access.operate("test"))
    assert out["state"] == "UNKNOWN"
    assert len(router.calls) == 1  # no automatic retry
    s = access.ledger.summary()
    assert s["reserved"] == out["reserved_micro"] and s["settled"] == 0
    assert s["available"] == AUTH["deepseek"] - out["reserved_micro"]
    row = access.ledger.requests()[0]
    assert row["state"] == "unknown" and row["settled_micro"] is None

    # later requests still work within the remaining budget
    router.fault = None
    out2 = asyncio.run(access.operate("test"))
    assert out2["state"] == "SUCCESS"
    assert access.ledger.requests()[0]["attempt"] == out2["attempt"]


def test_http_401_releases_reservation(tmp_path):
    access, router = make(tmp_path)
    ready(access)
    router.fault = "401"
    out = asyncio.run(access.operate("test"))
    assert out["state"] == "FAILED" and out["http_status"] == 401
    assert "Authentication" in out["reason"]
    s = access.ledger.summary()
    assert s["reserved"] == 0 and s["settled"] == 0 and s["available"] == AUTH["deepseek"]
    assert access.ledger.requests()[0]["state"] == "failed"


def test_http_5xx_is_unknown_and_holds(tmp_path):
    access, router = make(tmp_path)
    ready(access)
    router.fault = "500"
    out = asyncio.run(access.operate("test"))
    assert out["state"] == "UNKNOWN" and out["http_status"] == 502
    s = access.ledger.summary()
    assert s["reserved"] == out["reserved_micro"] and s["settled"] == 0


def test_broken_stream_or_model_mismatch_is_unknown(tmp_path):
    access, router = make(tmp_path)
    ready(access)
    router.fault = "badstream"
    out = asyncio.run(access.operate("stream"))
    assert out["state"] == "UNKNOWN"
    assert access.ledger.summary()["reserved"] == out["reserved_micro"]

    access2, router2 = make(tmp_path / "b")
    ready(access2)
    router2.fault = "mismatch"
    out = asyncio.run(access2.operate("generate"))
    assert out["state"] == "UNKNOWN"
    assert access2.ledger.summary()["reserved"] == out["reserved_micro"]


def test_bad_usage_is_unknown_and_never_settles_zero(tmp_path):
    access, router = make(tmp_path)
    ready(access)
    router.fault = "badusage"
    out = asyncio.run(access.operate("generate"))
    assert out["state"] == "UNKNOWN"
    row = access.ledger.requests()[0]
    assert row["state"] == "unknown" and row["settled_micro"] is None


def test_overrun_incident_blocks_further_reservations(tmp_path):
    ledger = Ledger(tmp_path / "ov", caps={"deepseek": 5000, "qwen": 0})
    ledger.reserve("a-1", "test", "deepseek", "deepseek-flash", "off", 500)
    state = ledger.settle("a-1", usage(p=400, c=60), 900)
    assert state == "overrun"
    assert ledger.summary()["settled"] == 900
    with pytest.raises(Blocked, match="overrun_incident"):
        ledger.reserve("a-2", "test", "deepseek", "deepseek-flash", "off", 10)


def test_cancel_stops_between_tool_rounds(tmp_path):
    access, router = make(tmp_path)
    ready(access)

    # simulate a cancel flag raised after round 1 by wrapping the transport call
    original = router.__call__

    def cancel_after_first(request):
        res = original(request)
        access._cancel.set()
        return res

    access.transport = httpx.MockTransport(cancel_after_first)
    out = asyncio.run(access.operate("tool"))
    assert out["state"] == "CANCELLED" and out["newAfterCancel"] == 0
    assert len(router.calls) == 1 and out["rounds"][0]["state"] == "SUCCESS"
    # the reserved worst case of the cancelled round-2 never exists in the ledger
    rows = access.ledger.requests()
    assert len(rows) == 1 and rows[0]["op"] == "tool" and rows[0]["round"] == 1


# ---------------------------------------------------------------- secrets


def test_key_never_persisted_or_echoed(tmp_path):
    access, router = make(tmp_path)
    access.set_key(KEY)
    st = access.vault.state()
    assert st["configured"] is True and st["tail"] == "…cdef"
    assert 0 < st["ttl"] <= access.vault.ttl
    view = json.dumps(access.view())
    assert KEY not in view and "cdef" in view
    for f in (tmp_path / "r13").rglob("*"):
        if f.is_file():
            assert KEY.encode() not in f.read_bytes(), f
    # ledger event does not carry the key either
    conn = sqlite3.connect(access.ledger.db)
    events = " ".join(r[0] for r in conn.execute("SELECT detail FROM events"))
    conn.close()
    assert KEY not in events and "len" not in events

    # clearing wipes the key
    access.set_key("")
    assert access.vault.state()["configured"] is False
    assert access.state() == "NO_KEY"

    # invalid credentials are refused (too short / illegal characters)
    for bad in ("short", "sk-abc def", "sk-" + "x" * 300, 12345, None):
        with pytest.raises((ValueError, TypeError)):
            access.set_key(bad)


def test_key_ttl_expires_in_memory(tmp_path):
    access = UserAccess(tmp_path / "ttl", transport=httpx.MockTransport(Router()), ttl=0)
    access.set_key(KEY)
    assert access.vault.get() is None
    assert access.state() == "NO_KEY"


def test_sealed_ledger_blocks_everything(tmp_path):
    access, router = make(tmp_path)
    ready(access)
    asyncio.run(access.operate("test"))
    before = access.ledger.summary()["settled"]
    access.ledger.seal()
    assert access.state() == "SEALED"
    out = asyncio.run(access.operate("test"))
    assert out["state"] == "SEALED"
    assert len(router.calls) == 1
    with pytest.raises(ValueError):
        access.limit("deepseek", 100)
    with pytest.raises(Blocked):
        access.ledger.reserve("after-seal", "test", "deepseek", "deepseek-flash", "off", 10)
    assert access.ledger.summary()["settled"] == before


# ---------------------------------------------------------------- http routes


def test_user_routes_roundtrip_and_guards(tmp_path):
    router = Router()
    app = FastAPI()
    access = UserAccess(tmp_path / "web", transport=httpx.MockTransport(router))
    register(app, access)
    with TestClient(app, base_url=ORIGIN, headers={"x-mfg": "local", "origin": ORIGIN}) as client:
        r = client.get("/api/r9/user")
        assert r.status_code == 200
        body = r.json()
        assert body["round"] == "MFG-V02-R13" and body["mode"] == "local"
        assert body["state"] == "NO_KEY" and body["caps"]["authorized"]["deepseek"] == 1_000_000
        assert body["caps"]["authorized"]["qwen"] == 0
        assert [m["id"] for m in body["models"]] == list(CATALOG)

        # missing x-mfg header -> 403
        r = client.post("/api/r9/user", json={"op": "key", "credential": KEY},
                        headers={"x-mfg": ""})
        assert r.status_code == 403
        # duplicate JSON key rejected
        r = client.post("/api/r9/user", content='{"op":"key","op":"mode","mode":"cloud"}',
                        headers={"content-type": "application/json"})
        assert r.status_code == 400
        # unknown op rejected
        r = client.post("/api/r9/user", json={"op": "nope"})
        assert r.status_code == 400

        r = client.post("/api/r9/user", json={"op": "key", "credential": KEY})
        assert r.status_code == 200 and r.json()["state"] == "LOCAL_MODE"
        assert KEY not in r.text
        r = client.post("/api/r9/user", json={"op": "select", "model": "deepseek-v4-pro"})
        assert r.json()["selected"]["model"] == "deepseek-v4-pro"
        r = client.post("/api/r9/user", json={"op": "select", "model": "qwen-flash-2025-07-28"})
        assert r.status_code == 400
        r = client.post("/api/r9/user", json={"op": "limit", "provider": "deepseek", "micro": 60000})
        assert r.json()["caps"]["deepseek"] == 60000
        r = client.post("/api/r9/user", json={"op": "limit", "provider": "deepseek", "micro": 60001 * 100})
        assert r.status_code == 400
        r = client.post("/api/r9/user", json={"op": "mode", "mode": "hybrid"})
        assert r.json()["mode"] == "hybrid" and r.json()["state"] == "READY"
        r = client.post("/api/r9/user", json={"op": "test"})
        assert r.status_code == 200
        j = r.json()
        assert j["result"]["state"] == "SUCCESS" and j["state"] == "READY"
        assert j["cost"]["settled"] == j["result"]["cost_micro"] > 0
        r = client.post("/api/r9/user", json={"op": "diag"})
        assert r.status_code == 200 and "advice" in r.json()["diag"]


def test_user_routes_do_not_disturb_r9_settings(tmp_path):
    """Mounting access13 next to the R12 providers routes leaves them intact."""

    class Stub:
        def info(self):
            return {"cost": None, "reason": "NO_VERIFIED_LEDGER"}

        def trust_status(self):
            return {"zeroOnly": True, "trusted": False}

        def preflight(self, v):
            return {}

        book = None

    app = FastAPI()
    old = access13  # noqa: F841
    from integration.providers import register as settings_routes

    settings_routes(app, Stub())
    access = UserAccess(tmp_path / "mix", transport=httpx.MockTransport(Router()))
    register(app, access)
    with TestClient(app, base_url=ORIGIN, headers={"x-mfg": "local", "origin": ORIGIN}) as client:
        old = client.get("/api/r9/settings")
        new = client.get("/api/r9/user")
        assert old.status_code == 200 and new.status_code == 200
        assert old.json()["mode"] == "local" and old.json()["budget"] == 528
        assert new.json()["round"] == "MFG-V02-R13"