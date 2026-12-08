# NOVA-GX9 · 冲突与门禁报告（conflict-gate）

> 角色：冲突与门禁工程师 · 2026-12-06 08:1x
> 现场时间线：`out/gx9_port/gx9_addrmap_final.tsv` mtime **08:11:16**，08:17:37 又被并发
> 更新一次（high 267→265、medium 67→69，`high+medium=334` 不变）；`build/gx9/tree` mtime
> **08:08:33**；本轮在 `build-tree.sh --tree` 实跑（exit 4）后，`build/gx9-rewrite-build.log`
> mtime **08:16:48**；`verify.py` 完整跑 **08:18:45**。
> 期间有并发 agent 在改 `build/gx9/tree`（romdesc 补丁）与 `out/lvm4k_map.tsv`/`merge_map.py`，
> 本文所有数字都带时间戳；08:03 首轮数字与 08:1x 现值的差异单独注明。
>
> **本轮只写了两处代码**：`port/gx9/build-tree.sh`（汇总加一行 slot 上界）、
> `port/gx9/verify.py`（M5 日志标签改为实际读取路径）。`out/gx9_port/gx9_addrmap_final.tsv`
> 与 `port/gx9/check_literals.py` **未动**（前者按铁律归 lead，后者判定一条没放宽）。

---

## 0. 一页纸结论

| 问题 | 结论 |
|---|---|
| "4 个 CONFLICT 行（class=REFUSE，note 以 `conflict:` 开头）" | **现场对不上 4**：08:03 的 final 里是 **0 行**，08:11 被并发更新后是 **1 行**（`0x006ba2c0`）。能对上 "4" 的是 `merge_map.py` 的 `conflict` 计数 = **4**（4 条由 BL 调用证据裁决的 code 行）。下面把这 4 条、当前那 1 条、以及另外两组真实冲突（3 条地址级、33 条 data 口径）全部查清。 |
| 4 条 BL 裁决行 | **1 条对**（`0x20bb2 → 0x421aebe`）；**2 条错**（`0xef136`、`0xffffe` 把"函数内站点"错判成"函数入口"）；**1 条两表口径不同**（`0x100010`：地址口径 `0x4057394`，但它在本树里只是一个填充常量，不是地址）。 |
| 3 条"函数入口 vs 补丁站点"冲突（真正卡门禁的那组） | `0xa355c / 0xbe240 / 0xe3b52`：final 选了**函数入口**，`hook_sites` 选的是 **BL 指令站点**。指令逐字节证明**站点那侧对**；当前树里这 3 个地址仍有 **5 处活字面量**，`rewrite_gx9 --check` 因此报 17 个 `CONFLICT` 站点并拒绝。 |
| 33 条 data 口径冲突 | `table` 通道给"同表内位置/地址"，`coderesume` 给"GX9 描述符同 (row, field) 的 ROM 值"。`pstyle.c` 的 `rom_desc` 是**回写/比对值**，必须用后者。final 选了前者；当前树已被并发 romdesc 补丁修正（59 行逐字等于 GX9 描述符），**final 仍与树不一致**。 |
| `0x966d08` 注释误报 | **确认只在注释**：9 处全部判"注释"，**0 处命中**；08:03 的 745 里没有它，现在 702 里也没有。它在 T31（2026-12-05 `gate-fix`）就已修掉，本轮**无需再改**，判定未放宽。 |
| verify 8 项 | **3 PASS / 0 WARN / 4 FAIL / 1 SKIP，退出码 1**（08:18:45）。M4=702/567；M5=0 error、entry 无、产物来自别的树。 |
| build-tree.sh | `--tree` 汇总新增"真实 GX9 slot 上界 0x00B33000（来自 `nova_gx9.ld` 的 ASSERT）"；实跑 **exit 4**，该行已打印；fail-closed 逻辑一位没改。 |

---

## 1. 对账：为什么现场找不到"4 个 REFUSE + conflict:"行

### 1.1 直接量（命令可复跑）

```sh
# 08:03 首轮
awk -F'\t' '$5=="REFUSE" && $7 ~ /^conflict:/' out/gx9_port/gx9_addrmap_final.tsv | wc -l
# 0
# 08:11 并发更新后
awk -F'\t' '$5=="REFUSE" && $7 ~ /^conflict:/' out/gx9_port/gx9_addrmap_final.tsv
# 0x006ba2c0 ... program_data 0x00000000 REFUSE lvm4k:medium conflict: 0x4682708(calls 0), 0x4682810(calls 0)
```

final 表 917 行；class 分布：08:11 时 high 267 / medium 67 / single 3 / REFUSE 580；
08:17 并发再更新后 high 265 / medium 69 / single 3 / REFUSE 580（`high+medium` 仍 334）。
`merge_map.py` 每次跑都会打印 `conflict=N`，这个 N **不是** REFUSE 行数，而是"走了冲突分支"的行数：

