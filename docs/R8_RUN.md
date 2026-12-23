# 制造业 R8 运行与复核

**HOLD**　仅工程辅助。无设备写入接口。几何图、试验候选、复核备注、模型回复均不能授权加工、试产或放行。

## 本机工作台

在解包根目录运行。依赖版本见 `requirements.lock` 与 `web/package-lock.json`。本次复核用 Python 3.12、历史库另用 3.14、Node 26.15、npm 11.21 和已授权 Chromium。离线安装依赖现有下载缓存或匹配系统的本地 wheel、npm 缓存和浏览器。ZIP 不含解释器、依赖缓存、浏览器、模型、真实板或私库。为复用当前目录的 Windows 缓存，可在 PowerShell 当前进程设置下列变量。

```powershell
$env:UV_OFFLINE='true'
$env:npm_config_offline='true'
.\install.cmd
.\r7-check.cmd
.\start.cmd
```

`r7-check.cmd` 是保留的兼容入口，现已串行跑到 R8。启动后仅监听 [本机工作台](http://127.0.0.1:8765/)。先选择项目，再进入“原板复验”。用“给出回流焊参数”核对缺参提示，补为“检查10温区回流焊参数并核查引用和走线几何”。选择 `samples/r6/control.kicad_pcb` 并勾选合成工艺，离线评审。点图中圆点定位检查行，选行返回图上十字。选原件位置、看候选与适用状态、记录人工复核备注并保存。重载可复核同一条备注，重新导出会复验引用。变更原件后在同项目复跑，确认差异与不可比项。

Linux 从相同根目录执行，按本地实际路径提供 `UV_FIND_LINKS`、`npm_config_cache`、`PLAYWRIGHT_BROWSERS_PATH`。历史库须在 PATH 上有 `python3.14`。使用独立的空环境和下载缓存，测试开始前 8765 必须空闲。

```sh
export UV_OFFLINE=true UV_NO_INDEX=true npm_config_offline=true
sh install.sh
.venv/bin/python -B scripts/regression.py
.venv/bin/python -B -m integration.run7
sh start.sh
```

## 离线重算

下文用 `python` 表示已安装的工程虚拟环境解释器。命令均在根目录执行。关闭本机工作台后再跑浏览器测试。未授予现场资料时仍可完整跑合成链。

```sh
python -B scripts/score8.py samples/r8/holdout.json
python -B scripts/study8.py
python -B scripts/qualification.py
python -B -m integration.run7 --instruction "核查印刷速度与钢网开口并检查测试点及引用"
python -B -m integration.tooling samples/r8/stencil.json
python -B -m integration.tooling samples/r8/reflow.json
python -B -m integration.tooling samples/r8/wave.json
```

`runtime/r7-*/control/` 含四格式和原始评审 JSON。几何命令只在 `runtime/r8/` 新建 SVG，防止覆盖。修改尺寸后另存 JSON 再运行。文件名含 `-invalid` 的三份反例预期异常退出且不写图。尺寸单位 mm，面积 mm²，体积 mm³，温度 °C，差分热膨胀 ppm/K。设计只覆盖矩形平面、圆形定位和垂直装卸模型，图形用于核查，严禁投产。

`scripts/study8.py` 以 `samples/A`、`samples/B` 和 `samples/r8/ecn.json` 演示双版接口。调用 `integration.kit.pair(project, old_files, new_files, ecn)`，两份文件映射均为文件名到原字节。每版单独的 project.json 需包含板、修订、变体、厚度、逐角色 revision、sha256、matrix、controls。ECN 的 before/after 各绑定 scope、manifest 摘要和 14 角色的摘要，另有 id 和非空 changes。该接口核对提供者给出的绑定，不具备签发 ECN 能力。仅显式 fixture=True 时允许原始 P40 标尺以既定清单运行，无现场资格。真实板不能用演示网版替代。

## 外部证据与回环

授权本机目录含已登记 prior.kicad_pcb 和 Sofle.kicad_pcb。下列参数用实际授权路径替换。不要复制至公开工作树。模型测试仅在 Windows 原批准回环程序和权重摘要全部匹配时启动，无下载逻辑。未启用时沿用确定性离线路径。

```sh
python -B scripts/field_inputs.py BOARD_DIR
python -B scripts/public_inputs.py CAM_DIR
python -B scripts/compare.py SNAPSHOT
python -B -m integration.run7 --authorized BOARD_DIR --snapshot SNAPSHOT
python -B scripts/field_ui.py --authorized BOARD_DIR
python -B scripts/local7.py --bundle VERIFIED_LOCAL_BUNDLE --authorized BOARD_DIR --snapshot SNAPSHOT
```

在已安装 KiCad 9 的只读核对环境，依次用系统 Python 跑 `scripts/eda_reference.py BOARD_DIR`、`scripts/eye_reference.py EYE_DIR`。再用工程环境跑 `scripts/native_audit.py BOARD_DIR CAM_DIR` 与 `scripts/eye_audit.py EYE_DIR`。CAD 样本和经许可的外部审核正例均未封装。仅窗口持有人可配置私有路径。无权利或版次不明的资料保持隔离。

### 本机审核队列

```sh
python -B -m integration.queue live ABSOLUTE_JOURNAL --snapshot SNAPSHOT
python -B -m integration.queue live ABSOLUTE_JOURNAL --edit EDIT_JSON
```

命令首次创建空日记。以单写者在受控本机目录维护。应用进程需同时绑定 `MFG_R6_PROJECT`、`MFG_R6_SNAPSHOT` 和 `MFG_R8_QUEUE`，分别填项目、只读快照和该日记绝对路径。draft 接收 source、note 和 key。key 包含 project、board、revision、variant、row、rule、policy、unit、process、object、condition。rollback 指向相同项目同一来源的历史草稿序号。withdraw 永久屏蔽该项目的来源，授权不能通过撤销草稿复活。例示的占位值不指向任何实际文献。

```json
{"op":"withdraw","source":"SOURCE_ID","note":"待复核"}
```

事件链校验可发现意外改写，不能代替外部审计或可信身份。队列只写草稿与拒绝事件。原批准登记由独立人员保管，格式见 `integration/session.py` 的 read_grants 和 `integration/links.py` 的 Grant、Identity。必须提供复核人、受控定位 L 行、全文摘要、许可、适用条件、独立批准人、有效期、冲突标识和版本。按原 R2/R45 固定提交核验，拒用历史占位引用。旧报告重新打开时只会失效，禁止以失效引用生成新报告。已下载的离线文档无法远程撤销。

### 实测材料的最小补件

CLI 用 `--observations` 指向包含 prior.json、Sofle.json 的授权目录。工作台使用 `MFG_R7_PROJECT` 和 `MFG_R7_OBSERVATIONS`，在该目录按原板 SHA256 加 .json 取件。scope 及 sha256 必须与输入精确匹配，现场 type 为 field。由资料所有人提供材料、设备、批次、测量出处及各量的绝对不确定度。limits 每项含材料和设备两个三元组，每组给来源、下界、上界。uncertainty 按输出单位提供，SPI 为百分点。profile 包含 zones、channel、liquidus、samples、source、material、equipment、batch。trials 每个实测候选需匹配相同设备、材料、批次和区数，含 settings_C、TC-board 时间温度序列及来源。不得用设定值填充样本。补件还须有真实网版和厚度、钢网及载具材料证据、人工逐对象基准与签审 ECN，才可进入相应复验。

## 验包

使用包外原回执。命令 `python -B scripts/verify_r6.py ZIP_PATH RECEIPT_PATH` 核路径、摘要、CRC、工程指针和双清单。双平台离线复跑及 Git 逐文件核对结果见包外 verification.json。工程提交与清单自引用通过包内 ENGINEERING_COMMIT.txt 和包外回执解决。验收仍由管理窗口独立执行。
