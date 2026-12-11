# Photo Style 第一个探针：`0x0032` 空提交的只读核对与离线仿真

> 2026-12-11 · agent `pstyle-probe` · **纯离线：没上机、没改 payload、没动 `port/gx9/**` / `repo/` / `_todo.json` / `CURRENT.md` / 卡包**
>
> 只读输入：`out/gx9_dec/03_program.bin`（GX9 V1.51 明文，base `0x03E80000`）、
> `out/ramdump/GX9RAM.BIN`（真机 RAM 快照，GXRM v1，13 块）、
> `port/gx9/navv23/out/navv23.sealed.bin`（252,500 B，构建于 2026-12-11T18:26Z）、
> `out/page0-map/items.json`、`out/page-map-others/items.json`、
> `reports/upstream-port-2026-12-11.md`、`reports/brand-sweep-2026-12-11.md`。
>
> 新增：`out/pstyle-probe/`（反汇编、harness、diff、控制实验；见 §6）。

## 证据分级（沿用本项目口径）

| 级 | 含义 |
|---|---|
| **A** | 我逐指令 / 逐字节复算过，或在本机 unicorn 里跑真固件字节得到 |
| **B** | 由 A 级证据直接推出，但没独立验证 |
| **C** | 未验证的假设 / 上游说法 / 语义猜测 |

---

## 0. 一页纸（先看这段）

| 问题 | 答案 |
|---|---|
| `0x0032` 的 L2 case 真 `writes=[]`、只调 `0x0413E53A` 吗？ | **`writes=[]` 是；“只调 `0x0413E53A`”不准确**（A：18 字节内 0 个 store，但有两个 `bl`：`0x0413E53A` 和 `0x041AFE5E`；后者不是空操作，写 `0x061293F8=1`） |
| 走 `G_BLOCK{page=0,item=0x0032,level=2}` → `p_call(0x04270043)` 能到 case 吗？ | **不能**（A）。L2 门禁 `0x0413F8BE` 对 `0x0032` 返回 1（reject），在 `0x0426E074 bne` 处直接 `pop`，case 一次都不执行 |
| `0x0032` 空提交在仿真里改了什么？ | **只改 2 字节**：`0x061387B4/5 00→01`（门禁拒绝的通用记账）；EEP / 664 B / 计数器 / `mirror+0x47C` 全 0；`0x0413E53A` 命中 0 次（A） |
| 加 navv23 护栏会怎样？ | 护栏把这两个字节判成 side write，`verdict=rollback side=2 rb=ok`，回滚后三块区域逐字节全等（A） |
| 这条路值不值得上机？ | **按 `0x0032` 原样：不值得**——它不触发 PS 重算，只会写两个拒绝记账字节。<br>**但同一个 case 体可以换 `0x001F` 到达**：`0x001F`（Filter Settings）有合法 sub 表，空提交 `0x001F` 会跑 `0x0426E814 → 0x0413E53A → 0x041AFE5E`，三个审计区 **0 变化**、无 EEP/664 写、`psflag 0→1`；第二次提交全 0（幂等）。**这才是真正的“免费触发器”，值得上机**（A） |
| 上游报告要改哪一句？ | `upstream-port` §2.6 / §6.1 的“提交 `0x0032` 不会写任何字段，只会重跑一次 `0x0413E53A`”**不成立**：漏了门禁。case 体本身无写是真的，但 case 体不可达 |
| 新的风险点 | `0x0413E53A` 会重写 `0x05EB0000..0x05EB97FF` 的 **127 字节派生菜单状态**（首次；第二次 0）。navv23 现有审计窗口 `0x06137C90+0x4740` **看不见**这些字节。卡必须加第 4 审计区，或做“二次提交逐字节幂等”判据 |

**一句话**：`0x0032` 是一张“写在说明书上、但门锁着”的免费票；同一扇门旁边 `0x001F` 的锁是开的，走进去确实不碰设置，只会让固件把派生菜单表重算一遍（首次 127 B，二次 0 B）。

---

## 1. 第 1 步：只读核对（指令级，不许猜）

### 1.1 `0x0032` 的 L2 case：18 字节，0 个 store，两个 `bl`

case 地址 `0x0426E814`（`items.json` 的 `case` / `extent` 与镜像一致）。逐字节：

| 地址 | 字节 | 指令 | 说明 |
|---|---|---|---|
| `0x0426E814` | `BA F1 00 0F` | `cmp.w sl, #0` | `sl` 在 L2 handler `0x0426E06A` 被置 1 |
| `0x0426E818` | `4A D0` | `beq 0x0426E8B0` | `sl==0` 时跳过（正常路径不跳） |
| `0x0426E81A` | `CF F6 8E FE` | `bl 0x0413E53A` | 通用 apply / PS 重算入口 |
| `0x0426E81E` | `41 F7 1E FB` | `bl 0x041AFE5E` | 写 `u32 1` 到 `0x061293F8`（见 §1.3 关键点 4） |
| `0x0426E822` | `BD E8 F0 5F` | `pop.w {r4,r5,r6,r7,r8,sb,sl,fp,ip,lr}` | |
| `0x0426E826` | `01 20` | `movs r0, #1` | |
| `0x0426E828` | `F7 F7 16 B8` | `b.w 0x04265858` | |

**结论（A）**：这 18 字节里没有 `str/strh/strb`，`writes=[]` 是 case 体本身的性质。
但“case 体无写” ≠ “提交它会执行 case 体”；是否可达由下一节的 L2 门禁决定。

