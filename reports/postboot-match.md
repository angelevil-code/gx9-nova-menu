# postboot 段匹配：GX80 V1.3 → GX9 V1.5

> 2026-12-05 · 上游地址表 `repo/developer/tools/port13/addrmap_v12_v13.tsv` 中 `region ∈ {postboot1, postboot2}` 的 **73 行**（59 + 14）。
> 产出：`out/postboot_map.tsv`（本报告的全部逐行结论）+ 本文件。
> 只读输入：`out/gx80_dec/05_postboot1.bin`、`06_postboot2.bin`；`out/gx9_dec/05_postboot1.bin`、`06_postboot2.bin`；`reports/gx80_toc.json`、`reports/gx9_toc.json`；`kit/mapgen.py`、`kit/bindiff.py`。**未改动任何其它文件**。

## 0. 结论速览

| 段 | 行数 | `high` | `medium` | `REFUSE` |
|---|---:|---:|---:|---:|
| postboot1 | 59 | **9** | **0** | **50** |
| postboot2 | 14 | **3** | **0** | **11** |
| **合计** | **73** | **12** | **0** | **61** |

- 留出验证：200 个逐字节锚点盲测 **200/200 找回，正确率 100%**（判据要求 high 档 ≥95%，通过）。
- 与其它通道的**目标站点冲突：0 条**。与并行产出的 `out/postboot_map_ghidra.tsv` 在 10 个共同映射上 10/10 目标偏移一致；但该表的 `dst` 在**容器地址空间**，整体比运行时地址小 `0x3BB0000`，合并时必须重定基（§6.1）。
- 本段匹配的**关键前置结论**：GX9 侧两个段的链接基址是 **postboot1 = `0x047F0000`、postboot2 = `0x04C30000`**，不是容器 `load_addr`（`0xC40000/0x1080000`），也不是"容器地址 + `0x3E00000`"（`0x4A40000/0x4E80000`）。三条证据链见 §1。

## 1. 地址换算：段基址不是容器 `load_addr`

### 1.1 GX80 侧（真值已知，可作为方法校准）

| 段 | 段内基址 | 依据 |
|---|---|---|
| postboot1 | `0x920000` | `repo/developer/tools/port13/fwreloc.py:30`（`PB={'postboot1':0x920000,...}`）；`repo/developer/emu.py:41` `mu.mem_write(0x920000, PB1)` |
| postboot2 | `0xD20000` | `fwreloc.py:30`；`emu.py:391` `mu.mem_write(0xd20000, D22[...])` |

这两个值与**段表的 size 链**完全自洽：`program` 基址 `0x00020000` + `program` size `0x900000`（`reports/gx80_toc.json` §sections[3]）= `0x920000`；再加 `postboot1` size `0x400000`（§sections[5]）= `0xD20000`。**GX80 的运行时布局是"按 size 紧排"**，与容器 `load_addr`（`0xA60000 / 0xE60000`）无关。

### 1.2 GX9 侧（本次实测的段基址）

| 段 | 段内基址 | 推导 | 独立验证（§1.3） |
|---|---|---|---|
| postboot1 | **`0x047F0000`** | `program` 链接基址 `0x03E80000`（`reports/gx9-mapping-status.md` §2，四处公开地址唯一命中，`地址−偏移≡0x3E80000`）+ `program` size `0x970000`（`reports/gx9_toc.json` §sections[3]） | 378 / 837 |
| postboot2 | **`0x04C30000`** | `0x047F0000` + `postboot1` size `0x440000`（`gx9_toc.json` §sections[5]） | 281 / 1381 |

同样读 `gx9_toc.json` 的 size 链（`0x970000 → 0x440000`），与 GX80 的 `0x900000 → 0x400000` 是**同一套"按 size 紧排"规则**。文件偏移 = v13 地址 − 段基址；73 行逐一检查均满足 `0 ≤ off < size`（本报告不输出越界行）。

### 1.3 为什么不是别的基址（独立、可复算的证据）

