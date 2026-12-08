# NOVA-GX9 · 剩余字面量收尾（code / data / postboot）

> 2026-12-06 · 角色：剩余字面量收尾（code-resume）
> 只读输入：`out/gx80_dec/03_program.bin`（base `0x20000`）、`out/gx9_dec/03_program.bin`（base `0x3E80000`）、
> `out/gx80_dec/05/06_postboot*.bin`、`out/gx9_dec/05/06_postboot*.bin`、`out/ghidra/{gx80,gx9_b3e8}/functions.json`、
> `out/ghidra_pb/*`、`%TEMP%\pbdeep\funcs_{g80p1,g80p2,g9p1,g9p2}.json`（postboot-deep 的自建函数表）、
> `out/gx9_port/gx9_addrmap_final.tsv`、`out/{data_map,table_map,postboot_map,postboot_map_ghidra,code_tail,semantic_map,batch_map,tablehandlers_map,postboot_deep}.tsv`、
> `out/hook_sites.tsv`、`repo/developer/**`（只读）。
> **写出**：`out/code_resume.tsv`（211 行 = code 98 + data 74 + postboot 39）与本文；工程内其它文件未改（唯一例外见下）。
> 说明：开工第一条命令跑的是默认 `rewrite_gx9.py --check`，它按脚本自身行为重写了
> `build/gx9/rewrite_check.{tsv,json}`（内容 = 未合并前的基线，与原来同一套输入，只有 `generated_at` 变）；
> 之后所有 `--check` 都显式指定投影到 `%TEMP%`，不再动工程文件。
> 分析脚本全部在工程外（`%TEMP%\cores`、`%TEMP%\pbdeep`），未落进仓库。
> 口径：`v12` = NOVA 源码里的 GX80 V1.2 地址，`v13` = GX80 V1.3 地址，`dst` = GX9 V1.5 运行时地址。

---

## 0. 一页纸

| 区块 | 收尾前（rewrite/refuse） | 本表新定 | 收尾后（投影） | 仍 refuse |
|---|---:|---:|---:|---:|
| code（169） | 71 / 98 | **4**（3 high + 1 single） | **75 / 94** | 94 |
| data（116） | 42 / 74 | **45**（25 high + 20 single） | **87 / 29** | 29 |
| postboot（54） | 15 / 39 | **1**（high） | **16 / 38** | 38 |
| settings（36） | 2 / 34 | 0（不归本轮） | 2 / 34 | 34 |
| ram（382） | 0 / 382 | 0（不归本轮，未碰） | 0 / 382 | 382 |
| **合计** | **130 / 627** | **50** | **180 / 577** | 577 |

同时消掉 **3 个 `CONFLICT`**（`0x0a355c` / `0x0be240` / `0x0e3b52`）——这三条是"函数入口口径 vs patch 站点口径"的
表间冲突，本轮用 BL 指令角色 + 被调已定映射判为"站点"一侧，冲突归零。

投影数字的取得方式（不动工程文件）：把 `out/code_resume.tsv` 里 50 条 high/single 合并进
`gx9_addrmap_final.tsv` 的**临时副本**，再跑
`python port/gx9/rewrite_gx9.py --check --maps <临时目录> --report <临时> --summary <临时>`，实测输出：

```
per region (distinct addresses):
    code       total  169  rewrite   75  refuse   94
    data       total  116  rewrite   87  refuse   29
    settings   total   36  rewrite    2  refuse   34
    ram        total  382  rewrite    0  refuse  382
    postboot   total   54  rewrite   16  refuse   38
refusal reasons (distinct addresses): L2_CLASS=573, L1_MISSING=3, GATE_ONLY=1
（CONFLICT 从 3 降为 0）
```

**要变成真数字，需要把这 50 行合进 `out/gx9_port/gx9_addrmap_final.tsv`**（或让 `rewrite_gx9.py` 直接读
`out/code_resume.tsv` 作为一条 channel）。本轮不写该文件，按任务铁律只写本表与本文。

