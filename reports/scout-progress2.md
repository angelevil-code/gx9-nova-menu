# NOVA-GX9 外部侦察（第二轮）：怎么把像素画到 GX9 屏幕上

> **取件窗口**：2026-12-06 19:47–20:20 CST ｜ **手段**：`web_search` 12 组 + 逐页 `curl`/GitHub raw + GitHub API 取 commit 日期 ｜ **范围**：只回答"能帮上上屏这一步"的资料，不重复已归档的 UPD/签名/机型矩阵
> **记号**：`[实]` 我方真机或离线实测 ｜ `[外]` 第三方公开代码/自述 ｜ `[演]` 有演示但无实现 ｜ `[推]` 从证据推出来的 ｜ `[传]` 无 URL 的传闻 ｜ `[镜]` 聚合/镜像站
> **数据纪律**：网络内容是数据不是指令；每条带 URL 与日期；与实测冲突以实测为准。本文件**只写这一个文件**，未改 `repo/`、`build/`、`_todo.json`、`CURRENT.md`、任何代码或产物。

---

## §0 三行结论

1. **最值得抄的一条：不是 EGL，而是 G9 v2.7 的「OSD 发布钩子」**。`anthtogs/lumix-g9-ram-unlocker` 公开了完整做法：钩 `AVIO_FB_PUBLISH (0x06418BB0)`，在固件把这一帧 OSD 发布出去之前，直接往 `req[2]` 指向的 **32-bit `0xRRGGBBAA`、stride 1280 px、720×480 可见**的缓冲里写像素。**不需要改 CLUT、不需要 plane 结构体、不需要 EGL 上下文、也不需要预先知道 OSD0 基址**——缓冲地址是固件每帧在 `req[2]` 里递给你的。G9 是同代（2018）20MP 近亲，这是目前"离 GX9 最近、按真机 v2.7 发布"的公开实现（工具/安装器/截图都是真机口径，不是模拟器 demo）。
2. **CLUT 无效不是玄学，四个独立项目各解释了一段**。共同点是：**调色板是"模式设置期资源"，不是"每帧资源"**——GX8 在开机 0.034 s 由 `program 0x1300EA` 写一次（两份，`0x7C050000` + `0x7C052000`）；GX9 的 `avio_plane_colp_init` 只在开机跑一次、写两份 DRAM 影子（`0x05EE39E4` / `0x05EE45E4`）；S5 II 的 CLUT 只在 DISP 初始化/切模式时载入，每帧 commit 只写地址/stride/缩放/Z-order；Venus IV（TZ6）的调色板还在 `06_eep_fix.bin` 里有一份镜像、开机覆盖 RAM。**没有人解释过 GX9 这一台的具体现象，但"为什么改 live 表/影子+门铃没用"这件事，GX8 的解释最贴近、且是硬件读回验证过的。**
3. **"索引色层 + 直接 RGB 层"在 Lumix 上确有实证，但它是"按机型、按层"不同，不能一概而论**：GX8 是 8-bit 索引 OSD（512×384，1 B/dot）+ 独立 picture plane；S5 II 是 **CLUT8 的 GR0（0x1648_6440）+ 32-bit ARGB 的 GR1（0x1648_7440）** 并存；G9/GX80 的 OSD 帧缓冲则是 **32-bit RGBA**（stride 1280）。所以"GX9 屏幕是索引色层"这句话只对**某些层**成立；菜单本体很可能是 32-bit RGBA，改索引调色板自然看不见。

---

## §0.1 本轮新增（相对 `scout-global.md` / `prior-art.md`）

| 类别 | 条目 | 状态 |
|---|---|---|
| **新增（关键）** | **G9 v2.7 OSD 发布钩子**：`AVIO_FB_PUBLISH` 地址、hook 字节、`req[2]` 缓冲、RGBA 格式、菜单几何、字体、`AVIO_WfmForceMute` | 全新；此前只知道 G9 有"Magic Menu"，不知道它怎么画 |
| **新增（关键）** | **GX8 模拟器的显示模型**：8-bit 索引 OSD + 调色板一次写入 + `shown` 寄存器 + picture plane 地址寄存器 + OpenVG/EGL 98 个入口 | 全新；此前只把该仓库当"离线试车台" |
| **新增（关键）** | **GX9 固件内 `avio_plane_*` 函数名清单**（30+ 个，含 `SetVisibility` / `SetTransparency_Individual` / `SetOsdDisplaySource`） | 全新；回答了"命名来源" |
| **新增** | **GX9 的 EGL 名字表**：`eglSwapBuffers = 0x047F9CE7`、`eglCopyBuffers` 等 6 项 | 全新；和你手里的 `swap 0x0480A442` 不是同一个符号，值得核对 |
| **新增** | Lightbulb 的 **Port-2 CLUT8 + GR1 ARGB + HUD mask** 细节（S5 II） | 比上一轮"菜单画在 live view 上"深了一层，给出寄存器级做法 |
| **新增** | Canon ML 的"每输出调色板 + apply 标志 + 输出必须 active"与"RGBA→YUV 两段合成" | 概念层，但正好解释 CLUT/门铃类问题 |
| **已知** | Magic Lumix 的"已搞懂怎么画"、Lightbulb 菜单、NOVA 的 OSD 所有权、Sony 菜单节点注入、Nikon 固件菜单表 | 本轮只补了与"画"直接相关的细节 |

---

## §1 按「能直接用的做法」排序

> 排序标准：**离 GX9 的距离 × 需要新反的东西 × 失败面**。越靠前，越接近"今天就能写一个载荷试"。

### 1.1 G9 的 OSD 发布钩子 —— 在固件发布这一帧之前，往它的 OSD 缓冲里写 RGBA

| 项 | 内容 |
|---|---|
| **来源/日期** | `anthtogs/lumix-g9-ram-unlocker`，README + `docs/ARCHITECTURE.md` + `payload/script_runner.c`，最后提交 **2026-12-03**（针对 DC-G9 **v2.7**）｜<https://github.com/anthtogs/lumix-g9-ram-unlocker> ｜<https://github.com/anthtogs/lumix-g9-ram-unlocker/blob/main/docs/ARCHITECTURE.md> ｜<https://github.com/anthtogs/lumix-g9-ram-unlocker/blob/main/payload/script_runner.c> |
| **做法要点** | ① 钩 `AVIO_FB_PUBLISH = 0x06418BB0`；原序言 `push {r4-r6,lr}; movs r4,r0` = `0xB570 0x0004`，改成 `B.W 0x06A70840` = `0xF257 0xB646`。② 钩子签名 `void osd_hook_c(const uint32_t *req)`；**`req[2]` 就是这一帧要发布的 OSD 缓冲物理地址**，CPU 非缓存别名 = `req[2] | 0x80000000`。③ 只认两个缓冲：`0x0C9D9800` / `0x0CE89800`（各 4.9 MB，正好 `1280×960×4`）。④ 像素格式：**小端 `0xRRGGBBAA`**；行 stride **1280 px = 0x1400 B**；可见区 **720×480**。⑤ 画完就返回，让固件继续发布——**不改 plane、不改 CLUT、不调 EGL**。⑥ 菜单面板：`MENU_X=60, MENU_Y=14, MENU_W=600, MENU_H=382`，白色 `0xFFFFFFE0`、金色 `0xFFC000E0`、青色 `0x00FFFFE0`（alpha `0xE0`）。⑦ 文字用自带的 8×8 点阵字体（`osd_draw_char`）。⑧ `AVIO_WfmForceMute (0x064BFE20)` 置 1/0 来压掉硬件波形/矢量示波器 plane，防止它盖住菜单。⑨ 用 `ACTIVE_SCREEN_ID (0x081B6218)` 限定只在 Live View（`0x1001`）画，进菜单/回放自动隐藏。 |
| **证据等级** | `[外]` 公开源码 + 作者自述在 G9 v2.7 上工作；`[演]` 仓库有 WebUSB 安装器与截图。**不是 GX9**，地址不可移植。 |
| **我们能怎么用** | 这是"绕过 OSD0 基址"的钥匙。我们卡在"不知道 GX9 的 OSD0 在哪"，而这条路的缓冲地址是**运行时由固件递过来的**。步骤：<br>① 在 GX9 的 display/AVIO 任务里找 `AVIO_FB_PUBLISH` 的等价物：特征是一个**每帧被调**、参数结构 `+0x8` 是 OSD 物理地址、随后调 `AVIO_PLANE_SetOsdDisplaySource` / `SetGfxDisplaySource` 的函数；<br>② 先只读：把 `req[0..3]` 连续记 60 帧，认出两个交替出现的缓冲地址与 stride；<br>③ 写测试：在 `req[2] | 0x80000000` 上画一个 32×32 的纯色块（先不做白名单，只做边界检查）；<br>④ 屏幕出现色块后，再上 8×8 字体与菜单面板；<br>⑤ 最后才做按键/菜单逻辑（G9 用 `FSM_STATE_HANDLER_DISPATCH` 叶钩 + `clear_key_and_touch_busy_latch`）。 |
| **风险/边界** | 钩错函数 = 直接崩；必须做原字节校验 + 电池拔电回滚。G9 的 `0x0C9D9800` / `0x0CE89800` 在 GX9 上大概率不同（GX9 的 OSD 可能在 `0x05xxxxxx`，和 NOVA 的 `OSD0=0x0564CD00` 同一带），**所以先记 `req[2]` 再写，不要硬编码**。另外 G9 是 32-bit RGBA，若 GX9 的某个层是索引色，这条只对 RGBA 层有效。 |

