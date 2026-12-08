# tree-integrate — 把 GX9 指纹与回滚表接进构建树

> 任务：把 `port/gx9/fwid_gx9.h`（GX9 固件身份）与 `port/gx9/unhook_tab_gx9.inc`（16 站点回滚表）接入
> `rewrite_gx9.py → apply_patches.sh → build-tree.sh --tree` 这条链，产出两个可对"重写后的树"应用的补丁。
> 日期：2026-12-06 · 执行人：tree-integrate · 基线树：`build/gx9/tree`（08:56 生成，已含 20/pstyle 两个补丁）

## 0. 结论速览

| 问题 | 结论 |
|---|---|
| 两个补丁是否干净应用 | **是**。用 `rewrite_gx9.py --allow-partial` 现场重生成的树上，`apply_patches.sh` 依次应用 `20 / 30 / 31 / pstyle` 四个补丁，全部 `applied`，无 fuzz、无 reject；补丁后 `fwid.h / unhook.h / unhook_tab.inc / i18n.c` 与 `build/gx9/tree_integ/src/` 逐字节一致 |
| 编译 error 数 | **0 error**（release + test 两个 flavour 都链接成功），10 条 warning 全是上游既有的 unused-variable；补丁还消掉了基线里 4 条 `-Wtautological-overlap-compare` |
| 产物大小 | release `NOVA.BIN` **602,324 B**、payload **603,724 B**、`_end 0xB07BAC`；test `NOVA.BIN` **607,444 B**、payload **608,844 B**、`_end 0xB097AC`；均在 memplan `slot_end 0xB33000` 内 |
| `fwid_detect()` 在 GX9 上返回 15 | **静态证明成立**：host 测试跑真实头文件代码，`-DNOVA_FW=12`（build.sh 实际传的值）下 `NOVA_FW=15`、`fwid_detect()==15`，4 个字任一翻转 → 0；二进制 `nova_entry` 反汇编里能读到 4 个站点/4 个指纹字，指纹全等时置 `fw=15<<8` 并调 `uh_run()` |
| 字面量门禁 | **仍拒绝（预期）**：649 处 / 533 个地址。同一棵树补丁前是 653 处 / 530 个地址；两个新补丁净效果 **−4 处 / +3 地址**（删掉 GX80 表里 8 处 `0x01d22594`，加入 4 处在 `#else` 里被预处理掉的 GX80 几何常量） |
| `repo/` 与主树 `build/gx9/tree` | **未改**。`repo/` 下 09:20 后 0 个文件（运行中生成的一个 `repo/installer/gx80inst/__pycache__/*.pyc` 已删除）；主树 09:20 后 0 个文件被改动 |

## 1. 产物

| 文件 | 内容 | sha256（前 16） |
|---|---|---|
| `port/gx9/patches/30-fwid-gx9.patch` | `src/fwid.h` 合并 GX9 分支（1 文件 / 1 hunk / 117 行） | `282b48cce8925c55` |
| `port/gx9/patches/31-unhook-gx9.patch` | `src/unhook_tab.inc` + `src/unhook.h` + `src/i18n.c`（3 文件 / 8 hunk / 243 行） | `f6c1a595c9ac85a4` |
| `build/gx9/tree_integ/` | 验证副本（重写树 → 四个补丁 → 编译产物） | — |
| `build/gx9/tree_integ/fwid_host_test.c` | host 侧 `fwid_detect()` 等价测试（见 §5） | — |
| `reports/tree-integrate.md` | 本报告 | — |

补丁统一用 `a/src/...`、`b/src/...` 路径，`patch -p1` 直接可吃；只碰 `src/`，不碰 `build.sh` / 链接脚本 / `sdk/`。

## 2. 补丁 30：`src/fwid.h` 合并 GX9 指纹

### 2.1 改法（保留 GX80 分支，不替换）

