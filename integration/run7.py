"""Explicitly select a frozen field input or the included synthetic exercise."""

import argparse
import asyncio
import json
import time
from collections import Counter
from pathlib import Path

from integration.__main__ import source_bytes
from integration.agent import Controller, Local, intent_plan
from integration.catalog import Catalog
from integration.joint import Joint
from integration.planner import interpret
from integration.report_check import verify_reports
from integration.session import ROOT


async def case(
    session, engine, prompt, *, cancel=False, per_call=60, output=None, semantic=False
):
    stop = asyncio.Event()
    events = []
    before = []
    calls = []
    frames = 0

    async def execute(name):
        calls.append(name)
        return await session.step(name)

    session.plan = {"goals": []} if semantic and engine else interpret(prompt)
    flow = intent_plan(
        Controller(
            session.project,
            execute,
            structured=True,
            semantic_sink=(lambda p: setattr(session, "plan", p)) if semantic else None,
        ),
        session.project,
        engine,
        stop,
        prompt,
        per_call=per_call,
    )
    async for event in flow:
        if event["state"] == "stream":
            frames += 1
            if cancel and calls and not stop.is_set():
                before = list(calls)
                stop.set()
        else:
            events.append(event)
    terminal = events[-1]
    rec = {
        "intent": session.plan["goals"],
        "plan": session.plan,
        "trace": events,
        "mode": terminal["mode"],
        "state": terminal["state"],
        "steps": calls,
        "frames": frames,
        "release": False,
    }
    if cancel:
        assert (
            terminal["state"] == "cancelled"
            and before
            and calls == before
            and not session.artifacts
        )
        rec.update(at_cancel=len(before), additional=len(calls) - len(before))
    if terminal["state"] == "complete":
        r = session.result
        checks = verify_reports(r, session.artifacts)
        rec.update(
            sha256=r["sha256"],
            indexed=r["indexed"],
            dispositions=r["review_ledger"]["dispositions"],
            process_complete=r["extras"].get("process", {}).get("complete"),
            decision_count=sum(
                x["state"] in ("UNKNOWN", "BLOCKED")
                for x in r["review_ledger"]["missing"]
            ),
            open_rows=[
                {"rule": x["id"], "state": x["state"]}
                for x in r["review_ledger"]["missing"]
            ],
            microgap_mm=r["review_ledger"]["microgap_mm"],
            coverage=r["coverage"],
            diff=r["diff"],
            effective=r["effective"],
            domains=Counter(x["domain"] for x in r["rows"]),
            states=Counter(x["status"] for x in r["rows"]),
            five_field_rows=checks,
            clearance=next(
                (x["value"] for x in r["rows"] if x["rule"] == "clearance"), None
            ),
        )
        if output:
            output.mkdir(parents=True)
            for ext, data in session.artifacts.items():
                (output / ("review." + ext)).write_bytes(data)
            (output / "joint.json").write_text(
                json.dumps(r, ensure_ascii=False), encoding="utf8"
            )
    return rec


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--authorized",
        type=Path,
        help="operator directory containing the two registered originals",
    )
    ap.add_argument("--snapshot", type=Path)
    ap.add_argument(
        "--observations",
        type=Path,
        help="optional trusted local directory, one scope-bound JSON per version",
    )
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--instruction", default="分析板上走线几何与间距")
    args = ap.parse_args()
    if not args.authorized and (args.snapshot or args.observations):
        raise SystemExit("field inputs require authorized board")
    engine = Local.configured() if args.model else None
    if args.model and not engine:
        raise SystemExit(
            "no approved loopback model, omit --model for deterministic operation"
        )
    project = "live" if args.authorized else "demo"
    catalog = Catalog(args.snapshot, project) if args.snapshot else None
    prev = None
    runs = []
    out = ROOT / "runtime" / ("r7-" + str(time.time_ns()))
    for name in ("prior", "Sofle") if args.authorized else ("control",):
        raw = source_bytes(
            (args.authorized or ROOT / "samples/r6") / (name + ".kicad_pcb"), name
        )
        packet = None
        observation = args.observations if args.authorized else ROOT / "samples/r7"
        if observation:
            file = observation / (name + ".json")
            if file.exists():
                if file.is_symlink() or file.stat().st_size > 1000000:
                    raise ValueError("unsafe input")
                packet = json.loads(file.read_bytes())
        s = Joint(project, raw, prev, catalog, packet=packet)
        record = await case(s, engine, args.instruction, output=out / name)
        runs.append(record)
        if record["state"] != "complete":
            raise SystemExit("incomplete " + record["state"])
        prev = s.result
    print(
        json.dumps(
            {
                "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "scope": project,
                "runs": runs,
                "output": out.name,
                "gate": "HOLD",
            },
            indent=1,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
