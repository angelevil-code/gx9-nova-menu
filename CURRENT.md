> ## 🅿️ 2026-12-08 深夜 · 出差期间状态板（醒来先读这一段）
>
> **仓库已开源**：https://github.com/angelevil-code/gx9-nova-menu （500 文件，含 15 份真机日志证据）
>
> ### 真机已验证（今天）
> | 项 | 证据 |
> |---|---|
> | 4 页翻页（←/→）| `pagesw=5 page=3 ui=Focus` |
> | 强调色真变色 | 用户目击红条 + `edits=1` |
> | 按键链路 | `keys=17` / `keyreads=99` |
> | 退出（Fn2）| `verdict=HOOKED-THEN-RELEASED` |
>
> ### 今天的三个关键结论
> 1. **OSD 叠层破案**（`reports/osd-deep-2026-12-08.md`）：对焦点网格/四箭头属于**相机第 4 块平面（OSD）**，
>    由 `0x0407F9AA` 的 **`v[8]=0`** 单独关掉；`v[7]` 是我们自己的帧，**碰它必黑屏**。
>    离线验证 7/7 PASS。**已交 navv4 集成为 `OSDOFF=0/1`（默认 0）**。
> 2. **卡顿不是我们**（`reports/latency-2026-12-08.md`）：非交互 7 份日志全部 23.4–24.3 fps，
>    交互时掉到 1.66–11.85 fps；载荷自身每帧仅 209 条指令、整场最多占 2.3% ⇒ **97% 是相机在按键后自己停帧**。
> 3. **吞键方案被否**（`reports/keyswallow-2026-12-08.md`）：`0x062191A8` 是内部去抖锁存字，
>    相机读键走 `key+0x50` 记录 + IPC + raw ADC 旁路，写 0 只会让我们自己输入坏掉（双触发/组合键失效）。
>
> ### 回家的那一次飞行（4 步 + 1 项可选）
> 卡：`桌面\GX9卡-联合测试\`（**注意 CFG 必须过 `port/gx9/check_card_cfg.py`**；
> 今天踩过 `HOLD=180000` 超上限被静默回落成 15 秒的坑）。
> ```
> 插卡 → SET → ↓（看颜色）→ SET（确认）→ Fn2（退出）→ 关机取卡
> ```
> 判据：卡上出现 `NOVAUI.CFG`（44 B，`ACCENT=1`）= 持久化闭环；再插一次看颜色是否保留。
> 若 navv4 的 `OSDOFF=1` 已就绪，同一趟顺便看**对焦点网格是否消失**。
>
> ### 还在跑 / 待办
> - `navv4` agent：OSDOFF 集成 + 修"改值态按 ←/→ 翻页" + 修"首次落盘默认值" + 扩 2 页菜单
> - 台账 184 条（175 done / 3 wontfix / 6 open），open 里只剩 T154/T155 等一次飞行 + 4 条研究项
>
> ### 🆕 2026-12-08 23:40 · navv4 就绪（候选版，1,198 断言全过）
>
> | 项 | v3（已真机验证）| **navv4（候选）** |
> |---|---|---|
> | 页 / 行 / 值 | 4 / 17 / 76 | **6 / 28 / 121**（新增 Video 8 行、Overlays 3 行）|
> | 改值态按 ←/→ | 会意外翻页（缺陷）| **已修**（EDIT 早退 + `pageblocked=`）|
> | 首次落盘默认值 | Language 会被写成 0 | **已修**（adopt 页面值为基线）|
> | 相机 OSD 叠层 | 盖在画面上 | **`OSDOFF=1` 可关**（`v[8]=0`，只清 `+0x1CC` bit0）|
>
> - 产物：`out/GX9LDR_NAVV4.BIN` 207,472 B `ee57f176…`；新语言包 49,584 B `dfa9ce19…`
> - 门禁：`build_navv4.sh` 1,198 条断言全过；**7 个已发布 BIN 的 sha256 前后一致**（v2/v3 未被污染）
> - `verify_all.sh` 已把 navv4 加为第 21 道门
>
> **回家测试顺序（两张卡已放桌面）**
> 1. `GX9卡-navv4-OSDOFF0` —— 基线，确认 v4 没弄坏 v3 的动线（翻页/变色/保存/退出）
> 2. `GX9卡-navv4-OSDOFF1` —— 同 4 步 + **看对焦点网格是否消失**（按方向键时）
>
> 判定：OSDOFF=0 正常 + OSDOFF=1 网格消失 ⇒ **navv4 可替换 v3 并默认开 OSDOFF=1**；
> 若 OSDOFF=1 黑屏 ⇒ 立即断电（只写 RAM），保持 OSDOFF=0 用 navv4；若 OSDOFF=0 有回归 ⇒ 继续用 v3。
>
> ### ✅ 2026-12-09 00:37 · 全量门禁 **全部 PASS**（21 道，含 navv4）
>
> `verify_all.sh`：18 PASS + 2 KNOWN + 0 FAIL。navv4 已并入构建门禁。
> 修了一个门禁顺序依赖：navv4 的受保护清单原先把别的载荷的构建产物（`out/`、`out_zh/`）也算进基线，
> 整套门禁先跑别的构建时必然对不上 ⇒ 改为剪掉任何 `out*` 目录，只保护源码输入（已发布 BIN 另有 sha256 守护）。
>
> ## 🔬 2026-12-09 · 审计另一条路线（FuchaZ）后的结论与安排
>
> **借鉴**（都有我们自己的独立复核）：
> 1. **按键静音**：把发布者入口 `0x041B4EE4` 的 4 字节改成 `01 20 70 47`（`movs r0,#1; bx lr`，必须返回 1）。
>    对方真机 6.19 → **19.62 fps（只键）→ 23.37 fps（+触摸）**（天花板 23.77）；预期我们 1.66–11.85 → **20–24 fps**，
>    最坏等待 **~604 ms → ~42–50 ms**。我们复核 **22/22 PASS**。
> 2. "只读探针 → 确认激活 → 再写"的纪律。
>
> **规避**：
> 1. **绝不替换入口前 4 字节是 guard 分支的函数**（他们毁机真因：`0x0405056C` 的 `cmp r0,#9`/`bhs` 被跳过，`r0>=9` 进 `tbb` 越界）；
> 2. 不钩 builder 内的 `bl`（`lutcalls=0`，那条路不执行）；
> 3. 不写 LUT 图像段（步长 `0x20CC` 与声称的 `0x2104` 差 0x38 会写穿；签名闸门；槽未激活 `table[0]==0`）；
> 4. 不采信"中断上下文"解释（24 个宿主函数无 mrs/msr/svc，非 handler）；
> 5. 触摸静音留到阶段 2（`kswst=0x43` 那次触摸仍驱动 AF 框，未复验）。
>
> **安排**（一次只动一个变量）：
> ```
> 第 1 次  navv4 + OSDOFF=0   ← 卡已备好，确认 v4 基线
> 第 2 次  navv4 + OSDOFF=1   ← 卡已备好，看网格是否消失
> 第 3 次  navv5 + MUTEKEY=1  ← 等 navv5 出来我备卡，看是否不卡
> ```
> 全部通过后：`OSDOFF=1 + MUTEKEY=1` 设为默认，navv5 成为正式版。
> 详见 `reports/adopt-or-avoid-2026-12-09.md`、`reports/lut-audit-2026-12-09.md`、`reports/swallow-study-2026-12-09.md`。
>
> ### 🎯 回家最短路径（2 次插卡）
> ```
> 第 1 次  GX9卡-navv4-OSDOFF1   4 步 → 看对焦点网格消不消失
> 第 2 次  GX9卡-navv5-全开       4 步 → 看还卡不卡（应接近 24 fps）+ 网格是否也不见
> ```
> 若第 1 次出现黑屏：关机（只写 RAM），改用 `GX9卡-navv4-OSDOFF0` 复核基线。
> 若第 2 次有异常：改用 `GX9卡-navv5-只静音`（OSDOFF=0）隔离。
> 判据：卡上出现 `NOVAUI.CFG`（44 B，`ACCENT=1`）= 保存闭环；再插一次看颜色是否保留。
>
> ## 📋 2026-12-09 收工状态（8 项待办，全部有"等谁"）
>
> | 交付物 | 状态 | 验收 |
> |---|---|---|
> | navv3（4 页+强调色）| ✅ 真机验证过 | `GX9LDR_NAVV3.BIN` |
> | navv4（6 页/28 行/121 值 + OSDOFF + 修 2 缺陷）| 🟡 离线 1,198 断言全过，**未上机** | 卡：`GX9卡-navv4-OSDOFF1` |
> | navv5（= navv4 + MUTEKEY 按键静音）| 🟡 离线 1,390 断言全过，**未上机** | 卡：`GX9卡-navv5-全开` |
> | navv6（≥9 页/≥45 行 + 语言行只读）| 🔄 agent 在跑 | T197 |
> | navv7（UX 高危修复）| ⏸ 排队（等 navv6）| T198 |
>
> **8 项待办**：
> - **T203** ★ 两次插卡验证（等用户出差回来）—— 用 `python tests/verdict_flight.py <卡目录> --expect navv5-full`
> - **T200** ★ 属性通道一行闭环（等 prop-hunt）—— 成功判据：相机行为真的变，不是只改我们的变量
> - **T201** gphoto2 十分钟验证（需相机接 USB）
> - **T202** 借鉴 Lumix_S5 架构（PATCHES.BIN + 拔卡即原厂）
> - **T197/T198/T199** navv6 / navv7 / hook 安全自审
> - **T157** 与另一路线互换证据（协作项）
>
> **当前最大认知修正**（2026-12-09）：
> 1. 页 1–5 的 24 行**只改显示**，屏幕上的"当前值"是**占位值**（源码自认 `this model does not read it yet`）——已写进 4 张卡的说明与 README「已知限制」；
> 2. 正解是上游 NOVA 的 `nm_get/nm_set`（**排 job 给相机 UI 任务**、由固件自己 commit），不是写结构体；
> 3. 验签**失败是致命的**（我们此前说"不阻止安装"是分支读反）；全零包走的是**未签名门**（`sig[0]==0` + `[sl+0x68]`，后者源自 `0x05EC9AF4`）。
>






