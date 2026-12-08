# NOVA-GX9 · L1 最小上屏载荷（min-draw）交付说明

> 生成：2026-12-06 · 只写 `port/gx9/nova_min/**` 与本文 · **未改** `repo/`、`build/gx9/tree`、台账
> 依据：[reports/nova-minimal.md](nova-minimal.md) §3.1/§6.2（L1 只缺 1 个 RAM 字 OSD0；L2 新增依赖 0）
> 结论口径现场重跑：dry-run **39/39 检查 PASS**、host 自测 **23/23 PASS**、产物 **4,372 B**。

---

## 0. 一句话结论

**载荷已经能编译、能链接、能通过全部静态红线与宿主逻辑测试；唯一没填的是一个真机测出来的数——`OSD0_BASE`。**
填上它（`build_min.sh --osd0 0x...`）后，上机只需 **5 步**（§7）。没有测量值时，源码层 `#error` 直接拒绝编译，
**不可能产出"看起来能用"的二进制**。

| 项 | 状态 |
|---|---|
| dry-run（假地址 `0x05C00000`）构建 | ✅ PASS，`out/dry-run/GX9LDR-DRYRUN.BIN` 4,372 B |
| 静态红线（magic/入口/地址白名单/写区间/1 MiB/0x70/0x40000000） | ✅ 39/39 |
| 宿主逻辑自测（4 场景 23 断言，同一份 `min.c`） | ✅ 23/23 |
| 真机 | ⛔ 未做（缺 OSD0，且本任务不接触相机） |
| 台账 | 未改；对应父项 **T114**（见 §11） |

---

## 1. 交付物

| 文件 | 作用 |
|---|---|
| [osd_gx9.h](../port/gx9/nova_min/osd_gx9.h) | 几何常量 + **`#ifndef OSD0_BASE → #error`**（第 21 行）+ `OSD1 = OSD0+0x384000` + 阈值旋钮 |
| [min.c](../port/gx9/nova_min/min.c) | 载荷本体：`dly_tsk(3000)` → 只读校验 → 双缓冲顶 48 行品红 → `dcache_clean` → 写 `a:\NOVAMIN.LOG` → 返回 |
| [min.ld](../port/gx9/nova_min/min.ld) | `ENTRY(entry)` + `INCLUDE ../nova_payload_gx9.ld`（复用真脚本，锚点/洞界漂移会立刻链接失败） |
| [check_min.py](../port/gx9/nova_min/check_min.py) | 产物静态检查（自解析 ELF32，无第三方依赖）+ 调起 host 自测 |
| [build_min.sh](../port/gx9/nova_min/build_min.sh) | 一条命令：负例 → 编译 → 链接 → 补 1 字节对齐 → 编 host 自测 → check |
| [min_host.h](../port/gx9/nova_min/min_host.h) / [min_host.c](../port/gx9/nova_min/min_host.c) | 宿主 32 位地址空间仿真（只映射两块 OSD，越界即故障）+ 内存日志 |
| [selftest.c](../port/gx9/nova_min/selftest.c) | 同一份 `min.c` 的宿主编译执行测试（4 场景 / 23 断言） |
| `out/dry-run/{GX9LDR-DRYRUN.BIN,min.elf,min.disasm.txt,min.readelf.txt,build-info.txt,…}` | 本轮产物与证据 |

> 复用而非自研：链接脚本、SDK 头（`port/gx9/sdk/gx9.h`，43/43 已解析）、memplan 断言全部沿用项目既有件；
> `check_min.py` 只做本项目特有的"上屏载荷红线"这一层。

---

## 2. 怎么填 OSD0（唯一需要人工的一步）

### 2.1 值从哪来

按 [nova-minimal.md](nova-minimal.md) §3.3-A：真机只读 dump `0x05C00000..0x06400000`（8 MiB），离线按三条判据找双缓冲
（相距 `0x384000`、两块都"像素样"、内容差 <1%）。通道已存在：`port/gx9/payload_ramdump2.c`、`out/ram_reads/`、
`port/gx9/usb_read.py`；离线判据脚本 `find_osd.py` 仍待补（[nova-minimal.md](nova-minimal.md) §6.1）。
**不要用位移推、不要拿 GX80 的 `0x0564CD00` 顶替**（GX9 位移非常数，见报告 §3.3）。

