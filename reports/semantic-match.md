# 语义匹配：用反编译 C 补 GX9 地址（NOVA-GX9）

> 2026-12-05 · 工具 `kit/semantic_match.py` · 产物 `out/semantic_map.tsv`、本报告
> 输入只读：`out/ghidra/gx80/`（21,212 个函数）、`out/ghidra/gx9_b3e8/`（21,968 个）、
> `out/ghidra/xmatch_gx80_gx9.tsv`、`out/gx9_port/gx9_addrmap_union.tsv`、
> `repo/developer/tools/port13/addrmap_v12_v13.tsv`
> 复现：`python kit/semantic_match.py --calibrate --holdout 300 --batch`（约 80 秒）

## 0. 结论先看

| 问题 | 结果 |
|---|---|
| 指纹在 77 个已知 high 映射上的校准（函数级 63 个） | **top-1 = 57/63 = 90.5 %**，top-3 = 61/63 = 96.8 % |
| high 档校准正确率（阈值定在观察精度 100 % 处） | **51/51 = 100 %**（Wilson 95 % 下界 0.930），其中无字节孪生的硬子集 **11/11** |
| 留出验证（5,937 exact 里随机 300，匹配时不用） | 找回 **296/300 = 98.7 %**（top-3 99.3 %）；high 档 285 条、**284 条正确 = 99.65 %**（Wilson 下界 **0.980**） |
| 184 个未定 `program_code` | **high 22 / medium 3 / REFUSE 159** |
| 剩下确实无法用语义匹配的 | **159 条**：44 条源地址不在任何 Ghidra 函数内、38 条是函数体内部补丁点、77 条函数级分数不够（含 3 条并列、1 条源是 thunk 别名） |
| 与其它独立通道的交叉核对 | 25 条非 REFUSE 里 13 条有独立意见，**12 条一致、1 条不一致**（人工看倾向本工具的答案，见 §6.4） |

**一句话**：C 语义指纹能补出 22 个 high（另有 3 个 medium），但它的主战场是"函数入口"；
184 个里有 82 个根本不是函数入口（44 个在函数外、38 个在函数体内部），这一层**函数级 C 无法定**，
必须 REFUSE——不是调参问题，是证据类型不匹配。

## 1. 输入与地址口径

| 项 | 值 | 来源 |
|---|---|---|
| GX80（源） | 21,216 个函数，**基址 `0x00020000`**，反编译 21,212（4 个无 C） | `out/ghidra/gx80/functions.json` |
| GX9（靶） | 21,971 个函数，**基址 `0x03E80000`**，反编译 21,968（3 个无 C） | `out/ghidra/gx9_b3e8/functions.json` |
| Ghidra `thunk` 条目 | GX80 595 个、GX9 375 个；**GX9 侧从候选池剔除** | `functions.json` 的 `thunk` 字段 |
| 待解地址 | `addrmap_v12_v13.tsv` 中 `region == program_code` 且 union 判 REFUSE 的 **184** 个；源地址用 **v13** 列 | — |
| 已知 high（校准集） | union 里 77 个 | `gx9_addrmap_union.tsv` |

口径说明（两条都已经在项目里被独立验证过，本模块直接沿用，不重新发明）：

1. **GX9 基址是 `0x03E80000`**，不是 `0x04000000`。`out/ghidra/gx9`（基址 0x04000000）是早期误导，本模块**不使用**它；
   `out/ghidra/gx9_b3e8/functions.json` 的地址与 union 里 77 个已确认 GX9 地址**逐个命中**。
2. **thunk 条目是别名不是独立实现**：GX9 的 `thunk_FUN_x` 文件里是**目标函数的完整 C 体**。
   如果把 thunk 留在候选池，任何函数都能在 thunk 上拿 1.000 分，映射到的是一个跳转桩地址。
   已确认的 77 个 GX9 目标**没有一个是 thunk**，所以 GX9 候选池剔除全部 375 个 thunk（21,968 → 21,593）。

## 2. 方法

### 2.1 语义指纹（每条函数六组通道 + 两个"精确形状"标记）

从 Ghidra 导出的 C 文本解析，不碰指令字节：

