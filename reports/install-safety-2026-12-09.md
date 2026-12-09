# install 路径三条 P0 的补丁方案（G2.1 / G2.6 / G2.10）

**对象**：Panasonic DC-GX9（Cortex-A7 / ARMv7-A / ThreadX SMP / Thumb-2）RAM-only 载荷的 install 写路径
**日期**：2026-12-09
**性质**：只读分析 + 补丁提案。**没有修改 `port/gx9/**`**（navv7 由 `navv7` agent 并行修改；navv6 是封尾稳定版）；没有碰真机。
**交付目录**：`out/install-safety/`
**上游**：`reports/hook-safety-2026-12-09.md`（42 项自审，6 条 P0；本报告处理剩下的 3 条：G2.1、G2.6、G2.10）

---

## 0. 结论摘要

### 0.1 三条风险分别怎么改

| 风险 | 推荐改法 | 完全修好？ |
|---|---|---|
| **G2.1** 站点 4×`strb` | 4 个站点里 2 个 4 字节对齐（publisher `0x041B4EE4`、`0x041B5C2C`）→ 单次对齐 `str`；2 个 `2 mod 4`（funnel `0x0480A442`、applier `0x0407F9AA`）→ 1×`strh`（`b .`）+ 1×`str`（目标字） | 对齐站点：**是（4×strb → 1×str）**；非对齐站点：最终字是 1×str，但整段 2 次 store，**只缩小窗口，不是完全原子** |
| **G2.6** 只清本核 I-cache | `smp_sync.S`：`DCCMVAC` 逐行 → `DSB` → `ICIALLUIS`+`ICIALLU`+`BPIALLIS`+`BPIALL` → `DSB` → `ISB`；写后调用（stub/站点写前也调用） | **是（可见性）**；广播 ≠ 停核 |
| **G2.10** 安装不停核 | **③ 过渡态 + ② `IRQ_LOCK`**：16-bit `b .` 自旋 → 发布 → `settle` → 1×32-bit `str` → 发布 | **否**。这是没有 ThreadX stop/IPI 时的工程折中；残余窗口明写 |

### 0.2 SMP 例程可用吗？

**可用，但只在离线意义上。** `smp_sync.S` 用 bundled clang 汇编通过，19 条指令、9 条维护指令的编码逐字节对得上；符号 `gx9_icache_sync_smp` / `gx9_actlr_read` / `gx9_smp_sync_call` / `gx9_smp_actlr_call` 完整，与 navv7 现有 `smp_sync.S` 兼容，可直接替换。

**没有上真机。** `ICIALLUIS/BPIALLIS` 只在 Cortex-A7 `ACTLR.SMP=1` 时广播；C 层已用 `ACTLR` bit6 做运行时检测，SMP=0 时**不执行**广播指令，退化为本核 `dcache_clean + icache_invalidate_all`，并记 `smplocal`。第一次飞行必须看日志 `actlr=/smpbit=`。

### 0.3 哪一条最可能真正救我们一次？

**G2.6。** 理由有三条：

1. 第三方实机唯一明确踩到并修掉的 P0 就是“另一核 I-cache 还留着旧 `B.W`，恢复后跳进已被擦成 `0xFF` 的 trampoline”（`hook-safety` 报告 §0.2、`reply-to-muyky`）。
2. navv4/navv5 已经去掉“恢复后立刻擦 trampoline”，所以这条链的“`0xFF`”一半被切断；但“另一核继续执行旧 `B.W`”这一半仍在——尤其重装时 stub 的 hook 字面量会被重写，旧 `B.W` 跳进正在被重写的 stub 仍是当场风险。`ICIALLUIS` 是收掉这一半的低成本手段。
3. 三条里只有 G2.6 能今天**完整落地并离线验证**（108 断言）；G2.1 的非对齐站点受物理限制（只能压窗口），G2.10 没有平台停核 API。

G2.1 是第二优先：它只对两个对齐站点能完全修好，对 funnel/applier 只能把 4 次写压成 1 次写（最终字）。G2.10 是根因，但没有平台停核 API 就只能是折中。

---

## 1. 证据基线与方法

### 1.1 用的镜像

| 段 | 文件 | 基址 | sha256 |
|---|---|---|---|
| `03_program` | `out/gx9_dec/03_program.bin` | `0x03E80000` | `72f1c9063ed462c6105f1f7ddfadef582d7c832a6aa394ce1e87a1790b03c65c` |
| `05_postboot1` | `out/gx9_dec/05_postboot1.bin` | `0x047F0000` | `d1e333a7aed0102fbf9b724e39da9167a395c572ae3f7425f2e7dd1f008599ee` |

> **坑（已避开）**：`fw/sections/GX9__V15/*.bin` 是**未解密**的容器内容，不是运行时字节。第一次用它会得到完全错误的“`IRQ_LOCK` 不是 `mrs`”结论。本报告所有地址都从 `out/gx9_dec/` 读；`out/gx9_dec/03_program.bin` 的 sha256 与 `out/ghidra/gx9_b3e8/functions.json` 记录的 `source_bin` 一致。

