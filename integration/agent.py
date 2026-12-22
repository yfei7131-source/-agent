"""Only local, explicitly enabled tool proposing model. No file, user or document data sent."""

import asyncio
import json
import os
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass

import httpx

from mfg.model import Provider

STEPS = ("parse", "calculate", "retrieve", "cite", "report")
REQUIRES = {
    "parse": set(),
    "calculate": {"parse"},
    "retrieve": {"parse"},
    "cite": {"calculate", "retrieve"},
    "report": {"cite"},
}
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": step,
            "description": help_text,
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    }
    for step, help_text in zip(
        STEPS,
        (
            "Parse the selected board",
            "Calculate deterministic checks after parse",
            "Retrieve candidates after parse",
            "Validate evidence after calculation and retrieval",
            "Render reports after cite",
        ),
        strict=True,
    )
]


@dataclass(frozen=True)
class Controller:
    project: str
    execute: Callable[[str], Awaitable[object]]


class Local:
    def __init__(
        self, base: str, model: str, transport: httpx.AsyncBaseTransport | None = None
    ):
        match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/v1", base)
        if (
            not match
            or not 1024 <= int(match[1]) <= 65535
            or int(match[1]) == 8765
            or not re.fullmatch(r"[\w.:-]{1,96}", model)
        ):
            raise ValueError("dedicated local model required")
        self.base = base
        self.model = model
        self.transport = transport

    @classmethod
    def configured(cls):
        if os.getenv("MFG_R6_LOCAL") != "1":
            return None
        return cls(
            os.environ.get("MFG_BASE_URL", "").rstrip("/"),
            os.environ.get("MFG_MODEL", ""),
        )

    async def stream(self, messages: list, tools: list) -> AsyncIterator[dict]:
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "stream": True,
        }
        async with (
            httpx.AsyncClient(
                timeout=60,
                trust_env=False,
                follow_redirects=False,
                transport=self.transport,
            ) as client,
            client.stream("POST", self.base + "/chat/completions", json=payload) as res,
        ):
            res.raise_for_status()
            total = 0
            finished = False
            async for line in res.aiter_lines():
                total += len(line)
                if total > 256000:
                    raise ValueError("stream limit")
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    if not finished:
                        raise httpx.ReadError("missing finish reason")
                    return
                packet = json.loads(data)
                if packet["choices"]:
                    choice = packet["choices"][0]
                    if choice.get("finish_reason") not in (
                        None,
                        "tool_calls",
                        "stop",
                    ):
                        raise ValueError("incomplete stream")
                    if finished:
                        raise ValueError("data after completion")
                    finished = choice.get("finish_reason") is not None
                    yield choice["delta"]
        raise httpx.ReadError("incomplete stream")


class Stopped(Exception):
    pass


async def guarded(task: Awaitable, stop: asyncio.Event):
    active = asyncio.ensure_future(task)
    cancelled = asyncio.create_task(stop.wait())
    try:
        await asyncio.wait({active, cancelled}, return_when=asyncio.FIRST_COMPLETED)
        if stop.is_set():
            raise Stopped
        return active.result()
    finally:
        for t in (active, cancelled):
            if not t.done():
                t.cancel()
        await asyncio.gather(active, cancelled, return_exceptions=True)


def combine(calls: dict, fragment: dict):
    index = fragment["index"]
    if type(index) is not int or not 0 <= index < 8:
        raise ValueError("tool index")
    obj = calls.setdefault(
        index, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
    )
    obj["id"] += fragment.get("id") or ""
    if len(obj["id"]) > 128:
        raise ValueError("id length")
    for k in ("name", "arguments"):
        obj["function"][k] += fragment.get("function", {}).get(k) or ""
        if len(obj["function"][k]) > 256:
            raise ValueError("tool size")


async def plan(
    controller: Controller,
    project: str,
    provider: Provider | None,
    stop: asyncio.Event,
    *,
    per_call: float = 60,
    total: float = 180,
) -> AsyncIterator[dict]:
    mode = "model" if provider else "offline"
    done = set()
    turns = 0
    retried = False
    messages = [
        {
            "role": "system",
            "content": "Use all five local tools exactly once, starting with parse. Follow dependencies. Use empty JSON objects. Never output engineering values. End with DONE after report.",
        },
        {"role": "user", "content": "Review the selected PCB."},
    ]
    try:
        if (
            not project
            or controller.project != project
            or not 0 < per_call <= 60
            or not 0 < total <= 180
        ):
            raise ValueError("scope")
        async with asyncio.timeout(total):
            while True:
                if stop.is_set():
                    raise Stopped
                calls = {}
                text_size = 0
                if provider:
                    turns += 1
                    if turns > 8:
                        raise ValueError("turn limit")
                    async with asyncio.timeout(per_call):
                        stream = provider.stream(messages, TOOLS)
                        try:
                            while True:
                                try:
                                    delta = await guarded(anext(stream), stop)
                                except StopAsyncIteration:
                                    break
                                if delta.get("content"):
                                    text_size += len(delta["content"])
                                    if text_size > 32000:
                                        raise ValueError("limit")
                                    yield {
                                        "state": "stream",
                                        "turn": turns,
                                        "chars": text_size,
                                    }
                                for frag in delta.get("tool_calls") or []:
                                    combine(calls, frag)
                        except (httpx.ReadError, httpx.ConnectError):
                            if retried or calls or text_size:
                                raise
                            retried = True
                            yield {"state": "recovering"}
                            continue
                        finally:
                            if hasattr(stream, "aclose"):
                                await stream.aclose()
                    if not calls:
                        if done != set(STEPS) or not text_size:
                            raise ValueError("incomplete")
                        break
                    messages.append(
                        {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": list(calls.values()),
                        }
                    )
                elif done == set(STEPS):
                    break
                else:
                    calls[0] = {
                        "id": "offline",
                        "function": {"name": STEPS[len(done)], "arguments": "{}"},
                    }
                for call in calls.values():
                    fn = call["function"]
                    name = fn["name"]
                    if (
                        name not in REQUIRES
                        or name in done
                        or not REQUIRES[name] <= done
                        or not re.fullmatch(r"[\w.-]{1,128}", call["id"])
                        or json.loads(fn["arguments"]) != {}
                    ):
                        raise ValueError("tool refused")
                    if stop.is_set():
                        raise Stopped
                    t = time.monotonic()
                    async with asyncio.timeout(per_call):
                        await guarded(controller.execute(name), stop)
                    done.add(name)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call["id"],
                            "content": "Completed locally.",
                        }
                    )
                    yield {
                        "state": "tool",
                        "step": name,
                        "args": "{}",
                        "ms": round((time.monotonic() - t) * 1000, 2),
                    }
        outcome = "cancelled" if stop.is_set() else "complete"
    except Stopped:
        outcome = "cancelled"
    except (TimeoutError, httpx.TimeoutException):
        outcome = "timeout"
    except (
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        httpx.HTTPError,
        OSError,
        RuntimeError,
    ):
        outcome = "failed"
    yield {
        "state": outcome,
        "mode": mode,
        "calls": len(done),
        "turns": turns,
        "release": False,
    }
