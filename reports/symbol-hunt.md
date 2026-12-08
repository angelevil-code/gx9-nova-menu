# NOVA-GX9 · 未解析符号逐个狩猎报告

> 2026-12-05 · 角色：符号猎手
> 输入（只读）：`out/gx80_dec/03_program.bin`（GX80 V1.3，Ghidra 基址 `0x20000`）、`out/gx9_dec/03_program.bin`（GX9 V1.5，基址 `0x03E80000`）、`out/ghidra/gx80`、`out/ghidra/gx9_b3e8`、`out/ghidra_pb/*`、`out/gx9_sdk_report.json`、以及任务列出的全部现成产物。
> 产出：`out/symbol_map.tsv`、本文件。其它文件一字未改；`port/gx9/sdk/gx9.h` 未动。

---

## 0. 一页纸结论

| # | 符号 | GX80（V1.3） | GX9 | 置信度 | 主要证据（一句话） |
|---:|---|---|---|---|---|
| 1 | `key_scan` | `0x164f7a` | **`0x41b58a6`** | high | 5/5 已映射被调 + hook 站点 `bl` 目标直接对上 |
| 2 | `touch_scan` | `0x3701f2` | **`0x41f8db4`** | **medium** | 唯一调用者的 GX9 同构体在同一调用位改成它；函数体已重写 |
| 3 | `expo_ec_set` | `0x366418` | **`0x4020cdc`** | high | 被调 `0x41fd668` 精确映射 + 调用者同构体也指向它 |
| 4 | `quality_set` | `0x36c214` | **`0x4016838`** | high | 4/4 画质分类被调 + 同一嵌套链/同一尾巴 + 模块顺序 |
| 5 | `style_set` | `0x392174` | **`0x427f270`** | high | 同一 `0x41a6182` getter 两次 + 相邻三函数 (138/18/74 ↔ 148/18/70) |
| 6 | `quality_list` | `0x1d2100c` | — | **REFUSE** | RAM `.data` 表；GX80 引用者全部未映射，GX9 侧无静态字面量 |
| 7 | `egl_wait_client` | `0x98b31e` | **`0x47f83ae`** | high | 30 B 函数体逐字节相同（只有两条 BL 位移不同） |
| 8 | `lock13_acquire` | `0x2b5780` | **`0x406c278`** | high | 精确同构调用者 + 完全相同的 LDREX/STREX 取锁循环 |
| 9 | `lock13_release` | `0x2b5b20` | **`0x406c6d6`** | high | 同一调用者最后一步 + 完全相同的释放循环 |
| 10 | `plane_set_source` | `0xd027a` | **`0x405f850`** | high | 唯一序言 + 逐指令同构 + postboot1 恰好两次调用 |
| 11 | `mfa_open` | `0x2179de` | **`0x413fb72`** | high | 7/7 已映射被调，调用顺序一致 |
| 12 | `mfa_close` | `0x292d5e` | **`0x41a67e8`** | high | 3/3 已映射被调 + 关闭原语由 `mfa_raw` 交叉印证 |
| 13 | `mfa_raw` | `0x292be0` | **`0x41a660a`** | high | 2/2 已映射被调 + 事件骨架/超时完全同构 + token 0.97 |
| 14 | `mfa_modesel` | `0x292f1a` | **`0x41a69e6`** | high | 语义完全相同 + 紧跟精确锚点、偏移 +0x24 正好对上 |
| 15 | `mfa_mag` | `0x28cbae` | **`0x4189790`** | high | MFA 调度器同构体 `0x41a6cf8` 在对应位置调用它 |
| 16 | `hdmi_request` | `0x36b286` | **`0x425900e`** | high | 结构体相对偏移整体 +0x6c，控制流逐句相同，大小 70=70 |
| 17 | `vfmt_change` | `0x2b6c9a` | **`0x41b455e`** | high | 大小 76=76 + 同一 4 调用骨架 + 紧贴精确锚点 |
| 18 | `memmode_word` | `0x3c5b1f4` | — | **REFUSE** | RAM 字；GX80 侧就没有任何静态访问函数 |

**合计：18 个里定下 16 个（15 high + 1 medium），2 个 REFUSE。**

