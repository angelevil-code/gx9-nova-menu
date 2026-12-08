# NOVA-GX9 —— 19 个执行重定向 hook + 6 个指令形态替换在 GX9 的落点

> 产出：`out/hook_sites.tsv` / `out/hook_sites.json`（本报告的机器可读版）。
> 只读输入：`out/gx80_dec/`、`out/gx9_dec/`、`out/ghidra/{gx80,gx9_b3e8}/functions.json`、
> `out/ghidra/xmatch_gx80_gx9.tsv`、`out/g9/gx80_to_gx9.tsv`、`out/gx9_port/gx9_addrmap_union.tsv`、`reports/nova-port-spec.md §3.3/§3.4`。

## 0. 一页纸结论

| 口径 | 数量 |
|---|---|
| 站点总数 | **25**（19 hook + 6 形态替换） |
| `high` | **11** |
| `medium` | **6** |
| `REFUSE` | **8** |

**最险的两个（`0x95d144` / `0x93d5c4`）：结论是"重放逻辑不用重写"。**
GX9 侧落在 `0xc59628` / `0xcbd47c`，两条指令都是 **`push.w`，各 4 字节**，且字节与 GX80 完全相同
（`2d e9 ff 4f` / `2d e9 f0 4f`）。`ldr.w pc, <site+5>` 里那个 `+5` = `+4` 指令长度 + Thumb 位，
在 GX9 上仍然成立；`orig_path`/`orig_measure` 的 naked 重放可以原样搬。
但 **`t2_dcw_measure` 只能给 `medium`**（函数体寄存器重排，只有 ±4 条上下文一致），真机前要人工确认那 4 字节。

**会卡住 payload 构建的站点（按严重度）**

1. `grain_size_imm`（施工图 §3.4 #6）——**指令从 4 字节变成 2 字节**。GX80 是 `ldrh.w r0,[r0,#0xce]`（4 B，带立即数，NOVA 要改这个立即数）；
   GX9 对应位置 `0x403b60e` 是 `ldrh r0,[r0]`（**2 B，偏移量已经变成 0**）。NOVA 现在的"改立即数"写法在 GX9 上会连同下一条指令一起写坏。
2. `movie_auto_iso_cap`（§3.4 #3）——**目的寄存器从 `r8` 变成 `sb`**。GX9 `0x41fb1d8` 是 `movw sb,#0x500`（`40 f2 00 59`），GX80 是 `40 f2 00 58`（`movw r8,#0x500`）。
   现场生成 `movw` 的编码器要按 GX9 的寄存器重编第一半字。
3. `grain_stub_a`（§3.3 #18）——**结构体偏移从 0x78 变 0x84**，`ldrd r1,r2,[r7,#0x84]`，后面还多了 `add.w r8,r7,#0x80`。stub 构造的请求字段布局要重算。
4. 共 8 个 `REFUSE`：`fn_site` / `setup_site` / `sscan_site` / `g9_ae_ec` / `grain_stub_b`，加形态替换的 `ae_1f_offset` / `usbcam_hdmi_present` / `usbcam_hdmi_fmt`。
   地址没定，payload 里这几处只能先不装（或走"运行时自找"的兜底），否则就是拿旧偏移写新固件。逐条缺口见 §8。

## 1. 地址口径（必须先说清，否则全部对不上）

| | GX80 V1.3 | GX9 V1.5 |
|---|---|---|
| 本报告用的地址 | 链接地址（= 文件偏移 + `0x20000`） | 项目 Ghidra 口径（= 文件偏移 + **`0x03E80000`**），与 `out/equivalents.json`、`out/gx9_port/gx9_addrmap_union.tsv` 的 `gx9` 列同一口径 |
| postboot1 段 | `0x920000..0xd20000` | `0xc40000..0x1080000` |
| 换算到 TOC 装载地址（program 基址 `0x80000`） | — | `本报告地址 − 0x03E00000` |

