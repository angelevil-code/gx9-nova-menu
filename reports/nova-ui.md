# NOVA-GX9 · 用 NOVA 渲染器画真正的界面（T130 B 线）

> 生成：2026-12-06 · 角色：nova-ui
> 只读输入：`repo/developer/src/{gfx.c,gfx.h,plat.h,assets.c,assets.h,menu.c,menu.h,pages.c,hud.h,i18n.c}`、
> `repo/developer/gen/{mkassets.py,fontlib.py}`、`repo/developer/docs/DESIGN.md`、
> `reports/{docs-digest.md,nova-display-port.md,surface-hunt.md,plane-present.md,HANDOVER-2026-12-06.md}`、
> `_todo.json`（T137/T138）、`port/gx9/nova_min/*`（只读/复制，未改动）
> 写出（仅这几处）：`port/gx9/nova_ui/{ui.c,ui.h,ui_i18n.c,nvui.c,nvui.ld,build_ui.sh,check_ui.py,test_ui_unicorn.py,ui_oracle.py}`、
> 构建证据 `port/gx9/nova_ui/out/**`、`out/GX9LDR_NOVAUI.BIN`、本文件。
> **未改** `repo/`（`gfx.c`/`assets.c` sha256 进构建记录）、`port/gx9/nova_min/`、`_todo.json`、`CURRENT.md`、任何既有报告/产物。
> 标注：`[O]` 直接观测、`[D]` 机械推导、`[I]` 推断/假设。

---

## 0. 一页纸

| 问题 | 答复 |
|---|---|
| **文字画出来没有** | **画出来了**：`out/GX9LDR_NOVAUI.BIN` 在 unicorn 里跑真二进制，720×480 整帧与独立 oracle **逐像素 0 差异**（691,200 像素 = 两块缓冲各 345,600）`[O]` |
| **菜单画出来没有** | **画出来了**：一页 `Interface`（`pages.c:274` 的原结构）：顶栏 + **4 条目 + 1 条高亮** + 右侧预览卡 + 底部键位提示（§3 有 ASCII 示意与真帧 PNG）`[O]` |
| **最小闭包多大** | 新写 **2 个文件 16 个函数**（`ui.c` 276 行 14 函数 + `ui_i18n.c` 23 行 2 函数）；复用上游 `gfx.c`+`assets.c`（**原样编译**）；`menu.c`/`disp.c`/`hud.c` **不进**（§1）`[O]` |
| **字模从哪来** | **上游 `assets.c` 原样**：Barlow / Barlow Condensed（SIL OFL 1.1）+ Material Symbols（Apache-2.0），4-bit 抗锯齿 + 行内 RLE，advance/kerning 1/16 px（`gen/mkassets.py:1-20`、`gen/fontlib.py:1-6`）`[O]` |
| **产物** | `out/GX9LDR_NOVAUI.BIN` = **173,412 B**，sha256 `994ad197…`，`_end 0x00A5FB80`，入口 `0x00A13009`（Thumb）`[O]` |
| **体积预算** | 比 NVADRAW（6,292 B）**+167,120 B**；其中字模 blob 134,272 B（77 %）、字模表/结构 27,022 B；**上限 1 MiB 的 16.5 %**，余 875,164 B（§5）`[D]` |
| **验证** | **静态 81 项 + unicorn 113 项全过**（11 个场景，含 4 个 REFUSE 负控）`[O]` |
| **能不能上机** | 本轮只做离线。卡上放 `GX9LDR.BIN` 即可，**首次不需要 `NVADDR.TXT`**：默认用实测的 `0x09A2C800/0x09DB0800`（T137/T138），写前仍过 2048 采样校验；`OSD0=NONE/AUTO/0x…` 可覆盖（§6）`[D]` |
| **还差什么** | 相机不在线：双缓冲开机时刻的一致性、面板 864 可见、输入/时钟/多语言、HUD 所有权守卫、真机耗时——逐条见 §7 |

---

## 1. 最小闭包：只取"能画字 + 一页菜单"

