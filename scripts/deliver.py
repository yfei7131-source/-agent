"""Explicit operator command for the authorized R2 repository. Does not edit source."""

from pathlib import Path
import hashlib
import subprocess
import tempfile
import json
import zipfile
import io
import sys
from audit import check

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runtime" / "delivery"
URL = "https://github.com/yfei7131-source/-agent.git"
RD = "refs/heads/rd/mfg-v02-r2"
ARCH = "refs/heads/archive/mfg-v02-r2"
FILE = "OMEGA_AGENT_MANUFACTURING_V0.2_DELIVERY.zip"
LIMIT = 40 * 1024**2


def need(b, text):
    if not b:
        raise RuntimeError(text)


def git(folder, *args, stdin=None):
    return subprocess.check_output(["git", *args], cwd=folder, input=stdin)


def fresh():
    path = Path(tempfile.mkdtemp(dir=OUT))
    git(path, "init", "-q")
    return path


def tip(ref):
    lines = git(ROOT, "ls-remote", URL, ref).splitlines()
    return lines[0].split()[0].decode() if lines else ""


def read_tree(folder, sha):
    names = (
        git(folder, "ls-tree", "-r", "--name-only", "-z", sha).decode().split("\0")[:-1]
    )
    files = {}
    for name in names:
        need(
            not Path(name).is_absolute()
            and not set(name.split("/")) & {"..", ".", ""}
            and ":" not in name
            and "\\" not in name,
            "unsafe name",
        )
        files[name] = git(folder, "show", sha + ":" + name)
    return files


def fetch(folder, sha):
    git(folder, "fetch", "-q", "--no-tags", "--depth=1", URL, sha)
    need(
        git(folder, "rev-parse", "FETCH_HEAD").decode().strip() == sha, "remote commit"
    )
    return read_tree(folder, sha)


def stats(data):
    return dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())


def manifest(files):
    return {k: stats(v) for k, v in sorted(files.items())}


def encode(x):
    return (json.dumps(x, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()


def unpack(raw, expected):
    folder = fresh() / "unpacked"
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        need(
            sorted(z.namelist()) == sorted(expected) and z.testzip() is None,
            "ZIP contents",
        )
        for name in z.namelist():
            check(name, z.read(name))
        z.extractall(folder)
    files = {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in folder.rglob("*")
        if p.is_file()
    }
    need(files == expected, "unpacked bytes")
    info = json.loads(files.pop("MANIFEST.json"))
    need(manifest(files) == info["paths"], "manifest verification")
    return len(files) + 1


def put(path, data):
    if path.exists():
        need(path.read_bytes() == data, "different local artifact retained")
    else:
        with path.open("xb") as out:
            out.write(data)


def archive(payload):
    repo = fresh()
    current = tip(ARCH)
    existing = fetch(repo, current) if current else {}
    need(all(n in payload for n in existing), "unrelated archive contents")
    if existing == payload:
        return current
    if current:
        need(
            "delivery/RECEIPT.json" in existing
            and existing["delivery/RECEIPT.json"] == payload["delivery/RECEIPT.json"],
            "different archive version retained",
        )
        git(repo, "read-tree", current)
    for name, data in payload.items():
        if existing.get(name) == data:
            continue
        oid = git(repo, "hash-object", "-w", "--stdin", stdin=data).decode().strip()
        git(repo, "update-index", "--add", "--cacheinfo", "100644", oid, name)
    tree = git(repo, "write-tree").decode().strip()
    sha = (
        git(
            repo,
            "-c",
            "user.name=MFG R2",
            "-c",
            "user.email=mfg-r2@users.noreply.github.com",
            "commit-tree",
            tree,
            *(["-p", current] if current else []),
            "-m",
            "Archive verified MFG R2 delivery",
        )
        .decode()
        .strip()
    )
    need(read_tree(repo, sha) == payload, "archive stage")
    git(repo, "push", URL, sha + ":" + ARCH)
    need(tip(ARCH) == sha, "archive head")
    return sha


def run(sha):
    need(__debug__, "audit requires assertions")
    need(
        git(ROOT, "remote", "get-url", "origin").decode().strip() == URL,
        "repo mismatch",
    )
    need(
        git(ROOT, "rev-parse", "HEAD").decode().strip() == sha == tip(RD),
        "engineering branch mismatch",
    )
    need(not git(ROOT, "status", "--porcelain"), "source dirty")
    OUT.mkdir(parents=True, exist_ok=True)
    receipt = OUT / "verification.json"
    rec = dict(
        engineering=sha,
        repository=URL,
        state="FETCH_ENGINEERING",
        engineering_ref=RD,
        archive_ref=ARCH,
    )

    def save(step):
        rec.update(state=step)
        receipt.write_bytes(encode(rec))
        print(step, flush=True)

    save("FETCH_ENGINEERING")
    local = read_tree(ROOT, sha)
    rd = fetch(fresh(), sha)
    need(manifest(local) == manifest(rd) and local == rd, "full source readback")
    for name, data in rd.items():
        check(name, data)
    rec.update(
        engineering_files=len(rd),
        engineering_bytes=sum(map(len, rd.values())),
        engineering_verified=True,
    )
    save("BUILD")
    paths = manifest(rd)
    put(OUT / "source.json", encode(paths))
    rd["ENGINEERING_COMMIT.txt"] = (sha + "\n").encode()
    rd["MANIFEST.json"] = encode(dict(engineering=sha, paths=manifest(rd)))
    target = OUT / FILE
    if not target.exists():
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as z:
            for name, data in sorted(rd.items()):
                info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
                z.writestr(
                    info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9
                )
        put(target, stream.getvalue())
    raw = target.read_bytes()
    rec.update(local_unpacked=unpack(raw, rd), zip=FILE, **stats(raw))
    parts = {}
    for i, pos in enumerate(range(0, len(raw), LIMIT), 1):
        name = FILE if len(raw) <= LIMIT else FILE + f".part{i:04d}"
        parts["delivery/" + name] = raw[pos : pos + LIMIT]
    info = dict(
        engineering=sha,
        zip=FILE,
        parts=[
            dict(order=i, path=n, **stats(b))
            for i, (n, b) in enumerate(parts.items(), 1)
        ],
        **stats(raw),
    )
    payload = {**parts, "delivery/RECEIPT.json": encode(info)}
    put(OUT / "RECEIPT.json", encode(info))
    save("ARCHIVE_PUSH")
    archive_sha = archive(payload)
    rec.update(archive=archive_sha)
    save("FETCH_ARCHIVE")
    back = fetch(fresh(), archive_sha)
    need(payload == back, "archive content")
    index = json.loads(back["delivery/RECEIPT.json"])
    chunks = []
    for i, part in enumerate(index["parts"], 1):
        b = back[part["path"]]
        need(
            i == part["order"]
            and len(b) == part["bytes"] <= LIMIT
            and stats(b)["sha256"] == part["sha256"],
            "part integrity",
        )
        chunks.append(b)
    rebuilt = b"".join(chunks)
    need(
        raw == rebuilt
        and len(rebuilt) == index["bytes"]
        and stats(rebuilt)["sha256"] == index["sha256"],
        "full reassembly",
    )
    rec.update(
        remote_unpacked=unpack(rebuilt, rd),
        archive_files=len(back),
        parts=len(chunks),
        byte_equal=True,
        sha256_equal=True,
    )
    save("REMOTE_VERIFIED")
    print(encode(rec).decode())


if __name__ == "__main__":
    run(sys.argv[1])
