# NOVA-GX9 运行时 RAM dump（`36-ramdump`）

> 状态：**模块已实现、已编译、已单测；未上真机**。
> **NOVA 目前还没有在 GX9 上跑起来**（`_todo` T05 映射收尾未完成，门禁仍拒 639 处字面量），
> 所以这个模块是**为"跑起来之后"准备的**：它不改变现在能不能跑，只保证一旦跑起来，相机能
> 自己把需要的 RAM 写到卡上，不再靠 USB 差分逐条试。
>
> 数字口径：计划 13 块 / **432 KiB（442,368 B）** / 覆盖 **131 处未解析字面量（93 个地址）**；
> `plan_crc = 0xe4ba0bb7`；编译 0 error，release `NOVA.BIN` **607,084 B**，`_end 0x00B0AFAC`
> （上限 `0x00B33000`）；host 单测 44 项全过（34 + 10，含 8 MiB 上限变体）。

---

## 0. 一句话结论

在 NOVA 的启动路径里加了一个**零副作用的诊断模块**：卡根目录有 `a:\GX9DUMP` 时，NOVA 在
`fw_ready()` 之后、装任何 hook/patch 之前，把 `out/ramdump_plan.tsv` 里的 13 个 RAM 块写到
`a:\GX9RAM.BIN`，头落地即删标记、写完再写 `a:\GX9RAM.LOG`；没有标记时只做一次只读打开，**不写卡**。
限时 20 s、限总量 8 MiB（实际 432 KiB，未触发），任何 I/O 失败都被吞掉，启动不受影响。

---

## 1. 结论数字

| 项 | 值 | 出处 |
|---|---|---|
| 计划块数 | **13** | `out/ramdump_plan.tsv` |
| 计划总量 | **442,368 B = 432 KiB = 0.4219 MiB** | 同上 |
| 8 MiB 上限 | 未触发（余 7.58 MiB） | `RAMDUMP_MAX_BYTES` |
| 候选地址（去重） | 98 个（来自 5 张表） | 见 §3.1 |
| 覆盖的未解析字面量 | **131 处 / 93 个地址** | host 单测 + §3.3 计算 |
| 其中 `region=ram` | 117 处 / 71 个地址（占门禁 RAM 区 474 处的 24.7%） | 同上 |
| 其中 `region=settings_ram` | 14 处 / 22 个地址 | 同上 |
| 有 GX9 候选但未被覆盖的字面量 | **0**（93 个有候选的地址全部进计划） | 生成器 `coverage: 93/93` |
| 无任何 GX9 候选的 RAM 字面量 | 380−71 = **309 个地址**（只能等新映射） | 门禁重算 |
| `plan_crc` | `0xe4ba0bb7` | 生成器 / 单测互证 |
| 编译 | **0 error**；`NOVA.BIN` 607,084 B；payload 608,500 B；`_end 0x00B0AFAC` / payload `0x00B0B3AC`（上限 `0x00B33000`） | `build/gx9/tree_dump/out/` |
| 字面量门禁 | 加模块前后都是 **639 处 / 524 地址**（模块不新增 v1.2 字面量） | `check_literals.py` |
| host 单测 | full 34 项 + cap 10 项，**全 PASS** | `build/gx9/tree_dump/host/` |

---

## 2. 先读源码：可用的原语（以及为什么这样用）

| 原语 | 位置 | 说明 / 用法 |
|---|---|---|
| `p_file_read` / `p_file_write` | `build/gx9/tree/src/fw.c:115,121` | 一次 open/一次 read 或 write/立刻 close；`p_file_write` 走 `nova_fs_ok()` 闸门，失败返回 -1 |
| `RUN_PATH` = `"a:\\NOVA.RUN"` | `fw.c:469` | 现有"卡文件即协议"的写法；dump 沿用同样风格（`a:\GX9DUMP` 等） |
| `fs_file` / `fs_open` / `fs_read` / `fs_write` / `fs_close` | `build/gx9/tree/sdk/gx80.h:11-16`（该文件在 GX9 树里就是 `port/gx9/sdk/gx9.h`） | **真正的文件 API**：`fs_open(f,path,1,1)` = 写/建，`(2,0)` = 读；返回字节数或 `0x8000xxxx` 错误 |
| `fs_seek` | `sdk/gx80.h:41`（GX9 `0x4209c64`） | 回填 16 字节头用（dump 中途停止时把"实际块数"写回头部） |
| `fs_remove` | `sdk/gx80.h:40`（GX9 `0x40e5aa2`） | 删标记文件 |
| `sys_ticks()` | `sdk/gx80.h:26` | 毫秒时间戳，限时 20 s 用 |

