# 六个真根因（2026-12-13 归档）—— 给后来者的清单

> **这份文件是"事故复盘"，不是成绩单。** 六条都在这台 GX9 上真实发生过，都查到了可复算的根因。
> 每条固定四段：**现象 → 根因 → 证据 → 怎么避免**。
>
> **证据分级**（全仓库同一套）：**A** = 真机日志字段或可逐字节/逐指令复算的固件事实 ·
> **B** = 上游源码或第三方真机记录明写、我们未独立复算 · **C** = 未证（假设，已标出） ·
> **离线** = unicorn / 断言 / 静态分析，**没上机**。
> 真机日志在工作区 `out/`（不在 git），本文引用时给文件名与字段。
>
> **怎么用**：动手改调度/优先级、改卡上文件解析、往显示路径加东西、加跨开机状态之前，
> 先把对应那条读完。这六条里有三条是「我们自己的优化，把别人的安全假设打破了」。

---

## 0. 一页总览

| # | 一句话根因 | 现场 | 级 | 现在的状态 |
|---|---|---|---|---|
| 1 | 任务优先级 200/210 → **125/120**，让一段**从未被调度的死代码**第一次跑起来 | 装完即复位、永远没有 `when=install` | A（常量）/ D（后果） | navv45 修（tick 挪到 `dly_tsk()` 之后）；navv46 再断掉 AWAY 下的卡探测 |
| 2 | `NOVAHOLD.CFG` 超过 **511 B 被静默截断**，`AWAY=1` 被丢 ⇒ **LUT 整趟关闭** | navv40 界面在、`apbl=0` | A | navv41 修（缓冲 2048 + `cfgtrunc=1`）；**navv45 真机指纹 `cfg=47 awaycfg=1` 已出现** |
| 3 | **显示交换回调里做 SD 卡 I/O** ⇒ 画面冻结 / 相机卡死 | 2026-12-12 20:15 卡死安全事件（写卡灯常转、画面冻结、拔电池恢复） | A（代码）/ B（硬件因果） | navv43 修（回调只落 3 个 store，I/O 全进任务 + 200 ms 预算） |
| 4 | 任务上下文与 `entry()` **共用无锁文件流** `g_stream` ⇒ 复位 | 青橙上屏 ≈1 s 后整机复位，之后每 ~2 s 重启 | A（日志）/ I（机制） | navv46 修（AWAY 飞行看门狗零文件 I/O，`cardprobe=0`） |
| 5 | **上一趟飞行的补丁残留会打死下一次开机**（队友 FuchaZ 命名并先给补丁） | 菜单开着关机 → 下次开机白屏/复位循环、日志只有 install | I（机制）/ B（FuchaZ 对照） | navv47 加**开机守卫**（7 站点三态 + 回读）；navv50 与熔断合并 |
| 6 | **复位后 RAM 不一定被清** ⇒ 残留与计数器都能活到下一次开机 | 同 5 与"熔断从来没生效" | A（软关机/真机）；复位那一半**已由 `fuse_kept1` 证实** | navv49 把熔断计数器搬到 `0x00B2F000`（镜像装载范围外），并把"复位是否保留"做成卡上实验；**2026-12-13 navv50 真机 boot#2 `fuse_kept1` ⇒ 保留成立** |

> **两条最贵的教训合起来**：① 一段代码"从来没被执行过"≠"它是对的"（1、4）；
> ② 一条路径"从来没输出"≠"它成功了"（2 的静默截断、4 的零日志）。

---

## 1. 优先级 200/210 → 125/120：死代码第一次跑起来

**现象**

- navv37 之后的版本上机：黑屏 + 震动 → 复位；**永远没有 `when=install`**，卡上的日志是空的或只有上一趟的。
- 而 navv36 及更早"看起来一直是好的"。

**根因**

