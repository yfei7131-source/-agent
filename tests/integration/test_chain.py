import asyncio
import csv
import json
from io import BytesIO, StringIO
from pathlib import Path

import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from integration.agent import Controller, plan
from integration.session import Session
from mfg import api
from tests.integration.test_agent import STEPS, Script

ROOT = Path(__file__).resolve().parents[2]
RAW = (ROOT / "samples/r6/control.kicad_pcb").read_bytes()


@pytest.mark.parametrize("online", [False, True])
def test_full_detached(online):
    s = Session("p", RAW)

    async def run():
        return [
            evt
            async for evt in plan(
                Controller("p", s.step),
                "p",
                Script(STEPS) if online else None,
                asyncio.Event(),
            )
        ]

    events = asyncio.run(run())
    assert events[-1]["state"] == "complete" and events[-1]["calls"] == 5
    assert len(s.artifacts) == 4 and s.result["rows"][0]["value"] == 0.19
    assert s.result["gate"] == "BLOCKED" and s.result["retrieval"] == "unavailable"
    assert all(not r["effective"] for r in s.result["rows"])
    expected = [r["id"] for r in s.result["rows"]]
    csv_rows = list(csv.DictReader(StringIO(s.artifacts["csv"].decode("utf-8-sig"))))
    assert [r["id"] for r in csv_rows] == expected
    book = load_workbook(BytesIO(s.artifacts["xlsx"]), read_only=True)
    assert [r[0] for r in list(book["检查明细"].values)[1:]] == expected
    book.close()
    doc = Document(BytesIO(s.artifacts["docx"]))
    word = "\n".join(p.text for p in doc.paragraphs)
    for text in (word, s.artifacts["md"].decode("utf8")):
        assert all(k in text for k in expected) and "禁止制造放行" in text
    assert not s.result["release"]


def test_project_bound_history(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DB", tmp_path / "local.db")
    with TestClient(api.app, base_url=api.origin, headers={"X-MFG": "local"}) as c:
        p, q = [
            c.post("/api/projects", json={"name": name}).json()["id"]
            for name in ("p", "q")
        ]
        url = f"/api/{p}/r6"
        assert (
            c.post(url, files={"file": ("test.kicad_pcb", b"bad")}).status_code == 422
        )
        resp = c.post(url, files={"file": ("test.kicad_pcb", RAW)})
        events = [json.loads(s) for s in resp.text.splitlines()]
        assert events[-1]["state"] == "complete"
        key = events[-1]["id"]
        assert c.get(f"/api/{q}/r6/{key}").status_code == 404
        assert c.get(f"/api/{q}/r6/{key}/csv").status_code == 404
        row = c.get(url + "/" + key).json()["rows"][0]
        assert (
            c.post(
                url + "/" + key + "/note",
                json={"row": row["id"], "note": "需核对", "value": 99},
            ).status_code
            == 422
        )
        assert (
            c.post(
                url + "/" + key + "/note", json={"row": row["id"], "note": "需核对"}
            ).status_code
            == 200
        )
        assert "需核对" in c.get(url + "/" + key + "/csv").content.decode("utf-8-sig")
        assert c.get(url + "/" + key).json()["rows"][0]["value"] == 0.19
        assert c.get(url).json()[0]["id"] == key
