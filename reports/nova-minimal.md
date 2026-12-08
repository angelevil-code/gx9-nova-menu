# NOVA-GX9 · A 分支：**最小可运行 NOVA** 可行性分析

> 生成：2026-12-06 · 只读分析，未改 `repo/`、`build/gx9/tree`、台账 · 本文是唯一新增文件
> 口径现场重算：门禁 `639 处 / 524 地址`、映射 `347/917`（high 298 / medium 46 / single 3 / REFUSE 570）、SDK `43/43`。
> 与旧报告不一致处一律以产物为准，冲突点见 `reports/INDEX.md` §10。

---

## 0. 一句话结论

**能跑的最小 NOVA 不是"某个模块"，而是"一条上屏路径"。**
NOVA 的 C 核（渲染器/控件/菜单引擎/字库/胶片库）**已经 0 个固件地址依赖**，可以直接编译；平台层与显示层里
**所有函数依赖都已解析**（swap 漏斗、plane 切换、13 号锁、cache 维护、eglWaitClient 全是 high）。
真正卡住 L1 的只剩**一个 RAM 数据地址**：

| 缺的是什么 | 现状 | 后果 |
|---|---|---|
| **OSD 帧缓冲基址**（GX80 `0x0564cd00`）**或**它所在的屏幕记录表（GX80 `0x03dc3058`） | `region=ram`、`class=REFUSE`、**0 候选**（`raw_word=0`：该值在 GX9 明文里根本不作为 32 位字出现） | 画不出第一块颜色 |
| 其余 6 个 RAM 字（OSD1 / SHADOW_D / TVSCREEN / UI_APP / VIS_DMODE / SWAP_LIT） | 全部 REFUSE、全部 0 候选 | 只影响"可靠地画"（防撕裂、防 TV、防被固件覆盖），不影响"画出任何可见内容" |

所以结论分三句：

1. **L1 可行，但今天不可上机**：只差 1 个数据地址，且这个地址**只能真机取**（静态已证明取不到）。
2. **L2 不需要新依赖**：字库是构建期生成进 `src/assets.c` 的 4-bit RLE 位图（Barlow OFL / Material Symbols Apache-2.0），
   不是固件字库、不读卡、不依赖任何未解析地址。L2 = L1 + 约 1 KB 代码。
3. **L3 有三条路**，最便宜的一条（Fn 键 → 打开 NOVA 屏）**未解析依赖为 0**；最贵的一条（原生菜单插项）是
   `natmenu.c` 的 33 处门禁 + 7 个 handler 函数，不建议先做。

---

## 1. 口径（先说清数字，否则会和别的报告打架）

| 词 | 本文定义 | 出处 |
|---|---|---|
| **已解析** | `gx9_addrmap_final.tsv` 里 `class ∈ {high, single}`。**`medium` 不算**——构建器 `ACCEPT_CLASSES = {"high","single"}`，medium 一律 REFUSE | `port/gx9/rewrite_gx9.py:74` |
| **未解析 / 缺** | 该表的 `REFUSE` 行，或压根不在表里 | `out/gx9_port/gx9_addrmap_final.tsv` |
| **门禁** | `check_literals.py` 扫 `build/gx9/tree/src` 仍为 v1.2 地址的字面量：**639 处 / 524 个地址** | `build/gx9-rewrite-literals.log`；本次复跑一致 |
| **重写台账** | `REWRITE_REPORT.tsv` 逐条 1799 处：`rewrite 647 / refuse 1131 / skip 21`。比门禁宽——含注释、常量、以及"已解析但没被重写"的少数站点 | `build/gx9/REWRITE_REPORT.tsv` |
| **SDK** | `port/gx9/sdk/gx9.h` 的 43 个入口，全部有 GX9 落点 | `out/gx9_sdk_report.json` `totals` |

映射全景（本次重算，与 `FINAL-REPORT.md` §2 一致）：

| region | high | medium | single | REFUSE | 总 |
|---|---:|---:|---:|---:|---:|
| program_code | 165 | 4 | 1 | 91 | 261 |
| program_data | 94 | 19 | 2 | 2 | 117 |
| postboot1 | 29 | 7 | 0 | 23 | 59 |
| postboot2 | 1 | 2 | 0 | 11 | 14 |
| settings_ram | 8 | 14 | 0 | 21 | 43 |
| **ram** | **1** | **0** | **0** | **422** | **423** |

**这张表就是全部问题的形状**：代码与静态数据基本通了，`ram` 区 0.24% 通过率是死结。
显示帧缓冲、屏幕记录表、UI 状态字、设置工作副本——全都落在 `ram` 区。

---

## 2. 模块 → 依赖 → 是否已解析

计数口径：`重写台账` = 该文件被扫描到的固件地址字面量处数（总/已解析/未解析）；
`门禁` = 仍以 v1.2 字面量留在树里、会让构建 `exit 4` 的处数（**这是真正的阻塞数**）。
`SDK 函数` = 该模块按名字直接调用的 `gx9.h` 入口（其余都是裸地址）。

### 2.1 全表