### 2.2 填法（只有一种：构建参数）

```bash
# 真构建：把测得的值注入 -DOSD0_BASE
sh port/gx9/nova_min/build_min.sh --osd0 0x05Cxxxxx
# 等价写法（任务书里的形式）
sh port/gx9/nova_min/build_min.sh -DOSD0_BASE=0x05Cxxxxx
```

- **源码里没有默认值，也不需要改任何 `#define`**；`osd_gx9.h:21` 在缺参时直接 `#error`。
- `OSD1` 默认 = `OSD0 + 0x384000`。只有**真机单独测出** OSD1 且不等于该距离时，才允许在构建时加 `--osd1 0x...`
  （此时需同步改 `osd_gx9.h` 的 `OSD1_BASE` 注释与 `check_min.py` 的几何断言——那是"推翻几何假设"的工程决定，不是填数）。
- 构建脚本先做 fail-closed 校验再碰编译器：非 4 字节对齐、`<0x04000000`、`>=0x40000000`、两块跨 `0x40000000`、
  `OSD1 != OSD0+0x384000`、`OSD0 == 0x0564CD00`（GX80 值）一律 **exit 2**，不产生二进制。

### 2.3 为什么必须 fail-closed

`OSD0` 只在**校验通过后**才被写。校验读三样东西（只读）：非全 `0x00/0xFF`、alpha 字节 ≥90% 落在 `{0x00,0xFF}`、
两块缓冲差异 ≤1%。任何一条不过 → **一个 OSD 字节都不写**，只写日志。宿主自测把这条拍成了可执行证据（§6.2 场景 2/3）。

---

## 3. 构建

### 3.1 命令

```bash
# 0) 当前机器：假地址跑通管线（本轮已完成，随时可复跑）
sh port/gx9/nova_min/build_min.sh --dry-run
#    产物：port/gx9/nova_min/out/dry-run/GX9LDR-DRYRUN.BIN（禁止上卡）

# 1) 拿到 OSD0 后
sh port/gx9/nova_min/build_min.sh --osd0 0x05Cxxxxx
#    产物：port/gx9/nova_min/out/real/GX9LDR.BIN  ← 拷到卡根
```

脚本内部实际执行（顺序即 fail-closed 顺序）：

```text
1  负例：不带 -DOSD0_BASE 编译 min.c，必须失败且命中 "OSD0_BASE is not measured"
2  clang --target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC \
         -fno-builtin -mfloat-abi=soft -mno-unaligned-access -fno-asynchronous-unwind-tables \
         -ffunction-sections -fdata-sections -I../sdk -I. -Wall -Wextra \
         -DOSD0_BASE=0x...u -c min.c
3  ld.lld -T min.ld --entry=entry --no-undefined --gc-sections min.o -o min.elf
4  llvm-objcopy -O binary min.elf min.raw.bin     # 再把 ALIGN(4) 的 0..3 B 补零
5  clang -DMIN_HOST ... selftest.c min_host.c     # 宿主自测（同一份 min.c）
6  python check_min.py --elf --bin --disasm --osd0 ... [--dry-run] --selftest
```

**与任务书给的编译行一致的部分**：`--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fPIC -c`。
额外加的开关及理由：

| 开关 | 理由 |
|---|---|
| `-fno-builtin -mfloat-abi=soft -mno-unaligned-access` | 不引入 libc/NEON/VFP 依赖（初版实测 `probe_t p={0}` 会被展开成 `vmov.i32/vst1.64`，去掉零初始化后已消除；再加软浮点与禁非对齐，避免 loader 未开 FPU 时踩非法指令） |
| `-ffunction-sections -fdata-sections` + 链接 `--gc-sections` | 去掉未用代码；产物仅 4.3 KB |
| `-fno-asynchronous-unwind-tables` | 裸机无 unwind 运行时 |
| `-Wall -Wextra -Wno-unused-const-variable` | `gx9.h` 里 43 个指针常量只用到 5 个 |

> `-fPIC` 保留，且产物 **0 个重定位段**（check 第 2 组断言）：这是裸机加载的必要条件。

