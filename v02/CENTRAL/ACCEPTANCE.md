# Ω-Agent Manufacturing · R2 / DATA-R45 中央独立验收与 R6 提案

2026-12-22。裁定 PARTIAL / 限定接收，禁止制造放行。R6 PROPOSED / NOT_DISPATCHED。仅治理记录，原件及工程分支不改。按 [ADA 冻结版](https://github.com/yfei7131-source/-agent/tree/33ec910bff694ca1a72f63b5fef9cb1cf396c9df)（四份全文复核一致）、[自主研发规范](https://github.com/yfei7131-source/-agent/blob/4150b39d1556ba5b2f0c7ee9362815bb1558762e/ZYD_AUTONOMOUS_RD_V1.0.md)、[R2](https://github.com/yfei7131-source/-agent/blob/bfecdc5107fd942de632ee6ad8f65876edf2303c/v02/R2/CONTRACT.md)、[R45](https://github.com/yfei7131-source/-agent/blob/07570065b8ab755a48d82021da014acbe2a6b8f9/v02/DATA_R45/CONTRACT.md)、[数据基线](https://github.com/yfei7131-source/-agent/blob/2321ab094181b8bdd273fd4bd005bec91e27ab28/governance/DATA_BASELINE_V1.md)分列判定。旧交付依原合同核验，未追补独立 SHA256SUMS。未取得独立 Tree SHA，按固定提交逐路径读回。

## 原包与源文件

[逐件 SHA256、字节、远端 Blob、归档回执](VERIFY.json)。每包一片，GitHub API 取回原始二进制，cmp 比对用户附件，重新解压。路径安全、无重名、清单双向覆盖、逐项长度及摘要通过。工程按清单逐路径 base64 解码等价比较及 Git Blob 复算。包内提交指针在封包时产生，另验与外置回执和工程 HEAD 相同。验收范围仅限两包交付路径。

|2026-12-22|归档与附件|CRC|内清单|工程远端逐件|状态|
|---|---|---|---|---|---|
|[R2](https://github.com/yfei7131-source/-agent/tree/205221864ff34140ebd7b11c901144cb5a0f1580/delivery)|327397 B 相同|125/125|124/124|[123/123](https://github.com/yfei7131-source/-agent/tree/a04f157662a70e489c1c1a8283876aae26b0a4bb) 另验 ENGINEERING_COMMIT.txt|原包已核实|
|[R45](https://github.com/yfei7131-source/-agent/tree/75c3044089a8d65ab9d63a56901c040daf9cd86e/delivery/data-r45)|70499 B 相同|36/36|35/35|[34/34](https://github.com/yfei7131-source/-agent/tree/df281c5abb4254828aa474c5e3612dd3a5b22568/manufacturing_data) 另验 ENGINEERING.json|原包已核实|

## 复验与差异

|原始依据（2026-12-22 回读）|交付方记录|中央实核与准入|
|---|---|---|
|[R2 证据](https://github.com/yfei7131-source/-agent/tree/a04f157662a70e489c1c1a8283876aae26b0a4bb/evidence) A–C/E|77/77，真实模型另 1 项受阻|运行 python -B -m pytest -q 缺 pytest，离线锁缺 annotated-doc，未重现安装、前端构建与全回归。需可用锁定依赖和授权端点。|
|R2 D，sequence.json、matrix.json、stencil.json|合成 A/B/C/D|逐件重算输入哈希 56/56。对象重计 DFM 9 TP + 831 TN，钢网 9 TP + 432 TN。B 新增 17，C 候选关闭 17，D 回归 1。四版均 BLOCKED。计数复核不等同重运行解析器。|
|[P40-B 报告](https://github.com/yfei7131-source/-agent/tree/a04f157662a70e489c1c1a8283876aae26b0a4bb/samples/reports)|446 行|429 PASS、17 FAIL。四项抽算间距 0.1 mm、面积比 0.272727、体积 0.0012 mm³、桥宽 0.04 mm 相符。仅合成标尺。|
|[R45 证据](https://github.com/yfei7131-source/-agent/blob/df281c5abb4254828aa474c5e3612dd3a5b22568/manufacturing_data/acceptance.json) A–E|四轨、九库和固定检索集|独立运行 python -B -m unittest test45 得 32/32，python -B verify.py 得 18/18。合成 keyword 和 TF-IDF 各命中及定位 6/6，拒答 3/3。私库未附，实网固定题和逐源权利未独立重跑。|
|R45 G01–08|01 迁移及 CRUD、02 仅标准索引限定通过|03 缺完整封装与版本控制，04 两套板格式均超出 R2 解析范围，05 五条规则待审，06 无现场闭环，07 无真实联调，08 无人工标注。六项部分完成。|

四轨记录为 SMT 27、DFM 21、NPI 35 条索引，其中可检索待审 27/21/29，保守文档族 22/14/12。GitHub 25 条索引、21 项静态适配。按 R3 加本轮窗口的申报数，文档 48/500、人工规则 0/100、上游 21/20、PCB 2/50、真实闭环 0/100、元器件 3/1000、人工问答 0/500。历史其余库存未知。静态审核与生产可用分别计量。

## 联合反例与进度

在独立解压目录 O、M 的父目录用 python -B 运行下方探针。同一无关合成 SMT 来源绑定 446/446 行，均 pending，放行 0。过期、异项目缺源、撤回均拒绝。适配器返回旧 695cd5c3。该接口只证明结构可传，不能证明语义适用；未观察到自动放行。未将此扩展要求追溯为原窗口违约。

以可演示联合评审为范围，采用五个可独立核验的检查项作为本次基线。原件一致、离线数据回归两项已证。软件干净环境复跑受阻、证据适用性反例未闭、真实端到端未证。共 2/5，不折算研发百分比。缺已批准的全项目 WBS 权重，不调整其他项目或通用 Agent 进度。V0.2 联合发布 HOLD。

## R6 系统联合集成建议（未批准）

|顺序|交付与接口|退出检查|
|---|---|---|
|01|独立工作副本固定上述双提交，锁定依赖并记录运行环境|干净安装、前端类型与构建、原 77/32/18 全量回归，失败保留日志|
|02|先固定反例，再加类型化关联表。键含项目、板版、变体、行 ID、规则版本、适用工艺和对象、文档族、修订、定位与摘要。来源状态与规则批准分开|无关来源有效引用 0/446。补独立正例与同名跨项目、待审、缺权、改版、撤回反例。已生成报告标记引用失效|
|03|只读检索服务隔离私库，返回候选、获批引用或缺证。检索不得修改数值和阈值|引入至少一套授权且可解析的真实板和对应可核验资料，先保留不支持格式用例。若需转换，核对层、单位、坐标、网络与对象数，不以改版本号替代|
|04|工作台按异常定位高亮、展示计算与引用，导出四种报告|A–D 样例新增、候选关闭、复发与原输出一致，真实板人工对照。无证据仍能离线计算并明示限制|
|05|授权后验证真实模型多轮、流式取消、失败恢复和项目隔离|取消后无后续执行，外传需同意，无模型可降级。独立复验一条完整上传至改版复查链|
|06|单窗口单包，保留原分支和回退点|新分支、完整归档、双清单和包外回执独立回读。失败停用适配器，保全原数据。正式派发前另行审批和质量审核|

|选项（2026-12-22）|依据与判断|
|---|---|
|优先 CLI 子进程 JSON|[cli45.py](https://github.com/yfei7131-source/-agent/blob/df281c5abb4254828aa474c5e3612dd3a5b22568/manufacturing_data/cli45.py) 可隔离依赖。封装只读白名单和超时，禁任意路径与写命令。|
|备选同进程 SQLite|[store45.py](https://github.com/yfei7131-source/-agent/blob/df281c5abb4254828aa474c5e3612dd3a5b22568/manufacturing_data/store45.py) 可减少进程启动成本。同批样本比较冷启动、p95、内存与拒绝率，只有收益明确且无隔离回退才切换。|

## 离线复验探针

```python
"""Offline central cross-package check. Run from parent of O/ and M/ via python -B probe.py."""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path("M").resolve()))
from test45 import fixture
from store45 import connect
from workflow import Flow
from cli45 import adapter

def probe() -> None:
    with Path("O/samples/reports/P40-B.csv").open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    db = connect(":memory:")
    try:
        store = Flow(db, "sandbox")
        key = "irrelevant"
        store.ingest(fixture(key), "synthetic unrelated source")
        revision = store.source(key)["revision"]
        for row in rows:
            row["source"] = json.loads(row["source"])
        results = [adapter(store, row, key, revision) for row in rows]
        print("rows", len(rows), "unrelated pending bindings", sum(x["status"] == "pending" for x in results),
              "production releases", sum(x["release"] for x in results), "refs", sorted({x["ref"] for x in results}))
        for case, project, rev, expected in [
            ("stale", store, "stale", ValueError),
            ("foreign_missing", Flow(db, "foreign"), revision, PermissionError),
            ("withdrawn", store, revision, PermissionError),
        ]:
            if case == "withdrawn":
                store.withdraw(key)
            try:
                adapter(project, rows[0], key, rev)
            except expected as error:
                print(case, "rejected", str(error))
            else:
                raise AssertionError(case)
    finally:
        db.close()

if __name__ == "__main__":
    probe()
```
