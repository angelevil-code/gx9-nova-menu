# NOVA-GX9 · 重复模块 / 回调表攻坚报告

> 2026-12-05 · 角色：重复模块/回调表攻坚（dup-module）
> 只读输入：`out/code_tail.tsv`、`reports/code-tail.md`、`out/gx9_port/gx9_addrmap_final.tsv`、
> `out/ghidra/xmatch_gx80_gx9.tsv`、`out/ghidra/{gx80,gx9_b3e8}/`、`out/ghidra_pb/*`、
> `out/gx80_dec/*`、`out/gx9_dec/*`、`kit/{bindiff,semantic_match}.py`。
> 写出：本文件、`out/tablehandlers_map.tsv`。其它工程文件一字未改（临时脚本只落在 `D:/tmp`）。

---

## 0. 一页纸结论

| 项 | 数量 |
|---|---:|
| 冻结的 `program_code` REFUSE（`out/code_tail.tsv`） | **113** |
| 本轮重新判定 | **11**（**5 high + 6 medium**） |
| 其中走"表/索引"这条线 | **6**（4 high + 2 medium） |
| 其中走"调用者孪体/thunk" | **2**（1 high + 1 medium） |
| 其中走"probe + 指令形状"（非表） | **3**（全 medium） |
| 仍 REFUSE | **102** |

**最重要的一条结论（与任务书的假设相反）**：GX80/GX9 里**不存在**指向这批 handler 的
"连续 4 字节函数指针数组"。把 6 个镜像（program + pb1 + pb2 × 两代）全扫完，GX80 只有 **22 张**
真正的 u32 指针表（program 16 + pb2 6），GX9 只有 **1 张**（program 里 3 个相同条目）；
**长度+锚点同构的配对 = 0**，且 **22 张表里没有一个元素是这 113 个 REFUSE 行**。
所以"表基 + 同索引"在 u32 指针这个字面形态上**救回 0 条**——这不是没找到，是形态不对。

真正的分派表是**编译器生成的 `tbb` 字节偏移开关表**：`0x233042`（3932 B 菜单调度器）里有
**10 张 tbb 表**，把 case id 映射到 case 块，case 块再调 handler。handler 地址在整份镜像里
**既不以 u32、也不以 movw/movt、也不以 thumb-bit 指针出现**（逐项验证过）。
这条链能用的"索引"是 **case id**；但要按索引对齐 GX9，先得找到 GX9 侧同一个调度器。
`0x233042` 的 GX9 孪体**找不到**（probe #1 只有 0.327；41 个已映射被调里最多命中 9 个；
case 集合最相似的是 `0x40c5504`，而它其实是 `0x2e7f2c` 的孪体）。因此**逐 case 对齐失败**。

退一步用**目标级索引**：这 4 个"静态调用者=0"的 GX80 handler 拷贝全部指向同一个 GX9 实现
`0x42de734`，而 `0x42de734` 恰好有 **4 个回调 wrapper 调用点**
（`0x42cdcb0`/`0x42cddfe`/`0x42cdfe4`/`0x42ce132`，都是 callers=0）——**4 个源 ↔ 4 个调用点**。
这是本轮唯一真正"按索引"救回的一族（4 条 high/medium）。它不等于逐 case 对齐，但足以把
"多个源塌到同一函数"从 REFUSE 抬到 medium，并在 probe/shape 同时成立时抬到 high。

---

## 1. 口径与复算

- 源地址一律用 `v13`（Ghidra GX80 地址空间，基址 `0x20000`）；GX9 用 `gx9_b3e8` 导出（基址 `0x03E80000`）。
- 函数表：GX80 21,216；GX9 21,971（`out/ghidra/*/functions.json`）。
- 调用图：`functions.json` 的 `callers/callees` + `edges.tsv`；另外**单独解析了 43,180 个 Ghidra
  `.c` 文件里的 `FUN_xxxxxxxx(` 调用**，补回 JSON 调用图漏掉的 267 个分派调用（`0x233042` 的
  Ghidra `callees` 只有 201 个，C 里有 267 个不同被调）。
