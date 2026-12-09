# navv11 — navv10 + 相机第 9 页的**真读真写**（+ 第 2/3 页的明确降级）

本目录是**纯新增**产物：`port/gx9/navv10/`（以及 navv2…navv9、`novahold/`、`novanav/`、`hookdraw/`、`repo/`）
全部是**只读输入**。`build_navv11.sh` 在构建前后各校验一次受保护目录清单（`out/protected-before.txt`，
路径/大小/mtime，`out*` 与 `__pycache__` 剪掉）与 **14 个 BIN 的 sha256**（9 个已发布 + navv2…navv10），
`test_navv11_guard.py` 另钉住 14 个 BIN + 4 个语言包 + 2 个共享语言目录。任一变化即拒绝出包。
所以“没动 navv10 及以下”是**构建关卡**，不是承诺。

- 产物：`out/GX9LDR_NAVV11.BIN`（GXLD + **40 B GX9S 自校验尾**，**229,840 B**；裸包 **229,800 B**
  `7782e08a…`；封尾 `08d1b7c0…`；入口符号 `0x00A13008`）
- 语言包：`out/NOVALANG_NAVV11.BIN`（**75,008 B**，`7a5365dd…`，**就是 navv10 的那一份，逐字节相同**）
- 构建：`sh port/gx9/navv11/build_navv11.sh`（全离线，约 75 s；两次独立链接逐字节相同）
- 断言：**本版新增 636 条**（6 组，0 failed）+ **navv10 的 466 条父级门禁全部重跑通过**
- 桌面卡：`GX9卡-navv11-真读写`（`OSDOFF=1 MUTEKEY=2 REAL=1 P9REAL=1`）与
  `GX9卡-navv11-对照`（同一份 BIN，只有 `REAL=0`），各含封尾 BIN + `NOVALANG.BIN` + `NOVAHOLD.CFG`
  （`check_card_cfg.py` **PASS**）+ `怎么用.txt`

---

## 0. 一页纸（数字先给）

| 问题 | 答案 |
|---|---|
| 相机第 9 页 22 行里，真读了**几行** | **17 行**（16 行对上值表 → 显示索引；1 行 `0x0008` 有字段但 `sub==0` → 显示「?」只读）；5 行没有字段 |
| 真写了**几行** | **16 行**（`items.json` 里 sub 表非空、过 level-2 闸门的行），走固件自己的 level-2 commit + 回读校验 |
| 离线用真固件字节证通几行 | **16/16**（写→回读→还原）。`0x0007 Stabilizer` 需要选值 `0x05`：写 `0x01` 会被 setter 改写回 `0x04`、写 `0x02` 读回 `0x05`；选 `0x05` 稳定通过（详见 §7.2） |
| 4 个 `sub==0` 行怎么走 | **level-1**（`P9L1` 语义照 navv10 的 `P0L1`；默认 1 = 调固件打开处理器并交还屏幕）。另外 2 个“有值表但 case 落默认”的行（`0x0023/0x001F`）也走 level-1，共 **6 行** |
| 5 个位域怎么保证不误伤别的位 | 写只走固件 case 体，固件自己 `bfi` 读-改-写。真固件字节实测：`mirror+0x390C` bit3/4/8/9 四项、`mirror+0x3910` bit11，逐位验证“其余位不动” |
| 页 2/3 怎么处理 | **只预览**：32/21 行全部带 `*`、值「?」、**0 次字段读、0 次字段写、0 次 level-2 调用**；`P23L1=1`（默认）时 SET 只发 level-1 打开相机自己的界面。真固件字节证明 **24/32 与 16/21 的默认行一个声明字段都不改** |
| `REAL=0` | 与 **navv10 逐字节等价**（帧 0x800000 B、每步哈希、日志字段、站点全部相同；只有 `gxld=`/`seal=` 两个“镜像自身”字段不同） |
| `P9REAL=0` | 页 9 还在菜单里，但 **22 行全只读**（「?」+ `*`）：0 次字段读、0 次写、0 次固件调用；页数/页号不变（隔离用） |
| 页 0 的行为 | **一字不变**：`page0_live.c/h`、`page0_page.c/h` 与 navv10 逐字节相同；页数与 p0 日志格式不变；navv10 的 466 条断言全部重跑通过 |
| 真机跑过吗 | **没有**。16/16 行用真固件字节离线证通；`0x0007` 的值映射语义、level-1 的屏幕交接、写后相机会不会重新取景都**未证实** |

