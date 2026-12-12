# navv39 — navv36 + **胶片选择器**（Looks 页 = 12 个胶卷筒 / 4×3 / 真的换表）

> 2026-12-12 · 交付目录 `port/gx9/navv39/` · 发布物 `out/GX9LDR_NAVV39.BIN`
> （**277 772 B**，sha256 `2c35f7fa…e5e03c1a`，两次独立链接 + 两次封装均逐字节相同）
> 基线：**navv36**（发布 BIN sha256 `8004795d…e72bc6`）**整目录复制**；`navv36` 及更早的
> `navv2..navv35`、`navv37/navv38`、`repo/`、`_todo.json`、`CURRENT.md`、`verify_all.sh`、其他卡包
> **一个字节都没改**（构建对受保护树 + 40 个已发布 BIN + 共享检查器做前后 sha256 校验）。
> **真机未跑**：下面的结论来自（A）卡表/固件字节、（A）unicorn 逐字节离线、（A）代码；
> 未证项见 §7。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| 这一版做什么？ | 把 `Looks` 页从"三行文字（LUT On/Off、LUT select、LUT strength）"换成**胶卷选择器**：4×3 共 12 个 2D 胶卷筒卡片，每格是**那条 look 自己的颜色**（烘表），方向键选、SET 真的把对应 `NOVALU<n>.BIN` 送进 LUT section、`NOVAUI.CFG` 记 `LUTSEL=n`，Fn2 回取景。 |
| 每格画什么？ | 胶卷筒：筒身（圆角矩形，填该 look 的**中灰 patch** = 它的整体调性）、上下钢盖（深 6 px）、中部浅色标签带（14 px）里放**肤色/天空/植被三个 47→10px 小色块**、左侧 4 px 半透明白高光；选中时**筒外 2 px 琥珀框 + 名字琥珀**。全部是 `g_fill`/`g_rrect`/`g_rframe`/`g_textb_cfit`，**没有图像解码、没有运行期算色**。 |
| 色卡数据从哪来？ | **烘进 C**：`swatch_chart.h` 的 `CARD[12][15][3]`（540 B），由 `tools/mk_swatches.py` 用**上游 `lutc.c` 的同一套算术**（`cell`/`lut9_sample`/`q8_code`）从 12 张真实 9³ 表算出：4 个固定探针（肤色/天空/植被/红）+ 11 级灰楔。生成器把结果与 `reports/filmui-research-2026-12-12.md` §3.3 的**烘表逐字节对过**（11 行完全一致；第 4 行按 lead 要求换成"青橙"，同法重算，见 §2.3）。另写一份同字节的 `out/NOVASW.BIN` 供检查，**载荷不读它**。 |
| 真的能换 look 吗？ | **是**。SET → `lut3d_look_apply(n)` → 读 `a:\NOVALU<n>.BIN`（2948 B，格式与 `NOVALUT.BIN` 相同）→ 全套校验（magic/version/header/nodes/mode/flags/crc32/节点范围）→ 替换纯卡表 → 100% 强度重建 → 走**原有** `lut3d_menu_apply(1,1)` 写两个 live section；同时 `film_cfg.c` 一次读改写把 `LUTSEL=n`、`LUTSTR=4` 写进 `a:\NOVAUI.CFG`（其它字节全保留，写完读回比对）。12 条逐条验证（§5 G5）。 |
| 按键？ | 胶片页上：`←/→` ±1 格、`↑/↓` ±4 格（跨行，边界**绕回**）、`SET` 应用、`Fn2` 回取景（走既有 BACK 释放路）。**只在这一页**拦住左右键；第 0 页左右仍然是翻页（测试 G4 明确验证）。 |
| 没有 `NOVALU<n>.BIN` / 文件坏了？ | 校验在读入前完成 → **section 和 CFG 一个字节都不动**，底部提示"没有胶片表"，不崩、不黑屏（G6）。没有 `NOVALU.TXT` → 用烘进 C 的中文名；没有 `NOVAUI.CFG` → 正常打开，默认第 0 格。 |
| AWAY=0 还是 navv36 吗？ | **是，逐字节**：`test_navv39_equiv.py` 用 navv36 的 14 个场景（帧/整空间 store 审计/日志/固件补丁字/卡文件/IO 计数）对**已发布 navv36 BIN** 比对，**182/182 通过**。新增的读文件只发生在"打开第 6 页"或"按 SET"时，14 个场景都不进这两条路。 |
| 断言多少条？ | 本版自有 **745 条**：静态 **69** + 胶片页 **315** + AWAY=0 等价 **182** + 按键采样器（继承 navv36，仍通过）**126** + 烘表生成器 **13**（`mk_swatches.py --selftest`）+ 卡构建 **40**。构建一条命令全部跑完，任一条失败不出 BIN。 |
| 上机一句话？ | 插桌面 `GX9卡-navv39-胶卷`：开机取景是**青橙**；点一下 Fn2 进菜单，右翻到第 6 页（标题"胶片"，右上 `7/9`）→ 4×3 胶卷筒，青橙格是琥珀框；方向键移动、SET 换 look（画面立刻变）、Fn2 回取景；关机再开仍停在刚选那条。 |

