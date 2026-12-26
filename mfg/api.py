import asyncio
import base64
import json
import os
import sqlite3
import sys
import uuid
from pathlib import Path
from typing import Annotated, Literal

import httpx
import psutil
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from integration.access13 import register as access_routes
from integration.access14 import PersonalAccess
from integration.billing import HOME, Book
from integration.billing import Controller as FeeController
from integration.providers import register as settings_routes
from integration.routes import register

from .files import safe
from .model import Keyword, OpenAI, Query, context, run, settings
from .review import ROOT, digest, load

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
DB = Path(os.environ.get("OMEGA_DATA", ROOT / "runtime")) / "local.db"
MAX = 12 * 1024**2
origin = "http://127.0.0.1:" + str(int(os.environ.get("OMEGA_PORT", "8765")))


class Guard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        h = dict(scope["headers"])
        if (
            h.get(b"host") != origin[7:].encode()
            or h.get(b"origin", origin.encode()) != origin.encode()
            or h.get(b"sec-fetch-site", b"same-origin") not in (b"none", b"same-origin")
        ):
            return await Response(status_code=403)(scope, receive, send)
        if scope["method"] != "GET":
            if h.get(b"x-mfg") != b"local":
                return await Response(status_code=403)(scope, receive, send)
            size = h.get(b"content-length", b"")
            if scope["method"] == "DELETE" and not size:
                size = b"0"
            if (
                not size.isdigit()
                or len(size) > 9
                or int(size) > MAX
                or b"transfer-encoding" in h
            ):
                return await Response(status_code=413)(scope, receive, send)

        if scope["path"].startswith("/api/") and not scope["path"].startswith(
            "/api/r9/"
        ):
            from starlette.requests import Request

            holder = scope.get("app", app)
            r13 = getattr(holder.state, "access13", None)
            if holder.state.mfg_mode(Request(scope)) == "cloud" or (
                r13 is not None and r13.engine_mode() == "cloud"
            ):
                return await Response(status_code=403)(scope, receive, send)

        async def secure(event):
            if event["type"] == "http.response.start" and scope["path"] != "/legacy":
                event["headers"] += [
                    (
                        b"content-security-policy",
                        b"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
                    ),
                    (b"x-content-type-options", b"nosniff"),
                    (b"cache-control", b"no-store"),
                ]
            await send(event)

        await self.app(scope, receive, secure)


app.add_middleware(Guard)
settings_routes(app, FeeController(Book(HOME)))
access_routes(app, PersonalAccess())


class Store:
    def query(self, sql, args=()):
        DB.parent.mkdir(exist_ok=True)
        db = sqlite3.connect(DB)
        try:
            with db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS items(project TEXT,kind TEXT,id TEXT,body TEXT,PRIMARY KEY(project,kind,id))"
                )
                return db.execute(sql, args).fetchall()
        finally:
            db.close()

    def put(self, p, k, value, id=None):
        key = id or uuid.uuid4().hex
        self.query(
            "INSERT OR REPLACE INTO items VALUES(?,?,?,?)",
            (p, k, key, json.dumps(value, ensure_ascii=False)),
        )
        return key

    def get(self, p, k, id):
        rows = self.query(
            "SELECT body FROM items WHERE project=? and kind=? and id=?", (p, k, id)
        )
        if not rows:
            raise HTTPException(404, "对象不存在或项目不符")
        return json.loads(rows[0][0])

    def items(self, p, k):
        return [
            dict(id=i, **json.loads(d))
            for i, d in self.query(
                "SELECT id,body FROM items WHERE project=? AND kind=? ORDER BY rowid DESC",
                (p, k),
            )
        ]

    def latest(self, p):
        ids = self.query(
            "SELECT id FROM items WHERE project=? AND kind='review' ORDER BY rowid DESC LIMIT 1",
            (p,),
        )
        return self.get(p, "review", ids[0][0]) if ids else None


store = Store()


def project(p):
    if len(p) != 32:
        raise HTTPException(404)
    return store.get("", "project", p)


@app.exception_handler(ValueError)
async def bad(req, exc):
    return JSONResponse({"detail": "参数、文件名或数据格式无效"}, status_code=422)


slots = asyncio.Semaphore(1)


