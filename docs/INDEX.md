# 文档索引

`reports/` 里现在有 **300 余份 `.md`**（2026-12-13）。这里按主题挑出**最值得先读的几十份**，
一行一句说明，链接都相对本文件。全部报告见 [`reports/INDEX.md`](../reports/INDEX.md)
（那份是 2026-12-06 的版本，只收到当时的 62 份）。

> 读之前记住两件事：① 报告是当时写的，**数字以最新产物和最新报告为准**；
> ② 报告里的地址都是**运行时地址**（不是服务地址、不是文件偏移）。
> 判断一条结论有多硬、会不会过期：先看 [`docs/QUALITY.md`](QUALITY.md)。

## 先看哪份

| 你想知道 | 先读 |
|---|---|
| 现在到底做到哪、哪些没上机 | 根目录 [`README.md`](../README.md) 的「真机验证到了什么」+「已知限制」+ [`CURRENT.md`](../CURRENT.md) |
| **现在有哪些已知问题、每条的根因和临时绕法** | [`docs/KNOWN-ISSUES.md`](KNOWN-ISSUES.md)（首启不加载 / navv40 LUT 回归 / 按键连按 / 中英混 / 旧 60 s 上限 / 装完 ≈1 s 复位 / 残留打死下一次开机 / 熔断从未生效 + 卡卫生） |
| **我们撞过的六个真根因（给后来者的清单）** | [`docs/ROOT-CAUSES.md`](ROOT-CAUSES.md)（每条：现象 → 根因 → 证据 → 怎么避免；含"被证伪的归因"） |
| 我们怎么判断一条结论是真的 | [`docs/QUALITY.md`](QUALITY.md)（四层验证 / 结论时效 / 借鉴五步 / 思维三问） |
| **别人踩过什么、我们能借什么、必须规避什么** | [`docs/LESSONS-FROM-OTHERS.md`](LESSONS-FROM-OTHERS.md)（生态地图 / 9 条共识 / 24 条可借 / 20 条规避 / 14 条新发现 / 9 处矛盾；动手前先读） |
| 红队推翻了什么、现在改成了什么 | [`README.md`](../README.md) 的「红队与自我纠错」→ [redteam-navv11](../reports/redteam-navv11-2026-12-09.md) + [redteam-claims](../reports/redteam-claims-2026-12-09.md) |
| 固件里这个地址是干嘛的、证据多硬 | [firmware-map-2026-12-09.md](../reports/firmware-map-2026-12-09.md) |
| 按 SET 为什么能真的改相机 | [l2-commit-2026-12-09.md](../reports/l2-commit-2026-12-09.md) → [page0-map-2026-12-09.md](../reports/page0-map-2026-12-09.md) → [`port/gx9/navv10/README.md`](../port/gx9/navv10/README.md) |
| 每一行到底能真读、真写吗 | [`docs/CAPABILITY-MATRIX.md`](CAPABILITY-MATRIX.md)（脚本生成） |
| 第一次上机插哪张卡、看哪几行日志 | 根目录 [`README.md`](../README.md) 的「一次飞行能验证什么」 |
| **第一次上手**：怎么插卡、怎么进菜单、怎么换 look、怎么退出、出问题先查哪 | [`docs/USAGE.md`](USAGE.md)（一步一步、带预期现象、带故障排查表与证据出处） |
| 实时 LUT 怎么用、怎么把自己的 `.cube` 变成卡表 | 先看 [`docs/USAGE.md`](USAGE.md)，再看根目录 [`README.md`](../README.md) 的「实时 LUT 怎么用」+「加你自己的 LUT」 |
| 相机还能不能救回来、怎么卸载 | [recovery.md](../reports/recovery.md) + [uninstall-arch-2026-12-09.md](../reports/uninstall-arch-2026-12-09.md) |
| 为什么页 2–9 只改显示、怎么修 | [ux-review-2026-12-09.md](../reports/ux-review-2026-12-09.md) |
| 菜单注入为什么从 8 字节改成 2 字节 | [menu-draw-2026-12-09.md](../reports/menu-draw-2026-12-09.md) + [`port/gx9/navprobe3/README.md`](../port/gx9/navprobe3/README.md) |

