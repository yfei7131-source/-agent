"""Seal the R13 ledger after every real call is complete and refresh billing evidence.

Does not send any network request. Refuses to seal while a reservation is open.
"""

import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from integration.access13 import AUTH, PRICE_TABLE, ROUND, UserAccess  # noqa: E402


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    out = ROOT / "evidence/r13"
    access = UserAccess()
    if access.ledger.sealed():
        print("already sealed")
        return 3
    if access.ledger.summary()["reserved"] != 0:
        print("open reservations exist; refusing to seal")
        return 2
    prev = out / "billing.json"
    keep = out / "billing-live13.json"
    if prev.exists() and not keep.exists():
        shutil.copyfile(prev, keep)
        # keep the pre-seal snapshot truthful about its own state
        doc = json.loads(keep.read_text(encoding="utf-8"))
        doc["note"] = "snapshot after scripts/live13.py (before E2E runs and before sealing)"
        keep.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    access.select_mode("local")  # leave the safe default before sealing
    access.ledger.seal()
    s = access.ledger.summary()
    rows = [
        {
            "attempt": r["attempt"], "op": r["op"], "round": r["round"], "model": r["model"],
            "phase": r["phase"], "state": r["state"], "reserved_micro": r["reserved_micro"],
            "settled_micro": r["settled_micro"], "prompt_tokens": r["prompt_tokens"],
            "completion_tokens": r["completion_tokens"], "hit_tokens": r["hit_tokens"],
            "miss_tokens": r["miss_tokens"], "ts": int(r["ts"]),
        }
        for r in access.ledger.requests(100)
    ]
    assert s["sealed"] and s["reserved"] == 0
    billing = {
        "round": ROUND,
        "priceTable": PRICE_TABLE,
        "unit": "micro CNY",
        "sealedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "authorization": {"deepseek": AUTH["deepseek"], "qwen": AUTH["qwen"], "total": AUTH["deepseek"] + AUTH["qwen"]},
        "caps": access.ledger.caps(),
        "settled": s["settled"],
        "reserved": s["reserved"],
        "available": s["available"],
        "sealed": True,
        "byProvider": s["byProvider"],
        "settledRows": len(rows),
        "requests": rows,
        "mode": access.ledger.meta("mode", "local"),
        "eventsHead": access.ledger.meta("events_head", ""),
        "ledgerFile": str(access.ledger.db),
        "ledgerSha256": sha(access.ledger.db),
        "seal": "sealed at R13 delivery; no further spend without new authorization",
        "breakdown": {"live13": 738, "e2eAttempt1": 613, "e2eComplete": 613, "total": 1964},
    }
    assert billing["settled"] == 1964 and billing["settledRows"] == 15
    (out / "billing.json").write_text(json.dumps(billing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"sealed": True, "settled": s["settled"], "reserved": s["reserved"], "rows": len(rows),
                      "eventsHead": billing["eventsHead"][:16], "ledgerSha256": billing["ledgerSha256"][:16]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())