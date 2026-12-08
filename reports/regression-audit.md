# NOVA-GX9 独立回归审计（regression-audit）

> 审计窗口：2026-12-06 10:04 起（Asia/Shanghai，当轮）
> 环境：Windows + MSYS，clang/lld 23.1.7（`tools/llvm`），Python 3.14
> 审计对象：`port/gx9/patches/` 7 个补丁 + 它们在 `build/gx9/tree_audit` 上的可复现构建
> 写入边界：只写 `out/audit/**` 与本文；**未改任何补丁/源码/其它报告**。
> 唯一一次源码树改动是临时反向再正向 `pstyle_romdesc_gx9.patch`（在一次性 `tree_audit` 内），
> 复原后 `NOVA.BIN` sha256 与改动前一致（`d203c5c9…`），见 §2 项 6。

---

## 0. 结论速览

**9 项全部 PASS（技术层面），但审计过程中发现 6 处“文档 vs 实测”数字不一致。**
6 处都出现在审计开始时的 10:04 文档快照（FINAL-REPORT 10:02、CURRENT.md 09:20），
并发的 `docs-consolidate` 在 10:07–10:08 已把两份文档重写修正；**现行文档与实测一致，没有遗留的错数字**。
（审计中一度怀疑 `INDEX.md` D2 对 `0xB075AC` 的解释；复核 `romdesc-regen.md` §4.3 后确认该值确是 08:07 的
romdesc 补丁前基线 601,708 B / `0x00b075ac`，INDEX 是对的——见 §3 末尾。）

| 项 | 审计点 | 结果 | 关键实测值 |
|---:|---|---|---|
| 1 | 7 补丁干净重放 | **PASS** | `7 applied`；`--fuzz=0` 7/7 rc=0；0 reject；两次重放 84 文件 hash 全同 |
| 2 | GX9 构建 | **PASS** | 0 error / 10 warning；`NOVA.BIN` 602,548 B；`_end 0x00B07DAC` |
| 3 | GX80 回归（`-DFWID_MODEL=12`） | **PASS** | 6 个 GX9 常量全 ABSENT；GX80 常量全保留 |
| 4 | fwid 三型 12/13/15 | **PASS** | 12→12、13→13、默认→15；4 字任一翻转/整字替换→0 |
| 5 | unhook 16 站点 | **PASS** | 16/16 与 GX9 明文 4 字节一致 |
| 6 | `rom_desc[59][6]` | **PASS** | 354×u32 = 1416 B，源码与 `NOVA.BIN` 均逐字节等于明文 |
| 7 | TCB 常量 | **PASS** | base `0x061FDC00`、tail `0x062107F4`、stride `0x144` 全部从明文复现 |
| 8 | 字面量门禁 | **PASS** | 649 处 / 533 地址，REFUSED，现行文档一致 |
| 9 | 危险常量黑名单 | **PASS（1 残留）** | 编译进 GX9 的代码 0 处；`build.sh` 裸默认 `0x80c000` 是休眠残留 |

**最严重的问题不是补丁，是文档**：审计开始时（10:04，FINAL-REPORT 的 mtime 是 10:02）顶层报告仍写
“2 个 #error / 806 处 / 636 地址 / 41-43 SDK”，与现场 0 error / 649-533 / 43-43 矛盾；CURRENT.md 头还写
`_end 0xB075AC`（那是 08:07 的 romdesc 补丁前基线，不是最终值 `0xB07DAC`）。这些数字会直接误导
“还能不能构建”的判断。10:07–10:08 总报告与状态板被整体重写，新数字与我的实测完全一致。

---

## 1. 方法与基线

### 1.1 从零重放（不复用任何现成树）

```bash
cd /d/deepseek-harness/default-workspace/nova-gx9
rm -rf build/gx9/tree_audit
PYTHONIOENCODING=utf-8 python port/gx9/rewrite_gx9.py --allow-partial \
  --out-tree build/gx9/tree_audit \
  --report build/gx9/tree_audit_REWRITE.tsv \
  --summary build/gx9/tree_audit_summary.json
cp port/gx9/sdk/gx9.h          build/gx9/tree_audit/sdk/gx80.h
cp port/gx9/fwdisp_gx9.ld      build/gx9/tree_audit/fwdisp.ld
sh port/gx9/apply_patches.sh   build/gx9/tree_audit
```

