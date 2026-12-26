"""R14 has no authority to spend R13's balance or operate on its ledger."""
from pathlib import Path

from integration.access13 import Blocked, UserAccess, worst_cost


class PersonalAccess(UserAccess):
    authorization = {"deepseek": 0, "qwen": 0}
    round_id = "MFG-V02-R14"
    # Independent from the software spending caps. Not settable by HTTP clients.
    public_questions_allowed = False

    def __init__(self):
        super().__init__(home=Path.home() / ".omega-manufacturing" / self.round_id)

    def state(self):
        if self.ledger.sealed():
            return "SEALED"
        if not self.authorization["deepseek"]:
            return "NO_BUDGET"
        return super().state()

    def view(self):
        result = super().view()
        result["publicQuestions"] = self.public_questions_allowed
        for model in result["models"]:
            if not self.authorization[model["provider"]]:
                model.update(enabled=False, note="本轮未授权")
        return result

    def set_key(self, credential):
        if credential and not self.authorization["deepseek"]:
            raise ValueError("no authorization")
        super().set_key(credential)

    def _check_bounds(self, model, payload):
        bound, _ = super()._check_bounds(model, payload)
        ceiling = worst_cost(model, "peak", bound, payload["max_tokens"])
        if ceiling > self.authorization.get(model.provider, 0):
            raise Blocked("round_cap")
        return bound, ceiling

    async def conversation(self, question):
        # Single plain-text question. Never accept a board, transcript, retrieved
        # document, endpoint, tool schema or project identifier from the caller.
        if not self.public_questions_allowed or not self.authorization["deepseek"]:
            return self._blocked("NO_AUTHORIZATION")
        if self.state() != "READY" or self.engine_mode() != "hybrid":
            return self._blocked("NOT_READY")
        if self._busy:
            return self._blocked("BUSY")
        model = self.model()
        if model.provider != "deepseek":
            return self._blocked("PROVIDER")
        self._busy = "conversation"
        self._cancel.clear()
        try:
            payload = {
                "model": model.id, "max_tokens": 512, "thinking": {"type": "disabled"},
                "messages": [
                    {"role": "system", "content": "只解释通用概念。无工程数据，无工具权限，不能批准生产。"},
                    {"role": "user", "content": question},
                ],
            }
            result = await self._request("conversation", 1, payload, False)
            if self._cancel.is_set():
                return self._blocked("CANCELLED")
            if (result.get("state") != "SUCCESS" or result.get("overrun")
                    or result.get("finish") != "stop" or result.get("tool_calls")):
                return self._blocked("INCOMPLETE")
            return {"state": "SUCCESS", "content": result["content"], "cost": result["cost_micro"]}
        finally:
            self._busy = None
            self._cancel.clear()