**没有用 `p_file_write` 的原因**（写清楚，避免以后有人"简化"）：

1. 它每次调用都 open/close 一遍，13 块 + 8 KiB 分块写会变成上百次 open；
2. 它把返回值原样返回，调用方要自己处理"部分写"，而且不能 `seek` 回头补头；
3. dump 需要**出错就停、把已写块数写回头部**，这要求文件句柄一直开着。

所以 `src/ramdump.c` 直接用 `fs_open/fs_write/fs_seek/fs_close/fs_remove`，**所有返回值都检查，
所有失败都吞掉**（`ramdump_run()` 返回 void）。

**关于 `nova_fs_ok()` 闸门**：`p_file_write` 在录制中 / 卡刚插入 4 s 内会拒绝。dump 的调用点在
`fw_ready()` 之后、开机流程里（loader 已挂载启动卡，没有录制、没有卡切换），这些闸门还没有任何
有效状态；绕过它是**有意的**，而且此时也不存在"录制把文件系统卡住"的窗口。模块里没有任何
`dly_tsk` / 长阻塞，只有在每次分块写之间做一次 `sys_ticks()` 比较。

> 说明：任务描述里把 `fs_*` 归到 `src/native.h`；实际 `native.h` 只有 UI 集成
> （`ui_call` / `fn_hook` 等），文件 API 在 SDK 头里（GX9 树 = `sdk/gx80.h` ← `port/gx9/sdk/gx9.h`）。
> 本报告按实际源码写。

---

## 3. dump 计划（`out/ramdump_plan.tsv`）

### 3.1 输入与合并规则

输入（全部只读）：

| 文件 | 取什么 | 条数 |
|---|---|---|
| `out/ram_map.tsv` | `gx9_candidate != '-'` 的 35 行（18 medium + 17 candidate） | 35 |
| `out/ram_candidates_v2.tsv` | `gx9_candidate != '-'` 且 `class != none` 的 34 行 | 34 |
| `out/ram_candidates_v3.tsv` | 全部 5 行（含 `0x621933c`） | 5 |
| `out/mode_state.tsv` | `addr` 列 8 个已确证模式字 | 8 |
| `out/settings_final.tsv` | `dst != 0` 的 22 个 GX9 设置目标地址 | 22 |

外加任务给定的已确认结构：

| 结构 | 区间 | 依据 |
|---|---|---|
| 菜单活表 | `0x5eb0000..0x5f00000`（320 KiB） | 真机反复读回、菜单差分 |
| 设置总块 | `0x3eaf000..+0x664` | `settings_final.tsv` / `gx9-memory-map` |
| TCB 数组 | `0x61FDC00 + 237*0x144`（75 KiB） | `33-tcb-gx9.patch` 的 kernel 常量 |
| 模式字一带 | `0x634fc00..0x6351000` | `mode_state.tsv`（0x634fcd4..0x6350944） |

合并规则（`build/gx9/tree_dump/tools/gen_ramdump_plan.py`，可重跑）：

1. 每个候选地址 / 结构区间 → 按 **1 KiB 对齐**成整块（`addr & ~0x3ff`）；
2. 块间空隙 **≤ 2 KiB（`FILL=0x800`）** 时合并、空隙也 dump。理由：`settings_final.tsv` 的
   设置子块正好按 `0x600` 间隔排列（`0x3eb0200/0x3eb0800/0x3eb0e00/...`），填 2 KiB 比多开
   十几个块更省事，且不引入"计划外地址"；本次填了 **7,168 B**，已计入总量；
3. 去重后按**地址升序**输出（= 文件里的写入顺序）；
4. 总量 ≤ **8 MiB**。若超限：按 `covers_literals` 从高到低保留、再按地址排序，被丢块打印到
   stderr。**本次 432 KiB，未触发**，所以没有任何取舍；