- navv37 把两个后台任务的 `acre_tsk()` 优先级从 **210 → 120**（`away_kp_task`）和 **200 → 125**
  （`nova_wd_task`，仅 `AWAY=1`；`AWAY=0` 仍是 200）。这是 navv37 与 navv36 之间**唯一不进地址表、
  只进调度器**的差异。
- 在 navv36 的 210/200 上，这两个任务**从来没有被调度过**（真机卡：`awayktcb=4 awayktlive=0 awaywdpoll=0`）。
  降优先级后它们**第一次真正执行**，而 `nova_wd_task` 的第一条语句就是 `nova_wd_tick()` →
  `nova_card_present()` → 两次 `p_fopen()`。
- 此刻 `entry()` 还在**持有互斥量 `0x19`** 的卡挂载工作体里（`lock(0x19)@0x0407CF88` … `unlock(0x19)@0x0407D15A`，
  载荷调用点 `0x0407D030`）⇒ loader3 看门狗复位。
- 为什么连日志都没有：唯一写 `when=install` 的 `log_entry()` 在 `0xa13648`，建任务的
  `nova_wd_start()` 在 `0xa1363c` —— **只隔 3 条指令**。新任务在 `acre_tsk()` 返回时就把当前任务顶掉。

**证据**

- `reports/crashhunt-2026-12-13.md` §1.6 / §2（A）：对偶 ELF 里 `itskpri` 常量逐条对上
  （`navv36` `mov.w lr,#0xd2` / `movs r6,#0xc8` → `navv44` `#0x78` / `#0x7d`），
  脚本 `out/crashhunt/{elfdis,gx9dis,xw,walk,webscan}.py` 可复跑。
- 同报告 §0："`install()` 逐指令相同、写点集合一个不多一个不少" ⇒ 排除"某条写指令写坏固件"这个假设。
- **真机反证（B）**：navv45 只改一行（tick 挪到 `dly_tsk()` 之后），
  `out/hwlog-2026-12-13-navv45-install-ok.log` 第一次出现 `when=install verdict=HOOKED`（10:15 那趟）。

**怎么避免**

- **把"改优先级"当新功能**：任何 `itskpri` / 超时 / 栈大小改动，都要问"这段代码以前跑过吗？它第一拍干什么？"
- 立一条不变式：**新建任务的第一拍不得做文件 I/O、不得取锁**（navv45 用"先睡再干活"实现，
  navv46 干脆让 AWAY 下的看门狗不碰卡）。
- 离线模型（unicorn）里 `acre_tsk` 只记录不执行、`dly_tsk` 是 `clock+=n`、没有互斥量与看门狗 ——
  **"优先级让死代码第一次跑起来"这件事在模型里根本不存在**。这类改动只能靠源码审计 + 真机。

---

## 2. CFG 超 511 字节被静默截断 ⇒ LUT 整趟关闭

**现象**

- navv40 上机：胶卷选择器界面成立（`ui=Film rows=12`），但 **LUT 没开**（`apbl=0`），换表不生效。
- 日志指纹：`cfg=30`（只解析到第 30 个键）、`held_ms=15455`。

**根因**

- 卡上 `NOVAHOLD.CFG` **616 B**，navv40 的读缓冲是 `char cfgbuf[512]` + `p_file_read(..., sizeof(buf)-1)`
  ⇒ 最多 **511 B**。`AWAY=1` 落在截断点之后，**整行被丢掉**。
- `cfg.away=0` ⇒ 安装期的 arm 段（唯一的 `lut3d_menu_apply(1,1)`）不执行 ⇒ `g_lut3d_on=0`
  ⇒ relay 跑了 926 次、**一个 section 字节没写**（`apbl=0`）。
- 同一个截断还让 `FRAMES/HOLD` 预算生效，15,455 ms 后把菜单释放掉。

**证据**