### 3.2 关于"补 1 字节"

链接脚本的 `.hdr` size 字 = `__data_load + data_size - 0x00A13000`，是 **ALIGN(4) 后** 的长度；
而 `.text` 的末尾落在奇地址时 objcopy 会少 1 字节（本轮 `image 0x1113 + 1 pad = 0x1114`）。
**size 字必须等于文件实际字节数**（loader 按它读卡），所以构建脚本在二进制尾部补零，
`check_min.py` 断言：补零 ≤3 字节、补的是 0、且 `align4(image_end - payload_base) == file size`。

### 3.3 dry-run 实测结果（本轮）

```text
build_min.sh: PASS (dry)
  artefact : out/dry-run/GX9LDR-DRYRUN.BIN (4372 B)
  sha256   : adc7ccfaa6a012401ed10c26ee439bd7cdebd2e416ea3e61022187cd5ed774b5
  entry    : ELF e_entry = 0x00A13009, symbol entry = 0x00A13009, _end = 0x00A14140
  header   : GXLD + size 0x1114
```

真地址路径也用合成值 `0x05C12344` 跑过一遍（`out/real` 流程、40/40 PASS，产物已删；**不是测量值，未上卡**）。

---

## 4. 载荷做了什么

时序（见 [min.c:178](../port/gx9/nova_min/min.c)）：

| # | 动作 | 失败时 |
|---|---|---|
| 0 | loader 调 `0x00A13008`（Thumb），r0 = loader_status | — |
| 1 | `dly_tsk(3000)` 等 UI/scan-out 起来 | — |
| 2 | 只读校验 OSD0 / OSD1（2048 个采样点） | 写日志 `verdict=REFUSE`，**不写 OSD**，返回 |
| 3 | 顶部 48 行 × 720 px 写 `0xFF00FFFF`（两块缓冲） | — |
| 4 | `dcache_clean(base, 243520)`（每块一次；地址偶、长度 64 对齐） | — |
| 5 | 每 33 ms 重画，持续 5000 ms（默认；`-DMIN_HOLD_MS` 可调，必须有限） | — |
| 6 | 写 `a:\NOVAMIN.LOG`，`return 0` 交回 loader | fs 失败**吞掉**、不重试 |

**像素格式**：相机 OSD 字是 `0xRRGGBBAA`（`repo/developer/src/gfx.c:19` 的 `g_to_osd` 做 `(AARRGGBB<<8)|A`）。
品红 R=255,G=0,B=255,A=255 → **`0xFF00FFFF`**，与任务书给的常量一致（注意它在 NOVA 内部 AARRGGBB 里读作青色，
这里直接写 OSD 字，不能套 NOVA 内部格式）。

**写入范围**（编译期断言 + 数据表，见 [min.c:41-61](../port/gx9/nova_min/min.c)）：

| 量 | 值 | 校验 |
|---|---|---|
| 每行可见像素 | 720 × 4 = 2880 B | `OSD_W*4 <= OSD_STRIDE(5120)` |
| 实际写入 | 48 × 2880 = **138,240 B/块** | `BOX_BYTES` |
| 地址跨度 | 47×5120 + 2880 = **243,520 B/块** | `BOX_SPAN <= OSD_FRAME(3,686,400)` |
| 最低/最高地址 | `OSD0` / `OSD1+243,520` | `< OSD0+2*OSD_FRAME`，且 `<0x40000000` |

**日志格式**（ASCII、LF；失败时也写）：

```text
NOVA-GX9 min-draw L1
verdict=OK                         ← 或 REFUSE
why=0x00000000                     ← 失败码，见下表
osd0=0x05Cxxxxx  osd1=0x05Fxxxxx
frame=0x00384000 span=0x0003B740 bytes=0x00021C00
samples=2048 alpha_ok=2048 zero=0 ones=0 uniform=17 diff=0
frames=152
status=0x03E9F100
```

---

## 5. `check_min.py` 覆盖的红线