```c
#define FWID_GX9_ID 15
#define FWID_N 4
#define FWID_GX9_N 4
/* GX80，原样保留 */
static const unsigned int FWID_ADDR[FWID_N] = { 0x000a0080u, 0x000ac160u, 0x000d0208u, 0x000e2204u };
static const unsigned int FWID_V12[FWID_N]  = { ... };
static const unsigned int FWID_V13[FWID_N]  = { ... };
/* GX9，来自 port/gx9/fwid_gx9.h，站点不改 */
static const unsigned int FWID_GX9_ADDR[4] = { 0x03f60030u, 0x0402842au, 0x041431b8u, 0x0425dde0u };
static const unsigned int FWID_GX9[4]      = { 0xfad2f0b4u, 0xfe67f0beu, 0xfd90f6ddu, 0xfa7bf7e5u };

static inline int fwid_detect(void)
{
#if NOVA_FW == FWID_GX9_ID
    /* 只读 GX9 站点：4 个都相等 -> 15，否则 0 */
#else
    /* 上游 GX80 V12/V13 读取逻辑原样保留：返回 12 / 13 / 0 */
#endif
}
```

`FWID_READ_WORD(a)` 只是把上游"两个半字拼 32 位"的读法提成宏（语义完全一致），好让 host 测试替换成内存模型。

### 2.2 为什么 `NOVA_FW` 不能直接沿用 build.sh 的 `-DNOVA_FW=$FW`

- `build.sh` 里 `FWDEF="-DNOVA_FW=$FW"`，而 `port/gx9/build-tree.sh` 仍 `export FW=12`（上游的"输出文件版本号"）。
- 如果 GX9 树里 `NOVA_FW` 真是 12：`fwid_detect()` 会去读 GX80 的 `0x000a0080..`——这些地址不在 GX9 的 program 镜像里，
  轻则判 0（NOVA 永远惰性，正是任务说的缺陷），重则取指/数据异常。
- 因此补丁让 `NOVA_FW` 只由 `FWID_MODEL` 推导，默认 15（本树是 GX9 树），显式忽略 build.sh 的 `-DNOVA_FW=$FW`：

```c
#ifndef FWID_MODEL
#define FWID_MODEL 15          /* 本树 = DC-GX9 V1.5 */
#endif
#ifdef NOVA_FW
#undef NOVA_FW                 /* build.sh 的 $FW 是输出命名，不是机型 */
#endif
#define NOVA_FW FWID_MODEL
```

同一份头文件仍可编 GX80：`-DFWID_MODEL=12`（v1.2）或 `-DFWID_MODEL=13`（v1.3），走 `#else` 的 GX80 分支。
`FWID_FS_V12/V13` 保留；GX9 的 file API（`out/equivalents.json` 里的候选）**没有**塞进身份头——
`fwdisp.c` 仍会对 `fw=15` 返回 `-199`，卡分发器这条线见 §8.1。

### 2.3 4 个 GX9 站点（原样，不重新发明）

| # | 地址 | 4 字节字 | BL 目标 |
|---|---|---|---|
| 0 | `0x03f60030` | `0xfad2f0b4` | `0x040145d8` |
| 1 | `0x0402842a` | `0xfe67f0be` | `0x040e70fc` |
| 2 | `0x041431b8` | `0xfd90f6dd` | `0x04020cdc` |
| 3 | `0x0425dde0` | `0xfa7bf7e5` | `0x042432da` |

## 3. 补丁 31：回滚表、消费者与 journal 落点

### 3.1 `src/unhook_tab.inc`：GX9 绝对 u32 表

`port/gx9/unhook_tab_gx9.inc` 原样接入，并加 `#define UNHOOK_GX9_TAB 1` 让消费者选择几何：

```c
#define UNHOOK_GX9_TAB 1
#define UNHOOK_GX9_N 16
static const unsigned int  UNHOOK_GX9_ADDR[16] = { 0x3f6d5b4u, ... };  /* 绝对 u32 */
static const unsigned int  UNHOOK_GX9_O[16]    = { 0xfc2ff2adu, ... }; /* GX9 明文原 4 字节 */
static const unsigned char UNHOOK_GX9_IDX[16]  = { 0, 1, 3, ... };     /* 源 GX80 表下标，审计用 */
```

为什么必须换成绝对 u32：上游 `UNHOOK_A3` 把地址 `>>1` 后塞 24 位，最大 `0x1FFFFFE`；GX9 站点从 `0x03F6D5B4` 起，
塞不进去。上游 68 站点表仍原样留在 `repo/developer/src/unhook_tab.inc`，没有被改。

### 3.2 `src/unhook.h`：两套消费者 + GX9 地址几何

