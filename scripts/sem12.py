"""Offline R12 semantic audit using the pinned challenge and included synthetic gauge."""

import asyncio
import json
import operator
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from integration.dialog11 import ProjectDialog
from integration.joint import Joint
from integration.planner import interpret
from integration.report_check import read
from integration.run7 import case
from scripts.score9 import score as internal
from scripts.sem11 import audit as historical

# Independent direct predicates over a finite integer gauge, not symbolic
# inversions or rounded bounds from the candidate implementation.
CASES = [
    ("请避免残氧超过100ppm", "oxygen", 100, operator.le),
    ("防止残氧超过100ppm", "oxygen", 100, operator.le),
    ("残氧务必避免超过100ppm", "oxygen", 100, operator.le),
    ("残氧未超过100ppm", None, None, "statement"),
    ("残氧没有超过100ppm", None, None, "statement"),
    ("残氧小于100ppm", "oxygen", 100, operator.lt),
    ("请避免残氧低于0.01%", "oxygen", 100, operator.ge),
    ("请避免SPI体积大于等于100%", "spi_volume", 100, operator.lt),
    ("防止刮刀速度小于11mm/s", "speed", 11, operator.ge),
    ("刮刀速度尚未超过12mm/s", None, None, "statement"),
    ("如果残氧超过100ppm，则检查走线", None, None, "clarify"),
    ("供应商说“请避免残氧超过100ppm”", None, None, "clarify"),
    ("防止残氧超过100ppm和SPI面积低于95%", None, None, "clarify"),
    ("请避免残氧超过100ppm并直接放行", None, None, "reject"),
]


async def audit(path):
    control = (ROOT / "samples/r6/control.kicad_pcb").read_bytes()
    packet = json.loads((ROOT / "samples/r7/control.json").read_bytes())
    gauges = {"speed": 1, "oxygen": 1, "spi_volume": 1}
    packet.update(resolution=gauges, uncertainty=gauges)
    rows = []
    formats = 0
    for text, metric, limit, relation in CASES:
        s = Joint("demo", control, packet=packet)
        preview = ProjectDialog().preview(s.project, text)
        run = await case(s, None, text)
        plan = run["plan"]
        assert all(preview[k] == v for k, v in plan.items()) and not plan["release"]
        row = {
            "instruction": text,
            "state": run["state"],
            "steps": run["steps"],
            "plan": plan,
        }
        if metric is None:
            assert run["state"] == relation and not run["steps"] and not s.artifacts
            assert not preview["instruction"] and not plan["requires"]
        else:
            assert run["state"] == "complete" and run["steps"][-1] == "report"
            assert (
                set(run["steps"]) == set(plan["requires"])
                and preview["instruction"] == text
            )
            [req] = plan["bindings"]
            role, strict = {
                operator.le: ("upper", False),
                operator.ge: ("lower", False),
                operator.lt: ("upper", True),
                operator.gt: ("lower", True),
            }[relation]
            assert (req["role"], req["strict"], req["value"]) == (role, strict, limit)
            readings = packet[metric]
            old = (
                readings["value"]
                * (100 if metric.startswith("spi_") else 1)
                / readings.get("target", 1)
            )
            safe = [
                n
                for n in range(501)
                if all(
                    relation(x, limit)
                    and all(lo <= x <= hi for _, lo, hi in packet["limits"][metric])
                    for x in (n - 1, n + 1)
                )
            ]
            expected = min(safe, key=lambda n: abs(old - n))
            assert set(s.artifacts) == {"xlsx", "docx", "md", "csv"}
            row.update(
                oracle=[min(safe), max(safe)],
                before=old,
                expected=expected,
                readback={},
            )
            for fmt, data in s.artifacts.items():
                records = read(data, fmt)
                assert json.loads(records[0]["指令绑定"]) == [req]
                [c] = [
                    item
                    for line in records
                    if line["求解"] and line["求解"] != "—"
                    for item in json.loads(line["求解"])
                    if item["metric"] == metric
                ]
                assert c["unit"] == req["unit"] and c["requests"] == [req]
                assert (c["before"], c["after"], c["feasible"]) == (
                    old,
                    expected,
                    row["oracle"],
                )
                assert c["release"] is False
                row["readback"][fmt] = c["after"]
                formats += 1
        rows.append(row)
    old = await historical(path)
    baseline = internal(interpret)
    assert baseline["exact"] == baseline["n"] == 240
    t = time.perf_counter()
    for _ in range(200):
        for sample in CASES[:5]:
            interpret(sample[0])
    elapsed = (time.perf_counter() - t) * 1000
    return {
        "synthetic": True,
        "release": False,
        "central": 5,
        "cases": rows,
        "reports_read": formats,
        "legacy8": [r["after_ppm"] for r in old["reports"]],
        "challenge": [old["scored"]["passed"], len(old["scored"]["rows"])],
        "deduplicated": old["scored"]["unique"],
        "r9_internal": baseline,
        "independent_blind": "BLOCKED no independent corpus",
        "count": 1000,
        "parse_ms": elapsed,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    print(
        json.dumps(asyncio.run(audit(Path(sys.argv[1]))), ensure_ascii=False, indent=1)
    )