| 红线 | 判据 | 位置 |
|---|---|---|
| 卡 ABI | `GXLD` @0、size 字 == 文件长度、`+8` 是真代码、补零 ≤3 且为 0 | [check_min.py:287](../port/gx9/nova_min/check_min.py) |
| 入口 | ELF `e_entry == base+9`、符号 `entry == base+8` 且带 Thumb 位、`FUNC`、在 `.text` | [:304](../port/gx9/nova_min/check_min.py) |
| 内存计划 | `_end <= slot_end(0xB33000)` 且 `< hole_end(0xC40000)` | 同上 |
| 可加载 | 无未定义符号、**无重定位段**（裸机没人做重定位） | 同上 |
| OSD 地址 | 4 对齐、`[0x04000000,0x40000000)`、`OSD1==OSD0+0x384000`、两块不跨 `0x40000000`、两者以原始字出现在镜像里 | [:326](../port/gx9/nova_min/check_min.py) |
| **写区间不越界** | 编译进镜像的 `WRITE_MAP[] = {base, span, bytes}` 必须存在，且 `span<=frame`；叠加编译期 `_Static_assert`；再叠宿主逐次写记录 | [:326](../port/gx9/nova_min/check_min.py)、[min.c:60](../port/gx9/nova_min/min.c)、[selftest.c:49](../port/gx9/nova_min/selftest.c) |
| 地址白名单 | 反汇编重建 `movw/movt/mov.w` 立即数 + 字面池取值，凡落在 `[0x04000000,0x08000000)` 必须是 `gx9.h` 声明的入口 / OSD0/1 / 自己槽位 | [:349](../port/gx9/nova_min/check_min.py) |
| GX80 旧地址 | 同一批候选 + **全镜像对齐 32 位字** 与 `gx9_addrmap_final.tsv` 的 v12/v13 精确比对 | [:408](../port/gx9/nova_min/check_min.py) |
| 闪存/冻结红线 | 字面 `0x40000000`、字面 `0x70`、`[0x40000000,0x47100000)` 闪存窗口（GXLD magic 除外） | [:375](../port/gx9/nova_min/check_min.py) |
| 体积 | 文件 ≤ 1 MiB（loader 上限） | [:289](../port/gx9/nova_min/check_min.py) |
| 逻辑 | 调起 `min_selftest.exe`，要求 `SELFTEST PASS` | [:418](../port/gx9/nova_min/check_min.py) |

**失败即拒**：任何 FAIL 打印 `CHECK FAILED -- do not copy the BIN to the card` 并 exit 1；构建脚本 `set -e` 随之中断，
不会生成 `GX9LDR.BIN`。

**检查器本身做过负例实测**（本轮，6 个变异体全部被拦）：

| 变异 | 被哪条拦下 |
|---|---|
| 镜像里塞 `0x40000000` | `image contains no 0x40000000 word` |
| 镜像里塞 `0x70` | `image contains no 0x00000070 word` |
| 镜像里塞 GX80 地址 `0x002B583C` | `no GX80 v1.2 address as any raw word` |
| 传入错误 OSD0（`0x05C00004`） | OSD 原始字 / 写描述符 / dry-run 值 三条同时失败 |
| 抹掉 `GXLD` | `GXLD magic at offset 0` |
| 改坏 size 字 | `header size word == file size` |

---

## 6. 逻辑可测：宿主自测（同一份 `min.c`）

`min_host.c` 把 32 位地址空间精确映射到 **只有两块 OSD 的区域**：界外读返回 `0xDEADBEEF` 并计数、界外写被拒绝并计数。
因此"写没写出去、写到哪、有没有越界"是**逐次写入统计**，不是目测。

[selftest.c](../port/gx9/nova_min/selftest.c) 四个场景、23 条断言：

| 场景 | 断言要点 |
|---|---|
| 正常双缓冲（像素样、两块相同） | 命中 138,240 写/帧 ×2 帧；最低地址 = OSD0；最高地址 < OSD1+span；顶行/末行像素 = 品红；第 48 行、第 720 列之外未被碰；日志 `verdict=OK / why=0x00`；路径 `a:\NOVAMIN.LOG` |
| 全 0 缓冲 | 返回 `WHY_BLANK(4)`；**0 次 framebuffer 写**；日志 `REFUSE / why=0x00000004` |
| OSD1 内容不同 | 返回 `WHY_DIFF(5)`；**0 次写**；日志 `why=0x00000005` |
| 卡日志打开失败 | 仍返回 0、仍画、只尝试一次 open、无异常 |

