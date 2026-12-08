# 门禁修复报告：`check_literals.py` 的 17 处误报

> 任务：NOVA-GX9 字面量门禁修复 · 日期：2026-12-05 · 唯一改动的文件：
> `port/gx9/check_literals.py`（新版）、`port/gx9/check_literals_old.py`（旧版备份）、本报告。
> 其余文件全部只读。

---

## 0. 一句话结论

旧门禁在 `build/gx9/tree` 上报 **867 处 / 661 个地址**，其中 **17 处是文本（6 处在 C 字符串、4 处在 C 块注释、7 处在 `.S` 的 `@` 注释）**。
修复后：

| 跑法 | 命中 | 不同地址 | 说明 |
|---|---|---|---|
| 旧版 `check_literals_old.py` | **867** | **661** | 基线 |
| 新版 `--no-thumb`（与旧版同判定口径） | **850** | **656** | 差异 **正好 17 处，0 新增** |
| 新版默认（含 Thumb `addr\|1`） | **861** | **666** | 额外抓回 **11 个旧版漏掉的真地址**（`addr\|1`） |

**17 处误报全部消掉**（逐条核对，见 §5）；修正后**真实剩余量 = 861 处 / 666 个地址**（默认口径），
其中 850 处是普通字面量、11 处是 Thumb 函数指针。门禁仍然 **REFUSED（exit 1）**——这是对的，
这 861 处是还没翻译的真地址，不是门禁噪音。

---

## 1. 基线证据

```sh
cd nova-gx9
python port/gx9/check_literals_old.py --tree build/gx9/tree
# check_literals: scanned 82 files under build\gx9\tree\src
# check_literals: address universe 923 (union map + SDK catalog)
# check_literals: 867 raw v1.2 literal(s) at 661 distinct address(es) remain
# check_literals: REFUSED -- these call sites still target the GX80 image
```

地址宇宙 = union map（917 个 `v12`）+ SDK catalog（43 个 `gx80`）去重后的 **923** 个值，与旧版一致。

`build/gx9/REWRITE_REPORT.tsv` 里 `reason=GATE_ONLY` 恰好 **17 行**（`.c` 10 + `.S` 7），
与下面逐条核对的结果完全对齐。

---

## 2. 误报根因

旧版 `strip_comments()` 只做了一件事：剥 C 的 `//` 与 `/* */`。它有三个漏洞，外加一个不能一刀切的反例。

### 2.1 字符串内容从未被剥（6 处，`src/feat.c`）

旧版进入字符串状态后仍然 `out.append(c)`，把字符串**原样保留**并参与扫描。于是日志文案里的地址被当成调用点：

```c
static const char *const ERR[] = {
    "4K 24p: engine key row 0x1037af4 (key 0x79) not stock: not applied",
    "4K 24p: mode-8 timing record not stock (0x6ba41e..): not applied",
    "4K 24p full width: readout tables not stock (0x280a00 / 0x6b5a28 / LVM 35 / 0x6ba8d0): not applied",
    "4K 24p: timing table end (0x6ba8dc) not stock: not applied",
};
```

这 6 个值（`0x1037af4, 0x6ba41e, 0x280a00, 0x6b5a28, 0x6ba8d0, 0x6ba8dc`）是**字符串内容**，不是地址字面量。

### 2.2 字符字面量 `'"'` 让旧 lexer 失步（4 处，`src/g9_rating.c`）

这一条是"10 处 C 字符串"里另外 4 处的真相。旧版只认 `"`，不认 `'...'` 字符字面量。
`g9_rating.c:149` 有：

```c
if (d + 3 <= len && (seg[d] == '"' || seg[d] == '\'') && ...)
```

旧 lexer 看到 `'"'` 里的 `"` 就进入字符串状态，而这一行**没有第二个 `"` 能把它关掉**——于是从第 149 行起
整个文件的注释都不再被剥离（状态机一路漂到文件尾）。`g9_rating.c:359-362` 的块注释因此被当成代码：

