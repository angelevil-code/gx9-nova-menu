# NOVA-GX9 · 移植 NOVA 自己的显示路径（T130）

> 生成：2026-12-06 · 角色：nova-display-port
> 只读输入：`repo/developer/src/{disp.c,fw.c,gfx.c,gfx.h,plat.h,disp.h,hud.c,native.c}`、
> `out/gx9_port/gx9_addrmap_final.tsv`、`port/gx9/sdk/gx9.h`、`out/equivalents.json`、
> `reports/{nova-minimal.md,osd-hunt.md,display-dump.md,plane-present.md,surface-hunt.md}`
> 写出（仅这几处）：`port/gx9/nova_min/{plat_gx9.h,plat_gx9.c,nvdraw.c,nvdraw.ld,build_nvdraw.sh,check_nvdraw.py,test_nvdraw_unicorn.py}`、
> 构建证据 `port/gx9/nova_min/out/nvdraw/**`、`out/GX9LDR_NOVADRAW.BIN`、本文件。
> **未改** `repo/`、`build/gx9/tree`、`_todo.json`、任何既有报告或产物。
> 标注：`[O]` 直接观测、`[D]` 机械推导、`[I]` 推断/假设。

---

## 0. 一页纸

| 问题 | 答复 |
|---|---|
| **NOVA 的显示链搞清没有** | **搞清了**，源码级逐段列出（§1）：`render()` 按 band 调 `g_band`→画→`g_present`→`dcache_clean`。**上屏这一步没有任何"提交/翻转"API**——写的就是扫描输出正在读的那块内存，`dcache_clean` 之后最多一个刷新周期就出现在屏上。 |
| **哪些地址有 GX9 对应物** | **13 个代码地址全部解析**（swap 漏斗、swap 返回点、两个 plane 源写点、可见性 applier 的调用点+本体、lock13 两半、`egl_wait_client`、`plane_set_source`、`dcache_clean`、clean+invalidate、UI 任务站点）+ 7 个平台函数（fs/sys_ticks/dly_tsk…）。见 §2。 |
| **数据地址（帧缓冲/屏幕表）** | 地址映射表里仍是 **REFUSE**（`ram` 区 423 行只有 1 行 high），但兄弟任务已给出**高置信候选** `[D]`：`SCR_LCD 0x07F98248` → 表面记录 `0x07F98198` → 缓冲 `0x09A2C800` / `0x09DB0800`（`reports/surface-hunt.md`，2026-12-06）。本载荷把这三层都做成**只读取值 + 写前校验**，不写死、不猜。见 §3。 |
| **最小移植方案** | `gfx.c`（**原样不改**，374 行、0 个固件地址）+ GX9 平台层（`plat_gx9.h/.c`，226 行）+ `nvdraw.c`（约 560 行）。**`disp.c` 不进第一版**（19 处门禁、9 个 RAM 字），但它缺的地址来源本版已经用"读记录"补上（§4.3）。 |
| **产物** | `out/GX9LDR_NOVADRAW.BIN` = **6,292 B**，sha256 `8f2b263c…`，`_end 0x00A36AD4`，入口 `0x00A13009`。**二进制里没有帧缓冲地址**（校验器断言）。 |
| **验证** | **57 项静态红线 + 54 项 unicorn 真二进制断言全过**（§5.3/§5.4）。10 个场景：PRESENT / RENDERONLY / 4×REFUSE / PROBE / AUTO-via-plane-table / AUTO-refuse / AUTO-via-record。 |
| **能不能上机** | **能**，四种模式：①只渲染+日志（零写入）②`OSD0=<实测>` ③`OSD0=AUTO`（先读屏幕记录拿"正在显示"的那块，失败再读平面表）④`PROBE=1` 只读探测。**没有一格是猜的**：每条地址来源都有证据链，且写之前过 2048 点像素校验。 |
| **预期现象** | 屏上出现 **720×480 的棋盘 + 两块纯色矩形**（被固件重画覆盖 → 会闪，路 B 的已知现象）；卡上出现 `a:\NVADRAW.LOG`。断电即恢复。 |

> **一句话**：NOVA 的"画"在 GX9 上是**零新增依赖**（`gfx.c` 一个固件地址都不用）；
> "上屏"只差**一块内存的地址**，而这块内存现在有三条独立的取值路径（人给 / 屏幕记录 / 平面表），
> 每条都过同一套 fail-closed 校验。

---

## 1. NOVA 的显示路径：从"决定画一帧"到"像素在屏上"

全部来自 `repo/developer/src/`，行号即证据。GX80 = 固件 v1.2。

### 1.1 决策层：谁决定画

| 步 | 位置 | 做什么 |
|---|---|---|
| 1 | `fw.c:369 render()` | NOVA 进入一帧 |
| 2 | `fw.c:371` | `front = disp_front()`：**接管态**返回 NOVA 冻住的那块扫描输出缓冲；未接管返回 0 |
| 3 | `fw.c:372` | `if (!front && disp_installed()) return;` 装过钩子但没接管成功 → 这一帧不画 |
| 4 | `fw.c:377` | 逐 band：`for (y0 = 0; y0 < 480; y0 += 48)`，共 10 条带 |

**为什么按 band 画**：`fw.c:354` 的 band 缓冲是 `u32 band[720*48]` = **138,240 B**。相机上没有安全的 1.4 MiB 全帧后台缓冲，
所以同一幅场景**画 10 遍**，每次只保留 48 行（`gfx.c:5-7` 的注释就是这个意思）。

### 1.2 两条上屏路（`fw.c:376-391`）

```
路 A（接管 / disp_install 成功）:
    front = disp_front()                       ← 屏幕表项 SCR_LCD+0x2c → 表面记录 → +0x10/+0x14
    g_present(front, 0, 5120, 0)               ← 只写"正在显示"的那一块
    osd_flush(front, y0, 48)                   ← 只刷这一块
路 B（回退 / 没装钩子）:
    g_present(OSD0, OSD1, 5120, 0)             ← 两块都写
    osd_flush(OSD0, ...); osd_flush(OSD1, ...) ← 两块都刷
```