async def worker(op, args, timeout=60):
    async with slots:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "mfg.worker",
            creationflags=0x08000000 if os.name=="nt" else 0,
            cwd=ROOT,
            env={k: v for k, v in os.environ.items() if not k.startswith("MFG_")},
            stdin=-1,
            stdout=-1,
            stderr=-1,
        )
        try:
            out, _ = await asyncio.wait_for(
                proc.communicate(json.dumps([op, args], ensure_ascii=False).encode()),
                timeout,
            )
            if proc.returncode:
                raise HTTPException(422, "格式异常、未支持、含外部引用或解析超限")
            return out if op == "export" else json.loads(out)
        except TimeoutError:
            raise HTTPException(408, "解析超时")
        finally:
            if proc.returncode is None:
                try:
                    for child in psutil.Process(proc.pid).children(recursive=True):
                        try:
                            child.kill()
                        except psutil.NoSuchProcess:
                            pass
                    proc.kill()
                except (psutil.NoSuchProcess, ProcessLookupError):
                    pass
                await proc.wait()


class Named(BaseModel):
    name: str = Field(min_length=1, max_length=60)


@app.get("/api/projects")
def projects():
    return {"projects": store.items("", "project"), "config": settings()}


@app.post("/api/projects")
def create(q: Named):
    return {"id": store.put("", "project", q.model_dump())}


@app.get("/api/{p}/state")
def state(p: str):
    project(p)
    return {
        "chats": store.items(p, "chat"),
        "docs": [
            {k: v for k, v in d.items() if k != "chunks"} for d in store.items(p, "doc")
        ],
        "reviews": [
            {"id": i, "meta": json.loads(m)}
            for i, m in store.query(
                "SELECT id,json_extract(body,'$.meta') FROM items WHERE project=? AND kind='review' ORDER BY rowid DESC",
                (p,),
            )
        ],
    }


@app.post("/api/{p}/chat")
def newchat(p: str):
    project(p)
    return {"id": store.put(p, "chat", {"messages": []})}


@app.get("/api/{p}/review/{id}")
def get_review(p: str, id: str):
    return store.get(p, "review", id)


review_lock = asyncio.Lock()


async def analyze(p, data):
    project(p)
    async with review_lock:
        return await sequential(p, data)


async def sequential(p, data):
    prev = store.latest(p)
    result = await worker(
        "review",
        {
            "files": {k: base64.b64encode(v).decode() for k, v in data.items()},
            "prev": {k: prev[k] for k in ("meta", "issues", "policy", "inventory")}
            if prev
            else None,
        },
    )
    return {"id": store.put(p, "review", result)}


@app.post("/api/{p}/demo/{v}")
async def demo(p: str, v: Literal["A", "B", "C", "D"]):
    return await analyze(p, load(ROOT / "samples" / v))


@app.post("/api/{p}/board")
async def board_upload(p: str, files: Annotated[list[UploadFile], File()]):
    project(p)
    if len(files) > 32:
        raise HTTPException(413)
    data = {}
    for f in files:
        name = safe(f.filename)
        if name in data or Path(name).suffix.lower() not in (
            ".json",
            ".gbr",
            ".drl",
            ".kicad_pcb",
            ".csv",
            ".xlsx",
        ):
            raise HTTPException(422, "文件类型不支持或重名")
        data[name] = await f.read()
    return await analyze(p, data)


@app.get("/api/{p}/export/{id}/{kind}")
async def download(p: str, id: str, kind: Literal["xlsx", "docx", "md", "csv"]):
    data = await worker("export", [store.get(p, "review", id), kind])
    return Response(
        data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="NPI-{id[:8]}.{kind}"'},
    )


@app.post("/api/{p}/docs")
async def ingest(
    p: str,
    file: UploadFile,
    encoding: str = Form("utf-8-sig"),
    mapping: str = Form("{}"),
    unit: Literal["mm", "mil", "in"] = Form("mm"),
):
    project(p)
    name = safe(file.filename)
    if Path(name).suffix.lower() not in (
        ".pdf",
        ".docx",
        ".txt",
        ".md",
        ".json",
        ".csv",
        ".xlsx",
    ):
        raise HTTPException(422, "文件类型不支持")
    data = await file.read()
    if len(data) > 4000000:
        raise HTTPException(413)
    d = await worker(
        "inspect",
        {
            "name": name,
            "data": base64.b64encode(data).decode(),
            "encoding": encoding,
            "mapping": json.loads(mapping),
            "unit": unit,
        },
    )
    return {"id": store.put(p, "doc", dict(name=name, sha256=digest(data), **d))}


