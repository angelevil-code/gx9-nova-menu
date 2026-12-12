# navv37 — navv36 + **修两个真机确认的缺陷**（5 ms 采样任务没跑 / 首启不生效）

> 2026-12-12 · 交付目录 `port/gx9/navv37/` · 发布物 `out/GX9LDR_NAVV37.BIN`
> **274 144 B**（GXLD 镜像 274 104 B + 40 B GX9S trailer），
> sha256 `f0f0d3c6f014fdd9d404d80f484f770c63288b85a91f30767d2a2a592c87a942`
> （两次独立链接 + 两次封装逐字节相同；`build_navv37.sh` 用 sha256 钉住）。
> 基线：**navv36**（`out/GX9LDR_NAVV36.BIN`，272 976 B，
> sha256 `8004795d62a5ebc15cd9439ce896cb06870f06f0ba82eae6bd74cb5423e72bc6`）**整目录复制**。
> navv2..navv36、`repo/`、`_todo.json`、`CURRENT.md`、`verify_all.sh`、其他卡包**一个字节都没改**
> （构建对受保护树 + 40 个已发布 BIN 做前后 sha256 校验，并把 navv36 目录与 BIN 纳入保护）。
> **真机未跑**：本版所有"已修"的结论都是**离线可复算**的（真机日志字段的释义 = A；已发布 BIN 的
> unicorn 等价/仿真 = A；固件字节与内核反汇编 = A；上游同型卡加载器源码 = A）。**哪一条仍待真机**，
> 见 §7，一处不含糊。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| 这一版做什么？ | 只修 2026-12-12 20:07 真机日志暴露的两个缺陷：**① 5 ms 采样任务仍然没跑**（`awaykptask=235 awayktcb=4` 但 `awayktask=0 awaywdpoll=0`）；**② 首启不生效、二次启动才生效**（失败那趟的日志被下一趟整文件覆盖，看不到现场）。 |
| `awaywdpoll=0` 的根因？ | **看门狗任务也一次没跑**，不是采样条件写错。navv36 的兜底是**无条件**的（每 tick 一次一字节读），只要 `nova_wd_tick()` 执行过一次，`awaywdpoll` 就 ≥1；它等于 0 只可能是一个原因：**这个任务从来没有被调度**（和 5 ms 采样任务用同一个 `acre_tsk`，同一种死法）。再往下一层：两个任务都用优先级 **200/210** 创建，而**上游同型 GX9 卡加载器里真机在跑的后台任务用的是 120**；而且两个任务循环都是**先 `dly_tsk` 再干活**，所以即使只被调度一次也不会留任何证据。 |
| `acre_tsk=235` 是什么意思？ | **是一个合法的任务 id，不是错误码**。`acre_tsk` 从任务指针表里找第一个空槽并返回 `index+1`；235 说明表里前 234 个槽都被占着（相机自己确实有那么多任务）。`awayktcb=4` 是**校验通过**的值（`'THRD'` 魔术 + 我们自己的入口 + 我们自己的优先级三项全对），不是失败。**navv36 报告里"返回 1 ⇒ 空表"的结论是错的**：navv34 的日志字段当时打印的是 `id>0` 的折叠位，不是 id 本身 —— 本版报告 §2 正式勘误。 |
| 怎么修的①？ | ① 采样任务优先级 **210 → 120**，看门狗 **200 → 125**（都在"真机证明能跑"的范围内；AWAY=0 时看门狗**仍用 200**，保证等价）；② 两个任务循环改成**先采样/先 tick，再睡**：一次调度 = 一个心跳 + 一个样本，`awayktask/wdruns` 立刻可见；③ 新增 `awaykpri=/wdpri=/wdrc=/wdtcb=/wdruns=` 五个字段，把"建没建成""跑没跑""卡在哪"分开回答。 |
| 怎么修的②？ | ① **日志轮转 + 启动序号**：AWAY 卡写 `a:\NOVAHOLD.LOG / NOVAHOL1.LOG / NOVAHOL2.LOG / NOVAHOL3.LOG` 四槽，序号存在 `a:\NOVABOOT.DAT`，**每行开头 `boot#N t_entry=<ms>`** —— 三趟开机留三份可区分日志，失败那趟不会再被冲掉；② 读完 CFG **立刻**写一行 `when=boot` 的最早信标（早于门禁/SETTLE/install），区分"根本没跑"与"跑了没生效"；③ CFG 与 `NOVALUT.BIN` 两处**首启读竞态**做有界重试（只在失败时重试，成功路径一次都不多读）；④ `LUTPRE=1` 在 SETTLE 之前先把表写进 section 一次（失败自动回滚）。 |
| AWAY=0 还是 navv36 吗？ | **是，逐字节**（帧 / 整空间 store 审计 / 日志字节 / 固件补丁字 / 卡文件 / I/O 计数 / T_CTSK 形状）。`test_navv37_equiv.py` 对**已发布 navv36 BIN** 跑 14 场景 **182 条**。新字段、新文件、新重试、新优先级**全部 AWAY 门控**。 |
| 断言多少条？ | 本版自有 **1 181 条**：静态 **340** + AWAY=0 等价 **182** + AWAY **145** + Fn2 **41** + 采样器 **131** + 兜底 **93** + LUT 开机 **86** + 根因对照 **40** + **缺陷1 专项 57** + **缺陷2 专项 66**；另有父套件（navv19..navv26 原文件未改）**2 220 条**。合计 **3 401 条，0 失败**（`out/build-full.log` 的 29 个套件）。 |
| 上机一句话？ | 插桌面 `GX9卡-navv37-青橙`：取景应当**明显偏青橙**、相机 OSD 正常、Fn2 点一下进菜单再点一下回取景；卡根目录会多出 `boot#1 …` 开头的日志。**看三个数就能判定缺陷1修没修**：`awayktask`（采样任务心跳）与 `awaywdpoll`（看门狗采样）必须**在涨**，`wdruns`（看门狗 tick）必须**一直在涨**。 |

