# 运行时钩子的工程安全清单

**对象**：Panasonic DC-GX9（ARM Cortex-A7 / ARMv7-A / ThreadX SMP / Thumb-2）上的 RAM-only 载荷
**范围**：`port/gx9/novahold`、`port/gx9/navv5`（OSDOFF 钩 `0x0407F9AA`、MUTEKEY 改 `0x041B4EE4`）
**性质**：纯研究 + 文档；本报告不修改任何载荷源码
**日期**：2026-12-09

> **一句话**：我们现有的三个钩子，**失败关闭（fail-closed）做得很好，并发安全（SMP-safe）几乎是空白**。按 ARMv7 的并发修改规则，我们全部 4 字节 Thumb-2 入口补丁都落在"另一核正在执行时结果 UNPREDICTABLE"的类别里；这不是概率问题，是架构没有给保证。

---

## 0. 结论摘要

### 0.1 自审结果

按本报告第 2–6 节的清单，对三个载荷逐条对照，共 **42 项检查 × 3 个载荷**：

| 判定 | 数量 | 含义 |
|---|---:|---|
| ✅ PASS | 17 | 三个载荷都做到 |
| ⚠️ PART | 7 | 部分做到，或只对一个载荷成立 |
| ❌ FAIL | 18 | 至少一个载荷没做到 |

其中 **6 项 P0**（可导致冻结/重启/恢复失败或把一次崩溃放大成反复重启）：

1. **G1.3** 三个站点都有直接 `bl` 调用者，却都改了 32-bit 入口；Thumb-2 的 32-bit `bl` 本身也不在 CMODX 原子集合里，所以"改调用点"只有在能用 16-bit `b` 时才真正更安全。
2. **G2.1** 站点写入是 **4 次 `p_poke8`**，不是一次对齐的 32-bit store（`mute_key.c:41`、`osd_off.c:100/105/232`、`navanav.c:1081`、`novahold.c:623`）。我们在 `reports/swallow-study-2026-12-09.md:126` 转述对手实现时写的是"一次对齐的 32 位 store"；我们的实现退回了 4 次逐字节写。
3. **G2.6** 只用 `ICIALLU`（本核 I-cache），没有 `ICIALLUIS`/IPI/停核；GX9 是 ThreadX SMP（内部报告按四核记，见 S26）。
4. **G2.10** 补丁时没有任何停核、任务挂起、锁或每核 ack；"另一核此刻不在目标函数里"是假设，不是证明。
5. **G2.12** 失败回滚/卸载在恢复站点后**立刻擦 trampoline**：OSDOFF 的 `osd_off.c:302` 在 `restore_site()` 后立刻 `wipe_stubv()`；novahold/navanav 的安装失败回滚在 `unhook()` 后立刻 `wipe_stub()`（`novahold.c:933/947`、`navanav.c:1576/1593`）。没有静默期；若还有核停在旧 B.W 上，会跳进 0xFF。
6. **G4.9** 上一趟崩溃留下的补丁站点**没有收养/恢复路径**：`install()` 见到站点不是原字节就直接 REFUSE，`release()` 永远不会跑；旧 B.W 仍指向 stub，而新 payload 已经从同一基址重新加载，stub 的 hook 字面量可能指向被覆盖的旧镜像。

### 0.2 最危险的一处

**最危险的机制**是 **G2.10 + G2.6**：我们在没有停核的情况下改写正在运行的 32-bit Thumb-2 指令。ARMv7 的规则是：只有 **16-bit** 的 `B/NOP/BKPT/SVC`（Thumb）和 `B/BL/NOP/BKPT/SVC/HVC/SMC`（ARM）在"另一核并发执行"下保证原子；其余指令 concurrent modification and execution 是 **UNPREDICTABLE**（S10）。我们的三个入口补丁（`B.W`、`movs+bx`、`B.W`）都不在集合里。**一次"没炸"只是时序上没撞上，不是安全。**

**最危险的后果**是 **G4.9 + G2.12 + G2.11 的组合**：一次崩溃/复位把站点留在补丁态；下次开机载荷重新加载，`install()` 把它当"站点不匹配"拒绝，`release()` 不跑，旧跳转继续指向 stub；stub 里的 hook 字面量指向旧镜像地址，而该地址已经被新 payload 覆盖。结果可能是"每次开机到第一次 swap 就崩"的循环；在旧逻辑下只有彻底断电（RAM 清空）才能出来，带收养逻辑的新 payload 可以在第一次 swap 前恢复。我们自己的设计文档 `reports/swallow-study-2026-12-09.md:412-414` 本来就要求"`install()` 见到站点已经是我们的补丁字会认作已装（幂等）"——实现没做。

**更直接的当场崩溃路径**：`unhook()` 没有回读（G2.11），调用者在它之后无条件 `wipe_stub()`（`novahold.c:932-933`、`946-947`；`navanav.c:1575-1576`、`1592-1593`）。如果恢复写失败，或者另一核的 I-cache 仍持有旧 B.W（G2.6 没有跨核失效），下一次 swap 会跳进刚被擦成 0xFF 的 stub 槽——不是"下次开机"，是当场。`unhook()` 的 `mem_copy` + `dcache_clean` + `icache_invalidate_all` 既没有回读，也没有等另一核。

### 0.3 立刻能改的一条（两处，都是小改）

**第一条（5–10 行，先做）：站点一旦打过补丁，恢复/回滚路径就不要再擦 trampoline。**

`unhook()` 写回 4 B 后没有回读，调用者却无条件 `wipe_stub()`（`novahold.c:932-933`、`946-947`；`navanav.c:1575-1576`、`1592-1593`）；`osd_off_disarm` 在 `restore_site()` 后无条件 `wipe_stubv()`（`osd_off.c:302`）。问题不只是"本地恢复可能失败"：**即使本地回读成功，另一核的 I-cache 仍可能持有旧 B.W（G2.6 只做了本核 ICIALLU）**，它跳进来时 trampoline 已经被擦成 0xFF，当场崩。

最小的修法不是"加一个回读门控"，而是**不要擦**：

```c
/* unhook(): 写回 + 回读，回读结果只用于状态/日志，不再作为擦除的门 */
static int unhook(void)
{
    int ok = (p_peek32(FUNNEL) == FUNNEL_ORIG);
    ...
    if (st.patched && p_peek32(FUNNEL) == st.patched) {
        mem_copy((u8 *)FUNNEL, orig, 4);
        dcache_clean((void *)FUNNEL, 4u);
        icache_invalidate_all();
        ok = (p_peek32(FUNNEL) == FUNNEL_ORIG);
    }
    if (ok) st.done = 1u;
    return ok;
}
/* 失败回滚 / release：不调用 wipe_stub()，让 stub 以 inert 状态留着 */
```

- `hook_swap()` 开头加 `if (st.done) return 0;`：万一还有核跳进 stub，C hook 直接放行，stub 重放原序言、继续原路径。
- `osd_vis_filter()` 已经在 `!g.installed` 时返回 0；所以 OSDOFF 只要不擦 `stubv`，旧 B.W 跳进来也是 pass-through。
- 下一次 `install()` 用 `slot_is_our_stub()` / `osd_off_slot_matches()` 识别并回收这些字节（这两个函数已经存在）。
- 如果一定要擦：先停核/跨核 I-cache 失效/确认所有核过了 context sync，再擦。

这比"加回读门控"更彻底：它同时覆盖"本地恢复失败"和"另一核仍持有旧 B.W"两种路径。`unhook()` 的回读仍然值得加，但只用于**如实上报**（`unhook_fail=1`），不要用它单独决定是否擦。

**第二条（约 20 行）：把 install 的站点检查从"两态"改成"三态"，并在写任何东西之前先处理上一趟的残留**：

```
site = peek32(SITE)
if site == ORIG:            proceed            # 正常
elif site == OUR_PATCH:     restore(ORIG);      # 收养/恢复上一趟，记 recov=1
                            clean+invalidate; readback
                            proceed
else:                       REFUSE              # 别人的字节，一个字节都不写
```

- `novahold` / `navanav`：`OUR_PATCH` = 从 `FUNNEL` 到 `STUB_SLOT` 的 B.W 四个字节（可现算，不靠猜）。
- `osd_off`：`OUR_PATCH` = 从 `OSD_APPLIER` 到 `OSD_STUBV` 的 B.W。
- `mute_key`：`OUR_PATCH` 就是 `0x47702001`；直接置 `g.orig=MUTE_SITE_ORIG; g.installed=1; g.magic=MUTE_MAGIC; return MUTE_OK;`，让后面的 release 能正常写回。

约 20 行/载荷 + 一个 unicorn 场景（先把站点预置成补丁字，再跑 `entry()`，断言站点恢复为原字节、并且 `recov=1`）。它不解决 G2.10，但它把"一次崩溃 → 永久 boot loop"这条链先切断。

### 0.4 结构上必须补的一条

**在不具备停核能力之前，不要再增加 32-bit 入口补丁。** 三种正确形状，按优先级：

1. **改数据**：如果行为由一个数据字/指针控制，写数据（对齐 32-bit store，无需 I-cache 维护）。OSDOFF 最终改的就是 `v[8]` 这个数据字，但它目前是通过代码钩子改的；如果能找到"直接写 shadow + 触发 rebuild"的数据路径，它是最有希望改成纯数据补丁的。swap 漏斗的索引/提交不是单字能替代的。
2. **16-bit `B` 近跳板**：只有 16-bit `B` 在 Thumb 的原子集合里，射程 ±2 KB。我们对三个站点 ±2 KB 做了 cave 扫描（`out/hook-safety/cave-scan.txt`）：**funnel/applier 没有 ≥16 B 的 00/FF 连续空洞**（applier 附近只有一个 8 B 空洞，不够放一个完整的 C relay）；publisher 附近有一个 4 B 空洞，理论上够放 `movs r0,#1; bx lr`，但它是否可执行、是否真的空闲未验证。所以这条路目前只能算"MUTEKEY 可能可用"，funnel/applier 不可用。**注意**：16-bit `B` 只保证"这条分支指令"的原子性；relay 代码本身必须先写好并让执行核看到（新 cave 没有旧 I-cache 行，但仍要做 clean/invalidate），否则只是把风险移到 relay 的取指。
3. **停核/停任务后再打 32-bit 补丁**：Linux ARM 的 `patch_text()` 就是 `stop_machine_cpuslocked()` + 写 + `flush_icache_range()`（S8）。这是唯一能覆盖我们现有 32-bit 补丁的架构级做法。GX9 上需要找到 ThreadX 的任务挂起/核间中断手段，或者证明某个锁（如 OSDOFF 的 lock 0x13）被目标函数的所有调用者持有，然后在锁内打补丁。

> **一个必须澄清的误区**：本报告早期版本曾建议"把入口补丁改成 `bl`→`bl` 调用点，因为 BL 在 ARMv7 原子集合里"。这对 **ARM 状态**成立，对 **Thumb-2 不成立**：Thumb 的原子集合只列了 **16-bit** 的 `B/NOP/BKPT/SVC`（S10）。32-bit Thumb `BL` 是两条 halfword，和我们的 4 字节入口补丁是同一类。已在 §3.1 和自审表 G1.3 更正。

