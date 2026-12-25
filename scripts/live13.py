"""R13 real DeepSeek verification (synthetic tasks only, <= 1 CNY this round).

Usage:
  .venv/Scripts/python.exe -B scripts/live13.py [--seal]

The API key is read from a local user file outside the repository and never
printed.  The R13 ledger at ~/.omega-manufacturing/MFG-V02-R13 is authoritative.
"""

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from integration import access13  # noqa: E402
from integration.access13 import AUTH, PRICE_TABLE, ROUND, UserAccess  # noqa: E402


def sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-file", type=Path,
                    default=Path.home() / ".omega-manufacturing-secrets" / "deepseek.key")
    ap.add_argument("--home", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=ROOT / "evidence" / "r13")
    ap.add_argument("--seal", action="store_true")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    key = args.key_file.read_text(encoding="ascii").strip()
    if not key:
        print("no key file", file=sys.stderr)
        return 2
    access = UserAccess(args.home) if args.home else UserAccess()
    if access.ledger.sealed():
        print("ledger already sealed", file=sys.stderr)
        return 3

    access.select_model("deepseek-flash")
    access.select_mode("cloud")  # explicit operator switch for this verification run
    access.set_key(key)

    started = time.time()
    results = {}
    for op in ("test", "generate", "stream", "tool"):
        result = await access.operate(op)
        results[op] = result
        print(op, result.get("state"), {k: result.get(k) for k in ("cost_micro", "reserved_micro", "roundCount", "frames")}, flush=True)
        if result.get("state") != "SUCCESS":
            break

    ok = all(results.get(k, {}).get("state") == "SUCCESS" for k in ("test", "generate", "stream", "tool"))
    if ok:
        ok = (
            results["stream"].get("frames", 0) >= 2
            and results["stream"].get("finish") == "stop"
            and results["tool"].get("roundCount") == 2
            and "DONE" in results["tool"].get("content", "")
            and all(0 < results[k]["cost_micro"] <= results[k]["reserved_micro"] for k in ("test", "generate", "stream"))
            and results["tool"]["cost_micro"] == sum(r["cost_micro"] for r in results["tool"]["rounds"])
        )

    diag = await access.diag()
    ledger_after = access.ledger.summary()
    requests_rows = access.ledger.requests(50)
    conn_rows = [
        {"attempt": r["attempt"], "op": r["op"], "round": r["round"], "model": r["model"],
         "phase": r["phase"], "state": r["state"], "reserved_micro": r["reserved_micro"],
         "settled_micro": r["settled_micro"], "prompt_tokens": r["prompt_tokens"],
         "completion_tokens": r["completion_tokens"], "hit_tokens": r["hit_tokens"],
         "miss_tokens": r["miss_tokens"], "ts": int(r["ts"])}
        for r in requests_rows
    ]

    live = {
        "round": ROUND,
        "priceTable": PRICE_TABLE,
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "provider": "deepseek",
        "endpoint": access13.CHAT_URL,
        "model": access.model().id,
        "tasks": "server-defined synthetic only",
        "keySource": "local user file outside repository (value never logged)",
        "results": results,
        "checks": {
            "allFourSuccess": ok,
            "streamFrames": results.get("stream", {}).get("frames"),
            "toolRounds": results.get("tool", {}).get("roundCount"),
            "totalSettledMicro": ledger_after["settled"],
            "totalReservedOpen": ledger_after["reserved"],
            "authorizationMicro": AUTH["deepseek"],
            "withinAuthorization": ledger_after["settled"] + ledger_after["reserved"] <= AUTH["deepseek"],
            "allRowsSettled": all(r["state"] == "settled" for r in conn_rows) if conn_rows else False,
        },
        "diag": diag,
        "seconds": round(time.time() - started, 2),
    }
    text = json.dumps(live, ensure_ascii=False, indent=2)
    assert key not in text
    (args.out / "live.json").write_text(text + "\n", encoding="utf8")

    def billing():
        s = access.ledger.summary()
        return {
            "round": ROUND,
            "priceTable": PRICE_TABLE,
            "unit": "micro CNY",
            "authorization": {"deepseek": AUTH["deepseek"], "qwen": AUTH["qwen"], "total": AUTH["deepseek"] + AUTH["qwen"]},
            "caps": access.ledger.caps(),
            "settled": s["settled"],
            "reserved": s["reserved"],
            "available": s["available"],
            "sealed": s["sealed"],
            "byProvider": s["byProvider"],
            "requests": conn_rows,
            "eventsHead": access.ledger.meta("events_head", ""),
            "ledgerFile": str(access.ledger.db),
            "ledgerSha256": sha_file(access.ledger.db),
            "seal": "sealed at delivery" if s["sealed"] else "open during verification",
        }

    billing_doc = billing()
    (args.out / "billing.json").write_text(json.dumps(billing_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf8")

    if args.seal and ok:
        access.ledger.seal()
        billing_doc = billing()
        billing_doc["seal"] = "sealed after R13 verification (no further spend without new authorization)"
        (args.out / "billing.json").write_text(json.dumps(billing_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf8")

    print(json.dumps(live["checks"], ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))