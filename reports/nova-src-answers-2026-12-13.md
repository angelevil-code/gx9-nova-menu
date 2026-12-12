# NOVA 源码逐条对照：我们踩的五个坑，上游当年怎么解的

> 生成：**2026-12-12 夜**（文件名按任务指定为 `2026-12-13`；本机 `Asia/Shanghai`）
> 数据源：**只读本机 `repo/`**（NOVA / GX80·GX85 完整源码，`repo/developer/src/`）。未联网，未参考任何外部推断。
> 纪律：**只新建本报告**；未改 `repo/` 任何文件，未改代码、`_todo.json`、`CURRENT.md`、卡包。
> 引用：全部 `文件:行号`，行号为**本轮实际读取**所得；每节开头给出该文件的 `git blob` 前缀，便于复核是否已被改动。

## 本轮读过的文件与版本指纹

| 文件 | 行数 | revision 前 12 位 | 用途 |
|---|---|---|---|
| `repo/developer/src/fw.c` | 616 | `94a95742151e` | 按键钩子、任务循环、加载入口、渲染 |
| `repo/developer/src/disp.c` | 347 | `2f33c9d83da6` | 显示所有权 / OSD 可见性 |
| `repo/developer/src/disp.h` | 80 | `0e36eec5c683` | 超时阈值 |
| `repo/developer/src/menu.c` | 1420 | `97ff7bebd300` | 菜单引擎、货架、弹簧 |
| `repo/developer/src/can.c` | 484 | `e59beece7312` | 胶卷罐几何与绘制 |
| `repo/developer/src/natmenu.h` | 125 | `6dca86c5302b` | 原生设置项契约 |
| `repo/developer/src/fwdisp.c` | 88 | `3d6ff09eac42` | 卡上 2 KiB 派发器 |
| `repo/developer/src/tramp.S` | 58 | `9957608a3903` | 键/触摸/IP 蹦床 |
| `repo/developer/src/g9_fnx.h` | 70 | `59d5e8205a85` | G9 专属 Fn 钩（差异样本） |
| `repo/developer/src/ui.c` / `ui.h` | 359 / 65 | `b487d98e6862` / `fada066a3c57` | 定点弹簧 |
| `repo/developer/src/fwid.h` | 35 | `3d0ac0787fda` | 固件识别 |

---

## 0. 一页纸

| 坑 | 他们一句话怎么做 | 能不能抄 |
|---|---|---|
| **1 按键被抢 / 单击丢** | 把固件键扫描的 `bl` 改成蹦床（`0x1651da`→`key_tramp`），**每次扫描之后**读同一份键结构体，`pressed = raw & ~prev_raw` 压进 **32 深环形队列**；菜单开着时**把 `ks[0]/ks[1]` 直接清 0**，相机一个键都收不到 | 结构全抄，**地址/位值全不能抄** |
| **2 对焦框 / OSD 叠层** | 不自己写寄存器：冻 swap 漏斗 → 拿锁 `0x13` 让固件**用它自己缓存的掩码重放**一遍（`vis_reapply_all()`），钩子只把 `v[4..6]` 清 0；**`v[0..3]/v[8..10]` 一个都不碰** | 顺序与字段边界全抄，**寄存器地址不能抄** |
| **3 菜单持有时间** | **没有 idle 计时器，无上限**。只有"任务死了"的看门狗：`++S.heartbeat > 150`（≈1.5 s）；显示死亡线 3000 ms | 全抄（含"不做自动退出"这个决定） |
| **4 开机从卡加载** | 卡上放 2 KiB 派发器，**每次挂载都被调**；`uh_run()<0` 或 `task_alive()` 就直接返回"什么都不加载"；卡插入后 **4000 ms 闸门**内不碰文件系统 | 三段式全抄，**地址/文件名/TCB 布局不能抄** |
| **5 货架 UI** | 弹簧 `210/86`（ω=2.10 Hz, ζ=0.86）拉 `sh_target<<16`，一屏 **5 支**（±2 格），**由远及近**画、每支**先影后体**，**根本没有"选中框"这一层** | 全抄（数值按我们屏宽等比缩） |

---

## 1. 坑一：按键被相机固件抢走 / 单击丢

### 1.1 他们怎么读键：寄生在固件的扫描点上，不自己轮询

```c
/* fw.c:185 */
/* ---- keys: runs inside the firmware's key task right after every scan (about 100 times per second) ---- */
extern void key_tramp(void);                                    /* fw.c:186 */
#define KEY_SITE 0x1651da                                       /* fw.c:25 */
#define KEY_SCAN 0x164f82                                       /* fw.c:27 */
```

挂法是**原地改一条 `bl`**，不是装中断、不是自己开任务：

```c
/* fw.c:245-255 */
static int install_key_hook(void)
{
    u16 *p = (u16 *)KEY_SITE;
    if ((p[0] & 0xf800) != 0xf000 || (p[1] & 0xd000) != 0xd000) return 0;      /* must be a bl */
    u32 dst = (u32)&key_tramp & ~1u, off = dst - (KEY_SITE + 4);
    u32 s = (off >> 24) & 1, i1 = (off >> 23) & 1, i2 = (off >> 22) & 1; u8 b[4];
    u16 h1 = (u16)(0xf000 | (s << 10) | ((off >> 12) & 0x3ff));
    u16 h2 = (u16)(0xd000 | (((~(i1 ^ s)) & 1) << 13) | (((~(i2 ^ s)) & 1) << 11) | ((off >> 1) & 0x7ff));
    b[0] = (u8)h1; b[1] = (u8)(h1 >> 8); b[2] = (u8)h2; b[3] = (u8)(h2 >> 8); p_code_patch(KEY_SITE, b, 4);
    return 1;
}
```

蹦床本身**极短**——先让固件自己的扫描跑完，再拿它的结果：

```asm
@ tramp.S:6-15
key_tramp:                          @ replaces "bl 0x164f82" at 0x1651da: r0 = firmware key struct
    push {r4, lr}
    mov r4, r0
    ldr r12, key_back
    blx r12                         @ the real key scan
    mov r0, r4
    bl key_after
    pop {r4, pc}
    .align 2
key_back: .word 0x164f83
```

安装前会先验原始字节，**不是我们的分支才动手**：

```c
/* fw.c:445 */
static int key_hook_site_ok(void) { return p_peek32(KEY_SITE) == 0xfed2f7ffu; }   /* bl 0x164f82, original */
```

**频率**：没有自己的节拍（`fw.c:185` 注释"约 100 次/秒"）。任务侧的 `dly_tsk(16)`/`dly_tsk(30)`（`fw.c:547`/`fw.c:550`）只是消费节奏，**不是采样节奏**。

**读的结构体**：

| 字段 | 含义 | 依据 |
|---|---|---|
| `ks[0]` | 键位掩码（`K_UP/K_DOWN/K_LEFT/K_RIGHT/K_MENU/K_DISP/K_FN1/K_FN2/K_PLAY/K_AFAE/K_HALF/K_MOVIE/K_DIAL`） | `plat.h:45-46` |
| `ks[1]` | 同一份掩码的第二副本（他们**两份一起清**） | `fw.c:213` |
| `ks+0x26`、`ks+0x2a` | 两个转盘的 `i16` 增量 | `fw.c:210-212` |
| `0x01fc88bc` | 启动早期的裸键字（只用于"按住 DISP 安全启动"） | `fw.c:473`、`fw.c:587` |

```c
/* plat.h:45-46 */
enum { K_HALF = 0x01, K_UP = 0x08, K_DOWN = 0x10, K_RIGHT = 0x20, K_LEFT = 0x40, K_FN2 = 0x80, K_PLAY = 0x100,
       K_AFAE = 0x400, K_DISP = 0x800, K_MENU = 0x1000, K_MOVIE = 0x2000, K_DIAL = 0x8000, K_FN1 = 0x80000 };
```

### 1.2 `fw.c` L197-245 扫描循环逐行

```c
197  void key_after(u32 *ks)
198  {
199      u32 raw = ks[0]; S.scans++; S.raw_keys = raw; S.keys_seen |= raw;
```
`raw` = 本扫描的键位；同时记诊断（`scans` 计数、`raw_keys` 逐次覆盖、`keys_seen` 累积，给 PC 工具看）。

```c
200      if (nova_boot.stage < NB_RUNNING || nova_boot.stage >= NB_SKIPPED) return;   /* slim: not up yet (or skipped) */
```
**启动未完成 / 被跳过时不碰键**——只读还在积累，不改写。这条让"半启动"状态绝不会吞掉用户的键。

```c
201      if (++S.heartbeat > 150) { S.open = 0; wait_release = 0; hold_scans = 0; replay_scans = 0; nova_block_flip = 0; inject_mask = 0;
202          disp_task_dead(); hud_suspend(1); return; }
```
**看门狗**：任务侧每一轮都会 `S.heartbeat = 0`（`fw.c:471`、`fw.c:494`）。150 次扫描没被清零 = 任务真的死了（150 × 10 ms ≈ **1.5 s**）→ 关菜单、清所有状态、把屏幕还给固件、让 HUD 抹掉我们的像素，然后**本次直接返回，不改 `ks`**（让相机自己接管）。

