# postboot 反编译补齐（GX80 / GX9 的 postboot1 + postboot2）

> 日期：2026-12-05 · 主机：Windows 10.0.19045 + MSYS bash · Ghidra 12.1.4 + JDK 21
> 本次只写：`tools/ghidra/import_postboot.sh`、`out/ghidra_pb/`、`out/postboot_map_ghidra.tsv`、
> `out/hook_sites_ghidra.tsv`、本报告。`tools/ghidra/import.sh` 与其它文件一律未改。

## 0. 结论先看

| 问题 | 结果 |
|---|---|
| 四段导入 | ✅ 全部成功。GX80 pb1 **5,525**、GX80 pb2 **17,073**、GX9 pb1 **5,667**、GX9 pb2 **18,206** 个函数；反编译 5,525/17,069/5,667/18,206 |
| 配对 | ✅ `xmatch_pb1.tsv`：**2,366** 对唯一 `exact`（42.8%）；`xmatch_pb2.tsv`：**5,268** 对唯一 `exact`（30.9%） |
| 73 个 postboot 地址 | **定下 24 个**（14 `high` + 10 `medium`），49 `REFUSE` 并逐条给出"为什么定不了" |
| 8 个 REFUSE hook 站点 | **救回 0 个**，8 个仍是 `REFUSE`；已用新表逐条量化排除（§5） |
| 关键副产品 | 实测 GX80 postboot 的**运行地址 = TOC `load_addr` − 0x140000**（pb1/pb2/pb5 三段全等，§1）；这解释了 addrmap 的 `0x920000` 与 TOC 的 `0xA60000` 为什么对不上 |

**先把"救回 0 个"说清楚**：这不是没查。8 个站点的 GX80 地址全在 **program** 段（都 < `0x920000`），
我把这 8 个 GX80 program 函数逐个拿去和**全部 23,873 个 GX9 postboot 函数**打分，最高分 ≤ 0.50
（唯一的 0.833 是 `usbcam_hdmi_present` 那种"只差一个字面量地址"的 12 字节桩，margin 0.000），
证明它们**没有搬到 GX9 的 postboot 里**。它们真正的对端仍在 GX9 program，而 `hook-hunter`
已经在那片区域用四种通道搜过并 REFUSE 了；新增的 postboot 表对它们没有增量信息。
逐条数字见 §5，不含任何"猜一个"。

## 1. 坐标口径（这一节先看，否则所有数字都对不上）

| | GX80 V1.3 | GX9 V1.5 |
|---|---|---|
| program Ghidra 基址（已有） | `0x00020000` | `0x03E80000` |
| TOC `load_addr`（`reports/*_toc.json`） | pb1 `0xA60000` / pb2 `0xE60000` | pb1 `0xC40000` / pb2 `0x1080000` |
| addrmap / hook_sites 的 GX80 地址口径 | pb1 `0x920000` / pb2 `0xD20000` | — |
| 本次 Ghidra 导入用的基址 | **TOC `load_addr`**（按任务书要求） | **TOC `load_addr`** |

GX80 的两个口径差 **0x140000**，这不是我编的，是三个段全部对上的实测：

| 段 | NOVA 运行/kernel 地址（`repo/developer/tools/port13/fwreloc.py:30` 的 `PB`） | TOC `load_addr` | 差 |
|---|---|---|---|
| postboot1 | `0x920000` | `0xA60000` | `+0x140000` |
| postboot2 | `0xD20000` | `0xE60000` | `+0x140000` |
| postboot5 | `0x1360000` | `0x14A0000` | `+0x140000` |

所以换算只有一个常数：

```
GX80: ghidra_addr = addrmap_v13 + 0x140000        (pb1 / pb2 同)
GX9 : ghidra_addr = hook_sites_gx9_addr            (pb1 0xC4xxxx..0x1080000，与 hook_sites.tsv 同口径)
```

**验证**：拿 `hook_sites.tsv` 里 7 个落在这 73 行里的站点做留出检验，
`v13 + 0x140000` 后进 Ghidra 函数表：**5 个是独立复现**（本报告自己的 xmatch/fastmatch 给出同一地址），
另 2 个（`0x970f78`/`0x97249c`）是函数级匹配失败后**采纳** hook_sites 的窗口结论（表格里已标"交叉采纳"）：

