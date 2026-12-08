# rom_desc 重生成（GX9 V1.5）

> 2026-12-06 · agent `romdesc-regen` · 只读输入 `out/gx9_dec/03_program.bin`（GX9 V1.5 明文，base `0x03E80000`，
> sha256 `72f1c9063ed462c6…`）· 只在 `build/gx9/tree_romdesc/`、`port/gx9/patches/`、`reports/` 写。
> 产物：`port/gx9/patches/pstyle_romdesc_gx9.patch`、`port/gx9/patches/gen_romdesc_gx9.py`、
> `build/gx9/tree_romdesc/`（验证树 + 日志 + TSV）。

## 0. 结论

1. **表结构确认。** GX9 的 `rom_desc` 描述符表在 `0x044cb6b4`，**59 行 × `0x18`**，字段
   `{index, A, B, C, D, ev}`（各 u32）。`index == row` 对 0..58 全部成立；A..D 全是
   `0x044caefe + 0x2a*idx` 的 42 字节音调记录指针（47 条记录，描述符用了其中 46 条，`idx1` 由代码直接取）；
   `ev` 是**不解引用的非指针字**（`{0, 0x550000, 0xab0000, 0x01000000}`，按 10 行一组），语义**未验证**。
   独立佐证有三条：镜像里逐指令孪生函数 `cmp r0,#0x3b` + 表基址字面量 `0x044cb6b4`；`w0 == row`；
   表尾 `0x44cb6b4 + 59*0x18 = 0x044cbc3c` 恰好是家族表基址（镜像里有 6 个 4 字节字等于它）。
2. **补丁。** `pstyle_romdesc_gx9.patch` 把 `src/pstyle.c` 的 `rom_desc[]` 整表换成从 GX9 镜像按
   `(row, field)` 读出的 59 行原词，并把 `PS_DESC_ROWS` 从 `0x2d` 改成 `0x3b`。改动：
   `src/pstyle.c`（数组 + 注释，hunk `@@ -55,53 +55,71 @@`）、`src/pstyle.h`（2 行，hunk `@@ -5,8 +5,8 @@`）。
3. **验证通过。** 补丁在干净副本上 `patch -p1 --dry-run` 通过、应用结果与生成器逐字节相同；
   `src/pstyle.c` 单编 **0 error / 0 warning**；`build.sh 0x00a13000` **0 error**（release/test 两档都出）。
   生成的 1416 B 表在 `NOVA.BIN` 里与 GX9 镜像逐字节相同（符号 `rom_desc 0x00aa30c8`）。
4. **data 字面量：11 → 1。** 7 条 `tone_multi_slot` + 3 条 `tone_zero_slot` 共 **10 条**被整表重生成消掉
   （`check_literals` 745 处/577 地址 → **702 处/567 地址**）；只剩 `0x61fc3a`（`STYLE_LIST_ORIG`，在
   `native.c`，不在本表）**无法用这个方法解决**。data 桶的 REFUSE 从 29 条降到 19 条。
5. **顺带修正了字面量门禁看不见的 100 个错词。** 补丁前 `rom_desc` 前 45 行的 225 个 A..D/ev 字里有
   **143 个是错的**：43 个还是 GX80 字面量（门禁只看得到这 43 个）、54 个是 GX9 有值而这里写 0、
   **34 个是"GX9 地址但记录号错"（全部等于 v1.3 地址 + 0x3f31816 = v1.2 地址 + 0x3f31916，即位置 delta 法的产物）**、12 个 ev 错。
   补丁后这 225 个全部等于 GX9 原词。

## 1. 表在哪、结构怎么确认

### 1.1 定位

| 项 | GX80 V1.2（NOVA 源码） | GX80 V1.3（对照镜像） | GX9 V1.5 |
|---|---|---|---|
| 描述符表 | `0x00599e1c` | `0x00599f1c`（+0x100） | **`0x044cb6b4`** |
| 行数 × 行宽 | 45 × `0x18` | 45 × `0x18` | **59 × `0x18`** |
| 表尾 | `0x0059a254` | `0x0059a354` | `0x044cbc3c` |
| 音调记录 | `0x005995e8`（50 × `0x2a`） | `0x005996e8`（50 × `0x2a`） | `0x044caefe`（**47** × `0x2a`） |

