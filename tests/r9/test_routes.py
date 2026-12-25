import asyncio
import json
import time

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from integration.agent import Local
from integration.providers import MODELS, ORIGIN, Permit, Vault, probe, register
from mfg.model import settings


@pytest.mark.parametrize("mode", ["local", "cloud", "hybrid"])
def test_settings(mode, monkeypatch):
    monkeypatch.setenv("MFG_DEPLOY", mode)
    app = FastAPI()
    register(app)
    with TestClient(
        app, base_url=ORIGIN, headers={"origin": ORIGIN, "x-mfg": "local"}
    ) as c:
        url = "/api/r9/settings"
        x = c.get(url).json()
        assert x["mode"] == mode and not x["configured"]
        h = {"x-session": x["nonce"]}
        d = {
            "op": "select",
            "mode": "hybrid",
            "model": MODELS["qwen"],
            "workspace": "llm-example",
        }
        assert c.post(url, json=d).status_code == 403
        assert (
            c.post(
                url, json=d, headers={**h, "origin": "https://invalid.example"}
            ).status_code
            == 403
        )
        selected = c.post(url, json=d, headers=h)
        assert selected.is_success
        assert (
            c.post(
                url, json={"op": "replace", "credential": "stale-dummy"}, headers=h
            ).status_code
            == 403
        )
        h = {"x-session": selected.json()["nonce"]}
        for v in ["dummy-one", "dummy-two"]:
            a = c.post(url, json={"op": "replace", "credential": v}, headers=h)
            assert v not in a.text and a.json()["configured"]
        for k in (
            "input",
            "endpoint",
            "history",
            "plugins",
            "tools",
            "messages",
            "retry",
            "files",
            "params",
            "digest",
            "budget",
        ):
            r = c.post(url, json={"op": "stream", k: "invalid"}, headers=h)
            assert r.status_code == 400 and "invalid" not in r.text
        assert (
            c.post(url, json={"op": "generate"}, headers=h).json()["state"]
            == "BLOCKED_COST"
        )
        assert (
            c.post(url, json={"op": "revoke"}, headers=h).json()["configured"] is False
        )
        assert (
            c.post(url, json={"op": "stream"}, headers=h).json()["state"]
            == "BLOCKED_KEY"
        )
        assert c.post(
            url, json={"op": "replace", "credential": "dummy-three"}, headers=h
        ).is_success
        d.update(model=MODELS["deepseek"], workspace="")
        switched = c.post(url, json=d, headers=h).json()
        assert not switched["configured"]
        h = {"x-session": switched["nonce"]}
        for bad in ["other", "alias", "deepseek-chat", "external", "plugin"]:
            assert c.post(url, json={**d, "model": bad}, headers=h).status_code == 400
        c.cookies.clear()
        assert c.post(url, json=d, headers=h).status_code == 403


@pytest.mark.parametrize("name", ["deepseek", "qwen"])
@pytest.mark.parametrize(
    "scenario",
    [
        "generate",
        "stream",
        "tool",
        "cancel",
        "timeout",
        "offline",
        "auth",
        "limit",
        "redirect",
        "truncated",
        "empty",
        "mismatch",
        "quota",
        "expired",
        "unprotected",
    ],
)
def test_offline(name, scenario):
    calls = []

    async def respond(req):
        calls.append(req)
        assert req.headers["authorization"] == "Bearer fixture-" + name
        body = json.loads(req.content)
        assert (
            body["model"] == MODELS[name]
            and body["max_tokens"] == 16
            and len(body["messages"]) == 1
        )
        if scenario == "timeout":
            raise httpx.ReadTimeout("simulated")
        if scenario == "offline":
            raise httpx.ConnectError("simulated")
        if scenario in ("auth", "limit", "redirect"):
            return httpx.Response(
                {"auth": 401, "limit": 429, "redirect": 307}[scenario],
                headers={"location": "https://invalid.example"},
            )
        result = {
            "id": "fixture",
            "model": "unknown" if scenario == "mismatch" else MODELS[name],
            "usage": {"total_tokens": 18, "prompt_tokens": 16, "completion_tokens": 2},
        }
        if body["stream"]:
            event = dict(
                result, choices=[{"delta": {"content": "OK"}, "finish_reason": "stop"}]
            )
            return httpx.Response(
                200,
                text="data: "
                + json.dumps(event)
                + "\n\n"
                + ("" if scenario == "truncated" else "data: [DONE]\n\n"),
            )
        message = {"content": "" if scenario == "empty" else "OK"}
        if scenario == "tool":
            message = {
                "tool_calls": [{"function": {"name": "ping", "arguments": "{}"}}]
            }
        return httpx.Response(
            200,
            json=dict(
                result,
                choices=[
                    {
                        "message": message,
                        "finish_reason": "tool_calls" if scenario == "tool" else "stop",
                    }
                ],
            ),
        )

    async def exercise():
        vault = Vault("hybrid")
        vault.select("hybrid", MODELS[name], "llm-example" if name == "qwen" else "")
        vault.replace("fixture-" + name)
        permit = Permit(
            vault.binding,
            time.time() + (-1 if scenario == "expired" else 30),
            12 if scenario == "quota" else 1024,
            scenario != "unprotected",
            "fixture",
        )
        cancel = asyncio.Event()
        if scenario == "cancel":
            cancel.set()
        op = (
            "stream"
            if scenario in ("stream", "truncated")
            else "tool"
            if scenario == "tool"
            else "generate"
        )
        out = await probe(vault, op, permit, cancel, httpx.MockTransport(respond))
        assert len(calls) == int(
            scenario not in ("quota", "expired", "unprotected", "cancel")
        )
        assert (out["state"] == "SIMULATED") == (
            scenario in ("generate", "stream", "tool")
        )
        assert "fixture-" not in str(out)
        vault.clear()
        assert (await probe(vault, op, permit, cancel))["state"] == "BLOCKED_KEY"

    asyncio.run(exercise())


def test_no_external(monkeypatch):
    monkeypatch.setenv("MFG_BASE_URL", "https://invalid.example")
    monkeypatch.setenv("MFG_MODEL", "alias")
    assert settings()["endpoint"] == ""
    with pytest.raises(ValueError):
        Local("http://127.0.0.1:9999/v1", "alias")
