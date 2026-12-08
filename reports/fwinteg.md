# fwinteg — GX9 固件识别（fwid）与 68 站点回滚表（unhook）

> 生成：2026-12-05 · 任务：给 NOVA 的 GX9 移植补上「固件身份」与「热重启回滚表」两块硬依赖
> 输入只读：`repo/`（未改动，`git -C repo status --porcelain` 为空）、`out/gx9_dec/`、`out/gx80_dec/`、`out/hook_sites.tsv|json`、`out/gx9_port/gx9_addrmap_final.tsv`、`out/ghidra/gx9_b3e8/`
> 产物：`port/gx9/fwid_gx9.h`、`port/gx9/unhook_tab_gx9.inc`、`port/gx9/test_fwid.py`、`port/gx9/test_unhook.py`、`port/gx9/gen_fwid_gx9.py`、`port/gx9/gen_unhook_gx9.py`、`out/unhook_refused.tsv`、`out/unhook_sites_gx9.tsv`、`out/fwid_gx9_evidence.tsv`

## 0. 结论速览

| 问题 | 结论 |
|---|---|
| 4 个指纹站点 | `0x03f60030` / `0x0402842a` / `0x041431b8` / `0x0425dde0`，各是一个真实 Thumb-2 `BL`，4 字节字 **在 GX9 全明文里各只出现 1 次**，**在 GX80 V1.3 全明文里 0 次** |
| 站点安全性 | 4 个站点都不在 17 个带 GX9 地址的 hook/形态站点、loader hook 空洞（`0x0407CF76..0x0407D198`）与 loader stub（`0x03E9F000..0x03E9F120`）内；最近距离 `0xd584` B |
| 分散性 | 4 个站点分居 GX9 代码跨度 `0x03E80000..0x042EB610` 的 4 个四分位，两两距离 820,218 / 1,158,184 / 1,158,542 / 1,976,760 / 2,316,726 / 3,136,944 B |
| 跨机型误判 | GX9 明文判为 GX9；GX80 V1.3 明文判不成 GX9。三种 10 万次随机抽样中 **0 次**命中另一机型；两个机型向量不同，`P(同时命中)=0`；单机型解析误判率 `2^-128 ≈ 2.94e-39` |
| 68 站点回滚表 | **16 个成功**写入 `unhook_tab_gx9.inc`；**52 个拒绝**：51 个「没有 high/medium 映射」，1 个「GX80 4 B 指令 vs GX9 2 B 指令」形态不符。全部 52 条拒绝原因逐条落盘 `out/unhook_refused.tsv` |
| 惰性保护 | **成立（条件式）**：4 字任一不符 → `fwid_detect()` 返回 0 → `fw.c` 置 `NB_WRONGFW`、只跑 `nova_inert_task`，不 hook / 不 patch / 不读文件。前提是 GX9 构建按 §6 的三处集成点接线（`NOVA_FW=15`、`fwdisp` 接受 15、GX9 版 `uh_run`） |

---

## 1. 输入与基线

| 项 | 值 |
|---|---|
| GX9 program 明文 | `out/gx9_dec/03_program.bin`，9,895,936 B，sha256 `72f1c9063ed462c6105f1f7ddfadef58…`，链接基址 **`0x03E80000`** |
| GX80 program 明文 | `out/gx80_dec/03_program.bin`，9,437,184 B，sha256 `97958de3d71384d7234ee1c449bfda90…`，链接基址 **`0x00020000`** |
| 其余 GX9 节 | `05_postboot1.bin`（基址 `0x00C40000`）、`06_postboot2.bin`（`0x01080000`）、`09_postboot5.bin`（`0x01800000`） |
| 其余 GX80 节 | `05_postboot1.bin`（`0x00920000`）、`06_postboot2.bin`（`0x00D20000`）、`09_postboot5.bin`（`0x01360000`） |
| 反汇编 | capstone 5.0.7（ARM Thumb） |
| 编译器 | `tools/llvm/bin/clang` 23.1.7，`--target=armv7a-none-eabi` |
| 函数证据 | `out/ghidra/gx9_b3e8/*.c`（Ghidra 12.1.4 反编译，21,968 个函数地址） |