| 通道 | 内容 | 为什么 |
|---|---|---|
| `struct` | 语句数、`if`/`case`/循环数、调用点数、局部变量数、参数个数、返回类型、函数体大小、**调用者数** | 重编译后控制流形状与规模最稳定 |
| `imm` | 立即数多重集（`0xffffffee` 这类 RTOS 错误码、`0x1c/0x18/0x120` 这类结构体偏移、位掩码）。**落在本镜像代码地址区间内的常量被剔除**（它们是重定位噪声，不是语义） | GX80 与 GX9 是同一 RTOS，错误码/偏移是强指纹 |
| `callee` | 被调者集合，经已知 `GX9→GX80` 映射归一化后比较；**只比较能命名的边**（没映射到的是"不知道"，不是"不一致"），并按可识别边数做置信缩放 | 调用图是跨编译器的稳定信号 |
| `caller` | 调用者集合（`functions.json` 不含调用者列表，由全部函数的 `callees` 反推），同样经已知映射归一化；用 **precision × 置信度** 计分 | 两个语义完全相同的孪生函数，靠"谁在调它"区分（§3.3 实证） |
| `str` | 字符串字面量集合 | 字符串几乎不变 |
| `tok` | C 词法流：`param_1→P`、`iVar1/piVar2/auStack_30→V`、`FUN_x→FUN`、`DAT_x→DAT`、`0x...→IMM`、字符串→`STR`，再取 **3-gram shingle**，IDF 加权 | 变量名归一化后，重编译的函数 token 流高度相似 |
| `tok_exact` / `imm_exact` | 归一化 token 流完全相同 / 常量多重集完全相同 | 命中时加 0.04 / 0.03 加成 |

打分：各通道 IDF 加权多重集 Jaccard（`imm`/`str`/`callee`）或 precision×置信（`caller`），
按可用通道**重新归一化**加权平均；缺失通道不惩罚（"没有证据"≠"证据相反"）。
权重（在校准集上定的，见 §3.4）：

```
tok 0.40 · imm 0.20 · callee 0.12 · caller 0.14 · str 0.04 · struct 0.10
```

> `imm` 刻意不做主导：实测同一函数在 GX9 上结构体字段搬过家
> （GX80 `DAT_x+0xa98` → GX9 `DAT_y+0xfd0`，见 §3.3 的 `0x21756a`），
> 常量不同不等于函数不同；常量只在"近重复函数群"里起区分作用。

### 2.2 候选生成（不做 21k×21k 全量比较）

GX9 侧建三张倒排表：`tok` shingle、`imm`、`str`（df ≤ 6000 才入表）。
候选生成时把源函数命中累加（`str` 权重 ×25、`imm` ×2、`tok` ×1），取前 **420** 个候选再精确打分。
校准集上**候选召回 62/63 = 98.4 %**（唯一漏的是 `0x2b5482`，它的真值是 10 B 的小函数，没进 420 候选）。

### 2.3 置信度与 one-to-one

- `margin = 最高分 − 次高分`；**最高分并列 ≥2 个时候 margin=0**（并列即歧义，直接 REFUSE）。
- 决策（`class` 只有 high / medium / REFUSE）：

```
high    score ≥ 0.65  且  margin ≥ 0.10  且  support ≥ 2  且  无并列
medium  score ≥ 0.55  且  margin ≥ 0.05  且  support ≥ 2  且  无并列
REFUSE  其余
support = tok≥0.6, imm≥0.6, callee≥0.6, caller≥0.6, str≥0.9, tok_exact, imm_exact, str_exact 中有几条成立
```

- **one-to-one 强制**：同一个 GX9 地址被两个源函数认领 → 全部 REFUSE；
  与已确认的 77 个 high 目标冲突 → REFUSE。本次 184 个里**实际触发 0 次**：
  过程中出现过两组"3 个源指向同一 GX9 函数"（→`0x042d8ffa`、→`0x042de734`），
  但每组只有 1 条过了阈值，另外 4 条在分数阶段就已 REFUSE（见 §6.1 第 16 行）。
  one-to-one 是最后一道闸，不是主要判据。

## 3. 校准（77 个已知 high）

### 3.1 校准集构成

