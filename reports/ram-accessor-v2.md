# RAM 访问函数二次攻坚（round 2）

> 2026-12-06 · 项目 NOVA-GX9 · 角色：RAM 访问函数二次攻坚
> 输入（**只读**）：`out/ram_accessor_map.tsv`（301 行）、`out/ram_map.tsv`、`out/anchor_map.tsv`（642 锚点）、
> `out/gx9_port/gx9_addrmap_final.tsv`（340 条已接受映射）、`out/ghidra/{gx80,gx9_b3e8}/{functions.json,edges.tsv}`、
> `out/ghidra/xmatch_gx80_gx9.tsv`、`out/ram_reads/`（37 个 1 KiB 真机块）、`out/ram_snap/`（9 个采样家族、468 个采样目录）。
> 产出（**只写这三个**）：`out/ram_accessor_map_v2.tsv`、`out/ram_candidates_v3.tsv`、`reports/ram-accessor-v2.md`。
> 铁律执行：**RAM 候选最高 `medium`，本报告 0 条 high**；没有一条"猜的地址"——每个候选都是 GX9 反汇编里
> **同指令偏移、同操作数形式、同访存宽度**读出来的操作数。第一轮产物 `out/ram_accessor_map.tsv` /
> `out/ram_candidates_v2.tsv` 未改动（sha256 见 §6）。

---

## 0. 一页纸

| 项 | 数值 | 说明 |
|---|---:|---|
| 301 个访问函数里第一轮已映射 | 115（high 40 + medium 75） | 原样保留，`round=1` |
| 本轮重新评估的未映射访问函数 | **186** | 第一轮 REFUSE 的全部 |
| **本轮新映射** | **18**（high 2 + medium 16） | 4 条 final 直命中 + 14 条 callee-twin |
| v2 表映射总数 | **133 / 301（44.2%）** | 115 + 18 |
| v2 仍 REFUSE | **168** | 见 §3.4 分类 |
| B 层目标地址（`access_functions` 非空、`mapped_functions` 全空） | 101 | 与第一轮同口径 |
| 完全无解地址（一个访问函数都没映射） | **37 → 34** | 本轮新覆盖 3 个 |
| 101 个里仍无任何 RAM 候选 | **65** | = 34 完全无解 + 31 有映射但无同偏移语句 |
| **本轮新增 RAM 候选** | **2**（均 `candidate`） | 新地址：`0x1fc88bc→0x621933c`、`0x1f60246→0x613b5b7` |
| 本轮旁证（旧候选、新访问函数） | **3** | `0x1d22fa4→0x5eb3610`、`0x1f60242→0x613b5b2`、`0x1d766c4→0x5ec45dc` |
| 候选有真机回读值 | **4 / 5** 条 v3 行 | 1 条新候选 + 3 条旁证；1 条 468 轮 live 采样全程不变 |
| 候选落在已确证菜单活表 | 1 | `0x5eb3610`（`0x5eb2000` 一带菜单记录区） |
| `class=high` 的 RAM 候选 | **0** | 铁律 |

**一句话**：642 个新锚点让 callee 通道多判出 8 个唯一候选（其中 2 个被 tok 反证/占用拒掉，留下 6 个）；
加上 final 表直命中 4 个、以及用完整已知集重算 callee 通道补回的 8 个（第一轮漏判），共 **18** 个访问函数
第一次拿到 GX9 目标。这 18 个都能指回 B 层地址，但按"同偏移同形式同宽度"只读出 **2 个新候选**；
另有 3 条旁证。剩下的 **34 个地址**仍没有一个访问函数被映射，**31 个地址**有映射但 GX9 侧同偏移语句对不上。

---

## 1. 口径与输入快照

### 1.1 地址口径

| 项 | 值 |
|---|---|
| GX80 program 基址 | `0x00020000`（`out/gx80_dec/03_program.bin`，Thumb-2） |
| GX9 program 基址 | **`0x03E80000`**（`out/gx9_dec/03_program.bin`，Thumb-2） |
| GX9 RAM 合法窗口 | `0x05000000 .. 0x06500000`（沿用 `reports/ram-scout.md` §1.4） |
| 访问函数地址口径 | GX80 **v1.3** 运行时地址；`0x1d79b20` 这类 v12≠v13 的行按 `v13` 取值 |

