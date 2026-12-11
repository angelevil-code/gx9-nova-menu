# 上游 NOVA「调色/风格」模块 → GX9 移植可行性评估

> 2026-12-11 · agent `upstream-port` · **纯分析，未改任何代码**
> 只读输入：`repo/developer/src/{pstyle,looks,filmdb,lutc}.c`、`{pstyle,looks,filmdb,lutc,vlogluts,lutgroups}.h`、
> `out/gx9_dec/03_program.bin`（GX9 V1.51 明文，base `0x03E80000`）、`out/ramdump/GX9RAM.BIN`（真机 RAM 快照）、
> `out/page0-map/items.json`、`port/gx9/navv19/*`、`build/gx9/tree/src/*`、`reports/romdesc-regen.md`、
> `out/lut-audit/their/gx9_lut.h`（**对方**的分析，未独立验证）。
> 新增脚本：`out/upstream-port/probe_gx9_ps{,2,3,4,5,6}.py`（全部只读，见 §9）。

## 证据分级（沿用本项目口径）

| 级 | 含义 |
|---|---|
| **A** | 我自己逐字节/逐指令复算过，或真机实测 |
| **B** | 同构孪生 / 结构推断 / 两条证据一致但没有直接实测 |
| **C** | 他人转述、口径未复算；**引用时一律标「未独立验证」** |

---

## 0. 结论速览

| 问题 | 答案 |
|---|---|
| **推荐先移植哪个** | **`lutc.c`**。0 个未知点、0 个固件地址，能直接把现有 `Looks` 页第 3 行「LUT strength（PREVIEW）」做成真的；同时把「base+LUT 合成」这一能力做出来，后面 film look 必须用它 |
| **第一个真功能** | `pstyle` 的「切 Photo Style」子集：**3 个未知点**，其中 2 个用一次**只读**探针就能解（不需要写任何字节） |
| **最可能卡在哪** | ① **哪个字节是真值**：真机 RAM dump 里 `mirror+0x47C = 11` 而 `settings+0xFB0 = 0`，两个候选**互相矛盾**；② mirror 很可能是**派生副本**，单独写它会被 664 B 设置块回灌覆盖——这正是 `0x0007` 那类「写进去但不生效」 |
| **不建议做** | `pstyle` 的名称/图标 hook、隐藏风格（V-Log L / Cinelike）开启、`rom_fam` 重写、`feat.c` 整体移植、`looks.c` 里 60 条 LUT film（数据不在手上） |
| **一句话风险** | 唯一会「一写坏全局」的是 **家族表 `0x44CBC3C`**（所有风格共享）；描述符表和记录池反而很安全——**记录池在固件里零直接引用**，只能经表的 A..D 指针到达（A） |

---

## 1. 上游四个模块到底依赖什么

### 1.1 `pstyle.c`（348 行）—— 四块，只有逻辑跟机型无关，值全是 GX80 的

| 块 | 内容 | 依赖 | 可移植性 |
|---|---|---|---|
| A 刷新/接口 | `pstyle_refresh()`、`pstyle_current/base/iso_variant/live_row/live_family()` | 6 个固件地址 | 全部要换 |
| B 映射 | `ROW_K0[11]`、`FAMILY[11]`、`pstyle_row_for()`、`pstyle_row_ptrs()` | 表值（GX80 行为模型）+ `PS_DESC_TABLE` | 纯数学/表格式，**值要按 GX9 重推** |
| C 曲线安装/还原 | `rom_desc[45×6]`、`rom_fam[9×0x13e]`、`cbuf/cflip` 双缓冲、`enc_bw()` Thumb BL 编码器 | 2 个数据表 + `PS_DESC_TABLE`/`PS_FAMILY_TABLE` | 逻辑可复用，**两张表要重生成** |
| D 名称/图标 | `pstyle_names_enable()` + 2 个代码补丁点 + 9 张 UI 表 + 9 个字符串 id + 2 条 trampoline | GX80 的 `0xa2ff2c`/`0xa324d8` 及其字符串 id 空间 | **机型专属，GX9 零基础** |

`pstyle.c/.h` 里一共 **133 个不同的十六进制常量**，其中真正是「地址」的：

* 6 个 RAM/表地址：`0x599e1c`（描述符表）、`0x59a254`（家族表）、`0x01f5d0c8`（UI 状态）、`0x020709b8`（settings）、`0x0206ed64`（holder）、`0x0206fc5c`（请求字）
* 2 个代码补丁点：`0xa2ff2c`（2 列查表）、`0xa324d8`（3 列查表）
* 9 个 UI 表地址 + 9 个字符串 id（`0x7bb/0x7bc/0x8b2`、`0xb74/0xb75`、`0xb77/0xb78`）
* 47 个记录指针（`rom_desc` 的 A..D 字段，纯数据）

上游还有一句关键注释（`pstyle.c:230`）：*两个缓冲区/行，因为固件缓存 `0x248e5e` 在记录指针没变时跳过重算*. 这条缓存是否存在，是 GX9 移植的一个独立未知点（§4.1 U5）。

### 1.2 `looks.c`（105 行，96 条 look，22.8 KB）—— 纯数据

```
struct look { name, desc, rec[42], fam*, has_fam, family_src, group, mono,
              lut, grain, nvar, var[4], lutname }        n_looks = 96
```
* `rec[42]`：**42 字节 tone 记录**（前 14 字节 = 28 个宽度 nibble，后 28 字节 = 逐段增量）
* `fam`：144 字节的**色彩家族 blob**（`fam_0/fam_1` 两个共享静态数组）
* `lut`：`a:\NOVALUTS.BIN` 里的**记录号**，`-1` = 不用 LUT；`LOOKS_PACK_RECORDS = 326`
* 5 个分组名（`Cinema` / `Lumix-style` / `Film colour` / `Film B&W` / `Creative`）

