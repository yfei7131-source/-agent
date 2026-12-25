import csv
import io
import json
import itertools
import time
from collections import Counter
import pytest
import psutil
from openpyxl import load_workbook
from docx import Document
from mfg.review import ROOT, review, load, compare, DFM
from mfg.reports import export
from mfg.geometry import matrix, register

GOLD = json.loads((ROOT / "samples/gold.json").read_text())


def peak_rss():
    import sys

    if sys.platform == "win32":
        return psutil.Process().memory_info().peak_wset
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def sample(v="A"):
    return load(ROOT / "samples" / v)


def change(f, action):
    m = json.loads(f["project.json"])
    action(m)
    f["project.json"] = json.dumps(m).encode()
    return f


def find(r, k):
    return next(row for row in r["rows"] if row["id"] == k)


def universe():
    # Hand-registered layers and nets. No engine call or file-derived object set.
    holes = "H1.1 H2.1 H3.1 H4.1".split()
    F = "R1.1 R1.2 R2.1 R2.2 U1.1 D1.1 F1.1".split()
    B = "C1.1 C1.2 C2.1 C2.2 C3.1 C3.2".split()
    lines = "T1 T2 T3 T4".split()
    vcc = "T2 R1.2 R2.2 C1.2 C2.2 C3.2".split()

    def pairs(xs):
        return ["+".join(sorted(p)) for p in itertools.combinations(xs, 2)]

    def diff(xs):
        return [a for a in pairs(xs) if sum(k in vcc for k in a.split("+")) == 1]

    masks = (
        pairs(F + holes)[:-6]
        + pairs(B + holes)[:-6]
        + [s + a for a in pairs(holes) for s in "FB"]
    )
    return dict(
        width=lines,
        spacing=diff(F + lines + holes) + diff(B + holes),
        edge=F + B + lines + holes,
        drill=holes,
        ring=holes,
        mask=masks,
        assembly=pairs(["R1", "R2", "U1"]) + pairs(["C1", "C2", "C3"]),
        fid=["+".join(sorted(["F1", b])) for b in F + lines + holes if b != "F1.1"],
    )


def test_four(tmp_path):
    prev = None
    stats = []
    details = []
    perf = []
    for v in "ABCD":
        start = time.perf_counter()
        r = review(sample(v), prev)
        for kind in ("xlsx", "docx", "csv", "md"):
            data = export(r, kind)
            if kind == "xlsx":
                wb = load_workbook(io.BytesIO(data))
                assert (
                    wb.sheetnames == ["评审", *r["tables"]]
                    and wb["评审"]["B2"].data_type == "f"
                )
                for name, lines in r["tables"].items():
                    ws = wb[name]
                    assert ws.max_row == len(lines) + 1 and ws.auto_filter.ref
                assert all("BLOCKED" in x[1] for x in list(wb["准入建议"].values)[1:])
                assert {i["ID"] for i in r["issues"]} <= set(
                    x[0] for x in wb["问题追踪"].values
                )
            if kind == "docx":
                doc = Document(io.BytesIO(data))
                text = (
                    "\n".join(p.text for p in doc.paragraphs)
                    + "\n"
                    + "\n".join(
                        c.text for t in doc.tables for row in t.rows for c in row.cells
                    )
                )
                assert all(name in text for name in r["tables"])
                assert all(i["ID"] in text for i in r["issues"])
                assert "BLOCKED" in text
            if kind == "csv":
                assert len(
                    list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
                ) == 1 + len(r["rows"])
            if kind == "md":
                assert all("## " + k in data.decode("utf8") for k in r["tables"])
        perf.append(
            dict(
                revision=v,
                seconds=time.perf_counter() - start,
                peak_process_bytes=peak_rss(),
            )
        )
        assert r["coverage"]["parsed"] == 14 and r["gate"] == "BLOCKED"
        assert len(r["rows"]) == len(set(x["id"] for x in r["rows"]))
        for rule, ids in universe().items():
            expected = {x for x in GOLD.get(v, {}) if x.startswith(rule + "/")}
            actual = [x for x in r["rows"] if x["rule"] == rule]
            assert set(ids) == {x["object"] for x in actual}, (
                rule,
                set(ids) ^ {x["object"] for x in actual},
            )
            c = Counter()
            for x in actual:
                fail = x["id"] in expected
                label = {
                    "FAIL": "TP" if fail else "FP",
                    "PASS": "FN" if fail else "TN",
                    "UNKNOWN": "unknown",
                    "N/A": "skipped",
                    "BLOCKED": "unknown",
                }[x["status"]]
                c[label] += 1
                details.append(
                    [
                        v,
                        x["id"],
                        label,
                        x["value"],
                        GOLD.get(v, {}).get(x["id"], ">= " + str(GOLD["limits"][rule])),
                    ]
                )
                if fail:
                    assert abs(x["value"] - GOLD[v][x["id"]]) <= 1e-5
            stats.append(
                dict(
                    revision=v,
                    rule=rule,
                    total=len(actual),
                    **{k: c[k] for k in "TP FP FN TN unknown skipped".split()},
                )
            )
            assert c["TP"] == len(expected) and c["TN"] == len(ids) - len(expected)
        if v == "A":
            assert not r["issues"]
        if v == "B":
            assert len(r["issues"]) == 17 and {i["状态"] for i in r["issues"]} == {
                "新增"
            }
        if v == "C":
            assert len(r["issues"]) == 17 and all(
                i["状态"] == "候选解决" for i in r["issues"]
            )
        if v == "D":
            assert [i["ID"] for i in r["issues"] if i["状态"] == "回归"] == ["width/T1"]
        prev = r
    dest = ROOT / "runtime"
    dest.mkdir(exist_ok=True)
    (dest / "matrix.json").write_text(
        json.dumps(dict(summary=stats, objects=details, performance=perf), indent=1)
    )