> 口径说明（很关键）：任务清单里的 `gx80` 是 **NOVA 用的 V1.2 地址**；Ghidra 分析的是 **V1.3 镜像**。两者不是同一个地址空间。
> 本报告先用仓库里权威的 `repo/developer/tools/port13/addrmap_v12_v13.tsv`（每行都带 `bytes_v12 == bytes_v13`、`+-16 B identical after relocation` 的哈希证据）把 V1.2 换成 V1.3，再在 V1.3 上做匹配；表里没有 `lock13_*` 两行，按相邻段 delta `+0xac` 推出并逐指令验证（见 §2.8/§2.9）。

---

## 1. 方法与证据通道

### 1.1 先查现成产物（避免重复劳动）

| 产物 | 结果 |
|---|---|
| `out/postboot_map.tsv` | **`egl_wait_client` 已经在这里**：`0x98b31e -> 0x047f83ae`，class **high**，`masked-body identical (size 30 B, unique both sides)`。所以它不是"找不到"，只是通道没覆盖。 |
| `out/batch_map.tsv` | `mfa_raw` 已有 `0x292be0 -> 0x41a660a`，class medium（ratio 0.840 / margin 0.488，当时按阈值判 medium）。 |
| `out/semantic_map.tsv` | `style_set` 的 best 候选已经是 `0x427f270`（0.445）、`mfa_raw` 是 `0x41a660a`（0.737）、`mfa_close` 是 `0x41a67e8`（0.581）、`mfa_open` 是 `0x413fb72`（0.558）。这些被本报告用独立通道确认。 |
| `out/hook_sites.tsv` | `key_site` 行给出 GX9 `bl 0x41b58a6 @0x41b5c12`——这是 `key_scan` 的决定性证据之一。 |
| `out/lfr_anchors.tsv` | 73 条公开锚点里没有这 18 个符号（只有 `0x03e80000` 入口等），不重复。 |
| `out/data_map.tsv` / `out/ram_map.tsv` | `quality_list` 根本不在 RAM 表里（`reports/ram-scout.md` 称 `L1_MISSING`）；`memmode_word` 有行但 `acc=0 / mapped=0`。 |
| `out/ghidra/xmatch_gx80_gx9.tsv` | 5,937 个 `exact`（body+size 唯一）+ 44,146 个 `exact-multi`，作为"已确认函数对"的基础图。 |

### 1.2 定向分析用的通道（每条结论至少两条）

1. **callee-graph**：把 GX80 函数的被调按已知精确映射翻成 GX9 地址，再找"调用了这些 GX9 函数"的目标函数。
2. **caller-twin**：GX80 调用者若能被精确映射到 GX9，则看它的 GX9 调用表/调用顺序，反推被调。
3. **position / bracketing**：目标函数两侧最近的可信锚点（exact）夹出的 GX9 区间；再结合函数大小、偏移、相邻三函数的尺寸序列。
4. **decompiled-C 结构**：Ghidra 反编译 C 的字段顺序、分支结构、调用顺序、event id、结构体相对偏移。
5. **特征指令**：cache/锁序言、`LDREX/STREX`、`disableIRQinterrupts`、`tbb` 跳转表、`sub sp,#0xd4` 等。
6. **字面量/常量**：`0x400cc`、`0x1b4`、`0x103b`、`0x5d`、`0x4b`、`0x1c/2` 等。
7. **跳转目标直接证据**：hook 站点 `bl` 目标；postboot1 的 `bl` 调用次数/位置。
8. **token 相似度**：`kit/semantic_match.py` 通道（只作辅助，不当唯一证据）。

### 1.3 判定规则（照任务书）

- `high` = 两条独立证据一致（例如 callgraph + 结构/位置；或逐字节相同 + 邻居精确对）。
- `medium` = 一条强证据（例如调用位唯一对应），但另一条本应存在的通道（函数体）明确不一致。
- `REFUSE` = 缺的是**数据/运行时**，不是"再多算一点"。

---

## 2. 逐符号结论与证据

### 2.1 `key_scan` → `0x41b58a6` · high

- 源：NOVA `0x164f82` → V1.3 `0x164f7a`（addrmap delta `-0x8`，`2de9f84f044641f0` 两侧相同），576 B，单调用者。
- **证据 A（callgraph，5/5）**：GX9 `0x41b58a6` 调用了 GX80 该函数全部 5 个已映射被调：
  `0x1647f6→0x41b504c`、`0x165586→0x41b5fa6`、`0x17644c→0x41e7de0`、`0x2c0a18→0x41bcc92`、`0x21ab2→0x40edea2`。
