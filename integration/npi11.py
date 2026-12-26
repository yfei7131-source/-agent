"""One immutable design snapshot per export. No close or release transition."""

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

FORMS = {
    "PFMEA": (
        "过程失效模式分析",
        "潜在后果",
        "潜在原因（待验证）",
        "严重度 S",
        "频度 O",
        "探测度 D",
        "改进后评价",
    ),
    "SOP": ("作业指导书", "核对顺序", "准备材料", "操作与记录", "异常停点", "复核人"),
    "Control": (
        "控制计划",
        "控制特性",
        "检测方法",
        "样本与频次",
        "异常反应",
        "控制计划批准",
    ),
    "FAI": (
        "首件检验",
        "设计记录值",
        "单位",
        "要求或限制",
        "量具编号",
        "实测值",
        "检验结论",
    ),
    "8D": (
        "异常整改跟踪",
        "D1 团队",
        "D2 现象",
        "D3 遏制建议",
        "D4 根因证据",
        "D5 纠正建议",
        "D6 验证结果",
        "D7 防复发",
        "D8 批准",
    ),
}
RISKS = {
    "DFM": (
        "开短路或装配干涉",
        "制板工程",
        "原生 DRC、板框及截面记录",
        "核对铜距、板框连续性及板厂能力",
    ),
    "DFA": (
        "错装、漏装或反装",
        "装配工程",
        "受控 BOM 与贴装坐标",
        "逐位号核封装、面别、角度及禁装位",
    ),
    "DFT": (
        "探针干涉或漏测",
        "测试工程",
        "探针包络与测试点表",
        "核可达性、间距及网络覆盖",
    ),
    "stencil": (
        "锡量不足或桥连",
        "钢网工程",
        "实物厚度及开口测量",
        "比对孔壁面积、锡量和桥宽",
    ),
    "SMT": (
        "印刷偏差或焊点缺陷",
        "工艺工程",
        "设备、批次及首件检测记录",
        "逐项复算材料设备交集及测量不确定度",
    ),
    "NPI": (
        "错版投料或未验证变更",
        "项目质量",
        "齐套清单与签审变更单",
        "核对版次、来源摘要、复验与签审",
    ),
}
HEAD = (
    "检查 ID",
    "对象",
    "定位",
    "设计核查",
    "风险",
    "控制措施",
    "责任岗位",
    "证据状态",
    "复验要求",
    "改版对照",
    "规则版本",
    "签审（待补）",
)


def route(r):
    if (
        r.get("release") is not False
        or not r["rows"]
        or any(x.get("invalidated") for x in r["rows"])
    ):
        raise ValueError("需重新评审")
    if len({x["id"] for x in r["rows"]}) != len(r["rows"]):
        raise ValueError("重复对象")
    gaps = [x for x in r["rows"] if x["status"] != "PASS"]
    return [
        (k, "HOLD", v)
        for k, v in [
            ("资料审核", "核对 PCB、CAM、钻孔、BOM、坐标、实物钢网及 ECN"),
            ("可行性", f"{len(gaps)} 项非 PASS，逐对象核对工艺与设备能力"),
            ("试产准备", "物料批号、量具校准、首件计划待补"),
            ("异常与整改", "隔离受影响对象，提交原因证据和受控变更"),
            ("复验", "同源同口径重测并保留复发记录"),
            ("量产准入", "独立质量签审待补，禁止加工及制造放行"),
        ]
    ]


def record(row, kind, i):
    risk, owner, method, control = RISKS[row["domain"]]
    fix = row.get("fix") or control
    check = f"{method} · {control}"
    values = [
        row["id"],
        row["object"],
        row["locator"],
        row["status"],
        risk,
        fix,
        owner,
        row.get("evidence") or "待补",
        check,
        row.get("ecn") or "不可比",
        row["version"],
        None,
    ]
    stop = "暂停流转，隔离并通知" + owner
    extras = {
        "PFMEA": [risk, None, None, None, None, None],
        "SOP": [i, method, control, stop, None],
        "Control": [row["rule"], method, "待签审", stop, None],
        "FAI": [row.get("value"), row.get("unit"), row.get("limit"), None, None, None],
        "8D": [owner + " / 质量", row["note"], stop, None, fix, None, None, None],
    }
    return values + extras[kind]


def workbook(r, kind):
    stages = route(r)
    title, *extra = FORMS[kind]
    book = Workbook()
    book.properties.creator = "Omega Manufacturing"
    ws = book.active
    ws.title = kind

    def line(sheet, vals, bg, fg="203850", bold=False, height=48):
        sheet.append([str(x) if x is not None and x != "" else None for x in vals])
        for cell in sheet[sheet.max_row]:
            if cell.value is not None:
                cell.data_type = "s"
            cell.font = Font(name="Microsoft YaHei", size=10, color=fg, bold=bold)
            cell.fill = PatternFill("solid", fgColor=bg)
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.row_dimensions[sheet.max_row].height = height

    labels = HEAD + tuple(extra)
    for idx, val in enumerate(
        [
            f"{title}   /   {kind}   ·   HOLD   |   工程草案，实测及签审空栏待补",
            "  /  ".join(r["meta"]),
            "PCB SHA256   " + r["sha256"],
        ],
        1,
    ):
        line(ws, [val], "15324C", "FFFFFF" if idx != 2 else "8CE7D4", True, 26)
        ws.merge_cells(start_row=idx, start_column=1, end_row=idx, end_column=6)
    line(ws, labels, "10726C", "FFFFFF", True, 32)
    for i, row in enumerate(r["rows"], 1):
        line(ws, record(row, kind, i), "F0F6F7" if i % 2 else "FFFFFF", height=84)
        for cell in ws[ws.max_row]:
            if cell.value is None:
                cell.fill = PatternFill("solid", fgColor="FFF0CE")
    for i, v in enumerate(labels, 1):
        ws.column_dimensions[get_column_letter(i)].width = (
            36 if i in (6, 9) or i > 12 else 21
        )
    ws.freeze_panes = "C5"
    ws.auto_filter.ref = "A4:" + get_column_letter(len(labels)) + str(ws.max_row)
    ws.sheet_view.showGridLines = False
    gate = book.create_sheet("阶段与前提")
    line(gate, ["阶段", "状态", "复核要求"], "15324C", "FFFFFF", True, 28)
    for i, stage in enumerate(stages):
        line(gate, stage, "F0F6F7" if i % 2 else "FFFFFF")
    for col, width in zip("ABC", [22, 16, 68]):
        gate.column_dimensions[col].width = width
    if idx := r.get("index15"):
        source = book.create_sheet("齐套与复验")
        line(source, ["版本 SHA256","对象","状态","技术证据","签审"], "15324C","FFFFFF",True,26)
        entries = [(k, "待核", str(v)) for k,v in idx["attachments"].items()]
        entries.append(("CAM",idx["cam"]["state"],str(idx["cam"].get("profile",{}))))
        entries.extend((x,"UNKNOWN","待补原件与责任复核") for x in idx["missing"])
        entries.extend((x["id"],x["tag"],str(x["old"])+" → "+x["current"]) for x in r["changes15"]["items"])
        for obj,status,proof in entries:
            line(source,[r["sha256"],obj,status,proof,None],"F0F6F7")
        for col,width in zip("ABCDE",[35,32,18,56,18]):
            source.column_dimensions[col].width=width
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
