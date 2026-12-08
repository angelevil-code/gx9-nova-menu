# GX9 补洞 dump（A/B/C/D 四批，卡上 `STATE.TXT` 选批）

> 2026-12-06 · NOVA-GX9 · 角色：补洞 dump 载荷
> 交付（仅三件）：[payload_hole.c](../port/gx9/payload_hole.c)（405 行）、`out/GX9LDR_HOLE.BIN`（1,968 B）、本文件。
> **未改** `repo/`、`build/gx9/tree`、`_todo.json`、任何既有产物；未写闪存；只读 RAM + 写卡。
> 标注：`[O]` 直接观测、`[D]` 机械推导、`[I]` 推断（上机前必须验证）。

---

## 0. 一页纸

| 问题 | 答案 |
|---|---|
| 几批 | **4 批**（A/B/C/D），共 6 个计划块 |
| 每批多大 | A **15.5 MiB**、B **16 MiB**、C **14.676 MiB**（8.676 + 6）、D **8 KiB** |
| 总量 | 数据 **48,427,008 B = 46.184 MiB**；卡上 4 个 BIN 合计 **48,427,120 B** |
| 怎么选批 | 卡根 `STATE.TXT` 写一个字母 `A`/`B`/`C`/`D`（大小写均可）；改一个字母 = 下一批 |
| 一次开机 | 是。每批一次插卡开机，载荷在卡挂载回调里跑完即写盘 |
| 每批多久 | [I] A/B/C 各约 **20–60 s**（慢卡到 90 s），D 约 **2–5 s**；以 `.LOG` 里的 `ms=` 为准（本次载荷自带计时） |
| 产物 | `GX9RA<X>.BIN`（GXRM v1）+ `.PRG` / `.LOG` / `.DON` / `.TRY` |
| 覆盖 | display-dump 列出的 3 个洞 **全部**（15.5 + 24.676 + 6 MiB）+ 2 个 1 KiB 级样本 |
| 验证 | 1,968 B；**0 重定位**；只有 `.text`/`.rodata`；unicorn **162/162** 断言通过；重编逐字节相同 |