| 文件 | 行数 | 进不进 | 为什么 |
|---|---:|---|---|
| `repo/developer/src/gfx.c` | 374 | **进（原样）** | 渲染器本体；0 固件地址、0 平台调用。本页用到 `g_fill/g_rrect/g_rframe/g_textb*_r_c_fit/g_text_w/g_icon/g_band_hash/g_present`（`gfx.c:13,45,108,109,157-226,228,361`）`[O]` |
| `repo/developer/src/assets.c` | 138（715 KB 源） | **进（原样）** | 上游生成的 14 套字模 + 图标；`--gc-sections` 只留本页 5 套（`F_XS/F_SM/F_ROW/F_MDB/F_LG`）+ `asset_blob`（134,272 B）+ `icons_M` `[O]` |
| `port/gx9/nova_ui/ui.c` | 276 | **新写** | 一页 `Interface`：`page/item` 数据（照 `pages.c:226-242`）+ 顶栏/行/预览卡/键位提示（照 `menu.c:895-983`、`ui.c:99-185`）`[O]` |
| `port/gx9/nova_ui/ui_i18n.c` | 23 | **新写** | `gfx.c` 只要两个符号：`tr()` 恒等、`i18n_glyph()` 返 0 = **i18n.c 没有语言文件时的行为**（`i18n.c:41,57`）。编真 `i18n.c` 会拖进 `feat.h/natmenu.h` 与固件字 `[D]` |
| `port/gx9/nova_ui/nvui.c` | 580 | **复制+改** | `nova_min/nvdraw.c` 的 band/present/dcache/地址校验框架原样保留，只把 `scene()` 换成 `ui_draw_page()`，日志改 `NUIVIEW` + 默认地址（§6）`[O]` |
| `port/gx9/nova_ui/plat_gx9.{h,c}` | 110/116 | **逐字节复制** | 已复核的 GX9 平台层；checker 比对 sha256 == `nova_min/` 版本 `[O]` |
| **`menu.c`** | 1420 | **不进** | 需要 `ui.c/can.c/feat.c/lutc.c/s9menu.c` + 40 余固件字；本页只复刻它的**页面绘制**（15 个函数里用到的 3 个）`[D]` |
| **`disp.c`/`hud.c`/`fw.c`** | 347/476/616 | **不进** | 接管/所有权/主循环；本版仍走"路 B 直接写扫描缓冲"，与 `nova-display-port.md §1.2/§4.2` 一致 `[D]` |
| **`i18n.c`/`pages.c`/`ui.c`(上游)** | — | **不进** | 只需要它们的数据与几何常量：`pages.c` 的页面表搬成静态数据、`menu.c` 的常量搬进 `ui.c`；把整块拉进来是 §5 里 M-Film 那个 +95.5 KB 的坑 `[D]` |

> 结论：**"画一页真界面"= 上游渲染器 + 上游字模 + 276 行页面代码**，没有新造 UI 框架、没有改上游。
> 体积代价几乎全是**字模数据**（161 KB / 167 KB），代码只多 ~6 KB（`ui.c` 1,800 + nvui 增量）`[D]`。

---

## 2. 字模与资源：来源、格式、证据

| 项 | 事实 | 证据 |
|---|---|---|
| 字体 | **Barlow / Barlow Condensed（SIL OFL 1.1，可随包分发）**；Barlow 缺的箭头/勾用 Noto Sans / Noto Sans Symbols 2 补 | `gen/mkassets.py:1-8`；`gen/fonts/` 里有 6 个 ttf（Medium/SemiBold/Bold/ExtraBold…）`[O]` |
| 字号刻度 | xs13 sm16 md20 mdb20 lg27 row24 xl50；`F_SMALL/F_BODY/F_BOLD/F_TITLE` = sm/md/mdb/lg | `mkassets.py:9-14`、`DESIGN.md:8-9` `[O]` |
| 编码 | **4-bit 抗锯齿 + 行内 RLE**：`0x00-0x7F` = `(n-1)<<4 | v`（1..8 个非零 v）；`0x80|(n-1)` = 1..128 个 0；advance/kerning 单位 **1/16 px** | `mkassets.py:2-5`、`fontlib.py:1-3`、解码器 `gfx.c:141-156` `[O]` |
| 本页用到的 5 套 | `F_XS`(139 字形/16px)、`F_SM`(139/20)、`F_ROW`(121/29)、`F_MDB`(139/24)、`F_LG`(139/33)；`asset_blob` 134,272 B；`icons_M` 83 个图标 | 从 `assets.c` 解析 + ELF 符号尺寸；checker 断言 `asset_blob` 恰好 134,272 B `[O]` |
| 中日文 | **没有**：字体只含拉丁/西里尔/希腊；中文/日文需另建 glyph pack（`docs-digest.md §3.2 B2`），本轮不做 | `mkassets.py:8`、`i18n.c:24-33` `[O]` |
| 本页没有字符落在字库外 | 全 ASCII；`i18n_glyph()` 一次都没被用到（没有 `?` 回退） | unicorn 帧逐像素 == oracle（oracle 用同一 cmap 解码）`[O]` |

