# NOVA-GX9 payload 构建链报告 —— 能构建到什么程度

> 日期：2026-12-05 · 任务：payload 构建（T05/T06 下游）· 主机：Windows 10.0.19045 + MSYS bash
> 工具链：`. tools/env.sh` → clang/ld.lld/llvm-objcopy 23.1.7（`tools/llvm`）
> 所有改动只在 `port/gx9/`、`build/gx9/`、`out/`；`repo/` 只读（构建树 188 个文件逐个复制，未回写）
> 复现日志：`reports/payload-build-tree.log`、`reports/payload-build-probe.log`、`build/gx9-build.log`

---

## 0. 结论先看

| 问题 | 结论 |
|---|---|
| SDK 头解析了多少 | **15/15** 个 `sdk/gx80.h` 入口全部解析；另加 §2.1 的 28 个硬编码入口/数据，其中 **9/28** 解析 → **总计 24/43** |
| 缺多少 | **19 个**未解析，全部是编译期 `#error`（不是 stub） |
| 完整 NOVA 能构建吗 | **不能，且是设计如此**：4 个包含 SDK 头的编译单元在编译期失败（19 条 `#error`），`build/gx9/out` 被删除，不留二进制 |
| 构建树能跑到哪一步 | 36 个模块里 **32 个编译通过**；`fw.c`/`disp.c`/`hud.c`/`native.c` 失败；release 链接会产出一个 **0 字节的假 NOVA.BIN**（见 §4.2），已被脚本删除 |
| probe payload 链接成功了吗 | **成功**：`port/gx9/probe_payload/out/probe_payload.bin`，**2100 B (0x834)**，入口 **0xA13009**（Thumb），`_end` **0xA13878**，23/23 检查 PASS |
| 还差什么 | 19 个符号映射 + **992 处**原始 v1.2 字面量（760 个地址）+ `fwid.h` 的 GX9 型号分支 + 68 站点 unhook 表重生成 + GX9 数据/RAM 地址映射 |

一句话：**“GX9 地址空间里的 payload”这条管线已经自证可用（能编译、能链接、能出二进制、入口/布局/字面量都对）；完整 NOVA 被 19 个映射和 992 处硬编码字面量卡在编译期，这正是要的 fail-closed。**

---

## 1. 交付物

| 文件 | 作用 |
|---|---|
| `port/gx9/gen_sdk_gx9.py` | 生成 `sdk/gx9.h`（严格）与 `sdk/gx9_probe.h`（仅已解析子集），写 `out/gx9_sdk_report.json` |
| `port/gx9/sdk/gx9.h` | **24 resolved / 19 `#error`** 的完整 SDK 头 |
| `port/gx9/sdk/gx9_probe.h` | 仅 24 个已解析入口；未解析的**不存在**（用到就编译失败） |
| `port/gx9/nova_gx9.ld` | NOVA.BIN 变体，锚点 0x00A13000，hole 断言 |
| `port/gx9/nova_payload_gx9.ld` | GXLD payload 变体（头 + 入口在 +8），同一锚点 |
| `port/gx9/build-tree.sh` | 生成头 → 复制 `repo/developer` → 替换 SDK/链接脚本 → 跑 `./build.sh` → 失败时打印 `#error` 列表并删除产物 |
| `port/gx9/check_literals.py` | fail-closed 字面量闸门：`src/` 里还剩多少原始 v1.2 地址 |
| `port/gx9/probe_payload/{probe.c,probe.ld,negative_use.c,build_probe.sh,check_probe.py}` | 最小可链接验证 + 产物断言 |
| `reports/payload-build.md` | 本文件 |

---

## 2. SDK 头扩展（`gen_sdk_gx9.py`）

### 2.1 输入与解析顺序

```
repo/developer/sdk/gx80.h               15 个入口（11 个 FW() + 4 个 ARM 模式裸指针）
reports/nova-port-spec.md §2.1          28 个上游源码里的硬编码入口/数据（内置 catalog，逐条带 file:line）
out/equivalents.json                    按“名字”优先（10 个 SDK 入口，GX9 地址已是 0x03E80000 基址）
out/gx9_port/gx9_addrmap_union.tsv      按“v1.2 地址”取 class==high 的行
out/gx9_dec/03_program.bin              地址校验用：GX9 program 明文，运行基址 0x03E80000
```

