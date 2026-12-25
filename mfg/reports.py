import csv
import json
from io import BytesIO, StringIO

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.shared import Pt
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

NOTICE = "DEMO 工程辅助 · 禁止制造放行 · 文件评审不代表实物验证"
FLOW = [
    (
        "来料与制板",
        "线路、孔径、孔环、板边",
        "短路或开路",
        "工程",
        "核对制板能力，截面和导通抽检",
    ),
    (
        "印刷",
        "开口与钢网厚度",
        "连锡、少锡或空洞",
        "工艺",
        "复核分窗及局部减薄方案，首件核对钢网图",
    ),
    (
        "SPI",
        "印刷高度、体积和偏移",
        "漏印或偏印",
        "质量",
        "采集首件 SPI 体积与分布，按批准限值判定",
    ),
    (
        "贴装",
        "位号、极性及吸取中心",
        "错件、偏移",
        "工艺",
        "复核程序和替代料，逐位号核对首件",
    ),
    ("回流", "温度曲线与润湿", "虚焊或立碑", "工艺", "实测热电偶曲线与首件焊点"),
    ("AOI/AXI", "桥连与隐藏焊点", "短路、空洞", "质量", "AOI 复判，QFN 另做 AXI 核验"),
    ("测试", "导通和功能", "功能失效", "测试", "记录夹具版本与逐板测试结果"),
    ("整机装配", "结构接口及公差", "干涉或装配受力", "结构", "核对三维结构与装机试配"),
]


def action(rule, note):
    if "热焊盘" in note:
        return 1, "复核 QFN 分窗，比较缩窗与增加排气通道，SPI 后 AXI 查空洞"
    if "小型无源" in note:
        return 1, "比较两端对称缩窗与调整厚度，SPI 核对两端锡量，首件查立碑"
    if rule in (
        "mask",
        "bridge",
        "coverage",
        "shift",
        "missing",
        "extra",
        "areaRatio",
        "aspect",
        "volume",
    ):
        return 1, "细间距核对桥宽，比较缩窗与错列分窗，SPI 核偏移，首件 AOI 查桥连"
    if rule in (
        "part",
        "package",
        "dnp",
        "side",
        "assembly",
        "pos",
        "angle",
        "position",
        "bom",
        "qty",
        "duplicate",
    ):
        return 3, "对照受控 BOM、坐标和庭院复核"
    return 0, "补齐受控源文件，复核尺寸及制板能力并复算"


def npi(result, previous):
    meta = result["meta"]
    rev = meta[1]
    ok = (
        previous
        and previous["meta"][::2] == meta[::2]
        and previous["policy"] == result["policy"]
    )
    old = {i["ID"]: i for i in previous["issues"]} if previous else {}
    issues = []
    live = {r["id"]: r for r in result["rows"]}
    for key in sorted(
        set(old)
        | {k for k, r in live.items() if r["status"] in ("FAIL", "BLOCKED", "UNKNOWN")}
    ):
        r = live.get(key)
        prior = old.get(key)
        if not r:
            issues.append(dict(prior, 状态="不可比", 复验版=rev))
            continue
        missing = any(result["inventory"][s]["status"] != "OK" for s in r["source"])
        if prior:
            missing = missing or any(
                result["inventory"][s]["status"] != "OK" for s in prior["证据"]
            )
            missing = missing or set(prior["证据"]) != set(r["source"])
            missing = missing or (
                prior.get("原件定位") is not None
                and prior["原件定位"] != r.get("identity")
            )
        if (
            r["status"] in ("UNKNOWN", "BLOCKED", "N/A")
            or missing
            or (prior and not ok)
        ):
            state = "不可比"
        elif r["status"] == "PASS":
            state = "候选解决"
        elif not prior:
            state = "新增"
        elif prior["状态"] == "候选解决":
            state = "回归"
        else:
            state = "持续"
        i, fix = action(r["rule"], r["note"])
        phase, ctq, effect, owner, method = FLOW[i]
        issues.append(
            {
                "ID": key,
                "原件定位": r.get("identity"),
                "状态": state,
                "严重度": "待核" if state == "不可比" else "高",
                "工序": phase,
                "依据": r["version"] + " " + r["rule"],
                "证据": r["source"],
                "对象": r["object"],
                "位置": r["xy"],
                "值": r["value"],
                "判据": f"{r['op']} {r['limit']} {r['unit']}",
                "影响": effect,
                "建议": fix,
                "角色": owner,
                "验证": method,
                "初版": prior["初版"] if prior else rev,
                "复验版": rev,
            }
        )
    gaps = [
        "结构与装配公差",
        "受控工艺参数及工厂能力",
        "产能与节拍",
        "实物钢网、SPI、首件及试产验证记录",
    ]
    tables = {
        "齐套表": [
            {
                "资料": k,
                "版本": rev,
                "状态": v["status"],
                "对象数": v["count"],
                "证据": v.get("sha256", "缺失"),
                "说明": v.get("error", ""),
            }
            for k, v in result["inventory"].items()
        ]
        + [{"资料": g, "版本": rev, "状态": "待补"} for g in gaps]
    }
    changes = []
    if previous:
        for k, v in result["inventory"].items():
            prior = previous["inventory"].get(k, {})
            if prior.get("sha256") != v.get("sha256"):
                changes.append(
                    {
                        "文件": k,
                        "旧版": previous["meta"][1],
                        "新版": rev,
                        "原哈希": prior.get("sha256"),
                        "新哈希": v.get("sha256"),
                    }
                )
    tables["工程变更"] = changes or [{"说明": "无前版或无文件变化"}]
    for name in [
        "工艺流程",
        "关键质量特性",
        "PFMEA草案",
        "控制计划",
        "首件检查",
        "试产检查",
    ]:
        items = []
        for j, (phase, ctq, effect, role, method) in enumerate(FLOW, 1):
            item = {
                "步骤": j,
                "工序": phase,
                "特性": ctq,
                "责任角色": role,
                "问题ID": [i["ID"] for i in issues if i["工序"] == phase],
            }
            if name == "PFMEA草案":
                item.update(
                    潜在后果=effect, 根因="待调查", 评分="未评估", 预防检测=method
                )
            elif name != "工艺流程":
                item.update(
                    方法=method,
                    限值="待受控文件确认",
                    异常处理="隔离并提交工程复核",
                    记录="待填",
                )
            items.append(item)
        tables[name] = items
    tables["问题追踪"] = issues or [{"ID": "无已检出问题", "状态": "仍需补证"}]
    tables["准入建议"] = [
        {
            "阶段": stage,
            "建议": "BLOCKED · 补证后人工评审",
            "缺口": gaps,
            "问题数": len(issues),
        }
        for stage in ("EVT", "DVT", "PVT", "MP")
    ]
    tables["检查明细"] = result["rows"]
    tables["对象索引"] = [
        {"ID": k, "几何": v} for k, v in result["objects"].items()
    ] or [{"ID": "缺失"}]
    tables["规则"] = [
        {
            "规则": k,
            "判据": v,
            "来源": result["policy"]["source"],
            "版次": result["policy"]["version"],
            "公差": result["policy"]["tolerance"],
        }
        for k, v in result["policy"]["rules"].items()
    ]
    return {
        "issues": issues,
        "tables": tables,
        "gate": "BLOCKED",
        "notice": NOTICE,
        "gaps": gaps,
    }


