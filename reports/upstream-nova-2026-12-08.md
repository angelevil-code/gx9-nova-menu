# 上游 NOVA 对照与 GX9 可搬清单

- 日期：2026-12-08
- 我方：`D:\deepseek-harness\default-workspace\nova-gx9`，上游只读副本 `repo/`
- 上游：`frxncyyy/nova`（**不是** 任务里写的 `niuiic/nova`，见 §1）
- 方法：本地逐文件 `git hash-object` ↔ GitHub tree API blob sha 全量比对；源码逐行阅读；GitHub REST API 取 commits / releases / branches / tags / issues / docs

---

## 0. 结论先行

| 问题 | 结论 |
|---|---|
| 上游比我们新吗？ | **不新。我们就是最新。** 388 个 blob 逐一比对，388 相同 / 0 不同 / 0 缺失 |
| 需要升级吗？ | **不需要**。`repo/` = 上游 HEAD `a9cc1b0` 的完整快照 |
| GX9 有人做了吗？ | 上游**零 GX9 代码**；issue #5、#10 有 5+ 位用户请愿，作者**零回应** |
| 有 OSD/叠层现成做法吗？ | **有，而且是全套**：`disp.c` 屏幕所有权 + `hud.c` 归属守卫合成器 + `ovl.c` 叠层元素 |
| 能直接用到 GX9 吗？ | **机制能，地址不能**。机制可整体照搬；GX80 的绝对地址（`0x964408` 等）必须自己重测 |
| 坎在哪？ | 承载机制证据的 `map/*.md`（24 篇）**未公开**（`DEVELOPERS.md:437`）；且上游哲学是"永不覆盖固件像素"，**没有"关 OSD / 抑制 AF 框"的现成开关** |

---

## 1. 先纠正上游身份（重要）

任务给的 `niuiic/nova` 是**错的**，API 直接 404：

- `https://api.github.com/repos/niuiic/nova/commits?per_page=30` → `HTTP 404 {"message":"Not Found"}`

真实上游是 **`frxncyyy/nova`**，证据来自我们自己的只读副本：

- `repo/README.md:35` — `https://github.com/frxncyyy/nova/releases` 链接
- `repo/README.md:327` — 致谢里自述从 Lumix G9 固件研究后移植到 GX80

> 这条纠正有实际价值：以后别再往 `niuiic/nova` 找，会白跑。

---

## 2. 上游最新状态

### 2.1 仓库元数据

`https://api.github.com/repos/frxncyyy/nova`

| 项 | 值 |
|---|---|
| 全名 | `frxncyyy/nova` |
| 默认分支 | `main`（**唯一分支**） |
| HEAD | `a9cc1b0e83dbb9e46ed2e8461c1ce703b6fa3fb1` |
| 当前 tag | `v1.0.0`（**唯一 tag**） |
| 最新 release | `NOVA 1.0.0`，published `2026-12-02T15:46:37Z` |
| 仓库创建 | `2026-11-21T09:34:06Z` |
| 最后 push | `2026-12-02T16:54:43Z` |
| star / fork / issue | 86 / 13 / 18（全部 open） |
| 体积 | 6774 KB |
| License | `NOASSERTION`（README 自述 MIT + Commons Clause，`repo/README.md:314`） |
| topics | custom-firmware, film-simulation, gx80, gx85, lumix, lut, panasonic |

### 2.2 全部 commit（共 6 个，"最近 30 个"实际只有 6 个）

公开历史被**压平**过一次：根 commit `3145bec` 的 `parents` 为空数组，仓库 2026-11-21 才创建。所以我们看不到 11-21 之前的演进。

| # | SHA | 提交说明 | 作者日期 |
|---|---|---|---|
| 1 | `a9cc1b0` | Native NOVA Installer & Webcam apps, Remove NOVA, Film WB, firmware 1.3 status; docs and site updated | **2026-11-24** |
| 2 | `63ce07e` | Run the website deploy only on demand until Pages is enabled | 2026-11-21 |
| 3 | `385391e` | Add project website for GitHub Pages and its deploy workflow | 2026-11-21 |
| 4 | `e17bdb4` | Add README, user guide, logo and screenshots | 2026-11-21 |
| 5 | `f54484e` | Add first-time installer and release tooling | 2026-11-21 |
| 6 | `3145bec` | Add NOVA source, generators, simulator, tests and developer tools（根 commit） | 2026-11-21 |

**有没有 2026 年的新提交？** 有，但全部落在 `2026-11-21 ~ 2026-11-24`（提交时间 `2026-12-02T16:54:40Z`）。**2026-12-02 之后零提交**，距本次调研已 6 天无动静。

**有没有提 GX9 / GX85 / 新机型？**

- commit 说明：**完全没有**提 GX9。最后一条只提 "firmware 1.3 status"、"Film WB"、"Native Installer"
- GX85：commit 里没单独提，但 tag 说明与 README 把 GX85/GX7 Mk II 列为已支持（同日同固件）
- 新机型：**无任何新机型代码**；`topics` 只到 `gx85`

### 2.3 issues（18 个，全部 open，无一个关闭）

与"移植/机型"直接相关的：

| # | 标题 | 作者 | 日期 | 备注 |
|---|---|---|---|---|
| **#5** | Any plan to support gx9? | hxhc | 2026-12-04 | 1 条评论（lmsccc 附和）—— **作者未回** |
| **#10** | gx9 please | xwx-maker | 2026-12-05 | 3 条评论（+1 / +1 / +1 please）—— **作者未回** |
| #15 | G100D request | stevodotorg | — | 另一个机型请求 |
| #7 | cn: Chinese (zh-CN) as a drop-in add-on, with an on-demand glyph cache | EDTmagiclab | — | **与我们的中文语言包直接相关** |
| #8 | installer: Japanese GX7MK2 card naming, and Chinese for the installer itself | EDTmagiclab | — | 卡文件名本地化 |
| #11 | Fix GX85: write the card firmware file as GX85_Vxx.bin | KasperLuna | — | GX85 卡文件名 bug |
| #17 / #18 | [GX85] Open Gate 4:3 …窄化 aspect hook / 显示高度 tramp | Elaina0510 | — | **GX85 上的显示平面/高度 tramp 正在推进** |
| #13 / #14 / #6 / #9 | GX85 关机、电量、Film 设置、Bloom | Xerpocalypse 等 | — | GX85 一批 open bug |
| #1 / #2 / #3 / #4 / #12 / #16 | 卡文件名 / 启动 / 中文 / Android / region-unlock 文档 | — | — | |