5. `covers_literals`：该块内候选地址对应的、门禁里真实出现的**原始 v1.2 字面量处数**（同一
   v12 只计一次）。计算用 `port/gx9/check_literals.py` 的扫描函数，口径与门禁一致。

### 3.2 计划表（13 块）

| # | block_addr | size | 内容 / 依据 | covers_literals |
|---|---|---|---|---|
| 1 | `0x03ea2400` | 1 KiB | `settings_final` WB 行 `0x44000/0x44040` → `0x3EA2400/0x3EA2440` | 2 |
| 2 | `0x03eaf000` | 15 KiB | 设置总块 `0x3eaf000..+0x664` + `settings_final` 的 `0x3eafc00..0x3eb2a40`；`out/ram_reads/03eaf000.bin` 读过 | 12 |
| 3 | `0x03eb5800` | 1 KiB | `settings_final` high：`0x3eb5aa0/0x3eb5aa6` | 0 |
| 4 | `0x05eb0000` | 320 KiB | 菜单活表 + 45 个候选（`0x5eb08e0` … `0x5ecd745`）；`0x5eb0800` 起多块读过 | 68 |
| 5 | `0x0612b000` | 1 KiB | `0x612b120/0x612b126`（`0x1f56a58/0x1f56a5e`）；读回 `0612b000.bin` | 4 |
| 6 | `0x06137c00` | 2 KiB | `0x6137c90/0x613810c`（`0x1f5d0c8/0x1f5d410`）；读回 `06137c00.bin` | 9 |
| 7 | `0x0613b000` | 5 KiB | 13 个候选（`0x613b0ea` … `0x613c1f9`，含 `0x1f600c8→0x613b5a0`）；读回 `0613b000.bin` | 23 |
| 8 | `0x061fdc00` | 75 KiB | TCB 数组 `0x061FDC00+237*0x144`（`0x1d004b4→0x61fdc00`） | 1 |
| 9 | `0x06219000` | 1 KiB | key word 候选 `0x621933c`（v3）+ 实际 `0x62191a8`（`boot-blockers` §3，fw.c 注释） | 3 |
| 10 | `0x0621a000` | 1 KiB | `0x621a1a8`（`0x1fc8dd4`）；读回 `0621a000.bin` | 3 |
| 11 | `0x06293c00` | 1 KiB | `0x6293e2c`（`0x200d134`）；读回 `06293c00.bin` | 1 |
| 12 | `0x0634fc00` | 8 KiB | 模式字区 `0x634fc00..0x6351000`（`mode_state` 8 个地址 + `0x6350a44`）；读回 `06350800.bin` | 3 |
| 13 | `0x06352c00` | 1 KiB | `0x6352e08`（`0x20709b8`）；读回 `06352c00.bin` | 2 |
| | **合计** | **432 KiB** | | **131** |

完整 `why`（含每个候选的 v12←来源）在 `out/ramdump_plan.tsv` 第 3 列。

### 3.3 覆盖统计与取舍

门禁口径（`check_literals.py`，`build/gx9/tree`）：**639 处 / 524 个地址**，其中
`region=ram` 的 **474 处 / 380 个地址**，`region=settings_ram` 的 **29 处 / 28 个地址**。

本计划：

- **131 / 639 处（20.5%）**、**93 / 524 个地址**被覆盖（= 块内存在该字面量的 GX9 候选地址）；
- `region=ram`：**117 / 474 处（24.7%）**、**71 / 380 个地址**；
- `region=settings_ram`：**14 处 / 22 个地址**（`0x40010`、`0x41c00..0x427b0`、`0x44000/0x44040`、
  `0x44200/0x44240`、`0x52f20/0x52f28` 等，见 `settings_final.tsv`）；
- **所有 93 个"已有 GX9 候选地址"的字面量都在计划里**（生成器打印 `93/93`），没有"有证据却没 dump"的；
- 剩下 **309 个 `region=ram` 地址没有任何 GX9 候选**（`ram_map.tsv` 里 388 行 `gx9_candidate='-'`）。
  它们**不能靠这次 dump 定向**——必须先补映射（静态工作），再重新生成计划。这是本计划最大的
  边界，不是 dump 实现的问题。