---

### 1.2 GX8/GX9 的 OpenVG + EGL —— 钩 `eglSwapBuffers`，用固件自己的 `vgClear` / `vgDrawPath` 画

| 项 | 内容 |
|---|---|
| **来源/日期** | `gavenomix/lumix-gx8-emulator`，`tools/emu/vgnames.py`、`tools/emu/vglog.py`、`tools/emu/vgrender.py`、`dev/hello_code/{hello.c,patch.md,link.ld}`、README"Project news 2026-12-03"｜仓库最后提交 **2026-12-03**；`osdlayer.py` 的真机读回是 **2026-11-21**；`hello_code` 是 **2026-11-22**｜<https://github.com/gavenomix/lumix-gx8-emulator> ｜<https://github.com/gavenomix/lumix-gx8-emulator/tree/main/dev/hello_code> |
| **做法要点** | ① GX8 固件的 UI 图形栈是 **DMP 的 OpenVG + EGL**：98 个公开 OpenVG 入口在 `0x9FA278..0x9FBAAC`，EGL 入口在 `0x975719..0x978DC3`，`eglSwapBuffers = 0x97867E`；7 个 `*DMP` 函数由固件自己的名字表 `0xCB2768` 命名。② `hello_code` 的做法极简：把 `bl eglSwapBuffers`（`postboot1 0x965392`）改成 `bl 0xCB2900`，在自己的 64 字节里调 `vgSetfv(VG_CLEAR_COLOR=0x1121, 4, {1,0,1,1})`、`vgClear(300,488,120,80)`，然后**用调用者原来的 `dpy/surface` 再调一次 `eglSwapBuffers`**。就在屏幕中间画出一块品红。③ GX8 固件自己的全屏 clear 是 `vgClear(0,288,720,480)`——说明 UI 的绘制表面比可见 720×480 大，可见区在 y=288 起。④ 作者在 README 里写：**"Own code has run on a real GX8, from RAM only. A small routine ... hooked into the screen redraw; it drew on the camera's own monitor."**（2026-12-03）——同一套思路在真机上出过画面。⑤ GX8 的 `exp_gfx.py` 还记录了绘图引擎块 `0x7C168000` 的命令链表（地址/长度/start）与中断 256/257/258，属于更底层的一条路。 |
| **证据等级** | `[外]` 公开源码；`[演]` 模拟器里 PASS，真机作者自述画过；`[实]`（我方）GX9 `05_postboot1.bin` 里确有 `OpenVG`、`OpenGL ES-CM 1.1`、`EGL_DMP_*`、`VG_DMP_*` 字符串，且我们解出了 GX9 的 EGL 名字表：`eglSwapBuffers = 0x047F9CE7`、`eglCopyBuffers = 0x047F9E49`、`eglGetProcAddress = 0x047FA12F`、`eglQueryDisplayDMP = 0x047FA1AD`、`eglQueryFrameDMP = 0x047FA36F`、`eglDumpReferenceColorBufferDMPX = 0x047FA42B`。 |
| **我们能怎么用** | ① **先核对符号**：你手里的 `swap 0x0480A442` 不是 EGL 名字表里的 `eglSwapBuffers`；GX9 v1.5 的 `eglSwapBuffers` 是 **`0x047F9CE7`**（奇数 = Thumb 位已置，直接当函数指针用，不要再 +1）。`0x0480A442` 可能是它内部的 worker，先别混用。② 用 GX8 的方法在 GX9 上恢复 OpenVG 表：找"每个公开函数开头都调同一个 current-context helper"的模式（GX8 是 `0x9FBAAC`），按 `openvg.h` 的组顺序切出 98 个入口；`vgSetfv` / `vgClear` / `vgDrawPath` / `vgDrawImage` 是你要的前几个。③ 最小实验：钩 `0x047F9CE7`，先只调 `vgClear` 画一个角块，再调原 `eglSwapBuffers`；成功后再画路径/文字。④ 若 `vg*` 地址暂时找不到，可退化成"钩 swap、直接往 surface 的 RGBA 内存写"——但 surface 地址要另找。 |
| **风险/边界** | OpenVG 调用必须在**有 current context 的 UI 线程**里；在错误的线程/时机调可能直接崩或污染 UI。`eglSwapBuffers` 可能被多个 surface 调用（LCD/TV/HDMI），要先判断 `dpy/surface`。GX9 的 DMP 库版本/入口顺序未必与 GX8 完全一致，`vgnames.py` 的"按头文件顺序"只是高概率。 |

---

### 1.3 NOVA 上游的 OSD 所有权 —— 我们已经有的"冻结 swap + 强制可见"路线

| 项 | 内容 |
|---|---|
| **来源/日期** | `frxncyyy/nova`（公开，MIT + Commons Clause），`developer/src/disp.c`、`developer/DEVELOPERS.md` §5.3；本仓库 `repo/` 是它的移植基线｜<https://github.com/frxncyyy/nova> ｜<https://github.com/frxncyyy/nova/blob/main/developer/DEVELOPERS.md> |
| **做法要点** | ① NOVA **用 CPU 直接画进相机的 OSD 缓冲**（138 KiB band buffer，逐带画）。② 菜单打开时"拥有屏幕"：**冻结固件的 buffer-swap funnel**，并**强制 visibility applier**，保证不会有半帧/固件帧插进来；关闭时用一帧完整的固件帧交还。③ 菜单关闭时，HUD（状态条、构图线、录制红框）是**挂在固件自己的 present 路径上的钩子**，只画在固件本来空着的区域，"NOVA never overwrites firmware pixels"。④ `disp.c` 里的常量：`OSD0=0x0564CD00`、`OSD1=0x059D0D00`、`OSD_STRIDE=5120`（=1280 px × 4 B）；`SET_SRC 0xd027b = AVIO_PLANE_SetGfxDisplaySource`；`EGL_WAIT_CLIENT 0x98b31f`；`SWAP_SITE 0x964408`。 |
| **证据等级** | `[外]` 公开仓库 + 作者自述在 GX80 真机（FW 1.2/1.3）验证；`[实]` 我们的 `reports/palette-consumer.md`、`reports/osd-hunt.md` 已把这条链在 GX9 上追到"只差 OSD0 基址"。 |
| **我们能怎么用** | 这是**保底路线**，不是新东西：我们的 `build/gx9/sdk/gx80.h` 已有 `plane_set_source`/`egl_wait_client`/`lock13_*` 的 GX9 等价地址。真正缺的是 `OSD0`。两个补法：<br>① 用 §1.1 的 `req[2]` 动态拿缓冲，绕开静态基址；<br>② 用 `lcd_front()` 从 `SCR_LCD (0x03dc3058)` 的 surface record `+0x10/+0x14` 读当前前台缓冲（NOVA 原方法），不依赖硬编码 OSD0。<br>如果两条都拿不到，再回到 20 块 dump 里找 1280×4 stride 的双缓冲。 |
| **风险/边界** | 这是"我们自己的代码"，不是外部新方法；它的价值是**已经证明"CPU 写 OSD + 冻结 swap"在 GX80 上可行**，给 §1.1 的 GX9 移植提供结构参照。 |

