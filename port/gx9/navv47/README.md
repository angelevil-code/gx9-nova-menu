# navv47 —— navv46 加一处：开机守卫（修真机上的复位循环）

基线：**navv46 整目录复制**。navv46 及更早**一个字节都没改**（`test_navv47_guard.py` I1–I5 断言）。
报告：[`reports/navv47-2026-12-13.md`](../../../reports/navv47-2026-12-13.md)。

## 为什么

navv45 的 2026-12-13 10:15 真机日志（`when=install verdict=HOOKED …`）之后是用户目视的
**青橙上屏 → 约 1 秒 → 黑屏 + 震动（复位）→ 每 ~2 s 重复**，后续日志文件为空。这台 GX9
**关机不清 RAM**（本项目早已量到：DISPHOLD / navv4 的注释），所以上一次飞行留下的**补丁站点**
（`0x0480A442` 交换钩子 / `0x0407F9AA` OSD applier 等）会在下一次开机、载荷重新进入之前被固件执行；
它跳进的跳板已经不在（只剩 loader 的 `0xFF` 填充或上一版镜像的 literal），于是取指失败 → 复位 →
再开机 → 同样四个字节还在 ⇒ **死循环**。

这和队友 FuchaZ 今天 02:10 的 §30 结论是**同一个机制**（`out/fuchaz-1213/PROGRESS.md:3093`：
"白屏 = 菜单开着关机后，上一趟的钩子在下一次开机、载荷重新进入之前动了显示路径"），他们的补丁
`0017` 在钩子里加了 tick 判定，我们用另一条更直接的路：**开机第一件事就把站点字节放回去**。

为什么"把 OSD 开关关掉"不够（我们 `OSDMENU=0` 照样崩）：残留**在 RAM 里，不在卡上**。
FuchaZ 的对照 `OSDOFF=0` 之所以 4/4 不白屏，是因为那样上一次根本不装 OSD 钩子 —— 即"没有残留源"，
不是"清除残留"。而我们的崩溃发生在**残留已经存在**之后。

## 改了什么（只有 1 个文件、1 个函数、2 个调用点）

| # | 位置 | 改动 | 性质 |
|---|---|---|---|
| 1 | `nova_boot_guard()`（`navanav.c`） | 新增：7 个站点的三态判定 + 恢复 + 回读 | **唯一的行为改动** |
| 2 | `entry()` | `nova_boot_guard();` 紧跟 `init_mem()`，在 `ui_init()` / `cfg_load()` / 任何动作之前 | 调用点 |
| 3 | `entry()` | `guard=2 && cfg.hook` ⇒ `REFUSE why=0x2A/0x2B`（在 UNINSTALL、闸门、install 之前） | 拒绝路径 |
| 4 | `log_emit()` / `log_uninstall()` | `guard=` `stale=` `gwhy=` `gsite=` `gsitew=` | 诊断（AWAY=0 干净卡不打印） |

**没动的**：任何 `.h`、任何其它 `.c`、任何常量、任何地址、CFG 解析、AWAY/看门狗/LUT/OSD/MUTEKEY
的既有语义。37 个 `.o` 与 navv46 **逐字节相同**（I3/I4）。

### 守卫查哪 7 个站点

| # | 站点 | 地址 | 原厂字节 | 谁写它 |
|---|---|---|---|---|
| 0 | 交换漏斗 SWAP | `0x0480A442` | `0xB5704A40` | 每次安装（总是） |
| 1 | OSD applier | `0x0407F9AA` | `0xB0CEB510` | `OSDOFF=1` / `OSDMENU=1` |
| 2 | 键记录发布口 | `0x041B4EE4` | `0xB085B530` | `MUTEKEY=1`（`movs r0,#1; bx lr`，**不是分支**） |
| 3 | 键任务 BL | `0x041B5C2C` | `0xFA90F7FF` | `MUTEKEY=2` |
| 4 | 3D-LUT apply A | `0x0403F31E` | `0xFB37F7FF` | `LUTHOOK=1`（**BL**） |
| 5 | 3D-LUT apply B | `0x0403F7B6` | `0xB8EBF7FF` | `LUTHOOK=1` |
| 6 | 相机 UI recv | `0x03F6D5B4` | `0xFC2FF2AD` | `UIHOOK=1`（**BL**） |

原厂字节全部来自各自模块已有的常量（`sites.h` / `mute_key.h` / `mute_key2.h` / `lut_hook.h` /
`ui_queue.h`），OSD 的常量不在头文件里，所以走 `osd_off_applier_orig()` 取值，**没有复制字面量**。

### 残留判定怎么做（三态，每个站点独立）

