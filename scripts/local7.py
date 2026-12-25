"""Run the approved Qwen bundle on Windows CPU. No installer or external model calls."""

import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def check_bundle(home):
    """Require pinned GGUF, pinned distribution and byte-identical executable files."""
    if home.is_symlink() or not home.is_dir():
        raise ValueError("bundle directory")
    for name, _, size, sha, _ in json.loads(
        (ROOT / "evidence/r7/engine.json").read_bytes()
    ):
        path = home / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
            raise ValueError("missing bundle object")
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != sha:
                raise ValueError("bundle hash")
    with ZipFile(home / "llama.bin") as z:
        allowed = {n for n in z.namelist() if n.endswith((".dll", "llama-server.exe"))}
        if "llama-server.exe" not in allowed:
            raise ValueError("layout")
        for n in allowed:
            p = home / n
            if p.is_symlink() or p.read_bytes() != z.read(n):
                raise ValueError("different library")
    if {
        p.name for p in home.iterdir() if p.suffix.lower() in (".dll", ".exe")
    } != allowed:
        raise ValueError("unexpected library")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument(
        "--authorized", type=Path, help="run field qualification instead of the UI"
    )
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--semantic", action="store_true")
    args = parser.parse_args()
    if os.name != "nt":
        raise SystemExit("registered inference distribution is Windows x64 only")
    import psutil

    if (
        psutil.virtual_memory().available < 2700 * 1024**2
        or psutil.swap_memory().free < 3 * 1024**3
    ):
        raise MemoryError("inference headroom")
    home = args.bundle.absolute()
    check_bundle(home)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    model = "Qwen3-1.7B-Q8_0"
    cmd = [
        str(home / "llama-server.exe"),
        "-m",
        str(home / "qwen.gguf"),
        "--alias",
        model,
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "-ngl",
        "0",
        "-t",
        "4",
        "-tb",
        "4",
        "-np",
        "1",
        "-c",
        "4096",
        "--jinja",
        "--no-webui",
        "--offline",
        "--reasoning-budget",
        "0",
    ]
    scratch = ROOT / "runtime" / "inference"
    scratch.mkdir(parents=True, exist_ok=True)
    env = {
        k: os.environ[k]
        for k in (
            "SystemRoot",
            "WINDIR",
            "ComSpec",
            "PATHEXT",
            "PROCESSOR_ARCHITECTURE",
            "NUMBER_OF_PROCESSORS",
            "OS",
        )
        if k in os.environ
    }
    for k in (
        "TEMP",
        "TMP",
        "HOME",
        "USERPROFILE",
        "LOCALAPPDATA",
        "APPDATA",
        "LLAMA_CACHE",
    ):
        env[k] = str(scratch)
    env.update(
        PATH=str(home) + os.pathsep + str(Path(env["SystemRoot"]) / "System32"),
        PYTHONUTF8="1",
        NO_PROXY="localhost,127.0.0.1",
    )
    proc = subprocess.Popen(
        cmd,
        cwd=scratch,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    import threading

    def guard():
        server = psutil.Process(proc.pid)
        while proc.poll() is None:
            try:
                if server.memory_info().peak_wset > 3 * 1024**3:
                    proc.terminate()
                    return
            except psutil.NoSuchProcess:
                return
            time.sleep(0.1)

    threading.Thread(target=guard, daemon=True).start()
    try:
        proxy_free = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{port}"
        for _ in range(180):
            if proc.poll() is not None:
                raise RuntimeError("server stopped")
            try:
                with proxy_free.open(base + "/health", timeout=1) as r:
                    if r.status == 200:
                        break
            except OSError:
                time.sleep(0.25)
        else:
            raise RuntimeError("server not ready")
        env.update(
            MFG_VERIFIED_PID=str(proc.pid),
            MFG_R6_LOCAL="1",
            MFG_BASE_URL=base + "/v1",
            MFG_MODEL=model,
        )
        if args.authorized:
            target = [
                "scripts/lead10.py" if args.semantic else "scripts/live_model.py",
                "--authorized",
                str(args.authorized.resolve()),
            ]
            if args.snapshot:
                target += ["--snapshot", str(args.snapshot.resolve())]
        else:
            if args.snapshot or not (ROOT / "web/dist/index.html").is_file():
                raise ValueError(
                    "run install.cmd first, snapshot is for qualification only"
                )
            target = [
                "-m",
                "uvicorn",
                "mfg.api:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8765",
                "--no-access-log",
                "--no-proxy-headers",
            ]
            print("http://127.0.0.1:8765/", flush=True)
        raise SystemExit(
            subprocess.call([sys.executable, "-B", *target], cwd=ROOT, env=env)
        )
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(15)


if __name__ == "__main__":
    main()
