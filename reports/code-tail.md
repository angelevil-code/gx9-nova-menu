# NOVA-GX9 · `program_code` 尾部攻坚报告

> 2026-12-05 · 角色：代码尾部攻坚（code-tail）
> 输入（只读）：`repo/developer/tools/port13/addrmap_v12_v13.tsv`、`out/gx80_dec/03_program.bin`（基址 `0x20000`）、
> `out/gx9_dec/03_program.bin`（基址 `0x03E80000`）、`out/ghidra/gx80/`、`out/ghidra/gx9_b3e8/`、
> `out/gx9_port/gx9_addrmap_final.tsv`、`out/ghidra/xmatch_gx80_gx9.tsv`、`out/semantic_map.tsv`、`out/batch_map.tsv`、
> `out/symbol_map.tsv`、`out/hook_sites.tsv`、`out/unhook_sites_gx9.tsv`。
> 产出：`out/code_tail.tsv`、本文件。其它工程文件一字未改。

---

## 0. 一页纸结论

| 项 | 数量 |
|---|---|
| 冻结的 `program_code` REFUSE 行（任务开始时） | **152** |
| 本轮新定 | **39**（30 `high` + 9 `medium`） |
| 仍 REFUSE | **113** |
| A 批（非入口：`inside` 32 + `none` 43 = 75） | 定 **8**（4 high + 4 medium），REFUSE 67 |
| B 批（Ghidra 函数入口 77） | 定 **31**（26 high + 5 medium），REFUSE 46 |

**并行交叉验证（重要）**：本轮执行期间 `out/gx9_port/gx9_addrmap_final.tsv` 被另一路合并流程更新（23:25 快照，
`program_code` 的 high/medium 从 109 涨到 140）。在我冻结的 152 里，其中 **32 个已被他们定下**；
我独立得到的结论与这 32 个 **32/32 地址一致、class 也完全一致（24 high + 8 medium），0 冲突**。
另外 7 个是他们尚未收录的（6 high + 1 medium，见 §5）。也就是说：如果合并这 7 个，这 152 的余量可从 120 降到 113。

口径：**源地址一律用 `v13` 列**（Ghidra 分析的 GX80 V1.3 地址空间），GX9 基址 `0x03E80000`；
候选池严格限定在 Ghidra 函数表内（GX80 21,216 / GX9 21,971 个函数），不使用 `masked_anchors.json`。

---

## 1. 分桶口径与复算

| 桶 | 判据 | 数量 |
|---|---|---:|
| `start` | `v13` 恰好是 Ghidra GX80 函数起点 | **77** |
| `inside` | `v13` 落在某个 Ghidra 函数体内部（24 个宿主函数） | **32** |
| `none` | `v13` 不在任何 Ghidra 函数内 | **43** |

任务书里写的 "82 个非入口（44 不在函数内 + 38 在函数体内部）" 是另一版估计。按 `v13` + 当前 Ghidra 函数表复算，
非入口是 **75**（43 + 32）。差出来的 7 个是 **Ghidra 未建模、但字节上确实是函数入口**的地址
（`push {…,lr}` / `push.w {…,lr}` 序言，且被 `0x233042` 之类调用），我把它们归到"未建模入口"而不是"函数内部"。
另有 1 个 `0xd027a` 也是未建模入口（`plane_set_source`），它本轮已定。

B 批 77 个入口的初始可解性（按"已映射被调/调用者"统计）：

| 条件 | 数量 |
|---|---:|
| ≥2 个已映射被调 | 41 |
| 1 个已映射被调 | 11 |
| 只有已映射调用者 | 10 |
| 无任何已映射邻居 | 15 |

---

## 2. 方法

### 2.1 证据通道（每条结论至少两条）

1. **callee graph**：把 GX80 函数的被调按已确认映射翻成 GX9 地址，再看 GX9 里哪个函数"调用了同一组目标"；
   要求命中率 100%、且在全池里唯一。例：`0x21534c → 0x413e53a` 是 **48/48**。
2. **caller twin / 调用位**：GX80 调用者已映射时，其 GX9 孪体在同一位置的 `bl` 目标就是答案。这条同时用来
   **区分重复模块的拷贝**（见 §2.3）。