- `reports/navv41-2026-12-12.md` §1.2：616 B 的逐字节偏移表；§4.1 L8 组：**同一份 616 B 文件**喂 navv40 ⇒
  `apbl=0`，喂 navv41 ⇒ `apbl>0`（同一张卡的单变量对照，A）。
- 真机 `out/hwlog-2026-12-12-navv40-film.log`：`apbl=0`、`cfg=30`。
- **修复后在真机上的指纹**（A）：`out/hwlog-2026-12-13-navv45-install-ok.log` 里
  `cfg=47 cfgfile=1 awaycfg=1 lutarm=1`，同一行 `luton=1 lutf=2 apbl=2` —— 47 个键全解析、AWAY 生效、LUT 真的写了。

**怎么避免**

- **解析器不许静默截断**：读满就打 `cfgtrunc=1` 并且明确降级/拒绝，不要"读多少算多少"。
- 卡上配置变更要过检查器（`check_card_cfg.py` 一类），把"必需键"逐项断言；发布卡与冻结卡同一把尺子。
- 遇到"界面在、功能不在"，先数 CFG 键（`cfg=`），别先怀疑 LUT 链路。

---

## 3. 显示交换回调里做 SD 卡 I/O ⇒ 画面冻结 / 卡死

**现象**

- 真机卡死：状态栏"写卡"符号一直转、画面不刷新、半按快门无反应；关机 → 拔电池 → 拔卡 → 等 10 s →
  不插卡开机才恢复（2026-12-12 20:15，台账 `T338`；照片没丢）。
- 代码位置（navv42）：胶卷页 `SET` 在 `film_apply()` 里一次做完「读 `NOVALU<n>.BIN`（2 948 B）→ 校验 →
  写 section → `film_cfg_write_look()`（读+写+写后回读 `NOVAUI.CFG`）」，**全部在显示交换回调里，无超时、无界**。

**根因**

- 显示交换回调是**固定时序的显示路径**，里面做 SD 卡 I/O（打开/读/写/回读，无预算、无超时）⇒
  一帧被卡住几百毫秒到永久；卡 FS 一旦不稳就是"整机看着死了"。

**证据**

- **A（代码 + 计数）**：`reports/navv43-2026-12-13.md` §3.2：navv43 的回调只做 **3 个 store**
  （`pending_look` / `pending_cfg` / 请求位），读卡、校验、切表、写 CFG 全在 `nova_wd_tick()`（任务上下文）。
  `test_navv43_io.py` **50 条断言**，用按地址计数的 I/O 钩子在 **17 次真实交换**上量到
  `p_fopen/p_fread/p_fclose/p_file_read/p_file_write/p_fseek/p_fsize/fs_open/fs_read/fs_write/fs_close`
  **调用数全 0**；读耗时 > 200 ms ⇒ `filmto++ lutrt=1`，**不提交、不写 CFG**。
- **B（硬件因果）**：12-12 20:15 那次卡死与"写卡灯常转 + 画面冻结"同型，但**没有做单变量复现**，
  所以"这一次卡死 = 这一处 I/O"只能算 B。另有独立风险：Windows 报 `Full Repair Needed` 的卡，相机挂载本身就会卡死。

**怎么避免**

- 显示路径只允许**固定次数、可枚举的 CPU store**；任何文件调用、任何可能阻塞的调用都不许进来。
- I/O 一律进任务上下文，带**明确预算**（navv43 用 200 ms）和"失败 = 没发生过"的语义。
- 把"I/O 计数为 0"做成**门禁断言**，而不是靠 review 看代码（按地址计数钩子比 grep 可靠）。

---

## 4. 任务与 `entry()` 共用无锁文件流 ⇒ 装完就复位

**现象**

- navv45 真机（`out/hwlog-2026-12-13-navv45-install-ok.log` boot#1）：
  `when=install verdict=HOOKED t_install_ms=3775 … luton=1 lutf=2 apbl=2 awaylutsrc=2`，
  **青橙真的上屏**，约 1 秒后整机复位；之后每 ~2 s 重启，后续日志文件为空（没有 `when=final`）。