解析规则（实现）：

1. `equivalents.json` 按名字命中 → 优先；
2. 否则查 union map 的 v1.2 地址，只有 `class == high` 才算解析；
3. 两者都给地址但不一致时**不静默选一个**：两个候选都拿到明文镜像里反汇编，
   - 一个落在 `0x0000` padding、另一个是真实指令 → 以镜像为准（记录 override）；
   - 都是真实代码 → 按任务规则选 `equivalents.json`，并把冲突写进报告（`conflict_unresolved`）；
4. 无候选 / 唯一候选落在 padding → **未解析**，生成 `#error`。

### 2.2 结果

```
$ python port/gx9/gen_sdk_gx9.py
GX9 SDK: 43 entries (15 from sdk/gx80.h + 28 hardcoded) -> port/gx9/sdk/gx9.h
  resolved 24, unresolved 19, conflicts 1, overrides 1
  probe subset: 24 resolved entries -> port/gx9/sdk/gx9_probe.h
  OVERRIDE acre_tsk: 0x3fc281e (equivalents.json) starts at 0x0000 padding;
                     0x3fc2820 (gx9_addrmap_union.tsv high) starts at a real instruction
```

**15 个 `sdk/gx80.h` 符号：15/15 解析**

| 名字 | v1.2 | GX9 | 来源 |
|---|---|---|---|
| fs_open | 0x31777c | 0x04209a2c | equivalents.json |
| fs_read | 0x317888 | 0x04209bea | equivalents.json |
| fs_write | 0x3178c6 | 0x04209c28 | equivalents.json |
| fs_close | 0x31787a | 0x04209bdc | equivalents.json |
| os_sleep_ms | 0x2e53c | 0x041b2f34 | union high |
| indicator_set | 0x243c2e | 0x0412c6de | equivalents.json |
| acre_tsk | 0x2cc70 | **0x03fc2820** | union high（override，见 §2.3） |
| dly_tsk | 0x2e53c | 0x041b2f34 | equivalents.json |
| sys_ticks | 0x325e8 | 0x04079ce8 | equivalents.json |
| get_pri | 0x2e680 | 0x041fa040 | equivalents.json |
| chg_pri | 0x2ce18 | 0x0420a77c | equivalents.json |
| dcache_clean（ARM） | 0x43413c | 0x0432688c | union high（地址保持偶数，不 OR 1） |
| icache_invalidate_all（ARM） | 0x434250 | 0x043269a0 | union high |
| irq_lock（ARM） | 0x31ccc | 0x04326468 | union high |
| irq_restore（ARM） | 0x31d60 | 0x041b1c30 | union high |

**28 个硬编码入口/数据：9/28 解析**（fs_remove、fs_seek、ref_mpl、rel_mpl、msg_recv、msg_send、ip_reg_lookup、ui_redraw、mfa_state）。

**19 个未解析（全部写成 `#error`）**

| 名字 | v1.2 | 卡住的原因 |
|---|---|---|
| pget_mpl | 0x2ea1c | union `REFUSE (program_code)`：无匹配 |
| key_scan | 0x164f82 | union `REFUSE`：无匹配 |
| touch_scan | 0x3700f6 | union `REFUSE`：无匹配 |
| expo_ec_set | 0x366338 | union `REFUSE`：无匹配 |
| quality_set | 0x36c134 | union `REFUSE`：无匹配 |
| style_set | 0x392078 | union `REFUSE`：无匹配 |
| quality_list | 0x1d2100c | union map 里没有（数据地址，代码匹配器不覆盖） |
| egl_wait_client | 0x98b31f | union map 里没有（postboot1） |
| lock13_acquire / release | 0x2b5781 / 0x2b5b21 | union map 里没有 |
| plane_set_source | 0xd027a | union `REFUSE`：无匹配 |
| mfa_open / close / raw / modesel / mag | 0x21795e / 0x292cb2 / 0x292b34 / 0x292e6e / 0x28cb02 | union `REFUSE`：无匹配（只有 mfa_state 命中） |
| hdmi_request / vfmt_change | 0x36b1a6 / 0x2b6bee | union map 里没有 |
| memmode_word | 0x3c5b1f4 | union `REFUSE (ram)`：RAM 字，不是函数 |