3. **常量/字面量**：指令立即数 + PC 相对字面量，剔除落在镜像地址区间的值后做 Jaccard；配合结构体相对偏移。
4. **特征指令**：序言（`push.w {…}` / `sub sp,#…`）、`movw/movt` 常量、`LDREX/STREX`、`tbb` 跳转表、尾跳。
5. **反编译指纹**：`kit/semantic_match.py --probe` 的 `struct/tok/imm/callee` 评分，作为与 1–4 独立的通道。
6. **hook 窗口**：`out/hook_sites.tsv` 的"替换前/后 4–8 B + 窗口形状唯一"证据；用于 A 批里"同偏移不成立、
   但站点本身可直接对位"的情况。

### 2.2 判定规则

- `high` = 两条**独立**通道指向同一地址（callee 100% + probe #1；字节同构 + 调用者 3/3；hook 窗口 + 宿主函数；
  调用者 100% + 被调 ≥1；等）。
- `medium` = 一条强通道 + 一条弱/部分通道（6/7 callees + probe；hook 窗口 + 宿主函数映射偏弱；1/1 callee + probe）。
- `REFUSE` = 只有一条通道、或两条矛盾、或候选池里存在多个**不可区分**的副本。

### 2.3 关键教训：GX9 的重复模块

GX9 里同一函数体常有 2–5 份拷贝（模块被复制过）。字节/probe 通道会把它们全部排上来，选"最高分"经常选错拷贝。
解码办法只有一个：**调用者通道**——GX80 调用者已映射时，其 GX9 孪体的 `bl` 目标才是正确的那一份。
本轮有 4 个地址是这样纠回来的：

| 源 | probe/字节的"最高分" | 调用者通道选中 | 说明 |
|---|---|---|---|
| `0xe3e0e` | `0x403bdf4`（probe 0.974） | **`0x403bd70`** | 3 个已映射调用者的孪体都 `bl 0x403bd70` |
| `0x2b5780` | 5 份 shape=1.0 拷贝 | **`0x406c278`** | 两个调用者孪体（`0x406c552/0x406c47c`）都调它 |
| `0x2e9dae` | `0x40d5bf0` 与 `0x41eb1b2` 都是 shape 1.0 | **`0x40d5bf0`** | 4/4 调用者孪体指向它 |
| `0x28130e` | `0x41af34c` 与 `0x41af3a4` 都是 12 B 同形 getter | **`0x41af34c`** | 9 vs 9 个 BL 调用者 |

---

## 3. 典型样例（两边反汇编对照）

### 3.1 B 批：`0x2f86e → 0x41b4c74`（high）

50 B，逐指令 shape 1.000（20/20），只有 BL 位移与字面量池地址不同；`66/67` 个已映射调用者的孪体都 `bl 0x41b4c74`。
注意 probe 的 #1 是一个 54 B 的相似体 `0x4313518`——字节对照直接否掉它。

```
== GX80 2f86e (50B, 20 insn) vs GX9 41b4c74 (50B, 20 insn)
  0 push {r4, lr}                    | push {r4, lr}
  1 cmp r0, #1                       | cmp r0, #1
  2 mov r4, r0                       | mov r4, r0
  3 blt TGT+18                       | blt TGT+18
  4 ldr lit[0x1d001bc]               | ldr lit[0x5ecab48]     <<< 字面量池重定位
  5 ldr r0, [r0]                     | ldr r0, [r0]
  6 cmp r0, r4                       | cmp r0, r4
  7 blt TGT+10                       | blt TGT+10
  8 movw r0, #0x7ffe                 | movw r0, #0x7ffe
  9 cmp r4, r0                       | cmp r4, r0
 10 ble TGT+8                        | ble TGT+8
 11 mvn r0, #0x11                    | mvn r0, #0x11
 12 pop {r4, pc}                     | pop {r4, pc}
```

### 3.2 B 批：`0x217eba → 0x4140216`（high，但有补丁口径的 caveat）

