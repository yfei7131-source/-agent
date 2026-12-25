"""Local operator drafts and deny-only journal. No approvals, no document export."""

import argparse
import hashlib
import json
import os
from dataclasses import asdict
from pathlib import Path

from integration.links import Key, current


def withdrawals(catalog):
    path = os.environ.get("MFG_R8_QUEUE")
    if not path:
        return set()
    return ReviewQueue(Path(path), catalog.project).blocked()


class ReviewQueue:
    def __init__(self, path, project):
        if path.is_symlink() or not path.is_absolute() or not project:
            raise ValueError("local queue")
        self.path = path
        self.project = project

    def events(self):
        if not self.path.is_file() or self.path.stat().st_size > 2000000:
            raise ValueError("missing journal")
        events = json.loads(self.path.read_bytes())
        if not isinstance(events, list):
            raise TypeError("journal")
        prev = ""
        for i, e in enumerate(events):
            if (
                not isinstance(e, dict)
                or e.get("checksum")
                != self.digest({k: v for k, v in e.items() if k != "checksum"})
                or e["seq"] != i
                or e["prev"] != prev
                or e["op"] not in ("draft", "rollback", "withdraw")
                or not e["source"]
            ):
                raise ValueError("broken journal")
            prev = self.digest(e)
        return events

    @staticmethod
    def digest(item):
        return hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()

    def blocked(self):
        return {
            e["source"]
            for e in self.events()
            if e["project"] == self.project and e["op"] == "withdraw"
        }

    def edit(self, source, op, *, note="", target=None, key=None):
        events = self.events()
        if op not in ("draft", "rollback", "withdraw") or not source or len(note) > 500:
            raise ValueError("invalid edit")
        if op == "draft" and (
            not isinstance(key, Key)
            or key.project != self.project
            or key.process not in ("SMT", "DFM", "NPI")
            or source in self.blocked()
        ):
            raise ValueError("scope")
        if op == "rollback":
            if type(target) != int or not 0 <= target < len(events):
                raise ValueError("target")
            t = events[target]
            if (t["source"], t["project"], t["op"]) != (source, self.project, "draft"):
                raise ValueError("withdrawal cannot be undone")
            note, key = t["note"], Key(**t["key"])
        e = {
            "seq": len(events),
            "prev": self.digest(events[-1]) if events else "",
            "project": self.project,
            "source": source,
            "op": op,
            "target": target,
            "note": note,
            "key": asdict(key) if key else None,
        }
        e["checksum"] = self.digest(e)
        temp = self.path.with_suffix(".pending")
        with temp.open("x", encoding="utf8") as f:
            json.dump([*events, e], f, ensure_ascii=False)
        temp.replace(self.path)
        return e


def candidates(catalog):
    from integration.session import QUERIES

    for domain in ("SMT", "DFM", "NPI"):
        hits = catalog.search(QUERIES[domain])
        with catalog.open() as db:
            for hit in hits:
                d = current(db, catalog.project, hit["source"])
                if (
                    not d
                    or not d.rights
                    or d.domain != domain
                    or d.identity.source in withdrawals(catalog)
                ):
                    continue
                body = db.execute(
                    "select body from evidence where project=? and id=?",
                    (catalog.project, hit["source"]),
                ).fetchone()[0]
                n = hit["line"]
                if (
                    hashlib.sha256(body.encode()).hexdigest() != d.identity.digest
                    or not 1 <= n <= len(body.splitlines())
                    or not body.splitlines()[n - 1].strip()
                ):
                    continue
                yield {
                    "domain": domain,
                    "source": d.identity.source,
                    "version": d.identity.edition,
                    "revision": d.identity.revision,
                    "sha256": d.identity.digest,
                    "hit_line": n,
                    "registered": d.identity.locator,
                    "state": d.state,
                    "effective": False,
                }


def main():
    from integration.catalog import Catalog

    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("journal", type=Path)
    ap.add_argument("--snapshot", type=Path)
    ap.add_argument("--edit", type=Path)
    args = ap.parse_args()
    q = ReviewQueue(args.journal, args.project)
    if not q.path.exists():
        with q.path.open("x") as f:
            f.write("[]")
    if args.edit:
        item = json.loads(args.edit.read_bytes())
        if "key" in item:
            item["key"] = Key(**item["key"])
        q.edit(**item)
    os.environ["MFG_R8_QUEUE"] = str(q.path)
    if args.snapshot:
        print(
            json.dumps(
                list(candidates(Catalog(args.snapshot, args.project))),
                ensure_ascii=False,
            )
        )
    else:
        print(
            json.dumps(
                [e for e in q.events() if e["project"] == q.project], ensure_ascii=False
            )
        )


if __name__ == "__main__":
    main()