```c
203      g9_fnx_key_filter(ks, g9_fn_hold_mask); raw = ks[0];   /* G9P: map/g9-ports.md §0.1 */
```
G9 专属的按键过滤（操作锁、键脉冲、长按释放）**插在心跳检查之后、NOVA 自己处理之前**——这是他们给"移植到另一台机器"留的标准插口（`g9_fnx.h:57-64` 写明了这一行的位置）。

```c
204      u32 ck = COMBO_KEY[cfg.open_combo > 2 ? 0 : cfg.open_combo];
```
打开菜单的组合键：`COMBO_KEY[3] = { K_MENU, K_DISP, K_FN1 }`（`fw.c:195`），可配置。

```c
205      if (S.open) {                                  /* ===== 菜单开着 ===== */
206          u32 pressed = raw & ~prev_raw;
207          if (pressed) { q_push(pressed); rep_scans = 0; }
```
**边沿判定只有这一行**：上升沿 = 本次有、上次没有。按下即入队。

```c
208          else if (raw & (K_UP | K_DOWN | K_LEFT | K_RIGHT)) { if (++rep_scans > 40 && (rep_scans % 9) == 0) q_push(raw & (K_UP | K_DOWN | K_LEFT | K_RIGHT)); }
209          else rep_scans = 0;
```
**连发**：只对方向键；按住 **40 次扫描（≈400 ms）**后开始，之后**每 9 次（≈90 ms）**一次。注意这是**任务侧合成**的事件，不是重复入队电平。

```c
210          { int d = *(volatile i16 *)((u8 *)ks + 0x26) + *(volatile i16 *)((u8 *)ks + 0x2a);
211            if (d) q_push(menu_compact() ? (d > 0 ? K_RIGHT : K_LEFT) : (d > 0 ? K_DOWN : K_UP));
212            *(volatile i16 *)((u8 *)ks + 0x26) = 0; *(volatile i16 *)((u8 *)ks + 0x2a) = 0; }
```
**转盘**：两个 `i16` 增量相加，>0 当"下一项"，并**立刻清零**——转盘被当成有方向但无位置的编码器用，菜单开时相机转不动任何参数。

```c
213          prev_raw = raw; ks[0] = 0; ks[1] = 0;                           /* the camera sees no buttons while the menu is open */
```
**这就是"清位让相机读不到"**：不是屏蔽某几个键，是**整字清零、两份都清**。相机后续所有消费键的地方看到的是"没按键"。

```c
214          replay_scans = 0; hold_scans = 0; combo_fired = 0;              /* natm2: a replay still pending from before NOVA opened is stale */
```
清掉"待重放"，否则上一轮残留的重放会被注入到**下一个**固件画面（注释里记录了这是真实事故：确认掉了下一个 S9 交接屏）。

```c
216          if (bd_scans) { bd_scans--; ks[0] = bd_bits; ks[1] = bd_bits; }   /* except the ones NOVA presses itself */
```
反向能力：在清 0 之后**再注入**自己合成的短按（`bd_bits`/`bd_scans`，`fw.c:192`），用来操作"相机菜单当背景"。

```c
217          wait_release = 1; return;
218      }                                              /* ===== 菜单关闭 ===== */
219      if (wait_release) { if (raw) { prev_raw = raw; ks[0] = 0; ks[1] = 0; return; } wait_release = 0; }
```
**关菜单后的门**：还有任何键按着就继续清 0（**相机也看不到**），直到全部松开才开始新的一轮。这一条是"关掉菜单后第一下没反应"的**直接原因**，也是他们刻意的去抖。

```c
220      /* natm2: S9 hand-over to a firmware screen: the buttons are the screen's, unmodified and at once. */
224      if (s9_native_active()) { hold_scans = 0; combo_fired = 0; replay_scans = 0; if (inject_mask) { ks[0] |= inject_mask; ks[1] |= inject_mask; } prev_raw = raw; return; }
```
交接给固件画面时**一个位都不改**，只叠加自己的注入位。

```c
229      if (s9_enabled && ck != K_MENU && !s9_native_active() && (raw & ~prev_raw & K_MENU)) { int app = st_ui_app();
230          if (app == 1) { S.open = 1; q_push(0x80000000u); wait_release = 1; prev_raw = raw; ks[0] = 0; ks[1] = 0; return; } }
```
S9 样式下"录制屏按 MENU = 开我们的菜单"——**在钩子里就把这一下吃掉**，固件完全不知道有过按键。

```c
232      if (raw & ck) {
233          if (!combo_fired) { hold_scans++; ks[0] &= ~ck; ks[1] &= ~ck;
234              if (hold_scans >= HOLD_SCANS) { ... S.open = 1; q_push(...); wait_release = 1; ks[0] = 0; ks[1] = 0; } }
235          else { ks[0] &= ~ck; ks[1] &= ~ck; }
```
组合键按住期间**只清组合键那一位**（`&= ~ck`），别的键照常交给相机——这是"按住 MENU 时相机还能用其他键"。`HOLD_SCANS 55`（`fw.c:196`）≈ **0.55 s**。

```c
236      } else {
237          if (hold_scans && !combo_fired && s9_enabled && ck == K_MENU && ...) { ... }
238          if (hold_scans && !combo_fired) { replay_bits = ck; replay_scans = 8; }
239          hold_scans = 0; combo_fired = 0;
240      }
241      if (replay_scans) { replay_scans--; ks[0] |= replay_bits; ks[1] |= replay_bits; }
```
**关键补偿**：组合键按了但没按够（<0.55 s）就被松开 = 一次短按，**把这一位重放 8 次扫描（≈80 ms）给相机**。这正是"我们的单击不能丢"的解法——被我们临时扣下的那一下，必须在松开后补回去。

```c
242      if (inject_mask) { ks[0] |= inject_mask; ks[1] |= inject_mask; }      /* intervalometer and friends */
243      prev_raw = raw;
244  }
```
注入器（间隔拍摄等）最后叠加；`prev_raw` 在**所有分支改写之后**统一更新。

### 1.3 队列

```c
/* fw.c:187-189 */
#define QN 32
static volatile u32 q_keys[QN]; static volatile u32 q_head, q_tail;
static void q_push(u32 k) { if (q_head - q_tail < QN) { q_keys[q_head % QN] = k; q_head++; } }
```

```c
/* fw.c:504-510 —— 消费方（NOVA task）一次排空 */
while (q_tail != q_head) {
    u32 k = q_keys[q_tail % QN]; q_tail++;
    if (k == 0x80000000u) { menu_open(); dirty = 1; continue; }
    if (k == 0x80000001u) { menu_open_classic(); dirty = 1; continue; }
    if (k & 0x40000000u) { menu_touch(...); dirty = 1; continue; }
    menu_key(k, S.raw_keys); dirty = 1;
}
```

要点：**满则丢新**（`< QN` 才写，不覆盖、不阻塞）；`q_head/q_tail` 单调递增、取模寻址；`0x80000000/0x8000_0001` 是两条"伪键"命令；触摸事件也走同一个队列（`0x4000_0000 | x<<12 | y`）。

### 1.4 "单击丢"的三个成因（都能在代码里指出来）

1. **两次扫描之间的按下-松开看不到**——纯电平采样（`fw.c:199`），这是物理上限，固件自己也是如此。
2. **关菜单后的 `wait_release` 门**（`fw.c:217`/`fw.c:219`）：开菜单瞬间按着的键，到关菜单后仍按着 → 一直被清 0，相机也收不到。
3. **队列满丢新**（`fw.c:189`）：任务卡住 >320 ms 就开始掉键。他们**没有**为此加"溢出计数"或"补偿重放"，只靠 `dirty` 立刻重画来保证任务不被自己拖住。

### 1.5 我们能直接抄什么

- **别自己开轮询任务**：挂在固件的扫描点后面，天然后台化、天然和固件同频。
- **`pressed = raw & ~prev_raw` + 32 深环形队列**，任务侧排空——把"采样"和"处理"解耦，这是我们最缺的东西。
- **清位策略分三档**（整字清 / 只清组合键一位 / 等全松），别一把梭。
- **短按必须补回**（`replay_scans = 8`）——我们"单击丢"的最可能直接解。
- **连发 40/9 扫描**、**转盘读增量后立刻清零**。
- **看门狗 150 次扫描 ≈1.5 s**，且判死后**本次不写 `ks`**（免得抢相机的键）。

### 1.6 我们不能抄什么

| 项 | 为什么不能 |
|---|---|
| `KEY_SITE 0x1651da` / `KEY_SCAN 0x164f82` / 原始字 `0xfed2f7ff` | GX80 v1.2 的地址；GX9 必须重找站点 |
| `0x01fc88bc`（启动裸键字） | 同上，且这个地址在 v1.3 未必同 |
| `K_*` 位值（`plat.h:45-46`） | 是 GX80 键结构体的位定义；GX9 的位序要自己验 |
| `ks+0x26` / `ks+0x2a`（转盘偏移） | 结构体布局是固件的，随版本变 |
| `HOLD_SCANS 55` | 它是"扫描次数"，只在 ~100 Hz 下等于 0.55 s；我们采样率不同就得换算 |
| `g9_fnx_key_filter`（`fw.c:203`） | 那是 GX80 上加 G9 Fn 的反向补丁，不是 GX9 的既有逻辑 |