被调 8/10 命中（并行合并后映射数从 7 涨到 10；首次计算时为 6/7）、probe #1 `0x4140216`（0.523 / margin 0.184 / struct 0.841）、大小 1044→1064。函数体已重编译
（prologue 由 `push {r4,r5,r6,lr}` 变成 `push.w {r4-r8,lr}`，前面多一条 `movs r7,#1`）：

```
== GX80 217eba (40B) vs GX9 4140216 (40B)
  0 push {r4, r5, r6, lr}            | push.w {r4, r5, r6, r7, r8, lr}
  1 movs r4, #1                      | movs r7, #1
  2 mov r5, r0                       | mov r4, r0
  3 cmp r0, #0x32                    | cmp r0, #0x32
  4 beq TGT+12                       | beq TGT+14
  5 movs r1, #1                      | movs r1, #1
  6 bl TGT-562                       | bl TGT-834
  7 cbnz TGT+124                     | cbz TGT+12
```

**caveat**：`hook_sites.tsv` 的 `fn_site` 是 REFUSE——NOVA 在 `0x217eba` 用 `B.W` 覆盖了 8 B 序言，
原字节 `70b5012405463228` 在 GX9 里不存在。所以**函数身份**可以定，但这条 hook 的**原位重放**必须重编码。

### 3.3 A 批：`0xfa7fa → 0x4030662`（high，同偏移成立）

宿主 `0xfa7e0`（38 B）与 `0x4030648` 逐字节相同（shape 1.000、const Jaccard 1.000）；地址在函数内 `+0x1a`，
两侧同偏移都是同一组 switch-case 小 thunk：

```
== GX80 fa7fa (12B) vs GX9 4030662 (12B)
  0 movs r0, #2    | movs r0, #2
  1 bx lr          | bx lr
  2 movs r0, #1    | movs r0, #1
  3 bx lr          | bx lr
  4 movs r0, #3    | movs r0, #3
  5 bx lr          | bx lr
```

这是本轮唯一一条"宿主已映射 + 同偏移语义一致"都成立的 A 批结论。

### 3.4 A 批的 hook 子类：`0x2b58e8 → 0x406c368`（high）

宿主 `0x2b5866 → 0x406c2b2`（2/2 被调 + 2/2 调用者），但函数被重排，**同偏移 +0x82 不成立**；
hook 窗口直接对位：源 `bl 0x1b842e` 在 GX9 变成 `bl 0x407f9aa`（`0x1b842e→0x407f9aa` literal 1.000，
且 `0x406c368` 是 GX9 里唯一调用 `0x407f9aa` 的位置）。

```
== GX80 2b58e8 (12B) vs GX9 406c368 (12B)
  0 bl TGT-1037498                   | bl TGT+79426          <<< 0x1b842e -> 0x407f9aa
  1 strb.w r4, [r8, r5]              | strb.w r4, [fp, r5]
  2 add sp, #0x30                    | add sp, #0x2c
  3 pop.w {r4-r8, pc}                | pop.w {r4-r8, sb, sl, fp, pc}
```

### 3.5 REFUSE 样例

**(a) 宿主未映射**：`0x1091f2` 等 4 个地址落在 `FUN_001090f0`（348 B）内，宿主 0/4 被调、0/3 调用者有映射，
同偏移无从检查 → REFUSE。类似的大函数还有 `0x32b474`（4124 B，0 个已映射被调）。

**(b) 模板/副本歧义**：`0x3aae28`（v12 `0x3aad2c`）与 `0x3b1478`（v12 `0x3b137c`）的**被调集合完全相同**，
两者 probe 都指向同一个 68 B 的 `0x42de734`（0.627 / 0.626），且都**没有静态调用者**（回调表驱动）。
`0x3b533c`、`0x3b7524` 也塌到同一目标。这种只能 REFUSE——再算也分不出谁是谁。

**(c) 6–16 B 常量 getter**：`0x2b6d48`（6 B，`movs r0,#?; bx lr`）在 GX9 有 319 个同形函数；
调用者通道 3/3 指向 `0x41b46ee`，但 6 B 常量 stub 不唯一，仍需 REFUSE。