---

## 1. 证据基线

### 1.1 三个"成功"的钩子

| 钩子 | 站点 | 形态 | 为什么当时能工作 | 证据 |
|---|---|---|---|---|
| EGL 交换漏斗 | `0x0480A442` | 4 B 入口 → `B.W STUB_SLOT`；stub 调 C，放行时重放 `ldr r2,[pc,#0x100]` + `push {r4,r5,r6,lr}`，抑制时返回 1 | 单点、显示任务上下文；补丁窗口内没有撞上另一核执行（推断，无运行时证明） | `novahold/sites.h:43-48`、`stub.S` |
| 平面可见性 applier | `0x0407F9AA` | 4 B 入口 → `B.W 0x03E9F0C8`；stub 调 filter，重放 `push {r4,lr}` + `sub sp,#0x138`，回跳 `0x0407F9AE` | 单调用者 `0x0406C368`、调用者持 lock 0x13、filter 有界 | `navv5/osd_off.c:17-33`、`stubv.S` |
| 按键发布者 | `0x041B4EE4` | 4 B 入口 → `movs r0,#1; bx lr`（无 trampoline） | 两个 key 调用者、返回 1 走成功臂、清 busy latch | `navv5/mute_key.h:57-75` |

**共同点**：都是"单点、普通任务上下文、站点前 4 字节是普通序言、不是 guard/跳表"。这三个条件缺一个，风险等级就跳一档。

### 1.2 危险案例：`0x0405056C`

真实字节（`out/hook-safety/disasm-sites.txt`）：

```
0405056c  0928        cmp   r0, #9
0405056e  18d2        bhs   <越界处理>
04050570  dfe800f0    tbb   [pc, r0]      ; 跳表，kind 0..9
```

- 它是 **(kind, idx) → 指针** 的共享叶分发器：**28 个 `bl` 调用点 / 24 个宿主函数 / 0 个 `b.w` 入口**（`reports/firmware-map-2026-12-09.md:572`、`:788`）。
- 另一条路线把入口换成 12 B relay，真机结果：C 版读卡后关机，纯汇编版读卡中死机（`reports/web-watch2-2026-12-09.md:54-55`）。
- 我们最初的归因是"guard 被跳过，`r0>=9` 进 `tbb` 越界"（`reports/to-them-2026-12-09.md:119-130`）；后来对方贴出 relay 明确重放了 `cmp r0,#9; bhs`，我们在 `reports/reply6-to-them-2026-12-09.md:65-76` **正式撤回**这条归因，剩下三个候选：12 B relay 的栈/返回地址、SMP 重入、`r12` 的用法。
- **这次撤回本身就是一条工程原则**：没有 trampoline 字节和调用栈，不要写"已证"；"入口前 4 字节是 guard"只能说明"这里不适合改"，不能直接推出"崩机就是 guard 被跳过"。

**设计层面的结论不受归因撤回影响**：

1. 28 路共享的叶级基础设施，改入口等于让 28 条路径同时依赖"跳板已驻留、可重入、上下文允许"。
2. 入口含 guard + `tbb` 时，重放必须**逐指令、按原顺序、保留 guard 的目标**；12 B relay 要同时容纳 `cmp`、条件跳、跳板调用、返回，栈/寄存器余量非常紧。
3. 更稳的做法是**钩调用点**（那条路径真正关心的一个 `bl`），而不是钩被 28 路共享的入口；但注意 §0.4 的 Thumb-2 原子性限制——"钩调用点"在语义上更干净，不代表 32-bit `BL` 补丁在并发下就安全。

### 1.3 证据等级

本报告用四类标记：

- **[A]** 架构/厂商文档明文（ARM ARM、Arm 社区博客、Linux 内核文档）。
- **[O]** 我们自己在**真机/真实固件**上观测或逐字节复核过（`out/gx9_dec/`、`out/hook-safety/`）。
- **[D]** 从 [O]/[A] 机械推导（地址差、编码、扇入统计）。
- **[I]** 推断/待验证；文中会明说。

---

## 2. 钩点选择决策树

### 2.1 先问四个问题

在选钩点之前，按顺序回答：

1. **我要改变的是"行为"还是"数据"？** 如果最终只是让某个数据字/指针换值，先找数据写点；数据写不需要 I-cache 维护。
2. **谁可能执行这段代码？** 单任务？多任务？中断？多核？把"可能"列成表，不要用"应该不会"。
3. **我能不能让它们全部停下来？** 停核、停任务、拿住所有调用者都持有的锁、或者证明目标指令属于 16-bit 原子集合。
4. **最小的原子写是什么？** 能 16-bit 不 32-bit；能单次 store 不逐字节；能改数据不改代码。

### 2.2 决策树

```
要拦截的行为
│
├─ 能通过改一个数据字/指针实现？
│   ├─ 是 → 写数据（对齐 32-bit store）→ 无需 I-cache；仍要验证旧值/邻域
│   └─ 否 ↓
│
├─ 目标函数有直接 bl 调用者，且调用点与目标语义一一对应？
│   ├─ 是 → 优先钩调用点（语义更干净：扇入小、不碰 guard、返回地址天然正确）
│   │        ├─ 能用 16-bit B 跳到 ±2 KB 内的 relay？ → 原子，安全
│   │        └─ 只能 32-bit BL/B.W？ → 仍需停核/静默（见下）
│   └─ 否 ↓
│
├─ 必须钩函数入口？
│   ├─ 入口是普通序言（无 guard/跳表/IT 块），且能完整重放前 N 条指令？
│   │   ├─ 是 → 重放式 trampoline；写 4 B 前必须停核/静默
│   │   └─ 否 → 不钩；换调用点/换数据点/换方案
│   └─ 入口是 guard + tbb / 多路分发器？ → 不钩入口（28 路事故）
│
└─ 只能"边执行边改"且无法停核？
    └─ 拒绝上线；32-bit Thumb 补丁没有架构保证
```

### 2.3 什么情况下必须钩调用点

| 条件 | 为什么 | 出处/例证 |
|---|---|---|
| **扇入大**（几十个调用者） | 改入口会让所有调用者同时依赖你的跳板；一个上下文不满足就全体崩 | `0x0405056C`：28 `bl` / 24 宿主（S21） |
| **入口带 guard / 跳表** | 入口语义依赖 `r0` 范围和跳表；替换后必须逐条重放 guard，否则越界 | `cmp r0,#9; bhs; tbb`（S21/S24） |
| **可能被中断/多核调用** | 入口是"所有路径的汇合点"，并发概率最高；调用点通常在某一个任务/锁内 | ML 的 CPU1 busy-wait/SGI（S15）；Linux stop_machine（S8） |
| **需要保持返回地址语义** | `bl` 调用点进 relay 时 LR 就是"调用后返回地址"；relay 尾调原函数，原函数返回给原调用者，语义不变 | 我们的 funnel 调用点 `0x047F4218`、applier `0x0406C368` |
| **只关心某一条调用路径** | 钩入口会误伤其他调用者；钩调用点只影响目标路径 | MUTEKEY 其实只关心 key 路径的两个 caller（`0x041B5CA0`/`0x041B60E8`） |

**但"钩调用点"不是并发安全的充分条件**：Thumb-2 的 32-bit `BL` 不在原子集合里。调用点方案要真正安全，要么用 16-bit `B`（±2 KB），要么同样停核。

### 2.4 钩入口时"重放序言"的正确形状

**总原则**：**按指令重放，不按字节抄**；只重放被覆盖的完整指令；重放后跳到"第一条没被覆盖的指令"。

| 检查 | 正确做法 | 陷阱 |
|---|---|---|
| **指令边界** | 先反汇编前 8–16 B，确认 16/32-bit 指令边界；只覆盖完整指令 | 覆盖半个 32-bit 指令 → 取指直接 UNPREDICTABLE |
| **PC 相对** | `ldr rX,[pc,#imm]`、`adr`、`b/bl` 不能原样搬到新地址；要么重编码，要么用绝对地址字面量 | 我们的 funnel stub 用 `Lsite=0x0480A544` + `ldr r2,[r2]`，绕开 PC 相对（`stub.S:34-35`） |
| **字面量池** | 重放指令若读附近 literal，trampoline 必须自带该 literal 或它的地址；literal 要在可达范围 | ML 的 `convert_f_patch_to_patch` 明确：PC 在 Thumb 下按 +2/+4 变化（S14） |
| **`push` 与 SP 对齐** | AAPCS 公共接口要求 8 B 对齐；push 寄存器数是 4 的倍数（或补 padding） | 我们 `push {r0-r3,r12,lr}` = 24 B；`push {r4,r5,r6,lr}` = 16 B（`stub.S:28,36`） |
| **Thumb 位** | 所有函数指针 `|1`；`bx/blx` 的 bit0 决定状态；`B.W` 目标写偶数地址但保持 Thumb 状态 | `hook_val=THUMB(hook_swap)`、`Lcont=FUNNEL_CONT|1`（`novahold.c:569,597`） |
| **`r12` 别名** | `r12` 是 caller-saved scratch；不要指望它跨 `bl` 存活；要用就先存 | 我们的 stub 在 `blx` 前 `ldr r12,Lhook`，返回后 `pop` 恢复（`stubv.S:32-34`） |
| **`lr` 语义** | 入口 hook 是 `B.W` 进来的，LR 是**调用者的返回地址**；C 调用会覆盖 LR，必须保存/恢复 | `push {...,lr}` 保存；放行时 `pop` 后再 `push {r4,...,lr}` 重放原序言 |
| **IT 块/条件执行** | 被覆盖指令若在 IT 块内，搬到 trampoline 会失去 IT 条件 | 入口落在 `itt/ite` 中间时直接拒绝 |
| **函数边界** | 不要覆盖到下一个函数；检查前一条指令是 `pop ...,pc`/`bx lr` 等边界 | `FUNNEL_PREV=0x0480A43E` 必须 `0xE8BD`（`sites.h:46`） |

**重放形状（我们 funnel stub 的正例）**：

```
入口 0x0480A442:  ldr r2,[pc,#0x100]     ; 2 B
0x0480A444:       push {r4,r5,r6,lr}     ; 2 B
0x0480A446:       subs r2,#0x14          ; ← continuation
```

trampoline：

```
push {r0-r3,r12,lr}      ; 保存参数/LR，SP 8 对齐
ldr  r3, Lhook           ; r3 = hook|1
blx  r3                 ; C hook(surface, idxp)
cmp  r0,#0
bne  suppress
pop  {r0-r3,r12,lr}      ; 恢复入口寄存器
ldr  r2, Lsite           ; 绝对地址 0x0480A544
ldr  r2, [r2]            ; 读活值（不是抄死值）
push {r4,r5,r6,lr}       ; 重放 #2
ldr  r2, Lcont
bx   r2                  ; 回 0x0480A446
suppress:
pop  {r0-r3,r12,lr}
movs r0,#1
bx   lr
```