---

## 1. 缺陷 1：5 ms 采样任务还是没跑 —— 现场、根因、修法

### 1.1 真机那一行（`out/hwlog-2026-12-12-navv36-rbswap.log`，1947 B）

```
verdict=HOOKED frames=1200 ... keyreads=1200 keys=0
away=1 awaystate=pass awaydot=1 awaydots=1200
awaykp=5 awaykptask=235 awaykpset=1 awayktcb=4 awayktlive=0 awayktask=0
awaywdpoll=0 awaywdfed=0 awaypoll=0 awayhit=0 awayedge=0
```

逐字读：

| 字段 | 值 | 含义 |
|---|---|---|
| `awaykptask` | `235` | `acre_tsk()` 的**原始有符号返回值** = 合法 id（不是 1，也不是负数） |
| `awaykpset` | `1` | `id > 0`，内核答应了 |
| `awayktcb` | `4` | **TCB 校验通过**：表项在 RAM 内、`'THRD'` 魔术对、入口 = `away_kp_task`、优先级 = 我们设的 |
| `awayktask` | `0` | 采样任务自己的**心跳计数**（不是 id！）—— 一次循环都没跑 |
| `awayktlive` | `0` | 心跳在 250 ms 内没出现过 ⇒ 按规则判定为死 |
| `awaywdpoll` | `0` | **看门狗**每 tick 的无条件采样次数 —— 一次都没有 |
| `awaywdfed`/`awaypoll`/`awayhit`/`awayedge` | `0` | 没有任何闩锁、没有一次采样看见按键位 |

`frames=1200` 是**钩子**跑了 1200 次（约 52 秒，≈23 Hz）。也就是说：**钩子活着、相机活着、
`acre_tsk` 成功、TCB 正确，唯独我们建的两个任务一次都没执行。**

### 1.2 `awaywdpoll=0` 的根因

navv36 的兜底是**无条件**的（`if (kwwok && st.away && !st.released) away_kp_note(kww, AWAY_KP_SRC_WD);`），
`kwwok` 只要求 `cfg.away && cfg.keyaddr` —— 两者在这次飞行里都成立（`away=1`，`keyreads=1200`
说明 `cfg.keyaddr=0x062191A8` 被正常读着）。所以 **`awaywdpoll=0` 只有一个解释：`nova_wd_tick()`
一次都没被执行**。

而 `nova_wd_task()` 的循环是：

```c
for (;;) { dly_tsk(10); nova_wd_tick(); }   /* navv34..36 */
```

两种可能，**都指向同一个结论**：

* **看门狗任务根本没被创建**（第二次 `acre_tsk` 被拒）—— 日志当时没有任何字段能回答（navv36 只打印
  `wd=` 且仅在卡上写了 `EXITWATCH` 时；这张卡没写）；