- 保留两条循环：`#ifdef UNHOOK_GX9_TAB`（绝对 u32）与 `#else`（上游 packed 24 位 + `UNHOOK_D13/X13`）。
- 地址窗口改由宏给出（GX9 / GX80 两套），`uh_persistent / uh_nova / uh_nova_ptr_site / uh_replay / uh_run` 统一引用：

| 宏 | GX9 V1.5 | GX80 上游 |
|---|---|---|
| `UH_PROG_LO..HI` | `0x03E80000..0x047F0000` | `0x00020000..0x007D0000` |
| `UH_NOVA_LO..HI` | `0x009F0000..0x00B33000` | `0x007D0000..0x00920000` |
| `UH_PB12_LO..HI` | `0x00C40000..0x017C0000` | `0x00920000..0x01320000` |
| `UH_PB5_LO..HI` | `0x01800000..0x019C0000` | `0x01360000..0x01500000` |
| `UH_IRQ_LOCK/RESTORE` | `0x4326468 / 0x41b1c30` | `0x031ccc / 0x031d60` |

GX9 值来自 `out/gx9_memplan.json`（NOVA slot）与 `reports/gx9_toc.json`（program/postboot），program 端也用了
`03_program.bin` 的链接基址 `0x03E80000` + `0x970000 B` 的硬证据。

**一个容易写错的点**：GX9 的 program 站点（`0x03F6D5B4..`）在数值上 **大于** postboot 范围（`0x00C40000..`）。
上游的冷启动守卫 `if (a >= 0x920000 && ...)` 在 GX9 上会把 program 站点也当成 postboot，从而拒绝回滚。
补丁改成显式区间判断：

```c
#define UH_POSTBOOT(a) (((a) >= UH_PB12_LO && (a) < UH_PB12_HI) || ((a) >= UH_PB5_LO && (a) < UH_PB5_HI))
...
if (UH_POSTBOOT(a) && !(w >= UH_NOVA_LO && w < UH_NOVA_HI) && !(uh_nova(w) && uh_target(a, w) - UH_NOVA_LO < UH_NOVA_SPAN)) continue;
```

`uh_replay` 的"别写进 NOVA"守卫也换成 `a + n > UH_NOVA_LO && a < UH_NOVA_HI` 的 GX9 区间；lower bound 用
`UH_IMAGE_LO=0x20000`（loader1-3 到 `0x13000` 为止）。

### 3.3 journal 落点与 i18n arena（本补丁一并修正）

补丁 30 让 NOVA 第一次能在 GX9 上真正安装，于是 `fw.c` 的 warm-restart journal 从"永远不执行"变成"必然执行"。
`NJ_AT` 如果还是 GX80 的 `0x0090A800`，就会往 GX9 program 装载区 `0x80000..0x9F0000` 里写 journal。因此补丁 31：

```c
#ifdef UNHOOK_GX9_TAB
#define NJ_AT  0x00b1d800u        /* out/gx9_memplan.json: journal */
#define NJ_END 0x00b1ef00u        /* out/gx9_memplan.json: stub  */
#else
#define NJ_AT  0x0090a800u        /* 上游 GX80 */
#define NJ_END 0x0090ff00u
#endif
```

- 依据：`out/gx9_memplan.json` 的 `layout.journal = 0x00B1D800`、`layout.stub = 0x00B1EF00`；
  `port/gx9/nova_gx9.ld` 的注释同样写着 "journal at 0xB1D800, stub at 0xB1EF00, scratch ends 0xB33000"。
  新 journal 大小 `0xB1EF00-0xB1D800-32 = 0x16E0` → `NJ_CAP = 244` 条（单条 24 B）。
- GX9 分支不再 replay GX80 的 `NJ_AT_B24/0x906000/0x904000/NJ_AT_B18` 旧 journal（这些地址在 GX9 program 镜像里）；
  `#ifndef UNHOOK_GX9_TAB` 才保留这段。
- `src/i18n.c` 的 `I18N_ARENA_END` 从 `0x0090A800` 跟到 `0x00B1D800`：语言包 arena 是 `[_end, NJ_AT)`，
  不一起改就会与 journal 脱节（原值在 GX9 上还小于 `_end`，arena 长度为 0）。

## 4. 应用与编译验证

