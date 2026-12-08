# NOVA-GX9 · 调用图锚点传播（caller-vote anchor propagation）

> 2026-12-06 · 角色：调用图锚点传播（anchor-propagate）
> 只读输入：`out/gx9_port/gx9_addrmap_final.tsv`、`out/ghidra/{gx80,gx9_b3e8}/{functions.json,edges.tsv}`、
> `out/ghidra_pb/{gx80,gx9}_pb{1,2}/{functions.json,edges.tsv}`、`out/ghidra/xmatch_gx80_gx9.tsv`、
> `out/ghidra_pb/xmatch_pb{1,2}.tsv`、`out/{batch_map,code_tail,semantic_map,tablehandlers_map,postboot_map,postboot_map_ghidra,postboot_deep}.tsv`、
> `out/code_resume.tsv`、`out/gx80_dec/*`、`out/gx9_dec/*`、`repo/developer/tools/port13/addrmap_v12_v13.tsv`。
> **只写出**：`out/anchor_map.tsv`、`reports/anchor-propagate.md`。其它文件未改；分析脚本全部在工程外。

**输入快照（本次计算的实际版本）**

| 文件 | sha256 | 说明 |
|---|---|---|
| `out/gx9_port/gx9_addrmap_final.tsv` | `eb17832f6513eeb88da5b2e4b3de9ae6ca4f686e5483eb58834b0d0f3071c8f3` | 2026-12-06 08:11:16 版：high 267 / medium 67 / REFUSE 580 |
| `out/code_resume.tsv` | `0e81f54c5ab49b9328aff90f637e0279f78b4fb8d150fefdb9bb0ef48a58824b` | 2026-12-06 07:47 版：REFUSE 161 / high 29 / single 21（代码区 REFUSE 94、postboot 38） |

两个文件在计算时与工程内逐字节一致。若 final 表之后又被合并，锚点结果需按新版本重跑（脚本可重放）。

---

## 0. 一页纸

| 项 | 结果 |
|---|---|
| 种子池（函数级，program） | **5,997** 对唯一 GX80→GX9 函数：final high/single 参与 **104** 对、其它函数级表 **100** 对、`xmatch` exact 1:1 **5,936** 对（通道间有重叠）；13 对因跨表冲突被丢弃 |
| 候选（≥3 票） | 15,219 个未映射函数里 **246** 个有 ≥3 个已映射调用者；种子池上判出 **198**（82 high / 116 medium），迭代再补 4 个 |
| **新增锚点** | **642**（program 202 + postboot 440）= **294 high / 348 medium** |
| 留出验证（6 组） | 共隐藏 **2,340** 个函数，找回 **270** 个，**正确 270 = 100.0 %** |
| 留出验证找回率 | program 21–26 %，postboot 9–14 %；6 组合计 **11.5 %**（§3.3：这是"已映射调用者 ≥3"的图结构上限，不是调参） |
| 重判 code 94 条 | **1 条**由"无锚点"变 **medium**（`0x000294618 → 0x041868b8`；final medium + 调用者投票两条独立通道）；**0 条 high**；93 条不变 |
| 重判 postboot 38 条 | **0 条**（13 条不在任何函数里，24 条宿主仍无锚点，1 条是已有 medium 锚点） |
| 仍 REFUSE | **131 条**（code 93 + postboot 38）；另 1 条 code 记 medium（非门禁级） |

**一句话结论**：调用者投票本身可靠（留出验证 **270/270 = 100.0 %**），但它救不了这 132 条——这些站点所在的 **56** 个宿主函数，
**305 条调用边里只有 20 条来自已映射函数（6.6 %）**，283 条来自"连 xmatch 都匹配不上"的改动函数，另有 **9** 个宿主**根本没有调用者**。
投票没有可用的第一跳，锚点传播在这片区域没有起点。这是 code-resume "宿主函数两侧都没有任何锚点"结论的定量确认。

---

## 1. 方法

### 1.1 地址口径

| 区段 | 运行时基址 | Ghidra 导出基址 | 换算 |
|---|---|---|---|
| GX80 program | `0x00020000` | `0x00020000` | 相同 |
| GX9 program | `0x03E80000` | `0x03E80000` | 相同 |
| GX80 postboot1 / 2 | `0x00920000` / `0x00D20000` | `0x00A60000` / `0x00E60000` | Ghidra = 运行时 `+0x140000` |
| GX9 postboot1 / 2 | `0x047F0000` / `0x04C30000` | `0x00C40000` / `0x01080000` | Ghidra = 运行时 `-0x3BB0000` |