**零固件地址。** 但它的值全部是「按 GX80 的 Standard 曲线设计的」——`repo/developer/gen/mklooks.py:6` 直接读
`../../decrypted_v12/program.plaintext.bin` 的 `0x59963c` 当锚点。**这决定了它不能原样搬**（§4.1 UL1）。

### 1.3 `filmdb.c`（107 行，96 条，23.4 KB）—— 纯数据，零依赖

`filmspec` 只有字符串、`iso`、`shelf`、`grain/punch/colour/warmth`、`painter`、`ink[5][2]` 和 4 个标题字段；
另加 5 条 256 项 `short` 曲线（`prof_ang/light/spec/metal/dark`，合计 2.5 KB）。
**它就是货架标签+绘制参数，和相机没有任何关系。**

### 1.4 `lutc.c`（69 行）/ `vlogluts.h`（10 行）/ `lutgroups.h`（5 行）

* `lutc.c`：9×9×9 YCbCr 表的 triflinear 采样、compose、strength、blend、luma、apply。**连 `plat.h` 都不 include**，纯整数数学。
* `vlogluts.h`：2 张 2187 B 的 V-Log L 表 + `vlog_rec[42]` + `vlog_preview[256]`。
* `lutgroups.h`：12 个分组名。

三者 **0 依赖、0 未知点**。

### 1.5 缺一块：`feat.c` 才是消费者

`looks.c`/`pstyle.c` 在 NOVA 里只有一个消费者：`feat.c`（**1393 行**）。承担
`feat_apply_look()`（`feat.c:133`）、`look_curve_y()`、`fam_from_look/fam_sat/fam_mixer`、`grain_apply`、
`film_load/lutfilm_active`、`feat_grain_level` 等，并和 `natmenu`/`i18n`/`cfg`/`theme`/`g9grain` 深度耦合。
**只搬 pstyle+looks 而不搬 feat 的这一小块，等于搬了一堆没人调用的数据。** 这一块不在任务给的清单里，但必须计入工作量（§3 表末行）。

---

## 2. GX9 侧独立核对（本轮新证据）

### 2.1 三段式布局与 GX80 同构（A）

我用 `probe_gx9_ps.py` 直接读了 GX9 明文镜像，并把算术全部用脚本复算：

| 项 | GX80 v1.2（NOVA 源码常量） | GX9 V1.51（我实测） | 结论 |
|---|---|---|---|
| 记录池 | `0x5995e8`，**50** × `0x2a` = `0x834` | `0x44caefe`，**47** × `0x2a` = `0x7b6` | 同架构 |
| 描述符表 | `0x599e1c`，45 × `0x18` = `0x438` | `0x44cb6b4`，59 × `0x18` = `0x588` | 同架构 |
| 家族表 | `0x59a254`，9 × `0x13e` | `0x44cbc3c`（**条数未知**） | 位置规则同、条数不同 |
| 记录池紧接表 | `0x5995e8+0x834 = 0x599e1c` ✅ | `0x44caefe+0x7b6 = 0x44cb6b4` ✅ | **两边都严格相邻** |
| 表紧接家族 | `0x599e1c+0x438 = 0x59a254` ✅ | `0x44cb6b4+0x588 = 0x44cbc3c` ✅ | **两边都严格相邻** |

⇒ **GX9 的 Photo Style 表区是 GX80 的同一套设计，只是记录数 50→47、行数 45→59。** 这是本轮最有价值的一条：`pstyle.c` 的**模型**可以整体照搬，不需要重新发明；要换的只有计数、地址、两张数据表。

### 2.2 42 字节记录格式与 GX80 完全一致（A）

按 `mklooks.py:decode()` 的同一算法解 GX9 记录池（`0x44caefe + 0x2a*idx`）：

```
rec  0: widths=AAAAAAAAAAAAAAAAAAAAAAAAAAAA   incr=21×28          ← 线性/平坦
rec  1: widths=96777888888899999999AAAAAABB
rec  2: widths=66777888888899999999AAAAAABB                       ← 行 1 的 A（Std/k0）
rec 35: widths=667777777777778888889999ABCC
NOVA looks.c rec_standard: widths=667777777777778888889999ABCC    ← 与 rec35 同形、不同值
```

宽度 nibble + 增量段的结构、`1<<n` 的步长、`32*d` 的增量含义全部对得上 ⇒ **记录格式是同一套，值不同**。
`rec 0` 是 `AA×14 + 21×28`（平坦），`rec 2/13/39/43/46` 是正常曲线形状。
**没有一条 GX9 记录与 NOVA 的 `rec_standard` 逐字节相等** ⇒ `looks.c` 的曲线必须按 GX9 的锚点重算，不能直接烧。

### 2.3 描述符表在固件里只有一个消费者函数（A）

我把全镜像所有 Thumb `ldr rX,[pc,#imm]`（T1 93,869 条 + T2 2,227 条）都解出目标字再比对：

| 目标 | 真实 ldr 字面量 | 位置 |
|---|---|---|
| `0x044CB6B4`（描述符表） | **2 条**（同一个池槽被读两次） | `0x04003B58` `ldr r2,[pc,#0x1f0]`、`0x04003B66` `ldr r5,[pc,#0x1e4]`，都在 `0x04003B50` 内 |
| `0x044CBC3C`（家族表） | **6 条** | `0x041CA258/0x041CAB3C/0x041CC1F8/0x041CC982/0x041CCE30/0x041CD650`，全部 `ldr r1,...`，聚在 `0x041CA2xx..0x041CD6xx` |
| `0x044CAEFE`（记录池） | **0 条** | 19 处「出现」全在描述符表内部（`0x44cb6b8`…），不是代码引用 |
| `0x0634FCB8`（settings） | **3,282 条** | 遍布全镜像 |
| `0x06137C90`（设置镜像） | **6,130 条** | 遍布全镜像 |