* 08:03：`REFUSE=591, conflict=4`（4 条全被 BL 证据裁决成 high）
* 08:10 并发加入 `lvm4k` 通道后：`REFUSE=580, conflict=5`（4 条 BL + 1 条 REFUSE）

### 1.2 所有"冲突"口径对照

| 口径 | 数量 | 具体是什么 |
|---|---:|---|
| `merge_map.py` stdout `conflict=` | **4**（07:48）/ 5（08:10） | 走冲突分支的行；4 条由 BL 证据裁决（本文 §2 A 组） |
| final：`class=REFUSE` 且 note 以 `conflict:` 开头 | **0**（07:48、08:03）→ **1**（08:11） | `0x006ba2c0`（§2 B 组，`lvm4k` 新通道引入） |
| `rewrite_gx9.py --check` 的 `CONFLICT`（地址级） | **3** 个地址 / **17** 个站点 | `0xa355c / 0xbe240 / 0xe3b52`（§3） |
| 旧派生表 `out/gx9_port/addrmap_for_gensdk.tsv`（22:20） | **7** 行 REFUSE + conflict: | 回调重复家族，final 已由 `codetail/symbolfinal` 通道裁决（§5 附注） |
| final 与 `code_resume.tsv` 取值不一致 | **36** 行 | 3 条 code（§3）+ 33 条 data（§4） |

因此：**"4" 最可能来自 `merge_map` 的 conflict=4**；当前 final 表本身并没有 4 条 `REFUSE + conflict:`
（08:03 是 0，08:11 是 1）。下面不回避任何一组。

---

## 2. 逐条裁决

### A 组：4 条 BL 证据裁决行（`merge_map` 的 `conflict=4`）

统一证据口径：
`calls` = GX9 明文 `03_program.bin`（base `0x03E80000`）里 `bl/blx` 指向该地址的次数（capstone Thumb-2，`kit/mapgen.iter_insns`）；
`GX80` 侧 = `out/gx80_dec/03_program.bin`（base `0x20000`，实际是 v1.3 镜像；addrmap 的 v13 列可证）。
`kind/offset` 来自 `repo/developer/tools/port13/addrmap_v12_v13.tsv` 的 `kind` 与 `fn X+off`。

| # | v1.2 | kind / 在函数里的位置 | 通道甲 | 通道乙 | 两候选差 | GX80 侧 BL | GX9 侧 BL | 裁决 |
|---:|---|---|---|---|---:|---|---:|---|
| 1 | `0x00020bb2` | `call`，`fn 0x20bb2+0`（入口） | `anchor/ghidra` `0x421aebe`（final） | `union` `0x421b08a` | **0x1CC（460 B）** | 0x20bb2 **92** 次 | 0x421aebe **106** 次 / 0x421b08a **0** 次 | **final 对**：`0x421aebe` |
| 2 | `0x000ef136` | `ref`，**`fn 0xef132+4`（内部站点）** | `batch` `0x4042afa`（= 入口） | `g9` `0x4042afe`（= 入口+4） | **4 B** | 0（0xef132 入口 1 次） | 0x4042afa **1** 次 / 0x4042afe **0** 次 | **final 错**：应为站点 `0x4042afe` |
| 3 | `0x000ffffe` | `call`，**`fn 0xffc18+0x3e6`（内部）** | `batch` `0x4056f9c`（= 入口） | `g9` `0x4057382`（= 入口+0x3e6） | **0x3E6（998 B）** | 0（0xffc18 入口 1 次） | 0x4056f9c **1** 次 / 0x4057382 **0** 次 | **final 错**：应为站点 `0x4057382` |
| 4 | `0x00100010` | `ref`，**`fn 0xffc18+0x3f8`（内部）** | `batch` `0x4056f9c`（= 入口） | `g9` `0x4057394`（= 入口+0x3f8） | **0x3F8（1016 B）** | 0 | 0x4056f9c **1** 次 / 0x4057394 **0** 次 | **两表口径不同**，见下 |

**指令级证据（capstone；左 = GX80 v1.3，右 = GX9）**

```
0x20bb2   push {r3,r4,r5,r6,r7,lr}   | 0x421aebe push {r3,r4,r5,r6,r7,lr}
0x20bb4   mov.w r7, #0x200000        | 0x421aec0 mov.w r7, #0x200000      （前 12 条逐条同形）
         ...                          | 0x421b08a 同形，但全镜像 0 次 BL 调用 → 死孪生

0xef132   push {r2,r3,r4,r5,lr}      | 0x4042afa push {r2,r3,r4,r5,lr}   ← 入口
0xef136   movs r2, #0               | 0x4042afe movs r2, #0             ← 源字面量要的是这一条
0xef138   cbnz r3, #0xef13c         | 0x4042b00 cbnz r3, #0x4042b04

0xffc18   push {r4,r5,r6,lr}         | 0x4056f9c push {r4,r5,r6,lr}      ← 入口
0xffffe   add.w r0, r4, r0, lsl #3   | 0x4057382 add.w r0, r4, r0, lsl #3 ← 源字面量要的是这一条
0x100002  str r1, [r0, #4]           | 0x4057386 str r1, [r0, #4]
0x100010  str r0, [r1, #8]           | 0x4057394 str r0, [r1, #8]        ← 源字面量要的是这一条
```