`v13` 一律写 GX80 V1.3 运行时地址；`gx9_addr` 一律写 GX9 V1.5 运行时地址（postboot 行也一样）。
postboot 的 v1.2→v1.3 delta 在 `addrmap_v12_v13.tsv` 的 73 条 postboot 行里全是 `+0x0`，故 postboot 行 `v12=v13`。
program 行的 `v12` 用同表"最近前驱段 delta"推导（留一验证 **861/874 = 98.5 %**），推不出的 2 行写 `0x00000000` 并在 evidence 注明。

### 1.2 种子池

任务指定 `gx9_addrmap_final.tsv` 的 high/single 为种子。该表 917 行里只有 **117 行**两侧都正好是 Ghidra 函数入口
（其余是 BL 站点 / 数据 / 指针）。只用这 117 个：21,099 个未映射函数里只有 **19** 个有 ≥3 个已映射调用者，最终只有 **9** 个锚点；
隐藏 100 个后只剩 17 个种子，留出验证无法进行。因此种子池按**同一验收口径**扩展（下表通道间有重叠）：

| 通道 | 说明 | 参与种子对 |
|---|---|---:|
| `gx9_addrmap_final` high/single | 任务指定；`region=program_code` 且两侧都是函数入口 | 104 |
| `batch_map` / `code_tail` / `semantic_map` / `tablehandlers_map` / `gx9_addrmap_union` high/single | 项目里已接受、同为函数级 | 100 |
| `xmatch_gx80_gx9.tsv` `class=exact` | Ghidra 归一化 C 体 + 大小完全相同且两侧唯一（独立通道） | 5,936 |
| **去重去冲突后合计** | | **5,997** |

冲突处理（不猜）：同一 GX80 函数被投到不同 GX9 函数 → 整对丢弃（6 个）；两个 GX80 函数投到同一 GX9 函数 → 丢弃（7 个）。
postboot 同法：`postboot_map` / `postboot_map_ghidra` high/single + `xmatch_pb1/pb2` exact = **2,367 (pb1) + 5,269 (pb2) = 7,636** 对。

### 1.3 投票定义

对未映射的 GX80 函数 F：

```
M(F) = { c | c 是 F 的调用者, 且 c 已映射 }              # 已映射调用者集合
R(t) = { c | t 是 S[c] 的被调目标, 且 t 未映射 }          # GX9 函数 t 的已映射调用者（经 S 反查）
votes(F→t) = |M(F) ∩ R(t)|
```

**接受判据（两级）**

1. `votes ≥ 3`：任务门槛——≥3 个**独立**已映射调用者；
2. **集合相等守卫** `M(F) == R(t)`：每个已映射的 F 调用者，其 GX9 孪生都调 t；反之 t 的每个已映射调用者也确实调 F。
   这是**不需要额外数据**的第二条结构证据，排除"公共工具函数被所有调用者一起调用"造成的假候选；
3. 歧义：若 F 有多个 t 同时满足 1+2，只在**函数大小能唯一选中**时接受，否则丢弃；若一个 t 被多个 F 唯一选中，全部丢弃。

**分类**（照任务口径 + 铁律）

* `high`：`votes ≥ 5` **且** 大小相近（`|Δsize| ≤ max(8 B, 5 %)`）**且** 大小比在 1/3–3 —— 两条独立证据（票数 + 大小）；
* `medium`：`votes = 3–4`，或 `votes ≥ 5` 但大小不相近 —— **只有投票这一条证据**；
* 丢弃：大小比超 1/3–3、或多解。

**迭代**：本轮 `high` 并入种子再投，最多 3 轮（medium 不并入，避免误差放大）。
program 最终 202：第 0 轮 198、第 1 轮 +3、第 2 轮 +1。

---

## 2. 投票分布与产出

### 2.1 分布（program，种子池上的单轮结果）