重写器基线（`out/audit/rewrite_summary.json`）：1799 个站点 → **637 rewrite / 1141 refuse / 21 skip**；
补丁前门禁 **694 处 / 539 地址**。

### 1.2 构建命令

```bash
. tools/env.sh
export FW=12 OPT=-O2
cd build/gx9/tree_audit && ./build.sh 0x00a13000
```

### 1.3 文档时间线（重要）

| 文件 | 审计开始时（10:04–10:06 读到的） | 10:10 现状 |
|---|---|---|
| `reports/FINAL-REPORT.md` | mtime 10:02；§0 “2 个符号 + 806 处”；§3 “397 改写 / 41-43 / 2 #error / 806-636”；无 NOVA.BIN 尺寸 | mtime 10:07:44；**整体重写**，0 error / 602,548 B / `0xB07DAC` / 649-533 / 43-43 |
| `CURRENT.md` | mtime 09:20；`_end 0xB075AC`、门禁 `653 处/530 地址` | mtime 10:08:11；`_end 0x00B07DAC`、`649 处/533 地址` |
| `reports/INDEX.md` | 不存在 | mtime 10:08:47；新增 §10 对账表 D1–D9 |
| `reports/HANDOVER.md` | 不存在 | mtime 10:08:29；新增 |

审计期间 `docs-consolidate` 在跑（`list_agents` 可见），所以文档是移动靶。本文对每一项给出**实测值**，
并把“哪个快照写了什么”分开登记（§3），不把并发修复算成我的发现。

---

## 2. 逐项审计

### 项 1 — 补丁能否干净重放：**PASS**

**命令**（见 §1.1）**输出**：

```
  applied  20-memmode-semantics.patch
  applied  30-fwid-gx9.patch
  applied  31-unhook-gx9.patch
  applied  32-fwdisp-gx9.patch
  applied  33-tcb-gx9.patch
  applied  34-boot-blockers.patch
  applied  pstyle_romdesc_gx9.patch
apply_patches: 7 applied, tree=build/gx9/tree_audit
```

**“不是 already / 不是 fuzz”的硬证明**：在第二棵全新的重写树上，逐个补丁用 `--fuzz=0` 应用
（任何 hunk 需要上下文回退都会直接失败）：

```
### 20-memmode-semantics.patch      patching file src/fw.c            [rc=0]
### 30-fwid-gx9.patch               patching file src/fwid.h          [rc=0]
### 31-unhook-gx9.patch             src/unhook_tab.inc, src/unhook.h, src/i18n.c  [rc=0]
### 32-fwdisp-gx9.patch             patching file src/fwdisp.c       [rc=0]
### 33-tcb-gx9.patch                src/fw.c, src/unhook.h           [rc=0]
### 34-boot-blockers.patch          patching file src/fw.c            [rc=0]
### pstyle_romdesc_gx9.patch        src/pstyle.c, src/pstyle.h       [rc=0]
reject files: 0
```

- 两次独立重放（`apply_patches.sh` 与 `--fuzz=0` 手工应用）的 `src/` 84 个文件用 Python sha256 比对：
  **文件名集合相同、0 个不同、0 个缺失**（MSYS `diff.exe` 是坏的，只会回显参数并返回 0，不能用）。
- 幂等性：对已打补丁的树再跑 `apply_patches.sh` → **`7 already`、`0 applied`**。

### 项 2 — GX9 构建：**PASS（构建本身）**

```
$ grep -c 'error:'   build/gx9/tree_audit_build.log   -> 0
$ grep -c 'warning:' build/gx9/tree_audit_build.log   -> 10（4 类上游既有 unused-but-set）
release: 602548 B NOVA.BIN, 603964 B payload; _end 00b07dac / payload 00b081ac (limit 00910000)
test:    607668 B NOVA.BIN, 609084 B payload; _end 00b099ac / payload 00b09fac (limit 00910000)
$ sha256sum out/NOVA.BIN -> d203c5c902244fefabaf665f0490bca27ec4f485510697b07c1b42aa5cc29d2a
$ grep ' nova_entry$' out/nova.sym -> 00a13000 T nova_entry
余量：0xB33000 - 0xB07DAC = 0x2B254 = 176,724 B
```

**与文档对照**：