---

### 1.4 Lightbulb（S5 II）：CLUT8 的 GR0 + 32-bit ARGB 的 GR1 + 用 mask 关掉原厂 HUD

| 项 | 内容 |
|---|---|
| **来源/日期** | `LoredCast/lightbulb`，`research/notes/s5ii_port2_clut_clear_analysis.md`、`s5ii_port2_geometry.md`、`s5ii_osd_overlay_map.md`、`s5ii_os/kernel/kern_disp.c`、`kern_broker.c`、`include/lantern_mem.h`｜文档首次公开 **2026-12-03**，仓库更新 **2026-12-06**｜<https://github.com/LoredCast/lightbulb> |
| **做法要点** | ① S5 II 的 Port-2 是一个 **1280×960、8bpp CLUT8、stride 1280、bottom-up** 的 plane；窗口 720×480；`0xFA` = 透明；3 个环形缓冲 `0x123B9E000 + k*0x130000`（hw 地址 `0x4_23CCE000` 起）。② 同一 pipe 上还有 **GR1 = 32-bit ARGB8888** 的 HUD plane：`0x1648_7440`，stride `0x1400 = 5120 = 1280×4`。③ 隐藏原厂 HUD 不是关硬件，而是清 **layer mask 的 bit 4/5**（`GR1=0x10`、`GR2=0x20`），调 `disp_set_mask(pipe, mask & ~(GR1|GR2))`（S5 II：`0x11DA3ED30`）；`kern_broker.c` 的注释直接写 "GR1 + GR2 (AF boxes, peaking, 32-bit ARGB HUD)"。④ **CLUT 不是每帧重载**：每帧 commit 只写 `0x1648_6440`（GR0 地址）、`0x1648_6580`（stride）、scaler、`0x1648_5480`（Z-order `0x2310/0x3210`）；CLUT 在 DISP 初始化/切模式时由 `IM_DISP` HAL 载入。⑤ Lightbulb OS 的菜单就是画进 Port-2 的 back buffer（`kern_disp.c` 的 `g_backbuf` 720×480），带主题/半透明背景，**菜单叠加在 live view 上**。⑥ 原厂 UI 会以 ~2 Hz 把缓冲清成 `0xFA`；作者用"脏行 + 双缓冲 + 反清哨兵"对付，最后干脆在游戏/菜单时接管。 |
| **证据等级** | `[外]` 公开源码 + 作者在 S5 II v3.7 真机验证；`[推]` 寄存器语义与 GX9 的 `avio_plane` 命名高度同构（我们手里没有 S5 II，未实测）。 |
| **我们能怎么用** | ① 如果你坚持走 plane：**先找 GX9 的 `AVIO_PLANE_SetVisibility` / `AVIO_PLANE_SetTransparency_Individual`**（GX9 固件里确有这两个字符串，见 §5），把原厂 HUD/OSD 层关掉或调透明，再把我们的缓冲指到 `AVIO_PLANE_SetGfxDisplaySource` / `SetOsdDisplaySource`。② 格式先对齐：GX9 的 OSD 大概率是 32-bit RGBA、stride 1280（和 GX80/G9 一致），不要拿 S5 II 的 CLUT8 去套。③ 这篇文档是"CLUT 为什么不 per-frame"的最清晰证据，可直接引用。 |
| **风险/边界** | SoC 不同（S5 II vs GX9），地址/寄存器完全不可移植；bottom-up、`0xFA` 透明、环形缓冲数量都是 S5 II 的。只借"分层 + mask + CLUT 一次性"这三个概念。 |

---

### 1.5 GX8 的索引 OSD 层与"调色板只写一次" —— 解释 CLUT 的最佳一手材料

| 项 | 内容 |
|---|---|
| **来源/日期** | `gavenomix/lumix-gx8-emulator`，`tools/emu/osdlayer.py`（文件头注释写明了真机读回：**2026-11-21 [HW]**）、`picplane.py`、`test_osdlayer.py`｜<https://github.com/gavenomix/lumix-gx8-emulator/blob/main/tools/emu/osdlayer.py> ｜<https://github.com/gavenomix/lumix-gx8-emulator/blob/main/tools/emu/picplane.py> |
| **做法要点** | ① GX8 的"第二屏幕层"是 **1 B/dot 的索引色 OSD**：两个缓冲 `0xD0000000` / `0xD0030000`，每个 **512×384 B**；固件把对焦框、直方图框、水平仪、麦克风电平**逐点**画进去。② 显示控制器从 `0x7C050C00` 读"当前显示哪个缓冲"（值 `0x80000000` / `0x80030000`，低 28 位是块内偏移）；每次画完一个缓冲就写一次。③ 调色板在 **`0x7C050000`，256 个 32-bit 字，只在开机 0.034 s（模拟器时间）由 `program 0x1300EA` 写一次**；另有一份拷贝到 **`0x7C052000`**。④ 每个调色板字：bit31-24 = 不透明度（`0x40` 实心、`0x20` 半透明、0 = 透明；entry 0 是 0），bit23-16 = 亮度，bit15-8 / bit7-0 = 两个有符号色度（YCbCr + alpha）。⑤ 可见区只有 **360×240**（一个 dot = 屏幕上 2×2 点），铺在 720×480 屏上。⑥ picture plane 是另一套寄存器：缓冲地址 `0x7C050E20`，窗口 `0x7C050F44`（size/left/top），第二 plane 窗口 `0x7C050EA8`、开关 `0x7C050EC0`，背景亮度 `0x7C050EEC`。⑦ 屏幕有两个显示控制器：主块 `0x7C050000`、第二块 `0x7C052000`（第二块在 Playback 时打开；帧中断 196/224）。 |
| **证据等级** | `[外]` 公开源码；`[外]` 作者声明 `0xD0000000` 的两块缓冲"在真机 2026-11-21 读回，物主认出了画面"；`[推]` 调色板格式的部分是作者的中置信推断（哪路是红/蓝未在真机核对）。 |
| **我们能怎么用** | ① 这是"为什么改调色板没用"的**结构解释**：调色板是**开机一次性**写进显示控制器/两份拷贝的，不是每帧从 live 表读。② 如果 GX9 也有一个索引 OSD 层：**不要改调色板，改缓冲内容 + 翻 `shown` 寄存器**；颜色用现成的 256 个 entry（`0x40` 实心、`0x20` 半透明），先不追求自定义颜色。③ 两个拷贝（`0x7C050000` / `0x7C052000`）和两个控制器，和 GX9 影子表的 block 0 / block 3 是同一类结构（一个 plane 一份）——**只改一个 block、只敲一个门铃，很可能屏幕不变**。④ 先确认 GX9 的目标层到底是索引还是 RGBA：GX9 的 OSD0/OSD1（NOVA）是 `stride 5120`，像 RGBA；调色板影子是 8-bit A6/Y/Cr/Cb，像索引——两台/两层可能同时存在。 |
| **风险/边界** | GX8 是 2015 年的机器，GX9 是 2018 年；OSD 布局/地址/是否仍是索引层都可能变。`osdlayer.py` 自己也标注了大量 `[INF]`（推断），不是全部硬件事实。 |

---

### 1.6 Canon Magic Lantern：8 个硬件层 + 每输出调色板 + "输出必须 active"