### 1.2 分派链：为什么 `0x0032` 到不了 case

`G_BLOCK`（固件自己的菜单 job 块，`page0_fields.h:23`）：

```
0x0613B0E0 +0x0  u8   page      0
0x0613B0E2 +0x2  u16  item
0x0613B0E4 +0x4  u16  value
0x0613B0EA +0xA  u8   level     2 = commit
0x0613B0EC +0xC  u32  table     0x05EB08E0 (page 0)
```

链路（全部 A）：

```
G_BLOCK{page=0,item,value,level=2,table=0x05EB08E0}
  -> 0x04270042  page/level dispatcher
       level byte = [0x0613B0E2+8] = G_BLOCK+0xA = 2
       0x04270152 bl 0x4155EB4 ; 0x04270158 page=0 ; 0x04270184 bl 0x0426E066
  -> 0x0426E066  page-0 level-2 handler
       0x0426E06A mov.w sl,#1
       0x0426E06E bl 0x0413F8BE          <-- 门禁
       0x0426E072 cmp r0,#0
       0x0426E074 bne 0x0426E0C8          <-- r0=1 -> 0x0426E8B0 -> 0x0426EA3A pop
       0x0426E076 ldr r0,=0x0613B0E2 ; ldrh ip,[r0] = item ; sub ip,#2
       0x0426E0CC lsls r3,ip,#2 ; add r3,pc ; ldr r3,[r3,#4] ; add pc,r3
                 -> 跳表 0x0426E0D8，entry(item-2) 是相对偏移
```

实测（A，`out/pstyle-probe/gate_matrix.txt`）：

| item | 该行的 `sub` 指针 | 提交值 | 门禁 `r0` | 结果 |
|---|---:|---:|---:|---|
| `0x0032` | `0x00000000` | `0x0000` | 1 | **REJECT** |
| `0x0032` | `0x00000000` | `0x0001` | 1 | **REJECT** |
| `0x0032` | `0x00000000` | `0x000B` | 1 | **REJECT** |
| `0x001F` | `0x05EB53B8` | `0x0000` | 0 | **ACCEPT** |
| `0x001F` | `0x05EB53B8` | `0x0001` | 0 | **ACCEPT** |
| `0x001F` | `0x05EB53B8` | `0x0002` | 0 | **ACCEPT** |
| `0x001F` | `0x05EB53B8` | `0xFFFF` | 1 | REJECT |
| `0x0055` | `0x00000000` | 任意 | 1 | REJECT |
| `0x0016` | `0x05EB4840` | `0x0001` | 0 | ACCEPT |
| `0x0016` | `0x05EB4840` | `0x0002` | 1 | REJECT |

门禁的精确逻辑（A）：

```
0x0413F8BE: 从 G_BLOCK 读 value/item/table/level -> 0x0413F890(level,table,item,value)
0x0413F890: level==2 -> sub = 0x0413C7F2(table,item) ; 0x0413C810(sub,value)
0x0413C7F2: 以 8 字节步长扫 row 表，id==item 时返回 row+4（sub 指针），否则 0
0x0413C810: 以 8 字节步长扫 sub 表，value 命中且 entry.state==4 时返回 1，否则 0
0x0413F890 返回 0 -> 0x0413F8BE 返回 1 -> L2 handler bne -> pop，case 不执行
```

⇒ **`0x0032` 的 `sub=0`，任何 value 都过不了门禁；它的 L2 case 在 G_BLOCK 路径上是死代码。**
（A；`gate_matrix.txt` + `diff_0032.txt` 的 `case_0x0426E814=0` 双重证据）

补充（A）：

* `0x0032` 和 `0x001F` 的跳表 entry **都指向 `0x0426E814`**（`0x0426E0D8 + 0x73C`）。
* 这个 case 不是 PS 专属：**70 个 item** 共享它（`0x0004, 0x000B, ..., 0x00A3`，完整列表在 `disasm_0032.txt` §H）。
  它是 page 0 的“通用 action / 默认 case”，`0x0032` 只是其中之一。
* **全镜像 BL/BLX 扫描**：`0x0426E814` 有 **0 个调用者**、**0 个绝对指针**；唯一入口就是
  `0x0426E066` 的跳表（在门禁之后）。所以对 `sub=0` 的 `0x0032`，这个 case 在 G_BLOCK 路径上
  确实是死代码（`disasm_0032.txt` §I，A）。

### 1.3 `0x0413E53A`：读什么、写什么、清什么

先给结论表（A 级为实测；B 级为由指令推出的语义）：