**取舍**：8 MiB 上限完全没碰到（只用了 5.3%），所以没有"按覆盖数砍块"的取舍可写。之所以不把
8 MiB 用满（例如把 `0x5e00000..0x06400000` 整段扫一遍）：

- 任务要求按"已知候选 + 已确认结构"生成 1 KiB 块，不是整段扫；
- 读**没有证据**的地址可能命中未映射页 → data abort → 相机重启，收益却是随机的；
- 现在 13 块里 9 块有 `out/ram_reads/` 真机读回记录，另外 4 块（`0x3ea2400`、`0x3eb5800`、
  `0x61fdc00` TCB、`0x6219000`）是结构/内核地址，不是猜的。

---

## 4. 实现

### 4.1 协议与时序

```
nova_entry → nova_task 等 fw_ready()（UI app 1、live-view 内存模式 0x18、present 站点原样）
          → 本模块：ramdump_run()          ← 新增，装 hook 之前，全新启动（first==1）且非安全启动
              ├ 只读打开 a:\GX9DUMP 失败 → 直接返回（零写、零删、零建文件）
              ├ 打开/建 a:\GX9RAM.BIN 失败 → 返回，标记保留（下次开机再试）
              ├ 写 16 B 头 → 成功即删 a:\GX9DUMP（防"读坏地址→重启→再 dump"死循环）
              ├ 逐块：8 B 块头 + 数据（8 KiB 分块写，块间/块内都查 20 s）
              ├ 停止（超时/超量/写错）→ seek 回 0 重写头（块数=已完成块数）+ 写 .ERR
              ├ 关闭 .BIN → 写 .LOG（一行摘要）
              └ 返回 void，启动继续（boot_marker / nova_bringup / 装 hook 照旧）
```

**零副作用**：没有标记时唯一的卡操作是"只读打开 `a:\GX9DUMP`"——这是"检查标记是否存在"本身。
模块不会创建、写入、删除或列举任何卡上的东西（host 单测用"打开/写/删计数"钉死这一点）。

**调用点**：`src/fw.c` `nova_task()`，`nova_boot.t_lv = sys_ticks();` 之后、
`if (nova_boot.stage != NB_SAFE)` 块内、`boot_marker()` 之前：

```c
        if (first) ramdump_run();
```

- 在 `fw_ready()` 的等待循环**之后**（相机已就绪），在 `nova_bringup()`（装 key hook、应用设置）
  **之前**；
- `first == 0`（热重启）不 dump；
- 安全启动（按住 DISP.、`NB_SAFE`）不 dump。

### 4.2 文件格式（小端）

```
偏移 0   5B  'G','X','R','A','M'
偏移 5   2B  version = 1 (u16)
偏移 7   1B  reserved = 0
偏移 8   4B  block_count (u32)      ← 实际写入的完整块数（中途停止时可能 < 计划数）
偏移 12  4B  plan_crc (u32)         ← 已写入的 8 B 块头依次拼起来的 CRC-32
偏移 16  每块: addr (u32) | len (u32) | len 字节 RAM
```

- `plan_crc`：CRC-32/IEEE（反射多项式 `0xEDB88320`，初值/终值异或 `0xFFFFFFFF`），对象是
  **文件里实际出现的 8 字节块头序列**（完整 dump 时 = 整个计划）。生成器用
  `zlib.crc32(8B 头, 上一个 crc)` 计算，C 端用同算法逐块累计，单测里两者对上（`0xe4ba0bb7`）。
- **部分 dump 的判读**：以头部 `block_count` 为准；文件尾可能有一个"写到一半"的块（超时/写错
  发生在块中间），解析器按 `block_count` 截断即可。若头部回填失败（`seek` 失败，极小概率），
  `block_count` 仍是计划数，此时用文件长度判断（`16 + Σ(8+len)`）。
- 每个块 `addr` 都是 1 KiB 对齐，`len` 都是 1 KiB 的整数倍。

### 4.3 失败处理