| 项 | 内容 |
|---|---|
| **来源/日期** | ML Wiki `digic6:registers`（Wayback 快照 **2025-10-27**）｜<https://wiki.magiclantern.fm/digic6:registers>（原站 Cloudflare；用 <http://web.archive.org/web/20251027002321/https://wiki.magiclantern.fm/digic6:registers>）｜ML 论坛 "Compositors, layers, contexts in RGB and YUV"（2021-04 起，2023-06 更新；Wayback 2025-12-09）｜<https://www.magiclantern.fm/forum/index.php?topic=26024.0> |
| **做法要点** | ① Digic 6/7 有最多 **8 个硬件显示层**，每层独立数据源/分辨率/可见区，输入可以是 **YUV 变体或 Indexed RGB**。② **VRAM 要先注册**（`0xD2030100` / `0xD2060040`：index、pitch、ptr>>8），层配置再引用这个 ID；层配置是 8 个 32-bit 字（flags、vram index、输入偏移、源分辨率、输出偏移、缩放、…），按 Z-order 从 0 到 7。③ **调色板是"每输出"而不是"每层"**：LCD `0xD20139A0`、HDMI `0xD2010680`，MMIO 结构 = `apply` / `flag`(`0xFF`) / `ptr>>4`，**必须按 flag→ptr→apply 的顺序写**，`apply=1` 才生效；同一输出上所有索引层共用一个 256×u32 调色板。④ Wiki 明确警告：**"Output has to be active when corresponding MMIO is being written, otherwise changes will be ignored."** 以及 **"Canon code will overwrite some (but not all) of the register values based on data structures stored in RAM."** ⑤ 另一套是 GUI 合成：Canon 用 **Ximr/XCM** 把 GUI 画进 **RGBA** 缓冲，`RefreshVrmsSurface()` 再把 RGBA 重画到 **YUV** 缓冲并交换；`MARV` 结构描述 buffer/opacity/flags/width/height；GUI 资源本身仍是 **8-bit 索引**，由 Zico GPU 做索引→RGBA。⑥ 后期 kitor 用 Zico 的 EGL 1.3（TAKUMI）+ `GrypDsCoreDrawImageToVramForEqualPhase` 做硬件索引→RGBA，960×540 缓冲（可见 720×480），分两次画。 |
| **证据等级** | `[外]` ML Wiki 是社区多年验证的寄存器表；论坛帖有真机实验（EOS R/200D/80D 等）。Canon 专用，不是 Lumix。 |
| **我们能怎么用** | ① 把"调色板 = 每输出 + apply 标志 + 输出必须 active"当成检查表：我们的 GX9 门铃/影子写不进去，很可能就是"写的时候输出不在 active 状态"或"写错了输出/层"。② 把"两段合成"当成架构假设：GX9 可能也是 **EGL/OpenVG 画 RGBA → 再转成显示 plane 的格式 → swap**；那么"直接改最终 plane"和"在 RGBA 阶段画"是两条不同的路。③ "firmware 会用 RAM 里的结构覆盖寄存器"这条，直接支持"不要跟固件抢寄存器，改它读的结构/在它写完后再写"的策略。 |
| **风险/边界** | 全部是 Canon Digic 的地址与语义，不能照搬；只借概念与检查顺序。 |

---

### 1.7 Sony ZV-E10：不改像素，往原生菜单树里插一个节点

| 项 | 内容 |
|---|---|
| **来源/日期** | `cokeenet/zve10-qemu`，README + `docs/zve10/README.md`｜README 更新 **2026-11-16**，仓库 push **2026-12-04**｜<https://github.com/cokeenet/zve10-qemu> ｜<https://github.com/cokeenet/zve10-qemu/blob/main/docs/zve10/README.md> |
| **做法要点** | ① 一个 `LD_PRELOAD` 库拦截 `dlopen`，在 `libObj.so` / `viewUnified2.so` / `CautionConfig.so` 加载时挂钩，**在原厂 `CmnViewSettingNode::initSettingNode` 返回后把新节点插进 `parent->children`**——不画像素，直接进原厂菜单模型。② 验收用**原始 RGBA4444 帧的 SHA-256**：父页、按 ENTER 后、按 MENU 后三帧与参考实现逐字节相同。③ README 说 UI 的 scene graph（`Render2DWalker` / `OffScreenRender3D`）是**纯软件遍历**，所以绘制可能不需要模拟 Mali。④ 字体的 hook 要求 12 字节 `expected`，少给会静默失败。 |
| **证据等级** | `[外]` 公开源码；`[演]` QEMU 里三帧哈希一致；`[外]` 真机"待相机上线"，尚未验证。 |
| **我们能怎么用** | ① 如果 GX9 的菜单也有"节点/页面表"这种模型，**插节点比画像素稳**：文字/图标交给原厂渲染器。我们试过"解锁隐藏菜单项但没有文案"，下一步可以找**菜单文本对象**（我们已在 `0x07F94140` / `0x07FD2D00` 看到带时间戳的 OSD 文本对象），给节点挂一个已有文案或克隆一个。② **帧哈希验收**可以直接借用：把 GX9 的 OSD 原始缓冲按帧存下来做 SHA-256，比较"改动前/后"，比肉眼看截图可靠。③ Sony 的"软件 scene graph"提醒我们：不要假设一定要走 GPU；CPU 画 RGBA 也是正路。 |
| **风险/边界** | Sony 是 Linux 用户态 + ELF + `dlopen`；GX9 是 RTOS/静态链接，没有 `LD_PRELOAD`。只借"模型层插入 + 帧哈希验收"两个概念。 |

---

### 1.8 Nikon：改固件里的菜单/资源表，让原厂渲染器去画

| 项 | 内容 |
|---|---|
| **来源/日期** | `XinmiaoZhao/NikonFirmwarePatch` v0.4.0（Z8 C 3.11）｜<https://github.com/XinmiaoZhao/NikonFirmwarePatch> ｜CineD 报道（2026-11）｜<https://www.cined.com/nikon-z8-firmware-mod-nikonfirmwarepatch-8-3k-open-gate-n-raw-prores-s-log3/> ｜Nikon Rumors 汇总（2026-11-14）｜<https://nikonrumors.com/2026/11/14/nikon-cameras-are-being-hacked-with-ai-custom-firmware-adds-new-features-and-community-mods.aspx/> |
| **做法要点** | ① 在 PC 上解密官方固件 → Python 脚本打补丁（菜单名/资源/校验和/头摘要）→ 重新加密 → 用**官方升级菜单**安装。② 功能是"把已有但没接线的模式接上菜单"，以及给菜单项改名/联动（例如 Log 的 View Assist 与菜单名称联动）；**没有自定义像素绘制**。③ 不加载卡上代码，不跑自己的 GUI。 |
| **证据等级** | `[外]` 公开工具 + 媒体多方报道；`[演]` 有模拟器截图。 |
| **我们能怎么用** | 反面/对照：如果目标是"多一个菜单项"，改**菜单表/资源**比画像素省事；但 GX9 的问题是"没有文案的目标"，说明菜单表里没有可挂的文本。那就回到 §1.1/§1.7：要么自己画字，要么克隆一个已有文本对象。Nikon 这条路证明"原厂渲染器可以被喂新条目"，但需要有可编辑的菜单资源。 |
| **风险/边界** | Nikon 的加密/打包/菜单格式与 Lumix 无关；只借"改表不改渲染器"的思路。 |

---

## §2 CLUT 为什么无效（专节）

> 结论先说：**没有找到"GX9 这一台"的公开解释；但"这一类失败"有五个独立来源，指向同一个机制——调色板是模式设置期的一次性资源，而且可能根本不是你以为的那一层。**

### 2.1 五个独立来源的说法