---

## 1. 卡（桌面，直接拷到 SD 卡根目录）

`GX9卡-navv39-胶卷/`（19 个文件，全 8.3 名，无子目录）：

| 文件 | 内容 |
|---|---|
| `GX9LDR.BIN` | `out/GX9LDR_NAVV39.BIN`（277 772 B，sealed） |
| `NOVAHOLD.CFG` | `AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 AWAYDOT=1 REAL=0 AWAYBOTH=1 AWAYLOG=1 ...` + 实测键掩码 |
| `NOVAUI.CFG` | `LUTSTR=4` / `LUTSEL=4`（青橙 = 第 4 格；开机高亮它） |
| `NOVALANG.BIN` | `out/NOVALANG_NAVV39.BIN`（80 736 B）：navv8 的 86 条中文 + 12 个片名 + 胶片/移动/应用/返回 + 4 条提示 |
| `NOVALUT.BIN` | 青橙表（与 `NOVALU4.BIN` 逐字节相同 = 开机直通时 arm 的那张） |
| `NOVALU0..11.BIN` | 12 条胶片表（每条 2 948 B） |
| `NOVALU.TXT` | 12 个中文名，一行一个（可改；载荷里另烘了同样的名字） |
| `怎么做.txt` | 上机步骤、日志读法、注意 |

**12 条 look（格子顺序 = NOVALU 编号 = `CARD` 行号）**

| # | look | 名字 | # | look | 名字 |
|---|---|---|---|---|---|
| 0 | portra-400 | 波特拉 400 | 6 | kodak-2383 | 柯达 2383 |
| 1 | portra-160 | 波特拉 160 | 7 | eterna | 埃特纳 |
| 2 | ektar-100 | 埃克塔 100 | 8 | gold-200 | 柯达金 200 |
| 3 | velvia-50 | 维尔维亚 50 | 9 | pro-400h | 富士 400H |
| 4 | **teal-orange** | **青橙**（默认） | 10 | acros-100 | 阿科斯 100 |
| 5 | classic-chrome | 经典铬 | 11 | mono-soft | 柔和黑白 |

---

## 2. 胶片页（现在）

### 2.1 网格

```
   x:  20    193    366    539                     cell 160 x 96
y= 96 +-----+------+------+------+      gap x = 13, gap y = 12
      |  0  |  1   |  2   |  3   |      右缘 539+160 = 699 ≤ 720
y=204 |  4  |  5   |  6   |  7   |
y=312 |  8  |  9   | 10   | 11   |      下缘 312+96 = 408 ≤ 444（提示条）
      +-----+------+------+------+
```