| 模块 | 作用 | 重写台账 总/已解析/未解析 | 门禁处数 | SDK 函数 | 判定 |
|---|---|---|---:|---|---|
| **gfx.c** | 软件渲染器（混合/圆角/盘/多边形/4-bit RLE 字/图标） | 0 / 0 / 0 | **0** | — | ✅ **可直接跑**，只差一个 `u32 *fb` 由调用者给 |
| **ui.c** | 设计系统与控件（M-Film 移植） | 0 / 0 / 0 | **0** | — | ✅ 可直接跑（依赖 gfx） |
| **menu.c** | 菜单引擎（Home/设置页/选择器/触摸命中/弹簧动画） | 0 / 0 / 0 | **0** | — | ✅ 可直接跑（依赖 gfx/ui/pages） |
| **pages.c** | 菜单内容表（35+ 项） | 1 / 0 / 1 | 1 | — | ⚠️ 只差 1 个设置字 `0x41e04`（"剩余张数"信息行） |
| **i18n.c** | 多语言（FNV-1a 字符串 id + 卡上语言包） | 0 / 0 / 0 | **0** | — | ✅ |
| **assets.c / .h** | 10 种字号（+4 别名）+ S9 专用 5 个 + 83 个图标的 4-bit RLE 数据 | 0 / 0 / 0 | **0** | — | ✅ 构建期生成，**非固件资源** |
| **filmdb.c / looks.c / lut3d.c / lutc.c / can.c** | 胶片库、外观、3D LUT、罐体 | 0 / 0 / 0 | **0** | — | ✅ |
| **cube.c** | `.cube` LUT 导入 | 4 / 3 / 1 | 0（余 1 处为常量误判） | fs_read, fs_seek | ✅ 可用 |
| **s9menu.c** | S9 风格菜单渲染 | 0 / 0 / 0 | **0** | — | ✅ 渲染可跑；数据来自 natmenu → 受 natmenu 阻塞 |
| **ovl.c** | 叠加层元素（HUD 精灵） | 0 / 0 / 0 | **0** | — | ✅ 但只对 hud.c 有用 |
| **ramdump.c**（自建） | 诊断：卡标记触发 RAM dump | 0 / 0 / 0 | **0** | fs_close, fs_open, fs_remove, fs_seek, fs_write, sys_ticks | ✅ 已编译、已单测、未上机 |
| **tramp.S** | 汇编 trampoline（键/ip/touch/刷 cache） | 7 / 3 / 4 | 0（4 处是 `@` 注释，门禁已剥离） | key_scan 等已解析 | ✅ |
| **fw.c** | 平台层：entry、任务、FTL、USB mailbox、渲染驱动、键钩子 | 28 / 21 / 7 | **6** | 16 个（fs_*、mpl、msg、key_scan、irq、ticks…） | ⛔ 阻塞：`OSD0/OSD1`、`SCR_LCD`、键扫描字 `0x1fc88bc` |
| **disp.c** | 显示接管（swap 漏斗、plane 可见性、13 号锁） | 39 / 20 / 19 | **19** | dcache_clean, dly_tsk | ⛔ 阻塞：14 个地址（9 个 RAM 数据 + 3 个 postboot 站点 + 2 个范围常量） |
| **hud.c** | HUD 合成（实时取景叠加） | 18 / 2 / 16 | **16** | dcache_clean, dly_tsk, irq_lock/restore | ⛔ 阻塞（可整块裁掉） |
| **feat.c** | 功能总集（12 个特性 + 配置 + 状态机） | 52 / 12 / 40 | **16** | indicator_set | ⛔ 阻塞（可整块裁掉，菜单会少功能） |
| **expo.c** | 曝光/同步扫描/LVM 表 | 41 / 19 / 22 | **22** | fs_read/seek/write | ⛔ 阻塞 |
| **pstyle.c** | Photo Style / romdesc 59 行 | 95 / 47 / 48 | 5 | — | ⚠️ 半通：48 处里 **43 处是 medium 数据表**（10 个地址，内容已按 GX9 重生成，只是门禁只认 high），5 处 postboot1 |
| **natmenu.c** | 原生菜单注入（读/写固件页表） | 41 / 8 / 33 | **33** | — | ⛔ 阻塞 |
| **natmenu_table.inc** | 原生菜单 145 项 / 421 个值表项映射（`NM_ITEM_COUNT 145`） | 403 / 37 / 366 | **366** | — | ⛔ 最重的一块 |
| **native.c** | 原生 UI 集成钩子（Fn/Setup/UI 任务/CineLike） | 78 / 51 / 25 | **21** | irq_lock/restore, msg_recv | ⚠️ 半通：**Fn 站点与 UI 任务站点已解析**，设置区/菜单表未解析 |
| **theme2.c / theme2_layout.inc** | 原生菜单"S9 外观"主题与布局补丁 | 18/12/6 · 18/0/18 | 6 · 18 | — | ⛔ 阻塞（纯观感，可直接放弃） |
| **opengate.c** | 4:3 全高 24p 开门 | 17 / 2 / 15 | **15** | — | ⛔ 阻塞（独立特性，可裁） |
| **usbcam.c / .h** | USB 摄像头 | 48 / 8 / 40 | 3 · 11 | — | ⛔ 阻塞（可裁） |
| **gx80_state.h** | 只读状态访问器头（S/S2/键扫描结构） | 28 / 2 / 26 | **26** | — | ⛔ 26 处都在头文件里（门禁扫描全部文件，与谁 include 无关）；仅 `fw.c` include 它 |
| **unhook.h** | 暖重启回滚 journal | 20 / 8 / 12 | 5 | — | ⚠️ 半通（journal 落在我们自己的槽 `0x00B1D800`，不碰固件） |
| **g9_*.c（8 个）** | G9 功能移植（AE/夜视/Fn 扩展/AF 放大/评分/文件夹/颗粒） | 见下表 | 见下表 | — | ⚠️ 各自缺 1–6 个 |

**g9_* 明细**（这些是"功能"，不是"骨架"，第一版全部可以不要）：

| 模块 | 总/解析/未解析 | 门禁 | 缺的最关键一个 |
|---|---|---:|---|
| g9_camset.c | 30/10/20 | **20** | 相机设置快照字段表（设置区） |
| g9_fnx.c | 11/5/6 | 6 | `FW_WB_SET 0x36599c`、`FW_PS_OK 0x392274` 等 4 个函数 |
| g9_folder.c | 8/2/6 | 6 | `DCF_STATE 0x03e213e0`（pb2 数据） |
| g9_night.c | 18/13/5 | 5 | 夜视参数块 |
| g9_afscope.c | 12/9/3 | 3 | `MFA_ST 0x1d78c68`、`S_BASE` |
| g9_ae.c | 6/5/1 | 1 | `C_OFS76 0x12f9f2`（指令字） |
| g9_rating.c | 7/6/1 | 1 | `DCF_STATE` |
| grain.c / g9grain.c / monograin.c | 3/2/1 · 7/6/0 · 0 | 1 · 0 · 0 | `SITE_B 0x24a324`（指令字） |

