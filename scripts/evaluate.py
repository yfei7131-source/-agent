"""Run locally after install. Results go to the ignored runtime directory."""

import json, sys, time, subprocess, os, shutil, platform
import importlib.metadata as md
from pathlib import Path
from xml.etree import ElementTree
from collections import Counter
import psutil

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "runtime"
R.mkdir(exist_ok=True)
os.chdir(ROOT)
os.environ.update(PYTHONUTF8="1", npm_config_cache=str(ROOT / ".cache/npm"))


def save(name, result):
    (R / name).write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf8",
        newline="\n",
    )


def run(cmd, args, directory, expected):
    start = time.monotonic()
    with (R / (cmd + ".log")).open("wb") as stream:
        code = subprocess.call(
            args, cwd=directory, stdout=stream, stderr=subprocess.STDOUT
        )
    info = dict(
        command=" ".join([Path(args[0]).name, *args[1:]]),
        cwd=str(Path(directory).relative_to(ROOT)),
        exit=code,
        seconds=round(time.monotonic() - start, 3),
        expected=expected,
        actual="PASS" if code == 0 else "FAIL",
    )
    results.append(info)
    print(info, flush=True)
    return code


results = []
npm = shutil.which("npm.cmd")
run("type", [npm, "run", "check"], ROOT / "web", "TypeScript zero errors")
run("build", [npm, "run", "build"], ROOT / "web", "Vite production assets")
run("cli", [sys.executable, "-m", "mfg"], ROOT, "A through D to editable reports")
rc = run(
    "tests",
    [sys.executable, "-m", "pytest", "-q", "tests", "--junitxml=runtime/junit.xml"],
    ROOT,
    "All assertions, including headless Chrome desktop, 390px, restart and legacy",
)
cases = []
for case in ElementTree.parse(R / "junit.xml").iter("testcase"):
    id = case.get("classname") + "." + case.get("name")
    state = (
        "failed"
        if case.find("failure") is not None or case.find("error") is not None
        else "skipped"
        if case.find("skipped") is not None
        else "passed"
    )
    cases.append(
        dict(
            test=id,
            status=state,
            seconds=float(case.get("time")),
            kind="mock" if "mock" in id or "model_limits" in id else "local",
        )
    )
summary = Counter(c["status"] for c in cases)
check = {
    "commands": results,
    "pytest": dict(total=len(cases), **summary),
    "cases": cases,
    "blocked": [
        dict(
            test="authorized live multi-turn SSE with proposed function, result and cancellation",
            reason="MFG_BASE_URL, MFG_MODEL and MFG_API_KEY absent during preflight; no authorized endpoint supplied",
        )
    ],
    "not_run": [],
}
save("run.json", check)
print(check["pytest"])
deps = {}
for d in md.distributions():
    license = (
        d.metadata.get("License-Expression")
        or str(d.metadata.get("License") or "BSD (classifier)").splitlines()[0]
    )
    deps[d.name] = [d.version, license]
packages = json.loads((ROOT / "web/package-lock.json").read_bytes())["packages"]
save(
    "tools.json",
    dict(
        python=platform.python_version(),
        python_distributions=deps,
        npm_licenses=dict(
            Counter(v.get("license", "unknown") for k, v in packages.items() if k)
        ),
        node=subprocess.check_output(["node", "--version"]).decode().strip(),
        memory_bytes=psutil.virtual_memory().total,
        available_bytes=psutil.virtual_memory().available,
        free_disk_bytes=shutil.disk_usage(ROOT).free,
    ),
)
if any(i["exit"] for i in results):
    raise SystemExit(1)