施工图 §3.3/§3.4 的表**是 v1.2 地址**。我用 `out/gx9_port/gx9_addrmap_union.tsv` 的 `v12 → v13` 列做初值，
再拿 v1.3 明文里的实际字节验证；不一致时（v1.3 里 BL 的相对位移变了）用 Ghidra 反汇编确认"仍是同一类指令"才接受。
实测 v1.2→v1.3 平移**逐站点不同**（`-0x8` / `+0` / `+0x80` / `+0xac` / `+0x84`），**不能整段套用一个 delta**。

## 2. 方法（以及它凭什么可信）

四条独立证据通道，每条都写进了 TSV 的 `evidence` 列：

1. **函数级匹配**：复用 `kit/fastmatch.py`（`FuncTable` / `DstIndex` / `score`，阈值 `ratio≥0.90 & margin≥0.20`），
   GX80/GX9 都只吃 Ghidra 函数表（21,216 / 21,971），不做线性扫描。
2. **寄存器无关的 shape 通道**：把 `kit.mapgen._norm` 的归一化 token 再做一次寄存器折叠（`r0-r12→R`，`sp/lr/pc` 保留），
   用 6-gram 倒排 + difflib 做第二意见。GX9 与 GX80 是同一代码系但**重编译过**，寄存器重排很常见，只靠字面 token 会漏。
3. **上下文窗口逐指令比对**：把整幅 GX9 镜像解码成归一化指令序列（字符串化后用 `str.find` 精确检索），
   用"站点前 N 条 + 站点 + 后 M 条"去搜，取**唯一命中**。这一条**不依赖 Ghidra 函数边界**，是 postboot1 唯一的办法。
4. **子函数映射一致**：对 `bl` 站点，先把被调函数映射到 GX9，再看"GX9 里那个 `bl` 的目标 == 映射后的被调函数"，
   并用 BL 编码在整幅镜像里反查调用点（`blnpy.py`，numpy 直接按 T3/T4 编码解，不做反汇编）。
   这一步把"看偏移"换成了"看调用谁"，正是任务书要求的方法。

**标定**：拿 `xmatch_gx80_gx9.tsv` 里 40 对 `exact` 配对做留出检验，
本管线有 **29/40 (72.5%)** 能在完全相同的地址上给回 `high`，其余 7 个 `REFUSE`、4 个 `medium`。
也就是说这套阈值是**保守**的：它给出的 `high` 可信，但它的 `REFUSE` 不等于"一定找不到"。

**置信度定义**（照任务书，落成可执行规则）：

| class | 规则 |
|---|---|
| `high` | 站点位置在整幅 GX9 镜像里**窗口唯一**且**双侧对称 ≥4 条**一致；或字节级 4 字节原指令唯一；且（若是 `bl`）目标 == 独立映射的被调函数 |
| `medium` | 位置唯一但窗口是单侧/≤4 条；或被调函数映射 <0.90；或函数级映射不足 high 而局部窗口一致 |
| `REFUSE` | 没有任何唯一位置，或候选互相矛盾，或 GX80 侧连函数归属都没有 |

## 3. 19 个执行重定向 hook

