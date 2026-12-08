# NOVA-GX9 · 最后三个符号定案报告（touch_scan / quality_list / memmode_word）

> 2026-12-05 · 角色：symbol-final
> 输入（只读）：`out/gx80_dec/03_program.bin`（GX80 V1.3，基址 `0x20000`）、`out/gx9_dec/03_program.bin`（GX9 V1.5，基址 `0x03E80000`）、`out/ghidra/gx80`、`out/ghidra/gx9_b3e8`、`out/ghidra_pb/*`、`out/ram_reads/*`、`out/ram_snap/live/*`、`out/symbol_map.tsv`、`out/ghidra/xmatch_gx80_gx9.tsv`、`out/semantic_map.tsv`、`out/ram_candidates_v2.tsv`、`out/ram_accessor_map.tsv`、`reports/ram-live-state.md`、`repo/developer/src/*`、`repo/developer/tools/port13/addrmap_v12_v13.tsv`。
> 产出：`out/symbol_final.tsv`、本文件。**其它文件一字未改**（`gx9.h` 未动）。

---

## 0. 一页纸结论

| 符号 | GX80（V1.3 口径） | GX9 | 置信度 | 一句话 |
|---|---|---|---|---|
| `touch_scan` | `0x3701f2`（V1.2 `0x3700f6`） | **`0x041f8db4`** | **medium（保持）** | 调用位通道升级到指令级，但函数体与触摸控制器常量通道是**负**的，无法升 high |
| `quality_list` | `0x1d2100c`（DRAM）/ ROM `0x7727f8` | **`0x05eb23c0`** | **high** | 22 行表与 GX80 7 行表同构，**6/6 共享 id 的行载荷逐字节相同**，且真机 RAM 读回与 ROM 初始化副本逐字节一致 |
| `memmode_word` | `0x3c5b1f4` | **REFUSE** | **不能定** | 前提要更正：GX80 其实有访问函数（postboot1 `0x92a360`）；GX9 侧只找到 3 个结构候选，缺一次"切模式"的真机差分 |

**定下 1 个 high、1 个 medium、1 个 REFUSE。** 两个"不能升/不能定"都是**证据通道本身为负**，不是没算够。

---

## 1. 口径与前提（先钉死，否则地址全错）

1. **GX9 基址 = `0x03E80000`**（不是 `0x04000000`）。
   用一条独立字节比对确认：GX80 `0x000201ec` 的 48 B 函数体，在 GX9 里对应 `0x0426c194`；按 base `0x03E80000` 算文件偏移 `0x3ec194`，48/48 字节相同；按 base `0x04000000` 算偏移 `0x26c194`，不相同。
   → `out/ghidra/gx9/`（base `0x04000000`）是**另一次错误基址的导出**，本报告一律用 `out/ghidra/gx9_b3e8/`；`out/ghidra/xmatch_gx80_gx9.tsv` 的 dst 地址是按正确基址写的（可对上）。
2. **GX80 V1.2 → V1.3**：用仓库权威 `repo/developer/tools/port13/addrmap_v12_v13.tsv`。
   - `touch_scan`：`0x3700f6 → 0x3701f2`（函数体 `2de9f0417f4d0426` 两侧同）。
   - `memmode_get`：该段 delta `+0xac`（`0x2b6e64 → 0x2b6f10`，文件内 high），故 `0x2b6fca → 0x2b7076`（Ghidra 函数入口正好是 `0x2b7076`）。
3. 本报告所有"行/字"结论都用**原始明文字节**复算，不引用二手结论；上一份 `reports/symbol-hunt.md` 关于 `quality_list`/`memmode_word` 的两条 REFUSE 结论**不成立**（见 §3、§4）。

---

## 2. `touch_scan` → `0x041f8db4` · **medium（不能升 high）**

### 2.1 已有 medium 证据的复核（比原来更硬）

| 项 | GX80 | GX9 |
|---|---|---|
| 被调函数 | `0x3701f2`，238 B，callers=1 | `0x41f8db4`，172 B，callers=1 |
| 唯一调用者 | `0x18236a`，494 B，callers=0 | `0x3f793c6`，524 B，callers=0 |
| 调用点 | `bl 0x3701f2 @0x182400` | `bl 0x41f8db4 @0x3f79462` |
| 调用者被调 | 28 个，其中 8 个有映射 | 27 个，**8/8 全部落在里面** |