- 路 A 需要 **`SCR_LCD`（GX80 `0x03dc3058`）**：`+0x2c` → 表面记录 S，`S+0x10/S+0x14` 是两块缓冲，`S+0x0e` 是当前索引
  （`disp.c:104-114` 的 `rec_of()` / `front_of()`）。
- 路 B 需要 **`OSD0`（GX80 `0x0564cd00`）+ `OSD1`（`0x059d0d00`）**，两块相邻，差 `0x384000`。
- **两条路互斥，各自只差一个数据字。** 这一点 `reports/nova-minimal.md §3.1` 说对了，本轮没有推翻。

### 1.3 一条 band 的五个动作

| # | 调用 | 源码 | 作用 |
|---|---|---|---|
| 1 | `g_band(band, y0, 48)` | `gfx.c:13` | 指向 band 缓冲第 0 行 = 屏幕第 y0 行；算裁剪窗口 |
| 2 | `menu_draw()` → `g_fill/g_rrect/g_text/...` | `gfx.c:45,54,...` | 画出 0xAARRGGBB 的软件合成结果 |
| 3 | `g_band_hash()` | `gfx.c:361` | FNV-1a(`0x811C9DC5`) 扫 720×48 字；和上一帧同一 band 比，**变了才提交**（`fw.c:382`） |
| 4 | `g_present(o0, o1, 5120, 0)` | `gfx.c:362-374` | **格式转换 + 写进 OSD 缓冲**：`v = (c << 8) \| a`，透明（a=0）写 0 |
| 5 | `osd_flush(fb, y0, 48)` | `fw.c:357` | 每行 `dcache_clean(fb + y*5120, 720*4)`：把脏行清到 DMA 能看见的地方 |

### 1.4 像素格式（这一条错了就全花）

| 层 | 格式 | 证据 |
|---|---|---|
| 渲染器内部 | `0xAARRGGBB` | `gfx.h:5-7` 的 `RGB()/ALPHA()` |
| 屏幕字 | `0xRRGGBBAA` | `gfx.c:368` `u32 v = (c << 8) | a;`、`gfx.c:17 g_to_osd()` |
| 缓冲几何（GX80） | 1280×720×4 = `0x384000`/块，可见 720×480，行跨距 **5120 B** | `disp.c:29-31`、`fw.c:21-23` |
| 缓冲几何（GX9） | **渲染面仍 864×480 可见 @ stride 5120，源面 1280×720×4**（面板 864×480、`1240k dots`） | `reports/surface-hunt.md §1`（面板分辨率与数据流）；本版只画左 720 列 |

> 例：品红 `R=255,G=0,B=255,A=255` 在内部是 `0xFFFF00FF`，写进屏幕是 **`0xFF00FFFF`**（与 `min.c` 的 `OSD_WORD_MAGENTA` 同值）。

### 1.5 "像素出现在屏幕上"的确切机制（本轮最要紧的一条）

**没有 present、没有 flip、没有 swap 调用。** 路 B 直接写扫描输出正在读的那块内存：

1. LCD 控制器（DMA）以 stride 5120 B 每刷新周期把可见区从 OSD 缓冲读出显示，**持续进行**；
2. CPU 写进同一块内存 → 先进 **D-Cache**，DMA **看不到**未清回的脏行（ARM 的 D-cache 不是一致性的）；
3. `dcache_clean(range)` 把脏行写回 DRAM → 下一次扫描就读到新像素；
4. 因此**上屏延迟 ≈ 一次刷新（约 16.7 ms）+ flush 时间**；**没有"翻转"这回事**——
   路 B 永远写"当前被扫描的那块"，所以必须**两块都写**（否则固件下一次交换缓冲时画面会跳回旧内容）；
5. 接管路 A 多一步：用 swap 漏斗把固件"交换缓冲"冻住（`disp.c:153-191`），扫描输出**永远停在** F 上，
   NOVA 就可以只写 F、只刷 F，画面稳定不闪。

> **推论（本移植的全部依据）**：只要拿到"当前扫描输出那块内存的 CPU 地址"，上屏只需要
> `g_present` + `dcache_clean` 两步，**不需要任何显示 API、不需要 EGL、不需要改代码**。
> 本轮的载荷就是这条路；地址的三种来源见 §4.4。

### 1.6 接管态（`disp.c`）额外用到的机制——本版不装，但列全

| 机制 | GX80 | 作用 |
|---|---|---|
| swap 漏斗 | `0x964408` | UI 唯一的缓冲交换入口（`disp.c:11`）；冻结它 = 冻结扫描输出 |
| swap 返回点 | `0x972e5a` | 交换后把新索引 `strh` 回记录 `+0x0e`（`disp.c:191`） |
| plane-D 源写点 ×2 | `0x970f78`、`0x97249c` | 在 `plane_set_source` 前后把源钉在 F（`disp.c:18-19`） |
| 可见性 applier 调用点 | `0x2b583c` | 唯一下发平面使能掩码的地方（`disp.c:15`） |
| applier 本体 | `0x1b83a2` | 按记录 `v[0..10]` 编程（`disp.c:14`） |
| 重放 wrapper | `0x2b57ba` | 重放固件自己缓存的掩码（`disp.c:25`） |
| 13 号锁 | `0x2b5781`/`0x2b5b21` | 改可见性必须持锁（`disp.c:23-24`） |
| `egl_wait_client` | `0x98b31f` | 抑制/放行交换前排空 GPU 队列（`disp.c:27`） |
| `plane_set_source` | `0x0d027a` | 改平面源（`disp.c:22`；9 字描述符见 `plane-present.md §2.4`） |
| `dcache_clean` / clean+inv | `0x43413c` / `0x434028` | 像素可见性 / GPU 写过的东西 CPU 看之前（`disp.c:28`） |
| 寄存器影子 | `SHADOW_D 0x01d93640` | 当前 UI 平面源地址（`disp.c:35`、`hud.c:19`） |

### 1.7 一帧的时序