- probe：`kit/semantic_match.py` 的 `Pool/match_function`，同进程批量跑（只加载一次镜像）。
- 形状：capstone Thumb，把每条指令归一成 `mnemonic:操作数类型序列`，与整函数做
  `difflib.SequenceMatcher` 比率；这就是 `code-tail.md` 里 "shape 1.000" 的同一口径。
- 锚点：`gx9_addrmap_final.tsv` 的 high/medium（program_code）∪ `xmatch` 的 `exact`
  （exact 双向唯一；`exact-multi` 不进锚点）。共 6,172 个唯一锚点，1 个冲突（`0x202afc`，已知）。

---

## 2. 绝对函数指针表：全扫结果

扫描规则（与任务书一致，外加密化）：

1. 位置 4 字节对齐，值落在本镜像代码段且**恰好是函数入口** → 计一个指针；
2. 连续 ≥3 个指针 = 一张表；
3. 指针值允许指向 program/pb1/pb2 任一函数表（跨段表也收）。

| 镜像 | 基址 | 函数数 | 指针表（≥3） | 最长 |
|---|---:|---:|---:|---:|
| gx80 program | `0x20000` | 21,216 | 16 | 16 |
| gx80 postboot1 | `0xA60000` | 5,525 | 0 | — |
| gx80 postboot2 | `0xE60000` | 17,073 | 6 | 24 |
| **GX80 合计** | | | **22** | |
| gx9 program | `0x03E80000` | 21,971 | 1 | 3（3 个条目相同） |
| gx9 postboot1 | `0xC40000` | 5,667 | 0 | — |
| gx9 postboot2 | `0x1080000` | 18,206 | 0 | — |
| **GX9 合计** | | | **1** | |

GX80 里最大的几张表（全在 `0x75e..` / `0x76..`，是一组 parser/媒体状态函数指针，跟本任务的
handler 家族无关）：

```
0x75ee9c × 16 : 0x3fb594 0x3fb500 0x3fb4a0 0x3fb1ac 0x3fa904 0x3fa83c ...
0x75eef8 × 13 : 0x3fbb8c 0x3fa904 0x3fa83c 0x3fb864 0x3fb6dc ...
0x75f050 ×  6 : 0x3ff288 0x400058 0x3ff9bc 0x4011fc 0x3ffdd8 0x3fe4cc
0x75ef78 ×  5 : 0x3fc2ec 0x3fcfc8 0x3fc294 0x3fce20 0x3fcde4
```

**同构配对**：对每张 GX80 表，在 GX9 里找"长度相同 + 至少 2 个元素满足 `anchor[src_i]==dst_i`"
的表。结果：

```
GX80 tables 22 ; GX9 tables 1 ; length-matched isomorphic pairs (>=2 anchors): 0
best same-length anchor agreement: 0
REFUSE rows that are GX80 table elements: 0
```

也就是说：**u32 指针表这条线救回 0 条**。且这不是"表没找到"——表找到了，是这张表不指向
本任务的 handler；handler 地址在镜像里根本不作为 32 位数据出现（见 §3）。

> 补充验证：`0x3aae28/0x3b1478/0x3b533c/0x3b7524/0x3a8c50/0x3b34cc` 在
> `out/gx80_dec/*`、`out/gx9_dec/*` 全部 30+ 个 section 里按 u32、thumb-bit（+1）、
> 减基址（`-0x20000/-0x80000`）等形态搜索，命中 0；movw/movt 立即数命中 0。这是强否定。

---

## 3. 真正的分派表：tbb + 目标级索引

### 3.1 `0x233042` 的结构

- 3932 B，Ghidra `callees=201`，**C 里实际调用 267 个不同函数**（差额就是任务书说的
  "handler 没有静态调用者"的那批）。