三条推论（都是 A）：

1. **描述符表只有一个读函数** `0x04003B50`，它只有 **1 个调用者**（`0x0400312C`，在 `0x04003120` 的开头）。想换曲线，入口只有这一个，非常干净。
2. **记录池没有任何直接引用** ⇒ 池里的内容只通过表的 A..D 指针被读到 ⇒ `pstyle_install_curve()` 那种「表项指向我们自己的 RAM 缓冲」的做法在 GX9 上同样成立，而且**不会踩到别的东西**。
3. 家族表确实被 6 处代码引用（`reports/romdesc-regen.md` 用「6 个 4 字节字」当证据，我这里升级为「6 条真实 ldr 字面量」），但**引用处没有暴露条数**（6 处全把基址装进 `r1` 传给别的函数）。

### 2.4 settings `0x0634FCB8` / `+0xFB0` / `+0xFBC`（分层：A / A / B / C）

`probe_gx9_ps2.py` 对每个访问 `+0xFB0/+0xFBC` 的指令向前回溯 `ldr rX,[pc,#imm]` 并解出字面量：

```
0x04003CA8 [r0] <- ldr 0x04003CA6 'r0,[pc,#0xa0]'  literal=0x0634FCB8
0x040BE868 [r0] <- ldr 0x040BE858 'r0,[pc,#0x2b4]' literal=0x0634FCB8
0x040BEEA4 [r0] <- ldr 0x040BEEA2 'r0,[pc,#0x7c]'  literal=0x0634FCB8
0x040D653E [r0] <- ldr 0x040D653C 'r0,[pc,#0xd8]'  literal=0x0634FCB8
0x03FCCB92 [r1] <- ldr 0x03FCCB90 'r1,[pc,#0x31c]' literal=0x0634FCB8   …（共 15 处抽样，全部命中）
```

* `0x0634FCB8` **确实是一个 RAM 结构基址**（3,282 条 ldr 字面量）——**A**，「对方未独立验证」的那条现在可以升级。
* `+0xFBC` 的 bit6 **确实是独立的一位**：
  `0x04003CA6 ldr r0,[pc,#0xa0]` → `0x04003CA8 ldrb.w r0,[r0,#0xfbc]` → **`0x04003CAC ubfx r0,r0,#6,#1`** → `str [r4,#0x18]` —— **A**。
* 但同一个字是**多位状态机**：`0x040BF25E ldrh r0,[r4]` → `bic r0,r0,#4; orr r0,r0,#2` → `b #0x40bee2a` —— **A**。所以「bit6 = PS 待重算，OR 一下就触发」**没有证据**（B 上限），见 §7 R2。
* `+0xFB0` 被固件自己写成 `0xF`：`0x040BF232 strb.w r1=#0xf, [r2,#0xfb0]`，读侧 `0x040BEEA4 ldrb; cmp r0,#0xf` —— **A（0xF 是哨兵）**；「0..10 = 风格索引」只是**B**。

### 2.5 真正的「应用」入口是 `0x0413E53A`，不是 `0x04003AB2`（A）

`probe_gx9_ps4.py` 反汇编 + BL 全镜像扫描：

```
0x0413E53A  push {r4,r5,r6,lr}
0x0413E544  ldr  r0,[pc,#0x68]        ; = 0x06137C90（设置镜像）
0x0413E548  ldrb.w r2,[r0,#0x484]
0x0413E554  addw r4, r0, #0x47c
0x0413E558  ldrb.w r0,[r0,#0x47c]     ; ← style
0x0413E578  ldrb.w r1,[r0,#0x47d]     ; ← variant
0x0413E57E  bl   #0x4133a0e  …        ; 一串 per-aspect applier
```

* **19 个调用点**，包括 `0x0426E81A`（就是菜单项 `0x0032` Photo Style 的 L2 case 体）和 L2 分发器区域的
  `0x04270CC0/0x04270D14/0x04270D36` ⇒ 这是「把当前 PS 值应用下去」的函数 —— **A**。
* `0x04003AB2` 则是：`push {r4,r5,lr}; sub sp,#0x1c; mov r4,r1; mov r5,r0; mov r0,sp; bl 0x04003BF4;`
  `mov r2,r4; mov r1,sp; mov r0,r5; bl 0x04003120; pop` —— 它把 **r1（第二个参数）当输出块指针**往下传，
  而 `0x04003120` 第一件事就是 `str r6,[r4]`。⇒ **传 `param=0` 会往地址 0 写一个字**（A：指令级）——见 §2.8 勘误 2。

### 2.6 菜单项 `0x0032`（Photo Style）的 L2 case 什么都不写（A，来自 `out/page0-map/items.json`）

```json
{"id":"0x0032","name":"Photo Style","state":4,"type":1,"sub":"0x00000000",
 "case":"0x0426E814","writes":[],"write_kind":"noop(default)",
 "read_fields_all":["mirror+0x484","mirror+0x3908","mirror+0x47C","mirror+0x47D"],
 "case_asm":["cmp.w sl,#0","beq …","bl #0x413e53a","bl #0x41afe5e","pop.w …","movs r0,#1","b.w …"]}
```

⇒ **通过固件自己的 L2 分发器提交 `0x0032`，不会写任何设置字段，只会重跑一次 `0x0413E53A`。**
这既是「提交 ≠ 生效」陷阱的根源（§7 R1），也是**最安全的「请固件重算一次 PS」的触发器**（§6）。

### 2.7 真机 RAM dump 的两个候选**互相矛盾**（A 读数 / C 结论）

`out/ramdump/GX9RAM.BIN`（GXRM v1；按 `analyze_ramdump.py` 的块格式解析：13 块，442,488 B 全部消费）：