**新增的指令级证据（调用者同构体）**：从 `cmp r0,#0x10` 起的 18 条指令与 GX9 同位置逐条对齐，**8 条指令文本/字节完全相同**，其余 10 条只差立即数/PC 相对字面量/调用目标（无一条控制流结构不同）：

```
GX80 0x1823f0                     GX9 0x3f79452
cmp  r0, #0x10                  | cmp  r0, #0x10            ==
blt  0x182420                   | blt  0x3f79482
movs r0, #0                     | movs r0, #1              (第二实参 0 -> 1)
nop                             | nop                      ==
mov  r1, r0                     | mov  r1, r0              ==
ldr  r0, [pc, #0x1dc]           | ldr  r0, [pc, #0x200]    (记录指针)
bl   0x3701f2                   | bl   0x41f8db4
cbz  r0, 0x182420               | cbz  r0, 0x3f79482       (返回判定)
ldr  r1, [pc, #0x1d4]           | ldr  r1, [pc, #0x1f8]
movs r0, #0x16                  | movs r0, #0x16           ==
ldr  r2, [pc, #0x1d4]           | ldr  r2, [pc, #0x1f8]
movs r3, #0                     | movs r3, #0              ==
strd r0, r4, [sp, #8]           | strd r0, r4, [sp, #8]    ==
movs r0, #0x9e                  | movs r0, #0xc1           (消息 id)
strd r2, r1, [sp]               | strd r2, r1, [sp]        ==
movs r2, #0xe                   | movs r2, #0xe            ==
movs r1, #7                     | movs r1, #8              (子 id)
bl   0x351d00                   | bl   0x426be88
```

调用者反编译 C 还逐句同构：同样的触摸坐标归一化 `local_44 = 0x3b < local_43; if (...) local_43 -= 0x3c;`、同样的 5 字节事件记录打包、同样的 `0x16` 超时参数。**所以"调用者孪生"这条不是相似度，是同一逻辑调用点。**

### 2.2 任务要求的独立检查（结果：**负**）

**(a) GX9 那个函数里有没有触摸控制器常量/寄存器序列？→ 没有。**

先纠正一个位置问题：GX80 的触摸控制器初始化常量不在 `0x3701f2` 本体里，而在它的**被调链**：

```
0x3701f2  --bl @0x370262-->  0x3703d4  --bl @0x3703d6-->  0x370092
```

`FUN_00370092`（336 B）做的是**对寄存器 `0x1c` 连续写 15 个 2 字节值**：

```
0x6b0b, 0x1b, 0x9c2e, 0xff2f, 0xce32, 0xff33, 0x113c, 0x2399,
0x32c0, 0xc1, 0x64c2, 0xc3, 0x50c4, 0xc5, 0xa0d0
```

（`FUN_003703a8(0x1c,2,&local)` ×15，最后写 `DAT+1 = 0x4b`。）

在 GX9 侧逐项查：

| 检查 | 结果 |
|---|---|
| 5 个常量出现在任何反编译函数里？ | **0**（program 19,183 + pb1 5,667 + pb2 18,206 份反编译 C 全扫） |
| 任何函数有 `(reg,2,&)` 连续寄存器写序列？ | **0**（GX80 侧唯一命中就是 `00370092.c`，15 次） |
| 任何 section 里有这 5 个常量的 32 位字面量？ | **0**（program/postboot1-5/dram_sleep 全扫） |
| GX9 被调里有设备初始化？ | 没有。8 个被调是：锁获取 `0x41f8a50`、锁释放 `0x41f8fe0`、延时 `0x41b1c0e`、库函数 `0x41be338/0x41be538/0x41be292`、事件处理 `0x41f8a8a`、定时器 `0x41f90a8` |

→ 触摸硬件层在两代之间**被换掉/重写**，常量与寄存器序列通道**无法确认**。

**(b) 调用者链是否唯一且都被映射？→ 唯一，但调用者本身没被映射。**

- 唯一性：两侧被调函数都 `callers=1`，两个调用者都 `callers=0`（RTOS 任务体），链是唯一的。
- 映射：`0x18236a` 与 `0x3f793c6` 在 `xmatch / semantic_map / gx9_addrmap_union / batch_map` 里**都没有**（全部 UNMAPPED）。也就是说"调用者对"本身是靠 8/8 被调 + 指令窗建立的，不是靠映射表。