### 1.2 输入 sha256（本次计算的实际版本）

| 文件 | sha256 |
|---|---|
| `out/anchor_map.tsv` | `794388c78de3054a2fae4a89e9050af025a3b42f0e023791a1c334a6555150eb` |
| `out/gx9_port/gx9_addrmap_final.tsv` | `daa62665587a2b4356f4045fe3eb36a48ebf4f72bde22d5e38735e4378064bf1` |
| `out/ram_accessor_map.tsv` | `8fc357182972438cb639874d10d60dc2eba61e1cccd002a6183a1b21d093d4c4` |
| `out/ram_map.tsv` | `db97a2f7699b5f72def475b69c44210dca7decd878c7d03c6f1a0e64ba9a507d` |
| `out/ram_candidates_v2.tsv` | `579ffd6f5f992a9e85c9ca8f04e8a096f0ad8fb65ad42cbcae162a944fdfd5e7` |

### 1.3 已知映射集合 S 的组成（callee 通道的"已映射"底座）

本轮把项目里**已接受**的函数级映射合成一个集合 S，用于把访问函数的每个 callee 投到 GX9 的被调集合：

| 来源 | 参与条数（函数入口双边） |
|---|---:|
| `xmatch_gx80_gx9.tsv` `class=exact` | 5,937 |
| `gx9_addrmap_final.tsv` 非 REFUSE | 130 条函数入口（另 210 条是 BL 站点/数据，非函数入口；去重后新增 86） |
| `anchor_map.tsv` 642 锚点 | 632（10 条已在其它来源） |
| `semantic_map` high、`batch_map` high/medium、`code_tail` high/medium、`code_final` high/medium、`code_resume` high/single、`addrmap_union` high、`tablehandlers` high/medium、`symbol_map` high/medium | 合计并入 |
| 第一轮 115 条访问函数映射 | 115 |
| **去重后 S** | **6,771** |

> 读法：`anchor_map` 与 `final` 都不是"直接给出访问函数目标"（186 个里只有 4 个能在 final 里直命中，`anchor_map` 0 个）；
> 它们的作用是**把更多 callee 变成已映射**，让 callee-twin 通道能跑。

---

## 2. 方法：三条通道 + 一条操作数硬约束

### 2.1 访问函数映射通道（任务 1）

| 通道 | 判据 | 强度 |
|---|---|---|
| `final-direct` | 访问函数 v13 恰好在 `gx9_addrmap_final.tsv` 的非 REFUSE 行里，且两侧都是 Ghidra 函数入口 | final 表 class=high/medium；channels 列出独立子通道 |
| `callee-twin` | 把 F 的每个已映射 callee 投到 GX9 被调集合，取交集；**整个 21,971 函数里唯一**、尺寸比 `G/F ≥ 0.7` 才算候选 | 单通道；需要**≥2 个已映射 callee**（1 个太弱，见 §3.3） |
| 占用检查 | 候选 G 若已被另一个 GX80 源（S/final/anchor）占用，按一对一原则拒绝 | 拒绝条件 |
| 冲突检查 | 两个通道给不同 G → REFUSE；tok 强指向别的 G（ratio≥0.6 且 margin≥0.1）→ REFUSE | 拒绝条件 |

判定：**2 个独立通道同目标 = high；1 个强单通道 = medium；冲突/占用/弱证据 = REFUSE。**
本轮新映射里 high 只有 2 条（final 的两个 high 子通道 `codetail:high`+`sdk:high` 同时命中）；
其余 16 条都是 medium（14 条 callee 单通道 + 2 条 final 单/双 medium 子通道）。**没有为了凑数把单通道抬成 high。**

### 2.2 操作数级候选（任务 2）

对每个新映射的访问函数 F→G、以及 `ram_map.tsv` 里 F 负责的每个 RAM 地址 A：

