# Ω-Agent Manufacturing 研发决策

2026-12-22 · 本轮仅建立工作流文档。以下接口为后续提案，尚未实施或联调。

## 范围与目录

- 根目录保存 AGENTS.md、CONTEXT.md、PLAN.md、DECISIONS.md，方便交接时核对事实、验收项与决策依据。
- `upload/` 原包、`O/` 软件和 `M/` 数据模块均只读，保留原始交付证据。后续获准后仅在独立工作副本的 `integration/` 与 `tests/integration/` 编写适配器及回归测试，私有库留在仓库外。
- 沿用[冻结基线](https://github.com/yfei7131-source/-agent/blob/2321ab094181b8bdd273fd4bd005bec91e27ab28/governance/DATA_BASELINE_V1.md)和[合并合同](https://github.com/yfei7131-source/-agent/blob/07570065b8ab755a48d82021da014acbe2a6b8f9/v02/DATA_R45/CONTRACT.md)，避免重复派单或追溯改写验收条件。

## 接口备选

| 核查日期 | 方案与原始依据 | 取舍 |
|---|---|---|
| 2026-12-22 | [CLI 子进程输出 JSON](https://github.com/yfei7131-source/-agent/blob/df281c5abb4254828aa474c5e3612dd3a5b22568/manufacturing_data/cli45.py) | 优先验证。隔离双方依赖，限定 search 与 r2 操作，逐次启动有额外成本。 |
| 2026-12-22 | [进程内只读 SQLite](https://github.com/yfei7131-source/-agent/blob/df281c5abb4254828aa474c5e3612dd3a5b22568/manufacturing_data/store45.py) | 备选。可复用连接，但需验证导入路径、运行环境与连接生命周期，仅在同样本实测获益后切换。 |

## 数据契约与批准

- 输入绑定项目、领域、[实际评审行](https://github.com/yfei7131-source/-agent/blob/a04f157662a70e489c1c1a8283876aae26b0a4bb/mfg/review.py)、来源 ID 和预期修订。策略版本与文档修订分别保存，避免旧适配器引用被误认成当前工程版本。
- 输出保留行 ID、策略版本、来源 ID、文档版次与修订、定位、摘要及审核状态，始终禁用生产放行。缺证、撤回、越权、跨项目或修订不符均拒绝绑定，待核记录仅供人工检查。
- [公开包未附真实采集库](https://github.com/yfei7131-source/-agent/blob/df281c5abb4254828aa474c5e3612dd3a5b22568/manufacturing_data/R45.md)，模拟样本与真实验证分列，防止把离线通过当成现场准确率。
- 当前仅允许后台只读核查与文档编写。实施、改动远端、删除数据、部署、付费、外发、接触密钥或训练前须获相应批准，保留人工工程裁决权。
- 回退时停用候选适配器，保留失败证据，从已核对摘要的原件在新目录恢复基线，复跑原测试。不得覆盖工作副本或用户数据。


## 2026-12-22 · R6 新授权

继承上文历史，不修改治理分支。基于 R2 根工程，R45 保留 manufacturing_data/ 下 34 个文件，旧 r2 行仅为候选。integration/ 新增适配与只读工具。以项目、板、版、变体、行、对象、规则及版本、单位、工艺和条件作适用键，以族、源、版次、修订、位置、摘要及权利和审核作证据键。批准和当前状态分离，导出重验。旧报告不自动迁移有效引用。只读 SQLite 为对照，CLI 默认隔离。真板不伪造配套输入，几何量统一 mm，原始坐标与单位保留。原格式保真预设为对象种类、数量、层、网络、孔与位置一致，原始十进制值精确，坐标变换误差上限 0.000001 mm，未核项不接受转换。沿用 R2 判据及 1e-5 手算误差。独立集采用原 blind.json、P40 金标准和新预注册适用性样例，不训练。模型无计算写接口，仅可按项目使用本地工具。退回原提交和只读原库即可停用增量，不删除用户文件；保留错误记录。单包内只收可公开内容，提交指针和包外回执防止自引用。
