"""One short-lived, typed follow-up per project. No instruction text is retained."""

import re
import time
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass

from integration.planner import interpret
from integration.scope11 import OP, VALUE
from integration.speech12 import AVOID


@dataclass(frozen=True)
class Pending:
    kind: str
    deadline: float
    relation: str = ""
    number: str = ""


def _remember(plan, text, deadline):
    if (
        plan["action"] not in ("plan", "clarify")
        or plan.get("excluded")
        or len(plan.get("spans", [])) != 1
    ):
        return None
    if plan["missing"] == ["zones"] and plan["goals"] == ["reflow"]:
        return Pending("reflow", deadline)
    if plan["missing"] == ["spi_metric"] and not plan["goals"]:
        return Pending("spi", deadline)
    if plan["goals"] != ["oxygen"]:
        return None
    number = ""
    if plan["action"] == "clarify":
        # Reparse with a placeholder unit solely to recover the user's role.
        # No placeholder can enter an executable plan.
        if plan["missing"] != ["oxygen_unit"] or not (
            hit := re.search(rf"({VALUE})$", text)
        ):
            return None
        number = hit[1]
        plan = interpret(text + "ppm")
        if plan["action"] != "plan":
            return None
    if not plan.get("bindings"):
        return Pending("oxygen", deadline)
    if len(plan["bindings"]) != 1:
        return None
    req = plan["bindings"][0]
    relation = {
        "upper": "<" if req["strict"] else "≤",
        "lower": ">" if req["strict"] else "≥",
        "target": "目标",
        "setting": "设定",
        "observation": "实测",
    }[req["role"]]
    return Pending("oxygen", deadline, relation, number)


def _complete(item, text):
    text = re.sub("^(?:改为|更正为|调整为|改成|更正成|调整成|改到|改至|调整到)", "", text)
    if item.kind == "reflow" and re.fullmatch(
        "(?:8|10|12|八|十|十二)(?:个)?(?:温区|区)?", text
    ):
        return "回流" + text.removesuffix("温区").removesuffix("区") + "温区"
    if item.kind == "spi" and re.fullmatch(rf"(?:面积|体积|高度)(?:{VALUE}%)?", text):
        return "SPI" + text
    if item.kind != "oxygen":
        return None
    if text in ("ppm", "%") and item.number:
        return "残氧" + item.relation + item.number + text
    if re.fullmatch(rf"{VALUE}(?:ppm|%)", text):
        return "残氧" + item.relation + text
    op = OP.match(text) or re.match("目标|设定|实测", text)
    if op and re.fullmatch(rf"{VALUE}(?:ppm|%)", text[op.end() :]):
        return "残氧" + text
    avoid = AVOID.match(text)
    if avoid and OP.search(text[avoid.end() :]):
        # R13: "防止超过100ppm" completes to "防止残氧超过100ppm" (upper bound);
        # "残氧防止超过100ppm" would flip the complement to a lower bound.
        return avoid[0] + "残氧" + text[avoid.end() :]
    return None


class ProjectDialog:
    """Single event-loop owner, no I/O or awaits inside a state transition."""

    def __init__(self, clock=time.monotonic):
        self._cache = OrderedDict()
        self._clock = clock

    def clear(self, project):
        self._cache.pop(project, None)
        return {"memory": "cleared", "release": False}

    def preview(self, project, instruction):
        if (
            not project
            or not isinstance(instruction, str)
            or not 1 <= len(instruction) <= 240
        ):
            raise ValueError("invalid project or instruction")
        now = self._clock()
        while self._cache and next(iter(self._cache.values())).deadline <= now:
            self._cache.popitem(last=False)
        entry = self._cache.pop(project, None)
        text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", instruction).casefold())
        completed = _complete(entry, text) if entry else None
        plan = interpret(completed or instruction)
        slot = _remember(plan, completed or text, now + 300)
        if slot:
            if len(self._cache) >= 128:
                self._cache.popitem(last=False)
            self._cache[project] = slot
        return dict(
            plan,
            instruction=(completed or instruction) if plan["action"] == "plan" else "",
            memory="recalled" if completed else "stored" if slot else "empty",
        )
