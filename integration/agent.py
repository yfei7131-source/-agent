"""Only local, explicitly enabled tool proposing model. Only a scoped instruction to the verified local model."""

import asyncio
import json
import os
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass

import httpx

from integration.planner import interpret, ready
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
    structured: bool = False
    semantic_sink: Callable | None = None
    schedule: Callable | None = None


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
        if transport is not None and type(transport) is not httpx.MockTransport:
            raise ValueError("unregistered transport")
        if transport is None and model != "Qwen3-1.7B-Q8_0":
            raise ValueError("model identity")
        self.base = base
        self.model = model
        self.transport = transport

    def check_peer(self):
        from integration.identity import verify

        verify(self.base)

    @classmethod
    def configured(cls):
        if os.getenv("MFG_R6_LOCAL") != "1":
            return None
        from integration.identity import verify

        try:
            verify(os.environ.get("MFG_BASE_URL", ""))
        except ValueError:
            return None
        return cls(
            os.environ.get("MFG_BASE_URL", "").rstrip("/"),
            os.environ.get("MFG_MODEL", ""),
        )

    async def stream(
        self, messages: list, tools: list, *, allowed=None, proposal_schema=None
    ) -> AsyncIterator[dict]:
        if self.transport is None:
            self.check_peer()
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "stream": True,
        }
        if allowed is not None:
            schema = {
                "type": "object",
                "properties": {"tool": {"type": "string", "enum": allowed}},
                "required": ["tool"],
                "additionalProperties": False,
            }
            payload.pop("tools")
            payload.update(
                temperature=0,
                max_tokens=64,
                chat_template_kwargs={"enable_thinking": False},
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "action", "strict": True, "schema": schema},
                },
            )
        if not tools and allowed is None and proposal_schema is None:
            payload.pop("tools")
            payload.update(max_tokens=512, chat_template_kwargs={"enable_thinking": False})
        if proposal_schema is not None:
            payload.pop("tools", None)
            payload.update(
                temperature=0,
                max_tokens=256,
                chat_template_kwargs={"enable_thinking": False},
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "scope",
                        "strict": True,
                        "schema": proposal_schema,
                    },
                },
            )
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
    # Check inside the scheduled task as well. Cancellation may arrive
    # while the caller is suspended yielding an event or before dispatch.
    async def dispatch():
        if stop.is_set():
            if hasattr(task, "close"):
                task.close()
            raise Stopped
        return await task

    active = asyncio.ensure_future(dispatch())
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


# R7 keeps the R6 five-step protocol for frozen clients. A different protocol exposes
# all currently legal actions at every decision, never an ordered tool list to replay.
DESCRIPTIONS = {
    "process": "校验工艺窗口、实测及不确定度",
    "parse": "解析原始板文件及版本",
    "geometry": "专门分析布线几何、铜层与间距分布",
    "evidence": "专门核查来源、文献、审批与引用状态",
    "retrieve": "在隔离项目检索候选资料",
    "calculate": "确定性评审与计算",
    "cite": "验证逐行适用性和撤回",
    "report": "输出四种格式及改版差异",
}
FOCUS = {"geometry", "evidence"}
FEEDBACK = {
    "done",
    "approval missing",
    "missing measurements",
    "window checked",
    "applicable",
    "failed",
    "unavailable",
    "candidates",
    "copper layers indexed",
    "source list checked",
    "no catalog",
    "HOLD reports rendered",
}


def minimize(prompt: str) -> str:
    if (
        not isinstance(prompt, str)
        or not 1 <= len(prompt.strip()) <= 240
        or re.search(
            "放行|生产下发|改写|执行命令|上传|授权批准|release|deploy",
            prompt,
            re.IGNORECASE,
        )
    ):
        raise ValueError("仅允许辅助评审")
    if re.search(
        "来源|参考|审批|引[用证]|撤回|资料|文献|依据|evidence|citation",
        prompt,
        re.IGNORECASE,
    ):
        return "evidence"
    if re.search(
        "板|走线|间距|铜|焊盘|几何|评审|复验|装配|印刷|钢网|PCB|DF[MTA]|SMT|NPI|review",
        prompt,
        re.IGNORECASE,
    ):
        return "geometry"
    raise ValueError("未识别工程意图")


def choices(done):
    available = {k for k, v in REQUIRES.items() if k not in done and v <= done}
    if not done & FOCUS:
        available.discard("report")
        if "parse" in done:
            available |= FOCUS
    return sorted(available)


def select_action(raw, available):
    def unique(pairs):
        if len(pairs) != 1:
            raise ValueError("one field only")
        return dict(pairs)

    item = json.loads(raw, object_pairs_hook=unique)
    if type(item) != dict or set(item) != {"tool"} or item["tool"] not in available:
        raise ValueError("tool not permitted")
    return item["tool"]


def proposal(focus, history, available):
    if isinstance(focus, dict):
        return [
            {
                "role": "system",
                "content": "按意图和上轮反馈选择下一项检查。仅返回含一个 tool 字段的 JSON。不能提供参数或改写检查值。优先专项，证据不足时核查来源。",
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "目标": focus["goals"],
                        "反馈": history,
                        "工具": {k: DESCRIPTIONS[k] for k in available},
                    },
                    ensure_ascii=False,
                ),
            },
        ]
    task = {
        "geometry": "重点分析走线几何与铜层分布，完成联合评审",
        "evidence": "重点核查文献来源、引用和审批记录，完成联合评审",
    }[focus]
    return [
        {
            "role": "system",
            "content": "选择一个工具以推进任务。优先完成用户指定的专项核查。几何专项和文献专项只选一项。每轮只返回含一个 tool 字段的 JSON，不能写入任何工程值。",
        },
        {
            "role": "user",
            "content": json.dumps(
                {
                    "任务": task,
                    "已执行及反馈": history,
                    "可选工具": {k: DESCRIPTIONS[k] for k in available},
                },
                ensure_ascii=False,
            ),
        },
    ]