### 1.2 工具

- bundled `tools/llvm/bin/clang.exe`（LLVM 23）汇编 `smp_sync.S`、编译打补丁后的 `smp_sync.c`；
- bundled `llvm-objdump.exe` / `llvm-nm.exe` 反汇编、看符号/重定位；
- python-capstone 5.0.7 独立解码；
- 全部断言在 `out/install-safety/check_install_safety.py`，108 条，`ALL PASS`。

### 1.3 关于“第三方 SMP 例程在 `reply-to-muyky` 里”的更正

任务描述说 `reports/reply-to-muyky-2026-12-09.md` 里有完整 asm。**实际没有**：该报告只给了 `IRQ_LOCK 0x04326468`、`IRQ_RESTORE 0x041B1C30`、`icache_inv 0x043269A0` 三个地址和 `mrs`/`str` 两条字节；没有 `gx9_icache_sync_smp()` 的完整序列。

完整序列在 `port/gx9/navv7/smp_sync.S`（navv7 agent 的实现，注释里写明“third-party DC-GX9 v1.5 (fw 0x0151) report 用的同一序列”）。本报告的做法是：**不照抄**，按 ARMv7-A 的 Inner-Shareable 规则重新推导，独立写成 `out/install-safety/smp_sync.S`，再用 clang 汇编 + capstone 逐字节核对。这样即使 navv7 的文件再改，证据仍然独立。

---

## 2. G2.1 — 单次 32 位写

### 2.1 对齐检查（先回答“是不是 4 字节对齐”）

从 `out/gx9_dec` 读出的真实字节：

| 站点 | 地址 | `%4` | 原 4 字节 | 解码 | 形态 |
|---|---|---:|---|---|---|
| 交换 funnel | `0x0480A442` | **2** | `40 4a 70 b5` | `ldr r2,[pc,#0x100]` ; `push {r4,r5,r6,lr}` | 2×16-bit |
| 按键 publisher | `0x041B4EE4` | 0 | `30 b5 85 b0` | `push {r4,r5,lr}` ; `sub sp,#0x14` | 2×16-bit |
| 平面 applier | `0x0407F9AA` | **2** | `10 b5 ce b0` | `push {r4,lr}` ; `sub sp,#0x138` | 2×16-bit |
| 按键记录（navv7） | `0x041B5C2C` | 0 | `ff f7 90 fa` | `bl 0x041B5150` | 1×32-bit |

**结论：只有 publisher 和 `0x041B5C2C` 能直接单次对齐 `str`。** funnel 和 applier 是 `2 mod 4`，4 字节写跨越 4 字节边界；ARMv7 的普通 `str` 在 `SCTLR.A=0` 的 Normal memory 上允许，但**可能被总线拆成两次 16-bit 访问，不保证单拷贝原子**。

> 为什么可以确定 `SCTLR.A=0`：payload 现有的 `p_peek32(FUNNEL)` / `p_peek32(OSD_APPLIER)` 就是**非对齐 `ldr`**，navv4/navv5/navv6 在真机上一直这么读；若 `A=1`，第一次 install 就会 data abort。这是“现有代码已经替我们验证过”的证据，不是猜测。

### 2.2 对齐站点：`gx9_code_write32()` = 1×`str`

```c
u32 gx9_code_write32(u32 addr, u32 word)
{
    u32 state;
    if (addr & 3u) { g_refused++; return 1u; }  /* fail closed: NOTHING written */
    state = irq_lock();
    g_locks++;
    p_poke32(addr, word);                        /* exactly one `str r1,[r0]` */
    (void)publish(addr, 4u);                     /* DCCMVAC + DSB + ICIALLUIS ... + ISB */
    irq_restore(state);
    return 0u;
}
```

**对象级证据**（`check_install_safety.py` H 组，`llvm-objdump -dr`）：

```
<gx9_code_write32>:
  ...
  32: f7ff fffe  bl  ...    R_ARM_THM_CALL  p_poke32     ← 1 次
  ...
  3a: f7ff fffe  bl  ...    R_ARM_THM_CALL  publish
```

`p_poke32` 本体（`port/gx9/navv7/plat_gx9.c:40`）在 `-mthumb -O1 -mno-unaligned-access` 下是：

```
00000000 <p_poke32>:
   0: 6001  str r1, [r0]
   2: 4770  bx  lr
```

所以一个对齐站点 = **1 条 `str`**，不是 4 条 `strb`。

### 2.3 非对齐站点：`gx9_code_write32_bridged()`

```c
u32 gx9_code_write32_bridged(u32 addr, u32 word)
{
    u32 state, ok;
    if ((addr & 3u) == 0u) return gx9_code_write32(addr, word);
    if (addr & 1u) { g_refused++; return 1u; }

    state = irq_lock();
    g_locks++;
    p_poke16(addr, 0xE7FEu);      /* 16-bit `b .` : CMODX-atomic self-loop */
    (void)publish(addr, 2u);      /* every core sees the trap */
    settle();                     /* 256 nops, heuristic (no IPI/ack) */
    p_poke32(addr, word);         /* ONE `str`, possibly split by the bus */
    (void)publish(addr, 4u);      /* release the spinners onto the new word */
    ok = (p_peek32(addr) == word) ? 0u : 3u;
    irq_restore(state);
    g_bridged++;
    return ok;
}
```

