# 上游 `disp.c` 机制清单 —— 我们移植时漏了什么

> 生成：2026-12-07 凌晨 · 角色：lead
> 起因：`web-survey` agent 指出 `repo/` 里的 NOVA 上游已经有完整实现；我逐函数核实后确认属实。
> **结论：我们之前是"自创简化版"，六件上游机制一件都没移植。`intact=28/29` 几乎肯定是这个缺口造成的。**

---

## 0. 为什么这件事重要

`repo/developer/src/disp.c`（19 KB）是 GX80 版 NOVA 的**显示接管完整实现**，它不是"参考设计"，
是**已经在 GX80 上跑过、并被上游工程笔记记录过对抗测试**的代码（`developer/docs/ENGINEERING-NOTES.md`）。

我们的 `port/gx9/novahold/` 只实现了它的一部分（冻结交换），剩下的六个机制全缺。
所以"固件偶尔改写我们冻结的帧"不是玄学，而是**我们知道却没搬过来的东西**。

> 诚实边界：上游 `disp.c` 是 GX80 地址；GX9 要换地址。`ENGINEERING-NOTES` 也说明当前 `disp.c`
> 设计只在模拟器验证过、真机跑通的是旧菜单。所以这份文档给的是**设计**，不是"搬过来就能用"。

---

## 1. 机制对照表（上游 vs 我们）

| # | 上游机制（`disp.c` 行号） | 它解决什么 | 我们 | 缺的后果 |
|---|---|---|---|---|
| 1 | `disp_swap_pre/post` 跳板 + `gui_in`（:50,:153,:186） | 区分"GUI 任务在漏斗内"与外部调用；释放时只在特定站点动手 | **缺**（我们只有一个 hook_swap） | 释放时机不对，可能与固件抢 |
| 2 | **`SHADOW_D` 影子校验**（:35,:171） | 每次冻结时读 LCD 块 +0x120 的**平面源地址影子**，若 ≠ 我们的 F 就计违规 | **缺** | **不知道硬件到底在扫哪块** ← 这可能就是 `28/29` |
| 3 | `disp_vis_hook` + `vis_reapply`（:127,:215） | 钩可见性 applier，在 spinlock 0x13 下**重放固件自己缓存的可见性**，并决定什么到达硬件 | **缺** | 固件重设可见性时会把我们盖掉 |
| 4 | `disp_setsrc` + `disp_src_tramp0/1`（:232） | **钉住平面源** | t147 的 `planepin` 等价实现了（重造了一遍） | — |
| 5 | **`buf_copy`**（:140） | 把可见部分从 src 拷到 dst（含 `DC_CLEAN_INV` / `dcache_clean` / `DSB`） | **缺** | 双缓冲我们只写 front，back 是固件的；释放后 F 里不是固件的帧 |
| 6 | `disp_release_wait_ms = 34`（:52） | 释放前等 **2 个刷新**（新地址在 vsync 才 latch） | **缺** | 释放瞬间可能一帧花屏 |
| 7 | 状态机 `DISP_OWN/FREEZING/RELEASING/STOCK` + `disp_release(kind, app)`（:274） | 有序交还：等 NOVA 的 app 退出、或超时、或任务死了也要保持遮蔽 | **缺**（我们只有"释放/不释放"） | 交还时机粗糙 |

---

## 2. 关键代码读法（给移植者）

### 2.1 冻结期间每次都校验影子（:171）

```c
if (state == DISP_OWN && rl && lcd) {
    u32 sh = p_peek32(SHADOW_D) & ~0x10000000u;
    if (sh != F) viol(&DS.v_shadow);
}
```

**这是只读的、每次交换都做的校验**。如果 GX9 上能定位 `SHADOW_D`，我们立刻就知道
"硬件扫的是不是我们那块" —— 比事后哈希更能定性。

### 2.2 释放路径的顺序（:186-200）

```c
if (disp_release_wait_ms) dly_tsk(disp_release_wait_ms);   /* 等 2 个刷新，等新地址 latch */
if (nf && nf != F) { buf_copy(F, nf); }                    /* 把固件的新帧拷进 F，F 变成 back */
F = 0; rel_req = NONE; state = DISP_STOCK;
```

即：**释放不是"放手"，而是把固件的新帧搬进我们的缓冲**，再交还。

### 2.3 `buf_copy` 的缓存纪律（:142-149）

```c
DC_CLEAN_INV((void *)s, words * 4);   /* GPU 写过 src：别让 CPU 拿旧行 */
... copy ...
dcache_clean(d, words * 4);
DSB();
```