格内：胶卷筒 96×56，位置 `(cell_x+32, cell_y+6)`；钢盖 96×6 在筒身上下；标签带
`(cx, cy+21, 96, 14)`，上面三个 10×8 色块（x = cx+7+k·14）；高光 `(cx+5, cy+8, 4, 38)`；
名字 `F_XS` 居中于 `cell_x+80`，基线 `cell_y+80`；选中框 `(cx-3, cy-3, 102, 62, r=8, 2px)`。

### 2.2 为什么是 720 宽而不是 864

任务建议 864×480（x0=32，cell 188）。**做不了，且原因不是排版而是渲染器**：上游
`repo/developer/src/gfx.c` 的 `g_band()/g_clip()/g_present()` 全部硬编码 `SCR_W=720`，
`ui.c` 的整页也是 720 光栅；把它拉宽会改**所有页**的像素，也就毁掉 "AWAY=0 与 navv36 逐字节
等价" 这条硬要求（`gfx.c` 是只读输入，构建里按 sha 校验）。所以按调研报告 §2 末尾给的
**720 回退组**落地：`x0=20, cell 160, gx=13`，**行 y 值原样保留**（96/204/312），右 144 px
仍归固件。这是 lead 允许的"做不了就退回 720 并写清"。

### 2.3 色卡怎么算

`tools/mk_swatches.py`：对每条 look 的 `NOVALUT.BIN`（32 B 头 + 729 节点）先做**逆
`lut3d_pack()`** 还原成 9³ 表（8 个奇偶子格，顺序 `{0,4,1,2,5,6,3,7}`；`--selftest` 用
`pack(unpack(x))==x` 证明），再用**上游 `lutc.c` 的算术**（`cell()` / `lut9_sample()` /
`q8_code()` / BT.601）取 15 个 patch：

* patch 0..3：4 个固定探针（8-bit YCbCr）——肤色 `(154,132,168)`、天空 `(128,176,112)`、
  植被 `(108,104,108)`、红 `(96,96,208)`；
* patch 4..14：11 级灰楔 `(v,v,v), v=i*255/10`。

结果 `CARD[12][15][3]` **烘进 C**（`swatch_chart.h`，540 B），运行期只读字节画矩形。
生成器与 `reports/filmui-research-2026-12-12.md` §3.3 的烘表**逐字节比对**：报告里 12 行中的
11 行完全一致；第 4 行按 lead 的交付要求从报告里的 PROVIA 100F **换成"青橙"**（`NOVALUT.BIN`
就是青橙，`LUTSEL` 必须指向它），同法重算并固定在生成器里。`--verify` 会从 12 张真实表重算
180 个 patch 并同时比对 `out/NOVASW.BIN` 与头文件。

### 2.4 名字

* 烘进 C：`CARD_NAME[12]`（UTF-8 中文）。
* 卡可覆盖：`a:\NOVALU.TXT`，一行一个名字，≤ 23 B；`#` 开头是注释，空行不算一格，
  **超长行整行跳过并占用该格**（不截断半个 UTF-8 码点），该格回落到烘的名字。
* 兜底：索引越界才用 `LOOK 1..12`（`looks_grid_default_name()`，G6 断言）。
* 中文字形来自 `out/NOVALANG_NAVV39.BIN`（navv8 的 86 条 + 12 个片名 + 页面词），
  内建 Barlow 没有 CJK —— 和整个中文菜单走同一条 `i18n_glyph()` 路。

### 2.5 按键与持久化

| 键 | 胶片页（第 6 页） | 其它页 |
|---|---|---|
| ← / → | 选中 ±1（0↔11 绕回） | 翻页（navv3 原样） |
| ↑ / ↓ | 选中 ±4（跨行，绕回） | 列表移动（原样） |
| SET | `lut3d_look_apply(sel)`：读 `NOVALU<n>.BIN` → 写两个 live section；`film_cfg_write_look()` 写 `LUTSEL=n` + `LUTSTR=4` | 原样 |
| Fn2 | 返回 1 = 既有 BACK 释放路 → 回取景 | 原样 |