| 票数段 | 有 ≥3 票候选的未映射函数 | 被接受 | 其中 high | 其中 medium |
|---|---:|---:|---:|---:|
| 3 | 77 | 68 | 0 | 68 |
| 4 | 58 | 41 | 0 | 41 |
| 5-9 | 79 | 61 | 57 | 4 |
| 10-19 | 20 | 19 | 16 | 3 |
| 20+ | 12 | 9 | 9 | 0 |
| **合计** | **246** | **198** | **82** | **116** |

逐条丢弃（246 − 198 = 48 个）：≥3 票但调用者孪生没调任何未映射函数 **1** 个；调用者集合对不上 **5** 个；
多解且大小无法唯一断定 **37** 个；大小比不可能（1/3–3 外）**5** 个。
→ 只要出现唯一 ≥3 票候选，**198/246 = 80 %** 能判，其余按"不猜"丢弃。

### 2.2 产出（`out/anchor_map.tsv`，642 行，sha256 `794388c78de3054a2fae4a89e9050af025a3b42f0e023791a1c334a6555150eb`）

| 区段 | 锚点 | high | medium | 其中 3 票 medium |
|---|---:|---:|---:|---:|
| program | 202 | 82 | 120 | 71 |
| postboot1 | 94 | 38 | 56 | 37 |
| postboot2 | 346 | 174 | 172 | 106 |
| **合计** | **642** | **294** | **348** | **214** |

* 642 行的 `v13` 与 `gx9_addr` **互不重复**，全部是两侧 Ghidra 函数入口。
* 大小一致性（program 202）：**140 个大小完全相同**、42 个 `|Δ|≤8 B`、2 个在 8 B–5 % 之间、18 个超过 5 %（超过的只能 medium）。
* 独立交叉校验：对有已映射被调者的锚点，检查"F 的已映射被调者在 t 里对应的比例"——**103 全中 / 2 部分 / 3 全不中**（108 个可查）。
  被调侧也一致，说明不是"调用者凑巧相同"。

### 2.3 样例

| v13 (GX80) | gx9_addr | votes | class | size (B) | 说明 |
|---|---|---:|---|---|---|
| `0x31c1c` | `0x432643c` | 61 | high | 40 → 40 | 票数最高的几个 |
| `0x2602d0` | `0x4173520` | 47 | high | 170 → 170 | 票数最高的几个 |
| `0x2e966c` | `0x40c6c44` | 40 | high | 208 → 208 | 票数最高的几个 |
| `0x2946c` | `0x417e3b0` | 33 | high | 10 → 10 | 票数最高的几个 |
| `0x34c9e` | `0x41b0060` | 32 | high | 4 → 4 | 票数最高的几个 |
| `0x22c6e2` | `0x412cdbe` | 27 | high | 12 → 12 | 票数最高的几个 |
| `0x20220` | `0x4075770` | 3 | medium | 30 → 30 | 3 票 → 只给 medium |
| `0x2a270` | `0x41b1bf0` | 3 | medium | 30 → 30 | 3 票 → 只给 medium |
| `0x315a8` | `0x402b308` | 3 | medium | 332 → 332 | 3 票 → 只给 medium |
| `0x923b36` | `0x481481a` | 5 | high | 6 → 6 | pb1：Ghidra `0xa63b36`→`0xc6481a` |
| `0x933d80` | `0x47fc1a0` | 5 | high | 1072 → 1072 | pb1：Ghidra `0xa73d80`→`0xc4c1a0` |
| `0x939aa0` | `0x480e6e4` | 6 | high | 22 → 22 | pb1：Ghidra `0xa79aa0`→`0xc5e6e4` |

**能自证的样例**：`0x00020bb2 → 0x0421aebe`（54→54 B，11 票，high）。这条本来就在 final 表里，
但种子池里它因跨表冲突被丢弃；投票从 11 个已映射调用者独立地又投回同一地址——说明投票不是复读种子。

---

## 3. 留出验证

### 3.1 协议

把留出函数从**所有**种子通道同时剔除（v13 与 gx9 两侧都剔），再跑完整流程（含 3 轮迭代）。
"找回"= 出现在新增锚点里；"正确"= 找回的 `gx9_addr` 与真值严格相等。