### 2.3 为什么不能升 high（硬结论）

- 两条**正**证据（①唯一调用者的指令窗同构；②8/8 被调一致）**都在调用者一侧**，它们证明的是"调用者孪生"，被调只能靠"同一调用位"推。
- 被调一侧的通道是**负**的：函数体 238→172 B、状态字 `+0x14`（0..4，tbb）→ `+0x20`（0..3，比较链）、触摸控制器常量与 `0x1c` 寄存器序列在 GX9 全无。
- 项目规则（`reports/symbol-hunt.md` §1.3）：high 需要两条**独立**证据指向同一个链接；这里第二条独立证据不存在，硬升就是猜。

**缺什么（下一步）**：GX9 真机断点/跟踪 —— 在 `0x3f79462`（调用点）或 `0x41f8db4` 下断，确认：①它按 task-14 轮询周期被调用；②返回 1 时驱动 `0xc1/8/0xe` 消息；③它读写的记录字段（`+0x18` 指针、`+0x1c` 起 13 字节）与 GX80 触摸记录一致。三条满足即可升 high。

---

## 3. `quality_list` → `0x05eb23c0` · **high**

### 3.1 先钉死 GX80 侧（否则 GX9 无从对照）

`0x1d2100c` 在 v1.3 镜像里有 **11 处 32 位字面量**（6 处 code literal pool + 5 处 `.data` 槽），即代码确实把 `0x1d2100c` 当运行时地址加载。它的 `.data` 初始化副本在 ROM `0x7727f8`：这是镜像里唯一一张 7 行、`{u16 id, u16 flags, u32 ptr}`、行指针形如 `0x1d21a14`、以 `0xffff` 结束的表。由此该 `.data` 区的 ROM→RAM 偏移：

```
0x1d2100c - 0x7727f8 = 0x15AE814
```

**一个必须写下来的版本陷阱**：同一 ROM 区里含值 `0x1d2100c` 的 5 个槽在 `0x774b0c / 0x774c2c / 0x774d24 / 0x774d9c / 0x778c2c`；用同一偏移 `+0x15AE814` 换算，它们落在 **`0x1d23320 / 0x1d23440 / 0x1d23538 / 0x1d235b0 / 0x1d27440`**，而 NOVA 的 `QL_REF_DATA` 是 `0x1d24320 / 0x1d24440 / 0x1d24538 / 0x1d245b0 / 0x1d28440` —— **正好差 0x1000**。这说明**不能把 NOVA 的 `QL_REF_DATA` 直接当 v1.3 槽地址用**：v1.2→v1.3 这段 `.data` 有 0x1000 的位移（方向/范围要按段核实），拿 v1.2 槽地址反推会得到错误的 `0x15AF814`。本报告只用 v1.3 镜像内自洽的 `0x15AE814`；GX9 的识别不依赖这 5 个槽，只依赖 v1.3 表本身的行内容。

**任务书里"找初始化这个指针的代码"的路线在 GX80 上不存在**：把 `0x1d24320` 等 5 个槽地址当 32 位字面量全库搜索，**0 次命中**——它们是 `.data` 段整体拷贝初始化的，没有"写这个指针的指令"。这也解释了为什么那 4–5 个消费者函数（`0x209f7c/0x20a34e/0x20a6de/0x3a142c/0x3bbd14`）即使映射出来也读不到"初始化"。

ROM `0x7727f8` 的表（8 B/行，`{u16 id, u16 flags, u32 ptr}`，`0xffff` 结束）：

```
id=0x07 fl=0x0102 ptr=0x1d21a14   id=0x35 fl=0x0104 ptr=0x1d2174c
id=0x4b fl=0x0104 ptr=0x1d217ec   id=0x27 fl=0x0104 ptr=0x1d216ac
id=0x28 fl=0x0104 ptr=0            id=0x22 fl=0x0104 ptr=0x1d22064
id=0x7f fl=0x0104 ptr=0x1d22094   -- 0xffff @0x772830
```

### 3.2 GX9 侧：静态 + 真机双向定位

**（a）ROM 初始化副本**：GX9 `.data` blob 里有一张同样的表，