**为什么这样对**：覆盖的两条指令都完整重放；`ldr` 的 PC 相对被替换成"绝对地址 + 读活值"；`push` 的 SP 对齐保持；LR 在 C 调用前后一致；返回 1 时完全跳过原漏斗，调用者只看到 `r0=1`。

**外部对照**：Dobby 的 ARM 重定位器显式处理 `ldr_literal`、`adr/adrp`、`b/bl/blx`，其余指令才原样重写（S18）；And64InlineHook 对 AArch64 的 `B/BL/CBZ/CBNZ/TBZ/TBNZ/LDR literal` 逐条重编码，超范围分支要 veneer（S19）。结论：trampoline 不是"把前 N 字节 memcpy 过去"，而是"一个小型重定位器"；搬不了就拒绝，不要猜。

### 2.5 三个 stub 逐条对照

| 检查 | funnel `stub.S` | OSD `stubv.S` | MUTEKEY `mute_key.c` |
|---|---|---|---|
| 覆盖完整指令 | ✅ 2×16 bit | ✅ 2×16 bit | ✅ 2×16 bit |
| PC 相对 | ✅ 绝对字面量 | ✅ 被覆盖序言无 PC 相对 | N/A 不重放 |
| literal 池 | ✅ 3 个字面量在 blob 内 | ✅ 1 个 hook 字面量 | N/A |
| SP 对齐 | ✅ 24 B + 16 B | ✅ 24 B + 8 B | N/A 不调 C |
| Thumb 位 | ✅ `|1` + 检查 | ✅ `|1` + 检查 | ✅ 返回 `bx lr` |
| r12 | ✅ 保存/恢复 | ✅ 保存/恢复 | N/A |
| LR | ✅ 保存/恢复 | ✅ 保存/恢复 | ✅ 直接 `bx lr` 回 caller |
| 函数边界 | ✅ `FUNNEL_PREV` 检查 | ✅ `OSD_CONT` 检查 | ✅ `MUTE_PREV` 检查 |
| **32-bit 并发原子性** | ❌ B.W 不在集合 | ❌ B.W 不在集合 | ❌ `movs+bx` 不在集合 |
| **跨核 I-cache** | ❌ 只 ICIALLU | ❌ 只 ICIALLU | ❌ 只 ICIALLU |

### 2.6 反例：为什么 `0x0405056C` 不能钩入口

- 入口 4 B = guard（`cmp/bhs`），不是普通序言；trampoline 必须重放 guard，并且保留 `tbb` 的跳表基址。12 B relay 要同时放：重放 guard、条件跳、跳板、返回，寄存器/栈余量极紧。
- 28 个调用者横跨 4 个地址区、至少 4 个子系统；好几个是"序言后第 2–8 字节就 `bl` 它"的薄包装（`reports/lut-audit-2026-12-09.md:102`）。
- 即使 relay 完全正确，32-bit 入口补丁在四核 SMP 上仍然没有原子性保证；"这次没炸"不等于"安全"。
- **正确做法**：钩那条真正关心的调用点（例如 `0x0403F31E`，`reports/adopt-or-avoid-2026-12-09.md:138`），或者只读探针 + 改数据，不碰共享入口。
- **同类项目的纪律**：Magic Lantern 的 `patch.h` 明确写 "hooking on instructions that do relative addressing is not fully supported; `LDR Rn, [PC, #off]` is fine (relocated)"（S13）；CHDK 的 `boot.c` 用 8 B `ldr.w pc,[pc,#0]` + `.long target+1`，并注明 "Must replace 8 bytes!"（S17）。两者都说明：入口 hook 的可行域很窄，必须按指令/字面量处理。

---

## 3. ARMv7-A 自修改代码清单

### 3.1 架构规则（先记四条）

**规则 1：ARMv7 的并发代码修改只有一个很小的原子集合。**

> "For ARMv7, there are small subsets of instructions for ARM and Thumb which are guaranteed to be atomic wrt concurrent modification and execution of the instruction stream between different processors:
> **Thumb: The 16-bit encodings of the B, NOP, BKPT, and SVC instructions.**
> **ARM: The B, BL, NOP, BKPT, SVC, HVC, and SMC instructions.**"
> —— Will Deacon，LKML 2012-12-07，引 ARM ARM A3.5.4（S10）

**关键点**：Thumb-2 的 32-bit `B.W`、32-bit `BL`、`movs+bx`、`push+sub` **都不在集合里**。不在集合里的指令，另一核并发执行时是 **UNPREDICTABLE**；不是"旧或新"，是"可能任意"。

**规则 2：`ISB` 不跨核广播。**

> "the `isb` instruction is not broadcast to other cores"
> —— Arm 社区 "Caches and Self-Modifying Code: Working with Threads"（S4）

补丁核执行 `ISB` 只刷新自己的流水线；其他核需要各自的 context synchronization event（ISB 或异常返回），或者由你停核/发 IPI。

**规则 3：I-cache 维护完成，不等于执行核看到了新指令。**

> "The completion of an instruction cache maintenance operation is guaranteed to be visible to the instruction fetch only after the execution of an ISB instruction or an exception entry or return from exception."
> —— ARM ARM "Ordering of cache and branch predictor maintenance operations"（S2）

**规则 4：D-cache 和 I-cache 不保证一致。**

写代码 → D-cache 里是新的；I-cache 里可能是旧的。必须 clean D 到 PoU，再 invalidate I；顺序反了会执行旧字节（S3/S5）。

### 3.2 逐步清单（单核，或已停核）

以"4 字节对齐、单 cache line 内、替换 2 条 16-bit 指令"为例：

| 步 | 动作 | 指令/调用 | 为什么 | 常见错误 |
|---:|---|---|---|---|
| 0 | **停核/停任务**，或证明目标指令属于 16-bit 原子集合 | `stop_machine` / 挂起调用者 / 拿住调用者锁 | 32-bit Thumb 补丁没有并发保证 | "应该不会那么巧" |
| 1 | 写**一次**对齐的 32-bit store | `str`/`p_poke32` | 消除逐字节撕裂；但仍不改变 CMODX 类别 | 4×`strb`、`memcpy` 4 B |
| 2 | clean D-cache 到 PoU | `DCCMVAC`（c7,c10,1）或 `DCCMVAU`（c7,c11,1） | 让新字节离开 D-cache 到 PoU | 只 clean 不 invalidate I；clean 错范围 |
| 3 | **DSB** | `dsb sy` / `dsb ish` | 等 clean 完成，后续 I-invalidate 才能看到 | 用 DMB 代替 DSB |
| 4 | invalidate I-cache | `ICIMVAU`（按 MVA）或 `ICIALLU`（全清）；SMP 用 `ICIALLUIS` | 丢掉旧指令行 | 只清本核；只 clean 不 invalidate |
| 5 | invalidate BTB/分支预测器 | `BPIMVA`/`BPIALL`；SMP 用 IS 变体 | 分支目标可能缓存旧地址 | 忘了 BTB |
| 6 | **DSB** | `dsb sy` | 等 I/BTB invalidate 完成 | 省掉 |
| 7 | **ISB** | `isb sy` | 刷新本核流水线 | 省掉；或以为它会广播 |
| 8 | 其他核各自 context sync | 每核 ISB / 异常返回 / IPI / 停核 | ISB 不广播 | 只在本核做 ISB |
| 9 | 回读验证 | 读回站点；必要时用 uncached 别名 | 证明写进去了 | 只信 D-cache 回读；不回读 |

**ARM 官方给的 AArch64 形状**（S3）：

```
str  <new_instruction>, [x0]
dc   cvau, x0
dsb  ish
ic   ivau, x0
dsb  ish
isb
```

**Linux ARMv7 的范围维护形状**（S9，`v7_coherent_user_range`）：

```
DCCMVAU per line        @ clean D to PoU
dsb ishst
ICIMVAU per line        @ invalidate I by MVA
BPIALL/BPIMVA           @ invalidate BTB
dsb ishst
isb
```

**Linux ARMv7 的全清形状**（S9，SMP）：

```
mcr p15, 0, r0, c7, c1, 0   @ ICIALLUIS: invalidate I-cache inner shareable
```

注意：我们的固件 helper 用的是 `c7,c5,0`（ICIALLU，本核），不是 `c7,c1,0`（ICIALLUIS，inner shareable）。

### 3.3 SMP 下怎么办

按可靠性从高到低：

1. **停核（stop-the-world）**：Linux ARM 的 `patch_text()` 用 `stop_machine_cpuslocked()`，让所有核进到一个 rendezvous，再写、再 `flush_icache_range()`（S8）。这是最稳的。
2. **每核 IPI + ack**：给每个核发 SGI，让它们在 handler 里执行 `DSB; ISB` 并置 ack；等所有 ack 再放行。ML 的 `patch_mmu.c` 用的是 CPU1 busy-wait + SGI（S15）。
3. **Inner Shareable 广播**：`ICIALLUIS`/`BPIALLIS` 只在处理器配置为参与 Inner Shareable 域（`ACTLR.SMP`）时广播（S31）；广播不是"停核"，仍要每核 `ISB` 或异常返回。
4. **锁住所有调用者**：如果目标函数的所有调用点都持同一把锁（OSDOFF 的 lock 0x13），拿住锁再打补丁，可以保证没有核在函数里；但要注意"已经在函数里、还没拿锁"的边界（如果锁是在函数内部拿的，就不行）。
5. **只改 16-bit 原子指令**：16-bit `B` 射程 ±2 KB；没有 cave 就不可用。即便有 cave，也只保证分支指令原子，relay 代码要先可见（clean/invalidate）。
6. **`LDREX/STREX` 哨兵**：只能串行化写者/检测重入，不能替代 I-cache 同步，也不能让另一核的流水线刷新。不要把它当停核替代品。

### 3.4 常见错误

| # | 错误 | 后果 | 正确做法 |
|---:|---|---|---|
| 1 | 只 clean D，不 invalidate I | 执行旧指令 | clean → DSB → invalidate I → DSB → ISB |
| 2 | 先 invalidate I，后 clean D | 取指可能在新字节写回前发生 | 顺序不能反 |
| 3 | 用 DMB 代替 DSB | 维护操作未完成就继续 | DSB |
| 4 | 只清本核 I-cache | 另一核继续执行旧代码/旧分支 | ICIALLUIS / IPI / 停核 |
| 5 | 只在本核 ISB | 其他核流水线没刷新 | 每核 context sync |
| 6 | 4×`strb` / `memcpy` | 半条指令被取指 | 单次对齐 32-bit store |
| 7 | 补丁跨 cache line | 两次维护、两次取指，窗口翻倍 | 拒绝；或停核后一次维护 |
| 8 | 改正在执行的函数 | CMODX UNPREDICTABLE | 停核/停任务；或 16-bit 原子指令 |
| 9 | 回读用 cached load | 只证明 D-cache，不证明内存/其他核 | uncached 别名 / 维护后回读 |
| 10 | 恢复时先擦 trampoline，后恢复站点 | 旧 B.W 跳进 0xFF | 先恢复站点，静默后再擦 |
| 11 | 恢复不读回 | 以为恢复了，其实没有 | 写后回读 + 状态 |
| 12 | 在 ISR/临界区里调 cache helper | 会短暂关 IRQ，拉长中断延迟 | helper 保存/恢复 CPSR.I，不会把已关的中断打开；但仍不要在大范围 clean 时指望低延迟 |