---

## 1. 这一版到底做了什么

navv10 的菜单是 10 页（navv9 的 9 页 + 相机页 0 作为第 10 页）。navv11 在**不动这 10 页任何一行**
的前提下，追加**三页**（`REAL=1` 时，13 页）：

```
  #  title    行数  我们做什么
  9  Camera   32   navv10 的相机页 0 —— 代码逐字节不变
 10  Camera9  22   相机页 9：17 行真读，16 行真写（level-2 + 回读），6 行 level-1
 11  Camera2  32   相机页 2：只预览；每行 `*`，值「?」，SET = level-1 打开相机界面
 12  Camera3  21   相机页 3：同上
```

后端三页的**行表**（注册表 A/B 都读过，grade A）：

| 页 | 行表 | 行数 | level-2 handler | 备注 |
|---:|---|---:|---|---|
| 9 | `0x05EB23C0` | 22 | **`0x0426E066`（与页 0 同一个）** | 同一张 163 项跳表 `0x0426E0D8` |
| 2 | `0x05EB3610` | 32 | `0x0426D514` | 24/32 落默认，只刷 UI |
| 3 | `0x05EB3358` | 21 | `0x0426CD8E` | 16/21 落默认，直接 pop |

> 页号是**相机自己的页号**（`items.json` 的 `page`），不是菜单里的序号。菜单序号是最后一列的上表。

---

## 2. 页 9 为什么能直接复用页 0 的机器（依据）

不是“看起来像”，而是四条 A 级证据（`reports/page-map-others-2026-12-09.md` §2/§3/§8.1）：

1. **同一个 level-2 commit**：`items.json.constants.handlers["0/9"] == 0x0426E066`。
2. **同一张跳表**：`0x0426E0D8` 起 163 项；`scan.py --verify` 用 unicorn 复算 **163/163** 一致。
3. **10 个同 id 行逐项相同**：页 0 与页 9 共享 `0x06/07/0A/19/1F/29/32/55/5B/7E`，字段/类型/等级
   在 `out/page0-map/items.json` 与 `out/page-map-others/items.json` 里**逐项相同**；
   `test_navv11_fields.py` 与 `test_navv11_real.py` 各验一遍。
4. **写通道只有一条**：页 9 的 17 个字段的写指令全部在某个 case 体内，而 case 体只能由
   `0x0426E066` 的跳表进入 —— 与页 0 完全同构，所以 navv10 的“poke G_BLOCK → `p_call` → 回读”
   原样复用（`page9_live.c` 是 `page0_live.c` 的换表版本，不是新协议）。

同时，页 9 与页 0 的**差异也被明确处理**：
- 行表不同 → `P9_ROW_TABLE = 0x05EB23C0`，`P9_PAGEID = 9`；
- 页 9 有 5 个位域（页 0 是 6 个），其中 **4 个挤在同一个字** `mirror+0x390C`（bit3=0x25 /
  bit4=0x2D / bit8=0x27 / bit9=0x2A），第 5 个在 `mirror+0x3910` bit11（0x7E）；
- 页 9 的 `0x0008` 是“有字段但 `sub==0`”的死 case（与页 0 的 `0x02` 同型）→ 只读。

---

## 3. 读通道：字段地址**全部**由脚本从 `items.json` 生成

`gen_fields.py` → 三个头（多页生成器）：

| 输入 | 输出 | 内容 |
|---|---|---|
| `out/page0-map/items.json` | `page0_fields.h` | 页 0，32 行，与 navv10 的**逐字段相同**（只有注释里的生成器路径不同） |
| `out/page-map-others/items.json`（page 9） | `page9_fields.h` | 22 行；17 个字段（A 8 / B 9）；5 个位域；4 个 `sub==0` |
| 同上（page 2/3） | `p23_fields.h` | 32 + 21 行的 **id + label only**；`p23_item` 结构体**没有地址成员** |

生成器的三重锁（与 navv10 相同，且扩到三页）：
① 每个头里写 `P0_JSON_SHA256` / `P9_JSON_SHA256` / `P23_JSON_SHA256`；
② 构建第一步跑 `gen_fields.py --check`，三个文件任一不逐字节相同就**不编译**；
③ `test_navv11_fields.py` 用**独立解析器**分别读两个 `items.json` / `natmenu_table.inc` / 三个头，
   逐字段比对（183 条），并验证页 0 的表与 navv10 的 `page0_fields.h` **字段级相同**。

