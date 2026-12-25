# Ω-Agent Manufacturing 研发基线

核查日为 2026-12-22（北京时间）。本文记录当日交付快照与启动环境，后续变更见 [PLAN.md](PLAN.md) 与 [DECISIONS.md](DECISIONS.md)。

## 来源与边界

用户提供的 AGENTS.md 指令明确项目为“关于agent开发”。工作区根目录起初没有 Git 元数据，两个交付包也未附本地提交历史。远端[默认分支核查提交](https://github.com/yfei7131-source/-agent/commit/521f432751dce8299c3c91eb862b37e96ba7e436)与两份交付版本不同。[远端 Issue 检索](https://github.com/yfei7131-source/-agent/issues?q=is%3Aissue)当日未返回结果，已知缺口仍按交付证据记录。沿用[冻结数据基线](https://github.com/yfei7131-source/-agent/blob/2321ab094181b8bdd273fd4bd005bec91e27ab28/governance/DATA_BASELINE_V1.md)，保留项目隔离、人工审核和禁止自动制造放行的要求。

## 已有能力与缺口

| 交付快照（2026-12-22 核查） | 已有能力 | 仍缺什么 |
|---|---|---|
| [R2 软件工程](https://github.com/yfei7131-source/-agent/tree/a04f157662a70e489c1c1a8283876aae26b0a4bb) | [评审和导出](https://github.com/yfei7131-source/-agent/blob/a04f157662a70e489c1c1a8283876aae26b0a4bb/docs/ENGINEERING.md)支持限定格式的双面板、钢网和 NPI 报告。FastAPI 与 React 工作台可检索项目文档。 | [交付方测试记录](https://github.com/yfei7131-source/-agent/blob/a04f157662a70e489c1c1a8283876aae26b0a4bb/evidence/README.md)覆盖合成板，真实模型端到端验证受阻。初始环境缺少 Shapely、sexpdata、defusedxml、pytest 和 Ruff，完整回归待复跑。 |
| [DATA-R45 数据工程](https://github.com/yfei7131-source/-agent/tree/df281c5abb4254828aa474c5e3612dd3a5b22568/manufacturing_data) | [数据库与检索](https://github.com/yfei7131-source/-agent/blob/df281c5abb4254828aa474c5e3612dd3a5b22568/manufacturing_data/R45.md)提供迁移、授权检查、撤回及离线测试。 | 交付包不含私有运行库。[适配器](https://github.com/yfei7131-source/-agent/blob/df281c5abb4254828aa474c5e3612dd3a5b22568/manufacturing_data/cli45.py)仅以模拟行验证，实际跨模块联调和工厂现场验证待做。 |

## 风险最高的未知项

真实评审行能否始终绑定到同项目、适用且授权有效的证据，尤其在资料改版或撤回之后？首先用实际评审输出核对来源、定位和修订版，再用跨项目、过期、撤回及无证据情况验证拒绝行为。规则版本与资料修订版须分开处理。任何检索结果都不能覆盖工程计算或自动批准生产。

## 原件核对

2026-12-22 对附件执行 SHA-256，分别以包内 MANIFEST.json 为逐文件复验依据。此处仅确认上传副本，未独立重组远端归档。

- `upload/MFG_V02_DATA_R45_DELIVERY.zip`  `8334e8ed4af6832d57a10dc59ec32fb9c7e763240cdc76b5c919199463fb1b1c`
- `upload/OMEGA_AGENT_MANUFACTURING_V0.2_DELIVERY.zip`  `34ad4acfb6d8285e84f2fa8e11d2ad05c2d7c3a6093dec802181a7d7959121ad`

[适配器固定的历史 R2](https://github.com/yfei7131-source/-agent/commit/695cd5c344abe7849aee32666215d496e3688b32) 与本轮交付的 R2 提交不同。引用差异只说明需要兼容性测试，尚不能判定接口失效。


## 2026-12-22 · R6 新授权

本轮任务为 MFG-V02-R6。用户已明确授权本项目新会话接替原 R2 会话，独占运行。T0 重新检查同名分支、任务锁、目录、议题及交付记录，已原子占锁。只写隔离工作副本及约定的工程和归档分支。远端公开，私库与原板留在包外，归档和中央判定分列。固定输入见 evidence/r6/inputs.json。中央验收指出离线安装缺依赖、无关待审绑定 446 行、未获批真板适用证据及真实工具链未证。风险最大的未知是独立的人工适用审核和授权端点。第三方正文与私有记录按需只读，未作全库人工审阅。

## R6 执行方复核 · 2026-12-22

核对原件与外置快照后，私库状态由未核变为本机只读验证。获准历史目录中 live 的 133 条来源无一已核。真实原始板只取已有许可的 Sofle 两版与 KB2040 失败边界，未访问其他项目私库。无 kicad-cli、无人工复核和可信模型端点。中央验收待管理窗口。见 docs/R6_RESULTS.md。

## 2026-12-22 · MFG-V02-R7

合同 b021152c80249aa7ef559de9e583c76b48cddd6f 与中央同版 ACCEPTANCE 冻结。项目 1505493218，原 R6 锁与本会话一致。正式合同、入口、评审及历史固定输入见 evidence/r7/preflight.json。原任务保持限定接收，不重启。中央在 Linux 发现 peak_wset 和 Chrome 启动失败后遗留端口。R6 私库 0 已核，缺人工标注；Sofle 缺同版全套制造资料。用户补充授权仅本轮获取可免费使用的本机工具模型和推理程序，总量不超过 2 GiB。允许许可明确的公开板作本机验证。禁止上传原件和正文，保持 HOLD。

### 2026-12-22 · R7 工程复核

R7 实机状态已更新。Windows 和 WSL Ubuntu 24.04 各通过原 220 项与本轮 124 项。真实工具模型在回环通过两意图、取消、超时、断连恢复和离线对比。两套公开工程分立，人工有效来源、受控同版资料和实测不足。工程辅助 PARTIAL，发布 HOLD。

## 2026-12-23 · MFG-V02-R8
单窗串行，继承 R7 冻结工程 f0a533f89236d0ad3e013c3db35df95fc6ef27ae。合同 efc0a8f57b2841edc5f232ab551da74ce97c6bd1，正式入口与 QA 核对完成。模型既有 Qwen3 本机 CPU，只读权重。私有 34 索引、99 待审、无已核。真板两套资料不互补。缺人工、实际网版、ECN、设备与曲线，分项阻断。无制造放行，HOLD。

两平台各 499 项通过。真实回环中央五例已执行，引用正例和完整现场制造双版仍受阻。保持 PARTIAL / HOLD，中央独立验收待执行。

## 2026-12-23 · MFG-V02-R9-R1
R8 工程 a0cefa16645f9782148040fdf3d604c73db92016 原树、回执与包核验见 evidence/r9/t0.json。当前项目窗口经用户确认持锁独占。R1 合同 f30bc0bae59e00831347d5fbb8b8dfcc2be7a283。未知项包括外部盲题、人工批准、齐套双版及签审、设备工艺、视觉权重、云端零费保障。私域正文不读出归档。HOLD。


### R9-R1 结果
工作树冻结候选 4a3446c79d66b855c1e29ed862bb7b18f8a7f119。两平台逐例通过 499+158，真实本机语言和合成读图已实测。云端真实调用、外部独立题源、已批准正例、同产品完整套件、现场测量和人工基准未证。详见 docs/R9_RESULTS.md。


## R10-R1 原轮续接
固定合同 f2f4d17094486073359c6bf0db8acbad90818c3e，R9 已封存。独占同一窗口，隔离目录与外部账本，禁止委派、出域、投产。三检为基线/锁/账本一致，费用及数据零越权，可复算真板与双系统及远端回读。资源实测见 evidence/r10/t0.json。当前无独立题源、签审正例、实测齐套或账户条件证明。


### R10-R1 冻结记录
原工程候选 17d6f43b7b1d66369b140f21afbfe42a59421e2f 已双系统干净复验，各 657+170。外部资料、固定输入、加密凭据与费用账本不入包。费用账本在 0 请求、0 已结和 0 未决时封存。无真实现场签审或独立盲测。

## R11-R1 · 2026-12-25
唯一正式写者为主进程。基线 e67ef473、治理 e2701ca9、规范 bb0f2c20。原件核验、历史链全文摘要、交接隔离实测见 evidence/r11。R10 零请求零未决，仅凭脱敏回执继承，不重开。PQ25 国产本地模型以执行前哈希为准，官方 API 缺独立账户证明。PQ26 Python 3.12/3.14、uv 0.13.7、Node 26、Git 2.56、WSL Ubuntu 24.04 以本机锁和运行记录核可用性，不分发工具。PQ27 12 逻辑核，约 6 GiB 空闲 RAM、Intel 集显、D 盘空闲约 13 GiB。4 研发进程上限，模型串行 CPU，新增磁盘 8 GiB，调用 60/180 秒，外部时限未知。制造 HOLD。

软硬件实测与复现范围见 docs/R11_RUN.md 和 docs/R11_RESULTS.md。费用上限不延伸至归档版。缺口集中在独立授权与标注、同一实物产品签审、设备与检测记录。发布、生产、加工保持 HOLD。


## R12

MFG-V02-R12 · HOLD。abecf40f33f1ba0dc23489016890a26956faa9f1、8a1a3c4b1d39853606bc52941c954a3bc0321214、V1.1 f185e881b14fe36a1f4a1946603e8e62896df334。原工程 3940a80c1fa3b6553c2711304f55e05c422bbe3b。实核原件 509、CRC 512、510/511、登记 39。旧锁已封存。厂商硬停、独立盲题与签审、实际材料设备和独立视觉标注均未证。

已复核源代码与 62 项治理输入索引。两版同名网表误属其他设计。官方 0/6，未开过正式调用，独立检查与现场应用均仍待补。