### 3.5 我们的固件 cache helper 实际做了什么

**这是本报告最值得贴到代码注释里的一段。** 反汇编见 `out/hook-safety/disasm-cache-helpers.txt`。

#### `dcache_clean` @ `0x0432688C`（ARM 态，偶地址）

```
push {r4,r5,lr}
mrs  r3, apsr
str  r3, [sp,#4]
bl   0x04326758          @ mrs CPSR; orr #0x80; msr cpsr_c => CPSR.I=1（临时关 IRQ；原值存在 [sp,#4]）
...
mcr  p15,0,r4,c7,c10,1   @ DCCMVAC：clean by MVA
...
dmb  sy                  @ 注意：DMB，不是 DSB
ldr  r3,[sp,#4]
tst  r3,#0x80
bl   0x04326768          @ 若原 I=0，则清 I（恢复原状态）
pop  {r4,r5,pc}
```

- **语义**：DCCMVAC = clean only（不是 clean+invalidate）。
- **结尾是 DMB，不是 DSB**；单独调用它，不能保证 clean 对后续 I-invalidate 完成。
- **它保存/恢复 CPSR.I，不会把已关的中断打开**：进入时先 `mrs` 把完整 CPSR 存到 `[sp,#4]`，置 I；退出时 `tst #0x80`，原来 I=1 就跳过，否则清 I。反汇编器把 `mrs` 显示成 `apsr`，但实际读的是 CPSR（Unicorn 验证：CPSR=0x13/0x93 读回同值）。所以它只是在一段范围内临时关 IRQ。

#### `icache_invalidate_all` @ `0x043269A0`（ARM 态，偶地址）

```
str  lr,[sp,#-4]!
...
bl   0x04326758          @ CPSR.I=1（临时关 IRQ）
dsb  sy                  @ ← 这一条把前面的 DCCMVAC 等完成
mov  r0,#0
mcr  p15,0,r0,c7,c5,0    @ ICIALLU：invalidate 本核 I-cache
mcr  p15,0,r0,c7,c5,6    @ BPIALL：invalidate 本核 BTB
dsb  sy
isb  sy
dmb  sy
...
bl   0x04326768          @ 若原 I=0，清 I（恢复）
```

- **本地核的顺序是对的**：`DCCMVAC … DMB` → `DSB` → `ICIALLU` + `BPIALL` → `DSB` → `ISB`。那个 `DSB` 在 icache helper 的开头，正好补上了 `dcache_clean` 只给 DMB 的缺口。
- **但这是"两个 helper 的实现恰好拼成正确顺序"，不是 payload 显式保证的**。如果固件换版本、helper 改了，payload 不会知道。
- **ICIALLU 是本核**，不是 ICIALLUIS；BTB 也是本核。四核 SMP 下，其他核没有被清。
- **同样保存/恢复 CPSR.I**。

#### `dcache_clean_invalidate` @ `0x04326778`

- DCCIMVAC（clean+invalidate by MVA），结尾 DMB；同样保存/恢复 CPSR.I。
- 我们只在"读 GPU 可能改写过的帧缓冲"前用它（`hook_swap` 的 INTACT 采样、`probe_run`），这是对的：读前必须 clean+invalidate，只 clean 会读到旧值（`reports/SEND-2026-12-08-final.md:222` 已记这条）。

**结论**：我们的"clean → icache_invalidate_all"在**本核**上顺序成立，但：

1. 依赖 helper 的内部 DSB，未在 payload 里校验/注释；
2. 没有跨核失效；
3. 会在一段范围内临时关 IRQ；在 ISR/临界区里调用会拉长延迟，但它保存/恢复 I，不会把已关的中断打开。

### 3.6 我们现在的顺序哪里对、哪里不够

| 检查 | 现状 | 判定 |
|---|---|---|
| 单次对齐 store | 4×`p_poke8` | ❌ |
| clean D | `dcache_clean`（DCCMVAC） | ✅ |
| clean→DSB | DSB 在 `icache_invalidate_all` 开头 | ⚠️ 依赖 helper |
| invalidate I（本核） | `ICIALLU` | ✅ |
| invalidate BTB（本核） | `BPIALL` | ✅ |
| DSB + ISB（本核） | helper 结尾 | ✅ |
| 跨核 invalidate | 无 | ❌ |
| 停核/静默 | 无 | ❌ |
| 回读 | 有（本地 cached） | ⚠️ |
| 恢复回读 | novahold 无；osd/mute 有 | ❌/✅ |
| helper 语义校验 | 无 | ❌ |

---

## 4. 重入、上下文与栈

### 4.1 怎么判断一个函数可能被中断上下文调用

**静态信号**（从函数体 + 调用者 + 表里找）：

| 信号 | 说明 |
|---|---|
| `mrs`/`msr` CPSR/SPSR | 保存/恢复中断状态，常见于 ISR 或临界区 |
| `cpsid`/`cpsie` | ARMv7-A 上也是合法指令；但 2 字节模式在数据里很常见，不能只凭它判定 ISR（`reports/lut-audit-2026-12-09.md:109` 的警告方向是对的） |
| `svc` | 系统调用；可能从任务进内核，但不等于 ISR |
| 异常返回（`ldm ... ^`、`subs pc,lr,#4`、`rfe`） | 强信号：函数在异常上下文里 |
| 地址出现在向量表/handler 注册表 | 强信号：被注册成 handler |
| 调用者里有已知 ISR | 传播：callee 也可达 ISR |

**动态信号**（最可靠）：在钩子入口读 `CPSR.M[4:0]`：

| 模式 | 值 | 栈 |
|---|---|---|
| User | 0x10 | 用户栈（通常不用） |
| FIQ | 0x11 | FIQ banked SP |
| IRQ | 0x12 | IRQ banked SP |
| Supervisor | 0x13 | SVC banked SP（ThreadX 任务常用） |
| Abort | 0x17 | ABT banked SP |
| Undefined | 0x1B | UND banked SP |
| System | 0x1F | 与 User 共用，但特权 |

> **术语更正**：GX9 是 **ARMv7-A**，不是 Cortex-M；这里没有 MSP/PSP，而是**每个模式 banked SP**。原理一样：IRQ/FIQ 有独立的小栈，任务用 SVC/SYS 栈。不要把 M-profile 的 MSP/PSP 直接套过来。

### 4.2 我们手上的证据

- 对 `0x0405056C` 的 24 个宿主函数：`mrs/msr` 0、异常返回 0、`svc` 0；24 个函数起点没有一个以 32-bit 字面量出现在 program 段（没有 handler 注册迹象）——`reports/lut-audit-2026-12-09.md:106-110`。
- 本次对三个钩子站点 + 直接调用者前 0x200 B 扫描：`mrs/msr/svc/cpsid/cpsie/异常返回` **0 命中**；三个站点地址作为 32-bit 字面量（偶地址和 Thumb `|1` 奇地址都扫）在全 program+postboot1 **0 命中**（`out/hook-safety/context-scan.txt`）。
- **这是负证据**：它降低"ISR 可达"的概率，但不证明。运行时 `CPSR` 才是证据。
- 已知的正面事实：
  - OSDOFF 的 filter 注释声称 "runs on the display builder task with lock 0x13 held and IRQs off"（`osd_off.c:127-131`）——这是临界区，不是 ISR；filter 必须短、不能阻塞，代码确实做到了（注释级证据，未运行时验证）。
  - swap 漏斗在显示任务里，`hook_swap` 会调 `eglWaitClient`，这**不允许**在 ISR 里跑。
  - MUTEKEY 的 publisher 在 key 任务里；如果它在 ISR 里，`movs r0,#1; bx lr` 本身没问题，但我们的安装/恢复代码在任务里。

### 4.3 栈预算怎么估

**公式**：

```
worst_stack = trampoline_push
            + max(C hook frame)                 # -fstack-usage
            + max(firmware callee frame)        # eglWaitClient / fs_* / osd builder
            + Σ alignment_padding(8)            # 每次调用最多 8 B
            + safety_margin(25%)
```

**我们的现状**：

- `check_navv5.py:207-220` 定义了 `STACK_MAX_FN=256`、`STACK_MAX_CHAIN=512`、`STACK_MAX_RERENDER=1024` 等；`:717-741` 用 `.su` 求和检查 normal hook chain、RERENDER chain、nav/edit/page chain。**这部分做得好**。
- **但 `.su` 只覆盖我们自己的代码**：`eglWaitClient`、`fs_read/fs_write`、`osd builder/applier` 的栈不在里面。`hook_swap` 每帧调 `eglWaitClient`，release 时在 hook 里写卡日志——这两个固件调用的栈深未知。
- **没有运行时 SP 采样**：不知道 hook 进入时任务栈还剩多少，也不知道最深点在哪。
- **没有 ISR 栈检查**：如果目标函数真被 IRQ 调用，hook 会跑在 IRQ banked SP 上，那是一个通常只有几百字节到 1–2 KB 的栈；我们的 C frame + 固件调用可能直接踩爆。

**建议的运行时栈闸**（低成本）：

```c
/* 在 hook 入口读 SP/CPSR，只记录，不改变行为 */
static inline u32 get_cpsr(void) { u32 r; __asm__ volatile("mrs %0, cpsr" : "=r"(r)); return r; }
static inline u32 get_sp(void)   { u32 r; __asm__ volatile("mov %0, sp"   : "=r"(r)); return r; }

u32 hook_swap(u32 surface, u32 *idxp) {
    u32 mode = get_cpsr() & 0x1F;
    u32 sp   = get_sp();
    if (mode != 0x13 && mode != 0x1F) { st.bad_ctx++; return 0; }  /* 非任务上下文：放行 */
    if (sp < st.sp_floor) { st.sp_low++; return 0; }               /* 栈余量不足：放行 */
    ...
}
```

`sp_floor` 怎么定：从 ThreadX TCB 拿任务栈基址+大小（需要解析 TCB），或者保守地用"当前 SP 距栈顶小于 X KB 就放行"。没有 TCB 时，至少把 `sp`/`cpsr` 记进日志，下一次飞行就能看到真实值。

### 4.4 重入

- `hook_swap` 的 `st.frames++`、`st.idx`、`st.front` 都是普通全局；如果两个核同时进 hook，数据竞争。
- 证据上 funnel 只有一个调用者（`0x047F4218`）、一个显示任务，所以"同一时刻只有一个核在 hook"大概率成立；但**没有运行时证明**。
- OSDOFF 的 filter 由 lock 0x13 保护（调用者持锁），所以同一时刻只有一个核；但 filter 自己不知道锁是否真的held。
- MUTEKEY 不是 hook，是入口改写；没有重入状态，但 `mute_key_install` 的 `g.installed` 不是原子的。

