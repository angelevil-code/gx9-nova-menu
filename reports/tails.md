# 尾部地址收口：postboot 剩 45 · program_data 剩 16（原 22）

> 2026-12-05 · 只读输入：`out/gx9_port/gx9_addrmap_final.tsv`（合并总表）、
> `repo/developer/tools/port13/addrmap_v12_v13.tsv`（v12→v13）、`out/postboot_map.tsv`、
> `out/postboot_map_ghidra.tsv`、`out/semantic_map.tsv`、`out/table_map.tsv`、`out/data_map.tsv`、
> `out/ghidra_pb/*`（函数表/反编译 C/edges/xmatch）、`out/gx80_dec/*`、`out/gx9_dec/*`、`reports/*_toc.json`。
> **只写** `out/tails_map.tsv` 与本文。工具脚本全部放在工程外（`%TEMP%` 风格目录）。

---

## 0. 一页纸

| 块 | 总行数 | 本轮前已定 | 本轮新给 dst | 仍 REFUSE |
|---|---:|---:|---:|---:|
| postboot1 + postboot2 | 73 | 26 | **+2**（另 2 条段基址把已有 high 证据并回） | **45** |
| program_data | 117 | 95 | **+6**（2 high + 4 medium） | **16** |

- **postboot 的 2 条新映射**：`0x972e6a`（函数内 `+0x10`，medium）、`0xa3c17c`（函数入口，token medium）。
  另有 `0x920000 / 0xd20000` 两条**段基址**，`out/postboot_map.tsv` 里本来就有 high 证据，
  合并总表里却是 REFUSE —— 本轮把 `0x047F0000 / 0x04C30000` 并回（high）。
- **data 的 6 条新映射**：`0x59a354`（家族表，**high**）、`0x6b5dee`（per-LVM u16 表，**high**）、
  `0x6ba9d8 / 0x6ba9dc / 0x6ba9e0 / 0x6ba9e4`（时序行 21/22 的字段，medium）。
- 这 6 条全部是 `reports/table-match.md` 判过 REFUSE 的（20 条里的 6 条），
  并顺手纠正了那份报告的三处定位（见 §4.4）。
- 共同卡点：**GX9 把菜单/主题/风格这套子系统整体重写了**。GX80 这些地址的"消费者函数"
  在 GX9 里找不到孪生体（token ≤ 0.53，多数 ≤ 0.2），而它们的表**内容**又被按 GX9 的机型重写
  （调色板 2.97%、家族表 29.4%、4K 时序 22–50%）。没有"代码孪生 + 同偏移字面量"这条链，
  就只剩"内容看起来像"——按铁律不采。

---

## 1. 集合定义与坐标口径（先看，否则数字对不上）

### 1.1 尾部集合怎么取

以合并总表 `out/gx9_port/gx9_addrmap_final.tsv` 为准：

| region | 行数 | high | medium | REFUSE |
|---|---:|---:|---:|---:|
| postboot1 | 59 | 14 | 8 | 37 |
| postboot2 | 14 | 0 | 2 | 12 |
| program_data | 117 | 40 | 55 | **22** |

- `program_data` 的 22 = 任务书说的"剩 22"（117 − 95）。**一处不差。**
- postboot 的 REFUSE 是 49 行，其中 **2 行是段基址**（`0x920000`、`0xd20000`），
  `out/postboot_map.tsv` 早已给 high（`0x047F0000`、`0x04C30000`），只是没并进总表。
  所以真正的尾部是 **47 行**；本轮再定 2 行 → **45 行 REFUSE**。
- 与任务书"73 里已定 26 / 剩 46"的对账：26 = 总表 24（14 high + 10 medium）+ 2 条段基址；
  73 − 26 = **47**（任务书写 46，差的那 1 行是 2 条段基址里的一条被重复计/漏计，集合以本表为准）。

### 1.2 坐标