1. **等于原厂字节** → 干净，不写（`guard=0` 的不变部分）。
2. **是我们的** →
   - 等于**本镜像**该站点的精确补丁字（B.W / BL / `movs r0,#1;bx lr` 四种编码各自现算），**或**
   - 4 字节解码成 Thumb-2 `B.W`/`BL`，落点在本项目独占的两个窗口里：
     `[0x03E9F098, 0x03E9F100)`（loader 槽里我们自己的 104 B 跳板区：swap+48 / OSD+48 / MUTE2+76 /
     LUT+84）或 `[0x04758020, 0x0475802C)`（12 B 全 FF 程序填充，UI relay）。
     这两个窗口这台机器上**没有别人写过**，所以"跳进这里的分支"按构造就是我们的 —— 包括
     **navv41/43/44/45 这些旧版**留下的、编码与本版不同的残留（现场那台正是 navv45）。
   → **把 4 个原厂字节写回去 + 回读**（失败重试一次），`stale++`。
3. **别的值** → `guard=2`，**拒绝本次安装**（`REFUSE why=0x2A`），`gsite=`/`gsitew=` 记下位置和
   那个字，**一个字节都不写**。回读失败是 `why=0x2B`。

**"拒绝就一个字节都不写"是代码结构保证的，不是承诺**：守卫分两相，第一相只**分类**（`guard_class()`
里没有一次 `gx9_code_write`），只有 7 个站点全部不是别人的，第二相才动手写。所以 E1–E14 能在
整机 store 审计里量到 **0 次 CPU 写**。

**跳板永不擦**（`reports/hook-safety-2026-12-09.md` G2.12/G4.9 的 P0 规则）：守卫只写站点的 4 个
字节。另一个核可能还在执行旧 B.W，落到 `0xFF` 上就会崩 —— 那正是要被修掉的故障。

### 日志怎么看

```
… seal=0 guard=1 stale=7 when=install verdict=HOOKED …      ← 上次残留 7 处，已全部放回
… seal=0 guard=2 stale=0 gwhy=0x0000002A gsite=0x0480A442 gsitew=0x11111111 refuse=guard
                                        when=install verdict=REFUSE why=0x0000002A …   ← 别人的补丁
… seal=0 guard=0 stale=0 when=install verdict=HOOKED …      ← AWAY 飞行：跑了、干净
```

- `guard=` 0 干净 / 1 修掉了残留 / 2 拒绝；`stale=` 真正放回并回读通过的站点数。
- **AWAY=0 的干净飞行一个字节都不多打**（`guard=`/`stale=` 不出现）—— 这是需求 1 的写法，与
  navv46 对 `awaycfg=`/`osdsite=`/`cardprobe=` 的既有约定一致；AWAY 飞行（交付形态）总能看到
  `guard=0 stale=0`。
- **零卡 I/O**：守卫只读/写固件字，不打开文件、不写日志。它在 `cfg_load()`（本趟第一次读卡）
  之前、`log_entry()`（第一次写卡）之前完成；闸门用源码顺序、运行时事件顺序（第一次 `fs_*` 晚于
  守卫最后一次写）和"没有任何 `fs_*` 的返回地址落在 `nova_boot_guard()` 内"三条一起钉住。

## 代价与边界（诚实清单）

- 守卫**只覆盖 entry() 之后**。如果固件在载荷被调起**之前**就执行了残留站点（FuchaZ §29 里
  "旧钩子在 entry 之前跑释放分支"那种路径），本守卫帮不上；那需要在钩子里做 tick 判定（他们的
  `0017` 做法），**本版没做**，列为未证/未覆盖。
- 拒绝是**整趟拒绝**：任何一个被守卫看得懂的站点是别人的字，这趟就不安装。只读卡（`HOOK=0`）
  和 `UNINSTALL=1` 卡仍然放行（前者不装、后者只放回我们自己的字节）。
- 真机**未跑**。下面所有"已验证"都是 unicorn 上的结果；真机结论等上机。

## 构建与闸门

```sh
cd port/gx9/navv47
sh build47.sh     # -> out/navv47.sealed.bin
sh check47.sh     # 1994 条断言，1986 绿，8 条红断言落在 5 个点名条件里（R1–R5）
sh publish47.sh   # -> ../../../out/GX9LDR_NAVV47.BIN + 桌面 GX9卡-navv47-胶卷
```

`build47.sh` 只重编 `navanav.c` 再链接；其余 37 个 `.o` 与 navv46 逐字节相同。

## 文件

| 文件 | 作用 |
|---|---|
| `navanav.c` | 唯一被改的源文件（守卫 + 2 个调用点 + 5 个日志字段） |
| `build47.sh` | relink-only 构建（输出 `out/navv47.*`，外加 readelf 符号尺寸） |
| `check47.sh` | 一条命令的闸门，按报告 §8 的顺序，R1–R5 点名 |
| `publish47.sh` | 两件交付物（flat BIN + 桌面卡），并校验 CFG 仍是 navv46 的 710 B |
| `test_navv47_guard.py` | navv47 自己的 **306** 条：站点表、三态、恢复+回读、拒绝零写、零卡 I/O、存活、AWAY=0==navv46×12 |
| `test_navv46_root.py` / `test_navv43_*.py` / `test_navv44_install.py` / `test_navv45_order.py` / `bisect_navv44.py` | 从 navv46 **逐字节复制**（未改），放在本目录只为了让套件解析到 navv47 自己的 `out/navanav.nm.txt` |