| 组 | 隐藏对象 | 隐藏 | 找回 | 正确 | 找回率 | 正确率 |
|---|---|---:|---:|---:|---:|---:|
| A（任务指定） | `gx9_addrmap_final` high/single 函数级 | 100 | 23 | 23 | 23.0 % | 100.0 % |
| B（多种子重复） | 同上，5 次 × 30 | 150 | 39 | 39 | 26.0 % | 100.0 % |
| C（硬集） | 其中非 xmatch-exact、函数体已改的 72 个，3 次 × 30 | 90 | 22 | 22 | 24.4 % | 100.0 % |
| D（全种子池） | 5,997 个种子随机，10 次 × 100 | 1,000 | 70 | 70 | 7.0 % | 100.0 % |
| E（postboot1） | pb1 种子 2,367，5 次 × 100 | 500 | 69 | 69 | 13.8 % | 100.0 % |
| F（postboot2） | pb2 种子 5,269，5 次 × 100 | 500 | 47 | 47 | 9.4 % | 100.0 % |
| **合计** | | **2,340** | **270** | **270** | 11.5 % | **100.0 %** |

按 class 拆：**high 128/128**；**medium 142/142**。

### 3.2 正确率与"要不要收紧票数"

本快照下 **270/270 全对**（含样本最大的 D 组 70/70）。因此按任务规定"正确率 <95 % 才收紧"——**不需要收紧**。
结构上最脆弱的是 3 票档：GX9 存在**同大小、被同一批调用者调用的孪生函数**，3 票的调用者签名可能只覆盖其中一个。
本快照的 270 个样本没有命中这种错配；一旦收紧到 ≥4 票，会牺牲 **214 个 3 票锚点（占新增 33 %）**，所以保持任务口径（3 票 = medium，不升级）。

### 3.3 找回率为什么低（结构上限，不是调参）

投票要求"≥3 个**已映射**调用者"。program 侧 21,216 个函数里只有 5,997 个已映射（28 %），平均入度 2.7 →
期望的已映射调用者只有 **0.76 个**；实际 15,219 个未映射函数里只有 **246 个（1.6 %）**达到 3 票。
把已映射比例提到 ~70 % 才能让找回率上一个台阶，而本项目全部通道加起来的函数级定址只有 ~6,000 个。
postboot 更低（9–14 %）是因为 pb1/pb2 函数更小、调用更稀。

---

## 4. 重判 `out/code_resume.tsv` 的 132 条 REFUSE

判据与 code-resume 一致（不放松）：宿主函数内从**已接受锚点**起逐指令对齐（strict 优先，失败再试寄存器改名），
对准到站点偏移；锚点 high → `high`，锚点 medium 且偏移是派生的 → `single`。加入 202 个函数入口锚点后，code 侧 56 个宿主里只有 1 个（`0x294618`）被**新**锚点覆盖；另 2 个（`0x2b6d48`/`0x3cf5e0`）在 final 表里本来就已经是 medium。

### 4.1 code 94 条

| 桶 | 条数 | 说明 |
|---|---:|---|
| `site_is_both_anchor` | **1** | 站点本身=函数入口，final 已是 medium，调用者投票**独立确认**同一孪生：`0x000294618 → 0x041868b8`（3 票）。仍 medium，改写门禁不放行 |
| `site_is_medium_anchor` | 11 | 站点是已有 medium 锚点，投票没碰到它（无新证据） |
| `no_anchor_reaches_site` | 49 | 宿主函数仍无锚点（或对齐在站点前断开） |
| `v13_unknown` | 2 | v1.2 地址不在 `addrmap_v12_v13`，v1.3 只能邻段推（L1_MISSING），没有可靠的 v1.3 站点 |
| `no_host` | 31 | v1.3 地址不在任何 Ghidra 函数里（tbb case 块 / 字面量池 / 数据区） |
| **合计** | **94** | |

code 侧：**0 条升 high**；1 条由 REFUSE 变 medium（两条独立通道）；**93 条仍 REFUSE**。

### 4.2 postboot 38 条

| 桶 | 条数 | 说明 |
|---|---:|---|
| `no_host` | 13 | 连 pbdeep 自建函数表 + Ghidra 都框不进去 |
| `no_anchor_reaches_site` | 24 | 宿主（pbdeep 口径）里没有可用锚点；对齐在站点前断开 |
| `site_is_medium_anchor` | 1 | 站点本身就是已有 medium 锚点 |
| **合计** | **38** | **0 条解决** |

postboot 的 440 个新锚点一个也没落在这些宿主上：它们来自 Ghidra 函数入口，而这 13/24 个宿主是 pbdeep 自建表才有的函数，
或入口根本没被投票覆盖。