**方法**：取 GX80 段内与 GX9 段内"都唯一存在"的长字符串（≥10 B），再看 GX9 的 32 位字里有多少字恰好等于 `B + 该字符串在 GX9 段内的偏移`。正确的 B 会让大量字符串指针同时对齐；错误的 B 会让它们全部错位。这是**独立于匹配器**的证据（匹配器从未用过字符串偏移）。

| 候选基址 | postboot1 命中 / 837 | postboot2 命中 / 1381 |
|---|---:|---:|
| **`0x047F0000` / `0x04C30000`** | **378** | **281** |
| `0x4888000`（细扫峰值伪候选） | 3 | — |
| `0x47F4000`（+16 KB） | 1 | — |
| `0x4BF4000`（−0x40000） | — | 165 |
| `0x4C2C000`（−0x4000） | — | 52 |
| `0x4A40000` / `0x4E80000`（容器 + `0x3E00000`） | **0** | **0** |

**方法自校准（GX80 真值）**：把统计换成"字面量恰好指向本段字符串起点"（只看 GX80 自己的字符串），在 GX80 `0x920000` 上给出 112 次"字面量恰好指向字符串起点"，相邻 64 KB 基址只有 0–8 次——说明该统计对正确基址是尖锐的，不是连续谱。GX9 的 `378 vs 3`、`281 vs 165` 是同一量级的尖锐度。

**排除的两种错误模型**：
1. 直接用容器 `load_addr`（`0xC40000 / 0x1080000`）：GX9 段内字面量集中在 `0x3F…/0x4…/0x7E…` 区间，`0xC4xxxx` 几乎不出现，且与已实测的 program 基址 `0x03E80000` 矛盾。
2. "容器地址 + `0x3E00000`"（`0x4A40000 / 0x4E80000`）：字符串对齐命中 **0/837、0/1381**，直接排除。

> 结论一句话：**GX9 postboot1 = `0x047F0000`，postboot2 = `0x04C30000`**。所有 `dst_addr` 都按这两个基址输出。

## 2. 匹配流程（逐级收紧，复用 `kit/mapgen.py` + `kit/bindiff.py`）

所有扫描一律 `scan_functions(data, base, strict_close=True)`（遇 `pop {…,pc}` 立即收口，避免把上一函数尾巴算进来）。函数匹配只接受**首指令是 `push {…,lr}` / `push.w` / `stmdb …lr` 序言**的源函数与目标函数——这是为了避开"数据区被线性扫描误切成 Thumb 碎片"的假函数（本次自查也确认了该现象，见 §3 注）。

对每一行 v13 地址 `a`，按以下顺序判定：

1. **逐字节相同（屏蔽镜像内地址字面量）→ `high`**
   - 若 `a` 是函数入口：对源函数整体做"掩码体哈希"（把落在本段地址区间内的 4 字节值全部置 0），要求**源、目标两侧同 (size, hash) 的候选各只有 1 个**。
   - 若 `a` 是函数内部地址 / 数据地址：取 `a` 处 32 B 窗口，屏蔽两侧的指针型字面量（镜像区间 + RAM 区间），要求在目标段内**唯一命中且至少 16 B 未屏蔽字节**。
   - 若 `a` 是函数内部地址且整函数逐字节相同（同 size）：`dst = 目标函数入口 + 段内偏移`。
2. **SVC ABI 号一致且唯一 → `high`**（`bindiff.match_svcs`：函数体只含一个 `svc #N`，两侧同 N 的函数各唯一）。
3. **token 序列相似度 + 次优间隔（margin）**
   - 候选池 = 目标段所有序言函数中，size 比 `0.6–1.7`、token 数 ±20 % 的函数（**全池**，不是只看同前缀的候选）；
   - `≥0.97 且 margin≥0.15 → high`；`≥0.90 且 margin≥0.10 → medium`。
4. **其余 `REFUSE`**，并在 TSV 里写明拒绝理由（例如"best token ratio 0.959, runner-up 0.895, margin 0.064"）。

