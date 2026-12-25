import asyncio
import base64
import json
import subprocess
import time

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from integration import attestation
from integration.billing import BLOCK, Book, Controller, quote, sha
from integration.providers import MODELS, ORIGIN, Vault, register


def test_duplicate_operation_rejected(tmp_path):
    app = FastAPI()
    meter = Book.open_fixture(tmp_path / "meter")
    register(app, Controller(meter, httpx.MockTransport(lambda _: None)))
    with TestClient(
        app, base_url=ORIGIN, headers={"origin": ORIGIN, "x-mfg": "local"}
    ) as client:
        endpoint = "/api/r9/settings"
        session = client.get(endpoint).json()
        result = client.post(
            endpoint,
            headers={"content-type": "application/json", "x-session": session["nonce"]},
            content=b'{"op":"generate","op":"cancel"}',
        )
        assert result.status_code == 400


def test_cancel_between_reservation_and_dispatch(tmp_path):
    book = Book.open_fixture(tmp_path / "meter")
    calls = []
    v = Vault("cloud")
    v.select("cloud", MODELS["deepseek"], "")
    v.replace("fixture-test")

    async def disconnect():
        if book.summary()["all"]["pending"]:
            asyncio.get_running_loop().call_soon(v.active.set)
        return False

    async def handler(req):
        calls.append(req.url.host)
        return httpx.Response(429)

    result = asyncio.run(
        Controller(book, httpx.MockTransport(handler)).run(
            v, "generate", "one", disconnect
        )
    )
    assert result["state"] == "CANCELLED"
    assert not calls
    assert book.summary()["all"]["pending"] > 0


def signed_fixture(tmp_path):
    def invoke(*args, key=None):
        return subprocess.check_output(
            [attestation.executable(), *args],
            input=key,
            cwd=tmp_path,
            stderr=subprocess.DEVNULL,
        )

    key = invoke("genpkey", "-algorithm", "Ed25519")
    pub = invoke("pkey", "-pubout", "-outform", "DER", key=key)

    def sign(claims, purpose="account"):
        (tmp_path / "data").write_bytes(attestation.canonical([purpose, claims]))
        (tmp_path / "ephemeral").write_bytes(key)
        try:
            raw = invoke(
                "pkeyutl", "-sign", "-inkey", "ephemeral", "-rawin", "-in", "data"
            )
        finally:
            (tmp_path / "ephemeral").unlink()
        return {
            "public": base64.b64encode(pub).decode(),
            "signature": base64.b64encode(raw).decode(),
            "claims": claims,
        }

    return frozenset({sha(pub)}), sign


def terms(challenge, operation):
    now = int(time.time())
    return dict(
        challenge,
        no_recharge=True,
        hard_stop=True,
        inclusive=True,
        cn_only=True,
        reconciled=True,
        sole_writer=True,
        issued=now,
        expires=now + 60,
        account=sha(b"synthetic account"),
        quantum=1,
        tax_bp=0,
        operation=operation,
    )


