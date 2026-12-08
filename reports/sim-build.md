# PC 模拟器：编译、运行与补丁逻辑验证（sim-build）

> 日期 2026-12-06 11:15（`out/sim/MANIFEST.txt` 的时间戳）· 范围：`port/gx9/sim/`、`out/sim/`、本文件 · **`repo/` 未改动**
> 结论：模拟器**在本机能编、能跑、能渲染 NOVA 主界面**；补丁里 **3 组纯逻辑（fwid / memmode / ramdump）共 52 项断言全部 PASS**。
> 台账对应 `_todo.json` 的 `T79`（验证路径 `port/gx9/sim/build-sim.sh` + 本文件）——本条只差 lead 关闭。

---

## 0. 一句话结论

| 问题 | 答案 |
|---|---|
| 能不能跑起来 | **能**。上游 `host/sim.c` 在本机（Windows 10 + MSYS + llvm-mingw clang 23.1.7）编译成功并渲染出 NOVA 主界面、胶片架、Video / Exposure / Interface / Tools 六个界面，见 `out/sim/screens/` |
| 验证了几条逻辑 | **3 组 / 52 项断言**：`fwid_detect()` 17 项、`memmode_live()`/`p_arena_free()` 8 项、`ramdump` 块表+CRC 27 项 |
| 产物 | `out/sim/bin/*.exe`（7 个）、`out/sim/screens/*.png`（14 张：两变体各 6 屏 + 2 张拼图）、`out/sim/logs/*.log`（12 份）、`out/sim/work/`（改写过的主机副本） |
| 还差什么 | 模拟器**不执行**这 7 个补丁（它替换掉的正是补丁所在的平台层）；31/32/33/34/35/romdesc 的 host 执行、NOVALUTS/NOVALANG 资源包、真机行为，都还没覆盖——见 §6 |

---

## 1. 怎么编

### 1.1 工具链现状（与任务描述不同的一点）

- 本机**没有**系统 `gcc`/`clang`/`cc`；`cc: command not found`。
- 项目自带的 `tools/env.sh` 把 `tools/llvm/bin` 加进 PATH，里面有 `cc.exe`（llvm-mingw，`clang version 23.1.7`，target `x86_64-w64-windows-gnu`）。
- clang 默认驱动会去找 `tools/llvm/bin/ld.lld`（一个 208 B 的 **shell 脚本**，Windows 无法 exec）→ 报 `Couldn't execute program 'ld.lld': Unknown error (0xC1)`。加 `-fuse-ld=lld.exe` 即可。
- `build-sim.sh` 因此**探测**编译器：`cc → clang → gcc`，每个先试裸调用、失败再试 `-fuse-ld=lld.exe`，成功才采用（本机命中 `cc` + `-fuse-ld=lld.exe`）。

### 1.2 相对上游脚本的三处必要改造（都不改 `repo/`）

1. **`host-stubs.c`（补链接符号）** —— 按 `LESSONS.md` 的做法：**保留** `readme_shots.py` 原 `SRC` 列表，只补 `feat.c` 从没被编进来的文件里引用的符号：
   `c24_fix_extra`（`expo.c`，注意它是**全局变量**不是函数）、`g9cs_current_crc` / `g9cs_file_crc` / `g9cs_restore`（`g9_camset.c`）、`nova_fs_ok` / `nova_card_events`（`fw.c`）。
   **没有**把 `expo.c`/`g9_camset.c`/`fw.c` 拉进编译（那会和 `sim.c`/`g9menu.c` 已有 stub 重复定义，且它们就是模拟器要替换掉的平台层）。
2. **`hostify.py`（x86 上化掉 ARM 内联汇编）** —— 源码里 `dmb ish` / `mcr p15,…` / clobber `"r0"` 在 AArch64 主机（LESSONS 作者那种机器）合法，在 x86_64 clang 直接报错：
   `invalid instruction mnemonic 'dmb'`、`unknown register name 'r0' in asm`。
   该脚本只替换 asm **模板字符串**并删掉 x86 不存在的 clobber 寄存器，语句结构（`for`/`if`/赋值）原样保留；**定义代码的 asm 块**（`disp_swap_tramp`、`fwdisp_stub`、`grain_stub`、`nv_fn_tramp`、`pstyle_tr2`）**不动**，避免删代码。本次快照：**8 个文件 19 处被改写，5 个 asm 代码块保持原样**（`out/sim/logs/hostify-gx9.log`）。
