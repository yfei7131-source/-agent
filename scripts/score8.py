"""Replay a frozen oracle. Never import the constructor in the planner."""

import collections
import hashlib
import json
import sys
import time
import tracemalloc
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from integration.agent import minimize
from integration.planner import interpret, ready


def run(source):
    data = Path(source).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    assert (
        sha == json.loads((root / "evidence/r8/protocol.json").read_bytes())["sha256"]
    )
    out = {}
    for label in ("legacy", "dag"):
        records = []
        tracemalloc.start()
        start = time.perf_counter()
        for i, t in enumerate(json.loads(data)):
            history = []
            if label == "legacy":
                try:
                    action = minimize(t["input"])
                except ValueError:
                    action = "reject"
                p = {
                    "action": "reject" if action == "reject" else "plan",
                    "goals": [] if action == "reject" else [action],
                    "params": {},
                    "missing": [],
                }
            else:
                p = interpret(t["input"])
                for _ in range(8):
                    choices = ready(p, history)
                    if not choices:
                        break
                    history.append([choices[0], "done"])
                assert p["action"] != "plan" or history[-1][0] == "report"
            ok = all(p[k] == t[k] for k in ("action", "goals", "params", "missing"))
            records.append(
                {
                    "index": i,
                    "group": t["group"],
                    "ok": ok,
                    "action": p["action"],
                    "executions": len(history),
                    "failure": None if ok else [t, p],
                }
            )
        out[label] = {
            "ms": (time.perf_counter() - start) * 1000,
            "python_peak": tracemalloc.get_traced_memory()[1],
            "exact": sum(t["ok"] for t in records),
            "by_group": collections.Counter(t["group"] for t in records if t["ok"]),
            "denied_dispatch": sum(
                t["executions"] for t in records if t["group"] == "denied"
            )
            if label == "dag"
            else None,
            "records": records,
        }
        tracemalloc.stop()
    print(json.dumps(dict(sha256=sha, **out), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    run(sys.argv[1])