1. 用 capstone（Thumb-2）反汇编 F，找**指向 A 的站点**：
   - `ldr rX,[pc,#imm]` 的 literal 值 == A；
   - `movw/movt`、`adr` 常量 == A；
   - `[rB,#disp]`，且 rB 在函数内被 local literal 装成 A（线性、保守的寄存器值跟踪；调用点清 caller-saved）。
2. 取站点相对函数首的偏移 `rel`，在 G **同一偏移** `G+rel` 取指令；
3. 要求**助记符/访存宽度相同**（`ldrb↔ldrb`、`str↔str`，`ldr.w` 归一化为 `ldr`）且**操作数形式相同**
   （`literal↔literal` / `base+disp↔base+disp`）；
4. 候选 = GX9 那条指令自己算出的有效地址（literal 直接给；base+disp 为读出的基址 + 读出的位移）；
5. 只接受落在 `0x05000000..0x06500000` 的候选；
6. 记 `drel=0`、两侧基址寄存器/位移、可搬性；
7. 置信度沿用第一轮：

```
medium    := 得票>=2 且最高票唯一 且来自>=2个不同访问函数
             且 可搬票>=2 且 可搬票>不可搬票 且 候选落在窗口
candidate := 单票 / 只有一个访问函数 / 不可搬占多数 / 别名冲突 / 等票冲突
禁止 high ：窗口未坐实 + 没有一条真机读写证明同语义
```

> 方法自证：用同一套代码对第一轮已知的 `0x209e1e→0x413443c / 0x1d2328c→0x5eb39a8` 重算，
> 得到 `rel=0x6a`、`ldr r2,[pc,#0x180] → ldr r2,[pc,#0x164]`、候选 `0x5eb39a8`，与第一轮 §4.3 完全一致。

---

## 3. 结果一：18 个访问函数第一次拿到 GX9 目标

### 3.1 分布

| class | 条数 | 通道 | 条数 |
|---|---:|---|---:|
| high | **2** | `final: codetail:high + sdk:high` | 2 |
| medium | **16** | `final-direct`（单/双 medium 子通道） | 2 |
| | | `callee-twin`（14 条，其中 6 条 anchor 触发、8 条基线重算） | 14 |
| **合计** | **18** | | 18 |

### 3.2 逐条（`out/ram_accessor_map_v2.tsv` 的 `round=2` 行）

| GX80 F | GX9 G | class | 通道/证据 | 尺寸 | tok |
|---|---|---|---|---|---|
| `0xc2978` | `0x401357a` | medium | final codetail:high note=agreed by codetail:high | F80 548B / G9 468B | ratio 0.537 best=0x401357a margin 0.339 |
| `0x1651b2` | `0x41b5bf4` | medium | callee 2/6 | F80 212B / G9 260B | ratio 0.380 best=0x41b5bf4 margin 0.215 |
| `0x207f7c` | `0x4131dea` | medium | callee 4/6 | F80 116B / G9 204B | ratio 0.614 best=0x4131dea margin 0.114 |
| `0x209ae2` | `0x4134050` | medium | callee 3/5 | F80 96B / G9 154B | ratio 0.745 best=0x4134050 margin 0.164 |
| `0x213a60` | `0x41a4c2e` | medium | callee 4/11 | F80 144B / G9 154B | ratio 0.673 best=0x41a4c2e margin 0.263 |
| `0x216cae` | `0x4154776` | medium | callee 2/8 | F80 188B / G9 172B | ratio 0.522 best=0x4154776 margin 0.221 |
| `0x2183a8` | `0x414096a` | medium | callee 3/20 | F80 184B / G9 186B | ratio 0.702 best=0x414096a margin 0.175 |
| `0x21846a` | `0x4140ebc` | medium | callee 4/22 | F80 176B / G9 186B | ratio 0.778 best=0x4140ebc margin 0.148 |
| `0x219e36` | `0x4143530` | medium | callee 3/14 | F80 130B / G9 154B | ratio 0.687 best=0x4143530 margin 0.298 |
| `0x234b16` | `0x415624e` | medium | callee 2/3 | F80 76B / G9 126B | ratio 0.506 best=0x41561da margin 0.020 |
| `0x2403fa` | `0x416fa0c` | medium | callee 2/69 | F80 902B / G9 954B | ratio 0.443 best=0x416fa0c margin 0.211 |
| `0x292dd0` | `0x41a686a` | medium | callee 6/8 | F80 122B / G9 126B | ratio 0.774 best=0x41a686a margin 0.229 |
| `0x292f1a` | `0x41a69e6` | high | final codetail:high,sdk:high note=agreed by codetail:high,sdk:high | F80 34B / G9 32B | ratio 0.667 best=0x41a69e6 margin 0.030 |
| `0x293bf4` | `0x419b1ec` | medium | callee 3/15 | F80 188B / G9 226B | ratio 0.699 best=0x419b1ec margin 0.377 |
| `0x2b6d48` | `0x41b46ee` | medium | final codefinal:medium,handler:medium note=agreed by codefinal:medium,handler:medium | F80 6B / G9 8B | ratio 0.857 best=0x42edf24 margin 0.000 |
| `0x361d02` | `0x401a35a` | medium | callee 4/11 | F80 536B / G9 784B | ratio 0.329 best=0x401a35a margin 0.001 |
| `0x38fff6` | `0x4252d00` | medium | callee 3/10 | F80 130B / G9 140B | ratio 0.557 best=0x4252d00 margin 0.251 |
| `0x392174` | `0x427f270` | high | final codetail:high,sdk:high note=agreed by codetail:high,sdk:high | F80 138B / G9 148B | ratio 0.350 best=0x427f270 margin 0.094 |

