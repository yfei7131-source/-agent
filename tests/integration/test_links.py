import csv
import json
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "manufacturing_data"))
from cli45 import adapter
from store45 import connect
from test45 import fixture
from workflow import Flow

from integration.links import (
    R2,
    R45,
    Grant,
    Key,
    current,
    evaluate,
    exportable,
    snapshot,
)


def csv_rows():
    with (ROOT / "samples/reports/P40-B.csv").open(
        encoding="utf-8-sig", newline=""
    ) as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["source"] = json.loads(r["source"])
    return rows


def key(r):
    return Key.from_row("sandbox", ("P40", "B", "STD"), r, "DFM", "etched-line")


def test_counterexample():
    db = connect(":memory:")
    s = Flow(db, "sandbox")
    s.ingest(fixture("irrelevant"), "synthetic unrelated source")
    rev = s.source("irrelevant")["revision"]
    rows = csv_rows()
    candidates = [adapter(s, r, "irrelevant", rev) for r in rows]
    assert len(rows) == 446 and all(
        not c["release"]
        and c["status"] == "pending"
        and c["ref"].startswith("695cd5c3")
        for c in candidates
    )
    doc = current(db, "sandbox", "irrelevant")
    assert doc.state == "pending"
    assert not any(evaluate(key(r), doc, None).effective for r in rows)
    assert R2 == "a04f157662a70e489c1c1a8283876aae26b0a4bb"
    assert R45 == "df281c5abb4254828aa474c5e3612dd3a5b22568"
    db.close()


@pytest.fixture
def record():
    db = connect(":memory:")
    s = Flow(db, "sandbox")
    doc = fixture("copper", "V7", "copper-lab")
    doc.update(domain="DFM", locator="L2", unit="mm", applicability="etched-line")
    s.ingest(doc, "header\nwidth reference for T1")
    db.execute("UPDATE source SET state='reviewed',reviewer='fixture-expert'")
    k = key(next(x for x in csv_rows() if x["id"] == "width/T1"))
    d = current(db, "sandbox", "copper")
    g = Grant(k, d.identity, "fixture-auditor", date(2099, 1, 1), approved=True)
    yield db, k, d, g
    db.close()


def test_positive_then_withdraw(record):
    db, k, d, g = record
    assert (
        d.identity.locator == "L2"
        and d.identity.edition == "V7"
        and d.identity.family == "copper-lab"
    )
    assert not evaluate(k, d, g).effective
    hit = evaluate(k, d, g, synthetic=True)
    assert hit.effective and not hit.release and hit.location == "L2"
    old = snapshot(db, k, g, synthetic=True)
    assert exportable(db, old, synthetic=True).effective
    Flow(db, "sandbox").withdraw("copper")
    assert not exportable(db, old, synthetic=True).effective
    assert old.invalidated
    with pytest.raises(PermissionError):
        old.export(db, synthetic=True)


@pytest.mark.parametrize(
    "field",
    [
        "project",
        "board",
        "revision",
        "variant",
        "row",
        "rule",
        "policy",
        "unit",
        "process",
        "object",
        "condition",
    ],
)
def test_wrong_scope(record, field):
    _, k, d, g = record
    assert not evaluate(
        replace(k, **{field: "mismatch"}), d, g, synthetic=True
    ).effective


@pytest.mark.parametrize(
    "field", ["source", "family", "edition", "revision", "locator", "digest"]
)
def test_wrong_source(record, field):
    _, k, d, g = record
    assert not evaluate(
        k,
        replace(d, identity=replace(d.identity, **{field: "wrong"})),
        g,
        synthetic=True,
    ).effective


@pytest.mark.parametrize(
    "change",
    [
        {"state": "pending"},
        {"state": "withdrawn"},
        {"rights": False},
        {"project": "foreign"},
        {"reviewer": ""},
        {"unit": "mil"},
        {"domain": "SMT"},
        {"condition": "milled"},
        {"intact": False},
    ],
)
def test_rejections(record, change):
    _, k, d, g = record
    assert not evaluate(k, replace(d, **change), g, synthetic=True).effective


@pytest.mark.parametrize(
    "change",
    [
        {"until": date(2000, 1, 1)},
        {"conflict": True},
        {"approved": False},
        {"reviewer": ""},
    ],
)
def test_bad_grant(record, change):
    _, k, d, g = record
    assert not evaluate(k, d, replace(g, **change), synthetic=True).effective


def test_fail_closed(record):
    db, k, _, g = record
    old = snapshot(db, k, g, synthetic=True)
    assert not evaluate(k, None, g).effective
    db.execute("UPDATE evidence SET body='changed'")
    assert not exportable(db, old, synthetic=True).effective
    db.execute("UPDATE evidence SET body='header'||char(10)||'width reference for T1'")
    assert not exportable(db, old, synthetic=True).effective
    other = Flow(db, "foreign")
    other.ingest(
        fixture("copper", "V7", "copper-lab"), "header\nwidth reference for T1"
    )
    assert not evaluate(
        k, current(db, "foreign", "copper"), g, synthetic=True
    ).effective
    assert not evaluate(
        k, current(db, "sandbox", "missing"), g, synthetic=True
    ).effective
