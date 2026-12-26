"""R15 loopback desktop entry. Only the launcher sets OMEGA_DATA."""
import ctypes
import hashlib
import json
import os
import secrets
import socket
import sys
from pathlib import Path

from fastapi import HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from starlette.routing import Mount
import uvicorn

ROOT = Path(__file__).resolve().parent


def protect(raw, save):
    """Windows current-user DPAPI. No machine-scope fallback or prompts."""
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("ptr", ctypes.c_void_p)]

    buf = ctypes.create_string_buffer(raw)
    src = Blob(len(raw), ctypes.addressof(buf))
    dst = Blob()
    api = ctypes.windll.crypt32
    fn = api.CryptProtectData if save else api.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):
        raise ValueError("DPAPI")
    try:
        return ctypes.string_at(dst.ptr, dst.size)
    finally:
        ctypes.memset(dst.ptr, 0, dst.size)
        ctypes.memset(src.ptr, 0, src.size)
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dst.ptr))


def atomic(path, value):
    tmp = path.with_suffix("." + secrets.token_hex(8))
    with tmp.open("xb") as out:
        out.write(value)
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(path)


def configure(access, data):
    f = data / "deepseek.dpapi"
    access.vault.ttl = 31536000
    if f.is_file():
        try:
            if f.is_symlink() or f.stat().st_size > 16384:
                raise ValueError("DPAPI")
            access.vault.set(protect(f.read_bytes(), False).decode("ascii"))
        except Exception:
            # Retain unreadable ciphertext for the owner. Never log or auto-retry.
            access.vault.clear()
    original = access.set_key

    def update(key):
        original(key)
        try:
            if key:
                atomic(f, protect(key.encode("ascii"), True))
            else:
                f.unlink(missing_ok=True)
        except Exception:
            access.vault.clear()
            raise ValueError("无法写入当前账户的加密设置") from None

    access.set_key = update


def bind():
    """Reserve the live socket through startup so no other process can take it."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if os.name == "nt":
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind(("127.0.0.1", 8765))
    except OSError:
        sock.bind(("127.0.0.1", 0))
    sock.setblocking(False)
    return sock


class DesktopSession:
    def __init__(self, app, origin, ticket):
        self.app = app
        self.host = origin.removeprefix("http://")
        self.origin = origin
        self.ticket = ticket
        self.cookie = "omega15_" + self.host.split(":")[-1]
        self.value = secrets.token_hex(32)
        self.proof = hashlib.sha256(ticket.encode("ascii")).hexdigest()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        req = Request(scope)
        h = req.headers
        path = scope["path"]
        if (h.getlist("host") != [self.host]
                or ("origin" in h and h.getlist("origin") != [self.origin])
                or h.get("sec-fetch-site", "none") not in ("none", "same-origin")
                or (req.method != "GET" and h.get("origin") != self.origin)):
            resp = Response(status_code=403)
        elif req.method == "GET" and path == "/desktop-health":
            resp = Response(self.proof)
        elif req.method == "GET" and path == "/__omega/" + self.ticket:
            resp = RedirectResponse("/#agent", status_code=303)
            resp.set_cookie(self.cookie, self.value, httponly=True, samesite="strict")
        elif req.cookies.get(self.cookie) != self.value:
            resp = Response("请从当前 Windows 账户重新打开 Ω 工作台。", status_code=403,
                            media_type="text/plain")
        else:
            return await self.app(scope, receive, send)
        resp.headers.update({"Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
                             "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'"})
        return await resp(scope, receive, send)


def serve(data, sock):
    port = sock.getsockname()[1]
    os.environ["OMEGA_PORT"] = str(port)
    from mfg.api import app, origin
    from integration.process11 import audit

    if origin != f"http://127.0.0.1:{port}":
        raise RuntimeError("origin mismatch")
    configure(app.state.access13, data)
    ticket = secrets.token_hex(32)
    if not isinstance(app.router.routes[-1], Mount):
        raise RuntimeError("web/dist missing")
    static = app.router.routes.pop()

    @app.post("/desktop-exit")
    async def stop(request: Request):
        if request.headers.get("origin") != origin or request.headers.get("x-mfg") != "local":
            raise HTTPException(403)
        if app.state.access13.view()["busy"]:
            raise HTTPException(409)
        server.should_exit = True
        return {"ok": True}

    @app.get("/desktop-example")
    def example():
        return json.loads((ROOT / "samples/r11/process.json").read_bytes())

    @app.post("/desktop-process")
    async def run(request: Request):
        if request.headers.get("origin") != origin or request.headers.get("x-mfg") != "local":
            raise HTTPException(403)
        try:
            raw = await request.body()
            if len(raw) > 50000:
                raise ValueError()
            return audit(json.loads(raw))
        except Exception:
            return Response('{"reason":"请按样例核对数据"}', 400, media_type="application/json")

    files = {p.name: p for name in ("r10/design", "r12/design", "r11/npi", "r6", "r15/design")
             for p in (ROOT / "samples" / name).glob("*")
             if p.suffix in (".kicad_pcb", ".step", ".brep", ".svg", ".xlsx")}

    @app.get("/desktop-file/{name}")
    def sample(name: str):
        if name not in files:
            raise HTTPException(404)
        return FileResponse(files[name], filename=name)

    app.router.routes.append(static)
    app.add_middleware(DesktopSession, origin=origin, ticket=ticket)
    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=port, access_log=False, proxy_headers=False,
        log_config=None, ws="none", server_header=False,
    ))
    f = data.parent / "session.json"
    atomic(f, json.dumps({"port": port, "pid": os.getpid(), "ticket": ticket}).encode("ascii"))
    try:
        server.run(sockets=[sock])
    finally:
        f.unlink(missing_ok=True)


def main():
    if sys.platform != "win32" or not os.environ.get("OMEGA_DATA"):
        raise SystemExit("请从 Windows 完整版启动")
    import msvcrt
    data = Path(os.environ["OMEGA_DATA"])
    if not data.is_absolute() or not data.is_dir() or data.is_symlink() or data.is_junction():
        raise SystemExit("工程目录无效")
    with (data / "service.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        with bind() as sock:
            serve(data, sock)


if __name__ == "__main__":
    main()