字模没有从固件里 dump 任何东西：**NOVA 自带生成器把 TTF 烘成 C 数组**，我们直接编 `assets.c`。
所以"资源从哪来"的答案是"上游源码里，不是相机里" `[O]`。

---

## 3. 菜单画了什么

`page`/`item` 用 `menu.h:6-15` 的原结构，数据一条一条照 `pages.c`：

```
page PG = {"Interface", IC_MONITOR, it_iface, 4, 0, 0}      // pages.c:274
item[0] Language           IT_CHOICE &v_lang  LANGS[20]  cur=1  help="Auto follows the camera's language…"   // pages.c:227
item[1] Menu style         IT_CHOICE &v_style MSTYLE[2]  cur=0  help="Lumix S9: a short MENU press…"          // pages.c:229
item[2] S9 menu guide line IT_CHOICE &v_guide ONOFF2[2]  cur=1  help="Soft keys at the bottom…"               // pages.c:230
item[3] Accent colour      IT_CHOICE &v_accent THEMES[4] cur=0                                              // pages.c:233
```

真帧（unicorn 实际写进 `0x09A2C800` 的那一帧，`port/gx9/nova_ui/out/ui/page-unicorn.png`）：

```
┌──────────────────────────────────────────────────────────────┐
│ NOVA │ Interface                                   21:07     │ 0..63   顶栏 ui.c:138
├──────────────────────────────────┬───────────────────────────┤
│▌ Language              English  ›│          [IC_APPS]        │ 86      高亮行 0（ui.c:118：
│  Menu style               NOVA   ›│           English         │ 172        rrect + 3px 琥珀条）
│  S9 menu guide line         ON   ›│        Auto (camera)      │ 258
│  Accent colour    Lumix yellow   ›│           English         │ 344     当前项 amber
│                                  │           Italian         │
│                                  │           German          │
│                                  │           French          │
│                                  │  Auto follows the camera's│ 350..  help 2 行，超长省略号
│                                  │  language. Translations c…│
│                                  │         L A N G U A G E   │ 424   caption（g_upper+字距）
├──────────────────────────────────┴───────────────────────────┤
│ <> Select   ^v Change   SET Set   Fn2 Back   DISP Peek       │ 444    ui.c:99-110
└──────────────────────────────────────────────────────────────┘
  x=12..480 列表（ROW_H 86）            x=492..708 预览卡（216×352）
```

几何/颜色都从上游常量来，不是眼调：`P_X 12 / P_W 468 / LIST_Y 86 / ROW_H 86 / PV_* 492,86,216,352`
（`menu.c:28-40`）；主题 11 个 token（`menu.c:17-18`）；行基线 `cy+8`、值右对齐 `rx=P_X+P_W-18`、
预览卡图标 `PV_Y+44`、值 `PV_Y+112`、候选 5 行 `PV_Y+146` 每行 22、help 由 `ui.c:161-179` 折行、
caption `PV_Y+PV_H-14`（`menu.c:895-948`、`ui.c:180-185`）。
**只画 NOVA 的 720 宽栅格，右侧 720..863 留给固件**（`nova-display-port.md §3.3`）`[D]`。

每帧工作量（oracle 计数）：30 次文本调用 / **221 个字形实例** / 347,028 个不透明填充像素 + 14,647 个混合像素 `[O]`。

---

## 4. 构建与验证（一条命令）

```bash
sh port/gx9/nova_ui/build_ui.sh        # 编译 → 链接 → GXLD → 静态 81 → unicorn 113 → 交付
```

| 组 | 断言 | 数 |
|---|---|---:|
| 静态 `check_ui.py` | 卡片 ABI(8)、可加载(5)、上游渲染器符号(18)、上游字模/表/blob(13)、UI 层被 `scene()` 调到(6)、页面字符串在镜像里(22 串/1 项)、地址策略(17)、PAYLOAD-RULES 9 Thumb(3)、红线(4)、卡片契约(2)、上游源码 sha256/平台层复制(4) | **81** |
| `test_ui_unicorn.py` | 11 场景；每场景整块 18 MiB 窗口逐字节比对 | **113** |

场景与判据：