| | GX80 V1.3 | GX9 V1.5 |
|---|---|---|
| addrmap 口径 | 运行时 = `v13` | — |
| Ghidra postboot 基址 | TOC `load_addr` = `0xA60000 / 0xE60000` | `0xC40000 / 0x1080000` |
| 两者差 | `+0x140000`（pb1/pb2/pb5 三段全等） | `+0x3BB0000` |
| 运行时基址 | pb1 `0x920000`、pb2 `0xD20000` | **pb1 `0x047F0000`、pb2 `0x04C30000`** |
| program 基址 | `0x00020000` | `0x03E80000` |

本报告所有 `dst` 一律**运行时口径**。GX9 侧凡是直接引用 Ghidra 容器地址的地方，都已 `+0x3BB0000`
（例如 `0xD5D224` → `0x0490D224`）。四条 GX9 段开头的 `LOAD` 魔数都核对过：

```
GX80 pb1 4c4f4144 b4d5c603 …   GX9 pb1 4c4f4144 4c7ce607 …
GX80 pb2 4c4f4144 80fd0604 …   GX9 pb2 4c4f4144 80c53308 …
```

---

## 2. 方法（三条通道 + 两条硬规则）

对每一条尾部地址：

1. **落到函数**：`v13 + 0x140000` 查 Ghidra 函数表；Ghidra 没定义的区域再用"向后找 prologue"
   或 `kit/mapgen.scan_functions` 的线性扫描补（本次实测 **Ghidra pb1 只定义了 5,525 个函数，
   凡是只能通过函数指针表到达的代码整片没被反汇编** —— 例如 `0xA18BC8`、`0xA3C412` 都是真函数
   （`push {r4,r5,r6,lr}` / `push.w {…}`），Ghidra 里却是空档）。
2. **三通道判定**：`xmatch`（body+size 逐字节）→ `semantic_map`（Ghidra 反编译特征）→
   `kit/fastmatch` 的 token/margin（mnemonic 序列 + 次优间隔，阈值 high 0.90/0.20、medium 0.82/0.12）。
3. **硬规则 A（不猜）**：`high` 必须有≥1 条独立证据；`medium` 必须≥1 条量化证据且注明"单通道"。
   32 B 屏蔽窗口、4 B 指令字"全镜唯一"这类弱锚点**只作佐证**，不作定案——本次用它们否掉了一批
   "看着唯一"的假候选（§5.4）。
4. **硬规则 B（函数内地址）**：必须同时满足 ①所在函数已映射、②同偏移指令/字面量语义一致。
   只满足一条的，一律 REFUSE 或降级。

---

## 3. postboot：本轮新定 2 条（+2 条段基址并回）

### 3.1 段基址 2 条（high，把已有证据并回总表）

| v13 | dst | 证据 |
|---|---|---|
| `0x920000` | `0x047F0000` | GX9 postboot1 = program `0x03E80000` + size `0x970000`；独立校验：378/837 个"段内唯一字符串指针"在此基址对齐，容器+`0x3E00000` 是 **0/837** |
| `0xd20000` | `0x04C30000` | `0x047F0000 + 0x440000`；281/1381 对齐（错基址 0/1381） |

两条都另有"段首 `LOAD` 魔数"这一条结构证据。来源：`reports/postboot-match.md` §1.2–1.3。

### 3.2 `0x972e6a → 0x047F421A`（medium）

- 所在函数 `FUN_0x972E5A`（26 B）已映射 high → `0x047F420A`（总表 + `postboot_map.tsv` 双通道一致）。
- 两边函数体 **26 B 里 22 B 完全相同**，只差被重定位的 `bl` 位移（4 B）：

```
GX80 0x972e5a: 38b5 0446 6946 0020 0090 e06a 4068 f1f7cefa e16a 0098 c881 38bd
GX9  0x047f420a: 38b5 0446 6946 0020 0090 e06a 4068 16f013f9 e16a 0098 c881 38bd
                                                          ^^^^^^^^ bl 位移
```