| 项 | 数量 | 说明 |
|---|---:|---|
| union 已知 high | 77 | 其中 50 条有 Ghidra exact 证据、27 条只来自 token/G9 通道 |
| **可做函数级校准** | **63** | 源地址是 GX80 函数入口，且真值落在 GX9 函数表里 |
| 跳过 | 14 | 源地址不是函数入口（4 interior + 5 不在任何函数内）；或真值不是 GX9 函数入口（5 条，token 通道在函数中点匹配的） |

跳过明细（不硬凑）：`0x33c68 0xef136 0xffffe 0x100010`（源 interior）、
`0xd0516 0xd55ae 0x106122 0x106126 0x2da8a6`（源不在函数内）、
`0x3a46d2 0x3a5d84 0x3b1fba 0x3b47d8 0x3b81aa`（真值不在 GX9 函数表）。

### 3.2 区分度

| 指标 | 数值 |
|---|---|
| top-1 命中 | **57/63 = 90.5 %** |
| top-3 命中 | **61/63 = 96.8 %** |
| 无字节孪生的硬子集 top-1 | **14/19 = 73.7 %** |
| 候选召回（真值在 420 候选内） | 62/63 = 98.4 % |

top-1 的 6 个错例，**全部**被 margin 挡在 high 之外：

| v13 | 真值 | 本工具 top-1 | score | margin | 错因 |
|---|---|---|---|---|---|
| `0x020bb2` | `0x0421b08a` | `0x0421aebe` | 0.826 | 0.079 | 真值是 `exact-multi` 重复函数之一，另一个副本 C 完全相同 |
| `0x0d08f6` | `0x0406117a` | `0x040611b6` | 0.887 | 0.022 | 相邻 0x3c 字节的邻居函数，Ghidra 边界与 token 通道不一致 |
| `0x28130e` | `0x041af3a4` | `0x041af34c` | 1.000 | **0.000** | 两个候选完全并列（`ties=2`） |
| `0x2b5482` | `0x041afe5e` | `0x03fb8990` | 0.776 | 0.002 | 真值是 10 B 的小函数，没进 420 候选（检索漏召回） |
| `0x2b582c` | `0x042c2204` | `0x03f783e8` | 0.924 | **0.000** | 9 个候选完全并列（克隆桩） |
| `0x2e9e5a` | `0x041eb1b2` | `0x040d5bf0` | 1.000 | 0.040 | 有两个 C 完全相同的 GX9 克隆，token 通道选了另一个 |

**判据**：high 档只认 `margin ≥ 0.10`。这 6 个错例的 margin 分别 0.079 / 0.022 / 0 / 0.002 / 0 / 0.040，
**全部 < 0.10**；这是阈值真正起作用的地方，score 只是第二道闸。

### 3.3 两个实证（权重与通道设计的依据）

**`caller` 通道救回孪生**：`0x2e824`（GX80，26 个调用者）在 GX9 有两个 C 几乎相同的孪生
`0x040e8fac`（25 个调用者）与 `0x041d4de8`（39 个调用者）。两边 C 的 `tok` 差 0.011，
没有 `caller` 时（早期配置）margin 只有 0.004–0.007，两个孪生分不开。加上 `caller` 后：

| GX9 候选 | 可识别调用者 | 与源调用者交集 | precision | 总分 |
|---|---:|---:|---:|---:|
| `0x040e8fac` | 6 | **6** | **1.00** | 0.911 |
| `0x041d4de8` | 6 | 2 | 0.33 | 0.807 |

margin 从 ~0.005 变为 0.104，才敢判 high。姊妹函数 `0x2eb70`（40 个调用者）反向着落到 `0x041d4de8`，
两条互相印证（§6.1 第 2、3 行）。

**`imm` 不能主导**：`0x21756a`（26 B）与 `0x041550a6`（26 B）归一化 token 流**完全相同**，
但源里是 `*(int *)(DAT_00217840 + 0xa98)`、靶里是 `*(int *)(DAT_04155380 + 0xfd0)`——
同一个函数，GX9 把结构体字段从 `0xa98` 搬到了 `0xfd0`。`imm=0.355`，若把 `imm` 提到 0.26 权重
（早期配置），用同一组通道值算出来 score 会从 0.732 掉到 ~0.675，离 high 阈值只剩 0.025；
降到 0.20 后 score=0.732、margin=0.252，判 high（batch-map 独立给 1.000 ratio 佐证）。
这就是 `imm` 权重取 0.20 而不是更高的原因。

