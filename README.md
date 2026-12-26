# Ω-Agent Manufacturing V0.2 · R15

**联合工程候选 · HOLD · 中央待验**。请在 Windows x64 核对归档收据并双击 `Omega-MFG-R15-Full.exe`。可直接试用随附的 Sofle 双版工程。主工作台支持项目、资料、工程对话、证据、设计下载及复验。真实 DeepSeek 自主选具、干净系统和制造放行均未获验证。软件无生产授权。

[结果与复现](docs/R15.md) · [桌面与离线构建](docs/DESKTOP15.md) · [本机与模型](docs/AGENT15.md) · [工艺和设计假设](docs/DESIGN15.md) · [最新证据](evidence/r15) · [评审与五表](evidence/r15/exports/Sofle) · [工程制品](samples/r15/design)

R15 的正式入口是交付 EXE。下文保留历史说明，旧入口、额度与验收结论仅适用于各自版本。

---

## R14 工程助手 · 未验证候选 · HOLD

[使用说明与当前限制](docs/R14_RUN.md) · [启动后的本机入口](http://127.0.0.1:8765/#assistant)

下方各轮记录保留历史口径。R13 的云端额度和测试结果不适用于 R14。

# Ω-Agent Manufacturing · R12

**PARTIAL / HOLD**。中央独立验收待办，禁止生产部署、加工及制造放行。Windows 先运行 `install.cmd`，再运行 `start.cmd`。Ubuntu 24.04 使用 `sh install.sh`、`sh start.sh`。打开 [本机工作台](http://127.0.0.1:8765/)。

[运行与复验](docs/R12_RUN.md) · [六项对照与证据](docs/R12_RESULTS.md) · [本机设置](docs/CLOUD12.md) · [语义验证](docs/SEM12.md) · [钢网与载具](docs/PROCESS12.md) · [可编辑制品](samples/r12/design/) · [五份 NPI](samples/r11/npi/)

以下为历史记录，旧入口、授权和费用上限均已失效。

---

# Ω-Agent Manufacturing · R11-R1

**PARTIAL / HOLD**。工程辅助候选，中央独立验收待办。禁止生产部署、加工和制造放行。

[运行与离线复验](docs/R11_RUN.md) · [18 项量化对照](docs/R11_RESULTS.md) · [国产模型与费用](docs/R11_BILLING.md) · [五份可编辑表单](samples/r11/npi/) · [波峰载具候选](samples/r11/fixture/) · [实测证据](evidence/r11/)

Windows 在干净目录依次运行 `install.cmd`、`start.cmd`。Ubuntu 使用 `sh install.sh`、`sh start.sh`。进入[原板复验](http://127.0.0.1:8765/)，选择 samples/r6/control.kicad_pcb 并勾选合成工艺，输入「残氧不能超过100ppm」。合成观测值为 400 ppm，求解上限为 99 ppm。真实账户缺少可信条件，已封存轮次无新增调用许可。

---

以下为历史版本，旧入口和费用授权不再生效。

# Ω-Agent Manufacturing · R10-R1

**PARTIAL / HOLD** · 禁止生产部署、加工和制造放行。[运行与复验](docs/R10_RUN.md) · [12 项对照与阻塞](docs/R10_RESULTS.md) · [真板设计候选](samples/r10/design/) · [实测记录](evidence/r10/)

Windows 使用 install.cmd 和 start.cmd，Linux 使用 sh install.sh 和 sh start.sh。[工作台](http://127.0.0.1:8765/) 默认本地。[设置](http://127.0.0.1:8765/#models) 提供凭据撤销、显式路由、限额和费用查询。两家官方生成条件未满足，真实请求 0，轮次封存后禁止新增调用。R1 取代旧版费用前置，授权不得继承。

---

以下为历史版本说明。

# Ω-Agent Manufacturing · MFG-V02-R7

**PARTIAL · HOLD**。本机工程辅助，不得制造放行。中央验收待管理窗口独立处理。

[运行与输入](docs/R7_RUN.md) · [六项实测、反例及恢复条件](docs/R7_RESULTS.md) · [原始计量与脱敏证据](evidence/r7/)

Windows 解压后运行 `install.cmd` 和 `start.cmd`。Linux 执行 `sh install.sh` 和 `sh start.sh`。打开 [本机工作台](http://127.0.0.1:8765/)，在「原板复验」中选择 `samples/r6/control.kicad_pcb`，可明确勾选合成工艺演示。输入「检查走线间距」或「核查引用与撤回」，查看问题、坐标、整改和改版记录。停止服务后用 `r7-check.cmd` 或 Linux 的 `.venv/bin/python -B scripts/regression.py` 复验。

默认无模型、无私库也可运行。命令行入口为项目虚拟环境中的 `python -B -m integration.run7`。授权的真板路径、人工适用批准、实际钢网与观测由操作员提供，禁止用合成数据补全真实验收。获准本机 Qwen3 可通过 `scripts/local7.py` 启动，权重、真实原件和私库均不随公开包分发。

---

## R6 冻结版兼容说明

以下保留历史入口和该版本的验证边界。R7 运行以顶部手册为准。

**PARTIAL · 仅工程辅助，禁止制造放行。** [六项实测和失败记录](docs/R6_RESULTS.md) · [适用引用契约](docs/R6_LINKS.md) · [逐项运行证据](evidence/r6/)。

## Windows 启动

在独立可写目录解压。建议使用已装 CPython 3.12.16、3.14.6、uv 0.13.7、Node 26.15.0、npm 11.21.3 和本机 Chrome。本轮按原锁安装，首次使用需合规软件源或已填充的项目下载缓存。无需模型与私库即可运行公开样例。启动工作台前关闭同端口测试。只绑定回环 127.0.0.1，单用户受信本机使用。

1. 执行 `.\start.cmd`，在 [本机工作台](http://127.0.0.1:8765/) 打开「原板复验」。选择 `samples/r6/control.kicad_pcb`，点「开始评审」。这份小型合成标尺演示定位、复核备注、改版历史和四种下载。P40 四版在「板级评审」按 A、B、C、D 顺序操作。人工备注不改变数值和状态。
2. 命令行运行 `.\.venv\Scripts\python.exe -B -m integration` 生成离线标尺报告。先运行 `.\install.cmd` 可单独装依赖。每次在 runtime 下新建 r6 时间戳目录，保留几何与评审 JSON、XLSX、DOCX、CSV、Markdown。含真实材料的目录留在本机，勿上传。服务历史保存在 runtime/local.db。
3. 停止工作台后执行 `.\r6-check.cmd`。需要 Windows 的 py 3.14 启动器、Chrome 和空闲的 8765 端口。原 77、32、18 项与新增 75 项分别核对，另含 18 个发布探针。日志与逐例结果写在 runtime。离线安装先将自己的 uv 和 npm 下载缓存复制到 .cache/uv、.cache/npm，设 UV_OFFLINE=true、npm_config_offline=true，不复制虚拟环境或 node_modules。详细命令和归档凭证见下文。

## 同一真实设计的改版复验

只接受已核对版本与摘要的原件，详见 [boards.json](evidence/r6/boards.json)。本次已授权资料保存在工程外。只有已获准下载和在本机处理上述设计时，才可在 PowerShell 进行以下步骤。先将 $folder 设为获准的外置目录，内有 prior.kicad_pcb、Sofle.kicad_pcb 和边界样本 KB2040.brd。没有原件时，可在第一条命令加 `--acquire`，沿用现有 gh 认证，逐项核对许可证指纹、Git Blob 和 SHA256。默认不联网，不覆盖异版。

```powershell
.\.venv\Scripts\python.exe -B scripts/field_inputs.py $folder
.\.venv\Scripts\python.exe -B -m integration --authorized $folder
```

也可在工作台同一项目先后导入 prior.kicad_pcb、Sofle.kicad_pcb。后版显示保留、增加和移除的对象。原板数据不做版本号改写。工作台不接收未登记的 20171130 板，不支持 Eagle 转换。范围内的 20240108 工程包仍走原入口。

- 已获准使用 R45 私库时，将 $snapshot 指向外置、只读、无并发写入的 v1 快照。第二条命令可追加 `--snapshot $snapshot`，以 live 项目隔离运行。另用 `.\.venv\Scripts\python.exe -B scripts/compare.py $snapshot` 对照 CLI 与 SQLite。浏览器端须由操作者在进程中绑定 MFG_R6_PROJECT 和 MFG_R6_SNAPSHOT，数据库内项目 ID 必须与工作台项目完全相同。严禁把 live 资料映射到任意工作台项目。
- 选配的 r6-grants.json 仅由独立审核者在快照旁维护。每项含 key、identity、reviewer、until、approved、conflict、software、data，按 integration/links.py 的 Grant 定义。旧报告每次查看或导出重新核验。导出的静态文件需由管理者召回。无批准时仅有待核候选与计算值。
- R6 模型默认关闭。仅在本机端点已获准且无新增费用时，设置本进程的 MFG_R6_LOCAL=1、MFG_BASE_URL=http://127.0.0.1:端口/v1 和 MFG_MODEL。无需密钥。用 `-m integration --model` 运行成功轨迹，另加 `--cancel` 运行中途取消。也可在原板复验选择已授权本机模型。模型收到固定任务、白名单和执行确认，无文件路径、正文或工程数值。单步 60 秒、总 180 秒、最多 8 步，未完整结束时不得认定成功。线下可切回离线计算，模拟证据不替代真实模型。
- 工程提交见 ENGINEERING_COMMIT.txt。用 `.\.venv\Scripts\python.exe -B scripts/verify_r6.py $zip $receipt` 从已解包的工程目录复核原始包及包外回执。MANIFEST.json 包括载荷，SHA256SUMS 再覆盖 MANIFEST 本身。归档位于 archive/mfg-v02-r6 的 delivery/r6/，中央验收另记。

---

## R2 历史使用说明

以下原版说明限 R2 功能与早期交付记录。旧交付命令不得用于 R6，R6 的权限、适用范围、运行和验收以本页上方为准。

# Ω 制造工作台 V0.2

**MFG-V02-R2 · PARTIAL · 仅供工程辅助，禁止制造放行。** 自制 P40 双面板和全部数值规则均为 DEMO。文件比对不能证明钢网、焊点或产品的实物质量。真实模型的多轮流式工具调用及取消尚缺授权端点。最终验收归用户。

## 在 Windows 上使用

使用单独的可写目录，解压后保留原层级。实测环境为 Windows 11、CPython 3.12.16、uv 0.13.7、Node 26.15.0、npm 11.21.3、Chrome 159。安装只写项目内环境与缓存。有 uv 时脚本使用已安装的 Python 3.12，无 uv 时使用 PATH 中带 venv 和 pip 的 Python，后一路径未单独验收。建议复现实测版本，Node 需 22.12 以上。首次安装需访问 PyPI 和 npm，网络中断后重跑 install.cmd。

1. 双击 **start.cmd**。缺依赖或前端构建时先执行 install.cmd。出现服务启动完成提示后，打开 [本机工作台](http://127.0.0.1:8765/)。只绑定此回环地址，前台窗口按 Ctrl+C 停止。请勿暴露端口或反向代理。工作台用于单一可信 Windows 用户，不提供多用户认证。
2. 在“板级评审”依次点 **A 基准 → B 缺陷 → C 整改 → D 再回归**。每次导入后端都从原文件重算。按导入顺序以上一次为前版，浏览旧结果不会改变前版。不同板号或装配变体请另建项目。B 版可按 width 或 R1 过滤问题，点行看十字标和证据，切换层和面别。坐标标注采用板系 mm。
3. 在“NPI 试产”查问题、变更和各工序，下载 Excel、Word、CSV 或 Markdown。Excel 的检查明细及对象索引与 Word 问题 ID 对应。CSV 是检查长表。预生成的 B 版示例在 samples/reports/。无须联网即可导入和复核。
4. 评审自己的受支持板时，在本地按 [接口与范围](docs/ENGINEERING.md) 准备 project.json。一次多选清单和所列同版源文件，禁止将真实资料提交至公开仓库。样例目录同时提供两种表格格式，实际输入以清单为准。不能直接导入任意压缩包。
5. “知识库”可选 UTF-8 或 GB18030、mm、mil、in。数值列映射可输入 `{"x":"横坐标","y":"纵坐标"}`。选文件导入，点击名称看原值、异常和引用。仅检索当前项目，OCR 未接入。删除移除所在项目的索引，已显式复制到对话中的文字不随之删除。
6. 模型默认关闭。按 .env.example 在启动进程的环境中提供 MFG_BASE_URL、MFG_MODEL 和远端所需的 MFG_API_KEY，地址需包含兼容服务的 API 前缀，例如本机 http://127.0.0.1:8000/v1。不会自动读取 .env 文件。只使用获准的可信服务。发送前逐次核对目的地和上下文。知识及问题工具只在本地返回证据，模型只收到固定执行确认，无写入能力。模型文字不修改数值和判定。
7. 服务数据保存在 runtime/local.db，含本机导入资料的文本与结果，未加密，请按项目保密要求管理。原始工程文件请另行保留。根 index.html 仍可直接离线打开，旧历史保留在原浏览器来源内，不自动迁移。工作台的停机入口使用回环来源，与本地文件历史分开。

## 复验

在解压根目录的 PowerShell 运行以下命令。无头测试需本机已装 Chrome 且 8765 端口空闲，请先停止工作台。

```powershell
.\install.cmd
.\.venv\Scripts\python.exe -m mfg
.\check.cmd
```

CLI 也可在模块名后依次给出各版独立目录。默认运行 A–D，在 runtime/run-1 至 run-4 写入 JSON 和四种报告，再次运行会更新相同编号的**生成结果**。scripts/evaluate.py 另存运行记录、按对象的矩阵及资源数据到 runtime。tests 中的预期来自独立手算及固定对象枚举。公开验收记录见 [证据说明](evidence/README.md)。

## 交付复核

工程提交由包内 ENGINEERING_COMMIT.txt 固定。MANIFEST.json 列出其余每个文件的字节数和 SHA256，清单本身除外。外部 delivery/RECEIPT.json 给出原件长度、散列和顺序。可在解压前使用 Get-FileHash -Algorithm SHA256 核对。scripts/deliver.py 仅供授权交付窗口在固定工程 Git 工作树调用，日常使用和测试不会推送。包不含上传文件、数据库、密钥、依赖目录或机器身份。
