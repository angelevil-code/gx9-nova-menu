# NOVA-GX9 · `touch_scan` 定案（第二轮 · touch-verify）

> 2026-12-06 · 角色：touch-verify（独立复核，不是照抄上一份）
> 输入（只读）：`out/gx80_dec/03_program.bin`（GX80 V1.3，Ghidra 基址 `0x20000`）、`out/gx9_dec/03_program.bin`（GX9 V1.5，基址 `0x03E80000`）、`out/ghidra/gx80`、`out/ghidra/gx9_b3e8`、`out/ghidra_pb/*`、`out/ghidra/xmatch_gx80_gx9.tsv`、`out/semantic_map.tsv`、`out/gx9_port/gx9_addrmap_final.tsv`、`out/gx9_port/gx9_addrmap_union.tsv`、`out/batch_map.tsv`、`out/symbol_map.tsv`、`kit/semantic_match.py`、`repo/developer/src/*`。
> 产出：`out/touch_verdict.tsv`、本文件。**其它文件一字未改**（`gx9.h`、`symbol_final.tsv`、`_todo.json` 都没动）。

---

## 0. 一页纸结论

| 项 | 结果 |
|---|---|
| `touch_scan` 最终 class | **high** |
| 地址 | **`0x041f8db4`**（GX9 V1.5 program） |
| 第二条独立证据 | **出边 callgraph（不是调用者孪生）**：GX80 `touch_scan` `0x3701f2` 是触摸事件构造器 `FUN_0036fd68` 的**唯一**调用者；GX9 `0x41f8db4` 是 `FUN_041f8a8a` 的**唯一**调用者；`0x36fd68 ↔ 0x41f8a8a` 用**独立通道**成对（810 B = 810 B、共享精确映射 `0x34dbc↔0x41b1cb4`、同状态字段 `+8/+0x12`、同 4096 缩放常量、同 22 字节拷贝、同 5 tick 门、同状态结构体） |
| 反证怎么解释 | GX9 **换掉了触摸控制器**：GX80 `0x370092` 对寄存器 `0x1c` 的 15 个 2 字节序列、`0x4b` 标志在 GX9 全 0 次；raw packet 布局从 bytes 4/5/6+8/9/10 变成 1/2/3+6/7/8，x 比例从 `8/9`（约 720 raw）变成 `20/27`（约 864 raw）。**控制器层被换，事件构造器骨架保留**——这正是第二条证据 |
| 还需不需要真机 | 静态上已经够 high；真机断点仍建议做**最终确认**（§6 给了完整方案），但它不再是升 high 的前置条件 |

**一句话**：上一轮只看了“调用位/调用者”，这一轮找到了 `touch_scan` 的**出边**——它唯一调用的触摸事件构造器在两代之间是可独立配对、且被 GX9 同位置函数唯一调用的。入边（调用位）+ 出边（事件构造器）是两条不同的调用图边，互相独立，所以可以升 high；控制器常量为 0 不是“反证”，而是“控制器换型”的预期结果。

---

## 1. 口径与一处必须更正的旧数字

### 1.1 基址/偏移

- GX80 Ghidra 基址 `0x20000`；GX9 Ghidra 基址 `0x03E80000`；文件偏移 = 地址 − 基址。
- GX80 v1.2→v1.3 用 `repo/developer/tools/port13/addrmap_v12_v13.tsv`：`touch_scan 0x3700f6 → 0x3701f2`。
- 所有结论都用原始明文字节 + capstone 反汇编复算，不引用二手结论。

### 1.2 旧报告“8/8 已映射被调”是**过合并**造成的，实际是 6 个精确 + 1 个按调用位

旧结论（`reports/symbol-final.md` / `out/symbol_final.tsv`）写：GX80 调用者 `0x18236a`（494 B）28 个被调里 8 个已映射，GX9 调用者 `0x3f793c6`（524 B）27 个里 8/8 全中。

复核后必须更正：

1. **Ghidra 的 `0x18236a` 494 B 是过合并**。真实 task body 是 `0x18236a..0x182432`（200 B）：`0x18242e` 是 `pop.w {r0-r6,lr}`，`0x182432` 是尾跳 `b.w 0x16e0d8`。`0x182436..` 是紧邻的**另一个函数**（事件处理冷块，含 tbb 和 0xaa/0x76/0xa9/0xab/0xef 事件码分派），不属于 task body。
   同理 GX9 的真实 body 是 `0x3f793c6..0x3f79494`（206 B），`0x3f79498..` 是同一冷块的 GX9 版。
2. 真实 body 的调用表：GX80 **25** 个 `bl` 目标，GX9 **24** 个。
3. 精确映射且落在对方调用表里的只有 **6** 个（顺序一致）：

