"""R15 local project orchestrator, optional DeepSeek tool calling, durable checkpoints.

The model controls the sequence of allowed read-only computations. It never
receives a project identifier, an imported document or tool output from a
private project. A successful API call is not an engineering result.
"""

from __future__ import annotations

import asyncio
import json
import re
import sqlite3
import time
from contextlib import closing
from decimal import Decimal

from fastapi import HTTPException, Request

from integration import access13
from integration.intent15 import (
    LIMITS,
    NAMES,
    PROJECT,
    STENCIL,
    UNVERIFIED,
    independently_checked,
    inspect,
    private,
    process_limits,
    stencil_text,
)
from integration.stencil14 import FIELDS, unique

HEX = re.compile("[0-9a-f]{32}")
PLAN = "propose_plan"
MAX_ROUNDS = 9
TIMEOUT = 62
TOOL_TIMEOUT = 30
SYSTEM = (
    "你是只读制造工程助手。根据本次公开意图自行选择工具、顺序或追问，"
    "多目标可先提出工具计划，并随工具反馈修订。实际操作需通过工具。"
    "综合评审时可根据问题自由选择必要的项目工具。若同时要求报告，先做检查再汇总。"
    "不要把事实、目标、约束、禁止条件互换。不得推测未知尺寸，禁止制造放行。"
    "矩形钢网长度、宽度、厚度换为毫米。工具是唯一工程数值依据，最终只讲原理和风险，不复述数字。"
    "项目工具只给状态，详细结果由用户在本机查看；不能宣称已签审、有具体读数、通过或已修改。"
    "工具反馈缺证时说明如何补充，不反复请求。纯问答直接回答。"
)


def catalog():
    """JSON schema for discovery. Authorization is checked again on dispatch."""
    specs = []
    for key, label in {
        PLAN: "按意图提出或修订计划。列出本轮剩余的工具名，不执行。",
        **NAMES,
    }.items():
        props = {}
        if key == STENCIL:
            props = {
                k: {
                    "type": "number",
                    "minimum": 0.000001,
                    "maximum": 1000,
                    "description": unit + "，单位 mm",
                }
                for k, unit in zip(FIELDS, ["长", "宽", "厚"])
            }
        if key == PLAN:
            props = {
                "order": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": len(NAMES),
                    "items": {"type": "string", "enum": list(NAMES)},
                }
            }
        desc = label + "。v15，只读，缺证返回 BLOCKED，参数无效返回 INVALID。"
        if key in PROJECT:
            desc += "仅当前项目，不能传入项目、文件或路径。"
        if key == LIMITS:
            desc += "基于公开输入给出的单位和数值，区分实测、目标与上下限。"
        specs.append(
            {
                "type": "function",
                "function": {
                    "name": key,
                    "description": desc,
                    "parameters": {
                        "type": "object",
                        "properties": props,
                        "required": list(props),
                        "additionalProperties": False,
                    },
                },
            }
        )
    return specs