### 2.2 "纯 C 核"清单：**52 个源文件，0 个固件地址**

```
assets.c assets.h boot.h can.c can.h cube.h disp.h filmdb.c filmdb.h fwdisp.c fwid.h
g9_ae.h g9_afscope.h g9_camset.h g9_fnx.h g9_folder.h g9_night.h g9_rating.h
g9grain_q.inc g9menu.h g9ports.h gfx.c gfx.h grain.h hud.h i18n.c i18n.h lmonod.inc
looks.c looks.h lut3d.c lut3d.h lutc.c lutc.h lutgroups.h menu.c menu.h monograin.c
monograin.h native.h ovl.c plat.h ramdump.c ramdump.h s9menu.c s9menu.h s9names.inc
s9place.inc theme2.h ui.c ui.h vlogluts.h
```

这 52 个文件是"平台无关的 C 核"这一说法的**可验证版本**：`gfx.c`(374 行) + `ui.c`(359) + `menu.c`(1420) +
`assets.c`(字库) + `i18n.c` 里**没有一个**固件地址。它们缺的不是地址，是**一个帧缓冲指针**和一个**每个 band 被调用一次的节奏**。

> 这正是上游 NOVA 的架构：`render()` 逐 band 画（band 缓冲 `720x48x4 = 138,240 B`，源码注释写 138 KiB，在**我们自己的内存**里），
> 画完再 `g_present()` 到固件的 OSD 缓冲。**"画"这一步完全不碰固件内存，"上屏"这一步才碰。**
> 见 `repo/developer/src/fw.c:354,374-391`。

### 2.3 三个"可以先跑"的候选子集

| 子集 | 组成 | 未解析依赖 | 结论 |
|---|---|---|---|
| **S-A 渲染自证** | `gfx.c + assets.c + i18n.c + 自写 main` | **0** | 今天就能跑：在**自己的** 138 KiB band 缓冲里画一帧，写卡成 PPM/PGM 检查。不需要相机、不需要任何固件地址。**这是"NOVA 能画"的证据，但不是"相机能显示"的证据。** |
| **S-B 菜单自证** | S-A + `ui.c + menu.c + pages.c + can.c + filmdb.c + looks.c` | **1**（`0x41e04`）+ 链接期需补 `feat_*` 桩 | 在模拟器/宿主里可以完整出菜单；`menu.c` 引用 `feat_*` 符号，要么带上 `feat.c`（+16 处门禁），要么写几十行桩（推荐） |
| **S-C 上屏** | S-B + `fw.c + disp.c`（+ 可选 `hud.c`/`feat.c`） | **1 个 RAM 地址**（+ 可选 6 个加固字） | 这就是 L1/L2 的全部差距 |

> 一门心思要把整个 `build/gx9/tree` 编到干净是 639 处的活；而 **S-C 只带 6+19+1 = 26 处门禁**
> （含 `hud.c` 则 42 处）。这就是"最小子集"在数量上的意义。

---

## 3. L1：payload 能在屏幕上画出**任何**可见内容

### 3.1 架构结论：上屏只需要**一个**数据地址

上游 NOVA 有两条上屏路（`repo/developer/src/fw.c:374-391`）：

```
路 A（有显示钩子 / 接管）:  front = disp_front()      ← 来自屏幕记录表 [SCR_LCD+0x2c]
                           g_present(front, 0, 5120, 0); osd_flush(front, ...)
路 B（无钩子 / 回退）:      g_present(OSD0, OSD1, 5120, 0); osd_flush(OSD0/OSD1, ...)
```

- **路 A 需要** `SCR_LCD`（GX80 `0x03dc3058`）→ 读出记录 → `+0x10/+0x14` 就是两块缓冲，`+0xe` 是当前显示索引。
  **拿到这一个字，OSD0/OSD1 都不用预先知道**（记录里就有）。
- **路 B 需要** `OSD0`（GX80 `0x0564cd00`）+ `OSD1`（= `OSD0 + 0x384000`，GX80 实测两块相邻，1280×720×4）。
  拿到基址一个字，第二块可由几何推出（并用运行时校验确认）。

两条路**互斥，且都只要一个字**。这是本文最重要的结论。

### 3.2 精确依赖清单（L1）

#### 已解析——**不缺**

| 地址(GX9) | 名字 | 用途 | 证据 |
|---|---|---|---|
| `0x0480A442` | swap 漏斗（v1.2 `0x964408`） | 每次交换的唯一入口，路 A/路 B 都可在此挂钩 | `REWRITE_REPORT.tsv:src/disp.c:11` high |
| `0x047F83AE` | `egl_wait_client` | 上屏前同步 GPU 队列 | `gx9_sdk_report.json` |
| `0x0406C368` | 可见性 applier（v1.2 `0x2b583c`） | plane 开关落到硬件 | `src/disp.c:15` high |
| `0x0406C279` / `0x0406C6D7` | `lock13_acquire/release` | 改可见性必须持 13 号锁 | `src/disp.c:23,24` high |
| `0x0405F850` | `plane_set_source` | 改 plane 源（**备选方案见 3.3-C**） | `gx9_sdk_report.json` |
| `0x0432688C` | `dcache_clean`（ARM 模式，地址保持偶数） | **必须**：CPU 写的像素要刷到 DMA 可见 | `gx9_sdk_report.json`（was `0x43413c`） |
| `0x04326778` | `DC_CLEAN_INV`（clean+invalidate 循环，ARM） | HUD 用，非必需 | `src/disp.c:28` high |
| `0x04140216` | Fn 执行器（v1.2 `0x217e3a`） | L3 用 | `src/native.c:224` high |
| `0x03F6D5B4` | UI 循环 recv 站点（v1.2 `0xa355c`） | 在 UI 任务里跑代码（L3 用） | `src/native.c:40` high |
| `0x0426570A` | `ui_redraw` | 让固件重画整屏 | SDK 43 |

#### 缺——**精确清单**

