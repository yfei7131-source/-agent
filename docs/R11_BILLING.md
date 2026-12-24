# R11-R1 国产模型与费用门禁

本版只限本机辅助评审。正式请求两家均为 0/3，缺独立审核方公钥、已复核的唯一账本和有效账户证明。公开包的受信公钥指纹集为空。网页、环境变量、API Key 和测试夹具均不能加入信任锚。已封存的轮次禁止再请求。旧版 Windows 注册表和工作区锁不再参与产品鉴权。

## 本机复验

1. 启动后打开[模型设置](http://127.0.0.1:8765/#models)，选择云端或混合模式、厂商和模型。通义千问仅用北京业务空间。应用会清空原凭据。仅在本机密码框填写，保存后立即清空输入。服务端使用最长 10 分钟的会话，替换或撤销会清空旧凭据、轮换绑定并中断在途调用。
2. 展开「账户证明与费用预检」。在已获专项批准且未封存的环境中，独立审核方须通过厂商官方账户、合同、税务、扣费单元、不开启自动充值、账户硬停、境内服务范围、唯一写者及最新已结和在途账目核对当前会话。公开价目和用户勾选不能证明这些条件。不得把密钥、工程数据或账本发给模型。
3. 仅导入获授权审核方提供的本机签名 JSON。页面显示费用上界、有效期及阻断原因。选择对应的单项复验，普通与流式各一条请求，工具以固定两次空参数 ping 和固定 pong 最多三条。每次预留后在进入传输前复核取消、凭据代次、账本见证、签名时效和请求绑定。流式预览只允许 O 或 OK，必须再核对结束标志与用量。状态、费用和脱敏请求号留在本机。
4. 「撤销本次证明」轮换挑战。换凭据、换模式、换账户、证明到期、账本更新和尝试后均需重新核验。下调限额本轮不可恢复，停用即降至零。任何未明费用按全额待结，不因重启和超时释放。正式账本封存后只允许独立签署的待结对账。

## 审核接口与阻断范围

费控入口沿用 mfg/api.py 注册的 Controller。旧 probe 和 wire 只能接受 MockTransport。MFG_BILLING_HOME 指向本机受控的唯一既有账本父目录，默认使用用户主目录下 .omega-manufacturing。账本为 MFG-V02-R11/round.sqlite 和同级外置 MFG-V02-R11.witness。程序不创建真实账本，不从旧轮次重领额度，不推断空账。必须由唯一获授权的账务写者在独立对账后提供。双系统只续用同一份，禁止复制并行。SQLite 写事务同时核个人限额、厂商与总账，任一见证不符即关闭。账本和见证同时被替换时，本机摘要不能独立证明新鲜度，审核方必须外部核对最新见证和唯一写者，不能确认则停止。

账户包仅含 public、signature、claims。前两者为标准 Base64 编码的 Ed25519 DER SubjectPublicKeyInfo 和分离签名。签名对象为 ["account",claims] 的 ASCII JSON，键排序，分隔符无空格，禁非有限数。OpenSSL 3 验签，受信公钥 DER 的 SHA256 指纹须由独立审查的发行策略预置。严禁自行添加或用测试钥匙放行。终账使用独立 final 域、独立信任集及 round、request、binding、final_micro、provider。网页不提供结算入口。

claims 完整匹配页面的 challenge 字段（round、provider、workspace、binding、model、version、price、witness、ticket_hash、mode），另含以下字段，任何缺失、重复或多余字段拒绝。

|字段|口径|
|---|---|
|account|独立核验的账户代号，64 位十六进制摘要|
|issued、expires|UTC 整秒，最长 180 秒|
|operation|generate、stream 或 tool|
|quantum、tax_bp|整数微元计费粒度和附加税上界基点。须能证明该上界涵盖所有收费项|
|no_recharge、hard_stop、inclusive、cn_only、reconciled、sole_writer|全部必须经独立核实并为 true|

## 公开价格复核

2026-12-25 北京时间，按元每百万 token。价格版本 2026-12-25.1，禁用思考、批处理、联网和显式缓存。工具定义、历史和全部输入按缓存未命中峰值和 1,048,576 token 保守上界预留。输出最多 128 token，若推理另计或无法强制上界则拒绝。两个分量分别乘含税因子后按计费粒度向上取整，再相加。

|模型与接口|缓存命中 / 未命中 / 输出|假设无附加税、微元粒度时单次上界|
|---|---|---|
|[DeepSeek-V4.1-Flash-1214](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) · deepseek-flash · [api.deepseek.com/chat/completions](https://api-docs.deepseek.com/zh-cn/api/create-chat-completion/)|空闲 0.02 / 1 / 4，高峰 0.04 / 2 / 8|2.098176 元|
|[qwen-flash-2025-07-28](https://help.aliyun.com/zh/model-studio/qwen-flash) · [北京 WorkspaceId.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/chat/completions](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope)|≤128k 为 0.03 / 0.15 / 1.5，至 256k 为 0.12 / 0.6 / 6，至 1m 为 0.24 / 1.2 / 12|1.259828 元|

DeepSeek 同时保留五次最坏费用将超过 10 元，必须先取得可信终账释放差额，不能降低预留或借用另一厂商额度。实际税费、舍入和硬停条件尚未取得两家账户级证明。

## 离线复现

在已安装依赖的工程根目录执行以下命令。测试签名只用于临时假账，使用 OpenSSL 3（Windows 的 OpenSSL-Win64 或 Git for Windows，Linux 的 /usr/bin/openssl）。不需要真实模型凭据。

```sh
python -B -m pytest -q tests/r11/test_billing.py tests/r10/test_cost.py tests/r9/test_routes.py
```

R10 在预留后至传输前收到取消事件仍进入模拟传输 1 次，且重复 op 字段返回 HTTP 200。R11 目标分别为零次和 HTTP 400。分组证据见 [billing.json](../evidence/r11/billing.json)，签名夹具成功不计真实调用或中央验收。
