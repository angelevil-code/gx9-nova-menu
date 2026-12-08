# 模拟器加深：5 个补丁的 host 级验证（sim-deep）

> 日期 2026-12-06（精确时间见 `out/sim/MANIFEST.txt`，它由最后一次 `--all` 重写）· 范围：`port/gx9/sim/`、`out/sim/`、本文件
> **`repo/` 与 `build/gx9/tree` 未改动（只读）**；没有真机操作。
> 台账：`_todo.json` 的 **T87**（`verify` = 本文件）——本轮把它的验证路径补上了，只剩 lead 关闭。
> 结论：5 个补丁全部补上 host 级验证，**新增 290 项断言，`sh port/gx9/sim/build-sim.sh --all` 仍 exit 0**；
> 其中 **执行级**（真实语句/函数体在本机编译并运行）覆盖 31/32/33/34 的判定逻辑，**数据级**覆盖 31 的 16 个站点字节与 rom_desc 的 354 个词；
> **ARM 指令字节（`uh_write`/`uh_run` 的写入、`fwdisp_stub`、`cache_sync`）明确"未执行验证"**，见 §4。

---

## 0. 一句话结论

| 补丁 | 新增断言 | 验证级别 | 还差什么（只能上真机） |
|---|---|---|---|
| **31 unhook** | **129** | 执行级（窗口/解码谓词）+ 数据级（16 站点字节） | `uh_write` 的写入/中断锁/cache 维护、`uh_run` 的完整回放 |
| **33 TCB** | **43**（34 + 共享 9） | 执行级（acre_tsk 算术、`task_alive`、`uh_journal_alive`） | 池内真实 TCB 内容、`acre_tsk` 在 GX9 上的实际返回 id |
| **34 boot blockers** | **69** | 执行级（探测状态机 + 重试/降级 + 消费语句）+ 数据/编译期（mailbox 常量、FF 洞、5 条 `_Static_assert`）+ 汇编级 grep | 真机键任务周期、`0x062191A8` 的真实写入者、mailbox 区运行期可写性 |
| **32 fwdisp** | **38**（21 + 17） | 执行级（fw 分支 + 参数块构造，`fwid_detect`/`uh_run` 为桩） | stub 拷贝、`cache_sync`、payload 入口调用 |
| **rom_desc** | **11** | 数据级（354 词 = 1416 字节逐字节） | 真机上 `pstyle_install_curve` 使用该表的行为 |
| 合计 | **290** | — | — |

`build-sim.sh --all`：**exit 0**，逻辑阶段 **342 项断言**（旧 52 + 新 290），0 失败；另有 6 条"红灯闸门"和 2 条预处理级门禁（§5）。

---

## 1. 这次加了什么

| 文件（`port/gx9/sim/`） | 作用 |
|---|---|
| `gen-host-probes.py` | 从**补丁后的真实源码**里把"可在 x86 上执行的那一半"**逐字**抽成 C 头文件；19 条取值守卫，任何一条不成立就 exit 2（拒绝生成），所以不可能测到过期文本 |
| `hostprobe.h` | 公共脚手架：`check()` / `check_reject()`、`VirtualAlloc` 映射相机地址、文件读取、`--gate-selftest` |
| `unhook-test.c` | 补丁 31 + 与 33 共享的 journal 窗口（138 项） |
| `tcb-test.c` | 补丁 33（34 项） |
| `boot-blockers-test.c` | 补丁 34（69 项） |
| `fwdisp-test.c` | 补丁 32，编两个二进制：GX9 树 / `repo/developer` 旧分支（21 + 17 项） |
| `romdesc-test.c` | rom_desc（11 项） |
| `build-sim.sh` | 新增 `build_deep` / `run_logic`（`run_one`）/ `gate_one` / `precheck_deep`；`--all` 一次跑完 |

生成物（**每次构建重建**，不手改）：`out/sim/work/gx9/gen/{unhook,tcb,boot,mailbox,romdesc,fwdisp_gen_gx9,fwdisp_gen_gx80}.h` + `provenance.txt`。
日志：`out/sim/logs/gen-probes.log`、`build-logic-gx9.log`、`logic-tests-gx9.log`、`preproc-gate-gx9.log`。