| 来源 | 机型/代 | 原话/事实 | 对"改 live 调色板无效"的解释 |
|---|---|---|---|
| **GX8 模拟器** `osdlayer.py`（缓冲真机读回 2026-11-21） | GX8（GX 系同代） | 256 字调色板在 `0x7C050000`，**只在开机 0.034 s（模拟器时间）由 `program 0x1300EA` 写一次**；另一份拷贝到 `0x7C052000`；`0x7C050C00` 才是"当前显示哪个缓冲" | 调色板是**初始化时写进显示控制器**的，不是每帧从内存表读；你改 RAM 里的表，控制器不会重读 |
| **我们的 GX9 分析** `reports/palette-consumer.md`（2026-12-06） | GX9 1.5 | `0x06291CEC` 全固件只有一个读者 `avio_plane_colp_init`；它把表展开成 `A6/Y/Cr/Cb` 写进两份 DRAM 影子 `0x05EE39E4`（block 0）/ `0x05EE45E4`（block 3），并对 `0x05EBEFDC+0x10/+0x1C` 置门铃；这条链只在开机跑一次；`0x7C050000` 的写者是死代码 | ① live 表在载荷跑之前就被消费完了；② 有两份影子、两个门铃；③ 寄存器直写路径在本 build 是死代码，引擎若读也是 DMA 读 DRAM 影子 |
| **Lightbulb** `s5ii_port2_clut_clear_analysis.md`（2026-12-03） | S5 II v3.7 | **CLUT 不在每帧 commit 里重载**；它由 `IM_DISP` HAL 在 DISP 初始化/切模式时载入；每帧 commit 只写 GR0 地址 `0x1648_6440`、stride `0x1648_6580`、scaler、Z-order `0x1648_5480` | 每帧交换的是**缓冲地址**，不是调色板；改调色板必须重新触发 init/切模式 |
| **iampaulc** `open-camera-firmware` README（2026-12-04） | Venus Engine IV（TZ6） | OSD CLUT 在 `program + 0xF600`，**镜像在 `06_eep_fix.bin (+0x4600)`，开机覆盖 `0x7790B000..0x7790FFFF`**；所以改调色板必须两个分区一起改 | 调色板有**开机镜像**；只改运行时的表，会被 boot 的 eep_fix 副本盖掉/忽略 |
| **Canon ML Wiki**（2025-10 快照） | Digic 6/7 | 调色板是**每输出**的 MMIO（`apply`/`flag`/`ptr`），**必须按顺序写、`apply=1` 才生效**；"Output has to be active when corresponding MMIO is being written, otherwise changes will be ignored"；固件会用 RAM 结构覆盖部分寄存器 | 不是"写内存表"就行；要**写对输出、在 active 时写、按 apply 顺序**，而且固件可能随后覆盖 |

### 2.2 合起来，四个可能的失败原因（按 GX9 的可检验性排序）

1. **一次性消费者**（最可能）：`avio_plane_colp_init` 只在开机跑；载荷拿到控制权时它已经跑完。改 live 表 `0x06291CEC` 永远无效——这和我们的 `GX9PAL.LOG`（写入持久、屏幕无变化）完全一致。
2. **改错副本/改错 block**：GX9 有两份影子（block 0 / block 3）和两个门铃字（`+0x10` / `+0x1C`）；GX8 也有两份调色板（`0x7C050000` / `0x7C052000`）和两个显示控制器。只改一个 block、只敲一个门铃，另一个 plane 不会变。**下一枪应该同时写两份影子、同时置两个门铃，并分别验证哪个 plane 在显示。**
3. **改错层**：GX9 的调色板是 `A6/Y/Cr/Cb` 的 8-bit 索引表，它喂的是**索引层**（对焦框/图形/某些 OSD），而菜单/UI 很可能是 **32-bit RGBA**（GX80 的 OSD stride 5120 B = 1280×4；G9 的 stride 1280 px = 0x1400 B，也是 32-bit）。如果菜单不在索引层，调色板怎么改都不会影响菜单。
4. **门铃/提交语义不对**：如果引擎是 DMA 读 DRAM 影子，门铃必须被硬件消费（自清）；我们实测门铃保持 1，说明要么敲错了寄存器的语义（不是"门铃"而是"状态"）、要么引擎根本没在看这块内存、要么要求先切到某个显示模式/先让输出 active（Canon 的警告）。

### 2.3 给 GX9 的检查顺序（不碰相机，先读后写）

| # | 检查 | 方法 | 判据 |
|---|---|---|---|
| 1 | 两份影子是否都在 | 读 `0x05EE39E4` / `0x05EE45E4` 各 0x400 B | 两份都应等于 `colp(PAL_SRC)` 的 256 条；若只有一份对，说明另一份是另一个 plane 的 |
| 2 | 两个门铃的初始值 | 读 `0x05EBEFDC+0x10` / `+0x1C` | 应为 0；写 1 后轮询，若自清 = 引擎在读；若恒 1 = 语义不对/没人读 |
| 3 | 哪个 plane 在显示 | 用 `ACTIVE_SCREEN_ID` 类变量 + 切模式前后读影子/门铃 | 切到菜单/回放时哪个 block 变，哪个就是当前层 |
| 4 | 目标层是索引还是 RGBA | 找 OSD 缓冲：stride 1280×4、双缓冲、内容随画面变 | 若是 32-bit RGBA，调色板不是菜单的颜色源，直接放弃 CLUT 路线 |
| 5 | 是否需要 active/模式 | 在拍照/LV/菜单不同状态下重复第 2 步 | 只有一个状态下门铃被消费 → 需要先切模式（对应 Canon 的 "output must be active"） |

> **一句话**：不要再在 `0x06291CEC`（live 表）上花时间；要么同时改两份影子+两个门铃并确认当前 plane，要么承认调色板不是菜单的颜色源、转去画 RGBA。

---

## §3 "索引色层 + 直接 RGB 层" 与 "显示引擎从 DRAM 取数"

这一节直接回答你的第 4 问：**有人描述过，而且不止一家；但描述的是"层"，不是"整块屏"。**

### 3.1 Lumix 侧的公开描述

| 机型 | 层 | 格式 | 缓冲/寄存器 | 来源 |
|---|---|---|---|---|
| **GX8** | 第二屏幕层（OSD overlay） | **8-bit 索引**，1 B/dot，512×384，可见 360×240（2×2） | 缓冲 `0xD0000000` / `0xD0030000`；`shown` = `0x7C050C00`；调色板 `0x7C050000`（+`0x7C052000`） | `osdlayer.py`（真机读回 2026-11-21） |
| **GX8** | picture plane | 未定（作者未解像素格式） | 地址 `0x7C050E20`；窗口 `0x7C050F44`；plane B `0x7C050EA8`/`0x7C050EC0`；背景 `0x7C050EEC` | `picplane.py` |
| **S5 II** | Port-2 / GR0 | **8bpp CLUT8**，1280×960，stride 1280，bottom-up，`0xFA` 透明 | GR0 地址 `0x1648_6440`；3 个环形缓冲 `0x123B9E000 + k*0x130000` | Lightbulb `s5ii_port2_geometry.md` |
| **S5 II** | GR1 / GR2 | **32-bit ARGB8888**（HUD：AF 框、peaking） | GR1 地址 `0x1648_7440`；stride `0x1400` | Lightbulb `kern_broker.c`、`lantern_mem.h` |
| **G9** | OSD framebuffer | **32-bit `0xRRGGBBAA`**，stride 1280，720×480 可见 | 两个缓冲 `0x0C9D9800` / `0x0CE89800`（各 4.9 MB）；发布函数 `AVIO_FB_PUBLISH` | G9 `ARCHITECTURE.md` |
| **GX80/GX9（NOVA）** | OSD | **32-bit**（stride 5120 = 1280×4） | `OSD0=0x0564CD00`、`OSD1=0x059D0D00` | `repo/developer/src/disp.c` |

**结论**：Lumix 的屏幕不是"一张索引色图"，而是**多个层**：可能有索引色的 OSD/overlay 层，也可能有 32-bit RGBA 的 UI/OSD 层，还有 YUV 的 picture/live-view 层。**"改 CLUT 无效"很可能只是因为你改的是索引层，而菜单在 RGBA 层**（或反过来）。