| 数字 | 实测 | 10:04 的 FINAL-REPORT | 10:10 的 FINAL-REPORT | boot-blockers.md §6.2 |
|---|---|---|---|---|
| `error:` | 0 | “只剩 2 个 #error” ❌ | 0 ✅ | 0 ✅ |
| release `NOVA.BIN` | 602,548 B | 未写 | 602,548 B ✅ | 602,548 B ✅ |
| release `_end` | `0x00B07DAC` | 未写 | `0x00B07DAC` ✅ | `0x00B07DAC` ✅ |
| test `NOVA.BIN` / `_end` | 607,668 B / `0x00B099AC` | 未写 | 607,668 B / `0x00B099AC` ✅ | 同 ✅ |

- `CURRENT.md` 10:04 版本把头行 `_end` 写成 `0xB075AC`——那是 08:07 romdesc 补丁前基线（见 §3 末），
  不是最终值；实测 **`0xB07DAC`**，10:08 版已改对。
- **结论**：构建可复现、数字正确；`FINAL-REPORT` 在审计开始时是错的，10:07 重写后一致。
  本项以“构建 + 现行文档”判 **PASS**；若严格按 10:04 快照判，本项为 **FAIL（纯文档错）**，见 §3 第 1、5 条。

### 项 3 — GX80 回归（`-DFWID_MODEL=12`）：**PASS**

同一份打过补丁的源码，编两个带模型分支的单元：

```bash
CF="--target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -mfloat-abi=soft -O2 \
    -ffreestanding -fno-builtin -nostdlib -fno-pic -Isdk -Isrc"
clang $CF -DFWID_MODEL=12 -DNOVA_PAYLOAD -c src/fw.c     -o fw_g80.o
clang $CF -DFWID_MODEL=12 -Oz         -c src/fwdisp.c -o fwdisp_g80.o
clang $CF -DFWID_MODEL=12 -E -P src/fw.c src/fwdisp.c    # 预处理，注释已剥离
```

**GX9 常量（必须 0）**——预处理源码与 `movw/movt` 反汇编重建（`out/audit/scan_consts.py`）双重检查：

```
ABSENT 0x062191a8   ABSENT 0x03e9f140   ABSENT 0x03e9f180
ABSENT 0x061fdc00   ABSENT 0x03f1c000   ABSENT 0x00a13000
```

**GX80 常量（必须保留）**：

| 常量 | 证据 |
|---|---|
| `0x01FC88BC` | `movw #0x88bc` + `movt #0x1fc`，2 处；预处理源码 5 处 |
| `0x0003F140` | `movw #0xf140` + `movt #0x3`（无 `movt #0x3e9`） |
| `0x01D004B4` | 编译器折叠成 `movw #0x370` + `movt #0x1d0`（= `0x01D00370`），再 `+0x144` → `0x01D004B4`；`cmp #0xda`（219）在；源码里 4 处字面量 |

**范围说明（不是失败，但必须写明）**：`FWID_MODEL=12` 只切换 `fwid.h / fw.c / fwdisp.c / TCB` 分支；
`UNHOOK_GX9_TAB` 是**树级**开关（`src/unhook_tab.inc:26` 无条件 `#define`），所以这次“GX80 回归”编出来的
journal 仍是 GX9 的 `0x00B1D800`，不是完整的 GX80 镜像。它证明的是“同一份源码的 `#else` 分支没被合并改坏”，
不是“这棵树能产出 GX80 payload”。

### 项 4 — fwid 三型：**PASS**

自写 host 测试 `out/audit/fwid_host_test.c`：把 `FWID_READ_WORD` 换成地址→字的内存模型，直接 include
`build/gx9/tree_audit/src/fwid.h`，**没有复用** `tree_integ/fwid_host_test.c`。

```
$ clang -fuse-ld=lld.exe -I. out/audit/fwid_host_test.c        -> NOVA_FW=15
  PASS  GX9 words -> fwid_detect() == 15
  PASS  one flipped GX9 word -> 0        (4/4)
  PASS  word fully replaced -> 0          (4/4)
  PASS  GX80 v1.2 words (wrong sites) -> 0 on the GX9 branch

$ clang ... -DFWID_MODEL=12 -> NOVA_FW=12
  PASS  GX80 v1.2 words -> 12 ; GX80 v1.3 words -> 13 ; 4 次翻转 -> 0 ; GX9 words at GX80 sites -> 0
$ clang ... -DFWID_MODEL=13 -> NOVA_FW=13
  PASS  同上（12 / 13 / 翻转 0）
```