| 项 | 内容 | 证据 |
|---|---|---|
| 入口 | `0x0413E53A`（case 的 `bl` 目标） | A（case 字节 + 命中计数） |
| 直接读 | `mirror+0x484`（`0x06138114`） | A：`0x0413E548 ldrb.w r2,[r0,#0x484]` |
| 直接读 | `u16 [0x0613B598]` 的 bit10 | A：`0x0413E546 ldr r5,=0x0613B598`；`0x0413E54C ldrh r0,[r5]`；`0x0413E54E ubfx r1,r0,#0xa,#1` |
| 直接读 | `mirror+0x47C`（`0x0613810C`，style）**多次** | A：`0x0413E558/0x0413E560/0x0413E56A/0x0413E57C/0x0413E582/0x0413E588/0x0413E596/0x0413E5CC/...` |
| 直接读 | `mirror+0x47D`（`0x0613810D`，variant） | A：`0x0413E578 ldrb.w r1,[r0,#0x47d]`；`0x0413E5C6 ldrb r1,[r6]` |
| 直接写（设置块） | **0**（三块审计区、两个 664 B 块全 0） | A：`diff_001F.txt` / `diff_0032.txt` |
| 直接写（派生） | `0x05EB9670..0x05EB971C` 一带的派生菜单表：21 个 entry 的 `+2` 置 1（另外每项还会清一个 u16），末字节置 4 | A：`ps_apply_writes.tsv`（`in_ps` 区间内 567 个固件地址） |
| 首调净变化 | `0x05EB0000..0x05EB97FF` 共 **127 B**（行状态 4→2/4→1/2→4、描述符列表初始化、`0x05EB96xx` 表） | A：`diff_001F.txt` 的 first 段 |
| 二次净变化 | **0 B**（同一 item、同一 value、同一 state） | A：`diff_001F.txt` 的 second 段 |
| 清什么 | 清 `0x05EB96xx` 表的 u16 entry（写 0）后置 `+2=1`；**不清任何设置字段 / EEP / 664 B** | A |
| 规模 | 一次调用 **92,027 条指令**（仿真计数，含 tail-call 链） | A：`summary.json` 的 `G_ps_apply_writes.instructions` |

关键点：

1. **`0x0413E53A` 不是 PS 专属**。`0x0016=1`、`0x000A=1` 等已接受提交也会命中它（`controls.txt`）。它是“把当前设置全套应用下去”的通用函数；PS 只是它读的其中一个字段。上游把它叫“PS 应用入口”不准确，但对本探针来说它确实会重算 PS。
2. **它不写 664 B 设置块**（A，0/1636 B）。所以“空提交会不会把设置块写坏”的答案是：不会。
3. 它的直接写入目标是 `0x05EB96xx` 的派生表；首调还会把 `0x05EB0000..0x05EB97FF` 的 127 B 菜单/描述符状态重算一遍。这些是**派生状态**，不是用户设置，且二次提交 0 变化（幂等）。
4. `0x041AFE5E` 不是空操作：`ldr r1,=0x06128F4C; movs r0,#1; str.w r0,[r1,#0x4ac]` → **`0x061293F8 = 1`**。这是 case 体完成的“回执”，可用于探针日志（见 §3.3）。

### 1.4 `mirror` 基址与 664 B 块：一条必须纠正的关系

算术（A，脚本复算，见 `disasm_0032.txt` §H）：

```
0x06137C90 + 0x47C = 0x0613810C        (mirror+0x47C)
0x06137C90 + 0x47D = 0x0613810D        (mirror+0x47D)
0x0613B518 - 0x0613810C = 0x340C       (不是 0x47C，也不是负数)
0x664 = 1636 = 0x298                    (664 B 设置块的长度)
0x47C = 1148 > 0x298                    (0x47C 在 664 B 之外)
```

`0x06137C90` 确实是 `0x0413E53A` 读的 mirror 基址（`0x0413E544 ldr r0,=0x06137C90`；`0x0413E554 addw r4,r0,#0x47c`）。

但它**不在 664 B 设置块内**：

| 表示 | 地址 | dump 值 | 说明 |
|---|---|---|---|
| `mirror+0x47C` / `+0x47D` | `0x0613810C` / `0x0613810D` | `0x0B` / `0x01` | `0x0413E53A` 读的 style/variant；位于 dump 块 5（`0x06137C00..0x06138400`，2 KB），**不在 664 B 块** |
| 664 B RAM mirror 的 `+2/+3` | `0x0613B51A` / `0x0613B51B` | `0x0B` / `0x01` | 664 B 块（`0x0613B518+0x664`）自己的 PS 副本 |
| 664 B EEP 的 `+2/+3` | `0x03EAF002` / `0x03EAF003` | `0x0B` / `0x01` | EEP 侧同一份 |
| `settings+0xFB0` / `+0xFB1` | `0x06350C68` / `0x06350C69` | `0x00` / `0x00` | 第三个候选；与上面两个矛盾（U1 仍未解） |

**结论（A）**：

* `mirror+0x47C` 是 `0x06137C90` 的偏移，**不是** 664 B 块的偏移；它离 664 B 块起点 `0x0613B518` 还有 `0x340C`。
* 664 B 块里同一对值在 **`+2/+3`**（`0x0613B51A/1B`），不是 `+0x47C`。
* 所以上游报告里“mirror+0x47C 是 664 B 设置块内的派生副本”这句话，至少地址关系是错的；它和 664 B 块是**两个不同容器的两份表示**，第三份在 `settings+0xFB0`（仍为 0）。
* 这对卡的设计有直接影响：**不能用“664 B 块 diff”来代替“mirror+0x47C 有没有变”**；两者要分别读。我们的三块审计区（WIN 含 `0x0613810C`，EEP/664B 单独）已经覆盖。

---

## 2. 第 2 步：离线实验——空提交到底改什么

### 2.1 方法（可复现）