GX9 侧是用 `w0 == row` 的形状指纹扫出来的：文件偏移 `0x64b6b4`（= `0x44cb6b4 - 0x3E80000`），
0..58 行的第 0 个字依次等于 0,1,2,…,58，没有第二个起点满足这个形状。

### 1.2 三条独立佐证

**(a) 逐指令孪生**（GX9 `0x04003b50` vs GX80 V1.3 `0x000e0d46`，capstone 反汇编，逐条对应）：

```
GX80 v1.3 0x000e0d46            GX9 v1.5 0x04003b50
push {r4,r5,r6,lr}              push {r4,r5,r6,lr}
cmp  r0, #0x2d                  cmp  r0, #0x3b          <- 行数上界 45 -> 59
mov  r4, r1                     mov  r4, r1
bhs  0xe0d5c                    bhs  0x4003b66
ldr  r2, [pc,#0x1e0] = 0x599f1c ldr  r2, [pc,#0x1f0] = 0x44cb6b4   <- 表基址
add.w r1, r0, r0, lsl #1        add.w r1, r0, r0, lsl #1
ldr.w r3, [r2, r1, lsl #3]      ldr.w r3, [r2, r1, lsl #3]          (0x18*row)
cmp  r3, r0 ; beq ...           cmp  r3, r0 ; beq ...
ldr  r5, [pc,#0x1d0] = 0x599f1c ldr  r5, [pc,#0x1e4] = 0x44cb6b4   (回退到 row 0)
... memcpy(0x18) 后用 B?B:A、C?C:A、D?D:(C?C:(B?B:A)) 填 out[0..3] —— 两侧同构
```

GX9 表基址字面量落在 `0x04003d4c`（`ldr [pc,#0x1f0]`），GX80 的落在 `0x000e0f30`；两条 `ldr` 都指向本表。
第二个孪生（记录取用器，GX9 `0x04003ab2`）也把记录指针字面量换成了 GX9 的 `0x044caf28`（`idx1`）/
`0x044caf52`（`idx2`），与 GX80 的 `0x00599712` / `0x0059973c` 一一对应。

**(b) 表尾对齐**：`59 × 0x18 = 0x588`，`0x44cb6b4 + 0x588 = 0x44cbc3c`。GX9 镜像里有 **6 个** 4 字节字
等于 `0x44cbc3c`（GX80 V1.3 里同样有 6 个字等于它的家族表基址 `0x59a354`）；GX80 的家族表也正好从
`0x59a354`（= 45 × 0x18 之后）开始。两个机型同一布局规则，且 6 对 6。

**(c) index 自证**：59 行的第 0 个字全等于行号，无例外。

**没有真机 RAM 副本可对照**：`out/ram_reads/` 的 37 个 1 KiB 块覆盖 `0x0004xxxx`/`0x03c5b000`/
`0x03ea…`/`0x05eb…`/`0x06…`，都不含 `0x44cb6b4`（该表在 program 镜像的 DRAM 区）。因此表值来源只有
明文镜像一处，靠上面三条自证；这一点如实记录。

### 1.3 每字段含义（对照 `pstyle.c` 的用法）

| 偏移 | 字段 | 含义 | 证据 / 状态 |
|---|---|---|---|
| `+0x00` | `index` | 行号自证；不等于 row 时固件/`pstyle_row_ptrs` 回退到 row 0 | `pstyle.c:52` 的 `p_peek32(PS_DESC_TABLE+0x18*row) != row`；孪生里 `cmp r3,r0` + 两个同值基址字面量。**已验证** |
| `+0x04` | `A` | 指向 42 B 音调记录的指针，行的主曲线；59 行全非 0 | `pstyle_row_ptrs`/`pstyle_restore_row` 的 `k=1`；GX9 全部落在 `[0x44caefe, 0x44cb6b4)` 且 `0x2a` 对齐。**已验证** |
| `+0x08` | `B` | 可选覆盖指针；`0` = 用 A | 孪生/`pstyle_row_ptrs` 的 `B?B:A`。GX9 有 40 行非 0。**已验证（指针）** |
| `+0x0c` | `C` | 可选覆盖指针；`0` = 用 A | `C?C:A`。GX9 有 30 行非 0。**已验证（指针）** |
| `+0x10` | `D` | 可选覆盖指针；`0` = C?C:(B?B:A) | `D?D:(C?C:(B?B:A))`。GX9 有 30 行非 0。**已验证（指针）** |
| `+0x14` | `ev` | **不是指针**；`pstyle.c` 只做相等比较，从不解引用 | 值只有 `0`（29 行）/`0x550000`（10 行）/`0xab0000`（10 行）/`0x01000000`（10 行），按 10 行一组。**内部语义未验证**（NOVA 源码也只叫它 ev-word） |