- **证据 B（hook 站点）**：`out/hook_sites.tsv` 的 `key_site`：GX80 被替换的 `bl 0x164f82 @0x1651d2`，在 GX9 的对应位置是 `bl 0x41b58a6 @0x41b5c12`（所在函数 `FUN_041b5bf4` 是 `FUN_001651b2` 的同构体）。这不是相似度，是同一逻辑调用点。
- 结构：两者都以"12 字 + 7 字状态块拷贝 + 置标志"结尾；GX9 版在头部多了一段 8 点滑动平均（576→798 B，+38%）。
- 辅助：token 0.71、struct 0.75；单调用者两侧一致。

### 2.2 `touch_scan` → `0x41f8db4` · **medium**（唯一非 high 的"定下"项）

- 源：`0x3700f6` → V1.3 `0x3701f2`（`2de9f0417f4d0426`），238 B，单调用者。
- **证据（调用位）**：GX80 唯一调用者 `0x18236a`（494 B，28 被调，`callers=0`）与 GX9 `0x3f793c6`（524 B，27 被调）在 **8/8 已映射被调** 上完全一致，且反编译 C 的结构逐句对应（同样的触摸记录块、同样的 `0x3b/0x3c` 处理）。
  该循环里 GX80 的 `FUN_003701f2(rec,0)`，在 GX9 同位置变成 `FUN_041f8db4(rec,1)`；两者都只有 1 个调用者，都把返回值当"是否产生新事件"判 `!=0`。
- **为什么只给 medium**：函数体确实被重写了：
  - GX80 238 B：`tbb` 跳转表，状态字在结构 `+0x14`，取值 0..4；
  - GX9 172 B：比较链，状态字在 `+0x20`，取值 0..3；
  - GX80 触摸控制器初始化常量 `0x6b0b/0x9c2e/0xce32/0x64c2/0x50c4` 在 GX9 全镜像中**一个都不存在**（已逐常数全库搜索）→ 触摸子系统在两代之间被换掉，字节/形状通道无法确认。
- 缺什么：真机确认。建议在 GX9 上对 `0x41f8db4` 下断点，看它是否在 task-14 里每扫描周期被调用、返回 1 时是否触发与 GX80 `0x3700f6` 相同的 msg。

### 2.3 `expo_ec_set` → `0x4020cdc` · high

- 源：`0x366338` → V1.3 `0x366418`（`10b503f05cfeed48`），24 B。
- **证据 A（callee）**：GX80 调用 `0x28defe`；GX9 `0x4020cdc` 调用 `0x41fd668`，而 `0x28defe→0x41fd668` 是 exact。
- **证据 B（caller-twin）**：GX80 的调用者 `0x3c6166` 精确映射到 `0x4297244`；`0x4297244` 的 GX9 被调里正好是 `0x4020cdc`。
- 结构：`FUN(...); x = get(*(u8*)(DAT+off)); *(u8*)(DAT2+off2) = x;`；GX9 多一条 `*(u32*)(DAT3+0x10)=1`。size 30 vs 24，token 0.76 / struct 0.92。

### 2.4 `quality_set` → `0x4016838` · high

- 源：`0x36c134` → V1.3 `0x36c214`（`2de9f0410546fff7`），202 B。
- **证据 A（callee 4/4）**：GX9 `0x4016838` 调用全部 4 个已映射的"画质分类"助手：`0x2118ce→0x41a1a9e`、`0x2118e6→0x41a1ac2`、`0x2118da→0x41a1ab6`、`0x211eba→0x41a2754`，并且是同一套"逐级 if 判画质类别，再按类别写不同模式字段"的链。
- **证据 B（结构 + 模块顺序）**：
  - 尾巴同为 5 调用 + `switchD_...::default()` 反编译伪迹（GX80 `FUN_003768a6/0x28e512/0x36c848/0x364940` ↔ GX9 `0x4209530/0x41fde42/0x41fda72/0x4202cf6/0x401e03e`）；
  - 同模块四函数顺序严格对应：GX80 `0x36c0e6(64)/0x36c126(130)/0x36c1a8(28)/0x36c214(202)` ↔ GX9 `0x40165d8(64)/0x4016658(190)/0x4016716(212)/0x4016838(274)`，其中 `0x36c0e6→0x40165d8` 是 exact。
