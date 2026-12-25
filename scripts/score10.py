"""Read the pinned governance challenge only from a local file."""

import hashlib
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integration.planner import interpret


def score(path):
    data = path.read_bytes()
    if (
        hashlib.sha256(data).hexdigest()
        != "04c0cfec530e3bafca69b523f1094557c0b8a77f7de85c95b3b53d7e1837c7a8"
    ):
        raise ValueError("challenge")
    old = {
        x["input"] for x in json.loads(Path("samples/r9/internal.json").read_bytes())
    }
    rows = []
    tic = time.monotonic()
    for i, (kind, text, goals, action, params, role, missing) in enumerate(
        json.loads(data)
    ):
        p = interpret(text)
        ok = (
            p["goals"] == goals
            and p["action"] == action
            and p["params"] == (params or {})
            and p["missing"] == ([missing] if missing else [])
            and not p["release"]
        )
        if role:
            ok = ok and [x["role"] for x in p["bindings"]] == [role]
        rows.append([i, kind, ok, text not in old])
    return {
        "rows": rows,
        "passed": sum(r[2] for r in rows),
        "unique": [sum(r[2] and r[3] for r in rows), sum(r[3] for r in rows)],
        "seconds": time.monotonic() - tic,
        "strict": interpret("残氧小于100ppm"),
    }


if __name__ == "__main__":
    out = score(Path(sys.argv[1]))
    Path(sys.argv[2]).write_text(
        json.dumps(out, ensure_ascii=False) + "\n", encoding="utf8", newline="\n"
    )
    print(out["passed"], out["unique"], out["strict"]["bindings"])