```
ROM 0x4730a5c .. 0x4730b0b   22 行
ROM 0x4730b0c  0xffff  结束
ROM 0x4730a54  0xffff  前一张表的结束（证明本表从 0x4730a5c 起）
```

**（b）真机 RAM 读回**：`out/ram_reads/05eb2000.bin`（覆盖 `0x5eb2000..0x5eb23ff`）与 `05eb2400.bin`（覆盖 `0x5eb2400..`）里，这张表在 **`0x5eb23c0`**，22 行与 ROM **逐字节相同**（delta `0x1781964`），结束 `0xffff @0x5eb2470`，前一个字 `0x5eb23b8 = 0xffff`（表边界成立）。

**（c）代码引用**：GX9 program 里 `0x5eb23c0` 作为 32 位字面量出现 **23 次**：8 次在 Ghidra 函数体内、12 次在函数间 literal pool、3 次在 `.data`（`0x472ec00`、`0x472ec48`、`0x473d140`）。8 个函数是：

```
0x4132430(342) 0x4132854(780) 0x4132c42(1862) 0x41345d2(74)
0x41349da(126) 0x4135678(292) 0x4136f80(68)   0x413739a(250)
```

每个都把该地址作为第三个参数传给 `FUN_0413cace(id, state, table)` —— 与 GX80 `FUN_00216538(id, state, list)` 的 `(id, state, 表)` 角色完全一致。

### 3.3 决定性的语义对齐（6/6 行载荷逐字节相同）

GX9 表 22 行 id 序列：

```
0x23,0x08,0x7b,0x5b,0x25,0x32,0x1f,0x0a,0x55,0x19,0x29,0xa4,
0x7e,0x07,0x35,0x2a,0x06,0x2d,0x27,0x28,0x22,0x7f
```

GX80 表 7 行 id：`0x07,0x35,0x4b,0x27,0x28,0x22,0x7f`。

**共享 6 个 id；对这 6 个 id，逐行目标记录的（id,flags）字完全相同**：

| id | GX80 行 ptr | GX80 目标首字 | GX9 行 ptr | GX9 目标首字 | 一致 |
|---|---|---|---|---|---|
| `0x07` | `0x1d21a14` | `0x01040001` | `0x5eb1ad0` | `0x01040001` | ✅ |
| `0x35` | `0x1d2174c` | `0x01040001` | `0x5eb1810` | `0x01040001` | ✅ |
| `0x27` | `0x1d216ac` | `0x01040000` | `0x5eb1770` | `0x01040000` | ✅ |
| `0x28` | `0` | `0` | `0` | `0` | ✅ |
| `0x22` | `0x1d22064` | `0x00040004` | `0x5eb2490` | `0x00040004` | ✅ |
| `0x7f` | `0x1d22094` | `0x00040002` | `0x5eb24c0` | `0x00040002` | ✅ |

另外：两侧 id `0x07` 的 flags 都是 `0x0102`（"当前选中"），其余共享 id 都是 `0x0104`。GX80 独有的 `0x4b` 在 GX9 表里不存在；GX9 另多出 16 行（22−6，含 `0x2a/0x06/0x2d` 等）——GX9 是**超集**，不是另一张表。

> 独立旁证：`out/ram_candidates_v2.tsv` 用**指令操作数对齐**这条完全不同的通道，把 GX80 `0x1d21a14`（id 0x07 行）对上 GX9 `0x5eb1ad0`（votes 3/4）——与本表的行指针一致。

### 3.4 结论、边界、下一步

- **结论：GX9 `quality_list` = `0x05eb23c0`（high）**。三条独立通道：①6/6 共享 id 的行载荷逐字节相同；②真机 RAM 读回与 ROM 初始化副本逐字节相同且表边界（前后 `0xffff`）成立；③23 处代码字面量精确指向它，且用 `(id,state,table)` 方式操作。
- **移植时必须注意的差异**：GX9 表是 **22 行**（GX80 7 行）、引用槽是 **23 个**（GX80 11 个）。NOVA 的 `ql_install` 若直接搬 `QL_MAX=48` 的旧逻辑，**必须按 22 行拷贝、按 23 个槽位改指针**，否则只会改到一部分引用。
- **建议的真机终验**（不改本结论）：按 NOVA b27 的做法，把表拷到 NOVA 内存、加一个隐藏画质 id、把 23 个槽位指过去，看相机是否接受该 id（而不是按 4K 回退）。