* **创建了但从未被调度 / 或者调度到一次就卡在第一个 `dly_tsk`** —— 因为**先睡后干活**，连一条证据都不会留。

本版把两者都堵死：**先干活再睡**（一次调度 = 一次 tick）+ **把看门狗的原始返回值 / TCB 判定 /
tick 计数写进日志**（`wdrc=/wdtcb=/wdruns=`）。

### 1.3 为什么 200/210 会被"接受却不调度"

`acre_tsk`（`0x03FC2820`）自己的校验是 `1 <= itskpri <= 511`（Ghidra `gx9_b3e8/03fc2820.c`），
所以 200/210 一定通过 —— 它返回 235 也证明它确实把 TCB 建好了。但**"API 接受"不等于"调度器会跑"**：
内核的调度范围比 API 窄，200/210 落在了不调度的那一段。

证据不在我们的猜测里，在**同一台相机上真机在跑的代码**里：
`out/muyky-audit/src/poc/gx9_ldr.c:1563-1573` 是第三方 GX9 卡加载器的后台任务 —— 它做 SD 卡 I/O、
写文件、跑状态机，**真机验证过**，它的 `T_CTSK` 是：

```c
pk.tskatr = TA_ACT; pk.exinf = 0; pk.task = gx9_bg_task;
pk.itskpri = 120u;  pk.stksz = sizeof(g_task_stack); pk.stk = g_task_stack;
```

而且它的循环是 **先干活再睡**（`gx9_ldr_step(); dly_tsk(20);`）。navv37 照抄这两个事实：
**采样任务 120、看门狗 125、先干活再睡**。

> **诚实标注**：优先级 120 能跑是"上游真机代码用过"的 A 级旁证，**不是本机实测**；
> 本机实测要等下一趟卡（`awayktask/awaywdpoll/wdruns` 三个数在涨 = 成立）。

### 1.4 修法（代码位置）

| 改动 | 位置 | 说明 |
|---|---|---|
| 采样任务优先级 210 → **120** | `navanav.c: #define AWAY_KP_PRIO 120` | 上游真机任务同值 |
| 看门狗优先级 200 → **125**（仅 AWAY） | `nova_wd_start()`：`wd_ct.itskpri = cfg.away ? EXIT_WD_PRIO : 200u;` | AWAY=0 仍是 200，T_CTSK 逐字等价 |
| 采样任务**先干活再睡** | `away_kp_task()` | 心跳 + 采样在 `dly_tsk` 之前 |
| 看门狗**先 tick 再睡**（仅 AWAY） | `nova_wd_task()` | `if (cfg.away) nova_wd_tick(); dly_tsk(...); if (!cfg.away) nova_wd_tick();`（AWAY=0 顺序完全不变） |
| 新增 5 个证据字段 | away 日志块 | `awaykpri=120 wdpri=125 wdrc=<raw> wdtcb=<0..4> wdruns=<tick 数>` |
| 勘误 navv36 的错误结论 | 代码注释 + 报告 §2 | "返回 1 ⇒ 空表"不成立（那是折叠位） |

**新增字段怎么读**（下一次上机照这个判）：

| 组合 | 结论 |
|---|---|
| `wdruns>0` 且 `awayktask>0` | 两个任务都在跑 ✅ 缺陷 1 修好 |
| `wdruns=0` | 看门狗任务**根本没被调度**（或没建成）→ 看 `wdrc/wdtcb` |
| `wdruns>0` 但 `awayktask=0` | 采样任务被调度过但**卡在 `dly_tsk`**（睡眠永不返回） |
| `wdtcb=1/2/3` | 看门狗的 id 是幽灵/别人的槽，`acre_tsk` 的返回值不可信 |

---

## 2. `acre_tsk=235` 是什么意思（并勘误 navv36）

* **235 是合法 id。** `acre_tsk` 内部 `FUN_04265560(table, max)` = `while (table[i]) i++; return i+1;`
  （表指针在 `0x03FC28E8`，运行时值 `0x062107F4`）。235 ⇒ 表里前 234 槽都非空。相机自己确实有
  两百多个任务对象，这不是异常。
