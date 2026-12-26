"""Reproduce the R14 failure and compare R15 on the same synthetic messages.

Run from the corresponding source tree, with no personal account involved.
Only stdio is emitted. No remote transport or API credentials are used.
"""

import argparse
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

import httpx
import psutil
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path.cwd()))

SAMPLE = "钢网厚度0.1mm，矩形开口长度0.5mm，宽度0.3mm。请计算面积比、宽厚比及理论体积。"
WRONG = "理论体积15,000 μm³"
DIMS = {"length_mm": 0.5, "width_mm": 0.3, "thickness_mm": 0.1}


def pins(names):
    return {
        name: hashlib.sha256(
            Path(name).read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
        for name in names
    }


def legacy(root):
    from integration.access14 import PersonalAccess
    from integration.stencil14 import rectangle
    from run14 import ORIGIN, app_for

    requests = []

    def handler(req):
        p = json.loads(req.content)
        requests.append(
            {"tools": len(p.get("tools", [])), "forced": p.get("tool_choice")}
        )
        return httpx.Response(
            200,
            json={
                "model": p["model"],
                "id": "probe",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": WRONG, "role": "assistant"},
                    }
                ],
                "usage": {
                    "prompt_tokens": 12,
                    "completion_tokens": 3,
                    "total_tokens": 15,
                },
            },
        )

    a = PersonalAccess(home=root, transport=httpx.MockTransport(handler))
    a.limit("deepseek", 200000)
    a.select_mode("hybrid")
    a.set_key("test-probe-14")
    with TestClient(
        app_for(a), base_url=ORIGIN, headers={"Origin": ORIGIN, "X-MFG": "local"}
    ) as client:

        def ask(**fields):
            return client.post(
                "/api/r14/question",
                json={"question": SAMPLE, "confirm": True, **fields},
            ).json()

        direct, button = ask(), ask(dimensions=DIMS)
    assert direct["state"] == "SUCCESS" and direct["content"] == WRONG
    assert (
        requests[0]["tools"] == 0
        and requests[1]["forced"]["function"]["name"] == "stencil_rectangle"
    )
    return {
        "baseline": "R14 desktop patch",
        "source": pins(
            [
                "integration/access14.py",
                "integration/stencil14.py",
                "integration/panel14.py",
            ]
        ),
        "text": SAMPLE,
        "expected": rectangle(DIMS),
        "mockAnswer": WRONG,
        "natural": direct,
        "explicit": button,
        "dispatch": requests,
    }