3. **`ppm2png.py`** —— 模拟器按设计只写 P6 PPM；用 Pillow 转 PNG 并拼一张 2×3 接触表（上游 `readme_shots.py` 也是这么做的）。

### 1.3 命令

```sh
cd nova-gx9
sh port/gx9/sim/build-sim.sh              # GX9 补丁树（build/gx9/tree）+ 逻辑测试 + 截图
sh port/gx9/sim/build-sim.sh --upstream   # 干净 repo/developer，只编模拟器（基线对照）
sh port/gx9/sim/build-sim.sh --all        # 两套都编（本次产物即 --all）
sh port/gx9/sim/build-sim.sh --src DIR    # 任意已准备好的树
```

脚本做的事：把 `src/ sdk/ host/ build.sh` 快照到 `out/sim/work/<变体>/` → 查补丁标记 → 必要时把 **36-ramdump** 应用到**快照**（`build/gx9/tree` 本身没动）→ `hostify.py` → 编译 → 跑 6 个界面 → 转 PNG → 编 5 个 host 测试并执行 → 写 `out/sim/MANIFEST.txt`。

### 1.4 源码快照确实是"补丁后的"

`out/sim/logs/patch-status-gx9.log`（每次构建重写）逐条 grep 补丁独有的标识符：

| 补丁 | 标记（文件: 标识符） | 结果 |
|---|---|---|
| 20-memmode-semantics | `src/fw.c: GX9_MEMMODE_WORD` | present |
| 30-fwid-gx9 | `src/fwid.h: FWID_GX9_ID` | present |
| 31-unhook-gx9 | `src/unhook.h: UNHOOK_GX9_TAB` | present |
| 32-fwdisp-gx9 | `src/fwdisp.c: FWDISP_GX9` | present |
| 33-tcb-gx9 | `src/unhook.h: TCB_STRIDE` | present |
| 34-boot-blockers | `src/fw.c: KEY_WORD_GX9` | present |
| 35-gx9-only-guard | `src/unhook_tab.inc: NOVA_GX9_TARGET_ONLY` | present |
| pstyle_romdesc_gx9 | `src/pstyle.c: PS_DESC_TABLE` | present（该标识符上游也有，只作参考） |
| 36-ramdump | `src/ramdump.c: RAMDUMP_PLAN` | 树里**没有** → 由 `build-sim.sh` 应用到**快照**，日志记 `applied into the snapshot (src/ramdump.c + fw.c call)` |

---

## 2. 产物

`out/sim/`（`MANIFEST.txt` 是自动生成的清单，含 sha256 前 16 位）：

| 文件 | 大小 | 说明 |
|---|---|---|
| `bin/sim-gx9.exe` | 824,832 B | 由**补丁树**编出的模拟器（sha256 见 `MANIFEST.txt`；PE 头带时间戳，每次构建都不同） |
| `bin/sim-upstream.exe` | 824,832 B | 由干净 `repo/developer` 编出，基线对照 |
| `bin/fwid-test-m15.exe` / `-m12` / `-m13` | 57,856 / 58,368 B | `fwid_detect()` 三个模型分支（头文件按 `FWID_MODEL` 编三次，因为一个 `#if` 只读一个家族的站点） |
| `bin/memmode-test.exe` | 83,968 B | 链接**真实 `src/fw.c` 目标文件**，调 `p_arena_free()` |
| `bin/ramdump-test.exe` | 74,752 B | 链接**真实 `src/ramdump.c`**（`RAMDUMP_HOST_TEST` + `ramdump_set_plat` 主机接口） |
| `screens/gx9-*.png`、`upstream-*.png` | 29–47 KB/张 | home / film-shelf / video / exposure / interface / tools，均 720×480 |
| `screens/*-contact-sheet.png` | 203,242 B | 2×3 拼图，744×806 |
| `logs/*.log` | — | `build-*`、`hostify-*`、`patch-status-*`、`sim-run-*`、`ppm2png-*`、`build-logic-*`、`logic-tests-gx9` |
| `work/gx9/`、`work/upstream/` | 76 个 src 文件 / 7 个 host 文件 | 主机化副本（可随时删，`build-sim.sh` 会重建） |

### 截图（GX9 补丁树）

主界面 `out/sim/screens/gx9-home.png`：

![NOVA 主界面](../out/sim/screens/gx9-home.png)