### 3.4 校准曲线（high 档：T = score 阈值，M = margin 阈值，support ≥ 2，无并列）

| T | M | 接受 | 正确 | 精度 | Wilson 95% 下界 | 硬子集接受 | 硬子集正确 | 覆盖率 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **0.65** | **0.10** | **51** | **51** | **1.000** | 0.930 | **11** | **11** | 0.810 |
| 0.70 | 0.12 | 48 | 48 | 1.000 | 0.926 | 10 | 10 | 0.762 |
| 0.75 | 0.08 | 51 | 51 | 1.000 | 0.930 | 11 | 11 | 0.810 |
| 0.75 | 0.15 | 47 | 47 | 1.000 | 0.924 | 9 | 9 | 0.746 |
| 0.80 | 0.10 | 49 | 49 | 1.000 | 0.927 | 9 | 9 | 0.778 |
| 0.84 | 0.10 | 46 | 46 | 1.000 | 0.923 | 7 | 7 | 0.730 |
| 0.90 | 0.10 | 36 | 36 | 1.000 | 0.904 | 3 | 3 | 0.571 |

- 观察精度在 **T ≥ 0.65 且 M ≥ 0.10** 的扫描范围内都是 1.000，所以阈值取"能保住 100 % 的最低点"：
  **score ≥ 0.65、margin ≥ 0.10、support ≥ 2**。再往下压 score（< 0.65）校准集几乎不再多收
  （最低的正确分数是 0.678），只会给未标注的 184 带进低分风险；真正危险的是**放宽 margin**——
  M 降到 0.079 以下就会开始收进那条 margin 0.079 的错例。所以 margin 卡在 0.10，score 放到 0.65。
- 63 个样本的 Wilson 下界只能到 0.930——统计上不可能用 63 条证明"≥97 %"；
  **≥97 % 的置信靠留出验证（n=300，Wilson 0.980）**，见 §4。
- medium 档（0.55 / 0.05 / 2）在校准集上是 **2/3 = 66.7 %**。它只是"可人工复核的候选"，
  不能当自动档用，本报告和 TSV 里都按这个定位写。

## 4. 留出验证（300 个 exact 配对盲测）

做法：从 `xmatch_gx80_gx9.tsv` 的 **5,937 个 `exact` 配对**里用种子 `20261205` 随机抽 300 个，
**先把这 300 个源函数从 `rev_map`（调用图归一化用的已知映射）里剔除**，再做盲匹配。
校准用的 77 个已知对与这 300 个不重叠。

| 指标 | 数值 |
|---|---|
| 留出样本 | 300 |
| top-1 找回 | **296 / 300 = 98.7 %** |
| top-3 找回 | 298 / 300 = 99.3 % |
| high 档接受 | **285** |
| high 档正确 | **284 → 精度 99.65 %**（Wilson 95 % 下界 **0.980**，≥ 97 %） |
| medium 档接受 | 9（8 正确，88.9 %） |
| REFUSE | 6 |

> 留出集是"有 exact 孪生"的易样本，主要用来证明**高精度不是校准集过拟合**；
> 4 个 top-1 丢失本报告没有逐条归因（不猜），真正困难的 184 个见 §6。

## 5. 184 个未定地址：结果

### 5.1 总分布

| class | 数量 | 占 184 |
|---|---:|---:|
| **high** | **22** | 12.0 % |
| **medium** | **3** | 1.6 % |
| REFUSE | 159 | 86.4 % |

按"源地址是什么"拆开（这是关键：语义方法只能作用在函数入口上）：

| 源地址类型 | 数量 | high | medium | REFUSE |
|---|---:|---:|---:|---:|
| **函数入口**（Ghidra 函数表精确命中） | 102 | **22** | 3 | 77 |
| 函数体内部（补丁/引用点，非入口） | 38 | 0 | 0 | 38 |
| 不在任何 Ghidra 函数内（gap/未分析代码） | 44 | 0 | 0 | 44 |