## 固件 / 刷机 / 卸载

| 文档 | 一句话 |
|---|---|
| [firmware-map-2026-12-09.md](../reports/firmware-map-2026-12-09.md) | 固件知识的唯一入口：地址在哪、干什么、证据多硬、谁验证过、哪里会翻车；201 份报告 + 36 段明文 + 真机日志重算后的索引。 |
| [upd-format.md](../reports/upd-format.md) | UPD 容器格式逆清：外层头 `0x200` + P-256 签名 + 5 轮 AES-CBC；GX9 35/35 个非空节解密后 SHA-256 全部命中。 |
| [firmware-delta-1.54.md](../reports/firmware-delta-1.54.md) | 我们刷进相机的包与官方 Ver.1.5 的明文逐字节比对：只差 **189 B / 4 处**，第 1 处就是 152 B 的 loader stub。 |
| [loader-hook.md](../reports/loader-hook.md) | 卡挂载回调钩点 `0x0407D030` 的定位过程：4 条独立证据、置信度约 0.9，不是猜的。 |
| [how-nova-install-works.md](../reports/how-nova-install-works.md) | 写给非逆向背景的读者：为什么"卡上放文件就能用"，以及在那之前确实有过一次**可逆**的真刷机。 |
| [flash-minimal-2026-12-09.md](../reports/flash-minimal-2026-12-09.md) | 把版本字退回 `0x0151` 的最小包（188 B / 2 区域），并证明版本字不是任何门禁的输入；版本字能去，但不值得为它单独刷。 |
| [install-safety-2026-12-09.md](../reports/install-safety-2026-12-09.md) | install 写路径三条 P0（G2.1 / G2.6 / G2.10）的补丁方案：SMP 下的代码写要先 `IRQ_LOCK`，再跨核广播。 |
| [hook-safety-2026-12-09.md](../reports/hook-safety-2026-12-09.md) | 42 项 × 3 载荷的钩子自审：fail-closed 做得好，SMP-safe 几乎是空白；6 条 P0。 |
| [hook-safety-fix-2026-12-09.md](../reports/hook-safety-fix-2026-12-09.md) | navv4/navv5 的 P0 修复：不擦 trampoline、站点三态（ORIG / OUR_PATCH / OTHER）、回写必回读。 |
| [uninstall-arch-2026-12-09.md](../reports/uninstall-arch-2026-12-09.md) | 「拔卡即原厂」到底多干净：4 处 / 189 B，其中只有 5 B 改语义；回滚用官方 1.51，固件侧版本门静态证明空转。 |

## 显示链路

| 文档 | 一句话 |
|---|---|
| [gx9-screen-spec.md](../reports/gx9-screen-spec.md) | 屏幕硬件核查：后置 LCD 864×480、1:1 无缩放，29 个来源按官方/评测/拆解/固件分级。 |
| [nova-display-port.md](../reports/nova-display-port.md) | 把 NOVA 自己的显示路径移植到 GX9（T130），产出 `nova_min` 诊断载荷。 |
| [hw-flight-2026-12-06.md](../reports/hw-flight-2026-12-06.md) | 六轮真机飞行的现场记录：L1 冻结 → L2 上色 → L3 中文 → L6 满屏，每轮的判据和日志都在。 |
| [latency-2026-12-08.md](../reports/latency-2026-12-08.md) | 交互时掉帧的根因：14 份日志证明 97% 是相机收到按键后自己停帧，载荷每帧只花 209 条指令。 |

## 按键与输入

| 文档 | 一句话 |
|---|---|
| [key-input-gx9.md](../reports/key-input-gx9.md) | 按键扫描结构 `0x062191A8` 与 8 个键位的掩码，7 份真机 dump 逐字节交叉验证，并附 GX80→GX9 的映射依据。 |
| [keyswallow-2026-12-08.md](../reports/keyswallow-2026-12-08.md) | "把键掩码写 0 就同时解决卡顿和叠层"这个方案被否：相机读键不走那个字，写 0 只会让我们自己输入坏掉。 |
| [swallow-study-2026-12-09.md](../reports/swallow-study-2026-12-09.md) | 按键静音研究：发布者入口 `0x041B4EE4`、为什么必须返回 1、邻居字节怎么核 —— navv5 的 `MUTEKEY` 就出自这里。 |