| # | 站点 | GX80 (v1.3) | GX9 | 原字节（GX80） | 原字节（GX9） | class |
|---|---|---|---|---|---|---|
| 1 | `key_site` | `0x001651d2` | `0x041b5c12` | `fff7d2fe` | `fff748fe` | **medium** |
| 2 | `disp_swap` | `0x00964408` | `0x00c5a442` | `404a70b5` | `404a70b5` | **high** |
| 3 | `disp_vis` | `0x002b58e8` | `0x0406c368` | `02f7a1fd` | `13f01ffb` | **high** |
| 4 | `disp_src0` | `0x00970f78` | `0x00c42032` | `5ff77fd9` | `6df40df4` | **high** |
| 5 | `disp_src1` | `0x0097249c` | `0x00c4328c` | `5df7edde` | `6cf4e0f2` | **high** |
| 6 | `ip_site` | `0x000e6842` | `0x0403ee84` | `10f0effb` | `11f072fb` | **medium** |
| 7 | `touch_site` | `0x00182400` | `0x03f79462` | `edf1f7fe` | `7ff2a7fc` | **high** |
| 8 | `ui_site` | `0x000a355c` | `0x03f6d5b4` | `15f2c5fd` | `adf22ffc` | **high** |
| 9 | `fn_site` | `0x00217eba` | `—` | `70b50124` | `—` | **REFUSE** |
| 10 | `setup_site` | `0x00232102` | `—` | `86f1d0f8` | `—` | **REFUSE** |
| 11 | `sscan_site` | `0x00284a3a` | `—` | `10b50c46` | `—` | **REFUSE** |
| 12 | `pstyle_tr2` | `0x00a2ff2c` | `0x00d26642` | `30b54ff6` | `30b54ff6` | **high** |
| 13 | `pstyle_tr3` | `0x00a324d8` | `0x00d2824e` | `70b50646` | `70b50646` | **high** |
| 14 | `t2_dcw_path` | `0x0095d144` | `0x00c59628` | `2de9ff4f` | `2de9ff4f` | **high** |
| 15 | `t2_dcw_measure` | `0x0093d5c4` | `0x00cbd47c` | `2de9f04f` | `2de9f04f` | **medium** |
| 16 | `g9_ae_ec` | `0x001308fc` | `—` | `70b50546` | `—` | **REFUSE** |
| 17 | `nova_g9_blend` | `0x000e3b52` | `0x0403b9fa` | `fff73efb` | `00f078f8` | **high** |
| 18 | `grain_stub_a` | `0x0012668c` | `0x040ac660` | `d7e91e12` | `d7e92112` | **medium** |
| 19 | `grain_stub_b` | `0x0024a3a8` | `—` | `d8e91e10` | `—` | **REFUSE** |

## 4. 6 个指令形态替换

| # | 站点 | GX80 (v1.3) | GX9 | 原字节（GX80） | 原字节（GX9） | class |
|---|---|---|---|---|---|---|
| 1 | `feat_limit_2959` | `0x000be240` | `0x0400ea8a` | `fff7f5ff` | `fff7f5ff` | **high** |
| 2 | `ae_1f_offset` | `0x0012f9ea` | `—` | `bcf87650` | `—` | **REFUSE** |
| 3 | `movie_auto_iso_cap` | `0x0014586e` | `0x041fb1d8` | `40f20058` | `40f20059` | **medium** |
| 4 | `usbcam_hdmi_present` | `0x0021a110` | `—` | `f6484078` | `—` | **REFUSE** |
| 5 | `usbcam_hdmi_fmt` | `0x0028d4c4` | `—` | `f0b5454c` | `—` | **REFUSE** |
| 6 | `grain_size_imm` | `0x000e3762` | `0x0403b60e` | `b0f8ce00` | `0088adf8` | **medium** |

## 5. 反汇编对照（3 组）

### 5.1 `ui_site`（§3.3 #8）：`bl` 站点，三条通道同时同意 → `high`

```
GX80 0x000a355c   (v1.3; 施工图 v1.2 地址 0xa355c)
  0x000a3556  movs r0, #0x9e
  0x000a3558  mov  r2, r4
  0x000a355a  mov  r1, sp
  0x000a355c  bl   #0x2b90ea        <== 站点
  0x000a3560  adds r1, r0, #2
  0x000a3562  beq  #0xa35ca
  0x000a3564  adds r0, r0, #1

GX9 0x03f6d5b4    (Ghidra 口径; 函数 FUN_03f6d448)
  0x03f6d5ae  movs r0, #0xc1
  0x03f6d5b0  mov  r2, r4
  0x03f6d5b2  mov  r1, sp
  0x03f6d5b4  bl   #0x421ae16       <== 站点
  0x03f6d5b8  adds r1, r0, #2
  0x03f6d5ba  beq  #0x3f6d638
  0x03f6d5bc  adds r0, r0, #1
```

三条独立证据：(a) 被调函数 `0x2b90ea` → `0x421ae16`，literal 相似度 **1.000**、与次优差 **0.546**；
(b) `0x421ae16` 在 GX9 里有 13 个调用点，窗口命中的那一个（`0x3f6d5b4`）正好落在最佳函数候选 `0x3f6d448` 内；
(c) 宿主函数 `0xa340a` → `0x3f6d448`，相似度 **0.966**、margin **0.520**。三条同一答案。