**裁决说明**

1. **`0x00020bb2`：final 对（`0x421aebe`），union 的 `0x421b08a` 错。**
   唯一依据是"谁真被调用"：GX9 里 `0x421aebe` 有 **106** 个 `bl`，`0x421b08a` **0** 个；
   GX80 v1.3 的 `0x20bb2` 有 **92** 个。两者前 12 条指令**完全同形**，但 `0x421b08a` 是没人调的死孪生。
   旁证：`src/g9grain.c` 的 `FW_FLUSH = 0x20bb3`（Thumb）已被重写成 `0x0421aebf`（= `0x421aebe|1`）。

2. **`0x000ef136`：final 错，应为 `0x4042afe`（入口 +4）。**
   addrmap 明写 `fn 0xef132+4`——源字面量是函数**内部**的 1 条 `movs r2,#0`，不是函数入口。
   `batch` 通道自己的 evidence 也承认 "interior +0x4 of Ghidra function 0xef132; matched the
   containing function"——它给的是**包含该地址的函数入口**。GX9 的入口是 `0x4042afa`；
   入口 +4 的 `0x4042afe` 才是逐指令相同的站点。BL 证据在这里恰好**反向**：被调用的是入口，
   而源需要内部地址。差 **4 字节**。

3. **`0x000ffffe`：final 错，应为 `0x4057382`（入口 +0x3e6）。**
   与 #2 同型：addrmap 写 `fn 0xffc18+0x3e6`；`batch` evidence 写 "interior +0x3e6 ... matched
   the containing function"。GX80/GX9 的 `add.w r0, r4, r0, lsl #3` 在两侧逐字节同形，入口分别是
   `0xffc18` / `0x4056f9c`。差 **0x3E6 字节**。

4. **`0x00100010`：两表口径不同，建议改回 `REFUSE`/不把它当地址翻（当前 final 是 `high` + `0x4056f9c`，按铁律本轮不动）。**
   * 口径甲（addrmap/固件地址）：`fn 0xffc18+0x3f8`，GX9 对应 **`0x4057394`**（`str r0,[r1,#8]` 逐条同形）。
   * 口径乙（NOVA 源码的实际用法）：全仓库唯一出现是 `repo/developer/emu.py:609`
     `w32(b0 + 0xc + 4*k, 0x00100010)`——这是往显示 MMIO 写的一个**填充常量**（`0x00100010`），
     不是函数指针、也不是表地址。
   两种口径回答的不是同一件事：前者是"如果它是固件地址，落点在哪"；后者是"源码里这个数根本不是地址"。
   因此**不能裁决成 0x4057394 去重写 emu.py**（会把填充图案改掉）；也不能简单当普通常量加白名单
   （它确实在 917 地址宇宙里，放宽判定）。建议：final 保留 `REFUSE`，在 note 里写清
   "address-universe entry, source use is a fill constant (`emu.py:609`), not a call/table target"。
   本轮不动 final（铁律）。

> **对构建的影响**：#1 已生效（`g9grain.c` 的 FW_FLUSH 已用 `0x421aebe`）；#2–#4 在当前树里
> **没有活字面量**（`grep` 0 处；`check_literals` 命中 0），所以它们的错判**当前不卡门禁**，
> 但会污染 917 行的依赖账，并在任何人按 final 重建时变成真错误。

### B 组：当前唯一一条 `REFUSE + conflict:` —— `0x006ba2c0`

```
final: 0x006ba2c0  0x006ba3c8  program_data  0x00000000  REFUSE  lvm4k:medium
       conflict: 0x4682708(calls 0), 0x4682810(calls 0)
```

* `out/lvm4k_map.tsv:8`：`v12 0x6ba2c0 → 0x4682708`（4K 子表 base）。
* `out/lvm4k_map.tsv:10`：`v12 0x6ba3c8 → 0x4682810`（同一子表 **+0x108** 的第二份 VD/4 字段）。
* `0x6ba3c8` 正好是 `0x6ba2c0` 的 **v1.3 地址**（addrmap：`0x6ba2c0 table 0x6ba3c8 +0x108`）。
  `merge_map.py` 的候选键是 `ch.get(v12) + ch.get(v13)`，于是把"v13 列"也当成了一条 v12 通道，
  得到两个候选：`0x4682708`（v12 本体）和 `0x4682810`（v12 的 v13=0x6ba3c8 的目标）。
* **两种口径**：
  * 甲：问"v1.2 `0x6ba2c0` 在 GX9 的落点" → **`0x4682708`**（子表 base）。
  * 乙：问"v1.3 `0x6ba3c8`（= v1.2 `0x6ba2c0` + 0x108 的第二份字段）在 GX9 的落点" → `0x4682810`。
  两者差 **0x108（264 B）**，是同一张 4K 子表的两个不同偏移，**不是同一问题的两个答案**。