- 别名核验：同模块的 `0x36c126` 对应 `0x4016658`（都调 `0x211eba→0x41a2754` 后接一串 `0x211e/0x211c` 助手），所以 `0x4016838` 不是它。
- 差异：GX9 多两条分类分支、写入宽度 u8→u16（202→274 B）。

### 2.5 `style_set` → `0x427f270` · high

- 源：`0x392078` → V1.3 `0x392174`（`70b58e4c06468b4d`），138 B。
- **证据 A（callee + 结构）**：GX80 调 `0x2b21ee`（exact → `0x41a6182`）。GX9 `0x427f270` 在同样的 `param_2==0` 两个分支里各调一次 `0x41a6182`，随后同样是
  `FUN(mode, style, DAT, *(s16)(X+idx)-1)` + 两次取值写回 + 末尾置 1。
- **证据 B（相邻函数尺寸序列）**：GX80 `0x392174(138) / 0x3921f8(18) / 0x39220a(74)` ↔ GX9 `0x427f270(148) / 0x427f304(18) / 0x427f316(70)`，三个函数按顺序一一对应（18 与 74 两个尾巴几乎不变）。
- 辅助：`semantic_match` 排名第 1（0.445）。
- 注意：`xmatch` 里的 `0x391ee0→0x42b4c72`、`0x392434→0x42b4d8c` 是**同体函数的另一份副本**（模块被复制过），不能用来夹这个区间；本结论用的是 `0x427f...` 这一份（相邻三函数序列 + C 结构都在这份上成立）。

### 2.6 `quality_list` → **REFUSE**

- 这是 RAM `.data` 的值表：`{u16 id, u8, u8 type, u32}` 行、`0xffff` 结束；NOVA `feat.c:223` 用它做隐藏画质。
- 为什么不是代码问题：`reports/ram-scout.md` 已把它标为 `L1_MISSING`——**连 917 地址表都不在**，是全表唯一一个"在 923 地址宇宙里但不在 917 表"的 RAM 地址。
- 已有的静态事实：GX80 镜像里有 11 处字面量引用（`0x209fa0/0x20a3a8/0x20a7e8/0x232db4/0x3a1404/0x3bc074` 6 处 code + `0x1d24320/0x1d24440/0x1d24538/0x1d245b0/0x1d28440` 5 处 data，正好是 NOVA 的 `QL_REF_CODE[6]` + `QL_REF_DATA[5]`）。但这些引用所在的函数 `0x209f7c / 0x20a34e / 0x3a142c / 0x3bbd14` **全部没有 GX9 映射**（exact/union/semantic/batch 都没有）。
- 为什么不能硬推：GX9 的 RAM 布局和 GX80 不同，`0x1d2100c` 在 GX9 镜像里不是任何 32 位字；等价表是**运行时初始化**的，静态镜像里没有"这张表的内容"可以直接搜索。
- 解锁条件：GX9 真机 RAM dump（或把上述 4 个菜单消费者映射出来，读它们 GX9 侧字面量池里的表指针）。给了就能定，且可以直接复用 NOVA 的 `ql_point` 思路。

### 2.7 `egl_wait_client` → `0x47f83ae` · high（现成产物已定）

- 源：`0x98b31f`（= 函数 `0x98b31e` 的 Thumb 指针），postboot1，30 B。
- 证据：GX9 `0x47f83ae` 的 30 字节与 GX80 **逐字节相同**，只有两条 `bl` 的位移因重定位不同：
  `70b543f20005fef7c3fc040005d0a168fef731fea84202d06060002070bd`
  （`push {r4,r5,r6,lr}; movw r5,#0x3000; bl ...; ldr r1,[r4,#8]; bl ...; cmp r0,r5; beq; str r0,[r4,#4]; movs r0,#0; pop`）。
- 另有 `out/postboot_map.tsv` 的 high 行 + 邻居精确对 `0xacb302→0xc48392`、`0xacb342→0xc483d2` 把同一个 `+0x1C` 偏移钉死。
- 交付地址：函数 `0x047f83ae`；若按 Thumb 指针写，是 `0x047f83af`。

### 2.8 `lock13_acquire` → `0x406c278` · high