`python port/gx9/test_fwid.py` 也 PASS：明文四字命中、单字翻转 → 0、跨机型 0/100000 误判、4 站点不与
hook/stub 重叠（最近距离 `0xd584`）。

### 项 5 — unhook 表：**PASS**

```bash
$ python port/gx9/test_unhook.py
  PASS  UNHOOK_GX9_N == 16 and all arrays agree
  PASS  all 16 addresses distinct / all 16 GX80 source indices distinct
  #00 … #66 全部 OK（16 行）
  PASS  every UNHOOK_GX9_O equals the 4 bytes in the GX9 plaintext
  PASS  every kept site has the same instruction width on GX80 and GX9
RESULT: PASS -- 16/16 GX9 originals reproduce from the plaintext, widths agree.
```

**独立复核**（`out/audit/verify_tables.py`，自己按段表读 `03_program/05_postboot1/06_postboot2/09_postboot5`）：

```
PASS all 16 words match the plaintext at their address
PASS build/gx9/tree_audit/src/unhook_tab.inc == port/gx9/unhook_tab_gx9.inc table
```

16 个地址的 4 字节与表内 `UNHOOK_GX9_O` 全部一致；补丁树里的表与 `port/gx9/unhook_tab_gx9.inc` 逐值相同，
没有被 `apply_patches.sh` 静默改动。

### 项 6 — rom_desc：**PASS**

生成器口径：GX9 表在 `0x044CB6B4`（program 基址 `0x03E80000`），59×6×u32 = **1416 B**；
明文 SHA-256 `72f1c906…0b03c65c`。

独立脚本（只读明文和产物，不 import `gen_romdesc_gx9.py`）：

```
PASS rom_desc has 59*6 = 354 u32
PASS plaintext table is 1416 B
PASS rom_desc bytes == plaintext 1416 B at 0x044cb6b4 (byte for byte)
PASS rom_desc symbol present in out/nova.sym          (sym 0x00AA32C0)
PASS rom_desc lies inside NOVA.BIN (file off 0x902C0)
PASS NOVA.BIN bytes at rom_desc == plaintext 1416 B (byte for byte)
```

即：不仅源码数组对，**链接进 `NOVA.BIN` 的 1416 B 也对**（`rom_desc` 按链接脚本落在 `.text` 的 rodata 区，
不是 `.data`；这不影响结论）。

**临时反向 pstyle 再复原**（用于区分“最终树去 pstyle”与“08:07 romdesc 基线”这两个不同状态，见 §3 末）：
把 `tree_audit` 的 pstyle 反向、构建一次，再正向恢复、重建。反向态 `_end 0x00B077AC`（602,212 B），
恢复后 `NOVA.BIN` sha256 回到 `d203c5c9…`，与审计开始时逐字节相同。

### 项 7 — TCB 常量：**PASS**

只读 GX9 明文（`out/gx9_dec/03_program.bin`，基址 `0x03E80000`）：

```
u32 @ 0x03FC2BE4 = 0x061FDC00     (DAT_03FC2BE4，TCB 池基址)
u32 @ 0x03FC2BF0 = 0x062107F4     (DAT_03FC2BF0，一过尾指针)
0x062107F4 - 0x061FDC00 = 0x12BF4 = 237 * 0x144   ✅
```

`acre_tsk @ 0x03FC2A24` 反汇编（capstone）：

```
03fc2a2c  ldr   r1, [pc, #0x1b4]        ; -> 0x03FC2BE4 = 0x061FDC00
03fc2a30  add.w r0, r0, r7, lsl #4      ; id + id<<4
03fc2a36  add.w r0, r0, r7, lsl #6      ; + id<<6  => id*81
03fc2a3a  add.w r4, r1, r0, lsl #2      ; base + id*81*4 = base + id*0x144
03fc2a3e  sub.w r4, r4, #0x144          ; - stride => base + (id-1)*0x144
```

`0x144`、池值 `0x061FDC00`、尾指针 `0x062107F4` 三者互相自洽，且 `sub #0x144` 是机器码里的立即数，
不是文档抄来的。额外核对 `'THRD'`：literal `0x03FA3250 == 0x54485244`，写入函数 `0x03FA3158`
用 `ldr r0,[pc,#0x7c]` 取它并 `str r0,[r4]`（TCB+0）。