```
NOVA task / caller
  │
  ├─ front = disp_front()                      (路 A: 非 0；路 B: 0)
  ├─ for each band (10×):
  │     g_band(band, y0, 48)                   ── 只为这一条带准备目标
  │     menu_draw() → g_fill / g_rrect / g_text
  │     hash = g_band_hash();  if (hash == prev) continue;     ← 脏带才提交
  │     g_present(front|OSD0, 0|OSD1, 5120, 0)  ── 0xAARRGGBB → 0xRRGGBBAA
  │     osd_flush(fb, y0, 48)                  ── dcache_clean(每行 2880 B)
  │
  └─ (无 flip / 无 present API)  → LCD 的下一个刷新周期就把这些字读出来
```

---

## 2. GX80 → GX9 对照表（按 §1 的顺序）

口径：`gx9_addrmap_final.tsv` 的 `class ∈ {high, single}`；`equivalents.json` 的 `ratio` 是行/指令级同构度。
"候选"= 不在 map 行里、由兄弟报告的结构/执行证据得出（§3）。

### 2.1 上屏（路 B）——**本版真正用到的**

| 步 | GX80 (v1.2) | GX9 | class | 证据 |
|---|---|---|---|---|
| 写屏幕字 | `gfx.c g_present` | **无需地址**（纯 C） | — | `gfx.c` 全文 0 个固件地址 `[O]`（唯一十六进制常量是 FNV 素数 `0x01000193`），0 个平台调用 |
| 刷 cache | `0x43413c` `dcache_clean` | **`0x0432688c`** | high | map（ghidra:exact）；ARM 模式，地址保持偶数 |
| clean+inv | `0x434028` | `0x04326778` | high | map（本版不用） |
| 帧缓冲 | `0x0564cd00` / `0x059d0d00` | **候选 `0x09A2C800` / `0x09DB0800`** | REFUSE（map） | `surface-hunt.md §2.2`（记录里 `+0x10/+0x14` 的实测值，差 `0x384000`）；本版不写死 |
| 屏幕表项 | `0x03dc3058` / `0x03dc3090` | **候选 `0x07F98248` / `0x07F98280`** | REFUSE（map） | `surface-hunt.md §2.2`（swap 调用者的 `ldr/subs` 序列 + dump 里的表项） |
| 表面记录 | 运行时分配 | **候选 `0x07F98198`** | REFUSE（map） | `surface-hunt.md §2.1`（`create_surface` 的字段偏移） |
| 平面表 | 无对应 | **候选 `0x05F8D890`** | 推导 | `plane-present.md §2.5`（执行真实固件函数 + `memcpy` 落点） |
| 行跨距 | `5120`（1280×4） | **记录里的 `+0x0c`（u16）/ 参数 `STRIDE=`** | — | `surface-hunt.md §2.1` |
| 睡眠 | `0x2e53c dly_tsk` | `0x041b2f34` | equivalents | `gx9.h`（与 `os_sleep_ms` 同函数） |
| 时刻 | `0x325e8 sys_ticks` | `0x04079ce8` | equivalents | `gx9.h` |
| 文件 | `0x3177xx fs_*` | `0x04209a2c / 0x04209bea / 0x04209c28 / 0x04209bdc` | equivalents | `gx9.h`、`loader_gx9.S` |

### 2.2 接管（路 A）——**已解析，但本版不装**

| 机制 | GX80 | GX9 | class | 证据 |
|---|---|---|---|---|
| swap 漏斗 | `0x964408` | **`0x0480a442`** | high | map `postboot-ghidra:high`；桩位字节 `40 4a 70 b5` 与 `disp.c` 的 `SWAP_ORIG` 逐字节一致（`plane-present.md §2.7`） |
| swap 返回点 | `0x972e5a` | `0x047f420a` | high | map |
| swap 字面量 | `0x03c05bf0` | 帧内字面量 = `0x07df5bfc`（表项基址 `0x07df5be8`） | — | `plane-present.md §2.7` |
| plane-D 源写 1 | `0x970f78` | `0x047f2032` | high | map |
| plane-D 源写 2 | `0x97249c` | `0x047f328c` | high | map |
| 可见性 applier 调用点 | `0x2b583c` | **`0x0406c368`** | high | map `codetail:high` |
| applier 本体 | `0x1b83a2` | **`0x0407f9aa`** | high | map `batch:high,g9:direct_token-exact,ghidra:exact` |
| 重放 wrapper | `0x2b57ba` | `0x0406c2b2` | high | map `semantic:high` |
| lock13 acquire | `0x2b5780`(`|1` `0x2b5781`) | **`0x0406c278`**（`|1` `0x0406c279`） | high | map 行 `0x2b5780`；equivalents `lock13_acquire` ratio 1.0 |
| lock13 release | `0x2b5b20`(`|1` `0x2b5b21`) | **`0x0406c6d6`**（`|1` `0x0406c6d7`） | high | 同上 |
| `egl_wait_client` | `0x98b31e`(`|1` `0x98b31f`) | **`0x047f83ae`** | map **medium** / equivalents **ratio 1.0（30 B 同构）** | 两个口径不同，如实记录；SDK 已采用 |
| `plane_set_source` | `0x0d027a`(`|1` `0x0d027b`) | **`0x0405f850`** | high | map `codetail:high,sdk:high`；契约见 `plane-present.md §2.1-2.5` |
| UI 任务 recv 站点 | `0x0a355c` | **`0x03f6d5b4`** | high | map（override） |
| Fn 执行器 | `0x217e3a` | `0x04140216` | high | map `codetail:high` |

### 2.3 三条"数据地址"取值路径（本版的 `OSD0=AUTO`）

| 路径 | 读什么 | 得到什么 | 证据强度 |
|---|---|---|---|
| 屏幕记录 | `u32[0x07F98274]` = `SCR_LCD+0x2c` → 记录 S；`S+0x08/0x0a/0x0c` = w/h/stride，`S+0x0e` = 索引，`S+0x10/0x14` = 两块缓冲 | **正在显示**的那一块（`idx==1 → A`，否则 `B`，掩掉 bit28）+ 另一块（背面） | 高置信候选 `[D]`（`surface-hunt.md §2.1-2.2`） |
| 平面表 | `0x05F8D890 +0x04/0x08/0x0c/0x14/0x18/0x1c` = out/sel/addr/stride64/hSize/vSize | 固件刚编程的源地址（`sel==6` 才算图形平面） | 推导（`plane-present.md §2.5`，执行真实固件函数） |
| 人给 | 卡上 `a:\NVADDR.TXT` 的 `OSD0=` | 实测值 | 最高（真机测的） |