进入第 6 页时读 `NOVAUI.CFG` 的 `LUTSEL` 决定高亮格（开机 `PAGE=6` 也一样）。
**AWAY 卡开机时也按 `LUTSEL` 应用 `NOVALU<n>.BIN`**（同一个 `lut3d_look_apply()`）：所以关机再开
回到的是**刚选的那条 look**，不只是格子高亮；`LUTSEL` 缺失/越界/对应文件缺失时回落
`NOVALUT.BIN`（青橙），与旧卡行为一致。G5b 用 LUTSEL=0/6/11 和"缺 NOVALU7"各验一次。

### 2.6 与 navv36 的关系

* 页面模型：第 6 页现在是 12 行（一格一条），没有值列表；`ui_draw_page()` 对第 6 页走
  网格分支，`ui_row_box()/ui_draw_row()` 返回/重画单格，`ui_draw_preview()/ui_preview_box()`
  为空（网格没有预览卡）。
* **零写卡**：会话期只读 `NOVALU.TXT`（首次进第 6 页一次）与 `NOVALU<n>.BIN`（每次 SET 一次）；
  唯一写是 SET 成功后的 `NOVAUI.CFG`。
* 继承自 navv36 的 AWAY 直通、nonce、采样器、释放路径**全部未改**；navv36 的 AWAY 测试套件
  不再作为本版门禁——因为"第 6 页把左右键留给网格"正是本版要的行为，不是回归（采样器套件
  126 条仍全过）。

---

## 3. 构建与验证（一条命令）

```bash
cd port/gx9/navv39 && sh build_navv39.sh
```

构建依次做：受保护树/40 个发布 BIN/共享检查器前后 sha 校验 → 编译 → 两次独立 link + 两次
封装比对 → 语言包生成并钉 sha → `tools/mk_swatches.py --selftest/--verify` → `check_navv39.py`
（69）→ `test_navv39_equiv.py`（182）→ `test_navv39_grid.py`（315）→ `test_navv39_kp.py`（126）
→ 写 `out/GX9LDR_NAVV39.BIN` + `out/NOVALANG_NAVV39.BIN` → `mk_cards_navv39.py` 写桌面卡 →
再校验受保护树/BIN 没变。任一步失败不出 Artefact。

单独跑：

```bash
python -B test_navv39_grid.py --bin out/navv39.sealed.bin --nm out/navanav.nm.txt \
       --chart swatch_chart.h --pack out/NOVALANG_NAVV39.BIN --luts ../../../out/luts
python -B test_navv39_equiv.py --bin out/navv39.sealed.bin --parent ../../../out/GX9LDR_NAVV36.BIN \
       --parent-nm ../navv36/out/navanav.nm.txt
python tools/mk_swatches.py --selftest
```

**断言分布**

| 套件 | 条数 | 覆盖 |
|---|---|---|
| `check_navv39.py` | 69 | 镜像/trailer/符号/零写/无解码/烘表/语言包/基线不动 |
| `test_navv39_grid.py` | 315 | G1 几何（12 格逐格 + 66 对不重叠 + 48 个方向转移）、G2 每格像素、G3 烘表、G4 按键、G5 12 张表逐条 SET、G5b 开机持久化、G6 回退、G7 字形 |
| `test_navv39_equiv.py` | 182 | 14 场景 AWAY=0 对 navv36 逐字节（帧/日志/store/补丁字/卡文件/IO） |
| `test_navv39_kp.py` | 126 | navv36 的按键采样器（本版未改） |
| `tools/mk_swatches.py --selftest` | 13 | 逆 pack 往返、cell/q8 边界、身份表回读、mono 中性、烘表对报告 |
| `mk_cards_navv39.py` | 40 | 载荷 seal、12 表格式、NOVALUT==NOVALU4、8.3、语言包字形、CFG |
| **合计** | **745** | |

