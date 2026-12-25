"""One project, one immutable input, current evidence and a reversible review."""

import asyncio
import base64
import hashlib
import json
import os
import sqlite3
import subprocess
from collections.abc import Awaitable, Callable
from datetime import date
from pathlib import Path

from integration.catalog import Catalog, Query
from integration.links import R2, R45, Grant, Identity, Key, current, evaluate
from integration.native import calculate, changes, parse
from integration.queue import withdrawals
from mfg.reports import export

ROOT = Path(__file__).resolve().parents[1]
FORMATS = ("xlsx", "docx", "csv", "md")
CONTROL = "2e833b281c1ceb70023e8c4544641d773cf0e5c0559776d58afa93bab4e71ce3"
QUERIES = {
    "DFM": Query("DFM", "minimum track width"),
    "SMT": Query("SMT", "solder paste printing stencil"),
    "stencil": Query("DFM", "stencil openings areas PCB solder paste"),
    "NPI": Query("NPI", "overwrite existing part revision maintain history"),
}


def identify(raw: bytes) -> list[str]:
    sha = hashlib.sha256(raw).hexdigest()
    if sha == CONTROL:
        return ["DEMO-R6", "control", "synthetic"]
    registry = json.loads((ROOT / "evidence/r6/boards.json").read_bytes())
    for name in ("prior", "Sofle"):
        if registry[name]["sha256"] == sha:
            return ["Sofle", registry[name]["rev"], "v1"]
    raise ValueError("only frozen authorized inputs")


def catalog_for(project: str) -> Catalog | None:
    # Local operator only. The snapshot must contain this exact project.
    if os.getenv("MFG_R6_PROJECT") != project or not os.getenv("MFG_R6_SNAPSHOT"):
        return None
    try:
        return Catalog(Path(os.environ["MFG_R6_SNAPSHOT"]), project)
    except (OSError, ValueError):
        return None


def lookup(catalog: Catalog | None) -> tuple[str, dict]:
    if not catalog:
        return "unavailable", {}
    try:
        return "candidates", {k: catalog.search(q) for k, q in QUERIES.items()}
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, sqlite3.Error):
        return "failed", {}


def read_grants(catalog: Catalog) -> list[Grant]:
    path = catalog.file.with_name("r6-grants.json")
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 1_000_000:
        return []
    grants = []
    for row in json.loads(path.read_bytes()):
        grants.append(
            Grant(
                Key(**row["key"]),
                Identity(**row["identity"]),
                row["reviewer"],
                date.fromisoformat(row["until"]),
                row["approved"],
                row["conflict"],
                row["software"],
                row["data"],
            )
        )
    return grants


def check_links(
    result: dict, catalog: Catalog | None, *, initial: bool = False
) -> None:
    """Never promote stored candidates when reopening. Invalidation is monotone."""
    retained = {}
    denied = set()
    if catalog and result["project"] == catalog.project:
        try:
            with catalog.open() as db:
                denied = withdrawals(catalog)
                for domain, hits in result.get("candidates", {}).items():
                    kept = []
                    for hit in hits:
                        d = current(db, catalog.project, hit["source"])
                        if (
                            d
                            and d.identity.source not in denied
                            and d.rights
                            and d.state in ("pending", "reviewed", "limited")
                            and d.identity.revision == hit["revision"]
                            and d.identity.digest == hit["sha256"]
                        ):
                            kept.append({**hit, "state": d.state})
                    retained[domain] = kept
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
            retained = {}
    denied = set()
    result["candidates"] = retained
    valid = {}
    if (
        catalog
        and result["project"] == catalog.project
        and result["meta"][2] != "synthetic"
    ):
        try:
            denied = withdrawals(catalog)
            grants = [
                g for g in read_grants(catalog) if g.identity.source not in denied
            ]
            with catalog.open() as db:
                for row in result["rows"]:
                    domain = row["domain"]
                    key = Key.from_row(
                        result["project"],
                        tuple(result["meta"]),
                        row,
                        domain,
                        (
                            "native-design-only"
                            if row["version"] != "joint-1"
                            else "joint-1/"
                            + result["sha256"]
                            + "/"
                            + str(result.get("observation"))
                        ),
                    )
                    matches = [g for g in grants if g.key == key]
                    if len(matches) != 1:
                        continue
                    g = matches[0]
                    doc = current(db, catalog.project, g.identity.source)
                    if evaluate(key, doc, g).effective:
                        valid[row["id"]] = {
                            "source": g.identity.source,
                            "family": g.identity.family,
                            "version": g.identity.edition,
                            "revision": g.identity.revision,
                            "location": g.identity.locator,
                            "digest": g.identity.digest,
                            "until": g.until.isoformat(),
                            "R2": R2,
                            "R45": R45,
                        }
        except (
            sqlite3.Error,
            OSError,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
        ):
            valid = {}
    for row in result["rows"]:
        link = valid.get(row["id"])
        if initial and link:
            row.update(effective=True, citation=link)
        elif row["effective"] and link != row.get("citation"):
            row.update(effective=False, invalidated=True)
            row.pop("citation", None)
        row["evidence"] = (
            "引用失效"
            if row.get("invalidated")
            else "限定适用"
            if row["effective"]
            else "缺少适用批准"
        )
    result["effective"] = sum(r["effective"] for r in result["rows"])