**结论**：X9 有明确需求（5+ 用户），但上游一行 GX9 代码都没有，作者也未表态。**我们不能等上游，必须自己移植。**

---

## 3. 机型支持范围

`repo/README.md`：

- `:9` — "Film looks, Real-Time LUTs and cinema video for the Lumix **GX80 / GX85 / GX7 Mark II**"
- `:29` — "NOVA is a free add-on for the Panasonic Lumix **DMC-GX80** (also sold as **GX85** and **GX7 Mark II**)"
- `:309` — "NOVA was designed and tested for the **Lumix DMC-GX80** and its regional twins, the **GX85** and the **GX7 Mark II**"
- `:219-220` — 只支持固件 **1.2 和 1.3**

即：**同一台机器的三个区域型号（GX80=欧洲、GX85=北美、GX7 Mk II=日本），不是三个机型**。GX9 完全不在支持范围。

---

## 4. 我们 `repo/` vs 上游：文件级差异

### 4.1 全量 blob 比对（最硬的证据）

取 `https://api.github.com/repos/frxncyyy/nova/git/trees/a9cc1b0...?recursive=1`（388 个 blob），对本地每个文件算 `git hash-object` 并比对：

```
upstream blobs      : 388
identical           : 388
DIFFERENT           : 0
MISSING locally     : 0
LOCAL EXTRA files   : 3   （全是 .pyc 编译副产物）
```

本地多出的 3 个文件都是 Python 缓存，无意义：

- `developer/tools/port13/__pycache__/extract_addrs.cpython-314.pyc`
- `developer/tools/port13/__pycache__/fwreloc.cpython-314.pyc`
- `installer/gx80inst/__pycache__/aes5.cpython-314.pyc`

关键文件抽样（全部 OK）：

| 文件 | 本地 sha | 上游 sha |
|---|---|---|
| `developer/src/hud.c` | `c6cd93b7b042` | `c6cd93b7b042` |
| `developer/src/disp.c` | `572586625d6a` | `572586625d6a` |
| `developer/src/ovl.c` | `1e673304f3ec` | `1e673304f3ec` |
| `developer/src/pages.c` | `0106887d3d0e` | `0106887d3d0e` |
| `developer/src/menu.c` | `d2b65380f427` | `d2b65380f427` |
| `developer/src/ui.c` | `da971d0dec65` | `da971d0dec65` |
| `developer/src/feat.c` | `a3eee21841cf` | `a3eee21841cf` |
| `developer/src/g9menu.h` | `66f8ae4eda8b` | `66f8ae4eda8b` |
| `developer/docs/ENGINEERING-NOTES.md` | `b3a4e04f2690` | `b3a4e04f2690` |
| `README.md` | `09011a965cfc` | `09011a965cfc` |

旁证：`repo/developer/src/` 下的源码文件 mtime 均为 `Dec 3 00:54`，正好等于 HEAD 的 committer 时间 `2026-12-02T16:54:40Z` + 8h（`repo/` 顶层目录与 `README.md` 因拷贝/解包被改成 `Dec 5 01:42`，时间戳不再可作准，**以 blob sha 为准**）。

### 4.2 结论

- **文件级差异清单：空。我们没落后任何改动。**
- 我们拿到的是**源码快照**（`repo/.git` 不存在），不是 git clone。
- 上游公开历史被压平过一次（根 commit 无 parent），所以我们**无法**从 `repo/` 或 GitHub 追溯 11-21 之前的演进——这一点对"评估上游活跃度"是盲区。

---

## 5. OSD / 叠层：上游是怎么做的（本文核心）

上游用**两层**解决"屏幕归谁"：菜单打开时**夺屏**（`disp.c`），菜单关闭时**在固件帧上叠元素**（`hud.c` + `ovl.c`）。

### 5.1 第一层：`disp.c` — 屏幕所有权（freeze + mask + 原子交还）

设计写在 `repo/developer/src/disp.h:16-27`，原文模型：

> **OWN (NOVA menu)**: the swap funnel `0x964408` is frozen (returns the current index, swaps nothing): the displayed buffer F is never a GPU target again and never leaves the scan-out; NOVA draws only into F. The visibility applier forces planes A/B/C off and the UI plane on. Two plane-D source writers (`0x970f78`, `0x97249c`) are additionally pinned to F.
> **release**: … lets that one swap through, copies the new front into F …, and restores the firmware's visibility exactly (its own cached mask). So the screen goes from NOVA's frame to a complete firmware frame in one flip.

源码对应：

| 机制 | 位置 | 说明 |
|---|---|---|
| 唯一 swap 入口 | `disp.c:11-14` | `SWAP_SITE 0x964408`，原始字节 `{0x40,0x4a,0x70,0xb5}` 先校验再打补丁 |
| 6 个调用点分类 | `disp.h:35`、`disp.c:116-124` | `DSC_BEGIN/P RESENT/RESYNC × LCD/TV` —— 连绕过旧钩子的 frame-begin 路径也覆盖 |
| **plane 可见性总闸** | `disp.c:15-17` | `VIS_SITE 0x2b583c`（`bl 0x1b83a2`）——**所有 per-client visibility mask 的唯一 applier** |
| 关 A/B/C、开 UI plane | `disp.c:215-229` | `disp_vis_hook()`：`v[1]` 输出开时只留 UI plane；`v[3..6]` 置 0 关掉 A/B/C |
| plane-D 源地址钉住 | `disp.c:22/18-19` | `AVIO_PLANE_SetGfxDisplaySource` = `0xd027b`，两个写点 `0x970f78`/`0x97249c` remap 到 F |
| 夺屏 / 交还 | `disp.c:251` `disp_own()` / `disp.c:274` `disp_release()` | |
| 不变量（必须为 0） | `disp.h:45-50` | `v_shadow` / `v_swap` / `v_layer` / `v_srcpin` —— 任一非 0 表示"NOVA 持屏期间有外来像素上屏" |
| 看门狗 | `disp.h:54-57` | 无心跳 3 s 自动交还；release 1.5 s 超时回退 |