| # | GX80 | GX9 | class |
|---:|---|---|---|
| 4 | `0x2f09de` | `0x40e56b2` | exact |
| 11 | `0x2b8fc8` | `0x421acf4` | exact |
| 15 | `0x243c94` | `0x412c6c4` | exact |
| 20 | `0x351d62` | `0x426bf04` | exact |
| 23 | `0x18490c` | `0x3f96e84` | exact |
| 24 | `0x2d13d0` | `0x420dea0` | exact |

   第 7 个是 `touch_scan` 本身（GX80 第 21 个调用，GX9 第 20 个），按调用位。
4. 旧“8/8”里的另外 2 个精确被调 `0x16dba4`、`0x16dff0` 来自过合并冷块，**不是 task body 的调用**。所以正确口径是 **6 个精确 + 1 个按调用位**，不是 8/8。

这**降低了旧 medium 证据的账面数字，但没有推翻它**：6 个精确被调顺序一致、`0x351d62↔0x426bf04` 是 exact 且两侧都只有 1 个调用者（就是两个 task body）、相邻事件处理块的 6 个事件码 `{1,0x76,0xa9,0xaa,0xab,0xef}` 两侧完全相同、全局数据关系（触摸记录+0x28 队列指针、0x186a0 计数、消息码）逐项对应。

### 1.3 18 条指令窗（入边证据，复核后不变）

`0x1823f4..0x18241c` 与 `0x3f79456..0x3f7947e`：

```
GX80 001823f4 1028      cmp    r0, #0x10          | GX9 03f79456 1028      cmp    r0, #0x10          ==
GX80 001823f6 13db      blt    #0x182420          | GX9 03f79458 13db      blt    #0x3f79482          diff
GX80 001823f8 0020      movs   r0, #0             | GX9 03f7945a 0120      movs   r0, #1             diff
GX80 001823fa 00bf      nop                       | GX9 03f7945c 00bf      nop                       ==
GX80 001823fc 0146      mov    r1, r0             | GX9 03f7945e 0146      mov    r1, r0             ==
GX80 001823fe 7748      ldr    r0, [pc, #0x1dc]   | GX9 03f79460 8048      ldr    r0, [pc, #0x200]   diff
GX80 00182400 edf1f7fe  bl     #0x3701f2          | GX9 03f79462 7ff2a7fc  bl     #0x41f8db4         diff
GX80 00182404 60b1      cbz    r0, #0x182420      | GX9 03f79466 60b1      cbz    r0, #0x3f79482      diff
GX80 00182406 7549      ldr    r1, [pc, #0x1d4]   | GX9 03f79468 7e49      ldr    r1, [pc, #0x1f8]   diff
GX80 00182408 1620      movs   r0, #0x16          | GX9 03f7946a 1620      movs   r0, #0x16          ==
GX80 0018240a 754a      ldr    r2, [pc, #0x1d4]   | GX9 03f7946c 7e4a      ldr    r2, [pc, #0x1f8]   diff
GX80 0018240c 0023      movs   r3, #0             | GX9 03f7946e 0023      movs   r3, #0             ==
GX80 0018240e cde90204  strd   r0, r4, [sp, #8]   | GX9 03f79470 cde90204  strd   r0, r4, [sp, #8]   ==
GX80 00182412 9e20      movs   r0, #0x9e          | GX9 03f79474 c120      movs   r0, #0xc1          diff
GX80 00182414 cde90021  strd   r2, r1, [sp]       | GX9 03f79476 cde90021  strd   r2, r1, [sp]       ==
GX80 00182418 0e22      movs   r2, #0xe           | GX9 03f7947a 0e22      movs   r2, #0xe           ==
GX80 0018241a 0721      movs   r1, #7             | GX9 03f7947c 0821      movs   r1, #8             diff
GX80 0018241c cff170fc  bl     #0x351d00          | GX9 03f7947e f2f203fd  bl     #0x426be88         diff
```

18 条里 **8 条字节级完全相同**，10 条只差立即数/PC 相对字面量/调用目标；控制流结构、`cmp r0,#0x10` 守卫、`cbz r0` 返回判定、14 字节消息尾部完全一致。

---

## 2. 第二条独立证据：出边 callgraph（决定性）

### 2.1 先把 GX80 的“出边”钉死

`touch_scan 0x3701f2` 的唯一被调里，有一个 810 B 的**触摸事件构造器** `FUN_0036fd68`：

- 调用点：`0x370268 fff77efd bl #0x36fd68`（state 4）。
- `0x36fd68` 的调用者：**只有 `0x3701f2`**（Ghidra `callers=1`，`edges.tsv` 也是 `0x3701f2 → 0x36fd68`）。
- 它做什么：读全局状态 `0x1d7db78`（与 `touch_scan` 同一个结构体基址），做 5 tick 时间门；把原始触摸包解成 `st_touch_t`（x@+0、y@+2、xn@+4、yn@+6、st@+8、x2@+0xA…、st2@+0x12、gest@+0x14），最后 `FUN_00034dbc(record_copy_dst, param_1, 0x16)` 拷贝 22 字节。