## OSD 叠层

| 文档 | 一句话 |
|---|---|
| [osd-plane-off.md](../reports/osd-plane-off.md) | 可见性 applier `0x0407F9AA` 的逐指令结论：怎么只关掉相机的 OSD、同时保住我们自己的帧。 |
| [osd-deep-2026-12-08.md](../reports/osd-deep-2026-12-08.md) | 对焦点网格/四箭头是第 4 块平面，由 `v[8]=0` 单独关掉；`v[7]` 是我们的帧，碰它必黑屏 —— navv4 `OSDOFF` 的依据。 |

## 菜单载荷

| 文档 | 一句话 |
|---|---|
| [nav-pages.md](../reports/nav-pages.md) | 多页数据模型：4 页 / 17 行 / 76 值，标题、行、值、帮助文字的来源都写清了（navv4 扩到 6 页的基础）。 |
| [nav-v2-plan.md](../reports/nav-v2-plan.md) | v2 集成方案：编辑 + 持久化 + 多页三个模块怎么接、5 处补丁、真机验收步骤。 |
| [l2-commit-2026-12-09.md](../reports/l2-commit-2026-12-09.md) | level-2 提交分派器 `0x04270042` 的定位：level 0 填 `G_ITEM`（不是读值）、level 2 走固件提交；`G_BLOCK 0x0613B0E0`；失败会**静默**。 |
| [page0-map-2026-12-09.md](../reports/page0-map-2026-12-09.md) | 相机页 0 的 32 行 → 字段映射（`items.json`）：每行读哪个地址、写哪个字段、证据 A/B、真机 dump 对照。 |
| [menu-draw-2026-12-09.md](../reports/menu-draw-2026-12-09.md) | 菜单行 id → 文案 → 绘制链：`0x041386CC` 在每次刷新时重建 My Menu，所以"往空槽写 8 字节行"必被覆盖。 |
| [menu-draw2-2026-12-09.md](../reports/menu-draw2-2026-12-09.md) | 逐行绘制函数定案 + page 1（Custom）提交通道；给 2 字节列表注入补上调用边证据。 |
| [menu-injection-2026-12-09.md](../reports/menu-injection-2026-12-09.md) | 往相机自己的菜单表注入行的可行性（8 字节行 / 23 个空槽），后来的 2 字节方案就建立在这份结构上。 |
| [navprobe-2026-12-09.md](../reports/navprobe-2026-12-09.md) | 只读菜单内存探针：9 块 dump、值表、`G_BLOCK` 候选；默认一个字节都不写。 |
| [navprobe2-2026-12-09.md](../reports/navprobe2-2026-12-09.md) | 探针 v2：断电存活检测（`presit`）+ 有序 My Menu 写序 + 延迟复检。 |
| [port/gx9/navprobe3/README.md](../port/gx9/navprobe3/README.md) | 探针 v3：只写 2 字节 My Menu 列表项，让固件自己把整行拷进去；四道闸 + 看护 + 回滚（桌面卡「探针v3-安全 / 我的菜单」）。 |
| [navset-2026-12-09.md](../reports/navset-2026-12-09.md) | level-2 设置读写判决载荷：读 `0x0100` → 写 `0x0200` → 回读 → 还原（`l2ok=1`）；并勘误 level-0 写的是 `G_ITEM`。 |
| [payload-integrity-2026-12-09.md](../reports/payload-integrity-2026-12-09.md) | 载荷自描述（40 B `GX9S` 尾 + CRC32）+ 载入前校验 + 连续失败计数；失败回原厂路径。 |
| [navv9-2026-12-09.md](../reports/navv9-2026-12-09.md) | 产品版 navv9 交付：navv7 的 SMP + navv8 的界面，9 页 / 47 行 / 147 值，2,102 条断言。 |
| [ux-review-2026-12-09.md](../reports/ux-review-2026-12-09.md) | 菜单「说的」和「做的」一致性审查：28 行里只有 1 行真的改变东西；H1 / H3 / H5 和改法。 |
| [return-checklist-2026-12-09.md](../reports/return-checklist-2026-12-09.md) | 回家两张卡的回归操作清单：每张只按 14 下、判据是什么、日志怎么带回来。 |