### 5.2 REFUSE 的原因分解（159 条）

| 原因 | 数量 | 说明 |
|---|---:|---|
| 源地址不在任何 Ghidra GX80 函数内 | 44 | 地址落在两个函数之间的空隙/未分析区，函数级 C 无从谈起 |
| 源地址在函数体内部 | 38 | 其中 **8 条**的"所属函数"能达到 high 级（evidence 里写 `would be high`），但**站点偏移无法由函数级 C 证明**，仍判 REFUSE；另外 30 条连所属函数都匹配不动 |
| 函数入口但分数不够 | 73 | 主要是 16–70 B 的叶子函数：token/常量与多个克隆并列，或 `imm` 被地址归一化后无区分度 |
| 顶部并列（ties>1，margin=0） | 3 | 例：`0x2b5ba6` 有 12 个候选 C 完全相同 |
| 源地址是 thunk 别名 | 1 | `0x000e3c32`：Ghidra 把目标函数体复制到 thunk 名下，匹配到的是目标函数而不是 thunk |

> 159 条 REFUSE 里有 **12 条**的 top-1 与独立通道（batch-map 的 high/medium）**完全一致**：
> 6 条是函数入口（分数/support 不够），6 条是函数内部点（batch-map 在站点级匹配成功，
> 本工具的"所属函数"答案与它一致，但站点偏移仍需指令级证据）。按"不猜"原则仍判 REFUSE（见 §6.4）。

### 5.3 medium 档（3 个）

| v13 | GX9 | score | margin | 说明 |
|---|---|---|---|---|
| `0x00278454` | `0x0004182808` | 0.849 | 0.062 | 16 B，`tok_exact`，但 3 个候选几乎并列 |
| `0x002fb912` | `0x00040fde44` | 0.574 | 0.053 | 12 B，`imm_exact` 但 token 只有 0.251 |
| `0x003cf5e0` | `0x00042f383c` | 0.552 | 0.145 | 266→350 B，调用者 precision 1.0，但 token 0.664 |

medium 档在校准集 2/3、留出集 8/9（合并 10/12），**只能作为人工复核候选，不要直接进构建**。

## 6. high 档明细（22 条）

### 6.1 清单（按 score 排序，top-20；第 21、22 条见下）

