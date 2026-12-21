import csv
import io
import json
import math
import zipfile
from pathlib import PurePosixPath
from defusedxml.ElementTree import fromstring
from openpyxl import load_workbook
from docx import Document
from pypdf import PdfReader


def require(ok, message="格式或对象不受支持"):
    if not ok:
        raise ValueError(message)


def safe(name):
    require(
        name
        and len(name) < 120
        and not any(c in name for c in '\\/:<>|*?"\0')
        and name not in (".", ".."),
        "文件名无效",
    )
    return name


def xml_guard(data):
    with zipfile.ZipFile(io.BytesIO(data)) as f:
        items = f.infolist()
        require(
            len(items) < 400 and sum(i.file_size for i in items) < 12000000,
            "解压量超限",
        )
        seen = set()
        for i in items:
            p = PurePosixPath(i.filename)
            require(
                not p.is_absolute()
                and ".." not in p.parts
                and "\\" not in str(p)
                and ":" not in str(p)
                and str(p) not in seen
            )
            seen.add(str(p))
            require(
                p.suffix.lower() not in (".bin", ".exe")
                and "externallinks" not in str(p).lower(),
                "拒绝宏或外部引用",
            )
            if p.suffix.lower() in (".xml", ".rels") or p.name == ".rels":
                root = fromstring(f.read(i), forbid_dtd=True)
                for e in root.iter():
                    require(
                        e.get("TargetMode", "").lower() != "external"
                        and e.tag.split("}")[-1] not in ("f", "instrText", "fldSimple")
                        and "macroenabled" not in e.get("ContentType", "").lower(),
                        "拒绝公式、域或外链",
                    )


def number(x):
    v = float(x)
    require(math.isfinite(v) and abs(v) < 1000000, "数值越界")
    return v


def read_text(data, encoding="utf-8-sig"):
    require(encoding in ("utf-8-sig", "gb18030"))
    s = data.decode(encoding)
    require(s.strip() and "\0" not in s, "空白或二进制内容")
    return s


def sheet(name, data, encoding="utf-8-sig"):
    if name.lower().endswith(".csv"):
        reader = csv.reader(io.StringIO(read_text(data, encoding)), strict=True)
        rows = [(f"L{reader.line_num}", row) for row in reader]
    elif name.lower().endswith(".xlsx"):
        xml_guard(data)
        book = load_workbook(io.BytesIO(data), read_only=True, keep_links=False)
        ws = book.active
        require((ws.max_row or 1) * (ws.max_column or 1) < 150000)
        rows = [
            (
                f"{ws.title}!A{i}:{column(len(r))}{i}",
                ["" if x is None else str(x) for x in r],
            )
            for i, r in enumerate(ws.values, 1)
        ]
        book.close()
    else:
        raise ValueError("需 CSV 或 XLSX")
    require(
        1 < len(rows) <= 10001
        and 1 < len(rows[0][1]) <= 100
        and len(set(rows[0][1])) == len(rows[0][1]),
        "无明细或表头异常",
    )
    return rows


def column(i):
    from openpyxl.utils import get_column_letter

    return get_column_letter(i or 1)


def inspect(name, data, encoding="utf-8-sig", mapping=None, unit="mm"):
    safe(name)
    suffix = name.lower().split(".")[-1]
    chunks = []
    issues = []
    headers = []

    def emit(loc, s):
        for j in range(0, len(s), 650):
            chunks.append(
                dict(source=name, location=loc, offset=j, text=s[j : j + 650])
            )

    if suffix in ("xlsx", "csv"):
        rows = sheet(name, data, encoding)
        headers = rows[0][1]
        seen = set()
        for loc, r in rows[1:]:
            errors = []
            if len(r) != len(headers) or not all(x.strip() for x in r):
                errors.append("缺失或列数异常")
            if tuple(r) in seen:
                errors.append("重复")
            seen.add(tuple(r))
            rec = dict(zip(headers, r))
            norm = {}
            for target, src in (mapping or {}).items():
                require(src in headers, "映射列不存在")
                try:
                    norm[target] = (
                        number(rec.get(src, ""))
                        * {"mm": 1, "in": 25.4, "mil": 0.0254}[unit]
                    )
                except ValueError:
                    errors.append(target + " 非数值")
            if errors:
                issues.append(dict(location=loc, errors=errors, raw=r))
            emit(
                loc,
                json.dumps(
                    dict(raw=r, fields=rec, mm=norm, errors=errors), ensure_ascii=False
                ),
            )
        total = len(rows) - 1
    elif suffix == "docx":
        xml_guard(data)
        doc = Document(io.BytesIO(data))
        for i, p in enumerate(doc.paragraphs, 1):
            emit(f"段落{i}", p.text)
        for j, t in enumerate(doc.tables, 1):
            for i, r in enumerate(t.rows, 1):
                emit(f"表{j}行{i}", " | ".join(c.text for c in r.cells))
    elif suffix == "pdf":
        pdf = PdfReader(io.BytesIO(data), strict=True)
        require(len(pdf.pages) <= 100)
        for i, p in enumerate(pdf.pages, 1):
            s = p.extract_text() or ""
            if not s.strip():
                issues.append(dict(location=f"p{i}", errors=["无文本，扫描件需 OCR"]))
            emit(f"p{i}", s)
    elif suffix in ("txt", "md", "json"):
        s = read_text(data, encoding)
        if suffix == "json":
            json.loads(s)
        for i, line in enumerate(s.splitlines(), 1):
            emit(f"L{i}", line)
    else:
        raise ValueError("类型不受支持")
    require(len(chunks) < 20000)
    return dict(
        headers=headers,
        chunks=chunks,
        issues=issues,
        encoding=encoding,
        unit=unit,
        valid=total - len(issues) if headers else len(chunks),
        excluded=len(issues),
        warning="" if chunks else "无文本，扫描件需 OCR",
    )