**LDREX/STREX 哨兵**（只检测，不阻塞）：

```c
/* 进入时：LDREX/STREX 把 in_hook 从 0 置 1；失败说明另一个核也在里面 */
/* ldrex32/strex32 用编译器内建（如 __builtin_arm_ldrex）或内联 asm；
   下面只是形状，不是可直接编译的代码。 */
u32 prev;
do { prev = ldrex32(&st.in_hook); } while (strex32(prev + 1, &st.in_hook));
if (prev != 0) st.reentry++;
...
ldrex32(&st.in_hook); strex32(prev, &st.in_hook);
```

这不会让 hook 变安全，但会把"我们其实被并发调用了"变成一个日志数字。**不要**用自旋锁在 hook 里等另一个核——如果对方在等你的锁，会死锁。

### 4.5 检查清单

- [ ] 目标函数体和所有调用者扫过 `mrs/msr/svc/异常返回`。
- [ ] 目标地址没有出现在向量表/handler 注册表/函数指针表。
- [ ] hook 入口读 `CPSR.M`，非 SVC/SYS 直接放行。
- [ ] hook 入口读 `SP`，低于阈值直接放行；日志记 `cpsr=`、`sp=`、`spmin=`。
- [ ] `.su` 预算包含 trampoline push + 所有固件被调者；未知的按最坏估计。
- [ ] 有 LDREX/STREX 重入计数（至少 `reentry=`）。
- [ ] hook 内不睡眠、不分配、不做文件 I/O；release 的日志写放在 hook 返回之后（或确认可阻塞）。
- [ ] 二次 `entry()`/热插幂等（见 §5.4）。

---

## 5. fail-closed 模式

### 5.1 安装前校验什么

**我们的阶梯（做得好的部分）**：

| 闸 | novahold | OSDOFF | MUTEKEY |
|---|---|---|---|
| 站点 4 B = 分析值 | `novahold.c:577` | `osd_off.c:189` | `mute_key.c:66` |
| 入口/续点形状 | `:578` | `:190-192`（续点） | `:70`（`pop ...,pc`） |
| 字面量/续点 | `:579` | `:202-203` | `:77-79`（caller tail） |
| 唯一调用者/调用者形状 | `:580` | 未查 caller | `:77-79` |
| 槽位/旧 stub 归属 | `:583-590` | `:193-196` | N/A |
| blob 形状/hook 字面量 | `:592-597` | `:200-203` | N/A |
| B.W 编码→解码闭环 | `:600-601` | `:206` | N/A |
| 写后回读 | `:610-616,626` | `:217-226,235` | `:44` |
| 失败自动恢复 | `:626-635` | `:235-240` | `:85-90` |

**还缺的闸**：

1. **cache helper 语义**：没有校验 `0x0432688C`/`0x043269A0` 的 CP15 操作码。建议在 install 开头读前 16 B，断言 `mcr p15,0,rX,c7,c10,1` / `c7,c5,0` / `c7,c5,6` 存在；不符 → REFUSE。
2. **对齐/cache line**：常量都是 4 对齐，但代码没有 `assert((SITE & 3)==0)`，也没有 `assert((SITE & 63) <= 60)`。加两行。
3. **写前紧邻复读（TOCTOU）**：都是先校验、再写 stub/做别的事、最后写站点；写站点前没有再次 `p_peek32`。建议在 store 前 3 条指令内再读一次，或把校验和 store 放进同一个不可分割的临界区。
4. **上一趟残留补丁**：见 §5.4。
5. **调用者形状**：OSDOFF 没有检查 `0x0406C368` 的调用形状；虽然 applier 返回 void，但如果未来有第二个调用者/不同上下文，假设就失效。至少把"唯一调用者"作为安装闸。

### 5.2 运行时怎么保证"任何异常都回到原路径"

**能做到的**：

- 每个 hook 的每个失败分支都 `return 0`（放行原路径）：`hook_swap` 在 `rec_find` 失败、`!idxp`、预算耗尽时都返回 0；`osd_vis_filter` 在 `!v`、未对齐、`out>1`、`v[1]==0`、未 armed 时返回 0。
- 不在 hook 里做文件 I/O（除了 release 的 final log）、不分配、不睡眠。
- 指针先验证再解引用（`rec_find`、`v` 对齐、`out<=1`）。

**做不到的**：

- **没有异常向量/handler**。如果 hook 内部真的 fault（野指针、misaligned、固件调用 abort），当前没有"回到原路径"的机制；PAYLOAD-RULES 11 记载 loader3 在 abort 时直接 reset 相机（S28）。这是平台限制，不是代码能轻易补的。
- **没有栈闸**：栈踩爆也不会有可恢复的异常。
- **没有超时/看门狗**：hook 内如果卡住，显示任务卡住。

**结论**：我们现在的 fail-closed 是 **"安装时 fail-closed + 运行时 fail-return"**，不是"运行时 fail-recover"。报告里不要把两者混为一谈。

### 5.3 卸载/恢复时怎么避免"半恢复"

**原则**：

1. **逆序恢复**：最后装的先恢复。我们做对了：MUTEKEY → OSDOFF → swap（`navanav.c:897-904`、`:1589-1593`）。
2. **每个站点写回后回读**：mute/osd 做了；novahold/navanav 的 `unhook()` 没做（`novahold.c:427-438`、`navanav.c:854-865`）。
3. **只恢复自己的字节**：`if (peek32(site)==our_patch)` 才写；别人改过就不碰。novahold（`novahold.c:432`）和 mute（`mute_key.c:111`）做了；**OSDOFF 没做**——`restore_site()`（`osd_off.c:94-111`）无条件写原字节，不检查当前值（G4.15）。
4. **先恢复站点，再擦 trampoline**：正常 release 路径做对了（不擦 swap stub）；但安装失败回滚在 `unhook()` 后立刻 `wipe_stub()`（`novahold.c:933/947`、`navanav.c:1576/1593`），OSDOFF 的 `disarm` 在 `restore_site()` 后立刻 `wipe_stubv()`（`osd_off.c:302`，且不在 lock 0x13 内）。两者都不满足静默前提。
5. **恢复失败要如实上报，并保留重试能力**：
   - `osd_off_disarm()` 无论 `restore_site()` 成败都置 `g.status=OSD_OK`（`:302-305`）——这是**假 OK**。
   - `mute_key_release()` 失败后置 `g.installed=0`（`:126`），后续 release 直接 no-op——**永远失去重试**。
   - `novahold` 的 `unhook()` 没有状态、没有回读——**无法知道是否半恢复**。
6. **"零残留"要按状态机证明**：见 §5.4。

### 5.4 补丁状态机（建议写进代码）

```
UNPATCHED --validate--> VALIDATED --stage_stub--> STAGED --patch_site--> PATCHED
    ^                                                                       |
    |                                                                       v
    +----------------------- RESTORED <--restore_site(readback)-- RESTORING
                                    |
                                    +--restore_failed--> ORPHAN (must be recovered next boot)
```

**不变量**：

- `PATCHED` 时，站点必须等于 `our_patch`，stub 必须等于 `our_blob`（hook 字面量除外）。
- `RESTORING` 时，先恢复站点并回读；站点回到 `ORIG` 之前，**绝不能擦 stub**。
- `ORPHAN` 是合法的持久状态：下一趟 `install()` 必须能识别并恢复它，而不是 REFUSE。
- `PATCHED`/`ORPHAN` 必须能从"站点字节 + stub 字节"重新推导出来，不能只靠 `.bss` 里的 `g.installed`（`init_mem()` 会把 `.bss` 清零）。

### 5.5 检查清单

- [ ] 站点/邻域/字面量/续点/编码闭环/回读 六件套齐全。
- [ ] 写前紧邻复读；写用单次对齐 store。
- [ ] cache helper 语义有字节级校验。
- [ ] 站点 4 B 对齐、不跨 64 B line 有断言。
- [ ] 上一趟残留补丁能识别/收养/恢复（不是 REFUSE）。
- [ ] 恢复逆序、每站回读、失败状态如实、可重试。
- [ ] 先恢复站点，静默后才擦 trampoline。
- [ ] 二次 entry/热插幂等：`init_mem()` 之后仍能靠站点字节恢复状态。
- [ ] 运行时故障有兜底（至少不主动制造 fault；知道 loader3 reset 的代价）。

---

## 6. 可观测性

### 6.1 钩子自身怎么留证据而不引入副作用

**我们做对的**：

- 计数器都在 payload 自己的 `.bss`：`frames/suppressed/skipped/eglw/idxflip/intact_n/intact_ok/repairs`（`novahold.c:145-166`）；`calls/cleared/rejected/skipped_blank`（`osd_off.c:44-55`）；`writes/verified/released`（`mute_key.c:17-25`）。
- 失败有 why 码：`WHY_*`、`OSD_WHY_*`、`MUTE_WHY_*`；日志 token 固定，卡上可 grep。
- 日志只在 install/final 两次 truncate-write（PAYLOAD-RULES 8），不在热路径。
- `probe_run` 在安装前做只读探针：present rate、A/B 差异、平面槽、9 个站点字（`novahold.c:534-561`）。

**还不够的**：

- 没有 `CPSR`/`SP`/`LR` 的入口快照；无法证明上下文/栈。
- 没有 `reentry=`；无法知道是否被并发调用。
- 没有 `recov=`/`adopt=`；无法知道上一趟残留是否被处理。
- 没有"最后一次 hook 状态"的持久化：如果相机在 hook 里冻结，卡上只有 install 那条日志，没有 final。可以考虑在 payload 的固定 RAM 地址放一个 black-box 字（seq + state + site 值），下一次开机由 loader/新 payload 读出来写进日志；但这需要固定的、不会与固件冲突的地址，属于下一阶段。

### 6.2 最小只读探针

按侵入性从低到高：

| 级别 | 做法 | 能回答 | 副作用 |
|---|---|---|---|
| T0 | 静态 xref/扇入/唯一性/邻域 | "谁调用它、入口是否可重放" | 无 |
| T1 | **效果差分**：读函数执行后会变的那个字（front index、shadow word、busy latch），在一段时间/事件前后比较 | "它现在会不会被调用/生效" | 只读（可能需 clean+invalidate） |
| T2 | 硬件断点/观察点（Cortex-A7 4 断点/2 观察点） | "到底命中几次、哪个核" | 需要 debug 异常处理；风险高 |
| T3 | 临时 4 B 自返回补丁（`movs r0,#1; bx lr`） | "调用路径是否经过" | 写代码；必须能恢复 |

**我们的 `probe_run` 是 T1**：`rec->idx` 60 次采样、A/B 64 点、平面槽、站点字。这是正确的方向。缺口：

