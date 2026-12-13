# navv45 — navv44 加**一行**：看门狗任务先让出，再碰卡

> 2026-12-13 · 交付目录 `port/gx9/navv45/` · 发布物 `out/GX9LDR_NAVV45.BIN`（**282 444 B**，
> sha256 `00aa087ba57d3a8346d481207c7b2d2f0b7067e9fd7d0677d64e5104015f87e9`）
> 基线：**navv44 整目录复制**；navv44 及更早**一个字节都没改**。
> 卡：桌面 `GX9卡-navv45-胶卷`（navv44 卡的全部文件，`NOVAHOLD.CFG` 是 navv44 的 710 B 原版）。
> **真机未跑**；完整报告见 [`reports/navv45-2026-12-13.md`](../../../reports/navv45-2026-12-13.md)。

## 这一版只有一行

`nova_wd_task()` 的循环体（`navanav.c:2947-2949`）：

```c
for (;;) {
    if (cfg.away) st.wd_booted = 1u;                    /* navv45: 可选的诊断，只在 AWAY 块打印 */
    dly_tsk(cfg.away ? EXIT_WD_TICK_MS_AWAY : EXIT_WD_TICK_MS);   /* 先让出 */
    if (cfg.away) nova_wd_tick();                       /* navv45: 让出之后才碰卡 */
    if (!cfg.away) nova_wd_tick();                      /* AWAY=0 原样 */
}
```

navv44 是 `if (cfg.away) nova_wd_tick();` 在 `dly_tsk()` **之前**。这一行搬位置就是全部改动：
优先级 `125`、`TA_ACT`、4 KiB 栈、`10 ms / 250 ms` 两个周期、`if (!cfg.away)` 那一条全部没动。

**为什么**（[`reports/crashhunt-2026-12-13.md`](../../../reports/crashhunt-2026-12-13.md)，A 级）：
优先级降到 125 后，`acre_tsk()` 一返回看门狗任务就抢占 `entry()`（调用点 `0xa1363c`，
`log_entry()` 在 `0xa13648`，隔 3 条指令）；它的第一条语句 `nova_wd_tick()` 立刻 `p_fopen`
`a:\NOVAHOLD.CFG` / `a:\GX9LDR.BIN`，而 `entry()` 还在**持有互斥量 `0x19`** 的卡挂载工作体里
（`lock@0x0407CF88` … `0x0407D030` … `unlock@0x0407D15A`）⇒ loader3 复位 ⇒ 写不出 `when=install`。
`dly_tsk()` 是把 CPU 交还挂载工作体的那个让出点。

## 反汇编（`test_navv45_order.py` A 组自动复算）

| | navv44 | navv45 |
|---|---|---|
| `nova_wd_task` | `0xa1a9e0` | `0xa1a9f8` |
| AWAY 分支 tick 调用 | `0xa1a9f4` `blne` ← 睡之前 | `0xa1aa24` `blne` ← 睡之后 |
| `dly_tsk` 调用 | `0xa1aa06` `blx r5` | `0xa1aa1a` `blx r5` |
| AWAY=0 分支 tick 调用 | `0xa1aa10` `bl` | `0xa1aa30` `bl` |

AWAY=0 那一支的 5 条指令两边**逐条相同**（掩掉 PC 相对位移后编码也相同：
`0108f8d4 00002800 0000d100 f800f000 0000e000`），只是循环头挪了 `0x48` 字节。

## 门禁（一条命令）

```sh
cd port/gx9/navv45 && sh check45.sh
```

| 套件 | 条数 | 量的是什么 |
|---|---|---|
| `test_navv45_order.py` | **43** | 反汇编顺序；**新断言：被调度后第一次动作必须是 `dly_tsk`，让出前 0 次 `p_fopen`、0 次持锁 tick**（同一探针在 navv44 上全红，证明断言有牙）；交付卡 `when=install` + `when=final`；只有 `navanav.c`/`navanav.o` 变了 |
| navv44 的 `test_navv43_equiv.py`（`--parent` 换成 **navv44 BIN**） | **182** | AWAY=0 与 navv44 **逐字节等价**，14 个场景（帧、日志、补丁字、414 798 条 store 审计、卡文件、I/O 计数） |
| navv44 的 `test_navv44_install.py` | **115** | 五种卡族都到 `when=install`，且之后一定写得出 `when=final` |
| navv43 原有 8 套（原样跑在 navv45 上） | **1 223** | 活性 131 / 等价 182 / 胶片页 315 / press-hold-OSD 111 / CFG 83 / 三特性合并 225 / 采样器 126 / 胶卷 SET 无 I/O 50 |
| navv44 的 `bisect_navv44.py` | **57** | navv44 自己的诊断仍然成立（navv44 没被动过） |

合计 **1 438 条：1 437 绿 / 1 条按预期红**。红的是 `test_navv43_merge.py` W 组的
"`nova_wd_task` 在 `dly_tsk` **之前**干活" —— 那正是本实验要推翻的 navv37 顺序，`check45.sh`
要求**只有它红**（`SUMMARY checks=225 fails=1` 且失败行逐字匹配），别的任何失败都判红。

## 未证

1. **真机未跑**："看门狗第一拍撞锁就是复位原因"仍是 I 级推断（证据链是 A，因果未验）。
2. `fs_open` 取的那把锁 id 是不是 `0x19` 需要真机 RAM dump（含 `0x0432814C`），仓库里没有。
3. 10 ms 是否足够挂载工作体跑完 `0x0407D030 → 0x0407D15A` 的收尾：按指令数是宽余量，但**未证**；
   求稳可以首拍睡 250 ms（本版没有这么做——单变量）。
