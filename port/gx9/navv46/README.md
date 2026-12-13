# navv46 —— navv45 加一处：AWAY 飞行的看门狗不再打开卡文件

基线：**navv45 整目录复制**。navv45 及更早**一个字节都没改**。
报告：[`reports/navv46-2026-12-13.md`](../../../reports/navv46-2026-12-13.md)。

## 为什么

navv45 的卡（`out/hwlog-2026-12-13-navv45-install-ok.log`）第一次写出 `when=install`，然后约 1 秒后
整机复位，从此再没有 `when=final`。那份日志里只有一个数字是不可能的：

> `wdruns=1` **出现在 `log_entry()` 自己写出来的日志里**。

看门狗任务是在 `log_entry()` 前 3 条指令（`navanav.c:5656` `nova_wd_start()` → `:5658` `log_entry()`）
才被 `acre_tsk()` 建出来的，而它的第一拍要 `dly_tsk(10)`（`navanav.c:2962`）之后才动。
它能在日志写进卡之前跑掉第一拍，只能是因为 **`log_entry()` 正在写卡的时候，看门狗任务在同一个
文件系统上又开了一次文件**：

```
nova_wd_tick()  ->  nova_card_present()  ->  p_fopen("a:\NOVAHOLD.CFG") + p_fclose()
                                             ^ 和 log_entry() 的 p_file_write 重叠
```

`p_fopen()/p_fclose()` 共用**一个** `static fs_file g_stream`（`plat_gx9.c:76`），**没有锁**；而载荷
自己的日志走 `p_file_write()`（局部 `fs_file`）。固件底下的 `fs_*` 层只有一套状态，于是两个任务同时
在里面 —— 和杀死 navv44 的是同一类缺陷（那里撞的是挂载工作体的锁 `0x19`，这里撞的是**载荷自己的日志写**）。

## 改了什么（4 处，只有 1 处是行为）

| # | 位置 | 改动 | 性质 |
|---|---|---|---|
| 1 | `nova_wd_tick()` 卡探测 `navanav.c:2872` | `if (st.wdnext == 0u \|\| …)` → `if (!cfg.away && (st.wdnext == 0u \|\| …))`，并 `st.cardprobe++` | **唯一的行为改动** |
| 2 | 结构体 `cardprobe` 字段 | 新计数器 | 诊断 |
| 3 | `osdsite=` 打印 | 只在 `osd_off_armed()` 时打印，否则 `0x00000000` | 诊断（零行为改动；堵掉"0xB0CEB510 是脏值"的误读） |
| 4 | AWAY 日志块 | 新增 `cardprobe=` | 诊断 |

**没动的**：`EXIT_WD_TICK_MS`(250)、`EXIT_WD_TICK_MS_AWAY`(10)、`EXIT_WD_PRIO`(125)、`AWAY_KP_PRIO`(120)、
`EXIT_WD_PROBE_MS`(2000)、`dly_tsk()` 的位置、`hook_swap()` 的键解码、LUT/OSD/film/beacon 每一行。

## 代价

AWAY 飞行失去"拔卡自动收工"这一条退出路径（剩下 Fn2 长按 / Exit NOVA / `UNINSTALL=1` 卡都还在）。
AWAY=0 飞行的卡探测原样保留 —— 那才是它自 navv22 起被真机验证过的形态。

## 构建与闸门

```sh
cd port/gx9/navv46
sh build46.sh     # -> out/navv46.sealed.bin
sh check46.sh     # 1692 条断言，1689 绿，3 条预期红（check46.sh 里点名）
```

`build46.sh` 只重编 `navanav.c` 再链接；其余 37 个 `.o` 与 navv45 逐字节相同（`test_navv46_root.py`
F 组断言）。

## 文件

| 文件 | 作用 |
|---|---|
| `navanav.c` | 唯一被改的源文件（4 处） |
| `build46.sh` | relink-only 构建（输出 `out/navv46.*`） |
| `check46.sh` | 一条命令的闸门，按报告 §8 的顺序 |
| `test_navv46_root.py` | navv46 自己的 72 条：`held_ms`/`frames=` 语义、存活（100 帧 / >2000 ms）、`osdsite`、`cardprobe`、采样≠按键、单变量审计 |
| `test_navv43_equiv.py` / `test_navv43_*.py` / `test_navv44_install.py` / `bisect_navv44.py` | 从 `navv44/` **逐字节复制**（`md5` 相同、内容未改）；放在本目录只为了让套件里的符号表解析到 navv46 自己的 `out/navanav.nm.txt` |
| `test_navv45_order.py` | navv45 的顺序实验，从 navv45 **逐字节复制** |
