"""First-pass local semantic + real board case, compact output only."""

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integration.__main__ import source_bytes
from integration.agent import Local
from integration.catalog import Catalog
from integration.joint import Joint
from integration.planner import interpret
from integration.run7 import case


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--authorized", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path)
    args = parser.parse_args()
    engine = Local.configured()
    if not engine:
        raise RuntimeError("no verified engine")
    start = time.monotonic()
    rows = []
    catalog = Catalog(args.snapshot, "live") if args.snapshot else None
    prev = None
    for board, text, cancel in [
        ("prior", "检查走线", False),
        ("Sofle", "检查走线", False),
        ("Sofle", "检查引用", False),
        ("Sofle", "残氧至少50ppm", False),
        ("Sofle", "不用查走线，仅查钢网", False),
        ("Sofle", "检查走线", True),
    ]:
        session = Joint(
            "live",
            source_bytes(args.authorized / (board + ".kicad_pcb"), board),
            prev,
            catalog,
        )
        t = time.monotonic()
        result = await case(session, engine, text, cancel=cancel, semantic=True)
        if board == "prior" and result["state"] == "complete":
            prev = session.result
        row = {
            k: result.get(k)
            for k in [
                "state",
                "plan",
                "sha256",
                "diff",
                "five_field_rows",
                "steps",
                "frames",
                "additional",
                "at_cancel",
                "release",
            ]
        }
        row.update(
            seconds=time.monotonic() - t,
            task=text,
            baseline=interpret(text)["goals"],
            board=board,
        )
        rows.append(row)
        print(
            board, text, result["state"], result["steps"], file=sys.stderr, flush=True
        )
    print(
        json.dumps(
            {
                "rows": rows,
                "peak": psutil.Process(int(os.environ["MFG_VERIFIED_PID"]))
                .memory_info()
                .peak_wset,
                "seconds": time.monotonic() - start,
            }
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
