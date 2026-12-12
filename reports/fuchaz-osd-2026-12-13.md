# FuchaZ 的 OSD / AF 叠层到底怎么处理的

> 2026-12-13 · 调查者 `research-fuchaz-osd` · **只读调查**：未改代码、未改台账、未动卡包。
> 抓取物在 `out/fuchaz-osd/`（清单与 sha256 见该目录 `README.md`）。
> 结论等级沿用项目惯例：**A** = 代码/日志可复跑；**B** = 强推断；**C** = 未证。

---

## 0. 一页纸（先给答案）

| 用户的问题 | 答案 | 等级 |
|---|---|---|
| 他是「压制 OSD」「停掉 AF」还是「持续重绘」？ | **压制 OSD**：把相机 OSD 平面的**使能位**关掉（`0x05EE5DE4+0x1CC` bit0），整块平面不参与扫描。另外两条都被证据排除（§2） | **A**（代码+真机日志） |
| 他为此写了什么新代码？ | **几乎没有**：14 个补丁里**没有一处改 `osd_off.c`**，写寄存器的载荷代码里 `0x1CC`/`0x05EE5DE4` 出现 **0 次**（只在测试脚本与注释里），AF 相关命中 **0**（§1.1）。他做的是**打开 CFG `OSDOFF=1`**，走我们基线 `navv4` 里早就有的 `osd_off.c` | **A** |
| 为什么他菜单里没有对焦框，我们第一帧就有？ | **时机**：他的 `OSDOFF` 是 navv4 的 **legacy 语义「install 时同步 patch + arm + replay」**，跑在 `compose()` **之前**；我们 navv38 是「**先合成、再把 hide 交给 10 ms 看门狗、只试一次**」 | **A**（两侧代码顺序）+ **B**（屏幕上第一帧） |
| 他有没有停 AF / 切 MF？ | **没有**。全仓无任何 AF 模式写入；`Focus Mode` setter `0x040265CC` 仍是 `verified=0` 的骨架（§2） | **A** |
| 他有没有截图/视频？ | **没有**。仓库 9 个媒体文件全是"相机拍场景"的颜色证据与字体对比；`PANA4272-GRHI-MENU-evidence.jpg` 是**机身照**，屏幕不可读（§1.5） | **A** |
| 我们该抄哪条？ | 不抄地址（我们和他本来就是同一份 `osd_off.c`），抄**顺序与持续性**：关闭必须在**第一次合成之前**完成，且 filter **常驻到菜单关闭**。两种落法见 §4 | — |
| 一次上机能确认吗？ | 能：**同一台机、同一张卡只改 CFG**（`AWAY=0 OSDOFF=1`）+ 一张对照卡，看「整块相机 OSD 是否一起消失」，见 §5 | — |

**一句话**：他不是"没有对焦框"，他是**把相机的整块 OSD 平面关掉了**——所以对焦框、水平仪、直方图、网格，一起没有；而这件事他在**菜单出现之前**就做完了。

---

## 1. 他的做法（证据）

### 1.1 他的补丁里没有改 `osd_off.c`，也没有 AF

对他的补丁集（`patches/gx9-nova-menu/0001…0014`，14 个，加上 `README.md` 与 `build_navv4_local.sh`）
在 `origin/main` 上整体 grep（`git grep`，不需要 checkout）：

```
"^+++ b/.*osd_off"                 → 无命中   （14 个补丁里没有一处改 osd_off.c）
"autofocus|AF_MODE|afmode|mf_mode" → 无命中   （完全不碰 AF）
"0x1CC / 0x05EE5DE4" 只出现在      → 0002/0005/0012 的**测试脚本与注释**、build_navv4_local.sh
                                     （没有一处是写寄存器的载荷代码）
```

来源：`out/fuchaz-osd/raw/0007-…patch`、`0011-…patch`、`0013-…patch`、`0014-…patch`（这 4 个已落盘，
清单见 `out/fuchaz-osd/README.md`），其余 10 个在本地克隆 `out/fuchaz-latest/repo` 里对 `origin/main` 复核。

⇒ **他没有去碰可见性字段，没有动 AF，也没有改 `osd_off.c` 一行**。他做的事只有一件：
让基线里现成的 `osd_off.c` 在**正确的时机**跑起来（§1.3）。

### 1.2 他的实现 = navv4 的 legacy `OSDOFF`：install 时 patch + arm + replay