---

## 1. 方法（按收益排序，全部是可复算的静态证据）

统一工具口径：

* 反汇编 = capstone 5.0.7 Thumb；`sig(insn)` = mnemonic + 操作数形态（寄存器名、非地址立即数、mem 基址/偏移），
  分支目标与 `ldr [pc]` 的位移记为 `reloc`（GX9 里必然不同）。
* **同偏移** = 从某个已定锚点（函数入口或内部已定址）开始，逐指令比对：每条指令的**长度与 sig 完全一致**才继续；
  一旦不一致就停。停点之后的地址不派生。
* 允许"指令内偏移"（如 `bl` 的高半字 `site+2`）：前提是两侧同一位置的指令长度相同、sig 相同，于是 `+2` 的字节位置
  也一一对应。
* 允许"寄存器改名"版本（`align_loose`）：要求存在**一致的寄存器双射**，且 mnemonic/非地址立即数/mem 偏移一致。
  只在严格比对失败时作为后备，并在 evidence 里注明。

三块用的具体判据：

| 区块 | 判据 | 门槛 |
|---|---|---|
| code | 宿主函数（Ghidra 21,216 个）已定 + 同偏移逐指令一致 | 锚点必须 high → `high`；锚点 medium 且偏移是**派生**出来的 → `single`；锚点就是站点自身且 medium → REFUSE（不算新证据） |
| data | (row, field) 取 **GX9 自己表里的值**；表级搬迁按记录序号 | 唯一读值 → `single`；再叠加"角色双射"或"位置 delta 也同值" → `high`；多个 slot 读值不一致 / GX9 该 slot 为 0 → REFUSE |
| postboot | postboot-deep **自建函数表**定宿主 + 同偏移逐指令一致 | 同上；medium 锚点只用于派生偏移 → `single` |

反例纪律：**锚点等于站点本身时，medium 不升级**。`out/gx9_port/gx9_addrmap_final.tsv` 的 97 条 medium 里有
不少站点自身是 medium——把它们改个名字叫 `single` 属于绕过 fail-closed，本轮一条都没这么干。

---

## 2. code：98 → 94（新定 4）

### 2.1 三个 CONFLICT：判"站点"而不是"函数入口"

三处冲突的共同原因不是表算错，而是**两张表回答的不是同一个问题**：`gx9_addrmap_final` 的行给的是
"这个 v1.3 地址所在的 GX9 **函数**"，`hook_sites` 的行给的是"这个 **BL 指令**在 GX9 的位置"。
源码里的字面量全是**要打补丁的指令地址**（`p_peek32/p_code_patch` 的 site），所以正确答案是站点。

| v1.3 | 源码用法 | GX80 指令 | 站点 dst（采用） | 另一候选 | 为什么拒绝另一候选 |
|---|---|---|---|---|---|
| `0x000a355c` | `UI_SITE`，UI 循环里的 `bl 0x2b903e`（`native.c:40`） | `bl #0x2b90ea`（4 B） | **`0x03f6d5b4`** | `0x03f6d448` | 那是孪生函数入口（`push {r4,r5,r6,r7,lr}`），不是 BL；且 GX9 站点 `bl #0x421ae16`，而 `0x2b90ea→0x421ae16` 是已定 **high** 映射 |
| `0x000be240` | `feat.c:198-201` 用 `p_peek32(0xbe240)` 替换 4 B BL（ORIG `fff7f5ff`） | `bl #0xbe22e` | **`0x0400ea8a`** | `0x0400ea88` | 那是孪生函数入口（`push {r4,lr}`）；入口 +2 才是 `bl`，且从 high 锚点 `0x0be23e→0x400ea88` 起的 `push`+`bl` 逐指令一致 |
| `0x000e3b52` | `SITE`，ORIG `fff73efb` = BL（`g9grain.c:127`） | `bl #0xe31d2` | **`0x0403b9fa`** | `0x0403b572` | 那是孪生函数序言（`push.w {r4-r8,sb,sl,fp,lr}`）；GX9 站点 `bl #0x403baee`，而 `0xe31d2→0x403baee` 是已定 **high** 映射 |