判据中刻意**不**采用的东西：12 B 级别的短窗口命中（本次实测 `0x964408` 有 12 B 命中，但 16 B 就不命中，属偶然/短序列，不足以定论）、margin=0 的重复 token 序列（如 `0x95f53e` 两个候选都是 1.000，拒绝）。

## 3. 留出验证（hold-out）

**锚点池**：两侧"序言函数、size ≥16 B、掩码体哈希在源/目标各自唯一"的逐字节对，共 **1270 个**。
（按 lead 的提醒，没有使用 `out/masked_anchors.json`：那个集合里混入了大量数据碎片；本报告的锚点强制要求真实序言 + 双侧唯一。）

**主实验**：随机抽 200 个锚点（`random.Random(20261205)`），当作"未知地址"重新走完整流程，看能否回到真值。

| 指标 | 数值 |
|---|---:|
| 找回且正确 | **200 / 200** |
| 拒绝（未找回） | 0 |
| 找错 | **0** |
| **正确率** | **100 %**（要求 ≥95 %，通过） |

**按 lead 要求的"50 个手工核对种子"**：从同一锚点池另抽 50 个（种子 50），逐个反汇编核对首指令为 `push {…,lr}` 序言、两侧 size 相同、掩码体哈希相同：**50/50 通过**。示例：

```
postboot1 src 0x00b9c4ae dst 0x04aba74e size=32 | push {r0,r1,r2,r5,r7,lr} || push {r0,r1,r2,r5,r7,lr}
postboot1 src 0x00ab7c3c dst 0x049a15d4 size=30 | push {lr}                 || push {lr}
postboot1 src 0x00af02bc dst 0x049dbe78 size=44 | push {r2,r3,r6,lr}       || push {r2,r3,r6,lr}
postboot1 src 0x00a7bf74 dst 0x04964b88 size=28 | push {lr}                 || push {lr}
postboot1 src 0x00b93a42 dst 0x04ab1ce2 size=242 | push {r0,r2,r4,r6,r7,lr} || push {r0,r2,r4,r6,r7,lr}
```

**消融实验**（禁用逐字节通道，只用 SVC + token 两个弱通道）：

| 指标 | 数值 |
|---|---:|
| 找回且正确 | 181 / 200 |
| 拒绝 | 19 |
| **找错** | **0** |

消融的意义：逐字节通道贡献了 19 个"只有它才能定"的样本，而弱通道从未**编造**答案（0 错）——这与"REFUSE 就是 REFUSE"的纪律一致。

## 4. 高置信样例（两边反汇编对照，3 条）

### 4.1 `0x95f46a → 0x048157ba`（postboot1；token `1.000`，margin `0.396`，size 76→76）

```
0095f46a: push.w {r0-r8, sb, sl, fp, lr}    048157ba: push.w {r0-r8, sb, sl, fp, lr}
0095f46e: sub sp, #0xc                      048157be: sub sp, #0xc
0095f470: mov fp, r1                        048157c0: mov fp, r1
0095f472: mov r5, r2                        048157c2: mov r5, r2
0095f474: mov r6, r3                        048157c4: mov r6, r3
0095f476: movw sl, #0x1002                  048157c6: movw sl, #0x1002
0095f47a: ldrd r8, r7, [sp, #0x44]          048157ca: ldrd r8, r7, [sp, #0x44]
0095f47e: ldr.w sb, [sp, #0x40]             048157ce: ldr.w sb, [sp, #0x40]
0095f482: mov r3, r6                        048157d2: mov r3, r6
0095f484: str.w sb, [sp]                    048157d4: str.w sb, [sp]
0095f488: mov r2, r5                        048157d8: mov r2, r5
0095f48a: mov r1, fp                        048157da: mov r1, fp
```

### 4.2 `0x98cc56 → 0x047f9ce6`（postboot1；token `0.973`，margin `0.718`，size 354→354）