@pytest.mark.parametrize("rule", DFM)
def test_limits(rule):
    lim = GOLD["limits"][rule]
    assert [
        compare(x, ">=", lim, 1e-5) for x in (lim + 0.01, lim - 0.01, lim, None)
    ] == ["PASS", "FAIL", "PASS", "UNKNOWN"]
    f = sample()
    if rule in ("width", "spacing", "assembly", "fid"):
        del f["board.kicad_pcb"]
    else:
        del f[
            {
                "edge": "profile.gbr",
                "drill": "holes.drl",
                "ring": "holes.drl",
                "mask": "FMask.gbr",
            }[rule]
        ]
    assert any(
        x["status"] in ("BLOCKED", "UNKNOWN") and x["rule"] == rule
        for x in review(f)["rows"]
    )


@pytest.mark.parametrize(
    "role,v",
    [
        ("pcb", "A"),
        ("FCu", "A"),
        ("FPaste", "A"),
        ("FFoil", "A"),
        ("FMask", "A"),
        ("profile", "A"),
        ("drill", "B"),
        ("bom", "A"),
        ("bom", "B"),
        ("BPos", "A"),
        ("BPos", "B"),
    ],
)
def test_bad_files(role, v):
    f = sample(v)
    name = json.loads(f["project.json"])["files"][role]["name"]
    assert review(f)["inventory"][role]["status"] == "OK"
    f[name] = b"bad\x00data"
    assert review(f)["inventory"][role]["status"] == "BLOCKED"


@pytest.mark.parametrize(
    "file,old,new,rule",
    [
        ("bom", "R1 R2,2", "R1 R2,1", "qty"),
        ("bom", "R1 R2", "R1 R1", "duplicate"),
        ("bom", "R1 R2", "R1", "bom"),
        ("bom", "R1 R2", "R1 R2 R9", "bom"),
        ("bom", "R1 R2", "R1 R2 H1", "bom"),
        ("bom", "0402", "CUSTOM", "package"),
        ("bom", "R-ALT", "R0", "part"),
        ("bom", "yes", "no", "dnp"),
        ("bom", "P40", "P42", "identity"),
        ("bom", ",A,", ",B,", "identity"),
        ("bom", "STD", "DVT", "identity"),
        ("FPos", ",F,", ",B,", "side"),
        ("FPos", ",0,F,", ",45,F,", "angle"),
    ],
)
def test_difference(file, old, new, rule):
    f = sample()
    k = file + ".csv"
    f[k] = f[k].replace(old.encode(), new.encode(), 1)
    assert any(
        x["rule"] == rule and x["status"] == "FAIL" and x["raw"]
        for x in review(f)["rows"]
    )


def test_registration():
    g = GOLD["registration"]
    assert matrix(g)(*g["holdout"]) == g["expected"]
    f = sample()
    change(f, lambda m: m["files"]["FMask"]["matrix"].__setitem__(2, 1))
    assert review(f)["inventory"]["FMask"]["status"] == "BLOCKED"
    f = sample()
    f["FCu.gbr"] = f["FCu.gbr"].replace(b"LPD", b"LPC")
    f["BCu.gbr"] = f["BCu.gbr"].replace(b"LPD", b"AMTEST")
    assert set(review(f)["coverage"]["failed"]) == {"FCu", "BCu"}
    with pytest.raises(ValueError):
        register({"controls": [[0, 0, 0], [1, 1, 1], [2, 2, 2]]}, [])


def test_pick():
    f = sample()
    change(f, lambda m: m["offset"].update(R1=[0.2, 0]))
    assert find(review(f), "position/R1")["status"] == "FAIL"
    change(f, lambda m: m["offset"].pop("R1"))
    assert find(review(f), "position/R1")["status"] == "UNKNOWN"
    f["FPos.csv"] = f["FPos.csv"].replace(b",0,F,", b",180,F,", 1)
    assert find(review(f), "angle/R2")["status"] == "PASS"


@pytest.mark.parametrize(
    "rule,key,val",
    [
        ("missing", "R1.2", 1),
        ("extra", "FFoil@[30.0, 20.0]", 1),
        ("shift", "R1.1#1", 0.1),
        ("bridge", "FFoil2+FFoil3", 0.04),
        ("coverage", "R1.1", 0.15),
        ("areaRatio", "R1.1#1", 0.012 / 0.044),
        ("aspect", "R1.1#1", 1),
        ("volume", "R1.1#1", 0.0012),
    ],
)
def test_foil(rule, key, val):
    a = review(sample())
    b = review(sample("B"))
    assert all(x["status"] == "PASS" for x in a["rows"] if x["rule"] == rule)
    x = find(b, rule + "/" + key)
    assert x["status"] == "FAIL" and abs(x["value"] - val) < 1e-5
    if rule in GOLD["stencil"]:
        assert abs(find(a, rule + "/R1.1#1")["value"] - GOLD["stencil"][rule]) < 1e-5
    assert abs(find(a, "coverage/U1.1")["value"] - 0.8) < 1e-5


def test_gaps():
    f = sample()
    change(f, lambda m: m.pop("thickness"))
    a = review(f)
    assert all(
        x["status"] == "UNKNOWN"
        for x in a["rows"]
        if x["rule"] in ("aspect", "areaRatio", "volume")
    )
    del f["FFoil.gbr"]
    b = review(sample("B"))
    r = review(f, b)
    assert r["mode"]["F"] == "仅设计预评审"
    assert next(i for i in r["issues"] if i["ID"] == "missing/R1.2")["状态"] == "不可比"
    assert all(i["状态"] == "持续" for i in review(sample("B"), b)["issues"])
