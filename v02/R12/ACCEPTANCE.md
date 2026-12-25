# R11-R1 中央验收｜限定接收 PARTIAL / HOLD
工程 3940a80c1fa3b6553c2711304f55e05c422bbe3b Tree e3991a445c970c0c0f67b3ed7d9f83eaab398261
原归档 284c898c44cccf861ac5afb4b49fcc2050c3a689 Tree 220fe9262040185bc0feef6f960f3b58fbfb1b5a
登记 1bf23f4bf2e5d08e21de9377fbd4c79fef704e13 Tree b5478133f3dc47b27dead3a65ea78012ec81a583 delivery/r11/REGISTER.json Blob f4295569aa3ff7801a062c660ec47a0325fbc841
delivery/r11/MFG_V02_R11_DELIVERY.zip 3769977 bytes SHA256 806ebb6c7d9b900b0f61f19a702d4ced7d94b5d5d0c0061b1c91c7c35a9f49a9
中央已独立实取ZIP核509工程Blob、CRC 512、清单510/511、登记证据39/39。Linux scripts/regression.py 993/993含新增166，前端检查构建通过。Windows 993仅执行方报告。固定挑战240/240，排除旧题重合235/235。SVG 126+124有效，最小间距0.41021mm。新版波峰主体STEP/BREP各单一有效实体，五类NPI XLSX各32行，实测签审待补。不得据此认定实体制造、模型或现场验证通过。
P0仍开放。tests/r11/test_sem_scope.py 的solve，分辨率与误差各1ppm。原八句均99，严格小于100得98。新增“请避免残氧超过100ppm”“防止残氧超过100ppm”“残氧务必避免超过100ppm”“残氧未超过100ppm”“残氧没有超过100ppm”均误判lower并给349，release=False。前三句应约束上限，后两句仅描述事实，不能启动优化。
官方实测0/6，登记两家请求、已结和未决均0，未核厂商终账。integration/attestation.py中ACCOUNT_PINS和FINAL_PINS为空，integration/billing.py真实路径不能仅凭Key完成验证。原账已封存。执行方报告本地规划4/5，独立盲测0/300、人工已核引用0/1、签审关闭0/1，齐套双版、设备工艺实测和独立视觉标注未齐。不得重开旧轮或推算全项目百分比。