| 情况 | 行为 | 卡上留下 |
|---|---|---|
| 无标记 | 立即返回 | 无 |
| 标记在、`GX9RAM.BIN` 建不了（无卡/只读） | 返回；**标记保留**，下次开机重试 | 标记 |
| 头写失败 | 停止；标记保留 | 标记（可能空文件） |
| 块写失败 | 停止、回填头、写 ERR | `BIN`（部分）+ `ERR` + `LOG` |
| 20 s 到 | 同上 | 同上 |
| 8 MiB 到 | 同上 | 同上 |
| 删标记失败 | 忽略 | 标记（下一次会再 dump 一遍） |

所有路径都**不返回错误码**给主流程（`ramdump_run()` 是 `void`），也不 `dly_tsk` 长等。
诊断数据可通过 `ramdump_get_result()` 读（`status/blocks_done/blocks_plan/bytes/ms/crc`），
目前没有接到 USB mailbox，留给以后的 PC 工具。

### 4.4 删除时机的偏离（写清楚）

任务要求"**写完后**删除标记文件"。实现里把删除**提前到"输出文件头写成功"之后、开始读 RAM 之前**：

- 目的：dump 要读真实 RAM，如果某个地址未映射导致 data abort，相机会重启；标记若还在，
  下次开机又 dump，**带卡就会无限重启**。提前删标记后，最坏情况只是"这次没 dump 成"。
- 对"避免每次开机都 dump"的目标等价：模块返回时标记一定已经不在（除了上面表格里"建不了文件 /
  头写失败"两种根本没有开始 dump 的情况，此时保留标记正是为了重试）。
- 单测覆盖：`dump: exactly one remove (the marker)`、`timeout: marker removed`、
  `open: marker kept for a later boot`。

---

## 5. 补丁 `port/gx9/patches/36-ramdump.patch`

| 文件 | 变更 | hunk |
|---|---|---|
| `src/ramdump.h` | 新增：协议/格式/平台钩子/结果结构 | 1（新文件） |
| `src/ramdump.c` | 新增：实现 + 生成的 13 块表 | 1（新文件） |
| `src/fw.c` | `#include "ramdump.h"`；`nova_task()` 里 `if (first) ramdump_run();` | 2 |
| `build.sh` | `LIST` 末尾加 `ramdump`（release/test 都编，两个链接都带上） | 1 |

- 22,401 B / 5 hunk；`patch -p1` 干净应用，应用结果与 `build/gx9/tree_dump/` 逐字节一致（已验证）。
- **应用顺序**：本补丁的 `fw.c` hunk 上下文包含 `34-boot-blockers` 引入的 `#if NOVA_FW == FWID_GX9_ID`
  段，所以必须按编号顺序（20→36）应用；`apply_patches.sh` 的 `*.patch` glob 顺序满足这一点。
- 没有改 `repo/`，没有改主树 `build/gx9/tree`；`src/ramdump.c/.h` 只存在于补丁和
  `build/gx9/tree_dump/` 里。
- `build/gx9/tree_dump/` 的来法（说明为什么不是"从空树跑 apply_patches"）：当前主树
  `build/gx9/tree` 是"rewrite_gx9.py 的产物 + 20..35 + pstyle 补丁"的最终态；`apply_patches.sh`
  对 31 号的"已应用"判断在 35 号改了同一文件后是顺序敏感的（`patch -R --dry-run` 会报 CONFLICT），
  所以 `tree_dump` = **主树副本 + 36**。这样等价于"全部补丁（含 36）"，且不动主树。
- 没有把 host 单测放进补丁：它只在 `build/gx9/tree_dump/host/`，不参与固件链接。

---

## 6. 编译验证

`build/gx9/tree_dump`（= `build/gx9/tree` 副本 + `36-ramdump.patch`）：

```sh
. tools/env.sh
cd build/gx9/tree_dump
./build.sh 0x00a13000
```

结果（`/tmp` 日志 + `out/`）：

| | 大小 | `_end` | 上限 |
|---|---|---|---|
| release `out/NOVA.BIN` | **607,084 B**（+4,536 B vs 主树 602,548 B） | `0x00B0AFAC` | `0x00B33000`（余 163,924 B） |
| release payload `out/GX80LDR_nova.BIN` | 608,500 B | `0x00B0B3AC` | 余 162,900 B |
| test `out/test/NOVA.BIN` | 612,204 B | `0x00B0CDAC` | 余 156,244 B（test payload 613,620 B → 余 155,220 B） |