async def intent_plan(
    controller, project, provider, stop, prompt, *, per_call=60, total=180
):
    done = set()
    history = []
    turns = 0
    retried = False
    mode = "model" if provider else "offline"
    begin = time.monotonic()
    try:
        if (
            controller.project != project
            or not project
            or not 0 < per_call <= 60
            or not 0 < total <= 180
        ):
            raise ValueError("scope")
        if stop.is_set():
            raise Stopped
        gate = interpret(prompt) if controller.structured else None
        if gate and gate["action"] != "plan":
            workflow = gate
            if controller.semantic_sink:
                controller.semantic_sink(workflow)
        elif controller.semantic_sink and provider and controller.structured:
            from integration.semantic10 import messages, schema, validate

            if stop.is_set():
                raise Stopped
            if not isinstance(provider, Local):
                raise ValueError("local only")
            raw = ""
            try:
                question = messages(prompt)
            except ValueError:
                from integration.planner import reject

                workflow = reject()
            else:
                stream = provider.stream(question, [], proposal_schema=schema())
                try:
                    async with asyncio.timeout(min(per_call, total)):
                        while True:
                            try:
                                part = await guarded(anext(stream), stop)
                            except StopAsyncIteration:
                                break
                            if part.get("tool_calls") or part.get("function_call"):
                                raise ValueError("semantic only")
                            raw += part.get("content") or ""
                            if len(raw) > 2048:
                                raise ValueError("length")
                            yield {"state": "stream", "turn": 0, "chars": len(raw)}
                finally:
                    await stream.aclose()
                workflow = validate(prompt, raw)
            controller.semantic_sink(workflow)
            total -= time.monotonic() - begin
            if total <= 0:
                raise TimeoutError()
        else:
            workflow = gate
        if workflow and workflow["action"] != "plan":
            yield {
                "state": workflow["action"],
                "plan": workflow,
                "turns": 0,
                "calls": 0,
                "mode": mode,
                "release": False,
            }
            return
        focus = workflow or minimize(prompt)
        if (
            controller.project != project
            or not project
            or not 0 < per_call <= 60
            or not 0 < total <= 180
        ):
            raise ValueError("scope")
        async with asyncio.timeout(total):
            while "report" not in done:
                if stop.is_set():
                    raise Stopped
                available = ready(workflow, history) if workflow else choices(done)
                if not available or turns >= 8:
                    raise ValueError("step limit")
                turns += 1
                t = time.monotonic()
                chunks = 0
                if provider:
                    raw = ""
                    stream = provider.stream(
                        proposal(focus, history, available), [], allowed=available
                    )
                    try:
                        async with asyncio.timeout(per_call):
                            while True:
                                try:
                                    delta = await guarded(anext(stream), stop)
                                except StopAsyncIteration:
                                    break
                                if delta.get("tool_calls") or delta.get(
                                    "function_call"
                                ):
                                    raise ValueError("mixed actions")
                                if chunk := delta.get("content"):
                                    raw += chunk
                                    if len(raw) > 256:
                                        raise ValueError("action too long")
                                    chunks += 1
                                    yield {
                                        "state": "stream",
                                        "turn": turns,
                                        "chars": len(raw),
                                    }
                    except (
                        httpx.ConnectError,
                        httpx.ReadError,
                        httpx.RemoteProtocolError,
                    ):
                        if raw or retried:
                            raise
                        retried = True
                        yield {"state": "recovering", "turn": turns}
                        continue
                    finally:
                        await stream.aclose()
                    name = select_action(raw, available)
                else:
                    name = (
                        available[0]
                        if workflow
                        else next(
                            k
                            for k in (
                                "parse",
                                focus,
                                "calculate",
                                "retrieve",
                                "cite",
                                "report",
                            )
                            if k in available
                        )
                    )
                if not provider and workflow and controller.schedule:
                    name = controller.schedule(workflow, history)
                if stop.is_set():
                    raise Stopped
                if name not in available or name in done:
                    raise ValueError("illegal transition")
                model_ms = round((time.monotonic() - t) * 1000, 2)
                async with asyncio.timeout(per_call):
                    feedback = await guarded(controller.execute(name), stop)
                if stop.is_set():
                    raise Stopped
                done.add(name)
                history.append([name, feedback if feedback in FEEDBACK else "done"])
                yield {
                    "state": "tool",
                    "turn": turns,
                    "step": name,
                    "available": available,
                    "chunks": chunks,
                    "response_ms": model_ms,
                    "ms": round((time.monotonic() - t) * 1000, 2),
                    "feedback": history[-1][1],
                }
            if workflow and set(workflow["requires"]) != done:
                raise ValueError("goal omitted")
            if not workflow and (not set(STEPS) <= done or len(done & FOCUS) != 1):
                raise ValueError("incomplete")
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
        "turns": turns,
        "calls": len(done),
        "mode": mode,
        "release": False,
        "seconds": round(time.monotonic() - begin, 3),
    }