### 2.2 `0x36fd68 ↔ 0x41f8a8a`：独立成对

| 证据 | GX80 `0x36fd68` | GX9 `0x41f8a8a` | 判定 |
|---|---|---|---|
| 函数大小 | 810 B | 810 B | **完全相同** |
| 指令/基本块/调用 | 313 / 81 / 6 | 351 / 94 / 5 | 同量级，同骨架 |
| 唯一调用者 | `0x3701f2`（touch_scan） | `0x41f8db4` | **对称** |
| 状态字段 | `param_1[4]`(+8)、`param_1[9]`(+0x12) | 同 | **==** |
| 状态迁移 | 1/3→2，否则 0 | 同 | **==** |
| 4096 缩放常量 | `0x280/0x1e0/0x27f/0x1df/0xfff` | 同 | **==** |
| 22 B 拷贝 | `0x34dbc` | `0x41b1cb4` | **精确映射**（xmatch exact） |
| 时间门 | `[global+0x24]`，<5 tick | 同 | **==** |
| 状态结构体 | `0x1d7db78`（= touch_scan 的基址） | `0x5ece5c8`（= 0x41f8db4 的基址） | **同构** |
| raw 包布局 | bytes 4/5/6 + 8/9/10 | bytes 1/2/3 + 6/7/8 | 不同（控制器换型） |
| x 比例 | `x*8/9`（约 720 raw） | `x*0x14/0x1b`=20/27（约 864 raw） | 不同（控制器换型） |
| 全局结构体偏移 | `+0x10` 分支 | `+0x1c` 分支 | 不同（结构体改版） |

补充：`semantic_match.py --probe 0x36fd68` 把 `0x41f8a8a` 排 **#1**（score 0.4633，next 0.3511，margin 0.1122，size 完全一致）；两边的 22 字节拷贝都走**同一个** `memcpy` 精确对 `0x34dbc↔0x41b1cb4`；两边都把 `param_1[4]`（st）和 `param_1[9]`（st2）在 1/3 时置 2、否则置 0——这正是 `st_touch_t` 的按下/移动/释放语义。两个构造器都正好 810 B（0x32A），且都与下一个函数首尾相接：GX80 `0x36fd68+0x32A = 0x370092`（控制器初始化），GX9 `0x41f8a8a+0x32A = 0x41f8db4`（扫描函数）——同一函数在两代构建里的布局信号也一致。

**为什么 raw 布局会不同**：GX9 换了触摸控制器（见 §3.3），原始包格式和 raw 分辨率都变了，所以构造器里的解包位运算和 x 比例跟着改；但“时间门 → 两点状态机 → 4096 归一化 → 去重 → 22 字节入队”的骨架、字段偏移、缩放常量、拷贝长度、状态结构体全部保留。这不是“相似”，是**同一构造器适配新控制器**。

### 2.3 GX9 的“出边”也唯一

- `0x41f8db4` 的唯一被调里，有 `FUN_041f8a8a`：调用点 `0x41f8e54 fff719fe bl #0x41f8a8a`（state 3）。
- `0x41f8a8a` 的调用者：**只有 `0x41f8db4`**（`callers=1`，`edges.tsv` 也是 `0x41f8db4 → 0x41f8a8a`）。

### 2.4 连 `movs r0,#0 vs #1` 都被解释掉：构造器的第二参数是坐标反相开关

- GX80 task body 传 `touch_scan(record, 0)`；`touch_scan` 原样把 `r0/r1` 带到 state 4 的 `bl 0x36fd68`，所以构造器收到 `param_2=0`。`0x36fd68` 里 `if (param_2 == 0) { ... } else { *param_1 = -(x - 0x27f); ... }`——`param_2` 是**坐标反相开关**。
- GX9 task body 传 `0x41f8db4(record, 1)`；`0x41f8db4` 把 `r8/r6` 原样带到 `bl 0x41f8a8a`，构造器收到 `param_2=1`，走反相分支。
- 所以 18 条指令窗里 `movs r0,#0`（GX80）vs `movs r0,#1`（GX9）不是随机改数，而是**面板坐标方向变了**（新控制器/新面板需要反相）。这把调用位的最后一个“语义差异”也解释成了硬件差异，而不是“换了个函数”。

### 2.5 为什么这是“第二条独立证据”，不是“调用者孪生的复述”