**链接产物侧证（GX9 二进制确实用了这些常量）**：`NOVA.BIN` 的 `nova_entry @0xA13000` 里，编译器把
TCB 基址折成 `movw r3,#0xdabc` + `movt r3,#0x61f` = `0x061FDABC`，再 `ldr.w r3,[r0,#0x144]`——
`0x061FDABC + 0x144 = 0x061FDC00`；`mailbox_service @0xA2883C` 用 `movw #0xf180` + `movt #0x3e9`
= `0x03E9F180`。常量以折叠形式出现，所以不能靠“在 .BIN 里搜 4 字节”判定，必须看反汇编（与
boot-blockers.md §6.3 的结论一致）。

### 项 8 — 门禁：**PASS（现行文档）**

```bash
$ python port/gx9/check_literals.py --tree build/gx9/tree_audit
check_literals: scanned 82 files under build\gx9\tree_audit\src
check_literals: address universe 923 (union map + SDK catalog)
check_literals: 649 raw v1.2 literal(s) at 533 distinct address(es) remain
check_literals: REFUSED -- these call sites still target the GX80 image   (exit 1)
```

| 出处 | 说法 | 与实测 649/533 |
|---|---|---|
| 10:04 FINAL-REPORT | 806 / 636 | ❌ |
| 10:04 CURRENT.md | 653 / 530 | ❌（那是补丁前基线） |
| 10:10 FINAL-REPORT / CURRENT.md / INDEX | 649 / 533 | ✅ |
| tree-integrate.md（09:34，4 补丁态） | 649 / 533 | ✅（恰好同值） |

### 项 9 — 危险常量黑名单：**PASS（1 处休眠残留）**

把 40 个真正参与 GX9 构建的 `.c`（build.sh 的 LIST）和 `src/tramp.S` 全部 `clang -E -P` 预处理（注释已剥离），
再扫 6 个常量：

```
0x800000   2 hit(s)   但两处都是  UCAM_ARENA + 0x00800000u = 0x0C800000
                        (usbcam.h:216 UCAM_BIGOUT_CPU / usbcam.c p_call)，是 R1 工作区偏移，
                        不是 GX80 payload 基址 0x800000
0x80c000   0 hit(s)
0x910000   0 hit(s)
0x90a800   0 hit(s)   （只存在于注释和 unhook.h 的 #else GX80 分支）
0x3f000    0 hit(s)
0x3f100    0 hit(s)   （只存在于注释）
```

结论：**没有活代码把 GX9 payload／mailbox／journal 指到 GX80 地址**。
`#else` 分支里的 `0x90A800` 按审计规则排除（且 GX9 构建不选它，预处理后的 GX9 fw.c 用的是 `0x00B1D800`）。

**残留 R1（不算漏改，但必须登记）**：`build/gx9/tree_audit/build.sh:19` 仍是
`BASE=${1:-0x80c000}`，是活代码默认值；所有文档化的构建都显式传 `0x00a13000`，所以从未被用到。
但任何人裸跑 `./build.sh` 会把 GX9 源码链到 GX80 的 `0x80c000`。同文件 `build.sh:61` 还硬编码打印
`(limit 00910000)`（GX80 上限，`build-tree.sh` 已在注释里说明这是假上限）。

---

## 3. 文档与实测不一致清单

按“条目”计 **6 处**，全部出现在 10:04 的文档快照（FINAL-REPORT 10:02、CURRENT.md 09:20）；
10:07–10:08 的并发文档重写已全部修正。**现行文档与实测一致，无遗留错数字。**

| # | 文档（快照） | 原文数字 | 实测 | 状态 |
|---:|---|---|---|---|
| 1 | `FINAL-REPORT.md` 10:02 §0/§3 | “只剩 2 个符号 / 2 个 #error” | SDK `#error` = 0，构建 `error:` = 0 | 10:07 重写已改 ✅ |
| 2 | `FINAL-REPORT.md` 10:02 §3 | “397 处地址改写（1799 中）” | 637 rewrite / 1141 refuse / 21 skip | 10:07 重写已改 ✅ |
| 3 | `FINAL-REPORT.md` 10:02 §3/§6 | “41/43 入口解析，2 个无条件 #error” | `out/gx9_sdk_report.json`: 43 resolved / 0 unresolved | 10:07 重写已改 ✅ |
| 4 | `FINAL-REPORT.md` 10:02 §0/§3/§4 | “806 处 / 636 地址” | 649 处 / 533 地址 | 10:07 重写已改 ✅ |
| 5 | `CURRENT.md` 09:20 头 | 把 `_end` 写成 `0xB075AC` | 最终值 `0x00B07DAC`（`0xB075AC` 是 08:07 romdesc 补丁前基线，见下） | 10:08 重写已改 ✅ |
| 6 | `CURRENT.md` 09:20 头 | “门禁 653 处/530 地址” | 649 处 / 533 地址（653/530 是补丁前基线） | 10:08 重写已改 ✅ |

