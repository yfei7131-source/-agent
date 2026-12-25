"""R13 Linux evidence runner.

Run on the Linux verification host from the repository root with `python3.14`
(used by scripts/regression.py), Node/npm and Chromium on PATH
(`MFG_TEST_BROWSER=/usr/local/bin/chromium`). Writes evidence/r13/linux.json
and evidence/r13/linux-checks.json.
"""

import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runtime"
OUT.mkdir(exist_ok=True)
ENV = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONUTF8="1")


def cmd_out(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception as exc:  # pragma: no cover
        return f"unavailable: {type(exc).__name__}"


def main():
    if os.name == "nt":
        print("linux13.py is meant for the Linux host")
        return 2
    started = time.monotonic()
    res = subprocess.run(
        [sys.executable, "-B", "scripts/regression.py"],
        cwd=str(ROOT), env=ENV, capture_output=True, text=True, timeout=3600,
    )
    (OUT / "linux_inherited.log").write_text((res.stdout or "") + (res.stderr or ""), encoding="utf-8")
    if res.returncode != 0:
        print("inherited regression failed:\n", (res.stdout or "")[-1500:], (res.stderr or "")[-1500:])
        return 1
    reg = json.loads((OUT / "regression.json").read_text(encoding="utf-8"))
    counts = {k: (len(reg[k]["checks"]) if k == "r3" else len(reg[k])) for k in
              ("r2", "r45", "r6", "r7", "r8", "r9", "r10", "r11", "r12", "r3")}
    inherited_total = sum(counts.values()) + 18

    xml = OUT / "r13_linux.xml"
    if xml.exists():
        xml.unlink()
    t0 = time.monotonic()
    r13 = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "tests/r13", "-q", "--no-header",
         "-p", "no:cacheprovider", f"--junitxml={xml}"],
        cwd=str(ROOT), env=ENV, capture_output=True, text=True, timeout=900,
    )
    (OUT / "r13_linux_tests.log").write_text((r13.stdout or "") + (r13.stderr or ""), encoding="utf-8")
    root = ElementTree.parse(xml).getroot()
    cases = list(root.iter("testcase"))
    bad = [c for c in cases if c.find("failure") is not None or c.find("error") is not None]
    skipped = [c for c in cases if c.find("skipped") is not None]
    names = sorted(f"{c.get('classname')}::{c.get('name')}" for c in cases)
    new = {
        "exit": r13.returncode, "tests": len(cases), "failures": len(bad),
        "skipped": len(skipped), "seconds": round(time.monotonic() - t0, 2), "names": names,
    }
    ok = r13.returncode == 0 and not bad and not skipped and inherited_total == 1237
    env_info = {
        "system": cmd_out(["uname", "-a"]),
        "python": sys.version.split()[0],
        "python314": cmd_out(["python3.14", "--version"]),
        "node": cmd_out(["node", "--version"]),
        "npm": cmd_out(["npm", "--version"]),
        "browser": os.environ.get("MFG_TEST_BROWSER") or shutil.which("chromium") or shutil.which("chromium-browser") or "",
    }
    date = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    linux = {
        "round": "MFG-V02-R13",
        "date": date,
        "platform": "linux",
        "environment": env_info,
        "inherited": {"exit": res.returncode, "counts": counts, "verifyChecks": 18,
                      "historical": inherited_total - counts["r12"], "r12": counts["r12"],
                      "total": inherited_total, "seconds": round(time.monotonic() - started, 2)},
        "r13": {k: v for k, v in new.items() if k != "names"},
        "total": inherited_total + len(cases),
        "ok": ok,
        "commands": reg.get("commands", []),
    }
    checks = {
        "round": "MFG-V02-R13", "date": date, "platform": "linux", "ok": ok,
        "counts": counts, "verifyChecks": 18, "inheritedTotal": inherited_total,
        "r13Exit": r13.returncode, "r13Tests": len(cases), "r13Failures": len(bad),
        "r13Skipped": len(skipped), "r13Names": names,
        "environment": env_info,
    }
    out = ROOT / "evidence/r13"
    (out / "linux.json").write_text(json.dumps(linux, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out / "linux-checks.json").write_text(json.dumps(checks, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"ok": ok, "inherited": inherited_total, "counts": counts,
                      "r13": len(cases), "failures": len(bad), "skipped": len(skipped)}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())