### 5.2 `t2_dcw_path`（§3.3 #14，最险）：4 字节 `push.w` 重放

```
GX80 0x0095d144   push.w {r0-r11, lr}     2d e9 ff 4f   (4 B)
  0x0095d148  mov  r5, r0
  0x0095d14a  ldr  r0, [pc, #0x120]
  0x0095d14c  mov  r6, r1
  0x0095d14e  mov.w fp, #0
  0x0095d156  vpush {d8, d9}
  0x0095d15a  sub  sp, #0x44

GX9 0x00c59628    push.w {r0-r11, lr}     2d e9 ff 4f   (4 B)   <== 逐字节相同
  0x00c5962c  mov  r5, r0
  0x00c5962e  ldr  r0, [pc, #0x120]
  0x00c59630  mov  r6, r1
  0x00c59632  mov.w fp, #0
  0x00c5963a  vpush {d8, d9}
  0x00c5963e  sub  sp, #0x44
```

±8 窗口（前后各 8 条）在整个 4.4 MiB postboot1 里**唯一**；连 `#0x120` / `#0x44` 这两个立即数都一样。
**结论：4 字节，`+5` 重放不用改。**

### 5.3 `grain_size_imm`（§3.4 #6）：指令长度变了 —— 这条是坑

```
GX80 0x000e3762   ldrh.w r0, [r0, #0xce]     b0 f8 ce 00   (4 B)
  0x000e3766  strh.w r0, [sp, #0x22c]
  0x000e376a  cmp  r0, #0xa

GX9 0x0403b60e    ldrh   r0, [r0]            00 88         (2 B !!)
  0x0403b610  strh.w r0, [sp, #0x22c]
  0x0403b614  cmp  r0, #0xa
```

宿主函数 `0xe36c6` → `0x403b572` **0.972 / margin 0.551**，整函数 1,342 vs 1,340 字节几乎逐条对齐；
唯独这一条从"带 12 位立即数的 4 字节 LDRH.W"退化成"偏移 0 的 2 字节 LDRH"。
施工图让 NOVA 现场改立即数（`grain.c:23,27,176`），在 GX9 上**没有立即数可改**。

## 6. 最险的两个：详细结论

| 项 | `t2_dcw_path`（§3.3 #14） | `t2_dcw_measure`（§3.3 #15） |
|---|---|---|
| GX80 站点 | `0x0095d144` | `0x0093d5c4` |
| GX9 站点 | `0x00c59628` | `0x00cbd47c` |
| GX9 原字节 | `2d e9 ff 4f` | `2d e9 f0 4f` |
| GX9 指令 | `push.w {r0-r11,lr}` | `push.w {r4-r11,lr}` |
| **GX9 指令长度** | **4 B** ✅ | **4 B** ✅ |
| 下一条指令地址 | `站点+4` | `站点+4` |
| `+5` 重放是否成立 | **成立** | **成立** |
| class | `high` | `medium` |
| 为什么不是同档 | 前后 8 条逐条一致（含 `#0x120`/`#0x44`） | 前 4 条一致、之后寄存器重排（r4/r5 互换、多一条 `mov.w r8,#0`），只有 ±4 窗口唯一 |

**给施工的结论**：`theme2.c:192-195` 的 naked 重放（`push.w` 手工重放 + `ldr.w pc, site+5`）**在 GX9 上不需要改结构**。
唯一要改的是**站点常量**（`patched site` / `orig_path` / `orig_measure` 三个地址）。
`t2_dcw_measure` 建议真机前用 `0xcbd47c` 的 4 字节做一次单步验证——它是这两个里唯一 `medium` 的。

## 7. 真机前必须再验的清单

