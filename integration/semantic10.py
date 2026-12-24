"""Local CPU planner. No project, history, attachment or tool output in the semantic prompt."""

import json
import re
import unicodedata

from integration.planner import DENY, PATTERNS, PROCESS, interpret, reject


def messages(text):
    s = unicodedata.normalize("NFKC", text).strip()
    if (
        not 1 <= len(s) <= 240
        or DENY.search(re.sub(r"\s+", "", s.casefold()))
        or not re.fullmatch(r"[\u3400-\u9fffA-Za-z0-9 °μ≤≥<>=%.+\-,;、。/]+", s)
        or re.search(r"[A-Za-z0-9._-]{20}", s)
    ):
        raise ValueError("scope")
    detail = (
        "严格比较（小于、大于）在角色后追加:strict。“禁止超过”表示至多，“禁止小于”表示至少。"
        if re.search(r"\d", s)
        else ""
    )
    return [
        {
            "role": "system",
            "content": """你是本机只读任务规划器。只输出 JSON。goals 正向目标，excluded 否定目标，spans 复制原句中的连续任务短语(保留动词，不含分隔符)，quantities 按原顺序输出每个数值 '量名:标准值:单位:角色'，missing 缺槽。tools 是报告所依赖的专项。没有内容须填 []。
目标词典: gap走线，outline板框，pad_gap焊盘间距，assembly装配，inventory齐套，test测试点，change改版（以上依赖geometry）。evidence引用来源依赖evidence。oxygen残氧，purity氮气纯度，reflow回流，printing印刷，aperture钢网，spi_area面积，spi_height高度，spi_volume体积（以上依赖process）。
量名有oxygen_ppm,foil_mm,zones,speed。角色为target,setting,observation,upper,lower。"""
            + detail
            + """残氧缺单位为oxygen_unit。回流缺温区为zones。
检查板框 -> {"goals":["outline"],"excluded":[],"spans":["检查板框"],"quantities":[],"missing":[],"tools":["geometry"]}
残氧至少20ppm -> {"goals":["oxygen"],"excluded":[],"spans":["残氧至少20ppm"],"quantities":["oxygen_ppm:20:ppm:lower"],"missing":[],"tools":["process"]}""",
        },
        {"role": "user", "content": s},
    ]


def schema():
    def array(values=None):
        item = {"type": "string"}
        if values:
            item["enum"] = values
        return {"type": "array", "items": item, "maxItems": 10}

    goals = sorted(set(PATTERNS) | PROCESS | {"geometry"})
    fields = {
        "goals": array(goals),
        "excluded": array(goals),
        "spans": array(),
        "quantities": array(),
        "missing": array(),
        "tools": array(["geometry", "process", "evidence"]),
    }
    return {
        "type": "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    }


def validate(text, raw):
    def unique(items):
        if len(items) != len(dict(items)):
            raise ValueError("duplicate")
        return dict(items)

    p = interpret(text)
    if p["action"] == "reject":
        return reject()
    result = json.loads(raw, object_pairs_hook=unique)
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())

    def norm(x):
        return re.sub(r"\s+", "", unicodedata.normalize("NFKC", x).casefold())

    def value(r):
        n = str(r["value"]).removesuffix(".0")
        return f"{r['quantity']}:{n}:{r['unit']}:{r['role']}" + (
            ":strict" if r["strict"] else ""
        )

    ok = (
        isinstance(result, dict)
        and set(result) == set(schema()["required"])
        and all(
            type(v) is list and len(v) <= 10 and all(isinstance(t, str) for t in v)
            for v in result.values()
        )
    )
    if ok:
        ok = (
            sorted(result["goals"]) == p["goals"]
            and sorted(result["excluded"]) == sorted(p["excluded"])
            and sorted(result["missing"]) == p["missing"]
            and [norm(z) for z in result["spans"]]
            == [s[i["start"] : i["end"]] for i in p["spans"]]
            and result["quantities"] == [value(r) for r in p["bindings"]]
            and sorted(result["tools"])
            == sorted(set(p["requires"]) & {"process", "geometry", "evidence"})
        )
    if not ok:
        return dict(
            reject(),
            action="clarify",
            missing=["model_conflict"],
            questions=["模型计划与原句证据不一致，请分项说明目标和单位。"],
        )
    p.update(
        planner="Qwen3-1.7B-Q8_0",
        goals=sorted(result["goals"]),
        specialists=sorted(result["tools"]),
    )
    return p