运行时（`p9_refresh()`，在 `page_build()` 里、**画之前**调用）：

```
u16/u8/bit = p_peek16/u8/32(mirror+off)   // 位域取 (word >> bit) & 1
idx = 在该行自己的 sub_values 里线性查找     // 找不到 = -1
```

`-1` 的后果是**三件事同时发生**：行显示 `?`、`ui_value_count()` 返回 0、SET 只说一句「只读行」
或走 level-1 —— **绝不猜**。页 9 的 `0x0008` 就是这种情况（回读 `0x0020`，值表为空）。

生成器**拒绝**（exit 1）：C 级证据、未知 `write_kind`、缺 `write_abs`/`width`、位域缺 bit、
地址不在镜像窗口、宽度不整除/不对齐、bit 越界、id 重复、页行数不符、页 9 的 handler 不是
`0x0426E066`、页面 2/3 的写字段缺 `write_abs`。

---

## 4. 写通道：只有一条路，而且是固件自己的路

```
G_BLOCK{+0 page=9, +2 item=id, +4 value=sub[idx], +0xa level=2, +0xc table=0x05EB23C0}
p_call(0x04270043, 0,0,0,0)          // 0x04270042 | Thumb
回读同一个字段 → 与请求值（位域按位）比较 → 相等才算成功
最后把 G_BLOCK 的 0x2C 字节**原样写回**（先存后调，调用期间固件可随意改）
```

**我们不直接写任何字段**（理由与 navv10 相同，且页 9 更明显）：

1. 多数 case 体**双写**（`mirror+off` 与 `eep+off'`），只有固件知道第二个偏移
   （`items.json` 每行 2–5 条 store，绝大多数落在我们从未计算的偏移上）；
2. 5 个位域项**共享 32 位字**（`mirror+0x390C` 四个，`mirror+0x3910` 一个），
   固件的 `bfi` 是唯一不会误伤邻位的读-改-写实现；
3. **回退路径在页 9 不存在**：17 个字段的写指令全部在某个 case 体内，case 体只能由
   `0x0426E066` 的跳表进入。所以本版**没有**任何“直接写镜像字段”的代码
   （`check_navv11.py` 第 4 组：全镜像只有 3 处 `p_call`，分别在 `p0_call`/`p9_call`/`p23_open`；
   镜像窗口里的地址只有 `P0F[]` + `P9F[]` + `G_BLOCK`）。

### 4.1 失败 = 说实话

| 情形 | 行为 | 日志 |
|---|---|---|
| 回读 == 请求 | 保持新值 | `p9wr id=005B v=0001 back=0001 ok=1` |
| 回读 != 请求 | **显示回读的真实值**（能对表就显示那一项，不能就「?」并变只读），提示条「未生效」 | `p9wr id=0007 v=0001 back=0004 ok=0 why=back` |
| 该行 sub 表为空（GATE） | 不发 level-2 调用（发了也是静默丢弃） | `why=gate`（正常走 level-1） |
| 请求索引不在值表里 | 不发调用 | `why=range` |
| 固件静默拒绝（闸门/前闸门） | 同“回读 != 请求” | `ok=0 why=back` |

**“不假装成功”的实现**：`p9_commit()` 失败时执行 `p9_idx[row] = p9_lookup(row, back)——`
把显示值设成**回读值**，而不是我们请求的值。

### 4.2 4 个 `sub==0` 行 → level-1

`0x0008 / 0x0032 / 0x0055 / 0x0028`。按 SET 时：

```
p9_open(row):  poke G_BLOCK{page 9, item, value 0, level=1, table=0x05EB23C0}
               p_call(0x04270043)            ← 进固件的 level-1 打开处理器
               （P9L1=1 默认）nav_key 返回 1 → 走 novahold 的释放路径：恢复漏斗 + 写日志
```

- `P9L1=0`：**只提示**，不调用、不释放（最保守）。
- `P9L1=1`（默认）：调用 + **把屏幕交还相机**。
- `P9L1=2`：调用但**继续冻结**（调试用）。

日志：`p9l1 id=0008 lv=1 rel=1 unver=1`（`unver=1` 明说“这条效果没法回读验证”）。

---

## 5. 页 2/3：明确降级（不假装能做）

