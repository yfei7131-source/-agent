# R12 国产官方模型与零扣费验证

本轮付费上限为 0 元，R11 账本和授权已封存。普通生成、流式和两次工具反馈的目标为每厂商各 3 项。没有可验证的独立审核材料和已生效的账户级零扣费保障，本次真实结果两家均为 0/3，未发请求，不能推断网络、凭据或账单正常。禁止在封存后重开本轮。

## 账户条件

2026-12-25 北京时间复核。以下为公开人民币原价，每百万 token，按输入未命中 / 命中 / 输出列示。暂不采信折扣。

|厂商与模型|最高档及其他档|账户核验条件|
|---|---|---|
|[deepseek-flash，DeepSeek-V4.1-Flash-1214](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)，[聊天接口](https://api-docs.deepseek.com/zh-cn/api/create-chat-completion/)仅 api.deepseek.com/chat/completions|高峰 2 / 0.04 / 8，空闲 1 / 0.02 / 4|[余额接口](https://api-docs.deepseek.com/zh-cn/api/get-user-balance/)不能证明超额停用或关闭充值。没有厂商侧强制零扣费及无自动充值的独立证据时阻断。|
|[qwen-flash-2025-07-28](https://help.aliyun.com/zh/model-studio/qwen-flash)，仅[北京业务空间](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope)的 WorkspaceId.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/chat/completions|≤128k 为 0.15 / 0.03 / 1.5，至 256k 为 0.6 / 0.12 / 6，至 1m 为 1.2 / 0.24 / 12|核实北京、精确快照、账户、有效期、[免费额度用完即停](https://help.aliyun.com/zh/model-studio/new-free-quota/)已生效、无自动充值。配置传播有延迟，刚开启或只有余额记录不能放行。|

按未命中最高档保守覆盖输入 1,048,576 token（含工具、上下文），关闭思考，限输出 128 token。每分量按已核税率和最小计费粒度分别向上取整再求和。零附加税且微元粒度时，单次价目上界分别为 2.098176 元和 1.259828 元。实际税费、舍入、推理和其他费项须独立核实，公开价无法单独确定账户含税上限。只有已证明全程不会扣费、不会消耗付费余额，才允许使用 0 元请求上界。每次工具续轮重新核预留，禁止充值、重试和自动切换。请求只含服务端固定合成指令及空参数 ping、固定 pong。真实工程与个人输入始终留在本机。

## 独立管理员部署

普通操作者不能导入信任根。由独立机器管理员核对两名独立审核方提供的 Ed25519 DER 公钥及通过独立可信通道取得的 SHA256 指纹。不得自行签发、使用测试密钥、以待安装文件的本地计算结果代替独立核验，或把私钥、真实账户材料、账本放入工程。管理员仅在受信任、不可由普通用户改写的安装环境运行下列命令。示例中的大写参数均为占位符。

```sh
python -B -m integration.trust12 install --account ACCOUNT.der --account-sha256 APPROVED_ACCOUNT_SHA256 --final FINAL.der --final-sha256 APPROVED_FINAL_SHA256 --expires UTC_EXPIRY_SECONDS
python -B -m integration.trust12 status
python -B -m integration.trust12 revoke
```

前两行用于安装与核对，最后一行仅在撤销时执行。到期时间使用 Unix 绝对秒数，最多 24 小时。轮换重用 install，保留安装标识并更换代次。撤销、轮换和到期使旧账户证明失效。Windows 通过系统接口定位 Program Files，要求标准管理员保护 ACL，Linux 使用 /etc/omega-mfg-r12.json 且须 root 所有、组和其他用户不可写。策略缺失或受损时拒绝发送。管理员必须保护安装路径、代次和时间源。离线用 OpenSSL 3 验签，支持 Windows OpenSSL-Win64 或 Git 自带版本、Linux /usr/bin/openssl。产品不提供 HTTP 管理员写入口。本次只在隔离目录实测策略读写与撤销，未执行系统级安装。

## 普通用户操作

1. 打开[本机模型设置](http://127.0.0.1:8765/#models)。本轮费用栏显示信任状态。账本父目录由受控部署指定 MFG_BILLING_HOME，默认用户主目录下 .omega-manufacturing。全轮只允许唯一账本 MFG-V02-R12/round.sqlite 及外部 MFG-V02-R12.witness。跨平台续用同一份且同一授权安装身份，不能复制并行。只有在确定首次启动且无历史请求时，才可由独立账务方核对页面启用字段，下发短时启用签名。已存在或遗失账本时先查明历史和未决，禁止另建。启动和健康检查不建账。
2. 选择云端或混合、模型和必要的北京工作空间，应用后在本机密码框临时配置 Key。保持默认本地模式则不调用官方端点。撤销、替换和切换会轮换绑定，凭据只在当前会话使用，最长 10 分钟。勿把密钥交给审核方、聊天或文档。
3. 展开账户证明与费用预检。独立账户审核方依据当前绑定和官方账户资料逐项核实零扣费保障，签发限定操作的短时证明。导入后核对操作、上界和时效，手动点击对应复验按钮。前端不提供自由提示、工具或地址。复验结束再查费用，任何未明请求保留待结记录，即使其金额为 0。
4. 可取消请求、撤销单项证明、撤销本机凭据或停用指定范围。停用在本轮不可撤回。账务方依据待结记录、厂商明细和签名域签发终账，由本机导入，重复导入不会重复结算。零费保障异常或实账有差异时立即停用并人工复核，禁止自动核销。

## 审核方接口

签名包只含 public（DER 公钥 Base64）、signature（Ed25519 分离签名 Base64）和 claims（精确对象）。签名输入是 [用途字符串, claims] 的 ASCII JSON，键排序、无空格、拒绝非有限数值，见 integration/attestation.py。签名材料不上传。三种用途分别如下。

- activation 由账务方签署。页面 activation 全字段原样，另加 expires（未来最多 180 秒）。必须确认首次、未封存、无旧调用且唯一写者。
- account 由账户方签署。页面 challenge 全字段及 account、guarantee_ref 两个 64 位小写十六进制摘要，另含 issued、expires（Unix 整秒，最长 180 秒）、operation（generate、stream 或 tool）、quantum（微元计费粒度）、tax_bp（附加税上界基点）、max_micro（整数 0）。no_recharge、hard_stop、inclusive、cn_only、reconciled、sole_writer、nonbillable、no_overage、no_paid_credit、active_hard_stop、credential_checked 均须独立核实为真。账户身份与 Key 归属由独立授权审核方核验，服务只持有随机绑定。无法确认则拒签。
- final 由账务方签署。round 为 MFG-V02-R12，另含 request、binding、provider 和 final_micro（整数 0）。终账不能改变预算。

仅靠本机无法排除管理员恶意替换策略，或账本和见证同时回滚。重新签署前必须独立核对安装、最新见证、历史费用与唯一写者。签名只核来源和完整性，不能替代厂商侧硬限制。

## 离线复验

```sh
python -B -m pytest -q tests/r12/test_billing12.py tests/r11/test_billing.py tests/r10/test_cost.py tests/r9/test_routes.py
```

[旧版反例](../evidence/r12/cloud_baseline.json)两厂均无发行信任锚。[候选复验](../evidence/r12/cloud.json)用临时双签发方、实际设置 API 和模拟传输完成六项，包含三次独立预留的双工具反馈。覆盖零费并发、错误用途、撤销、过期、重放、换钥、停用与幂等终账。夹具无真实发送能力，不计官方成功。