> ## ✅ 2026-12-07 00:03：目标①②在真机完成 —— **中文界面满屏跑在 GX9 上**
> 六轮真机飞行，全部通过：预检 10/10 → L1 冻结（`idxflips=0`）→ L2 上色（品红 83%）
> → L3 中文界面 → 范围探针（定死面板 864×480、1:1）→ **L6 满屏中文（含中文帮助）**。
> 终版日志 `out/hwlogs/20261206/L6-fullscreen-zh-NOVAHOLD.LOG`：
> `composed=1 panelw=864 ui=Interface tw=1694 intact=28/29 repairs=1 idxflips=0 cleaned=1`。
> 产物：`out/GX9LDR_NOVAHOLD_ZH.BIN` 196,416 B / sha256 `490cadac…`
> + `out/cjk/NOVALANG.BIN` 62,728 B（四套以上字形、含中文帮助）。
> 详细证据：`reports/hw-flight-2026-12-06.md`、`reports/gx9-screen-spec.md`、`reports/cjk-help.md`。
>
> **真机暴露并修好的四个 bug**：① USB 驱动 ProblemCode=47（需物理重插）；
> ② loader 槽补位残留导致下一轮 `REFUSE why=0x22`（现在装钩时自愈，`cleaned=1`）；
> ③ DISPHOLD 没有 REPAIR，图案几百毫秒就被固件拿回去（已加，默认开）；
> ④ 端口 `wrap_c` 漏了上游 `ui.c:165` 的 `s = tr(s)`，导致帮助文字永远画英文（已补）。
>
> **仍未解决**：`intact=28/29` 的那个写者（固件 OSD/UI 任务）—— `REPAIR` 是补救不是防止；
> 定位与钉住见 `reports/t147-visibility-applier.md`（平面源已实现、未集成）。
> ## ✅ 2026-12-07 上午：产品终验通过 —— 满屏中文界面，全程零损坏
>
> | 轮次 | 载荷 | 结果 |
> |---|---|---|
> | 热插 canary | `GX9LDR_CANARY.BIN` 147 B | **通**：相机运行中插卡即触发载荷（每轮 4 分钟 → **1 分钟**）|
> | 损坏定位 | `DISPHOLD` `DMG=1` 热插 | **`intact=44/44`**、`dmg_ev=0`、`front_moves=0`（15 秒零损坏）|
> | **产品终验** | `NOVAHOLD_ZH` `7a5a43b3` | **`intact=29/29`、`repairs=0`、`composed=1 panelw=864`**，操作者确认满屏中文 |
>
> **两条修正（都推翻了我先前的判断）**：
> 1. **`28/29` 很可能是脏缓存读，不是真有写者** —— 第 6 轮（`28/29 repairs=1`）与本轮（`29/29 repairs=0`）
>    之间唯一改动就是**采样前 `DC_CLEAN_INV`**。六次飞行合计约 150 次采样仅 2 次坏（~2%）。
> 2. **不需要平面源钉住** —— `front_moves=0`（没翻 buffer）+ OSD 是独立平面（两套 API，记录 0x44 vs 0x40）
>    ⇒ 没有持续写者。`port/gx9/novahold_pin/`（200,128 B，已验证离线）保留为研究资产，**暂不启用**。
>
> 证据：`out/hwlogs/20261207/`（canary / 损坏定位 / L7 终验）+ `reports/hw-flight-2026-12-06.md` 末尾三节。
> 相机健康：0 次刷写失败、0 次死机、0 次写内存失败。
> ## 🔑 2026-12-07→08：菜单"能按了" —— 真机交互 + 中文多页
>
> **里程碑（真机验证）**：`out/GX9LDR_NOVANAV.BIN` 197,940 B —— 满屏中文界面 + 上/下键移动选中行。
> 日志 `out/hwlogs/20261207/NAV-first-keys-NOVAHOLD.LOG`：
> ```
> nav keyaddr=0x062191A8 keybad=0 keyreads=118 keys=12 sel=1 redraws=11
> m_up=0x08 m_down=0x10 m_set=0x1000 m_back=0x80 m_afae=0x400
> ```
>
> **按键结构（静态定位 + 11 份真机 dump 交叉验证）**：`0x062191A8`，u32 掩码字，只读。
> | 键 | 位 | 证据 |
> |---|---|---|
> | 上 | `0x08` | 实测 |
> | 下 | `0x10` | 实测 |
> | MENU/SET | `0x1000` | 实测 |
> | AF/AE LOCK | `0x400` | 实测 |
> | Fn2（返回） | `0x80` | 推断，待 dump |
>
> **语言包（逐字号打包，已修）**：`mklang.py` 原来把每个汉字塞进所有字号（869 B/字），
> 加新页面后块涨到 100,552 B **超过 LANG_MAX 65,536 → 整屏变英文**。
> 改成 `@font` 按绘制字号分配后：**32 条翻译**（原 13 条）/ 文件 **37,512 B** / 余量 **28,076 B**，
> `test_i18n_pack` 与中文逐像素 oracle 全 PASS。细节 `reports/cjk-perfont.md`。
>
> **并行模块（agent 交付，我已复跑验证）**：
> `port/gx9/navlib/nav_pages.c`（4 页/17 行/76 值，101 处 `file:line` 核对命中）、
> `port/gx9/navlib/nav_store.c`（持久化，69 断言 + ASan/UBSan 干净）、
> `port/gx9/keyprobe.py`（按键取证，`--verify` PASS）。
> 集成方案与验收步骤：`reports/nav-v2-plan.md`；一键验证：`sh verify_all.sh`。
> ## ⏰ 醒来只需做一件事
>
> **桌面 `GX9卡-编辑+保存\`** → 三个文件拷到卡根 → 插进正在取景的相机 → 等 10 秒 →
> 下键选到第 2 行 → MENU/SET 进编辑 → 上下改值 → MENU/SET 确认 → Fn2 退出 →
> 关机取卡 → **看卡上有没有多出 `NOVAUI.CFG`** → 再插一次卡，看那个值还在不在。
>
> 详细步骤在该文件夹的 `怎么用.txt`。
>
> ## v2 载荷（2026-12-08 00:40，离线全绿，待真机）
> `out/GX9LDR_NAVV2.BIN` **201,172 B / sha256 `32310fd3…`**，两次构建同哈希。
> 门禁：静态 **214** + 交互 **385** + **持久化 5 场景** + novahold 回归 **124**，全过。
>
> 在 v1（能按）基础上加了**持久化**：改的值写进 `a:\NOVAUI.CFG`，下次开机读回。
> 三个关键行为已用 unicorn 断言钉住：
> 1. **卡上没文件时保留页面默认值**（Language=1/guide=1），不会被 store 的默认 0 冲掉
> 2. 改值 → Fn2 退出时**先写盘再释放**，写出的文件含四个键且下次能读回
> 3. **不破坏别人的键**：`LANG=zh` / 注释 / `THEME=2` 在保存后逐字节保留（i18n 从同一文件读 LANG）
>
> 集成方式：`port/gx9/navv2/` = `navanav` 的编辑版 + `navlib/nav_store.c`，5 处补丁
> （`v2-store-edits.patch`），`check_navanav.py` 用**两跳证明链**（novanav→navanav→navv2）逐字节验证。
>
> **还没有的**：多页面（`navlib/nav_pages.c` 已交付，4 页/17 行/76 值，未集成）、
> 值驱动真实行为（现在只改显示，不改相机）。
> ## 📦 2026-12-08 01:40：v2（能改能存）+ v3（多页 + 变色）都已做好，待真机
>
> | 包 | 载荷 | 大小 / 哈希 | 能做什么 |
> |---|---|---|---|
> | **`GX9卡-编辑+保存`** | `out/GX9LDR_NAVV2.BIN` | 201,172 B / `32310fd3…` | 上下选行、SET 改值、**值存卡上、下次开机还在** |
> | **`GX9卡-v3多页`** | `out/GX9LDR_NAVV3.BIN` | 204,448 B / `d8b45b77…` | 以上全部 + **4 页**（Interface / Image Quality / Exposure / Focus）+ **强调色真的变色** |
>
> 两个载荷都：两次构建同哈希；`navv3` 门禁 **265 静态 + 385 交互 + 169 多页/配色 + 124 回归 + 5 持久化 = 943 条断言全过**；
> 语言包 **37,512 B / 32 条翻译 / 余 28,076 B**（F_SM 也补上了，预览卡片不再出现 `Lumix ??`）。
>
> **翻页键默认关闭**（`KEY_PREV`/`KEY_NEXT=0`）：左右键掩码**还没实测**，所以默认下 v3 与 v2 **逐像素相同**（回归基线）。
> 要试翻页，`怎么用.txt` 里写了三种开法。
>
> `sh verify_all.sh` = **17 道门禁**（15 PASS + 2 预期 KNOWN + 0 FAIL）。
> ## 🤝 2026-12-08 09:20：与同项目另一路线交换证据
>
> 对方走**刷机路线**（换公钥 → 项目签名包 → 启动早期 hook `0x03F79020`），
> 已打通：解密/造包/ECDSA、回放刷机、公钥替换、**三键入口恢复**、**黑屏救回（PLAYBACK+Q.MENU+插卡）**；
> 卡在：**显示接管 / 画布映射 / 按键映射 / 两段式 loader**。
>
> 我们走**卡载荷路线**，正好缺他们的救回路径，而他们缺的我们全有。
>
> **已发**：`reports/collab-2026-12-08.md`（loader hook `0x0407D030`、热插触发、交换漏斗 `0x0480A442`、
> 按键 `0x062191A8`、面板 864×480 几何、6 个坑 + 5 个提问）。
> **已备**：`port/gx9/crosscheck_addrs.py`（他们的地址表一到就能跑出"一致/冲突"清单，
> 自测 11 一致 + 1 故意冲突被正确报出）。
> **等回**：见台账 T157。
>
> ⚠️ **两台都是国行 DC-GX9**（已确认）→ 三键组合用他们实测的 `Playback + AF/AE LOCK + UP`。
> 我们的三键入口经明文级验证未被改动（`reports/firmware-delta-1.54.md`）。
> ## 📋 现在该做什么 → `reports/PLAN-2026-12-08.md`
>
> **A1（先做，5 分钟）**：`桌面\GX9卡-编辑+保存\` 三个文件拷到卡根 → 取景时插卡 → 下键选第 2 行 →
> MENU/SET 进编辑 → 上下改值 → MENU/SET 确认 → Fn2 退出 →
> **判据：卡上多出 `NOVAUI.CFG`，再插一次卡值还在** → 把 `NOVAHOLD.LOG` 给我。
>
> **A2（接着，5 分钟）**：`GX9卡-v3多页\` → 看 4 页 + 强调色改完界面是否真变色。
>
> **A3（可选，5 分钟）**：三键救回测试（两边都是国行，用对方实测的 `Playback + AF/AE LOCK + UP`；
> 卡里不要放 .bin）。
>
> 等对方回：25 条地址表的固件 sha256 → 我跑 `crosscheck_addrs.py`。
> ### 🆘 救回（新增，重要）
> `reports/recovery.md` 按三种坏法分类：载荷 HANG / 黑屏 / 卸载。
> **桌面新增 `GX9卡-回滚官方1.51\`** —— 官方原版包（1.51，`c08354c9…b801`），
> 刷它 = 清掉我们的 hook + stub，回到纯官方。**降级是否被接受未测**，不接受也没损失。
>
> 依据：这台相机闪存里**公钥仍是官方**（`focus_selec` 段与 stock 逐字节相同），
> 而我们签名清零的自建包它都接受了 → 官方包验签这一关应该更没问题。
>
> ### 🔁 2026-12-08 11:30：对方第二轮回信已回（`reports/reply3-2026-12-08.md`）
>
> **最有价值的一条是被证伪的**：对方提出"policy 半字=1 跳过验签"解释我们的异常，我实测
> **官方 stock 与我们的 1.54 都是 `0x0000`（走 ECDSA）** ⇒ 假说排除。
> 同时我独立反汇编复核了他们的 ECDSA 分支读法 —— **他们读对了**（全零 → `0x0402B8A2` → 返回 0 失败）。
> 所以矛盾被推到上游"谁在什么条件下调它"，已请他们给调用链；并提了一个零风险实验：
> 造一个**全零签名、其余全同**的包，只看相机**弹不弹更新确认**（不按"是"）。
>
> 采纳他们两条：**交换漏斗调用者必须写 `*out`（u16，调用者不检查返回值）** —— 我们的 `*idxp` 正好符合；
> **黑屏救回的精确步骤**已写进 `reports/recovery.md §2`（先插卡 → 按住两键 → 上电）。
>
> 我们的 25 条表：他们说放在共享目录，但我们工作区里**没有**这个文件，已请他们重发。
> ### 🔓 2026-12-08 12:10：**"全零签名能刷"的机制找到了**
>
> 对方给了调用链（更新器 `0x83F6DCC2`/`0x83F7C072` → `0x84014F80` → 认证 `0x84027A6A`），我顺着反汇编
> 运行时 `0x04027800` 段，发现**三条路汇合到同一个 `0x4027854`**：
> policy==1 / 签名首字节==0 / **ECDSA 失败**。
> 而 `0x4027854` 只把状态槽置 0，然后**继续进入安装循环**（`0x402788E` → `0x4027A28` → 逐节写入）。
>
> ⇒ **验签失败或没有签名，不阻止安装。** 这解释了我们三个全零签名包（1.52/1.53/1.54）为什么都能刷。
> 待对方确认两点：`0x4027854` 路的返回值、`[sl+0x68]` 语义。
>
> **25 条地址表交叉验证：12 条独立命中、0 冲突**；13 条我们地图未覆盖（数据/NEON/我们 REFUSE 的函数）。
> 澄清一处：`fs_close` 有**两个入口**（`0x4209BC0` 本体 / `0x4209BDC` 14 B 包装），我们 stub 调的是包装，两边都不错。
> ### 🌐 2026-12-08 13:10：**已开源** → https://github.com/angelevil-code/gx9-nova-menu
>
> 493 文件（port 292 / reports 163 / kit 11 / tests 9 / artifacts 7），public，topics 已设。
> **不含**固件镜像、解密 key、dump、工具链。全历史 `git grep` 扫 key = 0 命中。
> 发布脚本 `push.sh`（token 只走环境变量）。README 是给人看的第一屏：工作原理图 + 构建验证 + 放卡步骤 + 安全设计。











> ### 📌 交接补遗已并入（2026-12-07 上午，上一对话的 lead 补交）
> 四条现场事实已核对并写进判读规则（`reports/damage-locator.md §10`、`reports/MORNING-CHECKLIST.md §I`）：
> **A2 载荷在卡挂载回调里跑、早于显示初始化**（挂载时刻 `rec=0`）——我们的 `SETTLE=3000` + `WAIT`
> 轮询已覆盖（五次日志 `waited=0`、`rec=0x07F98198`）；但**若把 SETTLE 调 0，探针会误报"没写者"**。
> **A3 两块缓冲都要写**只对**不冻结**的载荷成立 —— 我们五次 `idxflips` 全 0，冻结把索引钉住了，
> 只写前缓冲是自洽的；判据是 `front_moves>0` 才需要双写。
> 另记下他们**已确认无望**的四条（live 调色板 `0x06291CEC`、影子 CLUT+门铃、隐藏菜单解锁、OSD 对象图注入），
> 避免以后重开。还有一条**未验证**：运行中插卡会不会再次触发载荷（T0 canary 未跑）—— 我们五次都是开机前插卡，不依赖它。


> ### 🛠 四个夜间 agent 全部交付并逐个复核（2026-12-07 00:40）
> | agent | 交付 | 我的独立复核 |
> |---|---|---|
> | `web-survey` | `reports/external-knowledge.md`（577 行，38 个真实 URL）→ 发现**上游 `disp.c` 就是完整设计** | 逐函数核实，写入 `reports/upstream-disp-port.md` |
> | `writer-locator` | 只读损坏探针：`dmg_*` + `front_moves`；63 断言；卡包 `7e83496b…` | 52+66+63 断言亲手复跑，回归三件套全过 |
> | `t147-integrate` | `GX9LDR_NOVAHOLD_PIN_ZH.BIN` **200,128 B / `1d4e7b87…`**；F0→F4 阶梯 | 两次构建同哈希、208+256 断言复跑、基线未被覆盖 |
> | `ledger-sweep` | 9 条 open 的证据 | 逐条跑脚本后关 6 条 → **open 3** |
>
> 加上我自己做的**按带修复**与**采样前 clean+invalidate**，今晚净增：
> 台账 open 15→3、M2 343→334（诚实下调）、两个新载荷、一份上游移植施工图、一份明早清单。


> ### 🧩 钉住实验载荷（2026-12-07 00:35）
> `out/GX9LDR_NOVAHOLD_PIN_ZH.BIN` **200,128 B / sha256 `1d4e7b87…`**（独立复核：两次构建同哈希、
> 静态 208/0、unicorn 256/0；PIN 默认 0 时原 NOVAHOLD 四套件原样全过）。**不覆盖**真机基线产物。
> 槽位协议：104 B = 48+28+28，每段"全 0xFF 或逐字节等于枚举 stub"，清理只在安装期。
> 上游 `disp.c` 移植进度：`buf_copy`（两段式）+ `disp_release_wait_ms=34` **已实现**；
> applier/平面源用我们更优的入口钩；`vis_reapply`/真 `SHADOW_D` **只写规格不猜地址**。
> 上机阶梯 F0→F4 在 `reports/MORNING-CHECKLIST.md §G`。


> ### ✅ 夜间收工（2026-12-07 00:30）
> 台账 **open 9 → 3**（T65/T143/T151，全部需上机或新的固件数据）。
> 关掉：T109（20/20 dump 校验）、T142（载入表 5/5 + 39/39）、T144（widget 表 0x04a23e98、哨兵 0x76）、
> T145（mode4 不依赖 T58，12/12）、T149（91 条分类 + 根因是"宿主未解"）、T150（ICF 同构判据，降 9 行，M2 343→334）。
> 全部脚本我独立复跑后才采信。详见 `reports/ledger-sweep.md`、`reports/manymap-one-audit.md §7`。


> ### 🔍 夜间两个关键发现（2026-12-07 凌晨）
> **① 我们的移植漏了上游六个机制**（详见 `reports/upstream-disp-port.md`）：
> `repo/developer/src/disp.c` 是 NOVA 的完整显示接管实现，含 `disp_swap_pre/post`（GUI 任务跟踪）、
> **`SHADOW_D` 平面源影子校验**、`disp_vis_hook`+`vis_reapply`、`disp_src_tramp`（平面源钉住）、
> **`buf_copy`（双缓冲搬运）**、`disp_release_wait_ms=34`（等 2 个刷新）。我们一个都没搬。
> `intact=28/29` 几乎肯定是这个缺口。
>
> **② `intact=28/29` 可能本身就是测量假象**：上游读 GPU 写过的内存前先 `DC_CLEAN_INV`
> （"no stale CPU lines"），我们的 `hash_fb_band()` 只读不清。已加 `plat_dcache_clean_inv()`
> （GX9 `0x04326778`，地址表 `ghidra:exact` 证实），采样前先 invalidate。
> 产物重建：`GX9LDR_NOVAHOLD_ZH.BIN` **196,404 B / `7a5a43b3…`**。
> **下次飞行判读**：`intact=n/n` → 之前是假象；仍是 `28/29` → 真有写者。


> 最后更新：2026-12-06 21:45 · **相机当前不在线**（`usb_read.py --list` + Windows PnP 均无 `04da:*` 设备），本轮为离线推进
> 数字口径：**一律以 `python port/gx9/verify.py --no-suite` 实跑为准**，不抄旧板（旧板曾写 347/917，实测 344）

## 一、已真机验证的事实（不是推理）

| 项 | 结果 | 证据 |
|---|---|---|
| `0x9c` 写半字 | **可用**（padding `a55a`→读回→还原） | `reports/write-route.md` |
| 写 policy 旁路 | **可用**（`0x83F1801A ← 01 00`，重启自动复位） | 同上 |
| 相机接受自建未签名包 | **可用**（1.51→1.52 刷写成功） | 真机 |
| 钩子 + 槽位 stub | **可用**（1.53，字节级读回一致） | 真机 + 回读 |
| 真 loader（失败尾调） | **已刷入并验证**（1.54，今天 3 次刷机**每次一次成功**，刷后自动重启进正常 UI） | `reports/HW-SESSION-LOG-2026-12-06.md §D` |
| 卡启动链全通 | **可用**（`a:\GX9LDR.BIN` → 校验 → 执行 → 调固件 API 写出文件） | `GX9OK.TXT`（未归档，T139） |
| RAM dump | **可用**（442 KB / 8.25 MB / 14.5 MB / 7.25 MB 多次） | `out/ramdump/` |
| 屏幕上屏 | **可用**（直接写扫描输出 + `dcache_clean`） | `out/GX9LDR_PAINT.BIN` |
| NOVA 渲染器出图 | **可用**（上游 `gfx.c` 原样，真机见棋盘+色块） | `out/GX9LDR_NOVADRAW.BIN` |
| **帧缓冲地址** | **已确认** `OSD0=0x09A2C800` / `OSD1=0x09DB0800`（差 `0x384000`） | 台账 T137/T138；`HANDOVER` §二 |
| **相机健康** | **0 次刷写失败 / 0 次死机黑屏 / 0 次真掉线**；拔电池 15–25 次**全为正常操作**；载荷从未致异常 | `reports/HW-SESSION-LOG-2026-12-06.md §一` |

**操作序列**（照抄，别自创）：卡**开机前装好** → 正常开机（不按键、**不插 USB**）→ 等 → **自己按电源开关关机**（载荷不会自动断电）→ 取卡读日志。
service 模式需 USB（读内存/写 policy），**4 分钟无操作自动关机**。全部细节见 `HW-SESSION-LOG` §A–§D。

## 二、本轮的结论（会改变做法，先读这段）

1. **战略（T110 已决）**：产品走**载荷/mod 路径**；全量移植降为**研究线**。
   依据：载荷 9/9 真机验证、可逆、断电复位；全量仍有 **639 处 GX80 字面量**未清（ram 1/423）、
   树全盖 `NOT_FOR_DEVICE`、且**相机无变砖恢复方案**。详见 `reports/strategy-reconcile.md §3`。
2. **画面稳定机制改向**：闪烁根因是**固件每帧换缓冲**，不是"每帧重画"。
   正确做法 = **冻结交换**（钩 swap 漏斗 `0x0480A442`，把 `*idxp` 写成现索引、排空 GPU、返回 1 假装成功），
   再配**可见性 applier**（`0x0406C368` → 本体 `0x0407F9AA`）+ 平面源写点，三件套缺一不可。
   依据 `reports/docs-digest.md §2`；GX9 站点字节由 `reports/swap-hook-constants.md` 独立复核。
3. **`0x0480A442` 之谜已裁**：按符号名不是 `eglSwapBuffers`（那是 `0x047F9CE7`），
   但它是**交换漏斗**（`40 4a 70 b5` 在 4.46 MB pb1 里唯一），是 A 线唯一正确钩点，**不是死路**。
4. **台账有系统性缺陷**：138 条里 **108 条**共用同一占位 `verify`（假证据）。
   已派子 agent 做逐条回溯（T140）；本轮新关的条目一律写真实出处。

## 三、当前真实数字（`verify.py --no-suite`，2026-12-06 21:16）

| 指标 | 数值 | 判定 |
|---|---|---|
| M1 固件解密 | 36/36 节；不变量 17/17 | PASS |
| **M2 地址映射** | **334/917 = 36.4%**（两次下调都是"撤掉错映射"：-1 尺寸不符，-9 ICF 非同构，见 `reports/manymap-one-audit.md §7`） | **FAIL** |
| M3 SDK 解析 | #error 0/43 = 100% | PASS |
| **M4 字面量** | **639 处 / 524 地址** | **FAIL** |
| **M5 构建状态** | error 0，但**无 release 产物**（树 `NOT_FOR_DEVICE`） | **FAIL** |
| M6 图谱审计 | **89.7%（87/97）**，样本 11.5% | WARN（撤掉 1 条错映射后由 88.8% 升至 89.7%，high 档 91.4%→93.0%，可疑边 11→10） |
| M7 真机证据 | 37 block / 70 轮 | PASS |
| M8 测试套件 | 由 `run_checks.py` 调起 | SKIP |
| 台账 | **142 条 / open 15** | — |

M2 分区：code **168/261**、data 113/117、postboot 39/73、**ram 1/423**、settings 22/43。
M4 分布：`natmenu*` **399 处（62%）**、显示簇 `disp.c+hud.c+fw.c` 41 处；28 个文件。
M4/M5 是**同一根因**（字面量不清零 → 树不能上机 → 验收台拒绝算产物），**不是两个 bug**。

**本轮撤掉 1 条错映射**（这是 M2 降 1 的原因，属正确记账）：
`0x002308ec → 0x0417ecc2` 原标 `high`（单通道 `ghidra:exact`）。两条独立方法同时判它错：
`map_audit` 说它 4 个被调者**全不匹配**；骨架匹配给 **skel 0.041**（610 B 源 vs **18 B** 目标，34 倍）。
已降 `REFUSE`；**字面量 639 不变**（该行原本没替任何站点做替换），所以是纯收益降风险。
依据 `reports/addrmap-batch.md` + `out/equiv_batch/addrmap_delta.tsv`。

## 四、下一步（按优先级）

1. **等相机上线**（唯一硬阻塞：T65/T148/T151/T152 与所有真机验证）。
   上线后第一件事：`python port/gx9/bench_preflight.py --run`（只读 6 项，确认 P3 钩子 / P4 真 loader / P6 版本）。
   然后按 `reports/L1-BENCH-CARD.md` 走 **L1 → L2-solid → L2 → L3**（每轮 4 分钟，一次只改一个变量）。
2. **L3 载荷已就绪**（`reports/nova-hold.md`）：`out/GX9LDR_NOVAHOLD.BIN` 176,780 B，sha256 `1826d3a7…`，
   `_end` 0x00A60F04（余 860 KB）；**133 静态 + 124 unicorn** 全过，与 oracle **345,600 像素 0 差异**；
   策略 = 渲染一次 + 抑制 N 次（相机 ~25 ms/帧，超 60 Hz 预算，页面静态）。
   最大风险：**冻结帧所有权**（GUI/plane A 仍可能写 front）。**已把「测」升级为「修」**：`REPAIR=1`（默认）在每 8 次交换的采样点发现帧被破坏就当场 re-compose（代价只在真坏时付，不同于 `RERENDER=1` 的每帧重画）；证据 `test_novahold_repair.py`（已进构建门槛）。**「防」仍需 T147 的 applier + 平面源钉住，要先上机测记录布局。**
3. **中文界面链路已打通**（`reports/cjk-fit.md`、`reports/nova-hold-zh.md`）：
   字形包 **35,344 B ≤ arena 75,840 B**（4 套字形 F_XS/F_MD/F_LG/F_ROW，41 字；初版 2 套 17,872 B 见 cjk-fit.md §3）；载荷侧真实 i18n 完成（`port/gx9/nova_ui/i18n_pack.c`，
   整文件读入、不依赖 `fs_seek`、失败退回英文）；**合成产物 `out/GX9LDR_NOVAHOLD_ZH.BIN`
   195,864 B / sha256 `00098a09…`，两次构建同哈希**，差分证明中文包使画面变化 **24,393 字节** 且钩子照常
   （3 次抑制、索引不变），无包则回退英文。
   **覆盖范围**：页标题（界面）、行标签、取值、面板小标题均为中文；**帮助文字仍英文**（`F_SM` 未开，它是翻译量最大的一段）。
   **中文页的独立像素 oracle 已补**（`port/gx9/nova_ui/ui_oracle_zh.py` + `test_novahold_zh_oracle.py`）：
   **345,600 像素 0 差异**，负控（无包）必须不匹配。仍差：冻结帧所有权、真机验证。
4. **C 线研究**：T150 已查清（`reports/manymap-one-audit.md`）—— 4 组多对一分两类：同段多入口（`0x0403B572`/`0x040b1c70`，跨度 140–1168 B，**不算问题**）与远端互不相干（`0x042d8ffa`/`0x042de734`，跨度 ~148 KB，可能 ICF 也可能匹配器塌缩）。**不能只凭"多对一"降级**。T149（56 条非函数入口）仍是 C 线主缺口。

## 五、红线（不变）

- 只读优先；写只走 `0x9c` 且必须"先读成功再写"；写前验原字节，不符一个字节都不写。
- `0x70`、`0x40000000` 永不触碰。
- **芯片层无变砖恢复方案**；任何 flash 写前必须 `--plan`，且先备可回退包。
- **刷机前必须先跑 `python port/gx9/upd_version.py <file>`**：同名 `GX9__V15.bin` 对应 1.51/1.52/1.53/1.54
  四种镜像，只认 `0x1C` 版本字与官方 sha256（`c08354c9…`），**文件名不可信**。
- 载荷铁律见 `port/gx9/PAYLOAD-RULES.md`（现 **11 条**，第 10/11 条本轮新增：所有权守卫、钩子有界+验原字节）。

## 六、常用命令

```bash
cd D:/deepseek-harness/default-workspace/nova-gx9
python port/gx9/verify.py --no-suite                # 验收台（8 指标，权威数字）
python tests/todo_gate.py                           # 台账门禁（有 open → 退出 1）
python tests/todo_gate.py --done T09="证据..."      # 带真实证据关条目
python tests/run_checks.py                          # 回归（6 项）
sh port/gx9/nova_min/build_nvdraw.sh                # NOVA 渲染器载荷（54 项 unicorn）
sh port/gx9/hookdraw/build_hookdraw.sh              # DISPHOLD 交换抑制载荷（52+66 项）
python port/gx9/hookdraw/verify_card_cfgs.py        # 验三个上机包 CFG（行为是否如设计）
python port/gx9/check_loader.py                     # loader stub（57 项）
python port/gx9/usb_read.py --list                  # 找相机（service 模式 04da:2370）
python port/gx9/bench_preflight.py --run            # 上电 60 秒只读体检（P3/P4/P6）
python port/gx9/novahold/test_novahold_zh_oracle.py # 中文页逐像素 oracle（345,600 px，0 差异）
python port/gx9/upd_version.py <file>               # UPD 版本字纪律（刷机前必跑）
```

**上机包**（每轮只拷一个文件夹到卡根，顺序 L1 → L2-solid → L2 → L3）：
`out/bench/card-L1/`、`card-L2-solid/`、`card-L2/`、`card-L3/` —— 说明见 `out/bench/README.md`，
操作见 `reports/L1-BENCH-CARD.md`。
