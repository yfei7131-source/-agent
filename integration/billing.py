"""R10-R1 only. One Windows writer. No initialization or refill on server startup."""

import asyncio
import hashlib
import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import httpx

from integration.providers import MODELS, fixed

ROUND = "MFG-V02-R10"
PRICE = "2026-12-23.1"
CAP = {"deepseek": 10_000_000, "qwen": 10_000_000, "all": 20_000_000}
ROOT = (Path("D:/") if os.name == "nt" else Path("/mnt") / "d") / "MFG_V02_R10"
HOME = ROOT / "billing"


# Public release has no independently verified account packet. An account packet
# must be reviewed out of band. Web inputs cannot add digests or settle bills.
def trusted(payload, purpose):
    """Machine administrator's read-only pins for independently checked attestations.
    Only exact SHA-256 digests, no key material, environment overrides or form inputs.
    Never create or change machine policy here.
    """
    if os.name != "nt" or purpose not in ("final", "account"):
        return False
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Policies\OmegaManufacturing\R10",
            0,
            winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        ) as k:
            pins, kind = winreg.QueryValueEx(k, purpose)
        return kind == winreg.REG_MULTI_SZ and sha(encode(payload)) in pins
    except OSError:
        return False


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
            not self.live or (home.absolute() == HOME and self.home == HOME.absolute())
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
                    (os.name == "nt" or not write)
                    and self.home == HOME.absolute()
                    and not HOME.is_junction()
                    and not ROOT.is_junction()
                )
                lock = json.loads((ROOT / "task.lock").read_bytes())
                require(
                    lock["task"] == ROUND
                    and lock["contract"] == "f2f4d17094486073359c6bf0db8acbad90818c3e"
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
                    and all(0 <= v <= CAP[p] for p, v in d["limits"].items())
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

    def reserve(self, rid, p, n, binding, expiry):
        def change(d):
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
                require(
                    receipt
                    == {
                        "round": ROUND,
                        "request": rid,
                        "binding": binding,
                        "final_micro": n,
                        "provider": r["provider"],
                    }
                    and trusted(receipt, "final")
                )
            r["final"] = n

        self.tx(change)


def quote(p, terms):
    # Unit: 1/1,000,000 CNY. Rates in tenths of CNY per million tokens.
    # Full advertised context even for short prompts, most expensive band.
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
        async for chunk in res.aiter_bytes():
            require(not stop.is_set() and len(raw) + len(chunk) <= 65536)
            raw.extend(chunk)
    if op == "stream":
        rows = [
            s[5:].strip() for s in raw.decode().splitlines() if s.startswith("data:")
        ]
        require(rows.pop() == "[DONE]" and len(rows) >= 2)
        events = [json.loads(s) for s in rows]
    else:
        events = [json.loads(raw)]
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
    def __init__(self, book, transport=None):
        self.book = book
        self.transport = transport
        require(
            transport is None
            and book.live
            or not book.live
            and type(transport) is httpx.MockTransport
        )

    def info(self):
        try:
            t = self.book.summary()
            return {
                "cost": t,
                "reason": "SEALED" if self.book.sealed() else "ACCOUNT_PROOF_REQUIRED",
            }
        except BLOCK:
            return {"cost": None, "reason": "NO_VERIFIED_LEDGER"}

    def proof(self, v):
        p = v.provider
        try:
            if self.book.live:
                lock = json.loads((ROOT / "task.lock").read_bytes())
                require(
                    os.name == "nt"
                    and lock["status"] == "running"
                    and (ROOT / "work").resolve() == Path(__file__).resolve().parents[1]
                )
                # Independently reviewed short-lived attestation, bound to this vault generation.
                # Cannot be submitted through settings, replaced by balance or an API usage line.
                a = json.loads((HOME / (p + ".attested")).read_bytes())
                require(
                    trusted(a, "account")
                    and a["witness"] == self.book.witness.read_text("ascii")
                )
            else:
                a = {
                    "account": "virtual-" + p,
                    "provider": p,
                    "model": MODELS[p],
                    "workspace": v.workspace,
                    "binding": v.binding,
                    "price": PRICE,
                    "round": ROUND,
                    "no_recharge": True,
                    "hard_stop": True,
                    "inclusive": True,
                    "quantum": 1,
                    "tax_bp": 0,
                    "expires": int(time.time()) + 60,
                }
            require(
                a["no_recharge"] is True
                and a["hard_stop"] is True
                and a["inclusive"] is True
                and a["account"]
                and a["round"] == ROUND
                and a["price"] == PRICE
                and a["provider"] == p
                and a["model"] == MODELS[p]
                and a["binding"] == v.binding
                and a["workspace"] == v.workspace
                and time.time() < a["expires"] <= time.time() + 60
            )
            return a
        except (OSError, KeyError, TypeError, ValueError) as e:
            raise BLOCK() from e

    async def run(self, v, op, ticket, disconnected=None):
        if not v.key or time.monotonic() >= v.expiry:
            return {"state": "BLOCKED_KEY"}
        if v.active:
            return {"state": "BUSY"}
        stop = asyncio.Event()
        v.active = stop
        trace = []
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
                for step in range(3 if op == "tool" else 1):
                    await check()
                    a = self.proof(v)
                    url, payload = plan(v, op, step)
                    n = quote(v.provider, a)
                    expires = min(int(time.time()) + 55, a["expires"])
                    rid = sha(encode([ROUND, ticket, step]))
                    binding = sha(encode([a, op, url, sha(payload), n, expires, rid]))
                    await check()
                    require(plan(v, op, step) == (url, payload))
                    self.book.reserve(rid, v.provider, n, binding, expires)
                    await check()
                    require(time.time() < expires and not self.book.sealed())
                    row = await asyncio.wait_for(
                        receive(client, v, url, payload, op, step, stop),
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
