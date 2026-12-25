"""Speech act precedes arithmetic. A proposition is not an instruction.

No raw instruction text, equipment command or newly supplied reading is stored.
The comparison grammar must consume *all* tokens around the number. Failure
to identify the scope of a predicate prevents the entire batch from running.
"""

import re

CONDITIONAL = re.compile(
    r"假定|假设|如果|假如|倘若|若|一旦|除非|只要|在.+情况下|(?:ppm|%|mm|mm/s|n/mm)(?:的情况)?时|否则|当.+则|当.+就|当.+再|条件|前提"
)
REPORTED = re.compile(
    r"""["'“”‘’「」『』《》]|转述|据说|(?:说|写|提|指)(?:过|道|着|到|明|出)|原文|声称|表示|文档|手册|说明书|条款|报告(?:中|写|称|要求|显示|为|:)|(?:他|她|厂家|供应商|客户|工程师|同事|师傅)(?:说|称|要求|建议)"""
)
FACT = re.compile(
    r"未|没|已经|曾经|实际|从前|历史|昨天|昨日|上次|上批|本批|刚才|之前|过去|目前|现在|当前|事实|显示|观测到|检测到|测到了|记录显示|(?:已|曾)(?:经|设|调|达|超|高|低|大|小|不|为)|(?:超过|达到|低于|高于|大于|小于)了"
)
MEASURE = re.compile(r"实测|测得|观测|读数|测量结果")
UNCERTAIN = re.compile(
    r"或许|可能|好像|似乎|推测|预计|大概|据估计|未知|能否|是否|会不会|有没有|是不是|难道|不确定|待定"
)
# Scope-taking prevention verbs accept a proposition, not an unqualified value.
AVOID = re.compile(
    r"防止|避免|预防|防范|严防|杜绝|阻止|禁止|严禁|不允许|不要让|不得让|不能让|不让|勿让|别让"
)
QUESTIONS = {
    "fact": "这是事实陈述，不用作设定值，未启动求解或工具。请另行明确所需检查。",
    "conditional": "条件尚未核实。请独立确认条件后，另行提出检查要求。",
    "reported": "转述内容仅供参考。请另行说明本次检查要求。",
    "uncertain": "请明确这是实测事实还是需要核算的工程目标。",
    "scope": "多对象或否定范围不清，请为每项指标分别指明比较方向、数值和单位。",
}


def speech(text, op):
    """A modal context takes precedence over its embedded comparison."""
    text = text.rstrip("。;,!")
    if CONDITIONAL.search(text):
        return "conditional"
    if REPORTED.search(text):
        return "reported"
    if UNCERTAIN.search(text) or (re.search(r"\?|吗|么|呢", text) and op.search(text)):
        return "uncertain"
    if FACT.search(text) or MEASURE.search(text) and op.search(text):
        # Mixed statements and goals must not collapse into one binding.
        if re.search(r"[,;。与及和、]|并(?!未|没|非)|然后|另请", text):
            return "scope"
        return "fact"
    if (
        re.search(
            r"(?:为|是)\d+(?:\.\d+)?(?:%|ppm|mm|mm/s|n/mm|um|μm|毫米|微米)$", text
        )
        and not op.search(text)
        and not re.search(
            "设置|设定|目标|期望|要求|应|需|控制|希望|保持|改为|检查|核查|设为", text
        )
    ):
        return "fact"
    if AVOID.search(text) and re.search("与|及|和|、|且|并", text):
        # A single prevention verb cannot negate an entire conjunction:
        # not (P and Q) is not equivalent to (not P and not Q).
        for m in re.finditer("与|及|和|、|并且?|且", text):
            if AVOID.search(text[: m.start()]) and not re.match(
                r"(?:请|须|务必|必须)?(?:确保|检查|检测|核查|复核|(?:不|严|防|避|禁))",
                text[m.end() :],
            ):
                return "scope"
    return None


def stopped(kind, goals, length):
    fact = kind == "fact"
    return {
        "action": "statement" if fact else "clarify",
        "speech": kind,
        "goals": sorted(goals),
        "spans": [
            {
                "index": 0,
                "start": 0,
                "end": length,
                "goals": sorted(goals),
                "negated": False,
            }
        ],
        "bindings": [],
        "params": {},
        "units": {},
        "excluded": [],
        "missing": [] if fact else ["intent"],
        "requires": {},
        "questions": [QUESTIONS[kind]],
        "release": False,
    }


# Lexical coverage, not a search for a favorable keyword inside free text.
# Tokenize deterministically so long repeated fragments cannot cause backtracking.
ANTECEDENT = re.compile(
    r"请问|请|务必|严格|必须|应当|应该|应|需要|须|需|一定要|要求|要|确保|保证|保持|控制|限制|建议|希望|仅|只|把|让|将|使得|使|为准|为|是|在|的|中|:|="
    r"|查一查|检查|查看|复查|复核|复验|核实|核验|核对|核查|检测|分析|评审|查|看|量测|优化|评估|验证|一下|本次|本轮|单独|同时|重新|帮忙|帮我|先|再"
    r"|确认|改查|改看|改核|改检查|改核对|改核查|改检测|换查"
    r"|目标|期望|设定|设置|实测|测得|观测|读数"
    r"|氮气|纯度|残氧量?|氧含量|氧浓度|含氧量|浓度|含量"
    r"|钢网|模板|箔片|厚度?|开口|漏印孔|刮刀|脱模|分离|印刷|线压力|压力|速度|线力"
    r"|走线|线宽|布线|铜线|铜距|铜层|线距|线间|焊盘|pad|净距|间距|间隔|间隙|距离|之间"
    r"|spi|高度|测高|面积|体积|容积|锡膏|焊膏|检|测"
)
END = re.compile(r"(?:这项请做个复验|请复验|为限|为准|的情况|!)*")


def prevent(prefix):
    """Parse an outer complement independently from local comparator negation."""
    pos = 0
    verb = False
    while pos < len(prefix):
        head = AVOID.match(prefix, pos)
        if head:
            if verb:
                raise ValueError("nested prevention")
            verb = True
            pos = head.end()
            continue
        token = ANTECEDENT.match(prefix, pos)
        if token is None:
            raise ValueError("unrecognized comparison context")
        pos = token.end()
    return verb


def scope(rem, start, end, hits):
    """Disallow unattached negators, trailing exceptions and free modifiers."""
    if hits and hits[0].start() == end:
        if not ANTECEDENT.fullmatch(rem[hits[0].end() :]):
            raise ValueError("unsupported reversed subject")
        return False
    if not END.fullmatch(rem[end:]):
        raise ValueError("trailing context")
    outer = prevent(rem[: hits[0].start() if hits else start])
    if outer and not hits:
        raise ValueError("missing predicate")
    return outer