- **入边**（旧 medium 证据）：task body `0x18236a/0x3f793c6` 在同一个调用位调用 `touch_scan/0x41f8db4`。这是**任务 → 扫描函数**的边。
- **出边**（新证据）：`touch_scan/0x41f8db4` 是**同一个事件构造器**（`0x36fd68/0x41f8a8a`）的唯一调用者。这是**扫描函数 → 构造器**的边。
- 两条边取自**不同的代码**（task body vs 扫描函数本体），构造器对又由**它自己的 body/常量/被调**独立确认。所以它们是两条独立观察，不是同一句话换个说法。
- 这也正好落进项目自己的 high 口径：“callgraph + 结构/位置”（对照 `key_scan`：5/5 已映射被调 + hook 站点）。这里是“1/1 决定性被调（事件构造器）+ 调用位”。

**独立性反问**：如果只看入边，一个“重编译后把同一调用位换成另一个事件泵”的固件会被误判；如果只看出边，一个“也调用事件构造器”的别的函数会被误判。两条边同时命中，才把范围收到唯一函数。GX9 侧构造器 `callers=1`，所以出边没有第二个候选。

---

## 3. 五条思路逐条结果

### 3.1 触摸消息协议（结果：调用者侧强，被调侧不独立）

**GX80**（task body `0x18236a`；消息 1 发送 `0x2b8fc8`，消息 2 发送 `0x351d00`）：

- 记录指针：`0x01fc3bcc`（`st_touch_t`，22 B）；队列指针在 `record+0x28` = `0x01fc3bf4`。
- 消息 1（`FUN_000bd644()` 非 0 时）：`msg_snd(0x9e, 7, 0xe, 0, code=0xd230d, record+2, 0, -1)`。
- 消息 2（`touch_scan` 返回非 0 时）：`msg_snd(0x9e, 7, 0xe, 0, code=0xd240f, record=0x1fc3bcc, 0x16, -1)`。
- 坐标归一化：`local_43 = *pbVar1; if (0x3b < local_43) local_43 -= 0x3c;`；`cmp r0,#0x10` 守卫（timer > 0xf 才调用 touch_scan）。

**GX9**（task body `0x3f793c6`；消息 1 发送 `0x421acf4`，消息 2 发送 `0x426be88`）：

- 记录指针：`0x061f7ad4`；队列指针在 `record+0x28` = `0x061f7afc`（**同一 +0x28 关系**）。
- 消息 1：`msg_snd(0xc1, 8, 0xe, 0, code=0xe830f, record+2, 0, -1)`。
- 消息 2：`msg_snd(0xc1, 8, 0xe, 0, code=0xe8410, record=0x61f7ad4, 0x16, -1)`。
- 坐标归一化：完全相同的 `0x3b/0x3c`；完全相同的 `cmp r0,#0x10` 守卫；相同的 14 字节消息长度和 22 字节拷贝长度。

**结论**：协议**结构**（14 B 消息、22 B 记录、`+0x28` 队列、`0x3b/0x3c`、`0x10` 守卫）逐项保留；**所有数字 id 都换了**（mbx `0x9e→0xc1`、msg id `7→8`、消息码 `0xd230d/0xd240f→0xe830f/0xe8410`）。这证明的是**调用者/task 是同一个触摸任务**，不是被调身份。

**接收侧**：静态没找到。两个消息码在各自镜像里**只出现 1 次**（发送者的 literal pool），没有“接收函数拿它做比较”的字面量；mbx id 是 build 时分配的任务号，无法静态对号。接收侧这条通道**为负**，但不影响出边证据。

### 3.2 调用者孪生（结果：task 对可以到 high，但它本身不是被调的第二证据）

- 修正后的真实 body：GX80 200 B / 25 调，GX9 206 B / 24 调；6 个精确被调顺序一致 + touch_scan 按调用位（§1.2）。
- 唯一被调锚点：`0x351d62↔0x426bf04`（exact，各只有 1 个调用者，且就是这两个 task body）。这条是“任务 → 唯一小工具”的边，独立于 touch_scan 调用位。
- 相邻事件处理冷块（GX80 `0x182436..` / GX9 `0x3f79498..`）的事件码集合完全相同：`{1,0x76,0xa9,0xaa,0xab,0xef}`；其中 `0x76` 分支的目标 `0x1868da↔0x3f9dbea` 是 exact 映射，其余分派目标（`0x2f8b9a/0x2f8ba4/0x2f8e00/0x2f8da0/0x1652ce` vs `0x40e2f14/0x40e2f1e/0x40e318c/0x40e312c/0x40e317c`）未映射，但事件码顺序和分派结构一致。
- 结论：**调用者对（task body）可以按 high 写**，但它证明的是“这是同一个触摸任务”，不是“被调是 touch_scan”。把调用者 high 当成 touch_scan 的第二证据，会犯“同一个调用位换个说法”的循环。真正的第二证据是 §2 的出边。

### 3.3 GX9 触摸控制器换型（结果：确认换型，没找到新驱动）