> 这三条对应 `disp.c:35 SHADOW_D`（GX80 用寄存器影子知道"当前平面源"）在 GX9 上的等价物：
> 记录里的 `+0x10/+0x14`（主）与平面表的 `+0x0c`（备）。
> **载荷对它们只读**，写之前一律过 §4.4 的校验。

---

## 3. 缺清单（缺就写缺；有候选就标候选）

### 3.1 数据地址

| GX80 | 名字 | map 状态 | 现有候选 / 证据 |
|---|---|---|---|
| `0x0564cd00` | **OSD0** | REFUSE（0 候选） | **候选 `0x09A2C800`**（句柄形 `0x19A2C800`）= 表面记录 `+0x14`；差 `0x384000` 的 `0x09DB0800` 是另一块（`surface-hunt.md §2.2` `[D]`）。**未上机确认** |
| `0x059d0d00` | **OSD1** | REFUSE | **候选 `0x09DB0800`**（同上）；本版把它当"背面缓冲"，只在记录自洽时使用，且单独过像素校验 |
| `0x03dc3058` | **SCR_LCD** | REFUSE | **候选 `0x07F98248`**（`+0x2c → 0x07F98198`）；`SCR_TV = +0x38 = 0x07F98280`（`surface-hunt.md §2.2`） |
| `0x03dc3090` | SCR_TV | REFUSE | 候选 `0x07F98280` |
| `0x01d93640` | SHADOW_D | REFUSE | **功能等价**：记录 `+0x10/+0x14` + 平面表 `+0x0c`（§2.3） |
| `0x01d6dbd4` | UI_APP | REFUSE | 本版不需要（只用于"等 UI 换屏再交还"） |
| `0x01d761dc` | VIS_DMODE | REFUSE | 只有接管可见性才需要 |
| `0x03c05bf0` | swap 字面量 | REFUSE（值） | GX9 侧真实字面量在漏斗体内：`0x07df5bfc`（`plane-present.md §2.7`） |
| `0x03c0543c` | TVSCREEN | REFUSE | 加固项；本版不判 TV |
| `0x972546` / `0x97264e` / `0x97269a` | swap 站点分类 | REFUSE（postboot1） | 只影响计数器分类，可全归 `DSC_OTHER` |
| `0x03c00000..0x03e14000` | 记录合法性范围 | 常量 | **不是真依赖**：换宽松上界或去掉 |

### 3.2 一条必须写下来的硬事实：**postboot1 不能靠平移补地址**

用 map 里 4 个已解析的 postboot1 锚点算平移量 `[D]`：

| 锚点 | GX80 | GX9 | 平移 |
|---|---|---|---|
| swap 漏斗 | `0x964408` | `0x0480a442` | **+0x3EA603A** |
| swap 返回点 | `0x972e5a` | `0x047f420a` | +0x3E813B0 |
| plane 源写 1 | `0x970f78` | `0x047f2032` | +0x3E810BA |
| plane 源写 2 | `0x97249c` | `0x047f328c` | +0x3E80DF0 |

**四个平移量互不相等**（漏斗与其余三点差 `0x24E8A`）。所以 §3.1 那三个"站点分类"**不能**用邻近锚点推，
只能真机读回或按结构定位（`port/gx9/contract_scan.py` 已有逐指令比对能力）。
`plane-present.md §2.6` 还给出 pb1 的**运行时**基址是 `0x47F0000`（不是 TOC 的 `0xC40000`），再次说明"平移"不成立。

### 3.3 未验证项（不是缺地址，是缺事实）

| 项 | 现状 | 影响 |
|---|---|---|
| GX9 可见画幅 | 候选 **864×480**（`surface-hunt.md §1`，置信 0.95） | 本版只画左 720×480（NOVA 的设计栅格）；右侧 720..863 保留固件内容 |
| 帧距是否仍 `0x384000` | 候选证据：`0x09DB0800 - 0x09A2C800 = 0x384000` | 本版不假设：记录里读到 stride 就用记录的值 |
| `OSD0/SCR_LCD` 候选的运行时稳定性 | 未上机 | 记录/平面表/像素三重校验兜底；不通过就零写入 |
| 6 s 级卡挂载期阻塞 | 未上机 | `SETTLE=0 HOLD=0` 可降到毫秒级 |
| `fs_*` 用奇数地址（Thumb 位） | **已按 PAYLOAD-RULES 9 检查**（§5.3 组 5b） | 偶数地址 `bx` 会切 ARM 态 → 真机必崩 |

---

## 4. 最小移植方案

### 4.1 文件集（这就是"画一帧"的全部）

| 文件 | 行数 | 进不进 | 为什么 |
|---|---|---:|---|
| `repo/developer/src/gfx.c` | 374 | **进（原样）** | 渲染器本体；0 固件地址、0 平台调用；sha256 进 build-info 证明没改 |
| `repo/developer/src/{gfx.h,assets.h,plat.h,i18n.h}` | — | 头文件 | 只用类型与 `SCR_W/SCR_H`；字体/图标数据不链接（`--gc-sections` 丢掉） |
| `port/gx9/nova_min/plat_gx9.h` | 110 | **新写** | GX9 平台层契约 + 每条映射的证据 + **未移植项一律不定义**（链接期失败 = fail-closed） |
| `port/gx9/nova_min/plat_gx9.c` | 116 | **新写** | 9 个平台函数的 GX9 实现（fs/mem/ticks/peek/poke/flush） |
| `port/gx9/nova_min/nvdraw.c` | ~560 | **新写** | 载荷：band 渲染、`g_present`、cache flush、三条地址来源、校验、日志 |
| `port/gx9/nova_min/nvdraw.ld` | 2 | 新写 | `ENTRY(entry)` + `INCLUDE ../nova_payload_gx9.ld` |
| `port/gx9/nova_min/build_nvdraw.sh` | 94 | 新写 | 一条命令：编译→链接→GXLD→静态 57 项→unicorn 54 项→交付 |
| `port/gx9/nova_min/check_nvdraw.py` | ~285 | 新写 | 静态红线 |
| `port/gx9/nova_min/test_nvdraw_unicorn.py` | ~500 | 新写 | unicorn 断言（跑**真二进制**） |
| **`fw.c`** | 616 | **不进** | 只有 `render()/osd_flush()/osd_front()` 三段逻辑被搬进 `nvdraw.c`（约 60 行） |
| **`disp.c`** | 347 | **不进（第一版）** | 见 §4.2；它需要的"当前前缓冲"本版用读记录的方式拿到，不需要接管 |
| `assets.c` / `i18n.c` | — | 不进 | 只要图形不需要字模；L2 加字时再进（约 +200 KB，仍在槽内） |