```
0x0613810C  mirror+0x47C   = 0x0B (11)     0x0613810D  mirror+0x47D = 0x01 (1)
0x06350C68  settings+0xFB0 = 0x00 (0)      0x06350C69  settings+0xFB1 = 0x00
0x06350C74  settings+0xFBC = 0x0000
```

> 算术自查：`0x0634FCB8 + 0xFB0 = 0x06350C68`（不是 `…E68`）。第一版脚本把 `+0xFB0` 手算成 `+0x11B0`，
> 被"报告里每个数都用脚本复算"这条纪律当场抓住并改正；**改正后的值不变（仍是 0x00）**，所以结论不变。

同一份 dump 里镜像块是**自洽**的（`mirror+0x48C` u16 = `0x0100` = 4:3，正好等于我们 `Aspect Ratio` 表的第一项
`p0_sub_00[0] = 0x0100`，A）——所以 dump 本身可信，**是「哪个字节代表 Photo Style」这件事没定**。
⇒ 「`+0xFB0` 就是当前 PS 索引」= **C（未独立验证）**；「`mirror+0x47C/+0x47D` 是 PS 值与变体」= **B**（被应用函数读取）。

### 2.8 勘误（本轮纠正三条）

| # | 原说法 | 出处 | 实测 | 级别 |
|---|---|---|---|---|
| 1 | 「tone record 区 `0x844CAEFE`，**每行 2 个 42 字节槽，行间隔 `0x54`**」 | 任务书 / `out/lut-audit/their/gx9_lut.h:65` `GX9_PS_REC_STRIDE 0x54` | **不成立**。记录是一个**共享池**：`0x44caefe + 0x2a*idx`，47 条，条与条之间 `0x2a`；表里的行**只存指针**，59/59 行都与别的行共享 A 记录（11 个共享组，例如 `0x44caefe` 被 19 行共用）。`0x54 = 2×0x2a` 只是巧合 | **A** |
| 2 | 「`0x04003AB3` = `gx9_ps_recalc_now(style_row, param)`，同步重算」 | 任务书 / `their/gx9_lut.h:327` | **危险且错**。`0x04003AB2` 是把 `r1` 当**输出块**指针的包装器，`param=0` 会让 `0x04003120` 往地址 `0` 写 `str r6,[r4]`（向量表区）。它**不是**重算入口；重算入口是 `0x0413E53A`（§2.5） | **A**（指令级） |
| 3 | 「`0x04003ab2` 是『记录取用器』」 | `reports/romdesc-regen.md` §1.2(c) | 部分错：`0x04003AB2` 是包装器，取记录的是它调用的 `0x04003120`（其内部调 `0x04003B50` = `pstyle_row_ptrs` 孪生） | **A** |

---

## 3. 模块表

| 模块 | 行数 | 依赖（固件侧） | 我们是否已有 | 需要新逆向的点 | 难度 |
|---|---:|---|---|---|---|
| **`pstyle.c`** | 348 | 6 个 RAM/表地址 + 2 个代码补丁点 + 9 张 UI 表 + 9 个字符串 id + `rom_desc[45×6]` + `rom_fam[9×0x13e]` | ❌ `navv19` 完全没有；`build/gx9/tree/src/pstyle.c` 有一份，但**6 个 RAM 地址全是 GX80 原值**（`0x020709b8` 等），只有表地址被机械改写 ⇒ 跑起来会读错内存 | 全量 **8** 个（MVP 子集 **3** 个）→ §4 | 高 |
| **`looks.c`** | 105（96 条） | 无固件地址；隐式依赖 42 B 记录格式 ✅ + 144 B 家族 blob + `a:\NOVALUTS.BIN` 记录号 | ❌（但 `build/gx9/tree/src/looks.c` 可直接编译） | **2**（曲线要按 GX9 锚点重算；家族 blob 语义/条数）+ **1 项数据获取**（`NOVALUTS.BIN` 不在工作区） | 中 |
| **`filmdb.c`** | 107（96 条） | 无 | ❌ | **0** | 低（数据）/ 中（货架 UI 另算） |
| **`lutc.c`** | 69 | 无（不 include `plat.h`） | ❌（`navv19` 只有 `lut3d_lite.c`，那是对 `lut3d.c` 的移植，不是 `lutc.c`） | **0** | **极低** |
| **`vlogluts.h`** | 10 | 无 | ❌ | **0**（表可直接用；`vlog_rec` 的锚点未验） | 极低 |
| **`lutgroups.h`** | 5 | 无 | ❌ | **0** | 极低 |
| *（伴随）* `feat.c` | 1393 | `pstyle`+`looks`+`lut3d`+`natmenu`/`i18n`/`cfg`/`theme`/`grain` | 部分（tree 里有，未接） | 0 个**新固件**未知点，但 1 个架构选择（搬哪一小块）+ 大工程量 | 高 |

**「已有」的准确说法**：`navv19`（真机最强载荷，243,680 B）里**一行都没有**；`build/gx9/tree` 里有全套源码，
但那是「上游树 + 机械改地址」的产物，`pstyle.c` 的 6 个 GX80 RAM 地址一个都没改（`REWRITE_REPORT.tsv` 里这些是
`refuse`/不在映射表），`rom_desc` 需要 `port/gx9/patches/pstyle_romdesc_gx9.patch` 才能变成 GX9 词（该补丁只应用在
`build/gx9/tree_romdesc/` 副本上，主树未打）。

---

## 4. 工作量：以「未知点个数」计

> 口径：一个未知点 = **必须先搞清楚、否则不能写一行正确代码**的问题。
> 分三类：**离线**（读镜像/脚本就能解）、**只读真机**（插卡跑一次只读探针）、**需写**（要真机写操作才能证）。

### 4.1 未知点清单