def payload(r: dict) -> dict:
    rows = [
        {
            "id": x["id"],
            "领域": x["domain"],
            "对象": x["object"],
            "设计值": x["value"],
            "单位": x["unit"],
            "判定限值": x["limit"],
            "status": x["status"],
            "板坐标 mm": x["xy"],
            "原件位置": x["locator"],
            "适用性": x["evidence"],
            "有效引用": x.get("citation"),
            "边界": x["note"],
            "复核备注": x.get("review", "待人工复核"),
            "判据": x["version"],
            "指令绑定": r.get("plan", {}).get("bindings", [])
            if x is r["rows"][0]
            else None,
            "否定范围": r.get("plan", {}).get("excluded", [])
            if x is r["rows"][0]
            else None,
            "求解": [
                v
                for v in r.get("extras", {}).get("process", {}).get("checked", [])
                if v["metric"] == x["rule"]
                or (x is r["rows"][0] and v["metric"] in ("foil_mm", "purity_pct"))
            ],
            "改版": "不可比"
            if x.get("invalidated")
            else x.get("ecn", r["diff"]["state"]),
            "整改": x.get("fix"),
            "计算依据": x.get("detail"),
            "工程版本": r["meta"],
            "门禁": "BLOCKED",
        }
        for x in r["rows"]
    ]
    pointers = [
        {
            "领域": d,
            "候选来源": h["source"],
            "出处": h["locator"],
            "行": h["line"],
            "版本": h["version"],
            "状态": h["state"],
            "用途": "仅定位，不作结论",
        }
        for d, hits in r["candidates"].items()
        for h in hits
    ]
    tables = {
        "检查明细": rows,
        "工程复核": rows,
        "证据候选": pointers or [{"状态": "无可用候选"}],
        "改版记录": [{"项目": k, "结果": v} for k, v in r["diff"].items()],
        "输入与范围": [
            {"项目": k, "记录": v}
            for k, v in {
                "SHA256": r["sha256"],
                "单位": "mm",
                "版本": "KiCad 20171130",
                "计数": r["coverage"],
                "缺口": r["excluded"],
                "板厚": r["thickness"],
                "坐标": "板系 +X 向右 +Y 向下。原模块已含面别，局部点按放置角旋转和平移",
                "检索": r["retrieval"],
                "R2": R2,
                "R45": R45,
            }.items()
        ],
    }
    return {
        "native": r["meta"][2] != "synthetic",
        "meta": r["meta"],
        "manifest": r["sha256"],
        "tables": tables,
        "rows": rows,
    }


class Session:
    def __init__(
        self,
        project: str,
        raw: bytes,
        previous: dict | None = None,
        catalog: Catalog | None = None,
        worker: Callable[..., Awaitable] | None = None,
    ):
        self.project = project
        self.raw = raw
        self.meta = identify(raw)
        self.catalog = catalog
        if catalog and project != catalog.project:
            raise ValueError("foreign catalog")
        self.previous = previous
        self.worker = worker
        self.board: dict = {}
        self.result: dict = {}
        self.artifacts: dict[str, bytes] = {}

    async def step(self, name: str):
        if name == "parse":
            self.board = (
                await self.worker("parse5", base64.b64encode(self.raw).decode())
                if self.worker
                else parse(self.raw)
            )
        elif name == "calculate":
            self.result = calculate(self.board)
            self.result.update(meta=self.meta, project=self.project)
            self.result["diff"] = changes(self.result, self.previous)
        elif name == "retrieve":
            self.state, self.candidates = await asyncio.to_thread(lookup, self.catalog)
        elif name == "cite":
            self.result.update(retrieval=self.state, candidates=self.candidates)
            check_links(self.result, self.catalog, initial=True)
        elif name == "report":
            check_links(self.result, self.catalog)
            doc = payload(self.result)
            for suffix in FORMATS:
                self.artifacts[suffix] = (
                    await self.worker("export", [doc, suffix])
                    if self.worker
                    else export(doc, suffix)
                )
        else:
            raise ValueError("unregistered")