- 里面有 **10 张 `tbb [pc, r?]` 跳转表**：`0x2330de, 0x233216, 0x233288, 0x2335e6, 0x233606,
  0x2336aa, 0x2338a2, 0x233a26, 0x233a72, 0x233e9a`。
- Ghidra 反编译把这些 case 块渲染成直接调用，例如：

```c
case 0x9a:  FUN_00215f0e(uVar20); FUN_003aae28(); goto LAB_0023263e;
case 0x9e:  FUN_00215f0e(uVar20); FUN_003b34cc(); goto LAB_0023263e;
case 0x9f:  FUN_00215f0e(uVar20); FUN_003a8c50(); goto LAB_0023263e;
case 0xb3:  FUN_00215f0e(uVar20); FUN_003b533c(); goto LAB_0023263e;
case 0xea:  FUN_00215f0e(uVar20); FUN_003b1478(); goto LAB_0023263e;
case 0x103: FUN_00215f0e(uVar20); FUN_003b7524(); goto LAB_0023263e;
```

这 6 个 handler 全部是 `callers=0`，机器码里也没有任何 `bl/b/b.w` 指向它们——它们是
**tbb case 块**，不是独立被调函数。这就是 `code-tail.md` §2.3 "重复模块"的根。

### 3.2 为什么不能逐 case 对齐

要找 GX9 侧同一个调度器：

| 通道 | 结果 |
|---|---|
| probe（semantic_match） | #1 `0x401c530` score **0.327**，support 0 |
| callee 签名 | 41 个已映射被调，最佳候选命中 **9** 个，不唯一 |
| case 集合 | 与 `0x40c5504` 的 containment 0.755 / **Jaccard 0.579**（最高）——但它是 `0x2e7f2c` 的孪体，不是 `0x233042` |
| 调用者 `0x23322a` | 本身未映射（probe 0.308） |

所以 `0x233042` 的 GX9 孪体**不可识别**，逐 case 索引对齐**做不了**。这不是判据太严，
是 GX9 侧这个 switch 很可能被拆/重排了；GX9 导出里 switch-case 最多的函数只有 222 个 label
（`0x40c5504`），而 `0x233042` 有 358 个（去重 208）。

### 3.3 退到目标级索引：4 个源 ↔ 4 个调用点

`0x42de734`（68 B）是 GX9 里这批 handler 的唯一强匹配实现：

| GX9 实现 | 大小 | 调用它的 wrapper | wrapper 大小 / callers |
|---|---:|---|---|
| `0x42de734` | 68 B | `0x42cdcb0` / `0x42cddfe` / `0x42cdfe4` / `0x42ce132` | 400/180/330/202 B，全 **0** |
| `0x42d8ffa` | 54 B | `0x42c5ad8` | 58 B，**0** |

而 GX80 侧对应的源恰好是 **4 个 callers=0 的拷贝**（`0x3aae28/0x3b1478/0x3b533c/0x3b7524`）。
另外 `0x3ced76`（68 B，2 个静态调用者）已经被另一路以 tok 1.000 映射到 `0x42de734`——
它走直接调用，不走回调表，正好解释了"4 个 wrapper 而不是 5 个"。

`0x42d8ffa` 同理：`0x3aabbc` 已 high 映射到它；`0x3a8c50/0x3b34cc` 是另外两个 callers=0 的拷贝。

**这就是本轮的"表内索引"**：源侧 4 个 callers=0 的 handler ↔ GX9 侧 4 个 callers=0 的
回调 wrapper，**数量与角色一一对应**。它不提供"第 i 个源 → 第 i 个 wrapper"的逐步证明，
所以单独只能给 medium；叠上 probe/shape/tok 才给 high。

---

## 4. 典型样例：两张表并排

### 4.1 正例：`0x2e7f2c` ↔ `0x40c5504`（case 表 220/220 完全一致）