```
payload : port/gx9/navv23/out/navv23.sealed.bin  (252,500 B, navv23 护栏版)
machine : navv23_harness.GuardMachine, unicorn 2.1.4
          real_dispatch=True    不装 mock，0x04270042 跑真固件字节
          plant_guard_ram=True  按 GXRM dump 种 RAM（含 EEP 块、mirror 块、行表）
调用    : payload 自己的 p0_call(level=2, row, item, value)
          -> G_BLOCK{page=0,item,value,level=2,table=0x05EB08E0}
          -> p_call(0x04270043)
审计    : SG_WIN 0x06137C90+0x4740 / SG_EEP 0x03EAF000+0x664 / SG_CTR 0x03E9F100+0x20
          + SG_MIR 0x0613B518+0x664（在 WIN 内，单独列）
          + 0x05EB0000+0x9800（派生菜单表，**现有 guard 不覆盖**）
护栏    : 空 mask（sg_plan{addr=0,width=0}）——任何改动都算 side write；
          p0_call 对 P0K_NONE 行不会自己 arm，所以先 sg_begin()，提交后 sg_end()
```

> 直接在 unicorn 里 `emu_start(0x04270043)` 会崩：dispatcher 会经固件函数指针回调 payload 的
> display hook（`0x00A208xx`），hook 的返回帧在调用者栈上，裸 `emu_start` 的栈/帧不对，最后
> `pop {pc}` 到 0。用 payload 自己的 `p0_call()` C 上下文才稳。这条反例记在 §7.A。
>
> 注意：现成的 `p0_commit()` 对 `0x0032`/`0x001F` 都会在 `f->kind == P0K_NONE` 处直接
> `why=gate` 返回，**连 dispatcher 都不进**。要观察“门禁怎么判”，必须用 `p0_call()` 直接构造
> G_BLOCK；这也是 §3.1 里 `PSTYLE_PROBE` 必须自己调 `p0_call()` 的原因。

### 2.2 `0x0032` 空提交：只写 2 字节“拒绝记账”，case 不执行

`out/pstyle-probe/diff_0032.txt`（A）：

| 量 | 结果 |
|---|---|
| `0x0426E066` L2 handler 命中 | 1 |
| `0x0413F8BE` 门禁命中 | 1 |
| **`0x0426E814` case 命中** | **0** |
| **`0x0413E53A` apply 命中** | **0** |
| `0x041AFE5E` 命中 | 0 |
| `SG_WIN` 变化 | **2 B**：`0x061387B4 00→01`、`0x061387B5 00→01` |
| `SG_EEP` / `SG_CTR` 变化 | 0 / 0 |
| `SG_MIR`（664 B RAM）/ EEP 664 B 变化 | 0 / 0 |
| `0x05EB0000+0x9800` 变化 | 0 |
| `mirror+0x47C / +0x47D` | `0B / 01` → `0B / 01`（不变） |
| `0x061293F8`（psflag） | `00000000` → `00000000` |
| 拒绝字节 `0x061387B4/5` | `0000` → `0101` |

**这 2 字节是什么（B）**：门禁拒绝的通用记账，不是 PS 写。控制实验（`controls.txt`，A）：

| 提交 | 门禁 | case/apply | 三区净变化 |
|---|---|---|---|
| `0x0032/0` | REJECT | 0 / 0 | `0x061387B4/5 00→01`（2 B） |
| `0x0055/0`（sub=0） | REJECT | 0 / 0 | 同上（2 B） |
| `0x0016/2`（值不在 sub 表） | REJECT | 0 / 0 | 同上（2 B） |
| `0x0016/1`（接受） | ACCEPT | 别的 case / 1 | `0x0613B5B4 00→01` + EEP `0x03EAF09C 00→01`（自己的字段），**不写拒绝字节** |

⇒ `0x061387B4/5` 是“菜单 job 被拒绝”的通用标记；只要门禁拒绝就会写，与 item 无关。
**`0x0032` 的空提交不会触发 PS 重算，也不会写任何设置字段。**

### 2.3 护栏下的 `0x0032`：检测到，回滚掉

`diff_0032.txt` 的 B 段（A）：

```
guard: verdict=rollback(1) side=2 changed=2 rb=ok(1) sgn=1
回滚后三区 diff = 0（WIN/EEP/CTR 全部逐字节等于提交前）
case 命中 = 0，apply 命中 = 0
```

⇒ 这次提交在 navv23 下是**可回滚的空操作**；它没有害，但也没有用（不触发 PS）。
`0x061387B4/5` 是否该被回滚，语义未知（B/C）；这正是**不建议在真机上提交 `0x0032`** 的原因之一：没有收益，还会让 guard 去回滚两个来路不明的字节。

### 2.4 `0x001F`：真正可达的“免费触发器”

`0x001F`（Filter Settings）与 `0x0032` **共享同一个 case 体 `0x0426E814`**，但它的行有合法 sub 表
`0x05EB53B8 = {0x0001, 0x0000, 0x0002}`（全部 `state=4`），所以门禁接受。

`diff_001F.txt`（A）：

| 量 | 第一次提交 | 第二次提交（同机同值） |
|---|---|---|
| case `0x0426E814` 命中 | 1 | 1 |
| apply `0x0413E53A` 命中 | 1 | 1 |
| `0x041AFE5E` 命中 | 1 | 1 |
| `SG_WIN / SG_EEP / SG_CTR` 变化 | **0 / 0 / 0** | **0 / 0 / 0** |
| 664 B RAM/EEP 变化 | 0 / 0 | 0 / 0 |
| `0x05EB9670+0xB0`（派生 scratch） | **21 B**（`+0x02, +0x0A, ..., +0xA2` 各 `00→01`） | **0 B** |
| `0x05EB0000+0x9800`（派生菜单表） | **127 B** | **0 B** |
| `mirror+0x47C / +0x47D` | `0B / 01` → `0B / 01` | 不变 |
| `0x061293F8`（psflag） | `0` → **`1`** | `1` → `1` |
| 拒绝字节 `0x061387B4/5` | `0000` → **`0000`** | `0000` → `0000` |
| 护栏（空 mask） | `verdict=ok side=0` | — |