单独跑某个探针（都在项目根执行，产物在 `out/sim/bin/`）：

```sh
sh port/gx9/sim/build-sim.sh --all              # 全部（5 个新 .c -> 6 个探针 exe）
./out/sim/bin/unhook-test.exe                   # 可用相对/绝对目录参数覆盖 out/gx9_dec
./out/sim/bin/tcb-test.exe
./out/sim/bin/boot-blockers-test.exe build/gx9/tree/src/fw.c
./out/sim/bin/fwdisp-test-gx9.exe  ; ./out/sim/bin/fwdisp-test-gx80.exe
./out/sim/bin/romdesc-test.exe                  # 同样可覆盖 out/gx9_dec
```

---

## 2. 抽取机制：为什么这不是"把逻辑抄一遍"

`unhook.h` 里要验的是**纯算术**（`uh_persistent` / `uh_nova` / `uh_target` / `uh_journal_alive`），
`fw.c` 里是**纯内存读**（`key_word_probe`），`fwdisp.c` 里是**分支选择**；但同一个文件里还夹着
`mcr p15`、`__attribute__((naked))` 的 ARM stub、以及对 `0x00B1EF00` 的绝对写——x86_64 **编不过，也不该在 host 上执行**。

`gen-host-probes.py` 的做法（`port/gx9/sim/gen-host-probes.py`）：

1. 按名字定位 `static ... name(...)` 的**函数定义**，用括号配平截取**含注释在内的原文**，整段写进生成头；
   `#define` 只取**第一条**命中（GX9 分支在源文件里都写在 GX80 分支之前）、`typedef`/枚举同理；
2. 生成前先做 **19 条取值守卫**：`UH_PROG_LO==0x03E80000`、`TCB_BASE==0x061FDC00`、`TCB_MAX==237`、
   `KEY_WORD_GX9==0x062191A8`、`PS_DESC_ROWS==0x3B`、`MAILBOX` 三元组、`rom_desc` 恰好 354 词……
   任何一条不符 → **exit 2，不生成**（`out/sim/logs/gen-probes.log` 里 19 行 `guard OK`）；
3. 每个生成头都带来源：`source: build/gx9/tree/src/unhook.h (sha256[:16] = d01560dbba132092)`，
   完整清单在 `out/sim/work/gx9/gen/provenance.txt`。

本轮来源指纹（全部只读）：

| 文件 | sha256[:16] |
|---|---|
| `src/unhook.h` | `d01560dbba132092` |
| `src/unhook_tab.inc` | `cc7ce5bd38644108` |
| `src/fw.c` | `fe997b6739b8f6be` |
| `src/fwdisp.c` | `b72c6f6d70abfa46` |
| `src/pstyle.c` / `src/pstyle.h` | `692bb80830c531a1` / `cdc5de556b466e52` |
| `src/boot.h` / `src/plat.h` | `bb933613465f8246` / `301e2bd3d4d20145` |

被抽取的原文件行号（写进生成头注释，可逐条回查）：

```
src/unhook.h:82-85   uh_persistent()      src/unhook.h:86-89   uh_nova_ptr_site()
src/unhook.h:104-110 uh_nova()            src/unhook.h:111-116 uh_target()
src/unhook.h:141     uh_journal_valid()   src/unhook.h:142-150 uh_journal_alive()
src/unhook.h:35-43,60-61,68-69,78,81      UH_*/NJ_* 几何
src/unhook.h:131-140 TCB_* 与 TCB_OF(id)
src/unhook_tab.inc:34-37                  UNHOOK_GX9_N/ADDR/O/IDX
src/fw.c:672-678     task_alive()         src/fw.c:519-538   KEY_*/key_mask_shape_ok/key_word_probe
src/fw.c:555-559     wait-loop retry      src/fw.c:560,564   消费语句 + safe-start 门
src/fw.c:427-441     MB_* 与 5 条 _Static_assert
src/fwdisp.c:46-67   GX9 几何/K=文件 API   src/fwdisp.c:61-63 三条 _Static_assert
src/fwdisp.c:108-137 fwdisp_entry 本体（截到 cache_sync 之前）
src/pstyle.c:63-245  rom_desc[354]        src/pstyle.h:8-9   PS_DESC_TABLE/PS_DESC_ROWS
```

