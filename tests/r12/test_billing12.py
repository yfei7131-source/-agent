"""Local fake issuers, fake ledger, real verification and endpoints. No device or cloud."""

import asyncio
import json
import runpy
import time
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from integration import trust12
from integration.billing import BLOCK, Book, Controller, sha
from integration.providers import MODELS, ORIGIN, Vault, register


@pytest.fixture
def isolated(tmp_path):
    legacy = runpy.run_path(str(Path(__file__).parents[1] / "r11/test_billing.py"))
    a, account = legacy["signed_fixture"](tmp_path)
    f, final = legacy["signed_fixture"](tmp_path)
    path = tmp_path / "policy.json"
    trust12.install(path, next(iter(a)), next(iter(f)), int(time.time()) + 600)
    book = Book(tmp_path / "book", fixture_policy=path)
    return path, book, account, final, legacy["terms"]


def free(claims, **overrides):
    c = dict(
        claims,
        nonbillable=True,
        no_overage=True,
        no_paid_credit=True,
        active_hard_stop=True,
        credential_checked=True,
        guarantee_ref=sha(b"mock issuer only"),
        max_micro=0,
    )
    return {**c, **overrides}


def activation(book, sign):
    return sign(dict(book.activation(), expires=int(time.time()) + 60), "activation")


@pytest.mark.parametrize("provider", ["deepseek", "qwen"])
@pytest.mark.parametrize("operation", ["generate", "stream", "tool"])
def test_verified_zero_charge_from_settings(isolated, provider, operation):
    path, book, account, final, terms = isolated
    app = FastAPI()
    sends = []

    async def send(req):
        data = json.loads(req.content)
        sends.append(req.url.host)
        assert req.url.scheme == "https" and req.url.host == (
            "api.deepseek.com"
            if provider == "deepseek"
            else "llm-demo.cn-beijing.maas.aliyuncs.com"
        )
        tool = "tools" in data
        part = (
            {
                "tool_calls": [
                    {
                        "id": "synthetic",
                        "type": "function",
                        "function": {"name": "ping", "arguments": "{}"},
                    }
                ]
            }
            if tool
            else {"content": "OK"}
        )
        stream = operation == "stream"
        choice = {
            "delta" if stream else "message": part,
            "finish_reason": "tool_calls" if tool else "stop",
        }
        answer = {
            "id": "virtual",
            "model": MODELS[provider],
            "choices": [choice],
            "usage": {"prompt_tokens": 13, "completion_tokens": 2, "total_tokens": 15},
        }
        if stream:
            return httpx.Response(
                200,
                text="".join(
                    "data: " + json.dumps(i) + "\n\n"
                    for i in [answer, dict(answer, choices=[])]
                )
                + "data: [DONE]\n\n",
            )
        return httpx.Response(200, json=answer)

    register(app, Controller(book, httpx.MockTransport(send)))
    endpoint = "/api/r9/settings"
    with TestClient(
        app, base_url=ORIGIN, headers={"x-mfg": "local", "origin": ORIGIN}
    ) as client:
        state = client.get(endpoint).json()

        def post(op, **fields):
            nonlocal state
            response = client.post(
                endpoint,
                json=dict(op=op, **fields),
                headers={"x-session": state["nonce"], "x-attempt": state["ticket"]},
            )
            assert response.status_code == 200 and "virtual-test" not in response.text
            state = response.json()
            return state

        assert state["trusted"] and state["activation"] == book.activation()
        packet = activation(book, final)
        assert (
            post("activate", packet=activation(book, account))["state"]
            == "BLOCKED_COST"
        )
        assert post("activate", packet=packet)["cost"]["all"]["limit"] == 0
        assert post("activate", packet=packet)["state"] == "BLOCKED_COST"
        post(
            "select",
            mode="hybrid",
            model=MODELS[provider],
            workspace="llm-demo" if provider == "qwen" else "",
        )
        post("replace", credential="virtual-test")
        assert post(operation)["state"] == "BLOCKED_COST"
        assert not sends
        proof = account(free(terms(state["challenge"], operation)))
        assert post("attest", packet=proof)["proofState"] == "READY"
        assert state["ceiling"] == 0 and state["listedCeiling"] > 0
        assert post(operation)["state"] == "SIMULATED"
        assert (
            len(sends)
            == len(state["pendingRequests"])
            == (3 if operation == "tool" else 1)
        )
        assert post("attest", packet=proof)["state"] == "BLOCKED_COST"
        assert post(operation)["state"] == "BLOCKED_COST"
        assert not state["cost"]["all"]["pending"]
        for entry in state["pendingRequests"]:
            assert entry["usage"]["tokens"] == [13, 2, 15]
            claims = {
                "round": trust12.ROUND,
                "request": entry["request"],
                "binding": entry["binding"],
                "provider": provider,
                "final_micro": 0,
            }
            assert (
                post("settle", packet=account(claims, "final"))["state"]
                == "BLOCKED_COST"
            )
            assert (
                post("settle", packet=final(dict(claims, final_micro=1), "final"))[
                    "state"
                ]
                == "BLOCKED_COST"
            )
            for _ in range(2):
                assert "state" not in post("settle", packet=final(claims, "final"))
        assert not state["pendingRequests"] and not state["cost"]["all"]["settled"]
        post("lower", provider=provider, micro=0)
        assert provider in state["disabled"] and not state["configured"]
        post("replace", credential="virtual-test")
        assert state["proofState"] == "DISABLED"
        assert post(operation)["state"] == "BLOCKED_COST"
        assert len(sends) == (3 if operation == "tool" else 1)
        assert Book(book.home, fixture_policy=path).summary()["all"]["limit"] == 0