**GX80 控制器初始化** `FUN_00370092`（336 B，路径 `0x3701f2 → 0x3703d4 → 0x370092`）：

- 对寄存器 `0x1c` 连续写 15 个 2 字节值（经 `FUN_003703a8` → `0x29d9c`）：
  `0x0b/0x6b, 0x1b/0x00, 0x2e/0x9c, 0x2f/0xff, 0x32/0xce, 0x33/0xff, 0x3c/0x11, 0x99/0x23, 0xc0/0x32, 0xc1/0x00, 0xc2/0x64, 0xc3/0x00, 0xc4/0x50, 0xc5/0x00, 0xd0/0xa0`。
- 另写 `0x4b` 到 `0x1d7db81`（触摸 ready 标志）。

**GX9 侧检查**：

| 检查 | 结果 |
|---|---|
| 5 个特征 16 位值 `0x6b0b/0x9c2e/0xce32/0x64c2/0x50c4` 在 program/pb1/pb2 反编译 C 里 | 上一轮结论：0 次。本轮不单独依赖这一条（GX80 是把它们拆成两个 byte 立即数写的，16 位形式本来就未必出现），改用下面三行更强的检查 |
| `movs r0,#0x4b; strb r0,[r1,#1]`（`4b20 4870`）在全 GX9 镜像 | **0 次**（GX80 有 2 处：`0x3701ec`、`0x3702b8`） |
| `r0=0x1c` + `r1=2` 的 `bl` 序列（k≥8） | GX9 **0 个**；GX80 唯一命中就是 `0x370092`（工具按 `r1=2` 计数 k=14；实际连写 15 次 `bl 0x3703a8`，callee 20 B） |
| GX9 所有 `r0=0x1c` 且 k≥5 的调用序列 | 只有 3 组：`0x4132c42→0x413cace`（k=9）、`0x41dfd1c→0x41b4d0c`（k=5）、`0x41dff96→0x41e8fb0`（k=7）/`0x40ee22c`（k=8）；它们分别是 GX80 **非触摸**例程 `0x208b44`（k=9）、`0x335dca`（k=5）、`0x336058`（k=7 + 5）的同调用数孪生，均不在触摸路径上 |
| “连续写同一基址 + 递增偏移”的 strh/str 循环 | 扫了 GX9 program/pb1/pb2：命中的都是数组/结构体拷贝（`sp`/`r1` 大偏移表），没有“设备寄存器块初始化”形态；没有一个被 `0x41f8db4` 调用或与它共享调用者 |

**结论**：GX9 **确实换了触摸控制器**（GX80 的 15 连写和 `0x4b` 标志全消失；GX9 的 `r0=0x1c` 序列全是别的设备的）。新控制器的驱动**没有在 program/pb1/pb2 里以“连续寄存器写”形态出现**（可能走 SPI 块传输、DMA、或别的寄存器号）。这解释了为什么 `touch_scan` 的本体重写、常量全无——但事件构造器（§2）保留了下来。

### 3.4 反汇编级 CFG 同构（结果：touch_scan 本体不同构；构造器骨架保留）

| 函数 | 字节 | 指令 | 基本块 | 边 | 调用 | 条件分支 | tbb | 回边 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| GX80 `0x3701f2` | 238 | 97 | 31 | 34 | 16 | 14 | 1（5 状态） | 1 |
| GX9 `0x41f8db4` | 172 | 75 | 18 | 26 | 8 | 9 | 0（4 状态比较链） | 1 |
| GX80 `0x36fd68` | 810 | 313 | 81 | 115 | 6 | 39 | 0 | 6 |
| GX9 `0x41f8a8a` | 810 | 351 | 94 | 144 | 5 | 54 | 0 | 13 |

- `touch_scan` 本体：**不同构**。31→18 块、16→8 调用、`tbb` 5 状态→4 状态比较链、状态字 `+0x14`→`+0x20`。这是“控制器状态机被重写”的直接后果，不是同一个函数体的重编译。
- 用 CFG 特征在 GX9 全 program 里搜最像 `0x3701f2` 的 150–400 B 函数：最近的是 `0x412f876`（238 B、98 指令、23 块），但反编译一看是**无关状态机**（状态值 9..0x11、`0x4b` 是错误码、没有触摸记录），排除。
- **构造器**：810 B = 810 B、81/94 块、6/5 调用、0 tbb、同状态字段/常量/拷贝——骨架保留。这是 §2 的根据。

### 3.5 结论：第二条证据存在（出边），不是“必须真机”

上一轮说“两条正证据都在调用者一侧”，这次补上了**被调一侧的第三条边**：`touch_scan → 事件构造器`。所以不再需要靠“必须真机”来收口；真机只做最终确认。

---

## 4. 反证与边界（不藏着）