记录本身：`0x044caefe + 0x2a*idx`，`idx 0..46`。描述符用到 `0` 和 `2..46`（**46 条**）；`idx1`
（`0x044caf28`）没有被任何描述符槽引用，但 GX9 的取记录代码直接引用它。`idx0` 是"平坦"标准记录。

### 1.4 行含义

* **行 0..44**：与 GX80 的 45 行一一对应（同一孪生函数、同一 `0x18` 拷贝/填充逻辑）。
  `pstyle_row_for()` 给出的行→(样式, ISO 变体) 标签见附录；**注意这是 GX80 的映射函数（`0xe0b90` 的模型），
  GX9 的样式→行函数没有在本轮配对，所以 GX9 上"哪一行给哪个样式用"标为未验证。**
* **行 45..58（GX9 新增 14 行）**：45..54 共 10 行都是 `A=idx0`、B/C/D=0；55..58 共 4 行是
  `A=B=D=idx13`、`C=idx20/27/34`（0 与三个 ISO 变体），形状像"一个有 4 个 ISO 变体的新样式"。
  **对应哪个 GX9 样式：未验证**（需要 GX9 侧样式→行函数的孪生）。
* `PS_DESC_ROWS` 只影响 `pstyle.c` 内部的 `cbuf[PS_DESC_ROWS][2][44]`、`cflip[]` 和 4 个循环上界；
  没有任何别的文件引用它（`grep` 确认）。

## 2. 为什么"位置 delta"不行（实测）

把 GX80 V1.2 的 45 行与 GX9 的 45 行按 **(row, field)** 比 **记录序号**（不是地址）：

* 180 个 A..D 槽位里 **138 个记录号不同（76.7%）**；**没有一行** A..D 记录号全同；A 字段 45/45 全不同。
* 例：`r9/C` GX80 = 记录 9，GX9 = 记录 14；`r8/A` GX80 = 记录 39，GX9 = 记录 35；`r24/A` GX80 = 2，GX9 = 39。
* `ev` 也有 12 行不同：r27/28/29、r36..41 由 0 变出 `0x550000/0xab0000/0x01000000`，r32/33/34 反过来清零。

**这也解释了补丁前树里的 34 个错词**：它们全部等于 `v1.3 地址 + 0x3f31816`（音调表 delta），即
"记录 k → 记录 k" 的位置映射。位置 delta 在 34 个槽位上给出的是**别的记录**，而这些值已经是 GX9 地址，
`check_literals` 抓不到——只有按 (row, field) 对齐 GX9 表才能发现。

## 3. 补丁

### 3.1 改了什么

`port/gx9/patches/pstyle_romdesc_gx9.patch`（目标：`build/gx9/tree` 的副本，`patch -p1`）：

* `src/pstyle.c` hunk `@@ -55,53 +55,71 @@`
  * 删掉 `/* generated by tmp/dayPSTYLE/genrom.py from decrypted_v12/program (v1.2) */`；
  * `static const u32 rom_desc[0x2d * 6]` → `[0x3b * 6]`，45 行 GX80 值 → **59 行 GX9 原词**（1416 B）；
  * 新注释写明来源（镜像、base、sha256 前缀）、字段顺序、`0x44caefe + 0x2a*idx` 记录公式和
    "不要手改 / 不要用 value 级替换"。
* `src/pstyle.h` hunk `@@ -5,8 +5,8 @@`
  * `#define PS_DESC_ROWS    0x2d` → **`0x3b`**；
  * `PS_DESC_TABLE` 的行数注释 `0x2d rows` → `GX9 V1.5: 0x3b rows`（地址 `0x44cb6b4` 本来就已经是 GX9 值，
    由既有 rewrite 写入；本补丁不改地址）。

数组在补丁后的 `src/pstyle.c` 第 63..123 行（`static const u32 rom_desc[0x3b * 6] = {` … `};`）。

