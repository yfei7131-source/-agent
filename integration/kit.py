"""Two independently identified manufacturing revisions under one change record."""

import hashlib
import json

from integration.registration import BoardID, bundle
from mfg.review import ROLES


def revision(key, files):
    m = json.loads(files["project.json"])
    return {
        "scope": key.scope(),
        "manifest": hashlib.sha256(files["project.json"]).hexdigest(),
        "roles": {
            k: hashlib.sha256(files[m["files"][k]["name"]]).hexdigest() for k in ROLES
        },
    }


def pair(project, previous, current, ecn, *, fixture=False):
    result = {
        "aligned": False,
        "gate": "HOLD",
        "release": False,
        "revisions": [],
        "reasons": [],
    }
    try:
        result["basis"] = "synthetic" if fixture else "unverified supplier inputs"
        if (
            not isinstance(ecn["id"], str)
            or not ecn["id"].strip()
            or not isinstance(ecn["changes"], list)
            or not ecn["changes"]
            or not all(isinstance(x, str) and x.strip() for x in ecn["changes"])
        ):
            raise ValueError("ECN")
        old, new = [BoardID(*ecn[k]["scope"]) for k in ("before", "after")]
        if old.project != project:
            raise ValueError("project")
        if old.revision == new.revision or (old.project, old.board, old.variant) != (
            new.project,
            new.board,
            new.variant,
        ):
            raise ValueError("version")
        for idx, key, files in (("before", old, previous), ("after", new, current)):
            if revision(key, files) != ecn[idx]:
                raise ValueError(idx + " source mismatch")
            m = json.loads(files["project.json"])
            if type(m["thickness"]) not in (int, float) or not 0 < m["thickness"] < 10:
                raise ValueError("foil thickness")
            if fixture:
                from mfg.review import ROOT

                canonical = json.loads((ROOT / "samples/r8/ecn.json").read_bytes())
                if ecn != canonical:
                    raise ValueError("foreign fixture")
            if not fixture and any(
                ecn[idx]["roles"][side + "Paste"] == ecn[idx]["roles"][side + "Foil"]
                for side in "FB"
            ):
                raise ValueError("paste supplied as foil")
            r = bundle(project, key, files)
            if not r["aligned"]:
                raise ValueError(idx + " registration")
            result["revisions"].append(
                {
                    "scope": r["scope"],
                    "bound": ecn[idx],
                    "checks": len(r["checks"]),
                    "objects": [
                        {
                            "id": row["id"],
                            "xy": row.get("xy"),
                            "refs": row["source_digests"],
                            "status": row["status"],
                        }
                        for row in r["checks"]
                    ],
                }
            )
        result.update(aligned=True, change=ecn["id"])
    except (ValueError, TypeError, KeyError, IndexError, AttributeError) as e:
        result["reasons"].append(str(e))
    return result