1. **构造器对是“结构配对”，不是逐字节相同**。`0x36fd68` 与 `0x41f8a8a` 的 raw 解包位运算、x 比例、全局结构体偏移都不同（§2.2 表）。如果评审只接受“逐字节相同/逐指令同构”作为被调证据，那么构造器对只能算 medium，`touch_scan` 也应回退到 medium + 真机。我的判断是：810=810 + 共享精确 `memcpy` 对 + 同状态字段/常量/5 tick 门 + 同状态结构体 + semantic_match #1，已经超过“结构相似”，够 high；但这是个**可争议的门槛**，所以 §6 仍给真机方案。
2. **调用位函数可能不是“控制器扫描器”，而是“事件泵”**。GX9 的 `0x41f8db4` 做的是“等标志→取设备记录→拷 13 B→调事件构造器→返回新事件”，GX80 `touch_scan` 做的是“控制器状态机→调事件构造器→回调”。两者在**架构角色**上一致（task 每 poll 调一次、返回“有没有新事件”、驱动触摸消息），但内部职责划分变了。对 NOVA 的 hook 来说这**不影响**：`touch_tramp` 只需要“调用原函数→拿返回值→`touch_after` 读记录”，GX9 的 `0x41f8db4` 正好满足（它调构造器写 `0x61f7ad4`，返回新事件标志）。
3. **`0x41f8a8a` 的 `callers=1` 是静态结论**；如果运行时还有函数指针调用，出边的唯一性会被削弱。Ghidra `callers=1` + `edges.tsv` 单边 + 没有函数指针字面量指向它，目前没有反例。
4. **调用者 `0x18236a/0x3f793c6` 仍未进任何映射表**。本报告只用它做“同构 task body”的证据，没有把它写进 `gx9_addrmap_final.tsv`（按任务要求只写两个文件）。建议后续把它补成一条 high 映射（6 精确被调 + 18 指令窗 + 唯一被调锚点），但那是另一件事。
5. **旧“8/8”必须按 §1.2 更正**。如果后续报告继续引用 8/8，会把过合并冷块的两个被调算进 task body，证据口径就不对了。

---

## 5. 最终判定

**`touch_scan` = `0x041f8db4`，class = high。**

| 证据 | 类型 | 内容 |
|---|---|---|
| A（入边/位置） | task body → 扫描函数 | 18 条指令窗 8 条字节相同、10 条只差立即数/目标；`cmp r0,#0x10` 守卫、`cbz r0`、14 B 消息尾、`0x3b/0x3c` 归一化全同 |
| B（出边/callgraph） | 扫描函数 → 事件构造器 | `0x3701f2` 唯一调 `0x36fd68`；`0x41f8db4` 唯一调 `0x41f8a8a`；构造器对独立成立（810=810、`0x34dbc↔0x41b1cb4` 精确、同字段/常量/22 B 拷贝/5 tick 门/状态结构体） |
| C（协议） | task body 消息 | 14 B 消息、22 B 记录、`+0x28` 队列、`0x3b/0x3c`、`0x10` 守卫逐项保留；数字 id 全部重编号 |
| D（反证解释） | 控制器换型 | GX80 15×reg-0x1c、`0x4b` 在 GX9 全 0；GX9 的 `r0=0x1c` 序列全是非触摸例程的孪生；raw 720/8:9 → 864/20:27 |

按项目规则（high = 两条独立证据一致），A + B 是两条独立边，够 high。**如果团队只接受“被调逐字节/逐指令同构”**，则 B 降为结构证据、整体回退 medium，并按 §6 上真机——这是唯一的门槛分歧点，不是证据缺失。

---

## 6. 真机断点方案（最终确认，GX9 V1.5）

### 6.1 地址与观察点

| 用途 | 地址 | 说明 |
|---|---|---|
| 调用点 | `0x03F79462` | `bl 0x41F8DB4`，task body 内；每 poll 命中一次 |
| 扫描函数 | `0x041F8DB4` | 入口断点；返回时看 `r0` |
| 事件构造器 | `0x041F8A8A` | 调用点 `0x041F8E54`；参数 `r0=0x061F7AD4, r1=1, r2=0x0635685C` |
| 消息发送 | `0x0426BE88` | 调用点 `0x03F7947E`；参数 `r0=0xC1, r1=8, r2=0xE, r3=0`，栈 `[sp]=0xE8410, [sp+4]=0x061F7AD4, [sp+8]=0x16, [sp+0xC]=0xFFFFFFFF` |
| 状态字 | `0x05ECE5E8` | `0x5ECE5C8+0x20`，u32，期望 0→1→2→3 |
| 设备记录指针 | `0x05ECE5E0` | `0x5ECE5C8+0x18`，非 0 时才有原始包 |
| 触摸记录 `st` | `0x061F7ADC` | `0x61F7AD4+8`，u16，**1=按下、3=移动/保持、2=抬起** |
| 触摸记录 `x/y` | `0x061F7AD4 / 0x061F7AD6` | u16，期望 0..639 / 0..479 |
| `xn/yn` | `0x061F7AD8 / 0x061F7ADA` | u16，期望 0..4095 |
| `st2` | `0x061F7AE6` | `+0x12`，第二点状态 |
| 原始 13 B 缓冲 | `0x0635685C` | `0x41F8DB4` 在 state 3 从 `*(uint32*)0x05ECE5E0 + 0x1C` 拷 13 B 到这里 |
| 事件拷贝目标 | `0x0635686A` | `0x41F8A8A` 把 22 B 记录拷到这里 |
| 队列指针 | `0x061F7AFC` | `record+0x28` |