---

## 2. 坑二：对焦框 / OSD 叠层压不住

### 2.1 他们的模型：不关 OSD，而是**抢走整块屏**

`disp.h:1-28` 的注释写得很清楚（**这是全仓库最重要的一段设计说明**）：

```c
/* disp.h:16-27
 *   OWN (NOVA menu):  the swap funnel 0x964408 is frozen (returns the current index, swaps nothing): the displayed buffer
 *                     F is never a GPU target again and never leaves the scan-out; NOVA draws only into F. The
 *                     visibility applier forces planes A/B/C off and the UI plane on. Two plane-D source writers
 *                     (0x970f78, 0x97249c) are additionally pinned to F (and counted).
 *   release:          NOVA asks; the GUI task, at the next PRESENT swap of a complete firmware frame (after
 *                     eglWaitClient), lets that one swap through, copies the new front into F ...
 *   NOVA task dead:   the funnel releases on its own after DISP_DEAD_MS without heartbeat ...
 */
```

三件事叠加，缺一不可：

1. **冻 swap 漏斗** `0x964408`（`disp.c:11-14`）→ 屏上那块 buffer 永不再成为 GPU 目标。
2. **劫 visibility applier** `0x2b583c` 的 `bl 0x1b83a2`（`disp.c:15-17, 319`）→ 平面 A/B/C 关、UI 平面保开。
3. **钉死 plane-D 源地址写入** `0x970f78` / `0x97249c`（`disp.c:18-22, 232-241`）→ 任何重算都只许指向 `F`。

### 2.2 `vis_reapply_all()`：让固件用它**自己缓存的掩码**重放

```c
/* disp.c:126-135 */
/* re-apply the firmware's own cached visibility (lock 0x13 as 0x2b592a does); our applier hook decides what reaches hw */
static void vis_reapply(int out)
{
    u32 ctx = 0;
    ((void (*)(u32, u32 *))LOCK13_ACQ)(0x13, &ctx);
    ((void (*)(u32, u32, u32))VIS_REAPPLY)((u32)out, 0, 1);
    ((void (*)(u32, u32 *))LOCK13_REL)(0x13, &ctx);
    DS.vis_reapplies++;
}
static void vis_reapply_all(void) { vis_reapply(0); if (tv_on()) vis_reapply(1); }
```

```c
/* disp.c:23-26 */
#define LOCK13_ACQ  0x2b5781u      /* spinlock 0x13 (IRQs off) taken around every visibility change */
#define LOCK13_REL  0x2b5b21u
#define VIS_REAPPLY 0x2b57bbu      /* 0x2b57ba(out, x, 1): re-apply the firmware's cached combined mask [0x1d761d8+out] */
#define VIS_DMODE   0x01d761dcu    /* u32 per output: UI-plane mode the applier puts into the enable record when bit 3 is set */
```

**这是全篇最值得学的技巧**：他们**不构造 enable 记录**，而是调固件自己的重放函数；钩子挂在重放**经过**的那个 applier 上，在中间改一下要发出去的记录。等于"借固件的手按固件的规矩改"。

### 2.3 哪些字段碰、哪些绝对不碰

```c
/* disp.c:212-230 */
/* v = record built by 0x2b57ba: [0] out, [1] master (bit 7), [2] PIC1, [3] PIC2, [4] A, [5] B, [6] C, [7] UI-plane mode
 * (bit 3), [8] UI plane on output 1 (alternate), [9], [10]. */
u32 disp_vis_hook(u32 *v)
{
    DS.vis_applies++;
    if ((policy_active() || state == DISP_RELEASING) && v[0] <= 1) {
        DS.vis_owned++;
        if (v[1]) {                                                       /* output on: only the UI plane (and the picture) */
            u32 ch = v[4] | v[5] | v[6];
            v[4] = 0; v[5] = 0; v[6] = 0;
            if (v[0] == 0 && !v[7] && !v[8]) { u32 m = p_peek32(VIS_DMODE); if (m) { v[7] = m; ch = 1; } }
            if (ch) DS.vis_masked++;
            if (v[4] | v[5] | v[6]) viol(&DS.v_layer);
            if (v[0] == 0 && !v[7] && !v[8]) viol(&DS.v_layer);           /* UI plane would stay off (mode unknown) */
        }
    }
    return ((u32 (*)(u32 *))VIS_APPLY)(v);
}
```

| 字段 | 他们做不做 | 行号 |
|---|---|---|
| `v[0]` 输出号 | **只读**（`v[0] <= 1` 当过滤条件） | `disp.c:218` |
| `v[1]` 主开关 bit7 | **只读**（`if (v[1])`） | `disp.c:220` |
| `v[2]`/`v[3]` PIC1/PIC2 | **完全不碰** | — |
| `v[4..6]` 平面 A/B/C | **写 0**（唯一写入的三个字段） | `disp.c:221-222` |
| `v[7]` UI 平面模式 | **只在 `v[7]==0 && v[8]==0` 时补**，值取自 `VIS_DMODE`（**读**） | `disp.c:223` |
| `v[8]` UI plane on output 1 | **只读，永不写** | `disp.c:223` |
| `v[9]`/`v[10]` | **完全没有出现** | — |
| `VIS_DMODE`（`0x01d761dc`） | **只 `p_peek32` 读，全文无写** | `disp.c:223` |

并且**自带违规记账**：只要 `v[4]|v[5]|v[6]` 还没清干净，或"UI 平面会处于关闭且模式未知"，就 `viol()`（`disp.c:225-226`）。`disp.h:45-50` 把 `violations` 标成"**MUST STAY 0**"——他们把这个不变量当验收条件。

### 2.4 有没有"打开菜单前先 commit 一次"的固定顺序？——有，就是 `disp_own()`

开菜单（NOVA 任务侧）：

```c
/* fw.c:524-529 */
if (menu_is_open() && !was_open) {
    nova_diag.opens++; diag(EV_OPEN, 0);
    ovl_menu(1); can_lease(1);                                  /* label slots 1..4 from pool 3 while open */
    if (ovl_init()) { if (disp_own()) diag(EV_HOLD_ON, 0); }
    hash_valid = 0; dirty = 1;
}
```

`disp_own()` 内部是**严格串行的 8 步**，第 8 步就是"commit"：

```c
/* disp.c:251-273（节选，注释是原文） */
int disp_own(void)
{
    if (!installed) return 0;
    hb = p_ticks(); dead = 0;
    if (state == DISP_OWN) { if (rel_req) { rel_req = DISP_REL_NONE; DMB(); wait_gui(); DS.cancels++; } if (state == DISP_OWN) return 1; }
    if (state == DISP_RELEASING) { wait_gui(); }
    if (state != DISP_STOCK) return 0;
    state = DISP_FREEZING; DMB();                                         /* 1 从此刻起没有 swap 会开始 */
    wait_gui();                                                           /* 2 ... and none is running (Dekker) */
    if (gui_in) { state = DISP_STOCK; DMB(); DS.open_aborts++; return 0; }
    u32 f = lcd_front();                                                  /* 3 锁存当前在屏 buffer */
    if (!f) { state = DISP_STOCK; DMB(); DS.open_aborts++; return 0; }
    u32 sh = p_peek32(SHADOW_D) & ~0x10000000u;
    if (sh != f) DS.open_mismatch++;                                      /* 4 shadow 校验（不一致也继续，记账） */
    F = f; DS.front = f; hud_buffer_lost(f);
    state = DISP_OWN; DMB();                                              /* 5 正式拥有 */
    vis_reapply_all();                                                    /* 6 planes A/B/C off, UI plane on, before NOVA draws */
    DS.owns++;
    return 1;
}
```

**顺序要点**：`FREZZING → 等 GUI 任务离开漏斗 → 锁存 front → 置 OWN → 同步 `vis_reapply_all()` → 才允许画`。
`render()` 在 `fw.c:542-544` 才第一次跑，所以"第一次绘制之前 OSD 已经压掉"是**结构保证**，不是靠时序碰运气。

关菜单（顺序同样是固定的）：

```c
/* fw.c:530-535 */
if (!menu_is_open() && was_open) {
    nova_diag.closes++; diag(EV_CLOSE, 0); was_open = 0;
    int ho = s9_native_active();
    disp_release(ho ? DISP_REL_HANDOVER : DISP_REL_CLOSE, app);
    if (!ho && disp_owned()) p_ui_call(FW_REDRAW | 1, 0, 0, 0, 0);   /* 让固件整屏重画，它下一次 present 才是完整的 */
    ovl_menu(0); can_lease(0); hash_valid = 0; diag(EV_CLEARED, ho);
}
```

`disp_release` 只是**登记请求**（`disp.c:274-278`），真正的交接在 GUI 任务的下一次 present 里完成：