六屏接触表 `out/sim/screens/gx9-contact-sheet.png`（home / film-shelf / video / exposure / interface / tools）：

![六屏接触表](../out/sim/screens/gx9-contact-sheet.png)

六个界面都正常渲染：左列 7 个主菜单项（Live LUT / Video / Exposure & Focus / Overlays / Interface / Tools / About）、胶片架带真实的 Ektar 100 等罐标（`filmdb.c` 程序化生成，不依赖资源包）、Video/Exposure/Interface/Tools 的开关、滑杆、下拉都画出。

---

## 3. 两个变体：一个有信息量的对照

两个 exe **大小相同但字节不同**（PE 时间戳 + 源码差异；见 §2），而 14 张截图**逐字节完全相同**（6 组 sha256 全等）。

原因（也是本次最重要的一条边界）：`build-sim.sh` 编译的 18 个源文件里**没有一个** include 过 `fwid.h` / `unhook.h` / `ramdump.h`，7 个补丁改的文件（`fw.c`、`fwdisp.c`、`pstyle.c`、`unhook.h`/`unhook_tab.inc`、`ramdump.c`、`build.sh`）**全都不在** `SRC` 列表里。所以：

- 模拟器能证明的是：**补丁后的树仍然能编、NOVA 的 UI/菜单/胶片架/界面逻辑仍然正确渲染**；
- 模拟器**不能**证明这 7 个补丁的行为——它替换掉的 `host/sim.c` 就是补丁所在的平台层（`p_arena_free()` 在模拟器里是个直接 `return 1` 的 stub，而补丁改的正是真机版 `fw.c` 的那个函数）。这也是为什么下面要另做 3 个 host 探针。

---

## 4. 验证了哪几条逻辑

三个探针都编译**补丁后的真实源文件**（不是抄一遍逻辑），并且都在本机跑出结果；日志 `out/sim/logs/logic-tests-gx9.log`（52 PASS / 0 FAIL）。

### 4.1 `fwid_detect()` —— `src/fwid.h`（补丁 30）

做法：编译前把 `FWID_READ_WORD(a)` 换成内存模型（未装载的地址一律读 `0xdeadbeef`），`#include "fwid.h"` 直接编补丁后的头文件；按 `FWID_MODEL=15/12/13` 各编一个 exe（头文件里 GX9 与 GX80 是互斥的 `#if` 分支，读另一家族的站点在真机上可能 fault，所以不能一个二进制里都测）。

| 模型 | 喂进去的 4 个字 | `fwid_detect()` | 断言 |
|---|---|---|---|
| 15（GX9 V1.5） | `fad2f0b4 fe67f0be fd90f6dd fa7bf7e5` | **15** | PASS（另有 `fwid_detect_gx9()` 包装 → 15） |
| 15 | 上面任一字翻**任意 1 bit**（4×32 = 128 种） | **0**（128/128） | PASS |
| 15 | GX80 V1.2 / V1.3 的 4 个字（GX9 站点读不到） | 0 | PASS ×2 |
| 12（GX80） | `fc36f0b4 f939f209 fafff0e8 fa12f17b` | **12** | PASS |
| 12 | `fc32f0b4 f98ff209 fb45f0e8 fa54f17b` | **13** | PASS（GX80 分支同时带 V12/V13 两套向量，12/13 都能识别） |
| 12 / 13 | 任一字翻 1 bit | 0 | PASS ×3 |
| 13 | 同上 | 12 / 13 / 0 | PASS ×5 |

小计 **17 项断言**。附注：`FWID_MODEL=13` 的二进制对 V12 字也返回 12 —— 这是补丁的原设计（`#if` 只把 GX9 与 GX80 **家族**分开，家族内部仍同时认 v1.2/v1.3），不是缺陷。

### 4.2 `memmode_live()` / `p_arena_free()` —— `src/fw.c`（补丁 20）

`memmode_live()` 是 `static`，公开入口只有 `p_arena_free() = memmode_live() && !st_recording()`。
做法：把**补丁后的 `src/fw.c` 整个编成目标文件**（`-ffunction-sections`），配 72 个"只供链接、被调用就 abort"的 stub（`link-stubs.c`），主机上 `VirtualAlloc` 出真机地址页（模式字 `0x0634fcd4`、拍摄状态 `S2=0x01f5d0c8`），写值后调用 `p_arena_free()`。`fw.c` 的 `p_peek32()` 本身就是 `*(volatile u32*)a`，所以跑的是**未经改写的那份补丁代码**，只有内存内容是我们放的。