**证据**（`reports/page-map-others-2026-12-09.md` §4/§5/§8.2，A 级）：

- 页 2 的 level-2 handler `0x0426D514` **只覆盖本页 8/32 行**；其余 **24 行**落默认
  `0x0426D5D4 → 0x0426D81C`：`bl` 两次刷新 UI 后返回 1，**不写任何设置**。
- 页 3 的 handler `0x0426CD8E` 只覆盖 **5/21 行**；其余 **16 行**落默认 `0x0426CE46`：pop 返回。
- 另有 21/11 行 `sub==0`，闸门直接拒。
- 本轮用**真固件字节**逐行复核：对这 40 个默认行发 level-2 调用，
  **一个声明字段都不改**（唯一动的 2 字节是 `0x061387B4` 的 UI 刷新全局，不是设置）。

**处理**：

| 项 | 行为 |
|---|---|
| 行 | 32/21 行全部列出（id + label，label 绝不臆造：无名字就是 `Item 0xNNNN`） |
| 值 | **不读字段**，一律显示「?」 |
| 行尾 | **全部带 `*`**（navv8 的“仅预览”标记） |
| help | `SET opens the camera's own menu` |
| SET | `P23L1=1`（默认）→ 发**level-1**（页 2/3 各自的表）并交还屏幕；`P23L1=0` → 只提示、**0 次调用** |
| 写 | **0**：`p23_fields.h` 的结构体没有地址，`p23_page.c` 没有 level-2 调用；构建/测试都钉住 |

> 为什么不“顺手把 8/5 个有 case 的行也写了”：那 8/5 行在 level-2 上**有** case，但它们的默认兄弟
> 行没有提交路径，说明这两页的值不是由 level-2 统一提交的；把“有的写、有的不写”做成菜单，
> 等于给用户一张半真半假的页。本版只做**能证明的**：页 9 全链真读写，页 2/3 只读+打开原生界面。

---

## 6. 开关与回退

| CFG | 默认 | 作用 | 关掉时 |
|---|---:|---|---|
| `REAL` | 1 | 是否追加 4 页（Camera + Camera9 + Camera2 + Camera3） | 0 = **navv10 逐字节等价**；9 页；0 次固件调用/0 次镜像 store/0 个 navv11 日志字段 |
| `P9REAL` | 1 | 页 9 是否真读真写 | 0 = 页 9 留在菜单（22 行），但 22 行全只读（「?」+ `*`）；**0 读 / 0 写 / 0 调用**；页号不变 |
| `P9L1` | 1 | 页 9 不可写行的 SET：0 只提示 / 1 开+交还 / 2 开+保持冻结 | 0 = 一个调用都不发 |
| `P23L1` | 1 | 页 2/3 的 SET 是否真的走 level-1 | 0 = 只提示，0 次调用 |

`P9REAL=0` 的隔离设计是**刻意**的：页还在（顶栏页号、截图、翻页顺序都不变），但没有任何相机访问。
比“把页删掉”更适合排障 —— 你能看着它，确认它什么都不做。

### 6.1 `REAL=0` 与 navv10 逐字节等价（46 条）

`test_navv11_equiv.py` 在同一份 CFG 下把 navv11 与 navv10 并排跑：

- **E1** 冻结帧 `0x800000 B` 逐字节相同；**E2** 显示阴影块 `0x400 B` 相同；
- **E3** navv10 写的每个日志字段值都相同，没有新增字段、没有缺字段 —— 只有
  `gxld=`（各自镜像大小字）、`seal=`（各自封尾判决）不同；`cfg=` 也相同（CFG 里没有 navv11-only 键）；
  `page=/pages=/rows=/tw=` 全部相同；
- **E4** 两个被补丁的固件字（swap 漏斗、MUTEKEY=2 站点）相同；
- **E5** 16 次交换的**每一步**帧哈希相同，终值 `sel/edits/keys/redraws/navbands/modebands/
  hintbands/toasts/mode/val/pagesw/scrolls/page/fullpage/fullval` 全部相同；
- **E6** 日志里没有 `real=`、没有 `p9rd/p9wr/p9l1`、没有 `p23l1`、没有 `ui=Camera*`，
  不产生 `NAVW11.LOG`，两次飞行写的文件**集合相同**；
- **E7** `REAL=0` 下按 SET/↓：**0 次 dispatcher 调用、0 次 level-1/2、镜像窗口里 0 次 CPU store**。