---

## 3. 逐补丁：断言了什么

### 3.1 补丁 31 — GX9 unhook 表（`unhook-test`，**129 项**）

不执行 ARM，改为"数据 + 谓词"两级：

1. **16 个站点逐条（6×16 = 96 项）**：地址**只落在一个明文段**（`out/gx9_dec/{03_program,05_postboot1,06_postboot2,09_postboot5}.bin`，4 个段的 link base 与长度先断言）；
   `uh_persistent()` 为 1；不在 NOVA 槽 `0x9F0000..0xB33000`；半字对齐（`uh_write` 走"单字存储"或"两个半字高字先写"）；`UH_POSTBOOT()` 与其所在段一致；
   **按 `uh_rd` 的读法（两个小端半字）读出的 4 字节 == `UNHOOK_GX9_O[i]`**。→ **16/16**。
2. **窗口谓词边界（7 项）**：program / postboot1+2 / postboot5 三个区间的 `lo`、`hi-4`、`hi`、`lo-4`；NOVA 槽不是持久区；`0x17C0000..0x1800000` 的空档不是持久区；`UH_POSTBOOT` 只覆盖两个 postboot 区间。
3. **`uh_nova` / `uh_nova_ptr_site`（5 项）**：槽内指针、槽外指针、固件 RAM 字持槽指针、站点本身在槽内要拒绝、值越界要拒绝。
4. **`uh_target` 解码（4 项）**：用 TSV 里 9 条真实 `bl #0x…` 的 **v1.3 地址 + v1.3 原字**反解出各自目标（**9/9**）；
   再用自写的 Thumb-2 BL 编码器在 4 个真实 postboot 站点上构造"指向 NOVA 槽的钩子"，`uh_nova()` 认、`uh_target()` 回解正确、**冷启动守卫接受**；
   反向：**没有任何 postboot 原字会骗过守卫**（否则冷启动会把没装载的区域写坏）。
5. **独立审计轨迹（4 项）**：`out/unhook_sites_gx9.tsv`（`gen_unhook_gx9.py` 生成的另一份产物）里恰好 16 行 `status=OK`，
   逐行与表里的 `ADDR/O` 相等 → 表不是"自己跟自己比"。
6. **表结构（4 项）**：`UNHOOK_GX9_N==16`、`IDX` 都在 0..67、严格递增、互不重复。
7. **自检（3 项）**：**翻转** `0x03F6D5B4` 的一个 bit → 比对必须报不一致；复原后再一致；NOVA 槽里的伪造站点不算持久区。

> 逐条通过输出：`out/sim/logs/logic-tests-gx9.log`（`===== unhook-test` 段），末行 `138 check(s), 0 failure(s)`。

### 3.2 补丁 33 — TCB 几何与存活判定（`tcb-test` 34 项 + `unhook-test` 共享 9 项 = **43 项**）

把 `0x061F0000` 起的池按相机地址 `VirtualAlloc` 出来，写"内核那种" TCB（`+0` = `'THRD'`，`+0xD8` = 任务入口），再让**真实谓词**回答：

- **几何（5+2 项）**：`TCB_BASE=0x061FDC00`、`TCB_MAX=237`、`TCB_STRIDE=0x144`、`TCB_MAGIC='THRD'`、`TCB_TASK=0xD8`；
  `TCB_BASE + 237*0x144 == 0x062107F4`（**编译期 `_Static_assert` + 运行期各一条**），且 `src/unhook.h` 文里也确实写着 `0x062107F4`。
- **`acre_tsk` 块指针算术（7 项）**：`TCB_OF(1)==base`；237 个元素逐个 `+0x144`、4 对齐、在窗口内、互不重叠；`TCB_OF(237)+0x144==end`；
  `TCB_OF(238)>=end`；`TCB_OF(0)==base-0x144`（所以 `task_alive` 必须先用 `id-1` 无符号判界）。
