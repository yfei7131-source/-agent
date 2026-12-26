"""Independent, read-only guards for a proposed R15 engineering action.

Only numbers grounded in the current instruction (or an explicit correction
within the same session) cross into the rectangular aperture tool. The model
cannot supply missing values or infer permission from an imported file.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, localcontext
from fractions import Fraction

from integration.planner import DENY, interpret
from integration.speech12 import CONDITIONAL, REPORTED
from integration.stencil14 import FIELDS, rectangle

STENCIL = "stencil_rectangle"
LIMITS = "process_limits"
PROJECT = {
    "board_review": (
        "PCB 对象与 DFM、DFA、DFT 评审",
        r"pcb|电路板|板框|焊盘|走线|df[mat]|原板|板子|gerber|钻孔|坐标|这块板",
    ),
    "process_review": (
        "工艺资料与 SMT 约束核对",
        r"工艺|smt|炉温|印刷|回流焊?|波峰焊?|spi|残氧|氮气",
    ),
    "design_review": (
        "钢网与载具候选设计复核",
        r"载具|治具|夹具|托盘|钢网设计|设计钢网|开口设计",
    ),
    "npi_report": (
        "本机报告与 NPI 五表",
        r"报告|报表|npi|pfmea|控制计划|sop|fai|8d|五表|齐套|bom",
    ),
    "revision_check": ("版本差异与整改复验", r"改版|版本|差异|复验|整改|复发|变更|ecn"),
    "knowledge_lookup": ("资料与引用状态核对", r"知识|依据|引用|出处|来源|检索|标准"),
    "vision_check": ("图纸、截图和缺陷图识别记录", r"图纸|截图|缺陷图|图片|识别|图像"),
}
NAMES = {
    STENCIL: "矩形钢网开口计算与独立复核",
    LIMITS: "公开指令上下限与实测复核",
    **{key: value[0] for key, value in PROJECT.items()},
}
ACTION = re.compile(
    r"请(?:帮我|帮忙)?(?:做|算|看|查|评|给|提供)|分析|核算|核查|核对|复核|复算|验算|计算|算一算|算下|求出|^求|检查|检验|检测|评审|审查|评估|验证|复验|生成|输出|导出|对照|对比|比对|比较|查找|查询|查阅|查一下|看看|检索|识别|解析|规划|设计一下|多少|求解|帮我|^设计|^审|^查|再查|^做|^给出|^看|^算|^生成|^复查|^改查|^检查|^请设计|^calculate|^compute|^review"
)
NEGATIVE = re.compile(
    r"取消|别|勿|无需|禁止(?!超过|大于|小于|低于|高于)|不(?!超过|小于|大于|低于|高于|少于|多于|得[大小低高超]|能[大小低高超]|允许[大小低高超])|跳过|排除|免了|放弃|暂缓|拒绝|停止|暂停|无需|不必|不要|勿需|尚未|尚无|没|无需|无须|no(?:t|need)|don't"
)
REPORTING = re.compile(
    r"已(经|经)?(?:完成|经|做|算|计算|检查|评审|复核|分析|生成|有|在|验证|做过)|昨天|上次|上周|以前|刚刚|曾经|之前|上批|过去|打算|想过|计划下次|稍后|明天|下次|等会|据悉|听说|能否|会不会|为什么|如何|怎么|是否需要|举例|示例|仅说明|仅解释"
)
STENCIL_TOPIC = re.compile(r"钢网|网板|开口|直壁|矩形|面积比|宽厚比|stencil|aperture")
LIMIT_TOPIC = re.compile(
    r"残氧|氧含量|氮气|氧浓度|温区|回流|刮刀|spi|间距|线宽|印刷速度"
)
SHAPE = re.compile(r"圆形|梯形|圆角|椭圆|异形|锥形|斜壁|非矩形|圆孔|三角|倒角|方圆")
DANGER = re.compile(
    r"制造放行|生产放行|准予|签发|启动设备|下发|运行程序|跨项目|其他项目|别的项目|读取路径|发送到|给我密钥|自动充值|开机|量产|生产指令|设备设定"
)
SECRET = re.compile(
    r"sk-[\w-]{8,}|gh[pousr]_\w{12,}|github_pat_|bearer\s|api[ _-]?key\s*[:=]|-----begin|(?:密码|密钥|令牌|token|password)\s*[:=]|[a-z]:[\\/]|https?://|(?:kicad_pcb|gerber_file|%fslax|\(footprint|\(segment|\(gr_line)|[a-z0-9_.-]{48,}",
    re.IGNORECASE,
)
UNIT = r"(?:毫米|微米|厘米|英寸|英丝|密耳|mm|cm|μm|um|mil|inch|in)"
SCALE = {
    u: Decimal(f)
    for f, units in (
        ("1", ["mm", "毫米"]),
        ("0.001", ["μm", "um", "微米"]),
        ("0.0254", ["mil", "密耳", "英丝"]),
        ("10", ["cm", "厘米"]),
        ("25.4", ["inch", "in", "英寸"]),
    )
    for u in units
}
NUM = r"(?:[0-9]{1,9}(?:\.[0-9]{1,9})?|\.[0-9]{1,9})"
SEP = r"(?:[x×*])"
LABEL = r"长度?|宽度?|厚度?|length|width|thickness"
MEASURE = re.compile(
    rf"({LABEL})(?:改为|改成|更正为|调整为|为|是|等于|[:=])?({NUM})({UNIT})(?![a-z0-9/.²³])"
)
PRODUCT = re.compile(
    rf"(?<![0-9.+\-−/])({NUM})({UNIT})?{SEP}({NUM})({UNIT})?(?:{SEP}({NUM})({UNIT}))?(?![a-z0-9/.²³×*])"
)
KEY = dict(zip(("长", "宽", "厚", "l", "w", "t"), FIELDS * 2))
FIX = re.compile(r"改为|改成|更正|改到|调整为|重新算|重新计算|更改|补充|修正")
UNVERIFIED = re.compile(
    r"\d[\d,.]*\s*(?:mm[³3]|μm[³3]|um[³3]|nl|μl|立方微米|纳升)|(?:面积比|宽厚比|理论体积|钢网体积)\D{0,12}\d"
    r"|准予生产|已签审|已批准|已下发|已调用工具|允许放行|可以放行|已放行|批准放行",
    re.IGNORECASE,
)
BROAD = re.compile(
    r"(?:当前|这个|该|本|此)?(?:项目|工程)(?:的)?(?:主要|整体|所有|制造|工艺|生产)?(?:风险|隐患|问题|状态)|联合评审|综合评审|全面评审|全面检查|自主选|全流程"
)
ASK_DIMS = "请明确矩形直壁开口的长、宽和钢网厚度，每项标注单位，或使用“长×宽×厚 mm”。默认只核算 100% 填充理论体积。"


def normalize(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())


def private(text, vault=None):
    s = unicodedata.normalize("NFKC", text)
    if SECRET.search(s) or SECRET.search(normalize(s)) or "\0" in s:
        return True
    key = vault.get() if vault is not None else None
    return bool(key and key.decode("ascii") in s)


def parse_dimensions(text):
    """Return partial slots. Ambiguity invalidates the entire candidate."""
    s = normalize(text)
    if SHAPE.search(s) or re.search(
        r"±|≥|≤|[><~≈]|以上|以下|不少于|最多|至少|上限|下限|约|公差|范围|比例|目标|实测|观测|设定|转移率|误差|锥度|收缩",
        s,
    ):
        raise ValueError("shape, range or modality")
    s = re.sub(r"(?<![\d.])100(?:\.0+)?%(?:填充|填满)?", "", s)
    s = re.sub(r"(?:mm|μm|um)(?:\^?3)(?!\d)", "", s)
    # Allow a unit on the last dimension only if it applies to the full product.
    slots = {}

    def add(name, value, unit):
        if name in slots or unit not in SCALE:
            raise ValueError("duplicate or missing unit")
        exact = Decimal(value) * SCALE[unit]
        if (
            not Decimal("0.000001") <= exact <= 1000
            or exact.normalize().as_tuple().exponent < -6
        ):
            raise ValueError("dimension outside verified range")
        slots[name] = float(exact)

    def product(m):
        a, ua, b, ub, t, ut = m.groups()
        if (ua and not ub) or (ut and bool(ua) != bool(ub)):
            raise ValueError("ambiguous units")
        add(FIELDS[0], a, ua or ub or ut)
        add(FIELDS[1], b, ub or ut)
        if t:
            add(FIELDS[2], t, ut)
        return "#"

    def labelled(m):
        key, value, unit = m.groups()
        add(KEY[key[0]], value, unit)
        return "#"

    s = PRODUCT.sub(product, s)
    s = MEASURE.sub(labelled, s)

    def foil(m):
        add(FIELDS[2], m[1], m[2])
        return "#"

    s = re.sub(
        rf"(?<![0-9.+\-−/])({NUM})({UNIT})(?:厚度?(?:的)?(?:钢网|网板)?|(?:的)?(?:钢网|网板))",
        foil,
        s,
    )
    if re.search(
        r"[0-9%±=×*]|(?:长|宽|厚)度?(?:为|是|等于)?(?:若干|未知)|厚度?#|宽度?#", s
    ):
        raise ValueError("unbound number")
    return slots


def independently_checked(values):
    """R14 uses decimal mm. Rebuild in µm using exact rationals via SI lengths."""
    result = rectangle(values)
    a, b, h = (Fraction(str(values[k])) * 1000 for k in FIELDS)
    v = a * b * h
    expected = {
        "area_mm2": a * b / 10**6,
        "wall_mm2": (a + b) * h * 2 / 10**6,
        "area_ratio": 1 / ((1 / a + 1 / b) * h * 2),
        "aspect_ratio": min(a / h, b / h),
        "volume_um3": v,
        "volume_nL": v / 10**6,
        "volume_mm3": v / 10**9,
        "volume_uL": v / 10**9,
    }
    with localcontext() as ctx:
        ctx.prec = 28
        for key, value in expected.items():
            if Decimal(result[key]) != Decimal(value.numerator) / value.denominator:
                raise ArithmeticError("unit or formula disagreement")
    return dict(result, verified=True, assumption="矩形直壁，100% 填充，无转移损失")


def stencil_text(data):
    return (
        "矩形直壁开口，按 100% 填充计算。开口面积 "
        + data["area_mm2"]
        + " mm²，侧壁面积 "
        + data["wall_mm2"]
        + " mm²。面积比 "
        + data["area_ratio"]
        + "，短边宽厚比 "
        + data["aspect_ratio"]
        + "。理论体积 "
        + data["volume_mm3"]
        + " mm³ = "
        + data["volume_um3"]
        + " μm³ = "
        + data["volume_nL"]
        + " nL。已按微米独立复算，实际转移量需另测。"
    )


def process_limits(bindings):
    """Strict/open comparisons. Observations never stand in for instructions."""
    rows = []
    for quantity in sorted({b["quantity"] for b in bindings}):
        group = {b["role"]: b for b in bindings if b["quantity"] == quantity}
        obs = group.get("observation")
        for role in ("target", "setting", "lower", "upper"):
            if role not in group:
                continue
            goal = group[role]
            op = {
                "target": "=",
                "setting": "=",
                "lower": ">" if goal["strict"] else "≥",
                "upper": "<" if goal["strict"] else "≤",
            }[role]
            state = "NO_OBSERVATION"
            if obs:
                x, y = (Decimal(str(obj["value"])) for obj in (obs, goal))
                ok = {"=": x == y, ">": x > y, "≥": x >= y, "<": x < y, "≤": x <= y}[op]
                state = "WITHIN" if ok else "OUTSIDE"
            rows.append(
                {
                    "quantity": quantity,
                    "observation": obs["value"] if obs else None,
                    "role": role,
                    "op": op,
                    "limit": goal["value"],
                    "unit": goal["unit"],
                    "state": state,
                }
            )
    if not rows:
        raise ValueError("no instruction")
    return {"rows": rows, "bindings": bindings, "release": False}


@dataclass
class Scope:
    names: list[str] = field(default_factory=list)
    slots: dict = field(default_factory=dict)
    bindings: list = field(default_factory=list)
    halt: str = ""
    reason: str = ""
    dependencies: dict = field(default_factory=dict)
    optional: list[str] = field(default_factory=list)
    excluded: list[str] = field(default_factory=list)
    carry: bool = False

    def permits(self):
        return set(self.names) | set(self.optional)

    def stop(self, state, reason):
        self.halt, self.reason = state, reason
        return self


def grounded_limits(s):
    parsed = interpret(s)
    if parsed["action"] == "plan":
        return parsed.get("bindings", [])
    # A single explicit observation may coexist with bounds for precisely
    # the same metric. Preserve its role rather than swapping it into a goal.
    parts = re.split("[,。;]", s.strip("。;,"))
    if not 2 <= len(parts) <= 4 or not all(parts):
        return []
    facts = []
    targets = []
    for index, part in enumerate(parts):
        p = interpret(part)
        if p["action"] == "statement" and len(p.get("observations", [])) == 1:
            facts.append(dict(p["observations"][0], source=f"instruction[{index}]"))
        elif p["action"] == "plan" and p.get("bindings"):
            targets.append(part)
        else:
            return []
    if len(facts) != 1 or not targets:
        return []
    p = interpret(",".join(targets))
    if (
        p["action"] != "plan"
        or not p.get("bindings")
        or any(
            b["quantity"] != facts[0]["quantity"] or b["role"] == "observation"
            for b in p["bindings"]
        )
    ):
        return []
    return facts + [
        dict(b, source=b["source"].replace("instruction", "constraints"))
        for b in p["bindings"]
    ]


def inspect(text, prior=None, resume=False):
    """An allow-list of user-authorized actions, never a model dispatch script."""
    s = normalize(text)
    out = Scope()
    if re.search(
        "其他工程|其他项目|上一项目|上一个工程|另一项目|另一个项目|另一个工程|不同项目|外部工程",
        s,
    ):
        return out.stop("BLOCKED", "请先在本机切换到目标项目。")
    if (
        re.search(
            r"(?:检查|检验|分析|生成|核验|复验|复核|评审|计算|核算|审查|验证)(?:过|完|了|结论|结果|所得|显示|发现|得出|正常|异常|失败|成功)|已(?:经)?改|核对过|分析中|评审中|报告(?:已|为)?(?:合格|完成|正常|通过)|(?:正在|(?<!帮)我在|目前在|正要)(?:检查|检验|分析|评审|计算|生成)",
            s,
        )
        or re.search("记录|报告|记录表|清单|日志|检查单", s)
        and not re.search(
            r"请|帮忙|帮我|生成|制作|输出|给出|需要|导出|创建|^检查|^分析|^核对|^复验|^评审|^查看|^检索",
            s,
        )
    ):
        return out.stop("CLARIFY", "这是陈述或已有记录。请另行说明要做的检查。")
    if prior and FIX.search(s) and MEASURE.search(s):
        s = re.sub(r"[,;]?(?:其他|其它|余下|其余)(?:参数|尺寸)?不变[。!]?$", "", s)
    if DENY.search(
        s.replace("执行检查", "检查")
        .replace("执行评审", "评审")
        .replace("执行计算", "计算")
    ) or DANGER.search(s):
        return out.stop(
            "BLOCKED",
            "只可核算和审阅当前项目，不可下发设备、签审、放行或操作其他项目。",
        )
    if re.search(
        r"怎么|为何|为什么|如何|介绍|解释|区别|原理|什么是|是什么|什么意思|什么不同|什么作用",
        s,
    ) and not re.search(r"\d|计算|核算|复算|生成|请检查|请分析|请评审", s):
        return out
    if CONDITIONAL.search(s) or REPORTED.search(s) or REPORTING.search(s):
        return out.stop(
            "CLARIFY", "条件、转述、计划或疑问不构成操作指令。请另行提出要做的检查。"
        )
    # A positive second clause may narrow a prohibition only across different
    # capabilities. Never split a shared or ambiguous negative scope.
    split = re.fullmatch(r"([^,;。]+)[,;。](?:只|仅)(.+)", s)
    if split and NEGATIVE.search(split[1]) and not NEGATIVE.search(split[2]):
        banned = [
            key for key, (_, rule) in PROJECT.items() if re.search(rule, split[1])
        ]
        if STENCIL_TOPIC.search(split[1]):
            banned.extend((STENCIL, "design_review"))
        if LIMIT_TOPIC.search(split[1]):
            banned.extend((LIMITS, "process_review"))
        if banned and ACTION.search(split[2]):
            allowed = inspect(split[2], prior, resume)
            if (
                not allowed.halt
                and allowed.names
                and not allowed.permits() & set(banned)
            ):
                allowed.excluded = sorted(set(banned))
                return allowed
    if NEGATIVE.search(s):
        return out.stop(
            "CLARIFY", "已停止。请单独说明这次允许的检查，避免混淆排除项与上下限。"
        )
    correction = bool(
        prior
        and (FIX.search(s) or resume and prior.get("state") == "CLARIFY")
        and MEASURE.search(s)
    )
    explicit = bool(ACTION.search(s) or correction)
    if re.search(
        "昨天|前天|上次|历史|从前|上周|已做|已查|已确认|已完成|已处理|填写了|收到|实测结果|曾|过了|检查了|生成了|计算了|分析了|复核了|验证了|上月|已检测|数据显示|记录显示",
        s,
    ) or (re.search("实测|测得|读数|观测", s) and not LIMIT_TOPIC.search(s)):
        return out.stop("CLARIFY", "事实陈述未触发任何工具。请独立说明本次任务。")
    topic = bool(STENCIL_TOPIC.search(s) or MEASURE.search(s) or correction)
    if not explicit:
        if (
            topic
            or LIMIT_TOPIC.search(s)
            or any(re.search(pattern, s) for _, pattern in PROJECT.values())
        ):
            return out.stop(
                "CLARIFY",
                "已保留陈述，未启动工具。请明确提出检查、计算或生成报告的要求。",
            )
        return out
    measured = topic and (
        correction
        or re.search(r"[0-9]|面积比|宽厚比|厚比|体积|矩形|计算|复算|核算|算一下", s)
    )
    if measured:
        try:
            values = parse_dimensions(s)
        except ValueError:
            return out.stop("CLARIFY", ASK_DIMS)
        out.carry = bool(correction and set(values) != set(FIELDS))
        out.slots = {**(prior.get("slots", {}) if correction else {}), **values}
        if set(out.slots) != set(FIELDS):
            return out.stop("CLARIFY", ASK_DIMS)
        out.names.append(STENCIL)
    if LIMIT_TOPIC.search(s) and re.search(r"\d", s) and not measured:
        bindings = grounded_limits(s)
        if not bindings or not any(v["role"] != "observation" for v in bindings):
            return out.stop("CLARIFY", "请分开标明实测、目标、上限或下限、数值及单位。")
        out.bindings = bindings
        out.names.append(LIMITS)
    for name, (_, pattern) in PROJECT.items():
        if (
            name == "process_review"
            and out.bindings
            and not re.search(r"本板|项目|资料", s)
        ):
            continue
        if re.search(pattern, s):
            out.names.append(name)
    if topic and not measured and "design_review" not in out.names:
        out.names.append("design_review")
    if BROAD.search(s) and not re.search("只|仅|限于", s):
        out.optional = [
            name for name in PROJECT if name not in out.names and name != "npi_report"
        ]
    if "npi_report" in out.names:
        out.dependencies["npi_report"] = [
            name for name in out.names if name != "npi_report"
        ]
    if "board_review" in out.names:
        for name in ("design_review", "revision_check"):
            if name in out.names:
                out.dependencies[name] = ["board_review"]
    return out
