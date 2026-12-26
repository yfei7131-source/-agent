"""Local-only design tool interface. Never sends machine commands or supplies approvals."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from integration.design9 import read, require
from integration.design15_fixture import solve
from integration.design15_process import analyze
from integration.design15_stencil import annotate, independent, layout, select
from integration.session import CONTROL

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "samples/r15/design"
SAMPLE_SCOPE = ["demo", "DEMO-R6", "control", "synthetic"]


def _answer(kind, digest):
    return {
        "status": "HOLD",
        "release": False,
        "state": "BLOCKED",
        "kind": kind,
        "sha256": digest,
        "summary": "缺少当前版本的可核实资料。",
        "metrics": {},
        "missing": [],
        "files": [],
        "inputs": {},
    }


def _files(result, names):
    manifest = read(FOLDER / "assets.json")
    for name in names:
        path = FOLDER / name
        require(
            path.is_file()
            and not path.is_symlink()
            and sha256(path.read_bytes()).hexdigest() == manifest[name],
            "unbound study file",
        )
    result["files"] = [(FOLDER / n).relative_to(ROOT).as_posix() for n in names]


def _process(digest, packet, scope):
    result = _answer("process", digest)
    _files(result, ["process.json"])
    if not packet:
        result.update(
            summary="尚未绑定本版实测。样例仅用于演练，禁止向设备下发。",
            missing=[
                "同批次印刷、输送链、板温、残氧、钢网与 SPI 数据",
                "材料和设备窗口",
            ],
        )
        return result
    if digest == CONTROL and scope is None:
        scope = SAMPLE_SCOPE
    if not (
        isinstance(scope, list)
        and len(scope) == 4
        and (scope[-1] == "synthetic") == (digest == CONTROL)
    ):
        return dict(result, missing=["可信项目、板号、版本与变体绑定"])
    report = analyze(packet, scope=scope, digest=digest)
    state = report["state"]
    if not report["identity_matched"]:
        return dict(result, missing=["测量记录与工程标识不一致"])
    rows = report["rows"] + report["coupled"] + [report["chain"]]
    if report["synthetic"]:
        result["missing"].append("真实产线测量")
    result["missing"].extend(r["metric"] for r in rows if r["state"] == "BLOCKED")
    label = "合成演练" if report["synthetic"] else "用户提供的观测，未经签审"
    result.update(
        state=state,
        metrics=report,
        summary=f"{label} · {report['zones'] or '未知'} 温区 · {state}。链速仅按停留时间约束分析，变速后须重测板温。",
        inputs={"scope": scope, "source": packet["source"], "zones": report["zones"]},
    )
    return result


def design_summary(board_digest, kind, params=None, *, scope=None):
    """Project supplies a trusted board SHA. Files are always local and read-only."""
    require(
        isinstance(kind, str) and kind in ("process", "stencil", "wave", "reflow"),
        "unknown design type",
    )
    result = _answer(kind, board_digest)
    try:
        if kind == "process":
            return _process(board_digest, params, scope)
        src = read(ROOT / "samples/r9/design/geometry.json")
        if src["sha256"] != board_digest:
            return dict(
                result, missing=["当前 PCB 的独立原生轮廓、定位孔及受控设计输入"]
            )
        native = read(ROOT / "evidence/r10/native10.json")
        study = read(ROOT / "samples/r12/design/tolerances.json")
        cfg = read(FOLDER / f"{kind}.json")
        if params is not None:
            # No unreviewed patches to the fixture, metrology or native polygons.
            require(
                isinstance(params, dict)
                and params
                and kind == "stencil"
                and set(params) <= {"foils_mm", "packages"},
                "unsupported design override",
            )
            cfg = cfg | params
        missing = ["材料与设备确认", "现场测量与签审"]
        files = [kind + ".json"]
        if kind == "stencil":
            rows, docs, old = layout(ROOT, src, native, study)
            metrics = select(rows, cfg, study, old)
            t = metrics["foil_mm"]
            if t is None:
                return dict(
                    result,
                    state="INFEASIBLE",
                    summary="候选厚度均无法同时满足所有封装的假设窗口。",
                    metrics=metrics,
                    missing=missing,
                    inputs=cfg,
                )
            if params is None:
                for side in "FB":
                    name = f"stencil-{side}.svg"
                    raw = (FOLDER / name).read_bytes()
                    require(raw == annotate(docs[side], rows, side, t), "stale stencil")
                    independent(raw, side, rows, study, metrics)
                    files.append(name)
                files.append("openings.csv")
            else:
                files = []
            summary = f"双面 {metrics['openings']} 个开口，含 {metrics['custom']} 个异形。假设窗口下候选 {t:g} mm，最小桥宽 {metrics['min_bridge_mm']:.5f} mm。"
            missing.append("真实钢网、锡量与脱模验证")
            state = "CANDIDATE"
        else:
            groups, metrics = solve(src, native, study, cfg, kind)
            missing.extend(["器件实际包络与高度", "装卸、压紧力与翘曲实测"])
            if not groups:
                return dict(
                    result,
                    state="INFEASIBLE",
                    summary="现有候选无法满足几何约束。",
                    metrics=metrics,
                    missing=missing,
                    inputs=cfg,
                )
            files.extend([kind + "-body.step", "shoe-a.step", "shoe-b.step"])
            label = "波峰" if kind == "wave" else "回流"
            summary = f"{label}载具按假设包络试算，{metrics['joints']} 个焊点，压扣扫掠未触及假设障碍。"
            state = "CANDIDATE"
            if kind == "wave":
                missing.append("供锡通道、浸锡深度与遮蔽密封验证")
                conflicts = len(metrics["projected_conflicts_mm"])
                if conflicts:
                    state = "BLOCKED"
                    summary += (
                        f"有 {conflicts} 处底面器件假设投影与供锡窗冲突，禁止加工。"
                    )
        _files(result, files)
        return dict(
            result,
            state=state,
            summary=summary,
            metrics=metrics,
            missing=missing,
            inputs=cfg,
        )
    except (
        ValueError,
        KeyError,
        IndexError,
        OSError,
        TypeError,
        OverflowError,
        ZeroDivisionError,
    ):
        return dict(
            result,
            state="BLOCKED",
            missing=["设计参数、观测、版本或文件完整性校验失败"],
            files=[],
        )