- 同一份日志里有一个不该出现的数字：**`wdruns=1`**。

**根因**

- `wdruns=1` 出现在**由 `log_entry()` 自己写出来**的日志里 ⇒ 看门狗任务在**这条日志落盘之前**已经跑过第一拍。
- `p_fopen()/p_fclose()` 共用**一个** `static fs_file g_stream`（`plat_gx9.c:76`），**没有任何互斥**：
  开新文件前先 `fs_close` 旧的（`:78` 起）。`log_entry()` 正在写卡时，`nova_wd_tick()` →
  `nova_card_present()` → 两次 `p_fopen` 把同一个流换掉 ⇒ 固件 `fs_*` 层的状态被两个执行体交叉改写 ⇒ 复位。
- 载荷自己的日志走 `p_file_write()`（`:63-73`，**局部** `fs_file`），和 `g_stream` 不是同一个对象 ——
  撞的不是我们的缓冲，是**固件那一层**。
- 与根因 1 同型：navv44 撞的是挂载工作体的锁 `0x19`，navv46 撞的是我们自己的日志写；**都是"任务第一拍做 I/O"**。

**证据**

- A（现场）：上面那份真机日志的 boot#1 行（`wdruns=1 wdboot=1`、`frames=0`、`held_ms=11`、
  `verdict=HOOKED` 且**没有** `exit=`/`restore=`）。
- A（源码）：`port/gx9/navv46/plat_gx9.c:63-73` 局部 `fs_file`；`:76-82` 单一 `g_stream` 无锁；
  `reports/navv46-2026-12-13.md` §0 的推演与"`wdruns=1` 只可能来自任务抢跑"的判据。
- I（机制）：复位确实由这次交叉使用引起 —— 与复位后的 boot loop 一致，但没做单变量复现。

**怎么避免**

- **任务上下文禁止碰卡**。navv46 的做法：AWAY 飞行下看门狗**一拍都不碰文件系统**，并把
  "这个任务一次文件都没开"变成卡上的数字（`cardprobe=0`）。
- 把"写日志"当作**临界区**：谁在写卡，谁就是唯一能碰卡的人。
- 新任务上线前加一条审查项：**它第一拍（10 ms 内）碰不碰文件系统？** 碰就是 bug。

---

## 5. 上一趟的补丁残留，会在下一次开机把相机打死

**现象**

- 菜单开着直接关机（或断电/复位）之后，**下一次开机**白屏、或黑屏+震动复位、之后 ~2 s 一次 boot loop；
  日志只有 `when=install`（或干脆只有上一趟的内容），后续文件为空。
- 我们 10:15 那趟（navv45）上屏后就进入了这个状态；**同一个机制**队友在**同一台 GX9** 上先记录过。
- 为什么"把开关关掉"不管用：`OSDOFF=0` / `OSDMENU=0` 只是"这一趟不再新增残留"，
  **清不掉已经存在的** —— 残留**在 RAM 里，不在卡上**。

**根因**

- 上一趟把 4 字节的 `B.W` 写进固件站点（如 `0x0480A442` 交换漏斗、`0x0407F9AA` OSD applier），
  跳板放在 loader 槽 `0x03E9F098..0x03E9F0FF` 的 104 B `0xFF` 填充里。
- 关机（软开关）**确定**不清 RAM；复位后是否清，我们**没有单独做过实验**（见根因 6）——
  但现场表现（每次复位后同样的站点字节还在）与"保留"一致，所以这 4 个字节与跳板都还在。
- 下一次开机，固件**在载荷被调起之前**就执行了那个站点：它跳进上一版的跳板，而跳板里要么是上一版镜像的
  字面量（指向已经不存在的处理函数），要么被 loader 覆盖成 `0xFF` ⇒ 取指/跳转失败 ⇒ 复位。