**这套设计的价值**：不是"跟固件抢着画"，而是**把帧交换冻住**，让扫描地址不动，然后自己画进那块不会再被交换的 buffer；退出时只放行**一个完整帧**并原子切回。所以**不会有半帧、撕裂、闪回**。

### 5.2 第二层：`hud.c` — 归属守卫合成器（"永不覆盖固件像素"）

`repo/developer/src/hud.h:6-27` 定义 "**exclusive-rect compositing**"：

1. **换帧钩子**：接在 `disp.c` 的 swap 漏斗上（`hud.h:7-12`），每次真交换前 `eglWaitClient(0x98b31f)`，把每个可见元素 sprite 拷进**即将上屏的 back buffer**，清 D-cache。→ 固件呈现的每一帧**本身就带着**我们的元素。
2. **自主刷新**：`hud_tick()`（NOVA 任务）直接把变化写进 **front（正在显示）** buffer。固件从不往 front 写，所以不需要重绘请求，也不受固件帧率影响（`hud.h:13-15`）。
3. **归属守卫**：写之前先判断这个矩形是谁的（`hud.h:16-19`，实现 `hud.c:117-124`）：

```c
enum { OWN_FREE = 0, OWN_OURS, OWN_NATIVE };
static int owner(hud_elem *e, u32 fb, int b, int x, int y, int w, int h)
{
    int zero; u32 hs = rect_hash(fb, x, y, w, h, &zero);
    if (zero) return OWN_FREE;                          /* 全透明 = 没人用，可占 */
    if (e->bunk[b] && ...) return OWN_OURS;             /* 上次被 swap 打断，内容还是我们的 */
    if (e->bw[b] && ... && e->bhash[b] == hs) return OWN_OURS;  /* 32 位哈希等于我们上次写的 */
    return OWN_NATIVE;                                  /* 别的像素 = 固件元素，让位 */
}
```

   拿到 `OWN_NATIVE` 就 `yield_until = now + 250`，**不画**（`hud.c:139`）。固件像素永远不被覆盖或混掉。
4. **布局**：元素只放在固件在当前显示样式下留空的区域（`hud_layout()` + 触摸区域记录），且 x/w 取 16 的倍数避免与固件共享 64 B cache line（`hud.h:20-22`）。
5. **像素格式**：sprite = OSD word `0xRRGGBBAA`，alpha 0 = 透出实时取景（`hud.h:26`）。

还有几个很实用的细节：

- **分块写 + swap 检测**：`hud.c:242-259` 按 `CHUNK_ROWS` 分块，每块持锁（关中断）写，中途发现发生 swap 就 `cut()` 标记 `bunk=1`（"内容是我们自己的但哈希未知"），下一帧重写。
- **双缓冲 sprite**（`nbuf=2`）防撕裂，`pub`/`seq` 发布。
- **`solid` 元素**：纯色块不占 sprite 内存（`hud.c:88`），"画面外压暗"和"安全框"就是靠这个做成 48 / 18 块碎片（`ovl.c:57-58`）。
- **统计**：`hud_stats` 里 `zields/skipped_*/mf_bad` 等，`mf_bad` "must stay 0"（`hud.h:74-77`）。

### 5.3 `ovl.c` — 叠层元素清单

`repo/developer/src/ovl.c:1-14` 列出全部叠层，且说明瘦身版（slim）砍掉了信息条、示波器、音频表：

| 元素 | 尺寸 / 数量 | 代码 |
|---|---|---|
| chip（启动信息 / look 名 / 提示） | 176 × 28 | `ovl.c:20-21`, `ovl.c:44` |
| 录制红框 | 18 段（5 上 + 5 下 + 4 左 + 4 右） | `ovl.c:22`, `ovl.c:51-55` |
| 画幅参考线 | 20 段（letterbox 2×10 或 pillarbox 2×8） | `ovl.c:118-141` |
| 画幅外压暗 | 最多 48 块纯色 tile | `ovl.c:24`, `ovl.c:60-89` |
| 安全框 | 最多 18 段纯色线 | `ovl.c:25`, `ovl.c:90-105` |

**"分片让位"是这个文件最漂亮的点**（`ovl.c:60-62`）：

> Each tile is its own HUD element, so a tile that would cover a native element (camera info, **AF frame**, touch icons) **yields alone and leaves a gap exactly there**: firmware pixels are never covered.

即：压暗区域碰到相机信息/AF 框/触摸图标时，**只有那一块让开**，压暗层在别处照常显示，缺口正好落在固件元素上。

### 5.4 布局表（GX9 必须整张重做）

`repo/developer/src/hud.c:262-288`，注释写明"layout table pb1 `0xb50cca`, decoded in tmp/dayHUD/layout/"：

```c
static const box NB_INFO[] = {
    {   8,   8, 706,  54 },   /* row 1: mode, stabiliser, metering, AF area, ..., battery */
    { 100,  62, 468,  54 },   /* row 2 */
    { 560,  62, 152,  54 },   /* row 2 right */
    {   8, 116,  64, 108 },   /* left column */
    { 648, 170,  64,  54 },
    {   0, 328, 112,  92 },   /* bottom-left stack incl. touch icon */
    { 160, 344, 400,  56 },   /* 消息 / 曝光表 / 拨盘引导 */
    { 584, 310, 120, 108 },
    {   8, 436, 704,  40 },   /* bottom row: Tv, Av, EC, ISO ... */
};
static const box NB_GAUGE = { 232, 216, 256, 48 };
```