- 地址口径：`0x2b5781` 是 V1.2 函数 `0x2b5780` 的 `|1` 指针。addrmap 没有这个符号，但同段 `0x2b5780→0x2b582c (+0xac)` 是 high；据此 V1.3 函数 = `0x2b582c`，实测其函数体的确是自旋锁取锁。
- **证据 A（caller-twin）**：GX80 包装函数 `0x2b59d6`（3 被调）在 GX9 精确映射到 `0x406c552`（3 被调），调用顺序一致：先 `FUN(0x13,&ctx)`，再写表，最后释放。
- **证据 B（特征指令）**：两函数同为
  `disableIRQinterrupts(); do{ ldrex; if bit0==0 {strex set bit0} } while(...); barrier(0); *ctx = flags<<0x1b;`
  连 `param*0x40 + base`（GX9 base `0x60000` vs GX80 `0x3b40000`）和 58 B 大小都一致。
- GX9 = **`0x406c278`**。

### 2.9 `lock13_release` → `0x406c6d6` · high

- 地址口径：`0x2b5b21` = V1.2 函数 `0x2b5b20` 的 `|1`；同段 `0x2b5b20→0x2b5bcc (+0xac)`，实测为释放函数。
- **证据 A**：同一个精确包装 `0x406c552` 的最后一步 `FUN(0x13,&ctx)`。
- **证据 B**：两函数同为
  `barrier(0x1860 vs 0xf78); do{ ldrex; } while(!exclusive); clear bit0;`
  52 B = 52 B。
- GX9 = **`0x406c6d6`**。

### 2.10 `plane_set_source` → `0x405f850` · high

- 源：`0xd027a`（V1.3 同址，`2de9f04fb5b00446`），666 B。**Ghidra 两侧都没把它识别成函数**（GX80 `0xd027a` 落在 `0xd001e` 之后的空洞里；GX9 `0x405f850` 同样在 `0x405f4e4` 之后的空洞里），所以所有基于 Ghidra 函数表的工具都天然漏掉它——这正是它一直 REFUSE 的原因。
- **证据 A（逐指令同构）**：GX9 `0x405f850` 有唯一序言
  `push.w {r4-r8,sb,sl,fp,lr}; sub sp,#0xd4; mov r4,r0; movs r0,#0; mov r6,r1; movs r1,#0x44; ... memcpy(sp+0x14,0x44)`，
  之后约 0x80 条指令与 GX80 一一对应：同样的结构字段读取顺序 `0/4/8/c/18/1c/10/14`、同样的 `(x+0x3f)>>6`、同样的 `mode==1` 分支到 `0x41b470e`（= `0x2b6d5a` 的 GX9 同构体）、同样的字面量表 `[r2, r1<<2]`、同样的 `0x2d` 字段、同样的 `(0,0xc,0xf0/0xf7)` 键值写入。
- **证据 B（映射被调）**：`0x34ce8→0x41b4cb8`（memset，exact）、`0xd4fda→0x406e49a`（权限检查，exact）、`0x2b5a76→0x406c47c`（GX9 通过 38 B 包装 `0x406c5f2` 调用）。
- **证据 C（postboot 调用点）**：GX80 postboot1 对 `0xd027a` 恰好 2 次调用（`0x970f78`、`0x97249c`，与 `src/disp.c` 的 `SRC_SITE0/1` 完全一致）；GX9 postboot1 对 `0x405f850` 也恰好 2 次（`0x47f2032`、`0x47f328c`）。
- 结论：GX9 = **`0x405f850`**（估算 900 B 到 `0x405fbd0` 的 `pop.w {...,pc}`；GX80 666 B，GX9 分支更多）。

### 2.11 `mfa_open` → `0x413fb72` · high

- 源：`0x21795e` → V1.3 `0x2179de`（`2de9f84f06469748`），230 B。
- **证据（callee 7/7）**：`0x292bc8→0x41a65f2`、`0x292c88→0x41a66ce`、`0x2940fa→0x418630a`、`0x29408e→0x418629e`、`0x247e98→0x425baf2`、`0x37903a→0x4230294`（6 条 exact），`0x294bba→0x41a7d1c`（union high，semantic 0.689 / margin 0.345）。
- 结构：同样的三层门禁 `if (DAT+0x1c && DAT+0x20)` → 录制/模式检查 → `param_1 3/2` 与 `0x294bba` 检查；同样的后续调用顺序与 `param_2==3/4` 分叉。252 B vs 230 B。

### 2.12 `mfa_close` → `0x41a67e8` · high

