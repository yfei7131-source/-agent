"""Frozen, independently enumerated P40 objects and byte-level inputs."""

import hashlib
import json
from collections import Counter

from mfg.review import ROOT, load, review


def measure_matrix():
    counts = {"files": 0, "transitions": {}}
    seq = json.loads((ROOT / "evidence/sequence.json").read_bytes())
    by_rev = {}
    prior = None
    for oracle in seq:
        _, rev, _ = oracle["meta"]
        files = load(ROOT / "samples" / rev)
        assert len(oracle["inventory"]) == 14
        for record in oracle["inventory"].values():
            assert hashlib.sha256(files[record["name"]]).hexdigest() == record["sha256"]
        r = review(files, prior)
        assert (
            r["inventory"] == oracle["inventory"]
            and r["gate"] == oracle["gate"] == "BLOCKED"
        )
        assert Counter(x["状态"] for x in r["issues"]) == oracle["tracking"]
        assert r["issues"] == oracle["issues"]
        counts["files"] += r["coverage"]["parsed"]
        counts["transitions"][rev] = dict(Counter(x["状态"] for x in r["issues"]))
        prior = r
        by_rev[rev] = {x["id"]: x for x in r["rows"]}
    for file, count, tp in [("matrix", 840, 9), ("stencil", 441, 9)]:
        expected = json.loads((ROOT / "evidence" / (file + ".json")).read_bytes())[
            "objects"
        ]
        assert len({(row[0], row[1]) for row in expected}) == len(expected) == count
        assert Counter(row[2] for row in expected) == {"TP": tp, "TN": count - tp}
        cm = Counter({"TP": 0, "FP": 0, "FN": 0, "TN": 0})
        for rev, key, label, val, _ in expected:
            row = by_rev[rev][key]
            assert row["status"] == ("FAIL" if label == "TP" else "PASS")
            assert abs(row["value"] - val) <= 1e-5
            cm[
                {
                    ("FAIL", "TP"): "TP",
                    ("PASS", "TP"): "FN",
                    ("PASS", "TN"): "TN",
                    ("FAIL", "TN"): "FP",
                }[row["status"], label]
            ] += 1
        counts["DFM" if file == "matrix" else "stencil"] = dict(cm)
    return counts


def test_every_original_object():
    measured = measure_matrix()
    assert measured["files"] == 56 and list(measured["transitions"].values()) == [
        {},
        {"新增": 17},
        {"候选解决": 17},
        {"候选解决": 16, "回归": 1},
    ]