- `+0x10`（`0x972e6a`）落在 `bl` 的**第二半字**上；紧邻的 `+0x0E`（`0x972e68`）在总表里
  已经是 high → `0x047F4218`，`+2` 即 `0x047F421A`。**两条证据（函数已映射 + 同偏移窗口只差重定位）都成立。**
- 只给 **medium** 的原因：4 B 补丁窗口本身有两字节不同（`cefa` vs `13f9`），
  GX9 侧这个补丁字必须**重算**，不能照抄 NOVA 的 stock/new 字节。

### 3.3 `0xa3c17c → 0x0490D224`（medium，单通道）

- `FUN_0xA3C17C`（Ghidra `FUN_0xB7C17C`，216 B）对 GX9 pb1 全部 5,667 个函数打分：best **0.837**、runner-up 0.258、
  **margin 0.579**，落在 `FUN_0xD5D224`（224 B）→ 运行时 `0x0490D224`。
- 超过 fastmatch 的 medium 阈值（0.82 / 0.12），但 **只有这一个通道**：
  32 B 屏蔽窗口 0 命中、`xmatch` 无 exact 对、`semantic_map` 无行。因此标 medium 并在
  TSV 里写明"single-channel"。

### 3.4 其余 45 条为什么定不了（分类计数）

| 类别 | 条数 | 典型 | 卡在哪 |
|---|---:|---|---|
| theme2 布局/绘制补丁点（`src/theme2_layout.inc`） | 13 | `0xa58720 … 0xa5cd10` | 所在函数 token 0.220–0.531，**无孪生体**；4 B stock 字在 GX9 要么 0 命中、要么唯一命中是巧合（`0x900c2020` 唯一命中 `0x0488F4AE`，但前后 8 条指令完全不同，见 §5.4） |
| theme2/pstyle 数据表（`theme2.c` / `pstyle.c`） | 13 | `0xb24218`、`0xb3c6d4`、`0xb4affc`、`0xb4ed40…`、`0xb5363a…` | 表只能从"被整体重写的菜单代码"取（见 §5.1）；表内容本身按 GX9 重写（id/风格号不同） |
| disp/natmenu 调用点与函数 | 8 | `0x966cf0`、`0x9721dc/f0`、`0x972532/546/64e/69a`、`0xa578e4` | 函数入口 token 0.443–0.731；`0x9721dc/f0` 落在 Ghidra 未反汇编的指针区，恢复出的 prologue `0xAB21A2` 无 `pop{..,pc}` 收口 |
| postboot2 函数/字段 | 9 | `0xd4be3c`、`0xed9086`、`0xed9188`、`0x1037af4/af8/c44/c48`、`0xed9180`、`0xed91a0` | token 0.115–0.462；key→mode 表是 GX9 机型专属，无定位锚点 |
| 镜像零尾（不是固件内容） | 2 | `0x1200000`、`0x1234566` | 6 MB postboot2 blob 尾部全 0；addrmap 里只被 `test/grain/test_g9g.py` 当 emu RAM 用 |

---

## 4. program_data：本轮新定 6 条

### 4.1 `0x59a354 → 0x44CBC3C`（high，家族表 9×0x13E）—— 三条独立证据

1. **布局规则**（同一条规则两边都成立）：

   ```
   GX80: desc 0x599F1C + 45*0x18 = 0x59A354   (45 行描述符)
   GX9 : desc 0x44CB6B4 + 59*0x18 = 0x44CBC3C (59 行描述符, table-match 已证 high)
   ```

   两份固件里"家族表紧贴描述符表尾"的排布完全相同。
2. **代码孪生各自加载本侧表基**（两条互相独立的消费者）：

   | GX80 消费者 | GX9 孪生 | 打分 | 载入的字面量 |
   |---|---|---|---|
   | `0x15E890` | `0x41CD63A`（340=340 B） | token 1.000 / margin 0.786 | GX80 ldr@`0x15E8A6`（槽 `0x15B990`）→ `0x59A354`；GX9 ldr@`0x41CD650`（槽 `0x41CDA40`）→ **`0x44CBC3C`** |
   | `0x15D3DE` | `0x41CC1E4`（212 vs 216 B） | token 0.906 / margin 0.260 | GX80 ldr@`0x15D3F2`（槽 `0x15D6B0`）→ `0x59A354`；GX9 ldr@`0x41CC1F8`（槽 `0x41CC534`）→ **`0x44CBC3C`** |