- **0 个 error**；只有主树本来就有的 `lease_n/was_open/...` 类 warning（与本次改动无关）。
- `out/nova.sym` / `out/nova_payload.sym` 里有 `T ramdump_run` 和 `RAMDUMP_PLAN`，确认真的进了
  NOVA.BIN 和 payload 两个镜像。
- 字面量门禁：`check_literals.py --tree build/gx9/tree_dump` 仍是 **639 处 / 524 地址**（与主树
  一致）——新表里只有 GX9 地址，没有引入任何 v1.2 字面量。
- 单文件编译无警告：`clang ... -Wall -Wno-... -c src/ramdump.c`（目标 `armv7a-none-eabi`）。

---

## 7. host 单元测试

位置：`build/gx9/tree_dump/host/`（`test_ramdump.c` + `build_test.sh`；不参与固件）。
文件 API 换成内存模型，RAM 内容 = 地址的确定性函数（`model_byte()`），因此能逐字节验证。

```sh
sh build/gx9/tree_dump/host/build_test.sh
# 或手动（llvm-mingw 的 ld.lld 是 shell wrapper，clang 在 Windows 上无法 exec，脚本用 ld.lld.exe 手链接）
```

覆盖：

| # | 场景 | 断言 |
|---|---|---|
| 1 | 无标记 | `RD_NO_MARKER`；**打开/写/删计数全 0**；不产生任何输出文件；只查一次标记 |
| 2 | 有标记 | `RD_OK`；magic/version/块数=13；每个 8 B 块头 = `out/ramdump_plan.tsv`；每个字节 = RAM 模型；`plan_crc=0xe4ba0bb7` 与块头一致；文件大小 = 16 + Σ(8+len) = 442,488 B；`.LOG` 有 `GXRAM v1 ok ... blocks=13/13`；标记被删；只删一次 |
| 3 | 建不了输出文件 | `RD_OPEN_FAILED`；**标记保留**；零写零删 |
| 4 | 超时（ticks 每次 +7 s） | `RD_TIMEOUT`；头部块数 = 已完成块数；`.ERR` 说 timeout；`.LOG` 记 `err:timeout`；已完成块是计划的正确前缀；标记已删 |
| 5 | 写失败（第 5 次写注入 -1） | `RD_IO_ERROR`；`.ERR` 说 io；`.LOG` 记 `err:io`；不崩溃；标记已删 |
| 6 | 8 MiB 上限（`-DRAMDUMP_MAX_BYTES=0x40000` 变体） | `RD_CAP`；停在计划中间；头部块数一致；`.ERR`/`.LOG` 说明 cap；标记已删 |

实测：full 变体 **34 项全 PASS**，cap 变体 **10 项全 PASS**（输出见 `/tmp` 运行记录，命令可复跑）。

> 为什么手写链接：`tools/llvm/bin/ld.lld` 在 Windows 上是个 208 B 的 shell wrapper，旁边的
> `ld.lld.exe` 才是真 PE；clang 优先 exec wrapper 会报
> `Couldn't execute program ...ld.lld: Unknown error (0xC1)`。`host/build_test.sh` 用
> `clang -c` + `ld.lld.exe` 直接链接（crt/lib 参数与 clang `-###` 输出一致），并已用 hello
> world 验证过链接链可用。

---

## 8. 真机上怎么用（等 NOVA 真跑起来之后）

### 8.1 放什么

1. 卡根目录放一个**空文件** `GX9DUMP`（无扩展名、8.3 合法，7 个字符；内容无所谓）。
2. 正常用 NOVA 卡开机（派发器 + `NOVA12.BIN`/`NOVA13.BIN` 那套布局）。
3. NOVA 在 `fw_ready()` 之后看到标记 → 写 dump → 删标记。

### 8.2 期望产物