| ID | 未知点 | 影响模块 | 归类 | 现状 |
|---|---|---|---|---|
| **U1** | 当前 Photo Style 的**权威字节**是 `mirror+0x47C` 还是 `settings+0xFB0`？（dump 里 11 vs 0，互相矛盾） | pstyle/MVP | **只读真机** | 未解，1 次探针可解（§6.3 步骤 1） |
| **U2** | **style code 表**：界面上的每个 Photo Style 名字 ↔ 哪个字节码（dump 里出现过 `11`，所以至少 12 个值 0..11） | pstyle/MVP | **只读真机** | 未解，同一探针可解 |
| **U3** | `mirror` 相对 `settings` 是**派生副本**还是权威？（664 B 块的泵方向） | pstyle/MVP | 半离线 + 需写一次 | 未解；`page0_live.c:179` 说 case 体确实会「整块回灌」，方向未标 |
| **U4** | **style→row 映射**（GX9 的 `0xe0b90` 孪生）：59 行里哪几行给哪个 style × ISO 变体 | pstyle 全量 | **离线**（要一轮专配） | 未解；`romdesc-regen` §1.4 只给了 GX80 标签 |
| **U5** | 记录缓存「指针没变就跳过」在 GX9 是否也存在（`0x248e5e` 孪生） | pstyle 全量 | 半离线 | 初步 **无缓存**：`0x04003120` 每次入口都 `bl 0x04003B50` 重读表（A），需真机确认一次 |
| **U6** | `rom_fam` 的**边界/条数**（现在写死 9×`0x13e`；第 9 条之后仍是同形记录） | pstyle 全量 / looks | **离线** | 未解；6 条家族表引用都不暴露条数 |
| **U7** | `0x0413E53A` 能否从**我们的上下文**安全调用（19 个调用点都在固件 UI/提交路径） | pstyle 全量（MVP **不需要**，走 case 体） | 需写 | 未解；建议永远走 `0x0032` case 体，绕开它 |
| **U8** | GX9 的「值→字符串」查表函数孪生 + Cinelike D/V、V-Log L 的字符串/图标 id | pstyle 装饰块 | 新逆向 | **零基础**（GX9 侧一行分析都没有） |
| **UL1** | `looks.c` 的 36 条 tone 曲线要按 **GX9 的 Standard 记录**重锚 | looks | **离线** | 可解：GX9 锚点记录已拿到（`rec 2` = `0x44caf52`，就是描述符行 1 的 A 指针），重跑 `mklooks` 的 `decode/encode` 即可 |
| **UL2** | 144 B「家族 blob」的语义 + GX9 家族条数（与 U6 同源） | looks | 离线 | 与 U6 合并计数 |
| **UD1** | `a:\NOVALUTS.BIN`（326 条记录）**不在工作区**，`gen/` 的输入（`decrypted_v12/`、`out/NOVALUTS.BIN`）也没有 | looks 的 60 条 LUT film | **数据获取**（不是逆向） | 未解；`repo/developer/{out,decrypted_v12,tmp}` 全不存在 |

### 4.2 按模块汇总

| 模块 | 未知点 | 离线可解 | 只读真机可解 | 需写一次 | 新逆向/数据 |
|---|---:|---|---|---|---|
| `lutc.c` + `vlogluts.h` + `lutgroups.h` | **0** | — | — | — | — |
| `filmdb.c` | **0**（数据）/ 1（货架渲染器，非固件） | — | — | — | — |
| `looks.c` | **2**（UL1、UL2）+ 1 数据 | 2 | — | — | 1（UD1） |
| `pstyle.c` — **MVP 子集**（切风格） | **3**（U1、U2、U3） | 0.5 | 2 | 0.5 | — |
| `pstyle.c` — 全量 | **8**（U1–U8） | 3（U4、U6、U3/U5 的静态部分） | 2（U1、U2） | 2（U7 + U3/U5 的实测部分） | 1（U8） |

> 建议的对外口径：
> **「pstyle：8 个未知点——3 个可离线解、2 个读一次就能解、2 个要真机写一次、1 个是全新的 UI 字符串逆向；只做『切风格』的子集是 3 个未知点（其中 2 个只读可解）。」**

---

## 5. 推荐顺序

| 步 | 做什么 | 新未知点 | 判据（做到什么算完） | 回滚 |
|---:|---|---|---|---|
| **0** | **`lutc.c` → 让 `LUT strength` 成真** | **0** | `Looks` 页第 3 行不再带 `*`；100/75/50/25% 各自写出一张合成表（`lut9_blend(identity, card, s)` → `lut3d_apply_packed`），开关一次画面可见变化 | 关 `LUT On/Off` 即回原状；不碰任何新地址 |
| **1** | **只读探针**：每个菜单 tick 记 `mirror+0x47C/+0x47D`、`settings+0xFB0/+0xFB1/+0xFBC`；人在**相机自己的菜单**里把 Photo Style **挨个**选一遍（至少 12 个值） | 解 U1、U2 | 日志里出现 12 个不同的 `code`，且某一列与界面名字一一对应 | 纯只读，零风险 |
| **2** | **提交 `0x0032` 的空操作**：用现成的 `p_call(0x04270043)` level 2 路径提交一次（先按现有白名单流程量一次侧写） | 解 U3 的一半 | `writes=[]` 的既有结论在真机上成立；664 B 块逐字节比对 + eep 副本比对 | 已有 `p0_after_commit`/`eep_audit` 全套 |
| **3** | **切 PS 的 MVP**：写 `mirror+0x47C = code` → 提交 `0x0032` → 回读 | 3 | 回读一致 + 全块无侧写 + 画面风格改变 | 写回原值 + 再提交一次 |
| **4** | **装一条曲线**（`pstyle_install_curve` 的 GX9 版）：先用 `vlogluts.h` 的 `vlog_rec[42]` 装到 `Std/k0` 行 | +2（U5、U7 若直调） | 画面明显变平/变 log；关掉能精确还原 | `pstyle_restore_row(row)`（GX9 原表已备） |
| **5** | **`looks.c` 的 36 条 tone look**：写离线脚本按 GX9 锚点重算 `rec[42]`，再按第 4 步装 | +1（UL1） | 三条 look 的灰阶与 GX9 Standard 对齐（不偏曝光） | 同上 |
| **6** | **家族表**（U6 解了之后才允许）：先只做「读 + 校验」，不写 | +1（U6） | 能说出 GX9 家族表的条数与每条边界 | 只读，无写 |
| **7** | `filmdb` 货架 UI | 0 固件 | 独立立项：要搬 M-Film 的货架渲染（`theme2`/`s9menu` 系） | — |

