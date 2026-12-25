"""R13 combined regression: inherited R12 gate (1237) + new R13 tests, recorded to evidence."""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runtime"
OUT.mkdir(exist_ok=True)
ENV = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONUTF8="1")


def inherited():
    start = time.monotonic()
    res = subprocess.run(
        [sys.executable, "-B", "scripts/regression.py"],
        cwd=str(ROOT), env=ENV, capture_output=True, text=True, timeout=3600,
    )
    (OUT / "r13_inherited.log").write_text((res.stdout or "") + (res.stderr or ""), encoding="utf-8")
    if res.returncode != 0:
        raise RuntimeError("inherited regression failed: " + (res.stdout[-500:] or "") + (res.stderr[-500:] or ""))
    reg = json.loads((OUT / "regression.json").read_text(encoding="utf-8"))
    # regression.py already asserts `verify.py` prints 18 checks (manufacturing_data)
    # and test45 32/32; verify checks are not part of results["r45"].
    counts = {k: (len(reg[k]["checks"]) if k == "r3" else len(reg[k])) for k in
              ("r2", "r45", "r6", "r7", "r8", "r9", "r10", "r11", "r12", "r3")}
    return {
        "exit": res.returncode,
        "seconds": round(time.monotonic() - start, 2),
        "counts": counts,
        "verifyChecks": 18,
        "historical": counts["r2"] + counts["r45"] + 18 + counts["r6"] + counts["r7"] + counts["r8"] + counts["r9"] + counts["r10"] + counts["r11"] + counts["r3"],
        "r12": counts["r12"],
        "total": sum(counts.values()) + 18,
        "stdoutTail": res.stdout.strip().splitlines()[-1] if res.stdout.strip() else "",
    }


def r13_tests():
    start = time.monotonic()
    xml = OUT / "r13.xml"
    if xml.exists():
        xml.unlink()
    res = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "tests/r13", "-q", "--no-header",
         "-p", "no:cacheprovider", f"--junitxml={xml}"],
        cwd=str(ROOT), env=ENV, capture_output=True, text=True, timeout=900,
    )
    (OUT / "r13_tests.log").write_text((res.stdout or "") + (res.stderr or ""), encoding="utf-8")
    root = ElementTree.parse(xml).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    cases = [c for s in suites for c in s.iter("testcase")]
    failures = [c for c in cases if c.find("failure") is not None or c.find("error") is not None]
    skipped = [c for c in cases if c.find("skipped") is not None]
    names = sorted(f"{c.get('classname')}::{c.get('name')}" for c in cases)
    return {
        "exit": res.returncode,
        "seconds": round(time.monotonic() - start, 2),
        "tests": len(cases),
        "failures": len(failures),
        "skipped": len(skipped),
        "names": names,
        "files": sorted({n.split("::")[0].split(".")[1] for n in names}),
    }


def main():
    inh = inherited()
    new = r13_tests()
    ok = inh["exit"] == 0 and inh["total"] == 1237 and new["exit"] == 0 and new["failures"] == 0 and new["skipped"] == 0
    evidence = {
        "round": "MFG-V02-R13",
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "platform": "windows",
        "windows": {"inherited": inh, "r13": new, "total": inh["total"] + new["tests"]},
        "ok": ok,
        "linux": {"status": "see evidence/r13/linux.json or docs/R13_RUN.md"},
    }
    (ROOT / "evidence/r13/regression.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    print(json.dumps({"ok": ok, "inherited": inh["total"], "counts": inh["counts"],
                      "r13": new["tests"], "failures": new["failures"], "skipped": new["skipped"],
                      "total": inh["total"] + new["tests"]}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())