"""Offline ZIP checks. No extraction until bytes and both coverage sets pass."""

import hashlib
import json
import re
import stat
import sys
from pathlib import Path
from zipfile import ZipFile

from audit import check


def require(condition: bool, reason: str):
    if not condition:
        raise ValueError(reason)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_paths(names: list[str]):
    require(len(names) == len({s.casefold() for s in names}), "duplicate path")
    for s in names:
        require(
            not re.search(
                r'[\\:"*<>?|\x00-\x1f]|\.(?:zip|7z|rar|gz|tar|sqlite|db|pyc|log)$',
                s,
                re.IGNORECASE,
            ),
            s,
        )
        for part in s.split("/"):
            require(
                bool(part)
                and not part.endswith((" ", "."))
                and not re.fullmatch(
                    r"(con|prn|aux|nul|com[0-9]|lpt[0-9])",
                    part.split(".")[0],
                    re.IGNORECASE,
                ),
                s,
            )


def check_files(files: dict[str, bytes]) -> dict:
    check_paths(list(files))
    index = "MANIFEST.json"
    sums = "SHA256SUMS"
    require(index in files and sums in files, "missing manifest")
    manifest = json.loads(files[index])
    payload = manifest["files"]
    require(set(payload) == set(files) - {index, sums}, "manifest coverage")
    for k, v in payload.items():
        require(v["bytes"] == len(files[k]) and v["sha256"] == digest(files[k]), k)
    seen = set()
    for line in files[sums].decode().splitlines():
        sha, sep, k = line.partition("  ")
        require(
            bool(sep) and k in files and k not in seen and sha == digest(files[k]), k
        )
        seen.add(k)
    require(seen == set(files) - {sums}, "SHA256SUMS coverage")
    for k in ("engineering", "tree"):
        require(bool(re.fullmatch("[0-9a-f]{40}", manifest[k])), k)
    require(
        files["ENGINEERING_COMMIT.txt"] == (manifest["engineering"] + "\n").encode(),
        "commit pointer",
    )
    return manifest


def read(path: Path, receipt: dict | None = None) -> dict[str, bytes]:
    if not __debug__:
        raise RuntimeError("Run without -O for the R2 audit")
    if receipt:
        raw = path.read_bytes()
        require(
            len(raw) == receipt["bytes"] and digest(raw) == receipt["sha256"],
            "ZIP digest",
        )
    with ZipFile(path) as archive:
        infos = archive.infolist()
        check_paths([i.filename for i in infos])
        require(
            all(
                not i.is_dir()
                and not stat.S_ISLNK(i.external_attr >> 16)
                and not i.flag_bits & 1
                for i in infos
            ),
            "unsafe member",
        )
        require(sum(i.file_size for i in infos) < 100_000_000, "archive budget")
        require(archive.testzip() is None, "CRC")
        files = {i.filename: archive.read(i) for i in infos}
    manifest = check_files(files)
    if receipt:
        require(
            (manifest["engineering"], manifest["tree"])
            == (receipt["engineering"], receipt["engineering_tree"]),
            "receipt version",
        )
    for p, b in files.items():
        check(p, b, exe_sha=(receipt or manifest).get("exe_sha256"))
    return files


if __name__ == "__main__":
    package = Path(sys.argv[1])
    external = json.loads(Path(sys.argv[2]).read_bytes()) if len(sys.argv) > 2 else None
    contents = read(package, external)
    print(
        "CRC, paths, contents, MANIFEST and SHA256SUMS pass",
        len(contents),
        digest(package.read_bytes()),
    )
