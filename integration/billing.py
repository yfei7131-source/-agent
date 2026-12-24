"""R11. One authoritative ledger, no creation or refill on service startup."""

import asyncio
import hashlib
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import httpx

from integration import attestation
from integration.providers import MODELS, fixed

ROUND = "MFG-V02-R11"
PRICE = "2026-12-25.1"
CAP = {"deepseek": 10_000_000, "qwen": 10_000_000, "all": 20_000_000}
# A portable pointer to the one existing reconciled ledger. No creation, no auto-migration.
ROOT = Path(
    os.environ.get("MFG_BILLING_HOME", str(Path.home() / ".omega-manufacturing"))
)
HOME = ROOT / ROUND
VERSIONS = {"deepseek": "DeepSeek-V4.1-Flash-1214", "qwen": MODELS["qwen"]}


class BLOCK(ValueError):
    pass


def require(ok):
    if not ok:
        raise BLOCK()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(d):
    return json.dumps(
        d, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def stamp(path, data):
    tmp = path.with_suffix(".next")
    with tmp.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def totals(d):
    result = {
        p: {"limit": n, "settled": 0, "pending": 0, "reserved": 0}
        for p, n in d["limits"].items()
    }
    for r in d["requests"].values():
        for p in (r["provider"], "all"):
            a = result[p]
            if r["final"] is None:
                a["pending"] += r["max"]
                a["reserved"] += r["max"]
            else:
                a["settled"] += r["final"]
    for a in result.values():
        a["available"] = (
            0 if d["sealed"] else max(0, a["limit"] - a["settled"] - a["pending"])
        )
    return result


class Book:
    """Use SQLite's write lock while checking a second, independent high water mark.
    A crash in between commits deliberately requires reconciliation."""

    def __init__(self, home):
        self.home = home.resolve()
        self.db = self.home / "round.sqlite"
        self.witness = self.home.parent / (self.home.name + ".witness")
        self.live = self.home == HOME.resolve()
        require(
            not self.live
            or (
                HOME.is_absolute()
                and home.absolute() == HOME
                and self.home == HOME.absolute()
            )
        )

    @classmethod
    def open_fixture(cls, home):
        b = cls(home)
        require(not b.live)
        b._initialize()
        return b

    def _initialize(self):
        require(not self.live)  # runtime cannot provision or replace a live round
        require(not self.witness.exists() and not self.home.exists())
        self.home.mkdir()
        data = encode(
            {
                "round": ROUND,
                "live": self.live,
                "revision": 0,
                "clock": int(time.time()),
                "sealed": False,
                "limits": CAP,
                "requests": {},
            }
        )
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("CREATE TABLE book(body BLOB NOT NULL)")
            c.execute("INSERT INTO book VALUES(?)", (data,))
            c.commit()
        stamp(self.witness, sha(data).encode())

    def tx(self, fn, write=True):
        try:
            require(
                self.db.is_file()
                and self.witness.is_file()
                and not self.db.is_symlink()
                and not self.witness.is_symlink()
            )
            if self.live:
                require(
                    self.home == HOME.absolute()
                    and HOME.resolve() == HOME
                    and not HOME.is_junction()
                    and not ROOT.is_junction()
                )
            with closing(
                sqlite3.connect(
                    self.db.as_uri() + ("?mode=rw" if write else "?mode=ro"),
                    uri=True,
                    timeout=3,
                )
            ) as c:
                c.execute("PRAGMA trusted_schema=OFF")
                c.execute("PRAGMA synchronous=FULL")
                c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                (row,) = c.execute("SELECT body FROM book").fetchall()
                data = row[0]
                require(sha(data).encode() == self.witness.read_bytes())
                d = json.loads(data)
                require(
                    d["round"] == ROUND
                    and d["live"] == self.live
                    and int(time.time()) >= d["clock"]
                )
                require(
                    d["limits"].keys() == CAP.keys()
                    and all(
                        type(v) is int and 0 <= v <= CAP[p]
                        for p, v in d["limits"].items()
                    )
                )
                require(
                    type(d["sealed"]) is bool
                    and type(d["revision"]) is int
                    and d["revision"] >= 0
                    and type(d["clock"]) is int
                )
                for req in d["requests"].values():
                    require(
                        req["provider"] in MODELS
                        and type(req["max"]) is int
                        and 0 < req["max"] <= CAP[req["provider"]]
                        and (
                            req["final"] is None
                            or (
                                type(req["final"]) is int
                                and 0 <= req["final"] <= req["max"]
                            )
                        )
                    )
                result = fn(d)
                if write:
                    d["revision"] += 1
                    d["clock"] = int(time.time())
                    data = encode(d)
                    c.execute("UPDATE book SET body=?", (data,))
                    stamp(self.witness, sha(data).encode())
                c.commit()
                return result
        except (
            ValueError,
            sqlite3.Error,
            OSError,
            TypeError,
            KeyError,
            AttributeError,
        ) as e:
            raise BLOCK() from e

    def summary(self):
        return self.tx(totals, False)

    def sealed(self):
        return self.tx(lambda d: d["sealed"], False)

    def seal(self):
        self.tx(lambda d: d.update(sealed=True))

    def lower(self, provider, amount):
        require(isinstance(provider, str) and provider in CAP)

        def change(d):
            require(
                not d["sealed"]
                and type(amount) is int
                and 0 <= amount <= d["limits"][provider]
            )
            d["limits"][provider] = amount

        self.tx(change)

    def reserve(self, rid, p, n, binding, expiry, witness=None):
        def change(d):
            if self.live or witness is not None:
                require(witness == sha(encode(d)))
            require(
                not d["sealed"]
                and p in MODELS
                and type(n) is int
                and n > 0
                and rid
                and binding
                and rid not in d["requests"]
            )
            require(time.time() < expiry <= time.time() + 60)
            t = totals(d)
            require(n <= min(t[p]["available"], t["all"]["available"]))
            d["requests"][rid] = {
                "provider": p,
                "max": n,
                "final": None,
                "binding": binding,
                "expires": expiry,
                "issued": int(time.time()),
            }

        self.tx(change)

    def witness_hash(self):
        return self.tx(lambda d: sha(encode(d)), False)

    def check_dispatch(self, rid, binding, p, n, expected):
        def check(d):
            r = d["requests"][rid]
            t = totals(d)
            require(
                not d["sealed"]
                and expected == sha(encode(d))
                and r["provider"] == p
                and r["binding"] == binding
                and r["max"] == n
                and r["final"] is None
                and time.time() < r["expires"]
                and all(
                    t[k]["settled"] + t[k]["pending"] <= t[k]["limit"]
                    for k in (p, "all")
                )
            )

        self.tx(check, False)

    def settle(self, rid, n, binding, receipt=None):
        def change(d):
            r = d["requests"][rid]
            require(
                type(n) is int
                and 0 <= n <= r["max"]
                and r["final"] in (None, n)
                and r["binding"] == binding
            )
            if self.live:
                claims = attestation.verify(receipt, "final", attestation.FINAL_PINS)
                require(
                    encode(claims)
                    == encode(
                        {
                            "round": ROUND,
                            "request": rid,
                            "binding": binding,
                            "final_micro": n,
                            "provider": r["provider"],
                        }
                    )
                )
            r["final"] = n

        self.tx(change)


def quote(p, terms):
    # Unit: 1/1,000,000 CNY. Rates in tenths of CNY per million tokens.
    # Full advertised context even for short prompts, most expensive band.
    require(p in MODELS)
    a, b = (20, 80) if p == "deepseek" else (12, 120)
    quantum, tax = terms["quantum"], terms["tax_bp"]
    require(
        type(quantum) is int
        and 1 <= quantum <= 1_000_000
        and type(tax) is int
        and 0 <= tax <= 10_000
    )

    def up(rate, n):
        v = rate * n * (10000 + tax)
        return ((v + 100000 * quantum - 1) // (100000 * quantum)) * quantum

    return up(a, 1048576) + up(b, 128)


def plan(v, op, step):
    url, body = fixed(v, op)
    require(0 <= step < 3 and (not step or op == "tool"))
    body["max_tokens"] = 128
    if op == "tool":
        body["messages"][0]["content"] = (
            "Call ping twice, one at a time. After two pong results reply OK."
        )
        for i in range(step):
            call = {
                "id": "call_ping_" + str(i),
                "type": "function",
                "function": {"name": "ping", "arguments": "{}"},
            }
            body["messages"].extend(
                [
                    {"role": "assistant", "content": "", "tool_calls": [call]},
                    {"role": "tool", "tool_call_id": call["id"], "content": "pong"},
                ]
            )
        if step == 2:
            del body["tools"]
    return url, encode(body)


async def receive(client, v, url, payload, op, step, stop):
    if stop.is_set():
        raise InterruptedError
    async with client.stream(
        "POST",
        url,
        content=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + v.key.decode("ascii"),
            "Accept-Encoding": "identity",
        },
    ) as res:
        require(
            res.status_code == 200
            and res.headers.get("content-encoding", "identity") == "identity"
        )
        raw = bytearray()
        cursor = 0
        partial = ""
        async for chunk in res.aiter_bytes():
            require(not stop.is_set() and len(raw) + len(chunk) <= 65536)
            raw.extend(chunk)
            if op == "stream":
                while (end := raw.find(b"\n", cursor)) >= 0:
                    line = raw[cursor:end].strip()
                    cursor = end + 1
                    if not line.startswith(b"data:") or line[5:].strip() == b"[DONE]":
                        continue
                    for choice in json.loads(
                        line[5:], object_pairs_hook=attestation.unique
                    )["choices"]:
                        partial += choice["delta"].get("content") or ""
                        require("OK".startswith(partial.strip()))
                        # Show only a validated fixed enum. Success still requires finish, usage and DONE.
                        v.progress = partial.strip()
    if op == "stream":
        rows = [
            s[5:].strip() for s in raw.decode().splitlines() if s.startswith("data:")
        ]
        require(rows.pop() == "[DONE]" and len(rows) >= 2)
        events = [json.loads(s, object_pairs_hook=attestation.unique) for s in rows]
    else:
        events = [json.loads(raw, object_pairs_hook=attestation.unique)]
    rid = events[0]["id"]
    require(isinstance(rid, str) and bool(rid))
    text = ""
    finish = None
    usage = None
    calls = []
    for e in events:
        require(e["id"] == rid and e["model"] == MODELS[v.provider])
        usage = e.get("usage") or usage
        for c in e["choices"]:
            part = c["delta" if op == "stream" else "message"]
            require(not part.get("reasoning_content"))
            text += part.get("content") or ""
            calls += part.get("tool_calls") or []
            finish = c.get("finish_reason") or finish
    if op == "tool" and step < 2:
        require(finish == "tool_calls" and not text and len(calls) == 1)
        require(
            set(calls[0]) <= {"id", "type", "function"}
            and calls[0].get("type", "function") == "function"
            and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", calls[0]["id"])
        )
        fn = calls[0]["function"]
        require(
            set(fn) == {"name", "arguments"}
            and fn["name"] == "ping"
            and fn["arguments"].strip() == "{}"
        )
    else:
        require(finish == "stop" and not calls and text.strip() == "OK")
    a, b, c = (usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
    require(
        all(type(i) is int and i > 0 for i in (a, b, c))
        and a + b == c
        and a <= 1048576
        and b <= 128
    )
    return {
        "id": sha(rid.encode())[:20],
        "time": int(time.time()),
        "tokens": [a, b, c],
        "frames": len(events),
        "step": step,
    }


class Controller:
    def __init__(self, book, transport=None, *, fixture_pins=None):
        self.book = book
        self.transport = transport
        require(
            (transport is None and book.live and fixture_pins is None)
            or (not book.live and type(transport) is httpx.MockTransport)
        )
        self.pins = attestation.ACCOUNT_PINS if book.live else fixture_pins

    def info(self):
        try:
            t = self.book.summary()
            return {
                "cost": t,
                "reason": "SEALED" if self.book.sealed() else "ACCOUNT_PROOF_REQUIRED",
            }
        except BLOCK:
            return {"cost": None, "reason": "NO_VERIFIED_LEDGER"}

    def challenge(self, v):
        return {
            "round": ROUND,
            "provider": v.provider,
            "workspace": v.workspace,
            "binding": v.binding,
            "model": MODELS[v.provider],
            "version": VERSIONS[v.provider],
            "price": PRICE,
            "witness": self.book.witness_hash(),
            "ticket_hash": sha(v.ticket.encode()),
            "mode": v.mode,
        }

    def import_account(self, v, packet):
        require(self.pins and v.key and not v.active and not self.book.sealed())
        try:
            claims = attestation.verify(packet, "account", self.pins)
            origin = self.challenge(v)
            flags = {
                "no_recharge",
                "hard_stop",
                "inclusive",
                "cn_only",
                "reconciled",
                "sole_writer",
            }
            require(
                set(claims)
                == set(origin)
                | flags
                | {"expires", "issued", "account", "quantum", "tax_bp", "operation"}
            )
            require(
                all(claims[k] == x for k, x in origin.items())
                and all(claims[f] is True for f in flags)
            )
            require(
                re.fullmatch("[0-9a-f]{64}", claims["account"])
                and claims["operation"] in ("generate", "stream", "tool")
                and type(claims["issued"]) is int
                and type(claims["expires"]) is int
                and claims["issued"]
                <= time.time()
                < claims["expires"]
                <= claims["issued"] + 180
            )
            quote(v.provider, claims)
            v.attested = claims
        except (OSError, ValueError, TypeError, KeyError) as e:
            raise BLOCK() from e

    def proof(self, v, op=None, *, witness=None):
        p = v.provider
        if self.pins is None:
            require(not self.book.live)
            return {
                "account": "virtual-" + p,
                "provider": p,
                "binding": v.binding,
                "model": MODELS[p],
                "workspace": v.workspace,
                "round": ROUND,
                "price": PRICE,
                "quantum": 1,
                "tax_bp": 0,
                "expires": int(time.time()) + 60,
            }
        a = v.attested
        require(
            a is not None
            and a["binding"] == v.binding
            and a["model"] == MODELS[p]
            and a["workspace"] == v.workspace
            and a["mode"] == v.mode
            and a["issued"] <= time.time() < a["expires"]
            and (op is None or op == a["operation"])
            and (witness if witness is not None else a["witness"])
            == self.book.witness_hash()
            and not self.book.sealed()
        )
        return a

    def preflight(self, v):
        if not v.key or self.pins is None:
            return {}
        try:
            challenge = self.challenge(v)
            a = self.proof(v)
            n = quote(v.provider, a)
            count = 3 if a["operation"] == "tool" else 1
            t = self.book.summary()
            ok = n * count <= min(t[k]["available"] for k in (v.provider, "all"))
            return {
                "challenge": challenge,
                "proofState": "READY" if ok else "INSUFFICIENT",
                "ceiling": n * count,
                "operation": a["operation"],
                "proofExpiry": a["expires"],
            }
        except BLOCK:
            try:
                return {
                    "challenge": self.challenge(v),
                    "proofState": "REQUIRED" if self.pins else "NO_ISSUER",
                }
            except BLOCK:
                return {"proofState": "NO_VERIFIED_LEDGER"}

    async def run(self, v, op, ticket, disconnected=None):
        if not v.key or time.monotonic() >= v.expiry:
            return {"state": "BLOCKED_KEY"}
        if v.active:
            return {"state": "BUSY"}
        stop = asyncio.Event()
        v.active = stop
        trace = []
        v.progress = ""
        generation = v.binding

        async def check():
            if disconnected and await disconnected():
                stop.set()
            if stop.is_set() or generation != v.binding or time.monotonic() >= v.expiry:
                raise InterruptedError

        async def invoke():
            async with httpx.AsyncClient(
                transport=self.transport,
                trust_env=False,
                verify=True,
                follow_redirects=False,
                timeout=55,
            ) as client:
                current = None
                if self.pins is not None:
                    signed = self.proof(v, op)
                    require(signed["ticket_hash"] == sha(ticket.encode()))
                    current = signed["witness"]
                    require(self.preflight(v).get("proofState") == "READY")
                for step in range(3 if op == "tool" else 1):
                    await check()
                    a = self.proof(v, op, witness=current)
                    url, payload = plan(v, op, step)
                    n = quote(v.provider, a)
                    expires = min(int(time.time()) + 55, a["expires"])
                    rid = sha(encode([ROUND, ticket, step]))
                    binding = sha(encode([a, op, url, sha(payload), n, expires, rid]))
                    await check()
                    require(plan(v, op, step) == (url, payload))
                    self.book.reserve(rid, v.provider, n, binding, expires, current)
                    current = self.book.witness_hash()
                    await check()

                    async def dispatch(current, a, rid, binding, n, step, url, payload):
                        await asyncio.sleep(0)
                        # Re-check after the final queue turn. No await before entering the transport.
                        if (
                            stop.is_set()
                            or generation != v.binding
                            or time.monotonic() >= v.expiry
                        ):
                            raise InterruptedError
                        if self.pins is not None:
                            require(self.proof(v, op, witness=current) is a)
                        self.book.check_dispatch(rid, binding, v.provider, n, current)
                        require(plan(v, op, step) == (url, payload))
                        return await receive(client, v, url, payload, op, step, stop)

                    row = await asyncio.wait_for(
                        dispatch(current, a, rid, binding, n, step, url, payload),
                        timeout=min(59, v.expiry - time.monotonic()),
                    )
                    trace.append(
                        dict(
                            row,
                            provider=v.provider,
                            model=MODELS[v.provider],
                            max_micro=n,
                            request=rid,
                        )
                    )
                    await check()

        async def watch():
            while not stop.is_set():
                if disconnected and await disconnected():
                    stop.set()
                await asyncio.sleep(0.05)

        job = asyncio.create_task(invoke())
        cancel = asyncio.create_task(watch())
        try:
            done, _ = await asyncio.wait(
                [job, cancel], timeout=180, return_when=asyncio.FIRST_COMPLETED
            )
            if stop.is_set():
                return {"state": "CANCELLED"}
            if job not in done:
                return {"state": "TIMEOUT"}
            job.result()
            return {
                "state": "SUCCESS" if self.book.live else "SIMULATED",
                "trace": trace,
                "id": trace[-1]["id"],
            }
        except InterruptedError:
            return {"state": "CANCELLED"}
        except BLOCK:
            return {"state": "BLOCKED_COST"}
        except (
            httpx.HTTPError,
            ValueError,
            TypeError,
            IndexError,
            AttributeError,
            OSError,
            KeyError,
        ):
            return {"state": "FAILED"}
        finally:
            stop.set()
            for t in (job, cancel):
                t.cancel()
            await asyncio.gather(job, cancel, return_exceptions=True)
            v.active = None
            v.attested = None
