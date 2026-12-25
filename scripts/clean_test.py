"""Run on Windows in an empty, private subdirectory with a clean Python and node_modules."""

import json
import subprocess
import os
import tempfile
import time
import socket
import urllib.request
from pathlib import Path
import psutil
import shutil

ROOT = Path(__file__).resolve().parents[1]


def run():
    with socket.socket() as sock:
        if sock.connect_ex(("127.0.0.1", 8765)) == 0:
            raise RuntimeError("port in use")
    workspace = ROOT / ".cache"
    workspace.mkdir(exist_ok=True)
    dest = Path(tempfile.mkdtemp(dir=workspace, prefix="new-"))

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT)

    sha = git("rev-parse", "HEAD").decode().strip()
    for path in (
        git("ls-tree", "-r", "--name-only", "-z", sha).decode().split("\0")[:-1]
    ):
        target = dest / path
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(git("show", sha + ":" + path))
    start = time.monotonic()
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("MFG_") and k != "VIRTUAL_ENV"
    }
    env["PYTHONUTF8"] = "1"
    if os.getenv("R2_SEED_CACHE") == "1":
        for tool in ("uv", "npm"):
            shutil.copytree(workspace / tool, dest / ".cache" / tool)
        env.update(
            UV_OFFLINE="true",
            npm_config_prefer_offline="true",
            npm_config_fetch_retries="1",
        )
    print(dest.name, flush=True)
    with (dest / "install.log").open("wb") as log:
        code = subprocess.call(
            ["cmd.exe", "/d", "/c", "install.cmd"],
            cwd=dest,
            env=env,
            stdout=log,
            stderr=-2,
        )
        if code:
            raise RuntimeError("install.cmd exit " + str(code))
        duration = time.monotonic() - start
        proc = subprocess.Popen(
            ["cmd.exe", "/d", "/c", "start.cmd"],
            cwd=dest,
            env=env,
            stdout=log,
            stderr=-2,
        )
        try:
            for i in range(50):
                if proc.poll() is not None:
                    raise RuntimeError("start.cmd exited")
                try:
                    base = "http://127.0.0.1:8765"
                    assert (
                        b'id="root"' in urllib.request.urlopen(base, timeout=2).read()
                    )
                    assert (
                        json.load(
                            urllib.request.urlopen(base + "/api/projects", timeout=2)
                        )["projects"]
                        == []
                    )
                    break
                except OSError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("startup timeout")
        finally:
            if proc.poll() is None:
                for child in reversed(
                    psutil.Process(proc.pid).children(recursive=True)
                ):
                    try:
                        child.terminate()
                    except psutil.NoSuchProcess:
                        pass
                proc.terminate()
                proc.wait()
    record = dict(
        revision=sha,
        seeded_download_cache=os.getenv("R2_SEED_CACHE") == "1",
        install_seconds=round(duration, 3),
        startup_seconds=round(time.monotonic() - start - duration, 3),
        command="install.cmd && start.cmd",
        install_exit=code,
        expected="fresh venv and npm ci, local HTML and empty project list",
        actual="HTTP 200 HTML + API; test process stopped after probe",
        exit=0,
    )
    (ROOT / "runtime").mkdir(exist_ok=True)
    (ROOT / "runtime/clean.json").write_text(json.dumps(record, indent=2))
    print(record)


if __name__ == "__main__":
    run()