### 4.2 为什么 `disp.c` 不进第一版

| 原因 | 数字 |
|---|---|
| 门禁处数 | **19 处**（`reports/nova-minimal.md §2.1`） |
| 其中 RAM 数据（map 里 REFUSE） | **9 个**（OSD0/OSD1/SCR_LCD/SCR_TV/SHADOW_D/UI_APP/VIS_DMODE/SWAP_LIT/TVSCREEN） |
| 其余 | 3 个 postboot 站点（不能平移，§3.2）+ 2 个范围常量（可改） |
| `disp_install()` 还要**读回 4 个代码站点的原始字节**（`disp.c:333-340`） | 4 个里目前只有 swap 漏斗被静态确认（`40 4a 70 b5`）；本载荷的 `PROBE=1` 就是为另外几个准备原始字节的（§5.4 S7） |
| 收益 | 画面**稳定不闪**（不再和固件抢缓冲） |

→ **先用路 B 拿到"屏上有 NOVA 画的像素"，路 A 等真机读回字节再做。**
注意：路 B 需要的"当前前缓冲"本版**已经从屏幕记录里读出来**（§2.3），所以第一版并不比路 A 差在"知道画哪"，
只差在"要不要冻结交换"——那是"稳定 vs 简单"的取舍，不是"能画 vs 不能画"。

### 4.3 `plat_gx9.h`：平台层的映射与 fail-closed

```
p_ticks        -> sys_ticks 0x04079CE8             fs_open/read/write/close -> 0x04209A2D/BEB/C29/BDD
p_peek/p_poke  -> 易失读写（自身代码）             fs_seek                  -> 0x04209C65
p_memcpy/memset-> 自身代码（**索引循环**，规避 PAYLOAD-RULES 2 的死循环误编译）
plat_flush     -> dcache_clean 0x0432688C（ARM 模式，地址偶数，**不加 |1**）
```
**未移植的 17 个平台入口**（`p_ui_call`、`p_code_patch`、`p_scratch`、`p_lease`、`p_unlease`、`p_cinelike`、
`p_touch_enable`、`p_key_inject`、`p_block_flip`、`p_plain_shooting`、`p_state_text`、`p_recording`、
`p_battery_bars`、`p_ip_hook`、`p_ip_calls`、`p_arena_free`、`p_screenshot`）**一个都没有定义**：
用到它们的模块会在**链接期**失败，而不是拿到"返回成功"的假桩。显式 `-DPLAT_GX9_ALLOW_UNPORTED`
才编译成"返回 -1 / 什么都不做"的**显式失败**版本。每项缺的理由写在 `plat_gx9.h` 的注释表里。

### 4.4 帧缓冲地址做成四种来源（同一套校验）

| 模式 | 卡片配置 | 行为 |
|---|---|---|
| **零写入** | 无 `a:\NVADDR.TXT` | 只在自有 138,240 B band 缓冲里渲染 10 条带、算 10 个 band 哈希、写日志；**一个固件字节都不写** |
| **人给** | `OSD0=0x…`（+ 可选 `OSD1=` `STRIDE=` `HOLD=` `SETTLE=`） | 校验后 `g_present` + `dcache_clean` 写进该地址；`HOLD` 毫秒内重画 |
| **自取** | `OSD0=AUTO` | ①先读屏幕记录（`0x07F98274 → S`，按 `disp.c:114` 的规则选前缓冲，掩 bit28），背面缓冲若也像素性通过就一起写；②记录不成立再读平面表 `0x05F8D890`；③再不行 → `REFUSE` |
| **只读探测** | `PROBE=1` | 9 个显示站点各读 2 字 + 平面表 6 字段写进日志；零写入 |

写之前的校验（任一不过 → `verdict=REFUSE`，**一个字节都不写**）：

| 检查 | 判据 |
|---|---|
| 对齐 / 范围 | 4 字节对齐；`≥ 0x04000000`；`addr + (479*stride + 2880) < 0x40000000`（**永不触碰 0x40000000**） |
| 像素性 | 2048 采样点的 **alpha 低字节**（`0xRRGGBBAA`）落在 `{0x00,0xFF}` ≥90 %；非全 0/全 FF/常量 |
| 双缓冲（显式给 OSD1 时） | 与 OSD0 差异 ≤ 1 %（GX80 双缓冲同一画面的性质；`min.c` 同阈值） |
| 记录（AUTO ①） | `S` 4 对齐且在 RAM 区；`w ∈ [720,2048]`、`h ∈ [480,1200]`、`stride == w*4`、`idx ≤ 1`、`A≠B`、`A/B` 4 对齐 |
| 平面表（AUTO ②） | `out ≤ 1`、`sel == 6`、`stride64 ∈ [8,128]`、`hsize ∈ [64,4096]`、`vsize ∈ [480,4096]`、`stride ≥ 720*4` |

---

## 5. 产物与构建

### 5.1 一条命令

```bash
cd nova-gx9
sh port/gx9/nova_min/build_nvdraw.sh
```