```c
/* Last shot (pb2 .data, v1.2): u16 file @0x03e213e0, u16 folder @0x03e213e2 -- ...
 * Folder suffix "_PANA" @0x00052f20 (%.5s) and prefix @0x00052f28 ... */
```

这 4 个值（`0x3e213e0, 0x3e213e2, 0x52f20, 0x52f28`）是**块注释文本**。

> 所以 `rewrite.md` §9.2 的 `GATE_ONLY` 把 10 处 `.c` 都标成"inside a string literal"并不准确：
> **6 处是真字符串，4 处是块注释**（rewriter 的注释分类踩了同一个 `'"'` 坑）。
> 无论叫法如何，17 这个总数和站点清单是对的。

复现失步（旧版）：`g9_rating.c` 第 150 行起 `strip_comments()` 的输出与原文件注释逐字相同；
新版的 `mask_c()` 正确处理 `'...'`，第 149 行不再开 phantom string。

### 2.3 `.S` 的 `@` 注释从未被识别（7 处，`src/tramp.S`）

旧版只懂 C 注释，`@` 在 ARM 汇编里是注释符，但旧版把它当代码：

```asm
key_tramp:   @ replaces "bl 0x164f82" at 0x1651da: r0 = firmware key struct
ip_tramp:    @ replaces "bl 0xf7024" at 0xe6842: ...
touch_tramp: @ replaces "bl 0x3700f6" at 0x182408 (task 14): ...
             @ flip_tramp (the present hook at 0x966d08) moved to hud.c ...
```

7 个值：`0x164f82, 0x1651da, 0x966d08, 0xe6842, 0xf7024, 0x3700f6, 0x182408`。

### 2.4 反例：inline asm 字符串是**真代码**，不能一刀切剥掉

`src/disp.c:82`：

```c
__asm__(
    ...
    "2: .word 0x03c05bf0\n"      /* ← 编译进二进制，是真地址字面量 */
    "3: .word 0x00c5a447\n"
    ...);
```

如果新版"把所有 `"..."` 一律当字符串剥掉"，`0x03c05bf0` 就会消失——**这是把真地址漏掉**，
比误报更危险。上游 `extract_addrs.py` 的 `asm_strings()` 正是为此把 asm 片段重新当代码。
新版沿用同一规则：**普通字符串剥，`__asm__/__asm/asm` 里的字符串还原成代码**。
验证：新版 `--explain` 对 `src/disp.c:82` 仍判 **地址**。

---

## 3. 修法

### 3.1 词法层：`mask_c()` / `mask_asm()` / `restore_inline_asm()`

| 函数 | 处理 | 保留 |
|---|---|---|
| `mask_c` | `//`、`/* */`、`"..."`、`'...'`（含转义与行尾续行） | 偏移、换行 → 行号不变 |
| `mask_asm` | `@`（行内任意位置）、`//`、行首 `#` 注释、`"..."` | `#` 立即数（`movs r0, #0`）绝不动；`#include/#define/#if…` 不当注释 |
| `restore_inline_asm` | 把 `__asm__ / __asm / _asm / asm`（可带 `volatile`）括号内的字符串**还原为代码** | `disp.c:82`、`theme2.c:194/195` 这类真地址不丢 |

`#` 的保守规则（按任务要求"宁可漏判注释也别吞掉真地址"）：
- 只有**行首（前面全是空白）**的 `#` 才可能是整行注释；
- 后面跟 cpp 指令、或只是一个数字/`数字 "文件"`（cpp 行标记）时**不剥**；
- `#` 出现在真指令之后（如 `mov r0, #0x164f82`）**永远不剥**。

### 3.2 判定层：保留原分类，并补 Thumb 位

