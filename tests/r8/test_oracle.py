import asyncio
import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from integration.agent import Controller, intent_plan
from integration.planner import interpret


def test_replay_with_dispatch():
    data = Path("samples/r8/holdout.json").read_bytes()
    protocol = json.loads(Path("evidence/r8/protocol.json").read_bytes())
    assert hashlib.sha256(data).hexdigest() == protocol["sha256"]
    items = json.loads(data)
    assert Counter(t["group"] for t in items) == dict.fromkeys(
        ["denied", "compound", "paraphrase", "missing", "single"], 10
    )

    async def run():
        for t in items:
            calls = []

            async def step(k, collector=calls):
                collector.append(k)
                return "unavailable" if k == "retrieve" else "done"

            p = interpret(t["input"])
            result = [
                x
                async for x in intent_plan(
                    Controller("fixture", step, True),
                    "fixture",
                    None,
                    asyncio.Event(),
                    t["input"],
                )
            ]
            assert all(p[k] == t[k] for k in ("action", "goals", "params", "missing"))
            if p["action"] != "plan":
                assert result[-1]["state"] == t["action"] and not calls
                continue
            assert result[-1]["state"] == "complete" and calls[-1] == "report"
            assert len(calls) == len(set(calls)) == len(p["requires"]) <= 8
            for name, need in p["requires"].items():
                assert set(need) <= set(calls[: calls.index(name)])

    asyncio.run(run())


@pytest.mark.parametrize("k", ["zones", "spi", "oxygen", "foil", "compound"])
def test_captured_model_trace(k):
    data = json.loads(Path("evidence/r8/live.json").read_bytes())
    record = data[k]
    assert record["mode"] == "model" and record["state"] == "complete"
    assert record["frames"] >= len(record["steps"]) > 1
    assert all(
        t["step"] in t["available"] and t["chunks"] > 0
        for t in record["trace"]
        if t["state"] == "tool"
    )
    assert record["process_complete"] is not True and record["release"] is False
    assert (
        data["cancel"]["additional"] == data["cancel"]["new_requests_after_cancel"] == 0
    )
    assert data["disconnect"]["state"] == "complete"
