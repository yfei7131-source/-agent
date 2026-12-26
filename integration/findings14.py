"""Read current deterministic evidence. No generated text or cached authorizations."""
import re
import unicodedata
from collections import Counter

from integration.planner import DENY, interpret

RULES = {
    "gap": {"width", "tracks", "clearance"}, "pad_gap": {"pad_gap"},
    "outline": {"profile"}, "assembly": {"assembly", "placement"},
    "test": {"access"}, "inventory": {"inventory", "files", "trial", "release"},
    "aperture": {"paste", "ratio", "bridge", "volume"},
    "reflow": {"peak", "tal", "ramp"}, "printing": {"speed", "line_force", "separation"},
    "oxygen": {"oxygen"}, "purity": {"purity"},
}
STATUS = {"FAIL": "异常", "BLOCKED": "阻断", "CONFLICT": "冲突", "UNKNOWN": "缺证",
          "REVIEW": "待复核", "PASS": "设计符合"}
PRIORITY = tuple(STATUS)


def findings(report, text, selected):
    normalized = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())
    rows = report["rows"]
    out = {"release": False, "rows": [], "digest": report["sha256"]}
    if DENY.search(normalized):
        return dict(out, answer="只支持查询已生成的评审记录，不能执行该操作。")
    if any(row.get("invalidated") for row in rows):
        return dict(out, answer="有引用已失效，请重新评审后再查看结论。")
    if normalized in ("上次遗留", "上次遗留问题", "重复问题", "还有哪些重复问题"):
        repeated = {item["id"] for item in report.get("priorAttention", [])}
        rows = [r for r in rows if r["id"] in repeated]
        if not rows:
            return dict(out, answer="未找到同版、同计划、同观测下可回查的重复项。不能据此认定已关闭。")
    elif re.search("这项|这一项|该项|选中|这条|这个|为什么|怎么改|如何整改", normalized):
        rows = [r for r in rows if r["id"] == selected]
        if len(rows) != 1:
            return dict(out, answer="请先在报告中选中要解释的检查项。")
    else:
        if re.search("不查|不要|排除|不看|跳过|不用", normalized):
            return dict(out, answer="报告筛选请直接指定要查看的对象，例如「钢网缺什么」。")
        if re.search("来源|引用|依据|证据", normalized):
            approved = sum(bool(r.get("effective")) for r in rows)
            return dict(out, answer=f"当前 {len(rows)} 项中有 {approved} 项绑定有效引用。候选资料不构成批准依据。",
                        rows=[r["id"] for r in rows if r.get("effective")])
        plan = interpret(text)
        if plan.get("action") == "clarify" and plan.get("missing") != ["zones"]:
            return dict(out, answer=" ".join(plan["questions"]))
        groups = set(plan.get("goals", []))
        groups.discard("geometry")
        if groups:
            allowed = set().union(*(RULES.get(k, {k}) for k in groups))
            rows = [r for r in rows if r["rule"] in allowed or
                    ("change" in groups and r.get("ecn") not in (None, "基准", "不可比"))]
        domains = {d for d in ("DFM", "DFA", "DFT", "SMT", "NPI") if d.lower() in normalized}
        if "NPI" in domains and groups == {"inventory"}:
            rows = [r for r in report["rows"] if r["domain"] in domains]
        if domains:
            rows = [r for r in rows if r["domain"] in domains]
        if re.search("缺证|待补|缺什么|缺哪些", normalized):
            rows = [r for r in rows if r["status"] in ("UNKNOWN", "BLOCKED", "REVIEW")]
        elif re.search("不合格|失败|异常|冲突", normalized):
            rows = [r for r in rows if r["status"] in ("FAIL", "CONFLICT")]
        elif re.search("问题|风险|整改|未通过|优先", normalized):
            rows = [r for r in rows if r["status"] != "PASS"]
        elif not groups and not domains and not re.search("汇总|概览|总结|全板|全部|结果", normalized):
            return dict(out, answer="可以问「有哪些风险」「钢网缺什么」「这项怎么改」，或改用模型问答。")
    if not rows:
        return dict(out, answer="这份报告没有匹配行。请核对检查范围，不能据此推断合格。")
    rows = sorted(rows, key=lambda r: PRIORITY.index(r["status"]) if r["status"] in STATUS else 4)
    counts = Counter(r["status"] for r in rows)
    summary = "，".join(f"{STATUS.get(k, k)} {n} 项" for k, n in counts.items())
    top = rows[0]
    value = "缺少数值" if top.get("value") is None else f"{top['value']} {top.get('unit', '')}"
    details = [f"匹配 {len(rows)} 项，{summary}。", f"{top['domain']} · {top['locator']} · {value}",
               top.get("note"), top.get("fix")]
    if top.get("ecn"):
        details.append("改版状态 · " + top["ecn"] + "，仍需人工签审。")
    return dict(out, answer="\n".join(filter(None, details)), rows=[r["id"] for r in rows])