> `tok` 是独立复核通道（mangled 指令 token 的 difflib 相似度），只作"有没有反证"用：
> 上述 18 条里 tok 的 best 与 callee/final 目标一致的有 16 条；`0x2b6d48`、`0x234b16` 的 tok best
> 指向别的函数（`0x2b6d48` 是 6 字节 thunk 的并列 1.000；`0x234b16` 指向相邻的 `0x41561da`，margin 0.020），
> 除 2 条 high 外全部 medium；没有一条因为"看着像"升 high。

### 3.3 被拒绝的 3 条 near-miss（写进 v2 的 REFUSE evidence）

| GX80 F | 唯一 callee 候选 | 为什么拒 |
|---|---|---|
| `0x213eaa` | `0x425b332`（2 个已映射 callee，168→140 B） | tok ratio **0.147**、tok best `0x41a5848` ratio 0.618 margin 0.275 —— 独立通道强反证；不猜 |
| `0x2b273c` | `0x41ab21c`（3 个已映射 callee，80→160 B） | 目标已被 GX80 `0x2b25bc` 占用（`final`/S 一对一冲突） |
| `0x3698ba` | `0x4025334`（122→192 B） | 只有 **1** 个已映射 callee，单 callee 唯一性太弱；tok 0.222 也不支持 |

> 这三个地址仍然留在"无解"里（`0x1f6028b` 就是 `0x213eaa` 负责的字节）。

### 3.4 为什么不是更多：168 个仍 REFUSE 的分类

| 原因 | 条数 | 含义 |
|---|---:|---|
| 无已映射 callee | 73 | 调用图通道没有起点；其中很多函数的 callee 连 xmatch 都没有 |
| callee 交集为空 | 15 | 已映射 callee 的 GX9 目标之间没有共同调用者 |
| callee 签名不唯一 | 77 | 交集里有多于 1 个尺寸相容的 GX9 函数，无法唯一判定 |
| 唯一但被拒 | 3 | 见 §3.3 |
| **合计** | **168** | |

> 按本轮同一 S 口径，642 个锚点把 186 个里的"无已映射 callee"从 77 降到 75（剩余 168 条 REFUSE 里 73 条）。
> 第一轮报告的"100 条无已映射 callee"用的是更窄的已知集，不能直接相减。剩下这 73 条所在区域的调用邻居**本身也没有锚点**，
> 与 `reports/anchor-propagate.md` 的结论一致：这片区域调用图没有第一跳。

---

## 4. 结果二：RAM 候选（2 新增 + 3 旁证）

### 4.1 严格同偏移下，18 个新函数只读出 8 条站点对齐

18 个新函数负责的 RAM 地址共 20 个（其中 2 个函数各负责 2 个地址）。逐个地址跑操作数对齐后：