- 复位又不清 RAM ⇒ 同样的 4 字节还在 ⇒ **死循环**。这解释了"日志只有 install、之后文件是空的"。

**证据**

- **命名与首个补丁（B，第三方）**：队友 **FuchaZ / gx9-nova-lab** 在同一台 GX9 上的记录
  （工作区 `out/fuchaz-1213/PROGRESS.md:3093`）："白屏 = 菜单开着关机后，上一趟的钩子在下一次开机、
  载荷重新进入之前动了显示路径"；补丁 `0017`（`f741f9e0`）用**钩子里的 tick 判定**挡住它，
  单变量对照是"只改 `OSDOFF=0` 后 4/4 不白屏、原版 1/1 白屏"。
- **机制推演（I）**：`reports/navv47-2026-12-13.md` §1.2；与 20:15 之后那台机器的 boot loop 时间线一致。
- **我们的实现（离线 A）**：navv47 的**开机守卫**在 `entry()` 最开头（`init_mem()` 之后、
  `cfg_load()` 之前，反汇编 `entry+0x3B` vs `entry+0x3F`）判 7 个站点，三态：
  **原厂字 / 我们的残留 / 别人的字**；是我们的就写回原厂字并**回读**（`guard=1 stale=N`），
  是别人的就 `guard=2` **整趟拒绝、一个字节都不写**（两相结构保证：第一相只分类）。
  `test_navv47_guard.py` 306 条断言；`stale=7` 的离线复算里 `sitew=0xB5704A40`（install 读到的是**放回后的原厂字**）。
- **我们不能证**（C）：那台机器上具体是哪一天的哪一版残留 —— 因为没有跨开机的站点快照。

**怎么避免**

- **载荷的第一件固件动作就是"停机守卫"**，早于读 CFG、早于任何卡 I/O。
- 判据用"**站点 4 字节本身**"（最可靠的残留证据），不要依赖上一版结构体的布局或 tick 计数。
- 三态判定必须包含"**落点在我们独占的两个窗口里**"这一条，否则**旧版**残留会被判成"别人的" ⇒ 拒绝安装 ⇒ 用户要拔电池。
- 守卫**只碰固件字、不擦跳板**（另一个核可能还在执行旧 `B.W`），并且**永不做卡 I/O**。
- 两只手一起用更好：FuchaZ 的"钩子里判定"和我们的"开机守卫"互补（一个在钩子被调用后、一个在载荷被调起后）。

---

## 6. 复位后 RAM 不一定被清 ⇒ 残留与计数器都活到下一次开机

**现象 / 事实**

- GX9 的电源开关是**软开关**：正常关机**不清 RAM**，载荷会跨"关机"存活，直到**拔电池 ≥ 2 分钟**。
- **复位（watchdog / 异常）之后是否保留**：2026-12-13 之前**没有做过实验**；现在有真机答案了 ——
  navv50 那趟 boot#2 打出 **`fuse_kept1`**，说明那条 32 B 记录**跨过了一次关机/复位**（证据见下）。
  原来"10:15 之后的 boot loop"与"熔断能跨趟计数"都建立在这个假设上，现在它被证实了。

**为什么它是根因级的一条**

- 它是根因 5 的前提：残留能活到下一次开机，才谈得上"打死下一次开机"。
- 它也是**我们熔断从来没生效**的另一半答案：navv24 的计数器放在 `0x03E9F100` ——
  在 **`program` 段装载跨度内**（`0x03E9F100 - 0x03E80000 = 0x1F100`，段 `[0x03E80000, 0x047F0000)`），
  三级 loader **每次开机把 `program` 段重装**，那 32 B 每次被写成镜像内容（我们的镜像是全 `00`）。
  于是计数永远停在"本次开机第 1 次尝试"。**这不是 DRAM 被清，是位置选错。**

**证据**