| addrmap v13 | 本报告 dst | hook_sites 结论 |
|---|---|---|
| `0x95d144` | `0xc59628` | 一致（high） |
| `0x964408` | `0xc5a442` | 一致（high） |
| `0x970f78` | `0xc42032` | 一致（high） |
| `0x97249c` | `0xc4328c` | 一致（high） |
| `0xa2ff2c` | `0xd26642` | 一致（high） |
| `0xa324d8` | `0xd2824e` | 一致（high） |
| `0x93d5c4` | `0xcbd47c` | 一致（medium） |

## 2. 导入：命令、参数、耗时

### 2.1 为什么复制一份脚本

原 `import.sh` 写死 `out/ghidra/<image>/`，且默认从 `0x20088` 这类 ARM 向量桩起步；
postboot 段**没有 ARM 向量表**，开头是 0x24 字节的 `LOAD` 头（magic `4c4f4144`），
+0x20 是一条 Thumb `b.w`，+0x24 才是第一个真正的 prologue。
所以按任务要求复制 `tools/ghidra/import_postboot.sh`，只改三处：

1. 输出到 `out/ghidra_pb/<image>/`，工程到 `out/ghidra_pb/_proj/<image>`；
2. 无显式入口时默认种 `T:<base+0x20>`、`T:<base+0x24>`（Thumb）；
3. 默认堆 4G / `-max-cpu 4`（四段并行），其余参数与 `import.sh` 完全一致。

### 2.2 实际命令与耗时

```sh
. tools/ghidra/env.sh
tools/ghidra/import_postboot.sh gx80_pb1 out/gx80_dec/05_postboot1.bin 0xA60000
tools/ghidra/import_postboot.sh gx80_pb2 out/gx80_dec/06_postboot2.bin 0xE60000
tools/ghidra/import_postboot.sh gx9_pb1  out/gx9_dec/05_postboot1.bin  0xC40000
tools/ghidra/import_postboot.sh gx9_pb2  out/gx9_dec/06_postboot2.bin  0x1080000
```

四段并行跑（各 `-max-cpu 4`、4 GB 堆）：

| image | 段大小 | 基址 | 函数数 | 反编译 | WARNING | 分析+导出（端到端） |
|---|---|---|---|---|---|---|
| `gx80_pb1` | 4,194,304 B | `0x00A60000` | **5,525** | 5,525 | 211 | **223 s**（导出 111 s） |
| `gx80_pb2` | 6,291,456 B | `0x00E60000` | **17,073** | 17,069 | 1,949 | **346 s**（导出 177 s） |
| `gx9_pb1` | 4,456,448 B | `0x00C40000` | **5,667** | 5,667 | 213 | **343 s**（导出 99 s） |
| `gx9_pb2` | 7,602,176 B | `0x01080000` | **18,206** | 18,206 | 2,247 | **306 s**（导出 157 s） |

`gx80_pb2` 有 4 个函数没反编译出来（`16998+...` 与 `17073` 的差），在 `ghidra.log` 里是
`Decompiler process died` / 超时，占 0.02%，不影响本报告的结论（用到的函数都有 C）。

调用图：`edges.tsv` 行数 17,514 / 36,160 / 18,787 / 37,788。

输入 sha256（与 TOC 记录的明文哈希一致）：

| 段 | sha256 |
|---|---|
| GX80 pb1 | `018be7684957a41d6cab500a5246a6ff2661a64950f7310a32ad7f0425f30c0e` |
| GX80 pb2 | `5e4b44e6db4090621e623dd83bcad8b1399525c9c24991cbd28c3eefa14835fe` |
| GX9 pb1 | `d1e333a7aed0102fbf9b724e39da9167a395c572ae3f7425f2e7dd1f008599ee` |
| GX9 pb2 | `2231b4b8fe65dd4b0a6f91706c99e7f69394e70fed5b371e82737ca68fd8e4c4` |

## 3. 配对：`xmatch.py`（未改）

```sh
python tools/ghidra/xmatch.py out/ghidra_pb/gx80_pb1 out/ghidra_pb/gx9_pb1 -o out/ghidra_pb/xmatch_pb1.tsv
python tools/ghidra/xmatch.py out/ghidra_pb/gx80_pb2 out/ghidra_pb/gx9_pb2 -o out/ghidra_pb/xmatch_pb2.tsv
```