```c
/* disp.c:193-202 */
if (state == DISP_RELEASING) {
    if (disp_release_wait_ms) dly_tsk(disp_release_wait_ms);              /* 34 ms：新地址要下一个 vsync 才锁存 */
    u32 t0 = p_ticks();
    if (nf && nf != F) { buf_copy(F, nf); hud_buffer_copied(F, nf); }     /* F 变成后缓冲，给它一份完整帧 */
    F = 0; rel_req = DISP_REL_NONE; DMB(); state = DISP_STOCK; DMB();
    vis_reapply_all();                                                    /* the firmware's own mask, exactly */
    ...
}
```

### 2.5 他们**不碰**的、我们可能碰错的东西

| 我们可能的做法 | 上游怎么做 | 依据 |
|---|---|---|
| 自己写 OSD/平面 enable 寄存器 | 调 `VIS_REAPPLY` 让固件重放它缓存的合并掩码 | `disp.c:127-134` |
| 自己读改写 `0x1d761d8` 那族缓存的掩码 | **从不写**；只在钩子里改"即将发出"的记录 | `disp.c:215-230` |
| 写 `VIS_DMODE`（`0x01d761dc`） | **只读** | `disp.c:223` |
| 清 `v[8]` 来压第二输出的 UI 平面 | **上游完全不清**（`v[8]` 只做条件） | `disp.c:223` |
| 动 `v[1]` 主开关 / `v[2]`/`v[3]` PIC | 不动 | `disp.c:220-222` |
| 等看门狗再压叠层 | 在 `disp_own()` 里**同步**压完才返回 | `disp.c:270` |
| 每次整屏 720×480 重绘 | **按 48 行带**画，每带算 hash，没变就不写 | `fw.c:369-392`、`fw.c:24` |
| 交接时自己造一帧 | 让固件整屏重画（`FW_REDRAW`），把**它**的完整帧拷进 `F` | `fw.c:534`、`disp.c:198` |

> **交叉核对提醒**：同目录另一份报告（`reports/research-ui2-2026-12-13.md` §0 第 2 行）提出"必须清 `v[8]=0` 并常驻"。**那不是上游的做法**——`disp.c:215-230` 里 `v[8]` 从未被写。如果我们要清 `v[8]`，那是**我们自己新增的行为**，必须单独验证，不能记在"照抄上游"账上。

### 2.6 另一个可抄的结构：48 行带 + band hash

```c
/* fw.c:369-392（节选） */
static void render(void)
{
    u32 front = disp_front(), ...
    if (!front && disp_installed()) return;                              /* not owned: draw nothing */
    ovl_band_claim();
    if (!front || front != hash_front) hash_valid = 0;
    for (int y0 = 0, i = 0; y0 < SCR_H; y0 += BAND_H, i++) {
        g_band(band, y0, BAND_H);
        menu_draw();
        u32 hs = front ? g_band_hash() : 0;
        if (front && hash_valid && band_hash[i] == hs) continue;          /* 这一带没变：一个字节都不写 */
        if (front) { disp_alive(); if (disp_front() != front) { hash_valid = 0; return; } }   /* 被收回了：立刻停手 */
        band_hash[i] = hs; sent++;
        if (front) g_present((u32 *)front, 0, OSD_STRIDE, 0); else g_present((u32 *)OSD0, (u32 *)OSD1, OSD_STRIDE, 0);
        if (front) osd_flush(front, y0, BAND_H); else { osd_flush(OSD0, y0, BAND_H); osd_flush(OSD1, y0, BAND_H); }
    }
    hash_front = front; hash_valid = front != 0;
}
```

480 / 48 = **10 带**（`plat.h:5` `SCR_H 480`、`fw.c:24` `BAND_H 48`）。带缓冲 138 KiB（`fw.c:354`），`OSD_STRIDE 5120` 字节 = 1280 px（`fw.c:23`、`hud.c:17`）。

**这条对"OSD 压不住"有第二重意义**：只在内容变化时才写显存，屏幕不会因为我们反复重绘而闪；同时 `disp_front() != front` 时**立刻停手**（`fw.c:382`），被收走屏幕后绝不多写一个像素。

---

## 3. 坑三：菜单持有时间 / 自己退出去

### 3.1 结论：**没有 idle 计时器，没有上限**

```c
/* menu.c:785-817（完整 tick，一字未删的是首尾） */
void menu_tick(u32 now_ms)
{
    int dt = (int)(now_ms - last_tick); if (dt < 0 || dt > 60) dt = 33; last_tick = now_ms; now = now_ms;
    s9_tick(now_ms);
    if (T.accent != accent_set) { ... }
    if (!g_open) return;                                   /* ← 之后没有任何"超时关菜单"分支 */
    if (toast_pending) { menu_toast(toast_pending, 1500); toast_pending = 0; }
    int s = stk[sp].scr;
    if (s == SC_HOME || s == SC_PAGE || s == SC_LUT) list_tick(dt);
    ...
    spring_step(&sheet, ...);
    if (tc.down && !tc.drag && (tc.kind & HK_REPEAT) ...) { ... }     /* 触摸连发 */
    can_frame();
    if (s == SC_HOME) { spring_step(&home_spin, 0, dt, 90, 70); ... }
    if (s == SC_SHELF) { ... spring_step(&sh_pos, goal, dt, 210, 86); ... }
    if (s == SC_DETAIL) { spring_step(&dt_spin, 0, dt, 80, 70); can_want(dt_film); }
    lut_preview_tick(); detail_preview_tick();
}
```

`menu_tick` 里**所有 `now - xxx` 都是动画/toast 的短时窗**（1500 ms、380 ms、260 ms…），**没有一个是"菜单开太久了"**。`menu_open` 只记 `opened_at`（`menu.c:215`），而且它唯一的用途是开场光圈动画 `iris_on()`（`menu.c:773`：`now - opened_at < 380`）。

### 3.2 菜单能挂多久

**只要 NOVA 任务还活着，就能一直挂着。** 持有的三个安全网：

| 层 | 阈值 | 触发后 | 依据 |
|---|---|---|---|
| 按键任务看门狗 | `++S.heartbeat > 150` 次扫描 ≈ **1.5 s** | `S.open = 0` + 清全部按键状态 + `disp_task_dead()` + `hud_suspend(1)` | `fw.c:201-202`，频率见 `fw.c:185` |
| 显示 dead-man | `DISP_DEAD_MS 3000` 无心跳 | GUI 任务在下一个 swap 把屏幕收回 | `disp.h:54`、`disp.c:162-163` |
| 交接兜底 | `DISP_REL_TIMEOUT_MS 1500` present 不来 | 任务侧自己清像素 + 还原可见性并放手 | `disp.h:56`、`disp.c:285-294` |

心跳由任务侧**每轮**清零：

```c
/* fw.c:493-494 */
for (;;) {
    S.loops++; S.heartbeat = 0; mailbox_service(); { ... ucam_poll(); step_max(6, tu); } (void)nova_fs_ok();
```

菜单开着时任务以 62.5 Hz 跑（`fw.c:547` `dly_tsk(16)`），关着时 33 Hz（`fw.c:550` `dly_tsk(30)`）。长操作**必须自己续命**，代码里到处是显式的 `disp_alive()`：

```c
int p_fread(void *dst, u32 len) { S.heartbeat = 0; disp_alive(); ... }   /* fw.c:130 注释：long reads must not look like a dead task */
static void sleep_ms(u32 ms) { S.heartbeat = 0; disp_alive(); dly_tsk(ms ? ms : 1); }   /* fw.c:290 */
```

### 3.3 有没有"自己退出去"？——有 4 条，全是用户动作

```c
/* menu.c:571-593 顶层按键路由（节选） */
void menu_key(u32 k, u32 held)
{
    if (!g_open && s9_is_open()) { s9_key(k, held); return; }
    if (!g_open) return;
    if (k & K_HALF) { menu_close(); return; }                              /* ① 快门半按 = 立刻退出 */
    if (stk[sp].scr == SC_APP) { if ((k & K_FN2) || (app_key && !app_key(k))) pop(); return; }
    if (confirm) { ... } if (adj) { key_adjust(k); return; } if (picker) { key_picker(k); return; }
    if (compact) { key_peek(k); return; }
    if (k & K_DISP) { compact = 1; return; }                               /* DISP = 收成一行，不退出 */
    if (k & K_FN2) { pop(); return; }                                      /* ② Fn2 逐层回退 */
    switch (stk[sp].scr) { ... }
}
```

- ① **`K_HALF`（快门半按）在根屏也直接关菜单**（`menu.c:577`）——这是"任何时候半按快门都能救出来"的硬保险。
- ② `Fn2` → `pop()`；到根再按就 `menu_close()`（`menu.c:356`）。
- ③ 触摸右上 Close → `UI_CLOSE`（`menu.c:668`）。
- ④ 外部强制：`fw.c:513` `if (!S.open && menu_is_open()) menu_close();`（钩子判死交还按键时，别留一个死菜单在屏上）。

### 3.4 我们能直接抄什么