**为什么 `lutc.c` 排第 0**：它是唯一「零未知点 + 立刻有用户可见效果 + 只用已验证路径」的一步；
而且第 5 步（base+LUT 合成）**必须**先有它。

---

## 6. 最小可行第一版：只做「切 Photo Style 并让相机接受」

### 6.1 已经到手的东西（全部 A）

| 件 | 值 | 证据 |
|---|---|---|
| 菜单项 id | `0x0032`（`state=4` 可用，不是灰行） | `out/page0-map/items.json` |
| 该项 L2 case | `0x0426E814`，`writes=[]`（只调应用函数） | 同上 |
| 应用函数 | `0x0413E53A`（读 `mirror+0x47C/+0x47D`，19 个调用点） | 我的反汇编 + BL 扫描 |
| 设置镜像基址 | `0x06137C90`（`P0_MIRROR`），`+0x47C` / `+0x47D` | `page0_fields.h` + 真机 dump 自洽性 |
| 提交机制 | `p_call(0x04270043)`，`G_BLOCK{page=0,item,value,level=2,table=0x05EB08E0}` | `page0_live.c`，**真机 Color Space 已验证** |
| 回读/侧写审计 | `p0_after_commit()`、`eep_audit`、`p0_side_bytes` | `page0_live.c`，真机在用 |

### 6.2 还缺的（就这 3 个未知点）

1. **U1**：`mirror+0x47C` 是「设置」还是「显示副本」；`settings+0xFB0` 又是什么（dump 矛盾）。
2. **U2**：每个风格名字 ↔ 码值。
3. **U3**：写 `mirror` 会不会被 664 B 回灌冲掉（决定「写完立刻提交」是否足够，还是必须先写 `settings`）。

### 6.3 三步实施（照抄即可开工）

```
步骤 1（只读，0 字节写入）
  在 nav 的菜单 tick 里加 6 行日志：u8[mirror+0x47C]、u8[mirror+0x47D]、
  u8[settings+0xFB0]、u8[settings+0xFB1]、u16[settings+0xFBC]、u32[mirror+0x47C-4]
  人手动在相机菜单里把 Photo Style 挨个选一遍（至少 12 个值） → 得 U1/U2。
  （这是唯一「零风险且信息量最大」的一步，建议先做，再谈别的。）

步骤 2（一次提交，不改值）
  p0_commit(row=4, value=当前值) —— 走的还是 item 0x0032。
  观察：664 B 块 diff、eep diff、画面是否闪一下。
  目的：证 U3 的一半（case 体会不会回灌）+ 确认「提交=重算」这个用法成立。

步骤 3（真功能）
  write u8[mirror+0x47C] = code;         // 或 settings+0xFB0，视 U1 结果
  p_call(0x04270043) with G_BLOCK{item=0x0032, level=2, table=0x05EB08E0};
  read back mirror+0x47C == code;        // 回读
  diff 664 B 块 + eep;                   // 侧写
```

### 6.4 不在 MVP 里（明确划出去）

* 不碰 `settings+0xFBC` 的 bit6（§7 R2）
* 不碰描述符表、不装曲线（那是第 4 步）
* 不碰家族表（那是第 6 步，而且可能永远不做）

---

## 7. 风险

### R1 「Photo Style 会不会像 `0x0007` 那样写进去但不生效？」——**会，而且机理相同**

先说清 `0x0007` 到底是什么（`port/gx9/navv19/whitelist.h`）：**行 `state=2`（相机自己把它置灰）且编码未证**
——「写 1 读回 4、写 2 读回 5」；另外 `CURRENT.md` 的 P0-1 记录：写某些行会让固件**把 664 B 设置总块整块回灌**，
静默改掉用户没碰的字段（实测 `0x007B=1` → `Rec Quality 0x20→0x21`）。

Photo Style 踩同一个坑，有两条独立路径：

1. **结构层（A）**：`0x0032` 的 L2 case 体 `writes=[]`、`write_kind=noop(default)`。
   ⇒ 走分发器提交它，**返回值会是成功，但一个字段都没改**。这比 `0x0007` 更「像成功」——`0x0007` 至少是灰行。
2. **副本层（B）**：`mirror+0x47C` 很可能是从 settings 泵过来的**派生副本**。只写 mirror，
   下次 664 B 回灌就复原 ⇒ 表现为「写完立刻生效、几秒后自己变回去」。这与 `0x0007` 的失效表现同类。
3. **编码层（C）**：PS 的码值未知（U2）。若按 0..11 猜着写，读回「看起来对」但相机可能映射到别的风格
   ——正好是 `0x0007`「写 1 读 4」的复刻。

**对策**：MVP 的三步里，步骤 1 先解 U1/U2；步骤 3 必须「回读 + 全块 diff + eep diff」三件套同时过才算成功
（这套东西 `page0_live.c` 已经在真机上跑通了，不用新写）。

### R2 `bit6` 触发是不是必须？——**不必须；而且不建议用它当触发**