| 文件 | 内容 |
|---|---|
| `a:\GX9RAM.BIN` | 16 B 头 + 13 块（完整时 **442,488 B** = 16 + 442,368 + 104） |
| `a:\GX9RAM.LOG` | `GXRAM v1 ok blocks=13/13 bytes=442368 ms=<耗时> crc=0xe4ba0bb7` |
| `a:\GX9RAM.ERR` | 只在超时/超量/写错时出现，说明原因和已完成块数 |
| `a:\GX9DUMP` | **消失**（正常或中断都会消失；只有"建不了文件/头写失败"才保留） |

### 8.3 怎么解析

```python
import struct, zlib
d = open('GX9RAM.BIN', 'rb').read()
assert d[:5] == b'GXRAM', 'not a NOVA-GX9 RAM dump'
ver, = struct.unpack_from('<H', d, 5)
n, plan_crc = struct.unpack_from('<II', d, 8)
print('format', ver, 'blocks', n, 'crc', hex(plan_crc))
off, c = 16, 0
for i in range(n):
    addr, ln = struct.unpack_from('<II', d, off)
    c = zlib.crc32(d[off:off + 8], c)
    print(i, hex(addr), ln, 'bytes', 'first=', d[off + 8:off + 16].hex())
    off += 8 + ln
assert c == plan_crc, (hex(c), hex(plan_crc))
print('ok', n, 'blocks', off, 'bytes of', len(d))
```

### 8.4 怎么用它缩小字面量

1. **核对候选**：每个块内候选地址的语义来自 `out/ramdump_plan.tsv` 第 3 列；把 dump 里该地址的
   值与 GX80 对应字面量的语义比（例如 `0x1f600c8`（Cinelike 样式字节）→ `0x613b5a0`，看那个
   字节是否在 0..9；`0x1d004b4`（TCB 基址）→ `0x61fdc00`，看头 4 字节是不是 `'THRD'`=0x54485244）。
2. **做差分**：同一块在"拍照 / 录像 / 回放"三种状态下各 dump 一次（改卡上内容不变，只是重新
   放标记 + 重整机），对 `mode_state.tsv` 的地址看变化值——比 USB 差分快得多。
3. **看指针**：字面量如果是数据结构指针，dump 里搜"指向片内地址的 u32"（`0x03e80000..0x047f0000`
   和 RAM 窗口），能反推结构关系。
4. 覆盖不到的 309 个 RAM 地址：先在静态映射上补候选，再把候选加进
   `ram_map.tsv`/`ram_candidates_v3.tsv`，重跑 `tools/gen_ramdump_plan.py` 出新的计划 + 新补丁。

### 8.5 出问题怎么办

- 开机**反复重启**：立刻取卡，在 PC 上删除 `GX9DUMP`（以及 `GX9RAM.*`），再插卡；本模块不会在
  没有标记时碰卡。
- 只有 `GX9RAM.BIN` 没有 `GX9RAM.LOG`：这次在读 RAM 时 abort 了（标记已被提前删掉，所以不会
  循环）。保留 BIN 的头部/已完成块，配合 `gx9_toc.json` 判断是哪个块；把该块从计划里去掉再试。
- `GX9RAM.ERR` 说 timeout：卡太慢或块太多；先看 `blocks=x/13`，可以只保留前几块重试。
- `GX9RAM.LOG` 里 `crc=` 与生成的 `plan_crc` 不同：相机里跑的 NOVA 不是这份计划生成的版本
  （旧固件/旧补丁），重新出卡再试。

> 再次强调：**现在 NOVA 还没有在 GX9 上跑起来**（门禁仍拒 639 处字面量、映射 347/917）。
> 本模块只保证"跑起来那天，诊断数据能自己落到卡上"，不是现在就能上机的东西。

---

## 9. 风险、边界、红线