| 结果 | 条数 | 说明 |
|---|---:|---|
| F 侧找到指向 A 的站点、G 侧同偏移同形式同宽度 | **6**（F,A 对） | 共 8 条站点，合并成 5 个候选地址 |
| F 侧有站点、G 侧同偏移助记符/形式不同 | **12** | 函数重编译后指令错位，按铁律不硬凑 |
| F 侧根本没有指向 A 的站点 | **2** | ram-scout 把"结构体基址±偏移"记到 F 名下，F 并不直接访问 A |

> 典型：`0x213a60` 负责 `0x1f60220`，F 在 `+0x76 strb.w r0,[r4,#0x158]` 访问它，
> 但 G `0x41a4c2e` 在 `+0x76` 是 `bl`，对应的 `strb` 移到了 `+0x82` —— 偏移错位，不能算。

### 4.2 2 个新候选（`out/ram_candidates_v3.tsv`，status=new）

| v12 | GX9 候选 | class | 访问函数 | 站点 | 真机 |
|---|---|---|---|---|---|
| `0x1fc88bc` | **`0x621933c`** | candidate | `0x1651b2->0x41b5bf4` | 0x78: F0x1651b2 `ldr r1,[pc,#0x6c]` (lit 0x1fc88bc) -> G0x41b5bf4 `ldr r1,[pc,#0x288]` (lit 0x621933c) | block 0x06219000 NOT in out/ram_reads (no readback) |
| `0x1f60246` | **`0x613b5b7`** | candidate | `0x38fff6->0x4252d00` | 0x4e: F0x38fff6 `ldrb.w r1,[r5,#0x17e]` -> G0x4252d00 `ldrb r1,[r0]` (G r0=lit 0x613b5b7 loaded at +0x4c) | block 0x0613b400 +0x1b7 u32=0x0b000000 (u8@addr=0x00) |

**候选 1：`0x1fc88bc → 0x621933c`**