* bit6 是**真的位**（`0x04003CAC ubfx #6,#1`，A），但 `+0xFBC` 这个 u16 是**多位状态机**
  （`0x040BF25E bic #4 / orr #2`，A）。
* 没有任何证据表明「OR 上 bit6」会让 PS 重算；GX9 自己的重算路径是：**改值 → 调 `0x0413E53A`**
  （`0x0032` 的 case 体就是这么做的，A）。
* 所以：**别用 bit6。要重算就提交 `0x0032`**（等价于让固件自己调应用函数），这样连 U7（上下文安全）都绕过了。

### R3 改 PS 索引会不会影响用户已有照片 / 已有设置？

| 对象 | 影响 | 依据 |
|---|---|---|
| **已拍的 RAW/JPEG** | **不影响**。PS 是拍摄期管线设置，RAW 里没有 PS，JPEG 已固化 | 常识 + PS 只出现在拍摄路径 |
| **相机设置（持久）** | **会影响且会持久**：设置块 + eep 副本都会被写，换卡/重启仍在。所以必须提供「恢复原值」，并沿用 `eep_audit` | 白名单测试就是按「字段 + eep 副本」两处算 CLEAN（A） |
| **会话级的曲线安装** | **掉电不还原的坑**：`pstyle_install_curve` 改的是 RAM 里的描述符指针。GX9 **关机不清 RAM**（软开关），CURRENT.md 铁律：「要彻底清空：拔电池 ≥2 分钟」⇒ **「关机」不能当回滚**，必须显式 `pstyle_restore_row()` | CURRENT.md「操作铁律」（A，项目实测） |
| **家族表** | **blast radius 最大**：所有风格共享同一张家族表；条数/大小写错（U6）会同时改坏**每一个**风格的色彩 | §2.3 的 6 条引用 + `romdesc-regen` §6.1（B） |
| **正在拍/正在回放** | 装曲线会让**接下来每一帧**都变；若用户正在拍，等于中途换胶片。必须 gate 在「菜单里、非录制」 | NOVA 的 `p_recording` 门（B） |

### R4 其它具体风险

* **照抄 `gx9_lut.h` 的 `gx9_ps_recalc_now()` 会写地址 0**（§2.8 勘误 2）。如果谁先把它接进代码，第一次调用就可能挂死。
  本报告 §2.8 已把这条钉住；接线前先读那一节。
* **`0x0413E53A` 的调用上下文**（U7）：19 个调用点全在固件 UI/提交路径。**若将来要直调，必须走 UI 任务排队**
  （natmenu 的教训：`p_ui_call` 排 job 给相机 UI 任务才叫「真的生效」）。MVP 不需要直调。
* **体积**：`navv19` 当前 243,680 B；`looks.c`+`filmdb.c` 编进二进制约 **10–15 KB**（估算，源码 46 KB 不等于二进制），
  `pstyle` 约 7.5 KB text + 5.3 KB bss（`romdesc-regen` 实测：打补丁后 text 7,490 B / bss 5,252 B，补丁前 7,154 / 4,006）。
  合计 < 20 KB ⇒ 仍在 1 MiB 窗口内，但**必须在 `build_navv19.sh` 的链接断言里复核**（估算，标 C）。

---

## 8. 明确不建议做（及原因）

| # | 不建议 | 原因 |
|---|---|---|
| 1 | **`pstyle_names_enable()`（Cinelike D/V、V-Log L 的名字与图标）** | 需要 GX9 侧**整套**新逆向：`0xa2ff2c`/`0xa324d8` 的孪生、9 张 UI 表、9 个字符串 id、图标 id 空间（U8）。**零基础**，而且要往固件**代码段写 4 字节补丁**（blast radius 比数据表大一个量级）。收益只是「菜单上多两个名字」——**投入产出比最差** |
| 2 | **开启隐藏风格（Cinelike D/V、V-Log L）** | 光是「名字」还不够：风格可用性被录制/拍照模式、ISO 区间、Filter 等多个门控（NOVA 的 `pstyle_row_for` 注释就写了「只在 P/A/S/M/Creative Video、无滤镜、无场景模式」）。GX9 的门控一个都没分析。等于把 U4+U8 再加 3~4 个未知点 |
| 3 | **`rom_fam[]` 重写（家族表）** | `romdesc-regen` §6.1 已明确：GX9 家族表**条数未知**（第 9 条之后仍是同形记录），而现在树里会把它当 9×`0x13e` 写进去 ⇒ 可能覆盖别的记录。**这是唯一能一次改坏全部风格的写操作**。U6 解之前一行都不该写 |
| 4 | **`looks.c` 里 60 条 LUT film（Portra/Velvia/Tri-X…）** | 依赖 `a:\NOVALUTS.BIN`（326 条记录），**文件不在工作区**，`gen/` 的输入（`decrypted_v12/`、`out/NOVALUTS.BIN`）也不在 ⇒ 数据获取问题，不是逆向问题。**做 36 条 tone look 就够证明链路**，60 条等数据到位再说 |
| 5 | **整体移植 `feat.c`（1393 行）** | 它把 `natmenu`/`i18n`/`cfg`/`theme`/`g9grain` 全拉进来，而 `navv19` 的 UI/i18n 是自己的（`ui.c` + `i18n_pack_v8.c` + 9 页 47 行）。**这不是移植，是合并两套架构**。正确做法是抽 `feat_apply_look()` 那一小块（约 100 行）重写成 navv19 风格 |
| 6 | **用 `settings+0xFBC` 的 bit6 当「重算请求位」** | §7 R2：它是状态机字里的状态位，不是请求位。GX9 的请求方式是「改值→调应用函数」 |
| 7 | **直接照搬 `gx9_lut.h`** | 它至少有 3 处与本轮实测冲突：`GX9_PS_REC_STRIDE 0x54`（错，是 `0x2a` 的共享池）、`gx9_ps_recalc_now()`（写地址 0）、`GX9_PS_REQ_BIT6` 当触发位（无证据）。**只能当线索，不能当依据** |

