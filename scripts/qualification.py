"""Public deterministic measurements. No actual model or factory data."""

import asyncio
import json
import sys
import time
from collections import Counter
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "manufacturing_data"))
from cli45 import adapter
from store45 import connect
from test45 import fixture
from workflow import Flow

from integration.agent import Controller, Local, plan
from integration.links import current, evaluate
from integration.session import Session
from tests.integration.test_links import csv_rows, key
from tests.integration.test_matrix import measure_matrix


async def scenario(cancel: bool):
    # Mock HTTP SSE, genuine local parsing, deterministic checks, refusal and export.
    actions = ["parse", "retrieve", "calculate", "cite", "report"]
    trace = []
    requests = 0

    def reply(req):
        nonlocal requests
        assert req.url.host == "127.0.0.1" and b"control.kicad_pcb" not in req.content
        requests += 1
        name = actions[requests - 1] if requests <= 5 else None
        delta = (
            {
                "tool_calls": [
                    {
                        "id": f"a{requests}",
                        "index": 0,
                        "function": {"name": name, "arguments": "{}"},
                    }
                ]
            }
            if name
            else {"content": "DONE"}
        )
        parts = [
            {"delta": delta},
            {"delta": {}, "finish_reason": "tool_calls" if name else "stop"},
        ]
        data = (
            "".join(
                "data: " + json.dumps({"choices": [part]}) + "\n\n" for part in parts
            )
            + "data: [DONE]\n\n"
        )
        return httpx.Response(200, text=data)

    model = Local("http://127.0.0.1:1234/v1", "test", httpx.MockTransport(reply))
    stop = asyncio.Event()
    s = Session("demo", (ROOT / "samples/r6/control.kicad_pcb").read_bytes())
    async for e in plan(Controller("demo", s.step), "demo", model, stop):
        trace.append(e)
        if cancel and e.get("step") == "retrieve":
            stop.set()
    if cancel:
        assert (
            trace[-1]["state"] == "cancelled"
            and trace[-1]["calls"] == requests == 2
            and not s.artifacts
        )
    else:
        assert (
            trace[-1]["state"] == "complete" and requests == 6 and len(s.artifacts) == 4
        )
    return {
        "mock_http": True,
        "requests": requests,
        "trace": trace,
        "post_cancel": 0 if cancel else "N/A",
    }


def run():
    start = time.monotonic()
    measured = measure_matrix()
    db = connect(":memory:")
    store = Flow(db, "sandbox")
    store.ingest(fixture("irrelevant"), "synthetic unrelated source")
    doc = current(db, "sandbox", "irrelevant")
    rows = csv_rows()
    before = [adapter(store, r, "irrelevant", doc.identity.revision) for r in rows]
    after = [evaluate(key(r), doc, None) for r in rows]
    summary = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "command": "python -B scripts/qualification.py",
        "syntheticP40": measured,
        "central": {
            "rows": len(rows),
            "status": Counter(r["status"] for r in rows),
            "before_pending": sum(x["status"] == "pending" for x in before),
            "effective": sum(x.effective for x in after),
            "releases": sum(x.release for x in after),
        },
        "mock_success": asyncio.run(scenario(False)),
        "mock_cancel": asyncio.run(scenario(True)),
        "live_model": {"status": "BLOCKED", "success": 0, "cancel": 0},
        "seconds": round(time.monotonic() - start, 3),
    }
    db.close()
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    run()