- **证据回读（1 项）**：`out/ram_snap/cand_readback.txt` 的真机回读 `0x061fdc00 = 0x54485244` —— 与 `TCB_MAGIC` 相等。
- **`task_alive()`（8 项）**：合法 id 7 / 合法 id 237 / `nova_inert_task` → 1；错 magic、`+0xD8` 是外来任务、id 238、id 0、`S.magic` 未知 → 0。
- **`uh_journal_alive()`（9 项）**：合法 tcb → 1；尾指针（one-past）、GX80 基址 `0x01D004B4`（不解引用）、半 stride、`task_fn==0`、`task_fn` 不符、错 magic、`+0xD8==0` 且 `task_fn==0` → 0。
- **两个谓词一致（1 项）**：id 1/7/237 上 `task_alive` 与 `uh_journal_alive` 同时为 1。
- `unhook-test` 里的 9 项共享几何：`NJ_CAP==244`、`NJ_END-NJ_AT==0x1700`、`uh_journal_valid` 4 种（好/`n>cap`/坏 inv/坏 magic）、`uh_journal_alive` 4 种越界 → 0。

### 3.3 补丁 34 — boot blockers（`boot-blockers-test`，**69 项**）

**A. mailbox 常量 + 明文洞（19 项）**
`MB_LOADER_STATUS=0x03E9F100`、`MB_BLOCK=0x03E9F140`（=status+0x40）、`MB_ADDR=0x03E9F180`（=block+0x40，即与 status 差 **0x80**）、块 0x80 B 且不越过 `0x03EA0000`、不与 status 重叠；
`src/fw.c` 的 **5 条 `MB_*` `_Static_assert` 原文被抽进 `mailbox_gen.h` 一起编译**（编译期执行）；
`out/gx9_dec/03_program.bin` 的 `0x1F000..0x20000`（4 KiB）**逐字节 FF**，块 `0x03E9F140..0x03E9F1C0` 也全 FF（落在洞里，不是活代码）。
**汇编级 grep（不执行）**：从 `port/gx9/loader_gx9.S` 里解析 `SLOT_BASE=0x03E9F000`、`LOADER_STATUS=0x03E9F100`，断言 `status==slot+0x100`、
文字池里有 `.word LOADER_STATUS`、有 `.org 0x100,0xFF`；再数 `fw.c` 里正好 5 条 `MB_*` 静态断言。

**B. 键字探测状态机（43 项）** —— 真实的 `key_mask_shape_ok()` / `key_word_probe()` / 等待循环重试块 / 两条消费语句，全部逐字执行：
探测地址 `0x062191A8` 用 `VirtualAlloc` 映射成真页面；"固件键任务"由 `dly_tsk()` 模型驱动（每次睡眠写一个采样值）。

| 输入 | 结果 | 断言数 |
|---|---|---|
| **录制的真机序列** `0x05EC2C70`（`out/ram_snap/live/s0000..s0069/05ec2c00.bin +0x70`，70 个采样，一直在变=有周期写者） | **拒绝**（值不是键掩码形；探测确实写过 6 次，不是"没看见写者"） | 3 |
| **录制的真机序列** `0x0621A1A8`（`+0x1a8`，恒定 `0x03F24000`，无写者） | **拒绝**，且哨兵被还原成原值 | 2 |
| 合成"键掩码写者"（`K_MENU`→`K_DISP\|K_MENU`；以及 `0`→`0`） | **启用**（返回地址） | 2 |
| 伪造坏序列：全 `0x80000000` / 抽样值越界 / `0xFFFFFFFF` / 写者只写哨兵 / 无写者 | 一律 **0**（降级） | 7 |
| 写者只写一次合法值后停止 | **启用**（字里仍是键掩码，安全方向） | 1 |
| `key_mask_shape_ok` 边界（0、全掩码 `0x8BDFB`、`K_DISP\|K_MENU\|K_FN1`；`0x8BDFC`、bit31、`0xFFFFFFFF`、哨兵本身） | 7 项 | 7 |
| 等待循环重试：t=0/50/200/400/600/900 ms，4 次后 `flags&3==2`（禁用）、好写者第 1 次就 `flags&3==1` | 9 项 | 9 |
| **消费语句**：`S.raw_keys_boot = nova_key_word ? p_peek32(nova_key_word) : 0;` + `if (raw & K_DISP){…NB_SAFE…}` | 未验证 → `raw=0`、DISP 计时器根本不启动（哪怕 RAM 里躺着 `K_DISP` 或 `0xFFFFFFFF`）；已验证 + 按住 0.5 s 不触发、1.0 s → `NB_SAFE`、`boot_led(9)`；已验证 + 只按 MENU → 不触发 | 12 |