基址不是猜的：GX9 的 4 个公开地址（`0x0409a0a5` 等）取前 8 字节在 `03_program.bin` 唯一命中且「地址 − 文件偏移」恒为 `0x3E80000`（`reports/gx9-mapping-status.md` §2）；本次又用 hook 猎人给出的 GX9 原字节逐条复核（见 §4.3）。

---

## 2. A. `fwid.h` 的 GX9 分支

### 2.1 选择规则（全部由 `gen_fwid_gx9.py` 断言，不靠人眼）

1. 站点必须是 **真 `BL`**：从 Ghidra 函数入口线性反汇编到该地址，恰好落在指令边界上，且该指令是 4 字节 `bl`；
2. 该 4 字节字在 **GX9 全部明文节**里出现次数 == 1，在 **GX80 全部明文节**里出现次数 == 0；
3. 站点不与任何 NOVA hook、loader hook 空洞、loader stub 重叠；
4. `BL` 目标是 **Ghidra 函数入口**，且反编译 C 里能读到对该目标的调用；
5. 4 个站点分别落在 GX9 代码跨度的 4 个四分位，避免挤在一起。

### 2.2 四个站点与证据

| # | GX9 地址 | 文件偏移 | 4 字节字 | 调用的目标 | 所在函数（Ghidra） | 反编译里的调用 | 到最近 patch 区间 |
|---|---|---|---|---|---|---|---|
| 0 | `0x03f60030` | `0x0e0030` | `0xfad2f0b4` | `0x040145d8`（34 B, callers 1） | `FUN_03f60014`（52 B, callers 1） | `FUN_040145d8(0,0)` | `0xd584`（ui_site） |
| 1 | `0x0402842a` | `0x1a842a` | `0xfe67f0be` | `0x040e70fc`（18 B, callers 1） | `FUN_04028204`（1448 B, callers 1） | `FUN_040e70fc(*(u8*)(param_1+0x1e))` | `0x131e4`（grain_size_imm） |
| 2 | `0x041431b8` | `0x2c31b8` | `0xfd90f6dd` | `0x04020cdc`（30 B, callers 8） | `FUN_04143186`（290 B, callers 2） | `FUN_04020cdc(iVar1)` | `0x72a5a`（key_site） |
| 3 | `0x0425dde0` | `0x3ddde0` | `0xfa7bf7e5` | `0x042432da`（20 B, callers 9） | `FUN_0425ddc6`（236 B, callers 1） | `FUN_042432da(...)` | `0x62c04`（movie_auto_iso_cap） |

反汇编上下文（站点行用 `<<` 标出）：

```
0x3f6002c: movs r0, #0 | 0x3f6002e: movs r1, #0 | 0x3f60030: bl #0x40145d8  << | 0x3f60034: adds r0,r0,#1 | 0x3f60036: str r0,[r4,#4]
0x4028424: bpl #0x4028428 | 0x4028426: movs r7,#0 | 0x4028428: ldrb r0,[r4,#0x1e] | 0x402842a: bl #0x40e70fc  << | 0x402842e: cbnz r0,#0x4028438
0x41431b2: cmp r0,#0x1f | 0x41431b4: beq #0x41431bc | 0x41431b6: mov r0,r4 | 0x41431b8: bl #0x4020cdc  << | 0x41431bc: movs r0,#1
0x425ddd8: mov r3,r7 | 0x425ddda: adds r0,#0x44 | 0x425dddc: nop.w | 0x425dde0: bl #0x42432da  << | 0x425dde4: cbz r0,#0x425de38
```

目标函数入口的指令（证明是函数而不是中途地址）：