```
0098cc56: push.w {r4,r5,r6,r7,r8,lr}        047f9ce6: push.w {r4,r5,r6,r7,r8,lr}
0098cc5a: sub sp, #0x50                     047f9cea: sub sp, #0x50
0098cc5c: mov r5, r1                        047f9cec: mov r5, r1
0098cc5e: ldr r1, [pc, #0x154]              047f9cee: ldr r1, [pc, #0x154]
0098cc60: movs r2, #0x3c                    047f9cf0: movs r2, #0x3c
0098cc62: mov r6, r0                        047f9cf2: mov r6, r0
0098cc64: add r0, sp, #4                    047f9cf4: add r0, sp, #4
0098cc66: blx #0x34fc4                      047f9cf6: blx #0x41b4d0c   ← 目标落在 GX9 program
0098cc6a: ldr r7, [pc, #0x144]              047f9cfa: ldr r7, [pc, #0x144]
0098cc6c: bl #0x989cae                      047f9cfc: bl #0x47f6d3e    ← 目标落在 GX9 postboot1 基址内
```

第 8/10 条是独立合理性检查：GX80 的 `bl 0x989cae` 落在 GX80 postboot1（`0x920000` 起），GX9 对应 `bl 0x47f6d3e` 落在 `0x047F0000` 起——**两条相对调用同时落在各自段的同一相对位置关系上**，与 §1.2 的基址互相印证。

### 4.3 `0xd22cc8 → 0x04c33178`（postboot2；token `1.000`，margin `0.757`，size 196→196）

```
00d22cc8: push {r4,r5,r6,r7,lr}             04c33178: push {r4,r5,r6,r7,lr}
00d22cca: sub sp, #0x14                     04c3317a: sub sp, #0x14
00d22ccc: ldr r7, [pc, #0x324]              04c3317c: ldr r7, [pc, #0x208]
00d22cce: ldr r5, [pc, #0x314]              04c3317e: ldr r5, [pc, #0x1f4]
00d22cd0: movs r3, #0                        04c33180: movs r3, #0
00d22cd2: subs r2, r0, r7                   04c33182: subs r2, r0, r7
00d22cd4: movs r6, #6                       04c33184: movs r6, #6
00d22cd6: str r3, [sp]                      04c33186: str r3, [sp]
00d22cda: str r3, [sp, #4]                  04c3318a: str r3, [sp, #4]
00d22cdc: adds r5, #0x80                    04c3318c: adds r5, #0x80
00d22cde: cmp r0, r7                        04c3318e: cmp r0, r7
00d22ce0: beq #0xd22d2e                     04c33190: beq #0x4c331de
```

（两条 `ldr [pc,#…]` 的位移不同但语义相同：GX80 的字面量池离得更远，属重编译后的池布局差异，不是语义差异。）

其余 `high` 的构成（12 条合计）：**段基址行 2 条**（`0x920000→0x047f0000`、`0xd20000→0x04c30000`）；**掩码体逐字节相同 2 条**（`0x965712→0x0489619e`、`0x98b31e→0x047f83ae`，逐条反汇编核对：函数体逐指令一致，只有 `bl` 目标不同）；**32 B 掩码窗口唯一 1 条**（`0xf4d426→0x04e81786`）；**token 序列 7 条**（`0x95f46a/0x966d08/0x972e5a/0x98cc56/0xa2ff2c/0xa324d8/0xd22cc8`）。

## 5. 没匹配上的那批：规模、构成与原因

**61 行 = postboot1 50 + postboot2 11。** 按证据形态分：

| 类型 | 行数 | 说明 |
|---|---:|---|
| 函数入口（序言）但无 high/medium 证据 | 9 | token 相似度不够或 margin 太小（见下） |
| 函数内部地址 / 数据地址（patch / table / ref） | 52 | 32 B 掩码窗口不唯一或 <16 B 未屏蔽；整函数不相同 |

按 NOVA 使用面归类：