- 对 OSDOFF 的 applier：没有 T1 探针证明"mask 变化时它真的会被调"；只静态读了 `VISSITE/VISFN`。
- 对 MUTEKEY 的 publisher：没有 T1 探针证明"按键时 busy latch 会变"；只静态读了站点/邻居/调用者。
- 建议：在 install 前加一段"事件前后读 shadow word / busy latch"的 T1 探针（只读，不写），把"它会被调"从静态推断变成观测。

### 6.3 检查清单

- [ ] 每个 hook 有进入/抑制/放行/失败计数。
- [ ] 每个失败分支有唯一 why 码，日志可 grep。
- [ ] 热路径无文件 I/O、无分配、无睡眠。
- [ ] 入口快照：`cpsr=`、`sp=`、`lr=`（至少第一次）。
- [ ] 并发/重入：`reentry=`、`bad_ctx=`、`sp_low=`。
- [ ] 恢复：`recov=`、`adopt=`、`restore_fail=`。
- [ ] 安装前有 T1 效果探针（至少对 applier/publisher 补）。
- [ ] 冻结/崩溃后能拿到"最后一次状态"（black-box 字或下一次开机转储）。

---

## 7. 现有载荷自审表

### 7.1 范围与方法

- **对象**：`port/gx9/novahold`（N）、`port/gx9/navv5` 的 OSDOFF（O）、`port/gx9/navv5` 的 MUTEKEY（M）。
- **方法**：按第 2–6 节清单逐条读代码/反汇编/构建门禁；每条给出代码位置或缺失点。
- **判定**：✅ = 做到；⚠️ = 部分/仅对一个载荷成立；❌ = 至少一个载荷没做到；— = 不适用。
- **严重度**：P0 = 可导致冻结/重启/恢复失败或把一次崩溃放大成反复重启；P1 = 正确性/可靠性缺口；P2 = 证据/保障缺口。
- **统计**：42 项；按"最差载荷"计，✅17 / ⚠️7 / ❌18；P0 6 / P1 12 / P2 7。

### 7.2 G1 钩点选择（6 项）

| # | 检查项 | novahold | OSDOFF | MUTEKEY | 严重度 | 代码位置 / 缺口 |
|---|---|---|---|---|---|---|
| G1.1 | 站点唯一性/扇入在写前量化 | ✅ | ✅ | ✅ | - | sites.h；firmware-map 2026-12-09:199（funnel 1 caller）、:302（applier 1 caller）、:572（dispatcher 28 callers） |
| G1.2 | 先考虑数据补丁，再考虑代码补丁 | ⚠️ | ⚠️ | ⚠️ | P2 | OSDOFF 最终只改 v[8] 数据，但仍需代码钩；MUTEKEY 是纯代码入口改写；novahold 需要冻结交换，数据补丁不足以阻止 submit 改索引 |
| G1.3 | 优先最小原子补丁（数据 / 16-bit B 近跳板），避免 32-bit 入口改写 | ❌ | ❌ | ❌ | P0 | Thumb-2 只有 16-bit B/NOP/BKPT/SVC 是 CMODX 原子（S10）；我们的 4 B 入口补丁都不是；±2 KB 内没有 ≥16 B 的 00/FF cave（cave-scan.txt） |
| G1.4 | 入口前 4 字节不是 guard/跳表 | ✅ | ✅ | ✅ | - | funnel=ldr+push；applier=push+sub；publisher=push+sub；无 cmp/bhs/tbb |
| G1.5 | 被替换字节是完整指令 | ✅ | ✅ | ✅ | - | 4 B 均为两条 16-bit 指令，无 32-bit 指令跨补丁边界 |
| G1.6 | PC 相对/字面量池已重定位 | ✅ | ✅ | — | - | funnel 用绝对字面量地址 0x0480A544；applier 被替换序言无 PC 相对；publisher 不重放 |

### 7.3 G2 ARMv7-A 自修改代码（12 项）

| # | 检查项 | novahold | OSDOFF | MUTEKEY | 严重度 | 代码位置 / 缺口 |
|---|---|---|---|---|---|---|
| G2.1 | 单次对齐字存储，而不是逐字节 | ❌ | ❌ | ❌ | P0 | novahold.c:623；navanav.c:1081；mute_key.c:41；osd_off.c:100/105/232 都是 4×p_poke8 |
| G2.2 | 站点 4 字节对齐且不跨 cache line 有运行时断言 | ⚠️ | ⚠️ | ⚠️ | P2 | 常量都是 4 对齐；代码没有 assert 地址对齐/64 B 行内 |
| G2.3 | 写后 clean D-cache 到 PoU | ✅ | ✅ | ✅ | - | 0x0432688C 是 DCCMVAC（c7,c10,1） |
| G2.4 | clean 与 I-invalidate 之间有 DSB | ⚠️ | ⚠️ | ⚠️ | P2 | 0x043269A0 开头有 DSB，但 dcache_clean 自身只以 DMB 结束；payload 依赖 helper 的实现，未显式验证 |
| G2.5 | 本核 I-cache invalidate | ✅ | ✅ | ✅ | - | 0x043269A0 执行 ICIALLU（c7,c5,0） |
| G2.6 | 跨核 I-cache invalidate / 停核 / 每核 ISB | ❌ | ❌ | ❌ | P0 | 0x043269A0 只有 ICIALLU，没有 ICIALLUIS；payload 无停核/ack；GX9 是四核 ThreadX SMP |
| G2.7 | BTB/分支预测器 invalidate | ✅ | ✅ | ✅ | - | 0x043269A0 执行 BPIALL（c7,c5,6） |
| G2.8 | 执行核在补丁后执行 ISB | ✅ | ✅ | ✅ | - | 0x043269A0 以 DSB+ISB 结束；只保证调用核 |
| G2.9 | 写后回读（本地核） | ✅ | ✅ | ✅ | - | novahold.c:626；navanav.c:1084；mute_key.c:44；osd_off.c:235 |
| G2.10 | 补丁时停核/等所有核离开目标代码 | ❌ | ❌ | ❌ | P0 | 三个 install 都是直接写；navanav.c:1528-1531 的注释承认另一任务可能已在 hook_swap |
| G2.11 | 恢复路径也回读 | ❌ | ✅ | ✅ | P1 | novahold.c:427-438 / navanav.c:854-865 的 unhook 写回后没有 p_peek32；osd_off.c:94-111、mute_key.c:35-47 有 |
| G2.12 | 恢复/擦除 trampoline 前保证无核还能跳进来 | ❌ | ❌ | ✅ | P0 | 正常 release 不擦（navanav.c:897-904），但失败回滚在 unhook() 后立刻 wipe_stub()（novahold.c:933/947、navanav.c:1576/1593）；osd_off.c:302 在 restore_site() 后立刻 wipe_stubv()。都没有 quiet |

### 7.4 G3 重入、上下文与栈（9 项）

| # | 检查项 | novahold | OSDOFF | MUTEKEY | 严重度 | 代码位置 / 缺口 |
|---|---|---|---|---|---|---|
| G3.1 | 静态上下文证据（mrs/msr/svc/handler） | ⚠️ | ⚠️ | ⚠️ | P2 | 只对 24 个 LUT 宿主做过（lut-audit:106-110）；本次对 6 个函数前 0x200 B 扫到 0 个 mrs/msr/svc，属负证据 |
| G3.2 | 运行时读 CPSR 模式并拒绝非任务上下文 | ❌ | ❌ | ❌ | P1 | payload 没有 mrs cpsr；无法证明 hook 进入时是 SVC/SYS 而不是 IRQ/FIQ |
| G3.3 | 区分任务栈与中断栈（ARMv7-A banked SP） | ⚠️ | ⚠️ | ⚠️ | P1 | 假设任务上下文；OSDOFF 的 filter 在 lock 0x13 + IRQ off 下跑，但没有模式检查 |
| G3.4 | 静态栈预算（单帧 + 调用链） | ✅ | ✅ | ✅ | - | check_navv5.py:207-220、717-741；novahold 的 check 同组 |
| G3.5 | 固件被调者的栈计入预算 | ❌ | ❌ | ❌ | P1 | eglWaitClient、fs_read/fs_write、osd builder/applier 的栈不在 .su 里 |
| G3.6 | 运行时 SP 余量/栈闸 | ❌ | ❌ | ❌ | P1 | 没有记录 SP，也没有低于阈值就放行的逻辑 |
| G3.7 | 重入检测（LDREX/STREX 或等价） | ❌ | ❌ | ❌ | P1 | hook_swap 的 st.frames/st.idx 是普通全局，无原子；osd filter 的 g.calls 同样 |
| G3.8 | 钩体有界、非阻塞 | ⚠️ | ✅ | ✅ | P2 | hook_swap 每帧调 eglWaitClient；release 时在 hook 内做卡写日志；filter 本身是有界纯计算 |
| G3.9 | 二次 entry/热插幂等 | ❌ | ❌ | ❌ | P1 | init_mem() 清 .bss；install 见站点已不是原字节就拒绝；mute_key.c:54 先把 installed 清零 |

### 7.5 G4 fail-closed 与恢复（15 项）

| # | 检查项 | novahold | OSDOFF | MUTEKEY | 严重度 | 代码位置 / 缺口 |
|---|---|---|---|---|---|---|
| G4.1 | 站点字节闸 | ✅ | ✅ | ✅ | - | novahold.c:577；osd_off.c:189；mute_key.c:66 |
| G4.2 | 邻域/函数边界闸 | ✅ | ✅ | ✅ | - | novahold.c:578-580；osd_off.c:190-196；mute_key.c:70-74 |
| G4.3 | 字面量/续点闸 | ✅ | ✅ | ✅ | - | novahold.c:579；osd_off.c:202-203；mute_key.c:77-79 |
| G4.4 | 新分支编码→解码闭环 | ✅ | ✅ | — | - | novahold.c:600-601；osd_off.c:206；MUTEKEY 不生成分支 |
| G4.5 | 槽位/旧 stub 归属 | ✅ | ✅ | — | - | novahold.c:583-590；osd_off.c:193-196；navanav.c:838-841 |
| G4.6 | 调用者形状闸 | ✅ | ⚠️ | ✅ | P2 | MUTEKEY 查 bl+cbz；OSDOFF 只查 applier 本体/续点，没查唯一调用者 0x0406C368 的调用形状 |
| G4.7 | 写前紧邻复读（TOCTOU） | ❌ | ❌ | ❌ | P1 | 都是先校验、再写 stub/做别的事、最后写站点；写站点前没有再次 p_peek32 |
| G4.8 | 写后回读 + 失败自动恢复 | ✅ | ✅ | ✅ | - | novahold.c:626-635；osd_off.c:235-240；mute_key.c:44-46/85-90 |
| G4.9 | 上一趟残留补丁的收养/恢复 | ❌ | ❌ | ❌ | P0 | install 见 !orig 直接 REFUSE；release 不会跑；旧 B.W 仍指向 STUB_SLOT/OSD_STUBV，而镜像已被新 payload 覆盖 |
| G4.10 | cache helper 语义在安装前校验 | ❌ | ❌ | ❌ | P2 | 没有检查 0x0432688C/0x043269A0 的 CP15 操作码；只把地址当常量 |
| G4.11 | 运行时故障兜底（fault → 回原路径） | ❌ | ❌ | ❌ | P1 | 没有异常向量/handler；hook 内 fault 由固件/loader3 处理，PAYLOAD-RULES 11 记载 loader3 abort 会 reset |
| G4.12 | 恢复顺序逆序 | ✅ | ✅ | ✅ | - | navanav.c:897-904/1589-1593：mute → osd → swap；单站点载荷同义 |
| G4.13 | 恢复失败如实上报且可重试 | ❌ | ❌ | ⚠️ | P1 | osd_off.c:302 无论 restore 成败都置 OSD_OK；mute_key.c:126 失败后 installed=0，后续 release 直接 no-op；novahold unhook 无状态 |
| G4.14 | 所有失败路径都满足“零残留” | ⚠️ | ❌ | ❌ | P1 | novahold 留 0xFF/inert stub（安全）；OSDOFF restore 失败仍可能留 B.W；MUTEKEY 失败可留补丁字 |
| G4.15 | 恢复前只写自己的字节（site==our_patch） | ✅ | ❌ | ✅ | P1 | novahold.c:432 检查 st.patched；mute_key.c:111 检查 cur==MUTE_PATCH；osd_off.c:94-111 的 restore_site 无条件写原字节，不检查当前值 |