---

## 4. 分桶统计与产出分布

| 桶 | 总数 | high | medium | REFUSE |
|---|---:|---:|---:|---:|
| `inside`（函数内） | 32 | 3 | 4 | 25 |
| `none`（不在函数内） | 43 | 1 | 0 | 42 |
| `start`（函数入口） | 77 | 26 | 5 | 46 |
| **合计** | **152** | **30** | **9** | **113** |

`inside` 的 7 个已定里，只有 `0xfa7fa` 是按"同偏移"过的门槛；其余 6 个是 hook 窗口对位（2 high + 4 medium），
报告里分开算，不冒充 A 批 high。

文件：`out/code_tail.tsv`（152 行 + 表头，列 `v12, v13, gx9_addr, class, evidence`）。
REFUSE 行的 `gx9_addr` 写 `0x00000000`，`evidence` 是可复核的具体原因（不是"找不到"三个字）。

---

## 5. 与并行合并的交叉验证

23:25 的 `gx9_addrmap_final.tsv` 快照里，我冻结的 152 个已有 **32 个**被另一路定下：
我这边与它们 **32/32 地址一致、class 一致（24 high + 8 medium）**，说明这套判据不是靠运气。

另外 **7 个是我独有的**（他们当时仍 REFUSE），建议合并：

| v12 | v13 | 我的结论 | class | 一句话证据 |
|---|---|---|---|---|
| `0xe3e0e` | `0xe3e0e` | `0x403bd70` | high | 42 B 同体（仅 BL 位移）+ 3/3 调用者孪体都 `bl` 它 |
| `0x202afc` | `0x202b88` | `0x40b1c70` | high | 76 B shape 1.000 + 4/4 被调 + 2/2 调用者 + probe 0.898 |
| `0x281262` | `0x28130e` | `0x41af34c` | high | 12 B 逐字节同 + 9 vs 9 调用者 + probe 1.000 |
| `0x2b5780` | `0x2b582c` | `0x406c278` | high | 58 B 同体 + 2/2 调用者孪体 + 唯一一份被调用 |
| `0x2b5afa` | `0x2b5ba6` | `0x406c6b0` | high | 38 B 逐字节同 + acquire 孪体的同一 BL 位置 |
| `0x2e9dae` | `0x2e9e5a` | `0x40d5bf0` | high | 180 B shape 1.000 + 4/4 调用者 |
| `0x2812b8` | `0x281364` | `0x41af3a4` | medium | 12 B getter 同形（仅表字面量不同）+ 1 vs 1 调用者 |

---

## 6. 确实啃不动的清单与共同原因

113 个 REFUSE 按原因分：

| 原因 | 数量 | 典型地址 | 缺的是什么 |
|---|---:|---|---|
| 数据/字符串/擦除区 | 7 | `0x60000`（全 `0xff`）、`0x20830c`（`9425d201…` 表）、`0x2b6f10`（`AVIO_…` 字符串） | 不是代码边界 |
| Ghidra 未建模的入口 | 8 | `0xd01d0`、`0x2316e0`、`0x23208c`、`0x2d17c8/0x2d1838/0x2d18c2/0x2d1b2e/0x2d371c` | 无 Ghidra 被调表；调用者 `0x233042` 本身未映射 |
| 未建模函数内部 | 7 | `0x215fb4…`（工厂 `0x215fb0` 内 5 处）、`0x230d50`、`0x23200c` | 宿主不是 Ghidra 函数，无法做同偏移 |
| 宿主函数未映射 | 22 | `0x1091f2`（`0x1090f0`）、`0x232952`（`0x2326da`）、`0x32b594`（`0x32b474`） | 宿主本身还没有 GX9 孪体 |
| 同偏移不成立 | 3 | `0xe6844`、`0x217e3e`、`0x2e6d6c` | 函数重排/缩短，GX9 该偏移不是同一条指令 |
| 模板/副本歧义 | 21 | `0x3aae28`/`0x3b1478`/`0x3b533c`/`0x3b7524` → 同一 `0x42de734`；`0x3a8c50`/`0x3b34cc` → 同一 `0x42d8ffa` | 多个源塌到同一个 GX9 函数，且 0 静态调用者 |
| 只有单通道 | 25 | `0xc2bd2`（probe 0.435）、`0x2326da`（7/33 被调，probe 0.330）、`0x3a4154`（5/13 被调） | 差第二条独立证据 |