| 项 | 说明 |
|---|---|
| 读未映射 RAM | 13 块中 9 块有 `out/ram_reads/` 真机读回；`0x3ea2400/0x3eb5800` 是设置区、`0x61fdc00` 是 kernel TCB、`0x6219000` 是 key word 候选——都是结构/内核地址，不是随机猜的。但仍不能 100% 保证运行时不 fault；已用"提前删标记"把最坏后果限制为"这次没 dump 成" |
| 不写 flash / EEPROM | 模块只写卡（FAT 文件），没有任何 flash/EEPROM 写；不碰 `0x70` opcode、不碰 `0x40000000` |
| 不改 `repo/` / 主树 | 只写 `build/gx9/tree_dump/`、`port/gx9/patches/36-ramdump.patch`、`out/ramdump_plan.tsv`、`reports/ramdump.md` |
| 卡空间 | 完整 dump 442,488 B + LOG；8 MiB 上限保证最坏也不会写爆一张正常卡 |
| 启动时长 | 有标记时最坏 +20 s（仅一次）；无标记时只有一次只读 open，微秒级 |
| 录制中 | 调用点在 `fw_ready()` 之后、任何录制开始之前，且模块只跑一次；不会和录制抢文件系统 |
| 安全性 | 只读 RAM，不执行 RAM 内容；不联网；不解析卡上除"标记是否存在"以外的任何文件 |

---

## 10. 复现清单

```sh
cd nova-gx9

# 1) 计划（读 5 张表 + 4 个结构，写 out/ramdump_plan.tsv，打印 C 表/统计）
python build/gx9/tree_dump/tools/gen_ramdump_plan.py --c

# 2) 补丁（对主树副本应用；应用结果与 tree_dump 逐字节一致）
T=$(mktemp -d) && cp -r build/gx9/tree/. "$T"/ && (cd "$T" && patch -p1 < ../../../port/gx9/patches/36-ramdump.patch)

# 3) 编译
. tools/env.sh && cd build/gx9/tree_dump && ./build.sh 0x00a13000

# 4) 单测（full + cap 两个变体）
sh build/gx9/tree_dump/host/build_test.sh

# 5) 门禁（应仍是 639 处 / 524 地址）
python port/gx9/check_literals.py --tree build/gx9/tree_dump
```

产物：

```
out/ramdump_plan.tsv                         13 行块表（block_addr/size/why/covers_literals）
port/gx9/patches/36-ramdump.patch            22,401 B，5 hunk
build/gx9/tree_dump/src/ramdump.c|.h         补丁内容（只存在于补丁和这棵树里）
build/gx9/tree_dump/host/test_ramdump.c      单测
build/gx9/tree_dump/host/build_test.sh       单测构建/运行
build/gx9/tree_dump/host/ramdump_test(_cap)  单测二进制
build/gx9/tree_dump/out/NOVA.BIN             607,084 B（release）
reports/ramdump.md                           本文件
```

---

## 11. 证据索引

| 结论 | 证据 |
|---|---|
| `region=ram` 474 处 / 380 地址、门禁 639/524 | `port/gx9/check_literals.py --tree build/gx9/tree`（本报告现场重跑） |
| 381 个 RAM 地址（rewrite 口径） | `build/gx9/rewrite_summary.json` / `reports/ram-scout.md` §1.1（423/383/381 三个数别混） |
| 候选地址 | `out/ram_map.tsv`、`out/ram_candidates_v2.tsv`、`out/ram_candidates_v3.tsv`、`out/mode_state.tsv`、`out/settings_final.tsv` |
| 读回证据 | `out/ram_reads/*.bin`（1 KiB/块）、`out/ram_reads_summary.tsv` |
| TCB 常量 `0x061FDC00/237/0x144` | `port/gx9/patches/33-tcb-gx9.patch`、`reports/fwdisp-gx9.md` §3 |
| key word `0x062191A8`、`0x621933C` 不是它 | `fw.c:518-539`（GX9 段）、`reports/boot-blockers.md` §3.2 |
| 设置块/字段 | `out/settings_final.tsv`、`reports/gx9-memory-map.md` |
| 菜单活表 | `reports/gx9-memory-map.md`、`out/ram_reads/05eb*.bin` |
| 文件 API 地址 | `build/gx9/tree/sdk/gx80.h`（= `port/gx9/sdk/gx9.h`） |
| `p_file_*` / `RUN_PATH` 写法 | `build/gx9/tree/src/fw.c:115-131,469` |
| 诊断文件模式来源 | `reports/zh-cn-fork.md`（zh-cn fork 的 `CNDUMP`/`CNBITS.BIN`） |
| 编译/单测 | `build/gx9/tree_dump/out/`、`build/gx9/tree_dump/host/`、现场命令输出 |