- **不做自动退出**。要退出就靠 `K_HALF`（快门半按）当"全局逃生键"+ 逐层 `Fn2`。
- **看门狗 150 次扫描（≈1.5 s）**，且判死后"清状态 + 还屏 + 本次不碰 `ks`"。
- **三档超时 3000 / 1500 / 400 ms**（`disp.h:54-57`）分开配置，别用一个大超时。
- **长操作显式续命**（每 N 行 `disp_alive()`），否则会被看门狗误判。
- **空闲也要 1 s 重画一次**：`if (dirty || menu_animating() || now - last_draw >= 1000u)`（`fw.c:542`），并且这一秒会强制作废 band hash（`fw.c:543`）。

### 3.5 不能抄

- 具体毫秒数在 **GX9 的调度/刷新率下要重测**；`150` 是"扫描次数"，不是毫秒。
- `disp_task_dead()` / `hud_suspend(1)` 是显示所有权层的接口，只在我们也实现了 ownership 时才有意义。

---

## 4. 坑四：开机从卡加载（"插卡后第一次开机不加载"）

### 4.1 他们的 loader 什么时候被调用：**每次卡挂载**

```c
/* fwdisp.c:6-16 */
 * The SD loader copies GX80LDR.BIN to 0x800000 and calls 0x800009 at every card mount (media task). The dispatcher:
 *   1. identifies the firmware (fwid.h: four program words); unknown firmware -> returns, nothing happens;
 *   2. copies a small position-independent stub + parameters to 0x90ff00 ...
 *   3. the stub reads NOVA12.BIN or NOVA13.BIN with that firmware's own file API ... to 0x800000 ... calls the payload's entry 0x800009
 * Card re-inserted while NOVA runs: the loader first copies this dispatcher over the first bytes of the running payload.
 * ... the stub then re-reads the same payload (identical bytes, as the loader itself does without a dispatcher)
 * and nova_entry sees its task alive and returns.
```

**卡上只有 2 KiB 派发器**（`fwdisp.c:3`），真正的 payload 是另一个文件：

```c
/* fwdisp.c:3-5 */
 * Card:  a:\GX80LDR.BIN  this dispatcher (< 2 KiB, GXLD header, linked at 0x800000 like every payload)
 *        a:\NOVA12.BIN   NOVA payload built for v1.2   (= out/GX80LDR_nova.BIN)
 *        a:\NOVA13.BIN   NOVA payload built for v1.3   (= out/v13/GX80LDR_nova.BIN)
```

派发器入口全文（`fwdisp.c:67-88`）：

```c
__attribute__((section(".text.entry"))) int fwdisp_entry(void *arg)
{
    int fw = fwid_detect();
    if (fw != 12 && fw != 13) return -199;                             /* unknown firmware: stay out */
    if (uh_run(fw) < 0) return 1;                  /* b20: a journalled NOVA task is alive (card re-inserted / swapped while NOVA
                                                      runs): load NOTHING */
    const u32 *fs = fw == 12 ? FWID_FS_V12 : FWID_FS_V13;              /* 该版本自己的 fs_open/read/close */
    u32 n = (u32)(fwdisp_stub_end - fwdisp_stub_start);
    volatile char *d = (volatile char *)STUB_AT; const char *s = fwdisp_stub_start;
    for (u32 i = 0; i < n; i++) d[i] = s[i];                            /* 拷 stub 到 0x90ff00（自由 RAM） */
    disp_par *p = (disp_par *)(STUB_AT + PAR_OFF);
    p->fs_open = fs[0] | 1; p->fs_read = fs[1] | 1; p->fs_close = fs[2] | 1;
    p->dst = 0x800000u; p->max = 0x100000u; p->entry = 0x800009u; p->arg = (u32)arg; p->magic = 0x444c5847u;
    const char *name = fw == 12 ? "a:\\NOVA12.BIN" : "a:\\NOVA13.BIN";
    for (int i = 0; i < 16; i++) { p->path[i] = name[i]; if (!name[i]) break; }
    cache_sync(STUB_AT, PAR_OFF + sizeof *p);
    return ((int (*)(disp_par *))(STUB_AT | 1))(p);
}
```

**返回值就是错误码**（`fwdisp.c:56-58`）：`-200` 无此文件、`-202` 太短/不是 payload、`-203` 读失败、`-199` 固件不认识。`loader` 拿到这些值，但**不重试**。

stub 里的读取循环本身有**短读=文件尾**的判定（`fwdisp.c:42-47`），并且**校验 `'GXLD'` magic + 长度 ≥64 才跳 entry**（`fwdisp.c:49-50`），否则 `mvn r0,#202` 一个字节都不执行。

### 4.2 "卡第一次挂载失败要重试"——他们用**三道闸门**代替重试

**(a) 卡插入后的静默期**

```c
/* fw.c:99-114 */
/* b20 (A.4): card out -> in with the camera on reset the camera. No NOVA file access while no card is in, nor for
 * CARD_SETTLE_MS after one was inserted (the camera remounts, the loader starts the dispatcher, which now leaves a running
 * NOVA alone); a stream NOVA had open on the old card is dropped without touching the stale handle. */
#define CARD_SETTLE_MS 4000u
...
int nova_fs_ok(void)
{
    u32 now = sys_ticks(); int rec = st_recording(), card = st_card_present();
    ...
    if (!card) { if (fs_card_was) { g_stream_open = 0; nova_card_events++; } fs_card_was = 0; return 0; }
    if (!fs_card_was) { fs_card_was = 1; fs_card_back = now ? now : 1; nova_card_events++; }
    if (fs_card_back && now - fs_card_back < CARD_SETTLE_MS) return 0;      /* 4 s 内一律不许碰文件系统 */
    return !rec && (!fs_rec_seen || now - fs_rec_seen >= FS_QUIET_MS);
}
```

**(b) 录制期间/录制后静默期**：`FS_QUIET_MS 2000u`（`fw.c:97`），理由写在 `fw.c:94-96`：录制时相机在关/救影片，NOVA 的文件调用会卡死在固件文件系统里（他们留了 dump 证据 `dumps/b4_hw/stack_e34.bin`）。

**(c) 每次挂载都"重新试一次"**：因为 loader **每次 mount 都调** `0x800009`（`fwdisp.c:6`），所以"重试"在系统层面是**免费**的：拔插卡、切模式重挂载，都会再来一次。他们**没有在派发器里写循环重试**——这是刻意的：卡没准备好时在派发器里死等会把相机的 media task 卡住。

### 4.3 "每次 mount 都重载"吗？——**会重读文件，但活着的任务绝不被覆盖**

这是第二个必须学的核心设计。payload 侧有两道锁：

```c
/* fw.c:572-577 */
static int task_alive(void)
{
    if (S.magic != MAGIC || S.task_id - 1 >= 219) return 0;
    const u32 *tcb = (const u32 *)(0x01d004b4 + (S.task_id - 1) * 0x144);
    return tcb[0] == 0x54485244 && (tcb[0xd8 / 4] == (u32)nova_task || tcb[0xd8 / 4] == (u32)nova_inert_task);
}
```

```c
/* fw.c:578-589 */
/* a word inside the loaded file: it reads 'LOAD' only right after the loader (or the PC) copied the file into RAM */
__attribute__((section(".loadmark"), used)) volatile u32 nova_loadmark = 0x44414f4cu;
...
__attribute__((section(".text.entry"))) int nova_entry(void *arg)
{
    (void)arg;
    int fresh = nova_loadmark == 0x44414f4cu; nova_loadmark = 0;
    if (task_alive()) return 1;                  /* card re-inserted: the loader copied the file again;
                                                    live .data / BSS sit outside the file image (nova.ld) */
    if ((*(volatile u32 *)0x01fc88bc) & K_DISP) return -100;   /* safe start */
    int first = fresh || S.magic != MAGIC;
```

**`nova_loadmark` 是个天才小技巧**：它是**文件映像里的一个字**（`.loadmark` 段），磁盘上恒为 `'LOAD'`（`0x44414f4c`）。只有 loader 真的把文件拷进 RAM，这个字才会是 `'LOAD'`；`nova_entry` 一进来读它并清 0。于是"这次到底是不是重新拷贝过"**不靠任何外部参数**就能判断——这也解释了为什么"插卡后第一次开机不加载"这种竞态在他们这里不会误伤：**没拷贝过就不会当 fresh，拷贝过就一定当 fresh**。

第三道锁在派发器侧（`fwdisp.c:71`），通过 `uh_run()` 的日志判断"上一轮的 NOVA 任务还活着"：

```c
if (uh_run(fw) < 0) return 1;   /* 活着 → 什么都不加载；返回 1 给 loader */
```

### 4.4 崩溃循环断路器（"开机自己进不去"的保险）

```c
/* fw.c:414-437（设计说明 + 实现） */
/*   2. crash-loop breaker: a:\NOVA.RUN says "starting" if the previous start never reached "ready" -> this start is
 *      skipped (no hook, no patch, no setting applied; "skipped" is written so the next start runs normally); */
#define READY_STABLE_MS 600
#define READY_CONFIRM_MS 10000
#define UP_SETTLE_MS     2000              /* b19: NOVA.RUN "ready" this long after the bring-up ... */
#define UP_SETTLE_MAX_MS 5000              /* ... or this long after the bring-up without a composed frame */
static const char RUN_PATH[] = "a:\\NOVA.RUN";
static int boot_marker(void)               /* 1 = the previous start did not reach "ready", 2 = the previous start was skipped */
{
    char b[16]; int n = p_file_read(RUN_PATH, b, sizeof b - 1); if (n < 7) return 0;
    if (b[0] == 's' && b[1] == 'k' && b[2] == 'i' && b[3] == 'p') return 2;
    return n >= 8 && b[0] == 's' && b[1] == 't' && b[2] == 'a' && b[3] == 'r' && b[4] == 't' && b[5] == 'i' && b[6] == 'n' && b[7] == 'g';
}
```