```
0x040145d8: push {r4, lr} ; cmp r1, #0 ; beq ...
0x040e70fc: push {r4, lr} ; bl #0x400e6c0 ; cmp r0, #0xc
0x04020cdc: push {r4, lr} ; bl #0x4026a32 ; ldr r0, [pc, #0x348]
0x042432da: push {r4, lr} ; bl #0x42432c6 ; cmp r0, #0
```

> `0x03f60030` 恰好位于 GX9 版本块（版本字 `0x0151` 在 `0x03F60002`，`reports/gx9-target-fields.md`）之后 0x2E 字节的函数里；版本块头部只有 0x14 字节，站点在 `+0x30`，不在版本字或 loader 会改写的字段上。

### 2.3 唯一性（逐字复核）

| 站点字 | 在 GX9 全部 35 个非空节 | 在 GX80 全部 24 个非空节 |
|---|---|---|
| `0xfad2f0b4` | 1（`03_program.bin`） | 0 |
| `0xfe67f0be` | 1（`03_program.bin`） | 0 |
| `0xfd90f6dd` | 1（`03_program.bin`） | 0 |
| `0xfa7bf7e5` | 1（`03_program.bin`） | 0 |

「出现次数」用原始字节 `bytes.count()` 统计，允许任意字节对齐命中，不是只看 2 字节边界；4 个字互不相同。

### 2.4 不被 patch 的证据

排除集 = `out/hook_sites.json` 里 17 个带 `gx9_addr` 的站点（按其 `gx9_insn_size` 取区间）+ `port/gx9/targets_gx9.draft.json` 的 loader hook 空洞 `0x0407CF76..0x0407D198` + loader stub `0x03E9F000..0x03E9F120`。4 个站点与排除集的最小距离是 **`0xd584` 字节**（站点 0 到 `ui_site`），没有任何重叠。

为什么这一点在热重启时尤其重要：`fwid_detect()` 在 `fw.c:590` 调用，早于 `uh_run()`（`fw.c:595`）和任何 patch。上一次 NOVA 的 hook 会留在 RAM 里，如果指纹站点本身是 hook 站点，热重启时读到的就是 NOVA 的分支字而不是原字节，判型会错误地返回 0。本次 4 个站点全部避开 hook 与 loader patch，所以冷启动/热重启读到的都是镜像原字节。

### 2.5 分散性

GX9 的 `BL` 只分布在 `0x03E80000..0x042EB610`（再往后是数据/rodata，`0x4338000` 之后 `BL` 数为 0）。把该代码跨度四等分：

| band | 地址范围 | 选中站点 |
|---|---|---|
| 0 | `0x03E80000..0x03F9AD84` | `0x03f60030` |
| 1 | `0x03F9AD84..0x040B5B08` | `0x0402842a` |
| 2 | `0x040B5B08..0x041D088C` | `0x041431b8` |
| 3 | `0x041D088C..0x042EB610` | `0x0425dde0` |

两两直线距离：`0xc83fa`（820 KB）、`0x11ac28`（1.16 MB）、`0x11ad8e`（1.16 MB）、`0x1e3188`（1.98 MB）、`0x2359b6`（2.32 MB）、`0x2fddb0`（3.14 MB）。

### 2.6 产物 `port/gx9/fwid_gx9.h`

与上游 `fwid.h` 同 API、同读取形状（两个半字拼 32 位）：

```c
#define FWID_N 4
#define FWID_GX9_ID 15
static const unsigned int FWID_ADDR[FWID_N] = { 0x03f60030u, 0x0402842au, 0x041431b8u, 0x0425dde0u };
static const unsigned int FWID_GX9[FWID_N]  = { 0xfad2f0b4u, 0xfe67f0beu, 0xfd90f6ddu, 0xfa7bf7e5u };
static inline int fwid_detect(void) { /* 4 个都相等才返回 15，否则 0 */ }
static inline int fwid_detect_gx9(void) { return fwid_detect(); }
```

