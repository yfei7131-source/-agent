"""Bind the loopback port to the verified CPU bundle, not a name alone."""

import os
from functools import lru_cache
from pathlib import Path

import psutil

from scripts.local7 import check_bundle


@lru_cache(maxsize=1)
def checked(home, stamp):
    check_bundle(home)


def verify(base):
    try:
        proc = psutil.Process(int(os.environ["MFG_VERIFIED_PID"]))
        home = Path(proc.exe()).parent
        port = int(base.split(":")[2].split("/")[0])
        cmd = proc.cmdline()
        expected = [
            "-m",
            str(home / "qwen.gguf"),
            "--alias",
            "Qwen3-1.7B-Q8_0",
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
        if (
            Path(proc.exe()).name != "llama-server.exe"
            or cmd[1:] != expected
            or base != f"http://127.0.0.1:{port}/v1"
            or not any(
                c.laddr == ("127.0.0.1", port) and c.status == "LISTEN"
                for c in proc.net_connections(kind="tcp")
            )
        ):
            raise ValueError()
        checked(
            home,
            tuple(
                sorted(
                    (p.name, p.stat().st_size, p.stat().st_mtime_ns)
                    for p in home.iterdir()
                )
            ),
        )
    except (KeyError, IndexError, ValueError, OSError, psutil.Error) as e:
        raise ValueError("local identity unavailable") from e