- 源：`0x292cb2` → V1.3 `0x292d5e`（`f8b50024dbf00af8`），128 B。
- **证据（callee 3/3）**：`0x292c88→0x41a66ce`、`0x230456→0x417e732`、`0x369c98→0x40258fe`。
- 交叉印证：未被映射的关闭原语 `0x23785c→0x40a0e6e` 在 `mfa_raw` 的候选 `0x41a660a` 里也出现，两条独立结论互锁。
- 结构：同样的"读状态、`0x5d` 事件、清 `+3/+2/+0x18` 字段、必要时 `FUN(0x5d)`"；130 B vs 128 B。

### 2.13 `mfa_raw` → `0x41a660a` · high

- 源：`0x292b34` → V1.3 `0x292be0`（`f8b5d84d0e46d549`），282 B。
- **证据（callee 2/2）**：`0x28cb58→0x4189740`（就是 mfa_mag）、`0x216538→0x413cace`。
- 结构：事件 id 骨架同形 `0x103d/0x112f/0x112e` vs `0x103b/0x1119/0x1118`，同样的 `0x5d` + `10000 ms`，同样的 `state[3]/[4]` 处理；token 0.97、struct 1.00；278 B vs 282 B。
- 说明：`batch_map` 当时只给 medium 是因为它的"margin"规则；本报告加上 callgraph + 结构两条独立证据后升为 high。

### 2.14 `mfa_modesel` → `0x41a69e6` · high

- 源：`0x292e6e` → V1.3 `0x292f1a`（32/34 B 级小函数）。
- **证据 A（语义）**：两者都是 `if (x==0) return 1; if (x==1) return (flag?3:2); return 0;`，仅 flag 的取址不同（`+0x17a` vs 字面量指针）。
- **证据 B（位置）**：GX9 的精确锚点 `0x41a69c2` 是 GX80 `0x292ef6` 的 exact 映射，而 `0x292f1a - 0x292ef6 = 0x24`；GX9 的 `0x41a69c2` 大小正好也是 `0x24`，下一个函数就是 `0x41a69e6`。两个偏移同时对上。
- 辅助：imm 0.61、struct 0.97。

### 2.15 `mfa_mag` → `0x4189790` · high

- 源：`0x28cb02` → V1.3 `0x28cbae`（28 B）。
- **证据（caller-twin 反推）**：GX80 的 MFA 调度器 `0x293216`（11 被调，正好包含 open/close/modesel/mag）在 GX9 有同构体 `0x41a6cf8`（11 被调，含同样四个 MFA 目标 + 同样的 `0x41a66ce/0x418630a/0x41868b8/0x41ad5fa/0x4241b1a`）；该同构体调用 `0x4189790` 的位置，正好对应 GX80 调 `0x28cbae` 的位置。
- 结构：两者都"往两个字段各写一个 u16，再调助手并尾跳"；26 B vs 28 B。
- 备注：GX80 的 `0x28cbae` 也直接映射到 `0x4189740`? 不是——`0x4189740` 是它前一个函数 `0x28cb58` 的 exact 映射；`0x4189790` 才是它本身（同区间内 5 个同形 setter 中的正确那一个）。

### 2.16 `hdmi_request` → `0x425900e` · high

- 源：`0x36b1a6` → V1.3 `0x36b286`（70 B）。
- **证据（结构 + 偏移）**：两者同为
  `memcpy(DAT+off, param_1, 0x30/0x3c); if (DAT[+r] != 4) { if (DAT[+r0] == 2) DAT[+r] = 5; } DAT[+r2] = 0; if (DAT2[8/4]==0||==1) ret = FUN(param_2);`
  GX9 的所有结构体相对偏移整体 `+0x6c`（`-0x30/-0x2c/-0x20 → +0x3c/+0x40/+0x4c`），控制流逐句相同；tail `0x36b12a→0x4258e64`。
- token 0.90、struct 1.00、70 B = 70 B。

### 2.17 `vfmt_change` → `0x41b455e` · high

- 源：`0x2b6bee` → V1.3 `0x2b6c9a`（76 B）。
- **证据 A（结构）**：GX9 `0x41b455e` 与 GX80 是同一套四调用骨架：
  `FUN(param_1,0,*param_1,param_1[1..5],param_1[7/9]); thunk(DAT∓0x48); FUN(param_1,param_2,DAT); thunk`。
- **证据 B（位置 + 大小）**：76 B = 76 B，且它紧贴精确锚点 `0x41b45aa`（= GX80 `0x2b6ce6`），前后无空隙。
- token 0.90、struct 1.00。

### 2.18 `memmode_word` → **REFUSE**

