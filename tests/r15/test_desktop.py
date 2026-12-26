"""Desktop boundary tests; neither developer state nor any secret is required."""
import asyncio
import hashlib
import json
from pathlib import Path

from fastapi import FastAPI
import httpx
import pytest

from desktop import DesktopSession
from full.build15 import path_ok, checked, payload


def test_session_proof_is_not_a_login_ticket():
    async def run():
        app = FastAPI()
        address = "http://127.0.0.1:53611"
        ticket = "a" * 64
        app.add_middleware(DesktopSession, origin=address, ticket=ticket)

        @app.get("/")
        def home():
            return {"ok": True}

        @app.post("/x")
        def action():
            return {"ok": True}

        async def client():
            return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=address)

        async with await client() as user, await client() as outsider:
            assert (await user.get("/")).status_code == 403
            proof = (await user.get("/desktop-health")).text
            assert proof == hashlib.sha256(ticket.encode()).hexdigest()
            assert (await user.get("/__omega/" + proof)).status_code == 403
            response = await user.get("/__omega/" + ticket, follow_redirects=False)
            assert response.status_code == 303 and response.headers["location"] == "/#agent"
            assert response.headers["referrer-policy"] == "no-referrer"
            assert (await user.get("/")).status_code == 200
            assert (await outsider.get("/")).status_code == 403
            for headers in ({"Origin": "https://foreign.invalid"}, {"Host": "localhost:53611"},
                            {"Sec-Fetch-Site": "cross-site"}):
                assert (await user.get("/", headers=headers)).status_code == 403
            assert (await user.post("/x")).status_code == 403
            assert (await user.post("/x", headers={"Origin": address})).status_code == 200

    asyncio.run(run())


def test_unindexed_or_changed_payload(tmp_path):
    raw = b"public source"
    target = tmp_path / "example"
    target.write_bytes(raw)
    assert checked(tmp_path, target.name, hashlib.sha256(raw).hexdigest()) == raw
    with pytest.raises(ValueError):
        checked(tmp_path, target.name, "0"*64)
    with pytest.raises(ValueError):
        payload({"Ab": raw, "ab": raw}, tmp_path / "bundle")


@pytest.mark.parametrize("bad", ["", "/a", "../b", "a/./b", "a//b", "c:/x", "a\\x", "a:x", "a /y", "x."])
def test_no_bundle_path_escape(bad):
    assert not path_ok(bad)


def test_python_runtime_scope():
    lock = Path(__file__).resolve().parents[2]/"full/runtime15.lock"
    files = json.loads(lock.read_bytes())["files"]
    assert {"python.exe", "python312.dll", "DLLs/_sqlite3.pyd", "LICENSE.txt"} <= files.keys()
    assert all(path_ok(k) and len(v) == 64 for k, v in files.items())
    assert not any(k.endswith((".db", ".pyc", ".sqlite", ".key", ".pem")) and not
                   k.endswith("certifi/cacert.pem") for k in files)
    assert not any(k.startswith("vendor/bin/") or "site-packages" in k for k in files)