他和我们**共享同一份基线**（`angelevil-code/gx9-nova-menu @ 18e93af`，见 `out/fuchaz-osd/raw/patches-README.md:19`；
注意他这条线把 `navv4/` 自己往前带了 46 个提交，`port/gx9/navv4/` 与他已不同版本），
但 **`osd_off.c` 这 14 个补丁一个都没改**（§1.1 第 1 行），所以两侧的 `port/gx9/navv4/osd_off.c` 是同一套语义：

- 钩点：可见性 applier `0x0407F9AA`，写入 4 B 的 `B.W` 跳到 28 B 跳板 `0x03E9F0C8`
  （`port/gx9/navv4/osd_off.c:18`、`:24`）。
- 过滤：把固件的 11 字可见性记录里的 `v[8]` 清 0，由固件自己的叶子写 `0x05EE5DE4+0x1CC` bit0=0
  （`port/gx9/navv4/osd_off.c:33`；`reports/navv38-2026-12-12.md:15` 的 A 级证据）。
- 关键语义（**legacy**）：

```c
/* port/gx9/navv4/osd_off.c:295-296 */
g.armed = 1u;
replay(g.last_v[0]);        /* 把捕获到的相机记录「武装后」再压一遍 → 平面现在就黑 */
```

即：**install 一次 = 补丁 + 捕获相机记录 + 武装 + 立刻复现一次**。此后 filter 常驻，**每一次** visibility pass 都把 `v[8]` 清 0（`reports/navv38-2026-12-12.md:107` M4：喂一条 `v[8]=1` 的相机形状记录，`+0x1CC` 仍然是 0）。

### 1.3 它跑在 `compose()` 之前（这就是"第一帧"的答案）

`port/gx9/navv4/navanav.c` 的 entry 顺序：

| 行 | 动作 |
|---|---|
| `:1558` | `install()` 装交换漏斗（冻结屏幕） |
| **`:1572-1584`** | `if (cfg.osdoff) { st.osdst = osd_off_install(); … }` ← **平面在这里就黑了** |
| `:1586-1610` | `rec_load()` → `front_looks_like_pixels()` → **`:1609` `compose(r.front, …)`** ← 第一次画我们的菜单 |

所以他的菜单**第一次出现在屏上时，相机 OSD 平面已经是关的**。没有"第一帧带框"这个概念。

### 1.4 他真的开了这个开关，而且真机日志对得上

- 卡 CFG：`OSDOFF=1`（`out/research-ui2/raw/fuchaz_PROGRESS.md:1190`：`CFG OSDOFF=1 SWALLOW=0`；
  `:1221`：`SWALLOW=0 OSDOFF=1 PERSIST=1 LUTAPPLY=2`）。
- 真机通过：**"OSDOFF 菜单内生效，且呼出后未再覆盖"**（同文件 `:1181-1182`）。
- 他自己在补丁里写的动机（`out/fuchaz-osd/raw/0011-our-line-2026-12-11.patch:290-292`）：

```c
/* 2026-12-11: re-arm OSDOFF too.  nav_release() disarms it, so a re-summon used to
 * bring the camera OSD (level gauge / histogram) back while the menu was up again. */
```

> 这句话是**整份报告最硬的一句**：他说的不是"对焦框回来了"，而是**相机的 OSD（水平仪/直方图）整块回来了**。
> 只有"关平面"才会同时消掉这些；"停 AF"只会消掉对焦框。⇒ 他压制的是**平面**，不是 AF。

- 同一台 GX9 上的现场日志（同文件）：
  - 武装时：`osdoff=1 osdarm=1 osd0=0x10001C40`（**bit0=0**，平面关）——`:1912`、`:1920-1921`；
  - 释放后：`osdarm=0 osd0=0x10001C41`（**bit0=1**，平面回）——`:2116`。

### 1.5 他没有"菜单无 AF 框"的截图

`FuchaZ/gx9-firmware-lab` 全树 9 个媒体文件（`git ls-tree origin/main` 复核）：

| 文件 | 是什么 |
|---|---|
| `out/font-w300/*.png` ×4 | 字体字重对比（离线渲染的菜单页） |
| `out/hwlogs/20261209/PANA4258/4260/4263/4269/4272-*.jpg` ×5 | **相机拍桌面的颜色证据**（LUT/GR-HI），不是 LCD 屏幕照 |

`PANA4272-GRHI-MENU-evidence.jpg` 名字里有 MENU，实际是**机身顶视照，屏幕不可读**（已下载核对，
`out/fuchaz-osd/raw/PANA4272-GRHI-MENU-evidence.jpg`）。
⇒ "菜单里没有对焦框"目前只有**用户口头观察 + 机制推断**，**没有他的屏摄**。这是本报告的一处已知缺口（§6）。