## 载荷 navv11 → navv14

| 文档 | 一句话 |
|---|---|
| [navv11-2026-12-09.md](../reports/navv11-2026-12-09.md) | 相机页 9 真读真写（17 读 / 16 条写路径）+ 相机页 2/3 降级为只预览；636 条新增断言，真机未跑。 |
| [navv12-2026-12-09.md](../reports/navv12-2026-12-09.md) | UI 任务队列（8 槽、`ui_wake`、1500 ms 超时）；571 条新增断言；`0xE8003`→`0xE8004` 更正。 |
| [navv13-2026-12-09.md](../reports/navv13-2026-12-09.md) | 实时 3D LUT：钩 `0x0403F31E`、flags `0x07`、2916 B 表；493 条断言；packer 与 NOVA 逐字节对拍。 |
| [navv14-2026-12-09.md](../reports/navv14-2026-12-09.md) | navv13 + 页 0 回读修复 + 红队 P0/P1：664 B 侧写审计、abort 变致命、像素守卫；702 条断言。 |
| [navsub-2026-12-09.md](../reports/navsub-2026-12-09.md) | `sub==0` 实验：合成 24 B 值表让 `0x7C` 过 level-2 闸门；202 条断言；非产品链、未上机。 |

## 载荷 navv15 → navv19

| 文档 | 一句话 |
|---|---|
| [navv15-2026-12-09.md](../reports/navv15-2026-12-09.md) | 熔断 + 安全模式 + 身份闸门（IDGATE）：装前先核站点字；240,860 B / `ce622620…`。 |
| [navv16-2026-12-09.md](../reports/navv16-2026-12-09.md) | 原子熔断（双槽 + 账本）：解决 navv15 单槽被写坏后永久拒绝；243,692 B / `95ff1a5f…`。 |
| [navv17-2026-12-09.md](../reports/navv17-2026-12-09.md) | 熔断退役：这块 FAT 没有 fsync/rename，跨开机熔断不可靠；改为纯 RAM 迟到帧守卫 + 物理恢复；239,712 B / `a559b7df…`。 |
| [navv18-2026-12-11.md](../reports/navv18-2026-12-11.md) | 白名单门控写：38 条写路径只开放 **13** 条（页 0 六 + 页 9 七；`WHITELIST_STRICT=1` 时 12），非白名单 0 次 dispatcher + 侧写双保险；243,332 B / `effaaf29…`；668 条既有断言。 |
| [navv19-2026-12-11.md](../reports/navv19-2026-12-11.md) | 站点收养（上次留下的自己的钩子字不再 REFUSE，`cleaned=1`）+ 写日志加固（提交即落盘、每 200 帧重写 `when=final`、`Wrote OK`）；243,680 B / `c737e1bd…`；**921 条断言**；**未上机**。 |

## 真机（2026-12-11）