> 说明：union map 总共 917 行，只有 **77 行 high**（840 REFUSE）；其中 `program_code` 261 行里 77 high / 184 REFUSE。所以“10 个 SDK 入口”能解析是定向匹配的成果，不代表 917 个地址都可用了。

### 2.3 冲突：`acre_tsk` 的 2 字节

`out/equivalents.json` 给 `acre_tsk` 的 `dst = 0x03fc281e`，union map 给 `0x03fc2820`。把两个地址都放进 GX9 program 明文（`out/gx9_dec/03_program.bin`，基址 0x03E80000）：

```
0x3fc281e: 0000       movs   r0, r0          <- 0x0000 padding（半字填充）
0x3fc2820: 2de9f041   push.w {r4,r5,r6,r7,r8,lr}   <- 真函数序言
```

`0x3fc281e` 的 4 字节是 `00 00 2d e9`：真实函数从 **0x3fc2820** 开始。按“equivalents 优先”会生成一个指向 padding 的地址，所以生成器用镜像证据推翻了它，并把这个决定写进头文件注释与 `out/gx9_sdk_report.json`：

```c
FW(int, acre_tsk, 0x3fc2820, const T_CTSK *pk); /* ... was 0x2cc70; ...;
   equivalents said 0x3fc281e = 0x0000 padding, rejected */
```

这是本轮唯一一次覆盖优先规则；其余 23 个解析地址全部通过同样的“首指令不是 padding”检查（报告里每个都有 `first_insn`/`bytes`）。

### 2.4 fail-closed 的两种形态

* `sdk/gx9.h`（给 NOVA）：19 条**无条件** `#error`，任何包含它的编译单元必然失败。没有 `--allow-partial` 开关。
* `sdk/gx9_probe.h`（给 probe）：只含已解析的 24 条；未解析的名字**根本不存在**。用到就是 “undeclared identifier”，同样失败（见 §5.5 负向测试）。

---

## 3. 链接脚本

两个脚本的锚点都来自 `out/gx9_memplan.json -> layout.payload_base = 0x00A13000`（不是 0x9F0000，那是 hole/FAR 池起点）。

| 脚本 | 关键行 | 断言 |
|---|---|---|
| `port/gx9/nova_gx9.ld` | `. = 0x00A13000;`（第 18 行） | `_end <= 0x00B33000`（slot_end：journal/stub/scratch）、**`_end < 0x00C40000`**（hole 上界，postboot1 起点）、`.data <= 0x2000`、`__far_end <= 0x00A13000` |
| `port/gx9/nova_payload_gx9.ld` | `. = 0x00A13000;`（第 12 行）；`.hdr` 的 `LONG(... - 0x00A13000)`（第 13 行） | 同上 + payload 文件 `<= 1 MiB`（loader 上限） |

FAR 池从 GX80 的 `0x7DD300` 改到 GX9 的 `0x009F0000`（memplan `layout.far_base`），并断言结束于 payload 锚点之前。

`build-tree.sh` 与 `build_probe.sh` 都会读 memplan，要求两个脚本里同时出现 `payload_base / slot_end / hole_end / far_base` 四个值，否则以 “stale against out/gx9_memplan.json” 退出 2。也就是说 memplan 改了而脚本没改，构建会拒绝，不会用旧锚点。

---

## 4. 构建树 `build/gx9`

### 4.1 流程

```
sh port/gx9/build-tree.sh
  1) python port/gx9/gen_sdk_gx9.py            # 生成头；exit 2 = 有未解析，允许
  2) rm -rf build/gx9 && 复制 repo/developer     # 188 个文件
  3) sdk/gx80.h        <- port/gx9/sdk/gx9.h
     nova.ld           <- port/gx9/nova_gx9.ld
     nova_payload.ld   <- port/gx9/nova_payload_gx9.ld
     build.sh          -O3 -> ${OPT:--O2}       # 唯一源码补丁，diff 见 build/gx9-buildsh.diff
  4) FW=12 OPT=-O2 ./build.sh 0x00a13000
  5) 失败：提取 #error、统计字面量、删除 build/gx9/out、exit 3
```

