import json
from copy import deepcopy
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from integration.links import Document, Grant, Identity, Key, evaluate
from integration.queue import ReviewQueue
from integration.review12 import design, pinned, reading, recheck


def board(which):
    b = json.loads(Path("evidence/r12/net.json").read_bytes())[which]
    return {
        "project": "local",
        "sha256": b["sha256"],
        "meta": ["Sofle", b["revision"], "v1"],
        "review_ledger": {"release": False},
        "rows": [
            {
                "id": r,
                "rule": r,
                "version": "r12",
                "object": "pcb",
                "domain": d,
                "locator": "board",
                "scope_key": ["local", "Sofle", "v1"],
                "status": "UNKNOWN",
                "unit": "mm",
                "fix": "review",
                "ecn": "不可比",
            }
            for d, r in [("DFM", "profile"), ("SMT", "paste"), ("NPI", "files")]
        ],
    }


def test_card_withdrawal_even_without_snapshot(tmp_path, monkeypatch):
    r = board("prior")
    path = tmp_path / "journal"
    path.write_text("[]")
    monkeypatch.setenv("MFG_R8_QUEUE", str(path))
    cards = reading(r, None)
    assert len(cards) == 3 and not any(c["approved"] for c in cards)
    ReviewQueue(path, "elsewhere").edit(cards[0]["id"], "withdraw")
    assert reading(r, None) == cards
    ReviewQueue(path, "local").edit(cards[0]["id"], "withdraw")
    assert reading(r, None) == cards[1:]
    path.write_text("corrupt")
    assert reading(r, None) == []


@pytest.mark.parametrize(
    "scenario",
    [
        "missing",
        "revoked",
        "rights",
        "changed",
        "expired",
        "unit",
        "wrong row",
        "same person",
        "conflict",
    ],
)
def test_ineffective_lifecycle(scenario):
    r = board("prior")
    c = json.loads(Path("samples/r12/public.json").read_bytes())["cards"][0]
    k = Key.from_row("local", r["meta"], r["rows"][1], "SMT", c["condition"])
    i = Identity(c["id"], "KiCad", c["version"], "1", "L191", c["span_sha256"])
    d = Document(
        "local",
        i,
        "reviewed",
        "fixture1",
        "SMT",
        "mm",
        c["condition"],
        "synthetic",
        True,
        True,
    )
    g = Grant(k, i, "fixture2", date.today(), True)
    assert evaluate(k, d, g, synthetic=True).effective
    assert not evaluate(k, d, g).effective
    if scenario == "missing":
        g = None
    elif scenario == "revoked":
        d = replace(d, state="withdrawn")
    elif scenario == "rights":
        d = replace(d, rights=False)
    elif scenario == "changed":
        d = replace(d, identity=replace(i, revision="2"))
    elif scenario == "expired":
        g = replace(g, until=date.today() - timedelta(days=1))
    elif scenario == "unit":
        k = replace(k, unit="ppm")
    elif scenario == "wrong row":
        k = replace(k, row="files")
    elif scenario == "same person":
        g = replace(g, reviewer=d.reviewer)
    elif scenario == "conflict":
        g = replace(g, conflict=True)
    assert not evaluate(k, d, g, synthetic=True).effective


def test_recheck_no_silent_closure():
    prior, current = board("prior"), board("sofle")
    prior["rows"][0]["review"] = "PRIVATE-NOTE"
    trial = deepcopy(current)
    recheck(trial, dict(prior, project="other"))
    assert trial == current
    recheck(current, prior)
    x = current["rows"][0]["followup"]
    assert not x["approved"] and not x["comparable"] and not x["release"]
    assert "PRIVATE-NOTE" not in json.dumps(current)
    assert "followup" not in current["rows"][1]
    assert x["source"] != x["target"]
    assert design(current)["status"] == "REJECT_NET"
    with pytest.raises(ValueError):
        design(dict(current, sha256=prior["sha256"]))
    with pytest.raises(ValueError):
        pinned("samples/r12/public.json", "0" * 64)