这是用来**校准"case 表对齐"可靠性**的样本（不是 REFUSE 行）：

| | GX80 `0x2e7f2c` | GX9 `0x40c5504` |
|---|---|---|
| 函数大小 | 4156 B | **4156 B** |
| case 数（去重） | 220 | 220 |
| case 集合 | 完全相同（Jaccard **1.000**） | 相同 |
| 前 8 个 case 并排 | `0xb 0xc 0xd 0xe 0xf 0x10 0x11 0x12` | `0xb 0xc 0xd 0xe 0xf 0x10 0x11 0x12` |
| 后 4 个 case 并排 | `0xe8 0xe9 0xea 0xeb` | `0xe8 0xe9 0xea 0xeb` |
| C 文本大小 | 30550 | 30554（比 1.0001） |
| probe | — | #1 **0.9036**，margin 0.609（#2 0.295） |

**这张表是真孪体**，说明 case 集合 + C 大小同时对齐时非常可靠。

反例（必须用 C 大小过滤）：`0x32b474`（4124 B，C 33674）↔ `0x421232c`（754 B，C 6462），
case 集合 Jaccard 0.984，但 **C 大小比 0.19** —— 只是共用同一个状态枚举的另一个函数。
若只看 case 集合，会错得很自信。

### 4.2 本轮真正用的表：GX80 dispatcher case ↔ GX9 回调 wrapper

```
GX80 0x233042 (tbb 表基 0x2330de..0x233e9a)          GX9 侧
case 0x9a  -> FUN_003aae28 (66 B, callers=0)  ┐
case 0xea  -> FUN_003b1478 (72 B, callers=0)  ├─> 0x42de734 (68 B) <- 0x42cdcb0 (400 B, callers=0)
case 0xb3  -> FUN_003b533c (52 B, callers=0)  │                     <- 0x42cddfe (180 B, callers=0)
case 0x103 -> FUN_003b7524 (70 B, callers=0)  ┘                     <- 0x42cdfe4 (330 B, callers=0)
                                                                    <- 0x42ce132 (202 B, callers=0)
case 0x9e  -> FUN_003b34cc (48 B, callers=0)  ┐
case 0x9f  -> FUN_003a8c50 (48 B, callers=0)  ├─> 0x42d8ffa (54 B) <- 0x42c5ad8 (58 B, callers=0)
(已映射) 0x3aabbc -> 0x42d8ffa (high)
```

### 4.3 通道冲突的处理：`0x3a8c50` / `0x3b34cc`

```
候选                  shape    tok     probe
0x42d8ffa             0.765    1.000   0.618   <- 采用
0x42d13b8             0.889    0.548   0.445   <- shape 更高，但 C token 只有 0.548
```

**shape 会把 `0x42d13b8` 排第一；C-token 一致性把 `0x42d8ffa` 排第一。** 这里采用 tok=1.000，
因为它是"反编译 C 的 token 流完全相同"，比指令形状更抗重编译（形状对寄存器分配/字面量池太敏感）。
这也是本报告不把 shape 单独当 high 证据的原因。

---

## 5. 救回清单（11 条）

文件：`out/tablehandlers_map.tsv`。`class` 分布：**5 high + 6 medium**。