| 对 | 源函数 | 唯一 `exact` | `exact-multi` 组 | `strings` | TSV 行数 | 占比 |
|---|---|---|---|---|---|---|
| pb1 | 5,525 | **2,366** | 83 | 12 | 3,112 | 42.8% |
| pb2 | 17,069 | **5,268** | 924 | 22 | 363,400 | 30.9% |

判据与原报告一致：归一化 C body + 函数 `size` 都相同，且两侧都唯一才算 `exact`。
pb2 的 `exact-multi` 特别多（924 组、36 万行），因为 postboot2 里大量 12–40 字节的同构小桩，
归一化后完全一样——这些**没有**被当唯一配对用（`out/postboot_map_ghidra.tsv` 里只有 1 行走
`exact-multi`，且要求"站点指令与字节同时对上"才接受）。

## 4. 73 个 postboot 地址：`out/postboot_map_ghidra.tsv`

### 4.1 判定通道（每条都写进 `evidence` 列）

| # | 通道 | 规则 | 上限 |
|---|---|---|---|
| A | xmatch 唯一 `exact` | 函数级 1:1（body+size 完全相同），站点 delta 保留 | `high`（站点 ≥4 条助记符 + ≥半数字节一致） |
| B | fastmatch（`kit/fastmatch.py` 的 `FuncTable/DstIndex/score`） | token 相似度：`high` ≥0.90 且 margin ≥0.20，`medium` ≥0.82 且 ≥0.12 | `medium` |
| C | `exact-multi` 消歧 | 同构孪生里只有 1 个的站点指令+字节同时对上 | `medium` |
| D | `hook_sites.tsv` 交叉 | 同一 GX80 地址已有 high/medium 结论 | 沿用其 class |
| E | 锚点位移 | 两侧 unique 的 16 B 块做锚；前后锚 delta 一致或单侧锚很近，且站点 8/8 B 或 ≥6 条助记符一致 | `medium` |
| F | 字节唯一 | `bytes_v13` 8 B 在 GX9 同段里**唯一**（且 ≥3 种不同字节） | `medium` |
| — | 兜底 | 以上都不成立 → `REFUSE`，并把"最好的候选 + 分数 + 为什么不行"写进 evidence | — |

### 4.2 分布

```
73 行 -> high 14 / medium 10 / REFUSE 49        (定下 24，32.9%)
```

按"这个地址在 GX80 侧是什么"分层（这才是该看的口径）：

| 站点类型 | 行数 | high | medium | REFUSE | 说明 |
|---|---|---|---|---|---|
| 函数入口 | 22 | 9 | 7 | 6 | **73%** 定下；函数入口是本任务的主目标 |
| 函数内部（+delta） | 26 | 5 | 2 | 19 | 宿主函数被重写/变大，delta 不可平移 |
| 不在任何函数内（数据/表/段头） | 25 | 0 | 1 | 24 | 8 B 数据在 GX9 里 0 命中，无法定 |

命中通道：`exact` 12、fastmatch 7、hook_sites 交叉 2、`exact-multi` 1、锚点 1、字节唯一 1。

### 4.3 已定下的 24 条（节选 + 证据强度）

| v13 | 段 | dst | class | 证据（摘要） |
|---|---|---|---|---|
| `0x95d144` | pb1 | `0xc59628` | high | xmatch exact 1,036 B 函数；站点 8/8 助记符、8/8 B 相同（`push.w {r0-r11,lr}` 逐字节一致） |
| `0x964408` | pb1 | `0xc5a442` | high | xmatch exact（disp_swap 跳板，30 B）；站点 8/8 + 8/8 B |
| `0x972e5a` | pb1 | `0xc4420a` | high | xmatch exact；站点 8/8 + 8/8 B |
| `0x98cc56` | pb1 | `0xc49ce6` | high | xmatch exact（0x158 B）；站点 8/8 + 8/8 B |
| `0x970f78` | pb1 | `0xc42032` | high | 函数级 fastmatch 只有 0.694，但 `hook_sites.tsv` 的 6/6 窗口唯一结论为 high，交叉采纳 |
| `0x93d5c4` | pb1 | `0xcbd47c` | medium | fastmatch r=0.846 m=0.561（t2_dcw_measure），与 hook-hunter 独立结论一致 |
| `0x9622d4` | pb1 | `0xd61a68` | medium | fastmatch high r=1.000 m=0.619；站点 8/8 + 8/8 B |
| `0xd22cc8` | pb2 | `0x01083178` | medium | fastmatch high r=1.000 m=0.778；站点 8/8 助记符 |
| `0x98b31e` | pb1 | `0xc483ae` | medium | 不在任何函数内；两侧 unique 16 B 锚点 shift +0x17d090，前后 gaps 0x1c/0x24，站点 8/8 B + 8/8 助记符 |