### 6.2 断点/观察点序列（通过判据）

1. **启动**：在 `0x041F8DB4` 入口下断，观察 `0x05ECE5E8` 从 0→1→2→3；`0x05ECE5E0` 在 state 3 前变为非 0。→ 证明状态机跑起来。
2. **空载**：不碰屏幕，连续放行 ≥100 次 poll。期望：`0x041F8DB4` 每次都被调用（每 poll 一次），返回 `r0=0`；`0x0426BE88` **不命中**。→ 证明它不是“每 poll 都发消息”的别的事件源。
3. **按下**：手指按屏幕。期望（在一个 poll 内）：
   - `0x041F8A8A` 命中，`r0=0x061F7AD4, r1=1, r2=0x0635685C`；
   - `0x061F7ADC`（`st`）变 1；
   - `0x061F7AD4/0x061F7AD6`（x/y）在 0..639/0..479，且随手指位置变化；
   - `0x041F8DB4` 返回 `r0=1`；
   - 紧接着 `0x0426BE88` 命中，参数 `r0=0xC1, r1=8, r2=0xE`，栈 `[sp]=0xE8410, [sp+4]=0x061F7AD4, [sp+8]=0x16, [sp+0xC]=0xFFFFFFFF`。
4. **移动/保持**：`st` 变 3，x/y 连续变化，消息继续按新事件发。
5. **抬起**：`st` 变 2，随后回 0。
6. **相关性**：把 `0x061F7AD4/0x061F7AD6` 的 x/y 与手指在屏幕上的物理位置对照（640×480 面板坐标；LCD 720×480 时 `x_lcd = x + x>>3`）。若对不上，说明记录不是触摸坐标或映射错。

### 6.3 失败判据（出现任一即说明映射有问题）

- 不碰屏幕时 `0x041F8DB4` 返回非 0，或 `0x0426BE88` 照发；
- 触摸时 `0x061F7ADC` 不按 1→3→2 走，或 x/y 不在 0..639/0..479；
- `0x041F8DB4` 返回非 0 但 `0x0426BE88` 不发（消息链断了）；
- `0x041F8A8A` 的 `r0` 不是 `0x061F7AD4`（说明记录指针变了）。

### 6.4 GX80 参考点（同一套观察，便于对照）

| 用途 | GX80 V1.3 |
|---|---|
| 调用点 | `0x00182400`（`bl 0x3701F2`），`r0=0x01FC3BCC, r1=0` |
| 扫描函数 | `0x003701F2` |
| 事件构造器 | `0x0036FD68`，调用点 `0x00370268` |
| 消息发送 | `0x00351D00`，调用点 `0x0018241C`，`r0=0x9E, r1=7, r2=0xE`，栈 `[sp]=0x000D240F, [sp+4]=0x01FC3BCC, [sp+8]=0x16` |
| 触摸记录 `st` | `0x01FC3BCC+8 = 0x01FC3BD4` |
| 状态字 | `0x01D7DB78+0x14 = 0x01D7DB8C` |

---

## 7. 复现命令（只读）