| v12 | v13 | gx9_addr | class | 走的通道 |
|---|---|---|---|---|
| `0xe3c32` | `0xe3c32` | `0x403bac8` | high | 4 B thunk + 调用者孪体 |
| `0x3aad2c` | `0x3aae28` | `0x42de734` | high | dispatcher case + 4↔4 + shape 0.913 |
| `0x3b137c` | `0x3b1478` | `0x42de734` | high | dispatcher case + 4↔4 + shape 0.936 |
| `0x3a8b54` | `0x3a8c50` | `0x42d8ffa` | high | dispatcher case + tok 1.000 |
| `0x3b33d0` | `0x3b34cc` | `0x42d8ffa` | high | dispatcher case + tok 1.000 |
| `0x2b6c9c` | `0x2b6d48` | `0x41b46ee` | medium | 调用者 3/3（单通道） |
| `0x3b5240` | `0x3b533c` | `0x42de734` | medium | 4↔4 + probe 0.537 + shape 0.829 |
| `0x3b7428` | `0x3b7524` | `0x42de734` | medium | 4↔4 + probe 0.475 + shape 0.844 |
| `0x130904` | `0x1308fc` | `0x4001128` | medium | probe margin 0.352 + shape 0.817 |
| `0x130906` | `0x1308fe` | `0x400112a` | medium | 同上 + 同偏移边界 |
| `0x3181d0` | `0x3182b4` | `0x4226060` | medium | probe 0.708 + shape 0.900 |

**为什么 `0xe3c32` 给 `0x403bac8` 而不是 `0x4230f2e`**：`0xe3c32` 本身是
`b.w #0x30ae8e`（4 B 尾跳 thunk）。`0x30ae8e` 已被映射到 `0x4230f2e`；它的唯一已映射调用者
`0xe36c6` → GX9 `0x403b572`，在对应位置调用的是 **GX9 的 thunk `0x403bac8`**
（`b.w #0x4230f2e`，4 B，1 caller）。所以 thunk 身份对 thunk 身份，取 `0x403bac8`；
若要"真实函数"则用已映射的 `0x4230f2e`。

**为什么 `0x2b6d48` 只给 medium**：`0x2b6d48` 是 `ldr r0,[pc,#0x1c4]; ldr r0,[r0]; bx lr`
（6 B 全局 getter），GX9 里有 319 个 6 B 同形体（probe 1.000 无法区分）；唯一能区分的是
3 个已映射调用者的 GX9 孪体（`0x406e662/0x406f186/0x40f4040`）都调用 `0x41b46ee`。
但 `0x41b46ee` 是 8 B（`ldr r0,[pc]; adds r0,#0x74; ldr r0,[r0]; bx lr`），
**body/shape 不确认**，所以只有一个强通道 → medium。

---

## 6. "表对齐"可靠性评估

### 6.1 u32 函数指针表：假设不成立（高置信否定）

- 6 个镜像全扫，22 张 GX80 表 vs 1 张 GX9 表，同构配对 **0**；
- 113 个 REFUSE 里落在 GX80 表元素上的 **0**；
- 这批 handler 的地址在全部 section 里不以 u32/thumb-bit/减基址出现，movw/movt 也为 0。
- **结论**：在这份固件上，"找连续 4 字节函数指针数组 → 表基+索引"这条路**对本任务无效**。
  可靠性是"高置信地无效"，不是"没搜到"。

### 6.2 tbb case 表：有条件可靠

- 校准样本：case 集合 Jaccard **1.000** + C 大小比 **≈1.000**（30550/30554）+ probe **0.9036** → 真孪体。
- 只看 case 集合会误判：`0x32b474→0x421232c` Jaccard 0.984 但 C 大小比 0.19。
- 在 55 个 GX80 switchy（≥40 case）与 78 个 GX9 switchy 里，J≥0.90 的 24 对，
  加"C 大小比 0.8–1.25"过滤后剩 **12 对**，其中 J=1.000 且大小比≈1 的 **8 对**。
- **建议判据**：`J ≥ 0.95` **且** `0.8 ≤ C_size_ratio ≤ 1.25` **且** probe ≥ 0.85（若有）
  → 可当"表孪体"；三者缺一，不要单独给 high。
- 对 `0x233042` 这条链：GX9 孪体不可识别，**逐 case 索引对齐不可用**（可靠性 0）。

### 6.3 目标级索引（调用点计数）：可当第二/第三证据

