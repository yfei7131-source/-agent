"""Public project, both revisions, persistent local review and independent artifact readback."""

import hashlib, json, os, sys, tempfile, time
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from fastapi.testclient import TestClient
from integration.report_check import verify_reports
from npi11 import inspect as read_form


def exercise(c):
    def post(url, **kwargs):
        r = c.post(url, **kwargs)
        if r.status_code != 200:
            raise ValueError((url, r.status_code, r.text[:130]))
        return r

    def new():
        return (
            "/api/"
            + post("/api/projects", json={"name": "Sofle 联合评审"}).json()["id"]
        )

    p = new()
    q = new()
    out = []
    started = time.monotonic()
    for version in ["prior", "Sofle"]:
        raw = c.get(p + "/r15/public/" + version).content
        assert len(raw) > 100000
        event = post(
            p + "/r6",
            files={"file": ("board.kicad_pcb", raw)},
            data={
                "instruction": "分析走线铜层与间距，复验改版",
                "detailed": "true",
                "adaptive": "true",
                "published_cam": str(version == "Sofle").lower(),
            },
        )
        steps = [json.loads(s) for s in event.text.splitlines()]
        assert steps[-1]["state"] == "complete", steps[-3:]
        key = steps[-1]["id"]
        r = c.get(p + "/r6/" + key).json()
        assert r["sha256"] == hashlib.sha256(raw).hexdigest()
        idx = r["index15"]
        assert idx["sha256"] == r["sha256"] and idx["counts"]["tracks"] == (
            1703 if version == "prior" else 1697
        )
        assert c.get(q + "/r15/index/" + key).status_code == 404
        # Full API, no mocked callbacks. No credential needed by the offline engine.
        import uuid

        turn = post(
            p + "/r15/agent",
            json=dict(
                session=uuid.uuid4().hex,
                id=uuid.uuid4().hex,
                text="请评审当前 PCB，核对改版差异并生成 NPI 报告"
                if out
                else "请评审当前 PCB",
                mode="offline",
            ),
        ).json()
        assert turn["state"] == "SUCCESS" and turn["cost"] == 0, turn["answer"]
        assert any(
            x["name"] == "board_review"
            and x["output"]["independent"]["minimum_gap_mm"] > 0
            for x in turn["steps"]
        )
        if out:
            assert {"board_review", "npi_report", "revision_check"} <= {
                x["name"] for x in turn["steps"]
            }
        record = post(
            p + "/r15/memory/" + key,
            json=dict(
                action="record",
                row=r["rows"][0]["id"],
                cause="测试记录，缺受控资料",
                fix="核实版本后重新导入",
                retest="本次仍待实测",
            ),
        ).json()["id"]
        assert (
            c.post(
                q + "/r15/memory/" + key,
                json=dict(action="approve", target=record, confirm=True),
            ).status_code
            == 404
        )
        for op in ("approve", "revoke"):
            post(
                p + "/r15/memory/" + key,
                json=dict(action=op, target=record, confirm=True),
            )
            assert bool(c.get(p + "/r15/context").json()["suggestions"]) == (
                op == "approve"
            )
        files = {
            ext: c.get(p + "/r6/" + key + "/" + ext).content
            for ext in ("xlsx", "docx", "csv", "md")
        }
        counts = verify_reports(r, files)
        forms = {}
        for kind in ("PFMEA", "FAI", "Control", "SOP", "8D"):
            data = c.get(p + "/r11/" + key + "/" + kind).content
            forms[kind] = len(read_form(data, r, kind))
            from openpyxl import load_workbook
            from io import BytesIO

            book = load_workbook(BytesIO(data), read_only=True)
            lines = list(book["齐套与复验"].values)[1:]
            assert all(x[0] == r["sha256"] and x[4] is None for x in lines)
            assert [x[1] for x in lines[-len(r["rows"]) :]] == [
                x["id"] for x in r["rows"]
            ]
            book.close()
        if version == "Sofle":
            assert (
                idx["cam"]["state"] == "REJECT_CAM"
                and len(r["changes15"]["prior"]) == 1
            )
            assert sum(forms.values()) == 160
        out.append(
            dict(
                sha256=r["sha256"],
                steps=[x["state"] for x in steps],
                version=version,
                local_trace=[x["name"] for x in turn["steps"]],
                reports=counts,
                npi=forms,
                objects=len(idx["rows"]),
                counts=idx["counts"],
                states=idx["states"],
                cam=idx["cam"]["state"],
                changes=r["changes15"]["counts"],
                diff=r["diff"].get("state"),
                closed=0,
            )
        )
        print(version, counts, forms, idx["states"], file=sys.stderr, flush=True)
    refs = c.get(p + "/r15/sources").json()
    post(p + "/r15/withdraw", json={"source": refs[0]["id"]})
    assert len(c.get(p + "/r15/sources").json()) == len(refs) - 1 and len(
        c.get(q + "/r15/sources").json()
    ) == len(refs)
    return dict(
        versions=out,
        fields=sum(sum(v["reports"].values()) for v in out) * 5,
        isolation=True,
        recall_revoke=True,
        withdrawal=True,
        seconds=round(time.monotonic() - started, 3),
        release=False,
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        for k in (
            "OMEGA_DATA",
            "USERPROFILE",
            "LOCALAPPDATA",
            "HOME",
            "MFG_BILLING_HOME",
        ):
            os.environ[k] = str(Path(home).resolve())
        from mfg.api import app, origin

        with TestClient(
            app, base_url=origin, headers={"X-MFG": "local", "Origin": origin}
        ) as client:
            print(json.dumps(exercise(client), indent=1, ensure_ascii=False))
