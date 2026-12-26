"""R11 disposable install only. Run using a separate Python 3.12, after regression.

Create the explicit marker from the disposable copy's root, outside the package:
python -B -c "from pathlib import Path as P;r=P.cwd().resolve();(r.parent/('.'+r.name+'.r11-sandbox')).open('x',encoding='utf8').write('MFG-V02-R11-R1|'+str(r))"
python -B scripts/lifecycle11.py --sandbox
Only the three build dependencies move to the sibling *.retained folder.
To roll back, move its .venv, web/node_modules and web/dist back to the same
relative paths in the original disposable copy. No user data is removed.
"""

import hashlib
import io
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import zipfile
from contextlib import contextmanager
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
MARKER = ROOT.parent / ("." + ROOT.name + ".r11-sandbox")
CACHE = MARKER.with_name(MARKER.name + ".retained")
PYTHON = ROOT / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
DEPS = (".venv", "web/node_modules", "web/dist")
DB = ROOT / "runtime/local.db"
HOST, PORT = "127.0.0.1", int(os.environ.get("OMEGA_TEST_PORT",8765))
SERVER = """
import threading,sys,uvicorn
from mfg.api import app
server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=int(__import__('os').environ['OMEGA_PORT']),
                       access_log=False,proxy_headers=False,log_level="error"))
threading.Thread(target=lambda:(sys.stdin.readline(),setattr(server,"should_exit",True)),daemon=True).start()
server.run()
"""


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def plain(path):
    return not (path.is_symlink() or path.is_junction()) and path.resolve() == path


def authorize():
    check(sys.argv[1:] == ["--sandbox"], "requires --sandbox")
    check(
        Path.cwd() == ROOT and ROOT != Path.home().resolve() and ROOT.parent != ROOT,
        "disposable copy only",
    )
    check(not Path(sys.prefix).resolve().is_relative_to(ROOT), "run with system Python")
    check(
        not (ROOT / ".git").exists() and not os.path.lexists(CACHE),
        "not a clean sandbox",
    )
    check(
        plain(MARKER)
        and MARKER.is_file()
        and MARKER.stat().st_size <= 4096
        and MARKER.read_text(encoding="utf-8-sig").strip()
        == "MFG-V02-R11-R1|" + str(ROOT),
        "missing or incorrect external marker",
    )
    for name in ("web", "runtime", *DEPS):
        item = ROOT / name
        check(
            plain(item) and item.is_dir() and not item.is_mount(),
            "unsafe sandbox directory",
        )
    check(
        PYTHON.is_file() and (ROOT / "web/dist/index.html").is_file(),
        "run installer first",
    )
    check(plain(DB) and (not DB.exists() or DB.stat().st_nlink == 1), "unsafe DB")


def free():
    with socket.socket() as sock:
        sock.settimeout(0.5)
        check(sock.connect_ex((HOST, PORT)) != 0, "loopback port occupied")


def api(path, data=None, content="application/json", cookie="", nonce=""):
    conn = HTTPConnection(HOST, PORT, timeout=120)
    headers = {"Origin": f"http://{HOST}:{PORT}", "X-MFG": "local"}
    if cookie:
        headers.update({"Cookie": "mfg9=" + cookie, "X-Session": nonce})
    if data is not None:
        headers["Content-Type"] = content
        if isinstance(data, dict):
            data = json.dumps(data).encode()
    try:
        conn.request("GET" if data is None else "POST", path, data, headers)
        resp = conn.getresponse()
        check(resp.status == 200, "loopback HTTP " + str(resp.status))
        return resp.read(), resp.getheader("Set-Cookie")
    finally:
        conn.close()


def get(path):
    return json.loads(api(path)[0])


