> ## 🟢 2026-12-11 晚 · 状态板（**醒来只读这一段**）
>
> **仓库**：https://github.com/angelevil-code/gx9-nova-menu（HEAD 7818cfc）
> **台账**：277 条（open 6）｜**门禁**：35 道（`sh verify_all.sh`：33 PASS + 2 KNOWN）
> **当前最强载荷**：`navv19` 243,680 B `c737e1bd…`（站点收养 + 日志加固，921 断言）
>
> ### 🎯 核心目标已达成（2026-12-11 真机）
> **菜单能真的改相机设置**：Color Space sRGB→AdobeRGB→sRGB，
> `p0wr id=0016 v=0001 back=0001 ok=1 side=0` —— 固件回读一致、零侧写；两次独立会话复现。
>
> ### 四层验证
> | 层 | 状态 |
> |---|---|
> | ① 断言 | ✅ 各版全过（navv19 921 条；一次构建 1,100+ 条）|
> | ② 门禁 | ✅ **35 道**（navv2..navv19 + navsub + 探针 + 11 项独立测试）|
> | ③ 红队 | ✅ 今天又抓 5 处（identity gate 字节序、一张卡三变量、abort8 话术、页 9 的 16 行、`0x84003AB3` 崩点）|
> | ④ 真机 | ✅ **10 项通过**（`reports/hw-verified-2026-12-11.md`）；页 0 只有 6 行、页 9 只有 7 行敢开放写 |
>
> ### 操作铁律
> **GX9 关机不清 RAM**（软开关）。看菜单别直接关机 → 先按 Fn2。
> 彻底清空：**拔电池 ≥2 分钟**（navv19 起"自己的钩子"会被收养，多数情况不用拔）。
> 实验纪律：**一张卡只改一个变量**。
> ### 在跑（2026-12-11 21:30）
> `navv21` LUT 强度混合（lutc 纯数学）· `navv22` 退出/卸载（三条回到标准状态的路径）·
> `navv23` 提交护栏（FX30 式 mask diff + 回滚）· `navv24` RAM 失败计数熔断（Luminol 式，不碰 FAT）
>
> ### 别人的进展（12-11）
> - 出现第三家 `Mujito123/NAJMAH-GX9`：**挂我们的 loader base `0x00A13000`、引用我们的头文件，但作者自述从未上机**；已加 `docs/THIRD-PARTY.md` 免责
> - `FuchaZ`：LUT 回放门控修好（`0x0403E07A` 分流）；今天经历 `0x8407CF9A` 插卡必崩、靠三键救回
> - `Muyky`：把自称真机验证的完整修法贴进了 `hoangphi01/novax9` 的 issue #4（闭源项目）
> - 上游 `frxncyyy/nova`：今天 0 commit；我们 **0 fork / 6★**
>
> 台账 283 条 / open 7 ｜ 门禁 36 道
> ## 🌙 2026-12-11 深夜 · 收工前状态（**醒来读这一段**）
>
> ### 🎯 今天拿到了什么（真机）
> **菜单能真的改相机设置**：Color Space sRGB→AdobeRGB→sRGB，`p0wr id=0016 v=0001 back=0001 ok=1 side=0`，
> 固件回读一致、零侧写，两次独立会话复现。另有 **10 项能力**真机验证（满屏 864 / 9 页翻页 / 8 键位 /
> OSDOFF 可逆 / SMP 跨核发布 / 帧完整 99/99 / level-0 驱动固件菜单引擎 / USB service mode 读闪存…）。
> **USB service mode 打通**：不插卡就能读相机闪存，已读回 1 MiB 与解包对拍——代码一致，差异全是运行时状态 + 我们那 5 字节补丁。
>
> ### 离线已就绪（未上机）
> `navv21` LUT 强度（与上游 `lutc.c` 逐字节一致）· `navv22` 退出/回到标准状态（四个触发点共用一条释放路径）
> · `navv23` 提交护栏（26 行可以安全试了）· `navv24` RAM 失败计数（**但结论是跨电源周期无效**，见报告）
> · 中文包 +36 条（新界面文案）
>
> ### ⚠️ 今晚我踩的坑（已修，写进约束 5.10）
> 我批量改了 `navv14..navv18` 的卡生成器 → **8 个构建的"保护输入"守卫全红**；中途还在 Python 检查器里误插 C 注释。
> 已按升序重建 18..24 的基线、归档旧基线；navv15/16/17 已复绿。
>
> ### 台账 / 门禁
> 289 条（open 7）｜门禁 40 道
> ### ✅ 2026-12-12 02:37 · 全部门禁绿
> **40 道全部 PASS**（仅 2 个 KNOWN：台账门禁在有 open 项时按设计 exit 1、回归套件报研究线指标）。
> navv15..navv24 全部构建通过；今晚那起因"改冻结载荷"引发的 8 连红已填平，旧基线归档在 `out/baseline-archive-2026-12-11/`。
> 台账 290 条（open 7）。
> ## 🎯 2026-12-12 上午 · **LUT 是初心，其他都是外壳**
>
> ### 今天推翻了自己两个假设
> 1. **"我们只有取景预览"** —— 从未验证过：`LUTHOOK` 至今没上过真机。
> 2. **"给显示链的 section 注入 LUT"** —— 上游 NOVA 钩的是**造镜像的生产者**（`0xF7024`），
>    不是显示链的消费者；所以它在 GX80 上取景和 JPEG 都带 look。
>
> ### 但 GX9 与 GX80 不同（A 级，`reports/gx9-mirror-builder-2026-12-12.md`）
> GX9 是**生产者/消费者分离**：`0x041C7E80` 重建 section 之后**没有任何推硬件调用**
> （BL 闭包 84+136+5 个函数，0 个 bank 写点、0 个间接调用）。
>
> ### 而队友 FuchaZ 的**真机 JPEG** 证明单漏斗能到 JPEG（B 级）
> `PANA4258` 蓝、`PANA4263` 暖橙、`PANA4272` 黑白 ⇒ **我们的静态分析漏了一条运行时通路**。
>
> ### ⇒ 唯一的下一步：**判决实验**（卡已做好，等用户）
> `GX9卡-判LUT-开`（`LUTHOOK=1 LUTSTR=4`，反相表）vs `GX9卡-判LUT-关`，
> **菜单停在屏幕上**各拍 3 张，比 JPEG 亮度相关性。**这一张卡决定"照片带 look"能不能走。**
>
> ### 四家对比（`reports/others-gx9-deep-2026-12-12.md`）
> FuchaZ 有真机证据（B）· Muyky 只有自述（C）· novax9 机制反汇编坐实（A）但效果自述且有国行反例 ·
> Mujito 从未上机。四家做法一致：单点 `0x0403F31E` + `flags=0x07` + `mode=7` + `+0xB70` 签名 + `dsb sy`。
>
> ### 别的机型（`reports/other-bodies-lut-2026-12-12.md`）
> **实时 LUT 都在 ISP 硬件层**；**没有"纯软件 729 点"的先例**（CHDK 的 1D 曲线要 12 秒/张）。
> 上游 NOVA 只支持 GX80/GX85/GX7II，**不含 G85/G80**。
>
> ### 台账 / 门禁
> 302 条（open 7）｜门禁 42 道
> ### 2026-12-12 10:30 · 三张判决卡已就绪
> | 卡 | 回答什么 |
> |---|---|
> | **`GX9卡-LUT直通`**（navv28 `AWAY=1`）| **取景画面有没有 LUT** —— 插上看一眼，整幅反相即成立 |
> | `GX9卡-LUT直通-无LUT` | 对照组（只差 `LUTHOOK` 一行）|
> | `GX9卡-拍照LUT仪表`（navv29 `LUTINSTR=1`）| 拍照链到底有没有推硬件（按 unit 归因，H2 vs H4）|
>
> **navv28**：268,616 B `3d3e56aa…`，500 条新断言；离线证明"零抑制下 relay 仍被调用"（`lutf 0→1`）。
> **navv29**：272,684 B `40bfc423…`，383 条新断言；只读性用"22 条 store 全部落在自己 BSS"证明；
> **纠正了我的判据** —— 持屏期间显示链一直在跑，不能比总数，要比 **unit=1 的计数**。
>
> 台账 304 条（open 7）｜门禁 44 道
> # 🏆 2026-12-12 · **初心达成：GX9 有了真正的实时 LUT**
>
> **真机实证（不是推断）**：
> - 插 `GX9卡-LUT直通`（navv28 `AWAY=1 LUTHOOK=1 LUTSTR=4` + 反相表）→ **取景画面整幅反相**（用户目视）
> - **拍出来的 JPEG 也反相**：把 JPEG 再反相一次得到完全自然的室内照片（`out/lut-jpeg-test/photos/lut_on_1_inverted.png`）
> - 卡上日志：`verdict=HOOKED away=1 awaystate=pass awaylut=1 lutcard=1 lutstr=4 lutf=1 apbl=1`
>
> **⇒ GX9 原本没有实时 LUT，现在有了：取景看得见、照片带 look、插卡即有、拔卡回原厂。**
>
> ### 我在这一天里推翻了自己 4 个判断
> ①「我们只有取景预览」从未验证 ②「往显示链 section 注入」而上游钩的是造镜像的生产者
> ③「比拍照前后的上传次数」会次次误报 ④「拍照链没有 consumer ⇒ JPEG 不可能带 look」——**结果 JPEG 带了**
>
> ### 下一步（全速）
> `navv31` 修 Fn2 切换 · `lut-library` .cube→NOVALUT 转换器 + 现成 film look · `lut-strength-verify` 强度与回放门控验证
>
> 台账 309 条（open 7）｜门禁 45 道








