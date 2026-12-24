"""Recheck fixed central inputs, independent integer gauge oracle and exports."""

import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from integration.joint import Joint
from integration.planner import interpret
from integration.report_check import read
from integration.run7 import case
from scripts.score10 import score


async def audit(path):
    start = time.monotonic()
    before = json.loads((ROOT / "evidence/r10/before.json").read_bytes())
    scored = score(path)
    fixed = [i for i, _, ok, _ in before["rows"] if not ok]
    retained = [i for i, _, ok, _ in before["rows"] if ok]
    assert len(fixed) == 60 and len(retained) == 180 and len(scored["rows"]) == 240
    assert all(scored["rows"][i][2] for i in fixed + retained)
    assert scored["unique"] == [235, 235]
    control = (ROOT / "samples/r6/control.kicad_pcb").read_bytes()
    packet = json.loads((ROOT / "samples/r7/control.json").read_bytes())
    packet.update(resolution={"oxygen": 1}, uncertainty={"oxygen": 1})
    # Enumerate all integer readings whose worst-case limits obey both specifications.
    expected = [
        n for n in range(351) if all(0 <= m <= 350 and m <= 100 for m in (n - 1, n + 1))
    ]
    rows = []
    for prefix in ("不", "不能", "不得", "不可", "不允许", "禁止", "严禁", "不应"):
        text = "残氧" + prefix + "超过100ppm"
        session = Joint("demo", control, packet=packet)
        report = await case(session, None, text)
        assert report["state"] == "complete" and report["plan"] == interpret(text)
        traces = {}
        assert set(session.artifacts) == {"md", "xlsx", "csv", "docx"}
        for fmt, raw in session.artifacts.items():
            records = read(raw, fmt)
            [binding] = json.loads(records[0]["指令绑定"])
            assert (
                binding["quantity"],
                binding["role"],
                binding["strict"],
                binding["unit"],
            ) == ("oxygen_ppm", "upper", False, "ppm")
            [result] = [
                entry
                for row in records
                if row["求解"] and row["求解"] != "—"
                for entry in json.loads(row["求解"])
                if entry["metric"] == "oxygen"
            ]
            assert result["requests"] == [binding] and not result["release"]
            assert result["before"] == 400 and result["feasible"] == [
                min(expected),
                max(expected),
            ]
            assert result["after"] == max(expected)
            traces[fmt] = result["after"]
        rows.append(
            {
                "instruction": text,
                "binding": binding,
                "steps": report["steps"],
                "after_ppm": traces,
            }
        )
    return {
        "scored": scored,
        "original_errors": fixed,
        "original_passing": len(retained),
        "fixture": "synthetic control, oxygen uncertainty and resolution 1 ppm",
        "expected_ppm": max(expected),
        "reports": rows,
        "blind_300": "BLOCKED independent inputs unavailable",
        "elapsed_seconds": round(time.monotonic() - start, 4),
        "release": False,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    print(json.dumps(asyncio.run(audit(Path(sys.argv[1]))), ensure_ascii=False))