### 7.6 统计与优先级

| 级别 | 数量 | 条目 |
|---|---:|---|
| P0 | 6 | G1.3、G2.1、G2.6、G2.10、G2.12、G4.9 |
| P1 | 12 | G2.11、G3.2、G3.3、G3.5、G3.6、G3.7、G3.9、G4.7、G4.11、G4.13、G4.14、G4.15 |
| P2 | 7 | G1.2、G2.2、G2.4、G3.1、G3.8、G4.6、G4.10 |

**按载荷**：

| 载荷 | ✅ | ⚠️ | ❌ | 备注 |
|---|---:|---:|---:|---|
| novahold | 19 | 7 | 16 | 没有 MUTE/OSD 的恢复语义；`unhook` 无回读；失败回滚会立刻擦 swap stub |
| navv5-OSDOFF | 19 | 6 | 17 | 多一个"擦 stub 前无静默"的 P0；`disarm` 假 OK；`restore_site` 无归属检查 |
| navv5-MUTEKEY | 19 | 6 | 14 | 多一个"非幂等"的 P1；4×byte store 与 study 里转述的实现不符 |

### 7.7 我们做对的部分（别只列缺口）

1. **安装前六件套**：站点/邻域/字面量/续点/编码闭环/回读，三个载荷都做了；这比大多数业余补丁强。
2. **B.W 编码→解码闭环**：`enc_bw` + `dec_bw` 在写之前证明"写下去会解回同一个目标"（`novahold.c:600-601`、`osd_off.c:206`）。
3. **槽位归属**：能识别上一趟自己的 stub，不会盲擦别人的字节（`novahold.c:406-417`、`navanav.c:825-844`）——但 OSDOFF 的站点恢复没有做同样的归属检查（G4.15）。
4. **逆序恢复**：MUTEKEY → OSDOFF → swap，四条退出路径都先恢复 mute（`navanav.c:897-904`、`:1589-1593`）。
5. **有界工作**：filter 纯计算；hook 热路径无文件 I/O；日志只在 install/final。
6. **静态栈预算**：`check_navv5.py` 按 `.su` 检查单帧和调用链，这是很多人不做的。
7. **只读探针先行**：`probe_run` 在写任何代码前测 present rate / A-B / 平面槽 / 站点字。
8. **RAM-only、无 flash 写**：断电复位；不碰 `0x70`、`0x40000000`（PAYLOAD-RULES 4/5）。

---

## 8. 最危险的一处与立刻能改的一条

### 8.1 最危险：恢复失败 + 立刻擦 stub，或崩溃后站点留在补丁态

**先看当场崩溃的路径**（比跨 boot 更短）：

```
恢复站点（unhook）
  → mem_copy 4 B + dcache_clean + icache_invalidate_all
  → 没有回读，也没有跨核 I-cache 失效
  → 调用者无条件 wipe_stub()（擦成 0xFF）
  → 若站点没恢复成功，或另一核仍持有旧 B.W
  → 下一次 swap 跳进 0xFF → 当场崩
```

**再看跨 boot 的风险链**：

```
飞行中 hook fault / watchdog reset（RAM 不清）
  → FUNNEL 仍是 B.W STUB_SLOT
  → 下次开机：loader 把新 payload 读进 0x00A13000（旧镜像被覆盖）
  → entry() → install()：peek32(FUNNEL) != FUNNEL_ORIG → REFUSE
  → unhook()/release() 永远不会跑
  → 下一次 swap：B.W → stub（stub 可能还在，也可能已被 (c0) 擦掉）
  → stub 的 hook 字面量指向旧 hook_swap 地址（现在可能是新 payload 的别的函数）
  → 跳进未知代码 → 再次 reset
```

**为什么比"当次崩"更危险**：当次崩还能断电恢复；这个链会反复。`novahold.c:401-405` 自己就写了"camera's power-off does not clear this RAM"——说明 RAM 残留是实测过的。**"断电即恢复"只在真的断电时成立；热复位/看门狗不一定。**

**证据**：

- `install()` 只接受 `FUNNEL_ORIG`（`novahold.c:577`、`navanav.c:1035`）；没有"如果是我们的补丁字"的分支。
- `unhook()` 只在 `st.patched` 时恢复（`novahold.c:432`、`navanav.c:859`）；`st.patched` 是新一次 install 才设置的，上一次崩溃后它不在。
- `mute_key_install()` 同样只接受 `MUTE_SITE_ORIG`（`mute_key.c:66-67`）；如果站点已是 `0x47702001`，返回 `MUTE_WHY_SITE`，`g.installed=0`，后续 release no-op。
- `osd_off_install()` 同样只接受 `OSD_APPLIER_ORIG`（`osd_off.c:189`）。
- 我们自己的设计文档要求幂等收养：`reports/swallow-study-2026-12-09.md:412-414`。

### 8.2 立刻能改：三态站点识别 + 收养/恢复

**伪代码（novahold/navanav）**：

```c
u32 stale = bw_word(FUNNEL, STUB_SLOT);       /* 现算，不猜 */
u32 site  = p_peek32(FUNNEL);

if (site == FUNNEL_ORIG) {
    /* normal */
} else if (site == stale) {
    /* 上一趟的补丁：先恢复，再继续 */
    p_poke32(FUNNEL, FUNNEL_ORIG);            /* 单次对齐 store */
    dcache_clean((void *)FUNNEL, 4u);
    icache_invalidate_all();
    if (p_peek32(FUNNEL) != FUNNEL_ORIG) return WHY_VERIFY;
    if (slot_is_our_stub()) wipe_stub();
    st.recov = 1u;                            /* 日志 recov=1 */
} else {
    return WHY_FUNNEL;                        /* 别人的字节 */
}
```

**MUTEKEY（更简单）**：

```c
g.orig = MUTE_SITE_ORIG;
if (p_peek32(MUTE_SITE) == MUTE_PATCH) {
    g.installed = 1u; g.verified = 1u; g.magic = MUTE_MAGIC;
    g.status = MUTE_OK;
    return MUTE_OK;                           /* 收养，release 能正常写回 */
}
if (p_peek32(MUTE_SITE) != MUTE_SITE_ORIG) return MUTE_WHY_SITE;
```

**OSDOFF**：同 novahold，`stale = enc_bw(OSD_APPLIER, OSD_STUBV)` 算出的四个字节；恢复站点后**不要立刻 `wipe_stubv()`**——留 inert，让下一次 install 的 `osd_off_slot_matches()` 回收（或确认所有核静默后再擦）。

**测试**：unicorn 里预置站点为补丁字，跑 `entry()`，断言：

1. 站点恢复为原字节；
2. `recov=1`/`mute=OK` 出现在日志；
3. 后续 `release()`/`disarm()` 正常；
4. 第二次 `entry()` 也幂等（`init_mem()` 清 `.bss` 后仍能靠站点字节判断）。

### 8.3 之后的优先级（按 ROI）

1. **G2.12 先做：恢复/回滚路径不要擦 trampoline**（删掉 `novahold.c:933/947`、`navanav.c:1576/1593` 的 `wipe_stub()` 和 `osd_off.c:302` 的 `wipe_stubv()`；`hook_swap` 在 `st.done` 时直接返回 0；下一次 install 用 `slot_is_our_stub()`/`osd_off_slot_matches()` 回收）。如果要擦，先停核/跨核失效。
2. **G2.10/G2.6 停核或锁**：先回答"GX9 上有没有可用的 stop/IPI/任务挂起 API"；如果没有，至少给 OSDOFF 用 lock 0x13 把 `install` 的站点写和 `disarm` 的恢复+擦除包起来，并把"擦 stub"改成"留 inert、下次 install 回收"。
3. **G2.1 单次 store**：所有 `for (i<4) p_poke8` 改成一次 `p_poke32`；同步改 `check_navv5.py:947` 的"ONE p_poke8"门禁为"ONE p_poke32"。注意：这是**必要不充分**，别把它当成并发安全的证明。
4. **G4.13/G4.14 恢复语义**：`osd_off_disarm` 失败不要报 OK；`mute_key_release` 失败不要清 `installed`；`unhook` 加回读和状态。
5. **G3.2/G3.6 运行时 CPSR/SP**：读一次、记一次、非任务上下文放行。
6. **G3.7 重入计数**：LDREX/STREX，只检测不阻塞。
7. **G2.2/G2.4/G4.10 保障**：对齐断言、cache helper 字节校验、显式 DSB 注释。

---

## 9. 引用来源

> 引用原文都尽量短；URL 是 2026-12-09 可访问的版本。带 `[A]` 的是架构/厂商/内核文档，`[O]` 是项目内证据，`[B]` 是社区/项目文档。

### 9.1 ARM 官方

