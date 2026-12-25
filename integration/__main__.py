"""Offline demo by default. Field mode reads only fixed registered source files."""

import argparse
import asyncio
import csv
import json
import time
from io import BytesIO, StringIO
from pathlib import Path

import psutil
from docx import Document
from openpyxl import load_workbook

from integration.agent import Controller, Local, plan
from integration.catalog import Catalog
from integration.reference import compare_geometry
from integration.session import ROOT, Session


def verify(result, files):
    expected = [r["id"] for r in result["rows"]]
    records = list(csv.DictReader(StringIO(files["csv"].decode("utf-8-sig"))))
    assert expected == [r["id"] for r in records]
    workbook = load_workbook(BytesIO(files["xlsx"]), read_only=True, data_only=False)
    assert [r[0] for r in list(workbook["检查明细"].values)[1:]] == expected
    assert workbook["评审"]["B2"].data_type == "f"
    workbook.close()
    paragraphs = "\n".join(p.text for p in Document(BytesIO(files["docx"])).paragraphs)
    for text in (files["md"].decode("utf-8-sig"), paragraphs):
        assert (
            all(k in text for k in expected)
            and result["sha256"] in text
            and "禁止制造放行" in text
        )
    assert result["gate"] == "BLOCKED" and not result["release"]
    return {k: {"bytes": len(v), "row_ids": len(expected)} for k, v in files.items()}


def source_bytes(path: Path, version: str) -> bytes:
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 8_000_000:
        raise ValueError("invalid input")
    raw = path.read_bytes()
    if version != "control":
        import hashlib

        approved = json.loads((ROOT / "evidence/r6/boards.json").read_bytes())
        if (
            version not in ("prior", "Sofle")
            or hashlib.sha256(raw).hexdigest() != approved[version]["sha256"]
        ):
            raise ValueError("raw identity differs from approved revision")
    return raw


async def main():
    p = argparse.ArgumentParser()
    p.add_argument(
        "--authorized",
        type=Path,
        help="approved local folder with prior.kicad_pcb and Sofle.kicad_pcb",
    )
    p.add_argument(
        "--snapshot", type=Path, help="external R45 live SQLite snapshot, read only"
    )
    p.add_argument("--model", action="store_true")
    p.add_argument("--cancel", action="store_true")
    args = p.parse_args()
    provider = Local.configured() if args.model else None
    if args.model and not provider:
        raise SystemExit("BLOCKED: no authorized local model")
    if args.snapshot and not args.authorized:
        raise SystemExit("No private search in DEMO")
    project = "live" if args.authorized else "demo"
    catalog = Catalog(args.snapshot, project) if args.snapshot else None
    previous = None
    runs = []
    run = ROOT / "runtime" / ("r6-" + str(time.time_ns()))
    run.mkdir(parents=True)
    for version in ["prior", "Sofle"] if args.authorized else ["control"]:
        start = time.monotonic()
        source = (args.authorized or ROOT / "samples/r6") / (version + ".kicad_pcb")
        s = Session(project, source_bytes(source, version), previous, catalog)
        trace = []
        stop = asyncio.Event()
        async for e in plan(Controller(project, s.step), project, provider, stop):
            trace.append(e)
            if (
                args.cancel
                and e.get("step")
                and sum(x.get("state") == "tool" for x in trace) == 2
            ):
                stop.set()
        if args.cancel:
            assert (
                trace[-1]["state"] == "cancelled"
                and trace[-1]["calls"] == 2
                and not s.artifacts
            )
            runs.append({"version": version, "trace": trace, "later_tools": 0})
            break
        if trace[-1]["state"] != "complete":
            raise RuntimeError(trace)
        r = s.result
        check = compare_geometry(s.raw, s.board)
        out = run / version
        out.mkdir()
        (out / "review.json").write_text(
            json.dumps(r, ensure_ascii=False), encoding="utf8"
        )
        (out / "geometry.json").write_text(
            json.dumps(s.board, ensure_ascii=False), encoding="utf8"
        )
        for suffix, blob in s.artifacts.items():
            (out / ("review." + suffix)).write_bytes(blob)
        check["reports"] = verify(
            r, {k: (out / ("review." + k)).read_bytes() for k in s.artifacts}
        )
        # No document bodies, project paths, queries or raw board geometry in public statistics.
        runs.append(
            {
                "version": version,
                "input": r["sha256"],
                "trace": trace,
                "fidelity": check,
                "diff": r["diff"],
                "counts": r["coverage"],
                "retrieval": r["retrieval"],
                "candidates": {k: len(v) for k, v in r["candidates"].items()},
                "effective": r["effective"],
                "profile_gap_mm": r["gap_mm"],
                "checks": [[x["rule"], x["status"]] for x in r["rows"]],
                "release": r["release"],
                "seconds": round(time.monotonic() - start, 3),
                "rss_high_water": getattr(
                    psutil.Process().memory_info(), "peak_wset", None
                ),
            }
        )
        previous = r
    summary = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "type": "real design" if args.authorized else "synthetic",
        "model": "authorized loopback" if provider else "offline",
        "runs": runs,
    }
    (run / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
