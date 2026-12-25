"""Finite, compositional comparison grammar over normalized instruction spans.

The scope of a prohibition is either an inspection verb or a comparator.
A prohibited strict inequality becomes a closed bound on the opposite side.
Only complete interval syntax can distribute a unit over two endpoints.
"""

import re

from integration.speech12 import AVOID, scope

NEG = r"不允许|不需要|不可以|不能|不得|不可|禁止|严禁|不应|不准|不许|不要|不必|不用|无需|并非|不是|别|勿|不"
NEGATED = re.compile(NEG)
TASK = re.compile(
    rf"(?P<prefix>(?:{NEG})+)(?:再)?(?:检查|检验|核对|核查|查看|查|看|核|复查|复核|评审|分析|审查|检测|审|处理|确认)"
)
BOUND = {
    "upper": {
        True: ("小于", "少于", "低于", "不到", "<"),
        False: ("小于或等于", "小于等于", "至多", "最多", "上限", "≤", "<="),
    },
    "lower": {
        True: ("大于", "超过", "超出", "高于", ">"),
        False: (
            "达到或超过",
            "大于或等于",
            "大于等于",
            "至少",
            "最少",
            "下限",
            "≥",
            ">=",
        ),
    },
}
COMPARISONS = {
    word: (role, strict)
    for role, groups in BOUND.items()
    for strict, words in groups.items()
    for word in words
}
WORDS = "|".join(sorted(COMPARISONS, key=len, reverse=True))
OP = re.compile(rf"(?P<prefix>(?:{NEG})*)(?P<op>{WORDS})")
SYMBOL = r"<=|>=|[<>≤≥]"
VALUE = r"\d+(?:\.\d+)?"
UNIT = r"mm/s|n/mm|mm|um|μm|mil|毫米|微米|ppm|%"
DIM = rf"{VALUE}(?:{UNIT})"
INTERVAL = re.compile(
    rf"(.*?)(?:范围|区间|介于)?(?:为|是|:)?([\[(])({VALUE})({UNIT})?,({VALUE})({UNIT})?([\])])({UNIT})?"
)
BETWEEN = re.compile(rf"(.*?)(?:范围|区间|介于)?({DIM})(?:至|到|~)({DIM})(?:之间)?")
CHAIN = re.compile(rf"({DIM})({SYMBOL})([^\d<>≤≥=]+)({SYMBOL})({DIM})")
INVERSE = {"<": ">", ">": "<", "<=": ">=", ">=": "<=", "≤": "≥", "≥": "≤"}


def negated(prefix):
    return len(NEGATED.findall(prefix)) % 2 == 1


def expanded(clause):
    """Expand ranges only with a single subject and non-ambiguous units."""
    hit = INTERVAL.fullmatch(clause)
    if hit:
        subject, left, a, au, b, bu, right, both = hit.groups()
        if (both and not au and not bu) or (not both and au and bu):
            return [
                subject + (">" if left == "(" else "≥") + a + (au or both),
                subject + ("<" if right == ")" else "≤") + b + (bu or both),
            ]
    hit = BETWEEN.fullmatch(clause)
    if hit:
        subject, a, b = hit.groups()
        return [subject + "≥" + a, subject + "≤" + b]
    hit = CHAIN.fullmatch(clause)
    if hit:
        a, first, subject, second, b = hit.groups()
        return [subject + INVERSE[first] + a, subject + second + b]
    return [clause]


def clauses(s):
    # Keep interval commas intact and offsets in the normalized source.
    text = re.sub(
        r"[\[(][^,\[\]()]*,[^,\[\]()]*[\])]", lambda m: m[0].replace(",", "\0"), s
    )
    result = re.split(
        r"然后|接着|并(?!非)且?|且|顺带|以及|[、,。;和与及]|但(?:是)?|(?=(?:只|仅)(?:查|检|核|看|分析|复))",
        text,
    )
    cursor = 0
    for index, part in enumerate(result):
        if not part:
            continue
        start = text.index(part, cursor)
        cursor = start + len(part)
        raw = s[start:cursor]
        for clause in expanded(raw):
            yield index, clause, start, cursor


