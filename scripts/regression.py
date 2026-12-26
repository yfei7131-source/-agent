"""Offline R6 gate. Run with installed .venv, npm and Python 3.14 launcher."""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from xml.etree import ElementTree

import psutil

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "manufacturing_data"
OUT = ROOT / "runtime"
OUT.mkdir(exist_ok=True)
env = os.environ.copy()
env.update(
    PYTHONUTF8="1", npm_config_offline="true", npm_config_cache=str(ROOT / ".cache/npm")
)
results = {"commands": [], "date": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
py = [sys.executable, "-B"]
py45 = ["py", "-3.14", "-B"] if os.name == "nt" else ["python3.14", "-B"]


def run(tag, cmd, expected, cwd=ROOT):
    start = time.monotonic()
    path = OUT / (tag + ".log")
    peak = 0
    with path.open("wb") as log:
        proc = subprocess.Popen(
            cmd, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, env=env
        )
        root = psutil.Process(proc.pid)
        while proc.poll() is None:
            try:
                peak = max(
                    peak,
                    sum(
                        p.memory_info().rss
                        for p in [root] + root.children(recursive=True)
                    ),
                )
            except psutil.NoSuchProcess:
                pass
            time.sleep(0.06)
    info = {
        "command": " ".join([Path(cmd[0]).name, *cmd[1:]]),
        "cwd": cwd.relative_to(ROOT).as_posix(),
        "expected": expected,
        "exit": proc.returncode,
        "seconds": round(time.monotonic() - start, 3),
        "sampled_tree_rss": peak,
    }
    results["commands"].append(info)
    print(tag, info, flush=True)
    if proc.returncode:
        raise SystemExit("See runtime/" + tag + ".log")
    return path.read_text(encoding="utf8", errors="replace")


def cases(tag, folders):
    dst = "runtime/" + tag + ".xml"
    run(
        tag,
        py
        + [
            "-m",
            "pytest",
            "-q",
            *([] if os.name == "nt" else ["--capture=sys"]),
            *folders,
            "--junitxml=" + dst,
        ],
        "all pass, zero skips",
    )
    actual = {}
    for t in ElementTree.parse(ROOT / dst).iter("testcase"):
        name = t.get("classname") + "." + t.get("name")
        assert name not in actual and not any(
            t.find(k) is not None for k in ("failure", "error", "skipped")
        ), name
        actual[name] = float(t.get("time"))
    results[tag] = actual
    return set(actual)


def main():
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    for step in ("check", "build"):
        run(step, [npm, "run", step], "TypeScript/Vite exit 0", ROOT / "web")
    run("demo", py + ["-m", "mfg"], "P40 four revisions and editable reports")
    names = cases(
        "r2",
        [
            "tests/" + p
            for p in (
                "test_browser.py",
                "test_review.py",
                "test_extended.py",
                "test_platform.py",
            )
        ],
    )
    expected = {
        c["test"]
        for c in json.loads((ROOT / "evidence/run.json").read_bytes())["cases"]
    }
    assert len(names) == 77 and names == expected, names ^ expected
    r45 = run("r45", py45 + ["-m", "unittest", "-v", "test45"], "32/32", DATA)
    results["r45"] = re.findall(r"^(test_\w+) .*? \.\.\. ok\s*$", r45, re.MULTILINE)
    assert (
        len(results["r45"]) == 32
        and "Ran 32 tests" in r45
        and r45.strip().endswith("OK")
    )
    r3 = json.loads(run("r3", py45 + ["verify.py"], "18/18", DATA))
    assert len(r3["checks"]) == 18 and all(r3["checks"].values()) and not r3["failures"]
    results["r3"] = r3
    if (ROOT / "tests/integration").is_dir():
        new = cases("r6", ["tests/integration"])
        assert new and not new & names
        frozen = ROOT / "evidence/r6/final.json"
        if frozen.exists():
            ref = json.loads(frozen.read_bytes())
            assert (
                set(ref["r6"]) == new
                and set(ref["r45"]) == set(results["r45"])
                and r3["checks"] == ref["r3"]["checks"]
            )
    run(
        "gates",
        py + ["scripts/r6_gates.py"],
        "15 manifest/path, 2 identity and 1 chat interruption probes",
    )
    if (ROOT / "tests/r7").is_dir():
        additions = cases("r7", ["tests/r7"])
        assert additions and not additions & (names | new)
        reference = ROOT / "evidence/r7/windows.json"
        if reference.is_file():
            assert additions == set(json.loads(reference.read_bytes())["r7"])
    latest = cases("r8", ["tests/r8"])
    assert latest and not latest & (names | new | additions)
    ref8 = ROOT / "evidence/r8/windows.json"
    if ref8.is_file():
        assert latest == set(json.loads(ref8.read_bytes())["r8"])
    if (ROOT / "tests/r9").is_dir():
        r9 = cases("r9", ["tests/r9"])
        if len(r9) < 158:
            raise ValueError("incomplete R9 batch")
        record = ROOT / "evidence/r9/windows.json"
        if record.exists():
            assert r9 == set(json.loads(record.read_bytes())["r9"])
    r10 = cases("r10", ["tests/r10"])
    if len(r10) < 170 or r10 & (names | new | additions | latest | r9):
        raise ValueError("incomplete R10 batch")
    record = ROOT / "evidence/r10/windows.json"
    if record.exists() and r10 != set(json.loads(record.read_bytes())["r10"]):
        raise ValueError("R10 test identity")
    base = json.loads((ROOT / "evidence/r10/windows.json").read_bytes())
    for tag in ("r2", "r45", "r6", "r7", "r8", "r9", "r10"):
        if set(results[tag]) != set(base[tag]):
            raise ValueError("changed " + tag)
    if base["r3"]["checks"] != r3["checks"]:
        raise ValueError("historical gates")
    more = cases("r11", ["tests/r11"])
    if not more or any(
        more & set(results[x]) for x in ("r2", "r6", "r7", "r8", "r9", "r10")
    ):
        raise ValueError("new tests")
    frozen11 = json.loads((ROOT / "evidence/r11/windows.json").read_bytes())
    if more != set(frozen11["r11"]) or len(more) != 166:
        raise ValueError("R11 identity")
    additional = cases("r12", ["tests/r12"])
    if not additional or any(
        additional & set(results[k])
        for k in ("r2", "r45", "r6", "r7", "r8", "r9", "r10", "r11")
    ):
        raise ValueError("R12 identity collision")
    reference12 = ROOT / "evidence/r12/windows.json"
    if reference12.exists() and additional != set(
        json.loads(reference12.read_bytes())["r12"]
    ):
        raise ValueError("R12 identity")
    r13 = cases("r13", ["tests/r13"])
    refs = ROOT / "evidence/r13"
    for baseline in (
        json.loads((refs / "linux-checks.json").read_bytes())["r13Names"],
        json.loads((refs / "regression.json").read_bytes())["windows"]["r13"]["names"],
    ):
        assert len(r13) == 80 and r13 == {x.replace("::", ".", 1) for x in baseline}
    run("desktop14", py + ["check14.py"], "offline mocked R14 replay")
    new = cases("r15", ["tests/r15"])
    assert new and new.isdisjoint(r13)
    (OUT / "regression.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    print(
        "PASS",
        {
            k: len(v)
            for k, v in results.items()
            if k in ("r2", "r45", "r6", "r7", "r8", "r9", "r10", "r11", "r12")
        },
        "history",
        len(r3["checks"]),
    )


if __name__ == "__main__":
    main()
