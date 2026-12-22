"""Independent four-format readback. Reject duplicate IDs, missing and mismatched rows."""

import csv
import html
import json
import math
import re
from io import BytesIO, StringIO

from docx import Document
from openpyxl import load_workbook

FIELDS = ("id", "设计值", "单位", "有效引用", "status")


def read(data, kind):
    if kind == "xlsx":
        book = load_workbook(BytesIO(data), read_only=True, data_only=False)
        try:
            header, *rows = book["检查明细"].values
            return [dict(zip(header, row, strict=True)) for row in rows]
        finally:
            book.close()
    if kind == "csv":
        return list(csv.DictReader(StringIO(data.decode("utf-8-sig"))))
    if kind == "docx":
        doc = Document(BytesIO(data))
        return [
            dict(item.split(" ", 1) for item in p.text.split("  |  "))
            for p in doc.paragraphs
            if p.text.startswith("id ")
        ]
    if kind != "md":
        raise ValueError("format")
    table = (
        data.decode("utf-8-sig")
        .split("## 检查明细\n\n", 1)[1]
        .split("\n## ", 1)[0]
        .strip()
        .splitlines()
    )

    def split(line):
        return [
            html.unescape(s.replace("\\|", "|"))
            for s in re.split(r" (?<!\\)\| ", line[2:-2])
        ]

    return [dict(zip(split(table[0]), split(row), strict=True)) for row in table[2:]]


def verify_reports(result, files):
    if not __debug__:
        raise RuntimeError("normal Python required")
    assert set(files) == {"docx", "xlsx", "csv", "md"}
    expected = result["rows"]
    assert len(expected) == len({r["id"] for r in expected})
    stats = {}
    for kind, data in files.items():
        records = read(data, kind)
        assert len(records) == len(expected)
        for src, dst in zip(expected, records, strict=True):
            key, raw, unit, link, status = [dst[k] for k in FIELDS]
            assert (key, unit, status) == (src["id"], src["unit"], src["status"])
            if src["value"] is None:
                assert raw == "—"
            else:
                assert math.isclose(
                    float(raw), src["value"], rel_tol=1e-12, abs_tol=1e-12
                )
            assert (None if link == "—" else json.loads(link)) == src.get("citation")
        stats[kind] = len(records)
    return stats