**不改**：`PS_FAMILY_TABLE`、`rom_fam[]`、`pstyle_row_for()`、`PS_FAMILIES`、`PS_FAMILY_SIZE`（见 §6）。

### 3.2 生成器（可复跑、fail-closed）

`port/gx9/patches/gen_romdesc_gx9.py`：

```bash
python port/gx9/patches/gen_romdesc_gx9.py                 # 打印 59 行的人读报告 + C 数组
python port/gx9/patches/gen_romdesc_gx9.py --apply TREE    # 就地改写 TREE/src/pstyle.{c,h}
python port/gx9/patches/gen_romdesc_gx9.py --check TREE    # 逐字节校验 TREE 是否等于 GX9 原词
```

它读 `out/gx9_dec/03_program.bin`，先做三条硬校验（任何一条不满足就 `exit 2`，不写文件）：

1. `index == row` 对全部 59 行；
2. 每个非 0 的 A..D 都落在 `[0x44caefe, 0x44cb6b4)` 且 `0x2a` 对齐；
3. 表不越出镜像。

`--apply` 幂等（第二次跑输出 `already current`）；写文件固定 LF（Windows 上 `Path.write_text` 会写 CRLF，
已在生成器里规避）。

### 3.3 复现

```bash
cd nova-gx9
rm -rf build/gx9/tree_romdesc && cp -r build/gx9/tree build/gx9/tree_romdesc
cd build/gx9/tree_romdesc && patch -p1 < ../../../port/gx9/patches/pstyle_romdesc_gx9.patch
. ../../../tools/env.sh
sh build.sh 0x00a13000
```

## 4. 验证输出

### 4.1 补丁可应用且等于生成器输出

```
checking file src/pstyle.c
checking file src/pstyle.h
PATCH == GENERATOR OUTPUT        (cmp 两侧 pstyle.c / pstyle.h 全等)
```

`gen_romdesc_gx9.py --check build/gx9/tree_romdesc` → `OK (GX9 words)`。

### 4.2 受影响文件编译

```
clang ... -DNOVA_FW=12 -c src/pstyle.c -o /tmp/pstyle_romdesc.o
rc=0  errors=0  warnings=0
text 7490   bss 5252        (补丁前: text 7154, bss 4006)
```

`text +336 B` = 14 行 × 24 B；`bss +1246 B` = 14 行 × (2×44+1)（`cbuf`/`cflip` 变大）。

### 4.3 全量 `build.sh 0x00a13000`

| | 补丁前（干净 tree 副本） | 补丁后（tree_romdesc） | 差 |
|---|---|---|---|
| release `NOVA.BIN` | 601,708 B | 602,044 B | +336 |
| release `_end` | `0x00b075ac` | `0x00b07bac` | +0x600 |
| release payload | 603,020 B / `0x00b07bac` | 603,356 B / `0x00b07fac` | +336 |
| test `NOVA.BIN` | 606,828 B | 607,164 B | +336 |
| test `_end` | `0x00b091ac` | `0x00b097ac` | +0x600 |
| **error** | **0** | **0** | — |
| warning | 14 | 14 | 0 |

链接断言全过（`_end <= 0x00B33000`、`< 0x00C40000`、FAR 不撞 `0xA13000`）。

### 4.4 编译产物里的表 == GX9 镜像

`rom_desc` 符号 = `0x00aa30c8`；`NOVA.BIN` 文件偏移 `0x900c8`（release）、`0x91480`（test）处的
1416 B 与 `03_program.bin[0x64b6b4 .. +0x588]` **逐字节相同**。

### 4.5 残留字面量门禁（`port/gx9/check_literals.py`）

```
before: 745 raw v1.2 literal(s) at 577 distinct address(es) remain
after : 702 raw v1.2 literal(s) at 567 distinct address(es) remain
```

10 个地址在补丁后 **0 次出现**（`0x59963c/666/690/6ba/6e4/c4e/c78/ca2/ccc/cf6`），恰好 43 处。

### 4.6 不能在这里验证的

* 没有 GX9 真机，也没跑 emulator（`emu.py` 是 GX80 镜像 + GX80 RAM dump）；"上机后描述符恢复后画面/曲线
  是否与 GX9 出厂一致"属于装机验证，本轮只到"表词与镜像逐字节一致 + 代码路径一致"。
* GX9 的样式→行映射函数（`pstyle_row_for` 的 GX9 孪生）未配对，行 45..58 的样式归属未验证（§1.4）。