证据链（每条两条通道）：① 指令角色（源/宿都是同长度 BL，同相对位置）；② 被调目标（BL 的 GX9 落点是已接受 high 映射）。
`0x0be240` 的第二通道换成"从 high 函数入口起的逐指令对齐"（它 BL 的目标 `0xbe22e` 没有映射，故不用目标通道）。

### 2.2 一个"指令内偏移"

| v1.3 | dst | class | 依据 |
|---|---|---|---|
| `0x000e6844` | `0x0403ee86` | single | `fw.c:278` 用 `p_peek16(0xe6842)!=0xf010 \|\| p_peek16(0xe6844)!=0xfbef` 校验 BL 的两个半字；站点 `0x0e6842→0x403ee84` 在 `data_map` 与 `hook_sites` 两个独立 medium 通道里同值，`0x0e6844` 是同一个 4 B BL 的 +2，故 `0x403ee86`。常量 `0xfbef` 必须按 GX9 字节重取（GX9 的 BL 位移不同）。 |

### 2.3 剩下 94 条为什么定不了（逐条写在 TSV 里）

| 桶 | 条数 | 具体原因 |
|---|---:|---|
| `host_without_anchor` | 50 | 宿主函数（Ghidra）在 GX80/GX9 两侧**都没有**任何已接受锚点：Ghidra 函数表里这些宿主连 `xmatch` 的 `exact`/`exact-multi` 候选都没有（函数体被改到哈希全灭）。没有锚点就无法判"同偏移"。 |
| `no_host` / 数据区 | 31 | v1.3 地址不在任何 Ghidra 函数里，且不是指针表字（多为 tbb case 块 / 字面量池 / 数据区）。其中 `0x20830c` 等 8 条是 **字面量池里存 `0x1d22594`（MENU_LIST_ORIG，RAM 地址）**的池字，GX9 侧要等 RAM 镜像才能定。 |
| `site_is_medium_anchor` | 11 | 站点自身就是 medium 锚点（最终表 medium / hook_sites medium），**没有新通道**。把 medium 改名 single 就是绕过门槛，不做。其中 4 条（`0x0e6842`/`0x12668c`/`0x14586e`/`0x1651d2`）两张独立 medium 表同值——但仍只有"两个弱通道"，按铁律不升 high。 |
| `L1_no_twin` | 2 | `0x2b6bee`（AVIO_ChangeVFmt_by_AVJ）、`0x36b1a6`（HDMI 输出请求）**不在 `addrmap_v12_v13.tsv` 里**。本轮先用邻段 delta 把它们定到 v1.3：`0x2b6bee+0xac=0x2b6c9a`、`0x36b1a6+0xe0=0x36b286`——两个落点都**正好是 Ghidra 函数起点**，序言与注释里的签名一致（2 参 wrapper / 2 参 request），所以 L1 实际上解了；但 GX9 侧没有孪生（76 B 最好 token 0.821、只有 4/28 条指令相同；70 B 最好 0.818、5/33），且全镜像没有一处字/指针等于这两个地址（NOVA 手工分析出来的"只按名字知道"的地址）→ REFUSE。 |

补充：`postboot` 里的 `0x966d08` 属于 `GATE_ONLY`（唯一 canonical 出现是 `src/tramp.S:17` 的 `@` 注释），
代码里的出现早已 rewrite 成 `0x48e4b20`，这条**永远无法通过重写清零**，不是映射缺口。

---

## 3. data：74 → 29（新定 45）

### 3.0 两张 ROM 表的坐标（先钉死）