---

## 9. 复现与产物

```bash
cd nova-gx9
python out/upstream-port/probe_gx9_ps.py    # A/B/C/D/E/F：settings 字面量、+0xFB0/+0xFBC 指令、表/池引用、0x04003AB2 反汇编、42B 记录解码
python out/upstream-port/probe_gx9_ps2.py   # 逐条解析 +0xFB0/+0xFBC 访问的**基址寄存器**字面量；PS 簇反汇编
python out/upstream-port/probe_gx9_ps3.py   # BL 调用者扫描 + PS 模块 +0xFBC 的 ubfx 位提取 + 映射表搜索
python out/upstream-port/probe_gx9_ps4.py   # 0x04003120（tone 块构造器）及其调用者 / PS apply 簇
python out/upstream-port/probe_gx9_ps5.py   # 严格字面量扫描：区分「真 ldr 引用」与「碰巧同值的指令字节」
python out/upstream-port/probe_gx9_ps6.py   # 真机 RAM dump 里 mirror+0x47C / settings+0xFB0 / +0xFBC
```

全部只读；无任何写入、无真机操作、未改 `port/gx9/**`、`repo/**`、`_todo.json`、`CURRENT.md`。

### 关键证据索引

| 结论 | 在哪 |
|---|---|
| GX9 记录池 47×0x2a、表 59×0x18、家族表紧随其后（与 GX80 同构） | 本报告 §2.1；`probe_gx9_ps.py` 段 F |
| 描述符表只有 2 条 ldr 字面量、都在 `0x04003B50`；记录池 0 条 | §2.3；`probe_gx9_ps5.py` |
| `settings=0x0634FCB8` 是真 RAM 基址（3,282 条）；`+0xFBC` bit6 用 `ubfx #6,#1` 取 | §2.4；`probe_gx9_ps2.py` / `probe_gx9_ps3.py` |
| `0x0413E53A` 读 `mirror+0x47C/+0x47D`，19 个调用点含 `0x0426E81A` | §2.5；`probe_gx9_ps4.py` |
| 真机 dump：`mirror+0x47C=11` vs `settings+0xFB0=0`（矛盾） | §2.7；`probe_gx9_ps6.py` |
| `0x0032` 的 case `writes=[]`、`write_kind=noop` | §2.6；`out/page0-map/items.json` |
| `0x0007` = 灰行 + 编码未证；664 B 回灌风险 | §7 R1；`port/gx9/navv19/whitelist.h`、`CURRENT.md` |
| 白名单 13 条 CLEAN、`0x0032` 不在其中（当前按 preview 拒） | `port/gx9/navv19/whitelist.h`、`reports/sidebar-whitelist-2026-12-11.md` |
| GX80 侧布局/记录数（50×0x2a、45×0x18、9×0x13e） | `repo/developer/src/pstyle.h` + 算术复算 |

---

## 勘误（2026-12-12 凌晨，由 `reports/pstyle-probe-2026-12-11.md` 复核后追加）

本文 §2.6 / §6.1 里"**提交 `0x0032` 就能免费触发 PS 重算**"这条**不成立**，原因是我漏了一层门禁：

1. **`0x0032` 的 case 根本到不了**：`0x04270042`（level 2）→ `0x0426E066` → 先调门禁 `0x0413F8BE`；
   `0x0032` 行的 `sub == 0`，而门禁对 `0 / 1 / 0x0B` 全部返回 1 ⇒ `0x0426E074 bne` 直接 pop。
   全镜像 BL 扫描：`0x0426E814` **0 个调用者、0 个绝对指针**，唯一入口就是门禁之后的跳表。
2. 就算它跑起来，case 体里**两个 `bl`** 也不只调 `0x0413E53A`：另一个 `0x041AFE5E` 会 `str r0,[r1,#0x4ac]`
   （即 `0x061293F8 = 1`），不是空操作。
3. 仿真实测（真固件 dispatcher）：提交 `0x0032` → case/apply/`0x041AFE5E` **各 0 次**，
   只有门禁拒绝的两个通用记账字节 `0x061387B4/B5 00→01`（`0x0055`、`0x0016` 被拒时同样会写）。
   ⇒ **原样上机不值得：不是危险，是无效。**

## 正确的免费触发器是 `0x001F`（Filter Settings）

`0x001F` 与 `0x0032` **共享同一个 case 体 `0x0426E814`**，但它的行有合法 sub 表
（`0x05EB53B8 = {0,1,2}`，`state=4`）⇒ 门禁接受 ⇒ case 真的跑：

| 项 | 结果 |
|---|---|
| case / `0x0413E53A` / `0x041AFE5E` | **各 1 次** |
| WIN / EEP / CTR / 两个 664 B | **全 0** |
| `mirror+0x47C/47D` | 不变 |
| `0x061293F8`（psflag）| **0 → 1**（证明 apply 已返回）|
| 派生菜单表 `0x05EB0000..0x05EB97FF` | 首次重写 **127 B**，**第二次提交 0 B**（幂等）|
| navv23 护栏 | `verdict=ok side=0` |

**用途要改**：它不是"切风格"，是"**请固件重算一次 PS 派生表**"。

## 对 navv23 审计窗口的要求

现有审计窗口 `0x06137C90 + 0x4740` **看不见 `0x05EB0000..0x9800` 的那 127 B**，
所以用 `0x001F` 做实验时，需要：
- 增加**第 4 审计区**（菜单块），或
- 用"**两次提交逐字节幂等**"作为判据（第二次提交必须 0 B 变化）。
