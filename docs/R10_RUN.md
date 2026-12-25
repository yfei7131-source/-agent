# Ω-Agent Manufacturing R10-R1 使用与复验

**PARTIAL / HOLD**。仅本地辅助评审，禁止设备下发、制造放行、加工及生产部署。历史手册供重现旧版，本轮授权以 [R1 合同](https://github.com/yfei7131-source/-agent/blob/f2f4d17094486073359c6bf0db8acbad90818c3e/v02/R10/R1/CONTRACT.md) 和[同版决策](https://github.com/yfei7131-source/-agent/blob/f2f4d17094486073359c6bf0db8acbad90818c3e/v02/R10/R1/DECISIONS.md) 为准。代码、证据、输入原件和现场结论分开管理。

## 启动与离线检查

先在包外核对 receipt.json 中的工程、树、分片顺序及摘要。空目录展开一层。Windows 需要 Python 3.12、3.14、uv、Node、npm、Chrome。Linux 需要 Python 3.12、python3.14、uv、Node、npm、Playwright Chromium。禁网时须已有与锁匹配的 wheel、npm 缓存和浏览器。参阅 [R9 环境说明](R9_RUN.md)。Windows 用 `install.cmd`、`start.cmd`，Linux 用 `sh install.sh`、`sh start.sh`。[工作台](http://127.0.0.1:8765/) 默认本地，使用完停止服务后再做独占端口的检查。以下命令都在工程根目录、已激活本轮虚拟环境中串行执行。

```sh
python -B scripts/regression.py
python -B scripts/modes9.py
python -B scripts/qualification.py
python -B scripts/study8.py
python -B -m integration.run7
python -B scripts/paste10.py samples/r10/design --check
python -B scripts/verify_r6.py DELIVERY_ZIP EXTERNAL_RECEIPT
```

按本轮固定 [R9_CHALLENGE.json](https://github.com/yfei7131-source/-agent/blob/441ec79e9bb99ec3b25d74fc643522d68aa17aab/v02/R10/R9_CHALLENGE.json) 下载原始 Blob 至工程外。用 `python -B scripts/score10.py CHALLENGE_PATH runtime/score.json` 核哈希和分母。索引从 0 起，rows 各列为原行号、类别、是否全对、是否排除 R9 内部同句后仍保留。新的独立盲测不计入任何既有题、同人题和改写题。

## 本机设置与费用

在[国产模型设置](http://127.0.0.1:8765/#models)显式选模式与模型，通义千问使用北京业务空间。应用设置即清除旧凭据。只能由使用者在本机输入、替换和撤销，10 分钟会话到期，刷新费用可查账。更低上限优先，停用将该范围降至 0。撤销本机副本不撤销厂商端令牌。配置、切换、启动、健康检查和正常回归均无付费许可。云端不接受工程内容，混合模式的工程路径仍在本机。严禁把任何凭据、受限输入或账户证明放入仓库。

[官方费率核对](../evidence/r10/rates.json) 记录两家当日接口、价格版本和对照。DeepSeek 按高峰未命中输入 2、输出 8 元/百万 token，千问 Flash 北京按最高阶输入 1.2、输出 12 元/百万 token 保护。关闭思考、联网和批处理。按 1,048,576 输入 token（包含所有上下文与工具）与 128 输出 token 的保守上界分别向上取整，额外税率和最小计费单位必须经复核。无其他费项且按微元计、零附加税的假账本单请求上界为 2,098,176 和 1,259,828 微元。真实账户条件缺失时不能套用此算例。普通与流式各一次，工具单独三次请求，只有两次固定 ping 与 pong，最后 OK。每次反馈都新申请，不转发自由文本或模型返回的 ID。无自动重试、跨服务回退或账号设置更改。

真实账本独立于源码及 ZIP。唯一计费写者是受控 Windows 原工程，WSL 只读同一轮账本。服务启动禁止建账。SQLite 写事务内以整数微元同时检查厂商及合计，已结加待结加本次上界不得超过任一限额。待结列已含预留，不重复相加。落盘并核一次性请求绑定后才发送。损坏、旧快照、版本不符、封存或时间回退阻断。数据库和外置见证文件任一缺失均不得重建。两者同时被替换时，本地摘要无法独立证明新鲜度，真实发送还需独立账户证明核对最新见证。终账按原许可绑定和请求号幂等核销，超时、取消、断线、崩溃一律保留全额至可信终账。单个连接的 usage 不能释放额度。

控制器只读经独立审核的账户条件与受管机器策略中的摘要，绑定本次凭据代次、工作空间、厂商、轮次、价格版本、硬停费、禁自动充值、税费、时效和账本见证。无此信任材料即拦截，不接受客户端自报。此轮无独立账户证明与可信终账，不具备官方实付成功样本。封存后只保留待结核销，不得新增请求或自行重建授权。可复验入口为设置页的生成、流式、工具复验按钮以及 `python -m pytest tests/r10/test_cost.py -q`。预期未配置或已封存时显示阻断。跨系统用同一空白测试目录的 `test-handoff-r10` 子路径，依次运行 `python scripts/handoff10.py PATH create`、在另一系统以同一目录挂载路径运行 continue、回到前者运行 check。仅限隔离假账本，服务不会从该路径取得真实授权。

## 真板、工艺与本地推理

原件不入包。只按 [公开原件登记](../evidence/r10/sources.json) 和历史固定摘要恢复已授权输入。KiCad 9 系统 Python 及隔离 OCCT 环境分别运行。下列 BOARD_DIR 包含固定的 prior 和 Sofle 两个原件。READONLY_SNAPSHOT 只在已有本机授权时使用，不随包分发。

```sh
python -B scripts/field_inputs.py BOARD_DIR
python -B scripts/public_inputs.py COMPAT_DIR
python -B scripts/field_ui.py --authorized BOARD_DIR
python -B -m integration.run7 --authorized BOARD_DIR --snapshot READONLY_SNAPSHOT
python -B scripts/compare.py READONLY_SNAPSHOT
python -B scripts/paste_source.py BOARD_DIR/Sofle.kicad_pcb runtime/custom.json
/usr/bin/python3 -B scripts/paste_reference.py BOARD_DIR/Sofle.kicad_pcb runtime/native10.json
python -B scripts/paste10.py runtime/vectors
uv pip install --require-hashes --only-binary :all: -r scripts/cad9.lock
python -B scripts/carrier10.py samples/r10/design --check
python -B scripts/carrier10.py runtime/solids
```

用二进制比较 runtime/custom.json 与 samples/r10/design/custom.json，runtime/native10.json 与 evidence/r10/native10.json。先在副本修改 parameters.json，基准为 R9 原保留坐标和 250 个 ID。两面统一为正面俯视的板坐标，禁止误作背面已翻转的生产文件。异形叠加矩形锚点和描边多边形，在 1 nm 网格合并后内缩。SVG 单独解析并与原生铜形的内缩比较，重算面积、周长、面积比、体积和桥距。回流和波峰每套为同坐标系主体及两个可拆压扣，按 carrier.json 的路径装卸。公差、热膨胀和元件避让按参数假设，未经实物验证。保留 MIT 署名和 [变更声明](../samples/r10/design/NOTICE.txt)。

```sh
python -B scripts/local7.py --bundle VERIFIED_BUNDLE
python -B scripts/local7.py --bundle VERIFIED_BUNDLE --authorized BOARD_DIR --snapshot READONLY_SNAPSHOT --semantic
python -B scripts/local7.py --bundle VERIFIED_BUNDLE --authorized BOARD_DIR --snapshot READONLY_SNAPSHOT
uv pip install --require-hashes --only-binary :all: -r scripts/vision9.lock
python -B scripts/vision9.py VERIFIED_VISION VERIFIED_BUNDLE
python -B scripts/vision10.py VERIFIED_VISION VERIFIED_BUNDLE
```

第一条为单独启动本机工作台，先关闭再运行其余命令。仅限已校验的 Windows CPU 包，依 [语言模型](../evidence/r7/engine.json) 和 [视觉模型](../evidence/r9/vision-source.json) 核对，权重不入包。使用模型时本机先提语义计划，再校验和选具。无模型的离线模式保留确定性语法。报告的绑定中 strict 表示开边界。spans 以 NFKC、大小写折叠、去空白后的字符偏移计，左闭右开。测量分辨率按 resolution 字典、绝对不确定度按 uncertainty 字典提供，单位与输出同。无分辨率的严格边界阻断，旧闭合设定值按名义限制比较。所有现场控制仍需独立实测、签审和复验。