| 表 | GX80 V1.3 | GX9 V1.5 | 结构 |
|---|---|---|---|
| A 描述符（`pstyle`） | `0x599f1c` | `0x44cb6b4` | 45 行 × `0x18` → GX9 **59 行** × `0x18`，`{index, A, B, C, D, ev}`；两侧 `w0 == row` 全部成立 |
| A 音调记录 | `0x5996e8`（50 × `0x2a`） | `0x44caefe`（**47** × `0x2a`） | 42 B 曲线记录，GX9 少了 3 条（idx47–49） |
| B 调色板 | `0x6b40a8`（303 dword） | `0x467b88c`（368 dword） | 4 组 × 0xAARRGGBB |
| B 调色板描述符 | `0x6b4564` | `0x467be4c` | `{0, palette, count, 0}` |

### 3.1 音调记录：38 条，按 **(row, field) 取 GX9 自己的值**

**关键点：GX9 不只是"搬了表"，它给同一 (row, field) 指了**不同的记录**。**
例如 GX80 描述符 `row 9 C = 0x599862`（记录 idx9），GX9 `row 9 C = 0x44cb14a`（记录 idx14）；
`row 8 A` GX80 指 idx39，GX9 指 idx35。所以：

* 按"记录序号 k→k"的位置 delta（`0x3f31816`，`table_map.tsv` 给的 medium）**不是**正确语义；
* NOVA 的 `rom_desc` 就是描述符表的副本（`pstyle_restore_row()` 把 `rom_desc[row*6+1..4]` 写回描述符
  `row` 的 A..D，`pstyle_row_is_rom()` 逐词比对），因此 GX9 上唯一正确的值是**GX9 描述符同一 (row, field) 的
  原始词**。这就是"按 (row, field) 取 GX9 自己的值"。

判定：

* 一个字面量 V 在 GX80 描述符里只出现在**一个** (row, field) → 读 GX9 同一 (row, field)，得到唯一 dst。
  该 dst 必须落在 GX9 音调表内且 `0x2a` 对齐（全部满足）→ `single`。
* 若 GX9 里该目标记录**也只在同一个 (row, field) 被引用**（角色双射）→ `high`；若位置 delta 也给同一地址
  （2 条：`0x599aae`、`0x599e20`）→ `high`。

结果：**38 条**（18 high + 20 single）。逐条见下表；**注意 dst 的记录序号常与源不同**，这是 GX9 的重排，不是错。
`idx47–49` 也在此列：它们按位置映射"GX9 没有第 47 条记录"，但按 (row, field) 它们各自有 GX9 自己的值
（`0x44cb60c` / `0x44cb68a`），所以能定——这正是位置法会误拒的地方。