### 4.3 为什么救不了：56 个宿主的调用者普查

94 条 code REFUSE 里 31 条没有宿主、2 条连 v1.3 地址都未定；其余 61 条落在 **56 个不同宿主函数**上。把这 56 个宿主的全部调用边拉出来：

| 调用者类别 | 条数 | 占比 |
|---|---:|---:|
| 已映射函数（能投票） | **20** | 6.6 % |
| xmatch `exact-multi`（体相同但候选不唯一） | 2 | 0.7 % |
| 连 xmatch 都匹配不上（体已改） | **283** | 92.8 % |
| **合计** | **305** | 100 % |

* **9 个宿主函数入度为 0**，投票永远没有第一跳；
* 有宿主的 61 条里 **40 条站点就是宿主入口**——即使宿主被投中，也只能得到锚点本身的 class（多为 medium），过不了 high 门禁；
* 其余 21 条在函数内部，宿主没锚点 → 无"同偏移"起点。

> 为什么不是"种子池再大一点就行"：把 44,146 条 `exact-multi` 全部消歧也救不了——305 个调用者里只有 **2 个**属于 exact-multi，
> 283 个是**体已改、任何通道都没有候选**的函数。给它们定址需要另一条完全不同的证据（字符串/常量/系统调用序列），不是投票。

---

## 5. 结论与边界

1. **投票本身可靠**：只要一个函数有 ≥3 个已映射调用者、且调用者集合两侧完全相等，留出验证 **270/270 = 100.0 %** 正确。
   本工程新增 **642 个函数级锚点**（294 high / 348 medium），是本次唯一可复用的净产出。
2. **对剩余 132 条基本无效**：这些站点位于"已映射调用者密度≈0"的区域；vote 没有第一跳。
   这是 code-resume "宿主函数两侧都没有任何锚点"结论的**定量确认**，不是实现细节问题。
3. **medium 过不了门禁**：1 条重判为 medium 的 code 站点在 `rewrite_gx9.py` 里仍被 `L2_CLASS` 拒绝（门禁只收 high）。
   本报告没有把任何 medium 改名成 single/high。
4. **`out/anchor_map.tsv` 只含投票锚点**（votes ≥ 3），不含种子；列为 `v12 / v13 / gx9_addr / class / votes / evidence`。
   2 行 `v12` 推不出写 `0x00000000`，evidence 注明 `v12 unknown`。

### 附：132 条逐条重判结果

