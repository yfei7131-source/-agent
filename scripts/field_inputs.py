"""Operator-only, optional GitHub API receipt for the pinned R45 designs. No CAD execution."""

import argparse
import base64
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "manufacturing_data"))
from boards import BOARDS, parse

from mfg.geometry import board

APPROVED = {
    "prior": "b6e29d175789286c9074263842a9c832a8b0a57a",
    "Sofle": "fb294f7c58d0f91c379a9ef339159d4d056643e9",
    "KB2040": "b4160dcf4385ef2cc30e9652489328321720ee4b",
}


def get(repo: str, resource: str):
    time.sleep(1)
    return json.loads(
        subprocess.check_output(
            ["gh", "api", "repos/" + repo + "/git/" + resource], timeout=35
        )
    )


def verify_blob(data: bytes, sha: str):
    if (
        len(data) > 8_000_000
        or hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() != sha
    ):
        raise ValueError("size or Git blob")


def blob(repo: str, sha: str) -> bytes:
    row = get(repo, "blobs/" + sha)
    b = base64.b64decode(row["content"])
    verify_blob(b, sha)
    return b


def main():
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path, help="external authorized workspace")
    p.add_argument(
        "--acquire",
        action="store_true",
        help="optional download via configured gh, only after confirming rights",
    )
    args = p.parse_args()
    home = args.folder.resolve()
    if home.is_relative_to(ROOT) or not __debug__:
        raise ValueError("external directory and normal Python required")
    home.mkdir(exist_ok=True)
    registry = json.loads((ROOT / "evidence/r6/boards.json").read_bytes())
    for name, revision in APPROVED.items():
        record = registry[name]
        repo, _, _, lic = BOARDS["Sofle" if name == "prior" else name]
        assert (
            record["repo"] == repo
            and record["rev"] == revision
            and record["license_sha256"] == lic
        )
        target = home / (name + (".brd" if name == "KB2040" else ".kicad_pcb"))
        if target.is_symlink():
            raise ValueError("refuse link")
        if target.exists():
            b = target.read_bytes()
        elif args.acquire:
            tree = get(repo, "trees/" + revision + "?recursive=1")
            assert not tree["truncated"]
            rows = {v["path"]: v for v in tree["tree"]}
            license_file = "license.txt" if name == "KB2040" else "LICENSE"
            assert (
                hashlib.sha256(blob(repo, rows[license_file]["sha"])).hexdigest() == lic
            )
            row = rows[record["path"]]
            assert row["size"] == record["size"] and row["sha"] == record["blob"]
            b = blob(repo, record["blob"])
        else:
            raise FileNotFoundError(name)
        verify_blob(b, record["blob"])
        assert (
            hashlib.sha256(b).hexdigest() == record["sha256"]
            and parse(b) == record["R45"]
        )
        try:
            board(b)
        except (ValueError, AssertionError) as exc:
            assert type(exc).__name__ == record["R2_rejected"]
        else:
            raise AssertionError("recheck R2 parser boundary")
        if not target.exists():
            with target.open("xb") as f:
                f.write(b)
        print(
            name,
            "fixed blob, SHA256 and R45 stats verified. R2 rejected",
            record["R2_rejected"],
        )


if __name__ == "__main__":
    main()
