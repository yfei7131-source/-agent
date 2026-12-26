# Ω 制造工程工作台 R15 · Windows x64

工程候选，制造 HOLD，中央独验待办。本程序不连接设备，不批准生产。Windows 10/11 x64 需正常启用系统 .NET Framework 和本机浏览器。首次展开请预留约 350 MB 可写空间，工程与历史版本另计。EXE 未做 Authenticode 签名，请先对照交付摘要。如单位策略禁止未签名程序，请交管理员核验。

## 使用

1. 将 `Omega-MFG-R15-Full.exe` 放在本机，核验摘要后双击。启动器优先在 Edge 应用窗口打开同源工作台，也支持默认浏览器。重复启动会复用当前服务。不要从书签进入过期端口。
2. 在主工作台建立项目，导入登记原件或选择随附双版 Sofle。可先离线输入“请计算钢网厚度0.1mm，矩形开口长度0.5mm，宽度0.3mm 的面积比、宽厚比及理论体积”。离线引擎可复算、评审和导出。程序不内置模型权重。缺少权重时继续使用离线规则，按需由本人启用 DeepSeek。
3. 使用模型前在本机设置里输入自己的 API Key，核对模式、限额和公开问题范围，再主动确认请求。不要附带私有资料。研发自动付费为零。请在工作台内正常退出以结束后台服务。单独关闭浏览器窗口可能保留服务，重新双击即可返回。

当前 Windows 用户的 `%LOCALAPPDATA%\ZYD\OmegaR15\data` 保留项目、恢复记录、费用控制与当前用户 DPAPI 密文。请保护整个目录，切勿发布到 GitHub。删除密钥请使用本机清除入口。R15 新构建复用该数据目录，程序文件独立按内容分目录。先退出旧 R15 进程再启用更新版。R14 的设置、资料及加密密钥留在原处，R15 不读取旧凭据，也不继承旧费额。首次使用 R15 请自行配置。如密文损坏，程序保持未配钥状态，等待本人修正。

## 启动和修复

启动器每次复核内嵌资源 SHA256 与展开目录的全部文件。检测到程序文件损坏时，将原程序目录隔离为 `damaged-*`，再展开新副本，数据路径保持独立。检查空间不足、目录只读、文件锁或系统安全策略时，保留服务数据与未决费用记录。异常退出后重新双击，不会自动续发计费请求。

服务只绑定 IPv4 回环并持有原始监听套接字。首选端口 8765，冲突时由系统分配空闲端口。启动器先核对进程和会话证明，再进入当前服务的浏览器会话。浏览器以 HttpOnly、SameSite=Strict 会话访问，校验 Host、Origin、写请求头及来源。不要分享启动地址或 session.json。同一 Windows 账户内受信任应用共享该账户权限。防护范围不含已控制本机账户的恶意程序。

## 构建与复查

以下命令仅供研发复建。完整交付包先核验并解到独立目录。在其根目录运行。使用 Windows x64、CPython 3.12.16、uv 0.13.7、Windows 自带 .NET Framework x64 csc，以及仓库已有 Web 构建锁。Windows 随系统提供的版本参阅 [Microsoft 版本说明](https://learn.microsoft.com/en-us/dotnet/framework/install/versions-and-dependencies)。使用 [uv 管理的 CPython](https://github.com/astral-sh/python-build-standalone) 构建 20261026，依赖按 full/wheels15.lock 的哈希选取二进制轮包，full/runtime15.lock 对实际收录的 1886 个依赖文件再次逐项验 SHA256。启动器和编译过程不运行旧 R14 打包脚本。

在已验证的源码树中从头构建，首次准备依赖需要联网。桌面运行和下面的复用构建均不需要联网。

```powershell
npm --prefix web ci
npm --prefix web run build
python full/build15.py --provision --out ./rebuild/Omega-MFG-R15-Full.exe
```

完整包内的 MANIFEST.json 提供源码摘要。封包前也可用 `--inputs` 指向含 paths 映射的已冻结文件索引。缓存已按锁准备时改用 `--cache <目录>` 代替 `--provision`。源码索引不匹配即停。只使用当前运行模块、已登记样板、指定证据文件及 Web 编译产物，不收集工作空间、用户目录或项目账本。附属许可文本位于展开目录的 LICENSE.txt、vendor 内各包许可及 full/web15.txt。

离线复建从经外部收据核验的原 EXE 取回锁定运行依赖和前端编译产物，重新读取原始工程模块和样板，编译新的启动器。请将下例占位值替换为收据中的原 EXE SHA256，目标目录不得已有同名文件。比较日志中 payloadSha256。编译器嵌入的时间与模块标识会随重编译变化，原始 EXE 的逐字节核验使用收据中的原件摘要。

```powershell
python full/build15.py --reuse ./Omega-MFG-R15-Full.exe --sha256 <经核实的EXE摘要> --out ./offline/Omega-MFG-R15-Full.exe
python scripts/desktop15_check.py ./Omega-MFG-R15-Full.exe ./isolated-check --browser 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
```

验证脚本需研发环境 psutil，指定浏览器时另需 Playwright。第二参数必须是尚未创建的临时目录。测试只在其中运行独立配置副本，生成随机模拟凭据，验证真实 DPAPI，测试受控文件损坏和本次子进程强制退出，不触及现有工程。可加 `--previous` 和经核验的早期 R15 候选 EXE 实测跨构建保留。远端恢复使用 `--recovery` 复查单版实板、文件重读、重启与计算。脚本会写入临时目录的 desktop15.json。离线工作流轨迹与真实云模型调用须分开统计。

## 证据范围

[evidence/r15/desktop-probe.json](../evidence/r15/desktop-probe.json) 留存 R14 固定端口反例和 R15 隔离候选，不替代最终构建回归。实机为 Windows 11 专业版 10.0.26200，测试进程未提升权限，运行环境 PATH 仅含系统目录。主机已安装开发工具，未获得没有开发工具的第二台干净 Windows 或不同 SID，真实双击窗口、异账户 DPAPI 拒绝与干净系统兼容仍需另测。测试使用的随机值不具备云端调用能力。内置设计交换文件可直接重读，重建完整 CAD 设计仍需相应研发工具链。