`NOVA_FW` 默认 15。没有复用上游 12/13：GX9 的文件 API、hook 地址、回滚表都是另一套，返回 13 会让 `fwdisp.c` 去用 v1.3 的 `FWID_FS_*`，属于静默错配。

---

## 3. 跨机型互斥与误判率

`port/gx9/test_fwid.py` 全部 PASS（`RESULT: PASS`）：

| 组 | 检查 | 结果 |
|---|---|---|
| 1 | GX9 V1.5 明文读 4 字 = `FWID_GX9`，`fwid_detect()` = 15 | PASS |
| 2 | 任一字翻 1 bit → `fwid_detect()` = 0（fail-closed） | PASS |
| 3 | 上游 `fwid.h` 的 4 个地址在 GX80 V1.3 明文上 = `FWID_V13`，判为 13；且 ≠ `FWID_V12` | PASS |
| 4 | GX80 V1.3 明文按同一文件偏移投影 ≠ GX9 向量；4 个 GX9 字在 GX80 全镜像里 0 次；判不成 GX9 | PASS |
| 5 | GX9 明文按上游地址的同一文件偏移投影 ≠ V12、≠ V13 | PASS |
| 6 | 三种 10 万次随机 4 字组合 | **0 / 100000**（每种） |
| 7 | 4 个站点不与 17 个带地址的 hook / loader 空洞 / stub 重叠 | PASS（最近 `0xd584`） |

随机抽样三个来源：

| 抽样器 | 命中 GX9 | 命中 GX80 V12/V13 | 同时命中 |
|---|---|---|---|
| 均匀随机 32 位 4 字 | 0 / 100000 | 0 / 100000 | **0** |
| GX9 镜像随机 2 字节对齐读 4 字 | 0 / 100000 | 0 / 100000 | **0** |
| GX80 镜像随机 2 字节对齐读 4 字 | 0 / 100000（误判为 GX9） | — | **0** |

- 解析误判率：一个固定 4 字指纹的偶然命中概率是 `(1/2^32)^4 = 2^-128 ≈ 2.94e-39`；采样 10 万次的上界（rule of three, 95%）是 `3e-5`，实测 0。
- 「同时命中」在数学上恒为 0：两个机型的目标向量不同，一个 4 元组不可能同时等于两个不同的向量；实测也印证为 0。
- 局限（不掩盖）：工作区里只有 **GX80 V1.3** 明文，没有 V1.2 明文。因此 `FWID_V12` 只做了「向量不同」的断言，没有冒充 V1.2 镜像测试。V12 的 4 个地址与 V13 相同，只是 4 个字不同（上游 `fwid.h` 注释）。

---

## 4. B. 68 站点回滚表

### 4.1 上游格式解析（`repo/developer/src/unhook_tab.inc`）

- `UNHOOK_N 68`；
- `UNHOOK_A3[3*68]`：站点地址 = `(a3[3i] | a3[3i+1]<<8 | a3[3i+2]<<16) << 1`（v1.2 地址）；
- `UNHOOK_O[68]`：4 字节原始字（v1.2；v1.3 用 `UNHOOK_X13` 的 5 条例外覆盖）；
- `UNHOOK_D13[68]`：v1.3 地址 = v1.2 地址 + `4 * D13[i]`；
- `UNHOOK_X13[2*NX+1]`：`{index, v1.3 original}` 对，末尾 0 结尾。

解析后逐条用 GX80 V1.3 明文复核：**68/68 命中，0 mismatch**（脚本内断言）。这一步同时证明了基址 `0x20000`、postboot1 `0x920000`、postboot2 `0xd20000` 的用对了。

### 4.2 映射策略（宁缺勿猜）