消费点：

```c
/* fw.c:482-489 */
int mk = first ? boot_marker() : 0;
if (mk == 1) {                                                   /* 2. the previous start never got to "ready" */
    boot_mark("skipped\n"); nova_boot.skipped = 1; nova_boot.stage = NB_SKIPPED; boot_led(NB_SKIPPED);
} else {
    if (first) boot_mark("starting\n");
    nova_bringup(first);                                        /* 3. */
    if (mk == 2) feat_note(tr("NOVA skipped the last start: the one before did not finish"), 9000);
}
```

**为什么要 `UP_SETTLE_MS`**（`fw.c:496-500` 原文）："a crash-loop can only come from the bring-up (hooks going in), and a normal power-off between RUNNING and the old 10 s READY made every second start a false skip." —— 他们承认过这个是**自己踩过的坑**：原来 10 s 才写 ready，正常关机也变成"上次没启动成功"，于是**每第二次开机都会自我跳过**。改成"bring-up 完成 + 主循环跑 2 s（或 5 s 无 HUD）就写 ready"。

### 4.5 就绪判据（什么时候才允许装钩子）

```c
/* fw.c:438-444 */
static int fw_ready(void)
{
    if (st_ui_app() != 1 || p_peek32(0x03c5b1f4) != 0x18) return 0;
    u32 sw = p_peek32(0x964408);           /* postboot1 present: the funnel's original bytes, or our b.w after a warm restart */
    return sw == 0xb5704a40u || (sw & 0xd000f800u) == 0x9000f000u;   /* b18: B.W (T4) identity bits only: J1/J2 (hw2 bits 13/11) are
                                                                              offset bits, a backward b.w (S=1, J1=J2=1) reads 0xb8xx */
}
```

三个条件：**UI app == 1（拍摄屏）**、**live-view 内存模式 == 0x18**、**postboot1 已驻留**（用钩子站点的字节判，且允许"已经是我们的分支"= 热重启）。并且要求**稳定 600 ms**：

```c
/* fw.c:476 */
if (fw_ready()) { if (!stable_since) stable_since = t ? t : 1; if (t - stable_since >= READY_STABLE_MS) break; }
else stable_since = 0;
```

安全启动（按住 DISP）在两处都查：入口处 `fw.c:587`，等待期 `fw.c:473-475`。

### 4.6 能抄 / 不能抄

**能抄（结构）**

1. **两段式**：卡上放一个极小派发器 + 另一个真 payload。派发器只做"认机器 → 还原上一轮 → 读 payload → 校验 → 跳 entry"。
2. **每次 mount 都进派发器**，让"重试"变成免费的系统行为。
3. **"活着的任务绝不被第二次加载覆盖"**：入口第一件事查任务是否还活着，活着就 `return 1`。这一条直接对着我们的"插卡后第一次开机不加载"——反过来也保护了"插卡导致重复加载"。
4. **`loadmark` 技巧**：用文件映像里的一个字判断"这次是否真的被拷贝过"，不依赖任何外部参数。
5. **卡插入后 4000 ms 静默期** + **录制中/录制后 2000 ms 静默期**。
6. **崩溃循环断路器**（`NOVA.RUN` 三态：`starting` / `ready` / `skipped`）。
7. **就绪三条件 + 600 ms 稳定**，以及"`UP_SETTLE` 别设太长"这条**他们自己踩过的教训**。

**不能抄**

| 项 | 原因 |
|---|---|
| `0x800000` / `0x800009` / `0x90ff00` / `0x910000` | GX80 的 payload 装载约定 |
| `'GXLD'` magic、`NOVA12.BIN`/`NOVA13.BIN`/`GX80LDR.BIN` 文件名 | 我们的 loader 约定不同 |
| `fwid_detect()` 的四个字（`fwid.h:20-22`） | 只区分 v1.2/v1.3；**本仓库没有 GX9 的指纹** |
| `uh_run()` 的日志布局（`unhook.h`） | 我们若要"热重启还原钩子"必须自己设计 |
| TCB 布局 `0x01d004b4` / `0x144` / `+0xd8`（`fw.c:575`） | 固件内核结构，随型号变 |
| `FWID_FS_V12/V13` 的 `fs_*` 地址（`fwid.h:34-35`） | 同上 |

---

## 5. 坑五：菜单 UI 结构（货架）

### 5.1 弹簧 210/86 到底是什么

```c
/* ui.c:22-37 */
int spring_step(spring *s, int target, int dt, int hz100, int zeta100)
{
    int w = 6434 * hz100 / 100;                             /* 2 pi hz, 1/1024 */
    long long w2 = (long long)w * w; int dmp = 2 * zeta100 * w / 100;   /* 1/2^20, 1/1024 */
    while (dt > 0) {
        int h = dt > 8 ? 8 : dt, hk = h * 65536 / 1000;      /* step in seconds, 1/65536 */
        long long a = ((w2 * (long long)(target - s->x)) >> 20) - (((long long)dmp * s->v) >> 10);
        s->v += (int)((a * hk) >> 16);
        s->x += (int)(((long long)s->v * hk) >> 16);
        dt -= 8;
    }
    int d = target - s->x;
    if (d < 100 && d > -100 && s->v < 1300 && s->v > -1300) { s->x = target; s->v = 0; return 0; }
    return 1;
}
```

- 输入：`hz100` = 频率 ×100，`zeta100` = 阻尼比 ×100。
- `210` → **ω = 2π × 2.10 ≈ 13.2 rad/s**；`86` → **ζ = 0.86**（欠阻尼，会轻微过冲然后收住）。
- 定点：`x`、`v` 都是 1/65536 单位（`ui.h:37-38`：`typedef struct { int x, v; } spring;`、`#define Q16(v) ((int)((v) * 65536))`）。
- **积分步长上限 8 ms**（`dt > 8 ? 8 : dt`）——所以 33 ms 一帧会被拆成 5 个子步，**帧率变化不会改变手感**。这是很值得抄的一点。
- **收敛判据**：距目标 <100（≈0.0015 格）且速度 <1300 就吸附归位（`ui.c:34-35`）。

**整个 UI 的弹簧参数族**（这张表可以直接当调参基线）：

| 用途 | hz100 | zeta100 | 行号 |
|---|---|---|---|
| 列表滚动 | 300 | 95 | `menu.c:172` |
| 列表选中高亮（y） | 360 | 82 | `menu.c:173` |
| 列表选中高亮（高度） | 360 | 82 | `menu.c:174` |
| 旋钮/开关 | 400 | 75 | `menu.c:796` |
| 抽屉/面板 | 300 | 95 | `menu.c:797` |
| **货架横向** | **210** | **86** | `menu.c:808` |
| 货架换组"落下" | 260 | 90 | `menu.c:810` |
| 首页自转 | 90 | 70 | `menu.c:805` |
| 详情页自转 | 80 | 70 | `menu.c:815` |
| S9 顶部条 | 900 | 100 | `s9menu.c:863` |

货架 tick 全文（`menu.c:806-814`）：

```c
if (s == SC_SHELF) {
    int goal = (sh_target << 16) + sh_nudge * Q16(18) / 100;
    if (!(tc.down && tc.drag && tc.mode == 2)) spring_step(&sh_pos, goal, dt, 210, 86);
    if (sh_nudge && ABS(sh_pos.x - goal) < Q16(5) / 100) sh_nudge = 0;
    spring_step(&sh_drop, 0, dt, 260, 90);
    if (sh_loading && now - sh_load_t0 > 1150) sh_loading = 0;
    int c = clampi((sh_pos.x + 32768) >> 16, 0, sh_n - 1);
    for (int d = 0; d <= 3 && sh_n; d++) { if (c + d < sh_n) can_want(sh_list[c + d]); if (d && c - d >= 0) can_want(sh_list[c - d]); }
}
```

要点：**目标 = 整数格 << 16**（所以永远停在格上）；**到头不循环**，改成 `sh_nudge = ±1` 让目标多偏 **18% 格**（回弹提示），回中后立刻清零（`menu.c:809`）；拖动时**不跑弹簧**（跟手）；**预取 ±3 格**（`menu.c:813`）。

拖动与甩出：

```c
/* menu.c:748 —— 拖动：150 px = 1 格，并夹在 [-1/3, (n-1)+1/3] 格 */
if (tc.mode == M_SHELF) { int p = tc.start - dx * 65536 / 150; sh_pos.x = clampi(p, -Q16(1) / 3, ((sh_n - 1) << 16) + Q16(1) / 3); sh_pos.v = 0; sh_target = clampi((sh_pos.x + 32768) >> 16, 0, sh_n - 1); }
/* menu.c:761 —— 松手：速度只保留 22% 当作"翻几格"的动量 */
case M_SHELF: { int p = sh_pos.x - v * 65536 / 150 * 22 / 100; sh_target = clampi((p + 32768) >> 16, 0, sh_n - 1); } break;
```