> 这条与 `web-survey` 查到的 ARM 规则一致：**同一物理地址不同 cacheability 是 UNPREDICTABLE**；
> 标准序列 `clean D → DSB → invalidate I → DSB → ISB`。我们自己写内存后**从来没做过 clean**，
> 这点也值得审计（`intact=28/29` 也可能是缓存可见性问题，见 §4）。

---

## 3. 移植到 GX9 需要哪些锚点

| 上游符号 | GX80 值 | GX9 状态 |
|---|---|---|
| 交换漏斗 | `0x964408` | **有** `0x0480A442`（真机验证） |
| 可见性 applier | `0x2b583c`（调用者） | **部分**：分发器 `0x0407F9AA`、调用者 `0x0406C368`（t147 报告） |
| 平面源 setter | — | **有** `0x0405F850`（t147 报告，`planepin` 已实现） |
| `SHADOW_D`（LCD 块 +0x120） | `0x01d93640` | **缺** ← 最该先找 |
| `LOCK13_ACQ`（spinlock 0x13） | `0x2b5781` | **缺** |
| `UI_APP` / `SCR_TV` | — | **缺**（我们只处理 LCD） |
| `EGL_WAIT_CLIENT` | — | **有**（已用） |
| `OSD_STRIDE` | — | **有** 5120（真机） |

**原则：缺锚点就"该机制默认关、fail-closed"，不许猜地址。**

---

## 4. `28/29` 的三种候选成因（按可能性）

| 成因 | 特征 | 怎么证 |
|---|---|---|
| **A. 平面源被改走**（影子 ≠ F） | 硬件扫的不是我们写的块；画面整体回到固件 | 读 `SHADOW_D`（§2.1）；或探针里记 `front`/`idx` 采样值（`writer-locator` 正在做） |
| **B. 固件往 F 里画 OSD** | 损坏是**局部**的（几带、集中在 UI 区域） | 探针的 `dmg_band` / `dmg_n` 分布 |
| **C. 缓存可见性** | 损坏无规律、重画后有时仍不对 | 审计"我们写完 F 有没有 clean"；对比 `DC_CLEAN_INV` 用法 |

> 上游的处理顺序是 A（影子校验）→ B（可见性 applier + 遮蔽）→ 双缓冲搬运（`buf_copy`），
> **没有一项是"事后重画"**。我们的 REPAIR 是权宜之计，不是上游做法。

---

## 5. 给明早的施工顺序（与 `t147-integrate` 对齐）

1. 读完 `disp.c` 全文，产出"机制 → GX9 锚点 → 缺什么"表（agent 在做）
2. **先找 `SHADOW_D`**（只读校验，零风险）：找到就能立刻判定 `28/29` 是 A 还是 B
3. 移植 `buf_copy` + `disp_release_wait_ms`（这两个不需要新锚点，只用已知的 F/nf/stride）
4. 再谈 `vis_reapply` 与状态机（需要 spinlock 0x13 等锚点）
5. 每步都能**单独关掉**；卡包先飞"全关"确认无副作用

---

## 6. 出处

| 结论 | 出处 |
|---|---|
| 上游六机制 | `repo/developer/src/disp.c`（行号见 §1 表） |
| 上游工程笔记（对抗测试、帧开始第二条交换绕过旧钩子） | `repo/developer/docs/ENGINEERING-NOTES.md` |
| 同代 G9 有 RAM-only + Magic Menu 先例 | `reports/external-knowledge.md` §1（`lumix-g9-ram-unlocker`） |
| CHDK："固件会翻 buffer，两个都要刷" | `reports/external-knowledge.md` §1/§3 |
| ARM 缓存规则 | `reports/external-knowledge.md` §5 |
| 我们的缺口实测 | `out/hwlogs/20261206/L6-fullscreen-zh-NOVAHOLD.LOG`（`intact=28/29 repairs=1`） |


---

## 7. 我当晚就先做掉的一件事：clear+invalidate 纪律

`disp.c` 的 `buf_copy()` 在读 GPU 写过的内存前先 `DC_CLEAN_INV`（注释："no stale CPU lines"）。
我们的 `hash_fb_band()`（判断"我们的帧还在不在"）**只读不清**——所以 `intact=28/29` 有可能是
**读到脏缓存行的假象**，不是真写者。

已修：
- `plat_gx9.h` 新增 `plat_dcache_clean_inv()` → GX9 `0x04326778`
  （地址由 `out/gx9_port/gx9_addrmap_final.tsv` 证实：`0x00434028 → 0x04326778`，`ghidra:exact`；
  注意它和我们一直在用的 `dcache_clean = 0x0432688C` 是两个不同函数）