def dump(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class Journal:
    """Private local state separate from the product budget ledger."""

    def __init__(self, home):
        self.path = home / "agent15.sqlite"
        self.run("""CREATE TABLE IF NOT EXISTS turns(
            project TEXT NOT NULL, session TEXT NOT NULL, token TEXT NOT NULL, body TEXT NOT NULL,
            PRIMARY KEY (project, session, token))""")

    def run(self, sql, args=()):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(sql, args).fetchall()

    def load(self, p, session, token):
        rows = self.run(
            "SELECT body FROM turns WHERE project=? AND session=? AND token=?",
            (p, session, token),
        )
        return json.loads(rows[0][0]) if rows else None

    def recent(self, p, session):
        rows = self.run(
            "SELECT body FROM turns WHERE project=? AND session=? ORDER BY rowid DESC LIMIT 40",
            (p, session),
        )
        return [json.loads(x[0]) for x in reversed(rows)]

    def sessions(self, p):
        rows = self.run(
            """SELECT body FROM turns WHERE rowid IN
            (SELECT MAX(rowid) FROM turns WHERE project=? GROUP BY session)
            ORDER BY rowid DESC LIMIT 50""",
            (p,),
        )
        return [
            {key: t[key] for key in ("id", "session", "text", "state")}
            for (body,) in rows
            for t in [json.loads(body)]
        ]

    def save(self, p, t):
        self.run(
            """INSERT INTO turns VALUES(?,?,?,?)
            ON CONFLICT(project,session,token) DO UPDATE SET body=excluded.body""",
            (p, t["session"], t["id"], dump(t)),
        )

    def recover(self):
        for p, body in self.run(
            "SELECT project,body FROM turns WHERE json_extract(body,'$.state')='RUNNING'"
        ):
            t = json.loads(body)
            t.update(
                state="INTERRUPTED",
                answer="上次中断。请核对未决费用和项目版本后主动续作。",
            )
            self.save(p, t)


def turn(session, token, text="", mode="offline", resume=""):
    return {
        "id": token,
        "session": session,
        "text": text,
        "mode": mode,
        "resume": resume,
        "state": "RUNNING",
        "answer": "",
        "plan": [],
        "steps": [],
        "rounds": [],
        "cost": 0,
        "slots": {},
        "release": False,
        "updated": time.time(),
    }


class Halt(Exception):
    def __init__(self, message, state="BLOCKED"):
        self.message = message
        self.state = state


def ready_order(scope, done):
    left = [name for name in scope.names if name not in done]
    out = []
    while left:
        next_items = [
            name
            for name in left
            if set(scope.dependencies.get(name, [])) <= set(out) | done
        ]
        if not next_items:
            raise Halt("任务依赖存在冲突。")
        out.extend(next_items)
        left = [key for key in left if key not in next_items]
    return out


def parse_call(call):
    try:
        key, cid, raw = (call[k] for k in ("name", "id", "arguments"))
        if (
            not all(isinstance(x, str) for x in (key, cid, raw))
            or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", cid)
            or key not in NAMES
            and key != PLAN
            or len(raw) > 500
        ):
            raise ValueError()
        args = json.loads(
            raw,
            object_pairs_hook=unique,
            parse_float=Decimal,
            parse_constant=lambda _: None,
        )
        fields = list(FIELDS) if key == STENCIL else ["order"] if key == PLAN else []
        if not isinstance(args, dict) or set(args) != set(fields):
            raise ValueError()
        if key == PLAN:
            values = args["order"]
            if (
                not isinstance(values, list)
                or not 1 <= len(values) <= len(NAMES)
                or any(not isinstance(k, str) or k not in NAMES for k in values)
                or len(values) != len(set(values))
            ):
                raise ValueError()
        if key == STENCIL:
            for value in args.values():
                if (
                    type(value) not in (int, Decimal)
                    or not Decimal("0.000001") <= value <= 1000
                ):
                    raise ValueError()
        return key, cid, args
    except (KeyError, TypeError, ValueError, ArithmeticError):
        raise Halt("工具不存在或参数越界，未执行该调用。") from None


def summary(step):
    name, out = step["name"], step["output"]
    if step["state"] != "SUCCESS" or name == PLAN:
        return ""
    if name == STENCIL:
        return stencil_text(out)
    if name == LIMITS:
        values = []
        for item in out["rows"]:
            desc = {"WITHIN": "满足", "OUTSIDE": "超出", "NO_OBSERVATION": "缺实测"}[
                item["state"]
            ]
            observation = item["observation"]
            values.append(
                "{} {} {} {}，{}{}".format(
                    item["quantity"],
                    item["op"],
                    item["limit"],
                    item["unit"],
                    desc,
                    "" if observation is None else "（实测 " + str(observation) + "）",
                )
            )
        return "；".join(values)
    return NAMES[name] + " · " + str(out.get("summary", "结果已保留在本机"))[:600]


class Run:
    def __init__(self, access, journal, local, p, t, history, revision):
        self.a, self.j, self.local, self.p = access, journal, local, p
        self.t, self.history, self.revision = t, history, revision
        self.scope = None
        self.done = set()
        self.visited = set()
        self.model = None
        self.key = None
        self.cloud = t["mode"] == "deepseek"
        self.stopped = False
        self.task = None
        self.seen_ids = set()
        self.plans = 0

    def save(self):
        self.t.update(updated=time.time())
        self.j.save(self.p, self.t)

    def check(self):
        if self.stopped or self.cloud and self.a._cancel.is_set():
            raise Halt("已取消。保留已完成结果和未决费用。", "CANCELLED")
        if self.cloud and (
            self.model != self.a.model()
            or self.key != self.a.vault.get()
            or self.a.engine_mode() != "hybrid"
        ):
            raise Halt("模型、模式或凭据已改变。请检查设置。")

    def cancel(self):
        if self.stopped:
            return
        self.stopped = True
        if self.cloud:
            self.a.cancel()
        if self.task and not self.task.done():
            self.task.cancel()

    def finish(self, state, answer):
        self.t.update(state=state, answer=answer)
        self.save()
        return self.t

    def interpret(self):
        t = self.t
        # No carry-over from offline text into a public question.
        prior = next(
            (
                item
                for item in reversed(self.history)
                if item["mode"] == t["mode"]
                and (not t["resume"] or item["id"] == t["resume"])
            ),
            None,
        )
        if t["resume"] and not prior:
            raise Halt("续作对象不存在、未处于同一项目会话或模式已变化。")
        if t["resume"] and t["text"] in ("继续", "续作", "重新核算"):
            if not prior["text"] or prior["state"] == "SUCCESS":
                raise Halt("请明确本次任务，已完成的操作不会自动重做。", "CLARIFY")
            t["text"] = prior["text"]
        self.scope = inspect(t["text"], prior, bool(t["resume"]))
        t["slots"] = self.scope.slots
        if self.scope.halt:
            raise Halt(self.scope.reason, self.scope.halt)
        if self.scope.optional and not self.cloud:
            # Transparent local fallback, no assertion of model autonomy.
            self.scope.names.extend(self.scope.optional)
            self.scope.optional.clear()
            if "npi_report" in self.scope.names:
                self.scope.dependencies["npi_report"] = [
                    k for k in self.scope.names if k != "npi_report"
                ]
        if self.scope.permits() & set(PROJECT):
            t["revision"] = self.revision(self.p)
        if (
            t["resume"]
            and t["text"] == prior["text"]
            and prior["state"] in ("INTERRUPTED", "CANCELLED", "BLOCKED")
        ):
            if t.get("revision") != prior.get("revision"):
                raise Halt("工程版本已变化，请明确提出改版复验。", "CLARIFY")
            for step in prior["steps"]:
                if step["state"] == "SUCCESS" and step["name"] in self.scope.permits():
                    self.done.add(step["name"])
                    self.visited.add(step["name"])
                    t["steps"].append(dict(step, reused=True))
        t["dependencies"] = self.scope.dependencies
        t["excluded"] = self.scope.excluded
        t["options"] = self.scope.optional
        t["plan"] = [NAMES[name] for name in ready_order(self.scope, self.done)]
        t["planner"] = "awaiting_model" if self.cloud else "local_rules"
        self.save()

    async def dispatch(self, name, args):
        self.check()
        start = time.monotonic()
        scope = self.scope
        if name != PLAN and name not in scope.permits():
            raise Halt("本次指令未授权该工具。未执行越权调用。")
        if name in self.visited:
            raise Halt("工具已调用，已阻止重复执行。")
        deps = set(scope.dependencies.get(name, [])) - self.done
        public = None
        if name == PLAN:
            self.plans += 1
            order = args["order"]
            if self.plans > 2 or set(order) - scope.permits():
                raise Halt("计划越权或重复修订过多。")
            seen = self.done.copy()
            valid = (
                set(order).isdisjoint(self.visited)
                and set(scope.names) <= set(order) | seen
            )
            if scope.optional:
                valid &= bool((set(order) | seen) - {"npi_report"})
                if "npi_report" in order:
                    valid &= order[-1] == "npi_report"
            for item in order:
                valid &= set(scope.dependencies.get(item, [])) <= seen
                seen.add(item)
            if valid:
                self.t.update(plan=[NAMES[item] for item in order], planner="model")
                public = {"state": "SUCCESS"}
            else:
                public = {
                    "state": "INVALID",
                    "reason": "计划需覆盖尚未完成的任务并遵循依赖",
                    "requires": scope.dependencies,
                }
            output = public
        elif name == "npi_report" and scope.optional and not self.done:
            public = output = {
                "state": "INVALID",
                "reason": "先按问题选择并完成项目检查",
            }
        elif deps:
            public = output = {"state": "INVALID", "requires": sorted(deps)}
            args = {}
        elif name == STENCIL:
            if any(Decimal(str(scope.slots[k])) != args[k] for k in FIELDS):
                public = output = {
                    "state": "INVALID",
                    "reason": "尺寸与公开指令不符，先完成毫米换算",
                }
                args = {}
            else:
                args = scope.slots
                output = independently_checked(args)
                public = dict(output, state="SUCCESS")
        elif name == LIMITS:
            output = process_limits(scope.bindings)
            public = {"state": "SUCCESS", "rows": output["rows"]}
        else:
            # A fresh scope and an empty argument dictionary are the only inputs.
            # Local files and local summaries may contain arbitrary private data.
            # Do not pass this object, or any free-form string derived from it,
            # to the model, even if it contains a purported tool instruction.
            def read():
                if self.revision(self.p) != self.t["revision"]:
                    raise Halt(
                        "工程版本已变化，报告未核定。请重新复验。", "INTERRUPTED"
                    )
                if self.stopped:
                    raise Halt("已取消。", "CANCELLED")
                return self.local(self.p, name, {})

            try:
                output = await asyncio.wait_for(asyncio.to_thread(read), TOOL_TIMEOUT)
                if self.revision(self.p) != self.t["revision"]:
                    raise Halt(
                        "工程版本已变化，报告未核定。请重新复验。", "INTERRUPTED"
                    )
                if (
                    not isinstance(output, dict)
                    or output.get("release") is not False
                    or output.get("state") not in ("SUCCESS", "BLOCKED")
                    or len(dump(output).encode()) > 128000
                ):
                    raise ValueError()
            except TimeoutError:
                raise Halt("本机计算超时，已停止后续调用。", "INTERRUPTED") from None
            except (
                ValueError,
                KeyError,
                ArithmeticError,
                OSError,
                HTTPException,
                TypeError,
            ):
                output = {"state": "BLOCKED", "reason": "unavailable", "release": False}
            public = {"state": output["state"]}
        self.check()
        state = public["state"]
        if state != "INVALID" and name != PLAN:
            self.visited.add(name)
            if state == "SUCCESS":
                self.done.add(name)
        if self.cloud and self.t["planner"] == "awaiting_model":
            self.t["planner"] = "model_tools"
        self.t["steps"].append(
            {
                "name": name,
                "input": args,
                "output": output,
                "state": state,
                "version": "15",
                "source": "model" if self.cloud else "local_rules",
                "round": len(self.t["rounds"]),
                "seconds": round(time.monotonic() - start, 4),
            }
        )
        self.save()
        return public

    def messages(self):
        history = [
            t
            for t in self.history
            if t["mode"] == "deepseek"
            and t["state"] == "SUCCESS"
            and t.get("public_reply")
        ][-3:]
        out = [{"role": "system", "content": SYSTEM}]
        for t in history:
            if private(t["text"], self.a.vault) or private(
                t["public_reply"], self.a.vault
            ):
                continue
            out.extend(
                [
                    {"role": "user", "content": t["text"]},
                    {"role": "assistant", "content": t["public_reply"]},
                ]
            )
        public = self.t["text"]
        if self.scope.carry:
            public += "\n本次改口后确认的公开尺寸，单位毫米：" + dump(self.scope.slots)
        if self.done:
            # No file data, revision, session or project identifiers.
            public += "\n续作时已完成只读核对，无需重复：" + ",".join(sorted(self.done))
        out.append({"role": "user", "content": public})
        return out

    async def request(self, i, messages):
        self.check()
        payload = {
            "model": self.model.id,
            "messages": messages,
            "max_tokens": 768,
            "thinking": {"type": "disabled"},
        }
        if self.scope.permits():
            payload.update(tools=catalog(), tool_choice="auto")
        try:
            async with asyncio.timeout(TIMEOUT):
                r = await self.a._request("conversation", i, payload, False)
        except (TimeoutError, asyncio.CancelledError):
            pending = self.a.unresolved()
            if pending:
                self.t["rounds"].append(pending[-1])
                self.save()
            raise
        record = {
            k: r[k]
            for k in (
                "round",
                "attempt",
                "id",
                "state",
                "reserved_micro",
                "cost_micro",
                "usage",
                "seconds",
                "finish",
                "http_status",
                "phase",
                "priceTable",
            )
            if k in r
        }
        self.t["rounds"].append(record)
        self.t["cost"] += r.get("cost_micro", 0)
        self.save()
        self.check()
        if r.get("overrun") or r["state"] != "SUCCESS":
            if r["state"] == "UNKNOWN":
                raise Halt(
                    "请求中断，费用未决。请先核对官方账单，无自动重试。", "INTERRUPTED"
                )
            if r.get("http_status") == 401:
                raise Halt("凭据失效，请在本机设置中换钥。")
            raise Halt(
                "本轮调用未完成，请核对限额、密钥和网络。"
                + str(r.get("http_status", r["state"]))
            )
        return r

    def result(self, answer=""):
        if "revision" in self.t and self.revision(self.p) != self.t["revision"]:
            raise Halt("工程版本已变化，请针对新版本复验。", "INTERRUPTED")
        parts = [line for step in self.t["steps"] if (line := summary(step))]
        missing = [NAMES[k] for k in self.scope.names if k not in self.done]
        missing.extend(
            NAMES[k]
            for k in self.scope.optional
            if k in self.visited and k not in self.done
        )
        if self.scope.optional and not (self.done - {"npi_report"}):
            missing.append("至少一项与问题相关的项目核查")
        if missing:
            parts.append(
                "未完成 " + "、".join(missing) + "。请补齐资料或明确检查要求。"
            )
            return self.finish("BLOCKED", "\n".join(parts))
        if answer and not self.scope.permits():
            self.t["public_reply"] = answer
            return self.finish("SUCCESS", answer)
        if answer:
            if re.search(
                r"\d|[零一二三四五六七八九十百千万亿两]|放行|签审|合格|通过|批准|可生产|已修改|已完成|已生成|已确认",
                answer,
            ):
                self.t["model_text_withheld"] = True
            else:
                parts.append("模型建议（未签审）\n" + answer)
                self.t["public_reply"] = answer
        return self.finish("SUCCESS", "\n".join(parts))

    async def online(self):
        messages = self.messages()
        for i in range(1, MAX_ROUNDS + 1):
            r = await self.request(i, messages)
            calls = r.get("tool_calls", [])
            if r["finish"] == "stop" and not calls:
                answer = r["content"].strip()
                if not answer or private(answer, self.a.vault):
                    raise Halt("未取得可安全显示的模型说明。")
                if not self.scope.permits() and UNVERIFIED.search(answer):
                    raise Halt(
                        "模型回复含未核查的结论。请提交明确的工程计算或核对任务。"
                    )
                return self.result(answer)
            if (
                not self.scope.permits()
                or r["finish"] != "tool_calls"
                or not 1 <= len(calls) <= len(NAMES) + 1
            ):
                raise Halt("模型未返回可核验的完整工具调用。")
            parsed = [parse_call(c) for c in calls]
            ids = [x[1] for x in parsed]
            if (
                len(set(ids)) != len(ids)
                or set(ids) & self.seen_ids
                or any(
                    name != PLAN and name not in self.scope.permits()
                    for name, _, _ in parsed
                )
            ):
                raise Halt("重复标识或工具越权，已停止整个调用批次。")
            self.seen_ids.update(ids)
            messages.append(
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": c["id"],
                            "type": "function",
                            "function": {
                                "name": c["name"],
                                "arguments": c["arguments"],
                            },
                        }
                        for c in calls
                    ],
                }
            )
            for name, cid, args in parsed:
                await asyncio.sleep(0)
                if len(self.t["steps"]) >= len(NAMES) + 5:
                    raise Halt("已达到工具步数上限。")
                public = await self.dispatch(name, args)
                messages.append(
                    {"role": "tool", "tool_call_id": cid, "content": dump(public)}
                )
        raise Halt("已达到轮次上限。请核对结果后决定是否继续。", "INTERRUPTED")

    async def execute(self):
        self.task = asyncio.current_task()
        claimed = False
        try:
            self.interpret()
            if self.cloud:
                if self.a._busy:
                    raise Halt("已有模型请求。")
                if self.a.state() == "PENDING":
                    raise Halt("请先核对未决费用。")
                if self.a.state() != "READY" or self.a.engine_mode() != "hybrid":
                    raise Halt("请在本机设置 DeepSeek 密钥、混合模式和非零个人限额。")
                self.model, self.key = self.a.model(), self.a.vault.get()
                self.t["model"] = self.model.id
                self.a._busy = "agent15"
                claimed = True
                self.a._cancel.clear()
                return await self.online()
            if not self.scope.names:
                raise Halt(
                    "离线可计算钢网、核对工艺约束或检查当前项目。自由问答需主动开启模型。",
                    "CLARIFY",
                )
            for name in ready_order(self.scope, self.done):
                await asyncio.sleep(0)
                args = (
                    {k: Decimal(str(x)) for k, x in self.scope.slots.items()}
                    if name == STENCIL
                    else {}
                )
                await self.dispatch(name, args)
            return self.result()
        except Halt as exc:
            return self.finish(exc.state, exc.message)
        except asyncio.CancelledError:
            return self.finish(
                "CANCELLED" if self.stopped else "INTERRUPTED",
                "已停止，保留已完成结果，未决费用需对账。",
            )
        except TimeoutError:
            return self.finish("INTERRUPTED", "超时，未决费用需对账。无自动重试。")
        except (
            ValueError,
            ArithmeticError,
            TypeError,
            KeyError,
            AttributeError,
            OSError,
            sqlite3.Error,
            RuntimeError,
        ):
            return self.finish("BLOCKED", "输入、核算或存储校验失败，未执行后续步骤。")
        finally:
            self.key = None
            if claimed:
                self.a._busy = None
                self.a._cancel.clear()