第一次的 127 B 派生变化（节选，完整在 `diff_001F.txt`）：

```
0x05EB07DA 04->02   0x05EB08AA 04->01   0x05EB08FA 04->02
0x05EB0962 04->02   0x05EB0972 02->04
0x05EB0EC0 00->2C   0x05EB0EC1 00->01   0x05EB0EC2 00->04 ...
0x05EB96xx（21 个 entry 的 +2 置 1，末字节 0x05EB971A=04）
```

其中 `0x05EB08FA / 0x05EB0962 / 0x05EB0972` 分别是 page-0 行 `0x005B / 0x0036 / 0x0007` 的
`state` 字节；`0x05EB0EC0..` 是一段描述符/列表。**没有一处在 664 B 块或 `mirror+0x47C`。**

⇒ **设置层是空的**（0 个设置字段、0 B EEP、0 B 664 B）；
**派生层不是零写**（首次 127 B 菜单状态重算），但**第二次提交逐字节 0 变化**，说明它幂等。

### 2.5 为什么 `0x001F` 能、`0x0032` 不能（一行表）

| | `0x0032` | `0x001F` |
|---|---|---|
| 行表 `sub` 指针 | `0x00000000` | `0x05EB53B8` |
| 合法 value | 没有 | `0x0000 / 0x0001 / 0x0002`（state=4） |
| 门禁 | 永远 REJECT | 上面三个 ACCEPT |
| 到 case `0x0426E814` | **否** | **是** |
| 调 `0x0413E53A` | **否** | **是** |
| 设置字段写入 | 0（但也不触发） | 0（触发） |
| 派生表首次变化 | 0（case 没跑） | 127 B（幂等） |
| 值不值得飞 | **不值得** | **值得**（作为“重算触发器”，不是“切风格”） |

---

## 3. 第 3 步：卡设计（只写设计，不下载具）

### 3.1 开关语义

建议新增（navv24 / 下一个载荷，不在本轮改）：

```
PSTYLE_PROBE=0|1        默认 0。=1 时本飞行跑一次“空提交探针”（内部含两次相同提交）。
                        必须 REAL=1 且 SUBMIT_GUARD=1；否则 latch OFF（像 GUARD_MEASURE）。
PSTYLE_ITEM=0x001F      默认 0x001F（可达、同 case 体）。允许 0x0032 做负对照，但默认不设。
PSTYLE_VALUE=0x0000     默认 0；0x001F 的 sub 表里 0/1/2 都 state=4，0 最中性。
PSTYLE_REGION=0x05EB0000
PSTYLE_REGION_LEN=0x9800   新增第 4 审计区（派生菜单表）。没有它，guard 会说“0 变化”而漏掉 127 B。
PSTYLE_MAXDIFF=0x100    首次派生 diff 上限（127 < 256）；超过就判 fail。
```

**为什么不能用现成的 `p0_commit()`**：`page0_live.c` 在 `f->kind == P0K_NONE || f->gate || !f->nsub`
时直接 `why=gate` 返回，**不会走到 dispatcher**。`0x001F` 在表里是 `P0K_NONE`（`page0_fields.h:102`），
所以 `PSTYLE_PROBE` 必须自己调 `p0_call(2, row, 0x001F, 0)`，不能用 `p0_commit`。

行为（一次飞行）：

```
1. 记录 ps_before：mirror+0x47C/+0x47D、664B RAM +2/+3、EEP +2/+3、settings+0xFB0、
   0x061293F8(psflag)、0x061387B4/5(rej)
2. 快照三块 guard 区 + 0x05EB0000+0x9800
3. sg_begin(empty mask)                      // 期待 0 个设置写
4. p0_call(level=2, row=0x001F, item=0x001F, value=0x0000)
   -> G_BLOCK{page=0,item=0x001F,value=0,level=2,table=0x05EB08E0}
   -> p_call(0x04270043)
5. sg_end()                                  // 三区 diff 必须 = 0
6. 记录 ps_after、psflag 0->1?、rej 是否仍 00 00
7. 快照第 4 区，记 first_diff
8. 再做一次完全相同的提交（warm-up 之后 measure）
9. 快照第 4 区 + 三区，记 second_diff；second 必须 = 0
10. 写日志 a:\NAVPS.LOG（或 NAVW10 的 ps= 字段）
```

**为什么两次提交**：第一次会把 `0x05EB0000..` 的 127 B 派生表从 dump 状态重算到“当前设置对应”的状态；
第二次才是“同样输入、同样输出”的幂等性证明。**成功判据看第二次，不看第一次。**

### 3.2 上机步骤（几步、屏幕会看到什么）

