# 本地运行与复验 · MFG-V02-R12

[工作合同](https://github.com/yfei7131-source/-agent/blob/abecf40f33f1ba0dc23489016890a26956faa9f1/v02/R12/CONTRACT.md) · [复验结果](R12_RESULTS.md) · [本机模型设置](CLOUD12.md) · [工艺假设](PROCESS12.md)

1. 将唯一交付 ZIP 解到新的空目录，勿覆盖既有工程。先按包外 receipt.json 校验长度、SHA256 与分片，再在隔离环境审查代码、路径及双清单。Windows 需 Python 3.12、uv、Node、npm，执行 `install.cmd`，再执行 `start.cmd`。Ubuntu 24.04 执行 `sh install.sh`、`sh start.sh`。按 requirements.lock 和 web/package-lock.json 安装。访问 [本机工作台](http://127.0.0.1:8765/)，默认离线。完整回归还用 Python 3.14、OpenSSL、Windows Chrome 或 Linux Playwright Chromium。Windows 与 WSL 可能共用 8765 端口，运行回归、启动或重启试验时彼此错开。
2. 选择「原板复验」，导入 samples/r6/control.kicad_pcb，勾选合成工艺，核对「请避免残氧超过100ppm」并评审。合成仪器误差和分辨率各 1 ppm，原观测 400 ppm，结果 99 ppm。用「残氧小于100ppm」应得 98；「残氧没有超过100ppm」应提示事实，停止执行。分两次输入「残氧不得超过100」和「ppm」验证澄清。可清除临时记忆。
3. 关闭合成选项，按 [来源清单](../samples/r12/public.json) 中 prior、sofle 对应提交及路径核 SHA256，取得公开原件后分别命名为 prior.kicad_pcb 和 Sofle.kicad_pcb。仅允许已登记摘要。在同项目依次导入两版，输入「分析走线铜层与间距，复验改版」，选异网铜距，核对板面二维、三维投影及定位。在旧版保存待补公差备注，在新版逐项核复验提示与未关闭状态。导出四格式及五份试产表。三维为板面投影，缺实测高度。缺对应 ECN 与独立审批不能销项。
4. 在「国产模型与数据边界」本机设置页管理凭据。研发封存后禁止追加请求，自行设置 Key 不构成费用授权。勿发送工程资料或在聊天、源码、环境示例中填入密钥。管理员信任策略和账户审核须独立配置。
5. 卸载试验仅用于空白隔离副本，沿用 [隔离标识与回滚方法](R11_RUN.md)。保留 runtime 数据。不要在已有用户资料上测试。基本运行不依赖私有数据库或模型。许可受限原件、密钥、权重和本机环境不入包。

## 复验命令

工程根目录激活虚拟环境后运行。离线复验需先备好已核依赖。程序不向云端上传工程，均维持 HOLD。

```sh
python -B scripts/regression.py
python -B scripts/modes9.py
python -B scripts/field_ui.py --authorized BOARD_FOLDER
python -B scripts/sem12.py CHALLENGE_PATH
python -B scripts/dossier12.py PUBLIC_BLOBS
python -B scripts/process12.py
python -B scripts/fixture12.py
python -B -m integration.run7 --authorized BOARD_FOLDER --snapshot AUTHORIZED_SNAPSHOT
python -B scripts/npi11.py RESULT_FOLDER/Sofle/joint.json samples/r11/npi --check
```

CHALLENGE_PATH 的固定提交和摘要校验见 [语义说明](SEM12.md)。PUBLIC_BLOBS 逐件从来源清单 URL 对应原始文件取回，文件名为各自 Git Blob ID。dossier12 核查长度、Blob、SHA256、许可、版本、原文行和对象，禁止把网表用作生产 BOM。KiCad 参考来自 [KiCad 团队及贡献者](https://github.com/KiCad/kicad-doc/blob/28032ed940afc8b813c83a852f60482268c4d853/src/pcbnew/pcbnew.adoc#L10-L17)，选 CC BY 3.0 或更新版本，只收录元数据和定位。Sofle 使用 [MIT 声明](../samples/r12/NOTICE.txt)。工程候选资料默认未批准，管理员可在已配置的 MFG_R8_QUEUE 本机审查日志中用对应项目和卡片 ID 记录 withdraw。撤回后重开不再建议该来源。卡片不改变工艺阈值、签审或放行。附加真实验证需同一授权快照、指定的 CAD 与视觉锁、KiCad 9、Qwen 本地包和测试输入，见 [历史工具说明](R11_RUN.md)。没有这些输入仅能复现公开部分。