**共同原因（一句话版）**：

1. **回调表驱动的重复 handler 家族**：GX80 侧就有一批 40–90 B、被调集合相同、`callers=0` 的处理器；
   GX9 又是复制模块，probe/字节只能指到同一个"模板"。没有调用链就没有唯一解——这是 21 条 `family` 的根因。
2. **Ghidra 漏切的大函数/调度器**：`0x233042`（3932 B 菜单调度器）、`0x1090f0`、`0x32b474`、`0x215fb0` 工厂。
   它们的 handler/内部站点全部依赖宿主先被映射；宿主未映射时，A 批和 B 批同时失效（22 + 7 + 8 条）。
3. **重编译改写到字节/形状通道失效**：如 `touch_scan`（238→172 B、`tbb`→比较链、触摸常量全换），
   只剩调用位一条证据，只能 medium。
4. **6–16 B 常量 stub 天然不唯一**：`movs r0,#x; bx lr` 一类在 GX9 有几十到几百份同形副本。

**解锁条件**（按性价比）：

- 先映射 `0x233042`（或其调用者链）→ 可一次性解锁 `0x215fb0` 工厂的 5 个 patch 站点与 `0x230d4e…0x232a52` 的 8 个 handler；
- 先映射 `0x1090f0`、`0x32b474`、`0x2326da` 三个宿主 → 解锁 `0x1091f2…`、`0x32b594/0x32b5e8`、`0x232952`；
- handler 家族需要**回调表本身**的 GX9 位置（表在 `.data`，静态镜像里没有初始化后的内容）或真机断点。

---

## 7. 复现

```bash
cd nova-gx9

# v13 口径的 152 行（源地址用 v13）
awk -F'\t' 'NR>1 && $6=="program_code"' repo/developer/tools/port13/addrmap_v12_v13.tsv > /tmp/pc.tsv

# 反编译指纹（独立通道）
python kit/semantic_match.py --probe 0x2f86e --top 6
python kit/semantic_match.py --probe 0x217eba --top 6

# 已有 hook 站点（A 批 hook 子类的来源）
grep -P '^(key_site|touch_site|disp_vis|ip_site|grain_stub_a|movie_auto_iso_cap)\t' out/hook_sites.tsv

# 产物
head out/code_tail.tsv
awk -F'\t' 'NR>1{c[$4]++} END{for(k in c) print k,c[k]}' out/code_tail.tsv
```

本轮所有反汇编/同偏移/调用图核对用的是一次性脚本（capstone 5.0.7，Thumb 模式；函数表取
`out/ghidra/*/functions.json` 与 `out/ghidra/*/edges.tsv`），脚本未落盘到工程内。

---

## 8. 边界与风险

1. **`medium` 不能进 high 门槛**：9 条 medium 里 4 条是 hook 站点（`0xe6842/0x126694/0x145876/0x1651da`），
   1 条是重写的 `touch_scan`，1 条是 12 B getter 对（`0x281364`），3 条是 probe+部分 callgraph
   （`0x318378/0x3bee20/0x3c42bc`）。进 SDK 前建议真机断点确认。
2. **`0x217eba` 的补丁要重编码**：函数身份 high，但原 8 B 序言在 GX9 不存在；照抄 GX80 字节会写坏别的指令。
3. **重复模块是系统性风险**：本轮已用调用者通道纠了 4 个；合并到 `gx9_addrmap_final.tsv` 时，凡是
   "shape 1.0 但调用者对不上"的行都应先查拷贝，不要按最高分直接落地址。
4. **并行文件在动**：本报告的交叉验证基于 23:25 的 `gx9_addrmap_final.tsv` 快照；之后若有其它路继续合并，
   §5 的"7 个独有"可能变成"已收录"，但 `out/code_tail.tsv` 的 152 行口径不变。
