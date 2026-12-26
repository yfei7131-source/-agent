"""Trusted operator pins a v1 snapshot and project. No client-supplied paths."""

import json
import os
import re
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "manufacturing_data"


@dataclass(frozen=True)
class Query:
    domain: str
    term: str
    method: str = "tfidf"

    def __post_init__(self):
        if self.domain not in ("SMT", "DFM", "NPI") or self.method not in (
            "keyword",
            "tfidf",
        ):
            raise ValueError("unsupported search")
        if not isinstance(self.term, str) or not re.fullmatch(
            r"[\w\u3400-\u9fff][\w\u3400-\u9fff .+-]{0,127}", self.term
        ):
            raise ValueError("search terms only")


@dataclass(frozen=True)
class Catalog:
    file: Path
    project: str

    def __post_init__(self):
        if (
            not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", self.project)
            or not self.file.is_file()
            or self.file.is_symlink()
        ):
            raise ValueError("snapshot/project unavailable")

    @contextmanager
    def open(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(
            self.file.resolve().as_uri() + "?mode=ro", uri=True, timeout=3
        )
        try:
            db.row_factory = sqlite3.Row
            db.execute("pragma query_only=on")
            db.execute("pragma trusted_schema=off")
            if db.execute("pragma user_version").fetchone()[0] != 1:
                raise ValueError("snapshot schema")
            yield db
        finally:
            db.close()

    def search(self, q: Query, route: str = "cli") -> list[dict]:
        if not isinstance(q, Query):
            raise TypeError("query required")
        if route == "cli":
            cmd = [
                sys.executable,
                "-B",
                "-E",
                "-s",
                "-X",
                "utf8",
                str(DATA / "cli45.py"),
                str(self.file.resolve()),
                self.project,
                "search",
                q.domain,
                q.term,
                "--mode",
                q.method,
            ]
            result = subprocess.run(
                cmd,
                cwd=DATA,
                creationflags=0x08000000 if os.name=="nt" else 0,
                capture_output=True,
                check=True,
                timeout=15,
                env={
                    k: os.environ[k]
                    for k in ("SystemRoot", "TEMP", "TMP")
                    if k in os.environ
                },
            )
            hits = json.loads(result.stdout)
        elif route == "sqlite":
            # Direct import is restricted to the comparison process.
            if str(DATA) not in sys.path:
                sys.path.insert(0, str(DATA))
            from store45 import Store

            with self.open() as db:
                hits = Store(db, self.project).search(q.domain, q.term, q.method)
        else:
            raise ValueError("unsupported route")
        # Recheck candidates against the same project. Never expose a body to a model.
        out = []
        with self.open() as db:
            for hit in hits:
                row = db.execute(
                    """select state,revision,sha256,version,locator,family,rights from source
                  where project=? and id=? and domain=?""",
                    (self.project, hit["source"], q.domain),
                ).fetchone()
                if (
                    not row
                    or row["state"] not in ("pending", "reviewed", "limited")
                    or hit["project"] != self.project
                ):
                    continue
                if (row["sha256"], row["version"], row["locator"]) != (
                    hit["hash"],
                    hit["version"],
                    hit["locator"],
                ):
                    continue
                policy = json.loads(row["rights"])
                if not all(
                    policy[u]["allowed"] is True and policy[u]["evidence"].strip()
                    for u in ("index", "download")
                ):
                    continue
                out.append(
                    {
                        "source": hit["source"],
                        "line": hit["line"],
                        "effective": False,
                        **{
                            k: row[k]
                            for k in (
                                "state",
                                "revision",
                                "sha256",
                                "version",
                                "locator",
                                "family",
                            )
                        },
                    }
                )
        return out


def coverage(catalog: Catalog) -> dict:
    with catalog.open() as db:
        rows = db.execute(
            """select library,state,count(*) from object join source using(project,id)
                           where project=? group by library,state""",
            (catalog.project,),
        ).fetchall()
        states = dict(
            db.execute(
                "select state,count(*) from source where project=? group by state",
                (catalog.project,),
            )
        )
    return {
        "sources": states,
        "objects": {
            lib: {
                s: sum(r[2] for r in rows if r[0] == lib and r[1] == s)
                for s in ("index", "pending", "reviewed", "limited", "withdrawn")
            }
            for lib in [
                "DFM",
                "SMT",
                "NPI",
                "stencil",
                "github",
                "part",
                "quality",
                "machine",
                "case",
            ]
        },
    }