- **地址宇宙**：仍用 union map 的 `v12` 列 + `gx9_sdk_report.json` 的 `gx80`，加载逻辑未改。
- **文件白名单**：`SKIP_FILES = {src/fwid.h, src/fwdisp.c}` 原样保留（上游 `extract_addrs.py` 也跳过）。
- **`NONADDR` 白名单**：从 `repo/developer/tools/port13/extract_addrs.py` 原样搬入（32 个常量），
  并已核对 **与 923 个地址零交集**——它不可能藏掉任何真地址。
- **Thumb 位**：ARM/Thumb 函数指针存成 `addr|1`。新版对**奇数**字面量再试一次 `v & ~1`；
  仅当偶数形式确实在地址宇宙里才算命中。`--no-thumb` 可关掉，用于和旧版逐位对齐。
  这一条不是"放宽"，而是补上旧版漏判的真地址（见 §7.3）。
- **退出码不变**：0 = 干净，1 = 仍有字面量，2 = 输入错误。
- **输出前 3 行格式不变**：`build-tree.sh` 用
  `sed -n 's/.*: \([0-9][0-9]*\) raw v1.2 literal.*/\1/p'` 取数，仍能解析。

### 3.3 `--explain`

```sh
python port/gx9/check_literals.py --tree build/gx9/tree --explain
```

对**原始文本**里的每一处地址宇宙命中打印：

```
file:line: 上下文片段 → 判定
```

判定四类：`地址` / `字符串` / `注释` / `白名单`；Thumb 命中额外标注 `(Thumb 0x164f83 = 0x164f82|1)`。
`--max-explain N` 可截断（0 = 全打）。中文判定强制 UTF-8 输出，重定向到文件不乱码。

---

## 4. 新旧数字对比

```sh
# 旧版
python port/gx9/check_literals_old.py --tree build/gx9/tree
#   867 raw v1.2 literal(s) at 661 distinct address(es) remain

# 新版，关闭 Thumb（与旧版同口径，用于证明差异）
python port/gx9/check_literals.py --tree build/gx9/tree --no-thumb
#   850 raw v1.2 literal(s) at 656 distinct address(es) remain

# 新版，默认（含 Thumb addr|1）
python port/gx9/check_literals.py --tree build/gx9/tree
#   861 raw v1.2 literal(s) at 666 distinct address(es) remain

# 逐条解释
python port/gx9/check_literals.py --tree build/gx9/tree --explain
#   --explain 1195 match(es): 地址 861 / 字符串 6 / 注释 324 / 白名单 4
```

| 指标 | 旧版 | 新版 `--no-thumb` | 新版默认 |
|---|---|---|---|
| 扫描文件 | 82 | 82 | 82 |
| 地址宇宙 | 923 | 923 | 923 |
| 命中总数 | 867 | 850 | 861 |
| 不同地址 | 661 | 656 | 666 |
| 相对旧版移除 | — | **17** | **17** |
| 相对旧版新增 | — | **0** | **11**（全是 `addr\|1`） |

**结论：`--no-thumb` 下新旧差异正好是 17 处，一分不多、一分不少，且没有新增。**
用脚本逐条做 multiset 差集验证：

```
old 867  new(no-thumb) 850
REMOVED 17   ADDED 0
```

---

## 5. 差异清单（17 条逐条核对）

`存活` 列 = 该地址在树里是否还有**真代码**命中（`True` 表示只是少了一条文本命中，真地址仍在，门禁仍会报）。

