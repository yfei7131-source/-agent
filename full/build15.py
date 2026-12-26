"""Build the Windows R15 application from an indexed source tree and locked binaries."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile
import time
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RUNTIME = "cpython-3.12.16-windows-x86_64-none"
FIXED = {
    "index.html", "desktop.py", "web/deepseek.js", "web/deepseek.html",
    "evidence/r6/boards.json", "evidence/r10/native10.json",
    "evidence/r11/sources.json", "evidence/r12/net.json", "full/web15.txt",
}
DIST = {"index.html", "quick.html", "quick.js", "sample.csv", "demo.txt"}
ASSET = re.compile(r"assets/[A-Za-z0-9_.-]+\.(css|js|woff2|svg|png)$")
SAMPLE = {".kicad_pcb", ".drl", ".gbr", ".gm1", ".gbl", ".gtl", ".json", ".md", ".png",
          ".step", ".brep", ".svg", ".xlsx", ".docx", ".txt", ".csv", ".pdf", ".dxf",
          ".stl", ".gts", ".gbs", ".gto", ".gbo", ".gbp", ".gtp"}
EXE = "Omega-MFG-R15-Full.exe"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(ok, what):
    if not ok:
        raise ValueError(what)


def path_ok(name):
    return (isinstance(name, str) and 0 < len(name) < 180 and not re.search(r"[:\\\x00-\x1f]", name)
            and all(x not in {"", ".", ".."} and x == x.rstrip(" .") for x in name.split("/")))


def checked(base, name, digest=None):
    require(path_ok(name), "unsafe component")
    f = base
    for component in name.split("/"):
        f = f / component
        require(not f.is_symlink() and not f.is_junction(), "link " + name)
    require(f.is_file() and f.resolve().is_relative_to(base.resolve()), "source " + name)
    raw = f.read_bytes()
    require(not digest or sha(raw) == digest, "digest " + name)
    return raw


def application(inputs):
    index = json.loads(inputs.read_bytes())
    src = index.get("paths") or {k: v["sha256"] for k, v in index["files"].items()}
    app = {}
    for name, digest in src.items():
        path = PurePosixPath(name)
        top = path.parts[0]
        if name in FIXED or (top in {"integration", "mfg"} and path.suffix == ".py"):
            pass
        elif top == "manufacturing_data" and path.suffix in {".py", ".sql", ".json", ".md"}:
            pass
        elif top == "samples":
            if path.suffix == ".py":
                continue
            require(path.suffix.lower() in SAMPLE or path.name in {"LICENSE", "COPYING"}, name)
        else:
            continue
        require(re.fullmatch("[0-9a-f]{64}", digest), "index")
        app[name] = checked(ROOT, name, digest)
    require(FIXED.issubset(app) and "mfg/api.py" in app and "integration/panel14.py" in app, "incomplete source")
    return app


def web():
    out = {k: checked(ROOT / "web/dist", k) for k in DIST}
    assets = ROOT / "web/dist/assets"
    require(assets.is_dir() and not assets.is_junction() and not assets.is_symlink(), "missing Vite build")
    for f in assets.iterdir():
        k = "assets/" + f.name
        require(ASSET.fullmatch(k), "unrecognized web asset")
        out[k] = checked(ROOT / "web/dist", k)
    require(any(k.endswith(".js") and k.startswith("assets/") for k in out), "no bundle")
    return {"web/dist/" + k: v for k, v in out.items()}


def provision(cache):
    """Explicit online build step only. No fetch during packaging or application startup."""
    base = cache / "cpy" / RUNTIME
    common = ["--cache-dir", str(cache / "cache"), "--no-config", "--no-progress"]
    subprocess.run(["uv", "python", "install", "3.12.16", "--install-dir", str(cache / "cpy"),
                    "--no-registry", "--no-bin", *common], check=True)
    subprocess.run(["uv", "pip", "install", "-r", str(HERE / "wheels15.lock"),
                    "--python", str(base / "python.exe"), "--require-hashes", "--only-binary=:all:",
                    "--target", str(cache / "packages"), *common], check=True)


def runtime(cache):
    index = json.loads((HERE / "runtime15.lock").read_bytes())
    result = {}
    for name, digest in index["files"].items():
        if name.startswith("vendor/"):
            base, source = cache / "packages", name[7:]
        else:
            base, source = cache / "cpy" / RUNTIME, name
        result[name] = checked(base, source, digest)
    return result


def reuse(exe, digest):
    """Read an independently verified EXE as data. Never execute incoming build artifacts."""
    raw = exe.read_bytes()
    require(sha(raw) == digest, "source EXE checksum")
    end = raw.rfind(b"PK\x05\x06")
    require(end > 0, "payload")
    index = json.loads((HERE / "runtime15.lock").read_bytes())
    result = {}
    with ZipFile(io.BytesIO(raw[:end + 22])) as z:
        for name, h in index["files"].items():
            v = z.read(name)
            require(sha(v) == h, "runtime " + name)
            result[name] = v
        for name in z.namelist():
            if name.startswith("web/dist/") and (name[9:] in DIST or ASSET.fullmatch(name[9:])):
                result[name] = z.read(name)
    require(all("web/dist/" + name in result for name in DIST), "missing frontend")
    return result


def payload(files, path):
    require(len({p.casefold() for p in files}) == len(files) and all(map(path_ok, files)), "payload paths")
    sums = "".join(f"{sha(files[p])}  {p}\n" for p in sorted(files))
    with ZipFile(path, "w", ZIP_DEFLATED) as z:
        for k, raw in [*sorted(files.items()), ("files.sha256", sums.encode())]:
            item = ZipInfo(k, date_time=(2026, 1, 1, 0, 0, 0))
            item.create_system = 0
            z.writestr(item, raw, compress_type=ZIP_DEFLATED, compresslevel=6)
    with ZipFile(path) as z:
        require(z.testzip() is None and z.read("files.sha256") == sums.encode(), "CRC")
    return sha(path.read_bytes())


def build(inputs, cache, out, existing=None, digest=None):
    start = time.monotonic()
    require(not out.exists(), "destination already exists")
    app = application(inputs)
    dependencies = reuse(existing, digest) if existing else {**runtime(cache), **web()}
    require(not set(app).intersection(dependencies), "duplicate paths")
    items = {**app, **dependencies, "python312._pth": b"Lib\nDLLs\n.\nvendor\nmanufacturing_data\n"}
    require(items["web/dist/sample.csv"] == app["samples/reports/P40-B.csv"]
            and items["web/dist/demo.txt"] == app["samples/B/board.kicad_pcb"], "sample mismatch")
    csc = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix="compile15-") as tmp:
        p = Path(tmp)
        h = payload(items, p / "payload.bin")
        (p / "Build.cs").write_text('static class Build {public const string SHA="' + h + '";}', encoding="ascii")
        subprocess.run([str(csc), "/nologo", "/target:winexe", "/optimize+", "/platform:x64",
                        "/codepage:65001", "/resource:payload.bin,omega.r15", "/out:" + EXE,
                        "/r:System.IO.Compression.dll", "/r:System.Web.Extensions.dll", "/r:System.Windows.Forms.dll",
                        str(HERE / "Launcher15.cs"), "Build.cs"], check=True, cwd=p)
        (p / EXE).rename(out)
    return dict(sources=len(app), files=len(items), expandedBytes=sum(map(len, items.values())),
                payloadSha256=h, bytes=out.stat().st_size, sha256=sha(out.read_bytes()),
                compiler=sha(csc.read_bytes()), seconds=round(time.monotonic()-start, 2))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--inputs", type=Path, default=ROOT / "MANIFEST.json")
    cli.add_argument("--cache", type=Path, default=ROOT / ".cache/desktop15")
    cli.add_argument("--out", type=Path, default=ROOT / EXE)
    cli.add_argument("--provision", action="store_true")
    cli.add_argument("--reuse", type=Path)
    cli.add_argument("--sha256")
    a = cli.parse_args()
    if a.provision:
        provision(a.cache.resolve())
    print(json.dumps(build(a.inputs, a.cache, a.out.resolve(), a.reuse, a.sha256)))