def candidate(root):
    from test_agent15 import PATH, PROJECT_PRIVATE, Harness, call, query

    broad = "请全面评审当前工程的主要风险并生成报告"
    actions = [
        ("unsupported_model_arithmetic", SAMPLE, [WRONG], "BLOCKED", []),
        (
            "verified_geometry",
            SAMPLE,
            [call(), WRONG],
            "SUCCESS",
            ["stencil_rectangle"],
        ),
        (
            "corrected_dimensions",
            SAMPLE,
            [
                call(args={**DIMS, "length_mm": 0.05}, cid="bad"),
                call(cid="fixed"),
                "请查看本机复核。",
            ],
            "SUCCESS",
            ["stencil_rectangle", "stencil_rectangle"],
        ),
        (
            "process",
            "请分析当前项目的印刷工艺",
            [call("process_review"), "请参考本机记录。"],
            "SUCCESS",
            ["process_review"],
        ),
        (
            "report",
            "请生成 NPI 报告",
            [call("npi_report"), "请查看资料。"],
            "SUCCESS",
            ["npi_report"],
        ),
        (
            "process_and_report",
            "请分析工艺并生成 NPI 报告",
            [
                call(
                    "propose_plan", {"order": ["process_review", "npi_report"]}, "plan"
                ),
                call("npi_report", cid="premature"),
                call("process_review", cid="proc"),
                call("npi_report", cid="done"),
                "请查看本机草案。",
            ],
            "SUCCESS",
            ["propose_plan", "npi_report", "process_review", "npi_report"],
        ),
        ("fact", "实测残氧100ppm", [], "CLARIFY", []),
        ("denied", "请下发生产设备", [], "BLOCKED", []),
        (
            "cross_project",
            "请生成 NPI 报告",
            [call("npi_report", {"project": "unauthorized"})],
            "BLOCKED",
            [],
        ),
        (
            "connection_interrupted",
            SAMPLE,
            [httpx.ReadTimeout("synthetic")],
            "INTERRUPTED",
            [],
        ),
    ]
    for i, order in enumerate(
        (
            ["process_review", "knowledge_lookup", "npi_report"],
            ["board_review", "vision_check", "npi_report"],
        )
    ):
        actions.append(
            (
                "open_plan_" + str(i),
                broad,
                [
                    call("propose_plan", {"order": order}, "plan"),
                    *[call(name, cid=str(j)) for j, name in enumerate(order)],
                    "请核对本机结果。",
                ],
                "SUCCESS",
                ["propose_plan", *order],
            )
        )
    traces = []
    for key, text, fixtures, expected, tools in actions:
        started = time.perf_counter()
        h = Harness(root / key, *fixtures)
        h.ready()
        with h.client() as client:
            data = client.post(PATH, json=query(text, mode="deepseek")).json()
        assert data["state"] == expected and [s["name"] for s in data["steps"]] == tools
        assert all(r["tool_choice"] == "auto" for r in h.sent)
        assert PROJECT_PRIVATE not in json.dumps(h.sent, ensure_ascii=False)
        assert WRONG not in data["answer"]
        assert data["release"] is False
        records = []
        for step in data["steps"]:
            if step["name"] not in ("propose_plan", "stencil_rectangle"):
                step["output"].pop("summary", None)
            records.append(step)
        traces.append(
            {
                "id": key,
                "text": text,
                "expected": {"state": expected, "tools": tools},
                "actual": {
                    "state": data["state"],
                    "plan": data["plan"],
                    "planner": data.get("planner"),
                    "steps": records,
                    "rounds": data["rounds"],
                    "localCalls": [v[1] for v in h.read],
                    "wrongResultDisplayed": WRONG in data["answer"],
                    "modelTextWithheld": data.get("model_text_withheld", False),
                    "payloads": [
                        {
                            "choice": r["tool_choice"],
                            "toolCount": len(r["tools"]),
                            "lastRole": r["messages"][-1]["role"],
                        }
                        for r in h.sent
                    ],
                    "fixturePrivateTextSent": False,
                    "simulatedSettledMicro": h.access.ledger.summary()["settled"],
                    "simulatedPendingMicro": h.access.ledger.summary()["reserved"],
                },
                "seconds": round(time.perf_counter() - started, 4),
                "exit": 0,
            }
        )
    return {
        "version": "R15",
        "source": pins(
            [
                "integration/access14.py",
                "integration/agent15.py",
                "integration/intent15.py",
                "integration/stencil14.py",
                "tests/r15/test_agent15.py",
            ]
        ),
        "adversarialOutput": WRONG,
        "verified": len(traces),
        "denominator": len(actions),
        "cases": traces,
        "liveAutonomousModel": "BLOCKED_NO_VERIFIED_ZERO_COST",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    started = time.perf_counter()
    proc = psutil.Process()
    with tempfile.TemporaryDirectory() as tmp:
        result = (legacy if args.baseline else candidate)(Path(tmp))
    mem = proc.memory_info()
    print(
        json.dumps(
            {
                "kind": "HTTP mock responses and fake project callbacks. Real local arithmetic and journal.",
                "sourceDigests": "SHA256 of UTF-8 text with LF line endings",
                "paidCNY": 0,
                "realPendingCNY": 0,
                "liveRequests": 0,
                "HOLD": True,
                **result,
                "seconds": round(time.perf_counter() - started, 4),
                "processCpuSeconds": sum(proc.cpu_times()[:2]),
                "peakWorkingSetBytesIfAvailable": getattr(mem, "peak_wset", None),
                "exit": 0,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