| 地址(v1.2) | 用途 | 用在哪 | 类别 | 现有候选 | 备注 |
|---|---|---|---|---|---|
| **`0x03DC3058`** | **LCD 屏幕记录表项**；`+0x2c` → 表面记录 `{+4 EGLSurface, +0xe 索引, +0x10/+0x14 两块缓冲}` | `fw.c:376`、`disp.c:32,172`、`hud.c:18` | ram / REFUSE | **0**（`raw_word=0`，"该地址不作为 32 位字出现在镜像里"） | 路 A 的唯一必需项；`SCR_TV = +0x38`，可一并推 |
| **`0x0564CD00`** | **OSD0** 帧缓冲基址（1280×720×4） | `fw.c:22`、`disp.c:29`、`hud.c:15`、`emu.py:139` | ram / REFUSE | **0** | 路 B 的唯一必需项 |
| `0x059D0D00` | OSD1 = OSD0 + `0x384000` | 同上 | ram / REFUSE | **0** | 可由 OSD0 推 + 运行时校验 |
| `0x01D93640` | 寄存器影子（LCD 块 +0x120）：**当前 plane 源** | `disp.c:35`、`hud.c:19`、`emu.py:155` | ram / REFUSE | 0（`ram_map` 说"无静态访问者"） | 加固：用来确认"扫出的是真的当前帧" |
| `0x03C0543C` | TV/HDMI 是否在卖（-1 = 无） | `disp.c:34`、`hud.c:20` | ram / REFUSE | 0 | 加固：TV 时像素格式不同，必须跳过 |
| `0x01D6DBD4` | 当前 UI app id（1 = 拍摄屏） | `disp.c:36`、`hud.c:21`、`native.c`、`natmenu.c` | ram / REFUSE | 0 | 加固：只在拍摄屏上画 |
| `0x01D761DC` | UI plane 模式（可见性 applier 用） | `disp.c:26` | ram / REFUSE | 0 | 只有"接管"路需要 |
| `0x03C05BF0` | 交换漏斗被搬走的那条 `ldr` 的字面量 | `disp.c:13,82` | ram / REFUSE | 0 | 只有"接管"路需要 |
| `0x03C00000..0x03E14000` | 屏幕记录合法性范围（2 个常量、6 个站点） | `disp.c:107,159,172` | ram / REFUSE | — | **不是真依赖**：可改成"其它宽松上界"或干脆去掉范围检查 |
| `0x00972546` / `0x0097264E` / `0x0097269A` | swap 站点分类（TV presenter/resync） | `disp.c:120,121` | postboot1 / REFUSE | 0 | 只影响计数器分类，可置 `DSC_OTHER` |

**一句话**：L1 的必需项 = `SCR_LCD` **或** `OSD0`，**一个**。其余全是"画得更稳"的加固项。

### 3.3 怎么才能拿到那一个地址（三条路，按风险从低到高）

**都在既有工具上做，不新造轮子。**

#### A. 真机只读 dump + 离线找（**推荐先做**）

现状：真机只读会话已验证可行——service 模式 + USB `0x48` 读 1 KiB 块，两轮共读了
`out/ram_reads/`（37 块）与 `out/ram_snap/`；工具是 `port/gx9/usb_read.py`、`ram_probe.py`、`ram_watch.py`。
另有**已实现、已编译、已单测、未上机**的卡内 dump 模块 `src/ramdump.c`，计划表 `out/ramdump_plan.tsv`。

要读的窗口：**`0x05C00000 .. 0x06400000`（8 MiB）**。理由：GX9 所有被真机观察到"活"的 RAM 都落在这段
（`0x5EB0000` 菜单表、`0x612B000` 设置副本、`0x61FDC00` TCB、`0x6350800` 模式字），
已实测的 GX80→GX9 RAM 位移**不是常数**（`0x1D6DBD4→0x5EC0B7C` = +0x41A3DA8；`0x1F600C8→0x613B5A0` = +0x41D3AD8；`0x1D20AB4→0x5EB08E0` = +0x41DFE2C），所以「用位移推 OSD」**不成立**——这一段窗口只是「唯一有真机证据 + 已有 dump 计划覆盖」的最大公约数，**OSD 是否在里面是假设，不是结论**。
`ramdump2.c` 的 PLAN 已经覆盖了 `0x5C00000+0x2B0000`、`0x5F00000+0x100000`、`0x6000000+0x12B000` 等块，
**改 PLAN 表即可，不用写新代码**（注意 8 MiB 上限）。

离线判定规则（三条同时满足才认）：

1. 存在两个相距 **`0x384000`** 的候选 `X`、`X+0x384000`；
2. 两块都是"像素样"：每 4 字节一像素，alpha 字节绝大多数是 `0x00`/`0xFF`，RGB 字节分布集中（UI 底色）；
3. 两块内容**几乎相同**（双缓冲同一画面），差异 < 1%。

> 第 3 条是最强判据：屏幕双缓冲的统计特征极难巧合。
> 若 `0x384000` 在 GX9 不成立（画幅不同），退化规则：找"两块连续、内容 99% 相同、各 ≥ 2 MiB 的区域"，
> 差值即为 GX9 的帧大小——这本身也是一条需要记录的事实。

**这一步不需要动固件、不写相机，只读卡。**

#### B. 交换钩子寄存器探针（1 次 code patch，站点已解析）

在 `0x0480A442`（swap 漏斗，**high**）装 `b.w` trampoline，把 `r0..r12/sp/lr` 每帧记 64 B 到我们自己的缓冲，
每 N 帧写卡。返回地址栈里有 `0x972e5a` 的调用者，而 `0x972e5a` **持有表面记录指针**
（它 `strh` 索引到 `record+0xe`，见 `disp.c:265` 注释）。从寄存器/栈里就能反推记录指针。

- 前提：先确认 GX9 该站点的原始 4 字节。`disp_install()` 校验的是 GX80 的 `{40 4a 70 b5}`
  （`disp.c:16`）；GX9 的要在明文 `out/gx9_dec/05_postboot1.bin` 里定位（Ghidra 已把
  pb1 导入在基址 `0xC40000`，见 `reports/postboot-ghidra.md:81`；`0x0480A442` 的运行时加载偏移需先从
  `reports/postboot-*.md` 的段表确认）。