### 4.1 从"现场重写的树"验证（不是用现成树倒推）

```bash
cd nova-gx9
PYTHONIOENCODING=utf-8 python port/gx9/rewrite_gx9.py --allow-partial \
  --out-tree build/gx9/tree_integ/.rewrite_base \
  --report build/gx9/tree_integ/rewrite_check.tsv \
  --summary build/gx9/tree_integ/rewrite_check.json
# -> 1141 unresolved, literal gate 694 / 539 before any patch

sh port/gx9/apply_patches.sh build/gx9/tree_integ/.rewrite_base
#   applied  20-memmode-semantics.patch
#   applied  30-fwid-gx9.patch
#   applied  31-unhook-gx9.patch
#   applied  pstyle_romdesc_gx9.patch
# apply_patches: 4 applied
```

补丁后 `src/fwid.h`、`src/unhook.h`、`src/unhook_tab.inc`、`src/i18n.c` 与 `build/gx9/tree_integ/src/` 下同名文件
**逐字节相同**（`diff -q` 无输出）。随后删除 `.rewrite_base`（7 MB 临时树），只保留日志。

`build/gx9/tree_integ` 本身也是用同一流程做的：从 `build/gx9/tree` 复制 → 反向撤掉 20/pstyle → `apply_patches.sh`
四个补丁 → 编译。这证明补丁吃的是"重写后的树"，不是"已经打过补丁的树"。

### 4.2 编译

```bash
cd nova-gx9 && . tools/env.sh
export FW=12 OPT=-O2
cd build/gx9/tree_integ && ./build.sh 0x00a13000
```

| 项 | 基线（`build/gx9-rewrite-build.log`） | 补丁后 |
|---|---|---|
| `error:` | 0 | **0** |
| warning | 14（含 4 条 `unhook.h:33 tautological-overlap-compare`） | **10**（全是上游既有 unused-variable，tautological 已消失） |
| release `NOVA.BIN` | 602,444 B | **602,324 B**（−120 B） |
| release payload | 603,756 B | **603,724 B**（−32 B） |
| release `_end` | `0x00B07DAC` | **`0x00B07BAC`** |
| test `NOVA.BIN` | 607,564 B | **607,444 B**（−120 B） |
| test payload | 608,876 B | **608,844 B**（−32 B） |
| test `_end` | `0x00B099AC` | **`0x00B097AC`** |

`out/test/*` 也在：test `NOVA.BIN` 607,444 B、payload 608,844 B、`_end 0x00B097AC`，全部低于 `slot_end 0x00B33000`
（`port/gx9/nova_gx9.ld` 的 ASSERT）。体积略降：GX9 回滚表 16 条（绝对 u32）比 GX80 68 条（3 字节/条 + 3 张表）小，
journal 从 927 条缩到 244 条又省掉旧 journal replay，新增的区间宏/两条消费者分支只抵消了一部分。

### 4.3 字面量门禁

```bash
python port/gx9/check_literals.py --tree build/gx9/tree_integ
# check_literals: 649 raw v1.2 literal(s) at 533 distinct address(es) remain
# check_literals: REFUSED   (exit 1)
```

| 树 | 处数 | 地址数 |
|---|---|---|
| `build/gx9/tree`（20+pstyle，补丁前） | 653 | 530 |
| `build/gx9/tree_integ`（+30+31） | **649** | **533** |
| 现场重写树（无任何补丁） | 694 | 539 |

净变化可逐条解释：

- **删掉 8 处**：GX80 68 站点表里的 `0x01d22594`（该"原字节"恰好也是 v1.2 地址；`native.c:140` 还有 1 处，保留）。
- **加入 4 处**：`src/unhook.h` 的 `#else`（GX80 分支）里的 `0x00920000` ×2、`0x00031ccc`、`0x00031d60`。
  这 4 行在 GX9 构建里被 `#ifdef UNHOOK_GX9_TAB` 预处理掉，不进入二进制；门禁是文本扫描，看不见 `#else`。
- 其余 41 处差异来自 20 / pstyle 两个既有补丁（主要是 `pstyle_romdesc_gx9.patch` 重写了 tone 描述符表），不属于这两个新补丁。