### 5.2 一屏几支：**5 支**

```c
/* menu.c:774-784 */
static void pose_of(int d, can_pose *p, int lift, int spread)
{
    int ad = ABS(d), n = ad > 65536 ? 65536 : ad, f = clampi(ad - 65536, 0, Q16(18) / 10), sx = d < 0 ? -1 : 1;
    p->cx8 = 360 * 256 + sx * (int)((((long long)n * 192 + (long long)f * 122) >> 8) * spread >> 8);
    p->scale = 256 - (n * 69 >> 16) - (f * 44 >> 16);
    p->light = clampi(256 - (n * 108 >> 16) - (f * 77 >> 16), 0, 256);
    p->rot = (int)(((long long)d * 5571) >> 16);
    p->floor_y = FLOOR_Y - (n * 12 >> 16) - (f * 8 >> 16) - lift;
    p->leader = 256; p->fast = ABS(sh_pos.v) > Q16(12) / 10;
    p->reflect = clampi(Q16(125) / 100 - ad, 0, 65536) * 64 >> 16;
}
```

按这个公式算出来的实际几何（脚本复算，`spread=256`、`SCR_W=720`、`RC=53` → `can_width(s)=2*53*s/256`，`can.c:55`）：

| 格距 d | 中心 x | scale | light | 宽 px | x 范围 | 是否完整可见 |
|---|---|---|---|---|---|---|
| 0 | 360 | 256 | 256 | 106.0 | 307.0–413.0 | ✅ |
| ±1 | 168 / 552 | 187 | 148 | 77.4 | 129.3–206.7 / 513.3–590.7 | ✅ |
| ±2 | 46 / 674 | 143 | 71 | 59.2 | 16.4–75.6 / 644.4–703.6 | ✅ |
| ±3 | −51 / 771 | 108 | **10** | 44.7 | −794.0–−749.2 / 749.2–794.0 | ❌ 已出屏，且几乎全黑 |

**结论：一屏 5 支**（中间 1 支 + 左右各 2 支），第 6 支起在屏外且 `light` 已衰减到 10/256（相当于看不见）。绘制窗口与排序：

```c
/* menu.c:1135-1137 */
struct { int i, d; } o[8]; int n = 0;
for (int i = 0; i < sh_n && n < 8; i++) { int d = (i << 16) - sh_pos.x; if (ABS(d) > Q16(27) / 10) continue; o[n].i = i; o[n].d = d; n++; }
for (int a = 0; a < n; a++) for (int b = a + 1; b < n; b++) if (ABS(o[b].d) > ABS(o[a].d)) { ...swap... }
```

- 参与绘制的窗口：**|d| ≤ 2.7 格**（`Q16(27)/10`），硬上限 **8 个**（`o[8]`）。
- **由远及近排序**（按 |d| 降序），所以近的罐子后画、正确压住远的。

### 5.3 键位映射

```c
/* menu.c:487-496 */
static void key_shelf(u32 k)
{
    if (!g_open) return;
    if (k & K_LEFT) shelf_step(-1);
    if (k & (K_RIGHT | K_DIAL)) shelf_step(1);
    if (k & K_UP) shelf_switch(-1);
    if (k & K_DOWN) shelf_switch(1);
    if (k & K_MENU) shelf_load();
    if (k & (K_PLAY | K_AFAE)) { if (sh_n) { dt_film = sh_list[sh_target]; push(SC_DETAIL, -1, 0); } }
}
```

| 键 | 动作 | 依据 |
|---|---|---|
| ← / → | 单步 ±1 支 | `menu.c:490-491` |
| 转盘（任一） | 同 → | `menu.c:491`，增量在 `fw.c:210-212` 合成 |
| ↑ / ↓ | 切换货架组（RECENT / LUMIX / 各品牌 / CARD …） | `menu.c:492-493`、`menu.c:316-322` |
| MENU(SET) | 装载（已装载则卸载） | `menu.c:494`、`menu.c:481-486` |
| PLAY / AF/AE | 进详情页 | `menu.c:495` |
| Fn2 | 回上一层 | `menu.c:585` |
| DISP | 收成一行（peek），**不退出** | `menu.c:584` |
| 快门半按 | **直接关菜单** | `menu.c:577` |

触摸（5 个热区，中间那支 = 装载）：

```c
/* menu.c:1195-1197 */
{ static const int zx[6] = { 0, 140, 300, 420, 580, 720 }; int top = TABS_Y + 36;
  for (int z = 0; z < 5; z++) ui_hit(zx[z], top, zx[z + 1] - zx[z], FLOOR_Y + 30 - top, HT(T_CAN, 8 + z - 2), HK_NOPRESS);
  ui_hit(0, BRAND_Y - 24, SCR_W, (touch_mode ? SCR_H - 4 : HINTS_Y - 6) - (BRAND_Y - 24), HT(T_INFO, 0), HK_NOPRESS); }
```

```c
/* menu.c:684 —— 热区编号 8+i，8 是中间那支 */
case T_CAN: if (!sh_loading) { int d = i - 8; if (!d) shelf_load(); else sh_target = clampi(sh_target + d, 0, sh_n - 1); } break;
```

底部提示行是**键盘/触摸二选一**渲染的（`menu.c:1200-1202`），提示里直接写按键名而不是画图标。

### 5.4 绘制顺序：**背景 → 静态层 → 逐个罐子（先影后体）→ 信息层 → 热区 → 提示**

```c
/* menu.c:1187-1204 */
static void draw_shelf(void)
{
    can_stage(FLOOR_Y, 150); status_slim("Film", 0);           /* ① 舞台背景（地面 + 聚光）② 顶栏 */
    if (sh_loading) { draw_loading(); return; }
    draw_static(255);                                          /* ③ 组名 / 芯片 / 底部圆点 */
    draw_canisters(0, 256, 0, 0);                              /* ④ 罐子们 */
    draw_info();                                               /* ⑤ 品牌 / 片名 / 描述 / 芯片值 */
    { static const int zx[6] = { 0, 140, 300, 420, 580, 720 }; ... ui_hit(...); }   /* ⑥ 热区 */
    ...
    if (!touch_mode) { hint h[] = { ... }; ui_hints(h, 6); }   /* ⑦ 提示行 */
}
```

```c
/* menu.c:1138-1153 —— 每支罐子内部 */
for (int k = 0; k < n; k++) {
    int f = sh_list[o[k].i], d = o[k].d, mid = ABS(d) < 32768; can_pose p;
    pose_of(d, &p, mid ? lift_mid : 0, spread);
    ...
    can_shadow(p.cx8 >> 8, p.floor_y, w * 6 / 10, 7 * p.scale / 256 + 2, 150 * p.light / 256);   /* 先影子 */
    can_draw(f, &p);                                                                              /* 再本体 */
    if (f && f == cfg.look && !sh_loading) { ... "IN CAMERA" 徽章 ... }
}
```

罐子本体自己的层序（`can.c:428-441`）：

```c
if (p->leader) { ... draw_leader(...); }        /* ① 引线（只在中心那支出现） */
if (!prepare(c, p, &g, cx0, cx1)) return;
draw_cap(&g, p->rot, p->light, cy0, cy1);      /* ② 盖子 */
draw_body(c, &g, p, cy0, cy1);                 /* ③ 罐体（纹理：标签/条码/文字） */
if (p->reflect) draw_reflection(c, p, &g, cy0, cy1);   /* ④ 倒影 */
```

阴影是**平方衰减的椭圆核**，不是模糊贴图（`can.c:442-455`）：

```c
int k = 256 - ((strength * (((256 - d2) * (256 - d2)) >> 8)) >> 8); u32 o = *p;
*p = (o & 0xff000000u) | ((((o & 0xff00ffu) * (u32)k) >> 8) & 0xff00ffu) | ((((o & 0xff00u) * (u32)k) >> 8) & 0xff00u);
```

**关于"选中框"——他们没有这一层。** 选中完全由三件事表达：① 中心那支被 `lift` 抬起（`menu.c:1140` `pose_of(d,&p, mid ? lift_mid : 0, ...)`）；② `sh_pos` 的弹簧位移；③ 底部圆点位移（`menu.c:1172-1173`）。**没有任何矩形/描边/取景框式的选中框**。这一点很重要：如果我们的货架画了选中框，那是我们自己加的，不是照搬上游。

另外，装载动画是**分阶段**的（`menu.c:1175-1186`）：静态层淡出 → 罐子抬升 + 向两侧让开（`spread` 从 256 拉到 461）→ "FILM LOADED / Loaded" 淡入，总时长约 **1150 ms**（`menu.c:811`）。

### 5.5 能抄 / 不能抄

**能抄**

