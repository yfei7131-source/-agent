# Ω-Agent Manufacturing · R11-R1

工程辅助候选，HOLD。不得用于生产部署、设备下发、加工或制造放行。独立验收由中央执行。[合同](https://github.com/yfei7131-source/-agent/blob/e2701ca97a4baf7ef353851f7e14959975033684/v02/R11/R1/CONTRACT.md) · [量化对照](R11_RESULTS.md) · [费用与账户](R11_BILLING.md)

## 安装与复验

在空目录展开唯一交付包。Windows 使用已安装的 Python 3.12、uv、Node 与 npm，执行 `install.cmd` 后执行 `start.cmd`。Ubuntu 24.04 在同等环境依次执行 `sh install.sh` 与 `sh start.sh`。访问 [本机页面](http://127.0.0.1:8765/)，默认本地。安装器按 requirements.lock 和 web/package-lock.json 获取依赖。离线安装需预置对应 uv、npm 缓存。Python 3.14、OpenSSL 3 与 Chrome 或 Playwright Chromium 用于复验，见 [本机前提](R9_RUN.md) 和 [签名验证](R11_BILLING.md)。测试使用独立清洁副本，先停止占用 8765 的本软件实例。禁止在有用户资料的副本执行隔离卸载试验。

1. 选择「原板复验」，导入 samples/r6/control.kicad_pcb，勾选合成工艺数据。输入「残氧不得超过100」并核对计划，补充「ppm」后执行。工艺目标应为 99 ppm。另试「残氧小于100ppm」，应为 98 ppm。两个案例使用合成仪器，分辨率和不确定度均为 1 ppm，原观测 400 ppm 不变。清除临时记忆后单独的单位不能触发计算。
2. 关闭合成选项，按修订顺序导入已授权的 Sofle 两版 KiCad 原件，选择走线专项。核对二维、三维板面联动，记录复核备注，导出四格式及试产准备文件。板面投影不含器件高度。输入仅接受已登记摘要。缺少实际原件时使用合成样例，不能以其替代现场批准。
3. 设置页可切换国产模型、清除凭据和查看阻断。缺少审核方信任锚、唯一对账账本或账户证明时保留阻断。无需也不得在聊天中提供密钥。归档版无新增计费权限。
4. 复验后如需撤回，停止服务并保留 runtime/ 项目目录。不要在用户目录做卸载试验。scripts/lifecycle11.py 须使用外部 Python 3.12、全新无 Git 的隔离安装目录和该脚本开头的专用标识。脚本实际启动、导入、导出和重启，再将 .venv、web/node_modules、web/dist 移至同级标识对应的 .retained 目录，保留数据库。恢复时按原相对路径移回三项。此验证不包含系统级安装器或清理用户数据。

## 命令与输入

以下命令在项目根目录、激活虚拟环境后运行。普通测试无真实计费。历史分组含 18 项数据验证和 18 项门禁。导入及服务不会自动启动模型。

```sh
python -B scripts/regression.py
python -B scripts/modes9.py
python -B -m integration.run7
python -B scripts/qualification.py
python -B scripts/study8.py
python -B scripts/process11.py
python -B scripts/paste10.py samples/r10/design --check
python -B scripts/verify_r6.py DELIVERY_ZIP EXTERNAL_RECEIPT
```

可选 CAD 复验用 `uv pip install --require-hashes --only-binary :all: -r scripts/cad9.lock`，再运行 `python -B scripts/carrier10.py samples/r10/design --check` 和 `python -B scripts/fixture11.py`。新波峰主体见 samples/r11/fixture，回流主体和四压扣共用 samples/r10/design。严禁把假设余量当作加工公差。

以下命令的路径参数需指向已授权的外置输入。CHALLENGE 为 [中央固定题](https://github.com/yfei7131-source/-agent/blob/441ec79e9bb99ec3b25d74fc643522d68aa17aab/v02/R10/R9_CHALLENGE.json) 原始字节。BOARDS 有 prior.kicad_pcb 与 Sofle.kicad_pcb，SOURCES 按 evidence/r11/sources.json 的 Git Blob ID 存放原始字节。SNAPSHOT 为只读授权库，不能以空库补真值。QWEN 与 VISION 是哈希核准的外置本机权重及推理环境，见 [本机部署](R10_RUN.md)。视觉另按 scripts/vision9.lock 安装可选依赖，各模型分开在 Windows CPU 上运行。执行方没有分发这些外部文件。

```sh
python -B scripts/sem11.py CHALLENGE
python -B scripts/source11.py SOURCES BOARDS
python -B -m integration.run7 --authorized BOARDS --snapshot SNAPSHOT
python -B scripts/field_ui.py --authorized BOARDS
python -B scripts/local7.py --bundle QWEN --authorized BOARDS --snapshot SNAPSHOT --semantic
python -B scripts/vision11.py VISION QWEN
python -B scripts/npi11.py JOINT_JSON samples/r11/npi --check
```

JOINT_JSON 选本次双版运行输出的 runtime/r7-*/Sofle/joint.json。生成新版文件时用新的空输出目录并去掉 --check。工程文件为原生可编辑草案，黄色待填栏由现场补证，禁止自动签审。原始 Sofle 设计据 Josef Adamcik 及贡献者 MIT 授权，见 [授权声明](../samples/r10/design/NOTICE.txt)。资料定位仅作检索候选，KiCad 文档归 KiCad Team、Jean-Pierre Charras、Fabrizio Tappero 和贡献者所有，按 CC BY 3.0 或更高版本标注，仅提供元数据和定位。公开包不包含私库、商业工单、生产数据、账户材料和模型权重。
