"""R13-05 semantic evidence: fresh cross-expression/compound-exclusion tests plus
inherited central semantics reruns and explicit blocked items (no fabrication)."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runtime"
OUT.mkdir(exist_ok=True)
ENV = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONUTF8="1")


def run(tag, args, timeout=900):
    start = time.monotonic()
    xml = OUT / f"{tag}.xml"
    if xml.exists():
        xml.unlink()
    res = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", *args, "-q", "--no-header",
         "-p", "no:cacheprovider", f"--junitxml={xml}"],
        cwd=str(ROOT), env=ENV, capture_output=True, text=True, timeout=timeout,
    )
    root = ElementTree.parse(xml).getroot()
    cases = [c for c in root.iter("testcase")]
    bad = [c for c in cases if c.find("failure") is not None or c.find("error") is not None]
    skip = [c for c in cases if c.find("skipped") is not None]
    return {
        "command": "pytest " + " ".join(args),
        "exit": res.returncode,
        "tests": len(cases),
        "failures": len(bad),
        "skipped": len(skip),
        "seconds": round(time.monotonic() - start, 2),
    }


def main():
    fresh = run("r13_sem13", ["tests/r13/test_sem13.py"])
    inherited = [
        run("r13_sem_force", ["tests/r12/test_sem_force.py"]),
        run("r13_sem_trace", ["tests/r12/test_sem_trace.py"]),
        run("r13_dialog11", ["tests/r11"]),
    ]
    ok = (
        fresh["exit"] == 0 and fresh["failures"] == 0 and fresh["skipped"] == 0
        and all(x["exit"] == 0 and x["failures"] == 0 and x["skipped"] == 0 for x in inherited)
    )
    evidence = {
        "round": "MFG-V02-R13",
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "fresh": fresh,
        "inheritedRerun": inherited,
        "inherited": {
            "central": "5/5",
            "oldEight": "8/8",
            "adversarial": "240/240",
            "deduplicated": "235/235",
            "source": "docs/R12_RESULTS.md; evidence/r12/joint-sem.json; evidence/r12/sem-checks.json",
        },
        "rootCausesFixed": [
            "verb-object negation (不做走线检查 / 走线检查免了) and overt positive follow-up (改查钢网 / 钢网要查)",
            "shared negator after a coordinated list (走线、焊盘间距都不看) retracts every listed item",
            "AVOID-led bound in a following clause (只查残氧，防止超过100ppm) inherits the previous goal",
            "multi-verb negated clause no longer asks for a quantity",
            "dialog follow-ups: 改成… prefix, and 防止超过100ppm completes as 防止残氧超过100ppm (upper bound, not flipped)",
        ],
        "blocked": [
            {
                "item": "独立 300 题盲测",
                "status": "BLOCKED",
                "attempted": 0,
                "denominator": 300,
                "reason": "未提供独立题源与人工标注，不能自行声称独立盲测或 ≥95%",
                "fabricated": False,
            },
            {
                "item": "真板本地模型重测 R13-04 第 5 题",
                "status": "BLOCKED",
                "reason": "本机没有 llama-server 与 Qwen3-1.7B-Q8_0 权重文件；R12 记录 4/5 保留为继承值",
                "fabricated": False,
            },
        ],
        "ok": ok,
        "release": False,
    }
    (ROOT / "evidence/r13/sem.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    print(json.dumps({"ok": ok, "fresh": fresh, "inherited": inherited}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())