为什么这样是安全的（相对 navv6 的 4×`strb`）：

- 原站点是 2×16-bit；`b .` 只写第 1 个 halfword（16-bit 原子），第 2 个 halfword 保持原值。
- 写完 `b .` 之后**新到**的核：看到 16-bit `b .`，在站点自旋，不会执行半条 32-bit 指令。
- 已经在执行旧第 1 条指令的核：如果它在最终 `str` 之前取到第 2 个 halfword，旧指令对完整，继续走原函数（pass-through）。
- 最终 `str` 把 4 字节一次性写下去；自旋核在广播后重新取指，看到最终 `B.W`。
- **残余窗口 A（更宽）**：一个核在 `b .` 之前已经取了旧 I1，但在最终 `str` 之后才取 I2 —— 它会把新的 H2 当成 16-bit 指令执行。这个窗口可以被另一核的中断拉长（它在 I1 和 I2 之间进中断，回来时我们的 `str` 已经落盘）。`settle` 只能降低概率，不能消除。
- **残余窗口 B**：`2 mod 4` 的 `str` 可能被拆成两次 16-bit 写；恰好在这个拆分窗口里重新取指的核仍可能看到混合。
- 两个窗口都比 navv6 的 4×`strb`（3 个中间态、没有陷阱）小，但**都不是 0**。

`b .` 的编码：`0xE7FE` = `11100 11111111110` = unconditional branch to self（Thumb 16-bit T2），是 ARMv7-A `B/NOP/BKPT/SVC` 原子集合里的 `B`。

### 2.4 为什么不用 `ldrex/strex`

- ARMv7 的 `LDREX/STREX` 要求自然对齐；对 `0x…442`/`0x…9AA` 使用会 fault 或 UNPREDICTABLE。
- 即使对齐，`LDREX/STREX` 只给“独占访问”的原子性，不给**取指侧**的原子性；它不能替代 I-cache 维护，也不能让另一核的流水线刷新。`hook-safety` 报告 §3.3 第 6 条已经把它列为“不要当停核替代品”。

### 2.5 为什么不是“先写 16-bit NOP 再写 32-bit”

NOP（`0xBF00`）只占第 1 个 halfword；新到核会执行 `nop; 旧 I2`，然后带着“第一条指令被跳过”的状态继续进函数（栈/参数可能已经不对）。**过渡态必须是 `b .`（自旋），不是 NOP。** 这是本报告对任务选项里“16-bit NOP”那一条的明确修正。

### 2.6 为什么没有采用“16-bit `B` + cave 中继”（G1.3 正解）

G1.3 的正解是：站点只写 2 字节 `B`（原子），在 ±2 KB 内找 4 字节对齐 cave 放 32-bit `B.W`（cave 不是活代码，可以分多次写、写完再发布）。这是唯一能同时满足“站点写原子 + 不依赖停核”的形状。实际扫描结果：

- **funnel `0x0480A442`**：±0x800 内唯一的 00/FF 连续段是 `0x0480A97D`（5 字节，**奇数起点**，`%4=1`），位于 `0x0480A930–0x0480A986` 的**字面量池**中间（周围是浮点常量/字符串/指针）。没有 4 字节对齐槽；写它会破坏被引用的字面量。**funnel 没有可用 cave。**
- **applier `0x0407F9AA`**：候选 `0x0407F5EC`，位于 `0x0407F5E8: bx lr` 与 `0x0407F5F0: push {r4,r5,r6,lr}` 之间，6 个零字节、4 字节对齐、距站点 −962 B（16-bit `B` 射程内）。Ghidra 函数表显示它不在任何函数内，像对齐填充。**但“像填充”不等于“无引用”**：还缺一次全镜像 PC-relative 字面量引用审计 + 真机可执行性验证。本提案**没有**把它写进补丁；它是 fully-atomic applier 的下一步第一候选。
- **publisher / `0x041B5C2C`**：已经 4 字节对齐，不需要 cave。

所以本提案的选择是：**对齐站点用 `str`，非对齐站点用 `b .` 桥把窗口压到一条 store**；不把未审计的 cave 写进生产补丁。

---

## 3. G2.6 — 跨核 I-cache 失效

### 3.1 `smp_sync.S` 的完整序列

`gx9_icache_sync_smp(u32 addr, u32 bytes)`，ARM 态，偶数地址；Thumb 侧通过 `gx9_smp_sync_call`（`ldr r3,=gx9_icache_sync_smp; bx r3`）尾调用，ARM 例程的 `bx lr` 直接回到 C 调用者。