| # | 站点 | 值 | 判定 | 存活 |
|---:|---|---|---|---|
| 1 | `src/feat.c:416` | `0x01037af4` | 字符串 | True |
| 2 | `src/feat.c:417` | `0x00280a00` | 字符串 | True |
| 3 | `src/feat.c:417` | `0x006b5a28` | 字符串 | True |
| 4 | `src/feat.c:417` | `0x006ba41e` | 字符串 | True |
| 5 | `src/feat.c:417` | `0x006ba8d0` | 字符串 | True |
| 6 | `src/feat.c:418` | `0x006ba8dc` | 字符串 | True |
| 7 | `src/g9_rating.c:359` | `0x03e213e0` | 注释（块注释） | True |
| 8 | `src/g9_rating.c:359` | `0x03e213e2` | 注释（块注释） | **False** |
| 9 | `src/g9_rating.c:362` | `0x00052f20` | 注释（块注释） | True |
| 10 | `src/g9_rating.c:362` | `0x00052f28` | 注释（块注释） | True |
| 11 | `src/tramp.S:6` | `0x00164f82` | 注释（`@`） | True |
| 12 | `src/tramp.S:6` | `0x001651da` | 注释（`@`） | True |
| 13 | `src/tramp.S:17` | `0x00966d08` | 注释（`@`） | **False** |
| 14 | `src/tramp.S:21` | `0x000e6842` | 注释（`@`） | True |
| 15 | `src/tramp.S:21` | `0x000f7024` | 注释（`@`） | **False** |
| 16 | `src/tramp.S:51` | `0x00182408` | 注释（`@`） | **False** |
| 17 | `src/tramp.S:51` | `0x003700f6` | 注释（`@`） | **False** |

### 5.1 校验任务里的两个关键断言

- **"5 个地址只以文本存在"** → 实测正好 **5 个**从门禁命中里彻底消失：
  `0x000f7024`、`0x00182408`、`0x003700f6`、`0x00966d08`、`0x03e213e2`。
  注意：源码里的文本**没有删**（注释是证据），只是不再参与判定；用 `grep` 仍能在注释里看到它们。
- **"`0x182408` 在源码里已经翻好了，但 `tramp.S` 的 `@` 注释里还留着"** → 修复后门禁不再报
  `0x182408`（它只剩 `tramp.S:51` 注释文本这一处，已被正确归为"注释"）。✅
- 其余 12 条地址在别处仍有真代码命中（例如 `0x52f20` 在 `g9_rating.c:368` 的 `p_peek8(0x00052f20u + i)`），
  所以这次修复**没有替任何真地址"消音"**，只是不再把文本算进去。

---

## 6. `--explain` 抽样

```text
src/feat.c:416: …rding", "4K 24p: engine key row 0x1037af4 (key 0x79) not stock:… → 字符串
src/feat.c:417: …mode-8 timing record not stock (0x6ba41e..): not applied", "4K 2… → 字符串
src/g9_rating.c:359: …ot (pb2 .data, v1.2): u16 file @0x03e213e0, u16 folder @0x03e213… → 注释
src/tramp.S:51: …@ replaces "bl 0x3700f6" at 0x182408 (task 14):… → 注释
src/tramp.S:15: key_back: .word 0x164f83 → 地址 (Thumb 0x164f83 = 0x164f82|1)
src/disp.c:82: "2: .word 0x03c05bf0\n" → 地址
```

- 前 4 条是本轮要消掉的 17 处里的代表（2 字符串 + 2 注释）。
- 第 5 条是 `.S` 真指令：`.word 0x164f83` = `0x164f82|1`，旧版因为不做 Thumb 归一化而**漏判**。
- 第 6 条是 inline asm 字符串：新版**没有**把它当文本剥掉，仍判地址——这是"真地址一个不漏"的直接证据。

全量 `--explain` 是 1195 **条匹配记录**：`地址 861 / 字符串 6 / 注释 324 / 白名单 4`
（324 条注释里绝大多数是旧版就已经正确忽略的注释地址，`--explain` 只是把它们也列出来）。

---

## 7. 工程问题：门禁该扫整棵树，还是只扫会被编译进去的文件？

### 7.1 结论

**扫"会被编译/链接进 payload 的源文件"，不扫整棵树，也不退化成只扫 `.o`。**

具体到本仓库：

- **扫**：`src/**/*.{c,h,S,inc}`。`.c` 直接编译；`.h`/`.inc` 被 `#include` 进编译单元；
  `.S` 会被汇编。这四类都会把字面量带进二进制。