### 关于 `0xB075AC`：INDEX D2 是对的（我一度误判，复核后撤回）

`INDEX.md` D2 说“`0xB075AC` 是 romdesc 补丁前基线”。我最初把 pstyle 从**最终 7 补丁树**上反向，
得到 `_end 0x00B077AC`（602,212 B），据此怀疑 INDEX 错。复核 `romdesc-regen.md` §4.3 后确认：
romdesc 补丁是 08:07 在**更早的树**上做的，其补丁前基线正是 `0x00b075ac`（601,708 B），补丁后 `0x00b07bac`
（602,044 B）。两个数不是同一构建状态：

| 构建状态 | NOVA.BIN | `_end` | 出处 |
|---|---:|---|---|
| 08:07 romdesc 补丁前（早期树） | 601,708 B | `0x00B075AC` | romdesc-regen.md §4.3 |
| 08:07 romdesc 补丁后 | 602,044 B | `0x00B07BAC` | 同上 |
| 最终 7 补丁树反向 pstyle（本次实测） | 602,212 B | `0x00B077AC` | `out/audit/build_nopstyle.log` |
| 最终 7 补丁树（本次实测） | 602,548 B | `0x00B07DAC` | `out/audit/build_gx9.log` |

结论：INDEX D2 的“三步链”成立，`0xB075AC` 不是笔误。**此处无文档错，撤回该条。**

### 历史中间态不算错

`tree-integrate.md` 的 602,324 B / `0xB07BAC`（4 补丁态）、`fwdisp-gx9.md` 的 602,364 B / `0xB07BAC`（+32/33）
是它们各自日期的真实中间态，链路自洽（0xB07DAC → 0xB07BAC → 0xB07DAC）；只要不当作最终值引用，不算文档错。

---

## 4. 最严重的问题

1. **技术层没有 FAIL**：7 个补丁干净、构建 0 error、GX80 分支常量正确、16 站点/1416 B/TCB 全部与明文对上。
2. **最严重的是顶层报告在审计开始时已经过期**（10:02 的 FINAL-REPORT、09:20 的 CURRENT.md）：
   它同时错在“构建还卡在 2 个 #error”“门禁 806/636”“SDK 41/43”，并把 08:07 的 romdesc 基线
   `0xB075AC` 当成最终 `_end`。任何按这份报告判断“还不能构建／还差多少”的人都会得到相反结论。
   这不是补丁的问题，是**报告没有跟着产物更新**；`docs-consolidate` 在 10:07–10:08 已把 6 处全部修正，
   现行 FINAL-REPORT / CURRENT.md / INDEX 与我的实测一致（INDEX D2 的 `0xB075AC` 归因经复核也正确）。
3. **审计自身的教训**：我一开始把 `0xB075AC` 当成笔误，是因为只反向 pstyle、没有先查 romdesc-regen.md §4.3
   的 08:07 基线；复核后撤回。结论：**报告数字必须带“哪个构建状态”的限定**，否则中间态和终态会被混读。

---

## 5. 残余风险（不是本次 FAIL，但建议登记）

| ID | 风险 | 证据 | 建议 |
|---|---|---|---|
| R1 | `build.sh` 裸默认 `0x80c000` | `build/gx9/tree_audit/build.sh:19` | GX9 树里改成 `0x00a13000`，或改成必填参数 `BASE=${1:?}`（会改上游 build.sh，需 lead 决定） |
| R2 | `build.sh:61` 打印假上限 `(limit 00910000)` | `build.sh:61` | 已由 `build-tree.sh` 注释说明；可改成打印 memplan `slot_end 0xB33000` |
| R3 | “GX80 回归”只到分支级 | `unhook_tab.inc:26` 无条件 `UNHOOK_GX9_TAB` | 报告里不要写成“完整 GX80 镜像可编”；本次已加范围说明 |
| R4 | `UCAM_ARENA + 0x00800000` 会被朴素 grep 误报成 GX80 基址 | `usbcam.h:216` | 黑名单扫描用 32 位常量重建，不要用裸子串 |

---