| # | 场景 | 断言要点 |
|---|---|---|
| S1 | **默认**（无 `NVADDR.TXT`，只给 `HOLD=0`） | `PRESENT`；`osd0=0x09A2C800 osd1=0x09DB0800 stride=5120`；**两块缓冲 720×480 每像素 == oracle**（691,200 px）；padding 列/≥480 行/守卫区未动；10 个 band 哈希 == oracle |
| S2 | `OSD0=NONE` | `RENDERONLY`、`wrote=0`、帧缓冲窗口逐字节不变 |
| S3/S4/S5/S6 | 全零缓冲 / 低于 RAM 窗口 / 未对齐 / 两缓冲画面不同 | `REFUSE why=4/2/1/5`，**零写入**（负控） |
| S7 | `PROBE=1` | 只读：9 个站点×2 字 + 平面表 6 字段 == 种入值，零写入 |
| S8/S9 | `OSD0=AUTO` 经平面表（`sel=6` / `sel=7`） | PRESENT 且像素对 / `why=6` 零写入 |
| S10 | `OSD0=AUTO` 经屏幕记录（`idx=1`） | 前= A、背= B 都写，两块都 == oracle |
| S11 | 显式 `OSD0=0x09000000` | 只写这一块；默认对不被动（`osd1=0`） |

oracle（`ui_oracle.py`，与 payload **不共享代码**）：直接从 `assets.c` 解析字形表/cmap/kerning/blob，
把 `gfx.c` 用到的 6 个原语（fill/rrect/rframe/text*/icon/upper）按整数逐位重写，再按 `ui.c` 的布局重画整页。
实测数字（同时钉进日志）：

```
band h0..h9 = 098109D4 84482AEA D3725B82 CB641D9B FCFC4CE2 39E92E83 A364F314 F0059A64 C272860A 9AF5DCA8
ui=Interface rows=4 sel=0 tw=2572     ← tw = 28 个字符串的 g_text_w 之和（字模 advance+kerning 的独立校验）
verdict=PRESENT osd0=0x09A2C800 osd1=0x09DB0800 stride=5120 passes=1 wrote=1
```

`tw` 是"逐字形"维度的独立断言：C 侧 `g_text_w` 与 Python 从源码解码算出的 28 个字符串宽度和同为 **2572**；
整帧 0 差异则意味着 221 个字形实例的**每一个覆盖像素**都与解码结果一致 `[O]`。

---

## 5. 体积预算（B 线红线）

| 项 | 数 | 证据 |
|---|---:|---|
| 本产物 | **173,412 B**（text 172,456 / data 956 / bss 139,897） | `out/ui/build-info.txt` `[O]` |
| 对比 NVADRAW | 6,292 → **+167,120 B** | HANDOVER §七 的 6,292 B `[O]` |
| `_end` 相对基址 | **314,240 B**（`0x00A5FB80-0x00A13000`）；NVADRAW 是 146,132 B，**+168,108 B**，其中 bss 139,897 B（band buffer 138,240 + 日志/静态） | `build-info.txt`、`nova-display-port.md §5.2` `[D]` |
| 其中字模 blob | 134,272 B（**77.4 %**） | `asset_blob` 符号尺寸 `[O]` |
| 其中字模表+结构 | 27,022 B（15.6 %，5 套 glyph/kern/comp/cmark + `icons_M` + item 表） | 符号尺寸求和 `[D]` |
| 其中代码 | gfx.c 4,348 + nvui.c 4,078 + ui.c 1,800 + plat 156 ≈ **10.4 KB** | 同上 `[D]` |
| 载荷上限 | 1 MiB（`PAYLOAD-RULES.md` 7）→ 用 **16.5 %**，余 **875,164 B** | `[D]` |
| 槽位 | `_end 0x00A5FB80` ≤ 0xB33000，余 0x0D3480 = **865,408 B** | memplan `[D]` |

> 参照上游教训（`DESIGN.md:64-66`）：M-Film 全量 UI 是 **+95.5 KB 代码 / +158 KB BSS**，payload 版直接链接失败。
> 本页只多 **~6 KB 代码**（不含字模），字模是一次性 134 KB 的固定成本——再换页/加页几乎不涨体积。
> 真机耗时本轮无法测（无相机）；上游同渲染器在同代机的量级是"每帧 25 ms、片架 35-43 ms"（`DESIGN.md:67-78`）`[I]`。

---

## 6. 真机上应看到什么