---

## 7. 证据与测试（新增 636 条，0 failed；navv10 的 466 条父级门禁全过）

| 套件 | 断言 | 覆盖 |
|---|---:|---|
| `check_navv11.py` | **148** | 产物契约（GXLD/入口/封尾/尺寸）；**溯源**（31 个文件与 navv10 逐字节相同、`ui.c`/`navanav.c` 各自带声明 hunk）；三张生成表三重锁；**写面**（全镜像仅 3 处 `p_call` 且在 p0_call/p9_call/p23_open、三处 G_BLOCK/表/分派器常量、镜像窗口地址 ⊆ P0F+P9F+G_BLOCK、p23 头无地址）；四个开关（默认/解析/范围/早退/页数公式）；无 `__aeabi_*`/libc |
| `test_navv11_fields.py` | **183** | 三张头 ↔ 两个 `items.json` ↔ `natmenu_table.inc` 三方差分；页 0 与 navv10 字段级相同；页 9 的 22 行/17 字段/16 可写/1 gate/5 none/5 位域/4 个 sub==0；10 个共享 id 两页逐项相同；页 2/3 无地址 |
| `test_navv11_real.py` | **90** | 真固件字节：页 9 的 17 行回读 17/17；**16 行写→回读→还原**；`0x0007` 的 1/2/4/5 映射与 5 的闭环；4 个 sub==0 / state≠4 / 错表 / 错值 / 越界 item / level 0/1 的拒绝；**位域 RMW**（0x390C bit3/4/8/9、0x3910 bit11）；页 2/3 的 **24+16 默认行一个声明字段都不改**（唯一写的是 UI 刷新全局）；level-1 到达页 2/3 各自的 OPEN handler；两次运行逐字节相同 |
| `test_navv11_live.py` | **118** | 真 dump + 模拟分派器跑**载荷**：13 页/页 9=32 行/页 10=22 行；17 读/16 上表/1「?」；SET-↓-SET 只发**一条** level-2 recipe 且字段真的动、日志 `ok=1`、G_BLOCK 逐字节复原、镜像窗口里除了 G_BLOCK 一个 store 都没有、`NAVW11.LOG` 同步落盘；位域只动一位；拒绝时字段不动 + `ok=0 why=back` + 显示回读值；6 个 level-1 行 + `P9L1=0/2`；`P9REAL=0` 全只读；页 2/3 全预览 + 只在 `P23L1=1` 发 level-1 + 长按键序列 **0 条 level-2**；日志格式；13 页翻页与回绕 |
| `test_navv11_equiv.py` | **46** | `REAL=0` vs navv10：帧/阴影/日志字段集与值/站点/16 步哈希/终值/无相机页痕迹/0 次调用 0 次 store |
| `test_navv11_guard.py` | **51** | 14 个 BIN + 4 个语言包 + 2 个共享语言目录钉哈希；navv10 的 raw/sealed 不变；navv11 自己的产物（封尾 = 裸包+40、头不变、语言包 = navv10 的）；受保护源码清单 path/size/mtime 744 文件 |
| **新增合计** | **636** | 0 failed |
| navv10 父级门禁（重跑） | **466** | `check_navv10` 104 + `fields` 129 + `real` 76 + `live` 70 + `equiv` 42 + `guard` 45，全部对 navv10 自己的产物重跑，0 failed（证明基线未变）；navv11 的 live 套件另有 7 条 page-0 回归断言**直接在 navv11 载荷上**重证页 0 |

### 7.1 真固件字节下的页 9 写闭环：16/16

`test_navv11_real.py` 把 `out/gx9_dec/03_program.bin`（0x03E80000 装载）与真机 RAM dump
`out/ramdump/GX9RAM.BIN` 映射进裸 unicorn，**直接调真的 `0x04270042`**：

```
row  2 0x007B: 0000 -> 0001 through the real commit        （再写 0000 还原）
row  3 0x005B: 0000 -> 0001 …
…
16 rows are proven end-to-end against the real firmware bytes
```

### 7.2 `0x0007` Stabilizer：值映射（新发现，navv10 的“3 行证不了”至少 1 行可以证）

navv10 说 `0x07` 离线证不了，因为它只试了第一个可选值 `0x01`。本轮把该行 4 个可选值都过一遍：

