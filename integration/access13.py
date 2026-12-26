"""MFG-V02-R13 ordinary-user access to domestic cloud models.

Default product mode: choose a model -> enter the API key in memory -> set a
software budget cap -> test the connection -> use synthetic AI chat.  No dual
public keys, no manual signature.  The R12 dual-key review path stays in
``integration.providers`` as an optional advanced (enterprise) mode.

Safety boundaries kept on this path:
* key: process memory only, session TTL, never persisted/logged/echoed (tail only);
* cost: official public price table (peak/off-peak, cache hit/miss, output),
  worst-case reservation before dispatch, settlement from official usage,
  unknown outcomes keep the reservation, never auto-retry, never recharge;
* data isolation: cloud requests only carry server-defined synthetic tasks;
  default mode is local and any outbound call needs an explicit mode switch.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import secrets
import socket
import sqlite3
import ssl
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse

ROUND = "MFG-V02-R13"
ORIGIN = "http://127.0.0.1:" + str(int(os.environ.get("OMEGA_PORT", "8765")))
PRICE_TABLE = "2026-12-26.R13"
CHAT_URL = "https://api.deepseek.com/chat/completions"
MODELS_URL = "https://api.deepseek.com/models"
MODES = ("local", "cloud", "hybrid")
AUTH = {"deepseek": 1_000_000, "qwen": 0}  # micro-CNY, this round's written authorization
MAX_BODY = 6144
MAX_RESPONSE = 65536
PROXY_RE = re.compile(r"^https?://[A-Za-z0-9.\-]{1,253}(:\d{1,5})?$")


def ceil_div(n: int, d: int) -> int:
    return -(-n // d)


@dataclass(frozen=True)
class Model:
    provider: str
    id: str
    label: str
    context: int
    max_output: int
    hit: tuple[int, int]  # nano-CNY per token: (peak, off-peak)
    miss: tuple[int, int]
    out: tuple[int, int]
    enabled: bool = True
    note: str = ""

    def price(self, phase: str) -> dict:
        i = 0 if phase == "peak" else 1
        return {"hit": self.hit[i], "miss": self.miss[i], "out": self.out[i]}

    def view(self) -> dict:
        return {
            "provider": self.provider,
            "id": self.id,
            "label": self.label,
            "context": self.context,
            "maxOutput": self.max_output,
            "enabled": self.enabled,
            "note": self.note,
            "cnyPerMillion": {
                k: [round(v[0] / 1000, 4), round(v[1] / 1000, 4)]
                for k, v in (("hit", self.hit), ("miss", self.miss), ("out", self.out))
            },
        }


# Official public list and prices read on 2026-12-26 (CNY per 1M tokens):
# deepseek-flash  hit 0.04/0.02, miss 2/1, out 8/4;
# deepseek-v4-pro hit 0.30/0.15, miss 9/4.5, out 27/13.5.  (peak/off-peak)
CATALOG = {
    "deepseek-flash": Model(
        "deepseek", "deepseek-flash", "DeepSeek V4.1 Flash（deepseek-flash）",
        1048576, 393216, (40, 20), (2000, 1000), (8000, 4000),
    ),
    "deepseek-v4-pro": Model(
        "deepseek", "deepseek-v4-pro", "DeepSeek V4 Pro（deepseek-v4-pro）",
        1048576, 393216, (300, 150), (9000, 4500), (27000, 13500),
    ),
    "qwen-flash-2025-07-28": Model(
        "qwen", "qwen-flash-2025-07-28", "通义千问 Qwen Flash（本轮 0 元授权，未启用）",
        0, 0, (0, 0), (0, 0), (0, 0), enabled=False, note="本轮授权 0 元，禁止调用",
    ),
}


def phase_for(ts: float | None = None) -> str:
    """Official rule (Beijing time): Mon-Fri 09:00-12:00 and 14:00-18:00 are
    peak, statutory holidays excluded; all other times are off-peak.
    We never assume a holiday and use a 5 minute safety margin around the
    boundaries, so the estimate can only be more expensive, never cheaper."""
    t = time.time() if ts is None else ts
    bj = time.gmtime(t + 8 * 3600)
    minutes = bj.tm_hour * 60 + bj.tm_min
    if bj.tm_wday >= 5:
        return "off"
    if 8 * 60 + 55 <= minutes < 12 * 60 + 5 or 13 * 60 + 55 <= minutes < 18 * 60 + 5:
        return "peak"
    return "off"


def prompt_bound(messages: list, tools: list | None = None) -> int:
    """Upper bound for prompt tokens: serialized UTF-8 bytes + per-message
    framing.  Every token covers at least one byte, so bytes bound tokens."""
    raw = json.dumps(
        {"messages": messages, "tools": tools or []},
        ensure_ascii=False, separators=(",", ":"),
    ).encode("utf-8")
    return len(raw) + 32 * len(messages) + 64


def worst_cost(model: Model, phase: str, bound: int, max_tokens: int) -> int:
    p = model.price(phase)
    return ceil_div(bound * p["miss"] + max_tokens * p["out"], 1000)


def actual_cost(model: Model, phase: str, usage: dict) -> int:
    p = model.price(phase)
    prompt = int(usage["prompt_tokens"])
    completion = int(usage["completion_tokens"])
    hit = int(usage.get("prompt_cache_hit_tokens") or 0)
    miss = int(usage.get("prompt_cache_miss_tokens") or 0)
    if hit < 0 or miss < 0 or hit + miss != prompt:
        # Conservative: treat every unclassified prompt token as a cache miss.
        miss = max(0, prompt - max(0, hit))
    nano = hit * p["hit"] + miss * p["miss"] + completion * p["out"]
    return ceil_div(nano, 1000)


class Blocked(Exception):
    """Cost can not be bounded reliably -> do not send."""


class Ledger:
    """Independent R13 ledger (never touches the sealed R12 ledger)."""

    def __init__(self, home: Path, caps: dict | None = None, *, round_id=ROUND):
        self.home = Path(home).resolve()
        self.db = self.home / "round.sqlite"
        self.home.mkdir(parents=True, exist_ok=True)
        caps = dict(AUTH) if caps is None else dict(caps)
        if any(type(v) is not int or v < 0 for v in caps.values()):
            raise ValueError("caps")
        self.round_id = round_id
        self._init(caps)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init(self, caps: dict) -> None:
        conn = self._connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS requests(
                  attempt TEXT PRIMARY KEY,
                  ts REAL NOT NULL, op TEXT NOT NULL, provider TEXT NOT NULL,
                  model TEXT NOT NULL, phase TEXT NOT NULL, round INTEGER NOT NULL,
                  state TEXT NOT NULL, reserved_micro INTEGER NOT NULL,
                  settled_micro INTEGER, prompt_tokens INTEGER,
                  completion_tokens INTEGER, hit_tokens INTEGER, miss_tokens INTEGER,
                  detail TEXT
                );
                CREATE TABLE IF NOT EXISTS events(
                  seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL,
                  kind TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
                  prev TEXT NOT NULL, hash TEXT NOT NULL
                );
                """
            )
            defaults = {
                "round": self.round_id, "price_table": PRICE_TABLE,
                "cap_deepseek": str(caps.get("deepseek", 0)),
                "cap_qwen": str(caps.get("qwen", 0)),
                "mode": "local", "model": "deepseek-flash",
                "proxy": "", "sealed": "0",
            }
            for k, v in defaults.items():
                conn.execute("INSERT OR IGNORE INTO meta(k,v) VALUES(?,?)", (k, v))
            if conn.execute("SELECT v FROM meta WHERE k='round'").fetchone()[0] != self.round_id:
                raise ValueError("wrong ledger round")
            row = conn.execute("SELECT v FROM meta WHERE k='events_head'").fetchone()
            if row is None:
                conn.execute("INSERT INTO meta(k,v) VALUES('events_head','')")
        finally:
            conn.close()

    @contextmanager
    def _tx(self):
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()

    def meta(self, key: str, default=None):
        conn = self._connect()
        try:
            row = conn.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
            return row["v"] if row else default
        finally:
            conn.close()

    def set_meta(self, key: str, value: str) -> None:
        with self._tx() as c:
            c.execute(
                "INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                (key, value),
            )

    def event(self, kind: str, detail: str = "") -> str:
        with self._tx() as c:
            prev = c.execute("SELECT v FROM meta WHERE k='events_head'").fetchone()["v"]
            h = hashlib.sha256((prev + "|" + kind + "|" + detail).encode()).hexdigest()
            c.execute(
                "INSERT INTO events(ts,kind,detail,prev,hash) VALUES(?,?,?,?,?)",
                (time.time(), kind, detail[:400], prev, h),
            )
            c.execute("UPDATE meta SET v=? WHERE k='events_head'", (h,))
            return h

    def sealed(self) -> bool:
        return self.meta("sealed", "0") == "1"

    def seal(self) -> dict:
        with self._tx() as c:
            c.execute("UPDATE meta SET v='1' WHERE k='sealed'")
        self.event("seal", "round closed for this authorization")
        return self.summary()

    def caps(self) -> dict:
        ds = int(self.meta("cap_deepseek", "0"))
        qw = int(self.meta("cap_qwen", "0"))
        return {"deepseek": ds, "qwen": qw, "total": ds + qw}

    def _sums(self, conn: sqlite3.Connection) -> dict:
        row = conn.execute(
            """
            SELECT
              COALESCE(SUM(CASE WHEN state IN ('settled','overrun')
                                THEN COALESCE(settled_micro,0) ELSE 0 END),0) AS settled,
              COALESCE(SUM(CASE WHEN state IN ('reserved','unknown')
                                THEN reserved_micro ELSE 0 END),0) AS reserved
            FROM requests
            """
        ).fetchone()
        return {"settled": row["settled"], "reserved": row["reserved"]}

    def summary(self) -> dict:
        conn = self._connect()
        try:
            total = self._sums(conn)
            by = {}
            for p in ("deepseek", "qwen"):
                r = conn.execute(
                    """
                    SELECT
                      COALESCE(SUM(CASE WHEN state IN ('settled','overrun')
                                        THEN COALESCE(settled_micro,0) ELSE 0 END),0) AS s,
                      COALESCE(SUM(CASE WHEN state IN ('reserved','unknown')
                                        THEN reserved_micro ELSE 0 END),0) AS r
                    FROM requests WHERE provider=?
                    """,
                    (p,),
                ).fetchone()
                by[p] = {"settled": r["s"], "reserved": r["r"]}
        finally:
            conn.close()
        caps = self.caps()
        committed = total["settled"] + total["reserved"]
        out = {
            "settled": total["settled"],
            "reserved": total["reserved"],
            "committed": committed,
            "available": max(0, caps["total"] - committed),
            "sealed": self.sealed(),
            "byProvider": {
                p: {
                    "cap": caps[p],
                    "settled": by[p]["settled"],
                    "reserved": by[p]["reserved"],
                    "available": max(0, caps[p] - by[p]["settled"] - by[p]["reserved"]),
                }
                for p in ("deepseek", "qwen")
            },
        }
        return out

    def reserve(
        self, attempt: str, op: str, provider: str, model: str, phase: str,
        worst_micro: int, round_no: int = 1,
    ) -> None:
        if type(worst_micro) is not int or worst_micro < 1:
            raise Blocked("cost_unbounded")
        with self._tx() as c:
            meta = {r["k"]: r["v"] for r in c.execute("SELECT k,v FROM meta")}
            if meta.get("sealed") == "1":
                raise Blocked("sealed")
            if meta.get("overrun") == "1":
                raise Blocked("overrun_incident")
            caps = {
                "deepseek": int(meta.get("cap_deepseek", "0")),
                "qwen": int(meta.get("cap_qwen", "0")),
            }
            caps["total"] = caps["deepseek"] + caps["qwen"]
            if provider not in ("deepseek", "qwen"):
                raise Blocked("provider")
            if worst_micro > caps[provider]:
                raise Blocked("provider_cap")
            total = self._sums(c)
            if total["settled"] + total["reserved"] + worst_micro > caps["total"]:
                raise Blocked("total_cap")
            row = c.execute(
                "SELECT 1 FROM requests WHERE provider=?", (provider,)
            ).fetchone()
            psum = (
                c.execute(
                    """
                    SELECT
                      COALESCE(SUM(CASE WHEN state IN ('settled','overrun')
                                        THEN COALESCE(settled_micro,0) ELSE 0 END),0) AS s,
                      COALESCE(SUM(CASE WHEN state IN ('reserved','unknown')
                                        THEN reserved_micro ELSE 0 END),0) AS r
                    FROM requests WHERE provider=?
                    """,
                    (provider,),
                ).fetchone()
            )
            if psum["s"] + psum["r"] + worst_micro > caps[provider]:
                raise Blocked("provider_cap")
            c.execute(
                "INSERT INTO requests(attempt,ts,op,provider,model,phase,round,state,reserved_micro) "
                "VALUES(?,?,?,?,?,?,?,'reserved',?)",
                (attempt, time.time(), op, provider, model, phase, round_no, worst_micro),
            )

    def settle(self, attempt: str, usage: dict, cost_micro: int) -> str:
        with self._tx() as c:
            row = c.execute("SELECT * FROM requests WHERE attempt=?", (attempt,)).fetchone()
            if row is None or row["state"] != "reserved":
                raise sqlite3.OperationalError("no reservation")
            state = "settled" if cost_micro <= row["reserved_micro"] else "overrun"
            if state == "overrun":
                c.execute(
                    "INSERT INTO meta(k,v) VALUES('overrun','1') "
                    "ON CONFLICT(k) DO UPDATE SET v='1'"
                )
            c.execute(
                "UPDATE requests SET state=?, settled_micro=?, prompt_tokens=?, "
                "completion_tokens=?, hit_tokens=?, miss_tokens=? WHERE attempt=?",
                (
                    state, cost_micro, int(usage["prompt_tokens"]),
                    int(usage["completion_tokens"]),
                    int(usage.get("prompt_cache_hit_tokens") or 0),
                    int(usage.get("prompt_cache_miss_tokens") or 0), attempt,
                ),
            )
            return state

    def fail(self, attempt: str, state: str, detail: str = "") -> None:
        """state: 'failed' releases the reservation; 'unknown' keeps it."""
        if state not in ("failed", "unknown", "cancelled"):
            raise ValueError(state)
        with self._tx() as c:
            c.execute(
                "UPDATE requests SET state=?, settled_micro=?, detail=? "
                "WHERE attempt=? AND state='reserved'",
                (state, 0 if state in ("failed", "cancelled") else None,
                 detail[:200], attempt),
            )

    def requests(self, limit: int = 12) -> list[dict]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM requests ORDER BY ts DESC LIMIT ?", (limit,)
            ).fetchall()
        finally:
            conn.close()
        return [dict(r) for r in rows]