| v12 | v13 | GX9 dst | class | 子表 |
|---|---|---|---|---|
| 0x00467358 | 0x00467458 | 0x04370a34 | high | AE descriptor |
| 0x00467368 | 0x00467468 | 0x04370a44 | high | AE descriptor |
| 0x004673bc | 0x004674bc | 0x04370a98 | high | AE descriptor |
| 0x0059970e | 0x0059980e | 0x044cb4bc | single | tone idx7 |
| 0x00599738 | 0x00599838 | 0x044caefe | single | tone idx8 |
| 0x00599762 | 0x00599862 | 0x044cb14a | high | tone idx9 |
| 0x0059978c | 0x0059988c | 0x044caf7c | single | tone idx10 |
| 0x005997b6 | 0x005998b6 | 0x044cb174 | high | tone idx11 |
| 0x005997e0 | 0x005998e0 | 0x044cafd0 | single | tone idx12 |
| 0x0059980a | 0x0059990a | 0x044cb19e | high | tone idx13 |
| 0x00599834 | 0x00599934 | 0x044cb024 | single | tone idx14 |
| 0x0059985e | 0x0059995e | 0x044cb1c8 | high | tone idx15 |
| 0x00599888 | 0x00599988 | 0x044cb078 | single | tone idx16 |
| 0x005998b2 | 0x005999b2 | 0x044cb1f2 | high | tone idx17 |
| 0x005998dc | 0x005999dc | 0x044cb0cc | single | tone idx18 |
| 0x00599906 | 0x00599a06 | 0x044cb270 | high | tone idx19 |
| 0x00599930 | 0x00599a30 | 0x044caf7c | single | tone idx20 |
| 0x0059995a | 0x00599a5a | 0x044cb29a | high | tone idx21 |
| 0x00599984 | 0x00599a84 | 0x044cafd0 | single | tone idx22 |
| 0x005999ae | 0x00599aae | 0x044cb2c4 | high | tone idx23 |
| 0x005999d8 | 0x00599ad8 | 0x044cb024 | single | tone idx24 |
| 0x00599a02 | 0x00599b02 | 0x044cb2ee | high | tone idx25 |
| 0x00599a2c | 0x00599b2c | 0x044cb078 | single | tone idx26 |
| 0x00599a56 | 0x00599b56 | 0x044cb318 | high | tone idx27 |
| 0x00599a80 | 0x00599b80 | 0x044cb0cc | single | tone idx28 |
| 0x00599aaa | 0x00599baa | 0x044cb396 | high | tone idx29 |
| 0x00599ad4 | 0x00599bd4 | 0x044caf7c | single | tone idx30 |
| 0x00599afe | 0x00599bfe | 0x044cb3c0 | high | tone idx31 |
| 0x00599b28 | 0x00599c28 | 0x044cafd0 | single | tone idx32 |
| 0x00599b52 | 0x00599c52 | 0x044cb3ea | high | tone idx33 |
| 0x00599b7c | 0x00599c7c | 0x044cb024 | single | tone idx34 |
| 0x00599ba6 | 0x00599ca6 | 0x044cb414 | high | tone idx35 |
| 0x00599bd0 | 0x00599cd0 | 0x044cb078 | single | tone idx36 |
| 0x00599bfa | 0x00599cfa | 0x044cb43e | high | tone idx37 |
| 0x00599c24 | 0x00599d24 | 0x044cb0cc | single | tone idx38 |
| 0x00599d20 | 0x00599e20 | 0x044cb636 | high | tone idx44 |
| 0x00599d4a | 0x00599e4a | 0x044cb60c | single | tone idx45 |
| 0x00599d74 | 0x00599e74 | 0x044cb660 | high | tone idx46 |
| 0x00599d9e | 0x00599e9e | 0x044cb60c | single | tone idx47 |
| 0x00599dc8 | 0x00599ec8 | 0x044cb68a | high | tone idx48 |
| 0x00599df2 | 0x00599ef2 | 0x044cb60c | single | tone idx49 |
| 0x0061cbc0 | 0x0061ccc0 | 0x045581e8 | high | 0x148 table rec 15 |
| 0x0061e2d0 | 0x0061e3d0 | 0x045598f8 | high | 0x148 table rec 33 |
| 0x006b3fa8 | 0x006b40a8 | 0x0467b88c | high | palette |
| 0x006b4464 | 0x006b4564 | 0x0467be4c | high | palette |

### 3.2 其余 data 三组

* **Auto-ISO 16 B 描述符（3 条 high）**：`0x467458/68/4bc` 与 GX9 `0x4370a34/44/a98` 逐字节比，**唯一**不同的字是
  `+0x8` 的自指针，而它两侧都等于**条目自身地址**（GX9 自指针 = `0x4370a34` 等）。这不是"块巧合"，是对象自证地址；
  三条同 delta `0x3f095dc`。
* **`0x148` 记录表（2 条 high）**：GX80 `0x61b988` 与 GX9 `0x4556eb0`（delta `0x3f3b528`）都是**恰好 48 条**、
  同尾块；逐条比 48 条记录，差异全部是"指针/重定位字"（4–20 B，7 条 ≤4 B）→ 整表作为一个对象搬迁，记录序号保持。
  `0x61ccc0`=rec15、`0x61e3d0`=rec33（这两条自身有 13 B 内容差：3 个指针字 + 2 个机型字段，属内容编辑，不是行移位）。
