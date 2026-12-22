import asyncio
import json
import sys
from dataclasses import asdict
from pathlib import Path

import httpx
import pytest

from integration.agent import Local
from integration.catalog import Catalog
from integration.links import R2, R45, Key, current
from integration.session import check_links, lookup

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "manufacturing_data"))
from store45 import connect
from test45 import fixture
from workflow import Flow


def test_tombstone(tmp_path):
    # Controlled test register. No field records or real approvals.
    dbfile = tmp_path / "local.sqlite"
    db = connect(dbfile)
    flow = Flow(db, "sandbox")
    data = fixture("test", "V1", "fixture")
    data.update(
        domain="DFM",
        kind="synthetic",
        locator="L1",
        unit="mm",
        applicability="native-design-only",
    )
    flow.ingest(data, "minimum track width")
    db.execute("UPDATE source SET state='reviewed',reviewer='mock'")
    db.commit()
    catalog = Catalog(dbfile, "sandbox")
    candidate = catalog.search(next_query())
    assert len(candidate) == 1
    row = {
        "id": "width/T1",
        "rule": "width",
        "object": "T1",
        "domain": "DFM",
        "unit": "mm",
        "version": "LAB-1",
        "effective": False,
    }
    result = {
        "project": "sandbox",
        "rows": [row],
        "meta": ["P40", "B", "STD"],
        "candidates": {"DFM": candidate},
    }
    key = Key.from_row(
        "sandbox", tuple(result["meta"]), row, "DFM", "native-design-only"
    )
    approval = {
        "key": asdict(key),
        "identity": asdict(current(db, "sandbox", "test").identity),
        "reviewer": "mock",
        "until": "2099-01-01",
        "approved": True,
        "conflict": False,
        "software": R2,
        "data": R45,
    }
    (tmp_path / "r6-grants.json").write_text(json.dumps([approval]))
    check_links(result, catalog, initial=True)
    assert not row["effective"]
    flow.withdraw("test")
    check_links(result, catalog)
    assert not result["candidates"].get("DFM") and not row["effective"]
    db.close()


def next_query():
    from integration.catalog import Query

    return Query("DFM", "minimum track width")


def test_broken_store_keeps_calculations(tmp_path):
    path = tmp_path / "empty"
    path.write_bytes(b"not a database")
    assert lookup(Catalog(path, "sandbox")) == ("failed", {})


def test_incomplete_sse():
    async def receive():
        def reply(_):
            return httpx.Response(
                200,
                text='data: {"choices":[{"delta":{"content":"par"}}]}\n\ndata: [DONE]\n\n',
            )

        p = Local("http://127.0.0.1:1234/v1", "local", httpx.MockTransport(reply))
        with pytest.raises(httpx.ReadError):
            _ = [d async for d in p.stream([], [])]

    asyncio.run(receive())
