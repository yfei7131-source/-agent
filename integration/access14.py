"""R15 personal software limits start at zero in a fresh, local ledger."""

import json
import os
import re
from pathlib import Path
from typing import ClassVar

from integration.access13 import Blocked, UserAccess, worst_cost
from integration.stencil14 import TOOL, execute, unique


class PersonalAccess(UserAccess):
    authorization: ClassVar[dict[str, int]] = {"deepseek": 1_000_000, "qwen": 0}
    round_id = "MFG-V02-R15-LOCAL-DS"
    # Independent from the software spending caps. Not settable by HTTP clients.
    public_questions_allowed = True

    def __init__(self, *, home=None, transport=None):
        root = Path(
            os.environ.get("OMEGA_DATA") or Path.home() / ".omega-manufacturing"
        )
        super().__init__(
            home=home or root / self.round_id,
            caps={"deepseek": 0, "qwen": 0},
            transport=transport,
            ttl=900,
        )

    def unresolved(self):
        # Includes the durable reservation left by a process dying in flight.
        db = self.ledger._connect()
        try:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT attempt,ts,model,round,state,reserved_micro FROM requests "
                    "WHERE state IN ('unknown','reserved') ORDER BY ts"
                )
            ]
        finally:
            db.close()

    def reconcile(self, attempt, actual):
        """User-initiated after comparing the provider's itemized statement."""
        if (
            self._busy
            or self.ledger.sealed()
            or type(actual) is not int
            or not 0 <= actual <= 10**12
            or not isinstance(attempt, str)
            or not re.fullmatch("a-[a-f0-9]{16}", attempt)
        ):
            raise ValueError("reconcile")
        with self.ledger._tx() as db:
            row = db.execute(
                "SELECT reserved_micro FROM requests WHERE attempt=? "
                "AND state IN ('unknown','reserved')",
                (attempt,),
            ).fetchone()
            if not row:
                raise ValueError("not pending")
            state = "settled" if actual <= row[0] else "overrun"
            if state == "overrun":
                db.execute("INSERT OR REPLACE INTO meta VALUES ('overrun','1')")
            db.execute(
                "UPDATE requests SET state=?,settled_micro=?,detail='user_statement' "
                "WHERE attempt=?",
                (state, actual, attempt),
            )
        self.ledger.event("reconciled", f"{attempt}:{actual}")
        return {"attempt": attempt, "state": state, "actual_micro": actual}

    def state(self):
        if self.ledger.sealed():
            return "SEALED"
        if not self.authorization["deepseek"]:
            return "NO_BUDGET"
        if self.ledger.meta("overrun") == "1":
            return "OVERRUN"
        if self.unresolved():
            return "PENDING"
        return super().state()

    def view(self):
        result = super().view()
        result["pending"] = self.unresolved()
        result["publicQuestions"] = self.public_questions_allowed
        for model in result["models"]:
            if not self.authorization[model["provider"]]:
                model.update(enabled=False, note="本轮未授权")
        return result

    def set_key(self, credential):
        if credential and not self.authorization["deepseek"]:
            raise ValueError("no authorization")
        if self._busy:
            self.cancel()
        super().set_key(credential)

    def select_model(self, model_id):
        if self._busy:
            self.cancel()
        super().select_model(model_id)

    def select_mode(self, mode):
        if self._busy:
            self.cancel()
        super().select_mode(mode)

    def limit(self, provider, micro):
        if self._busy:
            self.cancel()
        super().limit(provider, micro)

    def set_proxy(self, url):
        if self._busy:
            self.cancel()
        super().set_proxy(url)

    @staticmethod
    def _usage(usage, max_tokens):
        result = UserAccess._usage(usage, max_tokens)
        hit = result.get("prompt_cache_hit_tokens", 0)
        miss = result.get("prompt_cache_miss_tokens", 0)
        if hit + miss not in (0, result["prompt_tokens"]):
            raise ValueError("cache accounting")
        return result

    def _parse_json(self, raw, payload):
        data = json.loads(raw, object_pairs_hook=unique)
        for choice in data.get("choices", []):
            msg = choice.get("message", {})
            if msg.get("role") != "assistant" or not isinstance(
                msg.get("content") or "", str
            ):
                raise ValueError("malformed role")
            for call in msg.get("tool_calls") or []:
                if call.get("type") != "function":
                    raise ValueError("unsupported tool type")
        return super()._parse_json(raw, payload)

    async def _dispatch(self, attempt, payload, stream, key):
        result = await super()._dispatch(attempt, payload, stream, key)
        # Provider error bodies can contain credential fragments.
        result.pop("reason", None)
        return result

    async def _probe_models(self):
        result = await super()._probe_models()
        result.pop("reason", None)
        return result

    def _check_bounds(self, model, payload):
        if self.unresolved() or self._cancel.is_set():
            raise Blocked("pending_or_stopped")
        bound, _ = super()._check_bounds(model, payload)
        ceiling = worst_cost(model, "peak", bound, payload["max_tokens"])
        if ceiling > self.authorization.get(model.provider, 0):
            raise Blocked("round_cap")
        return bound, ceiling

    async def conversation(self, question, dimensions=None, history=()):
        from integration.intent15 import (
            ASK_DIMS,
            UNVERIFIED,
            independently_checked,
            inspect,
            private,
            stencil_text,
        )

        if private(question, self.vault) or any(
            private(m["content"], self.vault) for m in history
        ):
            return self._blocked("BLOCKED", "请勿提交密钥或工程资料")
        scope = inspect(question)
        if dimensions is not None and scope.halt:
            scope = inspect("请计算" + question)
        if scope.halt and (
            dimensions is None or scope.reason != ASK_DIMS or re.search(r"\d", question)
        ):
            return self._blocked("BLOCKED", scope.reason)
        if dimensions is None and scope.permits():
            return self._blocked(
                "BLOCKED", "请在项目工作台发送此任务，以便保留工程计算和工具轨迹。"
            )
        if self.state() != "READY" or self.engine_mode() != "hybrid":
            return self._blocked(
                "BLOCKED", "请配置 Key、混合模式和非零个人限额，检查是否已封账"
            )
        if self._busy:
            return self._blocked("BLOCKED", "已有请求运行中")
        if dimensions is not None:
            independently_checked(dimensions)
            if scope.slots and dimensions != scope.slots:
                return self._blocked("BLOCKED", "文字尺寸与输入框不符")
        key = self.vault.get()
        model = self.model()
        self._busy = "conversation"
        self._cancel.clear()
        cost = 0
        steps = []

        def fail(reason):
            return {"state": "BLOCKED", "reason": reason, "cost": cost, "steps": steps}

        try:
            messages = [
                {
                    "role": "system",
                    "content": "你是制造业工程助手。只提供建议，不得批准制造。可按用户明确的毫米尺寸调用钢网工具，收到结果后只解释假设与风险，不再复述或换算数字。没有工具时不要声称调用成功。",
                }
            ]
            messages.extend(history)
            if dimensions is not None:
                question += "\n本次确认的参数优先：" + json.dumps(dimensions)
            messages.append({"role": "user", "content": question})
            for turn in (1, 2):
                if (
                    self._cancel.is_set()
                    or self.vault.get() != key
                    or self.model() != model
                    or self.state() != "READY"
                    or self.engine_mode() != "hybrid"
                ):
                    return fail("已停止或配置改变")
                payload = {
                    "model": model.id,
                    "max_tokens": 768,
                    "thinking": {"type": "disabled"},
                    "messages": messages,
                }
                if dimensions is not None and turn == 1:
                    payload.update(tools=[TOOL], tool_choice="auto")
                r = await self._request("conversation", turn, payload, False)
                cost += r.get("cost_micro", 0)
                if self._cancel.is_set():
                    return fail("已停止")
                if r.get("state") != "SUCCESS" or r.get("overrun"):
                    return fail(
                        "请求被阻止或未完成 " + str(r.get("http_status", r["state"]))
                    )
                calls = r.get("tool_calls", [])
                if dimensions is not None and turn == 1:
                    if r["finish"] != "tool_calls" or len(calls) != 1:
                        return fail("未收到唯一工具调用")
                    call = calls[0]
                    try:
                        data = execute(call, dimensions)
                        if any(
                            data[k] != v
                            for k, v in independently_checked(dimensions).items()
                            if k in data
                        ):
                            raise ValueError("mismatch")
                    except (TypeError, ValueError, KeyError, ArithmeticError):
                        return fail("工具名或尺寸不符，已拦截")
                    steps.append(
                        {"name": call["name"], "input": dimensions, "output": data}
                    )
                    messages.extend(
                        [
                            {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": call["id"],
                                        "type": "function",
                                        "function": {
                                            "name": call["name"],
                                            "arguments": call["arguments"],
                                        },
                                    }
                                ],
                            },
                            {
                                "role": "tool",
                                "tool_call_id": call["id"],
                                "content": json.dumps(data),
                            },
                        ]
                    )
                    continue
                if calls or r["finish"] != "stop" or not r["content"].strip():
                    return fail("模型回复不完整")
                content = stencil_text(steps[0]["output"]) if steps else r["content"]
                if not steps and UNVERIFIED.search(content):
                    return fail("缺少独立工程核算，请在项目工作台复核")
                if private(content, self.vault):
                    return fail("隐私拦截")
                return {
                    "state": "SUCCESS",
                    "content": content,
                    "cost": cost,
                    "steps": steps,
                    "rounds": turn,
                }
        finally:
            self._busy = None
            self._cancel.clear()
