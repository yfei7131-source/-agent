"""No user content crosses the boundary. Only server-side one-shot cost evidence."""

import asyncio
import hashlib
import json
import os
import re
import secrets
import time
from dataclasses import dataclass
from types import MappingProxyType

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse

from integration.attestation import unique

ORIGIN = "http://127.0.0.1:" + str(int(os.environ.get("OMEGA_PORT", "8765")))
LOCAL = "Qwen3-1.7B-Q8_0"
MODES = ("local", "cloud", "hybrid")
MODELS = MappingProxyType(
    {"deepseek": "deepseek-flash", "qwen": "qwen-flash-2025-07-28"}
)
BUDGET = 512 + 16


def deployment():
    mode = os.getenv("MFG_DEPLOY", "local")
    if mode not in MODES:
        raise ValueError("deployment")
    return mode


@dataclass(frozen=True)
class Permit:
    binding: str
    expires: float
    remaining: int
    hard_stop: bool
    reference: str


class Vault:
    def __init__(self, mode):
        self.mode = mode
        self.provider = ""
        self.workspace = ""
        self.nonce = secrets.token_urlsafe(32)
        self.ticket = secrets.token_urlsafe(32)
        self.expiry = time.monotonic() + 600
        self.active = None
        self.key = bytearray()
        self.clear()

    def clear(self):
        if self.active is not None:
            self.active.set()
        self.attested = None
        self.progress = ""
        self.key[:] = bytes(len(self.key))
        self.key.clear()
        self.binding = secrets.token_hex(24)
        self.ticket = secrets.token_urlsafe(32)

    def select(self, mode, model, workspace):
        if mode not in MODES:
            raise ValueError()
        p = next((k for k, v in MODELS.items() if v == model), "")
        if mode == "local":
            if model != LOCAL:
                raise ValueError()
            p = ""
        elif not p:
            raise ValueError()
        if p == "qwen":
            if not re.fullmatch("llm-[a-z0-9]{3,48}", workspace):
                raise ValueError()
        elif workspace != "":
            raise ValueError()
        self.clear()
        self.mode, self.provider, self.workspace = mode, p, workspace

    def replace(self, value):
        if not self.provider or not re.fullmatch(r"[A-Za-z0-9._-]{8,256}", value):
            raise ValueError()
        self.clear()
        self.key.extend(value.encode("ascii"))

    def state(self):
        return {
            "mode": self.mode,
            "model": MODELS.get(self.provider, LOCAL if self.mode == "local" else ""),
            "nonce": self.nonce,
            "ticket": self.ticket,
            "accountChallenge": self.binding if self.key else "",
            "configured": bool(self.key),
            "modelOptions": dict(MODELS),
            "ttl": max(0, int(self.expiry - time.monotonic())),
            "budget": BUDGET,
            "release": False,
        }


def fixed(v, op):
    if op not in ("generate", "stream", "tool") or v.mode not in ("cloud", "hybrid"):
        raise ValueError()
    model = MODELS[v.provider]
    body = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": "Reply OK." if op != "tool" else "Call ping once.",
            }
        ],
        "stream": op == "stream",
        "max_tokens": 16,
    }
    if v.provider == "qwen":
        if not re.fullmatch("llm-[a-z0-9]{3,48}", v.workspace):
            raise ValueError()
        url = f"https://{v.workspace}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/chat/completions"
        body["enable_thinking"] = False
    elif v.provider == "deepseek":
        url = "https://api.deepseek.com/chat/completions"
        body["thinking"] = {"type": "disabled"}
    if body["stream"]:
        body["stream_options"] = {"include_usage": True}
    if op == "tool":
        body["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": "ping",
                    "parameters": {"type": "object", "properties": {}},
                },
            }
        ]
    return url, body


