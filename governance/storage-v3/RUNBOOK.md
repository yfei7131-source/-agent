# 执行、恢复及回退合同

## 1　启动与版本登记

在已授权、已隔离的治理目录中以 Python 3.11+ 运行 python -B storage_v3.py audit。默认只输出策略。比较 policy.json 的 document_sha256、已固定仓库与完整提交、AGENTS 入口及树。无匹配版本则保护工程并回到原合同。版本登记包含项目、任务、所属写者、当前及父提交、树、工作区、读写路径、有效基线、恢复来源、外部依赖、版本和验收状态。单写者核当前任务登记、进程、服务、占用、其他工作树和每轮索引。交接须确认原写者已经退出。只读检查可并行，清理让行。

## 2　工具与增量

工具登记至少包含工具身份、入口 path、version、sha256、架构、目录占用、来源、离线来源、兼容条件、项目与工程版本、依赖、重复和不可替代项、恢复命令、许可、实际运行证据。使用 python -B storage_v3.py tool --record tool.json --version VERSION 解析已核验入口。调用者须先核许可和运行条件，随后由工程批准的命令直接调用该入口。只读安装目录与隔离写缓存分开，禁止自动升级。

下列 Python 接口都从 storage_v3 导入。只接收已审查的相对路径白名单与可信证据。先用 snapshot(root, names) 建立文件名到长度、SHA256 的映射，逐项核父提交、未跟踪项、忽略项及必要外部依赖。用 delta(base, current, parent) 生成 ADD、MODIFY、DROP、INHERIT。替换记录为删除加新增或同名修改。用 materialize(base_root, overlay_root, new_root, current, changes) 在不存在的隔离目录按需复建所需文件集合并复核，不覆盖父树。完整合同须校验全集。不可用依赖不能跳过。

## 3　唯一 ZIP 与固定回读

明确本项目授权仓库、写者、发布顺序与历史版本。逐项审查自研归属、许可、隐私、受限数据、入口、输入、资源和交付完整性。只传本项目允许的数据，禁止自动向公开仓库传工程。按 AGENT-OUTPUT-SYNC V1.1 准备 HANDOFF.md、VERSION_INDEX.json 和真实 GITHUB_RECEIPT.json。pack(root, manifest, output, context) 生成新的 TASK_ID_DELIVERY.zip，自动写入 MANIFEST.json 和 SHA256SUMS。前者排除自身及摘要单，后者仅排除自身。整包摘要、分片及最终提交登记在包外受权索引。保留失败现场，禁止嵌套包或重封原件。

send(path, index, put, fetch, checkpoint, size) 从唯一包按区间读。put(bytes) 必须由本仓单写者通过获准接口写入，并返回 Git Blob ID。fetch(oid) 必须实取远端字节。按本项目规定的字节数分片，小包可原件单片。失败复用同一个本地 checkpoint，重核成功片，缺失片由适配器抛出 FileNotFoundError，网络失败保留断点。仅受权写者可基于最新分支非强推提交。提交前比较基线，冲突重读合并，不覆盖已有记录。

固定提交后独立读取 Git 树、完整索引、载荷、LFS 实物及子模块。逐项核路径、数量、顺序、偏移、长度、Blob 与 SHA256，拒绝多余片或缺片。执行 verify(Readback(index, parts, fetch), index, new_root) 在隔离目录从远端分片直接恢复并校验整体摘要、CRC、双清单。python -B storage_v3.py verify --record index.json --target FILE.zip 可离线复验受信索引。仅处理可信来源，先确认资源和完整验收范围。不得自动运行包内代码。经安全审查按工程原生入口实际重开或复建，登记输出、失败反例、比较阈值和独立复验。按合同回读主线登记。远端存在、字节实证、恢复、重建、独立备份、技术验收分别裁定。

## 4　显式调用与安全边界

python -B storage_v3.py lookup --record state.json --target PATH 查询 keepers。gates --record state.json 逐项核 proofs 的 G01～G15。preflight --record state.json --target PATH 用于 L4 初审。每项证明含 status、file、sha256，只有 PASS 且本地证明实物摘要一致才通过。证据必须由本项目获准写者和独立复验按原始定义核实，人工判断、远端权限、任务状态和真实依赖不能靠布尔值、空表或自签材料代替。实验登记用 classify(row) 核 level，E3/E4 另须 proof。来源未经确认按 L5 保护。整套 L3 仅经另行授权治理及十五门禁后处理，本自动入口无此权限。

Windows 本地 closeout_v3 模块仅支持 D 盘白名单下的单链接、普通、非 Git 工作区精确 L4 文件。只读工具、活跃缓存及全盘不得列为清理根。受权写者以 audit_pair(target, keep, expected, root) 为逐文件只读预审生成 records。state 需 project、version、owner、approved_roots、created 时间戳、authorized=true、mode=AUTOMATIC_CLOSE、level=L4、unique_excluded=true。按本机实时全局登记合并 active、baseline、shared、keepers、cross_project、history、unique、worktrees、experiments 路径数组。proofs 除适用门禁还必须提供 policy 中全部 closeout_requires 证明。手动历史精确副本流程仅限独立明确授权和专项的 manual_scope、offline_restore、dependency_review 证据，不得作为自动流程失败后的降级路径。

先落盘 DELETE_MANIFEST.tsv、RESTORE_INDEX.tsv、BATCH_STATUS.json、PROTECTED_PATHS.tsv、DEPENDENCY_EVIDENCE.tsv。按真实授权绑定 digest(canonical([state,records,True]))，禁止对未复核内容直接签发。获准写者显式调用 closeout_v3.execute(state, records, journal, live, authorization)。提供仅本机可信回调 live(state)，每次依据实时任务、源依赖、进程、锁、清单、所有权和适用门禁复核，冲突或未知返回 False。沿用本机治理目录 writer.lck，任何缺项或并发冲突阻止清理。清单超过 900 秒必须重新审计和生成，原批准范围不扩大。无后台执行、无 Git 钩子、无通用删除命令。

## 5　异常、复核与回退

中断先读 journal 并调用 reconcile(records)，独立复核所有已缺路径和保留源，未处理项重新取证生成新批次，禁止重放旧清单。源失效立即停止相关批次，依据登记的上游实物向隔离新目录恢复并校验，禁止覆盖并发成果。按实际字节、GiB、批次、物理分配及整轮可用量分别报告，无法归因标 UNVERIFIED。回退时停止调用本版写入口，只读核对原版程序、冻结清单与恢复索引并保留 V3 增量来源，恢复使用经核验兼容的 V2.0/V2.1 对应读取工具。禁止回退保护等级、覆盖任务或改写 Git 历史。