| # | GX80 v13 | size | GX80 C 签名首行 | GX9 addr | size | GX9 C 签名首行 | score | margin |
|---|---|---|---|---|---|---|---|---|
| 1 | `0x00030fec` | 56 | `undefined4 FUN_00030fec(int param_1)` | `0x00041b1dac` | 334 | `undefined4 FUN_041b1dac(int param_1)` | 0.918 | 0.292 |
| 2 | `0x0002e824` | 58 | `undefined4 FUN_0002e824(int param_1,undefined4 param_2)` | `0x00040e8fac` | 58 | `undefined4 FUN_040e8fac(int param_1,undefined4 param_2)` | 0.911 | 0.104 |
| 3 | `0x0002eb70` | 58 | `undefined4 FUN_0002eb70(int param_1,undefined4 param_2)` | `0x00041d4de8` | 58 | `undefined4 FUN_041d4de8(int param_1,undefined4 param_2)` | 0.910 | 0.104 |
| 4 | `0x002b0574` | 14 | `undefined4 FUN_002b0574(void)` | `0x00041b016a` | 14 | `undefined4 FUN_041b016a(void)` | 0.909 | 0.281 |
| 5 | `0x00243cae` | 178 | `int FUN_00243cae(uint param_1,uint param_2,undefined4 param_3,int param_4)` | `0x000412c6de` | 178 | `int FUN_0412c6de(uint param_1,uint param_2,undefined4 param_3,int param_4)` | 0.908 | 0.354 |
| 6 | `0x000e36c6` | 1342 | `void FUN_000e36c6(undefined4 *param_1)` | `0x000403b572` | 1340 | `void FUN_0403b572(undefined4 *param_1)` | 0.882 | 0.417 |
| 7 | `0x00317850` | 220 | `int FUN_00317850(undefined4 *param_1,int param_2,int param_3,int param_4)` | `0x0004209a2c` | 222 | `int FUN_04209a2c(undefined4 *param_1,int param_2,int param_3,int param_4)` | 0.865 | 0.339 |
| 8 | `0x000f9fb2` | 186 | `void FUN_000f9fb2(undefined4 param_1,int param_2,uint *param_3)` | `0x000402fe72` | 186 | `void FUN_0402fe72(undefined4 param_1,int param_2,uint *param_3)` | 0.849 | 0.503 |
| 9 | `0x0002ea1c` | 402 | `undefined4 FUN_0002ea1c(int param_1,undefined4 param_2,undefined4 *param_3)` | `0x00040ddd3c` | 402 | `undefined4 FUN_040ddd3c(int param_1,undefined4 param_2,undefined4 *param_3)` | 0.839 | 0.124 |
| 10 | `0x000e31d2` | 206 | `undefined4 FUN_000e31d2(int *param_1)` | `0x000403baee` | 172 | `undefined4 FUN_0403baee(int *param_1)` | 0.818 | 0.493 |
| 11 | `0x000307ce` | 70 | `undefined4 FUN_000307ce(int param_1,undefined4 param_2,int param_3)` | `0x00040ddf52` | 70 | `undefined4 FUN_040ddf52(int param_1,undefined4 param_2,int param_3)` | 0.818 | 0.203 |
| 12 | `0x002d1d28` | 42 | `int FUN_002d1d28(int param_1)` | `0x00040b3efa` | 44 | `int FUN_040b3efa(int param_1)` | 0.815 | 0.228 |
| 13 | `0x000be23e` | 64 | `undefined4 FUN_000be23e(void)` | `0x000400ea88` | 74 | `undefined4 FUN_0400ea88(void)` | 0.784 | 0.260 |
| 14 | `0x0039ad3c` | 16 | `void FUN_0039ad3c(ushort param_1,short param_2,undefined1 param_3)` | `0x00042715ba` | 16 | `void FUN_042715ba(ushort param_1,short param_2,undefined1 param_3)` | 0.773 | 0.273 |
| 15 | `0x003859c8` | 94 | `void FUN_003859c8(undefined1 param_1)` | `0x0004273788` | 94 | `void FUN_04273788(undefined1 param_1)` | 0.763 | 0.330 |
| 16 | `0x003ced76` | 68 | `void FUN_003ced76(void)` | `0x00042de734` | 68 | `void FUN_042de734(void)` | 0.741 | 0.284 |
| 17 | `0x0021756a` | 26 | `undefined4 FUN_0021756a(int param_1)` | `0x00041550a6` | 26 | `undefined4 FUN_041550a6(int param_1)` | 0.732 | 0.252 |
| 18 | `0x002df20a` | 46 | `void FUN_002df20a(void)` | `0x000420e21a` | 44 | `void FUN_0420e21a(void)` | 0.709 | 0.332 |
| 19 | `0x002ca8ba` | 276 | `uint FUN_002ca8ba(undefined4 param_1,undefined4 param_2,int param_3,undefined4 param_4)` | `0x00040dd970` | 286 | `uint FUN_040dd970(undefined4 param_1,undefined4 param_2,int param_3,undefined4 param_4)` | 0.690 | 0.364 |
| 20 | `0x00294bba` | 42 | `undefined4 FUN_00294bba(int param_1,undefined4 param_2)` | `0x00041a7d1c` | 56 | `undefined4 FUN_041a7d1c(int param_1,undefined4 param_2)` | 0.689 | 0.345 |

第 21、22 条（超出 top-20）：

| # | GX80 v13 | size | GX80 C 签名首行 | GX9 addr | size | GX9 C 签名首行 | score | margin |
|---|---|---|---|---|---|---|---|---|
| 21 | `0x002b5a76` | 188 | `undefined4 FUN_002b5a76(int param_1,uint param_2,undefined1 param_3,int param_4)` | `0x000406c47c` | 214 | `undefined4 FUN_0406c47c(int param_1,uint param_2,undefined4 param_3,int param_4)` | 0.667 | 0.302 |
| 22 | `0x002b5866` | 158 | `void FUN_002b5866(int param_1,uint param_2,int param_3)` | `0x000406c2b2` | 212 | `void FUN_0406c2b2(int param_1,uint param_2,int param_3)` | 0.665 | 0.361 |