async def wire(v, op, transport, stop):
    if type(transport) is not httpx.MockTransport:
        raise ValueError("offline compatibility harness only")
    url, payload = fixed(v, op)
    if stop.is_set():
        return {"state": "CANCELLED"}
    async with (
        httpx.AsyncClient(
            timeout=30,
            verify=True,
            trust_env=False,
            follow_redirects=False,
            transport=transport,
        ) as client,
        client.stream(
            "POST",
            url,
            json=payload,
            headers={"Authorization": "Bearer " + v.key.decode("ascii")},
        ) as res,
    ):
        if res.status_code != 200:
            return {"state": "HTTP_" + str(res.status_code)}
        buf = bytearray()
        async for block in res.aiter_bytes():
            if stop.is_set():
                return {"state": "CANCELLED"}
            buf.extend(block)
            if len(buf) > 65536:
                raise ValueError()
        streaming = payload["stream"]
        if streaming:
            rows = [
                line[5:].strip()
                for line in buf.decode().splitlines()
                if line.startswith("data:")
            ]
            if rows.pop() != "[DONE]":
                raise ValueError()
            events = [json.loads(line) for line in rows]
        else:
            events = [json.loads(buf)]
        content = ""
        finish = None
        usage = None
        rid = events[0]["id"]
        if not rid:
            raise ValueError()
        for e in events:
            if e["id"] != rid or e["model"] != payload["model"]:
                raise ValueError()
            usage = e.get("usage") or usage
            for c in e["choices"]:
                part = c["delta" if streaming else "message"]
                content += part.get("content") or ""
                finish = c.get("finish_reason") or finish
                if op == "tool":
                    fn = part["tool_calls"][0]["function"]
                    if fn["name"] != "ping" or json.loads(fn["arguments"]) != {}:
                        raise ValueError()
        if (
            finish != "tool_calls"
            if op == "tool"
            else finish != "stop" or content.strip() != "OK"
        ):
            raise ValueError()
        counts = {
            k: usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")
        }
        if (
            not all(type(n) is int and n > 0 for n in counts.values())
            or counts["prompt_tokens"] > 512
            or counts["completion_tokens"] > 16
            or counts["total_tokens"]
            != counts["prompt_tokens"] + counts["completion_tokens"]
        ):
            raise ValueError()
        return {
            "state": "SIMULATED" if transport else "SUCCESS",
            "model": payload["model"],
            "provider": v.provider,
            "op": op,
            "usage": counts,
            "id": hashlib.sha256(rid.encode()).hexdigest()[:12],
            "time": int(time.time()),
            "frames": len(events),
        }


async def probe(v, op, permit, stop, transport=None):
    if not v.key or time.monotonic() >= v.expiry:
        return {"state": "BLOCKED_KEY"}
    if stop.is_set():
        return {"state": "CANCELLED"}
    if (
        not isinstance(permit, Permit)
        or permit.binding != v.binding
        or permit.hard_stop is not True
        or not permit.reference
        or type(permit.remaining) is not int
        or permit.remaining < BUDGET
        or not time.time() < permit.expires <= time.time() + 60
    ):
        return {"state": "BLOCKED_COST"}
    if type(transport) is not httpx.MockTransport:
        raise ValueError()
    if v.active is not None:
        return {"state": "BUSY"}
    v.binding = secrets.token_hex(24)
    v.active = stop
    job = asyncio.create_task(wire(v, op, transport, stop))
    cancel = asyncio.create_task(stop.wait())
    try:
        done, _ = await asyncio.wait(
            [job, cancel], timeout=40, return_when=asyncio.FIRST_COMPLETED
        )
        if stop.is_set():
            return {"state": "CANCELLED"}
        if job not in done:
            return {"state": "TIMEOUT"}
        result = job.result()
        return dict(
            result,
            cost_basis=hashlib.sha256(permit.reference.encode()).hexdigest()[:12],
        )
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        httpx.HTTPError,
        OSError,
    ):
        return {"state": "FAILED"}
    finally:
        for t in (job, cancel):
            t.cancel()
        await asyncio.gather(job, cancel, return_exceptions=True)
        v.active = None


