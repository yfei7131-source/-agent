"""Field qualification, requires the authorized local provider and the two raw boards.
No mocked completion. A loopback fault relay discards a real upstream SSE stream once.
"""

import argparse
import asyncio
import json
import socket
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))

from integration.__main__ import source_bytes
from integration.agent import Local
from integration.catalog import Catalog
from integration.joint import Joint
from integration.run7 import case

G = "找出板上走线间距风险与铜层分布，联合评审"
E = "检查引用来源、审批和撤回记录，联合评审"


class Count(Local):
    # Only this test harness has a one-use local disconnection relay.
    fault_port = None

    def check_peer(self):
        if self.base != self.fault_port:
            super().check_peer()

    requests = 0

    async def stream(self, *args, **kwargs):
        self.requests += 1
        async for delta in super().stream(*args, **kwargs):
            yield delta


async def network_fault(engine, session):
    lost = []
    real = engine.base

    async def drop(reader, writer):
        upstream = None
        try:
            async with asyncio.timeout(50):
                head = await reader.readuntil(b"\r\n\r\n")
                n = int(
                    next(
                        h
                        for h in head.splitlines()
                        if h.lower().startswith(b"content-length:")
                    ).split(b":")[1]
                )
                assert n < 64000
                request = await reader.readexactly(n)
                incoming, upstream = await asyncio.open_connection(
                    "127.0.0.1", urlsplit(real).port
                )
                upstream.write(head + request)
                await upstream.drain()
                status = await incoming.readuntil(b"\r\n\r\n")
                if b" 200 " not in status:
                    raise ValueError("real upstream refused")
                await incoming.readuntil(b"data: ")
                lost.append(True)
        finally:
            engine.base = real
            if upstream:
                upstream.transport.abort()
            writer.transport.abort()

    async with await asyncio.start_server(drop, "127.0.0.1", 0) as server:
        engine.fault_port = engine.base = (
            "http://127.0.0.1:" + str(server.sockets[0].getsockname()[1]) + "/v1"
        )
        try:
            result = await case(session, engine, E)
        finally:
            engine.base = real
    assert lost == [True]
    assert result["state"] == "complete" and result["trace"][0]["state"] == "recovering"
    assert len(result["steps"]) == len(set(result["steps"]))
    return result


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--authorized", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    engine = Count.configured()
    if not engine:
        raise SystemExit("no enabled provider")
    catalog = Catalog(args.snapshot, "live") if args.snapshot else None
    start = time.monotonic()
    base = root / "runtime" / ("real-" + str(time.time_ns()))
    base.mkdir(parents=True)

    def new(v="Sofle", prior=None):
        return Joint(
            "live",
            source_bytes(args.authorized / (v + ".kicad_pcb"), v),
            prior,
            catalog,
        )

    out = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "model": engine.model,
        "policy": "loopback only, constrained action, no arguments, no source data, 8/60/180",
        "gate": "HOLD",
    }

    def save(k, r):
        out[k] = r
        (base / "session.json").write_text(json.dumps(out, indent=1))
        print(k, r["state"], r["steps"], r["frames"], file=sys.stderr, flush=True)

    old = new("prior")
    save("prior", await case(old, engine, G, output=base / "prior"))
    assert out["prior"]["state"] == "complete"
    current = new(prior=old.result)
    save("revision", await case(current, engine, G, output=base / "revision"))
    save(
        "citations",
        await case(new(prior=old.result), engine, E, output=base / "citations"),
    )
    for k in ("prior", "revision", "citations"):
        r = out[k]
        assert (
            r["state"] == "complete"
            and r["frames"] > len(r["steps"])
            and r["mode"] == "model"
        )
    assert (
        "geometry" in out["revision"]["steps"]
        and "evidence" in out["citations"]["steps"]
    )
    assert out["revision"]["diff"]["state"] == "review"
    assert out["revision"]["sha256"] == out["citations"]["sha256"]
    if not args.probe:
        save("compound", await case(new(), engine, "检查焊盘间距并核查引用来源"))
        save(
            "process",
            await case(new(), engine, "给出10温区回流焊参数，检查SPI体积和高度"),
        )
        for k in ("compound", "process"):
            assert out[k]["state"] == "complete" and out[k]["frames"] > 0
        assert {"geometry", "evidence"} <= set(out["compound"]["steps"])
        assert "process" in out["process"]["steps"]
        for k, prompt, goals in [
            ("zones", "给出10温区回流焊参数", ["reflow"]),
            ("spi", "检查SPI体积和高度", ["spi_height", "spi_volume"]),
            ("oxygen", "分析氮气残氧量", ["oxygen"]),
            ("foil", "检查钢网开口", ["aperture"]),
        ]:
            saved = new()
            save(k, await case(saved, engine, prompt))
            assert out[k]["state"] == "complete" and out[k]["intent"] == goals
            assert (
                "process" in out[k]["steps"] and not saved.extras["process"]["complete"]
            )
        assert out["zones"]["plan"]["params"] == {"zones": 10}
        assert out["compound"]["intent"] == ["evidence", "pad_gap"]
        before = engine.requests
        save("cancel", await case(new(), engine, G, cancel=True))
        assert engine.requests - before == out["cancel"]["at_cancel"] + 1
        out["cancel"]["new_requests_after_cancel"] = 0
        save("timeout", await case(new(), engine, E, per_call=0.025))
        assert out["timeout"]["state"] == "timeout" and not out["timeout"]["steps"]
        save("disconnect", await network_fault(engine, new()))
        with socket.socket() as absent:
            absent.bind(("127.0.0.1", 0))
            no = Count(
                "http://127.0.0.1:" + str(absent.getsockname()[1]) + "/v1", engine.model
            )
            no.fault_port = no.base
            save("unavailable", await case(new(), no, E))
            assert (
                out["unavailable"]["state"] == "failed"
                and not out["unavailable"]["steps"]
            )
        save("offline", await case(new(prior=old.result), None, E))
        for field in (
            "sha256",
            "clearance",
            "coverage",
            "effective",
            "diff",
            "states",
            "five_field_rows",
        ):
            assert (
                out["offline"][field]
                == out["revision"][field]
                == out["citations"][field]
            )
        before = engine.requests
        try:
            new(prior=dict(old.result, project="foreign"))
        except ValueError:
            pass
        else:
            raise AssertionError("foreign state")
        assert before == engine.requests
        out["isolation"] = "rejected before model"
    out.update(requests=engine.requests, seconds=time.monotonic() - start)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