---

## 2. 判定：为什么只能是"压制 OSD"

| 假设 | 若成立应看到什么 | 实际证据 | 判定 |
|---|---|---|---|
| **A. 停 AF / 切 MF** | 对焦框消失，但**水平仪/直方图/网格照旧**；且应能在他代码里找到 AF 模式写入 | 他代码里 AF 相关命中 = **0**（§1.1）；`nav_camset.c` 的 `Focus Mode 0x040265CC` 仍 `verified=0` 骨架（`out/fuchaz-osd/raw/PROGRESS.md:2422`；`0013` 补丁里 `Focus Mode` 只出现在被删的页面表 `:3764`）；他自己说 disarm 后**水平仪/直方图一起回来** | **排除** |
| **B. 持续重绘 / 用画面盖住** | 需要 OSD 平面在**我们平面之下** | 相反：OSD 平面是独立扫描平面、**叠在我们合成的 UI 平面之上**（`reports/navv38-2026-12-12.md:44-46`；A 级 dump 表 `:15`）；navv38 的 M4 也证明"画是盖不住的，只能关" | **排除** |
| **C. 压制 OSD 平面** | 整块相机 OSD（框/水平仪/直方图/网格）一起消失；`+0x1CC` bit0=0 | 与 C 完全一致：`OSDOFF=1` 走 applier→叶子写 bit0=0；真机日志 `osd0=0x10001C40`；他自己的注释点名 level gauge/histogram | **成立** |
| D. 他保持 live view、菜单只是叠加 | 需要 AWAY | 他的线**AWAY 已退役**（`out/fuchaz-osd/raw/PROGRESS.md:44`："AWAY 路线已退役；N12 常驻按键钩子…"），用的是"装交换钩 → 冻结帧 + 菜单"（`navv4/navanav.c:1558-1610`）。而且 AWAY 反而不利于这件事——见 §4.1 | **排除** |

**AF 框在哪块平面**：`+0x1CC`（平面 A / `v[8]`）。
理由：11 份真机 dump 里平面 B（`+0x20C`）**一直是关的**（`0x00001000`，`reports/navv38-2026-12-12.md:17`），
而我们能看到对焦框；他这条 legacy 路径**只清 `v[8]`、明写不碰 `v[9]`**
（`port/gx9/navv4/osd_off.c:153-155`：`/* LCD only; never v[7]/v[9]/v[4..6] */`），却看不到框
⇒ 框在平面 A。**等级 B**（navv38 报告 `:118`、`:256` 原本把它列为未证，本条把它收窄）。

---

## 3. 为什么他没事、我们第一帧就漏（时间轴对照）

```
FuchaZ（legacy OSDOFF=1，冻结帧）              我们 navv41（AWAY=1 + OSDMENU=1）
────────────────────────────────────          ────────────────────────────────────────────
entry(): install() 冻结交换                      entry(): osd_off_install_menu()
   ↓                                              · 打 applier + 28B 跳板，但 armed=0
osd_off_install()  ← 平面在此刻关                 （navv41/navanav.c:5018）
   · patch 0x0407F9AA                            · 相机 OSD 原样（"OSDMENU 不装"时更彻底：
   · 捕获 11 字记录                                 AWAY 卡 osdskip=1，一次都没装，
   · armed=1 + replay                              navv41:5000-5004 / navv38 报告 :60-64）
   ↓                                            ↓
compose() 第一次画菜单                           Fn2 tap → hook_swap 里 away_try_menu()
   · 此刻 bit0 已经是 0                            **先合成菜单**（navv41:2915-2916）
   ↓                                              合成成功后才置 latch：
菜单期间每次 visibility pass                        st.osdwant=1; st.osdpending=st.osdmenu;
   · filter 常驻 → v[8]=0（M4 自愈）                （navv41:2926-2928）
   ↓                                            ↓
退出 disarm → replay 恢复                        10 ms 看门狗 nova_wd_tick():
                                                   if (st.osdpending) { 试一次
                                                     (osd_off_menu_hide / menu_show);
                                                     st.osdpending=0;
                                                     if (失败) st.osdfail++ }  ← **只一次，不重试**
                                                     （navv41:2606-2622）
                                                ↓
                                              结果：第 1 帧（乃至前几帧）带着相机 OSD；
                                              hide 成功后常驻（M4），但那一帧已经补不回来
```