本轮实测：`23 checks, 0 failed / SELFTEST PASS`。

---

## 7. 填上 OSD0 之后，上机需要几步

**5 步**（预计 20–30 分钟，不含找地址本身）：

1. **取数**：从 `osd-hunter`/`find_osd.py` 拿到 `OSD0`（以及可选的独立 `OSD1`）。只认 dump 判据，不认"推出来的"。
2. **构建**：`sh port/gx9/nova_min/build_min.sh --osd0 0x05Cxxxxx` → 必须看到 `CHECK PASSED`，
   记下 `out/real/build-info.txt` 的 sha256。
3. **上卡**：把 `out/real/GX9LDR.BIN` 拷到卡根（文件名必须是 `GX9LDR.BIN`），插卡。
4. **上机观察**：开机正常进实时取景；约 3 s 后屏幕**顶部出现 720×48 品红带**（会闪，§9），持续约 5 s 后 boot 继续。
5. **取日志判定**：断电取卡，读 `a:\NOVAMIN.LOG`；`verdict=OK` → L1 成立；`REFUSE` → 按 `why` 表处理（§8）；
   若相机黑屏/卡死 → 拔电池，说明候选地址是错的，回到第 1 步（**不要重试同一地址**）。

可选第 0 步（推荐给"相机时间贵"的场合）：先用 `--dry-run` 在本机复跑一遍管线（本轮已做）。

---

## 8. 判定：成功 / 失败

### 8.1 成功（全部满足）

1. 开机正常，**没有**黑屏/卡住（我们没装任何 code patch，理论上不可能影响启动）；
2. 约 3 s 后顶部出现 720×48 品红带，持续约 5 s；
3. `a:\NOVAMIN.LOG` 里 `verdict=OK`、`frames≈152`、`alpha_ok` 高、`diff` 小；
4. 断电重启后消失（**没有写 flash/EEPROM**）。

### 8.2 失败与处置

| 现象 | 最可能原因 | 处置 |
|---|---|---|
| 相机黑屏/卡死/花屏 | `OSD0` 指向错的 RAM，读即总线错误（无异常处理） | 拔电池；**不要重试同值**；重新 dump 定位 |
| 屏幕无变化，日志 `REFUSE / why=0x00000004` | 校验判定"不像像素"：全 0/全 FF、alpha 分布不对、或画面还没画出来 | 确认 dump 判据；必要时调 `-DMIN_ALPHA_PCT`；不要绕过校验 |
| `REFUSE / why=0x00000005` | OSD1 距离不是 `0x384000`（双缓冲距离假设不成立） | 单独测 OSD1；按 §2.2 显式覆盖并同步改几何断言 |
| `REFUSE / why=0x00000001/2/3` | 对不齐 / 不在 RAM 窗口 / OSD1 不等于 OSD0+frame | 构建期就应被拦；出现说明手工改了常量，回退 |
| 完全没有日志 | 文件没放到卡根 / 名字不是 `GX9LDR.BIN` / loader 没跑载荷 | 查卡根与文件名；查 loader 是否加载（`GXLD` 前 4 字节） |
| 品红带只闪一帧、几乎看不见 | 固件每帧重画自己的 OSD（路 B 的已知现象） | 这就是 L1 的预期；稳定显示属于 L3/接管路（文档 §3.1 路 A） |

`why` 码表（`min.c:65-70`）：`0=OK`、`1=未对齐`、`2=不在 RAM 窗口/跨 0x40000000`、`3=OSD1≠OSD0+frame`、
`4=空白/非像素样`、`5=两块内容不一致`。

---

## 9. 回退与回滚（三层，全部 fail-closed）

| 层 | 条件 | 行为 |
|---|---|---|
| 编译期 | `OSD0_BASE` 未定义 | `#error`，零产物；`build_min.sh` 每次先跑这个负例证明守卫还在 |
| 运行期-校验 | 校验不过（why≠0） | **OSD 一个字节都不写**，只写日志，返回 loader |
| 运行期-异常 | 任何 fs 调用失败 | 吞掉，不重试、不阻塞；画与不画都不受日志影响 |