`build.sh` 的 `-O3` 补丁沿用 `build/tree` 的结论（clang 23.1.7 在 `-O3` 下 test flavour 顶爆 GX80 journal）；GX9 先按 `-O2`，等真正需要对齐二进制时再单独处理。

### 4.2 上游 `build.sh` 的坑（必须知道）

`build.sh` 把 36 个模块全部 `&` 后台编译后 `wait`。bash 的 `wait`（无参数）对失败的子进程返回 0，所以 **4 个 TU 的 19 条 `#error` 不会阻止 release 链接**：

```
$ cd build/gx9 && FW=12 OPT=-O2 ./build.sh 0x00a13000     # rc=1（来自 test flavour）
$ ls -l out/NOVA.BIN out/nova.sym
-rw-r--r-- ...     0 out/NOVA.BIN          <- 0 字节！
-rw-r--r-- ...   194 out/nova.sym
$ grep -c ' nova_entry$' out/nova.sym
0
$ cat out/nova.sym
009f0000 B __far_end
009f0000 B __far_start
00a13000 A NOVA_BASE
00a13000 R __bss_end ... _end
```

`ld.lld` 只给了一句 `warning: cannot find entry symbol nova_entry`，然后 link “成功”，`objcopy` 出一个 **0 字节 NOVA.BIN**。这正是“看起来有产物”的陷阱。`build-tree.sh` 因此不只信 `$?`：**日志里出现任何 `error:`、或 `nova.sym` 里没有 `nova_entry`，都算编译失败**，并删除已产生的 `out/NOVA.BIN`、`out/nova.sym`。本次实际输出：

```
  build.sh exit 1, compiler errors: 1, nova_entry defined: no
  PARTIAL ARTIFACTS removed (a compile error must never leave a NOVA binary):
    out/NOVA.BIN out/nova.sym
  artifacts: none kept (build/gx9/out removed)
```

### 4.3 实际失败输出（节选，完整见 `reports/payload-build-tree.log`）

```
build-tree.sh: BUILD FAILED AT COMPILE TIME -- this is the fail-closed behaviour
  19 unresolved SDK entries emitted as #error:
    gx9 unresolved: egl_wait_client (gx80 0x98b31f) -- missing from union map and equivalents.json
    gx9 unresolved: expo_ec_set (gx80 0x366338) -- union class REFUSE (program_code): no GX9 equivalent
    ... (19 条，完整列表 build/gx9-unresolved.txt)
  raw v1.2 literals still in src/: 992 sites
  build.sh exit 1, compiler errors: 1, nova_entry defined: no
```

编译单元层面：`src/fw.c`（编两次：普通 + `-DNOVA_PAYLOAD`）、`src/disp.c`、`src/hud.c`、`src/native.c` 共 5 次编译失败，每次 19 条 `#error`（日志里 95 条）。其余 32 个模块在 GX9 SDK 下正常编译。

### 4.4 字面量闸门：SDK 全解析也还不够

`port/gx9/check_literals.py` 用 union map 的 917 个 v1.2 地址 + catalog 43 个地址作宇宙，扫描 `build/gx9/src/*.{c,h,S,inc}`（去掉注释后；跳过上游 `extract_addrs.py` 也跳过的 `fwid.h`/`fwdisp.c`）：

```
$ python port/gx9/check_literals.py --tree build/gx9
check_literals: scanned 82 files under .../build/gx9/src
check_literals: address universe 923 (union map + SDK catalog)
check_literals: 992 raw v1.2 literal(s) at 760 distinct address(es) remain
  0x0920000  x14  src/feat.c:245, ...   (+10)
  0x059963c  x11  src/pstyle.c:61, ... (+7)
  0x1f600c8  x10  src/expo.c:16, ...   (+6)
  ...
check_literals: REFUSED -- these call sites still target the GX80 image
```