- 这是 RAM 字（当前内存模式；`0x18` = 录制模式的实时取景），不是函数。
- GX80 侧：`reports/ram-scout.md` / `out/ram_map.tsv` 结果 `src_gate=1, acc=0, mapped=0, raw_word=0`，理由是
  "no static accessor; address absent from the image as a 32-bit word (source-only struct field)"。
  也就是说，**GX80 固件自己也没有任何函数用静态立即数/字面量读它**；只有 NOVA 自己的 `p_peek32(0x03c5b1f4)` 读。
- GX9 侧：RAM 布局不同，镜像里没有 `0x3c5b1f4` 这个字，也没有可用的"同页锚点"（最近的已推断锚点相距 `0x1bea83c`，纯外推，按项目铁律不能算）。
- 解锁条件：GX9 真机 RAM dump；或者先映射出一个会读该字段的 GX9 访问函数（目前 `acc=0`，没有这样的函数可映射）。

---

## 3. 为什么有些确实找不到（而不是没努力）

| 符号 | 缺的到底是什么 | 现在能确定的 | 拿到什么就能定 |
|---|---|---|---|
| `quality_list` | **GX9 运行时的 `.data` 表地址** | GX80 侧：表结构 `{u16 id,u8,u8,u32}`、`0xffff` 结束、6 个 code 引用 + 5 个 data 引用（地址已列出）；GX9 侧：无静态桥 | GX9 RAM dump；或映射出 `0x3a142c`/`0x3bbd14`/`0x209f7c`/`0x20a34e` 中任意 1-2 个，读其 GX9 字面量池 |
| `memmode_word` | **GX9 的 RAM 地址 + 一个访问函数** | GX80 侧该字连静态访问函数都没有（`acc=0`）；`0x18` 的语义明确 | GX9 RAM dump；或找到一个 GX9 函数确实读它（目前为 0） |

这两个都属于"数据/运行时"缺口，不是代码匹配缺口：**再多的反编译/相似度也不会把它们变出来**，硬给地址就是猜，违反本项目"不猜"的铁律。

---

## 4. 复现要点（只读命令）

```bash
cd nova-gx9

# 0) V1.2 -> V1.3 地址口径
grep -E '^(0x164f82|0x3700f6|0x366338|0x36c134|0x392078|0xd027a|0x21795e|0x292cb2|0x292b34|0x292e6e|0x28cb02|0x36b1a6|0x2b6bee)\b' \
  repo/developer/tools/port13/addrmap_v12_v13.tsv

# 1) 现成产物先查
grep -P '^0x98b31e\t' out/postboot_map.tsv
grep -P '^0x292be0\t' out/batch_map.tsv
grep -P '^key_site\t' out/hook_sites.tsv

# 2) 精确函数对（本例用的映射基础）
python kit/semantic_match.py --probe 0x392174 --top 5

# 3) egl_wait_client 逐字节复核（应为同一串 hex）
python - <<'PY'
g80=open('out/gx80_dec/05_postboot1.bin','rb').read()
g9 =open('out/gx9_dec/05_postboot1.bin','rb').read()
print(g80[0x98b31e-0x920000:0x98b31e-0x920000+30].hex())
print(g9 [0x47f83ae-0x47f0000:0x47f83ae-0x47f0000+30].hex())
PY

# 4) plane_set_source 的两侧 postboot 调用点（应各 2 条）
#    GX80: 0x970f78, 0x97249c ; GX9: 0x47f2032, 0x47f328c
#    见 §2.10 的 BL 扫描方法
```

---

## 5. 风险与边界

1. **`touch_scan` 是唯一 medium**：调用位证据很强，但函数体重写、触摸控制器常量全换，必须真机确认后才能进 `high` 门槛。
2. **GX9 地址都是函数起始（偶数）**；`egl_wait_client` 若要写进 `FW(...)` 宏按 Thumb 指针应为 `0x047f83af`，`lock13_*` 同理在调用时 `|1`。
3. **`plane_set_source` 不在 Ghidra 函数表里**（两侧都是空洞）。如果以后有人重跑 Ghidra，建议把 `0x405f850` 手工 seed 成函数，否则它会一直从工具链里漏掉。
4. 本报告没有改 `port/gx9/sdk/gx9.h`；生成器重跑后，§0 表里 15 个 high + 1 个 medium 可直接落地址，2 个 REFUSE 仍需保持 `#error`。