```
1  clang --target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC
         -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access
         -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections
         -I../sdk -I. -I../../../repo/developer/src  -c gfx.c / plat_gx9.c / nvdraw.c
2  ld.lld -T nvdraw.ld --entry=entry --no-undefined --gc-sections ...
3  llvm-objcopy -O binary  → 校验 GXLD 头 size 字 == 文件长度（本轮 gap = 0）
4  check_nvdraw.py        → 57 项
5  test_nvdraw_unicorn.py → 54 项（真二进制）
6  cp → out/GX9LDR_NOVADRAW.BIN + build-info.txt
```

> 工具链注意（本机踩过）：这份 Windows clang **不认 MSYS 的 `-I/d/...` 绝对路径**，`ld.lld` 同样不认 `/d/...` 输入文件；
> 脚本因此先 `cd` 到脚本目录、全部走**相对路径**。另外源码必须是 LF（CRLF 会把 `\` 续行打断）。

### 5.2 产物数字

| 项 | 值 |
|---|---|
| 文件 | `out/GX9LDR_NOVADRAW.BIN` |
| 大小 | **6,292 B**（`_end 0x00A36AD4`；槽上限 `0xB33000`，余量 ≈ 1.1 MiB） |
| sha256 | `8f2b263c49f3989c0b57cd20ff0bfecc6a4a9865b7dccf1a778d78c8a9eba24c` |
| `gfx.c` sha256 | `2456996961ad2f01d7a3b9b9d5dfbc007cc7aa81be046be5a4bb26b73a86b180`（证明"原样未改"） |
| 段 | text 6,166 / data 124 / bss 139,693 |
| 入口 | `0x00A13009`（GXLD +8，Thumb），符号 `entry = 0x00A13008` |
| 依赖 | 7 个 GX9 平台函数 + 9 个只读站点 + 3 个只读数据候选；**0 个未解析符号** |

### 5.3 静态红线：57 项全过

`check_nvdraw.py` 逐条从产物重新推导（**不复用 C 源码注释里的数字**）：

| 组 | 断言 |
|---|---|
| 1 卡片 ABI（8） | `GXLD`、size 字 == 文件长度 == LMA 跨度、入口 `base+8+Thumb`、`_end ≤ 0xB33000` 且 `< 0xC40000`、≤ 1 MiB |
| 2 可加载性（7） | 0 重定位节、0 未定义符号、`__data_*` 三个符号存在且**加载源字节 == 节内容**（`init_mem` 拷得对）、`.data` VMA 不与镜像重叠、除 `.data` 外可写节 LMA==VMA |
| 3 NOVA 渲染器确实在里面（7） | `g_band/g_fill/g_present/g_band_hash` 有定义且有函数体 |
| 4 没有帧缓冲地址（20） | GX80 的 `0x0564CD00/0x059D0D00/0x384000/0x03DC3058/0x03DC3090/0x03C0543C/0x01D93640/0x01D6DBD4/0x01D761DC/0x00964408/0x03C05BF0` 一个都不在；**materialise 的指针常量**限定为 SDK 表 + 9 个探测站点 + 3 个只读数据候选（平面表/屏幕表/记录） |
| 5 探测站点 == 9（10） | 检查器里的硬编码表 == `nvdraw.c` 的 `SITES[]`，9 个地址都在镜像里 |
| **5b 载荷铁律 9（3）** | **没有任何固件入口被 materialise 成偶数地址**（偶数 `bx` 会切 ARM 态 → 真机崩）；fs_*/dly_tsk/sys_ticks 可达且带 Thumb 位；两个 ARM 模式 cache 例程保持偶数 |
| 6 没有 GX80 地址（1） | materialised 常量没有一个等于 map 的 v12/v13 列 |
| 7 红线（3） | `0x70` / `0x40000000` / 闪存读窗口 一个都不出现 |
| 8 卡片契约（2） | `a:\NVADDR.TXT` 与 `a:\NVADRAW.LOG` 在镜像里 |

### 5.4 unicorn：54 项断言，跑的是**真二进制**（PAYLOAD-RULES 1）

模型：载荷槽 + 9 个显示站点 + 平面表 + 屏幕表/记录 + 8 MiB 假帧缓冲（哨兵图案）；fs/dly/ticks/dcache 用"卡片 + 虚拟时钟"顶替；
退出点用 LR 钩住。**每个场景都做整块 8 MiB 的逐字节比对**（"预期写入" vs 实际），所以"多写一个字节"也会被抓到。

| 场景 | 断言 | 结果 |
|---|---|---|
| **S1 PRESENT**（`OSD0/OSD1/STRIDE`） | 720×480 每像素 == `(0xAARGGBB<<8)\|0xFF`；padding 列、≥480 行、守卫区不动；10 个 band 哈希 == Python oracle | 6/6 |
| **S2 RENDERONLY**（无配置） | `verdict=RENDERONLY`、`wrote=0`、帧缓冲逐字节同快照、band 哈希仍对 | 5/5 |
| **S3 REFUSE blank** | `why=0x4`、未变 | 5/5 |
| **S4 REFUSE 低于 RAM 窗口** | `why=0x2`、未变 | 5/5 |
| **S5 REFUSE 未对齐** | `why=0x1`、未变 | 5/5 |
| **S6 REFUSE OSD1 画面不同** | `why=0x5`、未变 | 5/5 |
| **S7 PROBE=1** | 9 站点×2 字 == 种入值；平面表 6 字段 == 种入配置；**零写入** | 7/7 |
| **S8 AUTO 经平面表** | 表 → 源地址 → 校验 → present；像素 == 预期；哈希一致 | 5/5 |
| **S9 AUTO 拒绝**（`sel=7`） | `why=0x6`、未变 | 4/4 |
| **S10 AUTO 经屏幕记录** | `idx=1 → 前缓冲 = A`、背面 = B、`rec` 入日志；**两块都写且都 == 预期**；哈希一致 | 7/7 |

oracle（独立于 C 实现：Python 重画同一幅画面再算 FNV）：

```
band h0..h9 = E55A3E46 103908D1 103908D1 588BCDA3 588BCDA3 588BCDA3 588BCDA3 243BEE8D 243BEE8D 9807FA19
```

一段实际日志（unicorn 里 `OSD0=AUTO`，走屏幕记录）：

```
NOVA-GX9 NVADRAW v1 (upstream gfx.c, GXLD 0x00001894)
verdict=PRESENT
why=0x00000000
cfg=1 keys=2 settle=3000
osd0=0x06000000 osd1=0x06384000 stride=5120 hold=0 auto=1 rec=0x07F98198 idx=1 why_rec=0x00000000
bands=10 h0=E55A3E46 h1=103908D1 ... h9=9807FA19
samples=2048 alpha_ok=2048 zero=0 ones=0 uniform=16 diff=0
passes=1 wrote=1 band_bytes=138240 ticks=3033
P none (PROBE=0)
T PLANE=0x05F8D890 sel=0x00000006 addr=0x16000000 stride=0x00001400 why=0x00000000
```

---

## 6. 上机步骤与预期现象

### 6.1 卡上放什么

```
a:\GX9LDR.BIN       = out/GX9LDR_NOVADRAW.BIN（改名）
a:\NVADDR.TXT       可选
```

`a:\NVADDR.TXT` 语法（`#` 起注释，一行一键）：