（全 73 行见 TSV，`evidence` 列保留每个候选的分数/字节数。）

### 4.4 49 条 REFUSE 的硬证据

**所有 49 条**都做了长窗口检索：把 GX80 侧从该地址起的 16/24/32/48 字节原样到 GX9 同段里搜，
**47 条是 0 命中**（16/24/32/48 B 四级全 0），说明这些位置的内容在 GX9 里确实被改过（不是"没找"）；
另外 2 条（`0x1200000`/`0x1234566`）的模式本身全是 `00`，字节通道对它们没有信息量，也判 REFUSE。

按原因分：

| 原因 | 行数 | 举例 |
|---|---|---|
| 数据/表行，8 B 在 GX9 里不唯一或 0 命中，且无锚点 | 24 | `0xb24218`（`09 00…`，22 命中）、`0xb4ed40`（0 命中） |
| 宿主函数被重写：fastmatch 最高 0.32–0.67，站点助记符对不上 | 13 | `0xa578e4`（0x9aa B，best 0.443）、`0x966cf0`（0x128 B，best 0.647） |
| 宿主函数边界不同：delta 平移后落到函数外/数据区 | 6 | `0x972e6a`（+0x10 已超出对端 0x1a B 函数） |
| 站点在 Ghidra 未识别的区域（函数间隙） | 4 | `0x9721dc`/`0x9721f0`（在 `FUN_00ab2014` 之后 0x198 B） |
| postboot2 的 `src/g9_folder.c`/`expo.c` 一组 | 2 | `0xed9086`（best r=0.115）、`0x1037af4`（0 命中） |

> 注：`0x920000` / `0xd20000` 是**段头**行（`LOAD` magic）。TOC 已经给出段基址，
> 但段头内容本身在两代固件里不同（GX9 头是另一组 checksum/长度），按"不猜"原则仍判 REFUSE，
> 需要时可直接用 §1 的段基址，不必依赖这一行。

## 5. 8 个 REFUSE hook 站点：`out/hook_sites_ghidra.tsv`

### 5.1 先排除"搬到 postboot 去了"这个可能

8 个 GX80 地址全部在 **program** 段（`0x1308fc .. 0x28d4c4`，都 < `0x920000`）。
把它们各自送去和**全部 23,873 个 GX9 postboot 函数**（pb1 5,667 + pb2 18,206）打分：

| 站点 | GX80 宿主 | 对 GX9 postboot 最高分 |
|---|---|---|
| `fn_site` | `FUN_00217eba` | 0.175 |
| `setup_site` | 无（函数间隙里的 BL） | 0.500 |
| `sscan_site` | `FUN_00284a3a` | 0.500 |
| `g9_ae_ec` | `FUN_001308fc` | 0.367 |
| `grain_stub_b` | `FUN_00249f0c` | 0.098 |
| `ae_1f_offset` | `FUN_0012f9ba` | 0.145 |
| `usbcam_hdmi_present` | `FUN_0021a110` | 0.833（margin 0.000，12 B 同构桩家族） |
| `usbcam_hdmi_fmt` | `FUN_0028d4c4` | 0.229 |

**结论：没有一个搬到 GX9 postboot。**新表对这 8 个站点没有增量信息。

### 5.2 逐条（全部 REFUSE，但证据比原来更硬）