| 文档 | 一句话 |
|---|---|
| [hw-verified-2026-12-11.md](../reports/hw-verified-2026-12-11.md) | 第一次在真机上写成功：Color Space sRGB→AdobeRGB→sRGB，4/4 `ok=1 side=0`；10 项真机清单；页 0 模型 100% 对上；两个真机 bug；GX9 软开关事实。原始日志在 [`docs/hwlogs/`](hwlogs/)。 |
| [sidebar-whitelist-2026-12-11.md](../reports/sidebar-whitelist-2026-12-11.md) | 38 条写路径逐条真调用实测：CLEAN 13 / SIDEBAR 3 / ABORT 22；黑名单 `0x000A`/`0x001A` 会静默改别的字段且写回撤不掉。 |
| [abort8-2026-12-11.md](../reports/abort8-2026-12-11.md) | 22 条 ABORT 全部定性为模拟器侧（句柄 `0x06321F40` 的 payload 指针为 0 → `blx 0`；一条 NEON `vpush`），不是固件拒绝；`0x00020948` 是 RTOS 锁对象的所有者字，不是地址。 |
| [recovery-proven-2026-12-11.md](../reports/recovery-proven-2026-12-11.md) | 另一条路线的实机事故 + 8 种软件手段失败 + 三键门冷启动救回（官方包改名 `MC282.upd`、拔电池 ≥2 分钟、`0x508`）；并说明我们的站点都在媒体任务之后、且不写 flash。 |
| [redteam-fuse2-2026-12-09.md](../reports/redteam-fuse2-2026-12-09.md) | 熔断第二轮：navv16 的账本撕裂会**误锁**、记录撕裂会**清零计数**——"一次写坏只损失一飞"对账本不成立；这是 navv17 退役熔断的直接依据（101 条断言 / 84 次真实 `entry()`）。 |

## 设置通道与外部研究

| 文档 | 一句话 |
|---|---|
| [property-channel-2026-12-09.md](../reports/property-channel-2026-12-09.md) | 相机设置的通用读写通道（`nm_get/nm_set`）静态分析：排 job 给相机 UI 任务，由固件自己 commit。 |
| [lumix-research-survey-2026-12-09.md](../reports/lumix-research-survey-2026-12-09.md) | Lumix 固件研究仓库调研：有没有 GX9、有没有能直接用的东西、上游 NOVA 对 GX9 什么态度。 |
| [lumix-s5-arch-2026-12-09.md](../reports/lumix-s5-arch-2026-12-09.md) | Lumix S5 的「一次性最小引导 + 纯 SD 管理」架构考据：哪些能抄、哪些根本不存在。 |
| [lfr-gx9-mining.md](../reports/lfr-gx9-mining.md) | 从 flickering-star 的 Lumix 研究里挖 GX9 锚点：163 条（73 verified / 85 partial / 5 refuted）。 |
| [muyky-audit-2026-12-09.md](../reports/muyky-audit-2026-12-09.md) | 把 Muyky 的 178 条地址 `#define` 逐条对照：29 一致 / 3 冲突 / 91 他们有我们没有；最值得抄的是崩溃熔断 + 安全模式 + 装前身份闸门。 |
| [fuchaz-latest-2026-12-09.md](../reports/fuchaz-latest-2026-12-09.md) | FuchaZ 当天 27 个 commit 全读：727/729 撤回、`0xE8003`→`0xE8004`、LUT Cb/Cr 真机修复；他们说对的地方我们照单承认。 |
| [web-sweep3-2026-12-09.md](../reports/web-sweep3-2026-12-09.md) | 全网第三轮：Muyky 开源、FuchaZ 真 HEAD 更新、上游 NOVA 未动；“L2 真改相机”全场没有人上机成功，包括我们。 |

## LUT 审计

| 文档 | 一句话 |
|---|---|
| [lut-audit-2026-12-09.md](../reports/lut-audit-2026-12-09.md) | 对另一条路线"实时 LUT"的独立审计；其中三条“硬伤”后来被撤回（`0x20CC` 步长算错、`table[0]` 只对 channel 0、guard 根因不成立），现状见 [redteam-claims](../reports/redteam-claims-2026-12-09.md) 与 [reply6](../reports/reply6-to-them-2026-12-09.md)。 |

## 红队与自我纠错