- 风险：改 4 字节代码。缓解：只改一个对齐字、只在一个 64 B cache line 内、写完 `dcache_clean` +
  `icache_invalidate_all`（均已解析），并在退出前写回原始字节。**这条要在 A 失败后才做。**

#### C. 绕开帧缓冲：把 plane 源改成我们自己的缓冲（**不推荐，但技术上可行**）

`plane_set_source(0x0405F850)` 是已解析的 SDK 入口，`disp.c` 的 `disp_setsrc()` 显示它吃
`s[0]=out(0/1), s[1]=6, s[2]=addr|0x10000000`。理论上把我们自己的缓冲塞进去，屏幕就显示我们的内存。

**为什么不推荐**：LCD 需要 `720×480×4 = 1,382,400 B`（按 stride 5120 算是 `2,457,600 B`），
而 payload 槽只剩 **176,724 B**（`_end 0x00B07DAC`，上限 `0x00B33000`）。整个洞（`0x9F0000..0xC40000`）
也才 2,424,832 B，**差 32 KiB 装不下 720×480 的一帧**。所以这条路要么改 memplan，要么只画一条 band
（显示会读到缓冲外的垃圾）。**留作 L1 的 Plan C 记录，不作为第一版。**

### 3.4 L1 判定

| 项 | 结论 |
|---|---|
| 原理上可行？ | **是**。全部函数依赖已解析，绘制本身不需要任何固件地址 |
| 今天能上机？ | **否**。缺 1 个 RAM 地址，静态不可解（本轮实测：`0x0564cd00` / `0x03dc3058` / `0x01d93640` / `0x01d6dbd4` 在 GX9 全部 36 个明文节里**一次都没出现**为 32 位字；唯一命中的 `0x059d0d00` 在 `31_rootfs2.bin`，属 Linux 侧巧合） |
| 最快路径 | A（只读 dump 8 MiB → 离线找双缓冲），1 个会话；失败再走 B（1 次 code patch 的寄存器探针） |
| 拿到之后的工作量 | < 200 行 C（含 fail-closed 校验与写卡日志），1 次编译 |

---

## 4. L2：显示一行自定义文字

### 4.1 字库/位图从哪来 —— **不是固件的，是构建期的**

| 问题 | 答案 | 证据 |
|---|---|---|
| 字体文件？ | `gen/fonts/Barlow-*.ttf`（SIL OFL 1.1）、`Noto Sans`（OFL）、`MaterialSymbolsRounded`（Apache-2.0） | `build/gx9/tree/gen/mkassets.py:1-20` |
| 什么时候转成位图？ | 构建期：`mkassets.py` 把字模栅格化成 **4-bit 抗锯齿覆盖率 + RLE**，写进 `src/assets.c` | 同上；`repo/developer/src/assets.c` 已生成（138 行 / 715,592 B 源码 → 链接后 `asset_blob` **134,273 B** + S9 `asset_blob_s9` 73,030 B） |
| 运行时读什么？ | `asset_blob[]`（二进制块）+ `font` 结构（`g`/`cp`/`n`/`height`/`ascent`/`kp`/`ks`/`cc`/`cmark`） | `src/assets.h` |
| 有哪些字号？ | `F_XS 13 / F_SM 16 / F_MD 20 / F_MDB 20 / F_LG 27 / F_ROW 24 / F_XL 50 / F_LBIG 54 / F_LNAME 25 / F_LSM 13` + 别名 `F_SMALL/F_BODY/F_BOLD/F_TITLE` + S9 专用 `F_S9*` | `assets.h`、`mkassets.py` |
| 要不要卡上放字库？ | **不要**。英文/拉丁全内建。只有中日韩/西里尔/希腊要卡上语言包 `NOVALANG.BIN`（`gen/mklang.py`） | `mkassets.py` `RESIDENT` 注释、`i18n.c` |
| 汉字怎么办？ | 走语言包（`i18n_glyph()` 按语言取字形包）；第一版请用英文，**零新增依赖** | `gfx.c:text16`、`i18n.c` |

### 4.2 L2 依赖清单

| 依赖 | 状态 |
|---|---|
| 帧缓冲（L1 的那一个地址） | **同一个**，无新增 |
| `gfx.c` 文本 API（`g_text` / `g_textb` / `g_textb_c` …） | 0 固件地址 ✅ |
| `asset_blob` + `F_LG` 等 | 数据，构建期 ✅ |
| `dcache_clean` | 已解析 ✅ |
| **新增未解析依赖** | **0** |

> 也就是说：**L2 不比 L1 多一个地址。** 一旦 L1 通，L2 只是"多调一个函数"。

---

## 5. L3：接管一个菜单项

三条路线，从便宜到贵。**都不建议在第一版做**，但清单列全。

### 路线 1（最便宜）：Fn 键 → 打开 NOVA 屏

| 依赖 | 状态 |
|---|---|
| `FN_SITE 0x00217E3A` | ✅ high → `0x04140216` |
| 返回点 `0x00217E3F` | 由站点 `+5` 推出（Thumb 位）= `0x0414021B`；**不需要新映射**（门禁报它只是因为"字面量是 v1.2 地址"） |
| `nv_fn_tramp` 位移的两条指令 | 站点处原始 4 B 需从 GX9 明文确认（`native.c:228` 用 `{70 b5 01 24}`） |
| `FN_MIRROR 0x01F6028F` / `FN_U 0x000400DF` | ⛔ REFUSE ✗2 —— **只有**"把 Fn 槽位指向 NOVA"才需要；只做"按 Fn 打开 NOVA 屏"**不需要** |
| **新增未解析依赖** | **0**（若不做槽位改写） |

这是"接管一个键"，不是"接管一个菜单项"。**但它是三条里唯一今天就能编出二进制的。**

### 路线 2（一个地址）：接管 Setup 菜单第 0xcf 行