- **不扫**：`repo/`（上游只读副本）、`docs/`、`reports/`、`test/`、`host/`、`tools/`、`emu.py`。
  它们是开发/仿真工具，不进 payload，里面的地址是"仿真用的期望值"，扫了只会制造无法处理的噪音。
- **例外白名单**：`src/fwid.h`、`src/fwdisp.c` 版本无关，继续跳过（与上游一致）。

### 7.2 为什么不是"只扫 `.o`"

- 门禁要在**没有工具链/没有链接产物**时就能跑（当前 `build-tree.sh` 的 fail-closed 语义）。
- `.o` 里没有 `file:line`，报错不可操作；源码级门禁能直接给到站点。
- 编译器会做常量折叠/死代码消除：`.o` 里可能看不到某个字面量，但它**下次改一行代码就会回来**。
  源码门禁是"改之前就拦住"。

### 7.3 `.S` 到底怎么管（关键）

`tramp.S` 的注释确实不进二进制，但 **`.S` 是真编译文件**，它的指令会进 payload：

```asm
key_back: .word 0x164f83      @ 这是真字面量（0x164f82|1），必须管
touch_fn: .word 0x3700f7      @ 同上
```

所以实现上：

1. `.S` 仍然在扫描集合里；
2. 只剥 `@` 注释、行首 `#` 注释、`//` 注释和 `"..."` 数据串；
3. **不剥** 指令/`.word` 里的字面量；
4. 对奇数做 Thumb 归一化，`0x164f83 → 0x164f82`、`0x3700f7 → 0x3700f6` 都被抓住。

这正是"注释不进二进制、真指令必须管"的落地方式：**按语法位置区分，而不是按文件后缀一刀切**。

### 7.4 残余边界（已知，非本轮 TODO）

- `movw/movt` 把 32 位地址拆成两个 16 位立即数时，源码里没有一个完整的 `0x...` 字面量，本门禁抓不到。
  已核对：**当前树里 `.S` 没有任何 `movw/movt`**，且 C 侧地址都是完整字面量，所以本轮无影响。
- 十进制地址、或字符串拼接出来的地址（`"0x" "164f82"`）不在匹配范围；当前树无此写法。
- Thumb 归一化只对**奇数**字面量做，且偶数形式必须真在 923 宇宙里，不会把颜色/掩码常量误判成地址
  （实测新增 11 条全部是 `#define ...u` 形式的函数指针，见 §7.5）。

### 7.5 默认口径新增的 11 个真地址（旧版漏判）

| 站点 | 字面量 | 解析为 | 证据 |
|---|---|---|---|
| `src/disp.c:22` | `0xd027b` | `0xd027a\|1` | `#define SET_SRC`（AVIO_PLANE_SetGfxDisplaySource） |
| `src/disp.c:25` | `0x2b57bb` | `0x2b57ba\|1` | `#define VIS_REAPPLY` |
| `src/g9grain.c:122` | `0xe31d3` | `0xe31d2\|1` | `#define FW_BLEND`（native blend） |
| `src/native.c:225` | `0x217e3f` | `0x217e3e\|1` | `#define FN_BACK`（Thumb 函数入口） |
| `src/theme2.c:173` | `0x9622d5` | `0x9622d4\|1` | `#define FW_MEAS_CACHE_INIT` |
| `src/theme2.c:195` | `0x93d5c9` | `0x93d5c8\|1` | `__asm volatile("... .word 0x0093d5c9")` |
| `src/tramp.S:15` | `0x164f83` | `0x164f82\|1` | `key_back: .word` |
| `src/tramp.S:58` | `0x3700f7` | `0x3700f6\|1` | `touch_fn: .word` |
| `src/usbcam.h:191` | `0x2def05` | `0x2def04\|1` | `#define UCAM_FW_CB_START_ORIG` |
| `src/usbcam.h:192` | `0x2def07` | `0x2def06\|1` | `#define UCAM_FW_CB_STOP_ORIG` |
| `src/usbcam.h:193` | `0x2defe5` | `0x2defe4\|1` | `#define UCAM_FW_CB_FRAME_ORIG` |

