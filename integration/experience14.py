"""Read-only, bounded recall of unresolved checks. Not a rule or approval source."""


def prior_attention(result, prior):
    if (not prior or prior.get("project") != result.get("project")
            or not result.get("sha256") or result["sha256"] != prior.get("sha256")
            or prior.get("meta") != result.get("meta")
            or prior.get("observation") != result.get("observation")
            or not result.get("plan") or prior.get("plan") != result["plan"]):
        return []
    old = {row["id"]: row for row in prior["rows"]}
    reminders = []
    for row in result["rows"]:
        other = old.get(row["id"])
        if (not other or other.get("invalidated") or row.get("invalidated")
                or any(row.get(k) != other.get(k) for k in
                       ("version", "domain", "locator", "rule", "object", "limit", "basis"))):
            continue
        if other["status"] == "PASS" or row["status"] == "PASS":
            continue
        reminders.append({"id": row["id"], "previous": other["status"],
                          "current": row["status"], "release": False})
    return reminders