| 依赖 | 状态 |
|---|---|
| `SETUP_SITE 0x00232082` | ⛔ REFUSE **1 个 code 地址**，无候选（`address absent from image`） |
| `SETUP_FN 0x003B81AA` | ✅ high → `0x042B0EB2` |
| 判定 | 只差 **1** 个程序代码地址：用真机断点/读回确认该处 `bl 0x3b81aa` 在 GX9 的对应指令即可（`native.c:315` 的 `dec_bl` 逻辑要求同一个 BL 目标） |

### 路线 3（最贵）：原生菜单插项（natmenu 全量）

| 依赖 | 状态 / 现有候选 |
|---|---|
| 5 张页表行 `0x1D20AB4 / 0x1D21F84 / 0x1D23AD4 / 0x1D22FA4 / 0x1D22C74` | ⛔ REFUSE；3 个有 **medium** 候选（`0x5EB08E0` / `0x5EB23C0` / `0x5EB3610`），另 2 个只有 candidate（`0x5EB34A8` / `0x5EB3610`，后者与 medium 撞车）；真机读回已验证「14 个候选字是合法菜单记录 `id\|0x0104`」（`reports/ram-live-state.md` §4.5） |
| 8 个 handler 函数 `0x231660/0x230EDE/0x230CD0/0x231444/0x2329D2/0x2322E8/0x23265A` + `0x23200C` | 前 7 个 ⛔ REFUSE；`0x23200C` ✅ high → `0x0426EB4A` |
| `FW_VAL_GET 0x00A578E4` | ⛔ REFUSE（postboot1，1 个） |
| `G_BLOCK 0x01F5FD80`、`FW_LANG_BYTE 0x03C64E70`、图标文本块 `0x051DCD00..0x05204D00` | ⛔ REFUSE（ram，3 个） |
| `FW_STR_PTR`、`FW_REFRESH`、`FW_REC_SCREEN` | ✅ high（`0x0490D44A` / `0x0413E53A` / `0x042F383C`） |
| 判定 | 共 **19 个不同地址**：7 个 handler 函数 + 1 个 postboot1 函数 + 11 个 RAM 地址/常量（其中 2 个是范围常量、2 个是图标文本块边界）。5 张页表里 3 个有 **medium** 候选（`0x5EB08E0` / `0x5EB23C0` / `0x5EB3610`），另 2 个只有 candidate 且与 medium 撞车。**不建议先做** |

---

## 6. 最小的第一版实现方案

**原则**：第一版**不进 `build/gx9/tree`**（那棵树要保持"门禁拒绝"的原状），**不装任何 code patch**（除了路线 B 的探针），
**只读 + 只写固件本来就属于显示的那块内存**，任何校验失败就什么都不做。

### 6.1 v0：取数（无未知地址，零风险）

| 文件 | 作用 |
|---|---|
| `port/gx9/nova_min/dump_plan.py`（新，~80 行） | 从 `out/ramdump_plan.tsv` 生成 `0x05C00000..0x06400000` 的 8 MiB 计划（≤ `RAMDUMP_MAX_BYTES`），写成 `src/ramdump.c` 用的 `PLAN[]` 片段 |
| 复用 `port/gx9/payload_ramdump2.c` + `nova_payload_gx9.ld` | 打成 `a:\GX9LDR.BIN`；卡根放 `a:\GX9DUMP` 触发，产出 `a:\GX9RAM.BIN` |
| `port/gx9/nova_min/find_osd.py`（新，~120 行） | 离线读 `GX9RAM.BIN`，按 §3.3 三条判据找双缓冲，打印 `OSD0 / OSD1 / 帧距 / 置信理由` |

命令（复用现有构建方式，见 `port/gx9/probe_payload/build_probe.sh`）：

```bash
. tools/env.sh
sh port/gx9/probe_payload/build_probe.sh          # 先证管线（已有产物，可跳过）
# 改 PLAN 后：
bash port/gx9/build-gx9.sh --map out/gx9_port/gx9_addrmap_final.tsv --sdk port/gx9/sdk/gx9.h   # 或按 §6.2 的三步手动编
cp <卡>/GX9RAM.BIN out/ram_reads/            # 从卡拷回
python port/gx9/nova_min/find_osd.py out/ram_reads/GX9RAM.BIN
```

> 现成的 RAM dump 载荷可以直接复用 `port/gx9/payload_ramdump2.c`（PLAN 已覆盖 0x5C00000 起 2.75 MiB +
> 0x5F00000/0x6000000 各一段），**先按现状跑一次**；只有在没命中时才扩到 8 MiB 全窗口。

### 6.2 v1：画出第一个可见方块

| 文件 | 行数估计 | 内容 |
|---|---|---|
| `port/gx9/nova_min/osd_gx9.h` | ~30 | **唯一需要填的东西**：`#define OSD0 0x________`（拿到前是 `#error`，保持 fail-closed）；`OSD_STRIDE 5120`、`OSD_W 720`、`OSD_H 480`、`BOX_H 48` |
| `port/gx9/nova_min/min.c` | ~150 | `entry(status)`：`dly_tsk(3000)` 等 UI 起来 → 校验（见下）→ 每 33 ms 用 `g_fill` 的逻辑往 `OSD0` 与 `OSD0+0x384000` 的顶 48 行写纯色（`0xRRGGBBAA`）→ `dcache_clean(行, 2880)` → 循环；每 5 s 写一次 `a:\NOVAMIN.LOG`（`frames/flushed/last_err`） |
| `port/gx9/nova_min/check_min.py` | ~90 | 断言：`GXLD` 头、`entry = base+8`、`_end ≤ 0x00B33000`、文件里**没有**任何 GX80 地址（`0x0xxxxxx` 段）、`OSD0` 不是占位符、Thumb 位/字对齐 |
| `port/gx9/nova_min/min.ld` | ~5 | `INCLUDE ../nova_payload_gx9.ld`（复用真链接脚本，锚点漂移会立刻失败；与 `probe_payload/probe.ld` 同款） |

**构建**：