3. **形状保留、内容重写**：9×0x13E = 2,862 B，差 842 B（**29.4%**）；record 6 差 18 B、record 8 差 9 B。
   这正好解释 `table-match` 为什么"种子 0 命中"——它拿头 8/12/16 B 去搜，而头 16 B 恰好全被改写：

   ```
   GX80 0x59a354: 1000 4000 1400 0000 f8ff 2600 1400 2000 | 1000 100e 0410 3e10 3a10 …
   GX9  0x44cbc3c: 2200 3c00 0300 0400 0500 1400 0c00 4e00 | 1000 100e 0410 3f10 3c10 …
   ```

**结论**：地址 high（三条证据同向）；**内容不可搬**——移植时要取 GX9 自己的 9×0x13E 值。

### 4.2 `0x6b5dee → 0x467D322`（high，per-LVM u16 表 +0x46）

- 表基（v13）`0x6B5DA8`；字段地址 `v12 0x6B5CEE` = 基址 +0x46 → `v13 0x6B5DEE`。
- 取表 thunk `0x280D88 → 0x41AEDC2` **逐指令相同**（52 B = 52 B，16 条指令一一对应，
  只有 `bl` 位移和字面量池位置不同；token 1.000 / margin 0.535）：

```
0x280d88: 7cb5            push {r2,r3,r4,r5,r6,lr}
0x280d8a: 674d            ldr  r5,[pc,#0x19c]   ; slot 0x280F28 = 0x006B5DA8
…
0x280db6: 35f81000        ldrh.w r0,[r5,r0,lsl#1]      ; 按 LVM 索引取值

0x41aedc2: 7cb5           push {r2,r3,r4,r5,r6,lr}
0x41aedc4: 4e4d           ldr  r5,[pc,#0x138]   ; slot 0x41AEF00 = 0x0467D2DC
…
0x41aedf0: 35f81000       ldrh.w r0,[r5,r0,lsl#1]
```

- `dst = 0x467D2DC + 0x46 = 0x467D322`；GX80 该字段 `0xFFFF`（未分配），GX9 是 `0x001E`（30）。
- 顺带纠正 `table-match` 的一句："这张 u16 表没有 GX9 孪生 thunk" —— 有，就是 `0x280D88↔0x41AEDC2`；
  它当时找到的 `0x41AEF9C/0x467D36A` 是**另一张** u16 表（`0x6B5E1A`）的 thunk。

### 4.3 `0x6ba9d8 / 0x6ba9dc / 0x6ba9e0 / 0x6ba9e4 → 0x4682A3C / A40 / A44 / A3C`（medium）

**表基本身是证过的**：GX80 `0x6BA8DC` ↔ GX9 `0x4682910`，两边孪生函数 `0x2CA8BA → 0x40DD970`
（`semantic_map` high）是同一段指令，且各自加载本侧表基：

```
GX80 0x2ca8f2: 3448      ldr r0,[pc,#0xd0] ; slot 0x2CA9C4 = 0x006BA8DC
GX9  0x40dd9aa: 2b48     ldr r0,[pc,#0xac] ; slot 0x40DDA58 = 0x04682910
```

**行号不能按偏移推**（GX80 23 行 / GX9 26 行、行序和 mode 编号都变了），要用"行角色同构"：

