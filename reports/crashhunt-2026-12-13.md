# navv41/43/44 真机 install 后立即复位 —— 反汇编级对比

> 2026-12-13 · 只读分析 · 输入 = `port/gx9/navv{36,41,43,44}/out/navv*.elf`（交付 BIN 的对偶 ELF）
> + `out/gx9_dec/03_program.bin`（stock 固件，链接基址 `0x03E80000`）
> 工具 = Python 3 + capstone 5.0.7（本机无 `arm-none-eabi-objdump`、无 `llvm-objdump`、无 pyelftools，
> 所以自写 ELF32 解析 + Thumb 反汇编 + PIC 字面量解析 + 线性抽象解释；脚本全部落在
> [`out/crashhunt/`](../out/crashhunt/)，本报告每条结论都可用其中的命令复算）
> **未改**：`port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、卡包。全文只读。

证据级别沿用项目约定：**A** = 可直接逐字节/逐指令复核，或既有真机记录；
**D** = 由观测机械推导；**I** = 推断（上机前必须验证）；**未证** = 现有材料推不出来，明确写出来。

---

## 0. 一页纸

| 问题 | 答案 | 级别 |
|---|---|---|
| `install()` 变了吗？ | **没变**。navv36/41/43/44 的 `install()` 都是 660 B，规范化后**逐指令相同**（只有 GOT 槽地址随全局布局变），两条固件写也一样：`0x0480A442`（漏斗 B.W）、`0x03E9F098`（桩槽）。 | A |
| "settle 之后 → `install()` 返回"这段窗口里，navv44 有没有写非自己 RAM 的指令？ | **一条都没有**。这段窗口 navv44 只执行 `rec_load()` → `probe_run()` → `p_ticks()` → `install()`，与 navv36 **完全相同**；`entry()` 整个函数体内**没有**任何一条 `str/strb/strh` 的基址解析到非本载荷 RAM。 | A |
| 那么"是某条写指令写坏了固件结构"这个假设呢？ | **被证伪**。载荷能写到的固件地址一共 12 个，**navv36/41/43/44 一个不多一个不少，全都一样**（§1.5，`webscan.py` 逐函数扫 `movw/movt` 常量对）。差异只在于这些写落在哪个小函数里（navv36 的 `osd_off_install` 内联 → 41/43/44 的 `install_mode`）。 | A |
| 那还剩什么差异能在窗口里改变真机行为？ | **`acre_tsk()` 的 `itskpri`**：`away_kp_task` 210 → **120**，`nova_wd_task` 200 → **125**（仅 `AWAY=1`；`AWAY=0` 仍 200）。这是窗口里唯一"不进地址表、只进调度器"的差异，且两处都在 `log_entry()` 之前。 | A（常量）/ D（后果） |
| 最可能的一条 | 这两个任务在 navv36 上**从未被调度过**（真机卡：`awayktcb=4 awayktlive=0 awaywdpoll=0`），navv37 把优先级降到 120/125 后它们**首次真正执行**；`nova_wd_task` 的第一条语句就是 `nova_wd_tick()`，而它的第一笔 I/O 是 `nova_card_present()` → 两次 `p_fopen()`。此时 `entry()` 仍跑在**持锁 0x19** 的卡挂载工作体里（`lock(0x19)@0x0407CF88` … `unlock(0x19)@0x0407D15A`，载荷调用点 `0x0407D030`）。 | A（结构）/ I（后果） |
| 为什么永远没有 `when=install` | 唯一写 `when=install` 的 `log_entry()` 在 `0xa13648`；`nova_wd_start()` 在 `0xa1363c`，只隔 3 条指令。新任务在 `acre_tsk()` 返回时就把当前任务顶掉 → 永远走不到 `0xa13648`。 | A（地址）/ D |
| 为什么离线 unicorn 抓不到 | 桩把 `acre_tsk()` 变成"记录 T_CTSK + 返回假 id"，任务体**永不执行**；`dly_tsk` 是 `clock += r0`（`test_novahold_unicorn.py:267`）；没有调度器/互斥量/看门狗。**"优先级让某段代码第一次真正跑起来"这件事，模型里根本不存在。** | A（桩源码） |
| 下一版改哪一行 | `navv44/navanav.c:2947-2949`（`nova_wd_task` 的循环体）：把 `if (cfg.away) nova_wd_tick();` 挪到 `dly_tsk()` **之后**。详见 §3。 | — |

---

## 1. `entry()` + `install()` 的语义差异清单

### 1.1 方法（可复算）

| 步骤 | 脚本 | 干什么 |
|---|---|---|
| 读 ELF | `out/crashhunt/elfdis.py` | 自己解析 ELF32-LE 的 section/symtab，暴露 `read/u32/func_range` |
| 反汇编 + 字面量 | `out/crashhunt/gx9dis.py` | capstone Thumb；识别本工程 `-fPIC` 的 `ldr Rt,[pc,#imm] ; add Rt,pc` 双指令惯用法（字面量存的是 `target - pc_of_add - 4`），把 GOT 解引用也解出来 |
| 写点 | `out/crashhunt/xw.py` | 对函数体做线性抽象解释（`movw/movt`、`add/sub #imm`、`ldr [pc]`、`ldr [reg]`、GOT 解引用），在每条 `bl/blx` 上解出 `r0..r3`，在每条 `str/strb/strh/strd` 上解出目标地址 |
| 调用图 | `out/crashhunt/walk.py` | 从 `entry` 出发跟**直接 bl + `b/b.w` 尾调用**，列出函数级"固件写 / 固件调用"清单 |
| 常量定位 | `out/crashhunt/webscan.py` | 逐函数扫 `movw/movt` 常量对，回答"某个固件地址在哪几个函数里被写" |
| 逐指令 diff | `out/crashhunt/fdiff.py` | 两个 ELF 里同名函数的规范化 diff（函数内部分支归一成 `<int>`，外部调用归一成符号名） |

> 说明：本工程是 `-fPIC`，同一个源函数在不同版本里的**字面量池地址**必然不同。所以所有 diff 都先把
> 字面量解成**目标地址**再比 —— 只有目标地址相同才算"语义相同"。

### 1.2 `install()`：逐指令等价（A）

| 版本 | 符号地址 | 字节数 | `movw/movt` 常量 | 固件写 |
|---|---|---|---|---|
| navv36 | `0x00a15540` | 660 | `0x0480A442` / `0x03E9F098` / `0x03E9F000` / `0x07DF5BFC` / `0x047F420A` | `0x0480A442`、`0x03E9F098` |
| navv41 | `0x00a1585c` | 660 | 同上 | 同上 |
| navv43 | `0x00a15bdc` | 660 | 同上 | 同上 |
| navv44 | `0x00a15be4` | 660 | 同上 | 同上 |

`python out/crashhunt/fdiff.py port/gx9/navv36/out/navv36.elf port/gx9/navv44/out/navv44.elf install`
的**全部**差异只有 4 类：3 个 `ldr` 的 `pool->` 目标（GOT 槽随布局移动）、3 个函数内分支显示 `<int>`、
最后 6 行是字面量池被当成指令反汇编的尾巴。**函数体本身零差异**。navv41、navv43 同样。

=> **`install()` 不是差异点**。它做的两件事（把 `0x0480A442` 改成 B.W 指向本次桩、把桩写进
`0x03E9F098`）在能用的 navv36 上一模一样地发生。

### 1.3 `entry()`：调用集合的精确差（A）

`entry()` 大小：navv36 = `0x00a13008`+1460 B（到 `0x00a135bc`）；navv41 = 1726 B；navv43/44 = 1750 B（到 `0x00a136de`）。

用 `calldump.py` 把每个版本的**直接调用集合**取出来做 `comm`：

```
$ comm -13 c36.txt c44.txt      # navv44 有、navv36 没有的调用
film_look_get
log_path_select
lut3d_card_reload
lut3d_look_apply
nav_card_settle
osd_off_install_menu
osd_off_menu_switches

$ comm -23 c36.txt c44.txt      # navv36 有、navv44 没有的调用
(空)
```

三个会崩的版本（41/43/44）**共同**多出来的只有 6 个：

| 新增调用 | navv44 里的调用点 | 干什么 | 会不会写固件 |
|---|---|---|---|
| `log_path_select` | `0xa13070` | 卡上日志路径轮转 + `boot#N` | 只写卡 |
| `lut3d_card_ok`（多出 2 次调用） | `0xa130f4`、`0xa1311c` | 读卡上 LUT 表 | 不写 |
| `lut3d_card_reload` | `0xa1310a` | 重读卡 | 不写 |
| `film_look_get` | `0xa135a2` | 读 `a:\NOVAUI.CFG` 的胶卷档 | 不写 |
| `lut3d_look_apply` | `0xa135b2` | LUT 梯子第 2 档 | 只写本载荷 packing 缓冲 |
| `osd_off_install_menu` / `osd_off_menu_switches` | `0xa134dc` / `0xa134ee` | 菜单期 OSD 补丁 | 写 `0x0407F9AA` 等（同 navv36） |

`nav_card_settle` **只在 navv43/44 有**（navv41 没有）：

```
$ comm -13 c36.txt c41.txt
film_look_get  log_path_select  lut3d_card_reload  lut3d_look_apply
osd_off_install_menu  osd_off_menu_switches
```

> **这条顺带证伪了 `reports/navv44-2026-12-13.md` §0 的根因结论。** 那份报告把根因定为
> `nav_card_settle()` 里"睡掉剩下的 4 秒"。但 **navv41 的 `entry()` 里根本没有 `nav_card_settle`**
> （它是 navv43 才引入的），而 navv41 真机同样崩。所以"等卡门"不是必要条件，该结论必须撤回。

### 1.4 窗口内到底执行了什么（settle 返回 → `install()` 返回）

| 版本 | settle 调用点 | 窗口内容（按地址顺序） | install 调用点 |
|---|---|---|---|
| navv36 | `0xa13296`：`ldr r0,[r6,#0xc]`（= `cfg.settle_ms`）→ `blx r7`（`dly_tsk`） | `rec_load` `0xa132a4` · `probe_run` `0xa13300` · `p_ticks` `0xa13308` | `0xa13310` |
| navv44 | `0xa132f2`：同样 `ldr r0,[r6,#0xc]` → `blx r7` | `rec_load` `0xa13300` · `probe_run` `0xa1335e` · `p_ticks` `0xa13366` | `0xa1336e` |

**逐条对过：这 4 个调用两边一模一样，顺序一样，实参一样**（`rec_load(0x07F98248, &r)`、`probe_run(&r)`、
`p_ticks()`、`install()`）。窗口内**没有任何固件写**：

```
$ python out/crashhunt/xw.py port/gx9/navv44/out/navv44.elf 0x00a13008 0x00a136de
## stores that leave our RAM
(空)
```

`entry()` 613 条指令里，一条 `str/strb/strh` 的基址都没有解析到载荷 RAM 以外。所有对固件的写都发生在
薄封装里 —— `p_poke32` = `str r1,[r0]`（`0xa26f6a`）、`p_poke8/16`（`0xa26f72/0xa26f6e`）、
`gx9_code_write`（`0xa20154`，内部 `bl p_poke8` @`0xa20182`），再往上才是 `install()` 之类。

> 所以任务书里"列出 navv44 在 settle 之后、`install()` 返回之前所有写非自己 RAM 的指令"这条，
> **答案是空集**。这也正是本报告的核心否证：**它不是一条写指令**。

### 1.5 全 `entry()` 线程路径的固件写目标集合：四版**完全相同**（A）

`webscan.py` 用**逐函数**反汇编（起点 = 函数符号地址，长度 = `st_size`，避免整镜像线性扫描
被字面量池带偏）扫每个函数体里的 `movw/movt` 常量对，把 12 个固件写目标逐个定位：

```
$ python out/crashhunt/webscan.py port/gx9/navv{36,41,43,44}/out/navv*.elf
target     what                         navv36              navv41              navv43              navv44
0x03E9F098 stub slot (.stubh)           install             install             install             install
0x03E9F0C8 OSDOFF visibility trampoline cache_sync          cache_sync          cache_sync          cache_sync
0x03E9F0E4 MUTEKEY2 slot                mute_key2_install   mute_key2_install   mute_key2_install   mute_key2_install
0x03E9F0EC LUT relay slot               lut3d_hook_install  lut3d_hook_install  lut3d_hook_install  lut3d_hook_install
0x03F6D5B4 UI recv hook                 idgate_check        idgate_check        idgate_check        idgate_check
0x0403F31E LUT apply branch             lut3d_hook_install  lut3d_hook_install  lut3d_hook_install  lut3d_hook_install
0x0403F7B6 LUT staging branch           lut3d_hook_install  lut3d_hook_install  lut3d_hook_install  lut3d_hook_install
0x0407F9AA visibility applier           nova_release_run    install_mode        install_mode        install_mode
0x041B4EE4 MUTEKEY1 site                mute_key_release    mute_key_release    mute_key_release    mute_key_release
0x041B5C2C MUTEKEY2 site               idgate_check        idgate_check        idgate_check        idgate_check
0x04758020 UI word                      ui_install          ui_install          ui_install          ui_install
0x0480A442 display funnel B.W           idgate_check        idgate_check        idgate_check        idgate_check
```

（`webscan.py` 每行只打第一个持有者；`install` / `log_emit`、`osd_off_install` / `install_mode` 这类
"同一常量出现在多个函数"的情况见脚本输出。）

再把 `walk.py` 沿 `entry()` 的直接调用图（含 `b/b.w` 尾调用）取到的 **`p_poke*` / `gx9_code_write`
的 arg0** 并起来，也是同一组地址：
`0x03E9F098`、`0x03E9F0C8`、`0x03E9F0E4`、`0x03E9F0EC`、`0x03F6D5B4`、`0x0403F31E`、`0x0403F7B6`、
`0x0407F9AA`、`0x041B4EE4`、`0x041B5C2C`、`0x04758020`、`0x0480A442`
（`walk.py` 另会打出 `0x00000004/6/8` 三条，是 `restore_sections()` 的 `p_poke8/16/32` 实参基址
来自未解析的表指针，**不是真地址**，列在这里以示不隐藏）。

**结论：navv41/43/44 在固件里能写的每一个字节，navv36 也都能写；一个新增目标都没有。
从"写哪里"这个维度看，四版是同一个集合。** 所以"install 之后多写坏了某个固件结构"
这个方向，**在地址层面没有任何立锥之地**。

### 1.6 唯一不进地址表的差异：`acre_tsk()` 的 `itskpri`

| | navv36 | navv41 | navv43 | navv44 |
|---|---|---|---|---|
| `away_kp_task` 的 `itskpri` | **210** `0xd2`<br>`mov.w lr,#0xd2` @`0x00a15820` | **120** `0x78`<br>`mov.w lr,#0x78` @`0x00a15b3c` | 120 @`0x00a15ebc` | 120 @`0x00a15ec4` |
| `nova_wd_task` 的 `itskpri` | **200** `0xc8`<br>`mov.w lr,#0xc8` @`0x00a15928` | **125** `0x7d`（AWAY）<br>`movs r6,#0x7d` @`0x00a15c6e`<br>`moveq r6,#0xc8` @`0x00a15c74` | `0x00a15fee` / `0x00a15ff4` | `0x00a15ff6` / `0x00a15ffc` |
| 对应源码 | `navanav.c:406` `AWAY_KP_PRIO 210`；`:2315` `wd_ct.itskpri = 200;` | `:420` `AWAY_KP_PRIO 120`；`:424` `EXIT_WD_PRIO 125u`；`:2965` `wd_ct.itskpri = cfg.away ? EXIT_WD_PRIO : 200u;` | 同 | 同 |

`away_kp_start` 的 T_CTSK 装配（两版同样 50 条指令，只有这一个立即数不同）：

```
00a15ec0: 4ff4806c   mov.w  ip, #0x400        ; stksz = 1024
00a15ec4: 4ff0780e   mov.w  lr, #0x78         ; <-- itskpri = 120   (navv36 @0xa15820 是 #0xd2 = 210)
00a15ec8:          ldr    r4,[pc..]           ; task = away_kp_task
00a15ed0: c0e90032   strd   r3, r2, [r0]      ; tskatr=2(TA_ACT), exinf=0
00a15ed4: c0e9024e   strd   r4, lr, [r0,#8]   ; task, itskpri
00a15ed8: c0e904c1   strd   ip, r1, [r0,#0x10]; stksz, stk
00a15edc: 42f62101   movw   r1, #0x2821
00a15ee0: c0f2fc31   movt   r1, #0x3fc       ; r1 = 0x03FC2820|1 = acre_tsk
00a15ee4: 8847       blx    r1
```

`nova_wd_start` 的同一字段（navv44）：

```
00a15fee: 4ff4805c   mov.w  ip, #0x1000        ; stksz = 4096
00a15ff2: d4f80821   ldr.w  r2,[r4,#0x108]    ; r2 = cfg.away
00a15ff6: 7d26       movs   r6, #0x7d          ; r6 = 125
00a15ff8: 002a       cmp    r2, #0
00a15ffa: 08bf       it     eq
00a15ffc: c826       moveq  r6, #0xc8          ; r6 = 200 （AWAY=0 保持 navv36 的值）
00a16006: 82e84210   stm.w  r2, {r1, r6, ip}   ; task, itskpri, stksz
00a1600a: 4561       str    r5, [r0, #0x14]    ; stk
00a16014: 8847       blx    r1                 ; acre_tsk
```

固件侧对 `itskpri` 的处理（`out/gx9_dec/03_program.bin`）：

```
03fc2830: 2069       ldr    r0,[r4,#0x10]      ; pk->stksz
03fc2832: c828       cmp    r0,#0xc8           ; 必须 >= 200
03fc2834: 04d3       blo    err
03fc2836: e068       ldr    r0,[r4,#0xc]       ; pk->itskpri
03fc2838: 401e       subs   r0,#1
03fc283a: b0f5ff7f   cmp.w  r0,#0x1fe         ; 1 <= itskpri <= 511
03fc283e: 02d9       bls    ok
03fc2840: 0846       mov    r0,r1              ; 否则返回 E_PAR = -17 (mvn r0,#0x10)
```

TCB 在 `0x061FDC00 + (id-1)*0x144`；`itskpri` 落 `TCB+0xDC`（`0x03fc2a60 ldr r0,[r5,#0xc]` /
`0x03fc2a62 str r0,[r4,#0xc]`，此时 `r4 = TCB+0xD0`），并再存一份到 `TCB+0xF0`；
`'THRD'` 由 `0x03fa31d2 str r0,[r4]` 写入；激活走 `0x03FA3158`。
**=> 210 与 120 都合法，内核不会因为优先级拒绝，只会因为"调度器到底会不会轮到它"而不同。**

### 1.7 三个重点怀疑对象：点名排除 / 确认

| 怀疑对象 | 结论 | 证据 |
|---|---|---|
| `osd_off_install()` / 可见性 applier 在 `OSDMENU=0` 时真的没装吗？ | **真的没装** | `0xa134c2: ldr.w r0,[r6,#0x108]`（`cfg.away`）→ `cmp #0` → `0xa134ca: ldrne.w r0,[r6,#0x90]`（`cfg.osdmenu`）→ `cmpne #0` → `0xa134d0: beq 0xa134f6`（跳过）。`cfg.osdmenu==0` 时 `0xa134dc bl osd_off_install_menu` **不执行**。 |
| `lut3d_init()` / `lut3d_card_ok()` / `lut3d_look_apply()` 读卡与 section 写 | **不写固件**，只写本载荷 packing 缓冲 | `lut3d_menu_apply` 的两版是 **98 条指令逐条相同**（`fdiff.py`）。它 → `lut3d_apply_packed`(`0xa244a8`, 24 条) → 只对 `r0+0xC..0xB70` 与 `r0+4..0xB` 做 `str/strb`，`r0` 来自 `0xa566e8` 的表（本载荷 `.data`）；函数尾 `b.w 0xa24440` 也是对 `r0+0xB70` 写 4 个字节后 `bx lr`。**全程没有固件调用、没有 `p_poke`。** |
| 三档 arm 的 `lut3d_menu_apply(1,0)`（rung 0） | **不是新的写**，而且 navv36 也写了同一套 | 三档的守卫在 `0xa13586..0xa13598`：`cfg.away` 或 `cfg.lutarm`（`[r6,#0x108]` 与 `[r6,#0x140]` 取或）、`!cfg.lutprobe`（`[r6,#0xe0]`）、`st.lutinst`（`[r5,#0x19c]`）。三档最终都进同一个 `lut3d_menu_apply`（`0xa24be4`），**该函数在两版逐条相同**。navv36 在 `0xa134ee` 也调它。 |
| `film_look_get()` 读 `NOVAUI.CFG` | 只读一个卡文件 | `0xa135a2 bl film_look_get`；函数体只做 `p_fopen/p_file_read`。navv36 在同一条路径上已经读过 `NOVALUT.BIN`（`lut3d_card_ok`）。 |
| 看门狗任务在 install 之后立刻跑 | **成立，这是本章唯一活下来的可疑项** | 见 §2。 |
| 任务优先级 120/125 | **成立，且是"让看门狗第一次真正跑起来"的那个开关** | §1.6 + §2。 |

---

## 2. 最可能的一条

### 2.1 机制链（每一步都有地址/指令）

**第 1 步（A）**：`nova_wd_start()` 是 `entry()` 里**倒数第二个**调用，紧贴唯一的 `when=install` 写入点：

```
00a13628: d5f8fc00   ldr.w  r0,[r5,#0xfc]      ; r5 = &st ; st+0xFC = st.done
00a1362c: 90b1       cbz    r0, #0xa13654       ; done==0 -> 进入 "if (!st.done){...}"
...
00a13634: d6f8fc00   ldr.w  r0,[r6,#0xfc]      ; r6 = &cfg ; cfg+0xFC = cfg.exitwatch
00a13638: 0028       cmp    r0, #0
00a1363a: 18bf       it     ne
00a1363c: 02f0c8fc   blne   #0xa15fd0           ; <-- nova_wd_start()
00a13640: d5f8fc00   ldr.w  r0,[r5,#0xfc]
00a13644: 0028       cmp    r0, #0
00a13646: 08bf       it     eq
00a13648: 02f014f9   bleq   #0xa15874           ; <-- log_entry()：唯一写 when=install 的地方
```

`0xa1363c` 到 `0xa13648` **只隔 3 条指令**。`acre_tsk()` 一返回，新任务就绪；它只要优先级比当前任务高，
内核就在 `acre_tsk()` 返回前把 CPU 换过去 —— `entry()` 永远走不到 `0xa13648`。

**第 2 步（A）**：新任务的第一条语句就是"干活"，不是"睡觉"：

```
===== nova_wd_task @ 00a1a9e0 =====
00a1a9ec: d4f80801   ldr.w  r0,[r4,#0x108]    ; cfg.away
00a1a9f0: 0028       cmp    r0, #0
00a1a9f2: 18bf       it     ne
00a1a9f4: f8f704ff   blne   #0xa13800          ; <-- nova_wd_tick()，在第一次 dly_tsk 之前
...
00a1aa06: a847       blx    r5                 ; dly_tsk(10)
```

（对应源码 `navanav.c:2947`，navv37 的 "defect 1" 改动：把 tick 挪到 sleep 之前。）

**第 3 步（A）**：`nova_wd_tick()`（`0x00a13800`）的第一笔 I/O 是 SD 卡，而且**第一拍必进**：

```
00a13806: bl   #0xa26f54            ; p_ticks()
00a13846: bl   #0xa1f364            ; osd_off_menu_hide()   ← 只有 st.osdmenu && st.osdpending 才来
00a1384c: bl   #0xa1f444            ; osd_off_menu_show()
00a138d0: bl   #0xa1f4d4            ; osd_off_plane_fix()   ← 只有 st.osdoff/st.osdon 才来
00a1391c: bl   #0xa26f5e            ; p_peek32(cfg.keyaddr) ← 只有 cfg.away && cfg.keyaddr 才来
00a13922: d6f88c01  ldr.w r0,[r6,#0x18c]   ; r0 = st.wdnext
00a13926: d6f8a091  ldr.w sb,[r6,#0x1a0]   ; sb = st.last_hook
00a13938: 08b1      cbz   r0,#0xa1393e       ; <-- st.wdnext == 0 ⇒ 不判时间，直接进
00a1393a: 201a      subs  r0,r4,r0
00a1393c: 21d4      bmi   #0xa13982          ; 未到期 ⇒ 跳过卡探测
00a1393e: 04f5fa60  add.w r0,r4,#0x7d0       ; now + 2000 ms（EXIT_WD_PROBE_MS）
00a13942: c6f88c01  str.w r0,[r6,#0x18c]     ; st.wdnext = 下一拍
00a13946: 00f0f3f8  bl    #0xa13b30          ; <-- nova_card_present()：第一次 tick 必定走到
```

`nova_card_present()`（`0x00a13b30`，19 条）= 两次 `p_fopen` + 一次 `p_fclose`：

```
00a13b36: bl #0xa27014   ; p_fopen("a:\NOVAHOLD.CFG")
00a13b40: bl #0xa27014   ; p_fopen("a:\GX9LDR.BIN")
00a13b4c: bl #0xa2708c   ; p_fclose()
```

`p_fopen` → 固件 `fs_open`（`0x04209A2C`）；`fs_open` 的 worker 里有**取锁/放锁**：

```
0417877e: ldr.w sl,[pc,#0x4c4]  ; [0x04178C44] = 0x0432814C（每驱动的锁 id 表）
04178782: ldr.w r0,[sl,r0,lsl #2]
04178786: bl    #0x41B1DAC      ; <-- lock(id)
04178804: bl    #0x41B4C74      ; <-- unlock(id)
```

（这段之后还有 `0xa13a66 bleq away_beacon_write` —— 若 `st.away_bcn` 仍为 1（`boot_beacon_write()`
在 `0xa13086` 置的），第一拍还会再写一次卡。）

**第 4 步（A）**：此刻 `entry()` 正跑在持锁 0x19 的卡挂载工作体里：

```
0407cf84: ldr  r0,[pc,#0x68]   ; &M1
0407cf86: ldr  r0,[r0]         ; M1 = *(0x0458FC6C) = 0x19
0407cf88: bl   #0x41B1DAC      ; <-- lock(0x19)
0407cf8c: ldr  r4,[pc,#0x68]   ; &M2
0407cf90: bl   #0x41B1DAC      ; <-- lock(0x1A)
...
0407cfa6: bl   #0x41B4C74      ; unlock(0x1A) 已经放掉
...
0407d030: bl   #0x0407C8EE     ; <-- 1.53 桩就在这里，载荷 entry() 从这里进
...
0407d154: ldr  r0,[pc,#0x29c]  ; [0x0407D3F4] = 0x0458FC6C（已逐字节读出）
0407d15a: bl   #0x41B4C74      ; <-- unlock(0x19)，在这一行之后才放
```

逐字节核对：`u32(0x0458FC6C) = 0x00000019`、`u32(0x0458FC70) = 0x0000001A`、
`u32(0x0407D3F4) = 0x0458FC6C`。

**=> 载荷的 `acre_tsk()` 与任何被它唤醒的任务体，都发生在 `lock(0x19)` 与 `unlock(0x19)` 之间。**

**第 5 步（A，来自既有真机卡）**：在 navv36 的 210/200 上，这两个任务**从未执行过**。
`out/hwlog-2026-12-13-NOVAHOLD.log`（navv36，`gxld=0x00042A28`）：

```
awaykptask=235 awaykpset=1 awayktcb=4 awayktlive=0 awayktask=0 awaywdpoll=0 ...
```

`awayktcb=4` = "内核记录里确实是我们的任务"（`task_tcb_state()` 的 PASS 值），
`awayktlive=0 / awayktask=0` = **一次循环都没跑**，`awaywdpoll=0` = 看门狗一拍都没 tick。
也就是说：`away_kp_task` 与 `nova_wd_task` 的函数体，在 navv22…navv36 的所有飞行里**都是死代码**。

**=> navv37 之后（含 41/43/44），它们第一次真正上台执行。而它们第一次执行的位置，
正是 `log_entry()` 前 3 条指令、且持有 0x19 的卡挂载工作体里面。**

### 2.2 为什么这正好解释"永远没有 `when=install` / `when=final`"

| 观测 | 解释 |
|---|---|
| 有 `when=boot`（`t_boot_ms≈800`） | `boot_beacon_write()` 在 `0xa13086`，远在 gates 与 settle 之前 |
| 没有 `when=install` | 唯一写它的 `log_entry()` 在 `0xa13648`；死点在 `0xa1363c`～`0xa13648` 之间 |
| 没有 `when=final` | `log_final()` 只在释放路径上调，根本到不了 |
| 崩的时刻 ≈ `t_boot + SETTLE` | `acre_tsk` 就在 `dly_tsk(cfg.settle_ms)`（`0xa132f2`）之后几十条指令处；`SETTLE` 从 3000 改成 1200，死点跟着提前 1800 ms |
| `OSDMENU=1→0` 仍崩 | 菜单期 OSD 补丁在 `0xa134dc`，其守卫是 `cfg.away && cfg.osdmenu && !st.osdoff`（§1.7 已逐指令确认 `OSDMENU=0` 时这条 `beq` 跳过）；会话级 `OSDOFF` 补丁在 `0xa1349c`，与看门狗第一拍无关。两条都被排除 |
| `LUTPRE=1→0` 大概率无效 | `LUTPRE` 只在 `0xa1361e` 那个回滚分支上用；死点在此之前 |

### 2.3 为什么离线 unicorn 抓不到（结构性盲区，不是"没测到"）

| 真机上的东西 | unicorn harness 里的东西 | 后果 |
|---|---|---|
| `acre_tsk()` 建任务 + 调度器按优先级切换 | `navv43_harness.py:10-13`：**记录 T_CTSK、返回假 id**。任务体永不执行 | "优先级 120 会不会把当前任务顶掉" 这个问题在模型里**不存在** |
| `dly_tsk()` 让出 CPU、其他任务得以运行 | `test_novahold_unicorn.py:267`：`self.clock += uc.reg_read(UC_ARM_REG_R0)` | 阻塞 = 一次整数加法；没有时间片、没有抢占 |
| `lock(0x19)` 被挂载工作体持有 | 没有互斥量模型；`fs_open` 是直接读写 `self.files` 的 Python 字典 | "持锁时被高优先级任务打断"这个状态无法表达 |
| 看门狗复位 | 没有看门狗 | 崩溃表现为"仿真跑完了"，而不是"复位" |
| `p_peek32(0x062191A8)` 真寄存器 | 一块映射好的普通内存 | MMIO 时序/域问题不可见 |

`navv44` 报告 §3.2 B 组量到的 `filmpend=0 filmapply=0 wdruns=0`（`nova_wd_tick()` 一次都没跑），
**恰恰是模型的盲区本身**，不能当作"这段代码在真机上无害"的证据。同一句话反过来说：
navv36 真机卡上的 `awaywdpoll=0` 与离线结果一致，正说明这个桩"把活的任务也模拟成死的"。

### 2.4 未证（必须上机才能定，不许在这里编）

| 未证项 | 缺什么 |
|---|---|
| `fs_open` 取的那把锁，id 是不是就是 0x19 | `fs_open` 的锁 id 来自表 `0x0432814C`（`0x0417877e ldr.w sl,[pc,#0x4c4]` → `[0x04178C44]=0x0432814C`，再 `[sl, drive*4]`）。要判它等于 0x19，需要一份含 `0x0432814C` 的**真机 RAM dump**，仓库里没有 |
| 到底是 `nova_wd_task`（125）还是 `away_kp_task`（120）先致命 | 前者第一拍做 SD I/O；后者只做 `p_ticks()` + `p_peek32(keyaddr)`（`0xa1a8f0..0xa1a910`）。按"谁有 I/O"排序是看门狗，但 `away_kp_task` 先被创建（`0xa13438` vs `0xa1363c`），不能排除 |
| 相机复位是看门狗超时还是别的 | 没有相机侧 WDT 超时值；"黑屏 + 震动 + 回固件界面"只是现象 |
| 120 会不会抢走显示任务 | 相机自身任务的优先级从未读到过（TCB 在 RAM，无 dump）。能证的只有：Muyky 工程用 **120** 起一个长期后台任务（`out/muyky-audit/src/poc/gx9_ldr.c:1563-1573`，`pk.itskpri = 120u`），**但它是在 `gx9_cold_init_once()` 里起的**（`:1594-1601`，注释写明"on first button press after USB RAM upload"），**不是在持 0x19 的挂载回调里**。所以 120 是"可调度"的证据，**不是"在挂载回调里安全"的证据** |

---

## 3. 一个"只改一处"的候选

### 3.1 改哪一行

文件：`port/gx9/navv44/navanav.c`（下一版从 navv44 复制）
位置：`nova_wd_task()` 的循环体，**第 2947～2949 行**

现在：

```c
    for (;;) {
        if (cfg.away) nova_wd_tick();                                  /* :2947  navv37 的改动 */
        dly_tsk(cfg.away ? EXIT_WD_TICK_MS_AWAY : EXIT_WD_TICK_MS);    /* :2948 */
        if (!cfg.away) nova_wd_tick();                                 /* :2949 */
    }
```

改成（**只动 AWAY 那一路，AWAY=0 的指令序列逐字不变**）：

```c
    for (;;) {
        dly_tsk(cfg.away ? EXIT_WD_TICK_MS_AWAY : EXIT_WD_TICK_MS);    /* :2948  先让出 */
        nova_wd_tick();                                                /* :2949  再干活 */
    }
```

等价于回到 navv36 的循环顺序（navv36 是 `dly_tsk` 然后 `nova_wd_tick`），只保留 navv37 的
"10 ms 周期 + 无条件采样"其余部分。

### 3.2 为什么这能避开

- 任务被 `acre_tsk()` 创建后，**第一次调度只做一件事**：`dly_tsk(10)`。这一条 `blx` 就会把控制权交回，
  挂载工作体从 `0x0407D030` 继续往下跑。
- 从 `0x0407D030` 到 `unlock(0x19)@0x0407D15A` 只剩 `0x12A` 字节（≤ 300 条指令）的收尾，
  中间没有等待卡的地方；`entry()` 也会先返回（`0xa13648 log_entry()` → `0xa13650 pop`）。
- 10 ms 之后看门狗醒来做第一拍时，`0x19` 早已释放，`fs_open` 取锁不再和挂载工作体相撞。
  （10 ms 对 ≤300 条指令 + 一次 `log_entry` 卡写是很大的余量；如果求稳，第一次可以睡
  `250u`，但那会让 AWAY 首拍的采样晚 250 ms，见 §3.3 的取舍。）
- 关键点：**它不改优先级**。所以这一版是一张干净的**单变量卡** —— 如果崩，
  就直接证明"不是看门狗第一拍"，排查方向立刻收敛到 `away_kp_task`。

### 3.3 代价（必须写在卡上，别骗自己）

navv37 引入"先干活"的**唯一**目的是把"任务被创建但从未被调度"和"被调度但卡在 `dly_tsk`"
区分开。改成先睡，`wdruns=` 又会退回"0 两种含义"。要同时保住诊断性，请**再加一行**
（那就不是"只改一处"了，所以单列为选项 3-b）：

```c
        st.wd_booted = 1u;    /* 新字段，log 里打 wdboot= ；在 dly_tsk 之前 */
```

### 3.4 下一张卡怎么判读（可证伪）

| 现象 | 结论 |
|---|---|
| 出现 `when=install` 且 `wdruns>0`，相机不复位 | 假设成立：就是看门狗第一拍在持 0x19 时做卡 I/O |
| 仍然复位，且**仍无** `when=install` | 死点在 `0xa1363c` 之前 —— 下一个嫌疑人 `away_kp_start()`（`0xa13438`，pri 120）。把 §3.1 的改法同样用到 `away_kp_task`（`navanav.c:3085-3088`，把 `away_kp_sample()` 挪到 `dly_tsk()` 之后） |
| 出现 `when=install`，但之后 2～4 s 复位 | 死点已经挪到 `log_entry()` 之后 → 说明问题不在 `acre_tsk` 这一刻，而在任务**持续运行**里（这时再看 `cfg.keyaddr` 的 MMIO 读 / `osd_off_plane_fix()`） |

---

## 4. 如果确认是"优先级 120/125 抢了任务"，安全的替代

### 4.1 先把证据边界说清

- **能证的**：210/200 → 从未被调度（真机 `awaywdpoll=0 awayktlive=0`，A）；
  120 是 Muyky 工程用过的、**在冷启动按键上下文里**可用的值（A，`out/muyky-audit/src/poc/gx9_ldr.c:1563`）。
- **未证的**：相机自身任务（UI/显示/媒体）的优先级一个都不知道（TCB 在 RAM，无 dump）。
  所以"120 抢了显示任务"这句话**目前没有地址能支撑**，只能作为待验证假设。

### 4.2 三个候选，按风险从低到高

| # | 方案 | 改法 | 优点 | 风险 |
|---|---|---|---|---|
| **A** | **不降优先级，改"创建时机"**（推荐先试） | `navanav.c:5640` 的 `if (!st.done && cfg.exitwatch) nova_wd_start();` 与 `:5463` 的 `if (cfg.away) away_kp_start();` 都不在 `entry()` 里建任务，改到**第一次 `hook_swap()` 交换**里建（那时 `entry()` 已返回，`0x19` 早释放） | 完全不碰优先级，也完全不碰"任务第一次跑的位置"；把"在挂载回调里建任务"这个前提直接拿掉 | 需要 `hook_swap` 里加一个一次性闩；如果 `entry()` 之后从未有过交换（纯 pass-through 卡），任务永远不建 —— 但那正好是"没人在看画面"的场景 |
| **B** | **抬到 180/190** | `:420` `AWAY_KP_PRIO 120→180`、`:424` `EXIT_WD_PRIO 125u→185u` | 改两个常量，最小 | **最可能无效**：185 仍在 200 那一侧，很可能又变成"从不被调度"（200/210 的证据）；而且在 120 与 200 之间**没有任何已知的边界**，等于拿卡去二分调度器阈值 |
| **C** | **保持 120/125，但把第一次动作推到 `entry()` 之后** | = §3 的改法 + §3.4 第二行的对称改法 | 保留优先级（保住"任务能被调度"这个已证结论），只把"第一次碰 I/O 的时刻"往后挪 | 只是把窗口错开，不是消除竞争；如果相机在 10 ms 内又做一个挂载事件，仍可能撞上 |

### 4.3 建议的单变量顺序

1. **C**（§3）——最便宜，且能一次性回答"是不是看门狗第一拍"。
2. 若 C 无效 → **A**（把创建挪出 `entry()`）。这条同时验证"挂载回调里 `acre_tsk`"这个前提本身。
3. 只有在 1、2 都无效时，才去动优先级数字（B），并且**一次只动一个任务**。

> 提醒一条与本报告无关但同样致命的：无论走哪条路，**`install()` 之前不要新增任何固件写**。
> §1.5 已经证明现有四版在"写哪里"上是同一个集合 —— 这是目前唯一还站得住的安全性质，别打破它。

---

## 5. 复算命令

```bash
cd /d/deepseek-harness/default-workspace/nova-gx9

# 1) install() 逐指令等价（36 vs 44 / 41 / 43）
python out/crashhunt/fdiff.py port/gx9/navv36/out/navv36.elf port/gx9/navv44/out/navv44.elf install
python out/crashhunt/fdiff.py port/gx9/navv36/out/navv36.elf port/gx9/navv41/out/navv41.elf install

# 2) entry() 的完整调用序列（含解出来的实参）
python out/crashhunt/calldump.py port/gx9/navv36/out/navv36.elf 0x00a13008 0x00a135bc > out/crashhunt/entry36.calls
python out/crashhunt/calldump.py port/gx9/navv44/out/navv44.elf 0x00a13008 0x00a136de > out/crashhunt/entry44.calls
awk '/^  0/{print $2}' out/crashhunt/entry36.calls | sort -u > out/crashhunt/c36.txt
awk '/^  0/{print $2}' out/crashhunt/entry44.calls | sort -u > out/crashhunt/c44.txt
comm -13 out/crashhunt/c36.txt out/crashhunt/c44.txt      # 44 多出的调用

# 3) entry() 全函数有没有"写非自己 RAM"的指令（答案：没有）
python out/crashhunt/xw.py port/gx9/navv44/out/navv44.elf 0x00a13008 0x00a136de

# 4) 载荷能写到的固件地址集合（四版逐函数扫 movw/movt 常量对 → 完全相同）
python out/crashhunt/webscan.py port/gx9/navv36/out/navv36.elf port/gx9/navv41/out/navv41.elf \
                              port/gx9/navv43/out/navv43.elf port/gx9/navv44/out/navv44.elf

# 4b) 从 entry 出发的实际写点（p_poke*/gx9_code_write 的 arg0）
python out/crashhunt/walk.py port/gx9/navv44/out/navv44.elf entry | grep -E 'WRITE|==='

# 5) 两个任务的 itskpri（0xd2/0xc8 vs 0x78/0x7d）
python out/crashhunt/gx9dis.py port/gx9/navv36/out/navv36.elf f:away_kp_start
python out/crashhunt/gx9dis.py port/gx9/navv44/out/navv44.elf f:away_kp_start
python out/crashhunt/gx9dis.py port/gx9/navv36/out/navv36.elf f:nova_wd_start
python out/crashhunt/gx9dis.py port/gx9/navv44/out/navv44.elf f:nova_wd_start

# 6) 挂载工作体的锁窗口 / 载荷调用点
python out/crashhunt/fwdis.py 0x0407cf78 0x220
python -c "import sys;sys.path.insert(0,'out/crashhunt');from fwdis import Fw;f=Fw();print(hex(f.u32(0x458fc6c)),hex(f.u32(0x458fc70)),hex(f.u32(0x407d3f4)))"

# 7) 固件 acre_tsk 的优先级校验 + TCB 布局
python out/crashhunt/fwdis.py 0x03fc2820 0x140
python out/crashhunt/fwdis.py 0x03fc2a24 0x1a0
```

脚本清单（全部只读，落 `out/crashhunt/`）：

| 文件 | 作用 |
|---|---|
| `elfdis.py` | ELF32-LE 解析 + capstone Thumb + `ldr[pc]/add pc` 双指令字面量解析 |
| `gx9dis.py` | 按符号/地址反汇编载荷，标注字面量与 GOT 目标 |
| `xw.py` | 线性抽象解释，解 `str` 目标地址与 `bl/blx` 的 `r0..r3` |
| `walk.py` | 从某符号出发的直接调用图（含 `b/b.w` 尾调用）+ "固件写 / 固件调用"清单 |
| `webscan.py` | 逐函数扫 `movw/movt` 常量对，回答"这个固件地址在哪个函数里被写" |
| `fdiff.py` | 两版同名函数的规范化逐指令 diff |
| `calldump.py` | 单个函数的调用序列（地址序，带实参） |
| `fwdis.py` | 从 `out/gx9_dec/03_program.bin` 按地址反汇编固件 |

---

## 6. 与既有报告的冲突（必须同步的勘误）

| 既有结论 | 本报告 | 依据 |
|---|---|---|
| `reports/navv44-2026-12-13.md` §0："根因 = `nav_card_settle()` 把剩下 4 秒一次睡掉" | **撤回**。`nav_card_settle` 是 navv43 才引入的，**navv41 没有它也一样崩** | `comm -13 c36.txt c41.txt`（§1.3） |
| `reports/navv44-2026-12-13.md` §3.2 B 组："B（navv41 三档 arm）、C（看门狗里做卡 I/O）在交付卡上行为为零，所以干净" | **C 的推理不能成立**：`wdruns=0` 是"unicorn 没有调度器"的直接结果，不是"真机上不会发生"。B 的结论（三档 arm 不改固件）本报告独立复核为**成立** | §1.7 + `navv43_harness.py:10-13` |
| "查一遍 navv44 有没有多写固件结构" 这个动作 | 做了，**答案是一个都没多**：12 个固件写目标四版全有，只是持有者的小函数改名了 | §1.5 |

**一句话**：navv41/43/44 与 navv36 在"写哪里"上完全一致，差异只在"**谁在什么时候被调度**"。
所以下一次改，请改**调度**，不要改**写**。