> ## 🎯 2026-12-11 · **核心目标达成：真机改相机设置成功**
>
> **Color Space：sRGB → AdobeRGB → sRGB，四次提交全部 `ok=1 back=请求值 side=0`。**
> 这是整个项目第一次证明"菜单里的操作真的改变了相机设置"，而且固件回读一致、零侧写。
>
> ### 真机已验证（10 项）
> 卡加载 / 满屏 864 / 9 页翻页 / 8 键位 / 选行进出改值 / **OSDOFF 可逆** /
> **SMP 跨核发布 6 次** / 帧完整 99/99 不卡 / **level-0 驱动固件菜单引擎 3/3** / **真写 + 回读**
>
> ### 页 0 模型硬件 100% 对上
> 页注册表 11 页（state=4 的 6 页表指针全对）、页 0 共 32 行、`sub==0` 恰好那 9 行、页 9 共 22 行、
> `0x0007` 是 `st=2` 灰行；真机还给了每行的值个数 `nv`（我们之前没有）。
>
> ### 今天抓到的两个真 bug
> 1. navset 的 identity gate 常量字节序写反（`0x2DE9F041` → `0x41F0E92D`）—— 离线测试因为桩也写反所以全绿；
> 2. 白名单写卡一次开三个未验证特性 → install 崩溃无日志。改成"只开 REAL"后一次通过。
>
> ### 操作铁律
> **GX9 关机不清 RAM**（软开关）。看着菜单别直接关机 → 先按 Fn2 释放。
> 要彻底清空：**拔电池 ≥2 分钟**。实验纪律：**一张卡只改一个变量**。
>
> ### 尚未真机验证
> `LUTHOOK`（实时 LUT）、`MUTEKEY=2`、`P9REAL=1`、`UIHOOK/UIQ`、`NAND 备份`。
>
> 详见 `reports/hw-verified-2026-12-11.md`，日志存档 `out/hwlog-2026-12-11-*.log`。
>