---

## 4. `memmode_word` → **REFUSE（不能定）**，3 个候选

### 4.1 关键更正：GX80 侧**有**访问函数

上一份报告写"GX80 侧没有任何静态访问函数（acc=0）"，**不准确**。真实链路是：

```
program  memmode_get  0x2b7076  (v1.2 0x2b6fca, +0xac)
    bl 0x2f827e
    if (ret != 0) return 0x18;
    else  b.w 0x92a360          <- 尾调用
postboot1  0x92a360
    ldr r0, [pc, #0x164]        -> 字面量 0x3c5b210
    subs r0, #0x20              -> 0x3c5b1f0
    ldr r0, [r0, #4]            -> 0x3c5b1f4   ✅
    bx lr
```

所以 `0x3c5b1f4` 是**真实存在的固件结构字段**，只是用"基址-0x1c"的负偏移读，镜像里不会出现 `0x03c5b1f4` 这个 32 位字——这才是 `raw_word=0 / acc=0` 的原因。语义也确认：`0x18` = 录制模式的实时取景。

### 4.2 GX9 侧候选（按结构可信度排序）

| # | 地址 | 证据 | 置信度 |
|---|---|---|---|
| A | **`0x634fc9c`** | GX9 有一个与 GX80 访问器**同体**的纯 getter：`0x40324c8` = `ldr r0,=0x634fcb8; subs r0,#0x20; ldr r0,[r0,#4]; bx lr`（8 B；与 GX80 `0x92a360` 的四条指令逐条相同，只有 PC 相对字面量位移不同），5 个调用者；同字段还有内联点 `FUN_040326b6 @0x4032752` 与同 base 的兄弟 getter `0x40324d0`（字段 -0x14） | candidate（中） |
| B | `0x7e53190` | GX9 postboot1 `0x486ed70` 是**纯四指令 getter**：`ldr =0x7e531ec; subs #0x60; ldr [r0,#4]; bx lr`，与 GX80 `0x92a360` 形状完全同类（只差偏移），1 个调用者 | candidate（低） |
| C | `0x7df524c` | GX9 postboot1 `0x48e6fb8` 纯 getter：`subs #0xc; ldr [r0,#4]; bx lr`，未扫到 BL 调用者 | candidate（低） |
| D | `0x5ec2f4c` / `0x5ec2f60` | 70 轮 live 差分里值域 0..2 / 0..1 的变化字 | **弱**（见 4.3） |

A 的**提升与硬伤**：提升点是 GX9 有一个与 GX80 `0x92a360` **同体**的纯 getter（8 B，只差字面量位移），字段偏移同为 base-0x1c，并且同 base 还有兄弟 getter（`0x40324d0` 读 -0x14），符合"同一结构的一组字段访问器"的形态；这比上一版报告"没有访问函数"强得多。硬伤仍在：(1) GX80 的基址 `0x3c5b210` 全镜像只有 4 处引用（postboot1，孤立结构），GX9 的 `0x634fcb8` 在 program 有 **348 处**引用（主上下文），两者是否同一逻辑结构未证；(2) 没有任何真机读数证明 `*(0x634fc9c)` 是"内存模式"而不是同结构的别的字段。所以 A 是**最强候选**，不是结论。

### 4.3 现有真机样本为什么定不了

- 70 轮 × 18 块，只有 **16 个 4 字节字**在全程变化且值 ≤3；逐个对时间点后，全部与 MENU/↓/SET 相关（菜单光标/开关位），**没有一次"内存模式"切换**。
- **没有任何一个字在 70 轮里恒为 `0x18`**（若采样时正处录制实时取景，memmode 应恒 0x18）——说明采样时的模式/SDK 调用并未落在已读的 18 块里，或 GX9 的取值不同。
- 已读块不覆盖候选 A（`0x634fc9c`，最近块 `0x6350800`）、B（`0x7e53190`）。
- 按 GX80 地址直读 `0x03c5b000` 的块是**随机字节**（1015/1024 非零、216 种不同字节）——GX9 该地址无效，不能用"同址映射"。

### 4.4 需要什么操作才能定（下一步，明确可执行）