* **TCB 位置合法。** TCB 由 `FUN_03fc2a24(id, pk)` 建在 `TCB(id)` 上（id 索引、`0x144` 步长），
  写 `'THRD'@+0`、`task@+0xD8`、`itskpri@+0xDC`；`away_kp_tcb_state()` 只读、且**先做 RAM 窗口
  范围检查**再解引用（`AWAY_RAM_LO..HI = 0x05000000..0x09000000`）。
* **`awayktcb=4` 是"通过"，不是"失败"**（0 = 没 id / 1 = 表里没这项 / 2 = 不是 TCB / 3 = 是 TCB
  但不是我们的 / **4 = 内核记录里就是本趟这个任务**）。真机日志 `awayktcb=4` ⇒ 三字段全对。
* **所以 `acre_tsk` 这次是成功的**：id 合法、TCB 正确。**问题不在创建，在调度。**
* **勘误**：navv36 报告 §2.2 写「返回 1 ⇒ 表第 0 项是 NULL ⇒ 空表/loader 视图」——**这条撤回**。
  navv34 的日志字段当时打印的是 `(id > 0) ? 1 : 0` 的**折叠位**，不是 id；`1` 只表示"大于 0"。
  navv36 把字段改成打印原始值后，真机第一次就给出 **235**，正好证伪了旧结论。**TCB 也是真的，
  不是幽灵**；真正没发生的事是"调度"。

---

## 3. 缺陷 2：首启不生效、二次启动才生效

### 3.1 为什么以前查不出来

`p_file_write()` = `fs_open(mode 1,1)`，**整文件截断**。每一趟开机都从 0 字节重写
`a:\NOVAHOLD.LOG`，于是：

* **失败那一趟的日志被成功那一趟覆盖**，卡上永远只剩最后一趟；
* `boot_beacon_write()`（navv35 F3 就有）虽然"最早"写，但随后 install 的日志会把它**覆盖**掉，
  只有"死在 install 之前"的趟才看得到它 —— 而那正是最难复现的一趟。

### 3.2 修法：轮转 + 启动序号 + 最早信标

| 机制 | 实现 | 证据/字段 |
|---|---|---|
| **轮转** | 四个 8.3 槽：`a:\NOVAHOLD.LOG`（0 号，保留历史名）/ `NOVAHOL1.LOG` / `NOVAHOL2.LOG` / `NOVAHOL3.LOG`；槽 = `(boot#-1) % 4` | 三趟开机 → 三份**不同**文件；第五趟回绕到 0 号并写 `boot#5` |
| **启动序号** | 8 字节计数文件 `a:\NOVABOOT.DAT`（magic `NBT1` + u32 LE）；读失败/撕裂就从 `boot#1` 重来 | `boot#N` 单调、文件自描述 |
| **每行带序号** | 所有日志行以 `boot#N t_entry=<ms>` 开头（`t_entry` 是 entry 进入配置阶段的 tick） | 后续 install/final 覆写后 `t_entry` 仍在 |
| **最早信标** | `log_path_select()` 之后立刻 `boot_beacon_write()`：一行 `when=boot`，**早于门禁、SETTLE、install** | 卡上出现该行 = "跑了"；一行都没有 = "根本没跑" |

**为什么槽 0 保留 `NOVAHOLD.LOG`**：所有既有读日志的脚本/习惯/本仓库的测试桩都认这个路径；
第一趟仍然写它，第二趟起才有新文件。这样"第一趟失败"的那份**不会**被第二趟覆盖。

### 3.3 首启竞态的另外两处（有界重试）

载荷从**卡挂载回调**里跑，和文件系统就绪**没有顺序保证**（同一原因，scan-out 记录是轮询而不是
一次读死）。navv36 在这两处都只有**一次**读：

1. `a:\NOVAHOLD.CFG`（`cfg_load()`）：读不到就整趟走**默认值**（`AWAY=0 LUTHOOK=0`）——**表现正是
   "这趟卡什么都没干"**。navv37：失败后最多再试 3 次（200 ms 间隔），并把次数写进日志
   `cfgretry=`（**只在 >0 时打印**，所以成功路径的日志与 navv36 逐字节相同）。
2. `a:\NOVALUT.BIN`（`lut3d_init()` → `parse_card()`）：读不到就 `lutcard=0`、**不装表**
   （`awaylut=0`）—— 同样表现为"这趟没生效"。navv37：失败后最多再试 10 次（100 ms），
   新增 `lut3d_card_reload()`；次数写进 `lutretry=`。