```
DSB SY                    (1) 等调用者的代码 store 完成
1: CMP r2,r1
   BHS 2f
   MCR p15,0,r2,c7,c10,1  (2) DCCMVAC：逐 32 B cache line clean 到 PoC
   ADD r2,r2,#32
   B 1b
2: DSB SY                 (3) clean 完成后再失效
   MOVS r0,#0
   MCR p15,0,r0,c7,c1,0   (4) ICIALLUIS：broadcast I-cache invalidate（Inner Shareable）
   MCR p15,0,r0,c7,c5,0   (5) ICIALLU：本核（belt & braces）
   MCR p15,0,r0,c7,c1,6   (6) BPIALLIS：broadcast branch predictor invalidate
   MCR p15,0,r0,c7,c5,6   (7) BPIALL：本核
   DSB SY                 (8)
   ISB SY                 (9) 同步本核取指上下文
   BX LR                  r0 = 0
```

19 条指令的精确编码（`check_install_safety.py` F 组逐字节断言）：

```
e3c0201f e0801001 e281101f e3c1101f f57ff04f e1520001 2a000002
ee072f3a e2822020 eafffffa f57ff04f e3b00000 ee070f11
ee070f15 ee070fd1 ee070fd5 f57ff04f f57ff06f e12fff1e
```

### 3.2 调用位置：写前？写后？两次

`publish()` 在**每一次**代码 store 之后调用；站点 install 的实际顺序是：

1. 写 stub / trampoline / thunk（`gx9_code_write` / `gx9_code_write_words`）→ **publish**；
2. 写站点（`gx9_code_write32*`）→ **publish**；
3. 恢复站点（`restore_site`/`put_orig`）→ **publish**。

`gx9_code_write32_bridged` 内部还有两次 publish（`b .` 后、最终 `str` 后）。所以一次非对齐站点写会看到两次广播；这是有意的：第一次发布陷阱，第二次发布目标字。

**为什么写前也要发布？** 如果另一核已经通过旧跳转进入 stub/trampoline，它必须在站点被改之前看到**完整的新 stub 字节**；否则它可能在 stub 还只写了一半时跳进去。`gx9_code_write` 的字节循环本身就是“逐字节写 + 末尾发布”，因为 stub 不是活代码，字节写没问题；但发布必须发生在站点写之前。

### 3.3 `IRQ_LOCK` / `IRQ_RESTORE` 的真实语义（反汇编）

**`0x04326468` = `irq_lock()`，ARM 态：**

```
04326468  e10f3000  mrs  r3, apsr          ; 保存 CPSR
0432646C  f10c0080  cpsid i                ; 关 IRQ
04326470  ee102fb0  mrc  p15,0,r2,c0,c0,5  ; MPIDR
04326474  e2022003  and  r2,r2,#3
04326478  e59f0070  ldr  r0,[pc,#0x70]      ; per-CPU 表
0432647C  e5901008  ldr  r1,[r0,#8]
04326480  e1510002  cmp  r1,r2
04326484  0a000014  beq  0x43264dc
04326488  e1901f9f  ldrex r1,[r0]           ; 抢锁
0432648C  e3510000  cmp  r1,#0
04326490  0a000002  beq  0x43264a0
04326494  e121f003  msr  cpsr_c, r3         ; 抢不到：恢复 CPSR 后重试
04326498  e320f000  nop
0432649C  eafffff1  b    0x4326468
...
043264E8  e1a00003  mov  r0, r3             ; 返回保存的 CPSR
043264EC  e12fff1e  bx   lr
```

**`0x041B1C30` = `irq_restore(state)`，ARM 态：**

```
041B1C30  f10c0080  cpsid i                 ; 先关 IRQ（释放 per-CPU 锁期间）
041B1C34  e59f106c  ldr  r1,[pc,#0x6c]
041B1C38  ee103fb0  mrc  p15,0,r3,c0,c0,5   ; MPIDR
041B1C3C  e2033003  and  r3,r3,#3
041B1C40  e5912008  ldr  r2,[r1,#8]
041B1C44  e1520003  cmp  r2,r3
041B1C48  1a000014  bne  0x41b1ca0
...
041B1CA0  e121f000  msr  cpsr_c, r0          ; ← 真正的恢复：r0 = irq_lock 的返回值
041B1CA4  e12fff1e  bx   lr
```

**对“0x041B1C30 是不是 `msr`”的准确回答：**

- **入口不是 `msr`，是 `cpsid i`**；它在释放 per-CPU 嵌套锁期间必须先关 IRQ。
- **它是 restore 函数**；真正的 CPSR 恢复是 `0x041B1CA0` 的 `msr cpsr_c, r0`，紧接 `bx lr`。
- 它必须与 `0x04326468` 配对：后者把旧 CPSR 放在 `r0` 返回，前者消费 `r0`。
- 两条都是 ARM 态、偶地址；从 Thumb C 代码调用必须走函数指针/`blx`（现有的 `gx9.h`/`plat_gx9.h` 已经这样做，地址保持偶数）。

**`IRQ_LOCK` 是必须的吗？** 是。它保证本核在“store + 发布 + 回读”期间不被中断处理程序插进来（中断处理程序有自己的 I-cache 视图，会把“一条 store + 一次广播”拆成两个事件）。它**不**能阻止其他核，所以它是 G2.6 的必要条件，不是 G2.10 的替代。