另加运行时读的 **22 条触摸区域记录**（`hud.c:26-27/314-330`，`TOUCH_REC 0x03e035f0`，stride `0x254`），把逻辑坐标 360×240 换算成 720×480。

`hud_native_boxes()`（`hud.c:331-340`）= NB_INFO（信息开时）+ NB_GAUGE（水平仪开时）+ 触摸区，供 `hud_rect_free()` 判空位。

### 5.5 "focus point 抑制 / 关 OSD / 关网格" —— **上游没有这套东西**

这是我读完最该明确说的一点，避免走弯路。

**上游一处都没有**"disable overlay / 关 OSD / 抑制对焦点"的代码。全仓 grep `focus|af point|grid|visib` 在 `hud.c/disp.c/ovl.c` 的命中，全是**相反方向**：

| 需求 | 上游的实际做法 | 位置 |
|---|---|---|
| AF 框挡住我 | **让位**，不覆盖它 | `ovl.c:60-62`、`hud.c:117-124`（`OWN_NATIVE`） |
| 对焦区/触摸图标挡住我 | 从触摸记录读它的矩形，绕开 | `hud.c:314-339`（`code == 0x1001` 时跳过"触摸-AF 区=画面本身"） |
| 想看网格线 | 明说**用相机自带的** Guide Line / Center Marker，NOVA 不自绘 | `pages.c:204` help 原文：`"…thirds and centre mark: use the camera's Guide Line / Center Marker"` |
| 想压暗画幅外 | 自己画 tile，但碰到固件元素逐块让位 | `ovl.c:60-62` |
| 只有"真的关掉别人的层"的地方 | plane **A/B/C**（直方图 / 水平仪 / 色彩表叠层）的 visibility mask | `disp.c:15-17/215-229` |

也就是说，上游的哲学是 **"我永不覆盖固件像素"**，而不是 **"我把固件像素关掉"**。唯一的"关"是关硬件 plane A/B/C（那是图显管道，不是 AF 框）。

**对 GX9 的含义**：
- 如果 GX9 移植的诉求是"我的 UI 别被相机 OSD 盖掉" → 上游的**归属守卫 + 让位**是正解，可直接搬。
- 如果诉求是"把相机的 OSD/AF 框**彻底隐藏**" → **上游没有现成做法**，得自己动固件绘制路径（这是上游刻意回避的路线，因为一旦覆盖就可能撞上固件重绘/时序问题）。我们现有的 `port/gx9/hookdraw` 用的是"冻住交换"，天然不会盖固件像素，所以两者不冲突——但也要接受"相机自己的信息条还在画面上"。

### 5.6 像素格式与几何：GX9 天然兼容

| 项 | 上游 GX80 | 我方 GX9 | 结论 |
|---|---|---|---|
| OSD word | `0xRRGGBBAA`（`gfx.c:16-17`，alpha 0 = 透） | 同（`port/gx9/navv3/navanav.c:376`、`port/gx9/nova_min/nvdraw.c:67`） | **完全一致** |
| 渲染颜色 | `0xAARRGGBB`，经 `g_to_osd()` 转 | 同（`port/gx9/nova_ui/nvui.c:11` 引用 `gfx.c:362`） | **一致** |
| 设计栅格 | `SCR_W 720 / SCR_H 480`（`plat.h:4-5`） | 同（`port/gx9/navv3/plat_gx9.h:25-28`：720 宽窗口在 1280×720×4、stride 5120 B 的 scan-out 里） | **一致**（但 GX9 **可见 raster/stride 未实测**，见同文件注） |
| `gfx.c` 依赖 | 0 个固件地址 | 已**原样编译**（`port/gx9/nova_ui/nvui.c:5`） | **已证明可搬** |

---

## 6. `pages.c` 的菜单项模型：照搬要哪些字段

### 6.1 `item` 结构：13 个字段（`repo/developer/src/menu.h:6-11`）

```c
enum { IT_TOGGLE, IT_CHOICE, IT_INT, IT_ACTION, IT_SUB, IT_INFO, IT_HEADER };   /* menu.h:3 */
enum { FL_EXP = 1, FL_RESEARCH = 2, FL_DANGER = 4, FL_LIVE = 8, FL_NEW = 16 };  /* menu.h:4 */

typedef struct item {
    const char *label;                 /* 行标题（经 tr() 翻译） */
    u8 type, flags;                    /* type 见上枚举；flags 见上枚举 */
    i16 icon;                          /* 图标 id；IT_HEADER 用 -1 */
    int *val;                          /* 值指针：IT_TOGGLE/CHOICE/INT 的存储位置 */
    const char *const *choices;        /* IT_CHOICE 的字符串表 */
    int nch;                           /* choices 个数 */
    int min, max, step;                /* IT_INT 范围与步长 */
    const char *unit;                  /* IT_INT 后缀（"%", "Hz"…） */
    void (*changed)(struct item *);    /* 值改变回调 */
    const struct page *sub;            /* IT_SUB 的子页 */
    const char *help;                  /* 右侧预览卡的帮助文本（可 NULL） */
    const char *(*info)(struct item *);/* IT_INFO/IT_ACTION 的动态值文本 */
} item;                                /* 共 13 项 */
```

### 6.2 `page` 结构：5 个字段（`menu.h:12-13`）

```c
typedef struct page {
    const char *title;  i16 icon;  item *items;  int n;
    void (*side)(const struct page *, int sel, int x, int y, int w, int h);  /* 右侧面板绘制回调 */
    const char *sub;   /* 标题下副标题（后加，可省） */
} page;
```

**这两个结构就是"全套"**。GX9 要照搬，只需要：

1. 一个 720 宽的 band buffer（我们已有：`port/gx9/navv3/navanav.c:294` `band_buf[SCR_W*BAND_H]`，138,240 B，`BAND_H 48`）
2. `gfx.c`（已原样编译）
3. `tr()`（`i18n.h:8`）——若暂时单语，给个 identity 即可（我方 `port/gx9/nova_ui/nvui.c:16` 已这么做）

### 6.3 渲染与交互路径（`menu.c`，1420 行）