| 站点 | GX80 位置 | 新证据 | 结论 |
|---|---|---|---|
| `fn_site` | program `FUN_00217eba`（0x414 B，2 callers） | 对 GX9 program+pb1+pb2 全表 best `0x4215db6` r=**0.321** m=0.131；放宽到 0.70 后只有 1 个 caller 能对齐，投给 `0x4140904`（孤票）；站点 16/24/32/48 B 窗口 0 命中 | REFUSE |
| `setup_site` | program，**无 Ghidra 函数**：`0x232102` 是 `tbb` 跳表分派块里的 4 B `bl #0x3b82a6`，块起点 `0x2320f8` | 被调 `FUN_003b82a6` best r=**0.586** m=0.041（不足以定对端）；2 个 caller 都没到 0.70；站点 16–48 B 窗口 0 命中。**这是 Ghidra 漏建函数的那种 `tbb` 块，不是"postboot 没导入"** | REFUSE |
| `sscan_site` | `FUN_00284a3a`（0x26 B，8 callers） | best r=**0.381** m=0.000；3 个 caller 各投一个不同地址（`0x411917a`/`0x41988ce`/`0x419874c`），无多数；按被调签名 `[0x419924e, *]` 搜全 GX9 program 只中 `0x40336ca`（0x3c B、**3** 个被调，源是 2 个被调 38 B，不是同一函数）；窗口 0 命中 | REFUSE |
| `g9_ae_ec` | `FUN_001308fc`（0x5a B，5 callers） | best `0x4001128` r=**0.648** m=0.241（仍低于 0.82）；2 个 caller 分票（`0x400117a`/`0x42851c4`）；被调签名 `[0x4199f06,*,0x3fff954]` 在 GX9 program 里 **0 命中**；窗口 0 命中 | REFUSE |
| `grain_stub_b` | `FUN_00249f0c` +0x49c（0x620 B，1 caller） | 宿主 best `0x40ac14e` r=**0.591** m=0.433；唯一 caller 对不上（<0.70）→ 无票；站点 8 B `d8e91e10` 在 GX9 里 0 命中；窗口 0 命中 | REFUSE |
| `ae_1f_offset` | `FUN_0012f9ba` +0x30（0x60 B） | 宿主 best r=**0.323**；2 个 caller 都没到 0.70；`ldrh.w [ip,#0x76]` 这条在该函数里没有唯一对应；窗口 0 命中 | REFUSE |
| `usbcam_hdmi_present` | `FUN_0021a110`（0xc B，14 callers） | GX9 里有 **2 个归一化后完全相同的孪生**：`0x419d354`、`0x426b88a`（都 12 B、各 1 caller），且两者读的是**不同的标志字节**（`+1` vs `+2`）；3 个能对齐的 caller 分别投给 3 个**不同**的近似桩（`0x414a5ce`/`0x414394e`/`0x414e678`），无收敛；margin 0.000 | REFUSE（**并且**：GX9 里这个谓词不是"一个共享函数"，单点改写不成立，见 §5.3） |
| `usbcam_hdmi_fmt` | `FUN_0028d4c4`（0x6a B，1 caller） | best r=**0.246**；唯一 caller 对不上；站点窗口 0 命中 | REFUSE |

### 5.3 一条对 payload 有用、但会改施工方法的发现

`usbcam_hdmi_present` 在 GX9 不是"同一个 12 B 函数被多处调用"，而是**一组形态相同、读不同标志字节的小桩**：

```
GX9 0x419d354: ldr r0,[pc,#…] ; ldrb r0,[r0,#1] ; cmp r0,#1 ; beq … ; movs r0,#0 ; bx lr   (12 B)
GX9 0x426b88a: ldr r0,[pc,#…] ; ldrb r0,[r0,#2] ; cmp r0,#1 ; beq … ; movs r0,#0 ; bx lr   (12 B)
GX9 0x414394e: ldr r0,[pc,#…] ; adds r0,#0x30 ; ldrb r0,[r0,#1] ; cmp …                    (变体)
```

三者归一化后 body 一样（所以 `fastmatch` 给 1.000/margin 0.000），但**语义不同**。
NOVA 现在是"改这一个函数的 12 字节"，在 GX9 上要么改到错的谓词，要么改一个漏三个。
真要做，必须先确定 usbcam 走的是哪个标志（需要数据侧证据），再决定是单点还是多点改写。
这条属于"施工前必须知道"，不是"这次没找到"。同样地，`sscan_site`/`g9_ae_ec` 的对端很可能被
**内联**进调用者，单函数搜索天然搜不到——这也是 REFUSE 而不是"候选"的理由。