> 签名首行取的是 Ghidra `.c` 文件里的函数定义行（注释已剥离），可逐条对照。
> 全部 22 条的 `evidence` 列在 `out/semantic_map.tsv`，含六组通道（有值的那些）的分数与 support。
>
> 表里 `0x30fec 56 B → 0x41b1dac 334 B` 不是笔误：GX9 侧 Ghidra 把一段 unreachable block
> 并进了函数边界（文件头有 `Removing unreachable block` 警告），所以 `size` 字段虚高；
> 两边**反编译 C 都是 84 行、C 体逐行一致**，`tok=1.000`、`imm=1.000`、调用者 precision 1.00，
> 判 high 的依据是 C 而不是 size。其余 high 的 size 差大多在 ±10 % 内；
> 少数因边界/接口扩展到 +15~35 %（`0x000be23e` 64→74、`0x00294bba` 42→56、
> `0x002b5a76` 188→214、`0x002b5866` 158→212），这些条目的依据是 token/常量/调用图，
> 不是 size（`size` 只占 `struct` 通道的一部分）。

### 6.2 目标唯一性

22 个 high 的 GX9 目标**互不相同**（22/22 唯一），且与已确认的 77 个 high 目标**零重叠**。
3 个 medium 的目标也唯一。这条不是事后挑的：one-to-one 是 `run_batch()` 的内建步骤
（见 `kit/semantic_match.py`），冲突会直接把双方都降为 REFUSE。

### 6.3 两个"孪生"案例（说明 high 不是靠运气）

**`0x2e824` / `0x2eb70` → `0x040e8fac` / `0x041d4de8`（互为一对）**

| 项 | `0x2e824` | `0x2eb70` | `0x040e8fac` | `0x041d4de8` |
|---|---:|---:|---:|---:|
| 函数体 | 58 B | 58 B | 58 B | 58 B |
| 调用者 | 26 | 40 | 25 | 39 |
| 错误码 | `0xffffffee / 0xffffffe7 / 0xffffffd6 / 0xffffffce` | 同左 | **同左** | **同左** |
| `caller` precision | — | — | **1.00** | 0.33 |

两条 GX80 函数互为"检查条件取反"的姊妹（`iVar3 != 0` vs `iVar3 == 0`），
在 GX9 的对应关系也正好互换——两对答案互相约束，不可能是同一个错误的两种说法。

**`0x2b5a76` → `0x0406c47c`（唯一一条交叉核对不一致，人工看过）**
两边的错误码 `2 / 4`、`0x14` 上限、`param_1 != 0/1`、`param_2 < 0xe`、`*0xf` 数组下标全部一致；
GX9 版多了一个 `param_1 != 2` 检查和栈结构体，属于重编译/接口扩展。
G9 桥给的是 `0x0406c618`（相差 0x19c，是另一个函数）。**倾向本工具的答案**，但按"不证不立"，
把这条不一致如实写在这里，不因为它是我出的就抹掉。

### 6.4 与独立通道的交叉核对

交叉核对只读以下产物，**不参与打分**：
`out/batch_map.tsv`（token/字节通道）、`out/g9/nova261_bridge.tsv` 与 `out/g9/gx80_to_gx9.tsv`（G9 桥）。

| 项 | 数量 |
|---|---:|
| 25 条非 REFUSE | 25 |
| 其中至少一个独立通道给出意见 | 13 |
| **一致** | **12**（92.3 %） |
| 不一致 | 1（`0x2b5a76`，见 §6.3，人工倾向本工具） |
| 无独立意见（其它通道全 REFUSE） | 12 |

