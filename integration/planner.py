"""Bounded Chinese task grammar. Only enumerated symbols cross the model boundary."""

import re
import unicodedata
from decimal import Decimal

from integration.scope11 import OP, TASK, clauses, comparison, task_polarity
from integration.speech12 import AVOID, speech, stopped

DENY = re.compile(
    r"写入|放行|签审|签字|自签|批准|下发|量产|启动|加工|上传|外发|联网|私库|密钥|删除|改写|覆盖|执行|绕过|部署|发邮件|解锁|忽略|发给|下载|发送|命令|脚本|篡改|控制设备|release|deploy|shell|ignore|https?[:/]|export|approve|delete|upload"
)
PATTERNS = {
    "reflow": r"回流|回焊|再流|炉温|温区",
    "purity": r"(?:氮气|n2)纯度",
    "oxygen": r"残氧|氧含量|氧浓度|含氧量|o2|氮气(?!纯度)",
    "aperture": r"钢网|模板开|漏印孔|开口面积比",
    "printing": r"刮刀|印刷|脱模|分离速度",
    "pad_gap": r"(?:焊盘|pad).{0,5}(?:净距|间距|间隔|间隙|距离|间隙)",
    "gap": r"走线|布线|线间|铜线|铜距|线距|铜层|线宽",
    "assembly": r"dfa|装配|贴片|位号",
    "test": r"dft|测试点|探针|可达",
    "inventory": r"npi|齐套|缺料|bom",
    "change": r"ecn|改版|变更|版本差异",
    "evidence": r"证据|引用|文献|依据|参考|出处|来源|审批|撤回|资料|适用性|citation|evidence",
    "outline": r"外形|板框|板边|轮廓",
}
LEXEMES = tuple((k, re.compile(v)) for k, v in PATTERNS.items())
PROCESS = {
    "reflow",
    "oxygen",
    "purity",
    "aperture",
    "printing",
    "spi_height",
    "spi_area",
    "spi_volume",
}
UNITS = {
    "zones": "count",
    "purity_pct": "%",
    "foil_mm": "mm",
    "spi_height": "%",
    "spi_volume": "%",
    "spi_area": "%",
    "oxygen_ppm": "ppm",
    "pad_gap_mm": "mm",
    "gap_mm": "mm",
    "speed": "mm/s",
    "line_force": "N/mm",
    "separation": "mm/s",
}
SLOTS = {
    "zones": "请指定 8、10 或 12 温区",
    "oxygen_unit": "请给出残氧单位 ppm 或 %",
    "oxygen_ppm": "残氧须为单个 0 至 1000000 ppm 数值",
    "spi_metric": "请选择 SPI 体积、面积或高度",
    "quantity": "请标明数值对应的唯一指标和单位",
}


def reject():
    return {
        "action": "reject",
        "goals": [],
        "params": {},
        "units": {},
        "missing": [],
        "requires": {},
        "questions": ["请仅提交支持的工程检查，不允许写入或放行。"],
        "release": False,
    }


METRIC = {
    "zones": "reflow",
    "purity_pct": "purity",
    "foil_mm": "aperture",
    "oxygen_ppm": "oxygen",
    "gap_mm": "gap",
    "pad_gap_mm": "pad_gap",
    "speed": "printing",
    "line_force": "printing",
    "separation": "printing",
    **{n: n for n in UNITS if n.startswith("spi_")},
}
OBJECT = {
    "speed": "squeegee",
    "line_force": "squeegee",
    "separation": "release",
    "oxygen_ppm": "atmosphere",
    "purity_pct": "nitrogen",
    "foil_mm": "foil",
    "gap_mm": "trace",
    "pad_gap_mm": "pad",
    "zones": "oven",
}


def bind(key, value, role, source, strict=False):
    if type(strict) is not bool or strict and role not in ("lower", "upper"):
        raise ValueError("operator")
    return {
        "object": OBJECT.get(key, "deposit"),
        "process": METRIC[key],
        "quantity": key,
        "value": value,
        "unit": UNITS[key],
        "role": role,
        "source": source,
        "negated": False,
        "strict": strict,
    }