- 4 个 callers=0 的源 ↔ 4 个 callers=0 的 wrapper：强结构对应；
- 但它不证明"第 i 个源 → 第 i 个 wrapper"，**单独最高 medium**；
- 本轮 4 条 high 都是"4↔4 +（shape ≥0.91 或 tok=1.000）"两条独立证据同时成立。

### 6.4 调用者孪体：仍然最可靠

- `0xe3c32`：1/1 调用者 + thunk 目标已映射 + probe 0.858 → high；
- `0x2b6d48`：3/3 调用者，但 body 不确认 → medium；
- 对"源函数是 thunk"的情况，调用者孪体几乎是一击必中（thunk 目标唯一）。

### 6.5 反面控制：多副本歧义时坚决不落

| 源 | 候选 | 为什么拒绝 |
|---|---|---|
| `0x3af5b4` / `0x3d8b3c` | `0x42ee1ee` 等 4 个 | 4 个候选 tok 都=1.000、score 0.637/0.632/0.632/0.632；其中 3 个各有两个调用点 → 无法区分，REFUSE |
| `0x278424` | `0x4182808/0x4182838/0x418285e/0x418286e` | 4 个连续 16 B getter，score 0.788/0.787/0.782/0.782，2 个调用点=2、2 个=1，源 0 调用者 → REFUSE |
| `0x294618` | `0x40970fe` 等 4 个 | tok 全 1.000，score 0.789/0.785/0.780/0.778 → REFUSE |
| `0x2b6d48` | 319 个 6 B 同形 | 只有调用者通道能区分 → 只给 medium |

这几条是"宁可 REFUSE 也不猜"的正面样本，也说明本轮的 11 条不是靠放宽门槛凑出来的。

---

## 7. 仍不行的 102 条：按本轮的观测分桶

| 桶 | REFUSE 总数 | 本轮定 | 仍 REFUSE | 缺什么 / 为什么表方法帮不上 |
|---|---:|---:|---:|---|
| 数据/字符串/擦除区 | 7 | 0 | 7 | 不是代码边界（`0x60000` 全 `ff`、`0x20830c` 表、`0x2b6f10` 字符串等） |
| Ghidra 漏切的入口 | 8 | 0 | 8 | 手工 seed 后可反汇编，但已映射被调只有 2–9/13–110，候选 2–3 个命中不唯一；`0x2d371c` seed 出来 0 条 BL；调用者 `0x233042` 未映射 |
| 未建模函数内部（不在任何 Ghidra 函数内） | 27 | 0 | 27 | 宿主本身不是 Ghidra 函数；`0x215fb0` 工厂、`0x230d52/0x230f60/0x2314c6/0x23208e` 等；`0x23208e/0x230f60/0x2defb6` seed 后 0 条 BL（像数据/中指令） |
| 宿主未映射 / 同偏移不成立 | 25 | 1 | 24 | 宿主 probe 有 top-1，但多数 size/shape 不兼容（如 `0x32b474→0x42615a4` 1604 vs 4124 B）；同偏移常不是指令边界 |
| 单通道 entry（probe 或调用者之一） | 27 | 3 | 24 | 只有 probe 或只有调用者；表方法在这批上没有索引可用 |
| 家族/模板歧义（本轮按证据文本重归并 19 条；`code-tail.md` 的 21 条 family 有 2 条落在"单通道"桶） | 19 | 7 | 12 | 主要是 4 副本以上、tok 全 1.000、每副本都有 2 个调用点，索引无法定位到"哪一份" |
| **合计** | **113** | **11** | **102** | |

（"家族/模板歧义"一栏把 `code-tail.md` 里分散在 family 和 single-channel 的 19 条按本轮观测
重新归并；两处分桶有交叠，按"一行只算一次"的本轮判据统计。）

**共同原因一句话**：