## 6. 还剩什么（以及怎么补）

| # | 剩余 | 量 | 现在为什么卡 | 下一步 |
|---|---|---|---|---|
| 1 | 函数入口行仍 REFUSE | 6 | 宿主函数在 GX9 被重写（r 0.32–0.72）或站点落在 `tbb`/数据区边界 | 用"被调函数签名 + 调用点形状"单独做这 6 个的手工比对；`0x966cf0`/`0xa3c17c` 值得优先 |
| 2 | 函数内部行 REFUSE | 19 | 宿主变大/重排，delta 不能平移 | 需要 GX9 侧函数内**指令级对齐**（difflib opcode 映射），不是地址平移 |
| 3 | 数据/表行 REFUSE | 24 | 8 B 值本身变了；无数据锚点 | 需要"数据段块对齐"（mask 指针后 32/64 B 块），属于 `data-match` 的口径，本报告不越界 |
| 4 | 8 个 hook 站点 | 8 | 对端在 GX9 program 且被重写/内联/复制 | 每条都要专门证据（见 §5）；`usbcam_hdmi_present` 要先定数据标志 |
| 5 | `gx80_pb2` 4 个函数 | 4 | 反编译进程死亡/超时 | `NOVA_DECOMP_TIMEOUT=120` 单函数重跑即可（不影响本报告用到的函数） |

**不建议**为了把数字做大而放宽阈值：本报告的 24 条里，`high` 全部满足"body+size 完全相同 +
站点 ≥4 条助记符 + ≥半数字节一致"，`medium` 每一行都写了具体分数或锚点证据。宁可 49 条 REFUSE。

## 7. 复现清单

```sh
cd nova-gx9 && . tools/ghidra/env.sh

# 1) 四段导入（约 6 分钟，四段并行）
tools/ghidra/import_postboot.sh gx80_pb1 out/gx80_dec/05_postboot1.bin 0xA60000
tools/ghidra/import_postboot.sh gx80_pb2 out/gx80_dec/06_postboot2.bin 0xE60000
tools/ghidra/import_postboot.sh gx9_pb1  out/gx9_dec/05_postboot1.bin  0xC40000
tools/ghidra/import_postboot.sh gx9_pb2  out/gx9_dec/06_postboot2.bin  0x1080000

# 2) 配对
python tools/ghidra/xmatch.py out/ghidra_pb/gx80_pb1 out/ghidra_pb/gx9_pb1 -o out/ghidra_pb/xmatch_pb1.tsv
python tools/ghidra/xmatch.py out/ghidra_pb/gx80_pb2 out/ghidra_pb/gx9_pb2 -o out/ghidra_pb/xmatch_pb2.tsv

# 3) 73 个地址 + 8 个 hook 站点（脚本在 out/ghidra_pb/_tools/，只读输入，幂等）
python out/ghidra_pb/_tools/build_postboot_map.py     # -> out/postboot_map_ghidra.tsv
python out/ghidra_pb/_tools/resolve_hook_sites.py     # -> out/hook_sites_ghidra.tsv
```

预期输出：`high 14 medium 10 REFUSE 49`；8 行 `REFUSE`。

## 8. 写入清单（已核对）

| 路径 | 说明 |
|---|---|
| `tools/ghidra/import_postboot.sh` | 新增（`import.sh` 未改） |
| `out/ghidra_pb/{gx80_pb1,gx80_pb2,gx9_pb1,gx9_pb2}/` | 四段导出（`.c` / `functions.json` / `functions.tsv` / `edges.tsv` / `summary.json` / 日志） |
| `out/ghidra_pb/xmatch_pb1.tsv`、`xmatch_pb2.tsv` | 配对表 |
| `out/ghidra_pb/_tools/*.py` | 上述三份判定脚本（可复跑） |
| `out/postboot_map_ghidra.tsv` | 73 行 |
| `out/hook_sites_ghidra.tsv` | 8 行 |
| `reports/postboot-ghidra.md` | 本报告 |

未触碰：`tools/ghidra/import.sh`、`out/postboot_map.tsv`（本来就不存在）、`out/hook_sites.tsv`、
`out/ghidra/` 下任何既有导出、以及 `reports/` 的其它文件。