```bash
. tools/env.sh
cd port/gx9/nova_min
clang --target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -mfloat-abi=soft -O2 -ffreestanding \
      -fno-builtin -nostdlib -fno-pic -mno-unaligned-access -I../sdk -c min.c -o min.o
ld.lld -T min.ld --gc-sections min.o -o min.elf
llvm-objcopy -O binary min.elf min.bin
python check_min.py min.elf min.bin        # 全 PASS 才能拷到卡
```

**预期现象**（成功的判据，按顺序）：

1. 开机 → 正常进实时取景（**不能**黑屏/卡住；我们没装任何 patch，理论上不可能影响启动）；
2. 约 3 s 后，屏幕**顶部出现一条 720×48 的纯色带**（颜色由 `BOX_COLOR` 常量决定，建议用高对比的品红 `0xFF00FFFF`）；
3. 因为固件每帧都会重画自己的 UI，这条带会**闪**（这是路 B 的已知现象；稳定显示要靠 L1 的"接管"路 A）；
4. 断电重启后消失（**不写 flash/EEPROM**）。

**失败回退**（三层，全部 fail-closed）：

| 层 | 条件 | 行为 |
|---|---|---|
| 编译期 | `OSD0` 未填 | `#error "osd address not measured yet"` —— 不可能产出"看起来能用"的二进制 |
| 运行期-校验 | 候选地址读回来不像像素（alpha 字节既不是 0x00 也不集中）或 `OSD0+0x384000` 与 `OSD0` 内容不近似 | **一个字节都不写**，写日志 `a:\NOVAMIN.LOG`（`why=0xNN`），`dly_tsk` 后返回 |
| 运行期-异常 | 任何 fs 调用失败 | 忽略（不重试、不阻塞启动），payload 返回后 loader 会 `bx` 回原函数 |

**不装 code patch 的额外好处**：不需要 journal、不需要撤销、不可能留下"半改状态"。
这条路唯一的写入是固件本来就在用的 OSD 缓冲——固件下一帧就把它盖掉，**可逆**。

### 6.3 v2（L2）与 v3（L3）的增补

- **v2**：把 `min.c` 里"写纯色"换成"调 `gfx.c` 的 `g_text` 往我们自己的 138,240 B band 缓冲画字，再整块拷进 OSD"。
  需加编译单元：`gfx.c`、`assets.c`、`i18n.c`（**全部 0 固件地址**）。体积代价可测：`asset_blob` 134,273 B，
  加渲染/文本代码后 v2 payload 约 **200 KB**（`_end ≈ 0x00A4xxxx`，远低于 `0x00B33000` 与 1 MiB 读入上限）。
  `check_min.py` 增加一条"文件里必须能找到 `asset_blob` 的非零字节"。
- **v3a（Fn）**：加 `native.c` 的 Fn trampoline 两条（`fn_hook_enable`）。依赖 `0x04140216`（已解析）。
- **v3b（菜单项）**：等 `0x232082`（1 个）或 natmenu 的 19 个地址补齐；**不建议**在 v1/v2 之前动。

---

## 7. 风险与红线

| 项 | 说明 |
|---|---|
| 不写 flash/EEPROM | 本方案全部写入只发生在 RAM；loader/journal 逻辑也不改 |
| 不签固件包 | v1 产物是 `a:\GX9LDR.BIN`，不是 UPD |
| code patch | v0 无；v1 无；**只有** §3.3-B 的探针会改 1 个字，且必须先读回原始字节、写入前后 `dcache_clean`+`icache_invalidate_all`、退出前还原 |
| `0x70` / `0x40000000` | 未触及（永禁用） |
| 双缓冲竞争 | 路 B 必然和 GPU 抢同一块缓冲 → **只应作为 L1 的"证明能显示"，不作为产品形态**；产品要走路 A（接管）或 HUD 合成 |
| 静态不可解已被证明 | 本轮实测：GX9 全部 36 个明文节中，`0x0564cd00 / 0x03dc3058 / 0x01d93640 / 0x01d6dbd4 / 0x01d761dc / 0x03c0543c` 一个都**不作为 32 位字**出现。所以"再想想静态办法"这条路可以关闭了 |
| 前提与旧记录的冲突 | 本文按任务前提「卡根 `a:\GX9LDR.BIN` 已能在 GX9 上跑载荷」展开；`CURRENT.md` 头部仍写「上机 未做」（真机只做过只读会话）。两者矛盾，**按项目规矩登记到 `reports/INDEX.md` §10，不改旧报告**；若前提不成立，§6.1 的 dump 与 §6.2 的 v1 都要先补「loader 上机验证」 |

---

## 8. 复跑命令与证据索引

```bash
cd nova-gx9

# 1) 门禁（639 / 524）与逐站点上下文
PYTHONIOENCODING=utf-8 python port/gx9/check_literals.py --tree build/gx9/tree
PYTHONIOENCODING=utf-8 python port/gx9/check_literals.py --tree build/gx9/tree --explain

# 2) 逐模块字面量台账（1799 行：file/line/region/orig/class/decision）
head -3 build/gx9/REWRITE_REPORT.tsv

# 3) 映射现状（347/917；按 region × class）
PYTHONIOENCODING=utf-8 python - <<'PY'
import csv, collections
rows = list(csv.DictReader(open('out/gx9_port/gx9_addrmap_final.tsv', encoding='utf-8'), delimiter='\t'))
by = collections.defaultdict(collections.Counter)
for r in rows: by[r['region']][r['class']] += 1
for reg in sorted(by): print(reg, dict(sorted(by[reg].items())), 'total', sum(by[reg].values()))
PY

# 4) SDK 43/43
python -c "import json;print(json.load(open('out/gx9_sdk_report.json'))['totals'])"

# 5) 某地址是"已解析/REFUSE/根本不在表里"
grep -i "^0x0*3dc3058" out/gx9_port/gx9_addrmap_final.tsv

# 6) 本轮的"静态取不到"证明（36 个明文节里搜 6 个 RAM 值）
python - <<'PY'
import struct
from pathlib import Path
for v in (0x0564cd00, 0x03dc3058, 0x01d93640, 0x01d6dbd4, 0x01d761dc, 0x03c0543c):
    hit = [f.name for f in Path('out/gx9_dec').glob('*.bin') if struct.pack('<I', v) in f.read_bytes()]
    print(hex(v), hit or 'NOT FOUND')
PY
```