* **调色板（2 条 high）**：`0x6b40a8→0x467b88c`（303 词同序，**294/303 逐词相同**；9 处不同全是颜色值，
  其中 4 处是 GX9 把 GX80 的 0 补成了颜色）+ GX9 描述符 `0x467be4c` 的 `+4` 存着 `0x467b88c`（指针通道）；
  描述符自身 `0x6b4564→0x467be4c`（计数 303→368，与调色板变大一致）。

### 3.3 剩下 29 条 data（逐条原因在 TSV）

| 桶 | 条数 | 地址 | 原因 |
|---|---:|---|---|
| `tone_multi_slot` | 7 | `0x59973c/766/790/7ba/7e4/d4e/df6` | 同一字面量在 GX80 描述符里出现在**多个** (row, field)，而这些 slot 在 GX9 里读出的值**不同**。value 级重写只能给一个 dst，无法"逐行恢复" → REFUSE。正确做法是**按 (row,field) 重新生成整张 `rom_desc`**（源码级改动）。 |
| `tone_zero_slot` | 3 | `0x599d78/da2/dcc` | 它们只在 GX80 `row 32/33/34 C` 出现，而 GX9 这三行的 C 槽是 **0**（GX9 不用该 C 曲线）。dst 应为 0，重写器把 0 视为"无映射" → REFUSE；端口必须显式写 0。 |
| `style_list` | 1 | `0x61fc3a` | `STYLE_LIST_ORIG`（`{0..7,0xffff}` u16 表）。GX9 把 40 条 `0x148` 记录里指向它的指针**全部清零**，全程序扫描也没有 `{0..7,0xffff}`（只有 `0x436fe1a/0x4554e54/0x455c2dc` 等无关递增表，且没有任何记录引用）→ GX9 没有这个角色，REFUSE（不许编一个目标）。 |
| `single_channel_medium` | 3 | `0x6b5d50/6b5e60/6b60e0` | per-LVM 表：取表器 thunk 与 GX9 **逐指令相同**（一条通道），但同一 LVM 索引 35 的**值不同**（GX80 `0xffff` vs GX9 `0xa` / `0xbb5` / `0x4000000a`）——GX9 重编了 LVM/模式集合，所以"同槽位值"这条通道失效 → 只有一条通道，REFUSE。 |
| `no_counterpart` | 15 | `0x6b5b28/2c`、`0x6b5fa4/a8`、`0x6ba3c8/40e/4d0/526/528/5bc/864`、`0x6ba9d8/9dc/9e0/9e4` | 详见 `reports/table-match.md` §4：readout 表 12 B 行 / 8 B 表 / mode-8 子表（内容差 22–50%）/ mode-9 行 GX9 已重编号 / 4K 描述符（`0x6ba8dc↔0x4682910` 已由代码孪生证明，但行序与 mode 编号被重排，`(mode,fps)` 对不上：GX80 row21/22 = `(0xa,0)`，GX9 没有 `(0xa,0)` 行）→ REFUSE。 |

---

## 4. postboot：39 → 38（新定 1）

### 4.1 postboot-deep 自建函数表怎么用

`postboot_deep.tsv` 只有 11 条结论，但它背后的**自建函数表**（`%TEMP%\pbdeep\funcs_{g80,g9}p{1,2}.json`，
GX80 pb1 19,769 / GX9 pb1 19,035 / pb2 9,460 / 10,629 个入口）本轮直接拿来当**宿主定位器**：Ghidra 只有
5,525/17,073 个入口。实测这笔投入换回了 **2 个在 Ghidra 里根本不存在的宿主**（`0x9721dc`/`0x9721f0` 的宿主
`0x9720e4..0x9721f4`，Ghidra 判定"不在任何函数里"）；但宿主边界 ≠ 地址锚点，这 2 条宿主内仍无锚点，所以没有变成结论。
另有 13 条连自建表也没有函数体——它们是数据表/记录（见 §4.3）。