@app.get("/api/{p}/docs/{id}")
def preview(p: str, id: str):
    return store.get(p, "doc", id)


@app.delete("/api/{p}/docs/{id}")
def remove(p: str, id: str):
    store.get(p, "doc", id)
    store.query("DELETE FROM items WHERE project=? AND kind='doc' AND id=?", (p, id))
    return True


@app.post("/api/{p}/search")
def search(p: str, q: Query):
    project(p)
    return Keyword(store.items(p, "doc")).search(q)


class Prompt(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    token: str = ""


def scope(p, c, q):
    chat = store.get(p, "chat", c)
    msgs = context(chat["messages"], q.text)
    cfg = settings()
    package = dict(
        **cfg,
        messages=msgs,
        scope="本次对话最多 8 步。发送以下上下文、固定工具定义、模型自己的回复及调用和固定执行确认，不传本地工具结果或文件。",
    )
    return chat, dict(
        **package, token=digest(json.dumps(package, sort_keys=True).encode())
    )


@app.post("/api/{p}/scope/{c}")
async def consent(p: str, c: str, q: Prompt):
    plan = scope(p, c, q)[1]
    token = uuid.uuid4().hex
    tickets[p, c] = (token, plan["token"])
    return dict(plan, token=token)


active = {}
tickets = {}
pending = {}


class Decision(BaseModel):
    nonce: str
    allow: bool = Field(strict=True)


@app.post("/api/{p}/approve/{c}")
async def approve(p: str, c: str, decision: Decision):
    token, future = pending.get((p, c), (None, None))
    if token != decision.nonce or future is None or future.done():
        raise HTTPException(403, "授权已过期")
    future.set_result(decision.allow)
    return True


@app.post("/api/{p}/stop/{c}")
async def stop(p: str, c: str):
    store.get(p, "chat", c)
    if (p, c) in active:
        event, task = active[p, c]
        event.set()
        task.cancel()
    return True


@app.post("/api/{p}/ask/{c}")
async def ask(p: str, c: str, q: Prompt):
    chat, plan = scope(p, c, q)
    if not plan["ready"]:
        raise HTTPException(503, "缺少可信端点、模型或密钥。离线工具可用。")
    if tickets.pop((p, c), None) != (q.token, plan["token"]):
        raise HTTPException(403, "请逐次核对发送范围")
    if (p, c) in active:
        raise HTTPException(409, "会话正在运行")
    event = asyncio.Event()

    def confirm_next(messages):
        token = uuid.uuid4().hex
        future = asyncio.get_running_loop().create_future()
        pending[p, c] = (token, future)
        return {
            "kind": "consent",
            "nonce": token,
            "endpoint": plan["endpoint"],
            "model": plan["model"],
            "scope": plan["scope"],
            "messages": messages,
        }, future

    async def stream():
        active[p, c] = (event, asyncio.current_task())
        answer = ""
        try:
            async for chunk in run(
                OpenAI(),
                plan["messages"],
                store.latest(p),
                store.items(p, "doc"),
                event,
                confirm_next,
            ):
                if chunk["kind"] == "text":
                    answer += chunk["text"]
                yield json.dumps(chunk, ensure_ascii=False) + "\n"
        except asyncio.CancelledError:
            event.set()
            raise
        except (
            httpx.HTTPError,
            OSError,
            ValueError,
            KeyError,
            IndexError,
            TypeError,
            RuntimeError,
            AttributeError,
        ):
            event.set()
            yield (
                json.dumps(
                    {
                        "kind": "error",
                        "text": "端点错误、超时或调用未通过白名单，请重试",
                    }
                )
                + "\n"
            )
        finally:
            active.pop((p, c), None)
            pending.pop((p, c), None)
            if answer and not event.is_set():
                chat["messages"].extend(
                    [
                        {"role": "user", "content": q.text},
                        {"role": "assistant", "content": answer},
                    ]
                )
                store.put(p, "chat", chat, c)

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.get("/legacy")
def legacy():
    return Response(
        (ROOT / "index.html").read_bytes(),
        media_type="text/html",
        headers={
            "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'"
        },
    )


register(app, store, project, worker, review_lock)

from integration.panel14 import mount_panel
mount_panel(app)
from integration import project15
project15.mount(app, store, project)
from integration import agent15
agent15.mount(app, project)

if (ROOT / "web/dist").exists():
    app.mount("/", StaticFiles(directory=ROOT / "web/dist", html=True))