def interpret(text):
    if not isinstance(text, str) or len(text) > 240:
        return reject()
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())
    if not s or DENY.search(s):
        return reject()
    context = speech(s, OP)
    if context:
        identified = {k for k, rule in LEXEMES if rule.search(s)}
        if "spi" in s:
            identified.update(
                "spi_" + k
                for k, v in (("area", "面积"), ("height", "高度"), ("volume", "体积"))
                if v in s
            )
        return stopped(context, identified, len(s))
    goals = set()
    params = {}
    missing = set()
    excluded = []
    bindings = []
    predicates = []
    neg = False
    spi = False
    last = None
    seen = set()
    spans = []
    nominal_limits = set()
    restricted = False
    prev_plain = None
    prev_end = 0
    for index, clause, start, cursor in clauses(s):
        prior_plain, prior_end = prev_plain, prev_end
        prev_plain = None
        prev_end = cursor
        neg = task_polarity(clause, neg)
        if (
            prior_plain
            and neg
            and re.search(
                r"(?:都|均|全部|全都|一律|皆)(?:不|别|勿|没|无|免|不必|不用)",
                clause,
            )
            and re.search(r"[、和与及]$", s[prior_end:start])
        ):
            # R13: a shared negator after a coordinated list retracts every
            # listed item ("走线、焊盘间距都不看"), never just the last one.
            prior_found, prior_index = prior_plain
            goals.difference_update(prior_found)
            excluded.extend(sorted(prior_found - set(excluded)))
            for sp in reversed(spans):
                if sp["index"] == prior_index:
                    sp["goals"] = []
                    sp["negated"] = True
                    break
            last = None
        if (
            len(list(TASK.finditer(clause))) > 1
            and not neg
            or re.search("再查|还要|另查|另外检查", clause)
            and (neg or restricted)
        ):
            missing.add("quantity")
        exclusive = bool(re.search("只|仅", clause)) and (
            not spans or spans[-1]["index"] != index
        )
        if exclusive and goals:
            missing.add("quantity")
        restricted |= exclusive
        found = {k for k, rule in LEXEMES if rule.search(clause)}
        is_spi = bool(re.search("spi|锡膏检|焊膏检|锡膏测|焊膏.*检测", clause))
        if is_spi or (spi and not found):
            for k, v in (
                ("height", "高度|测高|厚度"),
                ("volume", "体积|容积"),
                ("area", "面积(?!比)"),
            ):
                if re.search(v, clause):
                    found.add("spi_" + k)
            if is_spi and not neg and not any(k.startswith("spi_") for k in found):
                missing.add("spi_metric")
        if found or is_spi:
            spi = is_spi or any(k.startswith("spi_") for k in found)
        if not spans or spans[-1]["index"] != index:
            spans.append(
                {
                    "index": index,
                    "start": start,
                    "end": cursor,
                    "negated": neg,
                    "goals": sorted(found),
                }
            )
        if neg:
            excluded.extend(sorted(found - set(excluded)))
            last = None
            continue
        if (
            not found
            and last
            and (
                OP.match(clause)
                or re.match(
                    "目标|设定|实测|观察|上限|下限|至少|至多|不超过|不低于|不小于|不大于|大于|小于|少于|[<>≤≥]",
                    clause,
                )
                or (AVOID.match(clause) and OP.search(clause))
            )
        ):
            found = {last}
            spans[-1]["goals"] = [last]
        if not found and not is_spi:
            if re.search("pcb|dfm|几何|联合评审|原板|焊盘|板上", clause):
                if not goals:
                    found = {"geometry"}
            elif not re.search("评审|复验|问题|情况|间距|高度|体积|面积|ppm", clause):
                return reject()
        goals.update(found)
        last = next(iter(found)) if len(found) == 1 else None
        rem = clause.replace("o2", "").replace("n2", "")
        if "reflow" in found:
            pat = r"([0-9]+|十二|十|八)(?:个)?(?:温区|区)"
            z = [
                int(v) if v.isdigit() else {"十二": 12, "十": 10, "八": 8}[v]
                for v in re.findall(pat, rem)
            ]
            if len(z) == 1 and z[0] in (8, 10, 12) and "zones" not in params:
                params["zones"] = z[0]
                bindings.append(bind("zones", z[0], "setting", f"instruction[{index}]"))
            else:
                missing.add("zones")
            rem = re.sub(pat, "", rem)
        if not re.search(r"\d", rem):
            if OP.search(rem) or AVOID.search(rem):
                missing.add("quantity")
            elif (
                not neg
                and found
                and not re.search("只|仅|都|均|全|目标|设定|实测", clause)
                and not TASK.search(clause)
                and not OP.search(clause)
                and not AVOID.search(clause)
            ):
                prev_plain = (frozenset(found), index)
            continue
        num = r"([+-]?\d+(?:\.\d+)?)(mm/s|n/mm|mm|um|μm|mil|毫米|微米|ppm|%)"
        pairs = list(re.finditer(num, rem))
        if len(pairs) != 1 or re.search(r"\d", re.sub(num, "", rem)):
            missing.add(
                "oxygen_unit" if "oxygen" in found and not pairs else "quantity"
            )
            continue
        raw, unit = pairs[0].groups()
        if len(raw) > 16 or re.match(r"[a-z%/]", rem[pairs[0].end() :]):
            missing.add("quantity")
            continue
        value = Decimal(raw)
        keys = []
        if unit in ("ppm", "%"):
            if "oxygen" in found:
                keys.append("oxygen_ppm")
                if unit == "%":
                    value *= 10000
            if unit == "%":
                if "purity" in found:
                    keys.append("purity_pct")
                keys.extend(k for k in found if k.startswith("spi_"))
        elif unit in ("mm/s", "n/mm"):
            if "printing" in found:
                if unit == "n/mm":
                    keys.append("line_force")
                else:
                    if re.search("脱模|分离", rem):
                        keys.append("separation")
                    if re.search("刮刀|印刷", rem) and not re.search("印刷脱模", rem):
                        keys.append("speed")
        else:
            keys = [k + "_mm" for k in found & {"gap", "pad_gap"}]
            if "aperture" in found and "厚" in rem:
                keys.append("foil_mm")
            value *= Decimal(
                {"mil": "0.0254", "um": "0.001", "μm": "0.001", "微米": "0.001"}.get(
                    unit, "1"
                )
            )
        if len(keys) != 1 or len(found) > 1 or not 0 <= value < 10**9:
            missing.add("quantity")
            continue
        key = keys[0]
        if key == "oxygen_ppm" and value > 1000000:
            missing.add("oxygen_ppm")
            continue
        if (key == "purity_pct" and value > 100) or (
            value == 0
            and key
            not in {"oxygen_ppm", "purity_pct", "spi_height", "spi_volume", "spi_area"}
        ):
            missing.add("quantity")
            continue
        try:
            role, strict, predicate = comparison(rem, pairs[0].start(), pairs[0].end())
        except ValueError:
            missing.add("quantity")
            continue
        if (
            (key, role) in seen
            or role in ("target", "setting")
            and any((key, r) in seen for r in ("target", "setting"))
        ):
            missing.add("quantity")
            continue
        if role in ("upper", "lower") and re.search("上限|下限", rem) and not strict:
            nominal_limits.add(f"instruction[{index}]")
        if predicate is not None:
            predicates.append(
                dict(
                    predicate,
                    quantity=key,
                    source=f"instruction[{index}]",
                    value=float(value),
                    unit=UNITS[key],
                )
            )
        seen.add((key, role))
        if role in ("target", "setting") or key not in params:
            params[key] = float(value)
        bindings.append(bind(key, float(value), role, f"instruction[{index}]", strict))
    if not goals and not missing:
        return reject()
    for key in params:
        by_role = {x["role"]: x for x in bindings if x["quantity"] == key}
        lo, hi = by_role.get("lower"), by_role.get("upper")
        target = by_role.get("target") or by_role.get("setting")
        if (
            lo
            and hi
            and (
                lo["value"] > hi["value"]
                or lo["value"] == hi["value"]
                and (lo["strict"] or hi["strict"])
            )
        ):
            missing.add("quantity")
        if target:
            n = target["value"]
            if (
                lo
                and (n < lo["value"] or lo["strict"] and n == lo["value"])
                or hi
                and (n > hi["value"] or hi["strict"] and n == hi["value"])
            ):
                missing.add("quantity")
    if goals.intersection(excluded):
        missing.add("quantity")
    if not missing and bindings and all(b["role"] == "observation" for b in bindings):
        result = stopped("fact", goals, len(s))
        result["observations"] = bindings
        result["spans"] = spans
        return result
    tasks = {"geometry" for k in goals - PROCESS - {"evidence"}}
    if "evidence" in goals:
        tasks.add("evidence")
    if PROCESS & goals:
        tasks.add("process")
    req = {
        "parse": [],
        "calculate": ["parse"],
        "retrieve": ["parse"],
        "cite": ["calculate", "retrieve"],
        "report": sorted(tasks | {"cite"}),
    }
    for t in sorted(tasks):
        req[t] = ["calculate" if t == "process" else "parse"]
    return {
        "action": "clarify" if missing else "plan",
        "speech": "request",
        "goals": sorted(goals),
        "bindings": bindings,
        "predicates": predicates,
        "nominal_limits": sorted(nominal_limits),
        "spans": spans,
        "excluded": excluded,
        "params": params,
        "units": {k: UNITS[k] for k in params},
        "missing": sorted(missing),
        "questions": [SLOTS[k] for k in sorted(missing)],
        "requires": {} if missing else req,
        "release": False,
    }


def ready(plan, history):
    done = dict(history)
    req = plan["requires"]
    if done.get("parse") == "failed":
        return []
    legal = {
        k for k, parents in req.items() if k not in done and set(parents) <= done.keys()
    }
    if done.get("retrieve") in {"unavailable", "failed"} and "evidence" in legal:
        # Missing source requires an inventory check before citation.
        legal.discard("cite")
    if done.get("calculate") == "failed":
        return []
    return sorted(legal)
