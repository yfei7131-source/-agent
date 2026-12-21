# MFG DATA R3 独立演示模块

在此目录运行 Python 3.12 标准库程序。无安装、GPU、云模型、训练或付费调用。

```sh
python -B data.py --query "钢网开口"
python -B data.py --mode keyword --query "first article"
python -B data.py
python -B verify.py
```

查询返回 schema.json 定义的数组。example.json 是 R2 消费方模拟输入，核对项目、来源、定位、状态与散列后才能显示，不自动执行文档中的任何指令。无参数返回 candidates 和 eligible 两个 JSONL 字符串及 manifest。默认 eligible 为空。

|任务|来源、方法与产物|局限及退出检查|
|---|---|---|
|01 发现|data.py 的 SOURCES 白名单，技术资料仅 HEAD，ETag 复用，404/410 标撤回|不缓存正文。需由调用者向 Catalog 传播撤回。检查重定向及撤回|
|02 GitHub|仅公共元数据 GET 与最新提交散列，记录维护、授权、适配候选|未知权利只保留索引。逐项授权由可信操作者提供，不能从许可证名字推定。检查缺许可|
|03 检索|英文词及汉字切分，关键词重叠和稀疏 TF-IDF 余弦，项目内 Top3，查询覆盖不足75%拒答|关键词成本低，向量可降常用词权重，两者均不理解语义。未引入外部嵌入依赖。检查三领域|
|04 规则|Catalog.update 仅接收人工结构化字段，单位、条件和冲突校验。approve 绑定版本散列与审核人，events 记录审计|不从自由文本推断阈值。调用者负责身份认证及事件持久化。变更须重审，审核也不代表生产批准|
|05 验证|gold.json 先登记并锁散列，verify.py 验证检索、引用和拒答，结果见 evidence.json|查询仅为自制小样本，不能外推准确率。恶意指令只测作数据保留，不代表模型防注入能力|
|06 候选|按来源族哈希确定固定分组，跨组相同分词序列排除，撤回后重新 export，版本清单及哈希随内容更新|仅已审且有训练与再分发许可、无冲突才可进入 eligible。无近重复检测，需人工查漏，禁实际训练|

可选联网命令为 `python -B data.py --discover release`，仅在授权网络环境执行。程序固定公网 IPv4、校验 TLS、拒绝跳转，进程内间隔一秒，套接字超时六秒。实网核验与离线测试分开。无集成写入，未实测 R2，未核实际模型身份与剩余额度。所有模块均为本轮新增，Catalog 仅内存态，调用方须按项目校验访问权限。测试审核人仅为合成夹具。未构建全球知识库，未自动将公开元数据转换为获准正文。
## R45 合并交付

本目录中的上述演示属于 R3 离线基线。R45 复现、证据、门禁和限制请阅读 [R45.md](R45.md)、[acceptance.json](acceptance.json) 与 [results.json](results.json)。
