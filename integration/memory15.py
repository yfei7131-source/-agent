"""Project-bound troubleshooting events. Advice is never an engineering criterion."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from integration.session import ROOT, catalog_for
from integration.queue import withdrawals


def signature(row):
    return tuple(
        json.dumps(row.get(k), sort_keys=True, ensure_ascii=False)
        for k in (
            "domain",
            "id",
            "version",
            "basis",
            "limit",
            "unit",
            "locator",
            "object",
        )
    )


def history(current, prior):
    rows = []
    peers = [
        x
        for x in prior
        if current["project"] == x["project"] and current["meta"][::2] == x["meta"][::2]
    ]
    for row in current["rows"]:
        earlier = [
            next((s for s in x["rows"] if signature(s) == signature(row)), None)
            for x in peers
        ]
        old = [
            e["status"] if e and not e.get("invalidated") else "UNKNOWN"
            for e in earlier
        ]
        state = row["status"]
        if row.get("invalidated") or state not in {"PASS", "FAIL"}:
            tag = "缺证"
        elif not old or old[0] not in {"PASS", "FAIL"}:
            tag = "新增" if state == "FAIL" else "无可比证据"
        elif state == "FAIL":
            tag = (
                "延续" if old[0] == "FAIL" else "复发" if "FAIL" in old[1:] else "新增"
            )
        else:
            tag = "候选关闭" if old[0] == "FAIL" else "保留"
        rows.append(
            dict(id=row["id"], current=state, old=old[:6], tag=tag, closed=False)
        )
    return {
        "items": rows,
        "counts": Counter(r["tag"] for r in rows),
        "closed": 0,
        "release": False,
    }


def cards(p, revoked=()):
    catalog = catalog_for(p)
    denied = set(revoked) | withdrawals(
        catalog or type("Project", (), {"project": p})()
    )
    raw = (ROOT / "samples/r15/knowledge.json").read_bytes().replace(b"\r\n", b"\n")
    if (
        hashlib.sha256(raw).hexdigest()
        != "e776dc449015bd459f5316cacc04effe46a9fdfc644604c3da49ac4f26a8f791"
    ):
        raise ValueError("knowledge changed")
    return [
        x for x in json.loads(raw) if x["id"] not in denied and x["approved"] is False
    ]


def replay(log):
    index = {}
    for e in reversed(log):
        if e["action"] == "record":
            index[e["id"]] = {**e, "active": False}
        elif e["target"] in index:
            index[e["target"]]["active"] = e["action"] == "approve"
    return list(index.values())[::-1]


def suggest(current, log):
    keys = {
        signature(row): row for row in current["rows"] if not row.get("invalidated")
    }
    return [
        dict(x, role="建议，须重新核对", effective=False)
        for x in replay(log)
        if x["active"]
        and x["project"] == current["project"]
        and x["board"] == current["meta"][::2]
        and tuple(x["scope"]) in keys
        and x["status"] == keys[tuple(x["scope"])]["status"]
    ]


def protect(text):
    if (
        not text
        or len(text) > 320
        or re.search(r"(?i)sk-[a-z0-9_-]{6,}|bearer\s|密码[:：]|[\x00-\x08]", text)
    ):
        raise ValueError("private")
    return text