1. 站点 v1.3 地址必须出现在 `out/hook_sites.tsv` 且 `class ∈ {high, medium}` 并给出 `gx9_addr`；或出现在 `gx9_addrmap_final.tsv` 且 `class == high` 且 `gx9 != 0`；
2. 两个来源都给出地址但 **不一致 → 拒绝（conflict）**，不挑一个；
3. 原始字节 **只从 GX9 明文现场读**，长度沿用 GX80 的 4 字节；
4. 形态检查：GX80 首个指令宽度必须等于 GX9 首个指令宽度。4 字节窗口回滚的前提是两边形态同类；`4 B → 2 B` 的直接拒绝；
5. 映射不到、读不到、形态不符 → 全部进 `out/unhook_refused.tsv`，不写「近似地址」。

### 4.3 统计

```
68 站点
├─ 有 high/medium 映射        17  （11 high + 6 medium，全部来自 hook_sites.tsv）
│   ├─ 形态一致 → 写入         16
│   └─ 形态不符 → 拒绝          1  （#2 grain_size_imm：GX80 4B ldrh.w / GX9 2B ldrh）
└─ 无可用映射 → 拒绝          51
    ├─ hook 缺失 + addrmap REFUSE      37
    ├─ hook REFUSE + addrmap REFUSE     6
    ├─ hook 缺失 + addrmap single       3
    ├─ hook 缺失 + addrmap absent       3
    └─ hook REFUSE + addrmap absent     2
```

- `gx9_addrmap_final.tsv` 对这 68 个地址的 `class` 是 **0 个 high**（43 个 single、多数 REFUSE、少数无行），所以本表没有一个地址来自 addrmap；这与「addrmap 的 high 才能用」的规则一致。
- 16 个成功项中 7 个在 postboot1（`0xcbd47c` 等）、9 个在 program；可映射的 17 个里 #2 也在 program；读取时按节基址切换文件，不是硬套 `03_program.bin`。若要严格只读 `03_program.bin`，这 7 个站点会被错误地判为「读不到」——那才是真的错。

### 4.4 16 个成功项

| # | GX80 v1.3 | GX9 | GX9 原 4 字节 | GX9 首指令 | 来源 |
|---|---|---|---|---|---|
| 0 | `0x000a355c` | `0x03f6d5b4` | `0xfc2ff2ad` | `bl #0x421ae16` | hook high |
| 1 | `0x000be240` | `0x0400ea8a` | `0xfff5f7ff` | `bl #0x400ea78` | hook high |
| 3 | `0x000e3b52` | `0x0403b9fa` | `0xf878f000` | `bl #0x403baee` | hook high |
| 4 | `0x000e6842` | `0x0403ee84` | `0xfb72f011` | `bl #0x405056c` | hook medium |
| 11 | `0x0012668c` | `0x040ac660` | `0x1221e9d7` | `ldrd r1,r2,[r7,#0x84]` | hook medium |
| 14 | `0x0014586e` | `0x041fb1d8` | `0x5900f240` | `movw sb,#0x500` | hook medium |
| 15 | `0x001651d2` | `0x041b5c12` | `0xfe48f7ff` | `bl #0x41b58a6` | hook medium |
| 16 | `0x00182400` | `0x03f79462` | `0xfca7f27f` | `bl #0x41f8db4` | hook high |
| 31 | `0x002b58e8` | `0x0406c368` | `0xfb1ff013` | `bl #0x407f9aa` | hook high |
| 60 | `0x0093d5c4` | `0x00cbd47c` | `0x4ff0e92d` | `push.w {…}` | hook medium |
| 61 | `0x0095d144` | `0x00c59628` | `0x4fffe92d` | `push.w {…}` | hook high |
| 62 | `0x00964408` | `0x00c5a442` | `0xb5704a40` | `ldr r2,[pc,#0x100]` | hook high |
| 63 | `0x00970f78` | `0x00c42032` | `0xf40df46d` | `bl #0x4af850` | hook high |
| 64 | `0x0097249c` | `0x00c4328c` | `0xf2e0f46c` | `bl #0x4af850` | hook high |
| 65 | `0x00a2ff2c` | `0x00d26642` | `0xf64fb530` | `push {r4,r5,lr}` | hook high |
| 66 | `0x00a324d8` | `0x00d2824e` | `0x4606b570` | `push {r4,r5,r6,lr}` | hook high |