> ### 2026-12-11 · 写路径白名单（写卡安全性的关键一步）
>
> **38 条写路径逐条真调用 `p_call(0x04270043)` 实测**：CLEAN **13** / SIDEBAR **3** / ABORT **22**。
> - **白名单 13 条**：页 0 `0x0016 0x0029 0x0018 0x0090 0x0017 0x007E`；页 9 `0x0029 0x00A4 0x007E 0x0035 0x002D 0x0022 0x007F`
> - **黑名单 3 条**（会静默改别的字段、写回也撤不掉）：`0x000A`（两页，清零 `0x061381FA/FB/201`）、`0x001A`
> - **ABORT 22 条的根因已全部定性为模拟器侧**：21 条是句柄 `0x06321F40` 的 payload 指针为 0（该页不在 dump/段里）→ `blx r2` 到 0 → 滑行 33362 条撞 `0xFFFFFFFF`；1 条是 unicorn 不解码 NEON `vpush`。
>   **`0x00020948` 不是地址**，是 RTOS 锁对象 `0x00020940` 的所有者字。补桩后 10 条闭环。
> - **页 9 实为 16 行可写**（A 8 / A- 2 / B 5 / **C 摘 1 = `0x0007` 值编码未证**）。
> - 两份独立报告（sidebar-whitelist 与 abort8）**逐条对得上**。
>
> `navv18` = navv17 + 白名单门控写（非白名单 0 次 dispatcher 调用 + `eep_audit` 侧写双保险）。
>
> 台账 260 条 / open 3。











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
