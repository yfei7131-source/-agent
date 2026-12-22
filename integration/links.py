"""Separate source identity, human applicability decision and revocable report."""

import hashlib
import json
import re
import sqlite3
from dataclasses import asdict, dataclass
from datetime import date

R2 = "a04f157662a70e489c1c1a8283876aae26b0a4bb"
R45 = "df281c5abb4254828aa474c5e3612dd3a5b22568"


@dataclass(frozen=True)
class Key:
    project: str
    board: str
    revision: str
    variant: str
    row: str
    rule: str
    policy: str
    unit: str
    process: str
    object: str
    condition: str

    @classmethod
    def from_row(
        cls,
        project: str,
        meta: tuple[str, str, str],
        row: dict,
        process: str,
        condition: str,
    ):
        return cls(
            project,
            *meta,
            row["id"],
            row["rule"],
            row["version"],
            row["unit"],
            process,
            row["object"],
            condition,
        )


@dataclass(frozen=True)
class Identity:
    source: str
    family: str
    edition: str
    revision: str
    locator: str
    digest: str


@dataclass(frozen=True)
class Document:
    project: str
    identity: Identity
    state: str
    reviewer: str
    domain: str
    unit: str
    condition: str
    kind: str
    intact: bool
    rights: bool


@dataclass(frozen=True)
class Grant:
    """Only supplied by a trusted local approval register, never by the model."""

    key: Key
    identity: Identity
    reviewer: str
    until: date
    approved: bool = False
    conflict: bool = False
    software: str = R2
    data: str = R45


@dataclass(frozen=True)
class Verdict:
    reason: str
    effective: bool = False
    location: str = ""
    release: bool = False


def current(db: sqlite3.Connection, project: str, source: str) -> Document | None:
    try:
        cur = db.execute(
            """SELECT s.*,e.body FROM source AS s LEFT JOIN evidence AS e
                 USING(project,id) WHERE s.project=? AND s.id=?""",
            (project, source),
        )
        row = cur.fetchone()
        if not row:
            return None
        d = dict(zip((x[0] for x in cur.description), row, strict=True))
        policy = json.loads(d["rights"])
        permitted = all(
            policy[u]["allowed"] is True and bool(policy[u]["evidence"].strip())
            for u in ("discover", "download", "index", "derive")
        )
        body = d["body"] or ""
        loc = d["locator"]
        line = re.fullmatch(r"L([1-9]\d{0,7})", loc)
        lines = body.splitlines()
        intact = bool(
            d["hash_scope"] == "parsed UTF-8"
            and body.strip()
            and hashlib.sha256(body.encode()).hexdigest() == d["sha256"]
            and line
            and int(line[1]) <= len(lines)
            and lines[int(line[1]) - 1].strip()
        )
        return Document(
            project,
            Identity(
                source, d["family"], d["version"], d["revision"], loc, d["sha256"]
            ),
            d["state"],
            d["reviewer"] or "",
            d["domain"],
            d["unit"],
            d["applicability"],
            d["kind"],
            intact,
            permitted,
        )
    except (sqlite3.Error, KeyError, ValueError, AttributeError, TypeError):
        return None


def evaluate(
    key: Key, doc: Document | None, grant: Grant | None, *, synthetic: bool = False
) -> Verdict:
    if doc is None or grant is None:
        return Verdict("缺证或无适用批准")
    fields = (
        *asdict(key).values(),
        *asdict(doc.identity).values(),
        doc.kind,
        doc.reviewer,
        grant.reviewer,
    )
    if not all(
        isinstance(x, str)
        and x.strip()
        and x.strip().upper() not in {"UNKNOWN", "N/A", "—", "*"}
        for x in fields
    ):
        return Verdict("条件缺失")
    if (
        doc.reviewer.strip().casefold() == grant.reviewer.strip().casefold()
        or not re.fullmatch(r"L[1-9]\d{0,7}", doc.identity.locator)
        or not re.fullmatch("[0-9a-f]{64}", doc.identity.digest)
    ):
        return Verdict("复核人未独立或行号、摘要无效")
    if (
        grant.key != key
        or doc.project != key.project
        or grant.identity != doc.identity
        or (grant.software, grant.data) != (R2, R45)
    ):
        return Verdict("对象、来源或版本不符")
    if (doc.domain, doc.unit, doc.condition) != (key.process, key.unit, key.condition):
        return Verdict("工艺、单位或适用条件不符")
    if doc.state != "reviewed" or doc.intact is not True or doc.rights is not True:
        return Verdict("未核、撤回、定位失效或缺权")
    if (
        grant.approved is not True
        or grant.conflict is not False
        or type(grant.until) is not date
        or grant.until < date.today()
    ):
        return Verdict("未批准、冲突或已过期")
    if (
        doc.kind in {"hypothesis", "standard"}
        or (doc.kind == "synthetic") != synthetic
        or (synthetic and key.project == "live")
    ):
        return Verdict("来源类别不可用")
    return Verdict("合成契约" if synthetic else "限定适用", True, doc.identity.locator)


@dataclass
class ReportLink:
    key: Key
    grant: Grant
    invalidated: bool = False

    def export(self, db: sqlite3.Connection, *, synthetic: bool = False) -> dict:
        verdict = exportable(db, self, synthetic=synthetic)
        if not verdict.effective:
            raise PermissionError(verdict.reason)
        return {
            "scope": asdict(self.key),
            "source": asdict(self.grant.identity),
            "release": False,
            "basis": verdict.reason,
            "R2": R2,
            "R45": R45,
            "until": self.grant.until.isoformat(),
        }


def exportable(
    db: sqlite3.Connection, report: ReportLink, *, synthetic: bool = False
) -> Verdict:
    if report.invalidated:
        return Verdict("历史引用已失效")
    doc = current(db, report.key.project, report.grant.identity.source)
    verdict = evaluate(report.key, doc, report.grant, synthetic=synthetic)
    if not verdict.effective:
        report.invalidated = True
    return verdict


def snapshot(
    db: sqlite3.Connection, key: Key, grant: Grant, *, synthetic: bool = False
) -> ReportLink:
    report = ReportLink(key, grant)
    report.export(db, synthetic=synthetic)
    return report