* **裁决**：该行的 v12 就是 `0x6ba2c0`，应取 **`0x4682708`**；`0x4682810` 属于另一行
  （v12 `0x6ba3c8`）。根因是 merge 的"v12/v13 双键"把 v13 列当候选，建议 merge_map：
  有 v12 键命中时只用 v12 通道；v13 键仅在 v12 无通道时兜底。
* **影响**：`src/expo.c:108` 有 1 处活字面量（`0x6ba2c0`）。把它裁决成 `0x4682708` 只消掉
  merge 的 `REFUSE + conflict:`；该通道是 **medium**，而 `rewrite_gx9` 只接受 `high/single`
  （`ACCEPT_CLASSES`），所以这 1 处**仍不会被改写、门禁数不会因此下降**。要清掉它，需要给
  `lvm4k` 这条补第二条独立证据升 `high`（不能靠放宽接受 medium）。

---

## 3. 另外 3 条"函数入口 vs 补丁站点"冲突（真正卡门禁的一组）

`rewrite_gx9.py --check` 把 `gx9_addrmap_final`（函数入口口径）与 `hook_sites`（BL 站点口径）
放在一起判，两个都是 `high` 但地址不同 → `CONFLICT`，**3 个地址 / 17 个站点**：

| v1.3 | 源用途 | GX80 v1.3 指令 | final（入口） | hook_sites（站点） | 差 | 裁决 |
|---|---|---|---:|---:|---:|---|
| `0x000a355c` | `src/native.c:40` `UI_SITE`，`bl 0x2b90ea`（`native.c:40`） | `bl #0x2b90ea` | `0x03f6d448` | **`0x03f6d5b4`** | **0x16C（364 B）** | **站点对** |
| `0x000be240` | `src/feat.c:198-200` 替换 4 B BL（ORIG `fff7f5ff`） | `bl #0xbe22e` | `0x0400ea88` | **`0x0400ea8a`** | **2 B** | **站点对** |
| `0x000e3b52` | `src/g9grain.c:127` `SITE`，`bl #0xe31d2` | `bl #0xe31d2` | `0x0403b572` | **`0x0403b9fa`** | **0x488（1160 B）** | **站点对** |

指令证据（再次确认 code-resume §2.1，并补上被调目标）：

```
0xa355c: bl #0x2b90ea | 0x3f6d448 push {r4,r5,r6,r7,lr} | 0x3f6d5b4 bl #0x421ae16, 后跟 adds r1,r0,#2（同形）
         0x2b903e(v12)=0x2b90ea(v13) → 0x421ae16 是 final 里的 high 映射（第 191 行）
0xbe240: bl #0xbe22e  | 0x400ea88 push {r4,lr}          | 0x400ea8a bl #0x400ea78（入口+2，同形）
0xe3b52: bl #0xe31d2  | 0x403b572 push.w {r4-r8,sb,sl,fp,lr} | 0x403b9fa bl #0x403baee（同形）
         0xe31d2(v12) → 0x403baee 是 final 的 high 映射（第 82 行）
```

**结论**：源里的字面量是**补丁要打的那条 BL 指令的地址**（`p_peek32/p_code_patch` 的 site），
不是函数入口。`hook_sites` 一侧正确；final 一侧是把"地址所在的函数"当成了答案。
三条都是 `class=high`，所以 final 不会显示成 REFUSE，但 `rewrite_gx9` 用 `CONFLICT` 把它挡住了——
这正是它该做的。

**影响（活字面量）**：`0xa355c` 1 处（`src/native.c:40`）、`0xbe240` 3 处（`src/feat.c:198-200`）、
`0xe3b52` 1 处（`src/g9grain.c:127`），共 **5 处**留在 702 里。
把 final 这三行改成站点值后，`rewrite_gx9` 的 `CONFLICT` 会归零，这 5 处才能被改写。

---

## 4. 33 条 data 口径冲突：`table`（地址）vs `coderesume`（ROM 值）

final 在 33 条 `program_data` 行上标 `conflict resolved by channel precedence`，选了 `table` 的值；
`code_resume.tsv` 给了另一个值。两者不是谁算错，而是**回答了两个问题**：

* **`table` 口径（地址/位置）**：同一张 tone 表内"第 k 条记录 + 同偏移"。
  `out/table_map.tsv` 自己写着：`tone record idxN of the 50x0x2a table; GX9 table base 0x44caefe + 0x2a*idx`。
* **`coderesume` 口径（ROM 值）**：GX9 **描述符表**同一 `(row, field)` 的原始词。
  `table_map.tsv` 对同一条也写了：`NOTE GX9 descriptor re-assigns this record: slots r29.k1 hold
  0x44cb4bc in GX9 - for a ROM-value restore use the GX9 slot value`。