class KeyVault:
    """Process-memory credential store. Never written anywhere."""

    def __init__(self, ttl: int = 1800):
        self.ttl = ttl
        self._key = bytearray()
        self.expiry = 0.0
        self.tail = ""

    def set(self, credential: str) -> None:
        if not isinstance(credential, str) or not re.fullmatch(r"[A-Za-z0-9._\-]{8,256}", credential):
            raise ValueError("credential")
        self.clear()
        self._key.extend(credential.encode("ascii"))
        self.expiry = time.monotonic() + self.ttl
        self.tail = credential[-4:]

    def clear(self) -> None:
        for i in range(len(self._key)):
            self._key[i] = 0
        self._key.clear()
        self.tail = ""
        self.expiry = 0.0

    def get(self) -> bytes | None:
        if not self._key:
            return None
        if time.monotonic() >= self.expiry:
            self.clear()
            return None
        return bytes(self._key)

    def state(self) -> dict:
        ok = self.get() is not None
        return {
            "configured": ok,
            "tail": ("…" + self.tail) if ok else "",
            "ttl": max(0, int(self.expiry - time.monotonic())) if ok else 0,
        }


# Server-defined synthetic tasks.  No user text and no engineering data.
TASKS = {
    "test": dict(
        messages=[
            {"role": "system", "content": "Connection self-test. Reply with exactly OK."},
            {"role": "user", "content": "Reply OK."},
        ],
        max_tokens=8,
        stream=False,
    ),
    "generate": dict(
        messages=[
            {"role": "system", "content": "Synthetic arithmetic test. Follow the format exactly."},
            {
                "role": "user",
                "content": "Wearing a red hat, Alice is one year older than Bob. Bob is 9. Answer with only Alice's age in digits.",
            },
        ],
        max_tokens=8,
        stream=False,
    ),
    "stream": dict(
        messages=[
            {"role": "user", "content": "Count from 1 to 5 separated by single spaces. Output only the numbers."}
        ],
        max_tokens=16,
        stream=True,
    ),
}

