# Ω-Agent Manufacturing R9-R1 使用与复验

**PARTIAL / HOLD**。只用于本地工程评审。禁止加工、生产部署、设备下发及制造放行。回执和中央审核在 ZIP 之外。原始资料、凭据、解释器、第三方运行时、模型和私库均不随包分发。

## 运行

在空路径展开唯一 ZIP。Windows 用 CPython 3.12、3.14、uv、Node.js、npm、Chrome。首次安装须有合规软件源或独立缓存。Linux 用系统 Python 3.12、PATH 中的 python3.14、uv、Node.js、npm 及已装 Playwright Chromium。无网按锁复跑时预置 wheel、npm 缓存和浏览器。R8 外部原件与审核日记的只读要求见 [R8 手册](R8_RUN.md)。兼容历史操作的环境变量说明以本页为准。

```powershell
.\install.cmd
.\start.cmd
```

```sh
sh install.sh
sh start.sh
```

访问 [工作台](http://127.0.0.1:8765/)。进入原板复验，选 samples/r6/control.kicad_pcb 并勾选合成演示。试用“残氧目标100ppm”和“残氧目标800ppm”。原 R7 样本无不确定度，页面应保持缺证。下方专项测试明确设置 1 ppm，独立复算可行带。真板不得套用合成窗口。切换检查行、板图标记和三维定位，旋转查看轮廓投影，记录备注并复跑改版。三维定位基于板框和板厚，器件实体未齐。对话入口以原板复验的受控工程指令为准，历史自由聊天网络客户端已停用，仅保留内存协议测试。

## 三种部署与回退

进程环境 MFG_DEPLOY 可取 local、cloud、hybrid，默认 local，非法值拒启。每次只启动一套，只监听 127.0.0.1:8765。PowerShell 例 `$env:MFG_DEPLOY='hybrid'` 后执行 start.cmd。Linux 例 `MFG_DEPLOY=cloud sh start.sh`。GET /api/r9/health 返回本会话模式、工程路径及 HOLD。local 仅离线与已核 CPU，cloud 只开设置及固定探针，hybrid 工程走本地，探针独立。页面切换只作用于当前会话，选本地再应用可回退。进程重启后回到启动默认值。云端验证是隔离的本机服务配置，不涉及开通云资源。

[本机设置](http://127.0.0.1:8765/#models) 中显式选部署模式、厂商型号，千问填北京工作空间标识，再应用。只在本机页面输入、保存或替换 Key。凭据驻留后端进程最长 10 分钟，切换清空，用户可撤销本机副本。厂商永久吊销需账户所有人完成。仅在受信单用户本机使用，不经反向代理，不开启请求体调试。后端检查 Host、Origin、同站 Cookie、会话随机数及专用头。浏览器不落盘保存 Key，撤销或切换可取消待处理请求。运行时语言内部临时字符串无物理擦除保证。

选择生成、流式或工具复验。服务端无外部独立零费判定器时稳定返回 BLOCKED_COST，未配置凭据返回 BLOCKED_KEY。公开版无账户核验权，单填 Key 无法外呼。受信部署在 register(app, verify_cost) 内接入独立只读核验器，按提供方、当前凭据绑定、模型、最大预算判断，不从表单接收许可。核验器必须独立绑定当前账号和工作空间、确认免费耗尽硬停已生效、核对有效期及实际余量，返回一次性 Permit 或拒绝。当前没有可核验的账户通道，未实现厂商账户自动取证。令牌预算为每次输入预留 512、输出最多 16、重试 0。实际计量和隐含模板上界未获账户方证实，不能按预留值宣称免费。每次单独核验。无费用和数据上传授权，不得用虚假许可替代。验证失败不转发历史、文件、工具结果，不换服务。

## 离线检查与可选组件

停服务后 Windows 运行 `r7-check.cmd`，Linux 运行 `.venv/bin/python -B scripts/regression.py`。以下 python 均指项目虚拟环境，在根目录执行。各工具支持范围以命令和锁为准。

```sh
python -B scripts/modes9.py
python -B scripts/qualification.py
python -B scripts/score9.py
python -B scripts/study8.py
python -B -m pytest -q tests/r9/test_chain.py
python -B -m integration.run7 --instruction "不检查走线，只检查钢网"
python -B scripts/verify_r6.py ZIP_PATH RECEIPT_PATH
```

可选 CAD 使用 Windows x64 或 Linux x86_64 Python 3.12，按 scripts/cad9.lock 和 SHA256 安装 CadQuery OCP no-VTK 8.0.1.1.0。Open CASCADE 内核、OCP 绑定及依赖按各自许可本机使用，无再分发。实体与模板见 [设计目录](../samples/r9/design/)。编辑 parameters.json，另选新目录生成。注册原件 SHA256 仅在 PCB 导入时核实，geometry.json 是可编辑派生几何，不证明原件身份。原始 95 段边界未重写。对派生闭合和工艺假设均需重新签审。

```sh
uv pip install --require-hashes --only-binary :all: -r scripts/cad9.lock
python -B scripts/design9.py samples/r9/design/geometry.json samples/r9/design --check-only
python -B scripts/design9.py samples/r9/design/geometry.json runtime/candidate
python -B scripts/design9.py BOARD_DIR/Sofle.kicad_pcb runtime/regenerated
```

本机模型验证用 Windows x64、已核 llama.cpp b13598 CPU 程序与 DLL，见 [既有摘要](../evidence/r7/engine.json) 和 [视觉模型摘要](../evidence/r9/vision-source.json)。两模型串行，CPU 4 线程，进程峰值监测上限 3 GiB。权重和服务仅隔离目录，禁远程代码。模型身份通过程序分发包、模型哈希、进程、启动参数和监听端口联合验证，单设环境地址不再有效。视觉验证用已装 Chrome 和可选 PDFium 绑定，测试重新渲染固定合成版面，PDF 时间元数据可变。初次原片见 [六个样本](../samples/r9/vision/)。置信取最小输出 token 概率，未经校准，全部转人工。未声称任意图纸自主定位。

```sh
python -B scripts/local7.py --bundle VERIFIED_BUNDLE
python -B scripts/local7.py --bundle VERIFIED_BUNDLE --authorized BOARD_DIR --snapshot READONLY_SNAPSHOT
uv pip install --require-hashes --only-binary :all: -r scripts/vision9.lock
python -B scripts/vision9.py VISION_DIR VERIFIED_BUNDLE
python -B scripts/field_ui.py --authorized BOARD_DIR
python -B -m integration.run7 --authorized BOARD_DIR --snapshot READONLY_SNAPSHOT
```

外部授权输入的脚本和基准路径规则沿用 R8 手册。原生 KiCad 9 在隔离环境分别运行 eda_reference.py、eye_reference.py，工程解释器随后运行 native_audit.py、eye_audit.py。同一时间只运行一个复验任务。工艺候选、模型反馈、人工备注均不能修改冻结规则或替代签审。