反向：**12 条本工具判 REFUSE 的地址，top-1 与 batch-map 的 high/medium 答案完全一致**
（6 条是函数入口：`0x0be56e`、`0x21052e`、`0x292be0`、`0x2d36e0`、`0x39de7c`、`0x3ad0d4`；
6 条是函数内部点：`0xa355c`、`0xbe240`、`0xd2002`、`0xe3762`、`0xe3b52`、`0xe3b56`）。
也就是说：**入口地址的排序没问题，是置信度门槛把它们挡在外面**。
如果项目愿意接受 batch-map 的 high 作为第二来源，其中 6 条入口可以合并
（合并后 184 个里 high 约 22+6=28 条；但那是"两通道一致"，不属于本报告单独的高档声明）。
另外 6 条内部点即使合并了地址，也仍缺"站点偏移"证据。

## 7. 局限与"确实无法用语义匹配"的部分

1. **函数入口之外的地址（82/184）**：
   - 44 条不在任何 Ghidra 函数内——Ghidra 没把它们当代码，C 都没有，语义方法无能为力；
   - 38 条在函数体内部（补丁/引用点）——可以给出"所属函数"的 GX9 对应（在 evidence 里），
     但**站点偏移**需要指令级对齐；这类地址正是 token/字节方法失败的那批，函数级 C 不提供新证据。按铁律 REFUSE。
2. **77 条入口地址分数不够**：中位数 70 B（39/77 ≤ 70 B、52/77 ≤ 100 B，最长 1044 B）。
   这类小函数在 GX9 常有多个 C 高度相似甚至完全相同的副本（3 条是严格并列、`margin=0`），
   或者常量被地址归一化后失去区分度。只有调用图能区分，而这些小函数的调用者大多也没被映射
   （`rev_map` 5,714 条已知边）。
3. **源是 thunk 的 1 条**：C 体是目标函数的副本，匹配结果会指向目标函数而不是 thunk，语义上不成立。
4. **校准样本量**：63 条函数级样本的 Wilson 下界只能到 0.930；"≥97 %"的置信来自 300 条留出
   （Wilson 0.980）。两者都要看，不能只引用一个。
5. **medium 不可自动使用**：校准 2/3、留出 8/9，只能作为人工复核候选。
6. **本工具不做"猜测性兜底"**：没有候选、并列、目标被占、源不是函数入口——一律 REFUSE 并在 evidence 说明原因。

## 8. 复现

```bash
cd nova-gx9
# 全部（校准 + 留出 + 184 批处理），约 80 秒
python kit/semantic_match.py --calibrate --holdout 300 --batch

# 只看校准与阈值曲线
python kit/semantic_match.py --calibrate

# 单点诊断：打印 top-12 候选的各通道分数
python kit/semantic_match.py --probe 0x2e824
```

`--hi` / `--med` 可覆盖阈值（默认 `0.65,0.10,2` / `0.55,0.05,2`）。
输出 `out/semantic_map.tsv` 列固定：`v12	v13	gx9_addr	class	score	margin	evidence`。

## 9. 产物与只读输入清单

**写的文件（只有这三处）**

| 文件 | 内容 |
|---|---|
| `kit/semantic_match.py` | 本工具（1,037 行，含 `--calibrate/--holdout/--batch/--probe`） |
| `out/semantic_map.tsv` | 184 行：22 high + 3 medium + 159 REFUSE |
| `reports/semantic-match.md` | 本报告 |

**只读输入**

| 文件 | 用途 |
|---|---|
| `out/ghidra/gx80/functions.json` + `*.c` | 源侧函数表与反编译 C（21,212） |
| `out/ghidra/gx9_b3e8/functions.json` + `*.c` | 靶侧函数表与反编译 C（21,968，基址 0x03E80000） |
| `out/ghidra/xmatch_gx80_gx9.tsv` | 候选图归一化的已知边（5,937 exact + 77 known，扣掉留出 300 → 5,714） |
| `out/gx9_port/gx9_addrmap_union.tsv` | 77 个已知 high / 184 个待解 |
| `repo/developer/tools/port13/addrmap_v12_v13.tsv` | 待解地址清单（`program_code`，源用 v13） |
| `out/batch_map.tsv`、`out/g9/*.tsv` | 仅用于 §6.4 交叉核对，**不参与打分** |

未使用：`out/masked_anchors.json`（已证明混入大量数据碎片，且本工具候选池只取 Ghidra 确认函数表）。