门禁整体仍 **REFUSED** 是预期的：树本身是 `NOT_FOR_DEVICE`（1141 个未解析 v1.2 字面量在别处），
本任务没有、也不应该把 649 处清掉。`build-tree.sh --tree` 会以 exit 4 拒绝发设备包，符合 fail-closed 约定。

## 5. `fwid_detect()` 在 GX9 上返回 15 的静态证明

### 5.1 host 测试（跑真实头文件，不是抄一遍逻辑）

`build/gx9/tree_integ/fwid_host_test.c` 在 include 前定义 `FWID_READ_WORD(a) -> fw_word(a)`，用内存模型提供 4 个字的读取；
其余（数组、`#if NOVA_FW` 选择、`fwid_detect` 循环、返回 15/0）全部是**补丁后的 `src/fwid.h` 本体**。

```bash
C=tools/llvm/bin/clang
$C -DNOVA_FW=12 -I. -fuse-ld=lld.exe fwid_host_test.c -o fwid_host_test_gx9.exe   # 模拟 build.sh 的 -DNOVA_FW=12
$C -DFWID_MODEL=12 -DNOVA_FW=12 ... -o fwid_host_test_v12.exe
$C -DFWID_MODEL=13 -DNOVA_FW=13 ... -o fwid_host_test_v13.exe
```

```
compiled: NOVA_FW=15 FWID_MODEL=15 (build.sh normally passes -DNOVA_FW=12)
vector: GX9 V1.5, 4 sites
  site 0 addr 0x03f60030 word 0xfad2f0b4
  site 1 addr 0x0402842a word 0xfe67f0be
  site 2 addr 0x041431b8 word 0xfd90f6dd
  site 3 addr 0x0425dde0 word 0xfa7bf7e5
  PASS pristine -> 15
  PASS word 0 flipped -> 0
  PASS word 1 flipped -> 0
  PASS word 2 flipped -> 0
  PASS word 3 flipped -> 0
RESULT: PASS: fwid_detect() on this model returned 15
```

`-DFWID_MODEL=12` / `=13` 的两个二进制也 PASS（分别返回 12 / 13，任一字翻转 → 0），证明 GX80 分支没有被合并改坏。
日志：`build/gx9/tree_integ/fwid_host_test_gx9.log`、`..._v12.log`、`..._v13.log`。

### 5.2 预处理证明：真实 `fw.c` 里 `NOVA_FW` 就是 15

用 build.sh 的同一组宏（含 `-DNOVA_FW=12`）预处理 `src/fw.c`：

```
1341:    if (fw != 15) return cnt;
1899:    int fw = fwid_detect();
1904:    int uh = fw == 15 ? uh_run(fw) : 0;
1917:    if (fw != 15) { nova_boot.stage = NB_WRONGFW; ... ck.task = nova_inert_task; }
1919:    if (fw == 15 && id > 0 && id <= 219) { ... 建 journal ... }
```

也就是说 `fwid_detect()` 返回 15 时 `fw == NOVA_FW` 成立：GX9 上会真正安装，而不是永远走 `nova_inert_task`。
（`uh_run()` 里也有一条 `if (fw != 15) return cnt;`，在 1341 行。）

### 5.3 二进制反汇编证明（`out/nova.elf`，release）

`build/gx9/tree_integ/tree_integ_nova_entry.txt`：

```
a130ae: movs r0, #0x30
a130b0: movt r2, #0x402        ; r2 = 0x0402842a
a130b4: movt r0, #0x3f6        ; r0 = 0x03f60030
a130b8: movt r7, #0x414        ; r7 = 0x041431b8
a130bc: ldrh r1, [r0]
a130c0: ldrh r0, [r0, #0x2]    ; 半字拼 32 位
...
a130d6: movw r3, #0xf0be
a130da: movt r3, #0xfe67       ; 0xfe67f0be
a130de: eors r2, r3
a130e4: movw r6, #0xf6dd
a130e8: movt r6, #0xfd90       ; 0xfd90f6dd
a130f2: movt r1, #0xfad2       ; 0xfad2f0b4
a130f6: movt r6, #0x425        ; r6 = 0x0425dde0
a13108: movt r5, #0xfa7b       ; 0xfa7bf7e5
a1310e: orrs r7, r6
a13112: orrs r2, r7
a13114: orrs r0, r2
a13116: it eq
a13118: moveq.w r6, #0xf00     ; fw=15 -> (15 << 8)，写 nova_boot.flags
a1311c: clz r5, r0
a13120: bne 0xa13128
a13122: bl 0xa276ea <uh_run>   ; 只有指纹全等才回滚旧 hook
```