```
OSD0=AUTO            # 或 OSD0=0x09A2C800（实测/候选值）
OSD1=0x09DB0800      # 可选：不给就由记录自动决定背面缓冲
STRIDE=5120          # 可选：字节/行（记录/表里有值时以它们为准）
HOLD=4000            # 可选：持续重画毫秒（默认 4000；硬上限 600 帧）
SETTLE=3000          # 可选：等固件起来（默认 3000）
PROBE=1              # 可选：只读探测 9 个站点 + 平面表
```

### 6.2 建议的首飞顺序

| 飞次 | 配置 | 目的 | 屏上 | 日志判据 |
|---|---|---|---|---|
| **1** | 无 `NVADDR.TXT` | 证明"NOVA 渲染器在 GX9 上跑通"，**零写入** | 不变 | `verdict=RENDERONLY`，10 个 `hN=` == §5.4 的 oracle |
| **2** | `PROBE=1` | 拿回 9 个显示站点原始字节 + 平面表当前值（给路 A/接管用） | 不变 | 9 行 `P NAME=…`，`P SWAP=` 应为小端 `b5704a40` |
| **3** | `OSD0=AUTO` | 画出来 | 约 3 s 后左上 **720×480** 棋盘 + 左上品红块 + 右下青块；被固件重画覆盖 → **闪** | `verdict=PRESENT`、`auto=1`、`rec=0x…`、`osd0=0x…`、`samples=2048 alpha_ok≥1843` |
| 3' | 若 3 拒绝 | 看日志 `why=` 与 `rec=`/`why_rec=` | 不变 | `why=0x6`（记录/表不自洽）或 `0x4`（像素不像画面）——把这几行发回来即可定位 |
| 4 | `OSD0=0x09A2C800` + `OSD1=0x09DB0800` | 用候选值直接写（AUTO 之外的交叉验证） | 同上 | `verdict=PRESENT` |

### 6.3 失败判据（看到就停）

| 现象 | 含义 | 处置 |
|---|---|---|
| 开机黑屏 / 卡启动 | 载荷在挂载期阻塞或崩了 | 拿掉卡上 `GX9LDR.BIN` 重启（flash 未动） |
| `why=0x5` | 你给的 OSD1 与 OSD0 不是同一画面 | 去掉 `OSD1=` 重试 |
| `osd0=0x00000000` 且 `REFUSE` | 配置没解析（键名/格式/BOM） | 检查拼写与行尾 |
| `bands=…` 但哈希与 oracle 不同 | 渲染路径或编译选项被改 | **不要上机**，回 §8 复跑 |
| `P SWAP=` 不是 `b5704a40` | `0x0480A442` 这个站点在真机上不是 swap 漏斗 | 停止路 A 计划，先按 `contract_scan.py` 重新定位 |

---

## 7. 风险与回滚

| 风险 | 等级 | 说明与缓解 |
|---|---|---|
| 写错地址 | 中 | 记录/平面表逐字段自洽 + 2048 点像素性 + 范围/对齐；仍不能 100 % 排除"看起来像像素的结构"。后果 = **RAM 被涂**，断电恢复；不写 flash、不改代码 |
| 与固件抢扫描缓冲 | 已知 | 路 B 的固有现象：闪、HOLD 结束被覆盖。**这是"证明能上屏"的手段，不是产品形态** |
| 卡挂载期阻塞 3–7 s | 中 | `SETTLE=0 HOLD=0` 可降到毫秒级 |
| 挂载期文件 I/O | 低 | 只读一个小配置、写一个小日志；NOVA 的 `nova_fs_ok()`（录制时禁 I/O）依赖 `st_recording()`，后者在 GX9 有 26 个未解析地址，本版**不做该判断**——挂载期不可能在录制，但如果将来改到"运行中触发"，必须先补 |
| `dcache_clean` 跨到别人的行 | 低 | 只 clean 自己写过的 band 范围（向上取 32 B 对齐），超出的是 padding/未脏行，clean 不产生写入 |
| GX9 可见 864×480 ≠ NOVA 的 720×480 | 中 | 只画左 720 列；右侧保留固件内容（无害）。要画满 864 需改 `plat.h` 的 `SCR_W`（等于改 NOVA 的栅格），**不建议**在第一版做 |
| 候选地址的运行时稳定性 | 中 | 三条路径互备 + 三重校验；记录/表都不成立时**什么都不写** |
| 编译期陷阱 | 已知 | clang 23.1.7 会把 `while (*s) *p++ = *s++` 编成死循环（PAYLOAD-RULES 2）；本载荷所有循环都是**索引式**，且 unicorn 跑真二进制兜底 |
| Thumb 位 | 已知 | PAYLOAD-RULES 9：固件入口必须奇数；本版过 `gx9.h` 的 `FW()` 宏（自带 `|1`），并有静态检查组 5b 兜底 |

**回滚（三层，零成本）**：

1. **运行期自愈**：没有 `NVADDR.TXT` → 零写入；校验不过 → 零写入；HOLD 到点自动返回 loader。
2. **卡片回滚**：删掉 `a:\GX9LDR.BIN`/`a:\NVADDR.TXT` → loader 找不到文件走原路径（`CURRENT.md` 已真机验证"无载荷时正常开机"）。
3. **电源回滚**：本载荷**只写 RAM**（帧缓冲 / 自己的 bss / 日志文件），不写 flash、不写 EEPROM、不改代码；**断电即恢复**。不需要 journal：没有需要撤销的持久写入。