def test_expiry_revocation_replacement(isolated):
    path, book, account, final, terms = isolated
    book.activate(activation(book, final))
    sends = []
    c = Controller(book, httpx.MockTransport(lambda req: sends.append(req)))
    v = Vault("local")
    v.select("hybrid", MODELS["deepseek"], "")
    v.replace("dummy-test")
    proof = free(terms(c.challenge(v), "generate"))
    for invalid in (
        {"max_micro": 1},
        {"max_micro": False},
        {"no_overage": False},
        {"active_hard_stop": False},
        {"credential_checked": False},
        {"no_recharge": False},
        {"nonbillable": False},
        {"no_paid_credit": False},
        {"guarantee_ref": ""},
        {"installation": "other"},
        {"policy": "other"},
    ):
        with pytest.raises(BLOCK):
            c.import_account(v, account({**proof, **invalid}))
    with pytest.raises(BLOCK):
        book.reserve(
            "x", "deepseek", 1, "wrong", int(time.time()) + 30, book.witness_hash()
        )
    c.import_account(v, account(proof))
    v.replace("dummy-new")
    with pytest.raises(BLOCK):
        c.import_account(v, account(proof))
    c.import_account(v, account(free(terms(c.challenge(v), "generate"))))
    old = trust12.read(path)
    trust12.revoke(path)
    assert asyncio.run(c.run(v, "generate", v.ticket))["state"] == "BLOCKED_COST"
    trust12.install(path, old["account"], old["final"], old["expires"])
    assert trust12.read(path)["generation"] != old["generation"]
    with pytest.raises(BLOCK):
        c.import_account(v, account(proof))
    with pytest.raises(ValueError):
        trust12.install(path, old["account"], old["account"], old["expires"])
    trust12.save(
        path, dict(old, issued=int(time.time()) - 10, expires=int(time.time()) - 1)
    )
    assert not c.pins
    assert not sends


def test_revoke_at_send_and_keep_pending(isolated):
    path, book, account, final, terms = isolated
    book.activate(activation(book, final))
    sends = []
    c = Controller(book, httpx.MockTransport(lambda req: sends.append(req)))
    v = Vault("local")
    v.select("cloud", MODELS["qwen"], "llm-demo")
    v.replace("dummy-test")
    c.import_account(v, account(free(terms(c.challenge(v), "tool"))))

    async def before_send():
        if c.trust_status()["requestCount"] and c.pins:
            trust12.revoke(path)
        return False

    assert (
        asyncio.run(c.run(v, "tool", v.ticket, before_send))["state"] == "BLOCKED_COST"
    )
    assert not sends and len(c.trust_status()["pendingRequests"]) == 1


def test_pin_installation_and_zero_reservation_race(isolated):
    import base64
    from concurrent.futures import ThreadPoolExecutor

    path, book, account, final, _ = isolated
    key = path.with_name("account.der")
    key.write_bytes(base64.b64decode(account({})["public"]))
    pins = trust12.read(path)
    assert trust12.key_digest(key, pins["account"]) == pins["account"]
    with pytest.raises(ValueError):
        trust12.key_digest(key, pins["final"])
    book.activate(activation(book, final))
    expected = book.witness_hash()

    def compete(i):
        try:
            candidate = Book(book.home, fixture_policy=path)
            candidate.reserve(
                str(i), "qwen", 0, str(i), int(time.time()) + 45, expected
            )
            return True
        except BLOCK:
            return False

    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(compete, range(4))) == 1
    assert len(book.tx(lambda d: d["requests"], False)) == 1
    assert not book.summary()["all"]["available"]


def test_challenge_spent_after_loss(isolated):
    path, book, _account, final, _terms = isolated
    request = activation(book, final)
    book.activate(request)
    reopened = Book(book.home, fixture_policy=path)
    # Simulate a missing ledger and witness in this test's private temporary directory.
    book.home.rename(book.home.with_name("quarantined"))
    book.witness.rename(book.witness.with_name("quarantined.witness"))
    for instance in (book, reopened):
        with pytest.raises(BLOCK):
            instance.activate(request)
        assert not instance.home.exists()