对 16 个成功项逐一做了三重校验：① `UNHOOK_GX9_O` 与 GX9 明文 4 字节一致（`test_unhook.py` 重读）；② 与 hook 猎人记录的 `orig_bytes_gx9` 逐字节一致（17 个可映射站点含 #2 都通过）；③ GX80 首指令宽度 == GX9 首指令宽度。

### 4.5 典型拒绝原因

| 例子 | 原因 |
|---|---|
| #2 `0x000e3762` | `grain_size_imm`：GX80 `40f20058` = 4 B `ldrh.w r0,[r0,#0xce]`；GX9 `0088adf8` = 2 B `ldrh r0,[r0]`。4 字节回滚窗口的形态契约不成立 → 拒绝（`hook_sites.tsv` 自己也写了无符号扩展丢失的 WARNING） |
| #39/#41/#43 | addrmap 只有 `single`（仅 Ghidra 一致，非 high），如 `0x04370a34`；按规则不用 → 拒绝 |
| #25/#30 | hook 明确 REFUSE（12 B 函数有 ≥8 个字节相同 stub；`ldr r4,[pc,#]` 候选是另一个函数），addrmap 无行 → 拒绝 |
| #5–#10、#17–#44 多数 | hook 无记录、addrmap REFUSE（片外/BSS/RAM 类，或没有唯一位置）→ 拒绝 |

完整 52 条见 `out/unhook_refused.tsv`；全部 68 条的映射/形态/结论见 `out/unhook_sites_gx9.tsv`。

### 4.6 产物格式 `port/gx9/unhook_tab_gx9.inc`

不能沿用 `UNHOOK_A3`：它把地址 `>>1` 后塞 24 位，最大 `0x1FFFFFE`（32 MiB）；GX9 的 program 地址从 `0x03F6D5B4` 起，塞不进去。因此 GX9 表用绝对 u32：

```c
#define UNHOOK_GX9_N 16
static const unsigned int  UNHOOK_GX9_ADDR[16] = { … };   /* GX9 绝对地址 */
static const unsigned int  UNHOOK_GX9_O[16]    = { … };   /* GX9 明文原 4 字节 */
static const unsigned char UNHOOK_GX9_IDX[16]  = { … };   /* 对应原 GX80 表下标，审计用 */
```

消费方式（GX9 版 `unhook.h`）：`if (uh_rd(a) == o) continue;` 否则把 `o` 的 4 字节写回 `a`，与上游逐站点逻辑一致；仍建议沿用上游的 irq_lock + D-cache clean + I-cache invalidate。

### 4.7 验证

- `port/gx9/test_unhook.py`：`RESULT: PASS` — 16/16 从 GX9 明文重读命中、地址唯一、下标唯一、两边指令宽度一致。
- `out/unhook_sites_gx9.tsv` 里 17 个可映射站点的 `gx9_orig` 与 `hook_sites.tsv` 的 `orig_bytes_gx9` 全部一致（脚本断言）。

---

## 5. 编译验证（`tools/llvm` clang）

```bash
./tools/llvm/bin/clang.exe --target=armv7a-none-eabi -march=armv7-a -mthumb \
  -O2 -ffreestanding -Wall -Wextra -std=c11 -I port/gx9 \
  -c port/gx9/fwinteg_compile_check.c -o out/fwinteg_compile_check.o
# exit 0，无 warning
```

`fwinteg_compile_check.c` 同时 `#include "fwid_gx9.h"` 与 `#include "unhook_tab_gx9.inc"`，并实际引用 `fwid_detect()`、`UNHOOK_GX9_ADDR/O/IDX`。产物符号：

