"""Additional probes use independently specified object universes."""

from collections import Counter
import itertools
import copy
import json
import asyncio
import pytest
import httpx
from mfg import model
from mfg.review import ROOT, DEMO, review
from .test_review import sample, change, find, GOLD


@pytest.mark.parametrize("key", GOLD["B"])
def test_actual_boundary(key):
    policy = copy.deepcopy(DEMO)
    policy["version"] = "LAB-edge"
    policy["rules"][key.split("/")[0]][1] = GOLD["B"][key]
    row = find(review(sample("B"), policy=policy), key)
    assert row["status"] == "PASS" and abs(row["limit"] - row["value"]) < 1e-5


def test_lost_foil():
    prev = review(sample("B"))
    f = sample("C")
    del f["FFoil.gbr"]
    r = review(f, prev)
    for i in r["issues"]:
        if i["ID"] in (
            "coverage/R1.1",
            "aspect/R1.1#1",
            "volume/R1.1#1",
            "extra/FFoil@[30.0, 20.0]",
        ):
            assert i["状态"] == "不可比"


def test_unsupported():
    f = sample()
    change(f, lambda m: m.update(step=True))
    assert find(review(f), "areaRatio/R1.1#1")["status"] == "UNKNOWN"
    change(f, lambda m: m.update(panel=True))
    with pytest.raises(ValueError):
        review(f)
    f = sample()
    f["board.kicad_pcb"] = f["board.kicad_pcb"].replace(b"20240108", b"20200101")
    assert review(f)["inventory"]["pcb"]["status"] == "BLOCKED"
    f = sample()
    f["FPaste.gbr"] = f["FPaste.gbr"].replace(b"Top", b"Bot")
    assert review(f)["inventory"]["FPaste"]["status"] == "BLOCKED"


def test_all_stencil():
    pads = "R1.1 R1.2 R2.1 R2.2 U1.1 C1.1 C1.2 C2.1 C2.2 C3.1 C3.2".split()
    bad = {
        "missing/R1.2",
        "extra/FFoil@[30.0, 20.0]",
        "coverage/R1.1",
        "coverage/R1.2",
        "bridge/FFoil2+FFoil3",
        "areaRatio/R1.1#1",
        "aspect/R1.1#1",
        "volume/R1.1#1",
        "shift/R1.1#1",
    }
    data = []
    summary = []
    for v in "ABCD":
        windows = [p + "#1" for p in pads if not (v == "B" and p == "R1.2")] + [
            "U1.1#2"
        ]
        bridges = [
            "+".join(sorted(pair))
            for side in "FB"
            for pair in itertools.combinations(
                [side + "Foil" + str(i) for i in range(6)], 2
            )
        ]
        keys = {
            "missing": pads,
            "extra": pads + (["FFoil@[30.0, 20.0]"] if v == "B" else []),
            "shift": windows,
            "bridge": bridges,
            "coverage": pads,
            "aspect": windows,
            "volume": windows,
            "areaRatio": windows,
        }
        r = review(sample(v))
        for rule, ids in keys.items():
            rows = [q for q in r["rows"] if q["rule"] == rule]
            assert sorted(ids) == sorted(q["object"] for q in rows)
            cnt = Counter()
            for x in rows:
                fail = v == "B" and x["id"] in bad
                expected = "FAIL" if fail else "PASS"
                assert x["status"] == expected
                label = "TP" if fail else "TN"
                data.append([v, x["id"], label, x["value"], expected])
                cnt[label] += 1
            summary.append(
                dict(
                    revision=v,
                    rule=rule,
                    total=len(ids),
                    TP=cnt["TP"],
                    TN=cnt["TN"],
                    FP=0,
                    FN=0,
                    unknown=0,
                    skipped=0,
                )
            )
    (ROOT / "runtime").mkdir(exist_ok=True)
    (ROOT / "runtime/stencil.json").write_text(
        json.dumps(dict(summary=summary, objects=data), indent=1)
    )


def test_mixed_artwork():
    f = sample("C")
    f["FFoil.gbr"] = sample("B")["FFoil.gbr"]
    assert review(f)["inventory"]["FFoil"]["status"] == "BLOCKED"


def test_mock_protocol(monkeypatch):
    # OpenAI wire format through httpx transport, no network
    monkeypatch.setenv("MFG_BASE_URL", "http://localhost:9988/v1")
    monkeypatch.setenv("MFG_MODEL", "mock")
    original = httpx.AsyncClient

    async def respond(req):
        body = json.loads(req.content)
        assert (
            body["tools"] and body["stream"] and req.url.path == "/v1/chat/completions"
        )
        return httpx.Response(
            200,
            content=b'data: {"choices":[{"delta":{"content":"A"}}]}\n\ndata: {"choices":[{"delta":{"content":"B"}}]}\n\ndata: [DONE]\n\n',
        )

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: original(transport=httpx.MockTransport(respond), **kw),
    )

    async def test():
        assert [x["content"] async for x in model.OpenAI().stream([], model.TOOLS)] == [
            "A",
            "B",
        ]

    asyncio.run(test())