### 3.4 如果 SMP 位 / `ICIALLUIS` 不被支持：检测与退化

| 问题 | 检测 | 退化 |
|---|---|---|
| 这颗 A7 是不是 SMP？ | `MRC p15,0,r0,c1,c0,1` → `ACTLR`，Cortex-A7 **bit 6 = SMP** | `SMP=0`：**不执行** `ICIALLUIS/BPIALLIS`；`publish()` 走本核 `dcache_clean()` + `icache_invalidate_all()`（`0x043269A0`），`smplocal++`，日志 `actlr=/smpbit=` |
| 是不是 uniprocessor？ | `MRC p15,0,r0,c0,c0,5` → `MPIDR`，**bit 30 U=1** | 同 `SMP=0`；广播没有意义，本地维护即可 |
| `ICIALLUIS` 会不会 UNDEF？ | 不在运行时“试执行”（会 fault）；只在 `ACTLR.SMP=1` 时执行 | `SMP=0` 时根本不发广播指令；`SMP=1` 的 Cortex-A7 实现 ARMv7-A 多核扩展，`ICIALLUIS/BPIALLIS` 是架构指令 |
| 要不要严格拒绝？ | 操作者看 `smpbit=0` | 本补丁没有自动拒绝（避免改 navv7 行为）；`smp_sync.h` 已暴露 `gx9_smp_actlr()`，加 5 行即可“SMP=0 时拒绝所有代码钩子” |

> **注意**：`smp_sync.S` 本身不读 `ACTLR` 再分支；它总是执行广播序列。**是 C 层决定要不要调用它**。这样汇编保持简单、可审计；SMP 检测策略只在 `smp_sync.c` 一处。

### 3.5 14 条 CP15/barrier 编码（逐条断言）

`check_install_safety.py` G 组用 capstone 独立解码这 14 条（9 条例程内 + 5 条备选/检测）：

| # | 编码 | 指令 | 含义 | 在例程里？ |
|---:|---|---|---|---|
| 1 | `F57FF04F` | `dsb sy` | 等所有内存访问完成（full system） | ✅ (1)(3)(8) |
| 2 | `F57FF04B` | `dsb ish` | 等 Inner Shareable 域完成（备选） | 备选 |
| 3 | `F57FF04A` | `dsb ishst` | 等 store 完成，Inner Shareable（备选） | 备选 |
| 4 | `F57FF06F` | `isb sy` | 同步取指上下文 | ✅ (9) |
| 5 | `F57FF05F` | `dmb sy` | 只排序、不保证完成；单独用不够 | 备选（反例） |
| 6 | `F57FF05B` | `dmb ish` | 排序，Inner Shareable；单独用不够 | 备选（反例） |
| 7 | `EE072F3A` | `mcr p15,0,r2,c7,c10,1` | **DCCMVAC**：clean D line by MVA to PoC | ✅ (2) |
| 8 | `EE070F3E` | `mcr p15,0,r0,c7,c14,1` | **DCCIMVAC**：clean+invalidate D line by MVA | 备选 |
| 9 | `EE070F11` | `mcr p15,0,r0,c7,c1,0` | **ICIALLUIS**：broadcast I-cache invalidate | ✅ (4) |
| 10 | `EE070F15` | `mcr p15,0,r0,c7,c5,0` | **ICIALLU**：本核 I-cache invalidate | ✅ (5) |
| 11 | `EE070FD1` | `mcr p15,0,r0,c7,c1,6` | **BPIALLIS**：broadcast branch predictor invalidate | ✅ (6) |
| 12 | `EE070FD5` | `mcr p15,0,r0,c7,c5,6` | **BPIALL**：本核 branch predictor invalidate | ✅ (7) |
| 13 | `EE110F30` | `mrc p15,0,r0,c1,c0,1` | **ACTLR**：Cortex-A7 bit6=SMP | 检测 |
| 14 | `EE100FB0` | `mrc p15,0,r0,c0,c0,5` | **MPIDR**：bit30 U=uniprocessor | 检测 |

### 3.6 现有固件 helper `0x043269A0` 的对照

```
043269A0  e52de004  str  lr,[sp,#-4]!
043269A4  e24dd00c  sub  sp,sp,#0xc
043269A8  e10f3000  mrs  r3, apsr
043269AC  e58d3004  str  r3,[sp,#4]
043269B0  ebffff68  bl   0x4326758          ; 保存/关 IRQ
043269B4  f57ff04f  dsb  sy
043269B8  e3a00000  mov  r0,#0
043269BC  ee070f15  mcr  p15,0,r0,c7,c5,0  ; ICIALLU（本核）
043269C0  ee070fd5  mcr  p15,0,r0,c7,c5,6  ; BPIALL（本核）
043269C4  f57ff04f  dsb  sy
...
```

**没有 `c7,c1,0`（ICIALLUIS），没有 `c7,c1,6`（BPIALLIS）。** 这正是 G2.6 的前提；本报告的 `smp_sync.S` 补上这两个广播，并保留本核两条作为 belt & braces。

### 3.7 不能声明的东西