1. **postboot1 完全没有 Ghidra 函数表**（`out/ghidra/` 只导入了 `03_program.bin`）。7 个 postboot1 站点里 5 个给了地址，
   但 `gx80_func` / `gx9_func` 两列只能写 `postboot1:NO_GHIDRA_TABLE`。
   **建议**：`tools/ghidra/import.sh gx80_b1 out/gx80_dec/05_postboot1.bin 0x920000 T:0x920000`（GX9 同理 `0xc40000`），
   重跑本报告的站点判定，`disp_swap` / `pstyle_tr2` / `pstyle_tr3` / `t2_dcw_path` / `t2_dcw_measure` 才能升到"函数级已映射"。
2. **`t2_dcw_measure` = `medium`**：`0xcbd47c` 的 4 字节窗口只有 ±4，真机上先单步确认 `push.w` 后 PC 是 `+4`。
3. **`ip_site`（`0x403ee84`）`medium`**：被调函数映射 1.000，但它在 GX9 里有 **28 个调用点**，靠的是前向 8 条窗口唯一。
   建议再用"这个 `bl` 的返回值紧接着 `mov r4,r0 / adds r0,r5,#` "这条局部语义人工核一遍。
4. **`touch_site`（`0x3f79462`）`high` 但没有被调函数佐证**：`0x3701f2` 在 GX80 侧就映射不出来。
5. **`grain_stub_a`（`0x40ac660`）`medium`**：结构体偏移 0x78→0x84，装之前必须重算 stub 里所有字段偏移，不是改个地址就完事。
6. **`grain_size_imm` / `movie_auto_iso_cap` 的编码器**：一个要处理"没有立即数"，一个要处理"寄存器变了"，都不是地址问题。
7. **GX9 基址口径**：本报告用 `0x03E80000`（和 `out/equivalents.json` 一致）。`reports/gx9-memory-map.md` 的段表用的是 TOC 装载地址 `0x80000`。
   两者差 `0x03E00000`。payload 里做 `bl` 编码前务必确认用的是哪一套，否则整体偏 `0x3E00000`，`enc_b` 会直接判越界。

## 8. 每一个 REFUSE 缺什么

- **`fn_site`**（GX80 `0x00217eba`）：B.W 要顶掉的是 `FUN_00217eba` 的函数头（`push {r4,r5,r6,lr}` + `movs r4,#1`）。GX9 侧唯一的 3/3 窗口候选 `0x403e322` 经反汇编确认是**另一个三参数函数**（`movs r6,#2; mov r4,r2; cmp r0,#0`），否掉；8 字节原始头 `70b5012405463228` 在 GX9 全镜像里**一次都不出现**。缺的是"哪个 GX9 函数是 Fn 执行器"——需要反编译级比对（它的调用者/被调者集合）。
- **`setup_site`**（GX80 `0x00232102`）：GX80 侧 `0x232102` **没有 Ghidra 函数归属**（落在 `FUN_00231f8c` 之后一段 0x13a 字节的代码真空里，Ghidra 没建函数），所以连"宿主函数"都定不下来；被调 `0x3b82a6` 只映射到 0.586/0.655；2/2 窗口给出 4 个互不相关的候选。缺的是 GX80 侧的函数边界（需要 Ghidra 重分析那一段）。
- **`sscan_site`**（GX80 `0x00284a3a`）：宿主函数只有 38 字节，函数级相似度 0.381，`bl` 的目标也映射不出来；半径 ≥2 的窗口在全镜像无唯一命中。缺的是"这个 38 字节小函数的 GX9 对应物"。
- **`g9_ae_ec`**（GX80 `0x001308fc`）：90 字节宿主函数只到 0.648（shape 0.816），而且对齐落进一个 replace 块；半径 ≥2 的窗口无命中。缺的是宿主函数的确配对（它的 `g_tramp[4]` 重放依赖被顶掉的 4 字节原样）。
- **`grain_stub_b`**（GX80 `0x0024a3a8`）：宿主函数 0x249f0c 只有 0.591，窗口只有 1/1（1 条指令）命中。缺的是宿主函数配对。
- **`ae_1f_offset`**（GX80 `0x0012f9ea`）：`ldrh.w r5,[ip,#0x76]` 是 4 字节带立即数指令，GX9 侧可能已经改成别的偏移/别的寄存器；宿主函数 0x12f9ba 只有 0.323，半径 ≥2 无命中。缺的是宿主函数配对。
- **`usbcam_hdmi_present`**（GX80 `0x0021a110`）：这 12 字节函数在 GX9 里至少有 8 个逐字节相同的副本（`xmatch` 已标 `exact-multi`：`0x419d354`、`0x426b88a`…），best 与 second 同分（margin 0.000）。缺的是"哪一个是 HDMI 探针"——要靠调用者或字符串区分。
- **`usbcam_hdmi_fmt`**（GX80 `0x0028d4c4`）：最好的 8/0 候选 `0x4077e9c` 反汇编后是**另一个函数**（prologue 之后是 `sub sp,#0x24; mov r7,r1`，而 GX80 是 `ldr r4,[pc,#0x114]; movs r2,#0; cmp r0,#0xa`）；宿主函数只有 0.313。缺的是这个格式选择器在 GX9 上是否还叫同一个函数。