### 3.4 `LUTPRE=1`：在 SETTLE 之前先写一次表

`t_install_ms=3732`（真机）说明 install 发生在开机约 3.7 s；如果第一趟的显示管线**在 install 之后**
才完成自己的初始化，我们写进去的表就会被它盖掉。`LUTPRE=1`（本卡已开）在**读完表、SETTLE 之前**
就先写一次 section，install 时照常再写一次：

* 表有效才写（`lut3d_card_ok()`），失败 `lutpre=2`；
* 引擎钩子最终没装上 → **回滚到关闭态**（`lut3d_menu_apply(0,0)`，`lutpre=3`），不留半套状态；
* 不写任何新文件，AWAY=0 完全不走这条路。

---

## 4. 改动清单（只三份源码）

| 文件 | 相对 navv36 的变化 |
|---|---|
| `navanav.c` | 缺陷1：优先级 120/125、两个任务先干活再睡、`awaykpri/wdpri/wdrc/wdtcb/wdruns` 字段、`task_tcb_state()` 抽出共用、勘误注释。缺陷2：`g_logpath`/`boot_counter_read/write`/`log_path_select`/`boot#N t_entry=` 头、CFG 重试（`cfgretry=`）、LUT 重试（`lutretry=`）、`LUTPRE` 键与回滚（`lutpre=`）。 |
| `lut_hook.c` | 新增 `lut3d_card_reload()`（重跑 `parse_card()` 并刷新 rung 的 pack/签名）。其它一行未动。 |
| `lut_hook.h` | 该函数的一行声明。 |
| 其余 40+ 个 `.c/.h/.S` | **与 navv36 逐字节相同**（`check_navv37.py` B/G 段逐文件 sha256 校验）。 |

AWAY 门控（逐条）：日志轮转/`boot#`/计数器文件、CFG 与 LUT 的重试（`cfg.away`）、`LUTPRE`、
看门狗的 125 与"先 tick 再睡"、`wd_tcb` 计算 —— **AWAY=0 一律不执行**，因此等价断言里连
T_CTSK 的 `itskpri=200`、文件集合、I/O 计数、日志字节都完全一致。

---

## 5. 验证（29 个套件，3 401 条断言，0 失败）

| 套件 | 条数 | 证明什么 |
|---|---|---|
| `check_navv37.py` | **340** | 产物形状（GXLD/seal/entry）、**只有三份源码不同于 navv36**、释放路径唯一、日志块与字段、优先级/循环顺序/重试/`LUTPRE` 的结构性断言 |
| `test_navv37_equiv.py` | **182** | **AWAY=0 对已发布 navv36 BIN 逐字节等价**：14 场景 ×（帧 / 整空间 store / 补丁字 / 日志 / 卡文件 / I/O 计数 / T_CTSK 形状） |
| `test_navv37_away.py` | 145 | 直通、LUT 活着、按下沿切换、像素启发式只记录不执行、双缓冲绘制、提示与释放 |
| `test_navv37_fn2.py` | 41 | Fn2 边沿/去抖/长按/掩码位/不需要释放 |
| `test_navv37_kp.py` | 131 | 采样任务只在 AWAY 卡建、每样本一次 load、接线到按键检测、`awayktask/awaywdpoll` 语义 |
| `test_navv37_fallback.py` | 93 | `acre_tsk` 拒绝/说谎/真 TCB 三态、**兜底每 tick 都采**、短于一次交换的按键仍成一次 tap、两生产者一个沿、零文件/像素/EGL |
| `test_navv37_lutboot.py` | 86 | nonce 强制首帧重传、真值日志、boot beacon 早于门禁、释放幂等 |
| `test_navv37_rootcause.py` | 40 | 以已发布 navv31 BIN 为对照：23 Hz 轮询会丢的按键，本版不丢，且不伪造抑制 |
| **`test_navv37_fix1.py`（本版新增）** | **57** | **缺陷1 专项**：235/TCB=4 的语义、120/125、`wdrc/wdtcb/wdruns`、**一个 10 ms tick 的按键也能闩锁成一次 tap**、双生产者一个沿、闩锁幂等、AWAY=0 不建采样任务且 T_CTSK 仍 200 |
| **`test_navv37_fix2.py`（本版新增）** | **66** | **缺陷2 专项**：3 趟 → 3 份可区分日志、`boot#5` 回绕、撕裂计数器回 1、每行 `t_entry`、信标早于门禁、AWAY=0 不轮转/不建计数器、CFG 与 LUT 重试（瞬时错误 1 次恢复 / 缺文件 3 与 10 次封顶）、`LUTPRE` 生效与失败回滚 |
| 父套件 `run_parents.sh`（navv19..navv26 原文件未改） | **2 220** | 老版本不回归 |
| **合计** | **3 401** | `out/build-full.log` 里 29 个套件（27 个 SUMMARY + 2 个 checks 行）全 0 失败；构建末 `EXIT=0` |