**源用途决定对错**：`src/pstyle.c` 的 `rom_desc[59*6]` 不是地址表，而是：

```c
void pstyle_restore_row(int row) { for (k=1..4) p_poke32(PS_DESC_TABLE + 0x18*row + 4*k, rom_desc[row*6+k]); }
int  pstyle_row_is_rom(int row)  { for (k=0..5) if (p_peek32(PS_DESC_TABLE + 0x18*row + 4*k) != rom_desc[row*6+k]) return 0; }
```

它必须逐字等于 GX9 描述符表（`0x44cb6b4`）。所以**这 33 条的正确值是 `coderesume` 的 (row,field) 值**，
不是 `table` 的地址值。代表例（描述符 row 0x1d）：

```
GX80 v1.3 desc row 0x1d = {0x1d, 0x59980e, 0, 0, 0, 0}      （v1.2 0x59970e + 0x100）
GX9    desc  row 0x1d = {0x1d, 0x44cb4bc, 0x44cb4bc, 0x44cb53a, 0x44cb4bc, 0x01000000}
repo  rom_desc row 0x1d = {0x1d, 0x0059970e, ...}           → 应写 0x44cb4bc（不是 0x44cb024）
差值：0x44cb4bc - 0x44cb024 = 0x498（1176 B）
```

**当前树的实际状态（重要）**：08:08:33 并发的 romdesc 补丁已经把 `build/gx9/tree/src/pstyle.c`
的 `rom_desc` 全表换成 GX9 描述符值；我复核了 **59 行 × 6 词 = 354 词，与 `0x44cb6b4` 起的
GX9 描述符表逐字比较：0 行不一致**。也就是说**树是对的，final 表是旧的地址口径**。
如果只用 `rewrite_gx9.py` 重跑（不叠加 `port/gx9/patches/pstyle_romdesc_gx9.patch`），
这 33 条会再次写回地址值，`pstyle_row_is_rom()` 会恒假、`restore` 会写错。

**33 条清单**（`final(table)` vs `coderesume(ROM 值)`）：

```
0x59970e 0x44cb024 | 0x44cb4bc   0x599738 0x44cb04e | 0x44caefe   0x599762 0x44cb078 | 0x44cb14a
0x59978c 0x44cb0a2 | 0x44caf7c   0x5997b6 0x44cb0cc | 0x44cb174   0x5997e0 0x44cb0f6 | 0x44cafd0
0x59980a 0x44cb120 | 0x44cb19e   0x599834 0x44cb14a | 0x44cb024   0x59985e 0x44cb174 | 0x44cb1c8
0x599888 0x44cb19e | 0x44cb078   0x5998b2 0x44cb1c8 | 0x44cb1f2   0x5998dc 0x44cb1f2 | 0x44cb0cc
0x599906 0x44cb21c | 0x44cb270   0x599930 0x44cb246 | 0x44caf7c   0x59995a 0x44cb270 | 0x44cb29a
0x599984 0x44cb29a | 0x44cafd0   0x5999d8 0x44cb2ee | 0x44cb024   0x599a02 0x44cb318 | 0x44cb2ee
0x599a2c 0x44cb342 | 0x44cb078   0x599a56 0x44cb36c | 0x44cb318   0x599a80 0x44cb396 | 0x44cb0cc
0x599aaa 0x44cb3c0 | 0x44cb396   0x599ad4 0x44cb3ea | 0x44caf7c   0x599afe 0x44cb414 | 0x44cb3c0
0x599b28 0x44cb43e | 0x44cafd0   0x599b52 0x44cb468 | 0x44cb3ea   0x599b7c 0x44cb492 | 0x44cb024
0x599ba6 0x44cb4bc | 0x44cb414   0x599bd0 0x44cb4e6 | 0x44cb078   0x599bfa 0x44cb510 | 0x44cb43e
0x599c24 0x44cb53a | 0x44cb0cc   0x599d4a 0x44cb660 | 0x44cb60c   0x599d74 0x44cb68a | 0x44cb660
```

**建议**：final 对 `kind=table` 且唯一用户是 `pstyle.c` 的这 33 行，改记 `coderesume` 值；
或者加一列 `rom_value` 把两种口径都留下（`table` 地址仍可能被别的代码当 address 用）。
本轮不改 final。

---

## 5. 附注：旧派生表里的 7 条

`out/gx9_port/addrmap_for_gensdk.tsv`（22:20 生成，已过期）有 7 行 `REFUSE + conflict:`：
`0xe3e0e, 0x202afc, 0x281262, 0x2812b8, 0x2b5780, 0x2b5afa, 0x2e9dae`。
它们在现 final 里已由 **`codetail` / `symbolfinal`**（"能自己消歧的通道"）裁决成 high，
规则写在 `merge_map.py` 的 `TIER1`：`codetail/symbolfinal/sdk/settingsv2` 优先于原始多匹配。
这不是新放宽，是已文档化的通道优先级；7 条不在当前 final 的任何 REFUSE 里。

---