**C. `-100` 不可达（7 项）**：解析真实 `fw.c` 的预处理嵌套，断言 `return -100;`（`src/fw.c:693`）落在 `#if NOVA_FW == FWID_GX9_ID` 的 **`#else` 臂**里，
GX9 臂里没有 `0x01FC88BC`；并用一条已知在 GX9 臂的语句做**分类器阳性对照**。
另外 `precheck_deep` 用**真的预处理器**再证一遍（§5）。

### 3.4 补丁 32 — fwdisp 分支（`fwdisp-test-gx9` 21 项 + `fwdisp-test-gx80` 17 项 = **38 项**）

`fwdisp_entry()` 的本体（`src/fwdisp.c:108-137`，截到第一个 `cache_sync` 之前）逐字执行；`fwid_detect()` 与 `uh_run()` 是任务允许的**桩**（前者由补丁 30 / `fwid-test` 覆盖，后者由 31 覆盖）；
`STUB_AT` 那一页用 `VirtualAlloc` 映射，所以 `disp_par` 是**真实语句写进真实内存**后读回来断言的。

| 二进制 | 输入 | 结果 |
|---|---|---|
| GX9 树（`-DFWDISP_GX9`） | fw=15 | 放行：`dst=0x00A13000`、`entry=0x00A13009`、`path="a:\NOVA15.BIN"`、`fs=FWID_FS_GX9|1`、`max=0x100000`、`magic='GXLD'`、`arg` 透传 |
| GX9 树 | fw=12 / 13 | **-199**（GX9 卡只带 GX9 payload） |
| 旧分支（`repo/developer`） | fw=12 / 13 | 放行：`dst=0x800000`、`entry=0x800009`、`NOVA12/NOVA13`、各自的 `FWID_FS_V12/V13` |
| 旧分支 | fw=15 | **-199** |
| 两者 | fw∈{0,14,99,-1,16} | **-199**，且参数块保持"毒化"模式（**什么都没写**） |
| 两者 | `uh_run()<0` | 返回 **1**，参数块同样未动（卡重插时什么都不装载） |
| 两者 | 常量 | `STUB_AT`、`PAR_OFF=0xC0`、三条 `_Static_assert`（slot_end / 1 MiB 窗口 / 不覆盖运行中的 loader）在编译期生效 |

### 3.5 rom_desc（`romdesc-test`，**11 项**）

`rom_desc[0x3B*6]` 从 `src/pstyle.c:63-245` 逐字抽出 → 断言 `PS_DESC_ROWS==0x3B`、`PS_DESC_TABLE==0x044CB6B4`、初始值恰好 354 词、
文件偏移 `0x44CB6B4-0x3E80000=0x0064B6B4`；**59 行 × 6 词逐行比对**（59/59）、索引列 0..58（59/59）、
**1416 字节整体 `memcmp` 相等**；再翻转第 3 行 1 个字节 → 两种比对都必须报错，复原后再相等。

---

## 4. 验证级别：哪些是"执行"，哪些只是"数据/断言"，哪些**没执行**

| 级别 | 含义 | 覆盖的东西 |
|---|---|---|
| **执行级** | 补丁源码的**真实语句/函数体**在本机编译并运行（x86_64 clang 23.1.7） | `uh_persistent/uh_nova/uh_target/uh_journal_valid/uh_journal_alive`、`task_alive`、`TCB_OF` 算术、`key_mask_shape_ok/key_word_probe`/重试块/消费语句、`fwdisp_entry` 的分支+参数块构造 |
| **数据级** | 不执行补丁文件，只把**常量与字节**跟独立产物比 | 31 的 16 站点原字、rom_desc 354 词、mailbox 常量、`03_program.bin` 的 4 KiB FF 洞、`out/unhook_sites_gx9.tsv` 审计轨迹、`out/ram_snap/cand_readback.txt` 的 `'THRD'` |
| **编译期** | 编译这个探针时执行 | `mailbox_gen.h` 的 5 条 `MB_*` `_Static_assert`、`fwdisp_gen_gx9.h` 的 3 条 `_Static_assert`、`tcb-test.c` 的 6 条几何 `_Static_assert` |
| **预处理级** | 用真的 `cc -E` 跑一遍 model-15 的 `fw.c` | `return -100` 计数 = 0、GX9 键字消费语句存在（§5） |
| **汇编级 grep（不执行）** | 只读 `.S` 文本/反汇编文本 | `loader_gx9.S` 的 `SLOT_BASE`/`LOADER_STATUS`/`.word`/`.org` |
| **未执行验证** | **没有**在本机跑过，也没在真机跑过 | 见下 |