**构建自带的不变量检查**（`build_navv37.sh`）：受保护树 + 40 个已发布 BIN 前后 sha256 一致
（含 `navv36/` 与 `out/GX9LDR_NAVV36.BIN`）；两次独立链接逐字节相同；两次封装逐字节相同；
entry 符号 = `0x00a13008`；`kit/payload_seal.py verify` 通过。

---

## 6. 桌面卡（1 张）

| 卡 | CFG | 应该看到什么 |
|---|---|---|
| `GX9卡-navv37-青橙` | `AWAY=1 LUTHOOK=1 LUTSTR=4 KEYPOLL=5 AWAYDOT=1 LUTPRE=1 REAL=0 AWAYBOTH=1 AWAYLOG=1` + `NOVALUT.BIN`（teal-orange, 2 948 B, serial 来自内容哈希） | 第一次开机取景就**明显偏青橙**（阴影偏青、肤色/高光偏橙）；右上角 2×2 品红点；相机 OSD 照常；Fn2 点一下进菜单、再点一下回取景、按住 2 s 释放并 `Restored: OK` |

卡内 5 个文件（8.3 安全名、无子目录，PAYLOAD-RULES 6）：`GX9LDR.BIN`（= `out/GX9LDR_NAVV37.BIN`）、
`NOVAHOLD.CFG`（475 B）、`NOVALUT.BIN`（2 948 B，sha256 `fd1daa9b…3937`）、
`NOVALANG.BIN`（navv19 的语言包 75 008 B，逐字节相同）、`怎么做.txt`。
卡由 `mk_cards_navv37.py` 生成，生成前会把卡在 unicorn 里跑一遍（直通 / LUT 已装 / 签名 / Fn2 /
长按释放 / 新字段），全 PASS 才写盘。

---

## 7. 未证 / 真机待验（一条不含糊）

1. **优先级 120/125 是否真的能跑** —— 上游同型卡加载器的真机代码用的是 120，这是目前最强的
   间接证据；**本机未经实测**。下一趟卡看 `awayktask / awaywdpoll / wdruns` 三个数是否在涨即可判定。
2. **`awaywdpoll=0` 的两种可能**（看门狗没建成 / 建成没跑）本版**不在离线阶段二选一**：
   `wdrc/wdtcb/wdruns` 三个字段就是为下一次上机分的类。
3. **首启不生效的真正触发点**（CFG 读竞态 / LUT 读竞态 / 显示管线晚于 install / 载荷根本没跑）
   本版**都能在第一趟的日志里看到**，但哪一条是主因要等真机第一趟的日志：
   `when=boot` 行在不在、`cfgretry/lutretry/lutpre` 是多少、`awayktask/awaywdpoll` 是否在涨。
4. **`LUTPRE` 能不能救首启**：取决于"显示管线初始化是否晚于 install 且会覆盖 section"，
   **未证**；即使无效，它也只多写一次 section（并且失败会回滚），不会让画面更糟。
5. **teal-orange 表在真机取景里的观感**（偏色幅度）未测；表本身由 `out/luts/teal-orange/` 生成，
   与 navv36 交付的反相表同一打包器、同一 CRC 校验。

---

## 8. 怎么复现

```sh
cd port/gx9/navv37
sh build_navv37.sh                 # 编译 + 双重链接 + 封装 + 29 个套件（约 10 分钟）
python mk_cards_navv37.py --force  # 生成桌面卡（会先在 unicorn 里自检）
```
产物：`out/GX9LDR_NAVV37.BIN`（274 144 B）+ `out/NOVALANG_NAVV37.BIN` + 桌面 `GX9卡-navv37-青橙/`。
`out/build-full.log` 是整轮证据；`out/navanav.nm.txt` / `.disasm.txt` / `.readelf.txt` 是符号/反汇编/段表。