- `hash_fb_band()` 读之前先 invalidate
- 五份 `plat_gx9.h` 副本保持逐字节相同（检查器会比对）
- 中英文载荷重建：`GX9LDR_NOVAHOLD_ZH.BIN` **196,404 B / sha256 `7a5a43b3…`**，133+124+5 断言全过

**下一次飞行的判读**：`intact` 若变成 `n/n` → 之前的损伤是测量假象；若仍是 `28/29` → 真有写者，
按 §4 的 A/B/C 继续分。

---

## 8. 锚点补齐（2026-12-07 上午，来自上一个对话的回答 + 我的独立验证）

### 8.1 已解决的锚点

| 上游符号 | GX9 | 证据等级 |
|---|---|---|
| lock13 取锁 / 放锁 | **`0x0406C278`（\|1）/ `0x0406C6D6`（\|1）** | 对方实测（未注明方法），**我未独立验证** |
| `SCR_TV` | 候选 **`0x07F98280`**（= SCR_LCD + 0x38，与 GX80 同构） | **候选，未实测** |
| 平面源表 | **`0x05F8D890`**（输出 1 = +0x110），**每槽 0x44 B** | 对方实测 + **我的静态交叉验证**（见 §8.3） |
| 平面表源地址字 | **+0x0c**（= addr & ~0x10000000 后为物理地址） | 对方实测 |
| 平面表 stride 字 | **+0x14 = (stride+0x3F)>>6**（5120>>6 = 0x50 ✓ 与真机 `sq=0x50` 吻合） | 对方实测 + 我方真机日志 |
| `sel→槽` 映射 | 6→0、18→1、19→2、20→3；**sel=6 = 图形/UI 平面** | 对方实测 |
| `SHADOW_D` / `UI_APP` | **仍未测到** | — |

> 这直接**验证了 `port/gx9/planepin/` 的锚点**：t147 用的 `0x05F8D890 + 0x0c` 与对方实测一致。

### 8.2 CP15 操作码：我用反汇编独立确认

```
0x04326778  mcr p15,0,r4,c7,c14,1   -> DCCIMVAC  clean+invalidate  ✓（我们新加的 plat_dcache_clean_inv）
0x0432688C  mcr p15,0,r4,c7,c10,1   -> DCCMVAC   clean only         ✓（一直用的 dcache_clean）
0x043269A0  c7,c5,0 + c7,c5,6       -> ICIALLU + BPIALL             ✓（icache_invalidate_all）
```

对方用 CP15 操作码独立得出同样结论，我用 `out/gx9_dec/03_program.bin` 反汇编复核 —— **两路一致**。

### 8.3 两个平面 API 的静态证据（回答"OSD 是不是独立平面"）

```
0x0405F850 (SetGfxDisplaySource)  push.w {r4-r8,sb,sl,fp,lr}  sub sp,#0xd4  movs r1,#0x44
0x0405F50E (SetOsdDisplaySource)  push.w {r4-r8,sb,sl,fp,lr}  sub sp,#0xbc  movs r1,#0x40
```

两个函数结构几乎相同、**但清零的记录大小不同（0x44 vs 0x40）**，
而 **0x44 正好等于平面表每槽的字节数** —— 所以"图形平面"和"OSD 平面"是**两套独立的源/记录**。

**这条推翻了我们之前的一条判读假设**：屏幕记录只有一个 surface（`0x07F98198`），它描述的是 **Gfx 平面**；
OSD 的源在别处。**因此 `intact=28/29` 不是 OSD 叠加造成的**（结构上）。

剩下的可能只有两个：
1. **固件的 Gfx 渲染任务仍在往同一块缓冲重绘**（冻结只拦交换，不拦渲染）
2. **翻 buffer**（`front_moves>0`）

这也解释了为什么我们满屏的界面之上还能看到 AF 括号/水平仪 —— 那是**另一个硬件平面**，不受我们的帧影响。

### 8.4 仍未解决

- `SHADOW_D`（LCD 块 +0x120 影子）、`UI_APP`：**都没有**。前者是"硬件扫的是不是我们那块"的唯一直接读法
- 对方那个"提交枢纽 `0x047F32A0` 同时调两者"我在 postboot1 前 400 字节内**没看到**这两个目标
  （29 条 bl 里没有），可能是枢纽更长、或调用是间接的 —— **这条我未证实，暂不作为依据**