这些不是注释：`(int (*)(const char *))(0x2da8a6u|1)`、`src/unhook_tab.inc` 的 68 个 hook 站点、`#define FW_REDRAW 0x002bd114u` 这类都算。`build-tree.sh` 在编译成功后还会再跑这道闸门；只要还剩一条就退出 4，绝不产出二进制。

---

## 5. probe payload：管线自证

`port/gx9/probe_payload/` 是**独立的非 NOVA payload**，只调用已解析的 `sys_ticks`/`dly_tsk`，用它证明“GX9 地址空间里的 payload 能链接、能出二进制、入口/字面量池/大小都正常”。

### 5.1 构建

```
$ sh port/gx9/probe_payload/build_probe.sh
build_probe.sh: memplan payload_base=0x00a13000 slot_end=0x00b33000 hole_end=0x00c40000 far_base=0x009f0000
build_probe.sh: compiling probe.c
build_probe.sh: negative test (key_scan is unresolved and must not compile)
  negative test OK: compile refused
build_probe.sh: linking at 0x00a13000
build_probe.sh: linking the same object with nova_gx9.ld (no GXLD header)
...
  [PASS] ...（23 项）
  23 passed, 0 failed
build_probe.sh: PASS -- pipeline self-proof complete
```

链接用的是**真脚本**：`probe.ld` 里只有一行 `INCLUDE ../nova_payload_gx9.ld`，所以锚点、hole 断言、`.data` 布局与将来的 NOVA payload 完全同一份。

### 5.2 产物

| 项 | 值 |
|---|---|
| 文件 | `port/gx9/probe_payload/out/probe_payload.bin` |
| 大小 | **2100 B (0x834)** |
| 头 | `47 58 4c 44` = `"GXLD"`，长度字 `34 08 00 00` = 2100（与文件大小一致） |
| 入口（ELF st_value） | **0xA13009**（= payload_base + 9，Thumb 位已置） |
| 入口（nm，隐藏 Thumb 位） | 0xA13008 |
| `_end` | **0xA13878**（< slot_end 0xB33000 < hole_end 0xC40000） |
| `.data` | LMA `0xA1382C`（在文件镜像内），VMA `0xA13840..0xA13848`（镜像外，上游热重启布局） |
| `.data` 初值 | 文件偏移 `0x82c` 处 `78 56 34 12` = `0x12345678` |
| GX9 地址字 | `0x04079CE9` @ 文件 0x80c；`0x041B2F35` @ 文件 0x810（都是 `地址|1`） |
| 字符串 | `"NOVA-GX9 payload probe"` @ 0xA13814 |
| 无头变体（`nova_gx9.ld`） | 入口 **0xA13001**，`_end` **0xA130F8**，同一份 .o 链接成功 |

### 5.3 反汇编前 20 条（`llvm-objdump --triple=thumbv7a-none-eabi`）

```
00a13008 <nova_entry>:
  a13008: f649 46e9    	movw	r6, #0x9ce9
  a1300c: f2c0 4607    	movt	r6, #0x407        ; r6 = 0x04079ce9 = sys_ticks|1
  a13010: 47b0         	blx	r6
  a13012: f642 7535    	movw	r5, #0x2f35
  a13016: 4604         	mov	r4, r0
  a13018: f2c0 451b    	movt	r5, #0x41b        ; r5 = 0x041b2f35 = dly_tsk|1
  a1301c: 2002         	movs	r0, #0x2
  a1301e: 47a8         	blx	r5
  a13020: 47b0         	blx	r6
  a13022: f643 0648    	movw	r6, #0x3848
  a13026: f643 1250    	movw	r2, #0x3950
  a1302a: f2c0 06a1    	movt	r6, #0xa1
  a1302e: f2c4 7258    	movt	r2, #0x4758
  a13032: 6831         	ldr	r1, [r6]
  a13034: 3102         	adds	r1, #0x2
  a13036: 6031         	str	r1, [r6]
  a13038: 6871         	ldr	r1, [r6, #0x4]
  a1303a: 3101         	adds	r1, #0x1
  a1303c: 6071         	str	r1, [r6, #0x4]
  a1303e: 60b0         	str	r0, [r6, #0x8]
```