4 个站点地址与 4 个指纹字全部出现在 `nova_entry` 里，顺序与 `FWID_GX9_ADDR`/`FWID_GX9` 一致；`moveq.w r6,#0xf00`
正是 `fw << 8`（15<<8=0xF00，`nova_boot.flags` 的 firmware 字段）。这一步不依赖 host 模型，是最终二进制里的证据。

### 5.4 源级测试

`port/gx9/test_fwid.py` → `RESULT: PASS`：GX9 V1.5 明文 4/4 命中，任一字翻 1 bit → 0，GX80 V1.3 判不成 GX9，
三种 10 万次随机抽样 0 误判。日志：`build/gx9/tree_integ/test_fwid.log`。

## 6. 回滚表的静态/源级验证

- `port/gx9/test_unhook.py` → `RESULT: PASS`：16/16 `UNHOOK_GX9_O` 能从 GX9 明文重读出来，地址/下标唯一，
  每条 GX80/GX9 首指令宽度一致（4 字节窗口契约）。日志：`build/gx9/tree_integ/test_unhook.log`。
- 二进制 `uh_run`（`tree_integ_uh_run.txt`）里可见：
  - 表指针 `UNHOOK_GX9_ADDR = 0xA9BCFC`、`UNHOOK_GX9_O = 0xA9BD3C`（`llvm-nm`）；
  - 循环上界 `cmp r6, #0x10`（16 条）；
  - 逐条 `ldrh/ldrh` 拼字、与 `UNHOOK_GX9_O` 比较、不等则 `uh_write`；
  - 冷启动守卫被编译器按表下标折成 `cmp r6,#9`（0-8 是 program、9-15 是 postboot），postboot 分支里出现
    `subhs.w r7, r5, #0x9f0000` 与 `movw/movt r4 = 0x143000`——正是 `UH_NOVA_LO` / `UH_NOVA_SPAN`。
- 两套消费者都能编译：GX9 构建走 `#ifdef` 分支；另用上游 `repo/developer/src/unhook_tab.inc` + `-DFWID_MODEL=12`
  在临时目录编译了一个 GX80 消费者 TU（ARM object，exit 0），证明 `#else` 分支没有被写坏。
- `src/fwdisp.c`（卡分发器）用补丁后的 `fwid.h` 也能编译（`clang -Oz -c`，exit 0），行为仍是 `fw=15 -> -199`，
  见 §8.1。

## 7. `fwid_detect()` 在 GX9 上的判定链（接线后）

```
fw.c: nova_entry
  int fw = fwid_detect();                 // 读 0x03f60030/0x0402842a/0x041431b8/0x0425dde0
                                          // 4 个半字对都在，返回 15；任一不符返回 0
  int uh = fw == 15 ? uh_run(fw) : 0;     // 15 == NOVA_FW（补丁 30 固定）
  if (fw != 15) { NB_WRONGFW; nova_inert_task; }   // 不是 GX9 V1.5：惰性，不 hook/不 patch/不读文件
  if (fw == 15 && id > 0) { 建 journal（NJ_AT=0xB1D800）; nj_on = 1; }
```

`uh_run(15)`：先 replay `0xB1D800` 的 journal（若存在），再走 GX9 的 16 站点表。program 站点（0x3F6..）不经过冷启动守卫；
postboot1 站点（0xCBD.. / 0xC59.. 等）只在当前字明显是 NOVA 的 hook 时才回写，避免冷启动时 postboot 尚未加载而误写。

## 8. 残余风险 / 尚未接进树的部分

> 以下不是本补丁的验收项，但会影响"设备可不可用"，按严重度排列。

### 8.1 卡分发器（`fwdisp.c`）不认 15，且 stub 地址是 GX80 的