## 6. 门禁误报：`0x966d08`（确认、未改、未放宽）

### 6.1 只出现在注释

```sh
grep -rn "966d08" build/gx9/tree/src/     # 7 行
```
`grep` 7 行；`--explain` 按出现次数记 **9 处**（`hud.c:12`、`hud.h:7` 各 2 处），
全部在 `.h/.c` 的块注释或 `src/tramp.S:17` 的 `@` 注释里：

```
src/disp.h:9   * ... old hook at 0x966d08 ...
src/fw.c:258   /* ... UI present (postboot1 0x966d08) ... */
src/hud.c:12   /* ... moved from the present 0x966d08 to ... */   （同行两处）
src/hud.c:13   * ... never passed 0x966d08 ...
src/hud.h:7    * ... moved from the present 0x966d08 ...      （同行两处）
src/hud.h:8    * ... bypassed 0x966d08 ...
src/tramp.S:17 @ flip_tramp (the present hook at 0x966d08) moved to hud.c ...
```

`check_literals.py --explain` 对这 9 条全部判 **`注释`**，`hits`（只统计 verdict=地址）里 **0 条**：

```sh
python port/gx9/check_literals.py --tree build/gx9/tree --explain | grep 966d08
# → 9 行，全部 "→ 注释"
```

### 6.2 两次数字都不含它

| 时间 | 命令 | 结果 | 966d08 命中 |
|---|---|---|---|
| 08:03（verify M4） | `check_literals.py --tree build/gx9/tree` | 745 处 / 577 地址 | **0** |
| 08:18（当前树，romdesc 补丁后） | 同上 | **702 处 / 567 地址** | **0** |

我还对 745 处逐条做了独立审计（取原始行，看字面量是否位于 `//`、`/*`、`@` 之后）：
**可疑命中 0 条**；702 处同样为 0。即当前 702 处里没有"纯注释误报"。

### 6.3 为什么不用改

`0x966d08` 的这个误报在 **T31（2026-12-05，`reports/gate-fix.md` §2.3/§5 第 13 条）** 就已修掉：
旧版 `check_literals_old.py` 不认 `.S` 的 `@` 注释，基线 867 处里包含它；新版 `mask_asm()` 直接
把 `@` 到行尾清空，17 处文本误报（含 `0x966d08`）全部消除，且**没有替任何真地址消音**。
`port/gx9/check_literals.py` 的 mtime 仍是 **2026-12-05 21:58**，本轮未动。

> 结论：**`0x966d08` 已经不是 `check_literals` 的命中**；无需改注释、无需白名单，
> 745/702 的判定一条没放宽。唯一还会"看到"它的是 `rewrite_gx9.py` 的 canonical 扫描
> （`stats.canonical.refusal_reasons.GATE_ONLY = 1`，reason 写明 "gate false positive
> (string / @ comment)"）——那是重写器的"原始源码文本"账，不是构建门禁；
> 注释是证据，删掉它只会少一条证据，不会改变任何判定。建议保留。

---

## 7. verify 复核（8 项）

命令（不加 `--no-suite`，M8 真跑）：

```sh
python port/gx9/verify.py --json > out/verify-conflict-gate-final.json
```

08:18:45 结果：**3 PASS / 0 WARN / 4 FAIL / 1 SKIP，退出码 1，耗时 113.49 s**。

| 指标 | 值 | 状态 | 阈值/说明 |
|---|---|---|---|
| M1 固件解密 | 36/36 节；不变量 17/17 | **PASS** | 36 个 `.bin` 合计 102,534,144 B = TOC `payload_bytes` |
| M2 地址映射 | **334/917 = 36.4%** | **FAIL** | code 160/261、data 112/117、postboot 39/73、ram 1/423、settings 22/43 |
| M3 SDK 解析 | **43/43 = 100%**（`#error 0`） | **PASS** | `out/gx9_sdk_report.json`：resolved 43 / unresolved 0 |
| M4 字面量 | **702 处 / 567 地址** | **FAIL** | 阈值 0；`--tree build/gx9/tree`，退出码 1（REFUSED） |
| M5 构建状态 | **error:0；entry 无；产物 有（外部）** | **FAIL** | 读最新日志 `build/gx9-rewrite-build.log`（08:16:48，0 行 error）；见 §7.1 |
| M6 图谱审计 | 96.3%（26/27），样本 10.1% | **SKIP** | audit JSON（23:32）早于 final（08:11），缓存不代表现状；实跑 >3 min |
| M7 真机证据 | 37 block / 70 轮 | **PASS** | `out/ram_reads` 37×1 KiB；live 70 轮 ×18 block |
| M8 测试套件 | 6 PASS / 1 FAIL / 0 SKIP | **FAIL** | `gx9.verify` 一项 FAIL，其余 6 项 PASS |

> M2 的 334 是 `high+medium`（有具体 GX9 地址）。final 里还有 `single` 3 行；若把 single 也算"已定"，
> 数字是 337/917。`CURRENT.md` 之前写的 326/917 是更早的一版；以现场为准。