def token(value):
    if not isinstance(value, str) or not HEX.fullmatch(value):
        raise HTTPException(422, "无效标识")
    return value


def guard(req):
    h = req.headers
    origin = access13.ORIGIN
    if (
        h.get("host") != origin.split("://", 1)[1]
        or h.get("origin", origin) != origin
        or h.get("sec-fetch-site", "same-origin") not in ("none", "same-origin")
        or req.method != "GET"
        and (
            h.get("origin") != origin
            or h.get("x-mfg") != "local"
            or h.get("content-type", "").split(";")[0].strip() != "application/json"
        )
    ):
        raise HTTPException(403)


async def body(req, fields, optional=()):
    guard(req)
    raw = await req.body()
    if len(raw) > 8192:
        raise HTTPException(413)
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        if not isinstance(data, dict) or not set(fields) <= set(data) <= set(
            fields
        ) | set(optional):
            raise ValueError()
        return data
    except (ValueError, TypeError, RecursionError):
        raise HTTPException(422, "无效请求") from None


def mount(app, project=None, local=None, revision=None):
    if project is None:
        from mfg.api import project
    if local is None:
        from integration.project15 import agent_tool as local
        from integration.project15 import revision_key as revision
    if revision is None:

        def revision(p):
            return ""

    access = app.state.access13
    journal = Journal(access.home)
    journal.recover()
    running = {}
    base = "/api/{p}/r15/agent"

    @app.get(base)
    async def sessions(req: Request, p: str):
        guard(req)
        project(token(p))
        return {"sessions": journal.sessions(p), "tools": catalog(), "release": False}

    @app.get(base + "/{session}")
    async def history(req: Request, p: str, session: str):
        guard(req)
        project(token(p))
        return {"turns": journal.recent(p, token(session)), "release": False}

    @app.post(base + "/{session}/cancel")
    async def cancel(req: Request, p: str, session: str):
        data = await body(req, {"id"})
        project(token(p))
        key = (p, token(session), token(data["id"]))
        if key in running:
            running[key].cancel()
        elif journal.load(*key) is None:
            t = turn(session, key[2])
            t.update(state="CANCELLED", answer="任务在启动前取消。")
            journal.save(p, t)
        return {
            "cancelled": key in running or journal.load(*key)["state"] == "CANCELLED",
            "release": False,
        }

    @app.post("/api/{p}/r15/reconcile")
    async def reconcile(req: Request, p: str):
        data = await body(req, {"attempt", "actual_micro", "confirm"})
        project(token(p))
        if data["confirm"] is not True:
            raise HTTPException(403)
        try:
            return access.reconcile(data["attempt"], data["actual_micro"])
        except ValueError:
            raise HTTPException(409, "账目不处于可核销状态或金额无效。") from None

    @app.post(base)
    async def run(req: Request, p: str):
        data = await body(
            req, {"session", "id", "text", "mode"}, {"resume", "confirm_public"}
        )
        project(token(p))
        session, uid = token(data["session"]), token(data["id"])
        resume = token(data["resume"]) if data.get("resume") else ""
        text, mode = data["text"], data["mode"]
        if (
            not isinstance(text, str)
            or not 0 < len(text.strip()) <= 1500
            or mode not in ("offline", "deepseek")
            or private(text, access.vault)
            or re.search(r"[\ud800-\udfff]", text)
        ):
            raise HTTPException(422, "请仅输入问题，不要输入密钥或原始工程资料。")
        if mode == "deepseek" and data.get("confirm_public") is not True:
            raise HTTPException(403, "须先确认公开输入范围与按轮计费。")
        key = (p, session, uid)
        old = journal.load(*key)
        if old:
            if old["text"] and (
                old["mode"] != mode
                or old["resume"] != resume
                or old["text"] != text.strip()
                and not resume
            ):
                raise HTTPException(409, "本次标识已用于其他指令，请创建新的任务。")
            return old
        if any(other[0] == p for other in running) or len(running) >= 4:
            raise HTTPException(409, "项目任务进行中。")
        t = turn(session, uid, text.strip(), mode, resume)
        r = Run(access, journal, local, p, t, journal.recent(p, session), revision)
        running[key] = r
        try:
            r.save()
            return await r.execute()
        finally:
            running.pop(key, None)