| 文档 | 一句话 |
|---|---|
| [redteam-navv11-2026-12-09.md](../reports/redteam-navv11-2026-12-09.md) | 对 navv11 的独立证伪：16/16 端到端不成立（异常被吞）、664 B `eep_fix` 整块回灌；2 P0 / 4 P1 / 8 P2。 |
| [redteam-claims-2026-12-09.md](../reports/redteam-claims-2026-12-09.md) | 27 处过度表述审计（6 P0 / 14 P1 / 7 P2）：727/729、SMP 经历、flags 根因、level-0 读值等，逐条给改法。 |
| [commit-gaps-2026-12-09.md](../reports/commit-gaps-2026-12-09.md) | 三行“提交不了”逐个查清：`0x07`/`0x36` 是回读读错派生字段，`0x1A` 是单调闸门，不是外设依赖。 |
| [sub-zero-revive-2026-12-09.md](../reports/sub-zero-revive-2026-12-09.md) | `sub==0` 的 9 行能不能真正提交：闸门把 `sub` 当值表指针；只有 2 行是值行，合成 24 B 表可救 `0x7C`。 |
| [row3-fix-2026-12-09.md](../reports/row3-fix-2026-12-09.md) | 页 0 四行回读判据补丁（`0x07`/`0x36`/`0x1A`/`0x7C`），507 行 patch；navv14 的 A 组来源。 |

## 协作

| 文档 | 一句话 |
|---|---|
| [collab-2026-12-08.md](../reports/collab-2026-12-08.md) | 给另一条路线的答复包：loader 钩点、交换漏斗、按键结构、面板几何，外加我们踩过的 6 个坑。 |
| [to-them-2026-12-09.md](../reports/to-them-2026-12-09.md) | 回信（长文）：`0x0405056C` 的调用者是 28 处不是 25 处；**“guard 分支是毁机真因”已被 [reply6](../reports/reply6-to-them-2026-12-09.md) 撤回**，对外只发 reply6 / SHORT 版。 |
| [adopt-or-avoid-2026-12-09.md](../reports/adopt-or-avoid-2026-12-09.md) | 借鉴 / 规避对照表；**部分结论已撤回**（`0x20CC` 步长、`table[0]==0`、guard 根因），现状以 [reply6-to-them](../reports/reply6-to-them-2026-12-09.md) 与 [redteam-claims](../reports/redteam-claims-2026-12-09.md) 为准。 |

## 救回与备份

| 文档 | 一句话 |
|---|---|
| [recovery.md](../reports/recovery.md) | 救回手册：先分三种"坏"（载荷 HANG / 屏坏 / 起不来），再按置信度选路径；每条都标了实测还是推断。 |
| [nand-backup-2026-12-09.md](../reports/nand-backup-2026-12-09.md) | 出厂分区只读备份载荷：`0x041FFECE` 必须用奇数指针 `0x041FFECF` 调、返回码只看负值；分区逻辑地址逐条重算。 |

---

- 想按时间顺序看发生了什么：根目录 [`CHANGELOG.md`](../CHANGELOG.md)。
- 想看当前状态与还没做完的事：根目录 [`CURRENT.md`](../CURRENT.md)。
- 想知道每一行能不能真读怎么写： [`docs/CAPABILITY-MATRIX.md`](CAPABILITY-MATRIX.md)（由
  `docs/gen_capability.py` 生成，不要手改）。
- 报告里的历史数字互相打架时，以最新报告 + 磁盘上的产物为准；`reports/INDEX.md` §10 有一张
  "同一指标、不同数字"的对账表，可以对照着看。

## 路线与研究

- [`ROUTE.md`](ROUTE.md) —— **现在走哪条路、哪些路已经走死**（先读这个）
- [`research/`](research/README.md) —— 2026-12-13/14 通宵的研究记录（含两处自我撤回）
  - [`research/NIGHT-SHIFT.md`](research/NIGHT-SHIFT.md)
  - [`research/LUT-APPLY-CHAIN.md`](research/LUT-APPLY-CHAIN.md)
  - [`research/ENTRY-OFFSET-TRAP.md`](research/ENTRY-OFFSET-TRAP.md)
  - [`research/egl-layer.md`](research/egl-layer.md) + [`research/gx9-api-table.txt`](research/gx9-api-table.txt)
  - [`research/teammate-patches.md`](research/teammate-patches.md)
  - [`research/service-mode-ram.md`](research/service-mode-ram.md)