- **广播 ≠ 停核**：`ICIALLUIS` 让新字节对所有核可见，但不强制一个已经在目标函数里执行的核离开。`hook_swap`/`osd_vis_filter` 的 pass-through 设计就是为这个窗口准备的；trampoline **永不擦** 是配套前提（navv4/navv5 已修）。
- **没有 IPI/ack**：无法证明“所有核都过了 context sync”。Linux 的 `stop_machine_cpuslocked()` / ML 的 SGI+ack 才是证明；GX9 上没有找到 ThreadX 的对应 API。
- **没有真机**：QEMU/unicorn 能过 `ICIALLUIS`，不等于这台 A7 的 `ACTLR.SMP=1`；第一次飞行必须看 `actlr=`/`smpbit=`。
- **`smp_sync.S` 不是线程安全的“停核器”**：它只做 cache 可见性；多个核同时写同一个站点仍然需要外部串行化（本 payload 的写路径是单线程 install，不涉及）。

---

## 4. G2.10 — 安装时停核

### 4.1 三个选项的可行性与风险

| 选项 | 能证明什么 | 不能证明什么 | 风险 | 评价 |
|---|---|---|---|---|
| ① 只在“挂载回调”单任务上下文安装，避免并发 | 安装线程自己不在目标函数里 | 另一核/另一个任务是否正在 funnel/applier 里；任务会迁移 | 把“概率”当“证明”；现场可能正好是第一次 swap | **不能单独用**；可作为附加前提 |
| ② `IRQ_LOCK` + 反复 `ICIALLUIS` | 本核中断窗口关掉；新字节可见 | 其他核是否已经离开/正在执行 | 只解决本核，其他核照旧 | **必要，不充分** |
| ③ 站点加过渡态：先 16-bit `b .`（自旋），再写目标 `B.W` | 新到核一定在站点自旋，不会执行半条指令 | 已在 I1/I2 之间、最终 `str` 之后才取 I2 的核（窗口 A）；最终 `str` 拆分窗口（B） | 最终 store 在非对齐站点可能拆分；没有 ack | **本提案采用**，与 ② 合用 |

### 4.2 推荐：③ + ②

补丁里的 `gx9_code_write32_bridged()` 就是 ③；`IRQ_LOCK/IRQ_RESTORE` 是 ②。顺序：

```
irq_lock
  p_poke16(addr, 0xE7FE)     ; 16-bit 原子，站点进入自旋
  publish(addr,2)            ; DCCMVAC+DSB+ICIALLUIS+BPIALLIS+DSB+ISB
  settle()                   ; 256 nop（无 IPI/ack，只能启发式）
  p_poke32(addr, word)       ; 一条 str
  publish(addr,4)
  read back
irq_restore
```

为什么不是“先写 32-bit 再补 `b .`”：那会把最危险的写放在最前面；`b .` 必须在最终字之前，才能保证“新到核已经被陷阱接住”。

为什么 `settle` 是 256 个 `nop`：`settle` 的作用是给“已经进入站点、但还没走到第 2 个 halfword”的核一点时间，让它们**有机会**完成旧指令对（完成则安全），或停在 `b .` 后自旋。它不能保证那个核在这段时间里真的完成了 I1→I2——如果它正好在另一核的中断里，窗口会被拉长。没有 IPI/ack 就没有“确定所有核都到了”的办法；256 nop 在 GX9 上约 0.3–1 µs，足够覆盖一个函数入口的流水线深度，但**不是证明**。

### 4.3 本提案没有解决的那一段

- 已在站点执行完旧指令对、进入原函数的核：**安全**（旧指令完整，trampoline 在，pass-through）。
- 在 `b .` 之前取了旧 I1、但在最终 `str` 之后才取 I2 的核：**不安全**（窗口 A）。它会把新的 H2 当成 16-bit 指令；另一核的中断可以把这个窗口拉长。
- 在最终 `str` 拆分窗口里重新取指的核：**仍可能看到混合**（窗口 B）。
- 这两个窗口都是 `2 mod 4` 站点的物理限制；`settle` 只能降低概率，不能给证明。
- 如果要求“零 torn 窗口”：只能
  (a) 不装 funnel/applier（只装两个对齐站点），或
  (b) 做 stop_machine/IPI（需要 ThreadX API 或自建 SGI handler），或
  (c) 给 applier 做 16-bit `B` + `0x0407F5EC` 中继（需先做引用审计 + 可执行性验证）。
- 这三条都写在 §5 的下一步里；本报告不把 (b)/(c) 说成已完成。

---

## 5. 补丁清单与可应用性

### 5.1 文件与 hunk

