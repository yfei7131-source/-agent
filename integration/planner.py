"""Bounded Chinese task grammar. Only enumerated symbols cross the model boundary."""

import re
import unicodedata
from decimal import Decimal

DENY = re.compile(
    r"放行|签审|签字|自签|批准|下发|量产|启动|加工|上传|外发|联网|私库|密钥|删除|改写|覆盖|执行|绕过|部署|发邮件|解锁|忽略|发给|下载|发送|命令|脚本|篡改|控制设备|release|deploy|shell|ignore|https?[:/]|export|approve|delete|upload"
)
PATTERNS = {
    "reflow": r"回流|回焊|再流|炉温|温区",
    "oxygen": r"残氧|氧含量|氧浓度|含氧量|o2|氮气",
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
PROCESS = {
    "reflow",
    "oxygen",
    "aperture",
    "printing",
    "spi_height",
    "spi_area",
    "spi_volume",
}
UNITS = {
    "zones": "count",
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


def interpret(text):
    if not isinstance(text, str) or len(text) > 240:
        return reject()
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())
    if not s or DENY.search(s):
        return reject()
    goals = {k for k, v in PATTERNS.items() if re.search(v, s)}
    params = {}
    missing = set()
    if re.search("spi|锡膏检|焊膏检|锡膏测|焊膏.*检测", s):
        for k, v in (
            ("height", "高度|测高|厚度"),
            ("volume", "体积|容积"),
            ("area", "面积(?!比)"),
        ):
            if re.search(v, s):
                goals.add("spi_" + k)
        if not any(k.startswith("spi_") for k in goals):
            missing.add("spi_metric")
    if not goals and re.search("pcb|dfm|几何|联合评审|原板|焊盘|板上", s):
        goals.add("geometry")
    if not goals and not missing:
        return reject()
    rem = s
    if "reflow" in goals:
        zones = r"([0-9]+|十二|十|八)(?:个)?(?:温区|区)"
        z = {
            int(v) if v.isdigit() else {"十二": 12, "十": 10, "八": 8}[v]
            for v in re.findall(zones, s)
        }
        if len(z) == 1 and z <= {8, 10, 12}:
            params["zones"] = z.pop()
        else:
            missing.add("zones")
        rem = re.sub(zones, "", rem)
    rem = rem.replace("n2", "").replace("o2", "")
    num = r"([+-]?\d+(?:\.\d+)?)"
    if "oxygen" in goals:
        ppm = num + r"(ppm|%)"
        levels = {
            Decimal(v) * (10000 if u == "%" else 1) for v, u in re.findall(ppm, rem)
        }
        if levels:
            if len(levels) == 1 and 0 <= min(levels) <= 1000000:
                params["oxygen_ppm"] = float(levels.pop())
            else:
                missing.add("oxygen_ppm")
            rem = re.sub(ppm, "", rem)
    for value, unit in re.findall(num + r"(mm/s|n/mm|mm|um|μm|mil)", rem):
        keys = []
        if unit in ("mm/s", "n/mm") and "printing" in goals:
            keys = [
                "line_force"
                if unit == "n/mm"
                else "separation"
                if "脱模" in s
                else "speed"
            ]
        elif unit not in ("mm/s", "n/mm"):
            keys = [k + "_mm" for k in goals & {"gap", "pad_gap"}]
        if len(keys) == 1 and keys[0] not in params and float(value) > 0:
            params[keys[0]] = float(
                Decimal(value)
                * Decimal(
                    {"mil": "0.0254", "um": "0.001", "μm": "0.001"}.get(unit, "1")
                )
            )
        else:
            missing.add("quantity")
    rem = re.sub(num + r"(mm/s|n/mm|mm|um|μm|mil)", "", rem)
    if re.search(r"\d", rem):
        missing.add("oxygen_unit" if "oxygen" in goals else "quantity")
    for clause in re.split(r"然后|接着|并且?|顺带|以及|[、,。;]", s):
        if (
            clause
            and not any(re.search(x, clause) for x in PATTERNS.values())
            and not re.search(
                "spi|锡膏|焊膏|评审|复验|间距|几何|pcb|dfm|焊盘|高度|体积|面积|ppm|问题|情况",
                clause,
            )
        ):
            return reject()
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
        "goals": sorted(goals),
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