| | GX80（23 行） | GX9（26 行） |
|---|---|---|
| fps=0 的行 | 0, 2, **21, 22** | 0, 2, 21, 23, **25** |
| 与 0x176A 行**共用同一条 timing record** 的 fps=0 行 | 只有 **21/22**（rec `0x6B989C` = row5 的 rec） | 只有 **25**（rec `0x4681CB8` = row5 的 rec） |
| 行内容 | `{0x0A, 0, 0x6B989C}`（21、22 重复） | `{0x0B, 0, 0x4681CB8}` |

- 两侧都**唯一**存在这种"0x176A 行 + fps=0 行共用一个 record"的对子（全表逐行扫过），
  再叠加"都在 12 B 行表末尾、后面紧跟 16 B 描述符表"（GX80 `0x6BA9F0`、GX9 `0x4682A48 = 基址+26*12`）。
- 所以：row21 → GX9 row25 = `0x4682910 + 25*12 = 0x4682A3C`
  → mode `0x4682A3C`、fps `0x4682A40`、rec `0x4682A44`。
- **注意 2:1 塌缩**：GX80 有两条终结行（21、22），GX9 只有一条（25），
  所以 `0x6ba9d8`（row21 mode）与 `0x6ba9e4`（row22 mode）**映射到同一地址** `0x4682A3C`。
  移植时"row21 改写 + row22 校验保持终结"这套逻辑在 GX9 上必须改成**只改一次**。
- 只给 medium：这是**结构同构**，不是逐字节；mode 号（0x0A vs 0x0B）本来就不同，补丁值要重取。

### 4.4 顺带纠正 `reports/table-match.md` 的三处

| 原文 | 实测 |
|---|---|
| "家族表 `0x59A354` 在 GX9 找不到（种子 0 命中）" | 在 `0x44CBC3C`；内容差 29.4%，头 16 B 被改写所以种子搜不到（§4.1） |
| "u16 表 `0x6B5DA8` 没有 GX9 孪生 thunk" | 有：`0x280D88↔0x41AEDC2`，载入 `0x467D2DC`（§4.2） |
| "`0x6BA9E4` 是 16 B 行表表基" | 它是**行 22 的 mode 字**（`expo.c:155` 拿它校验"row22 保持终结"）；16 B 行表从 `0x6BA9F0` 起（GX9 `0x4682A48`） |

### 4.5 data 剩余 16 条

| 类别 | 条数 | 典型 | 卡在哪 |
|---|---:|---|---|
| 音调记录 idx 47/48/49 | 3 | `0x599e9e/c8/f2` | GX9 音调表只有 47 条（0..46，短 0x7E），这三个索引**没有同位记录** |
| 风格列表/码率表（表外 2 条） | 2 | `0x61fc3a`、`0x7ba324` | `{0..7,0xFFFF}` 在 GX9 program 里 0 命中（6/7/9/10 项变体也 0）；码率表最佳候选差 21/64 B(33%)、ctx 0.79 |
| readout 表 row14 | 2 | `0x6b5b28/2c` | 表基 `0x6B5A80` 没有代码字面量（只有 data-in-data 指针 `0x6B5C2C`），row +8 是 RAM 指针 |
| 8 B 每 LVM 表 | 2 | `0x6b5fa4/a8` | 消费者 `0x28131C` token 0.195；GX9 唯一 `lsl#3` getter 是 12 B 记录扫描（形状不符），其表项是 `0x09FE0000/0x3C0` 而非 `(0xFFFF,0xFFFF)` |
| 4K mode-8 子表/记录 | 5 | `0x6ba3c8/40e/4d0/526/528` | 内容差 74–169/340 B（22–50%）、24/60 B |
| 4K mode-9 子表/记录 | 2 | `0x6ba5bc/864` | GX9 没有 mode-9/29.97 这一行（行集重编号到 0x0A/0x0B） |

---

## 5. 共同卡点（为什么这批"就是定不了"）

### 5.1 GX9 把菜单/主题/风格子系统整体重写了

这是本轮最硬的结论，有三组量化支撑：