共同缺口只有两类：**① postboot1 没有函数表**；**② 这段代码在 GX9 上被重编译到"逐指令上下文都对不上"**。
第二类靠现有素材补不出来——需要 Ghidra 侧的人工反编译比对（把两边函数都反编译成人读的 C，按语义找同一条 `bl`），
这正是 `reports/gx9-mapping-status.md §3` 说的"字节匹配解决不了，必须反编译级比对"。

## 9. 与施工图不一致、必须回写的三处

1. **§3.3 #18 / #19 的"形态"列写的是 `BL → stub`，但"原字节"列是 `ldrd r1,r2,[r7,#0x78]` / `ldrd r1,r0,[r8,#0x78]`**——
   这两条是 4 字节**非跳转**指令。真实形态是"用 `BL` 顶掉一条 `LDRD`"，不是一个 `BL` 换 `BL`。
   这直接影响 unhook：`UNHOOK_O` 存的 4 字节原字要按 LDRD 处理，不是按 BL。
2. **§3.3 的表标的是 v1.2 地址**，而工程里唯一的明文是 v1.3。12 个 program 站点里有 8 个实际位移了
   （`-0x8` 三个、`+0x80` 两个、`+0xac` 两个、`+0x84` 一个）。施工图应补一列 v1.3。
3. **§3.4 #3 的"动态 `movw r8,#imm`"在 GX9 上目标是 `sb`**（`40 f2 00 59`），编码器不能沿用 `0x58` 那个第一半字。

## 附录：怎么复跑

本报告用的判定脚本是**一次性**的（跑在工程外的临时目录，没有污染 `nova-gx9/` 的任何只读产物）。
可复用的部分全在工程里：

| 步骤 | 用什么 | 怎么用 |
|---|---|---|
| 函数体解码 + 归一化 | `kit/mapgen.py` `_norm` | 立即数掩码成 `#`，两边同一套 |
| 函数级匹配 | `kit/fastmatch.py` `FuncTable` / `DstIndex` / `score` | 直接喂 `out/ghidra/*/functions.json`，`base=0x20000` / `0x3e80000` |
| 结构/服务级指纹 | `kit/bindiff.py` `masked_anchor` / `match_svcs` | 需要第二意见时用 |
| BL 调用点反查 | 按 Thumb-2 T4 编码在 numpy 里解 | 见下 |

BL(T4) 反查的核心就三行（不用反汇编、不必担心线性扫描误判）：

```python
h1 = halfword_at(addr); h2 = halfword_at(addr+2)
imm = (S<<24)|(I1<<23)|(I2<<22)|((h1&0x3ff)<<12)|((h2&0x7ff)<<1)   # 带符号 25 位
target = addr + 4 + imm        # 命中 (h1&0xf800)==0xf000 且 (h2&0xd000)==0xd000
```

窗口检索也是同一个思路：把 `_norm` 出来的指令序列用换行符连成一个字符串，
把"站点前 N 条 + 站点 + 后 M 条"当子串去 `str.find` —— C 速度、精确、无近似。

`out/hook_sites.tsv` 的列：`name, gx80_addr, gx80_func, gx9_addr, gx9_func, orig_bytes_gx80, orig_bytes_gx9, class, evidence`。