**"按一下键才消失"的两种可能**（都用日志可判，见 §5 EXP-3）：

1. **时序**：hide 只在合成**之后**那一个 tick 发生，第一帧无论如何带框；按键只是让人注意到它。
2. **那次唯一尝试失败**：`osd_off_menu_hide()` 需要拿锁 `0x13` 驱动一次 builder pass，
   `osdpending` 失败也照样被清零（`navv41:2613-2621`：失败只 `st.osdfail++`），**不会重试**；
   下一次状态变化（关菜单/重开）才会再排一次。

> 注意：**这两条都不影响他**——他是"进菜单前就已经黑"，而且 filter 常驻后每帧自愈（M4）。

---

## 4. 我们照抄的具体步骤

### 4.0 先明确"抄什么"

| 不抄 | 抄 |
|---|---|
| 地址（我们与他**本来就是同一份** `osd_off.c`） | **顺序**：关平面必须早于**第一次合成** |
| "关一次就完事" | **持续**：filter 保持 armed，每帧自愈；失败要重试 |
| "停 AF" | 别碰 AF（`camset` 还是骨架，且停了也不消水平仪） |

字段速查（两侧同源）：

| 东西 | 地址 / 字段 | 写者 |
|---|---|---|
| 可见性 applier（钩点） | `0x0407F9AA`，装 4 B `B.W` | `osd_off.c` install |
| 跳板 | `0x03E9F0C8`（28 B，`B.W` 回跳 `0x0407F9AE`） | 同上 |
| OSD 平面 A 使能 | `v[8]` → `0x05EE5DE4+0x1CC` **bit0=0** | 固件叶子（我们只改 v[8]） |
| OSD 平面 B 使能 | `v[9]` → `+0x20C` bit0（可选超集） | 同上（`both=1`） |
| 捕获相机记录 | builder `0x0406C2B2`，锁 `0x13`（`0x0406C278`/`0x0406C6D6`） | `one_pass()` |

### 4.1 方案 A（零改码，今天就验）：`AWAY=0` + `OSDOFF=1`

这正是他的配置；`AWAY=0` 就是"冻结帧 + 菜单"，与他同型。

- 改 `a:\NOVAHOLD.CFG`：`AWAY=0`（现值 1，`port/gx9/navv41/cardconf/NOVAHOLD.CFG:4`）、
  `OSDOFF=1`（现值 0，同文件 `:25`）、`OSDMENU=0`（现值 1，同文件 `:12`，避免两套逻辑同时开）。
- 代码路径：`navv41/navanav.c:5006` 的 `else` 分支 → `osd_off_install()` **legacy**，
  与 `navv4/navanav.c:1578` 完全同一条路。
- 预期：菜单出现时**一格对焦框都没有**，且水平仪/直方图/网格一起没有。
- 代价：**失去 AWAY 的实时取景**（这是 navv28 起做 AWAY 的目的）。所以方案 A 只用来**判因**，
  不作为最终形态。

### 4.2 方案 B（保留 AWAY，推荐）：两段式开菜单 —— `latch → hide → compose`

要点：**tap 被发现的那一个 tick，先把平面关掉；下一个交换才允许合成菜单。**

改 `port/gx9/navv41/navanav.c` 三处（都在看门狗任务里，不碰显示回调）：

1. **tap 分支**（`:2910-2914`）：在 `st.away_want = 1u;` **之前**排队 hide：
   ```c
   if (act == AWAY_ACT_TAP) {
       if (st.osdmenu) { st.osdwant = 1u; st.osdpending = 1u; }  /* 先关平面 */
       st.away_want = 1u;        /* 但合成要等 osdon==1 才允许 */
       ...
   }
   ```
2. **合成闸门**（`:2915`）：`if (st.away_want && (!st.osdmenu || st.osdon)) { … away_try_menu() … }`
   —— 平面没确认关掉就不合成（大不了晚 1 帧开菜单，1 帧 ≈ 16 ms，肉眼无感）。
3. **看门狗 OSD 块**（`:2606-2622`）：失败**不清** `osdpending`，加一个有界重试
   （例如 `osdtries < 3` 或 50 ms 内每 tick 重试），成功再置 `st.osdon` 并唤醒合成。
   关菜单方向（`osdwant=0`）同样重试；实在失败就保持 disarm（直通），由下一次 pass 自己恢复。