| 步 | 做什么 | 屏幕/机身 |
|---|---|---|
| 1 | 按现有卡包流程生成卡：`REAL=1 SUBMIT_GUARD=1 PSTYLE_PROBE=1 PSTYLE_ITEM=0x001F PSTYLE_VALUE=0x0000`；卡根放 payload（不动 `port/gx9/**`） | 开机进菜单，payload 自己的页正常出现 |
| 2 | 进入菜单（不要进回放/录像），等 1–2 s 让 payload 稳定 | 菜单正常；不应有黑屏/重启 |
| 3 | 触发探针：建议沿用 `GUARD_MEASURE` 的自动触发点——**第 2 次 suppressed exchange** 时跑一次；或做一个显式键（长按 MENU） | 预期**画面基本不变**；可能有一次性菜单重绘/轻微闪一下（apply 会重写菜单派生表） |
| 4 | 等 2–3 s，让两次提交都完成（一次 apply 在仿真里 92,027 条指令；真机预计几十 ms，留足余量） | 不应出现“风格被切换”“画面变平/变 log”“菜单行变灰” |
| 5 | 关机取卡，在 PC 上读 `a:\NAVPS.LOG` | 看到 §3.3 的成功行 |
| 6 | （可选）再拍一张 JPEG，和探针前同一场景对比 | 颜色/风格应与探针前一致 |

**屏幕预期**：`0x001F` 空提交只做“重算”，不改设置值，所以**不应该看到 Photo Style 变化**。
如果看到风格变了、画面变 log/变平、或菜单**大面积**变灰（>10 行）/可用行被误关，立即按失败处理（§3.4）。

**一个必须提前说清的中间态**：第一次提交可能让 `0x05EB0000..` 的派生菜单表发生 127 B 变化，
其中包括 `0x005B / 0x0036 / 0x0007` 三行的 `state` 字节（`0x05EB08FA / 0x05EB0962 / 0x05EB0972`）。
如果屏幕上有个别菜单行的可选/变灰状态跟着变了，那是**派生状态重算**，不是设置字段写；
把它连同地址记进日志（`first diff`），不要当成 `win/eep` 失败。**但如果画面/风格本身变了，仍然按失败处理。**

### 3.3 成功判据（日志里出现什么字段）

推荐日志格式（一行一次提交 + 一行总结）：

```
ps1 item=001F v=0000 gate=accept psflag=0->1 rej=0000
ps1 win=0 eep=0 ctr=0 x664=0 psreg=127 scratch=21
ps2 item=001F v=0000 gate=accept psflag=1->1 rej=0000
ps2 win=0 eep=0 ctr=0 x664=0 psreg=0 scratch=0
pstyle=ok idem=ok
```

**必须同时满足**：

| 字段 | 要求 | 含义 |
|---|---|---|
| `gate=accept` | 是 | 门禁放行（`rej` 保持 `0000`；拒绝路径会写 `0101`） |
| `psflag=0->1`（第一次） | 是 | `0x061293F8` 被 `0x041AFE5E` 置 1；它是 case 体的第二个 `bl`，只有第一个 `bl`（`0x0413E53A`）返回后才会执行 |
| `psflag=1->1`（第二次） | 是 | 同上；第二次已是 1 |
| `rej=0000` | 是 | 门禁没有走拒绝路径 |
| `win=0 eep=0 ctr=0 x664=0` | 是 | 三块现有审计区 + 两个 664 B 块零设置写 |
| `psreg=127`（第一次） | 允许 | 派生菜单表首调初始化；若真机已是 127 对应状态，也可能是 0（也允许） |
| `psreg=0`（第二次） | **必须** | 同输入同输出，幂等 |
| `pstyle=ok idem=ok` | 是 | 总结行 |

> `case=1` / `apply=1` 这两个字段**不是必须的**：它们要么由卡额外加两个代码计数器
> （`0x0426E814`、`0x0413E53A` 各一个 u32）直接记，要么由 `psflag 0→1` 反推。
> 第一张卡建议**不加代码 hook**，只用 `psflag` 反推——少一处代码补丁，少一分风险。
> 如果加了计数器，日志再补 `case=N apply=N`；`apply=N` 必须等于 `case=N`。

**为什么 `psflag=0->1` 能证明“空提交触发了 PS 重算”**：
`0x0426E814` 的顺序是 `bl 0x0413E53A` → `bl 0x041AFE5E`；后者写 `0x061293F8=1`。
如果 `0x0413E53A` 没跑、或跑一半挂住，`0x041AFE5E` 就不会执行，`psflag` 不会变 1。
所以 `psflag 0→1` + `rej=0000` 是“门禁接受 + case 体完整跑完”的可观测证据；
再配合 `win/eep/ctr/x664=0`，就是“设置层零写”的证据。

### 3.4 失败判据（什么现象说明这条路走不通）

| 现象 | 日志形态 | 说明 | 处置 |
|---|---|---|---|
| 门禁拒绝 | `gate=reject rej=0101 psflag=0->0` | `0x001F` 行/值在当前机器上与离线不同（表被改过/页面不同） | 换 `PSTYLE_VALUE` 到 0/1/2 重试；仍拒绝则此路不通 |
| case 没跑 | `gate=accept psflag=0->0` | 门禁放行但 `0x0413E53A`/`0x041AFE5E` 没执行（例如 UI 忙、level 不对） | 检查 G_BLOCK 的 level/table；不要在录像/回放中跑 |
| 设置了字段 | `win>0` 或 `eep>0` 或 `x664>0` | “空提交”并不空：某条 case 写了设置 | **失败，撤回**；不要把这张卡继续飞 |
| 派生表不稳定 | `psreg>0`（第二次） | apply 不是幂等，或第一次没跑完 | 失败；需要重新分析 `0x05EB...` 表 |
| 画面/风格变了 | JPEG 对比明显不同 | 重算把某个未提交的字段带偏了 | 失败；按 §3.5 回滚 |
| 挂死/重启/黑屏/按键无响应 | 没有 `ps2` 行；或机器重启 | `0x0413E53A` 从我们的上下文调用不安全（U7） | **立即停飞**；拔电池 ≥2 分钟恢复，检查 loader 熔断 |
| `psflag` 一直是 0 | `psflag=0->0` | `0x041AFE5E` 没执行 | 失败；case 没跑完 |

