# NOVA-GX9 · code/postboot 最后一批地址（anchor 种子复检）

> 2026-12-06 · 角色：code/postboot 收尾（code-final）
> 只读输入：`out/code_resume.tsv`（2026-12-06 07:47 版，REFUSE 161，其中 code 94 + postboot 38）、`out/anchor_map.tsv`（642 行，294 high / 348 medium；sha256 `794388c7…`）、`out/gx9_port/gx9_addrmap_final.tsv`（917 行）、`out/{symbol_map,hook_sites,batch_map,semantic_map,code_tail,tablehandlers_map,tails_map,postboot_map,postboot_map_ghidra,postboot_deep}.tsv`、`out/ghidra/{gx80,gx9_b3e8}/{functions.json,edges.tsv}`、`out/ghidra_pb/{gx80,gx9}_pb{1,2}/functions.json`、`out/ghidra_pb/xmatch_pb{1,2}.tsv`、`out/ghidra/xmatch_gx80_gx9.tsv`、`out/gx80_dec/*`、`out/gx9_dec/*`。
> **只写出**：`out/code_final.tsv`（132 行 = code 94 + postboot 38）与本文；其它工程文件未改。分析脚本全部在 `%TEMP%\gx9cf\`，未落进仓库。
> 口径：`v12` = NOVA 源码里的 GX80 V1.2 地址；`v13` = GX80 V1.3 运行时地址；`dst` = GX9 V1.5 运行时地址。GX9 program 基址 `0x03E80000`；postboot1/2 运行时 `0x047F0000`/`0x04C30000`（Ghidra 导出 = 运行时 `-0x3BB0000`；GX80 postboot Ghidra = 运行时 `+0x140000`）。

---

## 0. 一页纸

| 区块 | 收尾前 REFUSE | 本轮 high（新） | 本轮 medium（新 / 复述既有） | 仍 REFUSE | 仍不能过写入门禁 |
|---|---:|---:|---:|---:|---:|
| code | 94 | **3** | 1 / 16 | **74** | 91（74 REFUSE + 17 medium） |
| postboot | 38 | **0**（既有 high 1 条是门禁假阳性） | 0 / 8 | **29** | 37（29 REFUSE + 8 medium） |
| **合计** | **132** | **3** | **1 / 24** | **103** | **128** |

* **净新增地址**（`gx9_addrmap_final.tsv` 里没有的 dst）：**4 条，全部在 code** —— `0x2b6bee→0x41b455e`（high）、`0x36b1a6→0x425900e`（high）、`0x2b6f10→0x41b47ec`（high）、`0x2d3770→0x4089714`（medium）。
* **anchor_map 的实际覆盖**：642 个新锚点里，只有 **1 个**落在 code 的 45 个宿主上（`0x294618`），postboot 的 13 个宿主上 **0 个**。这是本轮结果小的唯一原因，下面第 2 节给出定量否定证据。
* **一句话结论**：调用者投票得到的 642 个锚点本身可靠（留出验证 270/270），但它们覆盖的函数与这 132 条站点所在的宿主几乎不相交；本轮靠"锚点宿主 + 同偏移"复核 1 条既有 medium（不升级），靠"池所属函数映射 + 池内偏移"新定 1 条 high + 1 条 medium，靠项目既有 high 通道（`symbol_map`）拿回 2 条 L1；其余 103 条仍是"改到任何通道都没有候选"的函数 / 字面量池 / 数据表，给不出第二条证据，按铁律 REFUSE。

---

## 1. 判据（与 code-resume 一致，不放松）

* **反汇编**：capstone 5.0.7，Thumb；`sig(insn)` = mnemonic + 寄存器名 + 非地址立即数 + 内存基址/偏移；分支目标与 `ldr [pc,#imm]` 的落点按 **reloc** 处理（GX9 必然不同）。
* **同偏移**：从宿主入口（锚点）开始，逐指令比对到站点偏移；每条指令的**长度与 sig 完全一致**才继续。允许 `bl` 的 `+2`（同一 4 B 指令的高半字）与寄存器改名（要求存在一致的寄存器双射），但只在证据里注明。
* **两条证据才给 high**：① 宿主已被接受通道映射（anchor_map high / final high / xmatch exact …）；② 站点偏移处的指令形态与被引用目标都一致。宿主只有 medium 时，派生地址最高 medium；站点本身就是 medium 锚点时不升级。
* **literal pool 规则**：池字的"所属函数"= 含 `ldr [pc,#imm]` 的函数；`dst = twin(owner) + 指令偏移`。落地时**不照抄 GX80 的位移**：在 GX9 twin 的同偏移处重新解码 `ldr`，用 GX9 自己的位移算落点，再核对"同一条池字被多少函数引用"（GX80/GX9 引用数应同量级）。
* **数据规则**：按 `data_map.tsv` / `table_map.tsv` / `code_resume.tsv` 的整表逻辑（行/字段、表长、终止记录）；整表逻辑对不上就 REFUSE 并写类型。

复核用的地址换算：GX80 program `0x20000`、GX9 program `0x3E80000`；GX80 pb1/pb2 运行时 `0x920000`/`0xD20000`；GX9 pb1/pb2 运行时 `0x47F0000`/`0x4C30000`。

---

## 2. anchor_map 对这 132 条的实际覆盖（否定证据）

### 2.1 宿主命中率

| 区块 | 有宿主的 REFUSE 行 | 不同宿主 | 宿主未映射 | anchor_map 命中宿主 | 命中率 |
|---|---:|---:|---:|---:|---:|
| code | 50 | 45 | 40 | **1**（`0x294618`） | 2.0 % 行 / 2.5 % 不同宿主 |
| postboot | 22 | 13 | 12 | **0** | 0 % |

* 站点自身直接落在 anchor_map 里的也只有 **1 条**（`0x294618`，即上表那一条）。
* 40 个未映射的 code 宿主在 `xmatch_gx80_gx9.tsv` 里 **0 行**（任何 class 都没有）；12 个未映射的 postboot 宿主在 `xmatch_pb1/2.tsv` 里也 **0 行**。也就是说，它们不是"候选太多挑不出"，而是**连候选都没有**（函数体改到哈希全灭）。
* 642 个 anchor 的 program 部分是 202 个函数入口；把这 202 个入口与 45 个 code 宿主逐一比对，只有 `0x294618` 重合。postboot 的 440 个入口与 13 个 pb 宿主逐一比对，0 重合。

### 2.2 为什么必然如此

`anchor_map` 的接受门槛是"≥3 个**已映射**调用者 + 调用者集合两侧相等"。这 132 条站点所在的宿主恰恰是"已映射调用者密度≈0"的区域：anchor-propagate 已统计过，94 条 code REFUSE 的 56 个宿主共 305 条调用边里只有 **20 条（6.6 %）**来自已映射函数，283 条来自连 xmatch 都匹配不上的改动函数，另有 9 个宿主入度为 0。没有第一跳，投票就没有起点；642 个锚点再可靠，也不会落到这些宿主上。

### 2.3 本轮实际试过的、比"只查入口"更强的三条路

1. **入口命中**：`anchor_map` v13 == 宿主入口（上表）——1 条。
2. **锚点在宿主内部**：若 anchor_map 有落在宿主区间 `[start,end)` 的入口（Ghidra 入口错位的情况）——0 条（除 `0x294618` 自身）。
3. **调用者 BL 反推宿主**：对 40 个未映射 code 宿主，用已映射调用者的 `bl 宿主` 指令，到 GX9 twin 的同偏移处解码 `bl` 目标。只有 3 个宿主能反推出目标（`0xf9696→0x402f57c`、`0x2809b2→0x41ae81c`、`0x36bcfc→0x40160be`），但**目标函数体/站点偏移对不上**（见 §6.1），全部拒绝——这条路不能单独当第二条证据。

---

## 3. 本轮新定 4 条（逐条证据）

### 3.1 两条 L1_MISSING：v1.2 不在 addrmap，用既有 high 通道 + 指令对照定案

这两条的 `v12` 不在 `addrmap_v12_v13.tsv`，code-resume 用邻段 delta 只解到 v1.3，没找到 GX9 孪生。本轮在 `out/symbol_map.tsv` 里找到**已接受 high** 的对应行，并用自己的反汇编逐指令复核通过，故给 high；`v13` 也一并补上（表里记为派生值）。

| v12 | v13（派生） | dst | 依据 |
|---|---|---|---|
| `0x002b6bee` | `0x002b6c9a`（+0xac） | **`0x041b455e`** | `symbol_map: vfmt_change high`；76 B = 76 B，34 insn 对 34 insn；逐指令只有 `ldr r3,[r0,#0x1c]→[r0,#0x24]`、`subs r0,#0x48→adds r0,#0x38` 和 4 个 BL 目标不同；**紧邻的下一个函数** `0x2b6ce6→0x41b45aa` 是 xmatch exact（0 字节间隙，`0x41b455e+0x4c=0x41b45aa`） |
| `0x0036b1a6` | `0x0036b286`（+0xe0） | **`0x0425900e`** | `symbol_map: hdmi_request high`；70 B = 70 B，33 insn 对 33 insn；结构体偏移整体 +0xc（`0x30→0x3c`）、`ldr [r0,#8]→[r0,#4]`，`state=5`/clear/尾部 `b.w` 的角色一致；后一个函数 `0x36b2cc` 与 `0x4259054` 的 `push/movs r4,#0/bl/cbz` 解码形态一致 |

指令样例（第一条，节选）：

```
GX80 0x2b6c9a:  push {r4,r5,lr}; mov r4,r0; mov r5,r1; sub sp,#0x14; ldr r3,[r0,#0x1c]; ...
                bl #0x2027d2;    ldr r2,[pc]; mov r1,r5; mov r0,r4; bl #0x2b6c36; ...
GX9  0x41b455e: push {r4,r5,lr}; mov r4,r0; mov r5,r1; sub sp,#0x14; ldr r3,[r0,#0x24]; ...
                bl #0x40808ae;   ldr r2,[pc]; mov r1,r5; mov r0,r4; bl #0x41b44da; ...
```

### 3.2 literal pool：1 条 high + 1 条 medium

`out/code_resume.tsv` 的 31 条"不在任何函数内"里，7 条是字面量池字（word 是 RAM 指针，且被 `ldr [pc]` 引用），24 条是未分析代码块。7 条池字里只有 2 条的**池所属函数已被映射**，按"owner 映射 + 池内偏移"落地：

| v13（池字） | 池值（GX80） | dst | class | 依据 |
|---|---|---|---:|---|
| `0x002b6f10` | `0x01d766c4` | **`0x041b47ec`** | **high** | 18 个 `ldr` 引用。引用者 `FUN_002b6d28` 是 anchor_map **high**（off `0xc`）：twin `0x41b45ec` 同偏移处 `ldr r1,[pc,#0x1d8]→[pc,#0x1f0]`，后 2 条指令一致，按 GX9 位移算出 `0x41b47ec`；第二个引用者 `FUN_002b6d48`（final medium，off 0）算出**同一个** `0x41b47ec`。GX9 池字 `0x41b47ec` 值 `0x05ec45dc`（同角色 RAM 指针），被 **16** 个 `ldr` 引用（GX80 18 个，同量级） |
| `0x002d3770` | `0x01d75f3c` | **`0x04089714`** | medium | 1 个 `ldr` 引用 `FUN_002d36e0`（final **medium**，off `0xe`）：twin `0x408967c` 同偏移 `ldr r1,[pc,#0x80]→[pc,#0x88]`，算出 `0x4089714`（值 `0x05ec3e34`，同一 RAM 区）；GX9 引用数 2 vs GX80 1。owner 只有 medium → 最高 medium |

### 3.3 为什么只有 2 条池字能落地

其余 5 条池字（`0x20830c`、`0x3871c4`、`0x389158`、`0x3a1b40`、`0x3c457c`）都存 `0x01d22594`（`MENU_LIST_ORIG`，NOVA `native.c:140`）。它们的引用者分别是 `FUN_0020823c`、`FUN_003a142c`、`FUN_003c41b0` 等——**全部未映射**：`FUN_0020823c` 3 条 `ldr`、`FUN_003a142c` 1 条、`FUN_003c41b0` 2 条，anchor_map / xmatch / 各表都没有它们的入口。池字的 GX9 对应值取决于 GX9 运行时的 MENU_LIST 指针（RAM 地址），静态镜像里没有这个桥；按铁律只能 REFUSE（类型 `literal_pool_no_mapped_owner`）。

---

## 4. medium 25 条：有单通道候选，但过不了写入门禁

门禁只收 `high`，这 25 条**不计入"已定"**，但比 REFUSE 多一个可复核的候选；逐条证据在 TSV 里。

| 组 | 条数 | 例子 | 为什么不是 high |
|---|---:|---|---|
| code 站点自身是既有 medium 锚点 | 12 | `0xbe56e→0x4011da6`、`0x12668c→0x40ac660`、`0x1651d2→0x41b5c12` | 只有 final / hook_sites 一个弱通道；`0x1651d2` 的 BL 目标 `key_scan` 虽是 high，但站点函数 `FUN_001651b2` 本身仍只有 medium；`0x12668c` 的宿主 `FUN_001263d2` 未映射，只有站点这一条 medium；`0x2b6d48` 的 getter 加 `+0x74` 对上了，但仍只有 final medium |
| code 宿主入口是既有 medium 锚点 | 4 | `0x1308fc→0x4001128`、`0x294618→0x41868b8`、`0x2fb912→0x40fde44`、`0x3b533c→0x42de734` | 地址形态能对上（`0x294618` 的 7 步标志读取、`0x2fb912` 的 +0x18/+0x1c 双 store、`0x3b533c` 的块首 `movs id/push/bl/strh/mov r1,r0` 都逐条对上了），但**宿主映射本身只有 medium**，没有第二条独立通道 |
| code 新池字 | 1 | `0x2d3770→0x4089714` | owner `FUN_002d36e0` 只有 medium |
| postboot 站点 medium | 4 | `0x93d5c4→0x486d47c`、`0x9721dc→0x47f2e4a`、`0x9721f0→0x47f2e5e`、`0x972532→0x47f3318` | postboot-ghidra / postbootdeep 单通道 |
| postboot 块入口 medium | 1 | `0xa3c380→0x490d44a` | 17 条指令体一致（`movw/cmp/bls/ldr/ldrb/ldr.w/cmp/blo/ldr/adds/ldr.w/subs/ldr/add/bx`，常数不同），但 0x490d44a 被 Ghidra 并进 `0x490d352`，没有独立的函数级锚点 |
| postboot 数据表 medium | 3 | `0xb24218→0x4a23e08`、`0xb5363a→0x4a90d68`、`0xb53682→0x4a90da4` | postbootdeep 单通道；`0xb24218` 还有表长警告（见 §6.2） |

**明确保留的两条反例纪律**：

* `0x3b533c` 与 `0x3b7524` 在 final 里被给了**同一个** dst `0x42de734`；`0x42de734` 是 block entry（被 Ghidra 并进 `0x42de6e4`），其 `movs id/push/bl/ldr/strh/mov r1,r0/bl/bl` 形态匹配 20 insn 的 `0x3b533c`，不匹配 27 insn 的 `0x3b7524`。一个 dst 不可能同时是两个不同函数的孪生 → `0x3b7524` 判 REFUSE（`ambiguous_duplicate_medium`）。同一轮并行的 `out/gx9_port/map_audit.json` 也把 `0x3b533c` / `0x3b7524` 列为 suspicious（调用边不一致），与此判断互相印证。
* `0x2fb912` 的 medium 曾被我按"prologue 完全不同"准备否掉，逐条读后发现是 GX9 改成"基址由 r0 传入"的重构（双 store 与返回值完全一致），所以**保留 medium**，不升 high，也不误判成错。

---

## 5. 仍 REFUSE 103 条：类型分布

### 5.1 code 74 条

| 类型 | 条数 | 说明 / 样例 |
|---|---:|---|
| `host_unmapped` | **44** | 40 个不同宿主。`xmatch` 0 行、`anchor_map` 0 命中、骨架匹配无唯一 ≥0.90 候选。例：`0xc2bd2`（144 B）、`0xf9696`（610 B，两条站点）、`0x1090f0`（348 B，四条站点）、`0x249f0c`（1568 B） |
| `code_not_in_function` | **24** | 不在任何 Ghidra 函数里，分两类：① **tbb case 块**——`0x230d50/0x230f5e/0x2314c4/0x2316e0/0x23208c/0x232368/0x232a52`，全部是 `FUN_00233042` 的 `b.w` 目标，而该 switch 函数未映射；② **未分析函数块**——`0x215fb0..0x216058`（5 条）、`0x2d371c..`（6 条）、`0x33c91a/0x33dd88/0x3413e2`（3 条）等，块本身有 `push` 序言，但没有任何已映射调用者/引用者 |
| `literal_pool_no_mapped_owner` | **5** | `0x20830c/0x3871c4/0x389158/0x3a1b40/0x3c457c`，池值 `0x01d22594`（MENU_LIST_ORIG）；owner 全未映射（§3.3） |
| `ambiguous_duplicate_medium` | **1** | `0x3b7524`（§4） |

### 5.2 postboot 29 条

| 类型 | 条数 | 说明 / 样例 |
|---|---:|---|
| `host_unmapped` | **19** | 12 个不同宿主；`xmatch_pb1/2` 0 行、`anchor_map` 0 命中、骨架匹配无 ≥0.90。例：`0x9724be`（574 B，3 条站点）、`0xa5b9f6`（906 B，6 条站点）、`0xed9086/0xed9188` |
| `data_table_base_no_consumer` | **5** | pstyle 表基：`0xb4ed40`（TAB3[0]）、`0xb4ed76`（TAB2[1]）、`0xb4f85c`（TAB3[1]）、`0xb54a20`（TAB2[6]）、`0xb54ec0`（TAB2[1]）。没有代码字面量等于表基（共享 base+offset），consumer/accessor 全未映射 |
| `data_cell_no_table_anchor` | **4** | `0x1037af4/af8`、`0x1037c44/c48`：postboot2 key→engine-mode 表的 4 B 值单元；表的访问器 `0xd4be3c` 没有 GX9 孪生（postboot_deep 最好 0.364），记录只有 3 个小整数，无字面量/无 xmatch |
| `data_table_offset_unproven` | **1** | `0xb260d8`：`0xb24218` 表的终止记录（GX80 第 328 条，值 `0x6e`）。按"父表映射 + 偏移"算 `0x4a23e08+0x1ec0=0x4a25cc8`，但该处值是 `0x3e`，不是终止符；GX9 表在第 **163** 条就出现 `0x6e` → 表长不同，偏移规则被反证 |

### 5.3 剩余 REFUSE 的"还差什么"

| 类型 | 要变成 high 还缺什么 |
|---|---|
| `host_unmapped`（63 条） | 宿主的**第二个独立通道**：运行时 RAM 里该函数的入口指针，或能匹配改动函数体的反编译语义（字符串/系统调用序列），或至少 2 个已映射调用者的 BL 在 GX9 同偏移处收敛 |
| `code_not_in_function`（24 条） | 先让 Ghidra/自建函数表把块识别成函数，再重复"入口 + 同偏移"；tbb case 块需要先映射 switch 函数 `FUN_00233042` |
| `literal_pool_no_mapped_owner`（5 条） | GX9 运行时 MENU_LIST 指针（RAM dump），或映射 3 个 owner（`FUN_0020823c` / `FUN_003a142c` / `FUN_003c41b0`） |
| `data_*`（10 条） | GX9 的 key 表/表基定位需要 consumer/accessor 先定址；`0xb260d8` 需要 GX9 表的真实长度 |

---

## 6. 反例与负结果（本轮真正省下风险的部分）

### 6.1 调用者 BL 反推宿主：3 个候选全部被体/偏移否掉

| 宿主 | 已映射调用者 | 反推目标 | 体相似度 / 站点偏移 | 结论 |
|---|---|---:|---|---|
| `0xf9696`（610 B） | `0xf9fb2`（final high，off `0x1a`） | `0x402f57c`（628 B） | `difflib` 0.355；站点 `+0x10e` 处 GX80 `movw r7,#0x11f0` vs GX9 `ldr r2,[sp]` | 拒绝 |
| `0x2809b2`（316 B） | `0x280bb2`/`0x280c74`（xmatch high，off `0x18`/`0x30`，**两票同目标**） | `0x41ae81c`（554 B） | 0.038；站点 `+0xfa` GX80 `movs r0,#0xb` vs GX9 `b #0x41ae9c6` | 拒绝（两票也不够，体差太大） |
| `0x36bcfc`（134 B） | `0x36be02`（xmatch high，off `0x2`） | `0x40160be`（136 B） | 0.31；站点 `+0x5e` GX80 `cmp r0,#0x4a` vs GX9 `bl #0x41a0456` | 拒绝 |

> 这条负结果很重要：**"BL 目标 = 孪生"不是无条件成立的**。GX9 把这些调用改指到了别的函数（或把函数合并/拆分），只看"调用者已映射"会得到错地址；必须有第二条证据。

### 6.2 表长反证

`0xb24218` 的 GX80 表有 328 条 24 B 记录，终止符在第 328 条（`0xb260d8`，值 `0x6e`）。若 GX9 表同长，`0xb260d8` 应等于 `0x4a23e08+0x1ec0=0x4a25cc8`；实测该处是 `0x3e`，而 `0x4a23e08` 表在第 **163** 条（`0x4a24d50`）就出现 `0x6e`。所以：
* `0xb260d8` 的偏移规则**不成立** → REFUSE；
* `0xb24218` 的 medium 保留，但在 TSV 里写明"表长不同"的 caveat，提醒后续别直接按 328 条外推。

### 6.3 骨架匹配的歧义

对 40 个未映射 code 宿主做"mnemonic+寄存器+mem 形状、忽略立即数"的同尺寸全 GX9 扫描，只有 `0x278424`（16 B）和 `0x2350ae`（20 B）出现 1.0/0.9 的候选，但都是**多个同尺寸克隆**（`0x418286e/0x418285e/0x4182838` 等），无法唯一选中；其余宿主最好 <0.90。这解释了为什么"看起来像"不能当证据。

---

## 7. 结论

1. **anchor_map 本身没问题**（294 high / 348 medium，留出验证 270/270），问题是**覆盖**：642 个入口里只有 1 个落在本轮 45 个 code 宿主上，postboot 13 个宿主 0 个。想靠"再投一轮票"救这 132 条，需要先有 ≥3 个已映射调用者，而这些宿主 305 条调用边里只有 20 条来自已映射函数。
2. **本轮净增 4 条**（code 3 high + 1 medium；postboot 0），另有 24 条既有 medium 被逐条复核并保留（不升级）。其中 2 条 high 来自项目既有的 `symbol_map` high 通道（v1.2 L1 地址），1 条 high + 1 条 medium 来自 literal-pool 规则。
3. **仍 REFUSE 103 条**，类型已逐条写在 `out/code_final.tsv` 的 evidence 里：code 74（host_unmapped 44 / code_not_in_function 24 / literal_pool 5 / duplicate 1），postboot 29（host_unmapped 19 / data 表 10）。
4. **边界**：`0x966d08` 不是映射缺口（final 已 high `0x48e4b20`，只是 `src/tramp.S:17` 的 `@` 注释让字面量门禁永远清不掉），在 TSV 里标 `GATE_ONLY`；medium 不并入 high，也不改名成 single（不绕过 fail-closed）。

---

## 附 A. 输入 / 输出快照（sha256）

| 文件 | sha256 | 行/字节 |
|---|---|---|
| `out/code_resume.tsv` | `0e81f54c5ab49b9328aff90f637e0279f78b4fb8d150fefdb9bb0ef48a58824b` | 211 行 / 39,780 B |
| `out/anchor_map.tsv` | `794388c78de3054a2fae4a89e9050af025a3b42f0e023791a1c334a6555150eb` | 642 行 / 148,145 B |
| `out/gx9_port/gx9_addrmap_final.tsv` | `e396f275c57ab25132af2e16b7371db3f76d7eb229c9658b2afe8347d13ba281` | 917 行 / 65,170 B |
| `out/gx80_dec/03_program.bin` | `97958de3d71384d7234ee1c449bfda902052d730059026e7210d14fdf729472d` | 9,437,184 B |
| `out/gx9_dec/03_program.bin` | `72f1c9063ed462c6105f1f7ddfadef582d7c832a6aa394ce1e87a1790b03c65c` | 9,895,936 B |
| `out/ghidra/gx80/functions.json` | `093debb1c8706875678bdc8ff7449e4409452bb67e0e19c67a85e7e59c809312` | 21,216 fn |
| `out/ghidra/gx9_b3e8/functions.json` | `d73c23735f8eb3377520b750f2cc91053094fe813cfdcdf1396bfed67360f470` | 21,971 fn |
| **`out/code_final.tsv`（输出）** | `7fef36d15f75249be6909ec4f68943bbf749604d44eb78a0de25c55ad555c58e` | 132 行 + 表头 / 27,949 B |

> 注：`gx9_addrmap_final.tsv` 当前快照的高/中/单 = 264/70/3（非 REFUSE 337），与任务描述的 334 有 3 条差（该表在 08:11–08:22 间被合过）。`anchor_map` 与 `code_resume` 的快照哈希与 anchor-propagate 报告一致。

## 附 B. 复算逻辑（脚本在 `%TEMP%\gx9cf\`，未入库）

1. `lib.py`：载入六段镜像（g80/g80p1/g80p2，g9/g9p1/g9p2）与 Ghidra functions.json；`hostof(im,addr)` 做区间查找；`u16/u32` 读字。
2. `xrefs2.py`：对每个 Ghidra 函数体线性反汇编，收集两类引用——分支（`b/bl/*bz` 的 imm）与 `ldr [pc,#imm]`；`ldr` 落点用 `Align(PC,4)+imm`（这一步曾把 `%4==2` 的指令算错 2 B，修正后才让 `0x2b6f10` 的两个引用者收敛到同一地址）。
3. `gen2.py`：读 `code_resume.tsv`，按 §1 判据逐条分类；`HIGH`/`MED` 两张人工复核表只放**逐条读过指令**的行；其余按"宿主是否可查 / 字面量池 / 数据表 / 未分析代码"自动给 REFUSE 类型。
4. 关键复算点：`0x2b6f10` 的 GX9 池字 `0x41b47ec`、`0x2d3770` 的 `0x4089714`、两条 L1 的 `0x41b455e`/`0x425900e` 都可用上述函数在一条命令里重放（先 `hostof` 确认真实函数边界，再 `disasm` 同偏移，最后用 GX9 自己的 `ldr` 位移算落点）。

## 附 C. `out/code_final.tsv` 的读法

* 132 行只覆盖 `code_resume.tsv` 里 region=code/postboot 且 class=REFUSE 的条目；之前已 high/single 的 5 条（code 4 + postboot 1）不在本表重复。
* `class=high` → 两条证据齐全、可过写入门禁；`class=medium` → 单通道候选，**门禁仍不收**；`class=REFUSE` → 无第二条证据，`dst` 为空，`evidence` 开头就是类型。
* 两条 L1 的 `v13` 是派生值（`0x2b6c9a` / `0x36b286`），`v12` 保持源码原值；其余 `v13` 与 `code_resume.tsv` 一致。