> 顺便说清一件事：AWAY 卡上的 `osdskip=1`（`navv41:5000-5004`）**本身没错**——AWAY 飞行的取景是相机的
> 实时画面，飞行全程关 OSD 会把曝光信息也一起关掉。所以我们**不改** `osdskip`，只改 §4.2 的 1–3 条顺序。

### 4.3 要不要配置开关

- 建议新增 `OSDORDER=1`（默认 1）作为两段式的总开关，置 0 回到 navv41 的旧顺序 ——
  便于一次上机做 A/B（同卡只改一个键）。
- `OSDMENU=0` 保留为"整条关闭"（navv38 报告 `:120`），`OSDOFF` 语义不动（legacy）。

### 4.4 不要做的事

1. **不要直接写 `0x05EE5DE4+0x1CC`**：相机的 builder 会按自己的状态重建记录再压回来，
   navv38 的 M4 就是在证明这件事（`reports/navv38-2026-12-12.md:107`）。
2. **不要只关一次**：`osd_off_menu_hide()` 是一次 pass；要让它保持 armed（现在成功后确实保持），
   并且**失败必须重试**。
3. **不要试图用画面盖住**：平面顺序不允许（§2 假设 B）。
4. **不要去停 AF**：既没有证据，也会破坏"AF/AE 长按呼出"的产品语义（`out/fuchaz-osd/raw/PROGRESS.md:44`、`:708`）。

---

## 5. 下一步实验（**一次上机**就能判定）

### EXP-1（主判据，不改代码）：他的配置 vs 我们的配置，各飞一次

| 卡 | CFG | 期望 |
|---|---|---|
| **A（= 他）** | `AWAY=0`、`OSDOFF=1`、`OSDMENU=0` | 菜单里**完全没有**相机 OSD |
| **B（= 现状）** | `AWAY=1`、`OSDOFF=0`、`OSDMENU=1` | 第一帧能看到对焦框（复现用户报告） |

操作：插卡 → 菜单出来 → **手机连拍/慢动作拍第一帧** → 进 LUT 页翻两下 → 再拍 → 退出 → 收 `NOVAHOLD.LOG`。

**判据表**（A 卡）：

| 看到什么 | 结论 | 下一步 |
|---|---|---|
| 对焦框、水平仪、直方图、网格**全没了** | **压制 OSD 成立**（且 legacy 顺序在真机有效） | 照 §4.2 做两段式，保留 AWAY |
| 只有对焦框没了，水平仪/直方图还在 | 我们的平面模型错了（框不在 `v[8]` 这块） | 回查 `osd-deep` 的 dump，重定平面 |
| 对焦框还在 | install 失败或 `+0x1CC` 不是使能位 | 看 `osdst/osdoff/osdarm/osd0`（`navv41:3717-3733` 的日志字段） |
| A、B 都还有框 | `+0x1CC` bit0≠平面扫描使能 | 需要重新做 navv38 M3 类离线验证 |

**同时读 B 卡的 4 个字段**（这一步决定"我们该改哪里"）：

- `osdfail>0` → **那次唯一尝试失败**（问题在重试）；
- `osdfail=0` 且 `osdms=0`、`osdsw=1`，但第一帧仍有框 → **顺序问题**（hide 晚于第一帧）；
- `osdms=0x3B`（`OSD_WHY_MENU`）→ hide 没把 bit0 压到 0；
- `osdms=0x31` → applier 站点被别人改过（fail-closed）。

### EXP-2（排除"停 AF"）：菜单开着时，镜头还在不在自动对焦

不求人：**在 A 卡（OSDOFF=1）上把菜单开着，把镜头从近物慢慢转到远物**。

- 画面还在重新合焦/镜头有动作 → **AF 没停**，只是**没画** ⇒ 压制 OSD 成立；
- 完全不动、退出菜单才合焦 → 才需要考虑"停 AF"假设（目前**没有任何证据**支持）。

补充判据（更省事）：**看水平仪**。整块平面关掉，水平仪/直方图必须一起没了；
如果他的菜单里水平仪还在、只有对焦框没了——那才说明是 AF 层面的东西。他补丁里的原话
（`0011:290-292`）已经反向回答这一点：disarm 后"level gauge / histogram"会回来。

### EXP-3（可选，同一趟）：给方案 B 验顺序

改完 §4.2 后，同卡 `OSDORDER=1` 飞一次：菜单第一帧起就没有框，且 `osdfail=0`、`osdsw=1`。
若偶发一帧有框，看 `osdtries` 是否 >1（说明第一次 hide 撞锁，重试救回来了）。

---

## 6. 未证 / 反证条件（别当成已验证）