## 5. 还剩哪些 data 字面量（11 → 1）

### 5.1 被补丁消掉的 10 条

7 条"同一字面量占多个 slot、GX9 逐 slot 读值不同"（全部是 A 字段）+ 3 条"GX9 该 slot 为 0"（C 字段）：

| GX80 V1.2 字面量 | 槽位（补丁前读 GX9 的 (row, field) 值） | 结果 |
|---|---|---|
| `0x59963c` | r1.A=0x44caf52, r6.A=0x44caefe, r7.A=0x44caefe, r9.A=0x44caf52, r14.A=0x44caf52, r19.A=0x44caf52, r24.A=0x44cb564, r36.A=0x44cb0f6, r37.A=0x44cb0f6, r38.A=0x44cb0f6, r39.A=0x44cb564 | 11 个值不同 → 只有整表重生成能还原 |
| `0x599666` | r2/r10/r15/r20.A=0x44cafa6, r25.A=0x44cb60c | 5 个值，2 种 |
| `0x599690` | r3/r11/r16/r21.A=0x44caffa, r26.A=0x44caefe | 5 个值，2 种 |
| `0x5996ba` | r4/r12/r17/r22.A=0x44cb04e, r27.A=0x44cb4bc | 5 个值，2 种 |
| `0x5996e4` | r5/r13/r18/r23.A=0x44cb0a2, r28.A=0x44cb4bc | 5 个值，2 种 |
| `0x599c4e` | r8.A=0x44cb4bc, r32/r33/r34.A=0x44caefe, r35.A=0x44cb0f6 | 5 个值，3 种 |
| `0x599cf6` | r41.A=0x44cb564, r42/r43/r44.A=0x44cb60c | 4 个值，2 种 |
| `0x599c78` / `0x599ca2` / `0x599ccc` | r32.C / r33.C / r34.C = **0** | 端口必须显式写 0 |

（这些都是 V1.2 地址；V1.3 对应 +0x100，树里保留的就是 V1.2 值。）

### 5.2 剩下的 1 条：`0x61fc3a`（`STYLE_LIST_ORIG`，`native.c:138`）

* 角色：u16 表 `{0,1,…,7,0xffff}`，NOVA 用它临时顶替 40 条 `0x148` 记录里的样式列表指针（`native.c:167/168/214/215`），
  并逐项校验（`native.c:172`）。
* GX9 里这个角色**不存在**：40 条 `0x148` 记录中原本存该指针的字段**全部为 0**；全程序扫描没有
  `{0..7,0xffff}` 的 u16 序列（`0x436fe1a`/`0x4554e54`/`0x455c2dc` 等递增表既没有记录引用，终止符也不对）。
* **为什么本方法解决不了**：整表重生成只对"GX9 自己还有这张表、只是按行重指"的情况有效。这里 GX9 根本没有
  等价的表对象，任何"取个像的地址"都是编造。
* **要解决需要**：先搞清 GX9 的 `0x148` 记录用什么表达样式允许集（是空指针=全允许，还是另有字段），
  然后**在 NOVA 里重新造这张表**（把表放进 NOVA 自己的 .data/FAR，而不是指向固件），这属于改语义，不是改地址。
  这一条在补丁后仍在门禁里（`native.c:138`），是**唯一剩下的 rom_desc 相关 data REFUSE**。

### 5.3 计数口径

| 口径 | 补丁前 | 补丁后 |
|---|---|---|
| `rom_desc` 相关 data REFUSE（7 multi + 3 zero + 1 style） | 11 | **1**（`0x61fc3a`） |
| data 桶 REFUSE 总数（code-resume §3.3 口径：上 11 条 + 3 per-LVM + 15 no_counterpart） | 29 | **19** |
| `check_literals` 原始字面量 | 745 处 / 577 地址 | **702 处 / 567 地址** |
| `rom_desc` 前 45 行 A..D/ev 错词 | **143 / 225** | **0 / 225** |
| 其中：GX80 字面量 / 该有值却写 0 / GX9 地址但记录错 / ev 错 | 43 / 54 / 34 / 12 | 0 |

## 6. 本方法没覆盖、也不该硬套的（未解决）