@contextmanager
def boot(results):
    free()
    t = time.monotonic()
    environment = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "PATH",
            "SYSTEMROOT",
            "WINDIR",
            "TEMP",
            "TMP",
            "HOME",
            "USERPROFILE",
            "LOCALAPPDATA",
            "APPDATA",
            "LANG",
            "LC_ALL",
        }
    }
    environment.update(OMEGA_PORT=str(PORT),PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", MFG_DEPLOY="local")
    proc = subprocess.Popen(
        [str(PYTHON), "-B", "-c", SERVER],
        cwd=ROOT,
        env=environment,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
    )
    try:
        for _ in range(160):
            check(proc.poll() is None, "startup failed")
            try:
                health = get("/api/r9/health")
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise TimeoutError("startup")
        check(
            health["mode"] == "local" and health["offline"] and not health["release"],
            "mode",
        )
        check(b'id="root"' in api("/")[0], "built UI")
        yield
    finally:
        if proc.poll() is None:
            try:
                proc.communicate(b"\n", timeout=25)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait(timeout=15)
                raise
        check(proc.returncode == 0, "shutdown")
        free()
        results.append(
            {
                "pid": proc.pid,
                "exit": proc.returncode,
                "elapsed_s": round(time.monotonic() - t, 4),
                "port_free": True,
            }
        )


def configure():
    data, header = api("/api/r9/settings")
    state = json.loads(data)
    check(not state["configured"] and state["mode"] == "local", "initial settings")
    cookie = SimpleCookie(header)["mfg9"].value
    body = {"op": "select", "mode": "local", "model": state["model"], "workspace": ""}
    reply = json.loads(
        api("/api/r9/settings", body, cookie=cookie, nonce=state["nonce"])[0]
    )
    check(
        reply["mode"] == "local"
        and not reply["configured"]
        and reply["nonce"] != state["nonce"],
        "local selection",
    )
    return reply["model"]


def review(project, raw):
    boundary = secrets.token_hex(20)
    marker = ("--" + boundary).encode()
    parts = []
    for key, value in (
        ("instruction", "残氧不能超过100ppm".encode()),
        ("fixture", b"true"),
        ("file", raw),
    ):
        attr = '; filename="control.kicad_pcb"' if key == "file" else ""
        header = f'\r\nContent-Disposition: form-data; name="{key}"{attr}\r\n\r\n'
        parts.extend([marker, header.encode(), value, b"\r\n"])
    parts.append(marker + b"--\r\n")
    stream, _ = api(
        f"/api/{project}/r6",
        b"".join(parts),
        "multipart/form-data; boundary=" + boundary,
    )
    events = [json.loads(line) for line in stream.splitlines()]
    check(
        events[-1]["state"] == "complete" and not events[-1]["release"],
        "incomplete import",
    )
    return events[-1]["id"]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def workbook(data):
    with zipfile.ZipFile(io.BytesIO(data)) as book:
        check(
            book.testzip() is None and "xl/workbook.xml" in book.namelist(), "xlsx CRC"
        )
        rows = sum(
            len(ElementTree.fromstring(book.read(name)).findall(".//{*}row"))
            for name in book.namelist()
            if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
        )
        check(rows >= 2, "empty workbook")
    return {"bytes": len(data), "sha256": digest(data), "rows": rows}


def main():
    authorize()
    begin = time.time()
    boots = []
    files = {}
    raw = (ROOT / "samples/r6/control.kicad_pcb").read_bytes()
    with boot(boots):
        model = configure()
        project = json.loads(api("/api/projects", {"name": "R11 sandbox"})[0])["id"]
        key = review(project, raw)
        detail = f"/api/{project}/r6/{key}"
        result = get(detail)
        check(result["sha256"] == digest(raw), "input identity")
        [oxygen] = [
            c for c in result["extras"]["process"]["checked"] if c["metric"] == "oxygen"
        ]
        check(
            (oxygen["before"], oxygen["after"], oxygen["unit"], oxygen["release"])
            == (400, 99, "ppm", False),
            "oxygen gate",
        )
        for kind in ("PFMEA", "SOP", "Control", "FAI", "8D"):
            files[kind] = workbook(api(f"/api/{project}/r11/{key}/{kind}")[0])
        check(len({v["sha256"] for v in files.values()}) == 5, "duplicate downloads")
    with boot(boots):
        check(
            any(x["id"] == project for x in get("/api/projects")["projects"]),
            "lost project",
        )
        check(get(detail) == result, "restart did not recover review")
    authorize()
    before = digest(DB.read_bytes())
    CACHE.mkdir(mode=0o700)
    (CACHE / "web").mkdir()
    for name in DEPS:
        src = ROOT / name
        dst = CACHE / name
        check(
            plain(src) and plain(dst.parent) and not os.path.lexists(dst), "unsafe move"
        )
        src.rename(dst)
        check(not os.path.lexists(src) and dst.is_dir(), "move failed")
    after = digest(DB.read_bytes())
    check(
        before == after
        and digest((ROOT / "samples/r6/control.kicad_pcb").read_bytes()) == digest(raw),
        "data changed",
    )
    print(
        json.dumps(
            {
                "platform": sys.platform,
                "boots": boots,
                "model": model,
                "synthetic": True,
                "oxygen_ppm": oxygen["after"],
                "control": digest(raw),
                "workbooks": files,
                "restart_equal": True,
                "quarantined": DEPS,
                "db_before": before,
                "db_after": after,
                "start_epoch": begin,
                "end_epoch": time.time(),
                "release": False,
            }
        )
    )


if __name__ == "__main__":
    main()