- 两条 `blx` 都走寄存器，地址来自 `movw/movt`（clang 23 对常量函数指针的物化方式）；同时 probe 里还有一张 `const u32 probe_targets[2]` 常量表，两个 GX9 地址以原始字出现在镜像 0x80c/0x810，所以“字面量池是对的”可以用字节搜索验证，不靠肉眼。
- `r6 = 0x00a13848` 是 `.bss` 里的计数器，`ldr/adds/str` 序列证明 `.bss` 与数据寻址正常。

### 5.4 23 项检查（`check_probe.py`，全部 PASS）

```
[PASS] binary is non-empty
[PASS] binary <= 1 MiB loader limit (2100 B)
[PASS] GXLD header magic at offset 0 (47584c44)
[PASS] header size word == file size (header 2100, file 2100)
[PASS] nova_entry symbol present
[PASS] nova_entry st_value == payload_base + 9 (Thumb) (0xa13009)
[PASS] nova_entry Thumb bit set
[PASS] entry body starts at payload_base + 8 (0xa13008)
[PASS] _end symbol present
[PASS] _end < 0xC40000 (does not cross the hole) (0xa13878)
[PASS] _end <= slot_end (journal/stub/scratch preserved) (0xa13878)
[PASS] .data symbols present
[PASS] .data LMA is inside the file image, VMA after it (LMA 0xa1382c VMA 0xa13840..0xa13848)
[PASS] .data initialiser is at its LMA inside the image ([0x82c] = 0x12345678)
[PASS] GX9 sys_ticks address 0x04079CE9 present as a raw word
[PASS] GX9 dly_tsk address 0x041B2F35 present as a raw word
[PASS] probe tag string present (.rodata in the image)
[PASS] no undefined symbols
[PASS] nova_gx9.ld variant linked (no-header script)
[PASS] no-header: nova_entry at payload_base + 1 (Thumb) (0xa13001)
[PASS] no-header: _end < hole end (0xa130f8)
[PASS] gx9_probe.h contains no #error (resolved subset only)
[PASS] gx9_probe.h declares all 24 resolved entries (24)
```

### 5.5 负向测试（fail-closed 不是口号）

`negative_use.c` 只写了一句 `key_scan(0);`（`key_scan` 是 19 个未解析之一）。`gx9_probe.h` 里没有这个声明，所以：

```
$ clang ... -c negative_use.c
negative_use.c:11:5: error: call to undeclared function 'key_scan'; ISO C99 and later do not support implicit function declarations
build_probe.sh: negative test OK: compile refused
```

若这条编译**成功**，脚本会以 “FAIL-CLOSED BROKEN” 退出 3。

---

## 6. 完整 NOVA 还差什么

### 6.1 19 个未解析符号（按类别）

| 类别 | 符号 | 影响 |
|---|---|---|
| 文件/内存池 | `pget_mpl` | 菜单租借池无法申请（`ref_mpl`/`rel_mpl` 已解析） |
| 输入 | `key_scan`、`touch_scan` | 键/touch hook 无法安装，NOVA 打不开菜单 |
| 曝光/画质 | `expo_ec_set`、`quality_set`、`style_set`、`quality_list` | 曝光补偿、画质、Photo Style 功能全废 |
| 显示 | `egl_wait_client`、`lock13_acquire/release`、`plane_set_source` | 显示接管/同步不可用 |
| MF Assist | `mfa_open/close/raw/modesel/mag`（`mfa_state` 已解析） | AF-Point Scope 不可用 |
| HDMI/USB | `hdmi_request`、`vfmt_change` | USB 摄像头/HDMI 输出不可用 |
| RAM | `memmode_word` | “当前内存模式”读不到（录制时禁用菜单的判断） |

注意：这些是**上游源码里真实存在的调用**，不是可选的；把它们做成 stub 会让相机在第一次调用时跳进错误代码。所以本轮全部保持 `#error`。

### 6.2 992 处原始 v1.2 字面量

即使 19 个符号都解析了，`src/` 里仍有 **992 处、760 个不同地址**的 v1.2 字面量（§4.4）。它们分三类：