@pytest.mark.parametrize("provider", ["deepseek", "qwen"])
@pytest.mark.parametrize("op", ["generate", "stream", "tool"])
def test_signed_settings_to_mock_only(tmp_path, provider, op):
    pins, sign = signed_fixture(tmp_path)
    meter = Book.open_fixture(tmp_path / "isolated")
    requests = []

    async def send(req):
        obj = json.loads(req.content)
        requests.append(obj)
        tool = "tools" in obj
        content = (
            {
                "tool_calls": [
                    {
                        "type": "function",
                        "id": "demo",
                        "function": {"name": "ping", "arguments": "{}"},
                    }
                ]
            }
            if tool
            else {"content": "OK"}
        )
        choice = {
            "delta" if op == "stream" else "message": content,
            "finish_reason": "tool_calls" if tool else "stop",
        }
        answer = {
            "id": "fake",
            "model": MODELS[provider],
            "usage": {"prompt_tokens": 14, "completion_tokens": 1, "total_tokens": 15},
            "choices": [choice],
        }
        if op == "stream":
            return httpx.Response(
                200,
                text="".join(
                    "data: " + json.dumps(frame) + "\n\n"
                    for frame in [answer, dict(answer, choices=[])]
                )
                + "data: [DONE]\n\n",
            )
        return httpx.Response(200, json=answer)

    app = FastAPI()
    register(app, Controller(meter, httpx.MockTransport(send), fixture_pins=pins))
    endpoint = "/api/r9/settings"
    with TestClient(
        app, base_url=ORIGIN, headers={"origin": ORIGIN, "x-mfg": "local"}
    ) as client:
        s = client.get(endpoint).json()

        def post(action, **data):
            nonlocal s
            response = client.post(
                endpoint,
                headers={"x-session": s["nonce"], "x-attempt": s["ticket"]},
                json=dict(op=action, **data),
            )
            assert response.status_code == 200
            s = response.json()
            assert "dummy-test" not in response.text
            return s

        post(
            "select",
            mode="hybrid",
            model=MODELS[provider],
            workspace="llm-demo" if provider == "qwen" else "",
        )
        post("replace", credential="dummy-test")
        packet = sign(terms(s["challenge"], op))
        assert post("attest", packet=packet)["proofState"] == "READY"
        assert not requests
        assert post("drop_proof")["proofState"] == "REQUIRED"
        assert post(op)["state"] == "BLOCKED_COST" and not requests
        assert post("attest", packet=packet)["state"] == "BLOCKED_COST"
        assert (
            post("attest", packet=sign(terms(s["challenge"], op)))["proofState"]
            == "READY"
        )
        ceiling = s["ceiling"]
        assert post(op)["state"] == "SIMULATED"
        assert len(requests) == len(s["trace"]) == (3 if op == "tool" else 1)
        assert meter.summary()["all"]["pending"] == ceiling
        assert post(op)["state"] == "BLOCKED_COST"


def test_attestation_negatives(tmp_path):
    pins, sign = signed_fixture(tmp_path)
    meter = Book.open_fixture(tmp_path / "isolated")
    calls = []
    ctl = Controller(
        meter, httpx.MockTransport(lambda req: calls.append(req)), fixture_pins=pins
    )
    v = Vault("cloud")
    v.select("cloud", MODELS["deepseek"], "")
    v.replace("dummy-test")
    claims = terms(ctl.challenge(v), "generate")
    now = int(time.time())
    for bad in (
        {"no_recharge": False},
        {"cn_only": False},
        {"hard_stop": False},
        {"inclusive": False},
        {"reconciled": False},
        {"sole_writer": False},
        {"price": "old"},
        {"mode": "hybrid"},
        {"account": "alias"},
        {"workspace": "other"},
        {"model": "alias"},
        {"provider": "qwen"},
        {"issued": now - 60, "expires": now - 1},
        {"issued": now + 20},
        {"quantum": False},
        {"unknown": "field"},
        {"tax_bp": -1},
        {"witness": "wrong"},
        {"binding": "other"},
        {"ticket_hash": "other"},
    ):
        with pytest.raises(BLOCK):
            ctl.import_account(v, sign(dict(claims, **bad)))
    with pytest.raises(BLOCK):
        ctl.import_account(v, sign(claims, "final"))
    packet = sign(claims)
    with pytest.raises(ValueError):
        attestation.verify(packet, "account", attestation.ACCOUNT_PINS)
    with pytest.raises(BLOCK):
        ctl.import_account(v, dict(packet, claims=dict(claims, quantum=2)))
    ctl.import_account(v, packet)
    with pytest.raises(BLOCK):
        ctl.proof(v, "stream")
    meter.lower("deepseek", 1)
    assert asyncio.run(ctl.run(v, "generate", v.ticket))["state"] == "BLOCKED_COST"
    assert not calls
    assert meter.summary()["all"]["pending"] == 0


def test_exact_micro_rounding():
    assert quote("deepseek", {"quantum": 1, "tax_bp": 0}) == 2098176
    assert quote("qwen", {"quantum": 1, "tax_bp": 0}) == 1259828
    assert quote("qwen", {"quantum": 10000, "tax_bp": 0}) == 1270000
    with pytest.raises(BLOCK):
        quote("untrusted", {"quantum": 1, "tax_bp": 0})