| # | 来源 | 用途 | 关键原文/结论 |
|---|---|---|---|
| S1 | [ARM Architecture Reference Manual ARMv7-A/R, DDI0406C](https://developer.arm.com/documentation/ddi0406/latest/)（A3.5.4 "Concurrent modification and execution of instructions"） | CMODX 原子集合 | 只有少数指令在并发修改/执行下保证原子；其余 UNPREDICTABLE |
| S2 | [ARM ARM: Ordering of cache and branch predictor maintenance operations](https://support.arm.com/documentation/ddi0406/b/System-Level-Architecture/Common-Memory-System-Architecture-Features/Caches/Ordering-of-cache-and-branch-predictor-maintenance-operations) | I-cache 维护完成与 ISB | "The completion of an instruction cache maintenance operation is guaranteed to be visible to the instruction fetch only after the execution of an ISB instruction or an exception entry or return from exception." |
| S3 | [Arm Community: Caches and Self-Modifying Code — Implementing `__clear_cache`](https://developer.arm.com/community/arm-community-blogs/b/architectures-and-processors-blog/posts/caches-self-modifying-code-implementing-clear-cache) | 标准 SMC 序列 | write → `dc cvau` → `dsb` → `ic ivau` → `dsb` → `isb` |
| S4 | [Arm Community: Caches and Self-Modifying Code — Working with Threads](https://developer.arm.com/community/arm-community-blogs/b/architectures-and-processors-blog/posts/caches-self-modifying-code-working-with-threads) | 多核/ISB 不广播 | "the `isb` instruction is not broadcast to other cores"；需要控制流同步/每核 context sync |
| S5 | [Arm Community: Caches and self-modifying code](https://developer.arm.com/community/arm-community-blogs/b/architectures-and-processors-blog/posts/caches-and-self-modifying-code) | D/I 不一致 | 写代码后必须 clean D + invalidate I |
| S31 | [ARM DEN0013: TLB and cache maintenance broadcast](https://support.arm.com/documentation/den0013/0400/Multi-core-processors/TLB-and-cache-maintenance-broadcast) | Inner Shareable 广播 | 只有 Inner Shareable 操作会广播；依赖 `ACTLR.SMP` |

### 9.2 Linux 内核 / 内核文档

| # | 来源 | 用途 | 关键原文/结论 |
|---|---|---|---|
| S6 | [Livepatch — The Linux Kernel documentation](https://docs.kernel.org/livepatch/livepatch.html) | 入口重定向的约束 | "redirect the code at the very beginning of the function entry before the function parameters or the stack are in any way modified"；一致性模型；中断继承任务状态；只支持可 trace 的函数 |
| S7 | [Kernel Probes (Kprobes) — The Linux Kernel documentation](https://docs.kernel.org/trace/kprobes.html) | handler 上下文/重入/黑名单 | "Probe handlers are run with preemption disabled or interrupt disabled... should not yield the CPU... avoid calling printk()"；kprobes 不能 probe 自己（blacklist）；jump optimization 要求同一函数/可重定位/不含 call/不跨函数边界 |
| S8 | [Linux ARM `arch/arm/kernel/patch.c`](https://raw.githubusercontent.com/torvalds/linux/master/arch/arm/kernel/patch.c) | 停核打补丁 | `stop_machine_cpuslocked(patch_text_stop_machine, &patch, NULL);` 然后 `flush_icache_range()` |
| S9 | [Linux ARM `arch/arm/mm/cache-v7.S`](https://raw.githubusercontent.com/torvalds/linux/master/arch/arm/mm/cache-v7.S) | 标准范围维护 + SMP 全清 | `DCCMVAU` → `dsb ishst` → `ICIMVAU` → BPI → `dsb ishst` → `isb`；SMP 全清用 `c7,c1,0`（ICIALLUIS） |
| S10 | [LKML: Will Deacon / Jamie Lokier, "ARM: ftrace: Ensure code modifications are synchronised across all cpus" (2012-12)](https://lkml.iu.edu/hypermail/linux/kernel/1212.1/00613.html) | Thumb-2 原子集合 | "Thumb: The 16-bit encodings of the B, NOP, BKPT, and SVC instructions."；其余需停核 + cache maintenance + 执行核 ISB |
| S11 | [LKML: membarrier cleanups (ARM32 SYNC_CORE removal)](https://lore.kernel.org/all/d1f62354-5249-f258-1a31-d3e8aebc29d7@csgroup.eu/t/#u) | 执行核 context sync | 修改指令需要 cache maintenance + 在执行核上的 context synchronization event；ARM32 的 SYNC_CORE 不可良定义 |
| S12 | [Linux DMA attributes](https://docs.kernel.org/core-api/dma-attributes.html) | clean/invalidate 方向 | CPU 写→设备读要 clean；设备写→CPU 读要 invalidate |

### 9.3 Magic Lantern / CHDK / 主机 mod

| # | 来源 | 用途 | 关键原文/结论 |
|---|---|---|---|
| S13 | [Magic Lantern `src/patch.h`](https://raw.githubusercontent.com/reticulatedpines/magiclantern_simplified/dev/src/patch.h) | hook 纪律 | "hooking on instructions that do relative addressing is not fully supported; `LDR Rn, [PC, #off]` is fine (relocated)"；"regs contain R0-R12 and LR (be careful)"；设计目标：可追踪、安全校验、最小侵入、自动检查 |
| S14 | [Magic Lantern `src/patch.c`](https://raw.githubusercontent.com/reticulatedpines/magiclantern_simplified/dev/src/patch.c) | 全有或全无 + Thumb literal | `apply_patches`: "either apply all patches or none"、"undo any prior patches"；`convert_f_patch_to_patch`: 8 B hook（`ldr.w pc,[pc,#0]` + 字面量），Thumb PC +2/+4 |
| S15 | [Magic Lantern `src/patch_mmu.c`](https://raw.githubusercontent.com/reticulatedpines/magiclantern_simplified/dev/src/patch_mmu.c) | SMP/CPU1 停等 | `E_PATCH_WRONG_CPU`；CPU1 busy-wait loop + SGI；`dcache_clean_multicore`；`icache_invalidate` |
| S16 | [Magic Lantern `src/patch_cache.c`](https://raw.githubusercontent.com/reticulatedpines/magiclantern_simplified/dev/src/patch_cache.c) | 读代码要 uncached | "when patching RAM instructions, the cached value might be incorrect - get it directly from RAM; `addr = UNCACHEABLE(addr)`" |
| S17 | [CHDK `platform/g7x/sub/100c/boot.c`](http://doxygen.chdk-treff.de/HTML/S/1465.html) | 8 B 入口 hook 实例 | `ldr.w pc,[pc,#0]` + `.long CreateTask_my + 1`；注释 "Must replace 8 bytes!"；Thumb 地址 `+1`；halfword 写以处理非对齐 |
| S20 | [Luma3DS `arm9/source/patches.c`](https://raw.githubusercontent.com/LumaTeam/Luma3DS/master/arm9/source/patches.c) | 主机 mod 的序言处理 | `computeArmFrameSize()` 按 `push`/`sub sp` 计算序言大小；离线 patch 前先找已知旧值（`for(; *off32 != old...; off32++)`） |

### 9.4 iOS/Android inline hook（trampoline 重定位）

| # | 来源 | 用途 | 关键原文/结论 |
|---|---|---|---|
| S18 | [Dobby `InstructionRelocationARM.cc`](https://raw.githubusercontent.com/jmpews/Dobby/master/source/InstructionRelocation/arm/InstructionRelocationARM.cc) | ARM trampoline 重定位 | 显式处理 `ldr_literal`、`adr/adrp`、`b/bl/blx`；不能原样抄 PC 相对指令 |
| S19 | [And64InlineHook `And64InlineHook.cpp`](https://raw.githubusercontent.com/Rprop/And64InlineHook/master/And64InlineHook.cpp) | AArch64 重定位 | 重编码 `B/BL`、`CBZ/CBNZ`、`TBZ/TBNZ`、`LDR literal`；超范围分支需要 veneer |

### 9.5 项目内证据

| # | 来源 | 用途 |
|---|---|---|
| S21 | `reports/firmware-map-2026-12-09.md:199/302/572/788` | funnel 唯一调用者、applier 唯一调用者、dispatcher 28 调用者、dispatcher 入口不可替换 |
| S22 | `reports/adopt-or-avoid-2026-12-09.md:109/138` | 28 个 `bl` 调用者复核；唯一安全钩点 `0x0403F31E` |
| S23 | `reports/lut-audit-2026-12-09.md:102-110` | 共享叶基础设施；24 宿主无 `mrs/msr/svc`；GIC→ThreadX 派发 |
| S24 | `reports/to-them-2026-12-09.md:119-136`；`reports/reply6-to-them-2026-12-09.md:65-76` | guard/tbb 事故的第一版归因与正式撤回 |
| S25 | `reports/swallow-study-2026-12-09.md:126, 398-414, 440` | 对手的"一次对齐 32-bit store"；4 条退出路径/60 ms quiet/幂等收养的设计要求 |
| S26 | `reports/web-sweep-github-2026-12-08.md:324` | GX9 四核 I-cache 一致性"空白且致命"；FuchaZ 的最大未解风险 |
| S27 | `reports/keyswallow-2026-12-08.md:430` | GX9 多核；另一个核/DMA 读者的可能性 |
| S28 | `port/gx9/PAYLOAD-RULES.md` 5/9/11 | 写前校验收据、Thumb 位、loader3 abort 直接 reset |
| S29 | `out/hook-safety/disasm-cache-helpers.txt`、`disasm-sites.txt`、`context-scan.txt`、`cave-scan.txt` | 本报告的反汇编/扫描证据（可复现） |

---

## 附录 A：证据文件

`out/hook-safety/`：

| 文件 | 内容 |
|---|---|
| `disasm-cache-helpers.txt` | `0x0432688C` / `0x04326778` / `0x043269A0` / CPSR I 位 helper 的完整反汇编与注释 |
| `disasm-sites.txt` | 三个钩子站点 + 直接调用者 + `0x0405056C` 的反汇编 |
| `context-scan.txt` | 6 个函数前 0x200 B 的 `mrs/msr/svc/异常返回` 扫描（0 命中）；站点地址作为 32-bit 字面量的注册扫描（偶/奇 `|1` 都 0 命中） |
| `cave-scan.txt` | 三个站点 ±2 KB 内 4/8/16 B 的 00/FF cave 扫描（funnel/applier 无 ≥16 B；publisher 有 4 B，未验证可执行/空闲） |
| `audit.tsv` | 42 项 × 3 载荷的机器可读自审表 |
| `audit-table.md` | 上表的 Markdown 渲染（本报告 §7 使用） |
| `gen_evidence.py` | 生成上述反汇编/扫描文件的脚本（只读固件，不写相机） |

## 附录 B：复现命令

```bash
# 1) 反汇编/上下文/cave 证据（只读 out/gx9_dec/，不需要相机）
python out/hook-safety/gen_evidence.py

# 2) 自审表统计
python - <<'PY'
import csv, collections
rows = list(csv.DictReader(open('out/hook-safety/audit.tsv', encoding='utf-8'), delimiter='\t'))
print(len(rows), collections.Counter(
    'FAIL' if 'FAIL' in (r['novahold'], r['osdoff'], r['mutekey'])
    else 'PART' if 'PART' in (r['novahold'], r['osdoff'], r['mutekey'])
    else 'PASS' for r in rows))
PY

# 3) 现有门禁（不改代码，只跑）
bash verify_all.sh
```

---

## 附录 C：本报告没有做的事

- 没有修改 `port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、桌面卡包。
- 没有在真机上安装/卸载任何钩子；所有结论来自静态反汇编、现有代码和已有真机日志。
- 没有解决"GX9 上如何停核"这个平台问题；只把它标成 P0，并给出 Linux/ML 的参考形状。
- 没有把 `0x0405056C` 事故归因成单一原因；我们自己的记录已经撤回过一次，本报告保留"未定"。
