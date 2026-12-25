from dataclasses import replace
from datetime import date

import pytest

from integration.links import evaluate, exportable, snapshot

pytest_plugins = ("tests.integration.test_links",)


@pytest.mark.parametrize("bad", ["same", "blank", "missing", "locator", "hash"])
def test_independent_approval(record, bad):
    _db, k, d, g = record
    if bad == "same":
        g = replace(g, reviewer=d.reviewer.upper() + " ")
    if bad == "blank":
        g = replace(g, reviewer="   ")
    if bad == "missing":
        d = replace(d, kind="")
    if bad in ("locator", "hash"):
        id2 = (
            replace(d.identity, locator="anywhere")
            if bad == "locator"
            else replace(d.identity, digest="x")
        )
        d, g = replace(d, identity=id2), replace(g, identity=id2)
    assert not evaluate(k, d, g, synthetic=True).effective


@pytest.mark.parametrize(
    "change",
    ["expired", "wrong_object", "revision", "foreign", "lost_rights", "revoked"],
)
def test_cannot_reexport(record, change):
    db, k, _d, g = record
    link = snapshot(db, k, g, synthetic=True)
    assert link.export(db, synthetic=True)["source"]["locator"] == "L2"
    if change == "expired":
        link.grant = replace(g, until=date(2000, 1, 1))
    if change == "lost_rights":
        db.execute("UPDATE source SET rights='{}'")
    if change == "revoked":
        db.execute("UPDATE source SET state='withdrawn'")
    if change == "wrong_object":
        link.key = replace(k, object="T2")
    if change == "revision":
        link.key = replace(k, revision="Z")
    if change == "foreign":
        link.key = replace(k, project="foreign")
    with pytest.raises(PermissionError):
        link.export(db, synthetic=True)
    assert link.invalidated
    link.key, link.grant = k, g
    assert not exportable(db, link, synthetic=True).effective
