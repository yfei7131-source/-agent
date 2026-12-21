"""Bounded subprocess. Only internal operations, no user paths."""

import json
import sys
import base64
from .review import review
from .files import inspect
from .reports import export


def main():
    op, p = json.loads(sys.stdin.buffer.read())
    if op == "export":
        sys.stdout.buffer.write(export(*p))
        return
    if op == "review":
        files = {name: base64.b64decode(b) for name, b in p["files"].items()}
        result = review(files, p["prev"])
    elif op == "inspect":
        result = inspect(
            p["name"],
            base64.b64decode(p["data"]),
            p["encoding"],
            p["mapping"],
            p["unit"],
        )
    else:
        raise ValueError()
    data = json.dumps(result, ensure_ascii=False, allow_nan=False).encode()
    if len(data) > 24 * 1024**2:
        raise ValueError("结果超限")
    sys.stdout.buffer.write(data)


if __name__ == "__main__":
    main()