**明确"未执行验证"的清单（不许当成已验证）**：

1. `uh_write()` / `uh_run()` 的**写入路径**：`irq_lock/irq_restore`、单字/双半字存储、D-cache clean to PoU、I-cache + 分支预测器失效——真 ARM 代码字节。
2. `fwdisp_stub`（`__attribute__((naked))` ARM asm）、`cache_sync()`、把 stub 拷到 `0x00B1EF00` 之后的 `blx` 调用（`((int(*)(disp_par*))(STUB_AT|1))(p)`）——**本测试在 `cache_sync` 之前停住**。
3. `fwid_detect()` 的真实读（本测试用桩；它由补丁 30 / `fwid-test` 单独覆盖）、`uh_run()` 的真实回放。
4. **真机硬件前提**：`0x03E9F000` 一带运行期可写（`reports/boot-blockers.md` §2.4 标 [D] 未证）、`0x062191A8` 到底有没有键扫描写者、键任务周期是否 ~10 ms、TCB 池在运行期是否就是 `0x061FDC00`（目前只有静态推导 + 一条 `'THRD'` 回读）。
5. `rom_desc` 在真机上被 `pstyle_install_curve` 使用的行为（本轮只到"表 == 固件镜像"）。
6. `PATCH 35 gx9-only-guard`、`36-ramdump` 不在本轮范围（后者沿用 `ramdump-test` 的 27 项）。

---

## 5. "失败要红"：五层独立闸门

一个绿的报告不值钱，除非能证明它**会红**。本轮有五层，最后一层是脚本级的端到端实测：

1. **每个探针内置负向用例**：日志里 **23 条 `(must be rejected)`**（tcb 12、boot-blockers 11），另有 unhook 的 6 条 journal 拒绝、4 条窗口拒绝，fwdisp 的 3 条"未知固件→-199"聚合断言，romdesc 的翻转自检。
2. **`--gate-selftest`**：每个探针跑一次"故意失败"，**必须 exit 1**。`build-sim.sh` 把它当 PASS 条件（`gate_one`）；若某个探针连强制失败都退 0，脚本直接判红。6/6 通过。
3. **突变自检**：`unhook-test` 翻转站点 1 个 bit、`romdesc-test` 翻转第 3 行 1 字节，都必须**被比对发现**，再复原。这证明比对不是空转。
4. **预处理级门禁**（`precheck_deep`，日志 `out/sim/logs/preproc-gate-gx9.log`）：
   `cc -E -DFWID_MODEL=15 fw.c` 的产物里 `return -100` **出现 0 次**、`raw_keys_boot = nova_key_word` **出现 1 次**。

5. **端到端红灯实测（脚本级）**：把 `build/gx9/tree` 复制到 `out/sim/work/badtree`，只翻掉 `UNHOOK_GX9_O[0]` 的 1 个 bit，
   跑 `sh port/gx9/sim/build-sim.sh --src out/sim/work/badtree --gx9` → **`SCRIPT EXIT=4`**，`unhook-test` 报 5 条 `FAIL`
   （站点字不符 / 16-16 聚合 / TSV 交叉核对 / 突变自检两项），脚本打印 `done (exit 4)`。
   证据留档：`out/sim/logs/logic-tests-gx9-RED.log`、`out/sim/logs/build-sim-RED-run.log`（临时树已删除，正式产物用 `--all` 重跑恢复，exit 0）。

开发过程中这些探针也确实红过：`uh_target` 最初按 v1.2 地址解码（6/9）、`check_reject` 写错期望（`0xFFFFFFFF`→`0` 其实是合法末采样），
都打印 `FAIL` 并让脚本 exit 4；修好后才全绿。