def clean(v):
    if isinstance(v, (float, int)):
        return v
    s = (
        json.dumps(v, ensure_ascii=False)
        if isinstance(v, (dict, list))
        else str(v if v is not None else "—")
    )
    s = "".join(c for c in s if ord(c) >= 32)
    return "'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s


def export(result, kind):
    tables = result["tables"]
    rows = result.get("rows", [])
    n = sum(r["status"] in ("FAIL", "PASS") for r in rows)
    info = (
        (
            "原生设计辅助评审 · 禁止制造放行 · 未核实物"
            if result.get("native")
            else NOTICE
        )
        + " | "
        + " / ".join(result["meta"])
        + f" | mm · 有效 {n} · 剔除或待核 {len(rows) - n} | "
        + result.get("manifest", "")
    )
    buffer = BytesIO()

    def matrix(items):
        keys = list(dict.fromkeys(k for item in items for k in item))
        return [keys] + [[clean(item.get(k)) for k in keys] for item in items]

    if kind == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.title = "评审"
        ws.append([info])
        ws.append(["检查条数（含待核）", "=COUNTA('检查明细'!A:A)-1"])
        for name, items in tables.items():
            ws = wb.create_sheet(name)
            for line in matrix(items):
                ws.append(line)
            ws.freeze_panes = "B2"
            ws.auto_filter.ref = ws.dimensions
            for c in ws[1]:
                c.font = Font(color="FFFFFF", bold=True)
                c.fill = PatternFill("solid", fgColor="214956")
                ws.column_dimensions[c.column_letter].width = 26
        wb.save(buffer)
    elif kind == "docx":
        doc = Document()
        sec = doc.sections[0]
        sec.orientation = WD_ORIENT.LANDSCAPE
        sec.page_width, sec.page_height = sec.page_height, sec.page_width
        doc.styles["Normal"].font.size = Pt(9)
        doc.add_heading("NPI · " + str(result["meta"][0]), 0)
        doc.add_paragraph(info)
        for name, items in tables.items():
            doc.add_heading(name, 1)
            if name in ("检查明细", "对象索引"):
                doc.add_paragraph("详见同版 Excel · " + name + "，按 ID 关联")
                continue
            keys, *lines = matrix(items)
            if len(keys) > 8:
                for line in lines:
                    doc.add_paragraph(
                        "  |  ".join(f"{k} {v}" for k, v in zip(keys, line))
                    )
            else:
                t = doc.add_table(rows=0, cols=len(keys))
                t.style = "Table Grid"
                for line in [keys, *lines]:
                    for c, x in zip(t.add_row().cells, line):
                        c.text = str(x)
        doc.save(buffer)
    elif kind in ("md", "csv"):
        out = StringIO(newline="")
        w = csv.writer(out)
        if kind == "csv":
            for line in matrix(rows):
                w.writerow(line + ["评审范围" if line[0] == "id" else clean(info)])
        else:
            import html

            out.write("# " + html.escape(info) + "\n")
            for name, items in tables.items():
                out.write("\n## " + name + "\n\n")
                for i, line in enumerate(matrix(items)):
                    out.write(
                        "| "
                        + " | ".join(
                            html.escape(str(v)).replace("|", "\\|") for v in line
                        )
                        + " |\n"
                    )
                    if i == 0:
                        out.write("|" + "---|" * len(line) + "\n")
        return out.getvalue().encode("utf-8-sig")
    else:
        raise ValueError("未知格式")
    return buffer.getvalue()