1. 真正的索引是 **case id**，但 GX9 侧大调度器没被 Ghidra 切成一个可识别的函数，逐 case 对齐缺一半；
2. GX9 的多副本（2–5 份）在 body 级几乎等价，只有调用点计数能区分"有几份"，不能区分"哪一份"；
3. 6–16 B 常量/全局 getter 天然不唯一，调用者通道若也只有 1 条，就只能 medium。

**解锁条件（按性价比）**：

- 先拿到 GX9 的 `0x233042` 孪体（真机断点 / 动态 trace 一次菜单事件即可），逐 case 对齐可一次解锁
  剩余 12 条家族行；
- `0x3af5b4/0x3d8b3c`、`0x278424`、`0x294618` 这类"4 副本同分"需要**调用点顺序**（哪个 wrapper
  对应哪个 case），同样要 GX9 调度器；
- 8 条 Ghidra 漏切入口需要 GX9 侧同位置的函数边界（手工 seed 或 Ghidra 脚本补函数），
  仅靠静态调用图不够。

---

## 8. 复现

```bash
cd nova-gx9

# 1) 绝对指针表全扫（本报告 §2 的数字）
#    规则：4 字节对齐 + 值∈本镜像函数表 + 连续≥3；program/pb1/pb2 三镜像 × 两代
#    （本轮脚本在 D:/tmp，一次性；核心就是 struct.unpack('<I') + functions.json 的 addr 集合）

# 2) 校准样本：0x2e7f2c vs 0x40c5504 的 case 集合
python - <<'PY'
import re
c=lambda p:set(int(x,16) for x in re.findall(r'case (0x[0-9a-fA-F]+):',open(p,encoding='utf-8',errors='replace').read()))
a=c('out/ghidra/gx80/002e7f2c.c'); b=c('out/ghidra/gx9_b3e8/040c5504.c')
print(len(a),len(b),len(a&b)/len(a|b))
PY
# -> 220 220 1.0

# 3) 本轮 11 条的 probe 复核
python kit/semantic_match.py --probe 0x3aae28 --top 6
python kit/semantic_match.py --probe 0x3a8c50 --top 6
python kit/semantic_match.py --probe 0x1308fc --top 6
python kit/semantic_match.py --probe 0x2e7f2c --top 3   # 校准：0x40c5504 0.9036

# 4) 调用点计数（0x42de734 的 4 个 wrapper）
grep -l 'FUN_042de734' out/ghidra/gx9_b3e8/*.c

# 产物
head out/tablehandlers_map.tsv
awk -F'\t' 'NR>1{c[$4]++} END{for(k in c) print k,c[k]}' out/tablehandlers_map.tsv
```

---

## 9. 边界与风险

1. **不要把 medium 当 high 合并**：`0x2b6d48` 的 body 与 `0x41b46ee` 不同（6 B vs 8 B），
   `0x3b533c/0x3b7524` 的 probe 分数只有 0.537/0.475；建议合并后在真机断点复核。
2. **`0x3a8c50/0x3b34cc` 的 shape 会误导**：shape 最高的是 `0x42d13b8`（0.889），但 tok 只有
   0.548；如果后续工具只按 shape 选，会选错。**C-token 优先于 shape**。
3. **`0xe3c32` 给的是 GX9 thunk 地址 `0x403bac8`**：如果 SDK 需要"真实函数"，用 `0x4230f2e`
   （已由 `0x30ae8e` 映射）；两者都在证据里写明，合并时按用途取。
4. **`0x233042` 的 GX9 孪体不存在（或未被 Ghidra 切成一个函数）**：本报告的"4↔4"是目标级
   索引，不是逐 case 对齐；如果后续拿到 GX9 调度器，应逐 case 重新核这 4 条。
5. **并行文件在动**：本报告基于当前 `gx9_addrmap_final.tsv`（917 行，194 high + 85 medium）。
   若另一路继续合并，`0x42de734/0x42d8ffa` 的目标可能已被别的源占用——这是"共享实现"，
   不冲突，但合并时注意不要覆盖已有行。