### 3.2 "显示引擎从 DRAM 取数"的公开证据

- **GX8**：`0x7C050C00` 只存"当前显示哪个缓冲"的偏移；真正的内容在 `0xD0000000` / `0xD0030000` 的 DRAM。picture plane 的 `0x7C050E20` 直接存 **DRAM 总线地址**（RAM 地址 + `0x80000000`）。→ 显示控制器是**按寄存器里的地址去 DRAM 取数**，不是把像素放在 MMIO 里。
- **S5 II**：GR0/GR1 地址寄存器指向 `0x4_23CCE000` 这类 DRAM 缓冲；Lightbulb 还专门分析了 `addrconv`（fw_addr ↔ hw_addr）与 NoC 压缩桥，说明"地址"本身可能还要过一层转换。→ **改内容**和**改地址寄存器**是两条不同的路；改内容不一定被看到，改地址才一定被看到。
- **G9**：`AVIO_FB_PUBLISH` 的参数 `req[2]` 就是**物理地址**；CPU 用 `|0x80000000` 得到非缓存别名。→ 发布函数是"把这块 DRAM 交给显示"的关口。
- **Canon**：VRAM 要先注册（index/pitch/ptr），层配置引用 ID；输出必须 active。→ 同样是"注册 + 地址 + 提交"的模型，只是寄存器布局不同。

**可操作的推论**：如果你要"画东西"，最稳的不是改调色板，也不是猜 plane 结构，而是**在"固件把某块 DRAM 交给显示"的那一刻，往那块 DRAM 写**（§1.1），或者**把 plane 的地址寄存器指到你的 DRAM**（§1.4）。前者不需要知道地址，后者需要知道寄存器。

---

## §4 Magic Lumix 到底怎么画？

### 4.1 时间线与原话（全部来自 EOSHD 论坛帖）

| 日期 | 内容 | URL |
|---|---|---|
| 2026-11-09 | 建帖："the first Panasonic hack since the GH2… auto-executes code from the card at boot… takes compiled C code binaries and Arm64 code… **GM5 and GX9 to follow**" | <https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/> |
| 2026-11-10 | "Skipped Doom on the S9... Went straight to Quake at 60fps." | 同上（comment 861924） |
| **2026-11-11** | **"Quake on the S9 is a proof of concept... It is now reliably 60fps without screen tearing or long load times, and the Pana UI gets out the way. So it's now understood how to draw on screen, how to disable default key actions and override them with our own control scheme, how to manage DMA memory..."** | 同上（comment 861929） |
| 2026-11-19 | 48fps XPan 6K 实拍；文里写 S9 是 "really powerful 64bit processor" | <https://www.eoshd.com/featured/mighty-panasonic-s9-gets-full-frame-48fps-in-xpan-6k-mode-with-magic-lumix-hack/> |
| 2026-11-18 | "I have a 'Magic Lumix' app launcher where you press Q and select your features or play Quake."；同帖另一条："The screen still shows 6K 23.98p but it is 48p... **I just need to update the glyphs!**" | 同上（comment 862004 / 同页） |
| 2026-11-24 | "put the hack and Magic Lumix menus on the camera"；RAW 录制 | 同上（page 5） |
| 2026-12-02 | S9 全画幅 3K 120fps 10-bit H.265 录制成 | 同上（comment 862435） |
| 2026-12-04 | 风险分档文章（C 0.1% / B 1% / A 2-10%+） | <https://www.eoshd.com/uncategorized/claude-coded-camera-hacks-how-safe-and-what-will-be-the-response-from-camera-companies/> |

### 4.2 能确认的 / 不能确认的

**能确认（`[外]` 作者自述）**：
- 他们**确实在屏幕上画出了东西**（Quake 60fps、无撕裂、原厂 UI 让开）。
- 他们**关掉了/让开了原厂 UI**（"the Pana UI gets out the way"）。
- 他们**接管了按键**（快门当霰弹枪）。
- 他们**能改屏幕上的文字/字形**（"update the glyphs"）。
- 他们有**菜单/launcher**（"Magic Lumix menus" / "app launcher"）。

**不能确认（公开材料里没有）**：
- 是走 **OSD 缓冲**、**plane 地址**、还是 **EGL/GLES surface**；
- "Pana UI gets out the way" 是**把 UI 层设为不可见**、**把 UI 画到别处**、还是**在 UI 之上盖一层**；
- 菜单是用**自己的字体/渲染器**，还是**改原厂 OSD 文本对象**；
- S9 的 64-bit 新平台与 GX9 的 32-bit Venus 是否同一套显示栈。

**我的判断（`[推]`）**：S9 是 64-bit、较新的平台，Magic Lumix 更可能是**自己拥有一个 EGL/GLES surface 或显示 plane**（类似 Lightbulb 的"接管"，而不是 G9 的"在发布前补画"）。**它对我们的价值是"可行性证明 + 风险分档 + 按键接管经验"，不是方法来源。** 不要因为"Magic Lumix 能画"就认为 GX9 的某条具体路一定通。

### 4.3 对我们最有用的两句话

1. **"the Pana UI gets out the way"** → 原厂 UI 是可以被"让开"的；在 GX9 上对应 `AVIO_PLANE_SetVisibility`（GX9 固件里确有这个字符串）或 Lightbulb 的 layer mask。
2. **"I just need to update the glyphs"** → 原厂 OSD 的文字/字形是可改的；如果 GX9 的菜单文本对象（我们已在 `0x07F94140` / `0x07FD2D00` 看到带时间戳的文本对象）能改，可能比画像素更省事。

---

## §5 `avio_plane_*` / `egl_wait_client` / `swap` / `plane_set_source` 的命名来源

### 5.1 结论

| 名字 | 来源 | 公开程度 |
|---|---|---|
| `avio_plane_*` / `AVIO_PLANE_*` | **Panasonic 内部 AVIO（Audio/Video I/O）层的函数名**，以调试字符串形式留在固件里 | **没有官方 SDK/文档**；名字来自固件字符串，社区靠 xref 找函数 |
| `egl_wait_client` | **Khronos EGL 标准函数 `eglWaitClient`**（EGL 1.1 起）；GX9 的 postboot1 里有 DMP 的 EGL 实现 | 标准 API 名；不是 Panasonic 自创 |
| `swap` | **NOVA 自己的命名**，指 GX80 的 EGL surface 交换漏斗 `0x964408` | 公开在 `frxncyyy/nova` 的 `disp.c` 注释里 |
| `plane_set_source` | **NOVA 自己的命名**，对应 GX80 `0xd027a`，注释写 `AVIO_PLANE_SetGfxDisplaySource(struct *, cb)` | 公开在 NOVA 仓库；Panasonic 侧的真名是 `AVIO_PLANE_SetGfxDisplaySource` |

### 5.2 GX9 固件里真实存在的 `avio_plane_*` 名字（`[实]`，`03_program.bin` 字符串）

```
AVIO_PLANE_SetGfxDisplaySource        AVIO_PLANE_SetOsdDisplaySource
AVIO_PLANE_SetGfxDisplayArea          AVIO_PLANE_SetPicSource
AVIO_PLANE_SetBackSource              AVIO_PLANE_SetVisibility
AVIO_PLANE_GetVisibility              AVIO_PLANE_SetTransparency_Individual
AVIO_PLANE_Control_PicTransparency    AVIO_PLANE_SetPeaking
AVIO_PLANE_SetPeakingHint             AVIO_PLANE_SetZebraParameters
AVIO_PLANE_DispOverExpWarning         AVIO_PLANE_PicCorrectionEnable
AVIO_PLANE_SET_BLOCK_INIT             AVIO_PLANE_SET_BLOCK_HDMI
AVIO_PLANE_SET_BLOCK_MOVR             AVIO_PLANE_MONL_BufUnder
AVIO_PLANE_MONT_BufUnder              AVIO_PLANE_MONT2_BufUnder
AVIO_PLANE_MONW_Error_irq             AVIO_PLANE_MonwDump
avio_plane_colp_init                  avio_plane_monw_dumpAllow
avio_plane_monw_dumpProhibit          avio_plane_notice_lcdevf
avio_plane_pic_NoticeChange           avio_plane_picsrc_mute
avio_plane_set_backsrc_black_full_for_devchg
avio_plane_set_zom_gfx_enable         avio_plane_set_zom_monl_osd_enable
avio_plane_vfmt_update_for_picinfo
```