**回滚操作**：删掉卡根 `a:\GX9LDR.BIN`，断电重启即可。
不需要 journal、不需要还原 code、不需要刷机——本方案**唯一的写入是固件本来就在用的两块 OSD 缓冲**
（下一帧就被固件盖掉）和卡上的一个日志文件；**不写 flash/EEPROM，不装 code patch**。
若相机已卡死：拔电池（RAM 内容随断电消失），再用正确地址重来。

---

## 10. 风险与边界（如实写）

1. **读错地址的代价是总线错误**：没有 MMU 保护/异常处理，错地址可能直接挂死（拔电池恢复）。这也是为什么校验放在
   "任何写之前"、并且地址必须来自 dump 而不是猜。
2. **OSD1 距离未在 GX9 上验证**：`+0x384000` 是 GX80 几何 + GX9 分辨率推断；运行期用"两块内容 ≤1% 差异"作为
   二次确认，不成立就拒写（why=5）。若实测距离不同，属于几何假设被推翻，要改 `osd_gx9.h` 并同步 check 的断言。
3. **路 B 与 GPU 抢同一块缓冲**：品红带会闪、可能撕裂。这是"证明能显示"，不是产品形态（产品要走路 A/接管，见报告 §3.1）。
4. **boot 延迟 ≈ 8 s**：3 s 等待 + 5 s 显示。`MIN_HOLD_MS` 可调小；但**不能改成无限循环**，`entry` 必须返回。
5. **校验可能误拒**：极少数画面（采样点恰好全零/全同色）会被判 `why=4`。这是 fail-closed 的代价；先调等待时间/阈值，
   不要改判据去"让它过"。
6. **dry-run 产物不能上卡**：文件名已区分（`GX9LDR-DRYRUN.BIN`），check 也会在 dry-run 时打印警告。
7. **本方案不含 L2 字库**：L2 只多调 `gfx.c` 的文本 API（0 个新地址，报告 §4.2），等 L1 上屏确认后再做。

---

## 11. 证据索引

| 结论 | 出处 |
|---|---|
| `#error` 守卫（无地址即拒编） | `port/gx9/nova_min/osd_gx9.h:21`；`build_min.sh:117` 负例 |
| 校验 → 拒写 → 写日志 的顺序 | `port/gx9/nova_min/min.c:178-205`（entry），`validate` 在 `min.c:80` |
| 写入范围/编译期断言 | `min.c:41-61`；`check_min.py:326`；`selftest.c:49` |
| OSD 字格式 `0xRRGGBBAA` | `repo/developer/src/gfx.c:19`（`g_to_osd`） |
| 几何 `5120 / 720×480 / 0x384000` | `osd_gx9.h:25-29`；`reports/nova-minimal.md` §3.1 |
| 入口 `0xA13008` / `GXLD` / size 字 | `nova_payload_gx9.ld`；`port/gx9/check_loader.py:347`；本轮 `readelf` |
| 地址白名单来源 | `port/gx9/sdk/gx9.h`（43/43）；`out/gx9_port/gx9_addrmap_final.tsv`（GX80 黑名单） |
| dry-run 实测 | `port/gx9/nova_min/out/dry-run/build-info.txt`（sha256）、`min.disasm.txt`、`min.readelf.txt` |
| 宿主自测 23/23 | `selftest.c:49-135`；`check_min.py:418` 调起 |
| L1 只缺一个 RAM 字 / L2 无新依赖 | `reports/nova-minimal.md` §3.1、§4.2 |

**台账**：本任务按约束未改 `_todo.json`。落地项归属既有 **T114**（`reports/nova-minimal.md` §10 第 4 条）；
后续"填 OSD0 → 上机"仍走 **T114** 验收，找地址依赖 **T109**（8 MiB 只读 dump）。如需新增独立条目，请 lead 登记。

---

## 12. 复现（两条命令）

```bash
cd nova-gx9
sh port/gx9/nova_min/build_min.sh --dry-run
# 应输出: 39 passed / 23 checks, 0 failed / SELFTEST PASS / CHECK PASSED

# 真构建（拿到 OSD0 后）：
# sh port/gx9/nova_min/build_min.sh --osd0 0x05Cxxxxx
```