1. **"他的菜单真的没有对焦框"是用户的口头观察**，没有他的屏摄（§1.5）。若以后拿到他的菜单屏摄，
   以屏摄为准；本条一旦被推翻，§2 的判定要重做。
2. **AF 框在平面 A（`v[8]`）是 B 级推断**（§2 末尾）。EXP-1 的 A 卡可以直接证实/推翻。
3. **他只在 2026-12-11 的卡上验过 `OSDOFF` 生效**（`out/fuchaz-osd/raw/PROGRESS.md:1181-1182`），
   之后（12-12 的 §66–§69）他换了卡，日志里是 release 后的 `osd0=0x10001C41`（正常恢复），
   **没有新一轮"菜单内"的 OSD 记录**。也就是说"他现在这张卡也开着 OSDOFF"是从 CFG 与代码推断的，
   不是最近一次真机日志直接证明的。
4. **"按一下键才消失"的成因未定**（时序 vs 单次失败），EXP-1 的 B 卡日志能给答案。
5. **reopen（AF/AE 长按唤回）路径里，rearm 与那次 compose 的相对顺序**只能从补丁 hunk 推断
   （`0011:290-296` 那段在 install 段内、早于 `logged_final` 与日志），**没有他的 `navv4/navanav.c` 全文无法逐行核对** → **B**。
   不过这条不影响主结论：初次进菜单的顺序我们已在基线 `port/gx9/navv4/navanav.c` 上逐行核对过（§1.3）。

---

## 7. 来源

**他的仓库**（`https://github.com/FuchaZ/gx9-firmware-lab`，`main @ 09150d1`，2026-12-12）：

| 内容 | 位置 |
|---|---|
| PROGRESS 全文（174,968 B，抓取 2026-12-12T14:50Z，sha256 `d4ccabbf0f6fd5a5…`） | `out/research-ui2/raw/fuchaz_PROGRESS.md`；本地副本 `out/fuchaz-osd/raw/PROGRESS.md` |
| AWAY 已退役 / N12 常驻键钩 | 同上 `:44`、`:708`、`:826` |
| `OSDOFF` 菜单内生效（真机） | 同上 `:1181-1182` |
| 卡 CFG `OSDOFF=1` | 同上 `:1190`、`:1221`、`:1315`、`:1785` |
| 武装即关平面 / 释放即恢复的日志 | 同上 `:1912`、`:1920-1921`、`:2116` |
| camset `Focus Mode 0x040265CC` 仍是骨架 | 同上 `:2422`；`out/fuchaz-osd/raw/0013-…patch:3764` |
| 补丁集（0001–0014）与 README | `out/fuchaz-osd/raw/patches-README.md`（= `patches/gx9-nova-menu/README.md`） |
| reopen 重装 OSDOFF（含 level gauge/histogram 原话） | `out/fuchaz-osd/raw/0011-our-line-2026-12-11.patch:290-296` |

**我们自己的代码/报告**：

| 内容 | 位置 |
|---|---|
| legacy `OSDOFF` 语义：arm + replay | `port/gx9/navv4/osd_off.c:18,24,33,295-296` |
| legacy filter **只清 `v[8]`**，明写不碰 `v[9]` | `port/gx9/navv4/osd_off.c:153-155` |
| entry 里 OSDOFF 在 compose 之前 | `port/gx9/navv4/navanav.c:1572-1584` → `:1609` |
| AWAY 卡 `osdskip=1`（一次都没装） | `port/gx9/navv41/navanav.c:5000-5004` |
| menu-scoped 只装不武装 | `port/gx9/navv41/navanav.c:5018` |
| 先合成、后置 latch | `port/gx9/navv41/navanav.c:2915-2928` |
| 看门狗一次尝试、失败不重试 | `port/gx9/navv41/navanav.c:2606-2622` |
| `both` 才清 `v[9]`（legacy 不清） | `port/gx9/navv41/osd_off.c:163`；install 在 `:329-330` |
| OSD 平面在 UI 平面之上（A） | `reports/navv38-2026-12-12.md:15,44-46` |
| M4：武装后相机重建也翻不回来 | `reports/navv38-2026-12-12.md:107` |
| AF 框在 A 还是 B 原本未证 | `reports/navv38-2026-12-12.md:118,256` |
| 我们的顺序错了（同结论，来自上游源码） | `reports/research-ui2-2026-12-13.md:21` |
| 卡 CFG 现值 | `port/gx9/navv41/cardconf/NOVAHOLD.CFG:4,12,25` |
