"""Separate design observations, pending references and human corrections."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from integration.npi11 import RISKS
from integration.queue import withdrawals

ROOT = Path(__file__).resolve().parents[1]


def pinned(path, expected):
    data = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("review index drift")
    return json.loads(data)


def design(result):
    if result["meta"][::2] != ["Sofle", "v1"]:
        return None
    records = pinned(
        "evidence/r12/net.json",
        "7771f23a41b5f737befe94e18309216fbaeb42ffa0a275a9c769ad1db1285e74",
    )
    for entry in records.values():
        if (
            entry["revision"] == result["meta"][1]
            and entry["sha256"] == result["sha256"]
        ):
            return {k: v for k, v in entry.items() if k != "objects"}
    raise ValueError("wrong board digest")


def reading(result, catalog):
    """Suggested reading only. Never put it in effective, solver inputs or exports."""
    if not result.get("review_ledger"):
        return []
    try:
        cards = pinned(
            "samples/r12/public.json",
            "e8496f13e84da504a9b07a0abaec2f331895438a52de53c3069c97b89787c77c",
        )["cards"]
        if catalog is not None and catalog.project != result["project"]:
            return []
        denied = withdrawals(catalog or SimpleNamespace(project=result["project"]))
        rules = {r["rule"] for r in result["rows"] if not r.get("invalidated")}
        return [
            x
            for x in cards
            if x["id"] not in denied and x["rule"] in rules and x["approved"] is False
        ]
    except (AttributeError, KeyError, ValueError, TypeError, OSError):
        return []


def recheck(current, previous):
    """Carry a note reference only for the same check. No free text or approval propagation."""
    if (
        not previous
        or previous["project"] != current["project"]
        or previous["meta"][::2] != current["meta"][::2]
    ):
        return
    old = design(previous)
    now = design(current)
    if not old or not now:
        return
    by_id = {x["id"]: x for x in previous["rows"]}
    state = "同版重查" if now["revision"] == old["revision"] else "改版待复核"
    for row in current["rows"]:
        before = by_id.get(row["id"])
        if (
            not before
            or not before.get("review")
            or any(
                row.get(k) != before.get(k)
                for k in ("domain", "object", "rule", "unit", "version", "scope_key")
            )
        ):
            continue
        changed = before["locator"] != row["locator"]
        owner, method = RISKS[row["domain"]][1:3]
        row["followup"] = {
            "source": old["revision"],
            "target": now["revision"],
            "prior": before["status"],
            "status": "位置变化，需重绑" if changed else state,
            "owner": owner,
            "method": method,
            "comparable": not changed
            and row["ecn"] != "不可比"
            and not before.get("invalidated"),
            "approved": False,
            "release": False,
        }
        row["fix"] += (
            f" · {row['followup']['status']}（{old['revision'][:10]} → {now['revision'][:10]}），{owner}核对{method}，签审待补"
        )