TOOL_PROMPT = [
    {
        "role": "system",
        "content": (
            "Synthetic tool test. You must call the ping tool exactly once with an empty "
            "JSON object. Do not answer with text before calling the tool. After the tool "
            "result arrives, reply with exactly DONE."
        ),
    },
    {"role": "user", "content": "Run the synthetic ping tool, then report DONE."},
]
TOOL_SPEC = [
    {
        "type": "function",
        "function": {
            "name": "ping",
            "description": "Synthetic ping tool. Returns the string pong.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    }
]


def _clean_error(text: str, limit: int = 120) -> str:
    return re.sub(r"\s+", " ", text)[:limit]


def _read_system_proxy() -> dict:
    if os.name != "nt":
        return {"supported": False}
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
        ) as k:
            enable, _ = winreg.QueryValueEx(k, "ProxyEnable")
            server = ""
            try:
                server, _ = winreg.QueryValueEx(k, "ProxyServer")
            except OSError:
                pass
            return {"supported": True, "enabled": bool(enable), "server": str(server)}
    except OSError:
        return {"supported": True, "enabled": False, "server": ""}


class UserAccess:
    """Ordinary-user controller for model choice, key, cap, test and chat."""

    authorization = AUTH
    round_id = ROUND

    def __init__(
        self, home: Path | None = None, *, transport=None, caps: dict | None = None,
        ttl: int = 1800, diag=None,
    ):
        if home is None:
            home = Path(
                os.environ.get(
                    "MFG_R13_HOME",
                    str(Path.home() / ".omega-manufacturing" / ROUND),
                )
            )
        self.home = Path(home)
        self.ledger = Ledger(self.home, caps=self.authorization if caps is None else caps, round_id=self.round_id)
        self.vault = KeyVault(ttl)
        self.transport = transport  # httpx.MockTransport for tests; None = real network
        self._diag = diag
        self._busy: str | None = None
        self._cancel = asyncio.Event()

    # ---- state -----------------------------------------------------------
    def engine_mode(self) -> str:
        """Persisted R13 mode; used by the HTTP guard to close engineering APIs in cloud mode."""
        return self.ledger.meta("mode", "local")

    def model(self) -> Model:
        mid = self.ledger.meta("model", "deepseek-flash")
        m = CATALOG.get(mid)
        return m if m and m.enabled else CATALOG["deepseek-flash"]

    def state(self) -> str:
        if self.ledger.sealed():
            return "SEALED"
        if self.vault.get() is None:
            return "NO_KEY"
        if self.ledger.meta("mode", "local") == "local":
            return "LOCAL_MODE"
        if self.ledger.summary()["available"] <= 0:
            return "NO_BUDGET"
        return "READY"

    def view(self) -> dict:
        m = self.model()
        s = self.ledger.summary()
        return {
            "round": self.round_id,
            "priceTable": PRICE_TABLE,
            "models": [x.view() for x in CATALOG.values()],
            "selected": {"provider": m.provider, "model": m.id},
            "mode": self.ledger.meta("mode", "local"),
            "modes": list(MODES),
            "key": self.vault.state(),
            "caps": {**self.ledger.caps(), "authorized": dict(self.authorization)},
            "cost": s,
            "proxy": self.ledger.meta("proxy", ""),
            "sealed": self.ledger.sealed(),
            "state": self.state(),
            "busy": self._busy or "",
            "requests": self.ledger.requests(12),
            "enterprise": "可选高级模式（R12 双公钥签审）保留在「企业审核（高级）」中",
        }

    # ---- settings ops ------------------------------------------------------
    def select_model(self, model_id: str) -> None:
        m = CATALOG.get(model_id)
        if m is None or not m.enabled or self.authorization.get(m.provider, 0) <= 0:
            raise ValueError("model")
        self.ledger.set_meta("model", m.id)
        self.ledger.event("select_model", m.id)

    def select_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError("mode")
        self.ledger.set_meta("mode", mode)
        self.ledger.event("select_mode", mode)

    def set_key(self, credential: str) -> None:
        if credential == "":
            self.vault.clear()
            self.ledger.event("key", "cleared")
            return
        self.vault.set(credential)
        self.ledger.event("key", "set:%d" % len(credential))

    def limit(self, provider: str, micro: int) -> None:
        if provider not in ("deepseek", "qwen") or type(micro) is not int:
            raise ValueError("limit")
        if micro < 0 or micro > self.authorization[provider]:
            raise ValueError("limit")
        if self.ledger.sealed():
            raise ValueError("sealed")
        self.ledger.set_meta("cap_" + provider, str(micro))
        self.ledger.event("limit", "%s:%d" % (provider, micro))

    def set_proxy(self, url: str) -> None:
        if url and not PROXY_RE.fullmatch(url):
            raise ValueError("proxy")
        self.ledger.set_meta("proxy", url)
        self.ledger.event("proxy", url or "direct")

    def cancel(self) -> bool:
        if self._busy:
            self._cancel.set()
            return True
        return False

    # ---- operations -------------------------------------------------------
    def _blocked(self, state: str, reason: str = "") -> dict:
        return {"state": state, "reason": reason}

    async def test(self) -> dict:
        return await self.operate("test")

    async def operate(self, kind: str) -> dict:
        if kind not in ("test", "generate", "stream", "tool"):
            raise ValueError("kind")
        if self.ledger.sealed():
            return self._blocked("SEALED")
        if self.vault.get() is None:
            return self._blocked("NO_KEY")
        mode = self.ledger.meta("mode", "local")
        if mode == "local":
            return self._blocked("LOCAL_MODE", "默认本地模式：云端调用需显式切换模式")
        if self._busy:
            return self._blocked("BUSY")
        self._busy = kind
        self._cancel.clear()
        try:
            if kind == "tool":
                return await self._tool_op()
            return await self._single_op(kind)
        finally:
            self._busy = None
            self._cancel.clear()

    def _payload(self, kind: str) -> dict:
        m = self.model()
        base = {
            "model": m.id,
            "temperature": 0,
            "thinking": {"type": "disabled"},
        }
        if kind == "tool":
            base["messages"] = json.loads(json.dumps(TOOL_PROMPT))
            base["tools"] = json.loads(json.dumps(TOOL_SPEC))
            base["max_tokens"] = 64
            return base
        task = TASKS[kind]
        base["messages"] = json.loads(json.dumps(task["messages"]))
        base["max_tokens"] = task["max_tokens"]
        if task["stream"]:
            base["stream"] = True
            base["stream_options"] = {"include_usage": True}
        return base

    def _check_bounds(self, m: Model, payload: dict) -> tuple[int, int]:
        """Return (prompt_bound, worst_micro). Raises Blocked when unbounded."""
        max_tokens = payload.get("max_tokens")
        if type(max_tokens) is not int or not 0 < max_tokens <= m.max_output:
            raise Blocked("max_tokens")
        try:
            bound = prompt_bound(payload["messages"], payload.get("tools"))
            phase = phase_for()
            worst = worst_cost(m, phase, bound, max_tokens)
        except Exception as exc:  # any pricing/serialisation fault blocks the call
            raise Blocked("cost_unbounded") from exc
        if bound + max_tokens > m.context:
            raise Blocked("context")
        if worst < 1 or worst > self.authorization.get(m.provider, 0):
            raise Blocked("cost_unbounded")
        return bound, worst

    async def _single_op(self, kind: str) -> dict:
        payload = self._payload(kind)
        return await self._request(kind, 1, payload, TASKS[kind]["stream"])

    async def _tool_op(self) -> dict:
        rounds = []
        # Round 1: expect a ping tool call.
        payload = self._payload("tool")
        r1 = await self._request("tool", 1, payload, False)
        rounds.append(self._summary(r1))
        if r1.get("state") != "SUCCESS":
            return {**r1, "rounds": rounds}
        if self._cancel.is_set():
            return {"state": "CANCELLED", "rounds": rounds, "newAfterCancel": 0}
        tcs = r1.get("tool_calls") or []
        if len(tcs) != 1 or tcs[0].get("name") != "ping":
            return {"state": "TOOL_MISMATCH", "rounds": rounds}
        try:
            args = json.loads(tcs[0].get("arguments") or "")
        except ValueError:
            return {"state": "TOOL_MISMATCH", "rounds": rounds}
        if args != {}:
            return {"state": "TOOL_MISMATCH", "rounds": rounds}
        call_id = tcs[0].get("id") or ""
        if not call_id or len(call_id) > 128:
            return {"state": "TOOL_MISMATCH", "rounds": rounds}
        # Round 2: feed the whitelisted synthetic tool result ("pong") back.
        msgs = payload["messages"] + [
            {
                "role": "assistant",
                "content": r1.get("content") or "",
                "tool_calls": [
                    {
                        "id": call_id,
                        "type": "function",
                        "function": {"name": "ping", "arguments": "{}"},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": call_id, "content": "pong"},
        ]
        payload2 = {
            "model": payload["model"],
            "temperature": 0,
            "thinking": {"type": "disabled"},
            "messages": msgs,
            "tools": payload["tools"],
            "max_tokens": 16,
        }
        if self._cancel.is_set():
            return {"state": "CANCELLED", "rounds": rounds, "newAfterCancel": 0}
        r2 = await self._request("tool", 2, payload2, False)
        rounds.append(self._summary(r2))
        if r2.get("state") != "SUCCESS":
            return {**r2, "rounds": rounds}
        content = (r2.get("content") or "").strip()
        return {
            "state": "SUCCESS",
            "kind": "tool",
            "roundCount": 2,
            "content": content[:120],
            "rounds": rounds,
            "cost_micro": sum(int(x.get("cost_micro") or 0) for x in rounds),
            "reserved_micro": sum(int(x.get("reserved_micro") or 0) for x in rounds),
            "usage": {
                k: sum(int(x.get("usage", {}).get(k, 0)) for x in rounds)
                for k in ("prompt_tokens", "completion_tokens", "total_tokens")
            },
        }

    @staticmethod
    def _summary(r: dict) -> dict:
        keys = (
            "state", "attempt", "op", "round", "reserved_micro", "cost_micro",
            "usage", "finish", "frames", "id", "seconds", "http_status", "reason",
        )
        return {k: r[k] for k in keys if k in r}

    async def _request(self, op: str, round_no: int, payload: dict, stream: bool) -> dict:
        m = self.model()
        phase = phase_for()
        try:
            bound, worst = self._check_bounds(m, payload)
        except Blocked as exc:
            return self._blocked("BLOCKED_BUDGET", str(exc))
        attempt = "a-" + secrets.token_hex(8)
        try:
            self.ledger.reserve(attempt, op, m.provider, m.id, phase, worst, round_no)
        except Blocked as exc:
            return self._blocked("BLOCKED_BUDGET", str(exc))
        except Exception as exc:
            return self._blocked("BLOCKED_STORAGE", type(exc).__name__)
        key = self.vault.get()
        if key is None:
            self.ledger.fail(attempt, "failed", "key_expired")
            return self._blocked("NO_KEY")
        started = time.monotonic()
        try:
            parsed = await self._dispatch(attempt, payload, stream, key)
        except asyncio.CancelledError:
            self.ledger.fail(attempt, "unknown", "task_cancelled")
            raise
        if parsed.get("state") != "ok":
            state = parsed.get("state", "failed")
            self.ledger.fail(attempt, state, parsed.get("detail", ""))
            out = {
                "state": "FAILED" if state in ("failed", "cancelled") else "UNKNOWN",
                "attempt": attempt,
                "op": op,
                "round": round_no,
                "reserved_micro": worst,
                "seconds": round(time.monotonic() - started, 3),
            }
            if "http_status" in parsed:
                out["http_status"] = parsed["http_status"]
            if parsed.get("reason"):
                out["reason"] = parsed["reason"]
            return out
        usage = parsed["usage"]
        cost = actual_cost(m, phase, usage)
        try:
            settle_state = self.ledger.settle(attempt, usage, cost)
        except Exception as exc:
            return {**self._blocked("LEDGER_ERROR", type(exc).__name__), "attempt": attempt}
        out = {
            "state": "SUCCESS",
            "attempt": attempt,
            "op": op,
            "round": round_no,
            "reserved_micro": worst,
            "cost_micro": cost,
            "usage": usage,
            "finish": parsed["finish"],
            "frames": parsed["frames"],
            "id": parsed["id"],
            "content": parsed["content"][:4096 if op == "conversation" else 200],
            "seconds": round(time.monotonic() - started, 3),
            "phase": phase,
            "priceTable": PRICE_TABLE,
            "overrun": settle_state == "overrun",
            "promptBound": bound,
        }
        if parsed.get("tool_calls"):
            out["tool_calls"] = parsed["tool_calls"]
        return out

    def _client_kwargs(self):
        kw = dict(
            timeout=httpx.Timeout(60.0, connect=10.0),
            verify=True,
            trust_env=False,
            follow_redirects=False,
        )
        if self.transport is not None:
            kw["transport"] = self.transport
        else:
            proxy = self.ledger.meta("proxy", "")
            if proxy:
                kw["proxy"] = proxy
        return kw

    async def _dispatch(self, attempt: str, payload: dict, stream: bool, key: bytes) -> dict:
        headers = {
            "Authorization": "Bearer " + key.decode("ascii"),
            "Accept": "text/event-stream" if stream else "application/json",
        }
        try:
            async with httpx.AsyncClient(**self._client_kwargs()) as client:
                async with client.stream("POST", CHAT_URL, json=payload, headers=headers) as res:
                    status = res.status_code
                    if status != 200:
                        body = bytearray()
                        async for chunk in res.aiter_bytes():
                            body.extend(chunk)
                            if len(body) > 2048:
                                break
                        reason = ""
                        try:
                            err = json.loads(bytes(body))
                            reason = _clean_error(str(err.get("error", err)))
                        except Exception:
                            reason = _clean_error(body.decode("utf-8", "replace"))
                        transient = status in (408, 429) or status >= 500
                        return {
                            "state": "unknown" if transient else "failed",
                            "http_status": status,
                            "reason": reason,
                        }
                    buf = bytearray()
                    async for chunk in res.aiter_bytes():
                        buf.extend(chunk)
                        if len(buf) > MAX_RESPONSE:
                            return {"state": "unknown", "detail": "response_too_large"}
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ProxyError) as exc:
            return {"state": "failed", "detail": type(exc).__name__}
        except (httpx.ReadTimeout, httpx.WriteTimeout, httpx.ReadError,
                httpx.WriteError, httpx.RemoteProtocolError, httpx.HTTPError) as exc:
            return {"state": "unknown", "detail": type(exc).__name__}
        except (ssl.SSLError, OSError) as exc:
            return {"state": "failed", "detail": type(exc).__name__}
        try:
            if stream:
                return self._parse_stream(bytes(buf), payload)
            return self._parse_json(bytes(buf), payload)
        except Exception as exc:
            return {"state": "unknown", "detail": type(exc).__name__}

    @staticmethod
    def _usage(usage: dict | None, max_tokens: int) -> dict:
        if not isinstance(usage, dict):
            raise ValueError("usage")
        p = usage.get("prompt_tokens")
        c = usage.get("completion_tokens")
        t = usage.get("total_tokens")
        if not all(type(x) is int for x in (p, c, t)) or p < 1 or c < 1 or t != p + c:
            raise ValueError("usage")
        if c > max_tokens:
            raise ValueError("usage_overrun")
        out = {"prompt_tokens": p, "completion_tokens": c, "total_tokens": t}
        for k in ("prompt_cache_hit_tokens", "prompt_cache_miss_tokens"):
            if type(usage.get(k)) is int and usage.get(k) >= 0:
                out[k] = usage[k]
        if "prompt_cache_hit_tokens" in out and "prompt_cache_miss_tokens" not in out:
            miss = p - out["prompt_cache_hit_tokens"]
            if miss >= 0:
                out["prompt_cache_miss_tokens"] = miss
        if "prompt_cache_miss_tokens" in out and "prompt_cache_hit_tokens" not in out:
            hit = p - out["prompt_cache_miss_tokens"]
            if hit >= 0:
                out["prompt_cache_hit_tokens"] = hit
        return out

    def _parse_json(self, raw: bytes, payload: dict) -> dict:
        data = json.loads(raw)
        if data.get("model") != payload["model"]:
            raise ValueError("model")
        choices = data.get("choices") or []
        if len(choices) != 1:
            raise ValueError("choices")
        choice = choices[0]
        msg = choice.get("message") or {}
        finish = choice.get("finish_reason")
        usage = self._usage(data.get("usage"), payload["max_tokens"])
        tool_calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            tool_calls.append(
                {
                    "id": tc.get("id") or "",
                    "name": fn.get("name") or "",
                    "arguments": fn.get("arguments") or "",
                }
            )
        rid = str(data.get("id") or "")
        if not rid:
            raise ValueError("id")
        return {
            "state": "ok",
            "content": msg.get("content") or "",
            "finish": finish or "",
            "tool_calls": tool_calls,
            "usage": usage,
            "frames": 1,
            "id": hashlib.sha256(rid.encode()).hexdigest()[:12],
        }

    def _parse_stream(self, raw: bytes, payload: dict) -> dict:
        lines = [ln[5:].strip() for ln in raw.decode("utf-8").splitlines() if ln.startswith("data:")]
        if not lines or lines[-1] != "[DONE]":
            raise ValueError("done")
        events = [json.loads(x) for x in lines[:-1]]
        if not events:
            raise ValueError("events")
        rid = None
        content = ""
        finish = None
        usage = None
        frames = 0
        for e in events:
            if e.get("id") is not None or e.get("model") is not None or rid is None:
                if rid is None:
                    rid = e.get("id")
                if e.get("id") not in (None, rid) or e.get("model") not in (None, payload["model"]):
                    raise ValueError("identity")
            choices = e.get("choices") or []
            if choices:
                if len(choices) != 1:
                    raise ValueError("choices")
                c = choices[0]
                delta = c.get("delta") or {}
                content += delta.get("content") or ""
                if c.get("finish_reason"):
                    if finish is not None:
                        raise ValueError("finish")
                    finish = c["finish_reason"]
                frames += 1
            if e.get("usage"):
                usage = e["usage"]
        if not rid or finish != "stop" or usage is None:
            raise ValueError("incomplete")
        return {
            "state": "ok",
            "content": content,
            "finish": finish,
            "tool_calls": [],
            "usage": self._usage(usage, payload["max_tokens"]),
            "frames": frames,
            "id": hashlib.sha256(str(rid).encode()).hexdigest()[:12],
        }

    # ---- diagnostics (free: DNS/TCP/TLS + optional key auth check) ---------
    async def diag(self) -> dict:
        if self._diag is not None:
            return await self._diag(self)
        out = {"time": int(time.time()), "host": "api.deepseek.com", "direct": {}, "advice": ""}
        env_names = sorted(
            k for k in os.environ
            if k.upper() in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY") and os.environ.get(k)
        )
        out["envProxyVars"] = env_names
        out["systemProxy"] = _read_system_proxy()
        out["appProxy"] = self.ledger.meta("proxy", "")
        out["clientTransport"] = ("explicit proxy " + out["appProxy"]) if out["appProxy"] else "direct (ignores environment/system proxy)"
        out["direct"] = await asyncio.to_thread(self._probe_host, "api.deepseek.com", 443)
        if out["appProxy"]:
            try:
                hostport = out["appProxy"].split("://", 1)[1]
                host, _, port = hostport.partition(":")
                out["viaProxy"] = await asyncio.to_thread(self._probe_host, host, int(port or 80))
            except Exception as exc:
                out["viaProxy"] = {"ok": False, "error": type(exc).__name__}
        if self.vault.get() is not None:
            out["auth"] = await self._probe_models()
        out["advice"] = self._advice(out)
        return out

    @staticmethod
    def _probe_host(host: str, port: int) -> dict:
        result = {"host": host, "port": port, "ok": False}
        t0 = time.monotonic()
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            result["dnsMs"] = round((time.monotonic() - t0) * 1000)
        except OSError as exc:
            result["error"] = "dns:" + type(exc).__name__
            return result
        t1 = time.monotonic()
        try:
            sock = socket.create_connection((host, port), timeout=8)
        except OSError as exc:
            result["error"] = "tcp:" + type(exc).__name__
            return result
        result["tcpMs"] = round((time.monotonic() - t1) * 1000)
        if port == 443:
            t2 = time.monotonic()
            try:
                ctx = ssl.create_default_context()
                with ctx.wrap_socket(sock, server_hostname=host):
                    result["tlsMs"] = round((time.monotonic() - t2) * 1000)
            except (ssl.SSLError, OSError) as exc:
                try:
                    sock.close()
                except OSError:
                    pass
                result["error"] = "tls:" + type(exc).__name__
                return result
        else:
            sock.close()
        result["ok"] = True
        return result

    async def _probe_models(self) -> dict:
        key = self.vault.get()
        if key is None:
            return {"ok": False, "error": "no_key"}
        t0 = time.monotonic()
        try:
            async with httpx.AsyncClient(**self._client_kwargs()) as client:
                res = await client.get(
                    MODELS_URL,
                    headers={"Authorization": "Bearer " + key.decode("ascii")},
                )
            out = {"ok": res.status_code == 200, "status": res.status_code,
                   "ms": round((time.monotonic() - t0) * 1000)}
            if res.status_code == 200:
                data = res.json().get("data") or []
                out["models"] = [m.get("id") for m in data if isinstance(m, dict)]
            else:
                out["reason"] = _clean_error(res.text)
            return out
        except Exception as exc:
            return {"ok": False, "error": type(exc).__name__}

    @staticmethod
    def _advice(out: dict) -> str:
        direct = out.get("direct") or {}
        if direct.get("ok"):
            return "直连官方接口可用，无需代理。"
        if (out.get("viaProxy") or {}).get("ok"):
            return "直连失败但本地代理可用：可在设置中填写显式代理地址。"
        sysp = out.get("systemProxy") or {}
        if sysp.get("enabled"):
            return "直连不可用；检测到系统代理 " + str(sysp.get("server")) + "，可尝试在高级设置中显式填写该代理。"
        return "无法连接官方接口：请检查网络、DNS 或防火墙。"


def _unique_pairs(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate")
    return dict(pairs)


def register(app, access: UserAccess | None = None):
    """Mount the ordinary-user mode endpoints under /api/r9/user."""
    access = access or UserAccess()
    app.state.access13 = access

    def allowed_get(request: Request) -> bool:
        return request.headers.get("origin") in (None, ORIGIN) and request.headers.get("host") == ORIGIN[7:]

    @app.get("/api/r9/user")
    async def user_view(request: Request):
        if not allowed_get(request):
            return JSONResponse({}, 403)
        return JSONResponse(access.view(), headers={"Cache-Control": "no-store"})

    @app.post("/api/r9/user")
    async def user_change(request: Request):
        if (
            request.headers.get("origin") != ORIGIN
            or request.headers.get("x-mfg") != "local"
            or request.headers.get("content-type", "").split(";")[0].strip() != "application/json"
        ):
            return JSONResponse({}, 403)
        raw = await request.body()
        if len(raw) > MAX_BODY:
            return JSONResponse({}, 413)
        try:
            data = json.loads(raw, object_pairs_hook=_unique_pairs)
            op = data.pop("op")
        except (ValueError, TypeError, KeyError):
            return JSONResponse({"state": "INVALID"}, 400)
        try:
            result: dict = {}
            if op == "select" and set(data) == {"model"}:
                access.select_model(data["model"])
            elif op == "mode" and set(data) == {"mode"}:
                access.select_mode(data["mode"])
            elif op == "key" and set(data) == {"credential"}:
                access.set_key(data["credential"])
            elif op == "limit" and set(data) == {"provider", "micro"}:
                access.limit(data["provider"], data["micro"])
            elif op == "proxy" and set(data) == {"url"}:
                access.set_proxy(data["url"])
            elif op == "cancel" and not data:
                result = {"cancelled": access.cancel()}
            elif op == "diag" and not data:
                result = {"diag": await access.diag()}
            elif op in ("test", "generate", "stream", "tool") and not data:
                result = {"result": await access.operate(op)}
            else:
                raise ValueError("op")
        except ValueError as exc:
            if str(exc) == "sealed":
                return JSONResponse({**access.view(), "state": "SEALED"}, 409)
            return JSONResponse({"state": "INVALID"}, 400)
        return JSONResponse(
            {**access.view(), **result}, headers={"Cache-Control": "no-store"}
        )