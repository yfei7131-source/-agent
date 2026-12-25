"""Bounded subprocess. Only internal operations, no user paths."""

import base64
import json
import sys

from .files import inspect
from .reports import export
from .review import review


def main():
    op, p = json.loads(sys.stdin.buffer.read())
    if op == "export":
        sys.stdout.buffer.write(export(*p))
        return
    if op == "parse5":
        from integration.native import parse

        result = parse(base64.b64decode(p, validate=True))
    elif op == "review":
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