| 写入 | 回读 | 含义 |
|---:|---:|---|
| `0x0001` | `0x0004` | setter 把 1 改写成 4（写 1 不会读回 1） |
| `0x0002` | `0x0005` | 又被改写 |
| `0x0004` | `0x0004` | 当前值，no-op |
| `0x0005` | `0x0005` | **稳定通过** → `0x07` 的写链可证：`0004 -> 0005 -> 0004` |

所以页 9 的 16 个可写行**全部**证通。但“写 1 读回 4”这件事本身**没有解释**（可能是稳定器模式编码，
不是纯算术）；真机上如果用户选 `0x01`，载荷会照常回读，读回 `0x04` 不在请求值 → 显示「未生效」+
相机真实值。**这是设计，不是 bug**。页 0 的 `0x07` 同一行、同一映射。

### 7.3 页 2/3 的“不写”证明

对 24（页 2）+ 16（页 3）个**默认分支**行，逐个发真 level-2 调用（页 2 用 `0x05EB3610`、页 3 用
`0x05EB3358`），比较该页**所有 `write_abs` 字段**的字节：

```
page 2: 24 default rows, 0 declared fields changed
page 3: 16 default rows, 0 declared fields changed
        (the only bytes written are the UI-refresh global 0x061387B4: 0000 -> 0101)
```

页 2 的 8 个 / 页 3 的 5 个有 case 的行**也记录在案**（哪些字段会动），但 navv11 **从不调用**它们：
`test_navv11_live.py` 的长按键序列断言页 2/3 上 `0 条 level-2 recipe`。

---

## 8. 明确“未证实”的部分（真机没有跑过）

1. **`0x0007` 的值映射语义**：写 1 读回 4、写 2 读回 5 是仿真真机字节的行为，真机是否一致**未证实**；
   写 5 的闭环已证。真机上选 1/2 会因回读不一致显示「未生效」（不会假装成功）。
2. **写会不会让相机重新取景/闪一下**：不确定。只写 RAM 的设置镜像 + 调固件 handler。
3. **level-1 的屏幕交接**（页 9 的 6 行 + 页 2/3 全部行）：`P9L1=1`/`P23L1=1` 会调固件打开处理器
   并立刻释放冻结帧。相机原生界面是否立刻可见、释放时序是否安全，**未验证**。若不回来 → Fn2 / 关机。
4. **页 2/3 的字段值到底由谁提交**：本版**不追、不写**。报告 §12 已列为最大缺口。
5. **值表的运行期状态**：真机上某些值可能被相机置为“不可用”（state≠4），那时 SET 会走到
   `ok=0 why=back`；**这是设计**，不是 bug。
6. **4 个 GX9-only id 的名字**（页 9 的 `0x5B/0xA4`）仍是 `Item 0xNNNN` —— 不猜。

---

## 9. 与 navv10 的逐文件差异

| 文件 | navv11 里是什么 | 证据 |
|---|---|---|
| `nav_pages_v8.c/h`、`i18n_pack_v8.c`、`plat_gx9.c/h`、`nav_store_v4.c/h`、`osd_off.c/h`、`mute_key.c/h`、`mute_key2.c/h`、`smp_sync.c/h`、`sites.h`、`ui.h`、`ui_i18n.c`、`stub*.S`、`blob*.S`、`smp_sync.S`、`mute_key2.S`、`navanav.ld`、`osd_stub.ld`、**`page0_live.c/h`、`page0_page.c/h`** | **navv10 逐字节** | `check_navv11.py` 第 2 组（31 个 sha256） |
| `ui.c` | navv10 的 + 3 处（页分发 `v11_page_*`、页 9 的值槽 `p9_slot`、`ui_value_count` 的页 9 只读规则、`UI_MAX_PAGES 13`、额外页初值 -1） | 同上（hunk 标记）+ `live/equiv` 行为 |
| `navanav.c` | navv10 的 + 开关（`P9REAL/P9L1/P23L1`）、页 9 的 confirm/SET/level-1、页 2/3 的 SET、`MAX_PAGE 12`、p9/p23 日志段 | 同上（hunk 标记） |
| `page0_fields.h` | **生成**（与 navv10 字段级相同） | 生成器 `--check` + `fields` 套件 |
| `page9_fields.h`、`p23_fields.h` | **生成** | 同上 |
| `page9_live.c/h` | **新**：页 9 的读、level-2 commit + 回读、level-1、事件环、`NAVW11.LOG` | `real`/`live` 套件 |
| `pages_v11.c/h` | **新**：13 页分发器（v10 的 10 页 + 3） | `live`/`equiv` 套件 |
| `p23_page.c/h` | **新**：页 2/3 的预览页 + level-1（**没有** level-2 调用） | `live` 套件 |
| `gen_fields.py`、`navv11_harness.py`、`check_navv11.py`、`test_navv11_*.py`、`mk_cards_navv11.py`、`build_navv11.sh`、`README.md` | **新** | — |