### 3.5 回滚/降级

* 本探针**不写** `0x03EAF000+0x664`、`0x0613B518+0x664`、`mirror+0x47C/+0x47D`；
  拔电池 ≥2 分钟即可清掉 RAM 里的派生表（`CURRENT.md` 铁律：软关机不清 RAM）。
* `0x05EB0000..` 的 127 B 是 **RAM 派生状态**，不在 EEP/664 B 设置块内；掉电重启应回到 dump 状态。
* **探针跑完后建议重启一次再做别的提交**：派生表里少数行/子表的 `state` 字节可能处于中间态，
  虽然 `0x001F` 自己的第二次提交仍能过门禁，但别的行的下一次提交可能受影响。重启是最便宜的回滚。
* 如果 `psreg` 第二次仍非 0，或画面异常：不要重复提交；取日志、回滚到原卡。

---

## 4. 这条路值不值得上机（直接回答）

**按任务原样 `0x0032`：不值得。** 理由不是“危险”，而是“无效”：

1. `0x0032` 的行 `sub=0`，L2 门禁对所有 value 都拒绝；
2. 空提交只写 `0x061387B4/5 00→01`，`0x0413E53A` 命中 0；
3. guard 会回滚这两个字节，最终状态和没提交一样；
4. 上机只能证明“我们的门禁模型对了”，不能证明“空提交能触发 PS 重算”。

**换 `0x001F`：值得，但要把目标说清楚。** 它能证明的是：

* 从**菜单 job 路径**（`G_BLOCK → 0x04270042 → 0x0426E066 → 0x0426E814`）可以安全地请固件
  重跑一次 `0x0413E53A`；
* 这次重跑**不写任何设置字段**（三块审计区 + 两个 664 B 全 0）；
* 它只重写 `0x05EB0000..` 的派生菜单表，首次 127 B、二次 0 B（幂等）。

它**不能**直接证明：

* “切 Photo Style 能生效”——那是下一步：写 `mirror+0x47C = code` 再提交（U1/U3 仍未解）；
* “新风格画面正确”——需要 JPEG 像素级对比。

**上机顺序建议**：

1. 先用 `PSTYLE_ITEM=0x001F`、`PSTYLE_VALUE=0` 跑一次，拿到 `pstyle=ok idem=ok`；
2. 再考虑 `0x0032` 负对照（`PSTYLE_ITEM=0x0032`，预期 `gate=reject rej=0101 psflag=0->0`）；
   但这一步没有功能收益，只是验证门禁模型，**可以不上**；
3. 只有在 1 成功、且 `psreg` 二次为 0 之后，才谈“写 `mirror+0x47C` 切风格”。

---

## 5. 风险与未解（不藏着）

| ID | 项 | 级别 | 说明 |
|---|---|---|---|
| **P1** | `0x0413E53A` 从我们的调用上下文是否安全（上游 U7） | B/C | 仿真里用 `p0_call` 正常返回；**本报告全程离线，未上机**。已有报告称 navv10 的 Color Space 提交在真机走过同一 dispatcher，若属实，风险等同“一次正常提交”；但 `0x0413E53A` 更长（92k 指令），仍需实机确认 |
| **P2** | `0x05EB0000..0x9800` 的 127 B 首调变化在真机是否发生、是否有害 | B/C | 这是本轮**新发现**的未知点；仿真里幂等，但真机 dump 的状态可能不同。卡必须带第 4 审计区 |
| **P3** | `0x061387B4/5` 的语义（拒绝记账） | C | 拒绝路径会写，guard 会回滚；回滚是否影响相机 UI 未知。**所以卡不提交 `0x0032`** |
| **P4** | `0x001F` 的显示名“Filter Settings” | B | 名字来自 GX80 模型；GX9 未逐字验证。探针只用它的 item id 和 sub 表，不依赖名字 |
| **P5** | `0x0413E53A` 不是 PS 专属 | A | 它被多个已接受提交调用；把它叫“PS 应用入口”是简化说法。对探针无影响，但报告口径要改 |
| **P6** | `mirror+0x47C` vs `settings+0xFB0` 的权威性（U1） | 未解 | 三个候选值 `0B/0B/00`；本探针**不写**任何一个，所以不依赖 U1 |
| **P7** | 664 B 回灌方向（U3） | 未解 | 本探针不写 664 B，所以不依赖 U3 |

**明确不要用**：

* `0x84003AB3` / `0x04003AB2` 那条“签名陷阱”：第二参数是输出块指针，传 0 会 `str r6,[r4]` 写地址 0（上游 §2.8 勘误 2，A）。本报告的所有实验都没碰它。
* 不要用 `settings+0xFBC` 的 bit6 当触发器（上游 §7 R2）。

---

## 6. 产出与复现

### 6.1 文件

