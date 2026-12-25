"""R13-07: re-execute the synthetic process / stencil / qualification closed loop.

Compares fresh deterministic outputs with the inherited R12 evidence and records
what cannot be closed without real manufacturing data (independent approval and
sign-off remain BLOCKED; HOLD is preserved).
"""

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def canon(obj) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def run(script: str) -> str:
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    res = subprocess.run(
        [sys.executable, "-B", script], cwd=str(ROOT), env=env,
        capture_output=True, text=True, timeout=600,
    )
    if res.returncode != 0:
        raise RuntimeError(f"{script} exit {res.returncode}: {res.stderr[-400:]}")
    return res.stdout


def main() -> int:
    out = ROOT / "evidence/r13"
    out.mkdir(parents=True, exist_ok=True)
    process = json.loads(run("scripts/process12.py"))
    qual = json.loads(run("scripts/qualification.py"))
    ref_process = json.loads((ROOT / "evidence/r12/process.json").read_text(encoding="utf-8"))
    ref_qual = json.loads((ROOT / "evidence/r12/joint-qualification.json").read_text(encoding="utf-8"))

    env = dict(os.environ, PYTHONPATH=str(ROOT))
    nine = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "tests/r12/test_review12.py",
         "-k", "ineffective_lifecycle", "-q", "--no-header", "-p", "no:cacheprovider"],
        cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=300,
    )
    summary = (nine.stdout.strip().splitlines() or [""])[-1]

    sides = process["Sofle_geometry_only"]
    openings = sum(int(v["count"]) for v in sides.values())
    special = sum(int(v["custom"]) for v in sides.values())
    changed = sum(int(v["changed"]) for v in sides.values())
    margin = min(float(v["min_margin_mm"]) for v in sides.values())
    bridge = min(float(v["min_bridge_mm"]) for v in sides.values())
    delta = sum(float(v["volume_delta_mm3"]) for v in sides.values())
    for v in sides.values():
        assert v["release"] is False and process["release"] is False

    evidence = {
        "round": "MFG-V02-R13",
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "release": False,
        "hold": True,
        "syntheticOnly": True,
        "freshRecheck": {
            "process": {
                "command": "python -B scripts/process12.py",
                "canonicalSha256": canon(process),
                "r12CanonicalSha256": canon(ref_process),
                "identical": process == ref_process,
                "openings": openings,
                "specialOpenings": special,
                "changedRectangles": changed,
                "minMarginMm": round(margin, 9),
                "minBridgeMm": round(bridge, 6),
                "volumeDeltaMm3": round(delta, 9),
                "sides": {
                    k: {kk: v[kk] for kk in ("count", "custom", "changed", "min_margin_mm", "min_bridge_mm", "volume_delta_mm3", "release")}
                    for k, v in sides.items()
                },
            },
            "qualification": {
                "command": "python -B scripts/qualification.py",
                "central": qual["central"],
                "r12Central": ref_qual["central"],
                "centralIdentical": qual["central"] == ref_qual["central"],
                "liveModel": qual.get("live_model"),
            },
            "nineRefusals": {
                "command": "pytest tests/r12/test_review12.py -k ineffective_lifecycle",
                "summary": summary,
                "passed": 9 if "9 passed" in summary else 0,
                "exit": nine.returncode,
            },
        },
        "inheritedClosedLoop": {
            "source": "docs/R12_RESULTS.md + evidence/r12/{net,joint-chain,joint-eye,joint-qualification,process,process_cad}.json + evidence/r10/native10.json",
            "pads": 1494,
            "designators": 205,
            "holes": 1081,
            "missingEvidencePerVersion": 26,
            "openings": 250,
            "specialOpenings": 116,
            "waveWindowMarginMm": 0.01093,
            "qualificationRows": 446,
            "qualificationEffective": 0,
        },
        "blocked": [
            {
                "item": "独立批准与独立签审各≥1",
                "status": "BLOCKED",
                "reason": "真实资料未齐：两版料表、受控坐标、实际钢网、ECN 与独立标注缺失；签审关闭 0/1",
                "fabricated": False,
            },
            {
                "item": "载具与工艺实体验证（材料、热电偶、SPI、装卸、实物）",
                "status": "BLOCKED",
                "reason": "只有合成公差演算与原板几何，没有产线实测与实物",
                "fabricated": False,
            },
        ],
    }
    payload = json.dumps(evidence, ensure_ascii=False, indent=1)
    (out / "process.json").write_text(payload + "\n", encoding="utf-8")
    print(json.dumps({
        "process_identical": process == ref_process,
        "openings": openings, "special": special, "changed": changed,
        "min_margin": margin, "bridge": bridge, "delta": round(delta, 6),
        "central": qual["central"], "central_identical": qual["central"] == ref_qual["central"],
        "nine": summary,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())