---

## 6. 全量运行证据

```sh
$ cd nova-gx9 && sh port/gx9/sim/build-sim.sh --all
...
build-sim: gen 19 extraction guard(s) OK, 7 generated header(s)
build-sim: fwid-test-m15  PASS (7 check(s))
build-sim: fwid-test-m12  PASS (5 check(s))
build-sim: fwid-test-m13  PASS (5 check(s))
build-sim: memmode-test  PASS (8 check(s))
build-sim: ramdump-test  PASS (27 check(s))
build-sim: unhook-test  PASS (138 check(s))
build-sim: tcb-test  PASS (34 check(s))
build-sim: boot-blockers-test  PASS (69 check(s))
build-sim: fwdisp-test-gx9  PASS (21 check(s))
build-sim: fwdisp-test-gx80  PASS (17 check(s))
build-sim: romdesc-test  PASS (11 check(s))
   PASS  model-15 preprocessed fw.c has no 'return -100'
   PASS  model-15 preprocessed fw.c has the GX9 key-word consumer
build-sim: gate unhook-test  ok (a forced failure exits 1)
... （6/6 gate ok）
build-sim: logic tests: all PASS
build-sim: done (exit 0). products in out/sim/, log in out/sim/logs/
```

- 逻辑阶段合计 **342 项**（旧 52 + 新 290），0 失败；`--all` 两个变体都编、都渲染 6 屏。
- 产物：`out/sim/bin/` 下 13 个 exe（2 个模拟器 + 11 个测试）、`out/sim/screens/` 14 张图、`out/sim/MANIFEST.txt` 带 sha256 前 16 位。
- 新增 exe 的字节数与 sha 见 `MANIFEST.txt`（例：`unhook-test.exe 69632 B 55aabaef5cb1011a`）。

---

## 7. 边界与剩余风险

1. **"抽取后执行"≠"原始文件整体编译"**：被抽取的是同一份源码里的**同一段文本**，但翻译单元不同（`S`/`nova_boot` 等状态是宿主最小子集）。所有引用处都在生成头里标了原文件行号，可逐条对读。
2. **一次未复现的异常**：第一次 `--all` 运行时 `boot-blockers-test` 中途退出（输出在 4 KiB 缓冲边界被截断，日志记 `FAILED`），随后**单跑 15 次 + 两次全量 `--all` 均未复现**。已排除确定性缺陷（同样的 exe、同样的入参、连续 25 次全绿）；最可能是"刚写出的 exe 被杀软/文件锁干扰"这类一次性事件。若以后再出现，先看是不是同一处（section B 的 safe-start 段）。
3. **测试目录假设**：探针默认读 `out/gx9_dec/`、`out/ram_snap/`、`port/gx9/loader_gx9.S`、`build/gx9/tree/src/fw.c`（可传参覆盖）。`out/gx9_dec` 缺文件会直接红（不会静默跳过）。
4. **`repo/` 只读**：本轮只读 `repo/developer/src/fwdisp.c`（作为"旧分支"参照）。`find repo -newermt` 唯一命中的是 `repo/installer/gx80inst/__pycache__/aes5.cpython-314.pyc`（Python 导入缓存，非源码；本会话脚本不导入它，应为并行进程所为）。
5. **未覆盖**：补丁 35（gx9-only 编译守卫，靠 `#error` 生效，属于编译期）、36（ramdump，已有 27 项）、NOVA15.BIN 构建后的 `.text` 大小/stub 拷贝、任何真机行为。

---

## 8. 下一步（如果要继续）

1. 真机最小探针（`reports/boot-blockers.md` §7 已列）：读 `0x062191A8` 看是否有键掩码写者；确认 `0x03E9F000` 可写；确认 TCB 池 `0x061FDC00` 的 `'THRD'`。
2. 用 `port/gx9/build-gx9.sh` 出的 NOVA15.BIN 验证 `fwdisp_stub` 长度 ≤ 0xC0（本轮只验了三条 `_Static_assert`，没有目标文件可量）。
3. 真机 warm-restart：插卡→NOVA 运行→拔插→`uh_run` 的 16 站点回写与 journal 回放（本轮只有数据级 + 谓词级）。