| 使用面（`users` 列） | REFUSE 行数 | 例子 |
|---|---:|---|
| `src/theme2_layout.inc` 布局 patch | 13 | `0xa58720`…`0xa5cd10` |
| `src/theme2.c`（表 / ref / call） | 10 | `0x93d5c4`、`0xb24218`、`0xb4affc` |
| `src/disp.c` + disp/HUD 测试（补丁点/表） | 15 | `0x964408`、`0x9721dc`、`0x972e68` |
| `src/pstyle.c`（样式表 patch） | 9 | `0xb4ed40`、`0xb5363a`、`0xb54ec0` |
| `src/natmenu.c` / `emu.py` 菜单钩子 | 3 | `0xa3c17c`、`0xa3c380`、`0xa578e4` |
| postboot2：`g9_folder.c` / `expo.c` / `opengate.c` / `emu.py` | 11 | `0xed9188`、`0x1037af4`、`0x1234566` |

**拒绝得对不对**——几个边界样本（都写在 TSV 的 evidence 里）：

- `0x95d144`：best token **0.959**，但 runner-up **0.895**，margin **0.064** < 0.15/0.10 → REFUSE（不能因为"0.959 挺高"就放行）。
- `0x95f53e`：两个候选 token 都是 **1.000**，margin **0** → REFUSE（重复序列，无法区分）。
- `0x93d5c4`（`theme2.c:167`）：best 0.850 → REFUSE。
- `0x964408`（`disp.c` 表/补丁点）：32/24/16 B 窗口都无命中，只有 12 B 命中——**12 B 不足以定论**，REFUSE。

这批的共同点是：GX9 把对应代码重编译/重排了（寄存器分配、内联、字面量池布局都变了），而这些表格里又塞满了绝对值指针；一旦逐字节或 token 序列不再唯一，就**没有任何一条证据能把它钉死**。按纪律，它们就是 `REFUSE`，不能拿"看起来像"的候选冒充 `high`。

## 6. 与其他通道的交叉检查

### 6.1 与 Ghidra 单通道映射（`out/postboot_map_ghidra.tsv`，73 行）的逐行对照

> 说明：这份表是并行通道在本次运行期间产出的（21:54），不是本报告生成的；把它当作独立证据来对账。

| 关系 | 行数 | 说明 |
|---|---:|---|
| 两通道都给出映射 | 10 | **目标站点 10/10 完全一致**（同一文件偏移），0 条冲突 |
| Ghidra 通道映射、本通道 `REFUSE` | 14 | 证据有两类：① 8–16 B 站点级字节相同（部分叠加 fastmatch medium）；② `out/hook_sites.tsv` 的助记符形状窗口 + 调用点唯一性（`0x970f78`、`0x97249c` 两条）。本通道要求整函数掩码哈希唯一或 ≥16 B/32 B 窗口唯一，故不放行。14 条为：`0x93d5c4, 0x93d5c8, 0x95d144, 0x95d148, 0x95f53e, 0x9622d4, 0x963f1c, 0x96402c, 0x964408, 0x96440c, 0x970f78, 0x97249c, 0x972e68, 0xa3c380` |
| 本通道 `high`、Ghidra 通道 `REFUSE` | 2 | `0x920000`、`0xd20000` 两个**段基址行**（Ghidra 侧只做字节搜索，段头 `LOAD` 字段是 RAM 指针、不逐字节相同，所以搜不到） |
| 两通道都映射但分档不同 | 4 | 均为 Ghidra `medium` / 本通道 `high`（`0x98b31e`、`0xa2ff2c`、`0xd22cc8`、`0xf4d426`）——站点一致，只是它更保守 |

**结论 1（站点层面）**：两个完全独立实现的通道，在 10 个共同映射上 **10/10 目标偏移一致**，这是对匹配结果的一次有效互证。

**结论 2（地址空间）**：Ghidra 表的 `dst` 列用的是**容器装载地址空间**（postboot1 基址 `0xC40000`、postboot2 `0x1080000`），本报告用的是**运行时/链接地址空间**（`0x047F0000` / `0x04C30000`）。两套地址对同一站点恰好相差常数 **`+0x3BB0000`**（例：`0x00c483ae + 0x3BB0000 = 0x047f83ae`）。GX9 侧按 §1.3 的字符串指针证据只有后者成立（`0xC40000` 作为基址命中 0/837）。**合并两路时，Ghidra 表的 dst 必须整体重定基，不能直接抄进运行时地址表。**