做法与 code 相同：先找宿主（自建表优先，Ghidra 补位）→ 在宿主内找已接受锚点（`postboot_map` 12 high、
`postboot_map_ghidra` 14 high、`postboot_deep` 5 high，去重后共 **25** 个唯一锚点）→ 从锚点逐指令对齐 → 判同偏移。

### 4.2 唯一新定

| v1.3 | dst | class | 依据 |
|---|---|---|---|
| `0x00972e6a` | `0x047f421a` | high | `disp.c:325` 用 `p_peek16(0x972e68)!=0xf7f1 \|\| p_peek16(0x972e6a)!=0xface` 校验 `bl #0x964408` 的原始字节，`0x972e6a` 是这个 4 B BL 的 **+2 半字**。锚点 `0x972e68→0x47f4218` 是 `postboot_map_ghidra` 的 high；从它起的逐指令对齐（`dsb`/`str`/`ldr`/`ldr`/`bl`/`pop`，5 条）两侧一致，GX9 同一位置的 `bl #0x480a442` 也是 4 B → `0x47f421a`。常量 `0xface` 必须按 GX9 字节重取。 |

### 4.3 剩下 38 条

| 桶 | 条数 | 原因 |
|---|---:|---|
| `body_no_anchor` | 22 | 宿主（自建表）里**没有任何已接受锚点**。宿主函数起点也没被映射（自建表只给边界，不给地址映射），所以没有"同偏移"的基准。 |
| `data_no_body` | 13 | 不在任何代码体里：`0xb24218/0xb4ed40/0xb4ed76/0xb4f85c/0xb54a20/0xb54ec0/0xb5363a/0xb53682`（表/记录地址）、`0xb260d8`（表基）、`0x1037af4/af8/c44/c48`（`0x1037a3c` 表里的 4 B 值数组，取表器 `0xd4be3c` 没有 GX9 孪生）。其中 `0xb5363a`、`0xb53682`、`0xb24218` 在 deep 报告里是 **medium**（pstyle 3 行表 / 记录扫描），本轮复核仍只有一条通道 → 不升。 |
| `site_is_medium_anchor` | 2 | `0x93d5c4`（postboot_map_ghidra medium）、`0x9721f0`（postboot_deep medium）：站点自身是 medium，没有新通道。 |
| `gate_only` | 1 | `0x966d08`：唯一 canonical 出现是 `src/tramp.S:17` 的 `@` 注释（gate 误报），代码出现已 rewrite。无法清零。 |

> 说明：postboot 的收益低不是"没找"，而是**锚点太稀**——postboot 三张表合计只给出 25 个唯一 high 锚点
> （73 个地址里），而 39 条 REFUSE 的宿主函数恰好都不在这 25 个锚点的覆盖里。自建函数表把"宿主边界"补齐了，
> 但函数边界本身不是地址映射。

---

## 5. 复现（全部只读，脚本在工程外）

```bash
# 投影复算（合并脚本见 %TEMP%\cores\build_resume2.py 的 merge 段；全程只碰临时副本）
cd nova-gx9
python port/gx9/rewrite_gx9.py --check \
  --maps    'C:\Users\Administrator\AppData\Local\Temp\cores\merged_out' \
  --report  'C:\Users\Administrator\AppData\Local\Temp\cores\merged_out\check.tsv' \
  --summary 'C:\Users\Administrator\AppData\Local\Temp\cores\merged_out\check.json'
```

脚本（工程外，`%TEMP%\cores`）：`imgs.py`（段基址/读字）、`match.py`（capstone sig / strict+loose 对齐 /
指令内偏移）、`resolve_data.py`（描述符 row/field 读值）、`resolve_pb2.py`（自建函数表 + pb 锚点）、
`resolve_code2.py`（宿主+锚点对齐）、`twin.py`（整函数 token 匹配）、`build_resume2.py`（生成 TSV）。

