# R7 交付与复验

2026-12-22 · MFG-V02-R7 · **PARTIAL · HOLD**。工程辅助结果无制造放行权。中央验收留给管理窗口。状态只适用于本版冻结的输入、授权及下列证据。

## 从工作台开始

在独立可写目录解包，使用 Python 3.12、Node 26、npm 11。Windows 运行 `install.cmd` 和 `start.cmd`。Linux 运行 `sh install.sh` 和 `sh start.sh`。服务仅绑定 [127.0.0.1 端口 8765](http://127.0.0.1:8765/)。本地单用户操作，完成后停止服务再运行测试。旧 R2 板级评审、知识库与 R6 无指令 API 保持可用。

1. 打开「原板复验」，选择 `samples/r6/control.kicad_pcb`。如需练习工艺计算，明确勾选「载入合成工艺数据」。此选项只接受登记标尺及固定摘要，真实板不能关联该夹具。默认保持离线。
2. 输入「检查走线间距和铜层分布」或「核查引用来源与撤回记录」。观察步骤、详情坐标和状态。选取钢网面积比、板温峰值、氮气残氧、探针可达性等条目查看值、判据与整改建议。备注写入项目历史，不改变计算或审批。
3. 下载 XLSX、DOCX、CSV 或 Markdown。相同项目按板号和变体找前版。比较新旧证据、范围、位置与判据。未匹配对象保留不可比，任何候选关闭都须人工复验。已下载副本无法远程涂改，重开和再导出时重新查验出处。
4. 用新授权的原件检验时先核对 [Sofle 清单](../evidence/r6/boards.json)。先导入 prior.kicad_pcb，再导入 Sofle.kicad_pcb。选择「异网铜距」定位铜段，检查两版新增 1 段、移除 7 段、保留 1696 段。文档和结果留在本机。

## 默认离线与真实输入

下文命令里的 python 指已安装依赖的项目虚拟环境。Windows 用 `.venv\Scripts\python.exe`，Linux 用 `.venv/bin/python`。所有未脱敏结果都写入本机 runtime 下，公开仓库只放可公开源、固定摘要和统计。不要把原件、观测文件、下载缓存、模型或本地日志加入版本库。

```text
python -B -m integration.run7
python -B scripts/field_inputs.py <authorized>
python -B -m integration.run7 --authorized <authorized> --snapshot <snapshot> --instruction "核查审批来源与引用"
python -B scripts/field_ui.py --authorized <authorized>
python -B scripts/compare.py <snapshot>
```

默认使用 [合成观测](../samples/r7/control.json) 和合成 PCB。真实命令使用外部目录中的 prior.kicad_pcb、Sofle.kicad_pcb，边界检查另需 KB2040.brd。仅已获许可的人员可在 `scripts/field_inputs.py` 加 `--acquire` 取得登记公开源。snapshot 仅限本机授权只读 R45 v1 SQLite 的 live 项目。缺失时省略该参数，仍可计算。检索失败保留计算和缺证状态。检索默认使用隔离的白名单 CLI，不把候选写成批准。

### 实模

本轮现有授权仅覆盖本机隔离目录。权重和服务不随 ZIP 分发，也不自动下载。使用 [Qwen3-1.7B-GGUF](https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/tree/90862c4b9d2787eaed51d12237eafdfe7c5f6077) Q8_0，Apache-2.0，来自 ModelScope 同摘要镜像。[llama.cpp b13598](https://github.com/ggml-org/llama.cpp/releases/tag/b13598) Windows CPU x64，MIT。[来源、字节与 SHA256](../evidence/r7/engine.json) 和 [本机资源](../evidence/r7/model-resource.json) 可独立核对。已授权目录包含 qwen.gguf、llama.bin 原始发布包及其 llama-server.exe 和全部 DLL。执行前校验权重、发行包和解出程序的逐字节一致性。不上传资料，不加载额外插件。

```text
python -B scripts/local7.py --bundle <isolated-inference>
python -B scripts/local7.py --bundle <isolated-inference> --authorized <authorized> --snapshot <snapshot>
```

第一条在构建后启动本机模型及工作台，选「已授权本机模型」。第二条直接复验真实链，使用完终止本次启动的服务。已有等效授权服务可配置 MFG_R6_LOCAL=1、MFG_BASE_URL 为仅限 127.0.0.1 的独立 HTTP 端口及 /v1、MFG_MODEL 为受信名称，再运行 `scripts/live_model.py`。服务须支持 OpenAI 风格 SSE 和 JSON Schema。流式受限输出只允许一个 tool 字段，零参数，执行器在每轮校验可选集并执行。此处测量的是结构化决策和宿主工具调用。客户端不接收任意路径、命令、SQL、模型阈值或工具附加参数。意图分类及反馈在本机缩减，原始问句、名称、原件、正文、数值、私库和审批记录均不送入模型。几何与引用专项互斥，模型在同一合法选择集中选取。无模型时可选离线，半途失败不自动持久化不完整结果。

### 同版物料与测量接口

- P40 兼容路径沿用 schema 1 和 `integration.registration.bundle`。十四角色为 pcb、bom、profile、drill，以及两侧 Cu、Mask、Paste、Foil、Pos。保留单位、哈希、面别、变体、仿射变换、至少三个非共线控制点和残差。提供已授权同一版次的原生 PCB、分层 Gerber、钻孔、受控 BOM、贴片表、实际网版开口和厚度、版次对照与对象标识。相同 Git 目录无法单独证明同版。
- 独立兼容性验证使用 `python -B scripts/public_inputs.py <external>`。放在工程外，只有授权下载时加 `--acquire`。用安装 pcbnew 的系统 Python 运行 `scripts/eda_reference.py <authorized>` 和 `scripts/eye_reference.py <external>/eye`。回到项目虚拟环境运行 `scripts/native_audit.py <authorized> <external>`、`scripts/eye_audit.py <external>/eye`。原件先验摘要。数据只读，KiCad 禁止回写。原始逐对象偏差留在 runtime。公开发布聚合值。
- R7 原板命令可加 `--observations <directory>`，按 prior.json、Sofle.json 读取。工作台由本机操作员指定 MFG_R7_PROJECT 与 MFG_R7_OBSERVATIONS 绝对目录，以 PCB 的 64 位 SHA256 加 .json 为文件名。浏览器不能设路径。使用 [字段样例](../samples/r7/control.json) 的结构，另行提交真实原始记录和测量标识。真实文件须有 type 为 field，scope 为项目、板号、固定版次、变体四元组，sha256 与板原件一致，source 为可查来源。合成文件不能改标转成真实记录。
- 每个测量包含 value、unit 和 source。每个 limits 项是材料规格和设备能力两组 [出处, 最小值, 最大值]，窗口取交集，边界含端点。SPI 体积、面积、高度分别用 mm³、mm²、mm，每项独立填写 target，窗口单位为目标百分比。印刷速度、线压力、脱模速度分别用 mm/s、N/mm、mm/s，残氧用 ppm。温区只接受 8、10、12，profile.channel 必须为 TC-board，samples 按秒和摄氏度严格递增时间排列，标明热电偶及材料液相线。板温按相邻实测点线性插值，截断曲线不判液相线上时间。炉设定温度不能代替实测。
- 实际钢网需要独立受控图纸、局部厚度及邻近开口。foil 是毫米直壁多边形，area / (perimeter × thickness) 和 area × thickness 分别给出面积比、体积，桥宽取开口间最短距离。几何标尺、PCB 锡膏层、实物网版和 SPI 各自独立。DFA 还须有 placements 的位号、封装、面别，DFT 需要板系测试点、裸露直径、防焊、针径、针距、禁布和测试面。NPI 记录每个输入的解析状态与摘要。所有观测均需操作员先核准，软件未验证实物来源。
- 真实知识引用需要 [R6 引用登记契约](R6_LINKS.md) 的只读来源、完整行号与摘要、用途权利、独立审核人与适用批准。快照同目录提供 r6-grants.json，按项目、板版、变体、规则、对象、工艺、单位、条件匹配。旧行条件保持 native-design-only。joint-1 行条件为 joint-1/板摘要/观测摘要，无观测时末段为 None。文档审核人与适用批准人不得相同。授权不足、重复批准、撤回、过期或冲突均拒绝。签审及冲突消解由独立人员完成。

## 干净复验

锁定 Python 依赖见 requirements.lock，前端见 web/package-lock.json。基础运行 Python 3.12，R45 另需 Python 3.14。安装程序使用 uv 或 pip 和 npm ci。Windows 测试默认使用 Chrome，Linux 默认使用与 Playwright 1.66.1 匹配的 Chromium headless shell。两侧均可用 MFG_TEST_BROWSER 指向已授权的本地浏览器。Windows 从已填充的 uv 和 npm 下载缓存离线安装。Linux 先准备锁定 wheel、npm 缓存和浏览器，设置 UV_OFFLINE=true、UV_NO_INDEX=true、UV_FIND_LINKS 指向 wheel 目录、npm_config_offline=true、npm_config_cache 指向缓存、PLAYWRIGHT_BROWSERS_PATH 指向浏览器目录。不能直接复制 node_modules 或虚拟环境。

- Windows 依次执行 `install.cmd`、`r7-check.cmd`。Linux 依次执行 `sh install.sh`、`.venv/bin/python -B scripts/regression.py`、`.venv/bin/python -B -m integration.run7`。停止本机工作台，释放 8765 后再测。测试只用无头浏览器和临时数据库。
- 检查清单与原片使用 `python -B scripts/verify_r6.py <MFG_V02_R7_DELIVERY.zip> <receipt.json>`。验证器保留旧接口。解压后 ENGINEERING_COMMIT.txt 指向工程固定提交。MANIFEST.json 列有效载荷，SHA256SUMS 同时覆盖清单。包外回执绑定正式合同、工程提交和原片。归档提交及独立复验记录在包外。
- 保留 R6 评审数据和入口。回退时停用模型与外接观测，使用旧 API 和 R6 原件的独立副本。不要改写冻结输入。恢复只根据回执、项目锁和已验证摘要补齐缺失对象。异源停止写入。新增真实资料须在新获准复验范围处理。