| 文件 | 内容 |
|---|---|
| `reports/pstyle-probe-2026-12-11.md` | 本报告 |
| `out/pstyle-probe/disasm_probe.py` | 只读反汇编脚本（生成 `disasm_0032.txt`） |
| `out/pstyle-probe/disasm_0032.txt` | 640 行：dispatcher / L2 handler / case / 门禁 / apply / 行表 / 算术核对 |
| `out/pstyle-probe/run_experiments.py` | 全部离线实验（A–G），可重跑 |
| `out/pstyle-probe/summary.json` | 机器可读结果（A–G 全部） |
| `out/pstyle-probe/diff_0032.txt` | `0x0032` 原始 diff + 护栏回滚 |
| `out/pstyle-probe/diff_001F.txt` | `0x001F` 第一次/第二次提交 diff + 护栏 |
| `out/pstyle-probe/controls.txt` | 控制实验：拒绝 vs 接受的写入差异 |
| `out/pstyle-probe/gate_matrix.txt` | 门禁矩阵（item × value） |
| `out/pstyle-probe/ps_apply_writes.tsv` | `0x0413E53A` 执行期间的每一次写（含 payload/firmware 分类） |
| `out/pstyle-probe/probe_boot.py` | 开机 sanity：打印 PS 候选值 / 664 B 首字节 |

### 6.2 复现命令

```bash
cd D:/deepseek-harness/default-workspace/nova-gx9
python out/pstyle-probe/disasm_probe.py
python out/pstyle-probe/run_experiments.py
```

依赖：Python 3 + `capstone 5.0.7` + `unicorn 2.1.4`（本机已装）。
只读输入：`out/gx9_dec/03_program.bin`、`out/ramdump/GX9RAM.BIN`、
`port/gx9/navv23/out/navv23.sealed.bin`、`port/gx9/navv23/out/navanav.nm.txt`。

### 6.3 本轮的算术核对（全部脚本复算）

```
0x06137C90 + 0x47C = 0x0613810C          OK
0x06137C90 + 0x47D = 0x0613810D          OK
0x0613B518 - 0x0613810C = 0x340C          OK
0x664 = 1636 = 0x298；0x47C = 1148 > 0x298 OK
0x0426E0D8 + 0x73C = 0x0426E814           OK（0x0032 和 0x001F 都是）
0x0426E198（0x0032 entry）= 0x73C        OK
0x0426E14C（0x001F entry）= 0x73C        OK
0x0426E0D8 + 4*(0x32-2) = 0x0426E198；[0x0426E198] = 0x73C  OK
70 个 item 共享 0x0426E814                 OK（列表见 disasm_0032.txt §H）
```

---

## 7. 附录

### 7.A 为什么不能直接 `emu_start(0x04270043)`

第一次尝试（`probe_submit_0032.py`，已删除）直接：

```python
uc.reg_write(UC_ARM_REG_LR, STOP | 1)
uc.emu_start(0x04270043, STOP)
```

结果：`UC_ERR_FETCH_UNMAPPED pc=0x00000000`，最后执行的 PC 在 `0x000FExxx`。
追踪显示 dispatcher 经固件函数指针回调 payload 的 display hook（`0x00A208xx`），
hook 用 `pop {r4,r5,r6,r7,pc}` 返回时弹到 0——裸 `emu_start` 的栈帧和 hook 的返回帧不匹配。
换成 payload 自己的 `p0_call()` C 上下文后一切正常。**这条反例说明：不是所有“函数地址”都能
从任意上下文直接跳；走 payload 已有的调用封装才是稳的。**

### 7.B 本报告与上游报告的差异（勘误）

| # | 上游说法 | 本轮实测 | 级别 |
|---|---|---|---|
| 1 | §2.6“通过固件自己的 L2 分发器提交 `0x0032`，不会写任何设置字段，只会重跑一次 `0x0413E53A`” | **只对了一半**：case 体确实无写、确实会调 `0x0413E53A`；但 L2 门禁因 `sub=0` 拒绝所有 value，case **不执行** | **A** |
| 2 | §6.1“该项 L2 case `0x0426E814`，`writes=[]`（只调应用函数）” | case 体本身对；但它还调 `0x041AFE5E`（写 `0x061293F8=1`），不是“只调一个函数” | **A** |
| 3 | 任务口径 / §2.6 暗示 `mirror+0x47C` 在 664 B 设置块内/是派生副本 | 地址关系错：`0x0613810C` 离 664 B 块起点 `0x0613B518` 有 `0x340C`；664 B 块的 PS 对在 `+2/+3` | **A** |
| 4 | 未提 `0x001F` | `0x001F` 与 `0x0032` 共享同一 case 体，且有合法 sub 表；它是真正可达的空提交触发器 | **A** |
| 5 | 未提 `0x05EB0000..` 派生表 | `0x0413E53A` 首调会重写 127 B 派生菜单状态，二次 0；现有 guard 窗口看不到 | **A** |

### 7.C 证据文件索引

| 结论 | 证据 |
|---|---|
| case 18 字节、0 store、两个 bl | `disasm_0032.txt` §C |
| 门禁拒绝 `0x0032` 所有值 | `gate_matrix.txt` + `diff_0032.txt`（case=0） |
| `0x0032` 只写 `0x061387B4/5` | `diff_0032.txt` A 段 |
| 护栏回滚 | `diff_0032.txt` B 段 |
| `0x001F` 可达、设置零写、psflag 0→1 | `diff_001F.txt` D 段 |
| `0x001F` 首调 127 B / 二次 0 | `diff_001F.txt` C 段 |
| `0x0413E53A` 写哪些地址 | `ps_apply_writes.tsv` + `summary.json` G 段 |
| 拒绝字节是通用记账 | `controls.txt` |
| 算术核对 | `disasm_0032.txt` §H |