关键输入指纹（sha256 前 16）：GX80 program `97958de3d71384d7`、GX9 program `72f1c9063ed462c6`、
`gx9_addrmap_final.tsv` `8a69a51a20fdd02f`、`addrmap_v12_v13.tsv` `3ca6813b5a2bc7f1`。

---

## 6. 铁律执行情况

* **没有猜**：每一条 dst 都写清了两条通道或明确只有一条（`single`）；不能判的一律 `REFUSE` + 具体原因。
* **没有绕过 fail-closed**：没有把任何 medium 改名为 single/high；站点自身是 medium 的一律不动。
* **没碰 ram / settings**：382 + 34 条一行未改（settings 的 2 条 rewrite、ram 的 0 条保持原样）。
* **只写了两个文件**：`out/code_resume.tsv`、`reports/code-resume.md`；`gx9_addrmap_final.tsv` 只在
  `%TEMP%` 的副本上合并用于投影复算，工程内原文件未改。
* 唯一例外已披露：开工首条默认 `--check` 重写了 `build/gx9/rewrite_check.{tsv,json}`（脚本默认行为；
  内容仍是未合并基线，仅时间戳变化）。

---

## 7. 下一批该用什么新手段

1. **`rom_desc` 整表重生成（信号最大）**：7 条多 slot + 3 条零 slot + `0x61fc3a` 这 11 条，value 级重写**永远**
   解不了。应当写一个生成器：读 GX9 的 59 行描述符（`0x44cb6b4`）逐 (row,field) 产出 `rom_desc[0x3b*6]`，
   同时把 `PS_DESC_ROWS` 从 `0x2d` 改成 `0x3b`（源码改动，超出地址重写范畴）。做完这 11 条自动清零，
   而且 `pstyle_restore_row()` 在 GX9 上才真正"恢复原值"。
2. **code 的 50 条 `host_without_anchor`**：需要"**调用图锚点传播**"——用 6k+ 已定函数（final high + xmatch
   exact）做种子，把"3 个以上已映射调用者都指向同一个 GX9 函数"的未映射函数升级为锚点，再对宿主内地址做同偏移。
   `dup-module` 已证明 u32 指针表形态不对；这条路要用 `edges.tsv` 的 caller 集合做投票，而不是表扫描。
3. **code 的 31 条 `no_host`**：其中 8 条是存 `0x1d22594`（RAM 菜单表）的字面量池——**必须等 GX9 RAM 镜像**
   （真机 dump）才能定；其余在 dispatcher `0x233042` 的 tbb case 区，需要先找到 GX9 侧同一调度器
   （dup-module 已证 probe 0.327 找不到），建议改用"case id 集合 + 每个 case 的调用目标集合"联合对齐，
   而不是逐函数 probe。
4. **data 的 4K 时序（4 条）**：不要按行号对齐，先做 **mode 编号映射表**：GX9 把 mode 9→0xa、4→8、3→6、6→5、7→7…
   可以由 GX9 自己的 mode 描述符表（`0x4682910` 每行的 `+8` 记录指针指向的 0x3c 记录）与 GX80 的 0x3c 记录
   做"字段级角色"配对，得到 mode↔mode、fps↔fps，再回填 4K 描述符行；这比逐字节比更稳。
5. **data 的 per-LVM（3 条）**：需要 GX9 的 **LVM 索引语义**（哪 36 个 LVM 对应哪些 sensor mode）。
   真机侧一帧 `LIVE_MODE+0x1f0`（family）和 LVM id 的 dump 就能把 `0x467d1c0/36a/630` 的索引对齐钉死。
6. **postboot 的 22 条 `body_no_anchor`**：同上第 2 条（caller 投票锚点传播）；`postboot_deep` 的自建表已经
   给出宿主边界，缺的只是"哪个 GX9 函数是同一函数"的种子。
7. **门禁侧**：`0x966d08`（`src/tramp.S:17` @ 注释）属于 `check_literals` 的已知误报，建议在门禁里显式白名单
   （注释里的地址不算），否则它会一直挂在 `GATE_ONLY` 上。