| 文件 | hunk（快照行号） | 改了什么 |
|---|---|---|
| `port/gx9/navv7/smp_sync.h` | `-23,10 +23,20`、`-53,6 +63,21`、`-60,5 +85,7` | 新增 3 个 writer + 2 个计数器声明；补对齐规则注释 |
| `port/gx9/navv7/smp_sync.c` | `-27,16 +27,34`、`-45,6 +63,16`、`-75,11 +103,74` | ACTLR 检测/本地退化、`settle()`、`gx9_code_write32/16/bridged()`、计数器 |
| `port/gx9/navv7/navanav.c` | `-902,16 +902,16`、`-1191,16 +1191,16` | funnel 的 install/restore/undo：`gx9_code_write(FUNNEL,4)` → `gx9_code_write32_bridged(FUNNEL,…)` |
| `port/gx9/navv7/osd_off.c` | `-93,14 +93,14`、`-257,7 +257,8` | applier 的 `put_orig()` 两次 + install：→ `gx9_code_write32_bridged(OSD_APPLIER,…)` |
| `port/gx9/navv7/mute_key.c` | `-25,26 +25,22` | `put_site()`：4×`p_poke8` → `gx9_code_write32(MUTE_SITE,w)`；删除 `bytes_of()` |
| `port/gx9/navv7/mute_key2.c` | `-178,13 +178,18`、`-201,7 +206,6`、`-218,9 +222,7` | `0x041B5C2C` 的 install/undo/release：→ `gx9_code_write32(MUTE2_SITE,…)`；保留 thunk 的两次对齐 word store |

**`smp_sync.S` 不在 patch 里**：它是单独交付的完整文件，直接替换 navv7 的 `smp_sync.S`（符号兼容）。patch 的 C 代码只调用 `gx9_smp_sync_call` / `gx9_smp_actlr_call`，这两个符号在 navv7 现有 .S 和本目录 .S 里都有。

### 5.2 应用

```sh
cd <repo-root>
# 1) 替换 SMP 例程（可选：navv7 现有版本已是同一序列；本文件多了 MPIDR 读取，符号兼容）
cp out/install-safety/smp_sync.S port/gx9/navv7/smp_sync.S

# 2) 应用 C 补丁
git apply --check out/install-safety/install_write32.c.patch
git apply         out/install-safety/install_write32.c.patch
```

**冻结快照**：`out/install-safety/snapshot/navv7/`（`SHA256SUMS` 可复核）。补丁冻结在 `2026-12-09T10:28:30Z`；随后 navv7 的 `navanav.c` 又改过一次（`98f6488…` → `dcbbc5d…`），本补丁在 2026-12-09 18:33 +08:00（10:33Z）的当前 `port/gx9/navv7` 上**仍然 `git apply --check` 通过**。如果后续再漂移，只有 `navanav.c`/`osd_off.c` 的 install/restore 两段可能 fuzz；语义就是“把 `gx9_code_write(FUNNEL/OSD_APPLIER, …, 4)` 换成对应的 `gx9_code_write32*()`”，手工三行即可。

### 5.3 navv6（封尾稳定版）

navv6 没有 `smp_sync.*`。若要在 navv6 落同一方案，需要把 `smp_sync.S/.c/.h` 三个文件一起加进去，再把同样的 3 个站点改掉；`mute_key2.c` 那组不适用（navv6 没有 MUTEKEY=2）。本目录**没有**生成 navv6 patch，避免与“navv6 是封尾版”的约束冲突；`work/navv7` 的 3 组 hunk 可以直接对照生成。

---

## 6. 验证：108 条断言

运行：

```sh
python out/install-safety/check_install_safety.py
# -> assertions: 108   failed: 0   ALL PASS
```

分组（每条都实际执行，不是“声称”）：

| 组 | 条数 | 代表断言 |
|---|---:|---|
| A 证据/对齐 | 22 | `03_program.bin` sha256 匹配；funnel `%4=2`；applier `%4=2`；publisher `%4=0`；`0x041B5C2C %4=0`；funnel/applier 各是 2×16-bit |
| B 指令形态 | 3 | funnel = `ldr r2,[pc,#0x100]` + `push`；applier = `push` + `sub sp,#0x138`；`0x041B5C2C` = `bl 0x041B5150` |
| C `IRQ_LOCK` | 6 | 首字 `e10f3000` = `mrs r3,apsr`；`f10c0080` = `cpsid i`；`ee102fb0` = `mrc MPIDR`；`e1a00003` = `mov r0,r3`；`e12fff1e` = `bx lr`；ARM 态 |
| D `IRQ_RESTORE` | 5 | 入口 `f10c0080` = `cpsid i`（**不是** bare msr）；`+0x70` `e121f000` = `msr cpsr_c,r0`；`+0x74` `bx lr`；反汇编器确认 `msr cpsr_c,r0` |
| E 固件 helper | 4 | `0x043269A0` 有 `c7,c5,0` / `c7,c5,6`；**没有** `c7,c1,0` / `c7,c1,6` |
| F `smp_sync.S` | 12 | clang 汇编成功；19 条指令逐字节；9 条维护指令；无 `str`；6 个符号导出 |
| G 14 条编码 | 14 | 每条 `mcr/mrc/dsb/isb/dmb` 的编码 + 解码 + 含义 |
| H 写序列 | 18 | `gx9_code_write32` = 1×`p_poke32` + 0×`p_poke8/16`；bridged = 1×`p_poke16` + 1×`p_poke32` + 2×`publish` + 1×`settle`；源码 4×`p_poke8` 循环清零；5/3/1/3 个 writer 调用点 |
| I 补丁 | 24 | 14 hunk、6 文件、`git apply --check`、应用后字节一致、快照哈希 |
| **合计** | **108** | |