1. **消费者函数没有孪生体**（对 GX9 pb1 全部 5,667 个 Ghidra 函数的 token 打分）：

   | GX80 消费者 | 作用 | token | margin |
   |---|---|---:|---:|---:|
   | `0xA68844` | pstyle 表取用（`0xB5365E` 等） | **0.161** | 0.036 |
   | `0xA18BC8` | WTAB 遍历（`0xB24218`） | 0.373 | 0.044 |
   | `0xA3C412` | SET2/SET3（`0xB3C6D4/0xB4AFFC`） | 0.774 | 0.607 |
   | `0xB978E4` | natmenu 主函数 | 0.443 | 0.072 |
   | `0xB98706 / 0xB98AE4 / 0xB9B9F6` | theme2 布局 | 0.427 / 0.220 / 0.368 | ≤0.26 |
   | `0xB7C17C` | natmenu 调用体 | 0.837 | 0.579（仅此一条达到 medium） |

2. **常量指纹也不在**：`0xA3C412` 的 `mov.w r3,#0x1500000`（bytes `4ff0a873`）和
   `0xA18BC8` 的 `add.w r3,r4,#0x1b0`（`04f5d873`）在 GX9 program/postboot1/postboot2
   **全部 0 命中**——不是"寄存器换了"，是这段逻辑不存在。
3. **在 GX9 program 里也找不到**（把同样 5 个 theme2 函数对 21,971 个 program 函数打分：
   0.055–0.198）。所以不是"搬到别的段"，是真的重写了。

后果：这批地址的**表内容**是"GX80 菜单的样式号/字符串 id/布局参数"，GX9 的菜单是另一套；
即使硬给一个地址，补丁值也不成立。**正确做法是按 GX9 自己的菜单代码重新选点，而不是翻译。**
这也解释了为什么 `src/theme2.c` / `theme2_layout.inc` / `pstyle.c` 的 26 条几乎全在尾部。

### 5.2 Ghidra pb1/pb2 的导入只覆盖"从入口可达"的代码

`out/ghidra_pb/gx80_pb1` 只有 5,525 个函数（4 MB 段），大量只经**函数指针表**到达的代码
（菜单分发表、pstyle 取表器）整片没被反汇编：`0xA18BC8`、`0xA3C412`、`0x9E47C2`、`0xA232EA`、
`0xA51C44` 都是真 prologue，Ghidra 里却是空档（"nearest function ends 408 B earlier"）。
本轮的补救是"向后找 prologue + 线性扫描"，但**补出的函数没有 Ghidra 反编译 C**，
语义通道就断了；只剩 token/字面量，证据强度掉一档。

### 5.3 表根可证、行号不可证

4K 时序是典型：表基 `0x6BA8DC ↔ 0x4682910`（代码孪生 + 两侧字面量）是 high 级证据，
但 GX80 23 行 / GX9 26 行、行序和 mode 编号全变，**行→行**没有 ≤2% 的内容对应。
本轮能用"共用 record 的 fps=0 行"这一条结构指纹把终结行钉住（§4.3），
但 mode-8/9 的记录和子表没有这种唯一指纹，只能 REFUSE。

### 5.4 弱锚点的假阳性（为什么纪律不能松）

`0x900c2020`（theme2 布局补丁点的 stock 字）在 GX80 pb1 唯一、在 GX9 pb1 也唯一
（`0x0488F4AE`），看起来是天赐锚点。实际相邻指令完全不同：

```
GX80 0xa58720: 2020 0c90 | baf81610 baf81400 0890 091a 1298 1ffa81fb …
GX9  0x488f4ae: 2020 0c90 | 0b90 1020 adf8ac00 2046 7094 0094 09f0c8fa …
```

这只是 `movs r0,#0x20; str r0,[sp,#0x30]` 这种极常见指令对。**4 B 唯一 ≠ 同源**——
本轮所有"唯一字"候选都用前后 8 条指令否掉了。同理，`0x964408` 的 12 B 命中、
`0x95f53e` 的 token 1.000/1.000（margin 0）也都不能定案。

---

## 6. 复现（照抄能跑）