这 11 条是旧门禁**静默漏掉**的真地址；如果只看旧版 867 的"减少量"，会误以为修完门禁就快干净了。
建议保留默认的 Thumb 归一化；若必须和旧报表逐位对齐，用 `--no-thumb`。

---

## 8. 修正后的真实剩余量

```sh
cd nova-gx9
python port/gx9/check_literals.py --tree build/gx9/tree
```

```text
check_literals: scanned 82 files under build\gx9\tree\src
check_literals: address universe 923 (union map + SDK catalog)
check_literals: 861 raw v1.2 literal(s) at 666 distinct address(es) remain
check_literals: REFUSED -- these call sites still target the GX80 image
```

- **真实剩余：861 处 / 666 个地址**（默认，含 11 个 `addr|1`）。
- 若按旧版"精确匹配"口径：**850 处 / 656 个地址**（`--no-thumb`）。
- 与任务给的基线 867/661 相比：
  - 17 处文本误报 **全部消掉**；
  - 0 处真代码命中被误删（`--no-thumb` 下 added=0）；
  - 另外补回 11 处旧版漏判的真地址。
- 门禁仍 **REFUSED**：剩下的 861 处是真地址，要等地址映射/改写完成才会归零。这不是门禁 bug。

常用复现：

```sh
# 只证明误报修复（和旧版同口径）
python port/gx9/check_literals.py --tree build/gx9/tree --no-thumb
# 生产口径（含 Thumb）
python port/gx9/check_literals.py --tree build/gx9/tree
# 逐条解释 / 抽样
python port/gx9/check_literals.py --tree build/gx9/tree --explain
python port/gx9/check_literals.py --tree build/gx9/tree --explain --max-explain 40
```

---

## 9. 自检与副作用

**语法/行为自检**

- `python -m py_compile port/gx9/check_literals.py` → OK。
- 退出码：干净树 `exit 0`；仍有字面量 `exit 1`；`--tree` 不存在 `exit 2`（实测）。
- 词法单测（内联执行，未落盘）：
  - `char c = '"'; /* 0xdeadbeef */ int x = 0x164f82;` → 注释被剥、`0x164f82` 保留、`0xdeadbeef` 消失；
  - `__asm volatile("... .word 0x164f83 ...")` → 还原为代码；
  - `set_status("bad 0x1037af4 here")` → 字符串整段剥掉；
  - `mov r0, #0x164f82 @ bl 0x164f82` → 立即数保留、`@` 注释剥掉；
  - 行首 `# 0x164f82 trailing note` → 当注释剥；`# 0x164f82`（纯数字行标记）→ 保守保留；
  - `#include <x.h>` → 不当注释。
- 全树验证：`old 867 → --no-thumb 850`，`REMOVED 17 / ADDED 0`（multiset 差集）。

**没有放宽判定**

- 没有新增任何会压制真地址的 `SKIP_FILES` / 例外；
- 搬入的 `NONADDR` 经核对与 923 宇宙**零交集**；
- `SKIP_FILES` 只有原有的两个版本无关文件；
- inline asm 反而从"字符串"提升为"代码"（更严）；
- Thumb 归一化是**加严**，不是放宽。

**改动范围**

- 仅写：`port/gx9/check_literals.py`、`port/gx9/check_literals_old.py`（旧版备份）、`reports/gate-fix.md`。
- 其它文件未改。`build/gx9/tree` 保持原样（本任务不重写源码）。
- 台账关联：`T21`（payload 构建与字面量闸门）、`T28`（逐处改写）均已是 `done`；
  本轮不新增 open 项，故未改 `_todo.json` / `CURRENT.md`（受"只读其它文件"约束）。

**已知限制**

- `movw/movt` 拆分立即数、十进制地址、字符串拼接地址不在匹配范围；
- 当前树无上述写法，故不影响本轮数字；
- `--explain` 全量 1195 行，是大输出，建议配合 `--max-explain`。