def register(app, controller=None):
    from integration.billing import BLOCK, HOME, Book, Controller

    controller = controller or Controller(Book(HOME))
    app.state.billing = controller

    def view(v):
        return {
            **v.state(),
            **controller.info(),
            **controller.trust_status(),
            **controller.preflight(v),
        }

    sessions = {}
    default = deployment()

    def remove(sid):
        v = sessions.pop(sid, None)
        if v:
            v.clear()

    def mode(request):
        s = sessions.get(request.cookies.get("mfg9"))
        return s.mode if s else default

    app.state.mfg_mode = mode

    @app.get("/api/r9/health")
    async def health(request: Request):
        return {
            "mode": mode(request),
            "offline": True,
            "engineering": "blocked" if mode(request) == "cloud" else "local",
            "release": False,
        }

    @app.get("/api/r9/settings")
    async def enter(request: Request):
        if (
            request.headers.get("x-mfg") != "local"
            and request.headers.get("origin") != ORIGIN
        ):
            return JSONResponse({}, 403)
        sid = request.cookies.get("mfg9")
        if sid not in sessions:
            if len(sessions) >= 32:
                return JSONResponse({}, 429)
            sid = secrets.token_urlsafe(32)
            sessions[sid] = Vault(default)
            asyncio.get_running_loop().call_later(600, remove, sid)
        res = JSONResponse(view(sessions[sid]), headers={"Cache-Control": "no-store"})
        res.set_cookie(
            "mfg9", sid, max_age=600, httponly=True, samesite="strict", path="/api"
        )
        return res

    @app.get("/api/r9/progress")
    async def progress(request: Request):
        v = sessions.get(request.cookies.get("mfg9"))
        if (
            not v
            or time.monotonic() >= v.expiry
            or request.headers.get("x-mfg") != "local"
            or request.headers.get("origin", ORIGIN) != ORIGIN
            or not secrets.compare_digest(
                request.headers.get("x-session", "").encode(), v.nonce.encode()
            )
        ):
            return JSONResponse({}, 403)
        return JSONResponse(
            {"preview": v.progress if v.active else ""},
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/r9/settings")
    async def change(request: Request):
        v = sessions.get(request.cookies.get("mfg9"))
        if (
            not v
            or time.monotonic() >= v.expiry
            or request.headers.get("origin") != ORIGIN
            or request.headers.get("x-mfg") != "local"
            or not secrets.compare_digest(
                request.headers.get("x-session", "").encode(), v.nonce.encode()
            )
        ):
            return JSONResponse({}, 403)
        try:
            if (
                request.headers.get("content-type") != "application/json"
                or not 0 < int(request.headers.get("content-length", 9999)) <= 6144
            ):
                raise ValueError()
            raw = await request.body()
            if len(raw) > 6144:
                raise ValueError()
            data = json.loads(raw, object_pairs_hook=unique)
            if not isinstance(data, dict) or (
                data.get("op") not in ("attest", "activate", "settle")
                and len(raw) > 1024
            ):
                raise ValueError()
            op = data.pop("op")
            result = {}
            if op == "select" and set(data) == {"mode", "model", "workspace"}:
                v.select(**data)
                v.nonce = secrets.token_urlsafe(32)
            elif op == "replace" and set(data) == {"credential"}:
                v.replace(data.pop("credential"))
            elif op == "activate" and set(data) == {"packet"}:
                controller.book.activate(data["packet"])
            elif op == "settle" and set(data) == {"packet"}:
                controller.settle_packet(data["packet"])
            elif op == "attest" and set(data) == {"packet"}:
                controller.import_account(v, data["packet"])
            elif op == "lower" and set(data) == {"provider", "micro"}:
                controller.book.lower(data["provider"], data["micro"])
                for item in sessions.values():
                    if item.active:
                        item.active.set()
                    if data["micro"] == 0 and data["provider"] in (
                        "all",
                        item.provider,
                    ):
                        item.clear()
            elif data:
                raise ValueError()
            elif op == "revoke":
                v.clear()
            elif op == "drop_proof":
                if v.active:
                    v.active.set()
                v.attested = None
                v.binding = secrets.token_hex(24)
                v.ticket = secrets.token_urlsafe(32)
            elif op == "cancel":
                if v.active:
                    v.active.set()
            elif op in ("generate", "stream", "tool"):
                ticket = request.headers.get("x-attempt", "")
                if v.key and not v.active:
                    try:
                        controller.proof(v, op)
                    except BLOCK:
                        result = {"state": "BLOCKED_COST"}
                    else:
                        if ticket != v.ticket:
                            return JSONResponse({}, 409)
                        v.ticket = secrets.token_urlsafe(32)
                        result = await controller.run(
                            v, op, ticket, request.is_disconnected
                        )
                else:
                    result = {"state": "BUSY" if v.active else "BLOCKED_KEY"}
                if (
                    result["state"] == "BLOCKED_COST"
                    and controller.info()["reason"] != "ACCOUNT_PROOF_REQUIRED"
                ):
                    result["reason"] = controller.info()["reason"]
            else:
                raise ValueError()
            return JSONResponse(
                {**view(v), **result}, headers={"Cache-Control": "no-store"}
            )
        except BLOCK:
            return JSONResponse({**view(v), "state": "BLOCKED_COST"})
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
            return JSONResponse({"state": "INVALID"}, 400)
