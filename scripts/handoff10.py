"""Run on one isolated shared test directory, sequentially Win create, WSL continue, Win check."""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integration.billing import BLOCK, Book


def handoff(path, phase):
    if path.name != "test-handoff-r10":
        raise ValueError("fixture directory")
    b = Book.open_fixture(path) if phase == "create" else Book(path)
    if b.live:
        raise ValueError("fixture only")
    if phase == "create":
        b.lower("all", 10_000_000)
        b.reserve(
            "win", "deepseek", 9_999_999, "virtual account", int(time.time()) + 45
        )
    elif phase == "continue":
        assert b.summary()["all"]["available"] == 1
        b.reserve("linux", "qwen", 1, "virtual account 2", int(time.time()) + 45)
    elif phase == "check":
        try:
            b.reserve("late", "qwen", 1, "virtual account 3", int(time.time()) + 45)
        except BLOCK:
            pass
        else:
            raise AssertionError()
        assert b.summary()["all"]["pending"] == 10_000_000
        b.seal()
    else:
        raise ValueError("phase")
    print(
        json.dumps(
            {
                "platform": sys.platform,
                "phase": phase,
                "isolated": True,
                "cost": b.summary(),
            }
        )
    )


if __name__ == "__main__":
    handoff(Path(sys.argv[1]), sys.argv[2])