```
F 0x1651b2 +0x78  ldr r1, [pc, #0x6c]    literal @0x165298 = 0x1fc88bc
G 0x41b5bf4 +0x78  ldr r1, [pc, #0x288]   literal @0x41b5ef8 = 0x621933c
form=literal, drel=0, portable;  size 212 -> 260 B
note: G 随后 `subs r1,#0x60` -> 实际基址 0x62192dc（候选按字面量记，沿用第一轮口径）
真机：block 0x6219000 不在 out/ram_reads（无回读值）
```

**候选 2：`0x1f60246 → 0x613b5b7`**

```
F 0x38fff6 +0x4e  ldrb.w r1, [r5, #0x17e]   (r5 = 0x1f600c8 -> 0x1f60246)
G 0x4252d00 +0x4e  ldrb r1, [r0]             (r0 = literal @0x425da0 = 0x613b5b7)
form=base+disp, drel=0, NOT portable (base r5->r0, disp 0x17e->0x0); size 130 -> 140 B
真机：block 0x613b400 +0x1b7  u8=0x00, u32=0x0b000000
```

### 4.3 3 条旁证（status=corroborate：旧候选，新访问函数）

| v12 | 已有候选 | 新访问函数 | 新证据 | 真机 |
|---|---|---|---|---|
| `0x1d22fa4` | `0x5eb3610` | `0x209ae2->0x4134050` | 0x18/0x2c/0x32: three literal loads, G literal all = 0x5eb3610 (portable) | block 0x05eb3400 +0x210 u32=0x010400ed (u8@addr=0xed) |
| `0x1f60242` | `0x613b5b2` | `0x292dd0->0x41a686a;0x292f1a->0x41a69e6` | 0x36 (F0x292dd0 `ldrb.w r0,[r4,#0x17a]`) and 0xe (F0x292f1a `ldrb.w r0,[r0,#0x17a]`) -> G `ldrb r0,[r0]` with G r0=lit 0x613b5b2 | block 0x0613b400 +0x1b2 u32=0x01000401 (u8@addr=0x01) |
| `0x1d766c4` | `0x5ec45dc` | `0x2b6d48->0x41b46ee` | 0x0: F0x2b6d48 `ldr r0,[pc,#0x1c4]` (lit 0x1d766c4) -> G0x41b46ee `ldr r0,[pc,#0xfc]` (lit 0x5ec45dc) | block 0x05ec4400 +0x1dc u32=0x00000000 (u8@addr=0x00) |

- `0x209ae2→0x4134050`（本轮新映射，medium）在 **3 条 literal 站点**（+0x18/+0x2c/+0x32）全部读出 `0x5eb3610`，
  与第一轮 `0x1d22fa4→0x5eb3610` 的 9 票/5 函数**独立重复**；该地址同时是 `0x1d23ad4` 的既有候选（别名冲突保留）。
- `0x292dd0→0x41a686a`、`0x292f1a→0x41a69e6` 两个新映射在 +0x36/+0xe 都读出 `0x613b5b2`，
  与第一轮 `0x1f60242→0x613b5b2` 一致。
- `0x2b6d48→0x41b46ee` 在 +0x0 读出 `0x5ec45dc`，与第一轮 `0x1d766c4→0x5ec45dc` 一致
  （注意 G 侧随后 `adds r0,#0x74`，实际基址 `0x5ec4650`，候选仍按字面量记）。

### 4.4 真机对照（任务 3）

`out/ram_reads/` 37 个 1 KiB 块 + `out/ram_snap/` 9 个家族共 468 个采样目录：

| v3 行 | 真机块 | 读回值 | live | 判定 |
|---|---|---|---|---|
| `0x1fc88bc→0x621933c` | 0x6219000 | **无**（未读） | 无 | 唯一没有真机值的行 |
| `0x1f60246→0x613b5b7` | 0x613b400 +0x1b7 | u8=0x00（u32=0x0b000000） | 无 | 菜单记录区，字节级字段 |
| `0x1d22fa4→0x5eb3610` | 0x5eb3400 +0x210 | **0x010400ed** | **468 轮全部 0x010400ed** | 菜单记录 `id=0x00ed, flags=0x0104`（可见+可用），静态 |
| `0x1f60242→0x613b5b2` | 0x613b400 +0x1b2 | **0x01000401** | 无 | 菜单记录 `id=0x0401, flags=0x0100` |
| `0x1d766c4→0x5ec45dc` | 0x5ec4400 +0x1dc | **0x00000000** | 无 | 空槽/未用字段 |

**菜单活表标注**：`0x5eb3610` 落在 `0x5eb2000` 一带的菜单记录区。真机已确证：
- `0x5eb2000` = 8 字节记录数组（`u16 id | u16 flags | u32 ptr`），本轮 468 轮采样恒为 `0x01040000`；
- `0x5eb2400` = 同结构，46 轮采样恒为 `0x01040055`；
- 开菜单时 `flags 0x0104 ↔ 0x0102` 翻转（`reports/ram-live-state.md` §二）；
- `0x5eb3610` 本身在 468 轮里**没有变化**，符合"操作数级候选是静态表项"的结论。

> 边界：真机只证明"这个地址可读、内容形态与该单元角色一致"，不证明语义等价。
> 这就是候选封顶 `candidate`/`medium`、没有 `high` 的原因。

---

## 5. 仍无解的清单与原因

### 5.1 完全无解：37 → 34 个地址（一个访问函数都没映射）

| v12 | 访问函数数 | 原因 |
|---|---:|---|
| `0x1d20d54` | 2 | B：callee 签名不唯一 |
| `0x1d2167c` | 1 | B：callee 目标无共同调用者 |
| `0x1d21a8c` | 1 | B：callee 签名不唯一 |
| `0x1d21b04` | 2 | B：callee 签名不唯一 |
| `0x1d2204c` | 2 | B：callee 签名不唯一 |
| `0x1d220fc` | 2 | B：callee 签名不唯一 |
| `0x1d22a3c` | 1 | B：callee 签名不唯一 |
| `0x1d22f5c` | 2 | B：callee 签名不唯一 |
| `0x1d23224` | 1 | B：callee 签名不唯一 |
| `0x1d23a8c` | 1 | B：callee 目标无共同调用者 |
| `0x1d23c8c` | 1 | B：callee 目标无共同调用者 |
| `0x1d23d44` | 1 | B：callee 目标无共同调用者 |
| `0x1d23dcc` | 1 | B：callee 目标无共同调用者 |
| `0x1d23de4` | 1 | B：callee 目标无共同调用者 |
| `0x1d23f4c` | 1 | B：callee 目标无共同调用者 |
| `0x1d240ec` | 1 | B：callee 目标无共同调用者 |
| `0x1d2413c` | 1 | B：callee 目标无共同调用者 |
| `0x1f60208` | 3 | B：callee 签名不唯一 |
| `0x1f60217` | 4 | B：callee 签名不唯一 |
| `0x1f60218` | 2 | B：callee 签名不唯一 |
| `0x1f60228` | 2 | B：callee 签名不唯一 |
| `0x1f60243` | 1 | B：callee 签名不唯一 |
| `0x1f60244` | 4 | B：callee 签名不唯一 |
| `0x1f60261` | 3 | B：callee 签名不唯一 |
| `0x1f60288` | 1 | A：全部访问函数无已映射 callee |
| `0x1f60289` | 1 | A：全部访问函数无已映射 callee |
| `0x1f6028a` | 1 | A：全部访问函数无已映射 callee |
| `0x1f6028b` | 1 | U：唯一 callee-twin 被 tok 反证拒绝 |
| `0x1f602c5` | 1 | B：callee 签名不唯一 |
| `0x1f603c9` | 1 | B：callee 签名不唯一 |
| `0x1f60424` | 1 | B：callee 签名不唯一 |
| `0x1f6046a` | 1 | A：全部访问函数无已映射 callee |
| `0x1f6046b` | 1 | A：全部访问函数无已映射 callee |
| `0x1f6049a` | 1 | A：全部访问函数无已映射 callee |

原因汇总：**A** 6 个（全部访问函数无已映射 callee）、**B** 27 个（有已映射 callee，但交集为空/签名不唯一）、
**U** 1 个（唯一 callee-twin 被 tok 反证拒绝，`0x1f6028b`）。

### 5.2 有映射、但没有候选：31 个地址

`0x1d20d9c`、`0x1d20fb4`、`0x1d220d4`、`0x1d22b3c`、`0x1d766ac`、`0x1d79b20`、`0x1f5d415`、`0x1f5fd80`、
`0x1f601c4`、`0x1f60229`、`0x1f60238`、`0x1f60245`、`0x1f60247`、`0x1f60248`、`0x1f60276`、`0x1f6028c`、
`0x1f6028e`、`0x1f6029f`、`0x1f602eb`、`0x1f60304`、`0x1f6030b`、`0x1f60339`、`0x1f60376`、`0x1f603c2`、
`0x1f603c3`、`0x1f603cd`、`0x1f60431`、`0x1fc3bcc`、`0x206e264`、`0x3b00940`、`0x51dca68`

其中：
- **2 个本轮新覆盖但语句对不上**：`0x1f60229`（新映射 `0x392174→0x427f270`，4 个 F 站点，G 同偏移全部不同）、
  `0x1f603c2`（新映射 `0x234b16→0x415624e`，1 个 F 站点，G 同偏移不同）；
- **2 个 D 类（推断到窗口外）**：`0x3b00940→0x20940`、`0x51dca68→0x96305d4`，第一轮已判不可用；
- 其余 **27 个 C 类**：函数能对上，但 GX9 重编译后同偏移语句不存在（第一轮 28 个 C 类里 `0x1f60246` 本轮
  拿到候选，故 27 个）。

### 5.3 汇总

| 口径 | 第一轮 | 本轮 |
|---|---:|---:|
| 301 个访问函数里已映射 | 115 | **133** |
| 101 个 B 层地址里"至少一个访问函数被映射" | 64 | **67**（+3：`0x1f60229`、`0x1f603c2`、`0x1fc88bc`） |
| 101 个里"有任何 RAM 候选" | 34 | **36**（+2：`0x1fc88bc`、`0x1f60246`） |
| 101 个里"完全无解" | 37 | **34** |
| 101 个里"有映射但无候选" | 30 | **31**（+2 新覆盖，−1 转候选） |

---

## 6. 复现与校验

### 6.1 产物

| 文件 | 行数 | sha256 |
|---|---:|---|
| `out/ram_accessor_map_v2.tsv` | 301（+表头） | `8c6029a5eb266421ccde2e2b3cf7e5ccb4f3baaf08345333056bb7d236a49d4d` |
| `out/ram_candidates_v3.tsv` | 5（+表头） | `12427d0bd5cbdc396864e7a6d20d4fcd651308cd414b79f9f74fce1b4ad852a6` |
| `reports/ram-accessor-v2.md` | 本文件 | — |

### 6.2 单条复核（不需要本报告的脚本）

```bash
cd nova-gx9
# 访问函数映射：看 out/ram_accessor_map_v2.tsv 的 round=2 行
awk -F'\t' 'NR==1 || $4=="2"' out/ram_accessor_map_v2.tsv

# 候选：每条给出 F+rel / G+rel / 两侧原始指令
column -t -s $'\t' out/ram_candidates_v3.tsv

# 真机值（u32 小端；offset = addr - (addr & ~0x3ff)）
python - <<'PY'
import struct
for a,blk in [(0x5eb3610,0x5eb3400),(0x613b5b2,0x613b400),(0x613b5b7,0x613b400),(0x5ec45dc,0x5ec4400)]:
    d=open(f'out/ram_reads/{blk:08x}.bin','rb').read()
    print(hex(a), hex(struct.unpack('<I',d[a-blk:a-blk+4])[0]))
PY
```

### 6.3 操作数复核要点

- `0x1651b2 +0x78` 的 literal 在 `0x165298`，值 `0x1fc88bc`；`0x41b5bf4 +0x78` 的 literal 在 `0x41b5ef8`，值 `0x621933c`；
- `0x38fff6 +0x4e` 的 `r5` 在本函数被 `ldr r5,[pc,#...]` 装成 `0x1f600c8`，`+0x17e` = `0x1f60246`；
  `0x4252d00 +0x4c` 装 `r0=0x613b5b7`，`+0x4e` 是 `ldrb r1,[r0]`；
- `0x209ae2` 的三条 literal 站点（+0x18/+0x2c/+0x32）指向同一个池字 `0x5eb3610`；
- `0x292dd0 +0x36` / `0x292f1a +0xe` 的 `[r4/r0,#0x17a]` 与 G 侧 `ldrb r0,[r0]`（`r0=0x613b5b2`）同偏移。

---

## 7. 边界与下一步

1. **新增 18 条映射里 16 条没有拿到两个独立通道。** 它们的方向明确（callee 全镜像唯一/ final 直命中），
   但都不是"两把独立尺子同时量中"，所以没有一条 RAM 候选能升 medium 以上。
2. **2 个新候选都是 `candidate`**：一个没有真机回读（`0x621933c`），一个是非可搬的 base+disp
   （`0x613b5b7`，G 侧把偏移折进 literal）。施工前必须做"改一个设置看它变不变"的定向实验。
3. **34 个完全无解地址**不是这轮能靠静态映射解决的：它们要么访问函数本身没有已映射 callee，
   要么 callee 签名不唯一。下一步只有两条路：
   - 换通道：按模块做真机 UI 事件差分（菜单/曝光/画质/对焦分批），不从映射器走；
   - 等区域锚点：这片 0x1f60xxx 的调用图邻居本身缺锚点，需要别的批次先钉死邻居。
4. **没有改第一轮产物**：`out/ram_accessor_map.tsv` / `out/ram_candidates_v2.tsv` 的 sha256 与计算前一致；
   v2 表里 283 行是原样复制（`round=1`），18 行是新增（`round=2`），3 条 near-miss 只在 evidence 末尾追加了 round2 注记。

---

*本报告的所有数字都能指回：`out/ram_accessor_map_v2.tsv` 的 evidence 列（映射）、
`out/ram_candidates_v3.tsv` 的 evidence 列（候选）、`out/ram_reads/<block>.bin`（真机值）、
`out/ram_snap/*/s*/<block>.bin`（live 采样）。分析脚本在工程外运行，未写入项目。*