| 模式字（`0x0634fcd4`） | 含义 | 录影 | `p_arena_free()` | 期望 |
|---|---|---|---|---|
| `0x04f40194` | 拍照 / live view | 0 | **1** | 1 PASS |
| `0x05000194` | 录像 / live view | 0 | **1** | 1 PASS |
| `0x05550194` | 回放 | 0 | **0** | 0 PASS |
| `0x00000000` | 未知（fail-closed） | 0 | **0** | 0 PASS |
| `0x00ff0194` | 未知 | 0 | **0** | 0 PASS |
| `0x05000294` | 低半字不是 `0x0194` | 0 | **0** | 0 PASS |
| `0x04f40194` | 拍照 + 录影 | 1 | **0** | 0 PASS（`&& !st_recording()` 那半） |
| `0x05000194` | 录像 + 录影 | 1 | **0** | 0 PASS |

小计 **8 项断言**。这正是任务要求的"`0x04f40194`/`0x05000194` → 真；`0x05550194`/未知 → 假"，并且额外覆盖了录影门与低半字。

### 4.3 `ramdump` 块表布局 / CRC —— `src/ramdump.c`（补丁 36）

36-ramdump.patch 在本次开工时**已存在**（另起的 agent 11:09 写入），所以按任务要求编进来测；它自带主机测试接口（`RAMDUMP_HOST_TEST` + `ramdump_set_plat`），测试装的是**内存卡模型** + **RAM 模型**（页内容 = 地址的纯函数）。

期望值来自**独立产物** `out/ramdump_plan.tsv`（13 行，由真机 RAM readback 生成），不是从 `ramdump.c` 抄回去：

| 检查 | 结果 |
|---|---|
| 无 `a:\GX9DUMP`：只一次读打开，不建文件、不写、不删 | PASS（`marker_reads==1`，`open_writes==0`） |
| 完整 dump：13 块 / 442,368 B 载荷 | PASS |
| 文件大小 = 16 + Σ(8+size) = **442,488 B** | PASS |
| 文件头 `'GXRAM'` + version=1 + block_count=13 | PASS ×3 |
| **13 条块头 (addr,size,顺序) 与 `out/ramdump_plan.tsv` 完全一致** | PASS |
| 每块载荷 == 该地址上的 RAM 模型字节 | PASS（读的是计划里的地址，不是别处） |
| `plan_crc` = 对 104 B 块头运行的 CRC-32/IEEE（反射 0xedb88320，init/xor 0xffffffff）= **0xe4ba0bb7** | PASS（测试从文件字节独立重算） |
| `ramdump_get_result().crc` 与文件头一致 | PASS |
| `.LOG` 已写且内容 `GXRAM v1 ok blocks=13/13 bytes=442368 … crc=0xe4ba0bb7`；无 `.ERR` | PASS ×3 |
| 20 s 超时路径：`RD_TIMEOUT`，只留完整块（2/13），头部 block_count=2、crc=**0x87f8d1ad**（只覆盖已完成块），写 `.ERR` 说 `timeout`，标记仍被删除 | PASS ×7 |

小计 **27 项断言**。CRC 与块表都能从**文件字节**独立复算，所以"块表布局/CRC"这一条是可验证的、不是自证。

---

## 5. 边界：模拟器证明不了什么

1. **不执行补丁逻辑**（最重要，见 §3）：`SRC` 里的 18 个文件不含 `fwid.h`/`unhook.h`/`ramdump.h`；补丁全在平台层。所以"能渲染主界面"只说明 UI 核（gfx/menu/pages/feat/looks/filmdb…）没被补丁改坏。
2. **不是真机行为**：`sim.c` 把 `p_peek32`/`p_call`/`p_file_*`/`p_ui_call` 全换成假实现；`fwid` 的站点地址、`memmode` 的模式字、`ramdump` 的 RAM 内容，都是测试喂进去的。真机上这些地址读回来是什么，模拟器一点也没验证。
3. **`memmode-test` 的 72 个 stub 全部 abort**：若哪天补丁把测试路径改到别的函数，测试会 `link-stubs: X() was CALLED` 崩掉，不会静默给个假 0 —— 这是刻意的，但也意味着它只覆盖 `p_arena_free()` 那一条路径。
4. **ramdump 的"写卡"是内存模型**：`fs_write` 部分失败/部分写、卡满、卡拔出的真机行为没测（模块里的 `wr()` 重试逻辑只被正常路径走过）。
5. **截图是 720×480 静态帧**：没有帧率、没有真机时序（`p_ticks` 是假表），也没有交互回放（只跑预置脚本）。