CHECK = r"检查|检验|核对|核查|查看|查|看|核|复查|复核|评审|分析|审查|检测|审|处理|确认"


def task_polarity(clause, inherited):
    hit = TASK.search(clause)
    if hit:
        return negated(hit["prefix"])
    if AVOID.match(clause) and OP.search(clause):
        return False
    if re.search(
        r"跳过|排除|取消|^(?:无需|不必|不用|不需要|不要|别)(?!" + WORDS + r")", clause
    ):
        return True
    # R13: verb-object negation ("不做走线检查", "检查免了") and overt positive
    # follow-ups ("改查钢网", "钢网要查", "需要检查") across coordinated clauses.
    if re.match(
        r"^(?:不|别|勿|无需|不必|不用|不需要|不做|不进行|不开展|不实施|免做|免去|免掉|放弃|去掉|删去)",
        clause,
    ) and re.search(CHECK, clause):
        return True
    if re.search(
        rf"(?:{CHECK})?(?:就)?(?:免了|免去|免掉|不查了|不看了|不检了|不做了)$", clause
    ):
        return True
    if re.search(
        r"^(?:改|换|转)(?:为|成)?(?:再)?(?:检查|核查|核对|复核|评审|检测|查|看|核|做)",
        clause,
    ):
        return False
    if re.search(
        rf"(?<![不别勿无非没禁严])(?:需要|需|要|必须|务必|还得|仍需|应当|应该|应)(?:{CHECK})",
        clause,
    ):
        return False
    if re.search("只|仅|改为|^(?:复核|检查|核对|核查|查|看|分析|请查)", clause):
        return False
    return inherited


def comparison(rem, start, end):
    """Return role, openness or fail closed when scope cannot be established."""
    if start and rem[start - 1] in ".+-−×/":
        raise ValueError("malformed number")
    hits = list(OP.finditer(rem))
    # A second comparison must arrive as a separate qualified endpoint.
    if len(hits) > 1 or "==" in rem or re.search(r"[<>≤≥]=+=", rem):
        raise ValueError("multiple comparisons")
    outer = scope(rem, start, end, hits)
    extra = OP.sub("", TASK.sub("", rem))
    if re.search(
        r"均为|分别|范围|区间|或|约|以上|以下|以内|以外|[<>≤≥!]|[≠≮≯≈±]|比.{0,15}[高低大小]|[\[\]()]",
        extra,
    ):
        raise ValueError("ambiguous comparison")
    roles = {
        k
        for k, pattern in {
            "observation": "实测|观测|测得|读数|当前",
            "setting": "设定|设置",
            "target": "目标|期望",
        }.items()
        if re.search(pattern, rem)
    }
    strict = False
    predicate = None
    if hits:
        h = hits[0]
        token = h["op"]
        role, strict = COMPARISONS[token]
        if h.end() <= start:
            if not re.fullmatch(r"(?:为|是|:|=|设为|在)?", rem[h.end() : start]):
                raise ValueError("scope")
        elif (
            h.start() == end
            and token in INVERSE
            and not h["prefix"]
            and h.end() < len(rem)
            and start == 0
        ):
            role, strict = COMPARISONS[INVERSE[token]]
        else:
            raise ValueError("comparison order")
        # Retain the R9 refusal of an unqualified relative comparison.
        if (
            token in ("高于", "低于")
            and not h["prefix"]
            and not outer
            and not re.search("确保|保证|必须|务必", rem[: h.start()])
        ):
            raise ValueError("reference")
        predicate = {
            "symbol": (
                ("<" if strict else "≤")
                if role == "upper"
                else (">" if strict else "≥")
            ),
            "complement": outer != negated(h["prefix"]),
        }
        if predicate["complement"]:
            role = "lower" if role == "upper" else "upper"
            strict = not strict
        roles.discard("target")
        roles.add(role)
    if len(roles) > 1:
        raise ValueError("role")
    return next(iter(roles), "target"), strict, predicate