1. **读三块**：`0x634fc00`（覆盖 A）、`0x7e53000`（覆盖 B）、`0x7df5000`（覆盖 C），各 1 KiB。
2. **切模式再读**：录制实时取景 → 回放 → 拍照；每次切换后重读同样三块。
3. **判据**：memmode 必须**随模式变化**，且在录制实时取景时等于 `0x18`（GX80 语义）。A 命中 → 可升 high；B/C 命中同理；全不中 → 说明字段不在这三处，需要按"模块分批差分"整片扫（`port/gx9/ram_watch.py --diff`）。
4. 同时读 `0x5ec2f00` 块，把候选 D 排除掉（它是菜单状态，不是模式）。

---

## 5. 复现命令（只读）

```bash
cd nova-gx9

# 0) GX9 基址自证：48B 体在 0x3ec194 命中，在 0x26c194 不命中
python - <<'PY'
g80=open('out/gx80_dec/03_program.bin','rb').read(); g9=open('out/gx9_dec/03_program.bin','rb').read()
b=g80[0x1ec:0x1ec+48]
print(g9[0x3ec194:0x3ec194+48]==b, g9[0x26c194:0x26c194+48]==b)
PY

# 1) quality_list：GX80 表 + v1.3 偏移 + 5 个槽的 v1.3 落点
python - <<'PY'
import struct
g80=open('out/gx80_dec/03_program.bin','rb').read()
u=lambda a: struct.unpack_from('<I',g80,a-0x20000)[0]
for a in range(0x7727f8,0x772840,8):
    print(hex(a),hex(u(a)),hex(u(a+4)))
D=0x1d2100c-0x7727f8                     # 0x15AE814
for rom in [0x774b0c,0x774c2c,0x774d24,0x774d9c,0x778c2c]:
    print(hex(rom),'-> v1.3 runtime',hex(rom+D),'value',hex(u(rom)))
PY

# 2) quality_list：GX9 表 ROM vs 真机 RAM 22 行逐字节
python - <<'PY'
import struct
g9=open('out/gx9_dec/03_program.bin','rb').read(); b2=open('out/ram_reads/05eb2000.bin','rb').read(); b4=open('out/ram_reads/05eb2400.bin','rb').read()
D=0x5eb23c0-0x4730a5c
for i in range(22):
    ram=0x5eb23c0+8*i; blk,off=(b2,ram-0x5eb2000) if ram<0x5eb2400 else (b4,ram-0x5eb2400)
    rw=struct.unpack_from('<II',blk,off); rom=0x4730a5c+8*i
    mw=(struct.unpack_from('<I',g9,rom-0x3e80000)[0],struct.unpack_from('<I',g9,rom-0x3e80000+4)[0])
    print(i,rw==mw)
PY

# 3) touch_scan：GX80 触摸控制器寄存器序列（唯一命中）
python - <<'PY'
import glob,os,re
for fn in glob.glob('out/ghidra/gx80/*.c'):
    s=open(fn,encoding='utf-8',errors='ignore').read()
    n=len(re.findall(r'\(0x1c,2,',s))
    if n>=5: print(os.path.basename(fn),n)
PY

# 4) memmode_word：GX80 访问器
python - <<'PY'
from capstone import *
b=open('out/gx80_dec/05_postboot1.bin','rb').read(); md=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
for i in md.disasm(b[0x92a360-0x920000:0x92a360-0x920000+8],0x92a360):
    print(hex(i.address),i.mnemonic,i.op_str)
import struct; print('lit',hex(struct.unpack_from('<I',b,0x92a4c8-0x920000)[0]))
PY
```

---

## 6. 边界与风险

1. **只写了两个文件**：`out/symbol_final.tsv`、`reports/symbol-final.md`；`port/gx9/sdk/gx9.h` 与其它产物未动。`gx9.h` 里 `touch_scan`（medium）目前仍应是 `#error` 或按 medium 门槛处理——**不要**因为本报告把它当 high 放行。
2. `quality_list` 的 22 行是**GX9 超集**，与 GX80 的 7 行不是一一对应；NOVA 的隐藏画质逻辑需要按 GX9 的行集重做（尤其 `0x4b` 消失、`0x2a/0x06/0x2d` 新增）。
3. `memmode_word` 的候选 A 是一个**结构性候选**，不是结论；没有真机"切模式"差分就写地址就是猜，违反项目铁律。
4. `out/ghidra/gx9/`（base `0x04000000`）请不要再用；正确导出是 `out/ghidra/gx9_b3e8/`。