### 7.1 M5 日志与"产物 有"复核

* `verify.py` 的 M5 在 `build/gx9-rewrite-build.log` 与 `build/gx9-build.log` 里**按 mtime 取最新**。
  08:18 时：rewrite 日志 **08:16:48**（本轮 `build-tree.sh --tree` 实跑写的），旧日志
  **2026-12-05 22:39** → 取 rewrite 日志，**是最新的**。
* 该日志：`grep -c "error:"` = **0**；`release: 602068 B ... _end 00b07bac`、
  `test: 607188 B ... _end 00b097ac (limit 00910000)`。
* 树输入 mtime 08:08:33 < 日志 08:16:48 → 没有 `[info] 输入晚于日志`，M5 描述的是当前树。
* **修正的显示 bug**：旧代码无论读哪份日志，detail 都硬编码 `"build/gx9-build.log: ..."`。
  已改为实际路径 `build/gx9-rewrite-build.log`（本轮唯一一处 `verify.py` 语义无关的显示修正）。
* **"产物 有"是假阳性**：M5 用 `build/gx9.rglob()` 找 `NOVA.BIN`，把并发 agent 的
  `build/gx9/tree_romdesc/out/*.BIN` 也算了进来。**当前 `--tree build/gx9/tree` 的 `out/` 已被
  literal gate 删除**（fail-closed，exit 4），所以对当前树正确的读法是：**0 error + 无产物 + entry 无**
  → 失败原因是门禁，不是编译。M5 仍判 FAIL，结论不变。建议后续把产物扫描限定到
  `build/gx9/out` 与 `build/gx9/tree/out`（本轮按铁律没改这段逻辑）。

---

## 8. `port/gx9/build-tree.sh`：补"真实 GX9 slot 上界"

### 8.1 改了什么

上游 `build.sh` 会打印一条**硬编码的 GX80** 检查：`... (limit 00910000)`；GX9 的真实上界是
`nova_gx9.ld` 里的 `ASSERT(_end <= 0x00B33000)`（memplan `layout.slot_end`）。两者差 0x223000，
很容易把"超出 00910000"误读成"GX9 装不下"。因此：

* 在 memplan 解析后加 `SLOT_END_U=$(printf '%s' "$SLOT_END" | tr 'a-f' 'A-F')`；
* **REFUSED 分支**（当前实际走到的 `exit 4`）与**成功汇总**各加一行：

```
  _end <值>; real GX9 slot upper bound 0x00B33000 (from port/gx9/nova_gx9.ld ASSERT;
  upstream "limit 00910000" is the static GX80 value)
  real GX9 slot upper bound 0x00B33000 (from port/gx9/nova_gx9.ld ASSERT)
```

（中文注释：`汇总里必须给出真实的 GX9 slot 上界（来自 nova_gx9.ld 的 ASSERT）……`）

### 8.2 为什么 fail-closed 没变

改动只有 `printf`/变量定义，**没有动任何 `exit`、条件、`rm -rf "$TREE/out"`**：
`exit 3`（编译失败 + 删产物）、`exit 4`（门禁拒绝 + 删 `out/`）、成功路径的产物列表全部原样。
`sh -n port/gx9/build-tree.sh` 通过；`SLOT_END=0x00b33000` 时输出 `0x00B33000`。

**实跑验证**（08:16:4x，`sh port/gx9/build-tree.sh --tree build/gx9/tree`）：exit **4**，末尾输出：

```
build-tree.sh: REFUSED -- the tree compiled but still contains raw v1.2 firmware
               addresses; refusing to emit a NOVA binary.  See .../build/gx9-rewrite-literals.log
  _end 00b07bac; real GX9 slot upper bound 0x00B33000 (from port/gx9/nova_gx9.ld ASSERT; upstream "limit 00910000" is the static GX80 value)
```

`build/gx9/tree/out` 确认已删除（fail-closed 原样）；`build/gx9-rewrite-build.log` 0 行 `error:`；
门禁数 702/567。**exit code 逻辑零改动**，diff 里只有这两处 echo/printf。

---

## 9. 当前真实阻塞清单（具体到地址/文件）

### 9.1 构建/编译

| 项 | 现状 |
|---|---|
| 编译 | **0 error**（`build/gx9-rewrite-build.log` 08:16:48，本轮实跑写的）；SDK 43/43 全解析 |
| 链接 | `release _end 0x00B07BAC` / `test _end 0x00B097AC`，均 < slot `0x00B33000`，余量 **0x29854 = 170,068 B**（test） |
| 产物 | `--tree build/gx9/tree` 的 `out/` 被门禁删除（exit 4）；`build/gx9/tree_romdesc/out/` 是并发树，不是本门禁的产物 |

### 9.2 字面量门禁（M4，702 处 / 567 地址）

