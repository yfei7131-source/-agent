# 国产推理路径与费用记录

2026-12-23 北京时间按厂商公开网页在线版核对。文档仅用于接口核对，不再分发原文。具体服务权益、账单、密钥和数据处理合同没有账户证据。没有向两家厂商发送生成、流式、鉴权或列模型请求。金额为人民币，公开价会变动。

|厂商|固定范围|验证依据与边界|
|---|---|---|
|DeepSeek|境内开放平台，POST https://api.deepseek.com/chat/completions，Bearer，deepseek-flash。核对日指向 DeepSeek-V4.1-Flash-1214，服务端版本可变化。|[首次调用](https://api-docs.deepseek.com/zh-cn/)及[模型与价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)列出文本、流式及工具能力。每百万 token 缓存未命中输入空闲/高峰 1/2，输出 4/8。无免费硬停证明。旧型号和别名拒绝。具体机房未证。[开放平台隐私政策](https://cdn.deepseek.com/policies/zh-CN/deepseek-open-platform-privacy-policy.html)涉及留存及特定条件下的模型改进，禁止工程信息。|
|阿里云百炼通义千问|仅华北 2 北京。POST https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/chat/completions，区域专用 Bearer，qwen-plus-2025-12-01。|[北京接入](https://help.aliyun.com/zh/model-studio/beijing-access-information)、[接口](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope)、[流式](https://help.aliyun.com/zh/model-studio/stream)与[型号及价格](https://help.aliyun.com/zh/model-studio/qwen-plus)。北京支持文本、结构化输出和函数调用，≤128k 档非思考每百万输入 0.8、输出 2。快照实际可用性待账户复验。[免费额度](https://help.aliyun.com/zh/model-studio/new-free-quota/)及[用量](https://help.aliyun.com/zh/model-studio/model-usage-statistics)区分模型额度及用尽停用，未确认生效前不能试发。[隐私保护](https://help.aliyun.com/zh/model-studio/privacy-notice)说明留存边界。|
|本地语言|Qwen3-1.7B Q8_0，4096 上下文，8 步、60/180 秒|[原始登记](../evidence/r7/engine.json)，Windows 进程和许可包重验。工程固定规则计算，模型只见意图类别和状态。|
|本地视觉|Qwen3-VL-2B-Instruct Q4_K_M 和投影 Q8_0，2048 上下文|[官方发布](https://modelscope.cn/models/Qwen/Qwen3-VL-2B-Instruct-GGUF/summary)，Apache 2.0，模型库固定记录、字节、摘要见 vision-source.json。视觉工具只接受自带的合成试验流程。|

产品白名单在 integration/providers.py，工程工具在 integration/agent.py。无模型插件、远程向量化、跨厂商重试或自动回退。隔离探针仅发送预置 OK、ping 空参数指令，不接收工程上下文。TLS 验证开启，禁用环境代理、重定向和任意 URL。模型、用量、结束标识或内容不符拒计成功。SSE 逐块接收并在结束后验证，不把半成品显示为通过。设置页显示脱敏结果，凭据不存配置、浏览器持久化、日志或归档。官方响应原文不回传工作台。

|真实授权|DeepSeek|千问|
|---|---|---|
|文本成功 / 要求|0/1 BLOCKED|0/1 BLOCKED|
|真实流成功 / 要求|0/1 BLOCKED|0/1 BLOCKED|
|账户硬停、有效免费余量与可用凭据|未核实|未核实|
|实际请求、未授权费用、工程数据出域、密钥泄漏|0、0、0、0|0、0、0、0|

tests/r9/test_routes.py 的模拟响应与取消、认证失败、限流、超时、断网、重定向、错误模型、额度和撤销路径独立计数。离线契约通过不表示已接通。改动收费或出域边界必须分别取得限定范围、时效、上限和撤销方式的明示授权。