| 环节 | 位置 | 行为 |
|---|---|---|
| 值文本 | `menu.c:117-122` | `info()` 优先；`IT_TOGGLE`→"On/Off"；`IT_CHOICE`→`choices[clamp(val)]`；`IT_INT`→带符号 + unit |
| 改值 | `menu.c:126-131` | toggle 取反；choice 环形 `(val+d+nch)%nch`；int 按 step 夹到 [min,max] |
| 激活 | `menu.c:435-441` | `IT_ACTION` 若带 `FL_DANGER` 或标签含 "restore default" → **先弹确认**；`IT_SUB` → push 子页；`IT_INT` 触摸 → 开调值面板 |
| choice 大于 3 项 | `menu.c:437` | `nch<=3` 直接轮转；否则 `open_picker()` 开选择器（网格/列表） |
| 选择器 | `menu.c:402-413` | 按 `choices` 最长项算宽；选中写回 `*val` 并回调 `changed` → 保存 |
| 行渲染 | `menu.c:898-946` | `IT_HEADER` 只画表头；toggle→`ui_switch`；int→滑杆；choice→当前值；sub/action→箭头；info→右对齐文本 |
| 预览卡 | `menu.c:929-946` | 无值时显示 "Open"/"Run"；choice 显示**当前项前后各 2 个共 5 个**选项（`menu.c:932-935`）；`IT_SUB` 列子页前 4 行；最后按行数画 `help`（`menu.c:946` `ui_wrap`） |
| 键位提示 | `menu.c:878` | 按 type 生成 "Toggle/Step/Change/Choose/Run/Open" |
| 分页标签 | `pages.c:277` | `TABS[] = {Looks, Video, Exposure, Focus, Overlays, Interface, Tools, About}`，8 页 |

### 6.4 照搬时要注意的坑

1. **`G9P_*_ITEMS` 宏**（`pages.c:209/212/238/259`）来自 `g9menu.h:37-53`，是 **G9 固件移植件**（`g9_*.c`，G9 的 RAF 文件）。我们可以保留宏、清空内容，或换成 GX9 自己的项。
2. **`choices` 是 `const char *const *`**——语言切换不能改字符串指针数组（`pages.c:223-227` 的 `Language` 项是特例，用可变 `lang_choices` 数组）；翻译走 `tr()` 在渲染时查表。我方做中文要注意这点。
3. **`info()` 返回静态 buffer**（`pages.c:81` `inf_count`、`:143` `inf_variant`）——被多处引用时不要重叠使用。
4. **`FL_RESEARCH`**：标了就不显示选项列表（`menu.c:932` 排除），但行还在。适合"知道有、还没实现"的占位。
5. 侧栏回调 `side()` 可以很重（`pages.c:35-67` 的 `curve_panel` 算 240 点曲线并做了 FNV 缓存），GX9 上注意别每帧重算。

---

## 7. 不能搬的根因：`map/` 目录不存在

`repo/developer/src` 里被代码注释引用的 `map/*.md` 共 **24 篇、87 处引用**（`grep -rhoE 'map/[a-z0-9-]+\.md'` 实测），但 **`repo/` 里没有 `map/` 目录**。

官方在 `repo/developer/DEVELOPERS.md:437` 明确说明：

> | Research notes (`map/*.md`, referred to in code comments) | internal reverse-engineering notes, **not published in this repository** |

被引用的就是移植最关键的那几篇（按引用次数）：

| 文件 | 引用次数 | 内容（从代码注释推断） |
|---|---|---|
| `map/webcam.md` | 11 | USB 摄像头 |
| **`map/native-overlays.md`** | **8** | **OSD 叠层：机制 §1、布局 §3** |
| **`map/display-ownership.md`** | **7** | **屏幕所有权：§1-2 模型、§6 USB 符号表** |
| `map/system-api.md` | 6 | 固件 API |
| `map/natmenu-fix.md` | 6 | 原生菜单桥 |
| **`map/g9-ports.md`** | **5** | **G9 移植件（g9_*.c）** |
| `map/photo-style-apply.md` / `native-theme2.md` / `grain-stage.md` / `expo-timing.md` | 4 each | 各子系统 |
| **`map/ui-osd-drawing.md`** | **2** | **UI/OSD 绘制** |
| `map/port-v13-feasibility.md` / `native-menu-model.md` / `g9-reference.md` … | 1-3 | 其余 |

**后果**：`hud.c` / `disp.c` 里的每一个魔数（`0x964408`、`0x2b583c`、`0x03e035f0`、`0x03dfc1ac`、`NB_INFO[]` 表）**都没有公开的取证过程**。我们只能看到"结论"，看不到"怎么测出来的"。这对 GX9 意味着：

- 机制（状态机、归属守卫、freeze/mask/hand-back）→ **可以照搬**
- 地址、记录布局、布局表 → **必须自己在 GX9 上重测**，不能从上游推导

另外 `DEVELOPERS.md:429-440` 还列出：固件镜像/解密固件/RAM dump 不提供；SD loader 只有 blob 无源码；`live/nova.py` USB 工具不提供。

---

## 8. 可搬清单

### A 类：能直接搬（0 改动或近 0 改动）

**前提**：需要一个 720 宽的 band buffer + `tr()`（可先 identity）。我方两者都有。

