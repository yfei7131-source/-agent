"""Additional release gates, no second archive created, no endpoint access."""

import hashlib
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from verify_r6 import check_files, check_paths

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from integration.__main__ import source_bytes
from mfg import api


def denied(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("must reject")


def test_package():
    for bad in [
        "../file",
        "a/../b",
        "C:/x",
        r"a\b",
        "/root",
        "folder/a. ",
        "a//b",
        "CON",
        "file.zip",
        "folder/CoN.txt",
    ]:
        denied(check_paths, [bad])
    denied(check_paths, ["A", "a"])
    commit = "a" * 40
    files = {"ENGINEERING_COMMIT.txt": (commit + "\n").encode()}
    files["MANIFEST.json"] = json.dumps(
        {
            "engineering": commit,
            "tree": "b" * 40,
            "files": {
                p: {"bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()}
                for p, b in files.items()
            },
        }
    ).encode()
    files["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(b).hexdigest()}  {p}\n" for p, b in files.items()
    ).encode()
    check_files(files)
    for extra in [
        {"extra": b"x"},
        {"SHA256SUMS": b""},
        {"ENGINEERING_COMMIT.txt": b"0"},
    ]:
        denied(check_files, files | extra)
    print("15 package probes passed")
    for v in ("prior", "Sofle"):
        denied(source_bytes, ROOT / "samples/r6/control.kicad_pcb", v)
    print("2 substituted inputs rejected")


def test_disconnect():
    class Cut:
        async def stream(self, _msgs, _tools):
            yield {"content": "unfinished"}
            raise OSError("interrupted")

    def fake():
        return {"endpoint": "http://127.0.0.1:1234/v1", "ready": True, "model": "mock"}

    with (
        tempfile.TemporaryDirectory() as home,
        patch.object(api, "DB", Path(home) / "test.db"),
        patch.object(api, "OpenAI", Cut),
        patch.object(api, "settings", fake),
        TestClient(api.app, base_url=api.origin, headers={"x-mfg": "local"}) as c,
    ):
        p = c.post("/api/projects", json={"name": "fixture"}).json()["id"]
        key = c.post(f"/api/{p}/chat", json={}).json()["id"]
        msg = {"text": "fixture"}
        msg["token"] = c.post(f"/api/{p}/scope/{key}", json=msg).json()["token"]
        answer = c.post(f"/api/{p}/ask/{key}", json=msg)
        assert json.loads(answer.text.splitlines()[-1])["kind"] == "error"
        assert api.store.get(p, "chat", key)["messages"] == []
    print("Interrupted chat not persisted")


if __name__ == "__main__":
    test_package()
    test_disconnect()