卡根：`a:\GX9LDR.BIN` = `out/GX9LDR_NOVAUI.BIN`；**首次不需要** `a:\NVADDR.TXT`（默认真机实测的 `0x09A2C800/0x09DB0800`）。

| 时刻 | 现象 | 判据 |
|---|---|---|
| 载荷跑起来 ~3 s 后（`SETTLE=3000`） | 屏幕**左 720×480** 出现 §3 的 `Interface` 页：深灰底、`NOVA │ Interface` + 时钟、4 行、第一行灰底+3 px 琥珀高亮条、右侧预览卡（图标/English/候选/省略号 help/LANGUAGE）、底部键位条 | 卡上 `a:\NUIVIEW.LOG`：`verdict=PRESENT`、`osd0=0x09A2C800 osd1=0x09DB0800`、`ui=Interface rows=4 sel=0 tw=2572`、10 个 `hN=` 与 §4 一致 |
| 之后 ≤4 s（`HOLD=4000`） | 页面持续重画；固件自己的 UI 会盖回来 → **闪**（路 B 的已知现象，`nova-display-port.md §6.3`）`[I]` | `passes>1` |
| `HOLD` 结束 | 载荷返回 loader；断电即恢复，**没写 flash/EEPROM** | — |

失败面（都 fail-closed，零写入）：`why=0x5` = 两块缓冲此刻不是同一画面（开机翻转期）→ 用 `OSD0=AUTO`（只写记录里的前缓冲）重试；
`why=0x4` = 地址上不像像素 → 换地址；`why=0x6` = 记录/平面表不自洽。
`OSD0=NONE` 是零写入的"只渲染"通道（产 10 个 band 哈希，可用作真机自检）。

> **口径变化（必须记）**：`nova-display-port.md §197` 说这两个地址"未上机确认"，那句话**已过期**（成文早于真机跑图）。
> 现按 lead 裁定 + 台账 **T137/T138（done）+ `HANDOVER-2026-12-06.md §二`** 把它们当**实测常量**：
> `T137` 载荷写 `0x09DB0800/0x09A2C800` 用户目视见到品红/白棋盘；`T138` 同一对地址跑出 NOVA 帧。
> 它们不是"猜的地址"：**写前仍过 2048 点像素性校验 + 范围/对齐，任一不过就 REFUSE 一个字节都不写** `[O]`。

---

## 7. 还差什么（逐条，含"怎么才能拿到"）

| # | 差的东西 | 影响 | 怎么拿到 |
|---|---|---|---|
| 1 | **双缓冲在开机时刻是否同一画面**（`why=0x5` 的唯一来源） | 决定默认双写会不会被拒 | 真机 `PROBE=1` + 落一次两块缓冲的采样差；或改成"失败后退回 `OSD0=AUTO` 只写前缓冲"（下一版）`[I]` |
| 2 | **面板实测几何**（864×480 可见 / 源面 1280×720×4 / stride 5120） | 右侧 144 px 我们没画；若真面板是 720 可见则无影响 | 真机拍照 + 已有的 `surface-hunt.md §1` 三方互证（本轮未上机）`[D]` |
| 3 | **按键/触摸** | 页面是静态的，不能选行 | 需要 `p_key_inject`/触摸记录（`plat_gx9.h` 里都标 NOT PORTED）；先跑通 `native.c` 的 UI 任务站点 |
| 4 | **时钟** | 顶栏写死 `21:07` | `p_state_text(5)`（`ui.c:69`）未移植，属 `gx80_state.h` 的 26 个未解字 |
| 5 | **多语言/CJK** | 只能英文 | `NOVALANG.BIN` 块格式 + 自建 glyph pack（`docs-digest.md §3.2 B2`、`i18n.c:24-33`） |
| 6 | **HUD 所有权守卫** | 现在整页不透明、全屏接管，不触发；**一旦要在 live view 上叠加/Peek 就必须加** | `hud.h:15-22`：每个元素写前核对"要么全透明、要么仍是上次的 32-bit 哈希"，否则让位；`docs-digest.md §5 A5`。本版**只记录不强制**（没有透明元素，无需守卫） |
| 7 | **真机耗时** | 每帧预算未实测 | 需要相机；本轮只给工作量计数（347,028 填充像素 + 14,647 混合像素/帧）`[O]` |
| 8 | **`SCR_LCD`/记录字段的 map 状态** | 只在 `OSD0=AUTO` 用；默认路径不依赖 | 仍是 `REFUSE` 候选（`surface-hunt.md`），真机 `AUTO` 跑通即转正 |