| 文件 / 函数 | 行数 | 为什么能直接搬 | 我方现状 |
|---|---|---|---|
| `developer/src/gfx.c` + `gfx.h` | 374 / 79 | **0 个固件地址**，只依赖 `plat.h` 的类型与 `SCR_W/SCR_H`。`g_to_osd()` 的 `0xAARRGGBB→0xRRGGBBAA` 与 GX9 一致（`gfx.c:16-17`、`gfx.h:11`） | **已原样编译**（`port/gx9/nova_ui/nvui.c:5`） |
| `developer/src/ui.c` + `ui.h` | 359 / 65 | 纯绘制/动画/命中测试，无固件地址 | **尚未搬全**。我方 `port/gx9/navv3/ui.c` 是另写的单页渲染器（582 行），只重造了 `chev/wrap/caption/keycap_w/hints/top_bar/row/preview`。上游这 40 个控件可补：`ui_switch`(:323) `ui_slider_big`(:337) `ui_stepbtn`(:331) `ui_bubble`(:346) `ui_scrollbar`(:352) `spring_step`(:23) `ease_out`(:39) `ease_in_out`(:40) `ui_toast_show/_draw/_active`(:194-196) `ui_iris`(:209) `ui_hits_*`(:235-255) `ui_pill_button`(:186) `ui_status_bar`(:62) `ui_wordmark`(:47) `ui_dots`(:117) `ui_icon`(:137) |
| `developer/src/theme2.c` + `theme2.h` | 360 / 55 | 纯主题，`theme2_layout.inc` 是常量 | 未搬（我方 accent 是自写） |
| `developer/src/menu.c` | 1420 | **不 include disp.h、不调 `disp_own`**（grep 证实只有 `disp.c`/`fw.c`/`hud.c` 调）。只 include `menu.h/i18n.h/lutc.h/ui.h/can.h/feat.h/lutgroups.h/s9menu.h`。纯"画 band + 读键" | 未搬（我方是 navv3 自写状态机） |
| `developer/src/pages.c` | 294 | 纯内容表（8 页 8 tab）。**唯一要处理的是 `G9P_*_ITEMS` 宏**（见 §6.4） | 部分搬运（我方借了 Overlays 3 行） |
| `developer/src/i18n.c` + `i18n.h` | 122 / 15 | 语言包加载：`NOVALANG.BIN`，`I18N_DIRENT 44` 字节目录项，8 套 glyph pack（`i18n.h:6-7`） | **我方已有中文**（`port/gx9/cjk/lang/zh.txt`），机制不同，可对照 #7 issue |
| `developer/gen/mklang.py` | — | 纯 Python 生成 `NOVALANG.BIN`，不碰固件 | 可直接用 |
| `developer/lang/*.txt` | — | 翻译源（`en.txt`/`de.txt`），纯文本 | 可作中文包模板 |
| `developer/src/assets.c` + `assets.h` | 715 KB / 3594 B | 字体/图标数据（4-bit RLE glyph），数据文件 | 部分可用（我方 cjk/fonts 自备） |
| `developer/src/can.c` + `can.h` | 484 / 129 | 图案/画布（`can_ramp` 等），纯软件 | 未搬 |
| `developer/src/fmt`/`s_cat`/`fmt_int`/`fmt_hex` | `menu.h:28` | 小工具函数 | 已有等价 |

### B 类：需要改（机制可搬，地址/表必须重测）

| 文件 / 函数 | 为什么"要改" | GX9 侧工作量 |
|---|---|---|
| **`developer/src/hud.c`**（476 行） | 全部固件事实硬编码在 `hud.c:15-29`：`OSD0 0x0564cd00`、`OSD1 0x059d0d00`、`OSD_STRIDE 5120`、`SCRTAB 0x03dc3058`、`SHADOW_D 0x01d93640`、`TVSCREEN 0x03c0543c`、`UI_APP 0x01d6dbd4`、`UI_SCREEN 0x01d6dba0`、`UI_MSG 0x01d6dbaa`、`EGL_WAIT_CLIENT 0x98b31f`、`DC_CLEAN_INV 0x434028`、`TOUCH_REC 0x03e035f0`、`D_BASE 0x03dfce90`、`DISP_MODE` | 中-大。**机制全留**（owner/hash/yield/chunked write/solid），换地址 + 重做 `NB_INFO[]` 布局表 + 22 条触摸记录读数。我们已有 swap 漏斗与 OSD 双缓冲地址 |
| **`developer/src/ovl.c`**（169 行） | 依赖 `hud.c` + `cfg`（`guide_dim/guides/safe/rec_frame2`）+ `feat_draw_chip` | 小。逻辑几乎可整段照抄，只要 `hud_*` API 一致 |
| **`developer/src/disp.c`**（347 行） | 4 个 patch 点全是 GX80 地址：`SWAP_SITE 0x964408`、`VIS_SITE 0x2b583c`、`SRC_SITE0 0x970f78`、`SRC_SITE1 0x97249c`；`disp_stats` 里 9 个 RAM 地址。我方 `port/gx9/navv3/plat_gx9.h:21-22` 已判定 **"14 个地址，9 个是 RAM（REFUSE）"**，明确**不属于最小移植** | 大。但**状态机值得照搬**：`DISP_STOCK/FREEZING/OWN/RELEASING`、freeze→mask→原子交还、`violations==0` 的四条不变量、3 s 看门狗。我方 `port/gx9/hookdraw/hookdraw.c:1-30` 已实现 swap 抑制（GX9 漏斗 `0x0480A442`）并**明确记录缺口**：plane A 的 visibility applier 本体已解析（`0x0407F9AA`），但**记录布局未实测** |
| **`developer/src/planepin.c`（我方）** | 对应上游 `disp_vis_hook()` 的 GX9 版本 | 已做（`port/gx9/planepin/planepin.c:1-20`，stub 在 `0x03E9F0C8`/`0x03E9F0E4`）。**缺的就是记录布局实测** |
| `developer/src/menu.c` 的 `menu_open/close` | 菜单开关时要 `disp_own()`/`disp_release()`，这步在 `fw.c` 里 | 小（我方 navv3 已有等价流程） |
| `developer/src/feat.c`（1393 行）/ `expo.c` / `cube.c` / `lut3d.c` / `lutc.c` | 图像引擎钩子、LUT 表替换，全是 GX80 固件地址 | 大。我方目前没到这一步 |
| `developer/src/g9_*.c`（14 个文件，约 4000 行） | **G9 固件**移植件（`g9menu.h:1` "G9 feature ports (src/g9_*.c, map/g9-ports.md)"）：AE/夜视/AF scope/Fn/评分/文件夹/相机设置/颗粒 | 不能直接用（G9 ≠ GX9），但**器件分层与 `g9_*_changed` 回调模式可参考** |
| `developer/src/s9menu.c`（1169 行）+ `natmenu.c`（351）+ `natmenu_table.inc`（58 KB） | 158 个原生菜单项 / 145 个设置，表来自 **GX80 固件页表** | 大。**不建议现在碰** |
| `developer/src/fw.c`（616 行） | 任务主循环、`nova_band()` 138 KiB band buffer、启动流程 | 中。我方已有自己的 boot/hook 链 |
| `developer/gen/*.py`（除 mklang） | 生成器，但 `mks9data.py`/`s9picto.py` 依赖 S9 固件数据 | 逐一看 |