```
00000000 T fwinteg_fwid_probe
000000c2 T fwinteg_unhook_probe
00000000 r UNHOOK_GX9_ADDR
00000040 r UNHOOK_GX9_O
00000000 r UNHOOK_GX9_IDX
```

（第一次编译出现过一条 `-Wcomment`：`.inc` 注释里的 `out/gx9_dec/*.bin` 触发了 `/*` 嵌套警告；已改成不含 `/*` 的措辞并重编，当前 0 warning。）

---

## 6. GX9 上的「惰性保护」判定

### 6.1 机制链（上游源码，行号以 `repo/` 当前快照为准）

```
fw.c:590   int fw = fwid_detect();
fw.c:595   int uh = fw == NOVA_FW ? uh_run(fw) : 0;
fw.c:608   if (fw != NOVA_FW) { stage = NB_WRONGFW; why = 0x46570000|fw; ck.task = nova_inert_task; }
fw.c:610   if (fw == NOVA_FW && id > 0 && id <= 219) { … 建 journal … }
```

`nova_inert_task`（`fw.c:554` 起）只服务 PC mailbox 的 raw call，固件调用只有 `dly_tsk`；`nova_entry` 在 wrong-fw 时不 hook、不 patch、不读文件。`boot.h:5` 也把 `NB_WRONGFW` 定义为「惰性、什么都不装」。

### 6.2 判定

| 条件 | 是否成立 | 证据 |
|---|---|---|
| GX9 V1.5 → 判为 GX9 | ✅ | 4/4 字命中，返回 15（test 1） |
| 任一指纹字不符 → 0 | ✅ | 翻 1 bit 测试 4/4 返回 0（test 2） |
| GX9 判不成 GX80 v1.2/v1.3 | ✅ | 向量不等；随机 10 万次 0 命中（test 5/6） |
| GX80 V1.3 判不成 GX9 | ✅ | 4 个字在 GX80 全镜像 0 次；随机 10 万次 0 误判（test 4/6） |
| 热重启时指纹仍是原字节 | ✅ | 4 个站点不在任何 hook / loader patch 区间；最近 `0xd584` |
| 未来 GX9 固件改动了任一站点 | ✅（fail-safe） | 地址仍映射在 program 区，读到不同字 → 返回 0 → 惰性；不会「错装」 |

**结论：在 GX9 上「惰性保护」成立**，而且是 fail-safe 方向：指纹不匹配时拒绝安装，不会把 GX80 的补丁装到 GX9 上，也不会把未来 GX9 固件误当 V1.5。

必须说清的两个边界：

1. **只有一份 GX9 V1.5 镜像**，无法自证「这 4 个 BL 在 GX9 后续版本里一定不动」。但设计方向是安全的：站点一旦移动/编码变化，检测返回 0，NOVA 保持惰性；不会出现「版本变了还硬装」。真正需要防的是「4 个字全中但版本不同」，这要求 4 个独立 BL 同时保持编码，概率极低。
2. **GX9 构建不要拿到 GX80 上跑**。GX9 指纹地址（`0x03f60030…`）在 GX80 的镜像范围（`0x20000..0x920000`）之外，真实读取会取指/数据异常，而不是返回 0。惰性保护针对的是「GX9 硬件上的未知 GX9 固件」；跨机型由「GX9 构建只随 GX9 安装包分发」保证，指纹测试只证明两套向量互斥。

### 6.3 集成点（本任务只交表，不改 `repo/`）