`port/gx9/check_card_cfg.py` 有一处**追加**（4 行 + 注释）：`P9REAL (0,1)`、`P9L1 (0,2)`、
`P23L1 (0,1)`，并把 `PAGE`/`SEL` 上限从 navv4 的 8/15 更新到 navv11 实际接受的 12/31。
不改任何既有键的范围。

---

## 10. 日志：两个新字段组

主日志 `a:\NOVAHOLD.LOG`（navv9/navv10 的全部字段不变）新增，**只在 `REAL=1` 时出现**：

```
real=1 p0rd=24 p0map=21 p0unk=3 p0none=8 p0wr=1 p0wrok=1 p0l1=0
p9real=1 p9rd=17 p9map=16 p9unk=1 p9none=5 p9wr=1 p9wrok=1 p9l1=0
p23l1=1 p23mode=1
p9rd id=0008 v=0020 idx=-1
p9rd n=17 map=16 unk=1 none=5
p9wr id=005B v=0001 back=0001 ok=1
p9wr id=0007 v=0001 back=0004 ok=0 why=back
p9l1 id=0008 lv=1 rel=1 unver=1
p23l1 pg=2 id=00ED lv=1 rel=1 unver=1
```

| 字段 | 含义 |
|---|---|
| `p9rd` | 进页 9 时读了多少行；`v=` 原始值；`idx=` 显示索引（`-1` = 「?」只读） |
| `p9wr` | `v=` 写下去的值、`back=` 回读值、`ok=1/0`、`why=gate|back|range` |
| `p9l1` | 页 9 走了 level-1；`rel=1` = 已解除冻结把屏幕交还；`unver=1` = 效果无法回读验证 |
| `p9real/p9map/p9unk/p9none` | 页 9：真读 17 / 对上 16 / 对不上 1 / 无字段 5 |
| `p23l1` | 页 2/3 的 level-1 次数与每次的 page/item；`p23mode` = P23L1 的值 |

另有一份 **`a:\NAVW11.LOG`**：**每次页 9 真写（或 level-1）之后**立刻把 p9 事件环落盘（≤ 800 B），
这样即使载荷在 hold 中间被断电/崩溃，卡上也留着“写了什么、回读是什么”。

---

## 11. 复跑

```bash
cd <workspace>
python port/gx9/navv11/gen_fields.py --dump          # 三页模型（不写文件）
python port/gx9/navv11/gen_fields.py --check         # 三个头是否 == 两个 items.json 的产物
sh port/gx9/navv11/build_navv11.sh                   # 全量构建 + 636 条新断言 + 466 条父级 + 封尾 + 落地
python port/gx9/navv11/mk_cards_navv11.py --force    # 两张桌面卡 + check_card_cfg
python port/gx9/navv11/test_navv11_real.py           # 只跑真固件写闭环（约 4 s）
python port/gx9/navv11/test_navv11_guard.py          # 只跑哈希守护
```

---

## 12. 风险与回滚

- **只写 RAM**（相机设置镜像 + G_BLOCK），不写任何非易失固件；**断电全部复原**。
- 每次真写都先读后写，只碰 `items.json` 里 A/B 级证据的字段；C 级/unknown **不写**（生成器直接拒绝）。
- 真写失败不改显示值、不重试；`0x0007` 选 1/2 时会显示回读值并提示「未生效」。
- 页 2/3 **没有字段地址进入镜像**，结构上不可能写。
- 回滚：用「对照」卡（`REAL=0`）—— 行为与 navv10 逐字节等价；或直接拔卡。
- 已知未证实项见 §8。**第一次上机建议**：先看日志里
  `p9rd n=17 map=16 unk=1 none=5` 与 `p9wr ... ok=1`，再决定要不要逐行试写；
  页 2/3 先只按 SET 看 level-1 是否正常回屏。