### C 类：不能搬

| 对象 | 原因 | 证据 |
|---|---|---|
| **`map/*.md`（24 篇）** | 上游明确"不公开"：internal reverse-engineering notes | `DEVELOPERS.md:437` |
| 固件镜像 / 解密固件 / RAM dump | Panasonic 代码 + 单机内存，需自备 | `DEVELOPERS.md:431` |
| 签名固件包 | 从不分发，安装器在用户机器上用官方文件现做 | `DEVELOPERS.md:432` |
| SD loader **源码** | 只发布编译后的 blob（`installer/project/loader/`） | `DEVELOPERS.md:433` |
| PC 端 USB 开发工具（`live/nova.py` loader、诊断） | 依赖研究树，不公开 | `DEVELOPERS.md:438` |
| `tools/port13/*`（v1.2→v1.3 地址重写器） | GX80 专用地址表（`addrmap_v12_v13.tsv`），与 GX9 无关 | `DEVELOPERS.md:379-390` |
| `installer/project/keys/gx80_custom_p256.json` | 项目共用签名 key，只对装有 NOVA 的 GX80 系有效；**GX9 固件包签名链不同，不能假设可用** | `DEVELOPERS.md:434` |
| 任何 GX80 绝对地址常量（`0x964408`、`0x2b583c`、`0x0564cd00`…） | 换机必换值 | 见 B 类 |
| `webcam/`（PyInstaller 应用）、`app/`（Avalonia 安装器）、`site/` | 与相机端移植无关 | — |

---

## 9. 是否值得升级上游版本

**不值得升级——因为已经在最新。**

```
repo/ 388 个文件 ≡ 上游 a9cc1b0 388 个文件（sha 逐一相同）
tags: v1.0.0 = 当前 HEAD
branches: 只有 main
```

但仍建议**保持订阅**（不是升级代码，是盯 issue），理由：

| 上游动态 | 对我们的价值 |
|---|---|
| **#17 / #18 [GX85] Open Gate 4:3** — 正在讨论"窄化 aspect hook 到 standby"、"加显示高度 tramp"、"naive aspect hook 会冻住实时取景" | **直接命中我们的痛点**：GX9 上做显示平面/高度改写时的失败模式（冻屏），上游已经在 GX85 上踩过。等他们给出结论，能省我们一轮试错 |
| **#7 cn: Chinese drop-in + on-demand glyph cache** | 我们正在做中文包。这条讲"按需字形缓存"，可能比我们的方案更省 RAM |
| #11 GX85 卡文件名 `GX85_Vxx.bin` | GX9 卡文件名（`GX9_Vxx.bin`?）很可能同样踩这个坑 |
| #1 / #2 / #3 启动失败 / 冻屏 | 启动/冻屏类问题的排查线索 |

建议：**每个 release / 每月查一次 issue**，重点看 #17/#18 是否合并出代码。一旦上游给出 GX85 open gate 的显示平面方案，立刻评估能否套到 GX9。

---

## 10. 最值得搬的三样

### 第 1 名：`hud.c` 的**归属守卫**（owner / hash / yield）

`repo/developer/src/hud.c:117-146`

- **是什么**：每个元素 × 每个 buffer 存 `{bx,by,bw,bh,bhash,bunk}`；写之前用 FNV-1a 哈希判断"这块现在是谁的"；`OWN_NATIVE` 就让位 250 ms，绝不覆盖固件像素。
- **为什么最值**：这是**唯一能同时满足"我们要画"和"固件也在画"**的方案，而且**不依赖固件内部结构**——纯靠像素哈希，天然对各机型通用。
- **GX9 落地**：只需把 `OSD0/OSD1/OSD_STRIDE` 换成 GX9 实测值，`owner()` / `rect_hash()` / `rows_write()` / `compose_in()` / `erase_in()` 可近乎逐行照抄。我们 `hookdraw` 已经证明能在 GX9 上冻住交换，正好缺这一层。

### 第 2 名：`ovl.c` 的**分片让位**（每片独立 yield）

`repo/developer/src/ovl.c:60-73`（`tiles()`）

- **是什么**：把"压暗画幅外"拆成最多 48 块纯色 tile，每块**自己是一个 HUD 元素**，碰固件元素时只有那一块让开，缺口正好落在相机信息/AF 框/触摸图标上。
- **为什么值**：解决了"叠层一定被固件元素切碎"这个视觉难题——不是躲开整片区域，而是**像素级共存**。且纯色 tile **不占 sprite 内存**（`hud.c:88` `solid`）。
- **GX9 落地**：`tiles()` 是纯几何函数，`hud_add_solid` 是通用 API，几乎零改动。

### 第 3 名：`pages.c` + `menu.c` + `ui.c` 的**item 模型与渲染链**

`repo/developer/src/menu.h:3-13`（13 字段 item / 5 字段 page）+ `menu.c:435-441 / 898-946`（激活 + 行渲染 + 预览卡 + help）+ `ui.c`（40 个控件）

- **是什么**：一张 13 字段的声明式表，就把 toggle / choice / int / action / sub / info / header 七种行、值列表、帮助文本、预览卡、picker、键位提示全部驱动起来。
- **为什么值**：**零固件依赖**。`menu.c` 不 include `disp.h`、不调 `disp_own`（grep 证实只有 `disp.c`/`fw.c`/`hud.c` 调）。给它一个 `g_band(buffer, y0, 48)` 就能跑。
- **GX9 落地**：最高 ROI。我们现在的 `navv3` 是自写状态机 + 单页渲染；改成这套表驱动后，**加一个菜单项 = 加一行结构体**，而不是改状态机。上游 `ui.c` 的 40 个控件（开关/大滑杆/步进按钮/keycap/气泡/滚动条/spring/toast/iris/hit 注册）也可一并补齐，省掉我们自己造轮子。