**一处必须说明的修正** `[D]`：任务文字写 “C：`0x06B53000`+8.7 MiB（后半）”。`0x06B53000` 只在洞内
**8 MiB** 处（`0x06B53000 - 0x06353000 = 0x800000`），而 B 已从 `0x06353000` 采 16 MiB 到 `0x07353000`。
若 C 仍按精确值 `0x8AD000`（= 8.676 MiB，即“8.7”的舍入）从 `0x06B53000` 起，它会与 B **重叠
`0x06B53000..0x07353000`（8 MiB）**，并在 **`0x07400000..0x07C00000`（8 MiB）** 留下永久空白。
连续的切法是 C 从 **`0x07353000`**（洞起点 +16 MiB）起、长 **`0x8AD000`**，正好到 `0x07C00000`。
本载荷按连续切法实现（[payload_hole.c:76-78](../port/gx9/payload_hole.c#L76-L78)）。

**为什么新增 `payload_hole.c` 而不是改 `payload_ramdump*.c`**：本次写盘范围被限定为
`port/gx9/payload_hole*.c` / `out/GX9LDR_HOLE.BIN` / 本文件；`payload_ramdump{,2,3}.c` 是既有 dump 的
证据链，保持不动。四张 PLAN 原样放进新载荷（[payload_hole.c:70-83](../port/gx9/payload_hole.c#L70-L83)）。

---

## 1. 覆盖图

```
地址轴（只画洞与相邻的已采窗口）
0x04B4A000  D  |4K|                          字体块目录指针区（0x04B4A4C4..A550）
0x058CE000  D  |4K|                          OSD 文本对象回调 0x058CE518
0x06353000  B  |================ 16 MiB ================| 0x07353000
0x07353000  C  |==== 8.676 MiB ====| 0x07C00000
0x07C00000  ── GX9RAM3 窗口 A（已采 4.5 MiB，display-dump 判为资源区）
0x08080000  A  |================= 15.5 MiB =================| 0x09000000
0x09000000  ── GX9RAM3 窗口 B（已采 10 MiB，display-dump 判为资源区）
0x09A00000  C  |=== 6 MiB ===| 0x0A000000
```

| 洞 / 样本 | 区间 | 大小 | 覆盖批 | 依据 |
|---|---|---|---:|---|
| 洞 1 | `0x08080000..0x09000000` | `0x00F80000` = 15.5 MiB | **A** | 正好放得下 `2×1280×720×4 = 7,372,800 B` 双缓冲（display-dump §7.2-2） |
| 洞 2 | `0x06353000..0x07C00000` | `0x018AD000` = 24.676 MiB | **B + C(块1)** | 旧 full dump 止于 `0x06353000`，GX9RAM3 起于 `0x07C00000`（display-dump §0/§7.2-2） |
| 洞 3 | `0x09A00000..0x0A000000` | `0x00600000` = 6 MiB | **C(块2)** | GX9RAM3 窗口 B 止于 `0x09A00000`；RAM ≥ `0x0A000000` 已被 memprobe 证可读 |
| 样本 D1 | `0x04B4A000..0x04B4B000` | 4 KiB | **D** | 字体块目录的 18 个指针全在 `0x04B4A4C4..0x04B4A550`（display-dump §2.3-1） |
| 样本 D2 | `0x058CE000..0x058CF000` | 4 KiB | **D** | OSD 文本对象 `+0x04` 回调 = `0x058CE518`（display-dump §2.3-5、§7.2-3） |

洞 2 的连续性（`[D]`，就是 §0 那条修正的算术）：

```
0x06353000  B 起始
0x07353000  B 结束 = 0x06353000 + 0x01000000
0x07C00000  洞结束 = 0x07353000 + 0x008AD000
B + C(块1) = 0x01000000 + 0x008AD000 = 0x018AD000 = 洞 2 全长
```

---

## 2. 四个批次

| 批 | 卡上 BIN | 计划块（addr + len） | 数据量 | BIN 字节 | 1 MiB 步数 | 覆盖 |
|---|---|---|---:|---:|---:|---|
| **A** | `GX9RAA.BIN` | `0x08080000 + 0x00F80000` | 15.5 MiB | 16,252,952 | 16 | 洞 1，精确 |
| **B** | `GX9RAB.BIN` | `0x06353000 + 0x01000000` | 16 MiB | 16,777,240 | 16 | 洞 2 前半 |
| **C** | `GX9RAC.BIN` | `0x07353000 + 0x008AD000`；`0x09A00000 + 0x00600000` | 14.676 MiB | 15,388,704 | 9 + 6 = 15 | 洞 2 后半 + 洞 3，精确 |
| **D** | `GX9RAD.BIN` | `0x04B4A000 + 0x1000`；`0x058CE000 + 0x1000` | 8 KiB | 8,224 | 2 | 字体目录 + OSD 回调样本 |
| **合计** | | 6 块 | **46.184 MiB** | **48,427,120** | **49** | 3 个洞全覆盖 |

> BIN 字节数 = `16`（GXRM 头）+ `8×块数`（块头）+ 数据量；与 display-dump §1 的格式实测一致。

### 2.1 每批干什么

- **A（`0x08080000`，15.5 MiB）**：最像帧缓冲的洞。若 GX9 的 LCD 面是线性 1280×720 ARGB8888，
  两个面各 `3,686,400 B`（3.516 MiB），双缓冲共 `7,372,800 B`（7.031 MiB），这个洞放得下 **2.2 份**。
  采完先找“两块 3.5 MiB 的镜像/近似镜像”，再按 18 种几何逐 4 KiB 偏移扫。
- **B（`0x06353000`，16 MiB）**：最大空白的前 16 MiB。旧 full dump 的最后一块是
  `0x06352C00+0x400 = 0x06353000`，所以 B 的起点与旧 dump **无缝**。
- **C（`0x07353000` 8.676 MiB + `0x09A00000` 6 MiB）**：洞 2 的尾巴 + RAM 顶 6 MiB。
  `0x09A00000..0x0A000000` 是显示引擎/驱动表的高概率区（靠近内核/loader 分配）。
- **D（两个 4 KiB）**：不是图像窗口，是**结构样本**。
  - `0x04B4A000`：读字体块目录本身。目录项格式已由 display-dump 实测为
    `u32 ptr | char[4] name（倒序） | u32 a | u32 b`，18 项，名字是 `FONT/SIZE/CHAR/BITM/DWID/SWID/COMM/…`。
  - `0x058CE000`：覆盖 `0x058CE518`——活 OSD 文本对象 `0x07F94140` 的 `+0x04` 回调。拿到它就能判断
    回调是不是 Thumb 代码指针、落在哪个已解密节，再从那里摸光栅化路径。

### 2.2 每批多久

**先说证据边界** `[O]`：仓库里没有“卡写吞吐”的实测数字。已知的硬事实是
`out/ramdump/GX9RAM3.BIN` **15,204,384 B 已在真机一次写完并成功上卡**——所以 A 的 15.5 MiB 与 B 的 16 MiB
不是没跑过的量级，只比已验证的多 1–6%。

**估算** `[I]`：载荷按 8 KiB 一次 `fs_write`（沿用 `payload_ramdiff.c` 验证过的粒度）。嵌入式 FAT 单线程
8 KiB 写的常见有效吞吐约 **0.3–1.0 MiB/s**；再算上每 1 MiB 一次 `.PRG` 重写（open/truncate/write/close）：

| 批 | 数据 | 8 KiB 写次数 | 状态重写 | 纯写入 [I] | 含开机/状态开销 [I] |
|---|---:|---:|---:|---:|---:|
| A | 15.5 MiB | 1,984 | 16 | 16–52 s | **20–60 s** |
| B | 16 MiB | 2,048 | 16 | 16–53 s | **20–60 s** |
| C | 14.676 MiB | 1,879 | 15 | 15–49 s | **20–60 s** |
| D | 8 KiB | 2 | 2 | <1 s | **2–5 s** |

- 慢卡（~0.2 MiB/s）时 A/B/C 可能到 **90 s**；不要在第 30 秒就拔电。建议第一次每批至少等 **2 分钟**。
- 开机本身 +3–5 s；载荷在卡挂载回调里，屏幕黑/开机慢是预期，不是死机。
- **本次载荷自带计时**：`sys_ticks` 取开始/结束 tick，差写进 `GX9RA<X>.LOG` 的 `ms=`。
  A 跑完把 `ms` 换算成 `16,252,928 / ms` 就是真实吞吐；B/C 的估计立刻能收到 ±10%。
  如果 `sys_ticks` 在这个上下文不前进，`ms=0`——不影响数据，只影响计时。

---

## 3. 用户操作（每批一次开机）

### 3.1 准备（PC）

1. 卡根目录放 **`GX9LDR.BIN`** = `out/GX9LDR_HOLE.BIN`（全大写，FAT32）。
2. 卡根目录放 **`STATE.TXT`**，内容**只有一个字母**：`A` 或 `B` 或 `C` 或 `D`（后面带换行/空格都行，大小写都行）。
   - 内容不是 `A`–`D`（例如旧实验留下的 `1`、`0`）→ 载荷**什么都不做**（fail-closed，连 RAM 都不读）。
3. 卡上留 ≥ **60 MB** 空闲（本批最大 16.8 MB；四批都留在卡上约 46.2 MB）。

### 3.2 每批

| 步 | 操作 |
|---|---|
| 1 | 插卡，**开机**。等它自然完成（比平时慢；黑屏/卡住感是预期） |
| 2 | **不要中途拔电、拔卡**。第一次给 2 分钟 |
| 3 | 关机，取卡，插 PC |
| 4 | 确认卡上有 `GX9RA<X>.BIN`、`.LOG`、`.DON`；`GX9RA<X>.LOG` 以 `GX9HOLE ok` 开头 |
| 5 | 下一批：**只改 `STATE.TXT` 的一个字母**，其他文件不用删，回到第 1 步 |

四批各一次开机，顺序随便；建议先跑 **D**（2–5 秒、风险最小），确认协议通了再跑 A/B/C。

### 3.3 卡上文件

| 文件 | 何时出现 | 内容 |
|---|---|---|
| `GX9RA<X>.BIN` | 每批 | GXRM v1：`16 B 头 + 每块 addr,len + 数据`（交错） |
| `GX9RA<X>.PRG` | 每批，**truncate-write** | **永远只有最后一行**：`START <X>` → `TRYING <addr>` → `LASTOK <end>` → `DONE …` / `FAIL …` |
| `GX9RA<X>.TRY` | **第一次读 RAM 之前** | `TRY\n`；下次开机看到它就**直接返回**（防“一读就崩、每次开机都重试”的引导循环） |
| `GX9RA<X>.DON` | 只有**完整成功**后 | `DONE\n`；下次开机看到它就跳过（不重复写 16 MiB） |
| `GX9RA<X>.LOG` | 结束时 | `GX9HOLE ok bytes=<dec> blocks=<dec> ms=<dec>` 或 `GX9HOLE fail addr=<hex8> rc=<hex8> bytes=<dec> ms=<dec>` |

**truncate-write 的意思**（`PAYLOAD-RULES.md` 第 8 条）：每次 `fs_open(mode=1)` 都清空旧内容，所以 `.PRG`
不保留历史，只反映**最后一步**。这正好是我们要的：

- 正常完成：`.PRG` = `DONE 00f80000 00000001`
- 读到一半相机挂了：`.PRG` = `TRYING 06b53000`（举例）——这就是死掉的 1 MiB 块起点。

### 3.4 半途失败 / 重跑

- **没有 `.DON`，有 `.TRY`** = 这次没跑完（或跑到一半相机重启）。
  1. 取卡，**先删 `STATE.TXT`**（或删 `GX9RA<X>.TRY`）再开机——否则每次开机都会在同一地址重试。
  2. 看 `.PRG` 最后一行 `TRYING <addr>`，把地址记下来（这就是要排除的 1 MiB 块）。
  3. `GX9RA<X>.BIN` 是截断的前缀，**不要**拿去当完整 dump 分析。
- **重跑同一批**：删 `GX9RA<X>.DON` **和** `GX9RA<X>.TRY`，并把旧 `.BIN` 改名/移走（新开机会截断同名文件）。
  只删 `.DON` 不够——`.TRY` 还在就仍然跳过。

---

## 4. 载荷做了什么（指回代码）

| 行为 | 位置 | 说明 |
|---|---|---|
| 读 `a:\STATE.TXT` | [payload_hole.c:123-134](../port/gx9/payload_hole.c#L123-L134) | `fs_open(2,0)` + 一次 `fs_read`，只认 `A`–`D`；其它值直接 `return 0` |
| 选 PLAN | [payload_hole.c:329-339](../port/gx9/payload_hole.c#L329-L339) | 四张 `static const` 表，返回指针 + 块数 |
| `.DON` / `.TRY` 跳过 | [payload_hole.c:145-149](../port/gx9/payload_hole.c#L145-L149) | 只有**读**打开；存在即返回，不写、不读 RAM |
| `START` + 建 `.TRY` | [payload_hole.c:151-155](../port/gx9/payload_hole.c#L151-L155) | `.TRY` 在**第一次 RAM 读之前**创建 |
| GXRM v1 头 | [payload_hole.c:162-166](../port/gx9/payload_hole.c#L162-L166) | `hdr[0..3]` 全部初始化：magic `GXRM`、`ver=1`、`count`、`crc=0`；修掉 `payload_ramdump3.c` 把 `hdr[5..7]` 留成栈垃圾的问题（display-dump §1） |
| 每块：块头 → 分步 | [payload_hole.c:291-327](../port/gx9/payload_hole.c#L291-L327) | 8 B `addr,len`，然后 1 MiB 一步 |
| **先 `TRYING` 再读** | [payload_hole.c:307-310](../port/gx9/payload_hole.c#L307-L310) | `.PRG` 重写失败 → 这一步**不读**，直接中止（fail-closed） |
| 8 KiB 流式写 + 短写续写 | [payload_hole.c:311-324](../port/gx9/payload_hole.c#L311-L324) | `fs_write` 从 RAM 地址直接取数；`w<n` 就从 `addr+w` 继续 |
| 结束写 `.LOG` / `.DON` | [payload_hole.c:186-197](../port/gx9/payload_hole.c#L186-L197) | 失败写 `.LOG fail`，**不**建 `.DON`；`.TRY` 保留 |
| 计时 | [payload_hole.c:170-183](../port/gx9/payload_hole.c#L170-L183) | `sys_ticks` 前后差，写 `.LOG` 的 `ms=` |

几个实现细节：

- **只读 RAM**：载荷没有一条 `str` 到 RAM；数据只经 `fs_write` 由固件从 RAM 拷到卡。
- **没有可写全局**：整份镜像只有 `.text` + `.rodata`，链接脚本丢弃 `.bss`，所以 loader 的 cache clean
  覆盖全部要读的内容。
- **失败码**：`0xE0` = 块头写失败；`0xE1` = `.PRG` 打不开/写不进；其它 `rc` 是 `fs_write` 的原样返回值
  （典型 `fs` 错误是 `0x8000xxxx`）。
- **不做 `fs_seek` 回填 count**：少一个固件调用就少一处风险；没跑完的 BIN 本来就不该进分析器，
  `.PRG` 才是失败现场。

---

## 5. 构建与离线验证

### 5.1 构建（可复跑）

```bash
cd D:/deepseek-harness/default-workspace/nova-gx9
. tools/env.sh
mkdir -p /tmp/gx9hole
clang --target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -mfloat-abi=soft \
      -O1 -fno-inline -ffreestanding -fno-builtin -nostdlib -fno-pic \
      -mno-unaligned-access -Wall -Wextra \
      -c port/gx9/payload_hole.c -o /tmp/gx9hole/hole.o
tools/llvm/bin/ld.lld.exe -T port/gx9/payload_ramdump.ld --entry=entry \
      /tmp/gx9hole/hole.o -o /tmp/gx9hole/hole.elf
tools/llvm/bin/llvm-objcopy.exe -O binary /tmp/gx9hole/hole.elf /tmp/gx9hole/hole.raw
{ printf 'GXLD\0\0\0\0'; cat /tmp/gx9hole/hole.raw; } > out/GX9LDR_HOLE.BIN
```

> `ld.lld` 在 Windows 上是个 shell wrapper，必须用旁边的 `ld.lld.exe`（`reports/ramdump.md` §7 的同一个坑）。

### 5.2 产物事实 `[O]`

| 项 | 值 |
|---|---|
| 文件 | `out/GX9LDR_HOLE.BIN` |
| 大小 | **1,968 B**（远小于 1 MiB 上限） |
| sha256 | `b1e4474ef605dcb99b386afa2b1bcad5a46360787438fe6ed45b2e80137288e1` |
| 头 8 B | `47 58 4c 44 00 00 00 00`（`GXLD` + 0） |
| `entry` | `0x00A13008`（ELF entry `0xa13009`，Thumb） |
| 节 | `.text` `0x694` + `.rodata` `0x114`；**无** `.data`/`.bss` |
| 重定位 | `llvm-readelf -r`：**There are no relocations in this file.** |
| 禁止常量 | 全文件任意 4 字节窗口 **没有** `0x40000000` |
| 可复现 | 重编后与现产物**逐字节相同**（同一 sha256） |
| 编译告警 | **0**（`-Wall -Wextra`） |

### 5.3 unicorn 冒烟（真二进制，不是 Python 重写）

环境：unicorn 2.1.4，直接执行 `out/GX9LDR_HOLE.BIN`，只把 `fs_open/fs_read/fs_write/fs_close/sys_ticks`
换成 stub；RAM 用 98 MiB 的确定性图案（`0x03E00000..0x0A000000`）。结果 **162/162 断言通过**：

1. **四批 happy path**：GXRM `magic/ver=1/count`、每个块 `addr,len`、块数据与 RAM 逐字节相同、
   `consume == 文件大小`、`DONE <bytes> <blocks>`、`.LOG` 的 `bytes/blocks/ms=3000`、`.DON`/`.TRY` 内容。
2. **顺序**：每一次 RAM 读之前，`.PRG` 的最后一次写必须以 `TRYING ` 开头（逐事件检查，不是只看最终文件）。
3. **只读**：全程没有任何一次写落在 `0x03E00000..0x0A000000`；没有执行 payload 之外的指令；
   只调到 5 个允许的 stub。
4. **选择器 fail-safe**：没有 `STATE.TXT` / 内容是 `X` → 零文件、零 RAM 读；小写 `d` → 正确跑 D 批、
   文件名大写 `GX9RAD.BIN`；`.DON` 或 `.TRY` 已存在 → 立即返回、零 RAM 读。
5. **I/O 健壮性**：`fs_write` 每次只收 1,000 B → 仍得到完整的 8,224 B BIN 且数据逐字节正确；
   `.PRG` 打不开 → BIN 只有 24 B（头+块头）、**零 RAM 读**；BIN 写到 2,000 B 时注入失败 →
   干净停止、`.PRG` `FAIL …`、`.LOG fail`、**无** `.DON`、`.TRY` 保留、BIN 是可解析的前缀。

**构建期抓到的真 bug** `[O]`：`FS_READ` 最初写成 `0x04209BEA`（偶数）。clang 对偶数常量生成
`bx rX`，在 Thumb 核上会切到 **ARM 状态**，真机必崩；改成 `0x04209BEB`（Thumb 位）后，`bx` 目标为奇数，
状态不变。这正是 `PAYLOAD-RULES.md` 第 1 条“必须跑真二进制”的价值——只编译通过是发现不了的。
同批修正的还有 `FS_OPEN/FS_WRITE/FS_CLOSE/SYS_TICKS` 全部显式带 `|1`
（[payload_hole.c:55-62](../port/gx9/payload_hole.c#L55-L62)）。

> 冒烟脚本本次放在系统临时目录（铁律只允许写三件，测试脚本不落项目）；完整脚本见 **附录 A**，
> 可原样保存后重跑（`cd nova-gx9 && python <脚本>`）。

---

## 6. 采完之后怎么分析（display-dump 同款判据）

### 6.1 先验格式与完整性（30 秒）

把卡上 4 个 BIN 复制到 `out/ramdump/`，**保留原名**，不要覆盖 `GX9RAM3.BIN`。然后：

```python
import struct
PLAN = {
    'GX9RAA.BIN': [(0x08080000, 0x00F80000)],
    'GX9RAB.BIN': [(0x06353000, 0x01000000)],
    'GX9RAC.BIN': [(0x07353000, 0x008AD000), (0x09A00000, 0x00600000)],
    'GX9RAD.BIN': [(0x04B4A000, 0x00001000), (0x058CE000, 0x00001000)],
}
for name, plan in PLAN.items():
    d = open('out/ramdump/' + name, 'rb').read()
    magic, ver, count, crc = struct.unpack_from('<4sIII', d, 0)
    off, blocks = 16, []
    for _ in range(count):
        a, l = struct.unpack_from('<II', d, off); off += 8
        blocks.append((a, l, d[off:off + l])); off += l
    ok = (magic == b'GXRM' and ver == 1 and
          [(a, l) for a, l, _ in blocks] == plan and off == len(d))
    print(name, len(d), 'blocks', count, 'OK' if ok else 'BAD')
```

期望：

| 文件 | 字节 | 块 |
|---|---:|---|
| `GX9RAA.BIN` | 16,252,952 | `0x08080000+0x00F80000` |
| `GX9RAB.BIN` | 16,777,240 | `0x06353000+0x01000000` |
| `GX9RAC.BIN` | 15,388,704 | `0x07353000+0x008AD000`、`0x09A00000+0x00600000` |
| `GX9RAD.BIN` | 8,224 | 两个 `+0x1000` |

这一步不过，就别谈“有没有图像”——先看 `.PRG`/`.LOG` 定位失败地址。

### 6.2 跑同一套 image-ness 判据

`port/gx9/analyze_display.py` 就是 display-dump 用的那套：**18 种几何**（720×480 / 1280×720 / 1920×1080 ×
RGB565 / ARGB8888 / RGB888 / YUYV / NV12）× **全部 4 KiB 对齐偏移**，先按“平均相邻字节步长”预筛，
再算水平/垂直邻域相关、行平滑、边缘密度、luma 标准差，最后渲染 PNG。用 `-c` 改输入/输出，
**不覆盖 `out/display_cand/` 的旧结果**：

```bash
cd D:/deepseek-harness/default-workspace/nova-gx9
python -c "import sys; sys.path.insert(0,'port/gx9'); import analyze_display as a; a.DUMP='out/ramdump/GX9RAA.BIN'; a.OUTDIR='out/hole_cand/A'; a.main()"
python -c "import sys; sys.path.insert(0,'port/gx9'); import analyze_display as a; a.DUMP='out/ramdump/GX9RAB.BIN'; a.OUTDIR='out/hole_cand/B'; a.main()"
python -c "import sys; sys.path.insert(0,'port/gx9'); import analyze_display as a; a.DUMP='out/ramdump/GX9RAC.BIN'; a.OUTDIR='out/hole_cand/C'; a.main()"
python -c "import sys; sys.path.insert(0,'port/gx9'); import analyze_display as a; a.DUMP='out/ramdump/GX9RAD.BIN'; a.OUTDIR='out/hole_cand/D'; a.main()"
```

- 每批在 PC 上约 **1–2 分钟**（display-dump 实测 15.2 MB 全量 ~80 s）；D 只有 8 KiB，几秒。
- 输出：`structure.json`、`scan.json`、`candidates.tsv`、`cand0*.png`、`ref_*.png`（按需）。
- **前提**：BIN 必须在项目目录内（脚本里 `os.path.relpath(path, ROOT)` 对别的盘符会报错）。
- **不要**用 `port/gx9/analyze_ramdump.py`：它写死了 13 块 + `PLAN_CRC=0xe4ba0bb7`，会对这 4 个新批直接断言失败。

### 6.3 判据（照抄 display-dump §4.1，不另发明）

| 判据 | 真画面 | 噪声 / 表 |
|---|---|---|
| 平均相邻字节步长 | 照片 **5–25**；相机 UI **1–10** | 随机 85；表/噪声中位 **45–84** |
| 水平/垂直邻域相关 | 都高（>0.7） | 低或只在一个方向 |
| 行平滑度 / 边缘密度 | 连续边缘 | 无结构 |
| `0x1F1F1F1F` 这类 UI 常量填充 | 可能有 | 资源区实测 **0 次** |
| 32 KiB 模板 + 每位置 2–4 个变体 | 不会 | 高熵准周期块（display-dump 的“模板+抖动”） |
| 与已解密节逐字节相同 | 不会（帧是活的） | 命中 = 常驻资源副本，**不是**帧 |
| tile 16/32/64 重排改善 | 若 tiled，应有明显改善 | display-dump 实测 ≤0.27% → 不是 tile |
| **看图** | 有物体/文字/界面 | 雪花、条码、零/数据边界带 |

> display-dump 的最大教训：**分数最高的候选（0.708）是“零区与数据区的交界带”**，不是画面。
> 所以最终判据永远是“渲染出来像不像”，不是分数。

### 6.4 每批的预期（先验，不是结论）

- **A（最可能藏帧）**：先看两件事：
  1. 窗口里有没有 **两块 ~3.5 MiB 的近似镜像**（双缓冲），或一块 3.5 MiB 的 ARGB8888 面；
  2. `1280×720 ARGB8888`（pitch 5120 B）在 4 KiB 偏移上的 top 候选，步长是否落进 5–25。
  如果全窗都是 45+ 的步长/零区/32 KiB 模板 → **A 也不是线性帧面**；这时“帧面不在 CPU 可见的线性 RAM”
  就是强证据，转 display-dump §7.2-5 的 plane 寄存器路线。

  A 的**双缓冲/双面**还可以直接量（analyze_display 的 lag 表没有 `0x384000` 这一档，所以单独跑）：

```python
import numpy as np
d = open('out/ramdump/GX9RAA.BIN', 'rb').read()
base, off = 0x08080000, 24          # A 只有一块：16 B 头 + 8 B 块头
plane = 1280 * 720 * 4              # 3,686,400 B，ARGB8888 一面
buf = d[off:]
for k in (0, 0x1000, 0x384000, 0x400000):
    if k + 2 * plane <= len(buf):
        a = np.frombuffer(buf[k:k + plane], np.uint8)
        b = np.frombuffer(buf[k + plane:k + 2 * plane], np.uint8)
        print(hex(base + k), 'adjacent planes equal %.2f%%' % (100.0 * np.mean(a == b)))
# 整窗 lag 0x384000（= 一面的大小）的逐字节相同率
if 0x384000 < len(buf):
    a = np.frombuffer(buf[:-0x384000], np.uint8)
    b = np.frombuffer(buf[0x384000:], np.uint8)
    print('lag 0x384000 equal %.2f%%' % (100.0 * np.mean(a == b)))
```
- **B（大空白前半）**：更像**显示引擎的表**（plane 描述符、scaler 系数、gamma LUT、DMA 链表）而不是图。
  看 `ptr_density` 和“指向 `0x04..0x0A` 的 u32 簇”；32 KiB 模板若再现，和 GX9RAM3 里的是同一机制。
- **C（洞 2 尾 + RAM 顶 6 MiB）**：RAM 顶常放内核/loader/驱动的分配。看 Thumb 代码指针（奇数）、
  结构表、以及是否与 `out/gx9_dec/*` 的节有精确命中。
- **D（两个 4 KiB）**：不做图像扫描（窗口太小，脚本会报 `evaluated 0`）。按结构读：
  - `0x04B4A000`：按 16 B 一条解析 `u32 ptr | char[4] name（倒序） | u32 a | u32 b`，
    确认 18 项与 `FONT/SIZE/CHAR/BITM/DWID/SWID/COMM/ENDC/ENDF/VVEC/ENCO/METR/ENDP/CONT/STAR` 对得上；
    把 `ptr` 全列出来（display-dump 给的 15 个在 `0x04B4A4C4..0x04B4A550`）——这就是字形数据的目标地址表。
  - `0x058CE000`：找 `0x058CE518`；看它是奇数（Thumb）还是偶数（ARM/数据），再在
    `out/gx9_dec/03_program.bin` 等节里定位这段代码，从回调反查“谁读这个对象、谁画像素”。

### 6.5 最强的一步：状态差分（可选，但要做得早）

display-dump §7.2-1 已经说明：**帧缓冲在 UI 状态切换时整片变，资源/对象区只局部变**。做法：

1. 先按 A 正常采一份 `GX9RAA.BIN`，复制成 `GX9RAA_S1.BIN`（拍摄态）。
2. 删 `GX9RAA.DON` 和 `GX9RAA.TRY`，`STATE.TXT` 仍写 `A`，在**另一种 UI 状态**下再开机采一份
   （例如菜单打开 / 回放），存成 `GX9RAA_S2.BIN`。
3. 对两份做逐字节差：若某个 ~3.5 MiB 区域 **大面积变化**（远高于噪声地板），那就是帧面/双缓冲；
   若只有零星目录项、字符串、计数器变化，就再次确认 A 是资源区。
4. 噪声地板：同状态连采两份（S1 vs S1R）先量出“本来就会变”的字节比例，再比较跨状态。

### 6.6 边界（别把“没看见”当成“不存在”）

- 判据只对**未压缩、线性布局**的帧面有效。加扰/压缩/只经 DMA 的 plane 在字节层面和噪声不可区分；
  要排除它只能读 plane 寄存器/`plane_set_source`（display-dump §7.2-5）。
- 单帧画面若恰好是大片纯色，分数会低；反之零/数据边界会假阳性。**看图**是唯一终判。
- 4 KiB 对齐假设：GX9 的 `OSD_STRIDE=5120 B` 已在 display-dump §4.1 里作为额外几何覆盖；
  若怀疑非 4 KiB 对齐的基址，再从候选附近 ±0x100 微扫。

---

## 7. 风险、边界、红线

| 项 | 说明 |
|---|---|
| 读未采样 RAM | 可能 fault。`.TRY` 在第一次读之前落卡：崩了下一次开机**直接跳过**，不会引导循环；`.PRG` 的 `TRYING <addr>` 是死点。恢复：取卡删 `STATE.TXT`/`.TRY` |
| 写盘范围 | 只写卡（5 个小文件 + 1 个 BIN）；**不写闪存/EEPROM**，不碰 `0x70`，不碰 `0x40000000`（全文件 4 字节窗口已扫，0 次） |
| 内存占用 | 载荷只有 **1,968 B**；16 MiB 是**流式 I/O 量**，不是内存缓冲（每次 8 KiB） |
| 卡空间 | 四批 BIN 合计 46.184 MiB + 小文件；建议 ≥60 MB 空闲 |
| 时长 | A/B/C 20–60 s（慢卡 90 s），D 2–5 s；**载荷自带 `ms=`**，第一批实测即可校准 |
| `sys_ticks` | 若该上下文 tick 不前进，`ms=0`；只影响计时，不影响数据 |
| 触发前提 | 载荷在**卡挂载回调**里跑（已由既有 dump 证明能跑、能写卡）。若某次开机没跑，先确认 `GX9LDR.BIN`/`STATE.TXT` 在根目录、FAT32、8.3 名 |
| 不改的东西 | `repo/`、`build/gx9/tree`、`_todo.json`、`payload_ramdump*.c`、`out/ramdump/GX9RAM3.BIN` |

---

## 8. 复现清单

```bash
# 1) 构建（§5.1）→ out/GX9LDR_HOLE.BIN，1,968 B，sha256 b1e4474e...
# 2) 校验
tools/llvm/bin/llvm-readelf.exe -r /tmp/gx9hole/hole.elf      # 无重定位
tools/llvm/bin/llvm-nm.exe /tmp/gx9hole/hole.elf | grep entry # 00a13008 T entry
python -c "import hashlib;print(hashlib.sha256(open('out/GX9LDR_HOLE.BIN','rb').read()).hexdigest())"
# 3) unicorn 冒烟：见附录 A，162/162
# 4) 上机：卡根 GX9LDR.BIN + STATE.TXT（A/B/C/D），每批一次开机
# 5) 分析：§6.1 格式检查 → §6.2 四批 analyze_display → §6.3/6.4 判读 → §6.5 状态差分
```

---

## 附录 A：unicorn 冒烟脚本（本次原样）

> 说明：铁律只允许写三件，所以脚本没落项目；下面是完整原文。保存为 `test_hole.py`，
> 在 `nova-gx9` 根目录执行 `python test_hole.py` 即可复跑（需要 unicorn、numpy）。
> 它执行的是 `out/GX9LDR_HOLE.BIN` 这个**真 Thumb 二进制**，不是 Python 重写。

```python
#!/usr/bin/env python3
"""Offline verification for out/GX9LDR_HOLE.BIN.

Executes the REAL Thumb binary under unicorn against a synthetic RAM pattern,
stubbing only the firmware calls it is allowed to make
(fs_open / fs_read / fs_write / fs_close / sys_ticks).

Asserted
  * binary hygiene: GXLD magic, <= 1 MiB, only the allowed firmware stubs are
    ever executed, no instruction outside the payload, no RAM write (hence
    no write to 0x40000000).
  * batches A/B/C/D: exact GXRM layout, block address/length, payload bytes
    equal the emulated RAM, final DONE line, .LOG bytes/blocks, .DON/.TRY.
  * fail-safe: missing/invalid STATE.TXT touches nothing; .DON and .TRY skip;
    "TRYING" is written before every 1 MiB RAM read; a failed status write
    means zero RAM reads; short fs_write is resumed; a mid-dump write error
    stops cleanly and leaves FAIL, no .DON.
Run from the nova-gx9 root:  python /path/test_hole.py [-v]
"""
import argparse
import os
import struct
import sys

import numpy as np
from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE,
                     UC_HOOK_MEM_WRITE)
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_SP)

ROOT = os.getcwd()
DEFAULT_BIN = os.path.join(ROOT, "out", "GX9LDR_HOLE.BIN")

PAYLOAD_BASE = 0x00A13000
ENTRY = PAYLOAD_BASE + 8
STACK_TOP = 0x00A3F000
STOP_ADDR = 0x00A30000

RAM_BASE = 0x03E00000
RAM_SIZE = 0x06200000                  # 0x03E00000 .. 0x0A000000
RAM_END = RAM_BASE + RAM_SIZE

FS_OPEN, FS_READ, FS_WRITE, FS_CLOSE, SYS_TICKS = (
    0x04209A2C, 0x04209BEA, 0x04209C28, 0x04209BDC, 0x04079CE8)
STUBS = {FS_OPEN, FS_READ, FS_WRITE, FS_CLOSE, SYS_TICKS}

PLANS = {
    "A": [(0x08080000, 0x00F80000)],
    "B": [(0x06353000, 0x01000000)],
    "C": [(0x07353000, 0x008AD000), (0x09A00000, 0x00600000)],
    "D": [(0x04B4A000, 0x00001000), (0x058CE000, 0x00001000)],
}

STATE = "a:\\STATE.TXT"


def names(letter):
    return {k: "a:\\GX9RA%s.%s" % (letter, k)
            for k in ("BIN", "PRG", "TRY", "DON", "LOG")}


def make_ram(size):
    i = np.arange(size, dtype=np.uint64)
    v = ((i * 29) ^ (i >> 12) ^ (i >> 20)) & np.uint64(0xFF)
    return v.astype(np.uint8).tobytes()


class Run:
    def __init__(self):
        self.error = None
        self.mem_writes = []
        self.ram_reads = []
        self.events = []
        self.ticks = 0
        self.opens = []
        self.executed = 0


def emulate(payload, ram, letter=None, files_init=None, limit_write=None,
            fail_write=None, fail_after=None, fail_open=None,
            max_steps=50_000_000):
    run = Run()
    disk = dict(files_init or {})
    if letter is not None:
        disk[STATE] = letter.encode()

    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x00A00000, 0x00040000)
    uc.mem_map(RAM_BASE, RAM_SIZE)
    uc.mem_write(PAYLOAD_BASE, payload)
    uc.mem_write(RAM_BASE, ram)
    uc.reg_write(UC_ARM_REG_SP, STACK_TOP)
    uc.reg_write(UC_ARM_REG_LR, STOP_ADDR | 1)
    uc.reg_write(UC_ARM_REG_R0, 0x03E9F100)

    handles = {}
    tick_vals = [1000, 4000]

    def read_cstr(addr, limit=64):
        out = bytearray()
        for i in range(limit):
            c = uc.mem_read(addr + i, 1)[0]
            if c == 0:
                break
            out.append(c)
        return bytes(out)

    def stub(key):
        if key == FS_OPEN:
            h = uc.reg_read(UC_ARM_REG_R0)
            path = read_cstr(uc.reg_read(UC_ARM_REG_R1)).decode("latin1")
            mode = uc.reg_read(UC_ARM_REG_R2)
            run.opens.append((path, mode))
            if fail_open is not None and path == fail_open:
                return 1
            if mode == 2:
                if path not in disk:
                    return 1
                handles[h] = {"path": path, "pos": 0, "buf": None}
                return 0
            disk[path] = b""
            handles[h] = {"path": path, "pos": 0, "buf": bytearray()}
            return 0
        if key == FS_READ:
            h = uc.reg_read(UC_ARM_REG_R0)
            buf = uc.reg_read(UC_ARM_REG_R1)
            n = uc.reg_read(UC_ARM_REG_R2)
            hh = handles.get(h)
            if hh is None or hh["buf"] is not None:
                return -1
            data = disk.get(hh["path"], b"")
            n = min(n, len(data) - hh["pos"])
            if n < 0:
                n = 0
            uc.mem_write(buf, data[hh["pos"]:hh["pos"] + n])
            hh["pos"] += n
            return n
        if key == FS_WRITE:
            h = uc.reg_read(UC_ARM_REG_R0)
            buf = uc.reg_read(UC_ARM_REG_R1)
            n = uc.reg_read(UC_ARM_REG_R2)
            hh = handles.get(h)
            if hh is None or hh["buf"] is None:
                return -1
            path = hh["path"]
            if RAM_BASE <= buf < RAM_END:
                run.ram_reads.append((buf, n))
                run.events.append(("read", buf, n))
            if fail_write is not None and path == fail_write and \
                    len(hh["buf"]) + n > fail_after:
                return -1
            k = n if limit_write is None else min(n, limit_write)
            data = bytes(uc.mem_read(buf, k))
            hh["buf"] += data
            disk[path] = bytes(hh["buf"])
            if path.endswith(".PRG"):
                run.events.append(("prg", disk[path]))
            return k
        if key == FS_CLOSE:
            h = uc.reg_read(UC_ARM_REG_R0)
            handles.pop(h, None)
            return 0
        if key == SYS_TICKS:
            v = tick_vals[min(run.ticks, len(tick_vals) - 1)]
            run.ticks += 1
            return v
        return -1

    def on_code(uc_, address, size, user):
        key = address & ~1
        if key == STOP_ADDR:
            uc_.emu_stop()
            return
        if key in STUBS:
            ret = stub(key)
            uc_.reg_write(UC_ARM_REG_R0, ret & 0xFFFFFFFF)
            uc_.reg_write(UC_ARM_REG_PC, uc_.reg_read(UC_ARM_REG_LR))
            return
        run.executed += 1
        if run.executed > max_steps:
            run.error = "step limit"
            uc_.emu_stop()
            return
        if not (ENTRY <= key < PAYLOAD_BASE + len(payload)):
            run.error = "executed outside payload at 0x%08x" % address
            uc_.emu_stop()

    def on_write(uc_, access, address, size, value, user):
        run.mem_writes.append(address)

    uc.hook_add(UC_HOOK_CODE, on_code)
    uc.hook_add(UC_HOOK_MEM_WRITE, on_write)
    try:
        uc.emu_start(ENTRY | 1, STOP_ADDR, count=200_000_000)
    except Exception as exc:  # noqa: BLE001
        run.error = "%s: %s" % (type(exc).__name__, exc)
    return run, disk


def parse_gxrm(data):
    if len(data) < 16:
        return None
    magic = data[:4]
    ver, count, crc = struct.unpack_from("<III", data, 4)
    off = 16
    blocks = []
    for _ in range(count):
        if off + 8 > len(data):
            return {"truncated": True, "magic": magic, "ver": ver,
                    "count": count, "crc": crc, "off": off}
        a, l = struct.unpack_from("<II", data, off)
        off += 8
        blocks.append((a, l, data[off:off + l]))
        off += l
    return {"magic": magic, "ver": ver, "count": count, "crc": crc,
            "blocks": blocks, "off": off}


class C:
    def __init__(self, v=False):
        self.n = 0
        self.f = 0
        self.v = v

    def ok(self, cond, what):
        self.n += 1
        if cond:
            if self.v:
                print("  PASS", what)
        else:
            self.f += 1
            print("  FAIL", what)
        return cond

    def eq(self, got, want, what):
        return self.ok(got == want, "%s (got %r want %r)" % (what, got, want))


def check_events(c, run, label):
    """Every RAM read must be preceded by a TRYING line for that 1 MiB chunk."""
    last = None
    bad = 0
    for ev in run.events:
        if ev[0] == "prg":
            last = ev[1].decode("latin1")
        else:
            if last is None or not last.splitlines()[-1].startswith("TRYING "):
                bad += 1
    c.eq(bad, 0, label + ": every RAM read preceded by TRYING")
    # the TRYING address must equal the 1 MiB chunk that contains the read
    return bad


def check_hygiene(c, payload):
    c.eq(payload[:4], b"GXLD", "magic GXLD")
    c.eq(payload[4:8], b"\0\0\0\0", "reserved 4 bytes zero")
    c.ok(len(payload) <= 1024 * 1024, "payload %d B <= 1 MiB" % len(payload))
    c.ok(len(payload) > 8, "code after header")
    # first code halfword must not be zero/garbage (real prologue is a push)
    first = struct.unpack_from("<H", payload, 8)[0]
    c.ok((first >> 8) in (0xE9, 0xB5, 0xB4), "entry prologue at +8 (0x%04x)" % first)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=DEFAULT_BIN)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    payload = open(args.bin, "rb").read()
    ram = make_ram(RAM_SIZE)
    c = C(args.verbose)

    print("== binary hygiene ==")
    check_hygiene(c, payload)

    print("== plans ==")
    c.eq(PLANS["A"][0], (0x08080000, 0x00F80000), "A span")
    c.eq(PLANS["B"][0], (0x06353000, 0x01000000), "B span")
    c.eq(PLANS["C"][0], (0x07353000, 0x008AD000), "C first span")
    c.eq(PLANS["C"][1], (0x09A00000, 0x00600000), "C second span")
    c.eq(PLANS["D"], [(0x04B4A000, 0x1000), (0x058CE000, 0x1000)], "D spans")
    # contiguous coverage of hole 2 by B + first C block
    c.eq(PLANS["B"][0][0] + PLANS["B"][0][1], PLANS["C"][0][0], "B end == C start")
    c.eq(PLANS["C"][0][0] + PLANS["C"][0][1], 0x07C00000, "C tail == 0x07C00000")
    c.eq(PLANS["A"][0][0] + PLANS["A"][0][1], 0x09000000, "A end == 0x09000000")
    c.eq(PLANS["C"][1][0] + PLANS["C"][1][1], 0x0A000000, "C second == 0x0A000000")

    print("== happy path: each batch ==")
    for letter, plan in PLANS.items():
        nm = names(letter)
        run, disk = emulate(payload, ram, letter=letter)
        c.ok(run.error is None, "%s returned cleanly (%s)" % (letter, run.error))
        c.eq(run.mem_writes and [a for a in run.mem_writes
                                 if RAM_BASE <= a < RAM_END], [],
             "%s: no write inside RAM" % letter)
        c.ok(all(a < RAM_BASE or a >= RAM_END for a in run.mem_writes),
             "%s: no 0x40000000 / flash write" % letter)
        for tag in ("BIN", "PRG", "TRY", "DON", "LOG"):
            c.ok(nm[tag] in disk, "%s: %s exists" % (letter, tag))
        raw = disk[nm["BIN"]]
        g = parse_gxrm(raw)
        c.ok(g is not None and not g.get("truncated"), "%s: GXRM parses" % letter)
        if g and not g.get("truncated"):
            c.eq(g["magic"], b"GXRM", "%s: magic" % letter)
            c.eq(g["ver"], 1, "%s: ver == 1" % letter)
            c.eq(g["count"], len(plan), "%s: count" % letter)
            c.eq(g["crc"], 0, "%s: crc field 0" % letter)
            c.eq(g["off"], len(raw), "%s: consume == file size" % letter)
            for (a, l, data), (pa, pl) in zip(g["blocks"], plan):
                c.eq((a, l), (pa, pl), "%s: block header 0x%08x" % (letter, pa))
                c.ok(data == ram[pa - RAM_BASE:pa - RAM_BASE + l],
                     "%s: block data 0x%08x is RAM-exact" % (letter, pa))
            want = sum(l for _, l in plan)
            c.eq(len(raw), 16 + sum(8 + l for _, l in plan),
                 "%s: BIN size" % letter)
        else:
            want = sum(l for _, l in plan)
        # truncate-write: the FILE only holds the last line; the full
        # START/TRYING/LASTOK history is the in-flight write stream.
        hist = [e[1].decode("latin1").rstrip("\n") for e in run.events if e[0] == "prg"]
        c.eq(hist[0], "START " + letter, "%s: PRG START" % letter)
        c.eq(hist[-1], "DONE %08x %08x" % (want, len(plan)),
             "%s: PRG DONE" % letter)
        c.eq(disk[nm["PRG"]].decode("latin1"),
             "DONE %08x %08x\n" % (want, len(plan)),
             "%s: PRG file is only the last line" % letter)
        chunks = sum((l + 0xFFFFF) // 0x100000 for _, l in plan)
        c.eq(len([x for x in hist if x.startswith("TRYING ")]), chunks,
             "%s: one TRYING per 1 MiB" % letter)
        c.eq(len([x for x in hist if x.startswith("LASTOK ")]), chunks,
             "%s: one LASTOK per 1 MiB" % letter)
        c.eq(disk[nm["DON"]], b"DONE\n", "%s: DON content" % letter)
        c.eq(disk[nm["TRY"]], b"TRY\n", "%s: TRY content" % letter)
        log = disk[nm["LOG"]].decode("latin1").strip()
        c.eq(log, "GX9HOLE ok bytes=%d blocks=%d ms=3000" % (want, len(plan)),
             "%s: LOG summary" % letter)
        check_events(c, run, letter)
        c.ok(run.ticks >= 2, "%s: sys_ticks read twice" % letter)
        c.ok(all(any(pa <= r[0] < pa + pl for pa, pl in plan)
                 for r in run.ram_reads), "%s: RAM reads inside plan" % letter)

    print("== fail-safe: selector / markers ==")
    # missing STATE.TXT
    run, disk = emulate(payload, ram, letter=None)
    c.ok(run.error is None, "no STATE.TXT: clean")
    c.eq(disk, {}, "no STATE.TXT: no file created")
    c.eq(run.ram_reads, [], "no STATE.TXT: no RAM read")

    # invalid letter
    run, disk = emulate(payload, ram, letter="X")
    c.ok(run.error is None, "STATE=X: clean")
    c.eq(list(disk), [STATE], "STATE=X: only STATE.TXT")
    c.eq(run.ram_reads, [], "STATE=X: no RAM read")

    # lowercase accepted, uppercase file names
    run, disk = emulate(payload, ram, letter="d")
    c.ok(run.error is None, "STATE=d: clean")
    c.ok(names("D")["BIN"] in disk, "STATE=d -> GX9RAD.BIN")

    # already done
    run, disk = emulate(payload, ram, letter="A",
                        files_init={STATE: b"A", names("A")["DON"]: b"DONE\n"})
    c.ok(run.error is None, ".DON present: clean")
    c.eq(run.ram_reads, [], ".DON present: no RAM read")
    c.ok(names("A")["BIN"] not in disk, ".DON present: no BIN")

    # previous attempt unfinished
    run, disk = emulate(payload, ram, letter="A",
                        files_init={STATE: b"A", names("A")["TRY"]: b"TRY\n"})
    c.ok(run.error is None, ".TRY present: clean")
    c.eq(run.ram_reads, [], ".TRY present: no RAM read")
    c.ok(names("A")["BIN"] not in disk, ".TRY present: no BIN")

    print("== I/O robustness ==")
    # short writes are resumed
    run, disk = emulate(payload, ram, letter="D", limit_write=1000)
    c.ok(run.error is None, "short write: clean")
    g = parse_gxrm(disk[names("D")["BIN"]])
    c.ok(g and g["off"] == len(disk[names("D")["BIN"]]) == 8224,
         "short write: full 8224 B BIN")
    if g and not g.get("truncated"):
        for (a, l, data), (pa, pl) in zip(g["blocks"], PLANS["D"]):
            c.ok(data == ram[pa - RAM_BASE:pa - RAM_BASE + pl],
                 "short write: block 0x%08x exact" % pa)
    c.ok(disk[names("D")["LOG"]].startswith(b"GX9HOLE ok "), "short write: LOG ok")
    check_events(c, run, "short write")

    # status file cannot be opened -> must not read RAM at all
    run, disk = emulate(payload, ram, letter="D", fail_open=names("D")["PRG"])
    c.ok(run.error is None, "no PRG: clean")
    c.eq(run.ram_reads, [], "no PRG: zero RAM reads")
    c.ok(len(disk.get(names("D")["BIN"], b"")) == 24,
         "no PRG: header + block header only, no data")
    c.ok(names("D")["DON"] not in disk, "no PRG: no DON")
    c.ok(disk[names("D")["LOG"]].startswith(b"GX9HOLE fail "), "no PRG: LOG fail")

    # mid-dump write error -> stop, FAIL, no DON, prefix intact
    run, disk = emulate(payload, ram, letter="D",
                        fail_write=names("D")["BIN"], fail_after=2000)
    c.ok(run.error is None, "write error: clean stop")
    c.ok(names("D")["DON"] not in disk, "write error: no DON")
    c.ok(names("D")["TRY"] in disk, "write error: TRY stays (loop breaker)")
    prg = disk[names("D")["PRG"]].decode("latin1").splitlines()
    c.ok(prg[-1].startswith("FAIL "), "write error: PRG FAIL")
    c.ok(disk[names("D")["LOG"]].startswith(b"GX9HOLE fail addr="),
         "write error: LOG fail")
    g = parse_gxrm(disk[names("D")["BIN"]])
    c.ok(g is not None and g["magic"] == b"GXRM" and g["count"] == 2,
         "write error: BIN prefix has header")
    c.ok(len(disk[names("D")["BIN"]]) < 16 + 8 + 8 + 0x1000,
         "write error: BIN truncated")

    print("\n%d assertions, %d failed" % (c.n, c.f))
    return 1 if c.f else 0


if __name__ == "__main__":
    sys.exit(main())
```
