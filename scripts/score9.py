"""Score a sealed internal sample once per frozen planner, including every field."""

import hashlib
import json
import sys
import time
import tracemalloc
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from integration.planner import interpret


def score(fn):
    raw = (root / "samples/r9/internal.json").read_bytes()
    spec = json.loads((root / "evidence/r9/protocol.json").read_bytes())
    assert hashlib.sha256(raw).hexdigest() == spec["sha256"]
    items = json.loads(raw)
    failures = []
    tracemalloc.start()
    t = time.perf_counter()
    for i, row in enumerate(items):
        result = fn(row["input"])
        errors = [
            k for k in row if k not in ("input", "group") and row[k] != result.get(k)
        ]
        if errors:
            failures.append([i, errors])
    elapsed = time.perf_counter() - t
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    return {
        "n": len(items),
        "exact": len(items) - len(failures),
        "failures": failures,
        "seconds": elapsed,
        "python_peak": peak,
        "independent": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(interpret)))