```bash
cd nova-gx9

# 1) 18 条指令窗（GX80 0x1823f4..0x18241c ↔ GX9 0x3f79456..0x3f7947e）
python - <<'PY'
from capstone import *
md=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
g80=open('out/gx80_dec/03_program.bin','rb').read(); g9=open('out/gx9_dec/03_program.bin','rb').read()
a=list(md.disasm(g80[0x1823f4-0x20000:0x182422-0x20000],0x1823f4))
b=list(md.disasm(g9[0x3f79456-0x3e80000:0x3f79484-0x3e80000],0x3f79456))
for x,y in zip(a,b):
    print(hex(x.address),x.mnemonic,x.op_str,'|',hex(y.address),y.mnemonic,y.op_str,'|','==' if (x.mnemonic,x.op_str)==(y.mnemonic,y.op_str) else 'diff')
PY

# 2) 事件构造器对：semantic_match 排名
python kit/semantic_match.py --probe 0x36fd68 --top 5

# 3) 构造器对：大小/被调/唯一调用者
python - <<'PY'
import csv,collections
def edges(p):
    d=collections.defaultdict(list); rev=collections.defaultdict(list)
    for r in csv.reader(open(p,encoding='utf-8'),delimiter='\t'):
        if r[0]=='caller_addr': continue
        a,b=int(r[0],16),int(r[1],16); d[a].append(b); rev[b].append(a)
    return d,rev
d80,rev80=edges('out/ghidra/gx80/edges.tsv'); d9,rev9=edges('out/ghidra/gx9_b3e8/edges.tsv')
print('0x36fd68 callers',[hex(x) for x in rev80[0x36fd68]],'callees',[hex(x) for x in d80[0x36fd68]])
print('0x41f8a8a callers',[hex(x) for x in rev9[0x41f8a8a]],'callees',[hex(x) for x in d9[0x41f8a8a]])
print('0x34dbc -> 0x41b1cb4 in xmatch:', '0x41b1cb4' in open('out/ghidra/xmatch_gx80_gx9.tsv',encoding='utf-8').read())
PY

# 4) 控制器常量：0x4b 写、r0=0x1c 序列
python - <<'PY'
import glob,os
def count(which,pat):
    p=bytes.fromhex(pat); n=0
    for fn in glob.glob(f'out/{which}_dec/*.bin'): n+=open(fn,'rb').read().count(p)
    return n
print('0x4b write  GX80',count('gx80','4b204870'),' GX9',count('gx9','4b204870'))
PY

# 5) CFG 特征（基本块/边/调用/tbb）
python - <<'PY'
import bisect, collections
from capstone import *
md=Cs(CS_ARCH_ARM,CS_MODE_THUMB); md.detail=True
BR={'b','b.w','beq','bne','bhs','blo','bhi','bls','bgt','ble','bge','blt','bcc','bcs','bmi','bpl','bvs','bvc','cbz','cbnz'}
def f(path,base,lo,size):
    ins=list(md.disasm(open(path,'rb').read()[lo-base:lo-base+size],lo))
    addrs={i.address for i in ins}; leaders={lo}
    for i in ins:
        if i.mnemonic in BR and i.operands and i.operands[-1].type==CS_OP_IMM:
            t=i.operands[-1].imm
            if t in addrs: leaders.add(t)
            leaders.add(i.address+2)
    ls=sorted(leaders); cur=collections.defaultdict(list)
    for i in ins: cur[ls[bisect.bisect_right(ls,i.address)-1]].append(i)
    edges=set()
    for a,body in cur.items():
        last=body[-1]; succ=[]
        if last.mnemonic in ('b','b.w') and last.operands and last.operands[0].type==CS_OP_IMM: succ=[last.operands[0].imm]
        elif last.mnemonic in ('cbz','cbnz'):
            if last.operands[-1].type==CS_OP_IMM: succ.append(last.operands[-1].imm)
            succ.append(last.address+2)
        elif last.mnemonic in BR and last.operands and last.operands[-1].type==CS_OP_IMM: succ=[last.operands[-1].imm,last.address+2]
        elif last.mnemonic.startswith('pop') or last.mnemonic=='bx': succ=[]
        else: succ=[last.address+2]
        for s in succ:
            if s in addrs: edges.add((a,s))
    return dict(bytes=size,instr=len(ins),blocks=len(cur),edges=len(edges),
        calls=sum(1 for i in ins if i.mnemonic in ('bl','blx')),
        cond=sum(1 for i in ins if i.mnemonic in BR and i.mnemonic not in ('b','b.w')),
        tbb=sum(1 for i in ins if i.mnemonic in ('tbb','tbh')),
        loops=sum(1 for a,b in edges if b<=a))
print('0x3701f2',f('out/gx80_dec/03_program.bin',0x20000,0x3701f2,238))
print('0x41f8db4',f('out/gx9_dec/03_program.bin',0x3e80000,0x41f8db4,172))
print('0x36fd68',f('out/gx80_dec/03_program.bin',0x20000,0x36fd68,810))
print('0x41f8a8a',f('out/gx9_dec/03_program.bin',0x3e80000,0x41f8a8a,810))
PY
```

---

## 8. 边界

- 只写了 `out/touch_verdict.tsv` 和本文件；`gx9.h`、`symbol_final.tsv`、`_todo.json`、映射表都没动。
- `T50` 可以在台账里按“high + 出边证据”关闭；`T36` 里 `touch_scan` 的 `#error` 可以按 high 放行（构建门禁仍受另外 875 处字面量/681 地址约束，与本报告无关）。
- §2 的构造器对是**结构配对**；如果团队把“逐字节相同”当成 high 的硬门槛，请按 §5 的回退路径处理（medium + §6 真机），不要把它当“已证”。