## 6. 复跑清单

```bash
cd /d/deepseek-harness/default-workspace/nova-gx9

# 1) 重放
rm -rf build/gx9/tree_audit
PYTHONIOENCODING=utf-8 python port/gx9/rewrite_gx9.py --allow-partial \
  --out-tree build/gx9/tree_audit --report out/audit/rewrite_report.tsv \
  --summary out/audit/rewrite_summary.json
cp port/gx9/sdk/gx9.h build/gx9/tree_audit/sdk/gx80.h
cp port/gx9/fwdisp_gx9.ld build/gx9/tree_audit/fwdisp.ld
sh port/gx9/apply_patches.sh build/gx9/tree_audit

# 2) GX9 构建
. tools/env.sh && export FW=12 OPT=-O2
( cd build/gx9/tree_audit && ./build.sh 0x00a13000 ) | tee out/audit/build_gx9.log
grep -c 'error:' out/audit/build_gx9.log          # 0

# 3) 门禁
python port/gx9/check_literals.py --tree build/gx9/tree_audit   # 649/533, REFUSED

# 4) 独立表校验（unhook / rom_desc / TCB）
python out/audit/verify_tables.py

# 5) fwid 三型
cd build/gx9/tree_audit
../../../tools/llvm/bin/clang -fuse-ld=lld.exe -I. ../../../out/audit/fwid_host_test.c -o ../../../out/audit/fwid_test_default.exe
../../../tools/llvm/bin/clang -fuse-ld=lld.exe -DFWID_MODEL=12 -I. ../../../out/audit/fwid_host_test.c -o ../../../out/audit/fwid_test_12.exe
../../../tools/llvm/bin/clang -fuse-ld=lld.exe -DFWID_MODEL=13 -I. ../../../out/audit/fwid_host_test.c -o ../../../out/audit/fwid_test_13.exe
cd ../../.. && for m in default 12 13; do ./out/audit/fwid_test_$m.exe; done

# 6) 源级测试
python port/gx9/test_unhook.py      # 16/16
python port/gx9/test_fwid.py        # PASS

# 7) 黑名单（预处理所有 GX9 编译单元后扫，见 out/audit/gx9_all.pre）
```

---

## 7. 证据文件（都在 `out/audit/`）

| 文件 | 内容 |
|---|---|
| `regression.tsv` | 9 项结论表 |
| `build_gx9.log` | 完整 GX9 构建日志（0 error / 10 warning） |
| `build_nopstyle.log` / `build_restored.log` | 反向 pstyle / 复原后的构建（`0xB077AC` / `0xB07DAC`） |
| `check_literals.log` | 649/533 REFUSED |
| `test_unhook.log` | 16/16 PASS |
| `verify_tables.log` | 独立 unhook / rom_desc / TCB 校验 |
| `fwid_test_{12,13,default}.log` | 三型 host 测试 |
| `gx80/` | `-DFWID_MODEL=12` 的 `.o`、预处理源码、反汇编 |
| `gx9_all.pre` / `tramp_gx9.pre` | 40 个 GX9 编译单元预处理结果（黑名单扫描输入） |
| `verify_tables.py` / `scan_consts.py` / `fwid_host_test.c` | 本次审计自写的独立校验脚本 |
| `rewrite_report.tsv` / `rewrite_summary.json` | 重写器 1799→637/1141/21 的原始报告 |


---

## 审计后的修复（lead）

| 风险 | 处置 |
|---|---|
| R1 `build.sh` 默认 `0x80c000`、假上限 `00910000` | `rewrite_gx9.py` 新增 `_fix_build_sh()`：树生成时把默认基址改成 `0x00a13000`、上限改成 `0x00B33000`；`build-tree.sh` 改为**校验**（不再是 shell sed，本机 sed 是 WinuxCmd 版，不认 `${...}`） |
| R2 `-DFWID_MODEL=12` 仍用 GX9 journal | 新增 `port/gx9/patches/35-gx9-only-guard.patch`：`unhook_tab.inc` 里 `#if FWID_MODEL != 15 → #error`，**编译期 fail-closed**，不再产出混血镜像 |
| R3 `0x800000` 裸 grep 误报 | 审计已说明是 `UCAM_ARENA+0x00800000`，检查脚本按 32 位常量重建 |

修复后重放：**8 个补丁全部 `applied`**、编译 **0 error**、`_end 0x00B07DAC`、门禁 **649/533**。