> 另：GX80 侧同理有"容器 ≠ 运行时"的偏移——容器 postboot1 `0xA60000` vs 运行时 `0x920000`（`−0x140000`），用 GX80 已知真值做对照：字符串指针命中在 `0x920000` 是 112 次，在 `0xA60000` 只有 15 次。这也说明容器 `load_addr` 不能当基址。

### 6.2 与 program 段各通道

| 通道 | 文件 | 与本批 73 个地址的交集 |
|---|---|---|
| 现有 GX9 汇总映射 | `out/gx9_port/gx9_addrmap_union.tsv`（917 行） | 73 行全部命中，但全部是 `REFUSE`，理由是 `data/other region: out of scope for code matching`——上一轮**主动把 postboot 排除在 code matching 之外**；本报告补的正是这个空缺 |
| program 批量 token | `out/batch_map.tsv`（261 行） | 0 |
| Ghidra 程序段配对 | `out/ghidra/xmatch_gx80_gx9.tsv`（50,202 行，仅 program） | 0（Ghidra 导出不含 postboot） |
| G9 桥接 | `out/g9/nova261_bridge.tsv`（261 行） | 0 |

**冲突结论**：在**目标站点/偏移**层面 **0 条冲突**；存在 14 条"它映射我拒绝"的覆盖差异（§6.1），以及一处**地址空间系统性差异**（`+0x3BB0000`，不修正就会把 `dst` 写错区间）。没有一条既有通道对本批地址给出过与本表不同的**站点**。

## 7. 复现

```bash
cd nova-gx9
# 基址复核：GX80 真值见 fwreloc.py:30 / emu.py:41,391；GX9 program 基址见 reports/gx9-mapping-status.md §2
python - <<'PY'
import json
for f in ('reports/gx80_toc.json','reports/gx9_toc.json'):
    d=json.load(open(f,encoding='utf-8'))
    for s in d['sections']:
        if s['name'] in ('program','postboot1','postboot2'):
            print(f, s['name'], hex(s['load_addr']), hex(s['size']))
PY
```

核心匹配例程（与本次运行同参数；完整脚本含留出验证，判据即 §2）：

```python
import sys, hashlib, collections, difflib
sys.path.insert(0, "kit")
import mapgen as M, bindiff as B

SEC = {"postboot1": (("out/gx80_dec/05_postboot1.bin", 0x920000),
                     ("out/gx9_dec/05_postboot1.bin",  0x047F0000)),
       "postboot2": (("out/gx80_dec/06_postboot2.bin", 0xD20000),
                     ("out/gx9_dec/06_postboot2.bin",  0x04C30000))}

def is_prologue(f):
    t = f.tokens[0] if f.tokens else ""
    return (t.startswith("push") or t.startswith("stmdb")) and "lr" in t

def masked_hash(data, base, f):
    blob = bytearray(data[f.start-base:f.end-base])
    for i in range(len(blob)-3):
        v = int.from_bytes(blob[i:i+4], "little")
        if base <= v < base+len(data): blob[i:i+4] = b"\0\0\0\0"
    return hashlib.sha1(bytes(blob)).digest()

# 对每个段：scan_functions(..., strict_close=True)，同 (size, masked_hash) 且双侧唯一 → high；
# 否则 bindiff.match_svcs 唯一 → high；否则全池 token ratio/margin 判 high/medium，其余 REFUSE。
```

运行环境：Python 3.14 + capstone；`strict_close=True`；留出抽样种子 `20261205`。

## 8. 交付边界

- 写入：`out/postboot_map.tsv`（73 行 + 表头）、`reports/postboot-match.md`（本文件）。
- 未改动：`out/gx80_dec/`、`out/gx9_dec/`、`kit/`、`port/`、`repo/`、`reports/gx80_toc.json`、`reports/gx9_toc.json` 及其它任何文件。
- `medium` 数量为 0：不是没有"0.90–0.97"的候选，而是它们要么 margin 不够（`0x95d144` 0.064），要么与更优候选并列（`0x95f53e`），按判据一律不许升格，宁可 `REFUSE`。