| # | region | v12 | v13 | 结果 | class | 依据 / 原因 |
|---:|---|---|---|---|---|---|
| 1 | code | `0x000be56e` | `0x000be56e` | REFUSE | REFUSE | 站点本身是已有 medium 锚点，无新证据 |
| 2 | code | `0x000c2bd2` | `0x000c2bd2` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 3 | code | `0x000e6842` | `0x000e6842` | REFUSE | REFUSE | 站点本身是已有 medium 锚点，无新证据 |
| 4 | code | `0x000f97a4` | `0x000f97a4` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 5 | code | `0x000f98dc` | `0x000f98dc` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 6 | code | `0x001091fa` | `0x001091f2` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 7 | code | `0x00109200` | `0x001091f8` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 8 | code | `0x0010920a` | `0x00109202` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 9 | code | `0x00109216` | `0x0010920e` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 10 | code | `0x00126694` | `0x0012668c` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 11 | code | `0x0012f9f2` | `0x0012f9ea` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 12 | code | `0x00130904` | `0x001308fc` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 13 | code | `0x00145876` | `0x0014586e` | REFUSE | REFUSE | 站点本身是已有 medium 锚点，无新证据 |
| 14 | code | `0x001651da` | `0x001651d2` | REFUSE | REFUSE | 站点本身是已有 medium 锚点，无新证据 |
| 15 | code | `0x0020828c` | `0x0020830c` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 16 | code | `0x002086a0` | `0x00208720` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 17 | code | `0x002104ae` | `0x0021052e` | REFUSE | REFUSE | 站点本身是已有 medium 锚点，无新证据 |
| 18 | code | `0x00215f34` | `0x00215fb4` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 19 | code | `0x00215f74` | `0x00215ff4` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 20 | code | `0x00215f84` | `0x00216004` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 21 | code | `0x00215fb8` | `0x00216038` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 22 | code | `0x00215fc8` | `0x00216048` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 23 | code | `0x00230cd0` | `0x00230d50` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 24 | code | `0x00230ede` | `0x00230f5e` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 25 | code | `0x00231444` | `0x002314c4` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 26 | code | `0x00231660` | `0x002316e0` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 27 | code | `0x0023200c` | `0x0023208c` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 28 | code | `0x00232082` | `0x00232102` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 29 | code | `0x002322e8` | `0x00232368` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 30 | code | `0x002325d4` | `0x00232654` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 31 | code | `0x002325fe` | `0x0023267e` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 32 | code | `0x0023265a` | `0x002326da` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 33 | code | `0x002328d2` | `0x00232952` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 34 | code | `0x002329d2` | `0x00232a52` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 35 | code | `0x0023502e` | `0x002350ae` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 36 | code | `0x0024a324` | `0x0024a3a8` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 37 | code | `0x002783a0` | `0x00278424` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 38 | code | `0x002783d0` | `0x00278454` | REFUSE | REFUSE | 站点本身是已有 medium 锚点，无新证据 |
| 39 | code | `0x00280a00` | `0x00280aac` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 40 | code | `0x00284936` | `0x002849e2` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 41 | code | `0x0028498e` | `0x00284a3a` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 42 | code | `0x0029456c` | `0x00294618` | → `0x041868b8` | medium | final medium + 投票独立确认同一孪生，仍 medium |
| 43 | code | `0x002b6bee` | `0x00000000` | REFUSE | REFUSE | v1.3 地址未定（L1_MISSING） |
| 44 | code | `0x002b6c9c` | `0x002b6d48` | REFUSE | REFUSE | 站点本身是已有 medium 锚点，无新证据 |
| 45 | code | `0x002b6e64` | `0x002b6f10` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 46 | code | `0x002d3634` | `0x002d36e0` | REFUSE | REFUSE | 站点本身是已有 medium 锚点，无新证据 |
| 47 | code | `0x002d3670` | `0x002d371c` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 48 | code | `0x002d3674` | `0x002d3720` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 49 | code | `0x002d3678` | `0x002d3724` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 50 | code | `0x002d3684` | `0x002d3730` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 51 | code | `0x002d3688` | `0x002d3734` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 52 | code | `0x002d368c` | `0x002d3738` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 53 | code | `0x002d36c4` | `0x002d3770` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 54 | code | `0x002d36c8` | `0x002d3774` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 55 | code | `0x002d734a` | `0x002d73f6` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 56 | code | `0x002e6d6c` | `0x002e6e18` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 57 | code | `0x002e6dac` | `0x002e6e58` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 58 | code | `0x002fb866` | `0x002fb912` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 59 | code | `0x003180f0` | `0x003181c4` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 60 | code | `0x0032b508` | `0x0032b5e8` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 61 | code | `0x0033c83a` | `0x0033c91a` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 62 | code | `0x0033dca8` | `0x0033dd88` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 63 | code | `0x00341302` | `0x003413e2` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 64 | code | `0x00364860` | `0x00364940` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 65 | code | `0x0036599c` | `0x00365a7c` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 66 | code | `0x003659c2` | `0x00365aa2` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 67 | code | `0x0036b1a6` | `0x00000000` | REFUSE | REFUSE | v1.3 地址未定（L1_MISSING） |
| 68 | code | `0x0036bc7a` | `0x0036bd5a` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 69 | code | `0x0036d7a8` | `0x0036d888` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 70 | code | `0x003863d0` | `0x003864cc` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 71 | code | `0x003870c8` | `0x003871c4` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 72 | code | `0x0038905c` | `0x00389158` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 73 | code | `0x00392274` | `0x00392370` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 74 | code | `0x0039ab48` | `0x0039ac44` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 75 | code | `0x003a140c` | `0x003a1508` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 76 | code | `0x003a1a44` | `0x003a1b40` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 77 | code | `0x003a4058` | `0x003a4154` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 78 | code | `0x003a50b2` | `0x003a51ae` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 79 | code | `0x003a8224` | `0x003a8320` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 80 | code | `0x003af4b8` | `0x003af5b4` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 81 | code | `0x003b0428` | `0x003b0524` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 82 | code | `0x003b0dc4` | `0x003b0ec0` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 83 | code | `0x003b47a0` | `0x003b489c` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 84 | code | `0x003b5240` | `0x003b533c` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 85 | code | `0x003b7428` | `0x003b7524` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 86 | code | `0x003bc064` | `0x003bc160` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 87 | code | `0x003bd8f0` | `0x003bd9ec` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 88 | code | `0x003bed24` | `0x003bee20` | REFUSE | REFUSE | 站点本身是已有 medium 锚点，无新证据 |
| 89 | code | `0x003c1a48` | `0x003c1b44` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 90 | code | `0x003c41c0` | `0x003c42bc` | REFUSE | REFUSE | 站点本身是已有 medium 锚点，无新证据 |
| 91 | code | `0x003c4480` | `0x003c457c` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 92 | code | `0x003cf4e4` | `0x003cf5e0` | REFUSE | REFUSE | 站点本身是已有 medium 锚点，无新证据 |
| 93 | code | `0x003d8a40` | `0x003d8b3c` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 94 | code | `0x003dfcfe` | `0x003dfdfa` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 95 | postboot | `0x0093d5c4` | `0x0093d5c4` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 96 | postboot | `0x00966d08` | `0x00966d08` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 97 | postboot | `0x009721dc` | `0x009721dc` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 98 | postboot | `0x009721f0` | `0x009721f0` | REFUSE | REFUSE | 站点本身是已有 medium 锚点，无新证据 |
| 99 | postboot | `0x00972532` | `0x00972532` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 100 | postboot | `0x00972546` | `0x00972546` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 101 | postboot | `0x0097264e` | `0x0097264e` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 102 | postboot | `0x0097269a` | `0x0097269a` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 103 | postboot | `0x00a3c380` | `0x00a3c380` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 104 | postboot | `0x00a578e4` | `0x00a578e4` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 105 | postboot | `0x00a58720` | `0x00a58720` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 106 | postboot | `0x00a588c4` | `0x00a588c4` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 107 | postboot | `0x00a589dc` | `0x00a589dc` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 108 | postboot | `0x00a58b1c` | `0x00a58b1c` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 109 | postboot | `0x00a5b904` | `0x00a5b904` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 110 | postboot | `0x00a5ba04` | `0x00a5ba04` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 111 | postboot | `0x00a5ba08` | `0x00a5ba08` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 112 | postboot | `0x00a5ba0c` | `0x00a5ba0c` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 113 | postboot | `0x00a5bb58` | `0x00a5bb58` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 114 | postboot | `0x00a5bb70` | `0x00a5bb70` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 115 | postboot | `0x00a5bb88` | `0x00a5bb88` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 116 | postboot | `0x00a5bb9c` | `0x00a5bb9c` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 117 | postboot | `0x00a5cd10` | `0x00a5cd10` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 118 | postboot | `0x00b24218` | `0x00b24218` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 119 | postboot | `0x00b260d8` | `0x00b260d8` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 120 | postboot | `0x00b4ed40` | `0x00b4ed40` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 121 | postboot | `0x00b4ed76` | `0x00b4ed76` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 122 | postboot | `0x00b4f85c` | `0x00b4f85c` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 123 | postboot | `0x00b5363a` | `0x00b5363a` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 124 | postboot | `0x00b53682` | `0x00b53682` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 125 | postboot | `0x00b54a20` | `0x00b54a20` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 126 | postboot | `0x00b54ec0` | `0x00b54ec0` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 127 | postboot | `0x00ed9086` | `0x00ed9086` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 128 | postboot | `0x00ed9188` | `0x00ed9188` | REFUSE | REFUSE | 宿主无锚点，或对齐在站点前断开 |
| 129 | postboot | `0x01037af4` | `0x01037af4` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 130 | postboot | `0x01037af8` | `0x01037af8` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 131 | postboot | `0x01037c44` | `0x01037c44` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |
| 132 | postboot | `0x01037c48` | `0x01037c48` | REFUSE | REFUSE | 不在任何 Ghidra / pbdeep 函数内 |

---

*统计口径：* `votes` = 独立已映射调用者数；`high` = votes≥5 且 |Δsize|≤max(8 B, 5 %) 且 1/3≤size9/size80≤3；
`medium` = votes 3–4，或 votes≥5 但大小不相近。留出验证的"正确"以真值 GX9 函数入口严格相等计。