---

## 8. 复现与证据索引

```bash
cd nova-gx9

sh port/gx9/nova_min/build_nvdraw.sh        # 编译 → 静态 57 → unicorn 54 → 交付

# 单独复跑
python port/gx9/nova_min/check_nvdraw.py \
  --elf port/gx9/nova_min/out/nvdraw/nvdraw.elf \
  --bin port/gx9/nova_min/out/nvdraw/nvdraw.bin \
  --disasm port/gx9/nova_min/out/nvdraw/nvdraw.disasm.txt
python port/gx9/nova_min/test_nvdraw_unicorn.py --bin out/GX9LDR_NOVADRAW.BIN

port/gx9/nova_min/out/nvdraw/build-info.txt      # 尺寸/sha256/gfx.c hash/_end
port/gx9/nova_min/out/nvdraw/nvdraw.disasm.txt   # 反汇编（含每个常量）
port/gx9/nova_min/out/nvdraw/nvdraw.readelf.txt  # 节/段/LMA/VMA
port/gx9/nova_min/out/nvdraw/nvdraw.nm.txt       # 符号表
```

| 结论 | 出处 |
|---|---|
| 上屏两条路、band 渲染、`osd_flush`、`osd_front` | `repo/developer/src/fw.c:354-391` |
| 渲染器 API 与 OSD 字格式 | `repo/developer/src/gfx.c:13,17,45,361-374`、`gfx.h` |
| 接管机制的全部地址 | `repo/developer/src/disp.c:11-36,104-114,153-191,333-340`；`hud.c:18-19,225` |
| GX9 映射（class/证据） | `out/gx9_port/gx9_addrmap_final.tsv` |
| GX9 平台/显示函数入口 | `port/gx9/sdk/gx9.h`、`out/equivalents.json`（`lock13_*`、`egl_wait_client`、`plane_set_source` ratio 1.0） |
| 4 个 postboot1 锚点的平移量 | 本报告 §3.2（由 map 行相减 `[D]`） |
| 屏幕表项/表面记录/缓冲候选、面板 864×480 | `reports/surface-hunt.md §1-2`（2026-12-06，反汇编 + 数据流 + dump 三方） |
| 平面表 `0x05F8D890` 与 9 字描述符 | `reports/plane-present.md §2.4-2.5` |
| swap 漏斗字节 `40 4a 70 b5`、字面量 `0x07df5bfc`、pb1 运行时基址 `0x47F0000` | `reports/plane-present.md §2.6-2.7` |
| OSD/屏幕表项"以前为什么找不到" | `reports/osd-hunt.md`、`reports/display-dump.md §7`（两块候选都在 dump 窗口外） |
| "L1 只差 1 个 RAM 字" 的口径 | `reports/nova-minimal.md §3.1/§3.4` |
| 载荷契约（GXLD/入口/r0=loader_status） | `port/gx9/loader_gx9.S`、`out/gx9_memplan.json` |
| 载荷铁律（必须 unicorn、编译陷阱、只写 RAM、Thumb 位） | `port/gx9/PAYLOAD-RULES.md`（1/2/4/5/8/9） |

---

## 9. 待办与台账

本轮**没有新登记项**（按约束不改 `_todo.json`）。剩余工作全部落在既有条目上：

| 事项 | 已有 id | 本轮关系 |
|---|---|---|
| 本报告 | **T130** | verify = `reports/nova-display-port.md`（本文） |
| NOVA 最小子集判定 | T114 | done；本文在"只差 1 个 RAM 字"之上给出可交付二进制 |
| L1 最小上屏载荷（min.c 路线） | **T118** | 未动；本文用 `gfx.c` 真渲染器把同一件事做成可交付物，两条路互不冲突（min.c 手写填充 / 本文 NOVA 渲染器） |
| OSD 缓冲二次定位 | **T123** | 未动；本文的 `PROBE=1` 与 AUTO 可直接把记录/平面表的**运行时**值带回，给 T123 多一个只读抓手 |
| 用 plane 接口自建上屏 | **T128** | 兄弟任务；本文的 `OSD0=AUTO` 复用它的平面表结论，**不共享代码** |
| surface/记录猎取 | （`reports/surface-hunt.md`，同批兄弟） | 本文的 AUTO ① 直接消费它的记录布局；若它后续修正字段，只需改 `nvdraw.c` 的 `rec_front()` 一处 |
| 真机上机（本载荷） | 归入 T118/T130 的验证动作 | 需要相机 + 操作员；§6.2 给四飞方案与失败判据 |

**与既有报告的口径差异（如实记录，不改旧报告）**：

1. `reports/nova-minimal.md §6.2` 要求 `OSD0` 在**编译期**给（`#error`）。本文改成**运行期**给：
   编译期方案在"地址未知"时产不出任何可上机物，而运行期方案同样 fail-closed（校验不过零写入），
   并且多了"读记录/读平面表"两条不靠人测的路径。
2. `reports/nova-minimal.md §3.2` 把 `0x0480A442` 的运行时偏移列为"需先从段表确认"；
   `reports/plane-present.md §2.7` 已给出字节级确认与 pb1 运行时基址 `0x47F0000`。本文按后者。
3. `reports/nova-minimal.md §3.4` 的"静态已证明取不到"仍然成立（map 里这些字仍是 REFUSE）；
   本文用的是**运行时结构**（记录/平面表）而不是"在镜像里找字"，两者不矛盾。
4. 面板几何：本文按 `surface-hunt.md` 的 **864×480 可见 / 1280×720×4 源面 / stride 5120**，
   但绘制仍用 NOVA 的 **720×480** 栅格（`plat.h`）；"GX9 可见 864"是候选结论（置信 0.95），未上机。
5. `CURRENT.md` 头部的"已上机"与本任务无关；本文产物**尚未上机**，只到"unicorn 真二进制 + 静态红线"为止。