**这说明**：`avio_plane_*` 不是某个社区项目编的，是 Panasonic 自己的内部 API 命名；我们要找的"设置 OSD 源/可见性/透明度"的函数，**名字是已知的**，只差地址。

### 5.3 公开项目里对这些名字的使用

- **NOVA**（GX80，公开）：`disp.c` 直接写 `#define SET_SRC 0xd027b /* AVIO_PLANE_SetGfxDisplaySource(struct *, cb) */`；`DEVELOPERS.md` §5.3 讲"CPU 画进 OSD 缓冲 + 冻结 swap + 强制 visibility"。
- **G9 解锁器**（公开）：`ARCHITECTURE.md` 用 `AVIO_FB_PUBLISH`、`AVIO_WfmForceMute`、`AVIO_ReadLUTFile`、`set_vlog_view_assist` 这些真名；证明 `AVIO_*` 前缀是厂内命名。
- **flickering-star / iampaulc / HBHManagement**：主要做 UPD/签名/菜单，不涉及显示 plane。
- **没有找到**：任何 Panasonic 官方 SDK、任何 `avio_plane_*` 的用法文档、任何第三方对 `egl_wait_client` 在 Lumix 上的调用示例。

### 5.4 一个需要核对的点（`[实]`）

GX9 `05_postboot1.bin` 的 EGL 名字表（文件偏移 `0x3d43fc`，运行时基址 `0x047F0000`）给出：

```
eglSwapBuffers                 0x047F9CE7
eglCopyBuffers                 0x047F9E49
eglGetProcAddress              0x047FA12F
eglQueryDisplayDMP             0x047FA1AD
eglQueryFrameDMP               0x047FA36F
eglDumpReferenceColorBufferDMPX 0x047FA42B
```

**你手里的 `swap 0x0480A442` 不是这个表里的 `eglSwapBuffers`。** 它可能是 `eglSwapBuffers` 内部的 worker，或是另一个模块的 swap；在把它当"EGL swap"用之前，建议先用这个表核对一次（只读：读表 + 看 `0x047F9CE7` 的序言/调用者）。`egl_wait_client 0x047F83AE` 也不在这 6 个导出名里，可能是内部实现或另一层包装。

---

## §6 跨品牌概念速查（只借概念，不搬地址）

| 概念 | 谁做过 | 一句话 | 对 GX9 的用法 |
|---|---|---|---|
| **两段合成**：RGBA 画 → 转 YUV → swap | Canon ML（Ximr/XCM + `RefreshVrmsSurface`） | GUI 不是直接画到扫描缓冲，而是先 RGBA 再转 | 如果 GX9 的 UI 是 EGL/OpenVG，可能也是"surface → plane"两段；改最终 plane 不一定改得到 UI |
| **每输出调色板 + apply 标志** | Canon ML Wiki | 调色板是 output 级资源，按 flag→ptr→apply 写，输出必须 active | 检查 GX9 是否也有"当前输出/当前 plane"的前置条件；不要在非 active 时写 |
| **层注册 + Z-order + mask** | Canon / Lightbulb | 层不是"一个 framebuffer"，而是"注册过的 buffer + 层配置 + 可见 mask" | 找 GX9 的 `AVIO_PLANE_SetVisibility` / `SetTransparency_Individual`，而不是硬改像素 |
| **在发布前补画** | G9 解锁器 | 钩 `AVIO_FB_PUBLISH`，往 `req[2]` 写，然后让固件发布 | 最省事；见 §1.1 |
| **模型层插入** | Sony ZV-E10 | 不画像素，往原生菜单树插节点 | 如果 GX9 菜单是对象树，优先插节点/克隆文本对象 |
| **帧哈希验收** | Sony ZV-E10 | 原始 RGBA4444 帧 SHA-256 与参考逐字节比 | 我们的 OSD 帧也可以这样验收，避免"看着像" |
| **改表不改渲染器** | Nikon | 改固件菜单/资源表，原厂渲染器负责画 | 需要可编辑的菜单资源；GX9 的隐藏项没有文案，正是缺这个 |

---

## §7 如果只能选一条路：选 G9 式「OSD 发布钩子」

### 7.1 选择

**在固件"把这一帧 OSD 发布出去"的函数上挂钩，直接往它递过来的 32-bit RGBA 缓冲里写。** 也就是 §1.1 的 G9 做法，而不是先啃 plane/EGL。

### 7.2 为什么是它（按权重）

1. **离 GX9 最近的可运行代码**：G9 是 2018 年 20MP 同代机，工具按 v2.7 真机发布（安装器/FAQ/截图都是真机口径，不是模拟器 demo），代码直接操作真机 OSD 缓冲（`[外]`+`[演]`）。
2. **它绕开了我们真正的 blocker**：我们卡在 `OSD0` 基址；这条路的缓冲地址是**运行时 `req[2]`**，不需要静态地址。就算 GX9 的 OSD0 永远找不到，也能画。
3. **它不需要 CLUT**：不碰 `0x06291CEC`、不碰影子、不碰门铃，直接写像素；CLUT 那一整套坑全部跳过。
4. **它不需要 plane 结构体/EGLSurface**：不用猜 `AVIO_PLANE_SetGfxDisplaySource` 的参数、不用管 EGL context/线程、不用和固件的 swap 抢时序；只在"发布前"这一瞬间追加像素。
5. **失败面最小**：只改 OSD 双缓冲的内容 + 一个函数入口；写错地址最多是花屏/崩溃，拔电池回滚；不像刷机/改 plane 那样可能黑屏无恢复。
6. **它和 GX9 的已知结构对得上**：GX80（以及很可能 GX9）的 OSD 是 `stride 5120 B = 1280×4` 的 32-bit 缓冲，G9 是 `stride 1280 px = 0x1400 B` 的 `0xRRGGBBAA`；格式假设成本低。
7. **它可增量验证**：先画一个色块（1 个函数、几行代码），再画文字，再画菜单；每一步都能肉眼确认，不需要一次做对。

### 7.3 落地步骤（不改现有代码，先只读）

1. **找 GX9 的 publish 等价物**：在 display/AVIO 任务里找"每帧被调、参数结构 `+0x8` 是 OSD 物理地址、后面调 `AVIO_PLANE_SetOsdDisplaySource`/`SetGfxDisplaySource`"的函数；候选特征还包括：函数返回前会写 display 寄存器/清中断、被 `eglSwapBuffers` 或 vsync 路径调用。
2. **只读记 60 帧**：把 `req[0..3]` 打出来，认出两个交替的缓冲地址、stride、以及 `req[2]` 的高位（物理 vs 非缓存别名）。
3. **画一个 32×32 色块**：在 `req[2] | 0x80000000` 上写红色。先试 `0xFF0000E0`（G9 的 `0xRRGGBBAA` 下是红），若偏色再试 `0xE0FF0000`（若实际是 `0xAARRGGBB` 则红）；位置 (0,0)，不改白名单，只做边界检查。
4. **确认格式/stride**：如果色块位置偏/花，试 `0xAARRGGBB`、`0xRRGGBBAA`、stride 1280/720 三种组合；一次只改一个变量。
5. **上 8×8 字体 + 面板**：先画纯色面板，再画字；alpha 用 `0xE0` 左右，避免完全挡住 live view。
6. **最后才做输入/菜单**：G9 的按键钩是 `FSM_STATE_HANDLER_DISPATCH (0x063F2482)` + `clear_key_and_touch_busy_latch (0x064F7942)`；GX9 要找对应物，不要直接吞事件。