---

## 8. 本轮发现 / 口径说明

1. **`check_min.RE_INSN` 有一个解析歧义**（不在我的写域，未改）：反汇编行 `add r1, pc` 里 `add` 全是十六进制字符，
   旧的字节列正则会把 `add` 当字节、把 `r1,` 当助记符 → 漏掉 `add rX,pc` 和它前面的 `ldr [pc]` 常量。
   本 checker 改用"字节列以 TAB 结束"的正则，并跳过 **PIC GOT 偏移**（`ldr [pc,#k]; add rX,pc`，171 处），
   否则 `0x29744` 这类 GOT 偏移会撞上 GX80 地址表里的同名小数字。`nova_min/check_nvdraw.py` 可能有同类漏检（假阴性，不是假阳性）`[O]`。
2. **"二进制里不烘死帧缓冲地址"的口径改成更严的一条**：不是"一个都没有"，而是
   "**只允许实测的 `0x09A2C800/0x09DB0800`**，其余 RAM 窗口里的物化指针只能是 SDK 入口/9 个只读站点/平面表/屏幕记录读地址"——
   checker 逐条枚举并断言（`0x09DB0800` 是 `base + 0x384000` 的 add-immediate，编译器折叠过，所以两种形式都接受）`[O]`。
3. **`0x70`**：全文件有 68 个等于 `0x70` 的**数据字**，全在字模/字符串数据里；checker 证明**没有一个在可执行函数里**、
   **没有一个被物化成常量**。把"0x70 永不出现"理解成"0x70 永不作为命令/地址出现"才成立 `[O]`。
4. **`disp.c` 仍然没进**（与 `nova-display-port.md §4.2` 一致）：本版继续用路 B；页面稳定（不闪）要靠 A 线的交换抑制，
   与本版正交，装好后本页可以只写前缓冲 `OSD0=AUTO`。
5. 未改 `repo/`：`gfx.c` sha256 `2456996…`（与 `nova-display-port.md §5.2` 记录一致）、`assets.c` sha256 `71a41f4…`，
   两条都写进 `build-info.txt` 并由 checker 复核 `[O]`。

---

## 9. 复现与证据索引

```bash
cd nova-gx9
sh port/gx9/nova_ui/build_ui.sh                                  # 编译 → 静态 81 → unicorn 113 → 交付
python port/gx9/nova_ui/check_ui.py --elf port/gx9/nova_ui/out/ui/nvui.elf --bin port/gx9/nova_ui/out/ui/nvui.bin --disasm port/gx9/nova_ui/out/ui/nvui.disasm.txt
python port/gx9/nova_ui/test_ui_unicorn.py --bin out/GX9LDR_NOVAUI.BIN
```

| 结论 | 出处 |
|---|---|
| 页面模型、条目类型/字段 | `repo/developer/src/menu.h:6-15`；`pages.c:226-242,269-277` |
| 主题色、布局常量、行/预览绘制 | `menu.c:17-18,28-40,895-948,979-983`；`ui.c:99-118,161-185` |
| 渲染器与 OSD 字格式 | `gfx.c:13,17,45,108,109,141-226,228,233,361-374` |
| 字模格式/字体许可/字号刻度 | `gen/mkassets.py:1-20`；`gen/fontlib.py:1-6`；`DESIGN.md:8-9` |
| 体积/耗时教训 | `DESIGN.md:63-78`；`docs-digest.md §3.3`（145-151 行） |
| 所有权守卫 | `hud.h:15-22`；`docs-digest.md §5 A5`（230-233 行） |
| 实测帧缓冲地址 | `_todo.json` T137/T138（done）；`HANDOVER-2026-12-06.md §二` |
| 路 B / 接管 / 候选地址口径 | `reports/nova-display-port.md §1.2-§4.4`；`reports/surface-hunt.md §1-2` |
| 本产物数字 | `port/gx9/nova_ui/out/ui/build-info.txt`（173,412 B / sha256 / `_end`） |
| 真帧（unicorn 实际写进缓冲的像素） | `port/gx9/nova_ui/out/ui/page-unicorn.png` |
| 载荷铁律（unicorn 先行 / 只写 RAM / Thumb 位 / 日志语义） | `port/gx9/PAYLOAD-RULES.md` 1/4/8/9 |