1. **`rom_fam[9 * 0x13e]` 仍是 GX80 曲线。** `pstyle_restore_all_families()` 在启动时（`feat.c:135`）会把它写进
   `PS_FAMILY_TABLE`，而树里 `PS_FAMILY_TABLE` 已被 rewrite 成 `0x44cbc3c`（= 59 行描述符表尾）。
   GX9 在该地址确有家族记录（内容与 GX80 的 9×0x13e 有 2020/2862 B 相同，70.6%），**但第 9 条记录之后
   仍是同形记录**，说明 GX9 的家族条数很可能不是 9 —— `PS_FAMILIES`/`PS_FAMILY_SIZE` 的边界**未验证**。
   因此本轮**没有**重生成 `rom_fam`，也不建议在没有边界证据前硬写：这是"往 GX9 的表里写 GX80 曲线"的
   正确性隐患，需要单独一轮做家族表边界/条数分析。
2. **GX9 的样式→行映射未验证。** 补丁让 `pstyle_restore_row()` 在 GX9 上恢复的是 GX9 自己的词，但
   `pstyle_row_for()` 仍是 GX80 的 `0xe0b90` 模型；GX9 行 45..58 不会被它命中。若 GX9 把某些样式挪到
   新行，需要配 `0xe0b90` 的 GX9 孪生再改映射（不属本补丁）。
3. **3 条 per-LVM（`0x6b5d50/6b5e60/6b60e0`）+ 15 条 4K 时序/readout 表**：与 `rom_desc` 无关，仍是
   data REFUSE（19 条里的另外 18 条）。
4. **`0x61fc3a`**：见 §5.2。

## 7. 产物清单

| 路径 | 内容 |
|---|---|
| `port/gx9/patches/pstyle_romdesc_gx9.patch` | 表重生成补丁（`src/pstyle.c`、`src/pstyle.h`） |
| `port/gx9/patches/gen_romdesc_gx9.py` | 生成器/校验器（`--apply` / `--check`，fail-closed） |
| `build/gx9/tree_romdesc/` | 干净副本 + 补丁 + 构建产物（`out/NOVA.BIN` 等） |
| `build/gx9/tree_romdesc/build_romdesc.log` | 补丁后全量构建日志（0 error） |
| `build/gx9/tree_romdesc/build_baseline.log` | 补丁前基线构建日志（0 error，用于尺寸对比） |
| `build/gx9/tree_romdesc/gx9_rom_desc.tsv` | 59 行 × 字段（地址 + 记录号 + ev + GX80 行标签） |
| `build/gx9/tree_romdesc/romdesc_report.txt` | 生成器人读报告 |

## 附录：GX9 描述符表 59 行