**证据出处**（本文每个数字都能指回）：

| 结论 | 出处 |
|---|---|
| 上屏两条路、band 渲染、`osd_front()` | `repo/developer/src/fw.c:354,361-391` |
| 显示接管依赖的 14 个地址 | `repo/developer/src/disp.c:11-36,107,120-121,159,172`；`REWRITE_REPORT.tsv` `src/disp.c` |
| HUD 的表面记录/寄存器影子 | `repo/developer/src/hud.c:15-29` |
| gfx 的 band 模型与 OSD 字格式 | `repo/developer/src/gfx.h`、`repo/developer/src/gfx.c:g_present` |
| 字库是构建期位图 | `build/gx9/tree/gen/mkassets.py:1-30`、`repo/developer/src/assets.h` |
| Fn/Setup/UI 站点 | `repo/developer/src/native.c:40,224-229,315-316` |
| natmenu 的 19 个依赖 | `repo/developer/src/natmenu.c:6-35,60-66` |
| OSD/记录表在 GX80 的地址与几何 | `build/gx9/tree/emu.py:139-148`（OSD `0x0564cd00/0x059d0d00`、SURF `0x3dc2fa8`、stride 5120） |
| RAM 区不可静态解 | `reports/ram-scout.md`、`reports/ram-live-state.md`、`out/ram_map.tsv`（`raw_word=0`） |
| 真机只读可行 + 0x48 已验证 | `reports/ram-session.md`、`reports/ram-live-state.md`、`out/ram_reads/` |
| ramdump 模块与计划 | `reports/ramdump.md`、`out/ramdump_plan.tsv`、`port/gx9/payload_ramdump2.c` |
| payload 管线自证 | `port/gx9/probe_payload/{probe.c,build_probe.sh,check_probe.py}`、`out/…/probe_payload.bin` |
| loader 契约（r0 = status、entry = base+8） | `port/gx9/loader_gx9.S:1-40`、`out/gx9_memplan.json` |

---

## 9. 复用清单（为什么不自研）

| 要做的事 | 复用什么 | 许可 | 不自研的理由 |
|---|---|---|---|
| 菜单/界面渲染 | 上游 NOVA `gfx.c/ui.c/menu.c`（`repo/`） | MIT + Commons Clause | 已经在 `repo/` 里、已编译、1420 行菜单引擎重写不可能更好 |
| 字体/图标 | Barlow（SIL OFL 1.1）+ Noto（OFL）+ Material Symbols（Apache-2.0），经 `gen/mkassets.py` | 宽松 | 许可证干净、离线可分发 |
| RAM dump / 真机读 | `port/gx9/{payload_ramdump2.c,ramdump.c,ram_probe.py,ram_watch.py,usb_read.py}` | 本项目 | 已实现+已单测，改 PLAN 表即可 |
| payload 链接/校验 | `port/gx9/nova_payload_gx9.ld` + `check_probe.py` | 本项目 | 锚点/memplan 断言都在里面，重写等于绕开 fail-closed |
| 地址映射 | `port/gx9/rewrite_gx9.py` + `check_literals.py` | 本项目 | 门禁是唯一防止"看起来能用的二进制"的东西 |

---

## 10. 待办（本轮不做，登记给 lead）

| # | 事项 | 为什么这轮不做 | 台账 |
|---|---|---|---|
| 0 | **本文即 T114 的交付物** | — | **T114**（verify = `reports/nova-minimal.md`） |
| 1 | 真机只读 dump `0x5C00000..0x06400000`（8 MiB） | 需要相机与操作员；本轮是只读分析 | **T109**（已写"扩到 20 块 7.87 MiB"，与本节窗口几乎一致） |
| 2 | 多状态差分 dump（菜单开/关、实时取景/回放）解"状态相关"RAM 字 | 依赖 1 的通道 | **T112**（`payload_ramdiff.c` + `diff_analyze.py`） |
| 3 | `find_osd.py` 的判据在真实 dump 上标定 | 依赖 1 | T114 子项（待登记） |
| 4 | `port/gx9/nova_min/` 落地（`osd_gx9.h` + `min.c` + `check_min.py` + `min.ld`） | 本轮只出方案，不写实现 | T114 子项（待登记） |
| 5 | `0x232082`（Setup 站点）候选 | 需真机断点/读回 | **T05** |
| 6 | `natmenu` 5 张页表 medium→high | 需真机读回比对（方法已验证） | **T05** |

> 按项目规矩，报告里的每条"待办"都要能在 `_todo.json` 找到同 id：上面 T114 / T109 / T112 / T05 已存在；
> **标"待登记"的 2 条请 lead 加进 `_todo.json`**（本轮按"只写报告"的约束未改台账）。

### 对 **T110** 的输入

T110 要决策"NOVA 全量移植 vs 自建最小可用 mod"。本文的结论直接支持后者作为**第一步**：

- 全量移植的剩余工作量 ≈ 639 处门禁字面量；重写器 canonical 口径按被拒**地址**分：**ram 381** / code 68 / data 20 / settings 28 / postboot 30
  （共 527 个被拒地址，`rewrite_summary.json.stats.canonical`）——ram 占 **72%**。而映射表 ram 区 423 行里只有 1 行 high，
  这是"再做三个月也未必清零"的部分；
- 最小可用 mod 只需要 **1 个 ram 字**（`OSD0` 或 `SCR_LCD`）+ **0 个未解析函数**，就能拿到"相机屏幕上有 NOVA 画的像素"，
  而且失败回退是"什么都不做"；
- 两者不冲突：最小 mod 拿到的**同一个观察结果**（OSD 地址 / 表面记录）正是全量移植里 `disp.c`+`hud.c` 的地基。

建议路径：**T109/T112 取数 → v1 画框 → L2 一行字 → 再决定要不要为全量移植继续攻 ram 区**。