---

## 11. 一句话结论

> **上游没有比我们新（388/388 文件逐一相同，`repo/` 即 HEAD `a9cc1b0`），不需要升级；OSD/叠层上游有全套现成做法（`disp.c` 冻帧夺屏 + `hud.c` 归属守卫 + `ovl.c` 分片让位），但上游刻意"永不覆盖固件像素"、没有"关 OSD/抑制 AF 框"的开关，且地址级证据 `map/*.md` 未公开——所以机制可以整套照搬，地址必须自己在 GX9 上重测，最值得搬的三样是 hud.c 的归属守卫、ovl.c 的分片让位、pages.c+menu.c+ui.c 的声明式菜单模型。**

---

## 12. 证据索引

### 本地文件（`repo/` 为上游只读副本）

| 主题 | 位置 |
|---|---|
| 机型支持 | `repo/README.md:9, 29, 309`；固件 1.2/1.3 `:219-220` |
| 上游真实地址 | `repo/README.md:35, 327` |
| item / page 结构 | `repo/developer/src/menu.h:3-13` |
| 菜单内容表 | `repo/developer/src/pages.c:198-205`（Overlays）、`:277`（TABS）、`:209/212/238/259`（G9P 宏） |
| 行渲染 / help / 预览卡 | `repo/developer/src/menu.c:117-131, 402-413, 435-441, 878, 898-946` |
| HUD 机制总述 | `repo/developer/src/hud.h:1-27` |
| 归属守卫 | `repo/developer/src/hud.c:115-146` |
| HUD 固件地址 | `repo/developer/src/hud.c:15-29` |
| HUD 布局表 | `repo/developer/src/hud.c:262-288` |
| 触摸区域读取 | `repo/developer/src/hud.c:314-340` |
| 叠层元素 | `repo/developer/src/ovl.c:1-14, 57-58, 60-73, 118-141` |
| 屏显所有权模型 | `repo/developer/src/disp.h:16-27`；不变量 `:45-50` |
| 所有权 patch 点 | `repo/developer/src/disp.c:11-36`；`disp_vis_hook` `:215-229`；`disp_own` `:251`；`disp_release` `:274` |
| 像素格式 | `repo/developer/src/gfx.c:16-17`；`repo/developer/src/gfx.h:7-11` |
| 栅格常量 | `repo/developer/src/plat.h:4-5` |
| i18n | `repo/developer/src/i18n.h:1-15` |
| UI 控件 API | `repo/developer/src/ui.h:1-65` |
| G9 移植件 | `repo/developer/src/g9menu.h:1-53` |
| `map/` 未公开 | `repo/developer/DEVELOPERS.md:437`（§13 表） |
| 显示所有权说明 | `repo/developer/DEVELOPERS.md:196-206`（§5.3） |
| 不提供固件/loader 源码 | `repo/developer/DEVELOPERS.md:431-433` |

### 我方移植现状

| 主题 | 位置 |
|---|---|
| swap 抑制（GX9 漏斗 `0x0480A442`）| `port/gx9/hookdraw/hookdraw.c:1-30` |
| plane A 记录布局**未实测**的自述 | `port/gx9/hookdraw/hookdraw.c:22-27` |
| plane 钉住（GX9） | `port/gx9/planepin/planepin.c:1-20` |
| `disp.c` 判定"小 14 地址 / 9 RAM" | `port/gx9/navv3/plat_gx9.h:20-22` |
| 栅格与 stride 未实测的自述 | `port/gx9/navv3/plat_gx9.h:24-28` |
| `gfx.c` 已原样编译 | `port/gx9/nova_ui/nvui.c:5-16` |
| band buffer | `port/gx9/navv3/navanav.c:294`（`BAND_H 48` 见 `:125`） |
| OSD 格式一致 | `port/gx9/navv3/navanav.c:376`；`port/gx9/nova_min/nvdraw.c:67` |

### URL

- 错误仓库（404）：`https://api.github.com/repos/niuiic/nova/commits?per_page=30`
- 真上游：`https://github.com/frxncyyy/nova`
- HEAD commit：`https://github.com/frxncyyy/nova/commit/a9cc1b0e83dbb9e46ed2e8461c1ce703b6fa3fb1`
- release：`https://github.com/frxncyyy/nova/releases/tag/v1.0.0`
- commits API：`https://api.github.com/repos/frxncyyy/nova/commits?per_page=30`
- branches API：`https://api.github.com/repos/frxncyyy/nova/branches`（返回 1 条：`main`）
- tags API：`https://api.github.com/repos/frxncyyy/nova/tags`（返回 1 条：`v1.0.0`）
- issues：`https://api.github.com/repos/frxncyyy/nova/issues?state=all&per_page=100`
- GX9 请求：#5 `https://github.com/frxncyyy/nova/issues/5`、#10 `https://github.com/frxncyyy/nova/issues/10`
- 中文相关：#7 `https://github.com/frxncyyy/nova/issues/7`
- GX85 显示平面：#17 `https://github.com/frxncyyy/nova/issues/17`、#18 `https://github.com/frxncyyy/nova/issues/18`
- tree（全量比对用）：`https://api.github.com/repos/frxncyyy/nova/git/trees/a9cc1b0e83dbb9e46ed2e8461c1ce703b6fa3fb1?recursive=1`

### 临时文件（`out/webfetch/`）

`repo.json`、`commits`（内联）、`branches.json`、`tags.json`、`contents_docs.json`、`contents_developer_docs.json`、`issues_all.json`、`issue_5.json`、`issue_10.json`、`issue_11.json`、`issue_15.json`、`issue_5_comments.json`、`issue_10_comments.json`、`tree.json`
