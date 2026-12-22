"""Verify or optionally fetch only the pinned MIT compatibility inputs into external storage."""

import argparse
import hashlib
import json
from pathlib import Path

from field_inputs import blob

ROOT = Path(__file__).resolve().parents[1]
E = ROOT / "evidence/r7"


def materials():
    sofle = json.loads((ROOT / "evidence/r6/boards.json").read_bytes())["Sofle"]
    for name, record in json.loads((E / "cam.json").read_bytes())["Sofle"].items():
        yield sofle["repo"], Path("Sofle", name), record
    for group in json.loads((E / "eye.json").read_bytes()).values():
        for row in group["files"].values():
            yield group["repo"], Path("eye", row["blob"]), row


def main():
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    p.add_argument("--acquire", action="store_true")
    args = p.parse_args()
    directory = args.directory.resolve()
    if not __debug__ or directory.is_relative_to(ROOT):
        raise ValueError("external directory required")
    seen = set()
    for repo, path, row in materials():
        if repo not in {"will127534/FourThirdsEye", "josefadamcik/SofleKeyboard"}:
            raise ValueError("repository")
        target = directory / path
        if (
            not target.resolve().is_relative_to(directory)
            or target.is_symlink()
            or target.parent.is_symlink()
        ):
            raise ValueError("path")
        if target.exists():
            raw = target.read_bytes()
        elif args.acquire:
            raw = blob(repo, row["blob"])
        else:
            raise ValueError("missing, operator authorization needed for acquisition")
        assert (
            len(raw) == row["bytes"]
            and hashlib.sha256(raw).hexdigest() == row["sha256"]
        )
        assert (
            hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() == row["blob"]
        )
        if not target.exists():
            target.parent.mkdir(exist_ok=True, parents=True)
            with target.open("xb") as f:
                f.write(raw)
        seen.add(row["blob"])
    print("Verified unique objects", len(seen))


if __name__ == "__main__":
    main()