1. `spring_step` 的**定点实现 + 8 ms 子步 + 收敛吸附**（`ui.c:23-37`）——这段可以原样移植，只依赖 `int`/`long long`。
2. **弹簧参数族**（`300/95` 列表、`360/82` 高亮、`210/86` 货架、`260/90` 落位）。
3. **目标恒为整数格 << 16**；**到头用 18% 回弹 nudge 而不是循环**。
4. **一屏 5 支 + 5 个等宽热区**（中间=装载，两侧=单步）。
5. **由远及近排序 + 每支先影后体 + 无选中框**。
6. **预取 ±3 格**、**150 px = 1 格**、**松手只保留 22% 动量**。
7. **按 48 行带 + band hash 只写变化**（`fw.c:369-392`）。

**不能抄**

| 项 | 原因 |
|---|---|
| `FLOOR_Y 262`、`TABS_Y 56`、`CHIPS_Y`、`BRAND_Y/NAME_Y/DESC_Y` | 720×480 布局（`menu.c:57/63`、`plat.h:4-5`）；换分辨率必须重排 |
| `RC=53 / R=50 / HB=150 / HS=12 / TILT=56`（`can.c:41-48`） | 罐子几何按 720 宽调的 |
| `zx[6]={0,140,300,420,580,720}` | 同上；若我们屏更宽要等比放大（例如 864 宽 → ×1.2 ≈ `0,168,360,504,696,864`） |
| `360*256`（屏幕中心硬编码在 `pose_of`） | 同上 |
| `can.c` 的调色板/字体/材质表（`RAMP_DEF`、`SPEC_*`） | 胶卷品牌与外观资源，和我们的片子体系无关 |
| `slots()` 内存租借（`can.c:57-72`、`fw.c:154-164`） | 依赖 GX80 的固件内存池（pool 3），GX9 不同 |

---

## 6. 照抄清单（按优先级）

### P0 — 直接决定"能不能用"

| # | 改什么 | 抄哪个具体东西 | 依据 |
|---|---|---|---|
| 1 | **按键采样改结构** | 不自己轮询：挂固件扫描点，`pressed = raw & ~prev_raw` 入 **32 深环形队列**，任务侧一帧排空；满则丢新不覆盖 | `fw.c:187-189`、`fw.c:199-207`、`fw.c:504-510`、`tramp.S:6-15` |
| 2 | **清位分三档** | 菜单开：`ks[0]=ks[1]=0`；组合键按住：只 `&= ~ck`；交接固件画面：一位不改 | `fw.c:213`、`fw.c:233-235`、`fw.c:224` |
| 3 | **短按必须补回** | 组合键没按够就松 → `replay_bits=ck; replay_scans=8`，松开后补 8 次扫描给相机 | `fw.c:238`、`fw.c:241` |
| 4 | **开菜单前的同步 commit** | `disp_own()`：**先冻 swap → 等 GUI 任务离开 → 锁存 front → 置 OWN → 同调 `vis_reapply_all()` → 才允许第一次绘制** | `disp.c:251-273`、`fw.c:524-529`（顺序） |
| 5 | **可见性只动 3 个字段** | 只写 `v[4]=v[5]=v[6]=0`；`v[0..3]/v[8..10]` 不碰；`v[7]` 只在 `==0 && v[8]==0` 时补；**不写 `VIS_DMODE`** | `disp.c:212-230`、`disp.c:223` |
| 6 | **卡加载的"活着就跳过"** | 入口第一件事 `task_alive()`，活着就 `return 1`；派发器侧 `uh_run()<0` 也直接返回 | `fw.c:572-577`、`fw.c:585`、`fwdisp.c:71-73` |
| 7 | **卡挂载后 4000 ms 静默** | `CARD_SETTLE_MS 4000u`，期间所有文件访问返回失败而不是阻塞 | `fw.c:102`、`fw.c:105-114` |

### P1 — 决定"手感对不对"

| # | 改什么 | 抄哪个具体东西 | 依据 |
|---|---|---|---|
| 8 | **菜单不设 idle 超时** | 删掉自动退出；只用 1.5 s 心跳看门狗；快门半按当全局逃生键 | `menu.c:785-817`、`fw.c:201`、`menu.c:577` |
| 9 | **三档超时分开** | 显示死亡 3000 ms / 交接兜底 1500 ms / 交接"任意 present" 400 ms | `disp.h:54-57` |
| 10 | **弹簧参数** | 货架 `210/86`、落位 `260/90`、列表 `300/95`、高亮 `360/82`、旋钮 `400/75`；子步 ≤8 ms；收敛门 `|d|<100 && |v|<1300` | `ui.c:23-37`、`menu.c:172-174/796/808/810` |
| 11 | **货架绘制顺序** | 背景 → 静态层 → 由远及近逐个（**先影后体**）→ 信息层 → 热区 → 提示；**不画选中框** | `menu.c:1187-1204`、`menu.c:1133-1154`、`can.c:428-441` |
| 12 | **货架交互数值** | 一屏 5 支 / 5 热区；150 px = 1 格；松手 22% 动量；到头 18% nudge 回弹不循环；预取 ±3 | `menu.c:1135-1136`、`menu.c:1195-1197`、`menu.c:748`、`menu.c:761`、`menu.c:807-813` |
| 13 | **长操作续命** | 大文件读、慢调用里插 `disp_alive()`（等价物），否则被看门狗误判 | `fw.c:130`、`fw.c:290`、`fw.c:397` |

### P2 — 稳健性与体验

| # | 改什么 | 抄哪个具体东西 | 依据 |
|---|---|---|---|
| 14 | **崩溃循环断路器** | 卡上放 `NOVA.RUN` 三态（starting/ready/skipped）；上次没到 ready 就本次跳过 | `fw.c:414-437`、`fw.c:482-489` |
| 15 | **ready 别设太晚** | `UP_SETTLE_MS 2000` / `UP_SETTLE_MAX_MS 5000`（他们踩过"10 s 导致每第二次开机自我跳过"） | `fw.c:423-429`、`fw.c:496-500` |
| 16 | **按带渲染 + 带 hash** | 48 行一带，`g_band_hash()` 相同就跳过；`disp_front()!=front` 立刻停手 | `fw.c:369-392`、`fw.c:24` |
| 17 | **空闲 1 s 强制重画** | `dirty || menu_animating() || now-last_draw >= 1000u`，且这一秒作废 band hash | `fw.c:542-543` |
| 18 | **就绪三条件 + 600 ms 稳定** | `UI app==1 && 0x03c5b1f4==0x18 && postboot1 驻留`，且稳定 `READY_STABLE_MS 600` | `fw.c:438-444`、`fw.c:476` |
| 19 | **转盘当编码器** | 读两个 `i16` 增量相加判方向，**立刻清零**，菜单开时相机收不到 | `fw.c:210-212` |
| 20 | **连发时序** | 方向键按住 40 次扫描（≈400 ms）后，每 9 次（≈90 ms）一发 | `fw.c:208` |
| 21 | **`loadmark` 技巧** | 用文件映像里的一个字判断"这次是否真被拷贝过"，不依赖外部参数 | `fw.c:578-579`、`fw.c:584` |

---

## 7. 没找到 / 不能下结论的

| 项 | 状态 |
|---|---|
| **"单击丢"的现场证据** | 仓库 `src/` 里没有 bug 记录或测试用例直接描述这个现象。§1.4 的三条成因是**从代码路径推出来的**（B 级），不是仓库里的既有结论。 |
| **GX9 的等价站点地址** | 本仓库只有 GX80 v1.2/v1.3 的指纹（`fwid.h:20-22`），**没有任何 GX9 的地址**。`0x1651da`/`0x164f82`/`0x964408`/`0x2b583c` 全部不可移植。 |
| **GX9 的屏幕宽度** | 仓库只有 `SCR_W 720`（`plat.h:4`）。如果我们的画布不是 720，§5 的所有像素数值都要按比例换算（公式在 `menu.c:774-784`，可直接代入）。 |
| **`repaint` 需求来源** | `FW_REDRAW 0x002bd114`（`fw.c:26`）是固件 UI 重绘请求，GX9 上是否有等价入口没验证。 |
| **未读文件** | `menu.c` 其余约 1200 行（页面/详情/LUT 浏览）、`s9menu.c`（81 KB）、`hud.c`（26 KB）、`gfx.c`（25 KB）、`feat.c`（101 KB）、`natmenu.c`（17 KB）只按需检索过，未通读。`natmenu.h` 已读全文，其"commit 由固件 UI 任务执行"的契约见 `natmenu.h:5-8`、`natmenu.h:112-117`。 |

---

## 附：这份报告与 `reports/research-ui2-2026-12-13.md` 的差异

同目录另一份报告基于 GitHub + 快照做生态调研，与本报告（只读本机 `repo/` 源码）在两点上**结论不同**，以本报告的代码证据为准：

1. **`v[8]`**：另一份建议"必须清 `v[8]=0` 并常驻"。上游 `disp.c:215-230` **从未写 `v[8]`**——只把它当条件读。若我们要清，那是新增行为，需单独验证。
2. **一屏支数**：另一份写"中心 ±2"，与我的复算一致（5 支），但它同时把 `zx` 按 864 宽等比放大；**本仓库只有 720 宽的原始值**（`menu.c:1195`），放大是我们自己的适配，不是源码事实。