1. **函数调用字面量**：`p_call(0x33c68|1, ...)` 这一类；改成 SDK 名字即可；
2. **patch/hook 站点**：`src/unhook_tab.inc`（68 个站点，3104 B）、`#define VIS_SITE 0x2b583cu` 等；这些不只是地址，还带“原字节契约”，必须重新在 GX9 上取字节；
3. **数据/RAM 地址**：`0x1f600c8`（settings 镜像）、`0x3dc3058`（screen 表）、`0x059963c`（风格列表）等。union map 里 423 行 `ram` + 117 行 `program_data` 全部 `REFUSE`，因为代码匹配器不覆盖数据。**这是一张独立的数据地址映射表，工作量不比代码映射小。**

### 6.3 其它门

| 项 | 现状 | 说明 |
|---|---|---|
| `src/fwid.h` 型号识别 | 只有 v1.2/v1.3 分支 | GX9 上 `fwid_detect()` 返回 0 → NOVA 按设计**保持惰性**（不 hook、不 patch）。这不是崩溃，但也意味着“装上去没反应”；需要 GX9 的 4 个字指纹分支 |
| `src/unhook_tab.inc` 68 站点 | 仍是 GX80 v1.2 地址 | 重生成需要 GX9 的明文与站点契约；当前 `mksites.py` 只认 v12/v13 明文 |
| 数据地址映射 | 未开始 | 见 §6.2 第 3 类 |
| GX9 loader 行为 | 未验证 | memplan 的 U1/U2 未决：`size` 是加载长度还是压缩长度、`0x3f000` 是否被 loader 使用。`.data` 镜像外布局依赖“loader 运行时会重抄文件”，GX9 上需实测 |
| emu.py/测试链 | 未改 | 内存图、符号名、入口都还是 GX80 |

### 6.4 对照：完整构建应该长什么样

GX80 上游在本机 `-O2` 下（`reports/toolchain.md` §6）：release `602,676 B`，`_end 0x9009AC`；test `607,796 B`，`_end 0x9025AC`。GX9 的 slot 是 `0x9F0000..0xB33000`（1,323,008 B），memplan 按实测给出：payload image `604,244 B`（0x93854，结束 0xAA6854）、payload span `1,010,604 B`（0xF6BAC，结束 0xB09BAC），**在 slot 内，余量 0x29354**。也就是说地址空间足够；卡住的是映射与字面量，不是容量。

---

## 7. 拿到剩余映射后需要改哪一行

**结论：构建链一行代码都不用改，只改数据源。**

1. **符号映射**（19 个里的代码地址）
   - 首选：在 `out/gx9_port/gx9_addrmap_union.tsv` 里把该 v1.2 地址那一行从
     `... 0x00000000  REFUSE  program_code  no match`
     改成 `... <gx9_addr>  high  program_code  <证据>`。
     例：`pget_mpl` 的行是 `0x000002ea1c`（v12 列）；改完 `python port/gx9/gen_sdk_gx9.py`
     会自动把它从 `#error` 变成 `FW(...)`，`build-tree.sh` 无需改动。
   - 如果证据是按名字的 wrapper-hunt：往 `out/equivalents.json` 加
     `"pget_mpl": {"src_func": "0x2ea1c", "dst": "0x...", "ratio": ..., "margin": ...}`
     （`gen_sdk_gx9.py` 按名字优先读它）。
   - **不要手改** `port/gx9/sdk/gx9.h`：它是生成物，下次 `build-tree.sh` 会覆盖。
2. **字面量**：没有“一行”可改；按 `port/gx9/check_literals.py` 的输出逐条替换/重取字节，直到它输出
   `0 raw v1.2 literal(s)`。闸门在 `build-tree.sh` 里，绿了才会保留产物。
3. **锚点**（只有 memplan 变更时）：`port/gx9/nova_gx9.ld:18` 的 `. = 0x00A13000;`、
   `port/gx9/nova_payload_gx9.ld:12` 的 `. = 0x00A13000;` 与第 13 行 `LONG(... - 0x00A13000)`，
   以及两个脚本里的 `0x00B33000` / `0x00C40000` / `0x009F0000`。`build-tree.sh` 会拿 memplan 对这四个值，
   漏改就 `exit 2`。