| row | index | A(rec) | B(rec) | C(rec) | D(rec) | ev | GX80 style/ISO |
|---:|---:|---:|---:|---:|---:|---|---|
| 0 | 0x0 | 0 | — | — | — | 0 |  |
| 1 | 0x1 | 2 | 3 | — | — | 0 | Std/k0;Mono/k0;Custom/k0 |
| 2 | 0x2 | 4 | 5 | — | — | 0 | Vivid/k0 |
| 3 | 0x3 | 6 | 7 | — | — | 0 | Natural/k0 |
| 4 | 0x4 | 8 | 9 | — | — | 0 | Scenery/k0 |
| 5 | 0x5 | 10 | 11 | — | — | 0 | Portrait/k0 |
| 6 | 0x6 | 0 | — | — | — | 0 |  |
| 7 | 0x7 | 0 | — | — | — | 0 |  |
| 8 | 0x8 | 35 | 35 | — | — | 0 |  |
| 9 | 0x9 | 2 | 3 | 14 | 3 | 0x00550000 | Std/k1;Mono/k1;Custom/k1 |
| 10 | 0xa | 4 | 5 | 15 | 5 | 0x00550000 | Vivid/k1 |
| 11 | 0xb | 6 | 7 | 16 | 7 | 0x00550000 | Natural/k1 |
| 12 | 0xc | 8 | 9 | 17 | 9 | 0x00550000 | Scenery/k1 |
| 13 | 0xd | 10 | 11 | 18 | 11 | 0x00550000 | Portrait/k1 |
| 14 | 0xe | 2 | 3 | 21 | 3 | 0x00ab0000 | Std/k2;Mono/k2;Custom/k2 |
| 15 | 0xf | 4 | 5 | 22 | 5 | 0x00ab0000 | Vivid/k2 |
| 16 | 0x10 | 6 | 7 | 23 | 7 | 0x00ab0000 | Natural/k2 |
| 17 | 0x11 | 8 | 9 | 24 | 9 | 0x00ab0000 | Scenery/k2 |
| 18 | 0x12 | 10 | 11 | 25 | 11 | 0x00ab0000 | Portrait/k2 |
| 19 | 0x13 | 2 | 3 | 28 | 3 | 0x01000000 | Std/k3;Mono/k3;Custom/k3 |
| 20 | 0x14 | 4 | 5 | 29 | 5 | 0x01000000 | Vivid/k3 |
| 21 | 0x15 | 6 | 7 | 30 | 7 | 0x01000000 | Natural/k3 |
| 22 | 0x16 | 8 | 9 | 31 | 9 | 0x01000000 | Scenery/k3 |
| 23 | 0x17 | 10 | 11 | 32 | 11 | 0x01000000 | Portrait/k3 |
| 24 | 0x18 | 39 | 39 | — | — | 0 |  |
| 25 | 0x19 | 43 | 43 | — | — | 0 |  |
| 26 | 0x1a | 0 | — | — | — | 0 |  |
| 27 | 0x1b | 35 | 35 | 36 | 35 | 0x00550000 |  |
| 28 | 0x1c | 35 | 35 | 37 | 35 | 0x00ab0000 |  |
| 29 | 0x1d | 35 | 35 | 38 | 35 | 0x01000000 | CineD/k0;CineD/k1;CineD/k2;CineD/k3 |
| 30 | 0x1e | 0 | — | — | — | 0 | CineV/k0;CineV/k1;CineV/k2;CineV/k3 |
| 31 | 0x1f | 0 | — | — | — | 0 | VLogL/k0;VLogL/k1;VLogL/k2;VLogL/k3 |
| 32 | 0x20 | 0 | — | — | — | 0 |  |
| 33 | 0x21 | 0 | — | — | — | 0 |  |
| 34 | 0x22 | 0 | — | — | — | 0 |  |
| 35 | 0x23 | 12 | 12 | — | — | 0 |  |
| 36 | 0x24 | 12 | 12 | 19 | 12 | 0x00550000 |  |
| 37 | 0x25 | 12 | 12 | 26 | 12 | 0x00ab0000 |  |
| 38 | 0x26 | 12 | 12 | 33 | 12 | 0x01000000 |  |
| 39 | 0x27 | 39 | 39 | 40 | 39 | 0x00550000 |  |
| 40 | 0x28 | 39 | 39 | 41 | 39 | 0x00ab0000 |  |
| 41 | 0x29 | 39 | 39 | 42 | 39 | 0x01000000 | L.Mono/k0 |
| 42 | 0x2a | 43 | 43 | 44 | 43 | 0x00550000 | L.Mono/k1 |
| 43 | 0x2b | 43 | 43 | 45 | 43 | 0x00ab0000 | L.Mono/k2 |
| 44 | 0x2c | 43 | 43 | 46 | 43 | 0x01000000 | L.Mono/k3 |
| 45 | 0x2d | 0 | — | — | — | 0 |  |
| 46 | 0x2e | 0 | — | — | — | 0 |  |
| 47 | 0x2f | 0 | — | — | — | 0 |  |
| 48 | 0x30 | 0 | — | — | — | 0 |  |
| 49 | 0x31 | 0 | — | — | — | 0 |  |
| 50 | 0x32 | 0 | — | — | — | 0 |  |
| 51 | 0x33 | 0 | — | — | — | 0 |  |
| 52 | 0x34 | 0 | — | — | — | 0 |  |
| 53 | 0x35 | 0 | — | — | — | 0 |  |
| 54 | 0x36 | 0 | — | — | — | 0 |  |
| 55 | 0x37 | 13 | 13 | — | — | 0 |  |
| 56 | 0x38 | 13 | 13 | 20 | 13 | 0x00550000 |  |
| 57 | 0x39 | 13 | 13 | 27 | 13 | 0x00ab0000 |  |
| 58 | 0x3a | 13 | 13 | 34 | 13 | 0x01000000 |  |

> 记录号 `-` = 该字段为 0（按填充规则回退）。行标签来自 GX80 的 `pstyle_row_for()`，**GX9 的样式→行映射未验证**。