`fwdisp_entry` 仍是 `if (fw != 12 && fw != 13) return -199;`，且只准备 `FWID_FS_V12/V13`；`STUB_AT` 仍是
`0x0090FF00`（GX9 memplan 的 stub 是 `0x00B1EF00`）。GX9 的 `fs_open/fs_read/fs_close`（`out/equivalents.json` 候选
`0x4209a2c / 0x4209bea / 0x4209bdc`）没有复核，故未写进 `fwid.h`。**GX9 的 SD 卡分发路径目前不可用**；
走 PC 直载 `NOVA.BIN` 的入口（`fw.c`）不受影响，本报告的编译/静态验证针对的也是这条入口。

### 8.2 TCB 常量仍是 GX80 的

`fw.c task_alive()` 用 `0x01D004B4 + (id-1)*0x144`，`unhook.h uh_journal_alive()` 用 `0x01C00000..0x02000000`
判断"journal 的 NOVA 任务还活着"。GX9 的任务表基址没有映射证据；如果不对，"卡插拔时旧 NOVA 还在跑"的保护会失效。
本轮没有改（没有证据不乱填）。

### 8.3 门禁里新增的 4 处字面量

`0x00920000`×2、`0x00031ccc`、`0x00031d60` 都在 `#else`（GX80 几何）里，GX9 构建不编译。保留它们是为了让同一份
`unhook.h` 仍能编 GX80；如果以后决定 GX9 树不再保留 GX80 分支，删掉 `#else` 块可再降 4 处。

### 8.4 52 个未回滚站点

GX9 表只有 16 条；其余 52 条按规则拒绝（映射/形态不足），逐条原因在 `out/unhook_refused.tsv`，没有猜地址。
热重启后这 52 个站点如果被旧 NOVA 改过，不会被静态表恢复——但 GX9 的 NOVA 目前也只会有这 16 个可回滚站点。

## 9. 复跑

```bash
cd nova-gx9

# 1) 现场重写 + 全部补丁（验证补丁对"重写后的树"干净）
PYTHONIOENCODING=utf-8 python port/gx9/rewrite_gx9.py --allow-partial \
  --out-tree build/gx9/tree_integ/.rewrite_base \
  --report build/gx9/tree_integ/rewrite_check.tsv \
  --summary build/gx9/tree_integ/rewrite_check.json
sh port/gx9/apply_patches.sh build/gx9/tree_integ/.rewrite_base

# 2) 编译
. tools/env.sh && export FW=12 OPT=-O2
cd build/gx9/tree_integ && ./build.sh 0x00a13000
grep -c 'error:' tree_integ_build.log          # -> 0

# 3) 门禁（预期 REFUSED）
cd ../.. && python port/gx9/check_literals.py --tree build/gx9/tree_integ

# 4) fwid host 测试
cd build/gx9/tree_integ
../../../tools/llvm/bin/clang -DNOVA_FW=12 -I. -fuse-ld=lld.exe fwid_host_test.c -o fwid_host_test_gx9.exe
./fwid_host_test_gx9.exe

# 5) 源级测试
cd ../../..
python port/gx9/test_fwid.py && python port/gx9/test_unhook.py
```

## 10. 证据文件

`build/gx9/tree_integ/` 下保留（临时 `.rewrite_base/` 已删）：

| 文件 | 内容 |
|---|---|
| `tree_integ_build.log` | release+test 完整编译日志（0 error / 10 warning） |
| `tree_integ_build_keep.log` | 保留 ELF 的 release 构建日志 |
| `tree_integ_literals.log` | 门禁 649/533、REFUSED |
| `rewrite_check.log` / `rewrite_check.json` | 现场重写：1141 unresolved、门禁 694/539 |
| `rewrite_base_literals.log` | 现场重写树打完全部补丁后的门禁（649/533） |
| `tree_integ_nova_entry.txt` | `nova_entry` 反汇编（4 站点/4 指纹字/15<<8/`bl uh_run`） |
| `tree_integ_uh_run.txt` | `uh_run` 反汇编（16 条循环、表指针、GX9 区间） |
| `fwid_host_test.c` + `fwid_host_test_gx9/v12/v13.log` | host 证明（15/12/13 三模型） |
| `test_fwid.log` / `test_unhook.log` | 源级测试 PASS |

`repo/` 与主树 `build/gx9/tree` 未改：`repo` 下 09:20 后 0 个文件（运行中生成的一个
`repo/installer/gx80inst/__pycache__/__init__.cpython-314.pyc` 已删除），主树 09:20 后 0 个文件被改动。