---

## 4. 日志（卡根 `a:\NOVAHOLD.LOG`）

沿用 navv36 的字段（本版**没有加日志字段**，免得破坏等价）。看三处：

* `verdict=HOOKED` / `away=1 awaystate=pass`：直通 + LUT 钩子都在；
* `lutflags=0x07 lutmode=7 lutstr=4 lutstrp=100`：SET 后的表是完整 YCbCr、100%；
* `awaytap/awayseen/awayfn2` 随 Fn2 增长：键真的被看到。

---

## 5. 未证 / 限制（**真机未跑**）

1. **真机一次都没跑**：所有"应看到"是离线 unicorn + 字节级验证的预期，不是实测。
2. **864 宽未做**（§2.2）：720 是硬约束；调研报告 §2 的 864 坐标没落地。
3. **多表热切换的容量**：12 张表不进 BIN（每张在卡上），SET 时读卡一次；卡上 12×2948 B
   ≈ 35 KB，1 MB 槽位绰绰有余，但**菜单运行期读文件的真实耗时未在相机上测**（离线
   p_file_read 是模拟）。首次按 SET 可能有一帧级的卡顿风险——未证。
4. **中文字形**：只能证明 pack 里有这些码点、离线渲染出图（§6）。真机面板 4bpp 下的
   可读性未证。
5. 第 6 页不能再用左右键翻走（设计如此）：要离开请 Fn2 回取景再进，或先翻到别的页。
   第 7/8 页（Operation/Audio）从第 6 页不可达 —— 接受这个取舍，因为"网格用满 ←→"是需求。
6. `NOVASW.BIN` 已按 lead 要求"烘进 C"，卡上**不带**它；`out/NOVASW.BIN` 只是检查用。

---

## 6. 产物

| 路径 | 内容 |
|---|---|
| `out/GX9LDR_NAVV39.BIN` | 277 772 B，sha256 `2c35f7fa05db4ac40d9cf075464d363138dab697371615a783c7e765e5e03c1a` |
| `out/NOVALANG_NAVV39.BIN` | 80 736 B，sha256 `a5ff11ba…b9af3aae5` |
| `out/NOVASW.BIN` | 540 B 烘表（= `swatch_chart.h`，载荷不读） |
| `port/gx9/navv39/swatch_chart.h` | 生成的 `CARD[12][15][3]` + `CARD_NAME[12]` |
| `tools/mk_swatches.py` | 烘表生成器（`--selftest/--verify`） |
| 桌面 `GX9卡-navv39-胶卷/` | §1 的 19 个文件 |
| `out/film-page-720.png` | 离线渲染的第 6 页（720 + 右 144 灰条），肉眼核对用 |
| `reports/navv39-2026-12-12.md` | 证据链报告 |
| `README.md`（本文件） | 交付说明 |

---

## 7. 目录里新增/改动的文件

新增：`looks_grid.c/.h`、`film_cfg.c/.h`、`swatch_chart.h`（生成）、`mklang_v39.py`、
`lang_extra_navv39.txt`、`lang_zh_navv39.txt`、`check_navv39.py`、`test_navv39_grid.py`、
`mk_cards_navv39.py`。
改动：`navanav.c`（第 6 页路由 + SET）、`ui.c`（第 6 页网格分支 + 提示词）、
`lut_hook.c/.h`（`lut3d_look_apply()` + 12 look 路径）、`build_navv39.sh`（名称/门禁/语言包）、
`navv39_harness.py`、`test_navv39_equiv.py`（父 = navv36）、`test_navv39_kp.py`（仅改名）。
未动：`nav_pages_v8.*`（第 6 页的模型仍存在，但页面渲染分支在 `ui.c`）、`lut_cfg.*`、
`nav_store_v4.*`、`repo/`、`navv2..navv38`。