1. `port/gx9/fwid_gx9.h` 覆盖 `build/gx9/src/fwid.h`（或在 GX9 分支 `#include` 它）；
2. `NOVA_FW` 必须为 15（头文件已默认）；
3. `fwdisp.c:70` 的 `if (fw != 12 && fw != 13) return -199;` 要加上 15，否则 GX9 的卡分发器在进入惰性路径前就退出（`-199`），PC mailbox 也不可用；
4. `fwdisp.c` 还引用 `FWID_FS_V12/V13`；GX9 的文件 API 需另取（`out/equivalents.json` 里 `fs_open/fs_read/fs_close` 有候选 `0x4209a2c / 0x4209bea / 0x4209bdc`，属于另一条任务线，本任务未把它写进 `fwid_gx9.h`，避免未经复核的常量混进身份头）；
5. GX9 版 `unhook.h` 需要：用 `UNHOOK_GX9_ADDR/O` 的循环替换 `UNHOOK_A3` 循环，并把 `uh_persistent` / `uh_nova` / `uh_nova_ptr_site` / postboot 冷启动守卫里的 GX80 地址窗口（`0x20000..0x7d0000`、`0x920000..`、`NOVA 0x7d0000..0x920000`）换成 GX9 的（program `0x3E80000..0x47F0000`、NOVA payload `0x9F0000..0xC40000`、postboot `0xC40000..0x19C0000`）。表本身已经按 GX9 地址生成，这一条是消费侧改造。

第 1–5 条属于既有移植/构建工作的集成，不需要新的待办条目；共享台账 `_todo.json` 由 lead 统一维护，本任务未改动它（任务允许的产物范围只到 `port/gx9/`、`out/`、`reports/fwinteg.md`）。

---

## 7. 复跑

```bash
cd nova-gx9

# 生成（会重新断言全部选择规则，任何一条不成立就报错退出）
PYTHONIOENCODING=utf-8 python port/gx9/gen_fwid_gx9.py
PYTHONIOENCODING=utf-8 python port/gx9/gen_unhook_gx9.py

# 验证
PYTHONIOENCODING=utf-8 python port/gx9/test_fwid.py      # -> RESULT: PASS
PYTHONIOENCODING=utf-8 python port/gx9/test_unhook.py    # -> RESULT: PASS

# 编译
./tools/llvm/bin/clang.exe --target=armv7a-none-eabi -march=armv7-a -mthumb \
  -O2 -ffreestanding -Wall -Wextra -std=c11 -I port/gx9 \
  -c port/gx9/fwinteg_compile_check.c -o out/fwinteg_compile_check.o
```

`gen_fwid_gx9.py` 不满足条件会 `AssertionError`；`gen_unhook_gx9.py` 在源表与 GX80 明文对不上、映射冲突、形状不符时会拒绝/报错，不会产出半真表。

---

## 8. 产物清单

| 文件 | 内容 | sha256 前 16 位 |
|---|---|---|
| `port/gx9/fwid_gx9.h` | GX9 指纹头（`FWID_N/FWID_ADDR/FWID_GX9/fwid_detect()`） | `3dc791abe991e636` |
| `port/gx9/unhook_tab_gx9.inc` | 16 条 GX9 回滚表（绝对地址 + 原字节 + 源下标） | `adb4be0706f60fa5` |
| `port/gx9/test_fwid.py` | 互斥/惰性/随机误判测试 | `7e4abec9bd58dc96` |
| `port/gx9/test_unhook.py` | 回滚表原字节/宽度复核 | — |
| `port/gx9/gen_fwid_gx9.py` | 指纹选取与证据生成（带断言） | — |
| `port/gx9/gen_unhook_gx9.py` | 68 站点映射/取舍/生成 | — |
| `port/gx9/fwinteg_compile_check.c` | clang 编译探针 | — |
| `out/fwid_gx9_evidence.tsv` | 4 站点逐条证据（地址/偏移/字/目标/函数/上下文） | `b1a3832d2a23e6de` |
| `out/unhook_sites_gx9.tsv` | 68 站点全量审计 | `e38b618238c895c6` |
| `out/unhook_refused.tsv` | 52 条拒绝及原因 | `dc4a167e400ec4c8` |
| `out/fwinteg_compile_check.o` | 编译产物（非交付件） | — |

`repo/` 未改动（`git -C repo status --porcelain` 为空）。