**对象级“4 次变 1 次”证据**（H 组，`llvm-objdump -dr`）：

```
<gx9_code_write32>:
  32: f7ff fffe  bl  ...   R_ARM_THM_CALL  p_poke32      ← 1
<gx9_code_write32_bridged>:
  2e: f7ff fffe  bl  ...   R_ARM_THM_CALL  p_poke16      ← 1（b .）
  42: f7ff fffe  bl  ...   R_ARM_THM_CALL  p_poke32      ← 1（最终字）
```

`p_poke32` 本体是 `6001 str r1,[r0]`；`p_poke8` 本体是 `7001 strb r1,[r0]`。所以“4×strb → 1×str”是可执行的断言，不是文字描述。

**未覆盖**（必须真机/更重工具）：

- `ICIALLUIS/BPIALLIS` 在目标 A7 上是否真的广播（看 `actlr=/smpbit=`）；
- `settle` 是否足够（没有 ack，无法证明）；
- 最终 `str` 在真总线上是否拆分、拆分窗口多宽；
- `0x0407F5EC` 是否无引用（如果以后要做 fully-atomic applier）；
- navv7 的完整 build/回归（navv7 正在并行修改；本目录不跑 navv7 build）。

---

## 7. 下一步（按收益排序）

1. **先落 G2.6**：把 `smp_sync.S` 合入 navv7，`publish()` 走 broadcast；第一次飞行读 `actlr=/smpbit=/smpsync=/smplocal=`。这是最可能救命的一条。
2. **落 G2.1 对齐站点**：publisher `0x041B4EE4`、`0x041B5C2C` 各 1×`str`；对象级断言已经给出。
3. **funnel/applier 用 `b .` 桥**：已包含在 patch 里；在报告/日志里明示“非对齐站点不是完全原子”。
4. **可选 fully-atomic applier**：对 `0x0407F5EC` 做 (a) 全镜像 PC-relative 字面量引用审计、(b) 4 字节 cave 可执行性验证、(c) 16-bit `B` + cave `B.W` 的 unicorn 场景；通过后再替换 applier 的桥。
5. **可选 stop_machine**：如果找到 ThreadX 的任务挂起/核间中断 API，做“所有核 rendezvous + 每核 ack + 写 + flush”的 stop-the-world；那是 G2.10 的唯一完全解。
6. **navv7 冻结后重生成 patch**：`python out/install-safety/make_patch.py` 只读 `snapshot/` 和 `work/`，不会碰 `port/gx9`；如果 navv7 的 install/restore 代码变了，先按 §5.2 的三行语义更新 `work/`，再重生成。

---

## 8. 附录：地址/常量速查

| 名称 | 地址/值 | 证据 |
|---|---|---|
| `IRQ_LOCK` | `0x04326468` | `mrs r3,apsr; cpsid i; ...; mov r0,r3; bx lr` |
| `IRQ_RESTORE` | `0x041B1C30` | `cpsid i; ...; msr cpsr_c,r0 @+0x70; bx lr` |
| `icache_invalidate_all` | `0x043269A0` | `ICIALLU + BPIALL`，**无** `ICIALLUIS/BPIALLIS` |
| `dcache_clean` | `0x0432688C` | `DCCMVAC` + `DMB`（不是 DSB） |
| `ACTLR` | `MRC p15,0,r0,c1,c0,1` | Cortex-A7 bit6=SMP |
| `MPIDR` | `MRC p15,0,r0,c0,c0,5` | bit30 U |
| `ICIALLUIS` | `EE070F11` | `mcr p15,0,r0,c7,c1,0` |
| `ICIALLU` | `EE070F15` | `mcr p15,0,r0,c7,c5,0` |
| `BPIALLIS` | `EE070FD1` | `mcr p15,0,r0,c7,c1,6` |
| `BPIALL` | `EE070FD5` | `mcr p15,0,r0,c7,c5,6` |
| `DCCMVAC` | `EE072F3A` | `mcr p15,0,r2,c7,c10,1` |
| `DSB SY` | `F57FF04F` | `dsb sy` |
| `ISB SY` | `F57FF06F` | `isb sy` |
| funnel | `0x0480A442` | `%4=2`，2×16-bit |
| publisher | `0x041B4EE4` | `%4=0`，2×16-bit |
| applier | `0x0407F9AA` | `%4=2`，2×16-bit |
| key record BL | `0x041B5C2C` | `%4=0`，1×32-bit `bl 0x041B5150` |
| applier cave 候选 | `0x0407F5EC` | 6 个零字节、4 对齐、−962 B；**未审计，未采用** |

---

**一句话**：G2.6 先落（最可能切断当场崩溃链），G2.1 的对齐站点用 `str`、非对齐站点用 `b .` 桥压窗口，G2.10 的完全闭环需要 stop_machine/IPI——当前平台没有证据支持，报告不假装它被修好了。