- A（真机）：`reports/hw-verified-2026-12-11.md:59`（软开关、跨关机存活、拔电池才清）；
  `reports/blackbands-2026-12-12.md:43`（"GX9 关机不清 RAM；要清得拔电池 ≥2 分钟"）。
- A（段表/镜像）：`reports/navv24-2026-12-11.md` §4（`0x03E9F100` 段内偏移 `0x1F100`、`program` 每次开机重装、
  stock 与我们的差分只有 4 处）。
- A（新选址）：navv49 把 **32 B 熔断记录**放在 **`0x00B2F000`** ——
  在 **loader 1 MiB 读窗口 `[0x00A13000, 0x00B13000)` 之外（高出 `0x1C000` = 112 KiB）**，
  也在 `program` 段装载跨度之外，且不在任何镜像段里。
- 离线：`reports/fuse-2026-12-13.md`（navv49：判据是"走到 `install()` 却没回来证明自己"；
  **连续 3 次**后第 4 次开机**零固件写、零任务**；`NOVAFUSE.OK` 一次性恢复；1708 条断言 1705 绿 + 3 条继承红）。
- **A（真机，2026-12-13，这条实验要的读数）**：`out/hwlog-2026-12-13-navv50-film.log` 的 **boot#2**
  安装行出现 **`fuse_kept1`** —— 放在 `0x00B2F000` 的那条 32 B 记录**跨过了那次关机/复位**；
  同一份日志 boot#1 是 `guard=0 stale=0 fuse=ok`。⇒ **DRAM 跨复位保留成立**，`fail>=3` 熔断的
  生死前提有答案了（上下文与两趟摘要：`reports/navv51-2026-12-13.md` §8、[`USAGE.md`](USAGE.md) §12.1d）。
- **已关闭（C → A）**：原先"复位是否保留"只能靠 `fuse_kept<N>` 与两根 canary
  （A = `0x00B12000` 在窗口内、B = `0x00B2E000` 在窗口外）在卡上测，**真机未跑**；`fuse_kept1`
  就是这条实验要的读数，不必再等一次单独上机。仍属离线的是**熔断路径本身**（`fail>=3` 之后
  零固件写、零任务）—— 真机还没触发过那一步。

**怎么避免**

- 任何**跨开机状态**必须同时满足：① 不在镜像装载跨度内；② 不依赖"RAM 会被清"；
  ③ 有办法在卡上证明它活过来了（一个字段、一根 canary）。
- **熔断判据不要"数复位次数"**：数不出来。navv49 的判据是"这一趟走到 `install()`（第一次写固件）
  却没有回来证明自己" —— 这个事件自己就能写进 RAM。
- 恢复通道要**不依赖文件系统**（`NOVAFUSE.OK` 是一次性令牌，但没有它也应该能靠拔电池/换卡恢复）。

---

## 7. 三条共性（写代码时拿出来看一眼）

1. **"从来没被执行过"不等于"它是对的"**（根因 1、4）。死代码在优先级/调度/编译开关改变时会突然上线。
2. **"从来没输出"不等于"它成功了"**（根因 2、4）。静默截断、静默提前返回、静默失败，
   都要有一个卡上的数字来自证（`cfgtrunc=` / `cardprobe=` / `fuse_keptN=` / `guard=`）。
3. **离线全绿不等于真机成立**。unicorn 里没有调度器、没有互斥量、没有看门狗、没有"复位后 RAM 还在"
   —— 2026-12-13 之前"960 条断言全绿"的那一版就是上线即崩。

## 8. 被证伪的归因（别再把它们当根因）