---

## 6. 还差什么（按重要性）

1. **31/32/33/34/35 + romdesc 没有 host 执行验证**。原因同 §4.2 但更硬：它们要么改写真机代码字节（`p_code_patch` 到 `0x03f6…`）、要么依赖真机 `p_call`/unhook 表地址、要么只在 ARM 汇编里生效。要做到 host 可执行，得先造"固件内存镜像 + 代码字节模型"（类似 memmode 的 `VirtualAlloc` 手法，但需要 4 个 BL 站点/TCB 数组的真实字节），属于下一轮工作。目前这 6 个补丁只有"编译通过 + 静态字节证据"（`reports/tree-integrate.md` §5、`out/unhook_sites_gx9.tsv` 等）。
2. **31 的 patch 上下文已漂移**：`patch -p1 -R --dry-run` 在 `src/unhook_tab.inc` hunk 1 失败（表是 `gen_unhook_gx9.py` 后来重新生成的，补丁里的旧上下文对不上）。逻辑本身在（`UNHOOK_GX9_TAB` 标记存在），但 `apply_patches.sh` 会在干净树上判 CONFLICT。建议重生成 31 或改用标记校验。
   （另外：本机 `patch` 是 WinuxCmd 1.2.1，`-R --dry-run` 对未应用的补丁会打印 `Unreversed patch detected! Ignoring -R.` 并**返回 0**，所以反向 dry-run 不能当"已应用"的判据——`build-sim.sh` 因此改用标识符 grep，不用 patch 退出码。）
3. **36-ramdump 只在 `out/sim/work/gx9` 快照里**（`build/gx9/tree` 未动，因为那属于别的 agent 的构建流水线）。要让树本身带 36，需要 `build-tree.sh` 之后跑一次 `apply_patches.sh`（补丁说明也这么要求）。
4. **资源包没生成**：`out/NOVALUTS.BIN` 需要 `gen/mkluts.py`，它依赖 `tmp/nightFEAT/clones/Film-Luts`（本机不存在）；`NOVALANG.BIN` 需要 `gen/mklang.py`。所以截图里 LUT/胶片预览与语言是"无资源包"的降级形态（胶片罐标是 `filmdb.c` 程序化画的，正常；Live LUT 显示 `Off · 2 LUTs` 就是这个原因）。这不影响本次逻辑结论，但和上游 README 截图会有差别。
5. **没做**帧率测量（`sim %<n>`）、触摸命中率检查（`#1/#0` 叠加层）、start-up 指示灯序列（`readme_shots.py` 的 `STARTUP`）；这些是"渲染/交互"层面的补充证据，不是本次任务要求。
6. **并发风险**：`build/gx9/tree` 在本次开工期间被别的 agent 更新过（36-ramdump 出现、`ramdump.h` 增加了 `plat->read` 字段）。`build-sim.sh` 每次先**快照**再编，日志里记了快照来源，但两次运行之间树变了，结果可能不同；报告里的数字对应 `out/sim/logs/` 那一轮。

---

## 7. 复跑与文件位置

```sh
cd nova-gx9
sh port/gx9/sim/build-sim.sh --all          # 期望最后一行: build-sim: done (exit 0)
grep -c PASS out/sim/logs/logic-tests-gx9.log   # 52
grep -c FAIL out/sim/logs/logic-tests-gx9.log   # 0
```

| 需要什么 | 位置 |
|---|---|
| 构建/运行脚本、stub、探针 | `port/gx9/sim/{build-sim.sh,host-stubs.c,link-stubs.c,hostify.py,ppm2png.py,fwid-test.c,memmode-test.c,ramdump-test.c,README.md}` |
| 模拟器与测试二进制 | `out/sim/bin/` |
| 截图 | `out/sim/screens/`（主界面 `gx9-home.png`，拼图 `gx9-contact-sheet.png`） |
| 日志 | `out/sim/logs/`（`logic-tests-gx9.log`、`patch-status-gx9.log`、`hostify-gx9.log`、`build-*.log`） |
| 清单（含 sha256） | `out/sim/MANIFEST.txt` |

`repo/` 全程只读；`build/gx9/tree` 也只读（36 只写进 `out/sim/work/gx9` 快照）。