```bash
cd nova-gx9
# 1) 尾部集合
python - <<'PY'
import csv
rows=list(csv.DictReader(open('out/gx9_port/gx9_addrmap_final.tsv',encoding='utf-8'),delimiter='\t'))
print([r['v13'] for r in rows if r['region']=='program_data' and r['class']=='REFUSE'])   # 22
print([r['v13'] for r in rows if r['region'].startswith('postboot') and r['class']=='REFUSE'])  # 49
PY

# 2) 家族表三条证据（§4.1）
python - <<'PY'
import struct
g80=open('out/gx80_dec/03_program.bin','rb').read(); b80=0x20000
g9 =open('out/gx9_dec/03_program.bin','rb').read(); b9 =0x3E80000
u=lambda d,b,a: struct.unpack_from('<I',d,a-b)[0]
print(hex(0x599f1c+45*0x18), hex(0x44cb6b4+59*0x18))            # 0x59a354 0x44cbc3c
d=sum(1 for i in range(9*0x13e) if g80[0x59a354-b80+i]!=g9[0x44cbc3c-b9+i]); print(d)  # 842
print(hex(u(g9,b9,0x41cda40)), hex(u(g9,b9,0x41cc534)))          # 0x44cbc3c 0x44cbc3c
PY

# 3) u16 表孪生（§4.2）
python - <<'PY'
import struct
g9=open('out/gx9_dec/03_program.bin','rb').read(); b9=0x3E80000
u=lambda a: struct.unpack_from('<I',g9,a-b9)[0]
print(hex(u(0x41aef00)), hex(u(0x41aef00)+0x46))                 # 0x467d2dc 0x467d322
PY

# 4) 时序行 21/22（§4.3）
python - <<'PY'
import struct
g80=open('out/gx80_dec/03_program.bin','rb').read(); b80=0x20000
g9 =open('out/gx9_dec/03_program.bin','rb').read(); b9 =0x3E80000
u=lambda d,b,a: struct.unpack_from('<I',d,a-b)[0]
print([hex(u(g80,b80,0x6ba8dc+12*21+4*k)) for k in range(3)])   # 0xa 0 0x6b989c
print([hex(u(g9 ,b9 ,0x4682910+12*25+4*k)) for k in range(3)])  # 0xb 0 0x4681cb8
PY
```

`out/tails_map.tsv` 的 71 行就是这两块的逐条结论（`v12 / v13 / region / dst / class / evidence`）。

---

## 7. 纪律与已知风险

1. **本轮 8 条新映射里 6 条是 medium**（`0x972e6a`、`0xa3c17c`、`0x6ba9d8/dc/e0/e4`），
   2 条 high 是 `0x59a354` / `0x6b5dee`，另 2 条段基址是并回既有 high。
   使用前请把 medium 当"可用但需二次确认"的地址，不要当 high 直接进构建门禁。
2. **`0xa3c17c` 是单通道**（只有一个 token 分数）；其余 5 条 medium 都有两条以上结构证据
   （`0x972e6a`：函数已映射 + 同偏移窗口；四个行字段：表根已证 + 共用 record 的唯一指纹）。
3. **2:1 塌缩**：`0x6ba9d8` 与 `0x6ba9e4` 都指向 `0x4682A3C`。构建期如果按
   "每个 GX80 地址必须对应一个不同 GX9 地址"做断言，会在这一对上报警——这是**正确行为**，不要"修"。
4. **内容不可搬的地址**：`0x59a354`、`0x6b5dee`、四个时序行字段，地址给到 high/medium，
   但**值**是 GX9 自己的（家族表 29.4% 差异、u16 字段 0xFFFF→0x001E、mode 号 0x0A→0x0B）。
   `table-match.md` 里"用 GX9 自己的槽值"的结论对这几条同样适用。
5. 本报告**没有**改动任何映射表、源码或固件；只新增 `out/tails_map.tsv` 与本文。
   工程外脚本仅用于分析（`%TEMP%` 目录）。