| 曾经的说法 | 实际 | 出处 |
|---|---|---|
| "4 秒等卡门（`CARD_SETTLE_MS`）没等够，是这些崩溃的根因" | **不是**：navv41 根本没有这段等待也照样崩；它是**首启不加载**的候选（B），不是"装完复位"的根因 | `reports/crashhunt-2026-12-13.md` §2；`CURRENT.md` 12-13 上午 |
| "960 条断言全绿 ⇒ 没问题" | **不是**：navv42 删掉了活性断言，永假变异仍然全绿；断言绿只证明"我们想到的路径没坏" | `CURRENT.md` 12-13 上午"已撤回的两个错误结论" |
| "navv24 的 RAM 熔断在防崩溃" | **从来没有生效过**：`0x03E9F100` 在 `program` 段内，每次开机被镜像重写 | `reports/navv24-2026-12-11.md` §4；`reports/fuse-2026-12-13.md` §0.1 |
| "把 `OSDOFF` 关掉就不会白屏，所以那是 OSD 的 bug" | 关开关只停止**新增**残留；**已存在**的残留照样打死下一次开机 | `reports/navv47-2026-12-13.md` §1.3 |

---

# English summary

Six root causes found on 2026-12-13, each with the evidence level we can actually defend
(**A** = hardware log field or byte/instruction-level fact · **B** = upstream source or third-party
hardware record · **C** = unproven · *offline* = unicorn/assertions, never on hardware).

| # | Root cause | Fixed in |
|---|---|---|
| 1 | Raising two background tasks from priority **200/210 to 125/120** made code that had **never been scheduled** run for the first time; the watchdog's first tick did SD I/O while `entry()` still held mutex `0x19` (A: `itskpri` constants in the ELF pair; the two call sites are 3 instructions apart) | navv45 (move the tick after `dly_tsk()`), navv46 (no card probe in AWAY at all) |
| 2 | `NOVAHOLD.CFG` was **silently truncated at 511 B**; `AWAY=1` was dropped, so the LUT stayed off for the whole flight (A: same 616 B card → navv40 `apbl=0`, navv41 `apbl>0`) | navv41 (2048 B buffer + `cfgtrunc=1`); the hardware fingerprint `cfg=47 awaycfg=1` finally appeared in the navv45 log |
| 3 | **SD-card I/O inside the display swap callback** froze the panel (A: code + address-counted I/O hooks, 17 real exchanges, zero file calls after navv43; B for direct hardware causation) | navv43 (callback only stores three words; I/O moves to a task with a 200 ms budget) |
| 4 | The task context and `entry()` **shared one unlocked file stream** (`static fs_file g_stream`, `plat_gx9.c:76`) → reset about 1 s after the teal look reached the panel (`wdruns=1` inside a log that `log_entry()` was still writing) | navv46 (`cardprobe=0`: the watchdog touches no file system in an AWAY flight) |
| 5 | **The previous flight's patched site words survive in RAM and kill the next boot** — the firmware executes a site *before* the payload is entered and jumps into a stale trampoline. Named first by teammate FuchaZ / gx9-nova-lab (same camera, patch `0017`, `f741f9e0`) | navv47 boot guard: 7 sites, three-state classification, restore + read-back; someone else's bytes ⇒ refuse the whole flight with zero writes |
| 6 | **RAM is not necessarily cleared by a reset** (soft power-off definitely does not clear it) → both the stale patch and a boot counter can survive. Our old fuse counter at `0x03E9F100` sat **inside** the `program` segment and was rewritten every boot, which is why it never worked | navv49: 32 B record at `0x00B2F000`, outside the loader's 1 MiB window (112 KiB above it) and outside `program`; `fail>=3` ⇒ zero writes, zero tasks; `NOVAFUSE.OK` recovers. **Hardware (2026-12-13): `fuse_kept1` appeared on navv50's boot#2, so the record survived a power-off/reset — DRAM retention is now a measured fact, not an assumption** |

**Three lessons.** (1) "Never executed" is not "correct". (2) "Never printed anything" is not "it worked" —
every silent path needs a number on the card that proves it ran. (3) All-offline-green is not hardware:
the unicorn model has no scheduler, no mutex, no watchdog and no "RAM survives a reset".
