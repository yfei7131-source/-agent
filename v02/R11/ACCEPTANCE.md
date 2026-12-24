# MFG-V02-R10-R1 中央独立复验｜PARTIAL / HOLD
工程 e67ef4737f0824e924c5b9f458adef9a3b828c87 tree 0935ad222fb9fe83870b47c66120c0f77e45dbbe
归档 62710dbebbfc96f8c55799dd8e30776c883bf328 tree c97acbdedf3a905bf3791ade11230302993d1504
delivery/r10/MFG_V02_R10_DELIVERY.zip 2946010 bytes SHA256 a47de0daa102c0928766ea112d323e6f21ac37a9a92277c4eee6bf42eeba1951
中央实取ZIP，核工程Blob 439/439、CRC 442/442、双清单440/440和441/441。Linux scripts/regression.py 退出0，77+32+75+124+155+158+170+18历史+18门禁=827，前端检查构建通过。Windows 827仅执行方报告。scripts/score10.py 固定题240/240，剔除旧集重合235/235，非独立盲测。SVG正反126+124有效，最小间距0.41021mm。FreeCAD读取回流、波峰共6件各STEP/BREP均单一有效实体，非实物验证。
P0-01 OPEN。固定工程用runpy.run_path('tests/r10/test_semantics.py')['solve']调用“残氧{前缀}超过100ppm”，step=u=1，观测400。前缀“不”得upper 99；不能、不得、不可、不允许、禁止、严禁、不应七项均误取lower严格下限，输出349，release=False。integration/planner.py 265–285局部替换遗漏否定范围，错误传入优化器。要求等价上限99。
evidence/r10/billing.json请求0，已结与未决均0，未核厂商账单。两家真实0/6。integration/billing.py proof依赖Windows策略、可信材料、工作目录与运行锁，Key单独不足。不得打开旧锁。执行方报告视觉定位5/6、负例误报3/3后拦截、9项转人工，独立盲题0/300、已核引用0/1、逐版26项未闭。中央未复验真实模型、现场数据和双版闭环。工程限定接收，禁止生产部署、加工及制造放行。