---

## 8. 复现命令

```sh
cd nova-gx9
. tools/env.sh

# 1) 只生成 SDK 头（exit 2 = 有未解析，正常）
python port/gx9/gen_sdk_gx9.py
#    头：port/gx9/sdk/gx9.h；探针子集：port/gx9/sdk/gx9_probe.h
#    机器可读：out/gx9_sdk_report.json

# 2) 刷新构建树（不编译）
sh port/gx9/build-tree.sh --prepare

# 3) 完整跑（预期 exit 3：19 条 #error）
sh port/gx9/build-tree.sh

# 4) probe 自证（预期 exit 0，23/23 PASS）
sh port/gx9/probe_payload/build_probe.sh

# 5) 字面量闸门单独跑
python port/gx9/check_literals.py --tree build/gx9
```

产物/证据：

| 路径 | 内容 |
|---|---|
| `build/gx9-build.log` | 上游 `build.sh` 的完整输出（95 条 `#error`） |
| `build/gx9-unresolved.txt` | 去重后的 19 条 `#error` |
| `build/gx9-literals.log` | 992 处字面量的明细（前 25 个地址） |
| `build/gx9-buildsh.diff` | 与上游 `build.sh` 的唯一差异（`-O3 → ${OPT:--O2}`） |
| `port/gx9/probe_payload/out/` | probe.bin/elf、map、nm、readelf、反汇编、检查日志 |
| `out/gx9_sdk_report.json` | 43 条符号的 v1.2/GX9 地址、来源、镜像校验、镜像内首指令 |

---

## 9. 风险与未验证

1. **符号来源的可信度不齐**：24 个解析里，9 个最终来自定向匹配（`equivalents.json`，acre_tsk 被镜像证据改判给 union），15 个来自 union `high`（ghidra:exact / direct_token-exact）。后者里的 `ref_mpl`、`rel_mpl`、`msg_send` 等只有 token 级证据，没有 wrapper 级校验；真机前建议按 `reports/wrapper-resolution.md` 的方法再核一遍。
2. **签名是调用点转录**，不是固件 ABI 文档：`ref_mpl/pget_mpl/rel_mpl` 的 4 参数形态来自 `p_call(fn, 3, ..., 0, 0)`；`msg_send` 的 8 参数来自 `native.c:130` 的函数指针强转。参数个数/顺序在真机前必须用 emu 或硬件确认。
3. **`acre_tsk` 的 override 是启发式**（首半字 0x0000 = padding），本次有反汇编证据；但“不是 padding”不等于“就是函数入口”，仍需真机/符号校验。
4. **`.data` 镜像外布局** 假设 GX9 loader 会在 NOVA 运行时重抄文件（上游设计）。memplan 的 U1/U2 未决，这条未在 GX9 上验证。
5. **probe 只证明管线，不证明行为**：它没有初始化 MMU/缓存、不装异常向量、不碰固件；入口/布局/字面量正确 ≠ 能在相机上跑。
6. **字面量闸门偏保守**：任何等于已知 v1.2 地址的常量都会被拦（包括合法阈值碰巧相同的极端情况）。这是有意的 fail-closed；若将来出现误报，应在闸门里加“已人工核验”白名单并写明理由，而不是放宽默认。

---

## 10. 台账

本轮的“待办”均可在 `_todo.json` 找到：

| id | 状态 | 内容 |
|---|---|---|
| T05 | open（仍未关闭，属映射任务） | 261 个 program_code 地址的等价函数定位；当前 union map 为 **77 high / 184 REFUSE**，本轮消费其中的 24 个符号地址，不改变 T05 的进度口径 |
| T21 | done | payload 构建链：SDK 头（24/43）/ GX9 链接脚本 / 构建树 / probe 自证 / 字面量闸门；verify 已写进 `_todo.json` |

> 台账门禁 `tests/todo_gate.py` 在收工时应为 open=0；T05 属于跨轮任务，需在 `CURRENT.md` 写明“本轮做到 77/261，剩余 184 待映射”。