| 区域 | 处数 / 地址数 | 头号地址（文件） |
|---|---:|---|
| ram | **482 / 380** | `0x1f600c8 ×10`（expo.c:16, feat.c:206, g9_afscope.c:14, g9_fnx.c:8, gx80_state.h:34…）；`0x1d22594 ×9`（native.c:140, unhook_tab.inc:9…）；`0x1f5d0c8 ×8`；`0x1d6dbd4 ×6` |
| code | **123 / 98** | `0x3a4058 ×5`（natmenu_table.inc:428/468/485/537/569）；`0xe6842 ×4`（fw.c:278-283）；`0xbe240 ×3`（feat.c:198-200）；`0x2325d4 ×3` |
| postboot | **41 / 39** | `0xa3c380 ×2`、`0xa578e4 ×2`（natmenu.c:7/9/63）；`0x9721dc/0x9721f0`（disp.c:119） |
| settings | **29 / 28** | `0x40084 ×2`（natmenu_table.inc:471/472）；`0x41fe4/0x40010/0x41c00/0x42600/0x44000`（g9_camset.c） |
| data | **24 / 19** | `0x6b5c50 ×3`、`0x6ba8d0 ×3`、`0x6ba8dc ×2`、`0x6ba41e/0x6ba420/0x6ba306`（expo.c） |
| 未入表 | **3 / 3** | `0x1d2100c`（feat.c:223，ram 未入 final）；`0x2b6bee`（usbcam.h:245）、`0x36b1a6`（usbcam.h:231）（不在 `addrmap_v12_v13.tsv`，L1 缺） |

**其中门禁角度可操作的**

1. **5 处可清**：`0xa355c`（native.c:40）、`0xbe240`×3（feat.c:198-200）、`0xe3b52`（g9grain.c:127）
   —— final 这 3 行改成 `hook_sites` 的站点值（high）即可（§3）。
2. **1 处只能消冲突、不能清字面量**：`0x6ba2c0`（expo.c:108）—— final 改成 `0x4682708`
   可消 `REFUSE + conflict:`，但该通道是 medium，`rewrite_gx9` 仍拒绝，门禁数不变（§2 B）。
3. **33 条 data 行**：不直接出现在当前门禁里（树已被 romdesc 补丁修正），但它们让 final 与树不一致；
   只按 final 重建会回退（§4）。

### 9.3 其他

| id | 阻塞 | 具体 |
|---|---|---|
| M6 | 审计缓存过期 | `map_audit.json` 23:32 < final 08:11（verify 启动时）/08:17（当前）；要 `--rerun-audit`（>3 min）才能代表现状 |
| M8 | `gx9.verify` FAIL | 就是 M2/M4/M5 的汇总，没有额外新失败 |
| 注释账 | `rewrite_gx9` canonical `GATE_ONLY=1` | `src/tramp.S:17` 的 `@` 注释 `0x966d08`；**不是** `check_literals` 命中，不建议删注释 |
| 旧派生表 | `addrmap_for_gensdk.tsv` 22:20 | 7 条 REFUSE conflict 已过期；以 final 为准 |

---

## 10. 纪律声明（本轮改了什么/没改什么）

**改**：

* `port/gx9/build-tree.sh`：memplan 解析后加 `SLOT_END_U`；REFUSED 分支与成功汇总各加一行
  "real GX9 slot upper bound 0x00B33000 (from port/gx9/nova_gx9.ld ASSERT)"。
* `port/gx9/verify.py`：M5 docstring/缺日志提示改为两份日志，detail 的日志名从硬编码
  `build/gx9-build.log` 改为实际读取的 `log_p.relative_to(ROOT)`。**不改阈值、不改编排、不改状态判定**。
* 本报告。
* **副作用（已披露）**：为验证汇总行与 fail-closed，实跑了一次
  `sh port/gx9/build-tree.sh --tree build/gx9/tree`（exit 4），因而刷新了
  `build/gx9-rewrite-build.log`、`build/gx9-rewrite-literals.log`；`build/gx9/tree` 的**源码未改**，
  构建产物 `build/gx9/tree/out` 已按 fail-closed 删除。

**没改**：

* `out/gx9_port/gx9_addrmap_final.tsv`（归 lead）。
* `port/gx9/check_literals.py`（mtime 仍是 2026-12-05 21:58；判定、白名单、NONADDR 一律未动）。
* `build/gx9/tree/src/**`（并发 agent 的 romdesc 补丁区，未改；只读了它）。

**复跑命令**

```sh
cd nova-gx9
python port/gx9/merge_map.py --out "$TEMP/m.tsv"          # 看 conflict=N（不是 REFUSE 行数）
awk -F'\t' '$5=="REFUSE" && $7 ~ /^conflict:/' out/gx9_port/gx9_addrmap_final.tsv
python port/gx9/check_literals.py --tree build/gx9/tree   # 702/567，REFUSED
python port/gx9/check_literals.py --tree build/gx9/tree --explain | grep 966d08   # 9 条，全注释
python port/gx9/verify.py                                 # 3P/4F/1S，exit 1
```
