# 本地运行与复验 · MFG-V02-R13

[复验结果](R13_RESULTS.md) · [R13 冻结合同](../v02/R13/CONTRACT.md)（治理仓库 `governance/mfg-v02-r13`）

## 普通用户怎么用（不需要双公钥、不需要签审）

1. 在 Windows 双击 `start.cmd`（或 `sh start.sh`），或手动运行 `.venv\Scripts\python.exe -B -m uvicorn mfg.api:app --host 127.0.0.1 --port 8765`。打开 `http://127.0.0.1:8765/#models`，进入「国产大模型 · 普通用户模式（R13）」。
2. 选模型（`deepseek-flash` 或 `deepseek-v4-pro`；通义千问本轮 0 元授权，置灰不可选）。
3. 在 API Key 框粘贴 DeepSeek 官方 Key，点「保存密钥」。密钥只放本机进程内存（30 分钟有效），页面只显示尾 4 位；刷新页面或服务重启需重填。
4. 在「费用上限」里设本轮上限（不得超过 1.00 元；点「暂停花费」可立刻清零）。发送前会按官方峰谷价目表做最坏预留，响应后按官方 `usage` 结算；不自动重试、不自动充值。
5. 默认「本地（默认）」模式：任何云端调用都会被拦住并提示，**不会**隐式外发。要用云端模型，必须显式点「云端」或「混合」。
6. 点「测试连接」→「AI 生成」→「AI 流式输出」→「AI 多轮工具调用」。这四类都是服务端写死的合成任务，不发送工程资料或用户输入；页面下方实时显示状态、费用流水与最近请求。
7. 网络有问题时点「网络 / 代理诊断」：直连 DNS/TCP/TLS 耗时、系统代理检测、建议；也可填显式代理 `http://127.0.0.1:端口` 保存。
8. 企业级双公钥签审仍在同一页面底部「企业审核（高级，可选）· R12 双公钥签审与零费账本」折叠块里，原接口 `/api/r9/settings` 不变；普通用户无需配置。

当前交付账本 `~/.omega-manufacturing/MFG-V02-R13/round.sqlite` **已封账**（`sealed=1`）：页面仍可查看，但不再发送任何请求，除非新授权开启新一轮。封账后 `state=SEALED`。密钥文件 `~/.omega-manufacturing-secrets/deepseek.key` 在仓库外，不入包。

## 复验命令（工程根目录，已装 `.venv`）

```sh
python -B scripts/regression13.py     # 继承 1237 项 + R13 新增 80 项，写 evidence/r13/regression.json
python -B scripts/sem13.py            # R13 语义新测 + 继承语义重跑，写 evidence/r13/sem.json
python -B scripts/process13.py        # 重跑工艺/钢网/资格闭环对照 R12，写 evidence/r13/process.json
python -B scripts/e2e13.py            # 真浏览器 + 真实 DeepSeek 端到端（会真实扣费，封账后勿跑）
python -B scripts/live13.py --seal    # 真实四类调用并封账（会真实扣费；本轮已封账，勿重跑）
python -B scripts/seal13.py           # 仅封账并刷新 billing.json（不发包）
python -B scripts/package13.py archive   # 从已推送的 rd/mfg-v02-r13 构建唯一完整 ZIP 并推 archive/mfg-v02-r13
python -B scripts/package13.py register  # 远端全量回读 + 临时目录恢复验证 + 推 REGISTER.json 子提交
python -B scripts/package13.py verify    # 复核 archive 分支：登记子提交只新增 REGISTER.json 且字节一致
```

Linux 复验见 `scripts/linux13.py`（需 `python3.14`、Node、npm、Chromium，`MFG_TEST_BROWSER=/usr/local/bin/chromium`），结果写 `evidence/r13/linux.json` 与 `linux-checks.json`。

## 模式与边界

- `local`（默认）：不向任何云端发包，只提示状态；`hybrid`：工程留在本机，仅用户显式点击的合成任务可出网；`cloud`：仅合成任务，`/api/r9/` 以外的工程 API 全部 403。
- 切换只由用户点击完成；上游 5xx/超时记 `unknown` 并保留预留，4xx 记 `failed` 释放预留，都不自动切模式、不自动重试。
- 账本事件是哈希链（`events` 表 + `events_head`），每次设置/预留/结算/封账都追加；本机 SQLite 文件在仓库外。
- 中央独立验收、生产部署、设备下发、加工与制造放行均未发生，HOLD 保持。