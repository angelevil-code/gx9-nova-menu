# NOVA-GX9 · code/postboot 终局（非 RAM 字面量）

> 2026-12-06 · 角色：`code-postboot-final`
> **只读输入**：`port/gx9/rewrite_gx9.py --check` 当日输出（`code 169 = 92 可翻 / 77 拒`，`postboot 54 = 24 / 30`）、
> `out/gx9_port/gx9_addrmap_final.tsv`（917 行）、`out/{anchor_map,batch_map,code_tail,data_map,dispatcher_map,lvm4k_map,
> semantic_map,symbol_map,table_map,tablehandlers_map,tails_map,settings_map_v2,postboot_map,postboot_map_ghidra,postboot_deep,gx9_port/gx9_addrmap_union}.tsv`、
> `out/ghidra/{gx80,gx9_b3e8}/functions.json`、`out/ghidra_pb/{gx80,gx9}_pb{1,2}/functions.json`、
> `out/{gx80_dec,gx9_dec}/{03_program,05_postboot1,06_postboot2}.bin`、`repo/developer/**`（只读）。
> **只写**：`out/code_postboot_final.tsv`（107 行 = code 77 + postboot 30）与本文件；`out/gx9_port/gx9_addrmap_final.tsv` **未改**（由 lead 合流）。
> 分析脚本全部在 `%TEMP%\gx9cpf\`，未落进仓库。唯一被工具自身写过的文件是 `build/gx9/rewrite_check.{tsv,json}`（`--check` 的既定输出）。

口径：`v12` = NOVA 源码里的 GX80 V1.2 地址；`v13` = GX80 V1.3 运行时地址（postboot 即其运行时基址 `0x920000`/`0xD20000`）；
`dst` = GX9 V1.5 运行时地址。GX9 program `0x03E80000`，postboot1/2 运行时 `0x047F0000`/`0x04C30000`
（Ghidra 导出 = 运行时 `-0x3BB0000`；GX80 postboot Ghidra = 运行时 `+0x140000`）。

---

## 0. 一页纸

| 区块 | 收尾前 REFUSE | 本轮 high | 本轮 medium | 仍 REFUSE |
|---|---:|---:|---:|---:|
| code | 77 | **10**（8 新 + 2 复述既有 `code_final`） | 1（既有） | **66** |
| postboot | 30 | **1**（既有映射，`GATE_ONLY` 假阳性） | 0 | **29** |
| **合计** | **107** | **11** | **1** | **95** |

* **真正新定的只有一组：`out/gx9_port` 里 `src/g9_night.c` 的 8 个 patch 站点**（`0x2d3670/74/78/84/88/8c` 与两个池字 `0x2d36c4/c8`），
  dst `0x040896b8/bc/c0/cc/d0/d4` + `0x04089714/18`。证据是 **整段 18 条指令逐指令同一** + **4 个 4 字节字逐字节相同** + **27 字节格式串相同**。
* 另外 2 条 high（`0x2b6bee→0x41b455e`、`0x36b1a6→0x425900e`）是**上一轮 `code_final` 已经给过的 L1 缺口**，本轮独立复核成立，
  但 `rewrite_gx9.py` 会在 **level-1**（`addrmap_v12_v13.tsv` 没有这两个 v12）就先拒，**必须由 lead 往 level-1 补两行 `v12→v13` 才能清掉**，光并 `gx9_addrmap_final` 不够。
* postboot 的 1 条 high 是 `0x966d08→0x48e4b20`：映射早就 high，`check_literals` 把 `src/tramp.S` 里 `@` 注释中的字面量算成地址 → **GATE_ONLY，永远清不掉**，不是映射缺口。
* **一句话结论**：任务点名的 5 种手段（池归属 / 字符串+SVC / 数据整表 / postboot 表基+偏移 / 调度器 case 序列）对这 107 条**合计只命中 0 条**；
  真正把这 8 条救回来的是**第 6 种、任务没点名的手段**——"gap 块（Ghidra 未识别代码）的逐指令同一性"。它的命中率 8/30 = 26.7%（gap 地址）/ 8/107 = 7.5%（全部），
  其余 22 个 gap 地址在 GX9 里**连 8 个连续字节都找不到**（块被重写），不是"没试"而是"字节层面已不可对齐"。

---

## 1. 输入快照与覆盖

| 文件 | sha256 / 行数 |
|---|---|
| `out/gx9_port/gx9_addrmap_final.tsv` | `e396f275…d13ba281` 时代快照，917 行（本轮只读） |
| `out/gx80_dec/03_program.bin` | `97958de3…f729472d`，9,437,184 B，base `0x20000` |
| `out/gx9_dec/03_program.bin` | `72f1c906…0b03c65c`，9,895,936 B，base `0x03E80000` |
| `out/ghidra/gx80/functions.json` | 21,216 fn；`out/ghidra/gx9_b3e8/functions.json` 21,971 fn |
| **`out/code_postboot_final.tsv`（输出）** | **`19f034021f1c09d16488a84cca66d34aae3924a582ced7ef30e3a96371bcf997`**，108 行 / 107 数据行 |

本轮 REFUSE 集合 = `rewrite_gx9.py --check` 的 **src/ canonical** 里 `region ∈ {code, postboot}` 且 `decision=refuse` 的去重地址：
code 77（含 2 条 `L1_MISSING`）+ postboot 30 = **107**。逐条与 `--check` 的 per-region 计数对齐（77 / 30）。

---

## 2. 六种手段：逐条命中率

| # | 手段 | 覆盖 | 新增 high | 新增 medium | 结论 |
|---|---|---:|---:|---:|---|
| 1 | literal pool 归属（ldr[pc] 池字 → owner 映射 → 池内相对位置） | 105 个有 v13 的地址，其中 **4 个是 ldr 池字** | 0 | 0 | owner 已映射的只有 1 条，而它被手段 6 升级 |
| 2 | 字符串（中/英 UI 文本）指纹 | **65 个宿主** | 0 | 0 | 0 个函数含 `svc`，仅 1 个函数有可打印串 |
| 2b | 调用序列指纹（有序 bl 目标 = 已映射 twin） | 65 个宿主，12 行有 ≥1 个已映射 callee | 0 | 0 | 4 个宿主能做交集，交集全空或体相似度 0.126/0.268 |
| 3 | 数据段整表 / 逐 (row,field) | 10 条 postboot 数据行 | 0 | 0 | 5 张 pstyle 子表：0 个字面量、0 个 ldr；4 个 cell：访问器无孪生；1 个终止记录：偏移规则被反证 |
| 4 | postboot 自建函数表 + 表基址+偏移 | 30 条 postboot | 0 | 0 | `postboot_deep` 已把 27 条走到 REFUSE，本轮 base+offset 复算 0 命中 |
| 5 | 调度器 case 块"case 内调用序列" | 6 条 | 0 | 0 | 每 case 的非泛用已映射 callee ≤1，有序 run <3 |
| **6** | **gap 块逐指令同一性（本轮新增）** | **30 个 gap 地址** | **8** | 0 | **唯一命中：8/30 = 26.7%** |

### 2.1 手段 1：literal pool 归属 —— 0 新增

做法（与 `reports/code-final.md` §1 一致）：对每个 REFUSE 地址 A，扫全镜像的 `ldr [pc,#imm]`，求落点（`Align(PC,4)+imm`）等于 A 的指令 →
取所属 Ghidra 函数 → 若该 owner 已映射，则在 GX9 twin 的同偏移处重新解码 `ldr`，用 GX9 自己的位移算出 dst。

普查结果（`%TEMP%\gx9cpf\method1_census.py`，105 个有 v13 的地址；分类可重叠）：

| 分类 | 条数 | 说明 |
|---|---:|---|
| 落在某个 Ghidra 函数内 | 65 | 宿主未映射 → 见 §2.2/§4 |
| **是 `ldr[pc]` 的字面量池字** | **4** | `0x20830c`(3 ldr, owner `FUN_0020823c`)、`0x2d3770`(1, owner `FUN_002d36e0`)、`0x3a1b40`(1, owner `FUN_003a142c`)、`0x3c457c`(2, owner `FUN_003c41b0`) |
| 是 `b`/`bl` 的代码目标（含 6 个 dispatcher case、8 个 g9_night 块函数、若干 thunk） | 27 | 见 §2.5 / §2.6 |
| 没有任何已分析代码引用（orphan） | 25 | 其中 22 个 gap 地址见 §2.6 |
| 有"值等于它"的 4 字节字（被指针指向） | 3 | `0xb4ed76`×1、`0xb54a20`×3、`0xb54ec0`×1，全部落在数据区/未分析代码，追不到已映射 consumer |
| 无 v13（`L1_MISSING`） | 2 | 见 §3.1 |

4 个真池字的 owner 映射情况：**3 个 owner 在 `gx9_addrmap_final` / `anchor_map` / `xmatch` 里全是 0 行**；
唯一已映射的是 `0x2d3770`（owner `FUN_002d36e0`，`batch_map` medium 0.897）——而这条本轮被手段 6 用"池块整体同一性"升成 high。
所以**手段 1 单用 = 0 新增**。

（注：本轮最初把 12 个地址标成"池字"，其中 6 个是 `FUN_00233042` 的 `b.w` case 目标、1 个是 `0x2d371c` 的函数指针引用（`bl`），
真正的 `ldr[pc]` 池字只有上表 4 个；TSV 里这 6 个已按 `dispatcher_case_no_anchor` 单列。）

顺带否掉一条更宽的读法：任务描述里"扫全镜像找值等于该地址的 4 字节字"，对 105 个地址只命中 3 个（上表），
而且这 3 个的"引用者"全部落在数据区（`0xce8f68/6c/88`、`0xce9490`）或未分析代码（`0xa233b8`，无 Ghidra 入口、无任何 `ldr` 到达）——
这条路没有桥。

### 2.2 手段 2：字符串 + SVC 指纹 —— 0 新增（覆盖率先天不足）

对 65 个有宿主的 REFUSE 行，逐函数反汇编（capstone Thumb，PC 相对 `ldr` + `adr` 两级解引用）：

| 指纹 | 结果 |
|---|---|
| 含 `svc #imm` 的函数 | **0 / 65**（整份 GX80 program 也只有 81 个函数同时有串或 svc） |
| 引用了可打印串的函数 | **1 / 65**（`0x3181c4`，只解出 4 字节 `"Pana"`，不足以做成唯一指纹） |
| Ghidra `strings` 字段非空的宿主 | **0 / 65**（21,216 个函数里只有 549 个有 strings，这 65 个全在其余部分） |

结论：这批宿主是**没有字符串、没有系统调用**的底层布局/表操作函数，字符串指纹对它们**没有区分力**。
（附带的 GX9 侧统计：GX9 program 21,971 个函数里也只有 88 个有串/svc 指纹。）

### 2.2b 调用序列指纹（有序 bl 目标）—— 0 新增

做法：宿主 H 的每个 `bl C`，若 C 已映射，则要求 GX9 候选 T 在**同一偏移**处也是 `bl twin(C)`；对多个 (偏移, twin) 取交集。

* 65 行里 **53 行（81.5%）的已映射 callee 数为 0**；12 行 ≥1；**6 行 ≥2 个不同偏移**。
* 6 个 ≥2 的宿主交集：`0x2086e2` 唯一候选 `0x418e548`（体 token 比 **0.126**，否）、`0x36bcfc`/`0x3a142c`/`0x9724be` **交集为空**。
* 单 pair 的两个宿主：`0x2e6d5e→0x40d704c`（0.268，否）、`0x284a3a`（2 个候选，无法唯一）。
* 对照 `reports/code-final.md` §6.1：这不是新陷阱，**"bl 目标=孪生"本来就不是无条件成立**，本轮 4 个交集里 3 个空、1 个假阳性，复现了同一结论。

### 2.3 手段 3：数据段整表 —— 0 新增（其中 5 条明确"无等价对象"）

10 条 postboot 数据行分三类，逐类给结论：

**(a) 5 张 pstyle 子表基址**（`pstyle.c:290-292` 的 `TAB2/TAB3` 身份键）：`0xb4ed40`(TAB3[0])、`0xb4ed76`(TAB2[1])、`0xb4f85c`(TAB3[1])、`0xb54a20`(TAB2[6])、`0xb54ec0`(TAB2[1])。

| 检查 | 结果 |
|---|---|
| 有代码字面量等于表基 | **0 / 5** |
| 有 `ldr[pc]` 落点是表基 | **0 / 5** |
| 只能作为"共享 base + 偏移"到达 | **5 / 5**：`0xb4e9f8+0x348`、`0xb4f4d2+0x38a`、`0xb54614+0x40c`、`0xb54bdc+0x2e4`；这些偏移都不是任何 consumer 的操作数 |
| GX9 有同族表 | 有：`0x4a90d68 / 0x4a90da4 / 0x4a90de0`（stride `0x3c`） |
| 能否 1:1 对齐 | **不能**：GX80 是 8 行 + `ffff/0` 终止（stride `0x24`），GX9 是 **9 行**（多一行 idx `0x10`）；更致命的是 UI 串 id 平移**不是常数**——同一族里 GX80 `0x335..0x33b` → GX9 `0x2e0..0x2e6`，而另外两张表的 id 变成 `0xcce/0xcd2/0x1c40` |

本来最稳的桥是"consumer 传给 LK2/LK3 的表地址"：GX80 postboot1 里 118 个 `bl 0xa2ff2c/0xa324d8` 站点，
反解出 98 个表参数（72 个不同表地址），`0xb5363a` 与 `0xb506fe` 都在这张表里、且 GX9 侧对应 `0x4a90d68`/`0x4a8d946` 各出现 1/2 次（与 `postboot_deep` 的 high 一致）。
**但这 5 个目标一个都不在这 98 个里**（就是上表"0 个字面量"），剩下 20 个未解出的站点也没有一个能解到这 5 个地址。
因此对这 5 条按任务的第 3 条规则写明：**GX9 里"有同族表、但没有可证明的等价对象"**，REFUSE。

**(b) 4 个 engine-mode 表 cell**（`0x1037af4/af8/c44/c48`）：表由访问器 `0xd4be3c`（46 B）从 `0x1037a3c` 载入；
访问器在 GX9 的最好整函数 token 只有 **0.364 / margin 0.000**，无孪生 → 表基不可定，cell 偏移也就不可定。

**(c) 1 个表终止记录**（`0xb260d8`）：GX80 表 `0xb24218` 328 条 × 24 B，终止符在第 328 条；GX9 表 `0x4a23e08` 的终止符出现在第 **163** 条（`0x4a24d50`），
按 328 条外推的 `0x4a23e08+0x1ec0=0x4a25cc8` 处值是 `0x3e` 不是 `0x6e` → **表长不同，偏移规则被反证**。

### 2.4 手段 4：postboot 自建函数表 + 表基址/偏移 —— 0 新增

`out/postboot_deep.tsv` 已覆盖 43 条，其中本轮 30 条 postboot 里有 **27 条**在那里就是 REFUSE 并带实测分数
（如 `0xa5b9f6` 906 B 巨函数 best token 0.385、`0xed9188` 10 insn best 0.421、`0xa58706` best 0.446）。
本轮在其上补做两件事，都不改变结论：

1. **表基+偏移**：对 `0xb4ed40/76/f85c/54a20/54ec0` 逐个找"能算出该地址的 `(base 字面量, 立即数)`"——
   对全 postboot1 做了一次 `ldr[pc]`+`add(s)` 的抽象解释扫描，**0 命中**（没有任何函数把 5 个地址算出来）。
2. **指针字**：`0xb4ed76` 唯一的 4 字节指针字在 `0xa233b8`，那里是**未分析代码**（无 Ghidra 入口、无 `ldr` 到达）；`0xb54a20/0xb54ec0` 的字在 `0xce8f68..0xce9490`，是 RAM 布局描述符，不是代码操作数。

### 2.5 手段 5：调度器 case 块"case 内调用序列" —— 0 新增

6 条 REFUSE case（`0x230d50 / 0x230f5e / 0x2314c4 / 0x2316e0 / 0x232368 / 0x232a52`，都是 `FUN_00233042` 的 tbb `b.w` 目标）：

| case | bl 数 | 已映射 | 去重后非泛用 twin | 结论 |
|---|---:|---:|---:|---|
| `0x230d50` | 27 | 5 | 0（`0x2b254c`/`0x21534c` 全镜像泛用） | 几十个等价窗口 |
| `0x230f5e` | 59 | 5 | 1（`0x292d5e` 只有 1 个 GX9 调用点 `0x426dd3e`） | 单点不够 |
| `0x2314c4` | 8 | 3 | 0（三个都是本区主导 motif） | LCS 3 不是证据 |
| `0x2316e0` | 5 | 2 | 0（都是 `0x21534c`） | 无有序 run |
| `0x232368` | 29 | 5 | 4，但 GX9 落点散在 `0x426ee28/0x426f1ae/0x426f23e/0x426f9c2`（跨 `0xB9A`，中间有洞） | 无连续 run ≥3 |
| `0x232a52` | 3 | 1 | 1（`0x426f738`） | 1 点远低于 ≥3 门限 |

本轮按"case 内调用序列"重试只是把 `dispatcher_map.tsv` 的结论复算了一遍，**结论不变**；
`0x23208c`（case）仍保留 medium `0x426eb4a`（三条通道收敛，但 tbb 条目 78 vs 59，不升 high）。

### 2.6 手段 6（本轮新增，唯一命中）：gap 块逐指令同一性 —— 8/30

**动机**：24 条"不在函数内"里，很多不是池字也不是数据，而是 **Ghidra 没识别出来的代码块**（gap）。
它们没有"函数入口"，所以既有通道（anchor/xmatch/表）永远看不到；但如果两个固件里这段代码**没被改**，就可以用"逐指令同一性"直接对齐。

**判据（三条独立证据，取其二才给 high）**：
1. **块级**：从 gap 地址回退到最近的 `push` 序言，线性反汇编 18 条指令；GX9 候选块必须**逐条同长度、同控制流**（分支目标按 reloc 处理），
   只有"结构体位移""PC 相对池偏移"可以不同；
2. **字面**：候选地址上的 4 字节字必须与 GX80 同址字**逐字节相同**（patch 站点表本身给了 expected word）；
3. **邻接**：块内的格式串/池字必须同址同值（或同角色）。

**命中（8 条，全部来自 `src/g9_night.c:41-47` 的 patch 表）**：

| v12 | v13 | dst | 证据 |
|---|---|---|---|
| `0x002d3670` | `0x002d371c` | **`0x040896b8`** | 18 条指令块 `0x2d371c..0x2d3748` == `0x40896b8..0x40896e4`：**指令长度 18/18 一致、控制流一致**，44 字节里只有 6 个字节不同——3 个是 `ldr [pc]` 的池偏移（reloc 项，必然不同），3 个是结构体位移（`ldr r3,[r5]→[r5,#4]`、`add.w r2,r5,#8→#0xc`、`str r0,[r5]→[r5,#4]`）。块后 34 字节格式串 `"avio_lcdevf_venus_MTX(lcdevf:%d)\r\n"` 两侧**逐字节相同**（GX80 块后 +0x30、GX9 块后 +0x38，因为 GX9 在 `pop` 之后多插了 8 字节 `0b49 0860 7047 7047`） |
| `0x002d3674` | `0x002d3720` | **`0x040896bc`** | 同一块；`movs r1,#0; ldr r3,[r5]` ↔ `movs r1,#0; ldr r3,[r5,#4]`（仅位移字节 `2b`→`6b`） |
| `0x002d3678` | `0x002d3724` | **`0x040896c0`** | 同一块；4 字节字**逐字节相同** `0xd00f2b02`（`cmp r3,#2; beq`） |
| `0x002d3684` | `0x002d3730` | **`0x040896cc`** | 同一块；4 字节字**逐字节相同** `0xeb023480`（`adds r4,#0x80; add.w r6,r2,r1,lsl #3`） |
| `0x002d3688` | `0x002d3734` | **`0x040896d0`** | 同一块；4 字节字**逐字节相同** `0xf85606c1`（站点是 4 B 指令内的第 2 字节，布局未变） |
| `0x002d368c` | `0x002d3738` | **`0x040896d4`** | 同一块；4 字节字**逐字节相同** `0xc0406023` |
| `0x002d36c4` | `0x002d3770` | **`0x04089714`** | 同一单元的池字：twin `0x2d36e0→0x408967c` 在 `0x408968a` 解出 `ldr r1,[pc,#0x88]` → `0x4089714`；值 `0x05ec3e34` 是 RAM 指针（GX80 同角色 `0x01d75f3c`） |
| `0x002d36c8` | `0x002d3774` | **`0x04089718`** | 相邻池字；值 `0x7c05646c` 与 GX80 **逐字节相同** |

逐指令对照（节选，完整 18 条）：

```
GX80 0x2d371c  70b5 push {r4,r5,r6,lr}      | GX9 0x40896b8  70b5 push {r4,r5,r6,lr}
GX80 0x2d3720  0021 movs r1,#0              | GX9 0x40896bc  0021 movs r1,#0
GX80 0x2d3722  2b68 ldr r3,[r5]             | GX9 0x40896be  6b68 ldr r3,[r5,#4]
GX80 0x2d3724  022b cmp r3,#2               | GX9 0x40896c0  022b cmp r3,#2
GX80 0x2d3726  0fd0 beq #0x2d3748           | GX9 0x40896c2  0fd0 beq #0x40896e4
...
GX80 0x2d3732  02ebc106 add.w r6,r2,r1,lsl#3| GX9 0x40896ce  02ebc106 add.w r6,r2,r1,lsl#3
GX80 0x2d3736  56f82360 ldr.w r6,[r6,r3,lsl#2]| GX9 0x40896d2 56f82360 ldr.w r6,[r6,r3,lsl#2]
GX80 0x2d373a  40c0 stm r0!,{r6}            | GX9 0x40896d6  40c0 stm r0!,{r6}
GX80 0x2d3742  f6d9 bls #0x2d3732           | GX9 0x40896de  f6d9 bls #0x40896ce
GX80 0x2d3748  70bd pop {r4,r5,r6,pc}       | GX9 0x40896e4  70bd pop {r4,r5,r6,pc}
```

**为什么另外 22 个 gap 地址不行**（定量）：对 30 个 gap 地址各取 8/12/16 字节窗口在 GX9 全镜像做**精确**匹配：

| 结果 | 条数 |
|---|---:|
| 16 B 唯一命中 | 2（`0x2d3730`、`0x2d3734`，即上表） |
| 12 B 唯一命中 | 1（`0x2d3738`） |
| **连 8 B 都 0 命中** | **27 / 30** |

也就是说这 27 个地址（**包括本轮没救回的 22 个 gap 地址，全部 0 命中**）所在的代码块在 GX9 里
**连 8 个连续字节都对不上**——块被重写（不是重定位），"逐指令同一性"对它们没有起点。
上表 8 条里也有 5 条局部 8 B 不命中，是靠**整块 18 条指令**（而不是局部字节）定案的。

---

## 3. 本轮新定 10 条（逐条证据）

### 3.1 两条 L1 缺口（复述并独立复核 `code_final`）

| v12 | v13（派生） | dst | 证据 |
|---|---|---|---|
| `0x002b6bee` | `0x002b6c9a`（+0xac） | **`0x041b455e`** | `symbol_map: vfmt_change` high（name-keyed）+ 本轮独立体比对：GX80 `0x2b6c9a..0x2b6ce6`（76 B / 28 insn）== GX9 `0x41b455e..0x41b45aa`（76 B / 28 insn），token 0.821，差异只有 `ldr [r0,#0x1c]→#0x24`、`subs #0x48→adds #0x38` 与 4 个 BL 目标；下一个函数 `0x2b6ce6→0x41b45aa` 精确贴合（0 字节间隙） |
| `0x0036b1a6` | `0x0036b286`（+0xe0） | **`0x0425900e`** | `symbol_map: hdmi_request` high + 独立体比对：70 B / 33 insn 对 33 insn，token 0.788，结构体偏移整体 +0xc、`ldr [r0,#8]→[r0,#4]`，state=5 / clear / 尾 `b.w` 角色一致 |

**重要**：这两条 `v12` 不在 `repo/developer/tools/port13/addrmap_v12_v13.tsv`，`rewrite_gx9.resolve()` 在 **level-1 就 `L1_MISSING` 返回**，
所以**只并 `gx9_addrmap_final` 不会让 `--check` 通过**；lead 需要在 level-1 补 `0x2b6bee→0x2b6c9a`、`0x36b1a6→0x36b286` 两行（或让 rewrite 在 L1 缺失时回落到 final 表的 v12 列）。

### 3.2 八条 patch 站点（真正的本轮新增）

见 §2.6 的表；8 条全部 `high`。注意这 8 条在 NOVA 源码里是 `{addr, expected_word}` 形式的 **patch 站点**，
`expected_word` 里 4 条在 GX9 同址逐字节相同、2 条因结构体位移差 1 字节、2 条是池字——**expected_word 本身要按 GX9 重新取**（`enc` 类，`extract_addrs` 本来就不翻译），
但**地址**已经定死。

### 3.3 medium 1 条（不升级）

`0x0023200c`（v13 `0x23208c`）→ `0x0426eb4a` medium：既有 dispatcher 三通道收敛（组件内 xmatch-exact 锚点 + 11 KB 滑窗 + 44 元素保序 LCS），
但 tbb 条目 78 vs 59，按严格口径不升 high。

---

## 4. 剩下 95 条为什么救不了（定量）

| 类型 | 条数 | 为什么没有第二条证据 |
|---|---:|---|
| `host_unmapped`（code 44 + postboot 16 + 3 特例） | **63** | 见下面的"三张零表" |
| `code_not_in_function` | **10** | 5 条是未分析块 `0x215fb0..0x216058`、3 条是 `0x33c91a/0x33dd88/0x3413e2`、其余 2 条无 gap 块孪生；全部在 GX9 **8 B 都不匹配** |
| `dispatcher_case_no_anchor` | 6 | 每 case 的非泛用已映射 callee ≤1，有序 run <3（§2.5） |
| `literal_pool_no_mapped_owner` | 5 | 池值是 `MENU_LIST_ORIG=0x01d22594`（RAM 地址）；GX9 的 MENU_LIST 基址是**运行时 RAM 值**（`reports/ram-live-state.md` §194 已找到活表但"谁持有基址指针"未定）→ 静态镜像里没有桥 |
| `data_table_subtable_no_anchor` | 5 | §2.3(a)：0 字面量、0 ldr、偏移不是操作数；GX9 同族表 9 行 vs 8 行、stride `0x3c` vs `0x24`、UI id 平移非常数 |
| `data_cell_no_accessor` | 4 | §2.3(b)：访问器 `0xd4be3c` 无孪生（0.364） |
| `data_table_offset_unproven` | 1 | §2.3(c)：表长 163 vs 328，偏移规则被反证 |
| `ambiguous_duplicate_medium` | 1 | `0x3b7524` 与 `0x3b533c` 抢同一个 dst `0x42de734`，而该地址的 20 条指令体只匹配 `0x3b533c`（20 insn）不匹配 `0x3b7524`（27 insn） |

### 4.1 63 条 host_unmapped 的"三张零表"

对这 65 个有宿主的 REFUSE 行（51 个不同宿主）逐项统计（`method1_census.py` / `callseq.py` / `caller_votes.py`）：

| 检查 | 结果 |
|---|---|
| 宿主在 `gx9_addrmap_final` 的行数 | **0** |
| 宿主在 `anchor_map` / `xmatch_gx80_gx9` / 其它 16 张表的行数 | **0**（本轮把 `out/*.tsv` 里所有带 `(v12|v13, gx9, class)` 的表都交叉查了一遍，含 `anchor_map` 642 行、`postboot_deep`、`gx9_addrmap_union`；只有 3 条有 medium，就是 §3.3 与 §2.3 提到的那几条） |
| **已映射 caller 数 = 0 的行** | **58 / 65（89.2%）** |
| 已映射 caller 数 ≥1 的**不同宿主** | **4**（`0xf9696`、`0x3181c4`、`0x364940`、`0x9724be`） |
| **已映射 callee 数 = 0 的行** | **53 / 65（81.5%）** |
| 已映射 callee 数 ≥2 个偏移的宿主 | 4（交集 1 个假阳性 + 3 个空，§2.2b） |
| 含 `svc` | **0 / 65** |
| 含可打印串 | **1 / 65**（且只有 4 字节） |
| 前后邻函数布局算术（prev/next 已映射，按等偏移外推） | 65 行里 **只有 1 行**的预测落在真正的 GX9 函数入口（就是已映射的 `0x966d08`）；其余 16 行有预测，全部落在某个 GX9 函数**内部**——GX9 把函数重排/重新打包了，等偏移外推不成立 |

**四个有 caller 的宿主，逐个被打掉**：

| 宿主 | 调用者投票 | 候选 dst | 体相似度 | 判决 |
|---|---:|---|---:|---|
| `0xf9696`（610 B） | 1 | `0x402f57c` | 0.355（`code-final` §6.1 已拒） | 拒 |
| `0x3181c4`（48 B） | 1 | `0x4225f68` | **0.457**（19 vs 16 insn；首条 `push` 与 `ldr` 顺序就不同） | 拒 |
| `0x364940`（166 B） | 1 | `0x41b016a` | **0.000**（候选只有 14 B） | 拒 |
| `0x9724be`（574 B） | **2（同票）** | `0x47f32a0` | **0.760**（函数级成立） | 函数级成立，但 6 个站点里 3 个落在 **replace 块**（`0x972546..0x97254c` → `0x47f332c..`），**站点级无指令证据**，按铁律只能 REFUSE（TSV 里写明了 positions 候选 `0x47f332c/0x47f3434/0x47f3480`，供拿 RAM dump 时复核） |

结论：这 63 条卡在同一条死循环——**宿主没有已映射的调用者/被调用者/字符串/svc，而 GX9 又把函数体重写了**，
所以"入口 + 同偏移"这条路在 GX9 上根本没有第二个独立通道。要破，只有三种外部输入：
(a) GX9 运行时 RAM dump 里的函数指针表；(b) 反编译语义（需要 Ghidra 把这两千多个 warning 函数修出来）；(c) 官方符号。

---

## 5. 反例与负结果（下一轮别再踩）

1. **"bl 目标 = 孪生"不是无条件成立**：4 个能做多 pair 交集的宿主里，3 个交集为空、1 个唯一候选体相似度 0.126。
   单 pair 的两个唯一候选（`0x40d704c` 0.268）同样假阳性。→ 调用序列只能**生成候选**，不能单独定案。
2. **等偏移布局算术在 GX9 上失效**：65 行只有 1 行的预测落在函数入口，其余全落在函数体内（GX9 重排/重打包）。
3. **`0x9724be` 一族**：函数级 0.760 有两条调用者同票，仍然不能把站点定下来，因为 GX9 在该函数里做了 opcode 替换、偏移 +4/+8 漂移；
   `0x972546/0x97264e/0x97269a` 的 positions 候选（`0x47f332c/0x47f3434/0x47f3480`）**只能当复核线索，不能写进映射**。
4. **`0xb260d8` 的表长反证**：GX9 表 163 条 vs GX80 328 条，任何"父表映射 + 等偏移"的外推都会错。
5. **`0x3b7524` 与 `0x3b533c` 抢同一 dst**：一个 dst 不能同时是两个不同函数的孪生（20 insn vs 27 insn），保持 REFUSE。
6. **"扫描值等于地址的 4 字节字"对 code 地址几乎无效**：105 个地址只命中 3 个，且全在数据区/未分析代码。

---

## 6. 复算方式（脚本在 `%TEMP%\gx9cpf\`，未入库）

| 脚本 | 作用 |
|---|---|
| `dump_refuse.py` | 复用 `rewrite_gx9` 的 `Maps/inventory/canonical_src_sites`，导出当日 107 条 REFUSE（code 77 + postboot 30），与 `--check` per-region 计数逐一对齐 |
| `method1_census.py` | 手段 1 普查：`ldr[pc]` 落点普查 / "值等于地址"的字普查 / 宿主归属 |
| `fingerprints.py`、`host_fp.py` | 手段 2：GX80/GX9 全函数 string+svc 指纹，65 个宿主逐个体检 |
| `callseq.py`、`bl_intersect.py` | 手段 2b：有序 bl 目标交集；`side.py` 做两函数逐指令 diff（`difflib` token 比） |
| `lk_args.py` | 手段 3：118 个 `bl 0xa2ff2c/0xa324d8` 站点的表参数反解（98 个解出、72 个不同表） |
| `table_sites.py` | 手段 4：全 postboot1 的 `ldr[pc]+add(s)` 抽象解释，找能算出 10 个数据地址的站点（0 命中） |
| `layout.py`、`caller_votes.py` | 布局算术 / 调用者投票 |
| `gap_match*.py`、`str_gap.py`、`verify_block.py` | 手段 6：gap 块定位、逐指令同一性、字符串锚点、8 条 patch 站点的逐条复核 |
| `gen_tsv.py` | 生成 `out/code_postboot_final.tsv` |

关键复算点（一条命令可重放）：`verify_block.py` 会打印 18 条指令的两侧对照、8 个站点的 4 字节字比对、格式串位置与池字值。

---

## 附 A. `out/code_postboot_final.tsv` 读法

* 108 行（表头 + 107 数据行）= 当日 `--check` 的全部 code/postboot REFUSE，**不重复**已经可翻的 92 + 24 条。
* `class=high` → 两条独立证据、可过写入门禁（但 §3.1 那 2 条还需 level-1 补行）；`class=medium` → 单通道候选，门禁仍不收；`class=REFUSE` → `dst` 为空，`evidence` 开头是类型。
* `region` 用 `--check` 的口径（`code` / `postboot`），不是 `addrmap` 的细 region（`program_code` / `postboot1` / `postboot2`）。
* 两条 L1 的 `v13` 是派生值（`0x2b6c9a` / `0x36b286`），`v12` 保持源码原值；其余 `v13` 与 `--check` 一致。

## 附 B. 本轮没有做的事（显式说明）

* **ram 382 条一个字没碰**（任务明示）。
* **没有改** `out/gx9_port/gx9_addrmap_final.tsv`、`repo/developer/tools/port13/addrmap_v12_v13.tsv`、`build/gx9/tree*`。
* 没有把 medium 当 high 用、没有为了凑数把"位置候选"写成 dst；`0x9724be` 一族的 3 个位置候选只写在 evidence 里当复核线索。
* 没有引入任何新依赖：capstone + 标准库（`difflib`/`struct`/`bisect`），与既有分析脚本一致。