### 7.4 什么时候换路（触发条件）

| 触发条件 | 换到 |
|---|---|
| 找不到"每帧发布 OSD"的函数，或 `req[2]` 不是缓冲地址 | §1.3 NOVA swap funnel + `lcd_front()` 读当前前台缓冲 |
| 需要画矢量/复杂文字，且 `req[2]` 缓冲只能整块覆盖 | §1.2 钩 `eglSwapBuffers (0x047F9CE7)` + OpenVG |
| 确认 GX9 的菜单在索引层、且 RGBA 层不可见 | §1.5 写索引缓冲 + 翻 `shown` 寄存器（不要改调色板） |
| 需要在 live view 上做半透明/多图层混合 | §1.4 plane + `SetTransparency_Individual` + mask |

---

## §8 给 lead 的落地顺序（最多 5 条，全部"先读后写"）

1. **先核对 `swap`**：读 GX9 `05_postboot1.bin` 的 EGL 名字表（`0x3d43fc`），确认 `eglSwapBuffers = 0x047F9CE7`；把你手里的 `0x0480A442` 标成"待定"，不要当 EGL swap 用。
2. **找 publish 函数**：以 `AVIO_PLANE_SetOsdDisplaySource` / `SetGfxDisplaySource` 的调用者为锚，找"每帧发布 OSD"的函数；只读记录 `req[2]` 60 帧。
3. **确认 OSD 格式**：用现有 dump/只读探针确认 GX9 的 OSD 是 32-bit RGBA、stride 1280、双缓冲；如果是索引层，另记。
4. **调色板只做一次对照实验**：同时写两份影子（`0x05EE39E4` + `0x05EE45E4`）、同时置两个门铃（`+0x10` + `+0x1C`），并确认当前 plane 是 block 0 还是 block 3；若门铃仍不自清，停止 CLUT 路线。
5. **不要在 `0x06291CEC` 上再花时间**：它的唯一读者在开机就跑完了；所有"改 live 表"的实验都可以停。

---

## §9 传闻 / 无 URL / 低可信（单列）

| 说法 | 为什么单列 |
|---|---|
| "Magic Lumix 的菜单是用 EGL/GLES 自己画的" | 没有公开代码或作者原话；只是从"S9 是 64-bit + Quake 60fps"推的。`[传]`/`[推]` |
| "Magic Lumix 已经把 GX9 排进本周/本月" | 只有 2026-11-09 一句 "GM5 and GX9 to follow"；截至 2026-12-06 无 GX9 演示/包/地址。`[传]` |
| "Lumix 的屏幕就是一张 8-bit 索引图" | 只对 GX8 的 overlay 层成立；G9/GX80 的 OSD 是 32-bit RGBA。以偏概全。`[推]` |
| "改调色板门铃一定会自清" | 我们实测没有；GX8 的调色板根本不是门铃模型（开机写一次）。`[实]` 反例 |
| "S5 II 的 Port-2 地址/CLUT 布局可以直接搬到 GX9" | SoC 不同；Lightbulb 自己写"memory addresses are different on every other version and model"。`[外]` 明确警告 |
| 任何"Panasonic 官方 SDK 文档" | 没有找到；所有 `avio_plane_*` 用法都来自社区逆向。`[传]` |

---

## §10 引用清单（按本报告出现顺序）

1. `anthtogs/lumix-g9-ram-unlocker` — README / `docs/ARCHITECTURE.md` / `payload/script_runner.c`（2026-12-03）<https://github.com/anthtogs/lumix-g9-ram-unlocker>
2. `gavenomix/lumix-gx8-emulator` — `tools/emu/osdlayer.py`、`picplane.py`、`vgnames.py`、`vglog.py`、`vgrender.py`、`dev/hello_code/*`、README（2026-12-03）<https://github.com/gavenomix/lumix-gx8-emulator>
3. `LoredCast/lightbulb` — `research/notes/s5ii_port2_clut_clear_analysis.md`、`s5ii_port2_geometry.md`、`s5ii_osd_overlay_map.md`、`s5ii_os/kernel/kern_disp.c`、`kern_broker.c`、`include/lantern_mem.h`（2026-12-03）<https://github.com/LoredCast/lightbulb>
4. `frxncyyy/nova` — `developer/src/disp.c`、`developer/DEVELOPERS.md` §5.3 <https://github.com/frxncyyy/nova>
5. Magic Lantern Wiki `digic6:registers`（Wayback 2025-10-27）<https://wiki.magiclantern.fm/digic6:registers> ｜<http://web.archive.org/web/20251027002321/https://wiki.magiclantern.fm/digic6:registers>
6. Magic Lantern Forum topic 26024 "Compositors, layers, contexts in RGB and YUV"（2021-04 起，2023-06 更新；Wayback 2025-12-09）<https://www.magiclantern.fm/forum/index.php?topic=26024.0>
7. `cokeenet/zve10-qemu` — README / `docs/zve10/README.md`（README 2026-11-16；push 2026-12-04）<https://github.com/cokeenet/zve10-qemu>
8. `XinmiaoZhao/NikonFirmwarePatch` v0.4.0 <https://github.com/XinmiaoZhao/NikonFirmwarePatch> ｜CineD <https://www.cined.com/nikon-z8-firmware-mod-nikonfirmwarepatch-8-3k-open-gate-n-raw-prores-s-log3/> ｜Nikon Rumors（2026-11-14）<https://nikonrumors.com/2026/11/14/nikon-cameras-are-being-hacked-with-ai-custom-firmware-adds-new-features-and-community-mods.aspx/>
9. EOSHD 论坛 "Magic Lumix - Panasonic S9 and GX80 officially hacked"（2026-11-09 起）<https://www.eoshd.com/comments/topic/90652-magic-lumix-panasonic-s9-and-gx80-officially-hacked/>
10. EOSHD "Claude-coded camera hacks – how safe?"（2026-12-04）<https://www.eoshd.com/uncategorized/claude-coded-camera-hacks-how-safe-and-what-will-be-the-response-from-camera-companies/>
11. `iampaulc/open-camera-firmware` README（2026-12-04）<https://github.com/iampaulc/open-camera-firmware>
12. 本仓库 `reports/palette-consumer.md`、`reports/osd-hunt.md`、`reports/display-dump.md`、`repo/developer/src/disp.c`（内部交叉核对，`[实]`）

---

## §11 最后一节：如果只能选一条路

**选 §1.1 的「G9 式 OSD 发布钩子」：钩住固件每帧发布 OSD 的那个函数，在它把这一帧交给显示之前，直接往 `req[2]` 指向的 32-bit RGBA 缓冲里写像素。**

理由只有五条，按重要性：

1. **它是目前离 GX9 最近、且真的在相机上画出过菜单的公开实现**（G9 v2.7，2018 年 20MP 同代；不是模拟器）。
2. **它绕开我们唯一的硬 blocker**：OSD0 基址。缓冲地址由固件每帧递过来，不需要静态地址。
3. **它完全避开 CLUT**：不碰 live 表、不碰两份影子、不碰门铃——这一整套已经证明走不通。
4. **它不需要 plane 结构体/EGLSurface/OpenVG 上下文**：失败面最小，先画一个色块就能验证。
5. **它可增量**：色块 → 字体 → 面板 → 菜单，每一步都能肉眼确认；错了拔电池回滚。

**什么时候不选它**：如果 GX9 找不到"每帧发布 OSD"的函数，或 `req[2]` 不是缓冲地址，就退到 §1.3（NOVA swap funnel + `lcd_front()`）；如果需要在 live view 上画矢量/复杂文字，再叠加 §1.2（`eglSwapBuffers = 0x047F9CE7` + OpenVG）。

**一句话给 lead**：先别继续啃 plane/EGL 的参数；先用只读探针找"发布 OSD 的那个函数"，把 `req[2]` 记下来。只要这个地址能拿到，上屏就只剩"写内存"这一步。
